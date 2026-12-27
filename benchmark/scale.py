"""Bound the token saving that today's service sizes allow. A model, not a forecast.

A session makes T requests. Every request re-sends a fixed overhead H and the
history so far. Source is read once, in reply to the first request. Each request
adds o output tokens and l other tool-result tokens to the history. No compaction.
Total = T(H + o) + (T - 1)S + (o + l)T(T - 1)/2, cached input included.
Only S comes from measurements. T, H, o, l and session variation are assumptions.
"""

import argparse
import csv
import json
import math
import random
from fractions import Fraction
from pathlib import Path

TABLE = Path(__file__).with_name("reference-context.csv")
BASE, TARGET = "layered", "vertical-slice"
LOCAL = ("L1", "L2")
GOAL = Fraction(1, 5)
# Source read by a layered and by a vertical-slice session. An agent that reads
# each file at most once, including every file it edits, stays within these pairs.
READINGS = {
    "both-whole-service": ("baseline_tokens", "baseline_tokens"),
    "both-touched-files": ("touched_before", "touched_before"),
    "widest-gap": ("baseline_tokens", "touched_before"),
    "reverse-gap": ("touched_before", "baseline_tokens"),
}
SHARES = (Fraction(1, 4), Fraction(1, 2))
VARIATION = (.1, .2, .3, .5)
TRUE_SAVINGS = (0, .1, .2, .3, .4)
REPETITIONS = 3
T_CRITICAL = 2.306  # two-sided 95%, 8 degrees of freedom: 2 tasks x 2 designs x (3 - 1)


