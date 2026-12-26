import unittest
from itertools import product

from benchmark.plan import AGENTS, DESIGNS, TASKS, schedule
from benchmark.manifest import prompts


class PromptTests(unittest.TestCase):
    def test_isolation(self):
        cards = prompts()
        self.assertEqual(len(cards), 7)
        self.assertIn("Idempotency-Key", cards["S1"])
        self.assertIn("/catalog/count", cards["CAL"])
        for task, body in cards.items():
            self.assertIn("C# service", body)
            if task != "CAL":
                self.assertNotIn("/catalog/count", body)
            if task != "S1":
                self.assertNotIn("Idempotency-Key", body)


class ScheduleTests(unittest.TestCase):
    def test_complete_blocks(self):
        rows = list(schedule(42))
        self.assertEqual(len(rows), 144)
        self.assertEqual(len({row[0] for row in rows}), len(rows))
        self.assertCountEqual(
            [row[1:] for row in rows], product(TASKS, range(1, 4), AGENTS, DESIGNS)
        )
        for i in range(0, len(rows), 8):
            block = rows[i:i + 8]
            self.assertEqual(len({row[1:3] for row in block}), 1)
            self.assertCountEqual([row[3:] for row in block], product(AGENTS, DESIGNS))

    def test_replay(self):
        def order(seed):
            return [row[1:] for row in schedule(seed)]

        self.assertEqual(order(42), order(42))
        self.assertNotEqual(order(42), order(43))
