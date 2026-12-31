"""Recompute the offline development-set tables in the cross-source navigation benchmark."""

import argparse
import hashlib
import json
import math
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from wiki_health_check import WikilinkResolver
from wiki_root import resolve_root

BENCHMARK_PAGE = "queries/wiki-cross-source-evidence-navigation-benchmark.md"
RETRIEVAL_BENCHMARK_JSON = "_meta/retrieval-benchmark.json"
ABLATION_CASES_JSON = "_meta/navigation-ablation-cases.json"
EXPECTED_QIDS = [*(f"Q{i}" for i in range(1, 9)), *(f"H{i}" for i in range(1, 5))]
RELATION_WEIGHTS = {
    "supersedes": 1.5,
    "conflicts_with": 1.5,
    "depends_on": 1.0,
    "refines": 1.0,
    "in_r": 0.8,
    "in_c": 0.8,
}


def tok(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9_]+", text.lower())
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        tokens.extend(
            [run] if len(run) == 1 else [run[i : i + 2] for i in range(len(run) - 1)]
        )
    return tokens


def progressive_costs(lines, size, score_heading, jump):
    if size <= 15360:
        return [size]
    costs = [len("".join(lines[:60]).encode())]
    if len(lines) <= 60 or not jump:
        return costs

    # Model a locator tool that returns line numbers and matching lines, not whole sections.
    hits = [
        (i, line)
        for i, line in enumerate(lines)
        if line.startswith("## ") or "[!volatile]" in line
    ]
    costs.append(len("".join(f"L{i + 1}: {line}" for i, line in hits).encode()))
    headings = [(i, line) for i, line in hits if line.startswith("## ")]
    starts = set()
    candidates = []
    for j, (i, heading) in enumerate(headings):
        end = headings[j + 1][0] if j + 1 < len(headings) else len(lines)
        if end > 60 and heading.strip() not in ("## Summary", "## Relations"):
            score = score_heading(heading)
            if score > 0:
                candidates.append((-score, max(i, 60)))
    if candidates:
        starts.add(min(candidates)[1])
    starts.update(
        max(60, i - 2) for i, line in hits if i >= 60 and "[!volatile]" in line
    )
    # Read the union of the requested 40-line windows without billing overlapping lines twice.
    last = 60
    for start in sorted(starts):
        end = min(start + 40, len(lines))
        if end > last:
            costs.append(len("".join(lines[max(start, last) : end]).encode()))
            last = end
    return costs


def p95(values: list[int]) -> float:
    return statistics.quantiles(values, n=100, method="inclusive")[94]


def _canonical_json_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def load_corpus(
    root: Path,
) -> tuple[
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, str],
    dict[str, str],
    dict[str, list[str]],
    dict[str, int],
]:
    catalog = json.loads((root / "_meta/catalog.json").read_text())
    pages_by_path = {
        entry["path"]: entry
        for entry in catalog["pages"]
        if entry["path"] != BENCHMARK_PAGE
    }
    stem_counts = Counter(Path(path).stem for path in pages_by_path)
    # Preserve stem keys when unique (matching historical hashes) and fall back to path on collision.
    page_key_by_path = {
        path: Path(path).stem if stem_counts[Path(path).stem] == 1 else path
        for path in pages_by_path
    }
    pages = {page_key_by_path[path]: entry for path, entry in pages_by_path.items()}

    texts: dict[str, str] = {}
    lines_by_key: dict[str, list[str]] = {}
    sizes: dict[str, int] = {}
    for path, entry in pages_by_path.items():
        key = page_key_by_path[path]
        raw = (root / entry["path"]).read_bytes()
        sizes[key] = len(raw)
        texts[key] = raw.decode()
        lines_by_key[key] = texts[key].splitlines(keepends=True)

    return pages_by_path, pages, page_key_by_path, texts, lines_by_key, sizes


def build_graph(
    pages_by_path: dict[str, dict[str, Any]],
    page_key_by_path: dict[str, str],
) -> tuple[
    dict[str, dict[str, list[str]]],
    dict[str, dict[str, list[str]]],
    Counter[str],
]:
    resolver = WikilinkResolver(pages_by_path.keys())
    keys = page_key_by_path.values()
    outbound: dict[str, dict[str, list[str]]] = {key: defaultdict(list) for key in keys}
    inbound: dict[str, dict[str, list[str]]] = {key: defaultdict(list) for key in keys}
    degrees: Counter[str] = Counter()

    for path, entry in pages_by_path.items():
        src_key = page_key_by_path[path]
        for rel_type, targets in entry.get("relations", {}).items():
            for target in targets:
                resolved = resolver.resolve(path, target)
                if resolved is None or resolved not in page_key_by_path:
                    continue
                dst_key = page_key_by_path[resolved]
                outbound[src_key][rel_type].append(dst_key)
                inbound[dst_key][rel_type].append(src_key)
                degrees[src_key] += 1
                degrees[dst_key] += 1

    return outbound, inbound, degrees


