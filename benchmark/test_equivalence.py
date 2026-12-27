import io
import json
import re
import sqlite3
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Barrier, Lock, Thread
from unittest.mock import Mock, patch
from urllib.parse import unquote, urlsplit

from benchmark import equivalence
from benchmark.equivalence import CONTRACT, OUTSIDE

LIGHT = equivalence.Load(small=(2, 6, "B34", 1), large=(1, 6, "A12", 30), contests=4, contenders=4,
                         storms=1, kills=1, workers=4, turns=2)


class Handler(BaseHTTPRequestHandler):
    """A minimal Stockroom. The server's fault name selects one injected difference."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def __getattr__(self, name):
        if name.startswith("do_"):
            return self.answer
        raise AttributeError(name)

    def content(self):
        if self.headers.get("Transfer-Encoding") != "chunked":
            return self.rfile.read(int(self.headers.get("Content-Length") or 0))
        chunks = []
        while size := int(self.rfile.readline(), 16):
            chunks.append(self.rfile.read(size))
            self.rfile.readline()
        self.rfile.readline()
        return b"".join(chunks)

    def answer(self):
        fake = self.server.fake
        data = self.content()
        if fake.down:
            self.close_connection = True
            return
        status, body = fake.handle(self.command, urlsplit(self.path).path, self.headers.get("Content-Type"), data)
        if fake.down:
            self.close_connection = True
            return
        content = b"" if body is None else json.dumps(body, separators=(",", ":")).encode()
        head = f"HTTP/1.1 {status} X\r\nContent-Length: {len(content)}\r\n"
        if content:
            head += "Content-Type: application/json; charset=utf-8\r\n"
        if fake.fault == "header":
            head += f"X-Correlation-ID: {time.monotonic_ns()}\r\n"
        self.wfile.write(head.encode() + b"\r\n" + (content if self.command != "HEAD" else b""))


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    connections = 0

    def process_request(self, request, client_address):
        self.connections += 1
        super().process_request(request, client_address)


class Fake(equivalence.Service):
    def __init__(self, fault=None, first=1):
        self.fault, self.first, self.lock, self.down, self.failing = fault, first, Lock(), False, None
        self.reset()
        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.fake = self
        super().__init__(self.server.server_port)

    def reset(self):
        self.stock, self.reservations, self.history = dict(equivalence.SEED), {}, []

    def start(self):
        self.down = False

    def kill(self):
        self.down = True
        if self.fault == "amnesia":
            self.reset()

    stop = kill

    def seed(self):
        self.stock.update(equivalence.EXTRA)

    def fail_writes(self, action):
        self.failing = action

    def heal(self):
        self.failing = None

    def handle(self, method, path, media, data):
        if method == "GET" and (match := re.fullmatch("/stock/([^/]+)", path)):
            sku = unquote(match[1])
            if sku not in self.stock:
                return 404, None
            units = self.stock[sku]
            return 200, {"PascalCase": {"Sku": sku, "Available": units}, "renamed": {"sku": sku, "units": units},
                         "string": {"sku": sku, "available": str(units)}}.get(
                             self.fault, {"sku": sku, "available": units})
        if method == "GET" and path == "/history":
            return 200, [{"id": ident, "sku": sku, "action": action} for ident, sku, action in self.history]
        if method == "GET" and path == "/healthz" and self.fault == "route":
            return 200, {"ok": True}
        if method == "POST" and path == "/reservations":
            return self.reserve(media, data)
        if method == "POST" and (match := re.fullmatch("/reservations/([0-9]+)/(cancel|dispatch)", path)):
            return self.complete(int(match[1]), match[2])
        return 404, None

    def reserve(self, media, data):
        if not (media or "").startswith("application/json"):
            return 415, None
        try:
            value = json.loads(data.decode("utf-8"), parse_constant=int)
            sku, quantity = value["sku"], value["quantity"]
        except (ValueError, TypeError, KeyError):
            return 400, None
        if type(sku) is not str or not sku.strip() or type(quantity) is not int or not 0 < quantity < 2**31:
            return 400, None
        if self.fault == "cap" and quantity > 50:
            return 400, None
        if self.fault == "race":
            available = self.stock.get(sku)
            time.sleep(.002)
            return self.book(sku, quantity, available)
        with self.lock:
            return self.book(sku, quantity, self.stock.get(sku))

    def book(self, sku, quantity, available):
        if available is None:
            return 404, None
        if available < quantity:
            return (422 if self.fault == "status" else 409), None
        if self.failing == "reserve":
            return 500, None
        self.stock[sku] = available - quantity
        ident = self.first + len(self.reservations)
        self.reservations[ident] = [sku, quantity, True]
        self.history.append((ident, sku, "reserve"))
        return 201, {"id": ident}

    def complete(self, ident, action):
        with self.lock if self.fault != "double" else nullcontext():
            if ident not in self.reservations:
                return (410 if self.fault == "gone" else 404), None
            sku, quantity, active = self.reservations[ident]
            if not active:
                return 409, None
            if self.fault == "double":
                time.sleep(.002)
            if self.failing == action and self.fault != "rollback":
                return 500, None
            self.reservations[ident][2] = False
            if action == "cancel":
                self.stock[sku] += quantity
            self.history.append((ident, sku, action))
            return (500 if self.failing == action else 204), None


def fake(fault=None, first=1):
    @contextmanager
    def launch():
        service = Fake(fault, first)
        thread = Thread(target=service.server.serve_forever, kwargs={"poll_interval": .01})
        thread.start()
        try:
            yield service
        finally:
            service.disconnect()
            service.server.shutdown()
            service.server.server_close()
            thread.join()
    return launch


class DifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        faults = {"clean": None, "PascalCase": "PascalCase", "renamed": "renamed", "string": "string",
                  "status": "status", "race": "race", "double": "double", "amnesia": "amnesia", "rollback": "rollback",
                  "header": "header", "route": "route", "gone": "gone", "cap": "cap"}
        with ThreadPoolExecutor(4) as pool:
            runs = {name: pool.submit(equivalence.examine, fake(fault), LIGHT) for name, fault in faults.items()}
            runs["offset"] = pool.submit(equivalence.examine, fake(first=1000), LIGHT)
            cls.runs = {name: run.result() for name, run in runs.items()}

    def compared(self, *names):
        report = equivalence.compare({name: self.runs[name] for name in names})
        return report, {item["step"]: item for item in report["mismatches"]}

    def deviating(self, report):
        self.assertEqual(report["summary"]["contract_deviations"]["clean"], 0)
        return {item["step"]: item["deviation"] for item in report["deviations"] if item["scope"] == CONTRACT}

    def test_equal_services_match_even_with_other_identifiers(self):
        report, found = self.compared("clean", "offset")
        self.assertEqual((found, report["deviations"]), ({}, []))
        self.assertTrue(report["equivalent"])
        self.assertEqual(report["designs"]["clean"]["raw_ids"][:3], [1, 2, 3])
        self.assertEqual(report["designs"]["offset"]["raw_ids"][:3], [1000, 1001, 1002])

    def test_property_case_is_reported_and_labelled(self):
        report, found = self.compared("clean", "PascalCase")
        self.assertFalse(report["equivalent"])
        mismatch = found["fresh: stock A12"]
        self.assertEqual((mismatch["scope"], mismatch["fields"], mismatch["only_name_case"]),
                         (CONTRACT, ["body"], True))
        self.assertEqual([entry["raw"] for entry in mismatch["groups"]],
                         ['{"sku":"A12","available":100}', '{"Sku":"A12","Available":100}'])
        self.assertEqual(report["summary"]["contract_mismatches_beyond_name_case"], 0)
        self.assertEqual(set(self.deviating(report)), {step for step, item in found.items() if item["scope"] == CONTRACT})

    def test_renamed_property_is_more_than_a_case_difference(self):
        report, found = self.compared("clean", "renamed")
        self.assertFalse(found["fresh: stock A12"]["only_name_case"])
        self.assertIn("fresh: stock A12", self.deviating(report))

    def test_integer_sent_as_a_string_is_detected(self):
        report, found = self.compared("clean", "string")
        self.assertEqual(found["fresh: stock B34"]["groups"][1]["body"], {"sku": "B34", "available": "2"})
        self.assertFalse(report["equivalent"])

    def test_other_status_is_detected_and_attributed(self):
        report, found = self.compared("clean", "status")
        self.assertEqual(found["reserve: B34 quantity 3"]["fields"], ["status"])
        self.assertEqual(self.deviating(report)["reserve: B34 quantity 3"], "status 422, stated 409")

    def test_defect_shared_by_every_design_is_a_deviation(self):
        for fault, step in (("gone", "cancel: id 999999"), ("cap", "reserve: A12 quantity 60")):
            with self.subTest(fault=fault):
                report = equivalence.compare({name: self.runs[fault] for name in ("left", "right")})
                self.assertFalse(report["equivalent"])
                self.assertIn(step, {item["step"] for item in report["deviations"] if item["scope"] == CONTRACT})

    def test_stalled_parallel_start_gives_no_verdict(self):
        with ThreadPoolExecutor(1) as pool, patch.object(equivalence, "Barrier", lambda size, timeout: Barrier(size, timeout=.05)):
            with self.assertRaises(equivalence.Infrastructure):
                equivalence.volley(pool, [lambda: None] * 2)

    def test_oversell_and_lost_updates_are_detected_only_in_parallel(self):
        report, found = self.compared("clean", "race")
        steps = set(self.deviating(report))
        self.assertTrue(steps & {"parallel: limited stock, small", "parallel: limited stock, large"})
        self.assertTrue(all(step.startswith("parallel: ") for step in steps | set(found)))
        self.assertFalse(report["equivalent"])

    def test_two_winners_of_one_reservation_are_detected(self):
        report, found = self.compared("clean", "double")
        self.assertIn("parallel: contested completion", self.deviating(report))
        self.assertIn("statuses", found["parallel: contested completion"]["fields"])

    def test_state_lost_on_restart_and_kill_is_detected(self):
        report, found = self.compared("clean", "amnesia")
        for step in ("graceful restart", "abrupt kill"):
            self.assertEqual((found[step]["scope"], found[step]["fields"]), (CONTRACT, ["inventory"]))
        self.assertIn("acknowledged operations missing", " ".join(
            item["deviation"] for item in report["deviations"] if item["step"] == "parallel: kill under load"))

    def test_partial_write_is_detected_behind_an_equal_response(self):
        report, found = self.compared("clean", "rollback")
        self.assertEqual(found["failed write: cancel"]["fields"], ["inventory"])
        self.assertEqual(found["failed write: cancel"]["scope"], CONTRACT)
        self.assertFalse(report["equivalent"])

    def test_headers_and_extra_routes_stay_outside_the_contract(self):
        report, found = self.compared("clean", "header", "route")
        self.assertEqual({step for step in found}, {
            "route: /healthz", "response header x-correlation-id", "response header content-type"})
        self.assertEqual({item["scope"] for item in found.values()}, {OUTSIDE})
        self.assertTrue(report["equivalent"])

    def test_signature_depends_on_findings_only(self):
        first, _ = self.compared("clean", "header")
        self.runs["clean"]["seconds"]["sequence"] += 1
        self.assertEqual(first["signature"], self.compared("clean", "header")[0]["signature"])
        self.assertNotEqual(first["signature"], self.compared("clean", "status")[0]["signature"])


class ParsingTests(unittest.TestCase):
    def test_json_types_and_unusual_bodies_stay_distinct(self):
        bodies = (b"1", b"1.0", b'"1"', b"true", b"null", b"", b"{}", b"[]", b"NaN", b'{"a":1}', b'{"A":1}',
                  b'{"a":1,"a":1}')
        self.assertEqual(len({equivalence.dump(equivalence.parse(body)) for body in bodies}), len(bodies))

    def test_a_measurement_may_be_whole_by_chance_but_an_id_may_not(self):
        whole, part = {"cpu": 1875, "ready": True}, {"cpu": 1984.375, "ready": True}
        self.assertNotEqual(equivalence.kinds(whole), equivalence.kinds(part))
        self.assertEqual(equivalence.kinds(whole, "number"), equivalence.kinds(part, "number"))
        self.assertEqual(equivalence.kinds(whole, "number"), {"cpu": "number", "ready": "bool"})

    def test_steps_have_unique_names_reasons_and_known_scopes(self):
        plan = equivalence.steps()
        self.assertEqual(len({step.name for step in plan}), len(plan))
        self.assertTrue(all(step.why and step.scope in (CONTRACT, OUTSIDE) for step in plan))


class AuditTests(unittest.TestCase):
    before = ({"A12": 9, "B34": 2}, [[1, "A12", "reserve"]])

    def audit(self, units, moves, acknowledged=(), uncertain=()):
        after = ({"A12": units, "B34": 2}, self.before[1] + moves)
        return equivalence.audit(self.before, after, acknowledged, uncertain)

    def test_unanswered_operations_may_or_may_not_persist(self):
        move = [2, "A12", "reserve"]
        self.assertEqual(self.audit(8, [move], [("2", "reserve")]), [])
        self.assertEqual(self.audit(8, [move], uncertain=[(None, "reserve")]), [])
        self.assertEqual(self.audit(9, [], uncertain=[(None, "reserve"), ("1", "cancel")]), [])

    def test_inconsistent_inventory_is_reported(self):
        move = [2, "A12", "reserve"]
        for problems, expected in (
                (self.audit(9, [], [("2", "reserve")]), "1 acknowledged operations missing"),
                (self.audit(8, [move]), "unexplained movements"),
                (self.audit(9, [move], [("2", "reserve")]), "history implies 8"),
                (self.audit(9, [move, [2, "A12", "cancel"], [2, "A12", "dispatch"]],
                            [("2", "reserve"), ("2", "cancel"), ("2", "dispatch")]), "from cancel to dispatch")):
            with self.subTest(expected=expected):
                self.assertIn(expected, " ".join(problems))


class ConnectionTests(unittest.TestCase):
    def test_connections_are_reused_unless_the_server_closed_them(self):
        with fake()() as service:
            for _ in range(20):
                self.assertEqual(service.send("GET", "/stock/A12").status, 200)
            self.assertEqual(service.server.connections, 1)
            service.send("GET", "/stock/A12", fresh=True)
            self.assertEqual(service.server.connections, 2)

    def test_socket_error_is_an_infrastructure_failure_unless_a_kill_is_expected(self):
        with fake()() as service:
            service.crash()
            self.assertIsNone(service.send("GET", "/history").status)
            service.dying = False
            with self.assertRaisesRegex(equivalence.Infrastructure, "GET /history"):
                service.send("GET", "/history")
            service.dying = True
            with patch.object(equivalence.HTTPConnection, "request", side_effect=OSError(10048, "ports")):
                with self.assertRaises(equivalence.Infrastructure):
                    service.send("GET", "/history")


class PublishedAppTests(unittest.TestCase):
    def test_injected_failure_aborts_only_the_chosen_action(self):
        with tempfile.TemporaryDirectory() as directory:
            app = equivalence.PublishedApp(Path("Stockroom.dll"), directory, 5300)
            app.execute("CREATE TABLE history(seq INTEGER PRIMARY KEY, id INTEGER, sku TEXT, action TEXT)")
            insert = "INSERT INTO history(id, sku, action) VALUES (?, ?, ?)"
            app.fail_writes("cancel")
            app.execute(insert, (1, "A12", "dispatch"))
            with self.assertRaisesRegex(sqlite3.IntegrityError, "injected failure"):
                app.execute(insert, (1, "A12", "cancel"))
            app.heal()
            app.execute(insert, (2, "A12", "cancel"))
            with closing(sqlite3.connect(Path(directory) / "stock.db")) as db:
                self.assertEqual(db.execute("SELECT id FROM history").fetchall(), [(1,), (2,)])

    def test_unresponsive_process_is_killed_and_recorded(self):
        app = equivalence.PublishedApp(Path("Stockroom.dll"), ".", 5300)
        app.process = Mock()
        app.process.poll.return_value = None
        app.process.wait.side_effect = [0]
        app.stop()
        app.process.wait.side_effect = [subprocess.TimeoutExpired("dotnet", 15), 0]
        app.stop()
        app.process.kill.assert_called_once_with()
        self.assertEqual(app.stops, ["graceful, exit 0", "graceful stop failed (TimeoutExpired), killed"])


class CommandTests(unittest.TestCase):
    def run_main(self, outcome):
        with tempfile.TemporaryDirectory() as root:
            for design in equivalence.DESIGNS:
                (Path(root) / design / "app").mkdir(parents=True)
                (Path(root) / design / "app" / "Stockroom.dll").touch()
            output, errors = io.StringIO(), io.StringIO()
            with patch.object(equivalence, "check", side_effect=[outcome]) as check, \
                    redirect_stdout(output), redirect_stderr(errors):
                try:
                    status = equivalence.main(["--apps", root, "--port", "5300"])
                except SystemExit as stop:
                    status = stop.code
            self.assertEqual(set(check.call_args.args[0]), set(equivalence.DESIGNS))
        return status, output.getvalue(), errors.getvalue()

    def test_exit_status_separates_difference_from_infrastructure_failure(self):
        for equivalent, status in ((True, 0), (False, 1)):
            code, output, _ = self.run_main({"equivalent": equivalent})
            self.assertEqual((code, json.loads(output)), (status, {"equivalent": equivalent}))
        code, output, errors = self.run_main(equivalence.Infrastructure("port 5300"))
        self.assertEqual((code, output), (3, ""))
        self.assertIn("no verdict", errors)
