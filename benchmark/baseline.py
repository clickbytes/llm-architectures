"""Probe a fresh disposable Stockroom instance on loopback."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Barrier


def send(port, path, body, headers=None, *, method=None):
    if method is None:
        method = "GET" if body is None else "POST"
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body)
    conn = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body, {"Content-Type": "application/json", **(headers or {})})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def response_body(status, data):
    return json.loads(data) if data and status < 300 else None


def expect_status(path, actual, expected):
    if actual != expected:
        raise AssertionError(f"{path}: expected {expected}, got {actual}")


def request(port, path, status, body=None, headers=None, *, method=None):
    actual, data = send(port, path, body, headers, method=method)
    expect_status(path, actual, status)
    return response_body(actual, data)


def exchange(port, path, body=None):
    status, data = send(port, path, body)
    return status, response_body(status, data)


def expect(actual, expected):
    if actual != expected:
        raise AssertionError(f"{actual!r} != {expected!r}")


def expect_response(call, path, status, body=None):
    actual, result = call(path, body)
    expect_status(path, actual, status)
    return result


def integer(field, value):
    if type(value) is not int:
        raise AssertionError(f"{field}: expected an integer, got {value!r}")
    return value


def expect_stock(call, sku, units):
    result = expect_response(call, f"/stock/{sku}", 200)
    expect((result["sku"], integer("available", result["available"])), (sku, units))


def history(call):
    movements = expect_response(call, "/history", 200)
    if type(movements) is not list:
        raise AssertionError(f"/history: expected a JSON array, got {movements!r}")
    return [(integer("id", move["id"]), move["sku"], move["action"]) for move in movements]


def race(call, first, second):
    """Release both client requests together and return results in input order."""
    ready = Barrier(2, timeout=5)

    def send(args):
        ready.wait()
        return call(*args)

    with ThreadPoolExecutor(max_workers=2) as workers:
        pending = [workers.submit(send, args) for args in (first, second)]
        return [result.result() for result in pending]


def check(call):
    def reserve(quantity):
        result = expect_response(call, "/reservations", 201, {"sku": "A12", "quantity": quantity})
        return integer("id", result["id"])

    expect_stock(call, "A12", 100)
    expect_stock(call, "B34", 2)
    expect(history(call), [])
    expect_response(call, "/stock/a12", 404)
    expect_response(call, "/reservations", 404, {"sku": "a12", "quantity": 1})
    for quantity in (0, -1, "1", 1.5):
        expect_response(call, "/reservations", 400, {"sku": "A12", "quantity": quantity})
    expect_response(call, "/reservations", 409, {"sku": "B34", "quantity": 3})
    expect_stock(call, "A12", 100)
    expect_stock(call, "B34", 2)
    expect(history(call), [])

    first = reserve(6)
    second = reserve(3)
    if first == second:
        raise AssertionError("Reservation identifiers must differ")
    expect_stock(call, "A12", 91)
    expect_response(call, f"/reservations/{first}/cancel", 204, {})
    expect_stock(call, "A12", 97)
    expect_response(call, f"/reservations/{first}/dispatch", 409, {})
    expect_response(call, f"/reservations/{second}/dispatch", 204, {})
    expect_response(call, f"/reservations/{second}/cancel", 409, {})
    expect_stock(call, "A12", 97)
    expected_history = [(first, "A12", "reserve"), (second, "A12", "reserve"),
                        (first, "A12", "cancel"), (second, "A12", "dispatch")]
    expect(history(call), expected_history)

    reserve_last_stock = ("/reservations", {"sku": "B34", "quantity": 2})
    reservations = race(call, reserve_last_stock, reserve_last_stock)
    expect(sorted(status for status, _ in reservations), [201, 409])
    active = next(integer("id", result["id"]) for status, result in reservations if status == 201)
    expect_stock(call, "B34", 0)
    expected_history.append((active, "B34", "reserve"))

    contested = reserve(50)
    outcomes = race(call, (f"/reservations/{contested}/cancel", {}),
                    (f"/reservations/{contested}/dispatch", {}))
    expect(sorted(status for status, _ in outcomes), [204, 409])
    action = "cancel" if outcomes[0][0] == 204 else "dispatch"
    available = 97 if action == "cancel" else 47
    expect_stock(call, "A12", available)
    expected_history.extend([(contested, "A12", "reserve"), (contested, "A12", action)])
    expect(history(call), expected_history)
    return active, available, expected_history


def check_restart(call, checkpoint):
    active, available, expected_history = checkpoint
    expect_stock(call, "A12", available)
    expect_stock(call, "B34", 0)
    expect(history(call), expected_history)
    for reservation, _, action in expected_history:
        if action in ("cancel", "dispatch"):
            expect_response(call, f"/reservations/{reservation}/{action}", 409, {})
    expect_response(call, f"/reservations/{active}/cancel", 204, {})
    expect_stock(call, "B34", 2)
    expect_stock(call, "A12", available)
    expect(history(call), expected_history + [(active, "B34", "cancel")])


def wait_until_ready(call, process=None):
    # A large service on a busy computer can need longer than the usual 30 seconds.
    deadline = time.monotonic() + float(os.environ.get("STOCKROOM_READY_SECONDS", "30"))
    while True:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"Stockroom exited with status {process.returncode} before becoming ready")
        try:
            expect_response(call, "/stock/A12", 200)
            return
        except (ConnectionRefusedError, AssertionError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(.25)


def require_free_port(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            raise RuntimeError(f"Cannot bind loopback port {port}: {error}") from error


@contextmanager
def running_app(app, directory, port):
    process = subprocess.Popen(
        ["dotnet", str(app), f"--urls=http://127.0.0.1:{port}"], cwd=directory)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def check_app(call, app, port):
    # The second launch reuses the process's own port. An exclusive bind can fail
    # on Windows while connections from the first instance are in TIME_WAIT.
    require_free_port(port)
    with tempfile.TemporaryDirectory(prefix="stockroom-") as directory:
        manifest = app.with_name("application.json")
        if manifest.is_file():
            shutil.copyfile(manifest, Path(directory) / manifest.name)
        with running_app(app, directory, port) as process:
            wait_until_ready(call, process)
            checkpoint = check(call)
        with running_app(app, directory, port) as process:
            wait_until_ready(call, process)
            check_restart(call, checkpoint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--app", type=Path, help="published Stockroom.dll to start and restart")
    args = parser.parse_args()

    def call(path, body=None):
        return exchange(args.port, path, body)

    if args.app:
        check_app(call, args.app.resolve(strict=True), args.port)
    else:
        wait_until_ready(call)
        check(call)
    print("Stockroom baseline passed")
