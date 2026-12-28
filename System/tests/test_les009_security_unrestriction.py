"""Regression tests for Operation Security Unrestriction (LES009).

Verifies:
- Six-tier AccessTier (0..5), backward-compat aliases, SECURITY_LEVEL_DESCRIPTIONS,
  is_security_unrestricted(), and check_access_tier() Level 5 bypass.
- autonomy_ui_wiring (0, 5) clamp, T0..T5 radios, Level 5 warning, Quick Settings tier.
- Terminal governance: Level 5 full bypass (including denylist/high-risk/offline),
  Level 4 auto non-high-risk + prompt high-risk (never session-cached), Levels 1..3
  high-risk flat block, denylist > allowlist > Tier 1 precedence, multi-segment check,
  Allow & Allowlist / Deny & Denylist popup persistence, and timeout != denial
  ([APPROVAL TIMEOUT], never [USER DENIED]) for both terminal and inline Python.
- File access governance: Level 5 bypass, exact/path/glob matching without false-positive
  verb-substring collisions, Level 4 read/list auto-allow, popup allowlist/denylist/timeout.
- GemmaToolRegistry.execute allowed_tools bypass & BudgetTracker warning/cap lift at Level 5.
- Real ChatbotApp._confirm_{terminal_command,file_access,inline_python} timeout return value.
- Tab 5 Governance UI (Allowlist / Denylist Listbox + Add/Del + save_config).
"""

import os
import sys
import tempfile
import threading
import tkinter as tk
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from System.autonomy_core import (
    AccessTier,
    SECURITY_LEVEL_DESCRIPTIONS,
    check_access_tier,
    is_security_unrestricted,
)
from System.budget_limits import BudgetTracker
from System.tool_registry import GemmaToolRegistry


def _make_reg(cfg=None, confirm_term=None, confirm_file=None, confirm_inline=None):
    app = MagicMock()
    app.script_dir = REPO_ROOT
    app.config = dict(cfg or {})
    app.vault_manager = None
    app.save_config = MagicMock()
    app._confirm_terminal_command = confirm_term
    app._confirm_file_access = confirm_file
    app._confirm_inline_python = confirm_inline
    app.run_terminal_drawer_command = MagicMock(side_effect=lambda c, cwd=None: f"RAN:{c}")
    return app, GemmaToolRegistry(app)


def test_access_tier_six_levels_aliases_and_l5_bypass():
    assert int(AccessTier.READ_ONLY) == 0
    assert int(AccessTier.SANDBOXED_STRICT) == 1
    assert int(AccessTier.SANDBOXED_LOW_RISK) == 2
    assert int(AccessTier.GUARDED_MEDIUM_ASK) == 3
    assert int(AccessTier.AUTO_ASK_HIGH_RISK) == 4
    assert int(AccessTier.UNRESTRICTED_AUTONOMY) == 5

    # Backward-compatible aliases
    assert AccessTier.RESEARCH_NET == 1
    assert AccessTier.VERIFIED_COMPUTE == 2
    assert AccessTier.ORCHESTRATOR_MCP == 3
    assert AccessTier.AUTONOMOUS_SYS == 4

    for lvl in (1, 2, 3, 4, 5):
        assert lvl in SECURITY_LEVEL_DESCRIPTIONS and SECURITY_LEVEL_DESCRIPTIONS[lvl]

    app = MagicMock()
    app.config = {"offline_mode": True, "max_subagent_access_tier": 5}
    app.vault_manager.has_full_repo_read_access.return_value = False
    assert is_security_unrestricted(app) is True
    ok, _ = check_access_tier(AccessTier.ORCHESTRATOR_MCP, AccessTier.UNRESTRICTED_AUTONOMY, app, require_network=True)
    assert ok is True

    # Legacy boolean switch still works too
    app2 = MagicMock()
    app2.config = {"offline_mode": True, "max_subagent_access_tier": 2, "operation_security_unrestriction": True}
    app2.vault_manager.has_full_repo_read_access.return_value = False
    assert is_security_unrestricted(app2) is True
    ok2, _ = check_access_tier(AccessTier.AUTONOMOUS_SYS, AccessTier.VERIFIED_COMPUTE, app2, require_network=True)
    assert ok2 is True


