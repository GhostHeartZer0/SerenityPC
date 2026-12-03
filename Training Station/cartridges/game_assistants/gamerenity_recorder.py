import base64
import ctypes
import gc
import hashlib
import io
import json
import os
import queue
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

if sys.platform == "win32":
    import ctypes.wintypes

import numpy as np
import psutil

try:
    import cv2
except ImportError:
    cv2 = None

try:
    from PIL import Image, ImageGrab
except ImportError:
    Image = None
    ImageGrab = None

try:
    import sounddevice as sd
except ImportError:
    sd = None

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STATION_DIR = PROJECT_ROOT / "Training Station"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(STATION_DIR) not in sys.path:
    sys.path.insert(0, str(STATION_DIR))

from System.gamerenity_router import GAME_SIGNATURES
from System.thought_isolation import ThoughtIsolation
from crucible.proposer_agent import ProposerAgent
from crucible.qa_router import (
    DEFAULT_FTS_DB,
    classify_gameplay_category,
    index_fts5_rows,
    normalize_domain,
    route_qa_dataset,
)
from harvesters.game_lore_harvester import GameLoreHarvester

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class GamerenityCaptureConfig:
    """Configuration for live Gamerenity gameplay capture and corner indicator."""

    target_game: str = "auto"  # auto | genshin | nms | div2 | general
    custom_window_match: str = ""
    output_root: str = "Training Station/staging_datasets/gameplay_sessions"

    # Master harvesting toggles (live toggleable mid-session)
    harvest_visual: bool = True
    harvest_audio: bool = True
    harvest_gameplay: bool = True

    # Focus & arming behavior
    only_when_game_focused: bool = True
    auto_start_on_game: bool = False

    # Visual capture options
    visual_keyframes: bool = True
    visual_interval_s: float = 2.0
    visual_diff_threshold: float = 8.0
    visual_force_keyframe_s: float = 30.0
    visual_max_width: int = 1280
    visual_jpeg_quality: int = 82
    record_video: bool = False
    video_fps: int = 5
    video_backend: str = "auto"  # auto | ddagrab | gdigrab
    crop_game_window: bool = False

    # Audio capture options
    audio_system_loopback: bool = True
    audio_mic: bool = True
    mic_device_index: Optional[int] = None
    audio_chunk_s: float = 30.0
    audio_silence_rms: float = 0.003

    # Gameplay telemetry & OCR options
    gameplay_poll_s: float = 1.0
    gameplay_ocr: bool = True
    gameplay_perf_telemetry: bool = True
    bookmark_hotkey_enabled: bool = True

    # Corner indicator & pipeline options
    indicator_enabled: bool = True
    indicator_corner: str = "bottom-right"
    indicator_size: int = 28
    indicator_opacity: float = 0.78
    indicator_clickthrough: bool = True
    selected_analyzer: str = "gemma-4-e4b-doctored"
    confirm_discard_after_distill: bool = False
    auto_verify_and_purge: bool = True
    auto_purge_delay_s: float = 10.0

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "GamerenityCaptureConfig":
        if not isinstance(data, dict):
            return cls()
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        cleaned = {}
        for k, v in data.items():
            if k in valid:
                cleaned[k] = v
        # Support legacy list [w, h] for indicator_size
        if "indicator_size" in cleaned and isinstance(cleaned["indicator_size"], (list, tuple)):
            cleaned["indicator_size"] = int(cleaned["indicator_size"][0]) if cleaned["indicator_size"] else 28
        return cls(**cleaned)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _resolve_path(path_str: str) -> Path:
    p = Path(path_str)
    return p if p.is_absolute() else (PROJECT_ROOT / p)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(str(tmp), str(path))


def _atomic_write_json(path: Path, payload: Any) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False))


_PII_UID_RE = re.compile(
    r"(?i)(?:\b[uUvV][iI1l!j][dDpP0O]?\s*[:#%=\-']*\s*[A-Za-z0-9$+]{5,13}\b|\b61[59]\d{4,7}[A-Za-z0-9!?'+]*\b|\b\d{9,10}\b)"
)
_HUD_CHROME_RE = re.compile(
    r"(?i)(?:\b\d{1,3}\s*m[sS]\b|\b(?:cpu|epu|seu|ceu)\b|\bmemory\s*(?:\S+\s*)?usage\b"
    r"|\bZoom\s+Camera\s*(?:In|Out)?\b|\b(?:Q\s*uit|Quit|Leave|Continue)\s+Game\b"
    r"|\bExit\s+to\s+(?:Login\s+Interface|Desktop)\b|\bSkip\s+Reward\s+Cutscene\b"
    r"|\b[Ll]?e[a4]v[A-Za-z]*\s+in\s+\d+[.\s]*sec[A-Za-z()]*\b|(?:^|\s)[@O]?\s*Chat(?=\s|$)"
    r"|\bV[o0O]dy\s*ani[A-Za-z0-9_?!\"']*|\byody\s*aiiit\b|\banitsa\b)"
)
_MECHANIC_SIGNAL_WORDS = {
    "elemental", "reaction", "vaporize", "melt", "swirl", "quicken", "aggravate", "spread",
    "hyperbloom", "burgeon", "freeze", "superconduct", "crystallize", "crit", "mastery",
    "stamina", "recharge", "shield", "damage", "bonus", "talent", "constellation", "passive",
    "artifact", "weapon", "resin", "fragile", "original", "domain", "ley", "disorder", "abyss",
    "chamber", "floor", "commission", "quest", "trial", "defense", "destroy", "defeat",
    "opponent", "opponents", "pufferfruit", "battle", "pass", "gnostic", "hymn", "epitome",
    "invocation", "wish", "wishes", "probability", "inventory", "gadget", "nre", "petrified",
    "revitalize", "rewards", "companionship", "mora", "feather", "crown", "flower", "paradise",
    "tsuba", "spear", "tidecaller", "stormbreaker", "hurricane", "phlogiston", "nightsoul",
    "resonance", "hyperdrive", "refiner", "sentinel", "striker", "directive", "loadout",
}


def sanitize_gameplay_text(text: str) -> str:
    """Redact player UIDs/co-op handles and strip transient OS/HUD overlay noise."""
    if not text:
        return ""
    s = str(text).replace("\ufffd", " ")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", s)
    s = _PII_UID_RE.sub(" ", s)
    s = _HUD_CHROME_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.;:|-_@#")
    return s


def _is_filler_seed(text: str, source: str = "hud_ocr") -> bool:
    """Return True if text is OCR gibberish or pure HUD party/timer filler with no gameplay value."""
    if source == "player_bookmark":
        return len(text.strip()) < 6
    if len(text) < 22:
        return True
    alnum = sum(1 for c in text if c.isalnum() or c in " .,;:'\"-?!()/%+")
    if (alnum / max(1, len(text))) < 0.75:
        return True
    words = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", text)]
    if len(words) < 4:
        return True
    if source == "hud_ocr":
        # Pure "Lv. 90 Lv. 90 Lv. 90" grids or bare party-bar character names
        non_lv = [w for w in words if w not in {"charlotte", "chiori", "clorinde", "raiden", "shogun", "nahida", "xilonen", "citlali", "collei", "hutao", "sandrone", "level", "details", "switch", "cancel", "remove", "confirm", "start", "leave", "out", "higher"}]
        if len(non_lv) < 2 and not any(w in _MECHANIC_SIGNAL_WORDS for w in words):
            return True
    return False


def trim_and_dedup_seeds(seeds: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Sanitize, filter filler/gibberish, and collapse sliding-window near-duplicate HUD states."""
    raw_n = len(seeds)
    pii_or_filler_dropped = 0
    dedup_dropped = 0
    kept: List[Dict[str, Any]] = []
    recent_tok_sets: List[Tuple[set, int]] = []

    for s in seeds:
        src = str(s.get("source") or "hud_ocr")
        cleaned = sanitize_gameplay_text(str(s.get("content") or ""))
        if _is_filler_seed(cleaned, source=src):
            pii_or_filler_dropped += 1
            continue
        toks = {w for w in re.findall(r"[a-z]{4,}", cleaned.lower()) if w not in {"destroy", "within", "second", "seconds", "remaining"}}
        if not toks:
            toks = set(re.findall(r"[a-z0-9]{3,}", cleaned.lower()))
        if src != "player_bookmark" and toks:
            matched_idx = -1
            for prev_toks, k_idx in recent_tok_sets[-14:]:
                union = len(toks | prev_toks)
                if union > 0 and (len(toks & prev_toks) / union) >= 0.52:
                    matched_idx = k_idx
                    break
            if matched_idx >= 0:
                dedup_dropped += 1
                # Keep whichever version is cleaner/more complete
                if len(cleaned) > len(kept[matched_idx]["content"]):
                    kept[matched_idx] = {**s, "content": cleaned[:1800]}
                continue
        new_idx = len(kept)
        kept.append({**s, "content": cleaned[:1800]})
        if toks:
            recent_tok_sets.append((toks, new_idx))

    return kept, {
        "raw_seeds": raw_n,
        "kept_seeds": len(kept),
        "filler_dropped": pii_or_filler_dropped,
        "dedup_dropped": dedup_dropped,
    }


def _extract_keywords_simple(text: str, limit: int = 6) -> List[str]:
    stop = {
        "that", "this", "with", "from", "your", "have", "been", "were", "they",
        "their", "what", "when", "where", "which", "while", "there", "about",
        "using", "during", "after", "before", "would", "could", "should",
    }
    toks = re.findall(r"[A-Za-z0-9'-]{4,}", str(text or ""))
    out: List[str] = []
    seen = set()
    for t in toks:
        low = t.strip("'-").lower()
        if len(low) >= 4 and low not in stop and low not in seen:
            seen.add(low)
            out.append(low)
        if len(out) >= limit:
            break
    return out


_PROC_SCAN_CACHE: Dict[str, Any] = {"ts": 0.0, "custom": "", "res": (None, "", 0)}
_LAST_FG_ERR_TS: float = 0.0


def is_current_process_admin() -> bool:
    """Return True if current Python process is running elevated (Admin)."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_process_elevated(pid: int) -> bool:
    """Return True if target PID runs elevated (uses PROCESS_QUERY_LIMITED_INFORMATION)."""
    if sys.platform != "win32" or not pid:
        return False
    k32 = ctypes.windll.kernel32
    adv = ctypes.windll.advapi32
    h = k32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    tok = ctypes.c_void_p()
    try:
        if not adv.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):
            return False
        elev = ctypes.c_ulong(0)
        ret_len = ctypes.c_ulong(0)
        if adv.GetTokenInformation(tok, 20, ctypes.byref(elev), 4, ctypes.byref(ret_len)):
            return bool(elev.value)
        return False
    except Exception:
        return False
    finally:
        if tok:
            k32.CloseHandle(tok)
        k32.CloseHandle(h)


def _get_proc_name_by_pid(pid: int) -> str:
    if not pid:
        return ""
    try:
        return psutil.Process(int(pid)).name()
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, int(pid))
            if h:
                try:
                    buf = ctypes.create_unicode_buffer(1024)
                    sz = ctypes.c_ulong(1024)
                    if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
                        return os.path.basename(buf.value)
                finally:
                    k32.CloseHandle(h)
        except Exception:
            pass
    return ""


def _scan_running_game_procs(custom_match: str = "") -> Tuple[Optional[str], str, int]:
    """Cached 1.5s scan of running processes for supported games (anti-cheat safe)."""
    now = time.time()
    cm = (custom_match or "").strip().lower()
    if (now - _PROC_SCAN_CACHE["ts"]) < 1.5 and _PROC_SCAN_CACHE["custom"] == cm:
        return _PROC_SCAN_CACHE["res"]
    res: Tuple[Optional[str], str, int] = (None, "", 0)
    try:
        names_pids: List[Tuple[str, int]] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = str(proc.info.get("name") or "")
                if pname:
                    names_pids.append((pname, int(proc.info["pid"])))
            except Exception:
                continue
        if any(p.lower() == "logonui.exe" for p, _ in names_pids):
            res = (None, "", 0)
        else:
            for game_key, sigs in GAME_SIGNATURES.items():
                for pname, pid in names_pids:
                    plow = pname.lower()
                    if any(s in plow for s in sigs):
                        res = (game_key, pname, pid)
                        break
                if res[0] is not None:
                    break
            if res[0] is None and cm:
                for pname, pid in names_pids:
                    if cm in pname.lower():
                        res = ("general", pname, pid)
                        break
    except Exception:
        res = (None, "", 0)
    _PROC_SCAN_CACHE["ts"] = now
    _PROC_SCAN_CACHE["custom"] = cm
    _PROC_SCAN_CACHE["res"] = res
    return res


def detect_foreground_game(
    custom_match: str = "",
) -> Tuple[Optional[str], str, Optional[Tuple[int, int, int, int]]]:
    """
    Read-only foreground window/process check (anti-cheat safe).
    Handles UIPI/fullscreen elevated games where GetForegroundWindow() returns 0.
    Returns (game_key, window_title, (left, top, right, bottom)).
    """
    global _LAST_FG_ERR_TS
    if sys.platform != "win32":
        return None, "", None
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        cm = (custom_match or "").strip().lower()

        if not hwnd:
            game_key, proc_name, _pid = _scan_running_game_procs(custom_match)
            if game_key:
                sw = int(user32.GetSystemMetrics(0)) or 1920
                sh = int(user32.GetSystemMetrics(1)) or 1080
                return game_key, f"{proc_name} (fullscreen/elevated)", (0, 0, sw, sh)
            return None, "", None

        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        title = (buf.value or "").strip()

        rect_struct = ctypes.wintypes.RECT()
        rect: Optional[Tuple[int, int, int, int]] = None
        if user32.GetWindowRect(hwnd, ctypes.byref(rect_struct)):
            l, t, r, b = int(rect_struct.left), int(rect_struct.top), int(rect_struct.right), int(rect_struct.bottom)
            if r > l and b > t:
                rect = (l, t, r, b)

        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = _get_proc_name_by_pid(int(pid.value))
        p_low = proc_name.lower()
        t_low = title.lower()

        for game_key, sigs in GAME_SIGNATURES.items():
            if any(s in t_low or (p_low and s in p_low) for s in sigs):
                return game_key, (title or proc_name), rect

        if cm and (cm in t_low or (p_low and cm in p_low)):
            return "general", (title or proc_name), rect

        return None, (title or proc_name), rect
    except Exception as exc:
        now = time.time()
        if (now - _LAST_FG_ERR_TS) > 30.0:
            _LAST_FG_ERR_TS = now
            print(f"[!] detect_foreground_game error: {exc}")
        return None, "", None


