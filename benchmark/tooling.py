"""Count what navigation and log tools print against the text they could replace.

No agent and no model runs. Tokens printed are not tokens used: a session re-sends
earlier output, and an extra call adds a request. See TOOLING.md for the rules.
Sources come from one commit and are copied, enlarged and indexed under --work.
"""

import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import unicodedata
from collections import Counter as Tally
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from itertools import takewhile
from os.path import commonprefix
from pathlib import Path

from benchmark.context_cost import CHECKSUMS, Counter, vocabulary
from benchmark.plan import DESIGNS
from benchmark.scale import BASE, session, sizes

ROOT = Path(__file__).resolve().parents[1]
QUIET = {"NO_COLOR": "1", "DO_NOT_TRACK": "1", "CODEGRAPH_TELEMETRY": "0", "CODEGRAPH_NO_DAEMON": "1",
         "CODEGRAPH_NO_UPDATE_CHECK": "1", "RTK_TELEMETRY_DISABLED": "1"}
# A command per tool, run in the directory of the copy. {query} takes each query of a card in turn,
# {route} only its route, {endpoint} that route as the source writes it and {symbol} the type that the
# route names. Finding either of the last two takes a search. A command without these runs once per
# copy. {copy} and {design} are always known. --tool adds one from the command line.
TOOLS = {
    "explore": ["{codegraph}", "explore", "-p", "{copy}", "{query}"],
    "context": ["{codegraph}", "context", "-p", "{copy}", "{query}"],
    "query": ["{codegraph}", "query", "-p", "{copy}", "{query}"],
    "node": ["{codegraph}", "node", "-p", "{copy}", "{symbol}"],
    "callers": ["{codegraph}", "callers", "-p", "{copy}", "{symbol}"],
    "impact": ["{codegraph}", "impact", "-p", "{copy}", "{symbol}"],
    "files": ["{codegraph}", "files", "-p", "{copy}"],
}
SCALED = ("explore", "query")  # tools that also run on enlarged copies, besides those from --tool
# The project's own command, with --stockroom. It compiles the service, which enlarged copies do not allow.
OWN = {
    "read": ["{stockroom}", "read", "{endpoint}"],
    "read, route of the card": ["{stockroom}", "read", "{route}"],
    "startup": ["{stockroom}", "read", "startup"],
    "read and startup": ["{stockroom}", "read", "{endpoint}", "&&", "{stockroom}", "read", "startup"],
}
TWO_LINES = ("This service has a CodeGraph index. Before opening files run\n"
             'codegraph explore "<symbols, route or question>" and treat the source it prints as read.\n')
OWN_LINES = ("Before opening files run stockroom read 'VERB PATH' with the route as the source writes it.\n"
             "stockroom read startup prints schema and registration. Treat the source they print as read.\n")

# --- cards -------------------------------------------------------------------

ROUTE = re.compile(r"\b(GET|POST) (/[\w/{}-]*)")


def cards(text):
    """Task cards as {id: {title, first, card}} plus the common instructions."""
    common, *parts = re.split(r"^## ([LKS]\d) \S+ (.*)\n",
                              text.split("## Common instructions")[1], flags=re.M)
    flat = [" ".join(p.split()) for p in parts]
    found = {key: {"title": title, "first": re.match(r".+?\.(?=\s|$)", body)[0], "card": body}
             for key, title, body in zip(flat[::3], flat[1::3], flat[2::3])}
    return found, " ".join(common.split())


def route(text, common):
    """First route in the text, else the common route whose segment best matches a word of it."""
    own = ROUTE.search(text)
    if own:
        return own.groups()
    words = re.findall(r"[a-z]+", text.lower())
    return max(ROUTE.findall(common), key=lambda r: max(
        len(commonprefix((segment, word))) for segment in re.findall(r"[a-z]+", r[1]) for word in words))


def queries(card, common):
    """Three fixed queries that need no knowledge of the service."""
    title = f"{card['title']}. {card['first']}"
    return {"title": title, "route": " ".join(route(title, common)), "card": f"{card['title']}. {card['card']}"}


# --- sources and synthetic growth --------------------------------------------

