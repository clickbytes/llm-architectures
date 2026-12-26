"""Count source file and line changes in a sealed Stockroom workspace."""

import argparse
import json
import stat
from difflib import SequenceMatcher
from pathlib import Path
from subprocess import CalledProcessError

from benchmark import run


BUILD_DIRECTORIES = ("bin", "obj")


def verified_metadata(manifest, trial_dir):
    path = trial_dir / "trial.json"
    run.checked_file(path)
    metadata = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=run.unique_fields)
    trial = metadata.get("trial") if isinstance(metadata, dict) else None
    run_id = trial.get("run_id") if isinstance(trial, dict) else None
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("trial metadata must identify a run ID")
    expected = run.prepare(manifest, dry_run=True, run_id=run_id)
    if json.dumps(metadata, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
        raise ValueError("trial metadata differs from the verified inventory")
    return expected


def source_lines(data, name):
    data = data.replace(b"\r\n", b"\n")
    if b"\r" in data or b"\0" in data:
        raise ValueError(f"expected UTF-8 source with LF or CRLF line endings: {name}")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"expected UTF-8 source: {name}") from error
    return data.splitlines(keepends=True)


def workspace_sources(workspace):
    run.checked_ancestors(workspace)
    if not stat.S_ISDIR(run.checked_stat(workspace).st_mode):
        raise ValueError("expected a workspace directory")
    pending = [(workspace, False)]
    project_paths = []
    test_paths = []
    while pending:
        folder, excluded = pending.pop()
        seen = set()
        for path in folder.iterdir():
            info = run.checked_stat(path)
            relative = path.relative_to(workspace)
            name = relative.as_posix()
            in_tests = relative.parts[0] == "tests"
            if not excluded:
                key = path.name.casefold()
                if key in seen or (folder == workspace and key == "tests" and not in_tests):
                    raise ValueError(f"conflicting workspace path: {name!r}")
                seen.add(key)
            if stat.S_ISDIR(info.st_mode):
                generated = excluded or (folder == workspace and path.name in BUILD_DIRECTORIES)
                if not generated and (
                    not run.SOURCE_NAME.fullmatch(path.name)
                    or not run.safe_component(path.name)
                    or (not in_tests and path.name.casefold() in BUILD_DIRECTORIES)
                ):
                    raise ValueError(f"unexpected directory in workspace: {name!r}")
                pending.append((path, generated))
            elif not stat.S_ISREG(info.st_mode):
                raise ValueError(f"expected a regular file or directory in workspace: {name!r}")
            elif not excluded:
                if info.st_nlink > 1:
                    raise ValueError(f"hard-linked source is not allowed: {name!r}")
                if in_tests:
                    if (path.suffix != ".py" or not run.SOURCE_NAME.fullmatch(path.name)
                            or not run.safe_component(path.name)):
                        raise ValueError(f"expected a portable Python test path under tests/: {name!r}")
                    test_paths.append((name, relative))
                else:
                    project_paths.append(name)

    sources = {}
    for name, relative in list(run.source_paths(sorted(project_paths))) + test_paths:
        path = workspace / relative
        run.checked_file(path)
        sources[name] = source_lines(path.read_bytes(), name)
    return sources


def summarize(manifest: Path, trial_dir: Path):
    """Return changed paths and physical line counts from the sealed workspace."""
    trial_dir = trial_dir.absolute()
    metadata = verified_metadata(manifest, trial_dir)
    design = metadata["trial"]["design"]
    frozen = {"sources": {design: metadata["sources"]}}
    baseline = {
        path.as_posix(): source_lines(data, path.as_posix())
        for path, data in run.verified_sources(frozen, design).items()
    }
    current = workspace_sources(trial_dir / metadata["workspace"])
    paths = sorted(name for name in baseline.keys() | current.keys() if baseline.get(name) != current.get(name))
    added = deleted = 0
    for name in paths:
        match = SequenceMatcher(None, baseline.get(name, []), current.get(name, []), autojunk=False)
        for tag, old_start, old_end, new_start, new_end in match.get_opcodes():
            if tag != "equal":
                deleted += old_end - old_start
                added += new_end - new_start
    return {"files_changed": len(paths), "lines_changed": added + deleted, "added": added, "deleted": deleted,
            "paths": paths}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--trial-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        counts = summarize(args.manifest, args.trial_dir)
    except (CalledProcessError, OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
