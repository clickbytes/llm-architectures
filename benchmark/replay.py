"""Reconcile private trial artifacts against a clean frozen checkout, without calling agents."""

import argparse
import json
from pathlib import Path

from benchmark.controller import fingerprint, verify_capture
from benchmark.run import checked_file, unique_fields, verify_inventory
from benchmark.score import COUNTS, check_limits, classify, input_per_request, score
from benchmark.usage import normalize


# A bill or a recording proxy does not depend on the client. Its own log repeats the event stream.
INDEPENDENT = ("provider-bill", "wire-receipt")
RECEIPTS = (*INDEPENDENT, "client-log")


def observation(trial, result, events, ledger=None):
    row = dict.fromkeys(COUNTS) | result
    if row["run_id"] != trial["run_id"]:
        raise ValueError("trial ID mismatch")
    fields = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens",
              "cache_write_input_tokens", "model_requests")
    if ledger is not None:
        if (not isinstance(ledger, dict) or ledger.get("run_id") != trial["run_id"]
                or ledger.get("source") not in RECEIPTS):
            raise ValueError("ledger must identify the trial and the kind of receipt")
        for key in fields:
            value = ledger.get(key)
            if value is None and key in fields[2:]:
                continue
            if type(value) is not int or value < 0:
                raise ValueError(f"incomplete ledger: {key}")
        for part, total in (*zip(fields[2:], fields[:2]), ("cache_write_input_tokens", "input_tokens")):
            if ledger.get(part) is not None and ledger[part] > ledger[total]:
                raise ValueError(f"invalid ledger: {part}")
        if type(ledger.get("covers_open_request", False)) is not bool:
            raise ValueError("invalid ledger: covers_open_request")
    if row["stop"] == "submitted":
        totals = normalize(trial["agent"], events)
        if ledger is not None:
            for field, measured in totals.items():
                if None not in (measured, ledger.get(field)) and ledger[field] != measured:
                    raise ValueError(f"ledger disagrees with stream: {field}")
        for field in fields:
            totals.setdefault(field, None)
        source = "stream"
        if totals["model_requests"] is None:
            totals["model_requests"], source = (ledger or {}).get("model_requests"), "receipt"
    else:
        # Never charge an interrupted prefix as a complete stream. A client log ends at the same point.
        # Another receipt can end there too, so it has to say that it holds the request that was cut off.
        whole = ledger is not None and ledger["source"] in INDEPENDENT and ledger.get("covers_open_request")
        complete = ledger if whole else {}
        totals, source = {field: complete.get(field) for field in fields}, "receipt"
    for field, measured in totals.items():
        stated = row[field]
        if measured is not None and stated is not None and (type(stated) is not int or stated != measured):
            raise ValueError(f"{trial['run_id']}: inconsistent {field}")
    row.update(totals, model_requests_source=source if totals["model_requests"] is not None else None)
    return row


def replay(folder, seconds, usd):
    def read(path):
        checked_file(path)
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)

    check_limits(seconds, usd)
    folder = folder.absolute()
    manifest, manifest_hash = verify_inventory(folder / "manifest.json")
    calibration = manifest["series"] == "E000"
    rows = []
    captures = set()
    for trial in manifest["trials"]:
        run = folder / trial["run_id"]
        result = read(run / "result.json")
        if any((run / file).exists() for file in ("attempt.json", "timing.json")):
            if usd is not None:
                raise ValueError("captured sessions support time limits only")
            captures.add(verify_capture(run, trial, manifest_hash, seconds, result))
        else:
            captures.add(None)
        ledger = run / "ledger.json"
        checked_file(run / "events.jsonl")
        with (run / "events.jsonl").open(encoding="utf-8-sig") as stream:
            events = (json.loads(line, object_pairs_hook=unique_fields) for line in stream)
            row = observation(trial, result, events, read(ledger) if ledger.exists() else None)
        rows.append(row)
    if len(captures) != 1:
        raise ValueError("mixed session provenance or configuration")
    source = captures.pop()
    config = folder / "config.json"
    if source is not None and config.exists() and fingerprint(config) != source[1]:
        raise ValueError("configuration differs from capture")
    provenance = ({"synthetic": source[0], "config_sha256": source[1]} if source is not None
                  else {"provenance": "external"})
    if calibration:
        return {"series": "E000", **provenance, "outcomes": [
            {"id": row["run_id"], "outcome": classify(row, seconds, usd),
             "usage_source": ("stream" if row["stop"] == "submitted" else
                              "ledger-only" if row["input_tokens"] is not None else "unavailable"),
             "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
             **{key: row[key] for key in ("model_requests", "model_requests_source")},
             "input_tokens_per_request": input_per_request(row),
             "usage_available": all(row[k] is not None for k in ("input_tokens", "output_tokens"))}
            for row in rows]}
    return {"series": "E001", **provenance, **score(rows, manifest["seed"], seconds, usd)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--usd", type=float)
    args = parser.parse_args()
    print(json.dumps(replay(args.folder, args.seconds, args.usd), indent=2, allow_nan=False))
