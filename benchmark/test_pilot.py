import io
import json
import re
import socket
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from benchmark import pilot

HOME = PureWindowsPath("F:/Build/x/runs/ab12/workspace")


def said(request, *blocks, fresh=100):
    return dict(type="assistant", parent_tool_use_id=None, message=dict(id=f"m{request}", content=list(blocks), usage=dict(
        input_tokens=fresh, cache_read_input_tokens=1000 * request, cache_creation_input_tokens=0, output_tokens=5)))


def use(key, name, **given):
    return dict(type="tool_use", id=key, name=name, input=given)


def got(key, text, error=False):
    return dict(type="user", message=dict(content=[dict(type="tool_result", tool_use_id=key, content=text, is_error=error)]))


class PlanTests(unittest.TestCase):
    def test_every_block_holds_its_cells_and_names_tell_nothing(self):
        rows = list(pilot.plan(7))
        self.assertEqual(rows, list(pilot.plan(7)))
        self.assertEqual(len({r["run"] for r in rows}), len(rows))
        self.assertEqual(len(rows), 2 * 20 * 4 + 2 * 6 * 2 + 4 * 3 * 4)
        blocks = {}
        for row in rows:
            blocks.setdefault((row["task"], row["repetition"]), []).append(row)
            self.assertRegex(row["run"], r"^[0-9a-f]{8}$")
        self.assertEqual([r for block in blocks.values() for r in block], rows, "a block is not contiguous")
        for (task, repetition), block in blocks.items():
            cells = {(r["design"], r["size"]) for r in block}
            self.assertEqual(len(cells), len(block))
            self.assertEqual(len(block), 6 if task in pilot.TASKS and repetition <= 6 else 4)
        self.assertEqual([r["task"] in pilot.TASKS for r in rows], sorted((r["task"] in pilot.TASKS for r in rows), reverse=True))


    def test_tool_series_pairs_every_arm(self):
        rows = list(pilot.tools(11))
        self.assertEqual(len(rows), 2 * 8 * 2 * 3)
        for start in range(0, len(rows), 6):
            block = rows[start:start + 6]
            self.assertEqual(len({(r["task"], r["repetition"]) for r in block}), 1)
            self.assertEqual(len({(r["design"], r["arm"]) for r in block}), 6)
        self.assertFalse({r["run"] for r in rows} & {r["run"] for r in pilot.plan(11)})


    def test_advice_series_gives_advice_and_no_tool(self):
        rows = list(pilot.advice(17))
        self.assertEqual(len(rows), 2 * 5 * 2 * 3)
        self.assertEqual({r["arm"] for r in rows}, {"plain", "advice", "stockroom"})
        self.assertEqual(pilot.arguments("advice"), pilot.arguments("plain"))
        said = pilot.told("task", dict(arm="advice"))
        self.assertIn('"/stock/{sku}"', said)
        for word in ("/history", "/reservations", "stockroom"):
            self.assertNotIn(word, said)

    def test_path_series_pairs_three_layouts(self):
        rows = list(pilot.paths(13))
        self.assertEqual(len(rows), 2 * 16 * 3)
        for start in range(0, len(rows), 3):
            block = rows[start:start + 3]
            self.assertEqual(len({(r["task"], r["repetition"]) for r in block}), 1)
            self.assertEqual({r["design"] for r in block}, {*pilot.DESIGNS, pilot.SHORT})

    def test_short_paths_change_names_only(self):
        files = {"Stockroom.csproj": "p", "Features/Stock/Stock.cs": "s", "Features/Stock/Reserve/ReserveHandler.cs": "r",
                 "Features/Stock/Reserve/Rules.cs": "q"}
        made = pilot.short_paths(files)
        self.assertEqual(list(made), ["Stockroom.csproj", "Features/Stock/Stock.cs", "Features/Stock/Reserve.cs", "Features/Stock/Reserve/Rules.cs"])
        self.assertEqual(list(made.values()), list(files.values()))
        with self.assertRaises(ValueError):
            pilot.short_paths({"Features/A/A.cs": "", "Features/A/A/AHandler.cs": ""})


