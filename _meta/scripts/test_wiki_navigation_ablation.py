import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import wiki_navigation_ablation
from wiki_navigation_ablation import progressive_costs


class ProgressiveReadTest(unittest.TestCase):
    def test_titles_choose_window_and_locator_bytes_are_billed(self):
        # The body under "Other" would dominate a full-section keyword search.
        lines = (
            ["首屏\n"] * 60
            + ["## Other\n"]
            + ["needle " * 70 + "\n"] * 45
            + ["## Needle\n"]
            + ["正文\n"] * 49
            + ["> [!volatile]\n", "期限\n"]
        )
        size = len("".join(lines).encode())
        visible = []

        def score(heading):
            visible.append(heading)
            return int("needle" in heading.lower())

        lead = len("".join(lines[:60]).encode())
        locator = len("L61: ## Other\nL107: ## Needle\nL157: > [!volatile]\n".encode())
        self.assertEqual(progressive_costs(lines, size, score, False), [lead])
        self.assertEqual(
            progressive_costs(lines, size, score, True),
            [
                lead,
                locator,
                len("".join(lines[106:146]).encode()),
                len("".join(lines[154:]).encode()),
            ],
        )
        self.assertEqual(visible, ["## Other\n", "## Needle\n"])

    def test_root_resolution_order_and_cli_error_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_root = Path(tmp) / "env-wiki"
            explicit_root = Path(tmp) / "explicit-wiki"
            env_root.mkdir()
            explicit_root.mkdir()
            captured: list[Path] = []

            with (
                patch.dict(os.environ, {"OBSIDIAN_VAULT_PATH": str(env_root)}, clear=False),
                patch.object(wiki_navigation_ablation, "run_ablation", side_effect=captured.append),
            ):
                self.assertEqual(wiki_navigation_ablation.main([]), 0)
                self.assertEqual(wiki_navigation_ablation.main(["--root", str(explicit_root)]), 0)

            self.assertEqual(captured, [env_root.resolve(), explicit_root.resolve()])

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = wiki_navigation_ablation.main(["--root", str(Path(tmp) / "missing")])
            self.assertEqual(rc, 2)
            self.assertIn("ERROR:", err.getvalue())


class StructuredInputAndResolverTest(unittest.TestCase):
    def _build_synthetic_wiki(self, root: Path, *, bad_gold: bool = False) -> None:
        (root / "_meta").mkdir(parents=True)
        (root / "concepts").mkdir(parents=True)
        (root / "queries").mkdir(parents=True)

        pages = [
            {
                "path": "concepts/shared.md",
                "type": "concept",
                "title": "Concept Shared",
                "description": "Concept alpha token",
                "aliases": [],
                "tags": ["alpha"],
                "relations": {"depends_on": ["queries/shared"]},
            },
            {
                "path": "queries/shared.md",
                "type": "query",
                "title": "Query Shared",
                "description": "Query beta token",
                "aliases": [],
                "tags": ["beta"],
                "relations": {"refines": ["concepts/shared.md"]},
            },
        ]
        for entry in pages:
            (root / entry["path"]).write_text(
                f"---\ntitle: {entry['title']}\n---\n\n{entry['description']} shared body\n"
            )
        (root / "_meta/catalog.json").write_text(
            json.dumps({"format": "okf-bundle-catalog", "version": "0.2", "pages": pages})
        )

        q_cases = [
            {
                "id": f"Q{i}",
                "question": "concept alpha token",
                "gold_pages": ["concepts/missing.md"] if (bad_gold and i == 1) else ["concepts/shared.md"],
            }
            for i in range(1, 9)
        ]
        h_cases = [
            {
                "id": f"H{i}",
                "question": "query beta token",
                "gold_pages": ["queries/shared.md"],
            }
            for i in range(1, 5)
        ]
        claims = {
            **{f"Q{i}": "concept alpha" for i in range(1, 9)},
            **{f"H{i}": "query beta" for i in range(1, 5)},
        }
        (root / "_meta/retrieval-benchmark.json").write_text(
            json.dumps({"version": 1, "cases": q_cases})
        )
        (root / "_meta/navigation-ablation-cases.json").write_text(
            json.dumps({"version": 1, "holdout_cases": h_cases, "claims": claims})
        )

    def test_runs_from_json_without_benchmark_markdown_and_disambiguates_stems(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_synthetic_wiki(root)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = wiki_navigation_ablation.main(["--root", str(root)])
            self.assertEqual(rc, 0)
            text = out.getvalue()
            self.assertIn("size_input_sha256 ", text)
            self.assertIn("input_sha256 ", text)
            self.assertIn("=== CLAIM_12 ===", text)
            self.assertIn("=== NAT_12 ===", text)
            # Colliding stems fall back to repo-relative paths instead of overwriting each other.
            self.assertIn("concepts/shared.md", text)
            self.assertIn("queries/shared.md", text)

            # Verify graph resolution keeps both colliding stems distinct via WikilinkResolver.
            pages_by_path, _, key_by_path, _, _, _ = wiki_navigation_ablation.load_corpus(root)
            outbound, inbound, degrees = wiki_navigation_ablation.build_graph(
                pages_by_path, key_by_path
            )
            self.assertEqual(outbound["concepts/shared.md"]["depends_on"], ["queries/shared.md"])
            self.assertEqual(outbound["queries/shared.md"]["refines"], ["concepts/shared.md"])
            self.assertEqual(inbound["queries/shared.md"]["depends_on"], ["concepts/shared.md"])
            self.assertEqual(degrees["concepts/shared.md"], 2)
            self.assertEqual(degrees["queries/shared.md"], 2)

    def test_missing_gold_page_returns_exit_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_synthetic_wiki(root, bad_gold=True)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = wiki_navigation_ablation.main(["--root", str(root)])
            self.assertEqual(rc, 2)
            self.assertIn("concepts/missing.md", err.getvalue())
