"""
settings_tabs.py
Tab view constructors for SerenityPC Settings Window Reorganization.
Provides modular, clean builders for all 6 settings tabs:
1. Models & Params (Balanced columns, parameter inputs, templates below, auto-tune)
2. Inference & Execution (HAO-style push-radios, Overfill Behavior, separate Halt options, Formatting/Stream Pacing, History mode)
3. Agents & Deep Cook (Delegation pipeline, Deep Cook cycles/coop, System Prompt Editor, Autonomous Research)
4. Additional Settings (Offline mode, hardware inputs, and Loading/Status bar)
5. Security, Access & Limits (User profile switcher, Tool Call Access Tier 0-5, Secure Vault, Governance, P2P, Budget & Subagent Token Limits, Tool Exposure)
6. Personalize (Theme previews, side-by-side fonts, texture finish, dark mode, scaling)
"""

import os
import re
import json
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from serenity_resources import THEME, THEMES
try:
    from System.serenity_utils import ToolTip, bind_entry_limit, setup_marquee_label
except ImportError:
    from serenity_utils import ToolTip, bind_entry_limit, setup_marquee_label


def bind_radio_contrast(var, rb_list):
    """Syncs high-contrast text, background, and border relief on active push-radio selection (Dark Mode safe)."""
    def _sync(*args):
        try:
            val = str(var.get()).lower()
        except Exception:
            val = ""
        accent = THEME.get("electric_blue", "#00d4ff")
        fg_norm = THEME.get("fg_color", "#ffaa44")
        bg_norm = THEME.get("widget_bg_color", "#18181c")
        if bg_norm.lower() in ("#000000", "#050505"):
            bg_norm = "#141418"
        for rb, item_val in rb_list:
            setattr(rb, "_is_push_radio", True)
            setattr(rb, "_radio_var", var)
            setattr(rb, "_radio_val", item_val)
            setattr(rb, "_sync_radio_fn", _sync)
            if rb.winfo_exists():
                is_active = (val == str(item_val).lower())
                try:
                    if is_active:
                        rb.config(
                            fg="#000000",
                            bg=accent,
                            selectcolor=accent,
                            activebackground=accent,
                            activeforeground="#000000",
                            relief=tk.SUNKEN,
                            bd=2,
                            highlightthickness=1 if "highlightthickness" in rb.keys() else 0
                        )
                    else:
                        rb.config(
                            fg=fg_norm,
                            bg=bg_norm,
                            selectcolor=accent,
                            activebackground=accent,
                            activeforeground="#000000",
                            relief=tk.RAISED,
                            bd=1
                        )
                except Exception:
                    pass
    var.trace_add("write", _sync)
    _sync()


