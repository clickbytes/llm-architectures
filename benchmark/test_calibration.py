import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmark.calibration import assess
from benchmark.controller import fingerprint, read, record
from benchmark.plan import AGENTS, DESIGNS


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        record(self.root / "evaluator.json", {"grade": "fixture"})
        evaluator = fingerprint(self.root / "evaluator.json")
        record(self.root / "config.json", {"evaluator_sha256": evaluator})
        self.report = {"series": "E000", "synthetic": True,
                       "config_sha256": fingerprint(self.root / "config.json"), "outcomes": []}
        for agent in AGENTS:
            for design in DESIGNS:
                key = f"CAL-{agent}-{design}"
                folder = self.root / key
                folder.mkdir()
                self.run_dir = folder
                counts = dict(input_tokens=42, output_tokens=7)
                requests = (None, None, None) if agent == "codex" else (6, "stream", 7.0)
                self.report["outcomes"].append(dict(
                    id=key, usage_source="stream", usage_available=True, model_requests=requests[0],
                    model_requests_source=requests[1], input_tokens_per_request=requests[2], **counts))
                (folder / "events.jsonl").write_text('{"type":"result"}\n')
                result = dict(run_id=key, workspace_sha256="b" * 64, integrity=True,
                              built=True, acceptance=False, regression=True)
                record(folder / "result.json", result)
                record(folder / "ledger.json", dict(run_id=key, source="wire-receipt", **counts))
                for i in (1, 2):
                    log = folder / f"grade-{i}.log"
                    log.write_text("test run")
                    record(folder / f"grade-{i}.json", dict(
                        job_id=f"job{i}", log_sha256=fingerprint(log), evaluator_sha256=evaluator, **result))

    def status(self):
        with patch("benchmark.calibration.replay", return_value=self.report):
            return assess(self.root)

    def test_synthetic_never_passes_and_a_model_failure_can_be_measurable(self):
        self.assertEqual(self.status()["issues"], ["requires live controller evidence"])
        self.report["synthetic"] = False
        self.assertEqual(self.status()["state"], "awaiting operator review")

    def test_request_counts_are_carried_and_their_absence_is_named(self):
        self.report["synthetic"] = False
        status = self.status()
        self.assertEqual(status["requests"], {
            f"CAL-claude-code-{design}": dict(
                model_requests=6, model_requests_source="stream", input_tokens_per_request=7.0) for design in DESIGNS})
        self.assertEqual(status["requests_unavailable"], [f"CAL-codex-{design}" for design in DESIGNS])
        self.assertEqual(status["issues"], [])

    def test_only_receipts_from_outside_the_client_count_as_independent(self):
        self.report["synthetic"] = False
        key, path = self.run_dir.name, self.run_dir / "ledger.json"
        receipt = read(path)
        for kind, issues in (("provider-bill", []), ("client-log", [f"{key} receipt depends on the client"]),
                             ("provider-ledger", [f"{key} unbound usage receipt", f"{key} receipt depends on the client"])):
            with self.subTest(kind=kind):
                path.write_text(json.dumps(receipt | dict(source=kind)))
                status = self.status()
                self.assertEqual(status["issues"], issues)
                self.assertEqual(key in status["independent_usage"], not issues)
        path.unlink()
        self.assertEqual(self.status()["issues"], [f"{key} lacks a usage receipt"])

    def test_unreconciled_charge_and_repeated_grader(self):
        path = self.run_dir / "grade-2.json"
        path.write_text(json.dumps(read(path) | dict(acceptance=True, job_id="job1")))
        self.report["outcomes"][-1]["output_tokens"] = 20
        reasons = str(self.status()["issues"])
        for text in ("unreconciled output_tokens", "grade 2 decision mismatch", "distinct grading jobs"):
            self.assertIn(text, reasons)

    def test_changed_evaluator_and_missing_log(self):
        (self.root / "evaluator.json").write_text("{}")
        self.assertIn("evaluator inventory mismatch", self.status()["issues"])
        (self.run_dir / "grade-2.log").unlink()
        with self.assertRaises(FileNotFoundError):
            self.status()

    def test_no_partial_or_pilot_series(self):
        self.report["outcomes"].pop()
        with self.assertRaises(ValueError):
            self.status()
        self.report["series"] = "E001"
        with self.assertRaises(ValueError):
            self.status()

    def test_partial_bills_cannot_validate_a_client(self):
        for row in self.report["outcomes"]:
            if row["id"].startswith("CAL-codex-"):
                row["usage_source"] = "ledger-only"
        (self.run_dir / "events.jsonl").write_text("   ")
        status = self.status()
        self.assertEqual(len(status["ledger_only"]), 4)
        self.assertIn("codex lacks a complete event stream", status["issues"])
        self.assertIn("lacks trace", str(status["issues"]))
