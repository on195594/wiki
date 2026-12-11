#!/usr/bin/env python3
"""Deterministic formal-page aliases validator for the Markdown Wiki.

Enforces the converged alias rules in SCHEMA.md and
concepts/hermes-wiki-lint-and-health-check-standards.md using only the Python
standard library:
  - P1: non-string scalar, empty/untrimmed string, malformed inline list,
        repeating own filename stem (slug), shadowing registered SCHEMA.md tags,
        pure-ASCII alias violating lowercase-kebab-case, active-vs-active stem
        collision, and cross-page duplicate alias across non-closed formal pages.
  - P2: unquoted comma-split corporate/citation-year fragments (e.g. [Acme, Inc.]
        or [Smith, 2026]), intra-page duplicate alias, collision between two
        closed pages, and shared alias with a closed page lacking an explicit
        `supersedes` edge.
  - Short-circuit: entries already flagged for self-stem repetition, tag
        shadowing, or comma-split fragments do not cascade into cross-page
        shared-alias findings.

Exit codes (matching _meta/wiki-health-check-runbook.md):
  0 - completed with zero P1 findings (P2 warnings may be present)
  1 - completed with one or more blocking P1 findings
  2 - CLI, root-resolution, or unreadable-schema error
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sys
from typing import Iterable, Literal, Mapping, Sequence
import unicodedata

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from wiki_catalog import extract_relations
from wiki_health_check import WikilinkResolver, declared_tags, is_formal_page, is_live_file
from wiki_root import resolve_root

Severity = Literal["P1", "P2"]

ASCII_KEBAB_RE: re.Pattern[str] = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
YEAR_FRAGMENT_RE: re.Pattern[str] = re.compile(r"^(?:19|20)\d{2}[a-z]?$")
NUMERIC_LITERAL_RE: re.Pattern[str] = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")

YAML_NON_STRING_LITERALS: frozenset[str] = frozenset({
    "true", "false", "null", "~",
})

# Isolated fragments commonly produced when an unquoted inline YAML list splits
# on an embedded comma, e.g. `aliases: [Squarespace, Inc.]` or `[Smith, 2026]`.
SPLIT_LEGAL_AND_CITATION_SUFFIXES: frozenset[str] = frozenset({
    "inc", "inc.", "incorporated",
    "llc", "l.l.c.", "llp", "l.l.p.", "lp", "l.p.",
    "ltd", "ltd.", "limited",
    "corp", "corp.", "corporation", "co", "co.",
    "plc", "p.l.c.", "gmbh", "ag", "s.a.", "b.v.", "nv", "n.v.",
    "pte", "pte.", "kk", "k.k.", "sarl", "s.p.a.", "oy", "ab",
    "n.a.", "et al", "et al.", "jr", "jr.", "sr", "sr.",
    "有限公司", "有限责任公司", "股份有限公司", "集团",
})


class WikiAuditError(RuntimeError):
    """Raised when the repository root or SCHEMA.md cannot be resolved."""


@dataclass(frozen=True, slots=True)
class ParsedAliasToken:
    raw_text: str
    quoted: bool
    in_multi_item_flow: bool = False


@dataclass(frozen=True, slots=True)
class FormalPageAliasRecord:
    path: str
    status: str
    aliases: tuple[ParsedAliasToken, ...]
    supersedes: frozenset[str] = frozenset()
    syntax_error: str | None = None


@dataclass(frozen=True, slots=True)
class AliasFinding:
    severity: Severity
    code: str
    path: str
    alias: str
    detail: str


@dataclass(frozen=True, slots=True)
class AliasAuditReport:
    root: str
    scanned_pages: int
    total_aliases: int
    p1_count: int
    p2_count: int
    findings: tuple[AliasFinding, ...]

    @property
    def ok(self) -> bool:
        return self.p1_count == 0


def resolve_wiki_root(
    explicit_root: str | Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
    script_file: Path | None = None,
) -> Path:
    """Resolve repository root per _meta/wiki-health-check-runbook.md order:
    1. explicit --root
    2. existing OBSIDIAN_VAULT_PATH
    3. repository containing the script (_meta/scripts/<script>.py -> parents[2])
    """
    root = resolve_root(explicit_root, environ=os.environ if env is None else env, script_file=script_file or __file__)
    if not (root / "SCHEMA.md").is_file():
        raise WikiAuditError(f"Wiki root does not contain SCHEMA.md: {root}")
    return root


def iter_markdown_files(root: Path) -> list[Path]:
    paths: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d != "__pycache__" and is_live_file(root, Path(dirpath) / d)
        )
        for fname in sorted(filenames):
            path = Path(dirpath) / fname
            if fname.endswith(".md") and is_live_file(root, path):
                paths.append(path)
    paths.sort(key=lambda p: p.relative_to(root).as_posix())
    return paths


def normalize_alias_key(text: str) -> str:
    """Trim outer whitespace and fold case without merging distinct spellings."""
    return text.strip().casefold()


def _parse_yaml_scalar_token(raw_item: str) -> tuple[str, bool]:
    """Parse one trimmed YAML scalar item, returning (unquoted_text, was_quoted)."""
    if len(raw_item) >= 2 and raw_item[0] == raw_item[-1] and raw_item[0] in ("'", '"'):
        q = raw_item[0]
        inner = raw_item[1:-1]
        if q == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        else:
            inner = inner.replace("''", "'")
        return inner, True
    return raw_item, False


def _parse_flow_list(raw_value: str) -> tuple[tuple[ParsedAliasToken, ...], str | None]:
    """Parse inline `[a, "b, Inc.", c]` list without third-party YAML libraries."""
    val = raw_value.strip()
    if not (val.startswith("[") and val.endswith("]")):
        return (), f"aliases flow value must be enclosed in [...], got: {raw_value!r}"
    inner = val[1:-1]
    if not inner.strip():
        return (), None

    raw_segments: list[str] = []
    buf: list[str] = []
    quote: str = ""
    escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"') and all(s.isspace() for s in buf):
            quote = ch
            buf.append(ch)
            continue
        if ch in ("[", "{"):
            return (), f"nested collection is not allowed in aliases: {raw_value!r}"
        if ch == ",":
            raw_segments.append("".join(buf))
            buf = []
            continue
        buf.append(ch)

    if quote:
        return (), f"unclosed quote in aliases flow list: {raw_value!r}"
    if (last_segment := "".join(buf)).strip():
        raw_segments.append(last_segment)

    multi = len(raw_segments) > 1
    tokens: list[ParsedAliasToken] = []
    for seg in raw_segments:
        trimmed = seg.strip()
        if not trimmed:
            tokens.append(ParsedAliasToken(raw_text="", quoted=False, in_multi_item_flow=multi))
            continue
        if trimmed[0] in ("'", '"') and (len(trimmed) < 2 or trimmed[-1] != trimmed[0]):
            return (), f"mismatched quote in aliases item: {trimmed!r}"
        text, was_quoted = _parse_yaml_scalar_token(trimmed)
        tokens.append(ParsedAliasToken(raw_text=text, quoted=was_quoted, in_multi_item_flow=multi))
    return tuple(tokens), None


def parse_page_alias_record(rel_path: str, markdown: str) -> FormalPageAliasRecord:
    """Extract status, aliases, and ## Relations supersedes stems from a formal page."""
    lines = markdown.splitlines()
    if not lines or lines[0].strip() != "---":
        return FormalPageAliasRecord(path=rel_path, status="", aliases=())

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return FormalPageAliasRecord(path=rel_path, status="", aliases=())

    fm_lines = lines[1:end_idx]
    status = ""
    aliases: tuple[ParsedAliasToken, ...] = ()
    syntax_error: str | None = None

    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or line.startswith((" ", "\t")):
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        val = rest.strip()
        if key == "status":
            status, _ = _parse_yaml_scalar_token(val)
            i += 1
            continue
        if key == "aliases":
            if val:
                aliases, syntax_error = _parse_flow_list(val)
                i += 1
            else:
                block_items: list[ParsedAliasToken] = []
                i += 1
                while i < len(fm_lines):
                    bline = fm_lines[i]
                    bstripped = bline.strip()
                    if not bstripped or bstripped.startswith("#"):
                        i += 1
                        continue
                    if bline.startswith((" ", "\t")) and bstripped.startswith("-"):
                        item_str = bstripped[1:].strip()
                        if not item_str:
                            block_items.append(ParsedAliasToken(raw_text="", quoted=False))
                        else:
                            text, was_quoted = _parse_yaml_scalar_token(item_str)
                            block_items.append(ParsedAliasToken(raw_text=text, quoted=was_quoted))
                        i += 1
                    else:
                        break
                aliases = tuple(block_items)
            continue
        i += 1

    body = "\n".join(lines[end_idx + 1 :])
    supersedes = frozenset(extract_relations(body).get("supersedes", ()))
    return FormalPageAliasRecord(
        path=rel_path,
        status=status.strip(),
        aliases=aliases,
        supersedes=supersedes,
        syntax_error=syntax_error,
    )


