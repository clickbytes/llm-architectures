import unittest

from benchmark.report import render
from benchmark.score import demo, score


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.trials = list(demo(42))

    def test_reports_token_savings_alongside_success_margin_loss(self):
        for trial in self.trials:
            run_id = trial["run_id"]
            if run_id.endswith("-codex-vertical-slice"):
                trial["input_tokens"] = 500
                if "-L1-2-" in run_id:
                    trial["acceptance"] = False
        output = render(score(self.trials, 42, 60))
        self.assertIn("Paired comparisons · 5 percentage point success margin", output)
        self.assertIn("Success change -5.6 pp<br>Token savings / win +38.3%<br>", output)
        self.assertIn("Loss exceeds margin", output)
        self.assertIn("Success change -16.7 pp", output)
        self.assertIn("Success change -33.3 pp", output)
        self.assertIn("Codex − Claude Code success change", output)
        self.assertEqual(output.count("<details"), 11)

    def test_overall_diagnostics_show_cost_wall_outcomes_and_regressions(self):
        output = render(score(self.trials, 42, 60))
        diagnostics = output.split("<caption>Codex diagnostics across all attempts</caption>", 1)[1].split("</table>", 1)[0]
        for value in ("USD / win", "Median wall (s)", "p90 wall (s)", "Regression failures / evaluated",
                      "$0.3000", "<td>18/18</td>", "<td>20.0</td>", "<td>30.0</td>", "<td>0/18</td>",
                      "<td>0/6</td>", "<td>Acceptance 6</td>"):
            with self.subTest(value=value):
                self.assertIn(value, diagnostics)

    def test_sessions_show_request_counts_or_say_unavailable(self):
        for trial in self.trials:
            if "-codex-layered" in trial["run_id"]:
                trial.update(model_requests=None, model_requests_source=None)
        output = render(score(self.trials, 42, 60))
        self.assertIn("Request counts: Codex 54/72, Claude Code 72/72.", output)
        rows = output.split("<caption>Usage by session</caption>", 1)[1].split("</table>", 1)[0]
        self.assertIn('<th scope="row">42-L1-1-codex-layered</th><td>Success</td>'
                      "<td>1,000</td><td>unavailable</td><td>—</td><td>—</td></tr>", rows)
        self.assertIn('<th scope="row">42-L1-1-codex-moduleapps</th><td>Success</td>'
                      "<td>1,000</td><td>8</td><td>receipt</td><td>125</td></tr>", rows)
        self.assertIn('<th scope="row">42-L1-3-claude-code-layered</th><td>Acceptance</td>'
                      "<td>1,000</td><td>8</td><td>stream</td><td>125</td></tr>", rows)
        self.assertNotIn("overhead", output.lower())

    def test_older_scored_reports_render_without_sessions(self):
        report = score(self.trials, 42, 60)
        del report["sessions"]
        self.assertNotIn("Usage by session", render(report))

    def test_missing_telemetry_renders_dashes(self):
        for trial in self.trials:
            trial.update(input_tokens=None, cached_input_tokens=None, output_tokens=None, cost_usd=None)
        report = score(self.trials, 42, 60)
        for cell in report["cells"]:
            cell["all_attempts"]["wall_s"] = None
        output = render(report)
        self.assertIn("Success change +0.0 pp<br>Token savings / win —<br>Within margin", output)
        self.assertIn("<td>0/18</td><td>—</td>", output)
        self.assertIn("<td>—</td><td>—</td><td>—</td><td>—</td>", output)
        self.assertNotIn("<meter", output)

    def test_labels_provenance_and_descriptive_scope(self):
        report = score(self.trials, 42, 60)
        for metadata, label in (
            ({"synthetic": True}, "Synthetic demonstration"),
            ({"synthetic": False, "config_sha256": "a" * 64}, "Captured pilot observations"),
            ({"synthetic": False}, "External data (unverified provenance)"),
            ({"synthetic": False, "config_sha256": "unverified"}, "External data (unverified provenance)"),
        ):
            with self.subTest(metadata=metadata):
                output = render(report | metadata)
                self.assertIn(label, output)
                self.assertIn("This pilot is descriptive", output)

    def test_escapes_external_labels_and_metadata(self):
        report = score(self.trials, 42, 60)
        suspect = '<img src=x onerror="alert(1)">'
        report["config_sha256"] = suspect
        report["seed"] = suspect
        report["seconds"] = suspect
        report["cells"][0]["outcomes"][suspect] = 2
        report["contrasts"][0]["target"] = suspect
        output = render(report)
        self.assertNotIn(suspect, output)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", output)

    def test_timer_overruns_are_retained_even_when_integrity_fails(self):
        for row in self.trials:
            if row["run_id"].endswith("-codex-layered"):
                row["wall_s"] = 60.0
                if "-K1-1-" in row["run_id"]:
                    row.update(wall_s=85.25, integrity=False)
                if "-S2-2-" in row["run_id"]:
                    row.update(wall_s=61.75, stop="timeout")
        report = score(self.trials, 42, 60)
        cell = next(cell for cell in report["cells"]
                    if cell["agent"] == "codex" and cell["architecture"] == "layered")
        self.assertEqual(cell["wall_overrun"], dict(n=2, median=13.5, p90=25.25, max_s=25.25))
        self.assertEqual(cell["outcomes"]["timeout"], 1)
        self.assertEqual(cell["outcomes"]["integrity"], 1)
        self.assertIn("<td>2/18</td><td>25.250</td>", render(report))
