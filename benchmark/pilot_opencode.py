"""Run one session with OpenCode and a model without a price, and read its numbers from its own events.

The settings follow those of Claude Code in benchmark/pilot.py. The login stays where the client keeps it and is not read.

    python -B -m benchmark.pilot_opencode --root DIR --name NAME [--size small] [--task CAL] [--model MODEL]
"""

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from benchmark import manifest, pilot, pilot_steps, reading

MODEL = "opencode/deepseek-v4.1-flash-free"
FALLBACK = "opencode/muse-ember-1.1-free"
READING = "ls cat head tail wc grep rg find sort uniq cut diff echo pwd cd tree stat file nl which true".split() + ["sed -n", "command -v", "stockroom-test"]
TOOLS = dict(read="Read", glob="Glob", grep="Grep", edit="Edit", write="Write", patch="Edit", shell="Bash")
KINDS = "list search read failed".split()


def spellings(path):
    slashes = str(path).replace("\\", "/")
    return [slashes, re.sub(r"^([A-Za-z]):", lambda m: "/" + m[1].lower(), slashes)]


def settings(workspace):
    """The last rule that fits decides. Nothing is left on "ask", so no session waits for an answer.

    Each part of a compound command is checked alone. The client compares paths with forward slashes.
    """
    def rules(effect, action, *resources):
        return [dict(action=action, resource=resource, effect=effect) for resource in resources]

    permissions = rules("deny", "*", "*")
    for action in ("read", "glob", "grep", "edit"):
        permissions += rules("allow", action, "*")
    permissions += rules("deny", "external_directory", "*")
    permissions += rules("allow", "shell", *(f"{command} *" for command in READING))
    permissions += rules("deny", "shell", "* /*", "*:/*", "* ~*", "*$HOME*", "*$USER*", "*$PATH*", "*${*", "*%*%*", "*/proc/*", "*$(*", "*`*")
    permissions += rules("allow", "shell", *(f"{command} *{place}*" for command in READING for place in spellings(workspace)))
    permissions += rules("deny", "shell", "*../*", "* ..", "find * -exec*", "find * -ok*", "find * -delete*", "find * -fprint*")
    bash = Path(shutil.which("git") or "").parents[1] / "bin/bash.exe" if shutil.which("git") else None
    return dict({"$schema": "https://opencode.ai/config.json"}, share="disabled", update="disable", snapshots=False, lsp=False,
                formatter=False, websearch=False, automations=False, warming=False, compaction=dict(auto=False),
                permissions=permissions, **(dict(shell=str(bash)) if bash and bash.is_file() else {}))


def isolate(folder, workspace, variables):
    """The variables of a client that sees its login and nothing else of the user.

    The client works in the folder that PWD names, even where the process was started elsewhere. A shell hands its own PWD
    on, and the first trial sessions worked in the checkout for that reason.

    The client looks for skills and instructions below the home folder, so it gets an empty one. The sessions of a series
    share no database: opencode keeps this one in the folder of the session.
    """
    own = folder / "client"
    for name in ("config", "home", "state"):
        (own / name).mkdir(parents=True, exist_ok=True)
    home = Path.home()
    kept = {key: value for key, value in variables.items() if not key.upper().startswith(("OPENCODE", "XDG_")) and key.upper() not in ("PWD", "OLDPWD", "INIT_CWD")}
    data = os.environ.get("XDG_DATA_HOME") or str(home / ".local/share")
    cache = os.environ.get("XDG_CACHE_HOME") or str(home / ".cache")
    return kept | dict(PWD=str(workspace), XDG_DATA_HOME=data, XDG_CACHE_HOME=cache, XDG_CONFIG_HOME=str(own / "config"), XDG_STATE_HOME=str(own / "state"),
                       USERPROFILE=str(own / "home"), HOME=str(own / "home"), OPENCODE_CONFIG_DIR=str(own / "config"),
                       OPENCODE_CONFIG_PROJECT_DISABLE="1", OPENCODE_DISABLE_AUTOUPDATE="1", OPENCODE_DB=str(own / "opencode.db"),
                       # Without these the first command of .NET would set up a new home and a certificate.
                       DOTNET_CLI_HOME=str(home), DOTNET_GENERATE_ASPNET_CERTIFICATE="false", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")


def program():
    """The program itself, since the command on the path is a script for a shell."""
    shim = shutil.which("opencode")
    found = Path(shim).parent / "node_modules/@opencode/cli/bin/opencode.exe" if shim else None
    if not found or not found.is_file():
        raise SystemExit("opencode is not installed with npm")
    return str(found)


def account(database):
    """What the client itself recorded: its sum for the session and every request, from the database of this session alone."""
    if not database.is_file():
        return None
    with closing(sqlite3.connect(database)) as base:
        row = base.execute("select version, model, cost, tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, "
                           "tokens_cache_write from session_v2 order by time_created limit 1").fetchone()
        said = base.execute("select id, data from session_message where type = 'assistant' order by seq").fetchall()
    steps = [dict(id=name, **{key: json.loads(data).get(key) for key in ("finish", "tokens", "error")}) for name, data in said]
    return row and dict(zip("client model cost input output reasoning cache_read cache_write".split(), row), steps=steps)


def place(database):
    """The folder in which the client placed the session, or None before it has one."""
    try:
        with closing(sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True, timeout=1)) as base:
            row = base.execute("select directory from session_v2 order by time_created limit 1").fetchone()
        return row and Path(row[0]).resolve()
    except sqlite3.Error:
        return None


