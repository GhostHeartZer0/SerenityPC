"""
SerenityPC Budget & Limits — ported from Environment M's autonomy limit system.

Ported (limit boxes + enforcement + tracking only; the research engine was NOT ported):
  - Step Max        (max_tokens_per_step)    default 4096
  - Cycle Cap       (max_tokens_per_cycle)   default 32000
  - Session Cap     (max_session_tokens)     default 5000000
  - Tool Cap        (tool_output_token_cap)  default 4096
  - Compact Trigger (compact_trigger_pct)    default 80

Design notes:
  * Caps are user-controllable OVERRIDES, not hard clamps. Sanity bounds are
    deliberately generous so absurdly-high "tokenmaxxing" runs are allowed.
  * Tool Cap is enforced at the single choke point (GemmaToolRegistry.execute)
    with a hard floor of 4096 chars (~1024 tok) so tiny caps never brick output.
  * Session Cap is enforced softly in _run_tool_loop (halts further tool hops
    and logs a budget notice) — generation itself is never hard-killed.
  * Token/Context fill tracking reports BOTH amount and percent.
  * SerenityDev exposure: serenitydev_exposed=False hides delegate_to_serenitydev
    and control_serenitydev from definitions and blocks their execution.
  * Per-tool toggles: config["disabled_tools"] (list of tool names).

Author: Serenity Prime (Lvl 6) — 2026-12-12 port request from Chris.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# --- Defaults (match the EnvM boxes Chris quoted) ---------------------------
DEFAULT_LIMITS: Dict[str, int] = {
    "max_tokens_per_step": 16384,
    "max_tokens_per_cycle": 131072,
    "max_session_tokens": 5000000,
    "tool_output_token_cap": 32768,
    "compact_trigger_pct": 97,
}

# Generous sanity caps — "absurdly high" is allowed, unbounded is not.
SANITY_CAPS: Dict[str, int] = {
    # 256K sanity caps raised: the app ctx ceiling now tracks the model's real n_ctx_train
    # (bounded by KVManager.APP_CTX_CEILING = 10,485,760 — highest openly-available window).
    "max_tokens_per_step": 1048576,    # 1M tok / step (was 256K)
    "max_tokens_per_cycle": 1048576,   # 1M tok / cycle
    "max_session_tokens": 100000000,   # 100M tok / session
    "tool_output_token_cap": 1048576,  # 1M tok / tool obs (was 256K)
    "compact_trigger_pct": 97,
}

FLOORS: Dict[str, int] = {
    "max_tokens_per_step": 256,
    "max_tokens_per_cycle": 1024,
    "max_session_tokens": 4096,
    "tool_output_token_cap": 256,
    "compact_trigger_pct": 95,
}

# Tools gated by the SerenityDev exposure toggle.
SERENITYDEV_TOOLS: Tuple[str, ...] = ("delegate_to_serenitydev", "control_serenitydev")

# Default per-session escalation cap for Part E escalation gates.
DEFAULT_MAX_SESSION_ESCALATIONS = 20

# Hard floor for line-based tool-output truncation (lines).
_TOOL_LINE_FLOOR = 500
_TOOL_CHAR_FLOOR = 4096  # legacy compat alias

# --- Per-tool-call output guard (60/40 head+tail by lines + temp spill) ----
_GUARD_LINE_FLOOR = 200
_GUARD_LINE_CEILING = 100000
_GUARD_CHAR_FLOOR = 2000
_GUARD_CHAR_CEILING = 500000

DEFAULT_TOOL_OUTPUT_GUARD: Dict[str, Any] = {
    "enabled": True,
    "max_lines_per_call": 2000,
    "max_chars_per_call": 120000,
    "head_ratio": 0.6,
    "tail_ratio": 0.4,
    "spill_to_temp_file": True,
    "per_tool_max_lines": {
        "read_file": 2000,
        "read_file_range": 4000,
        "run_terminal_command": 1500,
        "list_directory": 1000,
        "web_search": 1000,
    },
    "per_tool_overrides": {
        "read_file": 2000,
        "read_file_range": 4000,
        "run_terminal_command": 1500,
        "list_directory": 1000,
        "web_search": 1000,
    },
}


def truncate_by_lines(text: str, max_lines: int, head_ratio: float = 0.6) -> Tuple[str, str, int, int]:
    """Split `text` strictly on line boundaries (never mid-line character slicing).

    Returns (head_text, tail_text, total_lines, omitted_lines).
    When `total_lines <= max_lines`, returns (text, "", total_lines, 0).
    """
    raw = "" if text is None else str(text)
    lines = raw.splitlines(keepends=True)
    total_lines = len(lines)
    cap_lines = max(1, int(max_lines))
    if total_lines <= cap_lines:
        return raw, "", total_lines, 0
    hr = max(0.1, min(1.0, float(head_ratio)))
    if hr >= 1.0 or cap_lines == 1:
        head_n = cap_lines
        tail_n = 0
    else:
        head_n = max(1, int(round(cap_lines * hr)))
        if head_n >= cap_lines:
            head_n = cap_lines - 1
        tail_n = max(0, cap_lines - head_n)
    head = "".join(lines[:head_n]).rstrip("\r\n")
    tail = "".join(lines[-tail_n:]).lstrip("\r\n") if tail_n > 0 else ""
    omitted = max(0, total_lines - head_n - tail_n)
    return head, tail, total_lines, omitted


def load_tool_output_guard(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return normalized line-based tool_output_guard settings from cfg."""
    cfg = cfg if isinstance(cfg, dict) else {}
    raw = cfg.get("tool_output_guard")
    raw = raw if isinstance(raw, dict) else {}

    enabled = bool(raw.get("enabled", DEFAULT_TOOL_OUTPUT_GUARD["enabled"]))
    spill = bool(raw.get("spill_to_temp_file", DEFAULT_TOOL_OUTPUT_GUARD["spill_to_temp_file"]))

    if "max_lines_per_call" in raw:
        try:
            max_lines = int(float(str(raw.get("max_lines_per_call")).strip()))
        except Exception:
            max_lines = int(DEFAULT_TOOL_OUTPUT_GUARD["max_lines_per_call"])
        max_lines = max(_GUARD_LINE_FLOOR, min(_GUARD_LINE_CEILING, max_lines))
    else:
        # Upgrade legacy char-only configs (e.g. 12000) to generous line limit
        max_lines = int(DEFAULT_TOOL_OUTPUT_GUARD["max_lines_per_call"])

    try:
        head_ratio = float(raw.get("head_ratio", DEFAULT_TOOL_OUTPUT_GUARD["head_ratio"]))
    except Exception:
        head_ratio = float(DEFAULT_TOOL_OUTPUT_GUARD["head_ratio"])
    head_ratio = max(0.1, min(0.9, head_ratio))
    tail_ratio = round(1.0 - head_ratio, 2)

    overrides: Dict[str, int] = dict(DEFAULT_TOOL_OUTPUT_GUARD["per_tool_max_lines"])
    raw_lines_ovr = raw.get("per_tool_max_lines")
    if isinstance(raw_lines_ovr, dict):
        for k, v in raw_lines_ovr.items():
            try:
                ov = int(float(str(v).strip()))
                overrides[str(k)] = max(_GUARD_LINE_FLOOR, min(_GUARD_LINE_CEILING, ov))
            except Exception:
                pass

    return {
        "enabled": enabled,
        "max_lines_per_call": max_lines,
        "max_chars_per_call": max_lines * 80,
        "head_ratio": head_ratio,
        "tail_ratio": tail_ratio,
        "spill_to_temp_file": spill,
        "per_tool_max_lines": overrides,
        "per_tool_overrides": dict(overrides),
    }


