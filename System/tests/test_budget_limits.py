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
    enforce_tool_cap,
    filter_definitions,
    load_limits,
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
    assert L["max_tokens_per_step"] == 4096
    assert L["max_tokens_per_cycle"] == 32000
    assert L["max_session_tokens"] == 5000000
    assert L["tool_output_token_cap"] == 4096
    assert L["compact_trigger_pct"] == 80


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
    big = "x" * 50000
    out = enforce_tool_cap(big, {"tool_output_token_cap": 10})
    assert len(out) < 50000
    assert "TRUNCATED by Tool Cap" in out


def test_enforce_tool_cap_passes_short_text():
    assert enforce_tool_cap("short", {"tool_output_token_cap": 10}) == "short"


def test_enforce_tool_cap_hard_floor():
    # Text at/below the 4096-char floor is never truncated, even with a tiny cap.
    out = enforce_tool_cap("x" * 4000, {"tool_output_token_cap": 256})
    assert out == "x" * 4000
    # Beyond the floor, a tiny cap truncates to exactly floor chars + marker.
    out2 = enforce_tool_cap("x" * 5000, {"tool_output_token_cap": 256})
    assert out2.startswith("x" * 4096)
    assert "TRUNCATED by Tool Cap" in out2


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