DECLARED = re.compile(r"\b(?:class|record|interface|struct|enum) (\w+)([^{;]*)")
NAMESPACE = re.compile(r"^namespace (\w+);", re.M)
TOKEN = re.compile(r'"/[^"\s]*"|"stock\.\w+"|\bStorage\.(?:Open|Sql)\b|[A-Za-z_]\w*')
COMMON = {"Reply", "DbSession"}  # infrastructure that a grown service would not repeat
REPLY = re.compile(r"^public sealed record Reply\b.*?^}\n", re.M | re.S)
HELPERS = re.compile(r"^    internal static (?:SqliteConnection Open|SqliteCommand Sql)\b.*?^    }\n\n?", re.M | re.S)
NOUNS = """Room Seat Ticket Vehicle Parcel Voucher Locker Meter Badge Desk Court Boat Bike Tool Crate
Pallet Truck Driver Shift Nurse Bed Ward Lab Sample Kit Drug Vaccine Course Exam Tutor Book Album
Film Stage Venue Guest Tour Flight Gate Cabin Berth Ferry Train Coach Wagon Plot Field Crop Seed
Tree Well Pump Valve Cable Router License Domain Quota Lease Permit Invoice Refund Coupon""".split()
SWAP = dict(pair.split(":") for pair in """stock:shelf history:journal reservation:claim reservations:claims
reserve:claim reserved:claimed lookup:find complete:close movement:entry balance:level created:added sku:code
quantity:amount qty:amt units:pieces available:free availability:freedom cancel:revoke dispatch:release
warehouse:depot inventory:ledger active:open""".split())


