"""Try the stockroom command on copies of the reflective service. Needs a published tool."""

import argparse
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1] / "dotnet" / "reflective"
TOOL = None


class CommandTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory(prefix="stockroom-cli-", ignore_cleanup_errors=True)
        self.addCleanup(root.cleanup)
        self.work = Path(root.name) / "service"
        self.build = Path(root.name) / "build"
        shutil.copytree(SERVICE, self.work, ignore=shutil.ignore_patterns("bin", "obj"))

    def run_tool(self, *args, code=0):
        done = subprocess.run(["dotnet", str(TOOL), *args], cwd=self.work, capture_output=True, text=True,
                              encoding="utf-8", env={**os.environ, "STOCKROOM_BUILD": str(self.build)})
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
                     ("request", "New", "POST", "x", "x"), ("request", "New", "POST", "/x", "x", "units:number")):
            with self.subTest(args=args):
                self.run_tool("create", *args, code=1)
                self.assertEqual(self.sources(), before)

    def test_new_request_binds_path_and_body(self):
        self.run_tool("create", "request", "Restock", "post", "/stock/{sku}/restock/{row:long}", "Add units", "quantity:int", "note:string?")
        self.assertEqual(set(self.sources()) - {p.relative_to(SERVICE).as_posix() for p in SERVICE.rglob("*.cs")}, {"Features/Restock.cs"})
        self.assertEqual(self.run_tool("call", 'POST /stock/A12/restock/3 {"quantity":5}', 'POST /stock/A12/restock/3 {"quantity":"5"}',
                                       'POST /stock/A12/restock/x {"quantity":5}').split(), ["501", "400", "404"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path, help="published stockroom.dll")
    args, rest = parser.parse_known_args()
    TOOL = args.tool.resolve(strict=True)
    unittest.main(argv=[__file__, *rest])
