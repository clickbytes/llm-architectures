"""Reconcile private trial artifacts against a clean frozen checkout, without calling agents."""

import argparse
import json
from pathlib import Path

from benchmark.controller import verify_capture
from benchmark.run import checked_file, unique_fields, verify_inventory
from benchmark.score import COUNTS, check_limits, classify, score
from benchmark.usage import normalize


def observation(trial, result, events, ledger=None):
    row = dict.fromkeys(COUNTS) | result
    if row["run_id"] != trial["run_id"]:
        raise ValueError("trial ID mismatch")
    if row["stop"] == "submitted":
        totals = normalize(trial["agent"], events)
    else:
        # A partial stream cannot establish the bill. Require independent evidence
        # even if a controller included counters alongside its timeout decision.
        totals = dict.fromkeys(("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens"))
        if ledger is not None:
            if ledger.get("run_id") != trial["run_id"] or ledger.get("source") != "provider-ledger":
                raise ValueError("ledger must identify the interrupted trial")
            for key in totals:
                totals[key] = ledger.get(key)
            for key in ("input_tokens", "output_tokens"):
                if type(totals[key]) is not int or totals[key] < 0:
                    raise ValueError(f"incomplete ledger: {key}")
        else:
            row.update(totals)
    for field, measured in totals.items():
        if row[field] is not None and row[field] != measured:
            raise ValueError(f"{trial['run_id']}: inconsistent {field}")
    row.update(totals)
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
    provenance = ({"synthetic": source[0], "config_sha256": source[1]} if source is not None
                  else {"provenance": "external"})
    if calibration:
        return {"series": "E000", **provenance, "outcomes": [
            {"id": row["run_id"], "outcome": classify(row, seconds, usd),
             "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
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
