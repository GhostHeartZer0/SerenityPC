import datetime
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable, Dict, List, Optional

STATION_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = STATION_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(STATION_DIR) not in sys.path:
    sys.path.insert(0, str(STATION_DIR))

from crucible.dr_zero_auto import run_automated_dr_zero
from crucible.retrain_recipe import get_monitor_status, run_retrain_recipe
from crucible.pipeline_wizards import (
    GGUFORGE_DIR,
    discover_models,
    discover_sources,
    ensure_run_dir,
    harvest_qa_pairs,
    run_verification_eval,
)
from crucible.test_bank_builder import CUSTOM_TEST_BANK_DISCLAIMER, DB_SETTING_KEYS
from System.skills_registry import SlashSkillPopup, show_skill_tree_popup
from trainers.dense_qlora_grpo import DEFAULT_TARGET_MODULES, run_dense_training
from trainers.moe_attention_surgeon import MoeAttentionSurgeon
from cartridges.game_assistants.gamerenity_core import (
    GamerenityCaptureConfig,
    GamerenityCaptureEngine,
    GamerenityIndicator,
)

# Dark Palette
BG = "#12141a"
PANEL = "#1b1f29"
CARD = "#212634"
INPUT_BG = "#252b3b"
FG = "#e2e8f0"
MUTED = "#94a3b8"
ACCENT = "#00e5ff"
WARN_BG = "#3a2612"
WARN_FG = "#ffb74d"
OK_FG = "#4ade80"
ERR_FG = "#f87171"


class _QueueWriter:
    """Thread-safe stream tee forwarding writes into a UI log queue."""

    def __init__(self, log_queue: queue.Queue, orig_stream: Any):
        self.log_queue = log_queue
        self.orig_stream = orig_stream

    def write(self, msg: str) -> None:
        if msg:
            self.log_queue.put(msg)
        if self.orig_stream:
            try:
                self.orig_stream.write(msg)
            except Exception:
                pass

    def flush(self) -> None:
        if self.orig_stream:
            try:
                self.orig_stream.flush()
            except Exception:
                pass