def _is_split_fragment(cleaned: str, token: ParsedAliasToken) -> bool:
    exact_fold = unicodedata.normalize("NFKC", cleaned).casefold()
    return not token.quoted and token.in_multi_item_flow and (
        exact_fold in SPLIT_LEGAL_AND_CITATION_SUFFIXES or YEAR_FRAGMENT_RE.fullmatch(exact_fold) is not None
    )


def audit_formal_aliases(
    pages: Iterable[FormalPageAliasRecord],
    registered_tags: frozenset[str],
    *,
    raw_stems: Mapping[str, str] | None = None,
) -> AliasAuditReport:
    """Validate formal-page aliases against SCHEMA.md and health-check standards."""
    sorted_pages = sorted(pages, key=lambda p: p.path)
    relation_targets = WikilinkResolver(p.path for p in sorted_pages)
    superseded_paths = {
        p.path: {relation_targets.resolve(p.path, target) for target in p.supersedes}
        for p in sorted_pages if p.status != "closed"
    }
    formal_stems: dict[str, list[FormalPageAliasRecord]] = {}
    for p in sorted_pages:
        formal_stems.setdefault(Path(p.path).stem.casefold(), []).append(p)
    normalized_tags = {t.casefold() for t in registered_tags}
    findings: list[AliasFinding] = []
    total_aliases = 0

    claimed_active: dict[str, list[tuple[FormalPageAliasRecord, str]]] = {}
    claimed_closed: dict[str, list[tuple[FormalPageAliasRecord, str]]] = {}

    for page in sorted_pages:
        if page.syntax_error:
            findings.append(AliasFinding(
                severity="P1",
                code="alias_malformed_syntax",
                path=page.path,
                alias="<aliases>",
                detail=page.syntax_error,
            ))
            continue

        stem_fold = Path(page.path).stem.casefold()
        seen_in_page: set[str] = set()

        for token in page.aliases:
            total_aliases += 1
            raw = token.raw_text
            cleaned = raw.strip()

            if not cleaned or cleaned != raw:
                findings.append(AliasFinding(
                    severity="P1",
                    code="alias_empty_or_untrimmed",
                    path=page.path,
                    alias=repr(raw),
                    detail="aliases item must be non-empty without leading or trailing whitespace",
                ))
                continue

            # Check comma-split fragment BEFORE numeric/kebab checks so `[Smith, 2026]`
            # and `[Acme, Inc.]` surface the exact comma-split root cause.
            if _is_split_fragment(cleaned, token):
                findings.append(AliasFinding(
                    severity="P2",
                    code="alias_split_fragment",
                    path=page.path,
                    alias=cleaned,
                    detail=(
                        "isolated legal suffix or citation year suggests an unquoted comma "
                        "split in YAML flow list; rewrite pure-ASCII aliases in "
                        "lowercase-kebab-case (e.g. acme-inc) or quote mixed/CJK names"
                    ),
                ))
                continue

            if not token.quoted and (
                cleaned.casefold() in YAML_NON_STRING_LITERALS or NUMERIC_LITERAL_RE.match(cleaned)
            ):
                findings.append(AliasFinding(
                    severity="P1",
                    code="alias_non_string",
                    path=page.path,
                    alias=cleaned,
                    detail="unquoted YAML boolean/null/numeric scalar in aliases; quote string literals",
                ))
                continue

            norm_key = normalize_alias_key(cleaned)

            # Short-circuit 1: repeating own filename stem
            if norm_key == stem_fold:
                findings.append(AliasFinding(
                    severity="P1",
                    code="alias_repeats_self_stem",
                    path=page.path,
                    alias=cleaned,
                    detail="SCHEMA.md forbids repeating the page's own filename stem (slug) in aliases",
                ))
                continue

            # Short-circuit 2: shadowing a registered SCHEMA.md tag
            if norm_key in normalized_tags:
                findings.append(AliasFinding(
                    severity="P1",
                    code="alias_collides_with_tag",
                    path=page.path,
                    alias=cleaned,
                    detail="SCHEMA.md forbids using registered Tag Taxonomy entries as aliases",
                ))
                continue

            # Intra-page duplicate check
            if norm_key in seen_in_page:
                findings.append(AliasFinding(
                    severity="P2",
                    code="alias_duplicate_in_page",
                    path=page.path,
                    alias=cleaned,
                    detail="duplicate alias within the same page after normalization",
                ))
                continue
            seen_in_page.add(norm_key)

            # Pure-ASCII lowercase-kebab-case check
            if cleaned.isascii() and not ASCII_KEBAB_RE.match(cleaned):
                findings.append(AliasFinding(
                    severity="P1",
                    code="alias_ascii_not_kebab",
                    path=page.path,
                    alias=cleaned,
                    detail="SCHEMA.md requires lowercase-kebab-case for pure ASCII/English aliases",
                ))

            # Cross-page formal filename stem collision (exempting explicit supersedes redirect)
            for other in formal_stems.get(norm_key, ()):
                superseded_redirect = (
                    (
                        page.status != "closed"
                        and other.status == "closed"
                        and other.path in superseded_paths[page.path]
                    )
                    or (
                        page.status == "closed"
                        and other.status != "closed"
                        and page.path in superseded_paths[other.path]
                    )
                )
                if not superseded_redirect:
                    sev: Severity = (
                        "P1" if (page.status != "closed" and other.status != "closed") else "P2"
                    )
                    findings.append(AliasFinding(
                        severity=sev,
                        code="alias_collides_with_formal_stem",
                        path=page.path,
                        alias=cleaned,
                        detail=f"collides with filename stem of {other.path} (status={other.status})",
                    ))

            if raw_stems and norm_key in raw_stems:
                findings.append(AliasFinding(
                    severity="P2",
                    code="alias_collides_with_raw_stem",
                    path=page.path,
                    alias=cleaned,
                    detail=f"collides with raw source stem of {raw_stems[norm_key]}",
                ))

            bucket = claimed_closed if page.status == "closed" else claimed_active
            bucket.setdefault(norm_key, []).append((page, cleaned))

    # Cross-page shared aliases among active (non-closed) formal pages -> P1
    for norm_key, active_entries in sorted(claimed_active.items()):
        unique_active = {p.path: (p, alias_str) for p, alias_str in active_entries}
        if len(unique_active) > 1:
            paths_joined = ", ".join(sorted(unique_active))
            for p_path in sorted(unique_active):
                _, alias_str = unique_active[p_path]
                findings.append(AliasFinding(
                    severity="P1",
                    code="shared_alias_active",
                    path=p_path,
                    alias=alias_str,
                    detail=f"normalized alias '{norm_key}' claimed by multiple active pages: {paths_joined}",
                ))
        elif norm_key in claimed_closed:
            active_page, alias_str = next(iter(unique_active.values()))
            unlinked_closed = sorted(
                c_page.path
                for c_page, _ in claimed_closed[norm_key]
                if c_page.path not in superseded_paths[active_page.path]
            )
            if unlinked_closed:
                findings.append(AliasFinding(
                    severity="P2",
                    code="shared_alias_unlinked_closed",
                    path=active_page.path,
                    alias=alias_str,
                    detail=(
                        f"shares alias '{norm_key}' with closed page(s) {', '.join(unlinked_closed)} "
                        "without declaring `supersedes` in ## Relations"
                    ),
                ))

    # Cross-page shared aliases between two or more closed pages -> P2
    for norm_key, closed_entries in sorted(claimed_closed.items()):
        unique_closed = {p.path: alias_str for p, alias_str in closed_entries}
        if len(unique_closed) > 1:
            paths_joined = ", ".join(sorted(unique_closed))
            for p_path in sorted(unique_closed):
                findings.append(AliasFinding(
                    severity="P2",
                    code="shared_alias_closed",
                    path=p_path,
                    alias=unique_closed[p_path],
                    detail=f"normalized alias '{norm_key}' shared across multiple closed pages: {paths_joined}",
                ))

    findings.sort(key=lambda f: (0 if f.severity == "P1" else 1, f.path, f.code, f.alias))
    p1_count = sum(1 for f in findings if f.severity == "P1")
    p2_count = sum(1 for f in findings if f.severity == "P2")
    return AliasAuditReport(
        root="",
        scanned_pages=len(sorted_pages),
        total_aliases=total_aliases,
        p1_count=p1_count,
        p2_count=p2_count,
        findings=tuple(findings),
    )


