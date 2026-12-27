"""Describe what an agent read before its first edit: how many requests, and how much of each source file.

The step model in NAVIGATION.md rests on invented readers. This takes the same numbers from a
recorded session. A line counts as seen if a tool printed it, no matter which tool.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from benchmark.usage import parse

EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# Commands that change a file. A script that writes files by other means goes unnoticed.
SHELL = re.compile(r"\bsed\s+(?:-\w+\s+)*-\w*i|\bperl\s+-\w*i|>\s*[\"']?[\w./-]+\.(?:cs|csproj|json)\b|\btee\s|\bapply_patch\b|\bgit\s+apply\b")


def steps(agent, events, session=()):
    """Return the number of requests, the request of the first edit or None, and (request, printed text) pairs."""
    count, edit, printed = 0, None, []
    if agent == "codex":
        # Each finished request leaves one usage record, followed by the results of its calls.
        for line in session:
            payload = line.get("payload") or {}
            item = payload.get("item") or {}
            if line["type"] == "token_usage_record":
                count += 1
            elif payload.get("type") == "item_completed" and item.get("type") == "FileChange":
                edit = edit or count
            elif payload.get("type") == "item_completed" and item.get("type") == "CommandExecution":
                if SHELL.search(item["command"][-1]):
                    edit = edit or count
                printed.append((count, item.get("aggregated_output") or ""))
        if not count:
            raise ValueError("Codex needs its session file, because the stream does not count requests")
        return count, edit, printed
    if agent != "claude-code":
        raise ValueError(agent)
    requests, calls = {}, {}
    for event in events:
        if event["type"] not in ("assistant", "user"):
            continue
        content = event["message"]["content"]
        if event["type"] == "assistant":
            at = requests.setdefault(event["message"]["id"], len(requests) + 1)
        for block in content if isinstance(content, list) else ():
            if block.get("type") == "tool_use":
                calls[block["id"]] = at
                if block["name"] in EDITS or block["name"] == "Bash" and SHELL.search(block["input"].get("command", "")):
                    edit = edit or at
            elif block.get("type") == "tool_result":
                text = block.get("content") or ""
                text = text if isinstance(text, str) else "\n".join(part.get("text", "") for part in text)
                printed.append((calls.get(block["tool_use_id"], len(requests)), text))
    return len(requests), edit, printed


def lines(text):
    """Lines with a word in them, without indentation and the prefixes of numbered readers and searches."""
    found = (re.sub(r"^(?:[\w./-]+[:-](?=\d+[:-]))?\d+[\t:|-]", "", line.strip()).strip() for line in text.splitlines())
    return {line for line in found if re.search(r"\w", line)}


def describe(agent, events, sources, session=()):
    """Count requests up to the first edit and the share of each file that was printed before it."""
    total, edit, printed = steps(agent, events, session)
    seen = {line for at, text in printed if edit is None or at < edit for line in lines(text)}
    own = {name: lines(text) for name, text in sources.items()}
    common = Counter(line for found in own.values() for line in found)
    shares = {}
    for name, found in own.items():
        # A line that several files share does not tell which one was read.
        telling = {line for line in found if common[line] == 1} or found
        shares[name] = round(len(telling & seen) / len(telling), 2) if telling else 0
    return dict(requests=total, requests_before_edit=None if edit is None else edit - 1,
                files_read_whole=sorted(name for name, share in shares.items() if share >= .95), share_read=shares)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agent", choices=["codex", "claude-code"])
    parser.add_argument("sources", type=Path, help="the service as staged, before the session")
    parser.add_argument("--session", type=Path, help="Codex session file")
    args = parser.parse_args()
    sources = {path.relative_to(args.sources).as_posix(): path.read_text(encoding="utf-8-sig")
               for path in sorted(args.sources.rglob("*.cs")) if not {"bin", "obj"} & set(path.relative_to(args.sources).parts)}
    session = parse(args.session.read_text(encoding="utf-8"), cut=True) if args.session else []
    print(json.dumps(describe(args.agent, parse(sys.stdin.read(), cut=True), sources, session)))


if __name__ == "__main__":
    main()
