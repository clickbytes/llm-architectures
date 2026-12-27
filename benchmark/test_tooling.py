import argparse
import json
import re
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from benchmark import tooling
from benchmark.context_cost import Counter
from benchmark.scale import session

SERVICE = {
    "Stockroom.csproj": "<Project />\n",
    "Program.cs": "using Warehouse;\nStorage.Initialize();\nvar app = Build();\nInventory.Map(app);\napp.Run();\n",
    "Contracts.cs": ("public sealed record Movement(long Id, string Sku);\n"
                     "public sealed record Reply(int Status)\n{\n    public int Http() => Status;\n}\n"),
    "Storage.cs": ("internal static class Storage\n{\n    internal static SqliteConnection Open()\n    {\n"
                   "        return null;\n    }\n\n    internal static void Initialize()\n    {\n"
                   "        using var db = Open();\n"
                   '        db.Run("CREATE TABLE IF NOT EXISTS history(sku TEXT)");\n    }\n}\n'),
    "Endpoints/Inventory.cs": ('static class Inventory\n{\n    app.MapGet("/history", () => HistoryService.Execute(new '
                               'ListHistory()).Http());\n    app.MapPost("/history/{id:long}/undo", (long id) => '
                               'UndoService.Execute(id));\n}\n'),
    "Models/ListHistory.cs": "public sealed record ListHistory();\n",
    "Services/HistoryService.cs": (
        "static class HistoryService\n{\n    Reply Execute(ListHistory request)\n    {\n"
        '        return new Reply(Storage.Open().Sql("SELECT sku FROM history"));\n    }\n}\n'),
    "Services/UndoService.cs": "static class UndoService\n{\n    // nothing here\n}\n",
    "Handlers/Typed.cs": "class Typed : IHandler<ListHistory>\n{\n    int typed;\n}\n",
}
DECK = """## Common instructions

Offers GET /history and POST /history/{id}/undo.

## L1 - History filter

Support GET /history?sku=A12. Match
exactly.

## K2 - Undoing reason

Allow a reason when undoing. Keep the history.
"""


class CardTests(unittest.TestCase):
    def test_queries_follow_the_text(self):
        deck, common = tooling.cards(DECK)
        self.assertEqual(tooling.queries(deck["L1"], common), {
            "title": "History filter. Support GET /history?sku=A12.", "route": "GET /history",
            "card": "History filter. Support GET /history?sku=A12. Match exactly."})
        # No route in the title or first sentence: the closest route of the common instructions.
        self.assertEqual(tooling.queries(deck["K2"], common)["route"], "POST /history/{id}/undo")

    def test_published_cards(self):
        deck, common = tooling.cards((tooling.ROOT / "benchmark/tasks.md").read_text(encoding="utf-8"))
        self.assertEqual({key: tooling.queries(card, common)["route"] for key, card in deck.items()}, {
            "L1": "GET /history", "L2": "POST /reservations", "K1": "GET /stock/{sku}",
            "K2": "POST /reservations/{id}/cancel", "S1": "POST /reservations", "S2": "POST /reservations/batch"})


class GrowthTests(unittest.TestCase):
    def test_copies_are_distinct_and_share_infrastructure(self):
        for style, copies in product(("shared", "distinct"), (2, 5, 64)):
            grown = tooling.grow(SERVICE, copies, style)
            owners = tooling.types(grown)
            self.assertTrue(all(len(paths) == 1 for paths in owners.values()))
            self.assertEqual(len(tooling.csharp(grown)), 1 + 7 * copies)
            self.assertEqual({p: t for p, t in grown.items() if p in SERVICE and p != "Program.cs"},
                             {p: t for p, t in SERVICE.items() if p != "Program.cs"})
            self.assertEqual(sum(text.count("record Reply") for text in grown.values()), 1)
            self.assertEqual(sum(text.count("SqliteConnection Open") for text in grown.values()), 1)
            self.assertEqual(grown["Program.cs"].count("Storage.Initialize();"), copies)
            self.assertEqual(grown["Program.cs"].count("app.Run();"), 1)
            for text in grown.values():
                self.assertEqual(text.count("{"), text.count("}"))
                self.assertEqual(text.count('"') % 2, 0)

    def test_words(self):
        shared, distinct = (tooling.grow(SERVICE, 2, style) for style in ("shared", "distinct"))
        self.assertIn('"/rooms/history"', shared["Endpoints/RoomInventory.cs"])
        self.assertIn('new Reply(Storage.Open().Sql("SELECT sku FROM room_history"))',
                      shared["Services/RoomHistoryService.cs"])
        self.assertIn("using var db = Storage.Open();", shared["RoomStorage.cs"])
        self.assertIn('"/rooms/journal/{id:long}/undo"', distinct["Endpoints/RoomLedger.cs"])
        added = "".join(text for path, text in distinct.items() if path not in SERVICE)
        self.assertIsNone(re.search("history|stock|sku", added, re.I))

    def test_limits(self):
        self.assertEqual(tooling.grow(SERVICE, 1, "none"), SERVICE)
        self.assertEqual(len(set(tooling.NOUNS)), 63)
        for copies in (0, 65):
            with self.assertRaises(ValueError):
                tooling.grow(SERVICE, copies, "shared")