def session(turns, overhead, source, output=0, logs=0):
    """Input plus output tokens of one session."""
    if turns < 1 or min(overhead, source, output, logs) < 0:
        raise ValueError("at least one turn and nonnegative sizes required")
    later = turns - 1
    return turns * (overhead + output) + later * source + (output + logs) * (turns * later // 2)


def saving(base, target):
    """Relative saving, undefined when the base used nothing."""
    return 1 - Fraction(target) / Fraction(base) if base else None


def saving_bound(overhead, base, target):
    """Magnitude limit over every T, o and l when only the source read differs."""
    return Fraction(base - target) / Fraction(overhead + base) if overhead + base else None


def overhead_limit(base, target, goal=GOAL):
    """Overhead at which the bound equals the goal, or None if no overhead is low enough."""
    limit = Fraction(base - target) / goal - base
    return limit if limit >= 0 else None


def turns_for_goal(turns, overhead, source, output=0, logs=0, goal=GOAL):
    """Most turns that still reach the goal when both designs read the same source."""
    allowed = (1 - goal) * session(turns, overhead, source, output, logs)
    return max((t for t in range(1, turns)
                if session(t, overhead, source, output, logs) <= allowed), default=None)


def source_for_goal(turns, overhead, output=0, logs=0, target=0, share=0, goal=GOAL):
    """Source the base must read if the other design reads target + share x base."""
    if turns < 2 or 1 - share <= goal:
        return None
    fixed = Fraction(session(turns, overhead, 0, output, logs), turns - 1)
    return (goal * fixed + target) / (1 - share - goal)


def sizes(path=TABLE):
    """Measured local cards as {encoding: {task: {architecture: columns}}}."""
    found = {}
    with path.open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["task"] in LOCAL and row["architecture"] in (BASE, TARGET):
                cell = found.setdefault(row["encoding"], {}).setdefault(row["task"], {})
                if row["architecture"] in cell:
                    raise ValueError("duplicate source row")
                cell[row["architecture"]] = {
                    k: int(row[k]) for k in ("files", "baseline_tokens", "touched_before")}
    if not found or any(set(tasks) != set(LOCAL) or any(len(c) != 2 for c in tasks.values())
                        for tasks in found.values()):
        raise ValueError("incomplete source table")
    return found


def pair(tasks, reading):
    """Mean source per session for each design, over the given tasks."""
    return tuple(Fraction(sum(t[design][column] for t in tasks), len(tasks))
                 for design, column in zip((BASE, TARGET), READINGS[reading]))


def percent(value):
    return None if value is None else round(float(100 * value), 1)


def up(value):
    return None if value is None else math.ceil(value)


def static_rows(data):
    for encoding, tasks in data.items():
        for name, group in groups(tasks):
            row = {"table": "static", "encoding": encoding, "task": name}
            for column in ("files", "baseline_tokens", "touched_before"):
                base, target = (sum(t[d][column] for t in group) for d in (BASE, TARGET))
                row[column] = {BASE: base, TARGET: target, "saved_pct": percent(saving(base, target))}
            yield row


def groups(tasks):
    """Each card alone, then both cards with one session each (L)."""
    return [(name, [tasks[name]]) for name in LOCAL] + [("L", [tasks[n] for n in LOCAL])]


def source_rows(data, turns, overheads, output, logs):
    for encoding, tasks in data.items():
        for name, group in groups(tasks):
            for reading in READINGS:
                base, target = pair(group, reading)
                key = {"encoding": encoding, "task": name, "reading": reading}
                limit = overhead_limit(base, target)
                yield {"table": "limit", **key, "base": float(base), "target": float(target),
                       "overhead_limit": None if limit is None else math.floor(limit),
                       "bound_pct": {h: percent(saving_bound(h, base, target)) for h in overheads}}
                for t in turns:
                    for h in overheads:
                        yield {"table": "source", **key, "turns": t, "overhead": h,
                               "bare_pct": percent(saving(session(t, h, base), session(t, h, target))),
                               "loaded_pct": percent(saving(session(t, h, base, output, logs),
                                                            session(t, h, target, output, logs)))}


def grid_rows(data, turns, overheads, output, logs):
    for encoding, tasks in data.items():
        service = tasks[LOCAL[0]][BASE]["baseline_tokens"]
        touched = pair([tasks[n] for n in LOCAL], "both-touched-files")[1]
        reads = [("touched-files", touched, 0)] + [(f"share-{float(s)}", 0, s) for s in SHARES]
        for t in turns:
            for h in overheads:
                for label, o, l in (("bare", 0, 0), ("loaded", output, logs)):
                    key = {"encoding": encoding, "turns": t, "overhead": h, "history": label}
                    most = turns_for_goal(t, h, service, o, l)
                    yield {"table": "turns", **key, "most_turns": most,
                           "fewer": None if most is None else t - most,
                           "saved_pct_by_turns_per_file": {
                               c: percent(file_turns(tasks, t, c, h, service, o, l)) for c in (1, 2)}}
                    for name, fixed, share in reads:
                        need = source_for_goal(t, h, o, l, fixed, share)
                        gap = None if need is None else need * (1 - share) - fixed
                        yield {"table": "size", **key, "target_reads": name, "base_source": up(need),
                               "difference": up(gap), "times_service":
                               None if need is None else round(float(need / service), 1)}


def file_turns(tasks, turns, per_file, *rest):
    """L saving if each extra file in the reference patch costs the base per_file turns."""
    shorter = [turns - per_file * (t[BASE]["files"] - t[TARGET]["files"]) for t in tasks.values()]
    if min(shorter) < 1:
        return None
    return saving(len(shorter) * session(turns, *rest), sum(session(t, *rest) for t in shorter))


def power_rows(trials, seed):
    """Six sessions per design, all accepted, lognormal totals, no task interaction."""
    rng = random.Random(seed)
    size = len(LOCAL) * REPETITIONS
    samples = []
    for _ in range(trials):
        cells = [[[rng.gauss(0, 1) for _ in range(REPETITIONS)] for _ in LOCAL] for _ in range(2)]
        spread = sum((x - sum(c) / REPETITIONS) ** 2 for design in cells for c in design for x in c)
        base, target = ([x for c in design for x in c] for design in cells)
        error = math.sqrt(spread / (2 * len(LOCAL) * (REPETITIONS - 1)) * 2 / size)
        samples.append((base, target, (sum(base) - sum(target)) / size - T_CRITICAL * error))
    goal = -math.log(1 - GOAL)
    for variation in VARIATION:
        sigma = math.sqrt(math.log(1 + variation ** 2))
        ratios = [sum(math.exp(sigma * x) for x in target) / sum(math.exp(sigma * x) for x in base)
                  for base, target, _ in samples]
        for true in TRUE_SAVINGS:
            shift = -math.log(1 - true)
            lower = [shift + sigma * low for _, _, low in samples]
            yield {"table": "power", "session_cv": variation, "true_saving_pct": round(100 * true),
                   "sees_20_or_more_pct": percent(sum((1 - true) * r <= .8 for r in ratios) / trials),
                   "interval_above_0_pct": percent(sum(x > 0 for x in lower) / trials),
                   "interval_above_20_pct": percent(sum(x > goal for x in lower) / trials)}


def report(turns, overheads, output, logs, trials, seed, path=TABLE):
    data = sizes(path)
    yield {"table": "assumptions", "measured": "source sizes only", "turns": turns,
           "overhead": overheads, "output_per_turn": output, "logs_per_turn": logs,
           "goal_pct": percent(GOAL), "trials": trials, "seed": seed}
    yield from static_rows(data)
    yield from source_rows(data, turns, overheads, output, logs)
    yield from grid_rows(data, turns, overheads, output, logs)
    yield from power_rows(trials, seed)


def whole(minimum):
    def parse(text):
        value = int(text)
        if value < minimum:
            raise ValueError(text)
        return value
    parse.__name__ = f"integer of at least {minimum}"
    return parse


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--turns", type=whole(1), nargs="+", default=[5, 10, 20, 40])
    parser.add_argument("--overhead", type=whole(0), nargs="+", default=[1000, 2500, 5000, 10000, 20000])
    parser.add_argument("--output", type=whole(0), default=300, help="assumed output tokens per turn")
    parser.add_argument("--logs", type=whole(0), default=700, help="assumed non-source results per turn")
    parser.add_argument("--trials", type=whole(1), default=4000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    for item in report(args.turns, args.overhead, args.output, args.logs, args.trials, args.seed):
        print(json.dumps(item, allow_nan=False))
