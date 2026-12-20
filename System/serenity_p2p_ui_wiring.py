# System/serenity_p2p_ui_wiring.py
"""
SerenityPC & SerenityPC Legacy UI, Process Queue & Settings Wiring for:
- Per-Subagent Collapsible Dropdowns (`subagent_spawn`, `subagent_stream`, `subagent_done`)
- Cross-State P2P Pairing & Invite Card Modal (`serenity-peer://`)
- Serenity Encrypted Mailbox & Quarantine Sandbox Modal (`.smp` / `.bmb`)
- 72-Hour Profile Age & Trust Tier Live Status Badge in Settings Tab 5
- SerenityDev MCP Subagent Bridge Controls in Settings Tab 3
- Standalone Folder & PyInstaller `--onedir` Runtime Auto-Hook
"""

import os
import sys
import json
import time
import threading
import datetime
try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog, scrolledtext
    TK_AVAILABLE = True
except ImportError:
    class _DummyTk:
        Widget = Any = object
        Toplevel = object
        END = "end"
        FLAT = "flat"
        LEFT = "left"
        RIGHT = "right"
        BOTH = "both"
        X = "x"
        VERTICAL = "vertical"
    tk = _DummyTk()
    ttk = messagebox = filedialog = scrolledtext = None
    TK_AVAILABLE = False
from typing import Any, Dict, Optional

try:
    from serenity_resources import THEME, PERSONA_SECONDARY_COLORS
except ImportError:
    THEME = {
        "bg_color": "#1b1b1f",
        "fg_color": "#ff6a00",
        "widget_bg_color": "#222228",
        "button_bg_color": "#24201c",
        "button_active_color": "#382e24",
        "electric_blue": "#ff6a00",
        "accent_highlight": "#ff7700",
    }
    PERSONA_SECONDARY_COLORS = {}

try:
    from System.serenity_utils import ToolTip, bind_entry_limit
except ImportError:
    def ToolTip(*args, **kwargs):
        return None
    def bind_entry_limit(entry_widget, max_len=64):
        return entry_widget

try:
    from System.serenity_mail_courier import (
        SerenityEnvResolver,
        Level2CourierAgent,
        CrossStateP2PTransport,
        PacketType,
        ExchangeMode,
    )
except ImportError:
    from serenity_mail_courier import (
        SerenityEnvResolver,
        Level2CourierAgent,
        CrossStateP2PTransport,
        PacketType,
        ExchangeMode,
    )


def _get_courier(app: Any) -> Level2CourierAgent:
    """Retrieves or initializes the Level2CourierAgent bound to `app` and syncs active user."""
    tr = getattr(app, "tool_registry", None)
    if tr is not None and hasattr(tr, "courier") and tr.courier is not None:
        tr.courier.sync_environment_and_user()
        return tr.courier
    if not hasattr(app, "_standalone_courier") or app._standalone_courier is None:
        app._standalone_courier = Level2CourierAgent(app=app)
    app._standalone_courier.sync_environment_and_user()
    return app._standalone_courier


# ==============================================================================
# 1. RUNTIME AUTO-WIRING FOR MAIN.PY (QUEUE HANDLERS & PROFILE SWITCHING)
# ==============================================================================

def wire_serenity_app(app: Any) -> bool:
    """
    Idempotently attaches V2.3.0 P2P, Mail, Quarantine, and Per-Subagent Collapsible
    Dropdown handlers onto a `SerenityApp` / `ChatbotApp` instance.
    Safe to call early in `__init__` (before `queue_handlers` exists) or post-startup.
    """
    if app is None:
        return False

    # If called at line 383/533 of main.py before self.queue_handlers is created at line 642,
    # schedule a follow-up hook on the Tkinter event loop.
    if not hasattr(app, "queue_handlers") or not isinstance(getattr(app, "queue_handlers", None), dict):
        root = getattr(app, "root", None)
        if root is not None and hasattr(root, "after") and not getattr(app, "_p2p_wire_scheduled", False):
            app._p2p_wire_scheduled = True
            try:
                root.after(80, lambda: wire_serenity_app(app))
            except Exception:
                pass
        return False

    # 1. Register V2.3.0 Queue Handlers in app.queue_handlers
    app.queue_handlers["subagent_spawn"] = lambda msg: handle_subagent_spawn(app, msg)
    app.queue_handlers["subagent_stream"] = lambda msg: handle_subagent_stream(app, msg)
    app.queue_handlers["subagent_done"] = lambda msg: handle_subagent_done(app, msg)
    app.queue_handlers["p2p_notification"] = lambda msg: handle_p2p_notification(app, msg)
    app.queue_handlers["p2p_wake_on_mail"] = lambda msg: handle_wake_on_mail(app, msg)

    # 2. Wrap app.switch_user so profile switches sync the active user's Mailbox & 72h age gate
    if hasattr(app, "switch_user") and not getattr(app, "_p2p_switch_user_wrapped", False):
        orig_switch = app.switch_user

        def _wrapped_switch_user(username, *args, **kwargs):
            res = orig_switch(username, *args, **kwargs)
            try:
                _get_courier(app).sync_environment_and_user()
            except Exception:
                pass
            return res

        app.switch_user = _wrapped_switch_user
        app._p2p_switch_user_wrapped = True

    # 3. Start lightweight periodic Dead-Drop & Outbox poller (every 15s on background thread)
    root = getattr(app, "root", None)
    if root is not None and hasattr(root, "after") and not getattr(app, "_p2p_poller_started", False):
        app._p2p_poller_started = True

        def _periodic_p2p_poll():
            try:
                import threading
                if not getattr(app, "_p2p_poll_running", False):
                    app._p2p_poll_running = True

                    def _bg():
                        try:
                            courier = _get_courier(app)
                            courier.poll_deaddrop_and_outbox()
                            srv = getattr(app, "p2p_http_server", None)
                            if srv is not None and hasattr(srv, "prune_drained_exposures"):
                                srv.prune_drained_exposures(courier.mailbox)
                        except Exception:
                            pass
                        finally:
                            app._p2p_poll_running = False

                    threading.Thread(target=_bg, daemon=True).start()
            except Exception:
                pass
            try:
                if root.winfo_exists():
                    root.after(15000, _periodic_p2p_poll)
            except Exception:
                pass

        try:
            root.after(4000, _periodic_p2p_poll)
        except Exception:
            pass

    # 4. Wire History File Titles Marquee on app._render_history_menu (V1.9.0)
    if hasattr(app, "_render_history_menu") and not getattr(app, "_marquee_history_wrapped", False):
        orig_render_hist = app._render_history_menu

        def _wrapped_render_history_menu(*args, **kwargs):
            res = orig_render_hist(*args, **kwargs)
            try:
                try:
                    from System.serenity_utils import setup_marquee_label as _real_marquee
                except ImportError:
                    from serenity_utils import setup_marquee_label as _real_marquee
                scroll_f = getattr(app, "history_scroll_frame", None)
                if scroll_f is not None and hasattr(scroll_f, "winfo_exists") and scroll_f.winfo_exists():
                    for card in scroll_f.winfo_children():
                        for hdr in card.winfo_children():
                            children = hdr.winfo_children() if hasattr(hdr, "winfo_children") else []
                            # In _render_history_menu: badge (left), meta_lbl (right), name_lbl (left expand)
                            if len(children) >= 3:
                                name_lbl = children[2]
                                if hasattr(name_lbl, "cget") and name_lbl.winfo_class() == "Label":
                                    raw_title = getattr(name_lbl, "_full_history_title", None) or str(name_lbl.cget("text"))
                                    name_lbl._full_history_title = raw_title
                                    full_p = getattr(name_lbl, "_full_history_path", raw_title)
                                    _real_marquee(name_lbl, raw_title, app=app, limit=28, full_path=full_p)
            except Exception:
                pass
            return res

        app._render_history_menu = _wrapped_render_history_menu
        app._marquee_history_wrapped = True

    app._p2p_wired = True
    return True


# ==============================================================================
# 2. PER-SUBAGENT COLLAPSIBLE DROPDOWN HANDLERS (V2.3.0)
# ==============================================================================

