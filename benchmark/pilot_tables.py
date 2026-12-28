"""Write every table of the size, tool, path and advice series from their session files.

    python -B -m benchmark.pilot_tables analysis/results > analysis/results/pilot.md

The folder holds size-sessions.csv and size-steps.csv, and the same files for "tool", "path" and "advice" once those series have run.
"""

import argparse
import csv
import math
import statistics
import sys
from pathlib import Path

from benchmark import pilot_analysis as analysis, pilot_steps

DESIGN = {analysis.LAYERS: "layers", analysis.SLICES: "slices"}
EVERY = DESIGN | {analysis.SHORT: "slices, short paths"}
ARMS = {"plain": "no tool", "advice": "advice", "stockroom": "`stockroom read`", "codegraph": "`codegraph explore`"}
MEASURE = dict(tokens="All tokens", requests="Requests", read_before_edit="Tokens added before the first edit",
               output_tokens="Output tokens", dollars="List price", seconds="Duration")
RECEIVED = dict(list="File lists", search="Search results", read="Source", tool="Tool output", failed="Refusals and errors")


def percent(found):
    middle, low, high = (round(100 * value) + 0 for value in found)
    return f"{middle}% ({low}% to {high}%)"


def accepted(rows):
    again = sum(int(row["graded_again"]) for row in rows)
    note = f", {again} of them graded twice because the service started too slowly the first time" if again else ""
    return f"{sum(row['accepted'] == 'True' for row in rows)} accepted{note}"


def table(head, rows):
    yield ""
    yield "| " + " | ".join(head) + " |"
    yield "|" + "---|" * len(head)
    for row in rows:
        yield "| " + " | ".join(str(cell) for cell in row) + " |"
    yield ""


def changes(rows, first, second):
    return table(["Measure", "Pairs", f"Saving of slices, {first}", f"Saving of slices, {second}", "Change in points"],
                 [[MEASURE[row["measure"]], f"{row['pairs']} of {row['planned']}", *(percent(row["saving"][size]) for size in row["sizes"]),
                   percent(row["change_points"]).replace("%", "")] for row in rows])


def cells(rows, column, names):
    return table(["Task", column, "Design", "Accepted", "Tokens", "Requests", "before the first edit", "Files opened before it",
                  "Output tokens", "USD", "Seconds"],
                 [[row["task"], names.get(row["size"], row["size"]), EVERY[row["design"]], f"{row['accepted']} of {row['sessions']}",
                   f"{row['tokens']:,.0f}", f"{row['requests']:.1f}", f"{row['requests_before_edit']:.1f}", f"{row['files_opened_before_edit']:.1f}",
                   f"{row['output_tokens']:,.0f}", f"{row['dollars']:.3f}", f"{row['seconds']:.0f}"] for row in rows])


