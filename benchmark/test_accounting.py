import unittest

from benchmark.replay import observation
from benchmark.score import classify, demo
from benchmark.usage import normalize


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
        ledger = dict(source="provider-ledger", run_id="first", input_tokens=100, output_tokens=30)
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

    def test_completed_usage_must_agree_with_available_ledger(self):
        ledger = dict(run_id="first", source="provider-ledger", input_tokens=80, output_tokens=20)
        result = dict(run_id="first", stop="submitted", reasoning_tokens=10)
        row = observation(self.trial, result, [self.event], ledger)
        self.assertIsNone(row["reasoning_tokens"])
        for bad in (dict(input_tokens=81), dict(output_tokens=0), dict(cached_input_tokens=20),
                    dict(run_id="other"), dict(source="unknown"), dict(reasoning_tokens=21)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                observation(self.trial, result, [self.event], ledger | bad)
