"""Descriptive task sensitivity for a complete scored pilot, without inference."""

import json
import sys
from itertools import pairwise

from benchmark.plan import AGENTS, DESIGNS, TASKS
from benchmark.run import unique_fields


def combine(cell, tasks):
    rows = [cell["efficiency"][task] for task in tasks]
    attempts = sum(row["attempts"] for row in rows)
    wins = sum(row["successes"] for row in rows)
    if any(row["attempts"] != 3 or not 0 <= row["successes"] <= 3 for row in rows):
        raise ValueError("expected three scored attempts per task and condition")
    complete = all(row["token_coverage"] == row["attempts"] and row["total_tokens"] is not None
                   for row in rows)
    cost = sum(row["total_tokens"] for row in rows) / wins if complete and wins else None
    return attempts, wins, cost


def contrast(base, target, tasks):
    count, wins, cost = combine(base, tasks)
    _, other_wins, other_cost = combine(target, tasks)
    return {
        "attempts_per_arm": count,
        "success_delta_pp": 100 * (other_wins - wins) / count,
        "within_success_margin": 100 * (wins - other_wins) <= 5 * count,
        "saved_pct": 100 * (1 - other_cost / cost) if cost and other_cost is not None else None,
    }


def diagnose(report):
    if report.get("series", "E001") != "E001":
        raise ValueError("expected a scored E001 series")
    cells = {(cell["agent"], cell["architecture"]): cell for cell in report["cells"]}
    expected = {(agent, design) for agent in AGENTS for design in DESIGNS}
    if set(cells) != expected or len(report["cells"]) != len(expected):
        raise ValueError("incomplete or duplicated pilot conditions")
    rows = []
    for agent in AGENTS:
        for base, target in pairwise(DESIGNS):
            pair = cells[agent, base], cells[agent, target]
            for group in ("all", "L", "K", "S"):
                tasks = [task for task in TASKS if group == "all" or task.startswith(group)]
                excluded = {task: contrast(*pair, [t for t in tasks if t != task]) for task in tasks}
                rows.append(dict(agent=agent, base=base, target=target, group=group,
                                 full=contrast(*pair, tasks), omit_one_task=excluded))
    return {"synthetic": report.get("synthetic"), "config_sha256": report.get("config_sha256"),
            "provenance": report.get("provenance"), "seconds": report["seconds"], "usd": report["usd"],
            "analysis": "descriptive leave-one-task-out", "seed": report["seed"], "comparisons": rows}


if __name__ == "__main__":
    print(json.dumps(diagnose(json.load(sys.stdin, object_pairs_hook=unique_fields)),
                     indent=2, allow_nan=False))