def clamp_int(val: Any, lo: int, hi: int) -> int:
    """Clamp anything int-able into [lo, hi]; falls back to lo on garbage."""
    try:
        v = int(float(str(val).strip()))
    except Exception:
        return int(lo)
    return max(int(lo), min(int(hi), v))


def load_limits(cfg: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """Return the five budget limits from a config dict, clamped to sanity bounds."""
    cfg = cfg if isinstance(cfg, dict) else {}
    out: Dict[str, int] = {}
    for key, default in DEFAULT_LIMITS.items():
        raw = cfg.get(key, default)
        try:
            v = int(float(str(raw).strip()))
        except Exception:
            v = int(default)  # garbage falls back to the default, not the floor
        out[key] = max(int(FLOORS[key]), min(int(SANITY_CAPS[key]), v))
    return out


# Re-entrancy guard: save_budget_vars writes clamped values back into tk
# variables whose write-trace (settings_ui._live_sync_var) re-enters this
# function. Without the guard, every keystroke in a Budget & Limits box
# spawned a nested callback storm: the field got clobbered mid-typing and
# app.save_config() fired dozens of times per keystroke until RecursionError.
# Thread-local so generation/worker threads are unaffected.
_SYNC_STATE = threading.local()


def is_sync_active() -> bool:
    """True while save_budget_vars is echoing clamped values back into UI vars."""
    return bool(getattr(_SYNC_STATE, "active", False))


def save_budget_vars(app: Any, vars_dict: Dict[str, Any], writeback: bool = True) -> Dict[str, Any]:
    """
    Persist Budget & Limits + Tool Exposure vars from the settings window into
    app.config. Called from both settings_ui.py save paths. Missing vars are
    skipped silently (test mocks may not provide them). Returns what was applied.

    writeback=False skips echoing clamped values back into the Entry widgets.
    The live-sync path (every keystroke/trace-write) MUST use it: mutating a
    focused field clobbers in-progress typing. Apply / Save & Close and the
    FocusOut/Enter commit bindings use the default True.
    """
    if is_sync_active():
        return {}  # re-entrant trace callback — bail out (breaks the feedback loop)
    cfg = getattr(app, "config", None)
    if not isinstance(cfg, dict) or not isinstance(vars_dict, dict):
        return {}
    applied: Dict[str, Any] = {}

    for var_key, cfg_key in (
        ("budget_step_var", "max_tokens_per_step"),
        ("budget_cycle_var", "max_tokens_per_cycle"),
        ("budget_session_var", "max_session_tokens"),
        ("budget_tool_var", "tool_output_token_cap"),
        ("compact_trigger_var", "compact_trigger_pct"),
    ):
        var = vars_dict.get(var_key)
        if var is None:
            continue
        try:
            val = int(float(str(var.get()).strip()))
        except Exception:
            val = int(DEFAULT_LIMITS[cfg_key])  # garbage falls back to the default
        val = clamp_int(val, FLOORS[cfg_key], SANITY_CAPS[cfg_key])
        cfg[cfg_key] = val
        applied[cfg_key] = val
        if not writeback:
            continue
        try:
            if str(var.get()) != str(val):  # only echo on an actual change
                _SYNC_STATE.active = True
                try:
                    var.set(str(val))  # reflect clamped value back into the Entry
                finally:
                    _SYNC_STATE.active = False
        except Exception:
            pass

    sd_var = vars_dict.get("serenitydev_exposed_var")
    if sd_var is not None:
        try:
            cfg["serenitydev_exposed"] = bool(sd_var.get())
            applied["serenitydev_exposed"] = cfg["serenitydev_exposed"]
        except Exception:
            pass

    te_var = vars_dict.get("tool_exposure_enabled_var")
    if te_var is not None:
        try:
            cfg["tool_exposure_enabled"] = bool(te_var.get())
            applied["tool_exposure_enabled"] = cfg["tool_exposure_enabled"]
        except Exception:
            pass

    sub_cap_vars = vars_dict.get("subagent_cap_vars")
    if isinstance(sub_cap_vars, dict) and sub_cap_vars:
        base_caps = load_subagent_token_caps(cfg)
        per_lvl = dict(base_caps["per_level"])
        for lvl_k in ("1", "2", "3", "4", "5", "6"):
            svar = sub_cap_vars.get(lvl_k)
            if svar is None:
                continue
            default_v = int(DEFAULT_SUBAGENT_TOKEN_CAPS["per_level"].get(lvl_k, 16384))
            try:
                raw_v = int(float(str(svar.get()).strip()))
            except Exception:
                raw_v = default_v
            clamped_v = clamp_int(raw_v, FLOORS["max_tokens_per_step"], SANITY_CAPS["max_tokens_per_step"])
            per_lvl[lvl_k] = clamped_v
            if writeback:
                try:
                    if str(svar.get()) != str(clamped_v):
                        _SYNC_STATE.active = True
                        try:
                            svar.set(str(clamped_v))
                        finally:
                            _SYNC_STATE.active = False
                except Exception:
                    pass
        new_caps = {
            "l1_l4_floor": min(int(per_lvl[k]) for k in ("1", "2", "3", "4")),
            "l5_plus_floor": min(int(per_lvl[k]) for k in ("5", "6")),
            "per_level": per_lvl,
        }
        cfg["subagent_token_caps"] = new_caps
        if isinstance(cfg.get("budget_limits"), dict):
            cfg["budget_limits"]["subagent_token_caps"] = dict(new_caps)
        applied["subagent_token_caps"] = new_caps

    tool_vars = vars_dict.get("tool_exposure_vars")
    if isinstance(tool_vars, dict) and tool_vars:
        disabled: List[str] = []
        for name, var in tool_vars.items():
            try:
                if not bool(var.get()):
                    disabled.append(str(name))
            except Exception:
                pass
        cfg["disabled_tools"] = disabled
        applied["disabled_tools"] = list(disabled)

    hud_vars = vars_dict.get("hud_budget_metric_vars")
    if isinstance(hud_vars, dict) and hud_vars:
        picked = [str(k) for k, v in hud_vars.items() if bool(v.get())][:3]
        if picked:
            cfg["hud_budget_metrics"] = picked
            applied["hud_budget_metrics"] = list(picked)

    # Persist tool_output_guard settings if any guard UI vars are present.
    tg_en_var = vars_dict.get("tool_guard_enabled_var")
    tg_lines_var = vars_dict.get("tool_guard_max_lines_var")
    tg_max_var = vars_dict.get("tool_guard_max_chars_var")
    tg_spill_var = vars_dict.get("tool_guard_spill_var")
    if any(v is not None for v in (tg_en_var, tg_lines_var, tg_max_var, tg_spill_var)):
        guard_cfg = cfg.get("tool_output_guard")
        if not isinstance(guard_cfg, dict):
            guard_cfg = dict(DEFAULT_TOOL_OUTPUT_GUARD)
            guard_cfg["per_tool_max_lines"] = dict(DEFAULT_TOOL_OUTPUT_GUARD["per_tool_max_lines"])
        else:
            guard_cfg = dict(guard_cfg)
        if tg_en_var is not None:
            try:
                guard_cfg["enabled"] = bool(tg_en_var.get())
            except Exception:
                pass
        if tg_spill_var is not None:
            try:
                guard_cfg["spill_to_temp_file"] = bool(tg_spill_var.get())
            except Exception:
                pass
        if tg_lines_var is not None:
            try:
                glines = int(float(str(tg_lines_var.get()).strip()))
            except Exception:
                glines = int(DEFAULT_TOOL_OUTPUT_GUARD["max_lines_per_call"])
            glines = clamp_int(glines, _GUARD_LINE_FLOOR, _GUARD_LINE_CEILING)
            guard_cfg["max_lines_per_call"] = glines
            if writeback:
                try:
                    if str(tg_lines_var.get()) != str(glines):
                        _SYNC_STATE.active = True
                        try:
                            tg_lines_var.set(str(glines))
                        finally:
                            _SYNC_STATE.active = False
                except Exception:
                    pass
        elif tg_max_var is not None:
            try:
                gmax = int(float(str(tg_max_var.get()).strip()))
            except Exception:
                gmax = int(DEFAULT_TOOL_OUTPUT_GUARD["max_chars_per_call"])
            gmax = clamp_int(gmax, _GUARD_CHAR_FLOOR, _GUARD_CHAR_CEILING)
            guard_cfg["max_chars_per_call"] = gmax
            guard_cfg["max_lines_per_call"] = max(_GUARD_LINE_FLOOR, min(_GUARD_LINE_CEILING, gmax // 60))
            if writeback:
                try:
                    if str(tg_max_var.get()) != str(gmax):
                        _SYNC_STATE.active = True
                        try:
                            tg_max_var.set(str(gmax))
                        finally:
                            _SYNC_STATE.active = False
                except Exception:
                    pass
        cfg["tool_output_guard"] = guard_cfg
        applied["tool_output_guard"] = dict(guard_cfg)

    # Live-apply to the running tracker (if present).
    tracker = getattr(app, "budget_tracker", None)
    if tracker is not None:
        try:
            tracker.refresh_limits(cfg)
        except Exception:
            pass
    return applied


# --- Tool exposure gating----
def tool_is_disabled(name: str, cfg: Optional[Dict[str, Any]]) -> bool:
    """True if master tool exposure is off, the user disabled this tool, or it's a SerenityDev tool while hidden."""
    cfg = cfg if isinstance(cfg, dict) else {}
    if not bool(cfg.get("tool_exposure_enabled", True)):
        return True
    disabled = cfg.get("disabled_tools") or []
    try:
        if name in disabled:
            return True
    except Exception:
        pass
    if name in SERENITYDEV_TOOLS and not bool(cfg.get("serenitydev_exposed", True)):
        return True
    return False


def filter_definitions(defs: List[Dict[str, Any]], cfg: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop tool definitions the user has disabled (or SerenityDev tools when hidden)."""
    out = []
    for d in defs or []:
        try:
            name = d.get("function", {}).get("name", "")
        except Exception:
            name = ""
        if tool_is_disabled(name, cfg):
            continue
        out.append(d)
    return out


def guard_tool_output(
    output: Any,
    tool_name: str = "tool",
    max_lines: Optional[int] = None,
    head_ratio: float = 0.6,
    spill_to_file: bool = True,
    max_chars: Optional[int] = None,
) -> str:
    """Clamp oversized tool output strictly by lines (60/40 head+tail + optional temp-file spill)."""
    s = "" if output is None else str(output)
    if not s:
        return s

    if max_lines is not None:
        eff_lines = max(1, int(max_lines))
    elif max_chars is not None:
        eff_lines = max(20, int(max_chars) // 80)
    else:
        eff_lines = int(DEFAULT_TOOL_OUTPUT_GUARD["max_lines_per_call"])

    head, tail, total_lines, omitted = truncate_by_lines(s, eff_lines, head_ratio=head_ratio)
    if omitted == 0:
        return s

    shown_lines = total_lines - omitted
    spill_path = ""
    spill_note = ""
    if spill_to_file:
        try:
            safe_tool = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tool_name or "tool"))[:40] or "tool"
            fd, tmp_name = tempfile.mkstemp(prefix=f"serenity_tool_{safe_tool}_", suffix=".txt", dir=tempfile.gettempdir())
            with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as tf:
                tf.write(s)
            if os.name != "nt":
                try:
                    os.chmod(tmp_name, 0o600)
                except OSError:
                    pass
            spill_path = tmp_name
            spill_note = f"\nFull output saved to: {tmp_name} (use targeted search/slice instead of dumping the whole file)."
        except Exception:
            spill_path = ""
            spill_note = ""

    if s.lstrip()[:1] in ("{", "["):
        import json as _json
        guarded = _json.dumps({
            "status": "truncated_by_tool_output_guard",
            "tool_name": str(tool_name),
            "max_lines": int(eff_lines),
            "original_lines": total_lines,
            "shown_lines": shown_lines,
            "omitted_lines": omitted,
            "spill_file": spill_path,
            "head_preview": head,
            "tail_preview": tail,
            "note": "Narrow your command filters (e.g., exclude .venv/node_modules or pipe to Select-Object -First N).",
        })
    else:
        head_n = len(head.splitlines()) if head else 0
        tail_n = len(tail.splitlines()) if tail else 0
        banner = (
            f"\n\n... [TOOL OUTPUT TRUNCATED BY GUARD: {total_lines:,} lines exceeded {eff_lines:,} line limit "
            f"(showing first {head_n:,} + last {tail_n:,} lines, omitted {omitted:,} lines).{spill_note} "
            f"Narrow your command filters or read targeted line ranges.] ...\n\n"
        )
        guarded = f"{head}{banner}{tail}"

    spill_tag = f" (spilled to {spill_path})" if spill_path else ""
    print(f"[TOOL GUARD] Clamped {tool_name}: {total_lines} -> {shown_lines} lines{spill_tag}", flush=True)
    return guarded


def apply_tool_output_guard(text: Any, tool_name: str, cfg: Optional[Dict[str, Any]]) -> str:
    """Apply line-based per-tool-call output guard from config (runs before [CTX AUTO-SCALE])."""
    s = "" if text is None else str(text)
    g = load_tool_output_guard(cfg)
    if not g["enabled"]:
        return s

    base_lines = int(g["max_lines_per_call"])
    raw_guard = cfg.get("tool_output_guard") if isinstance(cfg, dict) else None
    raw_lines_ovr = raw_guard.get("per_tool_max_lines") if isinstance(raw_guard, dict) and isinstance(raw_guard.get("per_tool_max_lines"), dict) else {}

    if tool_name in raw_lines_ovr:
        eff_lines = int(g["per_tool_max_lines"].get(tool_name, base_lines))
    else:
        eff_lines = int(g["per_tool_max_lines"].get(tool_name, base_lines))
        cap = load_limits(cfg).get("tool_output_token_cap", DEFAULT_LIMITS["tool_output_token_cap"])
        eff_lines = max(eff_lines, int(cap) // 8)

    return guard_tool_output(
        s,
        tool_name=tool_name,
        max_lines=eff_lines,
        head_ratio=g["head_ratio"],
        spill_to_file=g["spill_to_temp_file"],
    )


def enforce_tool_cap(text: Any, cfg: Optional[Dict[str, Any]]) -> str:
    """
    Truncate tool output strictly by lines derived from tool_output_token_cap
    (floor of 500 lines so small caps never brick an observation; never slices mid-line).
    """
    s = "" if text is None else str(text)
    cap = load_limits(cfg).get("tool_output_token_cap", DEFAULT_LIMITS["tool_output_token_cap"])
    max_lines = max(_TOOL_LINE_FLOOR, int(cap) // 8)
    head, tail, total_lines, omitted = truncate_by_lines(s, max_lines, head_ratio=0.6)
    if omitted == 0:
        return s
    shown_lines = total_lines - omitted
    if s.lstrip()[:1] in ("{", "["):
        import json as _json
        return _json.dumps({
            "status": "truncated_by_tool_cap",
            "tool_output_token_cap": int(cap),
            "max_lines": max_lines,
            "original_lines": total_lines,
            "shown_lines": shown_lines,
            "omitted_lines": omitted,
            "head_preview": head,
            "tail_preview": tail,
        })
    return (
        f"{head}\n\n[TRUNCATED by Tool Cap: showing {shown_lines:,} of {total_lines:,} lines "
        f"(omitted {omitted:,} lines, cap={max_lines:,} lines). Re-read a narrower range / re-query if you need more.]\n\n{tail}"
    )


# --- Token / Context fill tracking----------
_PERSONA_CTX_FALLBACK = {1: 8192, 2: 16384, 3: 32768, 4: 32768, 5: 65536, 6: 131072, 7: 1048576}


class BudgetTracker:
    """
    Thread-safe session token + context fill tracker.

    - add_step_tokens(n) is fed real token counts from the generation workers
      (normal + Deep Cook) — no double counting from the tool loop.
    - Context fill is an ESTIMATE: last 60 messages at ~4 chars/token vs the
      active tier's context_size_config (persona fallback when tier unknown).
    - status_line(app) renders amount + percent for the settings UI label.
    """

    def __init__(self, app: Any = None):
        self.app = app
        self._lock = threading.Lock()
        self.session_tokens: int = 0
        self.last_step_tokens: int = 0
        self.steps_recorded: int = 0
        self.live_prompt_tokens: int = 0
        self.prefill_pct: float = 0.0
        self.kv_cache_hit_pct: float = 0.0
        self.kv_cache_last_matched: int = 0
        self.kv_cache_last_prompt: int = 0
        self.kv_cache_matched_total: int = 0
        self.kv_cache_prompt_total: int = 0
        self.escalation_count: int = 0
        self._limits: Dict[str, int] = dict(DEFAULT_LIMITS)
        if app is not None:
            try:
                self._limits = load_limits(getattr(app, "config", {}) or {})
            except Exception:
                pass

    def refresh_limits(self, cfg: Optional[Dict[str, Any]]) -> None:
        self._limits = load_limits(cfg)

    def add_step_tokens(self, n: Any, estimated: bool = False, prompt_tokens: Optional[int] = None) -> None:
        try:
            n = max(0, int(n or 0))
        except Exception:
            n = 0
        with self._lock:
            self.session_tokens += n
            self.last_step_tokens = n
            self.steps_recorded += 1
            if prompt_tokens is not None and int(prompt_tokens) > 0:
                self.live_prompt_tokens = int(prompt_tokens)

    def update_prefill(self, done_tokens: int, total_tokens: int) -> None:
        with self._lock:
            if total_tokens > 0:
                self.live_prompt_tokens = max(self.live_prompt_tokens, int(total_tokens))
                self.prefill_pct = max(0.0, min(100.0, (float(done_tokens) / float(total_tokens)) * 100.0))
            else:
                self.prefill_pct = 0.0

    def set_live_prompt_tokens(self, tokens: Any) -> None:
        try:
            val = max(0, int(tokens or 0))
        except Exception:
            val = 0
        with self._lock:
            self.live_prompt_tokens = val

    def record_kv_cache_hit(self, matched_tokens: Any, prompt_tokens: Any) -> float:
        try:
            pt = max(0, int(prompt_tokens or 0))
            mt = max(0, min(pt, int(matched_tokens or 0)))
        except Exception:
            pt, mt = 0, 0
        pct = (float(mt) / float(pt)) * 100.0 if pt > 0 else 0.0
        with self._lock:
            self.kv_cache_last_matched = mt
            self.kv_cache_last_prompt = pt
            self.kv_cache_hit_pct = pct
            if pt > 0:
                self.kv_cache_matched_total += mt
                self.kv_cache_prompt_total += pt
        return pct

    def kv_cache_session_hit_pct(self) -> float:
        with self._lock:
            tot_p = self.kv_cache_prompt_total
            tot_m = self.kv_cache_matched_total
        return (float(tot_m) / float(tot_p)) * 100.0 if tot_p > 0 else 0.0

    def reset_session(self) -> None:
        with self._lock:
            self.session_tokens = 0
            self.last_step_tokens = 0
            self.steps_recorded = 0
            self.live_prompt_tokens = 0
            self.prefill_pct = 0.0
            self.kv_cache_hit_pct = 0.0
            self.kv_cache_last_matched = 0
            self.kv_cache_last_prompt = 0
            self.kv_cache_matched_total = 0
            self.kv_cache_prompt_total = 0
            self.escalation_count = 0

    def max_escalations(self, cfg: Optional[Dict[str, Any]] = None) -> int:
        if cfg is None and self.app is not None:
            cfg = getattr(self.app, "config", None)
        raw = (cfg or {}).get("max_session_escalations", DEFAULT_MAX_SESSION_ESCALATIONS) if isinstance(cfg, dict) else DEFAULT_MAX_SESSION_ESCALATIONS
        return clamp_int(raw, 1, 1000)

    @staticmethod
    def _is_unrestricted_cfg(cfg: Any) -> bool:
        if not isinstance(cfg, dict):
            return False
        if bool(cfg.get("operation_security_unrestriction", False)):
            return True
        try:
            return int(cfg.get("max_subagent_access_tier", 2) or 2) >= 5
        except (TypeError, ValueError):
            return False

    def can_escalate(self, cfg: Optional[Dict[str, Any]] = None) -> Tuple[bool, int, int]:
        cap = self.max_escalations(cfg)
        with self._lock:
            cnt = int(self.escalation_count)
        if cfg is None and self.app is not None:
            cfg = getattr(self.app, "config", None)
        if self._is_unrestricted_cfg(cfg):
            return (True, cnt, cap)
        return (cnt < cap, cnt, cap)

    def record_escalation(self) -> int:
        with self._lock:
            self.escalation_count += 1
            return int(self.escalation_count)

    def session_pct(self) -> float:
        cap = int(self._limits.get("max_session_tokens", DEFAULT_LIMITS["max_session_tokens"]) or 0)
        if cap <= 0:
            return 0.0
        with self._lock:
            return min(100.0, (self.session_tokens / cap) * 100.0)

    def context_snapshot(self, app: Any = None) -> Tuple[int, int]:
        """(estimated_used_tokens, context_size_tokens) from the live app, best-effort."""
        app = app or self.app
        if app is None:
            return (0, 0)
        used = 0
        mdl = getattr(app, "model", None)
        try:
            with self._lock:
                live_pt = int(self.live_prompt_tokens)
            msgs = getattr(app, "messages", None) or []
            est = 0
            for m in msgs[-120:]:
                if isinstance(m, dict):
                    c_len = len(str(m.get("content", "") or ""))
                    r_val = m.get("reasoning_content")
                    r_len = len(r_val) if isinstance(r_val, str) else 0
                    tot_len = c_len + r_len
                    if tot_len > 0 or m.get("content", None) is not None:
                        est += max(1, tot_len // 4)
            mdl_nt = 0
            if mdl is not None:
                raw_nt = getattr(mdl, "n_tokens", None)
                if isinstance(raw_nt, int) and not isinstance(raw_nt, bool) and raw_nt > 0:
                    mdl_nt = raw_nt
            if not msgs and live_pt == 0:
                used = 0
            else:
                used = max(live_pt, mdl_nt, est)
        except Exception:
            used = 0
        size = 0
        try:
            if mdl is not None:
                _n_ctx_fn = getattr(mdl, "n_ctx", None)
                _raw_ctx = _n_ctx_fn() if callable(_n_ctx_fn) else getattr(mdl, "_n_ctx", 0)
                if isinstance(_raw_ctx, int) and not isinstance(_raw_ctx, bool) and _raw_ctx > 0:
                    size = _raw_ctx
            tier = str(getattr(app, "current_model_tier", "") or "")
            if size <= 0:
                overrides = getattr(app, "session_context_overrides", None) or {}
                if isinstance(overrides, dict) and tier and int(overrides.get(tier, 0) or 0) > 0:
                    size = int(overrides[tier])
            if size <= 0:
                kv_mgr = getattr(app, "kv_manager", None)
                if kv_mgr is not None and getattr(kv_mgr, "max_context", 0):
                    size = int(kv_mgr.max_context)
            if size <= 0:
                size_cfg = getattr(app, "context_size_config", None) or {}
                if isinstance(size_cfg, dict) and tier:
                    size = int(size_cfg.get(tier, 0) or 0)
        except Exception:
            size = 0
        if size <= 0:
            try:
                lvl = int(getattr(app, "active_persona_level", 3) or 3)
            except Exception:
                lvl = 3
            size = _PERSONA_CTX_FALLBACK.get(lvl, 32768)
        return (used, size)

    def status_line(self, app: Any = None) -> str:
        """Multi-line UI status: session fill, context fill, last step, warnings."""
        app = app or self.app
        lim = dict(self._limits)
        if app is not None:
            try:
                lim = load_limits(getattr(app, "config", {}) or {})
            except Exception:
                pass
        with self._lock:
            sess = self.session_tokens
            last = self.last_step_tokens
            steps = self.steps_recorded
            kv_last = float(self.kv_cache_hit_pct)
            kv_m = int(self.kv_cache_last_matched)
            kv_p = int(self.kv_cache_last_prompt)
            kv_tot_m = int(self.kv_cache_matched_total)
            kv_tot_p = int(self.kv_cache_prompt_total)
        kv_avg = (float(kv_tot_m) / float(kv_tot_p)) * 100.0 if kv_tot_p > 0 else 0.0
        cap = int(lim.get("max_session_tokens", DEFAULT_LIMITS["max_session_tokens"]) or 0)
        pct = (sess / cap * 100.0) if cap > 0 else 0.0
        used, size = self.context_snapshot(app)
        cpct = (used / size * 100.0) if size > 0 else 0.0
        trig = int(lim.get("compact_trigger_pct", DEFAULT_LIMITS["compact_trigger_pct"]) or 80)
        kv_line = f"KV Cache Hit: {kv_last:.1f}% (avg {kv_avg:.1f}%, {kv_m:,}/{kv_p:,} tok)" if kv_tot_p > 0 else "KV Cache Hit: --"
        lines = [
            f"Session: {sess:,} / {cap:,} tok ({pct:.1f}%)",
            f"Context: ~{used:,} / {size:,} tok ({cpct:.1f}%)",
            f"Last step: {last:,} tok   Steps: {steps}",
            kv_line,
        ]
        _cfg_u = getattr(app, "config", None) if app is not None else None
        if not self._is_unrestricted_cfg(_cfg_u):
            if cpct >= trig:
                lines.append(f"[!] Compact due (context >= {trig}%)")
            if cap > 0 and sess >= cap:
                lines.append("[!] Session cap reached — tool loops will halt")
        return "\n".join(lines)

    @staticmethod
    def _fmt_compact_tok(n: int) -> str:
        val = max(0, int(n or 0))
        if val >= 1_000_000:
            return f"{val / 1_000_000:.1f}M"
        if val >= 1_000:
            return f"{val / 1_000:.1f}k"
        return str(val)

    def _snapshot_metrics(self, app: Any = None) -> Dict[str, Any]:
        app = app or self.app
        lim = dict(self._limits)
        if app is not None:
            try:
                lim = load_limits(getattr(app, "config", {}) or {})
            except Exception:
                pass
        with self._lock:
            sess = self.session_tokens
            last = self.last_step_tokens
            steps = self.steps_recorded
        cap = int(lim.get("max_session_tokens", DEFAULT_LIMITS["max_session_tokens"]) or 0)
        pct = (sess / cap * 100.0) if cap > 0 else 0.0
        used, size = self.context_snapshot(app)
        cpct = (used / size * 100.0) if size > 0 else 0.0
        trig = int(lim.get("compact_trigger_pct", DEFAULT_LIMITS["compact_trigger_pct"]) or 80)
        return {
            "lim": lim,
            "sess": sess,
            "last": last,
            "steps": steps,
            "cap": cap,
            "pct": pct,
            "used": used,
            "size": size,
            "cpct": cpct,
            "trig": trig,
        }

    def compact_line(self, app: Any = None) -> Tuple[str, bool]:
        """Single-line configurable 2-3 metric summary + warning flag for the main right panel."""
        m = self._snapshot_metrics(app)
        fmt = self._fmt_compact_tok
        with self._lock:
            pf = float(self.prefill_pct)
            kv_hit = float(self.kv_cache_hit_pct)
        cfg = getattr(app or self.app, "config", {}) if (app or self.app) is not None else {}
        selected = cfg.get("hud_budget_metrics") if isinstance(cfg, dict) else None
        if not isinstance(selected, list) or not selected:
            selected = ["session_tok", "ctx_budget", "step_tok"]
        selected = selected[:3]
        parts: List[str] = []
        for key in selected:
            if key == "prefill_pct":
                parts.append(f"Prefill: {pf:.0f}%")
            elif key == "kv_cache_hit_pct":
                parts.append(f"KV Hit: {kv_hit:.0f}%")
            elif key == "session_tok":
                parts.append(f"Sess: {fmt(m['sess'])}/{fmt(m['cap'])} ({m['pct']:.1f}%)")
            elif key == "step_tok":
                parts.append(f"Step: {fmt(m['last'])}/{fmt(m['lim']['max_tokens_per_step'])}")
            elif key == "ctx_budget":
                parts.append(f"Ctx: {fmt(m['used'])}/{fmt(m['size'])} ({m['cpct']:.1f}%)")
        line = " | ".join(parts) if parts else f"Sess: {fmt(m['sess'])}/{fmt(m['cap'])}"
        cap_hit = m["cap"] > 0 and m["sess"] >= m["cap"]
        cmp_due = m["cpct"] >= m["trig"]
        if self._is_unrestricted_cfg(cfg):
            cap_hit = False
            cmp_due = False
        if cap_hit:
            line += " [!CAP]"
        elif cmp_due:
            line += " [!CMP]"
        return line, bool(cap_hit or cmp_due)

    def expanded_lines(self, app: Any = None) -> str:
        """Multi-line hover detail combining status_line() and active caps."""
        m = self._snapshot_metrics(app)
        lim = m["lim"]
        fmt = self._fmt_compact_tok
        base = self.status_line(app)
        caps = (
            f"Caps: Step {fmt(lim['max_tokens_per_step'])} | "
            f"Cyc {fmt(lim['max_tokens_per_cycle'])} | "
            f"Tool {fmt(lim['tool_output_token_cap'])} | "
            f"Cmp {m['trig']}%"
        )
        return f"{base}\n{caps}"


def estimate_escalation_cost(app: Any, to_lvl: int) -> str:
    """Return a CPU-safe human-readable cost/swap estimate for an escalation prompt."""
    if app is None or getattr(app, "is_cpu_only", False) or getattr(app, "gpu_handle", None) is None:
        return "CPU / RAM mode"
    try:
        import pynvml as _nvml
        info = _nvml.nvmlDeviceGetMemoryInfo(app.gpu_handle)
        vram_gb = float(info.total) / (1024.0 ** 3)
        if vram_gb <= 0:
            return "CPU / RAM mode"
        return f"GPU swap/inference impact (~{vram_gb:.1f} GB VRAM device, target Lvl {int(to_lvl)})"
    except Exception:
        return "CPU / RAM mode"


SUBAGENT_WARN_THRESHOLDS: Tuple[int, ...] = (85, 95)

DEFAULT_SUBAGENT_TOKEN_CAPS: Dict[str, Any] = {
    "l1_l4_floor": 16384,
    "l5_plus_floor": 32768,
    "per_level": {
        "1": 16384,
        "2": 16384,
        "3": 16384,
        "4": 16384,
        "5": 32768,
        "6": 32768,
    },
}


def load_subagent_token_caps(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return normalized subagent_token_caps (l1_l4_floor, l5_plus_floor, per_level 1..6)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    caps_cfg: Dict[str, Any] = {}
    bl = cfg.get("budget_limits")
    if isinstance(bl, dict) and isinstance(bl.get("subagent_token_caps"), dict):
        caps_cfg = bl["subagent_token_caps"]
    elif isinstance(cfg.get("subagent_token_caps"), dict):
        caps_cfg = cfg["subagent_token_caps"]

    lo, hi = FLOORS["max_tokens_per_step"], SANITY_CAPS["max_tokens_per_step"]
    l1_l4_floor = clamp_int(caps_cfg.get("l1_l4_floor", DEFAULT_SUBAGENT_TOKEN_CAPS["l1_l4_floor"]), lo, hi)
    l5_floor = clamp_int(caps_cfg.get("l5_plus_floor", DEFAULT_SUBAGENT_TOKEN_CAPS["l5_plus_floor"]), lo, hi)

    per_lvl: Dict[str, int] = {}
    raw_per = caps_cfg.get("per_level") if isinstance(caps_cfg.get("per_level"), dict) else {}
    for k, default_v in DEFAULT_SUBAGENT_TOKEN_CAPS["per_level"].items():
        val = raw_per.get(k, default_v) if k in raw_per else default_v
        per_lvl[k] = clamp_int(val, lo, hi)

    return {
        "l1_l4_floor": l1_l4_floor,
        "l5_plus_floor": l5_floor,
        "per_level": per_lvl,
    }


def get_subagent_max_tokens(
    level: int,
    profile: Optional[Dict[str, Any]] = None,
    cfg: Optional[Dict[str, Any]] = None,
) -> int:
    """Resolve subagent generation max_tokens from Settings caps or tier floors."""
    lvl = max(1, int(level or 1))
    caps_cfg: Dict[str, Any] = {}
    if isinstance(cfg, dict):
        bl = cfg.get("budget_limits")
        if isinstance(bl, dict) and isinstance(bl.get("subagent_token_caps"), dict):
            caps_cfg = bl["subagent_token_caps"]
        elif isinstance(cfg.get("subagent_token_caps"), dict):
            caps_cfg = cfg["subagent_token_caps"]

    raw_per = caps_cfg.get("per_level") if isinstance(caps_cfg.get("per_level"), dict) else {}
    if str(lvl) in raw_per and raw_per.get(str(lvl)) is not None:
        try:
            explicit_val = int(float(str(raw_per[str(lvl)]).strip()))
            return clamp_int(explicit_val, FLOORS["max_tokens_per_step"], SANITY_CAPS["max_tokens_per_step"])
        except Exception:
            pass

    l1_l4_floor = int(caps_cfg.get("l1_l4_floor", DEFAULT_SUBAGENT_TOKEN_CAPS["l1_l4_floor"]))
    l5_floor = int(caps_cfg.get("l5_plus_floor", DEFAULT_SUBAGENT_TOKEN_CAPS["l5_plus_floor"]))
    tier_floor = l1_l4_floor if lvl <= 4 else l5_floor

    per_lvl = dict(DEFAULT_SUBAGENT_TOKEN_CAPS["per_level"])
    if isinstance(raw_per, dict):
        per_lvl.update(raw_per)

    cfg_lvl_cap = int(per_lvl.get(str(lvl), tier_floor) or tier_floor)
    prof_cap = int((profile or {}).get("max_tokens", cfg_lvl_cap) or cfg_lvl_cap)
    resolved = max(tier_floor, cfg_lvl_cap, prof_cap)
    return clamp_int(resolved, tier_floor, SANITY_CAPS["max_tokens_per_step"])


def check_subagent_limit_warnings(
    used_tokens: int,
    limit_tokens: int,
    warned_thresholds: set,
    level: int = 0,
) -> List[Tuple[int, str]]:
    """Return newly crossed (85%, 95%) warning tuples without truncating output."""
    if limit_tokens <= 0 or used_tokens < 0:
        return []
    pct = (float(used_tokens) / float(limit_tokens)) * 100.0
    triggered: List[Tuple[int, str]] = []
    for thresh in SUBAGENT_WARN_THRESHOLDS:
        if pct >= thresh and thresh not in warned_thresholds:
            warned_thresholds.add(thresh)
            msg = (
                f"[SUBAGENT LVL {int(level)} TOKEN WARNING ({thresh}%)] "
                f"Used ~{int(used_tokens):,} / {int(limit_tokens):,} tokens ({pct:.1f}%). "
                "Output will continue to completion (never truncated)."
            )
            triggered.append((thresh, msg))
    return triggered


def spill_aged_tool_outputs(
    messages: List[Dict[str, Any]],
    spill_dir: Any,
    keep_recent_turns: int = 6,
    min_chars: int = 2000,
) -> Tuple[List[Dict[str, Any]], int]:
    """Losslessly spill aged role=='tool' payloads to disk, leaving recent turns full-fidelity."""
    if not messages:
        return [], 0
    keep_n = max(1, int(keep_recent_turns or 6))
    threshold = max(256, int(min_chars or 2000))
    cutoff = max(0, len(messages) - keep_n)
    out: List[Dict[str, Any]] = []
    spilled = 0
    spill_root = Path(spill_dir) if spill_dir else Path(tempfile.gettempdir()) / "serenity_aged_tools"

    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            out.append(msg)
            continue
        cloned = dict(msg)
        role = str(cloned.get("role", "")).lower()
        content = cloned.get("content")
        if (
            idx < cutoff
            and role == "tool"
            and isinstance(content, str)
            and len(content) > threshold
            and not content.startswith("[Cached: ")
        ):
            try:
                spill_root.mkdir(parents=True, exist_ok=True)
                raw_name = str(cloned.get("name") or cloned.get("tool_call_id") or "tool")
                safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_name)[:32] or "tool"
                fname = f"turn_{idx}_{safe_name}.txt"
                fpath = spill_root / fname
                fpath.write_text(content, encoding="utf-8", errors="replace")
                if os.name != "nt":
                    try:
                        os.chmod(fpath, 0o600)
                    except OSError:
                        pass
                kb = len(content.encode("utf-8", errors="replace")) / 1024.0
                cloned["content"] = f"[Cached: {fname}, {kb:.1f} KB — readable via file tool ({fpath})]"
                spilled += 1
            except Exception:
                pass
        out.append(cloned)
    return out, spilled
