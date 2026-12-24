#!/usr/bin/env python3
"""Extend the raw manifest, accepting only explicitly reviewed exceptions."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from wiki_root import resolve_root

MANIFEST = "_meta/raw-source-hashes.json"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def raw_files(root: Path) -> list[Path]:
    return sorted(p for p in (root / "raw").rglob("*") if p.is_file())


def build_manifest(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): file_sha256(p) for p in raw_files(root)}


def read_manifest(root: Path) -> dict[str, str]:
    data = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
        name.startswith("raw/") and isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value)
        for name, value in data.items()
    ):
        raise ValueError(f"Invalid raw manifest: {MANIFEST}")
    return data


def sync_manifest(root: Path, reviewed: frozenset[str] = frozenset()) -> bool:
    """Validate the entire delta before writing. Never bootstrap a lost baseline."""
    previous = read_manifest(root)
    current = build_manifest(root)
    removed = previous.keys() - current.keys()
    changed = {p for p in previous.keys() & current.keys() if previous[p] != current[p]}
    added = current.keys() - previous.keys()
    if reviewed != removed | changed:
        for kind, paths in (("changed", changed), ("missing", removed), ("not changed", reviewed - removed - changed)):
            for path in sorted(paths):
                print(f"{kind}: {path}", file=sys.stderr)
        print("Raw baseline unchanged. Investigate the listed paths before synchronization.", file=sys.stderr)
        return False

    if current != previous:
        (root / MANIFEST).write_text(
            json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(f"{MANIFEST}: {len(current)} files (added {len(added)}, removed {len(removed)}, changed {len(changed)})")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    parser.add_argument("--accept-change", action="append", default=[], metavar="raw/PATH",
                        help="Exact path of a reviewed change or removal. Repeat for each exception.")
    args = parser.parse_args(argv)
    try:
        return 0 if sync_manifest(resolve_root(args.root), frozenset(args.accept_change)) else 1
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
