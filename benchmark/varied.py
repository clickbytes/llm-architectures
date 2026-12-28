"""Many different tasks in the large service, told in business words, each with a reference made by the generator.

A task changes one rule in the specification of one area. The generator then writes the solved service in both designs,
so nobody has to write a reference by hand, and the requests that tell a solved service from an unsolved one come from
the changed specification. The card names no route, file or class, except the address of a new report.

    python -m benchmark.varied cards --seed 23            the drawn tasks as JSON
    python -m benchmark.varied verify --seed 23 --work D  references pass, the unsolved service fails
    python -m benchmark.varied check --task V07 --app A --reference B
"""

import argparse
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmark import growth
from benchmark.growth import Step, phrase, plural

LOCAL = ("limit", "state", "blocked", "maximum", "report")
SPREAD = ("shown", "freeze", "journal")
DRAWN = dict(limit=4, state=4, blocked=3, maximum=3, report=4, shown=2, freeze=2, journal=2)


def article(words):
    return f"{'an' if words[0] in 'aeio' else 'a'} {words}"


def joined(items, word="and"):
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}"


def quoted(states, word="or"):
    return joined([f'"{state}"' for state in states], word)


def said(field):
    """The field in words, without the unit that its name ends with."""
    return phrase(field.prop).removesuffix(" cents")


def names(entity):
    return phrase(entity.name), phrase(plural(entity.name))


def edits(entity):
    return [op for op in entity.operations if op.kind == "edit"]


def edited(op):
    """The words for what an edit changes, as its history entry says them: change phone."""
    verb = "assign" if op.feature.startswith("Assign") else "change"
    return f"{verb} {phrase(op.feature[len(verb) + len(op.entity.name):])}"


def accepted_edit(entity, op, serial):
    """The path and a body that the edit accepts. A key gets a value of its own, because no two rows may share one."""
    _, path, body, _ = op.probes[0]
    keys = {f.name: f for f in entity.fields if f.unique}
    return path, {name: keys[name].good(serial) if name in keys else value for name, value in body.items()}


class Task:
    """One change of the specification. before runs ahead of the generation of code, after adds an operation to it."""

    def __init__(self, kind, area, entity, text, before=None, after=None, probes=None):
        self.kind, self.area, self.entity, self.text = kind, area, entity, " ".join(text.split())
        self.before, self.after, self.probes = before, after, probes
        self.group = "local" if kind in LOCAL else "spread"

    def company(self, solved=True, whole=False):
        """The specification with this change, only its own area unless the whole company is asked for."""
        result = [growth.Stockroom()]
        for text in growth.AREAS.strip().splitlines():
            own = text.startswith(self.area + ": ")
            if own or whole:
                area = growth.Area(text, self.before and (lambda a: self.before(self.find(a))) if own and solved else None)
                if own and solved and self.after:
                    self.after(self.find(area))
                result.append(area)
        return result

    @property
    def testable(self):
        """Whether the change shows and the requests of the generator can reach it."""
        entity = self.find(self.company(False)[1])
        if self.kind == "freeze":
            return set(entity.frozen) != set(entity.states[1:])
        if self.kind == "state":  # The generator walks to the new state without the name that this step asks for.
            return entity.guards.get(self.text.split('"')[1]) != "late"
        return True

    def find(self, area):
        return next(e for e in area.entities if e.name == self.entity)

    def script(self):
        """The requests of the changed specification and those aimed at the change."""
        area = self.company()[1]
        return area.script() + (self.probes(self.find(area)) if self.probes else [])