def committed(commit, design):
    """Project files of one design at a commit, with LF line endings."""
    data = subprocess.check_output(["git", "archive", f"{commit}:implementations/dotnet/{design}"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {m.name: archive.extractfile(m).read().decode("utf-8").replace("\r\n", "\n")
                for m in archive if m.isfile()}


def csharp(files):
    return {path: text for path, text in files.items() if path.endswith(".cs")}


def types(files):
    """Declared type names as {name: files}."""
    found = defaultdict(set)
    for path, text in csharp(files).items():
        for name, _ in DECLARED.findall(text):
            found[name].add(path)
    return found


def swap_words(name):
    def one(match):
        word = SWAP.get(match[0].lower())
        return match[0] if word is None else word.capitalize() if match[0][0].isupper() else word
    return re.sub(r"[A-Z]?[a-z]+", one, name)


def renamer(noun, style, names, tables):
    """Rename declared types, namespaces, tables, routes and operation names for one copy."""
    low = noun.lower()
    words = swap_words if style == "distinct" else str

    def one(match):
        text = match[0]
        if text.startswith('"/'):
            return f'"/{low}s' + words(text[1:])
        if text.startswith('"stock.'):
            return f'"{low}.' + words(text[7:])
        if text.startswith("Storage."):
            return text
        return noun + words(text) if text in names else f"{low}_{words(text)}" if text in tables else words(text)
    return lambda text: TOKEN.sub(one, text)


def grow(files, copies, style):
    """Add renamed copies of the inventory. "shared" keeps its words, "distinct" replaces them."""
    if not 1 <= copies <= len(NOUNS) + 1:
        raise ValueError("unsupported number of copies")
    names = set(types(files)) - COMMON | {n for t in csharp(files).values() for n in NAMESPACE.findall(t)}
    tables = {t for text in files.values() for t in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", text)}
    renames = [(noun, renamer(noun, style, names, tables)) for noun in NOUNS[:copies - 1]]
    grown = dict(files)
    for path, text in files.items():
        if path == "Program.cs":  # one composition root: each line is followed by its renamed versions
            lines = []
            for line in text.splitlines():
                lines += [line] + [new for new in (rename(line) for _, rename in renames) if new != line]
            grown[path] = "\n".join(lines) + "\n"
        elif path == "application.json":
            entries = json.loads(text)
            grown[path] = json.dumps(entries | {json.loads(rename(json.dumps(key))): value for _, rename in renames
                                                for key, value in entries.items()}, indent=2) + "\n"
        elif path.endswith(".cs") and not set(types({path: text})) <= COMMON:
            part = HELPERS.sub("", REPLY.sub("", text))
            if part != text:
                part = part.replace("= Open()", "= Storage.Open()")
            for noun, rename in renames:
                target = rename(path)
                if target == path:
                    folder, _, name = path.rpartition("/")
                    target = f"{folder}/{noun}{name}".lstrip("/")
                if target in grown:
                    raise ValueError(f"name collision: {target}")
                grown[target] = rename(part)
    return grown


# --- readers -----------------------------------------------------------------

def numbered(text):
    """The text as a file reader prints it, with line numbers."""
    return "".join(f"{i}\t{line}\n" for i, line in enumerate(text.splitlines(), 1))


def literal(path):
    return re.sub(r"\{[^}]*\}", "{}", path)


def guided(files, path):
    """What a grep-guided reader sees: the hits, the files it opens, the request type and the route.

    Search *.cs for the first segment of the route, bare and after a quote, which excludes longer
    routes that merely contain it. Open the file whose route matches, dropping
    trailing segments until one does. Then open every file that declares a type named in that
    statement, or whose base list names one, and follow type names from the files so reached.
    """
    code = csharp(files)
    segment = re.match(r"/[\w-]+", path)[0]
    hits = [f"{name}:{i}:{line}\n" for name, text in sorted(code.items())
            for i, line in enumerate(text.splitlines(), 1) if segment in line]
    declared, statements, wanted, written = types(files), {}, literal(path), None
    while wanted and not statements:
        for name, text in code.items():
            for match in re.finditer(r'"(/[^"\s]*)"', text):
                if literal(match[1]) == wanted:
                    statements[name] = text[text.rfind("\n", 0, match.start()) + 1:text.index(";", match.end())]
                    written = match[1]
        wanted = wanted.rpartition("/")[0]
    if not statements:
        raise ValueError(f"no route matches {path}")
    called = {t for s in statements.values() for t in re.findall(r"\w+", s) if t in declared}
    pending = called | {name for text in code.values() for name, header in DECLARED.findall(text)
                        if called & set(re.findall(r"\w+", header.partition(":")[2]))}
    reached, opened = set(), set(statements)
    while pending:
        name = pending.pop()
        reached.add(name)
        for file in declared[name]:
            opened.add(file)
            pending |= {t for t in re.findall(r"\w+", code[file]) if t in declared} - reached
    # The request type if the statement creates one, else the type whose method it calls.
    named = [t for pattern in (r"new (\w+)\(", r"\b(\w+)\.\w+\(") for s in statements.values()
             for t in re.findall(pattern, s) if t in declared]
    quoted = [line for line in hits if f'"{segment}' in line]
    return "".join(hits), "".join(quoted), opened, (named or sorted(called))[0], written


def bare(text):
    """Nonblank lines without line numbers or indentation, as (index, line)."""
    lines = (re.sub(r"^\s*\d+(?:[\t:|]|$)", "", line).strip() for line in text.splitlines())
    return [(i, line) for i, line in enumerate(lines) if line]


def plain(text):
    return "\n" + "\n".join(line for _, line in bare(text)) + "\n"


class Copy:
    """One service with the lines that identify each file, to see what an output shows of it."""

    def __init__(self, files):
        self.files = csharp(files)
        self.plain = {path: plain(text) for path, text in self.files.items()}
        owners = Tally(line for text in self.plain.values() for line in set(text.split("\n")))
        self.own = {path: {line for line in text.split("\n") if owners[line] == 1}
                    for path, text in self.plain.items()}
        self.once = {line for line, n in Tally("".join(self.plain.values()).split("\n")).items() if n == 1}
        self.sizes = {}

    def size(self, meter, path):
        if (meter, path) not in self.sizes:
            text = self.files[path]
            self.sizes[meter, path] = meter(text), meter(numbered(text))
        return self.sizes[meter, path]

    def shown(self, output):
        """Files printed completely, and files of which at least one line of their own is printed."""
        seen = plain(output)
        lines = set(seen.split("\n"))
        return ({path for path, text in self.plain.items() if text in seen},
                {path for path, own in self.own.items() if own & lines})

    def visible(self, path, output):
        """Indexes of the lines of a file that are printed in a run with a line that occurs only once."""
        source, printed, seen = bare(self.files[path]), [line for _, line in bare(output)], set()
        for i, j in ((i, j) for i in range(len(source)) for j in range(len(printed))):
            if source[i][1] != printed[j] or i and j and source[i - 1][1] == printed[j - 1]:
                continue
            run = list(takewhile(lambda pair: pair[0][1] == pair[1], zip(source[i:], printed[j:])))
            if any(line in self.once for _, line in run):
                seen |= {index for (index, _), _ in run}
        return seen

    def places(self, output, spans):
        """For each edited place {path: [[start, end], ...]}: its path, whether shown, and with both neighbours.

        Replaced lines must all be printed. For an insertion one of the two lines around it is enough.
        """
        found = []
        for path, ranges in spans.items():
            seen = self.visible(path, output)
            lines = [i for i, _ in bare(self.files[path])]
            for start, end in ranges:
                inside = [i for i in lines if start <= i < end]
                around = [i for i in lines if i < start][-1:] + [i for i in lines if i >= start][:1]
                found.append((path, set(inside) <= seen if inside else bool(set(around) & seen),
                              set(inside or around) <= seen))
        return found


# --- counting and running ----------------------------------------------------

class Meter:
    """The source counter, extended to symbols such as dashes, arrows and emoji."""

    def __init__(self, counter):
        self.counter = counter

    def __call__(self, text):
        text = text.replace("\r\n", "\n")
        # A variation selector and the information sign are no symbols, but only appear in icons.
        odd = {c for c in text if not c.isascii() and c not in "\ufe0f\u2139"
               and unicodedata.category(c)[0] not in "SP"}
        if odd or "\r" in text:
            raise ValueError(f"unsupported characters: {sorted(odd)}")
        return sum(self.counter.piece(chunk.encode()) for chunk in self.counter.pattern.findall(text))


def resolve(command):
    """Program path as an argument list. Avoid the Windows npm wrapper, which alters quotes."""
    found = Path(shutil.which(command) or command)
    script = found.parent / "node_modules/@colbymchenry/codegraph/npm-shim.js"
    if found.suffix.lower() != ".js" and script.is_file():
        found = script
    return [shutil.which("node"), str(found)] if found.suffix.lower() == ".js" else [str(found)]


def attempt(argv, env=None, cwd=None):
    done = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, env=os.environ | QUIET | (env or {}),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=300)
    return done.stdout, done.returncode


def run(argv, env=None, cwd=None, accept=(0,)):
    output, code = attempt(argv, env, cwd)
    if accept and code not in accept:
        raise RuntimeError(f"{argv[1:3]} exited with {code}: {output[-500:]}")
    return output


def joined(execute, argv, cwd):
    """Run the commands between "&&" one after another and join what they print."""
    outputs, code = [], 0
    while argv:
        end = argv.index("&&") if "&&" in argv else len(argv)
        output, failed = execute(argv[:end], cwd=cwd)
        outputs.append(output)
        argv, code = argv[end + 1:], code or failed
    return "".join(outputs), code


def fill(template, programs, **values):
    """Expand a tool command. Program placeholders may expand to several arguments."""
    argv = []
    for part in template:
        name = part[1:-1]
        argv += programs[name] if part == f"{{{name}}}" and name in programs else [
            re.sub(r"\{(copy|design|query|route|endpoint|symbol)\}", lambda m: str(values[m[1]]), part)]
    return argv


def write_copy(folder, files):
    """Replace one generated copy. The marker shows that this script made the folder."""
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    marker = folder.with_name(folder.name + ".sha256")
    if marker.is_file() and marker.read_text() == digest:
        return False
    if folder.exists():
        if not marker.is_file():
            raise ValueError(f"{folder} was not made by this script")
        shutil.rmtree(folder)
    for path, text in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())
    marker.write_text(digest)
    return True


def index(folder, files, codegraph):
    marker = folder.with_name(folder.name + ".sha256")
    if write_copy(folder, files) or not (folder / ".codegraph").is_dir():
        try:
            run(codegraph + ["init", "-y", "--local-only", str(folder)])
        except BaseException:
            marker.write_text("incomplete")
            raise


# --- tables ------------------------------------------------------------------

def baseline(meter, copy, hits, quoted, opened, symbol, _, spans):
    """Tokens of the whole service, of the guided reading and of the files a patch edits."""
    named = "".join(f"{path}:{i}:{line}\n" for path, text in sorted(copy.files.items())
                    for i, line in enumerate(text.splitlines(), 1) if re.search(rf"\b{symbol}\b", line))
    def total(paths):
        return [sum(copy.size(meter, path)[i] for path in paths) for i in (0, 1)]
    row = {"all_files": len(copy.files), "hits": meter(hits), "opened": len(opened)}
    row["all"], row["all_numbered"] = total(copy.files)
    read, read_numbered = total(opened)
    row |= {"guided": row["hits"] + read, "guided_numbered": row["hits"] + read_numbered,
            "quoted": meter(quoted) + read, "symbol_hits": meter(named)}
    if spans is not None:
        edited = set(spans)
        row["edited"], row["edited_numbered"] = total(edited)
        row |= {"edited_files": len(edited), "guided_opens_edited": len(edited & opened),
                "guided_complete": row["guided"] + total(edited - opened)[0],
                "guided_places": sum(len(places) for path, places in spans.items() if path in opened)}
    return row


def measured(meter, copy, output, spans):
    """One tool answer. "complete" adds the edited files that it did not show in full.

    "needed" adds only those with an edited place that it did not show.
    """
    full, part = copy.shown(output)
    row = {"printed": meter(output), "files_shown": len(full), "files_part": len(part)}
    if spans is not None:
        edited = set(spans)
        row |= {"edited_files": len(edited), "edited_shown": len(edited & full), "edited_part": len(edited & part),
                "edited_named": sum(path in output.replace("\\", "/") for path in edited),
                "complete": row["printed"] + sum(copy.size(meter, path)[0] for path in edited - full)}
        if any(spans.values()):
            places = copy.places(output, spans)
            missed = {path for path, shown, _ in places if not shown}
            row |= {"places": len(places), "places_shown": sum(p[1] for p in places),
                    "places_with_both_neighbours": sum(p[2] for p in places),
                    "needed": row["printed"] + sum(copy.size(meter, path)[0] for path in missed)}
    return row


def card_rows(args, meters, programs, tools, execute=attempt):
    """Baselines and tool answers for every design, size, card and query."""
    deck, common = cards((ROOT / "benchmark/tasks.md").read_text(encoding="utf-8"))
    edits = json.loads(args.edited.read_text()) if args.edited else {}
    copies = []
    for design in args.designs:
        source = committed(args.commit, design)
        for count in args.copies:
            for style in ("shared", "distinct") if count > 1 else ("none",):
                files = grow(source, count, style)
                copies.append((args.work / "copies" / f"{design}-{style}-{count}", design, style, count, files))
    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(lambda c: index(c[0], c[4], programs["codegraph"]), copies))
        for folder, design, style, count, files in copies:
            copy, jobs = Copy(files), []
            reading = {card: guided(files, queries(content, common)["route"].split()[1])
                       for card, content in deck.items()}
            for name, template in tools.items():
                needs = set(re.findall(r"\{(\w+)\}", " ".join(template)))
                if count > 1 and name in TOOLS | OWN and name not in SCALED:
                    continue
                if not needs & {"query", "route", "endpoint", "symbol"}:
                    jobs.append((name, "-", "-", fill(template, programs, copy=folder, design=design)))
                    continue
                for card, content in deck.items():
                    asked = queries(content, common) | {"symbol": reading[card][3]}
                    if "endpoint" in needs:
                        asked["endpoint"] = f"{asked['route'].split()[0]} {reading[card][4]}"
                    kinds = [k for k in asked if (k != "card" or count == 1) and ("query" in needs or k in needs)]
                    for kind in kinds:
                        jobs.append((name, card, kind, fill(template, programs, copy=folder, design=design,
                                                            query=asked[kind], **asked)))
            outputs = list(pool.map(lambda job: joined(execute, job[3], folder), jobs))
            for encoding, meter in meters.items():
                key = {"design": design, "style": style, "copies": count, "encoding": encoding}
                for card, found in reading.items():
                    yield {"table": "baseline", **key, "card": card, **baseline(
                        meter, copy, *found, existing(edits, design, card, files, count))}
                for (name, card, kind, _), (output, code) in zip(jobs, outputs):
                    yield {"table": "tool", **key, "tool": name, "card": card, "query": kind, "exit": code, **measured(
                        meter, copy, output, existing(edits, design, card, files, count))}


