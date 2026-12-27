"""Run the checks of .github/workflows on this computer, each job in a clean clone of one commit.

    python -B -m benchmark.local_ci --work DIR                         # every job this computer can run
    python -B -m benchmark.local_ci --work DIR --only checks docs
    python -B -m benchmark.local_ci --work DIR --report ci.json

DIR lies outside the checkout, on a drive that keeps exact file times (not exFAT). A job stops at its first failed step.
The exit code is 0 only if every job passed. Jobs whose program is missing are reported as skipped, which is no pass.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = ("layered", "vertical-slice", "modular-monolith", "moduleapps", "reflective")
WINDOWS = os.name == "nt"


def git(*words, folder=ROOT):
    return subprocess.run(["git", "-c", f"safe.directory={ROOT.as_posix()}", *words], cwd=folder, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


def interpreters():
    """Every Python on this computer from 3.10 on, one per minor version, the running one included."""
    found = {f"{sys.version_info[0]}.{sys.version_info[1]}": sys.executable}
    names = [f"3.{minor}" for minor in range(10, 20)]
    for name in names:
        command = ["py", f"-V:{name}"] if WINDOWS else [f"python{name}"]
        extra = [["py", f"-V:Astral/CPython{name}"]] if WINDOWS else []
        for words in [command, *extra]:
            if not shutil.which(words[0]):
                continue
            asked = subprocess.run([*words, "-c", "import sys; print(sys.executable)"], capture_output=True, text=True)
            if asked.returncode == 0 and name not in found:
                found[name] = asked.stdout.strip()
    return found


def jobs(python, feed):
    """Job name to its steps. A step is a list of words. {clone} and {work} are the folders of the job, {port} is its own."""
    for version, program in sorted(python.items(), key=lambda item: int(item[0].split(".")[1])):
        yield f"checks {version}", [[program, "build.py", "--check"], [program, "build.py", "--test"],
                                    [program, "-m", "unittest", "discover", "-s", "benchmark"]]
    if shutil.which("pandoc"):
        yield "docs", [[sys.executable, "research.py", "export", "all"], [sys.executable, "research.py", "publish", "--dry-run"],
                       [sys.executable, "research.py", "publish", "--verify"], [sys.executable, "tools/check_publication.py"]]
    else:
        yield "docs", "pandoc is missing"
    for design in DESIGNS:
        if not shutil.which("dotnet"):
            yield f"service {design}", "dotnet is missing"
        elif design == "moduleapps" and not feed:
            yield f"service {design}", "no --feed with the ModuleApps packages"
        else:
            yield f"service {design}", [
                ["dotnet", "publish", f"implementations/dotnet/{design}/Stockroom.csproj", "-c", "Release", "-nr:false",
                 "--artifacts-path", "{work}/artifacts", "-o", "{work}/app", *([f"-p:RestoreAdditionalProjectSources={feed}"] if feed else [])],
                [sys.executable, "benchmark/baseline.py", "--port", "{port}", "--app", "{work}/app/Stockroom.dll"]]
    if shutil.which("dotnet"):
        yield "command", [["dotnet", "publish", "implementations/cli/stockroom.csproj", "-c", "Release", "-nr:false",
                           "--artifacts-path", "{work}/artifacts", "-o", "{work}/tool"],
                          [sys.executable, "-B", "implementations/cli/check.py", "{work}/tool/stockroom.dll"]]
    else:
        yield "command", "dotnet is missing"


def run(name, steps, work, commit, branch, port):
    began = time.time()
    if isinstance(steps, str):
        return dict(job=name, result="skipped", why=steps, seconds=0)
    folder = work / name.replace(" ", "-")
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "tmp").mkdir(parents=True)
    clone = folder / "clone"
    git("clone", "--quiet", "--no-hardlinks", "--branch", branch, str(ROOT), str(clone))
    git("checkout", "--quiet", "-B", branch, commit, folder=clone)
    # The identity of the hosted jobs, for tests that commit in scratch repositories.
    env = os.environ | dict(TEMP=str(folder / "tmp"), TMP=str(folder / "tmp"), TMPDIR=str(folder / "tmp"), PYTHONDONTWRITEBYTECODE="1",
                            PYTHONUTF8="1", DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", CI="1", GIT_CONFIG_COUNT="2",
                            GIT_CONFIG_KEY_0="user.name", GIT_CONFIG_VALUE_0="ci",
                            GIT_CONFIG_KEY_1="user.email", GIT_CONFIG_VALUE_1="ci@users.noreply.github.com")
    done = []
    with (folder / "log.txt").open("wb") as log:
        for step in steps:
            words = [word.format(work=folder, clone=clone, port=port) for word in step]
            log.write(f"\n$ {' '.join(words)}\n".encode())
            log.flush()
            start = time.time()
            code = subprocess.run(words, cwd=clone, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                  # Below other work on this computer, sessions of an experiment for instance.
                                  creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS if WINDOWS else 0).returncode
            done.append(dict(step=" ".join(step[1:]) if step[0] != "dotnet" else " ".join(step[:3]), exit=code, seconds=round(time.time() - start, 1)))
            if code:
                break
    good = all(step["exit"] == 0 for step in done)
    if good:
        shutil.rmtree(folder / "tmp", ignore_errors=True)
        for leftover in ("artifacts", "app", "tool"):
            shutil.rmtree(folder / leftover, ignore_errors=True)
    return dict(job=name, result="passed" if good else "failed", steps=done, seconds=round(time.time() - began, 1), log=str(folder / "log.txt"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--feed", type=Path, help="folder with the ModuleApps packages")
    parser.add_argument("--only", nargs="+", help="jobs whose name starts with one of these words")
    parser.add_argument("--jobs", type=int, default=3, help="jobs at a time")
    parser.add_argument("--port", type=int, default=47100)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    if ROOT == work or ROOT in work.parents:
        parser.error("--work must lie outside the checkout")
    commit, branch = git("rev-parse", args.commit), git("branch", "--show-current")
    if git("status", "--porcelain"):
        print("note: uncommitted changes are not part of this run", flush=True)
    chosen = [(n, s) for n, s in jobs(interpreters(), args.feed) if not args.only or n.startswith(tuple(args.only))]
    with ThreadPoolExecutor(args.jobs) as pool:
        waiting = [pool.submit(run, name, steps, work, commit, branch, args.port + at) for at, (name, steps) in enumerate(chosen)]
        found = []
        for job in waiting:
            found.append(job.result())
            row = found[-1]
            print(f"{row['result']:8} {row['job']:26} {row['seconds']:7.1f} s  {row.get('why') or row.get('log') if row['result'] != 'passed' else ''}", flush=True)
    report = dict(commit=commit, branch=branch, system=sys.platform, jobs=found)
    if args.report:
        args.report.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    failed = sum(row["result"] == "failed" for row in found)
    skipped = sum(row["result"] == "skipped" for row in found)
    print(f"{commit[:9]}: {len(found) - failed - skipped} passed, {failed} failed, {skipped} skipped")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