def handle_subagent_spawn(app: Any, msg: Dict[str, Any]) -> None:
    """
    Creates an individual collapsible dropdown block in `app.chat_history` for each
    spawned subagent (Courier Lvl 2, SerenityDev MCP, or OTL Subagent Lvl 1-6).
    """
    sub_id = str(msg.get("subagent_id") or f"sa_{int(time.time() * 1000)}")
    lvl = int(msg.get("level") or 2)
    label = str(msg.get("label") or f"[+] Subagent Lvl {lvl}")
    if not label.startswith("["):
        label = f"[+] {label}"

    mode = "per_subagent"
    if hasattr(app, "config") and isinstance(app.config, dict):
        mode = str(app.config.get("subagent_dropdown_mode", "per_subagent")).lower()

    clean_base = label.replace("[+]", "").replace("[-]", "").strip()
    if hasattr(app, "_buffer_subagent_log"):
        try:
            app._buffer_subagent_log(f"[{time.strftime('%H:%M:%S')}] ▶ {clean_base}", tag="subagent_hdr")
        except Exception:
            pass

    if mode == "logs_only":
        return
    if mode == "combined":
        if hasattr(app, "_update_agentic_dropdown"):
            app._update_agentic_dropdown(f"\n--- {label} ---\n")
        return

    hist = getattr(app, "chat_history", None)
    if hist is None:
        return
    try:
        if hasattr(hist, "winfo_exists") and not hist.winfo_exists():
            return
    except Exception:
        pass

    tag = f"sa_block_{sub_id}"
    if not hasattr(app, "_subagent_ui_registry") or not isinstance(app._subagent_ui_registry, dict):
        app._subagent_ui_registry = {}

    btn_bg = THEME.get("button_bg_color", "#202024")
    fg_col = PERSONA_SECONDARY_COLORS.get(lvl, THEME.get("electric_blue", "#00bfff"))

    if hasattr(app, "_create_proxy_dropdown"):
        block_id = f"sa_block_{sub_id}"
        app._subagent_ui_registry[sub_id] = {
            "tag": tag,
            "block_id": block_id,
            "base_label": clean_base,
            "level": lvl,
            "proxy": True,
        }
        app._create_proxy_dropdown(
            block_id=block_id,
            kind="subagent",
            title=clean_base,
            fg_color=fg_col,
            body_tag=tag,
            initial_text=f"  [{clean_base}]\n",
            expanded=False,
        )
        return

    try:
        lock_scroll = bool(getattr(app, "_should_lock_scroll", lambda: False)())
        saved_y0 = None
        saved_top = None
        if hasattr(app, "_capture_scroll_anchor"):
            lock_scroll, saved_y0, saved_top = app._capture_scroll_anchor(hist)
        elif lock_scroll:
            try:
                saved_y0 = float(hist.yview()[0])
            except Exception:
                saved_y0 = None
        hist.config(state="normal")

        def _toggle_sa(t=tag, b_ref=sub_id):
            info = app._subagent_ui_registry.get(b_ref, {})
            btn_w = info.get("btn")
            base_lbl = info.get("base_label", f"Subagent Lvl {lvl}")
            is_elided = str(hist.tag_cget(t, "elide")) in ("1", "True", "true")
            new_elide = not is_elided
            hist.tag_config(t, elide=new_elide)
            if btn_w and hasattr(btn_w, "winfo_exists") and btn_w.winfo_exists():
                prefix = "[+]" if new_elide else "[-]"
                btn_w.config(text=f"{prefix} {base_lbl}")
            try:
                hist.tk.call(hist._w, "sync")
            except Exception:
                pass
            try:
                hist.update_idletasks()
            except Exception:
                pass
            if new_elide and btn_w and hasattr(btn_w, "winfo_exists") and btn_w.winfo_exists():
                try:
                    hist.see(btn_w)
                except Exception:
                    pass
            if hasattr(app, "_check_user_scroll"):
                try:
                    app._check_user_scroll()
                except Exception:
                    pass

        fonts_dict = getattr(app, "fonts", {}) or {}
        btn_font = fonts_dict.get("stats") or fonts_dict.get("small") or ("Segoe UI", 10)
        log_font = fonts_dict.get("log") or fonts_dict.get("small") or ("Consolas", 10)

        btn = tk.Button(
            hist,
            text=f"[+] {clean_base}",
            bg=btn_bg,
            fg=fg_col,
            relief=tk.FLAT,
            font=btn_font,
            cursor="hand2",
            padx=6,
            pady=1,
        )
        btn.config(command=_toggle_sa)

        app._subagent_ui_registry[sub_id] = {
            "tag": tag,
            "btn": btn,
            "base_label": clean_base,
            "level": lvl,
        }

        hist.insert(tk.END, "\n", ("ai",))
        hist.window_create(tk.END, window=btn)
        hist.insert(tk.END, "\n", ("ai",))
        hist.insert(tk.END, f"  [{clean_base}]\n", (tag, "ai"))
        hist.tag_config(tag, elide=True, foreground="#9a9a9a", font=log_font, lmargin1=18, lmargin2=18)
        if lock_scroll:
            if hasattr(app, "_restore_or_scroll_bottom"):
                app._restore_or_scroll_bottom(hist, True, saved_y0, saved_top, target="end-1c")
            elif saved_y0 is not None:
                hist.yview_moveto(saved_y0)
    except Exception:
        pass
    finally:
        try:
            hist.config(state="disabled")
        except Exception:
            pass


def handle_subagent_stream(app: Any, msg: Dict[str, Any]) -> None:
    """Streams live subagent thoughts or tool output into its collapsible tag block."""
    sub_id = str(msg.get("subagent_id") or "")
    chunk = str(msg.get("chunk") or "")
    if not chunk:
        return

    if hasattr(app, "_buffer_subagent_log"):
        try:
            app._buffer_subagent_log(chunk.rstrip("\n"), tag="subagent_body")
        except Exception:
            pass

    mode = "per_subagent"
    if hasattr(app, "config") and isinstance(app.config, dict):
        mode = str(app.config.get("subagent_dropdown_mode", "per_subagent")).lower()

    if mode == "logs_only":
        if not hasattr(app, "_buffer_subagent_log") and hasattr(app, "_buffer_tool_log"):
            app._buffer_tool_log(chunk.rstrip())
        return
    if mode == "combined":
        if hasattr(app, "_update_agentic_dropdown"):
            app._update_agentic_dropdown(chunk)
        return

    hist = getattr(app, "chat_history", None)
    reg = getattr(app, "_subagent_ui_registry", None)
    if hist is None or not isinstance(reg, dict) or sub_id not in reg:
        return

    if reg[sub_id].get("proxy") and hasattr(app, "_append_proxy_dropdown"):
        try:
            app._append_proxy_dropdown(reg[sub_id]["block_id"], f"  {chunk}")
        except Exception:
            pass
        return

    tag = reg[sub_id]["tag"]
    try:
        lock_scroll = bool(getattr(app, "_should_lock_scroll", lambda: False)())
        saved_y0 = None
        saved_top = None
        if hasattr(app, "_capture_scroll_anchor"):
            lock_scroll, saved_y0, saved_top = app._capture_scroll_anchor(hist)
        elif lock_scroll:
            try:
                saved_y0 = float(hist.yview()[0])
            except Exception:
                saved_y0 = None
        hist.config(state="normal")
        hist.insert(tk.END, f"  {chunk}", (tag, "ai"))
        if lock_scroll:
            if hasattr(app, "_restore_or_scroll_bottom"):
                app._restore_or_scroll_bottom(hist, True, saved_y0, saved_top, target="end-1c")
            elif saved_y0 is not None:
                hist.yview_moveto(saved_y0)
    except Exception:
        pass
    finally:
        try:
            hist.config(state="disabled")
        except Exception:
            pass


def handle_subagent_done(app: Any, msg: Dict[str, Any]) -> None:
    """Marks a per-subagent collapsible dropdown as completed with execution duration."""
    sub_id = str(msg.get("subagent_id") or "")
    dur_ms = float(msg.get("duration_ms") or 0.0)
    reg = getattr(app, "_subagent_ui_registry", None)
    if not isinstance(reg, dict) or sub_id not in reg:
        return

    info = reg[sub_id]
    btn = info.get("btn")
    tag = info.get("tag")
    base_lbl = info.get("base_label", "Subagent")
    dur_str = f"{dur_ms / 1000.0:.2f}s" if dur_ms >= 1000 else f"{dur_ms:.0f}ms"
    new_base = f"✔ {base_lbl} ({dur_str})"
    info["base_label"] = new_base
    if hasattr(app, "_buffer_subagent_log"):
        try:
            app._buffer_subagent_log(f"[{time.strftime('%H:%M:%S')}] {new_base}", tag="subagent_hdr")
        except Exception:
            pass

    if info.get("proxy") and hasattr(app, "_close_proxy_dropdown"):
        try:
            app._close_proxy_dropdown(info["block_id"], new_title=new_base, collapse=True)
        except Exception:
            pass
        return

    hist = getattr(app, "chat_history", None)
    try:
        is_elided = True
        if hist is not None and tag:
            is_elided = str(hist.tag_cget(tag, "elide")) in ("1", "True", "true")
        if btn and hasattr(btn, "winfo_exists") and btn.winfo_exists():
            prefix = "[+]" if is_elided else "[-]"
            btn.config(text=f"{prefix} {new_base}")
    except Exception:
        pass


def handle_p2p_notification(app: Any, msg: Dict[str, Any]) -> None:
    """Handles inbound Dead-Drop / P2P mail notifications."""
    ev = msg.get("event", "received")
    sender = msg.get("sender", "Peer")
    subj = msg.get("subject", "Serenity Mail")
    summary = f"[SERENITY MAIL] {ev.upper()} from {sender}: '{subj}'"
    if hasattr(app, "_buffer_tool_log"):
        app._buffer_tool_log(summary)
    if hasattr(app, "_update_status_label_text"):
        try:
            app._update_status_label_text(summary)
        except Exception:
            pass
    if hasattr(app, "_refresh_p2p_mail_badge"):
        try:
            app._refresh_p2p_mail_badge()
        except Exception:
            pass


