import importlib.util
import os
import re
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch


DOCKER = Path(__file__).resolve().parents[1] / "docker"
SPEC = importlib.util.spec_from_file_location("stockroom_checks", DOCKER / "stockroom_checks.py")
checks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checks)

SERVICE = """
import os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/crash":
            os._exit(3)
        print("info: Microsoft.AspNetCore.Hosting.Diagnostics[1]\\n      Request starting", flush=True)
        if self.path == "/broken":
            print("fail: Microsoft.AspNetCore.Server.Kestrel[13]\\n      database is locked", flush=True)
        with open("stock.db", "a+") as database:
            database.write("x")
            database.seek(0)
            body = str(len(database.read())).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

HTTPServer(("127.0.0.1", int(sys.argv[-1].rsplit(":", 1)[1])), Handler).serve_forever()
"""


class CommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.app = self.write(self.root / "service.py", SERVICE)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        return path

    def check(self, files):
        for name, text in files.items():
            self.write(self.workspace / "tests" / name, text)
        before = {path for path in self.workspace.rglob("*")}
        result = checks.workspace_tests(self.workspace, [sys.executable, str(self.app)])
        self.assertEqual({path for path in self.workspace.rglob("*")}, before)
        return result

    def test_no_workspace_tests(self):
        self.assertEqual(self.check({}), (True, "Workspace tests: none under tests/"))

    def test_running_service_and_a_restart_of_an_own_one(self):
        passed, report = self.check({"test_history.py": """
            import os, socket, subprocess, sys, tempfile, time, unittest
            from urllib.request import urlopen
            from helper import get

            class HistoryTests(unittest.TestCase):
                def test_shared(self):
                    first = int(get(os.environ["STOCKROOM_URL"]))
                    self.assertEqual(int(get(os.environ["STOCKROOM_URL"])), first + 1)

                def test_restart(self):
                    with tempfile.TemporaryDirectory() as directory:
                        for expected in ("1", "2"):
                            with socket.socket() as listener:
                                listener.bind(("127.0.0.1", 0))
                                url = "http://127.0.0.1:%d" % listener.getsockname()[1]
                            process = subprocess.Popen(
                                [sys.executable, os.environ["STOCKROOM_APP"], "--urls=" + url], cwd=directory)
                            try:
                                self.assertEqual(get(url), expected)
                            finally:
                                process.terminate()
                                process.wait()

                def test_relative_files_stay_out_of_the_workspace(self):
                    open("scratch.txt", "w").close()
            """, "helper.py": """
            import time
            from urllib.error import URLError
            from urllib.request import urlopen

            def get(url):
                for _ in range(100):
                    try:
                        with urlopen(url + "/history") as response:
                            return response.read().decode()
                    except URLError:
                        time.sleep(.1)
            """})
        self.assertEqual((passed, report), (True, "Workspace tests: 3 run, OK"))

    def test_failure_shows_the_assertion_and_service_errors_without_request_noise(self):
        passed, report = self.check({"test_a.py": """
            import os, unittest
            from urllib.request import urlopen

            class A(unittest.TestCase):
                def test_a(self):
                    with urlopen(os.environ["STOCKROOM_URL"] + "/broken") as response:
                        self.assertEqual(response.status, 418)
            """})
        self.assertFalse(passed)
        for text in ("FAILED, exit status 1", "200 != 418", "database is locked"):
            self.assertIn(text, report)
        self.assertNotIn("Request starting", report)

    def test_tests_that_unittest_would_skip_fail_the_command(self):
        case = "import unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n"
        passed, report = self.check(dict.fromkeys(
            ("test_good.py", "history_test.py", "nested/test_deep.py", "test-dash.py"), case))
        self.assertFalse(passed)
        for name in ("tests/history_test.py", "tests/nested/test_deep.py", "tests/test-dash.py"):
            self.assertIn(name, report)
        self.assertNotIn("test_good", report)

    def test_plain_functions_are_not_a_passing_run(self):
        passed, report = self.check({"test_a.py": "def test_a():\n    assert False\n"})
        self.assertFalse(passed)
        self.assertIn("no unittest tests ran", report)

    def test_import_errors_fail(self):
        passed, report = self.check({"test_a.py": "import absent_module\n"})
        self.assertFalse(passed)
        self.assertIn("absent_module", report)

    def test_package_layout(self):
        self.assertEqual(self.check({
            "__init__.py": "", "support.py": "VALUE = 1\n", "nested/__init__.py": "", "nested/test_b.py": """
            import unittest
            import support
            from tests.support import VALUE
            from ..support import VALUE as RELATIVE

            class B(unittest.TestCase):
                @unittest.skip("later")
                def test_skipped(self): pass
                def test_b(self): self.assertEqual((VALUE, RELATIVE, support.VALUE), (1, 1, 1))
            """}), (True, "Workspace tests: 2 run, OK (skipped=1)"))

    def test_time_limit_names_the_running_test(self):
        with patch.object(checks, "LIMIT_SECONDS", 3):
            passed, report = self.check({"test_a.py": """
                import time, unittest

                class A(unittest.TestCase):
                    def test_hangs(self):
                        time.sleep(60)
                """})
        self.assertFalse(passed)
        self.assertIn("no result within 3 seconds", report)
        self.assertIn("test_hangs", report)

    @unittest.skipUnless(os.name == "posix", "needs process groups")
    def test_processes_left_by_a_test_are_stopped(self):
        pipe, inherited = os.pipe()
        self.addCleanup(os.close, pipe)
        os.set_inheritable(inherited, True)
        code = f"import subprocess; subprocess.Popen(['sleep', '60'], pass_fds=[{inherited}])"
        self.assertEqual(checks.run([sys.executable, "-c", code], pass_fds=[inherited]), (0, ""))
        os.close(inherited)
        # End of file arrives once the abandoned process has closed its copy.
        self.assertEqual(os.read(pipe, 1), b"")

    def test_service_that_cannot_start_or_stops_early(self):
        crash = """
            import os, unittest
            from urllib.request import urlopen

            class A(unittest.TestCase):
                def test_a(self):
                    with self.assertRaises(OSError):
                        urlopen(os.environ["STOCKROOM_URL"] + "/crash")
            """
        passed, report = self.check({"test_a.py": crash})
        self.assertFalse(passed)
        self.assertIn("shared service exited with status 3", report)
        self.write(self.app, "raise SystemExit('missing manifest')")
        passed, report = self.check({"test_a.py": crash})
        self.assertFalse(passed)
        self.assertIn("exited with status 1 during startup\nmissing manifest", report)

    def test_probe_reports_detail_only_on_failure(self):
        script = self.write(self.root / "probe.py", """
            import sys
            print("info: Microsoft.Hosting.Lifetime[0]\\n      Application started")
            sys.exit("expected 201, got 500" if sys.argv[-1] == "bad" else 0)
            """)
        self.assertEqual(checks.probe(script, "good"), (True, "Public probe: passed"))
        self.assertEqual(checks.probe(script, "bad"),
                         (False, "Public probe: FAILED, exit status 1\nexpected 201, got 500"))

    def test_image_receives_every_file_it_copies(self):
        allowed = set(re.findall(r"^!(.+)$", (DOCKER / ".dockerignore").read_text(encoding="utf-8"), re.M))
        copies = re.findall(r"^COPY (?!--from)(?:--\S+ )*(\S+) (\S+)$",
                            (DOCKER / "Dockerfile").read_text(encoding="utf-8"), re.M)
        self.assertLessEqual({source for source, _ in copies}, allowed)
        command = (DOCKER / "stockroom-test").read_text(encoding="utf-8")
        installed, = [target for source, target in copies if source == "stockroom_checks.py"]
        self.assertIn(f"python3 {installed} ", command)
