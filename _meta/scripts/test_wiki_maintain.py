from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from wiki_maintain import check_all, fix_all, install_git_hook, report_freshness

SCRIPT_DIR = Path(__file__).resolve().parent


class WikiMaintainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_install_git_hook(self) -> None:
        hooks_dir = self.root / ".git" / "hooks"
        hooks_dir.mkdir(parents=True)
        with patch("sys.stdout", new_callable=io.StringIO):
            hook_path = install_git_hook(self.root)
        self.assertTrue(hook_path.exists())
        self.assertTrue(hook_path.stat().st_mode & 0o111)
        content = hook_path.read_text(encoding="utf-8")
        self.assertIn("wiki_maintain.py", content)
        self.assertIn("--staged", content)

        # Existing hook collision test
        foreign_hook = hooks_dir / "pre-commit"
        foreign_hook.write_text("#!/bin/sh\necho custom hook\n", encoding="utf-8")
        with patch("sys.stdout", new_callable=io.StringIO):
            with self.assertRaises(RuntimeError):
                install_git_hook(self.root, force=False)

        # Overwrite with force
        with patch("sys.stdout", new_callable=io.StringIO):
            installed = install_git_hook(self.root, force=True)
        self.assertIn("wiki_maintain.py", installed.read_text(encoding="utf-8"))

    def test_report_freshness(self) -> None:
        concepts = self.root / "concepts"
        concepts.mkdir(parents=True)

        (concepts / "expired-page.md").write_text(
            """---
title: Expired
created: 2026-01-01
updated: 2026-01-01
type: concept
tags: [agent]
sources: [raw/s.md]
status: stable
volatility: high
review_by: 2026-01-02
---
# Expired
## Summary
Text
""",
            encoding="utf-8",
        )

        with patch("sys.stdout", new_callable=io.StringIO):
            items = report_freshness(self.root, days=30)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "expired")
        self.assertEqual(items[0]["path"], "concepts/expired-page.md")

        with patch("sys.stdout", new_callable=io.StringIO) as out:
            report_freshness(self.root, days=30, fmt="json")
        report = json.loads(out.getvalue())
        self.assertEqual(report["days"], 30)
        self.assertEqual(report["items"], items)
        self.assertEqual(report["summary"]["high_volatility_expired"], 1)
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            markdown_items = report_freshness(self.root, days=30, fmt="markdown")
        self.assertEqual(markdown_items, items)
        self.assertIn("Owner: repository maintainer", out.getvalue())
        self.assertIn("concepts/expired-page.md", out.getvalue())
        self.assertIn("high_volatility_expired=1", out.getvalue())

    def test_expired_local_claims_are_visible_on_non_high_pages(self) -> None:
        (self.root / "concepts").mkdir()
        for volatility in ("low", "medium"):
            (self.root / f"concepts/{volatility}.md").write_text(
                f"---\ntitle: Local deadline\nvolatility: {volatility}\nsources: [docs:test]\n---\n"
                "> [!volatile]\n> verified_at: 2020-01-01\n> review_by: 2020-02-01\n"
                "> source: docs:test\n>\n> An independently expiring claim.\n"
            )
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            report_freshness(self.root, fmt="json")
        report = json.loads(out.getvalue())
        self.assertEqual(report["summary"]["expired_local_claims"], 2)
        self.assertEqual(report["summary"]["high_volatility_expired"], 0)
        self.assertEqual({it["volatility"] for it in report["items"]}, {"low", "medium"})

    def test_fix_all_drift_protection(self) -> None:
        raw_dir = self.root / "raw"
        raw_dir.mkdir(parents=True)
        sample_raw = raw_dir / "sample.md"
        sample_raw.write_text("initial content", encoding="utf-8")

        meta_dir = self.root / "_meta"
        meta_dir.mkdir(parents=True)
        manifest = meta_dir / "raw-source-hashes.json"
        valid_64_hash = "a" * 64
        manifest.write_text(json.dumps({"raw/sample.md": valid_64_hash}), encoding="utf-8")

        # Modifying existing hash should be rejected as drift
        with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            success = fix_all(self.root)
        self.assertFalse(success)

    def test_raw_writers_reject_unreviewed_removal_and_drift_together(self) -> None:
        from hashlib import sha256
        from wiki_raw_hashes import main as sync

        raw = self.root / "raw"
        raw.mkdir()
        (raw / "changed.md").write_bytes(b"edited")
        (raw / "new.md").write_bytes(b"new")
        manifest = self.root / "_meta/raw-source-hashes.json"
        manifest.parent.mkdir()
        original = json.dumps({"raw/gone.md": "0" * 64, "raw/changed.md": "1" * 64})
        args = ["--root", str(self.root)]
        with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(sync(args), 2)
            self.assertFalse(manifest.exists())
            manifest.write_text(original)
            self.assertFalse(fix_all(self.root))
            self.assertEqual(sync(args), 1)
            self.assertEqual(sync(args + ["--accept-change", "raw/changed.md"]), 1)
            self.assertEqual(manifest.read_text(), original)
            self.assertFalse((manifest.parent / "catalog.json").exists())
            accepted = ["--accept-change", "raw/gone.md", "--accept-change", "raw/changed.md"]
            self.assertEqual(sync(args + accepted), 0)
            self.assertEqual(json.loads(manifest.read_text()), {
                "raw/changed.md": sha256(b"edited").hexdigest(),
                "raw/new.md": sha256(b"new").hexdigest(),
            })
            self.assertEqual(sync(args + accepted), 1)
            (raw / "another.md").write_bytes(b"addition")
            self.assertTrue(fix_all(self.root))
            self.assertEqual(json.loads(manifest.read_text())["raw/another.md"], sha256(b"addition").hexdigest())

    def test_fix_derives_navigation_without_overwriting_editorial_content(self) -> None:
        from wiki_markdown import sync_chapter_route

        (self.root / "_meta").mkdir()
        (self.root / "_meta/raw-source-hashes.json").write_text("{}")
        (self.root / "concepts").mkdir()
        page = self.root / "concepts/topic.md"
        page.write_text("---\nstatus: stable\nverified_at: 2025-01-01\n---\n# Page\n\n## Summary\n\n"
                        "Keep this.\n\n章节路由：`Old` · `Detail`\n\n## New\n### Detail\n"
                        "<!--\n## Hidden\n-->\n```md\n## Example\n```\n## Last\n")
        (self.root / "index.md").write_text("[Topics](_meta/topic-index.md)\n")
        topic = self.root / "_meta/topic-index.md"
        example = "```md\n> Last updated: 2000-01-01 | Indexed pages: 42\n```\n"
        topic.write_text("---\nupdated: 2026-01-02\n---\n" + example + "> Last updated: 2025-01-01 | Indexed pages: 8\n"
                         "[Curated](../concepts/topic.md) and [[topic]]\n")
        with patch("sys.stdout", new_callable=io.StringIO):
            self.assertTrue(fix_all(self.root))
        self.assertIn("Keep this.\n\n章节路由：`New` · `Detail` · `Last`\n", page.read_text())
        self.assertIn("verified_at: 2025-01-01", page.read_text())
        self.assertIn(example, topic.read_text())
        self.assertIn("2026-01-02 | Indexed pages: 1\n[Curated]", topic.read_text())
        self.assertEqual(sync_chapter_route(page.read_text()), page.read_text())
        short = "## Summary\n\nIntro\n\n## Body\n"
        self.assertEqual(sync_chapter_route(short), short)
        self.assertIn("章节路由：`Body`", sync_chapter_route(short + "文" * 5300))
        with self.assertRaises(ValueError):
            sync_chapter_route("## Summary\n章节路由：curator note\n## Body\n")
        with self.assertRaises(ValueError):
            sync_chapter_route("## Summary\n章节路由：`Old` <!-- keep note -->\n## Body\n")

    def test_check_all_preserves_health_severity_contract(self) -> None:
        (self.root / "SCHEMA.md").write_text("## Tag Taxonomy\n\n- agent\n", encoding="utf-8")
        for severity in ("P0", "P1", "P2"):
            with self.subTest(severity=severity):
                issues = {key: [] for key in ("P0", "P1", "P2")}
                issues[severity] = [{"code": "test-finding", "path": "concepts/test.md", "message": "Review needed"}]
                with (
                    patch("wiki_maintain.run_unit_tests", return_value=True),
                    patch("wiki_maintain.check_catalog", return_value=True),
                    patch("wiki_maintain.build_health_report", return_value={"issues": issues, "pass": severity == "P2"}),
                    patch("wiki_maintain.build_tag_report", return_value={}),
                    patch("wiki_maintain.build_public_content_report", return_value={
                        "pending_candidates": [{"path": "concepts/test.md"}] if severity != "P2" else [],
                        "reviewed_candidates": [{"path": "concepts/reviewed.md"}],
                    }),
                    patch("wiki_maintain.check_git_diff", return_value=True),
                    patch("sys.stdout", new_callable=io.StringIO) as out,
                    patch("sys.stderr", new_callable=io.StringIO) as err,
                ):
                    self.assertEqual(check_all(self.root), severity == "P2")
                self.assertIn("test-finding", out.getvalue() + err.getvalue())
                self.assertIn("INFO: 1 public-content candidates match the reviewed baseline.", out.getvalue())
                self.assertEqual("public-content candidates need review" in out.getvalue(), severity != "P2")

    def test_invalid_catalog_input_does_not_hide_health_findings(self) -> None:
        (self.root / "SCHEMA.md").write_text("## Tag Taxonomy\n\n- agent\n")
        (self.root / "_meta").mkdir()
        (self.root / "_meta/catalog.json").write_text("{}")
        (self.root / "concepts").mkdir()
        page = self.root / "concepts/example.md"
        page.write_text("---\ntitle: First\ntitle: Second\n---\n# Page\n\n## Relations\n- refines: prose\n")
        with (
            patch("wiki_maintain.run_unit_tests", return_value=True),
            patch("wiki_maintain.check_git_diff", return_value=True),
            patch("sys.stdout", new_callable=io.StringIO),
            patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertFalse(check_all(self.root))
        self.assertIn("invalid_frontmatter_yaml", err.getvalue())
        self.assertIn("invalid_relation_value", err.getvalue())

    def test_check_all_applies_alias_severity_contract(self) -> None:
        (self.root / "SCHEMA.md").write_text("## Tag Taxonomy\n\n- agent\n", encoding="utf-8")
        page = self.root / "concepts" / "example.md"
        page.parent.mkdir()
        for aliases, expected_ok, finding in (
            ("synonym, Ltd.", True, "[P2] alias_split_fragment"),
            ("agent", False, "[P1] alias_collides_with_tag"),
        ):
            with self.subTest(aliases=aliases):
                page.write_text(f"---\nstatus: stable\naliases: [{aliases}]\n---\n", encoding="utf-8")
                with (
                    patch("wiki_maintain.run_unit_tests", return_value=True),
                    patch("wiki_maintain.check_catalog", return_value=True),
                    patch("wiki_maintain.build_health_report", return_value={"issues": {"P0": [], "P1": [], "P2": []}, "pass": True}),
                    patch("wiki_maintain.build_tag_report", return_value={}),
                    patch("wiki_maintain.build_public_content_report", return_value={"violations": [], "pending_candidates": [], "reviewed_candidates": []}),
                    patch("wiki_maintain.check_git_diff", return_value=True),
                    patch("sys.stdout", new_callable=io.StringIO) as out,
                    patch("sys.stderr", new_callable=io.StringIO),
                ):
                    self.assertEqual(check_all(self.root), expected_ok)
                self.assertIn(finding, out.getvalue())

    def test_working_tree_check_covers_staged_whitespace(self) -> None:
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "page.md").write_text("trailing space \n", encoding="utf-8")
        subprocess.run(["git", "add", "page.md"], cwd=self.root, check=True)
        clean = {"issues": {"P0": [], "P1": [], "P2": []}, "pass": True}
        with (
            patch("wiki_maintain.run_unit_tests", return_value=True),
            patch("wiki_maintain.check_catalog", return_value=True),
            patch("wiki_maintain.build_health_report", return_value=clean),
            patch("wiki_maintain.build_tag_report", return_value={}),
            patch("wiki_maintain.scan_vault_aliases", side_effect=OSError("skipped")),
            patch("wiki_maintain.build_public_content_report", return_value={"violations": [], "pending_candidates": [], "reviewed_candidates": []}),
            patch("sys.stdout", new_callable=io.StringIO),
            patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            check_all(self.root)
        self.assertIn("git diff --cached --check", err.getvalue())

    def test_maintenance_modes_are_exclusive(self) -> None:
        script = str(SCRIPT_DIR / "wiki_maintain.py")
        for args in (["--check", "--fix"], ["--fix", "--freshness"], ["--staged", "--check"], ["--snapshot-mode", "--fix"]):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, script, "--root", str(self.root), *args], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("valid with --check" if "--snapshot-mode" in args else "mutually exclusive", result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])  # nothing was written

    def test_status_view_delegates_without_running_other_modes(self) -> None:
        (self.root / "SCHEMA.md").write_text("## Tag Taxonomy\n\n- agent\n", encoding="utf-8")
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        options = ["--root", str(self.root), "--as-of", "2026-11-30", "--days", "7",
                   "--cliff-days", "90", "--cliff-threshold", "4", "--format", "json"]

        def invoke(script: str, *args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, str(SCRIPT_DIR / script), *args], capture_output=True, text=True)

        ctl = invoke("wiki_maintain.py", "--status-view", *options)
        standalone = invoke("wiki_status_projection.py", *options)
        self.assertEqual((ctl.returncode, standalone.returncode), (0, 0), (ctl.stderr, standalone.stderr))
        self.assertEqual(ctl.stdout, standalone.stdout)
        report = json.loads(ctl.stdout)
        self.assertEqual(report["as_of"], "2026-11-30")
        self.assertEqual((report["urgent_horizon_days"], report["cliff_horizon_days"], report["cliff_threshold"]), (7, 90, 4))
        for extra, expected in ((["--fix", *options], "cannot be combined"),
                                (["--root", str(self.root)], "--as-of"),
                                (["--root", str(self.root), "--as-of", "2026-02-30"], "Invalid calendar date")):
            result = invoke("wiki_maintain.py", "--status-view", *extra)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn(expected, result.stderr)
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_freshness_includes_local_claims_without_page_deadline(self) -> None:
        path = self.root / "concepts" / "claims.md"
        path.parent.mkdir()

        def block(due: str) -> str:
            return (
                "> [!volatile]\n> verified_at: 2026-10-01\n"
                f"> review_by: {due}\n> source: docs:test\n>\n> Scoped claim.\n\n"
            )

        path.write_text(
            "---\ntitle: Claims\nvolatility: low\n---\n# Claims\n"
            + block("2026-10-18") + block("2026-10-19")
            + block("2026-11-18") + block("2026-11-19")
            + "```markdown\n" + block("2026-10-18") + "```\n",
            encoding="utf-8",
        )
        with patch("wiki_maintain.datetime") as clock, patch("sys.stdout", new_callable=io.StringIO) as out:
            clock.now.return_value = datetime(2026, 10, 19, tzinfo=timezone.utc)
            items = report_freshness(self.root, days=30, fmt="json")
        self.assertEqual([(i["block"], i["status"], i["days_left"]) for i in items], [
            (1, "expired", -1), (2, "expiring_soon", 0), (3, "expiring_soon", 30),
        ])
        self.assertEqual(json.loads(out.getvalue())["items"], items)
        self.assertTrue(all(i["source"] == "docs:test" for i in items))
        with patch("wiki_maintain.datetime") as clock, patch("sys.stdout", new_callable=io.StringIO) as out:
            clock.now.return_value = datetime(2026, 10, 19, tzinfo=timezone.utc)
            report_freshness(self.root)
        self.assertIn("concepts/claims.md (block 1)", out.getvalue())

    def test_fix_all_structural_invalid_manifest_rejected(self) -> None:
        raw_dir = self.root / "raw"
        raw_dir.mkdir(parents=True)
        (raw_dir / "sample.md").write_text("initial content", encoding="utf-8")

        meta_dir = self.root / "_meta"
        meta_dir.mkdir(parents=True)
        manifest = meta_dir / "raw-source-hashes.json"

        # Test non-dict manifest
        manifest.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
        with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            self.assertFalse(fix_all(self.root))

        # Test invalid hash length
        manifest.write_text(json.dumps({"raw/sample.md": "too-short"}), encoding="utf-8")
        with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            self.assertFalse(fix_all(self.root))

    def test_fix_all_corrupt_manifest_rejected(self) -> None:
        raw_dir = self.root / "raw"
        raw_dir.mkdir(parents=True)
        (raw_dir / "sample.md").write_text("initial content", encoding="utf-8")

        meta_dir = self.root / "_meta"
        meta_dir.mkdir(parents=True)
        manifest = meta_dir / "raw-source-hashes.json"
        manifest.write_text("NOT_VALID_JSON{", encoding="utf-8")

        with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            success = fix_all(self.root)
        self.assertFalse(success)

    def test_runtime_errors_exit_with_code_2(self) -> None:
        script = str(SCRIPT_DIR / "wiki_maintain.py")
        missing = subprocess.run(
            [sys.executable, script, "--root", str(self.root / "nonexistent"), "--check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(missing.returncode, 2)
        self.assertIn("ERROR:", missing.stderr)

        hooks_dir = self.root / ".git" / "hooks"
        hooks_dir.mkdir(parents=True)
        (hooks_dir / "pre-commit").write_text("#!/bin/sh\necho custom hook\n", encoding="utf-8")
        collision = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--install-hooks"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(collision.returncode, 2)
        self.assertIn("ERROR:", collision.stderr)

    def test_freshness_missing_review_by_requires_verified_at(self) -> None:
        concepts = self.root / "concepts"
        concepts.mkdir(parents=True)
        (concepts / "unverified-high.md").write_text(
            "---\ntitle: Unverified\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
            "type: concept\ntags: [agent]\nsources: [docs:test]\nstatus: stable\n"
            "volatility: high\n---\n# Unverified\n",
            encoding="utf-8",
        )
        (concepts / "verified-high.md").write_text(
            "---\ntitle: Verified\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
            "type: concept\ntags: [agent]\nsources: [docs:test]\nstatus: stable\n"
            "volatility: high\nverified_at: 2026-01-01\n---\n# Verified\n",
            encoding="utf-8",
        )
        with patch("sys.stdout", new_callable=io.StringIO):
            items = report_freshness(self.root, days=30)
        self.assertEqual(
            [(it["path"], it["status"]) for it in items],
            [("concepts/verified-high.md", "missing_review_by")],
        )

    def test_freshness_as_of_and_mode_disallowed_flags(self) -> None:
        script = str(SCRIPT_DIR / "wiki_maintain.py")
        concepts = self.root / "concepts"
        concepts.mkdir(parents=True)
        (concepts / "due.md").write_text(
            "---\ntitle: Due\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
            "type: concept\ntags: [agent]\nsources: [docs:test]\nstatus: stable\n"
            "volatility: medium\nreview_by: 2026-06-15\n---\n# Due\n",
            encoding="utf-8",
        )
        res = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--freshness", "--as-of", "2026-06-16", "--format", "json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["today"], "2026-06-16")
        self.assertEqual([(it["path"], it["status"], it["days_left"]) for it in payload["items"]], [
            ("concepts/due.md", "expired", -1),
        ])

        bad_date = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--freshness", "--as-of", "2026-02-30"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(bad_date.returncode, 2)
        self.assertIn("invalid --as-of", bad_date.stderr)

        for args in (
            ["--freshness", "--cliff-days", "60"],
            ["--check", "--format", "json"],
            ["--check", "--as-of", "2026-01-01"],
            ["--fix", "--days", "10"],
            ["--install-hooks", "--format", "json"],
        ):
            with self.subTest(args=args):
                bad = subprocess.run([sys.executable, script, "--root", str(self.root), *args], capture_output=True, text=True)
                self.assertEqual(bad.returncode, 2)
                self.assertIn("cannot be used with", bad.stderr)


if __name__ == "__main__":
    unittest.main()
