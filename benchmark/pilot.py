"""Run and grade the sessions of the size comparison (D-0005) with Claude Code on this Windows host.

    python -B -m benchmark.pilot plan  --root DIR --seed 7 > plan.json
    python -B -m benchmark.pilot run   --root DIR --plan plan.json --jobs 3
    python -B -m benchmark.pilot table --root DIR > sessions.csv

`run` spends money or plan limits: it starts the real client under the login of this host. Each session gets a new
directory with its own copy of one service. It may read and write there and run `stockroom-test`, nothing else.
Finished sessions are skipped, so an interrupted series can go on. DIR must lie outside the checkout.
"""

import argparse
import csv
import difflib
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from benchmark import clients, manifest, reading, tooling, usage

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = ("layered", "vertical-slice")
SHORT = "short-slice"  # vertical-slice with shorter paths and the same contents, see short_paths
SIZES = ("small", "large", "area")  # "area" is the large service without the other areas
TASKS = ("L1", "L2")
OTHERS = ("K1", "K2", "S1", "S2")
MODEL, EFFORT = "claude-sonnet-5-6", "medium"
SECONDS, DOLLARS, TOTAL_DOLLARS = 1800, 3.0, 50.0
INPUT = usage.CLAUDE_INPUT
# What the agent is told about a tool and the command it may then run. The line about `read startup` of the offline
# comparison is left out, because that prints the whole schema, over 700 KB in a large service.
ROUTE_LINES = ("Before opening files run stockroom read 'VERB PATH' with the route as the source writes it.\n"
               "Treat the source it prints as read.\n")
# The same start without any tool. The route in the example belongs to neither task.
ADVICE_LINES = ('Before opening files search the source for the route in quotes, exactly as the source writes it, for example "/stock/{sku}".\n'
                "Open only the files that this search leads to.\n")
ARMS = dict(plain=("", ""), advice=(ADVICE_LINES, ""), stockroom=(ROUTE_LINES, "Bash(stockroom read:*)"),
            codegraph=(tooling.TWO_LINES, "Bash(codegraph explore:*)"))


def plan(seed, local=20, area=6, others=3):
    """Blocks of one task and repetition in random order, the local tasks first, each with its cells in random order.

    The first repetitions of a local task also hold the two cells of size "area".
    """
    rng = random.Random(seed)
    for tasks, repetitions in ((TASKS, local), (OTHERS, others)):
        blocks = [(task, repetition) for task in tasks for repetition in range(1, repetitions + 1)]
        rng.shuffle(blocks)
        for task, repetition in blocks:
            sizes = SIZES if task in TASKS and repetition <= area else SIZES[:2]
            yield from block(rng, seed, task, repetition, sizes)


def block(rng, seed, task, repetition, sizes):
    cells = [(design, size) for design in DESIGNS for size in sizes]
    rng.shuffle(cells)
    for design, size in cells:
        # The folder name says nothing about the cell, because the agent sees it.
        name = sha256(f"{seed}-{task}-{repetition}-{design}-{size}".encode()).hexdigest()[:8]
        yield dict(run=name, task=task, repetition=repetition, design=design, size=size)


def tools(seed, repetitions=8, arms=("plain", "stockroom", "codegraph")):
    """The second series: large services only, with and without a navigation tool."""
    rng = random.Random(seed)
    blocks = [(task, repetition) for task in TASKS for repetition in range(1, repetitions + 1)]
    rng.shuffle(blocks)
    for task, repetition in blocks:
        cells = [(design, arm) for design in DESIGNS for arm in arms]
        rng.shuffle(cells)
        for design, arm in cells:
            name = sha256(f"{seed}-{task}-{repetition}-{design}-{arm}".encode()).hexdigest()[:8]
            yield dict(run=name, task=task, repetition=repetition, design=design, size="large", arm=arm)


def advice(seed):
    """The fourth series: advice to search for the exact route, against no advice and against the tool."""
    return tools(seed, 5, ("plain", "advice", "stockroom"))


