"""Print an offline HTML report from a scored pilot on stdin."""

import json
import math
import re
import sys
from html import escape

from benchmark.plan import AGENTS, DESIGNS, TASKS


GROUPS = {"all": "All changes", "L": "Local", "K": "Cross-module", "S": "Consistency"}
AGENT_NAMES = {"codex": "Codex", "claude-code": "Claude Code"}
FAILURES = {"integrity": "Integrity", "timeout": "Timeout", "budget": "Budget", "agent_error": "Agent error",
            "built": "Build", "acceptance": "Acceptance", "regression": "Regression"}
MISSING = "—"


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def number(value, spec, suffix="", prefix=""):
    return f"{prefix}{value:{spec}}{suffix}" if finite(value) else MISSING


def ratio(numerator, denominator):
    return f"{int(numerator)}/{int(denominator)}" if finite(numerator) and finite(denominator) else MISSING


def table(caption, headings, rows):
    title = escape(caption)
    parts = [f'<div class="table-wrap" role="region" aria-label="{title}" tabindex="0">',
             f"<table><caption>{title}</caption><thead><tr>"]
    parts.extend(f'<th scope="col">{escape(heading)}</th>' for heading in headings)
    parts.append("</tr></thead><tbody>")
    for label, values in rows:
        parts.append(f'<tr><th scope="row">{escape(label)}</th>'
                     + "".join(f"<td>{value}</td>" for value in values) + "</tr>")
    parts.append("</tbody></table></div>")
    return "\n".join(parts)


def efficiency_table(cells, agent, group):
    items = {design: cells[agent, design]["efficiency"][group] for design in DESIGNS}
    peak = max([1] + [item["tokens_per_success"] for item in items.values() if finite(item.get("tokens_per_success"))])
    rows = []
    for design, item in items.items():
        attempts = item["attempts"]
        tokens = item.get("tokens_per_success")
        volume = number(tokens, ",.0f")
        if finite(tokens) and tokens >= 0:
            volume = (f'<meter aria-label="Relative tokens per win in this table" '
                      f'min="0" max="1" value="{tokens / peak:.6f}"></meter>{volume}')
        rows.append((design, (ratio(item["successes"], attempts), number(item.get("strict_successes"), ",.0f"),
                              ratio(item.get("token_coverage"), attempts), volume,
                              number(item.get("seconds_per_success"), ",.1f"))))
    return table(f"{AGENT_NAMES[agent]} delivery", ("Architecture", "Wins", "Strict wins", "Usage captured",
                                                     "Tokens / win", "Seconds / win"), rows)


def diagnostics_table(cells, agent):
    rows = []
    for design in DESIGNS:
        cell = cells[agent, design]
        repeat = cell.get("repeat_success_rate")
        all_attempts = cell.get("all_attempts") or {}
        wall = all_attempts.get("wall_s") or {}
        over = cell.get("wall_overrun") or {}
        failures = [f"{escape(FAILURES.get(cause, cause))} {number(count, ',.0f')}"
                    for cause, count in sorted((cell.get("outcomes") or {}).items()) if cause != "success" and count]
        rows.append((design, (
            ratio(round(repeat * len(TASKS)), len(TASKS)) if finite(repeat) else MISSING,
            number(cell.get("usd_per_success"), ",.4f", prefix="$"),
            ratio(wall.get("n"), cell.get("n")), number(wall.get("median"), ",.1f"), number(wall.get("p90"), ",.1f"),
            ratio(cell.get("regressions"), cell.get("regression_evaluated")),
            " · ".join(failures) if failures else ("None" if cell.get("outcomes") else MISSING),
            ratio(over.get("n"), cell.get("n")), number(over.get("max_s"), ",.3f"),
        )))
    return table(f"{AGENT_NAMES[agent]} diagnostics across all attempts",
                 ("Architecture", "Tasks with 3/3 wins", "USD / win", "Wall times captured", "Median wall (s)",
                  "p90 wall (s)", "Regression failures / evaluated", "Failure causes",
                  "Over cap / attempts", "Max excess (s)"), rows)


def success_points(contrast, agent, group):
    if group == "all":
        return (contrast.get("mean_pp") or {}).get(agent)
    points = ((contrast.get("by_task_pp") or {}).get(agent) or {})
    if group in TASKS:
        return points.get(group)
    family = [points.get(task) for task in TASKS if task.startswith(group)]
    return sum(family) / len(family) if family and all(finite(value) for value in family) else None


def contrast_table(contrasts, group):
    rows = []
    for contrast in contrasts:
        points = {agent: success_points(contrast, agent, group) for agent in AGENTS}
        comparisons = contrast.get("token_comparison") or {}
        values = []
        for agent in AGENTS:
            comparison = ((comparisons.get(agent) or {}).get(group) or {})
            margin = comparison.get("within_success_margin")
            flag = ('<strong class="margin-loss">Loss exceeds margin</strong>' if margin is False
                    else "Within margin" if margin is True else MISSING)
            values.append(f"Success change {number(points[agent], '+.1f', ' pp')}<br>"
                          f"Token savings / win {number(comparison.get('saved_pct'), '+.1f', '%')}<br>{flag}")
        effect = (points["codex"] - points["claude-code"] if all(finite(point) for point in points.values()) else None)
        pair = f"{contrast['base']} → {contrast['target']}"
        rows.append((pair, (*values, number(effect, "+.1f", " pp"))))
    return table("Paired comparisons · 5 percentage point success margin",
                 ("Base → target", "Codex", "Claude Code", "Codex − Claude Code success change"), rows)


