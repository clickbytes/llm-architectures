"""Replay scripted answers to both clients in place of a provider. Record every request without its headers."""

import argparse
import gzip
import json
import re
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


CALL_ID = re.compile(r"(?:call|toolu)_standin_([0-9]+)_[0-9]+")
CYCLE = 12


def usage(n):
    """Give each of 12 consecutive responses its own power of two, so any subset is recognizable in a sum."""
    unit = 1 << (n - 1) % CYCLE
    return dict(uncached=unit, cache_read=3 * unit, cache_write=5 * unit, output=7 * unit, reasoning=2 * unit)


def step_of(text):
    """Return the scripted step that a conversation has reached, from the call IDs it sends back."""
    return max((int(step) + 1 for step in CALL_ID.findall(text)), default=0)


def is_main(body):
    """A conversation offers tools. Titles, summaries and probes do not."""
    if body.get("tools"):
        return True
    items = body.get("input")
    return isinstance(items, list) and any(isinstance(i, dict) and i.get("tools") for i in items)


def blocks_for(script, step, main):
    if not main:
        return [{"text": "ok"}]
    if step >= len(script):
        return [{"text": "Script finished."}]
    answer = script[step]
    return answer if isinstance(answer, list) else [answer]


def anthropic_events(name, model, blocks, step, bill):
    prompt = dict(input_tokens=bill["uncached"], cache_read_input_tokens=bill["cache_read"],
                  cache_creation_input_tokens=bill["cache_write"],
                  cache_creation=dict(ephemeral_5m_input_tokens=bill["cache_write"], ephemeral_1h_input_tokens=0))
    yield dict(type="message_start", message=dict(
        id=name, type="message", role="assistant", model=model, content=[], stop_reason=None,
        stop_sequence=None, usage=prompt | dict(output_tokens=1, service_tier="standard")))
    for i, block in enumerate(blocks):
        if "tool" in block:
            start = dict(type="tool_use", id=f"toolu_standin_{step}_{i}", name=block["tool"], input={})
            delta = dict(type="input_json_delta", partial_json=json.dumps(block["input"]))
        else:
            start, delta = dict(type="text", text=""), dict(type="text_delta", text=block["text"])
        yield dict(type="content_block_start", index=i, content_block=start)
        yield dict(type="content_block_delta", index=i, delta=delta)
        yield dict(type="content_block_stop", index=i)
    reason = "tool_use" if any("tool" in b for b in blocks) else "end_turn"
    yield dict(type="message_delta", delta=dict(stop_reason=reason, stop_sequence=None),
               usage=prompt | dict(output_tokens=bill["output"]))
    yield dict(type="message_stop")


def openai_events(name, model, blocks, step, bill):
    yield dict(type="response.created", response=dict(id=name, object="response", model=model, status="in_progress"))
    items = []
    for i, block in enumerate(blocks):
        call = f"call_standin_{step}_{i}"
        if "tool" not in block:
            item = dict(type="message", id=f"msg_{name}_{i}", role="assistant", status="completed",
                        content=[dict(type="output_text", text=block["text"], annotations=[])])
        elif isinstance(block["input"], str):
            item = dict(type="custom_tool_call", id=f"ctc_{name}_{i}", call_id=call, status="completed",
                        name=block["tool"], input=block["input"])
        else:
            item = dict(type="function_call", id=f"fc_{name}_{i}", call_id=call, status="completed",
                        name=block["tool"], arguments=json.dumps(block["input"]))
        if "namespace" in block:
            item["namespace"] = block["namespace"]
        items.append(item)
        yield dict(type="response.output_item.added", output_index=i, item=item)
        yield dict(type="response.output_item.done", output_index=i, item=item)
    prompt = bill["uncached"] + bill["cache_read"] + bill["cache_write"]
    yield dict(type="response.completed", response=dict(
        id=name, object="response", model=model, status="completed", output=items,
        usage=dict(input_tokens=prompt, output_tokens=bill["output"], total_tokens=prompt + bill["output"],
                   input_tokens_details=dict(cached_tokens=bill["cache_read"], cache_write_tokens=bill["cache_write"]),
                   output_tokens_details=dict(reasoning_tokens=bill["reasoning"]))))


