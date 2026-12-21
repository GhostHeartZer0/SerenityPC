# System/tests/test_markdown_overlay.py
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import tkinter as tk
from System.markdown_engine import MarkdownEngine


def test_math_preservation_overlay():
    math_expr = "Calculate 3*3*5*5 for the dimensions."
    tag_ranges, replacements = MarkdownEngine.get_overlay_intervals(math_expr)
    assert len(tag_ranges) == 0, f"Expected 0 intervals for math expression, got {tag_ranges}"
    assert len(replacements) == 0


def test_mixed_inline_overlay():
    mixed_text = "Here is **bold text** and *italic word* plus 3*3*5*5 and `inline_code()`."
    tag_ranges, _ = MarkdownEngine.get_overlay_intervals(mixed_text)
    tags_found = [t for _, _, t in tag_ranges]
    assert "md_bold" in tags_found
    assert "md_italic" in tags_found
    assert "md_code" in tags_found
    assert "md_hidden" in tags_found

    for s, e, t in tag_ranges:
        chunk = mixed_text[s:e]
        if t == "md_bold":
            assert chunk == "bold text"
        elif t == "md_italic":
            assert chunk == "italic word"
        elif t == "md_code":
            assert chunk == "inline_code()"
        assert "3*3*5*5" not in chunk


def test_blocks_and_headers_with_inline_formatting():
    block_text = "# Main **Title** with `code`\n\n```python   \nresult = 3 * 3 * 5 * 5\n```\n"
    tag_ranges, _ = MarkdownEngine.get_overlay_intervals(block_text)
    b_tags = [t for _, _, t in tag_ranges]
    assert "md_header_1" in b_tags
    assert "md_bold" in b_tags
    assert "md_code" in b_tags
    assert "md_hidden" in b_tags

    assert any(t == "md_header_1" and block_text[s:e] == "Main **Title** with `code`" for s, e, t in tag_ranges)
    assert any(t == "md_bold" and block_text[s:e] == "Title" for s, e, t in tag_ranges)
    assert any(t == "md_code" and "result = 3 * 3 * 5 * 5" in block_text[s:e] for s, e, t in tag_ranges)


def test_headless_tk_overlay_non_destructive():
    root = tk.Tk()
    root.withdraw()
    try:
        txt = tk.Text(root)
        txt.tag_config("md_hidden", elide=True)
        txt.tag_config("md_bold", font=("TkDefaultFont", 10, "bold"))
        txt.tag_config("md_italic", font=("TkDefaultFont", 10, "italic"))

        sample_source = "User asked: What is 3*3*5*5? Cecilia said: **225**."
        txt.insert("1.0", sample_source)

        raw = txt.get("1.0", "end-1c")
        ov_intervals, _ = MarkdownEngine.get_overlay_intervals(raw)
        for s_off, e_off, tag in ov_intervals:
            tag_start = txt.index(f"1.0 + {s_off} chars")
            tag_end = txt.index(f"1.0 + {e_off} chars")
            txt.tag_add(tag, tag_start, tag_end)

        retrieved_text = txt.get("1.0", "end-1c")
        assert retrieved_text == sample_source
        assert "3*3*5*5" in retrieved_text
        assert "**225**" in retrieved_text

        bold_pos = sample_source.index("225")
        idx_in_widget = txt.index(f"1.0 + {bold_pos} chars")
        assert "md_bold" in txt.tag_names(idx_in_widget)

        delim_pos = sample_source.index("**")
        idx_delim = txt.index(f"1.0 + {delim_pos} chars")
        assert "md_hidden" in txt.tag_names(idx_delim)
    finally:
        root.destroy()


def test_newline_free_fence_no_highlight_inversion():
    s = "Prose `a` and ```pythonif x:\n    pass``` more prose `b`"
    for is_t in (True, False):
        ranges, _ = MarkdownEngine.get_overlay_intervals(s, is_thought=is_t)
        code_spans = [s[a:b] for a, b, t in ranges if t == "md_code"]
        assert "more prose" not in "".join(code_spans), f"Highlight inverted (is_thought={is_t}): {code_spans}"
        assert any("if x:" in c for c in code_spans)
        assert "a" in code_spans and "b" in code_spans


def run_tests():
    test_math_preservation_overlay()
    test_mixed_inline_overlay()
    test_blocks_and_headers_with_inline_formatting()
    test_headless_tk_overlay_non_destructive()
    print("=== ALL MARKDOWN OVERLAY TESTS PASSED ===")


if __name__ == "__main__":
    run_tests()
