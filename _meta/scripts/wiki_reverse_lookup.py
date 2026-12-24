#!/usr/bin/env python3
"""Read-only, on-demand source and relation lookup; stdout is a sorted JSON list."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from wiki_health_check import WikilinkResolver, is_formal_page, is_live_file, rel
from wiki_markdown import checked_frontmatter, extract_relations, parse_sources, source_key
from wiki_root import resolve_root


def resolve_target(links: WikilinkResolver, current: str, link: str) -> str:
    """Resolve strictly: unlike WikilinkResolver.resolve, any ambiguity is an error."""
    candidates = links.candidates(current, link)
    if len(candidates) != 1:
        raise ValueError(f"{current}: unresolved or ambiguous relation target {link!r}: {candidates}")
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
    links = WikilinkResolver(rel(root, p) for p in pages if is_formal_page(root, p))
    wanted = source_key(source) if source is not None else None
    for path in pages:
        if not is_formal_page(root, path):
            continue
        current = rel(root, path)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeError as exc:
            raise ValueError(f"{current}: {exc}") from exc
        fm = checked_frontmatter(text, current)
        try:
            page_sources = parse_sources(fm)
        except ValueError as exc:
            raise ValueError(f"{current}: {exc}") from exc
        if wanted is not None:
            if any(source_key(item) == wanted for item in page_sources):
                dependents.add(current)
            continue
        for kind, targets in extract_relations(text, current).items():
            for link in targets:
                resolved = resolve_target(links, current, link)
                if resolved == page:
                    relations.add((current, kind, resolved))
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
