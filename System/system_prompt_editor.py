# System/system_prompt_editor.py
"""
Expanded System Prompt Editor & Runtime Resolver for SerenityPC & Environment M.
Supports per-user customization (Users/<username>/level_customizations.json or .encz) across:
- Standalone Personas (Lvls 1-6)
- Orchestrator & Synthesis (Lvl 6)
- Subagents (Lvls 1-6, incl. max_tokens / temperature / enabled)
- Deep Cook Prompts & Phases (base_objective, lvl1-6, phase_analyze..phase_refine)
- Separate Cecilia (Lvl 7) System Prompt Protection Box (strictly OFF by default)
"""

from __future__ import annotations

import copy
import json
import os
import re
import zlib
from typing import Any, Callable, Dict, Optional, Tuple

try:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk
    TK_AVAILABLE = True
except ImportError:
    tk = messagebox = scrolledtext = ttk = None
    TK_AVAILABLE = False

import serenity_resources as sr

try:
    from System.serenity_utils import ToolTip
except ImportError:
    try:
        from serenity_utils import ToolTip
    except ImportError:
        def ToolTip(*args, **kwargs):
            return None

SCHEMA_VERSION = "2.3"
STANDARD_LEVEL_KEYS = ("1", "2", "3", "4", "5", "6")

_RAW_CHANNEL_TAG_RE = re.compile(
    r"(?i)<channel\s*\|?>|<\|?channel\|?>?(?:thought|text|assistant|final|analysis)?|"
    r"</?\|?think\|?>|</?think>|</?\|?thought\|?>|"
    r"<\|/?content_thinking\|?>|<\|/?content_text\|?>|<\|end_message\|>|"
    r"<\|tool_call>|<tool_call\|>|<\|tool_response>|<tool_response\|>|<\|?turn\|?>",
)

PROMPT_CATEGORIES: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "persona": ("Standalone Personas (Lvls 1-6)", ("1", "2", "3", "4", "5", "6")),
    "orchestrator": ("Orchestrator & Synthesis (Lvl 6)", ("lvl6_delegation", "lvl6_synthesis")),
    "subagents": ("Subagents (Lvls 1-6)", ("1", "2", "3", "4", "5", "6")),
    "deep_cook": (
        "Deep Cook Prompts & Phases",
        (
            "base_objective",
            "lvl1", "lvl2", "lvl3", "lvl4", "lvl5", "lvl6",
            "phase_analyze", "phase_thought", "phase_draft", "phase_refine",
        ),
    ),
}

CECILIA_TARGETS: Tuple[str, ...] = (
    "core",
    "shadow_wizard",
    "divine_judgement",
    "synthesis",
    "deep_cook",
)


def sanitize_custom_system_prompt(text: str) -> str:
    """Strips raw thought/tool/turn control tokens so chat templating & thought isolation stay intact."""
    if not text:
        return ""
    return _RAW_CHANNEL_TAG_RE.sub("", str(text)).strip()


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, int(len(text) / 3.6))


def get_core_prompt(category: str, target: str) -> str:
    """Returns the built-in default system prompt from serenity_resources.py."""
    cat = str(category or "").strip().lower()
    tgt = str(target or "").strip()
    if cat == "persona" and tgt.isdigit():
        return str(sr.PERSONA_PROMPTS.get(int(tgt), ""))
    if cat == "orchestrator":
        if tgt == "lvl6_delegation":
            return str(sr.DELEGATION_SYSTEM_PROMPTS.get(6, ""))
        if tgt == "lvl6_synthesis":
            return str(getattr(sr, "LEVEL6_SYNTHESIS_SYSTEM_PROMPT", ""))
    if cat == "subagents" and tgt.isdigit():
        return str(sr.SUBAGENT_SYSTEM_PROMPTS.get(int(tgt), ""))
    if cat == "deep_cook":
        if tgt == "base_objective":
            return str(getattr(sr, "base_objective", ""))
        if tgt.startswith("lvl") and tgt[3:].isdigit():
            return str(sr.DEEP_COOK_SYSTEM_PROMPTS.get(int(tgt[3:]), ""))
        if tgt.startswith("phase_"):
            return str(sr.DEEP_COOK_PHASES.get(tgt[6:], ""))
    if cat == "cecilia":
        if tgt == "core":
            return str(sr.PERSONA_PROMPTS.get(7, ""))
        if tgt in ("shadow_wizard", "divine_judgement"):
            return str((sr.DELEGATION_SYSTEM_PROMPTS.get(7) or {}).get(tgt, ""))
        if tgt == "synthesis":
            return str(getattr(sr, "LEVEL7_SYNTHESIS_SYSTEM_PROMPT", ""))
        if tgt == "deep_cook":
            return str(sr.DEEP_COOK_SYSTEM_PROMPTS.get(7, ""))
    return ""


