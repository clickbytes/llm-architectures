import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmark.billing import charge_usd
from benchmark.replay import observation, replay
from benchmark.score import classify, demo, score
from benchmark.usage import commands, normalize, parse, stopped


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.trial = dict(agent="codex", run_id="first")
        self.event = dict(type="turn.completed", usage=dict(
            input_tokens=80, cached_input_tokens=40, output_tokens=20))

    def test_submit_with_partial_tail_cannot_lower_token_cost(self):
        for kind in ("turn.failed", "error", "turn.started", "item.completed", "turn.aborted"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                normalize("codex", [self.event, dict(type=kind)])

    def test_codex_completed_turns_count_once(self):
        start = dict(type="turn.started")
        self.assertEqual(normalize("codex", [start, self.event] * 2)["input_tokens"], 160)
        with self.assertRaises(ValueError):
            normalize("codex", [start, self.event, self.event])

    def test_error_result_and_events_after_final_bill(self):
        end = dict(type="result", usage=dict(input_tokens=12, output_tokens=1,
                                              cache_read_input_tokens=0, cache_creation_input_tokens=0))
        for events in ([end | {"is_error": True}], [end | {"subtype": "error_max_turns"}],
                       [end, dict(type="assistant")]):
            with self.assertRaises(ValueError):
                normalize("claude-code", events)

    def test_interrupted_trial_requires_reconciled_totals(self):
        result = dict(run_id="first", stop="timeout", input_tokens=80, output_tokens=20)
        row = observation(self.trial, result, [self.event])
        self.assertIsNone(row["input_tokens"])
        ledger = dict(source="provider-bill", run_id="first", covers_open_request=True, input_tokens=100,
                      output_tokens=30)
        with self.assertRaises(ValueError):
            observation(self.trial, result, [], ledger)
        minimal = dict(run_id="first", stop="timeout")
        self.assertEqual(observation(self.trial, minimal, [], ledger)["input_tokens"], 100)
        with self.assertRaises(ValueError):
            observation(self.trial, minimal, [], ledger | {"run_id": "other"})

    def test_calibration_rejects_nonfinite_caps(self):
        for limit in (float("nan"), float("inf"), 0, False):
            with self.assertRaises(ValueError):
                classify(next(demo(42)), limit, None)

    def test_codex_thread_boundaries_and_partial_breakdown(self):
        stream = [dict(type="thread.started", thread_id="one"), dict(type="turn.started"), self.event]
        with self.assertRaises(ValueError):
            normalize("codex", stream + [dict(type="thread.started", thread_id="two")] + stream[1:])
        self.event["usage"]["reasoning_output_tokens"] = 14
        row = normalize("codex", stream + stream[1:])
        self.assertEqual((row["output_tokens"], row["reasoning_tokens"]), (40, 28))
        self.assertNotIn("reasoning_tokens", normalize("codex", stream + [stream[1],
            dict(type="turn.completed", usage=dict(input_tokens=2, output_tokens=7, cached_input_tokens=0))]))
        self.event["usage"]["reasoning_output_tokens"] = 21
        with self.assertRaises(ValueError):
            normalize("codex", stream)

    def test_claude_disallows_nested_and_unreconciled_bills(self):
        model = dict(inputTokens=11, outputTokens=5, cacheReadInputTokens=8, cacheCreationInputTokens=2)
        end = dict(type="result", usage=dict(input_tokens=11, output_tokens=5,
            cache_read_input_tokens=8, cache_creation_input_tokens=2), modelUsage={"one": model})
        self.assertEqual(normalize("claude-code", [end])["input_tokens"], 21)
        for events in ([dict(type="assistant", parent_tool_use_id="sub"), end],
                       [dict(type="assistant", message=dict(content=[dict(type="tool_use", name="Agent")])), end],
                       [end | dict(modelUsage={"one": model, "two": model})],
                       [end | dict(modelUsage={"one": model | dict(outputTokens=10)})]):
            with self.assertRaises(ValueError):
                normalize("claude-code", events)

    def claude_stream(self, *responses):
        """Emit each (id, uncached, cached, written) response and a result that bills distinct ids once."""
        names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        events = [dict(type="assistant", parent_tool_use_id=None,
                       message=dict(id=key, content=[], usage=dict(zip(names, buckets), output_tokens=1)))
                  for key, *buckets in responses]
        billed = map(sum, zip(*{key: buckets for key, *buckets in responses}.values()))
        return events + [dict(type="result", num_turns=99, usage=dict(zip(names, billed), output_tokens=9))]

    def test_claude_requests_are_distinct_message_ids(self):
        stream = self.claude_stream(("a", 3, 0, 10), ("a", 3, 0, 10), ("b", 2, 10, 5), ("a", 3, 0, 10))
        row = normalize("claude-code", stream)
        self.assertEqual((row["model_requests"], row["input_tokens"]), (2, 30))

    def test_claude_requests_are_unavailable_unless_they_explain_the_bill(self):
        first, second, end = self.claude_stream(("a", 3, 0, 10), ("b", 2, 10, 5))
        self.assertEqual(normalize("claude-code", [first, second, end])["model_requests"], 2)

        def changed(**fields):
            return second | dict(message=second["message"] | fields)

        usage = second["message"]["usage"]
        no_id = changed()
        del no_id["message"]["id"]
        for name, events in dict(
                lost_event=[first, end], no_responses=[end], missing_id=[first, no_id, end],
                blank_id=[first, changed(id=" "), end], invalid_id=[first, changed(id=["b"]), end],
                missing_usage=[first, changed(usage=None), end],
                missing_bucket=[first, changed(usage=dict(input_tokens=17)), end],
                invalid_bucket=[first, changed(usage=usage | dict(input_tokens=2.0)), end],
                unbilled_retry=[first, changed(id="c"), second, end],
                synthetic_message=[first, second, changed(id="c", usage=dict.fromkeys(usage, 0)), end],
                conflicting_usage=[first, changed(id="a"), second, end],
                shifted_buckets=[first, changed(usage=usage | dict(input_tokens=10, cache_read_input_tokens=2)), end],
        ).items():
            with self.subTest(name=name):
                row = normalize("claude-code", events)
                self.assertIsNone(row["model_requests"])
                self.assertEqual(row["input_tokens"], 30)

    def test_codex_requests_are_never_guessed(self):
        start = dict(type="turn.started")
        item = dict(type="item.completed", item=dict(type="agent_message"))
        stream = [start, item, self.event] * 2
        self.assertIsNone(normalize("codex", stream)["model_requests"])
        row = observation(self.trial, dict(run_id="first", stop="submitted", model_requests=2), stream)
        self.assertEqual((row["model_requests"], row["model_requests_source"]), (None, None))

    def test_receipt_supplies_a_count_that_the_stream_lacks(self):
        result = dict(run_id="first", stop="submitted")
        for kind in ("provider-bill", "wire-receipt", "client-log"):
            receipt = dict(run_id="first", source=kind, input_tokens=80, output_tokens=20)
            row = observation(self.trial, result, [self.event], receipt)
            self.assertEqual((row["model_requests"], row["model_requests_source"]), (None, None))
            row = observation(self.trial, result, [self.event], receipt | dict(model_requests=7))
            self.assertEqual((row["model_requests"], row["model_requests_source"]), (7, "receipt"))
            with self.assertRaises(ValueError):
                observation(self.trial, result | dict(model_requests=6), [self.event],
                            receipt | dict(model_requests=7))
        with self.assertRaises(ValueError):
            observation(self.trial, result, [self.event], receipt | dict(source="provider-ledger"))

    def test_client_log_cannot_complete_an_interrupted_session(self):
        result = dict(run_id="first", stop="timeout")
        receipt = dict(run_id="first", input_tokens=80, output_tokens=20, model_requests=7)
        row = observation(self.trial, result, [], receipt | dict(source="client-log"))
        self.assertEqual((row["input_tokens"], row["model_requests"], row["model_requests_source"]), (None,) * 3)

    def test_receipt_of_an_interrupted_session_must_cover_the_open_request(self):
        result = dict(run_id="first", stop="timeout")
        receipt = dict(run_id="first", source="wire-receipt", input_tokens=80, output_tokens=20, model_requests=7)
        for claim, expected in (({}, (None,) * 3), (dict(covers_open_request=False), (None,) * 3),
                                (dict(covers_open_request=True), (80, 7, "receipt"))):
            with self.subTest(claim=claim):
                row = observation(self.trial, result, [], receipt | claim)
                self.assertEqual((row["input_tokens"], row["model_requests"], row["model_requests_source"]), expected)
        with self.assertRaises(ValueError):
            observation(self.trial, result, [], receipt | dict(covers_open_request="yes"))
        row = observation(self.trial, result, [], receipt | dict(source="client-log", covers_open_request=True))
        self.assertIsNone(row["input_tokens"])

    def test_codex_cache_writes_are_a_separate_subset(self):
        self.event["usage"]["cache_write_input_tokens"] = 30
        row = normalize("codex", [dict(type="turn.started"), self.event] * 2)
        self.assertEqual((row["input_tokens"], row["cache_write_input_tokens"]), (160, 60))
        older = dict(type="turn.completed", usage=dict(input_tokens=2, output_tokens=7, cached_input_tokens=0))
        self.assertNotIn("cache_write_input_tokens", normalize("codex", [self.event, older]))
        for invalid in (81, -1, "30", None):
            self.event["usage"]["cache_write_input_tokens"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize("codex", [self.event])

    def test_replay_checks_the_request_count(self):
        trial = dict(agent="claude-code", run_id="first")
        stream = self.claude_stream(("a", 3, 0, 10), ("b", 2, 10, 5))
        result = dict(run_id="first", stop="submitted")
        ledger = dict(run_id="first", source="provider-bill", input_tokens=30, output_tokens=9)
        for stated, billed in ((result, ledger), (result | dict(model_requests=2), ledger | dict(model_requests=2))):
            row = observation(trial, stated, stream, billed)
            self.assertEqual((row["model_requests"], row["model_requests_source"]), (2, "stream"))
        for stated, billed in ((result | dict(model_requests=3), ledger), (result, ledger | dict(model_requests=3)),
                               (result, ledger | dict(model_requests=-1)), (result, ledger | dict(model_requests="2"))):
            with self.assertRaises(ValueError):
                observation(trial, stated, stream, billed)
        stopped = result | dict(stop="timeout")
        self.assertIsNone(observation(trial, stopped, stream)["model_requests"])
        self.assertIsNone(observation(trial, stopped, stream, ledger)["model_requests"])
        self.assertEqual(observation(trial, stopped, stream, ledger | dict(
            model_requests=4, covers_open_request=True))["model_requests"], 4)

    def test_calibration_replay_reports_requests_from_results_without_the_field(self):
        streams = {"claude-code": self.claude_stream(("a", 3, 0, 10), ("b", 2, 10, 5)), "codex": [self.event]}
        result = dict(stop="submitted", integrity=True, built=True, acceptance=True, regression=True,
                      wall_s=1, cost_usd=None)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            for agent, events in streams.items():
                (root / agent).mkdir()
                (root / agent / "result.json").write_text(json.dumps(result | dict(run_id=agent)))
                (root / agent / "events.jsonl").write_text("\n".join(map(json.dumps, events)))
            trials = [dict(run_id=agent, agent=agent) for agent in streams]
            with patch("benchmark.replay.verify_inventory", return_value=(dict(series="E000", trials=trials), "")):
                outcomes = replay(root, 10, None)["outcomes"]
        self.assertEqual([(row["model_requests"], row["model_requests_source"], row["input_tokens_per_request"])
                          for row in outcomes], [(2, "stream", 15), (None, None, None)])

    def test_completed_usage_must_agree_with_available_ledger(self):
        ledger = dict(run_id="first", source="provider-bill", input_tokens=80, output_tokens=20)
        result = dict(run_id="first", stop="submitted", reasoning_tokens=10)
        row = observation(self.trial, result, [self.event], ledger)
        self.assertIsNone(row["reasoning_tokens"])
        for bad in (dict(input_tokens=81), dict(output_tokens=0), dict(cached_input_tokens=20),
                    dict(run_id="other"), dict(source="unknown"), dict(reasoning_tokens=21)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                observation(self.trial, result, [self.event], ledger | bad)


def claude_message(kind, second, *content, **fields):
    return dict(type=kind, parent_tool_use_id=None, timestamp=f"2026-01-01T00:00:{second:06.3f}Z",
                message=dict(content=list(content), **fields))


def claude_response(number, second, *content):
    usage = dict(input_tokens=number, cache_read_input_tokens=3 * number, cache_creation_input_tokens=5 * number)
    return claude_message("assistant", second, *content, id=f"m{number}", usage=usage | dict(output_tokens=1))


def bash(key, command):
    return dict(type="tool_use", id=key, name="Bash", input=dict(command=command))


class StoppedSessionTests(unittest.TestCase):
    """The streams have the shape of real clients that were stopped while their third request was open."""

    def setUp(self):
        self.terminated = [
            dict(type="system", subtype="init"),
            claude_response(1, 1, bash("a", "stockroom-test")),
            claude_message("user", 17.5, dict(type="tool_result", tool_use_id="a", content="x")),
            claude_response(2, 18, bash("b", "stockroom-test")), claude_response(2, 18, dict(type="text", text="x")),
            claude_message("user", 20, dict(type="tool_result", tool_use_id="b", content="x"))]
        # The model's sum has the input that request 3 announced. The result's usage ends with request 2.
        self.interrupted = self.terminated + [claude_message("user", 40, dict(type="text", text="x")), dict(
            type="result", subtype="error_during_execution", is_error=True,
            usage=dict(input_tokens=3, cache_read_input_tokens=9, cache_creation_input_tokens=15, output_tokens=21),
            modelUsage=dict(m=dict(inputTokens=7, cacheReadInputTokens=21, cacheCreationInputTokens=35,
                                   outputTokens=22)))]
        self.codex = [dict(type="thread.started", thread_id="t"), dict(type="turn.started")]
        for kind, status in (("item.started", "in_progress"), ("item.completed", "completed")):
            self.codex.append(dict(type=kind, item=dict(
                id="item_1", type="command_execution", command="bash -lc stockroom-test", status=status)))
        self.session = [dict(type="session_meta", payload=dict(id="t"))]
        for n in (1, 2):
            self.session.append(dict(type="token_usage_record", payload=dict(
                thread_id="t", response_id=f"r{n}", usage=dict(
                    input_tokens=9 * n, cached_input_tokens=3 * n, cache_write_input_tokens=5 * n,
                    output_tokens=7 * n, reasoning_output_tokens=2 * n))))
        self.session.insert(2, dict(type="event_msg", payload=dict(
            type="item_completed", started_at_ms=1000, completed_at_ms=17500,
            item=dict(type="CommandExecution", command=["bash", "-lc", "stockroom-test"],
                      duration=dict(secs=13, nanos=0)))))

    def known(self, *numbers, source):
        names = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
                 "reasoning_tokens", "model_requests")
        return dict(complete=False, source=source, at_least=dict(zip(names, numbers)))

    def test_only_lower_bounds_are_stated(self):
        self.assertEqual(stopped("codex", self.codex, self.session),
                         self.known(27, 9, 15, 21, 6, 2, source="session-file"))
        self.assertEqual(stopped("claude-code", self.interrupted),
                         self.known(63, 21, 35, 21, None, 3, source="result"))
        self.assertEqual(stopped("claude-code", self.terminated),
                         self.known(27, 9, 15, None, None, 2, source="messages"))

    def test_a_session_whose_logged_requests_all_finished_stays_incomplete(self):
        end = self.interrupted[-1]
        end["modelUsage"]["m"] = dict(inputTokens=3, cacheReadInputTokens=9, cacheCreationInputTokens=15,
                                      outputTokens=21)
        self.assertEqual(stopped("claude-code", self.interrupted),
                         self.known(27, 9, 15, 21, None, 2, source="result"))

    def test_nothing_finished(self):
        self.assertEqual(stopped("codex", self.codex, self.session[:1]),
                         self.known(0, 0, 0, 0, 0, 0, source="session-file"))
        self.assertEqual(stopped("claude-code", self.terminated[:1]),
                         self.known(0, 0, 0, None, None, 0, source="messages"))

    def test_finished_streams_and_doubtful_records_are_refused(self):
        bill = dict(type="turn.completed", usage=dict(input_tokens=1, cached_input_tokens=0, output_tokens=1))
        record = self.session[1]
        end = self.interrupted[-1]
        other = dict(type="session_meta", payload=dict(id="sub"))
        for name, agent, events, session in (
                ("final Codex bill", "codex", self.codex + [bill], self.session),
                ("no session file", "codex", self.codex, []),
                ("session of another thread", "codex", self.codex, [other]),
                ("two sessions", "codex", self.codex, self.session + [other]),
                ("repeated record", "codex", self.codex, self.session + [record]),
                ("foreign record", "codex", self.codex,
                 self.session + [record | dict(payload=record["payload"] | dict(thread_id="s", response_id="r3"))]),
                ("record without usage", "codex", self.codex,
                 self.session + [record | dict(payload=dict(thread_id="t", response_id="r3"))]),
                ("final Claude bill", "claude-code",
                 self.terminated + [end | dict(subtype="success", is_error=False)], []),
                ("two models", "claude-code",
                 self.terminated + [end | dict(modelUsage=dict(end["modelUsage"], n=end["modelUsage"]["m"]))], []),
                ("bill below the messages", "claude-code", [claude_response(9, 0)] + self.interrupted, []),
                ("conflicting message", "claude-code", self.terminated + [claude_response(1, 9) | dict(
                    message=claude_response(3, 9)["message"] | dict(id="m1"))], []),
                ("subagent", "claude-code",
                 self.terminated + [claude_response(3, 9) | dict(parent_tool_use_id="a")], []),
                ("unknown client", "other", [], [])):
            with self.subTest(name), self.assertRaises(ValueError):
                stopped(agent, events, session)

    def test_a_partial_reading_is_no_receipt_result_or_bill(self):
        partial = stopped("codex", self.codex, self.session)
        trial, result = dict(agent="codex", run_id="first"), dict(run_id="first", stop="timeout")
        with self.assertRaises(ValueError):
            observation(trial, result, self.codex, partial)
        with self.assertRaises(ValueError):
            observation(trial, result, self.codex, partial | dict(run_id="first"))
        with self.assertRaises(ValueError):
            classify(next(demo(42)) | dict(stop="timeout") | partial, 60, 1)
        self.assertIsNone(charge_usd(partial, {}, currency="USD"))
        self.assertIsNone(charge_usd(partial["at_least"], {}, currency="USD"))
        # Even copied into the result, the bounds do not survive replay.
        row = observation(trial, result | partial["at_least"], self.codex)
        self.assertEqual({row[name] for name in partial["at_least"]}, {None})

    def test_one_stopped_session_without_a_total_blocks_the_estimate(self):
        rows = list(demo(42))
        rows[0] |= dict(stop="timeout", wall_s=60) | dict.fromkeys(
            ("input_tokens", "cached_input_tokens", "output_tokens", "model_requests", "model_requests_source"))
        estimates = [cell["efficiency"]["all"]["tokens_per_success"] for cell in score(rows, 42, 60, 1)["cells"]]
        self.assertEqual(estimates.count(None), 1)

    def test_command_waits(self):
        expected = [dict(command="stockroom-test", seconds=16.5)]
        self.assertEqual(commands("codex", self.codex, self.session), expected)
        self.assertEqual(commands("claude-code", self.terminated),
                         expected + [dict(command="stockroom-test", seconds=2.0)])
        self.assertEqual(commands("claude-code", self.terminated[:2]), [dict(command="stockroom-test", seconds=None)])
        self.assertEqual(commands("codex", self.codex[:3], self.session[:2]),
                         [dict(command="bash -lc stockroom-test", seconds=None)])

    def test_command_line_reads_a_cut_last_line(self):
        self.assertEqual(parse('{"type": "a"}\n\n{"type": "b"}'), [dict(type="a"), dict(type="b")])
        self.assertEqual(parse('{"type": "a"}\n{"type": ', cut=True), [dict(type="a")])
        for text, cut in (('{"type": "a"}\n{"type": ', False), ('{"type": \n{"type": "b"}\n', True)):
            with self.subTest(text), self.assertRaises(ValueError):
                parse(text, cut=cut)
        with tempfile.TemporaryDirectory() as temporary:
            session = Path(temporary, "session.jsonl")
            session.write_text("\n".join(map(json.dumps, self.session)) + '\n{"type": "tok', encoding="utf-8")
            run = subprocess.run([sys.executable, "-B", "-m", "benchmark.usage", "codex", "stopped",
                                  "--session", str(session)], input="\n".join(map(json.dumps, self.codex)) + "\n",
                                 cwd=Path(__file__).parents[1], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(run.stdout), stopped("codex", self.codex, self.session))


if __name__ == "__main__":
    unittest.main()
