import csv
import itertools
import unittest
from pathlib import Path

from benchmark.context_cost import Counter, CHECKSUMS, footprint
from benchmark.plan import DESIGNS, TASKS


class ContextTests(unittest.TestCase):
    def test_merge_order_and_file_boundaries(self):
        for name in CHECKSUMS:
            counter = Counter(name, {b"ab": 2, b"bc": 1, b"bcd": 3})
            self.assertEqual(counter.count(b"abcd"), 2)
            self.assertEqual(counter.count(b"abcd\r\n"), counter.count(b"abcd\n"))
            self.assertEqual(counter.count(b""), 0)
            with self.assertRaises(ValueError):
                counter.count(b"\xff")
            self.assertEqual(footprint(counter, {"a.cs": b"a", "b.cs": b"b"},
                                       {"a.cs": b"ab", "b.cs": b"b", "c.cs": b"a", "x.py": b"abc"}),
                             dict(files=2, baseline_tokens=2, touched_before=1, touched_after=2))

    def test_published_snapshot(self):
        with Path(__file__).with_name("reference-context.csv").open(encoding="ascii") as stream:
            rows = list(csv.DictReader(stream))
        self.assertCountEqual([(r["encoding"], r["architecture"], r["task"]) for r in rows],
                              itertools.product(CHECKSUMS, DESIGNS, TASKS))
        constant = {}
        for r in rows:
            for keys, values in ((("encoding", "task"), ("prompt_tokens",)),
                                 (("encoding", "architecture"), ("baseline_tokens",)),
                                 (("architecture", "task"), ("files", "edited_lines"))):
                key = tuple(r[k] for k in keys)
                value = tuple(int(r[k]) for k in values)
                self.assertEqual(constant.setdefault(key, value), value)
            self.assertGreater(int(r["touched_after"]), 0)
            self.assertLessEqual(int(r["touched_before"]), int(r["baseline_tokens"]))