def build_models_tab(parent, app, win, vars_dict, generation_sensitive_widgets):
    """
    Builds Tab 1: Models & Params.
    - Model selection up top with balanced columns (uniform column weights, shortened label).
    - Parameter selections (Layers, Ctx, Batch, Temp, Top-P, Min-P, Top-K, Rep, Freq, Pres, Stop).
    - Dynamic Param Auto-Tune moved here.
    - Templating Engine moved below with 8x4 slots, visual active slot indication,
      and write mode auto-switching back to 'modify'.
    """
    frame = tk.Frame(parent, bg=THEME["bg_color"])

    labels = vars_dict["labels"]
    ents = vars_dict["ents"]
    ctx_ents = vars_dict["ctx_ents"]
    n_batch_ents = vars_dict["n_batch_ents"]
    temp_ents = vars_dict["temp_ents"]
    top_p_ents = vars_dict["top_p_ents"]
    min_p_ents = vars_dict["min_p_ents"]
    top_k_ents = vars_dict["top_k_ents"]
    rep_ents = vars_dict["rep_ents"]
    freq_ents = vars_dict["freq_ents"]
    pres_ents = vars_dict["pres_ents"]
    stop_ents = vars_dict["stop_ents"]
    active_template = vars_dict["active_template"]
    template_mode = vars_dict["template_mode"]

    tier_copy_buttons = {}

    def _format_slot_label(slot_id):
        t_data = app.config.get("custom_templates", {}).get(slot_id, {})
        name = t_data.get("name", slot_id) if isinstance(t_data, dict) else slot_id
        has_params = isinstance(t_data, dict) and any(k in t_data for k in ("temp", "top_p", "ctx", "layers"))
        return f"★ {name}" if has_params and not str(name).startswith("★") else str(name)

    def _apply_template_to_tier(tier_name):
        t_id = active_template.get()
        if not t_id:
            messagebox.showwarning("Templating Engine", "Select a template slot (T1-T32) at the bottom first!", parent=win)
            return
        mode = str(template_mode.get() or "write").lower()
        param_map = [
            ("temp", temp_ents), ("top_p", top_p_ents), ("min_p", min_p_ents),
            ("rep", rep_ents), ("pres", pres_ents), ("freq", freq_ents),
            ("top_k", top_k_ents), ("batch", n_batch_ents), ("layers", ents),
            ("ctx", ctx_ents), ("stop", stop_ents)
        ]
        if mode == "save":
            # Save Core -> Selected Template Slot
            cur_slot = app.config.get("custom_templates", {}).get(t_id, {})
            default_name = cur_slot.get("name", f"{t_id}:{tier_name.upper()}")
            new_name = simpledialog.askstring(
                "Save Core to Template Slot",
                f"Save {tier_name.upper()} parameters into {t_id}.\nEnter template name:",
                initialvalue=default_name,
                parent=win
            )
            if new_name is None:
                return
            t_data = {"name": new_name.strip() or t_id}
            for k, d in param_map:
                if tier_name in d:
                    raw_v = d[tier_name].get().strip()
                    if k == "stop":
                        t_data[k] = raw_v
                    else:
                        try:
                            t_data[k] = float(raw_v) if "." in raw_v else int(raw_v)
                        except Exception:
                            t_data[k] = raw_v
            app.config.setdefault("custom_templates", {})[t_id] = t_data
            if hasattr(app, "save_config"):
                app.save_config()
            for btn in template_buttons:
                if getattr(btn, "slot_id", None) == t_id:
                    btn.config(text=_format_slot_label(t_id))
            template_mode.set("modify")
            messagebox.showinfo("Templating Engine", f"Saved {tier_name.upper()} parameters into {t_id} ({t_data['name']})!\nMode returned to Modify.", parent=win)
            try: win.lift()
            except Exception: pass
            return

        # Write / Apply Selected Template Slot -> Core
        t_data = app.config.get("custom_templates", {}).get(t_id, {})
        if not t_data:
            messagebox.showwarning("Templating Engine", f"Slot {t_id} is empty. Switch Action Mode to 'Save (Core -> Slot)' or 'Modify (Edit Slot)' to populate it first.", parent=win)
            return
        for k, d in param_map:
            if k in t_data and tier_name in d:
                d[tier_name].delete(0, tk.END)
                d[tier_name].insert(0, str(t_data[k]))
        template_mode.set("modify")
        messagebox.showinfo("Templating Engine", f"Applied {t_data.get('name', t_id)} ({t_id}) to {tier_name.upper()}!\nMode returned to Modify.", parent=win)
        try: win.lift()
        except Exception: pass

    def _create_tier_block(p, tier_name, row=0, col=0, is_vision=False):
        key = f"vision_{tier_name}" if is_vision else tier_name
        lvl_map = {"fast": "1", "search": "2", "low": "3", "med": "4", "high": "5", "transcendent": "6", "secret": "7"}
        title_suffix = f" (Lvl {lvl_map[tier_name]})" if tier_name in lvl_map else ""
        lf = tk.LabelFrame(p, text=f"Core: {tier_name.upper()}{title_suffix}", bg=THEME["bg_color"],
                           fg=THEME["electric_blue"], font=app.fonts["bold"], pady=4)
        lf.grid(row=row, column=col, sticky="nsew", padx=6, pady=4)

        # Row 1: Set Path & Label
        r1 = tk.Frame(lf, bg=THEME["bg_color"])
        r1.pack(fill=tk.X, padx=5, pady=1)
        btn_p = tk.Button(r1, text="Set Path", command=lambda t=key: app._set_path(t, labels, win),
                          bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"])
        btn_p.pack(side=tk.LEFT)
        generation_sensitive_widgets.append(btn_p)

        full_p = app.model_paths.get(key, "") or "Not Set"
        b_name = os.path.basename(full_p) if full_p != "Not Set" else "Not Set"
        lbl = tk.Label(r1, text="", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], anchor="w")
        lbl.pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)
        labels[key] = lbl
        setup_marquee_label(lbl, b_name, app=app, limit=22, full_path=full_p)

        # Copy Template Button for Write mode
        btn_copy = tk.Button(r1, text="📋 Copy", command=lambda t=key: _apply_template_to_tier(t),
                             bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"),
                             font=app.fonts["ui_small"], padx=3, pady=0)
        btn_copy.pack(side=tk.RIGHT)
        ToolTip(btn_copy, f"Copy selected template values into {tier_name.upper()}.", app=app)

        # Row 1b: Hardware Allocations
        r1b = tk.Frame(lf, bg=THEME["bg_color"])
        r1b.pack(fill=tk.X, padx=5, pady=2)
        tk.Label(r1b, text="Layers:", bg=THEME["bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT)
        ents[key] = tk.Entry(r1b, width=4, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                             insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
        bind_entry_limit(ents[key], max_len=5)
        ents[key].insert(0, str(app.gpu_layer_config.get(key, -1)))
        ents[key].pack(side=tk.LEFT, padx=2)
        generation_sensitive_widgets.append(ents[key])

        tk.Label(r1b, text="Ctx:", bg=THEME["bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT, padx=(4, 0))
        ctx_ents[key] = tk.Entry(r1b, width=6, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                                 insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
        bind_entry_limit(ctx_ents[key], max_len=8)
        ctx_ents[key].insert(0, str(app.context_size_config.get(key, 4096)))
        ctx_ents[key].pack(side=tk.LEFT, padx=2)
        ToolTip(ctx_ents[key], "Persistent base KV context window (n_ctx) for this tier. Editing clears any temporary session auto-scale override.", app=app)
        generation_sensitive_widgets.append(ctx_ents[key])

        tk.Label(r1b, text="Batch:", bg=THEME["bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT, padx=(4, 0))
        n_batch_ents[key] = tk.Entry(r1b, width=5, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                                     insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
        bind_entry_limit(n_batch_ents[key], max_len=6)
        n_batch_ents[key].insert(0, str(app.n_batch_config.get(key, 512)))
        n_batch_ents[key].pack(side=tk.LEFT, padx=2)
        generation_sensitive_widgets.append(n_batch_ents[key])

        # Row 2: Samplers 1
        r2 = tk.Frame(lf, bg=THEME["bg_color"])
        r2.pack(fill=tk.X, padx=5, pady=1)
        for l, d, c, df in [("Temp", temp_ents, app.temp_config, 0.8), ("Top-P", top_p_ents, app.top_p_config, 0.95),
                            ("Min-P", min_p_ents, app.min_p_config, 0.05), ("Top-K", top_k_ents, app.top_k_config, 40)]:
            tk.Label(r2, text=f"{l}:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(2, 0))
            d[key] = tk.Entry(r2, width=5, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                              insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
            bind_entry_limit(d[key], max_len=8)
            d[key].insert(0, f"{c.get(key, df):g}")
            d[key].pack(side=tk.LEFT, padx=1)

        # Row 2b: Samplers 2
        r2b = tk.Frame(lf, bg=THEME["bg_color"])
        r2b.pack(fill=tk.X, padx=5, pady=1)
        for l, d, c, df in [("Rep", rep_ents, app.repeat_penalty_config, 1.1),
                            ("Freq", freq_ents, app.frequency_penalty_config, 0.0),
                            ("Pres", pres_ents, app.presence_penalty_config, 0.0)]:
            tk.Label(r2b, text=f"{l}:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(2, 0))
            d[key] = tk.Entry(r2b, width=5, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                              insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
            bind_entry_limit(d[key], max_len=8)
            d[key].insert(0, f"{c.get(key, df):g}")
            d[key].pack(side=tk.LEFT, padx=1)

        if is_vision:
            pk = f"{key}_projector"
            r4 = tk.Frame(lf, bg=THEME["bg_color"])
            r4.pack(fill=tk.X, padx=5, pady=2)
            btn_proj = tk.Button(r4, text="Projector", command=lambda k=pk: app._set_path(k, labels, win, True),
                                 bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"])
            btn_proj.pack(side=tk.LEFT)
            generation_sensitive_widgets.append(btn_proj)
            p_full = app.model_paths.get(pk, "") or "Not Set"
            p_name = os.path.basename(p_full) if p_full != "Not Set" else "Not Set"
            lbl_proj = tk.Label(r4, text="", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], anchor="w")
            lbl_proj.pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)
            labels[pk] = lbl_proj
            setup_marquee_label(lbl_proj, p_name, app=app, limit=22, full_path=p_full)

    # 1. Cores (Models)
    cores_hdr_frame = tk.Frame(frame, bg=THEME["bg_color"])
    cores_hdr_frame.pack(anchor="w", padx=6, pady=(6, 2))
    tk.Label(cores_hdr_frame, text="Cores (", bg=THEME["bg_color"], fg=THEME["electric_blue"],
             font=app.fonts["bold"]).pack(side=tk.LEFT)
    lbl_models = tk.Label(cores_hdr_frame, text="Models", bg=THEME["bg_color"], fg=THEME["electric_blue"],
                          font=app.fonts["bold"], cursor="question_arrow")
    lbl_models.pack(side=tk.LEFT)
    tk.Label(cores_hdr_frame, text="):", bg=THEME["bg_color"], fg=THEME["electric_blue"],
             font=app.fonts["bold"]).pack(side=tk.LEFT)
    ToolTip(lbl_models, "Large Language Models. Neural weights powering reasoning and conversation.", app=app)

    tier_grid = tk.Frame(frame, bg=THEME["bg_color"])
    tier_grid.pack(fill=tk.X, padx=4, pady=2)
    tier_grid.grid_columnconfigure(0, weight=1, uniform="model_col")
    tier_grid.grid_columnconfigure(1, weight=1, uniform="model_col")

    tiers = ["fast", "search", "low", "med", "high", "transcendent", "secret", "deep_cook"]
    for i, tier in enumerate(tiers):
        r, c = divmod(i, 2)
        _create_tier_block(tier_grid, tier, r, c)

    # 2. Vision Cores
    tk.Label(frame, text="Vision Cores:", bg=THEME["bg_color"], fg=THEME["electric_blue"],
             font=app.fonts["bold"]).pack(anchor="w", padx=6, pady=(10, 2))
    v_grid = tk.Frame(frame, bg=THEME["bg_color"])
    v_grid.pack(fill=tk.X, padx=4, pady=2)
    v_grid.grid_columnconfigure(0, weight=1, uniform="model_col")
    v_grid.grid_columnconfigure(1, weight=1, uniform="model_col")
    for i, vt in enumerate(["video", "video_deep", "multimodal"]):
        r, c = divmod(i, 2)
        _create_tier_block(v_grid, vt, r, c, True)

    # 2b. Synthesis Cores (Image & Video/GIF Generation)
    tk.Label(frame, text="Synthesis Cores (Image & Video / GIF Generation):", bg=THEME["bg_color"],
             fg=THEME["electric_blue"], font=app.fonts["bold"]).pack(anchor="w", padx=6, pady=(10, 2))
    s_grid = tk.Frame(frame, bg=THEME["bg_color"])
    s_grid.pack(fill=tk.X, padx=4, pady=2)
    s_grid.grid_columnconfigure(0, weight=1, uniform="model_col")
    s_grid.grid_columnconfigure(1, weight=1, uniform="model_col")
    for i, st_tier in enumerate(["synth_image", "synth_video"]):
        _create_tier_block(s_grid, st_tier, 0, i, False)

    # 3. Dynamic Param Auto-Tune (Moved from Inference)
    auto_tune_f = tk.Frame(frame, bg=THEME["bg_color"])
    auto_tune_f.pack(fill=tk.X, padx=8, pady=(8, 4))
    cb_dyn = tk.Checkbutton(auto_tune_f, text="Dynamic Param Auto-Tune (Coding/Math/Creative)",
                            variable=vars_dict["dynamic_params_var"], bg=THEME["bg_color"],
                            fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
                            font=app.fonts["ui_label"])
    cb_dyn.pack(anchor="w")
    ToolTip(cb_dyn, "Automatically optimizes sampling temperature and top-p when coding, math, or creative writing intent is detected.", app=app)

    # 4. Templating Engine (Moved Below)
    templ_lf = tk.LabelFrame(frame, text="Templating Engine (32 Parameter Slots)", bg=THEME["bg_color"],
                             fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    templ_lf.pack(fill=tk.X, padx=6, pady=(10, 10))

    t_mode_f = tk.Frame(templ_lf, bg=THEME["bg_color"])
    t_mode_f.pack(anchor="w", pady=(0, 4))
    tk.Label(t_mode_f, text="Action Mode:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))

    t_action_rbs = []
    mode_specs = [
        ("save", "Save (Core → Slot)", "Capture a Core's current parameters into the selected Template Slot via its '📋 Copy' button."),
        ("write", "Write (Slot → Core)", "Paste the selected Template Slot's parameters into any Core above via its '📋 Copy' button."),
        ("modify", "Modify (Edit Slot)", "Click any Template Slot (T1-T32) below to open its parameter editor popup.")
    ]
    for val, txt, tip in mode_specs:
        rb = tk.Radiobutton(t_mode_f, text=txt, variable=template_mode, value=val, indicatoron=False,
                            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
                            activebackground=THEME["electric_blue"], activeforeground="#000000",
                            width=18, font=app.fonts["ui_small"])
        rb.pack(side=tk.LEFT, padx=3)
        ToolTip(rb, tip, app=app)
        t_action_rbs.append((rb, val))
    bind_radio_contrast(template_mode, t_action_rbs)
    vars_dict["t_action_rbs"] = t_action_rbs

    lbl_slot_info = tk.Label(
        templ_lf,
        text="Mode: MODIFY — Click a slot (★ = populated) to edit, or select a slot + use '📋 Copy' on any Core above.",
        bg=THEME["bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=app.fonts["ui_small"]
    )
    lbl_slot_info.pack(anchor="w", pady=(2, 4))

    t_grid = tk.Frame(templ_lf, bg=THEME["bg_color"])
    t_grid.pack(anchor="center", pady=4)

    template_buttons = []
    t_slot_rbs = []
    for i in range(8):
        for j in range(4):
            slot_id = f"T{(i*4)+j+1}"
            slot_data = app.config.get("custom_templates", {}).get(slot_id, {})
            t_disp = _format_slot_label(slot_id)
            b = tk.Radiobutton(t_grid, text=t_disp, variable=active_template, value=slot_id, indicatoron=False, width=14,
                               bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["electric_blue"],
                               activebackground=THEME["electric_blue"], activeforeground="#000000")
            b.grid(row=i, column=j, padx=2, pady=2)
            setattr(b, "slot_id", slot_id)
            if isinstance(slot_data, dict) and slot_data:
                tip_txt = f"Slot {slot_id} ({slot_data.get('name', slot_id)}): Temp={slot_data.get('temp', '-')}, Top-P={slot_data.get('top_p', '-')}, Ctx={slot_data.get('ctx', '-')}, Layers={slot_data.get('layers', '-')}"
            else:
                tip_txt = f"Slot {slot_id} (Empty). Switch to 'Save (Core → Slot)' or 'Modify (Edit Slot)' to configure."
            ToolTip(b, tip_txt, app=app)
            template_buttons.append(b)
            t_slot_rbs.append((b, slot_id))

    bind_radio_contrast(active_template, t_slot_rbs)
    vars_dict["t_slot_rbs"] = t_slot_rbs

    def _update_template_banner(*args):
        mode = str(template_mode.get() or "modify").lower()
        t_id = active_template.get() or "None"
        cur_name = app.config.get("custom_templates", {}).get(t_id, {}).get("name", t_id) if t_id != "None" else "No Slot"
        if mode == "save":
            lbl_slot_info.config(text=f"Selected: {t_id} ({cur_name}) | Mode: SAVE (Core → Slot) — Click '📋 Copy' on any Core above to save its settings into {t_id}.")
        elif mode == "write":
            lbl_slot_info.config(text=f"Selected: {t_id} ({cur_name}) | Mode: WRITE (Slot → Core) — Click '📋 Copy' on any Core above to apply {t_id} to that Core.")
        else:
            lbl_slot_info.config(text=f"Selected: {t_id} ({cur_name}) | Mode: MODIFY — Click any slot below to edit parameters, or click '📋 Copy' on a Core to apply.")

    def _on_template_click(*args):
        _update_template_banner()
        mode = template_mode.get()
        t_id = active_template.get()
        if not t_id: return
        if mode == "modify":
            _open_template_modify_dialog(win, app, t_id, template_buttons, template_mode)
    active_template.trace_add("write", _on_template_click)
    template_mode.trace_add("write", _update_template_banner)

    return frame


def _open_template_modify_dialog(parent_win, app, t_id, template_buttons, template_mode=None):
    """Opens modal to edit template slot parameters with mode-switch actions."""
    t_win = tk.Toplevel(parent_win)
    t_win.title(f"Modify Template {t_id}")
    t_win.geometry("340x520")
    t_win.config(bg=THEME["bg_color"])
    t_win.transient(parent_win)

    current = app.config.get("custom_templates", {}).get(t_id, {})
    tk.Label(t_win, text=f"Template {t_id} Name:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"]).pack(anchor="w", padx=10, pady=(10, 0))
    name_ent = tk.Entry(t_win, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                        insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
    bind_entry_limit(name_ent, max_len=24)
    name_ent.insert(0, current.get("name", t_id))
    name_ent.pack(fill=tk.X, padx=10, pady=2)

    param_list = [("Temp:", "temp", 0.8), ("Top P:", "top_p", 0.9), ("Min P:", "min_p", 0.05),
                  ("Rep Pen:", "rep", 1.1), ("Pres Pen:", "pres", 0.0), ("Freq Pen:", "freq", 0.0),
                  ("Top K:", "top_k", 40), ("Batch:", "batch", 512), ("Layers:", "layers", -1), ("Ctx Size:", "ctx", 8192)]
    fields = {}
    grid_f = tk.Frame(t_win, bg=THEME["bg_color"])
    grid_f.pack(fill=tk.X, padx=10, pady=6)
    for idx, (label, key, default) in enumerate(param_list):
        r, c = divmod(idx, 2)
        c *= 2
        tk.Label(grid_f, text=label, bg=THEME["bg_color"], fg=THEME["electric_blue"], width=8, anchor="w").grid(row=r, column=c, padx=(0, 2), pady=2)
        e = tk.Entry(grid_f, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], width=8,
                     insertbackground=THEME.get("electric_blue", THEME["fg_color"]))
        bind_entry_limit(e, max_len=10)
        e.insert(0, str(current.get(key, default)))
        e.grid(row=r, column=c + 1, padx=(0, 6), pady=2)
        fields[key] = e

    def _save(target_mode=None):
        t_data = {"name": name_ent.get().strip() or t_id}
        for k, e in fields.items():
            try: t_data[k] = float(e.get()) if '.' in e.get() else int(e.get())
            except Exception: t_data[k] = current.get(k, 0)
        if "custom_templates" not in app.config: app.config["custom_templates"] = {}
        app.config["custom_templates"][t_id] = t_data
        for btn in template_buttons:
            if getattr(btn, "slot_id", None) == t_id:
                btn.config(text=t_data["name"])
        app.save_config()
        if target_mode and template_mode:
            template_mode.set(target_mode)
        t_win.destroy()

    btn_row = tk.Frame(t_win, bg=THEME["bg_color"])
    btn_row.pack(pady=12)
    tk.Button(btn_row, text="Save & Write", command=lambda: _save("write"),
              bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_row, text="Save & Save", command=lambda: _save("save"),
              bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=3)
    tk.Button(btn_row, text="Save & Close", command=lambda: _save("modify"),
              bg=THEME["button_active_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=3)


def build_inference_tab(parent, app, win, vars_dict):
    """
    Builds Tab 2: Inference.
    - Two balanced columns.
    - Standardized HAO push-radio button style across entire tab.
    - Column 1: HAO, Repeat Loop Detection, Reasoning Strength, Response Headroom, Overfill Behavior,
      separate Halt Options, Streaming Behavior, Deep Cook Toggle.
    - Column 2: SWA, K Cache, V Cache, History Mode, History Usage, History Lookup, History AutoSave, History Level Naming.
    """
    frame = tk.Frame(parent, bg=THEME["bg_color"])

    grid_f = tk.Frame(frame, bg=THEME["bg_color"])
    grid_f.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    grid_f.grid_columnconfigure(0, weight=1, uniform="inf_col")
    grid_f.grid_columnconfigure(1, weight=1, uniform="inf_col")

    col1 = tk.Frame(grid_f, bg=THEME["bg_color"])
    col1.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
    col2 = tk.Frame(grid_f, bg=THEME["bg_color"])
    col2.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

    radio_groups = []

    def _make_push_radios(p, title, tooltip, var, options, width=10, subtitle=None):
        lbl = tk.Label(p, text=title, bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
        lbl.pack(anchor="w", pady=(6, 1))
        ToolTip(lbl, tooltip, app=app)
        if subtitle:
            sub_lbl = tk.Label(
                p, text=subtitle, bg=THEME["bg_color"],
                fg=THEME.get("dim_fg", "#8899aa"), font=app.fonts["ui_small"],
                wraplength=430, justify=tk.LEFT
            )
            sub_lbl.pack(anchor="w", pady=(0, 2))
        row_f = tk.Frame(p, bg=THEME["bg_color"])
        row_f.pack(anchor="w", pady=(0, 4))
        rbs = []
        for opt in options:
            if isinstance(opt, tuple):
                val, disp = opt[0], opt[1]
                opt_tip = opt[2] if len(opt) > 2 and opt[2] else f"Select {disp}."
            else:
                val, disp, opt_tip = opt, opt, f"Select {opt}."
            rb = tk.Radiobutton(row_f, text=str(disp), variable=var, value=val, indicatoron=False,
                                bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
                                activebackground=THEME["electric_blue"], activeforeground="#000000",
                                font=app.fonts["ui_small"], width=width)
            rb.pack(side=tk.LEFT, padx=2, pady=1)
            ToolTip(rb, opt_tip, app=app)
            rbs.append((rb, val))
        bind_radio_contrast(var, rbs)
        radio_groups.append(rbs)
        return rbs

    # --- COLUMN 1 ---
    # 1. HAO Preset
    _make_push_radios(
        col1,
        "HAO Preset:",
        "Hardware Allocation Optimizer MoE strategy (Auto = partial GPU + CPU_REPACK; CUDA_Host = partial GPU + pinned Shared VRAM for ~2.6x faster prefill; exps=CPU = all experts CPU_REPACK).",
        vars_dict["hao_var"],
        [
            ("Auto", "Auto", "Pack max MoE expert layers into Dedicated VRAM safely and route remaining experts to CPU_REPACK RAM (~0.28 GB Shared VRAM)."),
            ("CUDA_Host", "CUDA_Host", "Pack max MoE expert layers into Dedicated VRAM and route remaining experts to pinned CUDA_Host (~2.6x faster prefill, uses Shared VRAM)."),
            ("exps=CPU", "exps=CPU", "Route all MoE experts to CPU_REPACK RAM (keeps max Dedicated VRAM free, avoids Shared VRAM)."),
            ("None", "None", "Disable MoE expert overrides (use manual layer split)."),
        ],
        width=9,
    )

    # 2. Repeat Loop Detection
    _make_push_radios(col1, "Repeat Loop Detection:", "Prevent repetitive token generation loops.", vars_dict["repeat_mode_var"], [("hyper", "Hyper"), ("lazy", "Lazy"), ("off", "Off")], width=8)

    # 3. Reasoning Strength
    _make_push_radios(col1, "Reasoning Strength:", "Reasoning effort level for Gemma-4, Muse-Glimmer, and thinking models.", vars_dict["reasoning_var"], ["off", "low", "medium", "high", "xhigh"], width=7)

    # 4. Response Headroom (ctx/N)
    _make_push_radios(col1, "Response Headroom (ctx/N):", "Maximum token generation headroom relative to context.", vars_dict["ratio_var"], [(16, "U-Fast (16)"), (8, "Fast (8)"), (4, "Balanced (4)"), (2, "Deep (2)")], width=11)

    # 5. Overfill Behavior (Natural output token budget limit reached)
    overfill_var = vars_dict.get("overfill_behavior_var", vars_dict.get("budget_recovery_var"))
    if overfill_var is None:
        overfill_var = tk.StringVar(value=getattr(app, "config", {}).get("overfill_behavior_mode", "wrapup"))
        vars_dict["overfill_behavior_var"] = overfill_var
    _make_push_radios(
        col1,
        "Overfill Behavior (Output Token Limit):",
        "What happens mid-response when generated output reaches max_tokens / Response Headroom. Does NOT resize the KV context window.",
        overfill_var,
        [
            ("off", "off", "Stop immediately when generated output hits max_tokens."),
            ("respond", "respond", "Prompt model to deliver the final answer immediately on output limit."),
            ("wrapup", "wrapup", "Ask model to concisely wrap up remaining thoughts on output limit."),
            ("autocont", "autocont", "Automatically continue generation across turns on output limit."),
        ],
        width=9,
    )

    # 5b. Context Auto-Scaling (KV Cache Window Overflow Behavior)
    ctx_scale_var = vars_dict.get("ctx_auto_scale_var")
    if ctx_scale_var is None:
        ctx_scale_var = tk.StringVar(value=getattr(app, "config", {}).get("ctx_auto_scale_mode", "step_up"))
        vars_dict["ctx_auto_scale_var"] = ctx_scale_var
    _make_push_radios(
        col1,
        "KV / Context Auto-Scaling (Input Window n_ctx):",
        "Session-only runtime scaling of the model's KV cache (n_ctx) when prompt + history nears capacity. If capped or Off, Serenity trims/clamps safely so inference never fails.",
        ctx_scale_var,
        [
            ("step_up", "Step-Up (+15%)", "Step-Up (+15% headroom): Reloads model to the next KV ladder rung (4k→6k→8k→12k→16k→24k→32k→…→262k) with extra room for follow-up turns. Session-only; resets on restart."),
            ("2x", "Double (2x)", "Double (2x): Doubles current n_ctx (snapped to KV ladder) on overflow to minimize model reloads during long chats or tool chains. Session-only."),
            ("fit", "Tight Fit", "Tight Fit (Min VRAM): Reloads to the smallest KV ladder step that fits this turn (+5% margin) to conserve VRAM. Session-only."),
            ("ask", "Ask First", "Ask Before Reload: Prompts with token count and target n_ctx before reloading. Declining safely prunes/truncates the prompt to fit current n_ctx."),
            ("off", "Off (Prune)", "Off / Fixed n_ctx: Never reloads KV cache; keeps the Context Size from Models & Params and automatically prunes/truncates oversized prompts or history to fit."),
        ],
        width=11,
        subtitle="Session-only n_ctx expansion when prompt + history nears KV capacity (auto-trims to fit if capped or Off).",
    )

    # 6. Halt Options (Clicking Halt button behavior)
    halt_var = vars_dict.get("halt_behavior_var")
    if halt_var is None:
        halt_var = tk.StringVar(value=getattr(app, "config", {}).get("halt_behavior_mode", "off"))
        vars_dict["halt_behavior_var"] = halt_var
    _make_push_radios(col1, "Halt Options (Button Action):", "Behavior when clicking the Halt button ('off' triggers immediate EOS cutoff).", halt_var, ["off", "wrapup", "autocont", "respond"], width=9)

    # 7. Streaming Behavior
    _make_push_radios(col1, "Streaming Behavior:", "Token delivery pacing and chunking mode.", vars_dict["stream_var"], ["Real-time", "Buffered", ("Experimental Chunking", "Experimental\nChunking"), "Mass Dump"], width=13)

    # 8. Deep Cook Toggle
    lbl_dc = tk.Label(col1, text="Deep Cook Mode:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_dc.pack(anchor="w", pady=(6, 1))
    ToolTip(lbl_dc, "Select Deep Cook recursive cycle behavior: One-Shot trigger or persistent toggle.", app=app)
    dc_f = tk.Frame(col1, bg=THEME["bg_color"])
    dc_f.pack(anchor="w", pady=(0, 4))
    dc_rbs = []
    for val, txt in [("oneshot", "One-Shot"), ("toggle", "Toggle Mode")]:
        rb = tk.Radiobutton(dc_f, text=txt, variable=vars_dict["v_behavior"], value=val, indicatoron=False,
                            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
                            activebackground=THEME["electric_blue"], activeforeground="#000000",
                            font=app.fonts["ui_small"], width=10)
        rb.pack(side=tk.LEFT, padx=2, pady=1)
        ToolTip(rb, f"Set Deep Cook behavior to {txt}.", app=app)
        dc_rbs.append((rb, val))
    bind_radio_contrast(vars_dict["v_behavior"], dc_rbs)
    radio_groups.append(dc_rbs)

    # 9. Normal Generation Formatting (moved from Tab 3)
    norm_fmt_var = vars_dict.get("normal_format_var")
    if norm_fmt_var is None:
        norm_fmt_var = tk.StringVar(value=str(getattr(app, "config", {}).get("normal_generation_formatting", "inline")))
        vars_dict["normal_format_var"] = norm_fmt_var
    _make_push_radios(
        col1,
        "Normal Generation Formatting:",
        "Controls token stream chunking and thought dropdown presentation for standard generation.",
        norm_fmt_var,
        [
            ("inline", "Inline", "Stream response tokens smoothly in real time."),
            ("chunked", "Chunked (After Thought)", "Buffer thought and render thought block upon completion, then stream response."),
            ("upon_end", "Upon End", "Buffer entire thought and response, rendering only when completely finished."),
        ],
        width=18,
    )

    # 10. Deep Cook Formatting / Stream Pacing (moved from Tab 3)
    dc_fmt_var = vars_dict.get("deep_cook_format_var")
    if dc_fmt_var is None:
        dc_fmt_var = tk.StringVar(value=str(getattr(app, "config", {}).get("deep_cook_formatting", "per_step")))
        vars_dict["deep_cook_format_var"] = dc_fmt_var
    _make_push_radios(
        col1,
        "Deep Cook Formatting / Stream Pacing:",
        "Controls dropdown accordion rendering and token flush frequency for Deep Cook.",
        dc_fmt_var,
        [
            ("inline", "Inline", "Stream tokens in real-time directly into active dropdown block."),
            ("per_step", "Per-Step", "Render and update dropdown content at the conclusion of each step."),
            ("per_cycle", "Per-Cycle", "Populate and render cycles only when each cycle assessment finishes."),
            ("upon_completion", "Upon Completion", "Buffer all dropdowns and render upon total synthesis completion."),
        ],
        width=14,
    )

    # --- COLUMN 2 ---
    # 1. SWA Offload
    _make_push_radios(col2, "SWA Offload:", "Sliding Window Attention KV cache offloading.", vars_dict["swa_var"], ["Auto", "CPU Only"], width=10)

    # 2 & 3. K/V Cache Format with Extended / Experimental Selector (Backburner #100)
    if "show_extended_kv_var" not in vars_dict:
        vars_dict["show_extended_kv_var"] = tk.BooleanVar(value=getattr(app, "config", {}).get("show_extended_kv_types", False))

    _make_push_radios(col2, "K Cache Format (Standard):", "Quantized Key cache format for VRAM savings.", vars_dict["k_cache_var"], ["q8_0", "q5_1", "q4_0", "fp16"], width=8)
    k_ext_frame = tk.Frame(col2, bg=THEME["bg_color"])
    _make_push_radios(k_ext_frame, "K Cache (Extended / TCQ):", "Extended & experimental Key cache quantizations.", vars_dict["k_cache_var"], ["q6_0", "q5_0", "iq4_nl", "turbo3_tcq", "turbo2_tcq"], width=9)

    _make_push_radios(col2, "V Cache Format (Standard):", "Quantized Value cache format for VRAM savings.", vars_dict["v_cache_var"], ["q8_0", "q5_1", "q4_0", "fp16"], width=8)
    v_ext_frame = tk.Frame(col2, bg=THEME["bg_color"])
    _make_push_radios(v_ext_frame, "V Cache (Extended / TCQ):", "Extended & experimental Value cache quantizations.", vars_dict["v_cache_var"], ["q6_0", "q5_0", "iq4_nl", "turbo3_tcq", "turbo2_tcq"], width=9)

    def _sync_ext_kv(*_a):
        if vars_dict["show_extended_kv_var"].get():
            k_ext_frame.pack(anchor="w", pady=(0, 2))
            v_ext_frame.pack(anchor="w", pady=(0, 2))
        else:
            k_ext_frame.pack_forget()
            v_ext_frame.pack_forget()

    cb_ext_kv = tk.Checkbutton(
        col2, text="Show Extended / Experimental KV Types (q6_0, turbo2/3_tcq)",
        variable=vars_dict["show_extended_kv_var"], command=_sync_ext_kv,
        bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
        font=app.fonts["ui_small"]
    )
    cb_ext_kv.pack(anchor="w", pady=(2, 4))
    ToolTip(cb_ext_kv, "Reveal or hide extended KV cache types including q6_0, iq4_nl, turbo3_tcq, and turbo2_tcq.", app=app)
    _sync_ext_kv()

    # 4. History Mode
    hist_var = vars_dict.get("history_mode_var", vars_dict.get("turbovec_mode_var"))
    if hist_var is None:
        hist_var = tk.StringVar(value=getattr(app, "config", {}).get("history_mode", "TurboVec"))
        vars_dict["history_mode_var"] = hist_var
    _make_push_radios(col2, "History Mode:", "Conversation history indexing and search engine.", hist_var, ["TurboVec", "Keyword", "Off"], width=9)

    # 5. History Usage
    curr_usage = vars_dict["history_usage_var"].get()
    if curr_usage == "current_window":
        vars_dict["history_usage_var"].set("window")
    _make_push_radios(col2, "History Usage Mode:", "Whether past histories are injected into active context.", vars_dict["history_usage_var"], [("all", "All"), ("window", "Window"), ("off", "Off")], width=11)

    # 6. History Lookup
    _make_push_radios(col2, "History Lookup Scope:", "Scope of conversation search retrieval.", vars_dict["history_lookup_var"], ["targeted", "model", "level", "all"], width=9)

    # 7. History AutoSave
    if "history_autosave_var" not in vars_dict:
        vars_dict["history_autosave_var"] = tk.StringVar(value=getattr(app, "config", {}).get("history_autosave_mode", "End"))
    _make_push_radios(col2, "History AutoSave Mode:", "When conversation history is saved to disk.", vars_dict["history_autosave_var"], ["End", "Close", "Manual"], width=8)

    # 8. History Level Naming
    if "history_level_format_var" not in vars_dict:
        vars_dict["history_level_format_var"] = tk.StringVar(value=getattr(app, "config", {}).get("history_level_format", "All"))
    _make_push_radios(col2, "History Level Naming:", "Pipeline level display in archive filenames and badges.", vars_dict["history_level_format_var"], ["All", "full", "ordered", "first", "last"], width=7)

    # 9. Serenity History Trim Oversight (Lvls 1-6: 4-way)
    if "serenity_trim_oversight_var" not in vars_dict:
        vars_dict["serenity_trim_oversight_var"] = tk.StringVar(value=getattr(app, "config", {}).get("serenity_trim_oversight_mode", "off"))
    _make_push_radios(
        col2,
        "Serenity Trim Oversight (Lvls 1-6):",
        "Gate persistent history/context trimming: Off (disabled), Cecilia (auto-gate), Both (Cecilia pre-critique + User queue), or User.",
        vars_dict["serenity_trim_oversight_var"],
        [("off", "Off"), ("cecilia", "Cecilia"), ("both", "Both"), ("user", "User")],
        width=8,
    )

    # 10. Cecilia Hybrid Affect Slider (Lvl 7)
    if "cecilia_hybrid_affect_slider_var" not in vars_dict:
        vars_dict["cecilia_hybrid_affect_slider_var"] = tk.DoubleVar(value=float(getattr(app, "config", {}).get("cecilia_hybrid_affect_slider", 0.0)))
    lbl_aff = tk.Label(col2, text="Cecilia Trim Oversight (Lvl 7 Hybrid Affect 'C'):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_aff.pack(anchor="w", pady=(6, 1))
    ToolTip(lbl_aff, "0.0 = full User approval; 1.0 = Cecilia full autonomy using rolling retention confidence 'C'.", app=app)
    aff_row = tk.Frame(col2, bg=THEME["bg_color"])
    aff_row.pack(fill=tk.X, pady=(0, 4))
    c_now = 0.0
    if hasattr(app, "oversight_controller") and app.oversight_controller:
        c_now = app.oversight_controller.confidence_state.confidence_c
    aff_val_lbl = tk.Label(aff_row, text=f"{vars_dict['cecilia_hybrid_affect_slider_var'].get():.2f} (C={c_now:.2f})", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"])
    def _on_aff_move(val):
        try:
            v = float(val)
            c_cur = app.oversight_controller.confidence_state.confidence_c if getattr(app, "oversight_controller", None) else 0.0
            mode_txt = "User" if v <= 0.0 else ("Cecilia" if v >= 1.0 else "Hybrid")
            aff_val_lbl.config(text=f"{v:.2f} {mode_txt} (C={c_cur:.2f})")
        except Exception:
            pass
    aff_scale = tk.Scale(
        aff_row, from_=0.0, to=1.0, resolution=0.05, orient=tk.HORIZONTAL,
        variable=vars_dict["cecilia_hybrid_affect_slider_var"], command=_on_aff_move,
        showvalue=False, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
        activebackground=THEME["electric_blue"], highlightthickness=0, length=160,
    )
    aff_scale.pack(side=tk.LEFT, padx=(0, 6))
    aff_val_lbl.pack(side=tk.LEFT, padx=(0, 6))
    if hasattr(app, "open_trim_oversight_queue"):
        q_cnt = len(app.oversight_controller.list_pending()) if getattr(app, "oversight_controller", None) else 0
        tk.Button(
            aff_row, text=f"Queue ({q_cnt})", command=lambda: app.open_trim_oversight_queue(win),
            bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_small"], padx=6, pady=1,
        ).pack(side=tk.LEFT)

    if "kv_trim_oversight_var" not in vars_dict:
        vars_dict["kv_trim_oversight_var"] = tk.BooleanVar(value=bool(getattr(app, "config", {}).get("kv_trim_oversight_enabled", False)))
    if "trim_queue_persist_var" not in vars_dict:
        vars_dict["trim_queue_persist_var"] = tk.BooleanVar(value=bool(getattr(app, "config", {}).get("trim_queue_persist", True)))
    opt_row = tk.Frame(col2, bg=THEME["bg_color"])
    opt_row.pack(fill=tk.X, pady=(0, 4))
    cb_kv_ov = tk.Checkbutton(
        opt_row, text="KV Trim Oversight (Opt-in)", variable=vars_dict["kv_trim_oversight_var"],
        bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"],
        activebackground=THEME["bg_color"], activeforeground=THEME["electric_blue"], font=app.fonts["ui_small"],
    )
    cb_kv_ov.pack(side=tk.LEFT, padx=(0, 10))
    ToolTip(cb_kv_ov, "Opt-in: route in-memory KV overflow trims through Oversight & BackupGuard (off by default).", app=app)
    cb_q_pers = tk.Checkbutton(
        opt_row, text="Save Pending Queue on Exit", variable=vars_dict["trim_queue_persist_var"],
        bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"],
        activebackground=THEME["bg_color"], activeforeground=THEME["electric_blue"], font=app.fonts["ui_small"],
    )
    cb_q_pers.pack(side=tk.LEFT)
    ToolTip(cb_q_pers, "Persist pending trim proposals to trim_pending_queue.json across restarts.", app=app)

    vars_dict["inference_radio_groups"] = radio_groups
    return frame


def build_agents_tab(parent, app, win, vars_dict):
    """
    Builds Tab 3: Agents & Deep Cook.
    Single-column layout: Delegation/Subagents, Cecilia Mode, Subagent Routing,
    Escalation Gates, Deep Cook Cycles & Cooperation, System Prompt Editor,
    Autonomous Research, and Subagent Tool Center.
    """
    frame = tk.Frame(parent, bg=THEME["bg_color"], padx=10, pady=8)

    # 1. Enable Toggle
    cb_enable = tk.Checkbutton(frame, text="Enable Delegation & Subagents (Lvls 6 & 7)",
                               variable=vars_dict["delegation_enabled_var"], bg=THEME["bg_color"],
                               fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
                               font=app.fonts["bold"])
    cb_enable.pack(anchor="w", pady=(4, 8))
    ToolTip(cb_enable, "Allows Serenity Prime (Lvl 6) and Cecilia (Lvl 7) to task subagents and orchestrate handoffs.", app=app)

    # 2. Subagent Model
    lbl_m = tk.Label(frame, text="Subagent Model Selection:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_m.pack(anchor="w", pady=(4, 2))
    ToolTip(lbl_m, "Choose whether to run all subagents with the active Lvl 6/7 model or dynamically swap.", app=app)
    m_frame = tk.Frame(frame, bg=THEME["bg_color"])
    m_frame.pack(anchor="w", pady=(0, 6))
    for val, txt in [("lvl6_7_model", "Use model selected for Lvl 6 / 7"), ("per_subagent_model", "Use model selected for specific subagent")]:
        rb = tk.Radiobutton(m_frame, text=txt, variable=vars_dict["delegation_model_mode_var"], value=val,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(anchor="w", pady=1)
        ToolTip(rb, f"Engine execution mode: {txt}.", app=app)

    # 4. Cecilia Mode
    lbl_c = tk.Label(frame, text="Cecilia Mode (Lvl 7):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_c.pack(anchor="w", pady=(4, 2))
    ToolTip(lbl_c, "Choose between Shadow Wizard (full subagent orchestration), Divine Judgement (direct omniscience + Affect), or True Signal (zero-bloat Cecilia bypass).", app=app)
    c_frame = tk.Frame(frame, bg=THEME["bg_color"])
    c_frame.pack(anchor="w", pady=(0, 6))
    for val, txt in [
        ("shadow_wizard", "Shadow Wizard (Subagent Orchestration + Lvl 6 + Affect)"),
        ("divine_judgement", "Divine Judgement (Direct Cecilia + Affect, No Subagents)"),
        ("true_signal", "True Signal (Pure Cecilia Bypass — Zero Delegation/Affect Bloat)"),
    ]:
        rb = tk.Radiobutton(c_frame, text=txt, variable=vars_dict["cecilia_mode_var"], value=val,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(anchor="w", pady=1)
        ToolTip(rb, f"Set Cecilia operating mode to: {txt}.", app=app)

    show_cecilia_var = vars_dict.setdefault("show_cecilia_slider_var", tk.BooleanVar(value=bool(getattr(app, "config", {}).get("show_cecilia_slider", False))))
    cb_show_cecilia = tk.Checkbutton(frame, text="Always Show Cecilia on Persona Slider (Lvl 7)",
                                     variable=show_cecilia_var, bg=THEME["bg_color"],
                                     fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
                                     font=app.fonts["ui_label"])
    cb_show_cecilia.pack(anchor="w", pady=(4, 6))
    ToolTip(cb_show_cecilia, "Keep Cecilia (Level 7) visible and selectable on the main window persona slider without needing secret clicks.", app=app)

    # 4. Subagent Routing: Orchestrator Chooses (0 or many freely) vs Custom Setup
    try:
        from serenity_resources import (
            DELEGATION_ROUTING_MODES, DEFAULT_CUSTOM_WORKFLOWS,
            resolve_delegation_routing_key, get_custom_workflow_steps,
        )
    except Exception:
        DELEGATION_ROUTING_MODES = {
            "orchestrator": "Orchestrator Chooses (0 or many subagents freely)",
            "custom": "Custom Setup (user-defined step list)",
        }
        DEFAULT_CUSTOM_WORKFLOWS = {"verify_adjust_implement": []}
        resolve_delegation_routing_key = lambda r="", m="", a="": "custom" if str(r or m).strip().lower() == "custom" else "orchestrator"
        get_custom_workflow_steps = lambda k, o=None: []
    _deleg_cfg = getattr(app, "config", {}) if isinstance(getattr(app, "config", {}), dict) else {}

    _init_routing = resolve_delegation_routing_key(
        _deleg_cfg.get("delegation_routing", ""),
        _deleg_cfg.get("delegation_mode", ""),
        _deleg_cfg.get("delegation_architecture", ""),
    )
    routing_var = vars_dict.setdefault("delegation_routing_var", tk.StringVar(value=_init_routing))
    lbl_route = tk.Label(frame, text="Subagent Routing (Lvls 6 & 7):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_route.pack(anchor="w", pady=(4, 2))
    ToolTip(lbl_route, "Orchestrator Chooses: Lvl 6/7 freely calls 0 or many subagents on demand. Custom Setup: follow your editable step plan.", app=app)
    route_frame = tk.Frame(frame, bg=THEME["bg_color"])
    route_frame.pack(anchor="w", pady=(0, 6))
    for val, txt in DELEGATION_ROUTING_MODES.items():
        rb = tk.Radiobutton(route_frame, text=txt, variable=routing_var, value=val,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(anchor="w", pady=1)

    # 4a. Custom Setup picker + step-list editor (shown only in Custom Setup mode)
    lbl_wf = tk.Label(frame, text="Custom Setup Workflow:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    ToolTip(lbl_wf, "Editable step plan for Custom Setup. 'orchestrator' steps run in-stream; numeric Lvl steps dispatch subagents.", app=app)
    _wf_seed = list(DEFAULT_CUSTOM_WORKFLOWS.keys()) or ["verify_adjust_implement"]
    _wf_overlay_raw = _deleg_cfg.get("delegation_custom_workflows")
    _wf_overlay = [str(k) for k in _wf_overlay_raw.keys()] if isinstance(_wf_overlay_raw, dict) else []
    wf_var = vars_dict.setdefault("delegation_custom_workflow_var", tk.StringVar(value=str(_deleg_cfg.get("delegation_custom_workflow", "") or "verify_adjust_implement")))
    wf_hdr = tk.Frame(frame, bg=THEME["bg_color"])
    wf_combo = ttk.Combobox(wf_hdr, textvariable=wf_var,
                            values=sorted(set(_wf_seed + _wf_overlay)) or _wf_seed,
                            state="readonly", width=28)
    wf_combo.pack(side="left", fill=tk.X, expand=True)
    ToolTip(wf_combo, "Select the custom workflow to edit. Edits persist to delegation_custom_workflows[key].", app=app)

    wf_editor = tk.Frame(frame, bg=THEME["bg_color"])
    _rows: list = []
    _cur_wf_key = {"key": ""}

    def _wf_steps_from_rows():
        out = []
        for r in _rows:
            try:
                _lvl_raw = str(r["lvl"].get()).strip().lower()
            except Exception:
                _lvl_raw = "orchestrator"
            if _lvl_raw in ("", "orch", "orchestrator", "o"):
                _lvl_val = "orchestrator"
            elif _lvl_raw.isdigit():
                _lvl_val = int(_lvl_raw)
            else:
                _lvl_val = _lvl_raw
            out.append({
                "lvl": _lvl_val,
                "role": str(r["role"].get()).strip(),
                "brief": str(r["brief"].get()).strip(),
            })
        vars_dict["custom_workflow_steps"] = out
        return out

    def _clear_rows():
        for r in list(_rows):
            try:
                r["frame"].destroy()
            except Exception:
                pass
        _rows.clear()

    def _make_row(step):
        row_f = tk.Frame(wf_editor, bg=THEME["widget_bg_color"])
        row_f.pack(fill=tk.X, pady=1)
        lvl_v = tk.StringVar(value=str(step.get("lvl", "orchestrator")))
        role_v = tk.StringVar(value=str(step.get("role", "")))
        brief_v = tk.StringVar(value=str(step.get("brief", "")))
        tk.Entry(row_f, textvariable=lvl_v, width=5, font=app.fonts["ui_small"]).pack(side="left", padx=(2, 0))
        tk.Entry(row_f, textvariable=role_v, width=12, font=app.fonts["ui_small"]).pack(side="left", padx=2)
        tk.Entry(row_f, textvariable=brief_v, font=app.fonts["ui_small"]).pack(side="left", fill=tk.X, expand=True, padx=2)
        row = {"frame": row_f, "lvl": lvl_v, "role": role_v, "brief": brief_v}

        def _up():
            i = _rows.index(row) if row in _rows else -1
            if i > 0:
                _rows[i], _rows[i - 1] = _rows[i - 1], _rows[i]
                _rebuild()

        def _down():
            i = _rows.index(row) if row in _rows else -1
            if 0 <= i < len(_rows) - 1:
                _rows[i], _rows[i + 1] = _rows[i + 1], _rows[i]
                _rebuild()

        def _del():
            if row in _rows:
                _rows.remove(row)
            try:
                row_f.destroy()
            except Exception:
                pass
            _wf_steps_from_rows()

        tk.Button(row_f, text="Up", width=3, command=_up, font=app.fonts["ui_small"]).pack(side="left", padx=1)
        tk.Button(row_f, text="Down", width=4, command=_down, font=app.fonts["ui_small"]).pack(side="left", padx=1)
        tk.Button(row_f, text="X", width=2, command=_del, font=app.fonts["ui_small"]).pack(side="left", padx=(1, 2))
        for v in (lvl_v, role_v, brief_v):
            try:
                v.trace_add("write", lambda *a: _wf_steps_from_rows())
            except Exception:
                pass
        _rows.append(row)

    def _rebuild():
        _clear_rows()
        for s in list(vars_dict.get("custom_workflow_steps") or []):
            if isinstance(s, dict):
                _make_row(s)

    def _add_row():
        _make_row({"lvl": "orchestrator", "role": "", "brief": ""})
        _wf_steps_from_rows()

    def _new_wf():
        try:
            from tkinter import simpledialog
            name = simpledialog.askstring("New Custom Workflow", "Workflow key (e.g. research_and_build):", parent=win)
        except Exception:
            name = None
        clean = str(name or "").strip().replace(" ", "_")
        if not clean:
            return
        wfs = _deleg_cfg.setdefault("delegation_custom_workflows", {})
        if clean not in wfs:
            wfs[clean] = [{"lvl": "orchestrator", "role": "orchestrate", "brief": "Frame and execute."}]
        vals = sorted(set(list(wf_combo.cget("values")) + [clean]))
        wf_combo.config(values=vals)
        _cur_wf_key["key"] = ""
        wf_var.set(clean)

    def _del_wf():
        key = str(wf_var.get() or "").strip()
        if not key or key == "verify_adjust_implement":
            return
        wfs = _deleg_cfg.get("delegation_custom_workflows")
        if isinstance(wfs, dict):
            wfs.pop(key, None)
        vals = [v for v in wf_combo.cget("values") if v != key] or ["verify_adjust_implement"]
        wf_combo.config(values=vals)
        _cur_wf_key["key"] = ""
        wf_var.set(vals[0])

    tk.Button(wf_hdr, text="+ New", command=_new_wf, font=app.fonts["ui_small"]).pack(side="left", padx=(4, 2))
    tk.Button(wf_hdr, text="Del", command=_del_wf, font=app.fonts["ui_small"]).pack(side="left")

    def _load_wf(*_a):
        key = str(wf_var.get() or "").strip() or "verify_adjust_implement"
        if _cur_wf_key["key"] == key and "custom_workflow_steps" in vars_dict:
            return
        _cur_wf_key["key"] = key
        try:
            vars_dict["custom_workflow_steps"] = get_custom_workflow_steps(key, _deleg_cfg.get("delegation_custom_workflows"))
        except Exception:
            vars_dict["custom_workflow_steps"] = []
        _rebuild()

    _add_btn = tk.Button(wf_editor, text="+ Add Step", command=_add_row, font=app.fonts["ui_small"])
    _add_btn.pack(anchor="w", pady=2)
    ToolTip(_add_btn, "Append a new workflow step row (Lvl, role, brief).", app=app)
    try:
        wf_var.trace_add("write", _load_wf)
    except Exception:
        pass
    _load_wf()

    def _on_routing_change(*_a):
        try:
            _rkey = str(routing_var.get() or "orchestrator").strip().lower()
        except Exception:
            _rkey = "orchestrator"
        try:
            wf_combo.config(state="readonly" if _rkey == "custom" else "disabled")
            if _rkey == "custom":
                lbl_wf.pack(anchor="w", pady=(0, 2))
                wf_hdr.pack(anchor="w", fill=tk.X, pady=(0, 4))
                wf_editor.pack(anchor="w", fill=tk.X, pady=(0, 8))
            else:
                lbl_wf.pack_forget()
                wf_hdr.pack_forget()
                wf_editor.pack_forget()
        except Exception:
            pass

    try:
        routing_var.trace_add("write", _on_routing_change)
    except Exception:
        pass
    _on_routing_change()

    # 6. Escalation Gates (Part E: Subagent Lvls 1-5 + separate Lvl 7 Cecilia)
    _sub_g_init = str(_deleg_cfg.get("subagent_escalation_gate", "off") or "off").strip().lower()
    if _sub_g_init == "open":
        _sub_g_init = "on"
    sub_gate_var = vars_dict.setdefault("subagent_escalation_gate_var", tk.StringVar(value=_sub_g_init))
    lbl_sgate = tk.Label(frame, text="Subagent Escalation Gate (Lvls 1-5):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_sgate.pack(anchor="w", pady=(4, 2))
    sgate_f = tk.Frame(frame, bg=THEME["bg_color"])
    sgate_f.pack(anchor="w", pady=(0, 6))
    sgate_rbs = []
    for sg_val, sg_lbl in [("off", "Off"), ("popup", "Allow / Deny Popup"), ("on", "On (Auto)")]:
        rb = tk.Radiobutton(
            sgate_f, text=sg_lbl, variable=sub_gate_var, value=sg_val,
            indicatoron=False, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"], activebackground=THEME["electric_blue"],
            activeforeground="#000000", font=app.fonts["ui_small"], padx=8,
        )
        rb.pack(side="left", padx=2)
        sgate_rbs.append((rb, sg_val))
    bind_radio_contrast(sub_gate_var, sgate_rbs)

    _cec_g_init = str(_deleg_cfg.get("cecilia_escalation_gate", "one_way_mirror") or "one_way_mirror").strip().lower()
    cec_gate_var = vars_dict.setdefault("cecilia_escalation_gate_var", tk.StringVar(value=_cec_g_init))
    lbl_cgate = tk.Label(frame, text="Cecilia Escalation Gate (Lvl 7):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_cgate.pack(anchor="w", pady=(2, 2))
    cgate_f = tk.Frame(frame, bg=THEME["bg_color"])
    cgate_f.pack(anchor="w", pady=(0, 6))
    cgate_rbs = []
    for cg_val, cg_lbl in [
        ("one_way_mirror", "One-way mirror (Off)"),
        ("prime_portal", "Prime portal"),
        ("popup", "Confirm Popup"),
        ("open_gate", "Open Gate (On)"),
    ]:
        rb = tk.Radiobutton(
            cgate_f, text=cg_lbl, variable=cec_gate_var, value=cg_val,
            indicatoron=False, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"], activebackground=THEME["electric_blue"],
            activeforeground="#000000", font=app.fonts["ui_small"], padx=8,
        )
        rb.pack(side="left", padx=2)
        cgate_rbs.append((rb, cg_val))
    bind_radio_contrast(cec_gate_var, cgate_rbs)

    # --- Section: Deep Cook & Formatting Pipeline ---
    lbl_dc_head = tk.Label(frame, text="Deep Cook & Formatting Pipeline:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_dc_head.pack(anchor="w", pady=(12, 4))

    # 7. Deep Cook Execution Cycles (2, 3, 4, 8, 12, 16, 20, auto)
    cyc_var = vars_dict.get("deep_cook_cycles_var")
    if cyc_var is None:
        cyc_var = tk.StringVar(value=str(getattr(app, "config", {}).get("deep_cook_cycles", "3")).lower())
        vars_dict["deep_cook_cycles_var"] = cyc_var

    lbl_cyc = tk.Label(frame, text="Deep Cook Execution Cycles:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_cyc.pack(anchor="w", pady=(4, 2))
    ToolTip(lbl_cyc, "Maximum recursive reasoning cycles allowed before mandatory synthesis (2, 3, 4, 8, 12, 16, 20, or Auto).", app=app)
    cyc_f = tk.Frame(frame, bg=THEME["bg_color"])
    cyc_f.pack(anchor="w", pady=(0, 6))
    cyc_rbs = []
    cycle_opts = [
        ("2", "2 Cycles"),
        ("3", "3 Cycles"),
        ("4", "4 Cycles"),
        ("8", "8 Cycles"),
        ("12", "12 Cycles"),
        ("16", "16 Cycles"),
        ("20", "20 Cycles"),
        ("auto", "Auto")
    ]
    for idx, (c_val, c_txt) in enumerate(cycle_opts):
        rb = tk.Radiobutton(cyc_f, text=c_txt, variable=cyc_var, value=c_val, indicatoron=False,
                            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
                            activebackground=THEME["electric_blue"], activeforeground="#000000",
                            font=app.fonts["ui_small"], width=8 if c_val != "auto" else 6)
        rb.grid(row=idx // 4, column=idx % 4, padx=1, pady=1, sticky="ew")
        cyc_f.grid_columnconfigure(idx % 4, weight=1)
        ToolTip(rb, f"Limit Deep Cook reasoning to {c_txt}." if c_val != "auto" else "Auto mode: runs recursively until model reaches total resolution.", app=app)
        cyc_rbs.append((rb, c_val))
    bind_radio_contrast(cyc_var, cyc_rbs)

    # 8. Agent & Deep Cook Cooperation
    coop_var = vars_dict.get("deep_cook_coop_var")
    if coop_var is None:
        coop_var = tk.StringVar(value=str(getattr(app, "config", {}).get("deep_cook_agent_coop", "otl_per_step")))
        vars_dict["deep_cook_coop_var"] = coop_var

    lbl_coop = tk.Label(frame, text="Agent & Deep Cook Cooperation:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_coop.pack(anchor="w", pady=(4, 2))
    ToolTip(lbl_coop, "Specifies how autonomous agents coordinate during Deep Cook cycles.", app=app)
    coop_f = tk.Frame(frame, bg=THEME["bg_color"])
    coop_f.pack(anchor="w", pady=(0, 6))
    coop_rbs = []
    for val, txt, tip in [
        ("otl_per_step", "OTL Per-Step", "Offload orchestrator and run specialized subagent on each individual step."),
        ("otl_per_cycle", "OTL Per-Cycle", "Run subagent on whole cycle, offload to review upon cycle completion."),
        ("independent", "Independent / Off", "Run Deep Cook solely on the active engine without subagent swaps.")
    ]:
        rb = tk.Radiobutton(coop_f, text=txt, variable=coop_var, value=val, indicatoron=False,
                            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
                            activebackground=THEME["electric_blue"], activeforeground="#000000",
                            font=app.fonts["ui_small"], padx=6)
        rb.pack(side=tk.LEFT, padx=2, pady=1)
        ToolTip(rb, tip, app=app)
        coop_rbs.append((rb, val))
    bind_radio_contrast(coop_var, coop_rbs)

    try:
        from System.system_prompt_editor import inject_system_prompt_editor
        inject_system_prompt_editor(frame, app, win, vars_dict, bind_radio_contrast_fn=bind_radio_contrast)
    except Exception as _spe_err:
        print(f"[SETTINGS] System Prompt Editor hook notice: {_spe_err}")

    try:
        from System.autonomy_ui_wiring import inject_agents_tab_autonomy_controls
        inject_agents_tab_autonomy_controls(frame, app, win, vars_dict, bind_radio_contrast_fn=bind_radio_contrast)
    except Exception as _aut_err:
        print(f"[SETTINGS] Autonomy wiring skipped: {_aut_err}")

    try:
        from System.serenity_p2p_ui_wiring import inject_agents_tab_p2p_controls
        inject_agents_tab_p2p_controls(frame, app, win, vars_dict, bind_radio_contrast_fn=bind_radio_contrast)
    except Exception as _p2p_err:
        print(f"[SETTINGS] P2P Agents tab hook notice: {_p2p_err}")

    try:
        from System.subagent_tool_center import open_subagent_tool_center
        tk.Button(
            frame, text="🛠️ Subagent Tool Center",
            command=lambda: open_subagent_tool_center(win, app, vars_dict),
            bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_small"],
        ).pack(anchor="w", padx=8, pady=(4, 6))
    except Exception as _stc_err:
        print(f"[SETTINGS] Subagent Tool Center hook notice: {_stc_err}")

    return frame


def build_additional_tab(parent, app, win, vars_dict):
    """
    Builds Tab 4: Additional Settings.
    Single column layout:
    - Checkboxes from Offline Mode to Enable ToolTips.
    - Configurable response target length.
    - Hardware & Multimedia controls.
    - Status Bar (Loading Bar & Status Area) in one dedicated section.
    """
    frame = tk.Frame(parent, bg=THEME["bg_color"], padx=10, pady=8)

    # --- Section 1: System Toggles ---
    lbl_togs = tk.Label(frame, text="System & Interface Toggles:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_togs.pack(anchor="w", pady=(2, 4))

    tog_grid = tk.Frame(frame, bg=THEME["bg_color"])
    tog_grid.pack(fill=tk.X, pady=2)
    tog_grid.grid_columnconfigure(0, weight=1)
    tog_grid.grid_columnconfigure(1, weight=1)

    try:
        from System.autonomy_core import normalize_dmn_config, DMN_DEPTH_PRESETS
    except ImportError:
        from autonomy_core import normalize_dmn_config, DMN_DEPTH_PRESETS

    _dmn_cfg = normalize_dmn_config(dict(getattr(app, "config", {}) or {}))
    defaults = {
        "offline_mode_var": tk.BooleanVar(value=app.config.get("offline_mode", False)),
        "true_autonomy_var": tk.BooleanVar(
            value=bool(app.config.get("true_autonomy_enabled", False)) and bool(app.config.get("offline_mode", False))
        ),
        "kiwix_search_enabled_var": tk.BooleanVar(value=app.config.get("kiwix_search_enabled", True)),
        "kiwix_zim_dir_var": tk.StringVar(value=app.config.get("kiwix_zim_dir", "")),
        "extended_archive_dir_var": tk.StringVar(value=app.config.get("extended_archive_dir", "")),
        "auto_vram_var": tk.BooleanVar(value=app.config.get("auto_vram_offload", False)),
        "vram_floor_var": tk.StringVar(value=str(app.config.get("apex_vram_floor_mb", 420))),
        "spec_draft_var": tk.BooleanVar(value=app.config.get("speculative_drafting", False)),
        "ghost_var": tk.BooleanVar(value=app.config.get("ghost_mode", False)),
        "thinking_var": tk.BooleanVar(value=app.config.get("thinking_checkbox", True)),
        "benchmark_var": tk.BooleanVar(value=app.config.get("benchmark_enabled", False)),
        "inline_md_var": tk.BooleanVar(value=app.config.get("inline_markdown", True)),
        "format_prompts_var": tk.BooleanVar(value=app.config.get("format_prompts_markdown", False)),
        "monitor_graph_var": tk.BooleanVar(value=app.config.get("monitor_graph_mode", False)),
        "scroll_lock_var": tk.BooleanVar(value=app.config.get("scroll_lock_enabled", False)),
        "show_tooltips_var": tk.BooleanVar(value=app.config.get("show_tooltips", True)),
        "show_terminal_drawer_var": tk.BooleanVar(value=app.config.get("show_terminal_drawer", True)),
        "resp_len_var": tk.StringVar(value=app.config.get("response_length", "natural")),
        "media_var": tk.IntVar(value=app.config.get("media_rendering", 2)),
        "dev_names": ["Default Input Device"],
        "stt_dev_var": tk.StringVar(value="Default Input Device"),
        "stt_lang_var": tk.StringVar(value=app.config.get("stt_language", "en-US")),
        "multimedia_handling_var": tk.StringVar(value="auto"),
        "dmn_enabled_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_enabled", True))),
        "dmn_mode_var": tk.StringVar(value=str(_dmn_cfg.get("dmn_mode", "dmn"))),
        "dmn_depth_var": tk.StringVar(value=str(_dmn_cfg.get("dmn_depth", "standard"))),
        "dmn_consolidation_passes_var": tk.StringVar(value=str(_dmn_cfg.get("dmn_consolidation_passes", 2))),
        "dmn_step_workspace_peek_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_step_workspace_peek", True))),
        "dmn_step_llm_distill_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_step_llm_distill", True))),
        "dmn_step_consolidate_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_step_consolidate", True))),
        "dmn_step_dream_harvest_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_step_dream_harvest", False))),
        "dmn_step_closed_loop_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_step_closed_loop", False))),
        "dmn_skip_unchanged_var": tk.BooleanVar(value=bool(_dmn_cfg.get("dmn_skip_unchanged", True))),
        "dmn_save_tools_var": tk.BooleanVar(value=bool(app.config.get("dmn_save_tool_traces", False))),
        "dmn_save_reason_var": tk.BooleanVar(value=bool(app.config.get("dmn_save_reasoning_traces", False))),
        "dmn_merge_threshold_var": tk.DoubleVar(value=float(app.config.get("dmn_merge_threshold", 0.15))),
        "dmn_study_sources_var": tk.StringVar(value=str(app.config.get("dmn_study_sources", "S:/Wikiwiki"))),
        "dmn_lvl_plan_vars": {
            str(i): tk.BooleanVar(value=bool(app.config.get("dmn_level_plans", {}).get(str(i), {}).get("enabled", True)))
            for i in range(1, 8)
        },
        "sc_val": tk.IntVar(value=8),
        "status_mode_var": tk.StringVar(value=app.config.get("status_bar_mode", "hybrid")),
        "anim_style_var": tk.StringVar(value=app.config.get("status_bar_anim_style", "spinner")),
        "sb_dmn_var": tk.BooleanVar(value=app.config.get("status_bar_dmn_idle", True)),
        "sb_fallback_var": tk.BooleanVar(value=app.config.get("status_bar_fallback_info", True)),
        "sb_linger_var": tk.DoubleVar(value=float(app.config.get("status_bar_linger_sec", 5.0))),
        "wait_on_tool_calls_var": tk.BooleanVar(value=app.config.get("wait_on_tool_calls", False)),
        "expanded_file_access_var": tk.BooleanVar(value=app.config.get("expanded_file_access", False)),
        "expanded_file_roots_var": tk.StringVar(value=str(app.config.get("expanded_file_roots", "") or "")),
        "confirm_external_file_ops_var": tk.BooleanVar(value=bool(app.config.get("confirm_external_file_ops", False))),
        "media_gen_mode_var": tk.StringVar(value=app.config.get("media_gen_mode", "off")),
        "media_gen_backend_var": tk.StringVar(value=app.config.get("media_gen_backend", "sd_cpp")),
        "media_gen_res_var": tk.StringVar(value=app.config.get("media_gen_resolution", "768x768")),
        "video_gen_frames_var": tk.IntVar(value=int(app.config.get("video_gen_frames", 16))),
        "video_gen_fps_var": tk.IntVar(value=int(app.config.get("video_gen_fps", 8))),
        "media_gen_evacuate_var": tk.BooleanVar(value=app.config.get("media_gen_evacuate_vram", True)),
    }
    for k, v in defaults.items():
        if k not in vars_dict or vars_dict[k] is None:
            vars_dict[k] = v

    toggles_list = [
        ("Offline Mode (Block Net)", vars_dict["offline_mode_var"], "Blocks all outbound internet traffic while allowing local loopback."),
        ("Include Kiwix ZIM Articles in Search", vars_dict["kiwix_search_enabled_var"], "Includes local Kiwix .zim archive extracts in Lvl 2 and web_search tool lookups (also works in Offline Mode)."),
        ("Dynamic Auto-Offload", vars_dict["auto_vram_var"], "Automatically flushes inactive model layers from VRAM to prevent memory exhaustion."),
        ("Speculative MTP Drafting (>= 4GB Models)", vars_dict["spec_draft_var"], "Accelerates token generation using assistant drafter speculative decoding (automatically bypassed for models < 4GB)."),
        ("Ghost Mode", vars_dict["ghost_var"], "Disables chat history persistence to disk for private sessions."),
        ("Thinking Process", vars_dict["thinking_var"], "Controls whether internal model thought logs and reasoning blocks are captured."),
        ("Loading Benchmark", vars_dict["benchmark_var"], "Runs a quick memory throughput benchmark upon model initialization."),
        ("Inline Markdown", vars_dict["inline_md_var"], "Enables real-time formatting for bold, italics, tables, and math equations."),
        ("Format Prompts Markdown", vars_dict["format_prompts_var"], "Applies markdown formatting to user prompt messages (disabled by default to preserve raw math like 3*3*5*5)."),
        ("Monitor Graph vs Line", vars_dict["monitor_graph_var"], "Switches hardware telemetry display between graphs and text lines."),
        ("Scroll Lock to Lines of Text", vars_dict["scroll_lock_var"], "Locks chat viewport in place during generation to prevent forced autoscrolling when reviewing backlog."),
        ("Enable Hover Tooltips / Help", vars_dict["show_tooltips_var"], "Displays helpful linger-hover information boxes across UI controls."),
        ("Show Bottom Terminal Drawer", vars_dict["show_terminal_drawer_var"], "Shows or hides the collapsible bottom terminal drawer under the chat area."),
        ("Wait on Tool Calls", vars_dict["wait_on_tool_calls_var"], "Wait synchronously for external tool subprocesses and media synthesis to finish before resuming LLM generation."),
        ("Expanded File Access (Read/Write/Move for Cecilia & Power Users)", vars_dict["expanded_file_access_var"], "Injects local file-access authorization into model prompts for read_file, write_file, patch_file, list_directory, and organize_files (sensitive .env/keys/OS dirs remain blocked)."),
        ("Allow/Deny Popup for External File Ops", vars_dict["confirm_external_file_ops_var"], "Prompts Allow Once / Allow Folder / Deny when file tools access paths outside Serenity workspace + Extra Allowed Roots. OFF = auto-allow non-protected paths."),
        ("True Autonomy (Unattended Terminal — Offline Only)", vars_dict["true_autonomy_var"], "Bypasses the terminal command approval popup for unattended runs. REQUIRES Offline Mode ON. Credential/key/vault, sandbox, and destructive-command guards remain enforced.")
    ]

    _true_auto_cb = None

    def _on_true_autonomy_toggle():
        if not vars_dict["true_autonomy_var"].get():
            return
        if not vars_dict["offline_mode_var"].get():
            vars_dict["true_autonomy_var"].set(False)
            messagebox.showwarning(
                "Offline Mode Required",
                "True Autonomy cannot be enabled while Offline Mode is OFF.\n\n"
                "Enable 'Offline Mode (Block Net)' first as a mandatory security boundary.",
                parent=win,
            )
            return
        disclaimer = (
            "TRUE AUTONOMY SECURITY DISCLAIMER\n\n"
            "Enabling True Autonomy bypasses the interactive terminal command approval popup "
            "so Serenity Prime, Cecilia, and subagents can execute local shell commands unattended.\n\n"
            "ACTIVE SAFEGUARDS (ALWAYS ENFORCED):\n"
            "• Offline Mode MUST remain ON (turning Offline Mode OFF automatically disables True Autonomy).\n"
            "• Credential, key, .env, and vault file access remains blocked.\n"
            "• Workspace sandbox roots and destructive OS/disk command guards remain active.\n"
            "• Every auto-approved command is written to the terminal/backend log.\n\n"
            "You assume full responsibility for unattended local command execution.\n"
            "Enable True Autonomy?"
        )
        if not messagebox.askyesno(
            "True Autonomy — Security Disclaimer",
            disclaimer,
            icon="warning",
            default=messagebox.NO,
            parent=win,
        ):
            vars_dict["true_autonomy_var"].set(False)

    for idx, (txt, var, tip) in enumerate(toggles_list):
        r, c = divmod(idx, 2)
        is_true_auto = "True Autonomy" in txt
        cb = tk.Checkbutton(
            tog_grid,
            text=txt,
            variable=var,
            command=_on_true_autonomy_toggle if is_true_auto else None,
            bg=THEME["bg_color"],
            fg="#ff4444" if is_true_auto else ("#ff8800" if "Offline" in txt else THEME["fg_color"]),
            selectcolor=THEME["widget_bg_color"],
            font=app.fonts["ui_small"],
        )
        cb.grid(row=r, column=c, sticky="w", padx=6, pady=2)
        ToolTip(cb, tip, app=app)
        if is_true_auto:
            _true_auto_cb = cb

    def _sync_true_auto_offline_lock(*_args):
        off_on = bool(vars_dict["offline_mode_var"].get())
        if not off_on and vars_dict["true_autonomy_var"].get():
            vars_dict["true_autonomy_var"].set(False)
        if _true_auto_cb is not None and _true_auto_cb.winfo_exists():
            _true_auto_cb.config(state=tk.NORMAL if off_on else tk.DISABLED)

    vars_dict["offline_mode_var"].trace_add("write", _sync_true_auto_offline_lock)
    _sync_true_auto_offline_lock()

    # Kiwix ZIM Folder selector
    zim_row = tk.Frame(frame, bg=THEME["bg_color"])
    zim_row.pack(fill="x", pady=(4, 4))
    tk.Label(zim_row, text="Kiwix ZIM Folder:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side="left", padx=(0, 6))
    tk.Entry(zim_row, textvariable=vars_dict["kiwix_zim_dir_var"], bg=THEME["widget_bg_color"], fg=THEME["fg_color"], insertbackground=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side="left", fill="x", expand=True, padx=(0, 6))

    def _browse_zim_dir():
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=win, initialdir=vars_dict["kiwix_zim_dir_var"].get() or getattr(app, "script_dir", os.getcwd()))
        if d:
            vars_dict["kiwix_zim_dir_var"].set(d)

    btn_zim = tk.Button(zim_row, text="Browse...", command=_browse_zim_dir, bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_small"], padx=8, pady=1)
    btn_zim.pack(side="left")
    ToolTip(zim_row, "Folder containing local .zim archives searched by Lvl 2 / web_search.", app=app)

    # Extra Allowed Roots selector (semicolon-separated project/repo dirs)
    roots_row = tk.Frame(frame, bg=THEME["bg_color"])
    roots_row.pack(fill="x", pady=(2, 4))
    tk.Label(roots_row, text="Extra Allowed Roots:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side="left", padx=(0, 6))
    tk.Entry(roots_row, textvariable=vars_dict["expanded_file_roots_var"], bg=THEME["widget_bg_color"], fg=THEME["fg_color"], insertbackground=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side="left", fill="x", expand=True, padx=(0, 6))

    def _browse_add_root():
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=win, initialdir=getattr(app, "script_dir", os.getcwd()))
        if d:
            cur = [p.strip() for p in re.split(r"[;,\r\n]+", vars_dict["expanded_file_roots_var"].get() or "") if p.strip()]
            norm_d = os.path.normpath(d)
            if not any(os.path.normcase(p) == os.path.normcase(norm_d) for p in cur):
                cur.append(norm_d)
                vars_dict["expanded_file_roots_var"].set("; ".join(cur))

    tk.Button(roots_row, text="Add Folder...", command=_browse_add_root, bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_small"], padx=8, pady=1).pack(side="left", padx=(0, 4))
    tk.Button(roots_row, text="Clear", command=lambda: vars_dict["expanded_file_roots_var"].set(""), bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], padx=6, pady=1).pack(side="left")
    ToolTip(roots_row, "Semicolon-separated extra repo/project folders auto-allowed (no popup) and surfaced to models in [LOCAL FILE ACCESS].", app=app)

    # Extended Archive Storage Folder selector
    ext_row = tk.Frame(frame, bg=THEME["bg_color"])
    ext_row.pack(fill="x", pady=(4, 4))
    tk.Label(ext_row, text="Extended Archive Dir:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side="left", padx=(0, 6))
    tk.Entry(ext_row, textvariable=vars_dict["extended_archive_dir_var"], bg=THEME["widget_bg_color"], fg=THEME["fg_color"], insertbackground=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side="left", fill="x", expand=True, padx=(0, 6))

    def _browse_ext_dir():
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=win, initialdir=vars_dict["extended_archive_dir_var"].get() or getattr(app, "script_dir", os.getcwd()))
        if d:
            vars_dict["extended_archive_dir_var"].set(d)

    btn_ext = tk.Button(ext_row, text="Browse...", command=_browse_ext_dir, bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_small"], padx=8, pady=1)
    btn_ext.pack(side="left")
    ToolTip(ext_row, "Optional external storage root (e.g. D:/SerenityArchive) for Users/ and History/ archives indexed by TurboVec.", app=app)

    # MTP & Speculative Drafter Combos Scanner
    def _open_mtp_scanner():
        try:
            from System.mtp_combo_scanner import open_mtp_combos_dialog
            open_mtp_combos_dialog(win, app)
        except Exception as err:
            messagebox.showerror("MTP Scanner", f"Failed to open MTP scanner: {err}", parent=win)

    btn_mtp = tk.Button(frame, text="⚡ MTP & Speculative Drafter Combos Scanner",
                        command=_open_mtp_scanner,
                        bg=THEME["widget_bg_color"], fg="#00ffcc", font=app.fonts["ui_button"], padx=8, pady=2)
    btn_mtp.pack(anchor="w", pady=(6, 4))
    ToolTip(btn_mtp, "Scan library for compatible companion drafters, pair models, and apply GPU layer recommendations.", app=app)

    # Target Response Length
    lbl_resp = tk.Label(frame, text="Configurable Target Response Length:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["ui_label"])
    lbl_resp.pack(anchor="w", pady=(8, 2))
    ToolTip(lbl_resp, "Configurable target response length (natural uses proportional conversational pacing).", app=app)
    resp_f = tk.Frame(frame, bg=THEME["bg_color"])
    resp_f.pack(anchor="w", pady=(0, 6))
    for opt in ["natural", "mini", "short", "medium", "long", "matched"]:
        rb = tk.Radiobutton(resp_f, text=opt.capitalize(), variable=vars_dict["resp_len_var"], value=opt,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(side=tk.LEFT, padx=3)
        ToolTip(rb, f"Set target response length to {opt}.", app=app)

    # --- Section 2: Hardware & Media ---
    lbl_hw = tk.Label(frame, text="Hardware, Multimedia & Projector:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_hw.pack(anchor="w", pady=(10, 4))

    hw_f = tk.Frame(frame, bg=THEME["bg_color"])
    hw_f.pack(fill=tk.X, pady=2)

    # Rich Media
    r_med = tk.Frame(hw_f, bg=THEME["bg_color"])
    r_med.pack(fill=tk.X, pady=2)
    tk.Label(r_med, text="Rich Media Rendering:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    for v, t in [(0, "None"), (1, "Inline"), (2, "Popup")]:
        rb = tk.Radiobutton(r_med, text=t, variable=vars_dict["media_var"], value=v,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(side=tk.LEFT, padx=4)
        ToolTip(rb, f"Set media rendering mode to {t}.", app=app)

    # STT Mic & Language
    r_stt = tk.Frame(hw_f, bg=THEME["bg_color"])
    r_stt.pack(fill=tk.X, pady=2)
    tk.Label(r_stt, text="STT Mic Input:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    stt_combo = ttk.Combobox(r_stt, textvariable=vars_dict["stt_dev_var"], values=vars_dict["dev_names"], state="readonly", width=22)
    stt_combo.pack(side=tk.LEFT, padx=(0, 10))
    ToolTip(stt_combo, "Select local audio microphone device for Speech-To-Text dictation.", app=app)

    tk.Label(r_stt, text="STT Language:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    sttl_combo = ttk.Combobox(r_stt, textvariable=vars_dict["stt_lang_var"], values=["en-US", "en-GB", "es-ES", "fr-FR", "de-DE", "ja-JP", "zh-CN"], state="readonly", width=10)
    sttl_combo.pack(side=tk.LEFT)
    ToolTip(sttl_combo, "Select spoken language code for voice dictation.", app=app)

    # Multimedia Mode & Projector
    r_mm = tk.Frame(hw_f, bg=THEME["bg_color"])
    r_mm.pack(fill=tk.X, pady=2)
    tk.Label(r_mm, text="Multimedia Handling:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    _mm_tips = {
        "auto": "Route media to native multimodal projector when loaded, else fallback to Vision engine.",
        "vision": "Always use dedicated Vision Scout model for image/video analysis.",
        "native": "Always pass media directly into the active model's native multimodal projector.",
    }
    for opt in ["auto", "vision", "native"]:
        rb = tk.Radiobutton(r_mm, text=opt.capitalize(), variable=vars_dict["multimedia_handling_var"], value=opt,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(side=tk.LEFT, padx=4)
        ToolTip(rb, _mm_tips[opt], app=app)

    # VRAM Target
    r_vram = tk.Frame(hw_f, bg=THEME["bg_color"])
    r_vram.pack(fill=tk.X, pady=2)
    tk.Label(r_vram, text="VRAM Target (GB):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    vram_ent = tk.Entry(r_vram, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                        insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=6)
    bind_entry_limit(vram_ent, max_len=6)
    vram_mb = getattr(app, "state", {}).get("virtual_vram", 0)
    vram_ent.insert(0, str(vram_mb / 1024) if vram_mb else "0")
    vram_ent.pack(side=tk.LEFT)
    vars_dict["vram_ent"] = vram_ent
    ToolTip(vram_ent, "Target VRAM budget (GB) used by Auto-Detect when computing GPU layer splits.", app=app)
    tk.Label(r_vram, text="Floor (MB):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(10, 4))
    if "vram_floor_var" not in vars_dict:
        vars_dict["vram_floor_var"] = tk.StringVar(value=str(app.config.get("apex_vram_floor_mb", 420)))
    vram_floor_ent = tk.Entry(r_vram, textvariable=vars_dict["vram_floor_var"], bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                              insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=5)
    bind_entry_limit(vram_floor_ent, max_len=4)
    vram_floor_ent.pack(side=tk.LEFT)
    vars_dict["vram_floor_ent"] = vram_floor_ent
    ToolTip(vram_floor_ent, "APEX free VRAM floor in MB (default 420; 0 disables self-heal layer drop).", app=app)

    # Video Sub-Chunk Size
    r_chunk = tk.Frame(hw_f, bg=THEME["bg_color"])
    r_chunk.pack(fill=tk.X, pady=2)
    tk.Label(r_chunk, text="Video Sub-Chunk Size:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    scale_ratio = getattr(app, "scale_factor", 1.0)
    if scale_ratio <= 0.1:
        scale_ratio = 1.0
    sc_scale = tk.Scale(r_chunk, from_=1, to=128, orient=tk.HORIZONTAL, variable=vars_dict["sc_val"],
                        bg=THEME["bg_color"], fg=THEME["fg_color"], highlightthickness=0, resolution=1,
                        length=max(180, int(220 * scale_ratio)),
                        width=max(12, int(15 * scale_ratio)),
                        sliderlength=max(18, int(24 * scale_ratio)))
    sc_scale.pack(side=tk.LEFT, padx=4)
    ToolTip(sc_scale, "Number of video frames analyzed per Vision batch (lower uses less VRAM).", app=app)
    btn_sc_reset = tk.Button(r_chunk, text="Reset", command=lambda: vars_dict["sc_val"].set(8),
                             bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"])
    btn_sc_reset.pack(side=tk.LEFT, padx=4)
    ToolTip(btn_sc_reset, "Reset Video Sub-Chunk Size to default (8 frames).", app=app)

    # --- Section 2a: DMN Center (Consolidated Mode, Depth & Heavy Steps) ---
    dmn_lf = tk.LabelFrame(frame, text="🧠 DMN Center (Mode, Depth & Heavy Steps)", bg=THEME["bg_color"],
                           fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    dmn_lf.pack(fill=tk.X, pady=(8, 4))

    r_dmn_mode = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    r_dmn_mode.pack(fill=tk.X, pady=(0, 4))
    tk.Label(r_dmn_mode, text="Mode:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))

    def _on_dmn_mode_pick():
        m = str(vars_dict["dmn_mode_var"].get() or "dmn")
        vars_dict["dmn_enabled_var"].set(m != "off")

    for m_val, m_txt, m_tip in [
        ("off", "Off", "Disable idle DMN background reflection and research loops."),
        ("dmn", "DMN", "Run idle background reflection, vault distillation, and optional heavy steps."),
        ("research", "Research", "Run Autonomous Research orchestrator on idle (or via Quick Settings Run)."),
    ]:
        rb = tk.Radiobutton(
            r_dmn_mode, text=m_txt, variable=vars_dict["dmn_mode_var"], value=m_val,
            command=_on_dmn_mode_pick, indicatoron=False,
            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"], activeforeground="#000000",
            font=app.fonts["ui_small"], padx=8,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, m_tip, app=app)

    tk.Label(r_dmn_mode, text="Idle Timeout (mm:ss):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(14, 4))
    dmn_ent = tk.Entry(r_dmn_mode, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                       insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=7)
    bind_entry_limit(dmn_ent, max_len=8)
    dmn_ent.insert(0, str(app.config.get("dmn_timeout", "05:00")))
    dmn_ent.pack(side=tk.LEFT)
    vars_dict["dmn_ent"] = dmn_ent
    ToolTip(dmn_ent, "Idle wait duration (mm:ss) before DMN/Research starts automatically (00:00 disables timer).", app=app)

    r_dmn_depth = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    r_dmn_depth.pack(fill=tk.X, pady=(0, 4))
    tk.Label(r_dmn_depth, text="Depth Preset:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))

    def _on_dmn_depth_pick():
        d = str(vars_dict["dmn_depth_var"].get() or "standard")
        p = DMN_DEPTH_PRESETS.get(d, DMN_DEPTH_PRESETS["standard"])
        vars_dict["dmn_step_workspace_peek_var"].set(bool(p["dmn_step_workspace_peek"]))
        vars_dict["dmn_step_llm_distill_var"].set(bool(p["dmn_step_llm_distill"]))
        vars_dict["dmn_step_consolidate_var"].set(bool(p["dmn_step_consolidate"]))
        vars_dict["dmn_consolidation_passes_var"].set(str(p["dmn_consolidation_passes"]))
        vars_dict["dmn_step_dream_harvest_var"].set(bool(p["dmn_step_dream_harvest"]))

    for d_val, d_txt, d_tip in [
        ("light", "Light", "Fastest & lightest: backbone reflection + heuristic vault distill (no extra LLM passes)."),
        ("standard", "Standard", "Balanced: backbone + LLM turn distillation + 2-pass insight consolidation."),
        ("deep", "Deep", "Thorough: + 3-pass consolidation + Dream Curriculum export for Training Station."),
    ]:
        rb = tk.Radiobutton(
            r_dmn_depth, text=d_txt, variable=vars_dict["dmn_depth_var"], value=d_val,
            command=_on_dmn_depth_pick, indicatoron=False,
            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"], activeforeground="#000000",
            font=app.fonts["ui_small"], padx=7,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, d_tip, app=app)

    tk.Label(r_dmn_depth, text="Consolidation Passes:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(12, 4))
    dmn_passes_cb = ttk.Combobox(
        r_dmn_depth, textvariable=vars_dict["dmn_consolidation_passes_var"],
        values=["1", "2", "3", "4"], state="readonly", width=3,
    )
    dmn_passes_cb.pack(side=tk.LEFT)
    ToolTip(dmn_passes_cb, "Max recursive insight-on-insight consolidation passes per simmer cycle (1-4).", app=app)

    dmn_steps_grid = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    dmn_steps_grid.pack(fill=tk.X, pady=(2, 2))
    dmn_steps_grid.grid_columnconfigure(0, weight=1)
    dmn_steps_grid.grid_columnconfigure(1, weight=1)
    step_specs = [
        ("Workspace File Peek", "dmn_step_workspace_peek_var", False,
         "Read short 600-char previews from up to 8 small workspace files for architectural context."),
        ("LLM Turn Distillation", "dmn_step_llm_distill_var", False,
         "Use active LLM to distill unsimmered turns (uncheck for fast heuristic-only distillation)."),
        ("Recursive Consolidation", "dmn_step_consolidate_var", False,
         "Merge batches of 6 raw insights into higher-level abstractions with memory decay."),
        ("Dream Curriculum Export", "dmn_step_dream_harvest_var", False,
         "Export counterfactual replay and anchor records to dream_curriculum.jsonl after simmer."),
        ("Skip Unchanged Idle Ticks", "dmn_skip_unchanged_var", False,
         "Skip redundant backbone LLM calls when workspace files and chat history have not changed."),
        ("Closed-Loop Training (QLoRA/Wringer — Heavy)", "dmn_step_closed_loop_var", True,
         "OPT-IN HEAVY: Evacuates VRAM on idle to run Training Station STUDY -> JUDGE -> QLoRA -> MERGE."),
    ]
    for s_idx, (s_txt, s_key, is_heavy, s_tip) in enumerate(step_specs):
        sr, sc = divmod(s_idx, 2)
        cb_step = tk.Checkbutton(
            dmn_steps_grid, text=s_txt, variable=vars_dict[s_key],
            bg=THEME["bg_color"], fg="#ffaa44" if is_heavy else THEME["fg_color"],
            selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"],
        )
        cb_step.grid(row=sr, column=sc, sticky="w", padx=4, pady=1)
        ToolTip(cb_step, s_tip, app=app)

    r_dmn_traces = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    r_dmn_traces.pack(fill=tk.X, pady=(4, 0))
    tk.Label(r_dmn_traces, text="DMN Traces:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    cb_dmn_tools = tk.Checkbutton(
        r_dmn_traces, text="Save tool traces", variable=vars_dict["dmn_save_tools_var"],
        bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"]
    )
    cb_dmn_tools.pack(side=tk.LEFT, padx=(0, 15))
    ToolTip(cb_dmn_tools, "Store successful tool-call traces in SemanticVault DMN columns (errors/timeouts excluded).", app=app)
    cb_dmn_reason = tk.Checkbutton(
        r_dmn_traces, text="Save reasoning traces", variable=vars_dict["dmn_save_reason_var"],
        bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"]
    )
    cb_dmn_reason.pack(side=tk.LEFT, padx=(0, 8))
    ToolTip(cb_dmn_reason, "Store sanitized reasoning traces (thought tags stripped) in SemanticVault DMN columns.", app=app)

    r_dmn_thresh = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    r_dmn_thresh.pack(fill=tk.X, pady=2)
    tk.Label(r_dmn_thresh, text="LoRA Merge Threshold (Δ):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    s_thresh = tk.Scale(
        r_dmn_thresh, from_=0.0, to=1.0, resolution=0.05, orient=tk.HORIZONTAL,
        variable=vars_dict["dmn_merge_threshold_var"], length=160,
        bg=THEME["bg_color"], fg=THEME["electric_blue"], highlightthickness=0
    )
    s_thresh.pack(side=tk.LEFT, padx=(0, 8))
    ToolTip(s_thresh, "Minimum Wringer overall_delta required before merging a trained LoRA adapter.", app=app)

    r_dmn_src = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    r_dmn_src.pack(fill=tk.X, pady=2)
    tk.Label(r_dmn_src, text="Study Sources (.zim/files):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    dmn_src_ent = tk.Entry(
        r_dmn_src, textvariable=vars_dict["dmn_study_sources_var"],
        bg=THEME["widget_bg_color"], fg=THEME["fg_color"], width=36
    )
    dmn_src_ent.pack(side=tk.LEFT, fill=tk.X, expand=True)
    ToolTip(dmn_src_ent, "Comma-separated .zim archives, directories, or .jsonl files for closed-loop DMN study.", app=app)

    r_dmn_lvls = tk.Frame(dmn_lf, bg=THEME["bg_color"])
    r_dmn_lvls.pack(fill=tk.X, pady=2)
    tk.Label(r_dmn_lvls, text="Active Plan Levels:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    for lvl_i in range(1, 8):
        cb_l = tk.Checkbutton(
            r_dmn_lvls, text=f"L{lvl_i}", variable=vars_dict["dmn_lvl_plan_vars"][str(lvl_i)],
            bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"]
        )
        cb_l.pack(side=tk.LEFT, padx=2)
        ToolTip(cb_l, f"Include Persona Level {lvl_i} in closed-loop DMN study/training.", app=app)

    # --- Section 2b: Image, Video & GIF Synthesis Settings ---
    mg_lf = tk.LabelFrame(frame, text="🎬 Image, GIF & Video Synthesis", bg=THEME["bg_color"],
                          fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    mg_lf.pack(fill=tk.X, pady=(8, 4))

    r_mg1 = tk.Frame(mg_lf, bg=THEME["bg_color"])
    r_mg1.pack(fill=tk.X, pady=2)
    tk.Label(r_mg1, text="Active Gen Mode:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    for m_val, m_txt in [("off", "Off"), ("image", "Image (.png)"), ("gif", "Animated GIF (.gif)"), ("video", "Video (.mp4)")]:
        rb = tk.Radiobutton(r_mg1, text=m_txt, variable=vars_dict["media_gen_mode_var"], value=m_val,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(side=tk.LEFT, padx=3)
        ToolTip(rb, f"Set bottom-left media generator mode to {m_txt}.", app=app)

    r_mg2 = tk.Frame(mg_lf, bg=THEME["bg_color"])
    r_mg2.pack(fill=tk.X, pady=2)
    tk.Label(r_mg2, text="Backend:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    mg_back_combo = ttk.Combobox(r_mg2, textvariable=vars_dict["media_gen_backend_var"],
                                 values=["sd_cpp", "diffusers", "procedural"], state="readonly", width=12)
    mg_back_combo.pack(side=tk.LEFT, padx=(0, 10))
    ToolTip(mg_back_combo, "Select synthesis engine: sd_cpp (Tools/sd-cli.exe), diffusers, or procedural.", app=app)

    tk.Label(r_mg2, text="Resolution:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    mg_res_combo = ttk.Combobox(r_mg2, textvariable=vars_dict["media_gen_res_var"],
                                values=["512x512", "768x768", "1024x1024", "832x480"], state="readonly", width=10)
    mg_res_combo.pack(side=tk.LEFT, padx=(0, 10))
    ToolTip(mg_res_combo, "Target synthesis resolution (768x768 for SDXL/Flux, 832x480 for Wan2.1 1.3B).", app=app)

    tk.Label(r_mg2, text="Frames:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    mg_frm_combo = ttk.Combobox(r_mg2, textvariable=vars_dict["video_gen_frames_var"],
                                values=[8, 16, 24, 33], state="readonly", width=5)
    mg_frm_combo.pack(side=tk.LEFT, padx=(0, 8))

    tk.Label(r_mg2, text="FPS:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    mg_fps_combo = ttk.Combobox(r_mg2, textvariable=vars_dict["video_gen_fps_var"],
                                values=[6, 8, 12, 16, 24], state="readonly", width=4)
    mg_fps_combo.pack(side=tk.LEFT)

    cb_evac = tk.Checkbutton(mg_lf, text="Evacuate LLM from VRAM Before Synthesis (Recommended for 6GB GPUs)",
                             variable=vars_dict["media_gen_evacuate_var"], bg=THEME["bg_color"],
                             fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
    cb_evac.pack(anchor="w", pady=(2, 0))
    ToolTip(cb_evac, "Automatically flushes active LLM weights before running heavy image/video synthesis to avoid shared VRAM spill.", app=app)

    # --- Section 2c: Quick Settings Popup Configuration ---
    qs_lf = tk.LabelFrame(frame, text="⚡ Quick Settings Popup", bg=THEME["bg_color"],
                          fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    qs_lf.pack(fill=tk.X, pady=(8, 4))

    default_qs = ["reasoning_strength", "response_length", "kv_cache", "headroom", "halt_behavior", "autonomy_research"]
    active_qs = app.config.get("quick_settings_items", default_qs)
    if not isinstance(active_qs, list) or not active_qs:
        active_qs = list(default_qs)
    qs_specs = [
        ("qs_reasoning_var", "reasoning_strength", "Reasoning Strength"),
        ("qs_length_var", "response_length", "Response Length"),
        ("qs_kv_var", "kv_cache", "KV Cache Format"),
        ("qs_headroom_var", "headroom", "Response Headroom"),
        ("qs_halt_var", "halt_behavior", "Halt Behavior"),
        ("qs_autonomy_var", "autonomy_research", "Autonomy & Research"),
        ("qs_tool_guard_var", "tool_output_guard", "Tool Output Guard"),
        ("qs_history_var", "history_mode", "History Mode"),
        ("qs_media_var", "media_gen_mode", "Media Gen Mode"),
    ]
    qs_grid = tk.Frame(qs_lf, bg=THEME["bg_color"])
    qs_grid.pack(fill=tk.X, pady=2)
    for idx, (vkey, item_id, label_txt) in enumerate(qs_specs):
        if vkey not in vars_dict:
            vars_dict[vkey] = tk.BooleanVar(value=(item_id in active_qs))
        cb_qs = tk.Checkbutton(
            qs_grid, text=label_txt, variable=vars_dict[vkey],
            bg=THEME["bg_color"], fg=THEME["fg_color"],
            selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"]
        )
        cb_qs.grid(row=idx // 3, column=idx % 3, sticky="w", padx=(0, 12), pady=1)
        ToolTip(cb_qs, f"Show {label_txt} in the top-bar Quick Settings popup.", app=app)

    # --- Section 3: Status Bar & Loading Area ---
    sb_lf = tk.LabelFrame(frame, text="⏳ Loading Bar & Status Area", bg=THEME["bg_color"],
                          fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    sb_lf.pack(fill=tk.X, pady=(10, 6))

    lbl_sb_mode = tk.Label(sb_lf, text="Display Options:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"])
    lbl_sb_mode.pack(anchor="w", pady=(0, 2))
    STATUS_MODES = [
        ("hybrid", "Hybrid / Smart Feature (State-Aware with Finish t/s)"),
        ("tasks", "Active Generation Tasks (Prefill, Reasoning, Streaming)"),
        ("percentage", "Percentage Gauge (Load % & TTFT / Estimated Duration)"),
        ("animation", "Selectable Animation (Custom Canvas Animation)"),
        ("prayer", "Serenity Prayer (Smooth Line Fading Transition)")
    ]
    _sb_tips = {
        "hybrid": "State-aware bar showing active generation progress and final tokens/sec on completion.",
        "tasks": "Show live phase labels (Prefill, Reasoning, Streaming) during generation.",
        "percentage": "Show model load / generation completion percentage, TTFT, and ETA.",
        "animation": "Display the selected canvas animation (spinner, pulse, or orbit) while busy.",
        "prayer": "Cycle smooth fading lines of the Serenity Prayer during generation.",
    }
    for val, lbl in STATUS_MODES:
        rb = tk.Radiobutton(sb_lf, text=lbl, variable=vars_dict["status_mode_var"], value=val,
                            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
        rb.pack(anchor="w", pady=1)
        ToolTip(rb, _sb_tips[val], app=app)

    r_anim = tk.Frame(sb_lf, bg=THEME["bg_color"])
    r_anim.pack(fill=tk.X, pady=(4, 2))
    tk.Label(r_anim, text="Animation Style:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    anim_combo = ttk.Combobox(r_anim, textvariable=vars_dict["anim_style_var"], values=["spinner", "pulse", "orbit"], state="readonly", width=12)
    anim_combo.pack(side=tk.LEFT)
    ToolTip(anim_combo, "Choose between spinner, pulse, or orbit canvas animation.", app=app)

    cb_dmn_idle = tk.Checkbutton(sb_lf, text="Swaps to DMN timer showing idle time", variable=vars_dict["sb_dmn_var"],
                                 bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
    cb_dmn_idle.pack(anchor="w", pady=1)
    ToolTip(cb_dmn_idle, "Displays DMN idle timer countdown when resting.", app=app)

    cb_fallback = tk.Checkbutton(sb_lf, text="Defaults back to active level & KV quant/ctx info", variable=vars_dict["sb_fallback_var"],
                                 bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"])
    cb_fallback.pack(anchor="w", pady=1)
    ToolTip(cb_fallback, "Shows persona level and hardware KV cache status when idle.", app=app)

    r_linger = tk.Frame(sb_lf, bg=THEME["bg_color"])
    r_linger.pack(fill=tk.X, pady=(4, 2))
    tk.Label(r_linger, text="Status Linger Time (sec):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    linger_scale = tk.Scale(r_linger, from_=1.0, to=15.0, resolution=0.5, orient=tk.HORIZONTAL, variable=vars_dict["sb_linger_var"],
                            bg=THEME["bg_color"], fg=THEME["fg_color"], highlightthickness=0,
                            length=max(160, int(200 * scale_ratio)),
                            width=max(12, int(15 * scale_ratio)),
                            sliderlength=max(18, int(24 * scale_ratio)))
    linger_scale.pack(side=tk.LEFT, padx=4)
    ToolTip(linger_scale, "Duration (seconds) completion stats linger on the status bar before transitioning to idle.", app=app)

    return frame


def build_users_tab(parent, app, win, vars_dict):
    """
    Builds Tab 5: Security, Access & Limits.
    Two-column grid:
    - Left column: Active User switcher/creator/logout, Tool Call Access Tier (0-5),
      Secure Vault, Terminal Command Governance, and Inter-Serenity P2P.
    - Right column: Budget & Limits, Subagent Token Limits (L1-L6, warns at 85%/95%,
      never truncates), and Tool Call Exposure (with Master Toggle).
    """
    outer = tk.Frame(parent, bg=THEME["bg_color"])
    outer.grid_columnconfigure(0, weight=3, minsize=460)
    outer.grid_columnconfigure(1, weight=1, minsize=270)
    outer.grid_rowconfigure(0, weight=1)
    frame = tk.Frame(outer, bg=THEME["bg_color"], padx=10, pady=8)
    frame.grid(row=0, column=0, sticky="nsew")
    right_col = tk.Frame(outer, bg=THEME["bg_color"], padx=8, pady=8)
    right_col.grid(row=0, column=1, sticky="nwe")

    # 1. Active User & Logout
    u_row = tk.Frame(frame, bg=THEME["bg_color"])
    u_row.pack(fill=tk.X, pady=4)
    tk.Label(u_row, text="Active Username:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 6))
    user_combo = ttk.Combobox(u_row, textvariable=vars_dict["username_var"], values=vars_dict["user_profiles_list"], width=16)
    user_combo.pack(side=tk.LEFT, padx=(0, 8))
    vars_dict["user_combo"] = user_combo

    def _apply_switch():
        target = vars_dict["username_var"].get().strip()
        if not target: return
        if hasattr(app, "switch_user"):
            res = app.switch_user(target)
            if res is False:
                vars_dict["username_var"].set(app.get_active_username() if hasattr(app, 'get_active_username') else "Default")
                return
            user_combo['values'] = app.list_user_profiles() if hasattr(app, 'list_user_profiles') else ["Default"]
            if "user_pref_name_var" in vars_dict:
                vars_dict["user_pref_name_var"].set(app.config.get("user_preferred_name", ""))
            if "user_addr_style_var" in vars_dict:
                vars_dict["user_addr_style_var"].set(app.config.get("user_address_style", "Direct / Plain"))
            if "theme_display_var" in vars_dict:
                curr_th = app.config.get("theme", "apex")
                vars_dict["theme_display_var"].set(vars_dict.get("THEME_REV_MAP", {}).get(curr_th, curr_th))
            if "dark_mode_var" in vars_dict:
                vars_dict["dark_mode_var"].set(app.config.get("dark_mode", False))
            messagebox.showinfo("User Profile", f"Active user profile set to '{target}'.", parent=win)

    def _open_create_profile_wizard():
        scale_ratio = getattr(app, "scale_factor", 1.0)
        if scale_ratio <= 0.1:
            scale_ratio = 1.0
        wiz = tk.Toplevel(win)
        wiz.title("Create Profile Wizard")
        wiz.geometry(f"{max(440, int(460 * scale_ratio))}x{max(260, int(300 * scale_ratio))}")
        wiz.config(bg=THEME["bg_color"])
        wiz.transient(win)
        wiz.grab_set()

        if hasattr(app, "icon_path") and app.icon_path:
            try: wiz.iconbitmap(app.icon_path)
            except Exception: pass

        is_lock_enabled = hasattr(app, 'vault_manager') and app.vault_manager and app.vault_manager.is_lock_enabled()
        is_locked = is_lock_enabled and app.vault_manager.is_locked()

        # Header
        h_frame = tk.Frame(wiz, bg=THEME["bg_color"])
        h_frame.pack(fill=tk.X, padx=16, pady=(12, 6))
        tk.Label(h_frame, text="👤 Create Protected Profile", bg=THEME["bg_color"],
                 fg=THEME.get("electric_blue", "#00ffcc"), font=app.fonts["bold"]).pack(anchor="w")
        tk.Label(h_frame, text="Enter username and master password to create and protect this profile.",
                 bg=THEME["bg_color"], fg=THEME.get("text_dim", "#888888"), font=app.fonts["ui_small"]).pack(anchor="w")

        body = tk.Frame(wiz, bg=THEME["bg_color"])
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=6)

        # 1. Profile Username
        row1 = tk.Frame(body, bg=THEME["bg_color"])
        row1.pack(fill=tk.X, pady=4)
        tk.Label(row1, text="Profile Username:", bg=THEME["bg_color"], fg=THEME["fg_color"],
                 font=app.fonts["ui_label"], width=18, anchor="w").pack(side=tk.LEFT)
        init_un = vars_dict.get("username_var", tk.StringVar()).get().strip()
        if init_un in ("Default", "Public"):
            init_un = ""
        wiz_un_var = tk.StringVar(value=init_un)
        wiz_un_ent = tk.Entry(row1, textvariable=wiz_un_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                              insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=22)
        bind_entry_limit(wiz_un_ent, max_len=32)
        wiz_un_ent.pack(side=tk.LEFT, padx=4)
        wiz_un_ent.focus_set()

        # 2. Master Password
        row2 = tk.Frame(body, bg=THEME["bg_color"])
        row2.pack(fill=tk.X, pady=4)
        tk.Label(row2, text="Master Password:", bg=THEME["bg_color"], fg=THEME["fg_color"],
                 font=app.fonts["ui_label"], width=18, anchor="w").pack(side=tk.LEFT)
        wiz_pwd_var = tk.StringVar()
        wiz_pwd_ent = tk.Entry(row2, textvariable=wiz_pwd_var, show="*", bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                               insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=22)
        bind_entry_limit(wiz_pwd_ent, max_len=64)
        wiz_pwd_ent.pack(side=tk.LEFT, padx=4)

        # 3. Confirm Password
        row3 = tk.Frame(body, bg=THEME["bg_color"])
        row3.pack(fill=tk.X, pady=4)
        tk.Label(row3, text="Confirm Password:", bg=THEME["bg_color"], fg=THEME["fg_color"],
                 font=app.fonts["ui_label"], width=18, anchor="w").pack(side=tk.LEFT)
        wiz_conf_var = tk.StringVar()
        wiz_conf_ent = tk.Entry(row3, textvariable=wiz_conf_var, show="*", bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                                insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=22)
        bind_entry_limit(wiz_conf_ent, max_len=64)
        wiz_conf_ent.pack(side=tk.LEFT, padx=4)

        # Buttons (Create & Switch vs Cancel)
        btn_bar = tk.Frame(wiz, bg=THEME["bg_color"])
        btn_bar.pack(fill=tk.X, padx=16, pady=(8, 14))

        def _do_create():
            raw_un = wiz_un_var.get().strip()
            clean_un = "".join(c for c in raw_un if c.isalnum() or c in ("-", "_", " ")).strip()
            if not clean_un:
                messagebox.showerror("Error", "Please enter a valid profile username (letters, numbers, underscores, hyphens).", parent=wiz)
                return

            if clean_un in ("Default", "Public"):
                messagebox.showerror("Reserved Name", f"'{clean_un}' is a reserved system profile name.", parent=wiz)
                return

            existing = app.list_user_profiles() if hasattr(app, "list_user_profiles") else ["Default"]
            is_update = clean_un in existing
            if is_update:
                if not messagebox.askyesno("Profile Exists", f"Profile '{clean_un}' already exists.\nDo you want to switch to it?", parent=wiz):
                    return

            # Password creation / verification (if vault manager is active or password was provided)
            pwd = wiz_pwd_var.get().strip()
            conf = wiz_conf_var.get().strip()
            if (hasattr(app, "vault_manager") and app.vault_manager) or pwd or conf:
                if len(pwd) < 8:
                    messagebox.showerror("Error", "Master password must be at least 8 characters long.", parent=wiz)
                    return
                if pwd != conf:
                    messagebox.showerror("Error", "New password and confirmation do not match.", parent=wiz)
                    return

            # Target user directory & history directory
            if hasattr(app, "dirs") and isinstance(app.dirs, dict) and "Users" in app.dirs:
                u_dir = os.path.join(app.dirs["Users"], clean_un)
            elif hasattr(app, "get_user_dir"):
                u_dir = os.path.join(os.path.dirname(app.get_user_dir()), clean_un)
            else:
                u_dir = None

            if hasattr(app, "dirs") and isinstance(app.dirs, dict) and "History" in app.dirs:
                h_dir = os.path.join(app.dirs["History"], clean_un)
            elif hasattr(app, "get_user_history_dir"):
                h_dir = os.path.join(os.path.dirname(app.get_user_history_dir()), clean_un)
            else:
                h_dir = None

            # Initialize profile vault with this password
            if u_dir and h_dir and hasattr(app, "vault_manager") and app.vault_manager:
                if hasattr(app.vault_manager, "create_profile_vault"):
                    success, msg = app.vault_manager.create_profile_vault(u_dir, h_dir, pwd)
                    if not success:
                        messagebox.showerror("Vault Error", f"Failed to initialize profile vault: {msg}", parent=wiz)
                        return
                elif hasattr(app.vault_manager, "set_password"):
                    success, msg = app.vault_manager.set_password(pwd)
                    if not success:
                        messagebox.showerror("Vault Error", f"Failed to set master password: {msg}", parent=wiz)
                        return
                if "refresh_vault_status" in vars_dict and callable(vars_dict["refresh_vault_status"]):
                    vars_dict["refresh_vault_status"]()

            # Target user directory (resolve path without prematurely creating directory)
            if hasattr(app, "dirs") and isinstance(app.dirs, dict) and "Users" in app.dirs:
                u_dir = os.path.join(app.dirs["Users"], clean_un)
            elif hasattr(app, "get_user_dir"):
                u_dir = os.path.join(os.path.dirname(app.get_user_dir()), clean_un)
            else:
                u_dir = None

            dir_existed_before = os.path.exists(u_dir) if u_dir else False

            # Switch user using skip_lock_prompt=True (already authenticated via password creation/entry above)
            if hasattr(app, "switch_user"):
                try:
                    res = app.switch_user(clean_un, skip_lock_prompt=True)
                except TypeError:
                    res = app.switch_user(clean_un)
                if res is False:
                    if not dir_existed_before:
                        if u_dir and os.path.exists(u_dir):
                            try: shutil.rmtree(u_dir, ignore_errors=True)
                            except Exception: pass
                        if hasattr(app, "dirs") and isinstance(app.dirs, dict) and "History" in app.dirs:
                            h_dir = os.path.join(app.dirs["History"], clean_un)
                            if os.path.exists(h_dir):
                                try: shutil.rmtree(h_dir, ignore_errors=True)
                                except Exception: pass
                    vars_dict["username_var"].set(app.get_active_username() if hasattr(app, 'get_active_username') else "Default")
                    wiz.destroy()
                    return

            # Atomically write profile configuration
            if u_dir:
                try:
                    os.makedirs(u_dir, exist_ok=True)
                    u_cfg_p = os.path.join(u_dir, "config.json")
                    u_cfg_data = {}
                    if os.path.exists(u_cfg_p):
                        try:
                            with open(u_cfg_p, "r", encoding="utf-8") as f:
                                u_cfg_data = json.load(f)
                        except Exception: pass
                    curr_th = app.config.get("theme", "apex") if hasattr(app, "config") and app.config else "apex"
                    curr_dark = bool(app.config.get("dark_mode", False)) if hasattr(app, "config") and app.config else False

                    pref_name = wiz._pref_var.get().strip() if hasattr(wiz, "_pref_var") and wiz._pref_var.get().strip() else u_cfg_data.get("user_preferred_name", "")
                    addr_style = wiz._addr_var.get().strip() if hasattr(wiz, "_addr_var") and wiz._addr_var.get().strip() else u_cfg_data.get("user_address_style", "Direct / Plain")
                    
                    if hasattr(wiz, "_th_var") and wiz._th_var.get():
                        raw_th = wiz._th_var.get()
                        th_val = vars_dict.get("THEME_MAP", {}).get(raw_th, raw_th)
                    else:
                        th_val = curr_th

                    dark_mode_val = bool(wiz._dark_var.get()) if hasattr(wiz, "_dark_var") else curr_dark

                    u_cfg_data["username"] = clean_un
                    u_cfg_data["user_preferred_name"] = pref_name
                    u_cfg_data["user_address_style"] = addr_style
                    u_cfg_data["theme"] = th_val
                    u_cfg_data["dark_mode"] = dark_mode_val

                    with open(u_cfg_p, "w", encoding="utf-8") as f:
                        json.dump(u_cfg_data, f, indent=4)
                    if hasattr(app, "config") and isinstance(app.config, dict):
                        app.config.update(u_cfg_data)
                except Exception as ex:
                    print(f"[USER] Failed to write profile config: {ex}")

            # Update settings controls in main window
            vars_dict["username_var"].set(clean_un)
            if hasattr(app, "list_user_profiles"):
                user_combo['values'] = app.list_user_profiles()
            if "user_pref_name_var" in vars_dict and hasattr(app, "config"):
                vars_dict["user_pref_name_var"].set(app.config.get("user_preferred_name", ""))
            if "user_addr_style_var" in vars_dict and hasattr(app, "config"):
                vars_dict["user_addr_style_var"].set(app.config.get("user_address_style", "Direct / Plain"))
            if "theme_display_var" in vars_dict and hasattr(wiz, "_th_var") and wiz._th_var.get():
                vars_dict["theme_display_var"].set(wiz._th_var.get())
            if "dark_mode_var" in vars_dict and hasattr(wiz, "_dark_var"):
                vars_dict["dark_mode_var"].set(bool(wiz._dark_var.get()))

            title_msg = "Profile Updated" if is_update else "Profile Created"
            body_msg = f"Profile '{clean_un}' updated and activated!" if is_update else f"Profile '{clean_un}' created and activated!"
            messagebox.showinfo(title_msg, body_msg, parent=win)
            wiz.destroy()

        btn_finish = tk.Button(btn_bar, text="Create & Switch", command=_do_create,
                               bg=THEME["button_active_color"], fg=THEME["fg_color"], font=app.fonts["ui_button"], relief=tk.FLAT)
        btn_finish.pack(side=tk.LEFT, padx=4)

        btn_cancel = tk.Button(btn_bar, text="Cancel", command=wiz.destroy,
                               bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_button"], relief=tk.FLAT)
        btn_cancel.pack(side=tk.RIGHT, padx=4)

        wiz._do_create = _do_create
        wiz._un_var = wiz_un_var
        wiz._pwd_var = wiz_pwd_var
        wiz._conf_var = wiz_conf_var
        wiz._conf_pwd_var = wiz_conf_var
        # Backwards compatibility handles for test assertions
        wiz._pref_var = tk.StringVar(value="")
        wiz._addr_var = tk.StringVar(value="Direct / Plain")
        wiz._th_var = tk.StringVar(value="Apex (Default)")
        wiz._dark_var = tk.BooleanVar(value=False)
        return wiz

    vars_dict["_open_create_profile_wizard"] = _open_create_profile_wizard

    def _apply_delete():
        target = vars_dict["username_var"].get().strip()
        if not target:
            return
        if target in ("Default", "Public"):
            messagebox.showwarning("Protected Profile", f"Profile '{target}' is a system profile and cannot be deleted.", parent=win)
            return

        # Verification for locked/admin profiles (check target profile vault state first)
        pwd = None
        target_locked = False
        try:
            if hasattr(app, "dirs") and "Users" in app.dirs:
                u_dir = os.path.join(app.dirs["Users"], target)
                h_dir = os.path.join(app.dirs.get("History", ""), target) if "History" in app.dirs else ""
                u_vault = os.path.join(u_dir, "vault_state.json")
                if os.path.isfile(u_vault):
                    from System.vault_manager import VaultManager
                    target_vm = VaultManager(history_dir=h_dir, state_dir=u_dir)
                    if target_vm.is_lock_enabled():
                        target_locked = True
                        pwd = simpledialog.askstring("Admin Verification", f"Master password required to delete locked profile '{target}'.\nEnter master password:", show="*", parent=win)
                        if not pwd:
                            return
                        if not target_vm.verify_password(pwd):
                            messagebox.showerror("Authentication Failed", "Incorrect master password. Deletion cancelled.", parent=win)
                            return
        except Exception:
            pass

        if not target_locked and hasattr(app, 'vault_manager') and app.vault_manager and app.vault_manager.is_lock_enabled() and app.vault_manager.is_locked():
            pwd = simpledialog.askstring("Admin Verification", f"Admin verification required to delete profile '{target}'.\nEnter master password:", show="*", parent=win)
            if not pwd:
                return
            if not app.vault_manager.unlock(pwd):
                messagebox.showerror("Authentication Failed", "Incorrect master password. Deletion cancelled.", parent=win)
                return

        if not messagebox.askyesno("Confirm Deletion", f"Are you sure you want to permanently delete profile '{target}'?\n\nThis will remove all associated settings and chat histories. This action cannot be undone.", parent=win):
            return

        if hasattr(app, "delete_user_profile"):
            success, msg = app.delete_user_profile(target, password=pwd)
        else:
            success = False
            deleted_any = False
            if hasattr(app, "dirs") and "Users" in app.dirs:
                u_p = os.path.join(app.dirs["Users"], target)
                if os.path.exists(u_p):
                    shutil.rmtree(u_p, ignore_errors=True)
                    deleted_any = True
            if hasattr(app, "dirs") and "History" in app.dirs:
                h_p = os.path.join(app.dirs["History"], target)
                if os.path.exists(h_p):
                    shutil.rmtree(h_p, ignore_errors=True)
                    deleted_any = True
            if deleted_any:
                success = True
                msg = f"Profile '{target}' deleted successfully."
            else:
                msg = f"Profile '{target}' does not exist on disk."

        if success:
            active_un = app.get_active_username() if hasattr(app, "get_active_username") else "Default"
            vars_dict["username_var"].set(active_un)
            if hasattr(app, "list_user_profiles"):
                user_combo['values'] = app.list_user_profiles()
            if "user_pref_name_var" in vars_dict and hasattr(app, "config"):
                vars_dict["user_pref_name_var"].set(app.config.get("user_preferred_name", ""))
            if "user_addr_style_var" in vars_dict and hasattr(app, "config"):
                vars_dict["user_addr_style_var"].set(app.config.get("user_address_style", "Direct / Plain"))
            if "theme_display_var" in vars_dict and hasattr(app, "config"):
                curr_th = app.config.get("theme", "apex")
                vars_dict["theme_display_var"].set(vars_dict.get("THEME_REV_MAP", {}).get(curr_th, curr_th))
            if "dark_mode_var" in vars_dict and hasattr(app, "config"):
                vars_dict["dark_mode_var"].set(app.config.get("dark_mode", False))
            messagebox.showinfo("Profile Deleted", msg, parent=win)
        else:
            messagebox.showerror("Deletion Failed", msg, parent=win)

    def _apply_logout():
        if hasattr(app, 'vault_manager') and app.vault_manager and app.vault_manager.is_lock_enabled():
            app.vault_manager.lock()
        if hasattr(app, 'switch_user'):
            app.switch_user("Default")
        vars_dict["username_var"].set("Default")
        user_combo['values'] = app.list_user_profiles() if hasattr(app, 'list_user_profiles') else ["Default"]
        if "refresh_vault_status" in vars_dict:
            vars_dict["refresh_vault_status"]()
        messagebox.showinfo("Logged Out", "Logged out. Switched to 'Default' profile.", parent=win)

    btn_switch = tk.Button(u_row, text="Switch Profile", command=_apply_switch,
                           bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_button"], relief=tk.FLAT)
    btn_switch.pack(side=tk.LEFT, padx=4)
    ToolTip(btn_switch, "Switch to selected user profile.", app=app)
    vars_dict["btn_switch_profile"] = btn_switch

    btn_create = tk.Button(u_row, text="Create Profile", command=_open_create_profile_wizard,
                           bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=app.fonts["ui_button"], relief=tk.FLAT)
    btn_create.pack(side=tk.LEFT, padx=4)
    ToolTip(btn_create, "Launch setup wizard to create and configure a new user profile.", app=app)
    vars_dict["btn_create_profile"] = btn_create

    btn_delete = tk.Button(u_row, text="Delete Profile", command=_apply_delete,
                           bg=THEME["button_bg_color"], fg="#ff6666", font=app.fonts["ui_button"], relief=tk.FLAT)
    btn_delete.pack(side=tk.LEFT, padx=4)
    ToolTip(btn_delete, "Permanently delete selected user profile (Admin / Locked profiles).", app=app)
    vars_dict["btn_delete_profile"] = btn_delete

    btn_logout = tk.Button(u_row, text="Logout", command=_apply_logout,
                           bg=THEME["button_bg_color"], fg="#ff4444", font=app.fonts["ui_button"], relief=tk.FLAT)
    btn_logout.pack(side=tk.LEFT, padx=6)
    ToolTip(btn_logout, "Log out of current profile and safely return to Default.", app=app)
    vars_dict["btn_logout"] = btn_logout

    # 3. Default / Public Toggles
    vis_row = tk.Frame(frame, bg=THEME["bg_color"])
    vis_row.pack(fill=tk.X, pady=4)
    is_logged_in = (app.get_active_username() not in ("Default", "Public")) if hasattr(app, 'get_active_username') else False

    def _on_toggle_vis():
        app.config["show_default_profile"] = vars_dict["show_def_var"].get()
        app.config["show_public_profile"] = vars_dict["show_pub_var"].get()
        app.save_config()
        if hasattr(app, 'list_user_profiles'):
            user_combo['values'] = app.list_user_profiles()

    cb_def = tk.Checkbutton(vis_row, text="Show 'Default' in Profiles", variable=vars_dict["show_def_var"],
                            command=_on_toggle_vis, bg=THEME["bg_color"], fg=THEME["fg_color"],
                            selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"],
                            state="normal" if is_logged_in else "disabled")
    cb_def.pack(side=tk.LEFT, padx=(0, 12))

    cb_pub = tk.Checkbutton(vis_row, text="Show 'Public' in Profiles", variable=vars_dict["show_pub_var"],
                            command=_on_toggle_vis, bg=THEME["bg_color"], fg=THEME["fg_color"],
                            selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"],
                            state="normal" if is_logged_in else "disabled")
    cb_pub.pack(side=tk.LEFT)

    # 4. Preferred Name & Addressing Style
    id_row = tk.Frame(frame, bg=THEME["bg_color"])
    id_row.pack(fill=tk.X, pady=4)
    tk.Label(id_row, text="Preferred Name / Call Sign:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    name_ent = tk.Entry(id_row, textvariable=vars_dict["user_pref_name_var"], bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                        insertbackground=THEME.get("electric_blue", THEME["fg_color"]), width=14)
    bind_entry_limit(name_ent, max_len=32)
    name_ent.pack(side=tk.LEFT, padx=(0, 12))

    tk.Label(id_row, text="Addressing Style:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    addr_combo = ttk.Combobox(id_row, textvariable=vars_dict["user_addr_style_var"],
                              values=["Direct / Plain", "Warm / Familiar", "Formal / Respectful", "Silent / Unnamed"],
                              state="readonly", width=18)
    addr_combo.pack(side=tk.LEFT)

    # 5. Secure Vault Section Below
    vault_lf = tk.LabelFrame(frame, text="🔐 Secure Vault Encryption Panel (Argon2id + AES-256-GCM)", bg=THEME["bg_color"],
                             fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    vault_lf.pack(fill=tk.X, pady=(12, 6))

    v_status_lbl = tk.Label(vault_lf, text="", bg=THEME["bg_color"], font=app.fonts["ui_button"])
    v_status_lbl.pack(anchor="w", pady=(0, 4))

    def _refresh_vault():
        if hasattr(app, 'vault_manager') and app.vault_manager and app.vault_manager.is_lock_enabled():
            if app.vault_manager.is_locked():
                v_status_lbl.config(text="● LOCKED (Argon2id + AES-256-GCM)", fg="#ff4444")
            else:
                v_status_lbl.config(text="● ACTIVE (Argon2id + AES-256-GCM Unlocked)", fg="#00ff88")
        else:
            v_status_lbl.config(text="○ DISABLED (Plaintext)", fg="#888888")

    vars_dict["refresh_vault_status"] = _refresh_vault
    _refresh_vault()

    v_btn_row = tk.Frame(vault_lf, bg=THEME["bg_color"])
    v_btn_row.pack(fill=tk.X, pady=4)

    def _set_pwd():
        if hasattr(vars_dict.get("_open_set_password_modal"), "__call__"):
            vars_dict["_open_set_password_modal"]()

    def _encrypt_vault():
        if hasattr(vars_dict.get("_open_encrypt_vault_modal"), "__call__"):
            vars_dict["_open_encrypt_vault_modal"]()

    def _disable_pwd():
        if hasattr(vars_dict.get("_open_disable_vault_modal"), "__call__"):
            vars_dict["_open_disable_vault_modal"]()

    tk.Button(v_btn_row, text="Set / Change Master Password", command=_set_pwd,
              bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=app.fonts["ui_button"]).pack(side=tk.LEFT, padx=4)
    tk.Button(v_btn_row, text="Encrypt Vault", command=_encrypt_vault,
              bg=THEME["widget_bg_color"], fg=THEME.get("electric_blue", "#00bfff"), font=app.fonts["ui_button"]).pack(side=tk.LEFT, padx=4)
    tk.Button(v_btn_row, text="Disable Encryption / Decrypt", command=_disable_pwd,
              bg=THEME["widget_bg_color"], fg="#ff8888", font=app.fonts["ui_button"]).pack(side=tk.LEFT, padx=4)

    # Inactivity Timer Presets
    timer_row = tk.Frame(vault_lf, bg=THEME["bg_color"])
    timer_row.pack(fill=tk.X, pady=4)
    tk.Label(timer_row, text="Auto-Lock Inactivity:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    for p_sec, p_lbl in [(0, "Off"), (15, "15s"), (30, "30s"), (45, "45s"), (300, "5m"), (900, "15m"), (1800, "30m")]:
        btn = tk.Button(timer_row, text=p_lbl, command=lambda s=p_sec: vars_dict["auto_lock_var"].set(str(s)),
                        bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], padx=3, pady=0)
        btn.pack(side=tk.LEFT, padx=2)

    # 6. Terminal Command Governance Lists (LES009 Step 5)
    gov_lf = tk.LabelFrame(frame, text="🛡️ Terminal Command Governance (Allowlist / Denylist)", bg=THEME["bg_color"],
                           fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6)
    gov_lf.pack(fill=tk.X, pady=(12, 6))

    tk.Label(gov_lf, text="Patterns are matched against terminal commands. Denylist blocks first; allowlist auto-approves (unless high-risk). Level 5 bypasses both.",
             bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], justify="left", wraplength=640).pack(anchor="w", pady=(0, 6))

    lists_row = tk.Frame(gov_lf, bg=THEME["bg_color"])
    lists_row.pack(fill=tk.X, pady=2)

    def _make_gov_panel(parent, title, color):
        lf = tk.LabelFrame(parent, text=title, bg=THEME["bg_color"], fg=color, font=app.fonts["ui_label"], padx=4, pady=4)
        box = tk.Listbox(lf, height=6, width=40, bg=THEME["widget_bg_color"], fg=color,
                         selectbackground=THEME.get("electric_blue", "#00bfff"), selectforeground=THEME["bg_color"],
                         relief="flat", font=app.fonts["ui_small"], exportselection=False)
        box.pack(fill=tk.BOTH, expand=True)
        ent_row = tk.Frame(lf, bg=THEME["bg_color"])
        ent_row.pack(fill=tk.X, pady=(4, 0))
        ent = tk.Entry(ent_row, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                       insertbackground=THEME.get("electric_blue", THEME["fg_color"]), font=app.fonts["ui_small"])
        ent.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        return lf, box, ent

    allow_lf, allow_box, allow_ent = _make_gov_panel(lists_row, "✅ Allowlist (Auto-approve)", "#00ff88")
    allow_lf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
    deny_lf, deny_box, deny_ent = _make_gov_panel(lists_row, "⛔ Denylist (Hard Block)", "#ff5555")
    deny_lf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _refresh_gov():
        cfg = app.config if isinstance(getattr(app, "config", None), dict) else {}
        allow_box.delete(0, "end")
        for s in (cfg.get("tool_command_allowlist") or []):
            allow_box.insert("end", str(s))
        deny_box.delete(0, "end")
        for s in (cfg.get("tool_command_denylist") or []):
            deny_box.insert("end", str(s))

    def _make_gov_add_del(box, ent, cfg_key, add_color, del_color):
        def _add(_e=None):
            val = ent.get().strip()
            if not val:
                return
            if not isinstance(getattr(app, "config", None), dict):
                app.config = {}
            cur = [str(s) for s in (app.config.get(cfg_key) or [])]
            if val not in cur:
                cur.append(val)
                app.config[cfg_key] = cur
                if hasattr(app, "save_config"):
                    app.save_config()
            ent.delete(0, "end")
            _refresh_gov()

        def _del():
            sel = box.curselection()
            if not sel:
                return
            if not isinstance(getattr(app, "config", None), dict):
                app.config = {}
            cur = [str(s) for s in (app.config.get(cfg_key) or [])]
            idx = sel[0]
            if 0 <= idx < len(cur):
                cur.pop(idx)
                app.config[cfg_key] = cur
                if hasattr(app, "save_config"):
                    app.save_config()
            _refresh_gov()

        ent.bind("<Return>", _add)
        tk.Button(ent.master, text="Add", command=_add, bg=THEME["widget_bg_color"], fg=add_color,
                  font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(ent.master, text="Del", command=_del, bg=THEME["widget_bg_color"], fg=del_color,
                  font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT)

    _make_gov_add_del(allow_box, allow_ent, "tool_command_allowlist", "#00ff88", "#888888")
    _make_gov_add_del(deny_box, deny_ent, "tool_command_denylist", "#ff5555", "#888888")
    _refresh_gov()

    # 7. Tool Call Access Tier (0-5) (moved from Tab 3)
    try:
        from System.autonomy_ui_wiring import inject_access_tier_controls
        inject_access_tier_controls(frame, app, vars_dict, bind_radio_contrast_fn=bind_radio_contrast)
    except Exception as _tier_err:
        print(f"[SETTINGS] Access tier wiring skipped: {_tier_err}")

    try:
        from System.serenity_p2p_ui_wiring import inject_users_tab_p2p_controls
        inject_users_tab_p2p_controls(frame, app, win, vars_dict, vault_lf=vault_lf, bind_radio_contrast_fn=bind_radio_contrast)
    except Exception as _p2p_err:
        print(f"[SETTINGS] P2P Users tab hook notice: {_p2p_err}")

    # --- Right column: Budget & Limits + Subagent Token Limits + Master Tool Exposure ---
    cfg0 = getattr(app, "config", {}) or {}
    try:
        from System.budget_limits import (
            DEFAULT_LIMITS as _BL_DEFAULTS,
            SERENITYDEV_TOOLS as _SD_TOOLS,
            load_subagent_token_caps as _load_sub_caps,
        )
    except Exception:
        try:
            from budget_limits import (
                DEFAULT_LIMITS as _BL_DEFAULTS,
                SERENITYDEV_TOOLS as _SD_TOOLS,
                load_subagent_token_caps as _load_sub_caps,
            )
        except Exception:
            _BL_DEFAULTS = {"max_tokens_per_step": 16384, "max_tokens_per_cycle": 131072, "max_session_tokens": 5000000, "tool_output_token_cap": 32768, "compact_trigger_pct": 97}
            _SD_TOOLS = ("delegate_to_serenitydev", "control_serenitydev")
            _load_sub_caps = lambda _c: {"per_level": {"1": 16384, "2": 16384, "3": 16384, "4": 16384, "5": 32768, "6": 32768}}

    def _rc_header(txt):
        lbl = tk.Label(right_col, text=txt, bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
        lbl.pack(anchor="w", pady=(4, 4))
        return lbl

    def _budget_commit(_e=None):
        try:
            from System.budget_limits import save_budget_vars as _sbv
            _sbv(app, vars_dict, writeback=True)
        except Exception:
            pass
        try:
            if hasattr(app, "save_config"):
                app.save_config()
        except Exception:
            pass

    # 1) Budget & Limits boxes
    _rc_header("Budget & Limits")
    for var_key, label_txt, cfg_key in (
        ("budget_step_var", "Step Max (tok):", "max_tokens_per_step"),
        ("budget_cycle_var", "Cycle Cap (tok):", "max_tokens_per_cycle"),
        ("budget_session_var", "Session Cap (tok):", "max_session_tokens"),
        ("budget_tool_var", "Tool Cap (tok):", "tool_output_token_cap"),
        ("compact_trigger_var", "Compact Trigger (%):", "compact_trigger_pct"),
    ):
        row = tk.Frame(right_col, bg=THEME["bg_color"])
        row.pack(anchor="w", pady=1)
        tk.Label(row, text=label_txt, bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], width=18, anchor="w").pack(side=tk.LEFT)
        var = vars_dict.setdefault(var_key, tk.StringVar(value=str(cfg0.get(cfg_key, _BL_DEFAULTS.get(cfg_key, 0)))))
        ent = tk.Entry(row, textvariable=var, width=10, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], insertbackground=THEME["fg_color"], font=app.fonts["ui_small"])
        ent.pack(side=tk.LEFT)
        ToolTip(ent, f"{label_txt} -> config['{cfg_key}']. Generous sanity caps apply.", app=app)
        ent.bind("<FocusOut>", _budget_commit)
        ent.bind("<Return>", _budget_commit)

    # Tool Output Guard (60/40 head+tail by lines + temp-file spill)
    try:
        from System.budget_limits import load_tool_output_guard as _load_tog
        _tog0 = _load_tog(cfg0)
    except Exception:
        _tog0 = {"enabled": True, "max_lines_per_call": 2000, "spill_to_temp_file": True}

    tg_row = tk.Frame(right_col, bg=THEME["bg_color"])
    tg_row.pack(anchor="w", pady=1)
    tk.Label(tg_row, text="Guard Cap (lines):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], width=18, anchor="w").pack(side=tk.LEFT)
    tg_lines_var = vars_dict.setdefault("tool_guard_max_lines_var", tk.StringVar(value=str(_tog0.get("max_lines_per_call", 2000))))
    tg_ent = tk.Entry(tg_row, textvariable=tg_lines_var, width=10, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], insertbackground=THEME["fg_color"], font=app.fonts["ui_small"])
    tg_ent.pack(side=tk.LEFT)
    ToolTip(tg_ent, "Max lines per tool call before 60/40 line-boundary truncation (never truncates by characters).", app=app)
    tg_ent.bind("<FocusOut>", _budget_commit)
    tg_ent.bind("<Return>", _budget_commit)

    tg_chk_row = tk.Frame(right_col, bg=THEME["bg_color"])
    tg_chk_row.pack(anchor="w", pady=1)
    tg_en_var = vars_dict.setdefault("tool_guard_enabled_var", tk.BooleanVar(value=bool(_tog0.get("enabled", True))))
    tg_spill_var = vars_dict.setdefault("tool_guard_spill_var", tk.BooleanVar(value=bool(_tog0.get("spill_to_temp_file", True))))
    tg_en_cb = tk.Checkbutton(
        tg_chk_row, text="Output Guard", variable=tg_en_var, command=_budget_commit,
        bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"],
        activebackground=THEME["bg_color"], activeforeground=THEME["fg_color"], font=app.fonts["ui_small"],
    )
    tg_en_cb.pack(side=tk.LEFT, padx=(0, 6))
    ToolTip(tg_en_cb, "Clamp oversized non-subagent tool outputs (60/40 head+tail) before [CTX AUTO-SCALE].", app=app)
    tg_spill_cb = tk.Checkbutton(
        tg_chk_row, text="Spill to Temp", variable=tg_spill_var, command=_budget_commit,
        bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"],
        activebackground=THEME["bg_color"], activeforeground=THEME["fg_color"], font=app.fonts["ui_small"],
    )
    tg_spill_cb.pack(side=tk.LEFT)
    ToolTip(tg_spill_cb, "Write full raw output to a temp file when truncated so targeted searches can inspect it.", app=app)

    # 2) Subagent Token Limits (L1-L6; warns at 85% & 95%, output never truncated)
    _rc_header("Subagent Token Limits (tok)")
    tk.Label(
        right_col,
        text="Warns at 85% & 95% — subagent output is never truncated.",
        bg=THEME["bg_color"],
        fg=THEME.get("muted_fg", "#888888"),
        font=app.fonts["ui_small"],
        anchor="w",
        justify=tk.LEFT,
        wraplength=250,
    ).pack(anchor="w", pady=(0, 3))

    _sub_caps0 = (_load_sub_caps(cfg0) or {}).get("per_level", {})
    sub_cap_vars = vars_dict.setdefault("subagent_cap_vars", {})
    sub_grid = tk.Frame(right_col, bg=THEME["bg_color"])
    sub_grid.pack(anchor="w", fill=tk.X, pady=(0, 4))
    for idx, (lvl_k, lvl_lbl) in enumerate((
        ("1", "L1 (Fast):"), ("2", "L2 (Search):"),
        ("3", "L3 (Low):"), ("4", "L4 (Med):"),
        ("5", "L5 (High):"), ("6", "L6 (Prime):"),
    )):
        r_i, c_i = divmod(idx, 2)
        cell = tk.Frame(sub_grid, bg=THEME["bg_color"])
        cell.grid(row=r_i, column=c_i, sticky="w", padx=(0, 6), pady=1)
        tk.Label(cell, text=lvl_lbl, bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"], width=10, anchor="w").pack(side=tk.LEFT)
        svar = sub_cap_vars.setdefault(lvl_k, tk.StringVar(value=str(_sub_caps0.get(lvl_k, 16384 if int(lvl_k) <= 4 else 32768))))
        sent = tk.Entry(cell, textvariable=svar, width=8, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], insertbackground=THEME["fg_color"], font=app.fonts["ui_small"])
        sent.pack(side=tk.LEFT)
        ToolTip(sent, f"Subagent Level {lvl_k} token threshold (warns at 85% & 95%, continues seamlessly to completion).", app=app)
        sent.bind("<FocusOut>", _budget_commit)
        sent.bind("<Return>", _budget_commit)

    # HUD metric selector
    hud_box = tk.Frame(right_col, bg=THEME["bg_color"])
    hud_box.pack(anchor="w", fill=tk.X, pady=(4, 2))
    tk.Label(hud_box, text="HUD Readout (pick 2-3):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(anchor="w")
    hud_checks = tk.Frame(hud_box, bg=THEME["bg_color"])
    hud_checks.pack(anchor="w", pady=(2, 0))
    cur_hud = cfg0.get("hud_budget_metrics") or ["session_tok", "ctx_budget", "step_tok"]
    hud_vars = vars_dict.setdefault("hud_budget_metric_vars", {})
    for m_key, m_lbl in (("prefill_pct", "Prefill%"), ("kv_cache_hit_pct", "KV Hit%"), ("session_tok", "Session"), ("step_tok", "Step"), ("ctx_budget", "Ctx")):
        mv = hud_vars.setdefault(m_key, tk.BooleanVar(value=(m_key in cur_hud)))
        cb = tk.Checkbutton(
            hud_checks, text=m_lbl, variable=mv,
            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"],
            activebackground=THEME["bg_color"], activeforeground=THEME["fg_color"],
            font=app.fonts["ui_small"],
        )
        cb.pack(side=tk.LEFT, padx=(0, 3))

    tk.Label(
        right_col,
        text="Live Token / Context readout shown below GPU/CPU stats.",
        bg=THEME["bg_color"],
        fg=THEME.get("muted_fg", "#888888"),
        font=app.fonts["ui_small"],
        anchor="w",
        justify=tk.LEFT,
        wraplength=240,
    ).pack(anchor="w", pady=(4, 6))

    # 3) Tool Call Exposure (Master Toggle + per-tool + SerenityDev)
    _rc_header("Tool Call Exposure")
    master_te_var = vars_dict.setdefault(
        "tool_exposure_enabled_var",
        tk.BooleanVar(value=bool(cfg0.get("tool_exposure_enabled", True))),
    )
    cb_master_te = tk.Checkbutton(
        right_col,
        text="Enable Tool Call Exposure (Master)",
        variable=master_te_var,
        bg=THEME["bg_color"],
        fg=THEME["electric_blue"],
        selectcolor=THEME["widget_bg_color"],
        font=app.fonts["ui_label"],
        anchor="w",
    )
    cb_master_te.pack(anchor="w", pady=(0, 3))
    ToolTip(cb_master_te, "Master toggle for ALL tool call exposure. When OFF, no tools are exposed or executable.", app=app)

    tool_names = []
    try:
        from System.tool_registry import GemmaToolRegistry
        tool_names = [t["function"]["name"] for t in GemmaToolRegistry.DEFAULT_TOOLS]
    except Exception:
        tool_names = []
    disabled0 = set(cfg0.get("disabled_tools", []) or [])
    tool_vars = vars_dict.setdefault("tool_exposure_vars", {})
    tools_box = tk.Frame(right_col, bg=THEME["bg_color"])
    tools_box.pack(anchor="w", pady=(0, 4), fill=tk.X)

    per_tool_cbs = []
    for name in tool_names:
        if name in _SD_TOOLS:
            continue
        var = tool_vars.setdefault(name, tk.BooleanVar(value=(name not in disabled0)))
        cb = tk.Checkbutton(tools_box, text=name, variable=var, bg=THEME["bg_color"],
                            fg=THEME["fg_color"],
                            selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"], anchor="w")
        cb.pack(anchor="w")
        ToolTip(cb, f"Toggle exposure of '{name}' to the orchestrator.", app=app)
        per_tool_cbs.append(cb)

    # SerenityDev exposure toggle (master + nested child checkboxes)
    sd_var = vars_dict.setdefault("serenitydev_exposed_var", tk.BooleanVar(value=bool(cfg0.get("serenitydev_exposed", True))))
    cb_sd = tk.Checkbutton(right_col, text="SerenityDev Exposure (MCP tools)", variable=sd_var,
                           bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
                           font=app.fonts["ui_label"], anchor="w")
    cb_sd.pack(anchor="w", pady=(4, 1))
    ToolTip(cb_sd, "Master switch for SerenityDev MCP tools below (delegate_to_serenitydev & control_serenitydev).", app=app)

    sd_child_box = tk.Frame(right_col, bg=THEME["bg_color"])
    sd_child_box.pack(anchor="w", padx=(16, 0), pady=(0, 4), fill=tk.X)
    sd_child_cbs = []
    for sd_name in [n for n in tool_names if n in _SD_TOOLS]:
        s_var = tool_vars.setdefault(sd_name, tk.BooleanVar(value=(sd_name not in disabled0)))
        s_cb = tk.Checkbutton(
            sd_child_box, text=sd_name, variable=s_var,
            bg=THEME["bg_color"], fg=THEME["electric_blue"],
            selectcolor=THEME["widget_bg_color"], font=app.fonts["ui_small"], anchor="w",
        )
        s_cb.pack(anchor="w")
        ToolTip(s_cb, f"Per-tool exposure for '{sd_name}' (active when SerenityDev Exposure is enabled).", app=app)
        sd_child_cbs.append(s_cb)

    def _sync_sd_children(*_a):
        master_on = bool(master_te_var.get())
        st = "normal" if (master_on and bool(sd_var.get())) else "disabled"
        for c_w in sd_child_cbs:
            try:
                c_w.config(state=st)
            except Exception:
                pass

    def _sync_master_tool_exposure(*_a):
        master_on = bool(master_te_var.get())
        st = "normal" if master_on else "disabled"
        for cb_w in per_tool_cbs:
            try:
                cb_w.config(state=st)
            except Exception:
                pass
        try:
            cb_sd.config(state=st)
        except Exception:
            pass
        _sync_sd_children()

    try:
        sd_var.trace_add("write", _sync_sd_children)
        master_te_var.trace_add("write", _sync_master_tool_exposure)
    except Exception:
        pass
    _sync_master_tool_exposure()

    return outer


def build_personalize_tab(parent, app, win, vars_dict):
    """
    Builds Tab 6: Personalize.
    Top to bottom:
    1. Theme choices with visible color preview swatches up top.
    2. Font Selections below that (UI, Log beside each other).
    3. Texture Style & Intensity below that (beside each other).
    4. Dark Mode toggle below that (renamed simply 'Dark Mode').
    5. Text size and Global Scale, with the rest of the scaling center below.
    """
    frame = tk.Frame(parent, bg=THEME["bg_color"], padx=10, pady=8)

    # 1. Theme Choices with Color Examples Up Top
    lbl_thm = tk.Label(frame, text="Theme Palette & Visual Preview:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_thm.pack(anchor="w", pady=(2, 4))
    ToolTip(lbl_thm, "Select visual color theme palette with live preview.", app=app)

    theme_grid = tk.Frame(frame, bg=THEME["bg_color"])
    theme_grid.pack(fill=tk.X, pady=(0, 8))

    themes_to_show = [
        ("Apex (Default)", "apex"),
        ("Goth", "goth"),
        ("Obsidian Dark", "obsidian_dark"),
        ("Crystal Cavern", "crystal_cavern"),
        ("Yellow Blacket", "yellow_blacket"),
        ("Natural (Earth / Moss)", "natural"),
        ("Matrix (Cyber Green)", "matrix"),
        ("Persona (Level Dynamic)", "persona")
    ]

    for idx, (disp, key) in enumerate(themes_to_show):
        r, c = divmod(idx, 4)
        t_data = THEMES.get(key, THEME)
        card = tk.Frame(theme_grid, bg=t_data.get("widget_bg_color", "#18181c"),
                        highlightthickness=1, highlightbackground=t_data.get("accent_highlight", "#ff8800"), padx=4, pady=4)
        card.grid(row=r, column=c, padx=3, pady=3, sticky="nsew")

        # Color preview chips
        swatch_f = tk.Frame(card, bg=t_data.get("bg_color", "#000000"), width=24, height=14)
        swatch_f.pack(side=tk.LEFT, padx=(0, 4))
        dot = tk.Frame(swatch_f, bg=t_data.get("accent_highlight", "#ff8800"), width=6, height=6)
        dot.place(relx=0.5, rely=0.5, anchor="center")

        rb = tk.Radiobutton(card, text=disp.split(" (")[0], variable=vars_dict["theme_display_var"], value=disp,
                            bg=t_data.get("widget_bg_color", "#18181c"), fg=t_data.get("fg_color", "#ffffff"),
                            selectcolor=t_data.get("button_active_color", "#382e24"), font=app.fonts["ui_small"])
        rb.pack(side=tk.LEFT)
        ToolTip(card, f"Switch palette to {disp}.", app=app)

    # 2. Font Selections Beside Each Other
    lbl_fonts = tk.Label(frame, text="Typography & Font Selection:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_fonts.pack(anchor="w", pady=(6, 2))

    font_row = tk.Frame(frame, bg=THEME["bg_color"])
    font_row.pack(fill=tk.X, pady=(0, 6))
    font_row.grid_columnconfigure(0, weight=1)
    font_row.grid_columnconfigure(1, weight=1)

    if "ui_font_var" not in vars_dict:
        vars_dict["ui_font_var"] = tk.StringVar(value=getattr(app, "config", {}).get("ui_font", "Segoe UI"))
    if "mono_font_var" not in vars_dict:
        vars_dict["mono_font_var"] = tk.StringVar(value=getattr(app, "config", {}).get("mono_font", "Consolas"))
    if "UI_FONT_OPTIONS" not in vars_dict:
        try:
            from serenity_resources import DEFAULT_UI_FONTS
            vars_dict["UI_FONT_OPTIONS"] = list(DEFAULT_UI_FONTS)
        except Exception:
            vars_dict["UI_FONT_OPTIONS"] = ["Segoe UI", "Segoe UI Variable", "Verdana", "Arial", "Modern Antiqua", "Comfortaa"]
    if "MONO_FONT_OPTIONS" not in vars_dict:
        try:
            from serenity_resources import DEFAULT_MONO_FONTS
            vars_dict["MONO_FONT_OPTIONS"] = list(DEFAULT_MONO_FONTS)
        except Exception:
            vars_dict["MONO_FONT_OPTIONS"] = ["Consolas", "Cascadia Mono", "JetBrains Mono", "Courier New", "Palatino Linotype"]

    f_left = tk.Frame(font_row, bg=THEME["bg_color"])
    f_left.grid(row=0, column=0, sticky="w", padx=(0, 10))
    tk.Label(f_left, text="UI Font:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    ui_combo = ttk.Combobox(f_left, textvariable=vars_dict["ui_font_var"], values=vars_dict["UI_FONT_OPTIONS"], state="readonly", width=18)
    ui_combo.pack(side=tk.LEFT)

    f_right = tk.Frame(font_row, bg=THEME["bg_color"])
    f_right.grid(row=0, column=1, sticky="w")
    tk.Label(f_right, text="Code / Log Font:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    mono_combo = ttk.Combobox(f_right, textvariable=vars_dict["mono_font_var"], values=vars_dict["MONO_FONT_OPTIONS"], state="readonly", width=18)
    mono_combo.pack(side=tk.LEFT)

    def _on_font_change(*args):
        u_fam = vars_dict["ui_font_var"].get()
        m_fam = vars_dict["mono_font_var"].get()
        if hasattr(app, "apply_font_family"):
            app.apply_font_family(u_fam, m_fam, persist=True)
    ui_combo.bind("<<ComboboxSelected>>", _on_font_change)
    mono_combo.bind("<<ComboboxSelected>>", _on_font_change)

    # 3. Texture Style & Intensity Beside Each Other
    lbl_tex = tk.Label(frame, text="Texture Finish & Intensity:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_tex.pack(anchor="w", pady=(6, 2))

    tex_row = tk.Frame(frame, bg=THEME["bg_color"])
    tex_row.pack(fill=tk.X, pady=(0, 6))
    tex_row.grid_columnconfigure(0, weight=1)
    tex_row.grid_columnconfigure(1, weight=1)

    t_left = tk.Frame(tex_row, bg=THEME["bg_color"])
    t_left.grid(row=0, column=0, sticky="w", padx=(0, 10))
    tk.Label(t_left, text="Texture Style:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    tex_combo = ttk.Combobox(t_left, textvariable=vars_dict["tex_display_var"], values=list(vars_dict["TEXTURE_MAP"].keys()), state="readonly", width=18)
    tex_combo.pack(side=tk.LEFT)

    t_right = tk.Frame(tex_row, bg=THEME["bg_color"])
    t_right.grid(row=0, column=1, sticky="w")
    tk.Label(t_right, text="Intensity:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    p_scale_ratio = getattr(app, "scale_factor", 1.0)
    if p_scale_ratio <= 0.1:
        p_scale_ratio = 1.0
    tex_scale = tk.Scale(t_right, from_=0, to=100, orient=tk.HORIZONTAL, variable=vars_dict["tex_int_var"],
                         bg=THEME["bg_color"], fg=THEME["fg_color"], highlightthickness=0, resolution=5,
                         length=max(120, int(160 * p_scale_ratio)),
                         width=max(12, int(15 * p_scale_ratio)),
                         sliderlength=max(18, int(24 * p_scale_ratio)))
    tex_scale.pack(side=tk.LEFT)

    # 4. Dark Mode Toggle (Renamed simply 'Dark Mode')
    cb_dark = tk.Checkbutton(frame, text="Dark Mode", variable=vars_dict["dark_mode_var"],
                             bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
                             font=app.fonts["ui_label"])
    cb_dark.pack(anchor="w", pady=(4, 2))
    ToolTip(cb_dark, "Pure OLED blackout (#000000) for maximum neon text contrast and power efficiency.", app=app)

    # Universal Marquee Text Toggle
    if "marquee_text_var" in vars_dict:
        cb_marquee = tk.Checkbutton(frame, text="Universal Marquee Scrolling (Status & Buttons)",
                                    variable=vars_dict["marquee_text_var"],
                                    bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
                                    font=app.fonts["ui_label"])
        cb_marquee.pack(anchor="w", pady=(2, 6))
        ToolTip(cb_marquee, "Smoothly scroll lengthy status messages, model paths, and UI buttons when text exceeds display area.", app=app)

    # 5. Text Size & Global Scale with Scaling Center
    lbl_scale = tk.Label(frame, text="Text Size & Global Scale:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"])
    lbl_scale.pack(anchor="w", pady=(6, 2))

    scale_row = tk.Frame(frame, bg=THEME["bg_color"])
    scale_row.pack(fill=tk.X, pady=(0, 6))
    tk.Label(scale_row, text="Scale Preset:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    scale_combo = ttk.Combobox(scale_row, textvariable=vars_dict["text_scale_display_var"], values=list(vars_dict["SCALE_MAP"].keys()), state="readonly", width=18)
    scale_combo.pack(side=tk.LEFT, padx=(0, 12))

    def _on_scale_select(*args):
        sel = vars_dict["text_scale_display_var"].get()
        if sel in vars_dict["SCALE_MAP"]:
            val = vars_dict["SCALE_MAP"][sel]
            vars_dict["text_scale_val_var"].set(val)
            if hasattr(app, 'apply_text_scale'):
                app.apply_text_scale(val, persist=True)
    scale_combo.bind("<<ComboboxSelected>>", _on_scale_select)

    btn_sc = tk.Button(frame, text="🔍 Open Text size & Scaling Center",
                       command=lambda: getattr(vars_dict.get("open_scaling_center_fn"), "__call__", lambda: None)(),
                       bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"),
                       font=app.fonts["ui_button"], relief=tk.FLAT, padx=6, pady=4)
    btn_sc.pack(anchor="w", pady=(4, 8))
    ToolTip(btn_sc, "Open comprehensive Text size & Scaling Center for fine-tuned per-category font sizing and live preview.", app=app)

    # 6. Custom Border & Text Color Indicators
    try:
        from serenity_resources import DEFAULT_COLOR_OVERRIDES, _is_valid_hex
    except Exception:
        DEFAULT_COLOR_OVERRIDES = {
            "primary": "", "secondary": "", "prompt_border": "", "response_border": "",
            "prompt_text": "", "response_text": "", "log_text": "", "thought_text": "",
            "header_1": "", "header_2": "", "header_3": "",
        }
        _is_valid_hex = lambda v: isinstance(v, str) and v.strip().startswith("#") and len(v.strip()) in (4, 7)

    co_lf = tk.LabelFrame(
        frame, text="🎨 Custom Border & Text Color Indicators (Empty = Inherit Theme / Persona)",
        bg=THEME["bg_color"], fg=THEME["electric_blue"], font=app.fonts["bold"], padx=8, pady=6
    )
    co_lf.pack(fill=tk.X, pady=(4, 8))

    co_labels = [
        ("primary", "Primary Accent"),
        ("secondary", "Secondary Accent"),
        ("prompt_border", "Prompt Border"),
        ("response_border", "Response Border"),
        ("prompt_text", "Prompt Text"),
        ("response_text", "Response Text"),
        ("log_text", "Log Text"),
        ("thought_text", "Thought Text"),
        ("header_1", "Header 1 (H1)"),
        ("header_2", "Header 2 (H2)"),
        ("header_3", "Header 3 (H3)"),
    ]
    co_vars = vars_dict.setdefault("color_override_vars", {})
    existing_co = getattr(app, "config", {}).get("color_overrides", {}) if hasattr(app, "config") else {}
    co_grid = tk.Frame(co_lf, bg=THEME["bg_color"])
    co_grid.pack(fill=tk.X, pady=2)
    co_grid.grid_columnconfigure(0, weight=1)
    co_grid.grid_columnconfigure(1, weight=1)

    for idx, (ckey, clabel) in enumerate(co_labels):
        if ckey not in co_vars:
            co_vars[ckey] = tk.StringVar(value=str(existing_co.get(ckey, "") or ""))
        cvar = co_vars[ckey]
        r, c = divmod(idx, 2)
        cell = tk.Frame(co_grid, bg=THEME["bg_color"])
        cell.grid(row=r, column=c, sticky="ew", padx=(0, 8), pady=2)

        tk.Label(cell, text=f"{clabel}:", width=15, anchor="w", bg=THEME["bg_color"], fg=THEME["fg_color"], font=app.fonts["ui_small"]).pack(side=tk.LEFT)
        init_hex = cvar.get().strip() if _is_valid_hex(cvar.get()) else THEME.get("widget_bg_color", "#222228")
        swatch = tk.Button(cell, text="  ", width=3, bg=init_hex, relief=tk.SOLID, bd=1, cursor="hand2")
        swatch.pack(side=tk.LEFT, padx=(2, 4))

        ent = tk.Entry(cell, textvariable=cvar, width=9, bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                       insertbackground=THEME.get("electric_blue", THEME["fg_color"]), font=app.fonts["ui_small"])
        bind_entry_limit(ent, max_len=8)
        ent.pack(side=tk.LEFT, padx=(0, 2))

        def _sync_swatch(_ev=None, v=cvar, sw=swatch):
            val = v.get().strip()
            sw.config(bg=val if _is_valid_hex(val) else THEME.get("widget_bg_color", "#222228"))

        def _pick_color(v=cvar, sw=swatch, lbl=clabel):
            from tkinter import colorchooser
            cur = v.get().strip()
            _, hx = colorchooser.askcolor(color=cur if _is_valid_hex(cur) else None, title=f"Choose {lbl}", parent=win)
            if hx:
                v.set(hx)
                sw.config(bg=hx)

        def _clear_color(v=cvar, sw=swatch):
            v.set("")
            sw.config(bg=THEME.get("widget_bg_color", "#222228"))

        swatch.config(command=_pick_color)
        cvar.trace_add("write", lambda *_: _sync_swatch())
        tk.Button(cell, text="×", command=_clear_color, bg=THEME["button_bg_color"], fg="#ff8888",
                  font=app.fonts["ui_small"], relief=tk.FLAT, padx=3, pady=0).pack(side=tk.LEFT)

    def _reset_all_colors():
        for v in co_vars.values():
            v.set("")

    tk.Button(co_lf, text="Reset All Color Overrides", command=_reset_all_colors,
              bg=THEME["button_bg_color"], fg="#ff8888", font=app.fonts["ui_small"], relief=tk.FLAT, padx=6, pady=2).pack(anchor="w", pady=(4, 0))

    return frame