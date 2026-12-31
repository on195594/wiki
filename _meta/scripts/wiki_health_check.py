#!/usr/bin/env python3
"""Deterministic read-only health check for the local Hermes wiki.

Default root resolution: --root, OBSIDIAN_VAULT_PATH, then this repository.
Exit codes:
  0: pass (no P0/P1 issues)
  1: health check ran but P0/P1 issues exist
  2: CLI/runtime error
"""

from __future__ import annotations

import argparse
import itertools
import json
import posixpath
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterable
from datetime import date, datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from wiki_markdown import (
    FRONTMATTER, extract_frontmatter, frontmatter_value, parse_inline_list,
    parse_iso_date as parse_review_by, parse_relations, parse_sources, strip_code,
    sync_chapter_route, sync_topic_header, validate_frontmatter_yaml,
)
from wiki_root import resolve_root
from wiki_raw_hashes import MANIFEST as RAW_HASH_MANIFEST, file_sha256, read_manifest

CORE_FILES = {"index.md", "log.md", "SCHEMA.md"}
TINY_THRESHOLD = 120
# Calibrated 2026-08-11 against all 5995 formal-page pairs: median 0.055,
# p99 0.137, max 0.270 (the top pair being two genuinely distinct orchestration
# pages). 0.45 sits well clear of that, so it fires on a real re-ingestion
# rather than on topic overlap. Recalibrate if the corpus changes shape.
NEAR_DUPLICATE_THRESHOLD = 0.45
ALLOWED_SOURCE_PREFIXES = (
    "raw/",
    "entities/",
    "concepts/",
    "queries/",
    "comparisons/",
    "operations/",
    "repository:",
    "docs:",
)
LOCAL_SOURCE_PREFIXES = ("raw/", "entities/", "concepts/", "queries/", "comparisons/", "operations/")
REQUIRED_FORMAL_FIELDS = ("title", "created", "updated", "type", "tags", "sources", "status")
ALLOWED_FORMAL_TYPES = {
    "entity",
    "concept",
    "comparison",
    "query",
    "operation",
}
DIRECTORY_FORMAL_TYPES = {
    "entities": "entity",
    "concepts": "concept",
    "comparisons": "comparison",
    "queries": "query",
    "operations": "operation",
}
FORMAL_FILENAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
ALLOWED_FORMAL_STATUSES = {"draft", "stable", "active", "closed", "current"}
VOLATILE_MARKER = re.compile(r"^>[ \t]*\[!volatile\][ \t]*$")
VOLATILE_MARKER_START = re.compile(r"^>[ \t]*\[!volatile(?:\]|[ \t]|$)", re.I)
VOLATILE_FIELDS = {"verified_at", "review_by", "source"}


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def is_live_file(root: Path, path: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return False
    if ".git" in parts or ".pytest_cache" in parts:
        return False
    # Root .wiki-state/ is local runtime state, not Wiki content; the public
    # content check separately reports it if tracked. Checking parts[0] also
    # rejects the directory itself, so os.walk callers never descend into it.
    if parts and parts[0] in {"_backups", ".wiki-state"}:
        return False
    if ".bak." in path.name:
        return False
    return True


def is_backup_candidate(root: Path, path: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return False
    return ".bak." in path.name or bool(parts and parts[0] == "_backups")


def is_formal_page(root: Path, path: Path) -> bool:
    r = rel(root, path)
    return not (
        r in CORE_FILES
        or r.startswith("_meta/")
        or r.startswith("raw/")
    )


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def heading_slug(text: str) -> str:
    text = text.lower().replace(" ", "-")
    return "".join(c for c in text if c in "_-" or unicodedata.category(c)[0] in "LMN")


def heading_targets(path: Path) -> tuple[set[str], set[str]]:
    """Collect Markdown slugs and Obsidian heading names from common heading syntax."""
    text = FRONTMATTER.sub("", read_text(path), count=1)
    text = re.sub(r"<!--.*?-->", "", strip_code(text, strip_inline=False), flags=re.S)
    slugs: set[str] = set()
    names: set[str] = set()
    previous = ""
    for line in text.splitlines():
        atx = re.match(r"^ {0,3}#{1,6}[ \t]+(.*)$", line)
        if atx:
            title = re.sub(r"[ \t]+#+[ \t]*$", "", atx[1])
        elif previous and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", line):
            title = previous
        else:
            previous = line.strip()
            continue
        previous = ""
        title = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", title)
        title = re.sub(r"<[^>]+>|`+|\*+|(?<!\w)_+(?=\w)|(?<=\w)_+(?!\w)", "", title)
        title = unescape(title).strip()
        names.add(" ".join(title.casefold().split()))
        base = heading_slug(title)
        slug = base
        suffix = 0
        while slug in slugs:
            suffix += 1
            slug = f"{base}-{suffix}"
        slugs.add(slug)
    return slugs, names


def is_allowed_source(source: str) -> bool:
    return source.startswith(ALLOWED_SOURCE_PREFIXES) or bool(re.match(r"https?://", source))


def declared_tags(root: Path) -> set[str]:
    """Tags registered in the SCHEMA.md Tag Taxonomy section.

    An empty result means the section is missing or unparseable. Callers must
    report that as an issue rather than skip quietly: a tag check that silently
    stops enforcing is the failure this check exists to prevent.

    Code blocks are stripped first: a bullet inside a fenced example would
    otherwise register itself as a real tag, which is the one failure mode here
    that loosens the check without producing any output.
    """
    schema = root / "SCHEMA.md"
    if not schema.exists():
        return set()
    text = strip_code(read_text(schema))
    match = re.search(r"^## Tag Taxonomy\s*$(.*?)(?=^## |\Z)", text, flags=re.S | re.M)
    if not match:
        return set()
    return set(re.findall(r"^- ([a-z0-9-]+)\s*$", match.group(1), flags=re.M))


def volatile_blocks(text: str) -> list[dict[str, Any]]:
    """Parse supported claim-scoped callouts after removing code examples."""
    lines = strip_code(text).splitlines()
    blocks: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        if not VOLATILE_MARKER_START.match(lines[index]):
            index += 1
            continue
        start = index
        index += 1
        quoted: list[str] = []
        while index < len(lines) and lines[index].startswith(">"):
            quoted.append(lines[index][1:].lstrip(" \t"))
            index += 1
        errors: list[str] = []
        fields: dict[str, str] = {}
        if not VOLATILE_MARKER.fullmatch(lines[start]):
            errors.append("marker must be exactly '> [!volatile]'")
        try:
            separator = quoted.index("")
        except ValueError:
            separator = -1
            errors.append("metadata and claim must be separated by a quoted blank line")
        metadata = quoted[:separator] if separator >= 0 else quoted
        claim = quoted[separator + 1 :] if separator >= 0 else []
        if not any(line.strip() for line in claim):
            errors.append("block must contain a claim after metadata")
        for line in metadata:
            match = re.fullmatch(r"(verified_at|review_by|source):[ \t]*(.*)", line)
            if not match:
                errors.append(f"unsupported metadata line: {line!r}")
                continue
            key, value = match.groups()
            if key in fields:
                errors.append(f"duplicate metadata field: {key}")
            else:
                fields[key] = value.strip()
        missing = sorted(VOLATILE_FIELDS - fields.keys())
        if missing:
            errors.append("missing metadata fields: " + ", ".join(missing))
        if "source" in fields and not fields["source"]:
            errors.append("source must not be empty")
        blocks.append({"block": len(blocks) + 1, "fields": fields, "error": "; ".join(errors) or None})
    return blocks


def content_tokens(text: str) -> set[str]:
    """Bag of words used to compare two pages for near-duplication.

    Frontmatter and code blocks are dropped: shared tags and shared shell
    snippets make unrelated pages look alike. CJK is split into bigrams rather
    than whole runs, so `持仓监控` and `持仓管理` share a token instead of none.
    """
    text = FRONTMATTER.sub("", text, count=1)
    text = re.sub(r"```.*?```", "", text, flags=re.S).lower()
    tokens = set(re.findall(r"[a-z0-9][a-z0-9-]{2,}", text))
    for run in re.findall(r"[一-鿿]+", text):
        tokens.update(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def add_issue(issues: dict[str, list[dict[str, Any]]], severity: str, code: str, path: str, message: str, **extra: Any) -> None:
    item: dict[str, Any] = {"code": code, "path": path, "message": message}
    item.update(extra)
    issues[severity].append(item)


class WikilinkResolver:
    """Resolve `[[target]]` against a fixed set of repository-relative POSIX paths.

    `|label` and `#fragment` are ignored and an empty target means the linking
    page. A bare name matches Markdown filename stems; it exists if any page
    matches and resolves only when exactly one does. A path target (containing
    `/` or ending in `.md`) tries the repository root before the linking page's
    directory (only the latter after an explicit `./` or `../`), each as
    `<target>.md` then `<target>`, and resolves to the first hit. Callers choose
    the path universe, e.g. all live files for broken-link checks or formal
    pages only for `## Relations`.
    """

    def __init__(self, paths: Iterable[str]) -> None:
        self.paths = frozenset(paths)
        self.by_stem: dict[str, list[str]] = {}
        for path in sorted(self.paths):
            if path.endswith(".md"):
                self.by_stem.setdefault(posixpath.basename(path)[:-3], []).append(path)

    @staticmethod
    def _target(link: str) -> str:
        return link.split("|", 1)[0].split("#", 1)[0].strip()

    @staticmethod
    def _is_path(target: str) -> bool:
        return "/" in target or target.endswith(".md")

    def candidates(self, source: str, link: str) -> list[str]:
        """Return every matching path in resolution order."""
        target = self._target(link)
        if not target:
            return [source]
        if not self._is_path(target):
            return self.by_stem.get(target, [])
        names = (target,) if target.endswith(".md") else (target + ".md", target)
        bases = ("",) if not target.startswith(("./", "../")) else ()
        found: list[str] = []
        for base in (*bases, posixpath.dirname(source)):
            for name in names:
                path = posixpath.normpath(posixpath.join(base, name))
                if path in self.paths and path not in found:
                    found.append(path)
        return found

    def resolve(self, source: str, link: str) -> str | None:
        """Return the unambiguous target path, or None if missing or ambiguous."""
        found = self.candidates(source, link)
        if len(found) == 1 or (found and self._is_path(self._target(link))):
            return found[0]
        return None


def git_status(root: Path) -> dict[str, Any]:
    git_dir = root / ".git"
    if not git_dir.exists():
        return {"is_repo": False, "branch_line": None, "short_status": [], "dirty": False}
    proc = subprocess.run(
        ["git", "status", "--short", "--branch"],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    lines = proc.stdout.splitlines()
    branch = lines[0] if lines else None
    short = lines[1:] if len(lines) > 1 else []
    return {
        "is_repo": True,
        "branch_line": branch,
        "short_status": short,
        "dirty": bool(short),
        "returncode": proc.returncode,
    }


def build_report(root: Path, *, today: date | None = None) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"wiki root does not exist or is not a directory: {root}")

    all_files = [p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]
    live_md = sorted([p for p in all_files if p.suffix == ".md" and is_live_file(root, p)])
    backup_candidates = sorted([p for p in all_files if is_backup_candidate(root, p)])
    raw_files = sorted(p for p in all_files if rel(root, p).startswith("raw/"))
    raw_md = [p for p in live_md if rel(root, p).startswith("raw/")]
    formal = [p for p in live_md if is_formal_page(root, p)]

    distribution: dict[str, int] = {}
    for p in live_md:
        parts = p.relative_to(root).parts
        top = parts[0] if len(parts) > 1 else "(root)"
        distribution[top] = distribution.get(top, 0) + 1

    links = WikilinkResolver(rel(root, p) for p in all_files if is_live_file(root, p))
    relation_links = WikilinkResolver(rel(root, p) for p in formal)

    issues: dict[str, list[dict[str, Any]]] = {"P0": [], "P1": [], "P2": []}
    notes: list[str] = []
    today = today or datetime.now(timezone.utc).date()
    referenced_raw: set[str] = set()
    taxonomy = declared_tags(root)
    if not taxonomy:
        add_issue(issues, "P1", "unreadable_tag_taxonomy", "SCHEMA.md", "Tag Taxonomy section missing or unparseable; tag registration is not being enforced")

    for core in sorted(CORE_FILES):
        if not (root / core).exists():
            add_issue(issues, "P0", "missing_core_file", core, f"Missing core file: {core}")

    log_path = root / "log.md"
    if log_path.exists():
        log_dates = re.findall(r"^## \[(\d{4}-\d{2}-\d{2})\]", read_text(log_path), flags=re.M)
        if any(left < right for left, right in zip(log_dates, log_dates[1:])):
            add_issue(issues, "P1", "log_out_of_order", "log.md", "Log entries are not in descending date order")

    for retired_dir in ("_meta/plans", "_meta/reviews", "_meta/log-archive"):
        directory = root / retired_dir
        if directory.exists() and directory.is_dir():
            for item in sorted(directory.rglob("*")):
                if item.is_file():
                    add_issue(
                        issues,
                        "P1",
                        "non_public_task_artifact",
                        rel(root, item),
                        "Public wiki contains a retired task, review, or personal log artifact",
                    )

    for p in live_md:
        r = rel(root, p)
        text = read_text(p)
        lines = text.splitlines()
        if any(re.match(r"^\d+\|", line) for line in lines[:20]):
            add_issue(issues, "P0", "line_prefix_pollution", r, "Line-number prefix pollution near file start")
        stripped = text.strip()
        if not stripped:
            add_issue(issues, "P1", "empty_file", r, "Empty markdown file")
        elif len(stripped) < TINY_THRESHOLD:
            add_issue(issues, "P2", "tiny_file", r, f"Tiny file below {TINY_THRESHOLD} non-whitespace characters", chars=len(stripped))
        if is_formal_page(root, p):
            if not FORMAL_FILENAME_PATTERN.fullmatch(p.name):
                add_issue(
                    issues,
                    "P1",
                    "invalid_formal_filename",
                    r,
                    "Formal page filename must use lowercase ASCII letters, digits, and hyphens",
                    filename=p.name,
                )
            body = FRONTMATTER.sub("", text, count=1)
            if not re.search(r"^#\s+\S", body, flags=re.M):
                add_issue(issues, "P1", "missing_h1", r, "Formal page missing H1 heading")
            if not re.search(r"^##\s+Summary\s*$", body, flags=re.M):
                add_issue(issues, "P2", "missing_summary", r, "Formal page missing ## Summary")
            frontmatter = extract_frontmatter(text)
            if not re.match(r"^---[ \t]*\n", text):
                add_issue(issues, "P1", "missing_frontmatter", r, "Formal page missing YAML frontmatter")
            elif frontmatter is None:
                add_issue(issues, "P1", "unterminated_frontmatter", r, "Formal page opens YAML frontmatter without a closing '---' line, so required fields cannot be checked")
            page_sources: set[str] = set()
            if frontmatter is not None:
                yaml_errors = validate_frontmatter_yaml(frontmatter)
                if yaml_errors:
                    add_issue(
                        issues,
                        "P1",
                        "invalid_frontmatter_yaml",
                        r,
                        "Formal page frontmatter is not valid YAML 1.2 mapping syntax",
                        detail="; ".join(yaml_errors),
                    )
                values = {field: frontmatter_value(frontmatter, field) for field in REQUIRED_FORMAL_FIELDS}
                for field, value in values.items():
                    if value is None or (field == "title" and not value):
                        add_issue(
                            issues,
                            "P1",
                            "missing_frontmatter_field",
                            r,
                            "Formal page missing required frontmatter field",
                            field=field,
                        )
                if values["created"] is not None and parse_review_by(values["created"]) is None:
                    add_issue(
                        issues,
                        "P1",
                        "malformed_created",
                        r,
                        "created is not a YYYY-MM-DD date",
                        value=values["created"],
                    )
                if values["updated"] is not None and parse_review_by(values["updated"]) is None:
                    add_issue(
                        issues,
                        "P1",
                        "malformed_updated",
                        r,
                        "updated is not a YYYY-MM-DD date",
                        value=values["updated"],
                    )
                type_value = values["type"]
                if type_value is not None and type_value not in ALLOWED_FORMAL_TYPES:
                    add_issue(
                        issues,
                        "P1",
                        "invalid_formal_type",
                        r,
                        "Formal page type is outside the SCHEMA.md enum",
                        value=type_value,
                    )
                elif type_value in ALLOWED_FORMAL_TYPES and "/" in r:
                    top_dir = Path(r).parts[0]
                    expected_type = DIRECTORY_FORMAL_TYPES.get(top_dir)
                    if expected_type is not None and type_value != expected_type:
                        add_issue(
                            issues,
                            "P1",
                            "formal_type_directory_mismatch",
                            r,
                            f"Formal page in '{top_dir}/' must declare type '{expected_type}'",
                            value=type_value,
                            expected=expected_type,
                        )
                status_value = values["status"]
                if status_value is not None and status_value not in ALLOWED_FORMAL_STATUSES:
                    add_issue(
                        issues,
                        "P1",
                        "invalid_formal_status",
                        r,
                        "Formal page status is outside the SCHEMA.md enum",
                        value=status_value,
                    )
                tags_value = frontmatter_value(frontmatter, "tags")
                if tags_value is not None and taxonomy:
                    for tag in parse_inline_list(tags_value):
                        if tag not in taxonomy:
                            add_issue(issues, "P1", "unregistered_tag", r, "Tag is not registered in the SCHEMA.md tag taxonomy", tag=tag)
                review_by_value = frontmatter_value(frontmatter, "review_by")
                volatility = frontmatter_value(frontmatter, "volatility")
                verified_value = frontmatter_value(frontmatter, "verified_at")
                if volatility is not None and volatility not in {"low", "medium", "high"}:
                    add_issue(issues, "P1", "invalid_volatility", r, "volatility must be low, medium or high", value=volatility)
                if verified_value is not None:
                    verified = parse_review_by(verified_value)
                    if verified is None:
                        add_issue(issues, "P1", "malformed_verified_at", r, "verified_at is not a YYYY-MM-DD date", value=verified_value)
                    elif verified > today:
                        add_issue(issues, "P1", "future_verified_at", r, "verified_at cannot record a future verification", value=verified_value)
                    updated = parse_review_by(values["updated"] or "")
                    if verified and updated and verified > updated:
                        add_issue(issues, "P2", "verified_after_updated", r, "verified_at is later than updated")
                    if volatility == "high" and review_by_value is None:
                        add_issue(issues, "P2", "missing_review_by", r, "High volatility page with verified_at needs review_by")
                if review_by_value is not None:
                    review_by = parse_review_by(review_by_value)
                    if review_by is None:
                        add_issue(issues, "P1", "malformed_review_by", r, "review_by is not a YYYY-MM-DD date, so the expiry it declares can never fire", value=review_by_value)
                    elif review_by < today:
                        add_issue(issues, "P2", "page_due_for_review", r, "review_by date has passed; re-read the page against its current upstream subject", review_by=review_by_value)
                sources_value = frontmatter_value(frontmatter, "sources")
                if sources_value is None:
                    add_issue(issues, "P2", "missing_sources", r, "Formal page missing sources frontmatter")
                else:
                    try:
                        page_sources = set(parse_sources(frontmatter))
                    except ValueError as exc:
                        add_issue(issues, "P1", "invalid_sources", r, f"sources cannot be parsed as a list ({exc}); quote items containing commas", value=sources_value)
                    for source in page_sources:
                        if "/tmp/" in source or source.startswith("/tmp/"):
                            add_issue(issues, "P2", "tmp_source", r, "Source uses non-durable /tmp path", source=source)
                        if not is_allowed_source(source):
                            add_issue(issues, "P2", "unexpected_source_form", r, "Source does not match SCHEMA.md allowed source forms", source=source)
                        # In-repo path sources must exist; retired evidence is cited
                        # as `repository:<commit>...` or a public URL, which stay unchecked.
                        elif source.startswith(LOCAL_SOURCE_PREFIXES) and not (root / source.split("#", 1)[0]).exists():
                            add_issue(issues, "P1", "missing_source_target", r, "Source path does not exist in the wiki; cite retired evidence by commit or public URL", source=source)
                        if source.startswith("raw/"):
                            referenced_raw.add(source.split("#", 1)[0])
            for block in volatile_blocks(body):
                block_number = block["block"]
                if block["error"]:
                    add_issue(
                        issues,
                        "P1",
                        "unsupported_volatile_block",
                        r,
                        "Local [!volatile] block does not match the supported claim-scoped format",
                        block=block_number,
                        detail=block["error"],
                    )
                    continue
                fields = block["fields"]
                verified = parse_review_by(fields["verified_at"])
                review_by = parse_review_by(fields["review_by"])
                if verified is None:
                    add_issue(issues, "P1", "malformed_volatile_verified_at", r, "Local verified_at is not a YYYY-MM-DD date", block=block_number, value=fields["verified_at"])
                elif verified > today:
                    add_issue(issues, "P1", "future_volatile_verified_at", r, "Local verified_at cannot record a future verification", block=block_number, value=fields["verified_at"])
                if review_by is None:
                    add_issue(issues, "P1", "malformed_volatile_review_by", r, "Local review_by is not a YYYY-MM-DD date", block=block_number, value=fields["review_by"])
                elif review_by < today:
                    add_issue(issues, "P2", "volatile_block_due_for_review", r, "Local review_by date has passed; only this claim scope is due for review", block=block_number, review_by=fields["review_by"])
                if verified is not None and review_by is not None and verified > review_by:
                    add_issue(issues, "P1", "invalid_volatile_date_range", r, "Local verified_at must not be later than review_by", block=block_number)
                if fields["source"] not in page_sources:
                    add_issue(issues, "P1", "volatile_source_not_declared", r, "Local source must also appear in page frontmatter sources", block=block_number, source=fields["source"])
            clean_body = strip_code(body)
            clean_prose = re.sub(r"<!--.*?-->", "", clean_body, flags=re.S)
            outbound_wikilinks = [
                m.group(1).split("|", 1)[0].split("#", 1)[0].strip()
                for m in re.finditer(r"\[\[([^\]]+)\]\]", clean_prose)
            ]
            if sum(1 for target in outbound_wikilinks if target) < 2:
                add_issue(
                    issues,
                    "P2",
                    "insufficient_wikilinks",
                    r,
                    "Formal page has fewer than 2 outbound [[wikilinks]]",
                    count=sum(1 for target in outbound_wikilinks if target),
                )
            no_fenced = re.sub(r"<!--.*?-->", "", strip_code(body, strip_inline=False), flags=re.S)
            for code_match in re.finditer(r"(`+)(.+?)\1", no_fenced, flags=re.S):
                for wl_match in re.finditer(r"\[\[([^\]]+)\]\]", code_match.group(2)):
                    raw_target = wl_match.group(1).split("|", 1)[0].split("#", 1)[0].strip()
                    if raw_target and relation_links.resolve(r, raw_target) is not None:
                        add_issue(
                            issues,
                            "P2",
                            "backticked_formal_wikilink",
                            r,
                            "Formal-page [[wikilink]] in prose is wrapped in inline backticks",
                            target=wl_match.group(1),
                        )
            declared_relation_targets: set[str] = set()
            try:
                if sync_chapter_route(text) != text:
                    add_issue(issues, "P2", "stale_chapter_route", r, "Chapter route needs synchronization")
            except ValueError as exc:
                add_issue(issues, "P2", "manual_chapter_route", r, str(exc))
            relations, problems = parse_relations(text)
            for problem in problems:
                add_issue(issues, "P2" if problem["code"] == "duplicate_relation_key" else "P1", path=r, **problem)
            for key, targets in relations.items():
                for target in targets:
                    resolved_rel = relation_links.resolve(r, target)
                    if resolved_rel is not None:
                        declared_relation_targets.add(resolved_rel)
                    elif links.candidates(r, target):
                        add_issue(issues, "P2", "invalid_relation_target", r,
                                  "Relations target must resolve to exactly one formal page", key=key, target=target)
            related_match = re.search(r"^##[ \t]+Related[ \t]*$", clean_prose, flags=re.M)
            if related_match:
                related_body = clean_prose[related_match.end():]
                next_rel_h = re.search(r"^##\s+", related_body, flags=re.M)
                if next_rel_h:
                    related_body = related_body[:next_rel_h.start()]
                for target in re.findall(r"\[\[([^\]]+)\]\]", related_body):
                    raw_target = target.split("|", 1)[0].split("#", 1)[0].strip()
                    resolved_related = relation_links.resolve(r, raw_target)
                    if resolved_related is not None and resolved_related not in declared_relation_targets:
                        add_issue(
                            issues,
                            "P2",
                            "related_missing_from_relations",
                            r,
                            "Formal page linked in '## Related' must also be declared in '## Relations'",
                            target=target,
                        )

    formal_paths = set(formal)
    def navigation_text(path: Path) -> str:
        return re.sub(r"<!--.*?-->", "", strip_code(read_text(path)), flags=re.S)

    # Only the explicitly linked secondary directory counts as index coverage.
    # Arbitrary administrative pages must not hide an unreachable formal page.
    index_path = root / "index.md"
    topic_path = root / "_meta/topic-index.md"
    navigation_paths = {index_path}
    if index_path.exists():
        entry = navigation_text(index_path)
        if re.search(r"(?<!!)\[[^\]]+\]\((?:\./)?_meta/topic-index\.md(?:#[^)]*)?\)", entry) or any(
            links.resolve("index.md", match.group(1)) == "_meta/topic-index.md"
            for match in re.finditer(r"\[\[([^\]]+)\]\]", entry)
        ):
            navigation_paths.add(topic_path)
    inbound: dict[Path, set[Path]] = {p: set() for p in formal}
    anchor_cache: dict[Path, tuple[set[str], set[str]]] = {}

    def check_heading(source: Path, target: Path, fragment: str, link: str, *, wiki: bool) -> None:
        fragment = unquote(fragment)
        # Raw bodies may retain fragments from the original website, not the Wiki.
        if rel(root, source).startswith("raw/") or not fragment or target.suffix != ".md" or not target.is_file():
            return
        if (wiki and fragment.startswith("^")) or fragment.startswith(":~:"):
            return  # Obsidian block IDs and browser text fragments are not headings.
        if target not in anchor_cache:
            anchor_cache[target] = heading_targets(target)
        slugs, names = anchor_cache[target]
        found = " ".join(fragment.casefold().split()) in names if wiki else fragment in slugs
        if not found:
            severity = "P0" if source in navigation_paths else "P1"
            add_issue(issues, severity, "broken_heading_anchor", rel(root, source),
                      "Heading not found in linked Markdown page", target=link)

    for p in live_md:
        r = rel(root, p)
        text = navigation_text(p)
        for match in re.finditer(r"\[\[([^\]]+)\]\]", text):
            link = match.group(1).split("|", 1)[0].strip()
            target, _, fragment = link.partition("#")
            target = target.strip()
            if not links.candidates(r, target):
                add_issue(issues, "P0", "broken_wikilink", r, "Broken wikilink", target=target)
                continue
            resolved = links.resolve(r, target)
            target_path = root / resolved if resolved else None
            if target_path is not None:
                check_heading(p, target_path, fragment, link, wiki=True)
            if target and target_path in formal_paths:
                inbound[target_path].add(p)
            if target and resolved and resolved.startswith("raw/") and not r.startswith("raw/") and r != "log.md":
                referenced_raw.add(resolved)
        for match in re.finditer(r"(?<!!)\[[^\]]+\]\(([^)]+)\)", text):
            url = re.split(r"\s+['\"]", match.group(1).strip(), maxsplit=1)[0]
            if url.startswith("<") and url.endswith(">"):
                url = url[1:-1]
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url) or url.startswith("//"):
                continue
            target, _, fragment = url.partition("#")
            candidate = (p.parent / unquote(target.strip())).resolve() if target.strip() else p
            if candidate.is_relative_to(root):
                if not candidate.exists():
                    severity, code = ("P0", "broken_index_target") if p in navigation_paths else ("P1", "broken_markdown_link")
                    add_issue(issues, severity, code, r, "Broken relative Markdown link", target=url)
                else:
                    check_heading(p, candidate, fragment, url, wiki=False)
                    if not r.startswith("raw/") and r != "log.md":
                        cand_rel = rel(root, candidate)
                        if cand_rel.startswith("raw/"):
                            referenced_raw.add(cand_rel)
            if target and candidate in formal_paths:
                inbound[candidate].add(p)

    for target_path, sources in inbound.items():
        target_rel = rel(root, target_path)
        frontmatter = extract_frontmatter(read_text(target_path)) or ""
        if frontmatter_value(frontmatter, "status") == "closed":
            continue
        sources.discard(target_path)
        semantic_sources = sources & formal_paths
        if semantic_sources:
            continue
        if sources & navigation_paths:
            add_issue(issues, "P2", "index_only_inbound", target_rel, "Formal page is linked only from administrative files")
        else:
            add_issue(issues, "P2", "orphan_formal_page", target_rel, "Formal page has no inbound links from another formal page")

    # The linked topic directory is the full page list (SCHEMA.md Conventions);
    # index.md holds task entries only, so it counts as coverage only when no
    # topic directory is linked.
    coverage_path = topic_path if topic_path in navigation_paths else index_path
    index_links: set[str] = set()
    coverage_links: set[str] = set()
    if index_path.exists():
        for navigation in navigation_paths:
            if not navigation.exists():
                continue  # The relative-link check above reports the missing directory.
            index_text = navigation_text(navigation)
            for match in re.finditer(r"\[\[([^\]]+)\]\]", index_text):
                target = match.group(1).split("|", 1)[0].split("#", 1)[0].strip()
                if target:
                    index_links.add(target)
                    if navigation == coverage_path:
                        coverage_links.add(target)
                    if not links.candidates(rel(root, navigation), target):
                        add_issue(issues, "P0", "broken_index_target", rel(root, navigation), "Index target does not resolve", target=target)
    else:
        add_issue(issues, "P0", "missing_index", "index.md", "Missing index.md")

    known_unindexed_drafts = 0
    indexed_formal_count = 0
    for p in formal:
        r = rel(root, p)
        no_ext = r[:-3] if r.endswith(".md") else r
        if p.stem in coverage_links or no_ext in coverage_links or coverage_path in inbound[p]:
            indexed_formal_count += 1
            continue
        text = read_text(p)
        status = frontmatter_value(extract_frontmatter(text) or "", "status")
        if r.startswith("queries/") and status == "closed":
            continue
        if r.startswith("queries/") and status == "draft":
            known_unindexed_drafts += 1
            add_issue(issues, "P2", "known_unindexed_draft_query", r, "Draft query missing from the topic directory; list it there marked as draft", status=status)
        else:
            add_issue(issues, "P1", "unexpected_unindexed_formal_page", r, "Formal page missing from index", status=status)

    if coverage_path == topic_path and topic_path.exists():
        topic_text = read_text(topic_path)
        count_match = re.search(r"\bIndexed pages:\s*(\d+)\b", navigation_text(topic_path))
        if count_match and int(count_match.group(1)) != indexed_formal_count:
            add_issue(
                issues,
                "P1",
                "topic_index_count_mismatch",
                rel(root, topic_path),
                "Topic index 'Indexed pages' count does not match actual indexed formal pages",
                declared=int(count_match.group(1)),
                actual=indexed_formal_count,
            )

        elif topic_text != sync_topic_header(topic_text, indexed_formal_count):
            add_issue(issues, "P2", "stale_topic_date", rel(root, topic_path), "Topic header date differs from updated")

    non_raw_corpus: list[str] = [
        read_text(p)
        for p in live_md
        if not (r := rel(root, p)).startswith("raw/") and r != "log.md"
    ]
    for raw in raw_files:
        r = rel(root, raw)
        if r in referenced_raw:
            continue
        exact_pat = re.compile(r"(?<![A-Za-z0-9_./-])" + re.escape(r) + r"(?![A-Za-z0-9_./-])")
        if not any(exact_pat.search(text) for text in non_raw_corpus):
            add_issue(issues, "P1", "unreferenced_raw_source", r, "Raw source file has no active non-log Wiki reference")

    try:
        recorded_hashes = read_manifest(root)
    except (OSError, ValueError):
        add_issue(issues, "P1", "unreadable_raw_hash_manifest", RAW_HASH_MANIFEST, "Raw source hash manifest missing or unparseable; raw/ immutability is not being enforced")
    else:
        for p in raw_files:
            r = rel(root, p)
            recorded = recorded_hashes.get(r)
            if recorded is None:
                add_issue(issues, "P2", "unhashed_raw_source", r, f"Raw source has no entry in {RAW_HASH_MANIFEST}; run wiki_raw_hashes.py")
            elif recorded != file_sha256(p):
                add_issue(issues, "P1", "raw_source_drift", r, "Raw source content no longer matches its recorded hash; pages citing it may no longer describe what it says")
        present = {rel(root, p) for p in raw_files}
        for r in sorted(set(recorded_hashes) - present):
            add_issue(issues, "P1", "missing_raw_source", r, f"{RAW_HASH_MANIFEST} records a raw file that no longer exists; restore the file or review the removal per the raw manifest runbook")

    # ponytail: O(n^2) over formal pages — 5995 pairs at 110 pages is instant.
    # Around 1000 pages this becomes the slowest check; switch to MinHash/LSH
    # then rather than raising the threshold to hide the cost.
    formal_tokens = {rel(root, p): content_tokens(read_text(p)) for p in formal}
    for (left, left_tokens), (right, right_tokens) in itertools.combinations(sorted(formal_tokens.items()), 2):
        if not left_tokens or not right_tokens:
            continue
        similarity = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
        if similarity > NEAR_DUPLICATE_THRESHOLD:
            add_issue(issues, "P2", "near_duplicate_pages", left, "Formal pages overlap enough to be a re-ingestion of the same subject", other=right, similarity=round(similarity, 3))

    if backup_candidates:
        add_issue(
            issues,
            "P2",
            "in_vault_backup_candidates",
            ".",
            "In-vault backup artifacts remain",
            count=len(backup_candidates),
            sample=[rel(root, p) for p in backup_candidates[:20]],
        )

    if known_unindexed_drafts:
        notes.append(f"{known_unindexed_drafts} draft query page(s) are missing from the topic directory (P2 reminder).")
    notes.append("Inline-code and fenced-code wikilink examples are ignored during link checks.")
    notes.append("Root core files and _meta/ pages are excluded from formal frontmatter/H1 requirements.")
    notes.append(f"Freshness dates are evaluated against the UTC date ({today.isoformat()}); expiry starts the day after review_by.")
    notes.append("Passing a local [!volatile] block check validates only that claim scope, not the whole page.")

    result = {
        "root": str(root),
        "counts": {
            "live_markdown": len(live_md),
            "formal_pages": len(formal),
            "raw_markdown": len(raw_md),
            "index_wikilinks": len(index_links),
            "indexed_formal_pages": indexed_formal_count,
            "backup_candidates": len(backup_candidates),
            "distribution": dict(sorted(distribution.items())),
        },
        "git_status": git_status(root),
        "issues": issues,
        "notes": notes,
        "pass": not issues["P0"] and not issues["P1"],
    }
    return result


def markdown_report(result: dict[str, Any]) -> str:
    status = "PASS" if result["pass"] else "FAIL"
    counts = result["counts"]
    lines = [
        f"# Wiki Health Check: {status}",
        "",
        f"Root: `{result['root']}`",
        f"Git: `{result['git_status'].get('branch_line')}`; dirty: `{result['git_status'].get('dirty')}`",
        "",
        "## Counts",
        f"- Live markdown: `{counts['live_markdown']}`",
        f"- Formal pages: `{counts['formal_pages']}`",
        f"- Raw markdown: `{counts['raw_markdown']}`",
        f"- Index wikilinks: `{counts['index_wikilinks']}`",
        f"- Backup candidates: `{counts['backup_candidates']}`",
        "",
        "## Issues",
    ]
    for severity in ("P0", "P1", "P2"):
        items = result["issues"][severity]
        lines.append(f"### {severity}: {len(items)}")
        if not items:
            lines.append("- None")
        else:
            for item in items:
                target = f" target=`{item['target']}`" if "target" in item else ""
                extra = f" count=`{item['count']}`" if "count" in item else ""
                block = f" block=`{item['block']}`" if "block" in item else ""
                lines.append(f"- `{item['code']}` `{item['path']}` — {item['message']}{target}{extra}{block}")
        lines.append("")
    lines.append("## Notes")
    for note in result["notes"]:
        lines.append(f"- {note}")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Hermes wiki health check")
    parser.add_argument("--root")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    args = parser.parse_args(argv)

    try:
        report = build_report(resolve_root(args.root))
    except Exception as exc:  # noqa: BLE001 - CLI error path should be explicit and compact.
        print(json.dumps({"pass": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(markdown_report(report), end="")
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
