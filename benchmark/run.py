"""Verify a frozen Stockroom inventory and prepare one offline trial."""

import argparse
import json
import re
import shutil
import stat
from pathlib import Path
from subprocess import CalledProcessError

from benchmark.manifest import ROOT, digest, inventory, prompts
from benchmark.plan import AGENTS, DESIGNS, TASKS


SOURCE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
RESERVED_NAME = re.compile(r"(?:CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", re.I)


def checked_stat(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(f"links and reparse points are not allowed: {path}")
    return info


def checked_ancestors(path):
    for ancestor in reversed(path.parents):
        if not stat.S_ISDIR(checked_stat(ancestor).st_mode):
            raise ValueError(f"expected a directory: {ancestor}")


def checked_file(path):
    checked_ancestors(path)
    if not stat.S_ISREG(checked_stat(path).st_mode):
        raise ValueError(f"expected a regular file: {path}")


def preflight_checkout():
    # Inventory reads the checkout. Reject redirected reads before calling it.
    for relative in ("benchmark/tasks.md", "benchmark/baseline.py"):
        checked_file(ROOT / relative)
    for design in DESIGNS:
        base = ROOT / "implementations" / "dotnet" / design
        checked_ancestors(base)
        if not stat.S_ISDIR(checked_stat(base).st_mode):
            raise ValueError(f"expected a baseline directory: {base}")
        pending = list(base.iterdir())
        while pending:
            entry = pending.pop()
            mode = checked_stat(entry).st_mode
            if stat.S_ISDIR(mode):
                pending.extend(entry.iterdir())
            elif not stat.S_ISREG(mode):
                raise ValueError(f"expected a regular file or directory: {entry}")


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"duplicate manifest field: {key}")
        fields[key] = value
    return fields


