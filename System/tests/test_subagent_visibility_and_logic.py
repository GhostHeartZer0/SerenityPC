"""Regression tests for Settings/Subagent UI visibility, scroll cliff, token readout,
subagent logic fixes (L2 offline/local, L4 recovery, tier params, batch deferral, OTL refresh),
and the non-saturated subagent benchmark bank + sweep CLI.
"""
import json
import os
import sys
import tempfile
import tkinter as tk
import types

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import main  # noqa: E402
from System.budget_limits import BudgetTracker  # noqa: E402
from System.orchestration_manager import OrchestrationManager  # noqa: E402
from System.serenity_p2p_ui_wiring import (  # noqa: E402
    handle_subagent_done,
    handle_subagent_spawn,
    handle_subagent_stream,
)
from System.settings_tabs import build_agents_tab, build_users_tab  # noqa: E402
from System.tool_registry import GemmaToolRegistry  # noqa: E402


def _make_headless_app():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as exc:
        pytest.skip(f"Tkinter display unavailable: {exc}")
    app = main.ChatbotApp.__new__(main.ChatbotApp)
    app.root = root
    app.chat_history = tk.Text(root, wrap=tk.WORD)
    app.thinking_display = None
    app.config = {
        "inline_markdown": True,
        "media_rendering": 2,
        "thinking_checkbox": True,
        "reasoning_strength": "medium",
        "scroll_lock_enabled": False,
        "text_scale": 100,
    }
    app.state = {
        "running": True,
        "deep_cook": False,
        "response_started": False,
        "thought_streamed": False,
        "tool_calls_rendered": False,
        "log_view": "thought",
    }
    app.fonts = {
        "stats": ("Consolas", 8),
        "stats_bold": ("Consolas", 8, "bold"),
        "log": ("Consolas", 9),
        "log_bold": ("Consolas", 9, "bold"),
        "italic": ("Segoe UI", 9, "italic"),
        "ui_small": ("Segoe UI", 8),
        "ui_label": ("Segoe UI", 9),
        "bold": ("Segoe UI", 10, "bold"),
        "large": ("Segoe UI", 14, "bold"),
        "md_thought": ("Consolas", 11),
    }
    app.active_persona_level = 6
    app.current_model_tier = "transcendent"
    app.context_size_config = {"transcendent": 163840}
    app.messages = [{"content": "hello world" * 10}]
    app.budget_tracker = BudgetTracker(app=app)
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
    app.save_history = lambda *a, **kw: None
    app._run_self_analysis = lambda *a, **kw: None
    app.lock_and_logout = lambda *a, **kw: None
    return root, app


def test_proxy_dropdown_collapse_preserves_recent_history_after_replace():
    """Regression for TODO:7 & TODO:15 — end_mark gravity must never swallow later history."""
    root, app = _make_headless_app()
    try:
        hist = app.chat_history
        hist.insert(tk.END, "\nPrompt: test\n", ("user",))
        hist.mark_set("user_prompt_end", tk.END + "-1c")
        hist.mark_gravity("user_prompt_end", tk.LEFT)

        app._handle_tool_call_ui_start({"call_id": "c1", "call_name": "read_file", "args": {"path": "a.py"}})
        bid = "tc_block_c1"
        app._handle_tool_call_ui_done({"call_id": "c1", "call_name": "read_file", "args": {"path": "a.py"}, "result": "ok", "ok": True, "duration_ms": 5})

        # Simulate _replace_ai_message("") firing before recent history
        app._replace_ai_message("")
        for i in range(1, 30):
            app._append_to_chat(f"RECENT_LINE_{i}\n", "ai")

        # Open dropdown, then collapse it — recent history must remain intact!
        app._toggle_proxy_dropdown(bid)
        assert app._dropdown_store[bid]["expanded"] is True
        app._toggle_proxy_dropdown(bid)
        assert app._dropdown_store[bid]["expanded"] is False

        full = hist.get("1.0", tk.END)
        for i in range(1, 30):
            assert f"RECENT_LINE_{i}" in full
    finally:
        root.destroy()