def test_autonomy_ui_wiring_allows_tier_5_and_syncs_warning():
    from System.autonomy_ui_wiring import (
        init_autonomy_settings_vars,
        inject_access_tier_controls,
        save_autonomy_settings_vars,
    )

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as exc:
        pytest.skip(f"Tkinter display unavailable: {exc}")

    try:
        app = MagicMock()
        app.config = {"max_subagent_access_tier": 5}
        app.fonts = {
            "bold": ("Segoe UI", 9, "bold"),
            "ui_label": ("Segoe UI", 9),
            "ui_small": ("Segoe UI", 8),
            "ui_button": ("Segoe UI", 9),
        }
        vars_dict = {}
        init_autonomy_settings_vars(app, vars_dict)
        assert vars_dict["max_access_tier_var"].get() == "5"

        parent = tk.Frame(root)
        tier_lf = inject_access_tier_controls(parent, app, vars_dict)
        assert "Tool Call Access Tier" in str(tier_lf.cget("text"))
        vars_dict["max_access_tier_var"].set("5")
        save_autonomy_settings_vars(app, vars_dict)
        assert app.config["max_subagent_access_tier"] == 5

        # Upper clamp enforces 5 (not 4)
        vars_dict["max_access_tier_var"].set("99")
        save_autonomy_settings_vars(app, vars_dict)
        assert app.config["max_subagent_access_tier"] == 5
    finally:
        root.destroy()


def test_terminal_level5_bypasses_all_guards_denylist_and_popups():
    cb = MagicMock(return_value=False)
    for cfg in (
        {"max_subagent_access_tier": 5, "offline_mode": True, "tool_command_denylist": ["git", "curl", "clear-disk"]},
        {"max_subagent_access_tier": 2, "operation_security_unrestriction": True, "offline_mode": True, "tool_command_denylist": ["git"]},
    ):
        _, reg = _make_reg(cfg, confirm_term=cb, confirm_inline=cb)
        with patch("System.network_guard.is_offline_mode", return_value=True):
            for cmd in (
                "git stash",
                "Get-Content .env",
                "curl https://example.com",
                'python -c "print(1)"',
                "Clear-Disk -Number 0",
            ):
                out = reg.execute("run_terminal_command", {"command": cmd})
                assert out == f"RAN:{cmd}", f"Level 5 must bypass all guards for {cmd!r}, got: {out}"
    assert cb.call_count == 0


def test_terminal_level4_auto_approves_non_high_risk_and_prompts_high_risk():
    cb_allow = MagicMock(return_value="allow_once")
    _, reg = _make_reg({"max_subagent_access_tier": 4, "offline_mode": True}, confirm_term=cb_allow, confirm_inline=cb_allow)

    with patch("System.network_guard.is_offline_mode", return_value=True):
        # Non-high-risk commands auto-approve without popup at Level 4
        for cmd in ("git stash", 'Write-Output "hi"', 'python -c "print(1)"', "pip install requests"):
            out = reg.execute("run_terminal_command", {"command": cmd})
            assert out == f"RAN:{cmd}", f"Expected Level 4 auto-allow for {cmd!r}, got {out}"
        assert cb_allow.call_count == 0

        # Actual high-risk commands MUST prompt at Level 4 (not flat-block, not auto-allow)
        out_env = reg.execute("run_terminal_command", {"command": "Get-Content .env"})
        assert out_env == "RAN:Get-Content .env"
        assert cb_allow.call_count == 1

        # Clicking allow_session on a high-risk command MUST NOT cache future high-risk prompts
        cb_sess = MagicMock(return_value="allow_session")
        _, reg_s = _make_reg({"max_subagent_access_tier": 4, "offline_mode": True}, confirm_term=cb_sess)
        assert reg_s.execute("run_terminal_command", {"command": "Get-Content .env"}) == "RAN:Get-Content .env"
        assert reg_s.execute("run_terminal_command", {"command": "curl https://example.com"}) == "RAN:curl https://example.com"
        assert cb_sess.call_count == 2

        # Headless Level 4 fails closed on high-risk
        _, reg_hl = _make_reg({"max_subagent_access_tier": 4, "offline_mode": True}, confirm_term=None)
        out_hl = reg_hl.execute("run_terminal_command", {"command": "Get-Content .env"})
        assert out_hl.startswith("[SECURITY RESTRICTION]")