def paths(seed, repetitions=16):
    """The third series: large services only, slices with their usual and with shorter paths, and layers."""
    rng = random.Random(seed)
    blocks = [(task, repetition) for task in TASKS for repetition in range(1, repetitions + 1)]
    rng.shuffle(blocks)
    for task, repetition in blocks:
        cells = [*DESIGNS, SHORT]
        rng.shuffle(cells)
        for design in cells:
            name = sha256(f"{seed}-{task}-{repetition}-{design}-paths".encode()).hexdigest()[:8]
            yield dict(run=name, task=task, repetition=repetition, design=design, size="large")


def calibration(seed):
    return block(random.Random(seed), seed, "CAL", 1, SIZES[:2])


def short_paths(files):
    """Slices with one file per feature right in the folder of its area. Only names change, no contents.

    Features/Inventory/Reserve/ReserveHandler.cs becomes Features/Inventory/Reserve.cs.
    """
    moved = {re.sub(r"^(Features/\w+/)(\w+)/\2Handler\.cs$", r"\1\2.cs", name): text for name, text in files.items()}
    if len(moved) != len(files):
        raise ValueError("two files would get the same name")
    return moved


def sources(design, size, commit):
    if design == SHORT:
        return short_paths(sources("vertical-slice", size, commit))
    if size == "small":
        return tooling.committed(commit, design)
    from benchmark import growth
    return growth.generate(design, 0 if size == "area" else None)  # 0 areas besides inventory


def pins():
    text = (ROOT / "benchmark/pins/claude-code.env").read_text(encoding="utf-8")
    return dict(line.split("=", 1) for line in text.splitlines() if line and not line.startswith("#"))


def install(root, stockroom=None):
    """Put stockroom-test and its helpers where the client finds them. Nothing there names the checkout.

    Commands of the tool arms lie in folders of their own, so a session without a tool cannot find them.
    """
    folder = root / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    (root / "feed").mkdir(exist_ok=True)
    shutil.copy(ROOT / "docker/stockroom_checks.py", folder / "stockroom_checks.py")
    shutil.copy(ROOT / "benchmark/baseline.py", folder / "baseline.py")
    shutil.copy(ROOT / "benchmark/pilot_test_command.py", folder / "command.py")
    python = Path(sys.executable).as_posix()
    (folder / "stockroom-test").write_text(f'#!/bin/sh\nexec "{python}" -B "{(folder / "command.py").as_posix()}"\n',
                                           encoding="utf-8", newline="\n")
    if stockroom:
        own = root / "bin-stockroom"
        shutil.copytree(stockroom.parent, own / "tool", dirs_exist_ok=True)
        (own / "stockroom").write_text(f'#!/bin/sh\nexec dotnet "{(own / "tool" / stockroom.name).as_posix()}" "$@"\n',
                                       encoding="utf-8", newline="\n")
    return folder


def equip(root, folder, arm):
    """Variables for the arm. Build the index or the compiled copy before the session, as a team would have it ready."""
    made = environment(root, folder)
    workspace = folder / "workspace"
    if arm == "stockroom":
        build = folder / "tmp" / "tool"
        build.mkdir(parents=True)
        made |= dict(PATH=str(root / "bin-stockroom") + os.pathsep + made["PATH"], STOCKROOM_BUILD=str(build),
                     STOCKROOM_RESTORE=str(root / "feed"), MSYS_NO_PATHCONV="1")
        command = ["dotnet", str(root / "bin-stockroom" / "tool" / "stockroom.dll"), "read", "startup"]
    elif arm == "codegraph":
        made |= tooling.QUIET
        command = [shutil.which("codegraph"), "init", "-y", "--local-only", str(workspace)]
    else:
        return made
    subprocess.run(command, cwd=workspace, env=made, check=True, capture_output=True)
    return made


def environment(root, folder):
    """The host's variables without anything that belongs to another client session, plus the pins."""
    kept = {key: value for key, value in os.environ.items()
            if not key.upper().startswith(("CLAUDE", "ANTHROPIC", "RTK", "CODEGRAPH", "MSYS", "OPENAI", "PYTHONPATH"))}
    scratch = folder / "tmp"
    scratch.mkdir(exist_ok=True)
    return kept | pins() | dict(PATH=str(root / "bin") + os.pathsep + os.environ["PATH"], TEMP=str(scratch), TMP=str(scratch),
                                STOCKROOM_WORKSPACE=str(folder / "workspace"), STOCKROOM_FEED=str(root / "feed"),
                                DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", PYTHONDONTWRITEBYTECODE="1",
                                # A check of a large service can pass the client's usual two minutes.
                                BASH_DEFAULT_TIMEOUT_MS="600000", BASH_MAX_TIMEOUT_MS="600000")


