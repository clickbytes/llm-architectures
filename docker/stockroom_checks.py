"""Run the public probe and the workspace tests against one published service."""

import argparse
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path


STARTUP_SECONDS = 30
LIMIT_SECONDS = 60


def concise(log):
    """Drop routine framework entries, about eight lines per request. Keep warnings, errors and other output."""
    kept = []
    routine = False
    for line in log.splitlines():
        routine = line.startswith("info: Microsoft.") or (routine and line.startswith("      "))
        if not routine:
            kept.append(line)
    return "\n".join(kept).strip()


def start(command, output, **options):
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                            start_new_session=True, **options)


def stop(process):
    """Kill the whole process group, including any service that a test left running."""
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        process.kill()
    process.wait()


def contents(output):
    output.seek(0)
    return output.read().decode(errors="replace")


def run(command, **options):
    """Return the exit status, or None at the time limit, with the combined output."""
    with tempfile.TemporaryFile() as output:
        process = start(command, output, **options)
        try:
            status = process.wait(LIMIT_SECONDS)
        except subprocess.TimeoutExpired:
            status = None
        finally:
            stop(process)
        return status, contents(output)


def failure(status):
    return f"no result within {LIMIT_SECONDS} seconds" if status is None else f"exit status {status}"


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def answers(port):
    connection = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", "/stock/A12")
        connection.getresponse().read()
        return True
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


@contextmanager
def running(service, directory, log):
    """Serve from an empty directory. Any HTTP answer means ready, so tests can report wrong ones."""
    port = free_port()
    process = start([*service, f"--urls=http://127.0.0.1:{port}"], log, cwd=directory)
    try:
        deadline = time.monotonic() + STARTUP_SECONDS
        while not answers(port):
            if process.poll() is not None:
                raise RuntimeError(f"service exited with status {process.returncode} during startup")
            if time.monotonic() >= deadline:
                raise RuntimeError(f"service gave no answer within {STARTUP_SECONDS} seconds")
            time.sleep(.1)
        yield process, f"http://127.0.0.1:{port}"
    finally:
        stop(process)


def undiscovered(tests):
    """Name files that look like tests but that unittest discovery skips without a message."""
    for path in sorted(tests.rglob("*.py")):
        relative = path.relative_to(tests)
        looks_like_test = re.search(r"^test|[-_]tests?\.py$", path.name)
        packages = [tests / parent for parent in relative.parents[:-1]]
        if looks_like_test and not (
            path.name.startswith("test") and path.stem.isidentifier()
            and all((package / "__init__.py").is_file() for package in packages)
        ):
            yield f"tests/{relative.as_posix()}"


def probe(script, app):
    status, output = run([sys.executable, str(script), "--port", str(free_port()), "--app", str(app)])
    if status == 0:
        return True, "Public probe: passed"
    return False, f"Public probe: FAILED, {failure(status)}\n{concise(output)}"


def workspace_tests(workspace, service):
    """Run tests/test*.py with one fresh service shared by all of them."""
    tests = workspace / "tests"
    if not any(tests.rglob("*.py")):
        return True, "Workspace tests: none under tests/"
    skipped = list(undiscovered(tests))
    if skipped:
        return False, (f"Workspace tests: FAILED, unittest would skip {', '.join(skipped)}. "
                       "Name files test*.py and add __init__.py to subdirectories.")
    # Files of a tests package import as tests.name, loose files as name.
    top = workspace if (tests / "__init__.py").is_file() else tests
    with tempfile.TemporaryDirectory(prefix="stockroom-") as scratch, tempfile.TemporaryFile() as log:
        data = Path(scratch, "service")
        directory = Path(scratch, "tests")
        data.mkdir()
        directory.mkdir()
        try:
            with running(service, data, log) as (process, url):
                environment = os.environ | {
                    "STOCKROOM_URL": url, "STOCKROOM_APP": service[-1],
                    "PYTHONPATH": os.pathsep.join(map(str, (workspace, tests))),
                    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
                status, output = run([sys.executable, "-m", "unittest", "discover", "-v",
                                      "-s", str(tests), "-t", str(top)], cwd=directory, env=environment)
                exited = process.poll()
        except RuntimeError as error:
            return False, f"Workspace tests: FAILED, {error}\n{concise(contents(log))}"
        summary = re.findall(r"^Ran (\d+) tests? in .*\s+(\S.*)", output, re.M)
        ran, verdict = summary[-1] if summary else ("0", "")
        if status == 0 and ran != "0" and exited is None:
            return True, f"Workspace tests: {ran} run, {verdict.strip()}"
        # An empty run exits with zero before Python 3.12.
        reason = (f"the shared service exited with status {exited}" if exited is not None
                  else "no unittest tests ran" if status is not None and summary and ran == "0"
                  else failure(status))
        return False, (f"Workspace tests: FAILED, {reason}\n{concise(output)}\n"
                       f"--- shared service output ---\n{concise(contents(log)) or 'no warnings or errors'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--app", type=Path, required=True, help="published Stockroom.dll")
    parser.add_argument("--service", required=True, help="executable that serves from the current directory")
    args = parser.parse_args()
    # Raise SystemExit so that a client's time limit still stops both services.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    probed, report = probe(args.probe, args.app)
    print(report, flush=True)
    tested, report = workspace_tests(args.workspace, [args.service])
    print(report, flush=True)
    return 0 if probed and tested else 1


if __name__ == "__main__":
    sys.exit(main())
