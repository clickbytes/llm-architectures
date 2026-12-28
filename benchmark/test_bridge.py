import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from benchmark import bridge, calibration, controller, grader, synthetic_client
from benchmark.test_changes import WorkspaceFixture
from benchmark.usage import normalize


FAKE_DOCKER = r"""
import json, os, signal, subprocess, sys, uuid
from pathlib import Path

home = Path(__file__).parent
plan = json.loads((home / "plan.json").read_text())
name, *args = sys.argv[1:]
identifier = args[-1] if args else None
state = home / f"{identifier}.json"

def save(data, path=None):
    (path or state).write_text(json.dumps(data))

if name == "create":
    flags, mounts, security = {}, [], []
    while args[0].startswith("--"):
        flag = args.pop(0)
        value = args.pop(0) if flag not in ("--interactive", "--read-only") else True
        if flag == "--mount":
            fields = dict((part.split("=", 1) + [""])[:2] for part in value.split(","))
            mounts.append(dict(Type=fields["type"], Source=fields["source"], Destination=fields["target"],
                               RW="readonly" not in fields))
        else:
            flags[flag] = value
    image, *command = args
    path, _, options = flags["--tmpfs"].partition(":")
    data = dict(Id=uuid.uuid4().hex, Image=image, State=dict(Status="created", ExitCode=0, Error=""), Mounts=mounts,
                Config=dict(User=flags["--user"], Cmd=command, Entrypoint=None), Environment=flags.get("--env"),
                HostConfig=dict(NetworkMode=flags["--network"], IpcMode=flags["--ipc"], Privileged=False,
                    PidMode="", ReadonlyRootfs=flags.get("--read-only", False), Tmpfs={path: options},
                    NanoCpus=int(flags["--cpus"]) * 10**9, Memory=int(flags["--memory"][:-1]) * 1024**3,
                    PidsLimit=int(flags["--pids-limit"]), CapAdd=None, CapDrop=[flags["--cap-drop"]],
                    SecurityOpt=[flags["--security-opt"]]))
    data["HostConfig"].update(plan.get("host", {}))
    save(data, home / f"{data['Id']}.json")
    with (home / "created.jsonl").open("a") as log:
        log.write(json.dumps(data) + "\n")
    print(data["Id"])
elif name == "inspect":
    print(json.dumps([json.loads(state.read_text())]))
elif name == "start":
    data = json.loads(state.read_text())
    if plan.get("cannot_start"):
        sys.exit("OCI runtime create failed")
    if "/opt/evaluator" in (mount["Destination"] for mount in data["Mounts"]):
        print("grading log", flush=True)
        code = plan["grades"].pop(0)
        save(plan, home / "plan.json")
    else:
        sources = {mount["Destination"]: mount["Source"] for mount in data["Mounts"]}
        command = [sys.executable, "-B", sources["/opt/client"] + data["Config"]["Cmd"][1][len("/opt/client"):]]
        client = subprocess.Popen(command, cwd=sources["/workspace"])
        data["State"].update(Status="running", Pid=client.pid)
        save(data)
        code = client.wait()
    data["State"].update(Status="exited", ExitCode=code)
    save(data)
    sys.exit(plan.get("reported", code))
elif name == "kill":
    data = json.loads(state.read_text())
    if data["State"]["Status"] != "running":
        sys.exit("is not running")
    os.kill(data["State"]["Pid"], signal.SIGTERM)
    data["State"].update(Status="exited", ExitCode=137)
    save(data)
elif name == "wait":
    print(json.loads(state.read_text())["State"]["ExitCode"])
elif name == "rm":
    state.unlink()
"""

SUBMIT = """
import json, sys
assert sys.stdin.buffer.read() == b"prompt\\n"
open("Program.cs", "a").write("changed\\n")
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 9, "output_tokens": 1, "cached_input_tokens": 0}}))
"""


def codex_item(kind, status, number=1, **fields):
    event = "item.started" if status == "in_progress" else "item.completed"
    return dict(type=event, item=dict(id=f"item_{number}", type=kind, status=status, **fields))


def claude_call(number, *results):
    call = dict(type="assistant", message=dict(content=[dict(type="tool_use", id=f"tool_{number}", name="Bash")]))
    return [call, *(dict(type="user", message=dict(content=[
        dict(type="tool_result", tool_use_id=f"tool_{number}", content="", **result)])) for result in results)]