def test_build_agents_tab_grid_no_nested_scroll_and_no_token_duplicate():
    root, app = _make_headless_app()
    try:
        parent = tk.Frame(root)
        vars_dict = {
            "delegation_enabled_var": tk.BooleanVar(value=True),
            "delegation_model_mode_var": tk.StringVar(value="per_subagent_model"),
            "subagent_density_var": tk.StringVar(value="all"),
            "cecilia_mode_var": tk.StringVar(value="shadow_wizard"),
            "chain_preset_var": tk.StringVar(value="direct_strike (L2 Search -> L6/7 Approve)"),
            "handoff_target_var": tk.StringVar(value="lvl3_compiler (Staging & Aggregation)"),
            "username_var": tk.StringVar(value="Default"),
            "user_profiles_list": ["Default"],
            "show_def_var": tk.BooleanVar(value=True),
            "show_pub_var": tk.BooleanVar(value=True),
            "user_pref_name_var": tk.StringVar(value=""),
            "user_addr_style_var": tk.StringVar(value="Direct / Plain"),
            "auto_lock_var": tk.StringVar(value="0"),
        }
        if isinstance(getattr(app, "fonts", None), dict) and "ui_button" not in app.fonts:
            app.fonts["ui_button"] = ("Segoe UI", 9)
        agents_tab = build_agents_tab(parent, app, root, vars_dict)
        assert isinstance(agents_tab, tk.Frame)

        outer = build_users_tab(parent, app, root, vars_dict)
        children = outer.winfo_children()
        assert len(children) == 2
        right_col = children[1]
        assert int(right_col.grid_info()["column"]) == 1
        # No nested Canvas in right_col (all tools rendered directly)
        canvases = [w for w in right_col.winfo_children() if isinstance(w, tk.Canvas)]
        assert canvases == []
        # All tools present in tool_exposure_vars + master toggle + subagent caps
        assert len(vars_dict["tool_exposure_vars"]) == len(GemmaToolRegistry.DEFAULT_TOOLS)
        assert "tool_exposure_enabled_var" in vars_dict
        assert set(vars_dict["subagent_cap_vars"].keys()) == {"1", "2", "3", "4", "5", "6"}
    finally:
        root.destroy()


def test_budget_bar_between_stats_and_avatar_expands_on_hover():
    root, app = _make_headless_app()
    try:
        app.right_panel = tk.Canvas(root, width=360, height=700)
        app.avatar_image_item = app.right_panel.create_image(0, 0, anchor="center")
        app.avatar_text_item = app.right_panel.create_text(0, 0, anchor="center", text="AV")
        app._setup_logs_and_stats()
        app.log_window_item = app.right_panel.create_window(0, 0, window=app.log_container, anchor="center")

        app.budget_tracker.add_step_tokens(12500)
        app._tick_budget_bar()
        assert "12.5k" in app.budget_bar_label.cget("text")
        assert app._budget_bar_expanded is False

        app._expand_budget_bar()
        assert app._budget_bar_expanded is True
        detail_txt = app.budget_detail_label.cget("text")
        assert "Session:" in detail_txt
        assert "Caps:" in detail_txt

        app._collapse_budget_bar()
        assert app._budget_bar_expanded is False
    finally:
        root.destroy()


