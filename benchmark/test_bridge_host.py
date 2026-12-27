"""Opt-in checks of the bridge on a real Linux Docker host. See RUNNER.md for the command."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from benchmark import bridge, controller, reading
from benchmark.plan import AGENTS
from benchmark.synthetic_client import PROTECTED


IMAGE = os.environ.get("STOCKROOM_BRIDGE_IMAGE")
ACCEPTANCE = os.environ.get("STOCKROOM_BRIDGE_ACCEPTANCE")


class HostFixture(unittest.TestCase):
    acceptance = "raise SystemExit('unused')\n"

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="bridge-", dir=Path.home())
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name).resolve() / "series"
        cls.docker = bridge.Docker.local(IMAGE)
        acceptance = cls.root.parent / "acceptance.py"
        acceptance.write_text(cls.acceptance)
        cls.rows = bridge.prepare(cls.docker, cls.root, acceptance, 120, {})

    def next_row(self, agent="codex"):
        return self.rows.pop(next(i for i, row in enumerate(self.rows) if row["agent"] == agent))


@unittest.skipUnless(IMAGE, "opt in with STOCKROOM_BRIDGE_IMAGE on a Linux Docker host")
class MisbehavingClientTests(HostFixture):
    def run_mode(self, mode, seconds=20, agent="claude-code"):
        row = self.next_row(agent)
        folder = self.root / row["run_id"]
        tools = bridge.synthetic_tools(self.root, row, {})
        graded = []

        class Ungraded(bridge.Docker):
            def grade(self, submission, evaluator, task, log):
                graded.append(submission)
                log.write_text("not graded\n")
                return f"job{len(graded)}", dict(built=False, acceptance=None, regression=None)

        docker = Ungraded(self.docker.command, self.docker.image, self.docker.user)
        result = bridge.trial(docker, self.root, row, bridge.synthetic_client(row["agent"], "--mode", mode),
                              tools, seconds, synthetic=True)
        identifier = controller.read(folder / "container.json")["created"]["Id"]
        listed = subprocess.run([*self.docker.command, "ps", "--all", "--quiet", "--no-trunc"],
                                stdout=subprocess.PIPE, text=True, check=True).stdout.split()
        self.assertNotIn(identifier, listed)
        self.assertTrue(all(path.lstat().st_uid == os.getuid() for path in (folder / "workspace").rglob("*")))
        self.assertEqual(len(graded), 0 if result["workspace_sha256"] is None else 2)
        return result, folder

    def test_deadline_kills_a_client_that_hangs(self):
        result, folder = self.run_mode("hang", 5, agent="codex")
        self.assertEqual((result["stop"], result["integrity"]), ("timeout", True))
        self.assertLess(result["wall_s"], 60)
        self.assertEqual(controller.read(folder / "container.json")["state"]["ExitCode"], 137)

    def test_background_process_ends_with_the_client(self):
        result, folder = self.run_mode("background")
        self.assertEqual(result["stop"], "submitted")
        late = folder / "workspace" / "late.txt"
        size = late.stat().st_size
        self.assertGreater(size, 0)
        time.sleep(1)
        self.assertEqual(late.stat().st_size, size)
        self.assertEqual(controller.seal(folder / "workspace"), result["workspace_sha256"])

    def test_session_file_outlives_the_container(self):
        _, folder = self.run_mode("background", agent="codex")
        session = reading.parse((folder / "state/sessions/rollout-synthetic.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(reading.steps("codex", [], session)[:2], (2, 1))

    def test_only_workspace_and_state_are_writable(self):
        result, folder = self.run_mode("escape", agent="codex")
        self.assertEqual(result["stop"], "submitted")
        attempts = (folder / "stderr.log").read_text().splitlines()
        self.assertEqual([line.split(":")[0] for line in attempts], [f"refused {path}" for path in PROTECTED])

    def test_unsealable_workspace_is_never_graded(self):
        result, folder = self.run_mode("unsealable")
        self.assertEqual((result["stop"], result["integrity"], result["workspace_sha256"]), ("submitted", False, None))
        self.assertEqual(controller.read(folder / "timing.json")["seal_error"], "ValueError")

    def test_client_whose_commands_all_fail_is_an_infrastructure_failure(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), self.assertRaises(bridge.InfrastructureFailure):
                self.run_mode("blocked", agent=agent)
        verdicts = list(self.root.glob("*/infrastructure.json"))
        self.assertEqual(len(verdicts), len(AGENTS))
        self.assertFalse(any((path.parent / "result.json").exists() for path in verdicts))

    def test_failing_client_is_an_agent_error(self):
        result, folder = self.run_mode("fail", agent="codex")
        self.assertEqual(result["stop"], "agent_error")
        self.assertEqual(controller.read(folder / "timing.json")["returncode"], 3)
        self.assertEqual((folder / "stderr.log").read_text(), "synthetic failure\n")


@unittest.skipUnless(IMAGE and ACCEPTANCE, "opt in with STOCKROOM_BRIDGE_IMAGE and STOCKROOM_BRIDGE_ACCEPTANCE")
class RejectedSubmissionTests(HostFixture):
    acceptance = Path(ACCEPTANCE).read_text(encoding="utf-8") if ACCEPTANCE else ""

    def submit(self, patch):
        row = self.next_row()
        result = bridge.trial(self.docker, self.root, row, bridge.synthetic_client(row["agent"]),
                              bridge.synthetic_tools(self.root, row, patch), 120, synthetic=True)
        self.assertEqual((result["stop"], result["integrity"]), ("submitted", True))
        event = controller.json.loads((self.root / row["run_id"] / "events.jsonl").read_text().splitlines()[2])
        return tuple(result[key] for key in ("built", "acceptance", "regression")), event["item"]["exit_code"]

    def test_unchanged_service_fails_acceptance_only(self):
        self.assertEqual(self.submit({}), ((True, False, True), 0))

    def test_service_that_does_not_compile(self):
        self.assertEqual(self.submit({"Broken.cs": "broken"}), ((False, None, None), 1))

    def test_changed_baseline_behavior_fails_regression(self):
        decisions, status = self.submit({"Storage.cs": [["('A12',100)", "('A12',99)"]]})
        self.assertEqual((decisions[0], decisions[2], status), (True, False, 1))


if __name__ == "__main__":
    unittest.main()
