"""Print an offline HTML report from a scored pilot on stdin."""

import json
import sys
from html import escape

from benchmark.plan import AGENTS, DESIGNS, TASKS


def render(report):
    if report.get("synthetic"):
        label = "Synthetic demonstration"
    elif report.get("config_sha256") and report.get("synthetic") is False:
        label = "Captured pilot observations"
    else:
        label = "External data (unverified provenance)"
    if report.get("series") == "E000":
        raise ValueError("calibration is separate from the pilot")
    cells = {(c["agent"], c["architecture"]): c for c in report["cells"]}
    if len(cells) != len(AGENTS) * len(DESIGNS):
        raise ValueError("incomplete pilot")
    parts = ["""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stockroom | Feature delivery</title>
<style>
body{font:16px/1.5 system-ui;color:#162736;background:#f4f6fa;margin:4% auto;padding:0 4%;max-width:1080px}
h1{font-size:clamp(2rem,4vw,3rem);letter-spacing:-.04em;margin:.2em 0}
strong{color:#075b54}summary{cursor:pointer;font-size:1.2em;font-weight:650}
details{padding:1em;background:white;margin:1em 0;border:1px solid #dfe5eb;border-radius:12px;overflow:auto}
table{width:100%;border-collapse:collapse;white-space:nowrap;margin-bottom:1em}
th,td{font-variant-numeric:tabular-nums;padding:.55em;text-align:right;border-bottom:1px solid #e4e9ef}
th:first-child{text-align:left}caption{text-align:left;font-weight:bold;color:#075b54;padding-top:1em}
meter{width:6em;margin-right:.6em;vertical-align:middle}
</style>""", f"<strong>{label} · C# / Stockroom</strong>",
             "<h1>Tokens per delivered feature</h1>",
             "<p>Includes failed work. Compare designs within one agent and model. "
             "Read costs alongside wins. Dashes indicate missing usage or no successful delivery.</p>"]
    labels = {"all": "All changes", "L": "Local", "K": "Cross-module", "S": "Consistency"}
    for group in (*labels, *TASKS):
        parts.append(f'<details {"open" if group == "all" else ""}><summary>{labels.get(group, group)}</summary>')
        for agent in AGENTS:
            parts.append(f"<table><caption>{agent}</caption><tr><th>Architecture</th>"
                         "<th>Wins</th><th>Usage captured</th><th>Tokens / win</th><th>Seconds / win</th></tr>")
            rows = {d: cells[agent, d]["efficiency"][group] for d in DESIGNS}
            peak = max(1, *(item["tokens_per_success"] or 0 for item in rows.values()))
            for design, item in rows.items():
                wins, n = item["successes"], item["attempts"]
                tokens, seconds = item["tokens_per_success"], item["seconds_per_success"]
                value = "—" if tokens is None else (
                    f'<meter min="0" max="1" value="{tokens / peak}"></meter>{tokens:,.0f}')
                duration = "—" if seconds is None else f"{seconds:,.1f}"
                parts.append(f"<tr><th>{design}</th><td>{int(wins)}/{int(n)}</td>"
                             f"<td>{int(item['token_coverage'])}/{int(n)}</td>"
                             f"<td>{value}</td><td>{duration}</td></tr>")
            parts.append("</table>")
        parts.append("</details>")
    parts.append(f"<footer>Seed {escape(str(report['seed']))} · "
                 f"Time cap {escape(str(report['seconds']))} seconds · {label}</footer></html>")
    return "\n".join(parts)


if __name__ == "__main__":
    sys.stdout.buffer.write(render(json.load(sys.stdin)).encode())
