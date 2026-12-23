"""Focused tests for Rule #2 tool_trace persistence, replay, grounding, and UI pill.

Covers:
1. Legacy history entries without `tool_trace` load cleanly.
2. Round-trip save/load preserves `tool_trace` with truncated args/digest.
3. Replayed messages include `[Executed tool calls this turn]` receipts while
   still excluding thinking blocks.
4. Prompt builder wiring includes the live runtime grounding line when tools
   are enabled (and omits it when disabled).
5. Chat renderer shows a collapsed ▶ tool-trace pill for messages with a
   non-empty `tool_trace` (and nothing for messages without one).
"""

import os
import re
import sys
import tkinter as tk

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from System import tool_trace as tt
from System.vault_manager import VaultManager


#-----------
# 1 + 2. Persistence round-trip (legacy-safe, truncation enforced)
#-----------

def test_legacy_history_without_tool_trace_loads_cleanly(tmp_path):
    vm = VaultManager(history_dir=str(tmp_path), state_dir=str(tmp_path))
    legacy = [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]
    path = str(tmp_path / "legacy.history.jsonz")
    vm.write_history_messages(path, legacy)
    loaded = vm.read_history_messages(path)
    assert len(loaded) == 2
    assert loaded[0]["content"] == "hello"
    # Legacy entries simply lack the key; consumers default to [].
    assert loaded[1].get("tool_trace", []) == []


def test_roundtrip_preserves_tool_trace_truncated(tmp_path):
    vm = VaultManager(history_dir=str(tmp_path), state_dir=str(tmp_path))
    long_value = "x" * 500
    long_obs = "y" * 5000
    entry = tt.make_entry(
        name="read_file",
        args={"path": "System/tool_registry.py", "blob": long_value},
        ok=True,
        exit_code=None,
        ms=42,
        digest=tt.make_digest(long_obs, True),
    )
    # Truncation caps are enforced at capture time.
    assert len(entry["args"]["blob"]) <= tt.MAX_ARG_VALUE_CHARS
    assert len(entry["digest"]) <= tt.MAX_DIGEST_CHARS
    assert entry["name"] == "read_file"
    assert entry["ok"] is True
    assert entry["ms"] == 42
    assert "ts" in entry

    messages = [
        {"role": "user", "content": "inspect"},
        {"role": "assistant", "content": "done", "tool_trace": [entry]},
    ]
    path = str(tmp_path / "traced.history.jsonz")
    vm.write_history_messages(path, messages)
    loaded = vm.read_history_messages(path)
    assert loaded[1]["tool_trace"] == [entry]
    assert len(loaded[1]["tool_trace"][0]["args"]["blob"]) <= tt.MAX_ARG_VALUE_CHARS


#-----------
# 3. Replay injection: receipts in, thinking out
#-----------

def test_replay_includes_receipts_and_excludes_thinking():
    trace = [
        tt.make_entry(
            name="read_file",
            args={"path": "System/tool_registry.py", "start": 1, "end": 200},
            ok=True,
            exit_code=0,
            ms=42,
            digest="OK | 200 lines | 7,842 B",
        )
    ]
    msgs = [
        {"role": "user", "content": "inspect the registry"},
        {
            "role": "assistant",
            "content": "Here is what I found.",
            "reasoning_content": "<thinking>secret deliberation</thinking>",
            "tool_trace": trace,
        },
        {"role": "user", "content": "thanks"},
    ]
    injected = tt.inject_receipts(msgs)

    # Original list untouched (no mutation of persisted history dicts).
    assert msgs[1]["content"] == "Here is what I found."

    a = injected[1]
    assert a["content"].startswith(tt.RECEIPT_HEADER)
    assert "- read_file(" in a["content"]
    assert "-> OK (42 ms)" in a["content"]
    assert "Here is what I found." in a["content"]
    # Thinking never leaks into the replayed content.
    assert "thinking" not in a["content"].lower()
    assert "<" not in a["content"]
    # Reasoning stays in its own key, out of the receipt block.
    assert a.get("reasoning_content") == "<thinking>secret deliberation</thinking>"

    # Messages without tool_trace pass through unchanged (legacy safe).
    assert injected[0] is msgs[0]
    assert injected[2] is msgs[2]


#-----------
# 4. Runtime grounding line + prompt-builder wiring
#-----------

def test_runtime_grounding_line_content_and_gating():
    line = tt.runtime_grounding_line(cwd=r"C:\workspace")
    assert "Runtime: Live local desktop process on" in line
    assert r"Workspace root: C:\workspace" in line
    assert "real execution receipts, not simulated history" in line

    assert tt.system_grounding_lines(tools_enabled=True, cwd="C:\\w") == [
        tt.runtime_grounding_line("C:\\w")
    ]
    assert tt.system_grounding_lines(tools_enabled=False) == []


