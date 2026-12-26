"""Extract reported token totals from one isolated CLI event stream."""

import argparse
import json
import sys


def normalize(agent, events):
    def count(usage, name):
        n = usage.get(name)
        if type(n) is not int or n < 0:
            raise ValueError(f"missing or invalid {name}")
        return n

    if agent == "codex":
        turns = [e["usage"] for e in events if e["type"] == "turn.completed"]
        if not turns:
            raise ValueError("no completed turns")
        for u in turns:
            if count(u, "cached_input_tokens") > count(u, "input_tokens"):
                raise ValueError("cache exceeds total")
        return {k: sum(count(u, k) for u in turns)
                for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
    if agent == "claude-code":
        results = [e["usage"] for e in events if e["type"] == "result"]
        if len(results) != 1:
            raise ValueError("expected one terminal result")
        u = results[0]
        cached = count(u, "cache_read_input_tokens")
        written = count(u, "cache_creation_input_tokens")
        return dict(input_tokens=count(u, "input_tokens") + cached + written,
                    cached_input_tokens=cached, output_tokens=count(u, "output_tokens"))
    raise ValueError(agent)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=["codex", "claude-code"])
    args = parser.parse_args()
    print(json.dumps(normalize(args.agent, map(json.loads, sys.stdin))))
