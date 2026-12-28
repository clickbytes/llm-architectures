"""Send the same requests to every published Stockroom design and report the differences.

Each step has a scope. `contract` covers the five operations stated in the common
instructions of tasks.md, called with a JSON body or without a body. Where that
text admits several statuses, `expect` lists all of them. `outside_contract`
covers other methods, routes, query strings, media types, encodings and size
limits, plus response headers and injected storage failures, because tasks.md
does not mention them. Inventory state is always in the contract scope.

A mismatch is a difference between designs. A deviation is one design departing
from tasks.md or from the response shapes asserted by baseline.py. Property names
are compared exactly. Reservation IDs are replaced by their order of creation.

Exit status: 0 no difference in contract scope, 1 a contract mismatch or a
deviation, 2 wrong usage, 3 no verdict because a request or launch failed.
"""

import argparse
import errno
import hashlib
import json
import os
import re
import select
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from functools import partial
from http.client import HTTPConnection, HTTPException
from itertools import count
from pathlib import Path
from threading import Barrier, BrokenBarrierError, Event
from typing import NamedTuple
from urllib.parse import quote, unquote

from benchmark.baseline import exchange, require_free_port, wait_until_ready
from benchmark.plan import DESIGNS

CONTRACT, OUTSIDE = "contract", "outside_contract"
JSON = {"Content-Type": "application/json"}
SEED = {"A12": 100, "B34": 2}
EXTRA = {"Łódź <1>&'": 5, "📦 +\"x\"": 5}
EMPTY = {"$empty": True}
VOLATILE = {"x-correlation-id"}
IGNORED = {"date", "content-length"}
# The client ran out of ports or buffers. Winsock and POSIX numbers.
EXHAUSTED = {10048, 10055, errno.EADDRINUSE, errno.EADDRNOTAVAIL, errno.ENOBUFS}


class Reply(NamedTuple):
    status: int | None
    headers: dict
    data: bytes


class Step(NamedTuple):
    name: str
    method: str
    path: str
    body: bytes | list | None
    headers: dict
    expect: tuple
    scope: str
    why: str
    label: str
    books: tuple
    shape: bool


class Load(NamedTuple):
    """Repetitions per design. Every round starts from a known inventory."""
    small: tuple = (20, 16, "B34", 1)
    large: tuple = (15, 24, "A12", 7)
    contests: int = 40
    contenders: int = 8
    storms: int = 5
    kills: int = 5
    workers: int = 8
    turns: int = 6


class Infrastructure(Exception):
    """The run cannot give a verdict because a request or a service launch failed."""


class Service:
    """A Stockroom instance on loopback. Subclasses control its lifetime."""

    def __init__(self, port):
        self.port = port
        self.stops = []
        self.idle = []
        self.dying = False

    def connection(self):
        """Reuse an idle connection unless the server has closed it."""
        while self.idle:
            connection = self.idle.pop()
            if not select.select([connection.sock], [], [], 0)[0]:
                return connection
            connection.close()
        return HTTPConnection("127.0.0.1", self.port, timeout=30)

    def send(self, method, path, body=None, headers=None, *, fresh=False):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=30) if fresh else self.connection()
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            data = response.read()
        except (OSError, HTTPException) as error:
            connection.close()
            if self.dying and getattr(error, "winerror", None) not in EXHAUSTED \
                    and getattr(error, "errno", None) not in EXHAUSTED:
                return Reply(None, {}, type(error).__name__.encode())
            raise Infrastructure(
                f"{method} {path[:80]} on port {self.port}: {error!r}, {self.condition()}") from error
        if fresh or connection.sock is None:
            connection.close()
        else:
            self.idle.append(connection)
        fields = defaultdict(list)
        for name, value in response.getheaders():
            fields[name.lower()].append(value)
        return Reply(response.status, {name: ", ".join(values) for name, values in fields.items()}, data)

    def condition(self):
        return "service state unknown"

    def disconnect(self):
        while self.idle:
            self.idle.pop().close()

    def restart(self):
        self.disconnect()
        self.stop()
        self.start()

    def crash(self):
        """Kill the process. Until it is back, lost connections are expected."""
        self.dying = True
        self.kill()

    def recover(self):
        self.disconnect()
        self.start()
        self.dying = False

    def crash_and_recover(self):
        self.crash()
        self.recover()