def arguments(arm="plain"):
    """The preset of the study without the settings, hooks and plugins of the host's user.

    The preset allows reading and writing without a path, which is safe only in a container. Here reading in the
    working directory needs no rule, and everything not allowed is refused.
    """
    words = clients.arguments("claude-code", MODEL, EFFORT)
    words[words.index("--allowedTools") + 1] = ",".join(filter(None, ("Edit(./**)", "Bash(stockroom-test)", ARMS[arm][1])))
    return words + ["--setting-sources", "project", "--max-budget-usd", str(DOLLARS)]


def stop_tree(process):
    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    process.wait()


def sweep(folder):
    """End services that a test left running out of this folder. Only programs started from there match."""
    script = ("Get-Process Stockroom -ErrorAction SilentlyContinue | Where-Object { $_.Path -and "
              f"$_.Path.StartsWith('{folder}', 'OrdinalIgnoreCase') }} | Stop-Process -Force -PassThru | ForEach-Object Id")
    done = subprocess.run(["pwsh", "-NoProfile", "-Command", script], capture_output=True, text=True)
    return len(done.stdout.split())


def write(folder, files):
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def session(root, trial, files, prompt):
    folder = root / "runs" / trial["run"]
    if folder.exists():
        shutil.rmtree(folder)
    workspace = folder / "workspace"
    write(workspace, files)
    program = shutil.which("claude")
    arm = trial.get("arm", "plain")
    variables = equip(root, folder, arm)
    began = time.time()
    if trial.get("agent") == "opencode":
        from benchmark import pilot_opencode
        done = pilot_opencode.run(folder, workspace, prompt, variables, SECONDS, trial.get("choice"))
        return ended(trial, folder, files, prompt, began, done["exit"], done["stopped"])
    with (folder / "events.jsonl").open("wb") as out, (folder / "stderr.txt").open("wb") as err:
        process = subprocess.Popen([program, *arguments(arm)], cwd=workspace, env=variables,
                                   stdin=subprocess.PIPE, stdout=out, stderr=err)
        try:
            process.communicate(prompt.encode("utf-8"), timeout=SECONDS)
            stopped = None
        except subprocess.TimeoutExpired:
            stop_tree(process)
            stopped = "time limit"
    return ended(trial, folder, files, prompt, began, process.returncode, stopped)


def ended(trial, folder, files, prompt, began, status, stopped):
    return dict(trial, exit=status, stopped=stopped, seconds=round(time.time() - began, 1), began=int(began),
                left_running=sweep(folder), prompt_sha256=sha256(prompt.encode()).hexdigest(),
                source_sha256=sha256(json.dumps(files, sort_keys=True).encode()).hexdigest())


def local(event, workspace):
    """The event with paths below the workspace written the way the Linux tools of this study expect."""
    slashes = str(workspace).replace("\\", "/")
    shell = re.sub(r"^([A-Za-z]):", lambda m: "/" + m[1].lower(), slashes)
    prefix = "|".join(re.escape(p) for p in {str(workspace), slashes, shell})
    rest = r"((?:[\\/][^\\/\s:*?\"<>|]+)*)"
    # The client saves long output of a tool in its own folder for this workspace and names the file to the agent.
    saved = (r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/]+[\\/]+\.claude[\\/]+projects[\\/]+" + re.sub(r"[^A-Za-z0-9]", "-", str(workspace))
             + r"[\\/]+[\w-]+[\\/]+tool-results[\\/]+")

    def walk(value, key=None):
        if isinstance(value, dict):
            return {k: walk(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v, key) for v in value]
        if not isinstance(value, str):
            return value
        value = re.sub(saved, "/workspace/.results/", value, flags=re.I)
        absolute = key in ("file_path", "notebook_path", "path", "command")
        value = re.sub(f"(?:{prefix}){rest}", lambda m: ("/workspace" + m[1] if absolute else m[1][1:]).replace("\\", "/"),
                       value, flags=re.I)
        return re.sub(r"^[\w.-]+(?:\\[\w.-]+)+(?=[:-]\d|$)", lambda m: m[0].replace("\\", "/"), value, flags=re.M)

    return walk(event)


