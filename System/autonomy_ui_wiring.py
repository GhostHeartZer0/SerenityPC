# System/autonomy_ui_wiring.py
"""
Idempotent UI & Settings Wiring for Environment M:
- Tab 3 (Agents): Presets, Shared vs Per-Role Routing, Autonomy Mode, Access Tiers 0-4, Token Caps
- Standard Level Customizer strictly for Levels 1-6 (main persona slider remains at 6 / 7)
- Separate Research Subagent Role Customizer (auditor, adversary, prover, synthesizer, custom)
- Separate Cecilia (Level 7) System Prompt Lock (strictly OFF by default via `allow_cecilia_prompt_override`)
- Quick Settings Autonomy & Research Controls (Mode, Tier, Preset, Launch, Pause & Steer [Wrapup], Hard Abort)
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, scrolledtext, ttk
from typing import Any, Callable, Dict, Optional

from serenity_resources import THEME, PERSONA_PROMPTS

try:
    from System.serenity_utils import ToolTip, bind_entry_limit
    from System.autonomy_core import (
        DEFAULT_AUTONOMY_CONFIG,
        LevelProfileManager,
        apply_dmn_depth_preset,
        estimate_tokens,
        get_role_cook_stage,
        normalize_dmn_config,
    )
    from System.autonomous_research_loop import (
        AutonomousResearchOrchestrator,
        BUILTIN_CORE_PRESETS,
        RESEARCH_PRESETS,
        delete_custom_research_preset,
        get_all_research_presets,
        save_custom_research_preset,
    )
except ImportError:
    from serenity_utils import ToolTip, bind_entry_limit
    from autonomy_core import (
        DEFAULT_AUTONOMY_CONFIG,
        LevelProfileManager,
        apply_dmn_depth_preset,
        estimate_tokens,
        get_role_cook_stage,
        normalize_dmn_config,
    )
    from autonomous_research_loop import (
        AutonomousResearchOrchestrator,
        BUILTIN_CORE_PRESETS,
        RESEARCH_PRESETS,
        delete_custom_research_preset,
        get_all_research_presets,
        save_custom_research_preset,
    )


def init_autonomy_settings_vars(app: Any, vars_dict: Dict[str, Any]) -> None:
    cfg = getattr(app, "config", {}) or {}
    vars_dict["autonomy_mode_var"] = tk.StringVar(value=str(cfg.get("autonomy_mode", DEFAULT_AUTONOMY_CONFIG["autonomy_mode"])))
    vars_dict["max_access_tier_var"] = tk.StringVar(value=str(cfg.get("max_subagent_access_tier", DEFAULT_AUTONOMY_CONFIG["max_subagent_access_tier"])))
    vars_dict["research_preset_var"] = tk.StringVar(value=str(cfg.get("research_preset", DEFAULT_AUTONOMY_CONFIG["research_preset"])))
    vars_dict["research_routing_var"] = tk.StringVar(value=str(cfg.get("research_model_routing", DEFAULT_AUTONOMY_CONFIG["research_model_routing"])))
    role_tiers = cfg.get("research_role_tiers") if isinstance(cfg.get("research_role_tiers"), dict) else {}
    for rk in ("auditor", "adversary", "prover", "synthesizer"):
        vars_dict[f"role_tier_{rk}_var"] = tk.StringVar(value=str(role_tiers.get(rk, "") or ""))
    vars_dict["max_step_tok_var"] = tk.StringVar(value=str(cfg.get("max_tokens_per_step", DEFAULT_AUTONOMY_CONFIG["max_tokens_per_step"])))
    vars_dict["max_cycle_tok_var"] = tk.StringVar(value=str(cfg.get("max_tokens_per_cycle", DEFAULT_AUTONOMY_CONFIG["max_tokens_per_cycle"])))
    vars_dict["max_session_tok_var"] = tk.StringVar(value=str(cfg.get("max_session_tokens", DEFAULT_AUTONOMY_CONFIG["max_session_tokens"])))
    vars_dict["tool_cap_tok_var"] = tk.StringVar(value=str(cfg.get("tool_output_token_cap", DEFAULT_AUTONOMY_CONFIG["tool_output_token_cap"])))
    vars_dict["compact_pct_var"] = tk.StringVar(value=str(cfg.get("compact_trigger_pct", DEFAULT_AUTONOMY_CONFIG["compact_trigger_pct"])))
    vars_dict["allow_cecilia_override_var"] = tk.BooleanVar(value=bool(cfg.get("allow_cecilia_prompt_override", False)))


def save_autonomy_settings_vars(app: Any, vars_dict: Dict[str, Any]) -> None:
    cfg = getattr(app, "config", None)
    if not isinstance(cfg, dict):
        return

    def _safe_int(key: str, default: int, lo: int, hi: int) -> int:
        v = vars_dict.get(key)
        try:
            return max(lo, min(hi, int(str(v.get()).strip())))
        except Exception:
            return default

    if "autonomy_mode_var" in vars_dict:
        cfg["autonomy_mode"] = str(vars_dict["autonomy_mode_var"].get() or "semi_auto")
    if "research_preset_var" in vars_dict:
        val = str(vars_dict["research_preset_var"].get() or "generic")
        all_presets = get_all_research_presets(app)
        cfg["research_preset"] = val if val in all_presets else "generic"
    if "research_routing_var" in vars_dict:
        cfg["research_model_routing"] = str(vars_dict["research_routing_var"].get() or "shared_active")
    role_tiers = dict(cfg.get("research_role_tiers") or {}) if isinstance(cfg.get("research_role_tiers"), dict) else {}
    for rk in ("auditor", "adversary", "prover", "synthesizer"):
        vk = f"role_tier_{rk}_var"
        if vk in vars_dict:
            t_val = str(vars_dict[vk].get() or "").strip()
            if t_val:
                role_tiers[rk] = t_val
            else:
                role_tiers.pop(rk, None)
    cfg["research_role_tiers"] = role_tiers
    if "allow_cecilia_override_var" in vars_dict:
        cfg["allow_cecilia_prompt_override"] = bool(vars_dict["allow_cecilia_override_var"].get())

    cfg["max_subagent_access_tier"] = _safe_int("max_access_tier_var", 2, 0, 5)
    # Canonical Budget & Limits entries live in Tab 5 (budget_limits.save_budget_vars);
    # only fall back to legacy autonomy vars when budget_*_var are absent.
    if "budget_step_var" not in vars_dict:
        cfg["max_tokens_per_step"] = _safe_int("max_step_tok_var", 16384, 256, 1048576)
    if "budget_cycle_var" not in vars_dict:
        cfg["max_tokens_per_cycle"] = _safe_int("max_cycle_tok_var", 131072, 1024, 1048576)
    if "budget_session_var" not in vars_dict:
        cfg["max_session_tokens"] = _safe_int("max_session_tok_var", 5000000, 4096, 100000000)
    if "budget_tool_var" not in vars_dict:
        cfg["tool_output_token_cap"] = _safe_int("tool_cap_tok_var", 32768, 256, 1048576)
    if "compact_trigger_var" not in vars_dict:
        cfg["compact_trigger_pct"] = _safe_int("compact_pct_var", 97, 50, 97)


def ensure_research_orchestrator(app: Any) -> AutonomousResearchOrchestrator:
    orch = getattr(app, "research_orchestrator", None)
    if orch is None:
        orch = AutonomousResearchOrchestrator(app=app)
        setattr(app, "research_orchestrator", orch)
    else:
        cfg = getattr(app, "config", {}) or {}
        orch.autonomy_mode = str(cfg.get("autonomy_mode", orch.autonomy_mode))
        orch.max_access_tier = type(orch.max_access_tier)(int(cfg.get("max_subagent_access_tier", int(orch.max_access_tier))))
        orch.preset = str(cfg.get("research_preset", orch.preset))
        orch.model_routing = str(cfg.get("research_model_routing", orch.model_routing))
    qh = getattr(app, "queue_handlers", None)
    if isinstance(qh, dict) and "research_lifecycle" not in qh and hasattr(app, "_handle_research_lifecycle"):
        qh["research_lifecycle"] = lambda msg: app._handle_research_lifecycle(msg)
    return orch


def launch_research_campaign_dialog(app: Any, parent: Optional[tk.Widget] = None) -> None:
    """Starts or resumes an autonomous research campaign in a daemon thread."""
    orch = ensure_research_orchestrator(app)
    if orch.is_running:
        messagebox.showinfo("Research Loop", "An autonomous research session is already running.", parent=parent)
        return
    cfg = getattr(app, "config", {}) or {}
    preset = str(cfg.get("research_preset", "generic"))
    all_presets = get_all_research_presets(app)
    p_info = all_presets.get(preset, RESEARCH_PRESETS["generic"])
    default_title = "P vs NP Micro-Frontier" if preset in ("complexity_frontier", "p_vs_np_barriers") else p_info.get("title", "Autonomous Research Task")
    goal = simpledialog.askstring(
        "Launch Autonomous Research",
        f"Preset: {p_info.get('title', preset)}\nEnter research goal, topic, or theorem to investigate:",
        initialvalue=getattr(app, "active_research_goal", default_title),
        parent=parent,
    )
    if not goal or not goal.strip():
        return
    setattr(app, "active_research_goal", goal.strip())
    sess_id = getattr(app, "active_research_session_id", f"res_{preset}")
    setattr(app, "active_research_session_id", sess_id)

    def _worker():
        try:
            res = orch.run_research_loop(
                session_id=sess_id,
                problem_title=goal.strip()[:120],
                initial_goal=goal.strip(),
                preset=preset,
            )
            pq = getattr(app, "process_queue", None)
            if pq is not None:
                pq.put({"status": "log_update", "content": f"\n[RESEARCH] Session '{sess_id}' finished: {res}\n"})
        except Exception as exc:
            pq = getattr(app, "process_queue", None)
            if pq is not None:
                pq.put({"status": "log_update", "content": f"\n[RESEARCH ERROR] {exc}\n"})

    threading.Thread(target=_worker, daemon=True).start()


def inject_access_tier_controls(
    parent: tk.Widget,
    app: Any,
    vars_dict: Dict[str, Any],
    bind_radio_contrast_fn: Optional[Callable] = None,
) -> tk.LabelFrame:
    """Renders Tool Call Access Tier (0-5) push-radios and warning banner (Tab 5: Security, Access & Limits)."""
    cfg = getattr(app, "config", {}) or {}
    if "max_access_tier_var" not in vars_dict:
        vars_dict["max_access_tier_var"] = tk.StringVar(
            value=str(cfg.get("max_subagent_access_tier", DEFAULT_AUTONOMY_CONFIG["max_subagent_access_tier"]))
        )
    bg = THEME["bg_color"]
    fg = THEME["fg_color"]
    w_bg = THEME["widget_bg_color"]
    accent = THEME["electric_blue"]

    tier_lf = tk.LabelFrame(
        parent, text="Tool Call Access Tier (0-5)",
        bg=bg, fg=accent, font=app.fonts["bold"], padx=8, pady=6,
    )
    tier_lf.pack(fill=tk.X, pady=(8, 6))

    tier_row = tk.Frame(tier_lf, bg=bg)
    tier_row.pack(anchor="w", pady=(2, 4))
    tier_rbs = []
    for val, txt, tip in [
        ("0", "T0 Read-Only", "Inference + Kiwix ZIM + local FTS5 KB only."),
        ("1", "T1 Research Net", "T0 + live arXiv/ECCC/web lookups (when not offline)."),
        ("2", "T2 Lean Compute", "T1 + sandboxed Lean 4 CLI verifier + SQLite ledger writes."),
        ("3", "T3 MCP / DAG", "T2 + SemanticVault compaction + SerenityDev MCP (72h Vault gate)."),
        ("4", "T4 Auto (Ask High-Risk)", "Level 4: auto-approves non-high-risk calls; prompts for actual high-risk commands."),
        ("5", "T5 Unrestricted", "LES009 Level 5 Unrestricted Autonomy: no popups, no guards, full execution."),
    ]:
        rb = tk.Radiobutton(
            tier_row, text=txt, variable=vars_dict["max_access_tier_var"], value=val,
            indicatoron=False, bg=w_bg, fg="#ff6666" if val in ("4", "5") else fg,
            selectcolor="#cc2222" if val in ("4", "5") else accent,
            activebackground=accent, activeforeground="#000000", font=app.fonts["ui_small"], padx=5,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, tip, app=app)
        tier_rbs.append((rb, val))
    if bind_radio_contrast_fn:
        bind_radio_contrast_fn(vars_dict["max_access_tier_var"], tier_rbs)

    tier_warn_lbl = tk.Label(tier_lf, text="", bg=bg, fg="#ff5555", font=app.fonts["ui_small"])
    tier_warn_lbl.pack(anchor="w", pady=(0, 2))

    def _sync_tier_warning(*_args):
        t = str(vars_dict["max_access_tier_var"].get())
        if t == "5":
            tier_warn_lbl.config(text="WARNING: Level 5 = Unrestricted Autonomy. NO pop-ups, NO guards - full uninterrupted execution.", fg="#ff5555")
        elif t == "4":
            tier_warn_lbl.config(text="Level 4: Auto-approves non-high-risk commands; prompts for actual high-risk calls.", fg="#ff8844")
        elif t == "3":
            vm = getattr(app, "vault_manager", None)
            vet = bool(vm and hasattr(vm, "has_full_repo_read_access") and vm.has_full_repo_read_access(72.0))
            tier_warn_lbl.config(
                text="Tier 3 Verified (72h Veteran Vault Active)." if vet else "Note: Tier 3 repo/MCP scope requires an unlocked 72h+ Vault profile.",
                fg="#00ff88" if vet else "#ffaa44",
            )
        else:
            tier_warn_lbl.config(text="Sandboxed execution active.", fg="#888888")

    vars_dict["max_access_tier_var"].trace_add("write", _sync_tier_warning)
    _sync_tier_warning()
    return tier_lf


def inject_agents_tab_autonomy_controls(
    frame: tk.Frame,
    app: Any,
    win: tk.Toplevel,
    vars_dict: Dict[str, Any],
    bind_radio_contrast_fn: Optional[Callable] = None,
) -> None:
    """Injects Autonomy Policy, Presets, Levels 1-6 Customizer, Research Roles, and Separate Cecilia Lock into Tab 3."""
    if "autonomy_mode_var" not in vars_dict:
        init_autonomy_settings_vars(app, vars_dict)

    bg = THEME["bg_color"]
    fg = THEME["fg_color"]
    w_bg = THEME["widget_bg_color"]
    accent = THEME["electric_blue"]
    hl = THEME.get("accent_highlight", "#00ffcc")

    # --- A. Autonomous Research, Presets, Routing, Access Tiers & Token Guardrails ---
    auto_lf = tk.LabelFrame(
        frame, text="Autonomous Research, Access Tiers & Token Guardrails",
        bg=bg, fg=accent, font=app.fonts["bold"], padx=8, pady=6,
    )
    auto_lf.pack(fill=tk.X, pady=(12, 8))

    # Campaign Preset + Model Routing
    top_cfg = tk.Frame(auto_lf, bg=bg)
    top_cfg.pack(fill=tk.X, pady=(2, 4))
    tk.Label(top_cfg, text="Campaign Preset:", bg=bg, fg=accent, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
    preset_keys_fn = lambda: list(get_all_research_presets(app).keys())
    preset_cb = ttk.Combobox(
        top_cfg, textvariable=vars_dict["research_preset_var"],
        values=preset_keys_fn(), state="readonly", width=20,
    )
    preset_cb.pack(side=tk.LEFT, padx=(0, 4))
    ToolTip(preset_cb, "Includes built-in presets, 'custom', and your '+ New Custom' long-form deep-dive presets.", app=app)

    def _new_custom_preset():
        raw_name = simpledialog.askstring("New Custom Research Preset", "Enter preset name (e.g. ml_systems_deep_dive):", parent=win)
        if not raw_name:
            return
        slug = LevelProfileManager.sanitize_preset_slug(raw_name)
        if not slug:
            return
        base_custom = dict(RESEARCH_PRESETS["custom"])
        base_custom["title"] = raw_name.strip()
        saved_slug, _ = save_custom_research_preset(slug, base_custom, app=app)
        preset_cb["values"] = preset_keys_fn()
        vars_dict["research_preset_var"].set(saved_slug)
        _load_preset_editor()

    def _del_custom_preset():
        cur_p = str(vars_dict["research_preset_var"].get() or "")
        if cur_p in BUILTIN_CORE_PRESETS:
            return
        if delete_custom_research_preset(cur_p, app=app):
            preset_cb["values"] = preset_keys_fn()
            if cur_p != "custom":
                vars_dict["research_preset_var"].set("custom")
            _load_preset_editor()

    btn_new_custom = tk.Button(top_cfg, text="+ New Custom", command=_new_custom_preset, bg=w_bg, fg=hl, font=app.fonts["ui_small"], padx=5)
    btn_new_custom.pack(side=tk.LEFT, padx=(0, 2))
    ToolTip(btn_new_custom, "Create a new custom long-form research campaign preset.", app=app)
    del_preset_btn = tk.Button(top_cfg, text="Del", command=_del_custom_preset, bg=w_bg, fg="#ff8888", font=app.fonts["ui_small"], padx=4)
    del_preset_btn.pack(side=tk.LEFT, padx=(0, 8))
    ToolTip(del_preset_btn, "Delete the currently selected custom research preset.", app=app)

    tk.Label(top_cfg, text="Routing:", bg=bg, fg=accent, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(4, 4))
    rt_rbs = []
    for r_val, r_txt, r_tip in [
        ("shared_active", "Active Model (Shared)", "Use the currently loaded model for all research subagent roles."),
        ("per_role", "Per-Role Override", "Route Auditor, Adversary, Prover, and Synthesizer to separate model tiers."),
    ]:
        rb = tk.Radiobutton(
            top_cfg, text=r_txt, variable=vars_dict["research_routing_var"], value=r_val,
            indicatoron=False, bg=w_bg, fg=fg, selectcolor=accent,
            activebackground=accent, activeforeground="#000000", font=app.fonts["ui_small"], padx=6,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, r_tip, app=app)
        rt_rbs.append((rb, r_val))
    if bind_radio_contrast_fn:
        bind_radio_contrast_fn(vars_dict["research_routing_var"], rt_rbs)

    # Custom / Long-Form Preset Editor
    ced_lf = tk.LabelFrame(
        auto_lf, text="Preset & Long-Form Deep-Dive Configuration",
        bg=bg, fg=hl, font=app.fonts["ui_small"], padx=6, pady=4,
    )
    ced_lf.pack(fill=tk.X, pady=(2, 6))

    ced_r1 = tk.Frame(ced_lf, bg=bg)
    ced_r1.pack(fill=tk.X, pady=(0, 3))
    p_title_var = tk.StringVar(value="")
    p_cycles_var = tk.StringVar(value="8")
    p_longform_var = tk.BooleanVar(value=True)
    p_adv_var = tk.BooleanVar(value=True)
    p_barriers_var = tk.BooleanVar(value=False)
    p_lean_var = tk.BooleanVar(value=False)

    tk.Label(ced_r1, text="Title:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 3))
    ent_title = tk.Entry(ced_r1, textvariable=p_title_var, width=28, bg=w_bg, fg=fg, insertbackground=accent)
    ent_title.pack(side=tk.LEFT, padx=(0, 8))
    ToolTip(ent_title, "Display title for this research campaign preset.", app=app)
    tk.Label(ced_r1, text="Max Cycles:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 3))
    ent_cycles = tk.Entry(ced_r1, textvariable=p_cycles_var, width=4, bg=w_bg, fg=fg, insertbackground=accent)
    ent_cycles.pack(side=tk.LEFT, padx=(0, 8))
    ToolTip(ent_cycles, "Maximum Auditor-Adversary-Prover-Synthesizer cycles (1-50).", app=app)

    def _save_preset_edits():
        cur_p = str(vars_dict["research_preset_var"].get() or "custom")
        target_slug = "custom" if cur_p in BUILTIN_CORE_PRESETS else cur_p
        try:
            mc = max(1, min(50, int(str(p_cycles_var.get()).strip())))
        except Exception:
            mc = 8
        payload = {
            "title": p_title_var.get().strip() or target_slug.replace("_", " ").title(),
            "goal_guidance": p_guid_txt.get("1.0", tk.END).strip(),
            "long_form_deep_dive": bool(p_longform_var.get()),
            "use_adversary": bool(p_adv_var.get()),
            "require_barriers": bool(p_barriers_var.get()),
            "require_lean": bool(p_lean_var.get()),
            "max_cycles": mc,
        }
        saved_slug, saved_p = save_custom_research_preset(target_slug, payload, app=app)
        preset_cb["values"] = preset_keys_fn()
        vars_dict["research_preset_var"].set(saved_slug)
        _load_preset_editor()
        messagebox.showinfo("Custom Preset", f"Saved preset '{saved_slug}' to:\n{saved_p}", parent=win)

    btn_save_preset = tk.Button(ced_r1, text="Save Preset", command=_save_preset_edits, bg=THEME["button_active_color"], fg=hl, font=app.fonts["ui_small"], padx=6)
    btn_save_preset.pack(side=tk.RIGHT)
    ToolTip(btn_save_preset, "Save edits to the selected custom preset (built-in core presets save as 'custom').", app=app)

    ced_r2 = tk.Frame(ced_lf, bg=bg)
    ced_r2.pack(fill=tk.X, pady=(0, 3))
    for cb_lbl, cb_var, cb_tip in [
        ("Long-Form Deep Dive", p_longform_var, "Allow multi-section deep-dive synthesis instead of single-lemma formalization."),
        ("Adversary Audit", p_adv_var, "Run Slow Cooker adversary critique against each proposed hypothesis."),
        ("Complexity Barriers", p_barriers_var, "Enforce relativization, natural-proof, and algebrization barrier checks."),
        ("Require Lean 4", p_lean_var, "Require sorry-free Lean 4 verification before accepting a cycle."),
    ]:
        cb_p = tk.Checkbutton(ced_r2, text=cb_lbl, variable=cb_var, bg=bg, fg=fg, selectcolor=w_bg, font=app.fonts["ui_small"])
        cb_p.pack(side=tk.LEFT, padx=(0, 8))
        ToolTip(cb_p, cb_tip, app=app)

    p_guid_txt = scrolledtext.ScrolledText(ced_lf, height=3, wrap=tk.WORD, bg=w_bg, fg=fg, insertbackground=accent, font=app.fonts["ui_small"])
    p_guid_txt.pack(fill=tk.X, pady=(0, 2))

    def _load_preset_editor(*_args):
        all_p = get_all_research_presets(app)
        cur_p = str(vars_dict["research_preset_var"].get() or "generic")
        entry = all_p.get(cur_p, RESEARCH_PRESETS["generic"])
        p_title_var.set(str(entry.get("title", cur_p)))
        p_cycles_var.set(str(entry.get("max_cycles", 8)))
        p_longform_var.set(bool(entry.get("long_form_deep_dive", False)))
        p_adv_var.set(bool(entry.get("use_adversary", True)))
        p_barriers_var.set(bool(entry.get("require_barriers", False)))
        p_lean_var.set(bool(entry.get("require_lean", False)))
        p_guid_txt.delete("1.0", tk.END)
        p_guid_txt.insert("1.0", str(entry.get("goal_guidance", "")))
        del_preset_btn.config(state="disabled" if cur_p in BUILTIN_CORE_PRESETS else "normal")

    preset_cb.bind("<<ComboboxSelected>>", _load_preset_editor)
    _load_preset_editor()

    # Per-Role Model Tier Overrides (active when Per-Role Override selected)
    rt_row = tk.Frame(auto_lf, bg=bg)
    rt_row.pack(fill=tk.X, pady=(0, 6))
    tk.Label(rt_row, text="Per-Role Tiers:", bg=bg, fg=accent, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
    tier_choices = ["", "fast", "search", "low", "med", "high", "secret", "deep_cook"]
    role_tier_cbs = []
    for rk, r_short in [("auditor", "Simmer"), ("adversary", "SlowCooker"), ("prover", "Furnace"), ("synthesizer", "Bake")]:
        tk.Label(rt_row, text=f"{r_short}:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(2, 2))
        rcb = ttk.Combobox(rt_row, textvariable=vars_dict[f"role_tier_{rk}_var"], values=tier_choices, state="readonly", width=9)
        rcb.pack(side=tk.LEFT, padx=(0, 4))
        ToolTip(rcb, f"Model tier override for {r_short} ({rk}) when Per-Role Override routing is active.", app=app)
        role_tier_cbs.append(rcb)

    def _sync_role_tier_state(*_args):
        st = "readonly" if vars_dict["research_routing_var"].get() == "per_role" else "disabled"
        for rcb in role_tier_cbs:
            rcb.config(state=st)

    vars_dict["research_routing_var"].trace_add("write", _sync_role_tier_state)
    _sync_role_tier_state()

    # Autonomy Mode push-radios
    tk.Label(auto_lf, text="Autonomy Execution Mode:", bg=bg, fg=accent, font=app.fonts["ui_label"]).pack(anchor="w")
    mode_row = tk.Frame(auto_lf, bg=bg)
    mode_row.pack(anchor="w", pady=(2, 6))
    mode_rbs = []
    for val, txt, tip in [
        ("manual", "Manual (1 Step)", "Pauses after every cycle for inspection."),
        ("semi_auto", "Semi-Auto (Verified Gate)", "Runs continuously; pauses when Lean 4 verifies a novel lemma."),
        ("full_auto", "Full Auto (Bounded)", "Runs autonomously until session token cap or human interrupt."),
    ]:
        rb = tk.Radiobutton(
            mode_row, text=txt, variable=vars_dict["autonomy_mode_var"], value=val,
            indicatoron=False, bg=w_bg, fg=fg, selectcolor=accent,
            activebackground=accent, activeforeground="#000000", font=app.fonts["ui_small"], padx=6,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, tip, app=app)
        mode_rbs.append((rb, val))
    if bind_radio_contrast_fn:
        bind_radio_contrast_fn(vars_dict["autonomy_mode_var"], mode_rbs)

    store = LevelProfileManager.load(app=app)

    # --- B. Separate Research Subagent Role Profiles (Decoupled from Persona Slider) ---
    role_lf = tk.LabelFrame(
        frame, text="Research Subagent Roles (Auditor / Adversary / Prover / Synthesizer)",
        bg=bg, fg=accent, font=app.fonts["bold"], padx=8, pady=6,
    )
    role_lf.pack(fill=tk.X, pady=(4, 8))

    role_top = tk.Frame(role_lf, bg=bg)
    role_top.pack(fill=tk.X, pady=(2, 4))
    sel_role_var = tk.StringVar(value=str(getattr(app, "config", {}).get("active_research_role", "prover")))
    role_keys = lambda: sorted(list((store.get("research_roles") or {}).keys()))
    if sel_role_var.get() not in role_keys():
        sel_role_var.set("prover")
    role_cb = ttk.Combobox(role_top, textvariable=sel_role_var, values=role_keys(), state="readonly", width=16)
    tk.Label(role_top, text="Research Role:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
    role_cb.pack(side=tk.LEFT, padx=(0, 6))
    ToolTip(role_cb, "Select research subagent role profile to inspect or customize.", app=app)
    role_cook_lbl = tk.Label(role_top, text="", bg=bg, fg=hl, font=app.fonts["ui_small"])
    role_cook_lbl.pack(side=tk.LEFT, padx=(0, 8))

    r_temp_var = tk.StringVar(value="0.2")
    r_overfill_var = tk.StringVar(value="autocont")
    tk.Label(role_top, text="Temp:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(4, 2))
    ent_r_temp = tk.Entry(role_top, textvariable=r_temp_var, width=5, bg=w_bg, fg=fg, insertbackground=accent)
    ent_r_temp.pack(side=tk.LEFT)
    ToolTip(ent_r_temp, "Sampling temperature for this research role (adversary is clamped <= 0.28).", app=app)
    tk.Label(role_top, text="Overfill:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(6, 2))
    cb_r_overfill = ttk.Combobox(role_top, textvariable=r_overfill_var, values=["off", "respond", "wrapup", "autocont"], state="readonly", width=9)
    cb_r_overfill.pack(side=tk.LEFT)
    ToolTip(cb_r_overfill, "Context overfill recovery mode for this research role.", app=app)

    def _add_research_role():
        new_id = simpledialog.askstring("New Research Role", "Enter new role slug (e.g. conjecturer):", parent=win)
        if not new_id:
            return
        clean = "".join(c for c in new_id.strip().lower() if c.isalnum() or c in ("_", "-"))
        if not clean:
            return
        fresh = LevelProfileManager.load(app=app)
        store.update(fresh)
        store.setdefault("research_roles", {}).setdefault(clean, {
            "display_name": clean.title(),
            "system_prompt": "",
            "temperature": 0.3,
            "overfill_mode": "autocont",
            "max_tokens": 4096,
            "required_tier": 2,
        })
        role_cb["values"] = role_keys()
        sel_role_var.set(clean)
        _load_role()

    tk.Button(role_top, text="+ New Role", command=_add_research_role, bg=w_bg, fg=hl, font=app.fonts["ui_small"], padx=6).pack(side=tk.RIGHT)

    role_txt = scrolledtext.ScrolledText(role_lf, height=4, wrap=tk.WORD, bg=w_bg, fg=fg, insertbackground=accent, font=app.fonts["ui_small"])
    role_txt.pack(fill=tk.X, pady=(2, 4))

    def _load_role(*_args):
        rk = sel_role_var.get()
        entry = (store.get("research_roles") or {}).get(rk, {})
        st_name, st_lvl, _st_desc = get_role_cook_stage(rk, entry.get("display_name", rk.title()))
        role_cook_lbl.config(text=f"[{st_name} • Lvl {st_lvl}]")
        r_temp_var.set(str(entry.get("temperature", 0.25)))
        r_overfill_var.set(str(entry.get("overfill_mode", "autocont")))
        role_txt.delete("1.0", tk.END)
        role_txt.insert("1.0", entry.get("custom_system_prompt") or entry.get("system_prompt") or "")

    def _save_role():
        rk = sel_role_var.get()
        try:
            tf = float(r_temp_var.get())
        except Exception:
            tf = 0.25
        fresh = LevelProfileManager.load(app=app)
        fresh.setdefault("research_roles", {}).update(store.get("research_roles") or {})
        entry = fresh.setdefault("research_roles", {}).setdefault(rk, {})
        entry["system_prompt"] = role_txt.get("1.0", tk.END).strip()
        entry["custom_system_prompt"] = entry["system_prompt"]
        entry["temperature"] = tf
        entry["overfill_mode"] = r_overfill_var.get()
        store.update(fresh)
        saved_p = LevelProfileManager.save(fresh, app=app)
        if hasattr(app, "config") and isinstance(app.config, dict):
            app.config["active_research_role"] = rk
        messagebox.showinfo("Research Role", f"Saved research role '{rk}' to:\n{saved_p}", parent=win)

    role_cb.bind("<<ComboboxSelected>>", _load_role)
    tk.Button(role_lf, text="Save Research Role", command=_save_role, bg=THEME["button_active_color"], fg=hl, font=app.fonts["ui_small"], padx=8).pack(anchor="w")
    _load_role()


def build_quick_settings_autonomy_col(
    col: tk.Frame,
    app: Any,
    save_hooks: list,
    close_popup_fn: Optional[Callable[[], None]] = None,
) -> None:
    """Renders compact 3-way DMN (Off/DMN/Research), Depth, Heavy-Step & Research controls in Quick Settings."""
    bg = THEME["bg_color"]
    fg = THEME["fg_color"]
    w_bg = THEME["widget_bg_color"]
    accent = THEME.get("electric_blue", "#00d4ff")
    hl = THEME.get("accent_highlight", "#00ffcc")

    cfg = getattr(app, "config", None)
    if not isinstance(cfg, dict):
        cfg = {}
    norm = normalize_dmn_config(dict(cfg))

    q_dmn_var = tk.StringVar(value=str(norm.get("dmn_mode", "dmn")))
    q_depth_var = tk.StringVar(value=str(norm.get("dmn_depth", "standard")))
    q_closed_loop_var = tk.BooleanVar(value=bool(norm.get("dmn_step_closed_loop", False)))
    q_mode_var = tk.StringVar(value=str(cfg.get("autonomy_mode", "semi_auto")))
    q_tier_var = tk.StringVar(value=str(cfg.get("max_subagent_access_tier", 2)))
    q_preset_var = tk.StringVar(value=str(cfg.get("research_preset", "generic")))

    r_dmn = tk.Frame(col, bg=bg)
    r_dmn.pack(fill=tk.X, pady=(2, 2))
    tk.Label(r_dmn, text="Mode:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 3))

    def _sync_q(*_e):
        if isinstance(getattr(app, "config", None), dict):
            dm = str(q_dmn_var.get() or "dmn").strip().lower()
            if dm not in ("off", "dmn", "research"):
                dm = "dmn"
            app.config["dmn_mode"] = dm
            app.config["dmn_enabled"] = (dm != "off")
            app.config["dmn_step_closed_loop"] = bool(q_closed_loop_var.get())
            app.config["autonomy_mode"] = q_mode_var.get()
            app.config["max_subagent_access_tier"] = int(q_tier_var.get() or 2)
            app.config["research_preset"] = q_preset_var.get()
            if dm == "off" and isinstance(getattr(app, "state", None), dict):
                app.state["xmemory_active"] = False
            if hasattr(app, "save_config"):
                app.save_config()
        orch = getattr(app, "research_orchestrator", None)
        if orch is not None:
            orch.autonomy_mode = q_mode_var.get()
            orch.preset = q_preset_var.get()
            try:
                orch.max_access_tier = type(orch.max_access_tier)(int(q_tier_var.get() or 2))
            except Exception:
                pass

    def _on_depth_pick(*_e):
        if isinstance(getattr(app, "config", None), dict):
            apply_dmn_depth_preset(app.config, q_depth_var.get())
        _sync_q()

    for m_val, m_txt, m_tip in [
        ("off", "Off", "Disable idle DMN reflection and research loops."),
        ("dmn", "DMN", "Idle background reflection, vault distillation, and optional heavy steps."),
        ("research", "Research", "Autonomous Research orchestrator on idle or via Run."),
    ]:
        rb = tk.Radiobutton(
            r_dmn, text=m_txt, variable=q_dmn_var, value=m_val, command=_sync_q,
            indicatoron=False, bg=w_bg, fg=fg, selectcolor=accent,
            activebackground=accent, activeforeground="#000000", font=app.fonts["ui_small"], padx=5,
        )
        rb.pack(side=tk.LEFT, padx=1)
        ToolTip(rb, m_tip, app=app)

    tk.Label(r_dmn, text="Depth:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(6, 2))
    depth_cb = ttk.Combobox(r_dmn, textvariable=q_depth_var, values=["light", "standard", "deep"], state="readonly", width=8)
    depth_cb.pack(side=tk.LEFT, padx=(0, 4))
    depth_cb.bind("<<ComboboxSelected>>", _on_depth_pick)
    ToolTip(depth_cb, "DMN depth preset: light (heuristic), standard (LLM distill + 2-pass), deep (+3-pass & dream export).", app=app)

    cl_cb = tk.Checkbutton(
        r_dmn, text="Closed-Loop", variable=q_closed_loop_var, command=_sync_q,
        bg=bg, fg="#ffaa44", selectcolor=w_bg, font=app.fonts["ui_small"],
    )
    cl_cb.pack(side=tk.LEFT)
    ToolTip(cl_cb, "Opt-in heavy step: run Training Station QLoRA/Wringer closed-loop when DMN is active.", app=app)

    r_top = tk.Frame(col, bg=bg)
    r_top.pack(fill=tk.X, pady=(2, 2))
    mode_cb = ttk.Combobox(r_top, textvariable=q_mode_var, values=["manual", "semi_auto", "full_auto"], state="readonly", width=10)
    mode_cb.pack(side=tk.LEFT, padx=(0, 3))
    ToolTip(mode_cb, "Research autonomy mode: manual (1 step), semi_auto (pause on verified lemma), full_auto.", app=app)
    tier_cb = ttk.Combobox(r_top, textvariable=q_tier_var, values=["0", "1", "2", "3", "4", "5"], state="readonly", width=3)
    tier_cb.pack(side=tk.LEFT, padx=(0, 3))
    ToolTip(tier_cb, "Max subagent access tier (T0 Read-Only .. T5 Unrestricted).", app=app)
    preset_cb = ttk.Combobox(r_top, textvariable=q_preset_var, values=list(get_all_research_presets(app).keys()), state="readonly", width=13)
    preset_cb.pack(side=tk.LEFT)
    ToolTip(preset_cb, "Active research campaign preset.", app=app)

    def _quick_new_custom():
        raw_name = simpledialog.askstring("New Custom Preset", "Enter preset name:", parent=col)
        if not raw_name:
            return
        slug = LevelProfileManager.sanitize_preset_slug(raw_name)
        if not slug:
            return
        base_custom = dict(RESEARCH_PRESETS["custom"])
        base_custom["title"] = raw_name.strip()
        saved_slug, _ = save_custom_research_preset(slug, base_custom, app=app)
        preset_cb["values"] = list(get_all_research_presets(app).keys())
        q_preset_var.set(saved_slug)
        _sync_q()

    btn_plus = tk.Button(r_top, text="+", command=_quick_new_custom, bg=w_bg, fg=hl, font=app.fonts["ui_small"], padx=4)
    btn_plus.pack(side=tk.LEFT, padx=(2, 0))
    ToolTip(btn_plus, "Create a new custom research campaign preset.", app=app)

    for cb in (mode_cb, tier_cb, preset_cb):
        cb.bind("<<ComboboxSelected>>", _sync_q)

    def _save_hook():
        _sync_q()
        return False

    save_hooks.append(_save_hook)

    r_btn = tk.Frame(col, bg=bg)
    r_btn.pack(fill=tk.X, pady=(2, 0))

    orch = getattr(app, "research_orchestrator", None)
    cap = int(cfg.get("max_session_tokens", 250000) or 250000)
    tok_lbl = tk.Label(r_btn, text=f"Cap: {cap // 1000}k tok | {'RUNNING' if (orch and orch.is_running) else 'IDLE'}", bg=bg, fg=hl, font=app.fonts["ui_small"])
    tok_lbl.pack(side=tk.LEFT, padx=(0, 6))

    def _start_or_resume():
        if close_popup_fn:
            close_popup_fn()
        launch_research_campaign_dialog(app, parent=getattr(app, "root", None))

    def _pause_steer():
        orch_i = ensure_research_orchestrator(app)
        note = simpledialog.askstring("Pause & Steer (Wrapup)", "Optional steering directive before wrapup pause:", parent=col)
        orch_i.request_pause_and_steer(steering_note=note, session_id=getattr(app, "active_research_session_id", "res_generic"))
        tok_lbl.config(text="WRAPUP PAUSE REQUESTED", fg="#ffaa44")

    def _hard_abort():
        orch_i = ensure_research_orchestrator(app)
        orch_i.request_hard_abort()
        tok_lbl.config(text="ABORTED (Ledger Safe)", fg="#ff5555")

    b_run = tk.Button(r_btn, text="Run", command=_start_or_resume, bg=w_bg, fg=hl, font=app.fonts["ui_small"], padx=5)
    b_run.pack(side=tk.LEFT, padx=1)
    ToolTip(b_run, "Launch or resume an Autonomous Research campaign.", app=app)
    b_pause = tk.Button(r_btn, text="Pause", command=_pause_steer, bg=w_bg, fg="#ffaa44", font=app.fonts["ui_small"], padx=5)
    b_pause.pack(side=tk.LEFT, padx=1)
    ToolTip(b_pause, "Request wrapup pause with optional steering directive.", app=app)
    b_abort = tk.Button(r_btn, text="Abort", command=_hard_abort, bg="#330000", fg="#ff6666", font=app.fonts["ui_small"], padx=5)
    b_abort.pack(side=tk.LEFT, padx=1)
    ToolTip(b_abort, "Immediately abort active research run while preserving SQLite ledger.", app=app)