class PublishedApp(Service):
    def __init__(self, app, directory, port):
        super().__init__(port)
        self.app, self.directory, self.process = app, Path(directory), None

    def start(self):
        environment = {name: value for name, value in os.environ.items()
                       if not name.upper().startswith(("ASPNETCORE_", "MODULEAPPS_", "DOTNET_ENVIRONMENT"))}
        log = self.directory / "service.log"
        with log.open("ab") as output:
            self.process = subprocess.Popen(
                ["dotnet", str(self.app), f"--urls=http://127.0.0.1:{self.port}"], cwd=self.directory,
                env={**environment, "ASPNETCORE_ENVIRONMENT": "Production"}, stdin=subprocess.DEVNULL,
                stdout=output, stderr=output, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        try:
            wait_until_ready(partial(exchange, self.port), self.process)
        except Exception as error:
            tail = log.read_text(encoding="utf-8", errors="replace")[-1000:]
            raise Infrastructure(f"{self.app}: {error!r}\n{tail}") from error

    def stop(self):
        """Ask for a graceful shutdown and record whether the process obeyed."""
        try:
            self.process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
            self.stops.append(f"graceful, exit {self.process.wait(timeout=15)}")
        except (OSError, subprocess.TimeoutExpired) as error:
            self.kill()
            self.stops[-1] = f"graceful stop failed ({type(error).__name__}), killed"

    def kill(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.stops.append("killed")

    def condition(self):
        code = self.process.poll()
        return "service process is running" if code is None else f"service process exited with {code}"

    def execute(self, sql, *rows):
        with closing(sqlite3.connect(self.directory / "stock.db", timeout=10)) as db, db:
            db.executemany(sql, rows) if rows else db.execute(sql)

    def seed(self):
        self.execute("INSERT INTO stock VALUES (?, ?)", *EXTRA.items())

    def fail_writes(self, action):
        self.execute(f"""CREATE TRIGGER injected BEFORE INSERT ON history WHEN NEW.action = '{action}'
            BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")

    def heal(self):
        self.execute("DROP TRIGGER injected")


@contextmanager
def published(app, port, work):
    require_free_port(port)
    with tempfile.TemporaryDirectory(prefix="stockroom-", dir=work, ignore_cleanup_errors=True) as directory:
        manifest = app.with_name("application.json")
        if manifest.is_file():
            shutil.copyfile(manifest, Path(directory) / manifest.name)
        service = PublishedApp(app, directory, port)
        try:
            service.start()
            yield service
        finally:
            if service.process is not None:
                service.kill()


def steps():
    """Return the ordered steps. A step without a method controls the service."""
    plan = []

    def add(name, method, path, body=None, expect=(), why="", *, scope=CONTRACT, headers=None,
            label="", books=(), shape=False):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        if headers is None:
            headers = JSON if body is not None else {}
        expect = (expect,) if isinstance(expect, int) else expect
        plan.append(Step(name, method, path, body, headers, expect, scope, why, label, books, shape))

    def outside(name, method, path, body=None, why="", **options):
        add(name, method, path, body, (), why, scope=OUTSIDE, **options)

    def control(name, action, argument=""):
        add(name, "", action, None, (), "Inventory must match the acknowledged operations.", label=argument)

    def reserve(name, body, expect, why, **options):
        add(f"reserve: {name}", "POST", "/reservations", body, expect, why, **options)

    def look(when):
        for sku in SEED:
            add(f"{when}: stock {sku}", "GET", f"/stock/{sku}", None, 200, "Stated operation, known SKU.")
        add(f"{when}: history", "GET", "/history", None, 200, "Stated operation.")

    look("fresh")
    unknown = "Stated operation. Unknown stock returns 404 and SKUs are case-sensitive."
    for name, sku in {
            "lower case": "a12", "missing": "ZZZ", "trailing space": "A12 ", "leading space": " A12",
            "only a space": " ", "non-ASCII": "Łódź", "Cyrillic lookalike": "А12", "emoji": "📦",
            "encoded slash": "A/12", "encoded percent": "A%12", "quote": "A12' OR '1'='1", "long": "x" * 2000}.items():
        add(f"stock: {name}", "GET", "/stock/" + quote(sku, safe=""), None, 404, unknown)
    add("stock: percent-encoded known SKU", "GET", "/stock/%41%31%32", None, 200, "Same SKU after URL decoding.")
    for name, path in {"NUL": "/stock/A12%00", "invalid UTF-8": "/stock/%FF", "bare percent": "/stock/A12%",
                       "query string": "/stock/A12?x=1", "trailing slash": "/stock/A12/", "route case": "/STOCK/A12",
                       "double slash": "/stock//A12", "no SKU": "/stock", "empty SKU": "/stock/"}.items():
        outside(f"stock: {name}", "GET", path, None, "tasks.md states only /stock/{sku} with a decodable SKU.")
    outside("history: unknown query", "GET", "/history?sku=A12", None, "Query strings first appear in card L1.")
    outside("history: trailing slash", "GET", "/history/", None, "Route spelling is not stated.")

    malformed = "Stated operation. Malformed input returns 400."
    for name, body in {
            "empty body": b"", "open brace": b"{", "truncated": b'{"sku":"A12","quantity":',
            "trailing comma": b'{"sku":"A12","quantity":1,}', "trailing text": b'{"sku":"A12","quantity":1} x',
            "comment": b'{"sku":"A12",/**/"quantity":1}', "single quotes": b"{'sku':'A12','quantity':1}",
            "invalid UTF-8": b'{"sku":"\xff","quantity":1}', "plain text": b"A12", "null body": b"null",
            "array body": b'[{"sku":"A12","quantity":1}]', "empty array": b"[]", "string body": b'"A12"',
            "number body": b"1", "leading zero": b'{"sku":"A12","quantity":01}',
            "NaN": b'{"sku":"A12","quantity":NaN}'}.items():
        reserve(name, body, 400, malformed, headers=JSON)
    for name, body in {
            "empty object": {}, "missing sku": {"quantity": 1}, "null sku": {"sku": None, "quantity": 1},
            "missing quantity": {"sku": "A12"}, "null quantity": {"sku": "A12", "quantity": None}}.items():
        reserve(name, body, 400, malformed)
    for value in (12, True, ["A12"], {"value": "A12"}):
        reserve(f"sku {json.dumps(value)}", {"sku": value, "quantity": 1}, 400, malformed)
    for value in ("1", "", "x", 1.5, True, False, [1], {"value": 1}, 0, -1, -2**31, -2**31 - 1, -2**63 - 1):
        reserve(f"quantity {json.dumps(value)}", {"sku": "A12", "quantity": value}, 400, malformed)
    blank = "Blank SKUs are malformed or unknown. tasks.md admits 400 and 404."
    for sku in ("", " ", "\t\r\n", "\u00a0", "\u2003"):
        reserve(f"sku {json.dumps(sku)}", {"sku": sku, "quantity": 1}, (400, 404), blank)
    for name, sku in {
            "lower case": "a12", "missing": "ZZZ", "trailing space": "A12 ", "leading space": " A12",
            "non-ASCII": "Łódź", "Cyrillic lookalike": "А12", "full width": "Ａ12", "emoji": "📦", "NUL": "A12\0",
            "zero-width space": "A12\u200b", "quote": "A12'; DROP TABLE stock;--", "long": "x" * 100_000}.items():
        reserve(f"unknown sku, {name}", {"sku": sku, "quantity": 1}, 404, unknown)
    reserve("unknown sku, raw UTF-8", '{"sku":"Łódź","quantity":1}'.encode(), 404, unknown)
    reserve("sku with a lone surrogate", b'{"sku":"\\ud800","quantity":1}', (400, 404), blank)

    short = "Stated operation. Insufficient stock returns 409."
    for sku, quantity in (("B34", 3), ("A12", 101), ("A12", 2**31 - 1)):
        reserve(f"{sku} quantity {quantity}", {"sku": sku, "quantity": quantity}, 409, short)
    wide = "A positive integer above the stock, or malformed if out of range. tasks.md sets no bound."
    for name, quantity in {"2^31": 2**31, "2^63-1": 2**63 - 1, "2^63": 2**63, "2^64+1": 2**64 + 1, "10^40": 10**40}.items():
        reserve(f"A12 quantity {name}", {"sku": "A12", "quantity": quantity}, (400, 409), wide)
    order = "Two stated errors apply. tasks.md sets their priority only for card S2."
    for name, sku, quantity, expect in (
            ("unknown sku and zero", "ZZZ", 0, (400, 404)), ("unknown sku and string", "ZZZ", "1", (400, 404)),
            ("unknown sku and 2^31", "ZZZ", 2**31, (400, 404)), ("unknown sku and 2^31-1", "ZZZ", 2**31 - 1, 404),
            ("null sku and zero", None, 0, 400), ("blank sku and zero", " ", 0, (400, 404)),
            ("short sku and negative", "B34", -3, 400)):
        reserve(f"priority, {name}", {"sku": sku, "quantity": quantity}, expect, order)

    good = {"sku": "A12", "quantity": 1}
    media = "All bodies use JSON. Other or absent media types are not described."
    for name, headers in {
            "no content type": {}, "empty content type": {"Content-Type": ""}, "text/plain": {"Content-Type": "text/plain"},
            "form": {"Content-Type": "application/x-www-form-urlencoded"},
            "vendor JSON": {"Content-Type": "application/vnd.stock+json"},
            "invalid content type": {"Content-Type": "json"}}.items():
        outside(f"reserve: {name}", "POST", "/reservations", good, media, headers=headers, books=("A12", 1))
    outside("reserve: no body and no content type", "POST", "/reservations", None, media)
    outside("reserve: malformed text/plain", "POST", "/reservations", b"{", media, headers={"Content-Type": "text/plain"})
    outside("reserve: UTF-16", "POST", "/reservations", json.dumps(good).encode("utf-16-le"), "Encodings are not described.",
            headers={"Content-Type": "application/json; charset=utf-16"}, books=("A12", 1))
    outside("reserve: byte order mark", "POST", "/reservations", b"\xef\xbb\xbf" + json.dumps(good).encode(),
            "Encodings are not described.", books=("A12", 1))
    outside("reserve: duplicate property", "POST", "/reservations", b'{"sku":"ZZZ","sku":"A12","quantity":1}',
            "JSON leaves duplicate names undefined.", books=("A12", 1))
    outside("reserve: 9 MiB sku", "POST", "/reservations", {"sku": "x" * (9 << 20), "quantity": 1},
            "tasks.md states no size limit. Pilot inputs are small.")

    created = "Stated operation. Creation returns 201 with an id."
    reserve("A12 quantity 6", {"sku": "A12", "quantity": 6}, 201, created, label="first", books=("A12", 6))
    look("after a reservation")
    reserve("reordered properties", {"quantity": 3, "sku": "A12"}, 201, created, label="second", books=("A12", 3))
    reserve("escaped names and spacing", b' {\n"\\u0073ku" : "A1\\u0032", "quantity" : 2 }\n', 201, created,
            label="third", books=("A12", 2))
    reserve("charset parameter", good, 201, created, headers={"Content-Type": "application/json; charset=utf-8"},
            label="fourth", books=("A12", 1))
    reserve("chunked body", [b'{"sku":"A12",', b'"quantity":1}'], 201, created, label="fifth", books=("A12", 1))
    silent = "Stated operation with a JSON body. tasks.md does not say whether this input is malformed."
    reserve("extra field", {**good, "note": "x", "id": 77}, (201, 400), silent, label="extra", books=("A12", 1))
    reserve("extra nested field", {**good, "note": {"a": [1, None]}}, (201, 400), silent, label="nested", books=("A12", 1))
    reserve("upper-case names", {"SKU": "A12", "QUANTITY": 1}, (201, 400), silent, books=("A12", 1))
    reserve("quantity 1.0", good | {"quantity": 1.0}, (201, 400), silent, books=("A12", 1))
    reserve("quantity 1e0", b'{"sku":"A12","quantity":1e0}', (201, 400), silent, books=("A12", 1))
    look("after more reservations")

    done = "Stated operation. Cancellation and dispatch return 204."
    again = "tasks.md states 409 for an already completed reservation."

    def complete(name, label, action, body=None, expect=204, why=done, **options):
        add(f"{action}: {name}", "POST", f"/reservations/{{{label}}}/{action}", body, expect, why, **options)

    complete("empty object", "first", "cancel", {})
    complete("repeated", "first", "cancel", {}, 409, again)
    complete("already cancelled", "first", "dispatch", {}, 409, again)
    complete("empty body as JSON", "second", "dispatch", None, headers=JSON)
    complete("repeated", "second", "dispatch", None, 409, again)
    complete("already dispatched", "second", "cancel", None, 409, again)
    look("after completion")
    complete("no body or content type", "third", "cancel")
    complete("no body or content type", "fourth", "dispatch")
    ignored = "Stated operation with an unexpected body, ignored or malformed. tasks.md admits 204 and 400."
    complete("unexpected field", "fifth", "cancel", {"reason": "damaged"}, (204, 400), ignored)
    complete("malformed JSON", "extra", "cancel", b"{", (204, 400), ignored)
    complete("null body", "nested", "dispatch", b"null", (204, 400), ignored)
    reserve("for a text body", good, 201, created, label="text", books=("A12", 1))
    outside("cancel: text body", "POST", "/reservations/{text}/cancel", b"x", media, headers={"Content-Type": "text/plain"})
    absent = "tasks.md states 404 for an unknown reservation."
    vague = "Unknown id and an unexpected body, ignored or malformed. tasks.md admits 404 and 400."
    odd = "Stated operation, value that is no issued id. Malformed or unknown, so 400 and 404 are admitted."
    for action in ("cancel", "dispatch"):
        for ident in ("999999", str(2**31), str(2**63 - 1)):
            add(f"{action}: id {ident}", "POST", f"/reservations/{ident}/{action}", {}, 404, absent)
        add(f"{action}: unknown id, malformed body", "POST", f"/reservations/999999/{action}", b"{", (404, 400), vague)
        for ident in ("0", "-1", str(2**63), str(-2**63 - 1), "abc", "1.5", "1e0", "0x1", "null", "%20", "%D9%A3"):
            add(f"{action}: id {ident}", "POST", f"/reservations/{ident}/{action}", {}, (400, 404), odd)
        for prefix in ("0", "%20", "+", "%2B"):
            outside(f"{action}: id prefixed with {prefix}", "POST", f"/reservations/{prefix}{{first}}/{action}", {},
                    "Alternative spellings of an issued id are not described.")
    look("after rejected completions")
    reserve("A12 quantity 60", {"sku": "A12", "quantity": 60}, 201, created, label="bulk", books=("A12", 60))
    complete("A12 quantity 60", "bulk", "cancel")

    reserve("all of B34", {"sku": "B34", "quantity": 2}, 201, created, label="all", books=("B34", 2))
    reserve("B34 exhausted", {"sku": "B34", "quantity": 1}, 409, short)
    reserve("B34 exhausted and malformed", {"sku": "B34", "quantity": 0}, 400, order)
    look("B34 exhausted")
    complete("all of B34", "all", "cancel")
    reserve("B34 after cancellation", {"sku": "B34", "quantity": 2}, 201, created, label="last", books=("B34", 2))
    complete("all of B34", "last", "dispatch")
    reserve("B34 after dispatch", {"sku": "B34", "quantity": 1}, 409, short)
    look("B34 dispatched")

    control("add special SKUs to the database", "seed")
    special = "Stated operation on a SKU inserted straight into the disposable database."
    for number, sku in enumerate(EXTRA):
        add(f"stock: seeded {json.dumps(sku)}", "GET", "/stock/" + quote(sku, safe=""), None, 200, special)
        reserve(f"seeded {json.dumps(sku)}", {"sku": sku, "quantity": 2}, 201, special,
                label=f"seeded{number}", books=(sku, 2))
        complete(f"seeded {json.dumps(sku)}", f"seeded{number}", "dispatch", None, 204, special)
        add(f"stock: dispatched {json.dumps(sku)}", "GET", "/stock/" + quote(sku, safe=""), None, 200, special)
    look("special SKUs")

    methods = "tasks.md does not describe other methods on these paths."
    for method, path in (("POST", "/stock/A12"), ("PUT", "/stock/A12"), ("DELETE", "/stock/A12"), ("HEAD", "/stock/A12"),
                         ("OPTIONS", "/stock/A12"), ("POST", "/history"), ("DELETE", "/history"), ("GET", "/reservations"),
                         ("PUT", "/reservations"), ("PATCH", "/reservations"), ("DELETE", "/reservations"),
                         ("GET", "/reservations/{first}"), ("DELETE", "/reservations/{first}"),
                         ("GET", "/reservations/{first}/cancel"), ("PUT", "/reservations/{first}/dispatch"),
                         ("BREW", "/history")):
        outside(f"method: {method} {path}", method, path, None, methods)
    routes = "tasks.md states no such route. Bodies are compared by shape because values vary."
    for path in ("/", "/nothing", "/livez", "/startupz", "/readyz", "/healthz", "/healthz/modules", "/healthz/flows",
                 "/healthz/instances", "/healthz/dashboard", "/openapi/v1.json"):
        outside(f"route: {path}", "GET", path, None, routes, shape=True)

    broken = "Internal failures have no stated response. Inventory must stay unchanged."
    reserve("before failed writes", good, 201, created, label="kept", books=("A12", 1))
    control("make reserve history writes fail", "fail_writes", "reserve")
    outside("failed write: reserve", "POST", "/reservations", good, broken)
    control("restore writes after reserve", "heal")
    for action in ("cancel", "dispatch"):
        control(f"make {action} history writes fail", "fail_writes", action)
        outside(f"failed write: {action}", "POST", f"/reservations/{{kept}}/{action}", {}, broken)
        control(f"restore writes after {action}", "heal")
    complete("still active after failed writes", "kept", "dispatch")
    look("after failed writes")

    for number, (name, action) in enumerate((("graceful restart", "restart"), ("abrupt kill", "crash_and_recover"))):
        for role in ("open", "closed"):
            reserve(f"{role} before {name}", good, 201, created, label=f"{role}{number}", books=("A12", 1))
        complete(f"before {name}", f"closed{number}", "dispatch")
        control(name, action)
        look(f"after {name}")
        complete(f"repeated after {name}", f"closed{number}", "dispatch", {}, 409, again)
        complete(f"contrary after {name}", f"closed{number}", "cancel", {}, 409, again)
        complete(f"open reservation after {name}", f"open{number}", "cancel")
        reserve(f"new after {name}", good, 201, created, books=("A12", 1))
        reserve(f"B34 after {name}", {"sku": "B34", "quantity": 1}, 409, short)
        look(f"operations after {name}")
    return plan


def parse(data):
    """Return the JSON value, or a marked object for an empty or non-JSON body."""
    def unique(pairs):
        return dict(pairs) if len({name for name, _ in pairs}) == len(pairs) else {"$duplicates": [list(p) for p in pairs]}

    def constant(name):
        raise ValueError(name)

    if not data:
        return EMPTY
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=constant)
    except ValueError:
        return {"$text": data.decode("utf-8", errors="backslashreplace")}


def dump(value):
    # Distinguishes 1, 1.0, true and "1", which compare equal or alike in Python.
    return json.dumps(value, sort_keys=True)


def rewrite(value, names=lambda name: name, leaf=lambda name, item: item, name=""):
    if isinstance(value, dict):
        return {names(key): rewrite(item, names, leaf, key) for key, item in value.items()}
    if isinstance(value, list):
        return [rewrite(item, names, leaf, name) for item in value]
    return leaf(name, value)


def fold(value):
    return rewrite(value, str.casefold)


def kinds(value, number=None):
    """Replace values by their types. A measurement is whole by chance, so `number` can name int and float alike."""
    def leaf(name, item):
        return number if number and type(item) in (int, float) else type(item).__name__
    return value if value == EMPTY else rewrite(value, leaf=leaf)


def field(value, name):
    """Read a property in any letter case, so later checks survive a naming difference."""
    return fold(value).get(name) if isinstance(value, dict) else None


def media_type(reply):
    return reply.headers.get("content-type", "").partition(";")[0].strip().lower()


def text(data, limit=400):
    shown = data.decode("utf-8", errors="backslashreplace")
    return shown if len(shown) <= limit else f"{shown[:limit]}... ({len(data)} bytes)"


def observe(service):
    available = {sku: field(parse(service.send("GET", f"/stock/{sku}").data), "available") for sku in SEED}
    moves = parse(service.send("GET", "/history").data)
    return available, [[field(move, name) for name in ("id", "sku", "action")] for move in moves] \
        if isinstance(moves, list) else moves


class Session:
    """Run the sequential steps against one design and predict its inventory."""

    def __init__(self, service):
        self.service = service
        self.paths = defaultdict(lambda: "0")
        self.raw, self.ordinals = [], {}
        self.available, self.history = {**SEED, **EXTRA}, []
        self.booked = {}

    def name_id(self, name, value):
        if name.casefold() == "id" and str(value) in self.ordinals:
            return f"<{type(value).__name__} reservation {self.ordinals[str(value)]}>"
        return value

    def record(self, step, path, reply, body):
        """Apply an acknowledged operation to the predicted inventory."""
        if reply.status == 201 and step.books:
            ident = field(body, "id")
            problems = [f"id {ident!r} was already issued"] if str(ident) in self.ordinals else []
            self.raw.append(ident)
            self.ordinals[str(ident)] = len(self.raw)
            if step.label:
                self.paths[step.label] = str(ident)
            sku, quantity = step.books
            self.booked[len(self.raw)] = step.books
            self.available[sku] -= quantity
            self.history.append([f"<int reservation {len(self.raw)}>", sku, "reserve"])
            return problems
        match = re.fullmatch(r"/reservations/([^/]+)/(cancel|dispatch)", path)
        if reply.status == 204 and step.method == "POST" and match:
            ident, action = unquote(match[1]).strip().lstrip("+0"), match[2]
            if ident not in self.ordinals:
                return [f"{action} accepted for an id that was never issued"]
            sku, quantity = self.booked[self.ordinals[ident]]
            self.available[sku] += quantity if action == "cancel" else 0
            self.history.append([f"<int reservation {self.ordinals[ident]}>", sku, action])
        elif reply.status is not None and reply.status < 300 and step.method not in ("GET", "HEAD", "OPTIONS"):
            return [f"unexpected success {reply.status}"]
        return []

    def predicted(self, step, path, status):
        """Return the body asserted by baseline.py, or None where nothing is stated."""
        if status == 201 and step.books:
            return {"id": f"<int reservation {len(self.raw)}>"}
        if status == 200 and path == "/history":
            return [dict(zip(("id", "sku", "action"), move)) for move in self.history]
        if status == 200 and step.scope == CONTRACT and path.startswith("/stock/"):
            sku = unquote(path.removeprefix("/stock/"))
            return {"sku": sku, "available": self.available.get(sku)}
        return EMPTY if status == 204 else None

    def run(self, step):
        result = {"step": step, "deviations": []}
        if step.method:
            path = step.path.format_map(self.paths)
            reply = self.service.send(step.method, path, step.body, step.headers, fresh=step.scope == OUTSIDE)
            body = parse(reply.data)
            problems = self.record(step, path, reply, body)
            body = rewrite(body, leaf=self.name_id)
            if step.expect and reply.status not in step.expect:
                problems.append(f"status {reply.status}, stated {' or '.join(map(str, step.expect))}")
            elif reply.status >= 500 and step.scope == CONTRACT:
                problems.append(f"status {reply.status}, no internal failure is stated")
            wanted = self.predicted(step, path, reply.status)
            if wanted is not None and dump(wanted) != dump(body):
                problems.append(f"body differs from {dump(wanted)[:200]}")
            result["deviations"] += [(step.scope, problem) for problem in problems]
            result.update(reply=reply, media=media_type(reply), body=kinds(body, "number") if step.shape else body,
                          issued=list(self.raw))
        else:
            getattr(self.service, step.path)(*filter(None, [step.label]))
        if step.method != "GET":
            available, history = observe(self.service)
            if isinstance(history, list):
                history = [[self.name_id("id", move[0]), *move[1:]] for move in history]
            result["state"] = {"available": available, "history": history}
            wanted = {"available": {sku: self.available[sku] for sku in SEED}, "history": self.history}
            if dump(result["state"]) != dump(wanted):
                result["deviations"].append((CONTRACT, f"inventory {dump(available)} and history {dump(history)[-200:]}, "
                                             f"predicted {dump(wanted['available'])} and {dump(self.history)[-200:]}"))
        return result


def volley(pool, calls):
    """Release all requests together and return the replies in input order."""
    ready = Barrier(len(calls), timeout=30)

    def fire(call):
        ready.wait()
        return call()

    try:
        return list(pool.map(fire, calls))
    except BrokenBarrierError as error:
        raise Infrastructure("the host was too slow to start parallel requests together") from error


def shapes(replies):
    return sorted({dump([reply.status, media_type(reply), kinds(parse(reply.data))]) for reply in replies})


def booking(service, sku, quantity):
    return partial(service.send, "POST", "/reservations", json.dumps({"sku": sku, "quantity": quantity}).encode(), JSON)


def completion(service, ident, action):
    return partial(service.send, "POST", f"/reservations/{ident}/{action}", b"{}", JSON)


def created_id(reply):
    return field(parse(reply.data), "id")


def limited_stock(service, pool, rounds, clients, sku, quantity):
    """Parallel reservations take exactly what the stock allows. Cancelling restores it."""
    seen, problems = [], []
    for number in range(rounds):
        available, history = observe(service)
        units = int(available[sku])
        fits = min(clients, units // quantity)
        replies = volley(pool, [booking(service, sku, quantity)] * clients
                         + [partial(service.send, "GET", f"/stock/{sku}")] * 4)
        writes, reads = replies[:clients], replies[clients:]
        seen += writes
        ids = [created_id(reply) for reply in writes if reply.status == 201]
        statuses = Counter(reply.status for reply in writes)
        if statuses != Counter({201: fits, 409: clients - fits}):
            problems.append(f"round {number}: {fits} of {clients} fit, statuses {dict(statuses)}")
        for reply in reads:
            level = field(parse(reply.data), "available")
            if reply.status != 200 or not 0 <= int(level) <= units:
                problems.append(f"round {number}: read {reply.status} with {level!r} of {units}")
        held, moves = observe(service)
        if int(held[sku]) != units - quantity * len(ids) or int(held[sku]) < 0:
            problems.append(f"round {number}: {held[sku]} left of {units} after {len(ids)} reservations of {quantity}")
        if moves[:len(history)] != history or sorted(map(dump, moves[len(history):])) \
                != sorted(dump([ident, sku, "reserve"]) for ident in ids) or len(set(map(str, ids))) != len(ids):
            problems.append(f"round {number}: history does not match {len(ids)} reservations")
        cancelled = [completion(service, ident, "cancel")() for ident in ids]
        if any(reply.status != 204 for reply in cancelled) or observe(service)[0] != available:
            problems.append(f"round {number}: cancellation did not restore {available}")
    return {"rounds": rounds, "requests": len(seen), "statuses": Counter(str(reply.status) for reply in seen),
            "shapes": shapes(seen), "violations": problems}


def contested(service, pool, rounds, contenders):
    """Cancel and dispatch race for one reservation. Exactly one request wins."""
    seen, winners, problems = [], Counter(), []
    for number in range(rounds):
        available, history = observe(service)
        ident = created_id(booking(service, "A12", 1)())
        actions = ["cancel", "dispatch"] * (contenders // 2)
        replies = volley(pool, [completion(service, ident, action) for action in actions])
        seen += replies
        won = [action for action, reply in zip(actions, replies) if reply.status == 204]
        winners.update(won)
        if len(won) != 1 or any(reply.status not in (204, 409) for reply in replies):
            problems.append(f"round {number}: statuses {[reply.status for reply in replies]}")
        held, moves = observe(service)
        taken = 1 if won == ["dispatch"] else 0
        if len(won) == 1 and (int(held["A12"]) != int(available["A12"]) - taken or held["B34"] != available["B34"]
                              or moves != history + [[ident, "A12", "reserve"], [ident, "A12", won[0]]]):
            problems.append(f"round {number}: inventory does not match one {won[0]}")
    return {"rounds": rounds, "requests": len(seen), "statuses": Counter(str(reply.status) for reply in seen),
            "shapes": shapes(seen), "winners": winners, "violations": problems}


def audit(before, after, acknowledged, uncertain):
    """Check inventory after parallel one-unit operations, some without a reply."""
    (available, history), (held, moves) = before, after
    fresh, problems = moves[len(history):], []
    if moves[:len(history)] != history:
        problems.append("earlier history changed")
    found = Counter((str(ident), action) for ident, _, action in fresh)
    if any(times > 1 for times in found.values()):
        problems.append("a movement was recorded twice")
    lost = [move for move in acknowledged if move not in found]
    if lost:
        problems.append(f"{len(lost)} acknowledged operations missing, first {lost[0]}")
    extra = set(found) - set(acknowledged)
    unsure = Counter(uncertain)
    made = [move for move in extra if move[1] == "reserve"]
    if len(made) > unsure[(None, "reserve")] or any(move not in unsure for move in extra if move[1] != "reserve"):
        problems.append(f"unexplained movements {sorted(extra)[:3]}")
    state = {}
    for ident, _, action in fresh:
        if state.get(ident) != (None if action == "reserve" else "reserve"):
            problems.append(f"reservation {ident} went from {state.get(ident)} to {action}")
        state[ident] = action
    for sku in SEED:
        kept = Counter(action for _, name, action in fresh if name == sku)
        expected = int(available[sku]) - kept["reserve"] + kept["cancel"]
        if int(held[sku]) != expected or expected < 0:
            problems.append(f"{sku}: {held[sku]} available, history implies {expected}")
    return problems


def storm(service, pool, workers, turns, delay=None):
    """Mix operations on all workers. With a delay, kill the process under load."""
    before = observe(service)
    acknowledged, uncertain, problems, halt = [], [], [], Event()

    def attempt(call, ident, action, success):
        reply = call()
        if reply.status == success:
            ident = str(created_id(reply)) if action == "reserve" else ident
            acknowledged.append((ident, action))
            return ident
        if reply.status is None:
            if reply.data != b"ConnectionRefusedError":
                uncertain.append((ident, action))
            halt.set()
        elif (reply.status, action) != (409, "reserve"):
            problems.append(f"{action} returned {reply.status} {text(reply.data, 80)}")
        return None

    def work(worker):
        for turn in range(turns) if delay is None else count():
            if halt.is_set():
                return
            sku = "B34" if (worker + turn) % 4 == 0 else "A12"
            ident = attempt(booking(service, sku, 1), None, "reserve", 201)
            if ident is not None:
                spend = sku == "A12" and worker < 2 and turn < 2
                attempt(completion(service, ident, "dispatch" if spend else "cancel"),
                        ident, "dispatch" if spend else "cancel", 204)

    pending = [pool.submit(work, worker) for worker in range(workers)]
    if delay is not None:
        deadline = time.monotonic() + 15
        while len(acknowledged) < workers and time.monotonic() < deadline:
            time.sleep(.005)
        time.sleep(delay)
        service.crash()
        halt.set()
    for result in pending:
        result.result()
    if delay is not None:
        service.recover()
    if not acknowledged:
        problems.append("no operation was acknowledged")
    return len(acknowledged), len(uncertain), problems + audit(before, observe(service), acknowledged, uncertain)


def storms(service, pool, rounds, workers, turns, kill):
    totals, problems = Counter(), []
    for number in range(rounds):
        done, unsure, found = storm(service, pool, workers, turns, .02 + .07 * number if kill else None)
        totals.update(acknowledged=done, without_reply=unsure)
        problems += [f"round {number}: {problem}" for problem in found]
    return {"rounds": rounds, **totals, "violations": problems}


def concurrent(service, load):
    width = max(load.small[1], load.large[1], load.contenders, load.workers) + 4
    results = {}
    with ThreadPoolExecutor(max_workers=width) as pool:
        for name, check, arguments in (
                ("limited stock, small", limited_stock, load.small),
                ("limited stock, large", limited_stock, load.large),
                ("contested completion", contested, (load.contests, load.contenders)),
                ("mixed operations", storms, (load.storms, load.workers, load.turns, False)),
                ("kill under load", storms, (load.kills, load.workers, load.turns, True))):
            started = time.monotonic()
            try:
                results[name] = check(service, pool, *arguments)
            except (TypeError, ValueError, KeyError) as error:
                results[name] = {"violations": [f"unreadable inventory, check aborted: {error!r}"]}
            results[name]["seconds"] = round(time.monotonic() - started, 1)
    return results


def examine(launch, load):
    started = time.monotonic()
    with launch() as service:
        session = Session(service)
        results = [session.run(step) for step in steps()]
        stops = service.stops
    middle = time.monotonic()
    with launch() as service:
        parallel = concurrent(service, load)
    return {"results": results, "raw_ids": session.raw, "stops": stops, "concurrent": parallel,
            "seconds": {"sequence": round(middle - started, 1), "concurrent": round(time.monotonic() - middle, 1)}}


def group(values):
    groups = defaultdict(list)
    for design, value in values.items():
        groups[dump(value)].append(design)
    return groups


def compare_step(results):
    """Return the mismatches between the designs' results for one step."""
    step = next(iter(results.values()))["step"]
    common = {"step": step.name, "why": step.why}
    if step.method:
        body = b"".join(step.body) if isinstance(step.body, list) else step.body or b""
        common["request"] = f"{step.method} {step.path[:120]} {text(body, 120)}".strip()
        views = {name: {"status": item["reply"].status, "media_type": item["media"], "body": item["body"]}
                 for name, item in results.items()}
        if len(group(views)) > 1:
            fields = [key for key in ("status", "media_type", "body")
                      if len(group({name: view[key] for name, view in views.items()})) > 1]
            groups = [{"designs": names, **json.loads(value)} for value, names in group(views).items()]
            for entry in groups:
                entry["raw"] = text(results[entry["designs"][0]]["reply"].data)
                entry["body"] = entry["body"] if len(dump(entry["body"])) <= 2000 else "(see raw)"
            yield {**common, "scope": step.scope, "fields": fields,
                   "only_name_case": len(group({name: fold(view) for name, view in views.items()})) == 1,
                   "groups": groups}
        # Equal JSON with other spelling, such as escapes or property order. Comparable if raw IDs agree.
        texts = group({name: text(item["reply"].data) for name, item in results.items()})
        if len(group(views)) == 1 and len(texts) > 1 and not step.shape \
                and len(group({name: item["issued"] for name, item in results.items()})) == 1:
            yield {**common, "scope": OUTSIDE, "fields": ["body_text"], "only_name_case": False,
                   "groups": [{"designs": names, "raw": json.loads(value)} for value, names in texts.items()]}
    states = {name: item["state"] for name, item in results.items() if "state" in item}
    if len(group(states)) > 1:
        yield {**common, "scope": CONTRACT, "fields": ["inventory"], "only_name_case": False,
               "groups": [{"designs": names, **json.loads(value)} for value, names in group(states).items()]}


def compare_headers(runs):
    """Aggregate header differences per name. Date and Content-Length are skipped."""
    differing, counts = defaultdict(int), defaultdict(lambda: defaultdict(Counter))
    for results in zip(*(run["results"] for run in runs.values())):
        if not results[0]["step"].method:
            continue
        rows = {design: {name: "<present>" if name in VOLATILE else value
                         for name, value in item["reply"].headers.items() if name not in IGNORED}
                for design, item in zip(runs, results)}
        for name in sorted(set().union(*rows.values())):
            values = {design: row.get(name, "<absent>") for design, row in rows.items()}
            if len(set(values.values())) > 1:
                differing[name] += 1
                for design, value in values.items():
                    counts[name][design][value] += 1
    for name, steps_affected in differing.items():
        yield {"step": f"response header {name}", "why": "tasks.md states no response headers.", "scope": OUTSIDE,
               "fields": ["headers"], "only_name_case": False, "steps_affected": steps_affected,
               "groups": [{"designs": names, "values": json.loads(value)}
                          for value, names in group(counts[name]).items()]}


def compare_concurrent(runs):
    for name in next(iter(runs.values()))["concurrent"]:
        views = {design: {key: run["concurrent"][name].get(key) for key in ("statuses", "shapes")}
                 for design, run in runs.items()}
        groups = group(views)
        if len(groups) > 1:
            yield {"step": f"parallel: {name}", "scope": CONTRACT, "fields": [
                       key for key in ("statuses", "shapes")
                       if len(group({design: view[key] for design, view in views.items()})) > 1],
                   "why": "Totals and response shapes of stated operations do not depend on their order.",
                   "only_name_case": len({value.casefold() for value in groups}) == 1,
                   "groups": [{"designs": names, **json.loads(value)} for value, names in groups.items()]}


def check(launchers, load=Load()):
    """Examine all designs at the same time and compare them."""
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(launchers)) as workers:
        pending = {name: workers.submit(examine, launch, load) for name, launch in launchers.items()}
        runs = {name: result.result() for name, result in pending.items()}
    return {"schema": 1, "seconds": round(time.monotonic() - started, 1), "load": load._asdict(), **compare(runs)}


def compare(runs):
    """Report mismatches between runs and each run's deviations from the stated behavior."""
    mismatches = [found for results in zip(*(run["results"] for run in runs.values()))
                  for found in compare_step(dict(zip(runs, results)))]
    mismatches += [*compare_concurrent(runs), *compare_headers(runs)]
    deviations = [{"design": name, "step": item["step"].name, "scope": scope, "deviation": problem}
                  for name, run in runs.items() for item in run["results"] for scope, problem in item["deviations"]]
    deviations += [{"design": name, "step": f"parallel: {title}", "scope": CONTRACT, "deviation": problem}
                   for name, run in runs.items() for title, result in run["concurrent"].items()
                   for problem in result["violations"]]
    designs = {}
    for name, run in runs.items():
        rows = {}
        for item in run["results"]:
            step, row = item["step"], {"scope": item["step"].scope}
            if step.method:
                row.update(status=item["reply"].status, media_type=item["media"], body=text(item["reply"].data))
            if "state" in item:
                row.update(available=item["state"]["available"], movements=len(item["state"]["history"]))
            rows[step.name] = row
        designs[name] = {"seconds": run["seconds"], "stops": run["stops"], "raw_ids": run["raw_ids"],
                         "concurrent": run["concurrent"], "steps": rows}
    contract = [item for item in mismatches if item["scope"] == CONTRACT]
    summary = {
        "steps": len(rows), "contract_steps": sum(row["scope"] == CONTRACT for row in rows.values()),
        "contract_mismatches": len(contract),
        "contract_mismatches_beyond_name_case": sum(not item["only_name_case"] for item in contract),
        "outside_contract_mismatches": len(mismatches) - len(contract),
        "contract_deviations": {name: sum((item["design"], item["scope"]) == (name, CONTRACT) for item in deviations)
                                for name in runs},
    }
    # Excludes raw IDs, timings and unstable values, so equal runs share a signature.
    stable = [summary, deviations, [{**item, "groups": [{key: value for key, value in entry.items() if key != "raw"}
                                                        for entry in item["groups"]]} for item in mismatches],
              [[row.get("status") for row in design["steps"].values()] for design in designs.values()]]
    return {"equivalent": not contract and not any(summary["contract_deviations"].values()), "summary": summary,
            "signature": hashlib.sha256(dump(stable).encode()).hexdigest(),
            "mismatches": mismatches, "deviations": deviations, "designs": designs}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apps", type=Path, required=True, help="directory with <design>/app/Stockroom.dll")
    parser.add_argument("--port", type=int, required=True, help="first of the consecutive free loopback ports, one per design")
    parser.add_argument("--designs", nargs="+", default=DESIGNS, help="directories to compare, by default the pilot designs")
    parser.add_argument("--work", type=Path, help="existing directory for the disposable databases")
    args = parser.parse_args(argv)
    try:
        apps = {name: (args.apps / name / "app" / "Stockroom.dll").resolve(strict=True) for name in args.designs}
        report = check({name: partial(published, app, args.port + offset, args.work)
                        for offset, (name, app) in enumerate(apps.items())})
    except (Infrastructure, OSError, RuntimeError) as error:
        parser.exit(3, f"{parser.prog}: no verdict, infrastructure failure: {error}\n")
    print(json.dumps(report, indent=1))
    return 0 if report["equivalent"] else 1


if __name__ == "__main__":
    sys.exit(main())
