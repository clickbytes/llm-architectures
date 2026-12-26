"""Extract C# dependencies from a baseline and its sealed submission without running either."""

import argparse
import json
import subprocess
from pathlib import Path

from benchmark import changes, run
from benchmark.controller import read, seal


def edges(sources, references):
    run.checked_file(references)
    code = {name: data.decode("utf-8-sig") for name, data in sources.items() if name.endswith(".cs")}
    if not code:
        raise ValueError("missing C# sources")
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(Path(__file__).with_name("edges.ps1")),
         "-ReferenceList", str(references.absolute())],
        cwd=run.ROOT, input=json.dumps(code, ensure_ascii=True).encode(), stdout=subprocess.PIPE,
        check=True, timeout=60)
    data = json.loads(result.stdout.decode("utf-8-sig"), object_pairs_hook=run.unique_fields)
    if not isinstance(data, list):
        raise ValueError("expected an array of semantic dependencies")
    return data


def pair(manifest, folder, references):
    folder = folder.absolute()
    metadata = changes.verified_metadata(manifest, folder)
    design = metadata["trial"]["design"]
    workspace = folder / metadata["workspace"]
    expected = read(folder / "timing.json")["workspace_sha256"]
    if seal(workspace) != expected:
        raise ValueError("submission seal mismatch")
    original = run.verified_sources({"sources": {design: metadata["sources"]}}, design)
    baseline = {path.as_posix(): data for path, data in original.items()}
    submission = {name: b"".join(lines) for name, lines in changes.workspace_sources(workspace).items()}
    if submission.get("Stockroom.csproj") != baseline["Stockroom.csproj"]:
        raise ValueError("project changes require manual reference resolution")
    return {"design": design, "baseline": edges(baseline, references),
            "submission": edges(submission, references)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--trial-dir", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(pair(args.manifest, args.trial_dir, args.references), indent=2))