def test_terminal_denylist_allowlist_precedence_and_multisegment():
    cb = MagicMock(return_value=False)
    _, reg = _make_reg(
        {
            "max_subagent_access_tier": 2,
            "offline_mode": False,
            "tool_command_allowlist": ["git", "pip", "Write-Output", "Get-Content"],
            "tool_command_denylist": ["pip", "badverb"],
        },
        confirm_term=cb,
    )

    # Denylist wins over allowlist
    out_deny = reg.execute("run_terminal_command", {"command": "pip install requests"})
    assert out_deny.startswith("[DENYLIST]")

    # Denylist catches multi-segment commands (cd . ; badverb)
    out_multi = reg.execute("run_terminal_command", {"command": "cd . ; badverb --flag"})
    assert out_multi.startswith("[DENYLIST]")

    # Allowlist auto-approves non-high-risk commands without popup
    assert reg.execute("run_terminal_command", {"command": 'Write-Output "ok"'}) == 'RAN:Write-Output "ok"'
    assert reg.execute("run_terminal_command", {"command": "git stash"}) == "RAN:git stash"
    assert cb.call_count == 0

    # High-risk still blocks at Level 2 even if verb is allowlisted
    out_hr = reg.execute("run_terminal_command", {"command": "Get-Content .env"})
    assert out_hr.startswith("[SECURITY RESTRICTION]")
    assert cb.call_count == 0


def test_terminal_and_inline_python_popup_actions_and_timeout_not_denial():
    # 1. allow_and_allowlist persists verb + executes; second call skips popup
    cb_al = MagicMock(return_value="allow_and_allowlist")
    app_al, reg_al = _make_reg({"max_subagent_access_tier": 2}, confirm_term=cb_al)
    assert reg_al.execute("run_terminal_command", {"command": "git stash"}) == "RAN:git stash"
    assert "git" in app_al.config.get("tool_command_allowlist", [])
    app_al.save_config.assert_called()
    assert reg_al.execute("run_terminal_command", {"command": "git reset"}) == "RAN:git reset"
    assert cb_al.call_count == 1

    # 2. deny_and_denylist persists verb + returns [DENYLIST]; second call skips popup
    cb_dl = MagicMock(return_value="deny_and_denylist")
    app_dl, reg_dl = _make_reg({"max_subagent_access_tier": 2}, confirm_term=cb_dl)
    res_dl = reg_dl.execute("run_terminal_command", {"command": "git stash"})
    assert res_dl.startswith("[DENYLIST]")
    assert "git" in app_dl.config.get("tool_command_denylist", [])
    app_dl.save_config.assert_called()
    res_dl2 = reg_dl.execute("run_terminal_command", {"command": "git status"})
    assert res_dl2.startswith("[DENYLIST]")
    assert cb_dl.call_count == 1

    # 3. approval_timeout -> [APPROVAL TIMEOUT], NEVER [USER DENIED]
    cb_to = MagicMock(return_value="approval_timeout")
    _, reg_to = _make_reg({"max_subagent_access_tier": 2}, confirm_term=cb_to, confirm_inline=cb_to)
    res_to = reg_to.execute("run_terminal_command", {"command": "git stash"})
    assert res_to.startswith("[APPROVAL TIMEOUT]")
    assert "[USER DENIED]" not in res_to

    res_py_to = reg_to.execute("run_terminal_command", {"command": 'python -c "print(1)"'})
    assert res_py_to.startswith("[APPROVAL TIMEOUT]")
    assert "[USER DENIED]" not in res_py_to


