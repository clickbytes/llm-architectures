"""Reconcile private trial artifacts against a clean frozen checkout, without calling agents."""

import argparse
import json
from pathlib import Path

from benchmark.manifest import inventory
from benchmark.score import COUNTS, classify, score
from benchmark.usage import normalize


def observation(trial, result, events):
    row = dict.fromkeys(COUNTS) | result
    if row["run_id"] != trial["run_id"]:
        raise ValueError("trial ID mismatch")
    if row["stop"] == "submitted":
        totals = normalize(trial["agent"], events)
        for field, measured in totals.items():
            if row[field] is not None and row[field] != measured:
                raise ValueError(f"{trial['run_id']}: inconsistent {field}")
        row.update(totals)
    # Interrupted streams can omit the final bill. Only independently reconciled
    # counts in result.json are usable in that case. Missing counts remain null.
    return row


def replay(folder, seconds, usd):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    manifest = read(folder / "manifest.json")
    calibration = manifest["series"] == "E000"
    expected = inventory(manifest["seed"], calibration)
    if manifest != expected:
        raise ValueError("manifest differs from checkout, schedule or prompt hashes")
    rows = []
    for trial in expected["trials"]:
        run = folder / trial["run_id"]
        with (run / "events.jsonl").open(encoding="utf-8-sig") as stream:
            row = observation(trial, read(run / "result.json"), map(json.loads, stream))
        rows.append(row)
    if calibration:
        return {"series": "E000", "outcomes": [
            {"id": row["run_id"], "outcome": classify(row, seconds, usd),
             "usage_available": all(row[k] is not None for k in ("input_tokens", "output_tokens"))}
            for row in rows]}
    return {"series": "E001", **score(rows, manifest["seed"], seconds, usd)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--usd", type=float)
    args = parser.parse_args()
    print(json.dumps(replay(args.folder, args.seconds, args.usd), indent=2, allow_nan=False))
