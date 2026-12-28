"""Compare designs and sizes in the recorded sessions of the size comparison. Written before any main session.

    python -B -m benchmark.pilot_analysis sessions.csv
    python -B -m benchmark.pilot_analysis --tools tool-sessions.csv
    python -B -m benchmark.pilot_analysis --paths path-sessions.csv

Every ratio is slices over layers between two sessions of the same task, repetition and size. A mean ratio is the
geometric mean over the pairs, with every task weighted equally. Intervals resample the repetitions within each task.
"""

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import defaultdict

LAYERS, SLICES, SHORT = "layered", "vertical-slice", "short-slice"
LOCAL, OTHERS = ("L1", "L2"), ("K1", "K2", "S1", "S2")
MEASURES = ("tokens", "requests", "read_before_edit", "output_tokens", "dollars", "seconds")


def number(text):
    return float(text) if text not in ("", "None", None) else None


def load(lines, by="size"):
    """One dictionary per session, keyed by task, repetition, size (or arm) and design. One that left its folder is refused."""
    found, codes = {}, defaultdict(set)
    for row in csv.DictReader(lines):
        codes[row["size"], row["design"]].add(row["source_sha256"])
        if len(codes[row["size"], row["design"]]) > 1:
            raise ValueError(f"{row['size']} {row['design']} ran on more than one version of the code")
        if int(row["outside"]):
            raise ValueError(f"{row['run']} reached outside its workspace: replace it before the analysis")
        made = {name: number(row[name]) for name in ("input_tokens", "output_tokens", "requests", "requests_before_edit",
                                                     "context_first", "context_at_edit", "dollars", "seconds",
                                                     "files_opened_before_edit", "searches_before_edit", "test_runs",
                                                     "tool_calls")}
        made["tokens"] = made["input_tokens"] + made["output_tokens"] if made["input_tokens"] is not None else None
        # Tokens that reached the model between its first request and the one that edits, its own words included.
        made["read_before_edit"] = (made["context_at_edit"] - made["context_first"]
                                    if made["context_at_edit"] is not None else None)
        made["accepted"] = row["accepted"] == "True"
        made["kind"], made["group"] = row.get("kind"), row.get("group")
        made["checks_timed_out"] = number(row.get("checks_timed_out")) or 0
        key = row["task"], int(row["repetition"]), row[by] or "plain", row["design"]
        if key in found:
            raise ValueError(f"two sessions for {key}")
        found[key] = made
    return found


def pairs(sessions, size, measure, tasks):
    """Log ratios slices over layers, by task and repetition. Pairs with a missing or zero value are left out."""
    logs = defaultdict(dict)
    for task, repetition, where, design in sessions:
        if where != size or design != SLICES or task not in tasks:
            continue
        ours = sessions[task, repetition, size, SLICES][measure]
        theirs = sessions.get((task, repetition, size, LAYERS), {}).get(measure)
        if ours and theirs and ours > 0 and theirs > 0:
            logs[task][repetition] = math.log(ours / theirs)
    return logs


def mean(values):
    return sum(values) / len(values)


def level(logs, drawn=None):
    """Mean of the task means. `drawn` names the repetitions to use, once per draw."""
    return mean([mean([found[r] for r in (drawn[task] if drawn else found)]) for task, found in sorted(logs.items())])


def interval(values):
    ordered = sorted(values)
    return ordered[int(.025 * len(ordered))], ordered[min(len(ordered) - 1, int(.975 * len(ordered)))]


def quantile(freedom, share=.975):
    """Student's t from the normal quantile, by the usual expansion. Off by less than 0.01 from 6 degrees on."""
    z = statistics.NormalDist().inv_cdf(share)
    return (z + (z ** 3 + z) / (4 * freedom) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * freedom ** 2)
            + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * freedom ** 3))


def by_t(changes):
    """A check of the bootstrap: mean of the task means with a t interval from the spread within tasks."""
    freedom = sum(len(found) - 1 for found in changes.values())
    if min(map(len, changes.values())) < 2:
        return None
    middle = mean([mean(found) for found in changes.values()])
    error = math.sqrt(sum(statistics.variance(found) / len(found) for found in changes.values())) / len(changes)
    reach = quantile(freedom) * error
    return middle, middle - reach, middle + reach


def saving(log):
    return 1 - math.exp(log)