def calls(events):
    """Every tool call with its request number, whether it worked and how long its result was."""
    order, found = {}, {}
    for event in events:
        if event["type"] not in ("assistant", "user") or not isinstance(event["message"]["content"], list):
            continue
        if event["type"] == "assistant":
            at = order.setdefault(event["message"]["id"], len(order) + 1)
        for block in event["message"]["content"]:
            if block.get("type") == "tool_use":
                found[block["id"]] = dict(request=at, tool=block["name"], input=block["input"], worked=None, characters=0)
            elif block.get("type") == "tool_result":
                found[block["tool_use_id"]].update(worked=not block.get("is_error", False),
                                                   characters=len(reading.flat(block.get("content"))))
    return list(found.values())


# Routes such as "/history" also start with a slash, so only drives and usual system folders count.
ELSEWHERE = re.compile(r"(?:^|[\s\"'=(])(?:/(?:[A-Za-z]|etc|tmp|usr|home|mnt|proc|dev|var|bin|opt|root)(?![\w-])|/(?=\s|$)|[A-Za-z]:[\\/]|~(?=[/\s]|$))"
                       r"|(?:^|[\s\"'=(/])\.\.(?=[/\s\"';&|)]|$)")


# The text that grep looks for is no place, as in grep -v '/bin/'.
SOUGHT = re.compile(r"\b(?:grep|rg)(?:\s+-{1,2}[\w-]+(?:=\S+)?)*\s+(?:'[^']*'|\"[^\"]*\")")


def without_sought(command):
    """The command without the texts that its searches look for, also those that -e names, as in grep -v -e /bin/ -e /obj/."""
    parts = re.split(r"([|;&\n]+)", command)
    return SOUGHT.sub(" ", "".join(re.sub(r"(?<=\s)-e\s+(?:'[^']*'|\"[^\"]*\"|\S+)", " ", part) if re.match(r"\s*(?:grep|rg)\b", part) else part for part in parts))


def suspicious_tests(workspace):
    """Lines of submitted tests that name a place elsewhere on the host. Tests run with the rights of this user."""
    pattern = re.compile(r"[\"'][A-Za-z]:[\\/]|[\"']/[a-z]/|\.\.[\\/]|LLM-FRIENDLY|expanduser|Path\.home|USERPROFILE")
    return [f"{path.name}: {line.strip()[:160]}" for path in sorted((workspace / "tests").rglob("*.py"))
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if pattern.search(line)]


def outside(call):
    """Whether a successful call named a place outside the workspace. Any absolute path or .. in a shell command counts."""
    if not call["worked"]:
        return False
    given = call["input"]
    if call["tool"] == "Bash":
        command = given.get("command", "")
        command = re.sub(r"/workspace(?=[/\s\"';&|)]|$)", ".", command).replace("/dev/null", "")
        command = without_sought(command)
        return bool(ELSEWHERE.search(command)) or "$HOME" in command
    place = given.get("file_path") or given.get("path") or given.get("notebook_path") or ""
    if re.match(r"[A-Za-z]:|[\\/]{2}|~", place):
        return True  # Paths below the workspace were rewritten before.
    if place and reading.inside(place.replace("\\", "/")) is None and place.rstrip("/") not in ("/workspace", ".", "./"):
        return True
    return ".." in str(given.get("pattern", "")) and call["tool"] == "Glob"


def contexts(events):
    """Input tokens of every request in order, all three buckets together."""
    seen = {}
    for event in events:
        if event["type"] == "assistant":
            message = event["message"]
            seen[message["id"]] = sum(message["usage"].get(name) or 0 for name in INPUT)
    return list(seen.values())