def _resolve_user_paths(app: Any = None, user_dir: Optional[str] = None) -> Tuple[str, str]:
    if user_dir:
        os.makedirs(user_dir, exist_ok=True)
        return os.path.join(user_dir, "level_customizations.json"), os.path.join(user_dir, "level_customizations.encz")
    username = "Default"
    if app is not None and hasattr(app, "get_active_username"):
        try:
            cand = app.get_active_username()
            if isinstance(cand, str) and cand.strip() and not cand.lstrip().startswith(("<MagicMock", "MagicMock")):
                username = cand.strip()
        except Exception:
            pass
    elif app is not None and isinstance(getattr(app, "config", None), dict):
        cand = app.config.get("username", "Default")
        if isinstance(cand, str) and cand.strip() and not cand.lstrip().startswith(("<MagicMock", "MagicMock")):
            username = cand.strip()
    if app is not None and isinstance(getattr(app, "dirs", None), dict) and "Users" in app.dirs:
        u_dir = os.path.join(app.dirs["Users"], username)
    else:
        base = getattr(app, "script_dir", os.getcwd()) if app is not None else os.getcwd()
        u_dir = os.path.join(base, "Users", username)
    os.makedirs(u_dir, exist_ok=True)
    return os.path.join(u_dir, "level_customizations.json"), os.path.join(u_dir, "level_customizations.encz")


def default_store() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "standard_levels": {},
        "orchestrator_prompts": {},
        "subagent_prompts": {},
        "deep_cook_prompts": {},
        "cecilia_override": {
            "enabled": False,
            "prompt_mode": "append",
            "custom_system_prompt": "",
            "targets": {},
        },
        "research_roles": {},
        "custom_research_presets": {},
    }


def _vault_state(app: Any) -> Tuple[Any, bool, bool]:
    vm = getattr(app, "vault_manager", None) if app is not None else None
    if vm is None or not hasattr(vm, "is_lock_enabled"):
        return None, False, False
    try:
        raw_en = vm.is_lock_enabled()
        if not isinstance(raw_en, bool):
            return None, False, False
        raw_lk = vm.is_locked() if raw_en else False
        if not isinstance(raw_lk, bool):
            return None, False, False
        return vm, raw_en, raw_lk
    except Exception:
        return None, False, False


def load_prompt_store(app: Any = None, user_dir: Optional[str] = None) -> Dict[str, Any]:
    """Loads per-user prompt customizations (refuses encrypted store while Vault is locked)."""
    json_path, enc_path = _resolve_user_paths(app=app, user_dir=user_dir)
    store = default_store()
    vm, enc_on, locked = _vault_state(app)
    if enc_on and locked:
        return store

    raw: Optional[Dict[str, Any]] = None
    if enc_on and os.path.isfile(enc_path):
        try:
            with open(enc_path, "rb") as fp:
                dec = vm.decrypt_data(fp.read())
            try:
                from System.vault_manager import safe_zlib_decompress
            except ImportError:
                from vault_manager import safe_zlib_decompress
            raw = json.loads(safe_zlib_decompress(dec).decode("utf-8"))
        except Exception as exc:
            print(f"[PROMPT_EDITOR] Encrypted load warning: {exc}")
    elif os.path.isfile(json_path):
        try:
            with open(json_path, "r", encoding="utf-8") as fp:
                raw = json.load(fp)
        except Exception as exc:
            print(f"[PROMPT_EDITOR] Load warning: {exc}")

    if isinstance(raw, dict):
        for key in ("standard_levels", "orchestrator_prompts", "subagent_prompts", "deep_cook_prompts", "research_roles", "custom_research_presets"):
            if isinstance(raw.get(key), dict):
                store[key] = copy.deepcopy(raw[key])
        if isinstance(raw.get("cecilia_override"), dict):
            store["cecilia_override"].update(raw["cecilia_override"])
            if not isinstance(store["cecilia_override"].get("targets"), dict):
                store["cecilia_override"]["targets"] = {}
    return store


