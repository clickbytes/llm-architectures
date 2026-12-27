import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from benchmark import pilot, pilot_opencode


def step(message, fresh, cached, output=10, reasoning=5, reason="tool-calls"):
    part = dict(messageID=message, type="step-finish", reason=reason, cost=0,
                tokens=dict(input=fresh, output=output, reasoning=reasoning, cache=dict(read=cached, write=0)))
    return dict(type="step_finish", timestamp=1, part=part)


def call(message, tool, given, output="text", error=None, code=None):
    state = dict(status="error" if error else "completed", input=given, time=dict(start=1000, end=3500))
    state |= dict(error=error) if error else dict(output=output)
    if code is not None:
        state["metadata"] = dict(metadata=dict(exit=code))
    return dict(type="tool_use", timestamp=1, part=dict(messageID=message, type="tool", tool=tool, state=state))


def start(message):
    return dict(type="step_start", timestamp=1, part=dict(messageID=message, type="step-start"))


class Sessions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.workspace = self.folder / "workspace"
        self.workspace.mkdir()

    def measure(self, events, record=None, tail=""):
        text = "".join(json.dumps(event) + "\n" for event in events) + tail
        (self.folder / "events.jsonl").write_text(text, encoding="utf-8")
        (self.folder / "account.json").write_text(json.dumps(record), encoding="utf-8")
        return pilot_opencode.measure(self.folder, self.workspace)

    def record(self, *steps, **sums):
        return dict(client="2.0.18", model='{"id":"free","providerID":"opencode"}', cost=0, steps=list(steps)) | sums

    def test_a_complete_session(self):
        inside = str(self.workspace / "Program.cs")
        row = self.measure([
            start("a"), call("a", "glob", dict(pattern="**/*.cs"), "Program.cs"), call("a", "grep", dict(pattern="stock"), "12345"), step("a", 900, 100),
            start("b"), call("b", "read", dict(path=inside), "1234567"), step("b", 200, 1000),
            start("c"), call("c", "edit", dict(path=inside, oldString="a", newString="b")), step("c", 50, 1200),
            start("d"), call("d", "shell", dict(command="stockroom-test"), "OK", code=0), step("d", 10, 1300),
            start("e"), dict(type="text", timestamp=1, part=dict(messageID="e", text="Done.")), step("e", 5, 1400, reason="stop")],
            self.record(input=1165, output=50, reasoning=25, cache_read=5000, cache_write=0))
        self.assertTrue(row["complete"])
        self.assertTrue(row["account_agrees"])
        self.assertEqual((6165, 5000, 0, 75), (row["input_tokens"], row["cached_input_tokens"], row["cache_write_input_tokens"], row["output_tokens"]))
        self.assertEqual((5, 2, 1000, 1250), (row["requests"], row["requests_before_edit"], row["context_first"], row["context_at_edit"]))
        self.assertEqual(dict(list=10, search=5, read=7, failed=0), row["characters_before_edit"])
        self.assertEqual([dict(command="stockroom-test", seconds=2.5)], row["shell"])
        self.assertEqual(("2.0.18", "free", 0, []), (row["client"], row["model"]["id"], row["refused"], row["outside"]))

    def test_the_last_request_comes_from_the_record_when_the_stream_lost_it(self):
        tokens = dict(input=5, output=3, reasoning=2, cache=dict(read=95, write=0))
        events = [start("a"), step("a", 90, 0), start("b")]
        row = self.measure(events, self.record(dict(id="a", finish="tool-calls", tokens=tokens), dict(id="b", finish="stop", tokens=tokens),
                                               input=95, output=13, reasoning=7, cache_read=95, cache_write=0))
        self.assertEqual((True, True, 2, 1, 190), (row["complete"], row["account_agrees"], row["requests"], row["requests_from_record"],
                                                   row["input_tokens"]))
        self.assertFalse(self.measure(events)["complete"])

    def test_sessions_that_did_not_end_normally(self):
        limit = dict(type="error", timestamp=1, error=dict(type="provider.rate-limit", message="Rate limit exceeded"))
        for events in ([], [start("a"), step("a", 9, 0)], [start("a"), step("a", 9, 0, reason="length")], [start("a"), limit],
                       [start("a"), step("a", 9, 0, reason="stop"), limit]):
            self.assertFalse(self.measure(events)["complete"])
        self.assertEqual(["provider.rate-limit: Rate limit exceeded"], self.measure([start("a"), limit])["errors"])
        self.assertFalse(self.measure([start("a"), step("a", 9, 0)], tail='{"type":"step_fin')["complete"])
        with self.assertRaises(ValueError):
            pilot_opencode.parse('{"type"\n{"type": "text"}\n')

    def test_refused_and_failed_calls(self):
        row = self.measure([call("a", "read", dict(path="../b.txt"), error="Permission denied: external_directory"),
                            call("a", "shell", dict(command="grep x a.txt"), "", code=1), step("a", 9, 0, reason="stop")])
        self.assertEqual((2, 1, []), (row["refused"], row["denied"], row["outside"]))
        self.assertIsNone(row["requests_before_edit"])

    def test_places_outside_the_workspace(self):
        inside, elsewhere = str(self.workspace), str(self.folder / "other")
        row = self.measure([call("a", "read", dict(path=elsewhere)), call("a", "read", dict(path="Program.cs")),
                            call("a", "shell", dict(command="ls", workdir=elsewhere), code=0),
                            call("a", "shell", dict(command=f"cat {inside}/a.cs", workdir=inside), code=0),
                            call("a", "shell", dict(command="ls ../other"), code=0), step("a", 9, 0, reason="stop")])
        self.assertEqual(3, len(row["outside"]))