def sessions_table(sessions):
    rows = [(session["id"], (
        escape(FAILURES.get(session["outcome"], session["outcome"].capitalize())),
        number(session["input_tokens"], ",.0f"),
        number(session["model_requests"], ",.0f") if session["model_requests"] is not None else "unavailable",
        escape(session["model_requests_source"] or MISSING),
        number(session["input_tokens_per_request"], ",.0f"),
    )) for session in sessions]
    return table("Usage by session", ("Run", "Outcome", "Input tokens", "Model requests", "Counted from",
                                      "Mean input tokens / request"), rows)


def request_coverage(sessions):
    counts = []
    for agent in AGENTS:
        known = [session["model_requests"] is not None for session in sessions if session["agent"] == agent]
        counts.append(f"{AGENT_NAMES[agent]} {ratio(sum(known), len(known))}")
    return ", ".join(counts)


def render(report):
    configuration = report.get("config_sha256")
    if report.get("synthetic") is True:
        label = "Synthetic demonstration"
    elif report.get("synthetic") is False and isinstance(configuration, str) and re.fullmatch(r"[0-9a-f]{64}", configuration):
        label = "Captured pilot observations"
    else:
        label = "External data (unverified provenance)"
    if report.get("series") == "E000":
        raise ValueError("calibration is separate from the pilot")
    cells = {(c["agent"], c["architecture"]): c for c in report["cells"]}
    if set(cells) != {(agent, design) for agent in AGENTS for design in DESIGNS} or len(cells) != len(report["cells"]):
        raise ValueError("incomplete pilot")
    parts = ["""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stockroom | Feature delivery</title>
<style>
body{font:16px/1.5 system-ui;color:#162736;background:#f4f6fa;margin:4% auto;padding:0 4%;max-width:1080px}
h1{font-size:clamp(2rem,4vw,3rem);letter-spacing:-.04em;margin:.2em 0}
strong{color:#075b54}summary{cursor:pointer;font-size:1.2em;font-weight:650}
details{padding:1em;background:white;margin:1em 0;border:1px solid #dfe5eb;border-radius:12px}
.table-wrap{overflow-x:auto;margin:.8em 0}.table-wrap:focus-visible,summary:focus-visible{outline:2px solid #075b54}
table{width:100%;border-collapse:collapse;white-space:nowrap;margin-bottom:1em}
th,td{font-variant-numeric:tabular-nums;padding:.55em;text-align:right;border-bottom:1px solid #e4e9ef}
th:first-child{text-align:left}th[scope="col"]{white-space:normal}
caption{text-align:left;font-weight:bold;color:#075b54;white-space:normal}
meter{width:6em;margin-right:.6em;vertical-align:middle}.margin-loss{color:#972522}
</style></head><body><main>""", f"<strong>{label} · C# / Stockroom</strong>",
             "<h1>Tokens per delivered feature</h1>",
             "<p>Includes failed work. Compare designs within one agent and model. This pilot is descriptive, "
             "with six tasks and three repetitions per task. Dashes mark unavailable or undefined values.</p>",
             "<p>A loss of more than 5 percentage points exceeds the success margin. "
             "Negative token savings mean higher token use per win. Strict wins had zero assessed boundary violations.</p>"]
    contrasts = report.get("contrasts") or ()
    for group in (*GROUPS, *TASKS):
        open_attribute = " open" if group == "all" else ""
        parts.append(f'<details{open_attribute}><summary>{escape(GROUPS.get(group, group))}</summary>')
        if contrasts:
            parts.append(contrast_table(contrasts, group))
        for agent in AGENTS:
            parts.append(efficiency_table(cells, agent, group))
            if group == "all":
                parts.append(diagnostics_table(cells, agent))
        parts.append("</details>")
    sessions = report.get("sessions") or ()
    if sessions:
        parts.extend(["<details><summary>Sessions</summary>",
                      f"<p>Request counts: {request_coverage(sessions)}. Input includes instructions, "
                      "source and history, so its mean per request tends to grow with session length.</p>",
                      sessions_table(sessions), "</details>"])
    spend = number(report.get("usd"), ",.4f", prefix="$") if report.get("usd") is not None else "none"
    config = escape(str(configuration)) if configuration else "unavailable"
    parts.append(f"</main><footer>Seed {escape(str(report['seed']))} · "
                 f"Time cap {escape(str(report['seconds']))} seconds · {label}<br>"
                 f"USD cap {spend} · Configuration SHA-256 <code style='overflow-wrap:anywhere'>{config}</code>"
                 "</footer></body></html>")
    return "\n".join(parts)


if __name__ == "__main__":
    sys.stdout.buffer.write(render(json.load(sys.stdin)).encode())
