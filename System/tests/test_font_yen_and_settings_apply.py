# System/tests/test_font_yen_and_settings_apply.py
import json
import os
import sys
import tkinter as tk
from unittest.mock import MagicMock

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import serenity_resources
from System.markdown_engine import MarkdownEngine
from System.settings_ui import open_settings_window, open_text_scaling_center


YEN_FONTS = {"yu gothic ui", "yu gothic", "ms gothic", "ms mincho", "meiryo"}


def test_no_yen_fonts_in_resources_and_configs():
    for f in serenity_resources.DEFAULT_UI_FONTS:
        assert f.strip().lower() not in YEN_FONTS, f"Yen font in DEFAULT_UI_FONTS: {f}"
    for f in serenity_resources.DEFAULT_MONO_FONTS:
        assert f.strip().lower() not in YEN_FONTS, f"Yen font in DEFAULT_MONO_FONTS: {f}"
    assert "Consolas" in serenity_resources.DEFAULT_MONO_FONTS
    assert "Cascadia Mono" in serenity_resources.DEFAULT_MONO_FONTS

    for rel in ("System/config.json", "Users/GhostHeartZer0/config.json"):
        cfg_path = os.path.join(ROOT_DIR, rel)
        with open(cfg_path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
        assert cfg.get("ui_font", "").strip().lower() not in YEN_FONTS
        assert cfg.get("mono_font", "").strip().lower() not in YEN_FONTS
        assert cfg.get("inline_markdown") is True


def test_thought_text_color_distinct_contrast():
    dark = serenity_resources.apply_theme_to_global("apex", "default", True, 3, False, 0.5)
    assert dark["thought_text_color"] == "#8e99a8"
    assert dark["thought_text_color"].lower() != dark["response_text_color"].lower()

    light = serenity_resources.apply_theme_to_global("apex", "default", False, 3, False, 0.5)
    assert light["thought_text_color"] == "#5f6b7a"
    assert light["thought_text_color"].lower() != light["response_text_color"].lower()


def _make_mock_app(root):
    app = MagicMock()
    app.root = root
    app.config = {
        "username": "TestUser",
        "ui_font": "Consolas",
        "mono_font": "Consolas",
        "text_scale": 100,
        "theme": "apex",
        "texture_style": "default",
        "dark_mode": True,
        "texture_intensity": 0.5,
        "active_persona_level": 3,
        "responsive_font_scaling": True,
        "font_size_offsets": {},
    }
    app.state = {"virtual_vram": 4096}
    app.model = None
    app.oversight_controller = None
    app.scale_factor = 1.0
    app.active_persona_level = 3
    app.current_model_tier = "fast"
    app.model_paths = {"fast": "a.gguf"}
    app.gpu_layer_config = {"fast": 99}
    app.context_size_config = {"fast": 8192}
    app.n_batch_config = {"fast": 512}
    app.temp_config = {"fast": 0.7}
    app.top_p_config = {"fast": 0.95}
    app.min_p_config = {"fast": 0.05}
    app.top_k_config = {"fast": 40}
    app.repeat_penalty_config = {"fast": 1.0}
    app.frequency_penalty_config = {"fast": 0.0}
    app.presence_penalty_config = {"fast": 0.123}
    app.stop_strings_config = {"fast": "<eos>"}
    from collections import defaultdict
    app.fonts = defaultdict(lambda: ("Segoe UI", 10), {
        "ui_label": ("Segoe UI", 10),
        "ui_button": ("Segoe UI", 10, "bold"),
        "ui_header": ("Segoe UI", 11, "bold"),
        "ui_small": ("Segoe UI", 9),
        "bold": ("Segoe UI", 10, "bold"),
        "large": ("Segoe UI", 14, "bold"),
        "small": ("Segoe UI", 9),
        "normal": ("Segoe UI", 10),
        "chat_text": ("Segoe UI", 11),
        "chat_bold": ("Segoe UI", 11, "bold"),
        "chat_italic": ("Segoe UI", 11, "italic"),
        "chat_code": ("Consolas", 10),
        "chat_header_1": ("Segoe UI", 15, "bold"),
        "chat_header_2": ("Segoe UI", 13, "bold"),
        "chat_header_3": ("Segoe UI", 12, "bold"),
    })
    app.save_config = MagicMock()
    app.apply_font_family = MagicMock()
    app.apply_text_scale = MagicMock()
    return app


def test_settings_apply_persists_presence_penalty_and_stop_strings():
    import System.settings_ui as sui
    orig_info = sui.messagebox.showinfo
    orig_err = sui.messagebox.showerror
    orig_bmt = sui.build_models_tab
    sui.messagebox.showinfo = lambda *a, **kw: None
    sui.messagebox.showerror = lambda *a, **kw: (_ for _ in ()).throw(AssertionError(f"showerror: {a}"))

    def _wrapped_bmt(parent, app_arg, win_arg, vars_dict, gen_widgets):
        res = orig_bmt(parent, app_arg, win_arg, vars_dict, gen_widgets)
        stop_e = tk.Entry(win_arg)
        stop_e.insert(0, "  <eos>, </turn>  ")
        vars_dict["stop_ents"]["fast"] = stop_e
        return res

    sui.build_models_tab = _wrapped_bmt
    root = tk.Tk()
    root.withdraw()
    try:
        app = _make_mock_app(root)
        open_settings_window(app)
        root.update_idletasks()

        settings_wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert settings_wins, "Settings window did not open"
        win = settings_wins[-1]

        # Find all Entry widgets inside win; mutate presence penalty for 'fast'
        def _walk_widgets(w):
            out = [w]
            for c in w.winfo_children():
                out.extend(_walk_widgets(c))
            return out

        all_w = _walk_widgets(win)
        for w in all_w:
            if isinstance(w, tk.Entry):
                val = w.get()
                if val == "0.123":
                    w.delete(0, tk.END)
                    w.insert(0, "0.45")

        # Click "Apply" button (find button with text="Apply")
        apply_btns = [w for w in all_w if isinstance(w, tk.Button) and w.cget("text") == "Apply"]
        assert apply_btns, "Apply button not found"

        apply_btns[0].invoke()

        assert app.presence_penalty_config["fast"] == 0.45
        assert app.stop_strings_config["fast"] == "<eos>, </turn>"
        assert app.save_config.called
        win.destroy()
    finally:
        sui.build_models_tab = orig_bmt
        sui.messagebox.showinfo = orig_info
        sui.messagebox.showerror = orig_err
        root.destroy()


def test_scaling_center_preserves_consolas_and_reset_persists():
    import System.settings_ui as sui
    orig_err = sui.messagebox.showerror
    sui.messagebox.showerror = lambda *a, **kw: (_ for _ in ()).throw(AssertionError(f"showerror: {a}"))
    root = tk.Tk()
    root.withdraw()
    try:
        app = _make_mock_app(root)
        app.config["ui_font"] = "Verdana"
        app.config["mono_font"] = "Consolas"
        open_text_scaling_center(app, root)
        root.update_idletasks()

        wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert wins
        cwin = wins[-1]

        def _walk(w):
            out = [w]
            for c in w.winfo_children():
                out.extend(_walk(c))
            return out

        all_w = _walk(cwin)
        from tkinter import ttk
        combos = [w for w in all_w if isinstance(w, ttk.Combobox)]
        assert len(combos) >= 2
        mono_values = [w.get() for w in combos]
        assert "Consolas" in mono_values, f"Consolas snapped away! Got {mono_values}"
        assert "Doto" not in mono_values

        reset_btns = [w for w in all_w if isinstance(w, tk.Button) and w.cget("text") == "Reset Defaults"]
        assert reset_btns
        reset_btns[0].invoke()

        assert app.config["ui_font"] == "Segoe UI"
        assert app.config["mono_font"] == "Consolas"
        assert app.config["text_scale"] == 100
        assert app.save_config.called
        cwin.destroy()
    finally:
        sui.messagebox.showerror = orig_err
        root.destroy()


def test_markdown_slash_paths_urls_and_latex():
    plain_paths = (
        "Check C:/to/file and C:/in/dir and http://example.com/sum/int/div "
        "and /to /in /sum /int /div /bar /hat /dot /vec /cap /cup /sim /ne "
        "/le /ge /ll /gg /ell /Re /Im /angle /parallel /left /right /text /cdot "
        "and /Delta/subpath."
    )
    spans = MarkdownEngine.parse_to_spans(plain_paths)
    joined = "".join(t for t, _ in spans)
    assert joined == plain_paths, f"Paths/URLs/English words were mangled: {joined!r}"

    tag_ranges, replacements = MarkdownEngine.get_overlay_intervals(plain_paths)
    assert replacements == [], f"Unexpected slash replacements on paths/words: {replacements}"

    # Standalone unambiguous LaTeX command with whitespace still converts
    s2 = "Change is /Delta x"
    _, rep2 = MarkdownEngine.get_overlay_intervals(s2)
    assert any(r[2] == "Δ" for r in rep2)

    # Full LaTeX inside math delimiters still works
    math_text = r"Inline $\to \in \sum_{i=1}^n \cdot x$ and \(\int_0^1 f(x)\)"
    math_spans = MarkdownEngine.parse_to_spans(math_text)
    math_joined = "".join(t for t, _ in math_spans)
    assert "→" in math_joined
    assert "∈" in math_joined
    assert "∑" in math_joined
    assert "∫" in math_joined


def test_markdown_thought_safety_and_fenced_trailing_spaces():
    thought = "Thinking **bold** and *italic* and `code()` and\n```python   \nx = 1\n```"
    spans = MarkdownEngine.parse_to_spans(thought, is_thought=True)
    all_tags = {tag for _, tags in spans for tag in tags}
    assert "md_thought" in all_tags
    assert "md_thought_bold" in all_tags
    assert "md_thought_italic" in all_tags
    assert "md_code" in all_tags
    assert "md_bold" not in all_tags
    assert "md_italic" not in all_tags
    assert "md_bold_italic" not in all_tags

    tag_ranges, _ = MarkdownEngine.get_overlay_intervals(thought, is_thought=True)
    ov_tags = {t for _, _, t in tag_ranges}
    assert "md_thought" in ov_tags
    assert "md_thought_bold" in ov_tags
    assert "md_thought_italic" in ov_tags
    assert "md_code" in ov_tags
    assert "md_bold" not in ov_tags
    assert "md_italic" not in ov_tags
