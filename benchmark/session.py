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
        start = time.monotonic()
        try:
            result = subprocess.run(argv, input=prompt, stdout=events, stderr=errors,
                                    timeout=seconds, check=False)
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - start
            if cancel is not None:
                cancel()
            return Timing("timeout", elapsed, None)
        except BaseException:
            if cancel is not None:
                cancel()
            raise
        elapsed = time.monotonic() - start
        if elapsed > seconds:
            return Timing("timeout", elapsed, result.returncode)
        return Timing("submitted" if result.returncode == 0 else "agent_error",
                      elapsed, result.returncode)