def build_index(
    pages: dict[str, dict[str, Any]],
    texts: dict[str, str],
) -> tuple[Any, Any, Any]:
    page_count = len(pages)
    catalog_tf: dict[str, Counter[str]] = {}
    catalog_df: Counter[str] = Counter()
    body_tf: dict[str, Counter[str]] = {}
    body_df: Counter[str] = Counter()
    raw_df: Counter[str] = Counter()

    for key, page in pages.items():
        catalog_text = " ".join(
            [
                page.get("title", ""),
                page.get("description", ""),
                *page.get("aliases", []),
                *page.get("tags", []),
            ]
        )
        catalog_tf[key] = Counter(tok(catalog_text))

        text = texts[key]
        body = (
            text[text.find("\n---\n", 4) + 5 :]
            if text.startswith("---\n") and "\n---\n" in text[4:]
            else text
        )
        body_tf[key] = Counter(tok(page.get("title", "") + "\n" + body))

        for word in catalog_tf[key]:
            catalog_df[word] += 1
        for word in body_tf[key]:
            body_df[word] += 1
        for word in set(tok(text)):
            raw_df[word] += 1

    catalog_idf = {
        word: math.log((page_count + 1) / (df + 1)) + 1.0
        for word, df in catalog_df.items()
    }
    body_idf = {
        word: math.log((page_count + 1) / (df + 1)) + 1.0
        for word, df in body_df.items()
    }
    snippet_idf = {
        word: math.log((page_count - df + 0.5) / (df + 0.5) + 1.0)
        for word, df in raw_df.items()
    }
    default_idf = math.log(page_count + 1) + 1.0
    avg_body_len = sum(sum(counter.values()) for counter in body_tf.values()) / page_count

    def score_catalog(query_terms: Counter[str], key: str) -> float:
        doc_terms = catalog_tf[key]
        return sum(
            weight * catalog_idf.get(word, default_idf) * (1.0 + math.log(doc_terms[word]))
            for word, weight in query_terms.items()
            if doc_terms[word]
        )

    def score_body(query_terms: Counter[str], key: str) -> float:
        doc_terms = body_tf[key]
        doc_len = sum(doc_terms.values()) or 1
        norm = 1.5 * (0.25 + 0.75 * doc_len / avg_body_len)
        return sum(
            weight * body_idf.get(word, default_idf) * (doc_terms[word] * 2.5) / (doc_terms[word] + norm)
            for word, weight in query_terms.items()
            if doc_terms[word]
        )

    def score_snippet(
        query_terms: Counter[str], doc_terms: Counter[str], avg_len: float
    ) -> float:
        doc_len = sum(doc_terms.values()) or 1
        norm = 1.5 * (0.25 + 0.75 * doc_len / avg_len)
        return sum(
            snippet_idf.get(word, 0.0) * (doc_terms[word] * 2.5) / (doc_terms[word] + norm)
            for word in query_terms
            if doc_terms[word]
        )

    return score_catalog, score_body, score_snippet


def load_ablation_inputs(
    root: Path,
    pages_by_path: dict[str, dict[str, Any]],
    page_key_by_path: dict[str, str],
) -> tuple[dict[str, dict[str, str]], dict[str, set[str]]]:
    retrieval_data = json.loads((root / RETRIEVAL_BENCHMARK_JSON).read_text())
    ablation_data = json.loads((root / ABLATION_CASES_JSON).read_text())

    gold: dict[str, set[str]] = {}
    natural_queries: dict[str, str] = {}

    for case in (*retrieval_data["cases"], *ablation_data["holdout_cases"]):
        case_id = case["id"]
        natural_queries[case_id] = case["question"]
        gold_paths = case["gold_pages"]
        missing = sorted(path for path in gold_paths if path not in pages_by_path)
        if missing:
            raise ValueError(f"{case_id}: unknown gold pages {missing}")
        gold[case_id] = {page_key_by_path[path] for path in gold_paths}

    claims = dict(ablation_data["claims"])
    suites = {"CLAIM_12": claims, "NAT_12": natural_queries}

    expected = set(EXPECTED_QIDS)
    if not expected == set(gold) == set(claims) == set(natural_queries):
        raise ValueError(
            "Expected Q1–Q8 and H1–H4 for both suites and their gold pages"
        )
    return suites, gold


