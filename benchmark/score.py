"""Validate a complete pilot and print per-cell outcomes and paired contrasts."""

import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

from benchmark.plan import AGENTS, DESIGNS, TASKS, schedule


COUNTS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens",
          "cache_write_input_tokens", "model_requests", "files_read", "files_changed", "lines_changed", "tool_calls",
          "failed_builds", "test_runs", "boundary_violations")
CHECKS = ("built", "acceptance", "regression")
FIELDS = {"run_id", "wall_s", "cost_usd", "stop", "integrity", "model_requests_source", *COUNTS, *CHECKS}


def number(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def check_limits(seconds, usd):
    if not number(seconds) or seconds <= 0 or (usd is not None and (not number(usd) or usd <= 0)):
        raise ValueError("positive time and spend limits required")


def classify(row, seconds, usd):
    check_limits(seconds, usd)
    if not isinstance(row, dict) or set(row) != FIELDS:
        raise ValueError("unexpected or missing fields")
    for key in COUNTS:
        value = row[key]
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(key)
    for part, total in (("cached_input_tokens", "input_tokens"),
                        ("cache_write_input_tokens", "input_tokens"),
                        ("reasoning_tokens", "output_tokens")):
        if row[part] is not None and (row[total] is None or row[part] > row[total]):
            raise ValueError(part)
    requests, tokens = row["model_requests"], row["input_tokens"]
    if None not in (requests, tokens) and (requests > tokens or (tokens and not requests)):
        raise ValueError("model_requests")
    if row["model_requests_source"] not in ((None,) if requests is None else ("stream", "receipt")):
        raise ValueError("model_requests_source")
    require_price = row["cost_usd"] is not None or usd is not None
    if not number(row["wall_s"]) or (require_price and not number(row["cost_usd"])):
        raise ValueError("wall_s and cost_usd must be finite and nonnegative")
    if type(row["integrity"]) is not bool:
        raise ValueError("integrity")
    if any(row[k] is not None and type(row[k]) is not bool for k in CHECKS):
        raise ValueError("invalid test results")
    if row["stop"] not in ("submitted", "timeout", "budget", "agent_error"):
        raise ValueError("invalid stop reason")
    if not row["integrity"]:
        return "integrity"
    if row["wall_s"] > seconds:
        return "timeout"
    if usd is not None and row["cost_usd"] > usd:
        return "budget"
    if row["stop"] != "submitted":
        return row["stop"]
    if row["built"] is None or (row["built"] and any(row[k] is None for k in CHECKS)):
        raise ValueError("incomplete evaluation")
    if not row["built"] and any(row[k] is not None for k in CHECKS[1:]):
        raise ValueError("tests reported after failed build")
    return next((k for k in CHECKS if not row[k]), "success")


def describe(values):
    observed = sorted(x for x in values if x is not None)
    n = len(observed)
    return {"n": n, "median": statistics.median(observed) if n else None,
            "p90": observed[math.ceil(0.9 * n) - 1] if n else None}


def input_per_request(row):
    """Mean total input, which includes instructions, source and history. None without a count."""
    requests, tokens = row["model_requests"], row["input_tokens"]
    return tokens / requests if requests and tokens is not None else None


def efficiency(observations):
    wins = sum(o == "success" for _, o in observations)
    totals = [r["input_tokens"] + r["output_tokens"] for r, _ in observations
              if r["input_tokens"] is not None and r["output_tokens"] is not None]
    tokens = sum(totals) if len(totals) == len(observations) else None
    strict = sum(o == "success" and r["boundary_violations"] == 0 for r, o in observations)
    if any(o == "success" and r["boundary_violations"] is None for r, o in observations):
        strict = None
    return {"attempts": len(observations), "successes": wins, "strict_successes": strict,
            "token_coverage": len(totals), "total_tokens": tokens,
            "tokens_per_success": tokens / wins if wins and tokens is not None else None,
            "seconds_per_success": sum(r["wall_s"] for r, _ in observations) / wins if wins else None}


def score(rows, seed, seconds, usd=None):
    check_limits(seconds, usd)
    pending = {key: (task, agent, design) for key, task, _, agent, design in schedule(seed)}
    cells = defaultdict(list)
    groups = defaultdict(list)
    wins = Counter()
    sessions = []
    for line, row in enumerate(rows, 1):
        try:
            outcome = classify(row, seconds, usd)
            task, agent, design = pending.pop(row["run_id"])
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError(f"row {line}: invalid or duplicate observation ({error})") from error
        cells[agent, design].append((row, outcome))
        sessions.append({"id": row["run_id"], "agent": agent, "outcome": outcome,
                         **{key: row[key] for key in ("input_tokens", "model_requests", "model_requests_source")},
                         "input_tokens_per_request": input_per_request(row)})
        for group in (task, task[0], "all"):
            groups[agent, design, group].append((row, outcome))
        wins[agent, design, task] += outcome == "success"
    if pending:
        raise ValueError(f"missing {len(pending)} trials")

    report = []
    for (agent, design), observations in sorted(cells.items()):
        data = [row for row, _ in observations]
        outcomes = Counter(result for _, result in observations)
        successes = outcomes["success"]
        overruns = [r["wall_s"] - seconds for r in data if r["wall_s"] > seconds]
        spend = (math.fsum(r["cost_usd"] for r in data)
                 if all(r["cost_usd"] is not None for r in data) else None)
        report.append({
            "agent": agent, "architecture": design, "n": len(data),
            "success_rate": successes / len(data), "outcomes": outcomes,
            "wall_overrun": {**describe(overruns), "max_s": max(overruns, default=None)},
            "wins_by_task": {task: wins[agent, design, task] for task in TASKS},
            "repeat_success_rate": sum(wins[agent, design, t] == 3 for t in TASKS) / len(TASKS),
            "efficiency": {g: efficiency(groups[agent, design, g])
                           for g in ("all", "L", "K", "S", *TASKS)},
            "regressions": sum(r["regression"] is False for r in data),
            "regression_evaluated": sum(r["regression"] is not None for r in data),
            "spend_usd": spend, "usd_per_success": spend / successes if successes and spend is not None else None,
            "successful_wall_s": describe([r["wall_s"] for r, o in observations if o == "success"]),
            "all_attempts": {k: describe([r[k] for r in data])
                             for k in ("wall_s", "cost_usd", *COUNTS)},
        })
    contrasts = []
    for base, target in pairwise(DESIGNS):
        savings = {}
        for agent in AGENTS:
            savings[agent] = {}
            for group in ("all", "L", "K", "S", *TASKS):
                a, b = [efficiency(groups[agent, design, group]) for design in (base, target)]
                x, y = a["tokens_per_success"], b["tokens_per_success"]
                loss = (a["successes"] - b["successes"]) / a["attempts"]
                savings[agent][group] = {
                    "saved_pct": 100 * (1 - y / x) if x and y is not None else None,
                    "within_success_margin": loss <= .05}
        delta = {agent: [(wins[agent, target, t] - wins[agent, base, t]) * 100 / 3
                         for t in TASKS] for agent in AGENTS}
        means = {agent: statistics.mean(values) for agent, values in delta.items()}
        contrasts.append({"base": base, "target": target, "mean_pp": means, "token_comparison": savings,
                          "by_task_pp": {a: dict(zip(TASKS, d)) for a, d in delta.items()},
                          "codex_minus_claude_code_pp": means["codex"] - means["claude-code"]})
    return {"seed": seed, "seconds": seconds, "usd": usd, "cells": report, "contrasts": contrasts,
            "sessions": sessions}


def demo(seed):
    for key, task, rep, agent, design in schedule(seed):
        yield dict.fromkeys(COUNTS) | dict(
            run_id=key, stop="submitted", integrity=True, built=True,
            acceptance=rep != 3, regression=True, wall_s=10 * rep, cost_usd=0.1 * rep,
            input_tokens=1000, cached_input_tokens=200, output_tokens=150, model_requests=8,
            model_requests_source="stream" if agent == "claude-code" else "receipt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--results", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--seconds", type=float)
    parser.add_argument("--usd", type=float)
    args = parser.parse_args()
    try:
        if args.demo:
            if any(x is not None for x in (args.seed, args.seconds, args.usd)):
                parser.error("demo uses fixed synthetic parameters")
            result = score(demo(42), 42, 60, 1)
        else:
            if None in (args.seed, args.seconds):
                parser.error("supply --seed and --seconds, optionally --usd")
            with args.results.open(encoding="utf-8-sig") as stream:
                result = score(map(json.loads, stream), args.seed, args.seconds, args.usd)
        print(json.dumps({"synthetic": args.demo, **result}, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
