import os
import queue
import sys
import tkinter as tk
import types

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import main


def _make_headless_app():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as exc:
        pytest.skip(f"Tkinter display unavailable: {exc}")
    app = main.ChatbotApp.__new__(main.ChatbotApp)
    app.root = root
    app.chat_history = tk.Text(root)
    app.thinking_display = None
    app.config = {
        "inline_markdown": True,
        "media_rendering": 2,
        "thinking_checkbox": True,
        "reasoning_strength": "medium",
        "scroll_lock_enabled": False,
    }
    app.state = {
        "running": True,
        "deep_cook": False,
        "response_started": False,
        "thought_streamed": False,
        "tool_calls_rendered": False,
    }
    app.fonts = {"stats": ("Segoe UI", 9), "log": ("Consolas", 9), "md_thought": ("Consolas", 11)}
    app.active_persona_level = 2
    app.chunk_counter = 0
    app.text_buffer = ""
    app.thought_stream_buffer = ""
    app.agentic_stream_buffer = ""
    app._dropdown_store = {}
    app.thought_dropdown_buttons = []
    app._user_scrolled_up = False
    app._animate_text_fade = lambda *a, **kw: None
    app._post_process_media = lambda *a, **kw: None
    app.set_avatar_state = lambda *a, **kw: None
    app.set_ui_state = lambda *a, **kw: None
    app._get_persona_label = lambda: "Serenity"
    app.messages = []
    app.save_history = lambda *a, **kw: None
    return root, app


def test_proxy_dropdown_chronological_and_lazy_toggle():
    root, app = _make_headless_app()
    try:
        hist = app.chat_history
        hist.insert(tk.END, "\nPrompt: inspect repo\n", ("user",))
        hist.mark_set("user_prompt_end", tk.END + "-1c")
        hist.mark_gravity("user_prompt_end", tk.LEFT)

        # Phase 1: Thought 1
        app._update_thought_dropdown("First thought phase")
        bid1 = app.state["current_think_block_id"]
        assert bid1 in app._dropdown_store
        assert "First thought phase" in app._dropdown_store[bid1]["text"]
        assert "First thought phase" not in hist.get("1.0", tk.END)
        app._handle_thought_close()
        assert app.state["current_think_block_id"] is None

        # Phase 2: Tool call
        app._handle_tool_call_ui_start({"call_id": "c1", "call_name": "read_file", "args": {"path": "a.py"}})
        tc_bid = "tc_block_c1"
        assert tc_bid in app._dropdown_store
        assert "Running read_file(a.py)..." in app._dropdown_store[tc_bid]["text"]
        app._handle_tool_call_ui_done({"call_id": "c1", "call_name": "read_file", "args": {"path": "a.py"}, "result": "ok", "ok": True, "duration_ms": 12})
        assert "Result:\nok" in app._dropdown_store[tc_bid]["text"]

        # Phase 3: Second thought phase opens a NEW chronological block
        app._update_thought_dropdown("Second thought phase")
        bid2 = app.state["current_think_block_id"]
        assert bid2 != bid1
        app._handle_thought_close()

        # Lazy expand & collapse on bid1
        app._toggle_proxy_dropdown(bid1)
        assert app._dropdown_store[bid1]["expanded"] is True
        assert "First thought phase" in hist.get(f"{bid1}_start", f"{bid1}_end")
        app._toggle_proxy_dropdown(bid1)
        assert app._dropdown_store[bid1]["expanded"] is False
        assert hist.get(f"{bid1}_start", f"{bid1}_end") == ""

        # Visible streaming + _replace_ai_message must NOT erase earlier dropdowns
        app._update_ai_message("Draft visible")
        app._replace_ai_message("Final visible")
        full_tk = hist.get("1.0", tk.END)
        assert "Final visible" in full_tk
        assert "Draft visible" not in full_tk
        assert f"{bid1}_start" in hist.mark_names()
        assert f"{tc_bid}_start" in hist.mark_names()
        assert f"{bid2}_start" in hist.mark_names()
        assert hist.compare(f"{bid1}_start", "<", f"{tc_bid}_start")
        assert hist.compare(f"{tc_bid}_start", "<", f"{bid2}_start")

        # Finalize resets all turn-state keys
        app._finalize_message("inspect repo", "First thought phase", "Final visible")
        for key in (
            "response_content_start_idx",
            "response_start_idx",
            "current_think_block_id",
            "current_think_tag",
            "current_think_btn",
            "current_dropdown_frame",
            "current_visible_segment_start",
        ):
            assert app.state.get(key) is None
        assert app.state.get("thought_streamed") is False
        assert app.state.get("tool_calls_rendered") is False
        assert app.text_buffer == ""
        assert app.thought_stream_buffer == ""
    finally:
        root.destroy()