def handle_wake_on_mail(app: Any, msg: Dict[str, Any]) -> None:
    """Lightweight no-swap wake-on-mail handler when an inbound .smp arrives."""
    lvl = msg.get("target_level", "?")
    sender = msg.get("sender", "Peer")
    subj = msg.get("subject", "Serenity Mail")
    summary = f"[WAKE-ON-MAIL] Lvl {lvl} alerted (no swap) from {sender}: '{subj}'"
    notices = getattr(app, "_wake_on_mail_notices", None)
    if not isinstance(notices, list):
        notices = []
        app._wake_on_mail_notices = notices
    notices.append(dict(msg))
    if len(notices) > 50:
        del notices[:-50]
    if hasattr(app, "_buffer_tool_log"):
        app._buffer_tool_log(summary)
    if hasattr(app, "_update_status_label_text"):
        try:
            app._update_status_label_text(summary)
        except Exception:
            pass
    if hasattr(app, "_refresh_p2p_mail_badge"):
        try:
            app._refresh_p2p_mail_badge()
        except Exception:
            pass


# ==============================================================================
# 3. SETTINGS UI & VARS WIRING (TAB 3: AGENTS & TAB 5: USERS & SECURITY)
# ==============================================================================

def init_p2p_settings_vars(app: Any, vars_dict: Dict[str, Any]) -> None:
    """Initializes Tkinter variables for P2P Messaging, Mail, and SerenityDev MCP in `vars_dict`."""
    cfg = getattr(app, "config", {}) if app else {}
    if not isinstance(cfg, dict):
        cfg = {}

    exp_val = str(cfg.get("endpoint_exposure", "active_only") or "active_only").strip().lower()
    if exp_val not in ("active_only", "addressed_lvl", "all_lvls"):
        exp_val = "active_only"

    _sub_gate_init = str(cfg.get("subagent_escalation_gate", "off") or "off").strip().lower()
    if _sub_gate_init == "open":
        _sub_gate_init = "on"
    if _sub_gate_init not in ("off", "popup", "on"):
        _sub_gate_init = "off"

    _cec_gate_init = str(cfg.get("cecilia_escalation_gate", "") or "").strip().lower()
    if not _cec_gate_init and "cecilia_p2p_mode" in cfg:
        _cec_gate_init = {"off": "one_way_mirror", "quarantine_gate": "popup", "direct_throne": "open_gate"}.get(
            str(cfg.get("cecilia_p2p_mode") or "").strip().lower(), "one_way_mirror"
        )
    if _cec_gate_init not in ("one_way_mirror", "prime_portal", "popup", "open_gate"):
        _cec_gate_init = "one_way_mirror"

    defaults = {
        "messaging_default_level_var": tk.IntVar(value=int(cfg.get("messaging_default_level", 2))),
        "cecilia_escalation_gate_var": tk.StringVar(value=_cec_gate_init),
        "subagent_escalation_gate_var": tk.StringVar(value=_sub_gate_init),
        "max_session_escalations_var": tk.IntVar(value=int(cfg.get("max_session_escalations", 10) or 10)),
        "endpoint_exposure_var": tk.StringVar(value=exp_val),
        "wake_on_mail_var": tk.BooleanVar(value=bool(cfg.get("wake_on_mail", False))),
        "subagent_dropdown_mode_var": tk.StringVar(value=str(cfg.get("subagent_dropdown_mode", "per_subagent"))),
        "serenitydev_mcp_url_var": tk.StringVar(value=str(cfg.get("serenitydev_mcp_url", "http://127.0.0.1:8002/mcp"))),
        "serenitydev_auto_spawn_var": tk.BooleanVar(value=bool(cfg.get("serenitydev_auto_spawn", True))),
    }
    for k, v in defaults.items():
        if k not in vars_dict or vars_dict[k] is None:
            vars_dict[k] = v


def save_p2p_settings_vars(app: Any, vars_dict: Dict[str, Any]) -> None:
    """Persists P2P Messaging, Mail, and SerenityDev MCP settings into `app.config`."""
    if app is None or not hasattr(app, "config"):
        return
    if "messaging_default_level_var" in vars_dict:
        app.config["messaging_default_level"] = int(vars_dict["messaging_default_level_var"].get())
    if "cecilia_escalation_gate_var" in vars_dict:
        _cg = str(vars_dict["cecilia_escalation_gate_var"].get()).strip().lower()
        app.config["cecilia_escalation_gate"] = _cg if _cg in ("one_way_mirror", "prime_portal", "popup", "open_gate") else "one_way_mirror"
        app.config.pop("cecilia_p2p_mode", None)
    if "subagent_escalation_gate_var" in vars_dict:
        _sg = str(vars_dict["subagent_escalation_gate_var"].get()).strip().lower()
        _sg = "on" if _sg == "open" else _sg
        app.config["subagent_escalation_gate"] = _sg if _sg in ("off", "popup", "on") else "off"
    if "max_session_escalations_var" in vars_dict:
        try:
            app.config["max_session_escalations"] = max(1, min(1000, int(vars_dict["max_session_escalations_var"].get())))
        except Exception:
            pass
    if "endpoint_exposure_var" in vars_dict:
        exp_val = str(vars_dict["endpoint_exposure_var"].get()).strip().lower()
        app.config["endpoint_exposure"] = exp_val if exp_val in ("active_only", "addressed_lvl", "all_lvls") else "active_only"
    if "wake_on_mail_var" in vars_dict:
        app.config["wake_on_mail"] = bool(vars_dict["wake_on_mail_var"].get())
    if "subagent_dropdown_mode_var" in vars_dict:
        app.config["subagent_dropdown_mode"] = str(vars_dict["subagent_dropdown_mode_var"].get()).strip()
    if "serenitydev_mcp_url_var" in vars_dict:
        app.config["serenitydev_mcp_url"] = str(vars_dict["serenitydev_mcp_url_var"].get()).strip()
    if "serenitydev_auto_spawn_var" in vars_dict:
        app.config["serenitydev_auto_spawn"] = bool(vars_dict["serenitydev_auto_spawn_var"].get())
    try:
        _get_courier(app).sync_environment_and_user()
    except Exception:
        pass


