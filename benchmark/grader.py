"""Grade one submission inside a fresh container. The exit status carries the verdict and the output is the log.

A submission runs as the same user as this script. It could write to the log, so the log decides nothing.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


VERDICT = 64
BUILT, ACCEPTED, REGRESSION_FREE = 1, 2, 4
TOOLS = Path(__file__).resolve().parent


def verdict(status):
    """Decode an exit status into the three decisions, or None if the grader did not finish."""
    bits = status - VERDICT
    if bits == 0:
        return dict(built=False, acceptance=None, regression=None)
    if bits & BUILT and 0 < bits < 8:
        return dict(built=True, acceptance=bool(bits & ACCEPTED), regression=bool(bits & REGRESSION_FREE))
    return None


def project(submission, destination):
    """Copy only what the service is built from. Skip generated files, tests and extra build inputs."""
    for path in submission.rglob("*"):
        relative = path.relative_to(submission)
        if (path.is_file() and relative.parts[0] not in ("bin", "obj", "tests")
                and (path.suffix == ".cs" or relative.as_posix() in ("Stockroom.csproj", "application.json"))):
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


def succeeds(name, *command):
    print(f"== {name}", flush=True)
    status = subprocess.run(command, stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, cwd=TOOLS.parent).returncode
    print(f"== {name}: exit status {status}", flush=True)
    return status == 0


def grade(submission, task):
    with tempfile.TemporaryDirectory(prefix="grade-") as directory:
        scratch = Path(directory)
        project(submission, scratch / "source")
        (scratch / "feed").mkdir()
        if not succeeds("build", "dotnet", "publish", str(scratch / "source" / "Stockroom.csproj"), "-c", "Release",
                        "--artifacts-path", str(scratch / "artifacts"), "-o", str(scratch / "app"),
                        f"-p:RestoreSources={scratch / 'feed'}", "-p:NuGetAudit=false",
                        "-p:UseSharedCompilation=false"):
            return VERDICT
        app = str(scratch / "app" / "Stockroom.dll")
        status = VERDICT + BUILT
        if succeeds("regression", sys.executable, "-B", str(TOOLS / "baseline.py"), "--port", "5094", "--app", app):
            status += REGRESSION_FREE
        if succeeds("acceptance", sys.executable, "-B", "-m", "benchmark.private.acceptance", task,
                    "--port", "5095", "--app", app):
            status += ACCEPTED
        return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task")
    parser.add_argument("--submission", type=Path, default=Path("/submission"))
    args = parser.parse_args()
    sys.exit(grade(args.submission, args.task))