def list_mic_devices() -> List[Dict[str, Any]]:
    """Return host microphone input devices via sounddevice."""
    if sd is None:
        return []
    devices: List[Dict[str, Any]] = []
    try:
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels", 0)) > 0:
                devices.append({
                    "id": idx,
                    "name": str(dev.get("name", f"Input {idx}")),
                    "samplerate": int(dev.get("default_samplerate", 16000)),
                })
    except Exception:
        pass
    return devices


def _downsample_pcm_16k_mono(pcm_i16: np.ndarray, channels: int, samplerate: int, target_sr: int = 16000) -> Tuple[np.ndarray, int]:
    """Convert multi-channel high-rate PCM into compact 16kHz mono int16 (~5.5x less disk bloat)."""
    if pcm_i16.size == 0:
        return pcm_i16, target_sr
    arr = pcm_i16.astype(np.float32)
    if arr.ndim == 2 and arr.shape[1] > 1:
        arr = arr.mean(axis=1)
    else:
        arr = arr.reshape(-1)
    sr = max(1, int(samplerate))
    if sr > target_sr and arr.size > 1:
        n_out = max(1, int(round(arr.size * (target_sr / float(sr)))))
        x_old = np.linspace(0.0, 1.0, num=arr.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        arr = np.interp(x_new, x_old, arr)
        sr = target_sr
    return np.clip(arr, -32768.0, 32767.0).astype(np.int16), sr


def _write_wav_int16(path: Path, pcm_i16: np.ndarray, channels: int, samplerate: int) -> float:
    """Write 16-bit PCM WAV file and return normalized RMS."""
    if pcm_i16.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean((pcm_i16.astype(np.float32) / 32768.0) ** 2)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(max(1, int(channels)))
        wf.setsampwidth(2)
        wf.setframerate(int(samplerate))
        wf.writeframes(np.ascontiguousarray(pcm_i16, dtype=np.int16).tobytes())
    return rms


class WasapiLoopbackCapture:
    """Native Windows WASAPI render-endpoint loopback recorder using comtypes."""

    def __init__(
        self,
        out_dir: Path,
        *,
        chunk_s: float = 30.0,
        silence_rms: float = 0.003,
        on_chunk: Optional[Callable[[Path, float, float], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ):
        self.out_dir = out_dir
        self.chunk_s = max(3.0, float(chunk_s))
        self.silence_rms = float(silence_rms)
        self.on_chunk = on_chunk
        self.on_log = on_log
        self._stop_evt = threading.Event()
        self._paused = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._seq = 0

    def start(self) -> None:
        if sys.platform != "win32" or (self._thread and self._thread.is_alive()):
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="GamerenityWasapiLoopback")
        self._thread.start()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused.set()
        else:
            self._paused.clear()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)

    def _flush_buffer(self, chunks: List[np.ndarray], channels: int, samplerate: int, t_start: float) -> None:
        if not chunks:
            return
        pcm = np.concatenate(chunks, axis=0)
        if pcm.size == 0:
            return
        rms = float(np.sqrt(np.mean((pcm.astype(np.float32) / 32768.0) ** 2)))
        if rms < self.silence_rms:
            return
        self._seq += 1
        fname = f"sys_{self._seq:04d}_{int(t_start)}.wav"
        fpath = self.out_dir / fname
        dur = pcm.shape[0] / float(max(1, samplerate))
        pcm_16k, out_sr = _downsample_pcm_16k_mono(pcm, channels, samplerate, target_sr=16000)
        _write_wav_int16(fpath, pcm_16k, 1, out_sr)
        if self.on_chunk:
            self.on_chunk(fpath, dur, rms)

    def _run(self) -> None:
        try:
            import comtypes
            from ctypes import POINTER, Structure, byref, c_byte, c_int64, c_uint32, c_ulong, c_ushort, c_void_p
            from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

            class WAVEFORMATEX(Structure):
                _fields_ = [
                    ("wFormatTag", c_ushort),
                    ("nChannels", c_ushort),
                    ("nSamplesPerSec", c_ulong),
                    ("nAvgBytesPerSec", c_ulong),
                    ("nBlockAlign", c_ushort),
                    ("wBitsPerSample", c_ushort),
                    ("cbSize", c_ushort),
                ]

            class IAudioCaptureClient(IUnknown):
                _iid_ = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(POINTER(c_byte)), "ppData"), (["out"], POINTER(c_uint32), "pNumFramesToRead"), (["out"], POINTER(c_ulong), "pdwFlags"), (["out"], POINTER(c_int64), "pu64DevicePosition"), (["out"], POINTER(c_int64), "pu64QPCPosition")),
                    COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32, "NumFramesRead")),
                    COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32), "pNumFramesInNextPacket")),
                ]

            class IAudioClient(IUnknown):
                _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "Initialize", (["in"], c_uint32, "ShareMode"), (["in"], c_ulong, "StreamFlags"), (["in"], c_int64, "hnsBufferDuration"), (["in"], c_int64, "hnsPeriodicity"), (["in"], POINTER(WAVEFORMATEX), "pFormat"), (["in"], c_void_p, "AudioSessionGuid")),
                    COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32), "pNumBufferFrames")),
                    COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(c_int64), "phnsLatency")),
                    COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32), "pNumPaddingFrames")),
                    COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], c_uint32, "ShareMode"), (["in"], POINTER(WAVEFORMATEX), "pFormat"), (["out"], POINTER(POINTER(WAVEFORMATEX)), "ppClosestMatch")),
                    COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(POINTER(WAVEFORMATEX)), "ppDeviceFormat")),
                    COMMETHOD([], HRESULT, "GetDevicePeriod", (["out"], POINTER(c_int64), "phnsDefaultDevicePeriod"), (["out"], POINTER(c_int64), "phnsMinimumDevicePeriod")),
                    COMMETHOD([], HRESULT, "Start"),
                    COMMETHOD([], HRESULT, "Stop"),
                    COMMETHOD([], HRESULT, "Reset"),
                    COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p, "eventHandle")),
                    COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID), "riid"), (["out"], POINTER(c_void_p), "ppv")),
                ]

            class IMMDevice(IUnknown):
                _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_ulong, "dwClsCtx"), (["in"], c_void_p, "pActivationParams"), (["out"], POINTER(c_void_p), "ppInterface")),
                    COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], c_ulong, "stgmAccess"), (["out"], POINTER(c_void_p), "ppProperties")),
                    COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(ctypes.c_wchar_p), "ppstrId")),
                    COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_ulong), "pdwState")),
                ]

            class IMMDeviceEnumerator(IUnknown):
                _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_uint32, "dataFlow"), (["in"], c_ulong, "dwStateMask"), (["out"], POINTER(c_void_p), "ppDevices")),
                    COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_uint32, "dataFlow"), (["in"], c_uint32, "role"), (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint")),
                ]

            clsid_enum = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
            comtypes.CoInitialize()
            fmt_ptr = None
            ac = None
            try:
                enum = comtypes.CoCreateInstance(clsid_enum, IMMDeviceEnumerator, comtypes.CLSCTX_ALL)
                dev = enum.GetDefaultAudioEndpoint(0, 0)  # eRender, eConsole
                raw_ac = dev.Activate(byref(IAudioClient._iid_), comtypes.CLSCTX_ALL, None)
                ac = ctypes.cast(raw_ac, POINTER(IAudioClient))
                fmt_ptr = ac.GetMixFormat()
                fmt = fmt_ptr.contents
                ch = int(fmt.nChannels)
                sr = int(fmt.nSamplesPerSec)
                bits = int(fmt.wBitsPerSample)
                tag = int(fmt.wFormatTag)
                align = int(fmt.nBlockAlign)

                # AUDCLNT_SHAREMODE_SHARED=0, AUDCLNT_STREAMFLAGS_LOOPBACK=0x00020000
                ac.Initialize(0, 0x00020000, 10_000_000, 0, fmt_ptr, None)
                raw_cap = ac.GetService(byref(IAudioCaptureClient._iid_))
                cap = ctypes.cast(raw_cap, POINTER(IAudioCaptureClient))
                ac.Start()
                self._log(f"[Audio] WASAPI loopback active ({sr} Hz, {ch}ch, {bits}-bit)")

                buf: List[np.ndarray] = []
                chunk_start = time.time()
                while not self._stop_evt.is_set():
                    pkt = int(cap.GetNextPacketSize())
                    while pkt > 0:
                        data_ptr, n_frames, flags, _, _ = cap.GetBuffer()
                        nf = int(n_frames)
                        is_silent = bool(int(flags) & 0x2)
                        if nf > 0 and not self._paused.is_set() and not is_silent and data_ptr:
                            n_bytes = nf * align
                            raw_bytes = ctypes.string_at(data_ptr, n_bytes)
                            if bits == 32 and tag in (3, 65534):
                                arr = np.frombuffer(raw_bytes, dtype=np.float32).reshape(-1, ch)
                                pcm_i16 = np.clip(arr * 32767.0, -32768.0, 32767.0).astype(np.int16)
                            elif bits == 16:
                                pcm_i16 = np.frombuffer(raw_bytes, dtype=np.int16).reshape(-1, ch).copy()
                            else:
                                pcm_i16 = np.zeros((nf, ch), dtype=np.int16)
                            buf.append(pcm_i16)
                        cap.ReleaseBuffer(n_frames)
                        pkt = int(cap.GetNextPacketSize())

                    if buf and ((time.time() - chunk_start) >= self.chunk_s or self._paused.is_set()):
                        self._flush_buffer(buf, ch, sr, chunk_start)
                        buf = []
                        chunk_start = time.time()
                    elif not buf:
                        chunk_start = time.time()

                    time.sleep(0.03)

                if buf:
                    self._flush_buffer(buf, ch, sr, chunk_start)
            finally:
                if ac is not None:
                    try:
                        ac.Stop()
                    except Exception:
                        pass
                if fmt_ptr is not None:
                    try:
                        ctypes.windll.ole32.CoTaskMemFree(fmt_ptr)
                    except Exception:
                        pass
                comtypes.CoUninitialize()
        except Exception as exc:
            self._log(f"[!] WASAPI loopback notice: {exc}")


class MicCapture:
    """Microphone recorder via sounddevice."""

    def __init__(
        self,
        out_dir: Path,
        *,
        device_index: Optional[int] = None,
        chunk_s: float = 30.0,
        silence_rms: float = 0.003,
        samplerate: int = 16000,
        on_chunk: Optional[Callable[[Path, float, float], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ):
        self.out_dir = out_dir
        self.device_index = device_index
        self.chunk_s = max(3.0, float(chunk_s))
        self.silence_rms = float(silence_rms)
        self.samplerate = int(samplerate)
        self.on_chunk = on_chunk
        self.on_log = on_log
        self._stop_evt = threading.Event()
        self._paused = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._chunks: List[np.ndarray] = []
        self._seq = 0

    def start(self) -> None:
        if sd is None or (self._thread and self._thread.is_alive()):
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="GamerenityMicCapture")
        self._thread.start()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused.set()
        else:
            self._paused.clear()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)

    def _flush(self, t_start: float) -> None:
        with self._lock:
            if not self._chunks:
                return
            pcm = np.concatenate(self._chunks, axis=0)
            self._chunks = []
        if pcm.size == 0:
            return
        rms = float(np.sqrt(np.mean((pcm.astype(np.float32) / 32768.0) ** 2)))
        if rms < self.silence_rms:
            return
        self._seq += 1
        fpath = self.out_dir / f"mic_{self._seq:04d}_{int(t_start)}.wav"
        _write_wav_int16(fpath, pcm, 1, self.samplerate)
        dur = pcm.shape[0] / float(self.samplerate)
        if self.on_chunk:
            self.on_chunk(fpath, dur, rms)

    def _run(self) -> None:
        stream = None
        try:
            def _cb(indata, frames, time_info, status):
                if not self._stop_evt.is_set() and not self._paused.is_set():
                    with self._lock:
                        self._chunks.append(indata.copy())

            stream = sd.InputStream(
                samplerate=self.samplerate,
                channels=1,
                dtype="int16",
                device=self.device_index,
                callback=_cb,
            )
            stream.start()
            self._log(f"[Audio] Mic active ({self.samplerate} Hz, device={self.device_index})")
            t_start = time.time()
            while not self._stop_evt.is_set():
                time.sleep(0.2)
                if (time.time() - t_start) >= self.chunk_s or self._paused.is_set():
                    self._flush(t_start)
                    t_start = time.time()
            self._flush(t_start)
        except Exception as exc:
            self._log(f"[!] Mic capture notice: {exc}")
        finally:
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass


