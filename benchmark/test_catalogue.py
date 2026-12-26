import re
import unittest
from pathlib import Path

from benchmark.plan import TASKS


DIRECTORY = Path(__file__).parent


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        catalogue = (DIRECTORY / "catalogue.md").read_text(encoding="utf-8")
        self.pilot, self.reserve = catalogue.split("\n## Reserve drafts\n")

    def test_pilot_links_match_scheduled_cards(self):
        tasks = (DIRECTORY / "tasks.md").read_text(encoding="utf-8")
        links = re.findall(r"^\| (F\d{2}) \| \[([A-Z]\d) — (.+?)\]\(tasks\.md#([^)]*)\)", self.pilot, re.M)
        self.assertEqual([(feature, task) for feature, task, _, _ in links],
                         list(zip(("F01", "F02", "F06", "F07", "F12", "F13"), TASKS)))
        for _, task, title, anchor in links:
            self.assertIn(f"\n## {task} — {title}\n", tasks)
            self.assertEqual(anchor, f"{task.lower()}--{title.lower().replace(' ', '-')}")

    def test_reserve_cards_cover_the_other_ids_with_isolated_card_fields(self):
        pilot_ids = set(re.findall(r"^\| (F\d{2}) \|", self.pilot, re.M))
        parts = re.split(r"^### (F\d{2}) — [^\n]+\n", self.reserve, flags=re.M)
        ids = parts[1::2]
        self.assertEqual(ids, [f"F{index:02}" for index in range(1, 21)
                               if f"F{index:02}" not in pilot_ids])
        for feature, body in zip(ids, parts[2::2]):
            with self.subTest(feature=feature):
                for label in ("Starting point", "Requirements", "Example acceptance"):
                    self.assertIn(f"\n**{label}.** ", body)
