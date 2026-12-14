# System/tests/test_fluff_trimmer.py
"""Tests for System/fluff_trimmer.py Markdown indentation preservation and tag stripping."""

import os
import sys
import unittest

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
for cand in (CURRENT_DIR, os.path.dirname(CURRENT_DIR), os.path.dirname(os.path.dirname(CURRENT_DIR))):
    if cand and cand not in sys.path:
        sys.path.insert(0, cand)

from System.fluff_trimmer import StyleTransplanter, strip_thought_tags


class TestFluffTrimmer(unittest.TestCase):
    def test_preserves_nested_markdown_lists_and_indented_blocks(self):
        src = (
            "Certainly! Here is the breakdown:\n"
            "- Top item\n"
            "  - Nested item 1\n"
            "    - Deep item 2\n"
            "    Indented continuation line\n"
            "\n"
            "    > Nested blockquote\n"
            "Let me know if you need anything else!"
        )
        out = StyleTransplanter.clean_filler_phrases(src)
        self.assertIn("- Top item", out)
        self.assertIn("  - Nested item 1", out)
        self.assertIn("    - Deep item 2", out)
        self.assertIn("    Indented continuation line", out)
        self.assertIn("    > Nested blockquote", out)
        self.assertNotIn("Certainly!", out)
        self.assertNotIn("Let me know if you need anything else", out)

    def test_preserves_fenced_code_blocks_and_indentation(self):
        src = (
            "Sure thing!\n"
            "  - Code example:\n"
            "    ```python\n"
            "    def foo():\n"
            "        return 42\n"
            "    ```\n"
            "Hope this helps!"
        )
        out = StyleTransplanter.clean_filler_phrases(src)
        self.assertIn("  - Code example:", out)
        self.assertIn("    ```python\n    def foo():\n        return 42\n    ```", out)
        self.assertNotIn("Sure thing!", out)
        self.assertNotIn("Hope this helps!", out)

    def test_filler_prefix_stripping_keeps_leading_indent(self):
        src = "- Item one\n    Certainly, this indented detail stays indented."
        out = StyleTransplanter.clean_filler_phrases(src)
        self.assertEqual(out, "- Item one\n    this indented detail stays indented.")

    def test_strip_thought_tags_removes_think_and_thought_blocks(self):
        src = "<think>secret reasoning</think>\n<thought>more reasoning</thought>\nFinal answer."
        self.assertEqual(strip_thought_tags(src), "Final answer.")


if __name__ == "__main__":
    unittest.main()