class ReaderTests(unittest.TestCase):
    def test_guided_reader(self):
        hits, quoted, opened, symbol, written = tooling.guided(SERVICE, "/history")
        self.assertEqual(hits.count("\n"), 2)
        self.assertEqual(hits, quoted)
        self.assertTrue(hits.startswith('Endpoints/Inventory.cs:3:    app.MapGet("/history"'))
        self.assertEqual((symbol, written), ("ListHistory", "/history"))
        self.assertEqual(tooling.guided(SERVICE, "/history/{id}/undo")[4], "/history/{id:long}/undo")
        self.assertEqual(opened, set(tooling.csharp(SERVICE)) - {"Program.cs", "Services/UndoService.cs"})
        self.assertIn("Services/UndoService.cs", tooling.guided(SERVICE, "/history/{id}/undo")[2])
        self.assertEqual(tooling.guided(SERVICE, "/history/batch")[2], opened)
        with self.assertRaises(ValueError):
            tooling.guided(SERVICE, "/missing")

    def test_growth_adds_hits_but_no_files(self):
        base = tooling.guided(SERVICE, "/history")
        for style, lines in (("shared", 8), ("distinct", 2)):
            hits, quoted, opened, *_ = tooling.guided(tooling.grow(SERVICE, 4, style), "/history")
            self.assertEqual((hits.count("\n"), quoted, opened), (lines, base[1], base[2]))

    def test_what_an_output_shows(self):
        copy = tooling.Copy(SERVICE)
        path = "Services/HistoryService.cs"
        text = SERVICE[path]
        for printed in (text, tooling.numbered(text), "header\n```\n" + tooling.numbered(text) + "```\n"):
            full, part = copy.shown(printed)
            self.assertEqual((full, part), ({path}, {path}))
        full, part = copy.shown("5\t" + text.splitlines()[4])
        self.assertEqual((full, part), (set(), {path}))
        self.assertEqual(copy.shown("4\t    {\n"), (set(), set()))

    def test_edited_places(self):
        copy, path = tooling.Copy(SERVICE), "Storage.cs"
        lines = SERVICE[path].splitlines()
        opening = "// Storage.cs\n" + "\n".join(lines[2:6])  # Open() without the class around it
        self.assertEqual(copy.visible(path, opening), {2, 3, 4, 5})
        self.assertEqual(copy.visible(path, tooling.numbered(SERVICE[path])), set(range(13)) - {6})
        self.assertEqual(copy.visible(path, "    {\n    }\n"), set())  # braces occur everywhere
        self.assertEqual(copy.visible(path, lines[2] + "\n" + lines[4]), {2, 4})  # a gap ends a run
        for span, shown in (([4, 5], (True, True)), ([4, 8], (False, False)), ([10, 11], (False, False)),
                            ([3, 3], (True, True)), ([6, 6], (True, False)), ([7, 7], (True, False)),
                            ([2, 2], (True, False)), ([9, 9], (False, False))):
            self.assertEqual(copy.places(opening, {path: [span]}), [(path, *shown)], span)
        self.assertEqual(copy.places("", {path: [[0, 0], [13, 13]]}), [(path, False, False)] * 2)

    def test_joined_commands(self):
        def fake(argv, cwd):
            return f"{cwd}:{' '.join(argv)}\n", int(argv[0] == "bad")
        self.assertEqual(tooling.joined(fake, ["a", "b", "&&", "c"], "x"), ("x:a b\nx:c\n", 0))
        self.assertEqual(tooling.joined(fake, ["bad", "&&", "c"], "x"), ("x:bad\nx:c\n", 1))


