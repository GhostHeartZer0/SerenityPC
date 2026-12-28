"""Regression tests for SerenityPC TODO lines 3-15 (multi-instance context, immediate
delegate_subtask dropdown, halt_behavior in Quick Settings, research_lifecycle handler,
DMN workspace scan under Users dir, and KV cache hit rate % tracking)."""

import os
import sys
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from main import ChatbotApp
from System.budget_limits import BudgetTracker
from System.orchestration_manager import InstanceContextStore, OrchestrationManager
from System.settings_tabs import build_additional_tab, build_users_tab


def _make_minimal_app(tmp_path: Path) -> ChatbotApp:
    app = ChatbotApp.__new__(ChatbotApp)
    app.script_dir = str(tmp_path)
    app.dirs = {
        "System": str(tmp_path / "System"),
        "Users": str(tmp_path / "Users"),
    }
    os.makedirs(app.dirs["System"], exist_ok=True)
    os.makedirs(app.dirs["Users"], exist_ok=True)
    app.config = {"username": "Tester", "halt_behavior_mode": "off"}
    app.state = {}
    app.fonts = {
        "bold": ("Arial", 9, "bold"),
        "ui_label": ("Arial", 9),
        "ui_small": ("Arial", 8),
        "ui_button": ("Arial", 9),
    }
    app.save_config = MagicMock()
    app._log_and_display = MagicMock()
    app._revert_status_label = MagicMock()
    app.update_persona_display = MagicMock()
    return app


def test_multi_instance_context_save_load_and_ownership(tmp_path):
    app = _make_minimal_app(tmp_path)
    store = InstanceContextStore(app)

    id1 = store.resolve_instance_id(1, "Lvl 1_1")
    id2 = store.resolve_instance_id(1, "Lvl 1_2")
    assert id1 == "Lvl 1_1"
    assert id2 == "Lvl 1_2"

    p1 = store.save_turn(id1, 1, 6, "Task A", "ctx A", "Output A", duration_ms=12.0)
    p2 = store.save_turn(id2, 1, 6, "Task B", "ctx B", "Output B", duration_ms=15.0)
    assert os.path.isfile(p1) and os.path.isfile(p2) and p1 != p2

    ok1, d1, err1 = store.load_context(id1, 1, 6)
    assert ok1 and err1 == "" and len(d1["turns"]) == 1
    assert d1["turns"][0]["output"] == "Output A"

    # Separate ownership: Lvl 5 cannot load Lvl 6's instance, Lvl 7 can.
    ok_bad, _, err_bad = store.load_context(id1, 1, 5)
    assert not ok_bad and "OWNERSHIP ERROR" in err_bad
    ok_l7, _, _ = store.load_context(id1, 1, 7)
    assert ok_l7

    # Level mismatch rejected.
    ok_lvl, _, err_lvl = store.load_context(id1, 2, 6)
    assert not ok_lvl and "OWNERSHIP ERROR" in err_lvl

    # Auto-allocation ('new') picks Lvl 1_3 next.
    id3 = store.resolve_instance_id(1, "new")
    assert id3 == "Lvl 1_3"

    # Reset clears disk file.
    ok_rst, _ = store.reset_instance(id1, 1, 6)
    assert ok_rst and not os.path.exists(p1)


def test_run_subagent_injects_instance_context_into_user_payload(tmp_path):
    app = _make_minimal_app(tmp_path)
    app.active_persona_level = 6
    app.orchestrator_persona_level = 6
    orch = OrchestrationManager(app)
    orch.instance_store.save_turn("Lvl 1_1", 1, 6, "First task", "", "Prior finding X")

    captured = {}

    def _fake_invoke(sub_lvl, sub_id, sys_prompt, user_payload, params, emit_fn, diag_fn, escalation_depth=0):
        captured["sys_prompt"] = sys_prompt
        captured["user_payload"] = user_payload
        return "", "Second finding Y"

    orch._invoke_subagent_llm = _fake_invoke
    res = orch.run_subagent(
        orchestrator_level=6,
        subagent_level=1,
        task_description="Follow-up task",
        instance_id="Lvl 1_1",
        restore_orchestrator=True,
    )
    assert res["ok"] is True
    assert res["instance_id"] == "Lvl 1_1"
    assert "Prior finding X" in captured["user_payload"]
    assert "Prior finding X" not in captured["sys_prompt"]


