#!/usr/bin/env python3
"""Emit HTTP(S) provenance URLs without crawling captured prose."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from wiki_health_check import is_live_file
from wiki_markdown import FRONTMATTER, extract_frontmatter, frontmatter_value, parse_sources, source_key
from wiki_root import resolve_root


def provenance_urls(text: str) -> list[str]:
    fm = extract_frontmatter(text) or ""
    primary = frontmatter_value(fm, "source_url")
    if primary is not None:
        candidates = [primary]
    elif frontmatter_value(fm, "sources") is not None:
        candidates = parse_sources(fm)
    else:
        # Two legacy shapes: a first-line field or the opening Provenance section.
        header = FRONTMATTER.sub("", text, count=1).lstrip()
        match = re.match(r"(?:# [^\n]+\n\s*## Provenance\n\s*- )?Source URL:[ \t]*(\S+)[ \t]*(?:\n|$)", header)
        candidates = [match[1]] if match else []
    return [url for item in candidates if re.fullmatch(r"https?://[^\s<>]+", url := source_key(item), re.I)]


def source_urls(root: Path) -> list[str]:
    if not root.is_dir():
        raise FileNotFoundError(f"wiki root is not a directory: {root}")
    urls: set[str] = set()
    raw_dir = root / "raw"
    if not raw_dir.is_dir():
        return []
    for path in raw_dir.rglob("*.md"):
        if not is_live_file(root, path):
            continue
        urls.update(provenance_urls(path.read_text(encoding="utf-8")))
    return sorted(urls)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args(argv)
    try:
        for url in source_urls(resolve_root(args.root)):
            print(url)
        return 0
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
