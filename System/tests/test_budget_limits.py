r"""
Regression tests for System/budget_limits.py (EnvM limit-box port, 2026-12-12).
Run: .venv\Scripts\python.exe -m pytest System\tests\test_budget_limits.py -q
"""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from System.budget_limits import (  # noqa: E402
    DEFAULT_LIMITS,
    FLOORS,
    SANITY_CAPS,
    BudgetTracker,
    apply_tool_output_guard,
    enforce_tool_cap,
    filter_definitions,
    guard_tool_output,
    load_limits,
    load_tool_output_guard,
    save_budget_vars,
    tool_is_disabled,
)


class _Var:
    """Minimal tk.Variable stand-in."""

    def __init__(self, value):
        self._v = value

    def get(self):
        return self._v

    def set(self, v):
        self._v = v


def _fake_app(**overrides):
    cfg = {"max_session_tokens": 10000}
    cfg.update(overrides.pop("config", {}))
    return types.SimpleNamespace(
        config=cfg,
        messages=[{"content": "hello world this is a test message of some length!!"}],
        context_size_config={"med": 32768},
        current_model_tier="med",
        active_persona_level=3,
        **overrides,
    )


# --- load_limits / clamping-

def test_load_limits_clamps_absurd_high_to_sanity_cap():
    cfg = {"max_tokens_per_step": 99999999}
    L = load_limits(cfg)
    assert L["max_tokens_per_step"] == SANITY_CAPS["max_tokens_per_step"]


def test_load_limits_garbage_falls_back_to_default():
    cfg = {"max_session_tokens": "abc"}
    L = load_limits(cfg)
    assert L["max_session_tokens"] == DEFAULT_LIMITS["max_session_tokens"]


def test_load_limits_floor():
    cfg = {"tool_output_token_cap": 1}
    L = load_limits(cfg)
    assert L["tool_output_token_cap"] == 256


def test_load_limits_defaults_match_chris_boxes():
    L = load_limits({})
    assert L["max_tokens_per_step"] == 16384
    assert L["max_tokens_per_cycle"] == 131072
    assert L["max_session_tokens"] == 5000000
    assert L["tool_output_token_cap"] == 32768
    assert L["compact_trigger_pct"] == 97


def test_generous_headroom_allows_tokenmaxxing():
    # Absurd-but-sane values pass through unclamped.
    cfg = {"max_tokens_per_step": 100000, "max_session_tokens": 50000000, "tool_output_token_cap": 100000}
    L = load_limits(cfg)
    assert L["max_tokens_per_step"] == 100000
    assert L["max_session_tokens"] == 50000000
    assert L["tool_output_token_cap"] == 100000


# --- tool exposure gating----

def test_tool_is_disabled_by_list():
    assert tool_is_disabled("web_search", {"disabled_tools": ["web_search"]})
    assert not tool_is_disabled("web_search", {})
    assert not tool_is_disabled("web_search", {"disabled_tools": ["read_file"]})


def test_serenitydev_exposure_toggle():
    assert tool_is_disabled("control_serenitydev", {"serenitydev_exposed": False})
    assert tool_is_disabled("delegate_to_serenitydev", {"serenitydev_exposed": False})
    assert not tool_is_disabled("control_serenitydev", {"serenitydev_exposed": True})
    assert not tool_is_disabled("control_serenitydev", {})


def test_filter_definitions_drops_hidden():
    defs = [
        {"function": {"name": "web_search"}},
        {"function": {"name": "control_serenitydev"}},
        {"function": {"name": "read_file"}},
    ]
    out = filter_definitions(defs, {"disabled_tools": ["web_search"], "serenitydev_exposed": False})
    assert [d["function"]["name"] for d in out] == ["read_file"]
    out2 = filter_definitions(defs, {})
    assert len(out2) == 3


# --- tool cap enforcement----