def test_file_access_level5_denylist_allowlist_no_substring_collision_and_timeout():
    with tempfile.TemporaryDirectory() as ext_dir:
        fmt_file = os.path.join(ext_dir, "format_probe.txt")
        blk_file = os.path.join(ext_dir, "blocked_probe.txt")
        env_file = os.path.join(ext_dir, ".env")
        for fp, content in ((fmt_file, "FMT_OK"), (blk_file, "BLK_DATA"), (env_file, "SECRET=1")):
            with open(fp, "w", encoding="utf-8") as fh:
                fh.write(content)

        # 1. Level 5 bypasses .env sandbox and external popup
        cb_never = MagicMock(return_value="deny")
        _, reg_l5 = _make_reg(
            {"max_subagent_access_tier": 5, "confirm_external_file_ops": True, "tool_command_denylist": ["blocked_probe.txt"]},
            confirm_file=cb_never,
        )
        assert "SECRET=1" in reg_l5.execute("read_file", {"path": env_file})
        assert "BLK_DATA" in reg_l5.execute("read_file", {"path": blk_file})
        assert cb_never.call_count == 0

        # 2. Denylist verb 'rm' must NOT falsely block 'format_probe.txt', while 'blocked_probe.txt' IS blocked
        _, reg_dl = _make_reg(
            {"max_subagent_access_tier": 2, "confirm_external_file_ops": False, "tool_command_denylist": ["rm", "blocked_probe.txt"]},
        )
        assert "FMT_OK" in reg_dl.execute("read_file", {"path": fmt_file})
        assert reg_dl.execute("read_file", {"path": blk_file}).startswith("[DENYLIST]")

        # 3. Level 4 auto-allows external read without popup
        cb_l4 = MagicMock(return_value="deny")
        _, reg_l4 = _make_reg({"max_subagent_access_tier": 4, "confirm_external_file_ops": True}, confirm_file=cb_l4)
        assert "FMT_OK" in reg_l4.execute("read_file", {"path": fmt_file})
        assert cb_l4.call_count == 0

        # 4. File popup timeout -> [APPROVAL TIMEOUT], NEVER [USER DENIED]
        cb_to = MagicMock(return_value="approval_timeout")
        _, reg_to = _make_reg({"max_subagent_access_tier": 2, "confirm_external_file_ops": True}, confirm_file=cb_to)
        out_to = reg_to.execute("read_file", {"path": fmt_file})
        assert out_to.startswith("[APPROVAL TIMEOUT]")
        assert "[USER DENIED]" not in out_to

        # 5. File popup allow_and_allowlist & deny_and_denylist persist to config
        cb_al = MagicMock(return_value="allow_and_allowlist")
        app_al, reg_al = _make_reg({"max_subagent_access_tier": 2, "confirm_external_file_ops": True}, confirm_file=cb_al)
        assert "FMT_OK" in reg_al.execute("read_file", {"path": fmt_file})
        assert fmt_file in app_al.config.get("tool_command_allowlist", [])

        cb_dd = MagicMock(return_value="deny_and_denylist")
        app_dd, reg_dd = _make_reg({"max_subagent_access_tier": 2, "confirm_external_file_ops": True}, confirm_file=cb_dd)
        assert reg_dd.execute("read_file", {"path": blk_file}).startswith("[DENYLIST]")
        assert blk_file in app_dd.config.get("tool_command_denylist", [])


def test_execute_allowed_tools_and_budget_tracker_level5_unrestricted():
    _, reg_l2 = _make_reg({"max_subagent_access_tier": 2})
    res_l2 = reg_l2.execute("list_directory", {"path": "."}, allowed_tools={"read_file"})
    assert res_l2.startswith("[SECURITY RESTRICTION]")

    _, reg_l5 = _make_reg({"max_subagent_access_tier": 5})
    res_l5 = reg_l5.execute("list_directory", {"path": "."}, allowed_tools={"read_file"})
    assert not res_l5.startswith("[SECURITY RESTRICTION]")

    bt = BudgetTracker()
    bt.session_tokens = 10_000_000
    bt.escalation_count = 999
    app_l5 = MagicMock()
    app_l5.config = {"max_subagent_access_tier": 5, "max_session_tokens": 1000, "max_session_escalations": 2}
    app_l5.model = None
    app_l5.messages = []
    ok, _, _ = bt.can_escalate(app_l5.config)
    assert ok is True
    line, warn = bt.compact_line(app_l5)
    assert warn is False
    assert "[!CAP]" not in line and "[!CMP]" not in line
    assert "[!]" not in bt.status_line(app_l5)


