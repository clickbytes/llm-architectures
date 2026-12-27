"""Draw the figures of the size comparison from its table of sessions. Needs matplotlib.

    python -B -m benchmark.pilot_figures sessions.csv analysis
    python -B -m benchmark.pilot_figures --tools tool-sessions.csv analysis    # or advice-sessions.csv
    python -B -m benchmark.pilot_figures --paths path-sessions.csv analysis
    python -B -m benchmark.pilot_figures --varied varied-sessions.csv analysis    # or second-sessions.csv
    python -B -m benchmark.pilot_figures --reader analysis/results/size-reader.csv analysis
"""

import argparse
import csv
import math
from pathlib import Path

from benchmark import pilot_analysis as analysis, pilot_steps

COLORS = {analysis.LAYERS: "#257de0", analysis.SLICES: "#f47230"}
MARKS = {analysis.LAYERS: "o", analysis.SLICES: "D"}
NAMES = {analysis.LAYERS: "Layers", analysis.SLICES: "Slices"}
SIZES = {"small": "Small", "area": "Grown area", "large": "Large"}
ARMS = {"plain": "No tool", "advice": "Advice", "stockroom": "stockroom read", "codegraph": "CodeGraph"}
LAYOUTS = {analysis.LAYERS: "Layers", analysis.SLICES: "Slices", analysis.SHORT: "Slices, short paths"}
INK, QUIET, GRID = "#191919", "#666666", "#e4e4e4"


def frame(axes):
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_color(GRID)
    axes.tick_params(colors=QUIET, length=0, labelsize=9)


def by_layout(sessions):
    """The path series with its three layouts in the place of sizes, colored by design."""
    return {(task, repetition, design, analysis.LAYERS if design == analysis.LAYERS else analysis.SLICES): row
            for (task, repetition, _, design), row in sessions.items()}


def dots(sessions, axes, task, measure, scale, legend, places=SIZES):
    """Every session as one mark, the geometric mean as a line beside its value."""
    top, wide, named = 0, {key[2:] for key in sessions}, set()
    for place, size in enumerate(places):
        for shift, design in ((-.17, analysis.LAYERS), (.17, analysis.SLICES)):
            values = [row[measure] / scale for (t, _, s, d), row in sorted(sessions.items())
                      if (t, s, d) == (task, size, design) and row[measure]]
            if not values:
                continue
            top = max(top, *values)
            alone = len({d for s, d in wide if s == size}) == 1
            x = place if alone else place + shift
            spread = [x + .1 * ((i % 5) - 2) / 2.5 for i in range(len(values))]
            axes.scatter(spread, values, s=30, marker=MARKS[design], color=COLORS[design], alpha=.75, edgecolors="white",
                         linewidths=.8, zorder=3, label=NAMES[design] if legend and design not in named else None)
            named.add(design)
            middle = math.exp(sum(map(math.log, values)) / len(values))
            axes.plot([x - .14, x + .14], [middle] * 2, color=INK, linewidth=2, zorder=4)
            axes.annotate(f"{middle:.0f}", (x, max(values)), xytext=(0, 6), textcoords="offset points",
                          ha="center", fontsize=9, color=INK)
    axes.set_xticks(range(len(places)), places.values())
    axes.set_xlim(-.5, len(places) - .5)
    axes.grid(axis="y", color=GRID, linewidth=.8)
    axes.set_axisbelow(True)
    axes.set_title(task, loc="left", fontsize=10, color=INK)
    frame(axes)
    return top


def sessions_figure(sessions, target, measure="tokens", scale=1000, unit="Thousand tokens per session", places=SIZES):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    figure, axes = pyplot.subplots(1, 2, figsize=(8, 3.8), sharey=True)
    tops = []
    for panel, task in zip(axes, analysis.LOCAL):
        tops.append(dots(sessions, panel, task, measure, scale, panel is axes[0], places))
    # Both panels share the axis, so the highest session of either decides. No session may fall outside.
    axes[0].set_ylim(0, max(tops) * 1.12)
    axes[0].set_ylabel(unit, color=QUIET, fontsize=9)
    figure.legend(loc="upper right", ncols=2, frameon=False, fontsize=9, labelcolor=INK)
    figure.tight_layout(rect=(0, 0, 1, .95))
    figure.savefig(target, dpi=200, facecolor="white", metadata={"Software": None})
    pyplot.close(figure)


