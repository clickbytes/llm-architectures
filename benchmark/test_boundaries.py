import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from benchmark import boundaries
from benchmark.plan import DESIGNS


def edge(source, target, symbol="Stockroom.Dependency"):
    return {"source": source, "target": target, "symbol": symbol}


class BoundaryTests(unittest.TestCase):
    def test_layered_checks_only_the_specified_directions(self):
        blocked = {
            ("layered-endpoint-persistence", "Endpoints/Api.cs", "Data/Sql/Repository.cs"),
            ("layered-endpoint-persistence", "Endpoints/Api.cs", "Storage.cs"),
            ("layered-service-or-model-storage", "Services/Reserve.cs", "Storage.cs"),
            ("layered-service-or-model-storage", "Models/Reservation.cs", "Storage.cs"),
            ("layered-data-to-endpoint-or-service", "Data/Repository.cs", "Endpoints/Api.cs"),
            ("layered-data-to-endpoint-or-service", "Data/Repository.cs", "Services/Reserve.cs"),
        }
        allowed = [edge("Endpoints/Api.cs", "Services/Reserve.cs"), edge("Services/Reserve.cs", "Data/Repository.cs"),
                   edge("Data/Repository.cs", "Storage.cs"), edge("Data/Repository.cs", "Models/Reservation.cs")]
        observations = [edge(source, target) for _, source, target in blocked] + allowed
        self.assertEqual(boundaries.violations("layered", observations), blocked)

    def test_only_direct_cross_feature_dependencies_are_flagged(self):
        source = "Features/Lookup/Api.cs"
        target = "Features/Reserve/Commands/Handler.cs"
        observations = [edge(source, target), edge(source, "Features/Lookup/Handlers/Internal.cs"),
                        edge(source, "Storage.cs"), edge("Program.cs", target)]
        self.assertEqual(boundaries.violations("vertical-slice", observations), {
            ("vertical-slice-cross-feature", source, target),
        })

    def test_module_handler_access_from_other_modules_and_root(self):
        target = "Reservations/Internal/ReserveHandler.cs"
        observations = [edge("Warehouse/Api.cs", target), edge("Gateway.cs", target), edge("Program.cs", target),
                        edge("Reservations/Api.cs", target), edge("Warehouse/Api.cs", "Reservations/Reserve.cs")]
        expected = {("module-handler-access", source, target) for source in ("Warehouse/Api.cs", "Gateway.cs", "Program.cs")}
        for design in ("modular-monolith", "moduleapps"):
            with self.subTest(design=design):
                self.assertEqual(boundaries.violations(design, observations), expected)

    def test_sqlite_types_only_in_the_specified_surfaces(self):
        symbol = "Microsoft.Data.Sqlite.SqliteConnection"
        http = ("Endpoints/Api.cs", "Program.cs", "Gateway.cs")
        logic = ("Models/Movement.cs", "Services/Reserve.cs")
        observations = [edge(source, None, symbol) for source in (*http, *logic, "Storage.cs", "Data/Repository.cs")]
        observations.append(edge("Program.cs", None, "Microsoft.Data.SqliteExtras.Connection"))
        observations.append(edge("Program.cs", "Data/Repository.cs", symbol))
        for design in DESIGNS:
            with self.subTest(design=design):
                sources = (*http, *logic) if design == "layered" else http
                self.assertEqual(boundaries.violations(design, observations), {
                    ("direct-sqlite-access", source, symbol) for source in sources
                })

    def test_cli_counts_distinct_added_violations_sorted_by_rule_and_paths(self):
        pair = {
            "design": "layered",
            "baseline": [edge("Endpoints/Old.cs", "Storage.cs"), edge("Gateway.cs", None, "Microsoft.Data.Sqlite.Old")],
            "submission": [edge("Endpoints/Old.cs", "Storage.cs", "Stockroom.Other"),
                           edge("Endpoints/New.cs", "Data/Repository.cs"),
                           edge("Endpoints/New.cs", "Data/Repository.cs", "Stockroom.Other"),
                           edge("Gateway.cs", None, "global::Microsoft.Data.Sqlite.SqliteCommand"),
                           edge("Gateway.cs", None, "Microsoft.Data.Sqlite.SqliteCommand"),
                           edge("Gateway.cs", None, "Microsoft.Data.Sqlite.SqliteConnection")],
        }
        output = io.StringIO()
        with patch("sys.stdin", io.StringIO(json.dumps(pair))), redirect_stdout(output):
            boundaries.main([])
        self.assertEqual(json.loads(output.getvalue()), {"boundary_violations": 3, "added_dependencies": [
            dict(rule="direct-sqlite-access", source="Gateway.cs", target="Microsoft.Data.Sqlite.SqliteCommand"),
            dict(rule="direct-sqlite-access", source="Gateway.cs", target="Microsoft.Data.Sqlite.SqliteConnection"),
            dict(rule="layered-endpoint-persistence", source="Endpoints/New.cs", target="Data/Repository.cs"),
        ]})

    def test_rejects_unknown_design_and_malformed_edges(self):
        with self.assertRaisesRegex(ValueError, "unknown architecture"):
            boundaries.violations("unrecognized", [])
        for bad in (edge("../Endpoints/Api.cs", "Data/Repository.cs"), edge("Endpoints/Api.cs", "/Data/Repository.cs"),
                    edge("Endpoints/Api.cs", "Data\\Repository.cs"), edge("Program.cs", None, "Some.Type<int>"),
                    {"source": "Program.cs", "target": None}):
            with self.subTest(edge=bad), self.assertRaises(ValueError):
                boundaries.violations("layered", [bad])