def compare(sessions, measure, tasks, first="small", second="large", draws=10000, seed=1):
    """Saving of slices at two sizes and the change between them, using the repetitions that both sizes have."""
    a, b = pairs(sessions, first, measure, tasks), pairs(sessions, second, measure, tasks)
    shared = {task: sorted(a[task].keys() & b[task].keys()) for task in tasks if task in a and task in b}
    shared = {task: found for task, found in shared.items() if found}
    if not shared:
        return None
    a = {task: {r: a[task][r] for r in found} for task, found in shared.items()}
    b = {task: {r: b[task][r] for r in found} for task, found in shared.items()}
    rng = random.Random(seed)
    spread = dict(first=[], second=[], logs=[], points=[])
    for _ in range(draws):
        drawn = {task: rng.choices(found, k=len(found)) for task, found in shared.items()}
        x, y = level(a, drawn), level(b, drawn)
        spread["first"].append(saving(x))
        spread["second"].append(saving(y))
        spread["logs"].append(x - y)
        spread["points"].append(saving(y) - saving(x))
    x, y = level(a), level(b)
    changes = {task: [a[task][r] - b[task][r] for r in found] for task, found in shared.items()}
    planned = {(t, r) for t, r, s, _ in sessions if s == second and t in tasks}
    return dict(measure=measure, pairs=sum(map(len, shared.values())), planned=len(planned), sizes=[first, second],
                saving={first: (saving(x), *interval(spread["first"])), second: (saving(y), *interval(spread["second"]))},
                # Positive: slices save more at the second size.
                change_log=(x - y, *interval(spread["logs"])), change_log_t=by_t(changes),
                change_points=(saving(y) - saving(x), *interval(spread["points"])))


def calm(sessions):
    """The sessions without any pair in which a check of the agent ended on a time limit."""
    disturbed = {(task, repetition) for (task, repetition, *_), row in sessions.items() if row["checks_timed_out"]}
    return {key: row for key, row in sessions.items() if key[:2] not in disturbed}


def verdict(found):
    """The rule of I-0002, fixed before the sessions."""
    said = []
    if found["change_log"][1] > 0:
        said.append("supports a growing advantage")
    if found["change_points"][2] < .10:
        said.append("speaks against an advantage that matters")
    return " but ".join(said) or "inconclusive"


def cells(sessions):
    """Plain means and success for each task, size and design."""
    groups = defaultdict(list)
    for (task, _, size, design), row in sessions.items():
        groups[task, size, design].append(row)
    for key in sorted(groups):
        rows = groups[key]
        average = {name: round(mean([r[name] for r in rows if r[name] is not None]), 3 if name == "dollars" else 1)
                   for name in (*MEASURES, "requests_before_edit", "files_opened_before_edit", "test_runs", "tool_calls")
                   if any(r[name] is not None for r in rows)}
        yield dict(zip(("task", "size", "design"), key), sessions=len(rows), accepted=sum(r["accepted"] for r in rows), **average)


def success(sessions, tasks):
    """Accepted sessions and tokens of all sessions per accepted one, by size and design."""
    for size in sorted({key[2] for key in sessions}):
        for design in (LAYERS, SLICES):
            rows = [r for (task, _, s, d), r in sessions.items() if s == size and d == design and task in tasks]
            if rows:
                good = sum(r["accepted"] for r in rows)
                yield dict(size=size, design=design, sessions=len(rows), accepted=good,
                           tokens_per_accepted=round(sum(r["tokens"] or 0 for r in rows) / good) if good else None)


def gain(sessions, measure, arm, designs=(LAYERS, SLICES), draws=10000, seed=1, over="plain"):
    """Saving of an arm over the sessions of another, usually plain ones, of the same task, repetition and design. Each task and design weighs the same."""
    # The same pairing as for designs, with the arm in the place of slices and the other in that of layers.
    turned = {(f"{task} {design}", repetition, "one", SLICES if where == arm else LAYERS): row
              for (task, repetition, where, design), row in sessions.items() if where in (arm, over) and design in designs}
    strata = sorted({key[0] for key in turned})
    logs = {name: found for name, found in pairs(turned, "one", measure, strata).items() if found}
    if not logs:
        return None
    rng, savings = random.Random(seed), []
    for _ in range(draws):
        savings.append(saving(level(logs, {name: rng.choices(sorted(found), k=len(found)) for name, found in logs.items()})))
    return dict(measure=measure, arm=arm, over=over, designs=list(designs), pairs=sum(map(len, logs.values())),
                saving=(saving(level(logs)), *interval(savings)))