class Standin(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, script, log):
        super().__init__(address, Handler)
        self.script = script
        self.log = Path(log)
        self.lock = threading.Lock()
        self.responses = 0

    def number(self):
        with self.lock:
            self.responses += 1
            return self.responses

    def record(self, entry):
        with self.lock, self.log.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(entry) + "\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "standin"

    def log_message(self, *args):
        pass

    def body(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            data = b""
            while size := int(self.rfile.readline().split(b";")[0], 16):
                data += self.rfile.read(size)
                self.rfile.readline()
            while self.rfile.readline().strip():
                pass
        else:
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        encoding = self.headers.get("Content-Encoding", "identity")
        if encoding == "gzip":
            data = gzip.decompress(data)
        elif encoding != "identity":
            return dict(unreadable=encoding, bytes=len(data))
        try:
            return json.loads(data) if data else None
        except ValueError:
            return dict(unreadable="not JSON", bytes=len(data))

    def note(self, body, status, **extra):
        self.server.record(dict(time=time.time(), method=self.command, path=self.path, status=status,
                                **extra, body=body))

    def reply(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.split("?")[0]
        status = 200 if path in ("/", "/api/hello") else 404
        self.note(None, status)
        self.reply(status, {} if status == 200 else dict(error=dict(type="not_found_error", message=path)))

    def do_POST(self):
        path = self.path.split("?")[0]
        body = self.body()
        if path == "/v1/messages/count_tokens":
            self.note(body, 200)
            return self.reply(200, dict(input_tokens=1))
        maker = {"/v1/messages": anthropic_events, "/v1/responses": openai_events}.get(path)
        if maker is None or not isinstance(body, dict) or "unreadable" in body:
            self.note(body, 404)
            return self.reply(404, dict(error=dict(type="not_found_error", message=path)))
        n = self.server.number()
        name = ("msg" if maker is anthropic_events else "resp") + f"_standin_{n}"
        main, step, bill = is_main(body), step_of(json.dumps(body)), usage(n)
        blocks = blocks_for(self.server.script, step, main)
        stall = next((b["stall"] for b in blocks if "stall" in b), None)
        self.note(body, 200, response=name, main=main, step=step, usage=None if stall else bill)
        events = maker(name, body.get("model"), [b for b in blocks if "stall" not in b], step, bill)
        if not body.get("stream"):
            return self.reply(200, whole(maker, list(events)))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()
                if stall:
                    time.sleep(stall)  # Leaves an open response without its final usage.
                    return
        except (BrokenPipeError, ConnectionResetError):
            pass  # The client was stopped.


def whole(maker, events):
    """Assemble the unstreamed form of the same answer."""
    if maker is openai_events:
        return events[-1]["response"]
    message = events[0]["message"]
    for event in events:
        if event["type"] == "content_block_start":
            message["content"].append(dict(event["content_block"]))
        elif event["type"] == "content_block_delta":
            block, delta = message["content"][-1], event["delta"]
            if block["type"] == "text":
                block["text"] = delta["text"]
            else:
                block["input"] = json.loads(delta["partial_json"])
        elif event["type"] == "message_delta":
            message.update(event["delta"], usage=event["usage"])
    return message


def tokens(counter, text):
    """Count text whose only characters outside ASCII are punctuation or symbols, which the ASCII rules treat alike."""
    if any(not c.isascii() and unicodedata.category(c)[0] not in "PS" for c in text):
        raise ValueError("letters, digits, spaces or marks outside ASCII need the full token pattern")
    chunks = counter.pattern.findall(text)
    if "".join(chunks) != text:
        raise ValueError("unmatched input")
    return sum(counter.piece(chunk.encode()) for chunk in chunks)


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def split(body, prompt):
    """Sort the text of one request into instructions, tools, our prompt, conversation and other messages."""
    parts = dict(instructions=[], tools=list(body.get("tools") or []), other=[], prompt=[], conversation=[])
    if "messages" in body:
        parts["instructions"] = [block["text"] for block in body.get("system", [])]
        blocks = [(m["role"], b, "") for m in body["messages"]
                  for b in ([dict(type="text", text=m["content"])] if isinstance(m["content"], str) else m["content"])]
    else:
        parts["instructions"] = [body["instructions"]] if body.get("instructions") else []
        blocks = []
        for item in body["input"]:
            if item["type"] == "additional_tools":
                parts["tools"] += item["tools"]
            elif item["type"] == "message":
                kinds = item.get("internal_chat_message_metadata_passthrough", {}).get("content_item_kinds", [])
                kinds = kinds + [""] * (len(item["content"]) - len(kinds))
                blocks += [(item["role"], b, kind) for b, kind in zip(item["content"], kinds)]
            else:
                blocks.append(("tool", item, ""))
    for role, block, kind in blocks:
        text = block.get("text")
        if text is None or role == "assistant":
            hidden = ("cache_control", "id", "internal_chat_message_metadata_passthrough")
            parts["conversation"].append(compact({k: v for k, v in block.items() if k not in hidden}))
        else:
            name = "prompt" if text == prompt else "instructions" if kind == "model.base_instructions" else "other"
            parts[name].append(text)
    return parts


def bare(value, texts):
    """Return a tool schema without its descriptions, which are appended to texts."""
    if isinstance(value, list):
        return [bare(v, texts) for v in value]
    if not isinstance(value, dict):
        return value
    texts += [v for k, v in value.items() if k == "description" and isinstance(v, str)]
    return {k: bare(v, texts) for k, v in value.items() if k != "description" or not isinstance(v, str)}


def measure(body, prompt, counter):
    parts = split(body, prompt)
    if len(parts["prompt"]) != 1:
        raise ValueError("expected the trial prompt exactly once")
    counts = {name: sum(tokens(counter, text) for text in parts[name]) for name in parts if name != "tools"}
    counts["tools"] = sum(tokens(counter, compact(tool)) for tool in parts["tools"])
    texts = []
    schemas = [compact(bare(tool, texts)) for tool in parts["tools"]]
    counts["overhead"] = counts["instructions"] + counts["tools"] + counts["other"]
    plain = sum(tokens(counter, text) for text in schemas + texts)
    return counts | dict(overhead_plain_tools=counts["overhead"] - counts["tools"] + plain)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="answer one client until stopped")
    serve.add_argument("script", type=Path, help="JSON list of answers: tool and input, text, or stall seconds")
    serve.add_argument("log", type=Path, help="new JSON Lines file for the received requests")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    count = commands.add_parser("measure", help="count o200k_base tokens in each recorded conversation request")
    count.add_argument("log", type=Path)
    count.add_argument("--prompt", type=Path, required=True)
    count.add_argument("--ranks", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "serve":
        if args.log.exists():
            parser.error("refusing to append to an existing log")
        script = json.loads(args.script.read_text(encoding="utf-8"))
        with Standin((args.host, args.port), script, args.log) as server:
            server.serve_forever()
        return
    from benchmark.context_cost import Counter, vocabulary
    counter = Counter("o200k_base", vocabulary(args.ranks, "o200k_base"))
    prompt = args.prompt.read_text(encoding="utf-8")
    for line in args.log.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry.get("main"):
            print(json.dumps(dict(response=entry["response"]) | measure(entry["body"], prompt, counter)))


if __name__ == "__main__":
    main()