def verify_inventory(path):
    path = path.absolute()
    checked_file(path)
    frozen_bytes = path.read_bytes()
    frozen = json.loads(frozen_bytes.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    if not isinstance(frozen, dict) or type(frozen.get("schema")) is not int or frozen["schema"] != 1:
        raise ValueError("expected a schema 1 inventory")
    if frozen.get("series") not in ("E000", "E001") or type(frozen.get("seed")) is not int:
        raise ValueError("expected an E000 or E001 inventory with an integer seed")
    preflight_checkout()
    expected = inventory(frozen["seed"], frozen["series"] == "E000")
    # Python equality treats True and 1 (and 1.0) alike. Compare JSON types too.
    if json.dumps(frozen, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
        raise ValueError("inventory differs from the clean checkout, schedule or prompt hashes")
    return expected, digest(frozen_bytes)


def select_trial(frozen, *, run_id=None, architecture=None, agent=None, task=None, repetition=None):
    coordinates = (architecture, agent, task, repetition)
    if run_id is not None:
        if any(value is not None for value in coordinates):
            raise ValueError("use either a run ID or all four trial coordinates")
        candidates = [row for row in frozen["trials"] if row["run_id"] == run_id]
    else:
        if any(value is None for value in coordinates):
            raise ValueError("give a run ID or specify architecture, agent, task and repetition")
        candidates = [
            row for row in frozen["trials"]
            if (row["design"], row["agent"], row["task"], row["repetition"]) == coordinates
        ]
    if len(candidates) != 1:
        raise ValueError("selection must identify exactly one trial in the inventory")
    return candidates[0]


def safe_component(component):
    return (
        component not in ("", ".", "..")
        and not component.endswith((".", " "))
        and not RESERVED_NAME.fullmatch(component.split(".", 1)[0].rstrip())
        and not any(ord(ch) < 32 or ch in '<>:"/\\|?*' for ch in component)
    )


def source_paths(hashes):
    seen = {}
    for name in hashes:
        parts = tuple(name.split("/"))
        if not all(SOURCE_NAME.fullmatch(part) and safe_component(part) for part in parts):
            raise ValueError(f"unsafe source path: {name}")
        if any(part.lower() in ("bin", "obj") for part in parts[:-1]):
            raise ValueError(f"generated directory in source inventory: {name}")
        if name not in ("Stockroom.csproj", "application.json") and not name.endswith(".cs"):
            raise ValueError(f"unexpected file in source inventory: {name}")
        for size in range(1, len(parts) + 1):
            prefix = parts[:size]
            key = tuple(part.casefold() for part in prefix)
            entry = (prefix, size == len(parts))
            if seen.setdefault(key, entry) != entry:
                raise ValueError(f"conflicting source path: {name}")
        yield name, Path(*parts)


def verified_file(path, expected_hash, label):
    checked_file(path)
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if b"\r" in data or digest(data) != expected_hash:
        raise ValueError(f"{label} hash or line endings do not match the inventory: {path.name}")
    return data


def verified_sources(frozen, design):
    hashes = frozen["sources"][design]
    base = ROOT / "implementations" / "dotnet" / design
    sources = {}
    for name, relative in source_paths(hashes):
        sources[relative] = verified_file(base / relative, hashes[name], "source")
    return sources


def verified_inputs(frozen, trial):
    sources = verified_sources(frozen, trial["design"])
    checked_file(ROOT / "benchmark/tasks.md")
    prompt = prompts()[trial["task"]].encode("utf-8")
    if b"\r" in prompt or digest(prompt) != trial["prompt_sha256"]:
        raise ValueError("prompt hash or line endings do not match the inventory")
    return sources, prompt


def checked_destination(path):
    if not path.is_absolute() or path.drive.startswith("\\\\") or not all(
        safe_component(part) for part in path.parts[1:]
    ):
        raise ValueError("destination must be an absolute local path with portable components")
    if not path.name:
        raise ValueError("destination must name a new trial directory")
    checked_ancestors(path)
    path = path.parent.resolve(strict=True) / path.name
    checkout = ROOT.resolve(strict=True)
    if path.is_relative_to(checkout) or any(parent.samefile(checkout) for parent in path.parents):
        raise ValueError("destination must be outside the checkout")
    try:
        path.lstat()
    except FileNotFoundError:
        return path
    raise ValueError(f"destination already exists: {path}")


def materialize(destination, sources, prompt, public_probe, metadata):
    destination.mkdir()
    try:
        workspace = destination / metadata["workspace"]
        workspace.mkdir()
        for relative, data in sources.items():
            path = workspace / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        with (destination / metadata["prompt"]).open("xb") as stream:
            stream.write(prompt)
        probe_path = destination / metadata["public_probe"]
        probe_path.parent.mkdir()
        with probe_path.open("xb") as stream:
            stream.write(public_probe)
        with (destination / "trial.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(metadata, stream, indent=2)
            stream.write("\n")
    except BaseException:
        shutil.rmtree(destination)
        raise


def prepare(manifest, *, destination=None, dry_run=False, **selection):
    """Return controller metadata for one trial, optionally writing its inputs."""
    if destination is None and not dry_run:
        raise ValueError("give an explicit destination or use --dry-run")
    frozen, manifest_hash = verify_inventory(manifest)
    trial = select_trial(frozen, **selection)
    sources, prompt = verified_inputs(frozen, trial)
    public_probe = verified_file(ROOT / "benchmark/baseline.py", frozen["public_probe"], "public probe")
    metadata = {
        "schema": 1,
        "series": frozen["series"],
        "seed": frozen["seed"],
        "commit": frozen["commit"],
        "manifest_sha256": manifest_hash,
        "public_probe_sha256": frozen["public_probe"],
        "trial": trial,
        "sources": frozen["sources"][trial["design"]],
        "workspace": "workspace",
        "prompt": "prompt.txt",
        "public_probe": "public/baseline.py",
    }
    if destination is not None:
        destination = checked_destination(destination)
        if not dry_run:
            materialize(destination, sources, prompt, public_probe, metadata)
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--architecture", choices=DESIGNS)
    parser.add_argument("--agent", choices=AGENTS)
    parser.add_argument("--task", choices=(*TASKS, "CAL"))
    parser.add_argument("--repetition", type=int, choices=(1, 2, 3))
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="verify without creating a directory")
    args = vars(parser.parse_args(argv))
    try:
        metadata = prepare(**args)
    except (CalledProcessError, OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
