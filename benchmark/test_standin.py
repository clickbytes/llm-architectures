import gzip
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from benchmark.context_cost import Counter
from benchmark.standin import Standin, measure, split, step_of, tokens, usage
from benchmark.usage import normalize

SCRIPT = [{"tool": "Read", "input": {"file_path": "/workspace/A.cs"}},
          [{"tool": "Grep", "input": {"pattern": "x"}}, {"tool": "Read", "input": {"file_path": "/b"}}],
          {"text": "Done."}]


class StandinTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "requests.jsonl"
        self.server = Standin(("127.0.0.1", 0), SCRIPT, self.log)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def send(self, path, body, method="POST"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, json.dumps(body) if body is not None else None,
                           {"Authorization": "Bearer dummy-secret", "x-api-key": "dummy-secret"})
        response = connection.getresponse()
        data = response.read().decode()
        if response.getheader("Content-Type") != "text/event-stream":
            return response.status, json.loads(data) if data else None
        events = [json.loads(line[6:]) for line in data.splitlines() if line.startswith("data: ")]
        return response.status, events

    def entries(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_anthropic_session(self):
        messages, stream, total = [dict(role="user", content="Go")], [], 0
        for expected in (["Read"], ["Grep", "Read"], []):
            status, events = self.send("/v1/messages?beta=true", dict(
                model="m", stream=True, tools=[dict(name="Read")], messages=messages))
            self.assertEqual(status, 200)
            calls = [e["content_block"] for e in events if e.get("content_block", {}).get("type") == "tool_use"]
            self.assertEqual([c["name"] for c in calls], expected)
            self.assertEqual(events[-2]["delta"]["stop_reason"], "tool_use" if expected else "end_turn")
            messages += [dict(role="assistant", content=calls),
                         dict(role="user", content=[dict(type="tool_result", tool_use_id=c["id"]) for c in calls])]
            stream.append(dict(type="assistant", message=events[0]["message"]))
            total += events[-2]["usage"]["output_tokens"]
        bill = {k: sum(e["message"]["usage"][k] for e in stream)
                for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
        row = normalize("claude-code", stream + [dict(type="result", usage=bill | dict(output_tokens=total))])
        self.assertEqual((row["model_requests"], row["input_tokens"]), (3, 9 * 7))

    def test_openai_session(self):
        items = []
        for n, expected in enumerate((["Read"], ["Grep", "Read"], []), 1):
            _, events = self.send("/v1/responses", dict(model="m", stream=True, input=[
                dict(type="additional_tools", tools=[dict(name="exec")])] + items))
            done = [e["item"] for e in events if e["type"] == "response.output_item.done"]
            self.assertEqual([i["name"] for i in done if i["type"] == "function_call"], expected)
            items += done
            bill = events[-1]["response"]["usage"]
            unit = usage(n)["uncached"]
            self.assertEqual((bill["input_tokens"], bill["output_tokens"], bill["total_tokens"]),
                             (9 * unit, 7 * unit, 16 * unit))

    def test_custom_tool_input_is_sent_as_text(self):
        self.server.script = [{"tool": "exec", "namespace": "functions", "input": "text(1)"}]
        _, events = self.send("/v1/responses", dict(stream=True, tools=[{}], input=[]))
        item = events[1]["item"]
        self.assertEqual((item["type"], item["input"], item["namespace"]), ("custom_tool_call", "text(1)", "functions"))

    def test_log_holds_requests_without_headers(self):
        self.send("/api/hello", None, "GET")
        self.send("/v1/messages/count_tokens", dict(messages=[]))
        self.send("/v1/messages", dict(messages=[dict(role="user", content="Title?")]))
        self.send("/v1/unknown", dict(a=1))
        self.assertNotIn("dummy-secret", self.log.read_text(encoding="utf-8"))
        rows = self.entries()
        self.assertEqual([r["status"] for r in rows], [200, 200, 200, 404])
        self.assertEqual([r.get("response") for r in rows], [None, None, "msg_standin_1", None])
        self.assertIs(rows[2]["main"], False)

    def test_compressed_and_chunked_bodies_are_recorded(self):
        for encoding, data in (("gzip", gzip.compress(b'{"a": 1}')), ("br", b"?")):
            connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            self.addCleanup(connection.close)
            connection.request("POST", "/v1/unknown", iter([data[:1], data[1:]]),
                               {"Content-Encoding": encoding, "Transfer-Encoding": "chunked"}, encode_chunked=True)
            connection.getresponse().read()
        readable, unknown = (r["body"] for r in self.entries())
        self.assertEqual(readable, dict(a=1))
        self.assertIn("unreadable", unknown)

    def test_existing_log_is_kept(self):
        self.log.write_text("kept", encoding="utf-8")
        script = self.log.with_name("script.json")
        script.write_text("[]", encoding="utf-8")
        run = subprocess.run([sys.executable, "-B", "-m", "benchmark.standin", "serve", str(script), str(self.log)],
                             cwd=Path(__file__).parents[1], capture_output=True, timeout=60)
        self.assertEqual((run.returncode, self.log.read_text(encoding="utf-8")), (2, "kept"))

    def test_stalled_answer_reports_no_usage(self):
        self.server.script = [{"stall": 0.01}]
        _, events = self.send("/v1/messages", dict(stream=True, tools=[{}], messages=[]))
        self.assertEqual([e["type"] for e in events], ["message_start"])
        self.assertIsNone(self.entries()[0]["usage"])

    def test_any_subset_of_twelve_bills_has_its_own_sum(self):
        units = [usage(n)["uncached"] for n in range(1, 13)]
        self.assertEqual(units, [1 << i for i in range(12)])
        self.assertEqual(step_of('"toolu_standin_4_1" "call_standin_2_0"'), 5)


class MeasureTests(unittest.TestCase):
    counter = Counter("o200k_base", {})

    def test_split_of_both_formats(self):
        claude = dict(system=[dict(text="S")], tools=[dict(name="Read")], messages=[
            dict(role="user", content=[dict(type="text", text="R"), dict(type="text", text="P")]),
            dict(role="assistant", content=[dict(type="text", text="A")]),
            dict(role="user", content=[dict(type="tool_result", content="F", cache_control={})])])
        message = lambda role, text, kind: dict(type="message", role=role, content=[dict(text=text)],
            internal_chat_message_metadata_passthrough=dict(content_item_kinds=[kind]))
        codex = dict(input=[dict(type="additional_tools", tools=[dict(name="Read")]),
                            message("developer", "S", "model.base_instructions"), message("user", "R", "x"),
                            message("user", "P", "user.text"),
                            dict(type="message", role="assistant", content=[dict(text="A")]),
                            dict(type="custom_tool_call_output", output="F", id="1")])
        for body in (claude, codex):
            parts = split(body, "P")
            self.assertEqual([parts[k] for k in ("instructions", "tools", "other", "prompt")],
                             [["S"], [dict(name="Read")], ["R"], ["P"]])
            self.assertEqual(len(parts["conversation"]), 2)
            self.assertNotIn("cache_control", parts["conversation"][1])

    def test_counts(self):
        self.assertEqual(tokens(self.counter, "ab \u2014"), 2 + 1 + 3)
        with self.assertRaises(ValueError):
            tokens(self.counter, "\u017c")
        body = dict(system=[dict(text="S")], messages=[dict(role="user", content="P")],
                    tools=[dict(name="n", description="a\n")])
        counts = measure(body, "P", self.counter)
        self.assertEqual(counts["overhead"], 1 + len('{"name":"n","description":"a\\n"}'))
        self.assertEqual(counts["overhead_plain_tools"], 1 + len('{"name":"n"}') + len("a\n"))
        with self.assertRaises(ValueError):
            measure(body, "Q", self.counter)


if __name__ == "__main__":
    unittest.main()
