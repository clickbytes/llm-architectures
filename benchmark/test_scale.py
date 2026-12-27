import json
import math
import tempfile
import unittest
from fractions import Fraction
from itertools import product
from pathlib import Path

from benchmark.scale import (GOAL, T_CRITICAL, TABLE, file_turns, overhead_limit, percent, power_rows,
                             report, saving, saving_bound, session, sizes, source_for_goal, turns_for_goal)


def replay(turns, overhead, source, output, logs):
    """Bill request by request instead of using the closed form."""
    history = total = 0
    for request in range(turns):
        total += overhead + history + output
        history += output + logs + (source if request == 0 else 0)
    return total


class ScaleTests(unittest.TestCase):
    def test_session_totals(self):
        self.assertEqual(session(3, 100, 10, 2, 5), 3 * 102 + 2 * 10 + 7 * 3)
        self.assertEqual(session(1, 100, 50, 7, 9), 107)
        self.assertEqual(session(5, 0, 10), 40)
        for case in product((1, 2, 3, 9), (0, 40), (0, 13), (0, 3), (0, 8)):
            self.assertEqual(session(*case), replay(*case))
        for bad in ((0, 1, 1), (2, -1, 1), (2, 1, -1), (2, 1, 1, -1), (2, 1, 1, 0, -1)):
            with self.assertRaises(ValueError):
                session(*bad)

    def test_saving_never_passes_the_bound(self):
        for base, target in ((1444, 143), (257, 1367), (90, 90)):
            for h, t, o, l in product((0, 50, 9000), (1, 2, 30), (0, 20), (0, 60)):
                total = session(t, h, base, o, l)
                if total:
                    value = saving(total, session(t, h, target, o, l))
                    self.assertLessEqual(abs(value), abs(saving_bound(h, base, target)))
                    if t == 1 or base == target:
                        self.assertEqual(value, 0)
        self.assertIsNone(saving(session(1, 0, 10), session(1, 0, 5)))
        self.assertIsNone(saving_bound(0, 0, 0))

    def test_overhead_limit(self):
        self.assertEqual(overhead_limit(1000, 500), 1500)
        self.assertEqual(saving_bound(1500, 1000, 500), GOAL)
        self.assertEqual(overhead_limit(100, 80), 0)
        self.assertIsNone(overhead_limit(100, 81))
        self.assertIsNone(overhead_limit(100, 100))

    def test_turns_for_goal(self):
        self.assertEqual(turns_for_goal(10, 1000, 0), 8)
        self.assertEqual(turns_for_goal(5, 7, 0), 4)
        # Only history grows: total 2 x T(T - 1)/2, so 90 falls to 72 at nine turns.
        self.assertEqual(turns_for_goal(10, 0, 0, logs=2), 9)
        self.assertIsNone(turns_for_goal(1, 1000, 10))

    def test_source_for_goal(self):
        self.assertEqual(source_for_goal(2, 100), 50)
        self.assertEqual(saving(session(2, 100, 50), session(2, 100, 0)), GOAL)
        for fixed, share in ((222, 0), (0, Fraction(1, 2))):
            need = source_for_goal(20, 5000, 300, 700, fixed, share)
            base = session(20, 5000, need, 300, 700)
            self.assertEqual(saving(base, session(20, 5000, fixed + share * need, 300, 700)), GOAL)
        self.assertIsNone(source_for_goal(1, 100))
        self.assertIsNone(source_for_goal(9, 100, share=Fraction(4, 5)))
        self.assertEqual(source_for_goal(9, 0), 0)

    def test_measured_local_cards(self):
        for encoding, layered, slices in (("o200k_base", 320, 444), ("cl100k_base", 313, 435)):
            tasks = sizes()[encoding]
            for design, expected in (("layered", layered), ("vertical-slice", slices)):
                self.assertEqual(sum(t[design]["touched_before"] for t in tasks.values()), expected)
            # L1 saves two files and L2 none: (10 + 6) of 20 turns, overhead only.
            self.assertEqual(file_turns(tasks, 10, 2, 1000, 0), GOAL)
            self.assertIsNone(file_turns(tasks, 4, 2, 1000, 0))

    def test_incomplete_or_repeated_rows(self):
        lines = TABLE.read_text(encoding="ascii").splitlines()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sizes.csv"
            for changed in (lines[:2], lines[:1], lines + [lines[1]]):
                path.write_text("\n".join(changed) + "\n", encoding="ascii")
                with self.assertRaises(ValueError):
                    sizes(path)

    def test_interval_reference_value(self):
        # Student density with eight degrees of freedom, integrated by Simpson's rule.
        scale = math.gamma(4.5) / (math.sqrt(8 * math.pi) * math.gamma(4))
        step = T_CRITICAL / 1000
        area = sum((1 if i in (0, 1000) else 4 if i % 2 else 2) * (1 + (i * step) ** 2 / 8) ** -4.5
                   for i in range(1001)) * step / 3 * scale
        self.assertAlmostEqual(.5 - area, .025, places=5)

    def test_simulated_detection(self):
        rows = list(power_rows(2000, 7))
        self.assertEqual(rows, list(power_rows(2000, 7)))
        for row in rows:
            if row["true_saving_pct"] == 0:
                self.assertTrue(1 < row["interval_above_0_pct"] < 4)
            if row["true_saving_pct"] == 20:
                self.assertTrue(1 < row["interval_above_20_pct"] < 4)
        for a, b in zip(rows, rows[1:]):
            if a["session_cv"] == b["session_cv"]:
                self.assertLessEqual(a["interval_above_0_pct"], b["interval_above_0_pct"])

    def test_report_handles_edges_and_repeats(self):
        for args in (([1, 2], [0], 0, 0, 5, 1), ([20], [5000], 300, 700, 5, 1)):
            rows = [json.dumps(r, allow_nan=False) for r in report(*args)]
            self.assertEqual(rows, [json.dumps(r, allow_nan=False) for r in report(*args)])
        self.assertIsNone(percent(None))


if __name__ == "__main__":
    unittest.main()
