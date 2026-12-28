import json
import sys
from contextlib import contextmanager
from unittest.mock import Mock, patch

from benchmark import controller, replay
from benchmark.test_changes import WorkspaceFixture


class ControllerTests(WorkspaceFixture):
    @contextmanager
    def provision(self, agent, workspace, probe):
        self.assertEqual(agent, "codex")
        self.assertEqual(workspace, self.workspace)
        self.assertEqual(probe, self.trial_dir / "public")
        script = """
import json, sys
assert sys.stdin.buffer.read() == b'prompt\\n'
print(json.dumps({"type":"turn.completed","usage":{
    "input_tokens":11,"output_tokens":5,"cached_input_tokens":2}}))
"""
        yield controller.Transport((sys.executable, "-B", "-c", script), Mock())

    def dispatch(self):
        return controller.dispatch(self.manifest, self.trial_dir, 10, self.provision,
                                   synthetic=True, config_sha256="b" * 64)

    def test_receipt_replay_and_refuse_overwrite(self):
        timing = self.dispatch()
        self.assertEqual(timing.stop, "submitted")
        with self.assertRaises(FileExistsError):
            self.dispatch()
        trial = controller.read(self.trial_dir / "trial.json")["trial"]
        result = dict(run_id=self.run_id, wall_s=timing.wall_s, stop="submitted",
                      built=True, acceptance=True, regression=True, workspace_sha256=controller.seal(self.workspace), cost_usd=None, integrity=True)
        controller.record(self.trial_dir / "result.json", result)
        folder = self.trial_dir.parent
        self.trial_dir.rename(folder / self.run_id)
        with patch.object(replay, "verify_inventory", return_value=(
                dict(series="E000", trials=[trial]), "f" * 64)):
            report = replay.replay(folder, 10, None)
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["outcomes"][0]["outcome"], "success")
            with self.assertRaises(ValueError):
                replay.replay(folder, 20, None)
            with self.assertRaises(ValueError):
                replay.replay(folder, 10, 1)
            code = folder / self.run_id / "workspace" / "Program.cs"
            original = code.read_bytes()
            code.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                replay.replay(folder, 10, None)
            code.write_bytes(original)
            (folder / self.run_id / "events.jsonl").write_text("{}")
            with self.assertRaises(ValueError):
                replay.replay(folder, 10, None)

    def test_refuse_dirty_staged_inputs_before_transport(self):
        for path in ("workspace/Program.cs", "workspace/extra.cs", "prompt.txt",
                     "public/baseline.py", "public/extra"):
            target = self.trial_dir / path
            original = target.read_bytes() if target.exists() else None
            target.write_bytes(b"changed")
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.dispatch()
            self.assertFalse((self.trial_dir / "attempt.json").exists())
            if original is None:
                target.unlink()
            else:
                target.write_bytes(original)

    def test_failed_provisioning_requires_infrastructure_review(self):
        with patch.object(self, "provision", side_effect=RuntimeError("no image")):
            with self.assertRaises(RuntimeError):
                self.dispatch()
        self.assertTrue((self.trial_dir / "attempt.json").exists())
        self.assertFalse((self.trial_dir / "timing.json").exists())
        with self.assertRaises(FileExistsError):
            self.dispatch()

    def test_recheck_at_dispatch(self):
        @contextmanager
        def provision(*args):
            (self.workspace / "Program.cs").write_text("provisioner edited code")
            yield controller.Transport((sys.executable,), Mock())

        with patch.object(self, "provision", provision), self.assertRaises(ValueError):
            self.dispatch()
        self.assertFalse((self.trial_dir / "events.jsonl").exists())

    def test_unreadable_submission_retains_timing(self):
        with patch.object(controller, "seal", side_effect=PermissionError()):
            timing = self.dispatch()
        receipt = controller.read(self.trial_dir / "timing.json")
        self.assertEqual(receipt["wall_s"], timing.wall_s)
        self.assertIsNone(receipt["workspace_sha256"])
        self.assertEqual(receipt["seal_error"], "PermissionError")

    def test_submit_receipt_cannot_be_over_limit(self):
        self.dispatch()
        path = self.trial_dir / "timing.json"
        timing = controller.read(path)
        timing.update(wall_s=11, stopped_ns=timing["started_ns"] + 11_000_000_000)
        path.write_text(json.dumps(timing))
        with self.assertRaisesRegex(ValueError, "transport exit"):
            controller.verify_capture(self.trial_dir, {"run_id": self.run_id}, "f" * 64, 10,
                                      dict(wall_s=11, stop="submitted"))
