"""Time a single foreground controller process and retain partial traces.

The supplied process must already own an isolated execution environment.
This module provides timekeeping and file capture, not host isolation.
"""

import math
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Timing:
    stop: str
    wall_s: float
    returncode: int | None
    started_ns: int
    stopped_ns: int


def capture(argv, prompt, folder, seconds, *, cancel=None):
    """Run a trusted foreground transport. Never accept argv from a trial file.

    On expiration the local process is reaped before calling the external
    cancellation function. If cancellation fails, propagate the failure so a
    controller cannot proceed with another trial under uncertain isolation.
    """
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("invalid session limit")
    if not argv or not Path(argv[0]).is_absolute():
        raise ValueError("transport executable must have an absolute path")
    if not isinstance(prompt, bytes) or not prompt:
        raise ValueError("missing prompt bytes")
    with (folder / "events.jsonl").open("xb") as events, (folder / "stderr.log").open("xb") as errors:
        started = time.monotonic_ns()
        try:
            with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=events, stderr=errors) as process:
                try:
                    remaining = seconds - (time.monotonic_ns() - started) / 1e9
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(argv, seconds)
                    try:
                        process.communicate(prompt, timeout=remaining)
                    except subprocess.TimeoutExpired:
                        # Some OS wait APIs round down. Output already goes to files,
                        # so after stdin delivery we can wait without pipe deadlock.
                        while True:
                            left = seconds - (time.monotonic_ns() - started) / 1e9
                            if left <= 0:
                                raise
                            try:
                                process.wait(timeout=left)
                                break
                            except subprocess.TimeoutExpired:
                                continue
                    code = process.returncode
                except BaseException:
                    process.kill()
                    process.wait()
                    raise
        except subprocess.TimeoutExpired:
            code = None
        except BaseException:
            if cancel is not None:
                cancel()
            raise
        stopped = time.monotonic_ns()
        elapsed = (stopped - started) / 1e9
        if code is None or elapsed > seconds:
            if cancel is not None:
                cancel()
            stop = "timeout"
        else:
            stop = "submitted" if code == 0 else "agent_error"
        return Timing(stop, elapsed, code, started, stopped)
