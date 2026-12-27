import unittest

from benchmark.reading import describe, lines

SOURCES = {"Api.cs": "class Api\n{\n    int One = 1;\n    int Two = 2;\n}\n", "Db.cs": "class Db\n{\n    int Open;\n}\n",
           "Log.cs": "class Log\n{\n    int Two = 2;\n}\n"}


def ask(key, *calls):
    return dict(type="assistant", message=dict(id=key, content=[
        dict(type="tool_use", id=f"{key}-{i}", name=name, input=given) for i, (name, given) in enumerate(calls)]))


def reply(key, *texts):
    return dict(type="user", message=dict(content=[
        dict(type="tool_result", tool_use_id=f"{key}-{i}", content=text) for i, text in enumerate(texts)]))


def record(kind, **item):
    return dict(type="event_msg", payload=dict(type="item_completed", item=dict(type=kind, **item)))


USED = dict(type="token_usage_record", payload={})
NUMBERED = "1\tclass Api\n2\t{\n3\t    int One = 1;\n4\t    int Two = 2;\n5\t}\n"


class ReadingTests(unittest.TestCase):
    def test_claude_requests_and_files_before_the_first_edit(self):
        events = [ask("a", ("Grep", {})), reply("a", "Db.cs:3:    int Open;"), ask("b", ("Read", {})),
                  reply("b", [dict(type="text", text=NUMBERED)]), ask("c", ("Edit", {})), ask("c", ("Read", {})),
                  reply("c", "done"), ask("d", ("Read", {})), reply("d", SOURCES["Log.cs"])]
        found = describe("claude-code", events, SOURCES)
        self.assertEqual((found["requests"], found["requests_before_edit"], found["files_read_whole"]), (4, 2, ["Api.cs"]))
        # The search printed half of Db.cs. Log.cs shares a line with Api.cs and was read too late.
        self.assertEqual(found["share_read"], {"Api.cs": 1, "Db.cs": .5, "Log.cs": 0})

    def test_codex_requests_come_from_the_session_file(self):
        session = [USED, record("CommandExecution", command=["bash", "-lc", "cat Api.cs Db.cs"],
                                aggregated_output=SOURCES["Api.cs"] + SOURCES["Db.cs"]), USED, record("FileChange"), USED]
        found = describe("codex", [], SOURCES, session)
        self.assertEqual((found["requests"], found["requests_before_edit"], found["files_read_whole"]), (3, 1, ["Api.cs", "Db.cs"]))
        with self.assertRaises(ValueError):
            describe("codex", [], SOURCES)

    def test_shell_commands_can_edit(self):
        for command, edits in (("sed -i s/1/2/ Api.cs", True), ("cat > New.cs <<X", True), ("sed -n 1,5p Api.cs", False),
                               ("rg 'a > b' 2>/dev/null", False), ("printf x | tee Api.cs", True)):
            events = [ask("a", ("Bash", dict(command=command))), reply("a", ""), ask("b", ("Read", {}))]
            with self.subTest(command=command):
                self.assertEqual(describe("claude-code", events, SOURCES)["requests_before_edit"], 0 if edits else None)

    def test_a_session_without_an_edit_counts_everything_read(self):
        found = describe("claude-code", [ask("a", ("Bash", dict(command="cat *.cs"))), reply("a", "".join(SOURCES.values()))], SOURCES)
        self.assertEqual((found["requests_before_edit"], len(found["files_read_whole"])), (None, 3))

    def test_prefixes_of_readers_and_searches_are_dropped(self):
        self.assertEqual(lines("  12\tint a;\nData/Db.cs:7:  int b;\nData/Db.cs-8-  int c;\n}\n"), {"int a;", "int b;", "int c;"})


if __name__ == "__main__":
    unittest.main()
