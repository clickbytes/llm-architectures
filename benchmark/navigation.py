"""Count the reading steps before an edit and price them at the measured client overhead. A model without an agent.

A session first reads, one request per step, then makes the same number of working requests in
every design. Every request sends the overhead H again and the whole history so far.

Readers:
  follow  searches for the route, opens its file, then opens in one step every file that declares a
          type named by the last step. It stops when no name is new.
  hit     does the same, but the line that the search printed counts as read, so the types it names
          open together with the route's file.
  single  opens the files of follow one per step.
  *_stop  do the same and stop once every file that the reference patch edits is open. They
          know when to stop, which an agent does not.
  whole   opens every C# file in one step.
  list    lists the files in one step and opens all in the next.
  tool    asks `stockroom read` for the route and for `startup` in one step.
"""

import argparse
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmark import tooling
from benchmark.context_cost import Counter, vocabulary

# Measured H per request with the prompt of L1, see OVERHEAD.md.
OVERHEAD = {"Claude Code, Sonnet 5.6": 4985, "Codex, pinned": 9111, "Codex, default": 12624}
LOCAL = ("L1", "L2")


def names(text, declared):
    return {word for word in re.findall(r"\w+", text) if word in declared}


def implementers(found, code):
    """Types whose base list names one of the found types, such as the handler of a message."""
    return {name for text in code.values() for name, header in tooling.DECLARED.findall(text)
            if found & set(re.findall(r"\w+", header.partition(":")[2]))}


def follow(files, path, edited=None, hit=False):
    """Return the files opened in each step after the search. Stop early once every edited file is open.

    With hit, the first step also opens the files of the types that the matching statement names.
    """
    code, declared = tooling.csharp(files), tooling.types(files)
    statements, wanted = {}, tooling.literal(path)
    while wanted and not statements:
        for name, text in code.items():
            for match in re.finditer(r'"(/[^"\s]*)"', text):
                if tooling.literal(match[1]) == wanted:
                    statements[name] = text[text.rfind("\n", 0, match.start()) + 1:text.index(";", match.end())]
        wanted = wanted.rpartition("/")[0]
    if not statements:
        raise ValueError(f"no route matches {path}")
    steps, opened = [sorted(statements)], set(statements)
    # The route file may map other routes, so only the matching statement leads on.
    known = names(" ".join(statements.values()), declared)
    known |= implementers(known, code)
    if hit:
        named = {f for t in known for f in declared[t]} - opened
        opened |= named
        steps = [sorted(opened)]
        known |= {n for f in named for n in names(code[f], declared)}
    while edited is None or not edited <= opened:
        # Types in files that are already open cost no request, but their names lead on.
        while True:
            more = {n for t in known if declared[t] <= opened for f in declared[t] for n in names(code[f], declared)}
            if more <= known:
                break
            known |= more
        step = {f for t in known for f in declared[t]} - opened
        if not step:
            break
        opened |= step
        steps.append(sorted(step))
        known |= {n for f in step for n in names(code[f], declared)}
    if edited and not edited <= opened:
        steps.append(sorted(edited - opened))  # Nothing names them, so another search has to.
    return steps


def total(overhead, results, work, call=100, output=300, logs=700):
    """All tokens of a session that receives the given reading results and then does the common work."""
    history = spent = 0
    for sent, received in [(call, result) for result in results] + [(output, logs)] * work:
        spent += overhead + history + sent
        history += sent + received
    return spent


def readings(files, path, edited, count, tool=None):
    """Tokens received in each reading step, per reader."""
    code = tooling.csharp(files)
    edited = edited & set(code)  # a patch can also add files
    size = {name: count(text) for name, text in code.items()}
    hits = count(tooling.guided(files, path)[0])
    found = {}
    for end, goal in (("", None), ("_stop", edited)):
        steps = follow(files, path, goal)
        for reader, way in (("follow", steps), ("hit", follow(files, path, goal, hit=True)),
                            ("single", [[f] for step in steps for f in step])):
            found[reader + end] = [hits] + [sum(size[f] for f in step) for step in way]
    found["whole"] = [sum(size.values())]
    found["list"] = [count("".join(f"{name}\n" for name in sorted(code))), sum(size.values())]
    if tool is not None:
        found["tool"] = [tool]
    return found


def ask(program, folder, build, path):
    """Source that the project's command prints for a route and for startup."""
    def one(route):
        done = subprocess.run(["dotnet", str(program), "read", route], cwd=folder, capture_output=True, check=True,
                              env=tooling.os.environ | {"STOCKROOM_BUILD": str(build)})
        return done.stdout.decode("utf-8").replace("\r\n", "\n")
    return one(path) + one("startup")


def written(files, path):
    """The route of a card as the source writes it, with parameter types."""
    return tooling.guided(files, path)[4]


def report(args):
    ranks = vocabulary(args.vocab / "o200k_base.tiktoken", "o200k_base")
    count = lambda text: Counter("o200k_base", ranks).count(text.encode())
    cards, common = tooling.cards((tooling.ROOT / "benchmark/tasks.md").read_text(encoding="utf-8"))
    edited = json.loads(args.edited.read_text(encoding="utf-8"))
    services = {design: tooling.committed(args.commit, design) for design in edited}
    routes = {key: tooling.queries(card, common)["route"].split() for key, card in cards.items()}

    def cell(design, key, copies):
        files, (verb, path), printed = services[design], routes[key], None
        if args.stockroom and copies == 1:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                tooling.write_copy(Path(folder) / "service", files)
                printed = count(ask(args.stockroom, Path(folder) / "service", Path(folder) / "build", f"{verb} {written(files, path)}"))
        grown = tooling.grow(files, copies, "distinct")
        return design, key, copies, readings(grown, path, set(edited[design][key]), count, printed)

    jobs = [(d, k, c) for c in args.copies for d in edited for k in cards]
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(lambda job: cell(*job), jobs))
    for design, key, copies, found in rows:
        yield dict(table="steps", design=design, card=key, copies=copies,
                   **{reader: dict(steps=len(got), tokens=sum(got)) for reader, got in found.items()})
    cells = {(design, key, copies): found for design, key, copies, found in rows}
    for copies in args.copies:
        for client, overhead in OVERHEAD.items():
            for work in args.work:
                bills = {design: {reader: sum(total(overhead, cells[design, key, copies][reader], work) for key in LOCAL)
                                  for reader in cells[design, "L1", copies]} for design in edited}
                # Source S read at once costs S in each later request, so its price is linear in S.
                even = {d: {r: round((bills[d][r] / len(LOCAL) - total(overhead, [0], work)) / work)
                            for r in ("follow", "hit")} for d in edited}
                yield dict(table="session", copies=copies, client=client, work=work, service_worth_searching=even,
                           tokens={d: {r: b // len(LOCAL) for r, b in bill.items()} for d, bill in bills.items()},
                           slices_save_pct={r: round(100 * (1 - bills["vertical-slice"][r] / b), 1)
                                            for r, b in bills["layered"].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vocab", type=Path, required=True, help="directory with o200k_base.tiktoken")
    parser.add_argument("--edited", type=Path, required=True, help="JSON {design: {card: [edited files]}}, private")
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--stockroom", type=Path, help="published stockroom.dll")
    parser.add_argument("--copies", type=int, nargs="+", default=[1, 2, 4, 8, 16])
    parser.add_argument("--work", type=int, nargs="+", default=[4, 5, 6, 8, 16], help="requests after reading")
    parser.add_argument("--jobs", type=int, default=6)
    for row in report(parser.parse_args()):
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
