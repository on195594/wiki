import unittest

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
