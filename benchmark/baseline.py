"""Probe a fresh disposable Stockroom instance on loopback."""

import argparse
import json
import time
from http.client import HTTPConnection


def request(port, path, status, body=None, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET" if body is None else "POST", path,
                     json.dumps(body) if body is not None else None,
                     {"Content-Type": "application/json", **(headers or {})})
        response = conn.getresponse()
        data = response.read()
        if response.status != status:
            raise AssertionError(f"{path}: expected {status}, got {response.status}")
        return json.loads(data) if data and status < 300 else None
    finally:
        conn.close()


def check(call):
    def expect(actual, expected):
        if actual != expected:
            raise AssertionError(f"{actual!r} != {expected!r}")

    def stock(units):
        result = call("/stock/A12", 200)
        expect((result["sku"], result["available"]), ("A12", units))

    def reserve(quantity, status=201):
        return call("/reservations", status, {"sku": "A12", "quantity": quantity})

    stock(100)
    expect(call("/history", 200), [])
    call("/stock/a12", 404)
    call("/reservations", 404, {"sku": "unknown", "quantity": 1})
    reserve(0, 400)
    call("/reservations", 409, {"sku": "B34", "quantity": 3})
    expect(call("/history", 200), [])
    first = reserve(6)["id"]
    second = reserve(3)["id"]
    if first == second:
        raise AssertionError("Reservation identifiers must differ")
    stock(91)
    call(f"/reservations/{first}/cancel", 204, {})
    stock(97)
    call(f"/reservations/{first}/dispatch", 409, {})
    call(f"/reservations/{second}/dispatch", 204, {})
    call(f"/reservations/{second}/cancel", 409, {})
    stock(97)
    expect(call("/stock/B34", 200)["available"], 2)
    expect([(m["id"], m["sku"], m["action"]) for m in call("/history", 200)],
           [(first, "A12", "reserve"), (second, "A12", "reserve"),
            (first, "A12", "cancel"), (second, "A12", "dispatch")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    for attempt in range(60):
        try:
            request(args.port, "/stock/A12", 200)
            break
        except (ConnectionRefusedError, AssertionError):
            if attempt == 59:
                raise
            time.sleep(.5)
    check(lambda *a: request(args.port, *a))
    print("Stockroom baseline passed")
