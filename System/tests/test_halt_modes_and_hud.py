"""Regression tests for Halt modes (including autocont stuck-tool recovery), 2-line HUD,
SerenityDev grouped UI, intent-based security, no-DAG recursion, and DMN consolidation."""

import os
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from main import ChatbotApp
from System.orchestration_manager import OrchestrationManager
from System.semantic_vault import SemanticVault
from System.settings_tabs import build_agents_tab, build_users_tab
from System.tool_registry import GemmaToolRegistry, run_shell_command


def test_hud_2line_and_serenitydev_nested_ui():
    root = tk.Tk()
    root.withdraw()
    try:
        app = SimpleNamespace(
            config={"hud_budget_metrics": ["session_tok", "ctx_budget"], "serenitydev_exposed": True},
            fonts={"bold": ("Arial", 9, "bold"), "ui_label": ("Arial", 9), "ui_small": ("Arial", 8), "ui_button": ("Arial", 9)},
        )
        win = tk.Toplevel(root)
        parent = tk.Frame(win)
        vars_dict = {
            "username_var": tk.StringVar(value="Default"),
            "user_profiles_list": ["Default"],
            "show_def_var": tk.BooleanVar(value=True),
            "show_pub_var": tk.BooleanVar(value=True),
            "user_pref_name_var": tk.StringVar(value=""),
            "user_addr_style_var": tk.StringVar(value="Direct / Plain"),
            "auto_lock_var": tk.StringVar(value="0"),
        }
        tab = build_users_tab(parent, app, win, vars_dict)
        win.update_idletasks()

        # Verify HUD Readout label and checkboxes are on separate rows (different parents)
        hud_lbl = None
        hud_ctx_cb = None
        sd_child_cbs = []

        def _walk(w):
            nonlocal hud_lbl, hud_ctx_cb
            if isinstance(w, tk.Label) and w.cget("text") == "HUD Readout (pick 2-3):":
                hud_lbl = w
            elif isinstance(w, tk.Checkbutton):
                txt = str(w.cget("text"))
                if txt == "Ctx":
                    hud_ctx_cb = w
                elif txt in ("delegate_to_serenitydev", "control_serenitydev"):
                    sd_child_cbs.append(w)
            for ch in w.winfo_children():
                _walk(ch)

        _walk(tab)
        assert hud_lbl is not None and hud_ctx_cb is not None
        assert hud_lbl.master is not hud_ctx_cb.master

        # Verify SerenityDev child checkboxes track serenitydev_exposed_var
        assert len(sd_child_cbs) == 2
        assert all(str(cb.cget("state")) == "normal" for cb in sd_child_cbs)
        vars_dict["serenitydev_exposed_var"].set(False)
        assert all(str(cb.cget("state")) == "disabled" for cb in sd_child_cbs)
        win.destroy()
    finally:
        root.destroy()


def test_halt_autocont_kills_stuck_tool_and_resumes_generation(tmp_path):
    app = ChatbotApp.__new__(ChatbotApp)
    app.script_dir = str(tmp_path)
    app.dirs = {"System": str(tmp_path / "System"), "Users": str(tmp_path / "Users")}
    os.makedirs(app.dirs["System"], exist_ok=True)
    os.makedirs(app.dirs["Users"], exist_ok=True)
    app.config = {
        "halt_behavior_mode": "autocont",
        "offline_mode": False,
        "expanded_file_access": True,
        "username": "Tester",
    }
    app.state = {"running": True, "was_halted": False, "soft_halt_mode": None, "active_phase": "generating"}
    app.stop_process = threading.Event()
    app.app_shutdown_event = threading.Event()
    app.tool_cancel_event = threading.Event()
    app.soft_halt_event = threading.Event()
    app._active_tool_procs = set()
    app._active_tool_procs_lock = threading.Lock()
    app._active_confirm_events = set()
    app.process_queue = MagicMock()
    app.thinking_display = None
    app.text_buffer = ""
    app.thought_stream_buffer = ""
    app.messages = []
    app.active_persona_level = 2
    app.orchestrator_persona_level = 2
    app.current_model_tier = "search"
    app.model = None
    app.model_path = ""
    app.vault_manager = None
    app._log_and_display = MagicMock()
    app.set_ui_state = MagicMock()
    app._drain_process_queue = MagicMock()
    app._confirm_terminal_command = lambda cmd, cwd: True

    tr = GemmaToolRegistry(app)
    app.tool_registry = tr

    # Route drawer command through cancellable run_shell_command directly
    def _exec_drawer(cmd, cwd=None):
        p = run_shell_command(
            cmd,
            cwd=cwd or str(tmp_path),
            timeout=30,
            cancel_event=app.tool_cancel_event,
            proc_registry=(app._active_tool_procs, app._active_tool_procs_lock),
        )
        return (p.stdout or "") + (f"\n[STDERR]\n{p.stderr}" if p.stderr else "")

    app.run_terminal_drawer_command = _exec_drawer

    seen_followups = []

    def _fake_infer(msgs, params, **kwargs):
        seen_followups.append(msgs)
        return "Resumed cleanly after halted tool."

    app._run_blocking_inference = _fake_infer
    app._is_preopened_thought_model = lambda *a, **kw: False

    # Trigger autocont Halt while Start-Sleep 30 is running
    def _trigger_halt():
        for _ in range(40):
            if app.state.get("active_phase") == "tool_call":
                break
            time.sleep(0.05)
        ChatbotApp.halt_process(app)

    t0 = time.monotonic()
    threading.Thread(target=_trigger_halt, daemon=True).start()
    out = ChatbotApp._run_tool_loop(
        app,
        '<tool_call>{"name": "run_terminal_command", "arguments": {"command": "Start-Sleep -Seconds 30"}}</tool_call>',
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "run sleep"}],
        {},
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 5.0
    assert out == "Resumed cleanly after halted tool."
    assert not app.stop_process.is_set()
    assert app.state["running"] is True
    assert len(seen_followups) == 1
    assert any("TOOL HALTED BY USER" in str(m.get("content", "")) for m in seen_followups[0])


