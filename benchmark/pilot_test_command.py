"""The `stockroom-test` command of the size comparison on Windows. It prints what docker/stockroom-test prints."""

import functools
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import stockroom_checks

# A process that still holds a file must not turn a passed check into a failure on Windows.
tempfile.TemporaryDirectory = functools.partial(tempfile.TemporaryDirectory, ignore_cleanup_errors=True)
# One start of a large service takes about seven seconds, so a minute would fail tests at that size only.
stockroom_checks.LIMIT_SECONDS = 300
stockroom_checks.STARTUP_SECONDS = 90


def main():
    workspace = Path(os.environ["STOCKROOM_WORKSPACE"])
    with tempfile.TemporaryDirectory(prefix="stockroom.") as scratch:
        out = Path(scratch)
        done = subprocess.run(["dotnet", "publish", str(workspace / "Stockroom.csproj"), "-c", "Release", "-m:4", "-nr:false",
                               "--artifacts-path", str(out / "artifacts"), "-o", str(out / "app"),
                               f"-p:RestoreSources={os.environ['STOCKROOM_FEED']}", "-p:NuGetAudit=false",
                               "-p:UseSharedCompilation=false", "-p:RunAnalyzers=false"],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            print(done.stdout + done.stderr)
            print("Build: FAILED")
            return 1
        app = out / "app"
        probed, report = stockroom_checks.probe(Path(__file__).with_name("baseline.py"), app / "Stockroom.dll")
        print(report, flush=True)
        tested, report = stockroom_checks.workspace_tests(workspace, [str(app / "Stockroom.exe")])
        print(report, flush=True)
        return 0 if probed and tested else 1


if __name__ == "__main__":
    sys.exit(main())
