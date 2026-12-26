import unittest

from benchmark.score import demo, score
from benchmark.sensitivity import diagnose


class TaskSensitivityTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(demo(42))

    def test_full_cost_ratio_matches_scorer_in_every_group(self):
        for i, row in enumerate(self.rows):
            row["output_tokens"] += i
        report = score(self.rows, 42, 60)
        output = diagnose(report | {"synthetic": True})
        self.assertTrue(output["synthetic"])
        self.assertEqual(len(output["comparisons"]), 24)
        for row in output["comparisons"]:
            reference = next(c for c in report["contrasts"] if c["base"] == row["base"])
            expected = reference["token_comparison"][row["agent"]][row["group"]]
            self.assertEqual(row["full"]["saved_pct"], expected["saved_pct"])
            self.assertEqual(row["full"]["within_success_margin"], expected["within_success_margin"])

    def test_single_feature_can_reverse_the_cost_direction(self):
        for row in self.rows:
            if row["run_id"].endswith("codex-vertical-slice"):
                row["input_tokens"] = 200 if "-L1-" in row["run_id"] else 1200
        local = diagnose(score(self.rows, 42, 60))["comparisons"][1]
        self.assertEqual(local["group"], "L")
        self.assertGreater(local["full"]["saved_pct"], 0)
        self.assertLess(local["omit_one_task"]["L1"]["saved_pct"], 0)

    def test_one_delivery_costs_more_than_five_points(self):
        row = next(r for r in self.rows if r["run_id"] == "42-L1-1-codex-vertical-slice")
        row.update(acceptance=False, output_tokens=None)
        overall = diagnose(score(self.rows, 42, 60))["comparisons"][0]
        self.assertFalse(overall["full"]["within_success_margin"])
        self.assertIsNone(overall["full"]["saved_pct"])
        self.assertTrue(overall["omit_one_task"]["L1"]["within_success_margin"])
        self.assertEqual(overall["omit_one_task"]["L1"]["saved_pct"], 0)
        self.assertIsNone(overall["omit_one_task"]["L2"]["saved_pct"])

    def test_wrong_series_and_duplicates(self):
        report = score(self.rows, 42, 60)
        with self.assertRaises(ValueError):
            diagnose(report | {"series": "E000"})
        with self.assertRaises(ValueError):
            diagnose(report | {"cells": report["cells"] * 2})