def save_prompt_store(data: Dict[str, Any], app: Any = None, user_dir: Optional[str] = None) -> str:
    """Atomically saves per-user prompt customizations (encrypted .encz when Vault is enabled)."""
    json_path, enc_path = _resolve_user_paths(app=app, user_dir=user_dir)
    vm, enc_on, locked = _vault_state(app)
    if enc_on and locked:
        raise PermissionError("Vault is locked; unlock before saving prompt customizations.")

    payload = copy.deepcopy(data)
    payload["schema_version"] = SCHEMA_VERSION
    if enc_on:
        raw_bytes = json.dumps(payload, indent=2).encode("utf-8")
        out_bytes = vm.encrypt_data(zlib.compress(raw_bytes))
        tmp = enc_path + f".{os.getpid()}.tmp"
        with open(tmp, "wb") as fp:
            fp.write(out_bytes)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp, enc_path)
        if os.path.isfile(json_path):
            try:
                os.remove(json_path)
            except OSError:
                pass
        return enc_path

    tmp = json_path + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, indent=2)
        fp.flush()
        os.fsync(fp.fileno())
    os.replace(tmp, json_path)
    return json_path


def _apply_entry(base_prompt: str, entry: Any) -> str:
    if not isinstance(entry, dict):
        return base_prompt
    custom = sanitize_custom_system_prompt(str(entry.get("custom_system_prompt", "")))
    if not custom:
        return base_prompt
    if str(entry.get("prompt_mode", "append")).lower() == "replace":
        return custom
    return f"{base_prompt}\n{custom}".strip() if base_prompt else custom


def resolve_prompt(
    category: str,
    target: str,
    base_prompt: str,
    app: Any = None,
    user_dir: Optional[str] = None,
) -> str:
    """Resolves a system prompt with user customizations while guarding Cecilia Lvl 7 & control tags."""
    cat = str(category or "").strip().lower()
    tgt = str(target or "").strip()
    store = load_prompt_store(app=app, user_dir=user_dir)

    if cat == "cecilia":
        cfg = getattr(app, "config", {}) if app is not None else {}
        global_ok = bool(cfg.get("allow_cecilia_prompt_override", False)) if isinstance(cfg, dict) else False
        cec_cfg = store.get("cecilia_override") or {}
        if not (global_ok and bool(cec_cfg.get("enabled", False))):
            return base_prompt
        targets = cec_cfg.get("targets") or {}
        if tgt in targets and isinstance(targets[tgt], dict):
            return _apply_entry(base_prompt, targets[tgt])
        if tgt == "core":
            return _apply_entry(base_prompt, cec_cfg)
        return base_prompt

    bucket_map = {
        "persona": "standard_levels",
        "orchestrator": "orchestrator_prompts",
        "subagents": "subagent_prompts",
        "deep_cook": "deep_cook_prompts",
    }
    bucket = bucket_map.get(cat)
    if not bucket:
        return base_prompt
    return _apply_entry(base_prompt, (store.get(bucket) or {}).get(tgt))


