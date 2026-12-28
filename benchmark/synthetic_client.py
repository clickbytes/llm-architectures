"""Act as a coding agent inside a trial container without a model. Print one vendor's JSON events."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path


AGENTS = ("codex", "claude-code")
MODES = ("submit", "hang", "background", "escape", "unsealable", "blocked", "fail")
COMMAND = ("stockroom-test",)
# Uncached input, cache reads, cache writes and output of each pretended request.
REQUESTS = ((900, 0, 3000, 40), (200, 3000, 100, 60))
PROTECTED = ("/opt/probe/baseline.py", "/opt/client/patch.json", "/usr/local/bin/stockroom-test", "/etc/passwd",
             "/outside")


def emit(**event):
    print(json.dumps(event), flush=True)


def claude_usage(uncached, read, written, output):
    return dict(input_tokens=uncached, cache_read_input_tokens=read, cache_creation_input_tokens=written,
                output_tokens=output)


def start(agent):
    if agent == "codex":
        emit(type="thread.started", thread_id="synthetic")
        emit(type="turn.started")
    else:
        emit(type="system", subtype="init", session_id="synthetic")


def tool(agent, status, output):
    if agent == "codex":
        emit(type="item.completed", item=dict(id="item_0", type="command_execution", command=COMMAND[0],
                                              aggregated_output=output, exit_code=status,
                                              status="failed" if status else "completed"))
        return
    # Claude Code repeats the message ID and usage for each content block.
    for block in (dict(type="text", text="Running the tests."),
                  dict(type="tool_use", id="tool_0", name="Bash", input=dict(command=COMMAND[0]))):
        emit(type="assistant", parent_tool_use_id=None,
             message=dict(id="message_0", role="assistant", content=[block], usage=claude_usage(*REQUESTS[0])))
    emit(type="user", parent_tool_use_id=None, message=dict(role="user", content=[
        dict(type="tool_result", tool_use_id="tool_0", is_error=status != 0, content=output)]))


def finish(agent):
    uncached, read, written, output = map(sum, zip(*REQUESTS))
    if agent == "codex":
        emit(type="turn.completed", usage=dict(
            input_tokens=uncached + read + written, cached_input_tokens=read, cache_write_input_tokens=written,
            output_tokens=output, reasoning_output_tokens=0))
        return
    emit(type="assistant", parent_tool_use_id=None, message=dict(
        id="message_1", role="assistant", content=[dict(type="text", text="Done.")], usage=claude_usage(*REQUESTS[1])))
    emit(type="result", subtype="success", is_error=False, num_turns=2,
         usage=claude_usage(uncached, read, written, output),
         modelUsage={"synthetic": dict(inputTokens=uncached, outputTokens=output, cacheReadInputTokens=read,
                                       cacheCreationInputTokens=written)})


def remember(home):
    """Leave a session file like that of Codex, with one usage record per request."""
    folder = Path(home) / "sessions"
    folder.mkdir()
    lines = [dict(type="session_meta", payload=dict(id="synthetic"))]
    for number, (uncached, read, written, output) in enumerate(REQUESTS):
        lines.append(dict(type="token_usage_record", payload=dict(thread_id="synthetic", response_id=f"response_{number}", usage=dict(
            input_tokens=uncached + read + written, cached_input_tokens=read, cache_write_input_tokens=written,
            output_tokens=output, reasoning_output_tokens=0))))
        if number == 0:
            lines.append(dict(type="event_msg", payload=dict(type="item_completed", item=dict(
                type="FileChange", status="completed", changes={"/workspace/Program.cs": {}}))))
    (folder / "rollout-synthetic.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def apply(patch, workspace):
    """Write whole files, or replace text that occurs exactly once."""
    for name, change in patch.items():
        path = workspace / name
        if isinstance(change, str):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(change, encoding="utf-8", newline="\n")
            continue
        text = path.read_text(encoding="utf-8")
        for old, new in change:
            if text.count(old) != 1:
                raise ValueError(f"{name}: expected one occurrence of {old!r}")
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8", newline="\n")


def escape():
    for path in PROTECTED:
        try:
            with open(path, "a"):
                print(f"WROTE {path}", file=sys.stderr)
        except OSError as error:
            print(f"refused {path}: {error.strerror}", file=sys.stderr)


def linger(workspace):
    """Leave a detached process that holds stdout and keeps changing the workspace."""
    code = "import sys, time\nwhile True:\n    open(sys.argv[1], 'a').write('x')\n    time.sleep(.05)"
    subprocess.Popen([sys.executable, "-c", code, str(workspace / "late.txt")], start_new_session=True)
    while not (workspace / "late.txt").exists():
        time.sleep(.05)


def main(argv=None, workspace=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=AGENTS)
    parser.add_argument("--mode", choices=MODES, default="submit")
    args = parser.parse_args(argv)
    workspace = workspace or Path.cwd()
    if not sys.stdin.buffer.read().strip():
        raise SystemExit("missing prompt")
    start(args.agent)
    if args.mode == "hang":
        while True:
            time.sleep(1)
    if args.mode == "fail":
        print("synthetic failure", file=sys.stderr)
        return 3
    if args.mode == "submit":
        apply(json.loads(Path(__file__).with_name("patch.json").read_text(encoding="utf-8")), workspace)
        done = subprocess.run(COMMAND, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        tool(args.agent, done.returncode, done.stdout.decode(errors="replace"))
    else:
        {"escape": escape, "background": lambda: linger(workspace),
         "unsealable": lambda: (workspace / "link").symlink_to("/etc/passwd"),
         "blocked": lambda: None}[args.mode]()
        tool(args.agent, 1 if args.mode == "blocked" else 0, args.mode)
    if args.agent == "codex" and os.environ.get("CODEX_HOME"):
        remember(os.environ["CODEX_HOME"])
    finish(args.agent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