def test_enforce_tool_cap_truncates_with_marker():
    big = "\n".join(f"line {i}" for i in range(2000))
    out = enforce_tool_cap(big, {"tool_output_token_cap": 10})
    assert len(out.splitlines()) < 2000
    assert "TRUNCATED by Tool Cap" in out


def test_enforce_tool_cap_passes_short_text():
    assert enforce_tool_cap("short", {"tool_output_token_cap": 10}) == "short"


def test_enforce_tool_cap_hard_floor():
    # Text at/below the 500-line floor is never truncated, even with a tiny cap or long single lines.
    single_long = "x" * 50000
    assert enforce_tool_cap(single_long, {"tool_output_token_cap": 256}) == single_long
    ok_lines = "\n".join("x" * 20 for _ in range(400))
    assert enforce_tool_cap(ok_lines, {"tool_output_token_cap": 256}) == ok_lines
    # Beyond the 500-line floor, truncates strictly by lines + marker.
    many_lines = "\n".join(f"row_{i}" for i in range(800))
    out2 = enforce_tool_cap(many_lines, {"tool_output_token_cap": 256})
    assert out2.startswith("row_0\n")
    assert "TRUNCATED by Tool Cap: showing 500 of 800 lines" in out2


# --- BudgetTracker-----------

def test_tracker_accumulates_and_resets():
    t = BudgetTracker()
    t.add_step_tokens(1500)
    t.add_step_tokens(500)
    assert t.session_tokens == 2000
    assert t.last_step_tokens == 500
    assert t.steps_recorded == 2
    t.reset_session()
    assert t.session_tokens == 0
    assert t.steps_recorded == 0


def test_tracker_status_line_amount_and_percent():
    app = _fake_app()
    t = BudgetTracker(app=app)
    t.add_step_tokens(2500)
    s = t.status_line()
    assert "2,500 / 10,000" in s
    assert "25.0%" in s
    assert "Session:" in s
    assert "Context:" in s
    assert "Last step:" in s


def test_tracker_session_cap_warning():
    app = _fake_app()
    t = BudgetTracker(app=app)
    t.add_step_tokens(10000)
    s = t.status_line()
    assert "Session cap reached" in s


def test_tracker_compact_due_warning():
    app = _fake_app()
    # ~12 est. tokens used (48 chars / 4); a 12-token context = 100% fill >= 80% trigger.
    app.context_size_config = {"med": 12}
    t = BudgetTracker(app=app)
    t.add_step_tokens(1)
    s = t.status_line()
    assert "Compact due" in s


def test_tracker_no_app_is_safe():
    t = BudgetTracker()
    t.add_step_tokens(10)
    s = t.status_line(None)
    assert "Session:" in s


# --- save_budget_vars--------

def test_save_budget_vars_clamps_and_persists():
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    vd = {
        "budget_step_var": _Var("777777777"),
        "budget_session_var": _Var("notanum"),
        "serenitydev_exposed_var": _Var(False),
        "tool_exposure_vars": {"web_search": _Var(False), "read_file": _Var(True)},
    }
    applied = save_budget_vars(app, vd)
    assert app.config["max_tokens_per_step"] == SANITY_CAPS["max_tokens_per_step"]
    assert app.config["max_session_tokens"] == DEFAULT_LIMITS["max_session_tokens"]
    assert app.config["serenitydev_exposed"] is False
    assert app.config["disabled_tools"] == ["web_search"]
    # Entry boxes echo the clamped value back.
    assert vd["budget_step_var"].get() == str(SANITY_CAPS["max_tokens_per_step"])
    assert applied["max_tokens_per_step"] == SANITY_CAPS["max_tokens_per_step"]


def test_save_budget_vars_missing_vars_skipped():
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    applied = save_budget_vars(app, {"delegation_enabled_var": _Var(True)})
    assert applied == {}
    assert "max_tokens_per_step" not in app.config


def test_save_budget_vars_legit_high_value_passes():
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    vd = {"budget_session_var": _Var("5000000"), "budget_tool_var": _Var("8192")}
    save_budget_vars(app, vd)
    assert app.config["max_session_tokens"] == 5000000
    assert app.config["tool_output_token_cap"] == 8192# --- Feedback-loop regression (Budget & Limits boxes, 2026-12-13) ----