class CountingTests(unittest.TestCase):
    def test_meter_accepts_symbols_only(self):
        meter = tooling.Meter(Counter("o200k_base", {b"ab": 0}))
        self.assertEqual(meter("ab\r\nab"), 3)
        self.assertEqual(meter("\u2014"), 3)
        for text in ("\u0142", "\u4e2d", "a\rb"):
            with self.assertRaises(ValueError):
                meter(text)

    def test_commands_keep_quotes_and_braces(self):
        query = 'Add {"items":[{"sku":"A12"}]} {copy} & more.'
        argv = tooling.fill(["{python}", "-c", "import sys; print(sys.argv[1:])", "{copy}", "{query}", "x={symbol}"],
                            {"python": [sys.executable, "-B"]}, copy="C", query=query, symbol="S")
        self.assertEqual(argv[:2], [sys.executable, "-B"])
        self.assertEqual(tooling.run(argv).strip(), repr(["C", query, "x=S"]))
        with self.assertRaises(RuntimeError):
            tooling.run([sys.executable, "-c", "raise SystemExit(3)"])

    def test_rows_with_a_fake_tool(self):
        """The fake prints one numbered file, or a map that takes no query."""
        asked = []

        def fake(argv, cwd):
            asked.append(argv)
            return (tooling.numbered(SERVICE["Handlers/Typed.cs"]), 0) if argv[0] == "show" else ("map", 1)

        with tempfile.TemporaryDirectory() as folder, patch.object(tooling, "index"), \
                patch.object(tooling, "committed", return_value=SERVICE), \
                patch.object(tooling, "cards", return_value=tooling.cards(DECK)):
            edited = Path(folder) / "edited.json"
            edited.write_text(json.dumps({"layered": {
                "L1": {"Handlers/Typed.cs": [[2, 3]], "Services/UndoService.cs": [[2, 3], [3, 3]], "New.cs": []},
                "K2": ["Program.cs"]}}))
            args = argparse.Namespace(work=Path(folder), commit="any", edited=edited, designs=["layered"],
                                      copies=[1, 2], jobs=2)
            tools = {"mine": ["show", "{copy}", "{query}"], "map": ["map", "{copy}"],
                     "path": ["path", "{route}"], "type": ["type", "{symbol}"],
                     "exact": ["exact", "{endpoint}"]}
            rows = list(tooling.card_rows(args, {"length": len}, {"codegraph": ["none"]}, tools, fake))
        first = [r for r in rows if r["copies"] == 1]
        base = next(r for r in first if r["table"] == "baseline" and r["card"] == "L1")
        code = tooling.csharp(SERVICE)
        self.assertEqual((base["all"], base["all_files"]), (sum(map(len, code.values())), len(code)))
        self.assertEqual(base["edited"], len(code["Handlers/Typed.cs"]) + len(code["Services/UndoService.cs"]))
        self.assertEqual((base["edited_files"], base["guided_opens_edited"], base["guided_places"]), (2, 1, 1))
        self.assertEqual(base["guided_complete"], base["guided"] + len(code["Services/UndoService.cs"]))
        answer = next(r for r in first if r.get("tool") == "mine" and (r["card"], r["query"]) == ("L1", "title"))
        self.assertEqual((answer["edited_shown"], answer["edited_files"]), (1, 2))
        self.assertEqual(answer["complete"], answer["printed"] + len(code["Services/UndoService.cs"]))
        self.assertEqual((answer["places"], answer["places_shown"], answer["needed"]), (3, 1, answer["complete"]))
        # A list of names gives no places, and neither does an enlarged copy.
        self.assertFalse(any("places" in r for r in rows if r["copies"] == 2 or r["card"] == "K2"))
        self.assertEqual({argv[1] for argv in asked if argv[0] == "exact"},
                         {"GET /history", "POST /history/{id:long}/undo"})
        self.assertEqual({r["query"] for r in first if r.get("tool") == "mine"}, {"title", "route", "card", "symbol"})
        self.assertEqual(sum(argv[0] == "map" for argv in asked), 3)  # one size, then two styles of the other
        self.assertEqual({argv[1] for argv in asked if argv[0] == "path"}, {"GET /history", "POST /history/{id}/undo"})
        self.assertEqual({argv[1] for argv in asked if argv[0] == "type"}, {"ListHistory", "UndoService"})
        sizes = {(r["tool"], r["query"]): r for r in tooling.size_rows(rows) if r["copies"] == 1}
        self.assertEqual(set(sizes), {("path", "route"), ("type", "symbol"), ("exact", "endpoint")} | {
            ("mine", kind) for kind in ("title", "route", "card", "symbol")})
        self.assertTrue(all(r["cards"] == 2 and r["below_all"] == 2 for r in sizes.values()))
        self.assertEqual((sizes["mine", "route"]["failed"], sizes["path", "route"]["failed"]), (0, 2))

    def test_generated_folders_only(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "copy"
            self.assertTrue(tooling.write_copy(target, {"a/b.cs": "x\n"}))
            self.assertFalse(tooling.write_copy(target, {"a/b.cs": "x\n"}))
            self.assertTrue(tooling.write_copy(target, {"c.cs": "y\n"}))
            self.assertEqual([p.name for p in target.iterdir()], ["c.cs"])
            foreign = Path(folder) / "foreign"
            foreign.mkdir()
            with self.assertRaises(ValueError):
                tooling.write_copy(foreign, {"c.cs": "y\n"})
            self.assertTrue(foreign.is_dir())


class LogTests(unittest.TestCase):
    def test_lost_facts_are_counted(self):
        row, = tooling.compare({"length": len}, "case", "cut", "error CS1 in A.cs", "error CS1", ("CS1", r"A\.cs"))
        self.assertEqual((row["raw"], row["saved"], row["facts"], row["facts_kept"]), (17, 8, 2, 1))
        with self.assertRaises(AssertionError):
            list(tooling.compare({"length": len}, "case", "cut", "raw", "raw", ("absent",)))

    def test_named_logs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for design in tooling.DESIGNS:
                (root / "repaired").mkdir(exist_ok=True)
                (root / f"repaired/{design}.log").write_text("  Restored\n  Stockroom -> app\n")
                (root / f"repaired/probe-{design}-1.log").write_text("info: Microsoft.A[1]\n      x\npassed\n")
            (root / "main").mkdir()
            (root / "main/probe-moduleapps-1.log").write_text("info: Microsoft.A[1]\n      x\nKeyError\n")
            (root / "repaired/stress-lock-layered.log").write_text("fail: Microsoft.B[2]\n      locked\n")
            found = {name: (text, code) for name, text, code, _ in tooling.logs(root, tooling.checks().concise)}
        self.assertEqual(found["publish failed, one synthetic error"], ("  Restored\n" + tooling.COMPILER, 1))
        self.assertEqual(found["test command, probe failed"], ("Public probe: FAILED, exit status 1\nKeyError\n", 1))
        self.assertIn("locked", found["test command, server exception"][0])
        self.assertEqual(found["test command passed"][1], 0)

    def test_synthetic_error_matches_its_facts(self):
        self.assertTrue(all(re.search(fact, tooling.COMPILER) for fact in tooling.BROKEN))


class PriceTests(unittest.TestCase):
    def test_saving_pays_for_exactly_one_request(self):
        for turns, overhead, source, history, guide in product(
                (1, 10, 40), (0, 5000), (0, 1438), ((0, 0), (300, 700)), (0, 32)):
            need = tooling.saving_needed(turns, overhead, source, *history, guide)
            self.assertEqual(session(turns + 1, overhead + guide, source, *history) - turns * need,
                             session(turns, overhead, source, *history))
        self.assertEqual(tooling.saving_needed(20, 5000, 1000), 300)


if __name__ == "__main__":
    unittest.main()
