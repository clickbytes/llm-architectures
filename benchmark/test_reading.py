import unittest

from benchmark.reading import describe, inside, lines, shell_edit

SOURCES = {"Api.cs": "class Api\n{\n    int One = 1;\n    int Two = 2;\n}\n", "Db.cs": "class Db\n{\n    int Open;\n}\n",
           "Log.cs": "class Log\n{\n    int Two = 2;\n}\n"}
NUMBERED = "1\tclass Api\n2\t{\n3\t    int One = 1;\n4\t    int Two = 2;\n5\t}\n"
API = dict(file_path="/workspace/Api.cs")


def ask(key, *calls):
    return dict(type="assistant", message=dict(id=key, content=[
        dict(type="tool_use", id=f"{key}-{i}", name=name, input=given) for i, (name, given) in enumerate(calls)]))


def reply(key, *texts, failed=False):
    return dict(type="user", message=dict(content=[
        dict(type="tool_result", tool_use_id=f"{key}-{i}", content=text, is_error=failed) for i, text in enumerate(texts)]))


def record(kind, **item):
    return dict(type="event_msg", payload=dict(type="item_completed", item=dict(type=kind, **item)))


def shown(text):
    return dict(type="response_item", payload=dict(type="custom_tool_call_output", output=[dict(type="input_text", text=text)]))


USED = dict(type="token_usage_record", payload={})


class ReadingTests(unittest.TestCase):
    def test_claude_requests_and_files_before_the_first_edit(self):
        events = [ask("a", ("Grep", {})), reply("a", "Db.cs:3:    int Open;"), ask("b", ("Read", {})),
                  reply("b", [dict(type="text", text=NUMBERED)]), ask("c", ("Edit", API), ("Read", {})),
                  reply("c", "done", "none"), ask("d", ("Read", {})), reply("d", SOURCES["Log.cs"])]
        found = describe("claude-code", events, SOURCES)
        self.assertEqual((found["requests"], found["requests_before_edit"], found["files_read_whole"], found["doubts"]), (4, 2, ["Api.cs"], []))
        # The search printed half of Db.cs. Log.cs shares a line with Api.cs and was read too late.
        self.assertEqual(found["share_read"], {"Api.cs": 1, "Db.cs": .5, "Log.cs": 0})
        # Of the five lines that belong to one file, Api.cs has two, and one of two in Db.cs was printed.
        self.assertEqual(found["service_seen_before_edit"], .6)
        # Seven lines have a word: four were printed before the edit and two after it.
        self.assertEqual((found["service_printed_before_edit"], found["service_printed"]), (.57, .86))

    def test_reading_twice_counts_twice(self):
        everything = "".join(SOURCES.values())
        found = describe("claude-code", [ask("a", ("Bash", dict(command="cat *.cs"))), reply("a", everything),
                                         ask("b", ("Bash", dict(command="cat *.cs"))), reply("b", everything)], SOURCES)
        self.assertEqual((found["requests_before_edit"], found["service_printed_before_edit"], len(found["files_read_whole"])), (None, 2, 3))

    def test_an_edit_that_changed_no_source_does_not_end_the_reading(self):
        for call, failed in ((("Edit", API), True), (("Write", dict(file_path="/tmp/notes.txt")), False),
                             (("Write", dict(file_path="/workspace/../tmp/a.cs")), False),
                             (("Bash", dict(command="stockroom-test | tee /tmp/base.log")), False)):
            events = [ask("a", call), reply("a", "x", failed=failed), ask("b", ("Read", {})), reply("b", NUMBERED),
                      ask("c", ("Edit", API)), reply("c", "done")]
            with self.subTest(call=call):
                self.assertEqual(describe("claude-code", events, SOURCES)["requests_before_edit"], 2)

    def test_codex_counts_what_the_model_received(self):
        command = ["bash", "-lc", "cat Api.cs Db.cs"]
        session = [dict(type="session_meta", payload=dict(id="t")), USED,
                   record("CommandExecution", command=command, aggregated_output="".join(SOURCES.values()), exit_code=0),
                   shown(SOURCES["Api.cs"] + "[cut]"), record("FileChange", status="failed", changes={"/workspace/Api.cs": {}}), USED,
                   record("FileChange", status="completed", changes={"/workspace/Api.cs": {}}), USED]
        found = describe("codex", [dict(type="thread.started", thread_id="t")], SOURCES, session)
        self.assertEqual((found["requests"], found["requests_before_edit"], found["files_read_whole"]), (3, 1, ["Api.cs"]))
        for events, given in (([], ()), ([dict(type="thread.started", thread_id="other")], session)):
            with self.assertRaises(ValueError):
                describe("codex", events, SOURCES, given)

    def test_shell_commands_that_edit(self):
        for command in ("sed -i s/1/2/ Api.cs", "sed 's/a/b/' -i Api.cs", "sed --in-place s/a/b/ Api.cs", "sed -e s/a/b/ -i Api.cs",
                        "perl -p -i -e s/a/b/ Api.cs", "cat > New.cs <<X", "cat > tests/test_history.py <<X", "printf x | tee Api.cs",
                        "git apply x.diff", "patch -p1 < x.diff", "python3 -c \"open('Api.cs', 'w').write('')\"", "cp /tmp/a.cs Api.cs",
                        "python3 - <<X\nPath('Api.cs').write_text('')\nX", "echo x >> /workspace/Api.cs"):
            with self.subTest(command=command):
                self.assertTrue(shell_edit(command))
        for command in ("sed -n 1,5p Api.cs", "rg 'a > b' 2>/dev/null", "stockroom-test > /tmp/base.json", "stockroom-test | tee /tmp/a.json",
                        "git apply --check x.diff", r"grep -rn List\<Movement\> Data/Rows.cs", "cat Api.cs", "cp Api.cs /tmp/a.cs"):
            with self.subTest(command=command):
                self.assertFalse(shell_edit(command))
        self.assertEqual((inside("Api.cs"), inside("/workspace/a/../Api.cs"), inside("/tmp/Api.cs")), ("Api.cs", "Api.cs", None))

    def test_doubts_are_named(self):
        failed = [ask("a", ("Bash", dict(command="sed -i s/1/2/ Api.cs && stockroom-test"))), reply("a", "", failed=True)]
        self.assertIn("failed in request 1", describe("claude-code", failed, SOURCES)["doubts"][0])
        unseen = [ask("a", ("Bash", dict(command="./fix.sh"))), reply("a", "")]
        self.assertIn("no edit was recognized", describe("claude-code", unseen, SOURCES, final=SOURCES | {"Api.cs": ""})["doubts"][0])
        self.assertEqual(describe("claude-code", unseen, SOURCES, final=dict(SOURCES))["doubts"], [])

    def test_prefixes_of_readers_and_searches_are_dropped(self):
        self.assertEqual(lines("  12\tint a;\nData/Db.cs:7:  int b;\nData/Db.cs-8-  int c;\n./Db.cs:  int d;\n}\n"),
                         ["int a;", "int b;", "int c;", "int d;"])


if __name__ == "__main__":
    unittest.main()