def measure_second(folder, files):
    """The same numbers for a session with OpenCode, as far as its events tell them."""
    from benchmark import pilot_opencode
    workspace = folder / "workspace"
    row = pilot_opencode.measure(folder, workspace)
    made = pilot_opencode.calls(pilot_opencode.parse((folder / "events.jsonl").read_text(encoding="utf-8")), workspace)
    before = row["requests_before_edit"]
    early = [c for c in made if before is None or c["request"] <= before]
    row["model"] = row["model"].get("id") if isinstance(row["model"], dict) else row["model"]
    row["files_opened_before_edit"] = sorted({reading.inside(c["input"]["file_path"]) or "outside" for c in early
                                              if c["tool"] == "Read" and c["worked"] and c["input"].get("file_path")})
    row["searches_before_edit"] = sum(c["tool"] in ("Grep", "Glob") for c in early)
    row["characters_before_edit"] = sum(c["characters"] for c in early)
    return row | dict(service_seen_before_edit=None, doubts=[], suspicious_tests=suspicious_tests(workspace))


def measure(folder, files):
    """Everything the event stream tells about one session."""
    raw = usage.parse((folder / "events.jsonl").read_text(encoding="utf-8"), cut=True)
    # Progress notes of a slow command name their parent call. They carry no usage.
    events = [local(event, folder / "workspace") for event in raw if event["type"] != "tool_progress"]
    row = {}
    try:
        row.update(usage.normalize("claude-code", events), complete=True)
    except ValueError as error:
        final = next((e for e in reversed(events) if e["type"] == "result"), None)
        row.update(complete=False, why=str(error))
        if not final:  # A stopped session has no bill, only what its finished requests announced.
            row.update({name: n for name, n in usage.announced_claude_requests(events)[0].items() if name in COLUMNS},
                       lower_bound=True)
            row["output_tokens"] = 0
        elif final.get("usage"):
            used = final["usage"]
            row.update(input_tokens=sum(used[n] for n in INPUT), cached_input_tokens=used[INPUT[1]],
                       cache_write_input_tokens=used[INPUT[2]], output_tokens=used["output_tokens"])
    final = next((e for e in reversed(events) if e["type"] == "result"), {})
    row["dollars"] = final.get("total_cost_usd")
    row["model"] = next((e.get("model") for e in events if e.get("subtype") == "init"), None)
    row["client"] = next((e.get("claude_code_version") for e in events if e.get("subtype") == "init"), None)
    row["tools"] = next((e.get("tools") for e in events if e.get("subtype") == "init"), None)
    made = calls(events)
    seen = reading.describe("claude-code", events, tooling.csharp(files), final=reading.project(folder / "workspace"))
    before = seen["requests_before_edit"]
    sizes = contexts(events)
    row["requests"] = len(sizes)
    row["requests_before_edit"] = before
    # What the model received or wrote between its first request and the one that edits.
    row["context_first"] = sizes[0] if sizes else None
    row["context_at_edit"] = sizes[before] if before is not None and before < len(sizes) else None
    row["context_last"] = sizes[-1] if sizes else None
    early = [c for c in made if before is None or c["request"] <= before]
    row["files_opened_before_edit"] = sorted({reading.inside(c["input"]["file_path"]) or "outside" for c in early
                                              if c["tool"] == "Read" and c["worked"] and c["input"].get("file_path")})
    row["searches_before_edit"] = sum(c["tool"] in ("Grep", "Glob") for c in early)
    row["characters_before_edit"] = sum(c["characters"] for c in early)
    row["service_seen_before_edit"] = seen["service_seen_before_edit"]
    row["doubts"] = seen["doubts"]
    row["outside"] = [c["input"] for c in made if outside(c)]
    row["suspicious_tests"] = suspicious_tests(folder / "workspace")
    row["refused"] = sum(c["worked"] is False for c in made)
    row["shell"] = [dict(c, command=c["command"][:200]) for c in usage.commands("claude-code", events)]
    return row


def changed(files, workspace):
    """Changed files with added and removed lines, build output left aside."""
    now = {p.relative_to(workspace).as_posix(): p.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
           for p in workspace.rglob("*") if p.is_file() and not {"bin", "obj", "__pycache__"} & set(p.relative_to(workspace).parts)}
    rows = {}
    for name in sorted(files.keys() | now.keys()):
        old, new = files.get(name, ""), now.get(name, "")
        if old != new:
            marks = [line[0] for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
                     if line[:1] in "+-" and line[:3] not in ("+++", "---")]
            rows[name] = [marks.count("+"), marks.count("-")]
    return rows


