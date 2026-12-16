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

import threading
from typing import Any, Dict, List, Optional, Tuple

# --- Defaults (match the EnvM boxes Chris quoted) ---------------------------
DEFAULT_LIMITS: Dict[str, int] = {
    "max_tokens_per_step": 4096,
    "max_tokens_per_cycle": 32000,
    "max_session_tokens": 5000000,
    "tool_output_token_cap": 4096,
    "compact_trigger_pct": 80,
}

# Generous sanity caps — "absurdly high" is allowed, unbounded is not.
SANITY_CAPS: Dict[str, int] = {
    "max_tokens_per_step": 262144,      # 256K tok / step
    "max_tokens_per_cycle": 1048576,   # 1M tok / cycle
    "max_session_tokens": 100000000,   # 100M tok / session
    "tool_output_token_cap": 262144,   # 256K tok / tool obs
    "compact_trigger_pct": 99,
}

FLOORS: Dict[str, int] = {
    "max_tokens_per_step": 256,
    "max_tokens_per_cycle": 1024,
    "max_session_tokens": 4096,
    "tool_output_token_cap": 256,
    "compact_trigger_pct": 10,
}

# Tools gated by the SerenityDev exposure toggle.
SERENITYDEV_TOOLS: Tuple[str, ...] = ("delegate_to_serenitydev", "control_serenitydev")

# Hard floor for tool-output truncation (chars). ~1024 tokens.
_TOOL_CHAR_FLOOR = 4096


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
    """True if the user disabled this tool, or it's a SerenityDev tool while hidden."""
    cfg = cfg if isinstance(cfg, dict) else {}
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


def enforce_tool_cap(text: Any, cfg: Optional[Dict[str, Any]]) -> str:
    """
    Truncate tool output to tool_output_token_cap (approx 4 chars/token).
    Hard floor of 4096 chars so small caps never brick an observation.
    """
    s = "" if text is None else str(text)
    cap = load_limits(cfg).get("tool_output_token_cap", DEFAULT_LIMITS["tool_output_token_cap"])
    max_chars = max(_TOOL_CHAR_FLOOR, int(cap) * 4)
    if len(s) <= max_chars:
        return s
    if s.lstrip()[:1] in ("{", "["):
        # JSON-safe truncation: a raw cut inside a JSON string literal yields
        # invalid JSON (unterminated string / raw control chars), which bricks
        # json.loads() downstream. Emit a valid JSON envelope instead so the
        # observation always parses; the preview preserves the original head.
        import json as _json
        return _json.dumps({
            "status": "truncated_by_tool_cap",
            "tool_output_token_cap": int(cap),
            "max_chars": max_chars,
            "original_length": len(s),
            "preview": s[:max_chars],
        })
    return (
        s[:max_chars]
        + f"\n\n[TRUNCATED by Tool Cap: {int(cap):,} tok (~{max_chars:,} chars). "
        + f"Original length: {len(s):,} chars. Re-read a narrower range / re-query if you need more.]"
    )


# --- Token / Context fill tracking----------
_PERSONA_CTX_FALLBACK = {1: 8192, 2: 16384, 3: 32768, 4: 32768, 5: 65536, 6: 131072, 7: 262144}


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

    def reset_session(self) -> None:
        with self._lock:
            self.session_tokens = 0
            self.last_step_tokens = 0
            self.steps_recorded = 0
            self.live_prompt_tokens = 0
            self.prefill_pct = 0.0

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
        try:
            with self._lock:
                live_pt = int(self.live_prompt_tokens)
            msgs = getattr(app, "messages", None) or []
            est = 0
            for m in msgs[-120:]:
                if isinstance(m, dict):
                    est += max(1, len(str(m.get("content", "") or "")) // 4)
            used = max(live_pt, est)
        except Exception:
            used = 0
        size = 0
        try:
            tier = str(getattr(app, "current_model_tier", "") or "")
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
        cap = int(lim.get("max_session_tokens", DEFAULT_LIMITS["max_session_tokens"]) or 0)
        pct = (sess / cap * 100.0) if cap > 0 else 0.0
        used, size = self.context_snapshot(app)
        cpct = (used / size * 100.0) if size > 0 else 0.0
        trig = int(lim.get("compact_trigger_pct", DEFAULT_LIMITS["compact_trigger_pct"]) or 80)
        lines = [
            f"Session: {sess:,} / {cap:,} tok ({pct:.1f}%)",
            f"Context: ~{used:,} / {size:,} tok ({cpct:.1f}%)",
            f"Last step: {last:,} tok   Steps: {steps}",
        ]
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
        cfg = getattr(app or self.app, "config", {}) if (app or self.app) is not None else {}
        selected = cfg.get("hud_budget_metrics") if isinstance(cfg, dict) else None
        if not isinstance(selected, list) or not selected:
            selected = ["session_tok", "ctx_budget", "step_tok"]
        selected = selected[:3]
        parts: List[str] = []
        for key in selected:
            if key == "prefill_pct":
                parts.append(f"Prefill: {pf:.0f}%")
            elif key == "session_tok":
                parts.append(f"Sess: {fmt(m['sess'])}/{fmt(m['cap'])} ({m['pct']:.1f}%)")
            elif key == "step_tok":
                parts.append(f"Step: {fmt(m['last'])}/{fmt(m['lim']['max_tokens_per_step'])}")
            elif key == "ctx_budget":
                parts.append(f"Ctx: {fmt(m['used'])}/{fmt(m['size'])} ({m['cpct']:.1f}%)")
        line = " | ".join(parts) if parts else f"Sess: {fmt(m['sess'])}/{fmt(m['cap'])}"
        cap_hit = m["cap"] > 0 and m["sess"] >= m["cap"]
        cmp_due = m["cpct"] >= m["trig"]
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
