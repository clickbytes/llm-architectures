import json
import unittest
from benchmark import growth, pilot, varied

SEED = 23


class Varied(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = varied.catalogue(SEED)

    def test_the_draw_is_fixed_and_uses_every_area_once(self):
        again = varied.catalogue(SEED)
        self.assertEqual([(n, t.text) for n, t in self.tasks.items()], [(n, t.text) for n, t in again.items()])
        self.assertEqual(24, len({t.area for t in self.tasks.values()}))
        for kind, wanted in varied.DRAWN.items():
            self.assertEqual(wanted, sum(t.kind == kind for t in self.tasks.values()), kind)

    def test_cards_name_no_route_except_a_new_report(self):
        for name, task in self.tasks.items():
            self.assertEqual(task.kind == "report", "/" in task.text, name)
            entity = task.find(task.company(False)[1])
            for word in (entity.name + "Service", entity.name + "Repository", entity.name + "Handler", ".cs"):
                self.assertNotIn(word, task.text)

    def test_every_change_touches_only_its_area_in_both_designs(self):
        for name, task in self.tasks.items():
            for design in growth.DESIGNS:
                changed = varied.changes(task, design)
                self.assertTrue(changed, name)
                entities = [e.name for e in task.company(False)[1].entities]
                for path in changed:
                    self.assertTrue(task.area in path or any(e in path for e in entities), path)

    def test_local_tasks_touch_one_feature_and_spread_tasks_several(self):
        for name, task in self.tasks.items():
            handlers = [p for p in varied.changes(task, "vertical-slice") if p.endswith("Handler.cs")]
            (self.assertEqual if task.group == "local" else self.assertGreater)(len(handlers), 1, name)

    def test_the_generated_service_itself_is_unchanged(self):
        task = self.tasks["V01"]
        whole = growth.generate("layered")
        alone = growth.generate("layered", specified=task.company(False))
        for path in ("Contracts/" + task.area + ".cs", "Endpoints/" + task.area + ".cs"):
            self.assertEqual(whole[path], alone[path])

    def test_plan_keeps_the_two_designs_of_a_task_together(self):
        rows = list(varied.plan(SEED))
        self.assertEqual(48, len({r["run"] for r in rows}))
        for one, two in zip(rows[::2], rows[1::2]):
            self.assertEqual(one["task"], two["task"])
            self.assertEqual({"layered", "vertical-slice"}, {one["design"], two["design"]})

    def test_order_of_fields_does_not_matter_but_values_do(self):
        self.assertTrue(varied.alike((200, b'[{"a":1,"b":2}]'), (200, b'[{"b":2,"a":1}]')))
        self.assertFalse(varied.alike((200, b'{"a":1}'), (200, b'{"a":2}')))
        self.assertFalse(varied.alike((200, b''), (404, b'')))

    def test_prompts_share_the_common_instructions(self):
        texts = varied.prompts(SEED, pilot.common())
        self.assertTrue(all(t.startswith("Implement the requested change") for t in texts.values()))
        self.assertTrue(all("GET /history?sku" not in t for t in texts.values()))
        json.dumps(texts)


if __name__ == "__main__":
    unittest.main()