def inject_agents_tab_p2p_controls(frame: tk.Widget, app: Any, win: tk.Widget, vars_dict: Dict[str, Any], bind_radio_contrast_fn=None) -> None:
    """
    Appends Subagent Output Dropdown Mode & SerenityDev MCP controls to Tab 3 (`build_agents_tab`).
    (Inter-Serenity P2P Messaging & Gatekeeper controls live in Tab 5: Security, Users & P2P.)
    """
    init_p2p_settings_vars(app, vars_dict)
    fonts = getattr(app, "fonts", {}) or {}
    f_bold = fonts.get("bold", ("Segoe UI", 11, "bold"))
    f_lbl = fonts.get("ui_label", ("Segoe UI", 10))
    f_sm = fonts.get("ui_small", ("Segoe UI", 9))

    p2p_lf = tk.LabelFrame(
        frame,
        text="🔌 Subagent Dropdowns & SerenityDev MCP",
        bg=THEME["bg_color"],
        fg=THEME["electric_blue"],
        font=f_bold,
        padx=8,
        pady=6,
    )
    p2p_lf.pack(fill=tk.X, pady=(12, 8))

    # 1. Subagent Stream Dropdowns
    lbl_dd = tk.Label(
        p2p_lf,
        text="Subagent Output Dropdown Mode:",
        bg=THEME["bg_color"],
        fg=THEME["electric_blue"],
        font=f_lbl,
    )
    lbl_dd.pack(anchor="w", pady=(2, 2))
    dd_f = tk.Frame(p2p_lf, bg=THEME["bg_color"])
    dd_f.pack(anchor="w", pady=(0, 6))
    dd_rbs = []
    for d_val, d_txt in [
        ("per_subagent", "Per-Subagent Collapsible Dropdown"),
        ("combined", "Combined Agentic Dropdown"),
        ("logs_only", "Backend Logs Only"),
    ]:
        rb = tk.Radiobutton(
            dd_f,
            text=d_txt,
            variable=vars_dict["subagent_dropdown_mode_var"],
            value=d_val,
            indicatoron=False,
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"],
            activeforeground="#000000",
            font=f_sm,
            padx=6,
        )
        rb.pack(side=tk.LEFT, padx=2, pady=1)
        dd_rbs.append((rb, d_val))
    if callable(bind_radio_contrast_fn):
        bind_radio_contrast_fn(vars_dict["subagent_dropdown_mode_var"], dd_rbs)

    # 2. SerenityDev MCP Endpoint & Test Button
    mcp_row = tk.Frame(p2p_lf, bg=THEME["bg_color"])
    mcp_row.pack(fill=tk.X, pady=(4, 2))
    tk.Label(mcp_row, text="SerenityDev MCP Endpoint:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=f_lbl).pack(side=tk.LEFT, padx=(0, 4))
    mcp_ent = tk.Entry(
        mcp_row,
        textvariable=vars_dict["serenitydev_mcp_url_var"],
        bg=THEME["widget_bg_color"],
        fg=THEME["fg_color"],
        insertbackground=THEME.get("electric_blue", "#ff6a00"),
        width=28,
    )
    bind_entry_limit(mcp_ent, max_len=96)
    mcp_ent.pack(side=tk.LEFT, padx=4)

    def _test_mcp():
        save_p2p_settings_vars(app, vars_dict)
        courier = _get_courier(app)
        base_url = courier.mcp_client.base_url

        def _bg():
            online = courier.mcp_client.is_online()
            target = SerenityEnvResolver.find_serenitydev_target(app)

            def _show():
                if not win.winfo_exists():
                    return
                if online:
                    messagebox.showinfo("SerenityDev MCP", f"Connected to SerenityDev MCP at {base_url}!", parent=win)
                else:
                    t_info = f"Found local launcher: {target[0]} ({target[2]})" if target else "No local SerenityDev folder detected alongside SerenityPC."
                    messagebox.showwarning(
                        "SerenityDev MCP Offline",
                        f"SerenityDev MCP server at {base_url} is currently offline.\n\n{t_info}\n\nTasks delegated via delegate_to_serenitydev will stage an OTL ContextSnapshot until SerenityDev is started.",
                        parent=win,
                    )

            try:
                win.after(0, _show)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()

    tk.Button(
        mcp_row,
        text="🔌 Test SerenityDev MCP",
        command=_test_mcp,
        bg=THEME["widget_bg_color"],
        fg=THEME.get("accent_highlight", "#00ffcc"),
        font=f_sm,
        padx=6,
    ).pack(side=tk.LEFT, padx=4)


def inject_users_tab_p2p_controls(
    frame: tk.Widget,
    app: Any,
    win: tk.Widget,
    vars_dict: Dict[str, Any],
    vault_lf: Optional[tk.Widget] = None,
    bind_radio_contrast_fn=None,
) -> None:
    """
    Enhances Tab 5 (`Users & Security`) with the live 72-Hour Profile Age & Trust Tier Badge
    inside the Secure Vault panel. (Inter-Serenity P2P Messaging, Contacts & Settings live in
    the main UI `📬 Mail` Hub.)
    """
    init_p2p_settings_vars(app, vars_dict)
    fonts = getattr(app, "fonts", {}) or {}
    f_sm = fonts.get("ui_small", ("Segoe UI", 9))

    target_vault_parent = vault_lf if vault_lf is not None else frame
    trust_badge_lbl = tk.Label(target_vault_parent, text="", bg=THEME["bg_color"], font=f_sm, anchor="w", justify=tk.LEFT)
    trust_badge_lbl.pack(anchor="w", pady=(2, 4))

    orig_refresh = vars_dict.get("refresh_vault_status")

    def _enhanced_refresh_vault():
        if callable(orig_refresh):
            try:
                orig_refresh()
            except Exception:
                pass
        try:
            courier = _get_courier(app)
            trust = courier.get_trust_status()
            tier = trust.get("tier", 0)
            color = "#00ff88" if tier == 2 else ("#ffcc00" if tier == 1 else "#888888")
            env_mode = "PyInstaller Onedir" if SerenityEnvResolver.is_frozen() else "Standalone Folder"
            trust_badge_lbl.config(
                text=f"🛡️ 72h Gate: {trust.get('label', '')}  |  Env: {env_mode}",
                fg=color,
            )
        except Exception:
            pass

    vars_dict["refresh_vault_status"] = _enhanced_refresh_vault
    _enhanced_refresh_vault()

    p2p_box = tk.LabelFrame(
        frame,
        text="🌐 Inter-Serenity P2P Messaging & Mail Hub (.smp / .bmb)",
        bg=THEME["bg_color"],
        fg=THEME["electric_blue"],
        font=fonts.get("bold", ("Segoe UI", 11, "bold")),
        padx=8,
        pady=6,
    )
    p2p_box.pack(fill=tk.X, padx=10, pady=(4, 8))
    tk.Button(
        p2p_box,
        text="📬 Open Serenity P2P Hub (Mailbox, Contacts & Settings)",
        command=lambda: open_p2p_hub_dialog(win, app),
        bg=THEME["button_active_color"],
        fg=THEME["fg_color"],
        font=fonts.get("ui_button", ("Segoe UI", 10, "bold")),
        padx=10,
        pady=4,
    ).pack(anchor="w")


# ==============================================================================
# 4. UNIFIED INTER-SERENITY P2P HUB: MAILBOX, CONTACTS & MESSAGING SETTINGS
# ==============================================================================

def _fmt_ts(ts_val: Any) -> str:
    try:
        ts_num = int(ts_val or 0)
        if ts_num <= 0:
            return "-"
        if ts_num > 10_000_000_000:
            ts_num = ts_num / 1000.0
        return datetime.datetime.fromtimestamp(ts_num).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts_val or "-")


