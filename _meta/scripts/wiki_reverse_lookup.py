#!/usr/bin/env python3
"""Read-only, on-demand source and relation lookup; stdout is a sorted JSON list."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from wiki_health_check import (
    ALLOWED_RELATION_KEYS, RELATION_VALUE_PATTERN, WikilinkResolver, extract_frontmatter,
    is_formal_page, is_live_file, rel, strip_code,
)
from wiki_health_check import parse_sources as sources  # re-exported for callers
from wiki_root import resolve_root


def resolve_target(links: WikilinkResolver, current: str, link: str) -> str:
    """Resolve strictly: unlike WikilinkResolver.resolve, any ambiguity is an error."""
    candidates = links.candidates(current, link)
    if len(candidates) != 1:
        raise ValueError(f"unresolved or ambiguous relation target {link!r}: {candidates}")
    return candidates[0]


def markdown_pages(root: Path) -> list[Path]:
    def scan_error(error: OSError) -> None:
        raise error

    pages = []
    for directory, dirs, files in os.walk(root, onerror=scan_error):
        dirs[:] = [d for d in dirs if is_live_file(root, Path(directory) / d)]
        if any((Path(directory) / d).is_symlink() for d in dirs):
            raise ValueError(f"symlinked Wiki directory is not supported: {directory}")
        pages.extend(Path(directory) / f for f in files if f.endswith(".md") and is_live_file(root, Path(directory) / f))
    return sorted(pages)


def lookup(root: Path, *, source: str | None = None, page: str | None = None) -> list:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"wiki root is not a directory: {root}")
    if (source is None) == (page is None):
        raise ValueError("specify exactly one of source or page")
    if source is not None and not source.strip():
        raise ValueError("source must not be empty")
    # No persisted index: Markdown remains canonical, one scan per query.
    pages = markdown_pages(root)
    if any(p.resolve() != p or not p.resolve().is_relative_to(root) for p in pages):
        raise ValueError("symlinked Markdown is not supported")
    if page is not None:
        target = root / page
        if Path(page).is_absolute() or not target.resolve().is_relative_to(root):
            raise ValueError("page must be a Wiki-relative path")
        target = target.resolve()
        if target not in pages:
            raise ValueError(f"page does not exist: {page}")
        target.read_text(encoding="utf-8")  # Never treat unreadable input as no matches.
        page = rel(root, target)
    dependents: set[str] = set()
    relations: set[tuple[str, str, str]] = set()
    links = WikilinkResolver(rel(root, p) for p in pages)
    for path in pages:
        if not is_formal_page(root, path):
            continue
        try:
            text = path.read_text(encoding="utf-8")
            fm = extract_frontmatter(text)
            if fm is None:
                raise ValueError("missing or malformed frontmatter")
            page_sources = sources(fm)
            if source is not None:
                if source in page_sources:
                    dependents.add(rel(root, path))
                continue
            body = strip_code(text.split("\n---", 1)[1])
            sections = list(re.finditer(r"^##[ \t]+Relations[ \t]*$", body, re.M))
            for section in sections:
                block = re.split(r"^#{1,2}[ \t]+", body[section.end():], maxsplit=1, flags=re.M)[0]
                for line in block.splitlines():
                    if not line.strip() or line.lstrip().startswith("#"):
                        continue
                    match = re.fullmatch(r"\s*- ([a-z_]+):\s*(.*?)\s*", line)
                    if not match or match[1] not in ALLOWED_RELATION_KEYS or not RELATION_VALUE_PATTERN.fullmatch(match[2]):
                        raise ValueError(f"invalid Relations line: {line}")
                    for link in re.findall(r"\[\[([^\]]+)\]\]", match[2]):
                        resolved = resolve_target(links, rel(root, path), link)
                        if resolved == page:
                            relations.add((rel(root, path), match[1], resolved))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ValueError(f"{rel(root, path)}: {exc}") from exc
    if source is not None:
        return sorted(dependents)
    return [{"declared_by": p, "relation": k, "target": t} for p, k, t in sorted(relations)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source")
    mode.add_argument("--page")
    args = parser.parse_args(argv)
    try:
        result = lookup(resolve_root(args.root), source=args.source, page=args.page)
    except (OSError, UnicodeError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