def scan_vault_aliases(root: Path) -> AliasAuditReport:
    schema_path = root / "SCHEMA.md"
    if not schema_path.is_file():
        raise WikiAuditError(f"Missing SCHEMA.md at {schema_path}")
    registered_tags = frozenset(declared_tags(root))
    if not registered_tags:
        raise WikiAuditError(f"No registered tags under '## Tag Taxonomy' in {schema_path}")

    formal_records: list[FormalPageAliasRecord] = []
    raw_stems: dict[str, str] = {}
    for md_path in iter_markdown_files(root):
        rel = md_path.relative_to(root).as_posix()
        parts = Path(rel).parts
        if parts[0] == "raw" and md_path.stem.casefold() != "index":
            raw_stems[md_path.stem.casefold()] = rel
            continue
        if is_formal_page(root, md_path):
            text = md_path.read_text(encoding="utf-8")
            formal_records.append(parse_page_alias_record(rel, text))

    base = audit_formal_aliases(formal_records, registered_tags, raw_stems=raw_stems)
    return AliasAuditReport(
        root=str(root),
        scanned_pages=base.scanned_pages,
        total_aliases=base.total_aliases,
        p1_count=base.p1_count,
        p2_count=base.p2_count,
        findings=base.findings,
    )


def format_report(report: AliasAuditReport, fmt: Literal["text", "markdown", "json"]) -> str:
    if fmt == "json":
        payload = {
            "ok": report.ok,
            "root": report.root,
            "scanned_pages": report.scanned_pages,
            "total_aliases": report.total_aliases,
            "summary": {"P1": report.p1_count, "P2": report.p2_count},
            "findings": [asdict(f) for f in report.findings],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    if fmt == "markdown":
        status = "PASS" if report.ok else "FAIL"
        lines = [
            f"## Wiki Alias Audit ({status})",
            "",
            f"- Scanned formal pages: `{report.scanned_pages}` | Total aliases: `{report.total_aliases}` | P1: `{report.p1_count}` | P2: `{report.p2_count}`",
        ]
        if not report.findings:
            lines.append("- Findings: none")
            return "\n".join(lines)
        lines.extend(["", "| Severity | Code | Path | Alias | Detail |", "| --- | --- | --- | --- | --- |"])
        for f in report.findings:
            esc_alias = f.alias.replace("|", "\\|")
            esc_detail = f.detail.replace("|", "\\|")
            lines.append(f"| {f.severity} | `{f.code}` | `{f.path}` | `{esc_alias}` | {esc_detail} |")
        return "\n".join(lines)

    status = "PASS" if report.ok else "FAIL"
    lines = [
        f"wiki_alias_audit: {status} "
        f"(pages={report.scanned_pages}, aliases={report.total_aliases}, P1={report.p1_count}, P2={report.p2_count})"
    ]
    for f in report.findings:
        lines.append(f"[{f.severity}] {f.code} {f.path} ({f.alias}): {f.detail}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only formal-page aliases uniqueness & comma-split validator."
    )
    parser.add_argument("--root", help="Explicit Wiki repository root path.")
    parser.add_argument(
        "--format",
        choices=("text", "markdown", "json"),
        default="text",
        help="Output format (default: text).",
    )
    args = parser.parse_args(argv)

    try:
        root = resolve_wiki_root(args.root)
        report = scan_vault_aliases(root)
    except (WikiAuditError, OSError, UnicodeDecodeError) as exc:
        print(f"wiki_alias_audit error: {exc}", file=sys.stderr)
        return 2

    print(format_report(report, args.format))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