def test_chat_stream_demux_thought_stream_close_flush_and_tool_colon():
    q = queue.Queue()
    demux = main._ChatStreamDemux(q)
    demux.feed("<think>step 1</think>answer")
    demux.finish()

    items = []
    while not q.empty():
        items.append(q.get_nowait())
    statuses = [m["status"] for m in items]
    assert "thought_stream" in statuses
    assert "thought_log_update" in statuses
    assert "thought_close" in statuses
    assert any(m["status"] == "streaming" and "answer" in m["content"] for m in items)

    # Unclosed thought buffer flushed in finish()
    q2 = queue.Queue()
    d2 = main._ChatStreamDemux(q2, start_in_thought=True)
    d2.feed("unclosed reasoning")
    d2.finish()
    items2 = []
    while not q2.empty():
        items2.append(q2.get_nowait())
    assert any(m["status"] == "thought_stream" and "unclosed reasoning" in m["content"] for m in items2)
    assert any(m["status"] == "thought_close" for m in items2)

    # :tool_name:{ prefix suppressed
    q3 = queue.Queue()
    d3 = main._ChatStreamDemux(q3)
    d3.feed(':read_file:{"path": "main.py"}')
    d3.finish()
    items3 = []
    while not q3.empty():
        items3.append(q3.get_nowait())
    assert not any(m["status"] == "streaming" for m in items3)


def test_gemma4_control_token_detokenize_and_font_sanitizer():
    calls = []

    class _FakeGemma4:
        metadata = {"general.architecture": "gemma4"}

        def detokenize(self, tokens, prev_tokens=None, special=False):
            calls.append(special)
            return b"<|channel>thought"

    m = _FakeGemma4()
    main._enable_control_token_detokenize(m)
    m.detokenize([1, 2], special=False)
    assert calls == [True]

    assert main.ChatbotApp._sanitize_font_family("Yu Gothic UI", is_mono=False) == "Segoe UI"
    assert main.ChatbotApp._sanitize_font_family("MS Gothic", is_mono=True) == "Consolas"
    assert main.ChatbotApp._sanitize_font_family("Meiryo", is_mono=False) == "Segoe UI"


def test_tool_start_flushes_buffers_and_finalize_replaces_without_duplication():
    root, app = _make_headless_app()
    try:
        app.model = types.SimpleNamespace(metadata={"general.architecture": "gemma4"})
        app.model_path = "gemma-4-26B.gguf"
        hist = app.chat_history
        hist.insert(tk.END, "\nPrompt: inspect\n", ("user",))
        hist.mark_set("user_prompt_end", tk.END + "-1c")
        hist.mark_gravity("user_prompt_end", tk.LEFT)

        # Pending thought_stream_buffer and text_buffer must flush BEFORE tool card
        app.thought_stream_buffer = "Pre-tool thought"
        app.text_buffer = "Checking now."
        app._handle_tool_call_ui_start({"call_id": "c9", "call_name": "list_directory", "args": {"path": "."}})
        app._handle_tool_call_ui_done({"call_id": "c9", "call_name": "list_directory", "args": {"path": "."}, "result": "ok", "ok": True, "duration_ms": 5})

        assert app.thought_stream_buffer == ""
        assert app.text_buffer == ""
        assert "Checking now." in hist.get("1.0", tk.END)
        # Thought dropdown was sealed and placed before tool card
        think_bids = [k for k in app._dropdown_store if k.startswith("think_block_")]
        assert len(think_bids) == 1
        assert hist.compare(f"{think_bids[0]}_start", "<", "tc_block_c9_start")

        # Differing streamed tail is replaced cleanly, never duplicated
        app._update_ai_message("Partial draft")
        app._finalize_message("inspect", "Pre-tool thought", "Final clean answer.")
        final_body = hist.get("tc_block_c9_end", tk.END)
        assert "Final clean answer." in final_body
        assert "Partial draft" not in final_body
        assert main.ChatbotApp._has_ui_tag_leak("<tool_call>x", protocol="gemma4") is True
        assert main.ChatbotApp._has_ui_tag_leak("Quoted </think> prose", protocol="gemma4") is False
    finally:
        root.destroy()