class TrainingStationApp(tk.Tk):
    """Dark-themed Tkinter GUI for Training Station with separate Wringer Benchmark Area."""

    def __init__(self, station: Any):
        super().__init__()
        self.station = station
        self.config_path = str(STATION_DIR / "station_config.json")
        self.title("SerenityPC — Training Station & Wringer Studio")
        self.geometry("1280x860")
        self.minsize(1040, 720)
        self.configure(bg=BG)

        self._log_queue: queue.Queue = queue.Queue()
        self._orig_stdout = sys.stdout
        self._orig_stderr = sys.stderr
        sys.stdout = _QueueWriter(self._log_queue, self._orig_stdout)
        sys.stderr = _QueueWriter(self._log_queue, self._orig_stderr)

        self._gamerenity_indicator: Optional[GamerenityIndicator] = None
        self._gamerenity_engine: Optional[GamerenityCaptureEngine] = None
        self._auto_suggestions: List[Dict[str, Any]] = []
        self._settings_vars: Dict[str, Any] = {}
        self._db_status_labels: Dict[str, tk.Label] = {}
        self._nl_llm: Any = None
        self._nl_llm_path: str = ""
        self._nl_messages: List[Dict[str, str]] = []
        self._nl_prompt_history: List[str] = []
        self._nl_hist_idx: int = -1
        self._nl_last_reply: str = ""
        self._nl_stop_flag: bool = False
        self._nl_busy: bool = False

        self._apply_dark_theme()
        self._build_layout()
        self.refresh_all_views()
        self.after(100, self._drain_logs)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self) -> None:
        self._nl_stop_flag = True
        if self._gamerenity_engine is not None:
            try:
                self._gamerenity_engine.stop()
            except Exception:
                pass
        if self._gamerenity_indicator is not None:
            try:
                self._gamerenity_indicator.close()
            except Exception:
                pass
        self._action_nl_unload(silent=True)
        sys.stdout = self._orig_stdout
        sys.stderr = self._orig_stderr
        self.destroy()

    def _apply_dark_theme(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, fieldbackground=INPUT_BG, bordercolor="#334155")
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG, font=("Segoe UI", 9))
        style.configure("Header.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI", 12, "bold"))
        style.configure("Sub.TLabel", background=PANEL, foreground=FG, font=("Segoe UI", 9, "bold"))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=[12, 6], font=("Segoe UI", 9, "bold"))
        style.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", ACCENT)])
        style.configure("TButton", background=CARD, foreground=FG, padding=[10, 5], font=("Segoe UI", 9, "bold"))
        style.map("TButton", background=[("active", "#2d3548")])
        style.configure("Accent.TButton", background="#0891b2", foreground="#ffffff", padding=[10, 5], font=("Segoe UI", 9, "bold"))
        style.map("Accent.TButton", background=[("active", "#06b6d4")])
        style.configure("TLabelframe", background=PANEL, foreground=ACCENT, bordercolor="#334155")
        style.configure("TLabelframe.Label", background=PANEL, foreground=ACCENT, font=("Segoe UI", 9, "bold"))
        style.configure("TCheckbutton", background=PANEL, foreground=FG)
        style.configure("TEntry", fieldbackground=INPUT_BG, foreground=FG, insertcolor=FG)
        style.configure("TCombobox", fieldbackground=INPUT_BG, foreground=FG, background=CARD)
        style.configure("Treeview", background=INPUT_BG, fieldbackground=INPUT_BG, foreground=FG, rowheight=22)
        style.configure("Treeview.Heading", background=CARD, foreground=ACCENT, font=("Segoe UI", 9, "bold"))

    def _build_layout(self) -> None:
        # Top Header Bar
        hdr = tk.Frame(self, bg=PANEL, padx=12, pady=8)
        hdr.pack(fill="x")
        tk.Label(hdr, text="SERENITY PC // TRAINING STATION", bg=PANEL, fg=ACCENT, font=("Segoe UI", 13, "bold")).pack(side="left")

        self.status_badge_var = tk.StringVar(value="Loading status...")
        tk.Label(hdr, textvariable=self.status_badge_var, bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=18)

        ttk.Button(hdr, text="Save Config", style="Accent.TButton", command=self._save_settings_from_ui).pack(side="right", padx=4)
        ttk.Button(hdr, text="Refresh Status", command=self.refresh_all_views).pack(side="right", padx=4)
        ttk.Button(hdr, text="Skill Tree", command=self._open_skill_tree).pack(side="right", padx=4)

        # Slash / NL Command Bar
        cmd_bar = tk.Frame(self, bg=CARD, padx=12, pady=5)
        cmd_bar.pack(fill="x")
        tk.Label(cmd_bar, text="Command / Skill ('/'):", bg=CARD, fg=ACCENT, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.nl_cmd_var = tk.StringVar()
        self.nl_cmd_entry = ttk.Entry(cmd_bar, textvariable=self.nl_cmd_var)
        self.nl_cmd_entry.pack(side="left", fill="x", expand=True, padx=8)
        self._slash_popup = SlashSkillPopup(self.nl_cmd_entry, scope="station")
        self.nl_cmd_entry.bind("<KeyPress>", self._on_cmd_keypress)
        ttk.Button(cmd_bar, text="Run", style="Accent.TButton", command=self._dispatch_station_command).pack(side="left")

        # Main Split: Notebook + Bottom Console
        paned = tk.PanedWindow(self, orient="vertical", bg=BG, sashwidth=6, sashrelief="flat")
        paned.pack(fill="both", expand=True, padx=8, pady=6)

        self.notebook = ttk.Notebook(paned)
        paned.add(self.notebook, stretch="always")

        self.tab_harvesters = ttk.Frame(self.notebook)
        self.tab_test_banks = ttk.Frame(self.notebook)
        self.tab_crucible = ttk.Frame(self.notebook)
        self.tab_wringer = ttk.Frame(self.notebook)
        self.tab_settings = ttk.Frame(self.notebook)
        self.tab_nl_chat = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_harvesters, text="1. Harvesters & Gamerenity")
        self.notebook.add(self.tab_test_banks, text="2. Custom Test Bank Studio")
        self.notebook.add(self.tab_crucible, text="3. Crucible & Trainers Forge")
        self.notebook.add(self.tab_wringer, text="4. Wringer Benchmark Area")
        self.notebook.add(self.tab_settings, text="5. Settings & Outlined Databases")
        self.notebook.add(self.tab_nl_chat, text="6. NL Chatbox & Prompt Lab")

        self._build_harvesters_tab()
        self._build_test_banks_tab()
        self._build_crucible_tab()
        self._build_wringer_tab()
        self._build_settings_tab()
        self._build_nl_chat_tab()

        # Bottom Live Console
        log_frame = ttk.LabelFrame(paned, text="Live Console & Task Output")
        paned.add(log_frame, height=190)

        bar = tk.Frame(log_frame, bg=PANEL)
        bar.pack(fill="x", padx=6, pady=(2, 0))
        self.task_status_var = tk.StringVar(value="Idle")
        tk.Label(bar, textvariable=self.task_status_var, bg=PANEL, fg=ACCENT, font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Button(bar, text="Clear Log", command=self._clear_log).pack(side="right")

        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=8, bg="#0b0d12", fg="#cbd5e1", insertbackground=FG,
            font=("Consolas", 9), relief="flat", state="disabled"
        )
        self.log_text.pack(fill="both", expand=True, padx=6, pady=6)

    # ---------------- Logging & Thread Helpers ----------------
    def _drain_logs(self) -> None:
        chunks = []
        while not self._log_queue.empty():
            try:
                chunks.append(self._log_queue.get_nowait())
            except queue.Empty:
                break
        if chunks:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "".join(chunks))
            if self._cfg_ui("auto_scroll_logs", True):
                self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.after(100, self._drain_logs)

    def _open_skill_tree(self) -> None:
        def _insert(cmd: str) -> None:
            self.nl_cmd_var.set(cmd)
            self.nl_cmd_entry.focus_set()
            self.nl_cmd_entry.icursor("end")
        show_skill_tree_popup(self, scope="station", on_insert=_insert)

    def _on_cmd_keypress(self, event: tk.Event) -> Optional[str]:
        if getattr(self, "_slash_popup", None) and self._slash_popup.handle_key(event):
            return "break"
        if event.keysym in ("Return", "KP_Enter"):
            self._dispatch_station_command()
            return "break"
        return None

    def _dispatch_station_command(self) -> None:
        raw = self.nl_cmd_var.get().strip()
        if not raw:
            return
        parts = raw.split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        self.nl_cmd_var.set("")

        if cmd in ("/skills", "/tree"):
            self._open_skill_tree()
        elif cmd == "/status":
            self.refresh_all_views()
            print("[*] Station status refreshed.")
        elif cmd == "/suggest":
            self.notebook.select(self.tab_test_banks)
            self._action_auto_suggest()
        elif cmd == "/testbank":
            if arg:
                self.notebook.select(self.tab_nl_chat)
                self.nl_sys_preset_cb.set("Test Bank Proposer")
                self._apply_nl_sys_preset()
                self.nl_chat_input.delete("1.0", "end")
                self.nl_chat_input.insert("1.0", f"Create a passable Wringer custom test bank JSON for: {arg}")
                self._action_nl_send()
            else:
                self.notebook.select(self.tab_test_banks)
                print("[*] Switched to Custom Test Bank Studio.")
        elif cmd == "/overlay":
            self.notebook.select(self.tab_test_banks)
            if arg:
                self.ov_levels_var.set(arg)
            print(f"[*] Switched to Overlay Editor (levels='{arg}').")
        elif cmd == "/wringer":
            self.notebook.select(self.tab_wringer)
            if arg:
                self.wr_levels_var.set(arg)
            print(f"[*] Switched to Wringer Benchmark Area (levels='{arg}').")
        elif cmd == "/harvest":
            self.notebook.select(self.tab_harvesters)
            print("[*] Switched to Harvesters & Gamerenity.")
        elif cmd in ("/recipe", "/train"):
            self._orchestrate_recipe_prompt(arg or "genshin gemma-3-270m-doctored 85%")
        elif cmd == "/upscale":
            self._orchestrate_upscale_prompt(arg or "gemma-3-270m-doctored layers=28")
        elif cmd == "/scan":
            def _work_scan():
                from crucible.resonant_scanner import scan_resonant_repository
                res = scan_resonant_repository("S:/LLM")
                print(f"[Scan] Found {len(res)} models:")
                for m in res[:10]:
                    print(f"  - {m['name']} | ~{m['est_params_m']}M | {m['resonant_band']} | mm={m['is_multimodal']}")
            self._run_bg("Resonant Scan", _work_scan)
        elif cmd == "/moe":
            def _work_moe():
                from trainers.moe_upcycler import run_moe_upcycle
                dry = "dry" in (arg or "").lower()
                res = run_moe_upcycle(self.config_path, "S:/LLM/Training_Isolated/gemma-3-270m-it-Doctored-28L", {}, str(GGUFORGE_DIR / "moe_upcycle"), dry_run=dry, log_cb=print)
                print(f"[MoE] {res.get('status')} -> {res.get('output_gguf')}")
            self._run_bg("MoE Upcycler", _work_moe)
        elif cmd == "/verify":
            self._orchestrate_verify_prompt(arg)
        elif cmd == "/monitor":
            self._orchestrate_monitor_prompt(arg)
        else:
            low = raw.lower()
            if any(k in low for k in ("retrain", "post-train", "posttrain", "train ", "recipe")):
                self._orchestrate_recipe_prompt(raw)
            elif any(k in low for k in ("verify", "benchmark", "wringer", "eval ")):
                self._orchestrate_verify_prompt(raw)
            elif any(k in low for k in ("monitor", "progress", "watch", "status")):
                self._orchestrate_monitor_prompt(raw)
            else:
                self.notebook.select(self.tab_nl_chat)
                self.nl_chat_input.delete("1.0", "end")
                self.nl_chat_input.insert("1.0", raw)
                self._action_nl_send()

    def _orchestrate_recipe_prompt(self, text: str) -> None:
        low = text.lower()
        if "fluff_trim" in low or ("fluff" in low and "420m" in low):
            from crucible.retrain_recipe import run_recipe_preset
            dry = "dry" in low
            skip_wr = "no-wringer" in low or "skip-wringer" in low
            self.notebook.select(self.tab_crucible)
            def _work_preset():
                summary = run_recipe_preset(
                    self.config_path,
                    preset_name="fluff_trim_420m",
                    dry_run=dry,
                    skip_wringer=skip_wr,
                    log_cb=print,
                )
                print(f"[+] Preset finished: {summary.get('status')} | lora={summary.get('lora_gguf')} | verdict={summary.get('gate', {}).get('verdict')}")
            self._run_bg("Preset (fluff_trim_420m)", _work_preset)
            return

        domain = "genshin" if "genshin" in low else ("nms" if "nms" in low else ("div2" if "div2" in low else "genshin"))
        model = "gemma-3-270m-doctored"
        for cand in (self.station.config.get("models", {}).get("safetensors_sources") or {}):
            if cand.lower() in low:
                model = cand
                break
        m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
        target_pct = float(m_pct.group(1)) if m_pct else 85.0
        m_cyc = re.search(r"(?:cycles?=(\d+)|(\d+)\s*(?:cycle|cycles|iter|iterations))", low)
        max_cycles = int(m_cyc.group(1) or m_cyc.group(2)) if m_cyc else 12
        m_quant = re.search(r"\bquant=([a-z0-9_]+)\b|\b(Q[2-8]_[A-Z0-9_]+|F16|BF16)\b", text, re.IGNORECASE)
        quant_type = (m_quant.group(1) or m_quant.group(2)).upper() if m_quant else "Q4_K_M"
        m_pairs = re.search(r"\bpairs=(\d+)\b", low)
        pairs_per_cycle = int(m_pairs.group(1)) if m_pairs else 80
        m_comp = re.search(r"\bcomp=(\d+)\b", low)
        max_comp = int(m_comp.group(1)) if m_comp else 512
        m_ep = re.search(r"\bepochs?=(\d+(?:\.\d+)?)\b", low)
        sft_epochs = float(m_ep.group(1)) if m_ep else 3.0
        m_lr = re.search(r"\bsft-lr=([0-9eE.\-]+)\b", low)
        sft_lr = float(m_lr.group(1)) if m_lr else None
        grpo_only = "grpo-only" in low
        use_sft = not grpo_only
        use_grpo = ("no-grpo" not in low) or grpo_only
        cleanup = "keep" not in low
        dry = "dry" in low

        self.notebook.select(self.tab_crucible)
        def _work():
            summary = run_retrain_recipe(
                self.config_path,
                domain=domain,
                base_model=model,
                target_pct=target_pct,
                max_cycles=max_cycles,
                pairs_per_cycle=pairs_per_cycle,
                max_completion_len=max_comp,
                sft_epochs=sft_epochs,
                sft_lr=sft_lr,
                quant_type=quant_type,
                use_sft=use_sft,
                use_grpo=use_grpo,
                cleanup_intermediates=cleanup,
                dry_run=dry,
                log_cb=print,
            )
            print(f"[+] Recipe finished: {summary.get('stop_reason')} | best={summary.get('best_pct')}% | gguf={summary.get('best_gguf')}")
        self._run_bg(f"Recipe ({domain}/{model})", _work)

    def _orchestrate_upscale_prompt(self, text: str) -> None:
        low = text.lower()
        sf_map = self.station.config.get("models", {}).get("safetensors_sources") or {}
        model_key = "gemma-3-270m-doctored"
        for cand in sf_map:
            if cand.lower() in low:
                model_key = cand
                break
        src_dir = str(sf_map.get(model_key, model_key))
        m_l = re.search(r"\blayers?=(\d+)\b", low)
        layers = int(m_l.group(1)) if m_l else 28
        out_dir = str(Path(src_dir).parent / f"{Path(src_dir).name}-{layers}L")
        py_exe = str((self.station.config.get("runtimes") or {}).get("unsloth_python") or sys.executable)
        script = str(STATION_DIR / "trainers" / "depth_upscaler.py")

        def _work():
            proc = subprocess.run([py_exe, script, "--src", src_dir, "--out", out_dir, "--layers", str(layers)], capture_output=True, text=True)
            if proc.returncode != 0:
                print(f"[-] Upscale failed: {(proc.stderr or proc.stdout)[-500:]}")
            else:
                print(f"[+] Upscaled {model_key} -> {out_dir}\n{proc.stdout.strip()}")
        self._run_bg(f"Upscale ({model_key}->{layers}L)", _work)

    def _orchestrate_verify_prompt(self, text: str) -> None:
        st = get_monitor_status()
        cand = text.strip() if text and os.path.exists(text.strip()) else st.get("best_gguf", "")
        if not cand or not os.path.exists(cand):
            self.notebook.select(self.tab_wringer)
            print("[*] Switched to Wringer Benchmark Area (no active recipe GGUF found yet).")
            return
        run_dir = Path(st.get("run_dir", ""))
        verifies = sorted(run_dir.glob("cycle_*/qa_verify.jsonl")) if run_dir.exists() else []
        if not verifies:
            self.notebook.select(self.tab_wringer)
            print(f"[*] Switched to Wringer Area. Candidate ready: {cand}")
            return
        def _work():
            res = run_verification_eval(str(verifies[-1]), cand, cand, dry_run=False)
            print(f"[+] Verify ({Path(cand).name}): {res.get('cand_pct')}% across {res.get('count')} items")
        self._run_bg("Verify Candidate", _work)

    def _orchestrate_monitor_prompt(self, text: str) -> None:
        low = text.lower()
        if "stop" in low:
            self._monitor_watching = False
            print("[*] Monitor watch stopped.")
            return
        st = get_monitor_status()
        print(f"[Monitor] status={st.get('status')} | cycle={st.get('current_cycle')}/{st.get('max_cycles')} | stage={st.get('stage')} | best={st.get('best_pct')}% / target={st.get('target_pct')}% | updated={st.get('updated_at', '-')}")
        if "watch" in low and not getattr(self, "_monitor_watching", False):
            self._monitor_watching = True
            self._monitor_watch_tick()

    def _monitor_watch_tick(self) -> None:
        if not getattr(self, "_monitor_watching", False):
            return
        st = get_monitor_status()
        print(f"[Monitor] {st.get('status')} | c{st.get('current_cycle')}/{st.get('max_cycles')} {st.get('stage')} | best={st.get('best_pct')}%")
        if st.get("status") in ("completed", "error", "idle"):
            self._monitor_watching = False
            return
        self.after(5000, self._monitor_watch_tick)

    def _bind_mousewheel(self, canvas: tk.Canvas, container: tk.Widget) -> None:
        def _on_wheel(event: tk.Event) -> None:
            delta = -1 * int(event.delta / 120) if event.delta else 0
            if delta:
                canvas.yview_scroll(delta, "units")

        def _enter(_e: tk.Event) -> None:
            canvas.bind_all("<MouseWheel>", _on_wheel)

        def _leave(_e: tk.Event) -> None:
            canvas.unbind_all("<MouseWheel>")

        container.bind("<Enter>", _enter, add="+")
        container.bind("<Leave>", _leave, add="+")
        canvas.bind("<Enter>", _enter, add="+")
        canvas.bind("<Leave>", _leave, add="+")

    def _make_scrollable_tab(self, parent_tab: tk.Widget) -> tk.Frame:
        canvas = tk.Canvas(parent_tab, bg=BG, highlightthickness=0)
        vbar = ttk.Scrollbar(parent_tab, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG, padx=8, pady=8)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        canvas.configure(yscrollcommand=vbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        self._bind_mousewheel(canvas, inner)
        return inner

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _run_bg(self, label: str, fn: Callable[[], Any], on_done: Optional[Callable[[Any], None]] = None) -> None:
        self.task_status_var.set(f"Running: {label}...")
        print(f"\n[*] Started: {label}")

        def _worker():
            try:
                res = fn()
                self.after(0, lambda: self.task_status_var.set(f"Done: {label}"))
                if on_done:
                    self.after(0, lambda: on_done(res))
            except Exception as exc:
                print(f"[-] Error in {label}: {exc}")
                self.after(0, lambda: self.task_status_var.set(f"Error: {label}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _cfg_ui(self, key: str, default: Any) -> Any:
        return self.station.config.get("ui", {}).get(key, default)

    def _cfg_wringer(self, key: str, default: Any) -> Any:
        return self.station.config.get("wringer", {}).get(key, default)

    def _resolve_path(self, raw: str) -> Path:
        p = Path(raw)
        return p if p.is_absolute() else (PROJECT_ROOT / p)

    # ---------------- Tab 1: Harvesters & Gamerenity ----------------
    def _build_harvesters_tab(self) -> None:
        root = self._make_scrollable_tab(self.tab_harvesters)
        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        # Left Top: Kiwix ZIM Harvester
        zim_lf = ttk.LabelFrame(root, text="Kiwix ZIM Archive Harvester")
        zim_lf.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 6))

        self.zim_listbox = tk.Listbox(zim_lf, height=7, bg=INPUT_BG, fg=FG, selectbackground="#0891b2", exportselection=False)
        self.zim_listbox.pack(fill="both", expand=True, padx=6, pady=6)

        z_ctrl = tk.Frame(zim_lf, bg=PANEL)
        z_ctrl.pack(fill="x", padx=6, pady=(0, 6))
        tk.Label(z_ctrl, text="Max Samples:", bg=PANEL, fg=FG).pack(side="left")
        self.zim_samples_var = tk.IntVar(value=int(self._cfg_ui("zim_max_samples", 50)))
        tk.Spinbox(z_ctrl, from_=1, to=5000, width=6, textvariable=self.zim_samples_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=4)
        tk.Label(z_ctrl, text="Min Len:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 0))
        self.zim_minlen_var = tk.IntVar(value=int(self._cfg_ui("zim_min_sample_len", 150)))
        tk.Spinbox(z_ctrl, from_=20, to=2000, width=6, textvariable=self.zim_minlen_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=4)
        self.zim_images_var = tk.BooleanVar(value=False)
        tk.Checkbutton(z_ctrl, text="Imgs", variable=self.zim_images_var, bg=PANEL, fg=FG, selectcolor=INPUT_BG, activebackground=PANEL, activeforeground=FG).pack(side="left", padx=(6, 2))
        ttk.Button(z_ctrl, text="Harvest ZIM Samples", style="Accent.TButton", command=self._action_harvest_zim).pack(side="right")
        ttk.Button(z_ctrl, text="Sync Game ZIMs", command=self._action_sync_zims).pack(side="right", padx=(0, 6))

        # Right Top: DMN Dream & Antigravity Coding Harvesters
        dmn_lf = ttk.LabelFrame(root, text="DMN Dream & Antigravity Coding Harvesters")
        dmn_lf.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 6))

        d_row1 = tk.Frame(dmn_lf, bg=PANEL)
        d_row1.pack(fill="x", padx=6, pady=6)
        tk.Label(d_row1, text="Vault Limit:", bg=PANEL, fg=FG).pack(side="left")
        self.vault_limit_var = tk.IntVar(value=int(self._cfg_ui("vault_insight_limit", 50)))
        tk.Spinbox(d_row1, from_=1, to=500, width=5, textvariable=self.vault_limit_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=4)
        tk.Label(d_row1, text="RLHF Min Rating:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 0))
        self.rlhf_rating_var = tk.IntVar(value=int(self._cfg_ui("rlhf_min_rating", -1)))
        tk.Spinbox(d_row1, from_=-5, to=5, width=4, textvariable=self.rlhf_rating_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=4)
        tk.Label(d_row1, text="Git Commits:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 0))
        self.git_commits_var = tk.IntVar(value=int(self._cfg_ui("git_max_commits", 25)))
        tk.Spinbox(d_row1, from_=1, to=500, width=5, textvariable=self.git_commits_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=4)

        d_btns = tk.Frame(dmn_lf, bg=PANEL)
        d_btns.pack(fill="x", padx=6, pady=4)
        ttk.Button(d_btns, text="Preview Vault Insights", command=self._action_preview_vault).pack(side="left", padx=2)
        ttk.Button(d_btns, text="Preview RLHF Misses", command=self._action_preview_rlhf).pack(side="left", padx=2)
        ttk.Button(d_btns, text="Export Dream JSONL", style="Accent.TButton", command=self._action_export_dreams).pack(side="left", padx=2)
        ttk.Button(d_btns, text="Export Coding JSONL", style="Accent.TButton", command=self._action_export_coding).pack(side="left", padx=2)

        self.harvester_preview = scrolledtext.ScrolledText(dmn_lf, height=5, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.harvester_preview.pack(fill="both", expand=True, padx=6, pady=6)

        # Bottom Full Width: Game Lore Harvester & Gamerenity Manager
        game_lf = ttk.LabelFrame(root, text="Game Lore Compiler & Gamerenity Guide Manager")
        game_lf.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(4, 0))

        g_top = tk.Frame(game_lf, bg=PANEL)
        g_top.pack(fill="x", padx=6, pady=6)
        tk.Label(g_top, text="Guide Folder:", bg=PANEL, fg=FG).pack(side="left")
        self.guide_folder_var = tk.StringVar(value=self.station.config.get("directories", {}).get("game_lore_dir", ""))
        ttk.Entry(g_top, textvariable=self.guide_folder_var, width=38).pack(side="left", padx=4)
        ttk.Button(g_top, text="Browse", command=lambda: self._browse_dir(self.guide_folder_var)).pack(side="left", padx=2)
        tk.Label(g_top, text="Game ID:", bg=PANEL, fg=FG).pack(side="left", padx=(8, 2))
        self.guide_game_id_var = tk.StringVar(value="general")
        ttk.Entry(g_top, textvariable=self.guide_game_id_var, width=16).pack(side="left", padx=2)
        tk.Label(g_top, text="Pause(s):", bg=PANEL, fg=FG).pack(side="left", padx=(6, 2))
        self.guide_pause_var = tk.DoubleVar(value=float(self._cfg_ui("guide_rate_limit_s", 0.05)))
        tk.Spinbox(g_top, from_=0.0, to=2.0, increment=0.05, width=5, textvariable=self.guide_pause_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g_top, text="Max Files:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 2))
        self.guide_max_files_var = tk.IntVar(value=int(self._cfg_ui("guide_max_files", 100)))
        tk.Spinbox(g_top, from_=1, to=2000, width=5, textvariable=self.guide_max_files_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        ttk.Button(g_top, text="Compile Guides", style="Accent.TButton", command=self._action_compile_guides).pack(side="right")

        g_mid = tk.Frame(game_lf, bg=PANEL)
        g_mid.pack(fill="x", padx=6, pady=4)
        tk.Label(g_mid, text="Compiled Game:", bg=PANEL, fg=FG).pack(side="left")
        self.gamerenity_game_cb = ttk.Combobox(g_mid, width=18, state="readonly")
        self.gamerenity_game_cb.pack(side="left", padx=4)
        tk.Label(g_mid, text="Category:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 2))
        cats = self.station.config.get("gamerenity", {}).get("categories", ["rules", "controls", "combat", "flight", "exploration", "economy_crafting", "lore_quest", "builds_loadouts"])
        self.gamerenity_cat_cb = ttk.Combobox(g_mid, values=cats, width=18, state="readonly")
        if cats:
            self.gamerenity_cat_cb.current(0)
        self.gamerenity_cat_cb.pack(side="left", padx=4)
        ttk.Button(g_mid, text="View Category", command=self._action_view_gamerenity).pack(side="left", padx=3)
        ttk.Button(g_mid, text="Game Breakdown", command=self._action_game_breakdown).pack(side="left", padx=3)
        ttk.Button(g_mid, text="Toggle Capturing State", command=self._action_toggle_capturing).pack(side="right", padx=2)
        ttk.Button(g_mid, text="Launch Corner Overlay", command=self._action_launch_overlay).pack(side="right", padx=2)
        ttk.Button(g_mid, text="Open Gamerenity UI", style="Accent.TButton", command=self._action_open_gamerenity_ui).pack(side="right", padx=2)

        self.gamerenity_output = scrolledtext.ScrolledText(game_lf, height=8, bg=INPUT_BG, fg=FG, font=("Consolas", 9), relief="flat")
        self.gamerenity_output.pack(fill="both", expand=True, padx=6, pady=6)

    # ---------------- Tab 2: Custom Test Bank Studio ----------------
    def _build_test_banks_tab(self) -> None:
        root = self._make_scrollable_tab(self.tab_test_banks)

        # Required Disclaimer Banner
        warn = tk.Label(
            root, text=CUSTOM_TEST_BANK_DISCLAIMER, bg=WARN_BG, fg=WARN_FG,
            font=("Segoe UI", 9, "bold"), wraplength=1180, justify="left", padx=10, pady=8
        )
        warn.pack(fill="x", pady=(0, 8))

        # Auto-Suggest Section
        as_lf = ttk.LabelFrame(root, text="Auto-Suggest Test Structures from Outlined Databases")
        as_lf.pack(fill="both", expand=True, pady=(0, 8))

        as_bar = tk.Frame(as_lf, bg=PANEL)
        as_bar.pack(fill="x", padx=6, pady=6)
        ttk.Button(as_bar, text="Auto-Suggest from Outlined DBs", style="Accent.TButton", command=self._action_auto_suggest).pack(side="left")
        ttk.Button(as_bar, text="Apply Selected Suggestion", command=self._action_apply_suggestion).pack(side="left", padx=6)
        ttk.Button(as_bar, text="Open DB Setup (Settings)", command=lambda: self.notebook.select(self.tab_settings)).pack(side="right")

        cols = ("id", "source_type", "title", "levels", "estimated_prompts", "direction")
        self.suggest_tree = ttk.Treeview(as_lf, columns=cols, show="headings", height=6)
        for c, w in [("id", 150), ("source_type", 90), ("title", 250), ("levels", 110), ("estimated_prompts", 90), ("direction", 360)]:
            self.suggest_tree.heading(c, text=c.replace("_", " ").title())
            self.suggest_tree.column(c, width=w)
        self.suggest_tree.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # Shared Sources Section
        bld_lf = ttk.LabelFrame(root, text="Shared Sources (ZIMs, Outlined DBs & Direction)")
        bld_lf.pack(fill="x", pady=(0, 8))

        grid = tk.Frame(bld_lf, bg=PANEL)
        grid.pack(fill="x", padx=8, pady=6)
        grid.columnconfigure(1, weight=1)

        tk.Label(grid, text="ZIM Archives (Multi-select):", bg=PANEL, fg=FG).grid(row=0, column=0, sticky="nw", pady=2)
        self.tb_zim_listbox = tk.Listbox(grid, selectmode="multiple", height=4, bg=INPUT_BG, fg=FG, selectbackground="#0891b2", exportselection=False)
        self.tb_zim_listbox.grid(row=0, column=1, sticky="ew", padx=6, pady=2)

        tk.Label(grid, text="Extra Outlined DBs:", bg=PANEL, fg=FG).grid(row=1, column=0, sticky="w", pady=3)
        extra_frame = tk.Frame(grid, bg=PANEL)
        extra_frame.grid(row=1, column=1, sticky="w", padx=6)
        self.tb_use_vault_var = tk.BooleanVar(value=False)
        self.tb_use_rlhf_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(extra_frame, text="DMN Semantic Vault", variable=self.tb_use_vault_var).pack(side="left", padx=4)
        ttk.Checkbutton(extra_frame, text="RLHF Misses", variable=self.tb_use_rlhf_var).pack(side="left", padx=4)
        tk.Label(extra_frame, text="User Guide Game:", bg=PANEL, fg=FG).pack(side="left", padx=(10, 4))
        self.tb_guide_game_cb = ttk.Combobox(extra_frame, width=16, state="readonly")
        self.tb_guide_game_cb.pack(side="left")

        tk.Label(grid, text="Custom Direction / Focus:", bg=PANEL, fg=FG).grid(row=2, column=0, sticky="w", pady=3)
        self.tb_direction_var = tk.StringVar()
        ttk.Entry(grid, textvariable=self.tb_direction_var).grid(row=2, column=1, sticky="ew", padx=6, pady=3)

        # Clearly Separated: Standalone Custom Test Bank vs Wringer Overlay / Alt-Level Editor
        split = tk.Frame(root, bg=BG)
        split.pack(fill="x")
        split.columnconfigure(0, weight=1)
        split.columnconfigure(1, weight=1)

        # A. Entirely Custom Test Bank (Standalone)
        ctb_lf = ttk.LabelFrame(split, text="A. Entirely Custom Test Bank (Standalone)")
        ctb_lf.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        ctb_g = tk.Frame(ctb_lf, bg=PANEL)
        ctb_g.pack(fill="both", expand=True, padx=8, pady=8)
        ctb_g.columnconfigure(1, weight=1)

        tk.Label(ctb_g, text="Desired Level Count:", bg=PANEL, fg=FG).grid(row=0, column=0, sticky="w", pady=3)
        cnt_row = tk.Frame(ctb_g, bg=PANEL)
        cnt_row.grid(row=0, column=1, sticky="w", padx=6, pady=3)
        self.tb_level_count_var = tk.IntVar(value=int(self._cfg_ui("default_level_count", 3)))
        tk.Spinbox(cnt_row, from_=1, to=50, width=6, textvariable=self.tb_level_count_var, bg=INPUT_BG, fg=FG).pack(side="left")
        tk.Label(cnt_row, text="(generates lvl1..lvlN)", bg=PANEL, fg=MUTED).pack(side="left", padx=6)

        tk.Label(ctb_g, text="Custom Level Names (csv):", bg=PANEL, fg=FG).grid(row=1, column=0, sticky="w", pady=3)
        self.tb_custom_levels_var = tk.StringVar()
        ttk.Entry(ctb_g, textvariable=self.tb_custom_levels_var).grid(row=1, column=1, sticky="ew", padx=6, pady=3)

        tk.Label(ctb_g, text="Bank Name:", bg=PANEL, fg=FG).grid(row=2, column=0, sticky="w", pady=3)
        out_row = tk.Frame(ctb_g, bg=PANEL)
        out_row.grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        self.tb_name_var = tk.StringVar(value="custom_bank")
        ttk.Entry(out_row, textvariable=self.tb_name_var, width=20).pack(side="left", fill="x", expand=True)
        tk.Label(out_row, text="Prompts/Lvl:", bg=PANEL, fg=FG).pack(side="left", padx=(8, 4))
        self.tb_count_var = tk.IntVar(value=int(self._cfg_ui("default_prompts_per_level", 10)))
        tk.Spinbox(out_row, from_=1, to=500, width=5, textvariable=self.tb_count_var, bg=INPUT_BG, fg=FG).pack(side="left")

        ctb_btn_row = tk.Frame(ctb_g, bg=PANEL)
        ctb_btn_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.tb_activate_wringer_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctb_btn_row, text="Set Active in Wringer", variable=self.tb_activate_wringer_var).pack(side="left")
        ttk.Button(ctb_btn_row, text="Create Custom Test Bank", style="Accent.TButton", command=self._action_create_test_bank).pack(side="right")

        # B. Wringer Overlay / Alt-Level Editor
        ov_lf = ttk.LabelFrame(split, text="B. Wringer Overlay / Alt-Level Editor (Template)")
        ov_lf.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        ov_g = tk.Frame(ov_lf, bg=PANEL)
        ov_g.pack(fill="both", expand=True, padx=8, pady=8)
        ov_g.columnconfigure(1, weight=1)

        tk.Label(ov_g, text="Overlay Levels (csv):", bg=PANEL, fg=FG).grid(row=0, column=0, sticky="w", pady=3)
        self.ov_levels_var = tk.StringVar(value="lvl6, lvl7")
        ttk.Entry(ov_g, textvariable=self.ov_levels_var).grid(row=0, column=1, sticky="ew", padx=6, pady=3)

        preset_row = tk.Frame(ov_g, bg=PANEL)
        preset_row.grid(row=1, column=0, columnspan=2, sticky="w", pady=3)
        tk.Label(preset_row, text="Quick Presets:", bg=PANEL, fg=MUTED).pack(side="left", padx=(0, 6))
        ttk.Button(preset_row, text="+6,7 Expansion", command=lambda: (self.ov_levels_var.set("lvl6, lvl7"), self.ov_name_var.set("exp_lvl6_7"))).pack(side="left", padx=2)
        ttk.Button(preset_row, text="+Alt Levels", command=lambda: (self.ov_levels_var.set("lvl1_alt, lvl2_alt, lvl3_alt"), self.ov_name_var.set("alt_levels"))).pack(side="left", padx=2)

        tk.Label(ov_g, text="Overlay Name:", bg=PANEL, fg=FG).grid(row=2, column=0, sticky="w", pady=3)
        ov_out = tk.Frame(ov_g, bg=PANEL)
        ov_out.grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        self.ov_name_var = tk.StringVar(value="exp_lvl6_7")
        ttk.Entry(ov_out, textvariable=self.ov_name_var, width=20).pack(side="left", fill="x", expand=True)
        tk.Label(ov_out, text="Prompts/Lvl:", bg=PANEL, fg=FG).pack(side="left", padx=(8, 4))
        self.ov_count_var = tk.IntVar(value=int(self._cfg_ui("default_prompts_per_level", 10)))
        tk.Spinbox(ov_out, from_=1, to=500, width=5, textvariable=self.ov_count_var, bg=INPUT_BG, fg=FG).pack(side="left")

        ov_btn_row = tk.Frame(ov_g, bg=PANEL)
        ov_btn_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.ov_activate_wringer_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ov_btn_row, text="Set Active Overlay in Wringer", variable=self.ov_activate_wringer_var).pack(side="left")
        ttk.Button(ov_btn_row, text="Create / Save Wringer Overlay", style="Accent.TButton", command=self._action_create_overlay).pack(side="right")

    # ---------------- Tab 3: Crucible & Trainers Forge ----------------
    def _build_crucible_tab(self) -> None:
        root = self._make_scrollable_tab(self.tab_crucible)
        root.columnconfigure(0, weight=1)

        sources_info = discover_sources(self.station.config)
        model_choices = discover_models(self.station.config)
        base_sources = sources_info["games"] + sources_info["zims"] + sources_info["jsonl"]
        build_sources = [v for v in self.station.config.get("models", {}).get("game_builds", {}).values() if v and v not in base_sources]
        all_sources = build_sources + base_sources

        # Top Box: Side-by-Side Pipelines
        top_lf = ttk.LabelFrame(root, text="Training & Forge Pipelines (GGUForge)")
        top_lf.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        top_lf.columnconfigure(0, weight=1)
        top_lf.columnconfigure(1, weight=1)

        self._gw_state: Dict[str, Any] = {"step": 0, "steps": [], "titles": [
            "1/6 Source Selection", "2/6 QA Pairs", "3/6 Model Select & Copy",
            "4/6 Training & Forge", "5/6 Verification Questions", "6/6 Result % & Improvements",
        ]}
        self._gf_state: Dict[str, Any] = {"step": 0, "steps": [], "titles": [
            "1/6 Source Selection", "2/6 QA Pairs", "3/6 Model Select & Copy",
            "4/6 Post-Train & Forge Settings", "5/6 Verification Questions", "6/6 Result % & Improvements",
        ]}

        # Left Wizard: Gamerenity Training Wizard
        gw_lf = ttk.LabelFrame(top_lf, text="Gamerenity Training Wizard")
        gw_lf.grid(row=0, column=0, sticky="nsew", padx=(4, 6), pady=4)
        self._build_wizard_shell(gw_lf, self._gw_state, "gamerenity")

        # Step 1: Source
        s1 = self._gw_state["steps"][0]
        self.gw_run_var = tk.StringVar(value="gamerenity_run_1")
        self.gw_source_var = tk.StringVar(value=all_sources[0] if all_sources else "")
        self.gw_domain_var = tk.StringVar(value="gamerenity")
        self.gw_max_pairs_var = tk.IntVar(value=32)
        self.gw_use_llm_var = tk.BooleanVar(value=False)
        self._labeled_entry(s1, "Run Name (GGUForge/<name>):", self.gw_run_var)
        self._labeled_combo_browse(s1, "Source (Game/ZIM/JSONL):", self.gw_source_var, all_sources, lambda: self._browse_file(self.gw_source_var))
        self._labeled_entry(s1, "Domain / Game Tag:", self.gw_domain_var)
        r_gw1 = tk.Frame(s1, bg=PANEL)
        r_gw1.pack(fill="x", pady=3)
        tk.Label(r_gw1, text="Max QA Pairs:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(r_gw1, from_=4, to=500, textvariable=self.gw_max_pairs_var, width=6, bg=INPUT_BG, fg=FG).pack(side="left", padx=4)
        ttk.Checkbutton(r_gw1, text="Use Teacher LLM", variable=self.gw_use_llm_var).pack(side="left", padx=6)

        # Step 2: QA Pairs
        s2 = self._gw_state["steps"][1]
        ttk.Button(s2, text="Harvest & Split QA Pairs", style="Accent.TButton", command=lambda: self._wizard_harvest_qa("gw")).pack(anchor="w", pady=3)
        self.gw_qa_status = tk.StringVar(value="No QA pairs generated yet.")
        tk.Label(s2, textvariable=self.gw_qa_status, bg=PANEL, fg=ACCENT).pack(anchor="w")
        self.gw_qa_box = scrolledtext.ScrolledText(s2, height=7, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.gw_qa_box.pack(fill="both", expand=True, pady=3)

        # Step 3: Model Select & Copy
        s3 = self._gw_state["steps"][2]
        self.gw_model_var = tk.StringVar(value=model_choices[0] if model_choices else "")
        self.gw_copy_model_var = tk.BooleanVar(value=True)
        self.gw_copy_status = tk.StringVar(value="Destination: GGUForge/<run>/model_copy")
        self._labeled_combo_browse(s3, "Base Model:", self.gw_model_var, model_choices, lambda: self._browse_dir(self.gw_model_var))
        r_gw3 = tk.Frame(s3, bg=PANEL)
        r_gw3.pack(fill="x", pady=4)
        ttk.Checkbutton(r_gw3, text="Copy model to GGUForge", variable=self.gw_copy_model_var).pack(side="left")
        ttk.Button(r_gw3, text="Copy Model Now", command=lambda: self._wizard_copy_model("gw")).pack(side="left", padx=6)
        tk.Label(s3, textvariable=self.gw_copy_status, bg=PANEL, fg=MUTED, wraplength=420, justify="left").pack(anchor="w", pady=2)

        # Step 4: Training
        s4 = self._gw_state["steps"][3]
        self.gw_mode_var = tk.StringVar(value="sft")
        self.gw_rank_var = tk.IntVar(value=16)
        self.gw_lr_var = tk.StringVar(value="2e-4")
        self.gw_epochs_var = tk.DoubleVar(value=1.0)
        self.gw_quant_var = tk.StringVar(value="Q4_K_M")
        self.gw_dry_var = tk.BooleanVar(value=True)
        r_gw4 = tk.Frame(s4, bg=PANEL)
        r_gw4.pack(fill="x", pady=3)
        tk.Label(r_gw4, text="Mode:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Combobox(r_gw4, textvariable=self.gw_mode_var, values=["sft", "grpo"], width=7, state="readonly").pack(side="left", padx=3)
        tk.Label(r_gw4, text="Rank:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(r_gw4, from_=4, to=128, textvariable=self.gw_rank_var, width=5, bg=INPUT_BG, fg=FG).pack(side="left", padx=3)
        tk.Label(r_gw4, text="LR:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Entry(r_gw4, textvariable=self.gw_lr_var, width=8).pack(side="left", padx=3)
        r_gw4b = tk.Frame(s4, bg=PANEL)
        r_gw4b.pack(fill="x", pady=3)
        tk.Label(r_gw4b, text="Epochs:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(r_gw4b, from_=0.5, to=10.0, increment=0.5, textvariable=self.gw_epochs_var, width=5, bg=INPUT_BG, fg=FG).pack(side="left", padx=3)
        tk.Label(r_gw4b, text="Quant:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Combobox(r_gw4b, textvariable=self.gw_quant_var, values=["Q4_K_M", "Q4_K_XL", "Q5_K_M", "Q8_0", "F16"], width=9, state="readonly").pack(side="left", padx=3)
        ttk.Checkbutton(r_gw4b, text="Dry Run", variable=self.gw_dry_var).pack(side="left", padx=4)
        ttk.Button(s4, text="Run Gamerenity Training + Forge", style="Accent.TButton", command=lambda: self._wizard_run_train("gw")).pack(anchor="w", pady=4)
        self.gw_train_status = tk.StringVar(value="Idle.")
        tk.Label(s4, textvariable=self.gw_train_status, bg=PANEL, fg=OK_FG, wraplength=420, justify="left").pack(anchor="w")

        # Step 5: Verification
        s5 = self._gw_state["steps"][4]
        ttk.Button(s5, text="Run Verification Questions", style="Accent.TButton", command=lambda: self._wizard_run_verify("gw")).pack(anchor="w", pady=3)
        self.gw_verify_box = scrolledtext.ScrolledText(s5, height=8, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.gw_verify_box.pack(fill="both", expand=True, pady=3)

        # Step 6: Result % & Improvements
        s6 = self._gw_state["steps"][5]
        self.gw_result_var = tk.StringVar(value="Run Step 5 Verification to compute Result %.")
        tk.Label(s6, textvariable=self.gw_result_var, bg=PANEL, fg=ACCENT, font=("Segoe UI", 10, "bold"), wraplength=420, justify="left").pack(anchor="w", pady=3)
        self.gw_improve_box = scrolledtext.ScrolledText(s6, height=7, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.gw_improve_box.pack(fill="both", expand=True, pady=3)

        # Right Wizard: GGUF Forge Pipeline (General Purpose / Post-Training)
        gf_lf = ttk.LabelFrame(top_lf, text="GGUF Forge Pipeline (Post-Training & Quantization)")
        gf_lf.grid(row=0, column=1, sticky="nsew", padx=(6, 4), pady=4)
        self._build_wizard_shell(gf_lf, self._gf_state, "gguf_forge")

        # Step 1: Source
        f1 = self._gf_state["steps"][0]
        self.gf_run_var = tk.StringVar(value="forge_run_1")
        self.gf_source_var = tk.StringVar(value=all_sources[0] if all_sources else "")
        self.gf_domain_var = tk.StringVar(value="post_train")
        self.gf_max_pairs_var = tk.IntVar(value=40)
        self.gf_verify_ratio_var = tk.DoubleVar(value=0.2)
        self.gf_use_llm_var = tk.BooleanVar(value=False)
        self._labeled_entry(f1, "Run Name (GGUForge/<name>):", self.gf_run_var)
        self._labeled_combo_browse(f1, "Source (JSONL/ZIM/Guide):", self.gf_source_var, all_sources, lambda: self._browse_file(self.gf_source_var))
        self._labeled_entry(f1, "Domain / Task Tag:", self.gf_domain_var)
        r_gf1 = tk.Frame(f1, bg=PANEL)
        r_gf1.pack(fill="x", pady=3)
        tk.Label(r_gf1, text="Max QA:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(r_gf1, from_=4, to=1000, textvariable=self.gf_max_pairs_var, width=6, bg=INPUT_BG, fg=FG).pack(side="left", padx=3)
        tk.Label(r_gf1, text="Verify %:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(r_gf1, from_=0.1, to=0.5, increment=0.05, textvariable=self.gf_verify_ratio_var, width=5, bg=INPUT_BG, fg=FG).pack(side="left", padx=3)
        ttk.Checkbutton(r_gf1, text="Teacher LLM", variable=self.gf_use_llm_var).pack(side="left", padx=4)

        # Step 2: QA Pairs
        f2 = self._gf_state["steps"][1]
        ttk.Button(f2, text="Generate QA Train/Verify Split", style="Accent.TButton", command=lambda: self._wizard_harvest_qa("gf")).pack(anchor="w", pady=3)
        self.gf_qa_status = tk.StringVar(value="No QA split generated yet.")
        tk.Label(f2, textvariable=self.gf_qa_status, bg=PANEL, fg=ACCENT).pack(anchor="w")
        self.gf_qa_box = scrolledtext.ScrolledText(f2, height=7, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.gf_qa_box.pack(fill="both", expand=True, pady=3)

        # Step 3: Model Select & Copy
        f3 = self._gf_state["steps"][2]
        self.gf_model_var = tk.StringVar(value=model_choices[0] if model_choices else "")
        self.gf_copy_model_var = tk.BooleanVar(value=True)
        self.gf_copy_status = tk.StringVar(value="Destination: GGUForge/<run>/model_copy")
        self._labeled_combo_browse(f3, "Base Model (HF/Safetensors/GGUF):", self.gf_model_var, model_choices, lambda: self._browse_dir(self.gf_model_var))
        r_gf3 = tk.Frame(f3, bg=PANEL)
        r_gf3.pack(fill="x", pady=4)
        ttk.Checkbutton(r_gf3, text="Copy model to GGUForge", variable=self.gf_copy_model_var).pack(side="left")
        ttk.Button(r_gf3, text="Copy Model Now", command=lambda: self._wizard_copy_model("gf")).pack(side="left", padx=6)
        tk.Label(f3, textvariable=self.gf_copy_status, bg=PANEL, fg=MUTED, wraplength=420, justify="left").pack(anchor="w", pady=2)

        # Step 4: All Post-Training & Forge Settings
        f4 = self._gf_state["steps"][3]
        self.gf_mode_var = tk.StringVar(value="sft")
        self.gf_rank_var = tk.IntVar(value=16)
        self.gf_alpha_var = tk.IntVar(value=32)
        self.gf_dropout_var = tk.DoubleVar(value=0.0)
        self.gf_lr_var = tk.StringVar(value="2e-4")
        self.gf_epochs_var = tk.DoubleVar(value=1.0)
        self.gf_steps_var = tk.IntVar(value=-1)
        self.gf_batch_var = tk.IntVar(value=2)
        self.gf_accum_var = tk.IntVar(value=4)
        self.gf_seq_var = tk.IntVar(value=2048)
        self.gf_modules_var = tk.StringVar(value=DEFAULT_TARGET_MODULES)
        self.gf_4bit_var = tk.BooleanVar(value=True)
        self.gf_pack_var = tk.BooleanVar(value=False)
        self.gf_ckpt_var = tk.BooleanVar(value=True)
        self.gf_merge_var = tk.BooleanVar(value=True)
        self.gf_litert_var = tk.BooleanVar(value=False)
        self.gf_quant_var = tk.StringVar(value="Q4_K_M")
        self.gf_outtype_var = tk.StringVar(value="f16")
        self.gf_litert_q_var = tk.StringVar(value="int8")
        self.gf_dry_var = tk.BooleanVar(value=True)

        g4a = tk.Frame(f4, bg=PANEL)
        g4a.pack(fill="x", pady=2)
        tk.Label(g4a, text="Mode:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Combobox(g4a, textvariable=self.gf_mode_var, values=["sft", "grpo"], width=6, state="readonly").pack(side="left", padx=2)
        tk.Label(g4a, text="R:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4a, from_=4, to=128, textvariable=self.gf_rank_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4a, text="Alpha:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4a, from_=4, to=256, textvariable=self.gf_alpha_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4a, text="Drop:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4a, from_=0.0, to=0.5, increment=0.05, textvariable=self.gf_dropout_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4a, text="LR:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Entry(g4a, textvariable=self.gf_lr_var, width=7).pack(side="left", padx=2)

        g4b = tk.Frame(f4, bg=PANEL)
        g4b.pack(fill="x", pady=2)
        tk.Label(g4b, text="Ep:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4b, from_=0.5, to=20.0, increment=0.5, textvariable=self.gf_epochs_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4b, text="Steps:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4b, from_=-1, to=5000, textvariable=self.gf_steps_var, width=5, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4b, text="BS:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4b, from_=1, to=64, textvariable=self.gf_batch_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4b, text="Accum:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4b, from_=1, to=64, textvariable=self.gf_accum_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(g4b, text="Seq:", bg=PANEL, fg=FG).pack(side="left")
        tk.Spinbox(g4b, from_=512, to=32768, increment=512, textvariable=self.gf_seq_var, width=6, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)

        self._labeled_entry(f4, "Target Modules:", self.gf_modules_var)

        g4c = tk.Frame(f4, bg=PANEL)
        g4c.pack(fill="x", pady=2)
        ttk.Checkbutton(g4c, text="4-bit", variable=self.gf_4bit_var).pack(side="left")
        ttk.Checkbutton(g4c, text="Pack", variable=self.gf_pack_var).pack(side="left")
        ttk.Checkbutton(g4c, text="GradCkpt", variable=self.gf_ckpt_var).pack(side="left")
        ttk.Checkbutton(g4c, text="Merge+GGUF", variable=self.gf_merge_var).pack(side="left")
        ttk.Checkbutton(g4c, text="LiteRT", variable=self.gf_litert_var).pack(side="left")
        ttk.Checkbutton(g4c, text="DryRun", variable=self.gf_dry_var).pack(side="left")

        g4d = tk.Frame(f4, bg=PANEL)
        g4d.pack(fill="x", pady=2)
        tk.Label(g4d, text="Quant:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Combobox(g4d, textvariable=self.gf_quant_var, values=["Q4_K_M", "Q4_K_XL", "Q5_K_M", "Q8_0", "F16"], width=9, state="readonly").pack(side="left", padx=2)
        tk.Label(g4d, text="HF:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Combobox(g4d, textvariable=self.gf_outtype_var, values=["f16", "bf16"], width=5, state="readonly").pack(side="left", padx=2)
        tk.Label(g4d, text="LiteRT:", bg=PANEL, fg=FG).pack(side="left")
        ttk.Combobox(g4d, textvariable=self.gf_litert_q_var, values=["int8", "int4", "fp16"], width=5, state="readonly").pack(side="left", padx=2)
        ttk.Button(g4d, text="Run Post-Train & Forge", style="Accent.TButton", command=lambda: self._wizard_run_train("gf")).pack(side="right")

        self.gf_train_status = tk.StringVar(value="Idle.")
        tk.Label(f4, textvariable=self.gf_train_status, bg=PANEL, fg=OK_FG, wraplength=420, justify="left").pack(anchor="w")

        # Step 5: Verification
        f5 = self._gf_state["steps"][4]
        ttk.Button(f5, text="Run Verification Questions", style="Accent.TButton", command=lambda: self._wizard_run_verify("gf")).pack(anchor="w", pady=3)
        self.gf_verify_box = scrolledtext.ScrolledText(f5, height=8, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.gf_verify_box.pack(fill="both", expand=True, pady=3)

        # Step 6: Result % & Improvements
        f6 = self._gf_state["steps"][5]
        self.gf_result_var = tk.StringVar(value="Run Step 5 Verification to compute Result %.")
        tk.Label(f6, textvariable=self.gf_result_var, bg=PANEL, fg=ACCENT, font=("Segoe UI", 10, "bold"), wraplength=420, justify="left").pack(anchor="w", pady=3)
        self.gf_improve_box = scrolledtext.ScrolledText(f6, height=7, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.gf_improve_box.pack(fill="both", expand=True, pady=3)

        # Bottom Box: Automated Dr. Zero Crucible
        dz_lf = ttk.LabelFrame(root, text="Automated Dr. Zero Crucible (Seed -> Propose -> Isolate Thought -> ZPD Filter -> Train/Forge -> Wringer Gate)")
        dz_lf.grid(row=1, column=0, sticky="nsew")

        dz_r1 = tk.Frame(dz_lf, bg=PANEL)
        dz_r1.pack(fill="x", padx=6, pady=4)
        tk.Label(dz_r1, text="Domain:", bg=PANEL, fg=FG).pack(side="left")
        self.dz_domain_var = tk.StringVar(value="general")
        ttk.Entry(dz_r1, textvariable=self.dz_domain_var, width=14).pack(side="left", padx=4)
        tk.Label(dz_r1, text="Source:", bg=PANEL, fg=FG).pack(side="left")
        self.dz_source_var = tk.StringVar(value=all_sources[0] if all_sources else "")
        ttk.Combobox(dz_r1, textvariable=self.dz_source_var, values=all_sources, width=32).pack(side="left", padx=4)
        ttk.Button(dz_r1, text="...", width=3, command=lambda: self._browse_file(self.dz_source_var)).pack(side="left", padx=2)
        tk.Label(dz_r1, text="Model:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 2))
        self.dz_model_var = tk.StringVar(value=model_choices[0] if model_choices else "")
        ttk.Combobox(dz_r1, textvariable=self.dz_model_var, values=model_choices, width=28).pack(side="left", padx=2)

        dz_r2 = tk.Frame(dz_lf, bg=PANEL)
        dz_r2.pack(fill="x", padx=6, pady=4)
        tk.Label(dz_r2, text="Cycles:", bg=PANEL, fg=FG).pack(side="left")
        self.dz_cycles_var = tk.IntVar(value=1)
        tk.Spinbox(dz_r2, from_=1, to=10, textvariable=self.dz_cycles_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=3)
        tk.Label(dz_r2, text="ZPD Min/Max:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 2))
        self.dz_zpd_min_var = tk.DoubleVar(value=float(self.station.config.get("training", {}).get("zpd_min_score", 2.0)))
        self.dz_zpd_max_var = tk.DoubleVar(value=float(self.station.config.get("training", {}).get("zpd_max_score", 8.0)))
        tk.Spinbox(dz_r2, from_=0.0, to=10.0, increment=0.5, textvariable=self.dz_zpd_min_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Spinbox(dz_r2, from_=0.0, to=10.0, increment=0.5, textvariable=self.dz_zpd_max_var, width=4, bg=INPUT_BG, fg=FG).pack(side="left", padx=2)
        tk.Label(dz_r2, text="Quant:", bg=PANEL, fg=FG).pack(side="left", padx=(6, 2))
        self.dz_quant_var = tk.StringVar(value="Q6_K")
        ttk.Combobox(dz_r2, textvariable=self.dz_quant_var, values=["Q4_K_M", "Q4_K_XL", "Q5_K_M", "Q6_K", "Q8_0"], width=8, state="readonly").pack(side="left", padx=2)
        self.dz_dry_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(dz_r2, text="Dry Run", variable=self.dz_dry_var).pack(side="left", padx=6)
        ttk.Button(dz_r2, text="Run Automated Dr. Zero", style="Accent.TButton", command=self._action_run_dr_zero_auto).pack(side="right", padx=4)

        self.dz_log = scrolledtext.ScrolledText(dz_lf, height=8, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat")
        self.dz_log.pack(fill="both", expand=True, padx=6, pady=(2, 6))
        self.dz_log.insert("1.0", "Automated Dr. Zero ready. Click 'Run Automated Dr. Zero' to execute full loop.\n")

    # ---------------- Tab 4: Separate Wringer Benchmark Area ----------------
    def _build_wringer_tab(self) -> None:
        root = self._make_scrollable_tab(self.tab_wringer)

        tk.Label(
            root, text=CUSTOM_TEST_BANK_DISCLAIMER, bg=WARN_BG, fg=WARN_FG,
            font=("Segoe UI", 9, "bold"), wraplength=1180, justify="left", padx=10, pady=8
        ).pack(fill="x", pady=(0, 8))

        cfg_lf = ttk.LabelFrame(root, text="Wringer Configuration & Active Test Bank")
        cfg_lf.pack(fill="x", pady=(0, 8))

        r1 = tk.Frame(cfg_lf, bg=PANEL)
        r1.pack(fill="x", padx=8, pady=5)
        tk.Label(r1, text="Base Test Bank:", bg=PANEL, fg=FG).pack(side="left")
        self.wr_bank_var = tk.StringVar(value=self._cfg_wringer("active_test_bank", "Training Station/benchmarks/wringer/test_bank.json"))
        self.wr_bank_cb = ttk.Combobox(r1, textvariable=self.wr_bank_var, width=58)
        self.wr_bank_cb.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(r1, text="Browse JSON...", command=self._action_wr_browse_bank).pack(side="left", padx=2)
        ttk.Button(r1, text="Reset Default", command=self._action_wr_reset_bank).pack(side="left", padx=2)
        ttk.Button(r1, text="Refresh", command=self._refresh_wringer_banks).pack(side="left", padx=2)

        r1_ov = tk.Frame(cfg_lf, bg=PANEL)
        r1_ov.pack(fill="x", padx=8, pady=5)
        tk.Label(r1_ov, text="Template Overlay (Opt):", bg=PANEL, fg=ACCENT).pack(side="left")
        self.wr_overlay_var = tk.StringVar(value=self._cfg_wringer("active_overlay", ""))
        self.wr_overlay_cb = ttk.Combobox(r1_ov, textvariable=self.wr_overlay_var, width=54)
        self.wr_overlay_cb.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(r1_ov, text="Browse Overlay...", command=self._action_wr_browse_overlay).pack(side="left", padx=2)
        ttk.Button(r1_ov, text="Clear Overlay", command=self._action_wr_clear_overlay).pack(side="left", padx=2)

        r2 = tk.Frame(cfg_lf, bg=PANEL)
        r2.pack(fill="x", padx=8, pady=5)
        tk.Label(r2, text="Judge Model (.gguf):", bg=PANEL, fg=FG).pack(side="left")
        default_judge = self.station.config.get("models", {}).get("judge_model", "")
        self.wr_judge_var = tk.StringVar(value=default_judge)
        ttk.Entry(r2, textvariable=self.wr_judge_var, width=52).pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(r2, text="Browse...", command=lambda: self._browse_file(self.wr_judge_var)).pack(side="left", padx=2)

        r3 = tk.Frame(cfg_lf, bg=PANEL)
        r3.pack(fill="x", padx=8, pady=5)
        self.wr_weight_speed_var = tk.BooleanVar(value=bool(self._cfg_wringer("weight_speed", False)))
        self.wr_auto_open_var = tk.BooleanVar(value=bool(self._cfg_wringer("auto_open_charts", False)))
        self.wr_manual_grade_var = tk.BooleanVar(value=bool(self._cfg_wringer("manual_grading", False)))
        ttk.Checkbutton(r3, text="Weight Speed", variable=self.wr_weight_speed_var).pack(side="left", padx=6)
        ttk.Checkbutton(r3, text="Auto-Open Charts", variable=self.wr_auto_open_var).pack(side="left", padx=6)
        ttk.Checkbutton(r3, text="Manual Grading", variable=self.wr_manual_grade_var).pack(side="left", padx=6)

        tk.Label(r3, text="Levels (csv):", bg=PANEL, fg=FG).pack(side="left", padx=(14, 4))
        self.wr_levels_var = tk.StringVar(value=",".join(self._cfg_wringer("selected_levels", [])))
        ttk.Entry(r3, textvariable=self.wr_levels_var, width=16).pack(side="left")
        tk.Label(r3, text="Persona:", bg=PANEL, fg=FG).pack(side="left", padx=(10, 4))
        self.wr_persona_var = tk.StringVar(value=self._cfg_wringer("target_persona", ""))
        ttk.Entry(r3, textvariable=self.wr_persona_var, width=16).pack(side="left")

        r3b = tk.Frame(cfg_lf, bg=PANEL)
        r3b.pack(fill="x", padx=8, pady=(0, 5))
        from benchmarks.wringer.Wringer import detect_gpu_unlock_present
        unlock_present = detect_gpu_unlock_present()
        tk.Label(r3b, text="GPU Unlock State (L/U):", bg=PANEL, fg=FG).pack(side="left")
        self.wr_gpu_unlock_var = tk.StringVar(value=str(self._cfg_wringer("gpu_unlock", "auto")))
        ttk.Combobox(r3b, textvariable=self.wr_gpu_unlock_var, values=("auto", "L", "U"), state="readonly", width=10).pack(side="left", padx=6)
        tk.Label(
            r3b,
            text=("Unlock paths detected (auto -> L)" if unlock_present else "No unlock paths detected (auto -> untagged)"),
            bg=PANEL,
            fg=(OK_FG if unlock_present else MUTED),
        ).pack(side="left", padx=6)

        # Actions Grid
        act_lf = ttk.LabelFrame(root, text="Wringer Operations (Threaded)")
        act_lf.pack(fill="both", expand=True)

        btn_grid = tk.Frame(act_lf, bg=PANEL, padx=8, pady=8)
        btn_grid.pack(fill="x")
        actions = [
            ("1. Test Individual Model (.gguf)", self._action_wr_single_model, "Accent.TButton"),
            ("2. Compare Multiple Models", self._action_wr_compare_models, "TButton"),
            ("3. Test Model Directory Sequentially", self._action_wr_batch_dir, "TButton"),
            ("4. Run Persona Adherence Benchmark", self._action_wr_persona, "TButton"),
            ("5. Re-grade Single Report (.md)", self._action_wr_regrade_one, "TButton"),
            ("6. Re-grade ALL Reports", self._action_wr_regrade_all, "TButton"),
            ("7. Regenerate Charts (analyze.py)", self._action_wr_analyze, "TButton"),
            ("8. Open Benchmark Reports Folder", self._action_wr_open_reports, "TButton"),
            ("9. View Highscores Leaderboard", self._action_wr_view_highscores, "Accent.TButton"),
        ]
        for idx, (lbl, cmd, sty) in enumerate(actions):
            btn_grid.columnconfigure(idx % 3, weight=1)
            ttk.Button(btn_grid, text=lbl, style=sty, command=cmd).grid(row=idx // 3, column=idx % 3, sticky="ew", padx=5, pady=5)

    # ---------------- Tab 5: Settings & Outlined Databases ----------------
    def _build_settings_tab(self) -> None:
        outer = tk.Frame(self.tab_settings, bg=BG, padx=8, pady=8)
        outer.pack(fill="both", expand=True)

        top = tk.Frame(outer, bg=PANEL, padx=8, pady=6)
        top.pack(fill="x", pady=(0, 6))
        ttk.Button(top, text="Save All Settings to station_config.json", style="Accent.TButton", command=self._save_settings_from_ui).pack(side="left")
        ttk.Button(top, text="Setup / Create Missing DB Directories", command=self._action_setup_missing_dirs).pack(side="left", padx=6)
        ttk.Button(top, text="Reload Config from Disk", command=self._reload_config_from_disk).pack(side="right")

        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        vbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        self._settings_inner = tk.Frame(canvas, bg=BG)
        self._settings_inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=self._settings_inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        canvas.configure(yscrollcommand=vbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        self._bind_mousewheel(canvas, self._settings_inner)

        self._populate_settings_widgets()

    def _populate_settings_widgets(self) -> None:
        for w in self._settings_inner.winfo_children():
            w.destroy()
        self._settings_vars.clear()
        self._db_status_labels.clear()

        cfg = self.station.config

        # Outlined Databases / Directories
        dir_lf = ttk.LabelFrame(self._settings_inner, text="Outlined Databases & Directories")
        dir_lf.pack(fill="x", padx=4, pady=4)
        db_map = {k: (lbl, kind) for k, lbl, kind in DB_SETTING_KEYS}
        for key, val in cfg.get("directories", {}).items():
            lbl, kind = db_map.get(key, (key, "dir"))
            row = tk.Frame(dir_lf, bg=PANEL)
            row.pack(fill="x", padx=6, pady=3)
            tk.Label(row, text=f"{lbl}:", width=30, anchor="w", bg=PANEL, fg=FG).pack(side="left")
            var = tk.StringVar(value=str(val))
            self._settings_vars[f"directories.{key}"] = var
            ttk.Entry(row, textvariable=var, width=56).pack(side="left", padx=4, fill="x", expand=True)
            cmd = (lambda v=var: self._browse_file(v)) if kind == "file" else (lambda v=var: self._browse_dir(v))
            ttk.Button(row, text="Browse", command=cmd).pack(side="left", padx=2)
            st_lbl = tk.Label(row, text="...", width=18, anchor="w", bg=PANEL, fg=MUTED)
            st_lbl.pack(side="left", padx=4)
            self._db_status_labels[key] = st_lbl

        # Generic dict sections
        sections = [
            ("runtimes", "Runtimes & Converter Paths", True),
            ("models", "Model & Safetensors Paths", True),
            ("training", "Training & ZPD Hyperparameters", False),
            ("gamerenity", "Gamerenity Overlay Settings", False),
            ("ui", "Training Station UI & Harvester Settings", False),
            ("wringer", "Wringer Integration Defaults", False),
        ]
        for sec_key, title, allow_browse in sections:
            sec_data = cfg.get(sec_key, {})
            lf = ttk.LabelFrame(self._settings_inner, text=title)
            lf.pack(fill="x", padx=4, pady=4)
            self._render_dict_settings(lf, sec_key, sec_data, allow_browse)

    def _render_dict_settings(self, parent: tk.Widget, prefix: str, data: Dict[str, Any], allow_browse: bool) -> None:
        for k, v in data.items():
            full_key = f"{prefix}.{k}"
            if isinstance(v, dict):
                sub = ttk.LabelFrame(parent, text=k)
                sub.pack(fill="x", padx=8, pady=3)
                self._render_dict_settings(sub, full_key, v, allow_browse)
            elif isinstance(v, bool):
                var = tk.BooleanVar(value=v)
                self._settings_vars[full_key] = var
                ttk.Checkbutton(parent, text=k, variable=var).pack(anchor="w", padx=8, pady=2)
            else:
                row = tk.Frame(parent, bg=PANEL)
                row.pack(fill="x", padx=6, pady=2)
                tk.Label(row, text=f"{k}:", width=26, anchor="w", bg=PANEL, fg=FG).pack(side="left")
                disp = json.dumps(v) if isinstance(v, list) else str(v)
                var = tk.StringVar(value=disp)
                self._settings_vars[full_key] = (var, type(v))
                ttk.Entry(row, textvariable=var, width=58).pack(side="left", padx=4, fill="x", expand=True)
                if allow_browse and isinstance(v, str):
                    ttk.Button(row, text="...", width=3, command=lambda sv=var: self._browse_file(sv)).pack(side="left", padx=2)

    # ---------------- Refresh & Config Sync ----------------
    def refresh_all_views(self) -> None:
        zims = self.station.zim_harvester.list_available_zims()
        self.zim_listbox.delete(0, "end")
        self.tb_zim_listbox.delete(0, "end")
        for z in zims:
            label = f"{z['filename']} ({z['size_mb']} MB)"
            self.zim_listbox.insert("end", label)
            self.tb_zim_listbox.insert("end", label)
        self._cached_zims = zims

        games = self.station.gamerenity_mgr.list_games()
        self.gamerenity_game_cb["values"] = games
        if games and not self.gamerenity_game_cb.get():
            self.gamerenity_game_cb.current(0)
        self.tb_guide_game_cb["values"] = [""] + games

        insights = self.station.dmn_harvester.harvest_vault_insights(limit=int(self._cfg_ui("vault_insight_limit", 50)))
        misses = self.station.dmn_harvester.harvest_rlhf_misses(min_rating=int(self._cfg_ui("rlhf_min_rating", -1)))
        self._refresh_wringer_banks()
        self._refresh_db_status_badges()

        bank_name = os.path.basename(self.wr_bank_var.get() or "test_bank.json")
        self.status_badge_var.set(f"ZIMs: {len(zims)} | Games: {len(games)} | Vault: {len(insights)} | RLHF: {len(misses)} | Bank: {bank_name}")

    def _refresh_db_status_badges(self) -> None:
        statuses = self.station.test_bank_builder.get_database_status()
        for item in statuses:
            lbl = self._db_status_labels.get(item["key"])
            if lbl:
                if item["exists"]:
                    lbl.configure(text=f"OK ({item['item_count']})", fg=OK_FG)
                else:
                    lbl.configure(text="MISSING", fg=ERR_FG)

    def _refresh_wringer_banks(self) -> None:
        from benchmarks.wringer.Wringer import CUSTOM_TEST_BANKS_DIR, TEST_BANK_PATH
        os.makedirs(CUSTOM_TEST_BANKS_DIR, exist_ok=True)
        overlays_dir = os.path.join(CUSTOM_TEST_BANKS_DIR, "overlays")
        os.makedirs(overlays_dir, exist_ok=True)
        banks = [TEST_BANK_PATH]
        for fname in sorted(os.listdir(CUSTOM_TEST_BANKS_DIR)):
            fpath = os.path.join(CUSTOM_TEST_BANKS_DIR, fname)
            if os.path.isfile(fpath) and fname.endswith(".json"):
                banks.append(fpath)
        self.wr_bank_cb["values"] = banks

        overlays = [""]
        for fname in sorted(os.listdir(overlays_dir)):
            fpath = os.path.join(overlays_dir, fname)
            if os.path.isfile(fpath) and fname.endswith(".json"):
                overlays.append(fpath)
        self.wr_overlay_cb["values"] = overlays

    def _save_settings_from_ui(self) -> None:
        cfg = self.station.config
        for dotted, spec in self._settings_vars.items():
            parts = dotted.split(".")
            target = cfg
            for p in parts[:-1]:
                target = target.setdefault(p, {})
            leaf = parts[-1]
            if isinstance(spec, tk.BooleanVar):
                target[leaf] = bool(spec.get())
            elif isinstance(spec, tk.StringVar):
                target[leaf] = spec.get().strip()
            else:
                var, orig_type = spec
                raw = var.get().strip()
                if orig_type is int:
                    target[leaf] = int(float(raw)) if raw else 0
                elif orig_type is float:
                    target[leaf] = float(raw) if raw else 0.0
                elif orig_type is list:
                    try:
                        parsed = json.loads(raw)
                        target[leaf] = parsed if isinstance(parsed, list) else [x.strip() for x in raw.split(",") if x.strip()]
                    except Exception:
                        target[leaf] = [x.strip() for x in raw.split(",") if x.strip()]
                else:
                    target[leaf] = raw

        # Sync live Wringer / UI convenience vars back into config
        w_sec = cfg.setdefault("wringer", {})
        w_sec["active_test_bank"] = self.wr_bank_var.get().strip()
        w_sec["active_overlay"] = self.wr_overlay_var.get().strip()
        w_sec["weight_speed"] = bool(self.wr_weight_speed_var.get())
        w_sec["auto_open_charts"] = bool(self.wr_auto_open_var.get())
        w_sec["manual_grading"] = bool(self.wr_manual_grade_var.get())
        w_sec["gpu_unlock"] = self.wr_gpu_unlock_var.get().strip() or "auto"
        w_sec["selected_levels"] = [x.strip() for x in self.wr_levels_var.get().split(",") if x.strip()]
        w_sec["target_persona"] = self.wr_persona_var.get().strip()

        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)

        # Re-bind station components to updated paths
        dirs = cfg.get("directories", {})
        self.station.zim_harvester.zim_root = str(self._resolve_path(dirs.get("zim_dir", "S:/Wikiwiki")))
        self.station.game_harvester.data_root = self._resolve_path(dirs.get("user_guides_dir", "Training Station/staging_datasets/user_guides"))
        self.station.gamerenity_mgr.guides_dir = self.station.game_harvester.data_root
        self.station.dmn_harvester.vault_db_path = str(self._resolve_path(dirs.get("semantic_vault_db", "Users/Default/semantic_vault.db")))
        self.station.dmn_harvester.rlhf_log_path = str(self._resolve_path(dirs.get("rlhf_logs", "System/rlhf_logs.json")))
        self.station.dmn_harvester.history_dir = str(self._resolve_path(dirs.get("history_dir", "History")))
        self.station.wringer_gate.min_zpd = float(cfg.get("training", {}).get("zpd_min_score", 2.0))
        self.station.wringer_gate.max_zpd = float(cfg.get("training", {}).get("zpd_max_score", 8.0))
        self.station.forge.config = cfg
        self.station.forge.runtimes = cfg.get("runtimes", {})
        self.station.test_bank_builder.config = cfg
        self.station.test_bank_builder.dirs = dirs
        self.refresh_all_views()
        print("[+] Saved all Training Station & Wringer settings to station_config.json.")

    def _reload_config_from_disk(self) -> None:
        if os.path.exists(self.config_path):
            with open(self.config_path, "r", encoding="utf-8") as f:
                self.station.config = json.load(f)
        self._populate_settings_widgets()
        self.refresh_all_views()
        print("[+] Reloaded station_config.json from disk.")

    def _action_setup_missing_dirs(self) -> None:
        self._save_settings_from_ui()
        self.station.test_bank_builder.setup_databases({}, create_missing_dirs=True)
        self._refresh_db_status_badges()
        print("[+] Verified and created missing staging/test bank directories.")

    # ---------------- Browse Helpers ----------------
    def _browse_file(self, var: tk.StringVar, filetypes=(("All files", "*.*"),)) -> None:
        path = filedialog.askopenfilename(filetypes=filetypes)
        if path:
            var.set(path)

    def _browse_dir(self, var: tk.StringVar) -> None:
        path = filedialog.askdirectory()
        if path:
            var.set(path)

    # ---------------- Tab 1 Actions ----------------
    def _action_harvest_zim(self) -> None:
        sel = self.zim_listbox.curselection()
        if not sel:
            messagebox.showinfo("Kiwix ZIM", "Select at least one ZIM archive first.")
            return
        z_path = self._cached_zims[sel[0]]["path"]
        n = int(self.zim_samples_var.get())
        ml = int(self.zim_minlen_var.get())

        def _work():
            return self.station.zim_harvester.harvest_text_samples(z_path, max_samples=n, min_len=ml)

        def _done(samples):
            self.harvester_preview.delete("1.0", "end")
            for i, s in enumerate(samples[:20], 1):
                self.harvester_preview.insert("end", f"[{i}] {s.get('content', '')[:300]}\n\n")
            print(f"[+] Harvested {len(samples)} ZIM samples from {os.path.basename(z_path)}.")

        self._run_bg(f"Harvest ZIM ({os.path.basename(z_path)})", _work, _done)

    def _action_sync_zims(self) -> None:
        inc_imgs = bool(self.zim_images_var.get())

        def _work():
            return self.station.sync_game_zims(include_images=inc_imgs)

        def _done(_res):
            self._refresh_all_lists()

        self._run_bg("Sync Game ZIMs (Genshin, NMS, Div2)", _work, _done)

    def _action_preview_vault(self) -> None:
        insights = self.station.dmn_harvester.harvest_vault_insights(limit=int(self.vault_limit_var.get()))
        self.harvester_preview.delete("1.0", "end")
        for i, ins in enumerate(insights, 1):
            self.harvester_preview.insert("end", f"[{i}] ({ins.get('concept_family')}) {ins.get('insight')}\n")
        print(f"[+] Loaded {len(insights)} DMN vault insights.")

    def _action_preview_rlhf(self) -> None:
        misses = self.station.dmn_harvester.harvest_rlhf_misses(min_rating=int(self.rlhf_rating_var.get()))
        self.harvester_preview.delete("1.0", "end")
        for i, m in enumerate(misses, 1):
            self.harvester_preview.insert("end", f"[{i}] P: {m.get('prompt')}\n    Bad: {m.get('bad_response')[:200]}\n\n")
        print(f"[+] Loaded {len(misses)} RLHF misses.")

    def _action_export_dreams(self) -> None:
        out = filedialog.asksaveasfilename(defaultextension=".jsonl", initialfile="dream_curriculum.jsonl")
        if out:
            self._run_bg("Export Dream Curriculum", lambda: print(f"[+] Exported {self.station.dmn_harvester.export_dream_curriculum(out)} records to {out}"))

    def _action_export_coding(self) -> None:
        out = filedialog.asksaveasfilename(defaultextension=".jsonl", initialfile="coding_dataset.jsonl")
        if out:
            n_commits = int(self.git_commits_var.get())
            def _work():
                diffs = self.station.antigravity_harvester.harvest_recent_git_diffs(max_commits=n_commits)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with open(out, "w", encoding="utf-8") as f:
                    for d in diffs:
                        f.write(json.dumps(d) + "\n")
                print(f"[+] Exported {len(diffs)} coding records to {out}")
            self._run_bg("Export Coding Dataset", _work)

    def _action_compile_guides(self) -> None:
        folder = self.guide_folder_var.get().strip()
        gid = self.guide_game_id_var.get().strip() or "general"
        pause_s = float(self.guide_pause_var.get())
        max_f = int(self.guide_max_files_var.get())
        if not folder:
            return
        self._run_bg(
            f"Compile Guides ({gid})",
            lambda: self.station.game_harvester.compile_folder(folder, game_id=gid, rate_limit_pause_s=pause_s, max_files=max_f),
            lambda res: (print(f"[+] Guide compile result: {res}"), self.refresh_all_views()),
        )

    def _action_view_gamerenity(self) -> None:
        gid = self.gamerenity_game_cb.get()
        cat = self.gamerenity_cat_cb.get()
        if not gid or not cat:
            return
        snips = self.station.gamerenity_mgr.get_category_snippets(gid, cat, limit=25)
        self.gamerenity_output.delete("1.0", "end")
        self.gamerenity_output.insert("end", f"=== {gid.upper()} :: {cat} ({len(snips)} snippets) ===\n\n")
        for i, s in enumerate(snips, 1):
            self.gamerenity_output.insert("end", f"[{i}] ({s.get('source')}) {s.get('content', '')}\n\n")

    def _action_game_breakdown(self) -> None:
        gid = self.gamerenity_game_cb.get()
        if not gid:
            return
        bd = self.station.gamerenity_mgr.get_game_breakdown(gid)
        self.gamerenity_output.delete("1.0", "end")
        self.gamerenity_output.insert("end", json.dumps(bd, indent=2))

    def _action_open_gamerenity_ui(self) -> None:
        ui_script = STATION_DIR / "cartridges" / "game_assistants" / "gamerenity_ui.py"
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pyw if pyw.exists() else sys.executable)
        subprocess.Popen([exe, str(ui_script)], cwd=str(PROJECT_ROOT))
        print("[+] Launched Gamerenity UI window.")

    def _action_launch_overlay(self) -> None:
        if self._gamerenity_indicator is None:
            gcfg = self.station.config.get("gamerenity", {})
            sz = gcfg.get("indicator_size", 28)
            self._gamerenity_indicator = GamerenityIndicator(
                corner=gcfg.get("indicator_corner", "bottom-right"),
                size=sz,
                opacity=float(gcfg.get("indicator_opacity", 0.78)),
                clickthrough=bool(gcfg.get("indicator_clickthrough", True)),
                parent=self,
            )
            self._gamerenity_indicator.start_overlay()
            print("[+] Gamerenity corner overlay launched.")
        else:
            self._gamerenity_indicator.show()

    def _action_toggle_capturing(self) -> None:
        if self._gamerenity_indicator is None:
            self._action_launch_overlay()
        if self._gamerenity_engine is None:
            gcfg = GamerenityCaptureConfig.from_dict(self.station.config.get("gamerenity", {}))
            self._gamerenity_engine = GamerenityCaptureEngine(
                gcfg,
                on_state_change=lambda st, _snap: self._gamerenity_indicator and self._gamerenity_indicator.set_state(st),
                on_log=print,
            )
        if self._gamerenity_engine.state == "idle":
            self._gamerenity_engine.start()
        else:
            self._gamerenity_engine.stop()

    # ---------------- Tab 2 Actions ----------------
    def _action_auto_suggest(self) -> None:
        res = self.station.test_bank_builder.auto_suggest_structures()
        if res["needs_setup"]:
            if messagebox.askyesno("Database Setup Required", "No outlined databases found. Open Settings & Outlined Databases tab to configure them?"):
                self.notebook.select(self.tab_settings)
            return
        self._auto_suggestions = res.get("suggestions", [])
        for row in self.suggest_tree.get_children():
            self.suggest_tree.delete(row)
        for s in self._auto_suggestions:
            self.suggest_tree.insert("", "end", values=(
                s["id"], s["source_type"], s["title"], ",".join(s["suggested_levels"]), s["estimated_prompts"], s["direction"]
            ))
        print(f"[+] Auto-Suggested {len(self._auto_suggestions)} test bank structures.")

    def _action_apply_suggestion(self) -> None:
        sel = self.suggest_tree.selection()
        if not sel:
            return
        vals = self.suggest_tree.item(sel[0], "values")
        sid = vals[0]
        match = next((s for s in self._auto_suggestions if s["id"] == sid), None)
        if not match:
            return
        self.tb_name_var.set(match["id"])
        self.tb_direction_var.set(match["direction"])
        s_lvls = match.get("suggested_levels", [])
        self.tb_level_count_var.set(max(1, len(s_lvls) or 3))
        if s_lvls and s_lvls != [f"lvl{i}" for i in range(1, len(s_lvls) + 1)]:
            self.tb_custom_levels_var.set(", ".join(s_lvls))
        else:
            self.tb_custom_levels_var.set("")
        # Select matching ZIMs
        self.tb_zim_listbox.selection_clear(0, "end")
        match_zims = set(match.get("zim_paths", []))
        for idx, z in enumerate(getattr(self, "_cached_zims", [])):
            if z["path"] in match_zims:
                self.tb_zim_listbox.selection_set(idx)
        extras = match.get("extra_sources", [])
        self.tb_use_vault_var.set("dmn_vault" in extras)
        self.tb_use_rlhf_var.set("rlhf" in extras)
        ug = next((e.split(":", 1)[1] for e in extras if e.startswith("user_guides:")), "")
        self.tb_guide_game_cb.set(ug)
        print(f"[+] Applied auto-suggest template '{sid}' to Custom Test Bank Builder.")

    def _gather_tb_sources(self):
        z_sel = self.tb_zim_listbox.curselection()
        zim_paths = [self._cached_zims[i]["path"] for i in z_sel]
        extras = []
        if self.tb_use_vault_var.get():
            extras.append("dmn_vault")
        if self.tb_use_rlhf_var.get():
            extras.append("rlhf")
        if self.tb_guide_game_cb.get():
            extras.append(f"user_guides:{self.tb_guide_game_cb.get()}")
        return zim_paths, extras, self.tb_direction_var.get().strip()

    def _run_bank_build(self, name: str, count: int, levels, level_count: int, is_overlay: bool, activate_var: tk.BooleanVar) -> None:
        resolved = self.station.test_bank_builder.resolve_levels(level_count=level_count, custom_levels=levels)
        total = len(resolved) * count
        if self._cfg_ui("confirm_long_tests", True) and total >= 30:
            if not messagebox.askyesno("Long Test Confirmation", f"{CUSTOM_TEST_BANK_DISCLAIMER}\n\nProceed creating {total} prompts across {len(resolved)} levels ({', '.join(resolved)})?"):
                return
        zim_paths, extras, direction = self._gather_tb_sources()

        def _work():
            return self.station.test_bank_builder.create_test_bank(
                output_name=name, zim_paths=zim_paths, direction=direction,
                extra_sources=extras, levels=levels, prompts_per_level=count,
                level_count=level_count, is_overlay=is_overlay,
            )

        def _done(res):
            kind = "Wringer overlay" if is_overlay else "custom test bank"
            print(f"[+] Created {kind}: {res['output_path']} ({res['total_prompts']} prompts)")
            self._refresh_wringer_banks()
            if activate_var.get():
                if is_overlay:
                    self.wr_overlay_var.set(res["output_path"])
                else:
                    self.wr_bank_var.set(res["output_path"])
                self._save_settings_from_ui()

        label = f"Create Overlay ({name})" if is_overlay else f"Create Test Bank ({name})"
        self._run_bg(label, _work, _done)

    def _action_create_test_bank(self) -> None:
        custom_lvls = [x.strip() for x in self.tb_custom_levels_var.get().split(",") if x.strip()]
        level_count = int(self.tb_level_count_var.get())
        count = int(self.tb_count_var.get())
        name = self.tb_name_var.get().strip() or "custom_bank"
        self._run_bank_build(name, count, custom_lvls or None, level_count, False, self.tb_activate_wringer_var)

    def _action_create_overlay(self) -> None:
        ov_lvls = [x.strip() for x in self.ov_levels_var.get().split(",") if x.strip()]
        if not ov_lvls:
            messagebox.showwarning("Wringer Overlay", "Specify at least one overlay/alt level (e.g. lvl6, lvl7).")
            return
        count = int(self.ov_count_var.get())
        name = self.ov_name_var.get().strip() or "custom_overlay"
        self._run_bank_build(name, count, ov_lvls, len(ov_lvls), True, self.ov_activate_wringer_var)

    # ---------------- Tab 3 Actions & Wizard Helpers ----------------
    def _labeled_entry(self, parent: tk.Widget, label: str, var: tk.Variable) -> None:
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, bg=PANEL, fg=FG).pack(side="left")
        ttk.Entry(row, textvariable=var).pack(side="right", fill="x", expand=True, padx=(6, 0))

    def _labeled_combo_browse(self, parent: tk.Widget, label: str, var: tk.Variable, values: List[str], cmd: Callable[[], None]) -> None:
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, bg=PANEL, fg=FG).pack(anchor="w")
        r2 = tk.Frame(parent, bg=PANEL)
        r2.pack(fill="x", pady=1)
        ttk.Combobox(r2, textvariable=var, values=values).pack(side="left", fill="x", expand=True)
        ttk.Button(r2, text="...", width=3, command=cmd).pack(side="left", padx=(4, 0))

    def _build_wizard_shell(self, parent: tk.Widget, state: Dict[str, Any], key: str) -> None:
        nav = tk.Frame(parent, bg=PANEL)
        nav.pack(fill="x", padx=6, pady=4)
        state["lbl_var"] = tk.StringVar(value=f"Step {state['titles'][0]}")
        tk.Label(nav, textvariable=state["lbl_var"], bg=PANEL, fg=ACCENT, font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Button(nav, text="Next ->", command=lambda: self._wizard_nav(state, 1)).pack(side="right", padx=2)
        ttk.Button(nav, text="<- Back", command=lambda: self._wizard_nav(state, -1)).pack(side="right", padx=2)
        ttk.Button(nav, text="Restart", command=lambda: self._wizard_restart(state, key)).pack(side="right", padx=2)

        body = tk.Frame(parent, bg=PANEL)
        body.pack(fill="both", expand=True, padx=6, pady=4)
        state["body"] = body
        state["steps"] = [tk.Frame(body, bg=PANEL) for _ in state["titles"]]
        self._wizard_show_step(state, 0)

    def _wizard_show_step(self, state: Dict[str, Any], idx: int) -> None:
        idx = max(0, min(idx, len(state["steps"]) - 1))
        state["step"] = idx
        state["lbl_var"].set(f"Step {state['titles'][idx]}")
        for f in state["steps"]:
            f.pack_forget()
        state["steps"][idx].pack(fill="both", expand=True)

    def _wizard_nav(self, state: Dict[str, Any], delta: int) -> None:
        self._wizard_show_step(state, state["step"] + delta)

    def _wizard_restart(self, state: Dict[str, Any], key: str) -> None:
        state["data"] = {}
        self._wizard_show_step(state, 0)
        if key == "gamerenity":
            self.gw_qa_status.set("Restarted. Select source & generate QA pairs.")
            self.gw_train_status.set("Idle.")
            self.gw_result_var.set("Run Step 5 Verification to compute Result %.")
        else:
            self.gf_qa_status.set("Restarted. Select source & generate QA split.")
            self.gf_train_status.set("Idle.")
            self.gf_result_var.set("Run Step 5 Verification to compute Result %.")

    def _wizard_ctx(self, tag: str) -> Dict[str, Any]:
        if tag == "gw":
            run_dir = ensure_run_dir(self.gw_run_var.get())
            return {
                "state": self._gw_state,
                "run_dir": run_dir,
                "source": self.gw_source_var.get().strip(),
                "domain": self.gw_domain_var.get().strip() or "gamerenity",
                "max_pairs": int(self.gw_max_pairs_var.get()),
                "verify_ratio": 0.2,
                "use_llm": bool(self.gw_use_llm_var.get()),
                "model": self.gw_model_var.get().strip(),
                "copy_model": bool(self.gw_copy_model_var.get()),
                "dry_run": bool(self.gw_dry_var.get()),
                "qa_status": self.gw_qa_status,
                "qa_box": self.gw_qa_box,
                "copy_status": self.gw_copy_status,
                "train_status": self.gw_train_status,
                "verify_box": self.gw_verify_box,
                "result_var": self.gw_result_var,
                "improve_box": self.gw_improve_box,
            }
        run_dir = ensure_run_dir(self.gf_run_var.get())
        return {
            "state": self._gf_state,
            "run_dir": run_dir,
            "source": self.gf_source_var.get().strip(),
            "domain": self.gf_domain_var.get().strip() or "post_train",
            "max_pairs": int(self.gf_max_pairs_var.get()),
            "verify_ratio": float(self.gf_verify_ratio_var.get()),
            "use_llm": bool(self.gf_use_llm_var.get()),
            "model": self.gf_model_var.get().strip(),
            "copy_model": bool(self.gf_copy_model_var.get()),
            "dry_run": bool(self.gf_dry_var.get()),
            "qa_status": self.gf_qa_status,
            "qa_box": self.gf_qa_box,
            "copy_status": self.gf_copy_status,
            "train_status": self.gf_train_status,
            "verify_box": self.gf_verify_box,
            "result_var": self.gf_result_var,
            "improve_box": self.gf_improve_box,
        }

    def _wizard_harvest_qa(self, tag: str) -> None:
        ctx = self._wizard_ctx(tag)
        teacher = str(self.station.config.get("models", {}).get("teacher_proposer", ""))
        guides_dir = str(self.station.config.get("directories", {}).get("game_guides", ""))

        def _work():
            res = harvest_qa_pairs(
                [ctx["source"]] if ctx["source"] else [],
                ctx["domain"],
                ctx["run_dir"],
                max_pairs=ctx["max_pairs"],
                use_llm=ctx["use_llm"],
                teacher_model=teacher,
                verify_ratio=ctx["verify_ratio"],
                game_guides_dir=guides_dir or None,
            )
            ctx["state"].setdefault("data", {})["qa"] = res
            preview_txt = "\n".join(f"- [{r['id']}] {r['prompt'][:100]}" for r in res.get("preview", []))
            self.after(0, lambda: (
                ctx["qa_status"].set(f"Train: {res['train_count']} | Verify: {res['verify_count']} -> {ctx['run_dir'].name}"),
                ctx["qa_box"].delete("1.0", "end"),
                ctx["qa_box"].insert("1.0", preview_txt),
            ))

        self._run_bg(f"Harvest QA ({tag})", _work)

    def _wizard_copy_model(self, tag: str) -> None:
        ctx = self._wizard_ctx(tag)
        src = ctx["model"]
        if not src:
            messagebox.showwarning("Model Copy", "Select a source model first.")
            return

        def _work():
            if ctx["copy_model"]:
                dest = self.station.forge.clone_model_to_gguforge(src, ctx["run_dir"].name, str(GGUFORGE_DIR))
            else:
                dest = src
            ctx["state"].setdefault("data", {})["model_copy"] = dest
            self.after(0, lambda: ctx["copy_status"].set(f"Active Model: {dest}"))

        self._run_bg(f"Copy Model ({tag})", _work)

    def _wizard_run_train(self, tag: str) -> None:
        ctx = self._wizard_ctx(tag)
        data = ctx["state"].setdefault("data", {})
        qa = data.get("qa") or {}
        train_jsonl = qa.get("train_path") or str(ctx["run_dir"] / "qa_train.jsonl")
        if not os.path.exists(train_jsonl):
            messagebox.showwarning("Training", "No qa_train.jsonl found. Run Step 2 (QA Pairs) first.")
            return
        active_model = data.get("model_copy") or ctx["model"]
        adapter_dir = str(ctx["run_dir"] / "adapter")
        unsloth_py = str(self.station.config.get("runtimes", {}).get("unsloth_python", ""))

        if tag == "gw":
            mode = self.gw_mode_var.get()
            rank = int(self.gw_rank_var.get())
            alpha = rank * 2
            dropout = 0.0
            lr = float(self.gw_lr_var.get())
            epochs = float(self.gw_epochs_var.get())
            steps = -1
            bs, accum, seq_len = 2, 4, 2048
            modules = DEFAULT_TARGET_MODULES
            load_4bit, packing, grad_ckpt = True, False, True
            do_merge, do_litert = True, False
            quant_type, outtype, litert_q = self.gw_quant_var.get(), "f16", "int8"
        else:
            mode = self.gf_mode_var.get()
            rank = int(self.gf_rank_var.get())
            alpha = int(self.gf_alpha_var.get())
            dropout = float(self.gf_dropout_var.get())
            lr = float(self.gf_lr_var.get())
            epochs = float(self.gf_epochs_var.get())
            steps = int(self.gf_steps_var.get())
            bs = int(self.gf_batch_var.get())
            accum = int(self.gf_accum_var.get())
            seq_len = int(self.gf_seq_var.get())
            modules = self.gf_modules_var.get().strip() or DEFAULT_TARGET_MODULES
            load_4bit = bool(self.gf_4bit_var.get())
            packing = bool(self.gf_pack_var.get())
            grad_ckpt = bool(self.gf_ckpt_var.get())
            do_merge = bool(self.gf_merge_var.get())
            do_litert = bool(self.gf_litert_var.get())
            quant_type = self.gf_quant_var.get()
            outtype = self.gf_outtype_var.get()
            litert_q = self.gf_litert_q_var.get()

        out_gguf = str(ctx["run_dir"] / f"{ctx['run_dir'].name}.{quant_type}.gguf")

        def _work():
            self.after(0, lambda: ctx["train_status"].set("Training QLoRA..."))
            if not ctx["dry_run"] and unsloth_py and os.path.exists(unsloth_py):
                script = str(STATION_DIR / "trainers" / "dense_qlora_grpo.py")
                cmd = [
                    unsloth_py, script,
                    "--config", self.config_path, "--dataset", train_jsonl, "--output", adapter_dir,
                    "--base-model", active_model, "--mode", mode,
                    "--lora-rank", str(rank), "--lora-alpha", str(alpha), "--lora-dropout", str(dropout),
                    "--target-modules", modules, "--lr", str(lr), "--epochs", str(epochs),
                    "--max-steps", str(steps), "--batch-size", str(bs), "--grad-accum", str(accum),
                    "--max-seq-len", str(seq_len), "--load-in-4bit", str(load_4bit),
                    "--packing", str(packing), "--grad-ckpt", str(grad_ckpt),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.stdout:
                    print(res.stdout)
                if res.stderr:
                    print(res.stderr)
                if res.returncode != 0:
                    self.after(0, lambda: ctx["train_status"].set(f"Training failed (code {res.returncode}). Check console."))
                    return
            else:
                run_dense_training(
                    self.config_path, train_jsonl, adapter_dir,
                    base_model=active_model, mode=mode, lora_rank=rank, lora_alpha=alpha,
                    lora_dropout=dropout, target_modules=modules, learning_rate=lr,
                    epochs=epochs, max_steps=steps, batch_size=bs, grad_accum=accum,
                    max_seq_len=seq_len, load_in_4bit=load_4bit, packing=packing,
                    grad_ckpt=grad_ckpt, dry_run=ctx["dry_run"],
                )

            forged_path = adapter_dir
            if do_merge:
                self.after(0, lambda: ctx["train_status"].set(f"Forging GGUF ({quant_type})..."))
                forge_res = self.station.forge.merge_and_forge(
                    active_model, adapter_dir, out_gguf,
                    quant_type=quant_type, outtype=outtype, dry_run=ctx["dry_run"],
                )
                forged_path = forge_res.get("output_gguf", out_gguf)

            if do_litert:
                litert_out = str(ctx["run_dir"] / f"{ctx['run_dir'].name}.{litert_q}.litertlm")
                self.station.forge.export_android_litertlm(adapter_dir, litert_out, quant=litert_q)

            data["candidate_model"] = forged_path
            self.after(0, lambda: ctx["train_status"].set(f"Done -> {forged_path}"))

        self._run_bg(f"Train & Forge ({tag})", _work)

    def _wizard_run_verify(self, tag: str) -> None:
        ctx = self._wizard_ctx(tag)
        data = ctx["state"].setdefault("data", {})
        qa = data.get("qa") or {}
        verify_jsonl = qa.get("verify_path") or str(ctx["run_dir"] / "qa_verify.jsonl")
        base_m = data.get("model_copy") or ctx["model"]
        cand_m = data.get("candidate_model") or base_m

        def _work():
            res = run_verification_eval(verify_jsonl, base_m, cand_m, dry_run=ctx["dry_run"])
            data["eval"] = res
            v_lines = [f"[{x['id']}] {x['score_pct']}% | {x['prompt'][:85]}" for x in res.get("items", [])]
            tips = "\n".join(f"- {t}" for t in res.get("suggestions", []))
            summary = f"Mode: {res['mode']} | Base: {res['base_pct']}% -> Candidate: {res['cand_pct']}% (Delta: {res['delta_pct']:+.1f}%)"
            self.after(0, lambda: (
                ctx["verify_box"].delete("1.0", "end"),
                ctx["verify_box"].insert("1.0", "\n".join(v_lines) or "No verification items."),
                ctx["result_var"].set(summary),
                ctx["improve_box"].delete("1.0", "end"),
                ctx["improve_box"].insert("1.0", f"Candidate: {cand_m}\n\nPotential Improvements:\n{tips}"),
            ))

        self._run_bg(f"Verify ({tag})", _work)

    def _action_run_dr_zero_auto(self) -> None:
        domain = self.dz_domain_var.get().strip() or "general"
        source = self.dz_source_var.get().strip()
        model = self.dz_model_var.get().strip()
        cycles = int(self.dz_cycles_var.get())
        min_zpd = float(self.dz_zpd_min_var.get())
        max_zpd = float(self.dz_zpd_max_var.get())
        quant = self.dz_quant_var.get()
        dry = bool(self.dz_dry_var.get())

        def _log(msg: str) -> None:
            self.after(0, lambda m=msg: (self.dz_log.insert("end", m + "\n"), self.dz_log.see("end")))

        def _work():
            _log(f"Starting Automated Dr. Zero (domain={domain}, cycles={cycles}, dry_run={dry})...")
            summary = run_automated_dr_zero(
                self.config_path,
                domain=domain,
                source_path=source,
                base_model=model,
                cycles=cycles,
                min_zpd=min_zpd,
                max_zpd=max_zpd,
                quant_type=quant,
                dry_run=dry,
                log_cb=_log,
            )
            _log(f"Completed! Summary saved to {summary['run_dir']}\\dr_zero_summary.json")

        self._run_bg("Automated Dr. Zero", _work)

    # ---------------- Tab 4: Wringer Area Actions ----------------
    def _build_wringer(self):
        from benchmarks.wringer.Wringer import WringerFramework, TEST_BANK_PATH
        raw_bank = self.wr_bank_var.get().strip() or TEST_BANK_PATH
        bank_path = str(self._resolve_path(raw_bank))
        raw_overlay = self.wr_overlay_var.get().strip()
        overlay_path = str(self._resolve_path(raw_overlay)) if raw_overlay else None
        judge = self.wr_judge_var.get().strip() or None
        return WringerFramework(
            judge_model_path=judge,
            manual_grading=bool(self.wr_manual_grade_var.get()),
            weight_speed=bool(self.wr_weight_speed_var.get()),
            auto_open_charts=bool(self.wr_auto_open_var.get()),
            test_bank_path=bank_path,
            overlay_path=overlay_path,
            gpu_unlock=self.wr_gpu_unlock_var.get().strip() or "auto",
        )

    def _confirm_wringer_run(self, wf: Any) -> bool:
        from benchmarks.wringer.Wringer import TEST_BANK_PATH
        is_custom = os.path.normcase(os.path.abspath(wf.test_bank_path)) != os.path.normcase(os.path.abspath(TEST_BANK_PATH))
        has_overlay = bool(getattr(wf, "overlay_path", None))
        total_p = sum(len(v) for v in wf.test_bank.values())
        if self._cfg_ui("confirm_long_tests", True) and (is_custom or has_overlay or total_p >= 30):
            ov_txt = f"\nOverlay: {os.path.basename(wf.overlay_path)}" if has_overlay else ""
            return messagebox.askyesno(
                "Wringer Benchmark Warning",
                f"{CUSTOM_TEST_BANK_DISCLAIMER}\n\nActive Bank: {os.path.basename(wf.test_bank_path)}{ov_txt} ({total_p} prompts)\nProceed?"
            )
        return True

    def _action_wr_browse_bank(self) -> None:
        from benchmarks.wringer.Wringer import CUSTOM_TEST_BANKS_DIR
        path = filedialog.askopenfilename(initialdir=CUSTOM_TEST_BANKS_DIR, filetypes=[("JSON files", "*.json")])
        if path:
            self.wr_bank_var.set(path)
            self._save_settings_from_ui()

    def _action_wr_reset_bank(self) -> None:
        from benchmarks.wringer.Wringer import TEST_BANK_PATH
        self.wr_bank_var.set(TEST_BANK_PATH)
        self._save_settings_from_ui()

    def _action_wr_browse_overlay(self) -> None:
        from benchmarks.wringer.Wringer import CUSTOM_TEST_BANKS_DIR
        ov_dir = os.path.join(CUSTOM_TEST_BANKS_DIR, "overlays")
        os.makedirs(ov_dir, exist_ok=True)
        path = filedialog.askopenfilename(initialdir=ov_dir, filetypes=[("JSON files", "*.json")])
        if path:
            self.wr_overlay_var.set(path)
            self._save_settings_from_ui()

    def _action_wr_clear_overlay(self) -> None:
        self.wr_overlay_var.set("")
        self._save_settings_from_ui()

    def _action_wr_single_model(self) -> None:
        m_path = filedialog.askopenfilename(title="Select Candidate Model (.gguf)", filetypes=[("GGUF models", "*.gguf"), ("All files", "*.*")])
        if not m_path:
            return
        wf = self._build_wringer()
        if not self._confirm_wringer_run(wf):
            return
        lvls = [x.strip() for x in self.wr_levels_var.get().split(",") if x.strip()] or None
        self._run_bg(f"Wringer Eval ({os.path.basename(m_path)})", lambda: wf.run_evaluation(m_path, selected_levels=lvls))

    def _action_wr_compare_models(self) -> None:
        m_paths = filedialog.askopenfilenames(title="Select Models to Compare", filetypes=[("GGUF models", "*.gguf"), ("All files", "*.*")])
        if not m_paths:
            return
        wf = self._build_wringer()
        if not self._confirm_wringer_run(wf):
            return
        lvls = [x.strip() for x in self.wr_levels_var.get().split(",") if x.strip()]
        target_lvl = lvls[0] if lvls else None
        self._run_bg(f"Wringer Compare ({len(m_paths)} models)", lambda: wf.compare_models(list(m_paths), target_level=target_lvl))

    def _action_wr_batch_dir(self) -> None:
        db_dir = filedialog.askdirectory(title="Select Model Directory")
        if not db_dir:
            return
        models = [
            os.path.join(cd, f)
            for cd, _, files in os.walk(db_dir)
            for f in files
            if (f.endswith(".gguf") or f.endswith(".bin")) and not any(k in f.lower() for k in ["mmproj", "assistant", "mtp", "dflash", "drafter"])
        ]
        if not models:
            messagebox.showinfo("Wringer", "No compatible models found.")
            return
        wf = self._build_wringer()
        if not self._confirm_wringer_run(wf):
            return
        self._run_bg(f"Wringer Sequential ({len(models)} models)", lambda: wf.evaluate_sequential_database(models))

    def _action_wr_persona(self) -> None:
        m_path = filedialog.askopenfilename(title="Select Model for Persona Adherence", filetypes=[("GGUF models", "*.gguf"), ("All files", "*.*")])
        if not m_path:
            return
        wf = self._build_wringer()
        persona = self.wr_persona_var.get().strip() or None
        self._run_bg(f"Wringer Persona Eval ({os.path.basename(m_path)})", lambda: wf.run_persona_evaluation(m_path, target_persona=persona))

    def _action_wr_regrade_one(self) -> None:
        from benchmarks.wringer.Wringer import REPORT_DIR
        r_path = filedialog.askopenfilename(initialdir=REPORT_DIR, filetypes=[("Markdown reports", "*.md")])
        if not r_path:
            return
        wf = self._build_wringer()
        self._run_bg(f"Re-grade {os.path.basename(r_path)}", lambda: wf.regrade_report(r_path))

    def _action_wr_regrade_all(self) -> None:
        from benchmarks.wringer.Wringer import REPORT_DIR
        if not messagebox.askyesno("Re-grade All", "Re-grade ALL markdown reports in benchmark_reports/?"):
            return
        wf = self._build_wringer()
        report_files = [
            os.path.join(REPORT_DIR, f) for f in os.listdir(REPORT_DIR)
            if (f.endswith("_report.md") or ("_report_" in f and f.endswith(".md") and not f.endswith("_persona_report.md")))
            and not any(k in f.lower() for k in ["assistant", "mtp", "dflash", "drafter", "mmproj"])
        ]
        def _work():
            for rf in report_files:
                wf.regrade_report(rf)
        self._run_bg(f"Re-grade All ({len(report_files)} reports)", _work)

    def _action_wr_analyze(self) -> None:
        analyze_py = str(STATION_DIR / "benchmarks" / "wringer" / "analyze.py")
        self._run_bg("Regenerate Wringer Charts", lambda: subprocess.run([sys.executable, analyze_py, "--no-open"]))

    def _action_wr_open_reports(self) -> None:
        from benchmarks.wringer.Wringer import REPORT_DIR, WringerFramework
        os.makedirs(REPORT_DIR, exist_ok=True)
        WringerFramework.open_chart_file(REPORT_DIR)

    def _action_wr_view_highscores(self) -> None:
        hs_path = STATION_DIR / "benchmarks" / "wringer" / "wringer_highscores.json"
        if not hs_path.exists():
            messagebox.showinfo("Highscores", "wringer_highscores.json not found.")
            return
        with open(hs_path, "r", encoding="utf-8") as f:
            hs = json.load(f)
        win = tk.Toplevel(self)
        win.title("Wringer Highscores Leaderboard")
        win.geometry("820x540")
        win.configure(bg=BG)
        txt = scrolledtext.ScrolledText(win, bg="#0b0d12", fg=FG, font=("Consolas", 9), relief="flat")
        txt.pack(fill="both", expand=True, padx=10, pady=10)
        for lvl, data in hs.items():
            txt.insert("end", f"=== {lvl.upper()} | Best Quality: {data.get('model')} ({data.get('percentage')}) | Best Speed: {data.get('speed_model')} ({data.get('best_decode_tps')} t/s) ===\n")
            for e in data.get("top5_score_leaderboard", []):
                txt.insert("end", f"  Score #{e.get('rank')}: {e.get('model')} — {e.get('percentage')}% ({e.get('decode_tps')} t/s)\n")
            for e in data.get("top5_speed_leaderboard", []):
                txt.insert("end", f"  Speed #{e.get('rank')}: {e.get('model')} — {e.get('decode_tps')} t/s ({e.get('percentage')}%)\n")
            txt.insert("end", "\n")
        txt.configure(state="disabled")

    # ---------------- Tab 6: NL Chatbox & Prompt Lab ----------------
    _NL_SYS_PRESETS = {
        "Test Bank Proposer": (
            "You are the Dr. Zero Proposer Agent for SerenityPC Wringer benchmarks. "
            "Given a user request, output valid JSON mapping level keys (e.g. \"lvl1\", \"lvl2\") "
            "to arrays of {\"prompt\": \"...\", \"reference\": \"...\"} objects. "
            "Prompts must be readable, self-contained, and rigorously testable."
        ),
        "Strict Wringer Grader": (
            "You are a strict technical evaluator. Grade answers on accuracy, edge-case handling, "
            "and clarity from 0 to 10 with concise reasoning."
        ),
        "Concise Technical": "Answer concisely, accurately, and directly with zero conversational filler.",
        "Default / None": "",
    }

    def _build_nl_chat_tab(self) -> None:
        root = self._make_scrollable_tab(self.tab_nl_chat)

        # Model & Params Bar
        m_lf = ttk.LabelFrame(root, text="NL Model, Sampling & VRAM Control")
        m_lf.pack(fill="x", pady=(0, 6))
        mr = tk.Frame(m_lf, bg=PANEL)
        mr.pack(fill="x", padx=8, pady=6)

        models_cfg = self.station.config.get("models", {})
        model_opts = [
            models_cfg.get("teacher_proposer", ""),
            models_cfg.get("judge_model", ""),
            *list(models_cfg.get("students", {}).values()),
        ]
        model_opts = [m for m in dict.fromkeys(model_opts) if m]

        tk.Label(mr, text="Model (.gguf):", bg=PANEL, fg=FG).pack(side="left")
        self.nl_model_var = tk.StringVar(value=models_cfg.get("teacher_proposer", ""))
        self.nl_model_cb = ttk.Combobox(mr, textvariable=self.nl_model_var, values=model_opts, width=48)
        self.nl_model_cb.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(mr, text="Browse...", command=lambda: self._browse_file(self.nl_model_var)).pack(side="left", padx=2)
        ttk.Button(mr, text="Unload VRAM", command=self._action_nl_unload).pack(side="left", padx=2)

        pr = tk.Frame(m_lf, bg=PANEL)
        pr.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(pr, text="Temp:", bg=PANEL, fg=FG).pack(side="left")
        self.nl_temp_var = tk.DoubleVar(value=0.4)
        tk.Spinbox(pr, from_=0.0, to=2.0, increment=0.1, width=5, textvariable=self.nl_temp_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=(4, 12))
        tk.Label(pr, text="Max Tokens:", bg=PANEL, fg=FG).pack(side="left")
        self.nl_max_tok_var = tk.IntVar(value=1024)
        tk.Spinbox(pr, from_=64, to=4096, increment=64, width=6, textvariable=self.nl_max_tok_var, bg=INPUT_BG, fg=FG).pack(side="left", padx=(4, 12))
        self.nl_keep_loaded_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(pr, text="Keep Model Loaded", variable=self.nl_keep_loaded_var).pack(side="left", padx=6)
        self.nl_autoscroll_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(pr, text="Auto-Scroll", variable=self.nl_autoscroll_var).pack(side="left", padx=6)

        # Collapsible Custom System Prompt (Testing)
        sys_lf = ttk.LabelFrame(root, text="Custom System Prompt (Testing & Proposer Override)")
        sys_lf.pack(fill="x", pady=(0, 6))
        s_bar = tk.Frame(sys_lf, bg=PANEL)
        s_bar.pack(fill="x", padx=8, pady=4)
        self._nl_sys_open = tk.BooleanVar(value=True)
        self._nl_sys_toggle_btn = ttk.Button(s_bar, text="▼ Hide System Prompt", command=self._toggle_nl_sys_prompt)
        self._nl_sys_toggle_btn.pack(side="left")
        tk.Label(s_bar, text="Preset:", bg=PANEL, fg=FG).pack(side="left", padx=(12, 4))
        self.nl_sys_preset_cb = ttk.Combobox(s_bar, values=list(self._NL_SYS_PRESETS.keys()), width=22, state="readonly")
        self.nl_sys_preset_cb.set("Test Bank Proposer")
        self.nl_sys_preset_cb.pack(side="left")
        self.nl_sys_preset_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_nl_sys_preset())
        ttk.Button(s_bar, text="Apply Preset", command=self._apply_nl_sys_preset).pack(side="left", padx=4)
        ttk.Button(s_bar, text="Clear Sys", command=lambda: self.nl_sys_prompt_text.delete("1.0", "end")).pack(side="right")

        self._nl_sys_body = tk.Frame(sys_lf, bg=PANEL)
        self._nl_sys_body.pack(fill="x", padx=8, pady=(0, 6))
        self.nl_sys_prompt_text = tk.Text(self._nl_sys_body, height=3, bg=INPUT_BG, fg=FG, insertbackground=FG, font=("Consolas", 9), wrap="word", relief="flat")
        self.nl_sys_prompt_text.pack(fill="x")
        self._apply_nl_sys_preset()

        # Chat Transcript
        chat_lf = ttk.LabelFrame(root, text="Conversation Stream")
        chat_lf.pack(fill="both", expand=True, pady=(0, 6))
        self.nl_chat_history = scrolledtext.ScrolledText(
            chat_lf, height=13, bg="#0b0d12", fg=FG, insertbackground=FG,
            font=("Consolas", 9), wrap="word", relief="flat", state="disabled"
        )
        self.nl_chat_history.pack(fill="both", expand=True, padx=8, pady=6)
        self.nl_chat_history.tag_config("user", foreground="#38bdf8", font=("Consolas", 9, "bold"))
        self.nl_chat_history.tag_config("assistant", foreground="#e2e8f0")
        self.nl_chat_history.tag_config("meta", foreground=OK_FG, font=("Consolas", 9, "bold"))
        self.nl_chat_history.tag_config("err", foreground=ERR_FG)

        # Export & QoL Row
        exp_bar = tk.Frame(chat_lf, bg=PANEL)
        exp_bar.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(exp_bar, text="Export Name:", bg=PANEL, fg=FG).pack(side="left")
        self.nl_export_name_var = tk.StringVar(value="nl_custom_bank")
        ttk.Entry(exp_bar, textvariable=self.nl_export_name_var, width=20).pack(side="left", padx=6)
        self.nl_autolabel_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(exp_bar, text="Auto-Label (001_date)", variable=self.nl_autolabel_var).pack(side="left", padx=4)
        ttk.Button(exp_bar, text="Export JSON -> Test Bank", style="Accent.TButton", command=lambda: self._action_nl_export(False)).pack(side="left", padx=4)
        ttk.Button(exp_bar, text="Save -> Overlay", command=lambda: self._action_nl_export(True)).pack(side="left", padx=2)
        ttk.Button(exp_bar, text="Clear Chat", command=self._action_nl_clear).pack(side="right", padx=2)
        ttk.Button(exp_bar, text="Copy Last Reply", command=self._action_nl_copy_last).pack(side="right", padx=2)

        # Input Box + QoL
        in_lf = ttk.LabelFrame(root, text="NL Prompt Input (Enter=Send | Shift+Enter=Newline | '/'=Skills | Alt+Up/Down=History)")
        in_lf.pack(fill="x")
        in_row = tk.Frame(in_lf, bg=PANEL)
        in_row.pack(fill="x", padx=8, pady=6)
        self.nl_chat_input = tk.Text(in_row, height=3, bg=INPUT_BG, fg=FG, insertbackground=FG, font=("Segoe UI", 10), wrap="word", relief="flat")
        self.nl_chat_input.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._nl_input_slash_popup = SlashSkillPopup(self.nl_chat_input, scope="station")
        self.nl_chat_input.bind("<KeyPress>", self._on_nl_input_keypress)
        self.nl_chat_input.bind("<Alt-Up>", lambda _e: self._cycle_nl_history(-1))
        self.nl_chat_input.bind("<Control-Up>", lambda _e: self._cycle_nl_history(-1))
        self.nl_chat_input.bind("<Alt-Down>", lambda _e: self._cycle_nl_history(1))
        self.nl_chat_input.bind("<Control-Down>", lambda _e: self._cycle_nl_history(1))

        btns = tk.Frame(in_row, bg=PANEL)
        btns.pack(side="right", fill="y")
        ttk.Button(btns, text="Send", style="Accent.TButton", command=self._action_nl_send).pack(fill="x", pady=(0, 4))
        ttk.Button(btns, text="Stop", command=self._action_nl_stop).pack(fill="x")

    def _toggle_nl_sys_prompt(self) -> None:
        if self._nl_sys_open.get():
            self._nl_sys_body.pack_forget()
            self._nl_sys_open.set(False)
            self._nl_sys_toggle_btn.configure(text="▶ Show System Prompt")
        else:
            self._nl_sys_body.pack(fill="x", padx=8, pady=(0, 6))
            self._nl_sys_open.set(True)
            self._nl_sys_toggle_btn.configure(text="▼ Hide System Prompt")

    def _apply_nl_sys_preset(self) -> None:
        preset = self.nl_sys_preset_cb.get()
        txt = self._NL_SYS_PRESETS.get(preset, "")
        self.nl_sys_prompt_text.delete("1.0", "end")
        if txt:
            self.nl_sys_prompt_text.insert("1.0", txt)

    def _nl_append_chat(self, text: str, tag: Optional[str] = None) -> None:
        self.nl_chat_history.configure(state="normal")
        if tag:
            self.nl_chat_history.insert("end", text, tag)
        else:
            self.nl_chat_history.insert("end", text)
        if self.nl_autoscroll_var.get():
            self.nl_chat_history.see("end")
        self.nl_chat_history.configure(state="disabled")

    def _cycle_nl_history(self, direction: int) -> str:
        if not self._nl_prompt_history:
            return "break"
        if self._nl_hist_idx == -1:
            self._nl_hist_idx = len(self._nl_prompt_history)
        nxt = max(0, min(len(self._nl_prompt_history) - 1, self._nl_hist_idx + direction))
        self._nl_hist_idx = nxt
        self.nl_chat_input.delete("1.0", "end")
        self.nl_chat_input.insert("1.0", self._nl_prompt_history[nxt])
        return "break"

    def _on_nl_input_keypress(self, event: tk.Event) -> Optional[str]:
        if getattr(self, "_nl_input_slash_popup", None) and self._nl_input_slash_popup.handle_key(event):
            return "break"
        if event.keysym in ("Return", "KP_Enter") and not (event.state & 0x0001):
            self._action_nl_send()
            return "break"
        return None

    def _action_nl_stop(self) -> None:
        self._nl_stop_flag = True
        self.task_status_var.set("Stopping NL stream...")

    def _action_nl_clear(self) -> None:
        self._nl_messages.clear()
        self._nl_last_reply = ""
        self.nl_chat_history.configure(state="normal")
        self.nl_chat_history.delete("1.0", "end")
        self.nl_chat_history.configure(state="disabled")

    def _action_nl_copy_last(self) -> None:
        if not self._nl_last_reply:
            return
        self.clipboard_clear()
        self.clipboard_append(self._nl_last_reply)
        self._nl_append_chat("\n[Copied last assistant reply to clipboard]\n", "meta")

    def _action_nl_unload(self, silent: bool = False) -> None:
        if self._nl_llm is not None:
            try:
                del self._nl_llm
            except Exception:
                pass
            self._nl_llm = None
            self._nl_llm_path = ""
            if not silent:
                self._nl_append_chat("\n[Unloaded NL Chatbox model from VRAM]\n", "meta")

    def _action_nl_send(self) -> None:
        if self._nl_busy:
            return
        prompt = self.nl_chat_input.get("1.0", "end").strip()
        if not prompt:
            return
        self.nl_chat_input.delete("1.0", "end")
        self._nl_prompt_history.append(prompt)
        self._nl_hist_idx = -1

        # Support slash skill shortcuts directly in NL chat input
        low = prompt.lower()
        if low in ("/skills", "/tree"):
            self._open_skill_tree()
            return
        if low == "/clear":
            self._action_nl_clear()
            return

        model_path = self.nl_model_var.get().strip()
        if not model_path or not os.path.exists(model_path):
            self._nl_append_chat(f"\n[Error] Model GGUF not found: {model_path}\n", "err")
            return

        sys_prompt = self.nl_sys_prompt_text.get("1.0", "end").strip()
        temp = float(self.nl_temp_var.get())
        max_tok = int(self.nl_max_tok_var.get())
        keep_loaded = bool(self.nl_keep_loaded_var.get())

        self._nl_append_chat(f"\n[YOU] {prompt}\n", "user")
        self._nl_append_chat("[ASSISTANT] ", "meta")
        self._nl_messages.append({"role": "user", "content": prompt})
        self._nl_stop_flag = False
        self._nl_busy = True
        self.task_status_var.set(f"NL Chat streaming ({os.path.basename(model_path)})...")

        def _worker():
            chunks: List[str] = []
            try:
                from llama_cpp import Llama
                if self._nl_llm is None or self._nl_llm_path != model_path:
                    self._action_nl_unload(silent=True)
                    self.after(0, lambda: self._nl_append_chat(f"\n[Loading {os.path.basename(model_path)}...]\n", "meta"))
                    self._nl_llm = Llama(model_path=model_path, n_ctx=4096, n_gpu_layers=8, verbose=False)
                    self._nl_llm_path = model_path

                msgs = ([{"role": "system", "content": sys_prompt}] if sys_prompt else []) + list(self._nl_messages[-12:])
                stream = self._nl_llm.create_chat_completion(
                    messages=msgs, temperature=temp, max_tokens=max_tok, stream=True
                )
                for part in stream:
                    if self._nl_stop_flag:
                        break
                    delta = part.get("choices", [{}])[0].get("delta", {}).get("content", "")
                    if delta:
                        chunks.append(delta)
                        self.after(0, lambda d=delta: self._nl_append_chat(d, "assistant"))

                full = "".join(chunks).strip()
                self._nl_last_reply = full
                if full:
                    self._nl_messages.append({"role": "assistant", "content": full})
                self.after(0, lambda: self._nl_append_chat("\n", "assistant"))
            except Exception as exc:
                self.after(0, lambda e=exc: self._nl_append_chat(f"\n[Error] {e}\n", "err"))
            finally:
                if not keep_loaded:
                    self._action_nl_unload(silent=True)
                self._nl_busy = False
                self.after(0, lambda: self.task_status_var.set("Idle"))

        threading.Thread(target=_worker, daemon=True).start()

    def _action_nl_export(self, is_overlay: bool = False) -> None:
        raw = self._nl_last_reply.strip()
        if not raw:
            messagebox.showwarning("Export", "No assistant reply yet to export.")
            return
        cleaned = re.sub(r"(?is)<think>.*?</think>", "", raw)
        cleaned = re.sub(r"(?is)<\|channel>thought.*?<channel\|>", "", cleaned)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned.strip(), flags=re.IGNORECASE)

        bank: Dict[str, List[Dict[str, str]]] = {}
        try:
            m = re.search(r"(\{.*\}|\[.*\])", cleaned, flags=re.DOTALL)
            parsed = json.loads(m.group(1)) if m else None
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if isinstance(v, list):
                        bank[str(k)] = [{"prompt": str(x.get("prompt", x)), "reference": str(x.get("reference", ""))} if isinstance(x, dict) else {"prompt": str(x), "reference": ""} for x in v]
            elif isinstance(parsed, list):
                bank["lvl1"] = [{"prompt": str(x.get("prompt", x)), "reference": str(x.get("reference", ""))} if isinstance(x, dict) else {"prompt": str(x), "reference": ""} for x in parsed]
        except Exception:
            bank = {}

        if not bank:
            lines = [ln.strip("-*0123456789. \t") for ln in cleaned.splitlines() if len(ln.strip()) >= 20]
            if not lines:
                messagebox.showwarning("Export", "Could not parse JSON or prompt lines from last reply.")
                return
            bank = {"lvl1": [{"prompt": ln, "reference": ""} for ln in lines]}

        out_dir = self._resolve_path(self.station.config.get("directories", {}).get("test_banks_dir", "Training Station/benchmarks/wringer/custom_test_banks"))
        if is_overlay:
            out_dir = out_dir / "overlays"
        out_dir.mkdir(parents=True, exist_ok=True)

        base = self.nl_export_name_var.get().strip() or "nl_custom_bank"
        if base.endswith(".json"):
            base = base[:-5]
        if self.nl_autolabel_var.get():
            existing = sorted(p.name for p in out_dir.glob("*.json"))
            seq = len(existing) + 1
            stamp = datetime.date.today().isoformat()
            fname = f"{seq:03d}_{stamp}_{base}.json"
        else:
            fname = f"{base}.json"
        out_path = out_dir / fname
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(bank, f, indent=2)

        self._refresh_wringer_banks()
        if is_overlay:
            self.wr_overlay_var.set(str(out_path))
        else:
            self.wr_bank_var.set(str(out_path))
        self._save_settings_from_ui()
        total = sum(len(v) for v in bank.values())
        self._nl_append_chat(f"\n[Saved {'Overlay' if is_overlay else 'Test Bank'}: {out_path} ({total} prompts)]\n", "meta")


def launch_station_ui(station: Any) -> None:
    app = TrainingStationApp(station)
    app.mainloop()