def inject_system_prompt_editor(
    frame: tk.Widget,
    app: Any,
    win: tk.Widget,
    vars_dict: Dict[str, Any],
    bind_radio_contrast_fn: Optional[Callable] = None,
) -> None:
    """Injects the Expanded System Prompt Editor (Lvls 1-6, Orchestrator, Subagents, Deep Cook) + Separate Cecilia Lock."""
    if not TK_AVAILABLE:
        return

    bg = THEME_BG = sr.THEME["bg_color"]
    fg = sr.THEME["fg_color"]
    w_bg = sr.THEME["widget_bg_color"]
    accent = sr.THEME["electric_blue"]
    hl = sr.THEME.get("accent_highlight", "#00ffcc")

    cfg = getattr(app, "config", {}) if app is not None else {}
    if "allow_cecilia_override_var" not in vars_dict:
        vars_dict["allow_cecilia_override_var"] = tk.BooleanVar(
            value=bool(cfg.get("allow_cecilia_prompt_override", False)) if isinstance(cfg, dict) else False
        )

    store = load_prompt_store(app=app)
    _, _, vault_locked = _vault_state(app)

    # --- A. Unified System Prompt Editor (Personas 1-6, Orchestrator, Subagents, Deep Cook) ---
    ed_lf = tk.LabelFrame(
        frame,
        text="📝 System Prompt Editor (Personas, Orchestrator, Subagents & Deep Cook)",
        bg=bg,
        fg=accent,
        font=app.fonts["bold"],
        padx=8,
        pady=6,
    )
    ed_lf.pack(fill=tk.X, pady=(10, 8))

    cat_keys = list(PROMPT_CATEGORIES.keys())
    cat_labels = {k: v[0] for k, v in PROMPT_CATEGORIES.items()}
    cat_rev = {v[0]: k for k, v in PROMPT_CATEGORIES.items()}

    cat_var = tk.StringVar(value=cat_labels["persona"])
    tgt_var = tk.StringVar(value="1")
    mode_var = tk.StringVar(value="append")
    sa_max_tok_var = tk.StringVar(value="1024")
    sa_temp_var = tk.StringVar(value="0.25")
    sa_enabled_var = tk.BooleanVar(value=True)

    r_sel = tk.Frame(ed_lf, bg=bg)
    r_sel.pack(fill=tk.X, pady=(2, 4))
    tk.Label(r_sel, text="Category:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
    cat_cb = ttk.Combobox(r_sel, textvariable=cat_var, values=list(cat_labels.values()), state="readonly", width=30)
    cat_cb.pack(side=tk.LEFT, padx=(0, 8))

    tk.Label(r_sel, text="Target:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
    tgt_cb = ttk.Combobox(r_sel, textvariable=tgt_var, values=list(PROMPT_CATEGORIES["persona"][1]), state="readonly", width=16)
    tgt_cb.pack(side=tk.LEFT, padx=(0, 8))

    pm_rbs = []
    for m_val, m_txt in [("append", "Append to Core"), ("replace", "Replace Core")]:
        rb = tk.Radiobutton(
            r_sel,
            text=m_txt,
            variable=mode_var,
            value=m_val,
            indicatoron=False,
            bg=w_bg,
            fg=fg,
            selectcolor=accent,
            activebackground=accent,
            activeforeground="#000000",
            font=app.fonts["ui_small"],
            padx=5,
        )
        rb.pack(side=tk.LEFT, padx=2)
        pm_rbs.append((rb, m_val))
    if callable(bind_radio_contrast_fn):
        bind_radio_contrast_fn(mode_var, pm_rbs)

    # Subagent-only parameter row (hidden unless category == 'subagents')
    sa_row = tk.Frame(ed_lf, bg=bg)
    tk.Checkbutton(sa_row, text="Subagent Enabled", variable=sa_enabled_var, bg=bg, fg=fg, selectcolor=w_bg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 8))
    tk.Label(sa_row, text="Max Tokens:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 3))
    tk.Entry(sa_row, textvariable=sa_max_tok_var, width=6, bg=w_bg, fg=fg, insertbackground=accent).pack(side=tk.LEFT, padx=(0, 8))
    tk.Label(sa_row, text="Temp:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 3))
    tk.Entry(sa_row, textvariable=sa_temp_var, width=5, bg=w_bg, fg=fg, insertbackground=accent).pack(side=tk.LEFT)

    tok_lbl = tk.Label(ed_lf, text="Estimated Budget: ~0 tok", bg=bg, fg=hl, font=app.fonts["ui_small"])
    tok_lbl.pack(anchor="w")

    core_lbl = tk.Label(ed_lf, text="", bg=bg, fg="#9aa4b2", font=app.fonts["ui_small"], wraplength=760, justify=tk.LEFT)
    core_lbl.pack(anchor="w", pady=(0, 3))

    prompt_txt = scrolledtext.ScrolledText(ed_lf, height=4, wrap=tk.WORD, bg=w_bg, fg=fg, insertbackground=accent, font=app.fonts["ui_small"])
    prompt_txt.pack(fill=tk.X, pady=(2, 4))

    def _cur_cat_key() -> str:
        return cat_rev.get(cat_var.get(), "persona")

    def _bucket_name(cat_k: str) -> str:
        return {
            "persona": "standard_levels",
            "orchestrator": "orchestrator_prompts",
            "subagents": "subagent_prompts",
            "deep_cook": "deep_cook_prompts",
        }[cat_k]

    def _refresh_tok(*_args):
        cat_k = _cur_cat_key()
        tgt = tgt_var.get()
        core_p = get_core_prompt(cat_k, tgt)
        custom_raw = prompt_txt.get("1.0", tk.END).strip()
        base_tok = estimate_tokens(core_p) if mode_var.get() == "append" else 0
        cust_tok = estimate_tokens(custom_raw)
        tot = base_tok + cust_tok
        tok_lbl.config(
            text=f"Estimated System Prompt Budget: ~{tot} tok (Custom: {cust_tok} + Base: {base_tok}) | Control Tags Guarded",
            fg="#ff5555" if tot > 2500 else hl,
        )

    def _load_target(*_args):
        cat_k = _cur_cat_key()
        tgt = tgt_var.get()
        core_p = get_core_prompt(cat_k, tgt)
        preview = core_p.replace("\n", " ")
        if len(preview) > 200:
            preview = preview[:197] + "..."
        core_lbl.config(text=f"Core Default: {preview}")

        entry = (store.get(_bucket_name(cat_k)) or {}).get(tgt, {})
        mode_var.set(entry.get("prompt_mode", "append"))
        prompt_txt.config(state="normal")
        prompt_txt.delete("1.0", tk.END)
        prompt_txt.insert("1.0", entry.get("custom_system_prompt", ""))

        if cat_k == "subagents":
            sa_prof = sr.DEFAULT_SUBAGENT_PROFILES.get(tgt, {})
            sa_enabled_var.set(bool(entry.get("enabled", sa_prof.get("enabled", True))))
            sa_max_tok_var.set(str(entry.get("max_tokens", sa_prof.get("max_tokens", 1024))))
            sa_temp_var.set(str(entry.get("temperature", sa_prof.get("temperature", 0.25))))
            sa_row.pack(fill=tk.X, pady=(2, 4), before=tok_lbl)
        else:
            sa_row.pack_forget()

        if vault_locked:
            prompt_txt.config(state="disabled")
        _refresh_tok()

    def _on_cat_change(*_args):
        cat_k = _cur_cat_key()
        targets = PROMPT_CATEGORIES[cat_k][1]
        tgt_cb["values"] = list(targets)
        tgt_var.set(targets[0])
        _load_target()

    def _load_core_into_editor():
        if vault_locked:
            return
        core_p = get_core_prompt(_cur_cat_key(), tgt_var.get())
        prompt_txt.delete("1.0", tk.END)
        prompt_txt.insert("1.0", core_p)
        mode_var.set("replace")
        _refresh_tok()

    def _save_target():
        if vault_locked:
            messagebox.showwarning("Vault Locked", "Unlock the Secure Vault before editing system prompts.", parent=win)
            return
        cat_k = _cur_cat_key()
        tgt = tgt_var.get()
        clean_custom = sanitize_custom_system_prompt(prompt_txt.get("1.0", tk.END))
        entry: Dict[str, Any] = {
            "prompt_mode": mode_var.get(),
            "custom_system_prompt": clean_custom,
        }
        if cat_k == "subagents":
            try:
                entry["max_tokens"] = max(128, min(16384, int(sa_max_tok_var.get())))
            except Exception:
                entry["max_tokens"] = 1024
            try:
                entry["temperature"] = max(0.0, min(2.0, float(sa_temp_var.get())))
            except Exception:
                entry["temperature"] = 0.25
            entry["enabled"] = bool(sa_enabled_var.get())

        store.setdefault(_bucket_name(cat_k), {})[tgt] = entry
        saved_p = save_prompt_store(store, app=app)
        if cat_k == "subagents" and getattr(app, "orchestration_manager", None) is not None:
            try:
                app.orchestration_manager.reload_subagent_profiles()
            except Exception:
                pass
        messagebox.showinfo("System Prompt Editor", f"Saved {cat_k}:{tgt} to:\n{saved_p}", parent=win)

    def _reset_target():
        if vault_locked:
            return
        cat_k = _cur_cat_key()
        tgt = tgt_var.get()
        store.get(_bucket_name(cat_k), {}).pop(tgt, None)
        save_prompt_store(store, app=app)
        if cat_k == "subagents" and getattr(app, "orchestration_manager", None) is not None:
            try:
                app.orchestration_manager.reload_subagent_profiles()
            except Exception:
                pass
        _load_target()

    cat_cb.bind("<<ComboboxSelected>>", _on_cat_change)
    tgt_cb.bind("<<ComboboxSelected>>", _load_target)
    prompt_txt.bind("<KeyRelease>", _refresh_tok)
    mode_var.trace_add("write", _refresh_tok)

    btn_row = tk.Frame(ed_lf, bg=bg)
    btn_row.pack(fill=tk.X)
    tk.Button(btn_row, text="Save Prompt", command=_save_target, bg=sr.THEME["button_active_color"], fg=hl, font=app.fonts["ui_small"], padx=8).pack(side=tk.LEFT, padx=2)
    tk.Button(btn_row, text="Load Core Text", command=_load_core_into_editor, bg=w_bg, fg=fg, font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=4)
    tk.Button(btn_row, text="Reset to Core", command=_reset_target, bg=w_bg, fg="#ff8888", font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=4)
    if vault_locked:
        tk.Label(btn_row, text="🔒 Vault Locked", bg=bg, fg="#ff5555", font=app.fonts["ui_small"]).pack(side=tk.RIGHT)
    _load_target()

    # --- B. Separate Cecilia (Level 7) System Prompt Protection Box (Strictly OFF by Default) ---
    cec_lf = tk.LabelFrame(
        frame,
        text="🛡️ Cecilia (Level 7) System Prompt Protection (Separate & Locked by Default)",
        bg=bg,
        fg="#ffaa44",
        font=app.fonts["bold"],
        padx=8,
        pady=6,
    )
    cec_lf.pack(fill=tk.X, pady=(4, 10))

    cec_store = store.setdefault("cecilia_override", {"enabled": False, "prompt_mode": "append", "custom_system_prompt": "", "targets": {}})
    if not vars_dict["allow_cecilia_override_var"].get():
        cec_store["enabled"] = False

    cb_cec = tk.Checkbutton(
        cec_lf,
        text="Enable Cecilia (Lvl 7) System Prompt Override (Off by Default)",
        variable=vars_dict["allow_cecilia_override_var"],
        bg=bg,
        fg="#ffaa44",
        selectcolor=w_bg,
        font=app.fonts["ui_label"],
    )
    cb_cec.pack(anchor="w", pady=(0, 4))
    ToolTip(cb_cec, "Leave unchecked to keep Level 7 Cecilia's core, Shadow Wizard, Divine Judgement, Synthesis, and Deep Cook prompts untouched.", app=app)

    cec_row = tk.Frame(cec_lf, bg=bg)
    cec_row.pack(anchor="w", pady=(0, 4))
    cec_tgt_var = tk.StringVar(value="core")
    cec_mode_var = tk.StringVar(value=str(cec_store.get("prompt_mode", "append")))

    tk.Label(cec_row, text="Cecilia Surface:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
    cec_tgt_cb = ttk.Combobox(cec_row, textvariable=cec_tgt_var, values=list(CECILIA_TARGETS), state="readonly", width=18)
    cec_tgt_cb.pack(side=tk.LEFT, padx=(0, 8))

    cec_widgets = [cec_tgt_cb]
    for p_val, p_txt in [("append", "Append to Core"), ("replace", "Replace Core")]:
        rb = tk.Radiobutton(
            cec_row,
            text=p_txt,
            variable=cec_mode_var,
            value=p_val,
            bg=bg,
            fg=fg,
            selectcolor=w_bg,
            font=app.fonts["ui_small"],
        )
        rb.pack(side=tk.LEFT, padx=4)
        cec_widgets.append(rb)

    cec_txt = scrolledtext.ScrolledText(cec_lf, height=3, wrap=tk.WORD, bg=w_bg, fg=fg, insertbackground=accent, font=app.fonts["ui_small"])
    cec_txt.pack(fill=tk.X, pady=(0, 4))

    def _load_cec_surface(*_args):
        tgt = cec_tgt_var.get()
        t_map = cec_store.get("targets") or {}
        entry = t_map.get(tgt) if isinstance(t_map.get(tgt), dict) else (cec_store if tgt == "core" else {})
        cec_mode_var.set(str(entry.get("prompt_mode", "append")))
        prev_state = str(cec_txt.cget("state"))
        cec_txt.config(state="normal")
        cec_txt.delete("1.0", tk.END)
        cec_txt.insert("1.0", str(entry.get("custom_system_prompt", "")))
        cec_txt.config(state=prev_state)

    def _save_cecilia_override():
        if vault_locked:
            messagebox.showwarning("Vault Locked", "Unlock the Secure Vault before saving Cecilia overrides.", parent=win)
            return
        enabled = bool(vars_dict["allow_cecilia_override_var"].get())
        tgt = cec_tgt_var.get()
        clean = sanitize_custom_system_prompt(cec_txt.get("1.0", tk.END))
        cec_store["enabled"] = enabled
        cec_store.setdefault("targets", {})[tgt] = {
            "prompt_mode": cec_mode_var.get(),
            "custom_system_prompt": clean,
        }
        if tgt == "core":
            cec_store["prompt_mode"] = cec_mode_var.get()
            cec_store["custom_system_prompt"] = clean
        save_prompt_store(store, app=app)
        if hasattr(app, "config") and isinstance(app.config, dict):
            app.config["allow_cecilia_prompt_override"] = enabled
        messagebox.showinfo("Cecilia Lock", f"Saved Cecilia ({tgt}) override settings.", parent=win)

    btn_cec_save = tk.Button(cec_lf, text="Save Cecilia Override", command=_save_cecilia_override, bg=w_bg, fg="#ffaa44", font=app.fonts["ui_small"], padx=8)
    btn_cec_save.pack(anchor="w")
    cec_tgt_cb.bind("<<ComboboxSelected>>", _load_cec_surface)

    def _sync_cec_lock(*_args):
        unlocked = bool(vars_dict["allow_cecilia_override_var"].get()) and not vault_locked
        st = "normal" if unlocked else "disabled"
        cb_st = "readonly" if unlocked else "disabled"
        for w in cec_widgets + [cec_txt, btn_cec_save]:
            try:
                w.config(state=cb_st if isinstance(w, ttk.Combobox) else st)
            except Exception:
                pass
        if hasattr(app, "config") and isinstance(app.config, dict):
            app.config["allow_cecilia_prompt_override"] = bool(vars_dict["allow_cecilia_override_var"].get())

    _load_cec_surface()
    vars_dict["allow_cecilia_override_var"].trace_add("write", _sync_cec_lock)
    _sync_cec_lock()
