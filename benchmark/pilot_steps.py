"""Say what each request of a session received: file lists, search results, source or test output. No text of a session is kept.

    python -B -m benchmark.pilot_steps --root DIR > steps.csv
    python -B -m benchmark.pilot_steps --report steps.csv sessions.csv
"""

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from benchmark import pilot, usage

KINDS = "list search read tool test write failed other".split()
START = r"(?:^|[;&|(\n]|-exec|xargs(?: -\S+)*)\s*"
ALONE = START.replace(";&|", ";&")  # not behind a pipe, where head and sed only shorten what came before
# A shell line that does several things counts under the first kind that fits.
SHELL = (("tool", re.compile(START + r"(?:stockroom read|codegraph explore)\b")), ("test", re.compile(r"\bstockroom-test\b(?!\S)")),
         ("write", re.compile(r"<<|" + START + r"(?:sed -i|tee|mv|cp|rm|mkdir)\b")),
         ("read", re.compile(ALONE + r"(?:cat|sed|nl|awk|less|head|tail)\b|xargs[^|;&]*\b(?:cat|head)\b")),
         ("search", re.compile(START + r"(?:grep|rg|git grep)\b")), ("list", re.compile(START + r"(?:ls|find|tree|wc|which|du)\b")))


def kind(call):
    if call["worked"] is False:
        return "failed"
    if call["tool"] in ("Bash", "PowerShell"):
        command = re.sub(r"which stockroom-test|\$\(which [^)]*\)", "which", call["input"].get("command", ""))
        return next((name for name, pattern in SHELL if pattern.search(command)), "other")
    return dict(Glob="list", LS="list", Grep="search", Read="read", Edit="write", MultiEdit="write", Write="write").get(call["tool"], "other")


def steps(folder):
    """One row per request: the context it sent and the characters its calls brought back, by kind."""
    raw = usage.parse((folder / "events.jsonl").read_text(encoding="utf-8"), cut=True)
    events = [e for e in raw if e["type"] != "tool_progress"]
    rows = [dict(request=n, context=size, **dict.fromkeys(KINDS, 0)) for n, size in enumerate(pilot.contexts(events), 1)]
    for call in pilot.calls(events):
        rows[call["request"] - 1][kind(call)] += call["characters"]
    return rows


def report(step_lines, session_lines, tasks=("L1", "L2")):
    """Means per arm, size and design over the given tasks: tokens by origin and characters received before the first edit."""
    sessions = {row["run"]: row for row in csv.DictReader(session_lines)}
    found = defaultdict(list)
    for row in csv.DictReader(step_lines):
        found[row["run"]].append({name: int(value) for name, value in row.items() if name != "run"})
    cells = defaultdict(list)
    for run, rows in found.items():
        told = sessions[run]
        if told["task"] not in tasks:
            continue
        before = int(told["requests_before_edit"] or len(rows))
        early, first = rows[:before], rows[0]["context"]
        total = sum(row["context"] for row in rows)
        cells[told["arm"] or "plain", told["size"], told["design"]].append(dict(
            requests=len(rows), input=total, first_context_again=first * len(rows), growth=total - first * len(rows),
            input_until_edit=sum(row["context"] for row in early), share_until_edit=sum(row["context"] for row in early) / total,
            **{f"characters_{name}": sum(row[name] for row in early) for name in KINDS}))
    for (arm, size, design), rows in sorted(cells.items()):
        yield dict(arm=arm, size=size, design=design, sessions=len(rows),
                   **{name: round(sum(row[name] for row in rows) / len(rows), 3) for name in rows[0]})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--report", nargs=2, type=argparse.FileType(encoding="utf-8"), metavar=("STEPS", "SESSIONS"))
    args = parser.parse_args()
    if args.report:
        json.dump(list(report(*args.report)), sys.stdout, indent=1)
        return
    writer = csv.DictWriter(sys.stdout, ["run", "request", "context", *KINDS], lineterminator="\n")
    writer.writeheader()
    for folder in sorted((args.root / "runs").iterdir()):
        if (folder / "result.json").exists():
            writer.writerows(dict(run=folder.name, **row) for row in steps(folder))


if __name__ == "__main__":
    main()
