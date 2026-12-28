import unittest

from benchmark.score import classify, demo, score
from benchmark.usage import normalize
from benchmark.replay import observation
from benchmark.report import render


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(demo(42))

    def run_score(self):
        return score(self.rows, 42, 60, 1)

    def test_feature_cost_includes_failures_and_excludes_duplicate_cache(self):
        for row in self.rows:
            row["cost_usd"] = None
            row["reasoning_tokens"] = 20
            if row["run_id"].endswith("vertical-slice"):
                row["input_tokens"] = 425
        report = score(self.rows, 42, 60)
        self.assertIsNone(report["cells"][0]["spend_usd"])
        self.assertEqual(report["cells"][0]["efficiency"]["L1"]["tokens_per_success"], 1725)
        self.assertEqual(report["contrasts"][0]["token_comparison"]["codex"]["L"]["saved_pct"], 50)
        with self.assertRaises(ValueError):
            self.run_score()

    def test_missing_telemetry_prevents_ranking(self):
        self.rows[0]["output_tokens"] = None
        cells = self.run_score()["cells"]
        self.assertEqual(sum(c["efficiency"]["all"]["tokens_per_success"] is None for c in cells), 1)

    def test_usage_formats(self):
        turn = dict(type="turn.completed", usage=dict(input_tokens=50, cached_input_tokens=20, output_tokens=5))
        end = dict(type="result", usage=dict(input_tokens=45, cache_read_input_tokens=40,
                                             cache_creation_input_tokens=15, output_tokens=10))
        self.assertEqual(normalize("codex", [turn, turn]) | dict(cache_write_input_tokens=15),
                         normalize("claude-code", [end]))
        with self.assertRaises(ValueError):
            normalize("claude-code", [end, end])
        with self.assertRaises(ValueError):
            normalize("codex", [])

    def test_replay_checks_drift(self):
        trial = dict(agent="codex", run_id="test")
        event = dict(type="turn.completed", usage=dict(input_tokens=40, cached_input_tokens=10, output_tokens=2))
        result = dict(run_id="test", stop="submitted")
        self.assertEqual(observation(trial, result, [event])["input_tokens"], 40)
        with self.assertRaises(ValueError):
            observation(trial, result | dict(input_tokens=10), [event])
        with self.assertRaises(ValueError):
            observation(trial, result | dict(run_id="wrong"), [event])
        row = observation(trial, result | dict(stop="timeout"), [event])
        self.assertIsNone(row["input_tokens"])

    def test_denominators(self):
        cells = self.run_score()["cells"]
        self.assertEqual(len(cells), 8)
        for cell in cells:
            self.assertEqual(cell["n"], 18)
            self.assertEqual(cell["success_rate"], 2 / 3)
            self.assertAlmostEqual(cell["usd_per_success"], .3)
            self.assertEqual(cell["all_attempts"]["wall_s"]["p90"], 30)
            self.assertEqual(cell["successful_wall_s"]["median"], 15)
            self.assertEqual(cell["all_attempts"]["files_read"]["n"], 0)

    def test_report(self):
        html = render(self.run_score() | {"synthetic": True})
        self.assertIn("Synthetic demonstration", html)
        self.assertEqual(html.count("<details"), 11)
        self.assertIn("1,725", html)

    def test_zero_success_and_regressions(self):
        for row in self.rows:
            row["regression"] = False
        for cell in self.run_score()["cells"]:
            self.assertIsNone(cell["usd_per_success"])
            self.assertEqual(cell["regressions"], 18)
            self.assertEqual(cell["regression_evaluated"], 18)
            self.assertIsNone(cell["successful_wall_s"]["median"])

    def test_interaction(self):
        for row in self.rows:
            key = row["run_id"]
            row["acceptance"] = ("codex" in key) == key.endswith("vertical-slice")
        contrast = self.run_score()["contrasts"][0]
        self.assertEqual(contrast["codex_minus_claude_code_pp"], 200)

    def test_incomplete_and_duplicate(self):
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, "missing 1"):
            self.run_score()
        self.rows.append(self.rows[0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_score()

    def test_invalid_values(self):
        for bad in (dict(wall_s=-1), dict(cost_usd=float("nan")), dict(input_tokens=True),
                    dict(cached_input_tokens=1001), dict(reasoning_tokens=151),
                    dict(model_requests=0), dict(model_requests=1001), dict(model_requests=1.0),
                    dict(model_requests=None), dict(model_requests_source=None), dict(model_requests_source="bill"),
                    dict(cache_write_input_tokens=1001),
                    dict(built=False), dict(regression=None), dict(stop="infra")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                classify(self.rows[0] | bad, 60, 1)

    def test_sessions_report_mean_input_only_with_a_request_count(self):
        self.rows[0].update(model_requests=8)
        self.rows[1].update(model_requests=None, model_requests_source=None)
        self.rows[2].update(model_requests=8, input_tokens=None, cached_input_tokens=None)
        sessions = self.run_score()["sessions"]
        self.assertEqual([row["id"] for row in sessions], [row["run_id"] for row in self.rows])
        self.assertEqual([row["input_tokens_per_request"] for row in sessions[:3]], [125, None, None])
        self.assertEqual([row["model_requests"] for row in sessions[:3]], [8, None, 8])

    def test_failed_attempts(self):
        row = self.rows[0] | dict(acceptance=True)
        self.assertEqual(classify(row | dict(wall_s=61), 60, 1), "timeout")
        self.assertEqual(classify(row | dict(cost_usd=1.1), 60, 1), "budget")
        self.assertEqual(classify(row | dict(integrity=False), 60, 1), "integrity")
        failed = dict(built=False, acceptance=None, regression=None)
        self.assertEqual(classify(row | failed, 60, 1), "built")