class ToolOutcomeTests(unittest.TestCase):
    # Codex shapes follow a recorded session in which its sandbox could not start.
    refused = [codex_item("command_execution", "in_progress", exit_code=None),
               codex_item("command_execution", "failed", exit_code=1),
               dict(type="item.completed", item=dict(id="item_0", type="tool_call", tool="exec")),
               codex_item("file_change", "failed", 2),
               dict(type="item.completed", item=dict(id="item_3", type="agent_message", text="Done."))]

    def test_codex(self):
        self.assertTrue(bridge.every_command_failed("codex", self.refused))
        for name, events in dict(
                nothing_attempted=self.refused[-1:], only_wrappers=self.refused[2:3],
                command_worked=[*self.refused, codex_item("command_execution", "completed", 4, exit_code=0)],
                edit_worked=[*self.refused, codex_item("file_change", "completed", 4)],
                unfinished=[*self.refused, codex_item("command_execution", "in_progress", 4, exit_code=None)],
        ).items():
            with self.subTest(name=name):
                self.assertFalse(bridge.every_command_failed("codex", events))

    def test_claude_code(self):
        failed, worked = dict(is_error=True), dict(is_error=False)
        self.assertTrue(bridge.every_command_failed("claude-code", claude_call(1, failed) + claude_call(2, failed)))
        for name, events in dict(
                nothing_attempted=[dict(type="user", message=dict(content="text"))],
                one_worked=claude_call(1, failed) + claude_call(2, worked),
                success_without_a_flag=claude_call(1, failed) + claude_call(2, {}),
                unfinished=claude_call(1, failed) + claude_call(2)).items():
            with self.subTest(name=name):
                self.assertFalse(bridge.every_command_failed("claude-code", events))


