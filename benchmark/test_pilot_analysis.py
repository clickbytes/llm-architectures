import csv
import io
import math
import random
import statistics
import unittest

from benchmark import pilot, pilot_analysis as analysis


def made(effect, *, noise=0.0, seed=3, accepted=lambda *_: True, repetitions=10):
    """Sessions in which slices use `effect[size]` times the tokens of layers."""
    rng = random.Random(seed)
    out = io.StringIO()
    names = [*pilot.COLUMNS, "files_opened_before_edit", "files_changed", "lines_added", "lines_removed", "test_runs", "tool_calls", "outside", "suspicious_tests",
             "checks_timed_out", "graded_again"]
    writer = csv.DictWriter(out, names)
    writer.writeheader()
    for task in analysis.LOCAL:
        for repetition in range(1, repetitions + 1):
            for size, ratio in effect.items():
                for design in (analysis.LAYERS, analysis.SLICES):
                    tokens = 60000 * (1.5 if task == "L2" else 1) * (ratio if design == analysis.SLICES else 1)
                    tokens *= 2 ** rng.gauss(0, noise)
                    writer.writerow(dict.fromkeys(names, 1) | dict(
                        run="x", task=task, repetition=repetition, size=size, design=design, input_tokens=round(tokens) - 1000,
                        output_tokens=1000, context_first=8000, context_at_edit=11000, outside=0, checks_timed_out=0, graded_again=0, source_sha256=size + design,
                        accepted=accepted(task, repetition, size, design)))
    out.seek(0)
    return out