def limits(area, entity):
    """A lower maximum of a number or a text that only the creation takes."""
    for field in entity.entered:
        if field.name in ("units", "quantity", "capacity") or not (field.kind == "text" or field.kind == "int" and field.high):
            continue
        if field.kind == "int" and (field.high < 20 or field.high in (100, 28, 27)):
            continue
        if any(field.prop in op.feature for op in edits(entity)) or field.high < 20:
            continue
        lower = field.high * 6 // 10
        lower -= lower % (10 if lower >= 50 else 1)
        one, _ = names(entity)
        text = field.kind == "text"

        def before(found, name=field.name, lower=lower):
            next(f for f in found.fields if f.name == name).high = lower

        def probes(found, name=field.name, lower=lower, text=text):
            """The largest value that is still allowed."""
            steps = found.parent.fresh() if found.parent else []
            return [*steps, Step("POST", found.route, found.example(900) | {name: "x" * lower if text else lower}, 201, found.name)]

        yield Task("limit", area.name, entity.name, f"""
            The {said(field)} of a new {one} may {"have" if text else "be"} at most {lower}{" characters" if text else ""}. So far
            {field.high} was the limit. Refuse a {"longer text" if text else "larger number"} with 400 like every other invalid
            value.""", before, probes=probes)


def states(area, entity):
    """A step that becomes possible from one more state."""
    for group, moves in entity.groups:
        move = moves[0]
        if len(moves) > 1 or move.draws:
            continue
        for state in entity.live:
            if state in move.sources or state == move.target:
                continue
            one, _ = names(entity)

            def before(found, verb=move.verb, state=state):
                step = next(m for m in found.moves if m.verb == verb)
                step.sources = (*step.sources, state)

            yield Task("state", area.name, entity.name, f"""
                The step "{move.verb}" of {article(one)} must also be possible in the state "{state}". So far it is possible
                only in the state {quoted(move.sources)}. Everything else about this step stays as it is.""", before)


def parents(area, entity):
    """No new row below a parent that has reached its end."""
    parent = entity.parent
    if not parent or entity.draws or entity.blocked or not (parent.final or parent.states[-1:]):
        return
    closed = parent.final or parent.states[-1:]
    one, _ = names(entity)

    def before(found):
        found.blocked = True

    def probes(found):
        """Every state in which the parent is closed, not only the first."""
        steps = []
        for n, state in enumerate(closed):
            steps += [*found.parent.reach(found.parent.path_to(state)), Step("POST", found.route, found.example(900 + n), 409)]
        return steps

    yield Task("blocked", area.name, entity.name, f"""
        Do not accept a new {one} for {article(names(parent)[0])} in the state {quoted(closed)}.
        Answer 409 in that case. An unknown {names(parent)[0]} is still answered with 404.""", before, probes=probes)


def maxima(area, entity):
    parent = entity.parent
    if not parent or entity.draws or entity.maximum:
        return
    most = 3
    one, many = names(entity)
    done = f" that are not {quoted(entity.final)}" if entity.final else ""

    def before(found):
        found.maximum = most

    def probes(found):
        """One that has reached its end does not count."""
        if not found.final:
            return []
        steps = found.parent.fresh()
        for _ in range(most - 1):
            steps += found.fresh(parent=False)
        steps += [*found.reach(found.path_to(found.final[0]), parent=False), *found.fresh(parent=False)]
        return [*steps, Step("POST", found.route, found.example(900), 409)]

    yield Task("maximum", area.name, entity.name, f"""
        {article(names(parent)[0]).capitalize()} may have at most {most} {many}{done}. Refuse one more with 409.
        Do not touch those that exist.""", before, probes=probes)


def reports(area, entity):
    """A small report that the entity does not have yet. Its address has to be told."""
    have = {op.kind for op in entity.operations}
    one, many = names(entity)

    def add(make):
        def after(found):
            op = make(found)
            found.operations.append(op)
        return after

    if "FindLatest" not in have:
        yield Task("report", area.name, entity.name, f"""
            Add GET {entity.route}/latest. It answers with the {one} that was created last, in the same form in which one
            appears in the list of all {many}, and with 404 when there is none.""", after=add(lambda e: e.latest()))
    if "CountPerState" not in have:
        yield Task("report", area.name, entity.name, f"""
            Add GET {entity.route}/states. It answers with an array that says how many {many} are in each state, for example
            [{{"state":"{sorted(entity.states)[0]}","count":2}}], sorted by the name of the state. Leave out states without
            any.""", after=add(lambda e: e.states_overview()))
    if entity.parent and f"CountFor{entity.parent.name}" not in have:
        path = entity.below_parent()[0].replace(":long", "")
        yield Task("report", area.name, entity.name, f"""
            Add GET {path}/count. It answers with the number of {many} of this {names(entity.parent)[0]} in any state,
            for example {{"count":2}}, and with 404 for an unknown {names(entity.parent)[0]}.""",
                   after=add(lambda e: e.count_for_parent()))