def test_main_confirm_modals_return_approval_timeout_on_unanswered_wait():
    import main

    app = main.ChatbotApp.__new__(main.ChatbotApp)
    app.root = MagicMock()
    app.root.after = MagicMock()  # Schedules UI callback, never runs it -> simulates unanswered dialog
    app._active_confirm_events = set()
    app.tool_cancel_event = threading.Event()
    app.stop_process = threading.Event()

    results = {}

    def _worker():
        with patch.object(threading.Event, "wait", return_value=False):
            results["term"] = app._confirm_terminal_command("git stash", REPO_ROOT)
            results["file"] = app._confirm_file_access("read", REPO_ROOT)
            results["inline"] = app._confirm_inline_python('python -c "print(1)"', REPO_ROOT)

    t = threading.Thread(target=_worker)
    t.start()
    t.join(timeout=5)
    assert results == {
        "term": "approval_timeout",
        "file": "approval_timeout",
        "inline": "approval_timeout",
    }


def test_tab5_governance_ui_add_del_persists_lists():
    from System.settings_tabs import build_users_tab

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as exc:
        pytest.skip(f"Tkinter display unavailable: {exc}")

    try:
        app = MagicMock()
        app.config = {"tool_command_allowlist": ["pytest"], "tool_command_denylist": ["rm"]}
        app.save_config = MagicMock()
        app.get_active_username = MagicMock(return_value="Default")
        app.list_user_profiles = MagicMock(return_value=["Default"])
        app.vault_manager = None
        app.fonts = {
            "bold": ("Segoe UI", 9, "bold"),
            "ui_label": ("Segoe UI", 9),
            "ui_small": ("Segoe UI", 8),
            "ui_button": ("Segoe UI", 9),
        }
        vars_dict = {
            "username_var": tk.StringVar(value="Default"),
            "user_profiles_list": ["Default"],
            "show_def_var": tk.BooleanVar(value=True),
            "show_pub_var": tk.BooleanVar(value=True),
            "user_pref_name_var": tk.StringVar(value=""),
            "user_addr_style_var": tk.StringVar(value="Direct / Plain"),
            "auto_lock_var": tk.StringVar(value="0"),
        }
        tab = build_users_tab(root, app, root, vars_dict)

        # Find the two governance Listboxes (Allowlist / Denylist) and their Add/Del controls
        def _walk(w):
            yield w
            for c in w.winfo_children():
                yield from _walk(c)

        boxes = [w for w in _walk(tab) if isinstance(w, tk.Listbox)]
        assert len(boxes) >= 2
        allow_box, deny_box = boxes[0], boxes[1]
        assert allow_box.get(0, "end") == ("pytest",)
        assert deny_box.get(0, "end") == ("rm",)

        # Add a rule to Allowlist via the Entry + Add button
        allow_ent = [w for w in _walk(allow_box.master) if isinstance(w, tk.Entry)][0]
        allow_add = [w for w in _walk(allow_box.master) if isinstance(w, tk.Button) and w.cget("text") == "Add"][0]
        allow_del = [w for w in _walk(allow_box.master) if isinstance(w, tk.Button) and w.cget("text") == "Del"][0]

        allow_ent.insert(0, "cargo")
        allow_add.invoke()
        assert app.config["tool_command_allowlist"] == ["pytest", "cargo"]
        assert allow_box.get(0, "end") == ("pytest", "cargo")
        app.save_config.assert_called()

        # Delete first item ('pytest') via selection + Del button
        allow_box.selection_set(0)
        allow_del.invoke()
        assert app.config["tool_command_allowlist"] == ["cargo"]
        assert allow_box.get(0, "end") == ("cargo",)
    finally:
        root.destroy()
