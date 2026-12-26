import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from benchmark import manifest, run
from benchmark.plan import AGENTS, DESIGNS, schedule


class TrialPreparationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.host = Path(temporary.name).resolve()
        self.checkout = self.host / "checkout"
        self.baselines = self.checkout / "implementations" / "dotnet"
        self.benchmark = self.checkout / "benchmark"
        self.benchmark.mkdir(parents=True)
        (self.benchmark / "tasks.md").write_bytes((manifest.ROOT / "benchmark/tasks.md").read_bytes())
        (self.benchmark / "baseline.py").write_bytes(b"public probe\r\n")
        self.sources = {}
        for design in DESIGNS:
            base = self.baselines / design
            (base / "Endpoints").mkdir(parents=True)
            files = {"Stockroom.csproj": b"<Project/>\r\n", "Endpoints/Api.cs": b"// " + design.encode() + b"\n"}
            self.sources[design] = {}
            for name, data in files.items():
                (base / name).write_bytes(data)
                self.sources[design][name] = manifest.digest(data.replace(b"\r\n", b"\n"))
        self.inventory_path = self.host / "manifest.json"
        self.destination = self.host / "trial"
        for target in (run, manifest):
            root = patch.object(target, "ROOT", self.checkout)
            root.start()
            self.addCleanup(root.stop)
        inventory = patch.object(run, "inventory", side_effect=self.expected_inventory)
        self.regenerate = inventory.start()
        self.addCleanup(inventory.stop)

    def expected_inventory(self, seed, calibration):
        cards = manifest.prompts()
        trials = schedule(seed)
        if calibration:
            trials = [(f"CAL-{a}-{d}", "CAL", 1, a, d) for a in AGENTS for d in DESIGNS]
        return {
            "schema": 1,
            "series": "E000" if calibration else "E001",
            "seed": seed,
            "commit": "1" * 40,
            "sources": self.sources,
            "public_probe": manifest.digest(b"public probe\n"),
            "trials": [
                dict(run_id=key, task=task, repetition=rep, agent=agent, design=design,
                     prompt_sha256=manifest.digest(cards[task].encode()))
                for key, task, rep, agent, design in trials
            ],
        }

    def freeze(self, *, calibration=False):
        self.frozen = self.expected_inventory(42, calibration)
        self.inventory_path.write_text(json.dumps(self.frozen), encoding="utf-8-sig")

    def test_materializes_selected_trial_without_extra_inputs(self):
        self.freeze()
        (self.baselines / "layered" / "local.env").write_bytes(b"UNTRACKED=example\n")
        private = self.benchmark / "private"
        private.mkdir()
        (private / "hidden.py").write_bytes(b"private evaluator\n")
        output = io.StringIO()
        with redirect_stdout(output):
            run.main(["--manifest", str(self.inventory_path), "--destination", str(self.destination),
                      "--run-id", "42-L1-1-codex-layered"])
        metadata = json.loads(output.getvalue())
        self.assertEqual(metadata, json.loads((self.destination / "trial.json").read_bytes()))
        self.assertEqual(metadata["manifest_sha256"], manifest.digest(self.inventory_path.read_bytes()))
        self.assertEqual(metadata["trial"]["run_id"], "42-L1-1-codex-layered")
        self.assertEqual(metadata["sources"], self.sources["layered"])
        self.assertEqual(
            {name.name for name in self.destination.iterdir()}, {"workspace", "prompt.txt", "public", "trial.json"}
        )
        workspace = self.destination / "workspace"
        self.assertEqual(
            {path.relative_to(workspace).as_posix() for path in workspace.rglob("*") if path.is_file()},
            {"Stockroom.csproj", "Endpoints/Api.cs"},
        )
        self.assertEqual((workspace / "Stockroom.csproj").read_bytes(), b"<Project/>\n")
        self.assertEqual((workspace / "Endpoints/Api.cs").read_bytes(), b"// layered\n")
        self.assertEqual((self.destination / "prompt.txt").read_bytes(), manifest.prompts()["L1"].encode())
        public = self.destination / "public"
        self.assertEqual({path.name for path in public.iterdir()}, {"baseline.py"})
        self.assertEqual((self.destination / metadata["public_probe"]).read_bytes(), b"public probe\n")
        self.assertEqual(metadata["public_probe_sha256"], manifest.digest(b"public probe\n"))

    def test_dry_run_selects_calibration_trial_by_coordinates(self):
        self.freeze(calibration=True)
        metadata = run.prepare(
            self.inventory_path, dry_run=True, destination=self.destination,
            architecture="moduleapps", agent="claude-code", task="CAL", repetition=1,
        )
        self.assertEqual(metadata["trial"]["run_id"], "CAL-claude-code-moduleapps")
        self.assertEqual(metadata["series"], "E000")
        self.assertFalse(self.destination.exists())

    def test_rejects_unknown_incomplete_or_ambiguous_selection(self):
        self.freeze(calibration=True)
        for selection in ({}, {"run_id": "42-L1-1-codex-layered"}, {"architecture": "layered"},
                          {"run_id": "CAL-codex-layered", "task": "CAL"}):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                run.prepare(self.inventory_path, dry_run=True, **selection)

    def test_rejects_modified_trial_row_before_writing(self):
        self.freeze()
        self.frozen["trials"][0]["repetition"] = float(self.frozen["trials"][0]["repetition"])
        self.inventory_path.write_text(json.dumps(self.frozen), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "inventory differs"):
            run.prepare(self.inventory_path, run_id="42-L1-1-codex-layered", destination=self.destination)
        self.assertFalse(self.destination.exists())

    def test_rejects_duplicate_fields(self):
        self.inventory_path.write_text('{"schema": 1, "schema": 1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate manifest field"):
            run.prepare(self.inventory_path, run_id="42-L1-1-codex-layered", dry_run=True)
        self.regenerate.assert_not_called()

    def test_rechecks_copied_source_hash(self):
        self.freeze()
        (self.baselines / "layered" / "Endpoints" / "Api.cs").write_bytes(b"// different\n")
        with self.assertRaisesRegex(ValueError, "source hash"):
            run.prepare(self.inventory_path, run_id="42-L1-1-codex-layered", destination=self.destination)
        self.assertFalse(self.destination.exists())

    def test_rechecks_dispatched_prompt_hash(self):
        self.freeze(calibration=True)
        cards = manifest.prompts()
        cards["CAL"] += "Another instruction\n"
        with patch.object(run, "prompts", return_value=cards), self.assertRaisesRegex(ValueError, "prompt hash"):
            run.prepare(self.inventory_path, run_id="CAL-codex-layered", dry_run=True)

    def test_rechecks_public_probe_hash(self):
        self.freeze(calibration=True)
        (self.benchmark / "baseline.py").write_bytes(b"modified public probe\n")
        with self.assertRaisesRegex(ValueError, "public probe hash"):
            run.prepare(self.inventory_path, run_id="CAL-codex-layered", destination=self.destination)
        self.assertFalse(self.destination.exists())

    def test_rejects_missing_or_unsafe_destination(self):
        self.freeze()
        self.destination.mkdir()
        existing = self.destination / "keep.txt"
        existing.write_bytes(b"keep")
        for destination in (None, Path("relative"), self.checkout / "trial", self.destination,
                            self.host / ".." / "trial", self.host / "absent" / "trial"):
            with self.subTest(destination=destination), self.assertRaises((ValueError, FileNotFoundError)):
                run.prepare(self.inventory_path, run_id="42-L1-1-codex-layered", destination=destination)
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_rejects_redirected_source_before_inventory_reads(self):
        self.freeze(calibration=True)
        src = self.baselines / "layered" / "Endpoints" / "Api.cs"
        target = self.host / "outside.cs"
        target.write_bytes(src.read_bytes())
        src.unlink()
        try:
            src.symlink_to(target)
        except OSError as error:
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "links and reparse points"):
            run.prepare(self.inventory_path, run_id="CAL-codex-layered", dry_run=True)
        self.regenerate.assert_not_called()

    def test_rejects_redirected_destination_parent(self):
        self.freeze(calibration=True)
        alias = self.host / "alias"
        try:
            alias.symlink_to(self.checkout, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "links and reparse points"):
            run.prepare(self.inventory_path, run_id="CAL-codex-layered", destination=alias / "trial")
        self.assertFalse((self.checkout / "trial").exists())

    def test_rejects_non_source_and_ambiguous_paths(self):
        for names in (("../outside.cs",), ("C:/secret.cs",), ("folder\\file.cs",), ("NUL.cs",),
                      (".git/a.cs",), (".env",), ("obj/generated.cs",), ("one//file.cs",),
                      ("Group/Api.cs", "group/Service.cs"), ("x.cs", "x.cs/y.cs")):
            with self.subTest(names=names), self.assertRaises(ValueError):
                list(run.source_paths(dict.fromkeys(names)))

    def test_cleans_up_if_writing_fails(self):
        self.freeze()
        with patch.object(run.json, "dump", side_effect=OSError("simulated write error")):
            with self.assertRaisesRegex(OSError, "simulated write error"):
                run.prepare(self.inventory_path, run_id="42-L1-1-codex-layered", destination=self.destination)
        self.assertFalse(self.destination.exists())
        self.assertTrue(self.inventory_path.is_file())