def summaries(area, entity):
    """One more field wherever the short form appears."""
    order = [f.name for f in entity.fields]
    first, last = order.index(entity.shown[0].name), order.index(entity.shown[-1].name)
    many = names(entity)[1]
    short = [op for op in entity.operations if any("Summary(" in line or "Summary>" in line for line in op.body)]
    if len(short) < 3:
        return
    for field in entity.entered:
        # A field at either end would change the order of rows, which the generator takes from the ends.
        if field in entity.shown or not first < order.index(field.name) < last:
            continue

        def before(found, name=field.name):
            found.shown = [f for f in found.fields if f in found.shown or f.name == name]

        yield Task("shown", area.name, entity.name, f"""
            Wherever {many} appear in their short form, as in the list of all {many}, each must also show "{field.name}"
            as the full answer for a single one does. This holds for every answer that uses the short form.""", before)


def freezes(area, entity):
    if entity.edit_only_first or len(edits(entity)) < 2 or entity.kind == "stock" or not entity.frozen:
        return
    one, _ = names(entity)
    what = quoted(sorted(edited(op) for op in edits(entity)), "and")

    def before(found):
        found.edit_only_first = True

    def probes(found):
        steps = []
        for op in edits(found):
            for state in found.states[1:]:
                path, body = accepted_edit(found, op, 700 + len(steps))
                steps += [*found.reach(found.path_to(state)), Step("PUT", path, body, 409)]
        return steps

    yield Task("freeze", area.name, entity.name, f"""
        The single data of {article(one)} may be changed only while it is in the state "{entity.states[0]}". This concerns
        the actions {what}. Refuse them in any other state with 409.""", before, probes=probes)


def journals(area, entity):
    if not entity.has_log or entity.log_edits or len(edits(entity)) < 2:
        return
    if not any(op.kind == "ListHistory" for op in entity.operations):
        return
    one, _ = names(entity)
    actions = sorted(edited(op) for op in edits(entity))

    def before(found):
        found.log_edits = True

    def probes(found):
        steps = []
        for op in edits(found):
            path, body = accepted_edit(found, op, 700 + len(steps))
            steps += [*found.fresh(), Step("PUT", path, body, 204), Step("GET", f"{found.route}/<{found.name}>/history", None, 200)]
        return steps

    yield Task("journal", area.name, entity.name, f"""
        The history of {article(one)} must also hold every accepted change of its single data, written like the entries
        it already has. The action of the entry is {quoted(actions)}.""", before, probes=probes)


MAKERS = dict(limit=limits, state=states, blocked=parents, maximum=maxima, report=reports, shown=summaries, freeze=freezes,
              journal=journals)


def catalogue(seed):
    """The drawn tasks {V01: Task}, every one from an area of its own."""
    rng = random.Random(seed)
    company = growth.specification()[1:]
    chosen, used = [], set()
    for kind, wanted in DRAWN.items():
        found = [task for area in company for entity in area.entities for task in MAKERS[kind](area, entity)]
        rng.shuffle(found)
        for task in found:
            if wanted and task.area not in used and task.testable:
                used.add(task.area)
                chosen.append(task)
                wanted -= 1
    rng.shuffle(chosen)
    return {f"V{n:02d}": task for n, task in enumerate(chosen, 1)}


def prompts(seed, common):
    return {name: f"{common.strip()}\n\n{task.text}\n" for name, task in catalogue(seed).items()}


