#!/usr/bin/env python3
"""Emit unique HTTP(S) source URLs from raw Markdown frontmatter, not bodies."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from wiki_health_check import extract_frontmatter, is_live_file
from wiki_root import resolve_root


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
        frontmatter = extract_frontmatter(path.read_text(encoding="utf-8"))
        if frontmatter is None:
            continue
        source = re.search(r"^source_url:[ \t]*(\S[^\r\n]*)$", frontmatter, flags=re.M)
        if source:
            url = source[1].strip()
            if len(url) >= 2 and url[0] in "\"'" and url[0] == url[-1]:
                url = url[1:-1]
            if re.fullmatch(r"https?://[^\s<>]+", url, flags=re.I):
                urls.add(url)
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