def run(folder, workspace, prompt, variables, seconds, model=None):
    """One session. It is stopped at the time limit, and at once if the client works anywhere but in the workspace."""
    folder, workspace = Path(folder).resolve(), Path(workspace).resolve()
    if workspace.is_relative_to(pilot.ROOT) or not workspace.is_dir():
        raise ValueError("the workspace must be a folder outside the checkout")
    for _ in range(20):  # A client that was just stopped can still hold its database.
        shutil.rmtree(folder / "client", ignore_errors=True)
        if not (folder / "client").exists():
            break
        time.sleep(.5)
    else:
        raise OSError(f"{folder / 'client'} is still in use")
    variables = isolate(folder, workspace, variables)
    (folder / "client/config/opencode.json").write_text(json.dumps(settings(workspace), indent=1), encoding="utf-8")
    began = time.time()
    with (folder / "events.jsonl").open("wb") as out, (folder / "stderr.txt").open("wb") as err:
        process = subprocess.Popen([program(), "run", "--standalone", "--format", "json", "--model", model or MODEL,
                                    "--title", "trial"],  # Without a title the client pays for a request that invents one.
                                   cwd=workspace, env=variables, stdin=subprocess.PIPE, stdout=out, stderr=err)
        process.stdin.write(prompt.encode("utf-8"))
        process.stdin.close()
        stopped = seen = None
        while process.poll() is None and not stopped:
            seen = seen or place(folder / "client/opencode.db")
            if seen and seen != workspace:
                stopped = "wrong folder"
            elif time.time() - began > seconds:
                stopped = "time limit"
            else:
                time.sleep(1 if seen else .1)
        if stopped:
            pilot.stop_tree(process)
    took = round(time.time() - began, 1)
    told = None
    for _ in range(10):  # The database of a client that was just stopped can be locked for a moment.
        try:
            told = account(folder / "client/opencode.db")
            break
        except sqlite3.Error:
            time.sleep(.5)
    (folder / "account.json").write_text(json.dumps(told), encoding="utf-8")
    return dict(exit=process.returncode, stopped=stopped, seconds=took)


def parse(text):
    """The events in order. Only the last line of a stopped session may be cut."""
    events, lines = [], [line for line in text.splitlines() if line.strip()]
    for number, line in enumerate(lines, 1):
        try:
            events.append(json.loads(line))
        except ValueError:
            if number < len(lines):
                raise ValueError(f"line {number} is not JSON") from None
    return events


def order(events):
    """Requests are numbered by their first event. Every request is one message."""
    found = {}
    for event in events:
        if event["type"] in ("step_start", "tool_use", "text", "reasoning", "step_finish"):
            found.setdefault(event["part"]["messageID"], len(found) + 1)
    return found


def calls(events, workspace):
    """Every tool call in the shape that pilot.outside and pilot_steps.kind know."""
    requests, found = order(events), []
    for event in events:
        if event["type"] != "tool_use":
            continue
        part, state = event["part"], event["part"]["state"]
        given = dict(state.get("input") or {})
        tool = TOOLS.get(part["tool"], part["tool"])
        if tool in ("Read", "Edit", "Write") and "path" in given:
            given["file_path"] = given.pop("path")
        given = pilot.local(given, workspace)
        failure = state.get("error")
        told = state.get("output") if state["status"] == "completed" else failure
        told = told if isinstance(told, str) else json.dumps(told or "")
        code = ((state.get("metadata") or {}).get("metadata") or {}).get("exit")
        found.append(dict(request=requests[part["messageID"]], tool=tool, input=given, characters=len(told),
                          worked=state["status"] == "completed" and code in (0, None),
                          denied=state["status"] == "error" and "Permission denied" in told,
                          seconds=round((state["time"]["end"] - state["time"]["start"]) / 1000, 1) if state.get("time", {}).get("end") else None))
    return found


