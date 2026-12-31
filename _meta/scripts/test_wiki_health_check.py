from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from datetime import date, timezone
from unittest.mock import patch
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("wiki_health_check.py")
SPEC = importlib.util.spec_from_file_location("wiki_health_check", MODULE_PATH)
assert SPEC and SPEC.loader
wiki_health_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wiki_health_check)


class WikiHealthCheckRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        (self.root / "_meta").mkdir()
        (self.root / "SCHEMA.md").write_text(
            "# Wiki Schema\n\n## Tag Taxonomy\n\n- known-tag\n\n"
            "## Page Thresholds\n\nRegistered tags are enforced for formal pages.\n",
            encoding="utf-8",
        )
        (self.root / "index.md").write_text(
            "# Wiki Index\n\nThis fixture index is intentionally long enough to avoid "
            "unrelated tiny-file findings during focused regression checks.\n",
            encoding="utf-8",
        )
        (self.root / "log.md").write_text(
            "# Wiki Log\n\nThis fixture log is intentionally long enough to avoid "
            "unrelated tiny-file findings during focused regression checks.\n",
            encoding="utf-8",
        )
        (self.root / "_meta" / "raw-source-hashes.json").write_text(
            "{}\n", encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def add_formal(
        self,
        name: str,
        *,
        tags: str = "known-tag",
        status: str = "stable",
        review_by: str | None = None,
        body: str | None = None,
    ) -> Path:
        path = self.root / "concepts" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        review_line = f"review_by: {review_by}\n" if review_by else ""
        page_body = body or (
            f"# {name}\n\n## Summary\n\nThis formal fixture contains enough stable explanatory text "
            "to avoid unrelated tiny-file findings while exercising one health rule only. "
            "Baseline links: [[index]] and [[SCHEMA]].\n"
        )
        path.write_text(
            f"---\ntitle: {name}\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
            f"type: concept\ntags: [{tags}]\nsources: [docs:test]\n"
            f"status: {status}\n{review_line}---\n\n{page_body}",
            encoding="utf-8",
        )
        with (self.root / "index.md").open("a", encoding="utf-8") as index:
            index.write(f"- [[{name}]]\n")
        with (self.root / "log.md").open("a", encoding="utf-8") as log:
            log.write(f"\n[[{name}]]\n")
        return path

    def issue_codes(self, severity: str) -> set[str]:
        report = wiki_health_check.build_report(self.root)
        return {item["code"] for item in report["issues"][severity]}

    @staticmethod
    def volatile_block(
        *,
        verified_at: str = "2026-09-09",
        review_by: str = "2026-09-10",
        source: str = "docs:test",
        claim: str = "This claim is verified only for the stated local scope.",
    ) -> str:
        return (
            "> [!volatile]\n"
            f"> verified_at: {verified_at}\n"
            f"> review_by: {review_by}\n"
            f"> source: {source}\n"
            ">\n"
            f"> {claim}\n"
        )

    def test_optional_freshness_and_date_boundaries(self):
        p = self.add_formal("freshness")
        self.add_formal("freshness-owner", body="# Freshness owner\n\n" + "context " * 20 + "[[freshness]]\n")
        original = p.read_text()
        cases = [
            ("", set(), set()),
            ("volatility: high", set(), set()),
            ("volatility: invalid", {"invalid_volatility"}, set()),
            ("volatility:", {"invalid_volatility"}, set()),
            ("verified_at: 2026-02-30", {"malformed_verified_at"}, set()),
            ("verified_at: 20260909", {"malformed_verified_at"}, set()),
            ("verified_at:", {"malformed_verified_at"}, set()),
            ("review_by:", {"malformed_review_by"}, set()),
            ("verified_at: 2026-09-10", {"future_verified_at"}, {"verified_after_updated"}),
            ("verified_at: 2026-09-09", set(), {"verified_after_updated"}),
            ("volatility: high\nverified_at: 2026-01-01", set(), {"missing_review_by"}),
            ("review_by: 2026-09-09", set(), set()),
            ("review_by: 2026-09-08", set(), {"page_due_for_review"}),
            ("volatility: low\nreview_by: bad", {"malformed_review_by"}, set()),
            ("volatility: high\nverified_at: 2026-01-01\nreview_by: 2026-09-10", set(), set()),
        ]
        for metadata, p1, p2 in cases:
            with self.subTest(metadata=metadata):
                p.write_text(original.replace("status: stable\n", "status: stable\n" + metadata + "\n"))
                report = wiki_health_check.build_report(self.root, today=date(2026, 9, 9))
                self.assertEqual({i["code"] for i in report["issues"]["P1"]}, p1)
                self.assertEqual({i["code"] for i in report["issues"]["P2"] if i["path"] == "concepts/freshness.md"}, p2)

    def test_default_today_uses_utc(self) -> None:
        with patch.object(wiki_health_check, "datetime") as clock:
            clock.now.return_value.date.return_value = date(2026, 9, 9)
            wiki_health_check.build_report(self.root)
        clock.now.assert_called_once_with(timezone.utc)

    def test_local_volatile_dates_and_injected_today(self) -> None:
        path = self.add_formal("local-freshness")
        self.add_formal("local-freshness-owner", body="# Owner\n\n" + "context " * 20 + "[[local-freshness]]\n")
        original = path.read_text(encoding="utf-8")
        cases = [
            ("2026-09-09", "2026-09-10", date(2026, 9, 9), set(), set()),
            ("2026-02-30", "2026-09-10", date(2026, 9, 9), {"malformed_volatile_verified_at"}, set()),
            ("2026-09-09", "20260910", date(2026, 9, 9), {"malformed_volatile_review_by"}, set()),
            ("2026-09-10", "2026-09-11", date(2026, 9, 9), {"future_volatile_verified_at"}, set()),
            ("2026-09-09", "2026-09-08", date(2026, 9, 9), {"invalid_volatile_date_range"}, {"volatile_block_due_for_review"}),
            ("2026-09-01", "2026-09-09", date(2026, 9, 9), set(), set()),
            ("2026-09-01", "2026-09-09", date(2026, 9, 10), set(), {"volatile_block_due_for_review"}),
        ]
        for verified_at, review_by, today, expected_p1, expected_p2 in cases:
            with self.subTest(verified_at=verified_at, review_by=review_by, today=today):
                path.write_text(original + "\n" + self.volatile_block(verified_at=verified_at, review_by=review_by), encoding="utf-8")
                report = wiki_health_check.build_report(self.root, today=today)
                self.assertEqual(
                    {item["code"] for item in report["issues"]["P1"] if item["path"] == "concepts/local-freshness.md"},
                    expected_p1,
                )
                self.assertEqual(
                    {item["code"] for item in report["issues"]["P2"] if item["path"] == "concepts/local-freshness.md"},
                    expected_p2,
                )

    def test_local_volatile_source_must_be_declared(self) -> None:
        body = "# Local source\n\n## Summary\n\n" + "context " * 20 + "\n\n" + self.volatile_block(source="docs:missing")
        self.add_formal("local-source", body=body)
        report = wiki_health_check.build_report(self.root, today=date(2026, 9, 9))
        issues = [item for item in report["issues"]["P1"] if item["path"] == "concepts/local-source.md"]
        self.assertEqual([item["code"] for item in issues], ["volatile_source_not_declared"])
        self.assertEqual(issues[0]["block"], 1)

    def test_multiple_volatile_blocks_are_independent_and_code_examples_are_ignored(self) -> None:
        code_example = (
            "```markdown\n"
            "> [!volatile]\n"
            "> verified_at: not-a-date\n"
            "> review_by: also-not-a-date\n"
            "> source: docs:missing\n"
            ">\n"
            "> This is only a template.\n"
            "```\n"
        )
        body = (
            "# Multiple local claims\n\n## Summary\n\n"
            + "context " * 20
            + " [[index]] [[SCHEMA]]\n\n"
            + self.volatile_block()
            + "\n"
            + self.volatile_block(verified_at="2026-09-01", review_by="2026-09-08", source="docs:missing")
            + "\n"
            + code_example
        )
        self.add_formal("multiple-local-claims", body=body)
        self.add_formal("multiple-local-claims-owner", body="# Owner\n\n" + "context " * 20 + "[[multiple-local-claims]]\n")
        report = wiki_health_check.build_report(self.root, today=date(2026, 9, 9))
        p1 = [item for item in report["issues"]["P1"] if item["path"] == "concepts/multiple-local-claims.md"]
        p2 = [item for item in report["issues"]["P2"] if item["path"] == "concepts/multiple-local-claims.md"]
        self.assertEqual([(item["code"], item["block"]) for item in p1], [("volatile_source_not_declared", 2)])
        self.assertEqual([(item["code"], item["block"]) for item in p2], [("volatile_block_due_for_review", 2)])

    def test_quoted_volatile_text_is_not_treated_as_a_callout(self) -> None:
        body = (
            "# Quoted prose\n\n## Summary\n\n"
            + "context " * 20
            + "\n\n> This quote discusses [!volatile] syntax but is not a callout.\n"
        )
        self.add_formal("quoted-volatile-prose", body=body)
        report = wiki_health_check.build_report(self.root, today=date(2026, 9, 9))
        self.assertNotIn(
            "unsupported_volatile_block",
            {item["code"] for item in report["issues"]["P1"]},
        )

    def test_unsupported_volatile_block_format_is_reported(self) -> None:
        body = (
            "# Unsupported local claim\n\n## Summary\n\n"
            + "context " * 20
            + "\n\n> [!volatile] custom title\n"
            + "> verified_at: 2026-09-09\n"
            + "> review_by: 2026-09-10\n"
            + "> unsupported: value\n"
            + "> Claim without the required separator.\n"
        )
        self.add_formal("unsupported-local-claim", body=body)
        report = wiki_health_check.build_report(self.root, today=date(2026, 9, 9))
        issues = [item for item in report["issues"]["P1"] if item["path"] == "concepts/unsupported-local-claim.md"]
        self.assertEqual([item["code"] for item in issues], ["unsupported_volatile_block"])
        self.assertEqual(issues[0]["block"], 1)

    def test_multiline_sources_read_all_items(self):
        p = self.add_formal("block-sources")
        p.write_text(p.read_text().replace("sources: [docs:test]", "sources:\n  - docs:test\n  - /tmp/transient"))
        self.assertIn("tmp_source", self.issue_codes("P2"))

    def test_reports_broken_wikilink(self) -> None:
        self.add_formal("broken-link", body="# Broken link\n\n" + "context " * 20 + "[[missing-page]]\n")
        self.assertIn("broken_wikilink", self.issue_codes("P0"))

    def test_reports_missing_summary(self) -> None:
        self.add_formal("missing-summary", body="# Missing summary\n\n" + "context " * 20 + "\n")
        self.assertIn("missing_summary", self.issue_codes("P2"))

    def test_checks_markdown_slugs_and_wikilink_heading_names(self) -> None:
        self.add_formal("anchor-target", body=(
            "# Target\n\n## 中文：\n\n## Use `Code` & **Tools**\n\n"
            "## Use `Code` & **Tools**\n\nSetext title\n------------\n\n"
            "```md\n## Not a heading\n```\n<!--\n## Hidden\n-->\n"
        ))
        self.add_formal("anchor-links", body=(
            "# Source\n\n"
            "[encoded](anchor-target.md#%E4%B8%AD%E6%96%87) "
            "[duplicate](<anchor-target.md#use-code--tools-1> \"Heading title\") "
            "[setext](anchor-target.md#setext-title) "
            "[[anchor-target#Use Code & Tools|alias]] [self](#source) "
            "[[anchor-target#^example-block]] [text](#\u003a~:text=Source)\n\n"
            "[missing](#no-such-heading) [[anchor-target#Hidden]] "
            "[fenced](anchor-target.md#not-a-heading)\n"
            "<!-- [commented out](#absent) -->\n"
        ))
        report = wiki_health_check.build_report(self.root)
        self.assertEqual(
            [item["target"] for item in report["issues"]["P1"] if item["code"] == "broken_heading_anchor"],
            ["anchor-target#Hidden", "#no-such-heading", "anchor-target.md#not-a-heading"],
        )

    def test_missing_index_heading_is_p0(self) -> None:
        self.add_formal("anchor-target")
        (self.root / "index.md").write_text("# Index\n\n[Stale entry](concepts/anchor-target.md#renamed)\n")
        self.assertIn("broken_heading_anchor", self.issue_codes("P0"))

    def test_reports_broken_relative_markdown_link(self) -> None:
        self.add_formal("broken-markdown", body="# Broken markdown\n\n" + "context " * 20 + "[missing](missing.md)\n")
        self.assertIn("broken_markdown_link", self.issue_codes("P1"))

    def test_markdown_index_links_cover_pages_and_inbound(self) -> None:
        self.add_formal("standard-link")
        index = self.root / "index.md"
        index.write_text(index.read_text().replace("[[standard-link]]", "[Standard link](concepts/standard-link.md#summary)"))
        report = wiki_health_check.build_report(self.root)
        self.assertNotIn("unexpected_unindexed_formal_page", {i["code"] for i in report["issues"]["P1"]})
        self.assertIn("index_only_inbound", {i["code"] for i in report["issues"]["P2"]})
        self.add_formal("reader", body="# Reader\n\n## Summary\n" + "context " * 20 + "[Standard link](standard-link.md)")
        report = wiki_health_check.build_report(self.root)
        self.assertFalse(any(i["path"] == "concepts/standard-link.md" and i["code"] in {"index_only_inbound", "orphan_formal_page"} for i in report["issues"]["P2"]))

    def test_markdown_index_does_not_count_examples_or_external_links(self) -> None:
        self.add_formal("unindexed")
        index = self.root / "index.md"
        index.write_text("# Index\n[External](https://example.org/concepts/unindexed.md)\n```markdown\n[Example](concepts/unindexed.md)\n```\n")
        self.assertIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))

    def test_broken_markdown_index_target_is_p0(self) -> None:
        index = self.root / "index.md"
        index.write_text(index.read_text() + "\n[Missing page](concepts/missing.md)\n")
        self.assertIn("broken_index_target", self.issue_codes("P0"))

    def test_secondary_index_requires_reachable_entry_and_checks_links(self) -> None:
        self.add_formal("secondary")
        index = self.root / "index.md"
        index.write_text("# Index\n")
        topic = self.root / "_meta/topic-index.md"
        topic.write_text("# Topics\n[Page](../concepts/secondary.md)\n")
        self.assertIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
        index.write_text("# Index\n<!-- [Topics](_meta/topic-index.md) -->\n")
        self.assertIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
        index.write_text("# Index\n[Topics](_meta/topic-index.md)\n")
        self.assertNotIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
        self.assertIn("index_only_inbound", self.issue_codes("P2"))
        topic.write_text("# Topics\n<!-- [Page](../concepts/secondary.md) -->\n")
        self.assertIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
        topic.write_text("# Topics\n[Page](../concepts/secondary.md)\n")
        topic.write_text(topic.read_text() + "[Missing](../concepts/missing.md)\n")
        self.assertIn("broken_index_target", self.issue_codes("P0"))

    def test_secondary_index_accepts_relative_prefix_and_wikilinks(self) -> None:
        self.add_formal("secondary")
        (self.root / "_meta/topic-index.md").write_text("# Topics\n[Page](../concepts/secondary.md)\n")
        for link in ("[Topics](./_meta/topic-index.md#concepts)", "[[topic-index]]", "[[_meta/topic-index.md|Topics]]"):
            with self.subTest(link=link):
                (self.root / "index.md").write_text("# Index\n" + link + "\n")
                self.assertNotIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
                (self.root / "index.md").write_text("# Index\n<!-- " + link + " -->\n")
                self.assertIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))

    def test_reports_index_only_inbound(self) -> None:
        self.add_formal("index-only")
        log = self.root / "log.md"
        log.write_text(log.read_text(encoding="utf-8").replace("\n[[index-only]]\n", "\n"), encoding="utf-8")
        self.assertIn("index_only_inbound", self.issue_codes("P2"))

    def test_reports_orphan_formal_page(self) -> None:
        self.add_formal("orphan")
        (self.root / "index.md").write_text(
            (self.root / "index.md").read_text(encoding="utf-8").replace("- [[orphan]]\n", ""),
            encoding="utf-8",
        )
        (self.root / "log.md").write_text(
            (self.root / "log.md").read_text(encoding="utf-8").replace("\n[[orphan]]\n", "\n"),
            encoding="utf-8",
        )
        self.assertIn("orphan_formal_page", self.issue_codes("P2"))

    def test_resolves_symlinked_root(self) -> None:
        self.add_formal("symlink-root")
        with tempfile.TemporaryDirectory() as alias_dir:
            alias = Path(alias_dir) / "wiki"
            alias.symlink_to(self.root, target_is_directory=True)
            report = wiki_health_check.build_report(alias)
        self.assertNotIn("orphan_formal_page", {item["code"] for item in report["issues"]["P2"]})
        self.assertTrue(report["pass"])

    def test_reports_log_out_of_order(self) -> None:
        log = self.root / "log.md"
        log.write_text(
            log.read_text(encoding="utf-8")
            + "\n## [2026-01-02] newer\n\n## [2026-01-03] older\n",
            encoding="utf-8",
        )
        self.assertIn("log_out_of_order", self.issue_codes("P1"))

    def test_checks_nested_list_links_but_ignores_indented_code(self) -> None:
        self.add_formal(
            "nested-link",
            body="# Nested link\n\n" + "context " * 20 + "\n\n- parent\n    - [[missing-nested-page]]\n",
        )
        self.add_formal(
            "code-example",
            body="# Code example\n\n" + "context " * 20 + "\n\n    [[missing-code-example]]\n",
        )
        report = wiki_health_check.build_report(self.root)
        targets = {item.get("target") for item in report["issues"]["P0"]}
        self.assertIn("missing-nested-page", targets)
        self.assertNotIn("missing-code-example", targets)

    def test_reports_unregistered_tag(self) -> None:
        self.add_formal("unknown-tag", tags="not-registered")
        self.assertIn("unregistered_tag", self.issue_codes("P1"))

    def test_reports_raw_source_drift(self) -> None:
        raw = self.root / "raw" / "articles" / "source.md"
        raw.parent.mkdir(parents=True)
        raw.write_text("captured source text\n", encoding="utf-8")
        (self.root / "log.md").write_text(
            (self.root / "log.md").read_text(encoding="utf-8")
            + "\nReferenced source: raw/articles/source.md\n",
            encoding="utf-8",
        )
        manifest = {"raw/articles/source.md": hashlib.sha256(b"different\n").hexdigest()}
        (self.root / "_meta" / "raw-source-hashes.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
        self.assertIn("raw_source_drift", self.issue_codes("P1"))

    def test_reports_binary_raw_source_drift(self) -> None:
        raw = self.root / "raw" / "attachments" / "source.bin"
        raw.parent.mkdir(parents=True)
        raw.write_bytes(b"current bytes\x00")
        manifest = {"raw/attachments/source.bin": hashlib.sha256(b"different bytes\x00").hexdigest()}
        (self.root / "_meta" / "raw-source-hashes.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
        self.assertIn("raw_source_drift", self.issue_codes("P1"))

    def test_reports_malformed_review_by(self) -> None:
        self.add_formal("bad-review-date", review_by="soon")
        self.assertIn("malformed_review_by", self.issue_codes("P1"))

    def test_reports_missing_required_frontmatter_field(self) -> None:
        path = self.add_formal("missing-title")
        path.write_text(
            path.read_text(encoding="utf-8").replace("title: missing-title\n", ""),
            encoding="utf-8",
        )
        self.assertIn("missing_frontmatter_field", self.issue_codes("P1"))

    def test_duplicate_status_rejected_by_health_and_consumers(self) -> None:
        from wiki_catalog import build_catalog
        from wiki_status_projection import parse_formal_snapshot
        from wiki_reverse_lookup import lookup

        p = self.add_formal("two-states")
        p.write_text(p.read_text().replace("status: stable", "status: stable\nstatus: closed"))
        self.assertIn("invalid_frontmatter_yaml", self.issue_codes("P1"))
        with self.assertRaisesRegex(ValueError, "duplicate frontmatter key"):
            build_catalog(self.root)
        with self.assertRaisesRegex(ValueError, "duplicate frontmatter key"):
            parse_formal_snapshot(p.name, p.read_text())
        with self.assertRaisesRegex(ValueError, "duplicate frontmatter key"):
            lookup(self.root, source="docs:test")

    def test_reports_invalid_formal_status(self) -> None:
        self.add_formal("invalid-status", status="current-as-of-2026-01-01")
        self.assertIn("invalid_formal_status", self.issue_codes("P1"))

    def test_reports_retired_formal_type(self) -> None:
        path = self.add_formal("retired-type")
        path.write_text(path.read_text(encoding="utf-8").replace("type: concept", "type: plan"), encoding="utf-8")
        self.assertIn("invalid_formal_type", self.issue_codes("P1"))

    def test_allows_closed_query_outside_main_index(self) -> None:
        path = self.add_formal("closed-record", status="closed")
        query = self.root / "queries" / path.name
        query.parent.mkdir()
        path.rename(query)
        index = self.root / "index.md"
        index.write_text(
            index.read_text(encoding="utf-8").replace("- [[closed-record]]\n", ""),
            encoding="utf-8",
        )
        self.assertNotIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))

    def test_reports_near_duplicate_pages(self) -> None:
        body = "# Shared subject\n\n" + "重复知识治理内容用于检测重新摄取。" * 20 + "\n"
        self.add_formal("duplicate-one", body=body)
        self.add_formal("duplicate-two", body=body)
        self.assertIn("near_duplicate_pages", self.issue_codes("P2"))

    def test_reports_non_public_review_artifact(self) -> None:
        rev_dir = self.root / "_meta" / "reviews"
        rev_dir.mkdir(parents=True)
        (rev_dir / "sample.exit").write_text("0", encoding="utf-8")
        self.assertIn("non_public_task_artifact", self.issue_codes("P1"))

    def test_reports_unregistered_relation_key(self) -> None:
        body = "# Relation page\n\n" + "context " * 20 + "\n\n## Relations\n\n- invalid_key: [[duplicate-one]]\n"
        self.add_formal("bad-relation", body=body)
        self.assertIn("unregistered_relation_key", self.issue_codes("P1"))

    def test_reports_invalid_relation_format(self) -> None:
        body = "# Format page\n\n" + "context " * 20 + "\n\n## Relations\n\nfree text without dash\n"
        self.add_formal("bad-format", body=body)
        self.assertIn("invalid_relation_format", self.issue_codes("P1"))

    def test_reports_nested_non_public_review_artifact(self) -> None:
        nested_dir = self.root / "_meta" / "reviews" / "subdir" / "deep"
        nested_dir.mkdir(parents=True)
        (nested_dir / "nested.md").write_text("review transcript", encoding="utf-8")
        self.assertIn("non_public_task_artifact", self.issue_codes("P1"))

    def test_reports_invalid_relation_value(self) -> None:
        body = "# Value page\n\n" + "context " * 20 + "\n\n## Relations\n\n- related: arbitrary non-link text\n"
        self.add_formal("bad-value", body=body)
        self.assertIn("invalid_relation_value", self.issue_codes("P1"))

    def test_relation_keys_are_unique_and_targets_are_single_formal_pages(self) -> None:
        self.add_formal("target")
        (self.root / "queries").mkdir()
        (self.root / "queries" / "target.md").write_text((self.root / "concepts/target.md").read_text())
        body = "# Relation targets\n\n" + "context " * 20 + "\n\n## Relations\n\n- related: [[{}]]\n"
        page = self.add_formal("relating", body=body.format("concepts/target"))
        self.assertFalse({"duplicate_relation_key", "invalid_relation_target"} & self.issue_codes("P2"))
        for target in ("index", "_meta/raw-source-hashes.json", "target"):  # non-formal, non-formal, ambiguous
            with self.subTest(target=target):
                page.write_text(page.read_text().split("## Relations")[0] + f"## Relations\n\n- related: [[{target}]]\n")
                self.assertIn("invalid_relation_target", self.issue_codes("P2"))
        page.write_text(page.read_text().split("## Relations")[0]
                        + "## Relations\n\n- related: [[concepts/target]]\n- related: [[queries/target]]\n")
        codes = self.issue_codes("P2")
        self.assertIn("duplicate_relation_key", codes)
        self.assertNotIn("invalid_relation_target", codes)

    def test_unterminated_frontmatter_is_p1(self) -> None:
        path = self.add_formal("unterminated")
        path.write_text(path.read_text().replace("---\n\n# unterminated", "\n# unterminated", 1))
        self.assertIn("unterminated_frontmatter", self.issue_codes("P1"))

    def test_missing_raw_and_source_targets_are_p1(self) -> None:
        manifest = self.root / "_meta" / "raw-source-hashes.json"
        manifest.write_text(json.dumps({"raw/articles/gone.md": "0" * 64}))
        self.assertIn("missing_raw_source", self.issue_codes("P1"))
        manifest.write_text("{}\n")
        (self.root / "raw" / "articles").mkdir(parents=True)
        (self.root / "raw" / "example,one.md").write_text("# Raw capture\n")
        path = self.add_formal("cites-gone")
        original = path.read_text()
        for sources, expected in (
            ("[raw/articles/gone.md]", True),
            ('["concepts/gone.md#summary"]', True),
            ('["concepts/cites-gone.md#summary"]', False),
            ("[repository:0123abc:raw/articles/gone.md]", False),  # retired evidence by commit
            ('["raw/example,one.md"]', False),  # quoted comma stays one existing path
            ('\n  - "raw/example,one.md"', False),  # block list, same parser as reverse lookup
            ("[raw/articles/]", False),  # an existing directory is still an accepted reference
        ):
            with self.subTest(sources=sources):
                path.write_text(original.replace("sources: [docs:test]", f"sources: {sources}"))
                self.assertEqual("missing_source_target" in self.issue_codes("P1"), expected)
        path.write_text(original.replace("sources: [docs:test]", "sources: [docs:a, {docs:b}]"))
        self.assertIn("invalid_sources", self.issue_codes("P1"))

    def test_only_root_runtime_state_is_excluded_from_wiki_content(self) -> None:
        state = self.root / ".wiki-state" / "demo.md"
        state.parent.mkdir()
        state.write_text("---\ntitle: demo\n---\n[[missing-from-state]]\n")
        report = wiki_health_check.build_report(self.root)
        self.assertEqual(report["counts"]["live_markdown"], 3)
        self.assertTrue(report["pass"], report["issues"])
        # Other hidden directories keep their public-content governance.
        public = self.root / ".github" / "notes.md"
        public.parent.mkdir()
        public.write_text("[[missing-from-public]]\n")
        self.assertIn("broken_wikilink", self.issue_codes("P0"))
        for directory in (".git", ".pytest_cache", ".wiki-state", "concepts/.git"):
            self.assertFalse(wiki_health_check.is_live_file(self.root, self.root / directory))

    def test_topic_directory_is_the_coverage_list_when_linked(self) -> None:
        self.add_formal("entry-only")
        index = self.root / "index.md"
        topic = self.root / "_meta" / "topic-index.md"
        topic.write_text("# Topics\n\nFull formal page list.\n")
        index.write_text(index.read_text() + "[Topics](_meta/topic-index.md)\n")
        self.assertIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
        topic.write_text(topic.read_text() + "- [Entry only](../concepts/entry-only.md)\n")
        self.assertNotIn("unexpected_unindexed_formal_page", self.issue_codes("P1"))
        topic.write_text(
            "# Topics\n\n> Last updated: 2026-01-01 | Indexed pages: 2\n\n"
            "- [Entry only](../concepts/entry-only.md)\n"
        )
        self.assertIn("topic_index_count_mismatch", self.issue_codes("P1"))
        topic.write_text(topic.read_text().replace("Indexed pages: 2", "Indexed pages: 1"))
        self.assertNotIn("topic_index_count_mismatch", self.issue_codes("P1"))

    def test_yaml_dates_type_directory_filename_and_entities_sources(self) -> None:
        (self.root / "entities").mkdir()
        entity = self.root / "entities" / "valid-entity.md"
        entity.write_text(
            '---\ntitle: "Valid: Entity"\ncreated: "2026-01-01"\nupdated: \'2026-01-02\'\n'
            "type: entity\ntags: [known-tag]\nsources: [docs:test]\nstatus: stable\n---\n\n"
            "# Entity\n\n## Summary\n\n" + "context " * 20 + " [[index]] [[SCHEMA]]\n",
            encoding="utf-8",
        )
        peer = self.add_formal("cites-entity")
        peer.write_text(
            peer.read_text(encoding="utf-8")
            .replace("sources: [docs:test]", "sources: [entities/valid-entity.md]")
            .replace("[[SCHEMA]]", "[[valid-entity]]"),
            encoding="utf-8",
        )
        with (self.root / "index.md").open("a", encoding="utf-8") as idx:
            idx.write("- [[valid-entity]]\n")
        self.assertTrue(wiki_health_check.build_report(self.root)["pass"])

        # Missing entities/ source target is P1 missing_source_target (not P2 unexpected_source_form)
        peer_orig = peer.read_text(encoding="utf-8")
        peer.write_text(peer_orig.replace("entities/valid-entity.md", "entities/missing.md"), encoding="utf-8")
        self.assertIn("missing_source_target", self.issue_codes("P1"))
        self.assertNotIn("unexpected_source_form", self.issue_codes("P2"))
        peer.write_text(peer_orig, encoding="utf-8")

        # Unquoted colon in plain YAML scalar, empty title, bad dates, and type/directory mismatch
        bad = self.add_formal("bad-meta")
        bad.write_text(
            "---\ntitle: Unquoted: Colon\ncreated: 2026-02-30\nupdated: not-a-date\n"
            "type: query\ntags: [known-tag]\nsources: [docs:test]\nstatus: stable\n---\n\n"
            "# Bad\n\n## Summary\n\n" + "context " * 20 + " [[index]] [[SCHEMA]]\n",
            encoding="utf-8",
        )
        p1 = self.issue_codes("P1")
        self.assertTrue(
            {"invalid_frontmatter_yaml", "malformed_created", "malformed_updated", "formal_type_directory_mismatch"} <= p1
        )
        bad.write_text(bad.read_text(encoding="utf-8").replace("title: Unquoted: Colon", "title:"), encoding="utf-8")
        self.assertIn("missing_frontmatter_field", self.issue_codes("P1"))

        # Uppercase or non-kebab formal filename
        bad_name = self.root / "concepts" / "Bad_Name.md"
        bad.rename(bad_name)
        self.assertIn("invalid_formal_filename", self.issue_codes("P1"))

    def test_wikilink_density_backticked_links_related_sync_and_raw_assets(self) -> None:
        peer = self.add_formal("peer-target")
        sparse = self.add_formal(
            "sparse-links",
            body=(
                "# Sparse\n\n## Summary\n\n"
                + "context " * 20
                + " A backticked formal link `[[peer-target]]` "
                "and a literal placeholder `[[page-name]]`.\n\n"
                "## Related\n\n- [[peer-target]]\n\n"
                "## Relations\n\n- related: []\n"
            ),
        )
        peer.write_text(peer.read_text(encoding="utf-8") + "\n[[sparse-links]]\n", encoding="utf-8")
        p2 = {
            item["code"]
            for item in wiki_health_check.build_report(self.root)["issues"]["P2"]
            if item["path"] == "concepts/sparse-links.md"
        }
        self.assertEqual(
            p2,
            {"insufficient_wikilinks", "backticked_formal_wikilink", "related_missing_from_relations"},
        )

        # Adding peer-target to ## Relations and unwrapping prose link clears all three P2 findings
        fm_prefix = sparse.read_text(encoding="utf-8").split("# Sparse", 1)[0]
        sparse.write_text(
            fm_prefix
            + "# Sparse\n\n## Summary\n\n"
            + "context " * 20
            + " Two real links [[index]] and [[peer-target]], plus placeholder `[[page-name]]`.\n\n"
            "## Related\n\n- [[peer-target]]\n\n"
            "## Relations\n\n- related: [[peer-target]]\n",
            encoding="utf-8",
        )
        p2_after = {
            item["code"]
            for item in wiki_health_check.build_report(self.root)["issues"]["P2"]
            if item["path"] == "concepts/sparse-links.md"
        }
        self.assertEqual(p2_after, set())

        # log.md alone does not satisfy active raw reference; raw/assets/* is also checked
        asset = self.root / "raw" / "assets" / "chart.png"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"\x89PNG\r\n")
        (self.root / "_meta" / "raw-source-hashes.json").write_text(
            json.dumps({"raw/assets/chart.png": hashlib.sha256(b"\x89PNG\r\n").hexdigest()}),
            encoding="utf-8",
        )
        with (self.root / "log.md").open("a", encoding="utf-8") as log_f:
            log_f.write("\nHistorical mention: raw/assets/chart.png\n")
        self.assertIn("unreferenced_raw_source", self.issue_codes("P1"))
        peer.write_text(
            peer.read_text(encoding="utf-8").replace("sources: [docs:test]", "sources: [raw/assets/chart.png]"),
            encoding="utf-8",
        )
        self.assertNotIn("unreferenced_raw_source", self.issue_codes("P1"))

    def test_frontmatter_comments_in_block_and_inline_lists(self) -> None:
        from wiki_catalog import build_catalog
        from wiki_markdown import frontmatter_value, parse_inline_list, parse_sources, validate_frontmatter_yaml

        block_page = self.add_formal("commented-block")
        block_fm = (
            "title: Commented Block\n"
            "created: 2026-01-01\n"
            "updated: 2026-01-01\n"
            "type: concept\n"
            "tags:\n"
            "  # tag comment\n"
            "  - known-tag\n"
            "sources:\n"
            "  # source comment\n"
            "  - docs:test\n"
            "status: stable\n"
        )
        self.assertEqual(validate_frontmatter_yaml(block_fm), [])
        self.assertEqual(parse_inline_list(frontmatter_value(block_fm, "tags") or ""), ["known-tag"])
        self.assertEqual(parse_sources(block_fm), ["docs:test"])
        block_page.write_text(f"---\n{block_fm}---\n\n# Commented Block\n\n## Summary\n\n" + "context " * 20 + " [[index]] [[SCHEMA]]\n", encoding="utf-8")

        inline_page = self.add_formal("commented-inline")
        inline_fm = (
            "title: Commented Inline # title comment\n"
            "created: 2026-01-01\n"
            "updated: 2026-01-01\n"
            "type: concept\n"
            "tags: [known-tag] # trailing comment\n"
            "sources: [docs:test] # trailing comment\n"
            "status: stable\n"
        )
        self.assertEqual(validate_frontmatter_yaml(inline_fm), [])
        self.assertEqual(frontmatter_value(inline_fm, "title"), "Commented Inline")
        self.assertEqual(parse_inline_list(frontmatter_value(inline_fm, "tags") or ""), ["known-tag"])
        self.assertEqual(parse_sources(inline_fm), ["docs:test"])
        inline_page.write_text(f"---\n{inline_fm}---\n\n# Commented Inline\n\n## Summary\n\n" + "context " * 20 + " [[index]] [[SCHEMA]]\n", encoding="utf-8")

        report = wiki_health_check.build_report(self.root)
        self.assertTrue(report["pass"], report["issues"]["P1"])
        cat = {p["path"]: p for p in build_catalog(self.root)["pages"]}
        self.assertEqual(cat["concepts/commented-block.md"]["tags"], ["known-tag"])
        self.assertEqual(cat["concepts/commented-inline.md"]["tags"], ["known-tag"])

    def test_unreferenced_raw_source_ignores_bare_stem_substring(self) -> None:
        raw = self.root / "raw" / "articles" / "sub" / "index.md"
        raw.parent.mkdir(parents=True)
        raw.write_text("# Captured sub index\n", encoding="utf-8")
        (self.root / "_meta" / "raw-source-hashes.json").write_text(
            json.dumps({"raw/articles/sub/index.md": hashlib.sha256(raw.read_bytes()).hexdigest()}),
            encoding="utf-8",
        )
        page = self.add_formal(
            "mentions-index",
            body="# Mentions index\n\n## Summary\n\n" + "context " * 20 + " See [[index]] and [[SCHEMA]].\n",
        )
        self.assertIn("unreferenced_raw_source", self.issue_codes("P1"))

        original = page.read_text(encoding="utf-8")
        for updated in (
            original.replace("sources: [docs:test]", "sources: [raw/articles/sub/index.md]"),
            original + "\n[[raw/articles/sub/index]]\n",
            original + "\n[src](../raw/articles/sub/index.md)\n",
        ):
            with self.subTest(updated=updated[-40:]):
                page.write_text(updated, encoding="utf-8")
                self.assertNotIn("unreferenced_raw_source", self.issue_codes("P1"))

    def test_duplicate_tag_and_no_redundant_missing_sources(self) -> None:
        page = self.add_formal("dup-tags", tags="known-tag, known-tag")
        report = wiki_health_check.build_report(self.root)
        p2 = [item for item in report["issues"]["P2"] if item["path"] == "concepts/dup-tags.md"]
        self.assertEqual([(item["code"], item.get("tag")) for item in p2 if item["code"] == "duplicate_tag_in_page"], [
            ("duplicate_tag_in_page", "known-tag"),
        ])

        page.write_text(page.read_text(encoding="utf-8").replace("sources: [docs:test]\n", ""), encoding="utf-8")
        report_no_src = wiki_health_check.build_report(self.root)
        p1_fields = [item.get("field") for item in report_no_src["issues"]["P1"] if item["code"] == "missing_frontmatter_field"]
        p2_codes = [item["code"] for item in report_no_src["issues"]["P2"] if item["path"] == "concepts/dup-tags.md"]
        self.assertIn("sources", p1_fields)
        self.assertNotIn("missing_sources", p2_codes)

    def test_pycache_skipped_while_hidden_github_stays_in_scope(self) -> None:
        from wiki_root import iter_markdown_files

        pycache = self.root / "__pycache__" / "cache.md"
        pycache.parent.mkdir()
        pycache.write_text("[[missing-in-pycache]]\n", encoding="utf-8")
        github = self.root / ".github" / "notes.md"
        github.parent.mkdir()
        github.write_text("[[missing-in-github]]\n", encoding="utf-8")

        md_rels = {p.relative_to(self.root).as_posix() for p in iter_markdown_files(self.root)}
        self.assertNotIn("__pycache__/cache.md", md_rels)
        self.assertIn(".github/notes.md", md_rels)
        self.assertFalse(wiki_health_check.is_live_file(self.root, pycache))
        self.assertTrue(wiki_health_check.is_live_file(self.root, github))


class WikilinkResolverTests(unittest.TestCase):
    def test_stem_and_path_resolution_contract(self) -> None:
        links = wiki_health_check.WikilinkResolver([
            "concepts/a.md", "queries/a.md", "concepts/b.md", "concepts/sub/c.md",
            "sub/c.md", "raw/file.pdf",
        ])
        src = "concepts/b.md"
        cases = {
            "b|label": (["concepts/b.md"], "concepts/b.md"),
            "#heading": ([src], src),
            "a": (["concepts/a.md", "queries/a.md"], None),  # exists, but ambiguous
            "missing": ([], None),
            "sub/c": (["sub/c.md", "concepts/sub/c.md"], "sub/c.md"),  # root first
            "./sub/c.md#x": (["concepts/sub/c.md"], "concepts/sub/c.md"),
            "../queries/a": (["queries/a.md"], "queries/a.md"),
            "raw/file.pdf": (["raw/file.pdf"], "raw/file.pdf"),
            "../../outside": ([], None),
        }
        for link, (candidates, resolved) in cases.items():
            with self.subTest(link=link):
                self.assertEqual(links.candidates(src, link), candidates)
                self.assertEqual(links.resolve(src, link), resolved)


if __name__ == "__main__":
    unittest.main()
