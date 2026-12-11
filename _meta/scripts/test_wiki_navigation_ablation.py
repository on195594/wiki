import contextlib
import io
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
