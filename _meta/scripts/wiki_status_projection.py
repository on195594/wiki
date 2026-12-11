#!/usr/bin/env python3
"""Zero-build-coupling read-only status projection for the Markdown Wiki.

Implements the advisory projection specified in
concepts/hermes-wiki-lint-and-health-check-standards.md:
  1. Pure read-only function of working tree + explicitly injected UTC `as_of` date;
     writes zero tracked summary files to disk and always exits `0` on valid runs.
  2. Folds directed `conflicts_with` edges into deduplicated undirected pairs and
     highlights asymmetric one-sided declarations.
  3. Audits `status: closed` formal pages against inbound `supersedes` edges to
     distinguish superseded records from standalone historical archives.
  4. Scans both page-level `review_by` and local `> [!volatile]` deadlines (respecting
     SCHEMA.md UTC rule: due date itself remains valid; expiry starts the next day)
     and emits wide-window Review Cliff warnings with directory/tag cluster counts.
  5. Extracts prose-level NOT_RUN protocols, confirmed cross-source gaps, and
     basis/source discrepancies while stripping code blocks and normative definitions.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Iterable, Literal, Mapping, Sequence

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from wiki_alias_audit import WikiAuditError, iter_markdown_files, resolve_wiki_root
from wiki_catalog import extract_relations
from wiki_health_check import WikilinkResolver, is_formal_page, volatile_blocks

DeadlineState = Literal["expired", "approaching"]
ClosedLineageState = Literal["superseded", "historical_archive"]
GapKind = Literal[
    "protocol_not_run",
    "confirmed_cross_source_gap",
    "source_discrepancy",
    "paywall_or_scope_limit",
]

# Normative governance pages define the vocabulary (`NOT_RUN`, `跨源确认缺失`, etc.);
# only explicit `[缺口: ...]` / `[冲突: ...]` markers or real paywall notes count on them.
NORMATIVE_RULE_OWNERS: frozenset[str] = frozenset({
    "concepts/wiki-ingestion-workflow.md",
    "concepts/hermes-wiki-page-writing-standards.md",
    "concepts/hermes-wiki-lint-and-health-check-standards.md",
    "concepts/hermes-knowledge-freshness-and-claim-evidence.md",
    "concepts/hermes-retrieval-priority-and-answer-path.md",
    "concepts/hermes-knowledge-architecture.md",
    "concepts/hermes-knowledge-base-operating-flow.md",
    "operations/agent-shared-wiki-index.md",
})

ISO_DATE_RE: re.Pattern[str] = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAYWALL_RE = re.compile(r"(?:原文|原刊|全文)[^。\n]{0,20}付费墙限制")
SAMPLE_SCOPE_RE = re.compile(r"(?:样本范围|样本|样本覆盖)(?:仅|只)(?:覆盖|包含|限于|涵盖|来自)|样本范围[：:]\s*(?:仅|只)")

GAP_PATTERNS: tuple[tuple[GapKind, re.Pattern[str]], ...] = (
    ("protocol_not_run", re.compile(r"\bNOT_RUN\b")),
    (
        "confirmed_cross_source_gap",
        re.compile(r"\[缺口:\s*跨源确认缺失\]|原论文全文待补核|跨源确认缺失："),
    ),
    (
        "source_discrepancy",
        re.compile(
            r"\[冲突:\s*[^\]]+\]|口径待核实|文档/proto\s*差异|"
            r"文字说明与算例参数不一致|表述不同，不能混算"
        ),
    ),
    (
        "paywall_or_scope_limit",
        re.compile(f"{PAYWALL_RE.pattern}|{SAMPLE_SCOPE_RE.pattern}"),
    ),
)


@dataclass(frozen=True, slots=True)
class LocalVolatileBlock:
    block: int
    verified_at: str | None
    review_by: str | None
    source: str | None


@dataclass(frozen=True, slots=True)
class FormalPageSnapshot:
    path: str
    status: str
    volatility: str | None
    verified_at: str | None
    review_by: str | None
    tags: tuple[str, ...]
    relations: Mapping[str, tuple[str, ...]]
    volatile_blocks: tuple[LocalVolatileBlock, ...]
    raw_markdown: str
    source_policy: str | None = None


@dataclass(frozen=True, slots=True)
class ConflictPair:
    page_a: str
    page_b: str
    symmetric: bool
    declared_by: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ClosedPageLineage:
    path: str
    lineage: ClosedLineageState
    superseded_by: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DeadlineItem:
    scope: Literal["page", "local_block"]
    path: str
    block: int | None
    volatility: str | None
    verified_at: str | None
    review_by: str
    days_left: int
    state: DeadlineState
    source: str | None


@dataclass(frozen=True, slots=True)
class ReviewCliffWarning:
    review_by: str
    days_left: int
    page_count: int
    top_directories: tuple[tuple[str, int], ...]
    top_tags: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class ProseGapItem:
    kind: GapKind
    path: str
    line: int
    excerpt: str


@dataclass(frozen=True, slots=True)
class StatusProjectionReport:
    as_of: str
    urgent_horizon_days: int
    cliff_horizon_days: int
    cliff_threshold: int
    total_formal_pages: int
    active_conflicts: tuple[ConflictPair, ...]
    closed_pages: tuple[ClosedPageLineage, ...]
    deadlines: tuple[DeadlineItem, ...]
    review_cliffs: tuple[ReviewCliffWarning, ...]
    prose_gaps: tuple[ProseGapItem, ...]


def _unquote(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1].strip()
    return val


def _parse_iso_date(raw: str | None, *, context: str) -> date | None:
    if not raw:
        return None
    if not ISO_DATE_RE.match(raw):
        raise WikiAuditError(f"Malformed YYYY-MM-DD date {raw!r} in {context}")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise WikiAuditError(f"Invalid calendar date {raw!r} in {context}") from exc


def strip_code_preserving_lines(markdown: str) -> list[str]:
    """Blank out fenced and 4-space indented code blocks while keeping 1-based line indices."""
    lines = markdown.splitlines()
    result: list[str] = []
    fence_marker: str = ""
    in_frontmatter = bool(lines and lines[0].strip() == "---")

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx == 0 and in_frontmatter:
            result.append("")
            continue
        if in_frontmatter:
            result.append("")
            if stripped == "---":
                in_frontmatter = False
            continue

        if fence_marker:
            if stripped.startswith(fence_marker):
                fence_marker = ""
            result.append("")
            continue

        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence_marker = stripped[:3]
            result.append("")
            continue

        # 4-space indented code example outside list items / blockquotes
        if line.startswith("    ") and not line.lstrip().startswith(("-", "*", ">", "1.")):
            result.append("")
            continue

        # Drop inline code spans only to skip lines that are nothing but a code span;
        # matching still runs on the original line so backticked `NOT_RUN` badges count.
        cleaned_inline = re.sub(r"`[^`\n]*`", "", line)
        result.append(cleaned_inline)

    return result


def parse_formal_snapshot(rel_path: str, markdown: str) -> FormalPageSnapshot:
    lines = markdown.splitlines()
    fm_end = 0
    status = ""
    source_policy: str | None = None
    volatility: str | None = None
    verified_at: str | None = None
    review_by: str | None = None
    tags: list[str] = []

    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                fm_end = idx
                break
        i = 1
        while i < fm_end:
            line = lines[i]
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or line.startswith((" ", "\t")) or ":" not in line:
                i += 1
                continue
            key, rest = line.split(":", 1)
            key = key.strip()
            val = rest.strip()
            if key == "status":
                status = _unquote(val)
            elif key == "source_policy":
                source_policy = _unquote(val) or None
            elif key == "volatility":
                volatility = _unquote(val) or None
            elif key == "verified_at":
                verified_at = _unquote(val) or None
            elif key == "review_by":
                review_by = _unquote(val) or None
            elif key == "tags":
                if val.startswith("[") and val.endswith("]"):
                    tags = [_unquote(t) for t in val[1:-1].split(",") if _unquote(t)]
                elif not val:
                    i += 1
                    while i < fm_end and lines[i].startswith((" ", "\t")) and lines[i].strip().startswith("-"):
                        t_item = _unquote(lines[i].strip()[1:])
                        if t_item:
                            tags.append(t_item)
                        i += 1
                    continue
            i += 1

    local_blocks = tuple(
        LocalVolatileBlock(block["block"], **block["fields"])
        for block in volatile_blocks(markdown)
        if not block["error"]
    )

    return FormalPageSnapshot(
        path=rel_path,
        status=status,
        volatility=volatility,
        verified_at=verified_at,
        review_by=review_by,
        tags=tuple(tags),
        relations={k: tuple(v) for k, v in extract_relations(markdown).items()},
        volatile_blocks=local_blocks,
        raw_markdown=markdown,
        source_policy=source_policy,
    )


def build_status_projection(
    snapshots: Iterable[FormalPageSnapshot],
    *,
    as_of: date,
    urgent_horizon_days: int = 30,
    cliff_horizon_days: int = 120,
    cliff_threshold: int = 10,
) -> StatusProjectionReport:
    if urgent_horizon_days < 0 or cliff_horizon_days < 0 or cliff_threshold < 2:
        raise WikiAuditError("Horizons must be >= 0 and cliff_threshold must be >= 2.")

    pages = sorted(snapshots, key=lambda p: p.path)
    relation_targets = WikilinkResolver(p.path for p in pages)

    # 1. Undirected conflicts_with folding & symmetry audit + inbound supersedes index
    directed_conflicts: set[tuple[str, str]] = set()
    inbound_supersedes: dict[str, list[str]] = {}
    for p in pages:
        for target in p.relations.get("conflicts_with", ()):
            if (path := relation_targets.resolve(p.path, target)) and path != p.path:
                directed_conflicts.add((p.path, path))
        if p.status != "closed":
            for target in p.relations.get("supersedes", ()):
                if path := relation_targets.resolve(p.path, target):
                    inbound_supersedes.setdefault(path, []).append(p.path)

    seen_pairs: set[tuple[str, str]] = set()
    conflict_pairs: list[ConflictPair] = []
    for src, tgt in sorted(directed_conflicts):
        a, b = (src, tgt) if src <= tgt else (tgt, src)
        if (a, b) in seen_pairs:
            continue
        seen_pairs.add((a, b))
        decl: list[str] = []
        if (a, b) in directed_conflicts:
            decl.append(a)
        if (b, a) in directed_conflicts:
            decl.append(b)
        conflict_pairs.append(ConflictPair(
            page_a=a,
            page_b=b,
            symmetric=(len(decl) == 2 and a != b),
            declared_by=tuple(decl),
        ))

    # 2. Closed pages supersession lineage audit
    closed_lineage: list[ClosedPageLineage] = []
    for p in pages:
        if p.status == "closed":
            owners = tuple(sorted(set(inbound_supersedes.get(p.path, ()))))
            state: ClosedLineageState = "superseded" if owners else "historical_archive"
            closed_lineage.append(ClosedPageLineage(
                path=p.path,
                lineage=state,
                superseded_by=owners,
            ))

    # 3. Dual-granularity deadlines (UTC rule: due date valid through that day; < 0 expired)
    deadlines: list[DeadlineItem] = []
    due_buckets: dict[str, list[FormalPageSnapshot]] = {}

    for p in pages:
        if p.review_by:
            due_dt = _parse_iso_date(p.review_by, context=f"{p.path} frontmatter review_by")
            assert due_dt is not None
            d_left = (due_dt - as_of).days
            if 0 <= d_left <= cliff_horizon_days:
                due_buckets.setdefault(p.review_by, []).append(p)
            if d_left <= urgent_horizon_days:
                d_state: DeadlineState = "expired" if d_left < 0 else "approaching"
                deadlines.append(DeadlineItem(
                    scope="page",
                    path=p.path,
                    block=None,
                    volatility=p.volatility,
                    verified_at=p.verified_at,
                    review_by=p.review_by,
                    days_left=d_left,
                    state=d_state,
                    source=None,
                ))

        for vb in p.volatile_blocks:
            if vb.review_by:
                vdue = _parse_iso_date(
                    vb.review_by, context=f"{p.path} [!volatile] block #{vb.block}"
                )
                assert vdue is not None
                v_left = (vdue - as_of).days
                if v_left <= urgent_horizon_days:
                    v_state: DeadlineState = "expired" if v_left < 0 else "approaching"
                    deadlines.append(DeadlineItem(
                        scope="local_block",
                        path=p.path,
                        block=vb.block,
                        volatility=p.volatility,
                        verified_at=vb.verified_at,
                        review_by=vb.review_by,
                        days_left=v_left,
                        state=v_state,
                        source=vb.source,
                    ))

    deadlines.sort(key=lambda d: (d.days_left, d.path, d.block or 0))

    # 4. Review Cliff warnings inside wide horizon
    cliffs: list[ReviewCliffWarning] = []
    for due_str, bucket_pages in sorted(due_buckets.items()):
        if len(bucket_pages) >= cliff_threshold:
            due_dt = date.fromisoformat(due_str)
            dir_counts = Counter(Path(bp.path).parts[0] for bp in bucket_pages)
            tag_counts = Counter(tag for bp in bucket_pages for tag in bp.tags)
            cliffs.append(ReviewCliffWarning(
                review_by=due_str,
                days_left=(due_dt - as_of).days,
                page_count=len(bucket_pages),
                top_directories=tuple(
                    sorted(dir_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
                ),
                top_tags=tuple(
                    sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
                ),
            ))

    # 5. Prose gap & basis-discrepancy extraction: the mask skips fenced/indented code and
    # code-span-only lines; patterns match the original line.
    prose_gaps: list[ProseGapItem] = []
    for p in pages:
        raw_lines = p.raw_markdown.splitlines()
        code_mask = strip_code_preserving_lines(p.raw_markdown)
        for lineno, (orig_line, masked_line) in enumerate(zip(raw_lines, code_mask), 1):
            if not masked_line.strip():
                continue
            stripped = orig_line.strip()
            if stripped.startswith("章节路由："):
                continue
            explicit_prefix = stripped.lstrip("-*0123456789. ").startswith(("[缺口:", "[冲突:"))
            for kind, pattern in GAP_PATTERNS:
                if (
                    (p.source_policy == "normative" or p.path in NORMATIVE_RULE_OWNERS)
                    and not explicit_prefix
                    and not (kind == "paywall_or_scope_limit" and PAYWALL_RE.search(orig_line))
                ):
                    continue
                if pattern.search(orig_line):
                    prose_gaps.append(ProseGapItem(
                        kind=kind,
                        path=p.path,
                        line=lineno,
                        excerpt=stripped[:140],
                    ))
                    break

    return StatusProjectionReport(
        as_of=as_of.isoformat(),
        urgent_horizon_days=urgent_horizon_days,
        cliff_horizon_days=cliff_horizon_days,
        cliff_threshold=cliff_threshold,
        total_formal_pages=len(pages),
        active_conflicts=tuple(conflict_pairs),
        closed_pages=tuple(closed_lineage),
        deadlines=tuple(deadlines),
        review_cliffs=tuple(cliffs),
        prose_gaps=tuple(prose_gaps),
    )


def project_vault_status(
    root: Path,
    *,
    as_of: date,
    urgent_horizon_days: int = 30,
    cliff_horizon_days: int = 120,
    cliff_threshold: int = 10,
) -> StatusProjectionReport:
    snapshots: list[FormalPageSnapshot] = []
    for md_path in iter_markdown_files(root):
        rel = md_path.relative_to(root).as_posix()
        if is_formal_page(root, md_path):
            snapshots.append(parse_formal_snapshot(rel, md_path.read_text(encoding="utf-8")))
    return build_status_projection(
        snapshots,
        as_of=as_of,
        urgent_horizon_days=urgent_horizon_days,
        cliff_horizon_days=cliff_horizon_days,
        cliff_threshold=cliff_threshold,
    )


def format_projection(
    report: StatusProjectionReport, fmt: Literal["text", "markdown", "json"]
) -> str:
    expired_count = sum(1 for d in report.deadlines if d.state == "expired")
    approaching_count = sum(1 for d in report.deadlines if d.state == "approaching")
    asymmetric_count = sum(1 for c in report.active_conflicts if not c.symmetric)

    if fmt == "json":
        payload = {
            "as_of": report.as_of,
            "urgent_horizon_days": report.urgent_horizon_days,
            "cliff_horizon_days": report.cliff_horizon_days,
            "cliff_threshold": report.cliff_threshold,
            "total_formal_pages": report.total_formal_pages,
            "summary": {
                "active_conflict_pairs": len(report.active_conflicts),
                "asymmetric_conflict_pairs": asymmetric_count,
                "closed_pages": len(report.closed_pages),
                "expired_scopes": expired_count,
                "approaching_scopes": approaching_count,
                "review_cliffs": len(report.review_cliffs),
                "prose_gaps": len(report.prose_gaps),
            },
            "active_conflicts": [asdict(c) for c in report.active_conflicts],
            "closed_pages": [asdict(cp) for cp in report.closed_pages],
            "deadlines": [asdict(d) for d in report.deadlines],
            "review_cliffs": [asdict(rc) for rc in report.review_cliffs],
            "prose_gaps": [asdict(g) for g in report.prose_gaps],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    if fmt == "markdown":
        lines = [
            f"## Wiki Read-Only Status Projection (`as_of: {report.as_of}`)",
            "",
            f"- Formal pages: `{report.total_formal_pages}` | Conflicts: `{len(report.active_conflicts)}` (asymmetric: `{asymmetric_count}`) | Expired: `{expired_count}` | Approaching (<= `{report.urgent_horizon_days}`d): `{approaching_count}` | Review cliffs (<= `{report.cliff_horizon_days}`d, >= `{report.cliff_threshold}` pages): `{len(report.review_cliffs)}` | Prose gaps: `{len(report.prose_gaps)}`",
        ]
        if report.review_cliffs:
            lines.extend(["", "### Review Cliff Warnings", "| Due Date | Days Left | Pages | Top Directories | Top Tags |", "| --- | ---: | ---: | --- | --- |"])
            for rc in report.review_cliffs:
                dirs_s = ", ".join(f"`{k}` ({v})" for k, v in rc.top_directories)
                tags_s = ", ".join(f"`{k}` ({v})" for k, v in rc.top_tags)
                lines.append(f"| `{rc.review_by}` | {rc.days_left} | {rc.page_count} | {dirs_s} | {tags_s} |")
        if report.active_conflicts:
            lines.extend(["", "### Active `conflicts_with` Pairs", "| Page A | Page B | Symmetric | Declared By |", "| --- | --- | --- | --- |"])
            for c in report.active_conflicts:
                lines.append(f"| `{c.page_a}` | `{c.page_b}` | `{'yes' if c.symmetric else 'NO'}` | {', '.join(f'`{x}`' for x in c.declared_by)} |")
        if report.deadlines:
            lines.extend(["", "### Expired & Approaching Scopes", "| State | Days Left | Scope | Path | Due Date | Volatility |", "| --- | ---: | --- | --- | --- | --- |"])
            for d in report.deadlines:
                scope_lbl = f"block #{d.block}" if d.scope == "local_block" else "page"
                lines.append(f"| `{d.state}` | {d.days_left} | {scope_lbl} | `{d.path}` | `{d.review_by}` | `{d.volatility or 'unset'}` |")
        if report.closed_pages:
            lines.extend(["", "### Closed Formal Pages Lineage", "| Path | Lineage | Superseded By |", "| --- | --- | --- |"])
            for cp in report.closed_pages:
                sup_s = ", ".join(f"`{x}`" for x in cp.superseded_by) or "none (historical archive)"
                lines.append(f"| `{cp.path}` | `{cp.lineage}` | {sup_s} |")
        if report.prose_gaps:
            lines.extend(["", "### Prose Gaps & Basis Discrepancies", "| Kind | Location | Excerpt |", "| --- | --- | --- |"])
            for g in report.prose_gaps:
                esc = g.excerpt.replace("|", "\\|")
                lines.append(f"| `{g.kind}` | `{g.path}:L{g.line}` | {esc} |")
        return "\n".join(lines)

    lines = [
        f"wiki_status_projection (as_of={report.as_of}, pages={report.total_formal_pages}): "
        f"conflicts={len(report.active_conflicts)} (asymmetric={asymmetric_count}), "
        f"expired={expired_count}, approaching_{report.urgent_horizon_days}d={approaching_count}, "
        f"cliffs_{report.cliff_horizon_days}d={len(report.review_cliffs)}, prose_gaps={len(report.prose_gaps)}"
    ]
    for rc in report.review_cliffs:
        dirs_s = ", ".join(f"{k}:{v}" for k, v in rc.top_directories)
        lines.append(f"[CLIFF] {rc.review_by} ({rc.days_left}d left): {rc.page_count} pages ({dirs_s})")
    for c in report.active_conflicts:
        sym = "symmetric" if c.symmetric else f"ASYMMETRIC (only {', '.join(c.declared_by)})"
        lines.append(f"[CONFLICT] {c.page_a} <-> {c.page_b}: {sym}")
    for d in report.deadlines:
        loc = f"{d.path}#block{d.block}" if d.scope == "local_block" else d.path
        lines.append(f"[{d.state.upper()}] {loc} due={d.review_by} ({d.days_left}d) vol={d.volatility or 'unset'}")
    for cp in report.closed_pages:
        sup = ", ".join(cp.superseded_by) or "none"
        lines.append(f"[CLOSED] {cp.path}: {cp.lineage} (superseded_by={sup})")
    for g in report.prose_gaps:
        lines.append(f"[GAP:{g.kind}] {g.path}:L{g.line} {g.excerpt}")
    return "\n".join(lines)


def add_horizon_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--as-of",
        help="Required UTC reference date in YYYY-MM-DD for the status projection.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Urgent approaching-deadline horizon in days (default: 30).",
    )
    parser.add_argument(
        "--cliff-days",
        type=int,
        default=120,
        help="Wide horizon in days for concentrated Review Cliff warnings (default: 120).",
    )
    parser.add_argument(
        "--cliff-threshold",
        type=int,
        default=10,
        help="Minimum formal pages sharing one review_by date to trigger a cliff warning (default: 10).",
    )
    parser.add_argument(
        "--format",
        choices=("text", "markdown", "json"),
        default="text",
        help="Output format (default: text).",
    )


def run_status_projection(args: argparse.Namespace) -> int:
    try:
        as_of_date = _parse_iso_date(args.as_of, context="--as-of")
        if as_of_date is None:
            raise WikiAuditError("--as-of YYYY-MM-DD is required for the status projection.")
        root = resolve_wiki_root(args.root)
        report = project_vault_status(
            root,
            as_of=as_of_date,
            urgent_horizon_days=args.days,
            cliff_horizon_days=args.cliff_days,
            cliff_threshold=args.cliff_threshold,
        )
    except (WikiAuditError, OSError, UnicodeDecodeError) as exc:
        print(f"wiki_status_projection error: {exc}", file=sys.stderr)
        return 2

    print(format_projection(report, args.format))
    # Advisory projection contract: always exit 0 on valid execution.
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Zero-build-coupling read-only Wiki status & review-cliff projection."
    )
    parser.add_argument("--root", help="Explicit Wiki repository root path.")
    add_horizon_arguments(parser)
    return run_status_projection(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
