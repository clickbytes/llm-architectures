"""Draw the figures of the size comparison from its table of sessions. Needs matplotlib.

    python -B -m benchmark.pilot_figures sessions.csv analysis
    python -B -m benchmark.pilot_figures --tools tool-sessions.csv analysis
    python -B -m benchmark.pilot_figures --reader analysis/results/size-reader.csv analysis
"""

import argparse
import csv
import math
from pathlib import Path

from benchmark import pilot_analysis as analysis

COLORS = {analysis.LAYERS: "#257de0", analysis.SLICES: "#f47230"}
MARKS = {analysis.LAYERS: "o", analysis.SLICES: "D"}
NAMES = {analysis.LAYERS: "Layers", analysis.SLICES: "Slices"}
SIZES = {"small": "Small", "area": "Grown area", "large": "Large"}
ARMS = {"plain": "No tool", "stockroom": "stockroom read", "codegraph": "CodeGraph"}
INK, QUIET, GRID = "#191919", "#666666", "#e4e4e4"


def frame(axes):
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_color(GRID)
    axes.tick_params(colors=QUIET, length=0, labelsize=9)


def dots(sessions, axes, task, measure, scale, legend, places=SIZES):
    """Every session as one mark, the geometric mean as a line beside its value."""
    top = 0
    for place, size in enumerate(places):
        for shift, design in ((-.17, analysis.LAYERS), (.17, analysis.SLICES)):
            values = [row[measure] / scale for (t, _, s, d), row in sorted(sessions.items())
                      if (t, s, d) == (task, size, design) and row[measure]]
            if not values:
                continue
            top = max(top, *values)
            x = place + shift
            spread = [x + .1 * ((i % 5) - 2) / 2.5 for i in range(len(values))]
            axes.scatter(spread, values, s=30, marker=MARKS[design], color=COLORS[design], alpha=.75, edgecolors="white",
                         linewidths=.8, zorder=3, label=NAMES[design] if legend and not place else None)
            middle = math.exp(sum(map(math.log, values)) / len(values))
            axes.plot([x - .14, x + .14], [middle] * 2, color=INK, linewidth=2, zorder=4)
            axes.annotate(f"{middle:.0f}", (x, max(values)), xytext=(0, 6), textcoords="offset points",
                          ha="center", fontsize=9, color=INK)
    axes.set_xticks(range(len(places)), places.values())
    axes.set_xlim(-.5, len(places) - .5)
    axes.set_ylim(0, top * 1.12)
    axes.grid(axis="y", color=GRID, linewidth=.8)
    axes.set_axisbelow(True)
    axes.set_title(task, loc="left", fontsize=10, color=INK)
    frame(axes)


def sessions_figure(sessions, target, measure="tokens", scale=1000, unit="Thousand tokens per session", places=SIZES):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    figure, axes = pyplot.subplots(1, 2, figsize=(8, 3.8), sharey=True)
    for panel, task in zip(axes, analysis.LOCAL):
        dots(sessions, panel, task, measure, scale, panel is axes[0], places)
    highest = max(panel.get_ylim()[1] for panel in axes)
    axes[0].set_ylim(0, highest)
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
    axes.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=INK)
    figure.tight_layout()
    figure.savefig(target, dpi=200, facecolor="white", metadata={"Software": None})
    pyplot.close(figure)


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


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sessions", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--tools", action="store_true", help="the series with navigation tools")
    parser.add_argument("--reader", action="store_true", help="the mechanical reader, without sessions")
    args = parser.parse_args()
    if args.reader:
        with args.sessions.open(encoding="utf-8") as lines:
            reader_figure(list(csv.DictReader(lines)), args.folder / "size-reader.png")
        return
    with args.sessions.open(encoding="utf-8") as lines:
        sessions = analysis.load(lines, "arm" if args.tools else "size")
    if args.tools:
        sessions_figure(sessions, args.folder / "tool-tokens.png", places=ARMS)
        return
    sessions_figure(sessions, args.folder / "size-tokens.png")
    savings_figure(analysis.report(sessions), args.folder / "size-savings.png")


if __name__ == "__main__":
    main()
