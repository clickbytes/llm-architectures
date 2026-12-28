"""Verify Git exclusions without ever staging credentials or private data."""

import subprocess
import unittest

from benchmark.manifest import ROOT


class PublicationTests(unittest.TestCase):
    def test_trial_material_is_private_and_sources_are_visible(self):
        private = {
            "scratch/E000/config.json", "export/E001/manifest.json",
            "x/CAL-codex-moduleapps/workspace/Program.cs", "CAL-claude-code-layered/public/baseline.py",
            "tmp/42-L1-3-codex-layered/workspace/Stockroom.csproj",
            "tmp/-1-S2-2-claude-code-modular-monolith/workspace/Program.cs",
            "tmp/attempt.json", "scratch/trial.json", "ledger.json", "timing.json",
            "scratch/grade-2.json", "evaluator.json", "tmp/prompt.txt",
            "benchmark/private/acceptance.py", "benchmark/holdout/contract.json",
            "benchmark/runs/01/trial.json", "benchmark/reference-solutions/fix.cs",
            "benchmark/workspaces/CAL/Program.cs", "scratch/trials.jsonl",
            "reports/private/trace.txt", "datasets/raw/answers.csv", "results/raw/result.json",
            "artifacts/publish/app.dll", "test/events.jsonl", "runs/fixture/changes.patch",
            "output/stock.db-wal", "stock.db-shm", "private.sqlite3", "archive.sqlite-journal",
            "project/bin/Test.dll", "project/obj/Generated.cs", "TestResults/run.trx",
            ".env", "docker/.env.local", "config/dev.pem", ".codex/auth.json",
            ".claude/settings.local.json", ".researchgraph/session.json", ".codegraph/index.db",
        }
        public = {
            ".env.example", ".env.dev.example", "docker/compose.yaml",
            "benchmark/score.py", "benchmark/tasks.md", "data/curated.csv",
            "reports/aggregate.md", "build/BRIEF.md", "build/paper.md",
            "implementations/dotnet/moduleapps/application.json",
            ".github/workflows/stockroom.yml",
        }
        files = "\0".join(sorted(private | public)) + "\0"
        for ignore_case in ("false", "true"):
            with self.subTest(ignore_case=ignore_case):
                result = subprocess.run(
                    ["git", "-c", "core.excludesFile=", "-c", f"core.ignorecase={ignore_case}",
                     "check-ignore", "--no-index", "--stdin", "-z"],
                    cwd=ROOT, input=files.encode(), capture_output=True, check=True)
                self.assertEqual(private, set(result.stdout.decode().rstrip("\0").split("\0")))

    def test_no_tracked_files_match_repository_exclusions(self):
        tracked = subprocess.check_output(
            ["git", "ls-files", "-ci", "--exclude-per-directory=.gitignore"], cwd=ROOT)
        self.assertEqual(tracked, b"")
