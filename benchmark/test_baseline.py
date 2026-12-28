import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch

from benchmark import baseline


class RequestTests(unittest.TestCase):
    def test_request_returns_created_body_and_sends_custom_headers(self):
        with patch.object(baseline, "HTTPConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 201
            response.read.return_value = b'{"id": 7}'
            result = baseline.request(
                5094, "/reservations", 201, {"sku": "A12", "quantity": 1},
                {"Idempotency-Key": "example"})

        self.assertEqual(result, {"id": 7})
        connect.assert_called_once_with("127.0.0.1", 5094, timeout=10)
        connection.request.assert_called_once_with(
            "POST", "/reservations", '{"sku": "A12", "quantity": 1}',
            {"Content-Type": "application/json", "Idempotency-Key": "example"})
        connection.close.assert_called_once_with()

    def test_request_checks_status_and_ignores_error_bodies(self):
        with patch.object(baseline, "HTTPConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 404
            response.read.return_value = b"not JSON"
            self.assertIsNone(baseline.request(5094, "/stock/missing", 404))
            connection.request.assert_called_once_with(
                "GET", "/stock/missing", None, {"Content-Type": "application/json"})
            with self.assertRaisesRegex(AssertionError, "expected 200, got 404"):
                baseline.request(5094, "/stock/missing", 200)

    def test_explicit_post_supports_missing_body_and_raw_json(self):
        with patch.object(baseline, "HTTPConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 400
            response.read.return_value = b""
            for body in (None, b'{"sku":'):
                with self.subTest(body=body):
                    baseline.request(5094, "/reservations", 400, body, method="POST")
                    connection.request.assert_called_with(
                        "POST", "/reservations", body, {"Content-Type": "application/json"})


class ResponseShapeTests(unittest.TestCase):
    def test_stock_requires_integer_availability(self):
        for value in (False, 0.0, "0"):
            with self.subTest(value=value):
                call = Mock(return_value=(200, {"sku": "A12", "available": value}))
                with self.assertRaisesRegex(AssertionError, "available: expected an integer"):
                    baseline.expect_stock(call, "A12", 0)

    def test_history_requires_array_and_integer_ids(self):
        with self.assertRaisesRegex(AssertionError, "expected a JSON array"):
            baseline.history(Mock(return_value=(200, {})))
        with self.assertRaisesRegex(AssertionError, "id: expected an integer"):
            baseline.history(Mock(return_value=(200, [{"id": True, "sku": "A12", "action": "reserve"}])))


class ParallelProbeTests(unittest.TestCase):
    def test_requests_overlap_and_results_follow_request_order(self):
        requests_started = Barrier(2, timeout=5)

        def call(path, body):
            requests_started.wait()
            return path, body

        first = ("/first", {})
        second = ("/second", {})
        self.assertEqual(baseline.race(call, first, second), [first, second])


class AppLifecycleTests(unittest.TestCase):
    def test_restart_reuses_working_directory_and_cleans_it_up(self):
        checkpoint = object()
        directories = []

        @contextmanager
        def run(app, directory, port):
            work = Path(directory)
            self.assertNotEqual(work, app.parent)
            self.assertEqual((work / "application.json").read_text(), "{}")
            database = work / "stock.db"
            if not directories:
                self.assertFalse(database.exists())
                database.touch()
            else:
                self.assertTrue(database.exists())
            directories.append(work)
            yield object()

        with tempfile.TemporaryDirectory() as publication:
            app = Path(publication) / "Stockroom.dll"
            app.with_name("application.json").write_text("{}")
            call = Mock()
            with patch.object(baseline, "running_app", run), \
                    patch.object(baseline, "require_free_port") as require_free, \
                    patch.object(baseline, "wait_until_ready") as ready, \
                    patch.object(baseline, "check", return_value=checkpoint), \
                    patch.object(baseline, "check_restart") as check_restart:
                baseline.check_app(call, app, 5094)

        self.assertEqual(ready.call_count, 2)
        require_free.assert_called_once_with(5094)
        check_restart.assert_called_once_with(call, checkpoint)
        self.assertEqual(len(directories), 2)
        self.assertEqual(directories[0], directories[1])
        self.assertFalse(directories[0].exists())

    def test_free_port_uses_exclusive_bind_on_windows(self):
        with patch.object(baseline.sys, "platform", "win32"), \
                patch.object(baseline.socket, "SO_EXCLUSIVEADDRUSE", -5, create=True), \
                patch.object(baseline.socket, "socket") as create_socket:
            baseline.require_free_port(5094)

        binding = create_socket.return_value
        listener = binding.__enter__.return_value
        listener.setsockopt.assert_called_once_with(baseline.socket.SOL_SOCKET, -5, 1)
        listener.bind.assert_called_once_with(("127.0.0.1", 5094))
        binding.__exit__.assert_called_once()

    def test_occupied_port_cannot_be_probed_by_owned_app_mode(self):
        with patch.object(baseline.sys, "platform", "linux"), \
                patch.object(baseline.socket, "socket") as create_socket, \
                patch.object(baseline.subprocess, "Popen") as start:
            binding = create_socket.return_value
            listener = binding.__enter__.return_value
            listener.bind.side_effect = OSError("address in use")
            with self.assertRaisesRegex(RuntimeError, "Cannot bind loopback port 5094"):
                baseline.check_app(Mock(), Path("Stockroom.dll"), 5094)

        listener.setsockopt.assert_called_once_with(
            baseline.socket.SOL_SOCKET, baseline.socket.SO_REUSEADDR, 1)
        binding.__exit__.assert_called_once()
        start.assert_not_called()

    def test_exception_still_reaps_unresponsive_process(self):
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired("dotnet", 10), 0]
        with patch.object(baseline.subprocess, "Popen", return_value=process):
            with self.assertRaisesRegex(AssertionError, "probe failed"):
                with baseline.running_app(Path("Stockroom.dll"), ".", 5094):
                    raise AssertionError("probe failed")

        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()
        self.assertEqual(process.wait.call_count, 2)
