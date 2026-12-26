import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmark import extract
from benchmark.manifest import ROOT


class ExtractionTests(unittest.TestCase):
    def test_only_csharp_content_reaches_analysis(self):
        with patch.object(extract.subprocess, "run") as process:
            process.return_value.stdout = b"[]"
            refs = ROOT / "benchmark" / "edges.ps1"
            self.assertEqual(extract.edges({"A.cs": b"// input", "tests/a.py": b"untrusted"}, refs), [])
            self.assertEqual(process.call_args.kwargs["input"], b'{"A.cs": "// input"}')
            self.assertNotIn("untrusted", str(process.call_args))
            process.return_value.stdout = b"{}"
            with self.assertRaises(ValueError):
                extract.edges({"A.cs": b"// input"}, refs)

    @unittest.skipUnless(os.environ.get("STOCKROOM_REFERENCE_DIR"), "requires pinned Roslyn references")
    def test_known_baselines_and_intentional_bypasses(self):
        from benchmark.boundaries import violations

        cases = {
            "layered": ("Endpoints/Inventory.cs", "ReserveRepository", "Data/ReserveRepository.cs"),
            "vertical-slice": ("Features/Lookup/LookupHandler.cs", "ReserveHandler",
                               "Features/Reserve/ReserveHandler.cs"),
            "modular-monolith": ("Program.cs", "Reservations.ReserveHandler", "Reservations/ReserveHandler.cs"),
            "moduleapps": ("Gateway.cs", "Reservations.ReserveHandler", "Reservations/ReserveHandler.cs"),
        }
        directory = Path(os.environ["STOCKROOM_REFERENCE_DIR"])
        for design, (source, symbol, target) in cases.items():
            with self.subTest(design=design):
                project = ROOT / "implementations/dotnet" / design
                files = {path.relative_to(project).as_posix(): path.read_bytes()
                         for path in project.rglob("*.cs")
                         if not {"obj", "bin"}.intersection(path.relative_to(project).parts)}
                refs = directory / ("modules.refs.json" if design == "moduleapps" else "core.refs.json")
                self.assertEqual(violations(design, extract.edges(files, refs)), set())
                files[source] += (
                    "\nfile static class Probe { public static string Read() => typeof("
                    + symbol + ").Name; }\n").encode()
                files["Program.cs"] += (
                    b"\nfile static class DbProbe { public static string Read() => "
                    b"typeof(Microsoft.Data.Sqlite.SqliteConnection).Name; }\n")
                observed = violations(design, extract.edges(files, refs))
                self.assertEqual({(s, t) for _, s, t in observed}, {
                    (source, target), ("Program.cs", "Microsoft.Data.Sqlite.SqliteConnection")})

    @unittest.skipUnless(os.environ.get("STOCKROOM_REFERENCE_DIR"), "requires pinned Roslyn references")
    def test_conditional_code_requires_manual_review(self):
        refs = Path(os.environ["STOCKROOM_REFERENCE_DIR"]) / "core.refs.json"
        files = {"Program.cs": b"System.Console.WriteLine(1);\n#if NET10_0\nSystem.Console.WriteLine(2);\n#endif\n"}
        with self.assertRaises(subprocess.CalledProcessError):
            extract.edges(files, refs)
