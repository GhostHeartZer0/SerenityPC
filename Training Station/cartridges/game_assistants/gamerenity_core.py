import ctypes
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_STATION_DIR = str(Path(__file__).resolve().parents[2])
if _STATION_DIR not in sys.path:
    sys.path.insert(0, _STATION_DIR)

from cartridges.game_assistants.gamerenity_recorder import (
    GamerenityCaptureConfig,
    GamerenityCaptureEngine,
    auto_verify_and_purge_session,
    auto_verify_sweep_sessions,
    detect_foreground_game,
    discard_harvested_session,
    distill_session,
    get_analyzer_catalog,
    is_analyzer_verified,
    is_current_process_admin,
    is_process_elevated,
    list_mic_devices,
    list_sessions,
    run_gamerenity_gc,
    sanitize_gameplay_text,
    trim_and_dedup_seeds,
    verify_analyzer_model,
    verify_session_integration,
)

STATE_COLORS: Dict[str, str] = {
    "recording": "#00ff88",  # Truthful green light: actively recording
    "armed": "#f59e0b",      # Amber: armed, waiting for game focus
    "idle": "#333333",       # Gray: idle / stopped
    "error": "#ef4444",      # Red: error / disabled harvesters
}


class GamerenityIndicator:
    """
    Subtle, translucent, click-through floating indicator in screen corner.
    Turns green ONLY when GamerenityCaptureEngine is actively recording.
    """

    def __init__(
        self,
        corner: str = "bottom-right",
        size: Any = (28, 28),
        opacity: float = 0.78,
        active_color: str = "#00ff88",
        idle_color: str = "#333333",
        armed_color: str = "#f59e0b",
        error_color: str = "#ef4444",
        clickthrough: bool = True,
        parent: Optional[Any] = None,
    ):
        self.corner = corner
        if isinstance(size, (list, tuple)) and len(size) >= 2:
            self.size = (int(size[0]), int(size[1]))
        else:
            sz = int(size)
            self.size = (sz, sz)
        self.opacity = float(opacity)
        self.active_color = active_color
        self.idle_color = idle_color
        self.armed_color = armed_color
        self.error_color = error_color
        self.clickthrough = bool(clickthrough)
        self.parent = parent

        self.state: str = "idle"
        self.is_capturing: bool = False
        self._root = None
        self._owns_tk = False
        self._canvas = None
        self._indicator_dot = None
        self._visible = False

    def _compute_geometry(self) -> str:
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        w, h = self.size
        if self.corner == "bottom-right":
            x, y = sw - w - 20, sh - h - 52
        elif self.corner == "bottom-left":
            x, y = 20, sh - h - 52
        elif self.corner == "top-right":
            x, y = sw - w - 20, 20
        else:
            x, y = 20, 20
        return f"{w}x{h}+{x}+{y}"

    def _apply_clickthrough(self) -> None:
        if sys.platform != "win32" or self._root is None:
            return
        try:
            self._root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self._root.winfo_id()) or self._root.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if self.clickthrough:
                style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            else:
                style = (style & ~WS_EX_TRANSPARENT) | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception:
            pass

    def _build_widgets(self) -> None:
        import tkinter as tk

        if self.parent is not None:
            self._root = tk.Toplevel(self.parent)
            self._owns_tk = False
        else:
            self._root = tk.Tk()
            self._owns_tk = True

        self._root.overrideredirect(True)
        self._root.attributes("-topmost", True)
        self._root.attributes("-alpha", self.opacity)
        self._root.configure(bg="#0d0f14")
        self._root.geometry(self._compute_geometry())

        w, h = self.size
        self._canvas = tk.Canvas(self._root, width=w, height=h, bg="#0d0f14", highlightthickness=0)
        self._canvas.pack(fill="both", expand=True)

        pad = max(3, min(w, h) // 5)
        self._indicator_dot = self._canvas.create_oval(
            pad, pad, w - pad, h - pad,
            fill=self._color_for_state(self.state),
            outline="#555555",
            width=1,
        )
        self._apply_clickthrough()
        self._visible = True

    def start_overlay(self) -> None:
        """Create overlay attached to parent (main thread) or standalone Tk loop."""
        try:
            if self._root is not None:
                self.show()
                return
            self._build_widgets()
            if self._owns_tk:
                self._root.mainloop()
        except Exception as exc:
            print(f"[-] Indicator notice: {exc}")

    def _color_for_state(self, state: str) -> str:
        if state == "recording":
            return self.active_color
        if state == "armed":
            return self.armed_color
        if state == "error":
            return self.error_color
        return self.idle_color

    def _apply_dot_color(self, state: str) -> None:
        if self._canvas and self._indicator_dot:
            try:
                self._canvas.itemconfig(self._indicator_dot, fill=self._color_for_state(state))
            except Exception:
                pass

    def set_state(self, state: str) -> None:
        norm = state if state in STATE_COLORS else "idle"
        self.state = norm
        self.is_capturing = (norm == "recording")
        if self._root is not None:
            try:
                self._root.after(0, lambda s=norm: self._apply_dot_color(s))
            except Exception:
                pass

    def set_capturing(self, capturing: bool) -> None:
        self.set_state("recording" if capturing else "idle")

    def reconfigure(
        self,
        *,
        corner: Optional[str] = None,
        size: Optional[int] = None,
        opacity: Optional[float] = None,
        clickthrough: Optional[bool] = None,
    ) -> None:
        if corner is not None:
            self.corner = corner
        if size is not None:
            sz = max(14, int(size))
            self.size = (sz, sz)
        if opacity is not None:
            self.opacity = max(0.2, min(1.0, float(opacity)))
        if clickthrough is not None:
            self.clickthrough = bool(clickthrough)
        if self._root is None:
            return

        def _apply():
            try:
                w, h = self.size
                self._root.attributes("-alpha", self.opacity)
                self._root.geometry(self._compute_geometry())
                if self._canvas and self._indicator_dot:
                    self._canvas.config(width=w, height=h)
                    pad = max(3, min(w, h) // 5)
                    self._canvas.coords(self._indicator_dot, pad, pad, w - pad, h - pad)
                self._apply_clickthrough()
            except Exception:
                pass

        try:
            self._root.after(0, _apply)
        except Exception:
            pass

    def show(self) -> None:
        if self._root is None:
            if self.parent is not None:
                self.start_overlay()
            return
        try:
            self._root.after(0, self._root.deiconify)
            self._visible = True
        except Exception:
            pass

    def hide(self) -> None:
        if self._root is None:
            return
        try:
            self._root.after(0, self._root.withdraw)
            self._visible = False
        except Exception:
            pass

    def close(self) -> None:
        if self._root is not None:
            try:
                self._root.destroy()
            except Exception:
                pass
        self._root = None
        self._canvas = None
        self._indicator_dot = None
        self._visible = False


class GamerenityGuideManager:
    """
    Manages game-specific guide databases and categorized views
    (rules, controls, combat, flight, etc.).
    """

    def __init__(self, guides_dir: Optional[str] = None):
        self.guides_dir = Path(guides_dir or "Training Station/staging_datasets/user_guides")
        self.guides_dir.mkdir(parents=True, exist_ok=True)

    def list_games(self) -> List[str]:
        return [d.name for d in self.guides_dir.iterdir() if d.is_dir()]

    def get_game_breakdown(self, game_id: str) -> Dict[str, Any]:
        guide_file = self.guides_dir / game_id / "compiled_guides.json"
        if not guide_file.exists():
            return {"game_id": game_id, "categories": {}, "total_entries": 0}
        try:
            with open(guide_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {
                "game_id": game_id,
                "categories": {cat: len(items) for cat, items in data.items()},
                "total_entries": sum(len(items) for items in data.values()),
            }
        except Exception as e:
            return {"error": str(e)}

    def get_category_snippets(self, game_id: str, category: str, limit: int = 10) -> List[Dict[str, Any]]:
        guide_file = self.guides_dir / game_id / "compiled_guides.json"
        if not guide_file.exists():
            return []
        try:
            with open(guide_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get(category, [])[:limit]
        except Exception:
            return []


__all__ = [
    "GamerenityCaptureConfig",
    "GamerenityCaptureEngine",
    "GamerenityGuideManager",
    "GamerenityIndicator",
    "STATE_COLORS",
    "auto_verify_and_purge_session",
    "auto_verify_sweep_sessions",
    "detect_foreground_game",
    "discard_harvested_session",
    "distill_session",
    "get_analyzer_catalog",
    "is_analyzer_verified",
    "is_current_process_admin",
    "is_process_elevated",
    "list_mic_devices",
    "list_sessions",
    "run_gamerenity_gc",
    "sanitize_gameplay_text",
    "trim_and_dedup_seeds",
    "verify_analyzer_model",
    "verify_session_integration",
]
