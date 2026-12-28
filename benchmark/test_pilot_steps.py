import io
import json
import tempfile
import unittest
from pathlib import Path

from benchmark import pilot_steps
from benchmark.test_pilot import got, said, use


class StepTests(unittest.TestCase):
    def test_kinds(self):
        for command, expected in {"ls -R . | head -50; which stockroom-test": "list", "find . -name '*.cs' | xargs grep -n history": "search",
                                  "cd /workspace && cat A.cs; grep -n x B.cs": "read", "grep -n history Services | head -20": "search",
                                  "for f in *.cs; do echo $f; done": "other", "stockroom-test 2>&1 | tail -5": "test",
                                  "cat > tests/test_a.py <<'EOF'\nimport os\nEOF": "write", "codegraph explore 'GET /history'": "tool",
                                  "find . -type f -exec cat {} +": "read", "stockroom read 'GET /history' | head": "tool"}.items():
            self.assertEqual(pilot_steps.kind(dict(tool="Bash", worked=True, input=dict(command=command))), expected, command)
        self.assertEqual(pilot_steps.kind(dict(tool="Read", worked=False, input={})), "failed")
        self.assertEqual(pilot_steps.kind(dict(tool="Glob", worked=True, input={})), "list")

    def test_steps_and_report(self):
        events = [said(1, use("a", "Glob", pattern="*")), got("a", "12345"), said(2, use("b", "Read", file_path="A.cs")), got("b", "123"),
                  said(3, use("c", "Edit", file_path="A.cs")), got("c", "1")]
        with tempfile.TemporaryDirectory() as scratch:
            (Path(scratch) / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
            rows = pilot_steps.steps(Path(scratch))
        self.assertEqual([(r["list"], r["read"], r["write"]) for r in rows], [(5, 0, 0), (0, 3, 0), (0, 0, 1)])
        for row, context in zip(rows, (10, 20, 30)):
            row["context"] = context
        names = ["run", *rows[0]]
        table = io.StringIO("\n".join([",".join(names), *(",".join(map(str, ["x", *row.values()])) for row in rows)]))
        session = io.StringIO("run,task,size,design,arm,requests_before_edit\nx,L1,large,layered,,2\n")
        found, = pilot_steps.report(table, session)
        self.assertEqual((found["input"], found["first_context_again"], found["growth"], found["input_until_edit"]), (60, 30, 30, 30))
        self.assertEqual((found["characters_list"], found["characters_read"], found["characters_write"]), (5, 3, 0))


if __name__ == "__main__":
    unittest.main()
