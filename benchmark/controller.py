"""Connect a prepared workspace to a trusted, isolated foreground transport."""

import json
import stat
import re
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Callable

from benchmark import changes, run, session
from benchmark.manifest import digest
from benchmark.score import check_limits


@dataclass(frozen=True)
class Transport:
    argv: tuple[str, ...]
    cancel: Callable[[], None]


def record(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, sort_keys=True, allow_nan=False)
        out.write("\n")


def read(path):
    run.checked_file(path)
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=run.unique_fields)


def fingerprint(path):
    run.checked_file(path)
    checksum = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def inputs(manifest, folder):
    metadata = changes.verified_metadata(manifest, folder)
    trial = metadata["trial"]
    prompt = folder / metadata["prompt"]
    run.checked_file(prompt)
    data = prompt.read_bytes()
    if digest(data) != trial["prompt_sha256"]:
        raise ValueError("staged prompt changed")
    probe = folder / metadata["public_probe"]
    if (fingerprint(probe) != metadata["public_probe_sha256"]
            or list(probe.parent.iterdir()) != [probe]):
        raise ValueError("staged public probe changed")
    return metadata, data


def pristine(metadata, workspace):
    if (set(changes.workspace_sources(workspace)) != set(metadata["sources"])
            or any(fingerprint(workspace / path) != checksum
                   for path, checksum in metadata["sources"].items())):
        raise ValueError("workspace already changed")
    if any((workspace / name).exists() for name in changes.BUILD_DIRECTORIES):
        raise ValueError("dirty build directory")


def seal(workspace):
    """Hash regular files in a quiescent workspace, including non-project edits."""
    run.checked_ancestors(workspace)
    if not stat.S_ISDIR(run.checked_stat(workspace).st_mode):
        raise ValueError("invalid workspace root")
    pending = [workspace]
    rows = []
    while pending:
        for path in pending.pop().iterdir():
            info = run.checked_stat(path)
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink <= 1:
                rows.append([path.relative_to(workspace).as_posix(), fingerprint(path)])
            else:
                raise ValueError("unsealable workspace entry")
    return digest(json.dumps(sorted(rows), separators=(",", ":")).encode())


def dispatch(manifest: Path, folder: Path, seconds, provision, *, synthetic, config_sha256):
    """Provision outside the clock. The context must stop all workers on exit."""
    check_limits(seconds, None)
    if type(synthetic) is not bool or not re.fullmatch("[0-9a-f]{64}", config_sha256):
        raise ValueError("supply mode and a frozen configuration digest")
    folder = folder.absolute()
    metadata, prompt = inputs(manifest, folder)
    workspace = folder / "workspace"
    probe = folder / "public"
    trial = metadata["trial"]
    pristine(metadata, workspace)
    attempt = {"schema": 1, "synthetic": synthetic, "run_id": trial["run_id"],
               "seconds": seconds, "manifest_sha256": metadata["manifest_sha256"],
               "config_sha256": config_sha256}
    # Exclusive creation reserves the run even if a transport crashes on startup.
    record(folder / "attempt.json", attempt)
    with provision(trial["agent"], workspace, probe) as transport:
        if not isinstance(transport, Transport) or not callable(transport.cancel):
            raise ValueError("expected trusted transport with cancellation")
        if inputs(manifest, folder) != (metadata, prompt):
            raise ValueError("inputs changed during provisioning")
        pristine(metadata, workspace)
        timing = session.capture(transport.argv, prompt, folder, seconds, cancel=transport.cancel)
    seal_error = None
    try:
        submitted = seal(workspace)
    except (OSError, ValueError) as error:
        # Keep the attempt. Unsafe workspaces cannot be passed to a grader.
        submitted = None
        seal_error = type(error).__name__
    receipt = {**asdict(timing), "seal_error": seal_error, "workspace_sha256": submitted, "events_sha256": fingerprint(folder / "events.jsonl"),
               "attempt_sha256": fingerprint(folder / "attempt.json")}
    record(folder / "timing.json", receipt)
    return timing


def verify_capture(folder, trial, manifest_hash, seconds, result):
    attempt, timing = read(folder / "attempt.json"), read(folder / "timing.json")
    start, end = timing["started_ns"], timing["stopped_ns"]
    if (type(start) is not int or type(end) is not int or end < start
            or (end - start) / 1e9 != timing["wall_s"]):
        raise ValueError("invalid monotonic capture interval")
    rc = timing["returncode"]
    status = timing["stop"]
    if (status not in ("submitted", "timeout", "agent_error")
            or (rc is not None and type(rc) is not int)
            or (status == "submitted" and rc != 0)
            or (status == "agent_error" and rc in (0, None))
            or (status != "timeout" and timing["wall_s"] > seconds)
            or (status == "timeout" and timing["wall_s"] < seconds)):
        raise ValueError("inconsistent transport exit")
    check_limits(attempt["seconds"], None)
    if (type(attempt.get("schema")) is not int or attempt.get("schema") != 1 or type(attempt.get("synthetic")) is not bool
            or not re.fullmatch("[0-9a-f]{64}", attempt["config_sha256"])
            or attempt["run_id"] != trial["run_id"] or attempt["seconds"] != seconds
            or attempt["manifest_sha256"] != manifest_hash
            or timing["attempt_sha256"] != fingerprint(folder / "attempt.json")
            or timing["events_sha256"] != fingerprint(folder / "events.jsonl")
            or timing["wall_s"] != result["wall_s"] or timing["stop"] != result["stop"]):
        raise ValueError("captured session and evaluation disagree")
    submitted = timing["workspace_sha256"]
    if submitted is None:
        if result["integrity"] is not False:
            raise ValueError("unsealable workspace must fail integrity")
    elif submitted != seal(folder / "workspace"):
        raise ValueError("workspace changed after capture")
    if result.pop("workspace_sha256") != submitted:
        raise ValueError("grade must identify the sealed workspace")
    return attempt["synthetic"], attempt["config_sha256"]