def test_intent_security_and_no_dag_recursion_and_dmn(tmp_path):
    app = SimpleNamespace(
        script_dir=str(tmp_path),
        dirs={
            "System": str(tmp_path / "System"),
            "Users": str(tmp_path / "Users"),
            "History": str(tmp_path / "History"),
            "Logs": str(tmp_path / "Logs"),
        },
        config={"offline_mode": False, "expanded_file_access": False, "username": "Tester"},
        active_persona_level=2,
        orchestrator_persona_level=6,
        vault_manager=None,
        get_active_username=lambda: "Tester",
        _confirm_terminal_command=lambda cmd, cwd: True,
        run_terminal_drawer_command=lambda cmd, cwd=None: "ok",
    )
    for d in app.dirs.values():
        os.makedirs(d, exist_ok=True)
    (tmp_path / "main.py").write_text("# demo\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("FOO=bar\n", encoding="utf-8")
    (tmp_path / "local.sqlite").write_text("sqlite", encoding="utf-8")
    (tmp_path / "Users" / "Tester").mkdir(parents=True, exist_ok=True)
    (tmp_path / "Users" / "Tester" / "m.dpapi").write_text("secret", encoding="utf-8")

    tr = GemmaToolRegistry(app)
    # Intent-loosened legit ops
    assert "# demo" in tr.execute("read_file", {"path": "main.py"})
    assert "FOO=bar" in tr.execute("read_file", {"path": ".env.example"})
    assert "sqlite" in tr.execute("read_file", {"path": "local.sqlite"})
    assert tr.execute("run_terminal_command", {"command": "Get-ChildItem | Format-Table"}) == "ok"
    assert tr.execute("run_terminal_command", {"command": "git grep vault_state.json"}) == "ok"
    assert tr.execute("run_terminal_command", {"command": "Write-Output $obj.key"}) == "ok"
    # Tightened secrets
    assert "SECURITY RESTRICTION" in tr.execute("read_file", {"path": "Users/Tester/m.dpapi"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "Get-Content Users/Tester/m.dpapi"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "format C:"})

    # No-DAG downward/lateral recursion (Lvl 5 -> Lvl 2)
    orch_app = SimpleNamespace(
        config={"subagent_escalation_gate": "on", "max_recursion_depth": 8, "delegation_model_mode": "lvl6_7_model"},
        dirs={"root": str(tmp_path)},
        script_dir=str(tmp_path),
        is_cpu_only=True,
        gpu_handle=None,
        orchestrator_persona_level=6,
        active_persona_level=6,
        current_model_tier="high",
        model_paths={},
        model=None,
        model_path="",
        root=None,
        stop_process=threading.Event(),
        _run_blocking_inference=lambda msgs, params, **kw: "Verified.",
    )
    mgr = OrchestrationManager(orch_app)
    esc = mgr.request_escalation(5, 2, "Need Lvl 2 verification", depth=3)
    assert esc["ok"] is True

    # DMN recursive consolidation
    sv = SemanticVault(db_path=str(tmp_path / "Users" / "Tester" / "sv.db"))
    for i in range(6):
        sv.store_insight(f"Insight number {i} about local S2S routing", concept_family="architecture")
    consolidated = sv.simmer(max_passes=2, consolidate_insights=True)
    assert consolidated == 1


def test_tool_cancel_event_cleared_after_halt_and_prep_generation(tmp_path):
    app = ChatbotApp.__new__(ChatbotApp)
    app.script_dir = str(tmp_path)
    app.dirs = {"System": str(tmp_path / "System"), "Users": str(tmp_path / "Users")}
    os.makedirs(app.dirs["System"], exist_ok=True)
    os.makedirs(app.dirs["Users"], exist_ok=True)
    app.config = {
        "halt_behavior_mode": "autocont",
        "offline_mode": False,
        "expanded_file_access": True,
        "username": "Tester",
    }
    app.state = {"running": True, "was_halted": False, "soft_halt_mode": None, "active_phase": "generating"}
    app.stop_process = threading.Event()
    app.app_shutdown_event = threading.Event()
    app.tool_cancel_event = threading.Event()
    app.soft_halt_event = threading.Event()
    app._active_tool_procs = set()
    app._active_tool_procs_lock = threading.Lock()
    app._active_confirm_events = set()
    app.process_queue = MagicMock()
    app.thinking_display = None
    app.text_buffer = ""
    app.thought_stream_buffer = ""
    app.messages = []
    app.active_persona_level = 2
    app.orchestrator_persona_level = 2
    app.current_model_tier = "search"
    app.model = None
    app.model_path = ""
    app.vault_manager = None
    app._log_and_display = MagicMock()
    app.set_ui_state = MagicMock()
    app._drain_process_queue = MagicMock()
    app._confirm_terminal_command = lambda cmd, cwd: True

    # 1. Hard halt sets tool_cancel_event; _prep_generation must clear it so next turn doesn't fabricate halt.
    ChatbotApp.halt_process(app, force_off=True)
    assert app.tool_cancel_event.is_set()
    assert ChatbotApp._prep_generation(app) is True
    assert not app.tool_cancel_event.is_set()
    p = run_shell_command(
        "Write-Output 'still_alive'",
        cwd=str(tmp_path),
        timeout=10,
        cancel_event=app.tool_cancel_event,
    )
    assert "TOOL HALTED BY USER" not in (p.stderr or "")
    assert "still_alive" in (p.stdout or "")

    # 2. autocont halt kills stuck tool in _run_tool_loop, clears tool_cancel_event, and next tool runs cleanly.
    tr = GemmaToolRegistry(app)
    app.tool_registry = tr

    def _exec_drawer(cmd, cwd=None):
        proc = run_shell_command(
            cmd,
            cwd=cwd or str(tmp_path),
            timeout=15,
            cancel_event=app.tool_cancel_event,
            proc_registry=(app._active_tool_procs, app._active_tool_procs_lock),
        )
        return (proc.stdout or "") + (f"\n[STDERR]\n{proc.stderr}" if proc.stderr else "")

    app.run_terminal_drawer_command = _exec_drawer
    call_idx = {"n": 0}

    def _fake_infer(msgs, params, **kwargs):
        call_idx["n"] += 1
        if call_idx["n"] == 1:
            return '<tool_call>{"name": "run_terminal_command", "arguments": {"command": "Write-Output \'after_halt_ok\'"}}</tool_call>'
        return "Done."

    app._run_blocking_inference = _fake_infer
    app._is_preopened_thought_model = lambda *a, **kw: False

    def _trigger_halt():
        for _ in range(40):
            if app.state.get("active_phase") == "tool_call":
                break
            time.sleep(0.05)
        ChatbotApp.halt_process(app)

    threading.Thread(target=_trigger_halt, daemon=True).start()
    out = ChatbotApp._run_tool_loop(
        app,
        '<tool_call>{"name": "run_terminal_command", "arguments": {"command": "Start-Sleep -Seconds 30"}}</tool_call>',
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "run"}],
        {},
    )
    assert out == "Done."
    assert not app.tool_cancel_event.is_set()
    # Confirm second tool call wasn't falsely killed
    res_check = app.run_terminal_drawer_command("Write-Output 'second_ok'")
    assert "TOOL HALTED BY USER" not in res_check
    assert "second_ok" in res_check

