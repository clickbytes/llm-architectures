"""Extract reported token totals from one isolated CLI event stream, and what is known of a stopped one."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path


CLAUDE_INPUT = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def count(usage, name):
    if not isinstance(usage, dict):
        raise ValueError("invalid usage record")
    n = usage.get(name)
    if type(n) is not int or n < 0:
        raise ValueError(f"missing or invalid {name}")
    return n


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


def finished_codex_requests(events, session):
    """Add up the session file, which gets one usage record after each finished request."""
    threads = [event.get("thread_id") for event in events if event["type"] == "thread.started"]
    owners = [line["payload"].get("id") for line in session if line["type"] == "session_meta"]
    if len(owners) != 1 or threads != owners:
        raise ValueError("expected the session file of this one thread")
    names = dict(input_tokens="input_tokens", cached_input_tokens="cached_input_tokens",
                 cache_write_input_tokens="cache_write_input_tokens", output_tokens="output_tokens",
                 reasoning_tokens="reasoning_output_tokens")
    known = dict.fromkeys(names, 0)
    seen = set()
    for line in session:
        if line["type"] != "token_usage_record":
            continue
        record = line["payload"]
        key = record.get("response_id")
        if record.get("thread_id") != owners[0] or not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("foreign, repeated or unnamed usage record")
        seen.add(key)
        for name, field in names.items():
            known[name] += count(record.get("usage"), field)
    return known | dict(model_requests=len(seen)), "session-file"


def announced_claude_requests(events):
    """Add up the input that each response announced. Only a result states real output."""
    inputs = {}
    for event in events:
        if event["type"] == "assistant":
            message = event["message"]
            key, buckets = message.get("id"), tuple(count(message.get("usage"), name) for name in CLAUDE_INPUT)
            if not isinstance(key, str) or not key.strip() or inputs.setdefault(key, buckets) != buckets:
                raise ValueError("unnamed or conflicting response")
    seen = tuple(map(sum, zip(*inputs.values()))) or (0, 0, 0)
    requests, output, source = len(inputs), None, "messages"
    if events and events[-1]["type"] == "result":
        # The result's usage ends with the last finished request. Its modelUsage also has the input of the open one.
        end = events[-1]
        output, source = count(end.get("usage"), "output_tokens"), "result"
        models = end.get("modelUsage")
        if not isinstance(models, dict) or len(models) != 1:
            raise ValueError("expected exactly one Claude model")
        model, = models.values()
        billed = tuple(count(model, name) for name in
                       ("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"))
        finished = tuple(count(end["usage"], name) for name in CLAUDE_INPUT)
        if any(total < part for parts in (seen, finished) for total, part in zip(billed, parts)):
            raise ValueError("Claude model, result and message usage disagree")
        requests += billed != seen
        seen = billed
    fresh, cached, written = seen
    return dict(input_tokens=sum(seen), cached_input_tokens=cached, cache_write_input_tokens=written,
                output_tokens=output, reasoning_tokens=None, model_requests=requests), source


def stopped(agent, events, session=()):
    """State the least that a stopped session used. Never a total.

    No client log shows a request that had no answer yet. It may have been billed, so the
    session stays incomplete even when every logged request finished.
    """
    events, session = list(events), list(session)
    for line in (*events, *session):
        if not isinstance(line, dict) or not isinstance(line.get("type"), str):
            raise ValueError("invalid event")
    if any(event.get("parent_tool_use_id") is not None for event in events):
        raise ValueError("nested Claude event")
    if any(event["type"] == "turn.completed" or (event["type"] == "result" and event.get("subtype") == "success"
                                                 and event.get("is_error", False) is False) for event in events):
        raise ValueError("the stream has a final bill, use normalize")
    if agent == "codex":
        known, source = finished_codex_requests(events, session)
    elif agent == "claude-code":
        known, source = announced_claude_requests(events)
    else:
        raise ValueError(agent)
    return {"complete": False, "source": source, "at_least": known}


def commands(agent, events, session=()):
    """List shell commands with the seconds that the client waited, or None for one without a result."""
    waits = []
    if agent == "codex":
        for line in session:
            done = line["payload"]
            item = done.get("item") or {}
            if line["type"] == "event_msg" and item.get("type") == "CommandExecution":
                # The item's own duration was up to 3 seconds short in recorded sessions.
                took = done["completed_at_ms"] - done["started_at_ms"]
                waits.append(dict(command=item["command"][-1], seconds=took / 1000))
        running = {}
        for event in events:
            item = event.get("item") or {}
            if item.get("type") == "command_execution":
                running[item["id"]] = None if event["type"] == "item.completed" else item["command"]
        return waits + [dict(command=command, seconds=None) for command in running.values() if command is not None]
    calls = {}
    for event in events:
        content = event["message"]["content"] if event["type"] in ("assistant", "user") else ()
        for block in content if isinstance(content, list) else ():
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                calls[block["id"]] = dict(command=block["input"].get("command"), seconds=None), moment(event)
                waits.append(calls[block["id"]][0])
            elif block.get("type") == "tool_result" and block["tool_use_id"] in calls:
                wait, began = calls[block["tool_use_id"]]
                wait["seconds"] = (moment(event) - began).total_seconds()
    return waits


def moment(event):
    return datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))


def parse(text, *, cut=False):
    """Read JSON lines. With cut, drop a last line that a stopped client left unfinished."""
    from benchmark.run import unique_fields

    *whole, rest = text.split("\n")
    rows = [json.loads(line, object_pairs_hook=unique_fields) for line in whole if line.strip()]
    try:
        return rows + ([json.loads(rest, object_pairs_hook=unique_fields)] if rest.strip() else [])
    except json.JSONDecodeError:
        if not cut:
            raise
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=["codex", "claude-code"])
    parser.add_argument("report", nargs="?", choices=["total", "stopped", "commands"], default="total")
    parser.add_argument("--session", type=Path, help="Codex session file, for a stopped session or commands")
    args = parser.parse_args()
    events = parse(sys.stdin.read(), cut=args.report != "total")
    session = parse(args.session.read_text(encoding="utf-8"), cut=True) if args.session else []
    print(json.dumps(normalize(args.agent, events) if args.report == "total" else
                     dict(stopped=stopped, commands=commands)[args.report](args.agent, events, session)))


if __name__ == "__main__":
    main()
