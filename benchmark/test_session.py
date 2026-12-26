import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from benchmark.session import capture


class TimingTests(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.folder = Path(private.name)

    def command(self, script):
        return [sys.executable, "-I", "-B", "-c", script]

    def test_submitted_stdin_and_separate_stderr(self):
        script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); print('debug',file=sys.stderr)"
        prompt = b'{"type":"fixture"}\n'
        timing = capture(self.command(script), prompt, self.folder, 10)
        self.assertEqual(timing.stop, "submitted")
        self.assertEqual(timing.returncode, 0)
        self.assertEqual((self.folder / "events.jsonl").read_bytes(), prompt)
        self.assertEqual((self.folder / "stderr.log").read_text().strip(), "debug")
        with self.assertRaises(FileExistsError):
            capture(self.command(script), prompt, self.folder, 10)

    def test_nonzero_exit_is_not_a_submission(self):
        timing = capture(self.command("raise SystemExit(4)"), b"x", self.folder, 10)
        self.assertEqual((timing.stop, timing.returncode), ("agent_error", 4))

    def test_interruption_preserves_bytes_and_cancels(self):
        cancel = Mock()
        timing = capture(self.command("import time;time.sleep(30)"), b"x", self.folder, .1,
                         cancel=cancel)
        self.assertEqual(timing.stop, "timeout")
        self.assertIsNone(timing.returncode)
        self.assertTrue((self.folder / "events.jsonl").exists())
        cancel.assert_called_once_with()

    @unittest.skipUnless(os.environ.get("STOCKROOM_DEADLINE_TEST") == "1",
                         "opt in to the 900 second deadline check")
    def test_full_deadline_with_streaming_progress(self):
        script = """
import json, sys, time
sys.stdin.buffer.read()
start = time.monotonic()
for i in range(100):
    print(json.dumps({"type":"heartbeat","i":i,"elapsed":time.monotonic()-start}), flush=True)
    time.sleep(10)
"""
        cancel = Mock()
        timing = capture(self.command(script), b"timing fixture", self.folder, 900, cancel=cancel)
        cancel.assert_called_once_with()
        self.assertEqual(timing.stop, "timeout")
        self.assertGreaterEqual(timing.wall_s, 900)
        self.assertLess(timing.wall_s, 905)
        rows = [json.loads(line) for line in (self.folder / "events.jsonl").read_text().splitlines()]
        self.assertEqual([r["i"] for r in rows], list(range(len(rows))))
        self.assertGreater(rows[-1]["elapsed"], 870)
        print(f"Deadline {timing.wall_s:.3f}s, {len(rows)} consecutive synthetic events retained")

    def test_slow_launch_reduces_remaining_budget_and_late_exit_cancels(self):
        cancel = Mock()
        with patch("benchmark.session.subprocess.Popen") as popen, patch(
                "benchmark.session.time.monotonic_ns", side_effect=[0, 3_000_000_000, 10_000_000_001]):
            process = popen.return_value.__enter__.return_value
            process.returncode = 0
            timing = capture(self.command(""), b"x", self.folder, 10, cancel=cancel)
        process.communicate.assert_called_once_with(b"x", timeout=7)
        self.assertEqual(timing.stop, "timeout")
        self.assertEqual(timing.stopped_ns - timing.started_ns, 10_000_000_001)
        cancel.assert_called_once_with()

    def test_launch_exhausts_budget_before_prompt(self):
        cancel = Mock()
        with patch("benchmark.session.subprocess.Popen") as popen, patch(
                "benchmark.session.time.monotonic_ns", side_effect=[0, 2_000_000_000, 2_000_000_001]):
            process = popen.return_value.__enter__.return_value
            timing = capture(self.command(""), b"x", self.folder, 1, cancel=cancel)
        process.communicate.assert_not_called()
        process.kill.assert_called_once_with()
        self.assertEqual(timing.stop, "timeout")
        cancel.assert_called_once_with()

    def test_early_os_timeout_does_not_cancel_a_submission_before_deadline(self):
        cancel = Mock()
        clock = [0, 0, 992_000_000, 998_000_000]
        with patch("benchmark.session.subprocess.Popen") as popen, patch(
                "benchmark.session.time.monotonic_ns", side_effect=clock):
            process = popen.return_value.__enter__.return_value
            process.communicate.side_effect = subprocess.TimeoutExpired("fixture", 1)
            process.returncode = 0
            timing = capture(self.command(""), b"x", self.folder, 1, cancel=cancel)
        self.assertAlmostEqual(process.wait.call_args.kwargs["timeout"], .008)
        self.assertEqual(timing.stop, "submitted")
        process.kill.assert_not_called()
        cancel.assert_not_called()

    def test_repeated_early_timeouts_stop_at_the_monotonic_deadline(self):
        cancel = Mock()
        clock = [0, 0, 990_000_000, 997_000_000, 1_000_000_000, 1_001_000_000]
        with patch("benchmark.session.subprocess.Popen") as popen, patch(
                "benchmark.session.time.monotonic_ns", side_effect=clock):
            process = popen.return_value.__enter__.return_value
            expired = subprocess.TimeoutExpired("fixture", 1)
            process.communicate.side_effect = expired
            process.wait.side_effect = [expired, expired, 1]
            cancel.side_effect = lambda: self.assertEqual(process.wait.call_count, 3)
            timing = capture(self.command(""), b"x", self.folder, 1, cancel=cancel)
        self.assertEqual(timing.stop, "timeout")
        self.assertEqual(timing.wall_s, 1.001)
        process.kill.assert_called_once_with()
        cancel.assert_called_once_with()
