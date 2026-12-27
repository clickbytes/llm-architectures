"""Try the stockroom command on copies of the services. Needs a published tool.

The ModuleApps candidate is included only if STOCKROOM_RESTORE names a feed with its packages.
"""

import argparse
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SERVICES = Path(__file__).resolve().parents[1] / "dotnet"
SERVICE = SERVICES / "reflective"
TOOL = None


PROBE = '''internal static class Unrelated
{
    const string Both = "Other text";
    static int Unused() => Both.Length;
}

internal static class Probe
{
    const string Both = """
        UPDATE stock SET total=total;
        INSERT INTO history(kind) VALUES('none');
        """;

    static readonly string[] Names =
    [
        "first;",
        "last",
    ];

    [Route("GET", "/probe", "Use every kind of member")]
    static Reply Get()
    {
        var rows = Numbers().ToList();
        rows.RemoveAll(row => Dropped(row));
        IShape shape = new Round();
        return new(200, $"{Both.Length} {Names[0]} {shape.Area()}");
    }

    static IEnumerable<int> Numbers()
    {
        yield return One();
    }

    static int One() => 1;

    static bool Dropped(int row) => row > 1;

    static int Unused() => 7;
}

internal interface IShape { int Area(); }

internal sealed class Round : IShape { public int Area() => 3; }
'''


class CommandTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory(prefix="stockroom-cli-", ignore_cleanup_errors=True)
        self.addCleanup(root.cleanup)
        self.work = Path(root.name) / "service"
        self.build = Path(root.name) / "build"
        self.copy(SERVICE)

    def copy(self, service):
        shutil.rmtree(self.work, ignore_errors=True)
        shutil.copytree(service, self.work, ignore=shutil.ignore_patterns("bin", "obj"))

    def run_tool(self, *args, code=0, **environment):
        done = subprocess.run(["dotnet", str(TOOL), *args], cwd=self.work, capture_output=True, text=True, timeout=120,
                              encoding="utf-8", env={**os.environ, "STOCKROOM_BUILD": str(self.build), **environment})
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout if code == 0 else done.stderr

    def sources(self):
        return {path.relative_to(self.work).as_posix(): path.read_bytes() for path in self.work.rglob("*.cs")}

    def test_map_lists_every_route_and_the_rules_in_order(self):
        text = self.run_tool("map")
        for route in ("GET /stock/{sku}", "GET /history", "POST /reservations ", "/cancel", "/dispatch"):
            self.assertIn(route, text)
        reserve = self.run_tool("map", "reserve")
        self.assertLess(reserve.index("400 Valid"), reserve.index("404 Known"))
        self.assertLess(reserve.index("404 Known"), reserve.index("409 Enough"))
        self.assertIn("internal static class Reserve", self.run_tool("show", "Reserve"))

    def test_new_rule_runs_at_its_place(self):
        order = self.run_tool("create", "rule", "Reserve", "Even", "422", 'only "even" amounts', "input.Quantity % 2 == 0", "--after", "Valid")
        self.assertLess(order.index("400 Valid"), order.index('422 Even: only "even" amounts'))
        self.assertLess(order.index("422 Even"), order.index("404 Known"))
        replies = self.run_tool("call", 'POST /reservations {"sku":"none","quantity":3}',
                                'POST /reservations {"sku":"none","quantity":4}', 'POST /reservations {"sku":"A12","quantity":0}',
                                'POST /reservations X-Ignored:1 {"sku":"A12","quantity":4}', "restart", "GET /history")
        self.assertEqual(replies.splitlines(), ["422", "404", "400", '201 {"id":1}', '200 [{"id":1,"sku":"A12","action":"reserve"}]'])

    def test_rule_for_one_route_spares_the_other(self):
        self.run_tool("create", "rule", "Complete", "Low", "409", "early ones only", "id < 2", "--first", "--for", "Cancel")
        book = 'POST /reservations {"sku":"A12","quantity":1}'
        self.assertEqual(self.run_tool("call", book, book, "POST /reservations/2/cancel", "POST /reservations/2/dispatch",
                                       "POST /reservations/1/cancel").splitlines()[2:], ["409", "204", "204"])

    def test_rejected_changes_leave_the_sources_alone(self):
        before = self.sources()
        for args in (("rule", "Reserve", "Bad", "400", "x", "input.Missing > 0"), ("rule", "Reserve", "Valid", "400", "x", "true"),
                     ("rule", "Reserve", "Bad", "200", "x", "true"), ("rule", "Reserve", "Bad", "400", "x", "true", "--after", "None"),
                     ("rule", "Nothing", "Bad", "400", "x", "true"), ("request", "Reserve", "POST", "/x", "x"),
                     ("request", "New", "POST", "x", "x"), ("request", "New", "POST", "/x", "x", "units:number"),
                     ("request", "New", "GET", "/history", "a second one"),
                     ("request", "New", "GET", "/history/", "x"), ("request", "New", "GET", "/stock/{name}", "x"), ("request", "New", "POST", "/x/{id", "x")):
            with self.subTest(args=args):
                self.run_tool("create", *args, code=1)
                self.assertEqual(self.sources(), before)

    def test_check_starts_the_service(self):
        complete = self.work / "Features/Complete.cs"
        source = complete.read_text(encoding="utf-8")
        complete.write_text(source.replace('"The reservation is active"', '"The reservation is active", For = "Cancell"'), encoding="utf-8")
        self.assertIn("rule guards no route of Complete", self.run_tool("check", code=1))
        complete.write_text(source, encoding="utf-8")
        self.assertEqual(self.run_tool("check"), "ok\n")
        (self.work / "Directory.Build.props").write_text("<Project><broken></Project>", encoding="utf-8")
        self.run_tool("check", code=1)

    def test_simultaneous_changes_are_both_kept(self):
        with ThreadPoolExecutor() as pool:
            for text in pool.map(lambda name: self.run_tool("create", "rule", "Reserve", name, "400", "x", "true"), ("One", "Two")):
                self.assertIn("409 Enough", text)
        source = (self.work / "Features/Reserve.cs").read_text(encoding="utf-8")
        self.assertIn("bool One(", source)
        self.assertIn("bool Two(", source)

    def test_only_one_of_two_equal_requests_is_created(self):
        def create(text):
            try:
                return self.run_tool("create", "request", "Same", "GET", "/same", text)
            except AssertionError as failed:
                return str(failed)
        with ThreadPoolExecutor() as pool:
            answers = list(pool.map(create, ("first", "second")))
        kept = [text for text, answer in zip(("first", "second"), answers) if answer.startswith("Same  Features/Same.cs")]
        self.assertEqual(len(kept), 1, answers)
        self.assertIn(f'"{kept[0]}"', (self.work / "Features/Same.cs").read_text(encoding="utf-8"))

    def test_read_follows_everything_that_the_handler_uses(self):
        (self.work / "Features/Probe.cs").write_text(PROBE, encoding="utf-8")
        text = self.run_tool("read", "GET /probe")
        for part in ("INSERT INTO history", '"last"', "yield return One()", "int One()", "bool Dropped(", "int Area() => 3"):
            self.assertIn(part, text)
        self.assertNotIn("Unused", text)
        self.assertNotIn("Other text", text)
        self.assertEqual(text.count("static Reply Get("), 1)
        self.assertIn("SELECT state FROM reservations", self.run_tool("read", "POST /reservations/{id}/cancel"))

    def test_rule_keeps_the_layout_around_it(self):
        path = self.work / "Features/Ping.cs"
        head = '\ufeffinternal static class Ping\r\n{\r\n    [Route("GET", "/ping", "x")]\r\n    static Reply Get() => new(200);\r\n\r\n'
        first = '    [Rule(400, "first")]\r\n    static bool First() => true;\r\n'
        second = '\r\n    /* why\r\n     * second */\r\n    [Obsolete]\r\n    [Rule(400, "second")]\r\n    static bool Second() => true;\r\n}\r\n'
        path.write_bytes((head + first + second).encode())
        self.run_tool("create", "rule", "Ping", "Bad", "400", "x", "missing", "--after", "First", code=1)
        self.assertEqual(path.read_bytes(), (head + first + second).encode())
        new = '\r\n    [Rule(400, "x")]\r\n    static bool {}() => true;\r\n'
        self.run_tool("create", "rule", "Ping", "Middle", "400", "x", "true", "--after", "First")
        self.assertEqual(path.read_bytes().decode(), head + first + new.format("Middle") + second)
        self.run_tool("create", "rule", "Ping", "Last", "400", "x", "true")
        self.assertEqual(path.read_bytes().decode(), head + first + new.format("Middle") + second[:-3] + new.format("Last") + "}\r\n")

    def test_fields_of_a_request_without_body_come_from_the_query(self):
        self.run_tool("create", "request", "Search", "GET", "/search", "Find units", "sku:string", "least:int")
        self.assertEqual(self.run_tool("call", "GET /search?sku=A12&least=1", "GET /search?sku=A12&least=x", "GET /history",
                                       'POST /reservations Content-Type:text/plain {"sku":"A12","quantity":1}',
                                       Logging__LogLevel__Default="Warning").splitlines(), ["501", "400", "200 []", "415"])

    def test_new_request_binds_path_and_body(self):
        self.run_tool("create", "request", "Restock", "post", "/stock/{sku}/restock/{row:long}", "Add units", "quantity:int", "note:string?")
        self.assertEqual(set(self.sources()) - {p.relative_to(SERVICE).as_posix() for p in SERVICE.rglob("*.cs")}, {"Features/Restock.cs"})
        self.assertEqual(self.run_tool("call", 'POST /stock/A12/restock/3 {"quantity":5}', 'POST /stock/A12/restock/3 {"quantity":"5"}',
                                       'POST /stock/A12/restock/x {"quantity":5}').split(), ["501", "400", "404"])

    def test_route_source_is_complete_and_free_of_other_routes(self):
        designs = ["layered", "vertical-slice", "modular-monolith", "reflective"]
        if os.environ.get("STOCKROOM_RESTORE"):
            designs.append("moduleapps")
        for design in designs:
            with self.subTest(design=design):
                self.copy(SERVICES / design)
                routes = [line for line in self.run_tool("trace").splitlines() if not line.startswith(" ")]
                self.assertEqual(routes, ["startup", "GET /history", "POST /reservations", "POST /reservations/{id:long}/cancel",
                                          "POST /reservations/{id:long}/dispatch", "GET /stock/{sku}"])
                reserve = self.run_tool("read", "post /reservations")
                for text in ("INSERT INTO reservations", "INSERT INTO history", "SqliteConnection Open()", "const string Availability",
                             "record ReservationInput(", "int Quantity);", "record Created(", "IsNullOrWhiteSpace"):
                    self.assertIn(text, reserve)
                for text in ("UPDATE stock", "ORDER BY seq", "CREATE TABLE", "record Movement(", "record Balance("):
                    self.assertNotIn(text, reserve)
                source = "".join(path.read_text(encoding="utf-8") for path in self.work.rglob("*.cs")).splitlines()
                printed = [line for line in reserve.splitlines() if not line.startswith("// ")]
                self.assertLessEqual(set(printed), set(source))
                self.assertRegex(reserve, r"(?m)^// Storage\.cs 5-10, 25-33, 35-39 of \d\d$")
                startup = self.run_tool("read", "startup")
                self.assertIn("CREATE TABLE", startup)
                self.assertNotIn("INSERT INTO reservations", startup)
                dispatch = self.run_tool("read", "POST /reservations/{id:long}/dispatch")
                self.assertIn("UPDATE stock", dispatch)
                self.assertEqual(self.run_tool("read", "POST /reservations/{id}/dispatch"), dispatch)
        self.assertIn("Known: startup, GET /history", self.run_tool("read", "GET /none", code=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path, help="published stockroom.dll")
    args, rest = parser.parse_known_args()
    TOOL = args.tool.resolve(strict=True)
    unittest.main(argv=[__file__, *rest])
