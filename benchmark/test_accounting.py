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