def existing(edits, design, card, files, copies):
    """Edited files that exist before the patch with their edited places, or None when not supplied.

    A plain list of files has no places. Growth moves lines, so only the original copy has them.
    """
    names = edits.get(design, {}).get(card)
    return None if names is None else {
        path: names[path] if isinstance(names, dict) and copies == 1 else [] for path in names if path in files}


def size_rows(rows):
    """Means over the six cards, and the number of cards on which a tool prints less."""
    rows = list(rows)
    bases = {tuple(r[k] for k in ("design", "style", "copies", "encoding", "card")): r
             for r in rows if r["table"] == "baseline"}
    groups = defaultdict(list)
    for row in rows:
        if row["table"] == "tool" and row["card"] != "-":
            key = tuple(row[k] for k in ("design", "style", "copies", "encoding", "tool", "query"))
            groups[key].append((row, bases[key[:4] + (row["card"],)]))
    for key, pairs in groups.items():
        row = dict(zip(("design", "style", "copies", "encoding", "tool", "query"), key))
        for column in ("printed", "complete", "edited_files", "edited_shown", "edited_part", "edited_named",
                       "places", "places_shown", "places_with_both_neighbours", "needed"):
            if all(column in tool for tool, _ in pairs):
                row[column] = round(sum(tool[column] for tool, _ in pairs) / len(pairs), 1)
        for column in ("all", "all_numbered", "guided", "guided_numbered", "guided_complete", "quoted",
                       "symbol_hits", "edited", "edited_numbered"):
            if column in pairs[0][1]:
                row[column] = round(sum(base[column] for _, base in pairs) / len(pairs), 1)
                row["below_" + column] = sum(tool["printed"] < base[column] for tool, base in pairs)
        yield {"table": "size", "cards": len(pairs), "failed": sum(tool["exit"] != 0 for tool, _ in pairs), **row}