def open_p2p_hub_dialog(
    parent_win: tk.Widget,
    app: Any,
    initial_tab: str = "mailbox",
    on_close=None,
) -> tk.Toplevel:
    """
    Opens the unified Inter-Serenity P2P Hub modal with 3 tabs:
      - Mailbox (Inbox / Quarantine / Sent / Outbox, Refresh, Delete, Import)
      - Contacts & Pairing (Invite Card, Pair URI, Paired Peers + Refresh/Delete)
      - Messaging Settings (Default Level, Cecilia Gatekeeper, Listener Status)
    """
    existing = getattr(app, "_p2p_hub_dlg", None) if app is not None else None
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.lift()
                existing.focus_force()
                nb = getattr(existing, "_p2p_notebook", None)
                if nb is not None:
                    tab_map = {"mailbox": 0, "contacts": 1, "settings": 2}
                    nb.select(tab_map.get(initial_tab, 0))
                return existing
        except Exception:
            pass

    courier = _get_courier(app)
    ident = courier.mailbox.identity

    dlg = tk.Toplevel(parent_win)
    dlg.title(f"Serenity P2P Hub — {SerenityEnvResolver.get_active_username(app)}")
    dlg.geometry("840x620")
    dlg.config(bg=THEME["bg_color"])
    if parent_win is not None:
        dlg.transient(parent_win)
    if app is not None:
        app._p2p_hub_dlg = dlg

    fonts = getattr(app, "fonts", {}) or {}
    f_bold = fonts.get("bold", ("Segoe UI", 11, "bold"))
    f_lbl = fonts.get("ui_label", ("Segoe UI", 10))
    f_btn = fonts.get("ui_button", ("Segoe UI", 10, "bold"))
    f_sm = fonts.get("ui_small", ("Segoe UI", 9))

    def _notify_parent():
        if callable(on_close):
            try:
                on_close()
            except Exception:
                pass
        if app is not None and hasattr(app, "_refresh_p2p_mail_badge"):
            try:
                app._refresh_p2p_mail_badge()
            except Exception:
                pass

    def _on_destroy(event=None):
        if event is None or event.widget is dlg:
            _notify_parent()

    dlg.bind("<Destroy>", _on_destroy)

    style = ttk.Style(dlg)
    try:
        style.configure("P2P.TNotebook", background=THEME["bg_color"], borderwidth=0)
        style.configure("P2P.TNotebook.Tab", background=THEME["widget_bg_color"], foreground=THEME["fg_color"], padding=(12, 5))
        style.map("P2P.TNotebook.Tab", background=[("selected", THEME["button_active_color"])], foreground=[("selected", THEME.get("electric_blue", "#00bfff"))])
    except Exception:
        pass

    nb = ttk.Notebook(dlg, style="P2P.TNotebook")
    nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    dlg._p2p_notebook = nb

    tab_mail = tk.Frame(nb, bg=THEME["bg_color"])
    tab_contacts = tk.Frame(nb, bg=THEME["bg_color"])
    tab_settings = tk.Frame(nb, bg=THEME["bg_color"])
    nb.add(tab_mail, text="📬 Mailbox")
    nb.add(tab_contacts, text="🔗 Contacts & Pairing")
    nb.add(tab_settings, text="⚙️ Messaging Settings")

    # ------------------------------------------------------------------
    # TAB 1: MAILBOX
    # ------------------------------------------------------------------
    top_bar = tk.Frame(tab_mail, bg=THEME["bg_color"])
    top_bar.pack(fill=tk.X, padx=8, pady=(8, 4))

    folder_var = tk.StringVar(value="inbox")
    for f_val, f_txt in [
        ("inbox", "📥 Inbox"),
        ("pending_prime_review", "👑 Prime Portal"),
        ("quarantine", "🛡️ Quarantine"),
        ("sent", "📤 Sent"),
        ("outbox", "⏳ Outbox"),
    ]:
        tk.Radiobutton(
            top_bar,
            text=f_txt,
            variable=folder_var,
            value=f_val,
            indicatoron=False,
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"],
            activeforeground="#000000",
            font=f_sm,
            padx=8,
            pady=3,
        ).pack(side=tk.LEFT, padx=2)

    mail_status_lbl = tk.Label(top_bar, text="", bg=THEME["bg_color"], fg="#9a9a9a", font=f_sm)
    mail_status_lbl.pack(side=tk.LEFT, padx=8)

    channel_filter_var = tk.StringVar(value="all")
    ch_bar = tk.Frame(tab_mail, bg=THEME["bg_color"])
    ch_bar.pack(fill=tk.X, padx=8, pady=(0, 2))
    tk.Label(ch_bar, text="Channel:", bg=THEME["bg_color"], fg="#9a9a9a", font=f_sm).pack(side=tk.LEFT, padx=(0, 4))
    for ch_val, ch_txt in [("all", "All"), ("u2u", "U2U (User)"), ("s2s", "S2S (Agent)")]:
        tk.Radiobutton(
            ch_bar,
            text=ch_txt,
            variable=channel_filter_var,
            value=ch_val,
            indicatoron=False,
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"],
            activeforeground="#000000",
            font=f_sm,
            padx=6,
            pady=1,
        ).pack(side=tk.LEFT, padx=2)

    pane = tk.PanedWindow(tab_mail, orient=tk.VERTICAL, bg=THEME["bg_color"], sashwidth=4)
    pane.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    item_list = tk.Listbox(pane, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=("Consolas", 10), height=9)
    pane.add(item_list)

    detail_txt = scrolledtext.ScrolledText(pane, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=("Consolas", 10), height=13)
    pane.add(detail_txt)

    current_items = []

    def _format_item_detail(folder: str, item: Dict[str, Any]) -> str:
        if folder == "quarantine":
            ch_badge = str(item.get("channel") or "s2s").upper()
            lines = [
                f"Quarantine ID : Q#{item.get('id')}   |   Channel: [{ch_badge}]   |   Status: {item.get('status')}",
                f"From          : {item.get('sender_name')} ({item.get('sender_id')})",
                f"Type          : {item.get('msg_type')}   |   Time: {_fmt_ts(item.get('quarantined_at'))}",
                f"Intent / Risk : {item.get('intent_label')} (score: {item.get('risk_score')})",
                f"Hold Reason   : {item.get('hold_reason')}",
                f"Subject       : {item.get('subject')}",
                "-" * 60,
                str(item.get("content") or ""),
            ]
            return "\n".join(lines)
        if folder == "outbox":
            ch_badge = str(item.get("channel") or "s2s").upper()
            lines = [
                f"Outbox ID     : OUT#{item.get('id')}   |   Channel: [{ch_badge}]   |   Status: {item.get('status')}",
                f"To Peer       : {item.get('peer_id')}",
                f"Packet ID     : {item.get('packet_id')}",
                f"Retries       : {item.get('retry_count', 0)}   |   Next Retry: {_fmt_ts(item.get('next_retry_at'))}",
                f"Created       : {_fmt_ts(item.get('created_at'))}",
                f"SMP File      : {item.get('smp_file_path')}",
            ]
            return "\n".join(lines)
        ch_badge = str(item.get("channel") or "s2s").upper()
        lines = [
            f"Message ID    : #{item.get('id')}   |   Channel: [{ch_badge}]   |   Folder: {folder.upper()}   |   Read: {'Yes' if item.get('is_read') else 'No'}",
            f"From          : {item.get('sender_name')} ({item.get('sender_id')})",
            f"To            : {item.get('recipient_id')} (Target Lvl {item.get('target_level')}, Weight {item.get('influence_weight', 0.25)})",
            f"Mode / Type   : {item.get('exchange_mode')} / {item.get('msg_type')}   |   Time: {_fmt_ts(item.get('timestamp'))}",
            f"Subject       : {item.get('subject')}",
            "-" * 60,
            str(item.get("body") or ""),
        ]
        att_type = item.get("attachment_type", "none")
        if att_type and att_type != "none":
            lines.append("")
            lines.append(f"--- Attachment ({att_type}) ---")
            lines.append(str(item.get("attachment_json") or "{}"))
        return "\n".join(lines)

    def _load_folder(*args):
        nonlocal current_items
        item_list.delete(0, tk.END)
        detail_txt.delete("1.0", tk.END)
        folder = folder_var.get()
        ch_filter = channel_filter_var.get()
        with courier.mailbox._get_connection() as conn:
            if folder == "quarantine":
                rows = conn.execute(
                    "SELECT * FROM quarantine_sandbox WHERE status='quarantined' ORDER BY quarantined_at DESC LIMIT 50"
                ).fetchall()
                items = [courier.mailbox.unseal_quarantine_row(dict(r)) for r in rows]
                if ch_filter in ("s2s", "u2u"):
                    items = [r for r in items if (r.get("channel") or "s2s").lower() == ch_filter]
                current_items = items
                for r in current_items:
                    ch_tag = str(r.get("channel") or "s2s").upper()
                    item_list.insert(
                        tk.END,
                        f"[{ch_tag}] [Q#{r['id']}] From: {r['sender_name']} | Risk: {r['risk_score']} ({r['intent_label']}) | {r['subject']}",
                    )
            elif folder == "outbox":
                rows = conn.execute(
                    "SELECT * FROM outbox_queue WHERE status IN ('pending', 'queued_offline', 'failed', 'dead_letter', 'delivered_deaddrop') ORDER BY created_at DESC LIMIT 50"
                ).fetchall()
                items = [dict(r) for r in rows]
                if ch_filter in ("s2s", "u2u"):
                    items = [r for r in items if (r.get("channel") or "s2s").lower() == ch_filter]
                current_items = items
                for r in current_items:
                    ch_tag = str(r.get("channel") or "s2s").upper()
                    item_list.insert(
                        tk.END,
                        f"[{ch_tag}] [OUT#{r['id']}] ({r['status']}) To: {r['peer_id']} | Retries: {r['retry_count']} | {os.path.basename(r['smp_file_path'])}",
                    )
            else:
                rows = conn.execute(
                    "SELECT * FROM mailbox_messages WHERE folder=? ORDER BY timestamp DESC LIMIT 50",
                    (folder,),
                ).fetchall()
                items = [courier.mailbox.unseal_message_row(dict(r)) for r in rows]
                if ch_filter in ("s2s", "u2u"):
                    items = [r for r in items if (r.get("channel") or "s2s").lower() == ch_filter]
                current_items = items
                for r in current_items:
                    unread_dot = "● " if (folder == "inbox" and not r.get("is_read")) else "  "
                    ch_tag = str(r.get("channel") or "s2s").upper()
                    item_list.insert(
                        tk.END,
                        f"{unread_dot}[{ch_tag}] [#{r['id']}] {r['sender_name']} -> Lvl {r['target_level']} | {r['subject']} ({_fmt_ts(r['timestamp'])})",
                    )
        _notify_parent()

    def _on_select(event=None):
        sel = item_list.curselection()
        if not sel or sel[0] >= len(current_items):
            return
        idx = sel[0]
        item = current_items[idx]
        folder = folder_var.get()
        if folder == "inbox" and not item.get("is_read"):
            try:
                if courier.mailbox.mark_message_read(item["id"]):
                    item["is_read"] = 1
                    srv = getattr(app, "p2p_http_server", None) if app is not None else None
                    if srv is not None and hasattr(srv, "prune_drained_exposures"):
                        srv.prune_drained_exposures(courier.mailbox)
                    item_list.delete(idx)
                    item_list.insert(
                        idx,
                        f"  [#{item['id']}] {item['sender_name']} -> Lvl {item['target_level']} | {item['subject']} ({_fmt_ts(item['timestamp'])})",
                    )
                    item_list.selection_set(idx)
                    _notify_parent()
            except Exception:
                pass
        detail_txt.delete("1.0", tk.END)
        detail_txt.insert(tk.END, _format_item_detail(folder, item))

    item_list.bind("<<ListboxSelect>>", _on_select)
    folder_var.trace_add("write", _load_folder)
    channel_filter_var.trace_add("write", _load_folder)

    def _refresh_mail_async():
        mail_status_lbl.config(text="Syncing...")

        def _bg():
            try:
                res = courier.poll_deaddrop_and_outbox()
                note = f"Synced (in: {res.get('imported_count', 0)}, out: {res.get('flushed_outbox', 0)})"
            except Exception as e:
                note = f"Sync error: {e}"

            def _ui():
                if not dlg.winfo_exists():
                    return
                mail_status_lbl.config(text=note)
                _load_folder()
                _refresh_settings_status()

            try:
                dlg.after(0, _ui)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()

    def _delete_selected_mail():
        sel = item_list.curselection()
        if not sel or sel[0] >= len(current_items):
            messagebox.showinfo("Delete", "Select a message or item first.", parent=dlg)
            return
        item = current_items[sel[0]]
        folder = folder_var.get()
        if not messagebox.askyesno("Confirm Delete", "Delete the selected item from local mailbox?", parent=dlg):
            return
        ok = False
        if folder == "quarantine":
            ok = courier.mailbox.delete_quarantine_item(item["id"])
        elif folder == "outbox":
            ok = courier.mailbox.delete_outbox_item(item["id"])
        else:
            ok = courier.mailbox.delete_message(item["id"])
        if ok:
            mail_status_lbl.config(text="Item deleted.")
            _load_folder()
            _refresh_settings_status()

    tk.Button(top_bar, text="🗑️ Delete", command=_delete_selected_mail, bg=THEME["widget_bg_color"], fg="#ff6666", font=f_sm, padx=8).pack(side=tk.RIGHT, padx=2)
    tk.Button(top_bar, text="🔄 Refresh", command=_refresh_mail_async, bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=f_sm, padx=8).pack(side=tk.RIGHT, padx=2)

    act_bar = tk.Frame(tab_mail, bg=THEME["bg_color"])
    act_bar.pack(fill=tk.X, padx=8, pady=(4, 8))

    def _moderate_selected(action: str):
        if folder_var.get() != "quarantine":
            messagebox.showinfo("Quarantine Action", "Switch to '🛡️ Quarantine' to admit or reject held packets.", parent=dlg)
            return
        sel = item_list.curselection()
        if not sel or sel[0] >= len(current_items):
            return
        q_id = current_items[sel[0]]["id"]
        res = courier.resolve_quarantine_item(q_id, action=action, reason=f"User {action} via P2P Hub")
        if res.get("status") == "error":
            messagebox.showerror("Quarantine Error", res.get("message", "Failed to resolve item."), parent=dlg)
        _load_folder()
        _refresh_settings_status()

    def _import_smp_file():
        fpath = filedialog.askopenfilename(
            parent=dlg,
            title="Import Encrypted Serenity Mail (.smp / .bmb)",
            filetypes=[("Serenity & Brainuke Mail", "*.smp *.bmb"), ("All Files", "*.*")],
        )
        if not fpath:
            return
        try:
            if os.path.getsize(fpath) > 2 * 1024 * 1024:
                messagebox.showerror("Import Error", "File exceeds 2 MB limit.", parent=dlg)
                return
            with open(fpath, "r", encoding="utf-8") as fp:
                raw_b64 = fp.read().strip()
            res = courier.receive_smp_packet(raw_b64)
            _load_folder()
            _refresh_settings_status()
            messagebox.showinfo("Packet Imported", f"Result: {res.get('status')}\nSender: {res.get('sender')}", parent=dlg)
        except Exception as e:
            messagebox.showerror("Import Error", f"Failed to decrypt/verify packet:\n{e}", parent=dlg)

    def _open_u2u_compose(prefill_peer: str = "", prefill_subject: str = ""):
        comp = tk.Toplevel(dlg)
        comp.title("Compose User-to-User (U2U) Message")
        comp.geometry("520x400")
        comp.config(bg=THEME["bg_color"])
        comp.transient(dlg)

        peers = courier.mailbox.list_peers()
        peer_names = [p["display_name"] for p in peers]
        peer_var = tk.StringVar(value=prefill_peer or (peer_names[0] if peer_names else ""))
        subj_var = tk.StringVar(value=prefill_subject)

        row_p = tk.Frame(comp, bg=THEME["bg_color"])
        row_p.pack(fill=tk.X, padx=10, pady=(10, 4))
        tk.Label(row_p, text="To Peer:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=f_lbl, width=9, anchor="w").pack(side=tk.LEFT)
        if peer_names:
            ttk.Combobox(row_p, textvariable=peer_var, values=peer_names, width=38).pack(side=tk.LEFT, fill=tk.X, expand=True)
        else:
            tk.Entry(row_p, textvariable=peer_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT, fill=tk.X, expand=True)

        row_s = tk.Frame(comp, bg=THEME["bg_color"])
        row_s.pack(fill=tk.X, padx=10, pady=4)
        tk.Label(row_s, text="Subject:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=f_lbl, width=9, anchor="w").pack(side=tk.LEFT)
        tk.Entry(row_s, textvariable=subj_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT, fill=tk.X, expand=True)

        body_txt = scrolledtext.ScrolledText(comp, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=("Consolas", 10), height=12)
        body_txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        status_c = tk.Label(comp, text="", bg=THEME["bg_color"], fg="#9a9a9a", font=f_sm)
        status_c.pack(anchor="w", padx=10)

        def _send_u2u():
            p_q = peer_var.get().strip()
            subj = subj_var.get().strip()
            body = body_txt.get("1.0", tk.END).strip()
            if not p_q or not body:
                messagebox.showwarning("Missing Fields", "Peer and message body are required.", parent=comp)
                return
            status_c.config(text="Sending U2U packet...")

            def _bg():
                try:
                    res = courier.dispatch_u2u_message(peer_query=p_q, subject=subj or "(no subject)", body=body)
                except Exception as exc:
                    res = {"status": "error", "message": str(exc)}

                def _done():
                    if not comp.winfo_exists():
                        return
                    if res.get("status") == "error":
                        status_c.config(text=f"Error: {res.get('message')}")
                        messagebox.showerror("U2U Send Error", res.get("message", "Failed"), parent=comp)
                    else:
                        comp.destroy()
                        if dlg.winfo_exists():
                            mail_status_lbl.config(text=f"U2U {res.get('status')}")
                            _load_folder()
                            _refresh_settings_status()

                try:
                    comp.after(0, _done)
                except Exception:
                    pass

            threading.Thread(target=_bg, daemon=True).start()

        tk.Button(comp, text="📨 Send U2U Message", command=_send_u2u, bg=THEME["button_active_color"], fg=THEME["fg_color"], font=f_btn, padx=10, pady=4).pack(pady=(2, 10))

    def _reply_u2u_selected():
        sel = item_list.curselection()
        if not sel or sel[0] >= len(current_items):
            _open_u2u_compose()
            return
        item = current_items[sel[0]]
        sender = item.get("sender_id") or item.get("peer_id") or ""
        subj = str(item.get("subject") or "")
        if subj and not subj.lower().startswith("re:"):
            subj = f"Re: {subj}"
        _open_u2u_compose(prefill_peer=sender, prefill_subject=subj)

    tk.Button(act_bar, text="✉️ Compose U2U", command=_open_u2u_compose, bg=THEME["button_active_color"], fg=THEME["fg_color"], font=f_sm, padx=6).pack(side=tk.LEFT, padx=3)
    tk.Button(act_bar, text="↩️ Reply U2U", command=_reply_u2u_selected, bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=f_sm, padx=6).pack(side=tk.LEFT, padx=3)
    tk.Button(act_bar, text="✔ Admit to Inbox", command=lambda: _moderate_selected("admit"), bg=THEME["widget_bg_color"], fg="#00ff88", font=f_sm, padx=6).pack(side=tk.LEFT, padx=3)
    tk.Button(act_bar, text="✖ Reject", command=lambda: _moderate_selected("reject"), bg=THEME["widget_bg_color"], fg="#ff6666", font=f_sm, padx=6).pack(side=tk.LEFT, padx=3)
    tk.Button(act_bar, text="📥 Import .smp / .bmb", command=_import_smp_file, bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=f_sm, padx=6).pack(side=tk.LEFT, padx=3)
    tk.Button(act_bar, text="📂 Open Dead-Drop", command=lambda: os.startfile(os.path.join(courier.mailbox.mailbox_dir, "DeadDrop")) if hasattr(os, "startfile") else None, bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=f_sm, padx=6).pack(side=tk.RIGHT, padx=3)

    # ------------------------------------------------------------------
    # TAB 2: CONTACTS & PAIRING
    # ------------------------------------------------------------------
    my_lf = tk.LabelFrame(tab_contacts, text="1. Your Serenity Node Identity & Invite URI", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_bold, padx=8, pady=6)
    my_lf.pack(fill=tk.X, padx=8, pady=(8, 6))

    tk.Label(
        my_lf,
        text=(
            f"Peer ID: {ident['peer_id']}\n"
            f"S2S FP : {ident.get('s2s_fp_v2') or ident.get('fp_v2') or ident['fingerprint']}\n"
            f"U2U FP : {ident.get('u2u_fp_v2') or '(none)'}"
        ),
        bg=THEME["bg_color"],
        fg=THEME["fg_color"],
        font=f_sm,
        justify=tk.LEFT,
    ).pack(anchor="w")

    ep_row = tk.Frame(my_lf, bg=THEME["bg_color"])
    ep_row.pack(fill=tk.X, pady=4)
    tk.Label(ep_row, text="Optional Live Endpoint (Tailscale/LAN URL):", bg=THEME["bg_color"], fg=THEME["fg_color"], font=f_sm).pack(side=tk.LEFT)
    _srv_ep = getattr(getattr(app, "p2p_http_server", None), "base_url", "") if app is not None else ""
    ep_var = tk.StringVar(value=str(_srv_ep or ""))
    ep_ent = tk.Entry(ep_row, textvariable=ep_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], width=32)
    ep_ent.pack(side=tk.LEFT, padx=6)

    invite_var = tk.StringVar(value="")
    wan_info_lbl = tk.Label(my_lf, text="", bg=THEME["bg_color"], fg="#9a9a9a", font=f_sm)

    def _regen_invite():
        cfg_local = getattr(app, "config", {}) if app and isinstance(getattr(app, "config", None), dict) else {}
        _orch_lvl = getattr(app, "orchestrator_persona_level", None) if app is not None else None
        _inv_lvl = (
            max(1, min(7, int(_orch_lvl)))
            if isinstance(_orch_lvl, (int, float)) and not isinstance(_orch_lvl, bool)
            else int(cfg_local.get("messaging_default_level", 2))
        )
        uri = CrossStateP2PTransport.generate_invite_code(
            peer_id=ident["peer_id"],
            display_name=ident["display_name"],
            identity_keys=ident,
            endpoint_url=ep_var.get().strip(),
            app_edition=ident.get("app_edition", "SerenityPC-Main"),
            dead_drop_hint=os.path.join(courier.mailbox.mailbox_dir, "DeadDrop"),
            persona_lvl=_inv_lvl,
            identity_display_name=ident["display_name"],
        )
        invite_var.set(uri)

    def _lookup_stun_async():
        wan_info_lbl.config(text="Querying STUN...")

        def _bg():
            wan = CrossStateP2PTransport.discover_wan_endpoint()

            def _ui():
                if not dlg.winfo_exists():
                    return
                if wan:
                    wan_info_lbl.config(text=f"Detected WAN IP:Port = {wan} (for port-forwarding/Tailscale reference)")
                else:
                    wan_info_lbl.config(text="STUN unavailable (offline or blocked).")

            try:
                dlg.after(0, _ui)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()

    _regen_invite()

    tk.Button(ep_row, text="🌐 STUN Check", command=_lookup_stun_async, bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=f_sm).pack(side=tk.LEFT, padx=4)
    wan_info_lbl.pack(anchor="w")

    inv_ent = tk.Entry(my_lf, textvariable=invite_var, bg=THEME["widget_bg_color"], fg="#00ffcc", font=("Consolas", 9))
    inv_ent.pack(fill=tk.X, pady=4)

    def _copy_invite():
        _regen_invite()
        dlg.clipboard_clear()
        dlg.clipboard_append(invite_var.get())
        messagebox.showinfo("Copied", "Your signed 'serenity-peer://v2/' PQC Invite URI has been copied to the clipboard!", parent=dlg)

    tk.Button(my_lf, text="📋 Copy My Invite URI", command=_copy_invite, bg=THEME["widget_bg_color"], fg="#00ffcc", font=f_lbl).pack(anchor="w", pady=2)

    pair_lf = tk.LabelFrame(tab_contacts, text="2. Pair a Friend's Serenity Node (Paste 'serenity-peer://v2/' URI)", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_bold, padx=8, pady=6)
    pair_lf.pack(fill=tk.X, padx=8, pady=6)

    paste_var = tk.StringVar(value="")
    paste_ent = tk.Entry(pair_lf, textvariable=paste_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=("Consolas", 9))
    paste_ent.pack(fill=tk.X, pady=4)

    list_lf = tk.LabelFrame(tab_contacts, text="3. Paired Peers in Address Book", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_bold, padx=8, pady=6)
    list_lf.pack(fill=tk.BOTH, expand=True, padx=8, pady=(6, 8))

    peers_box = tk.Listbox(list_lf, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=("Consolas", 10), height=6)
    peers_box.pack(fill=tk.BOTH, expand=True, pady=4)

    current_peers = []

    def _refresh_peers():
        nonlocal current_peers
        peers_box.delete(0, tk.END)
        current_peers = courier.mailbox.list_peers()
        for p in current_peers:
            ep_txt = p.get("endpoint_url") or (f"DeadDrop:{p['dead_drop_path']}" if p.get("dead_drop_path") else "Outbox")
            s2s_fp = (p.get("s2s_fp_v2") or p.get("fp_v2") or p.get("fingerprint") or "")[:12]
            u2u_fp = (p.get("u2u_fp_v2") or "-")[:12]
            peers_box.insert(
                tk.END,
                f"{p['display_name']} ({p['peer_id']}) | {ep_txt} | S2S:{s2s_fp} U2U:{u2u_fp} | {p['trust_status']}",
            )

    def _do_pair():
        raw = paste_var.get().strip()
        if not raw:
            messagebox.showwarning("Missing URI", "Paste a 'serenity-peer://v2/' invite URI first.", parent=dlg)
            return
        try:
            peer = courier.mailbox.register_peer_from_invite(raw)
            courier.discovery_service.sync_from_mailbox(courier.mailbox)
            paste_var.set("")
            _refresh_peers()
            _refresh_settings_status()
            messagebox.showinfo("Peer Paired", f"Successfully verified and paired with {peer['display_name']} ({peer['peer_id']})!", parent=dlg)
        except Exception as e:
            messagebox.showerror("Pairing Error", f"Invalid or tampered invite URI:\n{e}", parent=dlg)

    def _delete_selected_peer():
        sel = peers_box.curselection()
        if not sel or sel[0] >= len(current_peers):
            messagebox.showinfo("Delete Peer", "Select a paired peer first.", parent=dlg)
            return
        p = current_peers[sel[0]]
        if not messagebox.askyesno("Remove Peer", f"Remove '{p['display_name']}' ({p['peer_id']}) from your address book?", parent=dlg):
            return
        if courier.mailbox.delete_peer(p["peer_id"]):
            courier.discovery_service.sync_from_mailbox(courier.mailbox)
            _refresh_peers()
            _refresh_settings_status()

    dd_row = tk.Frame(list_lf, bg=THEME["bg_color"])
    dd_row.pack(fill=tk.X, pady=(2, 4))
    tk.Label(dd_row, text="Peer Dead-Drop:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=f_sm).pack(side=tk.LEFT)
    dd_path_var = tk.StringVar(value="")
    tk.Entry(dd_row, textvariable=dd_path_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=("Consolas", 9)).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

    def _on_peer_select(event=None):
        sel = peers_box.curselection()
        if sel and sel[0] < len(current_peers):
            dd_path_var.set(current_peers[sel[0]].get("dead_drop_path") or "")

    peers_box.bind("<<ListboxSelect>>", _on_peer_select)

    def _browse_dead_drop():
        chosen = filedialog.askdirectory(parent=dlg, title="Select Peer Dead-Drop Folder")
        if chosen:
            dd_path_var.set(chosen)

    def _save_dead_drop():
        sel = peers_box.curselection()
        if not sel or sel[0] >= len(current_peers):
            messagebox.showinfo("Dead-Drop", "Select a paired peer first.", parent=dlg)
            return
        p = current_peers[sel[0]]
        try:
            courier.mailbox.set_peer_dead_drop(p["peer_id"], dd_path_var.get().strip())
            _refresh_peers()
            messagebox.showinfo("Dead-Drop Saved", f"Dead-Drop updated for {p['display_name']}.", parent=dlg)
        except Exception as exc:
            messagebox.showerror("Dead-Drop Error", str(exc), parent=dlg)

    tk.Button(dd_row, text="📁 Browse", command=_browse_dead_drop, bg=THEME["button_bg_color"], fg=THEME["fg_color"], font=f_sm, padx=6).pack(side=tk.LEFT, padx=2)
    tk.Button(dd_row, text="💾 Save Dead-Drop", command=_save_dead_drop, bg=THEME["button_active_color"], fg=THEME["fg_color"], font=f_sm, padx=6).pack(side=tk.LEFT, padx=2)

    def _sync_local_lvls():
        srv = getattr(app, "p2p_http_server", None) if app is not None else None
        base_url = getattr(srv, "base_url", "") if srv is not None else ""
        courier.mailbox.sync_local_level_peers(base_url)
        courier._refresh_discovery_book()
        _refresh_peers()
        _refresh_settings_status()

    peer_btn_row = tk.Frame(list_lf, bg=THEME["bg_color"])
    peer_btn_row.pack(fill=tk.X)
    tk.Button(pair_lf, text="✔ Verify Signature & Pair Friend", command=_do_pair, bg=THEME["button_active_color"], fg=THEME["fg_color"], font=f_lbl).pack(anchor="w", pady=2)
    tk.Button(peer_btn_row, text="🔄 Refresh Peers", command=_refresh_peers, bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=f_sm, padx=8).pack(side=tk.LEFT, padx=2)
    tk.Button(peer_btn_row, text="🔗 Sync Local Lvls (1-7)", command=_sync_local_lvls, bg=THEME["button_active_color"], fg=THEME["fg_color"], font=f_sm, padx=8).pack(side=tk.LEFT, padx=4)
    tk.Button(peer_btn_row, text="🗑️ Delete Peer", command=_delete_selected_peer, bg=THEME["widget_bg_color"], fg="#ff6666", font=f_sm, padx=8).pack(side=tk.RIGHT, padx=2)

    # ------------------------------------------------------------------
    # TAB 3: MESSAGING SETTINGS
    # ------------------------------------------------------------------
    cfg = getattr(app, "config", {}) if app and isinstance(getattr(app, "config", None), dict) else {}
    hub_lvl_var = tk.IntVar(value=int(cfg.get("messaging_default_level", 2)))
    _hub_gate_init = str(cfg.get("cecilia_escalation_gate", "") or "").strip().lower()
    if not _hub_gate_init and "cecilia_p2p_mode" in cfg:
        _hub_gate_init = {"off": "one_way_mirror", "quarantine_gate": "popup", "direct_throne": "open_gate"}.get(
            str(cfg.get("cecilia_p2p_mode") or "").strip().lower(), "one_way_mirror"
        )
    if _hub_gate_init not in ("one_way_mirror", "prime_portal", "popup", "open_gate"):
        _hub_gate_init = "one_way_mirror"
    hub_gate_var = tk.StringVar(value=_hub_gate_init)
    _exp_init = str(cfg.get("endpoint_exposure", "active_only") or "active_only").strip().lower()
    if _exp_init not in ("active_only", "addressed_lvl", "all_lvls"):
        _exp_init = "active_only"
    hub_exposure_var = tk.StringVar(value=_exp_init)
    hub_wake_var = tk.BooleanVar(value=bool(cfg.get("wake_on_mail", False)))

    def _save_hub_settings(*args):
        if app is not None and hasattr(app, "config") and isinstance(app.config, dict):
            app.config["messaging_default_level"] = int(hub_lvl_var.get())
            _hg = str(hub_gate_var.get()).strip().lower()
            app.config["cecilia_escalation_gate"] = _hg if _hg in ("one_way_mirror", "prime_portal", "popup", "open_gate") else "one_way_mirror"
            app.config.pop("cecilia_p2p_mode", None)
            exp_val = str(hub_exposure_var.get()).strip().lower()
            app.config["endpoint_exposure"] = exp_val if exp_val in ("active_only", "addressed_lvl", "all_lvls") else "active_only"
            app.config["wake_on_mail"] = bool(hub_wake_var.get())
            if hasattr(app, "save_config"):
                try:
                    app.save_config()
                except Exception:
                    pass
        try:
            courier.sync_environment_and_user()
        except Exception:
            pass

    set_lf = tk.LabelFrame(tab_settings, text="Inter-Serenity P2P Courier & Gatekeeper", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_bold, padx=10, pady=8)
    set_lf.pack(fill=tk.X, padx=8, pady=(8, 6))

    tk.Label(set_lf, text="Default P2P Courier & Mail Persona Level:", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_lbl).pack(anchor="w", pady=(2, 4))
    lvl_f = tk.Frame(set_lf, bg=THEME["bg_color"])
    lvl_f.pack(anchor="w", pady=(0, 8))
    for l_val, l_txt in [
        (2, "Lvl 2: Helper (Default)"),
        (3, "Lvl 3: Collaborator"),
        (4, "Lvl 4: Confidant"),
        (5, "Lvl 5: Brains"),
        (6, "Lvl 6: Prime"),
        (7, "Lvl 7: Cecilia"),
    ]:
        tk.Radiobutton(
            lvl_f,
            text=l_txt,
            variable=hub_lvl_var,
            value=l_val,
            command=_save_hub_settings,
            indicatoron=False,
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"],
            activeforeground="#000000",
            font=f_sm,
            padx=6,
        ).pack(side=tk.LEFT, padx=2, pady=1)

    tk.Label(set_lf, text="Cecilia Escalation Gate (Lvl 7):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_lbl).pack(anchor="w", pady=(2, 4))
    gate_f = tk.Frame(set_lf, bg=THEME["bg_color"])
    gate_f.pack(anchor="w", pady=(0, 6))
    for g_val, g_txt in [
        ("one_way_mirror", "One-way mirror (Off)"),
        ("prime_portal", "Prime portal"),
        ("popup", "Confirm Popup"),
        ("open_gate", "Open Gate (On)"),
    ]:
        tk.Radiobutton(
            gate_f,
            text=g_txt,
            variable=hub_gate_var,
            value=g_val,
            command=_save_hub_settings,
            indicatoron=False,
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"],
            activeforeground="#000000",
            font=f_sm,
            padx=6,
        ).pack(side=tk.LEFT, padx=2, pady=1)

    tk.Label(set_lf, text="Endpoint Exposure (S2S / P2P Mail-Call Bypass):", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_lbl).pack(anchor="w", pady=(4, 4))
    exp_f = tk.Frame(set_lf, bg=THEME["bg_color"])
    exp_f.pack(anchor="w", pady=(0, 6))
    for e_val, e_txt in [
        ("active_only", "Active Lvl Only (Default)"),
        ("addressed_lvl", "Addressed Lvl (Mail-Call Bypass)"),
        ("all_lvls", "All Lvls (1-6 + Gated 7)"),
    ]:
        tk.Radiobutton(
            exp_f,
            text=e_txt,
            variable=hub_exposure_var,
            value=e_val,
            command=_save_hub_settings,
            indicatoron=False,
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["electric_blue"],
            activebackground=THEME["electric_blue"],
            activeforeground="#000000",
            font=f_sm,
            padx=6,
        ).pack(side=tk.LEFT, padx=2, pady=1)

    tk.Checkbutton(
        set_lf,
        text="Wake-on-Mail (No-Swap Alert Hook on Inbound .smp)",
        variable=hub_wake_var,
        command=_save_hub_settings,
        bg=THEME["bg_color"],
        fg=THEME["fg_color"],
        selectcolor=THEME["widget_bg_color"],
        activebackground=THEME["bg_color"],
        activeforeground=THEME["electric_blue"],
        font=f_sm,
    ).pack(anchor="w", pady=(2, 4))

    stat_lf = tk.LabelFrame(tab_settings, text="Node & Listener Diagnostics", bg=THEME["bg_color"], fg=THEME["electric_blue"], font=f_bold, padx=10, pady=8)
    stat_lf.pack(fill=tk.X, padx=8, pady=6)
    status_diag_lbl = tk.Label(stat_lf, text="", bg=THEME["bg_color"], fg=THEME["fg_color"], font=("Consolas", 9), justify=tk.LEFT, anchor="w")
    status_diag_lbl.pack(fill=tk.X)

    def _refresh_settings_status():
        try:
            peers = courier.mailbox.list_peers()
            with courier.mailbox._get_connection() as conn:
                unread = conn.execute("SELECT COUNT(*) FROM mailbox_messages WHERE folder='inbox' AND is_read=0").fetchone()[0]
                quar = conn.execute("SELECT COUNT(*) FROM quarantine_sandbox WHERE status='quarantined'").fetchone()[0]
                outq = conn.execute("SELECT COUNT(*) FROM outbox_queue WHERE status='pending'").fetchone()[0]
            srv = getattr(app, "p2p_http_server", None) if app is not None else None
            srv_txt = f"Running ({srv.endpoint_url})" if (srv is not None and srv.is_running) else "Stopped"
            trust = courier.get_trust_status()
            status_diag_lbl.config(
                text=(
                    f"Node ID      : {courier.mailbox.identity['peer_id']}\n"
                    f"72h Gate     : {trust.get('label', '')}\n"
                    f"HTTP Listener: {srv_txt}\n"
                    f"Dead-Drop    : {os.path.join(courier.mailbox.mailbox_dir, 'DeadDrop')}\n"
                    f"Counts       : Peers={len(peers)} | Unread={unread} | Quarantine={quar} | Outbox={outq}"
                )
            )
        except Exception as e:
            status_diag_lbl.config(text=f"Diagnostics unavailable: {e}")

    tk.Button(stat_lf, text="🔄 Refresh Diagnostics", command=_refresh_settings_status, bg=THEME["widget_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"), font=f_sm, padx=8).pack(anchor="w", pady=(6, 0))

    _load_folder()
    _refresh_peers()
    _refresh_settings_status()
    nb.select({"mailbox": 0, "contacts": 1, "settings": 2}.get(initial_tab, 0))
    return dlg


def open_peer_pairing_dialog(parent_win: tk.Widget, app: Any, on_close=None) -> tk.Toplevel:
    """Opens the Unified P2P Hub directly on the Contacts & Pairing tab."""
    return open_p2p_hub_dialog(parent_win, app, initial_tab="contacts", on_close=on_close)


def open_serenity_mailbox_dialog(parent_win: tk.Widget, app: Any, on_close=None) -> tk.Toplevel:
    """Opens the Unified P2P Hub directly on the Mailbox tab."""
    return open_p2p_hub_dialog(parent_win, app, initial_tab="mailbox", on_close=on_close)
