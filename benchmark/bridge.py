"""Run synthetic calibration trials on a Linux Docker host, from staging to graded evidence. Calls no model."""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from benchmark import calibration, controller, grader, isolation, run
from benchmark.manifest import ROOT, inventory
from benchmark.plan import AGENTS


HERE = Path(__file__).resolve().parent
CLIENT = "/opt/client"
EVALUATOR = "/opt/evaluator"
# Each client keeps its settings and session files here. They outlive the container, because only the
# session file of Codex counts its requests. The agent can change them, so they are not independent evidence.
STATE = "/state"
HOMES = {"codex": "CODEX_HOME", "claude-code": "CLAUDE_CONFIG_DIR"}
GRADING_SECONDS = 900
# The limits of docker/compose.yaml. benchmark.isolation checks the container that Docker made of them.
PROFILE = ("--pull", "never", "--network", "none", "--ipc", "private", "--read-only",
           "--tmpfs", "/tmp:exec,size=1536m,mode=1777", "--cpus", "2", "--memory", "4g", "--pids-limit", "256",
           "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--log-driver", "none")


class InfrastructureFailure(RuntimeError):
    """The client could not work. The session says nothing about the agent."""


def every_command_failed(agent, events):
    """True if tool commands or edits were attempted and each one is known to have failed."""
    outcomes = {}
    for event in events:
        if agent == "codex":
            item = event.get("item") or {}
            # Messages and tool_call wrappers state no status.
            if "status" in item:
                outcomes[item["id"]] = None if event["type"] != "item.completed" else (
                    item["status"] == "completed" and item.get("exit_code") in (None, 0))
        elif event["type"] in ("assistant", "user"):
            content = event["message"]["content"]
            for block in content if isinstance(content, list) else ():
                if block.get("type") == "tool_use":
                    outcomes.setdefault(block["id"], None)
                elif block.get("type") == "tool_result":
                    outcomes[block["tool_use_id"]] = not block.get("is_error", False)
    return bool(outcomes) and all(outcome is False for outcome in outcomes.values())


def require_working_client(manifest, folder, agent):
    """Refuse a submission from a client that ran no command and left the staged sources as they were."""
    metadata, _ = controller.inputs(manifest, folder)
    try:
        controller.pristine(metadata, folder / "workspace")
    except ValueError:
        return
    with (folder / "events.jsonl").open(encoding="utf-8") as stream:
        if not every_command_failed(agent, (json.loads(line) for line in stream if line.strip())):
            return
    reason = "every tool command failed and the workspace is unchanged"
    controller.record(folder / "infrastructure.json", {
        "run_id": folder.name, "reason": reason, "events_sha256": controller.fingerprint(folder / "events.jsonl")})
    raise InfrastructureFailure(f"{folder.name}: {reason}")