def instruction_rows(meters, programs, folder):
    """Text that tells an agent about each tool. It is part of every request."""
    request = "\n".join(json.dumps({"jsonrpc": "2.0"} | body) for body in (
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                     "clientInfo": {"name": "measure", "version": "0"}}},
        {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"})) + "\n"
    child = subprocess.Popen(programs["codegraph"] + ["serve", "--mcp", "-p", str(folder)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=os.environ | QUIET,
                             encoding="utf-8")
    try:
        child.stdin.write(request)
        child.stdin.flush()
        replies = {}
        while len(replies) < 2:
            reply = json.loads(child.stdout.readline())
            if "id" in reply:
                replies[reply["id"]] = reply["result"]
    finally:
        child.stdin.close()
        child.wait(60)
    schema = json.dumps([{k: t[k] for k in ("name", "description", "inputSchema")} for t in replies[2]["tools"]],
                        ensure_ascii=False)
    texts = {"codegraph two lines": TWO_LINES, "codegraph --help": run(programs["codegraph"] + ["--help"]),
             "codegraph MCP tool": schema,
             "codegraph MCP tool and server text": schema + "\n" + replies[1].get("instructions", ""),
             "rtk --help": run(programs["rtk"] + ["--help"])}
    if "stockroom" in programs:
        texts |= {"stockroom two lines": OWN_LINES, "stockroom --help": run(programs["stockroom"] + ["--help"])}
    for name, text in texts.items():
        yield {"table": "instructions", "text": name, **{e: meter(text) for e, meter in meters.items()}}


# --- shorter command output --------------------------------------------------

# Commands an agent may type. The hook of rtk shortens only those that "rtk rewrite" changes.
TYPED = ("stockroom-test", "dotnet publish Stockroom.csproj -c Release", "dotnet build", "python3 -m unittest",
         "git status", "git diff", "cat Program.cs", "rg -n Reserve", "grep -rn Reserve .")
# Saved logs, relative to --logs, with facts that a fix needs.
CRASH = (r"KeyError: 'sku'", r"baseline\.py\", line 71")
BROKEN = (r"ReserveRepository\.cs\(7,31\)", r"error CS0103", r"The name 'Availability' does not exist")
LOCKED = (r"SqliteException", r"database is locked")
PASSED = (r"passed|completed successfully",)
COMPILER = (r"E:\work\layered\Data\ReserveRepository.cs(7,31): error CS0103: The name 'Availability' does not "
            r"exist in the current context [E:\work\layered\Stockroom.csproj]") + "\n"


def checks():
    """The report format and log filter of the test command that agents get."""
    spec = importlib.util.spec_from_file_location("stockroom_checks", ROOT / "docker/stockroom_checks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def logs(folder, concise):
    """Raw logs, and the same runs as the test command reports them, as (name, text, exit code, facts).

    "publish failed" is a real log cut before its result plus one compiler line in MSBuild format.
    """
    def read(name):
        return (folder / name).read_bytes().decode("utf-8").replace("\r\n", "\n")
    for design in DESIGNS:
        yield f"publish passed, {design}", read(f"repaired/{design}.log"), 0, ()
        yield f"raw probe passed, {design}", read(f"repaired/probe-{design}-1.log"), 0, PASSED
    yield "test command passed", "Public probe: passed\nWorkspace tests: 1 run, OK\n", 0, PASSED
    publish = read("repaired/layered.log")
    failed = publish[:publish.index("  Stockroom ->")] + COMPILER
    yield "publish failed, one synthetic error", failed, 1, BROKEN
    yield "test command, same build error", failed + "Build: FAILED\n", 1, BROKEN
    for name, log, facts in (("probe failed", "main/probe-moduleapps-1.log", CRASH),
                             ("server exception", "repaired/stress-lock-layered.log", LOCKED)):
        raw = read(log)
        yield f"raw {name}", raw, 1, facts
        yield f"test command, {name}", f"Public probe: FAILED, exit status 1\n{concise(raw)}\n", 1, facts


def compare(meters, name, how, raw, output, facts=()):
    kept = sum(bool(re.search(f, output)) for f in facts)
    assert all(re.search(f, raw) for f in facts), name
    for encoding, meter in meters.items():
        before, after = meter(raw), meter(output)
        yield {"table": "rtk", "encoding": encoding, "case": name, "how": how, "raw": before, "printed": after,
               "saved": before - after, "saved_pct": round(100 * (1 - after / before), 1) if before else None,
               "facts": len(facts), "facts_kept": kept}


def rtk_rows(args, meters, programs):
    rtk, work = programs["rtk"], args.work / "rtk"
    (work / "bin").mkdir(parents=True, exist_ok=True)
    # Keep the owner's usage statistics and saved outputs out of this measurement.
    env = {"RTK_DB_PATH": str(work / "rtk.db"), "RTK_TEE_DIR": str(work / "tee"),
           "RTK_RECALL_DB": str(work / "recall.db")}
    for command in TYPED:
        yield {"table": "hook", "typed": command,
               "runs": run(rtk + ["rewrite", command], env, accept=None).strip() or command}
    replay = work / "replay.py"
    replay.write_text("import pathlib, sys\nsys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes())\n"
                      "sys.exit(int(sys.argv[2]))\n")
    # A stand-in for dotnet that prints a saved log, so that rtk's own dotnet filter can run.
    if os.name == "nt":
        (work / "bin/dotnet.cmd").write_text(f'@"{sys.executable}" "{replay}" "%REPLAY%" %REPLAY_EXIT%\n')
    else:
        stub = work / "bin/dotnet"
        stub.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{replay}" "$REPLAY" "$REPLAY_EXIT"\n')
        stub.chmod(0o755)
    for number, (name, raw, code, facts) in enumerate(logs(args.logs, checks().concise)):
        saved = work / f"case-{number}.log"
        saved.write_bytes(raw.encode())
        shown_by = [sys.executable, str(replay), str(saved), str(code)]
        fake = env | {"REPLAY": str(saved), "REPLAY_EXIT": str(code),
                      "PATH": str(work / "bin") + os.pathsep + os.environ["PATH"]}
        ways = {"rtk err": (rtk + ["err"] + shown_by, env), "rtk test": (rtk + ["test"] + shown_by, env),
                "rtk log": (rtk + ["log", str(saved)], env)}
        if name.startswith("publish"):
            ways["rtk dotnet build"] = (rtk + ["dotnet", "build"], fake)
            ways["rtk dotnet publish"] = (rtk + ["dotnet", "publish", "-c", "Release"], fake)
        for how, (argv, extra) in ways.items():
            yield from compare(meters, name, how, raw, run(argv, extra, accept=None), facts)

    repository = work / "repository"
    old, new = (committed(c, "layered") for c in (args.before, args.commit))
    if write_copy(repository, old):
        git = ["git", "-c", "user.name=measure", "-c", "user.email=measure@localhost"]
        for step in (["init", "-q"], ["config", "core.autocrlf", "false"], ["add", "."], ["commit", "-qm", "before"]):
            run(git + step, cwd=repository)
    for path in set(old) | set(new):
        if path in new:
            (repository / path).parent.mkdir(parents=True, exist_ok=True)
            (repository / path).write_bytes(new[path].encode())
        else:
            (repository / path).unlink(missing_ok=True)
    changed = [re.escape(line[1:].strip()) for line in run(["git", "diff"], cwd=repository).splitlines()
               if re.match(r"[+-][^+-]", line) and line[1:].strip()]
    names = [re.escape(p) for p in run(["git", "diff", "--name-only"], cwd=repository).split()]
    for command, facts in (("status", names), ("diff", changed)):
        yield from compare(meters, f"git {command}, one real repair", f"rtk git {command}",
                           run(["git", command], cwd=repository), run(rtk + ["git", command], env, repository), facts)

    for count in (1, max(args.copies)):
        files = grow(committed(args.commit, "vertical-slice"), count, "shared")
        folder = work / f"search-{count}"
        write_copy(folder, files)
        for term in ("/reservations", "Reserve"):
            raw = run(programs["rg"] + ["-n", "--sort", "path", term, "."], cwd=folder)
            facts = [re.escape(line.split(":", 2)[2].strip()) for line in raw.splitlines()]
            yield from compare(meters, f"search {term}, {count} copies", "rtk rg",
                               raw, run(rtk + ["rg", "-n", "--sort", "path", term, "."], env, folder), facts)
    for design in args.designs:
        files = csharp(committed(args.commit, design))
        folder = work / f"read-{design}"
        write_copy(folder, files)
        raw = "".join(files[p] for p in sorted(files))
        facts = [re.escape(line.strip()) for line in raw.splitlines() if line.strip()]
        for level in ("none", "minimal", "aggressive"):
            yield from compare(meters, f"read all files, {design}", f"rtk read -l {level}", raw,
                               run(rtk + ["read", "-l", level, *sorted(files)], env, folder), facts)


# --- price of a request ------------------------------------------------------

def saving_needed(turns, overhead, source, output=0, other=0, instructions=0):
    """Tokens a tool must remove from the first reading to pay for one extra request.

    session(T, H, S) is the cost without the tool and session(T + 1, H + g, S - D) with it.
    """
    return Fraction(overhead + output + source + (turns + 1) * instructions, turns) + output + other


def request_rows(args, instructions):
    for turns in args.turns:
        for overhead in args.overhead:
            for guide in instructions:
                for history, output, other in (("bare", 0, 0), ("loaded", args.output, args.other)):
                    need = saving_needed(turns, overhead, args.source, output, other, guide)
                    yield {"table": "request", "turns": turns, "overhead": overhead, "instructions": guide,
                           "history": history, "source": args.source, "saving_needed": round(float(need)),
                           "session": session(turns, overhead, args.source, output, other)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, required=True, help="directory for copies, outside the checkout")
    parser.add_argument("--vocab", type=Path, required=True, help="directory with <encoding>.tiktoken files")
    parser.add_argument("--commit", default="HEAD", help="commit that supplies the services")
    parser.add_argument("--before", default="2aa12f1", help="older commit for the Git example")
    parser.add_argument("--designs", nargs="+", default=list(DESIGNS))
    parser.add_argument("--edited", type=Path, help="JSON {design: {card: {edited file: [[first line, end], ...]}}} "
                        "with zero-based half-open ranges, or a list of files per card, kept private")
    parser.add_argument("--logs", type=Path, help="directory with the saved repaired/ and main/ logs")
    parser.add_argument("--parts", nargs="+", choices=("tools", "instructions", "rtk", "request"),
                        default=["tools", "instructions", "rtk", "request"])
    parser.add_argument("--tool", action="append", default=[], metavar="NAME=JSON",
                        help='extra command such as cli=["dotnet","/tool/cli.dll","show","{route}"]')
    parser.add_argument("--only", nargs="+", help="names of the tools to run, default all")
    parser.add_argument("--copies", type=int, nargs="+", default=[1, 4, 16, 64])
    parser.add_argument("--jobs", type=int, default=4)
    for name in ("codegraph", "rtk", "rg"):
        parser.add_argument("--" + name, default=name, help="path of the program")
    parser.add_argument("--stockroom", type=Path, help="published stockroom.dll, to measure the project's own command")
    parser.add_argument("--turns", type=int, nargs="+", default=[10, 20, 40])
    parser.add_argument("--overhead", type=int, nargs="+", default=[5000, 10000, 20000])
    parser.add_argument("--source", type=int, help="tokens read without the tool, default the layered service")
    parser.add_argument("--output", type=int, default=300, help="assumed output tokens per turn")
    parser.add_argument("--other", type=int, default=700, help="assumed other results per turn")
    args = parser.parse_args(argv)
    args.work = args.work.resolve()
    if args.source is None:
        args.source = sizes()["o200k_base"]["L1"][BASE]["baseline_tokens"]
    if args.work == ROOT or ROOT in args.work.parents:
        parser.error("--work must lie outside the checkout")
    if "rtk" in args.parts and not args.logs:
        parser.error("--logs is needed for the rtk part")
    extra = {}
    for name, _, command in (item.partition("=") for item in args.tool):
        program, *rest = json.loads(command)
        extra[name] = (resolve(program) if "{" not in program else [program]) + rest
    own = OWN if args.stockroom else {}
    tools = {name: command for name, command in (TOOLS | own | extra).items() if not args.only or name in args.only}
    meters = {name: Meter(Counter(name, vocabulary(args.vocab / f"{name}.tiktoken", name))) for name in CHECKSUMS}
    programs = {name: resolve(getattr(args, name)) for name in ("codegraph", "rtk", "rg")}
    if args.stockroom:
        programs["stockroom"] = ["dotnet", str(args.stockroom.resolve())]

    def emit(rows):
        kept = []
        for row in rows:
            print(json.dumps(row), flush=True)
            kept.append(row)
        return kept

    if "tools" in args.parts:
        emit(size_rows(emit(card_rows(args, meters, programs, tools))))
    guides = []
    if "instructions" in args.parts:
        folder = args.work / "copies" / "instructions"
        index(folder, committed(args.commit, args.designs[0]), programs["codegraph"])
        guides = [row["o200k_base"] for row in emit(instruction_rows(meters, programs, folder))
                  if row["text"] in ("codegraph two lines", "codegraph MCP tool and server text")]
    if "rtk" in args.parts:
        emit(rtk_rows(args, meters, programs))
    if "request" in args.parts:
        emit(request_rows(args, [0] + guides))


if __name__ == "__main__":
    main()