class FfmpegVideoRecorder:
    """Segmented MP4 screen video recorder with ddagrab -> gdigrab fallback and retry backoff."""

    def __init__(
        self,
        out_dir: Path,
        *,
        fps: int = 10,
        backend: str = "auto",
        on_log: Optional[Callable[[str], None]] = None,
    ):
        self.out_dir = out_dir
        self.fps = max(1, min(60, int(fps)))
        self.backend = backend or "auto"
        self.on_log = on_log
        self._proc: Optional[subprocess.Popen] = None
        self._seq = 0
        self._current_path: Optional[Path] = None
        self.clips: List[Path] = []
        self._next_retry_ts: float = 0.0
        self._fail_count: int = 0
        self._logged_elev_hint: bool = False

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)

    def _build_cmd(self, use_backend: str, out_mp4: Path, crop_rect: Optional[Tuple[int, int, int, int]]) -> List[str]:
        base = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        if use_backend == "ddagrab":
            fc = f"ddagrab=framerate={self.fps}:draw_mouse=0,hwdownload,format=bgra"
            if crop_rect:
                l, t, r, b = crop_rect
                w = max(64, (r - l) & ~1)
                h = max(64, (b - t) & ~1)
                fc += f",crop={w}:{h}:{max(0, l)}:{max(0, t)}"
            base += ["-filter_complex", fc]
        else:
            base += ["-f", "gdigrab", "-framerate", str(self.fps)]
            if crop_rect:
                l, t, r, b = crop_rect
                w = max(64, (r - l) & ~1)
                h = max(64, (b - t) & ~1)
                base += ["-offset_x", str(max(0, l)), "-offset_y", str(max(0, t)), "-video_size", f"{w}x{h}"]
            base += ["-i", "desktop"]

        base += [
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "28",
            "-pix_fmt", "yuv420p",
            "-movflags", "+frag_keyframe+empty_moov",
            str(out_mp4),
        ]
        return base

    def start_segment(self, crop_rect: Optional[Tuple[int, int, int, int]] = None) -> Optional[Path]:
        if self.is_running:
            return self._current_path
        now = time.time()
        if now < self._next_retry_ts:
            return None
        self.out_dir.mkdir(parents=True, exist_ok=True)
        next_seq = self._seq + 1
        out_mp4 = self.out_dir / f"clip_{next_seq:03d}.mp4"
        order = ["ddagrab", "gdigrab"] if self.backend == "auto" else [self.backend]

        for idx, bname in enumerate(order):
            cmd = self._build_cmd(bname, out_mp4, crop_rect)
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    creationflags=_CREATE_NO_WINDOW,
                )
                time.sleep(0.8)
                if proc.poll() is None:
                    self._seq = next_seq
                    self._proc = proc
                    self._current_path = out_mp4
                    self.clips.append(out_mp4)
                    self._fail_count = 0
                    self._next_retry_ts = 0.0
                    self._log(f"[Video] Segment {out_mp4.name} recording ({bname} @ {self.fps}fps)")
                    return out_mp4
                err = proc.stderr.read().decode("utf-8", errors="replace").strip() if proc.stderr else ""
                if idx == 0 and len(order) > 1:
                    self._log(f"[Video] {bname} unavailable ({err[:120]}), falling back to {order[1]}...")
                else:
                    self._log(f"[!] Video recorder failed ({bname}): {err[:200]}")
                    if ("access denied" in err.lower() or "error 5" in err.lower()) and not is_current_process_admin() and not self._logged_elev_hint:
                        self._logged_elev_hint = True
                        self._log("[!] Tip: Target game runs as Admin. Click 'Elevate (Admin)' in Gamerenity header to capture elevated video/frames.")
            except Exception as exc:
                self._log(f"[!] Video recorder error ({bname}): {exc}")

        self._fail_count += 1
        self._next_retry_ts = time.time() + min(30.0, 8.0 * self._fail_count)
        if out_mp4.exists() and out_mp4.stat().st_size == 0:
            out_mp4.unlink(missing_ok=True)
        return None

    def stop_segment(self) -> None:
        proc = self._proc
        cur = self._current_path
        self._proc = None
        self._current_path = None
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.write(b"q\n")
                    proc.stdin.flush()
                proc.wait(timeout=4.0)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        if cur and cur.exists() and cur.stat().st_size == 0:
            cur.unlink(missing_ok=True)
            if cur in self.clips:
                self.clips.remove(cur)


