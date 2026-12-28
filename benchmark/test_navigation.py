import unittest

from benchmark import tooling
from benchmark.navigation import follow, readings, total

LAYERS = {
    "Program.cs": "Api.Map(app);\n",
    "Api.cs": 'class Api {\n  app.MapGet("/stock/{sku}", (string sku) => Stock.Find(sku));\n  app.MapGet("/history", () => Log.List());\n}\n',
    "Stock.cs": "class Stock { Reply Find() => Rows.One(); }\n",
    "Rows.cs": "class Rows { object One() => Db.Open(); }\n",
    "Db.cs": "class Db { }\n",
    "Log.cs": "class Log { }\n",
    "Reply.cs": "record Reply(int Status);\n",
    "Stockroom.csproj": "<Project>class Db</Project>",
}
SLICES = {
    "Stock.cs": 'class Stock {\n  Reply Find() => Db.Open();\n  void Map() { app.MapGet("/stock/{sku}", (string sku) => Stock.Find(sku)); }\n}\n',
    "Log.cs": 'class Log { void Map() { app.MapGet("/history", () => Log.List()); } }\n',
    "Db.cs": "class Db { }\n",
    "Reply.cs": "record Reply(int Status);\n",
}
MESSAGES = {
    "Gateway.cs": 'app.MapGet("/stock/{sku}", (string sku) => bus.Send(new Lookup(sku)));\n',
    "Lookup.cs": "record Lookup(string Sku) : IQuery;\n",
    "LookupHandler.cs": "class LookupHandler : IHandler<Lookup> { Db db; }\n",
    "Db.cs": "class Db { }\n",
}


class NavigationTests(unittest.TestCase):
    def test_each_layer_costs_one_step(self):
        self.assertEqual(follow(LAYERS, "/stock/{sku}"), [["Api.cs"], ["Stock.cs"], ["Reply.cs", "Rows.cs"], ["Db.cs"]])
        self.assertEqual(follow(SLICES, "/stock/{sku}"), [["Stock.cs"], ["Db.cs", "Reply.cs"]])

    def test_other_routes_in_the_same_file_do_not_lead_on(self):
        self.assertEqual(follow(LAYERS, "/history"), [["Api.cs"], ["Log.cs"]])
        with self.assertRaises(ValueError):
            follow(LAYERS, "/none")

    def test_a_message_leads_to_its_handler(self):
        self.assertEqual(follow(MESSAGES, "/stock/{sku}"), [["Gateway.cs"], ["Lookup.cs", "LookupHandler.cs"], ["Db.cs"]])

    def test_a_reader_of_the_hit_line_saves_the_step_to_the_named_types(self):
        self.assertEqual(follow(LAYERS, "/stock/{sku}", hit=True), [["Api.cs", "Stock.cs"], ["Reply.cs", "Rows.cs"], ["Db.cs"]])
        self.assertEqual(follow(SLICES, "/stock/{sku}", hit=True), follow(SLICES, "/stock/{sku}"))
        self.assertEqual(follow(MESSAGES, "/stock/{sku}", hit=True), [["Gateway.cs", "Lookup.cs", "LookupHandler.cs"], ["Db.cs"]])
        self.assertEqual(follow(LAYERS, "/stock/{sku}", {"Stock.cs"}, hit=True), [["Api.cs", "Stock.cs"]])

    def test_each_card_starts_at_its_own_route(self):
        cards, common = tooling.cards((tooling.ROOT / "benchmark/tasks.md").read_text(encoding="utf-8"))
        self.assertEqual({key: tooling.literal(tooling.queries(card, common)["route"].split()[1]) for key, card in cards.items()},
                         {"L1": "/history", "L2": "/reservations", "K1": "/stock/{}", "K2": "/reservations/{}/cancel",
                          "S1": "/reservations", "S2": "/reservations/batch"})

    def test_the_informed_reader_stops_early_or_searches_again(self):
        self.assertEqual(follow(LAYERS, "/stock/{sku}", {"Stock.cs"}), [["Api.cs"], ["Stock.cs"]])
        self.assertEqual(follow(LAYERS, "/history", {"Log.cs", "Db.cs"}), [["Api.cs"], ["Log.cs"], ["Db.cs"]])

    def test_total_matches_a_hand_count(self):
        # Requests carry 100, 100 + (10 + 5) and 100 + (10 + 5) + (20 + 3) and answer with 10, 20 and 20.
        self.assertEqual(total(100, [5], 2, call=10, output=20, logs=3), 110 + 135 + 158)
        self.assertEqual(total(100, [], 1, output=20, logs=3), 120)

    def test_readings_add_up(self):
        found = readings(LAYERS, "/stock/{sku}", {"Stock.cs", "New.cs"}, len, tool=7)
        code = sum(len(text) for name, text in LAYERS.items() if name.endswith(".cs"))
        self.assertEqual(found["whole"], [code])
        self.assertEqual((len(found["follow"]), len(found["follow_stop"]), len(found["list"]), found["tool"]), (5, 3, 2, [7]))
        self.assertEqual((len(found["hit"]), len(found["hit_stop"]), len(found["single"]), len(found["single_stop"])), (4, 2, 6, 3))
        self.assertEqual(sum(found["follow"][1:]), code - len(LAYERS["Program.cs"]) - len(LAYERS["Log.cs"]))


if __name__ == "__main__":
    unittest.main()