def savings_figure(report, target):
    """Saving of slices with its 95% interval at both sizes, one row per measure."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    titles = dict(tokens="All tokens", requests="Requests", read_before_edit="Tokens added before the first edit",
                  output_tokens="Output tokens", dollars="List price", seconds="Duration")
    rows = [report["main"], *(m for m in report["measures"] if m)]
    figure, axes = pyplot.subplots(figsize=(8, 3.6))
    shades = {"small": "#8a8a8a", "large": INK}
    for place, row in enumerate(rows):
        for shift, size in ((-.15, "small"), (.15, "large")):
            middle, low, high = (100 * v for v in row["saving"][size])
            axes.plot([low, high], [place + shift] * 2, color=shades[size], linewidth=2, solid_capstyle="round")
            axes.scatter([middle], [place + shift], s=46, color=shades[size], edgecolors="white", linewidths=1, zorder=3,
                         marker="o" if size == "small" else "s", label=None if place else SIZES[size])
            axes.annotate(f"{middle:.0f}%", (high, place + shift), xytext=(5, 0), textcoords="offset points", va="center",
                          fontsize=8.5, color=INK)
    axes.axvline(0, color=QUIET, linewidth=1)
    axes.set_yticks(range(len(rows)), [titles[r["measure"]] for r in rows])
    axes.invert_yaxis()
    axes.set_xlabel("Saving of slices over layers, percent, with 95% interval", color=QUIET, fontsize=9)
    axes.grid(axis="x", color=GRID, linewidth=.8)
    axes.set_axisbelow(True)
    frame(axes)
    axes.tick_params(axis="y", labelcolor=INK)
    figure.legend(loc="upper right", ncols=2, frameon=False, fontsize=9, labelcolor=INK)
    figure.tight_layout(rect=(0, 0, 1, .94))
    figure.savefig(target, dpi=200, facecolor="white", metadata={"Software": None})
    pyplot.close(figure)


KINDS = {"read": ("Source files", "#1baf7a"), "search": ("Search results", "#eda100"), "list": ("File lists", "#4a3aa7"),
         "tool": ("Navigation tool", "#e34948"), "failed": ("Refusals and errors", "#b5b5b5")}


def received_figure(rows, key, places, target):
    """Stacked bars: what reached the agent before its first edit, means over L1 and L2."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    figure, axes = pyplot.subplots(figsize=(8, 4))
    shown = [kind for kind in KINDS if any(row["characters_" + kind] for row in rows)]
    ticks, labels = [], []
    for place, (name, title) in enumerate(places.items()):
        for shift, design in ((-.2, analysis.LAYERS), (.2, analysis.SLICES)):
            row = next((r for r in rows if (r[key], r["design"]) == (name, design)), None)
            if not row:
                continue
            alone = sum(r[key] == name for r in rows) == 1
            x, base = place if alone else place + shift, 0
            for kind in shown:
                value = row["characters_" + kind] / 1000
                axes.bar(x, value, bottom=base, width=.34, color=KINDS[kind][1], edgecolor="white", linewidth=1.5, zorder=2,
                         label=KINDS[kind][0] if not ticks else None)
                if value >= 1.8:
                    axes.annotate(f"{value:.0f}" if value >= 10 else f"{value:.1f}", (x, base + value / 2), ha="center", va="center", fontsize=8.5,
                                  color=INK if kind in ("search", "read", "failed") else "white")
                base += value
            axes.annotate(f"{base:.0f}", (x, base), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=9.5, color=INK, fontweight="bold")
            ticks.append(x)
            labels.append(NAMES[design] + (f"\n{title}" if shift < 0 else "\n"))
    layouts = key == "layout"  # The names of the layouts say the design already.
    axes.set_xticks(ticks, list(places.values()) if layouts else [label.split("\n")[0] for label in labels])
    for place, title in enumerate(() if layouts else places.values()):
        axes.annotate(title, (place, 0), xycoords=("data", "axes fraction"), xytext=(0, -30), textcoords="offset points", ha="center", fontsize=10, color=INK)
    axes.set_ylabel("Thousand characters before the first edit", color=QUIET, fontsize=9)
    axes.grid(axis="y", color=GRID, linewidth=.8)
    axes.set_axisbelow(True)
    axes.margins(y=.1)
    frame(axes)
    figure.legend(loc="upper center", ncols=len(shown), frameon=False, fontsize=9, labelcolor=INK)
    figure.tight_layout(rect=(0, .02, 1, .93))
    figure.savefig(target, dpi=200, facecolor="white", metadata={"Software": None})
    pyplot.close(figure)


