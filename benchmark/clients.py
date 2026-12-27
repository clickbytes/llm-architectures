"""Print candidate client argument vectors for review. Does not launch a client."""

import argparse
import json
import re

from benchmark.plan import AGENTS


EFFORTS = ("low", "medium", "high")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,199}")


def arguments(agent, model, effort):
    if not isinstance(model, str) or not MODEL_ID.fullmatch(model):
        raise ValueError("supply one explicit model identifier")
    if effort not in EFFORTS:
        raise ValueError("unsupported effort")
    selection = ["--model", model, "--effort", effort]
    if agent == "codex":
        return ["exec", "--ignore-user-config", "--skip-git-repo-check",
                "--sandbox", "danger-full-access", "--json", *selection, "-"]
    if agent == "claude-code":
        return ["--print", "--output-format", "stream-json", "--verbose",
                "--no-session-persistence", "--no-chrome", "--strict-mcp-config",
                "--disable-slash-commands", "--permission-mode", "dontAsk",
                "--tools", "Read,Glob,Grep,Write,Edit,Bash",
                "--allowedTools", "Read,Glob,Grep,Write,Edit,Bash(stockroom-test)", *selection]
    raise ValueError("unknown agent")


# Observed with the real clients against a local stand-in for their provider. No model has confirmed them.
NOTES = {
    "codex": ["Without --ephemeral the session file in the container's home holds one usage record per request.",
              "danger-full-access is safe only inside the isolated trial container, which is the sandbox. "
              "Codex cannot create its own there: every command fails and Codex still exits with status 0."],
    "claude-code": [],
}


def preview(agent, model, effort):
    return {"agent": agent, "arguments": arguments(agent, model, effort), "notes": NOTES[agent],
            "prompt": "stdin", "events": "stdout", "diagnostics": "stderr",
            "status": "unvalidated preview"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=AGENTS)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", choices=EFFORTS, required=True)
    args = parser.parse_args()
    print(json.dumps(preview(args.agent, args.model, args.effort), indent=2))