class AnalysisTests(unittest.TestCase):
    def test_exact_ratios_come_back(self):
        found = analysis.report(analysis.load(made(dict(small=.98, large=.8, area=.9))), draws=200)
        self.assertAlmostEqual(found["main"]["saving"]["small"][0], .02, 3)
        self.assertAlmostEqual(found["main"]["saving"]["large"][0], .20, 3)
        self.assertAlmostEqual(found["main"]["change_points"][0], .18, 3)
        self.assertEqual(found["verdict"], "supports a growing advantage")
        self.assertEqual([a["sizes"] for a in found["area"][:2]], [["small", "area"], ["area", "large"]])

    def test_a_small_certain_change_gets_both_statements(self):
        found = analysis.report(analysis.load(made(dict(small=1, large=.96))), draws=200)
        self.assertEqual(found["verdict"], "supports a growing advantage but speaks against an advantage that matters")

    def test_gain_of_an_arm_over_plain(self):
        lines = made(dict(plain=.9, stockroom=.9)).getvalue().splitlines()
        # The helper writes the arm where the size stands and layers of every arm cost the same, so shift one arm by hand.
        sessions = analysis.load(lines)
        for key, row in sessions.items():
            if key[2] == "stockroom":
                row["tokens"] *= .75
        found = analysis.tool_report(sessions, draws=200)
        for row in found["gains"][:3]:
            self.assertEqual(row["measure"], "tokens")
            self.assertAlmostEqual(row["saving"][0], .25, 3)
        self.assertEqual([row["pairs"] for row in found["gains"][:3]], [40, 20, 20])
        self.assertAlmostEqual(found["designs"][0]["change_points"][0], 0, 3)
        sessions["L1", 1, "plain", analysis.LAYERS]["checks_timed_out"] = 1
        self.assertEqual(analysis.calm_gain(sessions, "stockroom", draws=50)["pairs"], 39)

    def test_short_paths_against_long_ones_and_layers(self):
        sessions = analysis.load(made(dict(large=.9)))
        for (task, repetition, size, design), row in list(sessions.items()):
            if design == analysis.SLICES:
                sessions[task, repetition, size, analysis.SHORT] = dict(row, tokens=row["tokens"] * .8)
        found = analysis.path_report(sessions, draws=200)
        over = {(row["ours"], row["theirs"], *row["tasks"]): row for row in found["main"]}
        self.assertAlmostEqual(over[analysis.SHORT, analysis.SLICES, "L1", "L2"]["saving"][0], .2, 3)
        self.assertEqual(over[analysis.SHORT, analysis.SLICES, "L2"]["pairs"], over[analysis.SHORT, analysis.SLICES, "L1", "L2"]["pairs"] / 2)
        both, layers = over[analysis.SLICES, analysis.LAYERS, "L1", "L2"], over[analysis.SHORT, analysis.LAYERS, "L1", "L2"]
        self.assertAlmostEqual(1 - layers["saving"][0], .8 * (1 - both["saving"][0]), 3)
        self.assertEqual(found["verdicts"][0], "supports that it saves tokens")

    def test_varied_tasks_count_once_each(self):
        sessions = {}
        for n, (group, ratio, runs) in enumerate([("local", .8, 1), ("local", .9, 3), ("local", 1, 1), ("spread", 1.2, 1), ("spread", 1.3, 1),
                                                  ("spread", 1.4, 1)]):
            for repetition in range(1, runs + 1):
                for design in (analysis.LAYERS, analysis.SLICES):
                    row = {m: 100 * (ratio if design == analysis.SLICES else 1) for m in analysis.MEASURES}
                    sessions[f"V{n}", repetition, "large", design] = dict(row, group=group, kind="limit" if group == "local" else "shown",
                                                                          accepted=design == analysis.LAYERS or n != 5)
        found = analysis.varied_report(sessions)
        self.assertAlmostEqual(1 - found["main"]["saving"][0], (.8 * .9 * 1) ** (1 / 3), 3)
        self.assertEqual((found["main"]["tasks"], found["main"]["pairs"], found["main"]["better"]), (3, 5, 2))
        logs = [math.log(x) for x in (.8, .9, 1)]
        reach = 4.303 * statistics.stdev(logs) / 3 ** .5
        self.assertAlmostEqual(found["main"]["saving"][2], 1 - math.exp(sum(logs) / 3 - reach), 1)
        self.assertEqual(found["success"]["spread"], {analysis.LAYERS: [3, 3], analysis.SLICES: [2, 3]})
        self.assertGreater(found["apart"][0], 1.3)

    def test_rule_of_the_path_series(self):
        for low, high, said in ((.02, .2, "supports that it saves tokens"), (-.1, .05, "speaks against a saving that matters"),
                                (.01, .05, "supports that it saves tokens but speaks against a saving that matters"), (-.1, .2, "inconclusive")):
            self.assertEqual(analysis.path_verdict(dict(saving=(0, low, high))), said)

    def test_a_disturbed_session_takes_its_pair_along(self):
        sessions = analysis.load(made(dict(small=1, large=1)))
        sessions["L1", 3, "large", analysis.SLICES]["checks_timed_out"] = 1
        found = analysis.report(sessions, draws=50)
        self.assertEqual((found["main"]["pairs"], found["calm"]["pairs"]), (20, 19))

    def test_t_interval(self):
        for freedom, value in ((6, 2.4469), (10, 2.2281), (38, 2.0244), (120, 1.9799)):
            self.assertAlmostEqual(analysis.quantile(freedom), value, 2)
        middle, low, high = analysis.by_t(dict(L1=[1, 2, 3], L2=[2, 3, 4]))
        self.assertAlmostEqual(middle, 2.5)
        self.assertAlmostEqual(high - middle, analysis.quantile(4) * (1 / 6) ** .5)
        self.assertIsNone(analysis.by_t(dict(L1=[1], L2=[1, 2])))

    def test_two_versions_of_the_code_are_refused(self):
        text = made(dict(small=1, large=1)).getvalue().replace("smalllayered", "other", 1).splitlines()
        with self.assertRaisesRegex(ValueError, "more than one version"):
            analysis.load(text)

    def test_no_effect_with_little_noise_speaks_against(self):
        found = analysis.report(analysis.load(made(dict(small=1, large=1), noise=.1)), draws=1000)
        self.assertEqual(found["verdict"], "speaks against an advantage that matters")

    def test_no_effect_with_much_noise_stays_open(self):
        found = analysis.report(analysis.load(made(dict(small=1, large=1), noise=.9, repetitions=3)), draws=1000)
        self.assertEqual(found["verdict"], "inconclusive")

    def test_failures_stay_in_the_tokens(self):
        sessions = analysis.load(made(dict(small=1, large=1), accepted=lambda t, r, s, d: d == analysis.LAYERS or r > 5))
        rows = {(r["size"], r["design"]): r for r in analysis.success(sessions, analysis.LOCAL)}
        self.assertEqual(rows["large", analysis.SLICES]["accepted"], 10)
        self.assertEqual(rows["large", analysis.SLICES]["tokens_per_accepted"], 2 * rows["large", analysis.LAYERS]["tokens_per_accepted"])

    def test_interval_covers_the_truth_about_as_often_as_it_says(self):
        inside = 0
        for seed in range(60):
            found = analysis.compare(analysis.load(made(dict(small=.98, large=.85), noise=.3, seed=seed)), "tokens", analysis.LOCAL, draws=300)
            low, high = found["change_points"][1:]
            inside += low <= .13 <= high
        self.assertGreaterEqual(inside, 48)

    def test_a_session_that_left_its_folder_blocks_the_analysis(self):
        text = made(dict(small=1, large=1)).getvalue().splitlines()
        text[1] = text[1][:-7] + "1,0,0,0"
        with self.assertRaisesRegex(ValueError, "outside"):
            analysis.load(text)


if __name__ == "__main__":
    unittest.main()