def publish(workspace, out, root):
    done = subprocess.run(["dotnet", "publish", str(workspace / "Stockroom.csproj"), "-c", "Release", "-m:4", "-nr:false",
                           "--artifacts-path", str(out / "artifacts"), "-o", str(out / "app"), "-p:NuGetAudit=false",
                           "-p:UseSharedCompilation=false", "-p:RunAnalyzers=false", f"-p:RestoreSources={root / 'feed'}"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=environment(root, out.parent))
    (out / "publish.log").write_text(done.stdout + done.stderr, encoding="utf-8")
    return done.returncode == 0


PORTS = iter(range(20000, 32000, 5))
LOCK = threading.Lock()


def free_port():
    """The next port that opens. Windows keeps whole ranges for itself."""
    with LOCK:
        for port in PORTS:
            try:
                with socket.socket() as trial:
                    trial.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free port left")


def common():
    """What every card starts with."""
    return manifest.prompts()["CAL"].rstrip().removesuffix(manifest.CALIBRATION.strip()).rstrip()


def references(root, trials):
    """Solved services of the varied tasks, one area each, made by the generator before the first session."""
    from benchmark import growth, varied
    wanted = {(t["catalogue"], t["task"]) for t in trials if "catalogue" in t}
    drawn = {seed: varied.catalogue(seed) for seed in {seed for seed, _ in wanted}}

    def build(key):
        folder = root / "references" / key[1]
        if not (folder / "app/Stockroom.dll").exists():
            shutil.rmtree(folder, ignore_errors=True)
            write(folder / "work/source", growth.generate("layered", specified=drawn[key[0]][key[1]].company()))
            if not publish(folder / "work/source", folder, root):
                raise RuntimeError(f"the reference of {key[1]} does not build")

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(build, sorted(wanted)))