def test_subagents_log_tab_left_of_thought_and_live_streaming():
    root, app = _make_headless_app()
    try:
        app.right_panel = tk.Canvas(root, width=360, height=700)
        app._setup_logs_and_stats()
        assert app.state["log_view"] == "thought"
        # Slot 0 is subagent (left of slot 1 thought)
        sw = app._log_slot_w
        ev0 = types.SimpleNamespace(x=2 + sw // 2)
        app._flip_log_view(ev0)
        assert app.state["log_view"] == "subagent"

        handle_subagent_spawn(app, {"subagent_id": "s1", "level": 2, "label": "[+] Lvl 2 Searcher"})
        handle_subagent_stream(app, {"subagent_id": "s1", "level": 2, "chunk": "Scanning System/..."})
        handle_subagent_done(app, {"subagent_id": "s1", "level": 2, "duration_ms": 120})

        sa_txt = app.subagent_log.get("1.0", tk.END)
        assert "Lvl 2 Searcher" in sa_txt
        assert "Scanning System/..." in sa_txt
        assert "120ms" in sa_txt
    finally:
        root.destroy()


def test_subagent_tier_params_l2_local_and_l4_recovery():
    recorded_params = []
    calls = {"n": 0}

    class _FakeReg:
        def execute(self, name, args):
            if name == "web_search":
                raise AssertionError("L2 local-path task must NOT call web_search!")
            if name == "list_directory":
                return "['subagents.json', 'orchestration_manager.py']"
            return ""

    def _fake_infer(msgs, params, stream_callback=None):
        calls["n"] += 1
        recorded_params.append(dict(params))
        # First call simulates L4 reasoning truncation; second call returns concise answer
        if len(recorded_params) == 2:
            return "<|channel>thought\nlong reasoning without close"
        if len(recorded_params) == 3:
            return "Detected State: Focused. Grounded Strategy: Proceed. Tone Pitfalls: None."
        return "Verified local System/ facts."

    fake_app = types.SimpleNamespace(
        config={"delegation_model_mode": "lvl6_7_model", "offline_mode": True},
        model_paths={"search": "s.gguf", "med": "m.gguf"},
        model_path="orch.gguf",
        current_model_tier="transcendent",
        active_persona_level=6,
        tool_registry=_FakeReg(),
        budget_tracker=BudgetTracker(),
        process_queue=None,
        _run_blocking_inference=_fake_infer,
    )
    orch = OrchestrationManager(app_ref=fake_app)

    # L2 local repo task: must NOT hit web_search, must use L2 temp=0.2 (not orch 1.0) & preserve context_slice
    res2 = orch.run_subagent(
        orchestrator_level=6,
        subagent_level=2,
        task_description="Inspect System/subagents.json in local repo",
        context_slice="LOCAL_SLICE_MARKER",
        params={"temperature": 1.0, "max_tokens": 16384},
    )
    assert res2["ok"] is True
    assert recorded_params[0]["temperature"] == pytest.approx(0.2)
    assert recorded_params[0]["max_tokens"] >= 6144

    # L4 truncation recovery: max_tokens=8192 (not clamped to 4096), temp=0.4, recovers clean answer
    orch._profiles[4]["max_tokens"] = 8192
    res4 = orch.run_subagent(
        orchestrator_level=6,
        subagent_level=4,
        task_description="Analyze tone",
        context_slice="msg",
        params={"temperature": 1.0, "max_tokens": 16384},
    )
    assert res4["ok"] is True
    assert recorded_params[1]["max_tokens"] >= 8192
    assert recorded_params[1]["temperature"] == pytest.approx(0.4)
    assert "Detected State:" in res4["output"]
    assert fake_app.budget_tracker.session_tokens > 0


def test_otl_and_file_edit_refresh_subagent_profiles():
    reloaded = {"count": 0}
    fake_orch = types.SimpleNamespace(reload_subagent_profiles=lambda: reloaded.__setitem__("count", reloaded["count"] + 1))

    dummy = main.ChatbotApp.__new__(main.ChatbotApp)
    dummy.orchestration_manager = fake_orch
    dummy._refresh_prompt_profiles()
    assert reloaded["count"] == 1

    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "subagents.json")
        app_stub = types.SimpleNamespace(
            config={"expanded_file_access": True, "disabled_tools": []},
            orchestration_manager=fake_orch,
        )
        reg = GemmaToolRegistry(app_stub)
        out = reg.execute("write_file", {"path": target, "content": "{}"})
        assert "Success:" in out
        assert reloaded["count"] == 2


def test_subagent_lanes_bank_and_sweep_dry_run():
    import importlib.util
    bank_path = os.path.join(REPO_ROOT, "Training Station", "benchmarks", "wringer", "custom_test_banks", "subagent_lanes_v1.json")
    with open(bank_path, "r", encoding="utf-8") as f:
        bank = json.load(f)
    for lvl in ("lvl1", "lvl2", "lvl3", "lvl4", "lvl5", "lvl6"):
        assert lvl in bank and len(bank[lvl]) == 6

    sweep_path = os.path.join(REPO_ROOT, "Training Station", "benchmarks", "wringer", "run_subagent_sweep.py")
    spec = importlib.util.spec_from_file_location("run_subagent_sweep", sweep_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rc = mod.main(["--dry-run"])
    assert rc == 0