def contrast(sessions, measure, ours, theirs, tasks=LOCAL, draws=10000, seed=1):
    """Saving of one design over another at one size, in pairs of one task and repetition, each task weighted equally."""
    turned = {(task, repetition, "one", SLICES if design == ours else LAYERS): row
              for (task, repetition, _, design), row in sessions.items() if design in (ours, theirs)}
    logs = {task: found for task, found in pairs(turned, "one", measure, tasks).items() if found}
    if not logs:
        return None
    rng, savings = random.Random(seed), []
    for _ in range(draws):
        savings.append(saving(level(logs, {task: rng.choices(sorted(found), k=len(found)) for task, found in logs.items()})))
    return dict(measure=measure, ours=ours, theirs=theirs, tasks=list(tasks), pairs=sum(map(len, logs.values())),
                saving=(saving(level(logs)), *interval(savings)))


def path_verdict(found):
    """The rule of I-0004, fixed before the sessions. It reads a saving and not a change of savings."""
    said = []
    if found["saving"][1] > 0:
        said.append("supports that it saves tokens")
    if found["saving"][2] < .10:
        said.append("speaks against a saving that matters")
    return " but ".join(said) or "inconclusive"


def path_report(sessions, draws=10000):
    order = (SHORT, SLICES), (SHORT, LAYERS), (SLICES, LAYERS)
    made = dict(main=[contrast(sessions, "tokens", *pair, tasks, draws) for pair in order for tasks in (LOCAL, *((t,) for t in LOCAL))])
    made["verdicts"] = [path_verdict(row) for row in made["main"][::3][:2]]
    made["measures"] = [contrast(sessions, m, SHORT, SLICES, draws=draws) for m in MEASURES[1:]]
    made["cells"] = list(cells(sessions))
    # Added after the result was known: the first comparison without pairs in which a check ended on a time limit.
    late = {(task, repetition, design) for (task, repetition, _, design), row in sessions.items() if row.get("checks_timed_out")}
    made["calm"] = contrast({key: row for key, row in sessions.items()
                             if not {(key[0], key[1], design) for design in (SHORT, SLICES)} & late}, "tokens", SHORT, SLICES, draws=draws)
    return rounded(made)


def together(series, draws=10000):
    """Plain slices over layers in all fresh sessions of the large service. Not planned, so it decides nothing."""
    every = {(task, (at, repetition), "large", design): row for at, sessions in enumerate(series)
             for (task, repetition, where, design), row in sessions.items() if where in ("large", "plain") and design in (LAYERS, SLICES)}
    return rounded([contrast(every, "tokens", SLICES, LAYERS, tasks, draws) for tasks in (LOCAL, *((t,) for t in LOCAL))])


def across_tasks(sessions, measure, keep):
    """Slices over layers with the task as the unit: mean of the task means and a t interval from their spread."""
    logs = pairs(sessions, "large", measure, {task for (task, *_), row in sessions.items() if keep(row)})
    means = {task: mean(list(found.values())) for task, found in logs.items()}
    if len(means) < 3:
        return None
    middle, spread = mean(list(means.values())), statistics.stdev(means.values())
    error = spread / math.sqrt(len(means))
    reach = quantile(len(means) - 1) * error
    return dict(measure=measure, tasks=len(means), pairs=sum(map(len, logs.values())), spread=spread, log=middle, error=error,
                better=sum(value < 0 for value in means.values()), saving=(saving(middle), saving(middle + reach), saving(middle - reach)))


def varied_report(sessions):
    """The rule of I-0006, fixed before the sessions: tokens on the local tasks. Everything else is descriptive."""
    groups = {name: (lambda row, name=name: row["group"] == name) for name in ("local", "spread")}
    made = dict(main=across_tasks(sessions, "tokens", groups["local"]))
    made["verdict"] = path_verdict(made["main"]) if made["main"] else None
    made["spread"] = across_tasks(sessions, "tokens", groups["spread"])
    # Added after a review: the reports are the only cards with an address and the only kind that cost slices much more.
    made["without_reports"] = across_tasks(sessions, "tokens", lambda row: row["group"] == "local" and row["kind"] != "report")
    if made["main"] and made["spread"]:
        one, two = made["spread"], made["main"]
        error = math.hypot(one["error"], two["error"])
        freedom = error ** 4 / (one["error"] ** 4 / (one["tasks"] - 1) + two["error"] ** 4 / (two["tasks"] - 1))
        middle, reach = one["log"] - two["log"], quantile(freedom) * error
        # How many times more slices cost against layers on spread tasks than on local ones.
        made["apart"] = [math.exp(x) for x in (middle, middle - reach, middle + reach)]
    made["measures"] = {name: [across_tasks(sessions, m, keep) for m in MEASURES[1:]] for name, keep in groups.items()}
    made["kinds"] = {kind: across_tasks(sessions, "tokens", lambda row, kind=kind: row["kind"] == kind)
                     for kind in dict.fromkeys(row["kind"] for row in sessions.values())}
    made["tasks"] = {task: dict(kind=next(row["kind"] for (t, *_), row in sessions.items() if t == task),
                                saving=saving(mean(list(found.values()))),
                                accepted={d: [row["accepted"] for (t, _, _, design), row in sorted(sessions.items()) if t == task and design == d]
                                          for d in (LAYERS, SLICES)})
                     for task, found in sorted(pairs(sessions, "large", "tokens", {key[0] for key in sessions}).items())}
    made["success"] = {name: {d: [sum(row["accepted"] for key, row in sessions.items() if key[3] == d and keep(row)),
                                  sum(key[3] == d and keep(row) for key, row in sessions.items())] for d in (LAYERS, SLICES)}
                       for name, keep in groups.items()}
    return rounded(made)


