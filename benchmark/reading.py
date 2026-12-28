"""Describe what an agent read before its first edit: how many requests, and how much of each source file.

The step model in NAVIGATION.md rests on invented readers. This takes the same numbers from a
recorded session. A line counts as seen if a tool result sent to the model held it, no matter which tool.
"""

import argparse
import json
import posixpath
import re
import sys
from collections import Counter
from pathlib import Path

from benchmark.run import checked_file
from benchmark.usage import parse

ROOT = "/workspace"
EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
FILE = r"[\"']?([^\s\"'|;&<>()]+\.(?:cs|csproj|json|py))\b"
# Commands that change files in place, and those that name the file they write.
IN_PLACE = re.compile(r"\bsed\b[^|;&\n]*\s(?:-[a-zA-Z]*i|--in-place)|\bperl\b[^|;&\n]*\s-\w*i|\bapply_patch\b"
                      r"|\bgit\s+apply\b(?![^|;&\n]*--(?:check|stat))|\bpatch\s+-|\bwrite_(?:text|bytes)\(|\bopen\([^)\n]*[\"'][wa]\+?[\"']")
TARGET = re.compile(rf"(?:^|[\s\d])>{{1,2}}\s*{FILE}|\btee\s+(?:-a\s+)?{FILE}|\b(?:cp|mv)\s[^|;&\n]*\s{FILE}")


def inside(path):
    """The path below the workspace, or None for a file elsewhere."""
    path = posixpath.normpath(posixpath.join(ROOT, path))
    return posixpath.relpath(path, ROOT) if path.startswith(ROOT + "/") else None


def shell_edit(command):
    return bool(IN_PLACE.search(command) or any(inside(next(filter(None, found))) for found in TARGET.findall(command)))


def flat(content):
    content = content or ""
    return content if isinstance(content, str) else "\n".join(part.get("text", "") for part in content)


def codex_steps(events, session):
    """Each finished request leaves one usage record, followed by the results of its calls."""
    threads = {event.get("thread_id") for event in events if event["type"] == "thread.started"}
    owners = {line["payload"].get("id") for line in session if line["type"] == "session_meta"}
    if threads and threads != owners:
        raise ValueError("the session file belongs to another thread")
    count, edits, printed = 0, [], []
    for line in session:
        payload = line.get("payload") or {}
        item = payload.get("item") or {}
        if line["type"] == "token_usage_record":
            count += 1
        elif payload.get("type") == "item_completed" and item.get("type") == "FileChange":
            if item.get("status") == "completed" and any(map(inside, item.get("changes") or ())):
                edits.append((count, True))
        elif payload.get("type") == "item_completed" and item.get("type") == "CommandExecution":
            if shell_edit(item["command"][-1]):
                edits.append((count, item.get("exit_code") == 0))
        elif payload.get("type") in ("custom_tool_call_output", "function_call_output"):
            printed.append((count, flat(payload.get("output"))))
    if not count:
        raise ValueError("Codex needs its session file, because the stream does not count requests")
    return count, edits, printed


def claude_steps(events):
    requests, calls, edits, printed = {}, {}, [], []
    for event in events:
        if event["type"] not in ("assistant", "user"):
            continue
        content = event["message"]["content"]
        if event["type"] == "assistant":
            at = requests.setdefault(event["message"]["id"], len(requests) + 1)
        for block in content if isinstance(content, list) else ():
            if block.get("type") == "tool_use":
                calls[block["id"]] = at, block["name"], block["input"]
            elif block.get("type") == "tool_result":
                asked, name, given = calls[block["tool_use_id"]]
                printed.append((asked, flat(block.get("content"))))
                worked = not block.get("is_error", False)
                if name in EDITS and worked and inside(given.get("file_path") or given.get("notebook_path") or ""):
                    edits.append((asked, True))
                elif name == "Bash" and shell_edit(given.get("command", "")):
                    edits.append((asked, worked))
    return len(requests), edits, printed


def lines(text):
    """Lines with a word in them, without indentation and the prefixes of numbered readers and searches."""
    found = (re.sub(r"^(?:[\w./-]+\.(?:cs|csproj|json)[:-])?(?:\d+[\t:|-])?", "", line.strip()).strip() for line in text.splitlines())
    return [line for line in found if re.search(r"\w", line)]


def describe(agent, events, sources, session=(), final=None):
    """Count requests up to the first edit and what was printed before it. Name every reason to doubt the numbers."""
    events = list(events)
    if agent not in ("codex", "claude-code"):
        raise ValueError(agent)
    total, edits, printed = codex_steps(events, list(session)) if agent == "codex" else claude_steps(events)
    edit = min((at for at, _ in edits), default=None)
    doubts = []
    if edit is not None and (edit, True) not in edits:
        doubts.append(f"the first edit is a shell command that failed in request {edit}, perhaps without a change")
    if final is not None and edit is None and final != sources:
        doubts.append("the sources changed, but no edit was recognized")
    before = [line for at, text in printed if edit is None or at < edit for line in lines(text)]
    own = {name: set(lines(text)) for name, text in sources.items()}
    common = Counter(line for found in own.values() for line in found)
    size = sum(len(lines(text)) for text in sources.values())
    shares, seen, lines_that_tell = {}, 0, 0
    for name, found in own.items():
        # A line that several files share does not tell which one was read.
        telling = {line for line in found if common[line] == 1} or found
        met = len(telling.intersection(before))
        seen, lines_that_tell = seen + met, lines_that_tell + len(telling)
        shares[name] = round(met / len(telling), 2) if telling else 0
    # Repeats count again here: 2.0 means that as many source lines were printed as the service has twice.
    times = lambda found: round(sum(line in common for line in found) / size, 2) if size else 0
    return dict(requests=total, requests_before_edit=None if edit is None else edit - 1, doubts=doubts,
                service_seen_before_edit=round(seen / lines_that_tell, 2) if lines_that_tell else 0,
                service_printed_before_edit=times(before), service_printed=times([l for _, text in printed for l in lines(text)]),
                files_read_whole=sorted(name for name, share in shares.items() if share >= .95), share_read=shares)


def project(folder):
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8-sig") for path in sorted(folder.rglob("*.cs"))
            if not {"bin", "obj", "tests"} & set(path.relative_to(folder).parts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agent", choices=["codex", "claude-code"])
    parser.add_argument("sources", type=Path, help="the service as staged, before the session")
    parser.add_argument("--session", type=Path, help="Codex session file")
    parser.add_argument("--final", type=Path, help="the workspace after the session, to notice missed edits")
    args = parser.parse_args()
    session = []
    if args.session:
        checked_file(args.session.absolute())  # The agent could have left a link here.
        session = parse(args.session.read_text(encoding="utf-8"), cut=True)
    print(json.dumps(describe(args.agent, parse(sys.stdin.read(), cut=True), project(args.sources), session,
                              project(args.final) if args.final else None)))


if __name__ == "__main__":
    main()
