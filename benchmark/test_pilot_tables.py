import csv
import io
import tempfile
import unittest
from pathlib import Path

from benchmark import pilot_analysis as analysis, pilot_steps, pilot_tables
from benchmark.test_pilot_analysis import made

RESULTS = Path(__file__).resolve().parents[1] / "analysis" / "results"


def folder(home, sizes, prefix, column="size"):
    """Invented sessions with two requests each, 60 percent of the input before the first edit."""
    rows = list(csv.DictReader(io.StringIO(made(sizes).getvalue())))
    if prefix == "path":
        rows += [dict(row, design=analysis.SHORT, source_sha256="short") for row in rows if row["design"] == analysis.SLICES]
    for at, row in enumerate(rows):
        row.update(run=f"r{at}", service_seen_before_edit=.5, requests_before_edit=1, files_opened_before_edit=2, dollars=.1, seconds=9, test_runs=1)
        if column == "arm":
            row.update(arm="" if row["size"] == "plain" else row["size"], size="large", source_sha256=row["design"], tool_calls=2)
    with (home / f"{prefix}-sessions.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    with (home / f"{prefix}-steps.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, ["run", "request", "context", *pilot_steps.KINDS], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            for request, context in ((1, 60), (2, 40)):
                writer.writerow(dict(run=row["run"], request=request, context=context, **{**dict.fromkeys(pilot_steps.KINDS, 0), "read": 1234}))


class TableTests(unittest.TestCase):
    def test_tables_of_every_series(self):
        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch)
            folder(home, dict(small=1, area=.9, large=.8), "size")
            folder(home, dict(plain=.9, stockroom=.9, codegraph=.9), "tool", "arm")
            folder(home, dict(large=.9), "path")
            folder(home, dict(plain=.9, advice=.9, stockroom=.9), "advice", "arm")
            text = pilot_tables.text(home, draws=50)
        self.assertIn("| All tokens | 20 of 20 | 0% (0% to 0%) | 20% (20% to 20%) | 20 (20 to 20) |", text)
        self.assertIn("**supports a growing advantage**", text)
        self.assertIn("| `stockroom read` | All tokens | layers and slices | 40 | 0% (0% to 0%) |", text)
        self.assertIn("| 60% | 0 | 0 | 1,234 | 0 | 0 |", text)
        self.assertIn("| slices, short paths over slices | L1 | 10 | 0% (0% to 0%) |", text)
        self.assertIn("| All tokens | layers and slices | 40 | 0% (0% to 0%) |\n| All tokens | layers |", text)
        self.assertIn("advice over no advice: **speaks against a saving that matters**", text)
        self.assertIn("| slices over layers | L1 and L2 | 20 | 10% (10% to 10%) |", text)
        self.assertNotIn("\n\n\n", text)

    @unittest.skipUnless((RESULTS / "pilot.md").exists(), "no results yet")
    def test_saved_tables_are_those_of_the_script(self):
        self.assertEqual(pilot_tables.text(RESULTS), (RESULTS / "pilot.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
