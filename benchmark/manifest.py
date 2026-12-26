"""Generate a read-only trial inventory. Never export the full inventory to agents."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from benchmark.plan import AGENTS, DESIGNS, TASKS, schedule


ROOT = Path(__file__).resolve().parents[1]
CALIBRATION = """Add GET /catalog/count returning 200 and a JSON object with integer
field count equal to the number of distinct SKUs, including out-of-stock SKUs."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prompts():
    cards = (ROOT / "benchmark/tasks.md").read_text(encoding="utf-8")
    head, *sections = cards.split("## Common instructions")
    if len(sections) != 1:
        raise ValueError("common instructions missing or duplicated")
    common, *parts = re.split(r"^## ([LKS][12]) .*\n", sections[0], flags=re.M)
    tasks = dict(zip(parts[::2], parts[1::2]))
    if tuple(tasks) != TASKS or len(parts) != len(TASKS) * 2:
        raise ValueError("task card mismatch")
    tasks["CAL"] = CALIBRATION
    return {key: common.strip() + "\n\n" + text.strip() + "\n" for key, text in tasks.items()}


def inventory(seed, calibration):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    if git("status", "--porcelain"):
        raise ValueError("commit or isolate changes before freezing the inventory")
    texts = prompts()
    hashes = {}
    for design in DESIGNS:
        folder = "implementations/dotnet/" + design
        files = git("ls-files", "-z", folder).decode().split("\0")
        hashes[design] = {p[len(folder)+1:]: digest((ROOT / p).read_bytes().replace(b"\r\n", b"\n"))
                          for p in files if p}
        if "Stockroom.csproj" not in hashes[design]:
            raise ValueError(design)
    trials = schedule(seed)
    if calibration:
        trials = [(f"CAL-{a}-{d}", "CAL", 1, a, d) for a in AGENTS for d in DESIGNS]
    return {"series": "E000" if calibration else "E001", "schema": 1,
            "commit": git("rev-parse", "HEAD").decode().strip(), "seed": seed,
            "sources": hashes, "public_probe": digest((ROOT / "benchmark/baseline.py").read_bytes().replace(b"\r\n", b"\n")),
            "trials": [dict(run_id=key, task=task, repetition=rep, agent=a, design=d,
                            prompt_sha256=digest(texts[task].encode()))
                       for key, task, rep, a, d in trials]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--calibration", action="store_true")
    mode.add_argument("--prompt", choices=(*TASKS, "CAL"))
    args = parser.parse_args()
    if args.prompt:
        import sys
        sys.stdout.buffer.write(prompts()[args.prompt].encode())
    else:
        print(json.dumps(inventory(args.seed, args.calibration), indent=2))
