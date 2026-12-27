import unittest

from benchmark.clients import arguments, preview


class ClientTests(unittest.TestCase):
    def test_explicit_selection_and_no_session_resumption(self):
        for agent, switch in (("codex", "--ignore-user-config"), ("claude-code", "--no-session-persistence")):
            plan = preview(agent, "example-model-1", "high")
            args = plan["arguments"]
            self.assertEqual(plan["prompt"], "stdin")
            self.assertIn(switch, args)
            self.assertFalse({"--resume", "resume"} & set(args))
            self.assertEqual(args[args.index("--model") + 1], "example-model-1")
            self.assertEqual(args[args.index("--effort") + 1], "high")

    def test_stream_and_tool_constraints(self):
        codex = arguments("codex", "sample", "medium")
        self.assertIn("--json", codex)
        self.assertEqual(codex[-1], "-")
        self.assertEqual(codex[codex.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(codex[codex.index("-c") + 1], "sandbox_workspace_write.network_access=true")
        # The session file is the client's only record of its request count.
        self.assertNotIn("--ephemeral", codex)
        self.assertEqual(len(preview("codex", "sample", "medium")["unverified"]), 2)
        claude = arguments("claude-code", "sample", "medium")
        self.assertIn("stream-json", claude)
        self.assertIn("--strict-mcp-config", claude)
        allowed = claude[claude.index("--allowedTools") + 1].split(",")
        self.assertIn("Bash(stockroom-test)", allowed)
        self.assertFalse({"Bash", "Agent", "Task", "WebSearch"} & set(allowed))

    def test_invalid_args(self):
        for model in ("", "--resume", "model --continue", "foo\n", None):
            with self.assertRaises(ValueError):
                arguments("codex", model, "high")
        with self.assertRaises(ValueError):
            arguments("unknown", "model", "low")
        with self.assertRaises(ValueError):
            arguments("codex", "model", "unknown")
