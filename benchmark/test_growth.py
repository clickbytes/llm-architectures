"""Check the generated large services against the rules of LARGE.md, without dotnet."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from benchmark import growth

ROUTE = re.compile(r'app\.Map(Get|Post|Put|Delete)\("([^"]+)"')
EXISTING = {("Get", "/stock/{sku}"), ("Get", "/history"), ("Post", "/reservations"),
            ("Post", "/reservations/{id:long}/cancel"), ("Post", "/reservations/{id:long}/dispatch")}
SHARED = ("Contracts.cs", "Storage.cs", "Stockroom.csproj")


def mapped(files):
    return [match for path in files for match in ROUTE.findall(files[path])]


def small_files(design):
    base = growth.SMALL / design
    return {path.relative_to(base).as_posix(): growth.small(design, path.relative_to(base)) for path in base.rglob("*")
            if path.suffix in (".cs", ".csproj") and not {"bin", "obj"} & set(path.relative_to(base).parts)}


class GrowthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.company = growth.specification()
        cls.files = {design: growth.generate(design, specified=cls.company) for design in growth.DESIGNS}
        cls.layered, cls.slices = (cls.files[design] for design in growth.DESIGNS)

    def test_same_input_gives_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            for design in growth.DESIGNS:
                expected = growth.generate(design, 4)
                for seed in ("1", "2"):
                    target = Path(directory, design + seed)
                    subprocess.run([sys.executable, "-B", "-m", "benchmark.growth", "--design", design, "--areas", "4",
                                    "--out", str(target)], check=True, cwd=growth.ROOT, env=os.environ | {"PYTHONHASHSEED": seed})
                    written = {path.relative_to(target).as_posix(): path.read_bytes() for path in target.rglob("*") if path.is_file()}
                    self.assertEqual(written, {path: text.encode() for path, text in expected.items()})
        self.assertEqual(growth.generate("layered"), self.layered)

    def test_text_format(self):
        for files in self.files.values():
            self.assertEqual(len({path.lower() for path in files}), len(files))
            for path, text in files.items():
                self.assertTrue(text.isascii() and text.endswith("\n") and not text.endswith("\n\n"), path)
                self.assertNotRegex(text, r"\r|\t| \n|\n\n\n", path)

    def test_size(self):
        lines = {design: sum(text.count("\n") for text in files.values()) for design, files in self.files.items()}
        self.assertTrue(90_000 <= lines["layered"] <= 115_000, lines)
        self.assertLess(lines["vertical-slice"], 130_000)

    def test_both_designs_have_the_same_unique_routes(self):
        layered, sliced = mapped(self.layered), mapped(self.slices)
        self.assertEqual(len(layered), len(set(layered)))
        self.assertEqual(sorted(layered), sorted(sliced))
        self.assertLessEqual(EXISTING, set(layered))
        # Two templates that differ only in a parameter name would be ambiguous.
        bare = Counter((verb, re.sub(r"\{\w+", "{", path)) for verb, path in layered)
        self.assertEqual([route for route, count in bare.items() if count > 1], [])

    def test_rule_2_small_service_keeps_its_text(self):
        for path, text in small_files("vertical-slice").items():
            if path != "Program.cs":
                self.assertEqual(self.slices[path.replace("Features/", "Features/Inventory/")], text, path)
        for path, text in small_files("layered").items():
            if path == "Program.cs":
                continue
            position = 0
            for member in re.split(r"\n\n|\n(?=        app\.Map)|\{\n(?=    )", text.removesuffix("}\n")):
                found = self.layered[path].find(member.strip("\n"), position)
                self.assertGreaterEqual(found, 0, f"{path}: {member}")
                position = found + 1

    def test_rule_2_growth_surrounds_the_small_service(self):
        for design, path, pattern in (("layered", "Endpoints/Inventory.cs", r"Service\.(\w+)\("),
                                      ("vertical-slice", "Features/Inventory/Inventory.cs", r"(\w+)Handler\.Map")):
            names = re.findall(pattern, self.files[design][path])
            old = [i for i, name in enumerate(names) if name in ("Lookup", "ListHistory", "Reserve", "Complete", "Cancel", "Dispatch")]
            self.assertTrue(0 < old[0] and any(b - a > 1 for a, b in zip(old, old[1:])), design)

    def test_rule_3_no_operation_of_a_task_card(self):
        for files in self.files.values():
            for path, text in files.items():
                self.assertNotRegex(text, r"(?i)reason|idempot|batch|\breserved\b|HttpContext|FromHeader", path)
        for files in self.files.values():
            inventory = {path: text for path, text in files.items()
                         if re.search(r"Inventory|(Stock|History|Reservation)(Service|Repository)\.cs", path)}
            inventory = {path: text for path, text in inventory.items() if not re.search(r"/\w+(Stock|Reservation)(Service|Repo)", path)}
            for path, text in inventory.items():
                self.assertNotRegex(text, r"SUM\(quantity\)", path)
                # The calibration card asks for the number of SKUs.
                self.assertNotRegex(text, r"(?s)COUNT\([^)]*\)[^;]{0,40}FROM stock\b", path)
                self.assertNotRegex(text, r"(?i)(quantity|units) >=? \d*[1-9]", path)
                self.assertNotRegex(text, r"FROM history [^\n]*WHERE[^\n]*sku", path)
        for verb, path in mapped(self.layered):
            if path.startswith("/history") or "history" in path and path.startswith("/inventory"):
                self.assertNotIn("sku", path)

    def test_rule_4_names_overlap(self):
        names = [entity.name for area in self.company for entity in area.entities]
        for word, least in (("Reservation", 5), ("Limit", 4), ("Stock", 2), ("Order", 5)):
            self.assertGreaterEqual(sum(word in name for name in names), least, word)

    def test_rule_5_shared_files(self):
        for name in SHARED:
            for design in growth.DESIGNS:
                self.assertEqual(self.files[design][name], growth.small(design, name))
        common = {path for path in self.layered if path.startswith(("Contracts", "Tables", "Schema", "Program", "Storage", "Stock"))}
        for path in common:
            self.assertEqual(self.layered[path], self.slices[path], path)
        self.assertEqual(common, set(self.layered) & set(self.slices))
        for area in self.company:
            self.assertIn(f"Contracts/{area.name}.cs", common)
            self.assertIn(f"Tables/{area.name}.cs", common)

    def test_rule_6_operations_of_an_entity(self):
        sizes, shapes = Counter(), set()
        for area in self.company:
            for entity in area.entities:
                count = sum(len(op.routes) for op in entity.operations)
                self.assertTrue(growth.FEWEST <= count <= growth.MOST, f"{entity.name}: {count}")
                sizes[count] += 1
                if area.name != "Inventory":
                    kinds = {op.kind for op in entity.operations}
                    self.assertLessEqual({"create", "Get", "List", "move", "edit"}, kinds, entity.name)
                    self.assertTrue(3 <= len(entity.fields) <= 8, entity.name)
                    self.assertTrue(2 <= len(entity.states) <= 6, entity.name)
                    shapes.add(tuple(route[1].replace(entity.route, "") for op in entity.operations for route in op.routes))
        self.assertEqual(set(sizes), set(range(growth.FEWEST, growth.MOST + 1)))
        self.assertEqual(len(shapes), sum(len(area.entities) for area in self.company[1:]))

    def test_rule_7_no_comments_or_dead_code(self):
        for design, files in self.files.items():
            for path, text in files.items():
                if path != "Data/DbSession.cs":
                    self.assertNotRegex(text, r"//|/\*|(?i:generated|todo)", path)
            everything = "\n".join(files.values())
            used = Counter(re.findall(r"\w+", everything))
            for name in re.findall(r"record (\w+)\(", everything):
                self.assertGreater(used[name], 1, f"{design}: {name} is never used")
        calls = set(re.findall(r"(\w+(?:Service|Repository))\.(\w+)\(", "\n".join(self.layered.values())))
        for path, text in self.layered.items():
            kind = Path(path).stem
            if kind.endswith(("Service", "Repository")):
                for name in re.findall(r"public static [^(=]+? (\w+)\(", text):
                    self.assertIn((kind, name), calls)

    def test_rule_8_files_of_the_layers(self):
        for area in self.company:
            self.assertIn(f"Endpoints/{area.name}.cs", self.layered)
            for entity in area.entities:
                self.assertIn(f"Services/{entity.name}Service.cs", self.layered)
                repository = self.layered[f"Data/{entity.name}Repository.cs"]
                names = re.findall(r"static [^(]+? (\w+)\(", repository)
                self.assertEqual(len(names), len(set(names)), entity.name)
                if area.name != "Inventory":
                    self.assertIn(f"Models/{entity.name}.cs", self.layered)
                    self.assertEqual(repository.count("SET state = $state"), 1, entity.name)
                    self.assertLessEqual(len(re.findall(r"INSERT INTO \w+_history", repository)), 1, entity.name)

    def test_rules_9_and_11_program_maps_one_line_per_area(self):
        names = [area.name for area in self.company]
        for files in self.files.values():
            self.assertEqual(re.findall(r"^(\w+)\.Map\(app\);$", files["Program.cs"], re.M), names)
            self.assertEqual(files["Program.cs"].count("\n"), len(names) + 4)
            self.assertEqual(re.findall(r"(\w+)Tables\.Create", files["Schema.cs"]), names)
        for name in names:
            listing = self.slices[f"Features/{name}/{name}.cs"]
            features = {path.split("/")[2] for path in self.slices if path.startswith(f"Features/{name}/") and path.count("/") == 3}
            self.assertEqual(sorted(re.findall(r"(\w+)Handler\.Map\(app\);", listing)), sorted(features))

    def test_rule_10_one_handler_per_feature(self):
        for path in self.slices:
            if path.startswith("Features/") and path.count("/") == 3:
                _, _, feature, name = path.split("/")
                self.assertEqual(name, f"{feature}Handler.cs")
                self.assertIn(f"public sealed record {feature}(", self.slices[path])
                self.assertIn(f"internal static class {feature}Handler", self.slices[path])

    def test_types_and_tables_are_unique(self):
        for design, files in self.files.items():
            everything = "\n".join(files.values())
            types = Counter(re.findall(r"^(?:public|internal) (?:sealed record|static class|sealed class) (\w+)", everything, re.M))
            self.assertEqual([name for name, count in types.items() if count > 1], [], design)
            tables = Counter(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", everything))
            self.assertEqual([name for name, count in tables.items() if count > 1], [], design)

    def test_requests_cover_every_route(self):
        listed = growth.routes(growth.specification(3))
        self.assertEqual([entry["route"] for entry in listed if not entry["examples"] and not entry["existing"]], [])
        self.assertEqual(sum(entry["existing"] for entry in listed), 5)
        json.dumps(listed)


if __name__ == "__main__":
    unittest.main()