def _rank_candidates(
    pages: dict[str, dict[str, Any]],
    strategy: str,
    query_terms: Counter[str],
    outbound: dict[str, dict[str, list[str]]],
    inbound: dict[str, dict[str, list[str]]],
    degrees: Counter[str],
    score_catalog: Any,
    score_body: Any,
) -> list[str]:
    catalog_ranked = sorted(
        pages, key=lambda key: (-score_catalog(query_terms, key), key)
    )
    if strategy == "catalog_rerank":
        return sorted(
            catalog_ranked[:8], key=lambda key: (-score_body(query_terms, key), key)
        )

    pool = set(catalog_ranked[:2])
    edges: dict[str, list[str]] = defaultdict(list)
    for seed in catalog_ranked[:2]:
        for rel_type in ("depends_on", "refines", "conflicts_with"):
            for neighbor in outbound[seed].get(rel_type, []):
                pool.add(neighbor)
                edges[neighbor].append(rel_type)
        for rel_type in ("supersedes", "conflicts_with"):
            for neighbor in inbound[seed].get(rel_type, []):
                pool.add(neighbor)
                edges[neighbor].append(rel_type)
        if strategy == "damped_in_bounded":
            for neighbor in inbound[seed].get("refines", []):
                pool.add(neighbor)
                edges[neighbor].append("in_r")
            for neighbor in inbound[seed].get("depends_on", []):
                if pages[neighbor].get("type") == "comparison":
                    pool.add(neighbor)
                    edges[neighbor].append("in_c")

    return sorted(
        pool,
        key=lambda key: (
            -score_body(query_terms, key)
            * (
                1.0
                + max(
                    (
                        RELATION_WEIGHTS[rel] / math.log2(2.0 + degrees[key])
                        for rel in edges[key]
                    ),
                    default=0.0,
                )
            ),
            key,
        ),
    )


def evaluate_suite(
    suite_name: str,
    queries: dict[str, str],
    gold: dict[str, set[str]],
    pages: dict[str, dict[str, Any]],
    lines_by_key: dict[str, list[str]],
    sizes: dict[str, int],
    outbound: dict[str, dict[str, list[str]]],
    inbound: dict[str, dict[str, list[str]]],
    degrees: Counter[str],
    score_catalog: Any,
    score_body: Any,
    score_snippet: Any,
) -> None:
    print(f"=== {suite_name} ===")
    for strategy in ("catalog_rerank", "relations_damped", "damped_in_bounded"):
        for top_k in (4, 6):
            recalls: list[float] = []
            precisions: list[float] = []
            full_bytes: list[int] = []
            progressive_bytes: list[int] = []

            for qid in EXPECTED_QIDS:
                query_terms = Counter(tok(queries[qid]))
                gold_set = gold[qid]
                ranked = _rank_candidates(
                    pages,
                    strategy,
                    query_terms,
                    outbound,
                    inbound,
                    degrees,
                    score_catalog,
                    score_body,
                )
                chosen = ranked[:top_k]
                hits = len(set(chosen) & gold_set)
                recalls.append(hits / len(gold_set))
                precisions.append(hits / top_k)
                full_bytes.append(sum(sizes[key] for key in chosen))

                lead_scores = {
                    key: score_snippet(
                        query_terms, Counter(tok("".join(lines_by_key[key][:60]))), 260.0
                    )
                    for key in chosen
                }
                max_lead = max(lead_scores.values(), default=1.0)
                keep_jumping = {
                    key
                    for idx, key in enumerate(
                        sorted(chosen, key=lambda item: -lead_scores[item])
                    )
                    if idx < 4 or lead_scores[key] >= 0.4 * max_lead
                }

                def score_heading(heading: str) -> float:
                    return score_snippet(query_terms, Counter(tok(heading)), 15.0)

                query_costs = [
                    cost
                    for key in chosen
                    for cost in progressive_costs(
                        lines_by_key[key], sizes[key], score_heading, key in keep_jumping
                    )
                ]
                progressive_bytes.append(sum(query_costs))
                if suite_name == "NAT_12" and strategy == "damped_in_bounded":
                    print(
                        f"{qid}@{top_k}: {hits}/{len(gold_set)} gold; {sum(query_costs)} B; "
                        + ", ".join(chosen)
                    )

            print(
                f"| {suite_name} | {strategy}@{top_k} | "
                f"{statistics.mean(recalls):.3f} | {statistics.mean(precisions):.3f} | "
                f"{statistics.mean(full_bytes):.0f} / {p95(full_bytes):.0f} | "
                f"{statistics.mean(progressive_bytes):.0f} / {p95(progressive_bytes):.0f} |"
            )


def run_ablation(root: Path) -> None:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"wiki root is not a directory: {root}")

    pages_by_path, pages, page_key_by_path, texts, lines_by_key, sizes = load_corpus(root)
    outbound, inbound, degrees = build_graph(pages_by_path, page_key_by_path)
    print("size_input_sha256", _canonical_json_sha256(sizes))

    score_catalog, score_body, score_snippet = build_index(pages, texts)
    suites, gold = load_ablation_inputs(root, pages_by_path, page_key_by_path)

    inputs = {
        "cases": suites,
        "gold": {qid: sorted(gold[qid]) for qid in EXPECTED_QIDS},
        "pages": {
            key: [pages[key], hashlib.sha256(texts[key].encode()).hexdigest()]
            for key in pages
        },
    }
    print("input_sha256", _canonical_json_sha256(inputs))

    for suite_name, queries in suites.items():
        evaluate_suite(
            suite_name,
            queries,
            gold,
            pages,
            lines_by_key,
            sizes,
            outbound,
            inbound,
            degrees,
            score_catalog,
            score_body,
            score_snippet,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Wiki root directory")
    args = parser.parse_args(argv)
    try:
        run_ablation(resolve_root(args.root))
        return 0
    except (OSError, UnicodeError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
