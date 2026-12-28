"""Check calibration evidence for operator review. Never authorize a paid run."""

import argparse
import json
from pathlib import Path

from benchmark.controller import fingerprint, read
from benchmark.plan import AGENTS, DESIGNS
from benchmark.replay import INDEPENDENT, RECEIPTS, replay
from benchmark.score import CHECKS
from benchmark.run import unique_fields, checked_file


def validate_grades(folder, result, evaluator_hash):
    """Compare two external grades and bind each to a separate private log."""
    errors = []
    workers = set()
    for i in (1, 2):
        grade = read(folder / f"grade-{i}.json")
        worker = grade["job_id"]
        if not isinstance(worker, str) or not worker.strip() or worker.strip() in workers:
            errors.append("distinct grading jobs required")
        else:
            workers.add(worker.strip())
        log_hash = fingerprint(folder / f"grade-{i}.log")
        if (grade["evaluator_sha256"] != evaluator_hash
                or grade["log_sha256"] != log_hash
                or (folder / f"grade-{i}.log").stat().st_size == 0):
            errors.append(f"grade {i} evidence mismatch")
        if any(grade[k] != result[k] for k in ("run_id", "workspace_sha256")):
            errors.append(f"grade {i} submission mismatch")
        if any(grade[k] is not result[k] for k in ("integrity", *CHECKS)):
            errors.append(f"grade {i} decision mismatch")
    if result["integrity"] is not True:
        errors.append("integrity failure")
    tests = [result[k] for k in CHECKS[1:]]
    if (type(result["built"]) is not bool
            or (result["built"] and any(type(test) is not bool for test in tests))
            or (not result["built"] and any(test is not None for test in tests))):
        errors.append("incomplete or inconsistent grading stages")
    return errors


def assess(folder: Path, seconds=900):
    folder = folder.absolute()
    report = replay(folder, seconds, None)
    if report["series"] != "E000":
        raise ValueError("calibration only")
    expected = {f"CAL-{a}-{d}" for a in AGENTS for d in DESIGNS}
    if {r["id"] for r in report["outcomes"]} != expected or len(report["outcomes"]) != len(expected):
        raise ValueError("incomplete calibration")
    issues = []
    if report.get("synthetic") is not False:
        issues.append("requires live controller evidence")
    if fingerprint(folder / "config.json") != report.get("config_sha256"):
        issues.append("configuration mismatch")
    evaluator_hash = fingerprint(folder / "evaluator.json")
    config = read(folder / "config.json")
    if config["evaluator_sha256"] != evaluator_hash:
        issues.append("evaluator inventory mismatch")
    verified_clients = set()
    ledger_only = []
    independent = []
    for row in report["outcomes"]:
        key = row["id"]
        run = folder / key
        result = read(run / "result.json")
        trace = run / "events.jsonl"
        checked_file(trace)
        with trace.open(encoding="utf-8-sig") as stream:
            first = next((line for line in stream if line.strip()), None)
        event = json.loads(first, object_pairs_hook=unique_fields) if first else None
        if (not row["usage_available"] or not isinstance(event, dict)
                or not isinstance(event.get("type"), str) or not event["type"].strip()):
            issues.append(f"{key} lacks trace or totals")
        if row["usage_source"] == "stream":
            verified_clients.add(next(a for a in AGENTS if key.startswith(f"CAL-{a}-")))
        elif row["usage_source"] == "ledger-only":
            ledger_only.append(key)
        if not result.get("workspace_sha256"):
            issues.append(f"{key} lacks a sealed submission")
            continue
        issues.extend(f"{key} {issue}" for issue in validate_grades(run, result, evaluator_hash))
        # One host-side independent source is required even on successful submission.
        if not (run / "ledger.json").exists():
            issues.append(f"{key} lacks a usage receipt")
            continue
        bill = read(run / "ledger.json")
        if bill.get("run_id") != key or bill.get("source") not in RECEIPTS:
            issues.append(f"{key} unbound usage receipt")
        unreconciled = [field for field in ("input_tokens", "output_tokens")
                        if type(bill.get(field)) is not int or bill[field] != row[field]]
        issues.extend(f"{key} unreconciled {field}" for field in unreconciled)
        if bill.get("source") not in INDEPENDENT:
            issues.append(f"{key} receipt depends on the client")
        elif not unreconciled:
            independent.append(key)
    for agent in sorted(set(AGENTS) - verified_clients):
        issues.append(f"{agent} lacks a complete event stream")
    return {"series": "E000", "synthetic": report.get("synthetic"), "issues": issues,
            "ledger_only": ledger_only, "independent_usage": independent,
            "requests": {row["id"]: {k: row[k] for k in ("model_requests", "model_requests_source",
                                                         "input_tokens_per_request")}
                         for row in report["outcomes"] if row["model_requests"] is not None},
            "requests_unavailable": [row["id"] for row in report["outcomes"] if row["model_requests"] is None],
            "state": "blocked" if issues else "awaiting operator review"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seconds", default=900, type=float)
    args = parser.parse_args()
    try:
        assessment = assess(args.folder, args.seconds)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(assessment, indent=2))
    raise SystemExit(1 if assessment["issues"] else 0)