def plan(seed, repetitions=1):
    """Pairs of both designs in random order. A series that runs out of money stops between pairs."""
    from hashlib import sha256
    rng = random.Random(seed)
    for repetition in range(1, repetitions + 1):
        order = list(catalogue(seed).items())
        rng.shuffle(order)
        for name, task in order:
            designs = list(growth.DESIGNS)
            rng.shuffle(designs)
            for design in designs:
                run = sha256(f"{seed}-{name}-{repetition}-{design}-varied".encode()).hexdigest()[:8]
                yield dict(run=run, task=name, repetition=repetition, design=design, size="large", kind=task.kind,
                           group=task.group, catalogue=seed)


def alike(one, two):
    """Same status and same content. The order of the fields in an object does not matter."""
    def content(data):
        try:
            return json.loads(data)
        except ValueError:
            return data
    return one[0] == two[0] and content(one[1]) == content(two[1])


def differences(app, reference, task):
    """Requests that the submission answers unlike the reference, or the reference unlike its specification."""
    wrong, asked = [], 0
    with growth.Service(app) as one, growth.Service(reference) as two:
        for step in task.script():
            asked += 1
            try:
                b = two.perform(step)
            except KeyError as error:
                raise ValueError(f"the reference saved nothing for {error} at {step.method} {step.path}")
            if step.expect is not None and b[0] != step.expect or b[0] >= 500:
                raise ValueError(f"reference: {step.method} {step.path} {step.body}: {b[0]}, specified {step.expect}")
            try:
                a = one.perform(step)
            except (KeyError, ValueError) as error:
                wrong.append(f"{step.method} {step.path}: {error!r}")
                continue
            if not alike(a, b):
                wrong.append(f"{step.method} {step.path} {step.body}: {a} instead of {b}")
    return asked, wrong


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["cards", "verify", "check", "plan"])
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--task")
    parser.add_argument("--app", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--work", type=Path, help="folder outside the checkout for verify")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--only", nargs="+", help="verify only these tasks")
    args = parser.parse_args()
    tasks = {name: task for name, task in catalogue(args.seed).items() if not args.only or name in args.only}
    if args.action == "cards":
        print(json.dumps({name: dict(kind=t.kind, area=t.area, entity=t.entity, text=t.text) for name, t in tasks.items()}, indent=1))
    elif args.action == "plan":
        print(json.dumps(list(plan(args.seed, args.repetitions)), indent=1))
    elif args.action == "check":
        asked, wrong = differences(args.app, args.reference, tasks[args.task])
        print(json.dumps(dict(requests=asked, different=len(wrong), first=wrong[:10]), indent=1))
        return 1 if wrong else 0
    else:
        with ThreadPoolExecutor(args.jobs) as pool:
            bad = 0
            for name, line in pool.map(lambda item: verified(*item, args.work), tasks.items()):
                bad += "OK" not in line
                print(name, tasks[name].kind, line, flush=True)
        return 1 if bad else 0
    return 0


def changes(task, design):
    """Files of the area that the change touches, for a design."""
    old, new = (growth.generate(design, specified=task.company(solved)) for solved in (False, True))
    return sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))


def build(files, folder):
    from benchmark import pilot
    growth.write(files, folder / "source")
    if not pilot.publish(folder / "source", folder, folder.parent.parent):
        raise SystemExit(f"{folder} does not build")
    return folder / "app/Stockroom.dll"


def verified(name, task, work):
    """The reference of the other design passes, the unsolved service of both designs fails."""
    apps = {}
    for design in growth.DESIGNS:
        for solved in (False, True):
            folder = work / name / f"{design}-{'solved' if solved else 'unsolved'}"
            folder.mkdir(parents=True)
            apps[design, solved] = build(growth.generate(design, specified=task.company(solved)), folder)
    layers, slices = growth.DESIGNS
    try:
        asked, wrong = differences(apps[slices, True], apps[layers, True], task)
    except ValueError as error:
        return name, f"BAD {error}"
    missed = [design for design in growth.DESIGNS if not differences(apps[design, False], apps[layers, True], task)[1]]
    verdict = "OK" if not wrong and not missed else "BAD"
    return name, (f"{verdict} requests={asked} differences={wrong[:3]} unsolved passes={missed} "
                  f"files={[len(changes(task, d)) for d in growth.DESIGNS]}")


if __name__ == "__main__":
    sys.exit(main())
