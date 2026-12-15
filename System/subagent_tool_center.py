"""Subagent Tool Center popup: per-level tool selection with 'Default' mirror toggle."""
from __future__ import annotations

import tkinter as tk
from typing import Any, Dict, List


def _tool_is_disabled(name: str, cfg: Dict[str, Any]) -> bool:
    """Checks global tool-exposure flags, falling back cleanly when budget_limits is absent."""
    try:
        from System.budget_limits import tool_is_disabled
        return bool(tool_is_disabled(name, cfg))
    except ImportError:
        pass
    if name in ("delegate_to_serenitydev", "control_serenitydev") and not bool(cfg.get("serenitydev_exposed", True)):
        return True
    return name in set(cfg.get("disabled_tools") or [])


def _list_all_tool_names(app: Any) -> List[str]:
    """Collects all known tool names from ModularRegistry, registry.tools, or DEFAULT_TOOLS."""
    reg = getattr(app, "tool_registry", None)
    inner = getattr(reg, "registry", None)
    names: List[str] = []
    if inner is not None:
        if callable(getattr(inner, "list_keys", None)):
            try:
                names.extend(inner.list_keys())
            except Exception:
                pass
        if not names and isinstance(getattr(inner, "_handlers", None), dict):
            names.extend(inner._handlers.keys())
        if not names and isinstance(getattr(inner, "_registry", None), dict):
            names.extend(inner._registry.keys())
    if not names and reg is not None:
        for t in getattr(reg, "tools", None) or []:
            if isinstance(t, dict) and isinstance(t.get("function"), dict) and t["function"].get("name"):
                names.append(t["function"]["name"])
    if not names:
        try:
            from System.tool_registry import GemmaToolRegistry
            for t in GemmaToolRegistry.DEFAULT_TOOLS:
                if isinstance(t, dict) and isinstance(t.get("function"), dict) and t["function"].get("name"):
                    names.append(t["function"]["name"])
        except Exception:
            pass
    return sorted({str(n) for n in names if n})


def get_effective_subagent_tools(level: int, all_tools: List[str], cfg: Dict[str, Any]) -> List[str]:
    """Returns allowed tool names for `level`, mirroring global Settings when use_default=True."""
    cfg_d = cfg if isinstance(cfg, dict) else {}
    overrides = cfg_d.get("subagent_tool_overrides")
    entry = (overrides or {}).get(str(int(level))) if isinstance(overrides, dict) else None
    if not isinstance(entry, dict) or entry.get("use_default", True):
        return [t for t in all_tools if not _tool_is_disabled(t, cfg_d)]
    custom = set(entry.get("enabled_tools") or [])
    return [t for t in all_tools if t in custom and (t not in ("delegate_to_serenitydev", "control_serenitydev") or bool(cfg_d.get("serenitydev_exposed", True)))]


def open_subagent_tool_center(parent: Any, app: Any, vars_dict: Dict[str, Any] | None = None) -> None:
    from System.serenity_utils import THEME
    cfg = getattr(app, "config", {}) or {}
    all_tools = _list_all_tool_names(app)
    overrides: Dict[str, Dict[str, Any]] = {
        str(k): dict(v) for k, v in (cfg.get("subagent_tool_overrides") or {}).items() if isinstance(v, dict)
    }

    win = tk.Toplevel(parent)
    win.title("Subagent Tool Center")
    win.configure(bg=THEME["bg_color"])
    win.geometry("460x560")
    win.transient(parent)

    lvl_var = tk.IntVar(value=2)
    active_lvl = [2]
    default_var = tk.BooleanVar(value=True)
    cb_vars: Dict[str, tk.BooleanVar] = {t: tk.BooleanVar(value=True) for t in all_tools}
    cb_widgets: Dict[str, tk.Checkbutton] = {}

    def _sync_grey():
        is_def = bool(default_var.get())
        st = tk.DISABLED if is_def else tk.NORMAL
        exp = (vars_dict or {}).get("tool_exposure_vars", {})
        sd_var = (vars_dict or {}).get("serenitydev_exposed_var")
        sd_on = bool(sd_var.get()) if sd_var is not None else bool(cfg.get("serenitydev_exposed", True))
        disabled_set = set(cfg.get("disabled_tools") or [])
        for name, w in cb_widgets.items():
            w.config(state=st)
            if is_def:
                base_on = bool(exp[name].get()) if name in exp else (name not in disabled_set)
                if name in ("delegate_to_serenitydev", "control_serenitydev") and not sd_on:
                    base_on = False
                cb_vars[name].set(base_on)

    def _save_lvl(lv_num: int):
        overrides[str(lv_num)] = {
            "use_default": bool(default_var.get()),
            "enabled_tools": [t for t, v in cb_vars.items() if bool(v.get())],
        }

    def _load_lvl(lv_num: int):
        entry = overrides.get(str(lv_num), {})
        is_def = bool(entry.get("use_default", True))
        default_var.set(is_def)
        enabled = set(entry.get("enabled_tools") or all_tools)
        for name, v in cb_vars.items():
            v.set(name in enabled)
        _sync_grey()

    def _switch_lvl():
        new_lv = int(lvl_var.get())
        if new_lv != active_lvl[0]:
            _save_lvl(active_lvl[0])
            active_lvl[0] = new_lv
        _load_lvl(new_lv)

    top = tk.Frame(win, bg=THEME["bg_color"])
    top.pack(fill=tk.X, padx=12, pady=(10, 4))
    tk.Label(top, text="Level:", bg=THEME["bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT)
    for lv in range(1, 8):
        tk.Radiobutton(
            top, text=f"L{lv}", variable=lvl_var, value=lv,
            bg=THEME["bg_color"], fg=THEME["fg_color"], selectcolor=THEME["widget_bg_color"],
            command=_switch_lvl,
        ).pack(side=tk.LEFT, padx=2)
    tk.Label(top, text=f"({len(all_tools)} tools)", bg=THEME["bg_color"], fg=THEME.get("muted_fg", "#888888")).pack(side=tk.RIGHT)

    tk.Checkbutton(
        win, text="Default (use main Settings tool selections)", variable=default_var,
        bg=THEME["bg_color"], fg=THEME["electric_blue"], selectcolor=THEME["widget_bg_color"],
        command=_sync_grey,
    ).pack(anchor="w", padx=12, pady=4)

    list_wrap = tk.Frame(win, bg=THEME["widget_bg_color"])
    list_wrap.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)
    canvas = tk.Canvas(list_wrap, bg=THEME["widget_bg_color"], highlightthickness=0)
    sb = tk.Scrollbar(list_wrap, orient="vertical", command=canvas.yview)
    box = tk.Frame(canvas, bg=THEME["widget_bg_color"])
    box_id = canvas.create_window((0, 0), window=box, anchor="nw")
    canvas.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    box.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(box_id, width=e.width))
    win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units") if e.delta else None)

    for t in all_tools:
        w = tk.Checkbutton(
            box, text=t, variable=cb_vars[t],
            bg=THEME["widget_bg_color"], fg=THEME["fg_color"], selectcolor=THEME["bg_color"], anchor="w",
        )
        w.pack(fill=tk.X, padx=6, pady=1)
        cb_widgets[t] = w

    def _apply_and_close():
        _save_lvl(active_lvl[0])
        cfg["subagent_tool_overrides"] = overrides
        if hasattr(app, "save_config"):
            app.save_config()
        win.destroy()

    tk.Button(win, text="Save & Close", command=_apply_and_close, bg=THEME["electric_blue"], fg="#000000").pack(pady=8)
    _load_lvl(active_lvl[0])
