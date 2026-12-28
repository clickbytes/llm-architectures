import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from benchmark import footprint, run
from benchmark.manifest import digest
from benchmark.plan import DESIGNS


class FootprintTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.designs = self.root / "implementations" / "dotnet"
        self.manifest = self.root / "manifest.json"
        self.frozen = {"series": "E001", "commit": "1" * 40, "sources": {}}
        for design in DESIGNS:
            (self.designs / design).mkdir(parents=True)
            self.frozen["sources"][design] = {}
            self.freeze_file(design, "Stockroom.csproj", b"<Project/>\r\n")
            self.freeze_file(design, "Program.cs", b"return;\n")
        checkout = patch.object(run, "ROOT", self.root)
        checkout.start()
        self.addCleanup(checkout.stop)
        inventory = patch.object(footprint, "verify_inventory", return_value=(self.frozen, "f" * 64))
        self.verify = inventory.start()
        self.addCleanup(inventory.stop)

    def freeze_file(self, design, name, data):
        (self.designs / design / name).write_bytes(data)
        self.frozen["sources"][design][name] = digest(data.replace(b"\r\n", b"\n"))

    def test_counts_only_the_frozen_project_files(self):
        self.freeze_file("layered", "Program.cs", "// café\r\n\r\nreturn;".encode("utf-8"))
        self.freeze_file("layered", "Empty.cs", b"")
        self.freeze_file("moduleapps", "application.json", b"{}\n")
        (self.designs / "layered" / "Local.cs").write_bytes(b"not tracked\n")
        report = footprint.footprint(self.manifest)
        self.verify.assert_called_once_with(self.manifest)
        self.assertEqual(report["series"], "E001")
        self.assertEqual(report["commit"], "1" * 40)
        self.assertEqual(report["manifest_sha256"], "f" * 64)
        self.assertEqual(set(report["designs"]), set(DESIGNS))
        self.assertEqual(report["designs"]["layered"], {
            "csharp_files": 2, "csharp_bytes": 17, "csharp_lines": 3, "project_bytes": 28,
        })
        self.assertEqual(report["designs"]["vertical-slice"], {
            "csharp_files": 1, "csharp_bytes": 8, "csharp_lines": 1, "project_bytes": 19,
        })
        self.assertEqual(report["designs"]["moduleapps"], {
            "csharp_files": 1, "csharp_bytes": 8, "csharp_lines": 1, "project_bytes": 22,
        })

    def test_rejects_source_changes_after_inventory_verification(self):
        (self.designs / "moduleapps" / "Program.cs").write_bytes(b"// changed\n")
        with self.assertRaisesRegex(ValueError, "source hash"):
            footprint.footprint(self.manifest)

    def test_requires_utf8_text(self):
        self.freeze_file("layered", "Program.cs", b"\xff\n")
        with self.assertRaisesRegex(ValueError, "expected UTF-8 project text: layered/Program.cs"):
            footprint.footprint(self.manifest)

    def test_cli_prints_json(self):
        output = io.StringIO()
        with redirect_stdout(output):
            footprint.main(["--manifest", str(self.manifest)])
        self.assertEqual(json.loads(output.getvalue())["designs"]["modular-monolith"]["csharp_lines"], 1)