class BridgeTests(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.host = Path(temporary.name).resolve()
        script = self.host / "docker" / "docker.py"
        script.parent.mkdir()
        script.write_text(FAKE_DOCKER, encoding="utf-8")
        self.engine = script.parent
        self.plan(grades=[71, 71])
        self.docker = bridge.Docker((sys.executable, "-B", str(script)), "sha256:image", "1000:1000")
        self.root = self.host / "series"
        acceptance = self.host / "acceptance.py"
        acceptance.write_text("private suite\n")
        frozen = controller.run.verify_inventory(None)[0]
        with (patch.object(bridge, "ROOT", self.baseline.parents[2]),
              patch.object(bridge, "inventory", return_value=frozen)):
            self.row, = bridge.prepare(self.docker, self.root, acceptance, 10, {})
        self.tools = self.host / "tools"
        self.tools.mkdir()

    def plan(self, **fields):
        (self.engine / "plan.json").write_text(json.dumps(fields))

    def trial(self, script, seconds=10):
        (self.tools / "client.py").write_text(script)
        try:
            return bridge.trial(self.docker, self.root, self.row, ("python3", "/opt/client/client.py"),
                                self.tools, seconds, synthetic=True)
        finally:
            self.folder = self.root / self.run_id
            left = [path.name for path in self.engine.glob("*.json") if path.name != "plan.json"]
            self.assertEqual(left, [], "a container was not removed")

    def created(self):
        return [json.loads(line) for line in (self.engine / "created.jsonl").read_text().splitlines()]

    def test_trial_is_graded_twice_in_containers_that_alone_see_the_evaluator(self):
        result = self.trial(SUBMIT)
        self.assertEqual({key: result[key] for key in ("stop", "integrity", "built", "acceptance", "regression")},
                         dict(stop="submitted", integrity=True, built=True, acceptance=True, regression=True))
        self.assertEqual(result["workspace_sha256"], controller.seal(self.folder / "workspace"))
        self.assertEqual(controller.read(self.folder / "result.json"), result)
        self.assertEqual(calibration.validate_grades(
            self.folder, result, controller.fingerprint(self.root / "evaluator.json")), [])
        agent, *graders = [{mount["Destination"]: (mount["Source"], mount["RW"]) for mount in container["Mounts"]}
                           for container in self.created()]
        self.assertEqual(agent, {"/workspace": (str(self.folder / "workspace"), True),
                                 "/opt/probe": (str(self.folder / "public"), False),
                                 "/opt/client": (str(self.tools), False),
                                 "/state": (str(self.folder / "state"), True)})
        self.assertEqual([container["Environment"] for container in self.created()], ["CODEX_HOME=/state", None, None])
        self.assertEqual(len(graders), 2)
        for mounts in graders:
            self.assertEqual(set(mounts), {"/submission", "/opt/evaluator"})
            self.assertFalse(any(writable for _, writable in mounts.values()))
        self.assertFalse(list(self.root.glob("grading-*")))
        config = controller.read(self.root / "config.json")
        self.assertEqual(config["evaluator_sha256"], controller.fingerprint(self.root / "evaluator.json"))

    def test_unexpected_profile_stops_the_trial_before_the_client(self):
        for host in (dict(NetworkMode="bridge"), dict(Privileged=True), dict(PidsLimit=0)):
            with self.subTest(host=host), self.assertRaises(SystemExit):
                self.plan(grades=[], host=host)
                self.trial(SUBMIT)
            self.assertFalse((self.folder / "events.jsonl").exists())
            controller.run.shutil.rmtree(self.folder)

    def test_client_mount_and_command_are_checked(self):
        verify = self.docker.verify
        for change in (dict(client=("python3", "other.py")), dict(tools=self.host), dict(trial=self.host)):
            def changed(identifier, trial, client, tools):
                return verify(identifier, *(dict(trial=trial, client=client, tools=tools) | change).values())
            with (self.subTest(change=change), patch.object(bridge.Docker, "verify", side_effect=changed),
                  self.assertRaisesRegex(ValueError, "unexpected client")):
                self.trial(SUBMIT)
            controller.run.shutil.rmtree(self.folder)

    def test_deadline_kills_the_container_and_grades_what_is_left(self):
        self.plan(grades=[64, 64])
        result = self.trial("import time\nopen('Extra.cs', 'w').write('partial')\ntime.sleep(60)", 3)
        self.assertEqual((result["stop"], result["built"], result["acceptance"]), ("timeout", False, None))
        self.assertEqual(controller.read(self.folder / "container.json")["state"]["ExitCode"], 137)

    def test_client_failure_is_kept_as_an_observation(self):
        self.assertEqual(self.trial("raise SystemExit(3)")["stop"], "agent_error")

    def test_infrastructure_failures_are_not_agent_errors(self):
        self.plan(grades=[], cannot_start=True)
        with self.assertRaisesRegex(RuntimeError, "did not run"):
            self.trial(SUBMIT)
        self.assertFalse((self.folder / "timing.json").exists())
        controller.run.shutil.rmtree(self.folder)
        self.plan(grades=[], reported=1)
        with self.assertRaisesRegex(RuntimeError, "transport reported 1"):
            self.trial(SUBMIT)
        self.assertFalse((self.folder / "result.json").exists())

    def session(self, *events, before=""):
        """Script a client that prints Codex events and exits with zero."""
        end = dict(type="turn.completed", usage=dict(input_tokens=9, output_tokens=1, cached_input_tokens=0))
        return f"{before}\nfor line in {[json.dumps(event) for event in (*events, end)]!r}:\n    print(line)"

    def test_client_that_could_not_run_anything_is_an_infrastructure_failure(self):
        with self.assertRaisesRegex(bridge.InfrastructureFailure, "every tool command failed"):
            self.trial(self.session(*ToolOutcomeTests.refused))
        verdict = controller.read(self.folder / "infrastructure.json")
        self.assertEqual((verdict["run_id"], verdict["events_sha256"]),
                         (self.run_id, controller.fingerprint(self.folder / "events.jsonl")))
        self.assertFalse((self.folder / "result.json").exists())
        self.assertEqual(len(self.created()), 1, "an infrastructure failure was graded")

    def test_changed_prompt_is_not_blamed_on_the_agent(self):
        with self.assertRaisesRegex(ValueError, "staged prompt changed"):
            self.trial(self.session(*ToolOutcomeTests.refused, before="open('../prompt.txt', 'a').write('changed')"))
        self.assertFalse((self.folder / "result.json").exists())

    def test_agent_that_gives_up_is_still_graded(self):
        build = codex_item("command_execution", "failed", 4, exit_code=1)
        for name, script in dict(
                changed_workspace=self.session(build, before="open('Program.cs', 'a').write('broken')"),
                added_file=self.session(build, before="open('New.cs', 'w').write('broken')"),
                reverted_edit=self.session(codex_item("file_change", "completed"), build),
                no_attempt=self.session()).items():
            with self.subTest(name=name):
                self.plan(grades=[64, 64])
                self.assertEqual(self.trial(script)["built"], False)
                self.assertFalse((self.folder / "infrastructure.json").exists())
                controller.run.shutil.rmtree(self.folder)

    def test_failed_or_late_client_keeps_its_own_outcome(self):
        self.plan(grades=[64] * 4)
        script = self.session(*ToolOutcomeTests.refused)
        self.assertEqual(self.trial(script + "\nraise SystemExit(3)")["stop"], "agent_error")
        controller.run.shutil.rmtree(self.folder)
        self.assertEqual(self.trial(script + "\nimport sys, time\nsys.stdout.flush()\ntime.sleep(60)", 3)["stop"], "timeout")

    def test_changed_evaluator_gives_no_grade(self):
        (self.root / "evaluator/benchmark/grader.py").write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "evaluator changed"):
            self.trial(SUBMIT)
        self.assertFalse((self.folder / "result.json").exists())

    def test_grader_that_dies_gives_no_grade(self):
        for status in (0, 1, 137):
            self.plan(grades=[status])
            with self.subTest(status=status), self.assertRaisesRegex(RuntimeError, f"status {status}"):
                self.trial(SUBMIT)
            self.assertFalse((self.folder / "result.json").exists())
            controller.run.shutil.rmtree(self.folder)

    def test_disagreeing_grades_reach_calibration(self):
        self.plan(grades=[71, 69])
        result = self.trial(SUBMIT)
        self.assertIn("grade 2 decision mismatch", calibration.validate_grades(
            self.folder, result, controller.fingerprint(self.root / "evaluator.json")))

    def test_mount_sources_cannot_add_options(self):
        with (self.assertRaisesRegex(ValueError, "unsupported character"),
              self.docker.container([(Path("a,readonly=false"), "/submission", False)], ())):
            pass


class SyntheticClientTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name).resolve()

    def play(self, agent, mode="submit"):
        output, errors = io.StringIO(), io.StringIO()
        with (patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"prompt"))),
              redirect_stdout(output), redirect_stderr(errors)):
            status = synthetic_client.main([agent, "--mode", mode], self.workspace)
        return status, [json.loads(line) for line in output.getvalue().splitlines()], errors.getvalue()

    def test_streams_satisfy_the_usage_reader(self):
        for agent, requests in (("codex", None), ("claude-code", 2)):
            with patch.object(synthetic_client, "PROTECTED", (str(self.workspace),)):
                status, events, errors = self.play(agent, "escape")
            self.assertEqual(status, 0)
            self.assertIn(f"refused {self.workspace}", errors)
            row = normalize(agent, events)
            self.assertEqual((row["input_tokens"], row["cached_input_tokens"], row["cache_write_input_tokens"],
                              row["output_tokens"], row["model_requests"]), (7200, 3000, 3100, 100, requests))

    def test_failure_leaves_an_incomplete_stream(self):
        status, events, errors = self.play("codex", "fail")
        self.assertEqual((status, errors), (3, "synthetic failure\n"))
        with self.assertRaises(ValueError):
            normalize("codex", events)

    def test_patch_replaces_unique_text_or_writes_files(self):
        (self.workspace / "Program.cs").write_text("one two\n")
        synthetic_client.apply({"Program.cs": [["one", "1"]], "tests/test_a.py": "pass\n"}, self.workspace)
        self.assertEqual((self.workspace / "Program.cs").read_text(), "1 two\n")
        self.assertEqual((self.workspace / "tests/test_a.py").read_text(), "pass\n")
        with self.assertRaises(ValueError):
            synthetic_client.apply({"Program.cs": [["absent", "x"]]}, self.workspace)


class GraderTests(unittest.TestCase):
    def test_every_verdict_survives_the_exit_status(self):
        self.assertEqual(grader.verdict(64), dict(built=False, acceptance=None, regression=None))
        for status, acceptance, regression in ((65, False, False), (67, True, False), (69, False, True), (71, True, True)):
            self.assertEqual(grader.verdict(status), dict(built=True, acceptance=acceptance, regression=regression))
        for status in (0, 1, 2, 63, 66, 68, 70, 72, 125, 137, 255):
            self.assertIsNone(grader.verdict(status))

    def test_only_service_sources_are_graded(self):
        with tempfile.TemporaryDirectory() as temporary:
            submission, copy = Path(temporary, "submission"), Path(temporary, "copy")
            for name in ("Stockroom.csproj", "application.json", "Features/A.cs", "Directory.Build.props", "obj/x.cs",
                         "bin/Stockroom.dll", "tests/test_a.py", "tests/A.cs", "Features/Stockroom.csproj", "NuGet.config"):
                (submission / name).parent.mkdir(parents=True, exist_ok=True)
                (submission / name).write_text(name)
            grader.project(submission, copy)
            self.assertEqual({path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()},
                             {"Stockroom.csproj", "application.json", "Features/A.cs"})

    def test_failed_build_skips_the_suites(self):
        with tempfile.TemporaryDirectory() as temporary:
            for outcomes, status in (([False], 64), ([True, True, False], 69), ([True, False, True], 67)):
                with patch.object(grader, "succeeds", side_effect=outcomes) as calls:
                    self.assertEqual(grader.grade(Path(temporary), "CAL"), status)
                    self.assertEqual(calls.call_count, len(outcomes))


if __name__ == "__main__":
    unittest.main()
