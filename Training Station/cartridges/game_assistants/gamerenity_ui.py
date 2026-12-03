import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable, Dict, Optional

if sys.platform == "win32":
    import ctypes.wintypes

CART_DIR = Path(__file__).resolve().parent
STATION_DIR = CART_DIR.parents[1]
PROJECT_ROOT = STATION_DIR.parent


def _bootstrap_venv() -> None:
    if __name__ != "__main__":
        return
    scripts_dir = PROJECT_ROOT / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")
    venv_py = scripts_dir / ("pythonw.exe" if sys.platform == "win32" and Path(sys.executable).name.lower() == "pythonw.exe" else ("python.exe" if sys.platform == "win32" else "python"))
    if not venv_py.exists():
        venv_py = scripts_dir / ("python.exe" if sys.platform == "win32" else "python")
    if venv_py.exists():
        cur = os.path.normcase(os.path.abspath(sys.executable))
        tgt = os.path.normcase(os.path.abspath(str(venv_py)))
        if cur != tgt:
            env = os.environ.copy()
            env["VIRTUAL_ENV"] = str(PROJECT_ROOT / ".venv")
            env["PATH"] = str(scripts_dir) + os.pathsep + env.get("PATH", "")
            subprocess.Popen([str(venv_py), os.path.abspath(__file__)] + sys.argv[1:], env=env, cwd=str(PROJECT_ROOT))
            sys.exit(0)


_bootstrap_venv()

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(STATION_DIR) not in sys.path:
    sys.path.insert(0, str(STATION_DIR))

from cartridges.game_assistants.gamerenity_core import (
    GamerenityCaptureConfig,
    GamerenityCaptureEngine,
    GamerenityIndicator,
    STATE_COLORS,
    auto_verify_and_purge_session,
    auto_verify_sweep_sessions,
    detect_foreground_game,
    discard_harvested_session,
    distill_session,
    get_analyzer_catalog,
    is_current_process_admin,
    list_mic_devices,
    list_sessions,
    run_gamerenity_gc,
    verify_analyzer_model,
    verify_session_integration,
)
from crucible.retrain_recipe import get_monitor_status, run_retrain_recipe

# Dark Palette
BG = "#12141a"
PANEL = "#1b1f29"
CARD = "#212634"
INPUT_BG = "#252b3b"
FG = "#e2e8f0"
MUTED = "#94a3b8"
ACCENT = "#00ffcc"
OK_FG = "#4ade80"
WARN_FG = "#ffb74d"
ERR_FG = "#f87171"

CONFIG_PATH = STATION_DIR / "station_config.json"
INSTANCE_FILE = PROJECT_ROOT / ".tmp" / "gamerenity_ui_instance.json"
_SPINNER = ("◐", "◓", "◑", "◒")
_STAGE_LABELS = {
    "init": "Initializing",
    "baseline_gguf": "Exporting Baseline GGUF",
    "harvest": "Harvesting & Routing QA",
    "sft": "Stage A: SFT (QLoRA)",
    "forge_sft": "Forging SFT GGUF",
    "verify_sft": "Benchmarking SFT",
    "grpo": "Stage B: GRPO (RL)",
    "forge": "Forging GRPO GGUF",
    "verify": "Benchmarking Candidate",
    "done": "Completed",
}


class _HoverTip:
    """Compact dark tooltip popup for short UI descriptors."""

    def __init__(self, widget: tk.Widget, text: str, delay_ms: int = 300):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._after_id: Optional[str] = None
        self._tw: Optional[tk.Toplevel] = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def _schedule(self, _ev: Any = None) -> None:
        self.hide()
        if self.text:
            self._after_id = self.widget.after(self.delay_ms, self.show)

    def show(self) -> None:
        if self._tw is not None or not self.text or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + 14
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)
        tw.configure(bg=ACCENT, padx=1, pady=1)
        lbl = tk.Label(
            tw, text=self.text, justify="left", anchor="w",
            bg="#0f131a", fg=FG, font=("Segoe UI", 8),
            wraplength=290, padx=8, pady=5,
        )
        lbl.pack()
        tw.update_idletasks()
        sw, sh = tw.winfo_screenwidth(), tw.winfo_screenheight()
        w, h = tw.winfo_reqwidth(), tw.winfo_reqheight()
        if x + w + 8 > sw:
            x = max(8, sw - w - 8)
        if y + h + 8 > sh:
            y = max(8, self.widget.winfo_rooty() - h - 4)
        tw.wm_geometry(f"+{x}+{y}")
        self._tw = tw

    def hide(self, _ev: Any = None) -> None:
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self._tw is not None:
            try:
                self._tw.destroy()
            except Exception:
                pass
            self._tw = None


