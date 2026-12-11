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

from wiki_root import resolve_root


def tok(t):
    res = re.findall(r"[a-z0-9_]+", t.lower())
    for s in re.findall(r"[\u4e00-\u9fff]+", t):
        res.extend([s] if len(s) == 1 else [s[i : i + 2] for i in range(len(s) - 1)])
    return res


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


def p95(values):
    return statistics.quantiles(values, n=100, method="inclusive")[94]


def run_ablation(root: Path) -> None:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"wiki root is not a directory: {root}")
    bench = "queries/wiki-cross-source-evidence-navigation-benchmark.md"
    pages = {
        Path(p["path"]).stem: p
        for p in json.loads((root / "_meta/catalog.json").read_text())["pages"]
        if p["path"] != bench
    }
    texts, lmap, sizes, out_e, in_e, deg = (
        {},
        {},
        {},
        {s: defaultdict(list) for s in pages},
        {s: defaultdict(list) for s in pages},
        Counter(),
    )
    for u, p in pages.items():
        raw = (root / p["path"]).read_bytes()
        sizes[u], texts[u] = len(raw), raw.decode()
        lmap[u] = texts[u].splitlines(keepends=True)
        for r, vs in p.get("relations", {}).items():
            for v in (x for x in vs if x in pages):
                out_e[u][r].append(v)
                in_e[v][r].append(u)
                deg[u] += 1
                deg[v] += 1
    print(
        "size_input_sha256",
        hashlib.sha256(
            json.dumps(
                sizes, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest(),
    )

    N = len(pages)
    ctf, cdf, btf, bdf, rdf = {}, Counter(), {}, Counter(), Counter()
    for s, p in pages.items():
        ctf[s] = Counter(
            tok(
                " ".join(
                    [
                        p.get("title", ""),
                        p.get("description", ""),
                        *p.get("aliases", []),
                        *p.get("tags", []),
                    ]
                )
            )
        )
        bd = (
            texts[s][texts[s].find("\n---\n", 4) + 5 :]
            if texts[s].startswith("---\n") and "\n---\n" in texts[s][4:]
            else texts[s]
        )
        btf[s] = Counter(tok(p.get("title", "") + "\n" + bd))
        for w in ctf[s]:
            cdf[w] += 1
        for w in btf[s]:
            bdf[w] += 1
        for w in set(tok(texts[s])):
            rdf[w] += 1
    ic = {w: math.log((N + 1) / (c + 1)) + 1.0 for w, c in cdf.items()}
    ib = {w: math.log((N + 1) / (c + 1)) + 1.0 for w, c in bdf.items()}
    ir = {w: math.log((N - c + 0.5) / (c + 0.5) + 1.0) for w, c in rdf.items()}
    d0, adl = math.log(N + 1) + 1.0, sum(sum(c.values()) for c in btf.values()) / N

    def sc_c(qt, s):
        return sum(
            q * ic.get(w, d0) * (1.0 + math.log(ctf[s][w]))
            for w, q in qt.items()
            if ctf[s][w]
        )

    def sc_b(qt, s):
        return sum(
            q
            * ib.get(w, d0)
            * (btf[s][w] * 2.5)
            / (btf[s][w] + 1.5 * (0.25 + 0.75 * (sum(btf[s].values()) or 1) / adl))
            for w, q in qt.items()
            if btf[s][w]
        )

    def sc_s(qt, dt, a):
        return sum(
            ir.get(w, 0.0)
            * (dt[w] * 2.5)
            / (dt[w] + 1.5 * (0.25 + 0.75 * (sum(dt.values()) or 1) / a))
            for w in qt
            if dt[w]
        )

    gold, claims, h_nat = {}, {}, {}
    for ln in (root / bench).read_text().splitlines():
        if m := re.match(r"^\| \*\*([QH][1-8])：", ln):
            cs = ln.split("|")
            gold[m[1]] = set(
                re.findall(r"\[\[([^\]]+)\]\]", cs[2] + cs[3].split("<br>原始源：")[0])
            )
            if missing := gold[m[1]] - pages.keys():
                raise ValueError(f"{m[1]}: unknown gold pages {sorted(missing)}")
        elif m := re.match(r"^\| \*\*([QH][1-8])\*\* \| ([^|]+) \|", ln):
            claims[m[1]] = m[2].strip().replace("`", "")
        elif m := re.match(r"^- \*\*(H[1-4]) 自然语言问句\*\*：(.+)$", ln):
            h_nat[m[1]] = m[2].strip()
    suites = {"CLAIM_12": claims}
    rb = root / "_meta/retrieval-benchmark.json"
    suites["NAT_12"] = {
        **{c["id"]: c["question"] for c in json.loads(rb.read_text())["cases"]},
        **h_nat,
    }

    W, qids = (
        {
            "supersedes": 1.5,
            "conflicts_with": 1.5,
            "depends_on": 1.0,
            "refines": 1.0,
            "in_r": 0.8,
            "in_c": 0.8,
        },
        [*(f"Q{i}" for i in range(1, 9)), *(f"H{i}" for i in range(1, 5))],
    )
    if not set(qids) == set(gold) == set(claims) == set(suites["NAT_12"]):
        raise ValueError(
            "Expected Q1–Q8 and H1–H4 for both suites and their gold pages"
        )
    inputs = {
        "cases": suites,
        "gold": {q: sorted(gold[q]) for q in qids},
        "pages": {
            s: [pages[s], hashlib.sha256(texts[s].encode()).hexdigest()] for s in pages
        },
    }
    print(
        "input_sha256",
        hashlib.sha256(
            json.dumps(
                inputs, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest(),
    )
    for sn, qm in suites.items():
        print(f"=== {sn} ===")
        for st in ("catalog_rerank", "relations_damped", "damped_in_bounded"):
            for K in (4, 6):
                rs, ps, fb, pb = [], [], [], []
                for q in qids:
                    qt, gf = Counter(tok(qm[q])), gold[q]
                    cr = sorted(pages, key=lambda s: (-sc_c(qt, s), s))
                    if st == "catalog_rerank":
                        rk = sorted(cr[:8], key=lambda s: (-sc_b(qt, s), s))
                    else:
                        pl, ed = set(cr[:2]), defaultdict(list)
                        for u in cr[:2]:
                            for r in ("depends_on", "refines", "conflicts_with"):
                                for v in out_e[u].get(r, []):
                                    pl.add(v)
                                    ed[v].append(r)
                            for r in ("supersedes", "conflicts_with"):
                                for v in in_e[u].get(r, []):
                                    pl.add(v)
                                    ed[v].append(r)
                            if st == "damped_in_bounded":
                                for v in in_e[u].get("refines", []):
                                    pl.add(v)
                                    ed[v].append("in_r")
                                for v in (
                                    v
                                    for v in in_e[u].get("depends_on", [])
                                    if pages[v].get("type") == "comparison"
                                ):
                                    pl.add(v)
                                    ed[v].append("in_c")
                        rk = sorted(
                            pl,
                            key=lambda v: (
                                -sc_b(qt, v)
                                * (
                                    1.0
                                    + max(
                                        (W[r] / math.log2(2.0 + deg[v]) for r in ed[v]),
                                        default=0.0,
                                    )
                                ),
                                v,
                            ),
                        )
                    cs = rk[:K]
                    rs.append(len(set(cs) & gf) / len(gf))
                    ps.append(len(set(cs) & gf) / K)
                    fb.append(sum(sizes[s] for s in cs))
                    ls = {
                        s: sc_s(qt, Counter(tok("".join(lmap[s][:60]))), 260.0)
                        for s in cs
                    }
                    mx = max(ls.values(), default=1.0)
                    kp = {
                        s
                        for i, s in enumerate(sorted(cs, key=lambda x: -ls[x]))
                        if i < 4 or ls[s] >= 0.4 * mx
                    }

                    def score_heading(heading):
                        return sc_s(qt, Counter(tok(heading)), 15.0)

                    qc = [
                        b
                        for s in cs
                        for b in progressive_costs(
                            lmap[s], sizes[s], score_heading, s in kp
                        )
                    ]
                    pb.append(sum(qc))
                    if sn == "NAT_12" and st == "damped_in_bounded":
                        print(
                            f"{q}@{K}: {len(set(cs) & gf)}/{len(gf)} gold; {sum(qc)} B; "
                            + ", ".join(cs)
                        )
                print(
                    f"| {sn} | {st}@{K} | {statistics.mean(rs):.3f} | {statistics.mean(ps):.3f} | {statistics.mean(fb):.0f} / {p95(fb):.0f} | {statistics.mean(pb):.0f} / {p95(pb):.0f} |"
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
