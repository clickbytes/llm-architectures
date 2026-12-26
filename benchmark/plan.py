"""Print a blocked pilot schedule. No model calls or filesystem writes."""

import argparse
import csv
import itertools
import random
import sys

AGENTS = ("codex", "claude-code")
DESIGNS = ("layered", "vertical-slice", "modular-monolith", "moduleapps")
TASKS = ("L1", "L2", "K1", "K2", "S1", "S2")


def schedule(seed):
    rng = random.Random(seed)
    blocks = list(itertools.product(TASKS, range(1, 4)))
    rng.shuffle(blocks)
    for task, repetition in blocks:
        cells = list(itertools.product(AGENTS, DESIGNS))
        rng.shuffle(cells)
        for agent, design in cells:
            yield f"{seed}-{task}-{repetition}-{agent}-{design}", task, repetition, agent, design


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("run_id", "task", "repetition", "agent", "architecture"))
    writer.writerows(schedule(args.seed))