class _TkLikeVar(_Var):
    """Emulates tk.Variable: set() fires write-trace callbacks unconditionally,
    even on same-value sets (real Tcl semantics)."""

    def __init__(self, value, callback):
        super().__init__(value)
        self._callback = callback
        self.sets = 0

    def set(self, v):
        self.sets += 1
        self._v = v
        self._callback()


def test_save_budget_vars_no_feedback_loop():
    """Regression: write-back must not re-enter via write-traces (field-clobber storm).
    Mirrors settings_ui._live_sync_var being attached to the budget vars."""
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    calls = {"n": 0}

    def _trace():
        calls["n"] += 1
        save_budget_vars(app, vd, writeback=False)  # mirrors _live_sync_var

    vd = {"budget_step_var": _TkLikeVar("1", _trace)}
    applied = save_budget_vars(app, vd, writeback=True)
    assert calls["n"] <= 1          # at most one re-entrant trace, and it bails immediately
    assert vd["budget_step_var"].sets <= 2
    assert app.config["max_tokens_per_step"] == FLOORS["max_tokens_per_step"]
    assert applied["max_tokens_per_step"] == FLOORS["max_tokens_per_step"]
    assert vd["budget_step_var"].get() == str(FLOORS["max_tokens_per_step"])


def test_save_budget_vars_live_writeback_false_leaves_field_alone():
    """Keystroke path must not clobber in-progress typing."""
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    vd = {"budget_step_var": _TkLikeVar("1", lambda: None)}
    save_budget_vars(app, vd, writeback=False)
    assert vd["budget_step_var"].get() == "1"   # field untouched
    assert vd["budget_step_var"].sets == 0
    assert app.config["max_tokens_per_step"] == FLOORS["max_tokens_per_step"]


def test_save_budget_vars_echo_skipped_when_value_unchanged():
    """No pointless var.set (and no trace firing) when the clamp is a no-op."""
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    vd = {"budget_step_var": _TkLikeVar("4096", lambda: None)}
    save_budget_vars(app, vd, writeback=True)
    assert vd["budget_step_var"].sets == 0
    assert app.config["max_tokens_per_step"] == 4096


def test_set_live_prompt_tokens_overwrites_and_resets():
    t = BudgetTracker()
    t.set_live_prompt_tokens(12000)
    assert t.live_prompt_tokens == 12000
    t.set_live_prompt_tokens(4500)
    assert t.live_prompt_tokens == 4500
    t.set_live_prompt_tokens(0)
    assert t.live_prompt_tokens == 0


def test_context_snapshot_uses_live_model_n_tokens_and_n_ctx():
    mdl = types.SimpleNamespace(n_tokens=9400, n_ctx=lambda: 65536)
    app = _fake_app(model=mdl)
    t = BudgetTracker(app=app)
    used, size = t.context_snapshot()
    assert used == 9400
    assert size == 65536


def test_context_snapshot_zero_when_messages_cleared_and_live_reset():
    mdl = types.SimpleNamespace(n_tokens=9400, n_ctx=lambda: 65536)
    app = _fake_app(model=mdl)
    app.messages = []
    t = BudgetTracker(app=app)
    t.set_live_prompt_tokens(0)
    used, size = t.context_snapshot()
    assert used == 0
    assert size == 65536


# --- tool_output_guard (60/40 head+tail + temp spill) ----

def test_guard_tool_output_passes_under_limit():
    assert guard_tool_output("hello world", "run_terminal_command", max_lines=1500) == "hello world"


