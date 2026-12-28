"""Inspect a created Linux workspace before allowing a trusted baseline smoke test."""

import json
import os
import sys
from pathlib import Path


def check_staging(trial):
    workspace = trial / "workspace"
    probe = trial / "public"
    if any(not path.is_dir() or path.is_symlink() for path in (workspace, probe)):
        raise SystemExit("Expected ordinary staged mount directories")
    metadata = json.loads((trial / "trial.json").read_text(encoding="utf-8"))
    entries = tuple(workspace.rglob("*"))
    if (any(path.is_symlink() for path in entries)
            or {path.relative_to(workspace).as_posix() for path in entries if path.is_file()}
            != set(metadata["sources"])):
        raise SystemExit("Unexpected contents in the staged workspace")
    if {path.name for path in probe.iterdir()} != {"baseline.py"}:
        raise SystemExit("Unexpected contents in the public probe directory")
    public_probe = probe / "baseline.py"
    if not public_probe.is_file() or public_probe.is_symlink():
        raise SystemExit("Expected a regular public probe file")


def verify(container, trial, image, expected_user):
    workspace = trial / "workspace"
    probe = trial / "public"
    host = container["HostConfig"]
    if (container["Image"] != image
            or expected_user.split(":")[0] == "0" or container["Config"]["User"] != expected_user
            or container["State"]["Status"] != "created"
            or container["Config"].get("Entrypoint")
            or container["Config"]["Cmd"] != ["stockroom-test"]):
        raise SystemExit("Unexpected image, user, command or container state")
    if (host["NetworkMode"] != "none" or host.get("PortBindings")
            or host.get("PidMode") or host["IpcMode"] != "private"
            or host["Privileged"] or not host["ReadonlyRootfs"]):
        raise SystemExit("Expected an offline container with private namespaces and a read-only root")

    expected = {
        "/workspace": (str(workspace), True),
        "/opt/probe": (str(probe), False),
    }
    for mount in container["Mounts"]:
        if mount["Type"] == "tmpfs" and mount["Destination"] == "/tmp":
            continue
        actual = (mount["Source"], mount["RW"])
        if mount["Type"] != "bind" or expected.pop(mount["Destination"], None) != actual:
            raise SystemExit("Unexpected runtime mount")
    if expected or set(host["Tmpfs"] or {}) != {"/tmp"}:
        raise SystemExit("Expected two staged binds and disposable /tmp")

    if (host.get("NanoCpus") != 2_000_000_000 or host.get("Memory") != 4 * 1024**3
            or host.get("PidsLimit") != 256):
        raise SystemExit("Expected 2 CPUs, 4 GiB of RAM and 256 processes")
    if (host.get("CapAdd") or set(host.get("CapDrop") or []) != {"ALL"}
            or not {"no-new-privileges", "no-new-privileges:true"}.intersection(host.get("SecurityOpt") or [])):
        raise SystemExit("Expected all capabilities dropped and no new privileges")


if __name__ == "__main__":
    trial = Path(os.environ["TRIAL_DIR"]).resolve(strict=True)
    check_staging(trial)
    container, = json.load(sys.stdin)
    verify(container, trial, os.environ["STOCKROOM_IMAGE"], f"{os.geteuid()}:{os.getegid()}")
