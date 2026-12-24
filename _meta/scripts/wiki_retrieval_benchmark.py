#!/usr/bin/env python3
"""Prepare bounded evidence packets; never call a model or grade semantic truth."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

from wiki_catalog import build_catalog
from wiki_health_check import WikilinkResolver
from wiki_markdown import extract_frontmatter, parse_sources, strip_code
from wiki_root import resolve_root

BENCHMARK_PAGE = "queries/wiki-cross-source-evidence-navigation-benchmark.md"
STRATEGIES = ("keyword", "catalog", "relations")
PACKING = ("windows", "paragraphs", "diverse")


def terms(text: str) -> set[str]:
    # Character bigrams let Chinese queries work without a tokenizer dependency.
    result = set(re.findall(r"[a-z0-9_]{2,}", text.lower()))
    for part in re.findall(r"[\u4e00-\u9fff]+", text):
        result.update(part[i:i + 2] for i in range(len(part) - 1))
    return result


def score(query: set[str], text: str, weights: dict[str, float]) -> float:
    return sum(weights.get(t, 1.0) for t in query & terms(text))


def paragraph_spans(lines: list[str], start: int):
    """Keep a heading with its first paragraph and preserve complete fenced blocks."""
    fence = ""
    has_body = False
    for i in range(start, len(lines)):
        line = lines[i]
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", line):
                fence = ""
            continue
        heading = re.match(r"^ {0,3}#{1,6}\s", line)
        if has_body and (not line.strip() or heading):
            yield start, i
            start, has_body = i, False
        if not line.strip():
            if start == i:
                start += 1
        elif not heading:
            has_body = True
            if opening := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
                fence = opening[1]
    if has_body:
        yield start, len(lines)


def passages(path: str, text: str, *, paragraphs: bool = False) -> list[dict]:
    """Stable line spans within an input hash, with enough local context to cite."""
    lines = text.splitlines()
    start = 0
    if lines and lines[0] == "---":
        start = next((i + 1 for i in range(1, len(lines)) if lines[i] == "---"), 0)
    result = []
    spans = paragraph_spans(lines, start) if paragraphs else (
        (i, min(i + 12, len(lines))) for i in range(start, len(lines), 12)
    )
    for i, end in spans:
        content = "\n".join(lines[i:end])
        if content.strip():
            result.append({"id": f"{path}:L{i + 1}-L{end}", "path": path, "text": content})
    return result


def ratio(found: set[str], gold: set[str]) -> dict:
    return {"precision": len(found & gold) / len(found) if found else None,
            "recall": len(found & gold) / len(gold) if gold else None}


def pack_evidence(ranked: list[dict], budget: int, *, diverse: bool) -> tuple[list[dict], int]:
    """In diverse mode give each distinct path its first fitting span before repeats."""
    selected, deferred, seen = [], [], set()
    used = 0
    for group in (ranked, deferred):
        for item in group:
            if diverse and group is ranked and item["path"] in seen:
                deferred.append(item)
                continue
            size = len(json.dumps(item, ensure_ascii=False).encode())
            if used + size <= budget:
                selected.append(item)
                seen.add(item["path"])
                used += size
    return selected, used


def prepare(root: Path, cases: list[dict], strategy: str, limit: int = 4, budget: int = 9000,
            *, packing: str = "windows") -> dict:
    if packing not in PACKING:
        raise ValueError(f"unknown packing mode: {packing}")
    pages = {p["path"]: p for p in build_catalog(root)["pages"] if p["path"] != BENCHMARK_PAGE}
    texts = {p: (root / p).read_text(encoding="utf-8") for p in pages}
    metadata = {p: " ".join([v["title"], v["description"], *v["aliases"], *v["tags"]]) for p, v in pages.items()}
    tokens = {p: terms(strip_code(t)) for p, t in texts.items()}
    weights = {t: math.log(1 + len(pages) / (1 + sum(t in ts for ts in tokens.values())))
               for t in set().union(*(terms(c["question"]) for c in cases))}
    resolver = WikilinkResolver(pages)
    incoming_safety = {
        other: {
            resolved
            for k in ("supersedes", "conflicts_with")
            for target in entry["relations"].get(k, [])
            if (resolved := resolver.resolve(other, target)) in pages
        }
        for other, entry in pages.items()
    }
    inputs = dict(texts)
    results = []
    for case in cases:
        q = terms(case["question"])
        base = texts if strategy == "keyword" else metadata
        ranked = sorted(pages, key=lambda p: (-score(q, base[p], weights), p))
        candidates = ranked[:limit]
        if strategy == "relations":
            # This is a hybrid: metadata seeds, typed expansion, then full-text
            # reranking. Against catalog alone it cannot isolate graph benefit.
            pool = set(ranked[:2])
            for p in ranked[:2]:
                rels = pages[p]["relations"]
                for kind in ("depends_on", "refines", "conflicts_with"):
                    pool.update(
                        resolved
                        for s in rels.get(kind, [])
                        if (resolved := resolver.resolve(p, s)) in pages
                    )
                # Incoming replacement and conflict edges are safety candidates.
                for other, targets in incoming_safety.items():
                    if p in targets:
                        pool.add(other)
            candidates = sorted(pool, key=lambda p: (-score(q, texts[p], weights), p))[:limit]
        evidence = []
        source_paths = set()
        for p in candidates:
            chunks = passages(p, texts[p], paragraphs=packing != "windows")
            evidence.extend(sorted(chunks, key=lambda x: (-score(q, x["text"], weights), x["id"]))[:2])
            source_paths.update(s for s in parse_sources(extract_frontmatter(texts[p]) or "") if s.startswith("raw/") and (root / s).is_file())
        raw_chunks = []
        for p in sorted(source_paths):
            inputs[p] = (root / p).read_text(encoding="utf-8")
            raw_chunks.extend(passages(p, inputs[p], paragraphs=packing != "windows"))
        evidence.extend(sorted(raw_chunks, key=lambda x: (-score(q, x["text"], weights), x["id"]))[:3])
        # Same selection and byte budget for all three strategies. No mid-span truncation.
        evidence.sort(key=lambda x: (-score(q, x["text"], weights), x["id"]))
        selected, used = pack_evidence(evidence, budget, diverse=packing == "diverse")
        packed = {e["path"] for e in selected}
        results.append({"id": case["id"], "question": case["question"], "candidates": candidates,
                        "evidence": selected, "evidence_bytes": used,
                        "formal_retrieval": ratio(set(candidates), set(case["gold_pages"])),
                        "formal_evidence_retrieval": ratio(packed.intersection(candidates), set(case["gold_pages"])),
                        "raw_retrieval": ratio({p for p in packed if p.startswith("raw/")}, set(case["gold_raw"]))})
    # Run-level source union, not a per-case/prompt/protocol fingerprint.
    # Only each case's source_paths feeds its raw_chunks; inputs is bookkeeping.
    hashes = {p: hashlib.sha256(t.encode()).hexdigest() for p, t in sorted(inputs.items())}
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    return {"strategy": strategy, "packing": packing, "input_sha256": fingerprint, "input_hashes": hashes,
            "page_limit": limit, "evidence_byte_budget": budget, "cases": results}


def validate_answers(packet: dict, answers: list[dict]) -> dict:
    expected = {c["id"]: c for c in packet["cases"]}
    if len(answers) != len(expected) or {a["id"] for a in answers} != set(expected):
        raise ValueError("answers must cover every case exactly once")
    for answer in answers:
        allowed = {e["id"] for e in expected[answer["id"]]["evidence"]}
        if not isinstance(answer.get("answer"), str) or not answer["answer"].strip():
            raise ValueError("each answer needs nonempty answer text")
        citations = answer.get("citations")
        if not isinstance(citations, list) or any(not isinstance(c, str) or c not in allowed for c in citations):
            raise ValueError("citations must refer to evidence in this packet")
    return {"cases": len(answers), "citation_ids_valid": True, "semantic_correctness": "NOT_GRADED"}


def citation_consistency(packet: dict, first: list[dict], second: list[dict]) -> dict:
    validate_answers(packet, first)
    validate_answers(packet, second)
    other = {a["id"]: set(a["citations"]) for a in second}
    values = {}
    for a in first:
        left, right = set(a["citations"]), other[a["id"]]
        values[a["id"]] = len(left & right) / len(left | right) if left | right else None
    valid = [v for v in values.values() if v is not None]
    return {"per_case_jaccard": values, "mean_jaccard": sum(valid) / len(valid) if valid else None,
            "empty_pairs": len(values) - len(valid), "scope": "two answers to the same fixed evidence packet; not retrieval stability or correctness"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    parser.add_argument("--cases", type=Path, help="Benchmark cases JSON path (defaults to _meta/retrieval-benchmark.json)")
    parser.add_argument("--strategy", choices=STRATEGIES, default="keyword")
    parser.add_argument("--packing", choices=PACKING, default="windows",
                        help="12-line baseline, natural paragraphs, or paragraphs with distinct paths first")
    parser.add_argument("--answers", type=Path, help="Validate saved answers against a packet")
    parser.add_argument("--packet", type=Path)
    parser.add_argument("--repeat-answers", type=Path, help="Compare a second isolated answer run")
    args = parser.parse_args(argv)
    try:
        if args.answers or args.packet or args.repeat_answers:
            if not (args.answers and args.packet):
                raise ValueError("--answers and --packet must be supplied together")
            result = validate_answers(json.loads(args.packet.read_text(encoding="utf-8")), json.loads(args.answers.read_text(encoding="utf-8")))
            if args.repeat_answers:
                result["citation_consistency"] = citation_consistency(
                    json.loads(args.packet.read_text(encoding="utf-8")),
                    json.loads(args.answers.read_text(encoding="utf-8")),
                    json.loads(args.repeat_answers.read_text(encoding="utf-8")),
                )
        else:
            root = resolve_root(args.root)
            cases_path = args.cases if args.cases is not None else (root / "_meta/retrieval-benchmark.json")
            cases = json.loads(cases_path.read_text(encoding="utf-8"))["cases"]
            result = prepare(root, cases, args.strategy, packing=args.packing)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
