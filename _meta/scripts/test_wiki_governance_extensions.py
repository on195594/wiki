#!/usr/bin/env python3
"""Offline stdlib unit tests for wiki_alias_audit and wiki_status_projection.

Compatible with repository discovery:
    python3 -m unittest discover -s _meta/scripts -p 'test_*.py' -v
"""

from __future__ import annotations

from collections import Counter
import contextlib
from datetime import date
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import wiki_alias_audit as alias_mod  # noqa: E402
import wiki_status_projection as proj_mod  # noqa: E402

MINIMAL_SCHEMA = """# Wiki Schema

## Tag Taxonomy

**Core tags**

- agent
- knowledge-base
- workflow
- governance

**Domain tags**

- architecture
- investment
- memory

**Facet tags**

- claude-code
- evaluation
- verification
"""


def _write(root: Path, rel_path: str, content: str) -> Path:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


class TestWikiAliasAudit(unittest.TestCase):
    def test_alias_uniqueness_folds_case_without_merging_distinct_spellings(self) -> None:
        records = [
            alias_mod.parse_page_alias_record(f"concepts/page-{i}.md", f"---\nstatus: stable\naliases: [{aliases}]\n---\n")
            for i, aliases in enumerate(("x² 模型, 工具 A", "x2 模型, 工具-A", "X² 模型"))
        ]
        report = alias_mod.audit_formal_aliases(records[:2], frozenset())
        self.assertEqual(report.findings, ())
        report = alias_mod.audit_formal_aliases(records, frozenset())
        self.assertEqual({(f.path, f.code) for f in report.findings}, {
            ("concepts/page-0.md", "shared_alias_active"), ("concepts/page-2.md", "shared_alias_active"),
        })

    def test_closed_overlap_exemption_requires_the_actual_successor_target(self) -> None:
        contents = {
            "concepts/legacy.md": "---\nstatus: closed\naliases: [shared-name]\n---\n",
            "queries/legacy.md": "---\nstatus: closed\naliases: [different-name]\n---\n",
        }
        for target, expected in (("queries/legacy", True), ("concepts/legacy", False), ("legacy", True)):
            with self.subTest(target=target):
                contents["operations/current.md"] = (
                    "---\nstatus: stable\naliases: [shared-name]\n---\n\n## Relations\n\n"
                    f"- supersedes: [[{target}]]\n"
                )
                report = alias_mod.audit_formal_aliases(
                    (alias_mod.parse_page_alias_record(path, text) for path, text in contents.items()), frozenset(),
                )
                self.assertEqual([f.code for f in report.findings], ["shared_alias_unlinked_closed"] if expected else [])

    def test_folded_fragment_checks_skip_quoted_values_and_ignored_backups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "SCHEMA.md", MINIMAL_SCHEMA)
            _write(root, "concepts/vendor.md", "---\nstatus: stable\naliases: ['2026', 'llc', 文档O'Reilly,]\n---\n")
            _write(root, "_backups/concepts/vendor.md", "---\nstatus: stable\naliases: [agent]\n---\n")
            _write(root, "concepts/vendor.bak.local.md", "---\nstatus: stable\naliases: [agent]\n---\n")
            report = alias_mod.scan_vault_aliases(root)
            self.assertEqual((report.scanned_pages, report.total_aliases, report.findings), (1, 3, ()))

    def test_clean_vault_quoted_cjk_comma_and_superseded_closed_exemption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "SCHEMA.md", MINIMAL_SCHEMA)
            _write(
                root,
                "queries/legacy-freshness-plan.md",
                "---\n"
                "title: Legacy Plan\n"
                "status: closed\n"
                "aliases: [freshness-plan, current-freshness-rule, 旧新鲜度方案]\n"
                "---\n# Legacy\n",
            )
            _write(
                root,
                "concepts/current-freshness-rule.md",
                "---\n"
                "title: Current Rule\n"
                "status: stable\n"
                'aliases: [acme-inc, "星云文档, Inc.", freshness-plan, legacy-freshness-plan, 现行新鲜度规则]\n'
                "---\n# Current\n\n## Relations\n\n- supersedes: [[legacy-freshness-plan]]\n",
            )

            report = alias_mod.scan_vault_aliases(root)
            self.assertTrue(report.ok)
            self.assertEqual(report.p1_count, 0)
            self.assertEqual(report.p2_count, 0)
            self.assertEqual(report.findings, ())

    def test_blocking_p1_and_advisory_p2_classifications_and_short_circuit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "SCHEMA.md", MINIMAL_SCHEMA)
            # Both pages mistakenly shadow registered tag `claude-code`:
            # short-circuit must prevent cascading into `shared_alias_active`.
            _write(
                root,
                "concepts/page-one.md",
                "---\n"
                "title: Page One\n"
                "status: stable\n"
                'aliases: [page-one, claude-code, "Quoted, Inc.", shared-synonym, Acme, Inc., Smith, 2026]\n'
                "---\n# One\n",
            )
            _write(
                root,
                "concepts/page-two.md",
                "---\n"
                "title: Page Two\n"
                "status: stable\n"
                "aliases:\n"
                "  - claude-code\n"
                "  - SHARED-SYNONYM\n"
                "  - dup-item\n"
                "  - dup-item\n"
                "  - orphan-closed-alias\n"
                "---\n# Two\n",
            )
            _write(
                root,
                "queries/closed-a.md",
                "---\n"
                "title: Closed A\n"
                "status: closed\n"
                "aliases: [orphan-closed-alias, dual-closed-key]\n"
                "---\n# Closed A\n",
            )
            _write(
                root,
                "queries/closed-b.md",
                "---\n"
                "title: Closed B\n"
                "status: closed\n"
                "aliases: [dual-closed-key]\n"
                "---\n# Closed B\n",
            )

            report = alias_mod.scan_vault_aliases(root)
            self.assertFalse(report.ok)
            codes = Counter((f.severity, f.code) for f in report.findings)

            # Self-stem & tag-shadowing are P1 and short-circuit shared_alias_active
            self.assertEqual(codes[("P1", "alias_repeats_self_stem")], 1)
            self.assertEqual(codes[("P1", "alias_collides_with_tag")], 2)
            # Active cross-page collision (`shared-synonym` vs `SHARED-SYNONYM`) -> P1 on both pages
            self.assertEqual(codes[("P1", "shared_alias_active")], 2)
            # Pure-ASCII non-kebab (`"Quoted, Inc."`, `Acme`, `Smith`, `SHARED-SYNONYM`) -> P1
            self.assertEqual(codes[("P1", "alias_ascii_not_kebab")], 4)
            # Unquoted comma-split fragments (`Inc.` and `2026`) -> P2 (quoted `"Quoted, Inc."` did NOT split)
            self.assertEqual(codes[("P2", "alias_split_fragment")], 2)
            # Intra-page duplicate (`dup-item`) -> P2
            self.assertEqual(codes[("P2", "alias_duplicate_in_page")], 1)
            # Active sharing with closed without `supersedes` -> P2
            self.assertEqual(codes[("P2", "shared_alias_unlinked_closed")], 1)
            # Two closed pages sharing `dual-closed-key` -> P2 on both
            self.assertEqual(codes[("P2", "shared_alias_closed")], 2)

    def test_cli_exit_codes_and_root_resolution_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            root_a, root_b = Path(tmp_a), Path(tmp_b)
            _write(root_a, "SCHEMA.md", MINIMAL_SCHEMA)
            _write(root_b, "SCHEMA.md", MINIMAL_SCHEMA)
            # root_a has P2-only warning -> CLI must exit 0
            _write(
                root_a,
                "entities/vendor.md",
                "---\ntitle: Vendor\nstatus: stable\naliases: [vendor-co, Ltd.]\n---\n# V\n",
            )
            # root_b has P1 error -> CLI must exit 1
            _write(
                root_b,
                "entities/broken.md",
                '---\ntitle: Broken\nstatus: stable\naliases: ["unclosed]\n---\n# B\n',
            )

            # Precedence: explicit --root beats OBSIDIAN_VAULT_PATH
            resolved = alias_mod.resolve_wiki_root(
                root_a, env={"OBSIDIAN_VAULT_PATH": str(root_b)}
            )
            self.assertEqual(resolved, root_a.resolve())
            resolved_env = alias_mod.resolve_wiki_root(
                None, env={"OBSIDIAN_VAULT_PATH": str(root_b)}
            )
            self.assertEqual(resolved_env, root_b.resolve())

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc_p2 = alias_mod.main(["--root", str(root_a), "--format", "json"])
            self.assertEqual(rc_p2, 0)
            payload = json.loads(out.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["summary"], {"P1": 0, "P2": 1})

            out_fail = io.StringIO()
            with contextlib.redirect_stdout(out_fail):
                rc_p1 = alias_mod.main(["--root", str(root_b), "--format", "markdown"])
            self.assertEqual(rc_p1, 1)

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc_err = alias_mod.main(["--root", str(root_a / "missing")])
            self.assertEqual(rc_err, 2)

    def test_hidden_directories_stay_in_scope_except_git_and_root_wiki_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "SCHEMA.md", MINIMAL_SCHEMA)
            _write(root, ".github/notes.md", "---\nstatus: stable\naliases: [agent]\n---\n")
            _write(root, ".wiki-state/runtime.md", "---\nstatus: stable\naliases: [agent]\n---\n")
            report = alias_mod.scan_vault_aliases(root)
            self.assertEqual([(f.path, f.code) for f in report.findings], [(".github/notes.md", "alias_collides_with_tag")])
            proj = proj_mod.project_vault_status(root, as_of=date(2026, 12, 1))
            self.assertEqual(proj.total_formal_pages, 1)


