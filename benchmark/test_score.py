import unittest

from benchmark.score import classify, demo, score


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(demo(42))

    def run_score(self):
        return score(self.rows, 42, 60, 1)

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
                    dict(built=False), dict(regression=None), dict(stop="infra")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                classify(self.rows[0] | bad, 60, 1)

    def test_failed_attempts(self):
        row = self.rows[0] | dict(acceptance=True)
        self.assertEqual(classify(row | dict(wall_s=61), 60, 1), "timeout")
        self.assertEqual(classify(row | dict(cost_usd=1.1), 60, 1), "budget")
        self.assertEqual(classify(row | dict(integrity=False), 60, 1), "integrity")
        failed = dict(built=False, acceptance=None, regression=None)
        self.assertEqual(classify(row | failed, 60, 1), "built")