class GamerenityMiniUI(tk.Tk):
    """Compact dark control panel for Gamerenity gameplay harvesting & model improvement."""

    _HOTKEY_ID = 0x4752  # 'GR'

    def __init__(self, *, instance_lock: bool = True):
        super().__init__()
        self.title("Gamerenity — Gameplay Harvester")
        self.geometry("475x760")
        self.minsize(430, 640)
        self.configure(bg=BG)

        self._log_q: "queue.Queue[str]" = queue.Queue()
        self._cfg_full: Dict[str, Any] = self._load_full_config()
        self.gcfg = GamerenityCaptureConfig.from_dict(self._cfg_full.get("gamerenity"))

        self._indicator: Optional[GamerenityIndicator] = None
        self._engine: Optional[GamerenityCaptureEngine] = None
        self._mic_map: Dict[str, Optional[int]] = {"Default Input": None}
        self._sessions_map: Dict[str, str] = {}
        self._analyzer_map: Dict[str, str] = {}
        self._tooltips: list[_HoverTip] = []
        self._hotkey_registered = False
        self._busy_task = False
        self._active_job: str = ""
        self._job_start_ts: float = 0.0
        self._last_job_detail: str = ""
        self._spin_idx: int = 0
        self._last_autoverify_ts: float = 0.0
        self._instance_lock = instance_lock
        self._instance_token = f"{os.getpid()}_{time.time_ns()}"
        if self._instance_lock:
            self._claim_single_instance()

        self._apply_dark_theme()
        self._build_vars()
        self._build_ui()
        self._refresh_mics()
        self._refresh_analyzers()
        self._refresh_sessions()
        self._init_last_train_status()
        self._sync_indicator_from_vars()
        self._register_bookmark_hotkey()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._tick)

    # ---------------- Config ----------------
    def _load_full_config(self) -> Dict[str, Any]:
        if CONFIG_PATH.exists():
            try:
                return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _save_to_config(self, silent: bool = False) -> None:
        cfg_obj = self._collect_config()
        self._cfg_full = self._load_full_config()
        existing_g = self._cfg_full.get("gamerenity") or {}
        existing_g.update(cfg_obj.to_dict())
        self._cfg_full["gamerenity"] = existing_g
        CONFIG_PATH.write_text(json.dumps(self._cfg_full, indent=2), encoding="utf-8")
        if not silent:
            self._log("[+] Saved Gamerenity options to station_config.json")

    def _log(self, msg: str) -> None:
        clean = " ".join(str(msg or "").splitlines()[-1].split())
        for pfx in ("[*]", "[+]", "[-]", "[!]"):
            if clean.startswith(pfx):
                clean = clean[len(pfx):].strip()
        if clean and self._busy_task:
            self._last_job_detail = clean[:115]
        self._log_q.put(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def _tip(self, widget: tk.Widget, text: str) -> tk.Widget:
        self._tooltips.append(_HoverTip(widget, text))
        return widget

    # ---------------- Theme & Vars ----------------
    def _claim_single_instance(self) -> None:
        try:
            INSTANCE_FILE.parent.mkdir(parents=True, exist_ok=True)
            INSTANCE_FILE.write_text(
                json.dumps({"pid": os.getpid(), "token": self._instance_token}),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _apply_dark_theme(self) -> None:
        self.option_add("*TCombobox*Listbox.background", INPUT_BG)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", "#059669")
        self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, fieldbackground=INPUT_BG, bordercolor="#2d3748")
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=PANEL, foreground=FG, font=("Segoe UI", 9))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=[10, 5], font=("Segoe UI", 9, "bold"))
        style.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", ACCENT)])
        style.configure("TButton", background=CARD, foreground=FG, padding=[8, 4], font=("Segoe UI", 9, "bold"))
        style.map("TButton", background=[("active", "#2d3548"), ("disabled", "#191d27")], foreground=[("disabled", MUTED)])
        style.configure("Accent.TButton", background="#059669", foreground="#ffffff", padding=[10, 4], font=("Segoe UI", 9, "bold"))
        style.map("Accent.TButton", background=[("active", "#10b981"), ("disabled", "#1e3a34")], foreground=[("disabled", "#94a3b8")])
        style.configure("Busy.TButton", background="#0f766e", foreground="#e2e8f0", padding=[10, 4], font=("Segoe UI", 9, "bold"))
        style.map("Busy.TButton", background=[("disabled", "#0f4c5c"), ("active", "#0f766e")], foreground=[("disabled", ACCENT)])
        style.configure("Stop.TButton", background="#b91c1c", foreground="#ffffff", padding=[10, 4], font=("Segoe UI", 9, "bold"))
        style.map("Stop.TButton", background=[("active", "#dc2626")])
        style.configure("Warn.TButton", background="#92400e", foreground="#fef3c7", padding=[6, 2], font=("Segoe UI", 8, "bold"))
        style.map("Warn.TButton", background=[("active", "#b45309")])
        style.configure("Horizontal.TProgressbar", troughcolor=INPUT_BG, background=ACCENT, bordercolor=INPUT_BG, lightcolor=ACCENT, darkcolor=ACCENT, thickness=5)
        style.configure("TLabelframe", background=PANEL, foreground=ACCENT, bordercolor="#334155")
        style.configure("TLabelframe.Label", background=PANEL, foreground=ACCENT, font=("Segoe UI", 9, "bold"))
        style.configure("TCheckbutton", background=PANEL, foreground=FG, font=("Segoe UI", 9), indicatorbackground=INPUT_BG, indicatorforeground=ACCENT)
        style.map("TCheckbutton", background=[("active", PANEL)], indicatorbackground=[("selected", "#064e3b"), ("!selected", INPUT_BG)], indicatorcolor=[("selected", ACCENT), ("!selected", INPUT_BG)])
        style.configure("TCombobox", fieldbackground=INPUT_BG, foreground=FG, background=CARD, arrowcolor=FG, selectbackground=INPUT_BG, selectforeground=FG)
        style.map("TCombobox", fieldbackground=[("readonly", INPUT_BG), ("disabled", PANEL)], foreground=[("readonly", FG), ("disabled", MUTED)], selectbackground=[("readonly", INPUT_BG)], selectforeground=[("readonly", FG)], background=[("readonly", CARD), ("active", "#2d3548")])
        style.configure("TEntry", fieldbackground=INPUT_BG, foreground=FG, insertcolor=FG)

    def _build_vars(self) -> None:
        g = self.gcfg
        self.v_target_game = tk.StringVar(value=g.target_game)
        self.v_custom_match = tk.StringVar(value=g.custom_window_match)
        self.v_output_root = tk.StringVar(value=g.output_root)

        self.v_visual = tk.BooleanVar(value=g.harvest_visual)
        self.v_audio = tk.BooleanVar(value=g.harvest_audio)
        self.v_gameplay = tk.BooleanVar(value=g.harvest_gameplay)
        self.v_focus_only = tk.BooleanVar(value=g.only_when_game_focused)
        self.v_auto_start = tk.BooleanVar(value=g.auto_start_on_game)
        self.v_dot_enabled = tk.BooleanVar(value=g.indicator_enabled)

        self.v_keyframes = tk.BooleanVar(value=g.visual_keyframes)
        self.v_v_interval = tk.DoubleVar(value=g.visual_interval_s)
        self.v_v_diff = tk.DoubleVar(value=g.visual_diff_threshold)
        self.v_v_force = tk.DoubleVar(value=g.visual_force_keyframe_s)
        self.v_v_maxw = tk.IntVar(value=g.visual_max_width)
        self.v_v_qual = tk.IntVar(value=g.visual_jpeg_quality)
        self.v_rec_video = tk.BooleanVar(value=g.record_video)
        self.v_fps = tk.IntVar(value=g.video_fps)
        self.v_vbackend = tk.StringVar(value=g.video_backend)
        self.v_crop_win = tk.BooleanVar(value=g.crop_game_window)

        self.v_sys_audio = tk.BooleanVar(value=g.audio_system_loopback)
        self.v_mic_audio = tk.BooleanVar(value=g.audio_mic)
        self.v_mic_name = tk.StringVar(value="Default Input")
        self.v_achunk = tk.DoubleVar(value=g.audio_chunk_s)
        self.v_asilence = tk.DoubleVar(value=g.audio_silence_rms)

        self.v_ocr = tk.BooleanVar(value=g.gameplay_ocr)
        self.v_gpoll = tk.DoubleVar(value=g.gameplay_poll_s)
        self.v_perf = tk.BooleanVar(value=g.gameplay_perf_telemetry)
        self.v_hotkey = tk.BooleanVar(value=g.bookmark_hotkey_enabled)
        self.v_corner = tk.StringVar(value=g.indicator_corner)
        self.v_dot_size = tk.IntVar(value=int(g.indicator_size))
        self.v_dot_alpha = tk.DoubleVar(value=g.indicator_opacity)
        self.v_clickthrough = tk.BooleanVar(value=g.indicator_clickthrough)

        # Distill & Train vars
        self.v_session_choice = tk.StringVar()
        self.v_analyzer_choice = tk.StringVar()
        self.v_d_longform = tk.BooleanVar(value=True)
        self.v_d_whisper = tk.BooleanVar(value=True)
        self.v_d_whisper_model = tk.StringVar(value="tiny.en")
        self.v_d_vlm = tk.BooleanVar(value=True)
        self.v_d_vlm_max = tk.IntVar(value=12)
        self.v_d_teacher = tk.BooleanVar(value=False)
        self.v_d_fts5 = tk.BooleanVar(value=True)
        self.v_d_guides = tk.BooleanVar(value=True)
        self.v_d_confirm_discard = tk.BooleanVar(value=bool(g.confirm_discard_after_distill))
        self.v_d_auto_purge = tk.BooleanVar(value=bool(g.auto_verify_and_purge))
        self.v_d_purge_delay = tk.DoubleVar(value=float(g.auto_purge_delay_s))

        sf_keys = list((self._cfg_full.get("models") or {}).get("safetensors_sources", {}).keys())
        self._model_choices = [k for k in sf_keys if isinstance((self._cfg_full.get("models") or {}).get("safetensors_sources", {}).get(k), str)] or [
            "lfm3-omni-2b",
            "gemma-4-e2b-doctored",
            "lfm3-1.7b",
            "t5gemma-2-4b",
            "t5gemma-2-1b",
        ]
        self.v_t_model = tk.StringVar(value=self._model_choices[0])
        self.v_t_quant = tk.StringVar(value="Q4_K_M")
        self.v_t_cycles = tk.IntVar(value=2)
        self.v_t_pairs = tk.IntVar(value=60)
        self.v_t_sft = tk.BooleanVar(value=True)
        self.v_t_grpo = tk.BooleanVar(value=True)
        self.v_t_dry = tk.BooleanVar(value=False)

    def _selected_analyzer_id(self) -> str:
        return self._analyzer_map.get(self.v_analyzer_choice.get(), self.gcfg.selected_analyzer or "gemma-4-e4b-doctored")

    def _collect_config(self) -> GamerenityCaptureConfig:
        mic_idx = self._mic_map.get(self.v_mic_name.get(), None)
        return GamerenityCaptureConfig(
            target_game=self.v_target_game.get().strip() or "auto",
            custom_window_match=self.v_custom_match.get().strip(),
            output_root=self.v_output_root.get().strip() or "Training Station/staging_datasets/gameplay_sessions",
            harvest_visual=bool(self.v_visual.get()),
            harvest_audio=bool(self.v_audio.get()),
            harvest_gameplay=bool(self.v_gameplay.get()),
            only_when_game_focused=bool(self.v_focus_only.get()),
            auto_start_on_game=bool(self.v_auto_start.get()),
            visual_keyframes=bool(self.v_keyframes.get()),
            visual_interval_s=float(self.v_v_interval.get()),
            visual_diff_threshold=float(self.v_v_diff.get()),
            visual_force_keyframe_s=float(self.v_v_force.get()),
            visual_max_width=int(self.v_v_maxw.get()),
            visual_jpeg_quality=int(self.v_v_qual.get()),
            record_video=bool(self.v_rec_video.get()),
            video_fps=int(self.v_fps.get()),
            video_backend=self.v_vbackend.get().strip() or "auto",
            crop_game_window=bool(self.v_crop_win.get()),
            audio_system_loopback=bool(self.v_sys_audio.get()),
            audio_mic=bool(self.v_mic_audio.get()),
            mic_device_index=mic_idx,
            audio_chunk_s=float(self.v_achunk.get()),
            audio_silence_rms=float(self.v_asilence.get()),
            gameplay_poll_s=float(self.v_gpoll.get()),
            gameplay_ocr=bool(self.v_ocr.get()),
            gameplay_perf_telemetry=bool(self.v_perf.get()),
            bookmark_hotkey_enabled=bool(self.v_hotkey.get()),
            indicator_enabled=bool(self.v_dot_enabled.get()),
            indicator_corner=self.v_corner.get().strip() or "bottom-right",
            indicator_size=int(self.v_dot_size.get()),
            indicator_opacity=float(self.v_dot_alpha.get()),
            indicator_clickthrough=bool(self.v_clickthrough.get()),
            selected_analyzer=self._selected_analyzer_id(),
            confirm_discard_after_distill=bool(self.v_d_confirm_discard.get()),
            auto_verify_and_purge=bool(self.v_d_auto_purge.get()),
            auto_purge_delay_s=float(self.v_d_purge_delay.get()),
        )

    # ---------------- UI Layout ----------------
    def _build_ui(self) -> None:
        # Header bar
        hdr = tk.Frame(self, bg=PANEL, padx=10, pady=8)
        hdr.pack(fill="x", padx=8, pady=(8, 4))

        top_row = tk.Frame(hdr, bg=PANEL)
        top_row.pack(fill="x")
        self.lbl_status = tk.Label(top_row, text="● IDLE", bg=PANEL, fg=MUTED, font=("Segoe UI", 11, "bold"))
        self.lbl_status.pack(side="left")
        self._tip(self.lbl_status, "Live engine state: IDLE, ARMED (waiting for game focus), RECORDING (saving data), DISTILLING (Step 1), or TRAINING (Step 2).")
        self.lbl_game = tk.Label(top_row, text="Game: —", bg=PANEL, fg=FG, font=("Segoe UI", 9, "bold"))
        self.lbl_game.pack(side="left", padx=(8, 0))
        self._tip(self.lbl_game, "Detected foreground/running game process.")
        self.lbl_timer = tk.Label(top_row, text="00:00", bg=PANEL, fg=ACCENT, font=("Consolas", 10, "bold"))
        self.lbl_timer.pack(side="right")
        self._tip(self.lbl_timer, "Elapsed duration of active capture session or running Distill / Train job.")
        if is_current_process_admin():
            lbl_adm = tk.Label(top_row, text="Admin ✓", bg=PANEL, fg=OK_FG, font=("Segoe UI", 8, "bold"))
            lbl_adm.pack(side="right", padx=(0, 8))
            self._tip(lbl_adm, "Running elevated (Administrator). Required on Windows to capture exclusive-fullscreen or Admin games like Genshin Impact.")
        elif sys.platform == "win32":
            btn_elev = ttk.Button(top_row, text="Elevate (Admin)", style="Warn.TButton", command=self._relaunch_as_admin)
            btn_elev.pack(side="right", padx=(0, 8))
            self._tip(btn_elev, "Relaunch Gamerenity as Administrator so screen capture and global hotkeys work inside elevated games (e.g., Genshin Impact).")

        self.lbl_counters = tk.Label(
            hdr,
            text="Frames: 0 | Clips: 0 | Audio: 0 | OCR: 0 | 0.0 MB",
            bg=PANEL,
            fg=MUTED,
            font=("Consolas", 8),
        )
        self.lbl_counters.pack(fill="x", pady=(3, 6))
        self._tip(self.lbl_counters, "Session counters (JPEG keyframes, MP4 video clips, WAV audio chunks, HUD OCR text hits, disk size) or live background job stage.")

        btn_row = tk.Frame(hdr, bg=PANEL)
        btn_row.pack(fill="x")
        self.btn_toggle = ttk.Button(btn_row, text="Start Capture", style="Accent.TButton", command=self._toggle_capture)
        self.btn_toggle.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._tip(self.btn_toggle, "Start or stop gameplay harvesting into Training Station/staging_datasets/gameplay_sessions.")
        btn_bm = ttk.Button(btn_row, text="Bookmark (Ctrl+Alt+B)", command=self._bookmark_now)
        btn_bm.pack(side="left", padx=2)
        self._tip(btn_bm, "Save an instant timestamped bookmark + screenshot to the active session (also triggered in-game via Ctrl+Alt+B).")
        btn_dot = ttk.Button(btn_row, text="Dot", width=5, command=self._toggle_dot_visibility)
        btn_dot.pack(side="left", padx=(2, 0))
        self._tip(btn_dot, "Show or hide the floating corner status dot (Green = recording, Amber = armed waiting for game focus, Gray = idle, Red = error).")

        # Notebook tabs
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(4, 8))

        self.tab_cap = ttk.Frame(self.nb)
        self.tab_opts = ttk.Frame(self.nb)
        self.tab_train = ttk.Frame(self.nb)
        self.tab_log = ttk.Frame(self.nb)
        self.nb.add(self.tab_cap, text="Capture")
        self.nb.add(self.tab_opts, text="All Options")
        self.nb.add(self.tab_train, text="Model & Distill")
        self.nb.add(self.tab_log, text="Log")

        self._build_capture_tab()
        self._build_options_tab()
        self._build_train_tab()
        self._build_log_tab()

    def _build_capture_tab(self) -> None:
        p = tk.Frame(self.tab_cap, bg=BG, padx=6, pady=6)
        p.pack(fill="both", expand=True)

        # Target Game
        gf = ttk.LabelFrame(p, text="Target Game")
        gf.pack(fill="x", pady=(0, 6))
        g_in = tk.Frame(gf, bg=PANEL, padx=8, pady=6)
        g_in.pack(fill="x")
        g_in.columnconfigure(1, weight=1)
        tk.Label(g_in, text="Game Profile:", bg=PANEL, fg=FG).grid(row=0, column=0, sticky="w", pady=2)
        cb_prof = ttk.Combobox(g_in, textvariable=self.v_target_game, values=["auto", "genshin", "nms", "div2", "general"], state="readonly", width=16)
        cb_prof.grid(row=0, column=1, sticky="ew", padx=6, pady=2)
        self._tip(cb_prof, "Target game domain ('auto' detects Genshin Impact, No Man's Sky, or The Division 2 automatically).")
        tk.Label(g_in, text="Window Filter:", bg=PANEL, fg=FG).grid(row=1, column=0, sticky="w", pady=2)
        ent_wf = ttk.Entry(g_in, textvariable=self.v_custom_match)
        ent_wf.grid(row=1, column=1, sticky="ew", padx=6, pady=2)
        self._tip(ent_wf, "Optional custom window title or .exe substring match for unlisted games.")

        # Master Harvesters (live-toggleable)
        hf = ttk.LabelFrame(p, text="Live Harvesters (Toggleable Anytime)")
        hf.pack(fill="x", pady=(0, 6))
        h_in = tk.Frame(hf, bg=PANEL, padx=8, pady=6)
        h_in.pack(fill="x")
        cb_vis = ttk.Checkbutton(h_in, text="Visual Harvesting (Keyframes + MP4 Video)", variable=self.v_visual, command=self._push_live_toggles)
        cb_vis.pack(anchor="w", pady=2)
        self._tip(cb_vis, "Capture scene-change JPEG screenshots and optional segmented MP4 gameplay video.")
        cb_aud = ttk.Checkbutton(h_in, text="Audio Harvesting (Game WASAPI + Mic)", variable=self.v_audio, command=self._push_live_toggles)
        cb_aud.pack(anchor="w", pady=2)
        self._tip(cb_aud, "Record system/game audio loopback (WASAPI) and optional microphone voice callouts as WAV chunks.")
        cb_gp = ttk.Checkbutton(h_in, text="Gameplay Harvesting (HUD OCR + Focus + Perf)", variable=self.v_gameplay, command=self._push_live_toggles)
        cb_gp.pack(anchor="w", pady=2)
        self._tip(cb_gp, "Extract on-screen HUD/dialogue text via offline Windows WinRT OCR plus CPU/RAM/VRAM telemetry.")

        # Arming / Green Dot Behavior
        af = ttk.LabelFrame(p, text="Arming & Corner Green Light")
        af.pack(fill="x", pady=(0, 6))
        a_in = tk.Frame(af, bg=PANEL, padx=8, pady=6)
        a_in.pack(fill="x")
        cb_foc = ttk.Checkbutton(a_in, text="Only record when target game is focused (Armed = Amber)", variable=self.v_focus_only, command=self._push_live_toggles)
        cb_foc.pack(anchor="w", pady=2)
        self._tip(cb_foc, "Pause recording automatically when you Alt-Tab out of the game (corner dot turns Amber while waiting).")
        cb_auto = ttk.Checkbutton(a_in, text="Auto-start capture when game opens", variable=self.v_auto_start)
        cb_auto.pack(anchor="w", pady=2)
        self._tip(cb_auto, "Automatically begin capturing as soon as the target game window is detected.")
        cb_dot = ttk.Checkbutton(a_in, text="Show corner status dot", variable=self.v_dot_enabled, command=self._sync_indicator_from_vars)
        cb_dot.pack(anchor="w", pady=2)
        self._tip(cb_dot, "Display click-through status light in screen corner so you always know whether recording is active.")

        # Quick Note & Bookmark
        nf = ttk.LabelFrame(p, text="Quick Gameplay Note / Bookmark")
        nf.pack(fill="both", expand=True)
        n_in = tk.Frame(nf, bg=PANEL, padx=8, pady=6)
        n_in.pack(fill="both", expand=True)
        self.txt_note = tk.Text(n_in, height=4, bg=INPUT_BG, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 9))
        self.txt_note.pack(fill="both", expand=True, pady=(0, 6))
        self._tip(self.txt_note, "Type strategy notes, rotation tips, or build observations here to attach to a bookmarked screenshot.")
        nb_row = tk.Frame(n_in, bg=PANEL)
        nb_row.pack(fill="x")
        btn_snb = ttk.Button(nb_row, text="Save Note + Frame", style="Accent.TButton", command=self._save_note_bookmark)
        btn_snb.pack(side="left")
        self._tip(btn_snb, "Capture the current screen + save your note into events.jsonl (high-priority seed for distillation & FTS5).")
        btn_osd = ttk.Button(nb_row, text="Open Sessions Folder", command=self._open_sessions_dir)
        btn_osd.pack(side="right")
        self._tip(btn_osd, "Open recorded gameplay sessions directory in Windows Explorer.")

    def _build_options_tab(self) -> None:
        canvas = tk.Canvas(self.tab_opts, bg=BG, highlightthickness=0)
        vbar = ttk.Scrollbar(self.tab_opts, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG, padx=6, pady=6)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        wid = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(wid, width=e.width))
        canvas.configure(yscrollcommand=vbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")

        def _on_wheel(ev):
            if ev.delta:
                canvas.yview_scroll(int(-ev.delta / 120), "units")

        for w in (canvas, inner):
            w.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", _on_wheel))
            w.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        def _row_spin(parent, r, label, var, lo, hi, inc=1.0, tip=""):
            lbl = tk.Label(parent, text=label, bg=PANEL, fg=FG)
            lbl.grid(row=r, column=0, sticky="w", pady=2)
            sp = tk.Spinbox(
                parent, from_=lo, to=hi, increment=inc, textvariable=var, width=8,
                bg=INPUT_BG, fg=FG, buttonbackground=CARD, insertbackground=FG,
                highlightbackground="#334155", highlightthickness=1, relief="flat",
            )
            sp.grid(row=r, column=1, sticky="e", pady=2)
            if tip:
                self._tip(lbl, tip)
                self._tip(sp, tip)

        # Visual Options
        vf = ttk.LabelFrame(inner, text="Visual Capture Options")
        vf.pack(fill="x", pady=(0, 6))
        vg = tk.Frame(vf, bg=PANEL, padx=8, pady=6)
        vg.pack(fill="x")
        vg.columnconfigure(0, weight=1)
        ttk.Checkbutton(vg, text="Save Scene-Diff Keyframes (JPEG)", variable=self.v_keyframes, command=self._push_live_toggles).grid(row=0, column=0, columnspan=2, sticky="w")
        _row_spin(vg, 1, "Keyframe Poll Interval (s):", self.v_v_interval, 0.5, 30.0, 0.5, "Seconds between screen checks for new keyframes.")
        _row_spin(vg, 2, "Scene Diff Threshold:", self.v_v_diff, 1.0, 50.0, 1.0, "Mean pixel delta (0-255) required to save a new keyframe (lower = more sensitive).")
        _row_spin(vg, 3, "Force Keyframe Every (s):", self.v_v_force, 5.0, 300.0, 5.0, "Save a keyframe even on static menus/HUDs after this many seconds.")
        _row_spin(vg, 4, "Max Keyframe Width (px):", self.v_v_maxw, 480, 3840, 160, "Downscale wider screenshots to save disk space while keeping HUD text readable.")
        _row_spin(vg, 5, "JPEG Quality (40-95):", self.v_v_qual, 40, 95, 5, "JPEG compression quality for saved keyframes (82-90 recommended for crisp OCR).")
        ttk.Checkbutton(vg, text="Record Continuous Video (MP4)", variable=self.v_rec_video, command=self._push_live_toggles).grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))
        _row_spin(vg, 7, "Video FPS:", self.v_fps, 1, 60, 1, "Frames per second for MP4 video segments.")
        lbl_vb = tk.Label(vg, text="Video Backend:", bg=PANEL, fg=FG)
        lbl_vb.grid(row=8, column=0, sticky="w", pady=2)
        cb_vb = ttk.Combobox(vg, textvariable=self.v_vbackend, values=["auto", "ddagrab", "gdigrab"], state="readonly", width=10)
        cb_vb.grid(row=8, column=1, sticky="e", pady=2)
        vb_tip = "Desktop capture API: 'ddagrab' = fast GPU Desktop Duplication; 'gdigrab' = CPU Win32 fallback; 'auto' = ddagrab then gdigrab."
        self._tip(lbl_vb, vb_tip)
        self._tip(cb_vb, vb_tip)
        ttk.Checkbutton(vg, text="Crop Video/Frames to Game Window", variable=self.v_crop_win, command=self._push_live_toggles).grid(row=9, column=0, columnspan=2, sticky="w")

        # Audio Options
        af = ttk.LabelFrame(inner, text="Audio Capture Options")
        af.pack(fill="x", pady=(0, 6))
        ag = tk.Frame(af, bg=PANEL, padx=8, pady=6)
        ag.pack(fill="x")
        ag.columnconfigure(0, weight=1)
        self._tip(ttk.Checkbutton(ag, text="System / Game Audio (WASAPI Loopback)", variable=self.v_sys_audio, command=self._push_live_toggles), "Record speaker/headphone output directly via Windows Audio Session API (WASAPI) loopback.")
        ag.winfo_children()[-1].grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(ag, text="Microphone Voice Commentary", variable=self.v_mic_audio, command=self._push_live_toggles).grid(row=1, column=0, columnspan=2, sticky="w")
        tk.Label(ag, text="Mic Device:", bg=PANEL, fg=FG).grid(row=2, column=0, sticky="w", pady=2)
        mic_row = tk.Frame(ag, bg=PANEL)
        mic_row.grid(row=2, column=1, sticky="e")
        self.cb_mic = ttk.Combobox(mic_row, textvariable=self.v_mic_name, state="readonly", width=22)
        self.cb_mic.pack(side="left")
        btn_rmic = ttk.Button(mic_row, text="↻", width=3, command=self._refresh_mics)
        btn_rmic.pack(side="left", padx=(4, 0))
        self._tip(btn_rmic, "Refresh connected microphone input devices.")
        _row_spin(ag, 3, "Audio Chunk Duration (s):", self.v_achunk, 5.0, 120.0, 5.0, "Length in seconds of each saved WAV audio segment.")
        _row_spin(ag, 4, "Silence RMS Gate:", self.v_asilence, 0.000, 0.100, 0.001, "Root-Mean-Square volume threshold: chunks quieter than this are discarded to skip silence.")

        # Gameplay & Overlay Options
        of = ttk.LabelFrame(inner, text="Gameplay, Overlay & Storage")
        of.pack(fill="x", pady=(0, 6))
        og = tk.Frame(of, bg=PANEL, padx=8, pady=6)
        og.pack(fill="x")
        og.columnconfigure(0, weight=1)
        cb_ocr = ttk.Checkbutton(og, text="Windows WinRT HUD OCR on Keyframes", variable=self.v_ocr, command=self._push_live_toggles)
        cb_ocr.grid(row=0, column=0, columnspan=2, sticky="w")
        self._tip(cb_ocr, "Run built-in offline Windows.Media.Ocr on saved keyframes to read quests, damage numbers, and item stats.")
        ttk.Checkbutton(og, text="CPU/RAM/VRAM Telemetry", variable=self.v_perf, command=self._push_live_toggles).grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(og, text="Global Bookmark Hotkey (Ctrl+Alt+B)", variable=self.v_hotkey, command=self._register_bookmark_hotkey).grid(row=2, column=0, columnspan=2, sticky="w")
        _row_spin(og, 3, "Telemetry Poll Interval (s):", self.v_gpoll, 0.5, 10.0, 0.5, "Seconds between focus and system performance telemetry checks.")
        tk.Label(og, text="Indicator Corner:", bg=PANEL, fg=FG).grid(row=4, column=0, sticky="w", pady=2)
        ttk.Combobox(og, textvariable=self.v_corner, values=["bottom-right", "bottom-left", "top-right", "top-left"], state="readonly", width=12).grid(row=4, column=1, sticky="e", pady=2)
        _row_spin(og, 5, "Indicator Size (px):", self.v_dot_size, 16, 64, 2, "Diameter of the floating corner overlay dot in pixels.")
        _row_spin(og, 6, "Indicator Opacity:", self.v_dot_alpha, 0.25, 1.0, 0.05, "Transparency of the floating corner dot (1.0 = solid, 0.25 = faint).")
        cb_ct = ttk.Checkbutton(og, text="Click-Through Overlay (Never steal focus)", variable=self.v_clickthrough)
        cb_ct.grid(row=7, column=0, columnspan=2, sticky="w")
        self._tip(cb_ct, "Pass mouse clicks straight through the corner dot to the game window (WS_EX_TRANSPARENT).")

        tk.Label(og, text="Storage Root:", bg=PANEL, fg=FG).grid(row=8, column=0, sticky="w", pady=(4, 2))
        srow = tk.Frame(og, bg=PANEL)
        srow.grid(row=9, column=0, columnspan=2, sticky="ew")
        ttk.Entry(srow, textvariable=self.v_output_root).pack(side="left", fill="x", expand=True)
        btn_brw = ttk.Button(srow, text="...", width=3, command=self._browse_output)
        btn_brw.pack(side="left", padx=(4, 0))
        self._tip(btn_brw, "Browse for gameplay sessions output folder.")

        btn_save_row = tk.Frame(inner, bg=BG)
        btn_save_row.pack(fill="x", pady=4)
        ttk.Button(btn_save_row, text="Apply Live", command=lambda: (self._sync_indicator_from_vars(), self._push_live_toggles())).pack(side="left")
        ttk.Button(btn_save_row, text="Save Options to Config", style="Accent.TButton", command=lambda: (self._sync_indicator_from_vars(), self._push_live_toggles(), self._save_to_config())).pack(side="right")

    def _build_train_tab(self) -> None:
        p = tk.Frame(self.tab_train, bg=BG, padx=6, pady=6)
        p.pack(fill="both", expand=True)

        # Distill Session
        df = ttk.LabelFrame(p, text="1. Autonomous Long-Form Analysis & Distill -> DB")
        df.pack(fill="x", pady=(0, 6))
        din = tk.Frame(df, bg=PANEL, padx=8, pady=6)
        din.pack(fill="x")
        din.columnconfigure(0, weight=1)

        srow = tk.Frame(din, bg=PANEL)
        srow.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.cb_sessions = ttk.Combobox(srow, textvariable=self.v_session_choice, state="readonly")
        self.cb_sessions.pack(side="left", fill="x", expand=True)
        self.cb_sessions.bind("<<ComboboxSelected>>", self._on_session_selected)
        self._tip(self.cb_sessions, "Select recorded session ('f' = saved JPEG keyframes, 'ocr' = HUD text snippets, 'raw'/'distilled'/'cleaned' = status).")
        btn_rsess = ttk.Button(srow, text="↻", width=3, command=self._refresh_sessions)
        btn_rsess.pack(side="left", padx=(4, 0))
        self._tip(btn_rsess, "Rescan gameplay_sessions folder for newly recorded sessions.")
        btn_gc = ttk.Button(srow, text="GC", width=4, command=self._run_gc_now)
        btn_gc.pack(side="left", padx=(4, 0))
        self._tip(btn_gc, "Run Garbage Collection: compact FTS5 SQLite DB, sweep stale .tmp files, prune empty 0-content test sessions, and free RAM/VRAM.")

        arow = tk.Frame(din, bg=PANEL)
        arow.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        lbl_an = tk.Label(arow, text="Analyzer:", bg=PANEL, fg=FG)
        lbl_an.pack(side="left")
        self._tip(lbl_an, "Compatible local VLM+Reasoner analyzer model ('[✓]' = GGUF fingerprint + vision + clean thought separation verified).")
        self.cb_analyzer = ttk.Combobox(arow, textvariable=self.v_analyzer_choice, state="readonly")
        self.cb_analyzer.pack(side="left", fill="x", expand=True, padx=4)
        self._tip(self.cb_analyzer, "Choose verified compatible analyzer model for autonomous long-form chapter analysis & VLM captioning.")
        self.btn_verify_analyzer = ttk.Button(arow, text="Verify", width=7, command=self._run_verify_analyzer)
        self.btn_verify_analyzer.pack(side="left")
        self._tip(self.btn_verify_analyzer, "Verify compatibility & cryptographic GGUF integrity of selected analyzer via isolated 127.0.0.1 loopback probe (vision + JSON + thought isolation).")

        cb_lf = ttk.Checkbutton(din, text="Autonomous Long-Form Chapter Analysis (Trim + PII Scrub)", variable=self.v_d_longform)
        cb_lf.grid(row=2, column=0, sticky="w")
        self._tip(cb_lf, "Segment entire session into chapters, trim redundant/filler HUD spam, scrub account UIDs, and synthesize standalone mechanics QA via verified analyzer.")
        sp_vlm = tk.Spinbox(din, from_=4, to=40, textvariable=self.v_d_vlm_max, width=6, bg=INPUT_BG, fg=FG, buttonbackground=CARD, insertbackground=FG, highlightbackground="#334155", highlightthickness=1, relief="flat")
        sp_vlm.grid(row=2, column=1, sticky="e")
        self._tip(sp_vlm, "Maximum timeline chapters / keyframes analyzed with VLM per session (bookmarked frames prioritized).")

        cb_wh = ttk.Checkbutton(din, text="Transcribe Audio (Offline Whisper)", variable=self.v_d_whisper)
        cb_wh.grid(row=3, column=0, sticky="w")
        self._tip(cb_wh, "Convert recorded game/mic WAV audio into text transcripts (uses offline Whisper, or Windows offline Speech if Whisper isn't cached).")
        dd_wh = ttk.Combobox(din, textvariable=self.v_d_whisper_model, values=["tiny.en", "base.en", "small.en"], state="readonly", width=10)
        dd_wh.grid(row=3, column=1, sticky="e")
        self._tip(dd_wh, "Whisper model size: tiny.en = fastest/lightest (~75 MB), base.en = balanced, small.en = highest transcription accuracy.")

        cb_vlm = ttk.Checkbutton(din, text="Caption Keyframes (VLM Fallback)", variable=self.v_d_vlm)
        cb_vlm.grid(row=4, column=0, sticky="w")
        self._tip(cb_vlm, "Caption sampled keyframes with local VLM when full Long-Form Chapter mode is unchecked.")

        cb_tllm = ttk.Checkbutton(din, text="Teacher LLM QA Synthesis (Gemma-4-26B)", variable=self.v_d_teacher)
        cb_tllm.grid(row=5, column=0, columnspan=2, sticky="w")
        self._tip(cb_tllm, "Use local Teacher LLM (Gemma-4-26B) when Long-Form mode is unchecked.")

        fg_row = tk.Frame(din, bg=PANEL)
        fg_row.grid(row=6, column=0, columnspan=2, sticky="w")
        cb_fts = ttk.Checkbutton(fg_row, text="Index FTS5 DB", variable=self.v_d_fts5)
        cb_fts.pack(side="left", padx=(0, 10))
        self._tip(cb_fts, "Store lore, quest, NPC, and lookup trivia in SQLite FTS5 millisecond database instead of bloating model weights.")
        cb_gd = ttk.Checkbutton(fg_row, text="Update Guides", variable=self.v_d_guides)
        cb_gd.pack(side="left")
        self._tip(cb_gd, "Merge deduplicated, PII-scrubbed gameplay observations into user_guides/<game>/compiled_guides.json.")

        cb_disc = ttk.Checkbutton(din, text="Auto-Verifier: delete raw media soon after 100% check (s):", variable=self.v_d_auto_purge)
        cb_disc.grid(row=7, column=0, sticky="w")
        self._tip(cb_disc, "Automatically verify 100% DB/FTS5/Guides/PII integration, wait the grace delay, re-verify SHA-256 digests, and delete raw MP4/WAV/JPEG/logs.")
        sp_pdel = tk.Spinbox(din, from_=0, to=300, increment=5, textvariable=self.v_d_purge_delay, width=6, bg=INPUT_BG, fg=FG, buttonbackground=CARD, insertbackground=FG, highlightbackground="#334155", highlightthickness=1, relief="flat")
        sp_pdel.grid(row=7, column=1, sticky="e")
        self._tip(sp_pdel, "Seconds to wait after 100% verification before Auto-Verifier deletes raw session media (re-checks digests before deleting).")

        dbtn_row = tk.Frame(din, bg=PANEL)
        dbtn_row.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(6, 2))
        self.btn_distill = ttk.Button(dbtn_row, text="Analyze & Distill Session", style="Accent.TButton", command=self._run_distill)
        self.btn_distill.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._tip(self.btn_distill, "Run Step 1: verify analyzer, trim filler/PII, run autonomous long-form analysis into weights_train.jsonl + FTS5 + guides, and verify 100% integration.")
        self.btn_discard = ttk.Button(dbtn_row, text="Discard Media", state="disabled", command=self._confirm_and_discard_selected)
        self.btn_discard.pack(side="right")
        self._tip(self.btn_discard, "Safely discard raw MP4/WAV/JPEG harvest files ONLY after 100% database integration verification passes (asks confirmation first).")

        self.pb_distill = ttk.Progressbar(din, mode="indeterminate")
        self.pb_distill.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.lbl_distill_res = tk.Label(din, text="Idle — select a session, verify analyzer, and click Analyze & Distill.", bg=PANEL, fg=MUTED, font=("Consolas", 8), wraplength=420, justify="left")
        self.lbl_distill_res.grid(row=10, column=0, columnspan=2, sticky="w")

        # Train / Improve Model
        tf = ttk.LabelFrame(p, text="2. Improve Model From Harvested Gameplay")
        tf.pack(fill="x")
        tin = tk.Frame(tf, bg=PANEL, padx=8, pady=6)
        tin.pack(fill="x")
        tin.columnconfigure(1, weight=1)

        lbl_bm = tk.Label(tin, text="Base Model:", bg=PANEL, fg=FG)
        lbl_bm.grid(row=0, column=0, sticky="w", pady=2)
        cb_bm = ttk.Combobox(tin, textvariable=self.v_t_model, values=self._model_choices, state="readonly")
        cb_bm.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=2)
        bm_tip = "Student safetensors checkpoint to fine-tune on distilled gameplay mechanics and export to quantized GGUF."
        self._tip(lbl_bm, bm_tip)
        self._tip(cb_bm, bm_tip)

        lbl_qcp = tk.Label(tin, text="Quant / Cycles / Pairs:", bg=PANEL, fg=FG)
        lbl_qcp.grid(row=1, column=0, sticky="w", pady=2)
        self._tip(lbl_qcp, "GGUF quantization format  |  Max Harvest-Train-Verify cycles  |  QA pairs sampled per cycle.")
        qrow = tk.Frame(tin, bg=PANEL)
        qrow.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=2)
        cb_qt = ttk.Combobox(qrow, textvariable=self.v_t_quant, values=["Q4_K_M", "Q6_K", "Q8_0"], state="readonly", width=8)
        cb_qt.pack(side="left")
        self._tip(cb_qt, "Quant: GGUF bit-precision. Q4_K_M = compact & fast (4-6 GB VRAM); Q6_K = higher fidelity; Q8_0 = near-lossless 8-bit.")
        sp_cyc = tk.Spinbox(qrow, from_=1, to=12, textvariable=self.v_t_cycles, width=4, bg=INPUT_BG, fg=FG, buttonbackground=CARD, insertbackground=FG, highlightbackground="#334155", highlightthickness=1, relief="flat")
        sp_cyc.pack(side="left", padx=4)
        self._tip(sp_cyc, "Cycles: Max iterative Harvest -> Train -> Verify loops (early-stops on target score or plateau; freezes best GGUF).")
        sp_prs = tk.Spinbox(qrow, from_=10, to=300, increment=10, textvariable=self.v_t_pairs, width=5, bg=INPUT_BG, fg=FG, buttonbackground=CARD, insertbackground=FG, highlightbackground="#334155", highlightthickness=1, relief="flat")
        sp_prs.pack(side="left")
        self._tip(sp_prs, "Pairs: Number of QA examples harvested per cycle (80% training + 20% holdout verification).")

        opt_row = tk.Frame(tin, bg=PANEL)
        opt_row.grid(row=2, column=0, columnspan=2, sticky="w", pady=2)
        cb_sft = ttk.Checkbutton(opt_row, text="SFT", variable=self.v_t_sft)
        cb_sft.pack(side="left", padx=(0, 8))
        self._tip(cb_sft, "SFT (Supervised Fine-Tuning): Stage A 4-bit QLoRA pass teaching game mechanics & chat formatting directly from QA pairs.")
        cb_grpo = ttk.Checkbutton(opt_row, text="GRPO", variable=self.v_t_grpo)
        cb_grpo.pack(side="left", padx=(0, 8))
        self._tip(cb_grpo, "GRPO (Group Relative Policy Optimization): Stage B reinforcement learning pass refining reasoning accuracy; auto-keeps SFT if score dips.")
        cb_dry = ttk.Checkbutton(opt_row, text="Dry Run", variable=self.v_t_dry)
        cb_dry.pack(side="left")
        self._tip(cb_dry, "Dry Run: Fast ~1s pipeline simulation (NO GPU training or weight changes). Uncheck this to run real GPU fine-tuning!")

        tbtn_row = tk.Frame(tin, bg=PANEL)
        tbtn_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 2))
        self.btn_train = ttk.Button(tbtn_row, text="Train / Improve Model", style="Accent.TButton", command=self._run_improve_model)
        self.btn_train.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._tip(self.btn_train, "Run Step 2: multi-cycle SFT + GRPO + GGUF Forge + Verification Gate using your distilled gameplay dataset.")
        btn_ts = ttk.Button(tbtn_row, text="Training Station", command=self._open_training_station)
        btn_ts.pack(side="right")
        self._tip(btn_ts, "Launch full 5-tab Training Station GUI for MoE upcycling, Wringer benchmarks, and ZIM archive harvesters.")

        self.pb_train = ttk.Progressbar(tin, mode="indeterminate")
        self.pb_train.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(2, 3))
        self.lbl_train_res = tk.Label(tin, text="Idle — ready to train.", bg=PANEL, fg=MUTED, font=("Consolas", 8), wraplength=400, justify="left")
        self.lbl_train_res.grid(row=5, column=0, columnspan=2, sticky="w")

    def _build_log_tab(self) -> None:
        p = tk.Frame(self.tab_log, bg=BG, padx=6, pady=6)
        p.pack(fill="both", expand=True)
        self.txt_log = scrolledtext.ScrolledText(p, bg=INPUT_BG, fg=FG, font=("Consolas", 8), relief="flat", state="disabled")
        self.txt_log.pack(fill="both", expand=True, pady=(0, 4))
        ttk.Button(p, text="Clear Log", command=self._clear_log).pack(anchor="e")

    # ---------------- Actions ----------------
    def _refresh_mics(self) -> None:
        devs = list_mic_devices()
        self._mic_map = {"Default Input": None}
        names = ["Default Input"]
        for d in devs:
            label = f"{d['id']}: {d['name'][:34]}"
            self._mic_map[label] = d["id"]
            names.append(label)
        self.cb_mic["values"] = names
        if self.gcfg.mic_device_index is not None:
            for k, idx in self._mic_map.items():
                if idx == self.gcfg.mic_device_index:
                    self.v_mic_name.set(k)
                    break

    def _refresh_analyzers(self, select_id: Optional[str] = None) -> None:
        cat = get_analyzer_catalog(str(CONFIG_PATH))
        self._analyzer_map = {}
        labels = []
        target_id = select_id or self._selected_analyzer_id()
        chosen_lbl = ""
        for aid, info in cat.items():
            if not info.get("exists"):
                continue
            badge = "✓" if info.get("verified") else "?"
            tps_tag = f" • {info['tps']}t/s" if info.get("verified") and info.get("tps") else ""
            lbl = f"[{badge}] {info.get('label', aid)}{tps_tag}"
            self._analyzer_map[lbl] = aid
            labels.append(lbl)
            if aid == target_id:
                chosen_lbl = lbl
        self.cb_analyzer["values"] = labels
        if chosen_lbl:
            self.v_analyzer_choice.set(chosen_lbl)
        elif labels:
            self.v_analyzer_choice.set(labels[0])

    def _refresh_sessions(self) -> None:
        sessions = list_sessions(self.v_output_root.get().strip() or "Training Station/staging_datasets/gameplay_sessions")
        self._sessions_map = {}
        labels = []
        for s in sessions:
            stats = s.get("stats") or {}
            if s.get("harvest_discarded"):
                tag = "cleaned"
            elif s.get("integration_verified"):
                tag = "100% verified"
            elif s.get("distilled"):
                tag = "distilled"
            else:
                tag = "raw"
            lbl = f"{s.get('game', '?')} | {s.get('session_id', '?')} ({stats.get('keyframes', 0)}f, {stats.get('ocr_entries', 0)}ocr, {tag})"
            self._sessions_map[lbl] = s["session_dir"]
            labels.append(lbl)
        self.cb_sessions["values"] = labels
        if labels and self.v_session_choice.get() not in self._sessions_map:
            self.v_session_choice.set(labels[0])
        if not self._busy_task:
            self._on_session_selected()

    def _on_session_selected(self, _ev: Any = None) -> None:
        if self._busy_task:
            return
        sdir = self._sessions_map.get(self.v_session_choice.get())
        if not sdir:
            self.btn_discard.configure(state="disabled", text="Discard Media")
            return
        meta_p = Path(sdir) / "session_meta.json"
        ver = verify_session_integration(sdir, cfg_path=str(CONFIG_PATH)) if (Path(sdir) / "session_qa.jsonl").exists() else {"verified_100_pct": False, "reclaimable_mb": 0.0}
        reclaim = float(ver.get("reclaimable_mb") or 0.0)
        if ver.get("verified_100_pct") and reclaim > 0.05:
            self.btn_discard.configure(state="normal", text=f"Discard Media ({reclaim:.0f}MB)")
        else:
            self.btn_discard.configure(state="disabled", text="Cleaned ✓" if (meta_p.exists() and '"harvest_discarded": true' in meta_p.read_text(encoding="utf-8", errors="ignore").lower()) else "Discard Media")
        if meta_p.exists():
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                ds = meta.get("distill_summary")
                if isinstance(ds, dict):
                    vtag = "100% Verified" if ver.get("verified_100_pct") else "Unverified"
                    dtag = f" | Freed {meta.get('freed_mb', 0)}MB" if meta.get("harvest_discarded") else (f" | {reclaim}MB discardable" if reclaim > 0.05 else "")
                    self.lbl_distill_res.configure(
                        text=f"{vtag}: {ds.get('qa_total', 0)} QA ({ds.get('added_weights', ds.get('weights_rows', 0))} weights, {ds.get('fts_inserted', 0)} FTS5, {ds.get('guides_added', 0)} guides){dtag}",
                        fg=OK_FG if ver.get("verified_100_pct") else WARN_FG,
                    )
                    return
            except Exception:
                pass
        self.lbl_distill_res.configure(text=f"Ready to analyze & distill: {Path(sdir).name} (raw session).", fg=MUTED)

    def _init_last_train_status(self) -> None:
        st = get_monitor_status()
        if st.get("status") == "completed":
            best = st.get("best_pct", 0.0)
            stop = st.get("stop_reason", "DONE")
            ts = str(st.get("updated_at") or "")[-8:]
            if st.get("dry_run"):
                self.lbl_train_res.configure(
                    text=f"Last ({ts}) [DRY RUN — no weights trained]: best={best}% ({stop}). Uncheck 'Dry Run' for real GPU training.",
                    fg=WARN_FG,
                )
            else:
                gguf_name = Path(str(st.get("best_gguf") or "")).name or "done"
                self.lbl_train_res.configure(
                    text=f"Last ({ts}): best={best}% ({stop}) -> {gguf_name}",
                    fg=OK_FG,
                )

    def _browse_output(self) -> None:
        chosen = filedialog.askdirectory(title="Select Gameplay Sessions Folder")
        if chosen:
            self.v_output_root.set(chosen)
            self._refresh_sessions()

    def _sync_indicator_from_vars(self) -> None:
        if self._indicator is None:
            self._indicator = GamerenityIndicator(
                corner=self.v_corner.get() or "bottom-right",
                size=int(self.v_dot_size.get()),
                opacity=float(self.v_dot_alpha.get()),
                clickthrough=bool(self.v_clickthrough.get()),
                parent=self,
            )
            self._indicator.start_overlay()
        else:
            self._indicator.reconfigure(
                corner=self.v_corner.get() or "bottom-right",
                size=int(self.v_dot_size.get()),
                opacity=float(self.v_dot_alpha.get()),
                clickthrough=bool(self.v_clickthrough.get()),
            )
        if self.v_dot_enabled.get():
            self._indicator.show()
        else:
            self._indicator.hide()
        if self._engine is not None:
            self._indicator.set_state(self._engine.state)

    def _toggle_dot_visibility(self) -> None:
        self.v_dot_enabled.set(not self.v_dot_enabled.get())
        self._sync_indicator_from_vars()

    def _push_live_toggles(self) -> None:
        if self._engine is not None:
            self._engine.apply_config(self._collect_config())

    def _relaunch_as_admin(self) -> None:
        if sys.platform != "win32":
            return
        self._save_to_config(silent=True)
        if self._engine is not None and self._engine.state != "idle":
            self._engine.stop()
        py_exe = sys.executable
        rc = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            py_exe,
            f'"{os.path.abspath(__file__)}"',
            str(PROJECT_ROOT),
            1,
        )
        if int(rc) > 32:
            self._on_close()
        else:
            self._log("[-] Admin elevation cancelled or failed.")

    def _start_capture(self) -> None:
        self._save_to_config(silent=True)
        self._sync_indicator_from_vars()
        cfg = self._collect_config()
        self._engine = GamerenityCaptureEngine(
            cfg,
            on_state_change=self._on_engine_state,
            on_log=self._log,
        )
        if self._engine.start():
            self.btn_toggle.configure(text="Stop Capture", style="Stop.TButton")

    def _stop_capture(self) -> None:
        if self._engine is not None:
            self._engine.stop()
        self.btn_toggle.configure(text="Start Capture", style="Accent.TButton")
        self._refresh_sessions()

    def _toggle_capture(self) -> None:
        if self._engine is not None and self._engine.state != "idle":
            self._stop_capture()
        else:
            self._start_capture()

    def _on_engine_state(self, state: str, _snap: Dict[str, Any]) -> None:
        if self._indicator is not None:
            self._indicator.set_state(state)

    def _bookmark_now(self) -> None:
        if self._engine is None or self._engine.state == "idle":
            self._log("[!] Start capture first before bookmarking.")
            return
        note = self.txt_note.get("1.0", "end").strip()
        self._engine.add_bookmark(note)

    def _save_note_bookmark(self) -> None:
        if self._engine is None or self._engine.state == "idle":
            self._start_capture()
        self._bookmark_now()
        self.txt_note.delete("1.0", "end")

    def _open_sessions_dir(self) -> None:
        root = Path(self.v_output_root.get().strip() or "Training Station/staging_datasets/gameplay_sessions")
        if not root.is_absolute():
            root = PROJECT_ROOT / root
        root.mkdir(parents=True, exist_ok=True)
        os.startfile(str(root))

    def _set_job_running(self, job_kind: str, start_detail: str) -> None:
        self._busy_task = True
        self._active_job = job_kind
        self._job_start_ts = time.time()
        self._last_job_detail = start_detail
        self.btn_distill.configure(state="disabled")
        self.btn_train.configure(state="disabled")
        self.btn_verify_analyzer.configure(state="disabled")
        self.btn_discard.configure(state="disabled")
        if job_kind in ("distill", "verify_analyzer"):
            btn_txt = "⟳ Verifying..." if job_kind == "verify_analyzer" else "⟳ Analyzing Session..."
            if job_kind == "verify_analyzer":
                self.btn_verify_analyzer.configure(text="⟳...", style="Busy.TButton")
            else:
                self.btn_distill.configure(text=btn_txt, style="Busy.TButton")
            self.pb_distill.start(12)
            self.lbl_distill_res.configure(text=f"◐ [00:00] {start_detail}", fg=ACCENT)
        else:
            lbl_btn = "⟳ Dry-Running..." if job_kind == "train_dry" else "⟳ Training Model..."
            self.btn_train.configure(text=lbl_btn, style="Busy.TButton")
            self.pb_train.start(12)
            self.lbl_train_res.configure(
                text=f"◐ [00:00] {start_detail}",
                fg=WARN_FG if job_kind == "train_dry" else ACCENT,
            )

    def _set_job_finished(self) -> None:
        self._busy_task = False
        self._active_job = ""
        self.pb_distill.stop()
        self.pb_train.stop()
        self.btn_distill.configure(state="normal", text="Analyze & Distill Session", style="Accent.TButton")
        self.btn_verify_analyzer.configure(state="normal", text="Verify", style="TButton")
        self.btn_train.configure(state="normal", text="Train / Improve Model", style="Accent.TButton")

    def _run_verify_analyzer(self) -> None:
        if self._busy_task:
            messagebox.showinfo("Busy", "Another verification, distill, or training job is currently running.")
            return
        aid = self._selected_analyzer_id()
        self._set_job_running("verify_analyzer", f"Verifying analyzer '{aid}'...")
        self._log(f"[*] Verifying analyzer model compatibility & security: {aid}...")

        def _work():
            try:
                res = verify_analyzer_model(aid, cfg_path=str(CONFIG_PATH), log_cb=self._log)
                ok = bool(res.get("verified"))
                msg = (
                    f"Verified ✓ '{aid}' ({res.get('tps', 0)} t/s, load {res.get('load_s', 0)}s, vision={res.get('vision_ok')}, isolated=True)"
                    if ok
                    else f"Verification FAILED for '{aid}': vision={res.get('vision_ok')}, json={res.get('json_ok')}"
                )
                fg = OK_FG if ok else ERR_FG
                self.after(0, lambda: (self._set_job_finished(), self._refresh_analyzers(select_id=aid), self._save_to_config(silent=True), self.lbl_distill_res.configure(text=msg, fg=fg)))
            except Exception as exc:
                self._log(f"[-] Analyzer verification error: {exc}")
                err_txt = f"Verify error ({aid}): {exc}"
                self.after(0, lambda: (self._set_job_finished(), self.lbl_distill_res.configure(text=err_txt, fg=ERR_FG)))

        threading.Thread(target=_work, daemon=True).start()

    def _run_gc_now(self) -> None:
        if self._busy_task:
            return
        sweep = auto_verify_sweep_sessions(cfg_path=str(CONFIG_PATH), delay_s=0.0, log_cb=self._log) if bool(self.v_d_auto_purge.get()) else {"purged_count": 0, "total_freed_mb": 0.0}
        res = run_gamerenity_gc(cfg_path=str(CONFIG_PATH), prune_empty_sessions=True, log_cb=self._log)
        self._refresh_sessions()
        pruned = len(res.get("pruned_empty_sessions") or [])
        self.lbl_distill_res.configure(
            text=f"GC + Auto-Verify: freed {sweep['total_freed_mb']}MB ({sweep['purged_count']} verified) | pruned {pruned} empty | FTS5 compacted={res.get('fts5_compacted')}",
            fg=OK_FG,
        )

    def _confirm_and_discard_selected(self, auto_prompt: bool = False) -> None:
        sdir = self._sessions_map.get(self.v_session_choice.get())
        if not sdir:
            return
        ver = verify_session_integration(sdir, cfg_path=str(CONFIG_PATH))
        if not ver.get("verified_100_pct"):
            if not auto_prompt:
                messagebox.showwarning(
                    "Integration Not 100% Verified",
                    f"Cannot discard '{Path(sdir).name}' yet — database integration checks did not all pass:\n{json.dumps(ver.get('checks') or ver, indent=2)}",
                )
            return
        reclaim = float(ver.get("reclaimable_mb") or 0.0)
        if reclaim <= 0.05:
            if not auto_prompt:
                messagebox.showinfo("Already Cleaned", f"No raw harvest media remains in '{Path(sdir).name}'.")
            return
        ans = messagebox.askyesno(
            "100% Integration Verified — Discard Harvested Media?",
            f"Session '{Path(sdir).name}' is 100% integrated & verified across:\n"
            f"• weights_train.jsonl & distilled_qa.jsonl\n"
            f"• SQLite FTS5 DB (integrity=ok)\n"
            f"• compiled_guides.json (PII/UID scrubbed)\n\n"
            f"Discard newly harvested raw media ({reclaim:.1f} MB of video/audio/frames) now to free disk space?",
        )
        if not ans:
            return
        try:
            out = discard_harvested_session(sdir, cfg_path=str(CONFIG_PATH), confirmed=True, log_cb=self._log)
            self._refresh_sessions()
            self.lbl_distill_res.configure(
                text=f"Discarded raw media in {out['session_id']}: freed {out['freed_mb']} MB (100% DB integration receipt kept).",
                fg=OK_FG,
            )
        except Exception as exc:
            self._log(f"[-] Discard failed: {exc}")
            messagebox.showerror("Discard Error", str(exc))

    def _run_distill(self) -> None:
        if self._busy_task:
            messagebox.showinfo("Busy", "Another distill or training job is currently running.")
            return
        sel = self.v_session_choice.get()
        sdir = self._sessions_map.get(sel)
        if not sdir:
            messagebox.showwarning("No Session", "Record or select a gameplay session first.")
            return
        aid = self._selected_analyzer_id()
        use_lf = bool(self.v_d_longform.get())
        self._save_to_config(silent=True)
        self._set_job_running("distill", f"Starting {Path(sdir).name} ({aid})...")
        self._log(f"[*] Analyzing & distilling session: {Path(sdir).name} (analyzer={aid}, long_form={use_lf})...")

        def _work():
            try:
                res = distill_session(
                    sdir,
                    cfg_path=str(CONFIG_PATH),
                    transcribe_audio=bool(self.v_d_whisper.get()),
                    whisper_model=self.v_d_whisper_model.get() or "tiny.en",
                    caption_frames=bool(self.v_d_vlm.get()),
                    max_vlm_frames=int(self.v_d_vlm_max.get()),
                    use_teacher_llm=bool(self.v_d_teacher.get()),
                    analyzer_id=aid,
                    long_form=use_lf,
                    require_verified_analyzer=True,
                    index_fts5=bool(self.v_d_fts5.get()),
                    update_guides=bool(self.v_d_guides.get()),
                    auto_purge_raw=bool(self.v_d_auto_purge.get()),
                    auto_purge_delay_s=float(self.v_d_purge_delay.get()),
                    log_cb=self._log,
                )
                elapsed = int(max(0.0, time.time() - self._job_start_ts))
                ver_ok = bool((res.get("integration") or {}).get("verified_100_pct"))
                ap = res.get("auto_purge") or {}
                reclaim = 0.0 if ap.get("purged") else float((res.get("integration") or {}).get("reclaimable_mb") or 0.0)
                purge_tag = f" | Auto-Purged {ap.get('freed_mb', 0)}MB ✓" if ap.get("purged") else (" | 100% Verified ✓" if ver_ok else " | Check DB")
                msg = (
                    f"Done in {elapsed // 60:02d}:{elapsed % 60:02d}: {res['qa_total']} QA ({res['added_weights']} weights, {res['fts_inserted']} FTS5, {res['guides_added']} guides)"
                    f"{purge_tag}"
                )

                def _finish_ui():
                    self._set_job_finished()
                    self._refresh_analyzers(select_id=aid)
                    self._refresh_sessions()
                    self.lbl_distill_res.configure(text=msg, fg=OK_FG if ver_ok else WARN_FG)
                    if ver_ok and reclaim > 0.05 and bool(self.v_d_confirm_discard.get()) and not bool(self.v_d_auto_purge.get()):
                        self._confirm_and_discard_selected(auto_prompt=True)

                self.after(0, _finish_ui)
            except Exception as exc:
                self._log(f"[-] Distill failed: {exc}")
                err_txt = f"Error: {exc}"
                self.after(0, lambda: (self._set_job_finished(), self.lbl_distill_res.configure(text=err_txt, fg=ERR_FG)))

        threading.Thread(target=_work, daemon=True).start()

    def _run_improve_model(self) -> None:
        if self._busy_task:
            messagebox.showinfo("Busy", "Another distill or training job is currently running.")
            return
        dom = self.v_target_game.get().strip()
        if dom == "auto":
            dom = (self._engine.active_game if self._engine and self._engine.active_game else "genshin")
        model = self.v_t_model.get().strip() or "lfm3-omni-2b-doctored"
        is_dry = bool(self.v_t_dry.get())
        if not self.v_t_sft.get() and not self.v_t_grpo.get():
            messagebox.showwarning("No Stage Selected", "Enable at least SFT or GRPO before starting training.")
            return
        mode_tag = "DRY RUN" if is_dry else "GPU Train"
        self._set_job_running("train_dry" if is_dry else "train", f"Starting {mode_tag} ({dom} / {model})...")
        self._log(f"[*] Starting recipe improvement [{mode_tag}] ({dom} / {model})...")

        def _work():
            try:
                summary = run_retrain_recipe(
                    str(CONFIG_PATH),
                    domain=dom,
                    base_model=model,
                    max_cycles=int(self.v_t_cycles.get()),
                    pairs_per_cycle=int(self.v_t_pairs.get()),
                    quant_type=self.v_t_quant.get() or "Q4_K_M",
                    use_sft=bool(self.v_t_sft.get()),
                    use_grpo=bool(self.v_t_grpo.get()),
                    dry_run=is_dry,
                    log_cb=self._log,
                )
                elapsed = int(max(0.0, time.time() - self._job_start_ts))
                best = summary.get("best_pct", 0.0)
                stop = summary.get("stop_reason", "DONE")
                gguf_name = Path(str(summary.get("best_gguf") or "")).name or "none"
                self._log(f"[+] Improvement complete ({elapsed}s): best={best}% | stop={stop} | gguf={summary.get('best_gguf')}")
                if is_dry:
                    done_txt = f"Done in {elapsed}s [DRY RUN — simulated, no weights updated]: best={best}% ({stop}). Uncheck 'Dry Run' for real GPU training."
                    done_fg = WARN_FG
                else:
                    done_txt = f"Done in {elapsed // 60:02d}:{elapsed % 60:02d}: best={best}% ({stop}) -> {gguf_name}"
                    done_fg = OK_FG
                self.after(0, lambda: (self._set_job_finished(), self.lbl_train_res.configure(text=done_txt, fg=done_fg)))
            except Exception as exc:
                self._log(f"[-] Model improvement error: {exc}")
                err_txt = f"Error: {exc}"
                self.after(0, lambda: (self._set_job_finished(), self.lbl_train_res.configure(text=err_txt, fg=ERR_FG)))

        threading.Thread(target=_work, daemon=True).start()

    def _open_training_station(self) -> None:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pyw if pyw.exists() else sys.executable)
        subprocess.Popen([exe, str(STATION_DIR / "Station.py"), "--gui"], cwd=str(PROJECT_ROOT))

    def _clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    # ---------------- Global Hotkey & Tick ----------------
    def _register_bookmark_hotkey(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        if self._hotkey_registered:
            try:
                user32.UnregisterHotKey(None, self._HOTKEY_ID)
            except Exception:
                pass
            self._hotkey_registered = False
        if self.v_hotkey.get():
            # MOD_ALT (0x1) | MOD_CONTROL (0x2), VK_B (0x42)
            try:
                if user32.RegisterHotKey(None, self._HOTKEY_ID, 0x0001 | 0x0002, 0x42):
                    self._hotkey_registered = True
            except Exception:
                pass

    def _poll_hotkey(self) -> None:
        if sys.platform != "win32" or not self._hotkey_registered:
            return
        try:
            msg = ctypes.wintypes.MSG()
            user32 = ctypes.windll.user32
            while user32.PeekMessageW(ctypes.byref(msg), None, 0x0312, 0x0312, 1):
                if msg.wParam == self._HOTKEY_ID:
                    self._bookmark_now()
        except Exception:
            pass

    def _tick(self) -> None:
        if self._instance_lock and INSTANCE_FILE.exists():
            try:
                inst = json.loads(INSTANCE_FILE.read_text(encoding="utf-8"))
                if inst.get("token") and inst.get("token") != self._instance_token:
                    self._on_close()
                    return
            except Exception:
                pass
        # Drain logs
        lines = []
        while not self._log_q.empty():
            try:
                lines.append(self._log_q.get_nowait())
            except queue.Empty:
                break
        if lines:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", "\n".join(lines) + "\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        self._poll_hotkey()

        # Auto-start check when idle
        if (self._engine is None or self._engine.state == "idle") and self.v_auto_start.get():
            det_game, _, _ = detect_foreground_game(self.v_custom_match.get())
            tgt = self.v_target_game.get()
            if det_game and (tgt == "auto" or det_game == tgt):
                self._log(f"[Auto] Detected {det_game}; starting capture...")
                self._start_capture()

        # Update live job status + header
        spin = _SPINNER[self._spin_idx % len(_SPINNER)]
        self._spin_idx += 1
        job_secs = int(max(0.0, time.time() - self._job_start_ts)) if self._busy_task else 0
        job_mmss = f"{job_secs // 60:02d}:{job_secs % 60:02d}"
        job_banner = ""

        if self._busy_task and self._active_job in ("distill", "verify_analyzer"):
            detail = self._last_job_detail or "Working..."
            pfx = "Verifying Analyzer" if self._active_job == "verify_analyzer" else "Step 1 Analyzing"
            job_banner = f"{pfx} | {detail}"[:86]
            self.lbl_distill_res.configure(text=f"{spin} [{job_mmss}] {detail}", fg=ACCENT)
        elif self._busy_task and self._active_job in ("train", "train_dry"):
            mon = get_monitor_status()
            if mon.get("status") == "running":
                cyc = f"Cycle {mon.get('current_cycle', 0)}/{mon.get('max_cycles', self.v_t_cycles.get())}"
                stg = _STAGE_LABELS.get(str(mon.get("stage", "")), str(mon.get("stage", "working")))
                best = f"Best {mon.get('best_pct', 0.0)}%"
                prefix = f"{cyc} • {stg} • {best}"
            else:
                prefix = "Starting recipe..."
            detail = self._last_job_detail
            full_line = f"{prefix} — {detail}" if detail and detail not in prefix else prefix
            job_banner = full_line[:86]
            self.lbl_train_res.configure(
                text=f"{spin} [{job_mmss}] {full_line}",
                fg=WARN_FG if self._active_job == "train_dry" else ACCENT,
            )

        if self._engine is not None and self._engine.state != "idle":
            st = self._engine.get_stats()
            state = st["state"]
            color = STATE_COLORS.get(state, MUTED)
            extra = f" + {'DISTILL' if self._active_job == 'distill' else 'TRAIN'}" if self._busy_task else ""
            self.lbl_status.configure(text=f"● {state.upper()}{extra}", fg=color)
            self.lbl_game.configure(text=f"Game: {st['game'] or '—'}")
            secs = int(st["elapsed_s"])
            self.lbl_timer.configure(text=f"{secs // 60:02d}:{secs % 60:02d}")
            self.lbl_counters.configure(
                text=f"Frames: {st['keyframes']} | Clips: {st['video_clips']} | Audio: {st['audio_chunks']} | OCR: {st['ocr_entries']} | {st['disk_mb']} MB",
                fg=MUTED,
            )
            if self._indicator is not None:
                self._indicator.set_state(state)
        elif self._busy_task:
            det_game, _, _ = detect_foreground_game(self.v_custom_match.get())
            if self._active_job == "verify_analyzer":
                hdr_txt, hdr_fg = f"{spin} VERIFYING", ACCENT
            elif self._active_job == "distill":
                hdr_txt, hdr_fg = f"{spin} DISTILLING", ACCENT
            elif self._active_job == "train_dry":
                hdr_txt, hdr_fg = f"{spin} DRY RUN", WARN_FG
            else:
                hdr_txt, hdr_fg = f"{spin} TRAINING", ACCENT
            self.lbl_status.configure(text=hdr_txt, fg=hdr_fg)
            self.lbl_game.configure(text=f"Game: {det_game or '—'}")
            self.lbl_timer.configure(text=job_mmss)
            self.lbl_counters.configure(text=job_banner or "Working...", fg=hdr_fg)
        else:
            det_game, _, _ = detect_foreground_game(self.v_custom_match.get())
            self.lbl_status.configure(text="● IDLE", fg=MUTED)
            self.lbl_game.configure(text=f"Game: {det_game or '—'}")
            self.lbl_timer.configure(text="00:00")
            if self._engine is None:
                self.lbl_counters.configure(text="Frames: 0 | Clips: 0 | Audio: 0 | OCR: 0 | 0.0 MB", fg=MUTED)
            now_av = time.time()
            if bool(self.v_d_auto_purge.get()) and (now_av - self._last_autoverify_ts) >= 20.0:
                self._last_autoverify_ts = now_av
                delay_s = float(self.v_d_purge_delay.get())

                def _bg_autoverify():
                    try:
                        sw = auto_verify_sweep_sessions(cfg_path=str(CONFIG_PATH), delay_s=min(delay_s, 5.0), log_cb=self._log)
                        if sw.get("purged_count", 0) > 0:
                            self.after(0, self._refresh_sessions)
                    except Exception:
                        pass

                threading.Thread(target=_bg_autoverify, daemon=True).start()

        self.after(300, self._tick)

    def _on_close(self) -> None:
        if sys.platform == "win32" and self._hotkey_registered:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, self._HOTKEY_ID)
            except Exception:
                pass
        if self._engine is not None and self._engine.state != "idle":
            self._engine.stop()
        if self._indicator is not None:
            self._indicator.close()
        self._save_to_config(silent=True)
        self.destroy()


def main() -> None:
    app = GamerenityMiniUI()
    app.mainloop()


if __name__ == "__main__":
    main()