def received(folder, prefix, column, key, names):
    with (folder / f"{prefix}-steps.csv").open(encoding="utf-8") as steps, (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as sessions:
        rows = list(pilot_steps.report(steps, sessions))
    return table([column, "Design", "Input tokens", "first context sent again", "added context sent again", "share sent before the first edit",
                  *(f"{name}, characters" for name in RECEIVED.values())],
                 [[names.get(row[key], row[key]), EVERY[row["design"]], f"{row['input']:,.0f}", f"{row['first_context_again']:,.0f}", f"{row['growth']:,.0f}",
                   f"{100 * row['share_until_edit']:.0f}%", *(f"{row['characters_' + kind]:,.0f}" for kind in RECEIVED)] for row in rows])


def by_task(folder, prefix, size):
    """What each task alone brought to the agent before its first edit, in thousand characters."""
    for task in analysis.LOCAL:
        with (folder / f"{prefix}-steps.csv").open(encoding="utf-8") as steps, (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as sessions:
            for row in pilot_steps.report(steps, sessions, (task,)):
                if row["size"] == size:
                    counts = [row["characters_" + kind] / 1000 for kind in ("read", "search", "list", "failed")]
                    yield [task, EVERY[row["design"]], *(f"{n:.1f}" for n in counts), f"{sum(counts):.1f}"]


def growth(sessions):
    """A session of a larger size over that of the small one, geometric mean over the shared repetitions, both tasks weighted equally."""
    for size in ("area", "large"):
        for design, name in DESIGN.items():
            made = []
            for measure in ("tokens", "requests", "dollars"):
                logs = {task: [math.log(row[measure] / sessions[task, repetition, "small", design][measure])
                               for (t, repetition, s, d), row in sessions.items() if (t, s, d) == (task, size, design)] for task in analysis.LOCAL}
                made.append(math.exp(statistics.fmean(map(statistics.fmean, logs.values()))))
            yield [size, name, sum(map(len, logs.values())), *(f"{factor:.2f}" for factor in made)]


def size_series(folder, draws):
    with (folder / "size-sessions.csv").open(encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    with (folder / "size-sessions.csv").open(encoding="utf-8") as lines:
        sessions = analysis.load(lines)
    found = analysis.report(sessions, draws)
    main = found["main"]
    yield "## Size series"
    yield ""
    yield (f"{len(rows)} sessions, {sum(float(row['dollars']) for row in rows):.2f} USD at list prices, "
           f"{accepted(rows)}. Local tasks L1 and L2. Intervals of 95%.")
    yield from changes([main, *(row for row in found["measures"] if row)], "small", "large")
    log, t = main["change_log"], main["change_log_t"]
    yield f"Change of the log ratio, tokens: {log[0]:.3f}, bootstrap {log[1]:.3f} to {log[2]:.3f}, t interval {t[1]:.3f} to {t[2]:.3f}."
    yield ""
    yield f"By the rule: **{found['verdict']}**."
    yield ""
    yield "Each task alone, all tokens. This table was added after the result was known:"
    yield from table(["Task", "Pairs", "Saving of slices, small", "Saving of slices, large", "Change in points", "Change of the log ratio, t interval"],
                     [[task, row["pairs"], *(percent(row["saving"][size]) for size in row["sizes"]), percent(row["change_points"]).replace("%", ""),
                       "{:.2f} ({:.2f} to {:.2f})".format(*row["change_log_t"])] for task, row in found["tasks"].items()])
    slow = [row for row in rows if int(row["checks_timed_out"])]
    calm = found["calm"]
    yield (f"On the busy computer a check of the agent ended on a time limit in {len(slow)} sessions, all large: "
           f"{sum(row['design'] == analysis.LAYERS for row in slow)} in layers and {sum(row['design'] == analysis.SLICES for row in slow)} in slices. "
           f"Without the pairs they belong to, {calm['pairs']} remain, also a look back: small {percent(calm['saving']['small'])}, "
           f"large {percent(calm['saving']['large'])}, change {percent(calm['change_points']).replace('%', '')} points.")
    yield ""
    yield "The same tasks at a larger size over the small one, as factors:"
    yield from table(["Size", "Design", "Sessions", "Tokens", "Requests", "List price"], growth(sessions))
    for design, name in DESIGN.items():
        seen = [float(row["service_seen_before_edit"]) for row in rows
                if row["size"] == "small" and row["design"] == design and row["task"] in analysis.LOCAL and row["service_seen_before_edit"]]
        yield f"Median share of the small service read before the first edit, {name}: {100 * statistics.median(seen):.0f}% of {len(seen)} sessions."
    yield ""
    yield "Through the middle size, the grown inventory area alone:"
    yield from table(["Measure", "Step", "Pairs", "Saving before", "Saving after", "Change in points"],
                     [[MEASURE[row["measure"]], " to ".join(row["sizes"]), row["pairs"], *(percent(row["saving"][size]) for size in row["sizes"]),
                       percent(row["change_points"]).replace("%", "")] for row in found["area"]])
    yield "Cards K1, K2, S1 and S2, without a verdict:"
    yield from changes(found["others"], "small", "large")
    yield "Means per cell:"
    yield from cells(found["cells"], "Size", {})
    yield "What the input consists of, means over L1 and L2. The kinds count what reached the agent before its first edit:"
    yield from received(folder, "size", "Size", "size", {})
    yield "The same characters for each task alone at the large size, in thousands:"
    yield from table(["Task", "Design", "Source", "Search results", "File lists", "Refusals and errors", "Together"], by_task(folder, "size", "large"))


def tool_series(folder, draws, prefix="tool", title="Tool"):
    with (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    with (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as lines:
        found = analysis.tool_report(analysis.load(lines, "arm"), draws)
    yield f"## {title} series, large services only"
    yield ""
    yield (f"{len(rows)} sessions, {sum(float(row['dollars']) for row in rows):.2f} USD at list prices, "
           f"{accepted(rows)}. Saving against sessions without a tool.")
    yield from table(["Tool", "Measure", "Designs", "Pairs", "Saving of the tool"],
                     [[ARMS[row["arm"]], MEASURE[row["measure"]], " and ".join(DESIGN[d] for d in row["designs"]), row["pairs"], percent(row["saving"])]
                      for row in found["gains"] if row])
    if "over_advice" in found:
        yield "The tool against the advice:"
        yield from table(["Measure", "Designs", "Pairs", "Saving of `stockroom read` over advice"],
                         [[MEASURE[row["measure"]], " and ".join(DESIGN[d] for d in row["designs"]), row["pairs"], percent(row["saving"])] for row in found["over_advice"] if row])
        yield f"By the rule, advice over no advice: **{found['verdicts'][0]}**. The tool over advice: **{found['verdicts'][1]}**."
        yield ""
    yield "Each task alone, all tokens, both designs. This table was added after the result was known:"
    yield from table(["Tool", "Task", "Pairs", "Saving of the tool"], [[ARMS[row["arm"]], task, row["pairs"], percent(row["saving"])] for task, row in found["tasks"] if row])
    slow = {arm: sum(int(row["checks_timed_out"]) > 0 for row in rows if (row["arm"] or "plain") == arm) for arm in ARMS if arm in {row["arm"] or "plain" for row in rows}}
    yield ("On the busy computer a check of the agent ended on a time limit in some sessions: " + ", ".join(f"{ARMS[arm]} {n}" for arm, n in slow.items())
           + ". Saving without the pairs they belong to, also a look back: "
           + ", ".join(f"{ARMS[row['arm']]} {percent(row['saving'])} in {row['pairs']} pairs" for row in found["calm"] if row) + ".")
    yield ""
    yield "Saving of slices over layers within each arm:"
    yield from table(["Tool", "Pairs", "No tool", "With the tool", "Change in points"],
                     [[ARMS[row["sizes"][1]], row["pairs"], *(percent(row["saving"][arm]) for arm in row["sizes"]),
                       percent(row["change_points"]).replace("%", "")] for row in found["designs"]])
    used = {}
    for row in rows:
        used.setdefault(row["arm"], []).append(int(row["tool_calls"]))
    yield "Calls of the tool per session, median and range: " + ", ".join(
        f"{ARMS[arm]} {statistics.median(n):.0f} ({min(n)} to {max(n)})" for arm, n in sorted(used.items()) if arm not in ("", "plain")) + "."
    yield ""
    yield "Means per cell:"
    yield from cells(found["cells"], "Tool", ARMS)
    yield "What the input consists of, means over L1 and L2:"
    yield from received(folder, prefix, "Tool", "arm", ARMS)


def path_series(folder, draws):
    with (folder / "path-sessions.csv").open(encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    with (folder / "path-sessions.csv").open(encoding="utf-8") as lines:
        found = analysis.path_report(analysis.load(lines), draws)
    yield "## Path series, large services only"
    yield ""
    yield (f"{len(rows)} sessions, {sum(float(row['dollars']) for row in rows):.2f} USD at list prices, "
           f"{accepted(rows)}. All tokens, intervals of 95%.")
    yield from table(["Comparison", "Tasks", "Pairs", "Saving"],
                     [[f"{EVERY[row['ours']]} over {EVERY[row['theirs']]}", " and ".join(row["tasks"]), row["pairs"], percent(row["saving"])]
                      for row in found["main"] if row])
    yield f"By the rule, short over long paths: **{found['verdicts'][0]}**. Short paths over layers: **{found['verdicts'][1]}**."
    yield ""
    yield (f"Without pairs in which a check of the agent ended on a time limit, short over long paths: {percent(found['calm']['saving'])} "
           f"in {found['calm']['pairs']} pairs.")
    yield ""
    yield "Short over long paths in other measures:"
    yield from table(["Measure", "Pairs", "Saving"], [[MEASURE[row["measure"]], row["pairs"], percent(row["saving"])] for row in found["measures"] if row])
    yield "Means per cell:"
    yield from cells(found["cells"], "Size", {})
    yield "What the input consists of, means over L1 and L2:"
    yield from received(folder, "path", "Size", "size", {})


def all_series(folder, draws):
    series = []
    for name, by in (("size", "size"), ("tool", "arm"), ("path", "size")):
        with (folder / f"{name}-sessions.csv").open(encoding="utf-8") as lines:
            series.append(analysis.load(lines, by))
    yield "## Slices over layers in the large service, the first three series together"
    yield ""
    yield "All sessions without a tool and with the usual paths, all tokens. This was not planned before the results."
    yield from table(["Tasks", "Pairs", "Saving"], [[" and ".join(row["tasks"]), row["pairs"], percent(row["saving"])]
                                                    for row in analysis.together(series, draws)])


KINDS = dict(limit="lower limit of a field", state="step from one more state", blocked="closed parent", maximum="at most three open",
             report="new small report", shown="field in every short form", freeze="changes only in the first state",
             journal="changes in the history")


def varied_series(folder, prefix, title, iteration):
    """Many tasks with the task as the unit, so nothing is drawn at random here."""
    with (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    with (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as lines:
        found = analysis.varied_report(analysis.load(lines))
    yield f"## {title}, large services only, {iteration}"
    yield ""
    models = " and ".join(sorted({f"{row['model']} in client {row['client']}" for row in rows}))
    yield (f"{len(rows)} sessions with {models}, {sum(float(row['dollars'] or 0) for row in rows):.2f} USD at list prices, {accepted(rows)}. "
           "Saving of slices over layers, the task as the unit, t intervals of 95%.")
    groups = dict(local="Local", spread="Spread over features")
    yield from table(["Tasks", "Number", "Cheaper in slices", "Saving in all tokens", "Accepted in layers", "Accepted in slices"],
                     [[groups[name], row["tasks"], row["better"], percent(row["saving"]),
                       *("{} of {}".format(*found["success"][name][design]) for design in (analysis.LAYERS, analysis.SLICES))]
                      for name, row in (("local", found["main"]), ("spread", found["spread"])) if row])
    yield f"By the rule, local tasks: **{found['verdict']}**."
    if found["without_reports"]:
        yield ""
        yield (f"Without the new reports, a look back: {percent(found['without_reports']['saving'])} over {found['without_reports']['tasks']} local tasks. "
               "Only their cards name an address.")
    if "apart" in found:
        yield ""
        yield "Slices over layers cost {:.2f} times as much on spread tasks as on local ones ({:.2f} to {:.2f}).".format(*found["apart"])
    yield ""
    yield "Local tasks in other measures:"
    yield from table(["Measure", "Tasks", "Saving"], [[MEASURE[row["measure"]], row["tasks"], percent(row["saving"])]
                                                      for row in found["measures"]["local"] if row])
    if (folder / f"{prefix}-steps.csv").exists():
        yield "Characters that reached the agent before its first edit, means per session:"
        lines = []
        for name, title in groups.items():
            tasks = tuple(sorted({row["task"] for row in rows if row["group"] == name}))
            with (folder / f"{prefix}-steps.csv").open(encoding="utf-8") as steps, (folder / f"{prefix}-sessions.csv").open(encoding="utf-8") as sessions:
                lines += [[title, EVERY[row["design"]], *(f"{row['characters_' + kind]:,.0f}" for kind in ("read", "search", "list", "failed"))]
                          for row in pilot_steps.report(steps, sessions, tasks)]
        yield from table(["Tasks", "Design", "Source", "Search results", "File lists", "Refusals and errors"], lines)
    yield "Every task:"
    yield from table(["Task", "Kind", "Saving", "Accepted in layers", "Accepted in slices"], [
        [task, KINDS[row["kind"]], f"{round(100 * row['saving'])}%", *(f"{sum(row['accepted'][d])} of {len(row['accepted'][d])}"
                                                                     for d in (analysis.LAYERS, analysis.SLICES))]
        for task, row in found["tasks"].items()])


VARIED = {"varied": ("Varied tasks", "I-0006"), "second": ("Varied tasks with a second agent", "I-0007")}


def document(folder, draws=10000):
    yield "# Results of all series with agents"
    yield ""
    yield "Written by `benchmark/pilot_tables.py`. Do not edit. The method is in [I-0002](../../iterations/I-0002.md), [I-0003](../../iterations/I-0003.md), [I-0004](../../iterations/I-0004.md) and [I-0006](../../iterations/I-0006.md)."
    yield ""
    yield from size_series(folder, draws)
    if (folder / "tool-sessions.csv").exists():
        yield from tool_series(folder, draws)
    if (folder / "path-sessions.csv").exists():
        yield from path_series(folder, draws)
    if (folder / "path-sessions.csv").exists() and (folder / "tool-sessions.csv").exists():
        yield from all_series(folder, draws)
    if (folder / "advice-sessions.csv").exists():
        yield from tool_series(folder, draws, "advice", "Advice")
    for prefix, words in VARIED.items():
        if (folder / f"{prefix}-sessions.csv").exists():
            yield from varied_series(folder, prefix, *words)


def text(folder, draws=10000):
    lines = [line for line in document(folder, draws)]
    # One empty line between blocks, none at the end.
    kept = [line for at, line in enumerate(lines) if line or (at and lines[at - 1])]
    return "\n".join(kept).rstrip("\n") + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.write(text(args.folder))


if __name__ == "__main__":
    main()
