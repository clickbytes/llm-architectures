"""Extract reported token totals from one isolated CLI event stream."""

import argparse
import json
import sys


CLAUDE_INPUT = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def model_requests(agent, responses, usage):
    """Count the model responses behind a bill. Return None when the stream cannot prove the count."""
    if agent == "codex":
        return None  # Its JSON events state turns and items. Neither is a request.
    # Claude Code repeats one message ID and its input usage for each content block.
    # A lost, retried, hidden or synthetic response breaks the match with the result.
    inputs = {}
    for key, part in responses:
        if not isinstance(key, str) or not key.strip() or not isinstance(part, dict):
            return None
        buckets = tuple(part.get(name) for name in CLAUDE_INPUT)
        if any(type(n) is not int or n < 0 for n in buckets) or not any(buckets):
            return None
        if inputs.setdefault(key, buckets) != buckets:
            return None
    billed = tuple(usage[name] for name in CLAUDE_INPUT)
    return len(inputs) if inputs and tuple(map(sum, zip(*inputs.values()))) == billed else None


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
    thread = False
    # Optional Codex subsets, each with its field and total. One turn without it makes the sum unknown.
    subsets = dict(reasoning_tokens=("reasoning_output_tokens", "output_tokens"),
                   cache_write_input_tokens=("cache_write_input_tokens", "input_tokens"))
    parts = dict.fromkeys(subsets, 0)
    responses = []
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
            if kind == "thread.started":
                if thread or seen_start or usage is not None:
                    raise ValueError("multiple or misplaced Codex threads")
                thread = True
            if kind in ("item.started", "item.completed"):
                item = event.get("item")
                if isinstance(item, dict) and item.get("type") == "collab_tool_call":
                    raise ValueError("delegation outside trial scope")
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
            for part, (name, total) in subsets.items():
                if name not in usage:
                    parts[part] = None
                    continue
                measured = count(usage, name)
                if measured > count(usage, total):
                    raise ValueError(f"{name} exceeds {total}")
                if parts[part] is not None:
                    parts[part] += measured
            for name in totals:
                totals[name] += count(usage, name)
        elif event.get("parent_tool_use_id") is not None:
            raise ValueError("nested Claude event")
        elif kind == "assistant":
            message = event.get("message", {})
            responses.append((message.get("id"), message.get("usage")))
            for block in message.get("content", []):
                if (isinstance(block, dict) and block.get("type") == "tool_use"
                        and block.get("name") in ("Agent", "Task")):
                    raise ValueError("delegation outside trial scope")
        elif kind == "result":
            if event.get("is_error", False) is not False or event.get("subtype", "success") != "success":
                raise ValueError("unsuccessful Claude Code result")
            usage = event.get("usage")
            cached = count(usage, "cache_read_input_tokens")
            written = count(usage, "cache_creation_input_tokens")
            totals.update(input_tokens=count(usage, "input_tokens") + cached + written,
                          cached_input_tokens=cached, cache_write_input_tokens=written,
                          output_tokens=count(usage, "output_tokens"))
            if "modelUsage" in event:
                models = event["modelUsage"]
                if not isinstance(models, dict) or len(models) != 1:
                    raise ValueError("expected exactly one Claude model")
                model = next(iter(models.values()))
                for key, expected in (("inputTokens", usage["input_tokens"]),
                                      ("outputTokens", usage["output_tokens"]),
                                      ("cacheReadInputTokens", cached),
                                      ("cacheCreationInputTokens", written)):
                    if count(model, key) != expected:
                        raise ValueError("Claude model and result usage disagree")
    terminal = "turn.completed" if agent == "codex" else "result"
    if last != terminal or usage is None or pending:
        raise ValueError(f"expected terminal {terminal}")
    if agent == "codex":
        totals.update({part: measured for part, measured in parts.items() if measured is not None})
    totals["model_requests"] = model_requests(agent, responses, usage)
    return totals


if __name__ == "__main__":
    from benchmark.run import unique_fields

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=["codex", "claude-code"])
    args = parser.parse_args()
    print(json.dumps(normalize(args.agent, (json.loads(line, object_pairs_hook=unique_fields) for line in sys.stdin))))