class TestWikiStatusProjection(unittest.TestCase):
    def test_explicit_relations_disambiguate_same_stem_without_inventing_edges(self) -> None:
        current = (
            "---\nstatus: stable\n---\n\n## Relations\n\n"
            "- supersedes: [[../concepts/legacy.md#archive|旧页]]\n"
            "- conflicts_with: [[concepts/legacy]], [[legacy]], [[missing]]\n"
        )
        old = "---\nstatus: closed\n---\n"
        snapshots = [proj_mod.parse_formal_snapshot(path, text) for path, text in {
            "operations/current.md": current, "concepts/legacy.md": old, "queries/legacy.md": old,
        }.items()]
        report = proj_mod.build_status_projection(snapshots, as_of=date(2026, 12, 1))
        self.assertEqual([(c.page_a, c.page_b) for c in report.active_conflicts], [
            ("concepts/legacy.md", "operations/current.md"),
        ])
        self.assertEqual({p.path: p.superseded_by for p in report.closed_pages}, {
            "concepts/legacy.md": ("operations/current.md",), "queries/legacy.md": (),
        })

    def test_sample_scope_candidate_uses_prose_not_normative_examples(self) -> None:
        text = "---\nstatus: stable\n---\n\n样本范围仅覆盖英语任务，不能外推到中文。\n"
        normative_custom = "---\nstatus: active\nsource_policy: normative\n---\n\n样本范围仅覆盖英语任务，且提及 NOT_RUN 词汇。\n"
        snapshots = [
            *(proj_mod.parse_formal_snapshot(path, text) for path in (
                "concepts/real-evaluation.md", "concepts/hermes-wiki-lint-and-health-check-standards.md",
            )),
            proj_mod.parse_formal_snapshot("operations/custom-governance-contract.md", normative_custom),
        ]
        report = proj_mod.build_status_projection(snapshots, as_of=date(2026, 12, 1))
        self.assertEqual([(g.path, g.kind) for g in report.prose_gaps], [
            ("concepts/hermes-wiki-lint-and-health-check-standards.md", "paywall_or_scope_limit"),
            ("concepts/real-evaluation.md", "paywall_or_scope_limit"),
        ])

    def test_strip_code_preserving_lines_tracks_fence_length_and_tabs(self) -> None:
        md = (
            "---\n"
            "title: Fence\n"
            "status: stable\n"
            "---\n"
            "````markdown\n"
            "```\n"
            "NOT_RUN inside 4-backtick fence\n"
            "````\n"
            "\tNOT_RUN in tab-indented code block\n"
            "2. NOT_RUN in numbered list item\n"
        )
        masked = proj_mod.strip_code_preserving_lines(md)
        self.assertEqual(masked[6], "")
        self.assertEqual(masked[8], "")
        self.assertIn("NOT_RUN", masked[9])

    def test_projection_invariants_utc_boundary_cliff_and_read_only_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "SCHEMA.md", MINIMAL_SCHEMA)
            # Normative owner page: mentions NOT_RUN and 跨源确认缺失 in rule prose (must NOT fire)
            _write(
                root,
                "concepts/wiki-ingestion-workflow.md",
                "---\n"
                "title: Ingestion\n"
                "status: stable\n"
                "source_policy: normative\n"
                "tags: [workflow, governance]\n"
                "volatility: medium\n"
                "verified_at: 2026-11-02\n"
                "review_by: 2027-03-02\n"
                "---\n"
                "# Ingestion\n"
                "这里定义跨源确认缺失与 NOT_RUN 词汇，但原刊全文受付费墙限制。\n",
            )
            # Asymmetric conflict + local [!volatile] (real + fenced code decoy) + boundary due date
            _write(
                root,
                "concepts/alpha.md",
                "---\n"
                "title: Alpha\n"
                "status: stable\n"
                "tags: [agent, architecture]\n"
                "volatility: high\n"
                "verified_at: 2026-11-01\n"
                "review_by: 2026-11-30\n"
                "---\n"
                "# Alpha\n"
                "章节路由：`Summary` · `Relations`\n\n"
                "- 某外部指标 4277，口径待核实。\n\n"
                "```markdown\n"
                "> [!volatile]\n"
                "> verified_at: 2020-01-01\n"
                "> review_by: 2020-01-02\n"
                "> source: docs:https://ignored.example\n"
                ">\n"
                "> NOT_RUN inside fenced code must be ignored.\n"
                "```\n\n"
                "> [!volatile]\n"
                "> verified_at: 2026-10-01\n"
                "> review_by: 2026-11-29\n"
                "> source: docs:https://live.example\n"
                ">\n"
                "> Expired yesterday.\n\n"
                "## Relations\n\n"
                "- conflicts_with: [[beta]]\n"
                "- supersedes: [[retired-replaced]]\n",
            )
            _write(
                root,
                "concepts/beta.md",
                "---\n"
                "title: Beta\n"
                "status: stable\n"
                "tags: [agent, evaluation]\n"
                "volatility: medium\n"
                "verified_at: 2026-11-02\n"
                "review_by: 2027-03-02\n"
                "---\n"
                "# Beta\n"
                "- [缺口: 跨源确认缺失] 尚缺 2026Q4 审计附注原件。\n"
                "- 端到端自由检索评测仍为 **NOT_RUN**。\n",
            )
            _write(
                root,
                "concepts/gamma.md",
                "---\n"
                "title: Gamma\n"
                "status: stable\n"
                "tags: [agent, memory]\n"
                "volatility: medium\n"
                "verified_at: 2026-11-02\n"
                "review_by: 2027-03-02\n"
                "---\n# Gamma\n",
            )
            _write(
                root,
                "queries/retired-replaced.md",
                "---\ntitle: Replaced\nstatus: closed\ntags: [governance]\n---\n# R\n",
            )
            _write(
                root,
                "queries/retired-archive.md",
                "---\ntitle: Archive\nstatus: closed\ntags: [governance]\n---\n# A\n",
            )

            before_snapshot = {
                p.relative_to(root).as_posix(): p.stat().st_mtime_ns
                for p in root.rglob("*")
                if p.is_file()
            }

            out_json = io.StringIO()
            with contextlib.redirect_stdout(out_json):
                rc = proj_mod.main([
                    "--root", str(root),
                    "--as-of", "2026-11-30",
                    "--days", "30",
                    "--cliff-days", "120",
                    "--cliff-threshold", "3",
                    "--format", "json",
                ])
            self.assertEqual(rc, 0)
            data = json.loads(out_json.getvalue())

            # 1. Zero working-tree mutation
            after_snapshot = {
                p.relative_to(root).as_posix(): p.stat().st_mtime_ns
                for p in root.rglob("*")
                if p.is_file()
            }
            self.assertEqual(before_snapshot, after_snapshot)

            # 2. Asymmetric conflict detection
            self.assertEqual(len(data["active_conflicts"]), 1)
            self.assertFalse(data["active_conflicts"][0]["symmetric"])
            self.assertEqual(data["active_conflicts"][0]["declared_by"], ["concepts/alpha.md"])

            # 3. Closed page lineage distinction
            closed_map = {c["path"]: c for c in data["closed_pages"]}
            self.assertEqual(closed_map["queries/retired-replaced.md"]["lineage"], "superseded")
            self.assertEqual(
                closed_map["queries/retired-replaced.md"]["superseded_by"],
                ["concepts/alpha.md"],
            )
            self.assertEqual(
                closed_map["queries/retired-archive.md"]["lineage"], "historical_archive"
            )

            # 4. UTC deadline boundary: 2026-11-29 is expired (-1d), 2026-11-30 is approaching (0d)
            deadlines = data["deadlines"]
            self.assertEqual(len(deadlines), 2)
            self.assertEqual(deadlines[0]["scope"], "local_block")
            self.assertEqual(deadlines[0]["block"], 1)
            self.assertEqual(deadlines[0]["days_left"], -1)
            self.assertEqual(deadlines[0]["state"], "expired")
            self.assertEqual(deadlines[1]["scope"], "page")
            self.assertEqual(deadlines[1]["days_left"], 0)
            self.assertEqual(deadlines[1]["state"], "approaching")

            # 5. Review Cliff at 2027-03-02 (92 days out, 3 pages >= threshold 3)
            self.assertEqual(len(data["review_cliffs"]), 1)
            self.assertEqual(data["review_cliffs"][0]["review_by"], "2027-03-02")
            self.assertEqual(data["review_cliffs"][0]["days_left"], 92)
            self.assertEqual(data["review_cliffs"][0]["page_count"], 3)

            # 6. Prose gaps: fenced decoy and normative vocabulary excluded, real gaps kept
            gap_pairs = [(g["kind"], g["path"]) for g in data["prose_gaps"]]
            self.assertEqual(
                gap_pairs,
                [
                    ("source_discrepancy", "concepts/alpha.md"),
                    ("confirmed_cross_source_gap", "concepts/beta.md"),
                    ("protocol_not_run", "concepts/beta.md"),
                    ("paywall_or_scope_limit", "concepts/wiki-ingestion-workflow.md"),
                ],
            )

            # Smoke check markdown & text formatters
            for fmt in ("text", "markdown"):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(
                        proj_mod.main([
                            "--root", str(root),
                            "--as-of", "2026-11-30",
                            "--cliff-threshold", "3",
                            "--format", fmt,
                        ]),
                        0,
                    )
                self.assertIn("2027-03-02", buf.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