@dataclass(frozen=True)
class Docker:
    command: tuple[str, ...]
    image: str
    user: str

    @classmethod
    def local(cls, image):
        command = (shutil.which("docker") or "docker",)
        identifier = subprocess.run([*command, "image", "inspect", image, "--format", "{{.Id}}"],
                                    stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
        return cls(command, identifier, f"{os.getuid()}:{os.getgid()}")

    def call(self, *args, check=True):
        return subprocess.run([*self.command, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=60, check=check).stdout.strip()

    def inspect(self, identifier):
        container, = json.loads(self.call("inspect", "--type", "container", identifier))
        return container

    @contextmanager
    def container(self, binds, command, environment=()):
        """Create a stopped container and remove it, with everything still running in it, on exit."""
        mounts = []
        for source, target, writable in binds:
            if any(mark in str(source) for mark in ',"\n'):
                raise ValueError(f"unsupported character in mount source: {source}")
            mounts += ["--mount", f"type=bind,source={source},target={target}" + ("" if writable else ",readonly")]
        identifier = self.call("create", "--interactive", "--name", f"bridge-{secrets.token_hex(6)}",
                               "--user", self.user, *PROFILE, *mounts,
                               *(part for setting in environment for part in ("--env", setting)), self.image, *command)
        try:
            yield identifier
        finally:
            self.call("rm", "--force", "--volumes", identifier)

    def stop(self, identifier):
        """Kill every process and wait, so that nothing can write to the workspace afterwards."""
        self.call("kill", identifier, check=False)
        self.call("wait", identifier)

    def finished(self, identifier):
        state = self.inspect(identifier)["State"]
        if state["Status"] != "exited" or state["Error"]:
            raise InfrastructureFailure(f"container did not run to its end: {state['Status']} {state['Error']}")
        return state

    def verify(self, identifier, trial, client, tools):
        """Check the client command and its two mounts here and everything else with the shared profile check."""
        container = self.inspect(identifier)
        extra = [mount for mount in container["Mounts"] if mount["Destination"] in (CLIENT, STATE)]
        if (container["Config"]["Cmd"] != list(client)
                or sorted((mount["Destination"], mount["Type"], mount["Source"], mount["RW"]) for mount in extra)
                != [(CLIENT, "bind", str(tools), False), (STATE, "bind", str(trial / "state"), True)]):
            raise ValueError("unexpected client command or mount")
        isolation.verify(container | {
            "Config": container["Config"] | {"Cmd": ["stockroom-test"]},
            "Mounts": [mount for mount in container["Mounts"] if mount not in extra]}, trial, self.image, self.user)
        return container

    def provision(self, client, tools):
        """Return the context manager factory that controller.dispatch expects."""
        @contextmanager
        def agent(name, workspace, probe):
            trial = workspace.parent
            isolation.check_staging(trial)
            (trial / "state").mkdir()
            binds = ((workspace, "/workspace", True), (probe, "/opt/probe", False), (tools, CLIENT, False),
                     (trial / "state", STATE, True))
            with self.container(binds, client, [f"{HOMES[name]}={STATE}"]) as identifier:
                created = self.verify(identifier, trial, client, tools)
                # The client is the first process of the container. Its exit ends all others.
                yield controller.Transport((*self.command, "start", "--attach", "--interactive", identifier),
                                           lambda: self.stop(identifier))
                controller.record(trial / "container.json", {"created": created, "state": self.finished(identifier)})
        return agent

    def grade(self, submission, evaluator, task, log):
        """Return the job and its decisions. Only the exit status decides, because a submission can write to the log."""
        binds = ((submission, "/submission", False), (evaluator, EVALUATOR, False))
        command = ("python3", "-B", f"{EVALUATOR}/benchmark/grader.py", task)
        with self.container(binds, command) as identifier:
            with log.open("xb") as output:
                subprocess.run([*self.command, "start", "--attach", identifier], stdin=subprocess.DEVNULL,
                               stdout=output, stderr=subprocess.STDOUT, timeout=GRADING_SECONDS)
            status = self.finished(identifier)["ExitCode"]
        decisions = grader.verdict(status)
        if decisions is None:
            raise InfrastructureFailure(f"grader ended with status {status}, see {log}")
        return identifier, decisions


def prepare(docker, root, acceptance, seconds, clients):
    """Freeze the inventory, evaluator and configuration of a new series."""
    root.mkdir()
    frozen = inventory(42, True)
    (root / "manifest.json").write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
    suites = root / "evaluator" / "benchmark"
    (suites / "private").mkdir(parents=True)
    probe = run.verified_file(ROOT / "benchmark/baseline.py", frozen["public_probe"], "public probe")
    files = {"baseline.py": probe, "grader.py": (HERE / "grader.py").read_bytes(),
             "private/acceptance.py": acceptance.read_bytes()}
    for name, data in files.items():
        (suites / name).write_bytes(data)
    controller.record(root / "evaluator.json", {"schema": 1, "image": docker.image, "files": {
        name: controller.fingerprint(suites / name) for name in files}})
    controller.record(root / "config.json", {
        "schema": 1, "evaluator_sha256": controller.fingerprint(root / "evaluator.json"), "image": docker.image,
        "profile": PROFILE, "user": docker.user, "seconds": seconds, "clients": clients})
    return frozen["trials"]


def trial(docker, root, row, client, tools, seconds, *, synthetic):
    """Stage, run and grade one trial of a prepared series."""
    manifest, folder = root / "manifest.json", root / row["run_id"]
    run.prepare(manifest, destination=folder, run_id=row["run_id"])
    timing = controller.dispatch(manifest, folder, seconds, docker.provision(client, tools), synthetic=synthetic,
                                 config_sha256=controller.fingerprint(root / "config.json"))
    ended = controller.read(folder / "container.json")["state"]["ExitCode"]
    if timing.stop != "timeout" and timing.returncode != ended:
        raise InfrastructureFailure(f"transport reported {timing.returncode} but the client ended with {ended}")
    if timing.stop == "submitted":
        require_working_client(manifest, folder, row["agent"])
    submitted = controller.read(folder / "timing.json")["workspace_sha256"]
    result = dict(run_id=row["run_id"], stop=timing.stop, wall_s=timing.wall_s, cost_usd=None,
                  workspace_sha256=submitted, integrity=submitted is not None,
                  built=None, acceptance=None, regression=None)
    if submitted is not None:
        suites = root / "evaluator" / "benchmark"
        if any(controller.fingerprint(suites / name) != checksum
               for name, checksum in controller.read(root / "evaluator.json")["files"].items()):
            raise RuntimeError("evaluator changed after the series was prepared")
        with tempfile.TemporaryDirectory(prefix="grading-", dir=root) as scratch:
            snapshot = Path(scratch, "submission")
            shutil.copytree(folder / "workspace", snapshot)
            for number in (1, 2):
                log = folder / f"grade-{number}.log"
                job, decisions = docker.grade(snapshot, root / "evaluator", row["task"], log)
                if controller.seal(snapshot) != submitted:
                    raise RuntimeError("snapshot differs from the submission")
                if number == 1:
                    result.update(decisions)
                controller.record(folder / f"grade-{number}.json", {
                    "job_id": job, "log_sha256": controller.fingerprint(log),
                    "evaluator_sha256": controller.fingerprint(root / "evaluator.json"),
                    **{key: result[key] for key in ("run_id", "workspace_sha256", "integrity")}, **decisions})
    controller.record(folder / "result.json", result)
    return result


def synthetic_tools(root, row, patch):
    """Stage the synthetic client and its patch in a directory of their own, outside the workspace."""
    tools = root / "clients" / row["run_id"]
    tools.mkdir(parents=True)
    shutil.copyfile(HERE / "synthetic_client.py", tools / "synthetic_client.py")
    controller.record(tools / "patch.json", patch)
    return tools


def synthetic_client(agent, *options):
    return ("python3", "-B", f"{CLIENT}/synthetic_client.py", agent, *options)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series", type=Path, help="new directory outside the checkout")
    parser.add_argument("--image", required=True)
    parser.add_argument("--acceptance", type=Path, required=True, help="private acceptance suite")
    parser.add_argument("--patches", type=Path, required=True, help="directory with one DESIGN.json per design")
    parser.add_argument("--seconds", type=float, default=300)
    args = parser.parse_args(argv)
    root = run.checked_destination(args.series.absolute())
    docker = Docker.local(args.image)
    clients = {agent: synthetic_client(agent) for agent in AGENTS}
    for row in prepare(docker, root, args.acceptance, args.seconds, clients):
        patch = json.loads((args.patches / f"{row['design']}.json").read_text(encoding="utf-8"))
        result = trial(docker, root, row, clients[row["agent"]], synthetic_tools(root, row, patch), args.seconds,
                       synthetic=True)
        print(row["run_id"], *(f"{key}={result[key]}" for key in ("stop", "built", "acceptance", "regression")),
              f"wall_s={result['wall_s']:.1f}", flush=True)
    assessment = calibration.assess(root, args.seconds)
    print(json.dumps(assessment, indent=2))
    return 1 if assessment["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
