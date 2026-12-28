"""Report the UTF-8 byte and line counts of verified Stockroom project files."""

import argparse
import json
from pathlib import Path
from subprocess import CalledProcessError

from benchmark.plan import DESIGNS
from benchmark.run import verified_sources, verify_inventory


def footprint(manifest):
    """Count the LF-normalized inventory files, including an unterminated final line."""
    frozen, manifest_hash = verify_inventory(manifest)
    designs = {}
    for design in DESIGNS:
        sources = verified_sources(frozen, design)
        for path, data in sources.items():
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as error:
                raise ValueError(f"expected UTF-8 project text: {design}/{path.as_posix()}") from error
        csharp = [data for path, data in sources.items() if path.suffix == ".cs"]
        designs[design] = {
            "csharp_files": len(csharp),
            "csharp_bytes": sum(len(data) for data in csharp),
            "csharp_lines": sum(len(data.splitlines()) for data in csharp),
            "project_bytes": sum(len(data) for data in sources.values()),
        }
    return {
        "schema": 1,
        "series": frozen["series"],
        "commit": frozen["commit"],
        "manifest_sha256": manifest_hash,
        "designs": designs,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report = footprint(args.manifest)
    except (CalledProcessError, OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
