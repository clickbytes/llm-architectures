"""Extract reported token totals from one isolated CLI event stream."""

import argparse
import json
import sys


def normalize(agent, events):
    """Reconcile a successful stream only. Never total an interrupted prefix."""
    def count(usage, name):
        if not isinstance(usage, dict):
            raise ValueError("invalid usage record")
        n = usage.get(name)
        if type(n) is not int or n < 0:
            raise ValueError(f"missing or invalid {name}")
        return n

    if agent not in ("codex", "claude-code"):
        raise ValueError(agent)
    last = None
    usage = None
    seen_start = False
    pending = False
    totals = dict(input_tokens=0, cached_input_tokens=0, output_tokens=0)
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            raise ValueError("invalid event")
        kind = event["type"]
        if kind in ("turn.failed", "error", "turn.aborted", "turn.cancelled"):
            raise ValueError("failed stream cannot be submitted")
        if last == "result":
            raise ValueError("events after terminal result")
        last = kind
        if agent == "codex":
            if kind == "turn.started":
                if pending:
                    raise ValueError("unclosed turn")
                seen_start = pending = True
            if kind != "turn.completed":
                continue
            if seen_start and not pending:
                raise ValueError("duplicate turn completion")
            pending = False
            usage = event.get("usage")
            if count(usage, "cached_input_tokens") > count(usage, "input_tokens"):
                raise ValueError("cache exceeds total")
            for name in totals:
                totals[name] += count(usage, name)
        elif kind == "result":
            if event.get("is_error", False) is not False or event.get("subtype", "success") != "success":
                raise ValueError("unsuccessful Claude Code result")
            usage = event.get("usage")
            cached = count(usage, "cache_read_input_tokens")
            written = count(usage, "cache_creation_input_tokens")
            totals.update(input_tokens=count(usage, "input_tokens") + cached + written,
                          cached_input_tokens=cached, output_tokens=count(usage, "output_tokens"))
    terminal = "turn.completed" if agent == "codex" else "result"
    if last != terminal or usage is None or pending:
        raise ValueError(f"expected terminal {terminal}")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=["codex", "claude-code"])
    args = parser.parse_args()
    print(json.dumps(normalize(args.agent, map(json.loads, sys.stdin))))
