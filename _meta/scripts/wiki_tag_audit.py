#!/usr/bin/env python3
"""Read-only tag taxonomy audit for the local Hermes wiki.

Exit codes:
  0: audit complete, no undeclared tags found
  1: audit complete, undeclared tags found
  2: CLI/runtime error
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from wiki_health_check import declared_tags, is_formal_page, is_live_file, rel
from wiki_markdown import checked_frontmatter, frontmatter_value, parse_inline_list
from wiki_root import resolve_root


def build_report(root: Path) -> dict[str, Any]:
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"wiki root does not exist or is not a directory: {root}")
    schema_path = root / "SCHEMA.md"
    if not schema_path.exists():
        raise FileNotFoundError(f"missing schema: {schema_path}")

    declared = sorted(declared_tags(root))
    if not declared:
        raise ValueError("Tag Taxonomy missing or unparseable in SCHEMA.md")
    declared_set = set(declared)
    tag_counts: Counter[str] = Counter()
    files_by_tag: dict[str, list[str]] = defaultdict(list)
    duplicate_tag_files: list[dict[str, Any]] = []
    tagged_pages = 0

    for path in sorted(p for p in root.rglob("*.md") if is_live_file(root, p)):
        if not is_formal_page(root, path):
            continue
        fm = checked_frontmatter(path.read_text(encoding="utf-8"), rel(root, path))
        tags = parse_inline_list(frontmatter_value(fm, "tags") or "")
        if not tags:
            continue
        tagged_pages += 1
        counts = Counter(tags)
        duplicates = sorted(tag for tag, count in counts.items() if count > 1)
        if duplicates:
            duplicate_tag_files.append({"path": rel(root, path), "duplicates": duplicates})
        for tag in tags:
            tag_counts[tag] += 1
            files_by_tag[tag].append(rel(root, path))

    undeclared = {tag: count for tag, count in sorted(tag_counts.items()) if tag not in declared_set}
    declared_unused = [tag for tag in declared if tag not in tag_counts]
    high_frequency_candidates = {
        tag: count
        for tag, count in sorted(undeclared.items(), key=lambda item: (-item[1], item[0]))
        if count >= 3
    }

    return {
        "root": str(root),
        "declared_count": len(declared),
        "declared_tags": declared,
        "tagged_pages": tagged_pages,
        "actual_unique_count": len(tag_counts),
        "actual_tag_counts": dict(sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))),
        "undeclared_unique_count": len(undeclared),
        "undeclared_instance_count": sum(undeclared.values()),
        "undeclared_tags": dict(sorted(undeclared.items(), key=lambda item: (-item[1], item[0]))),
        "declared_unused_tags": declared_unused,
        "high_frequency_candidates": high_frequency_candidates,
        "duplicate_tag_files": duplicate_tag_files,
        "files_by_tag": {tag: files_by_tag[tag] for tag in sorted(files_by_tag)},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit wiki frontmatter tags against SCHEMA.md taxonomy")
    parser.add_argument("--root")
    parser.add_argument("--format", choices=["json", "text"], default="text")
    args = parser.parse_args(argv)

    try:
        root = resolve_root(args.root)
        report = build_report(root)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"declared_count: {report['declared_count']}")
        print(f"tagged_pages: {report['tagged_pages']}")
        print(f"actual_unique_count: {report['actual_unique_count']}")
        print(f"undeclared_unique_count: {report['undeclared_unique_count']}")
        print(f"undeclared_instance_count: {report['undeclared_instance_count']}")
        print("top_undeclared:")
        for tag, count in list(report["undeclared_tags"].items())[:30]:
            print(f"  {tag}: {count}")

    return 1 if report["undeclared_unique_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