class Settings(unittest.TestCase):
    def test_nothing_waits_for_an_answer(self):
        made = pilot_opencode.settings(Path("F:/trial/workspace"))
        rules = made["permissions"]
        self.assertEqual(dict(action="*", resource="*", effect="deny"), rules[0])
        self.assertEqual({"allow", "deny"}, {rule["effect"] for rule in rules})
        self.assertEqual({"read", "glob", "grep", "edit", "shell"}, {rule["action"] for rule in rules if rule["effect"] == "allow"})
        self.assertEqual(("disabled", False), (made["share"], made["websearch"]))

    def test_the_client_gets_the_workspace_and_an_empty_home(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            given = dict(PATH="p", PWD="E:/checkout", OLDPWD="x", OPENCODE_CONFIG="y", XDG_CONFIG_HOME="z")
            made = pilot_opencode.isolate(folder, folder / "workspace", given)
        self.assertEqual((str(folder / "workspace"), "p"), (made["PWD"], made["PATH"]))
        self.assertFalse({"OLDPWD", "OPENCODE_CONFIG"} & made.keys())
        for name in ("USERPROFILE", "HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "OPENCODE_DB", "OPENCODE_CONFIG_DIR"):
            self.assertTrue(made[name].startswith(str(folder / "client")), name)

    def test_no_session_in_the_checkout(self):
        with self.assertRaises(ValueError):
            pilot_opencode.run(pilot.ROOT, pilot.ROOT / "benchmark", "", {}, 1)

    def test_a_client_in_another_folder_is_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder).resolve()
            (folder / "workspace").mkdir()
            process = mock.Mock(returncode=1)
            process.poll.return_value = None
            with (mock.patch.object(pilot_opencode, "program", return_value="opencode"),
                  mock.patch.object(pilot_opencode.subprocess, "Popen", return_value=process),
                  mock.patch.object(pilot_opencode, "place", return_value=folder),
                  mock.patch.object(pilot, "stop_tree") as stop):
                done = pilot_opencode.run(folder, folder / "workspace", "x", {}, 60)
        stop.assert_called_once_with(process)
        self.assertEqual("wrong folder", done["stopped"])


if __name__ == "__main__":
    unittest.main()