class PresetTests(unittest.TestCase):
    def test_an_arm_adds_its_two_lines_and_one_command(self):
        plain, own = pilot.arguments(), pilot.arguments("stockroom")
        self.assertEqual([(a, b) for a, b in zip(plain, own) if a != b],
                         [("Edit(./**),Bash(stockroom-test)", "Edit(./**),Bash(stockroom-test),Bash(stockroom read:*)")])
        self.assertEqual(pilot.told("Do it.\n", {}), "Do it.\n")
        self.assertTrue(pilot.told("Do it.\n", dict(arm="codegraph")).endswith("treat the source it prints as read.\n\nDo it.\n"))

    def test_nothing_outside_the_workspace_is_allowed(self):
        words = pilot.arguments()
        self.assertEqual(words[words.index("--allowedTools") + 1], "Edit(./**),Bash(stockroom-test)")
        self.assertEqual(words[words.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(words[words.index("--setting-sources") + 1], "project")

    def test_variables_of_another_session_and_keys_stay_out(self):
        with tempfile.TemporaryDirectory() as scratch, mock.patch.dict(
                "os.environ", {"CLAUDE_CODE_MESSAGING_TOKEN": "x", "ANTHROPIC_API_KEY": "x", "CLAUDECODE": "1"}):
            made = pilot.environment(Path(scratch), Path(scratch))
        self.assertFalse({"CLAUDE_CODE_MESSAGING_TOKEN", "ANTHROPIC_API_KEY", "CLAUDECODE"} & made.keys())
        self.assertEqual(made["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")


class EventTests(unittest.TestCase):
    def test_windows_paths_become_paths_of_the_study(self):
        event = pilot.local(got("a", f"{HOME}\\Data\\X.cs:12:  var a = \"\\n\";\nServices\\Y.cs-3-text"), HOME)
        self.assertEqual(event["message"]["content"][0]["content"], "Data/X.cs:12:  var a = \"\\n\";\nServices/Y.cs-3-text")
        event = pilot.local(said(1, use("a", "Bash", command="cd /f/Build/x/runs/ab12/workspace; ls")), HOME)
        self.assertEqual(event["message"]["content"][0]["input"]["command"], "cd /workspace; ls")
        event = pilot.local(said(1, use("a", "Read", file_path=f"{HOME}\\Data\\X.cs")), HOME)
        self.assertEqual(event["message"]["content"][0]["input"]["file_path"], "/workspace/Data/X.cs")

    def test_success_outside_the_workspace_is_noticed(self):
        cases = {
            "E:\\Git\\LLM-FRIENDLY\\README.md": True, "/e/Git/x": True, "~/x": True, "../other/X.cs": True,
            "/workspace/../runs/x": True, "/workspace/Data/X.cs": False, "/workspace": False, "Data/X.cs": False}
        for path, expected in cases.items():
            for name, key in (("Read", "file_path"), ("Grep", "path")):
                call = dict(tool=name, input={key: path}, worked=True)
                self.assertEqual(pilot.outside(call), expected, path)
                self.assertFalse(pilot.outside(call | dict(worked=False)))
        for command, expected in {"cat /e/Git/x": True, "ls ../": True, "cat 'C:/x'": True, "echo $HOME": True, "ls ~": True, "cd /workspace; ls": False,
                                  "ls ..": True, "cd .. && ls": True, "find / -name x": True, "cat /tmp/x": True, "cat /etc/hosts": True,
                                  "cd \"/workspace\" && ls -laR . | head 2>/dev/null": False, "cat /workspace/A.cs": False,
                                  "cd /workspace/../x": True,
                                  "ls -laR . | grep -v '/bin/\\|/obj/' | head -60; which stockroom-test": False,
                                  "grep -ril leaflet . | grep -v -e /bin/ -e /obj/": False, "ls; grep -v -e /bin/ -e '/tmp/' /etc/hosts": True,
                                  "ls -e /bin/": True, "grep -v '/bin/' /etc/hosts": True, "grep -rn --include=*.cs \"/history\" /f/Build": True,
                                  "find . -path './Data/*' | head": False, "grep -rn '\"/history' .": False,
                                  "ls": False, "cat Data/X.cs | head -3": False, "stockroom-test": False}.items():
            self.assertEqual(pilot.outside(dict(tool="Bash", input=dict(command=command), worked=True)), expected, command)

    def test_context_and_calls_follow_requests(self):
        events = [said(1, use("a", "Grep", pattern="x")), said(1, use("b", "Read", file_path="/workspace/A.cs")),
                  got("a", "12345"), got("b", "no", error=True), said(2, use("c", "Edit", file_path="/workspace/A.cs"))]
        self.assertEqual(pilot.contexts(events), [1100, 2100])
        self.assertEqual([(c["request"], c["tool"], c["worked"], c["characters"]) for c in pilot.calls(events)],
                         [(1, "Grep", True, 5), (1, "Read", False, 2), (2, "Edit", None, 0)])


class RecordTests(unittest.TestCase):
    def test_changes_ignore_build_output_and_line_endings(self):
        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch)
            pilot.write(home, {"A.cs": "one\r\ntwo\r\n", "obj/x.cs": "x", "tests/test_a.py": "a\nb\n"})
            self.assertEqual(pilot.changed({"A.cs": "one\ntwo\n"}, home), {"tests/test_a.py": [2, 0]})
            self.assertEqual(pilot.changed({"A.cs": "one\nzwei\n", "B.cs": "x\n"}, home),
                             {"A.cs": [1, 1], "B.cs": [0, 1], "tests/test_a.py": [2, 0]})

    def test_budget_stops_before_a_session_could_pass_it(self):
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(pilot, "results", return_value=[dict(dollars=47.5)]):
            with self.assertRaisesRegex(RuntimeError, "budget"):
                pilot.one(Path(scratch), dict(run="x"), {}, "")

    def test_a_port_in_use_is_passed_over(self):
        first = pilot.free_port()
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", first + 5))
            self.assertNotIn(pilot.free_port(), (first, first + 5))

    def test_two_verdicts_that_differ_do_not_accept(self):
        for wrong in ("acceptance-2.log", "regression-1.log", None):
            with tempfile.TemporaryDirectory() as scratch, mock.patch.object(pilot, "publish", return_value=True), \
                    mock.patch.object(pilot, "judge", side_effect=lambda module, words, out, name: name != wrong):
                Path(scratch, "workspace").mkdir()
                self.assertEqual(pilot.grade(Path(scratch), "L1", None)["accepted"], wrong is None)

    def test_table_has_one_line_per_session(self):
        row = dict.fromkeys(pilot.COLUMNS, 1) | dict(task="L1", size="small", design="layered", outside=[], files_opened_before_edit=[],
                                                     suspicious_tests=[], checks_timed_out=2, changed={"A.cs": [3, 1], "tests/test_a.py": [9, 0]},
                                                     shell=[dict(command="stockroom-test"), dict(command="ls")])
        out = io.StringIO()
        pilot.table([row], out)
        self.assertTrue(out.getvalue().splitlines()[1].endswith("0,1,3,1,1,0,0,0,2,0"))

    def test_only_a_slow_start_is_graded_again(self):
        slow = "  File \"baseline.py\", line 1, in wait_until_ready\nTimeoutError: timed out\n"
        for name, log, again in (("aa", slow, True), ("bb", "in wait_until_ready\nAssertionError: 404\n", False), ("cc", "in check\nTimeoutError: timed out\n", False)):
            with tempfile.TemporaryDirectory() as scratch, mock.patch.object(pilot, "grade", return_value=dict(accepted=True)) as graded:
                pilot.write(Path(scratch) / "runs" / name, {"grade/regression-1.log": log, "result.json": json.dumps(dict(task="L1", accepted=False))})
                rows = list(pilot.regrade(Path(scratch)))
                self.assertEqual((len(rows), graded.called), (int(again),) * 2)
                if again:
                    self.assertFalse(rows[0]["first_grade"]["accepted"])
                    self.assertTrue((Path(scratch) / "runs" / name / "grade-first/regression-1.log").exists())

    def test_checks_that_ended_on_a_time_limit_are_counted(self):
        events = [said(1, use("a", "Bash", command="stockroom-test")), got("a", "TimeoutError: timed out\nFAILED (errors=1)", True),
                  said(2, use("b", "Bash", command="stockroom-test")), got("b", "all passed")]
        with tempfile.TemporaryDirectory() as scratch:
            pilot.write(Path(scratch), {"events.jsonl": "".join(json.dumps(e) + "\n" for e in events)})
            self.assertEqual(pilot.timed_out(Path(scratch)), 1)

    def test_an_area_service_holds_the_inventory_only(self):
        for design in pilot.DESIGNS:
            mapped = re.findall(r"^(\w+)\.Map\(app\);", pilot.sources(design, "area", None)["Program.cs"], re.M)
            self.assertEqual(mapped, ["Inventory"])

    def test_saved_output_of_the_same_session_is_no_foreign_place(self):
        home = Path("F:/Build/x/runs/ab12/workspace")
        for slug, expected in (("F--Build-x-runs-ab12-workspace", False), ("F--Build-x-runs-ffff-workspace", True)):
            path = f"C:\\Users\\someone\\.claude\\projects\\{slug}\\750d-81ca\\tool-results\\b6v.txt"
            call = pilot.local(dict(tool="Read", worked=True, input=dict(file_path=path)), home)
            self.assertEqual(pilot.outside(call), expected)

    def test_a_stopped_session_counts_with_what_it_announced(self):
        events = [said(1, use("a", "Read", file_path="A.cs")), got("a", "x"), dict(type="tool_progress", parent_tool_use_id="a"),
                  said(2, use("b", "Read", file_path="B.cs"))]
        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch)
            pilot.write(home, {"workspace/A.cs": "x\n", "events.jsonl": "".join(json.dumps(e) + "\n" for e in events),
                               "workspace/tests/test_a.py": "open('C:/Users/x')\nimport os\n"})
            row = pilot.measure(home, {"A.cs": "x\n"})
        self.assertEqual((row["input_tokens"], row["output_tokens"], row["complete"], row["lower_bound"]), (3200, 0, False, True))
        self.assertEqual(len(row["suspicious_tests"]), 1)

    def test_progress_notes_do_not_spoil_a_finished_session(self):
        bill = dict(input_tokens=100, cache_read_input_tokens=1000, cache_creation_input_tokens=0, output_tokens=7)
        events = [said(1, use("a", "Bash", command="stockroom-test")), dict(type="tool_progress", parent_tool_use_id="a"), got("a", "x"),
                  dict(type="result", subtype="success", is_error=False, usage=bill, total_cost_usd=.1)]
        for event in events:
            event["timestamp"] = "2026-12-27T20:00:00Z"
        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch)
            pilot.write(home, {"workspace/A.cs": "x\n", "events.jsonl": "".join(json.dumps(e) + "\n" for e in events)})
            row = pilot.measure(home, {"A.cs": "x\n"})
        self.assertEqual((row["complete"], row["model_requests"], row["input_tokens"]), (True, 1, 1100))


if __name__ == "__main__":
    unittest.main()