def received(sessions):
    steps = sessions.with_name(sessions.name.replace("sessions", "steps"))
    with steps.open(encoding="utf-8") as lines, sessions.open(encoding="utf-8") as told:
        return list(pilot_steps.report(lines, told))


def reader_figure(rows, target):
    """Two panels of bars, means of L1 and L2: what following names opens and what a broad search returns."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    names = {"small": "Small\n{} lines", "area": "Grown area\n{} lines", "large": "Large\n{} lines"}
    figure, axes = pyplot.subplots(1, 2, figsize=(8, 3.8))
    for panel, column, title in zip(axes, ("characters", "broad"), ("Files opened by following names from the route",
                                                                    "Text returned by one broad search")):
        for shift, design in ((-.19, analysis.LAYERS), (.19, analysis.SLICES)):
            for place, size in enumerate(names):
                values = [int(row[column]) / 1000 for row in rows if (row["size"], row["design"]) == (size, design)]
                middle = sum(values) / len(values)
                panel.bar(place + shift, middle, width=.35, color=COLORS[design], zorder=2,
                          label=NAMES[design] if panel is axes[0] and not place else None)
                panel.annotate(f"{middle:.1f}" if middle < 10 else f"{middle:.0f}", (place + shift, middle), xytext=(0, 4),
                               textcoords="offset points", ha="center", fontsize=9, color=INK)
        lines = {size: round(sum(int(row["lines"]) for row in rows if row["size"] == size)
                             / sum(row["size"] == size for row in rows), -1 if size == "small" else -2) for size in names}
        panel.set_xticks(range(len(names)), [label.format(f"{lines[size]:,.0f}") for size, label in names.items()])
        panel.set_title(title, loc="left", fontsize=10, color=INK)
        panel.grid(axis="y", color=GRID, linewidth=.8)
        panel.set_axisbelow(True)
        panel.margins(y=.12)
        frame(panel)
    axes[0].set_ylabel("Thousand characters", color=QUIET, fontsize=9)
    figure.legend(loc="upper right", ncols=2, frameon=False, fontsize=9, labelcolor=INK)
    figure.tight_layout(rect=(0, 0, 1, .93))
    figure.savefig(target, dpi=200, facecolor="white", metadata={"Software": None})
    pyplot.close(figure)


def varied_figure(found, target):
    """The ratio of every task as a mark on a log axis, by kind of task, and the mean of each group with its interval."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, NullLocator
    from benchmark.pilot_tables import KINDS
    shown = [kind for kind in KINDS if any(row["kind"] == kind for row in found["tasks"].values())]
    lines = []  # text, marks, interval
    for group, title, kinds in (("main", "All local tasks", shown[:5]), ("spread", "All spread tasks", shown[5:])):
        if not found[group]:
            continue
        lines.append((title, [], found[group]["saving"]))
        for kind in kinds:
            lines.append((KINDS[kind].capitalize(), [1 - row["saving"] for row in found["tasks"].values() if row["kind"] == kind], None))
    figure, axes = plt.subplots(figsize=(8, .42 * len(lines) + 1.2), dpi=200)
    for at, (title, marks, interval) in enumerate(lines):
        y = len(lines) - at
        if interval:
            middle, low, high = (1 - value for value in interval)
            axes.plot([low, high], [y, y], color=INK, linewidth=2, zorder=3)
            axes.scatter([middle], [y], s=60, color=INK, zorder=4)
            axes.annotate(f"{100 * (middle - 1):+.0f}%", (middle, y), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=9, color=INK)
        axes.scatter(marks, [y] * len(marks), s=36, marker="D", color=COLORS[analysis.SLICES], alpha=.8, edgecolors="white", linewidths=.8, zorder=3)
    axes.set_yticks([len(lines) - at for at in range(len(lines))], [title for title, *_ in lines])
    for label, (_, _, interval) in zip(axes.get_yticklabels(), lines):
        label.set_color(INK)
        label.set_fontweight("bold" if interval else "normal")
    axes.set_xscale("log")
    ends = [value for _, marks, _ in lines for value in marks] + [1 - v for *_, i in lines if i for v in i]
    ticks = [t for t in (.25, .4, .5, .6, .7, .8, .9, 1, 1.15, 1.3, 1.5, 1.75, 2, 2.5, 3, 4, 6) if min(ends) * .9 <= t <= max(ends) * 1.1]
    axes.xaxis.set_major_locator(FixedLocator(ticks))
    axes.xaxis.set_minor_locator(NullLocator())
    axes.set_xticklabels(["same" if t == 1 else f"{100 * (t - 1):+.0f}%" for t in ticks])
    axes.set_xlim(min(ends) * .9, max(ends) * 1.1)
    axes.axvline(1, color=QUIET, linewidth=1, zorder=1)
    axes.grid(axis="x", color=GRID, linewidth=.8)
    axes.set_axisbelow(True)
    axes.set_ylim(.4, len(lines) + .8)
    axes.set_xlabel("Tokens of slices against layers", color=QUIET, fontsize=9)
    frame(axes)
    axes.tick_params(axis="y", labelcolor=INK)
    figure.tight_layout()
    figure.savefig(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sessions", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--tools", action="store_true", help="the series with navigation tools")
    parser.add_argument("--paths", action="store_true", help="the series with shorter paths")
    parser.add_argument("--varied", action="store_true", help="a series with many different tasks")
    parser.add_argument("--reader", action="store_true", help="the mechanical reader, without sessions")
    args = parser.parse_args()
    if args.reader:
        with args.sessions.open(encoding="utf-8") as lines:
            reader_figure(list(csv.DictReader(lines)), args.folder / "size-reader.png")
        return
    with args.sessions.open(encoding="utf-8") as lines:
        sessions = analysis.load(lines, "arm" if args.tools else "size")
    if args.varied:
        varied_figure(analysis.varied_report(sessions), args.folder / f"{args.sessions.name.split('-')[0]}-tokens.png")
        return
    if args.tools:
        arms, prefix = {arm: name for arm, name in ARMS.items() if arm in {key[2] for key in sessions}}, args.sessions.name.split("-")[0]
        sessions_figure(sessions, args.folder / f"{prefix}-tokens.png", places=arms)
        received_figure(received(args.sessions), "arm", arms, args.folder / f"{prefix}-received.png")
        return
    if args.paths:
        sessions_figure(by_layout(sessions), args.folder / "path-tokens.png", places=LAYOUTS)
        rows = [dict(row, layout=row["design"], design=analysis.LAYERS if row["design"] == analysis.LAYERS else analysis.SLICES)
                for row in received(args.sessions)]
        received_figure(rows, "layout", LAYOUTS, args.folder / "path-received.png")
        return
    sessions_figure(sessions, args.folder / "size-tokens.png")
    savings_figure(analysis.report(sessions), args.folder / "size-savings.png")
    received_figure(received(args.sessions), "size", SIZES, args.folder / "size-received.png")


if __name__ == "__main__":
    main()
