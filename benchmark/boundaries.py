"""Screen direct C# dependencies for newly introduced boundary violations."""

import argparse
import json
import sys

from benchmark.plan import DESIGNS


def path_parts(path):
    if not isinstance(path, str) or "\\" in path or ":" in path or any(ord(char) < 32 for char in path):
        raise ValueError(f"expected a relative POSIX file path: {path!r}")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"expected a relative POSIX file path: {path!r}")
    return tuple(parts)


def violating_rule(design, source, target, symbol):
    source_area = source[0] if len(source) > 1 else None
    if target is None:
        http = source_area == "Endpoints" or source in (("Program.cs",), ("Gateway.cs",))
        layered_logic = design == "layered" and source_area in ("Models", "Services")
        if (http or layered_logic) and symbol.startswith("Microsoft.Data.Sqlite."):
            return "direct-sqlite-access"
        return None

    target_area = target[0] if len(target) > 1 else None
    if design == "layered":
        storage = target == ("Storage.cs",)
        if source_area == "Endpoints" and (target_area == "Data" or storage):
            return "layered-endpoint-persistence"
        if source_area in ("Services", "Models") and storage:
            return "layered-service-or-model-storage"
        if source_area == "Data" and target_area in ("Endpoints", "Services"):
            return "layered-data-to-endpoint-or-service"
    elif design == "vertical-slice":
        if (source_area == target_area == "Features" and len(source) >= 3 and len(target) >= 3
                and source[1] != target[1]):
            return "vertical-slice-cross-feature"
    elif target_area is not None and source_area != target_area and target[-1].endswith("Handler.cs"):
        return "module-handler-access"
    return None


def violations(design, edges):
    """Return distinct (rule, source, target file or external type) tuples."""
    if design not in DESIGNS:
        raise ValueError(f"unknown architecture: {design!r}")
    if not isinstance(edges, list):
        raise ValueError("expected a list of direct type dependencies")
    result = set()
    for edge in edges:
        if not isinstance(edge, dict) or edge.keys() != {"source", "target", "symbol"}:
            raise ValueError("every dependency must supply source, target and symbol")
        source = path_parts(edge["source"])
        target = path_parts(edge["target"]) if edge["target"] is not None else None
        symbol = edge["symbol"]
        if not isinstance(symbol, str):
            raise ValueError(f"expected a qualified target type: {symbol!r}")
        symbol = symbol.removeprefix("global::")
        if not all(symbol.split(".")) or any(char.isspace() or char in "<>[]():," for char in symbol):
            raise ValueError(f"expected a qualified target type: {symbol!r}")
        rule = violating_rule(design, source, target, symbol)
        if rule is not None:
            result.add((rule, edge["source"], edge["target"] if target is not None else symbol))
    return result


def compare(pair):
    """Compare a submission against the baseline under the same dependency rules."""
    if not isinstance(pair, dict) or pair.keys() != {"design", "baseline", "submission"}:
        raise ValueError("expected a paired input with design, baseline and submission")
    baseline = violations(pair["design"], pair["baseline"])
    added = violations(pair["design"], pair["submission"]) - baseline
    return {
        "boundary_violations": len(added),
        "added_dependencies": [dict(rule=rule, source=source, target=target) for rule, source, target in sorted(added)],
    }


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field in dependency input")
    return fields


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        report = compare(json.load(sys.stdin, object_pairs_hook=unique_fields))
    except ValueError as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
