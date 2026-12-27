"""Exercise the schedule with local fake transports and no provider access."""

import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

from benchmark import controller, replay, run
from benchmark.manifest import digest
from benchmark.plan import DESIGNS, schedule


# Use a separate process to test OS-level termination while stdout is active.
STREAM = r"""
import json, sys, time
agent, mode, limit = sys.argv[1:]
assert sys.stdin.buffer.read() == b'synthetic prompt\n'
def send(**event):
    print(json.dumps(event), flush=True)
if agent == "codex":
    send(type="thread.started", thread_id="synthetic")
    send(type="turn.started")
else:
    send(type="system", subtype="init")
start = time.monotonic()
limit = float(limit)
# Reserve startup headroom for scheduling stalls on shared runners.
duration = {"submit": .5, "timeout": 1.5, "error": .25}[mode] * limit
for seq in range(60):
    send(type="progress", sequence=seq, elapsed=time.monotonic() - start)
    time.sleep(max(0, duration * (seq + 1) / 60 - (time.monotonic() - start)))
if mode == "error":
    print("synthetic transport failure", file=sys.stderr)
    sys.exit(7)
if agent == "codex":
    send(type="turn.completed", usage=dict(input_tokens=50, cached_input_tokens=20,
                                          output_tokens=10, reasoning_output_tokens=3))
else:
    send(type="result", usage=dict(input_tokens=20, cache_read_input_tokens=20,
                                 cache_creation_input_tokens=10, output_tokens=10))
"""


def exercise(root, seconds):
    (root / "fake-checkout").mkdir()
    rows = [dict(run_id=key, task=task, repetition=rep, agent=agent, design=design,
                 prompt_sha256=digest(b"synthetic prompt\n"))
            for key, task, rep, agent, design in schedule(42)]
    files = {"Stockroom.csproj": b"fixture", "Program.cs": b"fake"}
    sources = {name: digest(data) for name, data in files.items()}
    manifest = dict(series="E001", seed=42, commit="1" * 40, trials=rows,
                    public_probe=digest(b"probe"), sources={d: sources for d in DESIGNS})
    manifest_path = root / "manifest.json"
    controller.record(manifest_path, manifest)
    frozen = (manifest, controller.fingerprint(manifest_path))
    config = digest(b"synthetic soak")
    largest_gap = 0.0
    outcomes = {"submitted": 0, "timeout": 0, "agent_error": 0}
    with (patch.object(run, "ROOT", root / "fake-checkout"),
          patch.object(run, "verify_inventory", return_value=frozen),
          patch.object(replay, "verify_inventory", return_value=frozen),
          patch.object(run, "verified_inputs", return_value=(
              {Path(k): v for k, v in files.items()}, b"synthetic prompt\n")),
          patch.object(run, "verified_file", return_value=b"probe")):
        for i, trial in enumerate(rows, 1):
            folder = root / trial["run_id"]
            run.prepare(manifest_path, destination=folder, run_id=trial["run_id"])
            mode, expected = {1: ("submit", "submitted"), 2: ("timeout", "timeout"),
                              3: ("error", "agent_error")}[trial["repetition"]]
            cancel = Mock()

            @contextmanager
            def provision(agent, workspace, probe):
                yield controller.Transport((sys.executable, "-B", "-c", STREAM, agent,
                                            mode, str(seconds)), cancel)

            timing = controller.dispatch(manifest_path, folder, seconds, provision,
                                         synthetic=True, config_sha256=config)
            events = list(map(json.loads, (folder / "events.jsonl").read_bytes().splitlines()))
            progress = [e["sequence"] for e in events if e["type"] == "progress"]
            times = [e["elapsed"] for e in events if e["type"] == "progress"]
            gaps = [b - a for a, b in zip(times, times[1:])]
            largest_gap = max(largest_gap, max(gaps, default=0))
            if timing.stop != expected or cancel.call_count != int(expected == "timeout"):
                raise AssertionError((trial["run_id"], expected, timing, cancel.call_count,
                                      len(progress), times[-1:], max(gaps, default=0)))
            if not progress or progress != list(range(len(progress))):
                raise AssertionError("stream gap")
            outcomes[timing.stop] += 1
            grade = True if expected == "submitted" else None
            controller.record(folder / "result.json", dict(run_id=trial["run_id"], wall_s=timing.wall_s,
                stop=timing.stop, integrity=True, workspace_sha256=controller.seal(folder / "workspace"), cost_usd=None, built=grade, acceptance=grade, regression=grade))
            if i % 8 == 0:
                print(f"Completed {i} synthetic trials, {outcomes}, max event gap {largest_gap:.2f}s", flush=True)

        report = replay.replay(root, seconds, None)
        if not report["synthetic"] or len(report["cells"]) != 8:
            raise AssertionError("synthetic provenance lost")
        for cell in report["cells"]:
            totals = cell["efficiency"]["all"]
            if (totals["token_coverage"], totals["successes"], totals["tokens_per_success"]) != (6, 6, None):
                raise AssertionError("partial usage incorrectly scored")
        # Add synthetic independent evidence for every interruption, then replay.
        for trial in rows:
            if trial["repetition"] != 1:
                controller.record(root / trial["run_id"] / "ledger.json", dict(run_id=trial["run_id"],
                    source="provider-bill", covers_open_request=True, input_tokens=25, output_tokens=5))
        settled = replay.replay(root, seconds, None)
        for cell in settled["cells"]:
            if cell["efficiency"]["all"]["tokens_per_success"] != 120:
                raise AssertionError("failed attempts lost from numerator")
        return outcomes


class SoakTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("STOCKROOM_SOAK") == "1", "opt in to full real-clock schedule")
    def test_schedule(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(exercise(Path(root).resolve(), 60),
                             dict(submitted=48, timeout=48, agent_error=48))