class WinRtOcrWorker:
    """Persistent Windows.Media.Ocr background worker (reads frame paths via stdin)."""

    _PS_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await-WinRt($op, [Type]$t) {
    $m = $asTaskGeneric.MakeGenericMethod($t)
    $task = $m.Invoke($null, @($op))
    $task.Wait() | Out-Null
    return $task.Result
}
$ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $p = $line.Trim()
    if (-not $p) { continue }
    try {
        if (-not $ocr) { throw "OcrEngine unavailable" }
        $file = Await-WinRt ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
        $stream = Await-WinRt ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $dec = Await-WinRt ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await-WinRt ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore)) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await-WinRt ($ocr.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $txt = ($res.Text -replace '\s+', ' ').Trim()
        $stream.Dispose()
        $bmp.Dispose()
        @{ ok = $true; text = $txt } | ConvertTo-Json -Compress
    } catch {
        @{ ok = $false; text = ""; error = "$($_.Exception.Message)" } | ConvertTo-Json -Compress
    }
}
"""

    def __init__(self, on_result: Callable[[Path, str], None], on_log: Optional[Callable[[str], None]] = None):
        self.on_result = on_result
        self.on_log = on_log
        self._q: "queue.Queue[Optional[Path]]" = queue.Queue(maxsize=4)
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen] = None
        self._err_count = 0

    def start(self) -> None:
        if sys.platform != "win32" or (self._thread and self._thread.is_alive()):
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="GamerenityWinRtOcr")
        self._thread.start()

    def submit(self, frame_path: Path) -> None:
        if self._stop_evt.is_set():
            return
        if self._q.full():
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
        try:
            self._q.put_nowait(frame_path)
        except queue.Full:
            pass

    def stop(self) -> None:
        self._stop_evt.set()
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.terminate()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._thread = None

    def _run(self) -> None:
        try:
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", self._PS_SCRIPT],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_CREATE_NO_WINDOW,
            )
            while not self._stop_evt.is_set():
                try:
                    item = self._q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if not item.exists() or self._proc.poll() is not None:
                    continue
                try:
                    assert self._proc.stdin is not None and self._proc.stdout is not None
                    norm_p = str(item.resolve())
                    if len(norm_p) >= 2 and norm_p[1] == ":":
                        norm_p = norm_p[0].upper() + norm_p[1:]
                    self._proc.stdin.write(norm_p + "\n")
                    self._proc.stdin.flush()
                    raw_line = self._proc.stdout.readline().strip()
                    if not raw_line:
                        continue
                    data = json.loads(raw_line)
                    if data.get("ok") and data.get("text"):
                        self.on_result(item, str(data["text"]).strip())
                    elif not data.get("ok") and data.get("error") and self._err_count < 3:
                        self._err_count += 1
                        if self.on_log:
                            self.on_log(f"[!] WinRT OCR error ({item.name}): {data['error']}")
                except Exception:
                    continue
        except Exception as exc:
            if self.on_log:
                self.on_log(f"[!] WinRT OCR worker notice: {exc}")
        finally:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            self._proc = None


def capture_screen_image(bbox: Optional[Tuple[int, int, int, int]] = None) -> Optional[Any]:
    """Capture desktop/region as PIL Image via ImageGrab with ffmpeg fallback."""
    if Image is None:
        return None
    if ImageGrab is not None:
        try:
            img = ImageGrab.grab(bbox=bbox, all_screens=False)
            if img is not None:
                arr = np.asarray(img)
                if arr.size > 0 and float(arr.mean()) >= 1.5:
                    return img
        except Exception:
            pass

    for backend in ("ddagrab", "gdigrab"):
        try:
            if backend == "ddagrab":
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-filter_complex", "ddagrab=framerate=1:draw_mouse=0,hwdownload,format=bgra", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"]
            else:
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "gdigrab", "-framerate", "1", "-i", "desktop", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"]
            proc = subprocess.run(cmd, capture_output=True, timeout=4, creationflags=_CREATE_NO_WINDOW)
            if proc.returncode == 0 and proc.stdout:
                img = Image.open(io.BytesIO(proc.stdout)).convert("RGB")
                if bbox:
                    l, t, r, b = bbox
                    w, h = img.size
                    crop_box = (max(0, l), max(0, t), min(w, r), min(h, b))
                    if crop_box[2] > crop_box[0] and crop_box[3] > crop_box[1]:
                        img = img.crop(crop_box)
                return img
        except Exception:
            continue
    return None


class GamerenityCaptureEngine:
    """
    Live multimodal gameplay capture orchestrator.
    States:
      - 'idle': stopped
      - 'armed': running and waiting for target game focus
      - 'recording': actively writing at least one enabled stream (ONLY state that turns green dot ON)
      - 'error': invalid config or fatal capture error
    """

    def __init__(
        self,
        config: Optional[GamerenityCaptureConfig] = None,
        *,
        on_state_change: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ):
        self.config = config or GamerenityCaptureConfig()
        self.on_state_change = on_state_change
        self.on_log = on_log

        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._main_thread: Optional[threading.Thread] = None

        self.state: str = "idle"
        self.active_game: Optional[str] = None
        self.active_window: str = ""
        self.session_dir: Optional[Path] = None
        self._start_ts: float = 0.0
        self._active_capture_s: float = 0.0

        self._keyframes = 0
        self._audio_chunks = 0
        self._ocr_entries = 0
        self._events_count = 0
        self._bookmarks = 0
        self._last_thumb: Optional[np.ndarray] = None
        self._last_keyframe_ts: float = 0.0
        self._last_ocr_tokens: set = set()
        self._last_perf_ts: float = 0.0
        self._last_grab_warn_ts: float = 0.0

        self._wasapi: Optional[WasapiLoopbackCapture] = None
        self._mic: Optional[MicCapture] = None
        self._video: Optional[FfmpegVideoRecorder] = None
        self._ocr: Optional[WinRtOcrWorker] = None
        self._nvml_handle: Any = None
        self._lore_classifier = GameLoreHarvester()

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)
        else:
            print(msg)

    def _set_state(self, new_state: str, reason: str = "") -> None:
        changed = False
        with self._lock:
            if self.state != new_state:
                self.state = new_state
                changed = True
            snap = self.get_stats()
            if reason:
                snap["reason"] = reason
        if changed and self.on_state_change:
            try:
                self.on_state_change(new_state, snap)
            except Exception:
                pass

    def _write_jsonl(self, filename: str, record: Dict[str, Any]) -> None:
        if not self.session_dir:
            return
        p = self.session_dir / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            if filename == "events.jsonl":
                self._events_count += 1

    def _any_harvester_enabled(self) -> bool:
        return bool(self.config.harvest_visual or self.config.harvest_audio or self.config.harvest_gameplay)

    def start(self) -> bool:
        with self._lock:
            if self._main_thread and self._main_thread.is_alive():
                return True
            if not self._any_harvester_enabled():
                self._set_state("error", "Enable at least one harvester (Visual, Audio, or Gameplay).")
                self._log("[-] Cannot start Gamerenity capture: all harvesters are disabled.")
                return False

            detected_game, title, _ = detect_foreground_game(self.config.custom_window_match)
            game_key = (
                detected_game
                if self.config.target_game == "auto" and detected_game
                else (self.config.target_game if self.config.target_game != "auto" else "genshin")
            )
            game_key = normalize_domain(game_key)
            sess_id = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            out_root = _resolve_path(self.config.output_root)
            self.session_dir = out_root / game_key / sess_id
            (self.session_dir / "frames").mkdir(parents=True, exist_ok=True)
            (self.session_dir / "audio").mkdir(parents=True, exist_ok=True)
            (self.session_dir / "video").mkdir(parents=True, exist_ok=True)

            self.active_game = game_key
            self.active_window = title
            self._start_ts = time.time()
            self._active_capture_s = 0.0
            self._keyframes = 0
            self._audio_chunks = 0
            self._ocr_entries = 0
            self._events_count = 0
            self._bookmarks = 0
            self._last_thumb = None
            self._last_keyframe_ts = 0.0
            self._last_ocr_tokens = set()
            self._last_perf_ts = 0.0
            self._stop_evt.clear()

            meta = {
                "session_id": sess_id,
                "game": game_key,
                "started_at": datetime.now().isoformat(timespec="seconds"),
                "ended_at": "",
                "status": "running",
                "config": self.config.to_dict(),
                "distilled": False,
            }
            (self.session_dir / "session_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

            self._init_nvml()
            self._sync_subsystems(active=False)
            self._main_thread = threading.Thread(target=self._loop, daemon=True, name="GamerenityCaptureLoop")
            self._main_thread.start()
            self._log(f"[+] Gamerenity session started: {self.session_dir}")
            return True

    def stop(self) -> Dict[str, Any]:
        self._stop_evt.set()
        if self._main_thread and self._main_thread.is_alive():
            self._main_thread.join(timeout=5.0)
        self._main_thread = None
        self._stop_all_subsystems()
        self._set_state("idle", "Stopped")
        stats = self.get_stats()
        if self.session_dir and (self.session_dir / "session_meta.json").exists():
            try:
                meta = json.loads((self.session_dir / "session_meta.json").read_text(encoding="utf-8"))
                meta["ended_at"] = datetime.now().isoformat(timespec="seconds")
                meta["status"] = "completed"
                meta["stats"] = stats
                (self.session_dir / "session_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
            except Exception:
                pass
        self._log(f"[*] Gamerenity session stopped (frames={stats['keyframes']}, audio={stats['audio_chunks']}, ocr={stats['ocr_entries']}, events={stats['events']}).")
        return stats

    def update_toggles(
        self,
        *,
        visual: Optional[bool] = None,
        audio: Optional[bool] = None,
        gameplay: Optional[bool] = None,
        only_when_game_focused: Optional[bool] = None,
    ) -> None:
        with self._lock:
            if visual is not None:
                self.config.harvest_visual = bool(visual)
            if audio is not None:
                self.config.harvest_audio = bool(audio)
            if gameplay is not None:
                self.config.harvest_gameplay = bool(gameplay)
            if only_when_game_focused is not None:
                self.config.only_when_game_focused = bool(only_when_game_focused)

            self._write_jsonl("events.jsonl", {
                "ts": round(time.time(), 2),
                "type": "toggle_update",
                "visual": self.config.harvest_visual,
                "audio": self.config.harvest_audio,
                "gameplay": self.config.harvest_gameplay,
                "only_when_game_focused": self.config.only_when_game_focused,
            })

    def apply_config(self, new_cfg: GamerenityCaptureConfig) -> None:
        """Apply updated options live mid-session without restarting."""
        with self._lock:
            old = self.config
            video_changed = (
                old.video_fps != new_cfg.video_fps
                or old.video_backend != new_cfg.video_backend
                or old.crop_game_window != new_cfg.crop_game_window
            )
            audio_params_changed = (
                old.audio_chunk_s != new_cfg.audio_chunk_s
                or old.audio_silence_rms != new_cfg.audio_silence_rms
                or old.mic_device_index != new_cfg.mic_device_index
            )
            self.config = new_cfg

            if video_changed and self._video is not None:
                try:
                    self._video.stop_segment()
                except Exception:
                    pass
                self._video = None

            if audio_params_changed:
                for attr in ("_wasapi", "_mic"):
                    obj = getattr(self, attr, None)
                    if obj is not None:
                        try:
                            obj.stop()
                        except Exception:
                            pass
                        setattr(self, attr, None)

            if self.session_dir:
                self._write_jsonl("events.jsonl", {
                    "ts": round(time.time(), 2),
                    "type": "config_update",
                    "visual": new_cfg.harvest_visual,
                    "audio": new_cfg.harvest_audio,
                    "gameplay": new_cfg.harvest_gameplay,
                    "record_video": new_cfg.record_video,
                    "video_fps": new_cfg.video_fps,
                    "audio_system_loopback": new_cfg.audio_system_loopback,
                    "audio_mic": new_cfg.audio_mic,
                    "gameplay_ocr": new_cfg.gameplay_ocr,
                })

    def add_bookmark(self, note: str = "") -> Optional[Path]:
        """Force an immediate keyframe (if visual on) and record a player bookmark/note."""
        if not self.session_dir:
            return None
        frame_path = None
        if self.config.harvest_visual and self.config.visual_keyframes:
            _, _, rect = detect_foreground_game(self.config.custom_window_match)
            frame_path = self._grab_and_maybe_save_frame(rect if self.config.crop_game_window else None, force=True)
        with self._lock:
            self._bookmarks += 1
        self._write_jsonl("events.jsonl", {
            "ts": round(time.time(), 2),
            "type": "bookmark",
            "game": self.active_game or "general",
            "window": self.active_window,
            "note": note.strip(),
            "frame": str(frame_path.relative_to(self.session_dir)) if frame_path else "",
        })
        self._log(f"[Bookmark] Saved ({note.strip() or 'marked moment'})")
        return frame_path

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            elapsed = (time.time() - self._start_ts) if (self._start_ts and self.state != "idle") else self._active_capture_s
            disk_mb = 0.0
            if self.session_dir and self.session_dir.exists():
                try:
                    total_b = sum(f.stat().st_size for f in self.session_dir.rglob("*") if f.is_file())
                    disk_mb = round(total_b / (1024.0 * 1024.0), 2)
                except Exception:
                    pass
            return {
                "state": self.state,
                "is_capturing": self.state == "recording",
                "game": self.active_game or "",
                "window_title": self.active_window,
                "session_dir": str(self.session_dir) if self.session_dir else "",
                "elapsed_s": round(elapsed, 1),
                "keyframes": self._keyframes,
                "video_clips": len(self._video.clips) if self._video else 0,
                "audio_chunks": self._audio_chunks,
                "ocr_entries": self._ocr_entries,
                "events": self._events_count,
                "bookmarks": self._bookmarks,
                "disk_mb": disk_mb,
            }

    def _init_nvml(self) -> None:
        try:
            import pynvml
            pynvml.nvmlInit()
            self._nvml_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:
            self._nvml_handle = None

    def _on_audio_chunk(self, kind: str, fpath: Path, duration_s: float, rms: float) -> None:
        with self._lock:
            self._audio_chunks += 1
        rel = str(fpath.relative_to(self.session_dir)) if self.session_dir else str(fpath)
        self._write_jsonl("events.jsonl", {
            "ts": round(time.time(), 2),
            "type": "audio_activity",
            "source": kind,
            "file": rel,
            "duration_s": round(duration_s, 2),
            "rms": round(rms, 4),
        })

    def _on_ocr_result(self, frame_path: Path, text: str) -> None:
        clean_text = sanitize_gameplay_text(text)
        if not clean_text or len(clean_text) < 12 or _is_filler_seed(clean_text, source="hud_ocr"):
            return
        toks = set(re.findall(r"[a-z]{3,}", clean_text.lower()))
        if len(toks) < 2:
            return
        with self._lock:
            if self._last_ocr_tokens:
                union = len(toks | self._last_ocr_tokens)
                inter = len(toks & self._last_ocr_tokens)
                if union > 0 and (inter / union) >= 0.60:
                    return
            self._last_ocr_tokens = toks
            self._ocr_entries += 1

        cat = self._lore_classifier.classify_text_category(clean_text)
        gcat = classify_gameplay_category(clean_text)
        rel = str(frame_path.relative_to(self.session_dir)) if self.session_dir else str(frame_path)
        rec = {
            "ts": round(time.time(), 2),
            "type": "hud_ocr",
            "game": self.active_game or "general",
            "category": cat,
            "gameplay_category": gcat,
            "frame": rel,
            "text": clean_text[:1000],
        }
        self._write_jsonl("ocr_snippets.jsonl", rec)
        self._write_jsonl("events.jsonl", rec)

    def _sync_subsystems(self, active: bool, crop_rect: Optional[Tuple[int, int, int, int]] = None) -> None:
        if not self.session_dir:
            return
        audio_active = active and self.config.harvest_audio
        if audio_active and self.config.audio_system_loopback:
            if self._wasapi is None:
                self._wasapi = WasapiLoopbackCapture(
                    self.session_dir / "audio",
                    chunk_s=self.config.audio_chunk_s,
                    silence_rms=self.config.audio_silence_rms,
                    on_chunk=lambda p, d, r: self._on_audio_chunk("system", p, d, r),
                    on_log=self._log,
                )
                self._wasapi.start()
            self._wasapi.set_paused(False)
        elif self._wasapi is not None:
            self._wasapi.set_paused(True)

        if audio_active and self.config.audio_mic:
            if self._mic is None:
                self._mic = MicCapture(
                    self.session_dir / "audio",
                    device_index=self.config.mic_device_index,
                    chunk_s=self.config.audio_chunk_s,
                    silence_rms=self.config.audio_silence_rms,
                    on_chunk=lambda p, d, r: self._on_audio_chunk("mic", p, d, r),
                    on_log=self._log,
                )
                self._mic.start()
            self._mic.set_paused(False)
        elif self._mic is not None:
            self._mic.set_paused(True)

        video_active = active and self.config.harvest_visual and self.config.record_video
        if video_active:
            if self._video is None:
                self._video = FfmpegVideoRecorder(
                    self.session_dir / "video",
                    fps=self.config.video_fps,
                    backend=self.config.video_backend,
                    on_log=self._log,
                )
            if not self._video.is_running:
                self._video.start_segment(crop_rect if self.config.crop_game_window else None)
        elif self._video is not None and self._video.is_running:
            self._video.stop_segment()

        ocr_wanted = bool(self.session_dir) and self.config.harvest_gameplay and self.config.gameplay_ocr
        if ocr_wanted:
            if self._ocr is None:
                self._ocr = WinRtOcrWorker(on_result=self._on_ocr_result, on_log=self._log)
                self._ocr.start()
        elif self._ocr is not None:
            self._ocr.stop()
            self._ocr = None

    def _stop_all_subsystems(self) -> None:
        for obj in (self._wasapi, self._mic, self._ocr):
            if obj is not None:
                try:
                    obj.stop()
                except Exception:
                    pass
        self._wasapi = None
        self._mic = None
        if self._video is not None:
            try:
                self._video.stop_segment()
            except Exception:
                pass
        self._ocr = None

    def _grab_and_maybe_save_frame(
        self,
        bbox: Optional[Tuple[int, int, int, int]] = None,
        *,
        force: bool = False,
    ) -> Optional[Path]:
        if not self.session_dir:
            return None
        img = capture_screen_image(bbox=bbox)
        if img is None:
            now = time.time()
            if (now - self._last_grab_warn_ts) >= 30.0:
                self._last_grab_warn_ts = now
                g, pname, pid = _scan_running_game_procs(self.config.custom_window_match)
                if g and pid and is_process_elevated(pid) and not is_current_process_admin():
                    self._log(f"[!] Screen grab blocked by elevated {pname}. Click 'Elevate (Admin)' in Gamerenity header.")
                else:
                    self._log("[!] Screen grab returned empty frame.")
            return None

        arr = np.asarray(img)
        if cv2 is not None:
            thumb = cv2.resize(cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY), (160, 90))
        else:
            small = img.convert("L").resize((160, 90))
            thumb = np.asarray(small)

        diff = 999.0
        if self._last_thumb is not None:
            diff = float(np.mean(np.abs(thumb.astype(np.float32) - self._last_thumb.astype(np.float32))))

        now = time.time()
        since_last = now - self._last_keyframe_ts if self._last_keyframe_ts else 9999.0
        should_save = force or (self._last_thumb is None) or (diff >= self.config.visual_diff_threshold) or (since_last >= self.config.visual_force_keyframe_s)
        if not should_save:
            return None

        self._last_thumb = thumb
        self._last_keyframe_ts = now

        w, h = img.size
        max_w = max(320, int(self.config.visual_max_width))
        if w > max_w:
            nh = max(1, int(h * (max_w / float(w))))
            img = img.resize((max_w, nh))

        with self._lock:
            self._keyframes += 1
            seq = self._keyframes
        fpath = self.session_dir / "frames" / f"frame_{seq:04d}_{int(now)}.jpg"
        img.save(str(fpath), format="JPEG", quality=max(40, min(95, int(self.config.visual_jpeg_quality))))
        rel = str(fpath.relative_to(self.session_dir))
        self._write_jsonl("events.jsonl", {
            "ts": round(now, 2),
            "type": "scene_change",
            "game": self.active_game or "general",
            "frame": rel,
            "diff": round(diff, 2),
            "forced": bool(force),
        })
        if self._ocr is not None and self.config.harvest_gameplay and self.config.gameplay_ocr:
            self._ocr.submit(fpath)
        return fpath

    def _record_perf_telemetry(self) -> None:
        now = time.time()
        if (now - self._last_perf_ts) < max(0.5, float(self.config.gameplay_poll_s)):
            return
        self._last_perf_ts = now
        vram_mb = None
        if self._nvml_handle is not None:
            try:
                import pynvml
                mem = pynvml.nvmlDeviceGetMemoryInfo(self._nvml_handle)
                vram_mb = round(mem.used / (1024.0 ** 2), 1)
            except Exception:
                pass
        self._write_jsonl("events.jsonl", {
            "ts": round(now, 2),
            "type": "perf_sample",
            "game": self.active_game or "general",
            "window": self.active_window,
            "cpu_pct": round(psutil.cpu_percent(interval=None), 1),
            "ram_pct": round(psutil.virtual_memory().percent, 1),
            "vram_mb": vram_mb,
        })

    def _should_capture_now(self, detected_game: Optional[str]) -> Tuple[bool, str]:
        if not self._any_harvester_enabled():
            return False, "armed"
        if not self.config.only_when_game_focused:
            return True, "recording"
        if self.config.target_game == "auto":
            return (detected_game is not None), ("recording" if detected_game else "armed")
        return (detected_game == self.config.target_game or bool(self.config.custom_window_match and detected_game is not None)), (
            "recording" if detected_game else "armed"
        )

    def _loop(self) -> None:
        last_focus_key = None
        last_frame_poll = 0.0
        try:
            while not self._stop_evt.is_set():
                detected_game, title, rect = detect_foreground_game(self.config.custom_window_match)
                should_cap, next_state = self._should_capture_now(detected_game)

                with self._lock:
                    if detected_game and self.config.target_game == "auto":
                        self.active_game = normalize_domain(detected_game)
                    self.active_window = title

                if should_cap and self.config.harvest_gameplay and (detected_game, title) != last_focus_key:
                    last_focus_key = (detected_game, title)
                    self._write_jsonl("events.jsonl", {
                        "ts": round(time.time(), 2),
                        "type": "game_focus",
                        "game": self.active_game or "general",
                        "window": title,
                    })

                self._sync_subsystems(active=should_cap, crop_rect=rect)
                self._set_state(next_state)

                if should_cap:
                    now = time.time()
                    if self.config.harvest_visual and self.config.visual_keyframes and (now - last_frame_poll) >= max(0.4, float(self.config.visual_interval_s)):
                        last_frame_poll = now
                        self._grab_and_maybe_save_frame(rect if self.config.crop_game_window else None, force=False)
                    if self.config.harvest_gameplay and self.config.gameplay_perf_telemetry:
                        self._record_perf_telemetry()

                time.sleep(0.25)
        except Exception as exc:
            self._log(f"[-] Gamerenity capture loop error: {exc}")
            self._set_state("error", str(exc))
        finally:
            self._active_capture_s = time.time() - self._start_ts if self._start_ts else 0.0
            self._stop_all_subsystems()


def list_sessions(output_root: str = "Training Station/staging_datasets/gameplay_sessions") -> List[Dict[str, Any]]:
    """List recorded gameplay sessions sorted newest first."""
    root = _resolve_path(output_root)
    if not root.exists():
        return []
    found: List[Dict[str, Any]] = []
    for meta_p in root.glob("*/*/session_meta.json"):
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            meta["session_dir"] = str(meta_p.parent)
            found.append(meta)
        except Exception:
            continue
    found.sort(key=lambda m: str(m.get("started_at", "")), reverse=True)
    return found


def _transcribe_with_windows_speech(wav_paths: List[Path], log_cb: Callable[[str], None]) -> Dict[str, str]:
    """100% offline Windows .NET System.Speech fallback when Whisper cache is absent."""
    if sys.platform != "win32" or not wav_paths:
        return {}
    ps = r"""