def calm_gain(sessions, arm, draws=10000):
    """The saving of an arm without the pairs in which a check of the agent ended on a time limit."""
    both = {key: row for key, row in sessions.items() if key[2] in (arm, "plain")}
    disturbed = {(task, repetition, design) for (task, repetition, _, design), row in both.items() if row["checks_timed_out"]}
    return gain({key: row for key, row in both.items() if (key[0], key[1], key[3]) not in disturbed}, "tokens", arm, draws=draws)


def tool_report(sessions, draws=10000):
    arms = sorted({key[2] for key in sessions} - {"plain"})
    made = dict(gains=[gain(sessions, m, arm, designs, draws) for arm in arms for m in MEASURES
                       for designs in ((LAYERS, SLICES), (LAYERS,), (SLICES,)) if m in ("tokens", "requests") or len(designs) == 2])
    # Added after the result was known.
    made["tasks"] = [(task, gain({key: row for key, row in sessions.items() if key[0] == task}, "tokens", arm, draws=draws))
                     for arm in arms for task in LOCAL]
    if "advice" in arms:
        made["over_advice"] = [gain(sessions, m, "stockroom", designs, draws, over="advice") for m in ("tokens", "requests")
                               for designs in ((LAYERS, SLICES), (LAYERS,), (SLICES,))]
        made["verdicts"] = [path_verdict(gain(sessions, "tokens", "advice", draws=draws)), path_verdict(made["over_advice"][0])]
    made["calm"] = [calm_gain(sessions, arm, draws) for arm in arms]
    made["designs"] = [compare(sessions, "tokens", LOCAL, "plain", arm, draws) for arm in arms]
    made["success"] = list(success(sessions, LOCAL))
    made["cells"] = list(cells(sessions))
    return rounded(made)


def rounded(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    return [rounded(v) for v in value] if isinstance(value, (list, tuple)) else value


def report(sessions, draws=10000):
    main = compare(sessions, "tokens", LOCAL, draws=draws)
    made = dict(main=main, verdict=verdict(main) if main else None)
    made["measures"] = [compare(sessions, m, LOCAL, draws=draws) for m in MEASURES[1:]]
    # Added after an independent reading of the finished series. The rule judges both tasks together.
    made["tasks"] = {task: compare(sessions, "tokens", (task,), draws=draws) for task in LOCAL}
    made["calm"] = compare(calm(sessions), "tokens", LOCAL, draws=draws)
    made["area"] = [found for m in ("tokens", "read_before_edit") for second in ("area", "large")
                    if (found := compare(sessions, m, LOCAL, "small" if second == "area" else "area", second, draws))]
    made["others"] = [found for m in ("tokens", "requests", "read_before_edit") if (found := compare(sessions, m, OTHERS, draws=draws))]
    made["success"] = dict(local=list(success(sessions, LOCAL)), others=list(success(sessions, OTHERS)))
    made["cells"] = list(cells(sessions))
    return rounded(made)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sessions", type=argparse.FileType("r", encoding="utf-8"))
    parser.add_argument("--tools", action="store_true", help="the series with navigation tools")
    parser.add_argument("--paths", action="store_true", help="the series with shorter paths")
    parser.add_argument("--varied", action="store_true", help="the series with many different tasks")
    args = parser.parse_args()
    if args.varied:
        json.dump(varied_report(load(args.sessions)), sys.stdout, indent=1)
        return
    if args.paths:
        json.dump(path_report(load(args.sessions)), sys.stdout, indent=1)
        return
    json.dump(tool_report(load(args.sessions, "arm")) if args.tools else report(load(args.sessions)), sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