def test_delegate_subtask_dropdown_shows_message_immediately(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        app = _make_minimal_app(tmp_path)
        app.chat_history = tk.Text(root)
        app.state = {"deep_cook": False, "response_started": True}
        app.thought_stream_buffer = ""
        app.text_buffer = ""
        app._get_persona_label = lambda: "Serenity Prime"
        app._capture_scroll_anchor = lambda _h: (False, 0.0, 0.0)
        app._restore_or_scroll_bottom = lambda *_a, **_kw: None

        ChatbotApp._handle_tool_call_ui_start(
            app,
            {
                "call_id": "tc_del_1",
                "call_name": "delegate_subtask",
                "args": {
                    "subagent_level": 1,
                    "instance_id": "Lvl 1_1",
                    "task_description": "Audit module boundaries carefully.",
                    "context_slice": "slice_alpha",
                },
            },
        )
        reg = app.state["tool_call_ui_registry"]
        assert "tc_del_1" in reg
        block_id = reg["tc_del_1"]["block_id"]
        stored = app._dropdown_store[block_id]["text"]
        assert "Delegating to Subagent Lvl 1 [Lvl 1_1]" in stored
        assert "Audit module boundaries carefully." in stored
        assert "slice_alpha" in stored
        assert "Status: Running..." in stored
        ChatbotApp._toggle_proxy_dropdown(app, block_id)
        body = app.chat_history.get("1.0", tk.END)
        assert "Delegating to Subagent Lvl 1 [Lvl 1_1]" in body
        assert "Audit module boundaries carefully." in body
    finally:
        root.destroy()


def test_halt_behavior_in_quick_settings(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        app = _make_minimal_app(tmp_path)
        app.root = root
        app.btn_sizes = tk.Button(root, text="Quick")
        app.btn_sizes.pack()
        app.config["quick_settings_items"] = ["halt_behavior"]
        app.config["halt_behavior_mode"] = "autocont"

        ChatbotApp.toggle_sizes_popup(app)
        assert app.sizes_popup is not None and app.sizes_popup.winfo_exists()

        combos = []

        def _walk(w):
            if w.winfo_class() == "TCombobox":
                combos.append(w)
            for ch in w.winfo_children():
                _walk(ch)

        _walk(app.sizes_popup)
        assert len(combos) == 1
        assert combos[0].get() == "autocont"
        assert tuple(combos[0].cget("values")) == ("off", "wrapup", "autocont", "respond")
        app.sizes_popup.destroy()

        # Verify Additional Settings exposes the Halt Behavior Quick Settings checkbox.
        win = tk.Toplevel(root)
        vars_dict = {
            "stream_var": tk.StringVar(value="Real-time"),
            "v_behavior": tk.StringVar(value="oneshot"),
            "status_mode_var": tk.StringVar(value="hybrid"),
            "status_anim_var": tk.StringVar(value="pulse"),
            "bg_var": tk.StringVar(value="#111111"),
            "fg_var": tk.StringVar(value="#eeeeee"),
            "accent_var": tk.StringVar(value="#00ffcc"),
            "user_color_var": tk.StringVar(value="#00ffcc"),
            "ai_color_var": tk.StringVar(value="#00d4ff"),
            "think_color_var": tk.StringVar(value="#888888"),
            "show_reasoning_var": tk.BooleanVar(value=True),
            "sound_fx_var": tk.BooleanVar(value=False),
            "tts_enabled_var": tk.BooleanVar(value=False),
            "tts_voice_var": tk.StringVar(value="default"),
            "font_family_var": tk.StringVar(value="Consolas"),
            "font_size_var": tk.IntVar(value=10),
        }
        tab = build_additional_tab(win, app, win, vars_dict)
        win.update_idletasks()
        assert "qs_halt_var" in vars_dict
        win.destroy()
    finally:
        root.destroy()


def test_research_lifecycle_handler_and_dmn_scan_under_users_dir(tmp_path):
    app = _make_minimal_app(tmp_path)
    app.state = {}
    ChatbotApp._handle_research_lifecycle(app, {"running": True})
    assert app.state["research_running"] is True
    ChatbotApp._handle_research_lifecycle(app, {"running": False})
    assert app.state["research_running"] is False

    # Simulate workspace residing under .../Users/<name>/workspace/
    ws = tmp_path / "Users" / "chris" / "workspace"
    (ws / "System").mkdir(parents=True, exist_ok=True)
    (ws / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (ws / "System" / "helper.py").write_text("def f(): pass\n", encoding="utf-8")
    (ws / "Users" / "Tester").mkdir(parents=True, exist_ok=True)
    (ws / "Users" / "Tester" / "secret.json").write_text("{}", encoding="utf-8")

    nodes, peek_parts, _ = ChatbotApp._scan_dmn_workspace_nodes(str(ws), do_peek=True, max_nodes=60)
    norm_nodes = [n.replace("\\", "/") for n in nodes]
    assert "main.py" in norm_nodes
    assert "System/helper.py" in norm_nodes
    assert not any("secret.json" in n for n in norm_nodes)
    assert len(peek_parts) >= 1


def test_kv_cache_hit_rate_tracking_and_hud(tmp_path):
    assert ChatbotApp._compute_kv_prefix_match([10, 20, 30, 40], [10, 20, 99, 40]) == 2
    assert ChatbotApp._compute_kv_prefix_match([], [10, 20]) == 0

    app = _make_minimal_app(tmp_path)
    app.config["hud_budget_metrics"] = ["kv_cache_hit_pct", "session_tok"]
    bt = BudgetTracker(app)
    p1 = bt.record_kv_cache_hit(80, 100)
    assert round(p1, 1) == 80.0
    p2 = bt.record_kv_cache_hit(50, 100)
    assert round(p2, 1) == 50.0
    assert round(bt.kv_cache_session_hit_pct(), 1) == 65.0

    line, _ = bt.compact_line(app)
    assert "KV Hit: 50%" in line
    assert "KV Cache Hit: 50.0% (avg 65.0%" in bt.status_line(app)

    root = tk.Tk()
    root.withdraw()
    try:
        win = tk.Toplevel(root)
        vars_dict = {
            "username_var": tk.StringVar(value="Default"),
            "user_profiles_list": ["Default"],
            "show_def_var": tk.BooleanVar(value=True),
            "show_pub_var": tk.BooleanVar(value=True),
            "user_pref_name_var": tk.StringVar(value=""),
            "user_addr_style_var": tk.StringVar(value="Direct / Plain"),
            "auto_lock_var": tk.StringVar(value="0"),
        }
        build_users_tab(win, app, win, vars_dict)
        assert "kv_cache_hit_pct" in vars_dict.get("hud_budget_metric_vars", {})
        win.destroy()
    finally:
        root.destroy()