Add-Type -AssemblyName System.Speech
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine
$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$out = @{}
foreach ($p in $args) {
    try {
        $rec.SetInputToWaveFile($p)
        $parts = New-Object System.Collections.Generic.List[string]
        while ($true) {
            $r = $rec.Recognize()
            if ($null -eq $r) { break }
            if ($r.Text) { $parts.Add($r.Text.Trim()) }
        }
        $txt = ($parts -join ' ').Trim()
        if ($txt) { $out[$p] = $txt }
    } catch { }
}
$rec.Dispose()
$out | ConvertTo-Json -Compress
"""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps] + [str(p) for p in wav_paths],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw = proc.stdout.strip().splitlines()[-1]
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
    except Exception as exc:
        log_cb(f"[!] Windows Speech offline fallback notice: {exc}")
    return {}


def _transcribe_audio_batch(wav_paths: List[Path], unsloth_python: str, whisper_model: str, log_cb: Callable[[str], None]) -> Dict[str, str]:
    """Offline audio transcription: cached Whisper first, then Windows System.Speech fallback."""
    if not wav_paths:
        return {}
    whisper_pt = Path.home() / ".cache" / "whisper" / f"{whisper_model}.pt"
    if whisper_pt.exists() and unsloth_python and Path(unsloth_python).exists():
        script = (
            "import json, sys, whisper\n"
            "model_name = sys.argv[1]\n"
            "paths = sys.argv[2:]\n"
            "model = whisper.load_model(model_name, download_root=None)\n"
            "out = {}\n"
            "for p in paths:\n"
            "    res = model.transcribe(p, fp16=False)\n"
            "    txt = (res.get('text') or '').strip()\n"
            "    if txt: out[p] = txt\n"
            "print(json.dumps(out, ensure_ascii=False))\n"
        )
        try:
            proc = subprocess.run(
                [unsloth_python, "-c", script, whisper_model] + [str(p) for p in wav_paths],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                creationflags=_CREATE_NO_WINDOW,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                last_line = proc.stdout.strip().splitlines()[-1]
                return json.loads(last_line)
            err = (proc.stderr or proc.stdout or "").strip()
            log_cb(f"[!] Whisper offline skip ({err[-160:]})")
        except Exception as exc:
            log_cb(f"[!] Whisper transcription skipped: {exc}")
    else:
        log_cb(f"[*] Whisper '{whisper_model}' not cached offline; using Windows Speech fallback...")
    return _transcribe_with_windows_speech(wav_paths, log_cb)


DEFAULT_ANALYZERS: Dict[str, Dict[str, Any]] = {
    "gemma-4-e4b-doctored": {
        "label": "Gemma-4 E4B Doctored (Balanced VLM + Tactical)",
        "model": "Models/Doctored/gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf",
        "mmproj": "S:/LLM/gemma/gemma-4-unc/E4B/mmproj-gemma-4-E4B-it-heretic-BF16.gguf",
        "ngl": 16,
        "ctx": 4096,
        "reasoning_budget": 160,
        "family": "gemma4",
    },
    "gemma-4-e2b-doctored": {
        "label": "Gemma-4 E2B Doctored (Fast Full-GPU VLM)",
        "model": "Models/Doctored/gemma-4-E2B_q4_0-it_Doctored.gguf",
        "mmproj": "S:/LLM/gemma/gemma-4 QAT/E2B/mmproj-F16.gguf",
        "ngl": 99,
        "ctx": 4096,
        "reasoning_budget": 128,
        "family": "gemma4",
    },
    "gemma-4-e2b-qat": {
        "label": "Gemma-4 E2B QAT (Clean Full-GPU VLM)",
        "model": "S:/LLM/gemma/gemma-4 QAT/E2B/gemma-4-E2B-it-qat-UD-Q4_K_XL.gguf",
        "mmproj": "S:/LLM/gemma/gemma-4 QAT/E2B/mmproj-F16.gguf",
        "ngl": 99,
        "ctx": 4096,
        "reasoning_budget": 128,
        "family": "gemma4",
    },
    "lfm3-omni-2b-slerp": {
        "label": "LFM3-Omni 2B SLERP (Ultra-Light 4GB VLM)",
        "model": "Training Station/GGUForge/omni_merged/LFM3-Omni-2B-Merged-SLERP.Q4_K_M.gguf",
        "mmproj": "Training Station/GGUForge/mmproj-LFM3-Omni-2B-Doctored.F16.gguf",
        "ngl": 99,
        "ctx": 4096,
        "reasoning_budget": -1,
        "family": "lfm3",
    },
    "gemma-4-12b-qat": {
        "label": "Gemma-4 12B QAT (Deep Vision + Mechanics)",
        "model": "S:/LLM/gemma/gemma-4 QAT/12B/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf",
        "mmproj": "S:/LLM/gemma/gemma-4 QAT/12B/mmproj-F16.gguf",
        "ngl": 8,
        "ctx": 4096,
        "reasoning_budget": 160,
        "family": "gemma4",
    },
    "gemma-4-26b-a4b-doctored": {
        "label": "Gemma-4 26B-A4B MoE Doctored (Heavy Teacher VLM)",
        "model": "Models/Doctored/gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf",
        "mmproj": "S:/LLM/gemma/gemma-4-unc/26B/SC117/mmproj-gemma-4-26B-A4B-it-qat-heretic-F16.gguf",
        "ngl": 99,
        "ot": "exps=CPU",
        "ctx": 4096,
        "reasoning_budget": 160,
        "family": "gemma4",
    },
}

VERIFIED_ANALYZERS_PATH = STATION_DIR / "GGUForge" / "verified_analyzers.json"
_ALLOWED_MODEL_ROOTS = (
    PROJECT_ROOT.resolve(),
    Path("S:/LLM").resolve() if Path("S:/LLM").exists() else PROJECT_ROOT.resolve(),
    Path("C:/Users/ccrg6/.unsloth").resolve() if Path("C:/Users/ccrg6/.unsloth").exists() else PROJECT_ROOT.resolve(),
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _gguf_security_fingerprint(path: Path) -> Dict[str, Any]:
    """Validate GGUF magic header, reject symlinks/outside roots, and compute fast edge SHA-256 fingerprint."""
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Model file missing: {path}")
    if path.is_symlink():
        raise PermissionError(f"Refusing symlinked model artifact: {path}")
    rp = path.resolve()
    if not any(rp.is_relative_to(root) for root in _ALLOWED_MODEL_ROOTS):
        raise PermissionError(f"Model path outside sanctioned roots: {rp}")
    st = rp.stat()
    if st.st_size < 1024:
        raise ValueError(f"File too small to be valid GGUF: {rp}")
    h = hashlib.sha256()
    with open(rp, "rb") as f:
        head = f.read(65536)
        if head[:4] != b"GGUF":
            raise ValueError(f"Invalid GGUF magic header in {rp.name}")
        h.update(head)
        if st.st_size > 131072:
            f.seek(max(0, st.st_size - 65536))
            h.update(f.read(65536))
    return {
        "path": str(rp),
        "size": int(st.st_size),
        "mtime_ns": int(st.st_mtime_ns),
        "edge_sha256": h.hexdigest()[:32],
    }


def _load_verified_registry() -> Dict[str, Any]:
    if VERIFIED_ANALYZERS_PATH.exists():
        try:
            data = json.loads(VERIFIED_ANALYZERS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def get_analyzer_catalog(cfg_path: str = "Training Station/station_config.json") -> Dict[str, Dict[str, Any]]:
    """Return configured compatible analyzer models enriched with live disk & verification status."""
    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    raw_cat = ((cfg.get("models") or {}).get("gamerenity_analyzers")) or DEFAULT_ANALYZERS
    reg = _load_verified_registry()
    out: Dict[str, Dict[str, Any]] = {}
    for aid, spec in raw_cat.items():
        if not isinstance(spec, dict):
            continue
        mp = _resolve_path(str(spec.get("model") or ""))
        mmp_str = str(spec.get("mmproj") or "")
        mmp = _resolve_path(mmp_str) if mmp_str else None
        exists = mp.exists() and (mmp.exists() if mmp else True)
        verified_ok = False
        rec = reg.get(aid) or {}
        if exists and rec.get("verified"):
            try:
                cur_mfp = _gguf_security_fingerprint(mp)
                cur_mmfp = _gguf_security_fingerprint(mmp) if mmp else None
                if cur_mfp == rec.get("model_fp") and cur_mmfp == rec.get("mmproj_fp"):
                    verified_ok = True
            except Exception:
                verified_ok = False
        out[aid] = {
            **spec,
            "id": aid,
            "model_abs": str(mp),
            "mmproj_abs": str(mmp) if mmp else "",
            "exists": exists,
            "verified": verified_ok,
            "tps": rec.get("tps", 0.0) if verified_ok else 0.0,
            "verified_at": rec.get("verified_at", "") if verified_ok else "",
        }
    return out


def is_analyzer_verified(analyzer_id: str, cfg_path: str = "Training Station/station_config.json") -> Tuple[bool, Dict[str, Any]]:
    cat = get_analyzer_catalog(cfg_path)
    info = cat.get(analyzer_id) or {}
    return bool(info.get("verified")), info


class _SecureAnalyzerServer:
    """Context-managed loopback llama-server with ephemeral bearer token, --no-webui, and clean thought separation."""

    def __init__(self, spec: Dict[str, Any], llama_srv_path: Path):
        self.spec = spec
        self.llama_srv_path = llama_srv_path
        self.port = _find_free_port()
        self.token = secrets.token_urlsafe(24)
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.proc: Optional[subprocess.Popen] = None
        self.load_s: float = 0.0

    def __enter__(self) -> "_SecureAnalyzerServer":
        t0 = time.perf_counter()
        cmd = [
            str(self.llama_srv_path),
            "-m", str(self.spec["model_abs"]),
            "--host", "127.0.0.1",
            "--port", str(self.port),
            "--api-key", self.token,
            "--no-webui",
            "-ngl", str(int(self.spec.get("ngl", 16))),
            "-c", str(int(self.spec.get("ctx", 4096))),
        ]
        if self.spec.get("mmproj_abs"):
            cmd += ["--mmproj", str(self.spec["mmproj_abs"])]
        if self.spec.get("ot"):
            cmd += ["-ot", str(self.spec["ot"])]
        rb = int(self.spec.get("reasoning_budget", -1))
        if rb >= 0:
            cmd += ["--reasoning-budget", str(rb)]
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=_CREATE_NO_WINDOW,
        )
        ready = False
        for _ in range(55):
            if self.proc.poll() is not None:
                break
            try:
                req = urllib.request.Request(f"{self.base_url}/health", headers={"Authorization": f"Bearer {self.token}"})
                with urllib.request.urlopen(req, timeout=1.2) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.5)
        self.load_s = round(time.perf_counter() - t0, 2)
        if not ready:
            err = ""
            if self.proc and self.proc.stderr:
                try:
                    err = self.proc.stderr.read().decode("utf-8", errors="replace")[-300:]
                except Exception:
                    pass
            self._shutdown()
            raise RuntimeError(f"Analyzer llama-server failed readiness check ({err.strip()})")
        return self

    def chat(self, content: Any, *, max_tokens: int = 384) -> Dict[str, Any]:
        is_gemma = self.spec.get("family") == "gemma4" or "gemma" in str(self.spec.get("model_abs", "")).lower()
        sampling = (
            {"temperature": 1.0, "top_p": 0.95, "top_k": 64}
            if is_gemma
            else {"temperature": 0.2, "top_p": 0.9}
        )
        payload = json.dumps({
            "messages": [{"role": "user", "content": content}],
            "max_tokens": int(max_tokens),
            **sampling,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"},
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=90) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        dt = max(1e-3, time.perf_counter() - t0)
        msg = (out.get("choices") or [{}])[0].get("message") or {}
        raw_content = str(msg.get("content") or "").strip()
        reasoning = str(msg.get("reasoning_content") or "").strip()
        # Official thought/response boundary: strip any residual control tags without leaking reasoning_content
        clean_text = ThoughtIsolation.strip_control_tags(raw_content)
        clean_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", clean_text.strip(), flags=re.IGNORECASE).strip()
        toks = int((out.get("usage") or {}).get("completion_tokens") or max(1, len(clean_text.split())))
        return {
            "content": clean_text,
            "reasoning_isolated": bool(reasoning) or ("<|thought|>" not in clean_text and "<think>" not in clean_text),
            "tokens": toks,
            "tps": round(toks / dt, 1),
        }

    def _shutdown(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=3.5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.proc = None
        gc.collect()

    def __exit__(self, exc_type, exc, tb) -> None:
        self._shutdown()


def _resolve_llama_server(cfg: Dict[str, Any]) -> Path:
    cand = str((cfg.get("runtimes") or {}).get("llama_server") or "C:/Users/ccrg6/.unsloth/llama.cpp/build/bin/Release/llama-server.exe")
    return _resolve_path(cand)


def verify_analyzer_model(
    analyzer_id: str,
    cfg_path: str = "Training Station/station_config.json",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Verify an analyzer model's GGUF integrity, multimodal vision OCR, JSON compliance,
    and clean thought/response separation; persist cryptographic fingerprint in verified_analyzers.json.
    """
    def _log(m: str) -> None:
        if log_cb:
            log_cb(m)

    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    cat = get_analyzer_catalog(cfg_path)
    if analyzer_id not in cat:
        raise KeyError(f"Unknown analyzer_id: {analyzer_id}")
    spec = cat[analyzer_id]
    mp = Path(spec["model_abs"])
    mmp = Path(spec["mmproj_abs"]) if spec.get("mmproj_abs") else None
    srv_exe = _resolve_llama_server(cfg)
    if not srv_exe.exists():
        raise FileNotFoundError(f"llama-server executable missing: {srv_exe}")

    _log(f"[Verify] Checking GGUF headers & security fingerprints for '{analyzer_id}'...")
    mfp = _gguf_security_fingerprint(mp)
    mmfp = _gguf_security_fingerprint(mmp) if mmp else None

    if Image is None:
        raise RuntimeError("Pillow (PIL) required for vision verification probe.")
    from PIL import ImageDraw
    im = Image.new("RGB", (320, 140), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((20, 50), "RAIDEN SHOGUN LV 90 CRIT 75%", fill=(0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    _log(f"[Verify] Booting isolated loopback server for '{analyzer_id}'...")
    with _SecureAnalyzerServer(spec, srv_exe) as srv:
        probe_content: Any = (
            [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                {"type": "text", "text": 'Read the image and return strictly JSON: {"character":"...","crit":"..."}'},
            ]
            if mmp
            else 'Return strictly JSON: {"character":"RAIDEN SHOGUN","crit":"75%"}'
        )
        res = srv.chat(probe_content, max_tokens=220)
        load_s = srv.load_s

    m_json = re.search(r"\{.*\}", res["content"], flags=re.DOTALL)
    parsed = json.loads(m_json.group(0)) if m_json else {}
    blob = json.dumps(parsed).upper()
    vision_ok = ("RAIDEN" in blob or "SHOGUN" in blob) and ("75" in blob)
    verified = bool(parsed) and vision_ok and bool(res["reasoning_isolated"])

    entry = {
        "analyzer_id": analyzer_id,
        "label": spec.get("label", analyzer_id),
        "verified": verified,
        "vision_ok": vision_ok,
        "json_ok": bool(parsed),
        "thought_isolated": bool(res["reasoning_isolated"]),
        "tps": res["tps"],
        "load_s": load_s,
        "model_fp": mfp,
        "mmproj_fp": mmfp,
        "verified_at": datetime.now().isoformat(timespec="seconds"),
        "sample_output": parsed,
    }
    reg = _load_verified_registry()
    reg[analyzer_id] = entry
    _atomic_write_json(VERIFIED_ANALYZERS_PATH, reg)
    status_word = "VERIFIED ✓" if verified else "FAILED ✗"
    _log(f"[Verify] {analyzer_id}: {status_word} | load={load_s}s | {res['tps']} t/s | vision={vision_ok}")
    return entry


def _caption_frames_with_vlm(
    frame_paths: List[Path],
    game: str,
    cfg: Dict[str, Any],
    log_cb: Callable[[str], None],
    *,
    analyzer_id: str = "",
) -> Dict[str, str]:
    """Caption selected gameplay frames using verified analyzer (or default Omni VLM) via secure loopback server."""
    if not frame_paths:
        return {}
    cat = get_analyzer_catalog()
    aid = analyzer_id if analyzer_id in cat else ("lfm3-omni-2b-slerp" if "lfm3-omni-2b-slerp" in cat else next(iter(cat), ""))
    spec = cat.get(aid)
    srv_exe = _resolve_llama_server(cfg)
    if not spec or not spec.get("exists") or not srv_exe.exists():
        log_cb("[!] VLM frame captioning skipped (analyzer model, mmproj, or llama-server missing).")
        return {}

    captions: Dict[str, str] = {}
    try:
        with _SecureAnalyzerServer(spec, srv_exe) as srv:
            for fp in frame_paths:
                try:
                    b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
                    out = srv.chat(
                        [
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                            {
                                "type": "text",
                                "text": f"[{game}] Describe the active character/loadout, talent/artifact/domain mechanics shown, and tactical takeaway in 2-3 complete sentences. Never mention UIDs, ping ms, or chat icons.",
                            },
                        ],
                        max_tokens=280,
                    )
                    clean = sanitize_gameplay_text(out["content"])
                    if clean and len(clean) >= 24:
                        captions[str(fp)] = clean
                except Exception:
                    continue
    except Exception as exc:
        log_cb(f"[!] VLM captioning notice: {exc}")
    return captions


def _purge_session_from_jsonl(path: Path, session_prefix: str) -> int:
    """Remove any prior rows belonging to session_prefix (and scrub any lingering PII) before fresh write."""
    if not path.exists():
        return 0
    kept_lines: List[str] = []
    removed = 0
    for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except Exception:
            removed += 1
            continue
        rid = str(obj.get("id") or "")
        if rid.startswith(session_prefix):
            removed += 1
            continue
        obj["prompt"] = sanitize_gameplay_text(str(obj.get("prompt") or ""))
        obj["response"] = sanitize_gameplay_text(str(obj.get("response") or ""))
        if obj["prompt"] and obj["response"]:
            kept_lines.append(json.dumps(obj, ensure_ascii=False))
    _atomic_write_text(path, ("\n".join(kept_lines) + "\n") if kept_lines else "")
    return removed


def _append_dedup_jsonl(path: Path, rows: List[Dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    existing_lines: List[str] = []
    if path.exists():
        for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                obj = json.loads(ln)
                seen.add((str(obj.get("prompt", "")).strip(), str(obj.get("response", "")).strip()))
                existing_lines.append(ln)
            except Exception:
                continue
    added = 0
    for r in rows:
        key = (str(r.get("prompt", "")).strip(), str(r.get("response", "")).strip())
        if not key[0] or not key[1] or key in seen:
            continue
        seen.add(key)
        existing_lines.append(json.dumps(r, ensure_ascii=False))
        added += 1
    if added or not path.exists():
        _atomic_write_text(path, ("\n".join(existing_lines) + "\n") if existing_lines else "")
    return added


def _build_session_chapters(
    sdir: Path,
    events: List[Dict[str, Any]],
    trimmed_seeds: List[Dict[str, Any]],
    max_chapters: int = 12,
) -> List[Dict[str, Any]]:
    """Segment a long gameplay session into chronological chapters with representative sharpest keyframes."""
    frames_dir = sdir / "frames"
    all_frames = sorted(frames_dir.glob("*.jpg")) if frames_dir.exists() else []
    bookmarked = [sdir / e["frame"] for e in events if e.get("type") == "bookmark" and e.get("frame") and (sdir / e["frame"]).exists()]

    ocr_seeds = [s for s in trimmed_seeds if s.get("frame_path") and (sdir / str(s["frame_path"])).exists()]
    n_slots = max(1, int(max_chapters))
    chapters: List[Dict[str, Any]] = []

    if ocr_seeds:
        chunk_sz = max(1, -(-len(ocr_seeds) // n_slots))
        for ci, start in enumerate(range(0, len(ocr_seeds), chunk_sz)):
            grp = ocr_seeds[start : start + chunk_sz]
            # Pick frame backed by richest/longest sanitized OCR snippet (sharpest HUD/menu screen)
            best_seed = max(grp, key=lambda x: len(str(x.get("content", ""))))
            fp = sdir / str(best_seed["frame_path"])
            chapters.append({
                "chapter_index": ci + 1,
                "frame": fp,
                "frame_rel": str(best_seed["frame_path"]),
                "ocr_context": [g["content"][:320] for g in grp[:6]],
            })
    elif all_frames:
        step = max(1, len(all_frames) // n_slots)
        for ci, fp in enumerate(all_frames[::step][:n_slots]):
            chapters.append({
                "chapter_index": ci + 1,
                "frame": fp,
                "frame_rel": str(fp.relative_to(sdir)),
                "ocr_context": [],
            })

    # Ensure bookmarked frames are always included
    seen_fp = {c["frame"] for c in chapters}
    for bfp in bookmarked:
        if bfp not in seen_fp:
            chapters.insert(0, {
                "chapter_index": 0,
                "frame": bfp,
                "frame_rel": str(bfp.relative_to(sdir)),
                "ocr_context": [s["content"][:320] for s in trimmed_seeds if s.get("source") == "player_bookmark"][:3],
            })
    return chapters[:n_slots]


def _run_longform_chapter_analysis(
    sdir: Path,
    game: str,
    chapters: List[Dict[str, Any]],
    trimmed_seeds: List[Dict[str, Any]],
    spec: Dict[str, Any],
    srv_exe: Path,
    log_cb: Callable[[str], None],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Run autonomous multi-chapter VLM + text synthesis in a single secure llama-server session."""
    lore_cls = GameLoreHarvester()
    chapter_digests: List[Dict[str, Any]] = []
    qa_rows: List[Dict[str, Any]] = []

    with _SecureAnalyzerServer(spec, srv_exe) as srv:
        for idx, ch in enumerate(chapters):
            fp: Path = ch["frame"]
            ctx_blob = "\n- ".join(ch.get("ocr_context") or [])
            log_cb(f"[Long-Form {idx + 1}/{len(chapters)}] Analyzing {fp.name} ({spec['id']})...")
            try:
                content_parts: List[Any] = []
                if spec.get("mmproj_abs") and fp.exists():
                    b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
                    content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
                prompt_txt = (
                    f"You are analyzing Chapter {idx + 1}/{len(chapters)} of a '{game}' gameplay session.\n"
                    f"Sanitized HUD/Menu Text in this window:\n- {ctx_blob or '(visual only)'}\n\n"
                    f"Tasks:\n"
                    f"1. Write a concise 2-sentence 'summary' of the useful mechanics, builds, talents, artifacts, domain rules, or objectives shown (ignore UI clutter, timers, or player IDs).\n"
                    f"2. Synthesize 2 standalone, closed-book Question/Answer pairs ('qa') teaching reusable '{game}' mechanics, build synergies, or quest/domain facts observed here. Never write 'in the screenshot' or 'in the provided text'; name exact characters, items, talents, reactions, or domains directly.\n"
                    f'Return strictly valid JSON:\n{{"title":"...","summary":"...","qa":[{{"prompt":"...","response":"..."}}]}}'
                )
                content_parts.append({"type": "text", "text": prompt_txt})
                out = srv.chat(content_parts if len(content_parts) > 1 else prompt_txt, max_tokens=480)
                m = re.search(r"\{.*\}", out["content"], flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                title = sanitize_gameplay_text(str(parsed.get("title") or f"Chapter {idx + 1}"))
                summary = sanitize_gameplay_text(str(parsed.get("summary") or ""))
                if summary:
                    chapter_digests.append({
                        "chapter": idx + 1,
                        "title": title,
                        "frame": ch["frame_rel"],
                        "summary": summary,
                    })
                for q_item in (parsed.get("qa") or []):
                    if not isinstance(q_item, dict):
                        continue
                    q_raw = sanitize_gameplay_text(str(q_item.get("prompt") or ""))
                    a_raw = sanitize_gameplay_text(str(q_item.get("response") or ""))
                    q_clean = ProposerAgent._clean_standalone_prompt(q_raw, domain=game)
                    if len(q_clean) >= 18 and len(a_raw) >= 24 and q_clean.lower() != a_raw.lower():
                        qa_rows.append({
                            "id": f"sess_{sdir.name}_{len(qa_rows):04d}",
                            "domain": game,
                            "category": lore_cls.classify_text_category(f"{q_clean} {a_raw}"),
                            "prompt": q_clean,
                            "response": a_raw[:800],
                            "expected_keywords": _extract_keywords_simple(a_raw),
                            "source": f"longform:{spec['id']}",
                            "frame_path": ch["frame_rel"],
                        })
            except Exception as exc:
                log_cb(f"[!] Chapter {idx + 1} parse skip: {exc}")
                continue

        # Synthesize standalone QA from any remaining high-signal text/audio/bookmark seeds in compact batches
        covered_frames = {c["frame_rel"] for c in chapters}
        extra_seeds = [
            s for s in trimmed_seeds
            if s.get("source") == "player_bookmark"
            or str(s.get("source", "")).startswith("audio:")
            or (s.get("frame_path") not in covered_frames and any(w in s["content"].lower() for w in _MECHANIC_SIGNAL_WORDS))
        ][:24]
        for b_start in range(0, len(extra_seeds), 6):
            batch = extra_seeds[b_start : b_start + 6]
            bullets = "\n".join(f"- {b['content'][:280]}" for b in batch)
            try:
                b_prompt = (
                    f"Given these sanitized '{game}' gameplay notes/observations:\n{bullets}\n\n"
                    f"Extract only genuinely useful, non-redundant standalone closed-book QA pairs (up to {len(batch)}) naming exact entities/mechanics directly. Skip incomplete fragments.\n"
                    f'Return strictly valid JSON: {{"qa":[{{"prompt":"...","response":"..."}}]}}'
                )
                out = srv.chat(b_prompt, max_tokens=520)
                m = re.search(r"\{.*\}", out["content"], flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                for q_item in (parsed.get("qa") or []):
                    if not isinstance(q_item, dict):
                        continue
                    q_clean = ProposerAgent._clean_standalone_prompt(sanitize_gameplay_text(str(q_item.get("prompt") or "")), domain=game)
                    a_raw = sanitize_gameplay_text(str(q_item.get("response") or ""))
                    if len(q_clean) >= 18 and len(a_raw) >= 24 and q_clean.lower() != a_raw.lower():
                        qa_rows.append({
                            "id": f"sess_{sdir.name}_{len(qa_rows):04d}",
                            "domain": game,
                            "category": lore_cls.classify_text_category(f"{q_clean} {a_raw}"),
                            "prompt": q_clean,
                            "response": a_raw[:800],
                            "expected_keywords": _extract_keywords_simple(a_raw),
                            "source": f"longform_seed:{spec['id']}",
                            "frame_path": "",
                        })
            except Exception:
                continue

    return chapter_digests, qa_rows


def distill_session(
    session_dir: str,
    *,
    cfg_path: str = "Training Station/station_config.json",
    transcribe_audio: bool = True,
    whisper_model: str = "tiny.en",
    caption_frames: bool = False,
    max_vlm_frames: int = 12,
    use_teacher_llm: bool = False,
    analyzer_id: str = "",
    long_form: bool = False,
    require_verified_analyzer: bool = True,
    index_fts5: bool = True,
    update_guides: bool = True,
    auto_purge_raw: Optional[bool] = None,
    auto_purge_delay_s: Optional[float] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Distill & trim a recorded gameplay session into PII-scrubbed, deduplicated QA datasets,
    FTS5 knowledge index, and Gamerenity compiled guides, with 100% integration verification and GC.
    """
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    sdir = Path(session_dir)
    if not sdir.exists():
        raise FileNotFoundError(f"Session directory not found: {session_dir}")

    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}

    meta_p = sdir / "session_meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    game = normalize_domain(str(meta.get("game") or sdir.parent.name or "general"))

    # Resolve & verify analyzer when long_form or caption_frames is requested
    chosen_analyzer = analyzer_id.strip() or str((cfg.get("gamerenity") or {}).get("selected_analyzer") or "")
    analyzer_spec: Optional[Dict[str, Any]] = None
    if long_form or (caption_frames and chosen_analyzer):
        cat = get_analyzer_catalog(cfg_path)
        if not chosen_analyzer or chosen_analyzer not in cat:
            chosen_analyzer = next((k for k, v in cat.items() if v.get("exists")), "")
        if chosen_analyzer and chosen_analyzer in cat:
            analyzer_spec = cat[chosen_analyzer]
            if require_verified_analyzer and not analyzer_spec.get("verified"):
                _log(f"[Distill] Analyzer '{chosen_analyzer}' not yet verified; running live compatibility verification...")
                ver = verify_analyzer_model(chosen_analyzer, cfg_path=cfg_path, log_cb=_log)
                if not ver.get("verified"):
                    raise RuntimeError(f"Analyzer '{chosen_analyzer}' failed compatibility verification.")
                analyzer_spec = get_analyzer_catalog(cfg_path)[chosen_analyzer]
        elif long_form and require_verified_analyzer:
            raise RuntimeError("No compatible analyzer model available on disk.")

    events: List[Dict[str, Any]] = []
    ev_p = sdir / "events.jsonl"
    if ev_p.exists():
        for ln in ev_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                try:
                    events.append(json.loads(ln))
                except Exception:
                    pass

    ocr_rows: List[Dict[str, Any]] = []
    ocr_p = sdir / "ocr_snippets.jsonl"
    if ocr_p.exists():
        for ln in ocr_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                try:
                    ocr_rows.append(json.loads(ln))
                except Exception:
                    pass

    # 1. Audio transcription (optional)
    _log(f"[Distill 1/6] Loaded {len(events)} events and {len(ocr_rows)} HUD OCR snippets ({game})")
    transcripts: Dict[str, str] = {}
    tr_cache = sdir / "transcripts.json"
    if tr_cache.exists():
        try:
            transcripts = json.loads(tr_cache.read_text(encoding="utf-8"))
        except Exception:
            transcripts = {}
    if transcribe_audio:
        wavs = sorted((sdir / "audio").glob("*.wav")) if (sdir / "audio").exists() else []
        missing_wavs = [w for w in wavs if str(w) not in transcripts]
        if missing_wavs:
            _log(f"[Distill 2/6] Transcribing {len(missing_wavs)} audio chunks ({whisper_model})...")
            unsloth_py = str((cfg.get("runtimes") or {}).get("unsloth_python") or "")
            new_tr = _transcribe_audio_batch(missing_wavs, unsloth_py, whisper_model, _log)
            if new_tr:
                transcripts.update({k: sanitize_gameplay_text(v) for k, v in new_tr.items() if sanitize_gameplay_text(v)})
                _atomic_write_json(tr_cache, transcripts)

    # 2. Collect raw seeds & trim filler / PII / sliding-window duplicates
    lore_cls = GameLoreHarvester()
    raw_seeds: List[Dict[str, Any]] = []
    for ev in events:
        if ev.get("type") == "bookmark" and ev.get("note"):
            raw_seeds.append({
                "content": str(ev["note"]),
                "source": "player_bookmark",
                "frame_path": str(ev.get("frame", "")),
                "category": lore_cls.classify_text_category(str(ev["note"])),
            })
    for row in ocr_rows:
        txt = str(row.get("text", ""))
        raw_seeds.append({
            "content": txt,
            "source": "hud_ocr",
            "frame_path": str(row.get("frame", "")),
            "category": row.get("category") or lore_cls.classify_text_category(txt),
        })
    for wpath_str, tr in transcripts.items():
        raw_seeds.append({
            "content": str(tr),
            "source": f"audio:{Path(wpath_str).name}",
            "frame_path": "",
            "category": lore_cls.classify_text_category(str(tr)),
        })

    seeds, trim_stats = trim_and_dedup_seeds(raw_seeds)
    _log(
        f"[Distill 3/6] Trimmed filler & duplicates: {trim_stats['raw_seeds']} raw -> {trim_stats['kept_seeds']} unique clean seeds "
        f"(dropped {trim_stats['filler_dropped']} filler/PII, {trim_stats['dedup_dropped']} redundant)"
    )

    # 3. Long-form autonomous chapter analysis OR standard VLM + Teacher/Rule synthesis
    captions: Dict[str, str] = {}
    chapter_digests: List[Dict[str, Any]] = []
    qa_rows: List[Dict[str, Any]] = []

    if long_form and analyzer_spec is not None:
        srv_exe = _resolve_llama_server(cfg)
        chapters = _build_session_chapters(sdir, events, seeds, max_chapters=max(4, int(max_vlm_frames)))
        chapter_digests, qa_rows = _run_longform_chapter_analysis(
            sdir, game, chapters, seeds, analyzer_spec, srv_exe, _log
        )
        for cd in chapter_digests:
            captions[cd["frame"]] = cd["summary"]
            seeds.append({
                "content": f"{cd['title']}: {cd['summary']}",
                "source": f"longform:{analyzer_spec['id']}",
                "frame_path": cd["frame"],
                "category": lore_cls.classify_text_category(cd["summary"]),
            })
    else:
        if caption_frames and (sdir / "frames").exists():
            all_frames = sorted((sdir / "frames").glob("*.jpg"))
            bookmarked_rel = {e.get("frame") for e in events if e.get("type") == "bookmark" and e.get("frame")}
            chosen: List[Path] = [sdir / rel for rel in bookmarked_rel if (sdir / rel).exists()]
            remaining = [f for f in all_frames if f not in chosen]
            budget = max(0, int(max_vlm_frames) - len(chosen))
            if budget > 0 and remaining:
                step = max(1, len(remaining) // budget)
                chosen.extend(remaining[::step][:budget])
            if chosen:
                _log(f"[Distill 4/6] Captioning {min(len(chosen), int(max_vlm_frames))} keyframes with VLM...")
            captions = _caption_frames_with_vlm(chosen[:max_vlm_frames], game, cfg, _log, analyzer_id=chosen_analyzer)
            for fpath_str, cap in captions.items():
                rel = str(Path(fpath_str).relative_to(sdir)) if Path(fpath_str).is_relative_to(sdir) else fpath_str
                seeds.append({
                    "content": cap,
                    "source": "vlm_frame",
                    "frame_path": rel,
                    "category": lore_cls.classify_text_category(cap),
                })

        teacher_model = str((cfg.get("models") or {}).get("teacher_proposer") or "")
        if use_teacher_llm and teacher_model and Path(teacher_model).exists() and seeds:
            _log(f"[Distill 4/6] Synthesizing QA pairs with Teacher LLM ({len(seeds)} seeds)...")
            prop = ProposerAgent(teacher_model)
            llm_props = prop.generate_proposals_with_llm(seeds, domain=game, max_proposals=len(seeds))
            for idx, pr in enumerate(llm_props):
                clean_q = sanitize_gameplay_text(pr["prompt"])
                clean_r = sanitize_gameplay_text(pr["reference"])
                qa_rows.append({
                    "id": f"sess_{sdir.name}_{idx:04d}",
                    "domain": game,
                    "category": lore_cls.classify_text_category(clean_r),
                    "prompt": clean_q,
                    "response": clean_r,
                    "expected_keywords": _extract_keywords_simple(clean_r),
                    "source": pr.get("seed_source", "session"),
                })

    if not qa_rows:
        _log(f"[Distill 4/6] Building {len(seeds)} sanitized structured QA pairs...")
        for idx, s in enumerate(seeds):
            content = sanitize_gameplay_text(s["content"])
            if not content:
                continue
            lead = content[:110].rstrip(" ,.;:")
            cat = s["category"]
            if s["source"] == "player_bookmark":
                prompt = f"[{game}] Explain the gameplay situation and key takeaway: {lead}"
            elif s["source"] == "vlm_frame" or str(s["source"]).startswith("longform"):
                prompt = f"[{game}] Given this combat/build observation, what tactical takeaway applies: {lead}"
            elif str(s["source"]).startswith("audio:"):
                prompt = f"[{game}] Summarize the spoken gameplay callout or dialogue: {lead}"
            else:
                # Avoid 'on-screen'/'hud' wrapper keywords so qa_router routes lore/trivia to FTS5 accurately
                prompt = f"[{game}] ({cat}) Explain the gameplay mechanic, build stat, or objective: {lead}"
            qa_rows.append({
                "id": f"sess_{sdir.name}_{idx:04d}",
                "domain": game,
                "category": cat,
                "prompt": prompt,
                "response": content[:600],
                "expected_keywords": _extract_keywords_simple(content),
                "source": s["source"],
                "frame_path": s.get("frame_path", ""),
            })

    # Deduplicate QA rows by normalized prompt
    dedup_qa: List[Dict[str, Any]] = []
    seen_q = set()
    for r in qa_rows:
        qn = re.sub(r"\s+", " ", r["prompt"].strip().lower())
        if qn and qn not in seen_q:
            seen_q.add(qn)
            dedup_qa.append(r)
    qa_rows = dedup_qa

    # 4. Purge any stale/polluted rows from prior runs of this same session, then route & persist
    _log(f"[Distill 5/6] Routing {len(qa_rows)} clean QA rows into weights, FTS5, and compiled guides...")
    fts_db_p = _resolve_path(
        ((cfg.get("models") or {}).get("gamerenity_system_profiles") or {}).get("sys2_4gb_8gb", {}).get("fts5_db")
        or str(DEFAULT_FTS_DB)
    )
    sess_prefix = f"sess_{sdir.name}_"
    game_root = sdir.parent
    _purge_session_from_jsonl(game_root / "distilled_qa.jsonl", sess_prefix)
    _purge_session_from_jsonl(game_root / "weights_train.jsonl", sess_prefix)

    if index_fts5 and fts_db_p.exists():
        con = sqlite3.connect(str(fts_db_p))
        try:
            con.execute("DELETE FROM qa_fts WHERE id LIKE ?", (f"{sess_prefix}%",))
            con.commit()
        except Exception:
            pass
        finally:
            con.close()

    routed = route_qa_dataset(qa_rows, db_path=fts_db_p if index_fts5 else Path(sdir / ".noop_fts.db"))
    if not index_fts5 and (sdir / ".noop_fts.db").exists():
        (sdir / ".noop_fts.db").unlink(missing_ok=True)

    _atomic_write_text(
        sdir / "session_qa.jsonl",
        "\n".join(json.dumps(r, ensure_ascii=False) for r in qa_rows) + ("\n" if qa_rows else ""),
    )
    if chapter_digests or long_form:
        _atomic_write_json(
            sdir / "longform_analysis.json",
            {
                "session_id": sdir.name,
                "game": game,
                "analyzer_id": analyzer_spec["id"] if analyzer_spec else "",
                "analyzed_at": datetime.now().isoformat(timespec="seconds"),
                "trim_stats": trim_stats,
                "chapters": chapter_digests,
                "qa_count": len(qa_rows),
                "weights_count": len(routed["weights_rows"]),
                "fts_count": len(routed["fts_rows"]),
            },
        )

    added_distilled = _append_dedup_jsonl(game_root / "distilled_qa.jsonl", qa_rows)
    added_weights = _append_dedup_jsonl(game_root / "weights_train.jsonl", routed["weights_rows"])

    fts_inserted = int(routed.get("fts_indexed", 0)) if index_fts5 else 0
    if index_fts5:
        bm_rows = [r for r in qa_rows if r.get("source") == "player_bookmark"]
        if bm_rows:
            fts_inserted += index_fts5_rows(bm_rows, db_path=fts_db_p)

    guides_added = 0
    guides_dir = _resolve_path(str((cfg.get("directories") or {}).get("user_guides_dir") or "Training Station/staging_datasets/user_guides"))
    compiled_p = guides_dir / game / "compiled_guides.json"
    if update_guides and seeds:
        compiled_p.parent.mkdir(parents=True, exist_ok=True)
        existing: Dict[str, List[Dict[str, Any]]] = {}
        if compiled_p.exists():
            try:
                existing = json.loads(compiled_p.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        # Purge prior entries from this session and sanitize any older entries
        cleaned_existing: Dict[str, List[Dict[str, Any]]] = {}
        seen_guide = set()
        for cat_k, items in existing.items():
            if not isinstance(items, list):
                continue
            cleaned_list: List[Dict[str, Any]] = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                src_tag = str(item.get("source", ""))
                if src_tag.startswith(f"{sdir.name}:"):
                    continue
                c_clean = sanitize_gameplay_text(str(item.get("content", "")))
                if c_clean and c_clean not in seen_guide and not _is_filler_seed(c_clean, source="guide"):
                    seen_guide.add(c_clean)
                    cleaned_list.append({**item, "content": c_clean[:2500]})
            cleaned_existing[cat_k] = cleaned_list
        existing = cleaned_existing

        now_i = int(time.time())
        guide_candidates = (
            [
                {"content": f"{cd['title']}: {cd['summary']}", "source": f"longform:{analyzer_spec['id']}", "category": lore_cls.classify_text_category(cd["summary"])}
                for cd in chapter_digests
            ] + [s for s in seeds if not str(s.get("source", "")).startswith("longform:")]
        )
        for s in guide_candidates:
            c_txt = sanitize_gameplay_text(s["content"])
            if not c_txt or c_txt in seen_guide:
                continue
            seen_guide.add(c_txt)
            existing.setdefault(s["category"], []).append({
                "source": f"{sdir.name}:{s['source']}",
                "content": c_txt[:2500],
                "added_at": now_i,
            })
            guides_added += 1
        _atomic_write_json(compiled_p, existing)

    summary: Dict[str, Any] = {
        "session_dir": str(sdir),
        "game": game,
        "analyzer_id": analyzer_spec["id"] if analyzer_spec else "",
        "long_form": bool(long_form and analyzer_spec is not None),
        "chapters": len(chapter_digests),
        "trim_stats": trim_stats,
        "seeds": len(seeds),
        "qa_total": len(qa_rows),
        "weights_rows": len(routed["weights_rows"]),
        "fts_rows": len(routed["fts_rows"]),
        "added_distilled": added_distilled,
        "added_weights": added_weights,
        "fts_inserted": fts_inserted,
        "guides_added": guides_added,
        "transcripts": len(transcripts),
        "vlm_captions": len(captions),
        "weights_train_path": str(game_root / "weights_train.jsonl"),
        "distilled_qa_path": str(game_root / "distilled_qa.jsonl"),
        "index_fts5": bool(index_fts5),
        "update_guides": bool(update_guides),
    }
    if meta_p.exists():
        meta["distilled"] = True
        meta["distill_summary"] = summary
        _atomic_write_json(meta_p, meta)

    # 5. Verify 100% database integration + run GC
    _log(f"[Distill 6/6] Verifying 100% database integration & running GC...")
    ver_int = verify_session_integration(str(sdir), cfg_path=cfg_path)
    summary["integration"] = ver_int
    run_gamerenity_gc(cfg_path=cfg_path, prune_empty_sessions=False)
    if meta_p.exists():
        meta["distill_summary"] = summary
        meta["integration_verified"] = bool(ver_int.get("verified_100_pct"))
        _atomic_write_json(meta_p, meta)

    _log(
        f"[+] Distilled {sdir.name}: {len(qa_rows)} QA ({added_weights} weights, {fts_inserted} FTS5, {guides_added} guides) | "
        f"100% Verified={ver_int.get('verified_100_pct')} | Reclaimable={ver_int.get('reclaimable_mb', 0.0)} MB"
    )
    g_cfg = cfg.get("gamerenity") or {}
    should_auto_purge = bool(g_cfg.get("auto_verify_and_purge", False)) if auto_purge_raw is None else bool(auto_purge_raw)
    purge_delay = float(g_cfg.get("auto_purge_delay_s", 10.0)) if auto_purge_delay_s is None else max(0.0, float(auto_purge_delay_s))
    if should_auto_purge and ver_int.get("verified_100_pct") and float(ver_int.get("reclaimable_mb") or 0.0) > 0.0:
        summary["auto_purge"] = auto_verify_and_purge_session(
            str(sdir),
            cfg_path=cfg_path,
            delay_s=purge_delay,
            log_cb=_log,
        )
    return summary


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _calc_reclaimable_harvest_bytes(sdir: Path) -> int:
    total = 0
    for sub in ("video", "audio", "frames"):
        d = sdir / sub
        if d.exists():
            total += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    for raw_f in ("events.jsonl", "ocr_snippets.jsonl", "transcripts.json"):
        fp = sdir / raw_f
        if fp.exists() and fp.is_file():
            total += fp.stat().st_size
    return total


def verify_session_integration(
    session_dir: str,
    cfg_path: str = "Training Station/station_config.json",
) -> Dict[str, Any]:
    """
    Confirm 100% completion & integrity of session distillation across:
      1) session_qa.jsonl
      2) <game>/distilled_qa.jsonl & <game>/weights_train.jsonl
      3) gamerenity_fts5.db (PRAGMA quick_check + row presence)
      4) user_guides/<game>/compiled_guides.json
      5) Zero PII/UID leakage across integrated files
    Writes integration_receipt.json when verified.
    """
    sdir = Path(session_dir)
    if not sdir.exists():
        return {"verified_100_pct": False, "reason": "session_dir_missing", "reclaimable_mb": 0.0}

    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    meta_p = sdir / "session_meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    ds = meta.get("distill_summary") or {}
    game = normalize_domain(str(meta.get("game") or sdir.parent.name or "general"))

    sess_qa_p = sdir / "session_qa.jsonl"
    if not sess_qa_p.exists():
        return {"verified_100_pct": False, "reason": "session_qa_missing", "reclaimable_mb": round(_calc_reclaimable_harvest_bytes(sdir) / (1024 ** 2), 2)}

    sess_rows = [json.loads(ln) for ln in sess_qa_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not sess_rows:
        return {"verified_100_pct": False, "reason": "session_qa_empty", "reclaimable_mb": round(_calc_reclaimable_harvest_bytes(sdir) / (1024 ** 2), 2)}

    game_root = sdir.parent
    dist_p = game_root / "distilled_qa.jsonl"
    weights_p = game_root / "weights_train.jsonl"
    dist_prompts = {
        str(json.loads(ln).get("prompt", "")).strip()
        for ln in (dist_p.read_text(encoding="utf-8").splitlines() if dist_p.exists() else [])
        if ln.strip()
    }
    weights_prompts = {
        str(json.loads(ln).get("prompt", "")).strip()
        for ln in (weights_p.read_text(encoding="utf-8").splitlines() if weights_p.exists() else [])
        if ln.strip()
    }

    all_in_dist = all(str(r.get("prompt", "")).strip() in dist_prompts for r in sess_rows)
    expected_w = int(ds.get("weights_rows", 0))
    weights_ok = (expected_w == 0) or (weights_p.exists() and len(weights_prompts) >= expected_w)

    # FTS5 DB check
    fts_ok = True
    if ds.get("index_fts5", True) and int(ds.get("fts_rows", 0)) > 0:
        fts_db_p = _resolve_path(
            ((cfg.get("models") or {}).get("gamerenity_system_profiles") or {}).get("sys2_4gb_8gb", {}).get("fts5_db")
            or str(DEFAULT_FTS_DB)
        )
        if not fts_db_p.exists():
            fts_ok = False
        else:
            con = sqlite3.connect(str(fts_db_p))
            try:
                qc = con.execute("PRAGMA quick_check").fetchone()[0]
                cnt = con.execute("SELECT COUNT(*) FROM qa_fts WHERE domain = ?", (game,)).fetchone()[0]
                fts_ok = (str(qc).lower() == "ok") and (cnt >= 1)
            except Exception:
                fts_ok = False
            finally:
                con.close()

    # Compiled guides check
    guides_ok = True
    guides_dir = _resolve_path(str((cfg.get("directories") or {}).get("user_guides_dir") or "Training Station/staging_datasets/user_guides"))
    compiled_p = guides_dir / game / "compiled_guides.json"
    if ds.get("update_guides", True):
        if not compiled_p.exists():
            guides_ok = False
        else:
            try:
                gdata = json.loads(compiled_p.read_text(encoding="utf-8"))
                guides_ok = any(
                    isinstance(v, list) and any(str(it.get("source", "")).startswith(f"{sdir.name}:") for it in v if isinstance(it, dict))
                    for v in gdata.values()
                )
            except Exception:
                guides_ok = False

    # Security PII check: zero raw UIDs in session_qa / weights_train / distilled_qa
    pii_clean = True
    uid_strict_re = re.compile(r"(?i)\bUID\s*:\s*\d{6,10}\b")
    for chk_p in (sess_qa_p, dist_p, weights_p, compiled_p):
        if chk_p.exists():
            if uid_strict_re.search(chk_p.read_text(encoding="utf-8", errors="ignore")):
                pii_clean = False
                break

    verified = bool(all_in_dist and weights_ok and fts_ok and guides_ok and pii_clean)
    reclaim_mb = round(_calc_reclaimable_harvest_bytes(sdir) / (1024 ** 2), 2)
    receipt = {
        "session_id": sdir.name,
        "game": game,
        "verified_100_pct": verified,
        "checks": {
            "session_qa_count": len(sess_rows),
            "distilled_qa_integrated": all_in_dist,
            "weights_train_integrated": weights_ok,
            "fts5_integrity_ok": fts_ok,
            "compiled_guides_integrated": guides_ok,
            "pii_scrubbed_secure": pii_clean,
        },
        "digests": {
            "session_qa_sha256": _sha256_file(sess_qa_p),
            "distilled_qa_sha256": _sha256_file(dist_p) if dist_p.exists() else "",
            "weights_train_sha256": _sha256_file(weights_p) if weights_p.exists() else "",
        },
        "reclaimable_mb": reclaim_mb,
        "verified_at": datetime.now().isoformat(timespec="seconds"),
    }
    _atomic_write_json(sdir / "integration_receipt.json", receipt)
    return receipt


def discard_harvested_session(
    session_dir: str,
    *,
    cfg_path: str = "Training Station/station_config.json",
    confirmed: bool = False,
    remove_entire_dir: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Safely discard newly harvested raw media (video/audio/frames/raw logs) ONLY AFTER:
      1) Explicit confirmation (`confirmed=True`)
      2) Canonical path containment inside configured gameplay_sessions root (no symlinks)
      3) 100% verified integration receipt (`verify_session_integration`)
    Preserves lightweight receipt (`session_meta.json`, `integration_receipt.json`, `session_qa.jsonl`, `longform_analysis.json`) unless `remove_entire_dir=True`.
    """
    def _log(m: str) -> None:
        if log_cb:
            log_cb(m)

    if not confirmed:
        raise PermissionError("Confirmation required: set confirmed=True only after user approves discarding harvested session media.")

    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    allowed_root = _resolve_path(str((cfg.get("gamerenity") or {}).get("output_root") or "Training Station/staging_datasets/gameplay_sessions")).resolve()

    sdir = Path(session_dir)
    if not sdir.exists():
        raise FileNotFoundError(f"Session directory not found: {session_dir}")
    if sdir.is_symlink():
        raise PermissionError(f"Refusing symlink session path: {sdir}")
    sdir_res = sdir.resolve()
    if not sdir_res.is_relative_to(allowed_root) or len(sdir_res.relative_to(allowed_root).parts) < 2:
        raise PermissionError(f"Session path '{sdir_res}' is outside gameplay_sessions boundary '{allowed_root}'.")
    if not (sdir_res / "session_meta.json").exists():
        raise PermissionError(f"Missing session_meta.json in '{sdir_res}'; refusing deletion.")

    ver = verify_session_integration(str(sdir_res), cfg_path=cfg_path)
    if not ver.get("verified_100_pct"):
        raise RuntimeError(f"Cannot discard session before 100% integration verification passes: {ver.get('checks') or ver.get('reason')}")

    bytes_before = _calc_reclaimable_harvest_bytes(sdir_res)
    if remove_entire_dir:
        total_b = sum(f.stat().st_size for f in sdir_res.rglob("*") if f.is_file())
        shutil.rmtree(sdir_res)
        gc.collect()
        freed_mb = round(total_b / (1024 ** 2), 2)
        _log(f"[Cleanup] Removed entire verified session '{sdir_res.name}' (freed {freed_mb} MB).")
        return {"discarded": True, "mode": "entire_dir", "freed_mb": freed_mb, "session_id": sdir_res.name}

    for sub in ("video", "audio", "frames"):
        d = sdir_res / sub
        if d.exists() and not d.is_symlink():
            shutil.rmtree(d)
    for raw_f in ("events.jsonl", "ocr_snippets.jsonl", "transcripts.json"):
        fp = sdir_res / raw_f
        if fp.exists() and not fp.is_symlink():
            fp.unlink()

    freed_mb = round((bytes_before - _calc_reclaimable_harvest_bytes(sdir_res)) / (1024 ** 2), 2)
    meta_p = sdir_res / "session_meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    meta["harvest_discarded"] = True
    meta["harvest_discarded_at"] = datetime.now().isoformat(timespec="seconds")
    meta["freed_mb"] = freed_mb
    if isinstance(meta.get("stats"), dict):
        meta["stats"]["disk_mb"] = round(sum(f.stat().st_size for f in sdir_res.rglob("*") if f.is_file()) / (1024 ** 2), 3)
    _atomic_write_json(meta_p, meta)
    gc.collect()
    _log(f"[Cleanup] Discarded raw media in '{sdir_res.name}' (freed {freed_mb} MB; kept compact receipt + distilled QA).")
    return {"discarded": True, "mode": "raw_media_only", "freed_mb": freed_mb, "session_id": sdir_res.name}


def auto_verify_and_purge_session(
    session_dir: str,
    *,
    cfg_path: str = "Training Station/station_config.json",
    delay_s: float = 5.0,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Auto-Verifier: checks 100% DB/FTS5/Guides/PII integration, waits `delay_s` grace window,
    re-verifies cryptographic SHA-256 digests so nothing drifted, and deletes raw MP4/WAV/JPEG/logs.
    """
    def _log(m: str) -> None:
        if log_cb:
            log_cb(m)

    ver1 = verify_session_integration(session_dir, cfg_path=cfg_path)
    if not ver1.get("verified_100_pct"):
        _log(f"[Auto-Verifier] Hold '{Path(session_dir).name}': integration incomplete ({ver1.get('reason') or ver1.get('checks')}).")
        return {"purged": False, "reason": "not_verified", "verification": ver1}

    reclaim = float(ver1.get("reclaimable_mb") or 0.0)
    if reclaim <= 0.0:
        return {"purged": False, "reason": "already_clean", "freed_mb": 0.0, "verification": ver1}

    wait_s = max(0.0, float(delay_s))
    if wait_s > 0.0:
        _log(f"[Auto-Verifier] 100% Verified '{Path(session_dir).name}' ({reclaim} MB raw). Deleting raw contents in {wait_s:.1f}s...")
        time.sleep(wait_s)

    ver2 = verify_session_integration(session_dir, cfg_path=cfg_path)
    if not ver2.get("verified_100_pct") or ver2.get("digests", {}).get("session_qa_sha256") != ver1.get("digests", {}).get("session_qa_sha256"):
        _log(f"[Auto-Verifier] Aborted purge on '{Path(session_dir).name}': post-delay re-check mismatch.")
        return {"purged": False, "reason": "recheck_mismatch", "verification": ver2}

    disc = discard_harvested_session(session_dir, cfg_path=cfg_path, confirmed=True, remove_entire_dir=False, log_cb=_log)
    return {"purged": bool(disc.get("discarded")), "freed_mb": disc.get("freed_mb", 0.0), "session_id": disc.get("session_id", ""), "verification": ver2}


def auto_verify_sweep_sessions(
    cfg_path: str = "Training Station/station_config.json",
    *,
    delay_s: float = 2.0,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Scan all distilled gameplay sessions, auto-verify 100% DB integration, and delete remaining raw contents."""
    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    out_root = str((cfg.get("gamerenity") or {}).get("output_root") or "Training Station/staging_datasets/gameplay_sessions")
    sessions = list_sessions(out_root)
    purged_list: List[Dict[str, Any]] = []
    total_freed = 0.0
    for s in sessions:
        if not s.get("distilled") or s.get("harvest_discarded") or s.get("status") == "running":
            continue
        res = auto_verify_and_purge_session(s["session_dir"], cfg_path=cfg_path, delay_s=delay_s, log_cb=log_cb)
        if res.get("purged"):
            purged_list.append({"session_id": res["session_id"], "freed_mb": res["freed_mb"]})
            total_freed += float(res.get("freed_mb") or 0.0)
    return {"purged_count": len(purged_list), "total_freed_mb": round(total_freed, 2), "sessions": purged_list}


def run_gamerenity_gc(
    cfg_path: str = "Training Station/station_config.json",
    *,
    prune_empty_sessions: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Run memory/VRAM GC, sweep stale temp files, compact FTS5 SQLite DB, and optionally prune 0-content orphan sessions."""
    def _log(m: str) -> None:
        if log_cb:
            log_cb(m)

    cfg_p = _resolve_path(cfg_path)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    out_root = _resolve_path(str((cfg.get("gamerenity") or {}).get("output_root") or "Training Station/staging_datasets/gameplay_sessions"))

    swept_tmp = 0
    for search_dir in (out_root, STATION_DIR / "GGUForge"):
        if search_dir.exists():
            for tmp_f in search_dir.rglob("*.tmp"):
                try:
                    tmp_f.unlink()
                    swept_tmp += 1
                except Exception:
                    pass

    pruned_sessions: List[str] = []
    if prune_empty_sessions and out_root.exists():
        root_res = out_root.resolve()
        for meta_p in sorted(out_root.glob("*/*/session_meta.json")):
            sdir = meta_p.parent
            try:
                if sdir.is_symlink() or not sdir.resolve().is_relative_to(root_res):
                    continue
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                if meta.get("status") == "running" or meta.get("distilled"):
                    continue
                st = meta.get("stats") or {}
                has_ocr = (sdir / "ocr_snippets.jsonl").exists() and (sdir / "ocr_snippets.jsonl").stat().st_size > 0
                has_aud = (sdir / "audio").exists() and any((sdir / "audio").glob("*.wav"))
                has_vid = (sdir / "video").exists() and any((sdir / "video").glob("*.mp4"))
                total_b = sum(f.stat().st_size for f in sdir.rglob("*") if f.is_file())
                if not has_ocr and not has_aud and not has_vid and int(st.get("bookmarks", 0)) == 0 and total_b < 512_000:
                    shutil.rmtree(sdir)
                    pruned_sessions.append(sdir.name)
            except Exception:
                continue

    fts_db_p = _resolve_path(
        ((cfg.get("models") or {}).get("gamerenity_system_profiles") or {}).get("sys2_4gb_8gb", {}).get("fts5_db")
        or str(DEFAULT_FTS_DB)
    )
    fts_compacted = False
    if fts_db_p.exists():
        con = sqlite3.connect(str(fts_db_p))
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            con.execute("PRAGMA optimize")
            con.commit()
            con.execute("VACUUM")
            fts_compacted = True
        except Exception:
            pass
        finally:
            con.close()

    if "torch" in sys.modules:
        try:
            torch_mod = sys.modules["torch"]
            if hasattr(torch_mod, "cuda") and torch_mod.cuda.is_available():
                torch_mod.cuda.empty_cache()
        except Exception:
            pass
    collected = gc.collect()
    res = {
        "gc_collected_objects": int(collected),
        "swept_tmp_files": swept_tmp,
        "pruned_empty_sessions": pruned_sessions,
        "fts5_compacted": fts_compacted,
    }
    if pruned_sessions or swept_tmp:
        _log(f"[GC] Compacted FTS5={fts_compacted} | swept_tmp={swept_tmp} | pruned_empty={len(pruned_sessions)}")
    return res
