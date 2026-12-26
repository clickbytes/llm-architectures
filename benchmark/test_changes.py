import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from benchmark import changes, run
from benchmark.manifest import digest


class WorkspaceFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        host = Path(temporary.name).resolve()
        checkout = host / "checkout"
        self.baseline = checkout / "implementations" / "dotnet" / "layered"
        self.baseline.mkdir(parents=True)
        benchmark = checkout / "benchmark"
        benchmark.mkdir()
        (benchmark / "tasks.md").write_bytes(b"cards\n")
        (benchmark / "baseline.py").write_bytes(b"probe\n")
        sources = {
            "Stockroom.csproj": b"<Project/>\n", "Program.cs": b"header\nold\nsame\n",
            "Gone.cs": b"first\nsecond", "PreviouslyEmpty.cs": b"",
        }
        for name, data in sources.items():
            (self.baseline / name).write_bytes(data)
        self.run_id = "CAL-codex-layered"
        trial = dict(run_id=self.run_id, design="layered", task="CAL", agent="codex", repetition=1,
                     prompt_sha256=digest(b"prompt\n"))
        frozen = {
            "series": "E000", "commit": "1" * 40, "seed": 42, "trials": [trial],
            "sources": {"layered": {name: digest(data) for name, data in sources.items()}},
            "public_probe": digest(b"probe\n"),
        }
        for target in (
            patch.object(run, "ROOT", checkout),
            patch.object(run, "verify_inventory", return_value=(frozen, "f" * 64)),
            patch.object(run, "prompts", return_value={"CAL": "prompt\n"}),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.manifest = host / "manifest.json"
        self.trial_dir = host / "trial"
        run.prepare(self.manifest, destination=self.trial_dir, run_id=self.run_id)
        self.workspace = self.trial_dir / "workspace"


class ChangesTests(WorkspaceFixture):
    def report(self):
        return changes.summarize(self.manifest, self.trial_dir)

    def test_counts_changed_added_deleted_and_empty_files(self):
        (self.workspace / "Program.cs").write_bytes(b"header\r\nnew\r\nsame\r\n")
        (self.workspace / "Gone.cs").unlink()
        (self.workspace / "PreviouslyEmpty.cs").unlink()
        (self.workspace / "Empty.cs").touch()
        (self.workspace / "Nested").mkdir()
        (self.workspace / "Nested" / "New.cs").write_bytes(b"insert\nlast")
        self.assertEqual(self.report(), {
            "files_changed": 5, "lines_changed": 6, "added": 3, "deleted": 3,
            "paths": ["Empty.cs", "Gone.cs", "Nested/New.cs", "PreviouslyEmpty.cs", "Program.cs"],
        })

    def test_counts_root_and_nested_python_tests_with_project_changes(self):
        (self.workspace / "Program.cs").write_bytes(b"header\nnew\nsame\n")
        tests = self.workspace / "tests"
        (tests / "nested").mkdir(parents=True)
        (tests / "test_stock.py").write_bytes(b"import unittest\r\n")
        (tests / "nested" / "test_history.py").write_bytes(b"import unittest\n\n")
        self.assertEqual(self.report(), {
            "files_changed": 3, "lines_changed": 5, "added": 4, "deleted": 1,
            "paths": ["Program.cs", "tests/nested/test_history.py", "tests/test_stock.py"],
        })

    def test_ignores_root_build_directories_and_crlf_only_edits(self):
        for name in ("bin", "obj"):
            generated = self.workspace / name / "Release"
            generated.mkdir(parents=True)
            (generated / "artifact.dll").write_bytes(b"\0\xff")
        project = self.workspace / "Stockroom.csproj"
        project.write_bytes(b"<Project/>\r\n")
        self.assertEqual(self.report(), {
            "files_changed": 0, "lines_changed": 0, "added": 0, "deleted": 0, "paths": [],
        })
        self.assertEqual(project.read_bytes(), b"<Project/>\r\n")

    def test_counts_a_changed_final_line_terminator(self):
        (self.workspace / "Gone.cs").write_bytes(b"first\nsecond\n")
        self.assertEqual(self.report(), {
            "files_changed": 1, "lines_changed": 2, "added": 1, "deleted": 1, "paths": ["Gone.cs"],
        })

    def test_rejects_files_outside_source_allowlist(self):
        for name in ("new.dll", "Secrets.env", "bin", "Custom.csproj", "test_outside.py"):
            with self.subTest(name=name):
                path = self.workspace / name
                path.write_bytes(b"other\n")
                with self.assertRaisesRegex(ValueError, "unexpected file in source inventory"):
                    self.report()
                path.unlink()

    def test_rejects_non_python_or_nonportable_files_inside_tests(self):
        tests = self.workspace / "tests"
        tests.mkdir()
        for name in ("notes.json", "Program.cs", "case.PY", "test with spaces.py"):
            with self.subTest(name=name):
                path = tests / name
                path.write_bytes(b"other\n")
                with self.assertRaisesRegex(ValueError, "portable Python test path"):
                    self.report()
                path.unlink()

    def test_rejects_binary_or_invalid_text_in_source_files(self):
        for data in (b"\xff", b"a\0b", b"a\rb"):
            with self.subTest(data=data):
                (self.workspace / "Bad.cs").write_bytes(data)
                with self.assertRaisesRegex(ValueError, "expected UTF-8 source"):
                    self.report()

    def test_rejects_modified_metadata(self):
        path = self.trial_dir / "trial.json"
        original = json.loads(path.read_bytes())
        for amendments in ({"workspace": "../other"}, {"seed": 42.0}):
            with self.subTest(amendments=amendments):
                path.write_text(json.dumps(original | amendments), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "metadata differs"):
                    self.report()

    def test_rejects_changed_baseline_bytes(self):
        (self.baseline / "Program.cs").write_bytes(b"wrong checkout\n")
        with self.assertRaisesRegex(ValueError, "source hash"):
            self.report()

    def test_rejects_symlinks_in_tests_and_excluded_directories(self):
        for folder, name in (("tests", "test_link.py"), ("obj", "link.cs")):
            with self.subTest(folder=folder):
                parent = self.workspace / folder
                parent.mkdir()
                link = parent / name
                try:
                    link.symlink_to(self.baseline / "Program.cs")
                except OSError as error:
                    self.skipTest(f"symlink creation unavailable: {error}")
                with self.assertRaisesRegex(ValueError, "links and reparse points"):
                    self.report()
                link.unlink()

    def test_rejects_hard_linked_sources(self):
        try:
            (self.workspace / "Link.cs").hardlink_to(self.baseline / "Program.cs")
        except OSError as error:
            self.skipTest(f"hard link creation unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "hard-linked source"):
            self.report()

    def test_cli_prints_counts(self):
        output = io.StringIO()
        with redirect_stdout(output):
            changes.main(["--manifest", str(self.manifest), "--trial-dir", str(self.trial_dir)])
        self.assertEqual(json.loads(output.getvalue())["files_changed"], 0)