def test_guard_tool_output_head_tail_and_spill(tmp_path, monkeypatch):
    import json
    import tempfile
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    head_part = "HEAD_MARKER\n" + "\n".join(f"A_{i}" for i in range(400))
    tail_part = "\n".join(f"B_{i}" for i in range(400)) + "\nTAIL_MARKER"
    raw = head_part + "\n" + tail_part
    out = guard_tool_output(raw, "run_terminal_command", max_lines=100, head_ratio=0.6, spill_to_file=True)
    assert out.startswith("HEAD_MARKER")
    assert out.endswith("TAIL_MARKER")
    assert "TOOL OUTPUT TRUNCATED BY GUARD" in out
    assert "Full output saved to:" in out
    spilled = list(tmp_path.glob("serenity_tool_run_terminal_command_*.txt"))
    assert len(spilled) == 1
    assert spilled[0].read_text(encoding="utf-8") == raw

    # Multi-line JSON output remains valid JSON when truncated by lines
    jraw = json.dumps({"items": [f"item_{i}" for i in range(300)]}, indent=2)
    jout = guard_tool_output(jraw, "web_search", max_lines=50, spill_to_file=False)
    parsed = json.loads(jout)
    assert parsed["status"] == "truncated_by_tool_output_guard"


def test_apply_tool_output_guard_overrides_and_high_token_cap(tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    cfg = {"tool_output_token_cap": 32768}

    # Single long line is NEVER truncated by characters
    rf_ok = "R" * 50000
    assert apply_tool_output_guard(rf_ok, "read_file", cfg) == rf_ok
    rf_big = "\n".join(f"R_{i}" for i in range(5000))
    assert "TOOL OUTPUT TRUNCATED BY GUARD" in apply_tool_output_guard(rf_big, "read_file", cfg)

    # Explicit per_tool_max_lines override respected
    ld_big = "\n".join(f"L_{i}" for i in range(1500))
    cfg_ovr = {"tool_output_guard": {"per_tool_max_lines": {"list_directory": 2000}}}
    assert apply_tool_output_guard(ld_big, "list_directory", cfg_ovr) == ld_big
    cfg_tight = {"tool_output_guard": {"per_tool_max_lines": {"list_directory": 300}}}
    assert "TOOL OUTPUT TRUNCATED BY GUARD" in apply_tool_output_guard(ld_big, "list_directory", cfg_tight)

    # Disabled bypasses guard
    assert apply_tool_output_guard(rf_big, "run_terminal_command", {"tool_output_guard": {"enabled": False}}) == rf_big


def test_save_budget_vars_persists_tool_output_guard():
    app = types.SimpleNamespace(config={}, budget_tracker=None)
    vd = {
        "tool_guard_enabled_var": _Var(False),
        "tool_guard_max_lines_var": _Var("50"),  # below floor 200
        "tool_guard_spill_var": _Var(False),
    }
    save_budget_vars(app, vd, writeback=False)
    assert vd["tool_guard_max_lines_var"].get() == "50"
    assert app.config["tool_output_guard"]["max_lines_per_call"] == 200
    assert app.config["tool_output_guard"]["enabled"] is False
    assert app.config["tool_output_guard"]["spill_to_temp_file"] is False

    save_budget_vars(app, vd, writeback=True)
    assert vd["tool_guard_max_lines_var"].get() == "200"


def test_tool_guard_emits_clamped_log_and_supports_per_tool_max_chars(capsys):
    from System.budget_limits import apply_tool_output_guard
    big = "\n".join(f"X_{i}" for i in range(1000))
    cfg = {"tool_output_guard": {"enabled": True, "max_lines_per_call": 500, "per_tool_max_lines": {"custom_tool": 300}}}
    out = apply_tool_output_guard(big, "custom_tool", cfg)
    assert len(out.splitlines()) < len(big.splitlines())
    captured = capsys.readouterr().out
    assert "[TOOL GUARD] Clamped custom_tool: 1000 -> 300 lines" in captured


def test_get_subagent_max_tokens_enforces_tier_floors():
    from System.budget_limits import get_subagent_max_tokens
    assert get_subagent_max_tokens(1, {"max_tokens": 512}, {}) >= 16384
    assert get_subagent_max_tokens(4, {"max_tokens": 1024}, {}) >= 16384
    assert get_subagent_max_tokens(5, {"max_tokens": 2048}, {}) >= 32768
    assert get_subagent_max_tokens(5, {"max_tokens": 65536}, {}) == 65536


def test_spill_aged_tool_outputs_preserves_recent_and_spills_old(tmp_path):
    from System.budget_limits import spill_aged_tool_outputs
    msgs = [
        {"role": "user", "content": "hi"},
        {"role": "tool", "name": "read_file", "content": "A" * 5000},
        {"role": "assistant", "content": "ok"},
        {"role": "tool", "name": "run_terminal_command", "content": "B" * 5000},
    ]
    out, count = spill_aged_tool_outputs(msgs, tmp_path, keep_recent_turns=2, min_chars=2000)
    assert count == 1
    assert out[1]["content"].startswith("[Cached: turn_1_read_file.txt, ")
    assert out[3]["content"] == "B" * 5000
    assert (tmp_path / "turn_1_read_file.txt").read_text(encoding="utf-8") == "A" * 5000


def test_part_e_escalation_helpers_present():
    from System.budget_limits import DEFAULT_MAX_SESSION_ESCALATIONS, BudgetTracker, estimate_escalation_cost
    assert DEFAULT_MAX_SESSION_ESCALATIONS == 20
    bt = BudgetTracker()
    ok, cnt, cap = bt.can_escalate({"max_session_escalations": 2})
    assert ok is True and cnt == 0 and cap == 2
    assert bt.record_escalation() == 1
    assert isinstance(estimate_escalation_cost(None, 6), str)



def test_master_tool_exposure_toggle_blocks_and_restores():
    defs = [
        {"function": {"name": "web_search"}},
        {"function": {"name": "read_file"}},
    ]
    assert tool_is_disabled("read_file", {"tool_exposure_enabled": False}) is True
    assert filter_definitions(defs, {"tool_exposure_enabled": False}) == []
    assert tool_is_disabled("read_file", {"tool_exposure_enabled": True, "disabled_tools": ["web_search"]}) is False
    assert [d["function"]["name"] for d in filter_definitions(defs, {"tool_exposure_enabled": True, "disabled_tools": ["web_search"]})] == ["read_file"]


def test_subagent_token_caps_load_save_and_warnings():
    from System.budget_limits import (
        check_subagent_limit_warnings,
        get_subagent_max_tokens,
        load_subagent_token_caps,
    )

    app = types.SimpleNamespace(config={}, budget_tracker=None)
    vd = {
        "tool_exposure_enabled_var": _Var(False),
        "subagent_cap_vars": {
            "1": _Var("12000"),
            "2": _Var("20000"),
            "5": _Var("40000"),
        },
    }
    applied = save_budget_vars(app, vd, writeback=True)
    assert app.config["tool_exposure_enabled"] is False
    assert applied["tool_exposure_enabled"] is False
    caps = load_subagent_token_caps(app.config)
    assert caps["per_level"]["1"] == 12000
    assert caps["per_level"]["2"] == 20000
    assert caps["per_level"]["5"] == 40000
    # Explicit Settings caps override subagents.json 420000
    assert get_subagent_max_tokens(1, {"max_tokens": 420000}, app.config) == 12000
    assert get_subagent_max_tokens(5, {"max_tokens": 420000}, app.config) == 40000

    warned = set()
    assert check_subagent_limit_warnings(800, 1000, warned, level=3) == []
    w85 = check_subagent_limit_warnings(850, 1000, warned, level=3)
    assert len(w85) == 1 and w85[0][0] == 85 and "never truncated" in w85[0][1]
    # Does not re-fire 85%
    assert check_subagent_limit_warnings(900, 1000, warned, level=3) == []
    w95 = check_subagent_limit_warnings(950, 1000, warned, level=3)
    assert len(w95) == 1 and w95[0][0] == 95 and "never truncated" in w95[0][1]
