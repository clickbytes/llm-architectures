"""What a mechanical reader would have to open for a local task at each size. No model is involved.

    python -B -m benchmark.pilot_reader > analysis/results/size-reader.csv

The reader finds the route of the card and opens every file whose types are named on the way. `found` is the text that a search for the
quoted route returns and `broad` that of a search for its first word, each line with its path, as the agent's search tool prints them.
"""

import csv
import re
import sys

from benchmark import pilot, tooling

ROUTES = dict(L1="/history", L2="/reservations")


def search(code, pattern):
    return sum(len(name) + 1 + len(str(n)) + 1 + len(line) + 1 for name, text in code.items()
               for n, line in enumerate(text.splitlines(), 1) if re.search(pattern, line))


def rows(commit="HEAD"):
    for size in ("small", "area", "large"):
        for design in pilot.DESIGNS:
            code = tooling.csharp(pilot.sources(design, size, commit))
            for task, route in ROUTES.items():
                opened = tooling.guided(code, route)[2]
                yield dict(size=size, design=design, task=task, lines=sum(text.count("\n") for text in code.values()), files=len(code),
                           opened=len(opened), characters=sum(len(code[name]) for name in opened),
                           found=search(code, f'"{route}'), broad=search(code, route[1:]))


def main():
    found = list(rows())
    writer = csv.DictWriter(sys.stdout, found[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(found)


if __name__ == "__main__":
    main()