def outside(call):
    if call["tool"] == "Bash" and call["worked"] and call["input"].get("workdir"):
        if pilot.outside(dict(call, tool="Read", input=dict(path=pilot.local(dict(path=call["input"]["workdir"]), "/none")["path"]))):
            return True
    return pilot.outside(call)


def edits(call):
    if call["tool"] in ("Edit", "Write"):
        return call["worked"] and bool(reading.inside(call["input"].get("file_path", "").replace("\\", "/")))
    return call["tool"] == "Bash" and reading.shell_edit(call["input"].get("command", ""))


def measure(folder, workspace):
    """Everything the event stream tells about one session. Output includes reasoning, input includes the cache."""
    folder, workspace = Path(folder).resolve(), Path(workspace).resolve()
    events = parse((folder / "events.jsonl").read_text(encoding="utf-8"))
    path = folder / "account.json"
    told = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    requests = order(events)
    finished = {event["part"]["messageID"]: event["part"] for event in events if event["type"] == "step_finish"}
    # The client can leave before it has written its last event. Its own record then has that request.
    missed = {step["id"]: dict(reason=step["finish"], tokens=step["tokens"]) for step in (told or {}).get("steps", ())
              if step["id"] not in finished and step["finish"] and step["tokens"]}
    for name in missed:
        requests.setdefault(name, len(requests) + 1)
    steps = [(finished | missed)[name] for name in requests if name in finished or name in missed]
    errors = [event.get("error") or {} for event in events if event["type"] == "error"]
    made = calls(events, workspace)
    sizes = [s["tokens"]["input"] + s["tokens"]["cache"]["read"] + s["tokens"]["cache"]["write"] for s in steps]
    before = min((call["request"] for call in made if edits(call)), default=None)
    before = None if before is None else before - 1
    early = [call for call in made if before is None or call["request"] <= before]
    letters = Counter()
    for call in early:
        letters[pilot_steps.kind(call)] += call["characters"]
    row = dict(input_tokens=sum(sizes), cached_input_tokens=sum(s["tokens"]["cache"]["read"] for s in steps),
               cache_write_input_tokens=sum(s["tokens"]["cache"]["write"] for s in steps),
               output_tokens=sum(s["tokens"]["output"] + s["tokens"]["reasoning"] for s in steps),
               reasoning_tokens=sum(s["tokens"]["reasoning"] for s in steps), dollars=sum(s.get("cost") or 0 for s in steps),
               requests=len(requests), requests_from_record=len(missed), requests_before_edit=before, context_first=sizes[0] if sizes else None,
               context_at_edit=sizes[before] if before is not None and before < len(sizes) else None,
               context_last=sizes[-1] if sizes else None)
    # A session that was cut, refused by the service or stopped at the output limit has no last request with the reason "stop".
    row["complete"] = bool(steps) and steps[-1]["reason"] == "stop" and not errors and len(steps) == row["requests"]
    row["errors"] = [f"{error.get('type')}: {error.get('message')}"[:300] for error in errors]
    model = (told or {}).get("model")
    row["model"] = json.loads(model) if isinstance(model, str) and model.startswith("{") else model
    row["client"] = (told or {}).get("client")
    row["account_agrees"] = told and [told[n] for n in ("input", "cache_read", "cache_write", "output", "reasoning")] == [
        row["input_tokens"] - row["cached_input_tokens"] - row["cache_write_input_tokens"], row["cached_input_tokens"],
        row["cache_write_input_tokens"], row["output_tokens"] - row["reasoning_tokens"], row["reasoning_tokens"]]
    row["characters_before_edit"] = {kind: letters[kind] for kind in KINDS} | {k: n for k, n in letters.items() if k not in KINDS}
    row["refused"] = sum(not call["worked"] for call in made)
    row["denied"] = sum(call["denied"] for call in made)
    row["outside"] = [call["input"] for call in made if outside(call)]
    row["shell"] = [dict(command=call["input"].get("command", "")[:200], seconds=call["seconds"]) for call in made if call["tool"] == "Bash"]
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--design", default="vertical-slice")
    parser.add_argument("--size", default="small")
    parser.add_argument("--task", default="CAL")
    parser.add_argument("--model", default=MODEL)
    args = parser.parse_args()
    root = args.root.resolve()
    folder = root / args.name
    folder.mkdir(parents=True)
    pilot.install(root)
    pilot.write(folder / "workspace", pilot.sources(args.design, args.size, "HEAD"))
    done = run(folder, folder / "workspace", manifest.prompts()[args.task], pilot.environment(root, folder), pilot.SECONDS, args.model)
    print(json.dumps(done | measure(folder, folder / "workspace") | dict(left_running=pilot.sweep(folder)), indent=1))


if __name__ == "__main__":
    main()