def test_prompt_builder_wires_grounding_line_when_tools_enabled():
    main_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "main.py"))
    with open(main_path, "r", encoding="utf-8") as f:
        src = f.read()
    # The generation worker must append grounding lines gated on tool registry.
    assert "system_grounding_lines(" in src
    assert re.search(
        r"tools_enabled=getattr\(self,\s*\"tool_registry\", None\) is not None",
        src,
    ), "grounding line must be gated on tool availability"


#-----------
# 5. UI: collapsed inline tool-trace pill
#-----------

def _make_headless_app():
    import main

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
    app.state = {"running": True, "deep_cook": False}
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
    app._get_message_persona_label = lambda m, **kw: "Serenity"
    app._get_message_level = lambda m, **kw: 3
    app._get_message_display_name = lambda m, **kw: "Serenity"
    app._get_message_timestamp = lambda m, **kw: ""
    app._get_message_file_path = lambda m, **kw: None
    app._get_message_source = lambda m: "live"
    app._get_media_for_message = lambda m: []
    app.messages = []
    app._rendered_history_count = 0
    app._active_session_history_path = None
    app.save_history = lambda *a, **kw: None
    return root, app


def test_tool_trace_pill_rendered_collapsed_and_toggles():
    root, app = _make_headless_app()
    try:
        trace = [
            tt.make_entry(
                name="read_file",
                args={"path": "System/tool_registry.py"},
                ok=True,
                exit_code=0,
                ms=1500,
                digest="OK | 200 lines",
            ),
            tt.make_entry(
                name="list_directory",
                args={"path": "System"},
                ok=True,
                exit_code=0,
                ms=300,
                digest="OK | 12 entries",
            ),
        ]
        app.messages = [
            {"role": "user", "content": "check the registry"},
            {"role": "assistant", "content": "Registry looks fine.", "tool_trace": trace},
            {"role": "assistant", "content": "No tools used here."},
        ]
        app._render_messages_to_active_chat(app.messages)

        hist = app.chat_history
        full = hist.get("1.0", tk.END)
        assert "Registry looks fine." in full
        assert "No tools used here." in full

        # Exactly one tool-trace dropdown was created (for the traced message).
        tt_entries = {
            bid: e for bid, e in app._dropdown_store.items() if e.get("kind") == "tool_trace"
        }
        assert len(tt_entries) == 1
        bid, entry = next(iter(tt_entries.items()))
        assert entry["expanded"] is False
        assert "2 tool calls (1.8s)" in entry["title"]
        # Collapsed pill label uses ▶ (verify ACTUAL Tk button text, not just helper).
        assert entry["btn"].cget("text").startswith("▶")
        assert _label_starts(entry, "▶")
        # Receipt body is prepared but hidden while collapsed.
        assert tt.RECEIPT_HEADER in entry["text"]
        assert "- read_file(" in entry["text"]

        # Toggle expands (▼) and shows the receipt body.
        app._toggle_proxy_dropdown(bid)
        assert app._dropdown_store[bid]["expanded"] is True
        assert entry["btn"].cget("text").startswith("▼")
        assert _label_starts(app._dropdown_store[bid], "▼")
        assert tt.RECEIPT_HEADER in hist.get(f"{bid}_start", f"{bid}_end")

        # Toggle collapses again (▶) and hides the body.
        app._toggle_proxy_dropdown(bid)
        assert app._dropdown_store[bid]["expanded"] is False
        assert entry["btn"].cget("text").startswith("▶")
        assert _label_starts(app._dropdown_store[bid], "▶")
        assert hist.get(f"{bid}_start", f"{bid}_end") == ""
    finally:
        root.destroy()


def _label_starts(entry, prefix):
    import main

    label = main.ChatbotApp._dropdown_button_label(entry)
    return label.startswith(prefix)


def test_contextual_history_window_mode_replays_receipts():
    import main

    app = main.ChatbotApp.__new__(main.ChatbotApp)
    app.config = {"history_usage": "window"}
    app.active_persona_level = 3
    trace = [
        tt.make_entry(
            name="read_file",
            args={"path": "README.md"},
            ok=True,
            exit_code=0,
            ms=12,
            digest="OK | 10 lines",
        )
    ]
    app.messages = [
        {"role": "user", "content": "read readme"},
        {"role": "assistant", "content": "Read it.", "tool_trace": trace},
    ]
    ctx = app._get_contextual_history_messages()
    assert ctx[1]["content"].startswith(tt.RECEIPT_HEADER)
    assert "- read_file(" in ctx[1]["content"]
    # Persisted message must stay unmutated.
    assert app.messages[1]["content"] == "Read it."