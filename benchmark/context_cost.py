"""Offline byte-pair counts for ASCII Stockroom source, without agent calls."""

import argparse
import base64
import hashlib
import json
import re
from pathlib import Path

from benchmark.run import verified_sources, verify_inventory

# Reference vocabulary checksums and ASCII specializations of the token boundaries
# documented at https://github.com/openai/tiktoken/blob/main/tiktoken_ext/openai_public.py
CHECKSUMS = {
    "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
    "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
}
CONTRACTION = r"(?i:'(?:[sdmt]|ll|ve|re))"
PREFIX = r"[^\r\nA-Za-z0-9]?"
SYMBOLS = r" ?[^\sA-Za-z0-9]+"
PATTERNS = {
    "o200k_base": [PREFIX + r"[A-Z]*[a-z]+" + CONTRACTION + "?",
                   PREFIX + r"[A-Z]+[a-z]*" + CONTRACTION + "?",
                   r"[0-9]{1,3}", SYMBOLS + r"[\r\n/]*", r"\s*[\r\n]+", r"\s+(?!\S)", r"\s+"],
    "cl100k_base": [CONTRACTION, PREFIX + "[A-Za-z]+", r"[0-9]{1,3}",
                    SYMBOLS + r"[\r\n]*", r"\s+\Z", r"\s*[\r\n]", r"\s+(?!\S)", r"\s"],
}


def vocabulary(path, name):
    """Read an official rank file or a length-prefixed copy, verifying canonical bytes."""
    data = path.read_bytes()
    if data.startswith(b"\x01!"):
        i = 0
        lines = []
        while i < len(data):
            size = data[i]
            i += 1
            if size >= 128:
                if i == len(data):
                    raise ValueError("truncated vocabulary")
                size = size - 128 + 128 * data[i]
                i += 1
            if not size or i + size > len(data):
                raise ValueError("invalid vocabulary entry")
            lines.append(base64.b64encode(data[i:i+size]) + b" " + str(len(lines)).encode() + b"\n")
            i += size
        data = b"".join(lines)
    if hashlib.sha256(data).hexdigest() != CHECKSUMS[name]:
        raise ValueError(f"unverified vocabulary for {name}")
    return {base64.b64decode(key): int(rank) for key, rank in (line.split() for line in data.splitlines())}


class Counter:
    def __init__(self, name, ranks):
        self.ranks = ranks
        self.pattern = re.compile("|".join(PATTERNS[name]), re.ASCII)
        self.cache = {}

    def piece(self, raw):
        if raw in self.ranks:
            return 1
        if raw not in self.cache:
            parts = [raw[i:i+1] for i in range(len(raw))]
            while len(parts) > 1:
                pairs = ((self.ranks.get(a+b, float("inf")), i)
                         for i, (a, b) in enumerate(zip(parts, parts[1:])))
                rank, at = min(pairs)
                if rank == float("inf"):
                    break
                parts[at:at+2] = [parts[at] + parts[at+1]]
            self.cache[raw] = len(parts)
        return self.cache[raw]

    def count(self, data):
        data = data.replace(b"\r\n", b"\n")
        if not data.isascii() or b"\r" in data:
            raise ValueError("this counter supports ASCII files with LF or CRLF only")
        chunks = self.pattern.findall(data.decode("ascii"))
        if "".join(chunks).encode() != data:
            raise ValueError("unmatched input")
        return sum(self.piece(chunk.encode()) for chunk in chunks)


def footprint(counter, before, after):
    """Count complete changed C# files separately, once per snapshot."""
    touched = {k for k in before.keys() | after.keys()
               if k.endswith(".cs") and before.get(k) != after.get(k)}
    return {"files": len(touched),
            "baseline_tokens": sum(counter.count(v) for k, v in before.items() if k.endswith(".cs")),
            "touched_before": sum(counter.count(before.get(k, b"")) for k in touched),
            "touched_after": sum(counter.count(after.get(k, b"")) for k in touched)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--ranks", type=Path, required=True)
    parser.add_argument("--encoding", choices=CHECKSUMS, required=True)
    args = parser.parse_args()
    manifest, _ = verify_inventory(args.manifest)
    counter = Counter(args.encoding, vocabulary(args.ranks, args.encoding))
    sizes = {design: sum(counter.count(v) for p,v in verified_sources(manifest,design).items()
                         if p.suffix == ".cs") for design in manifest["sources"]}
    print(json.dumps({"encoding": args.encoding, "commit": manifest["commit"], "csharp_tokens": sizes}))