def differs(trial, out, root, name):
    """Whether the submission answers like the reference of a varied task."""
    done = subprocess.run([sys.executable, "-B", "-m", "benchmark.varied", "check", "--seed", str(trial["catalogue"]), "--task", trial["task"],
                           "--app", str(out / "app/Stockroom.dll"), "--reference", str(root / "references" / trial["task"] / "app/Stockroom.dll")],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (out / name).write_text(done.stdout + done.stderr, encoding="utf-8")
    return done.returncode == 0


def judge(module, words, out, name):
    port = free_port()
    done = subprocess.run([sys.executable, "-B", "-m", module, *words, "--port", str(port), "--app", str(out / "app/Stockroom.dll")],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=os.environ | dict(STOCKROOM_READY_SECONDS="120"))
    (out / name).write_text(done.stdout + done.stderr, encoding="utf-8")
    return done.returncode == 0


def grade(folder, task, root, trial=None):
    """Build the submission away from the workspace and grade it twice."""
    out = folder / "grade"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    clean = out / "source"
    shutil.copytree(folder / "workspace", clean, ignore=shutil.ignore_patterns("bin", "obj", "tests", "__pycache__"))
    result = dict(built=publish(clean, out, root))
    if result["built"]:
        with ThreadPoolExecutor(2) as pool:
            jobs = {"regression": [pool.submit(judge, "benchmark.baseline", [], out, f"regression-{n}.log") for n in (1, 2)]}
            jobs["acceptance"] = [pool.submit(differs, trial, out, root, f"acceptance-{n}.log") if trial and "catalogue" in trial else
                                  pool.submit(judge, "benchmark.private.acceptance", [task], out, f"acceptance-{n}.log") for n in (1, 2)]
        result.update({kind: [job.result() for job in found] for kind, found in jobs.items()})
    result["accepted"] = bool(result["built"] and all(result["acceptance"]) and all(result["regression"]))
    shutil.rmtree(out / "artifacts", ignore_errors=True)
    shutil.rmtree(out / "app", ignore_errors=True)
    shutil.rmtree(clean, ignore_errors=True)
    return result


def slow_grade(folder):
    """Whether the grader gave up because the service had not started, which says nothing about the solution."""
    logs = [path.read_text(encoding="utf-8", errors="replace") for path in sorted((folder / "grade").glob("*-?.log"))]
    return any("in wait_until_ready" in text and "TimeoutError" in text.splitlines()[-1] for text in logs if text)


def regrade(root):
    """Grade again what failed only because the service started too slowly, whatever the design. The first verdict stays in the record."""
    for path in sorted((root / "runs").glob("*/result.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row["accepted"] or not slow_grade(path.parent):
            continue
        shutil.copytree(path.parent / "grade", path.parent / "grade-first")
        verdict = {name: row.get(name) for name in ("built", "acceptance", "regression", "accepted")}
        row.update(grade(path.parent, row["task"], root, row), first_grade=verdict)
        path.write_text(json.dumps(row, indent=1), encoding="utf-8")
        yield row


def one(root, trial, files, prompt, budget=TOTAL_DOLLARS):
    folder = root / "runs" / trial["run"]
    target = folder / "result.json"
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
    spent = sum(DOLLARS if row.get("dollars") is None else row["dollars"] for row in results(root))
    if spent + DOLLARS > budget:
        raise RuntimeError(f"the budget is used up at {spent:.2f} USD")
    for attempt in range(1, 4):
        row = session(root, trial, files, prompt)
        row.update((measure_second if trial.get("agent") == "opencode" else measure)(folder, files), attempts=attempt)
        # Only a session that the service of the second agent ended itself is run again, whatever it had done.
        if trial.get("agent") != "opencode" or row["complete"] or row["stopped"] or not row["errors"]:
            break
        time.sleep(60 * attempt)
    shutil.rmtree(folder / "workspace" / ".codegraph", ignore_errors=True)
    row["changed"] = changed(files, folder / "workspace")
    row.update(grade(folder, trial["task"], root, trial))
    shutil.rmtree(folder / "tmp", ignore_errors=True)
    target.write_text(json.dumps(row, indent=1), encoding="utf-8")
    return row


def told(prompt, trial):
    """The task with the two lines about the tool in front, if the session has one."""
    lines = ARMS[trial.get("arm", "plain")][0]
    return f"{lines}\n{prompt}" if lines else prompt


def reached_outside(folder, agent=None):
    """The calls outside the workspace, read again from the event stream with the present rule."""
    if agent == "opencode":
        from benchmark import pilot_opencode
        return pilot_opencode.measure(folder, folder / "workspace")["outside"]
    raw = usage.parse((folder / "events.jsonl").read_text(encoding="utf-8"), cut=True)
    return [c["input"] for c in calls([local(e, folder / "workspace") for e in raw if e["type"] != "tool_progress"]) if outside(c)]


LATE = re.compile(r"TimeoutError|timed out|ConnectionRefused|did not start")


def timed_out(folder, agent=None):
    """How many checks of the agent ended on a time limit, as happens to a slow start on a busy computer."""
    if agent == "opencode":
        from benchmark import pilot_opencode
        states = [event["part"]["state"] for event in pilot_opencode.parse((folder / "events.jsonl").read_text(encoding="utf-8"))
                  if event["type"] == "tool_use"]
        return sum(bool(LATE.search(str(state.get("output") or state.get("error") or ""))) for state in states)
    raw = usage.parse((folder / "events.jsonl").read_text(encoding="utf-8"), cut=True)
    results = [block for event in raw if event["type"] == "user" and isinstance(event["message"]["content"], list)
               for block in event["message"]["content"] if block.get("type") == "tool_result"]
    return sum(bool(LATE.search(reading.flat(block.get("content")))) for block in results)


def results(root):
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted((root / "runs").glob("*/result.json"))]


def brief(row):
    return (f"{row['run']} {row['task']} r{row['repetition']} {row['design']:14} {row['size']:5} "
            f"accepted={row['accepted']} tokens={(row.get('input_tokens') or 0) + (row.get('output_tokens') or 0)} "
            f"requests={row['requests']} before_edit={row['requests_before_edit']} usd={row['dollars'] or 0:.3f} "
            f"s={row['seconds']} complete={row['complete']} outside={len(row['outside'])} tests?={len(row['suspicious_tests'])} "
            f"doubts={len(row['doubts'])} stopped={row['stopped']}")


COLUMNS = """run task repetition design size arm began seconds exit stopped complete accepted built input_tokens cached_input_tokens
cache_write_input_tokens output_tokens requests requests_before_edit context_first context_at_edit context_last
searches_before_edit characters_before_edit service_seen_before_edit refused lower_bound source_sha256 dollars model client""".split()


def table(rows, out):
    writer = csv.writer(out, lineterminator="\n")
    kinds = ["kind", "group"] if any("group" in row for row in rows) else []  # only varied tasks have them
    writer.writerow([*COLUMNS, "files_opened_before_edit", "files_changed", "lines_added", "lines_removed", "test_runs", "tool_calls", "outside",
                     "suspicious_tests", "checks_timed_out", "graded_again", *kinds])
    for row in sorted(rows, key=lambda r: (r["task"], r["repetition"], r["size"], r["design"], r.get("arm", ""))):
        code = {name: marks for name, marks in row["changed"].items() if name.endswith(".cs")}
        writer.writerow([row.get(name) for name in COLUMNS] + [
            len(row["files_opened_before_edit"]), len(code), sum(m[0] for m in code.values()), sum(m[1] for m in code.values()),
            sum("stockroom-test" in c["command"] for c in row["shell"]),
            sum(bool(re.search(r"\b(?:stockroom read|codegraph explore)\b", c["command"])) for c in row["shell"]), len(row["outside"]),
            len(row["suspicious_tests"]), row["checks_timed_out"], int("first_grade" in row), *(row[name] for name in kinds)])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["plan", "tools", "paths", "advice", "varied", "calibration", "run", "regrade", "table"])
    parser.add_argument("--stockroom", type=Path, help="published stockroom.dll, for the tool arm")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--commit", default="HEAD", help="commit that supplies the small services")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--agent", choices=["opencode"], help="plan the varied tasks for this agent instead of Claude Code")
    parser.add_argument("--repetitions", type=int, default=1, help="of the varied tasks")
    parser.add_argument("--budget", type=float, default=TOTAL_DOLLARS, help="USD at list prices for this folder")
    parser.add_argument("--port", type=int, default=20000, help="first of 12000 ports for grading, apart from other series")
    parser.add_argument("--only", nargs="+", help="run only these sizes or designs")
    args = parser.parse_args()
    root = args.root.resolve()
    if ROOT == root or ROOT in root.parents:
        parser.error("--root must lie outside the checkout")
    global PORTS
    if args.action in ("plan", "tools", "paths", "advice", "varied", "calibration"):
        from benchmark import varied
        second = dict(agent=args.agent) if args.agent else {}
        print(json.dumps(list(dict(plan=plan, tools=tools, paths=paths, advice=advice, varied=lambda seed: [
            row | second for row in varied.plan(seed, args.repetitions)], calibration=calibration)[args.action](args.seed)), indent=1))
    elif args.action == "table":
        table([dict(row, outside=reached_outside(root / "runs" / row["run"], row.get("agent")),
                    checks_timed_out=timed_out(root / "runs" / row["run"], row.get("agent")))
               for row in results(root)], sys.stdout)
    elif args.action == "regrade":
        PORTS = iter(range(args.port, args.port + 12000, 5))
        for row in regrade(root):
            print(brief(row), f"first={row['first_grade']}", flush=True)
    else:
        trials = json.loads(args.plan.read_text(encoding="utf-8"))
        if args.only:
            trials = [t for t in trials if {t["size"], t["design"]} & set(args.only)]
        if any(t.get("arm") == "stockroom" for t in trials) and not args.stockroom:
            parser.error("the arm stockroom needs --stockroom")
        PORTS = iter(range(args.port, args.port + 12000, 5))
        install(root, args.stockroom)
        texts = manifest.prompts()
        for seed in {t["catalogue"] for t in trials if "catalogue" in t}:
            from benchmark import varied
            texts |= varied.prompts(seed, common())
        references(root, trials)
        files = {(d, s): sources(d, s, args.commit) for d, s in {(t["design"], t["size"]) for t in trials}}
        with ThreadPoolExecutor(args.jobs) as pool:
            for row in pool.map(lambda t: one(root, t, files[t["design"], t["size"]], told(texts[t["task"]], t),
                                              args.budget), trials):
                print(brief(row), flush=True)


if __name__ == "__main__":
    main()
