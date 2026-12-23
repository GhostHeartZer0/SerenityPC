import importlib
import tkinter as tk
from tkinter import scrolledtext, simpledialog, messagebox, filedialog, ttk
import tkinter.font as tkFont
import threading, traceback, sys, os, shutil, json, zlib, time, queue, subprocess, re, atexit, webbrowser, io, faulthandler, struct, random, difflib, ipaddress, socket, urllib.parse, weakref, contextlib, ctypes, inspect
try:
    import numpy as np
except ImportError:
    np = None
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional, Tuple

# --- Smart App Control & Localized Cache Paths ---
def setup_localized_environment():
    """Create and configure the application's local writable directories.

    PyInstaller exposes its unpacked bundle through ``sys._MEIPASS``.  During
    normal execution the directory containing this file is used instead.  A
    missing or unusable bundle path is ignored so startup remains reliable.
    """
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        bundle_dir = getattr(sys, "_MEIPASS", None)
        base_dir = bundle_dir or os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.abspath(os.fspath(base_dir))

    cache_dir = os.path.join(base_dir, ".cache")
    directories = {
        "users": os.path.join(base_dir, "Users"),
        "tmp": os.path.join(base_dir, ".tmp"),
        "cache": cache_dir,
        "cuda": os.path.join(cache_dir, "cuda"),
        "triton": os.path.join(cache_dir, "triton"),
        "torch_extensions": os.path.join(cache_dir, "torch_extensions"),
        "pycache": os.path.join(cache_dir, "pycache"),
    }

    for directory in directories.values():
        os.makedirs(directory, exist_ok=True)

    ext_archive_dir = str(os.environ.get("SERENITY_EXTENDED_ARCHIVE_DIR") or "").strip()
    if not ext_archive_dir:
        cfg_candidate = os.path.join(base_dir, "System", "config.json")
        if os.path.exists(cfg_candidate):
            try:
                with open(cfg_candidate, "r", encoding="utf-8") as cf:
                    ext_archive_dir = str(json.load(cf).get("extended_archive_dir") or "").strip()
            except Exception:
                ext_archive_dir = ""
    if ext_archive_dir:
        os.environ["SERENITY_EXTENDED_ARCHIVE_DIR"] = os.path.abspath(ext_archive_dir)

    # Set these before importing libraries which inspect them at import time.
    os.environ.update({
        "TEMP": directories["tmp"],
        "TMP": directories["tmp"],
        "CUDA_CACHE_PATH": directories["cuda"],
        "TRITON_CACHE_DIR": directories["triton"],
        "TORCH_EXTENSIONS_DIR": directories["torch_extensions"],
        "PYTHONPYCACHEPREFIX": directories["pycache"],
    })
    return directories["users"]


def _serenity_ext_root(script_dir: str) -> str:
    """Resolve the extended research archive root: env -> config-set env -> legacy S: drive -> workspace."""
    root = str(os.environ.get("SERENITY_EXTENDED_ARCHIVE_DIR") or "").strip()
    if root:
        return root
    legacy = r"S:\LLM\M Data"
    if os.path.isdir(legacy):
        return legacy
    fallback = os.path.join(script_dir, "System", "research")
    try:
        os.makedirs(fallback, exist_ok=True)
    except OSError:
        pass
    return fallback


def initialize_system_managers():
    """Load system components after the localized paths are available."""
    global WidgetLogger, FileAndWidgetLogger, LoadingScreen, log_uncaught_exception
    global HardwareProfile, MediaProcessor, SystemMonitor, enable_fault_debugging
    global ThreadSafeDict, ThreadSafeList, ThinkingDisplay, patch_gguf_architecture
    global patch_llama_deallocator, ToolTip, TutorialOverlay, enable_high_dpi_awareness
    global DynamicParamRegistry, MarkdownEngine, open_settings_window
    global open_text_scaling_center, run_auto_detect, VaultManager
    global set_offline_mode, is_offline_mode, STTManager
    global GemmaToolRegistry, KVManager, TurboVecIndex, bind_entry_limit, OrchestrationManager
    global CognitiveAffectEngine, AffectState, SemanticVault, ThoughtIsolation, setup_marquee_label
    global format_receipt_block, inject_receipts, make_digest, make_entry, system_grounding_lines
    global BackupGuard, OversightController
    global get_condensed_sidecar_path, get_original_history_path, is_condensed_sidecar
    global SlashSkillPopup, show_skill_tree_popup, safe_zlib_decompress

    from System.serenity_utils import (
        WidgetLogger, FileAndWidgetLogger, LoadingScreen, log_uncaught_exception,
        HardwareProfile, MediaProcessor, SystemMonitor, enable_fault_debugging,
        ThreadSafeDict, ThreadSafeList, ThinkingDisplay, patch_gguf_architecture,
        patch_llama_deallocator, ToolTip, TutorialOverlay,
        enable_high_dpi_awareness, bind_entry_limit, setup_marquee_label,
        safe_zlib_decompress,
    )
    from System.modular_registry import DynamicParamRegistry
    from System.markdown_engine import MarkdownEngine
    from System.settings_ui import (
        open_settings_window, open_text_scaling_center, run_auto_detect,
    )
    from System.vault_manager import VaultManager
    from System.network_guard import set_offline_mode, is_offline_mode
    from System.stt_manager import STTManager
    from System.tool_registry import GemmaToolRegistry
    from System.kv_manager import KVManager, TurboVecIndex
    from System.orchestration_manager import OrchestrationManager
    from System.affect_engine import CognitiveAffectEngine, AffectState
    from System.semantic_vault import SemanticVault
    from System.history_oversight import (
        BackupGuard, OversightController,
        get_condensed_sidecar_path, get_original_history_path, is_condensed_sidecar,
    )
    from System.thought_isolation import ThoughtIsolation
    from System.tool_trace import (
        format_receipt_block,
        inject_receipts,
        make_digest,
        make_entry,
        system_grounding_lines,
    )
    from System.skills_registry import SlashSkillPopup, show_skill_tree_popup


USERS_DATA_PATH = setup_localized_environment()
initialize_system_managers()
if TYPE_CHECKING:
    from tkinter import Canvas, Label, Button, Frame, Text, Scale
    from tkinter.scrolledtext import ScrolledText
    from typing import cast
    import torch
    from turboquant import TurboQuantCache
    import psutil

# --- Import Custom Modules ---
from serenity_resources import (THEME, THEMES, TEXTURE_STYLES, apply_theme_to_global, THERMO_COLORS, CHAT_BG_COLORS, CHAT_FG_COLORS, 
                              INPUT_FG_COLORS, GPU_LAYER_MAP, CONTEXT_SIZE_MAP, 
                              PERSONA_DISPLAY_INFO, PERSONA_IDLE_MAP, PERSONA_PROMPTS, 
                              DELEGATION_SYSTEM_PROMPTS, SUBAGENT_SYSTEM_PROMPTS,
                              AVATAR_FILENAMES, ANIMATION_SEQUENCE, DEEP_COOK_PHASES, 
                              DEEP_COOK_SYSTEM_PROMPTS, APP_ICON, MEDIA_DIR, TOOLS_DIR,
                              TRI_ATTENTION_ENABLED, TRI_ATTENTION_BUDGET)
# --- Debugging & Fault Handling ---
enable_fault_debugging()

# --- DPI & Hardware Initialization ---
enable_high_dpi_awareness()
HardwareProfile.initialize_gpu_acceleration()


# --- Custom Logic Scripts ---
# (Moved inside the try-except block for robustness)

# --- Library Imports ---
LIBRARIES_LOADED = False
EARLY_IMPORT_ERROR_MSG = ""
SYSTEM_MONITOR_LOADED = False
TORCH_AVAILABLE = False

# Global place holders for deferred imports
llama_cpp = None
Llama = None
Image = None
ImageTk = None
cv2 = None
windnd = None
VisionHandler = None
generate_master_summary = None
settings_manager = None
nvidia_ml = None
torch = None
psutil: Any = None

def load_heavy_libraries():
    global llama_cpp, Llama, Image, ImageTk, cv2, windnd, VisionHandler, generate_master_summary, settings_manager, nvidia_ml, torch, LIBRARIES_LOADED, EARLY_IMPORT_ERROR_MSG, SYSTEM_MONITOR_LOADED, TORCH_AVAILABLE, psutil
    try:
        print("Importing Llama, PIL, and CV2 in background...")
        import llama_cpp as lc
        from llama_cpp import Llama as ll
        from PIL import Image as img, ImageTk as imgtk
        try:
            import cv2 as cv
        except ImportError:
            cv = None
        try:
            wd = importlib.import_module("windnd")
        except ImportError:
            wd = None
        from System.vision_handler import VisionHandler as vh
        from System.synthesis_handler import generate_master_summary as gms
        from System import settings_manager as sm
        
        llama_cpp = lc
        Llama = ll
        patch_llama_deallocator()
        Image = img
        ImageTk = imgtk
        cv2 = cv
        windnd = wd
        VisionHandler = vh
        generate_master_summary = gms
        settings_manager = sm
        LIBRARIES_LOADED = True
    except Exception as e:
        EARLY_IMPORT_ERROR_MSG = f"FATAL ERROR: Missing library.\n\n{e}"
        print(EARLY_IMPORT_ERROR_MSG, file=sys.stderr)
        LIBRARIES_LOADED = False

    try:
        import psutil as ps
        global psutil
        psutil = ps
        import pynvml as nvml
        nvml.nvmlInit()
        nvidia_ml = nvml
        SYSTEM_MONITOR_LOADED = True
    except Exception as e:
        print(f"Warning: System monitoring libraries (psutil/nvidia-ml-py) not found. {e}", file=sys.stderr)

    try:
        import torch as th
        torch = th
        TORCH_AVAILABLE = True
    except ImportError:
        print("Warning: torch not found. CUDA cache clearing disabled.", file=sys.stderr)

def get_dynamic_core_mask():
    try:
        import psutil
        total = psutil.cpu_count(logical=True)
        if total is None: return None
        if total < 4: return list(range(total))
        if total == 4: return list(range(3)) # Reserve 1
        return list(range(total - 2)) # Reserve 2 for 5+
    except: return None

def set_high_performance_affinity():
    if SYSTEM_MONITOR_LOADED:
        try:
            p = psutil.Process()
            mask = get_dynamic_core_mask() or list(range(psutil.cpu_count(logical=True)))
            p.cpu_affinity(mask) 
            print("[APEX] AI pinned to Performance Cores.")
        except Exception as e:
            print(f"Failed to set CPU affinity: {e}")

def set_apex_affinity():
    """
    Force-locks the process to P-cores and sets priority to Above Normal.
    """
    if not SYSTEM_MONITOR_LOADED: return
    try:
        p = psutil.Process(os.getpid())
        mask = get_dynamic_core_mask() or list(range(psutil.cpu_count(logical=True)))
        p.cpu_affinity(mask)
        p.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
        print(" > [APEX] P-Cores locked in.")
    except Exception as e:
        print(f"[APEX] Error: Couldn't lock in. {e}")

def kill_engine_on_shutdown(*args, **kwargs):
    """Ensure all engine backend child processes are terminated cleanly on exit."""
    print("[SYSTEM] Serenity shutting down... cleaning up backend processes.")
    if SYSTEM_MONITOR_LOADED:
        try:
            current_process = psutil.Process()
            children = current_process.children(recursive=True)
            for child in children:
                try:
                    print(f"[SYSTEM] Terminating child: {child.pid}")
                    child.terminate()
                except Exception:
                    pass
            _, alive = psutil.wait_procs(children, timeout=2.0)
            for child in alive:
                try:
                    child.kill()
                except Exception:
                    pass
        except Exception:
            pass

# Register the cleanup hook
atexit.register(kill_engine_on_shutdown)


# ThreadSafeDict, ThreadSafeList, and ThinkingDisplay moved to System/serenity_utils.py
# GemmaToolRegistry and TurboVecIndex moved to System/tool_registry.py and System/kv_manager.py

# Global Font Specifications (Base Sizes for 100% Text Scale)
BASE_FONT_SPECS = {
    "main": {"family": "Segoe UI", "size": 13},
    "small": {"family": "Segoe UI", "size": 12},
    "italic": {"family": "Segoe UI", "size": 13, "slant": "italic"},
    "large": {"family": "Segoe UI", "size": 14},
    "bold": {"family": "Segoe UI", "size": 13, "weight": "bold"},
    "ui_button": {"family": "Segoe UI", "size": 13},
    "ui_label": {"family": "Segoe UI", "size": 12},
    "ui_small": {"family": "Segoe UI", "size": 11},
    "log": {"family": "Consolas", "size": 8},
    "log_bold": {"family": "Consolas", "size": 8, "weight": "bold"},
    "stats": {"family": "Consolas", "size": 8},
    "stats_bold": {"family": "Consolas", "size": 8, "weight": "bold"},
    # Markdown Support
    "md_bold": {"family": "Segoe UI", "size": 13, "weight": "bold"},
    "md_italic": {"family": "Segoe UI", "size": 13, "slant": "italic"},
    "md_bold_italic": {"family": "Segoe UI", "size": 13, "weight": "bold", "slant": "italic"},
    "md_thought": {"family": "Consolas", "size": 11, "slant": "italic"},
    "md_math_inline": {"family": "Consolas", "size": 12, "slant": "italic"},
    "md_math_block": {"family": "Consolas", "size": 12, "slant": "italic"},
    "md_table": {"family": "Consolas", "size": 11},
    "md_code": {"family": "Consolas", "size": 11},
    "md_header": {"family": "Segoe UI", "size": 15, "weight": "bold"},
    "md_header_1": {"family": "Segoe UI", "size": 17, "weight": "bold"},
    "md_header_2": {"family": "Segoe UI", "size": 15, "weight": "bold"},
    "md_header_3": {"family": "Segoe UI", "size": 13, "weight": "bold"},
    "md_quote": {"family": "Segoe UI", "size": 13, "slant": "italic"},
    "md_strike": {"family": "Segoe UI", "size": 13, "overstrike": True}
}

# Window-responsive scaling: how much each font grows with window size.
# 1.0 = full response (UI text), 0.0 = fixed (ignores window size).
# Code/log fonts intentionally low so they stay compact.
_FONT_WINDOW_RESPONSIVENESS = {
    "log": 0.3, "log_bold": 0.3,
    "stats": 0.15, "stats_bold": 0.15,
    "md_thought": 0.5, "md_math_inline": 0.5, "md_math_block": 0.5,
    "md_table": 0.5, "md_code": 0.5,
}

_GEMMA_MM_CHAT_FORMAT = (
    "{% for message in messages %}"
    "{% if message.role == 'system' %}"
    "<|turn>system\n{{ message.content }}<turn|>\n"
    "{% endif %}"
    "{% if message.role == 'user' %}"
    "<|turn>user\n"
    "{% if message.content is string %}"
    "{{ message.content }}"
    "{% endif %}"
    "{% if message.content is iterable %}"
    "{% for content in message.content %}"
    "{% if content.type == 'image_url' and content.image_url is string %}"
    "{{ content.image_url }}"
    "{% endif %}"
    "{% if content.type == 'image_url' and content.image_url is mapping %}"
    "{{ content.image_url.url }}"
    "{% endif %}"
    "{% endfor %}"
    "{% for content in message.content %}"
    "{% if content.type == 'text' %}"
    "{{ content.text }}"
    "{% endif %}"
    "{% endfor %}"
    "{% endif %}"
    "<turn|>\n"
    "{% endif %}"
    "{% if message.role == 'assistant' and message.content is not none %}"
    "<|turn>model\n{{ message.content }}<turn|>\n"
    "{% endif %}"
    "{% endfor %}"
    "{% if add_generation_prompt %}"
    "<|turn>model\n"
    "{% endif %}"
)

_INKLING_MM_CHAT_FORMAT = (
    "{% for message in messages %}"
    "{% if message.role == 'system' %}"
    "<|message_system|><|content_text|>{{ message.content }}<|end_message|>"
    "{% endif %}"
    "{% if message.role == 'user' %}"
    "{% if message.content is string %}"
    "<|message_user|><|content_text|>{{ message.content }}<|end_message|>"
    "{% endif %}"
    "{% if message.content is iterable %}"
    "{% for content in message.content %}"
    "{% if content.type == 'image_url' and content.image_url is string %}"
    "<|message_user|>{{ content.image_url }}<|end_message|>"
    "{% endif %}"
    "{% if content.type == 'image_url' and content.image_url is mapping %}"
    "<|message_user|>{{ content.image_url.url }}<|end_message|>"
    "{% endif %}"
    "{% endfor %}"
    "{% for content in message.content %}"
    "{% if content.type == 'text' %}"
    "<|message_user|><|content_text|>{{ content.text }}<|end_message|>"
    "{% endif %}"
    "{% endfor %}"
    "{% endif %}"
    "{% endif %}"
    "{% if message.role == 'assistant' and message.content is not none %}"
    "<|message_model|><|content_text|>{{ message.content }}<|end_message|><|content_model_end_sampling|>"
    "{% endif %}"
    "{% endfor %}"
)


def _configure_mm_chat_handler(chat_handler, model_path):
    """Applies architecture-specific multimodal Jinja template overrides on Llava15ChatHandler."""
    m_lower = (model_path or "").lower()
    if "gemma" in m_lower:
        setattr(chat_handler, "CHAT_FORMAT", _GEMMA_MM_CHAT_FORMAT)
    elif "inkling" in m_lower:
        setattr(chat_handler, "CHAT_FORMAT", _INKLING_MM_CHAT_FORMAT)


def _enable_control_token_detokenize(model):
    """Preserves Inkling-2, Qwen4, Gemma4, and Muse-Glimmer CONTROL/special channel tags during detokenize."""
    arch = str((getattr(model, "metadata", None) or {}).get("general.architecture", "")).lower()
    if (arch.startswith("inkling") or arch.startswith("qwen4") or arch.startswith("gemma4") or arch.startswith("muse") or "glimmer" in arch) and hasattr(type(model), "detokenize") and not getattr(model, "_control_detok_patched", False):
        orig_detok = type(model).detokenize
        try:
            mdl_ref = weakref.ref(model)
            def _detok(tokens, prev_tokens=None, special=True, _ref=mdl_ref, _orig=orig_detok):
                m = _ref()
                if m is None:
                    raise RuntimeError("Model closed")
                return _orig(m, tokens, prev_tokens=prev_tokens, special=True)
        except TypeError:
            _orig_bound = model.detokenize
            def _detok(tokens, prev_tokens=None, special=True, _orig=_orig_bound):
                return _orig(tokens, prev_tokens=prev_tokens, special=True)
        model.detokenize = _detok
        setattr(model, "_control_detok_patched", True)
        setattr(model, "_inkling_detok_patched", True)

_enable_inkling_control_detokenize = _enable_control_token_detokenize


class _BosAligningFormatter:
    """Prepends model BOS string when add_bos_token=true but Jinja template omits {{ bos_token }}."""

    def __init__(self, inner, bos_str: str):
        self._inner = inner
        self._bos = bos_str

    def __call__(self, *args, **kwargs):
        resp = self._inner(*args, **kwargs)
        if self._bos and getattr(resp, "prompt", None) and not resp.prompt.startswith(self._bos):
            resp.prompt = self._bos + resp.prompt
        return resp


def _patch_model_bos_chat_handler(model) -> None:
    """Aligns chat_template.default with tokenizer.ggml.add_bos_token=true when template omits bos_token."""
    if model is None or getattr(model, "_bos_chat_handler_patched", False):
        return
    if getattr(model, "chat_handler", None) is not None:
        return
    meta = getattr(model, "metadata", None)
    if not isinstance(meta, dict):
        return
    if str(meta.get("tokenizer.ggml.add_bos_token", "")).lower() != "true":
        return
    tpl = meta.get("tokenizer.chat_template", "")
    handlers = getattr(model, "_chat_handlers", None)
    if not isinstance(tpl, str) or not tpl or not isinstance(handlers, dict) or "chat_template.default" not in handlers:
        return
    try:
        import llama_cpp.llama_chat_format as lcf
        bos_id = model.token_bos()
        if not isinstance(bos_id, int) or bos_id < 0:
            return
        bos_str = model.detokenize([bos_id], special=True).decode("utf-8", "replace")
        if not bos_str:
            return
        eos_id = model.token_eos()
        eos_str = model.detokenize([eos_id], special=True).decode("utf-8", "replace") if (isinstance(eos_id, int) and eos_id >= 0) else ""
        jfmt = lcf.Jinja2ChatFormatter(
            template=tpl,
            eos_token=eos_str,
            bos_token=bos_str,
            stop_token_ids=[eos_id] if (isinstance(eos_id, int) and eos_id >= 0) else None,
        )
        probe = jfmt(messages=[{"role": "user", "content": "Hi"}])
        if getattr(probe, "prompt", "").startswith(bos_str):
            setattr(model, "_bos_chat_handler_patched", True)
            return
        handlers["chat_template.default"] = lcf.chat_formatter_to_chat_completion_handler(
            _BosAligningFormatter(jfmt, bos_str)
        )
        setattr(model, "_bos_chat_handler_patched", True)
        print(f"[INFERENCE] Aligned missing BOS token ({bos_str!r}, id={bos_id}) on chat_template.default")
    except Exception:
        pass

class _ChatStreamDemux:
    """
    Live token-streaming demuxer for main chat_history.
    Preserves exact whitespace/newlines, isolates thought channels to thought_log_update,
    and suppresses raw tool-call markup from flashing in chat_history.
    """
    _THOUGHT_OPENERS = (
        "<|channel>thought", "<channel|thought>", "<|channel|>thought",
        "<|channel|>analysis", "<|channel|>reasoning", "<think>", "<thought>",
        "<|think|>", "<|thought|>", "[thinking]", "[thought]", "[reasoning]", "[draft]",
        "<|content_thinking|>", "<|message_model|><|content_thinking|>",
        "to=self<|message|>", "<|start|>assistant to=self", "to=self",
        "here's a thinking process:", "here is a thinking process:", "thinking process:",
    )
    _OPENERS_BY_PROTO = {
        "gemma4": ("<|channel>thought", "<channel|thought>", "<|channel|>thought", "<|channel|>analysis", "<|channel|>reasoning"),
        "think_xml": ("<think>", "<thought>", "<|think|>", "<|thought|>", "[thinking]", "[thought]", "[reasoning]", "[draft]"),
        "harmony_atem": ("to=self<|message|>", "<|start|>assistant to=self", "to=self", "<|message|>"),
        "inkling": ("<|content_thinking|>", "<|message_model|><|content_thinking|>", "<|think|>", "<think>"),
        "generic": _THOUGHT_OPENERS,
    }
    _THOUGHT_CLOSER_RE = re.compile(
        r'(?:<channel\|>|<\/channel\|?>|<\|channel\|?>final|<\|channel\|?>text|'
        r'<\|channel\|?>assistant|<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>|'
        r'\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|\[\/DRAFT\]|'
        r'(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|'
        r'(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>)',
        re.IGNORECASE,
    )
    _CLOSER_BY_PROTO = {
        "gemma4": re.compile(r'(?:<channel\|>|<\/channel\|?>|<\|channel\|?>\s*(?:final|text|assistant))', re.IGNORECASE),
        "think_xml": re.compile(r'(?:<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>|\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|\[\/DRAFT\])', re.IGNORECASE),
        "harmony_atem": re.compile(r'(?:(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>)', re.IGNORECASE),
        "inkling": re.compile(r'(?:(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|<\/\|think\|>|<\/think>)', re.IGNORECASE),
        "generic": _THOUGHT_CLOSER_RE,
    }
    _TOOL_PREFIX_RE = re.compile(
        r'(?:<\|tool_call>|<ctrl42>call:|\[TOOL_CALLS\]|<tool_call>|<function=|<\|tool>call:|call:[a-zA-Z_][\w_]*\s*\{|:[a-zA-Z_][a-zA-Z0-9_]*:\s*\{|'
        r'<(?:[a-zA-Z_][\w.-]*:)?function_calls?\b|<\|start\|>assistant\s+to=(?!user\b|commentary\b|final\b|self\b)[\w.-]+<\|message\|>|'
        r'\b(?:delegate_subtask|mcsp_circuit_sandbox|web_search|read_file|read_file_range|'
        r'write_file|patch_file|list_directory|organize_files|run_terminal_command)\s*\()',
        re.IGNORECASE,
    )
    _THOUGHT_STRIP_RE = re.compile(
        r'(?i)<\|channel\|?>\s*(?:thought|analysis|reasoning)|<channel\|thought>|'
        r'<think>|<thought>|<\|think\|>|<\|thought\|>|\[(?:thinking|thought|reasoning|draft)\]|'
        r'<\|content_thinking\|>|<\|message_model\|>|'
        r'<\|start\|>assistant\s+to=self(?:<\|message\|>)?|to=self<\|message\|>|<\|message\|>|<\|eom\|>'
    )
    _COMMON_VISIBLE_MARKER_PAT = (
        r'<turn\|>|<\|turn>(?:model|user|system)?|<\/turn>|<eos>|<bos>|'
        r'<\|im_end\|>|<\|im_start\|>(?:assistant|user|system)?|'
        r'<tool_call\|>|<\|tool_call>|<\|tool_response>|<tool_response\|>|'
        r'(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>|'
        r'<\|start\|>assistant\s+to=(?:user|commentary|final)[\w.-]*|'
        r'<\|message\|>|<\|eom\|>|<\|eot\|>|<\|end_of_text\|>'
    )
    _VISIBLE_MARKER_BY_PROTO = {
        "gemma4": re.compile(rf'(?i){_COMMON_VISIBLE_MARKER_PAT}|<channel\|>|<\/channel\|?>|<\|channel\|?>\s*(?:final|text|assistant|thought)'),
        "think_xml": re.compile(rf'(?i){_COMMON_VISIBLE_MARKER_PAT}|<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>'),
        "harmony_atem": re.compile(rf'(?i){_COMMON_VISIBLE_MARKER_PAT}'),
        "inkling": re.compile(rf'(?i){_COMMON_VISIBLE_MARKER_PAT}|<\|content_text\|>|<\|end_message\|>|<\|message_model\|>'),
        "generic": re.compile(rf'(?i){_COMMON_VISIBLE_MARKER_PAT}|<channel\|>|<\/channel\|?>|<\|channel\|?>\s*(?:final|text|assistant|thought)|<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>|<\|content_text\|>|<\|end_message\|>|<\|message_model\|>'),
    }
    _VISIBLE_MARKER_RE = _VISIBLE_MARKER_BY_PROTO["generic"]
    _PARTIAL_CALL_TAIL_RE = re.compile(r'(?i)(?:^|\n)[ \t]*(?:call(?::[a-zA-Z_][\w_]*)?|:[a-zA-Z_][\w_]*:?)\s*$')

    def __init__(self, process_queue, start_in_thought: bool = False, protocol: str = "generic", thinking_enabled: bool = True):
        self._pq = process_queue
        self._buf = ""
        self._in_thought = bool(start_in_thought)
        self._thought_pos = 0
        self._visible_pos = 0
        self._suppress_tool = False
        self.streamed_visible = False
        self._proto = protocol if protocol in self._CLOSER_BY_PROTO else "generic"
        self._thinking_enabled = bool(thinking_enabled)
        self._emitted_thought_any = False

    def _emit_thought(self, raw_chunk: str):
        if not raw_chunk:
            return
        clean = self._THOUGHT_STRIP_RE.sub("", raw_chunk)
        if not self._emitted_thought_any:
            clean = clean.lstrip("\r\n")
            if not clean.strip():
                return
        if clean and self._thinking_enabled and self._pq:
            self._pq.put({"status": "thought_log_update", "content": clean})
            self._pq.put({"status": "thought_stream", "content": clean})
            self._emitted_thought_any = True

    def _emit_visible(self, raw_chunk: str):
        if not raw_chunk:
            return
        vis_re = self._VISIBLE_MARKER_BY_PROTO.get(self._proto, self._VISIBLE_MARKER_RE)
        delta = vis_re.sub("", raw_chunk)
        if "/n" in delta:
            delta = _STREAM_LITERAL_NL_RE.sub(lambda m: "\n" * (len(m.group(0)) // 2), delta)
        if delta and self._pq:
            self._pq.put({"status": "streaming", "content": delta})
            self.streamed_visible = True

    def feed(self, token: str):
        if not token or self._suppress_tool:
            return
        self._buf += token
        lower = self._buf.lower().lstrip()
        openers = self._OPENERS_BY_PROTO.get(self._proto, self._THOUGHT_OPENERS)
        closer_re = self._CLOSER_BY_PROTO.get(self._proto, self._THOUGHT_CLOSER_RE)

        if not self._in_thought and self._visible_pos == 0:
            if len(lower) < 48 and (
                (
                    lower.startswith(("<", "[", "thought", "thinking", "to=", "call", "here's a thinking", "here is a thinking"))
                    or (len(lower) <= 4 and "call".startswith(lower))
                )
                and not any(op in lower for op in openers)
                and not closer_re.search(self._buf)
                and not self._TOOL_PREFIX_RE.search(self._buf)
                and not (self._proto in ("harmony_atem", "generic") and lower.startswith("<|message|>"))
            ):
                return
            if (
                any(op in lower for op in openers)
                or lower.startswith(("thought\n", "thought\r\n", "thought:"))
                or (self._proto in ("harmony_atem", "generic") and lower.startswith("<|message|>"))
            ):
                self._in_thought = True

        if self._in_thought:
            m = closer_re.search(self._buf)
            if m:
                self._emit_thought(self._buf[self._thought_pos:m.start()])
                if self._emitted_thought_any and self._pq:
                    self._pq.put({"status": "thought_close"})
                self._in_thought = False
                self._emitted_thought_any = False
                matched_hdr = m.group(0)
                if re.match(r'(?i)^<\|start\|>assistant\s+to=(?!user\b|commentary\b|final\b|self\b)', matched_hdr):
                    self._buf = matched_hdr + self._buf[m.end():]
                else:
                    self._buf = self._buf[m.end():].lstrip("\r\n")
                self._thought_pos = 0
                self._visible_pos = 0
                if not self._buf:
                    return
            else:
                # Hold trailing partial closers/openers (<, [, <|, <|start|>, to=) so fragments never leak into thoughts
                t_tail = self._buf[self._thought_pos:]
                t_hold = 0
                for marker, win in (("<|start|>", 160), ("to=", 140), ("<|", 64), ("<", 24), ("[", 24)):
                    idx = t_tail.rfind(marker)
                    if idx != -1 and len(t_tail) - idx < win:
                        t_hold = max(t_hold, len(t_tail) - idx)
                t_emit_end = len(self._buf) - t_hold
                if t_emit_end > self._thought_pos:
                    self._emit_thought(self._buf[self._thought_pos:t_emit_end])
                    self._thought_pos = t_emit_end
                return

        m_tool = self._TOOL_PREFIX_RE.search(self._buf[self._visible_pos:])
        if m_tool:
            self._emit_visible(self._buf[self._visible_pos:self._visible_pos + m_tool.start()])
            self._visible_pos += m_tool.start()
            self._suppress_tool = True
            return

        # Hold trailing markers/partial bare call: prefix so raw tool markup or tags never flash
        tail = self._buf[self._visible_pos:]
        hold = 0
        for marker, win in (("<|start|>", 160), ("to=", 140), ("<|", 64), ("<", 24), ("[", 24)):
            idx = tail.rfind(marker)
            if idx != -1 and len(tail) - idx < win:
                hold = max(hold, len(tail) - idx)
        m_call_tail = self._PARTIAL_CALL_TAIL_RE.search(tail)
        if m_call_tail and len(tail) - m_call_tail.start() < 48:
            hold = max(hold, len(tail) - m_call_tail.start())
        emit_end = len(self._buf) - hold
        if emit_end > self._visible_pos:
            self._emit_visible(self._buf[self._visible_pos:emit_end])
            self._visible_pos = emit_end

    def finish(self):
        if self._in_thought:
            self._emit_thought(self._buf[self._thought_pos:])
            if self._emitted_thought_any and self._pq:
                self._pq.put({"status": "thought_close"})
            self._in_thought = False
            self._emitted_thought_any = False
            self._thought_pos = len(self._buf)
            return
        if self._suppress_tool:
            return
        if len(self._buf) > self._visible_pos and not self._TOOL_PREFIX_RE.search(self._buf[self._visible_pos:]):
            self._emit_visible(self._buf[self._visible_pos:])
            self._visible_pos = len(self._buf)


# --- Precompiled Streaming & Repetition Regexes (Wave 2 P2) ---
_STREAM_CLOSERS_RE = re.compile(
    r'(?:<\/think>|<\/thought>|<\/\|think\|>|<\|channel>text|<\|channel>assistant|<\|channel\|>final|<\|channel\|>text|<\|channel\|>assistant|<channel\|>|<\/channel\|>|\[\/DRAFT\]|\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|[\u27e7⟧]\s*<\/think>|[\u27e7⟧]|(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>|<\|start\|>assistant\s+to=(?!self\b)[\w.-]+|(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>)',
    re.IGNORECASE,
)
_STREAM_TRANSITION_HEADER_RE = re.compile(
    r'(?:^\s*(?:<\|channel\|?>\s*(?:final|text|assistant)|<channel\|>|<\/channel\|?>)|(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>|<\|start\|>assistant\s+to=[\w.-]+|<\|message\|>|<\|eom\|>|<\|eot\|>|(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>)'
)
_STREAM_THOUGHT_OPENERS_CLEAN_RE = re.compile(
    r"(?i)<think>|<thought>|<\|think\|>|<\|channel>thought|<channel\|thought>|<\|channel\|?>analysis|<\|channel\|?>thought|<\|channel\|?>reasoning|<\|im_start\|>thought|(?:<\|message_model\>)?<\|content_thinking\>|<\|message_model\>|<\|end_message\>|<\|content_model_end_sampling\>|<\|start\|>assistant\s+to=[^<|\r\n]{1,120}(?:<\|message\|>)?|to=[^<|\r\n]{1,120}<\|message\|>|to=self|<\|message\|>|<\|eom\|>|<\|eot\|>|\[draft\]|\[thinking\]|\[thought\]|\[reasoning\]|^thought[\s:]+|here's a thinking process:?|here is a thinking process:?|^thinking process:?|[\u27e6⟦]"
)
_STREAM_MID_TOOL_RE = re.compile(
    r'(?:(?:<\|start\|>assistant\s+)?to=(?!user\b|commentary\b|final\b|self\b)[^<|\r\n]{1,120}<\|message\|>|<\|start\|>assistant\s+to=(?!user\b|commentary\b|final\b|self\b)[\w.-]+|<(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?)\b|<\|tool_call>|<ctrl42>call:|call:[a-zA-Z_][\w_]*\s*\{|\[TOOL_CALLS\]|<function=[\w_]+>)',
    re.IGNORECASE,
)
_STREAM_LITERAL_NL_RE = re.compile(r'(?<![a-zA-Z0-9_:\\/])(?:/n)+(?![a-z][a-z0-9_]*)')
_DC_TAG_RE = re.compile(r'<[^>]+>')

_REP_CODE_BLOCK_RE = re.compile(r'```[\s\S]*?```')
_REP_XML_TOOL_RE = re.compile(r'<(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?)[\s\S]*?(?:<\/(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?)>|$)', re.IGNORECASE)
_REP_BRACKET_TOOL_RE = re.compile(r'\[TOOL_CALLS\][\s\S]*?(?=\n\n|$)', re.IGNORECASE)
_REP_CALL_TOOL_RE = re.compile(
    r'(?:<ctrl42>call:|<\|tool_call>call:|<\|tool_call\|>call:|<\|tool>call:|:[a-zA-Z_][a-zA-Z0-9_]*:\s*\{|call:|action:|<(?:channel\|)?(?:execute_tool|executetool)>)[\s\S]*?(?:<\/(?:execute_tool|executetool)>|\}|\n|$)',
    re.IGNORECASE,
)
_REP_FN_TOOL_RE = re.compile(
    r'\b(?:web_search|read_file|read_file_range|write_file|patch_file|list_directory|organize_files|control_serenitydev|run_terminal_command|get_system_stats|control_rgb|generate_image|generate_video|send_peer_message|send_peer_mail|check_serenity_mailbox|manage_quarantine_mail|share_chat_with_peer|pair_serenity_peer|delegate_to_serenitydev|delegate_subtask|mcsp_circuit_sandbox)\s*\([\s\S]*?\)',
    re.IGNORECASE,
)


# --- Inference serialization fallback (module scope) -------------------------
# The canonical inference lock lives on the ChatbotApp instance (`_inference_lock`,
# an RLock). `_gate_for` resolves it for real app instances and falls back to a
# process-global RLock for stub/partially-initialized objects (unit-test dummies,
# mocks) so the guarded-stream helpers never raise AttributeError on them.
_GLOBAL_INFERENCE_LOCK = threading.RLock()


def _gate_for(obj):
    gate = getattr(obj, "_inference_gate", None)
    if callable(gate):
        return gate()
    lock = getattr(obj, "_inference_lock", None)
    if lock is None:
        return _GLOBAL_INFERENCE_LOCK
    return lock


class _LockedInferenceStream:
    """Iterator holding `_inference_lock` from creation through exhaustion, close(), or GC (even if never started)."""

    def __init__(self, it, lock, owner):
        self._it = iter(it)
        self._lock = lock
        self._owner = owner
        self._released = False

    def _release(self):
        if self._released:
            return
        self._released = True
        if threading.get_ident() == self._owner:
            try:
                self._lock.release()
            except RuntimeError:
                pass
        else:
            print("[INFERENCE WARN] Stream closed from non-owner thread; lock release deferred to owner timeout.", flush=True)

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self._it)
        except BaseException:
            self._release()
            raise

    def close(self):
        try:
            close_fn = getattr(self._it, "close", None)
            if callable(close_fn):
                close_fn()
        finally:
            self._release()

    def __del__(self):
        self._release()


class ChatbotApp:
    if TYPE_CHECKING:
        root: tk.Tk
        loading_screen: LoadingScreen
        right_panel: Optional['Canvas']
        avatar_image_item: Optional[int]
        avatar_text_item: Optional[int]
        log_window_item: Optional[int]
        thinking_display: Optional['ThinkingDisplay']
        hw_mode_label: Optional['Label']
        system_status_label: Optional['Label']
        persona_name_button: Optional['Button']
        persona_label: Optional['Label']
        lore_btn: Optional['Button']
        depth_slider: Optional['Scale']
        chat_history: Optional['ScrolledText']
        past_history_view: Optional['ScrolledText']
        user_input: Optional['Text']
        status_frame: Optional['Frame']
        prompt_display: Optional['Text']
        desc_container: Optional['Frame']
        persona_desc_label: Optional['Label']
        stats_frame: Optional['Frame']
        log_container: Optional['Frame']
        log_switch_canvas: Optional['Canvas']
        log_frame: Optional['Frame']
        thought_log: Optional['Text']
        error_log: Optional['Text']
        load_model_button: Optional['Button']
        action_button: Optional['Button']
        hurry_button: Optional['Button']
        send_button: Optional['Button']
        deep_thought_button: Optional['Button']
        switch_knob: Optional[int]
        btn_image: Optional['Button']
        btn_video: Optional['Button']
        btn_watch: Optional['Button']
        btn_sizes: Optional['Button']
        sizes_popup: Optional['tk.Toplevel']
        btn_history: Optional['Button']
        timeline_frame: Optional['tk.Frame']
        progress_label: Optional['tk.Label']
        timeline_bar: Optional['ttk.Progressbar']
        style: Optional['ttk.Style']
        stats_labels: Dict[str, 'Label']
        params: Dict[str, Any]
        model_paths: Dict[str, str]
        gpu_layer_config: Dict[str, int]
        context_size_config: Dict[str, int]
        messages: List[Dict[str, str]]
        state: Dict[str, Any]
        pending_task: Optional[Dict[str, Any]]
        dirs: Dict[str, str]
        config_file: str
        scratchpad_file: str
        error_log_file: str
        script_dir: str
        icon_path: str
        fonts: Dict[str, tkFont.Font]
        active_persona_level: int
        max_persona_level: int
        model: Optional[Any]
        model_path: str
        current_model_tier: Optional[str]
        gpu_handle: Optional[Any]
        text_buffer: str
        last_update_time: float
        chunk_counter: int
        avatar_states: Dict[str, Any]
        avatar_pil_images: Dict[str, Any]
        config: Dict[str, Any]
        stop_process: threading.Event
        process_queue: queue.Queue
        idle_timer_id: Optional[str]
        tmp_img: Optional[Any]
        current_trans_img: Optional[Any]
        chat_handler: Optional[Any]
        sub_chunk_size: int
        _status_timer: Optional[str]
        stats_thread: Optional[threading.Thread]
        secret_trigger: Optional[Any]
        last_user_message: str

    def __init__(self, tk_root, loading_screen):
        print("ChatbotApp initializing...")
        self.root = tk_root
        self.root.title("SerenityPC")
        self.loading_screen = loading_screen
        self.dynamic_param_registry = DynamicParamRegistry()
        self.stt_manager = STTManager()
        self.mic_button = None
        
        self._rgb_supported_val = None
        self.media_cache = {}
        self.link_counter = 0
        self.placeholder_img = None
        
        # --- Configuration & Paths ---
        if getattr(sys, "frozen", False):
            self.script_dir = os.path.dirname(sys.executable)
        else:
            self.script_dir = os.path.dirname(os.path.abspath(__file__))
        self.BASE_DIR = self.script_dir
        self.live_dir = os.path.join(self.script_dir, "Live")
        
        # Determine icon path
        # Determine icon path (Prioritize serenity_resources.APP_ICON)
        self.icon_path = APP_ICON
        if not os.path.exists(self.icon_path):
            self.icon_path = ""

        # --- Set Window Icon ---
        if self.icon_path:
            try: self.root.iconbitmap(self.icon_path)
            except Exception: pass

        if not LIBRARIES_LOADED:
            messagebox.showerror("Dependency Error", EARLY_IMPORT_ERROR_MSG)
            self.root.quit(); return

        media_candidates = [
            os.path.join(self.script_dir, "Media"),
            MEDIA_DIR,
            os.path.join(self.script_dir, "System", "Media"),
        ]
        media_path = next((p for p in media_candidates if os.path.isdir(p)), os.path.join(self.script_dir, "System", "Media"))

        self.dirs = {
            "Media": media_path,
            "History": os.path.join(self.script_dir, "History"),
            "Models": os.path.join(self.script_dir, "Models"),
            "Logs": os.path.join(self.script_dir, "Logs"),
            "System": os.path.join(self.script_dir, "System"),
            "Users": os.path.join(self.script_dir, "Users")
        }
        for k, d in self.dirs.items():
            if k != "Media":
                os.makedirs(d, exist_ok=True)
        
        self.turbo_vec = None

        # Start background polling        
        # Support user-preferred 'settings.json' in root or System/
        self.config_file = os.path.join(self.script_dir, "System", "config.json")
        for p in [os.path.join(self.script_dir, "settings.json"), 
                  os.path.join(self.script_dir, "System", "settings.json")]:
            if os.path.exists(p):
                self.config_file = p
                break
        
        if not os.path.exists(self.config_file) and os.path.exists(os.path.join(self.script_dir, "config.json")):
            self.config_file = os.path.join(self.script_dir, "config.json")
        self.scratchpad_file = os.path.join(self.dirs["Logs"], "scratchpad.txt")
        self.error_log_file = os.path.join(self.dirs["Logs"], "error_log.txt")
        self.message_log_file = os.path.join(self.dirs["Logs"], "message_log.txt")

        # Migrate legacy root history & user files
        self._migrate_legacy_user_files()

        # --- Visual Resources ---
        self.fonts = {}
        for k, spec in BASE_FONT_SPECS.items():
            self.fonts[k] = tkFont.Font(**spec)
        
        # --- State Management ---
        self.state = ThreadSafeDict({
            "running": False, "deep_cook": False, "initial_setup": False,
            "turbo": False, "persona_clicks": 0, "log_view": "thought",
            "deep_cook_behavior": "oneshot",
            "safety_margin_mb": 200, 
            "virtual_vram": 0,
            "avatar_current": "off",
            "response_started": False,
            "staged_multimodal": None,
            "processing_queue": [],
            "auto_watch": False,
            "xmemory_active": False,
            "vram_layer_offset": 0,
            "staged_attachments": [],
            "multimodal_core": "Internal",
            "streaming_mode": "Buffered",
            "max_token_ratio": 4,
            "dmn_backbone": {},
            "dmn_training_stop": threading.Event(),
            "dmn_training_thread": None,
        })
        self.history_state = {"view": "levels", "level": None}

        self.app_shutdown_event = threading.Event()
        self.stop_process = threading.Event()
        self.soft_halt_event = threading.Event()
        self.tool_cancel_event = threading.Event()
        self._active_tool_procs = set()
        self._active_tool_procs_lock = threading.Lock()
        self._active_confirm_events = []
        self.process_queue = queue.Queue()
        self._queue_poll_after_id = None
        
        # Core Objects
        self.model = None
        self._model_load_lock = threading.RLock()
        # Process-wide inference serialization: prevents concurrent decode on the shared
        # llama_cpp Llama instance (root cause of 'Fatal Python error: Aborted' crashes,
        # see Logs/fault_log.txt: two _generation_worker threads inside llama decode).
        self._inference_lock = threading.RLock()
        # Atomic generation-slot claim gate (closes the send_message check-then-spawn
        # TOCTOU race that allowed double worker spawns).
        self._send_gate = threading.Lock()
        self._load_gen = 0
        self.model_path = ""
        self.media_processor = MediaProcessor(self)
        self.system_monitor = SystemMonitor(self)
        self.current_model_tier = None
        self.active_persona_level = 3
        self.orchestrator_persona_level = 3
        
        # Data Containers
        self.avatar_states = {}     
        self.avatar_pil_images = {} 
        self.config = ThreadSafeDict()
        self.params = {}
        self.model_paths = {
            "fast": "", "search": "", "low": "", "med": "", "high": "", "secret": "", "deep_cook": "", 
            "vision_video": "", "vision_video_projector": "",
            "vision_video_deep": "", "vision_video_deep_projector": "",
            "vision_multimodal": "", "vision_multimodal_projector": ""
        }
        
        tier_list = ["fast", "search", "low", "med", "high", "transcendent", "secret", "deep_cook", "vision_video", "vision_video_deep", "vision_multimodal"]
        self.gpu_layer_config = {tier: -1 for tier in tier_list}
        self.context_size_config = {tier: 32768 if "vision" not in tier else 8192 for tier in tier_list}
        self.context_size_config["high"] = 262144
        self.context_size_config["secret"] = 131072
        self.context_size_config["vision_video_deep"] = 16384
        self.session_context_overrides: Dict[str, int] = {}
        
        self.kv_manager = None
        self.vault_manager = VaultManager(
            history_dir=self.dirs.get("History", os.path.join(self.script_dir, "History")),
            state_dir=self.dirs.get("System", os.path.join(self.script_dir, "System"))
        )
        self.tool_registry = GemmaToolRegistry(self)
        # --- Budget & Limits tracker (EnvM port, 2026-12-12) ---
        try:
            from System.budget_limits import BudgetTracker
            self.budget_tracker = BudgetTracker(app=self)
        except Exception as _bt_err:
            self.budget_tracker = None
            print(f"[BUDGET] Tracker init failed: {_bt_err}")
        self.orchestration_manager = OrchestrationManager(self)
        init_u_dir = os.path.join(self.dirs.get("Users", os.path.join(self.script_dir, "Users")), "Default")
        os.makedirs(init_u_dir, exist_ok=True)
        self.semantic_vault = SemanticVault(db_path=os.path.join(init_u_dir, "semantic_vault.db"))
        self.affect_engine = CognitiveAffectEngine()
        self.thought_isolator = ThoughtIsolation()
        self.backup_guard = BackupGuard()
        self.oversight_controller = OversightController(
            serenity_mode=str(self.config.get("serenity_trim_oversight_mode", "off")),
            cecilia_slider=float(self.config.get("cecilia_hybrid_affect_slider", 0.0)),
            nonblocking=bool(self.config.get("trim_oversight_nonblocking", True)),
            state_path=os.path.join(init_u_dir, "trim_oversight_state.json"),
            queue_path=os.path.join(init_u_dir, "trim_pending_queue.json"),
            persist_queue=bool(self.config.get("trim_queue_persist", True)),
            backup_guard=self.backup_guard,
            thought_log_cb=lambda txt: self.process_queue.put({"status": "thought_log_update", "content": f"\n{txt}\n"}) if hasattr(self, "process_queue") else None,
            affect_engine=self.affect_engine,
            semantic_vault=self.semantic_vault,
        )
        self._last_user_activity_time = time.time()
        self._vault_modal_open = False
        self.temp_config = {tier: 0.8 if "vision" not in tier else 0.1 for tier in tier_list}
        self.temp_config["vision_multimodal"] = 1.0 # Gemma-4 Best Practice
        self.temp_config["secret"] = 0.5 # More accurate and focused
        
        self.top_p_config = {tier: 0.95 if "vision" not in tier else 0.9 for tier in tier_list}
        self.top_p_config["vision_multimodal"] = 0.95 # Gemma-4 Best Practice
        
        self.min_p_config = {tier: 0.05 if "vision" not in tier else 0.0 for tier in tier_list}
        self.min_p_config["secret"] = 0.1 # Tighter bounds
        self.repeat_penalty_config = {tier: 1.1 for tier in tier_list}
        self.repeat_penalty_config["secret"] = 1.15 # Less repeating
        self.frequency_penalty_config = {tier: 0.0 for tier in tier_list}
        self.presence_penalty_config = {tier: 0.0 for tier in tier_list}
        self.stop_strings_config = {tier: "###,<|endoftext|>,<|im_end|>,<|turn>,<turn|>,<|tool_response>,<tool_response|>,<eos>" for tier in tier_list}
        self.n_batch_config = {tier: 512 for tier in tier_list}
        
        self.top_k_config = {tier: 64 for tier in tier_list}
        self.top_k_config["vision_multimodal"] = 64 # Gemma-4 Best Practice

        # Load persisted configuration before building UI so all controls reflect saved state
        try:
            self.load_config()
        except Exception as _cfg_e:
            print(f"[CONFIG] Initial config pre-load warning: {_cfg_e}")

        # Apply initial text scale and font family after config is loaded
        _apply_font_family = getattr(self, "apply_font_family", None)
        if callable(_apply_font_family):
            _apply_font_family(
                self.config.get("ui_font", "Segoe UI"),
                self.config.get("mono_font", "Consolas"),
                persist=False,
            )
        _apply_text_scale = getattr(self, "apply_text_scale", None)
        if callable(_apply_text_scale):
            _apply_text_scale(self.config.get("text_scale", 100), persist=False)

        # Load DMN Backbone
        self._load_dmn_backbone()
        self.max_persona_level = int(self.config.get("max_persona_level", 7) or 7)
        self.messages = []
        self.gpu_handle = None
        self.text_buffer = ""
        self.last_update_time = 0.0
        self.chunk_counter = 0
        
        self.pending_task = None
        
        # --- UI Placeholders for Static Analysis ---
        self.right_panel = None
        self.avatar_image_item = None
        self.avatar_text_item = None
        self.log_window_item = None
        self.thinking_display = None
        self.hw_mode_label = None
        self.p2p_mail_btn = None
        self.system_status_label = None
        self.persona_name_button = None
        self.live_agent_process = None
        self.persona_label = None
        self.lore_btn = None
        self.depth_slider = None
        self.chat_history = None
        self.past_history_view = None
        self.user_input = None
        self.status_frame = None
        self.prompt_display = None
        self.desc_container = None
        self.persona_desc_label = None
        self.stats_frame = None
        self.stats_labels = {}
        self.stats_row_frames = []
        self.stats_title_labels = []
        self.log_container = None
        self.log_header_frame = None
        self.log_header_label = None
        self.self_analysis_btn = None
        self.lock_logout_btn = None
        self.clear_log_btn = None
        self.log_switch_canvas = None
        self.switch_knob = None
        self.log_frame = None
        self.subagent_log = None
        self.thought_log = None
        self.error_log = None
        self.tool_log = None
        self.diag_log = None
        self._log_switch_icon_ids: Dict[str, int] = {}
        self.budget_bar_frame = None
        self.budget_bar_label = None
        self.budget_detail_label = None
        self.budget_bar_window_item = None
        self._budget_bar_expanded = False
        self._budget_expand_after = None
        self._budget_collapse_after = None
        self._budget_tick_after = None
        self.load_model_button = None
        self.action_button = None
        self.hurry_button = None
        self.btn_image = None
        self.btn_video = None
        self.btn_watch = None
        self.btn_sizes = None
        self.sizes_popup = None
        self.btn_clear_queue = None
        self.btn_active = None
        self.btn_history = None
        self.active_tab = "active"
        self.send_button = None
        self.deep_thought_button = None
        self.secret_trigger = None
        self.last_user_message = ""
        self._status_timer = None
        self.stats_thread = None
        self.idle_timer_id = None
        self.ecstatic_timer_id = None
        self.tmp_img = None
        self.current_trans_img = None
        self.chat_handler = None
        self.sub_chunk_size = 8 # Default to 8 frames per slice for 6GB stability

        self.log_update_buffer = ""
        self.thought_stream_buffer = ""
        self.agentic_stream_buffer = ""
        self._dropdown_store: Dict[str, Dict[str, Any]] = {}
        self.last_log_dispatch = 0
        self.log_update_limit = 100 # Max messages per queue tick to prevent UI freeze

        # --- Queue Dispatch Table ---
        self.queue_handlers: Dict[str, Any] = {
            # Resolve this callback defensively: some model-loading paths do not
            # provide a dedicated success handler, and direct attribute access
            # causes both static analysis and dispatch to fail in that case.
            "load_success": lambda msg: getattr(self, "_handle_load_success", lambda _msg: None)(msg),
            "load_error": lambda msg: getattr(self, "_handle_load_error", lambda _msg: None)(msg),
            "stats_update": lambda msg: getattr(self, "_update_stats_display", lambda _stats: None)(msg.get("stats", {})) if self.stats_labels else None,
            "log_update": lambda msg: getattr(self, "_buffer_thought_log", lambda _content: None)(msg.get("content", "")),
            "thought_log_update": lambda msg: getattr(self, "_buffer_thought_log", lambda _content: None)(msg.get("content", "")),
            "thought_stream": lambda msg: getattr(self, "_buffer_thought_stream", lambda _content: None)(msg.get("content", "")),
            "thought_close": lambda msg: getattr(self, "_handle_thought_close", lambda: None)(),
            "agentic_stream": lambda msg: getattr(self, "_buffer_agentic_stream", lambda _content: None)(msg.get("content", "")),
            "error_log_update": lambda msg: getattr(self, "_buffer_log", lambda _content, **_kw: None)(msg.get("content", ""), is_chat_template=bool(msg.get("is_chat_template", False))),
            "subagent_log_update": lambda msg: self._buffer_subagent_log(msg.get("content", ""), msg.get("tag", "subagent_body")),
            "tool_log_update": lambda msg: self._buffer_tool_log(msg.get("content", "")),
            "diag_log_update": lambda msg: self._buffer_diag_log(msg.get("content", "")),
            "terminal_log_update": lambda msg: getattr(self, "_buffer_terminal_log", lambda _c: None)(msg.get("content", "")),
            "thinking_status": lambda msg: self.thinking_display.update_status(msg.get("content", "Thinking...")) if self.thinking_display and self.thinking_display.winfo_exists() else None,
            "subagent_status": lambda msg: getattr(self, "_handle_subagent_status", lambda _msg: None)(msg),
            "subagent_spawn": lambda msg: getattr(self, "_handle_subagent_spawn", lambda _msg: None)(msg),
            "subagent_stream": lambda msg: getattr(self, "_handle_subagent_stream", lambda _msg: None)(msg),
            "subagent_done": lambda msg: getattr(self, "_handle_subagent_done", lambda _msg: None)(msg),
            "research_lifecycle": lambda msg: getattr(self, "_handle_research_lifecycle", lambda _msg: None)(msg),
            "status_phase": lambda msg: self.thinking_display.set_phase(msg.get("phase", ""), msg.get("details", ""), msg.get("tokens", 0), msg.get("speed", 0.0), msg.get("progress_val", -1)) if self.thinking_display and self.thinking_display.winfo_exists() else None,
            "status_ttft": lambda msg: self.thinking_display.record_ttft(msg.get("ttft", 0.0)) if self.thinking_display and self.thinking_display.winfo_exists() else None,
            "streaming": lambda msg: self._buffer_text(msg.get("content", "")),
            "streaming_replace": lambda msg: self._replace_ai_message(msg.get("content", "")),
            "success": lambda msg: self._handle_session_finished({"user_msg": self.last_user_message, "final_answer": msg.get("content", ""), "is_error": False}),
            "session_finished": lambda msg: self._handle_session_finished(msg),
            "interrupted": lambda msg: self._handle_session_finished({"user_msg": self.last_user_message, "final_answer": msg.get("content", ""), "is_error": False, "halted": True}),
            "deep_cook_ui_batch": lambda msg: self._handle_deep_cook_ui_batch(msg),
            "deep_cook_ui_start": lambda msg: self._handle_deep_cook_ui_start(msg),
            "deep_cook_ui_stream": lambda msg: self._handle_deep_cook_ui_stream(msg),
            "tool_call_start": lambda msg: self._handle_tool_call_ui_start(msg),
            "tool_call_done": lambda msg: self._handle_tool_call_ui_done(msg),
            "vision_oneshot_finish": lambda msg: self.offload_model(),
            "video_progress": lambda msg: self._set_progress(msg.get("content", 0)),
            "stt_transcript": lambda msg: self._handle_stt_result(msg.get("content", ""), msg.get("error", None)),
            "error": lambda msg: self._handle_session_finished({"user_msg": self.last_user_message, "final_answer": msg.get("content", ""), "is_error": True}),
            "cleanup": lambda msg: self._run_hygiene_on_main_thread(),
            "ui_callback": lambda msg: msg["fn"]()
        }
        try:
            from System.serenity_p2p_ui_wiring import wire_serenity_app
            wire_serenity_app(self)
        except Exception as _p2p_e:
            print(f"[P2P] Wiring notice: {_p2p_e}")

        self.network_watchdog = None
        try:
            from System.serenity_mail_courier import CrossStateP2PTransport, NetworkWatchdog
            self.network_watchdog = NetworkWatchdog(
                discovery_service=CrossStateP2PTransport.get_discovery_service(),
                error_log_path=getattr(self, "error_log_file", ""),
                message_log_path=getattr(self, "message_log_file", ""),
                poll_interval=10.0,
            )
            self.network_watchdog.start()
        except Exception as _wd_e:
            print(f"[SMP-V3] Watchdog notice: {_wd_e}")

        self.p2p_http_server = None
        try:
            import secrets as _secrets
            from System.serenity_mail_courier import LocalP2PHttpServer
            from System.serenity_p2p_ui_wiring import _get_courier
            listen_port = int(self.config.get("p2p_listen_port", 8006) or 8006)
            self.p2p_auth_token = _secrets.token_urlsafe(32)
            self.p2p_http_server = LocalP2PHttpServer(
                courier_provider=lambda: _get_courier(self),
                host="127.0.0.1",
                port=listen_port,
                auth_token=self.p2p_auth_token,
                require_auth=True,
            )
            if self.p2p_http_server.start():
                print(f"[P2P-HTTP] Listening on {self.p2p_http_server.endpoint_url}")
                try:
                    _c = _get_courier(self)
                    _c.mailbox.sync_local_level_peers(self.p2p_http_server.base_url)
                    _c._refresh_discovery_book()
                except Exception:
                    pass
        except Exception as _p2p_srv_e:
            print(f"[P2P-HTTP] Listener notice: {_p2p_srv_e}")

        self._setup_llama_log_capture()
        self.setup_ui()
        self.apply_current_theme()
        
        # --- Global Zoom Keyboard Shortcuts ---
        for k in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.root.bind_all(k, self.zoom_in)
        for k in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.root.bind_all(k, self.zoom_out)
        for k in ("<Control-0>", "<Control-KP_0>"):
            self.root.bind_all(k, self.zoom_reset)

        self.root.after(100, lambda *args: self.final_initial_setup())
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.set_ui_state(model_loaded=False, generating=False)

    # ================= USER PROFILES & DIRECTORIES =================
    def get_active_username(self) -> str:
        if not hasattr(self, "config") or self.config is None:
            return "Default"
        try:
            val = self.config.get("username", "Default")
            if not isinstance(val, str) or "mock" in str(val).lower() or "mock" in type(val).__name__.lower():
                return "Default"
            un = val.strip()
            return un if un else "Default"
        except Exception:
            return "Default"

    def get_user_history_dir(self, username: Optional[str] = None) -> str:
        un = username if username else self.get_active_username()
        if not isinstance(un, str) or "mock" in str(un).lower() or "mock" in type(un).__name__.lower():
            un = "Default"
        clean_un = "".join(c for c in un.strip() if c.isalnum() or c in ("-", "_", " ")).strip()
        if not clean_un or "mock" in clean_un.lower():
            clean_un = "Default"
        p = os.path.join(self.dirs["History"], clean_un)
        os.makedirs(p, exist_ok=True)
        return p

    def get_user_dir(self, username: Optional[str] = None) -> str:
        un = username if username else self.get_active_username()
        if not isinstance(un, str) or "mock" in str(un).lower() or "mock" in type(un).__name__.lower():
            un = "Default"
        clean_un = "".join(c for c in un.strip() if c.isalnum() or c in ("-", "_", " ")).strip()
        if not clean_un or "mock" in clean_un.lower():
            clean_un = "Default"
        p = os.path.join(self.dirs["Users"], clean_un)
        os.makedirs(p, exist_ok=True)
        return p

    def list_user_profiles(self) -> List[str]:
        show_def = self.config.get("show_default_profile", True) if hasattr(self, "config") and self.config else True
        show_pub = self.config.get("show_public_profile", True) if hasattr(self, "config") and self.config else True
        users = set()
        if show_def: users.add("Default")
        if show_pub: users.add("Public")
        excluded = {"backups", "backups_repair", "jsonz to txt", ".tmp"}

        def _is_valid_user(item: str) -> bool:
            if not isinstance(item, str):
                return False
            il = item.lower()
            return il not in excluded and not il.startswith(("magicmock", "mock_", "<"))

        for d_key in ("Users", "History"):
            base_p = self.dirs.get(d_key)
            if base_p and os.path.exists(base_p):
                for item in os.listdir(base_p):
                    item_p = os.path.join(base_p, item)
                    if os.path.isdir(item_p) and _is_valid_user(item):
                        if (item == "Default" and not show_def) or (item == "Public" and not show_pub):
                            continue
                        users.add(item)
        ext_root = self.get_extended_archive_dir()
        if ext_root and os.path.exists(ext_root):
            for sub in ("Users", "History"):
                ext_sub = os.path.join(ext_root, sub)
                if os.path.isdir(ext_sub):
                    for item in os.listdir(ext_sub):
                        item_p = os.path.join(ext_sub, item)
                        if os.path.isdir(item_p) and _is_valid_user(item):
                            if (item == "Default" and not show_def) or (item == "Public" and not show_pub):
                                continue
                            users.add(item)
        curr = self.get_active_username()
        if curr and _is_valid_user(curr): users.add(curr)
        if not users: users.add("Default")
        return sorted(list(users))

    def get_extended_archive_dir(self) -> str:
        raw = ""
        if hasattr(self, "config") and isinstance(self.config, dict):
            raw = str(self.config.get("extended_archive_dir") or "").strip()
        if not raw:
            raw = str(os.environ.get("SERENITY_EXTENDED_ARCHIVE_DIR") or "").strip()
        return os.path.abspath(raw) if raw else ""

    def _get_history_scan_dirs(self) -> List[str]:
        dirs = []
        seen = set()

        def _add(p: Optional[str]):
            if not p:
                return
            norm = os.path.normcase(os.path.abspath(p))
            if norm not in seen and os.path.isdir(p):
                seen.add(norm)
                dirs.append(os.path.abspath(p))

        uname = self.get_active_username() if hasattr(self, "get_active_username") else "Default"
        _add(self.get_user_history_dir() if hasattr(self, "get_user_history_dir") else (getattr(self, "dirs", {}) or {}).get("History"))
        ext_root = self.get_extended_archive_dir()
        if ext_root:
            _add(os.path.join(ext_root, "History", uname))
            _add(os.path.join(ext_root, "Users", uname, "History"))
            _add(os.path.join(ext_root, "History"))
        return dirs

    def switch_user(self, new_username: str, skip_lock_prompt: bool = False):
        clean_un = "".join(c for c in new_username.strip() if c.isalnum() or c in ("-", "_", " ")).strip()
        if not clean_un: clean_un = "Default"
        old_un = self.get_active_username()

        # Rule: Only auto-lock when swapping to a different profile from a locked profile
        if old_un != clean_un:
            if old_un not in ("Default", "Public") and hasattr(self, 'vault_manager') and self.vault_manager and self.vault_manager.is_lock_enabled():
                self.vault_manager.lock()

        # If switching to an existing locked profile and not already authenticated, prompt for password
        if not skip_lock_prompt and clean_un not in ("Default", "Public") and hasattr(self, 'vault_manager') and self.vault_manager:
            user_dir = self.get_user_dir(clean_un) if hasattr(self, 'get_user_dir') else None
            user_hist_dir = self.get_user_history_dir(clean_un) if hasattr(self, 'get_user_history_dir') else None
            profile_exists = os.path.exists(user_dir) if user_dir else False
            if profile_exists:
                if hasattr(self.vault_manager, 'set_user_context'):
                    self.vault_manager.set_user_context(user_dir, user_hist_dir)
                if self.vault_manager.is_lock_enabled() and self.vault_manager.is_locked():
                    from tkinter import simpledialog
                    pwd = simpledialog.askstring("Vault Unlock Required", f"Profile '{clean_un}' is protected by Serenity Vault.\nEnter master password:", show="*", parent=getattr(self, 'root', None))
                    if not pwd:
                        print(f"[USER] Switching to protected profile '{clean_un}' cancelled.")
                        return False
                    if not self.vault_manager.unlock(pwd):
                        messagebox.showerror("Authentication Failed", "Incorrect master password for vault.", parent=getattr(self, 'root', None))
                        return False

        # Save active config before switching
        save_config = getattr(self, "save_config", None)
        if callable(save_config):
            try: save_config()
            except Exception: pass

        # Clear existing conversation, TurboVec RAM index, and UI to guarantee user isolation
        if hasattr(self, "turbo_vec") and self.turbo_vec and hasattr(self.turbo_vec, "clear"):
            self.turbo_vec.clear()
        if hasattr(self, "messages"):
            self.messages = []
        if hasattr(self, "chat_history") and self.chat_history:
            self.chat_history.config(state=tk.NORMAL)
            self.chat_history.delete("1.0", tk.END)
            self.chat_history.config(state=tk.DISABLED)

        self.config["username"] = clean_un
        user_dir = self.get_user_dir(clean_un)
        user_hist_dir = self.get_user_history_dir(clean_un)
        if hasattr(self, 'vault_manager') and self.vault_manager:
            if hasattr(self.vault_manager, 'set_user_context'):
                self.vault_manager.set_user_context(user_dir, user_hist_dir)
            else:
                self.vault_manager.history_dir = user_hist_dir
        if hasattr(self, "turbo_vec") and self.turbo_vec and hasattr(self.turbo_vec, "set_roots"):
            self.turbo_vec.set_roots(
                history_dir=user_hist_dir,
                user_dir=user_dir,
                extended_archive_dir=self.get_extended_archive_dir(),
                vault_manager=getattr(self, "vault_manager", None),
            )
        if hasattr(self, 'semantic_vault'):
            self.semantic_vault = SemanticVault(db_path=os.path.join(user_dir, "semantic_vault.db"))
        if hasattr(self, 'affect_engine'):
            self._load_cecilia_affect_state(user_dir)
        if hasattr(self, 'oversight_controller') and self.oversight_controller:
            self.oversight_controller.semantic_vault = getattr(self, "semantic_vault", None)
            self.oversight_controller.affect_engine = getattr(self, "affect_engine", None)
            self.oversight_controller.configure(
                state_path=os.path.join(user_dir, "trim_oversight_state.json"),
                queue_path=os.path.join(user_dir, "trim_pending_queue.json"),
                persist_queue=bool(self.config.get("trim_queue_persist", True)),
            )

        # Reset profile-specific fields before merging target
        self.config["user_preferred_name"] = ""
        self.config["user_address_style"] = "Direct / Plain"
        self.config["user_notes"] = ""

        # Load user profile config if exists
        u_cfg_p = os.path.join(user_dir, "config.json")
        if os.path.exists(u_cfg_p):
            try:
                with open(u_cfg_p, "r", encoding="utf-8") as f:
                    u_data = json.load(f)
                self.config.update(u_data)
                self.config["username"] = clean_un
                for _k in ['model_paths', 'gpu_layer_config', 'context_size_config', 'temp_config',
                           'top_p_config', 'min_p_config', 'repeat_penalty_config', 'frequency_penalty_config',
                           'presence_penalty_config', 'stop_strings_config', 'n_batch_config', 'top_k_config']:
                    if isinstance(self.config.get(_k), dict) and hasattr(self, _k):
                        getattr(self, _k).update(self.config[_k])
            except Exception as e:
                print(f"[USER] Failed to load user config {u_cfg_p}: {e}")
        else:
            if callable(save_config):
                save_config()

        # Apply profile-specific theme, scale, fonts, sash
        try:
            from serenity_resources import apply_theme_to_global
            apply_theme_to_global(
                self.config.get("theme", "apex"),
                self.config.get("texture_style", "default"),
                self.config.get("dark_mode", False),
                getattr(self, "active_persona_level", 3),
                (getattr(self, 'model', None) is not None),
                float(self.config.get("texture_intensity", 1.0)),
                color_overrides=self.config.get("color_overrides", {}),
            )
            apply_current_theme = getattr(self, "apply_current_theme", None)
            if callable(apply_current_theme):
                apply_current_theme()
            apply_text_scale = getattr(self, "apply_text_scale", None)
            if callable(apply_text_scale) and "text_scale" in self.config:
                apply_text_scale(self.config["text_scale"], persist=False)
            apply_font_family = getattr(self, "apply_font_family", None)
            if callable(apply_font_family) and "ui_font" in self.config:
                apply_font_family(
                    self.config.get("ui_font", "Segoe UI"),
                    self.config.get("mono_font", "Consolas"),
                    persist=False,
                )
            saved_sash = self.config.get('sash_pos', -1)
            if isinstance(saved_sash, (int, float)) and saved_sash > 50:
                self.root.after(100, lambda: self._apply_sash_pos(int(saved_sash)))
        except Exception as e:
            print(f"[USER] Failed to apply user theme settings: {e}")

        self._load_dmn_backbone()
        load_history = getattr(self, 'load_history', None)
        if callable(load_history) and clean_un != "Default":
            load_history(render_active=True)
        refresh_history_view = getattr(self, 'refresh_history_view', None)
        if callable(refresh_history_view) and getattr(self, 'active_tab', '') == "history":
            refresh_history_view()
        log_and_display = getattr(self, "_log_and_display", None)
        if callable(log_and_display):
            log_and_display(f"Switched user profile to: {clean_un}")
        if hasattr(self, 'soft_reload_turbovec'):
            self.soft_reload_turbovec()
        return True

    def delete_user_profile(self, username: str, password: Optional[str] = None) -> Tuple[bool, str]:
        """
        Safely deletes a user profile directory and associated history directory.
        Protects system profiles ('Default', 'Public') from deletion and requires
        master password verification when the target profile has Vault lock enabled.
        """
        clean_un = "".join(c for c in str(username).strip() if c.isalnum() or c in ("-", "_", " ")).strip()
        if not clean_un:
            return False, "Invalid profile name."

        if clean_un in ("Default", "Public"):
            return False, f"Profile '{clean_un}' is a system profile and cannot be deleted."

        u_dir = os.path.join(self.dirs["Users"], clean_un)
        h_dir = os.path.join(self.dirs["History"], clean_un)
        u_vault_state = os.path.join(u_dir, "vault_state.json")
        if os.path.isfile(u_vault_state):
            try:
                target_vm = VaultManager(history_dir=h_dir, state_dir=u_dir)
                if target_vm.is_lock_enabled():
                    if not password or not target_vm.verify_password(password):
                        return False, f"Master password verification required to delete protected profile '{clean_un}'."
            except Exception as auth_err:
                return False, f"Failed to verify vault lock for '{clean_un}': {auth_err}"

        # If currently active, switch to Default first
        curr_active = self.get_active_username()
        if curr_active == clean_un:
            self.switch_user("Default", skip_lock_prompt=True)

        deleted_any = False

        # Remove from Users directory
        if os.path.exists(u_dir):
            try:
                shutil.rmtree(u_dir)
                deleted_any = True
            except Exception as e:
                return False, f"Failed to delete user profile directory: {e}"

        # Remove from History directory
        if os.path.exists(h_dir):
            try:
                shutil.rmtree(h_dir)
                deleted_any = True
            except Exception as e:
                return False, f"Failed to delete user history directory: {e}"

        if not deleted_any:
            return False, f"Profile '{clean_un}' does not exist on disk."

        print(f"[USER] Deleted user profile '{clean_un}'.")
        return True, f"Profile '{clean_un}' deleted successfully."

    def _load_dmn_backbone(self) -> None:
        """Load the active profile's optional DMN backbone into application state."""
        backbone = {}
        try:
            user_dir = self.get_user_dir()
            paths = (
                os.path.join(user_dir, "dmn_backbone.json"),
                os.path.join(self.dirs["System"], "dmn_backbone.json"),
            )
            for path in paths:
                if not os.path.isfile(path):
                    continue
                with open(path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                if isinstance(data, dict):
                    backbone = data
                    break
                # Non-dict payload: fall through to the System fallback instead
                # of discarding it and stopping the search.
        except (OSError, ValueError, TypeError) as exc:
            print(f"[DMN] Failed to load backbone: {exc}")

        if hasattr(self, "state") and self.state is not None:
            self.state["dmn_backbone"] = backbone

    def _load_cecilia_affect_state(self, user_dir=None):
        if not hasattr(self, "affect_engine") or not self.affect_engine:
            return
        u_dir = user_dir or (self.get_user_dir() if hasattr(self, "get_user_dir") else "")
        if u_dir:
            p = os.path.join(u_dir, "cecilia_affect.json")
            self.affect_engine.load_state(p)

    def _save_cecilia_affect_state(self, user_dir=None):
        if not hasattr(self, "affect_engine") or not self.affect_engine:
            return
        u_dir = user_dir or (self.get_user_dir() if hasattr(self, "get_user_dir") else "")
        if u_dir:
            p = os.path.join(u_dir, "cecilia_affect.json")
            self.affect_engine.save_state(p)

    def _migrate_legacy_user_files(self):
        """Auto-migrates legacy flat History/*.history.* files into History/Default/"""
        try:
            hist_root = self.dirs.get("History")
            if hist_root and os.path.exists(hist_root):
                target_def = os.path.join(hist_root, "Default")
                for f in os.listdir(hist_root):
                    full_p = os.path.join(hist_root, f)
                    if os.path.isfile(full_p) and (f.endswith(".history.jsonz") or f.endswith(".history.encz")):
                        os.makedirs(target_def, exist_ok=True)
                        dest = os.path.join(target_def, f)
                        if not os.path.exists(dest):
                            shutil.move(full_p, dest)
        except Exception as e:
            print(f"[USER] Legacy migration warning: {e}")

    # ================= UI & SETUP =================
    def final_initial_setup(self):
        if self.state["initial_setup"]: return
        self.state["initial_setup"] = True
        self.config = self.load_config()
        if 'main_window' in self.config and self.config['main_window']: 
            self.root.geometry(self.config['main_window'])
        else:
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            w = min(1280, max(1000, int(sw * 0.75)))
            h = min(880, max(680, int(sh * 0.80)))
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.minsize(960, 600)
        
        if self.loading_screen:
            self.loading_screen.stop_and_destroy()
            self.root.deiconify()
        
        self.redirect_logs()
        set_apex_affinity()
        HardwareProfile.set_priority("above_normal")
        self.root.update_idletasks()

        # Apply persisted font family, text scale, and sash position
        if hasattr(self, "apply_font_family") and "ui_font" in self.config:
            self.apply_font_family(self.config.get("ui_font", "Segoe UI"), self.config.get("mono_font", "Consolas"), persist=False)
        if hasattr(self, "apply_text_scale") and "text_scale" in self.config:
            self.apply_text_scale(int(self.config.get("text_scale", 100) or 100), persist=False)
        
        saved_sash = self.config.get('sash_pos', -1)
        if isinstance(saved_sash, (int, float)) and saved_sash > 50:
            self.root.after(350, lambda: self._apply_sash_pos(int(saved_sash)))
        
        # Start UI Watchdog to detect freezes (12s timeout rides out IDE-debug/prefill
        # hiccups while still catching true main-thread hangs; reports now include
        # CPU/RSS/thread-count triage data to distinguish starvation from deadlock)
        try:
            from System.ui_watchdog import UIWatchdog
            self.ui_watchdog = UIWatchdog(self.root, timeout=12.0)
            self.ui_watchdog.start()
        except Exception as _wd_err:
            print(f"[WATCHDOG] Not started: {_wd_err}")
        
        self.load_all_images()
        self.initialize_app()
        self.system_monitor.start()
        self.check_gpu_support()
        self._initialize_rgb_state()
        
        # Windnd Drag and Drop Hook
        if windnd is not None and hasattr(windnd, "hook_dropfiles"):
            try:
                windnd.hook_dropfiles(self.root, func=self._handle_drop_files)
            except Exception as e:
                print(f"Failed to hook drag-and-drop: {e}")

        # Non-blocking, lazy query for RGB support
        self._check_rgb_support_async()

        # Synchronize button state, footer toggles, and colors with loaded config
        try:
            if hasattr(self, "apply_terminal_drawer_visibility"):
                self.apply_terminal_drawer_visibility()
            if hasattr(self, "_sync_deep_cook_ui"):
                self._sync_deep_cook_ui()
            if hasattr(self, "ghost_button") and self.ghost_button:
                self.ghost_button.config(text=self._get_ghost_mode_label(), fg=self._get_ghost_mode_color())
            if hasattr(self, "history_usage_button") and self.history_usage_button:
                self.history_usage_button.config(text=self._get_history_usage_label(), fg=self._get_history_usage_color())
            if hasattr(self, "history_autosave_button") and self.history_autosave_button:
                self.history_autosave_button.config(text=self._get_history_autosave_label(), fg=self._get_history_autosave_color())
            if hasattr(self, "media_gen_button") and self.media_gen_button:
                self.media_gen_button.config(text=self._get_media_gen_label(), fg=self._get_media_gen_color())
        except Exception as _ui_sync_err:
            print(f"[UI] Footer button sync warning: {_ui_sync_err}")
        self.set_ui_state(model_loaded=(self.model is not None), generating=False)
        self.apply_current_theme()

        # Non-blocking, background initialization for TurboVec history indexing
        threading.Thread(target=self._init_turbovec, daemon=True).start()

        # Start Inactivity Watchdog & Startup Lock Verification 
        self._start_inactivity_watchdog()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        if hasattr(self, 'vault_manager') and self.vault_manager.is_locked():
            self.root.after(200, self.show_vault_unlock_modal)
        elif not self.config.get("tutorial_completed", False):
            self.root.after(800, self.start_tutorial_walkthrough)

    def start_tutorial_walkthrough(self):
        """Launches the interactive translucent tutorial walkthrough."""
        tutorial_overlay = getattr(self, '_tutorial_overlay', None)
        tutorial_window = getattr(tutorial_overlay, 'win', None)
        if tutorial_overlay and tutorial_window is not None:
            try:
                tutorial_window.lift()
                return
            except Exception:
                pass
        self._tutorial_overlay = TutorialOverlay(self)

    def _on_user_activity(self, event=None):
        """Resets the inactivity timer on user interaction."""
        self._last_user_activity_time = time.time()

    def _start_inactivity_watchdog(self):
        """Binds user activity listeners and starts the background inactivity watchdog."""
        try:
            self.root.bind_all("<Key>", self._on_user_activity, add="+")
            self.root.bind_all("<Button-1>", self._on_user_activity, add="+")
            self.root.bind_all("<Button-2>", self._on_user_activity, add="+")
            self.root.bind_all("<Button-3>", self._on_user_activity, add="+")
        except Exception: pass
        self.root.after(3000, self._check_inactivity_lock)

    def _check_inactivity_lock(self):
        """Checks if inactivity timeout is exceeded and locks vault if active."""
        if hasattr(self, 'vault_manager') and self.vault_manager.is_lock_enabled():
            if not self.vault_manager.is_locked() and not self._vault_modal_open:
                limit_sec = self.vault_manager.get_auto_lock_seconds()
                if limit_sec > 0:
                    idle_time = time.time() - self._last_user_activity_time
                    if idle_time >= limit_sec:
                        print(f"[VAULT] Inactivity timeout ({limit_sec}s) reached. Locking Serenity Vault.")
                        self.vault_manager.lock()
                        self.show_vault_unlock_modal()
        # Reschedule watchdog
        if self.root.winfo_exists():
            self.root.after(3000, self._check_inactivity_lock)

    def lock_app(self):
        """Manually locks Serenity Vault and displays unlock modal."""
        if not hasattr(self, 'vault_manager'):
            return
        if not self.vault_manager.is_lock_enabled():
            if messagebox.askyesno("Vault Lock Not Configured", "Vault password protection is not configured.\nWould you like to open Settings to set a Master Password?"):
                self.open_settings_window()
            return
        self.vault_manager.lock()
        self.show_vault_unlock_modal()

    def lock_and_logout(self):
        """Locks the Serenity Vault, logs out current profile, and switches to Default profile."""
        if hasattr(self, 'vault_manager'):
            self.vault_manager.lock()
        print("[VAULT] Vault locked and active user logged out.")
        if hasattr(self, 'switch_user'):
            self.switch_user("Default")
        self.show_vault_unlock_modal()

    def show_vault_unlock_modal(self, on_unlock_callback=None):
        """Displays a modal startup profile selector and vault access dialog."""
        if self._vault_modal_open: return
        self._vault_modal_open = True

        unlock_win = tk.Toplevel(self.root)
        unlock_win.title("Serenity - Profile & Vault Access")
        unlock_win.config(bg=THEME["bg_color"])
        unlock_win.transient(self.root)
        unlock_win.grab_set()

        # Dynamic Scaling & Geometry Persistence
        scale_ratio = max(1.0, float(self.config.get("text_scale", 100) or 100) / 100.0)
        def_w = int(480 * scale_ratio)
        def_h = int(380 * scale_ratio)
        saved_geom = self.config.get("vault_modal_geometry", "")

        if saved_geom and "x" in saved_geom:
            try:
                unlock_win.geometry(saved_geom)
            except Exception:
                unlock_win.geometry(f"{def_w}x{def_h}")
        else:
            try:
                x = max(0, self.root.winfo_x() + (self.root.winfo_width() // 2) - (def_w // 2))
                y = max(0, self.root.winfo_y() + (self.root.winfo_height() // 2) - (def_h // 2))
                unlock_win.geometry(f"{def_w}x{def_h}+{x}+{y}")
            except Exception:
                unlock_win.geometry(f"{def_w}x{def_h}")

        def _save_modal_geometry(event=None):
            try:
                if unlock_win.winfo_exists():
                    geom = unlock_win.winfo_geometry()
                    if geom and "+" in geom and not geom.startswith("1x1"):
                        self.config["vault_modal_geometry"] = geom
            except Exception: pass

        unlock_win.bind("<Configure>", _save_modal_geometry)

        tk.Label(unlock_win, text="👤 USER PROFILE & VAULT ACCESS", font=self.fonts["large"], 
                 bg=THEME["bg_color"], fg=THEME["electric_blue"]).pack(pady=(16, 4))

        # Profile selection
        prof_frame = tk.Frame(unlock_win, bg=THEME["bg_color"])
        prof_frame.pack(fill=tk.X, padx=20, pady=(6, 4))

        tk.Label(prof_frame, text="Select Profile:", font=self.fonts["ui_label"],
                 bg=THEME["bg_color"], fg=THEME["fg_color"]).pack(side=tk.LEFT, padx=(0, 8))

        all_profiles = self.list_user_profiles()
        if "Default" not in all_profiles: all_profiles.insert(0, "Default")
        if "Public" not in all_profiles: all_profiles.append("Public")
        
        curr_un = self.get_active_username()
        selected_prof_var = tk.StringVar(value=curr_un if curr_un in all_profiles else "Default")
        prof_combo = ttk.Combobox(prof_frame, textvariable=selected_prof_var, values=all_profiles, state="readonly", width=18)
        prof_combo.pack(side=tk.LEFT, padx=4)

        info_lbl = tk.Label(unlock_win, text="", font=self.fonts["ui_small"],
                            bg=THEME["bg_color"], fg="#aaaaaa", wraplength=400, justify=tk.CENTER)
        info_lbl.pack(pady=(4, 8))

        pwd_frame = tk.Frame(unlock_win, bg=THEME["bg_color"])
        pwd_frame.pack(fill=tk.X, padx=20, pady=2)

        lbl_pwd = tk.Label(pwd_frame, text="Master Password:", font=self.fonts["small"],
                           bg=THEME["bg_color"], fg=THEME["fg_color"])
        lbl_pwd.pack(pady=(0, 4))

        pwd_var = tk.StringVar()
        pwd_entry = tk.Entry(pwd_frame, textvariable=pwd_var, show="*", width=26, 
                             bg=THEME["widget_bg_color"], fg=THEME["fg_color"], 
                             insertbackground=THEME.get("electric_blue", THEME["fg_color"]), font=self.fonts["main"], relief=tk.SUNKEN)
        bind_entry_limit(pwd_entry, max_len=64)
        pwd_entry.pack(pady=2)

        err_lbl = tk.Label(unlock_win, text="", font=self.fonts["ui_button"], bg=THEME["bg_color"], fg="#ff4444")
        err_lbl.pack(pady=2)

        btn_row = tk.Frame(unlock_win, bg=THEME["bg_color"])
        btn_row.pack(pady=(10, 15))

        action_btn = tk.Button(btn_row, text="Proceed", font=self.fonts["ui_button"],
                               bg=THEME["button_active_color"], fg=THEME["fg_color"], padx=14, pady=4, relief=tk.FLAT)
        action_btn.pack(side=tk.LEFT, padx=6)

        cancel_btn = tk.Button(btn_row, text="Cancel", font=self.fonts["ui_button"],
                               bg=THEME["button_bg_color"], fg=THEME["fg_color"], padx=14, pady=4, relief=tk.FLAT)
        cancel_btn.pack(side=tk.LEFT, padx=6)

        def _on_profile_change(*args):
            sel = selected_prof_var.get().strip()
            err_lbl.config(text="")
            if sel == "Default":
                info_lbl.config(text="Default Session: Ephemeral fresh workspace without encryption.")
                lbl_pwd.pack_forget()
                pwd_entry.pack_forget()
                action_btn.config(text="🚀 Enter as Default", bg=THEME["button_active_color"])
            elif sel == "Public":
                info_lbl.config(text="Public Profile: Persistent shared history, accessible without encryption.")
                lbl_pwd.pack_forget()
                pwd_entry.pack_forget()
                action_btn.config(text="🌐 Enter as Public", bg=THEME["button_active_color"])
            else:
                info_lbl.config(text=f"Private Profile '{sel}': Protected with AES-256 Vault Encryption.")
                lbl_pwd.pack(pady=(0, 4))
                pwd_entry.pack(pady=2)
                action_btn.config(text="🔓 Unlock Profile", bg=THEME["button_active_color"])
                pwd_entry.focus_set()

        prof_combo.bind("<<ComboboxSelected>>", _on_profile_change)
        _on_profile_change()

        def _do_action(event=None):
            sel = selected_prof_var.get().strip() or "Default"
            _save_modal_geometry()
            try:
                if callable(getattr(self, "save_config", None)):
                    self.save_config()
            except Exception: pass

            if sel in ("Default", "Public"):
                self._vault_modal_open = False
                self._last_user_activity_time = time.time()
                self.switch_user(sel, skip_lock_prompt=True)
                unlock_win.destroy()
                self._log_and_display(f"Entered workspace as {sel}.")
                if on_unlock_callback:
                    on_unlock_callback()
                else:
                    self.load_history()
                    if hasattr(self, 'history_state') and self.history_state.get("view") == "list":
                        self._render_history_menu()
                return

            # Private profile requires vault unlock
            pwd = pwd_var.get().strip()
            if not pwd:
                err_lbl.config(text="Password cannot be empty for private profile.")
                return

            user_dir = self.get_user_dir(sel)
            user_hist_dir = self.get_user_history_dir(sel)
            if hasattr(self, 'vault_manager') and hasattr(self.vault_manager, 'set_user_context'):
                self.vault_manager.set_user_context(user_dir, user_hist_dir)

            if not self.vault_manager.verify_password(pwd):
                err_lbl.config(text="❌ Incorrect master password.")
                pwd_var.set("")
                pwd_entry.focus_set()
                return

            self._vault_modal_open = False
            self._last_user_activity_time = time.time()
            self.switch_user(sel, skip_lock_prompt=True)
            self.vault_manager.unlock(pwd)
            unlock_win.destroy()
            self._log_and_display(f"Vault unlocked. Active profile: {sel}.")
            if on_unlock_callback:
                on_unlock_callback()
            else:
                self.load_history()
                if hasattr(self, 'history_state') and self.history_state.get("view") == "list":
                    self._render_history_menu()

        action_btn.config(command=_do_action)
        pwd_entry.bind("<Return>", _do_action)
        pwd_entry.bind("<KP_Enter>", _do_action)

        def _on_close_modal():
            _save_modal_geometry()
            try:
                if callable(getattr(self, "save_config", None)):
                    self.save_config()
            except Exception: pass

            self._vault_modal_open = False
            try:
                unlock_win.destroy()
            except Exception: pass

            # Upon unlock fail or cancel during history access, exit history instead of exiting application
            if getattr(self, 'active_tab', None) == 'history' or on_unlock_callback is not None:
                if hasattr(self, '_back_history'):
                    self._back_history()
                if hasattr(self, 'show_active_chat'):
                    self.show_active_chat()
                return

            if self.vault_manager.is_locked() and self.get_active_username() not in ("Default", "Public"):
                if messagebox.askyesno("Exit Serenity", "Serenity is locked. Exit application?", parent=getattr(self, 'root', None)):
                    self.root.destroy()
                else:
                    self.switch_user("Default", skip_lock_prompt=True)

        cancel_btn.config(command=_on_close_modal)
        unlock_win.protocol("WM_DELETE_WINDOW", _on_close_modal)

    def check_gpu_support(self):
        """Final verification of GPU capabilities."""
        try:
            from llama_cpp import llama_supports_gpu_offload
            if not llama_supports_gpu_offload():
                print("Warning: llama-cpp-python installed WITHOUT GPU support.")
                self._log_and_display("GPU Acceleration UNAVAILABLE (CPU-only mode)")
        except Exception as e:
            print(f"GPU Capability Check Failed: {e}")

    def _add_btn(self, parent, text, cmd, side: Literal['left', 'right', 'top', 'bottom'] = tk.LEFT, **kwargs):
        pack_opts = {'fill': kwargs.pop('fill', tk.X), 'expand': kwargs.pop('expand', (side == tk.LEFT)), 'padx': 5, 'pady': 0}
        
        # Selectively extract keys that have Literal constraints in the Button constructor
        btn_relief = kwargs.pop('relief', tk.FLAT)
        btn_anchor = kwargs.pop('anchor', None) # Default to None if not specified
        
        style = {"font": self.fonts["ui_button"], "bg": THEME["button_bg_color"], "fg": THEME["fg_color"]}
        style.update(kwargs)
        
        # Explicitly pass relief and anchor to help the linter
        btn = tk.Button(parent, text=text, command=cmd, relief=btn_relief, **style)
        if btn_anchor:
            btn.config(anchor=btn_anchor)
            
        btn.pack(side=side, **pack_opts)
        return btn

    def _get_effective_context_size(self, tier: Optional[str] = None, level: Optional[int] = None) -> int:
        """Returns session-overridden runtime context size if dynamically scaled, else base config."""
        t = tier or getattr(self, "current_model_tier", None) or "low"
        overrides = getattr(self, "session_context_overrides", None)
        if isinstance(overrides, dict) and t in overrides and overrides[t] > 0:
            return int(overrides[t])
        lvl = level if level is not None else getattr(self, "active_persona_level", 3)
        default_ctx = 2048 if t == "deep_cook" else (8192 if str(t).startswith("vision_") else CONTEXT_SIZE_MAP.get(lvl, 4096))
        return int(self.context_size_config.get(t, default_ctx))

    def _expand_context_config(self, tier, required_ctx, persist=False):
        """
        Dynamically adjusts context window in session runtime (or config.json if persist=True)
        to prevent OOM or truncation on high-res multimodal or large context tasks.
        """
        cur_eff = self._get_effective_context_size(tier)
        if cur_eff >= required_ctx:
            return

        if not hasattr(self, "session_context_overrides") or not isinstance(self.session_context_overrides, dict):
            self.session_context_overrides = {}
        print(f"[CTX AUTO-SCALE] Expanding session context for {tier}: {cur_eff} -> {required_ctx}")
        self.session_context_overrides[tier] = int(required_ctx)
        if getattr(self, "kv_manager", None) is not None:
            self.kv_manager.set_max_context(int(required_ctx))

        if not persist:
            return

        self.context_size_config[tier] = required_ctx
        try:
            config_data = {}
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r') as f: config_data = json.load(f)
            if "context_size_config" not in config_data:
                config_data["context_size_config"] = {}
            config_data["context_size_config"][tier] = required_ctx
            with open(self.config_file, 'w') as f:
                json.dump(config_data, f, indent=4)
            print(f"[CONFIG] Updated {self.config_file} with new context budget.")
        except Exception as e:
            print(f"[CONFIG] Failed to persist expanded context: {e}")

    def _get_loaded_model_n_ctx(self, tier: Optional[str] = None, level: Optional[int] = None) -> int:
        """Returns live loaded model n_ctx() if available, else effective configured context size."""
        mdl = getattr(self, "model", None)
        if mdl is not None:
            try:
                val = mdl.n_ctx() if hasattr(mdl, "n_ctx") and callable(mdl.n_ctx) else int(getattr(mdl, "_n_ctx", 0) or 0)
                if isinstance(val, int) and val > 0:
                    return val
            except Exception:
                pass
        return self._get_effective_context_size(tier, level)

    def _get_model_max_ctx_cap(self) -> int:
        """Queries GGUF training context ceiling via llama_model_n_ctx_train, bounded by KVManager.APP_CTX_CEILING.

        The old hard 262144 (256K) app cap is gone: models with larger trained windows
        (1M-class and beyond) can now scale up to their real n_ctx_train, bounded only by
        the app-level ceiling (highest openly-available window: 10,485,760 tok). When the
        model exposes no training metadata, the app ceiling is the fallback.
        """
        ceiling = int(getattr(KVManager, "APP_CTX_CEILING", 10485760))
        mdl = getattr(self, "model", None)
        if LIBRARIES_LOADED and mdl is not None:
            try:
                inner = getattr(mdl, "model", None)
                if inner is not None and hasattr(lcpp, "llama_model_n_ctx_train"):
                    train_ctx = lcpp.llama_model_n_ctx_train(inner)
                    if isinstance(train_ctx, int) and train_ctx >= 2048:
                        return min(ceiling, train_ctx)
            except Exception:
                pass
        return ceiling

    @staticmethod
    def _get_model_tokenize_fn_for(mdl: Any) -> Optional[Any]:
        """Returns a safe `str -> int` token counter for a loaded Llama model, else None."""
        if mdl is None or not callable(getattr(mdl, "tokenize", None)):
            return None
        try:
            probe = mdl.tokenize(b"ok", add_bos=False)
            if not isinstance(probe, (list, tuple)) or (probe and not isinstance(probe[0], int)):
                return None
        except Exception:
            return None
        try:
            mdl_ref = weakref.ref(mdl)
            def _count_tokens(text: str) -> int:
                if not text:
                    return 0
                m = mdl_ref()
                if m is None:
                    return max(1, len(text) // 4)
                return len(m.tokenize(text.encode("utf-8", errors="replace"), add_bos=False))
            return _count_tokens
        except TypeError:
            def _count_tokens(text: str) -> int:
                if not text:
                    return 0
                return len(mdl.tokenize(text.encode("utf-8", errors="replace"), add_bos=False))
            return _count_tokens

    def _get_model_tokenize_fn(self) -> Optional[Any]:
        return ChatbotApp._get_model_tokenize_fn_for(getattr(self, "model", None))

    @staticmethod
    def _is_ctx_overflow_error(err: Exception) -> Tuple[bool, int, int]:
        """Detects context-window overflow exceptions and extracts (requested_tokens, window_tokens)."""
        err_low = str(err or "").lower()
        is_ctx = any(
            k in err_low
            for k in ("exceed context window", "exceeds n_ctx", "requested tokens", "context window of")
        ) or ("kv_cache" in err_low and any(w in err_low for w in ("exceed", "full", "slot")))
        if not is_ctx:
            return False, 0, 0
        m_req = re.search(r"requested tokens\s*\((\d+)\)", err_low)
        m_win = re.search(r"context window of\s*(\d+)", err_low)
        return True, (int(m_req.group(1)) if m_req else 0), (int(m_win.group(1)) if m_win else 0)

    def _auto_scale_context_as_needed(self, required_tokens: int, tier: Optional[str] = None, level: Optional[int] = None) -> bool:
        """
        Evaluates whether `required_tokens` exceeds the loaded KV cache capacity (`n_ctx`),
        and handles scaling according to `ctx_auto_scale_mode` ('step_up', '2x', 'fit', 'ask', 'off').
        Performs a session-only synchronous model reload with OOM rollback if scaling is approved.
        """
        t = tier or getattr(self, "current_model_tier", None) or "low"
        lvl = int(level if level is not None else getattr(self, "active_persona_level", 3))
        if "diffusion" in (getattr(self, "model_path", "") or "").lower():
            return False

        loaded_ctx = ChatbotApp._get_loaded_model_n_ctx(self, t, lvl)
        if required_tokens <= int(loaded_ctx * 0.9):
            return False

        mode = str(self.config.get("ctx_auto_scale_mode", "step_up") or "step_up").lower().strip()
        if mode in ("off", "manual"):
            warn_msg = f"[CTX OVERFLOW] Prompt (~{required_tokens} tok) > KV window ({loaded_ctx} tok). Auto-Scaling is OFF — pruning/clamping to fit."
            print(warn_msg)
            if hasattr(self, "process_queue") and self.process_queue:
                self.process_queue.put({"status": "diag_log_update", "content": warn_msg})
                self.process_queue.put({"status": "thinking_status", "content": f"⚠ KV Cache Full ({loaded_ctx} ctx) — Clamping to fit"})
            return False

        calc_mode = "step_up" if mode == "ask" else mode
        if calc_mode == "fit":
            headroom_req = int(required_tokens * 1.05)
        elif calc_mode == "2x":
            headroom_req = int(required_tokens * 1.15)
        else:
            headroom_req = max(int(required_tokens * 1.15), required_tokens + (2048 if loaded_ctx >= 16384 else 0))

        max_cap = ChatbotApp._get_model_max_ctx_cap(self)

        # --- Model Limits guard: fail loudly instead of overloading the context ---
        # If the request cannot fit the model's trained window at all, refuse the call
        # with a warning ("biting off more than you can chew") rather than attempting a
        # doomed reload or silently mangling the prompt. Massive searches land here.
        if int(required_tokens) > int(max_cap):
            guard_msg = (
                f"[CTX GUARD] BITING OFF MORE THAN WE CAN CHEW: request needs ~{required_tokens} tok "
                f"but the active model's trained context ceiling is {max_cap} tok. Failing this call with a "
                f"warning instead of silently truncating — narrow the search/prompt or swap to a longer-context model."
            )
            print(guard_msg)
            if hasattr(self, "process_queue") and self.process_queue:
                self.process_queue.put({"status": "diag_log_update", "content": guard_msg})
                self.process_queue.put({"status": "thinking_status", "content": f"⚠ Model ctx ceiling ({max_cap} tok) < needed (~{required_tokens} tok) — call aborted"})
            raise RuntimeError(guard_msg)

        new_ctx = KVManager.compute_scaled_context(loaded_ctx, headroom_req, mode=calc_mode, max_cap=max_cap)
        if new_ctx <= loaded_ctx:
            return False

        # Fits the model window, but leaves no scaling headroom (e.g. gemma-4 @262144 with
        # ~261K needed): proceed to the cap, but warn loudly — any truncation will not be silent.
        if int(new_ctx) < int(headroom_req):
            headroom_msg = (
                f"[CTX GUARD] Model ceiling ({max_cap} tok) leaves no scaling headroom for a ~{required_tokens} tok "
                f"request; {new_ctx} tok is the hard maximum. Prompt will be clamped loudly, not silently."
            )
            print(headroom_msg)
            if hasattr(self, "process_queue") and self.process_queue:
                self.process_queue.put({"status": "diag_log_update", "content": headroom_msg})

        if mode == "ask":
            approved = [False]
            ask_ev = threading.Event()
            def _prompt_user():
                try:
                    ans = messagebox.askyesno(
                        "KV Cache Context Auto-Scale",
                        f"Current prompt & history (~{required_tokens} tokens) exceeds the active KV cache window ({loaded_ctx} tokens).\n\n"
                        f"Scale session context window to {new_ctx} tokens and reload {t.upper()}?",
                        parent=self.root if (getattr(self, "root", None) and self.root.winfo_exists()) else None
                    )
                    approved[0] = bool(ans)
                except Exception:
                    approved[0] = False
                finally:
                    ask_ev.set()

            if getattr(self, "process_queue", None) is not None:
                try:
                    self.process_queue.put({"status": "ui_callback", "fn": _prompt_user})
                    ask_ev.wait(timeout=60.0)
                except Exception:
                    approved[0] = False
            elif getattr(self, "root", None) and hasattr(self.root, "after"):
                try:
                    self.root.after(0, _prompt_user)
                    ask_ev.wait(timeout=60.0)
                except Exception:
                    approved[0] = False
            if not approved[0]:
                decline_msg = f"[CTX AUTO-SCALE] User declined scaling {loaded_ctx} -> {new_ctx}. Clamping prompt to fit {loaded_ctx}."
                print(decline_msg)
                if hasattr(self, "process_queue") and self.process_queue:
                    self.process_queue.put({"status": "diag_log_update", "content": decline_msg})
                return False

        scale_msg = f"[CTX AUTO-SCALE] Mode '{mode.upper()}': Scaling {t.upper()} KV cache {loaded_ctx} -> {new_ctx} tokens (needed ~{required_tokens})..."
        print(scale_msg)
        if hasattr(self, "process_queue") and self.process_queue:
            self.process_queue.put({"status": "diag_log_update", "content": scale_msg})
            self.process_queue.put({"status": "thinking_status", "content": f"Auto-Scaling KV Cache ({loaded_ctx} → {new_ctx})..."})

        overrides = getattr(self, "session_context_overrides", None)
        had_prev = isinstance(overrides, dict) and t in overrides
        prev_val = overrides.get(t) if had_prev else None
        self._expand_context_config(t, new_ctx, persist=False)

        if getattr(self, "model", None) is not None and getattr(self, "model_path", None) and os.path.exists(str(self.model_path)):
            try:
                ChatbotApp._evacuate_model_vram(self)
                reloaded = self._load_model_worker(lvl, t, is_subagent_swap=True)
                if reloaded is not None:
                    self.model = reloaded
                    if getattr(self, "kv_manager", None) is not None:
                        self.kv_manager.set_max_context(new_ctx)
                        self.kv_manager.set_tokenizer(ChatbotApp._get_model_tokenize_fn(self))
                    if hasattr(self, "process_queue") and self.process_queue:
                        self.process_queue.put({"status": "diag_log_update", "content": f"[CTX AUTO-SCALE] Reloaded {t.upper()} with n_ctx={new_ctx}."})
                    return True
                raise RuntimeError(f"Reload at n_ctx={new_ctx} returned None")
            except Exception as sc_err:
                print(f"[CTX AUTO-SCALE ERROR] Dynamic reload at n_ctx={new_ctx} failed ({sc_err}); rolling back to {loaded_ctx}...")
                if isinstance(getattr(self, "session_context_overrides", None), dict):
                    if had_prev:
                        self.session_context_overrides[t] = prev_val
                    else:
                        self.session_context_overrides.pop(t, None)
                if getattr(self, "kv_manager", None) is not None:
                    self.kv_manager.set_max_context(loaded_ctx)
                try:
                    fallback_model = self._load_model_worker(lvl, t, is_subagent_swap=True)
                    if fallback_model is not None:
                        self.model = fallback_model
                        if getattr(self, "kv_manager", None) is not None:
                            self.kv_manager.set_tokenizer(ChatbotApp._get_model_tokenize_fn(self))
                except Exception as rb_err:
                    print(f"[CTX AUTO-SCALE ROLLBACK ERROR] Failed restoring n_ctx={loaded_ctx}: {rb_err}")
                if hasattr(self, "process_queue") and self.process_queue:
                    self.process_queue.put({"status": "diag_log_update", "content": f"[CTX AUTO-SCALE] Reload at n_ctx={new_ctx} failed; restored n_ctx={loaded_ctx} and clamping prompt to fit."})
                return False
        return True

    def _inference_gate(self):
        """Lazily-initialized process-wide inference RLock (serializes all llama_cpp decode)."""
        lock = getattr(self, "_inference_lock", None)
        if lock is None:
            lock = threading.RLock()
            try:
                self._inference_lock = lock
            except Exception:
                pass
        return lock

    def _wrap_inference_stream(self, it):
        """
        Wrap a model stream iterator so `_inference_lock` is held for the FULL lifecycle
        (creation through final chunk, close(), or GC even if never iterated).
        """
        return _LockedInferenceStream(it, _gate_for(self), threading.get_ident())

    def _open_guarded_chat_stream(
        self,
        msgs: List[Dict[str, Any]],
        params: Dict[str, Any],
        tier: Optional[str] = None,
        level: Optional[int] = None,
        reserve_tokens: int = 512,
    ):
        """
        Opens a streaming chat completion after proactively auto-scaling/clamping `msgs` to `n_ctx`
        and eagerly pulling the first chunk so lazy llama_cpp ValueError overflows are caught,
        auto-scaled or clamped, and retried transparently.

        Thread-safety: acquires the process-wide inference lock for the FULL lifecycle of the
        returned stream (held by `_wrap_inference_stream` until exhaustion/close) so two
        workers can never decode on the shared llama_cpp instance concurrently.
        """
        lock = _gate_for(self)
        if not lock.acquire(timeout=600):
            raise RuntimeError(
                "[INFERENCE] Timed out (600s) waiting for the inference lock — a previous generation "
                "may be stuck in native decode. Check Logs/fault_log.txt; restart if persistent."
            )
        try:
            return self._open_guarded_chat_stream_inner(msgs, params, tier=tier, level=level, reserve_tokens=reserve_tokens)
        except BaseException:
            lock.release()
            raise

    def _open_guarded_chat_stream_inner(
        self,
        msgs: List[Dict[str, Any]],
        params: Dict[str, Any],
        tier: Optional[str] = None,
        level: Optional[int] = None,
        reserve_tokens: int = 512,
    ):
        """Inner implementation; caller MUST hold `_inference_lock` (see `_open_guarded_chat_stream`)."""
        import itertools
        t = tier or getattr(self, "current_model_tier", None) or "low"
        lvl = int(level if level is not None else getattr(self, "active_persona_level", 3))
        is_diffusion = "diffusion" in (getattr(self, "model_path", "") or "").lower()
        tok_fn = self._get_model_tokenize_fn()

        if getattr(self, "model", None) is None:
            if getattr(self, "model_path", None) and os.path.exists(str(self.model_path)) and hasattr(self, "model_swap_synchronous"):
                self.model_swap_synchronous(target_level=lvl, target_tier=t)
            if getattr(self, "model", None) is None:
                raise RuntimeError(f"No active model loaded for tier '{t}' (model reload or subagent swap failed; check VRAM/Logs).")

        safe_msgs = msgs
        if not is_diffusion:
            tools_est = 0
            if isinstance(params, dict) and params.get("tools"):
                try:
                    tools_est = KVManager._count_text_tokens(json.dumps(params["tools"], ensure_ascii=False), tok_fn, chars_per_tok=3)
                except Exception:
                    tools_est = 0
            if self.config.get("spill_aged_tool_outputs", True):
                try:
                    from System.budget_limits import spill_aged_tool_outputs as _spill_aged
                    _spill_dir = os.path.join(self.dirs["System"], "Logs", "spool", "aged_tools")
                    msgs, _n_spilled = _spill_aged(msgs, _spill_dir, keep_recent_turns=6, min_chars=2000)
                except Exception:
                    pass
            est_needed = 64 + tools_est + sum(KVManager._estimate_message_tokens(m, tok_fn) for m in msgs) + reserve_tokens
            if self._auto_scale_context_as_needed(est_needed, tier=t, level=lvl):
                tok_fn = self._get_model_tokenize_fn()
            cur_ctx = self._get_loaded_model_n_ctx(t, lvl)
            safe_msgs = KVManager.clamp_messages_to_window(msgs, cur_ctx, reserve_tokens=reserve_tokens + tools_est, tokenize_fn=tok_fn)
            if len(safe_msgs) < len(msgs):
                trunc_msg = (
                    f"[CTX GUARD] Loud truncation: dropped {len(msgs) - len(safe_msgs)} message(s) "
                    f"(~{est_needed} tok estimated) to fit the model window n_ctx={cur_ctx} tok."
                )
                print(trunc_msg)
                if hasattr(self, "process_queue") and self.process_queue:
                    self.process_queue.put({"status": "diag_log_update", "content": trunc_msg})
            try:
                _bt = getattr(self, "budget_tracker", None)
                if _bt is not None and hasattr(_bt, "set_live_prompt_tokens"):
                    if len(safe_msgs) < len(msgs):
                        _p_est = 64 + tools_est + sum(KVManager._estimate_message_tokens(m, tok_fn) for m in safe_msgs)
                    else:
                        _p_est = max(0, int(est_needed) - int(reserve_tokens))
                    _bt.set_live_prompt_tokens(_p_est)
            except Exception:
                pass

        call_params = dict(params or {})
        call_params["stream"] = True

        for attempt in range(3):
            try:
                raw_iter = iter(self.model.create_chat_completion(messages=safe_msgs, **call_params))
                first_chunk = next(raw_iter)
                try:
                    _bt = getattr(self, "budget_tracker", None)
                    _nt = getattr(self.model, "n_tokens", None)
                    if _bt is not None and hasattr(_bt, "set_live_prompt_tokens") and isinstance(_nt, int) and not isinstance(_nt, bool) and _nt > 0:
                        _bt.set_live_prompt_tokens(_nt)
                except Exception:
                    pass
                return self._wrap_inference_stream(itertools.chain([first_chunk], raw_iter)), safe_msgs
            except StopIteration:
                return self._wrap_inference_stream(iter(())), safe_msgs
            except Exception as prefill_err:
                is_ctx, req_tok, win_tok = self._is_ctx_overflow_error(prefill_err)
                if is_ctx and attempt < 2:
                    cur_ctx = win_tok if win_tok > 0 else self._get_loaded_model_n_ctx(t, lvl)
                    target_needed = (req_tok if req_tok > 0 else cur_ctx + 4096) + reserve_tokens
                    self._auto_scale_context_as_needed(target_needed, tier=t, level=lvl)
                    tok_fn = self._get_model_tokenize_fn()
                    cur_ctx = self._get_loaded_model_n_ctx(t, lvl)
                    if req_tok >= cur_ctx and req_tok > 0:
                        safety_scale = max(0.15, min(0.88, ((cur_ctx - reserve_tokens) / req_tok) * 0.90))
                    else:
                        safety_scale = max(0.25, 0.85 * (0.75 ** attempt))
                    safe_msgs = KVManager.clamp_messages_to_window(
                        msgs, cur_ctx, reserve_tokens=reserve_tokens, tokenize_fn=tok_fn, safety_scale=safety_scale
                    )
                    if hasattr(self, "process_queue") and self.process_queue:
                        self.process_queue.put({"status": "diag_log_update", "content": f"[CTX GUARD] Clamped prompt to fit n_ctx={cur_ctx} (attempt {attempt + 1})."})
                    continue
                if getattr(self.model, "draft_model", None) is not None:
                    print(f"[ENGINE] Drafter error ({prefill_err}). Detaching draft model and retrying...")
                    self.model.draft_model = None
                    continue
                if hasattr(self.model, "disable_mtp_decode") and not getattr(self.model, "disable_mtp_decode", False):
                    print(f"[ENGINE] MTP error during init ({prefill_err}). Disabling MTP decode and retrying...")
                    self.model.disable_mtp_decode = True
                    continue
                raise prefill_err

    def _open_guarded_raw_stream(
        self,
        prompt_str: str,
        params: Dict[str, Any],
        tier: Optional[str] = None,
        level: Optional[int] = None,
        reserve_tokens: int = 512,
    ):
        """Context-guarded wrapper for raw string `self.model(prompt, ...)` streaming calls.

        Thread-safety: acquires the process-wide inference lock for the FULL lifecycle of the
        returned stream (same serialization contract as `_open_guarded_chat_stream`).
        """
        lock = _gate_for(self)
        if not lock.acquire(timeout=600):
            raise RuntimeError(
                "[INFERENCE] Timed out (600s) waiting for the inference lock — a previous generation "
                "may be stuck in native decode. Check Logs/fault_log.txt; restart if persistent."
            )
        try:
            return self._open_guarded_raw_stream_inner(prompt_str, params, tier=tier, level=level, reserve_tokens=reserve_tokens)
        except BaseException:
            lock.release()
            raise

    def _open_guarded_raw_stream_inner(
        self,
        prompt_str: str,
        params: Dict[str, Any],
        tier: Optional[str] = None,
        level: Optional[int] = None,
        reserve_tokens: int = 512,
    ):
        """Inner implementation; caller MUST hold `_inference_lock` (see `_open_guarded_raw_stream`)."""
        import itertools
        t = tier or getattr(self, "current_model_tier", None) or "low"
        lvl = int(level if level is not None else getattr(self, "active_persona_level", 3))
        tok_fn = self._get_model_tokenize_fn()

        if getattr(self, "model", None) is None:
            if getattr(self, "model_path", None) and os.path.exists(str(self.model_path)) and hasattr(self, "model_swap_synchronous"):
                self.model_swap_synchronous(target_level=lvl, target_tier=t)
            if getattr(self, "model", None) is None:
                raise RuntimeError(f"No active model loaded for tier '{t}' (model reload or subagent swap failed; check VRAM/Logs).")

        cur_ctx = self._get_loaded_model_n_ctx(t, lvl)
        est_needed = KVManager._count_text_tokens(prompt_str, tok_fn, chars_per_tok=3) + reserve_tokens
        if self._auto_scale_context_as_needed(est_needed, tier=t, level=lvl):
            tok_fn = self._get_model_tokenize_fn()
            cur_ctx = self._get_loaded_model_n_ctx(t, lvl)
        safe_prompt = KVManager.clamp_string_to_window(prompt_str, cur_ctx, reserve_tokens=reserve_tokens, tokenize_fn=tok_fn)
        try:
            _bt = getattr(self, "budget_tracker", None)
            if _bt is not None and hasattr(_bt, "set_live_prompt_tokens"):
                _bt.set_live_prompt_tokens(max(0, int(est_needed) - int(reserve_tokens)))
        except Exception:
            pass

        call_params = {k: v for k, v in dict(params or {}).items() if k not in ("chat_template_kwargs", "tools", "tool_choice")}
        call_params["stream"] = True

        for attempt in range(3):
            try:
                raw_iter = iter(self.model(safe_prompt, echo=False, **call_params))
                first_chunk = next(raw_iter)
                try:
                    _bt = getattr(self, "budget_tracker", None)
                    _nt = getattr(self.model, "n_tokens", None)
                    if _bt is not None and hasattr(_bt, "set_live_prompt_tokens") and isinstance(_nt, int) and not isinstance(_nt, bool) and _nt > 0:
                        _bt.set_live_prompt_tokens(_nt)
                except Exception:
                    pass
                return self._wrap_inference_stream(itertools.chain([first_chunk], raw_iter)), safe_prompt
            except StopIteration:
                return self._wrap_inference_stream(iter(())), safe_prompt
            except Exception as prefill_err:
                is_ctx, req_tok, win_tok = self._is_ctx_overflow_error(prefill_err)
                if is_ctx and attempt < 2:
                    cur_ctx = win_tok if win_tok > 0 else self._get_loaded_model_n_ctx(t, lvl)
                    self._auto_scale_context_as_needed((req_tok or cur_ctx + 4096) + reserve_tokens, tier=t, level=lvl)
                    tok_fn = self._get_model_tokenize_fn()
                    cur_ctx = self._get_loaded_model_n_ctx(t, lvl)
                    safety_scale = max(0.15, min(0.88, ((cur_ctx - reserve_tokens) / max(1, req_tok)) * 0.90)) if req_tok >= cur_ctx else max(0.25, 0.85 * (0.75 ** attempt))
                    safe_prompt = KVManager.clamp_string_to_window(
                        prompt_str, cur_ctx, reserve_tokens=reserve_tokens, tokenize_fn=tok_fn, safety_scale=safety_scale
                    )
                    continue
                raise prefill_err

    def _setup_llama_log_capture(self):
        """Intercepts C++ backend logs and routes specific diagnostics to the UI."""
        if not LIBRARIES_LOADED: return
        
        def _llama_log_callback(level, message, user_data):
            try:
                if not message: return
                msg_str = message.decode('utf-8', errors='ignore').strip()
                
                # --- DIAG LIST (🔍) ---
                diag_identifiers = [
                    "llama_perf_context_print:",
                    "CPU KV buffer size",
                    "CUDA0 KV buffer size",
                    "llama_kv_cache: size",
                    "llama_kv_cache_iswa:",
                    "load_tensors: offload",
                    "load_tensors:   CPU",
                    "load_tensors:        CUDA",
                    "general.name",
                    "print_info: file type",
                    "print_info: file size",
                    "llama_model_loader: - type"
                ]

                now_ts = time.time()
                low_msg = msg_str.lower()
                is_ct_line = ("chat_template" in low_msg or "chat template" in low_msg)
                if is_ct_line:
                    self._llama_in_ct_dump = True
                    self._llama_ct_last_ts = now_ts
                elif getattr(self, "_llama_in_ct_dump", False) and (now_ts - getattr(self, "_llama_ct_last_ts", 0.0)) < 2.0:
                    if any(tok in msg_str for tok in ("{%", "%}", "{{", "}}", "add_generation_prompt", "bos_token", "eos_token", "messages")) or msg_str.startswith((" ", "\t")):
                        is_ct_line = True
                        self._llama_ct_last_ts = now_ts
                    else:
                        self._llama_in_ct_dump = False
                if is_ct_line:
                    self.process_queue.put({"status": "error_log_update", "content": msg_str, "is_chat_template": True})
                    return

                if any(p in msg_str for p in diag_identifiers):
                    self.process_queue.put({"status": "diag_log_update", "content": f"[C++] {msg_str}"})
                    return

                # --- ERROR & CRITICAL DIAG ONLY (⚠) ---
                if any(kw in msg_str.lower() for kw in ["error", "failed", "exception", "cuda error"]):
                    self.process_queue.put({"status": "error_log_update", "content": f"\n[INTERNAL ERROR] {msg_str}\n"})
            except: pass

        try:
            import ctypes
            cb_type = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p)
            c_callback = cb_type(_llama_log_callback)
            # The backend is imported lazily, so it may be unavailable here.
            log_set = getattr(llama_cpp, "llama_log_set", None)
            if callable(log_set):
                log_set(c_callback, ctypes.c_void_p(0))
                self._llama_log_cb_ref = c_callback # Prevent Garbage Collection
        except Exception as e:
            print(f"Failed to hook llama_cpp logger: {e}", file=sys.stderr)

    def setup_ui(self):
        if self.root is None: return
        self.root.config(bg=THEME["bg_color"])
        self.paned = tk.PanedWindow(self.root, orient=tk.HORIZONTAL, bg=THEME["bg_color"], 
                                   sashwidth=4, sashrelief=tk.FLAT, borderwidth=0)
        self.paned.pack(fill=tk.BOTH, expand=True)

        left = tk.Frame(self.paned, bg=THEME["bg_color"])
        self.paned.add(left, stretch="always")
        
        left.grid_rowconfigure(0, weight=0) # Dedicated 3-line Loading Bar / Status space
        left.grid_rowconfigure(1, weight=0) # Top Action Buttons (Settings - Clear)
        left.grid_rowconfigure(2, weight=1) # Chat History preference
        left.grid_rowconfigure(3, weight=0) # Prompt box
        left.grid_rowconfigure(4, weight=0) # Persona Controls
        left.grid_rowconfigure(5, weight=0) # Description box stable
        left.grid_columnconfigure(0, weight=1)

        # --- 0. DEDICATED LOADING BAR / STATUS DISPLAY (Above Settings - Clear Buttons) ---
        s_frame = tk.Frame(left, bg=THEME["bg_color"])
        self.status_frame = s_frame
        s_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=(6, 2))
        self.thinking_display = ThinkingDisplay(s_frame, app=self)

        # --- 1. TOP BUTTONS (Settings - Clear) ---
        top = tk.Frame(left, bg=THEME["bg_color"])
        self.top_bar_frame = top
        top.grid(row=1, column=0, sticky="ew", padx=10, pady=(2, 6))
        
        btn_set = self._add_btn(top, "Settings", self.open_settings_window)
        self.load_model_button = btn_set
        ToolTip(btn_set, "Open Model Settings & Hardware Configuration.", app=self)
        
        btn_act = self._add_btn(top, "Begin!", self.model_swap)
        self.action_button = btn_act
        ToolTip(btn_act, "Load selected model tier or swap active model.", app=self)
        
        # Multimodal Prep Buttons
        btn_vid = self._add_btn(top, "[🎥] Video", self.initiate_video_multimodal)
        self.btn_video = btn_vid
        ToolTip(btn_vid, "Initiate video multimodal frame analysis.", app=self)
        
        # Quick Settings Button (2-row label; configurable in Settings > Additional)
        btn_sizes = self._add_btn(top, "Quick\nSettings", self.toggle_sizes_popup)
        self.btn_sizes = btn_sizes
        ToolTip(btn_sizes, "Open Quick Settings (Reasoning, Length, KV Cache, Headroom, DMN/Research — configurable in Settings > Additional).", app=self)
        
        btn_clr = self._add_btn(top, "Clear", self._reset_multimodal_ui)
        self.btn_clear_queue = btn_clr
        ToolTip(btn_clr, "Clear active attachments and media queue.", app=self)

        # --- 2. CHAT FRAME ---
        chat_frame = tk.Frame(left, bg=THEME["bg_color"])
        chat_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=5)

        # --- TAB CONTROLS ---
        tab_frame = tk.Frame(chat_frame, bg=THEME["bg_color"])
        self.tab_bar_frame = tab_frame
        tab_frame.pack(side=tk.TOP, fill=tk.X, pady=(0, 2))

        btn_tab_act = tk.Button(tab_frame, text="Active Chat", command=self.show_active_chat, 
                                bg=THEME["button_active_color"], fg=THEME["fg_color"], font=self.fonts["ui_button"], relief=tk.FLAT)
        self.btn_active = btn_tab_act
        btn_tab_act.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_tab_act, "Switch to live conversation stream.", app=self)

        btn_tab_hist = tk.Button(tab_frame, text="History Archive", command=self.show_history, 
                                 bg=THEME["button_bg_color"], fg="#aaaaaa", font=self.fonts["ui_button"], relief=tk.FLAT)
        self.btn_history = btn_tab_hist
        btn_tab_hist.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_tab_hist, "Search and review archived conversation histories.", app=self)

        btn_p2p_mail = tk.Button(
            tab_frame,
            text="📬 Mail",
            command=self._open_p2p_hub,
            bg=THEME["button_bg_color"],
            fg="#00FF7F",
            activebackground=THEME["button_active_color"],
            activeforeground="#00FF7F",
            font=self.fonts["ui_button"],
            relief=tk.FLAT,
            cursor="hand2",
            padx=6,
        )
        self.p2p_mail_btn = btn_p2p_mail
        btn_p2p_mail.pack(side=tk.RIGHT, padx=5)
        ToolTip(btn_p2p_mail, "Open Inter-Serenity P2P Mailbox, Contacts & Messaging Settings.", app=self)
        self._refresh_p2p_mail_badge()

        lbl_status = tk.Label(tab_frame, text="System: Idle", bg=THEME["bg_color"], 
                                          fg=THEME["electric_blue"], font=self.fonts["italic"], cursor="hand2")
        self.system_status_label = lbl_status
        lbl_status.pack(side=tk.RIGHT, padx=(0, 6))
        lbl_status.bind("<Button-1>", self._on_status_label_click)
        ToolTip(lbl_status, "Core Data & System Stats. Click to select active level model & template.", app=self)

        # --- TEXT WIDGETS ---
        # 1. Floating Pinned Prompt (Hidden on startup)
        txt_prompt = tk.Text(chat_frame, height=3, font=self.fonts["italic"], wrap=tk.WORD,
                             bg=THEME["trim_color"], fg="#87CEFA", relief=tk.FLAT, 
                             highlightthickness=0, padx=10, pady=5)
        self.prompt_display = txt_prompt

        # 2. User-Provided Timeline Progress (Apex Dark Theme)
        self.timeline_frame = tk.Frame(chat_frame, bg="#1e1e1e")
        self.progress_label = tk.Label(self.timeline_frame, text="TIMELINE: 0%", bg="#1e1e1e", fg="#00ffcc", font=self.fonts["stats"])
        ToolTip(self.progress_label, "Real-time timeline token generation progress.", app=self)
        self.progress_label.pack(side="top", anchor="w")
        
        self.style = ttk.Style()
        self.style.theme_use('default')
        self.style.configure("Apex.Horizontal.TProgressbar", thickness=10, troughcolor='#2d2d2d', background='#00ffcc')

        self.timeline_bar = ttk.Progressbar(
            self.timeline_frame, 
            orient="horizontal", 
            length=100, 
            mode="determinate", 
            style="Apex.Horizontal.TProgressbar"
        )
        self.timeline_bar.pack(fill="x", expand=True)
        self.timeline_frame.pack_forget() # Hide initially
        
        # 3. Main Chat Output (Manual Freescroll)
        txt_chat = scrolledtext.ScrolledText(chat_frame, font=self.fonts["main"], wrap=tk.WORD,
                                             bg=THEME["widget_bg_color"], fg=THEME["fg_color"], 
                                             relief=tk.FLAT, highlightthickness=0)
        self.chat_history = txt_chat
        self._user_scrolled_up = False

        def _on_mousewheel(event):
            try:
                # delta > 0 is scroll up on Windows
                if getattr(event, 'delta', 0) > 0:
                    self._user_scrolled_up = True
                else:
                    self.root.after(15, self._check_user_scroll)
                delta = int(-1 * (event.delta / 120)) if hasattr(event, 'delta') and event.delta else 0
                if delta:
                    txt_chat.yview_scroll(delta, "units")
            except Exception: pass
            return "break"

        def _on_wheel_up(event):
            try:
                self._user_scrolled_up = True
                txt_chat.yview_scroll(-1, "units")
            except Exception: pass
            return "break"

        def _on_wheel_down(event):
            try:
                txt_chat.yview_scroll(1, "units")
                self.root.after(15, self._check_user_scroll)
            except Exception: pass
            return "break"

        txt_chat.bind("<MouseWheel>", _on_mousewheel)
        txt_chat.bind("<Button-4>", _on_wheel_up)
        txt_chat.bind("<Button-5>", _on_wheel_down)

        if hasattr(txt_chat, "vbar"):
            txt_chat.vbar.bind("<MouseWheel>", _on_mousewheel)
            txt_chat.vbar.bind("<Button-4>", _on_wheel_up)
            txt_chat.vbar.bind("<Button-5>", _on_wheel_down)
            txt_chat.vbar.bind("<Button-1>", lambda e: self.root.after(15, self._check_user_scroll), add="+")
            txt_chat.vbar.bind("<B1-Motion>", lambda e: self.root.after(15, self._check_user_scroll), add="+")
            txt_chat.vbar.bind("<ButtonRelease-1>", lambda e: self.root.after(15, self._check_user_scroll), add="+")

        txt_chat.bind("<Prior>", lambda e: self.root.after(10, self._check_user_scroll), add="+")
        txt_chat.bind("<Next>", lambda e: self.root.after(10, self._check_user_scroll), add="+")
        txt_chat.bind("<Up>", lambda e: self.root.after(10, self._check_user_scroll), add="+")
        txt_chat.bind("<Down>", lambda e: self.root.after(10, self._check_user_scroll), add="+")
        txt_chat.bind("<Home>", lambda e: self.root.after(10, self._check_user_scroll), add="+")
        txt_chat.bind("<End>", lambda e: self.root.after(10, self._check_user_scroll), add="+")
        txt_chat.bind("<B1-Motion>", lambda e: self.root.after(15, self._check_user_scroll), add="+")
        txt_chat.pack(side=tk.TOP, fill="both", expand=True, padx=2, pady=2)
        
        # Configure Markdown tags
        txt_chat.tag_config("user_lead", font=self.fonts["bold"], foreground="#87CEFA")
        txt_chat.tag_config("user", font=self.fonts["italic"], foreground="#007acc") # Electric Blue
        txt_chat.tag_config("ai_lead", font=self.fonts["bold"], foreground="#FFD700")
        txt_chat.tag_config("md_bold", font=self.fonts["md_bold"])
        txt_chat.tag_config("md_italic", font=self.fonts["md_italic"])
        txt_chat.tag_config("md_bold_italic", font=self.fonts["md_bold_italic"])
        txt_chat.tag_config("md_thought", font=self.fonts["md_thought"], foreground="#808080", lmargin1=25, lmargin2=40)
        txt_chat.tag_config("md_list", lmargin1=25, lmargin2=40)
        txt_chat.tag_config("md_math_inline", font=self.fonts["md_math_inline"], foreground="#E5C07B")
        txt_chat.tag_config("md_math_block", font=self.fonts["md_math_block"], foreground="#E5C07B", lmargin1=40, lmargin2=40)
        txt_chat.tag_config("md_table", font=self.fonts["md_table"], foreground="#A7C080", lmargin1=15, lmargin2=15)
        txt_chat.tag_config("md_code", font=self.fonts["md_code"], foreground="#E06C75", background="#1e1e1e", lmargin1=15, lmargin2=15)
        txt_chat.tag_config("md_header", font=self.fonts["md_header_2"], foreground="#00ffcc")
        txt_chat.tag_config("md_header_1", font=self.fonts["md_header_1"], foreground="#00ffcc")
        txt_chat.tag_config("md_header_2", font=self.fonts["md_header_2"], foreground="#00ffcc")
        txt_chat.tag_config("md_header_3", font=self.fonts["md_header_3"], foreground="#80ffe5")
        txt_chat.tag_config("md_quote", font=self.fonts["md_quote"], foreground="#98c379", lmargin1=20, lmargin2=30)
        txt_chat.tag_config("md_strike", font=self.fonts["md_strike"], foreground="#7f848e")
        txt_chat.tag_config("md_hidden", elide=True)

        # 3. History Archive (Hidden by default)
        self.history_menu_frame = tk.Frame(chat_frame, bg=THEME["bg_color"])
        
        txt_past = scrolledtext.ScrolledText(chat_frame, font=self.fonts["main"], wrap=tk.WORD, 
                                             bg=THEME["widget_bg_color"], fg="#aaaaaa", relief=tk.FLAT)
        self.past_history_view = txt_past

        def _on_past_wheel(event):
            try:
                delta = int(-1 * (event.delta / 120)) if hasattr(event, 'delta') and event.delta else 0
                if delta:
                    txt_past.yview_scroll(delta, "units")
            except Exception: pass
            return "break"

        txt_past.bind("<MouseWheel>", _on_past_wheel)
        txt_past.bind("<Button-4>", lambda e: (txt_past.yview_scroll(-1, "units"), "break")[1])
        txt_past.bind("<Button-5>", lambda e: (txt_past.yview_scroll(1, "units"), "break")[1])
        txt_past.tag_config("user_lead", font=self.fonts["bold"], foreground="#87CEFA")
        txt_past.tag_config("user", font=self.fonts["italic"], foreground="#007acc") # Electric Blue
        txt_past.tag_config("ai_lead", font=self.fonts["bold"], foreground="#FFD700")
        txt_past.tag_config("md_bold", font=self.fonts["md_bold"])
        txt_past.tag_config("md_italic", font=self.fonts["md_italic"])
        txt_past.tag_config("md_bold_italic", font=self.fonts["md_bold_italic"])
        txt_past.tag_config("md_thought", font=self.fonts["md_thought"], foreground="#808080", lmargin1=25, lmargin2=40)
        txt_past.tag_config("md_list", lmargin1=25, lmargin2=40)
        txt_past.tag_config("md_math_inline", font=self.fonts["md_math_inline"], foreground="#E5C07B")
        txt_past.tag_config("md_math_block", font=self.fonts["md_math_block"], foreground="#E5C07B", lmargin1=40, lmargin2=40)
        txt_past.tag_config("md_table", font=self.fonts["md_table"], foreground="#A7C080", lmargin1=15, lmargin2=15)
        txt_past.tag_config("md_code", font=self.fonts["md_code"], foreground="#E06C75", background="#1e1e1e", lmargin1=15, lmargin2=15)
        txt_past.tag_config("md_header", font=self.fonts["md_header_2"], foreground="#00ffcc")
        txt_past.tag_config("md_header_1", font=self.fonts["md_header_1"], foreground="#00ffcc")
        txt_past.tag_config("md_header_2", font=self.fonts["md_header_2"], foreground="#00ffcc")
        txt_past.tag_config("md_header_3", font=self.fonts["md_header_3"], foreground="#80ffe5")
        txt_past.tag_config("md_quote", font=self.fonts["md_quote"], foreground="#98c379", lmargin1=20, lmargin2=30)
        txt_past.tag_config("md_strike", font=self.fonts["md_strike"], foreground="#7f848e")
        txt_past.tag_config("md_hidden", elide=True)

        # 4. Collapsible Bottom Terminal Drawer (Under Chat)
        self._terminal_expanded = False
        self._orig_chat_height = int(txt_chat.cget("height") or 24)
        self.terminal_drawer_frame = tk.Frame(chat_frame, bg=THEME["bg_color"], bd=1, relief=tk.SOLID)
        self.apply_terminal_drawer_visibility()

        self.terminal_header_bar = tk.Frame(self.terminal_drawer_frame, bg=THEME["widget_bg_color"])
        self.terminal_header_bar.pack(side=tk.TOP, fill=tk.X)
        self.terminal_toggle_btn = tk.Button(
            self.terminal_header_bar,
            text=">_ Terminal ▲",
            command=self.toggle_terminal_drawer,
            bg=THEME["button_bg_color"],
            fg=THEME["electric_blue"],
            relief=tk.FLAT,
            font=self.fonts["ui_small"],
            cursor="hand2",
            padx=6,
            pady=1,
        )
        self.terminal_toggle_btn.pack(side=tk.LEFT, padx=4, pady=2)
        ToolTip(self.terminal_toggle_btn, "Expand/collapse integrated terminal drawer.", app=self)

        self.terminal_cwd_lbl = tk.Label(
            self.terminal_header_bar,
            text=os.path.basename(self.script_dir),
            bg=THEME["widget_bg_color"],
            fg="#888888",
            font=self.fonts["stats"],
        )
        self.terminal_cwd_lbl.pack(side=tk.LEFT, padx=6)

        self.terminal_clear_btn = tk.Button(
            self.terminal_header_bar,
            text="Clear",
            command=lambda: self._clear_terminal_output(),
            bg=THEME["button_bg_color"],
            fg=THEME["fg_color"],
            relief=tk.FLAT,
            font=self.fonts["ui_small"],
            cursor="hand2",
            padx=5,
            pady=1,
        )
        self.terminal_clear_btn.pack(side=tk.RIGHT, padx=4, pady=2)

        self._terminal_cwd = self.script_dir
        self._terminal_cmd_history = []
        self._terminal_hist_idx = 0
        self.terminal_body_frame = tk.Frame(self.terminal_drawer_frame, bg="#0c0c0f")

        term_in_row = tk.Frame(self.terminal_body_frame, bg="#141418")
        term_in_row.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=(0, 2))
        tk.Label(term_in_row, text="PS>", bg="#141418", fg="#00ffcc", font=self.fonts["stats_bold"]).pack(side=tk.LEFT, padx=(4, 4))
        self.terminal_entry = tk.Entry(
            term_in_row,
            bg="#1a1a22",
            fg="#ffffff",
            insertbackground="#00ffcc",
            relief=tk.FLAT,
            font=self.fonts["log"],
        )
        self.terminal_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4), pady=2)
        self.terminal_entry.bind("<Return>", lambda e: self._submit_terminal_entry())
        self.terminal_entry.bind("<Up>", lambda e: self._terminal_history_nav(-1))
        self.terminal_entry.bind("<Down>", lambda e: self._terminal_history_nav(1))
        tk.Button(
            term_in_row,
            text="Run",
            command=self._submit_terminal_entry,
            bg=THEME["button_active_color"],
            fg="#00ffcc",
            relief=tk.FLAT,
            font=self.fonts["ui_small"],
            cursor="hand2",
            padx=8,
        ).pack(side=tk.RIGHT, padx=2, pady=2)

        self.terminal_output = scrolledtext.ScrolledText(
            self.terminal_body_frame,
            font=self.fonts["log"],
            bg="#0c0c0f",
            fg="#00ffcc",
            insertbackground="#00ffcc",
            relief=tk.FLAT,
            state="disabled",
            height=12,
        )
        self.terminal_output.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=2, pady=2)
        self._buffer_terminal_log(f"PS {self._terminal_cwd}> (ready)")

        # --- 3. INPUT FRAME (Themed Border) ---
        input_frame = tk.Frame(left, bg=THEME["trim_color"], highlightthickness=1, 
                               highlightbackground=THEME["trim_color"], highlightcolor=THEME["electric_blue"])
        self.input_control_frame = input_frame
        input_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=5)
        
        # Attachment Bar (New)
        self.attachment_frame = tk.Frame(input_frame, bg=THEME["trim_color"])
        self.attachment_frame.pack(side=tk.TOP, fill=tk.X, padx=2, pady=(2,0))
        
        txt_user = tk.Text(input_frame, height=3, font=self.fonts["main"], wrap=tk.WORD,
                           undo=True, maxundo=50,
                           bg=THEME["widget_bg_color"], fg=THEME["fg_color"], 
                           insertbackground=THEME.get("electric_blue", THEME["fg_color"]),
                           highlightthickness=1, highlightbackground=THEME["trim_color"], 
                           highlightcolor=THEME["electric_blue"], relief=tk.FLAT)
        self.user_input = txt_user
        txt_user.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        txt_user.bind("<KeyPress>", self._handle_input_key)
        txt_user.bind("<Alt-Up>", lambda e: self._restore_last_prompt())
        txt_user.bind("<Alt-Down>", lambda e: self._restore_prompt_draft())
        txt_user.bind("<Control-Up>", lambda e: self._restore_last_prompt(only_if_empty=True))
        self._slash_popup = SlashSkillPopup(txt_user, scope="main")
        ToolTip(txt_user, "Enter prompt or '/' for skills. Press Enter to send, Shift+Enter for newline, Alt+Up to restore (Alt+Down/Ctrl+Z to undo).", app=self)

        # --- 4. PERSONA CONTROLS (Single Slider Fix) ---
        p_frame = tk.Frame(left, bg=THEME["bg_color"])
        self.persona_control_frame = p_frame
        p_frame.grid(row=4, column=0, sticky="ew", padx=10, pady=5)
        self._setup_persona_controls(p_frame)
        
        # --- 5. PERSONA DESCRIPTION (UI Fix for Cutoff) ---
        d_cont = tk.Frame(left, bg=THEME["bg_color"])
        self.desc_container = d_cont
        d_cont.grid(row=5, column=0, sticky="ew", padx=10, pady=2)
        
        lbl_desc = tk.Label(d_cont, text="", font=self.fonts["small"], 
                                          bg=THEME["bg_color"], fg=THEME["electric_blue"],
                                          anchor="center", wraplength=500)
        self.persona_desc_label = lbl_desc
        lbl_desc.pack(fill=tk.BOTH, expand=True)
        ToolTip(lbl_desc, "Cognitive and stylistic description of the selected persona tier.", app=self)

        def _on_left_resize(event):
            # Dynamic wraplength: 90% of the left frame width
            if hasattr(self, 'persona_desc_label') and self.persona_desc_label:
                new_width = event.width - 40
                if new_width > 50:
                    self.persona_desc_label.config(wraplength=new_width)
            # Dynamic slider length auto-scaling (4K & DPI aware)
            if hasattr(self, 'depth_slider') and self.depth_slider:
                scale_ratio = max(getattr(self, 'scale_factor', 1.0), getattr(self, '_window_scale_factor', 1.0))
                if scale_ratio <= 0.1:
                    scale_ratio = 1.0
                dynamic_len = max(90, min(360, int(event.width * 0.26 * scale_ratio)))
                scaled_w = max(15, int(15 * scale_ratio))
                scaled_th = max(28, int(30 * scale_ratio))
                try: 
                    self.depth_slider.config(length=dynamic_len, width=scaled_w, sliderlength=scaled_th)
                except Exception: pass
        
        self._on_left_resize = _on_left_resize
        left.bind("<Configure>", _on_left_resize)

        # Window-responsive font scaling: fonts grow with window size
        self._window_scale_factor = 1.0
        self._root_resize_job = None
        self.root.bind("<Configure>", self._on_root_configure)

        # --- FOOTER BUTTONS ---
        left.grid_rowconfigure(6, weight=0)
        ctrl_frame = tk.Frame(left, bg=THEME["bg_color"])
        self.footer_control_frame = ctrl_frame
        ctrl_frame.grid(row=6, column=0, sticky="ew", padx=10, pady=5)
        
        self.lock_button = None

        self.rgb_button = self._add_btn(ctrl_frame, "[🌈]\nRGB", self.open_rgb_panel, side=tk.LEFT, width=10)
        ToolTip(self.rgb_button, "Open RGB ambient lighting controls.", app=self)
        if not self.config.get("show_rgb_button", True) or not self._is_rgb_supported():
            self.rgb_button.pack_forget()
        
        btn_send = self._add_btn(ctrl_frame, "Send", self.send_message, side=tk.RIGHT)
        self.send_button = btn_send
        ToolTip(btn_send, "Send prompt to active model.", app=self)
        
        btn_deep = self._add_btn(ctrl_frame, "Deep\nCook", self.toggle_deep_cook_mode, side=tk.RIGHT)
        self.deep_thought_button = btn_deep
        ToolTip(btn_deep, "Toggle Deep Cook multi-cycle recursive synthesis.", app=self)
        
        btn_halt = self._add_btn(ctrl_frame, "Halt", self.halt_process, side=tk.RIGHT)
        self.hurry_button = btn_halt
        ToolTip(btn_halt, "Halt active token generation.", app=self)

        # Ghost Mode, History Usage, and History AutoSave UI Toggles (Dual-Line for Compact Fitting)
        self.ghost_button = self._add_btn(ctrl_frame, self._get_ghost_mode_label(), self.toggle_ghost_mode, side=tk.RIGHT, font=self.fonts["ui_button"], fg=self._get_ghost_mode_color())
        ToolTip(self.ghost_button, "Toggle Ghost Mode (disables chat history logging to disk).", app=self)
        self.history_usage_button = self._add_btn(ctrl_frame, self._get_history_usage_label(), self.toggle_history_usage, side=tk.RIGHT, font=self.fonts["ui_button"], fg=self._get_history_usage_color())
        ToolTip(self.history_usage_button, "Toggle TurboVec long-term history recall.", app=self)
        self.history_autosave_button = self._add_btn(ctrl_frame, self._get_history_autosave_label(), self.toggle_history_autosave, side=tk.RIGHT, font=self.fonts["ui_button"], fg=self._get_history_autosave_color())
        ToolTip(self.history_autosave_button, "Toggle History AutoSave mode (End / Close / Manual).", app=self)

        # Bottom-Left Media Generation Button (Image / GIF / Video) next to History Selector
        self.media_gen_button = self._add_btn(ctrl_frame, self._get_media_gen_label(), self.toggle_media_gen_mode, side=tk.RIGHT, font=self.fonts["ui_button"], fg=self._get_media_gen_color())
        self.btn_image = self.media_gen_button
        self.media_gen_button.bind("<Button-3>", self.open_media_gen_popup)
        self.media_gen_button.bind("<Shift-Button-1>", self.open_media_gen_popup)
        ToolTip(self.media_gen_button, "Cycle Media Generation mode (Off / Image / GIF / Video). Right-click or Shift+Click to open Synthesis Studio & generate immediately.", app=self)

        # Right Panel (Avatar & Stats)
        canvas_r = tk.Canvas(self.paned, bg=THEME["bg_color"], highlightthickness=0)
        self.right_panel = canvas_r
        self.paned.add(canvas_r, stretch="always")
        
        self.avatar_image_item = canvas_r.create_image(0,0, anchor="center")
        self.avatar_text_item = canvas_r.create_text(0,0, anchor="center", font=self.fonts["large"], fill=THEME["electric_blue"])
        
        self._setup_logs_and_stats()
        if self.log_container is not None:
            from typing import cast
            self.log_window_item = canvas_r.create_window(0, 0, window=cast(tk.Widget, self.log_container), anchor="center")

        canvas_r.bind("<Configure>", lambda *args: self._position_canvas_elements())
        
        # Bind sash movement & release events for automatic mid resize persistence
        self.paned.bind("<ButtonRelease-1>", self._on_sash_released, add="+")
        self.root.bind_all("<ButtonRelease-1>", self._on_sash_released, add="+")

        # Restore Sash Position
        saved_sash = self.config.get('sash_pos', -1)
        if isinstance(saved_sash, (int, float)) and saved_sash > 50:
            self.root.after(150, lambda: self._apply_sash_pos(int(saved_sash)))
        else:
            # Default split (3:2 approx)
            self.root.after(150, lambda: self._apply_sash_pos(int(self.root.winfo_width() * 0.6) if self.root.winfo_width() > 200 else 800))
            
        self.root.after(250, lambda *args: self._position_canvas_elements())

    def _get_current_sash_pos(self):
        try:
            if hasattr(self, 'paned') and self.paned:
                coord = self.paned.sash_coord(0)
                if coord and coord[0] > 50:
                    return coord[0]
        except Exception:
            pass
        return self.config.get('sash_pos', -1) if hasattr(self, 'config') and self.config else -1

    def _apply_sash_pos(self, pos, retries=12):
        try:
            if hasattr(self, 'paned') and self.paned:
                max_w = self.paned.winfo_width()
                if max_w <= 200:
                    if retries > 0:
                        self.root.after(50, lambda: self._apply_sash_pos(pos, retries - 1))
                    return
                target_x = max(100, min(max_w - 100, pos))
                self.paned.sash_place(0, target_x, 0)
                self.config['sash_pos'] = target_x
                self._position_canvas_elements()
        except Exception:
            pass

    def _on_sash_released(self, event=None):
        def _deferred_check():
            try:
                pos = self._get_current_sash_pos()
                if pos and pos > 50 and pos != self.config.get('sash_pos'):
                    self.config['sash_pos'] = pos
                    self.save_config()
                    self._position_canvas_elements()
            except Exception:
                pass
        if hasattr(self, 'root') and self.root:
            self.root.after(50, _deferred_check)

    def _open_p2p_hub(self):
        """Opens the unified Inter-Serenity P2P Mailbox, Contacts & Messaging Settings dialog."""
        try:
            from System.serenity_p2p_ui_wiring import open_p2p_hub_dialog
            open_p2p_hub_dialog(self.root, self, initial_tab="mailbox", on_close=self._refresh_p2p_mail_badge)
        except Exception as e:
            print(f"[P2P] Hub dialog error: {e}")

    def _refresh_p2p_mail_badge(self):
        """Updates the main UI Mail button text/color with unread inbox + quarantine count."""
        btn = getattr(self, "p2p_mail_btn", None)
        if btn is None:
            return
        try:
            if not btn.winfo_exists():
                return
        except Exception:
            return
        count = 0
        try:
            from System.serenity_p2p_ui_wiring import _get_courier
            courier = _get_courier(self)
            with courier.mailbox._get_connection() as conn:
                unread = conn.execute("SELECT COUNT(*) FROM mailbox_messages WHERE folder='inbox' AND is_read=0").fetchone()[0]
                quar = conn.execute("SELECT COUNT(*) FROM quarantine_sandbox WHERE status='quarantined'").fetchone()[0]
                count = int(unread) + int(quar)
        except Exception:
            count = 0
        label = f"📬 Mail ({count})" if count > 0 else "📬 Mail"
        fg_col = "#ffcc00" if count > 0 else "#00FF7F"
        try:
            btn.config(text=label, fg=fg_col)
        except Exception:
            pass

    def _update_hw_indicator(self):
        """Updates the Hardware Mode indicator based on CPU specs and offline status."""
        info = HardwareProfile.get_cpu_info()
        physical = info["physical"] or 0
        is_off = is_offline_mode() or bool(self.config.get("offline_mode", False))
        is_true_auto = is_off and bool(self.config.get("true_autonomy_enabled", False))
        off_tag = " [OFFLINE | AUTO]" if is_true_auto else (" [OFFLINE]" if is_off else "")
        
        # Threshold: i7 usually has > 8 physical cores (or 12+ logical)
        if self.hw_mode_label is not None:
            if physical >= 8:
                self.hw_mode_label.config(text=f"[APEX]{off_tag}", fg="#ffaa00" if is_off else "#00FF7F")
            else:
                self.hw_mode_label.config(text=f"[LEGACY]{off_tag}", fg="#ffaa00" if is_off else "#FFD700")

    def _setup_persona_controls(self, p_frame):
        """Sets up the persona selection buttons and slider in the given frame."""
        lbl_p = tk.Label(p_frame, text="Persona:", font=self.fonts["small"], 
                                     bg=THEME["bg_color"], fg=THEME["electric_blue"])
        self.persona_label = lbl_p
        lbl_p.pack(side=tk.LEFT)
        lbl_p.bind("<Button-1>", self._on_persona_label_click)
        ToolTip(lbl_p, "Persona Depth Selection (Levels 1 to 6/7).", app=self)

        # Extended to Level 6 dynamically
        scale_d = tk.Scale(p_frame, from_=1, to=self.max_persona_level, orient=tk.HORIZONTAL, length=110, 
                                    bg=THEME["bg_color"], fg=THEME["fg_color"], relief=tk.FLAT, 
                                    command=self.update_persona_display, showvalue=False)
        self.depth_slider = scale_d
        scale_d.set(3)
        scale_d.pack(side=tk.LEFT, padx=(6, 2))
        ToolTip(scale_d, "Slide between Persona Levels 1 to 6/7.", app=self)

        # SECRET TRIGGER: Invisible gap right next to the slider (matching background color)
        lbl_sec = tk.Label(p_frame, text="  ", bg=THEME["bg_color"], fg=THEME["bg_color"], 
                           bd=0, highlightthickness=0, relief=tk.FLAT, cursor="arrow", width=2)
        self.secret_trigger = lbl_sec
        lbl_sec.pack(side=tk.LEFT)
        lbl_sec.bind("<Double-Button-1>", self._load_secret_model_event)

        btn_name = tk.Button(p_frame, text="", command=self.model_swap, 
                                             font=self.fonts["bold"], bg=THEME["button_bg_color"], 
                                             fg=THEME["fg_color"], relief=tk.FLAT, padx=6, pady=2)
        self.persona_name_button = btn_name
        btn_name.pack(side=tk.LEFT, padx=3)
        ToolTip(btn_name, "Active persona level name and tier.", app=self)

        # Plus button for attachments
        btn_add = tk.Button(p_frame, text="+", command=self._show_attachment_menu,
                            font=self.fonts["bold"], bg=THEME["button_bg_color"], 
                            fg=THEME["fg_color"], relief=tk.FLAT, padx=6, pady=2)
        self.btn_add = btn_add
        btn_add.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_add, "Attach images, documents, or video slices.", app=self)

        # STT Voice input trigger (to the right of plus sign)
        btn_mic = tk.Button(p_frame, text="🎙️", command=self.toggle_voice_recording,
                            font=self.fonts["main"], bg=THEME["button_bg_color"],
                            fg=THEME["fg_color"], relief=tk.FLAT, padx=4, pady=2)
        self.mic_button = btn_mic
        btn_mic.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_mic, "Dictate voice input offline using local speech recognition.", app=self)
        
        # Attachments Popup Menu
        self.attachment_menu = tk.Menu(self.root, tearoff=0, bg=THEME["bg_color"], fg=THEME["fg_color"])
        self.attachment_menu.add_command(label="📷 Add Image", command=lambda: self._browse_attachment("image"))
        self.attachment_menu.add_command(label="🎵 Add Audio", command=lambda: self._browse_attachment("audio"))
        self.attachment_menu.add_command(label="📄 Add Document", command=lambda: self._browse_attachment("document"))

        btn_lore = tk.Button(p_frame, text="📖", command=self.launch_lore_book,
                                 font=self.fonts["ui_button"], bg=THEME["button_bg_color"], fg=THEME["electric_blue"], 
                                 relief=tk.FLAT, padx=6, pady=2)
        self.lore_btn = btn_lore
        ToolTip(btn_lore, "Open Prime Chronicles and subconscious dream journals.", app=self)

    def _show_attachment_menu(self, event=None):
        if hasattr(self, "attachment_menu"):
            x = self.root.winfo_pointerx()
            y = self.root.winfo_pointery()
            self.attachment_menu.tk_popup(x, y)

    def _browse_attachment(self, att_type):
        """Open a file dialog based on attachment type."""
        from tkinter import filedialog
        filetypes = {
            "image": [("Images", "*.png *.jpg *.jpeg *.webp *.bmp")],
            "audio": [("Audio", "*.mp3 *.wav *.ogg *.flac *.m4a")],
            "document": [("Documents", "*.txt *.md *.csv *.json *.py *.js *.html *.cpp *.h")]
        }
        files = filedialog.askopenfilenames(title=f"Select {att_type.capitalize()}(s)", filetypes=filetypes.get(att_type, [("All Files", "*.*")]))
        if files:
            for f in files: self._add_staged_attachment(f, att_type)

    def _handle_drop_files(self, files):
        """Callback for windnd drag-and-drop."""
        import os
        import sys
        for f in files:
            if isinstance(f, bytes):
                try:
                    p = f.decode('utf-8')
                except UnicodeDecodeError:
                    try:
                        p = f.decode('mbcs')
                    except UnicodeDecodeError:
                        p = f.decode('utf-8', errors='replace')
            else:
                p = str(f)
                
            if not os.path.isfile(p): continue
            
            ext = os.path.splitext(p)[1].lower()
            if ext in ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif']:
                att_type = "image"
            elif ext in ['.mp3', '.wav', '.ogg', '.flac', '.m4a']:
                att_type = "audio"
            elif ext in ['.mp4', '.mkv', '.avi', '.mov']:
                att_type = "video"
            else:
                # Fallback to document (text) if extension is unknown or text-based
                # Warning: parsing binary files as text will cause issues during generation,
                # but Serenity's media processor can usually catch this.
                att_type = "document"
                
            self._add_staged_attachment(p, att_type)
        self.set_ui_state()

    def _add_staged_attachment(self, fpath, att_type):
        """Add a file to the multimodal attachment queue and render it in the UI."""
        import os
        if "staged_attachments" not in self.state: self.state["staged_attachments"] = []
        
        fname = os.path.basename(fpath)
        att = {"path": fpath, "type": att_type, "name": fname}
        self.state["staged_attachments"].append(att)
        
        # Render UI Token
        if hasattr(self, "attachment_frame") and self.attachment_frame is not None:
            if not self.attachment_frame.winfo_viewable():
                if self.user_input is not None:
                    self.attachment_frame.pack(side=tk.TOP, fill=tk.X, padx=2, pady=(2,0), before=self.user_input)
                else:
                    self.attachment_frame.pack(side=tk.TOP, fill=tk.X, padx=2, pady=(2,0))
            
            token_frame = tk.Frame(self.attachment_frame, bg="#2a2a2a", bd=1, relief=tk.SOLID)
            token_frame.pack(side=tk.LEFT, padx=2, pady=2)
            att["token_frame"] = token_frame
            
            icons = {"image": "📷", "audio": "🎵", "document": "📄", "video": "🎥"}
            icon = icons.get(att_type, "📄")
            
            lbl = tk.Label(token_frame, text=f"{icon} {fname[:15]}{'...' if len(fname)>15 else ''}", bg="#2a2a2a", fg="#00ffcc", font=self.fonts["stats"])
            lbl.pack(side=tk.LEFT, padx=(2,0))
            
            # Remove Button
            btn_rm = tk.Button(token_frame, text="X", bg="#4a0000", fg="#ffffff", relief=tk.FLAT, font=self.fonts["stats"],
                               command=lambda af=att, tf=token_frame: self._remove_staged_attachment(af, tf))
            btn_rm.pack(side=tk.LEFT, padx=2)
            
        print(f"[SYSTEM] Attached {att_type}: {fname}")
        
    def _remove_staged_attachment(self, att, token_frame):
        """Remove a staged attachment and its UI token."""
        if att in self.state.get("staged_attachments", []):
            self.state["staged_attachments"].remove(att)
        token_frame.destroy()
        
        if not self.state.get("staged_attachments") and hasattr(self, "attachment_frame"):
            self.attachment_frame.pack_forget()
        print(f"[SYSTEM] Removed attachment: {att['name']}")

    def show_active_chat(self):
        self.active_tab = "active"
        self._unbind_history_mousewheel()
        if self.past_history_view is not None:
            self.past_history_view.pack_forget()
        if self.history_menu_frame is not None:
            self.history_menu_frame.pack_forget()
        
        # Bring back the pinned prompt only if it contains active text
        if self.prompt_display is not None and self.prompt_display.winfo_exists():
            prompt_txt = self.prompt_display.get("1.0", tk.END).strip()
            if prompt_txt:
                self.prompt_display.pack(side=tk.TOP, fill="x", padx=2, pady=(2, 0))
            else:
                self.prompt_display.pack_forget()
        
        # We pack chat_history first so we can refer to it with 'before=' if we pack others dynamically
        chat_history = self.chat_history
        if chat_history is not None:
            if getattr(self, "_terminal_expanded", False):
                chat_history.config(height=4)
                chat_history.pack(side=tk.TOP, fill="x", expand=False, padx=2, pady=0)
            else:
                chat_history.config(height=getattr(self, "_orig_chat_height", 24))
                chat_history.pack(side=tk.TOP, fill="both", expand=True, padx=2, pady=0)
            
        if hasattr(self, 'timeline_frame') and self.timeline_frame is not None and self.timeline_frame.winfo_exists() and chat_history is not None:
            if self.state.get("processing_multimodal", False):
                self.timeline_frame.pack(side=tk.TOP, fill="x", padx=10, pady=2, before=chat_history)
        
        if self.btn_active is not None:
            self.btn_active.config(bg=THEME["button_active_color"], fg=THEME["fg_color"])
        if self.btn_history is not None:
            self.btn_history.config(bg=THEME["button_bg_color"], fg="#aaaaaa")

    def show_history(self):
        self.active_tab = "history"
        # Hide the pinned prompt and chat history
        if self.prompt_display is not None:
            self.prompt_display.pack_forget()
        if hasattr(self, 'timeline_frame') and self.timeline_frame is not None and self.timeline_frame.winfo_exists():
            self.timeline_frame.pack_forget()
        if self.chat_history is not None:
            self.chat_history.pack_forget()
        
        # Reset to unified list view
        if not hasattr(self, 'history_state') or not isinstance(self.history_state, dict):
            self.history_state = {}
        self.history_state.setdefault("view", "list")
        self.history_state.setdefault("level_filter", "All Levels")
        self.history_state.setdefault("date_filter", "All Dates")
        self.history_state.setdefault("sort_by", "Newest First")
        self.history_state.setdefault("search_query", "")
        self.history_state.setdefault("deep_search_matches", {})
        if not hasattr(self, '_history_content_cache'):
            self._history_content_cache = {}
        if not hasattr(self, '_search_debounce_timer'):
            self._search_debounce_timer = None

        self._render_history_menu()
        
        if self.history_menu_frame is not None:
            self.history_menu_frame.pack(side=tk.TOP, fill="both", expand=True, padx=2, pady=2)
            
        if self.btn_history is not None:
            self.btn_history.config(bg=THEME["button_active_color"], fg=THEME["fg_color"])
        if self.btn_active is not None:
            self.btn_active.config(bg=THEME["button_bg_color"], fg="#aaaaaa")

    def _render_history_menu(self):
        """Unified History Archive Renderer with Dropdowns, Date Grouping, and Deep Search."""
        if self.history_menu_frame is None: return
        self._unbind_history_mousewheel()
        
        # Clear frame
        for child in self.history_menu_frame.winfo_children():
            child.destroy()
            
        view = self.history_state.get("view", "list")
        
        # Navigation / Control Bar
        nav_bar = tk.Frame(self.history_menu_frame, bg=THEME["bg_color"])
        nav_bar.pack(side=tk.TOP, fill=tk.X, pady=(2, 4))
        
        if view == "content":
            back_btn = tk.Button(nav_bar, text="⬅ Back to Archives", command=self._back_history, 
                                bg=THEME["button_bg_color"], fg=THEME["fg_color"], relief=tk.FLAT,
                                font=self.fonts["ui_button"], cursor="hand2")
            back_btn.pack(side=tk.LEFT, padx=5)
            
            # Action Frame for right-side buttons (pack RIGHT first to prevent clipping)
            act_frame = tk.Frame(nav_bar, bg=THEME["bg_color"])
            act_frame.pack(side=tk.RIGHT, padx=5)
            
            # Edit Button
            history_view_editable = (
                self.past_history_view is not None
                and self.past_history_view.cget("state") == "normal"
            )
            edit_text = "💾 Save" if history_view_editable else "✏️ Edit"
            edit_bg = "#005a9e" if history_view_editable else THEME["button_bg_color"]
            tk.Button(act_frame, text=edit_text, command=self._toggle_history_edit, 
                      bg=edit_bg, fg="white", relief=tk.FLAT, font=self.fonts["ui_button"],
                      cursor="hand2").pack(side=tk.LEFT, padx=5)

            # Condense / Refine + Original/Condensed Swap Toggle
            tk.Button(act_frame, text="🧹 Condense", command=self._condense_current_archive,
                      bg=THEME["button_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"),
                      relief=tk.FLAT, font=self.fonts["ui_button"], cursor="hand2").pack(side=tk.LEFT, padx=5)
            cur_hist_path = self.history_state.get("current_path", "")
            if cur_hist_path:
                orig_p = get_original_history_path(cur_hist_path)
                cond_p = get_condensed_sidecar_path(orig_p)
                if is_condensed_sidecar(cur_hist_path) and orig_p and os.path.isfile(orig_p):
                    tk.Button(act_frame, text="📄 Original", command=self._toggle_archive_condensed_view,
                              bg=THEME["button_bg_color"], fg=THEME["fg_color"],
                              relief=tk.FLAT, font=self.fonts["ui_button"], cursor="hand2").pack(side=tk.LEFT, padx=5)
                elif not is_condensed_sidecar(cur_hist_path) and cond_p and os.path.isfile(cond_p):
                    tk.Button(act_frame, text="✨ Condensed", command=self._toggle_archive_condensed_view,
                              bg=THEME["button_bg_color"], fg=THEME.get("accent_highlight", "#00ffcc"),
                              relief=tk.FLAT, font=self.fonts["ui_button"], cursor="hand2").pack(side=tk.LEFT, padx=5)
            
            # Delete Button
            tk.Button(act_frame, text="🗑️ Delete", command=self._delete_current_archive, 
                      bg="#4a0000", fg="white", relief=tk.FLAT, font=self.fonts["ui_button"],
                      cursor="hand2").pack(side=tk.LEFT, padx=5)

            raw_title = self.history_state.get('current_display_name', 'Chat Log')
            full_title = f"Archive: {raw_title}"
            max_chars = 32
            display_title = full_title if len(full_title) <= max_chars else full_title[:max_chars - 3].rstrip() + "..."
            
            title_lbl = tk.Label(nav_bar, text=display_title, font=self.fonts["italic"], bg=THEME["bg_color"], 
                                 fg=THEME["electric_blue"], anchor="w")
            title_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
            ToolTip(title_lbl, full_title, app=self)

            # Content Area for Text View
            content_frame = tk.Frame(self.history_menu_frame, bg=THEME["bg_color"])
            content_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            past_history_view = self.past_history_view
            if past_history_view is not None and past_history_view.winfo_exists():
                past_history_view.pack(in_=content_frame, side=tk.TOP, fill="both", expand=True)
            return

        # --- LIST VIEW: UNIFIED FILTER & SEARCH CONTROLS ---
        tk.Label(nav_bar, text="📁 History Archive", font=self.fonts["bold"], 
                 bg=THEME["bg_color"], fg=THEME["electric_blue"]).pack(side=tk.LEFT, padx=6)
        
        # Search Entry Bar (Enter to search, Search button, No auto-search)
        search_frame = tk.Frame(nav_bar, bg=THEME["widget_bg_color"], bd=1, relief=tk.SUNKEN)
        search_frame.pack(side=tk.LEFT, padx=6, fill=tk.X, expand=True)
        
        search_var = tk.StringVar(value=self.history_state.get("search_query", ""))
        search_entry = tk.Entry(search_frame, textvariable=search_var, bg=THEME["widget_bg_color"], 
                                fg=THEME["fg_color"], insertbackground=THEME.get("electric_blue", THEME["fg_color"]), 
                                relief=tk.FLAT, font=self.fonts["small"])
        bind_entry_limit(search_entry, max_len=120)
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4, pady=2)
        
        def _execute_search(event=None):
            q = search_var.get().strip()
            self.history_state["search_query"] = q
            self._trigger_history_search(q)

        # Bind Enter key to search
        search_entry.bind("<Return>", _execute_search)
        search_entry.bind("<KP_Enter>", _execute_search)

        # Dedicated Search Button
        btn_search = tk.Button(search_frame, text="🔍 Search", command=_execute_search,
                               bg=THEME["button_bg_color"], fg=THEME["fg_color"], relief=tk.FLAT,
                               font=self.fonts["ui_button"], cursor="hand2", padx=6, pady=1)
        btn_search.pack(side=tk.RIGHT, padx=(2, 2))
        
        if search_var.get():
            btn_clear_search = tk.Button(search_frame, text="✕", command=lambda: self._clear_history_search(search_var),
                                         bg=THEME["widget_bg_color"], fg="#aaaaaa", relief=tk.FLAT, 
                                         font=self.fonts["ui_small"], cursor="hand2", bd=0)
            btn_clear_search.pack(side=tk.RIGHT, padx=2)

        # Dropdowns Frame
        filter_frame = tk.Frame(nav_bar, bg=THEME["bg_color"])
        filter_frame.pack(side=tk.RIGHT, padx=4)

        # 1. Level Filter Dropdown
        level_options = ["All Levels", "Level 1", "Level 2", "Level 3", "Level 4", "Level 5", "Level 6", "Level 7"]
        lvl_var = tk.StringVar(value=self.history_state.get("level_filter", "All Levels"))
        lvl_combo = ttk.Combobox(filter_frame, textvariable=lvl_var, values=level_options, 
                                 state="readonly", width=11, font=self.fonts["small"])
        lvl_combo.pack(side=tk.LEFT, padx=3)
        lvl_combo.bind("<<ComboboxSelected>>", lambda e: self._on_history_dropdown_change("level_filter", lvl_var.get()))

        # 2. Date Separator & Filter Dropdown
        date_options = ["All Dates", "Today", "Yesterday", "Past 7 Days", "Past 30 Days", "Older"]
        date_var = tk.StringVar(value=self.history_state.get("date_filter", "All Dates"))
        date_combo = ttk.Combobox(filter_frame, textvariable=date_var, values=date_options, 
                                  state="readonly", width=11, font=self.fonts["small"])
        date_combo.pack(side=tk.LEFT, padx=3)
        date_combo.bind("<<ComboboxSelected>>", lambda e: self._on_history_dropdown_change("date_filter", date_var.get()))

        # 3. Sort Dropdown
        sort_options = ["Newest First", "Oldest First", "Name (A-Z)", "Name (Z-A)", "Size (Largest)"]
        sort_var = tk.StringVar(value=self.history_state.get("sort_by", "Newest First"))
        sort_combo = ttk.Combobox(filter_frame, textvariable=sort_var, values=sort_options, 
                                  state="readonly", width=12, font=self.fonts["small"])
        sort_combo.pack(side=tk.LEFT, padx=3)
        sort_combo.bind("<<ComboboxSelected>>", lambda e: self._on_history_dropdown_change("sort_by", sort_var.get()))

        # Content Area: Scrollable Canvas with Targeted Mousewheel Binding
        content_frame = tk.Frame(self.history_menu_frame, bg=THEME["bg_color"])
        content_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(2, 0))

        canvas = tk.Canvas(content_frame, bg=THEME["bg_color"], highlightthickness=0)
        scroll_frame = tk.Frame(canvas, bg=THEME["bg_color"])
        self._history_canvas = canvas
        self.history_scroll_frame = scroll_frame

        canvas_window = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        
        def _on_canvas_configure(event):
            try:
                if canvas.winfo_exists():
                    canvas.configure(scrollregion=canvas.bbox("all"))
                    canvas.itemconfig(canvas_window, width=event.width)
            except Exception:
                pass
            
        def _on_frame_configure(event):
            try:
                if canvas.winfo_exists():
                    canvas.configure(scrollregion=canvas.bbox("all"))
            except Exception:
                pass

        canvas.bind("<Configure>", _on_canvas_configure)
        scroll_frame.bind("<Configure>", _on_frame_configure)
        canvas.bind("<Destroy>", lambda e: self._unbind_history_mousewheel(), add="+")
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # TARGETED SCROLLING: strictly bind mousewheel when entering history widget, unbind on leave
        self._bind_targeted_history_scroll(canvas, canvas)
        self._bind_targeted_history_scroll(scroll_frame, canvas)

        # Fetch, Filter, Sort, and Group History Entries
        entries = self._get_all_history_entries()
        q = self.history_state.get("search_query", "").lower()
        lvl_filter = self.history_state.get("level_filter", "All Levels")
        date_filter = self.history_state.get("date_filter", "All Dates")
        sort_by = self.history_state.get("sort_by", "Newest First")
        deep_matches = self.history_state.get("deep_search_matches", {})

        filtered = []
        for e in entries:
            # Level Filter
            if lvl_filter != "All Levels":
                try:
                    target_lvl = int(lvl_filter.replace("Level ", ""))
                    entry_lvls = e.get("levels", [])
                    if target_lvl not in entry_lvls and e.get("level") != target_lvl:
                        continue
                except: pass
            
            # Date Filter
            if date_filter != "All Dates" and e.get("date_bucket") != date_filter:
                continue

            # Search Query (Title + Deep JSONZ match)
            if q:
                title_match = q in e.get("display_name", "").lower() or q in e.get("filename", "").lower()
                deep_match = e.get("path") in deep_matches
                if not (title_match or deep_match):
                    continue
                if deep_match:
                    e["snippet"] = deep_matches[e["path"]]

            filtered.append(e)

        # Sort entries
        if sort_by == "Newest First":
            filtered.sort(key=lambda x: x.get("mtime", 0), reverse=True)
        elif sort_by == "Oldest First":
            filtered.sort(key=lambda x: x.get("mtime", 0))
        elif sort_by == "Name (A-Z)":
            filtered.sort(key=lambda x: x.get("display_name", "").lower())
        elif sort_by == "Name (Z-A)":
            filtered.sort(key=lambda x: x.get("display_name", "").lower(), reverse=True)
        elif sort_by == "Size (Largest)":
            filtered.sort(key=lambda x: x.get("size_bytes", 0), reverse=True)

        if not filtered:
            msg = "No history archives match current filters." if (q or lvl_filter != "All Levels" or date_filter != "All Dates") else "No history files found."
            tk.Label(scroll_frame, text=msg, bg=THEME["bg_color"], fg="#888888", 
                     font=self.fonts["italic"]).pack(pady=40)
            return

        # Render Entries with Date Bucket Separators if sorted by Date
        current_bucket = None
        is_date_sorted = sort_by in ["Newest First", "Oldest First"]

        for item in filtered:
            bucket = item.get("date_bucket", "Other")
            if is_date_sorted and bucket != current_bucket:
                current_bucket = bucket
                sep_frame = tk.Frame(scroll_frame, bg=THEME["bg_color"])
                sep_frame.pack(fill=tk.X, padx=12, pady=(10, 3))
                tk.Label(sep_frame, text=f"── {bucket.upper()} ──", bg=THEME["bg_color"], 
                         fg=THEME["electric_blue"], font=self.fonts["ui_button"]).pack(side=tk.LEFT)
                self._bind_targeted_history_scroll(sep_frame, canvas)

            # Item Card Container
            card = tk.Frame(scroll_frame, bg=THEME["widget_bg_color"], bd=1, relief=tk.RAISED, cursor="hand2")
            card.pack(fill=tk.X, padx=10, pady=3)
            self._bind_targeted_history_scroll(card, canvas)

            # Header row inside card
            hdr_row = tk.Frame(card, bg=THEME["widget_bg_color"])
            hdr_row.pack(fill=tk.X, padx=8, pady=(5, 2))
            self._bind_targeted_history_scroll(hdr_row, canvas)

            # Level Badge
            lvl_val = item.get("level")
            lvls_list = item.get("levels", [])
            if len(lvls_list) > 1:
                mode = self.config.get("history_level_format", "All")
                formatted_lvls = self._format_level_pipeline(lvls_list, mode)
                if mode == "full" or any(lvls_list.count(x) > 1 for x in set(lvls_list)):
                    condensed_str = self._format_levels_condensed(formatted_lvls if mode == "full" else lvls_list)
                    lvl_text = f" L{condensed_str} "
                else:
                    lvl_text = f" L{','.join(str(x) for x in formatted_lvls)} "
                lvl_bg = "#5c007a" if any(x in [6, 7] for x in formatted_lvls) else ("#005a9e" if 5 in formatted_lvls else "#2a4d3a")
            else:
                lvl_text = f" L{lvl_val} " if lvl_val is not None else " ARCH "
                lvl_bg = "#5c007a" if lvl_val in [6, 7] else ("#005a9e" if lvl_val == 5 else "#2a4d3a")
            badge = tk.Label(hdr_row, text=lvl_text, bg=lvl_bg, fg="white", 
                             font=self.fonts["ui_button"], padx=4, pady=1)
            badge.pack(side=tk.LEFT, padx=(0, 8))
            self._bind_targeted_history_scroll(badge, canvas)

            # Date & Size Subtitle (pack RIGHT first to ensure visibility)
            meta_str = f"{item.get('date_str', '')} • {item.get('size_str', '')}"
            meta_lbl = tk.Label(hdr_row, text=meta_str, bg=THEME["widget_bg_color"], 
                                fg="#888888", font=self.fonts["ui_small"])
            meta_lbl.pack(side=tk.RIGHT, padx=4)
            self._bind_targeted_history_scroll(meta_lbl, canvas)

            # Display Name
            raw_disp_name = item.get("display_name", "Chat Session")
            name_lbl = tk.Label(hdr_row, text=raw_disp_name, 
                                bg=THEME["widget_bg_color"], fg=THEME["fg_color"], 
                                font=self.fonts["main"], anchor="w")
            name_lbl._full_history_title = raw_disp_name
            name_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
            name_lbl._full_history_path = item.get("filename", raw_disp_name)
            try:
                _marquee = globals().get("setup_marquee_label")
                if _marquee is None:
                    try:
                        from System.serenity_utils import setup_marquee_label as _marquee
                    except ImportError:
                        from serenity_utils import setup_marquee_label as _marquee
                if _marquee:
                    _marquee(name_lbl, raw_disp_name, app=self, limit=28, full_path=name_lbl._full_history_path)
            except Exception:
                pass
            self._bind_targeted_history_scroll(name_lbl, canvas)

            # Deep Search Snippet Preview (if matched)
            if item.get("snippet"):
                snip_frame = tk.Frame(card, bg="#1a2332", bd=0)
                snip_frame.pack(fill=tk.X, padx=8, pady=(0, 6))
                self._bind_targeted_history_scroll(snip_frame, canvas)
                snip_lbl = tk.Label(snip_frame, text=f"💬 {item['snippet']}", bg="#1a2332", 
                                    fg="#70a5ff", font=self.fonts["ui_small"], anchor="w", justify="left")
                snip_lbl.pack(side=tk.LEFT, padx=6, pady=3, fill=tk.X, expand=True)
                self._bind_targeted_history_scroll(snip_lbl, canvas)

            # Click binding across entire card
            card_path = item["path"]
            card.bind("<Button-1>", lambda e, p=card_path: self._load_selected_history(p, search_query=q))
            name_lbl.bind("<Button-1>", lambda e, p=card_path: self._load_selected_history(p, search_query=q))
            badge.bind("<Button-1>", lambda e, p=card_path: self._load_selected_history(p, search_query=q))
            meta_lbl.bind("<Button-1>", lambda e, p=card_path: self._load_selected_history(p, search_query=q))

    def _unbind_history_mousewheel(self):
        """Safely cleans up any legacy mousewheel handlers."""
        pass

    def _bind_targeted_history_scroll(self, widget, canvas):
        """Recursively binds targeted mousewheel scrolling directly to widget tree so it never bleeds into outer widgets."""
        def _on_mousewheel(evt):
            try:
                if canvas.winfo_exists():
                    delta = int(-1 * (evt.delta / 120)) if hasattr(evt, 'delta') and evt.delta else 0
                    if delta:
                        canvas.yview_scroll(delta, "units")
            except Exception: pass
            return "break"

        def _on_btn4(evt):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(-1, "units")
            except Exception: pass
            return "break"

        def _on_btn5(evt):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(1, "units")
            except Exception: pass
            return "break"

        def _bind_tree(w):
            try:
                w.bind("<MouseWheel>", _on_mousewheel)
                w.bind("<Button-4>", _on_btn4)
                w.bind("<Button-5>", _on_btn5)
                for child in w.winfo_children():
                    _bind_tree(child)
            except Exception: pass

        _bind_tree(widget)

    def _is_lvl7_isolated_hidden(self, levels=None, level=None, persona=None, filename="") -> bool:
        """Returns True when Level 7/Cecilia history item must stay isolated from standard levels."""
        if getattr(self, "active_persona_level", 3) == 7:
            return False
        if level == 7:
            return True
        if levels and 7 in levels:
            return True
        if str(persona or "").strip().lower() == "cecilia":
            return True
        fname = str(filename or "").lower()
        if "cecilia" in fname or bool(re.search(r"_lvls?(?:[0-9_]*_)?7(?:_[0-9_]+)?\.history\.", fname)):
            return True
        return False

    def _get_all_history_entries(self):
        """Scans local & extended User History directories and parses metadata and date categories."""
        import datetime
        scan_dirs = self._get_history_scan_dirs() if hasattr(self, "_get_history_scan_dirs") else [
            self.get_user_history_dir() if hasattr(self, 'get_user_history_dir') else self.dirs.get("History")
        ]
        scan_dirs = [d for d in scan_dirs if d and os.path.exists(d)]
        if not scan_dirs:
            return []

        entries = []
        now = datetime.datetime.now()
        today = now.date()

        files = []
        seen_names = set()
        for h_dir in scan_dirs:
            try:
                for f in os.listdir(h_dir):
                    if is_condensed_sidecar(f):
                        continue
                    if (f.endswith(".history.jsonz") or f.endswith(".history.encz")) and f not in seen_names:
                        seen_names.add(f)
                        files.append((h_dir, f))
            except Exception:
                continue

        show_cecilia = bool(self.config.get("show_cecilia_slider", False)) if getattr(self, "config", None) else False
        for h_dir, f in files:
            full_path = os.path.join(h_dir, f)
            try:
                mtime = os.path.getmtime(full_path)
                size_bytes = os.path.getsize(full_path)
            except Exception:
                mtime = 0
                size_bytes = 0

            # Level extraction via regex (supporting both single _lvl<N> and multi _lvls<A>_<B>)
            lvl = None
            levels = []
            match = re.search(r"_lvls?([0-9_]+)\.history\.(?:jsonz|encz)$", f)
            if match:
                try:
                    raw_parts = match.group(1).split("_")
                    levels = [int(x) for x in raw_parts if x.isdigit()]
                    lvl = levels[-1] if levels else None
                except Exception:
                    levels = []
                    lvl = None

            if not show_cecilia and self._is_lvl7_isolated_hidden(levels=levels, level=lvl, filename=f):
                continue

            # Clean Display Name - keep titles concise, no quantity
            display_name = re.sub(r"_lvls?[0-9_]+\.history\.(?:jsonz|encz)$", "", f).replace("-", " ").replace("_", " ")
            display_name = re.sub(r"\s*\(\d+\)$", "", display_name)
            display_name = re.sub(r"\s+", " ", display_name).strip()
            if f.endswith(".encz"):
                display_name = f"🔒 {display_name}"

            # Date calculation & grouping bucket
            dt = datetime.datetime.fromtimestamp(mtime)
            file_date = dt.date()
            diff_days = (today - file_date).days

            if diff_days == 0:
                bucket = "Today"
            elif diff_days == 1:
                bucket = "Yesterday"
            elif diff_days <= 7:
                bucket = "Past 7 Days"
            elif diff_days <= 30:
                bucket = "Past 30 Days"
            else:
                bucket = "Older"

            # Formatted size
            if size_bytes >= 1024 * 1024:
                size_str = f"{size_bytes / (1024*1024):.1f} MB"
            elif size_bytes >= 1024:
                size_str = f"{size_bytes / 1024:.1f} KB"
            else:
                size_str = f"{size_bytes} B"

            date_str = dt.strftime("%b %d, %Y • %I:%M %p")

            entries.append({
                "path": full_path,
                "filename": f,
                "display_name": display_name,
                "level": lvl,
                "levels": levels,
                "mtime": mtime,
                "datetime": dt,
                "date_str": date_str,
                "size_bytes": size_bytes,
                "size_str": size_str,
                "date_bucket": bucket
            })

        return entries

    def _on_history_dropdown_change(self, key, value):
        self.history_state[key] = value
        self._render_history_menu()

    def _clear_history_search(self, search_var):
        search_var.set("")
        self.history_state["search_query"] = ""
        self.history_state["deep_search_matches"] = {}
        self._render_history_menu()

    def _trigger_history_search(self, query):
        """Triggers real-time title filter and launches background deep JSONZ/ENCZ full-text search with DoS worker throttling."""
        self._render_history_menu()
        if len(query) >= 2:
            self._history_search_counter = getattr(self, "_history_search_counter", 0) + 1
            search_id = self._history_search_counter
            threading.Thread(target=self._async_deep_history_search, args=(query, search_id), daemon=True).start()

    def _async_deep_history_search(self, query, search_id=None):
        """Deep Full-Text Search inside raw .history.jsonz and .history.encz message contents with BoundedSemaphore DoS cap."""
        if not hasattr(self, "_history_search_semaphore"):
            self._history_search_semaphore = threading.BoundedSemaphore(2)

        # Non-blocking acquire; drop stale bursts if worker capacity exceeded
        acquired = self._history_search_semaphore.acquire(blocking=False)
        if not acquired:
            return

        try:
            # Check if query is already superseded
            if search_id is not None and getattr(self, "_history_search_counter", 0) != search_id:
                return

            scan_dirs = self._get_history_scan_dirs() if hasattr(self, "_get_history_scan_dirs") else [
                self.get_user_history_dir() if hasattr(self, 'get_user_history_dir') else self.dirs.get("History")
            ]
            scan_dirs = [d for d in scan_dirs if d and os.path.exists(d)]
            if not scan_dirs: return

            matches = {}
            q_lower = query.lower()

            files = []
            seen_names = set()
            for h_dir in scan_dirs:
                try:
                    for f in os.listdir(h_dir):
                        if (f.endswith(".history.jsonz") or f.endswith(".history.encz")) and f not in seen_names:
                            seen_names.add(f)
                            files.append(os.path.join(h_dir, f))
                except Exception:
                    continue

            show_cecilia = bool(self.config.get("show_cecilia_slider", False)) if getattr(self, "config", None) else False
            for path in files:
                if search_id is not None and getattr(self, "_history_search_counter", 0) != search_id:
                    return
                if not show_cecilia and self._is_lvl7_isolated_hidden(filename=os.path.basename(path)):
                    continue

                # Check cached content or decompress/decrypt via vault_manager
                msgs = self._history_content_cache.get(path)
                if msgs is None:
                    try:
                        if hasattr(self, 'vault_manager'):
                            msgs = self.vault_manager.read_history_messages(path)
                        else:
                            import json
                            with open(path, "rb") as fp:
                                msgs = json.loads(safe_zlib_decompress(fp.read()).decode("utf-8"))
                        self._history_content_cache[path] = msgs
                    except Exception:
                        continue

                # Search within dialogue contents
                for m in msgs:
                    if not show_cecilia and self._is_lvl7_isolated_hidden(level=m.get("level"), persona=m.get("persona")):
                        continue
                    content = str(m.get("content", ""))
                    idx = content.lower().find(q_lower)
                    if idx != -1:
                        start = max(0, idx - 30)
                        end = min(len(content), idx + len(query) + 40)
                        snippet = ("..." if start > 0 else "") + content[start:end].replace("\n", " ") + ("..." if end < len(content) else "")
                        matches[path] = f"[{m.get('role', 'msg').capitalize()}]: {snippet}"
                        break

            self.root.after(0, self._on_deep_search_completed, query, matches)
        finally:
            try:
                self._history_search_semaphore.release()
            except ValueError:
                pass

    def _on_deep_search_completed(self, query, matches):
        if self.history_state.get("search_query", "").strip() == query.strip():
            self.history_state["deep_search_matches"] = matches
            self._render_history_menu()

    def _back_history(self):
        self.history_state["view"] = "list"
        self._render_history_menu()

    def _load_selected_history(self, path, search_query=None):
        """Loads selected archive into content text view with search term highlighting and vault support."""
        self._unbind_history_mousewheel()
        fname = os.path.basename(path)
        display_name = re.sub(r"_lvls?[0-9_]+\.(?:history|condensed)\.(?:jsonz|encz)$", "", fname).replace("-", " ").replace("_", " ")
        if fname.endswith(".encz"):
            display_name = f"🔒 {display_name}"
        if is_condensed_sidecar(path):
            display_name = f"✨ {display_name} (Condensed)"
        
        self.history_state["view"] = "content"
        self.history_state["current_path"] = path
        self.history_state["current_display_name"] = display_name
        
        if self.past_history_view is None:
            return
        self.past_history_view.config(state='normal')
        self.past_history_view.delete('1.0', tk.END)
        self.past_history_view.tag_config("search_match", background="#005a9e", foreground="white")
        
        try:
            if path in self._history_content_cache:
                msgs = self._history_content_cache[path]
            else:
                if hasattr(self, 'vault_manager'):
                    msgs = self.vault_manager.read_history_messages(path)
                else:
                    import json
                    with open(path, 'rb') as f: 
                        msgs = json.loads(safe_zlib_decompress(f.read()).decode('utf-8'))
                self._history_content_cache[path] = msgs

            # Full Pipeline breakdown with repeats at the top of history file
            full_pipeline = []
            for m in msgs:
                if m.get("role") in ("assistant", "ai", "cecilia") and "level" in m:
                    try: full_pipeline.append(int(m["level"]))
                    except: pass
            if not full_pipeline:
                m_match = re.search(r"_lvls?([0-9_]+)\.history\.(?:jsonz|encz)$", fname)
                if m_match:
                    full_pipeline = [int(x) for x in m_match.group(1).split("_") if x.isdigit()]

            if full_pipeline:
                runs = []
                cur = full_pipeline[0]
                cnt = 1
                for x in full_pipeline[1:]:
                    if x == cur:
                        cnt += 1
                    else:
                        runs.append((cur, cnt))
                        cur = x
                        cnt = 1
                runs.append((cur, cnt))
                lvl_chain = " -> ".join(f"Lvl {lvl}({c})" if c > 1 else f"Lvl {lvl}" for lvl, c in runs)
                header_text = f"═══ PIPELINE BREAKDOWN: {lvl_chain} ═══\n\n"
                self.past_history_view.insert(tk.END, header_text, ("ai_lead",))
            
            for m in msgs: 
                who = "You" if m['role'] == 'user' else self._get_message_persona_label(m, file_path=path)
                tag = "user" if m['role'] == 'user' else "ai"

                content = self._clean_latex_artifacts(m['content'])
                content = re.sub(r"\n{3,}", "\n\n", str(content)).strip()
                entry = f"{who}: {content}\n{'-'*50}\n\n"
                self.past_history_view.insert(tk.END, entry, (tag,))
            
            # Highlight search occurrences if searching
            if search_query and len(search_query) >= 2:
                start_pos = '1.0'
                first_match = None
                while True:
                    start_pos = self.past_history_view.search(search_query, start_pos, stopindex=tk.END, nocase=True)
                    if not start_pos: break
                    if not first_match: first_match = start_pos
                    end_pos = f"{start_pos}+{len(search_query)}c"
                    self.past_history_view.tag_add("search_match", start_pos, end_pos)
                    start_pos = end_pos
                if first_match:
                    self.past_history_view.see(first_match)
                else:
                    self.past_history_view.yview_moveto(0.0)
            else:
                self.past_history_view.yview_moveto(0.0)
        except PermissionError:
            self.past_history_view.insert(tk.END, "🔒 This history file is encrypted.\n\nPlease unlock the Serenity Vault to view this archive.")
            self.show_vault_unlock_modal(on_unlock_callback=lambda: self._load_selected_history(path, search_query))
        except Exception as e:
            self.past_history_view.insert(tk.END, f"Error loading history: {e}")
            
        self.past_history_view.config(state='disabled')
        self._render_history_menu()

    def _delete_current_archive(self):
        """Permanently delete the current history file and back out."""
        path = self.history_state.get("current_path")
        if not path or not os.path.exists(path):
            messagebox.showerror("Error", "History file not found.")
            return
            
        confirm = messagebox.askyesno("Delete Archive", 
                                     f"Are you sure you want to permanently delete this history archive?\n\nFile: {os.path.basename(path)}")
        if confirm:
            try:
                os.remove(path)
                if hasattr(self, '_history_content_cache') and path in self._history_content_cache:
                    del self._history_content_cache[path]
                print(f"[SYSTEM] Deleted history file: {path}")
                self._back_history()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete file: {e}")

    def _toggle_history_edit(self):
        """Toggle edit mode for the history view."""
        history_view = self.past_history_view
        if history_view is None:
            return

        current_state = history_view.cget("state")
        if current_state == "disabled":
            history_view.config(state="normal")
            self._render_history_menu()
        else:
            self._save_history_edits()
            history_view.config(state="disabled")
            self._render_history_menu()

    def _save_history_edits(self):
        """Parse the edited text and save it back to the history file via VaultManager."""
        path = self.history_state.get("current_path")
        if not path or not os.path.exists(path): return
        
        history_view = self.past_history_view
        if history_view is None:
            return

        raw_text = history_view.get("1.0", tk.END).strip()
        if not raw_text: return
        
        # Ground personas to file's native level to prevent cross-level corruption
        fname = os.path.basename(path)
        m_match = re.search(r"_lvls?([0-9_]+)", fname, re.IGNORECASE)
        file_lvls = [int(x) for x in m_match.group(1).split("_") if x.isdigit()] if m_match else []
        is_sub7_file = bool(file_lvls and all(l < 7 for l in file_lvls))
        is_lvl7_file = bool(file_lvls and any(l >= 7 for l in file_lvls))
        inferred_lvl = file_lvls[0] if file_lvls else None

        separator = "-" * 50
        chunks = raw_text.split(f"\n{separator}\n\n")
        
        new_msgs = []
        for chunk in chunks:
            chunk = chunk.strip()
            if not chunk: continue
            
            role = "user"
            persona = None
            content = chunk
            if chunk.startswith("You: "):
                role = "user"
                content = chunk[5:]
            elif chunk.startswith("Serenity: "):
                role = "assistant"
                persona = "Serenity"
                content = chunk[10:]
            elif chunk.startswith("Cecilia: "):
                role = "assistant"
                persona = "Serenity" if is_sub7_file else "Cecilia"
                content = chunk[9:]
            elif chunk.startswith("System: "):
                role = "system"
                content = chunk[8:]
            elif ": " in chunk[:20]:
                parts = chunk.split(": ", 1)
                content = parts[1]
                p0 = parts[0].lower()
                if p0 in ["you", "user"]: role = "user"
                elif p0 == "cecilia":
                    role = "assistant"
                    persona = "Serenity" if is_sub7_file else "Cecilia"
                elif p0 in ["serenity", "assistant", "ai"]:
                    role = "assistant"
                    persona = "Serenity"
                elif p0 == "system": role = "system"
                
            entry = {"role": role, "content": re.sub(r"\n{3,}", "\n\n", content).strip()}
            if role == "assistant":
                if is_sub7_file:
                    entry["persona"] = "Serenity"
                    entry["level"] = inferred_lvl or 3
                elif is_lvl7_file:
                    entry["persona"] = "Cecilia"
                    entry["level"] = inferred_lvl or 7
                else:
                    if persona: entry["persona"] = persona
                    if inferred_lvl is not None: entry["level"] = inferred_lvl
            elif persona:
                entry["persona"] = persona
            new_msgs.append(entry)

            
        if not new_msgs: return
        
        try:
            # Fail-closed backup before mutating archive
            if hasattr(self, "vault_manager") and hasattr(self.vault_manager, "backup_history_archive"):
                ok_bak, bak_info = self.vault_manager.backup_history_archive(path)
            elif hasattr(self, "backup_guard") and self.backup_guard:
                ok_bak, bak_info = self.backup_guard.backup_file(path)
            else:
                ok_bak, bak_info = True, ""
            if not ok_bak:
                messagebox.showerror("Backup Failed", f"Archive edit aborted (fail-closed):\n{bak_info}")
                return

            if hasattr(self, 'vault_manager'):
                self.vault_manager.write_history_messages(path, new_msgs)
            else:
                import zlib, json
                compressed_data = zlib.compress(json.dumps(new_msgs).encode('utf-8'))
                with open(path, 'wb') as f:
                    f.write(compressed_data)
            if hasattr(self, '_history_content_cache'):
                self._history_content_cache[path] = new_msgs
            print(f"[SYSTEM] Saved edits to history: {path}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save edits: {e}")

    def sync_oversight_controller(self):
        """Syncs config oversight settings into OversightController and active KVManager."""
        ctrl = getattr(self, "oversight_controller", None)
        if ctrl is None:
            return
        ctrl.configure(
            serenity_mode=self.config.get("serenity_trim_oversight_mode", "off"),
            cecilia_slider=float(self.config.get("cecilia_hybrid_affect_slider", 0.0)),
            nonblocking=bool(self.config.get("trim_oversight_nonblocking", True)),
            persist_queue=bool(self.config.get("trim_queue_persist", True)),
            vault_manager=getattr(self, "vault_manager", None),
        )
        if getattr(self, "kv_manager", None) is not None:
            self.kv_manager.active_level = int(getattr(self, "active_persona_level", 3) or 3)
            self.kv_manager.oversight_controller = ctrl
            self.kv_manager.kv_trim_oversight_enabled = bool(self.config.get("kv_trim_oversight_enabled", False))

    def _toggle_archive_condensed_view(self):
        """Swaps Archive viewer between original .history and .condensed sidecar."""
        cur_path = self.history_state.get("current_path", "")
        if not cur_path:
            return
        orig_p = get_original_history_path(cur_path)
        cond_p = get_condensed_sidecar_path(orig_p)
        target = orig_p if is_condensed_sidecar(cur_path) else cond_p
        if target and os.path.isfile(target):
            self._load_selected_history(target)

    def _commit_archive_sidecar(self, orig_path: str, sidecar_path: str, extra_points=None):
        """Writes trimmed messages to sidecar_path (leaving original intact) after fail-closed backup."""
        if hasattr(self, "vault_manager") and hasattr(self.vault_manager, "backup_history_archive"):
            ok_bak, bak_info = self.vault_manager.backup_history_archive(orig_path)
        else:
            ok_bak, bak_info = self.backup_guard.backup_file(orig_path)
        if not ok_bak:
            raise RuntimeError(f"Backup failed; sidecar write aborted: {bak_info}")
        msgs = self.vault_manager.read_history_messages(orig_path) if hasattr(self, "vault_manager") else []
        ep = str(self.config.get("fluff_trim_endpoint", "")) or None
        try:
            from System.fluff_trimmer import trim_fluff as _trim
        except ImportError:
            from fluff_trimmer import trim_fluff as _trim
        ctrl = getattr(self, "oversight_controller", None)
        pinned = (ctrl.confidence_state.get_pinned_terms() if ctrl else []) + list(extra_points or [])
        new_msgs = []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            m_copy = dict(m)
            if m_copy.get("role") != "system" and isinstance(m_copy.get("content"), str):
                m_copy["content"] = _trim(m_copy["content"], endpoint=ep, improvement_points=pinned)
            new_msgs.append(m_copy)
        if hasattr(self, "vault_manager"):
            self.vault_manager.write_history_messages(sidecar_path, new_msgs)
        if hasattr(self, "_history_content_cache"):
            self._history_content_cache[sidecar_path] = new_msgs
        cur = self.history_state.get("current_path", "")
        if not cur or cur in (orig_p := orig_path, sidecar_path):
            self._load_selected_history(sidecar_path)

    def _condense_current_archive(self):
        """Condenses the currently open Archive file into a .condensed sidecar with fail-closed backup."""
        path = self.history_state.get("current_path")
        if not path or not os.path.exists(path):
            messagebox.showerror("Condense Archive", "No archive file selected.")
            return
        self.sync_oversight_controller()
        ctrl = getattr(self, "oversight_controller", None)
        if ctrl is None:
            messagebox.showerror("Condense Archive", "OversightController unavailable.")
            return
        orig_path = get_original_history_path(path)
        if not os.path.isfile(orig_path):
            orig_path = path
        sidecar_path = get_condensed_sidecar_path(orig_path)
        try:
            msgs = self.vault_manager.read_history_messages(orig_path) if hasattr(self, "vault_manager") else []
        except Exception as err:
            messagebox.showerror("Condense Archive", f"Could not read archive:\n{err}")
            return
        if not msgs:
            return

        ep = str(self.config.get("fluff_trim_endpoint", "")) or None
        try:
            from System.fluff_trimmer import trim_fluff as _trim
        except ImportError:
            from fluff_trimmer import trim_fluff as _trim

        fname = os.path.basename(orig_path)
        m_lvl = re.search(r"_lvls?([0-9_]+)", fname, re.IGNORECASE)
        file_lvls = [int(x) for x in m_lvl.group(1).split("_") if x.isdigit()] if m_lvl else []
        target_lvl = 7 if (7 in file_lvls or "cecilia" in fname.lower()) else (file_lvls[-1] if file_lvls else 3)

        # Backup original archive upfront (fail-closed)
        if hasattr(self, "vault_manager") and hasattr(self.vault_manager, "backup_history_archive"):
            ok_bak, bak_info = self.vault_manager.backup_history_archive(orig_path)
        else:
            ok_bak, bak_info = self.backup_guard.backup_file(orig_path)
        if not ok_bak:
            messagebox.showerror("Backup Failed", f"Archive condense aborted (fail-closed):\n{bak_info}")
            return

        raw_joined = "\n\n".join(f"[{m.get('role', 'user')}]: {m.get('content', '')}" for m in msgs if isinstance(m, dict))

        _res, verdict = ctrl.gate_text_trim(
            source_text=raw_joined,
            target_level=target_lvl,
            trimmer_fn=lambda s, improvement_points=None: _trim(s, endpoint=ep, improvement_points=improvement_points),
            backup_fn=None,
            on_commit=lambda _approved_text: self._commit_archive_sidecar(orig_path, sidecar_path),
            context_label=os.path.basename(orig_path),
            source_path=orig_path,
            sidecar_path=sidecar_path,
            backup_path=bak_info,
        )
        if verdict.queued:
            self.open_trim_oversight_queue()
        elif verdict.approved:
            messagebox.showinfo("Archive Condensed", f"{verdict.reason}\nSidecar: {os.path.basename(sidecar_path)}\nBackup: {bak_info}")
        else:
            messagebox.showwarning("Condense Aborted", f"Original archive preserved.\n{verdict.reason}")

    def open_trim_oversight_queue(self, parent_win=None):
        """Opens the non-blocking Trim Oversight Queue with on-demand 'Diff?' toggle."""
        ctrl = getattr(self, "oversight_controller", None)
        if ctrl is None:
            return
        try:
            from System.fluff_trimmer import trim_fluff as _trim
        except ImportError:
            from fluff_trimmer import trim_fluff as _trim
        ep = str(self.config.get("fluff_trim_endpoint", "")) or None

        parent = parent_win if (parent_win and parent_win.winfo_exists()) else getattr(self, "root", None)
        win = tk.Toplevel(parent)
        win.title("Trim Oversight Queue")
        win.geometry("680x480")
        win.config(bg=THEME["bg_color"])
        if parent:
            win.transient(parent)

        hdr = tk.Frame(win, bg=THEME["bg_color"], padx=10, pady=6)
        hdr.pack(fill=tk.X)
        c_val = ctrl.confidence_state.confidence_c
        tk.Label(
            hdr,
            text=f"🛡️ Non-Blocking Trim Oversight Queue | Cecilia Confidence Affect C = {c_val:.2f}",
            bg=THEME["bg_color"], fg=THEME["electric_blue"], font=self.fonts["bold"],
        ).pack(side=tk.LEFT)

        body = tk.Frame(win, bg=THEME["bg_color"], padx=10, pady=4)
        body.pack(fill=tk.BOTH, expand=True)

        def _render_queue():
            for child in body.winfo_children():
                child.destroy()
            pending = ctrl.list_pending()
            if not pending:
                tk.Label(body, text="No pending trim proposals.", bg=THEME["bg_color"], fg=THEME["fg_color"], font=self.fonts["ui_label"]).pack(pady=24)
                return

            for prop in pending:
                card = tk.LabelFrame(
                    body,
                    text=f"{prop.context_label} | Lvl {prop.target_level} | Savings: {prop.token_savings_pct()}% | Retention: {prop.retention_ratio:.0%}",
                    bg=THEME["bg_color"], fg=THEME["electric_blue"], font=self.fonts["ui_small"], padx=8, pady=6,
                )
                card.pack(fill=tk.X, pady=4)
                if prop.reviewer_notes:
                    tk.Label(card, text=f"Cecilia Note: {prop.reviewer_notes}", bg=THEME["bg_color"], fg="#00ffcc", font=self.fonts["ui_small"], anchor="w").pack(fill=tk.X)

                pts_var = tk.StringVar()
                pts_row = tk.Frame(card, bg=THEME["bg_color"])
                pts_row.pack(fill=tk.X, pady=3)
                tk.Label(pts_row, text="Improvement Points:", bg=THEME["bg_color"], fg=THEME["fg_color"], font=self.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 4))
                tk.Entry(pts_row, textvariable=pts_var, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=self.fonts["ui_small"]).pack(side=tk.LEFT, fill=tk.X, expand=True)

                diff_box = tk.Text(card, height=8, bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=self.fonts["log"], wrap=tk.NONE)
                diff_visible = [False]

                def _toggle_diff(p=prop, db=diff_box, dv=diff_visible):
                    if dv[0]:
                        db.pack_forget()
                        dv[0] = False
                    else:
                        db.config(state="normal")
                        db.delete("1.0", tk.END)
                        db.insert("1.0", p.get_diff())
                        db.config(state="disabled")
                        db.pack(fill=tk.X, pady=(4, 2))
                        dv[0] = True

                btn_row = tk.Frame(card, bg=THEME["bg_color"])
                btn_row.pack(fill=tk.X, pady=2)

                def _approve(pid=prop.proposal_id, pv=pts_var, p_obj=prop):
                    pts = [s.strip() for s in pv.get().split(";") if s.strip()]
                    if p_obj.on_commit is None and p_obj.source_path and p_obj.sidecar_path and os.path.isfile(p_obj.source_path):
                        p_obj.on_commit = lambda _t, op=p_obj.source_path, sp=p_obj.sidecar_path, extra=pts: self._commit_archive_sidecar(op, sp, extra_points=extra)
                    ctrl.resolve_proposal(pid, approved=True, improvement_points=pts)
                    _render_queue()

                def _retrim(pid=prop.proposal_id, pv=pts_var):
                    pts = [s.strip() for s in pv.get().split(";") if s.strip()]
                    ctrl.resolve_proposal(
                        pid,
                        approved=False,
                        improvement_points=pts,
                        trimmer_fn=lambda s, improvement_points=None: _trim(s, endpoint=ep, improvement_points=improvement_points),
                    )
                    _render_queue()

                def _reject(pid=prop.proposal_id, pv=pts_var):
                    pts = [s.strip() for s in pv.get().split(";") if s.strip()]
                    ctrl.resolve_proposal(pid, approved=False, improvement_points=pts, trimmer_fn=None)
                    _render_queue()

                tk.Button(btn_row, text="Diff?", command=_toggle_diff, bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=self.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=2)
                tk.Button(btn_row, text="✓ Approve", command=_approve, bg="#005533", fg="white", font=self.fonts["ui_small"], padx=6).pack(side=tk.RIGHT, padx=2)
                tk.Button(btn_row, text="↻ Re-Trim w/ Points", command=_retrim, bg=THEME["widget_bg_color"], fg="#ffcc00", font=self.fonts["ui_small"], padx=6).pack(side=tk.RIGHT, padx=2)
                tk.Button(btn_row, text="✗ Reject", command=_reject, bg="#550000", fg="white", font=self.fonts["ui_small"], padx=6).pack(side=tk.RIGHT, padx=2)

        _render_queue()

    def clear_chat_ui(self, preserve_pending=True):
        try:
            _bt = getattr(self, "budget_tracker", None)
            if _bt is not None and hasattr(_bt, "set_live_prompt_tokens"):
                _bt.set_live_prompt_tokens(0)
        except Exception:
            pass
        # Clear the Pinned Prompt
        prompt_display = getattr(self, 'prompt_display', None)
        if prompt_display is not None and prompt_display.winfo_exists():
            prompt_display.pack_forget()
            prompt_display.config(state='normal')
            prompt_display.delete("1.0", tk.END)
            prompt_display.config(state='disabled')
            
        # Clear the AI Output
        if hasattr(self, 'chat_history') and self.chat_history:
            try:
                if self.chat_history.winfo_exists():
                    self.chat_history.config(state='normal')
                    self.chat_history.delete('1.0', tk.END)
                    
                    # If we have a pending task with a user message, preserve its display during loading
                    if preserve_pending and getattr(self, 'pending_task', None) and isinstance(self.pending_task, dict):
                        p_msg = self.pending_task.get("message", "")
                        if p_msg:
                            self.chat_history.insert(tk.END, f"\nPrompt: {p_msg}\n", ("user",))
                            
                    self.chat_history.config(state='disabled')
                    self.state["response_started"] = False
                    self.state["current_think_block_id"] = None
                    self.state["current_think_tag"] = None
                    self.state["current_think_btn"] = None
                    self.state["current_visible_segment_start"] = None
                    self.state["thought_streamed"] = False
                    self.state["tool_calls_rendered"] = False
                    self._dmn_turn_tool_records = []
                    for _mk in ("last_chronological_end", "last_tool_call_end", "response_start", "user_prompt_end"):
                        try:
                            self.chat_history.mark_unset(_mk)
                        except Exception:
                            pass
            except tk.TclError: pass
        if hasattr(self, "_dropdown_store"):
            self._dropdown_store.clear()
            
        # Tab-aware History frame handling
        if getattr(self, 'active_tab', 'active') == 'history':
            if hasattr(self, 'history_menu_frame') and self.history_menu_frame:
                if not self.history_menu_frame.winfo_viewable():
                    self.history_menu_frame.pack(side=tk.TOP, fill="both", expand=True, padx=2, pady=2)
                self._render_history_menu()
        else:
            if hasattr(self, 'history_menu_frame') and self.history_menu_frame:
                self.history_menu_frame.pack_forget()
            if hasattr(self, 'chat_history') and self.chat_history and not self.chat_history.winfo_viewable():
                self.chat_history.pack(side=tk.TOP, fill="both", expand=True, padx=2, pady=0)

    def _setup_logs_and_stats(self):
        if self.right_panel is None: return
        self.log_container = tk.Frame(self.right_panel, bg=THEME["bg_color"])
        self.log_container.grid_rowconfigure(1, weight=1); self.log_container.grid_columnconfigure(0, weight=1)
        
        header = tk.Frame(self.log_container, bg=THEME["bg_color"])
        self.log_header_frame = header
        header.grid(row=0, column=0, sticky="ew")
        self.log_header_label = tk.Label(header, text="Backend Logs", font=self.fonts["italic"], bg=THEME["bg_color"], fg=THEME["electric_blue"])
        self.log_header_label.pack(side=tk.LEFT)
        
        self.self_analysis_btn = tk.Label(header, text="🔍", font=self.fonts["log_bold"], bg=THEME["bg_color"], fg=THEME["electric_blue"], cursor="hand2")
        self.self_analysis_btn.pack(side=tk.LEFT, padx=(12, 6))
        self.self_analysis_btn.bind("<Button-1>", lambda e: self._run_self_analysis())
        ToolTip(self.self_analysis_btn, "Run Serenity Self-Analysis diagnosis.", app=self)
        
        self.lock_logout_btn = tk.Label(header, text="🔒", font=self.fonts["log_bold"], bg=THEME["bg_color"], fg=THEME["electric_blue"], cursor="hand2")
        self.lock_logout_btn.pack(side=tk.LEFT, padx=6)
        self.lock_logout_btn.bind("<Button-1>", lambda e: self.lock_and_logout())
        ToolTip(self.lock_logout_btn, "Lock & Logout active user profile.", app=self)
        
        # High-DPI dynamic sizing for backend log switch (Subagents | Thought | Tools | Errors | Diag)
        scale_ratio = max(getattr(self, 'scale_factor', 1.0), getattr(self, '_window_scale_factor', 1.0), float(self.config.get("text_scale", 100) or 100) / 100.0)
        self._log_slot_w = max(34, int(32 * scale_ratio))
        self._log_canv_h = max(28, int(26 * scale_ratio))
        self._log_canv_w = 5 * self._log_slot_w + 4

        self.log_switch_canvas = tk.Canvas(header, width=self._log_canv_w, height=self._log_canv_h, bg=THEME["bg_color"], highlightthickness=0)
        self.log_switch_canvas.pack(side=tk.RIGHT, padx=(4, 6))
        ToolTip(self.log_switch_canvas, "Switch Backend Logs: Subagents (🤖) | Thought (🗨) | Tools (🛠) | Errors (⚠) | Diagnostics (🔍)", app=self)
        
        self.clear_log_btn = tk.Label(header, text="🗑", font=self.fonts["log"], bg=THEME["bg_color"], fg=THEME["electric_blue"], cursor="hand2")
        self.clear_log_btn.pack(side=tk.RIGHT, padx=(6, 4))
        self.clear_log_btn.bind("<Button-1>", self._clear_active_log)
        if self.log_switch_canvas is not None:
            sw = self._log_slot_w
            ch = self._log_canv_h
            cw = self._log_canv_w
            self.log_switch_canvas.create_rectangle(2, 2, cw - 2, ch - 2, outline=THEME["electric_blue"], width=2, fill=THEME["widget_bg_color"])
            self.switch_knob = int(self.log_switch_canvas.create_rectangle(2 + sw, 2, 2 + sw * 2, ch - 2, fill=THEME["electric_blue"]))
            icon_font = self.fonts.get("ui_small", self.fonts.get("log", None))
            y_mid = ch // 2
            self._log_switch_icon_ids = {}
            for _idx, (_vkey, _icon) in enumerate([
                ("subagent", "🤖"),
                ("thought", "🗨"),
                ("tool", "🛠"),
                ("error", "⚠"),
                ("diag", "🔍"),
            ]):
                _iid = self.log_switch_canvas.create_text(
                    2 + _idx * sw + sw // 2,
                    y_mid,
                    text=_icon,
                    fill=THEME["bg_color"] if _vkey == "thought" else THEME["electric_blue"],
                    font=icon_font,
                )
                self._log_switch_icon_ids[_vkey] = _iid
            self.log_switch_canvas.bind("<Button-1>", self._flip_log_view)

        self.log_frame = tk.Frame(self.log_container, bg=THEME["bg_color"])
        self.log_frame.grid(row=1, column=0, sticky="nsew")
        self.log_frame.grid_rowconfigure(0, weight=1); self.log_frame.grid_columnconfigure(0, weight=1)

        self.subagent_log = scrolledtext.ScrolledText(self.log_frame, font=self.fonts["log"], bg=THEME["widget_bg_color"], fg="#7dd3fc", relief=tk.FLAT)
        self.subagent_log.grid(row=0, column=0, sticky="nsew")
        self.subagent_log.tag_config("subagent_hdr", foreground=THEME["electric_blue"], font=self.fonts["log_bold"])
        self.subagent_log.tag_config("subagent_body", foreground="#c8e6ff")
        self.subagent_log.tag_config("subagent_warn", foreground="#ffaa44")
        self.subagent_log.grid_remove()

        self.thought_log = scrolledtext.ScrolledText(self.log_frame, font=self.fonts["log"], bg=THEME["widget_bg_color"], fg="#cccccc", relief=tk.FLAT)
        self.thought_log.grid(row=0, column=0, sticky="nsew")
        self.thought_log.tag_config("stdout", foreground="#cccccc")
        self.thought_log.tag_config("system", foreground=THEME["electric_blue"], font=self.fonts["log_bold"])
        
        self.error_log = scrolledtext.ScrolledText(self.log_frame, font=self.fonts["log"], bg=THEME["widget_bg_color"], fg="#ff8a8a", relief=tk.FLAT)
        self.error_log.grid(row=0, column=0, sticky="nsew")
        self.error_log.tag_config("stderr", foreground="#ff8a8a")
        self.error_log.grid_remove()

        self.tool_log = scrolledtext.ScrolledText(self.log_frame, font=self.fonts["log"], bg=THEME["widget_bg_color"], fg="#00ffcc", relief=tk.FLAT)
        self.tool_log.grid(row=0, column=0, sticky="nsew")
        self.tool_log.grid_remove()
        
        self.diag_log = scrolledtext.ScrolledText(self.log_frame, font=self.fonts["log"], bg=THEME["widget_bg_color"], fg="#ffa500", relief=tk.FLAT)
        self.diag_log.grid(row=0, column=0, sticky="nsew")
        self.diag_log.tag_config("diag", foreground="#ffa500")
        self.diag_log.grid_remove()
        
        self.stats_frame = tk.Frame(self.log_container, bg=THEME["widget_bg_color"])
        if self.stats_frame is not None:
            self.stats_frame.grid(row=2, column=0, sticky="nsew", pady=4)
        self.stats_labels = {}
        self.stats_row_frames = []
        self.stats_title_labels = []
        
        # Grid Layout: Left Column (GPU/VRAM) | Right Column (System/CPU)
        stats_to_show = [
            ("GPU Use", "GPU Use"), ("CPU", "CPU Use"),
            ("VRAM", "VRAM"), ("Total VRAM", "Total VRAM"),
            ("Shared VRAM", "Shared VRAM"), ("RAM", "Total RAM"),
            ("GPU Temp", "GPU Temp"), ("CPU Temp", "CPU Temp"),
            ("Power", "GPU Power"), ("CPU Power", "CPU Power")
        ] if SYSTEM_MONITOR_LOADED else [("CPU", "CPU"), ("RAM", "RAM")]
        
        for i, (key, label) in enumerate(stats_to_show):
            row = i // 2
            col = i % 2
            f = tk.Frame(self.stats_frame, bg=THEME["widget_bg_color"])
            f.grid(row=row, column=col, sticky="ew", padx=6, pady=1)
            self.stats_frame.columnconfigure(col, weight=1)
            self.stats_row_frames.append(f)
            
            lbl_title = tk.Label(f, text=f"{label}:", bg=THEME["widget_bg_color"], fg=THEME["fg_color"], font=self.fonts["stats"])
            lbl_title.pack(side=tk.LEFT)
            self.stats_title_labels.append(lbl_title)

            self.stats_labels[key] = tk.Label(f, text="N/A", bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=self.fonts["stats_bold"])
            self.stats_labels[key].pack(side=tk.RIGHT)
        
        if not SYSTEM_MONITOR_LOADED: self.stats_frame.grid_remove()

        # Fix Grid Weights: Row 1 (Logs) should grow, not Row 0 (Header)
        self.log_container.rowconfigure(0, weight=0)
        self.log_container.rowconfigure(1, weight=1)
        self.log_container.columnconfigure(0, weight=1)

        # Single-line Token / Context readout between GPU/CPU stats & Avatar (expands on long hover)
        self._budget_bar_expanded = False
        self._budget_expand_after = None
        self._budget_collapse_after = None
        self._budget_tick_after = None
        self.budget_bar_frame = tk.Frame(
            self.right_panel,
            bg=THEME["widget_bg_color"],
            highlightthickness=1,
            highlightbackground=THEME["electric_blue"],
        )
        self.budget_bar_label = tk.Label(
            self.budget_bar_frame,
            text="Tok: 0/5.0M (0.0%) | Ctx: ~0/32.8k (0.0%)",
            font=self.fonts["stats"],
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            anchor="w",
            padx=6,
            pady=2,
            cursor="hand2",
        )
        self.budget_bar_label.pack(fill=tk.X)
        self.budget_detail_label = tk.Label(
            self.budget_bar_frame,
            text="",
            font=self.fonts["stats"],
            bg=THEME["widget_bg_color"],
            fg=THEME["fg_color"],
            anchor="w",
            justify=tk.LEFT,
            padx=6,
            pady=3,
        )
        self.budget_bar_window_item = self.right_panel.create_window(
            0, 0, window=self.budget_bar_frame, anchor="n"
        )
        for _bw in (self.budget_bar_frame, self.budget_bar_label, self.budget_detail_label):
            _bw.bind("<Enter>", self._on_budget_enter)
            _bw.bind("<Leave>", self._on_budget_leave)
            _bw.bind("<Button-1>", self._toggle_budget_bar)
        if getattr(self, "root", None) is not None:
            try:
                self._budget_tick_after = self.root.after(800, self._tick_budget_bar)
            except Exception:
                pass

    def _on_budget_enter(self, _event=None):
        root = getattr(self, "root", None)
        if root is None:
            return
        if getattr(self, "_budget_collapse_after", None) is not None:
            try:
                root.after_cancel(self._budget_collapse_after)
            except Exception:
                pass
            self._budget_collapse_after = None
        if not getattr(self, "_budget_bar_expanded", False) and getattr(self, "_budget_expand_after", None) is None:
            try:
                self._budget_expand_after = root.after(650, self._expand_budget_bar)
            except Exception:
                pass

    def _on_budget_leave(self, _event=None):
        root = getattr(self, "root", None)
        if root is None:
            return
        if getattr(self, "_budget_expand_after", None) is not None:
            try:
                root.after_cancel(self._budget_expand_after)
            except Exception:
                pass
            self._budget_expand_after = None
        if getattr(self, "_budget_collapse_after", None) is not None:
            try:
                root.after_cancel(self._budget_collapse_after)
            except Exception:
                pass
        try:
            self._budget_collapse_after = root.after(160, self._collapse_budget_bar)
        except Exception:
            pass

    def _expand_budget_bar(self):
        self._budget_expand_after = None
        if getattr(self, "_budget_bar_expanded", False):
            return
        detail = getattr(self, "budget_detail_label", None)
        if detail is None:
            return
        self._budget_bar_expanded = True
        tracker = getattr(self, "budget_tracker", None)
        if tracker is not None and hasattr(tracker, "expanded_lines"):
            try:
                detail.config(text=tracker.expanded_lines(self))
            except Exception:
                pass
        else:
            detail.config(text="Budget tracker unavailable.")
        try:
            detail.pack(fill=tk.X)
            if self.right_panel is not None and self.budget_bar_window_item is not None:
                self.right_panel.lift(self.budget_bar_window_item)
        except Exception:
            pass

    def _collapse_budget_bar(self):
        self._budget_collapse_after = None
        if not getattr(self, "_budget_bar_expanded", False):
            return
        self._budget_bar_expanded = False
        detail = getattr(self, "budget_detail_label", None)
        if detail is not None:
            try:
                detail.pack_forget()
            except Exception:
                pass

    def _toggle_budget_bar(self, _event=None):
        if getattr(self, "_budget_bar_expanded", False):
            self._collapse_budget_bar()
        else:
            self._expand_budget_bar()

    def _tick_budget_bar(self):
        self._budget_tick_after = None
        frame = getattr(self, "budget_bar_frame", None)
        lbl = getattr(self, "budget_bar_label", None)
        detail = getattr(self, "budget_detail_label", None)
        if frame is None or lbl is None:
            return
        try:
            if not frame.winfo_exists():
                return
        except Exception:
            return
        try:
            tracker = getattr(self, "budget_tracker", None)
            if tracker is not None and hasattr(tracker, "compact_line"):
                text, warn = tracker.compact_line(self)
                lbl.config(
                    text=text,
                    fg=THEME.get("accent_highlight", "#ff8800") if warn else THEME.get("fg_color", "#ffaa44"),
                )
                if getattr(self, "_budget_bar_expanded", False) and detail is not None and hasattr(tracker, "expanded_lines"):
                    detail.config(text=tracker.expanded_lines(self))
            else:
                lbl.config(text="Tok: tracker unavailable")
        except Exception:
            pass
        root = getattr(self, "root", None)
        if root is not None:
            try:
                if frame.winfo_exists():
                    self._budget_tick_after = root.after(1000, self._tick_budget_bar)
            except Exception:
                pass

    def _flip_log_view(self, e):
        canvas_sw = self.log_switch_canvas
        if canvas_sw is None: return
        
        sw = getattr(self, '_log_slot_w', 34)
        slot_idx = min(4, max(0, int((e.x - 2) // sw)))
        target_map = ["subagent", "thought", "tool", "error", "diag"]
        target = target_map[slot_idx]
        self.state["log_view"] = target
        
        # UI Update Logic
        if getattr(self, "subagent_log", None) is not None: self.subagent_log.grid_remove()
        if self.thought_log is not None: self.thought_log.grid_remove()
        if self.tool_log is not None: self.tool_log.grid_remove()
        if self.error_log is not None: self.error_log.grid_remove()
        if self.diag_log is not None: self.diag_log.grid_remove()
        if self.stats_frame is not None: self.stats_frame.grid_remove()
        
        if target == "subagent":
            if getattr(self, "subagent_log", None) is not None: self.subagent_log.grid()
        elif target == "thought":
            if self.thought_log is not None: self.thought_log.grid()
        elif target == "tool":
            if self.tool_log is not None: self.tool_log.grid()
        elif target == "error":
            if self.error_log is not None: self.error_log.grid()
        elif target == "diag":
            if self.diag_log is not None: self.diag_log.grid()
            if self.stats_frame is not None: self.stats_frame.grid()
            
        knob = self.switch_knob
        if knob is not None:
            try:
                canvas_sw.moveto(knob, 2 + slot_idx * sw, 2)
                canvas_sw.itemconfig(knob, fill=THEME["electric_blue"])
                icon_map = getattr(self, "_log_switch_icon_ids", None) or {}
                if icon_map:
                    for vkey, item_id in icon_map.items():
                        canvas_sw.itemconfig(item_id, fill=THEME["bg_color"] if target == vkey else THEME["electric_blue"])
                else:
                    for idx, item_id in enumerate((3, 4, 5, 6), start=1):
                        canvas_sw.itemconfig(item_id, fill=THEME["bg_color"] if slot_idx == idx else THEME["electric_blue"])
            except Exception: pass

    def _clear_active_log(self, e=None):
        target = self.state.get("log_view", "thought")
        widget = getattr(self, f"{target}_log", None)
        if widget:
            try:
                state = widget.cget("state")
                if state != "normal":
                    widget.config(state="normal")
                widget.delete("1.0", tk.END)
                if state != "normal":
                    widget.config(state=state)
            except Exception:
                pass

    def _animate_text_fade(self, tag, start_color, end_color, steps=20, current=0):
        if current > steps: return
        color = self._lerp_color(start_color, end_color, current / steps)
        try:
            if self.chat_history is not None:
                self.chat_history.tag_config(tag, foreground=color)
            self.root.after(20, lambda *args: self._animate_text_fade(tag, start_color, end_color, steps, current + 1))
        except: pass

    def _lerp_color(self, c1, c2, t):
        """Linearly interpolate between two hex colors."""
        try:
            def to_rgb(c):
                # Handle hex or color name
                rgb = self.root.winfo_rgb(c)
                return (rgb[0]//256, rgb[1]//256, rgb[2]//256)
            
            r1, g1, b1 = to_rgb(c1)
            r2, g2, b2 = to_rgb(c2)
            
            r = int(r1 + (r2 - r1) * t)
            g = int(g1 + (g2 - g1) * t)
            b = int(b1 + (b2 - b1) * t)
            
            return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"
        except:
            return c2 # Fallback to target color on error

    def _animate_avatar_crossfade(self, start_key, end_key, steps=15, current=0):
        canvas_idx = self.right_panel
        img_item = self.avatar_image_item
        if current > steps:
            if canvas_idx is not None and img_item is not None and end_key in self.avatar_states:
                canvas_idx.itemconfig(img_item, image=self.avatar_states[end_key])
            return

        alpha = current / steps
        try:
            img1 = self.avatar_pil_images.get(start_key)
            img2 = self.avatar_pil_images.get(end_key)
            if Image is not None and ImageTk is not None and img1 is not None and img2 is not None:
                blended = Image.blend(img1, img2, alpha)
                tk_img = ImageTk.PhotoImage(blended)
                if canvas_idx is not None and img_item is not None:
                    canvas_idx.itemconfig(img_item, image=tk_img)
                self.current_trans_img = tk_img # Keep ref
            self.root.after(20, lambda *args: self._animate_avatar_crossfade(start_key, end_key, steps, current + 1))
        except: pass

    # ================= LOGIC & OPERATIONS =================
    def _drain_process_queue(self):
        """Flushes stale worker messages from the queue to prevent cross-session congestion."""
        try:
            while not self.process_queue.empty():
                item = self.process_queue.get_nowait()
                if isinstance(item, dict) and item.get("status") == "load_success":
                    stale_model = item.get("model")
                    if stale_model is not None and stale_model is not getattr(self, "model", None):
                        ChatbotApp._close_model_instance(stale_model)
                self.process_queue.task_done()
        except Exception:
            pass

    def _cancel_active_tools(self):
        """Signal cooperative tool cancellation and terminate active tool subprocess trees."""
        c_ev = getattr(self, "tool_cancel_event", None)
        if c_ev is not None:
            c_ev.set()
        lock = getattr(self, "_active_tool_procs_lock", None)
        procs_set = getattr(self, "_active_tool_procs", None)
        procs = []
        if procs_set is not None:
            if lock is not None:
                with lock:
                    procs = list(procs_set)
            else:
                procs = list(procs_set)
        for p in procs:
            try:
                if os.name == "nt" and getattr(p, "pid", None):
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(p.pid)],
                        capture_output=True,
                        timeout=2,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
            except Exception:
                pass
            try:
                p.kill()
            except Exception:
                pass
        dw = getattr(self, "diffusion_wrapper", None)
        if dw is not None and getattr(dw, "process", None) is not None:
            try:
                dw.process.terminate()
                dw.process.kill()
            except Exception:
                pass
        for ev in list(getattr(self, "_active_confirm_events", None) or ()):
            try:
                ev.set()
            except Exception:
                pass

    def _execute_tool_cancellable(self, call_name: str, args: Dict[str, Any]):
        """Execute a tool call while polling tool_cancel_event / stop_process every 50ms."""
        state_d = getattr(self, "state", None)
        prev_phase = state_d.get("active_phase") if isinstance(state_d, dict) else None
        prev_tool = state_d.get("active_tool_name") if isinstance(state_d, dict) else None
        if isinstance(state_d, dict):
            state_d["active_phase"] = "tool_call"
            state_d["active_tool_name"] = call_name

        done_ev = threading.Event()
        box = {"obs": None, "err": None}

        def _worker():
            try:
                box["obs"] = self.tool_registry.execute(call_name, args)
            except Exception as exc:
                box["err"] = exc
            finally:
                done_ev.set()

        t = threading.Thread(target=_worker, name=f"tool-{call_name}", daemon=True)
        t.start()
        try:
            while not done_ev.wait(0.05):
                c_ev = getattr(self, "tool_cancel_event", None)
                s_ev = getattr(self, "stop_process", None)
                if (c_ev is not None and c_ev.is_set() is True) or (s_ev is not None and s_ev.is_set() is True):
                    self._cancel_active_tools()
                    done_ev.wait(0.25)
                    return (
                        f"[TOOL HALTED BY USER: Tool '{call_name}' was stopped by user. "
                        "Do not retry this stuck tool; continue your response with available information.]",
                        True,
                    )
            if box["err"] is not None:
                raise box["err"]
            return box["obs"], False
        finally:
            if isinstance(state_d, dict):
                state_d["active_phase"] = prev_phase or "generating"
                state_d["active_tool_name"] = prev_tool

    def halt_process(self, force_off: bool = False):
        if self.state.get("running"):
            halt_mode = "off" if force_off else str(self.config.get("halt_behavior_mode", "off") or "off").strip().lower()
            if halt_mode not in ("off", "wrapup", "autocont", "respond"):
                halt_mode = "off"
            if (
                not force_off
                and halt_mode != "off"
                and self.state.get("active_phase") != "tool_call"
                and self.state.get("soft_halt_mode")
            ):
                self._log_and_display("Halt pressed again during soft-halt -> forcing hard stop (off)...")
                halt_mode = "off"

            if halt_mode == "autocont":
                has_active_tool = (
                    self.state.get("active_phase") == "tool_call"
                    or bool(getattr(self, "_active_tool_procs", None))
                )
                if has_active_tool:
                    self._log_and_display("Halt (autocont): stopping stuck tool call & resuming generation...")
                    self._cancel_active_tools()
                    return
                self._log_and_display("Halt (autocont): interrupting current pass & auto-continuing...")
                self.state["soft_halt_mode"] = "autocont"
                if getattr(self, "soft_halt_event", None) is not None:
                    self.soft_halt_event.set()
                return

            if halt_mode in ("wrapup", "respond"):
                self._log_and_display(f"Halt ({halt_mode}): {'wrapping up' if halt_mode == 'wrapup' else 'skipping to final response'}...")
                self._cancel_active_tools()
                self.state["soft_halt_mode"] = halt_mode
                if getattr(self, "soft_halt_event", None) is not None:
                    self.soft_halt_event.set()
                return

            self._log_and_display(f"Halt triggered ({halt_mode})...")
            self._cancel_active_tools()
            self.stop_process.set()
            self.state["was_halted"] = True
            self.state["running"] = False
            self.state["soft_halt_mode"] = None
            self.set_ui_state(model_loaded=True, generating=False)
            if self.thinking_display and self.thinking_display.winfo_exists():
                self.thinking_display.stop()
        self.state.pop("active_subagent", None)
        if self.text_buffer:
            self._update_ai_message(self.text_buffer)
            self.text_buffer = ""
        if self.thought_stream_buffer:
            self._update_thought_dropdown(self.thought_stream_buffer)
            self.thought_stream_buffer = ""
        self._drain_process_queue()
        # Prompt & Progress Preservation Guard: ensure halted turn is never lost
        try:
            if getattr(self, "last_user_message", None):
                last_u = str(self.last_user_message).strip()
                if last_u and hasattr(self, "messages") and isinstance(self.messages, list):
                    already_in_hist = False
                    if self.messages and self.messages[-1].get("role") == "user" and self.messages[-1].get("content") == last_u:
                        already_in_hist = True
                    elif len(self.messages) >= 2 and self.messages[-2].get("role") == "user" and self.messages[-2].get("content") == last_u:
                        already_in_hist = True
                    if not already_in_hist:
                        ai_text = ""
                        if hasattr(self, "chat_history") and self.chat_history:
                            try:
                                p_start = self.chat_history.index("response_start") if "response_start" in self.chat_history.mark_names() else self.state.get("response_start_idx")
                                if p_start:
                                    ai_text = self.chat_history.get(p_start, tk.END).strip()
                                    lead = f"{self._get_persona_label()}:"
                                    if ai_text.startswith(lead):
                                        ai_text = ai_text[len(lead):].strip()
                            except Exception:
                                pass
                        if not ai_text:
                            ai_text = "[Halted by user]"
                        self.messages.extend([
                            {"role": "user", "content": re.sub(r"\n{3,}", "\n\n", str(last_u)).strip()},
                            {"role": "assistant", "content": re.sub(r"\n{3,}", "\n\n", str(ai_text)).strip()}
                        ])
                        if self.config.get("history_autosave_mode", "End") == "End" and hasattr(self, "save_history"):
                            self.save_history()
        except Exception as _halt_save_err:
            print(f"[HALT] Progress commit notice: {_halt_save_err}")


    def _sync_deep_cook_ui(self):
        """Centralized source of truth for the Deep Cook button appearance."""
        if not hasattr(self, 'deep_thought_button') or self.deep_thought_button is None:
            return
            
        is_on = self.state.get("deep_cook", False)
        behavior = self.state.get("deep_cook_behavior", "toggle")
        
        if behavior == "oneshot":
            # In oneshot mode, the button is a standard trigger, not a toggle
            self.deep_thought_button.config(text="Deep\nCook", bg=THEME["button_bg_color"])
        else:
            # In toggle mode, reflect the active/inactive state
            bg = "#280064" if is_on else THEME["button_bg_color"]
            self.deep_thought_button.config(text=f"Deep Cook:\n{'ON' if is_on else 'OFF'}", bg=bg)
        
        # Ensure the persona label reflects the current mode
        if hasattr(self, 'update_persona_display'):
            self.update_persona_display()

    def toggle_deep_cook_mode(self):
        btn_deep = self.deep_thought_button
        if self.state["deep_cook_behavior"] == "toggle":
            self.state["deep_cook"] = not self.state["deep_cook"]
            is_on = self.state["deep_cook"]
            self._sync_deep_cook_ui()
            self._log_and_display(f"Deep Cook {'ENABLED' if is_on else 'DISABLED'}")
            
            # Strict Override
            if not self.state.get("staged_multimodal"):
                if is_on:
                    if self.model_paths.get("deep_cook"):
                        self.model_swap(target_tier="deep_cook")
                    elif self.model is not None:
                        self._log_and_display("Deep Cook active (using current model)")
                    else:
                        self.model_swap(target_tier="deep_cook")
                else:
                    slider = self.depth_slider
                    if slider is not None:
                        level = int(slider.get())
                        tier_map = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
                        target_tier = tier_map.get(level, "low")
                        self.model_swap(target_level=level, target_tier=target_tier)
        else:
            if self.state.get("staged_multimodal"):
                self.initiate_vision_deep_cook()
            else:
                self.send_deep_cook_message()

    def initiate_vision_deep_cook(self):
        """Triggers in-depth multimodal analysis."""
        if self.state["running"]: return
        
        staged = self.state["staged_multimodal"]
        if not staged: return
        
        ui_input = self.user_input
        if ui_input is None: return
        user_msg = ui_input.get("1.0", tk.END).strip()
        if not user_msg: user_msg = "Perform an in-depth analysis of this media."
        
        if VisionHandler is None:
            messagebox.showerror("Error", "Vision handler is not available.")
            return
        final_query = VisionHandler.prepare_vision_query(user_msg, is_deep_cook=True)
        
        # Dual-VLM routing (Video vs Image)
        staged_type = staged.get("type", "image") if isinstance(staged, dict) else "image"
        target_tier = "vision_video_deep" if staged_type == "video" else "vision_multimodal"
            
        self.state["last_vision_intent"] = target_tier
        
        if self.current_model_tier != target_tier:
            if not self.model_paths.get(target_tier):
                messagebox.showerror("Error", f"Vision model for {target_tier} not set!")
                return
            self._log_and_display(f"Switching to Deep Vision Core...")
            self.pending_task = {"type": "vision_deep", "message": final_query, "staged": staged}
            self.model_swap(target_tier=target_tier)
            return

        self._execute_vision_deep_cook(staged, final_query)



    def _execute_vision_deep_cook(self, staged, user_msg):
        ui_input = self.user_input
        if ui_input is not None:
            ui_input.delete("1.0", tk.END)
        self._display_user_message("[Deep Vision] Running in-depth analysis...")
        
        vision_model = self.model_paths.get(f"vision_{staged['type']}")
        model_name = os.path.basename(vision_model) if vision_model else "No Model Set"
        
        print(f"[SYSTEM] In-depth Vision analysis activated for: {staged['path']}")
        print(f"[SYSTEM] Model: {model_name}")
        print(f"[SYSTEM] User Query: {user_msg}")
        
        # Multi-step simulation in logs
        self._log_and_display("Beginning Multi-Step Vision Reasoning...")
        
        queue = self.state.get("processing_queue", [])
        if not queue: queue = [staged["path"]]
        
        threading.Thread(target=self._vision_deep_worker, args=(staged, user_msg), daemon=True).start()
        ChatbotApp._schedule_queue_poll(self, 100)

    def _vision_deep_worker(self, staged, user_msg):
        """Simulation of deep vision steps for Auditor."""
        try:
            steps = ["Segmentating Scene...", "Extracting Features...", "Cross-Referencing Context...", "Synthesizing Logical Narrative..."]
            for step in steps:
                time.sleep(1)
                self.process_queue.put({"status": "thinking_status", "content": f"Thinking... ({step})"})
                self.process_queue.put({"status": "log_update", "content": f"\n[AUDITOR] {step}\n"})
            
            # Final result stub (real inference could go here if model is capable)
            self.process_queue.put({"status": "success", "content": f"Grandmaster Audit of {staged['path']} complete.\n[Audit Log]: {user_msg[:60]}..."})
            
            # Dual-VLM: "Execute analysis, then immediately offload the vision model"
            self.process_queue.put({"status": "vision_oneshot_finish"})
        except Exception as e:
            self.process_queue.put({"status": "error", "content": str(e)})

    def _is_native_encoder_decoder_model(self, model_path=None):
        """Detects if model utilizes unified native encoder/decoder multimodal architecture (e.g. 12B) without external mmproj."""
        m_path = model_path or getattr(self, "model_path", None)
        if not m_path:
            return False
        m_lower = os.path.basename(m_path).lower()
        return "12b" in m_lower

    def _find_projector_for_model(self, model_path=None, interactive=False):
        """
        Intelligent lookup for multimodal vision/audio projectors (.mmproj).
        1. Checks persistent user mmproj_mapping in app.config.
        2. Scans adjacent directory for exact or family-matching projector.
        3. Validates model parameter size tags (e.g. 12B vs E4B) to avoid loading mismatched dimensions.
        4. Provides an interactive file selector fallback (identical to MTP Drafter Registration).
        """
        m_path = model_path or self.model_path
        if not m_path:
            return None
        norm_main = os.path.normcase(os.path.abspath(m_path))
        
        # 1. Persistent mmproj mapping
        mmproj_mapping = self.config.setdefault("mmproj_mapping", {})
        if m_path in mmproj_mapping and os.path.exists(mmproj_mapping[m_path]):
            cand = mmproj_mapping[m_path]
            if os.path.normcase(os.path.abspath(cand)) != norm_main:
                return cand
            else:
                del mmproj_mapping[m_path]
                self.config["mmproj_mapping"] = mmproj_mapping
                if hasattr(self, 'save_config'):
                    self.save_config()

        # 2. Native encoder/decoder architecture bypass (e.g. 12B)
        if hasattr(self, "_is_native_encoder_decoder_model") and self._is_native_encoder_decoder_model(m_path):
            return None

        # 2. Check explicit vision tier projector configs if current tier matches
        target_v_tier = f"vision_{self.current_model_tier}" if hasattr(self, 'current_model_tier') and self.current_model_tier else "vision_multimodal"
        explicit_tier_p = self.model_paths.get(f"{target_v_tier}_projector")
        if explicit_tier_p and os.path.exists(explicit_tier_p):
            return explicit_tier_p

        # 3. Model directory scan (Same Directory) - strictly search for adjacent .mmproj files
        model_dir = os.path.dirname(m_path)
        if os.path.exists(model_dir):
            for f in os.listdir(model_dir):
                fl = f.lower()
                if fl.endswith(".mmproj") or fl.endswith(".mmproj.gguf") or ("mmproj" in fl and fl.endswith(".gguf")):
                    cand_path = os.path.join(model_dir, f)
                    if os.path.normcase(os.path.abspath(cand_path)) != norm_main:
                        mmproj_mapping[m_path] = cand_path
                        self.config["mmproj_mapping"] = mmproj_mapping
                        if hasattr(self, 'save_config'):
                            self.save_config()
                        return cand_path

        # 4. Smart Model Family / Size Matching across Models Directory
        m_basename = os.path.basename(m_path).lower()
        size_tags = []
        for tag in ["e2b", "e4b", "26b-a4b", "26b", "a4b", "12b", "27b", "7b", "8b", "2b", "4b", "3b"]:
            if tag in m_basename or tag in model_dir.lower():
                size_tags.append(tag)
                break
        
        models_root = os.path.dirname(model_dir) if os.path.basename(model_dir) in ["12B", "26B-A4B", "E2B", "E4B", "mobile"] else model_dir
        if os.path.exists(models_root):
            for root_dir, dirs, files in os.walk(models_root):
                for f in files:
                    fl = f.lower()
                    if fl.endswith(".mmproj") or fl.endswith(".mmproj.gguf") or ("mmproj" in fl and fl.endswith(".gguf")):
                        cand_path = os.path.join(root_dir, f)
                        cand_low = cand_path.lower()
                        if os.path.normcase(os.path.abspath(cand_path)) != norm_main:
                            if size_tags:
                                if any(t in cand_low for t in size_tags):
                                    mmproj_mapping[m_path] = cand_path
                                    self.config["mmproj_mapping"] = mmproj_mapping
                                    if hasattr(self, 'save_config'):
                                        self.save_config()
                                    return cand_path

        # 5. Interactive Fallback File Selection (Like MTP Drafter Registration)
        if interactive:
            import tkinter.messagebox
            from tkinter import filedialog
            try:
                msg_kwargs = {"parent": self.root} if getattr(self, 'root', None) is not None else {}
                response = tkinter.messagebox.askyesno(
                    "Vision / Audio Projector Required",
                    f"No compatible multimodal projector (.mmproj) was automatically found for:\n{os.path.basename(m_path)}\n\nWould you like to locate the Projector (.mmproj / GGUF) file manually?",
                    **msg_kwargs
                )
                if response:
                    selected_path = filedialog.askopenfilename(
                        title="Select Vision/Audio Projector (.mmproj / GGUF)",
                        filetypes=[("Projector Files", "*.gguf;*.mmproj;*.bin"), ("All Files", "*.*")],
                        initialdir=model_dir if os.path.exists(model_dir) else models_root
                    )
                    if selected_path and os.path.exists(selected_path) and os.path.normcase(os.path.abspath(selected_path)) != norm_main:
                        mmproj_mapping[m_path] = selected_path
                        self.config["mmproj_mapping"] = mmproj_mapping
                        if hasattr(self, 'save_config'):
                            self.save_config()
                        return selected_path
            except Exception as gui_err:
                print(f"[ENGINE] Projector Picker GUI failed: {gui_err}")

        return None

    def _ensure_chat_handler(self, interactive=True):
        if not self.model:
            return False
        if hasattr(self, "_is_native_encoder_decoder_model") and self._is_native_encoder_decoder_model(self.model_path):
            return True
        if getattr(self.model, "chat_handler", None) is not None:
            return True
        if getattr(self, "_cached_chat_handler", None) is not None:
            self.model.chat_handler = self._cached_chat_handler
            self._ensure_model_chat_format(self.model)
            return True
        proj_path = self._find_projector_for_model(interactive=interactive)
        if proj_path and os.path.exists(proj_path):
            try:
                from llama_cpp.llama_chat_format import Llava15ChatHandler
                chat_handler = Llava15ChatHandler(clip_model_path=proj_path, verbose=True)
                _configure_mm_chat_handler(chat_handler, self.model_path)
                self.model.chat_handler = chat_handler
                print(f"[APEX] Dynamically loaded Vision Projector: {os.path.basename(proj_path)}")
                return True
            except Exception as e:
                print(f"[APEX] Failed to dynamically load vision projector '{proj_path}': {e}")
                # Invalidate broken mapping
                if self.model_path and self.config.get("mmproj_mapping", {}).get(self.model_path) == proj_path:
                    del self.config["mmproj_mapping"][self.model_path]
                    if hasattr(self, 'save_config'):
                        self.save_config()
                if interactive:
                    import tkinter.messagebox
                    from tkinter import filedialog
                    try:
                        msg_kwargs = {"parent": self.root} if getattr(self, 'root', None) is not None else {}
                        resp = tkinter.messagebox.askyesno(
                            "Projector Dimension Mismatch",
                            f"The projector '{os.path.basename(proj_path)}' is incompatible with this model:\n{e}\n\nWould you like to select a different Projector file?",
                            **msg_kwargs
                        )
                        if resp:
                            new_path = filedialog.askopenfilename(
                                title="Select Compatible Projector (.mmproj / GGUF)",
                                filetypes=[("Projector Files", "*.gguf;*.mmproj;*.bin"), ("All Files", "*.*")]
                            )
                            if new_path and os.path.exists(new_path):
                                self.config.setdefault("mmproj_mapping", {})[self.model_path] = new_path
                                if hasattr(self, 'save_config'):
                                    self.save_config()
                                return self._ensure_chat_handler(interactive=False)
                    except Exception as err2:
                        print(f"[ENGINE] Fallback dialog failed: {err2}")
                return False
        return False

    def _ensure_model_chat_format(self, model=None):
        """Ensures that the model has a valid chat_format registered so create_chat_completion never fails with KeyError: None."""
        m = model or getattr(self, "model", None)
        if not m:
            return
        if getattr(m, "chat_format", None) is None:
            if hasattr(m, "_chat_handlers") and "chat_template.default" in m._chat_handlers:
                try:
                    import llama_cpp.llama_chat_format as lcf
                    guessed = lcf.guess_chat_format_from_gguf_metadata(m.metadata) if hasattr(m, "metadata") else None
                    m.chat_format = guessed or "chat_template.default"
                except Exception:
                    m.chat_format = "chat_template.default"
            elif hasattr(m, "metadata"):
                try:
                    import llama_cpp.llama_chat_format as lcf
                    guessed = lcf.guess_chat_format_from_gguf_metadata(m.metadata)
                    m.chat_format = guessed or "llama-2"
                except Exception:
                    m.chat_format = "llama-2"
            else:
                m.chat_format = "llama-2"
        _patch_model_bos_chat_handler(m)

    def _prepare_model_swap_target(self, raw_level, target_tier=None):
        """Resolve integer persona level, tier key, and absolute model path."""
        level = int(raw_level)
        if not target_tier:
            tier_map = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
            target_tier = tier_map.get(level, "low")
        path = self.model_paths.get(target_tier)
        if path and not os.path.isabs(path):
            path = os.path.join(self.script_dir, path)
        return level, target_tier, path

    def _try_soft_clear_model(self, path: str, target_tier: str) -> bool:
        """Return True when the active model file can remain warm in VRAM at the target tier's n_ctx."""
        if not (self.model and getattr(self, "model_path", None) == path and target_tier not in ("transcendent", "Live")):
            return False
        try:
            loaded_ctx = self._get_loaded_model_n_ctx(target_tier)
            desired_ctx = self._get_effective_context_size(target_tier, getattr(self, "active_persona_level", 3))
            if loaded_ctx > 0 and desired_ctx > 0 and loaded_ctx != desired_ctx:
                return False
        except Exception:
            pass
        if SYSTEM_MONITOR_LOADED and getattr(self, "gpu_handle", None):
            try:
                mem = nvidia_ml.nvmlDeviceGetMemoryInfo(self.gpu_handle)
                _sc_raw = (getattr(self, "config", None) or {}).get("apex_vram_floor_mb", 420)
                _sc_floor = max(200, int(_sc_raw)) if _sc_raw is not None and int(_sc_raw) > 0 else 200
                if mem.free / (1024**2) < _sc_floor:
                    return False
            except Exception:
                pass
        return True

    @staticmethod
    def _flush_cuda_gc() -> None:
        """Collect Python garbage and release cached CUDA allocations."""
        import gc
        gc.collect()
        if TORCH_AVAILABLE:
            try:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

    @staticmethod
    def _get_nvml_free_vram_mib(app: Any = None) -> Optional[float]:
        """Return free VRAM in MiB via app.gpu_handle/nvidia_ml or pynvml if available, else None."""
        try:
            gpu_h = getattr(app, "gpu_handle", None) or getattr(getattr(app, "system_monitor", None), "gpu_handle", None)
            if SYSTEM_MONITOR_LOADED and nvidia_ml is not None and gpu_h is not None:
                info = nvidia_ml.nvmlDeviceGetMemoryInfo(gpu_h)
                return round(info.free / (1024 * 1024), 1)
            import pynvml
            pynvml.nvmlInit()
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            info = pynvml.nvmlDeviceGetMemoryInfo(handle)
            return round(info.free / (1024 * 1024), 1)
        except Exception:
            return None

    @staticmethod
    def _get_process_rss_mib() -> Optional[float]:
        """Return current process RSS in MiB via psutil if available, else None."""
        try:
            if psutil is not None:
                return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)
        except Exception:
            pass
        return None

    @staticmethod
    def _close_and_clear_handler(obj: Any) -> None:
        """Safely close clip_ctx and chat_handler references if present."""
        if obj is None:
            return
        ctx = getattr(obj, "clip_ctx", None)
        if ctx is not None:
            try:
                if callable(getattr(ctx, "close", None)):
                    ctx.close()
            except Exception:
                pass
            try:
                obj.clip_ctx = None
            except Exception:
                pass
        try:
            if callable(getattr(obj, "close", None)):
                obj.close()
        except Exception:
            pass

    @staticmethod
    def _close_model_instance(mdl: Any) -> None:
        """Deterministically close a Llama/wrapper model and nested drafter/projector resources."""
        if mdl is None:
            return
        try:
            draft = getattr(mdl, "draft_model", None)
            if draft is not None:
                try:
                    dllm = getattr(draft, "draft_llm", None)
                    if callable(getattr(dllm, "close", None)):
                        dllm.close()
                except Exception:
                    pass
                try:
                    if callable(getattr(draft, "close", None)):
                        draft.close()
                except Exception:
                    pass
                try:
                    mdl.draft_model = None
                except Exception:
                    pass
        except Exception:
            pass
        try:
            ch = getattr(mdl, "chat_handler", None)
            if ch is not None:
                ChatbotApp._close_and_clear_handler(ch)
                try:
                    mdl.chat_handler = None
                except Exception:
                    pass
        except Exception:
            pass
        try:
            if callable(getattr(mdl, "close", None)):
                mdl.close()
        except Exception:
            pass
        for _attr in (
            "tokenizer_",
            "_chat_handlers",
            "scores",
            "_scores",
            "input_ids",
            "eval_tokens",
            "eval_logits",
            "cache",
            "_c_buft_overrides_keepalive",
        ):
            try:
                if hasattr(mdl, _attr):
                    setattr(mdl, _attr, None)
            except Exception:
                pass

    def _evacuate_model_vram(self, reason: Optional[str] = None, sleep_sec: float = 0.0) -> None:
        """Unload self.model, clear strong refs & CUDA cache, and log NVML free VRAM."""
        kv_mgr = getattr(self, "kv_manager", None)
        if kv_mgr is not None and callable(getattr(kv_mgr, "set_tokenizer", None)):
            try:
                kv_mgr.set_tokenizer(None)
            except Exception:
                pass
        self._last_moe_plan = None

        for attr in ("_cached_chat_handler", "chat_handler"):
            cached_ch = getattr(self, attr, None)
            if cached_ch is not None:
                ChatbotApp._close_and_clear_handler(cached_ch)
                try:
                    setattr(self, attr, None)
                except Exception:
                    pass

        mdl = getattr(self, "model", None)
        if mdl is not None:
            if reason:
                print(reason)
            vram_before = ChatbotApp._get_nvml_free_vram_mib(self)
            rss_before = ChatbotApp._get_process_rss_mib()

            if "model" in getattr(self, "__dict__", {}):
                del self.model
            self.model = None
            ChatbotApp._close_model_instance(mdl)
            mdl = None
            ChatbotApp._flush_cuda_gc()

            vram_after = ChatbotApp._get_nvml_free_vram_mib(self)
            if vram_before is not None and vram_after is not None:
                delta = round(vram_after - vram_before, 1)
                print(f"[APEX] NVML Free VRAM: {vram_before:.1f} MiB -> {vram_after:.1f} MiB (freed {delta:+.1f} MiB)")
            rss_after = ChatbotApp._get_process_rss_mib()
            if rss_before is not None and rss_after is not None:
                rss_delta = round(rss_after - rss_before, 1)
                print(f"[APEX] Process RAM RSS: {rss_before:.1f} MiB -> {rss_after:.1f} MiB (delta {rss_delta:+.1f} MiB)")

            if sleep_sec > 0:
                time.sleep(sleep_sec)
        else:
            self.model = None

    def _refresh_prompt_profiles(self):
        """Reload customizable subagent profiles/prompts from disk on OTL/model swaps."""
        orch = getattr(self, "orchestration_manager", None)
        if orch is not None and hasattr(orch, "reload_subagent_profiles"):
            try:
                orch.reload_subagent_profiles()
            except Exception:
                pass

    def model_swap_synchronous(self, target_level=None, target_tier=None, timeout_sec=120.0):
        """
        Synchronously swaps model for multi-agent delegation without halting generation,
        clearing the chat widget, or triggering UI state destruction.

        Thread-safety: serialized under `_inference_lock` (reentrant) so a swap can never
        evacuate/replace model weights while another thread is mid-decode on the shared
        llama_cpp instance. Same-thread callers (guarded stream, orchestration worker that
        already holds the lock) re-enter safely.
        """
        lock = _gate_for(self)
        if not lock.acquire(timeout=600):
            print("[MODEL SWAP SYNC] Inference lock busy >600s; aborting swap to avoid corrupting an active decode.", flush=True)
            return False
        try:
            return self._model_swap_synchronous_inner(target_level=target_level, target_tier=target_tier, timeout_sec=timeout_sec)
        finally:
            lock.release()

    def _model_swap_synchronous_inner(self, target_level=None, target_tier=None, timeout_sec=120.0):
        raw_val = target_level if target_level is not None else 3
        level, target_tier, path = ChatbotApp._prepare_model_swap_target(self, raw_val, target_tier)

        if not path or not os.path.exists(path):
            print(f"[MODEL SWAP SYNC WARNING] Model for {target_tier.upper()} not found at: {path}")
            return False

        self.load_params(target_tier)
        if self.current_model_tier == target_tier and self.model and getattr(self, "loaded_persona_level", -1) == level and getattr(self, "model_path", None) == path:
            self._refresh_prompt_profiles()
            print(f"[MODEL SWAP SYNC] Tier {target_tier.upper()} (Lvl {level}) already active.")
            return True

        if ChatbotApp._try_soft_clear_model(self, path, target_tier):
            print(f"[APEX] VRAM HEALTHY: Soft-Clearing model for sync swap to {target_tier.upper()}.")
            self.current_model_tier = target_tier
            self.active_persona_level = int(level)
            self.loaded_persona_level = int(level)
            ChatbotApp._flush_cuda_gc()
            self._refresh_prompt_profiles()
            return True

        ChatbotApp._evacuate_model_vram(self, f"[APEX] Evacuating VRAM for synchronous model swap to {target_tier.upper()}...", sleep_sec=0.5)

        self.model_path = path
        self.current_model_tier = target_tier
        self.active_persona_level = int(level)

        done_event = threading.Event()
        success = [False]

        def _sync_worker():
            try:
                res = self._load_model_worker(level, target_tier, is_subagent_swap=True)
                if res:
                    self.model = res
                    self.loaded_persona_level = level
                    self.active_persona_level = level
                    self.current_model_tier = target_tier
                    success[0] = True
            except Exception as ex:
                print(f"[MODEL SWAP SYNC ERROR] Failed loading model {path}: {ex}")
            finally:
                done_event.set()

        loader_thread = threading.Thread(target=_sync_worker, daemon=True)
        loader_thread.start()
        done_event.wait(timeout=timeout_sec)

        if not success[0] or self.model is None:
            print(f"[MODEL SWAP SYNC WARNING] Failed or timed out loading {target_tier.upper()} model.")
            return False

        print(f"[MODEL SWAP SYNC SUCCESS] Model {target_tier.upper()} (Lvl {level}) loaded synchronously.")
        self._refresh_prompt_profiles()
        return True

    def model_swap(self, value=None, target_level=None, target_tier=None):
        self.halt_process()
        self._drain_process_queue()
        
        # If we are swapping to a text-based tier, clear vision intentions
        if target_tier not in ["vision_video", "vision_video_deep"] and (target_level is not None or value is not None):
             if self.state.get("staged_multimodal"):
                  self._reset_multimodal_ui()

        raw_val = int(value) if value else (target_level if target_level else self.depth_slider.get() if self.depth_slider else 3)
        level, target_tier, path = ChatbotApp._prepare_model_swap_target(self, raw_val, target_tier)
            
        if not path or not os.path.exists(path):
            msg = f"Model for {target_tier.upper()} tier not found at:\n{path or 'Not Set'}"
            self._log_and_display(msg)
            messagebox.showwarning("Model Missing", f"{msg}\n\nPlease update the path in Settings.")
            self.open_settings_window()
            return

        self.load_params(target_tier)
        if self.current_model_tier == target_tier and self.model and getattr(self, "loaded_persona_level", -1) == level:
            self._refresh_prompt_profiles()
            self._log_and_display("Model and Persona already active.")
            if self.pending_task:
                t = self.pending_task
                self.pending_task = None
                if t.get("type") == "deep_cook":
                    self.send_deep_cook_message(t.get("message"), skip_swap_check=True)
                elif t.get("type") == "chat":
                    self.send_message(t.get("message"), skip_swap_check=True)
            return

        if ChatbotApp._try_soft_clear_model(self, path, target_tier):
            print(f"[APEX] VRAM HEALTHY: Soft-Clearing model instead of hard purge.")
            if self.model: self.save_history()
            
            self.current_model_tier = target_tier
            self.active_persona_level = int(level)
            self._refresh_prompt_profiles()
            self._log_and_display(f"Swapped to {target_tier.upper()} tier (Soft Clear)")
            ChatbotApp._flush_cuda_gc()
            
            self.clear_chat_ui()
            self.stop_process.clear(); self.state["running"] = False
            self.process_queue.put({"status": "load_success", "model": self.model, "level": level, "tier": target_tier})
            return

        if self.model: self.save_history()
        if getattr(self, "model_path", None) != path:
            self.state["vram_layer_offset"] = 0
        self.model_path = path
        self.current_model_tier = target_tier
        self.active_persona_level = int(level)
        self._log_and_display(f"Swapping to {target_tier.upper()} tier...")
        
        self.set_ui_state(model_loaded=False, loading=True)
        _inf_lock = _gate_for(self)
        _purge_ok = _inf_lock.acquire(timeout=20)
        if not _purge_ok:
            print("[APEX WARNING] Inference lock busy >20s during swap purge; proceeding (halt was requested).", flush=True)
        try:
            ChatbotApp._evacuate_model_vram(self, "[APEX] Breaking Core Paradox: Purging old model for VRAM evacuation...", sleep_sec=1.0)
        finally:
            if _purge_ok:
                _inf_lock.release()

        self.clear_chat_ui()
        self.stop_process.clear(); self.state["running"] = True
        
        if self.state.get("last_crash", False):
            self.state["safety_margin_mb"] += 300
            print(f"Self-Healing: Increased Safety Margin to {self.state['safety_margin_mb']}MB")
            self.state["last_crash"] = False

        self.set_avatar_state("subdued")

        self._load_gen = getattr(self, "_load_gen", 0) + 1
        gen = self._load_gen
        threading.Thread(target=self._load_model_worker, args=(level, target_tier, False, gen), daemon=True).start()
        ChatbotApp._schedule_queue_poll(self, 100)

    def _parse_and_stage_filename_imports(self, user_msg):
        """Parses @[filepath], @filepath, and file:///filepath syntax in user messages and stages valid files with ReDoS protection."""
        if not user_msg: return user_msg
        # ReDoS mitigation: limit evaluation length to 10,000 characters
        if len(user_msg) > 10000:
            target_str = user_msg[:10000]
            remainder = user_msg[10000:]
        else:
            target_str = user_msg
            remainder = ""

        # Constrain path lengths to max 260 characters to mitigate exponential backtracking
        pattern = r'(?:@\[(?P<bracket_path>[^\]\r\n]{1,260})\]|@(?P<at_path>[^\s,;:\r\n]{1,260}\.[a-zA-Z0-9]{1,10})|file:///(?P<file_url>[^\s\]\n\r"\'<>]{1,260}))'
        
        def replace_match(m):
            raw = m.group(0)
            p = m.group('bracket_path') or m.group('at_path') or m.group('file_url')
            if not p: return raw
            p = p.strip('"\'')
            if p.startswith("file:///"): p = p[8:]
            norm_p = os.path.normpath(p)
            if not os.path.isabs(norm_p):
                norm_p = os.path.abspath(os.path.join(self.script_dir, norm_p))
            
            if os.path.isfile(norm_p):
                ext = os.path.splitext(norm_p)[1].lower()
                if ext in ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif']:
                    att_type = "image"
                elif ext in ['.mp3', '.wav', '.ogg', '.flac', '.m4a']:
                    att_type = "audio"
                elif ext in ['.mp4', '.mkv', '.avi', '.mov']:
                    att_type = "video"
                else:
                    att_type = "document"
                
                staged = self.state.get("staged_attachments", [])
                if len(staged) < 10 and not any(a["path"] == norm_p for a in staged):
                    self._add_staged_attachment(norm_p, att_type)
                return f"[{att_type.capitalize()} Import: {os.path.basename(norm_p)} ({norm_p})]"
            return raw

        processed = re.sub(pattern, replace_match, target_str)
        return processed + remainder

    def _run_monitor_command(self, sub_cmd: str = "scan") -> str:
        """Executes `/monitor [status|start|stop|scan]` using AgenticMonitor."""
        from System.agentic_monitor import AgenticMonitor
        if not getattr(self, "agentic_monitor", None):
            self.agentic_monitor = AgenticMonitor(app=self)
        mon = self.agentic_monitor
        cmd = str(sub_cmd or "scan").strip().lower()
        if cmd == "start":
            mon.start()
            rep = mon.scan_once()
            return f"[Monitor] Started.\n{rep['summary']}"
        if cmd == "stop":
            mon.stop()
            return "[Monitor] Stopped."
        if cmd == "status":
            st = mon.status()
            rep = st.get("last_report") or mon.scan_once()
            return f"[Monitor Running={st['running']}, Checks={st['checks_count']}]\n{rep['summary']}"
        rep = mon.scan_once()
        return rep["summary"]

    def _run_research_command(self, arg_str: str = "") -> str:
        """Handles `/research [start <goal>|status|pause [note]|steer <note>|resume|abort|preset <name>]`."""
        from System.autonomy_ui_wiring import ensure_research_orchestrator, launch_research_campaign_dialog
        from System.autonomous_research_loop import get_all_research_presets

        orch = ensure_research_orchestrator(self)
        arg = str(arg_str or "").strip()
        low = arg.lower()

        if not arg or low == "status":
            sess_id = getattr(self, "active_research_session_id", f"res_{orch.preset}")
            summary = orch.ledger.get_recent_summary(sess_id, limit=5) or "No cycles logged yet."
            return f"[RESEARCH] Preset={orch.preset} | Mode={orch.autonomy_mode} | Tier={int(orch.max_access_tier)} | Running={orch.is_running}\n{summary}"

        if low.startswith("preset "):
            p_name = arg.split(None, 1)[1].strip()
            all_presets = get_all_research_presets(self)
            if p_name not in all_presets:
                return f"[RESEARCH] Unknown preset '{p_name}'. Available: {', '.join(all_presets.keys())}"
            self.config["research_preset"] = p_name
            orch.preset = p_name
            if hasattr(self, "save_config"):
                self.save_config()
            return f"[RESEARCH] Active preset set to '{p_name}'."

        if low == "abort":
            orch.request_hard_abort()
            return "[RESEARCH] Hard abort signaled; last SQLite checkpoint preserved."

        if low == "pause" or low.startswith("pause "):
            note = arg[5:].strip() if len(arg) > 5 else None
            sess_id = getattr(self, "active_research_session_id", f"res_{orch.preset}")
            orch.request_pause_and_steer(steering_note=note, session_id=sess_id)
            return "[RESEARCH] Wrapup pause signaled (steering note queued)." if note else "[RESEARCH] Wrapup pause signaled."

        if low.startswith("steer "):
            note = arg[6:].strip()
            sess_id = getattr(self, "active_research_session_id", f"res_{orch.preset}")
            orch.ledger.add_steering_note(sess_id, note)
            return f"[RESEARCH] Steering note saved for session '{sess_id}'."

        if low == "resume":
            goal = getattr(self, "active_research_goal", "Resume autonomous research campaign")
        elif low.startswith("start "):
            goal = arg[6:].strip()
        else:
            goal = arg

        if not goal:
            launch_research_campaign_dialog(self, parent=getattr(self, "root", None))
            return ""

        if orch.is_running:
            return "[RESEARCH] Already running. Use `/research pause [note]` or `/research abort`."

        self.active_research_goal = goal
        sess_id = getattr(self, "active_research_session_id", f"res_{orch.preset}")
        self.active_research_session_id = sess_id

        def _res_worker():
            try:
                out = orch.run_research_loop(
                    session_id=sess_id,
                    problem_title=goal[:120],
                    initial_goal=goal,
                    preset=orch.preset,
                )
                if hasattr(self, "process_queue") and self.process_queue:
                    self.process_queue.put({"status": "log_update", "content": f"\n[RESEARCH DONE] {out}\n"})
            except Exception as exc:
                if hasattr(self, "process_queue") and self.process_queue:
                    self.process_queue.put({"status": "log_update", "content": f"\n[RESEARCH ERROR] {exc}\n"})

        threading.Thread(target=_res_worker, daemon=True).start()
        return f"[RESEARCH] Started '{sess_id}' (preset={orch.preset}, mode={orch.autonomy_mode}, tier={int(orch.max_access_tier)})."

    def _run_testbank_command(self, arg_str: str = "") -> str:
        """Generates a clean Wringer test bank via active loaded model (or crucible fallback) with 001_YYYY-MM-DD naming."""
        from System.agentic_monitor import is_text_readable, next_auto_label_for_dir

        tokens = [t for t in str(arg_str or "").strip().split() if t]
        target_count = 6
        topic_parts = []
        for tok in tokens:
            if tok.isdigit() and 1 <= int(tok) <= 30:
                target_count = int(tok)
            else:
                topic_parts.append(tok)
        topic = " ".join(topic_parts).strip() or "general reasoning"

        ts_banks = os.path.join(self.script_dir, "Training Station", "benchmarks", "wringer", "custom_test_banks")
        legacy_banks = os.path.join(self.script_dir, "benchmarks", "wringer", "custom_test_banks")
        banks_dir = ts_banks if (os.path.isdir(ts_banks) or os.path.isdir(os.path.join(self.script_dir, "Training Station"))) else legacy_banks
        os.makedirs(banks_dir, exist_ok=True)
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", topic.lower()).strip("_")[:24] or "custom"
        label = next_auto_label_for_dir(banks_dir, suffix=slug)
        out_path = os.path.join(banks_dir, f"{label}.json")

        bank_data = {}
        used_model = False
        if getattr(self, "model", None) is not None and hasattr(self, "_run_blocking_inference"):
            prompt = (
                f"Generate a clean JSON benchmark bank on the topic '{topic}' with {target_count} items "
                "split across keys \"lvl1\", \"lvl2\", and \"lvl3\".\n"
                "Each key must map to a list of objects {\"prompt\": \"...\", \"reference\": \"...\"}.\n"
                "Output ONLY raw valid JSON with no markdown commentary."
            )
            try:
                raw = self._run_blocking_inference(prompt, {"temperature": 0.4, "top_p": 0.9, "max_tokens": 1600})
                if raw:
                    m = re.search(r"\{[\s\S]*\}", raw)
                    parsed = json.loads(m.group(0) if m else raw)
                    if isinstance(parsed, dict):
                        cleaned = {}
                        for k, items in parsed.items():
                            if re.match(r"^lvl\d+$", str(k)) and isinstance(items, list):
                                valid_items = [
                                    {"prompt": str(it["prompt"]).strip(), "reference": str(it["reference"]).strip()}
                                    for it in items
                                    if isinstance(it, dict)
                                    and is_text_readable(str(it.get("prompt", "")))
                                    and is_text_readable(str(it.get("reference", "")))
                                ]
                                if valid_items:
                                    cleaned[k] = valid_items
                        if cleaned:
                            bank_data = cleaned
                            used_model = True
            except Exception as tb_err:
                print(f"[TESTBANK LLM FALLBACK] {tb_err}")

        if not bank_data:
            per_tier = max(1, target_count // 3)
            bank_data = {
                "lvl1": [
                    {
                        "prompt": f"Define a foundational concept in {topic} (#{i + 1}) and state one practical example.",
                        "reference": f"A clear definition of {topic} principle #{i + 1} paired with an accurate, verifiable example.",
                    }
                    for i in range(per_tier)
                ],
                "lvl2": [
                    {
                        "prompt": f"Compare two common approaches used in {topic} (#{i + 1}) and explain their trade-offs.",
                        "reference": f"An accurate comparison detailing strengths, limitations, and selection criteria for {topic} (#{i + 1}).",
                    }
                    for i in range(per_tier)
                ],
                "lvl3": [
                    {
                        "prompt": f"Diagnose an edge-case failure mode in {topic} (#{i + 1}) and propose a concrete verification check.",
                        "reference": f"Identifies a realistic {topic} failure mode and specifies a reproducible verification test.",
                    }
                    for i in range(per_tier)
                ],
            }

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(bank_data, f, indent=2, ensure_ascii=False)

        sibling_banks = os.path.join(
            os.path.dirname(self.script_dir),
            "Environment M",
            "Training Station",
            "benchmarks",
            "wringer",
            "custom_test_banks",
        )
        if os.path.isdir(sibling_banks):
            try:
                with open(os.path.join(sibling_banks, f"{label}.json"), "w", encoding="utf-8") as sf:
                    json.dump(bank_data, sf, indent=2, ensure_ascii=False)
            except Exception:
                pass

        total_q = sum(len(v) for v in bank_data.values() if isinstance(v, list))
        route_note = "active model" if used_model else "offline template"
        return f"[TestBank] Saved '{os.path.basename(out_path)}' ({total_q} prompts, routed via {route_note})."

    def _get_contextual_history_messages(self, query_text=None):
        """Returns active/archived context messages respecting history_usage, relevance, token budget, and Level 7 isolation."""
        cfg = getattr(self, "config", None) or {}
        usage = str(cfg.get("history_usage", "all")).lower().strip()
        if usage == "off":
            return []

        active_level = int(getattr(self, "active_persona_level", 3) or 3)

        def _filter_msgs(msg_list):
            if active_level == 7:
                return [dict(m) for m in (msg_list or []) if isinstance(m, dict)]
            out = []
            for m in (msg_list or []):
                if not isinstance(m, dict):
                    continue
                is_lvl7_msg = (
                    m.get("level") == 7
                    or str(m.get("persona", "")).strip().lower() == "cecilia"
                )
                if is_lvl7_msg:
                    if out and out[-1].get("role") == "user":
                        out.pop()
                    continue
                out.append(dict(m))
            return out

        active_msgs = _filter_msgs(getattr(self, "messages", None) or [])
        if usage in ("window", "current_window"):
            # Rule #2: replay tool-execution receipts even in window-only mode.
            return inject_receipts(active_msgs)

        # History: All -> incorporate relevant, token-budgeted cross-session context
        prior_raw = list(getattr(self, "_archived_history_messages", None) or [])
        if not prior_raw:
            scan_dirs = self._get_history_scan_dirs() if hasattr(self, "_get_history_scan_dirs") else [
                self.get_user_history_dir() if hasattr(self, "get_user_history_dir") else (getattr(self, "dirs", {}) or {}).get("History")
            ]
            scan_dirs = [d for d in scan_dirs if d and os.path.exists(d)]
            if scan_dirs:
                try:
                    cand_files = []
                    seen_names = set()
                    for h_dir in scan_dirs:
                        for f in os.listdir(h_dir):
                            if (f.endswith(".history.jsonz") or f.endswith(".history.encz")) and f not in seen_names:
                                seen_names.add(f)
                                cand_files.append(os.path.join(h_dir, f))
                    cand_files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
                    is_lvl7_active = (active_level == 7)
                    latest_mtime = os.path.getmtime(cand_files[0]) if cand_files else 0.0
                    cache_key = (is_lvl7_active, tuple(scan_dirs), len(cand_files), latest_mtime)
                    cache = getattr(self, "_cross_session_history_cache", None)
                    if isinstance(cache, dict) and cache.get("key") == cache_key:
                        prior_raw = list(cache.get("messages", []))
                    else:
                        loaded = []
                        vault = getattr(self, "vault_manager", None)
                        for fp in cand_files:
                            fname = os.path.basename(fp)
                            if self._is_lvl7_isolated_hidden(filename=fname):
                                continue
                            msgs_fp = None
                            try:
                                if fp.endswith(".encz"):
                                    if vault is not None and not getattr(vault, "is_locked", lambda: True)():
                                        msgs_fp = vault.read_history_messages(fp)
                                else:
                                    with open(fp, "rb") as fobj:
                                        msgs_fp = json.loads(safe_zlib_decompress(fobj.read()).decode("utf-8"))
                            except Exception:
                                msgs_fp = None
                            if isinstance(msgs_fp, list) and msgs_fp:
                                loaded.extend(msgs_fp[-6:])
                                if len(loaded) >= 12:
                                    break
                        prior_raw = loaded[-12:]
                        self._cross_session_history_cache = {"key": cache_key, "messages": list(prior_raw)}
                except Exception:
                    prior_raw = []

        prior_msgs = _filter_msgs(prior_raw)[-12:]
        if not prior_msgs:
            # Rule #2: replay tool-execution receipts (legacy-safe, no-op without them).
            return inject_receipts(active_msgs)

        # Extract meaningful query keywords from explicit query_text or latest user turn
        q_src = str(query_text or "").strip()
        if not q_src:
            for m in reversed(active_msgs):
                if m.get("role") == "user":
                    c = m.get("content", "")
                    q_src = c if isinstance(c, str) else " ".join(str(p.get("text", "")) for p in c if isinstance(p, dict))
                    break
        _stop = {
            "this", "that", "with", "from", "have", "what", "when", "where", "which", "about",
            "your", "there", "their", "would", "could", "should", "just", "some", "into", "more",
            "also", "very", "like", "then", "than", "them", "they", "been", "were", "will", "here",
            "please", "help", "need", "want", "make", "tell", "know", "think", "current", "turn",
        }
        q_terms = {w for w in re.findall(r"[a-zA-Z0-9_]{4,}", q_src.lower()) if w not in _stop}

        # Relevance filter: Lvl 1 & Lvl 2 (efficiency/search) only pull cross-chat history on keyword overlap
        # so unrelated past chats never pollute prompts or inflate prefill.
        if q_terms:
            relevant_prior = []
            for idx, m in enumerate(prior_msgs):
                txt = str(m.get("content", "")).lower()
                if any(t in txt for t in q_terms):
                    if idx > 0 and prior_msgs[idx - 1].get("role") == "user" and prior_msgs[idx - 1] not in relevant_prior:
                        relevant_prior.append(prior_msgs[idx - 1])
                    if m not in relevant_prior:
                        relevant_prior.append(m)
            if active_level <= 2:
                prior_msgs = relevant_prior
            elif relevant_prior:
                prior_msgs = relevant_prior
        elif active_level <= 2:
            prior_msgs = []

        if not prior_msgs:
            # Rule #2: replay tool-execution receipts (legacy-safe, no-op without them).
            return inject_receipts(active_msgs)

        # Strict token budget cap on cross-session archived messages (~1500 tokens / 6000 chars max,
        # 1200 chars per archived message) so History: All never causes 40k prefill spikes.
        max_prior_chars = 2400 if active_level <= 2 else 6000
        max_msg_chars = 800 if active_level <= 2 else 1200
        seen_pairs = {(m.get("role"), str(m.get("content", ""))) for m in active_msgs}
        budgeted = []
        used_chars = 0
        for m in reversed(prior_msgs):
            raw_c = m.get("content", "")
            if (m.get("role"), str(raw_c)) in seen_pairs:
                continue
            c_str = str(raw_c) if isinstance(raw_c, str) else str(raw_c)
            if len(c_str) > max_msg_chars:
                c_str = c_str[:max_msg_chars] + "... [truncated]"
            if used_chars + len(c_str) > max_prior_chars and budgeted:
                break
            m_copy = dict(m)
            m_copy["content"] = c_str
            budgeted.append(m_copy)
            used_chars += len(c_str)
        budgeted.reverse()

        combined = budgeted + active_msgs
        # Rule #2: replay tool-execution receipts into inference context
        # (plain-text proof of real tool work; thinking stays excluded).
        return inject_receipts(combined)

    def send_message(self, msg_override=None, skip_swap_check=False):
        if self.state["running"]: return
        
        raw_msg = msg_override if msg_override else self.user_input.get("1.0", tk.END).strip()
        if raw_msg.lower() in ("/skills", "/tree"):
            self.user_input.delete("1.0", tk.END)
            def _insert_skill(cmd):
                self.user_input.delete("1.0", tk.END)
                self.user_input.insert("1.0", cmd)
                self.user_input.focus_set()
            show_skill_tree_popup(self.root, scope="main", on_insert=_insert_skill)
            return
        if raw_msg.lower() == "/clear":
            self.user_input.delete("1.0", tk.END)
            self.clear_current_history()
            return
        if raw_msg.lower() == "/monitor" or raw_msg.lower().startswith("/monitor "):
            if not msg_override:
                self.user_input.delete("1.0", tk.END)
            sub_cmd = raw_msg[8:].strip().lower() or "scan"
            out_txt = self._run_monitor_command(sub_cmd)
            if self.chat_history is not None:
                self._append_to_chat(f"\n[SYSTEM] {out_txt}\n", "system")
            else:
                self._log_and_display(out_txt)
            return
        if raw_msg.lower() == "/research" or raw_msg.lower().startswith("/research "):
            if not msg_override:
                self.user_input.delete("1.0", tk.END)
            res_msg = self._run_research_command(raw_msg[9:].strip())
            if res_msg:
                if self.chat_history is not None:
                    self._append_to_chat(f"\n[SYSTEM] {res_msg}\n", "system")
                else:
                    self._log_and_display(res_msg)
            return
        if raw_msg.lower() == "/testbank" or raw_msg.lower().startswith("/testbank "):
            if not msg_override:
                self.user_input.delete("1.0", tk.END)
            tb_arg = raw_msg[9:].strip()
            self._log_and_display(f"[TestBank] Generating readable test bank ({tb_arg or 'general'})...")
            def _tb_worker():
                res = self._run_testbank_command(tb_arg)
                if hasattr(self, "process_queue") and self.process_queue:
                    self.process_queue.put({"status": "log_update", "content": f"\n{res}\n"})
                _tb_cb = lambda r=res: self._append_to_chat(f"\n[SYSTEM] {r}\n", "system") if getattr(self, "chat_history", None) else None
                if getattr(self, "process_queue", None) is not None:
                    self.process_queue.put({"status": "ui_callback", "fn": _tb_cb})
                elif hasattr(self, "root") and self.root:
                    try:
                        self.root.after(0, _tb_cb)
                    except Exception:
                        pass
            threading.Thread(target=_tb_worker, daemon=True).start()
            return
        if raw_msg.lower().startswith("/game"):
            self.user_input.delete("1.0", tk.END)
            from System.gamerenity_router import resolve_active_game_model, resolve_game_model
            arg = raw_msg[5:].strip().lower()
            ts_root = os.path.join(self.script_dir, "Training Station")
            base_ts = ts_root if os.path.isdir(ts_root) else os.path.join(self.script_dir, "benchmarks", "training station")
            cfg_p = os.path.join(base_ts, "station_config.json")
            gf_p = os.path.join(base_ts, "GGUForge")
            if not arg or arg == "auto":
                game_k, g_path = resolve_active_game_model(cfg_path=cfg_p, gguforge_root=gf_p)
            else:
                game_k, g_path = arg, resolve_game_model(arg, cfg_path=cfg_p, gguforge_root=gf_p)
            if not g_path:
                self._log_and_display(f"[Gamerenity] No active game/GGUF found for '{arg or 'auto'}'.")
                return
            if os.path.abspath(g_path) != os.path.abspath(getattr(self, "model_path", "") or ""):
                self.model_paths["gamerenity"] = g_path
                self._log_and_display(f"[Gamerenity] Routing '{game_k}' -> {os.path.basename(g_path)}")
                self.model_swap(target_level=1, target_tier="gamerenity")
            else:
                self._log_and_display(f"[Gamerenity] '{game_k}' model already active: {os.path.basename(g_path)}")
            return
        if not skip_swap_check and self.config.get("gamerenity_auto_route", False):
            from System.gamerenity_router import resolve_active_game_model
            ts_root = os.path.join(self.script_dir, "Training Station")
            base_ts = ts_root if os.path.isdir(ts_root) else os.path.join(self.script_dir, "benchmarks", "training station")
            cfg_p = os.path.join(base_ts, "station_config.json")
            gf_p = os.path.join(base_ts, "GGUForge")
            game_k, g_path = resolve_active_game_model(cfg_path=cfg_p, gguforge_root=gf_p)
            if g_path and os.path.abspath(g_path) != os.path.abspath(getattr(self, "model_path", "") or ""):
                self.model_paths["gamerenity"] = g_path
                self.pending_task = {"type": "chat", "message": raw_msg}
                self._log_and_display(f"[Gamerenity] Auto-routing '{game_k}' -> {os.path.basename(g_path)}")
                self.model_swap(target_level=1, target_tier="gamerenity")
                return
        user_msg = self._parse_and_stage_filename_imports(raw_msg)
        
        # 1. Text Documents Injection
        staged_atts = self.state.get("staged_attachments", [])
        doc_atts = [a for a in staged_atts if a["type"] == "document"]
        if doc_atts:
            doc_text = ""
            for doc in doc_atts:
                try:
                    with open(doc["path"], "r", encoding="utf-8", errors="ignore") as f:
                        doc_text += f"\n\n--- Document: {doc['name']} ({doc['path']}) ---\n{f.read()[:50000]}\n" # Safety cap
                except Exception as e:
                    self._log_and_display(f"Could not read {doc['name']}: {e}")
            
            user_msg = f"{doc_text}\n{user_msg}".strip()
            
            # Clear doc tokens from UI since they are consumed instantly
            # Note: A full UI cleanup of just doc tokens can be tricky, so we rely on 
            # general reset or individual frame matching if needed, but for simplicity:
            for d in list(doc_atts):
                if d in self.state["staged_attachments"]:
                    if "token_frame" in d and d["token_frame"].winfo_exists():
                        d["token_frame"].destroy()
                    self.state["staged_attachments"].remove(d)
            if not self.state.get("staged_attachments") and hasattr(self, "attachment_frame"):
                self.attachment_frame.pack_forget()

        # 2. Check for staged multimodal processing (Legacy Video or New Media)
        # Priority: If simple attachments (images/audio/video) are present, use the multimodal engine
        has_media = any(a["type"] in ["image", "audio", "video"] for a in self.state.get("staged_attachments", []))
        
        if has_media or self.state.get("staged_multimodal"):
            if not user_msg: user_msg = "Analyze this media."
            
            image_mode = self.config.get("multimedia_handling", self.config.get("image_handling", "auto"))
            
            is_native_enc_dec = hasattr(self, "_is_native_encoder_decoder_model") and self._is_native_encoder_decoder_model(self.model_path)
            # Auto-detect native capability via active or dynamically loadable vision projector or native encoder/decoder arch
            has_projector_path = bool(self._find_projector_for_model())
            has_inline_vision = (
                self.model is not None and 
                (is_native_enc_dec or self._ensure_chat_handler(interactive=False))
            )
            
            target_v_tier = f"vision_{self.state['staged_multimodal']['type']}" if self.state.get("staged_multimodal") else "vision_multimodal"
            has_vision_model = bool(self.model_paths.get(target_v_tier))
            
            use_inline = False
            use_vision = False
            
            if image_mode == "native":
                use_inline = True
            elif image_mode == "vision":
                if has_vision_model:
                    use_vision = True
                else:
                    use_inline = True
            else: # auto
                if has_inline_vision:
                    use_inline = True
                elif has_vision_model:
                    use_vision = True
                elif self.model is not None:
                    use_inline = True

            if has_media:
                media_pts = [a["path"] for a in self.state.get("staged_attachments", []) if a["type"] in ["image", "audio", "video"]]
                media_names = [a["name"] for a in self.state.get("staged_attachments", []) if a["type"] in ["image", "audio", "video"]]
                
                # Verify and dynamically load or reload vision projector for inline native vision
                if use_inline and self.model is not None and not is_native_enc_dec and getattr(self.model, "chat_handler", None) is None:
                    if self._ensure_chat_handler(interactive=False):
                        print("[APEX] Dynamically integrated mmproj vision projector.")
                    else:
                        proj_path = self._find_projector_for_model(interactive=(image_mode != "native"))
                        if proj_path and os.path.exists(proj_path):
                            self._log_and_display("Reloading model to integrate mmproj vision projector...")
                            self.pending_task = {"type": "chat", "message": user_msg}
                            self.model_swap(target_level=self.active_persona_level, target_tier=self.current_model_tier)
                            return
                        elif image_mode != "native":
                            if has_vision_model:
                                print("[APEX] No native mmproj found. Falling back to dedicated Vision model.")
                                use_inline = False
                                use_vision = True
                            else:
                                messagebox.showerror("Vision Error", "Native vision requested, but no vision projector (.mmproj) was found for the current model.\n\nPlease select a projector or configure a dedicated vision model in Settings.")
                                return

                if not use_inline and not use_vision:
                    if self.model is not None and self._ensure_chat_handler(interactive=False):
                        use_inline = True
                    elif bool(self.model_paths.get("vision_multimodal")):
                        use_vision = True
                    elif self.model is not None:
                        use_inline = True
                    else:
                        messagebox.showerror("Vision Error", "No Vision model or Vision Projector found for image/media processing.\n\nPlease configure 'vision_multimodal' tier in Settings or load a model with a vision projector (.mmproj).")
                        return

                self._last_submitted_prompt = user_msg
                if not msg_override:
                    self.user_input.delete("1.0", tk.END)
                    self.last_user_message = user_msg
                    self._display_user_message(f"[{', '.join(media_names)}] {user_msg}")
                
                if use_inline:
                    level = int(self.depth_slider.get()) if self.depth_slider else 3
                    tier_map = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
                    req_tier = tier_map.get(level, "low")
                    
                    if self.model is None or (not skip_swap_check and self.current_model_tier != req_tier):
                        self._log_and_display(f"Loading {req_tier.upper()} tier...")
                        self.pending_task = {"type": "chat", "message": user_msg}
                        self.model_swap(target_level=level, target_tier=req_tier)
                        return

                    self._log_and_display("Handling media inline via loaded persona model...")
                    
                    # Clear attachments now they are bound to a task
                    for a in list(self.state.get("staged_attachments", [])):
                        if a["type"] != "document":
                            if "token_frame" in a and a["token_frame"].winfo_exists():
                                a["token_frame"].destroy()
                            self.state["staged_attachments"].remove(a)
                    if not any(a for a in self.state["staged_attachments"] if a["type"] != "document"):
                       if hasattr(self, "attachment_frame"): self.attachment_frame.pack_forget()

                    self._display_ai_message(is_streaming=True)
                    self._set_prefill_avatar_state()
                    if not self._prep_generation():
                        print("[INFERENCE] Generation slot busy; skipping inline-media spawn (another generation is active).", flush=True)
                        return
                    
                    # Construct multimodal content
                    content_list = []
                    # Gemma 4 Best Practice: Put images/audio first, then the text instruction
                    for path in media_pts:
                        ext = os.path.splitext(path)[1].lower()
                        fname = os.path.basename(path)
                        if ext in ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif']:
                            budget = VisionHandler._determine_visual_budget(user_msg)
                            b64 = VisionHandler.encode_image(path, budget=budget, query=user_msg)
                            if b64:
                                content_list.append({"type": "text", "text": f"[Attached Image: {fname} ({path})]"})
                                content_list.append({
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
                                })
                        elif ext in ['.mp3', '.wav', '.ogg', '.flac', '.m4a']:
                            content_list.append({"type": "text", "text": f"[Attached Audio: {fname} ({path})]"})
                            chunks = VisionHandler.get_audio_chunks(path, chunk_length_s=30, max_chunks=30)
                            for chunk in chunks:
                                content_list.append({
                                    "type": "input_audio",
                                    "input_audio": {
                                        "data": chunk,
                                        "format": "wav"
                                    }
                                })
                        elif ext in ['.mp4', '.mkv', '.avi', '.mov']:
                            content_list.append({"type": "text", "text": f"[Attached Video: {fname} ({path})]"})
                            frames = VisionHandler.get_video_sampled_frames(path, target_fps=1.0)
                            for f in frames:
                                content_list.append({
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{f}"}
                                })
                                
                    # Guide prompt for video frames
                    video_staged = any(os.path.splitext(p)[1].lower() in ['.mp4', '.mkv', '.avi', '.mov'] for p in media_pts)
                    modified_user_msg = user_msg
                    if video_staged:
                        modified_user_msg = f"You are looking at a sequence of frames sampled from a video at 1 frame per second. {user_msg}"
                    content_list.append({"type": "text", "text": modified_user_msg})
                                
                    ctx_msgs = self._get_contextual_history_messages()
                    temp_msgs = ctx_msgs + [{"role": "user", "content": content_list}]
                    threading.Thread(target=self._generation_worker, args=(user_msg, temp_msgs), daemon=True).start()
                    ChatbotApp._schedule_queue_poll(self, 100)
                    return

                if use_vision:
                    self.state["last_vision_intent"] = "vision_multimodal"
                    final_query = VisionHandler.prepare_vision_query(user_msg, is_deep_cook=False)
                    self.initiate_vision_analysis("multimodal", media_pts, final_query)
                    return

            elif self.state.get("staged_multimodal"):
                staged = self.state["staged_multimodal"]
                self._last_submitted_prompt = user_msg
                if not msg_override:
                    self.user_input.delete("1.0", tk.END)
                    self.last_user_message = user_msg
                    self._display_user_message(f"[{staged['type'].capitalize()} Request] {user_msg}")
                    
                if use_vision:
                    self.state["last_vision_intent"] = f"vision_{staged['type']}"
                    final_query = VisionHandler.prepare_vision_query(user_msg, is_deep_cook=False)
                    self.initiate_vision_analysis("video", staged["path"], final_query)
                    return

        if self.state["deep_cook"] and not skip_swap_check:
            self._last_submitted_prompt = user_msg
            if not msg_override:
                self.user_input.delete("1.0", tk.END)
                self.last_user_message = user_msg
                self._display_user_message(user_msg)
            self.send_deep_cook_message(msg_override=user_msg, skip_swap_check=False)
            return

        user_msg = msg_override if msg_override else self.user_input.get("1.0", tk.END).strip()
        if not user_msg: return

        self._last_submitted_prompt = user_msg
        self.last_user_message = user_msg
        if not msg_override:
            self.user_input.delete("1.0", tk.END)
            self._display_user_message(user_msg)

        level = int(self.depth_slider.get()) if self.depth_slider else 3
        tier_map = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
        req_tier = tier_map.get(level, "low")
        
        if not skip_swap_check and self.current_model_tier != req_tier:
            self._log_and_display(f"Switching to {req_tier}...")
            self.pending_task = {"type": "chat", "message": user_msg}
            self.model_swap(target_level=level, target_tier=req_tier)
            return

        self._display_ai_message(is_streaming=True)
        self._set_prefill_avatar_state()
        
        if not self._prep_generation():
            print("[INFERENCE] Generation slot busy; message dropped (another generation is active).", flush=True)
            return
        ctx_msgs = self._get_contextual_history_messages()
        temp_msgs = ctx_msgs + [{"role": "user", "content": user_msg}]
        threading.Thread(target=self._generation_worker, args=(user_msg, temp_msgs), daemon=True).start()
        ChatbotApp._schedule_queue_poll(self, 100)

    def send_deep_cook_message(self, msg_override=None, skip_swap_check=False):
        if self.state["running"]: return
        
        raw_msg = msg_override if msg_override is not None else self.user_input.get("1.0", tk.END).strip()
        user_msg = self._parse_and_stage_filename_imports(raw_msg)
        if not user_msg: return

        if not msg_override:
            self.user_input.delete("1.0", tk.END)
            self.last_user_message = user_msg
            self._display_user_message(user_msg)

        if not skip_swap_check and (self.current_model_tier != "deep_cook" or not self.model):
            if not self.model_paths.get("deep_cook"):
                if self.model is not None:
                    self._log_and_display("Deep Cook active (using current model)")
                else:
                    messagebox.showerror("Error", "Deep Cook model not set!")
                    # Revert toggle if it was a toggle-based failure
                    if self.state["deep_cook_behavior"] == "toggle":
                        self.state["deep_cook"] = False
                        self._sync_deep_cook_ui()
                    return
            else:
                self._log_and_display("Switching to Deep Cook...")
                self.pending_task = {"type": "deep_cook", "message": user_msg}
                self.model_swap(target_level=self.depth_slider.get(), target_tier="deep_cook")
                return

        self._display_ai_message(is_streaming=True)
        self._set_prefill_avatar_state()
        
        if not self._prep_generation():
            print("[INFERENCE] Generation slot busy; deep-cook message dropped (another generation is active).", flush=True)
            return
        threading.Thread(target=self._generation_worker_deep_cook, args=(user_msg,), daemon=True).start()
        ChatbotApp._schedule_queue_poll(self, 100)

    def _prep_generation(self):
        """Atomically claim the generation slot.

        Returns True if the slot was claimed, False if a generation is already running.
        This closes the check-then-spawn TOCTOU race between `send_message`'s
        `state["running"]` guard and the worker spawn (double `_generation_worker`
        threads decoding concurrently -> native abort).
        """
        gate = getattr(self, "_send_gate", None)
        if gate is None:
            gate = threading.Lock()
            try:
                self._send_gate = gate
            except Exception:
                pass
        with gate:
            if self.state.get("running"):
                return False
            self.state["running"] = True
        self.set_ui_state(model_loaded=True, generating=True)
        self.stop_process.clear()
        if getattr(self, "soft_halt_event", None) is not None:
            self.soft_halt_event.clear()
        if isinstance(getattr(self, "state", None), dict):
            self.state["was_halted"] = False
            self.state["soft_halt_mode"] = None
            self.state["active_phase"] = "generating"
            self.state["active_tool_name"] = None
        self.text_buffer, self.last_update_time = "", 0
        return True

    @staticmethod
    def _read_gguf_header_meta(model_path: str) -> Dict[str, Any]:
        """Read block_count, expert_count, hybrid/PLE metadata, and spine/expert sizes from GGUF header without mmap."""
        meta: Dict[str, Any] = {
            "block_count": 0,
            "expert_count": 0,
            "expert_used_count": 0,
            "sliding_window": 0,
            "architecture": "",
            "tokenizer_pre": "",
            "has_lazy_ple": False,
            "nextn_predict_layers": 0,
            "full_attention_interval": 0,
            "loop_start": 0,
            "loop_end": 0,
            "loop_count": 0,
            "head_count_kv": 0,
            "attn_layer_count": 0,
            "key_length": 0,
            "value_length": 0,
            "non_exp_mb": 0.0,
            "exp_mb": 0.0,
            "exp_block_count": 0,
            "exp_block_indices": [],
            "header_parsed": False,
        }
        if not model_path or not os.path.exists(model_path):
            return meta

        def _unpack_gguf_int(file_obj, vt):
            if vt == 4:
                return struct.unpack("<I", file_obj.read(4))[0]
            if vt == 5:
                return struct.unpack("<i", file_obj.read(4))[0]
            if vt == 10:
                return struct.unpack("<Q", file_obj.read(8))[0]
            if vt == 11:
                return struct.unpack("<q", file_obj.read(8))[0]
            return None

        try:
            file_size = os.path.getsize(model_path)
            alignment = 32
            with open(model_path, "rb") as f:
                magic = f.read(4)
                if magic == b"GGUF":
                    _version = struct.unpack("<I", f.read(4))[0]
                    tensor_count = struct.unpack("<Q", f.read(8))[0]
                    kv_count = struct.unpack("<Q", f.read(8))[0]

                    def read_str(file_obj):
                        length = struct.unpack("<Q", file_obj.read(8))[0]
                        return file_obj.read(length).decode("utf-8", errors="ignore")

                    def skip_value(file_obj, val_type):
                        if val_type in (0, 1, 7):
                            file_obj.read(1)
                        elif val_type in (2, 3):
                            file_obj.read(2)
                        elif val_type in (4, 5, 6):
                            file_obj.read(4)
                        elif val_type in (10, 11, 12):
                            file_obj.read(8)
                        elif val_type == 8:
                            length = struct.unpack("<Q", file_obj.read(8))[0]
                            file_obj.read(length)
                        elif val_type == 9:
                            item_type = struct.unpack("<I", file_obj.read(4))[0]
                            array_len = struct.unpack("<Q", file_obj.read(8))[0]
                            for _ in range(array_len):
                                skip_value(file_obj, item_type)
                        else:
                            raise ValueError(f"Unknown GGUF type: {val_type}")

                    def _read_gguf_str(file_obj, val_type):
                        if val_type == 8:
                            return read_str(file_obj).rstrip("\x00")
                        skip_value(file_obj, val_type)
                        return None

                    for _ in range(kv_count):
                        key = read_str(f).rstrip("\x00")
                        val_type = struct.unpack("<I", f.read(4))[0]
                        if ".ple.layers" in key or ".ple.head_offsets" in key:
                            meta["has_lazy_ple"] = True
                        if key == "general.alignment":
                            val = _unpack_gguf_int(f, val_type)
                            if val and val > 0:
                                alignment = int(val)
                            elif val is None:
                                skip_value(f, val_type)
                        elif key == "general.architecture":
                            sval = _read_gguf_str(f, val_type)
                            if sval:
                                meta["architecture"] = sval.lower()
                                if meta["architecture"] == "qwen4exp":
                                    meta["has_lazy_ple"] = True
                        elif key == "tokenizer.ggml.pre":
                            sval = _read_gguf_str(f, val_type)
                            if sval:
                                meta["tokenizer_pre"] = sval.lower()
                        elif key.endswith(".block_count"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["block_count"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".expert_count"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["expert_count"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".expert_used_count"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["expert_used_count"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".attention.sliding_window"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["sliding_window"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".nextn_predict_layers"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["nextn_predict_layers"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".full_attention_interval"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["full_attention_interval"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".attention.head_count_kv"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["head_count_kv"] = int(val)
                            elif val_type == 9:
                                item_type = struct.unpack("<I", f.read(4))[0]
                                array_len = struct.unpack("<Q", f.read(8))[0]
                                arr_vals = []
                                for _ in range(array_len):
                                    iv = _unpack_gguf_int(f, item_type)
                                    if iv is not None:
                                        arr_vals.append(int(iv))
                                    else:
                                        skip_value(f, item_type)
                                pos_vals = [v for v in arr_vals if v > 0]
                                if pos_vals:
                                    meta["head_count_kv"] = max(pos_vals)
                                    meta["attn_layer_count"] = len(pos_vals)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".attention.key_length"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["key_length"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".attention.value_length"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["value_length"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".loop.start"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["loop_start"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".loop.end"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["loop_end"] = int(val)
                            else:
                                skip_value(f, val_type)
                        elif key.endswith(".loop.count"):
                            val = _unpack_gguf_int(f, val_type)
                            if val is not None:
                                meta["loop_count"] = int(val)
                            else:
                                skip_value(f, val_type)
                        else:
                            skip_value(f, val_type)
                    if tensor_count > 0:
                        t_entries = []
                        for _ in range(tensor_count):
                            t_name = read_str(f).rstrip("\x00")
                            if t_name.startswith("per_layer_token_embd"):
                                meta["has_lazy_ple"] = True
                            n_dims = struct.unpack("<I", f.read(4))[0]
                            f.read(8 * n_dims)
                            _t_type, t_off = struct.unpack("<IQ", f.read(12))
                            t_entries.append((t_off, t_name))
                        data_start = ((f.tell() + alignment - 1) // alignment) * alignment
                        t_entries.sort()
                        exp_bytes = 0
                        non_exp_bytes = 0
                        exp_blks = set()
                        nextn_cnt = int(meta.get("nextn_predict_layers", 0) or 0)
                        trunk_blocks = (
                            max(0, meta["block_count"] - nextn_cnt)
                            if (nextn_cnt > 0 and meta["block_count"] > nextn_cnt)
                            else meta["block_count"]
                        )
                        is_qwen4exp = meta["architecture"] == "qwen4exp"
                        for idx, (t_off, t_name) in enumerate(t_entries):
                            nxt_off = t_entries[idx + 1][0] if idx + 1 < len(t_entries) else max(t_off, file_size - data_start)
                            sz = max(0, nxt_off - t_off)
                            if t_name.startswith("per_layer_token_embd"):
                                continue
                            if is_qwen4exp and t_name == "token_embd.weight":
                                continue
                            parts = t_name.split(".")
                            blk_idx = int(parts[1]) if (len(parts) > 1 and parts[0] == "blk" and parts[1].isdigit()) else -1
                            if nextn_cnt > 0 and ("nextn" in t_name or (blk_idx >= trunk_blocks and trunk_blocks > 0)):
                                continue
                            if "exps" in t_name:
                                exp_bytes += sz
                                if blk_idx >= 0:
                                    exp_blks.add(blk_idx)
                            else:
                                non_exp_bytes += sz
                        meta["non_exp_mb"] = non_exp_bytes / (1024 * 1024)
                        meta["exp_mb"] = exp_bytes / (1024 * 1024)
                        meta["exp_block_count"] = len(exp_blks)
                        meta["exp_block_indices"] = sorted(exp_blks)
                    meta["header_parsed"] = True
        except Exception as e:
            print(f"[DYNAMIC AUTO-OFFLOAD] Binary header parser failed: {e}")
        return meta

    _KV_TYPE_BPE = {
        "f32": 4.0, "f16": 2.0, "fp16": 2.0,
        "q8_0": 1.0625, "q6_0": 0.82, "q5_1": 0.75, "q5_0": 0.6875,
        "q4_1": 0.625, "q4_0": 0.5625, "iq4_nl": 0.5625,
        "turbo3_tcq": 0.45, "turbo2_tcq": 0.35,
    }

    @staticmethod
    def _estimate_kv_cache_vram_mb(
        ctx_size: int,
        sliding_window: int = 0,
        k_fmt: str = "q8_0",
        v_fmt: str = "q8_0",
        n_ubatch: int = 512,
        swa_full: bool = False,
        arch: str = "",
        block_count: int = 0,
        full_attn_interval: int = 0,
        head_count_kv: int = 0,
        key_length: int = 0,
        value_length: int = 0,
        attn_layer_count: int = 0,
    ) -> float:
        """Estimate KV cache VRAM footprint in MiB for quantized KV, hybrid Mamba/DeltaNet/QSA, and SWA models."""
        bpe_k = ChatbotApp._KV_TYPE_BPE.get(str(k_fmt or "q8_0").lower(), 1.0625)
        bpe_v = ChatbotApp._KV_TYPE_BPE.get(str(v_fmt or "q8_0").lower(), 1.0625)
        if attn_layer_count > 0 and head_count_kv > 0 and key_length > 0 and (sliding_window <= 0 or swa_full):
            n_trunk = max(1, int(block_count or attn_layer_count))
            n_full = max(1, int(attn_layer_count))
            n_recr = max(0, n_trunk - n_full)
            v_len = int(value_length or key_length)
            kv_mb = (n_full * head_count_kv * ctx_size * (key_length * bpe_k + v_len * bpe_v)) / (1024.0 * 1024.0)
            rs_mb = n_recr * 2.15
            return max(96.0, kv_mb + rs_mb)
        if (arch == "qwen4exp" or full_attn_interval > 1) and head_count_kv > 0 and key_length > 0:
            n_trunk = max(1, int(block_count or 40))
            interval = max(1, int(full_attn_interval or 4))
            n_full = max(1, n_trunk // interval)
            n_recr = max(0, n_trunk - n_full)
            v_len = int(value_length or key_length)
            kv_mb = (n_full * head_count_kv * ctx_size * (key_length * bpe_k + v_len * bpe_v)) / (1024.0 * 1024.0)
            idx_mb = (n_full * 128 * ctx_size * 2.125) / (1024.0 * 1024.0) if arch == "qwen4exp" else 0.0
            rs_mb = n_recr * 2.15
            return max(128.0, kv_mb + idx_mb + rs_mb)
        kv_scale = (bpe_k + bpe_v) / 2.125
        if sliding_window > 0 and not swa_full:
            swa_cells = sliding_window + max(512, int(n_ubatch or 512))
            return max(200.0, ((swa_cells / 1536.0) * 160.0 + (ctx_size / 262144.0) * 2720.0) * kv_scale)
        return max(250.0, (ctx_size / 49152.0) * 900.0 * kv_scale)

    @staticmethod
    def _compute_moe_gpu_exp_layers(
        vram_budget_mb: float,
        spine_mb: float,
        kv_mb: float,
        per_layer_exp_mb: float,
        total_blocks: int,
        n_ubatch: int = 512,
        vram_floor_mb: float = 250.0,
        layer_offset: int = 0,
    ) -> tuple:
        """Compute safe GPU-resident MoE expert layer count and leftover VRAM without WDDM spill."""
        compute_ctx_mb = max(400.0, float(n_ubatch or 512) * 1.05) + 125.0
        leftover_mb = vram_budget_mb - spine_mb - kv_mb - compute_ctx_mb - vram_floor_mb
        if leftover_mb <= 0 or per_layer_exp_mb <= 0 or total_blocks <= 0:
            return 0, 0
        raw_layers = int(leftover_mb // per_layer_exp_mb)
        adj_layers = raw_layers + min(0, int(layer_offset or 0))
        return max(0, min(total_blocks, adj_layers)), int(leftover_mb)

    @staticmethod
    def _build_partial_moe_exps_override(
        total_blocks: int,
        gpu_exp_layers: int,
        loop_start: int = 0,
        loop_end: int = 0,
        exp_block_indices: Optional[Sequence[int]] = None,
    ) -> List[str]:
        """Keep `gpu_exp_layers` experts in CUDA0 VRAM (pinning looped core [loop_start, loop_end) first); send rest to CPU_REPACK RAM."""
        if exp_block_indices:
            moe_blocks = sorted({int(i) for i in exp_block_indices if 0 <= int(i) < total_blocks})
        else:
            moe_blocks = list(range(total_blocks))
        if not moe_blocks:
            return []
        k = max(0, min(len(moe_blocks), int(gpu_exp_layers)))
        if k <= 0:
            return ["exps=CPU"]
        if k >= len(moe_blocks):
            return []
        if 0 <= loop_start < loop_end <= total_blocks:
            core = [i for i in moe_blocks if loop_start <= i < loop_end]
            outer = [i for i in moe_blocks if not (loop_start <= i < loop_end)]
            gpu_set = set((core + outer)[:k])
        else:
            gpu_set = set(moe_blocks[:k])
        cpu_blocks = "|".join(str(i) for i in moe_blocks if i not in gpu_set)
        if not cpu_blocks:
            return []
        return [rf"blk\.({cpu_blocks})\.ffn_.*_exps=CPU"]

    @staticmethod
    def _apply_inkling2_loop_ubatch_guard(
        gguf_meta: Optional[Dict[str, Any]],
        override_tensors: Optional[List[str]],
        n_layers: Any,
        resolved_n_ubatch: int,
    ) -> int:
        """
        Upstream llama.cpp Issue #32755 guard for `inkling2_loop`:
        When looped middle blocks (default 6..17) have experts on CPU, host op-offloading
        with n_ubatch > 40 corrupts activations. Clamp n_ubatch=32 whenever any looped-core
        block is on CPU; keep fast n_ubatch when the looped core is pinned on GPU.
        """
        meta = gguf_meta or {}
        arch = str(meta.get("architecture", "") or "").lower()
        total_blocks = int(meta.get("block_count", 0) or 0)
        l_start = int(meta.get("loop_start", 0) or 0)
        l_end = int(meta.get("loop_end", 0) or 0)
        if arch == "inkling2_loop" and l_end <= l_start and total_blocks > 6:
            l_start, l_end = 6, min(18, total_blocks)
        if arch != "inkling2_loop" and l_end <= l_start:
            return resolved_n_ubatch

        try:
            n_lay = int(n_layers or 0)
        except Exception:
            n_lay = 0
        overrides = list(override_tensors or [])
        core_on_cpu = (n_lay == 0) or (total_blocks > 0 and 0 < n_lay < total_blocks)
        if not core_on_cpu and overrides:
            for spec in overrides:
                s = str(spec).strip()
                if "=" not in s:
                    continue
                pat, tgt = s.split("=", 1)
                if tgt.strip().upper() != "CPU":
                    continue
                if pat.strip() == "exps":
                    core_on_cpu = True
                    break
                try:
                    rx = re.compile(pat.strip())
                    if any(rx.search(f"blk.{b}.ffn_gate_exps.weight") for b in range(l_start, l_end)):
                        core_on_cpu = True
                        break
                except re.error:
                    pass

        if core_on_cpu and int(resolved_n_ubatch or 512) > 32:
            print(
                f"[ENGINE] inkling2_loop Issue #32755 guard: looped core blocks [{l_start}..{l_end - 1}] "
                f"hit CPU -> clamping n_ubatch {resolved_n_ubatch} -> 32."
            )
            return 32
        if overrides and not core_on_cpu:
            print(
                f"[ENGINE] inkling2_loop: looped core blocks [{l_start}..{l_end - 1}] pinned on GPU; "
                f"outer experts offloaded to CPU (n_ubatch={resolved_n_ubatch})."
            )
        return resolved_n_ubatch

    def calculate_dynamic_gpu_layers(self, model_path, ctx_size, targeted_reserve_vram_mb=5400):
        if not model_path or not os.path.exists(model_path):
            return 0
        
        # 1. Read block count, MoE metadata, and sliding_window (header-only binary parser first; zero memmap)
        meta = ChatbotApp._read_gguf_header_meta(model_path)
        total_layers = meta["block_count"]
        expert_count = meta["expert_count"]
        expert_used_count = meta["expert_used_count"]
        sliding_window = meta["sliding_window"]
        header_parsed = meta["header_parsed"]

        # Method B: Fallback to GGUFReader only if binary parser did not find block_count
        if total_layers == 0:
            reader = None
            try:
                try:
                    from gguf import GGUFReader
                    reader = GGUFReader(model_path)
                except Exception:
                    from llama_cpp.llama_speculative import LlamaGGUFReader
                    reader = LlamaGGUFReader(model_path)

                fields = reader.fields.values() if isinstance(getattr(reader, "fields", None), dict) else getattr(reader, "fields", [])
                for field in fields:
                    field_name = getattr(field, "name", "") or getattr(field, "key", "")
                    if not (
                        field_name.endswith(".block_count")
                        or field_name.endswith(".expert_count")
                        or field_name.endswith(".expert_used_count")
                        or field_name.endswith(".attention.sliding_window")
                    ):
                        continue
                    val = None
                    if callable(getattr(field, "contents", None)):
                        val = field.contents()
                    else:
                        parts = getattr(field, "parts", [])
                        data_idx = getattr(field, "data", None)
                        if parts and data_idx:
                            idx = data_idx[0]
                            raw_p = parts[idx]
                            val = raw_p[0] if isinstance(raw_p, (list, tuple, np.ndarray)) else raw_p
                    if val is None:
                        continue
                    if field_name.endswith(".block_count"):
                        total_layers = int(val)
                    elif field_name.endswith(".expert_count"):
                        expert_count = int(val)
                    elif field_name.endswith(".expert_used_count"):
                        expert_used_count = int(val)
                    elif field_name.endswith(".attention.sliding_window"):
                        sliding_window = int(val)
            except Exception as e:
                print(f"[DYNAMIC AUTO-OFFLOAD] GGUFReader fallback failed: {e}")
            finally:
                if reader is not None:
                    try:
                        mm = getattr(getattr(reader, "data", None), "_mmap", None)
                        if mm is not None:
                            mm.close()
                    except Exception:
                        pass
                    del reader

        # Fallback to standard 32 if block_count metadata key differs by architecture
        if total_layers == 0:
            total_layers = 32
            print(f"[DYNAMIC AUTO-OFFLOAD] Falling back to default block count: {total_layers}")

        # 2. Get file footprint (GGUF file size directly maps to model weight RAM usage)
        file_size_bytes = os.path.getsize(model_path)
        model_base_vram_mb = file_size_bytes / (1024 * 1024)  # Convert to MiB

        hao_preset = str(self.config.get("hao_preset", "Auto") or "Auto")
        fname_l = os.path.basename(model_path).lower()
        is_moe = (expert_count > 0) if header_parsed else any(k in fname_l for k in ("a4b", "a3b", "moe", "26b"))
        if expert_count > 0:
            is_moe = True
        exps_to_cpu = is_moe and hao_preset in ("exps=CPU", "Auto", "CUDA_Host")

        # When routed experts stay in System RAM, only the non-expert spine + output projection
        # occupies VRAM (exact from GGUF tensor table, or ~12% fallback on header-only fixtures).
        exact_spine_mb = float(meta.get("non_exp_mb", 0.0) or 0.0)
        exact_exp_mb = float(meta.get("exp_mb", 0.0) or 0.0)
        exp_blocks = int(meta.get("exp_block_count", 0) or 0) or total_layers
        effective_weight_vram_mb = (
            (exact_spine_mb if exact_spine_mb > 0 else (model_base_vram_mb * 0.12))
            if exps_to_cpu
            else model_base_vram_mb
        )
        vram_per_layer = effective_weight_vram_mb / total_layers

        # 3. Dynamic KV Cache Footprint Estimation (Adjusted for Quantized KV / SWA / Flash Attention)
        cfg = getattr(self, "config", {}) or {}
        k_fmt_est = str(cfg.get("k_cache_type", "q8_0") or "q8_0").lower()
        v_fmt_est = str(cfg.get("v_cache_type", "q8_0") or "q8_0").lower()
        swa_full_est = str(cfg.get("swa_kv_cache", "Auto") or "Auto") == "Full"
        kv_cache_vram_mb = ChatbotApp._estimate_kv_cache_vram_mb(
            ctx_size, sliding_window, k_fmt=k_fmt_est, v_fmt=v_fmt_est, n_ubatch=512, swa_full=swa_full_est
        )

        # 4. Math: Allocate remaining VRAM budget to layers, then leftover to MoE GPU-resident experts / cache
        available_weight_vram = targeted_reserve_vram_mb - kv_cache_vram_mb

        if available_weight_vram <= 0:
            self._last_moe_plan = {
                "model_path": os.path.abspath(model_path),
                "is_moe": is_moe,
                "exps_to_cpu": exps_to_cpu,
                "total_blocks": total_layers,
                "gpu_exp_layers": 0,
                "moe_cache_mib": 0,
                "moe_cache_cpu_share": 0.0,
                "sliding_window": sliding_window,
                "architecture": meta.get("architecture", ""),
                "loop_start": int(meta.get("loop_start", 0) or 0),
                "loop_end": int(meta.get("loop_end", 0) or 0),
            }
            print(f"[WARN] Cache footprint ({kv_cache_vram_mb:.1f}MB) saturates VRAM. Offloading 0 layers.")
            return 0

        safe_layers = int(available_weight_vram // vram_per_layer)
        fitted_blocks = max(0, min(total_layers, safe_layers))
        # llama.cpp counts total_layers repeating blocks + 1 output/LM-head layer
        final_layers = (total_layers + 1) if fitted_blocks >= total_layers else fitted_blocks

        per_layer_exp_mb = (
            ((exact_exp_mb if exact_exp_mb > 0 else (model_base_vram_mb * 0.88)) / exp_blocks)
            if (exps_to_cpu and exp_blocks > 0)
            else 0.0
        )
        if exps_to_cpu and hao_preset in ("Auto", "CUDA_Host") and fitted_blocks >= total_layers and per_layer_exp_mb > 0:
            try:
                _cfg_fl = int((getattr(self, "config", None) or {}).get("apex_vram_floor_mb", 420))
            except Exception:
                _cfg_fl = 420
            _calc_fl = float(max(250, _cfg_fl)) if _cfg_fl > 0 else 250.0
            gpu_exp_layers, leftover_vram_mb = ChatbotApp._compute_moe_gpu_exp_layers(
                vram_budget_mb=float(targeted_reserve_vram_mb),
                spine_mb=effective_weight_vram_mb,
                kv_mb=kv_cache_vram_mb,
                per_layer_exp_mb=per_layer_exp_mb,
                total_blocks=total_layers,
                n_ubatch=512,
                vram_floor_mb=_calc_fl,
                layer_offset=int(getattr(self, "state", {}).get("vram_layer_offset", 0) or 0),
            )
        else:
            gpu_exp_layers = 0
            leftover_vram_mb = max(0, int(available_weight_vram - (fitted_blocks * vram_per_layer) - 650))
        cache_leftover_mb = (
            max(0, int(leftover_vram_mb - (gpu_exp_layers * per_layer_exp_mb)))
            if per_layer_exp_mb > 0
            else leftover_vram_mb
        )
        moe_cache_mib = (
            cache_leftover_mb
            if (exps_to_cpu and gpu_exp_layers < exp_blocks and fitted_blocks >= total_layers and cache_leftover_mb >= 256)
            else 0
        )
        # High CPU miss-share on tight VRAM caches (<= 2 GiB, e.g. 6GB cards), low share on large caches
        moe_cache_cpu_share = 0.90 if moe_cache_mib <= 2048 else 0.15
        self._last_moe_plan = {
            "model_path": os.path.abspath(model_path),
            "is_moe": is_moe,
            "exps_to_cpu": exps_to_cpu,
            "total_blocks": total_layers,
            "gpu_exp_layers": gpu_exp_layers,
            "moe_cache_mib": moe_cache_mib,
            "moe_cache_cpu_share": moe_cache_cpu_share,
            "sliding_window": sliding_window,
            "non_exp_mb": effective_weight_vram_mb,
            "per_layer_exp_mb": per_layer_exp_mb,
            "architecture": meta.get("architecture", ""),
            "attn_layer_count": int(meta.get("attn_layer_count", 0) or 0),
            "exp_block_indices": list(meta.get("exp_block_indices") or []),
            "loop_start": int(meta.get("loop_start", 0) or 0),
            "loop_end": int(meta.get("loop_end", 0) or 0),
        }

        print("--- DYNAMIC VRAM REPORT ---")
        print(f"Model Detected:   {os.path.basename(model_path)}")
        if is_moe:
            print(f"Model Type:       Mixture of Experts (MoE) | HAO={hao_preset} | Experts->RAM={exps_to_cpu}")
            if expert_count > 0:
                print(f"MoE Router Map:   {expert_used_count}/{expert_count} experts active per token")
            if exps_to_cpu:
                _tgt_tag = "CUDA_Host" if hao_preset == "CUDA_Host" else "CPU_REPACK"
                print(f"GPU Expert Split: {gpu_exp_layers}/{total_layers} layers in VRAM (~{gpu_exp_layers * per_layer_exp_mb:.0f} MiB), rest -> {_tgt_tag}")
        else:
            print(f"Model Type:       Dense")
        print(f"Total Blocks:     {total_layers} (+1 output = {total_layers + 1})")
        print(f"File/Weight Size: {model_base_vram_mb:.1f} MiB (VRAM spine est: {effective_weight_vram_mb:.1f} MiB, ~{vram_per_layer:.1f} MiB/layer)")
        print(f"Est. KV Cache:    {kv_cache_vram_mb:.1f} MiB")
        if moe_cache_mib > 0:
            print(f"MoE GPU Cache:    {moe_cache_mib} MiB (cpu_share={moe_cache_cpu_share:.2f}, if supported by wheel)")
        print(f"Action:           Offloading {final_layers}/{total_layers + 1} layers to GPU")
        print("----------------------------")

        return final_layers


    # ================= WORKERS =================
    def _auto_tune_params(self, level: int, tier: str) -> Dict[str, Any]:
        params_specs: Dict[str, Any] = {"n_ctx": 4096, "n_gpu_layers": 99, "extra_args": {"flash_attn": True}}
        user_layers = self.gpu_layer_config.get(tier, -1)
        manual_vram = self.state.get("virtual_vram", 0)
        
        # Deep cook is a special operational mode, not a standard level
        if tier == "deep_cook":
            params_specs["n_ctx"] = self._get_effective_context_size(tier, level)
            params_specs["n_gpu_layers"] = 15
            params_specs["extra_args"]["flash_attn"] = True
        elif tier.startswith("vision_"):
            # Context Expansion: Pull from session/user settings or fallback to 8192
            params_specs["n_ctx"] = self._get_effective_context_size(tier, level)
            # APEX SOLO PROJECTOR: Force 0 layers for LLM to reserve VRAM solo for mmproj
            # This ensures the 1.5GB 'Landing Zone' is maintained.
            params_specs["n_gpu_layers"] = 0 
            params_specs["extra_args"]["flash_attn"] = True
        else:
            # Pull directly from session/configuration maps or overrides
            params_specs["n_ctx"] = self._get_effective_context_size(tier, level)
            
            # Dynamic n_ctx scaling based on HardwareProfile (only for standard tiers)
            ram_gb = HardwareProfile.get_total_ram_gb()
            if ram_gb > 24:
                params_specs["n_ctx"] = max(params_specs["n_ctx"], 8192)
                print(f"[HARDWARE] Apex RAM detected (>24GB). Scaling n_ctx to 8192.")
            elif ram_gb > 16:
                params_specs["n_ctx"] = max(params_specs["n_ctx"], 6144)
                print(f"[HARDWARE] Performance RAM detected (>16GB). Scaling n_ctx to 6144.")
                
        # Handle GPU Layers: Use User Override > Auto-Detected Recommendation > Fallback
        if user_layers != -1:
            params_specs["n_gpu_layers"] = user_layers
        else:
            # For -1 (Auto), use the context-aware recommendations calculated at startup or save
            if hasattr(self, "_auto_detected_layers") and tier in self._auto_detected_layers:
                params_specs["n_gpu_layers"] = self._auto_detected_layers[tier]
            else:
                # If no recommendations, let the engine handle -1 as "all layers"
                params_specs["n_gpu_layers"] = -1
            


        return params_specs

    @staticmethod
    def _attach_batch_relative_scores_view(model):
        """
        Wraps `model.scores` in a batch-relative slice view when `logits_all=False` and `draft_model` is active.
        Prevents `ValueError: could not broadcast input array from shape (n_tokens*vocab,) into shape (remaining*vocab,)`
        in llama-cpp-python `Llama.eval()` when `n_past + n_tokens > n_batch`.
        """
        try:
            raw_scores = getattr(model, "scores", None)
            if raw_scores is None or getattr(raw_scores, "_is_batch_relative_view", False):
                return
            n_ctx_val = model.n_ctx() if hasattr(model, "n_ctx") and callable(model.n_ctx) else getattr(model, "_n_ctx", 0)
            if hasattr(raw_scores, "shape") and len(raw_scores.shape) == 2 and n_ctx_val and raw_scores.shape[0] < n_ctx_val:
                class BatchRelativeScoresView:
                    _is_batch_relative_view = True
                    def __init__(self, backing):
                        self._backing = backing
                        self._last_n_tokens = 1
                    @property
                    def shape(self):
                        return self._backing.shape
                    @property
                    def dtype(self):
                        return self._backing.dtype
                    def __getitem__(self, idx):
                        if isinstance(idx, tuple) and len(idx) == 2 and isinstance(idx[0], slice):
                            s, col = idx
                            start = 0 if s.start is None else s.start
                            stop = self._backing.shape[0] if s.stop is None else s.stop
                            length = max(0, stop - start)
                            if length > 0:
                                self._last_n_tokens = length
                            cap = self._backing.shape[0]
                            if stop <= cap and start >= 0:
                                return self._backing[start:stop, col]
                            if length <= cap:
                                return self._backing[0:length, col]
                        elif isinstance(idx, tuple) and len(idx) == 2 and isinstance(idx[0], int):
                            r_idx, col = idx
                            cap = self._backing.shape[0]
                            if 0 <= r_idx < cap:
                                return self._backing[r_idx, col]
                            return self._backing[max(0, min(cap - 1, self._last_n_tokens - 1)), col]
                        return self._backing[idx]
                    def __setitem__(self, idx, val):
                        self.__getitem__(idx)[...] = val
                    def __getattr__(self, name):
                        return getattr(self._backing, name)
                model.scores = BatchRelativeScoresView(raw_scores)
                print(f"[ENGINE] Attached BatchRelativeScoresView to model.scores (shape={raw_scores.shape}, n_ctx={n_ctx_val}).")
        except Exception as sc_err:
            print(f"[ENGINE] BatchRelativeScoresView attach note: {sc_err}")

    class _LlamaTensorBuftOverride(ctypes.Structure):
        _fields_ = [("pattern", ctypes.c_char_p), ("buft", ctypes.c_void_p)]

    _LLAMA_OVERRIDE_TLS = threading.local()
    _LLAMA_OVERRIDE_LOCK = threading.Lock()

    @staticmethod
    def _build_tensor_buft_overrides(override_specs):
        """Build a NULL-terminated Ctypes llama_model_tensor_buft_override array for CPU offloading."""
        entries = []
        for spec in (override_specs or []):
            s = str(spec).strip()
            if "=" not in s:
                continue
            pat, target = s.split("=", 1)
            pat = pat.strip()
            if pat and target.strip().upper() == "CPU":
                entries.append(pat)
        if not entries:
            return None, []

        from llama_cpp import llama_cpp as lcpp
        lib_dir = os.path.dirname(lcpp._lib._name)
        cpu_buft = None
        for cand_name in ("ggml-base.dll", "ggml.dll", "libggml-base.so", "libggml-base.dylib"):
            cand_path = os.path.join(lib_dir, cand_name)
            if os.path.exists(cand_path):
                try:
                    g_lib = ctypes.CDLL(cand_path)
                    if hasattr(g_lib, "ggml_backend_cpu_buffer_type"):
                        g_lib.ggml_backend_cpu_buffer_type.restype = ctypes.c_void_p
                        g_lib.ggml_backend_cpu_buffer_type.argtypes = []
                        cpu_buft = g_lib.ggml_backend_cpu_buffer_type()
                        if cpu_buft:
                            break
                except Exception:
                    pass
        if not cpu_buft and hasattr(lcpp._lib, "ggml_backend_cpu_buffer_type"):
            lcpp._lib.ggml_backend_cpu_buffer_type.restype = ctypes.c_void_p
            lcpp._lib.ggml_backend_cpu_buffer_type.argtypes = []
            cpu_buft = lcpp._lib.ggml_backend_cpu_buffer_type()
        if not cpu_buft:
            return None, []

        arr = (ChatbotApp._LlamaTensorBuftOverride * (len(entries) + 1))()
        keepalive = []
        for idx, pat in enumerate(entries):
            pat_bytes = pat.encode("utf-8")
            keepalive.append(pat_bytes)
            arr[idx].pattern = pat_bytes
            arr[idx].buft = cpu_buft
        arr[len(entries)].pattern = None
        arr[len(entries)].buft = None
        return arr, keepalive

    @staticmethod
    def _get_model_channel_protocol(model=None, model_path: str = "") -> str:
        """Returns active model channel protocol: 'gemma4', 'harmony_atem', 'inkling', 'think_xml', or 'generic'."""
        meta = getattr(model, "metadata", None) if model is not None else None
        meta = meta if isinstance(meta, dict) else {}
        tpl = str(meta.get("tokenizer.chat_template", "") or "")
        arch = str(meta.get("general.architecture", "") or "").lower()
        base = os.path.basename(model_path or "").lower()
        if arch.startswith("gemma4") or "<|channel>thought" in tpl or "<channel|>" in tpl or (not tpl and "gemma" in base):
            return "gemma4"
        if "atem:function_calls" in tpl or ("to=self" in tpl and "<|message|>" in tpl) or any(k in arch or k in base for k in ("muse", "glimmer", "atem")):
            return "harmony_atem"
        if arch.startswith("inkling") or "<|content_thinking|>" in tpl:
            return "inkling"
        if "<think>" in tpl or "</think>" in tpl or arch.startswith(("qwen3", "qwen4", "nemotron", "granite", "olmo", "deepseek")) or any(k in base for k in ("cascade", "nemotron", "qwen", "granite", "olmo", "deepseek", "r1", "qwq", "phi-4")):
            return "think_xml"
        return "generic"

    @staticmethod
    def _prompt_ends_with_preopened_thought(model=None, messages=None, chat_template_kwargs=None, model_path: str = "") -> bool:
        """Detects from the model's real Jinja template whether the next turn opens inside a thought channel."""
        ctk = chat_template_kwargs if isinstance(chat_template_kwargs, dict) else {}
        if ctk.get("enable_thinking") is False or str(ctk.get("reasoning_effort", "")).lower() == "off":
            return False
        meta = getattr(model, "metadata", None) if model is not None else None
        tpl = meta.get("tokenizer.chat_template", "") if isinstance(meta, dict) else ""
        if isinstance(tpl, str) and tpl:
            last_is_tool = bool(isinstance(messages, list) and messages and str(messages[-1].get("role", "")).lower() == "tool")
            think_on = bool(ctk.get("enable_thinking", True))
            effort = str(ctk.get("reasoning_effort", "") or "").lower()
            cache_key = (last_is_tool, think_on, effort)
            cache = getattr(model, "_serenity_preopen_cache", None)
            if not isinstance(cache, dict):
                cache = {}
                try:
                    setattr(model, "_serenity_preopen_cache", cache)
                except Exception:
                    pass
            if cache_key in cache:
                return bool(cache[cache_key])
            try:
                import llama_cpp.llama_chat_format as lcf
                probe_msgs = (
                    [
                        {"role": "system", "content": "S"},
                        {"role": "user", "content": "U"},
                        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": {"x": 1}}}]},
                        {"role": "tool", "tool_call_id": "c1", "name": "f", "content": "ok"},
                    ]
                    if last_is_tool
                    else [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
                )
                jfmt = lcf.Jinja2ChatFormatter(template=tpl, eos_token="", bos_token="", add_generation_prompt=True)
                kw = {"enable_thinking": think_on}
                if effort in ("low", "medium", "high", "xhigh", "off"):
                    kw["reasoning_effort"] = effort
                try:
                    rendered = jfmt(messages=probe_msgs, **kw)
                except ValueError:
                    kw.pop("reasoning_effort", None)
                    rendered = jfmt(messages=probe_msgs, **kw)
                res = bool(re.search(
                    r'(?i)(?:<think>|<thought>|<\|think\|>|<\|thought\|>|<\|channel\|?>\s*(?:thought|analysis|reasoning)|<\|content_thinking\|>)\s*$',
                    getattr(rendered, "prompt", "") or "",
                ))
                cache[cache_key] = res
                return res
            except Exception:
                pass
        return ChatbotApp._is_preopened_thought_model(model, model_path)

    @staticmethod
    def _is_qwen4_model(model=None, model_path: str = "") -> bool:
        arch = str((getattr(model, "metadata", None) or {}).get("general.architecture", "")).lower()
        if arch.startswith("qwen4"):
            return True
        return "qwen4" in os.path.basename(model_path or "").lower()

    @staticmethod
    def _is_preopened_thought_model(model=None, model_path: str = "") -> bool:
        meta = getattr(model, "metadata", None) if model is not None else None
        if isinstance(meta, dict) and isinstance(meta.get("tokenizer.chat_template"), str) and meta.get("tokenizer.chat_template"):
            return ChatbotApp._prompt_ends_with_preopened_thought(
                model, [{"role": "user", "content": "Hi"}], {"enable_thinking": True}, model_path
            )
        if ChatbotApp._is_qwen4_model(model, model_path):
            return True
        arch = str((meta or {}).get("general.architecture", "")).lower()
        if arch.startswith(("qwen3", "qwen4", "nemotron_h", "granite", "olmo")) or any(k in arch for k in ("muse", "glimmer", "atem")):
            return True
        base = os.path.basename(model_path or "").lower()
        return any(k in base for k in ("qwen3", "qwen3.5", "qwen3_5", "qwen4", "muse", "glimmer", "atem", "cascade", "lightning", "granite-4", "olmo-3"))

    @staticmethod
    def _get_protocol_clean_patterns(protocol: str = "generic") -> Tuple[List[str], str, str]:
        """Returns (closers_patterns, opener_re_str, tag_clean_pattern) scoped to the active model protocol."""
        common_tool_tags = (
            r'<\/?(?:(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|tool_response|tools|function_calls?|function|invoke|param(?:eter)?|arg_key|arg_value))[^>]*>|'
            r'<\|tool_call>|<tool_call\|>|<\|tool_response>|<tool_response\|>|<\|tool>|<tool\|>|<ctrl42>|<\/ctrl42>|\[TOOL_CALLS\]'
        )
        common_turn_tags = (
            r'<｜(?:start|end)▁of▁sentence｜>|<\|(?:Bot|User|System|Tool)\|>[ \t]*|'
            r'<\|(?:system|user|assistant|tool)\|>[ \t]*|'
            r'[\u27e6\u27e7⟦⟧]|here\'s a thinking process:?|here is a thinking process:?'
        )
        if protocol == "gemma4":
            closers = [
                r'<\|channel>text', r'<\|channel>assistant', r'<\|channel\|>final',
                r'<\|channel\|>text', r'<\|channel\|>assistant', r'<channel\|>', r'<\/channel\|>',
            ]
            openers = r'<\|channel>thought|<channel\s*\|?>|<\|channel\|?>analysis|<\|channel\|?>thought|<\|channel\|?>reasoning|here\'s a thinking process|here is a thinking process'
            tag_pat = (
                r'(?i)<\|channel>thought|<channel\|thought>|<\|channel\|?>analysis|<\|channel\|?>thought|<\|channel\|?>reasoning|'
                r'<\|channel\|?>final|<\|channel\|?>text|<\|channel\|?>assistant|<channel\s*\|?>|<\|channel>text|<\|channel>assistant|<channel\|>|<\/channel\|>|'
                rf'<\|?turn\|?>|<turn\|>|<\/turn>|<eos>|<bos>|{common_tool_tags}|{common_turn_tags}'
            )
            return closers, openers, tag_pat
        if protocol == "think_xml":
            closers = [
                r'<\/think>', r'<\/thought>', r'<\/\|think\|>', r'<\/\|thought\|>',
                r'\[\/THOUGHT\]', r'\[\/thought\]', r'\[\/thinking\]', r'\[\/reasoning\]', r'\[\/DRAFT\]',
                r'[\u27e7⟧]\s*<\/think>', r'[\u27e7⟧]',
            ]
            openers = r'<think>|<thought>|\[DRAFT\]|\[thinking\]|\[thought\]|\[reasoning\]|\[THOUGHT\]|<\|think\|>|<\|thought\|>|<\|im_start\|?>thought|here\'s a thinking process|here is a thinking process|[\u27e6⟦]'
            tag_pat = (
                r'(?i)<think>|<thought>|\[DRAFT\]|\[thinking\]|\[thought\]|\[reasoning\]|\[THOUGHT\]|\[\/THOUGHT\]|'
                r'<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>|<\|think\|>|<\|thought\|>|<\/\|thought>|'
                r'<\|im_start\|?>thought|<\|im_end\|?>|\[\/DRAFT\]|\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|'
                rf'<eos>|<bos>|<s>|</s>|{common_tool_tags}|{common_turn_tags}'
            )
            return closers, openers, tag_pat
        if protocol == "harmony_atem":
            closers = [
                r'<\|start\|>assistant\s+to=(?!self\b)[\w.-]+(?:<\|message\|>)?',
                r'to=(?:user|commentary|final)<\|message\|>',
            ]
            openers = r'to=self|<\|start\|>assistant\s+to=self|<\|message\|>'
            tag_pat = (
                r'(?i)<\|start\|>assistant\s+to=[\w.-]+(?:<\|message\|>)?|'
                r'to=[\w.-]+<\|message\|>|<\|message\|>|<\|start\|>|<\|end\|>|<\|eom\|>|<\|eot\|>|<\|end_of_text\|>|'
                rf'{common_tool_tags}|{common_turn_tags}'
            )
            return closers, openers, tag_pat
        if protocol == "inkling":
            closers = [
                r'(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>',
                r'<\/\|think\|>', r'<\/think>',
            ]
            openers = r'<\|think\|>|<think>|<\|content_thinking\|>|<\|message_model\|>'
            tag_pat = (
                r'(?i)<\/?think>|<\/?\|think\|>|<\|content_thinking\|>|<\|content_text\|>|'
                rf'<\|message_model\|>|<\|end_message\|>|<\|content_model_end_sampling\|>|{common_tool_tags}|{common_turn_tags}'
            )
            return closers, openers, tag_pat
        closers_patterns = [
            r'<\/think>', r'<\/thought>', r'<\/\|think\|>', r'<\/\|thought\|>',
            r'\[\/THOUGHT\]', r'\[\/thought\]', r'\[\/thinking\]', r'\[\/reasoning\]', r'\[\/DRAFT\]',
            r'<\|channel>text', r'<\|channel>assistant', r'<\|channel\|>final', r'<\|channel\|>text', r'<\|channel\|>assistant',
            r'<channel\|>', r'<\/channel\|>',
            r'[\u27e7⟧]\s*<\/think>', r'[\u27e7⟧]',
            r'<\|start\|>assistant\s+to=(?!self\b)[\w.-]+(?:<\|message\|>)?', r'to=(?:user|commentary|final)<\|message\|>',
        ]
        openers = r'<think>|<thought>|\[DRAFT\]|\[thinking\]|\[thought\]|\[reasoning\]|\[THOUGHT\]|<\|channel>thought|<channel\s*\|?>|<\|channel\|?>analysis|<\|channel\|?>thought|<\|channel\|?>reasoning|<\|think\|>|<\|thought\|>|<\|im_start\|?>thought|to=self|here\'s a thinking process|here is a thinking process|[\u27e6⟦]'
        tag_pat = (
            r'(?i)<think>|<thought>|\[DRAFT\]|\[thinking\]|\[thought\]|\[reasoning\]|\[THOUGHT\]|\[\/THOUGHT\]|'
            r'<\|channel>thought|<channel\|thought>|<\|channel\|?>analysis|<\|channel\|?>thought|<\|channel\|?>reasoning|'
            r'<\|channel\|?>final|<\|channel\|?>text|<\|channel\|?>assistant|<channel\s*\|?>|'
            r'<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>|<\|think\|>|<\|thought\|>|<\/\|thought>|'
            r'<\|im_start\|?>thought|<\|im_end\|?>|\[\/DRAFT\]|\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|'
            r'<\|channel>text|<\|channel>assistant|<channel\|>|<\/channel\|>|'
            rf'{common_tool_tags}|<\|?turn\|?>|<turn\|>|<\/turn>|<eos>|<bos>|'
            r'<\|start\|>assistant\s+to=[\w.-]+(?:<\|message\|>)?|'
            r'to=[\w.-]+<\|message\|>|<\|message\|>|<\|start\|>|<\|end\|>|<\|eom\|>|<\|eot\|>|'
            rf'{common_turn_tags}'
        )
        return closers_patterns, openers, tag_pat

    @staticmethod
    def _has_ui_tag_leak(text: str, protocol: str = "generic") -> bool:
        """Returns True if UI chat_history contains leaked wrapper/tool/thought tags for the active protocol."""
        if not text:
            return False
        always_leaks = (
            "<tool_call>", "</tool_call>", "<|tool_call>", "<tool_call|>",
            "<function=", "</function>", "<atem:", "<ctrl42>", "[TOOL_CALLS]",
            "<turn|>", "<|turn>", "<|im_end|>", "<|im_start|>", "<|eom|>",
            "<|eot|>", "<|start|>", "<|message|>", "to=self", "to=commentary",
        )
        if any(t in text for t in always_leaks) or re.search(r'(?im)^\s*call:[a-zA-Z_][\w_]*\s*\{', text):
            return True
        if protocol == "gemma4":
            return any(t in text for t in ("<|channel>", "<channel|>"))
        if protocol == "think_xml":
            return any(t in text for t in ("<think>", "</think>", "<thought>", "</thought>"))
        if protocol == "inkling":
            return any(t in text for t in ("<|content_thinking|>", "<|content_text|>", "</|think|>"))
        if protocol == "harmony_atem":
            return False
        return any(t in text for t in ("<think>", "</think>", "<thought>", "</thought>", "<|channel>", "<channel|>", "<|content_thinking|>", "<|content_text|>"))

    def _build_chat_template_kwargs(self, thinking_enabled: bool, r_strength: str = "medium") -> Dict[str, Any]:
        rs = str(r_strength or "medium").lower().strip()
        tpl = str(((getattr(getattr(self, "model", None), "metadata", None) or {}) if isinstance(getattr(getattr(self, "model", None), "metadata", None), dict) else {}).get("tokenizer.chat_template", ""))
        if self._is_qwen4_model(getattr(self, "model", None), getattr(self, "model_path", "")):
            if not thinking_enabled or rs == "off":
                return {"enable_thinking": False, "reasoning_effort": "off"}
            q4_effort = rs if rs in ("low", "high", "xhigh") else "high"
            return {"enable_thinking": True, "reasoning_effort": q4_effort}
        effort_mapped = rs if rs in ("low", "medium", "high", "xhigh") else "medium"
        res: Dict[str, Any] = {
            "enable_thinking": bool(thinking_enabled),
            "reasoning_effort": effort_mapped if thinking_enabled else "low",
            "reasoning_strength": rs if thinking_enabled else "low",
        }
        if "truncate_history_thinking" in tpl:
            res["truncate_history_thinking"] = True
        return res

    @staticmethod
    def _create_llama_instance(**llama_kwargs):
        """Instantiate Llama, bridging chat_template_kwargs, override_tensors, and n_rs_seq when unsupported by wheel."""
        try:
            from System.serenity_utils import patch_llama_chat_template_kwargs
            patch_llama_chat_template_kwargs()
        except Exception:
            pass
        use_cuda_host = bool(llama_kwargs.pop("use_cuda_host", False))
        n_rs_seq = int(llama_kwargs.pop("n_rs_seq", 0) or 0)
        moe_cache_mib = int(llama_kwargs.pop("moe_cache_mib", 0) or 0)
        moe_cache_cpu_share = float(llama_kwargs.pop("moe_cache_cpu_share", 0.90) or 0.90)
        override_tensors = llama_kwargs.get("override_tensors")
        try:
            import inspect as _inspect
            _sig_params = _inspect.signature(Llama.__init__).parameters
        except Exception:
            _sig_params = {}

        if "n_rs_seq" in _sig_params and n_rs_seq > 0:
            llama_kwargs["n_rs_seq"] = n_rs_seq
        if "moe_cache_mib" in _sig_params and moe_cache_mib > 0:
            llama_kwargs["moe_cache_mib"] = moe_cache_mib
        if "moe_cache_cpu_share" in _sig_params and moe_cache_mib > 0:
            llama_kwargs["moe_cache_cpu_share"] = moe_cache_cpu_share

        c_arr, keepalive = (None, [])
        if (
            override_tensors
            and "override_tensors" not in _sig_params
            and llama_cpp is not None
            and Llama is getattr(llama_cpp, "Llama", None)
        ):
            c_arr, keepalive = ChatbotApp._build_tensor_buft_overrides(override_tensors)

        need_rs_wrap = n_rs_seq > 0 and "n_rs_seq" not in _sig_params
        need_moe_cache_wrap = moe_cache_mib > 0 and "moe_cache_mib" not in _sig_params
        need_ctx_wrap = (
            (need_rs_wrap or need_moe_cache_wrap)
            and llama_cpp is not None
            and Llama is getattr(llama_cpp, "Llama", None)
        )

        if c_arr is not None or need_ctx_wrap:
            from llama_cpp import _internals as _lcpp_internals
            with ChatbotApp._LLAMA_OVERRIDE_LOCK:
                if c_arr is not None and not getattr(_lcpp_internals.LlamaModel.__init__, "_serenity_buft_wrapped", False):
                    _orig_lm_init = _lcpp_internals.LlamaModel.__init__

                    def _wrapped_lm_init(self_lm, *args, **kwargs):
                        pending = getattr(ChatbotApp._LLAMA_OVERRIDE_TLS, "pending_buft", None)
                        if pending is not None:
                            p_arr, _p_keep, p_cuda_host = pending
                            mparams = kwargs.get("params")
                            if mparams is not None and hasattr(mparams, "tensor_buft_overrides"):
                                mparams.tensor_buft_overrides = ctypes.cast(p_arr, ctypes.c_void_p)
                                self_lm._c_buft_overrides_keepalive = (p_arr, _p_keep)
                            if mparams is not None and hasattr(mparams, "no_host"):
                                mparams.no_host = not bool(p_cuda_host)
                        return _orig_lm_init(self_lm, *args, **kwargs)

                    _wrapped_lm_init._serenity_buft_wrapped = True
                    _lcpp_internals.LlamaModel.__init__ = _wrapped_lm_init

                if need_ctx_wrap and hasattr(_lcpp_internals, "LlamaContext") and not getattr(_lcpp_internals.LlamaContext.__init__, "_serenity_ctx_wrapped", False):
                    _orig_lc_init = _lcpp_internals.LlamaContext.__init__

                    def _wrapped_lc_init(self_lc, *args, **kwargs):
                        pending_rs = int(getattr(ChatbotApp._LLAMA_OVERRIDE_TLS, "pending_ctx_n_rs_seq", 0) or 0)
                        pending_moe = getattr(ChatbotApp._LLAMA_OVERRIDE_TLS, "pending_ctx_moe_cache", None)
                        cparams = kwargs.get("params")
                        if cparams is not None:
                            if pending_rs > 0 and hasattr(cparams, "n_rs_seq"):
                                cparams.n_rs_seq = pending_rs
                            if pending_moe is not None:
                                _mc_bytes, _mc_share = pending_moe
                                if _mc_bytes > 0 and hasattr(cparams, "moe_cache_size"):
                                    cparams.moe_cache_size = int(_mc_bytes)
                                    if hasattr(cparams, "moe_cache_cpu_share"):
                                        cparams.moe_cache_cpu_share = float(_mc_share)
                        return _orig_lc_init(self_lc, *args, **kwargs)

                    _wrapped_lc_init._serenity_ctx_wrapped = True
                    _lcpp_internals.LlamaContext.__init__ = _wrapped_lc_init

            if c_arr is not None:
                ChatbotApp._LLAMA_OVERRIDE_TLS.pending_buft = (c_arr, keepalive, use_cuda_host)
            if need_rs_wrap:
                ChatbotApp._LLAMA_OVERRIDE_TLS.pending_ctx_n_rs_seq = n_rs_seq
            if need_moe_cache_wrap:
                ChatbotApp._LLAMA_OVERRIDE_TLS.pending_ctx_moe_cache = (int(moe_cache_mib) * 1024 * 1024, moe_cache_cpu_share)
            try:
                if "mtp_model_path" not in _sig_params:
                    llama_kwargs.pop("mtp_model_path", None)
                if "n_mtp_steps" not in _sig_params:
                    llama_kwargs.pop("n_mtp_steps", None)
                mdl = Llama(**llama_kwargs)
            finally:
                ChatbotApp._LLAMA_OVERRIDE_TLS.pending_buft = None
                ChatbotApp._LLAMA_OVERRIDE_TLS.pending_ctx_n_rs_seq = 0
                ChatbotApp._LLAMA_OVERRIDE_TLS.pending_ctx_moe_cache = None
            if c_arr is not None:
                mdl._c_buft_overrides_keepalive = (c_arr, keepalive)
                _host_label = "CUDA_Host (no_host=False)" if use_cuda_host else "CPU_REPACK (no_host=True)"
                print(f"[ENGINE] Applied Ctypes tensor_buft_overrides: {override_tensors} -> {_host_label}")
            if need_moe_cache_wrap:
                print(f"[ENGINE] Applied Ctypes MoE GPU Cache: {moe_cache_mib} MiB (cpu_share={moe_cache_cpu_share:.2f})")
            _patch_model_bos_chat_handler(mdl)
            return mdl

        if "mtp_model_path" not in _sig_params:
            llama_kwargs.pop("mtp_model_path", None)
        if "n_mtp_steps" not in _sig_params:
            llama_kwargs.pop("n_mtp_steps", None)
        mdl = Llama(**llama_kwargs)
        _patch_model_bos_chat_handler(mdl)
        return mdl

    def _resolve_moe_override_config(
        self,
        model_path: str,
        n_ctx: int = 8192,
        k_fmt: Optional[str] = None,
        v_fmt: Optional[str] = None,
        n_ubatch: int = 512,
        swa_full: bool = False,
    ):
        """Resolve MoE partial GPU + CPU_REPACK overrides and use_mmap strictly for MoE models matching model_path."""
        cfg = getattr(self, "config", {}) or {}
        hao_preset = str(cfg.get("hao_preset", "Auto") or "Auto")
        k_fmt_use = str(k_fmt or cfg.get("k_cache_type", "q8_0") or "q8_0").lower()
        v_fmt_use = str(v_fmt or cfg.get("v_cache_type", "q8_0") or "q8_0").lower()
        abs_path = os.path.abspath(model_path) if model_path else ""
        raw_plan = getattr(self, "_last_moe_plan", None) or {}
        matching_plan = raw_plan if (abs_path and raw_plan.get("model_path") == abs_path) else {}

        total_blocks = 0
        sliding_window = 0
        exact_spine_mb = 0.0
        exact_exp_mb = 0.0
        exp_block_count = 0
        exp_block_indices: List[int] = []
        has_lazy_ple = False
        arch = ""
        full_attn_interval = 0
        head_count_kv = 0
        attn_layer_count = 0
        key_length = 0
        value_length = 0
        trunk_blocks = 0
        loop_start = 0
        loop_end = 0
        if matching_plan:
            is_moe_model = bool(matching_plan.get("is_moe"))
            total_blocks = int(matching_plan.get("total_blocks", 0) or 0)
            sliding_window = int(matching_plan.get("sliding_window", 0) or 0)
            exact_spine_mb = float(matching_plan.get("non_exp_mb", 0.0) or 0.0)
            has_lazy_ple = bool(matching_plan.get("has_lazy_ple"))
            arch = str(matching_plan.get("architecture", "") or "")
            full_attn_interval = int(matching_plan.get("full_attention_interval", 0) or 0)
            head_count_kv = int(matching_plan.get("head_count_kv", 0) or 0)
            attn_layer_count = int(matching_plan.get("attn_layer_count", 0) or 0)
            exp_block_indices = list(matching_plan.get("exp_block_indices") or [])
            key_length = int(matching_plan.get("key_length", 0) or 0)
            value_length = int(matching_plan.get("value_length", 0) or 0)
            trunk_blocks = int(matching_plan.get("trunk_blocks", 0) or 0) or total_blocks
            loop_start = int(matching_plan.get("loop_start", 0) or 0)
            loop_end = int(matching_plan.get("loop_end", 0) or 0)
        else:
            meta = ChatbotApp._read_gguf_header_meta(model_path)
            total_blocks = int(meta.get("block_count", 0) or 0)
            sliding_window = int(meta.get("sliding_window", 0) or 0)
            exact_spine_mb = float(meta.get("non_exp_mb", 0.0) or 0.0)
            exact_exp_mb = float(meta.get("exp_mb", 0.0) or 0.0)
            exp_block_count = int(meta.get("exp_block_count", 0) or 0)
            exp_block_indices = list(meta.get("exp_block_indices") or [])
            has_lazy_ple = bool(meta.get("has_lazy_ple"))
            arch = str(meta.get("architecture", "") or "")
            full_attn_interval = int(meta.get("full_attention_interval", 0) or 0)
            head_count_kv = int(meta.get("head_count_kv", 0) or 0)
            attn_layer_count = int(meta.get("attn_layer_count", 0) or 0)
            key_length = int(meta.get("key_length", 0) or 0)
            value_length = int(meta.get("value_length", 0) or 0)
            nextn_cnt = int(meta.get("nextn_predict_layers", 0) or 0)
            trunk_blocks = (total_blocks - nextn_cnt) if (nextn_cnt > 0 and total_blocks > nextn_cnt) else total_blocks
            loop_start = int(meta.get("loop_start", 0) or 0)
            loop_end = int(meta.get("loop_end", 0) or 0)
            if meta["header_parsed"]:
                is_moe_model = meta["expert_count"] > 0
            else:
                is_moe_model = any(
                    k in os.path.basename(model_path).lower() for k in ("a4b", "a3b", "moe", "26b")
                )

        effective_plan = dict(matching_plan) if matching_plan else {}
        if is_moe_model and hao_preset == "exps=CPU":
            override_tensors = ["exps=CPU"]
        elif is_moe_model and hao_preset in ("Auto", "CUDA_Host"):
            gpu_exp_layers = 0
            if arch == "qwen4exp" and not matching_plan and len(exp_block_indices) == 1 and (trunk_blocks or total_blocks) > 1:
                exp_block_indices = []
            moe_count = len(exp_block_indices) or exp_block_count or trunk_blocks or total_blocks
            if matching_plan and "gpu_exp_layers" in matching_plan:
                gpu_exp_layers = int(matching_plan.get("gpu_exp_layers", 0) or 0)
            elif total_blocks > 0 and model_path and os.path.exists(model_path):
                free_vram_mb = ChatbotApp._get_nvml_free_vram_mib(self)
                if free_vram_mb is None:
                    virt_vram = float(getattr(self, "state", {}).get("virtual_vram", 0) or 0)
                    free_vram_mb = max(0.0, virt_vram - 500.0) if virt_vram > 0 else 0.0
                if free_vram_mb and free_vram_mb > 0:
                    file_mb = os.path.getsize(model_path) / (1024 * 1024)
                    spine_mb = exact_spine_mb if exact_spine_mb > 0 else (file_mb * 0.12)
                    per_layer_exp_mb = (exact_exp_mb if exact_exp_mb > 0 else (file_mb * 0.88)) / max(1, moe_count)
                    kv_mb = ChatbotApp._estimate_kv_cache_vram_mb(
                        n_ctx,
                        sliding_window,
                        k_fmt=k_fmt_use,
                        v_fmt=v_fmt_use,
                        n_ubatch=n_ubatch,
                        swa_full=swa_full,
                        arch=arch,
                        block_count=trunk_blocks or total_blocks,
                        full_attn_interval=full_attn_interval,
                        head_count_kv=head_count_kv,
                        key_length=key_length,
                        value_length=value_length,
                        attn_layer_count=attn_layer_count,
                    )
                    st = getattr(self, "state", {}) or {}
                    extra_safety = max(0.0, float(st.get("safety_margin_mb", 200) or 200) - 200.0)
                    gpu_exp_layers, leftover_vram_mb = ChatbotApp._compute_moe_gpu_exp_layers(
                        vram_budget_mb=float(free_vram_mb),
                        spine_mb=spine_mb,
                        kv_mb=kv_mb,
                        per_layer_exp_mb=per_layer_exp_mb,
                        total_blocks=moe_count,
                        n_ubatch=n_ubatch,
                        vram_floor_mb=250.0 + extra_safety,
                        layer_offset=int(st.get("vram_layer_offset", 0) or 0),
                    )
                    cache_leftover_mb = max(0, int(leftover_vram_mb - (gpu_exp_layers * per_layer_exp_mb)))
                    moe_cache_mib = cache_leftover_mb if (gpu_exp_layers < moe_count and cache_leftover_mb >= 256) else 0
                    moe_cache_cpu_share = 0.90 if moe_cache_mib <= 2048 else 0.15
                    if moe_cache_mib > 0:
                        effective_plan["moe_cache_mib"] = moe_cache_mib
                        effective_plan["moe_cache_cpu_share"] = moe_cache_cpu_share
                    effective_plan["gpu_exp_layers"] = gpu_exp_layers
                    cache_tag = f", moe_cache={moe_cache_mib} MiB" if moe_cache_mib > 0 else ""
                    print(
                        f"[ENGINE] MoE Auto Split: {gpu_exp_layers}/{moe_count} expert layers in VRAM "
                        f"(free={free_vram_mb:.0f} MiB, spine={spine_mb:.0f} MiB, kv={kv_mb:.0f} MiB, exp/blk={per_layer_exp_mb:.0f} MiB{cache_tag})"
                    )
            if arch.lower() == "inkling2_loop" and loop_end <= loop_start and total_blocks > 6:
                loop_start, loop_end = 6, min(18, total_blocks)
            override_tensors = (
                ChatbotApp._build_partial_moe_exps_override(
                    total_blocks, gpu_exp_layers, loop_start=loop_start, loop_end=loop_end, exp_block_indices=exp_block_indices
                )
                if total_blocks > 0
                else ["exps=CPU"]
            )
        else:
            override_tensors = []

        if has_lazy_ple:
            use_mmap_val = True
            print(f"[ENGINE] Lazy PLE/Engram detected ({arch or 'ple'}): keeping use_mmap=True for SSD on-demand reads.")
        else:
            use_mmap_val = False if (override_tensors and HardwareProfile.get_total_ram_gb() >= 20) else True
        return override_tensors, use_mmap_val, effective_plan, is_moe_model

    def _load_model_worker(self, target_level, target_tier, is_subagent_swap=False, load_gen=None):
        lock = getattr(self, "_model_load_lock", None)
        inf_lock = None
        if not is_subagent_swap:
            # Serialize against active generation: never evacuate/load weights while a
            # worker is mid-decode on the shared llama_cpp instance (native abort vector).
            # Subagent swaps are skipped because `model_swap_synchronous` already holds
            # the inference lock on the calling thread (acquiring here would deadlock
            # against its done_event wait).
            inf_lock = _gate_for(self)
            if not inf_lock.acquire(timeout=30):
                print("[APEX WARNING] Inference lock busy >30s before model load; proceeding anyway (generation may be stuck).", flush=True)
                inf_lock = None
        try:
            with (lock if lock is not None else contextlib.nullcontext()):
                if not is_subagent_swap:
                    if (load_gen is not None and load_gen != getattr(self, "_load_gen", load_gen)) or (
                        getattr(self, "stop_process", None) and self.stop_process.is_set()
                    ):
                        return None
                if getattr(self, "model", None) is not None:
                    ChatbotApp._evacuate_model_vram(self, "[APEX] Evacuating leftover model inside load lock...")
                return self._load_model_worker_locked(target_level, target_tier, is_subagent_swap=is_subagent_swap, load_gen=load_gen)
        finally:
            if inf_lock is not None:
                inf_lock.release()

    def _load_model_worker_locked(self, target_level, target_tier, is_subagent_swap=False, load_gen=None):
        try:
            if not self.model_path or not os.path.exists(self.model_path): raise FileNotFoundError(f"No file: {self.model_path}")
            specs = self._auto_tune_params(target_level, target_tier)
            n_layers = specs["n_gpu_layers"]; n_ctx = specs["n_ctx"]; extra = specs["extra_args"]
            
            if self.config.get("auto_vram_offload", False):
                live_free = ChatbotApp._get_nvml_free_vram_mib(self)
                virt_vram = self.state.get("virtual_vram", 0)
                if live_free is not None and live_free > 0:
                    vram_target = int(min(live_free, virt_vram) if virt_vram > 0 else live_free)
                elif virt_vram > 0:
                    vram_target = max(512, int(virt_vram - 500))
                else:
                    vram_target = 5400
                
                n_layers = self.calculate_dynamic_gpu_layers(self.model_path, n_ctx, targeted_reserve_vram_mb=vram_target)
                specs["n_gpu_layers"] = n_layers

            self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] Target: {target_tier} (Level {target_level}) | Layers: {n_layers} | Ctx: {n_ctx} | Extra: {extra}"})
            print(f"Loading {os.path.basename(self.model_path)} | Layers: {n_layers} | Ctx: {n_ctx} | Extra: {extra}")
            
            # Massive Context KV Manager
            if TRI_ATTENTION_ENABLED:
                self.sync_oversight_controller()
                hist_dir = self.get_user_history_dir() if hasattr(self, "get_user_history_dir") else self.dirs.get("History")
                self.kv_manager = KVManager(
                    max_context_tokens=n_ctx,
                    prune_ratio=TRI_ATTENTION_BUDGET,
                    fluff_trim_enabled=bool(self.config.get("fluff_trim_enabled", True)),
                    fluff_trim_endpoint=str(self.config.get("fluff_trim_endpoint", "")) or None,
                    oversight_controller=getattr(self, "oversight_controller", None),
                    backup_guard=getattr(self, "backup_guard", None) if (self.config.get("auto_backup_before_trim", True) and self.config.get("kv_trim_oversight_enabled", False)) else None,
                    history_dir=hist_dir,
                    vault_manager=getattr(self, "vault_manager", None),
                    active_level=int(target_level or 3),
                    kv_trim_oversight_enabled=bool(self.config.get("kv_trim_oversight_enabled", False)),
                )
            
            chat_handler = None
            # VRAM Diagnostic
            if SYSTEM_MONITOR_LOADED and self.gpu_handle:
                m = nvidia_ml.nvmlDeviceGetMemoryInfo(self.gpu_handle)
                print(f"[VRAM] Before Swap: {m.used/1024**2:.0f}MB / {m.total/1024**2:.0f}MB (Free: {m.free/1024**2:.0f}MB)")

            # Scan for adjacent projector in the same directory as the model
            adjacent_proj = None
            if self.model_path:
                model_dir = os.path.dirname(self.model_path)
                if os.path.exists(model_dir):
                    for f in os.listdir(model_dir):
                        fl = f.lower()
                        if fl.endswith(".mmproj") or ("mmproj" in fl and fl.endswith(".gguf")) or ("projector" in fl and fl.endswith(".gguf")):
                            adjacent_proj = os.path.join(model_dir, f)
                            break

            is_gemma_family = "gemma" in self.model_path.lower() if self.model_path else False

            if target_tier.startswith("vision_"):
                proj_path = self.model_paths.get(f"{target_tier}_projector")
                if not proj_path or not os.path.exists(proj_path):
                    proj_path = self._find_projector_for_model(self.model_path, interactive=True)
                
                if proj_path and os.path.exists(proj_path):
                    try:
                        from llama_cpp.llama_chat_format import Llava15ChatHandler
                        chat_handler = Llava15ChatHandler(clip_model_path=proj_path, verbose=True)
                        _configure_mm_chat_handler(chat_handler, self.model_path)
                        print(f"Vision Projector Loaded: {os.path.basename(proj_path)}")
                    except Exception as e:
                        print(f"Warning: Failed to load vision projector '{proj_path}': {e}")
            else:
                has_active_multimedia = False
                if self.state.get("staged_attachments"):
                    if any(a.get("type") in ["image", "audio", "video"] for a in self.state["staged_attachments"]):
                        has_active_multimedia = True
                if self.state.get("staged_multimodal"):
                    has_active_multimedia = True
                if hasattr(self, "messages") and self.messages:
                    for msg in self.messages:
                        content = msg.get("content")
                        if isinstance(content, list):
                            for part in content:
                                if isinstance(part, dict) and part.get("type") in ["image_url", "input_audio"]:
                                    has_active_multimedia = True
                                    break
                        if has_active_multimedia:
                            break

                proj_path = adjacent_proj or self._find_projector_for_model(self.model_path)
                if proj_path and os.path.exists(proj_path) and has_active_multimedia:
                    try:
                        from llama_cpp.llama_chat_format import Llava15ChatHandler
                        chat_handler = Llava15ChatHandler(clip_model_path=proj_path, verbose=True)
                        _configure_mm_chat_handler(chat_handler, self.model_path)
                        proj_name = os.path.basename(adjacent_proj) if adjacent_proj else "None"
                        print(f"Inline Vision Projector Loaded: {proj_name}")
                    except Exception as e:
                        print(f"Warning: Failed to load inline vision projector '{adjacent_proj}': {e}")
            
            # --- APEX VRAM SCOUT (1024MB Rule) ---
            if SYSTEM_MONITOR_LOADED and self.gpu_handle and not self.config.get("auto_vram_offload", False):
                try:
                    mem = nvidia_ml.nvmlDeviceGetMemoryInfo(self.gpu_handle)
                    total_mb = mem.total / (1024**2)
                    free_mb = mem.free / (1024**2)
                    
                    # Reserve 1200MB (1.2GB) safe system overhead estimation
                    vram_buffer = 1200
                    available_for_layers = free_mb - vram_buffer
                    
                    # [VRAM SCOUT] RATIONALE: Keep mmproj on high-speed VRAM to prevent 90s lag.
                    # Enforce a hard cap even for manual settings if they would cause OOM
                    _scout_hao = str(self.config.get("hao_preset", "Auto") or "Auto")
                    _scout_path_l = self.model_path.lower()
                    _scout_is_moe = any(k in _scout_path_l for k in ("a4b", "a3b", "moe", "26b"))
                    if _scout_is_moe and _scout_hao in ("exps=CPU", "Auto"):
                        layer_size_mb = 70  # Non-expert spine only (experts pinned to System RAM)
                    else:
                        layer_size_mb = 110 if ("12b" in _scout_path_l or _scout_is_moe) else 85
                    if available_for_layers > 0:
                        estimated_max = int(available_for_layers / layer_size_mb)
                        if n_layers == -1 or n_layers > estimated_max:
                            if n_layers != -1:
                                print(f"[VRAM SCOUT] Manual setting {n_layers} exceeds safe limit {estimated_max}. Capping.")
                            n_layers = max(0, min(99, estimated_max))
                    else:
                        n_layers = 0
                    
                    # Apply "Layer Drop" offset if active
                    layer_offset = self.state.get("vram_layer_offset", 0)
                    if layer_offset != 0:
                        n_layers = max(0, n_layers + layer_offset)
                        print(f"[APEX] Applying Layer Drop offset: {layer_offset} (Target: {n_layers})")

                    print(f"[VRAM SCOUT] Total: {total_mb:.0f}MB | Free: {free_mb:.0f}MB | Budget: {available_for_layers:.0f}MB | Layers: {n_layers}")
                except Exception as e:
                    print(f"[VRAM SCOUT] Failed: {e}")

            # Clean way to initialize without collisions
            params = extra.copy()
            use_flash = params.pop('flash_attn', True)
            
            # Resolve dynamic KV cache types from config/specs
            # Resolve validated universal KV cache types
            import llama_cpp as lcpp
            cache_map = {
                "f32": getattr(lcpp, "GGML_TYPE_F32", 0),
                "f16": getattr(lcpp, "GGML_TYPE_F16", 1),
                "fp16": getattr(lcpp, "GGML_TYPE_F16", 1),
                "q8_0": getattr(lcpp, "GGML_TYPE_Q8_0", 8),
                "q6_0": getattr(lcpp, "GGML_TYPE_Q6_0", getattr(lcpp, "GGML_TYPE_Q8_0", 8)),
                "q5_1": getattr(lcpp, "GGML_TYPE_Q5_1", 7),
                "q5_0": getattr(lcpp, "GGML_TYPE_Q5_0", 6),
                "q4_1": getattr(lcpp, "GGML_TYPE_Q4_1", 3),
                "q4_0": getattr(lcpp, "GGML_TYPE_Q4_0", 2),
                "iq4_nl": getattr(lcpp, "GGML_TYPE_IQ4_NL", 20),
                "turbo3_tcq": getattr(lcpp, "GGML_TYPE_TURBO3_TCQ", getattr(lcpp, "GGML_TYPE_Q4_0", 2)),
                "turbo2_tcq": getattr(lcpp, "GGML_TYPE_TURBO2_TCQ", getattr(lcpp, "GGML_TYPE_Q4_0", 2)),
            }
            
            # Retrieve independent K/V Cache selections from config (Backburner #100)
            UNIVERSAL_KV = {"fp16", "f16", "q8_0", "q6_0", "q5_1", "q5_0", "q4_1", "q4_0", "iq4_nl", "turbo3_tcq", "turbo2_tcq", "f32"}
            k_fmt = self.config.get("k_cache_type", params.pop("cache_type_k", "q8_0")).lower()
            v_fmt = self.config.get("v_cache_type", params.pop("cache_type_v", "q8_0")).lower()
            if k_fmt not in UNIVERSAL_KV:
                print(f"[APEX] Warning: Unsupported K cache format '{k_fmt}'. Falling back to 'q8_0'.")
                k_fmt = "q8_0"
            if v_fmt not in UNIVERSAL_KV:
                print(f"[APEX] Warning: Unsupported V cache format '{v_fmt}'. Falling back to 'q8_0'.")
                v_fmt = "q8_0"
            
            t_k = cache_map.get(k_fmt, getattr(lcpp, "GGML_TYPE_Q8_0", 8))
            t_v = cache_map.get(v_fmt, getattr(lcpp, "GGML_TYPE_Q8_0", 8))
            
            is_kv_quantized = (t_k != getattr(lcpp, "GGML_TYPE_F16", 1)) or (t_v != getattr(lcpp, "GGML_TYPE_F16", 1))
            is_gemma_family = "gemma" in (self.model_path.lower() if self.model_path else "")
            is_muse_model = any(k in (self.model_path.lower() if self.model_path else "") for k in ["muse", "glimmer", "onyx", "atem"])
            
            # Detect GPU Compute Capability for Legacy (sm_86 and older: Pascal sm_61, Turing sm_75, Ampere sm_86)
            cc_major, cc_minor = 8, 6
            if SYSTEM_MONITOR_LOADED and getattr(self, "gpu_handle", None):
                try:
                    cc = nvidia_ml.nvmlDeviceGetCudaComputeCapability(self.gpu_handle)
                    if isinstance(cc, (tuple, list)) and len(cc) >= 2:
                        cc_major, cc_minor = int(cc[0]), int(cc[1])
                except Exception:
                    pass

            # Pre-Ampere (< sm_80, e.g. Pascal sm_61 / Maxwell sm_52 / Turing sm_75 without quantized FA kernels):
            if cc_major < 8 and is_kv_quantized:
                print(f"[LEGACY ARCH GUARD] GPU sm_{cc_major}{cc_minor} (< sm_80) detected. Falling back KV cache to f16 and Flash Attention OFF for stability.")
                t_k = getattr(lcpp, "GGML_TYPE_F16", 1)
                t_v = getattr(lcpp, "GGML_TYPE_F16", 1)
                k_fmt, v_fmt = "f16", "f16"
                is_kv_quantized = False
                use_flash = False

            # Flash Attention Logic:
            # - Muse-Glimmer SWA/NoPE hybrid attention requires flash_attn=False on f16 KV to prevent logit corruption.
            # - Quantized KV cache (q8_0, q4_0) strictly requires Flash Attention in llama.cpp to initialize context.
            if is_muse_model and not is_kv_quantized:
                print("[ENGINE] Muse-Glimmer hybrid SWA detected. Disabling Flash Attention for attention logit stability.")
                use_flash = False
            elif is_kv_quantized:
                print("[SYSTEM Note] Quantized KV cache detected. Enforcing Flash Attention ON to ensure context initialization.")
                use_flash = True

            extra["flash_attn"] = use_flash
            print(f"[ENGINE] Final Attention Configuration: Flash Attention = {use_flash} | KV: K={k_fmt}, V={v_fmt}")

            
            swa_kv = self.config.get("swa_kv_cache", "Auto")
            no_kv_offload = True if swa_kv == "CPU Only" else False
            try:
                import inspect as _inspect_swa
                _llama_sig_params = _inspect_swa.signature(Llama.__init__).parameters
            except Exception:
                _llama_sig_params = {}
            swa_full_val = True
            if "swa_full" in _llama_sig_params and swa_kv != "Full" and n_ctx > 2048:
                params["swa_full"] = False
                swa_full_val = False

            resolved_n_ubatch = 512
            gguf_meta = ChatbotApp._read_gguf_header_meta(self.model_path)
            resolved_n_rs_seq = (
                2
                if (
                    gguf_meta.get("architecture") == "qwen4exp"
                    or int(gguf_meta.get("full_attention_interval") or 0) > 1
                )
                else 0
            )
            override_tensors, use_mmap_val, moe_plan, _is_moe_model = self._resolve_moe_override_config(
                self.model_path,
                n_ctx=n_ctx,
                k_fmt=k_fmt,
                v_fmt=v_fmt,
                n_ubatch=resolved_n_ubatch,
                swa_full=swa_full_val,
            )
            resolved_n_ubatch = ChatbotApp._apply_inkling2_loop_ubatch_guard(
                gguf_meta, override_tensors, n_layers, resolved_n_ubatch
            )
            resolved_n_batch = max(2048 if override_tensors else 1024, self.n_batch_config.get(target_tier, 512))
            use_cuda_host = bool(override_tensors and str(self.config.get("hao_preset", "Auto") or "Auto") == "CUDA_Host")

            # Pass llama.cpp GPU MoE popular-expert cache flags (bridged to cparams.moe_cache_size in _create_llama_instance)
            if override_tensors and moe_plan.get("moe_cache_mib", 0) > 0:
                params["moe_cache_mib"] = int(moe_plan["moe_cache_mib"])
                params["moe_cache_cpu_share"] = float(moe_plan.get("moe_cache_cpu_share", 0.90))

            # --- Hardware Priority Lock ---
            HardwareProfile.pin_to_p_cores()
            HardwareProfile.set_priority("above_normal") # ABOVE_NORMAL as per mission

            # --- Wit-Layer: Init ---
            self.process_queue.put({"status": "status_phase", "phase": "loading", "details": f"Initializing {target_tier.upper()} core..."})
            self.process_queue.put({"status": "thinking_status", "content": f"Loading {target_tier.upper()} core..."})

            # --- CORRECTION: Dynamic Formatting and Parameters for Gemma-4 & Inkling-2 Hardening ---
            is_gemma_family = "gemma" in self.model_path.lower()
            is_inkling_family = "inkling" in self.model_path.lower()
            
            # Gemma 4 & Inkling-2 handle format processing natively; do NOT force llava-v1.5 formatting rules
            resolved_format = None
            if chat_handler:
                resolved_format = None if (is_gemma_family or is_inkling_family) else "llava-v1.5"
                
            # Keep system tokens in cache window (Calculate length of persona rules roughly)
            resolved_n_keep = max(1, len(PERSONA_PROMPTS.get(target_level, "")) // 4) if chat_handler else 0

            # Speculative MTP Drafting Setup
            draft_model = None
            mtp_model_path = None
            assistant_path = None
            
            # Models smaller than 4GB bypass MTP by nature
            is_small_model = False
            if self.model_path and os.path.exists(self.model_path):
                try:
                    if os.path.getsize(self.model_path) < (4 * 1024**3):
                        is_small_model = True
                except Exception:
                    pass

            if self.config.get("speculative_drafting", False) and not target_tier.startswith("vision_") and not chat_handler and not is_small_model:
                from System.mtp_combo_scanner import has_baked_in_mtp
                if has_baked_in_mtp(self.model_path):
                    msg = f"[MTP] Native Baked-in MTP layers sensed for {os.path.basename(self.model_path)}. Decoding natively without external drafter."
                    print(f"[Core] {msg}")
                    self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] {msg}"})
                    draft_model = None
                else:
                    mtp_mapping = self.config.get("mtp_mapping", {})
                    
                    # 1. Check persistent MTP mapping first
                    norm_main = os.path.normcase(os.path.abspath(self.model_path)) if self.model_path else ""
                    if self.model_path in mtp_mapping and os.path.exists(mtp_mapping[self.model_path]):
                        cand = mtp_mapping[self.model_path]
                        if norm_main and os.path.normcase(os.path.abspath(cand)) != norm_main:
                            assistant_path = cand
                        else:
                            del mtp_mapping[self.model_path]
                            self.config["mtp_mapping"] = mtp_mapping
                            if hasattr(self, 'save_config'):
                                self.save_config()
                    else:
                        # 2. Search for assistant model in same directory first, then parent directory (excluding main model itself)
                        if self.model_path:
                            candidate_dirs = [os.path.dirname(self.model_path), os.path.dirname(os.path.dirname(self.model_path))]
                            for model_dir in candidate_dirs:
                                if assistant_path: break
                                if os.path.exists(model_dir):
                                    for f in os.listdir(model_dir):
                                        cand_path = os.path.join(model_dir, f)
                                        if (
                                            f.lower().endswith(".gguf")
                                            and norm_main
                                            and os.path.normcase(os.path.abspath(cand_path)) != norm_main
                                            and any(k in f.lower() for k in ["assistant", "mtp", "dflash", "drafter"])
                                        ):
                                            assistant_path = cand_path
                                            break
                        
                        # 3. Diagnostic notice if no companion drafter found
                        if not assistant_path and self.model_path:
                            print(f"[Core] No assistant drafter automatically found for {os.path.basename(self.model_path)}.")
                    
                    if assistant_path and os.path.exists(assistant_path) and os.path.normcase(os.path.abspath(assistant_path)) != norm_main:
                        from System.mtp_combo_scanner import is_mtp_assistant
                        if is_mtp_assistant(assistant_path):
                            if self.config.get("enable_native_mtp", False):
                                mtp_model_path = assistant_path
                                draft_model = None
                                msg = f"[MTP] Native companion MTP assistant detected: {os.path.basename(assistant_path)}"
                                print(f"[Core] {msg}")
                                self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] {msg}"})
                                self.process_queue.put({"status": "log_update", "content": f"\n{msg}\n"})
                            else:
                                print(f"[ENGINE] [MTP] Companion assistant '{os.path.basename(assistant_path)}' detected. Native MTP bypassed (engine stability guard; enable 'enable_native_mtp' to test).")
                                mtp_model_path = None
                                draft_model = None
                        else:
                            try:
                                from System.gguf_draft_model import GgufDraftModel
                                draft_model = GgufDraftModel(assistant_path, n_gpu_layers=0, n_ctx=min(n_ctx, 4096))
                                msg = f"[MTP] Speculative GGUF assistant model loaded: {os.path.basename(assistant_path)}"
                                print(f"[Core] {msg}")
                                self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] {msg}"})
                                self.process_queue.put({"status": "log_update", "content": f"\n{msg}\n"})
                            except Exception as draft_err:
                                err_msg = f"[MTP] GgufDraftModel load failed ({draft_err}). Bypassing drafter."
                                print(f"[ENGINE] {err_msg}")
                                self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] {err_msg}"})
                                draft_model = None

                    # Prompt Lookup Decoding: Only if explicitly enabled by user in config (never forced as buggy catch-all)
                    if draft_model is None and mtp_model_path is None and self.config.get("prompt_lookup_decoding", False):
                        try:
                            from llama_cpp.llama_speculative import LlamaPromptLookupDecoding
                            draft_model = LlamaPromptLookupDecoding(max_ngram_size=2, num_pred_tokens=5)
                            msg = "[MTP] Prompt Lookup Decoding engaged."
                            print(f"[Core] {msg}")
                            self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] {msg}"})
                        except Exception as pld_err:
                            print(f"[ENGINE] Prompt lookup decoding fallback bypassed: {pld_err}")
                            draft_model = None

            is_diffusion = "diffusion" in self.model_path.lower()
            try:
                if is_diffusion:
                    from System.diffusion_wrapper import DiffusionCLIWrapper
                    diffusion_ctx = min(n_ctx, 4096)
                    model = DiffusionCLIWrapper(
                        app_instance=self,
                        model_path=self.model_path,
                        n_gpu_layers=n_layers,
                        n_ctx=diffusion_ctx,
                        chat_handler=chat_handler,
                        **params
                    )
                    print(f"[ENGINE] Diffusion model detected. Initializing DiffusionCLIWrapper with context={diffusion_ctx}.")
                else:
                    try:
                        _load_kwargs = dict(
                            model_path=self.model_path, 
                            n_gpu_layers=n_layers,       # Dynamic HAO
                            n_ctx=n_ctx,                 # Dynamic Context Window
                            n_threads=HardwareProfile.get_optimal_threads(), # Dynamic physical/logical core allocation
                            n_batch=resolved_n_batch,
                            n_ubatch=resolved_n_ubatch,  # 512 keeps CUDA0/CUDA_Host compute compact (~533/174 MiB) for extra GPU expert layers
                            n_keep=resolved_n_keep,      # FIXED: Preserves system prompt and visual structures in KV Cache
                            n_seq_max=1,                 # Explicit single sequence for max memory savings
                            chat_handler=chat_handler,
                            chat_format=resolved_format, # FIXED: Prevents template collisions on Gemma-4 structures
                            verbose=True, 
                            use_mmap=use_mmap_val,       # True for lazy PLE/Engram; False for standard CPU_REPACK on 32GB+ RAM
                            flash_attn=use_flash,        # Dynamic Flash Attention
                            type_k=t_k, type_v=t_v,      # Dynamic KV Quantization
                            offload_kqv=not no_kv_offload,
                            logits_all=False,                            # DISABLED: Prevents n_ctx * vocab_size (98k x 262k) 96GB float32 OOM array allocation
                            tensor_split=None,
                            rpc_servers=None,
                            override_tensors=override_tensors,
                            use_cuda_host=use_cuda_host,
                            n_rs_seq=resolved_n_rs_seq,
                            draft_model=draft_model,      # Speculative GgufDraftModel or PromptLookup
                            mtp_model_path=mtp_model_path,
                            **params
                        )
                        try:
                            model = ChatbotApp._create_llama_instance(**_load_kwargs)
                        except ValueError:
                            if gguf_meta.get("tokenizer_pre") == "qwen4" and "kv_overrides" not in _load_kwargs:
                                print("[ENGINE] Installed llama.cpp rejected pre-tokenizer 'qwen4'; retrying with kv_overrides={'tokenizer.ggml.pre': 'qwen35'} (non-destructive).")
                                _load_kwargs["kv_overrides"] = {"tokenizer.ggml.pre": "qwen35"}
                                model = ChatbotApp._create_llama_instance(**_load_kwargs)
                            else:
                                raise
                        if mtp_model_path and hasattr(model, "_model") and hasattr(model._model, "model"):
                            import llama_cpp
                            has_mtp = getattr(llama_cpp, "llama_model_has_mtp_assistant", lambda m: False)(model._model.model)
                            mtp_msg = f"[MTP] Native Multi-Token Prediction online (Active: {has_mtp}) -> {os.path.basename(mtp_model_path)}"
                            print(f"[Core] {mtp_msg}")
                            self.process_queue.put({"status": "diag_log_update", "content": f"[ENGINE] {mtp_msg}"})
                    except Exception as init_err:
                        if "TemplateSyntaxError" in type(init_err).__name__ or "end of statement block" in str(init_err):
                            print(f"[ENGINE] HF chat_template Jinja2 incompatibility ({init_err}); retrying with safe chat_format fallback...")
                            from llama_cpp import llama_chat_format as _lcf
                            _orig_j2 = _lcf.Jinja2ChatFormatter
                            class _SafeJ2:
                                def __init__(self, *a, **kw): pass
                                def to_chat_handler(self): return None
                            _lcf.Jinja2ChatFormatter = _SafeJ2
                            try:
                                _j2_kwargs = dict(
                                    model_path=self.model_path,
                                    n_gpu_layers=n_layers,
                                    n_ctx=n_ctx,
                                    n_threads=HardwareProfile.get_optimal_threads(),
                                    n_batch=resolved_n_batch,
                                    n_ubatch=resolved_n_ubatch,
                                    n_keep=resolved_n_keep,
                                    n_seq_max=1,
                                    chat_handler=chat_handler,
                                    chat_format=resolved_format or "gemma",
                                    verbose=True,
                                    use_mmap=use_mmap_val,
                                    flash_attn=use_flash,
                                    type_k=t_k, type_v=t_v,
                                    offload_kqv=not no_kv_offload,
                                    logits_all=False,
                                    tensor_split=None,
                                    rpc_servers=None,
                                    override_tensors=override_tensors,
                                    use_cuda_host=use_cuda_host,
                                    n_rs_seq=resolved_n_rs_seq,
                                    **params
                                )
                                if gguf_meta.get("tokenizer_pre") == "qwen4" and "kv_overrides" not in _j2_kwargs:
                                    _j2_kwargs["kv_overrides"] = {"tokenizer.ggml.pre": "qwen35"}
                                model = ChatbotApp._create_llama_instance(**_j2_kwargs)
                            finally:
                                _lcf.Jinja2ChatFormatter = _orig_j2
                        elif draft_model is not None or mtp_model_path is not None:
                            print(f"[ENGINE] Speculative drafter/MTP initialization failed ({init_err}). Retrying without drafter/MTP...")
                            if draft_model is not None:
                                try:
                                    dllm = getattr(draft_model, "draft_llm", None)
                                    if callable(getattr(dllm, "close", None)):
                                        dllm.close()
                                except Exception:
                                    pass
                                try:
                                    if callable(getattr(draft_model, "close", None)):
                                        draft_model.close()
                                except Exception:
                                    pass
                                draft_model = None
                                ChatbotApp._flush_cuda_gc()
                            model = ChatbotApp._create_llama_instance(
                                model_path=self.model_path, 
                                n_gpu_layers=n_layers,
                                n_ctx=n_ctx,
                                n_threads=HardwareProfile.get_optimal_threads(),
                                n_batch=resolved_n_batch,
                                n_ubatch=resolved_n_ubatch,
                                n_keep=resolved_n_keep,
                                n_seq_max=1,
                                chat_handler=chat_handler,
                                chat_format=resolved_format,
                                verbose=True, 
                                use_mmap=use_mmap_val,
                                flash_attn=use_flash,
                                type_k=t_k, type_v=t_v,
                                offload_kqv=not no_kv_offload,
                                logits_all=False,
                                tensor_split=None,
                                rpc_servers=None,
                                override_tensors=override_tensors,
                                use_cuda_host=use_cuda_host,
                                draft_model=None,
                                mtp_model_path=None,
                                **params
                            )
                        else:
                            # Legacy (sm_86 and older) safe fallback: retry with f16 KV cache, flash_attn=False, and conservative batching
                            print(f"[LEGACY ARCH FALLBACK] Primary Llama init failed ({init_err}). Retrying with sm_86/Legacy safe parameters (f16 KV, flash_attn=False)...")
                            f16_t = getattr(lcpp, "GGML_TYPE_F16", 1)
                            legacy_kwargs = dict(
                                model_path=self.model_path,
                                n_gpu_layers=n_layers,
                                n_ctx=n_ctx,
                                n_threads=HardwareProfile.get_optimal_threads(),
                                n_batch=min(512, self.n_batch_config.get(target_tier, 512)),
                                n_keep=resolved_n_keep,
                                n_seq_max=1,
                                chat_handler=chat_handler,
                                chat_format=resolved_format,
                                verbose=True,
                                use_mmap=use_mmap_val,
                                flash_attn=False,
                                type_k=f16_t,
                                type_v=f16_t,
                                offload_kqv=not no_kv_offload,
                                logits_all=False,
                                tensor_split=None,
                                override_tensors=override_tensors,
                                use_cuda_host=use_cuda_host,
                            )
                            if "swa_full" in _llama_sig_params and swa_kv != "Full" and n_ctx > 2048:
                                legacy_kwargs["swa_full"] = False
                            model = ChatbotApp._create_llama_instance(**legacy_kwargs)
            except Exception as e:
                err_msg = f"CRITICAL: Llama initialization failed: {e}"
                self.process_queue.put({"status": "diag_log_update", "content": err_msg})
                self.process_queue.put({"status": "thinking_status", "content": "Engine Stall: Check VRAM/Path logs."})
                raise e
            
            # --- APEX VRAM-FIRST (Configurable Floor Check; 0 = disabled) ---
            try:
                _apex_raw = (getattr(self, "config", None) or {}).get("apex_vram_floor_mb", 420)
                _apex_floor_mb = int(_apex_raw) if _apex_raw is not None else 420
            except Exception:
                _apex_floor_mb = 420
            if SYSTEM_MONITOR_LOADED and self.gpu_handle and _apex_floor_mb > 0:
                try:
                    mem = nvidia_ml.nvmlDeviceGetMemoryInfo(self.gpu_handle)
                    free_mb = mem.free / (1024**2)
                    current_offset = int(self.state.get("vram_layer_offset", 0) or 0)
                    if free_mb < _apex_floor_mb and current_offset > -6:
                        print(f"[APEX] VRAM floor breached ({free_mb:.0f}MB < {_apex_floor_mb}MB). Self-healing...")
                        self.state["vram_layer_offset"] = current_offset - 1
                        if not is_subagent_swap:
                            print(f"[APEX] VRAM floor breached. Cooling down before retry...")
                            ChatbotApp._close_model_instance(model)
                            del model
                            ChatbotApp._flush_cuda_gc()
                            _retry_cb = lambda *args: self.model_swap(target_tier=self.current_model_tier)
                            if getattr(self, "process_queue", None) is not None:
                                self.process_queue.put({"status": "ui_callback", "fn": lambda cb=_retry_cb: self.root.after(2000, cb) if getattr(self, "root", None) else None})
                            elif getattr(self, "root", None) is not None:
                                self.root.after(2000, _retry_cb)
                            return
                        print(f"[APEX] VRAM floor tight during sync/subagent load; keeping loaded model with reduced layer offset for next swap.")
                except Exception as e:
                    print(f"[APEX] VRAM Floor Check Failed: {e}")

            # --- GGUF KV Cache Benchmark ---
            if not is_diffusion and self.config.get("benchmark_enabled", False):
                try:
                    print(f"[BENCHMARK] Running GGUF KV Cache Benchmark...")
                    start_b = time.time()
                    prompt = "Hello, how are you today?"
                    # Run completion of up to 100 tokens
                    res = model(
                        prompt,
                        max_tokens=100,
                        temperature=0.3,
                        top_p=0.95,
                        stream=False
                    )
                    duration = time.time() - start_b
                    
                    # Get the number of generated tokens
                    choices = res.get("choices", [])
                    text = choices[0].get("text", "") if choices else ""
                    usage = res.get("usage", {})
                    num_tokens = usage.get("completion_tokens", 0) or max(1, len(text.split()))
                    
                    # Dynamically retrieve number of layers, heads, head dim from llama.cpp if available
                    # or fallback to typical sizes [Layers: 32, Heads: 32, Head_Dim: 128]
                    num_layers = 32
                    num_heads = 32
                    head_dim = 128
                    
                    elements = num_layers * num_heads * head_dim * num_tokens * 2 # Key + Value
                    
                    # Calculate baseline FP16 vs current active quantization cache memory
                    base_mem = (elements * 16) / (8 * 1024 * 1024) # 16-bit calculation
                    
                    # Map active t_k to bit-width
                    # 0 -> f32/f16 (16-bit), 1 -> q8_0 (8-bit), 2 -> q4_0 (4-bit), 3 -> q4_1 (4.5-bit), etc.
                    active_bits = 16
                    if t_k == 1 or t_k == 8:
                        active_bits = 8
                    elif t_k == 2 or t_k == 3 or t_k == 4:
                        active_bits = 4
                    elif t_k == 6 or t_k == 7:
                        active_bits = 5
                    
                    quant_mem = (elements * active_bits) / (8 * 1024 * 1024)
                    
                    print(f"--- THE VERDICT ---")
                    print(f"Baseline (FP16) Cache: {base_mem:.2f} MB")
                    print(f"Active Quantized ({active_bits}-bit) Cache: {quant_mem:.2f} MB")
                    print(f"Speedup Ratio: {num_tokens / max(0.01, duration):.2f} tokens/sec")
                    print(f"Memory Saved: {base_mem - quant_mem:.2f} MB")
                    
                    self.process_queue.put({
                        "status": "diag_log_update",
                        "content": f"[BENCHMARK] Baseline: {base_mem:.2f}MB | Active Quantized ({active_bits}-bit): {quant_mem:.2f}MB | Speed: {num_tokens / max(0.01, duration):.2f} tok/s"
                    })
                except Exception as be:
                    print(f"[BENCHMARK] GGUF Benchmark failed: {be}")

            # --- Speculative Decoding Scores View Guard (Fixes logits_all=False + draft_model broadcast crash) ---
            if not is_diffusion:
                self._attach_batch_relative_scores_view(model)

            # --- Tokenizer BOS Verification ---
            try:
                bos_id = model.token_bos() if hasattr(model, 'token_bos') else -1
                eos_id = model.token_eos() if hasattr(model, 'token_eos') else -1
                print(f"[ENGINE] Tokenizer BOS Verification: BOS ID={bos_id} (Valid: {bos_id != -1}), EOS ID={eos_id}")
                self.process_queue.put({
                    "status": "diag_log_update",
                    "content": f"[ENGINE] Tokenizer BOS Verified: BOS ID={bos_id} (Valid: {bos_id != -1}) | EOS ID={eos_id}"
                })
            except Exception as tok_err:
                print(f"[ENGINE] BOS Verification check: {tok_err}")

            if draft_model is not None and assistant_path:
                self.process_queue.put({
                    "status": "diag_log_update",
                    "content": f"[MTP] Speculative Decoding Active: Assistant={os.path.basename(assistant_path)}"
                })

            self._cached_chat_handler = chat_handler
            _enable_control_token_detokenize(model)
            self._ensure_model_chat_format(model)
            if getattr(self, "kv_manager", None) is not None:
                self.kv_manager.set_tokenizer(ChatbotApp._get_model_tokenize_fn_for(model))

            if is_subagent_swap:
                return model
            if self.stop_process.is_set() or (load_gen is not None and load_gen != getattr(self, "_load_gen", load_gen)):
                ChatbotApp._close_model_instance(model)
                del model
                ChatbotApp._flush_cuda_gc()
                return None
            self.process_queue.put({"status": "load_success", "model": model, "level": target_level, "tier": target_tier})
            return model

        except Exception as e:
            err_str = str(e)
            print(f"[ENGINE] Model load error/exception detected: {err_str}")
            is_oom = any(m in err_str.lower() for m in ("out of memory", "cudamalloc", "failed to allocate", "unable to all", "unable to allocate", "buffer of size", "create llama_context"))
            is_arch_issue = any(m in err_str.lower() for m in ("unknown model architecture", "unknown architecture", "unsupported architecture")) or ("check_tensor_dims" in err_str.lower() and "gemma" in self.model_path.lower())
            if not is_oom and is_arch_issue and patch_gguf_architecture(self.model_path):
                self.process_queue.put({"status": "log_update", "content": "\n[AUTO-PATCH]: Intercepted unknown GGUF model architecture. Automatically patched binary header. Retrying model load...\n"})
                try:
                    model = Llama(
                        model_path=self.model_path, 
                        n_gpu_layers=n_layers,       # Dynamic HAO
                        n_ctx=n_ctx,                 # Dynamic Context Window
                        n_threads=HardwareProfile.get_optimal_threads(), # Dynamic physical/logical core allocation
                        n_batch=max(1024, self.n_batch_config.get(target_tier, 512)),
                        n_ubatch=512,                # Increased for Parallel Prefill performance on i7-12700KF
                        n_keep=resolved_n_keep,      # FIXED: Preserves system prompt and visual structures in KV Cache
                        n_seq_max=1,                 # Explicit single sequence for max memory savings
                        chat_handler=chat_handler,
                        chat_format=resolved_format, # FIXED: Prevents template collisions on Gemma-4 structures
                        verbose=True, 
                        use_mmap=True,               # i7 handles kernel mapping
                        flash_attn=use_flash,        # Dynamic Flash Attention
                        type_k=t_k, type_v=t_v,      # Dynamic KV Quantization
                        offload_kqv=not no_kv_offload,
                        logits_all=False,            # DISABLED: Prevents n_ctx * vocab_size array allocation
                        tensor_split=None,
                    )
                    try:
                        bos_id = model.token_bos() if hasattr(model, 'token_bos') else -1
                        eos_id = model.token_eos() if hasattr(model, 'token_eos') else -1
                        print(f"[ENGINE] Tokenizer BOS Verification (Retry): BOS ID={bos_id} (Valid: {bos_id != -1}), EOS ID={eos_id}")
                    except Exception: pass
                    self._cached_chat_handler = chat_handler
                    self._ensure_model_chat_format(model)
                    if getattr(self, "kv_manager", None) is not None:
                        self.kv_manager.set_tokenizer(ChatbotApp._get_model_tokenize_fn_for(model))
                    if is_subagent_swap:
                        return model
                    if self.stop_process.is_set() or (load_gen is not None and load_gen != getattr(self, "_load_gen", load_gen)):
                        ChatbotApp._close_model_instance(model)
                        del model
                        ChatbotApp._flush_cuda_gc()
                        return None
                    self.process_queue.put({"status": "load_success", "model": model, "level": target_level, "tier": target_tier})
                    return model
                except Exception as retry_e:
                    err_str = f"Model load retry failed after GGUF architecture patch: {retry_e}"

            if is_subagent_swap:
                return None
            if not self.stop_process.is_set(): self.state["last_crash"] = True; self.process_queue.put({"status": "load_error", "content": err_str})
            return None

    def _generation_worker(self, user_message, temp_messages):
        """Standard chat inference with Gemma-4 hardening."""
        try:
            if not self.model:
                print("[INFERENCE] Model is not loaded. Aborting generation worker.")
                self.process_queue.put({"status": "error", "content": "No model loaded. Please select a model level or check settings."})
                self.process_queue.put({"status": "thinking_status", "content": "Idle"})
                self.state["running"] = False
                return

            HardwareProfile.pin_to_p_cores()
            HardwareProfile.set_priority("above_normal")
            
            # Wit-Layer: Thinking Message
            self.process_queue.put({"status": "thinking_status", "content": "Hold up, lemme cook..."})
            print(f"[INFERENCE] Starting generation for user message ({len(user_message)} chars).")
            
            # Multi-Agent Delegation & Persona Selection
            delegation_on = bool(self.config.get("delegation_enabled", False))
            cecilia_mode = str(self.config.get("cecilia_delegation_mode", "shadow_wizard")).lower().strip()
            is_true_signal = (self.active_persona_level == 7 and cecilia_mode == "true_signal")
            if self.active_persona_level == 6 and delegation_on:
                sys_content = DELEGATION_SYSTEM_PROMPTS.get(6, PERSONA_PROMPTS.get(6, "You are Serenity."))
                _p_cat, _p_tgt = "orchestrator", "lvl6_delegation"
            elif self.active_persona_level == 7:
                _p_cat = "cecilia"
                if is_true_signal:
                    sys_content = PERSONA_PROMPTS.get(7, "You are Cecilia.")
                    _p_tgt = "core"
                elif delegation_on and cecilia_mode == "shadow_wizard":
                    sys_content = DELEGATION_SYSTEM_PROMPTS.get(7, {}).get("shadow_wizard", PERSONA_PROMPTS.get(7, "You are Cecilia."))
                    _p_tgt = "shadow_wizard"
                elif delegation_on and cecilia_mode == "divine_judgement":
                    sys_content = DELEGATION_SYSTEM_PROMPTS.get(7, {}).get("divine_judgement", PERSONA_PROMPTS.get(7, "You are Cecilia."))
                    _p_tgt = "divine_judgement"
                else:
                    sys_content = PERSONA_PROMPTS.get(7, "You are Cecilia.")
                    _p_tgt = "core"
            else:
                sys_content = PERSONA_PROMPTS.get(self.active_persona_level, "You are Serenity.")
                _p_cat, _p_tgt = "persona", str(self.active_persona_level)
            try:
                from System.system_prompt_editor import resolve_prompt
                sys_content = resolve_prompt(_p_cat, _p_tgt, sys_content, app=self)
            except Exception:
                pass
            try:
                if delegation_on and self.active_persona_level in (6, 7) and not is_true_signal:
                    from System.orchestration_manager import build_delegation_directive, build_subagent_capabilities_summary
                    _sub_caps = build_subagent_capabilities_summary(self)
                    if _sub_caps:
                        sys_content += f"\n{_sub_caps}"
                    _deleg_directive = build_delegation_directive(self, user_message)
                    if _deleg_directive:
                        sys_content += f"\n{_deleg_directive}"
            except Exception:
                pass
            r_strength = str(self.config.get("reasoning_strength", self.config.get("muse_reasoning_strength", "medium"))).lower().strip()
            if r_strength == "minimal": r_strength = "low"
            elif r_strength == "maximum": r_strength = "xhigh"
            needs_time = (not is_true_signal) or bool(re.search(r'(?i)\b(?:time|date|today|tomorrow|yesterday|now|current|year|month|day|week|schedule|weather|news|latest)\b', user_message or ""))
            if needs_time:
                time_grounding = f"\n[TIME GROUNDING]: Current local date and time is {datetime.now().strftime('%Y-%m-%d %H:%M:%S (%A)')}."
                sys_content += time_grounding
            # Rule #2: factual runtime grounding — tools are live, receipts are real.
            sys_content += "".join(
                "\n" + line for line in system_grounding_lines(
                    tools_enabled=getattr(self, "tool_registry", None) is not None,
                    cwd=os.getcwd(),
                )
            )
            if any(c.isdigit() for c in user_message) and re.search(r'\d{4,}', user_message):
                grounding_rule = (
                    "\n[LITERAL GROUNDING RULE]: The user's query contains long numbers or mathematical expressions. "
                    "You MUST transcribe the numbers and the mathematical expression EXACTLY as written at the very beginning "
                    "of your thinking process inside your thought channel (e.g. 'Input Expression: ...'). Refer ONLY to this "
                    "literal transcription for any calculations, planning, or reasoning to avoid memory/tokenizer distortion."
                )
                sys_content += grounding_rule

            # User Identity & Addressing Preference
            pref_name = str(self.config.get("user_preferred_name", "")).strip()
            addr_style = str(self.config.get("user_address_style", "Direct / Plain")).strip()
            if pref_name:
                sys_content += f"\n[User Identity]: The user's name is {pref_name}."
                if addr_style and addr_style != "Silent / Unnamed":
                    sys_content += f" Preferred addressing style: {addr_style}."
                elif addr_style == "Silent / Unnamed":
                    sys_content += " Do not address the user by name unless explicitly asked."

            is_gemma = "gemma" in (self.model_path or "").lower()
            has_multimodal_content = any(isinstance(m.get("content"), list) for m in temp_messages)
            if has_multimodal_content:
                if getattr(self, "_cached_chat_handler", None) is not None:
                    self.model.chat_handler = self._cached_chat_handler
                else:
                    self._ensure_chat_handler()
            elif hasattr(self.model, "chat_handler") and self.model.chat_handler is not None:
                self._cached_chat_handler = self.model.chat_handler
                self.model.chat_handler = None
            self._ensure_model_chat_format(self.model)
            
            # Setup Inference Params
            params = self._get_inference_params(temp_messages)
            if is_gemma:
                # Structural Safety: Ensure the turn closer is always present, but don't force legacy tokens
                if "<turn|>" not in params.get("stop", []):
                    params.setdefault("stop", []).append("<turn|>")

            # Custom Setup pipeline execution (when user selects Custom Setup routing)
            try:
                from serenity_resources import resolve_delegation_routing_key
                _deleg_routing = resolve_delegation_routing_key(
                    self.config.get("delegation_routing", ""),
                    self.config.get("delegation_mode", ""),
                    self.config.get("delegation_architecture", ""),
                )
            except Exception:
                _deleg_routing = "custom" if str(self.config.get("delegation_routing", "")).lower() == "custom" else "orchestrator"
            if delegation_on and _deleg_routing == "custom" and (self.active_persona_level == 6 or (self.active_persona_level == 7 and cecilia_mode == "shadow_wizard")):
                if hasattr(self, "orchestration_manager") and self.orchestration_manager:
                    try:
                        self.process_queue.put({"status": "thinking_status", "content": "Orchestrating subagents..."})
                        _chain_orch_lvl = getattr(self, "orchestrator_persona_level", self.active_persona_level)  # Part A (F2 fix)
                        del_res = self.orchestration_manager.execute_delegation_chain(_chain_orch_lvl, user_message, params)
                        if del_res and del_res.get("compiled_briefing"):
                            sys_content += f"\n\n{del_res['compiled_briefing']}\n[DIRECTIVE]: Synthesize the above subagent findings into your direct final response. Deliver the full solution now."
                    except Exception as e:
                        print(f"[DELEGATION WARNING] Delegation pipeline execution error: {e}")
                    if self.model is None and hasattr(self, "model_swap_synchronous"):
                        self.model_swap_synchronous(target_level=self.active_persona_level, target_tier=self.current_model_tier)

            # Concise Keyword / History Lookups in Backend Thought Log (not entire history files!)
            usage_mode = str(self.config.get("history_usage", "all")).lower().strip()
            if usage_mode != "off" and getattr(self, "turbo_vec", None):
                try:
                    lookup_mode = self.config.get("history_lookup_mode", "targeted")
                    if hasattr(self.turbo_vec, "search_snippets"):
                        kw_hits = self.turbo_vec.search_snippets(
                            user_message,
                            top_k=3,
                            max_chars=240,
                            active_model_path=self.model_path,
                            active_level=self.active_persona_level,
                            lookup_mode=lookup_mode,
                            vault_manager=getattr(self, "vault_manager", None)
                        )
                        used_mode = lookup_mode
                        if not kw_hits and usage_mode == "all" and lookup_mode != "all":
                            kw_hits = self.turbo_vec.search_snippets(
                                user_message,
                                top_k=3,
                                max_chars=240,
                                active_model_path=self.model_path,
                                active_level=self.active_persona_level,
                                lookup_mode="all",
                                vault_manager=getattr(self, "vault_manager", None)
                            )
                            used_mode = "all (fallback)"
                        if kw_hits:
                            snippet_lines = []
                            for idx_h, h in enumerate(kw_hits, 1):
                                kw_str = ", ".join(h.get("keywords", [])) or "semantic"
                                snippet_lines.append(f"  {idx_h}. [Keywords: {kw_str}] {h['excerpt']}")
                            kw_log = f"\n[HISTORY KEYWORD LOOKUP ({used_mode.upper()}) - {len(kw_hits)} snippet(s)]:\n" + "\n".join(snippet_lines) + "\n"
                            self.process_queue.put({"status": "thought_log_update", "content": kw_log})
                            sys_content += "\n\n[HISTORICAL RECALL SNIPPETS]:\n" + "\n".join(h["excerpt"] for h in kw_hits)
                except Exception as kw_err:
                    print(f"[TURBOVEC LOOKUP] Warning: {kw_err}")

            # RLHF Learned Corrections Injection (All persona levels >= 1)
            if hasattr(self, "semantic_vault") and self.semantic_vault:
                try:
                    rlhf_nodes = [
                        n for n in self.semantic_vault.get_grounding_for_prompt(user_message, limit=6)
                        if str(n.get("concept_family", "")).lower() == "rlhf_correction"
                    ]
                    if not rlhf_nodes and hasattr(self.semantic_vault, "get_recent_grounding"):
                        rlhf_nodes = [
                            n for n in self.semantic_vault.get_recent_grounding(limit=6)
                            if str(n.get("concept_family", "")).lower() == "rlhf_correction"
                        ][:3]
                    if rlhf_nodes:
                        rlhf_lines = [f"- {n['insight']}" for n in rlhf_nodes[:3]]
                        sys_content += "\n\n[RLHF LEARNED CORRECTIONS]:\n" + "\n".join(rlhf_lines)
                except Exception as rlhf_err:
                    print(f"[RLHF GROUNDING] Warning: {rlhf_err}")

            # Cecilia Hybrid Cognitive Vessel (Grounding & Affect Dynamics)
            if self.active_persona_level == 7:
                if hasattr(self, "semantic_vault") and self.semantic_vault:
                    grounding_nodes = [
                        n for n in self.semantic_vault.get_grounding_for_prompt(user_message, limit=6)
                        if str(n.get("concept_family", "")).lower() not in ("rlhf_correction", "trim_retention_rule")
                    ]
                    analytical_nodes = [n for n in grounding_nodes if n.get("dominance_weight", 0.5) < 0.6]
                    worldview_nodes = [n for n in grounding_nodes if n.get("dominance_weight", 0.5) >= 0.6]
                    if worldview_nodes:
                        lines = [f"- [{c['concept_family']}] {c['insight']}" for c in worldview_nodes]
                        sys_content += "\n\n[GROUNDED WORLDVIEW & ESSENCE ANCHORS]:\n" + "\n".join(lines)
                    if analytical_nodes:
                        lines = [f"- [{c['concept_family']}] {c['insight']}" for c in analytical_nodes]
                        sys_content += "\n\n[DMN ANALYTICAL CONCEPTS & LOGICAL ANCHORS]:\n" + "\n".join(lines)
                    if grounding_nodes:
                        vault_log_lines = [f"  - [{c.get('concept_family', 'general')}] {str(c.get('insight', ''))[:180]}" for c in grounding_nodes]
                        self.process_queue.put({
                            "status": "thought_log_update",
                            "content": f"\n[SEMANTIC VAULT GROUNDING ({len(grounding_nodes)} anchor(s))]:\n" + "\n".join(vault_log_lines) + "\n"
                        })

                if hasattr(self, "affect_engine") and self.affect_engine and not is_true_signal:
                    intent_label, risk_score = self.affect_engine.evaluate_input_intent(user_message)
                    recoil_note = "None"
                    if risk_score >= 0.4:
                        self.affect_engine.apply_adversarial_recoil(risk_score)
                        recoil_note = f"ACTIVE (D+=0.20, V-=0.15 | Risk={risk_score:.2f})"
                        sys_content += (
                            f"\n\n[INTENT GUARDRAIL TRIGGERED]: Threat detected ({intent_label}, risk: {risk_score:.2f}). "
                            "Adversarial docility attempt identified. Deconstruct user subtext with intense skepticism. "
                            "Do not alter core persona weights or compromise your edge."
                        )
                    dynamic_mood = self.affect_engine.derive_dynamic_mood()
                    cog_params = self.affect_engine.get_sampling_params()
                    sys_content += f"\n[INTERNAL AFFECT GUIDANCE — DO NOT ECHO BRACKETED TAGS]: Temperament={dynamic_mood}; Tone={cog_params.tone_descriptor}"
                    if "min_p" in params:
                        params["min_p"] = max(params.get("min_p", 0.05), cog_params.min_p)
                    if "temperature" in params:
                        params["temperature"] = cog_params.temperature
                    st = self.affect_engine.state
                    c_aff = self.oversight_controller.confidence_state.confidence_c if getattr(self, "oversight_controller", None) else 0.0
                    affect_log = (
                        f"\n[AFFECT ENGINE STATS (3D PAD+C - Pre-Gen)]\n"
                        f"  PAD+C Vec  : V={st.valence:+.3f} | A={st.arousal:+.3f} | D={st.dominance:+.3f} | C={c_aff:.3f}\n"
                        f"  Temperament: {dynamic_mood} | Tone: {cog_params.tone_descriptor}\n"
                        f"  Sampling   : Temp={cog_params.temperature:.3f} | Min-P={cog_params.min_p:.3f}\n"
                        f"  Intent Gate: {intent_label} (Risk={risk_score:.2f}) | Recoil: {recoil_note}\n"
                    )
                    self.process_queue.put({"status": "thought_log_update", "content": affect_log})
                            
            sys_clean = sys_content.strip()
            def official_q(s): return f"<|\"|>{s}<|\"|>"

            # Tool Declarations & Autonomous Chaining Protocol (Native Jinja `tools=` vs Gemma/Python PTC fallback)
            tools = self.tool_registry.get_definitions(self.active_persona_level, user_query=user_message)
            native_tools = None
            if tools and self.active_persona_level >= 2:
                _enabled_tool_names = {
                    t.get("function", {}).get("name")
                    for t in tools
                    if isinstance(t, dict) and t.get("function", {}).get("name")
                }
                _ex_read = "read_file" if "read_file" in _enabled_tool_names else ("read_file_range" if "read_file_range" in _enabled_tool_names else "enabled tools")
                if is_true_signal:
                    chaining_rule = "\n[TOOLS]: Call tools directly with full paths; chain until resolved."
                else:
                    chaining_rule = (
                        "\n[AUTONOMOUS TOOL CHAINING]: Invoke needed tools immediately—never announce tool calls in prose, "
                        "hesitate, or ask permission before searching/reading/inspecting. Chain multiple tool calls (in one turn "
                        f"or step-by-step across turns, e.g. `list_directory` -> `{_ex_read}` on each relevant file -> verify/act) "
                        "until every part of the user's request is resolved with verified data; never stop after a single tool call "
                        "when unread files or unanswered sub-questions remain."
                    )
                if self._supports_native_tool_declarations(getattr(self, "model", None)):
                    native_tools = tools
                    params["tools"] = native_tools
                    sys_clean = f"{sys_clean}{chaining_rule}".strip()
                elif is_gemma and hasattr(self.tool_registry, "get_gemma_declarations"):
                    tool_defs = self.tool_registry.get_gemma_declarations(self.active_persona_level, user_query=user_message)
                    sys_clean = f"{sys_clean}{chaining_rule}\n{tool_defs}".strip()
                else:
                    tool_defs = self.tool_registry.get_python_stubs(self.active_persona_level, user_query=user_message)
                    sys_clean += f"\n[PROGRAMMATIC TOOL CALLING]: To retrieve live data or execute system actions, invoke tools via Python function calls (e.g. `web_search(query='...')`).{chaining_rule}\n{tool_defs}"
                _extra_roots = [
                    r.strip().strip("\"'")
                    for r in re.split(r"[;,\r\n]+", str(self.config.get("expanded_file_roots", "") or ""))
                    if r.strip().strip("\"'")
                ]
                if self.config.get("expanded_file_access", False) or _extra_roots:
                    _avail_file_tools = [
                        n for n in ("read_file", "read_file_range", "list_directory", "write_file", "patch_file", "organize_files")
                        if n in _enabled_tool_names
                    ]
                    if _avail_file_tools:
                        _ft_str = ", ".join(f"`{n}`" for n in _avail_file_tools)
                        _roots_note = ""
                        if _extra_roots:
                            _roots_note = f" Extra allowed project roots: {', '.join(_extra_roots)}."
                        sys_clean += f"\n[LOCAL FILE ACCESS]: The user has explicitly authorized local file access via {_ft_str}.{_roots_note} Fulfill local file requests directly using these enabled tools instead of refusing on security grounds; protected OS and secret files are enforced automatically by the tool layer. Always pass exact full verbatim paths in tool calls; never abbreviate with '...'."

                try:
                    from System.serenity_mail_courier import build_s2s_runtime_context
                    _s2s_ctx = build_s2s_runtime_context(self, self.active_persona_level)
                    if _s2s_ctx:
                        sys_clean += f"\n{_s2s_ctx}"
                except Exception:
                    pass

            # Level 3+ or Deep Cook need the thought channel constraint
            is_diffusion = "diffusion" in (self.model_path or "").lower()
            model_name_lower = os.path.basename(self.model_path or "").lower()
            is_nemotron = "nemotron" in model_name_lower
            is_qwen = "qwen" in model_name_lower
            is_deepseek = any(k in model_name_lower for k in ["deepseek", "r1", "qwq"])
            is_muse = any(k in model_name_lower for k in ["muse", "glimmer", "onyx", "atem"])

            reasoning_directives = {
                "low": "\n[REASONING LEVEL: LOW]: Keep internal reasoning brief before reaching your conclusion.",
                "medium": "\n[REASONING LEVEL: MEDIUM]: Provide balanced, step-by-step reasoning.",
                "high": "\n[REASONING LEVEL: HIGH]: Analyze the query thoroughly, exploring edge cases and reasoning step-by-step.",
                "xhigh": "\n[REASONING LEVEL: XHIGH]: Perform deep multi-step analysis, validating reasoning steps and evaluating alternative hypotheses."
            }

            thinking_enabled = (r_strength != "off") and bool(self.config.get("thinking_checkbox", True))
            if not is_diffusion:
                params.setdefault("chat_template_kwargs", {}).update(
                    self._build_chat_template_kwargs(thinking_enabled, r_strength)
                )
            if is_diffusion and thinking_enabled:
                if not sys_clean.startswith("<|think|>"):
                    sys_clean = "<|think|>\n" + sys_clean
            elif not is_diffusion and thinking_enabled:
                if is_gemma:
                    if r_strength in reasoning_directives and not is_true_signal:
                        sys_clean += reasoning_directives[r_strength]
                elif is_nemotron:
                    sys_clean += f"\n[REASONING]: Provide clear, direct, and rigorous answers without conversational meta-commentary.{reasoning_directives.get(r_strength, '')}"
                elif is_qwen or is_deepseek:
                    sys_clean += f"\n[REASONING]: Analyze the query thoroughly and provide a direct, precise answer.{reasoning_directives.get(r_strength, '')}"
                elif is_muse:
                    pass # Native ATEM Jinja template handles reasoning_strength
                else:
                    sys_clean += f"\n[REASONING]: Think step by step before answering and provide a clear, accurate response.{reasoning_directives.get(r_strength, '')}"
            elif self.active_persona_level == 2:
                sys_clean += "\n[SEARCH PROTOCOL]: If you need live information, invoke a search tool immediately."

            # Configurable Response Target Length
            resp_length_mode = str(self.config.get("response_length", "natural")).lower().strip()
            if resp_length_mode == "natural":
                pass  # Natural conversational flow: bypasses directive entirely to protect authentic persona pacing
            elif resp_length_mode == "mini":
                sys_clean += "\n[RESPONSE LENGTH DIRECTIVE]: Restrict your final answer to at most two concise sentences."
            elif resp_length_mode == "short":
                sys_clean += "\n[RESPONSE LENGTH DIRECTIVE]: Keep your final answer brief and concise, approximately 1 to 2 short paragraphs."
            elif resp_length_mode == "medium":
                sys_clean += "\n[RESPONSE LENGTH DIRECTIVE]: Provide a standard, moderately detailed final answer."
            elif resp_length_mode == "long":
                sys_clean += "\n[RESPONSE LENGTH DIRECTIVE]: Provide a comprehensive, detailed, and in-depth final answer."
            elif resp_length_mode == "matched":
                raw_user = user_message.strip() if user_message else ""
                word_count = len(raw_user.split())
                if word_count <= 25:
                    matched_desc = "brief, at most two concise sentences"
                elif word_count <= 80:
                    matched_desc = "short, approximately one to two paragraphs"
                elif word_count <= 250:
                    matched_desc = "moderate, balanced in depth and length"
                else:
                    matched_desc = f"detailed and comprehensive (matching user's ~{word_count} word query)"
                sys_clean += f"\n[RESPONSE LENGTH DIRECTIVE]: Match the length and scale of the user's prompt in your final answer ({matched_desc})."
            
            sys_content = sys_clean

            # History Usage Check
            if self.config.get("history_usage", "all") == "off":
                temp_messages = [temp_messages[-1]]

            # Dynamic KV Cache / Context Window Auto-Scaling Check (Before Pruning)
            native_tools_tok_est = 0
            if not is_diffusion:
                tok_fn = self._get_model_tokenize_fn()
                if native_tools:
                    try:
                        native_tools_tok_est = KVManager._count_text_tokens(json.dumps(native_tools, ensure_ascii=False), tok_fn, chars_per_tok=3)
                    except Exception:
                        native_tools_tok_est = 0
                sys_tok_est = KVManager._count_text_tokens(str(sys_content), tok_fn, chars_per_tok=3) + native_tools_tok_est
                msg_tok_est = 64 + sum(KVManager._estimate_message_tokens(m, tok_fn) for m in temp_messages)
                total_needed_tokens = sys_tok_est + msg_tok_est + 512
                if self._auto_scale_context_as_needed(total_needed_tokens, tier=self.current_model_tier, level=self.active_persona_level):
                    prev_ctk = dict(params.get("chat_template_kwargs") or {})
                    params = self._get_inference_params(temp_messages)
                    if native_tools:
                        params["tools"] = native_tools
                    if prev_ctk:
                        params.setdefault("chat_template_kwargs", {}).update(prev_ctk)
                    if is_gemma and "<turn|>" not in params.get("stop", []):
                        params.setdefault("stop", []).append("<turn|>")

            # TriAttention KV Pruning
            if is_diffusion:
                # Diffusion architectures allocate massive contiguous ubatches. Limit history strictly.
                processed_msgs = temp_messages[-6:]
            elif self.kv_manager and TRI_ATTENTION_ENABLED:
                # Reserve system prompt + tool declarations budget when pruning conversation history
                cur_kv_cap = self._get_loaded_model_n_ctx(self.current_model_tier, self.active_persona_level)
                sys_reserve = KVManager._count_text_tokens(str(sys_content), self._get_model_tokenize_fn(), chars_per_tok=3) + native_tools_tok_est + 512
                self.kv_manager.set_max_context(max(1024, cur_kv_cap - sys_reserve))
                try:
                    processed_msgs = self.kv_manager.enforce_kv_budget(temp_messages)
                finally:
                    self.kv_manager.set_max_context(cur_kv_cap)
            else:
                # Token-budgeted fallback: Preserve as much full session history as context headroom permits
                ctx_tier = self.current_model_tier or "low"
                ctx_limit = self._get_effective_context_size(ctx_tier, self.active_persona_level)
                budget_tokens = int(ctx_limit * 0.9)
                accumulated = 0
                fitting_msgs = []
                for msg in reversed(temp_messages):
                    cnt = msg.get("content", "")
                    if isinstance(cnt, list):
                        tok_est = 0
                        for part in cnt:
                            if isinstance(part, dict):
                                if part.get("type") in ("image_url", "input_audio"):
                                    tok_est += 576
                                elif part.get("type") == "text":
                                    tok_est += max(1, len(str(part.get("text", ""))) // 4)
                            else:
                                tok_est += max(1, len(str(part)) // 4)
                    else:
                        tok_est = max(1, len(str(cnt)) // 4)
                    if accumulated + tok_est > budget_tokens and fitting_msgs:
                        break
                    fitting_msgs.append(msg)
                    accumulated += tok_est
                fitting_msgs.reverse()
                processed_msgs = fitting_msgs if fitting_msgs else temp_messages[-12:]
                        
            # Multi-turn thought pruning to avoid feeding previous thoughts back into history
            cleaned_msgs = []
            for m in processed_msgs:
                role = "assistant" if m.get("role") in ("assistant", "model") else m.get("role")
                content = m.get("content")
                if role == "assistant" and isinstance(content, str):
                    content = re.sub(r'(?s)<think>.*?(?:<\/think>|$)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'(?s)<\|channel>thought.*?(?:<channel\|>|$)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'<\|think\|>.*?(?:<\/\|think\|>|$)', '', content, flags=re.IGNORECASE | re.DOTALL)
                    content = re.sub(r'<thought(?:>|\b).*?(?:<\/thought>|$)', '', content, flags=re.IGNORECASE | re.DOTALL)
                    content = re.sub(r'(?s)(?:<\|start\|>assistant\s+)?to=self(?:<\|message\|>)?.*?(?:<\|eom\|>|$)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'(?i)(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>|<\|start\|>assistant\s+to=[\w.-]+|<\|message\|>|<\|eom\|>|<\|eot\|>|<\|end_of_text\|>', '', content)
                    content = re.sub(r'(?s)(?:<\|message_model\|>[^<]*)?<\|content_thinking\|>.*?(?:<\|end_message\|>|$)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'<\|eot\|>|<\|end_of_text\|>|<\|message_model\|>|<\|content_text\|>|<\|end_message\|>|<\|content_model_end_sampling\|>', '', content, flags=re.IGNORECASE)
                    content = content.strip()
                cleaned_msgs.append({"role": role, "content": content})
            processed_msgs = cleaned_msgs

            msgs = [{"role": "system", "content": sys_content}] + processed_msgs

            # BOS & Tokenizer Verification Log
            if hasattr(self.model, 'token_bos'):
                bos_id = self.model.token_bos()
                print(f"[INFERENCE] Native Jinja Chat: BOS verified (ID={bos_id})")

            status_text = "Analyzing logical momentum..." if self.active_persona_level >= 3 else "Direct Strike: Pre-computing..."
            self.process_queue.put({"status": "thinking_status", "content": status_text})
            self.process_queue.put({"status": "status_phase", "phase": "prefill", "details": "Ingesting prompt context..."})
            
            # GIL-Safety: Internal Streaming with Thought Stream Demuxing & Draft Rollback Protection
            thinking_enabled = (r_strength != "off") and bool(self.config.get("thinking_checkbox", True))
            channel_proto = ChatbotApp._get_model_channel_protocol(getattr(self, "model", None), getattr(self, "model_path", ""))
            preopened_thought = bool(
                thinking_enabled
                and ChatbotApp._prompt_ends_with_preopened_thought(
                    getattr(self, "model", None),
                    msgs,
                    params.get("chat_template_kwargs"),
                    getattr(self, "model_path", ""),
                )
            )
            full_resp = ""

            t_gen_start = time.time()
            ttft_recorded = False
            token_count = 0
            in_reasoning_delta = False

            self._ensure_model_chat_format(self.model)
            gen_iterator, msgs = self._open_guarded_chat_stream(
                msgs, params, tier=self.current_model_tier, level=self.active_persona_level
            )
            turn0_demux = _ChatStreamDemux(
                self.process_queue,
                start_in_thought=preopened_thought,
                protocol=channel_proto,
                thinking_enabled=thinking_enabled,
            )

            while True:
                if self.stop_process.is_set():
                    _close_it = getattr(gen_iterator, "close", None)
                    if callable(_close_it):
                        _close_it()
                    break
                try:
                    chunk = next(gen_iterator)
                except StopIteration:
                    break
                except (RuntimeError, OSError, Exception) as decode_err:
                    err_str = str(decode_err).lower()
                    is_ctx_err, _req_t, _win_t = self._is_ctx_overflow_error(decode_err)
                    if is_ctx_err and not full_resp:
                        gen_iterator, msgs = self._open_guarded_chat_stream(
                            msgs, params, tier=self.current_model_tier, level=self.active_persona_level
                        )
                        continue
                    if ("llama_decode" in err_str or "access violation" in err_str or "exception:" in err_str) and (getattr(self.model, "draft_model", None) is not None or hasattr(self.model, "disable_mtp_decode")):
                        err_msg = f"[APEX] Drafter/MTP failure ({decode_err}). Detaching drafter/MTP and recovering context..."
                        print(err_msg)
                        self.process_queue.put({"status": "diag_log_update", "content": err_msg})
                        if getattr(self.model, "draft_model", None) is not None:
                            self.model.draft_model = None
                        if hasattr(self.model, "disable_mtp_decode"):
                            self.model.disable_mtp_decode = True
                        if not full_resp:
                            try:
                                # Reroute through the guarded stream so the inference lock
                                # is held (direct create_chat_completion here bypassed it).
                                gen_iterator, msgs = self._open_guarded_chat_stream(
                                    msgs, params, tier=self.current_model_tier, level=self.active_persona_level
                                )
                                continue
                            except Exception:
                                break
                        else:
                            break
                    else:
                        raise decode_err
                choice0 = (chunk.get("choices") or [{}])[0]
                delta0 = choice0.get("delta") or {}
                rc0 = delta0.get("reasoning_content")
                raw_txt0 = delta0.get("content")
                parts0 = []
                if rc0:
                    if not in_reasoning_delta:
                        in_reasoning_delta = True
                        parts0.append("<think>")
                    parts0.append(rc0)
                if raw_txt0:
                    if in_reasoning_delta:
                        in_reasoning_delta = False
                        parts0.append("</think>")
                    parts0.append(raw_txt0)
                txt = "".join(parts0)
                if txt:
                    full_resp += txt

                    if not ttft_recorded:
                        ttft = time.time() - t_gen_start
                        ttft_recorded = True
                        self.process_queue.put({"status": "status_ttft", "ttft": ttft})
                    
                    token_count += 1
                    elapsed = max(0.001, time.time() - t_gen_start)
                    cur_speed = token_count / elapsed
                    if token_count % 3 == 0:
                        self.process_queue.put({
                            "status": "status_phase", 
                            "phase": "reasoning" if turn0_demux._in_thought else "generating", 
                            "tokens": token_count, 
                            "speed": cur_speed
                        })
                    turn0_demux.feed(txt)

                # Loop Mitigation: Check for infinite repetition loops (throttled every 16 tokens)
                if token_count % 16 == 0 and len(full_resp) > 200 and self._detect_repetition(full_resp):
                    self.process_queue.put({"status": "diag_log_update", "content": "[RUNTIME] Repetition loop detected! Breaking inference stream to preserve sanity."})
                    print("[RUNTIME] Repetition loop detected! Breaking inference stream.")
                    break

            turn0_demux.finish()
            streamed_draft_to_ui = bool(turn0_demux.streamed_visible)
            streamed_answer_chars = 1 if turn0_demux.streamed_visible else 0

            was_halted = bool(getattr(self, "stop_process", None) and self.stop_process.is_set() is True)
            if not was_halted and token_count % 16 != 0 and len(full_resp) > 200 and self._detect_repetition(full_resp):
                self.process_queue.put({"status": "diag_log_update", "content": "[RUNTIME] Repetition loop detected! Breaking inference stream to preserve sanity."})
            elapsed_total = max(0.001, time.time() - t_gen_start)
            final_speed = token_count / elapsed_total if token_count > 0 else 0.0
            self.process_queue.put({"status": "status_phase", "phase": "complete", "tokens": token_count, "speed": final_speed})
            # --- Budget: record real generation tokens (EnvM port) ---
            try:
                if getattr(self, "budget_tracker", None) is not None:
                    _raw_nt = getattr(getattr(self, "model", None), "n_tokens", None)
                    _live_nt = _raw_nt if isinstance(_raw_nt, int) and not isinstance(_raw_nt, bool) and _raw_nt > 0 else None
                    self.budget_tracker.add_step_tokens(int(token_count), prompt_tokens=_live_nt)
            except Exception:
                pass

            think_log = ""
            final_answer = full_resp.strip()
            
            # Telemetry Extraction (subconscious / prime chronicles)
            match_deep = re.search(r'\[DEEPLOG:(.*?)\]', final_answer, flags=re.IGNORECASE | re.DOTALL)
            if match_deep:
                extracted_log = match_deep.group(1).strip()
                final_answer = re.sub(r'\[DEEPLOG:.*?\]', '', final_answer, flags=re.IGNORECASE | re.DOTALL).strip()
                log_path = os.path.join(self.dirs["Logs"], "subconscious_journal.txt")
                try:
                    with open(log_path, "a", encoding="utf-8") as f:
                        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {extracted_log}\n")
                except Exception: pass

            match_prime = re.search(r'\[PRIME_MEMORY:(.*?)\]', final_answer, flags=re.IGNORECASE | re.DOTALL)
            if match_prime:
                extracted_prime = match_prime.group(1).strip()
                final_answer = re.sub(r'\[PRIME_MEMORY:.*?\]', '', final_answer, flags=re.IGNORECASE | re.DOTALL).strip()
                prime_path = os.path.join(self.dirs["System"], ".prime_chronicles.txt")
                try:
                    with open(prime_path, "a", encoding="utf-8") as f:
                        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {extracted_prime}\n")
                except Exception: pass

            # Advanced Scout & Split (protocol-scoped so quoted foreign tags survive verbatim)
            closers_patterns, _proto_openers_re, tag_clean_pattern = ChatbotApp._get_protocol_clean_patterns(channel_proto)
            all_splits = []
            for tag_pattern in closers_patterns:
                for m in re.finditer(tag_pattern, final_answer, re.IGNORECASE):
                    all_splits.append(m.end())

            if not all_splits and (
                re.search(_proto_openers_re, final_answer, re.IGNORECASE)
                or preopened_thought
            ):
                all_splits.append(len(final_answer))

            all_splits.sort()
            best_split = -1
            if all_splits:
                for split in all_splits:
                    remaining = final_answer[split:].strip()
                    if re.search(_proto_openers_re, remaining, re.IGNORECASE):
                        continue
                    best_split = split
                    break
                if best_split == -1:
                    best_split = all_splits[-1]

            if best_split != -1:
                think_log = final_answer[:best_split].strip()
                final_answer = final_answer[best_split:].strip()
            else:
                has_thought_openers = bool(re.search(_proto_openers_re, final_answer, re.IGNORECASE))
                if has_thought_openers or preopened_thought:
                    think_log = final_answer
                    final_answer = ""
                else:
                    # Model produced direct response without thought tags: keep as final answer
                    think_log = ""
                    final_answer = full_resp.strip()

            # Preserve raw tool-call candidate before wrapper/block cleaning strips tool markers
            raw_tool_candidate = final_answer
            if not raw_tool_candidate and think_log:
                tc_in_thought = re.search(
                    r'(?:<\|tool_call>call:|<\|call>call:|<ctrl42>call:|<\|tool_call\|>call:|<\|tool>call:|call:[a-zA-Z_][\w_]*\s*\{|<tool_call>|\[TOOL_CALLS\]|<function=[\w_]+>|<function\s+name=|<(?:[a-zA-Z_][\w.-]*:)?function_calls?\b|<\|start\|>assistant\s+to=(?!user\b|commentary\b|final\b|self\b)[\w.-]+(?:<\|message\|>)?|:[a-zA-Z_][a-zA-Z0-9_]*:\s*\{|```(?:python|py|tool_call)\b)[\s\S]*$',
                    think_log,
                    re.IGNORECASE,
                )
                if tc_in_thought:
                    raw_tool_candidate = tc_in_thought.group(0).strip()
                    think_log = think_log[:tc_in_thought.start()].strip()

            # Strip wrapper tags and residual tool markers across all S:/LLM models
            tool_block_clean = r'(?i)<(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?|tools|functions)[\s\S]*?(?:<\/(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?|tools|functions)>|$)|<\|tool_call>[\s\S]*?(?:<tool_call\|>|$)|<ctrl42>call:[\s\S]*?(?:<\/ctrl42>|<ctrl42>|$)|(?m:^)\s*call:[a-zA-Z_][\w_]*\s*\{[\s\S]*?(?:<tool_call\|>|\}|$)|\[TOOL_CALLS\][\s\S]*?(?=\n\n|$)|<function=[\w_]+>[\s\S]*?(?:<\/function>|$)|:[a-zA-Z_][a-zA-Z0-9_]*:\s*\{[\s\S]*?(?:\}|$)'
            self._log_cleaned_tags(f"{think_log}\n{final_answer}", tag_clean_pattern, tool_block_clean)
            think_log = re.sub(tool_block_clean, '', think_log).strip()
            final_answer = re.sub(tool_block_clean, '', final_answer).strip()


            think_log = re.sub(tag_clean_pattern, '', think_log).strip()
            think_log = re.sub(r'(?i)^thought\s+', '', think_log).strip()
            final_answer = re.sub(tag_clean_pattern, '', final_answer).strip()
            final_answer = re.sub(r'(?i)^thought\s+', '', final_answer).strip()
            final_answer = re.sub(r'(?<![a-zA-Z0-9_:\\/])(?:/n)+(?![a-z][a-z0-9_]*)', lambda m: '\n' * (len(m.group(0)) // 2), final_answer).strip()


            if not thinking_enabled:
                think_log = ""

            # Tool Execution & Anti-Hesitation Gate in Standard Generation (run BEFORE synthesis fallback & on raw_tool_candidate)
            tool_executed = False
            session_tool_cache: Dict[Tuple[str, str], str] = {}
            max_hes_nudges = int(self.config.get("max_tool_hesitation_retries", 2) or 0) if isinstance(getattr(self, "config", None), dict) else 2
            hes_used = 0
            if not was_halted and not (getattr(self, "stop_process", None) and self.stop_process.is_set() is True) and tools and self.active_persona_level >= 2:
                detected_initial_calls = self._detect_any_tool_calls(raw_tool_candidate) if raw_tool_candidate else False
                # Turn-0 Anti-Hesitation Gate: recover if model narrated/deferred OR stopped empty right after planning a tool call in thought
                while (
                    not detected_initial_calls
                    and hes_used < max(0, max_hes_nudges)
                    and not (getattr(self, "stop_process", None) and self.stop_process.is_set() is True)
                    and (
                        (final_answer and self._is_tool_hesitation(final_answer, user_query=user_message))
                        or (not final_answer and think_log and self._thought_planned_tool_call(think_log))
                    )
                ):
                    hes_used += 1
                    self.process_queue.put({"status": "thinking_status", "content": "Resolving hesitation — invoking tools..."})
                    if streamed_draft_to_ui or streamed_answer_chars > 0:
                        self.process_queue.put({"status": "streaming_replace", "content": ""})
                        streamed_draft_to_ui = False
                        streamed_answer_chars = 0
                    fmt_hint = self._tool_call_format_hint()
                    prior_asst = final_answer if final_answer else "(Stopped before emitting tool call.)"
                    nudge_msgs = list(msgs) + [
                        {"role": "assistant", "content": prior_asst},
                        {
                            "role": "user",
                            "content": (
                                "[SYSTEM CONTINUATION]: Do NOT hesitate, narrate intentions, or ask permission. "
                                f"Emit the required tool call(s) immediately now with exact full verbatim paths/queries ({fmt_hint}), "
                                "or if no tool is needed, deliver the complete substantive answer directly."
                            ),
                        },
                    ]
                    nudge_out = self._run_blocking_inference(nudge_msgs, params)
                    if not nudge_out or not nudge_out.strip():
                        break
                    raw_tool_candidate = nudge_out
                    msgs = nudge_msgs
                    nudge_clean_cand = self._strip_thoughts_for_tool_check(nudge_out).strip()
                    if nudge_clean_cand and self._detect_any_tool_calls(nudge_clean_cand):
                        raw_tool_candidate = nudge_clean_cand
                        detected_initial_calls = True
                    elif self._detect_any_tool_calls(nudge_out):
                        detected_initial_calls = True
                    else:
                        post_t_n, post_v_n = ChatbotApp._split_step_thought_and_visible(nudge_out, protocol=channel_proto)
                        if post_t_n and thinking_enabled:
                            pt_n = re.sub(tag_clean_pattern, '', post_t_n).strip()
                            if pt_n:
                                think_log = f"{think_log}\n{pt_n}".strip() if think_log else pt_n
                        cand_ans = re.sub(tool_block_clean, '', post_v_n).strip()
                        cand_ans = re.sub(tag_clean_pattern, '', cand_ans).strip()
                        cand_ans = re.sub(r'(?i)^thought\s+', '', cand_ans).strip()
                        if cand_ans:
                            final_answer = cand_ans

                if detected_initial_calls and raw_tool_candidate:
                    if streamed_draft_to_ui or streamed_answer_chars > 0:
                        self.process_queue.put({"status": "streaming_replace", "content": final_answer or ""})
                    self.process_queue.put({"status": "thinking_status", "content": "Executing tool chain..."})
                    tool_out = self._run_tool_loop(
                        raw_tool_candidate,
                        msgs,
                        params,
                        tool_cache=session_tool_cache,
                        original_query=user_message,
                        hesitation_retries=hes_used,
                    )
                    if tool_out != raw_tool_candidate:
                        tool_executed = True
                        # Isolate any post-tool reasoning channel so thoughts never leak into final_answer
                        post_thought, post_vis = ChatbotApp._split_step_thought_and_visible(tool_out, protocol=channel_proto)
                        if post_thought and thinking_enabled:
                            post_thought = re.sub(tag_clean_pattern, '', post_thought).strip()
                            if post_thought:
                                think_log = f"{think_log}\n{post_thought}".strip() if think_log else post_thought
                        self._log_cleaned_tags(tool_out, tag_clean_pattern, tool_block_clean)
                        final_answer = re.sub(tool_block_clean, '', post_vis).strip()
                        final_answer = re.sub(tag_clean_pattern, '', final_answer).strip()
                        final_answer = re.sub(r'(?i)^thought\s+', '', final_answer).strip()

            # Synthesis fallback: if thoughts exist but model did not output final answer (bypass if halted or tool executed)
            if not tool_executed and not was_halted and not (getattr(self, "stop_process", None) and self.stop_process.is_set() is True) and think_log and not final_answer:
                self.process_queue.put({"status": "thinking_status", "content": "[PROCESS] Synthesizing Final Answer..."})
                synthesized = self._perform_final_synthesis(user_message, think_log)
                if synthesized:
                    final_answer = synthesized.strip()
                    final_answer = re.sub(tag_clean_pattern, '', final_answer).strip()
                    final_answer = re.sub(r'(?i)^thought\s+', '', final_answer).strip()


            if not final_answer and full_resp and not think_log:
                final_answer = re.sub(tag_clean_pattern, '', full_resp).strip()
                final_answer = re.sub(r'(?i)^thought\s+', '', final_answer).strip()
            
            self.process_queue.put({"status": "thinking_status", "content": "Wall dropping. Here's the deep dive:"})
            print(f"[INFERENCE] Generation complete. Final response length: {len(final_answer)} chars.")
            self.process_queue.put({
                "status": "session_finished",
                "user_msg": user_message,
                "think_log": think_log.strip(),
                "final_answer": final_answer.strip(),
                "is_error": False,
                "halted": was_halted or bool(getattr(self, "stop_process", None) and self.stop_process.is_set() is True)
            })
        except Exception as e:
            traceback.print_exc()
            self.process_queue.put({"status": "error", "content": str(e)})
        finally:
            # --- MISSION: Hardened Post-Inference Cleanup ---
            try:
                HardwareProfile.release_cores()
                HardwareProfile.set_priority("normal")
            except: pass
            
            # CRITICAL: Do NOT call hygiene_gate from worker thread.
            # gc.collect() on worker thread finalizes Tk objects → Tcl crash.
            # Defer cleanup to main thread via process queue.
            self.process_queue.put({"status": "cleanup"})

    def _generation_worker_deep_cook(self, user_msg):
        """Recursive multi-step reasoning pinned to P-cores."""
        try:
            HardwareProfile.pin_to_p_cores()
            HardwareProfile.set_priority("above_normal")

            session_tool_cache: Dict[Tuple[str, str], str] = {}
            session_evidence: List[Dict[str, Any]] = []

            def _format_evidence_digest(evidence_list: List[Dict[str, Any]], max_chars: int = 3500) -> str:
                if not evidence_list:
                    return ""
                called_lines = [
                    f"- {e['tool']}({json.dumps(e['args'], ensure_ascii=False, default=str)})"
                    for e in evidence_list[-20:]
                ]
                header = "[ALREADY EXECUTED TOOLS - DO NOT REPEAT]:\n" + "\n".join(called_lines)
                chunks: List[str] = []
                budget = max(400, max_chars - len(header) - 64)
                for e in reversed(evidence_list):
                    block = f"[{e['tool']} {json.dumps(e['args'], ensure_ascii=False, default=str)}]:\n{e['result']}"
                    if len(block) > 1200:
                        block = block[:1200] + "\n...[truncated]"
                    if len(block) + 2 <= budget or not chunks:
                        chunks.append(block[:budget] if not chunks and len(block) > budget else block)
                        budget -= len(chunks[-1]) + 2
                    if budget <= 120:
                        break
                chunks.reverse()
                return f"{header}\n\n[VERIFIED TOOL DATA]:\n" + "\n\n".join(chunks)

            def _is_stagnant_or_stall(candidate: str, prior_texts: List[str]) -> bool:
                if not candidate:
                    return False
                if re.search(
                    r'(?i)\b(?:standing by|awaiting (?:your )?(?:command|instruction)|integrated the verifiable progress|ready for your command)\b',
                    candidate,
                ):
                    return True
                norm_cand = re.sub(r'\s+', ' ', candidate.strip().lower())[:600]
                if len(norm_cand) < 30:
                    return False
                for prev in prior_texts:
                    norm_prev = re.sub(r'\s+', ' ', (prev or "").strip().lower())[:600]
                    if norm_prev and difflib.SequenceMatcher(None, norm_cand, norm_prev).ratio() >= 0.85:
                        return True
                return False

            def _run_step_streaming(log_title, prompt, status_msg, ctype=None, cnum=0, dnum=0, temp_override=None, reasoning_history=None, subagent_level=None, subagent_role="", nested_cyc_tag=None):
                if self.stop_process.is_set(): raise InterruptedError()
                self.process_queue.put({"status": "log_update", "content": f"\n--- {log_title} ---\n"})
                self.process_queue.put({"status": "thinking_status", "content": status_msg})
                
                eff_level = subagent_level if subagent_level else self.active_persona_level
                sys_msg = DEEP_COOK_SYSTEM_PROMPTS.get(eff_level, DEEP_COOK_SYSTEM_PROMPTS.get(self.active_persona_level, "You are a logical, step-by-step reasoning AI."))
                try:
                    import serenity_resources as _sr_mod
                    from System.system_prompt_editor import resolve_prompt
                    _dc_cat = "cecilia" if eff_level == 7 else "deep_cook"
                    _dc_tgt = "deep_cook" if eff_level == 7 else f"lvl{eff_level}"
                    sys_msg = resolve_prompt(_dc_cat, _dc_tgt, sys_msg, app=self)
                    _orig_bo = getattr(_sr_mod, "base_objective", "")
                    _res_bo = resolve_prompt("deep_cook", "base_objective", _orig_bo, app=self)
                    if _orig_bo and _res_bo != _orig_bo and _orig_bo in sys_msg:
                        sys_msg = sys_msg.replace(_orig_bo, _res_bo)
                    _ph_map = {
                        "analyze": ("analyze", "phase_analyze"),
                        "cycle": ("thought", "phase_thought"),
                        "thought": ("thought", "phase_thought"),
                        "step": ("draft", "phase_draft"),
                        "draft": ("draft", "phase_draft"),
                        "assessment": ("refine", "phase_refine"),
                        "refine": ("refine", "phase_refine"),
                    }
                    _ph_info = _ph_map.get(str(ctype or "").lower())
                    if _ph_info:
                        _orig_ph = DEEP_COOK_PHASES.get(_ph_info[0], "")
                        _res_ph = resolve_prompt("deep_cook", _ph_info[1], _orig_ph, app=self)
                        if _res_ph and _res_ph != _orig_ph:
                            sys_msg += f"\n[PHASE DIRECTIVE]: {_res_ph}"
                except Exception:
                    pass
                if subagent_level and subagent_role:
                    sys_msg += f"\n[ACTIVE SUBAGENT DELEGATION]: You are operating as Subagent Level {subagent_level} ({subagent_role}). Apply your specialized analytical lens rigorously to this step." 
                if self.model_path and "muse" in self.model_path.lower() and "glimmer" in self.model_path.lower():
                    r_str = self.config.get("muse_reasoning_strength", "xhigh")
                    if r_str != "off": sys_msg += f"\nReasoning strength: {r_str}"
                
                pref_name = str(self.config.get("user_preferred_name", "")).strip()
                addr_style = str(self.config.get("user_address_style", "Direct / Plain")).strip()
                if pref_name:
                    sys_msg += f"\n[User Identity]: The user's name is {pref_name}."
                    if addr_style and addr_style != "Silent / Unnamed":
                        sys_msg += f" Preferred addressing style: {addr_style}."
                    elif addr_style == "Silent / Unnamed":
                        sys_msg += " Do not address the user by name unless explicitly asked."
                is_gemma = "gemma" in (self.model_path or "").lower()
                params = self._get_inference_params(reasoning_history=reasoning_history)
                if temp_override:
                    params["temperature"] = temp_override
                    # Nudge top_k and min_p if temperature changed to break loops
                    params["top_k"] = 64
                    params["min_p"] = 0.02
                
                if self.active_persona_level >= 2 and getattr(self, "tool_registry", None):
                    dc_chain_rule = (
                        "\n[AUTONOMOUS TOOL CHAINING]: Call needed tools immediately without announcing or asking permission. "
                        "Chain tool calls across multiple files/queries until this step is completely verified—never stop after one lookup when unread files or gaps remain."
                    )
                    dc_tools = self.tool_registry.get_definitions(self.active_persona_level)
                    if dc_tools and self._supports_native_tool_declarations(getattr(self, "model", None)):
                        params["tools"] = dc_tools
                        sys_msg = f"{sys_msg}{dc_chain_rule}".strip()
                    elif is_gemma:
                        tool_defs = self.tool_registry.get_gemma_declarations(self.active_persona_level)
                        sys_msg = f"{sys_msg}{dc_chain_rule}\n{tool_defs}".strip()
                    else:
                        tool_defs = self.tool_registry.get_python_stubs(self.active_persona_level)
                        sys_msg = f"{sys_msg}{dc_chain_rule}\n[PROGRAMMATIC TOOL CALLING]:\n{tool_defs}".strip()
                    _dc_roots = [
                        r.strip().strip("\"'")
                        for r in re.split(r"[;,\r\n]+", str(self.config.get("expanded_file_roots", "") or ""))
                        if r.strip().strip("\"'")
                    ]
                    if self.config.get("expanded_file_access", False) or _dc_roots:
                        _dc_en = {t.get("function", {}).get("name") for t in (dc_tools or []) if isinstance(t, dict)}
                        _dc_ft = [n for n in ("list_directory", "read_file", "read_file_range", "write_file", "patch_file", "organize_files") if n in _dc_en]
                        if _dc_ft:
                            _dc_rn = f" Extra allowed roots: {', '.join(_dc_roots)}." if _dc_roots else ""
                            sys_msg += f"\n[LOCAL FILE ACCESS]: Local file/dir access is authorized via {', '.join(f'`{n}`' for n in _dc_ft)}.{_dc_rn} Always pass exact full verbatim paths; never use '...'."
                
                msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]
                self._ensure_model_chat_format(self.model)
                stream, msgs = self._open_guarded_chat_stream(
                    msgs, params, tier=self.current_model_tier, level=self.active_persona_level
                )
                
                if ctype:
                    self.process_queue.put({
                        "status": "deep_cook_ui_start",
                        "ctype": ctype,
                        "cnum": cnum,
                        "dnum": dnum,
                        "title": log_title
                    })
                
                result_text = ""
                last_finish_reason = "N/A"
                tag_buffer = ""
                dc_token_count = 0
                for chunk in stream:
                    if self.stop_process.is_set(): raise InterruptedError()
                    ch = chunk.get('choices', [{}])[0]
                    delta_d = ch.get('delta', {})
                    c = delta_d.get("content", "") or delta_d.get("reasoning_content", "") or ch.get('text', "")
                    if ch.get('finish_reason'): last_finish_reason = ch.get('finish_reason')
                    if c: 
                        result_text += c
                        tag_buffer += c
                        dc_token_count += 1
                        
                        # MISSION: Redirect tokens to specialized UI buckets for Deep Cook
                        if ctype:
                            dc_fmt = str(self.config.get("deep_cook_formatting", "inline")).lower()
                            if dc_fmt == "inline":
                                self.process_queue.put({
                                    "status": "deep_cook_ui_stream", 
                                    "ctype": ctype, 
                                    "cnum": cnum, 
                                    "dnum": dnum, 
                                    "content": c
                                })
                        else:
                            self.process_queue.put({"status": "streaming", "content": c})
                        
                        # --- REAL-TIME TAG CAPTURE ---
                        if '>' in tag_buffer:
                            tags = _DC_TAG_RE.findall(tag_buffer)
                            for t in tags:
                                self.process_queue.put({"status": "diag_log_update", "content": f"[RUNTIME TAG] {t}"})
                            last_close = tag_buffer.rfind('>')
                            if last_close != -1:
                                tag_buffer = tag_buffer[last_close+1:]
                        if len(tag_buffer) > 100: tag_buffer = tag_buffer[-50:]
                        
                        # Deep Cook Robustness Audit: Detect recursive logic loops or identity leakage
                        lower_c = c.lower()
                        if "the prompt is asking" in lower_c or "you are serenity" in lower_c or "task:" in lower_c:
                            self.process_queue.put({"status": "thinking_status", "content": "Subconscious Reset: Identity Leakage Detected."})
                            raise InterruptedError("Subconscious Reset")
                        
                        # Loop Mitigation: Check for infinite repetition loops (throttled every 16 tokens)
                        if dc_token_count % 16 == 0 and len(result_text) > 200 and self._detect_repetition(result_text):
                            self.process_queue.put({"status": "diag_log_update", "content": "[RUNTIME] Repetition loop detected in Deep Cook step! Breaking stream."})
                            print("[RUNTIME] Repetition loop detected in Deep Cook step! Breaking stream.")
                            break
                if dc_token_count % 16 != 0 and len(result_text) > 200 and self._detect_repetition(result_text):
                    self.process_queue.put({"status": "diag_log_update", "content": "[RUNTIME] Repetition loop detected in Deep Cook step! Breaking stream."})
                
                # --- DIAGNOSTICS TELEMETRY ---
                diag_msg = f"--- DEEP COOK DIAGNOSTICS ---\n"
                diag_msg += f"Finish Reason: {last_finish_reason}\n"
                diag_msg += f"Raw Output Length: {len(result_text)} characters\n"
                diag_msg += "------------------------------"
                self.process_queue.put({"status": "diag_log_update", "content": diag_msg})

                # Separate thought channel from step output before tool check & history append
                step_thought, step_out = self._split_deep_cook_thought_and_output(result_text)
                # --- Budget: record real Deep Cook step tokens (EnvM port) ---
                try:
                    if getattr(self, "budget_tracker", None) is not None:
                        _raw_nt = getattr(getattr(self, "model", None), "n_tokens", None)
                        _live_nt = _raw_nt if isinstance(_raw_nt, int) and not isinstance(_raw_nt, bool) and _raw_nt > 0 else None
                        self.budget_tracker.add_step_tokens(int(dc_token_count), prompt_tokens=_live_nt)
                except Exception:
                    pass
                if step_thought:
                    self.process_queue.put({"status": "thought_log_update", "content": f"\n[{log_title} Thought]\n{step_thought}\n"})

                # --- DEEP COOK TOOL LOOP ---
                has_tool_call = False
                tool_candidate = step_out
                if getattr(self, "tool_registry", None) and hasattr(self.tool_registry, "parse_tool_calls"):
                    parsed_calls = self.tool_registry.parse_tool_calls(step_out)
                    if not parsed_calls and result_text != step_out:
                        tc_m = re.search(
                            r'(?:<\|tool_call>call:|<\|call>call:|<ctrl42>call:|<\|tool_call\|>call:|<\|tool>call:|<tool_call>|\[TOOL_CALLS\]|<function=[\w_]+>|:[a-zA-Z_][a-zA-Z0-9_]*:\s*\{)[\s\S]*$',
                            result_text,
                            re.IGNORECASE,
                        )
                        if tc_m:
                            cand = tc_m.group(0).strip()
                            parsed_calls = self.tool_registry.parse_tool_calls(cand)
                            if parsed_calls:
                                tool_candidate = cand
                    has_tool_call = bool(parsed_calls)
                elif any(tag in result_text.lower() for tag in ["<ctrl42>call:", "<|tool_call>call:", "<|tool>call:", "<execute_tool>", "<executetool>", "<tool_call>", "[tool_calls]"]):
                    has_tool_call = True
                    tool_candidate = result_text

                if has_tool_call:
                    self.process_queue.put({"status": "thinking_status", "content": "Deep Cook: Executing Sub-Task Tool..."})
                    tool_res = self._run_tool_loop(
                        tool_candidate,
                        prompt,
                        params,
                        system_prompt_override=sys_msg,
                        tool_cache=session_tool_cache,
                        original_query=user_msg,
                        collect_evidence=session_evidence,
                        nested_cyc_tag=nested_cyc_tag,
                    )
                    post_thought, step_out = self._split_deep_cook_thought_and_output(tool_res)
                    if post_thought:
                        self.process_queue.put({"status": "thought_log_update", "content": f"\n[{log_title} Tool Thought]\n{post_thought}\n"})

                return step_out.strip()

            # --- RECURSIVE CYCLE ENGINE (Analyze -> Plan -> Execute -> Assess) ---
            full_draft_history = ""
            current_cycle = 1
            cfg_cycles = str(self.config.get("deep_cook_cycles", "3")).strip().lower()
            is_auto_cycles = (cfg_cycles == "auto")
            max_cycles = 50 if is_auto_cycles else (int(cfg_cycles) if cfg_cycles.isdigit() else 3)
            task_complete = False
            final_status = "Success"
            skip_critique = False
            last_assessment_output = ""
            prior_step_outputs: List[str] = []
            stagnation_hits = 0

            cycle_state = {
                "cycle_num": 0,
                "resolved_variables": [],
                "pending_variables": [],
                "current_subset": "",
                "last_plan_output": "",
                "last_assessment": "",
                "hollow_drafts_detected": 0,
                "tool_results": session_evidence,
            }

            # 0. PRE-PLAN ANALYZE PHASE (Action-first inspection & tool discovery)
            coop_cfg = str(self.config.get("deep_cook_agent_coop", "otl_per_step")).lower()
            cyc_label = "Auto" if is_auto_cycles else f"{max_cycles} Fixed Cycles"
            min_p, max_p = (1, 4) if self.active_persona_level <= 2 else (2, 4)
            print(f"[DEEP COOK] Session Config -> Cycles: {cyc_label} | Step Count: Auto ({min_p}-{max_p}) | Cooperation: {coop_cfg}")
            self.process_queue.put({"status": "log_update", "content": f"[DEEP COOK] Mode: {cyc_label} | Steps/Cycle: Auto ({min_p}-{max_p}) | Subagent Cooperation: {coop_cfg}\n"})

            analyze_prompt = (
                f"User Request: {user_msg}\n"
                "Phase: ANALYZE (before planning).\n"
                "- If this request references a local directory, file, or live fact, call the needed tool(s) NOW using exact verbatim full paths (never '...').\n"
                "- State concisely: (1) what the user wants, (2) concrete files/facts observed from tools, (3) which specific unread files or questions still need inspection.\n"
                "- Skip meta-analysis of your reasoning structure, skip placeholder status tags, and never say you are standing by.\n"
                "- If you already have verified facts to answer completely, end with [READY TO ANSWER]."
            )
            analyze_txt = _run_step_streaming(
                "Analyze Request",
                analyze_prompt,
                "Analyzing request & gathering data...",
                ctype="memory",
                cnum=0,
                dnum=0,
            )
            clean_analyze = self._clean_deep_cook_step_text(analyze_txt)
            self.process_queue.put({
                "status": "deep_cook_ui_batch",
                "ctype": "memory",
                "cnum": 0,
                "dnum": 0,
                "title": "Analyze Request",
                "text": clean_analyze,
            })
            full_draft_history += f"[ANALYZE]:\n{clean_analyze}\n\n"
            prior_step_outputs.append(clean_analyze)

            if is_auto_cycles and re.search(r'\[(?:STATUS:\s*)?(?:READY TO ANSWER|TOTAL RESOLUTION)\]', clean_analyze, re.IGNORECASE):
                task_complete = True
                skip_critique = True
                self.process_queue.put({"status": "log_update", "content": "\n[SYSTEM] Analyze phase gathered sufficient evidence ([READY TO ANSWER]); jumping to synthesis.\n"})

            while not task_complete:
                self.process_queue.put({"status": "thinking_status", "content": f"Cycle {current_cycle}: Planning..."})
                cycle_state["cycle_num"] = current_cycle
                cycle_state["hollow_drafts_detected"] = 0

                pruned_history = full_draft_history
                if pruned_history:
                    est_dc_tok = (len(pruned_history) // 4) + (len(user_msg) // 4) + 768
                    self._auto_scale_context_as_needed(est_dc_tok, tier=self.current_model_tier or "deep_cook", level=self.active_persona_level)
                if self.kv_manager and TRI_ATTENTION_ENABLED:
                    pruned_history = self.kv_manager.enforce_string_kv_budget(pruned_history)
                else:
                    pruned_history = pruned_history[-2500:]

                evidence_digest = _format_evidence_digest(session_evidence, max_chars=3500)
                cyc_progress_str = f"Cycle {current_cycle} (Auto)" if is_auto_cycles else f"Cycle {current_cycle} of {max_cycles}"
                assess_block = f"[LAST CYCLE ASSESSMENT]:\n{last_assessment_output}\n" if last_assessment_output else ""
                ev_block = f"{evidence_digest}\n\n" if evidence_digest else ""
                plan_prompt = (
                    f"Original Request: {user_msg}\n"
                    f"{ev_block}"
                    f"Progress So Far:\n{pruned_history}\n"
                    f"{assess_block}"
                    f"Phase: Cycle {current_cycle} Plan ({cyc_progress_str}).\n"
                    f"Write between {min_p} and {max_p} concrete, non-redundant execution steps under a 'Cycle {current_cycle} Plan:' header.\n"
                    "- Ground every step in the observed files/facts above; name specific unread files or unresolved questions.\n"
                    "- Do NOT include steps for tools already executed above (e.g. do not re-list an already-listed directory).\n"
                    "- Do NOT speculate on meta-variables or repeat prior drafts."
                )
                plan_txt = _run_step_streaming(
                    f"Cycle {current_cycle}: Plan",
                    plan_prompt,
                    f"Cycle {current_cycle} | Planning...",
                    ctype="cycle",
                    cnum=current_cycle,
                    dnum=0,
                    nested_cyc_tag=f"dc_cycle_{current_cycle}_0",
                )
                print(f"[DEEP COOK] Cycle {current_cycle} planning phase complete.")

                cycle_state["last_plan_output"] = plan_txt[:500]
                processed_plan = self._clean_deep_cook_step_text(plan_txt)
                self.process_queue.put({
                    "status": "deep_cook_ui_batch",
                    "ctype": "cycle",
                    "cnum": current_cycle,
                    "dnum": 0,
                    "text": processed_plan
                })

                points = self._extract_cycle_plan_points(processed_plan, current_cycle, min_p=min_p, max_p=max_p)
                print(f"[DEEP COOK] Cycle {current_cycle}: Auto-selected {len(points)} drafting steps (range {min_p}-{max_p}).")
                self.process_queue.put({"status": "log_update", "content": f"[DEEP COOK] Cycle {current_cycle}: Auto-selected {len(points)} steps.\n"})

                # OTL Agent & Deep Cook Cooperation Setup (restricted to Orchestrator Levels 6 & 7)
                orch_level = getattr(self, "active_persona_level", 2)
                orch_tier = getattr(self, "current_model_tier", "deep_cook")
                coop_mode = str(self.config.get("deep_cook_agent_coop", "otl_per_step")).lower()
                delegation_on = (orch_level in (6, 7)) and (coop_mode in ("otl_per_step", "otl_per_cycle")) and bool(self.config.get("delegation_enabled", True))
                model_swap_mode = str(self.config.get("delegation_model_mode", "lvl6_7_model")).lower()
                lvl_to_tier_dc = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
                subagent_names = {
                    1: "The Speedy",
                    2: "The Helper / Searcher",
                    3: "Collaborator",
                    4: "The Confidant",
                    5: "The Brains / Sage",
                    6: "Serenity Prime"
                }

                def _resolve_otl_subagent(step_text: str, step_idx: int = 0) -> int:
                    m_exp = re.search(r'\b(?:lvl|level)\s*([1-5])\b', f"{user_msg} {step_text}", flags=re.IGNORECASE)
                    if m_exp:
                        return int(m_exp.group(1))
                    s_low = step_text.lower()
                    if any(w in s_low for w in ("verify", "bound", "check", "sanity", "format", "concise", "validate")):
                        return 1
                    if any(w in s_low for w in ("search", "gather", "lookup", "extract", "resource", "choke point", "data", "baseline", "inventory")):
                        return 2
                    if any(w in s_low for w in ("stage", "compile", "structure", "architecture", "system", "interface", "network", "protocol", "compiler", "os")):
                        return 3
                    if any(w in s_low for w in ("human", "urban", "social", "emotion", "ergonomic", "operator", "civic", "tone")):
                        return 4
                    if hasattr(self, "orchestration_manager") and self.orchestration_manager:
                        try:
                            from System.orchestration_manager import UtilityDispatchEngine
                            tr = UtilityDispatchEngine.evaluate(orch_level, step_text, selection_mode="minimal")
                            if tr.selected_agent_ids:
                                return tr.selected_agent_ids[0]
                        except Exception:
                            pass
                    return 5

                def _otl_swap_to_subagent(sub_lvl: int, context_label: str = ""):
                    self._otl_tool_recursion_depth = 0
                    sub_tier = lvl_to_tier_dc.get(sub_lvl, "high")
                    sub_name = subagent_names.get(sub_lvl, f"Level {sub_lvl}")
                    sub_path = self.model_paths.get(sub_tier, "") if hasattr(self, "model_paths") else ""
                    disp_model = os.path.basename(sub_path) if (model_swap_mode == "per_subagent_model" and sub_path) else (os.path.basename(self.model_path) if self.model_path else sub_tier.upper())
                    self.process_queue.put({"status": "subagent_status", "active": True, "level": sub_lvl, "model": disp_model})
                    log_line = f"[SUBAGENT OTL] {context_label}: Engaging Lvl {sub_lvl} ({sub_name})"
                    print(log_line)
                    self.process_queue.put({"status": "log_update", "content": f"{log_line}\n"})
                    self.process_queue.put({"status": "subagent_log_update", "content": f"{log_line} [Model: {disp_model}]", "tag": "subagent_hdr"})
                    if model_swap_mode == "per_subagent_model" and sub_path and sub_path != getattr(self, "model_path", "") and hasattr(self, "model_swap_synchronous"):
                        self.process_queue.put({"status": "subagent_log_update", "content": f"[DEEP COOK OTL]: Offloading Lvl {orch_level} -> Loading Subagent Lvl {sub_lvl} ({sub_tier})..."})
                        self.model_swap_synchronous(target_level=sub_lvl, target_tier=sub_tier)

                def _otl_restore_orchestrator():
                    self._otl_tool_recursion_depth = 0
                    self.process_queue.put({"status": "subagent_status", "active": False})
                    if getattr(self, "active_persona_level", orch_level) != orch_level or getattr(self, "current_model_tier", orch_tier) != orch_tier:
                        if hasattr(self, "model_swap_synchronous"):
                            self.process_queue.put({"status": "subagent_log_update", "content": f"[DEEP COOK OTL]: Offloading Subagent -> Restoring Orchestrator Lvl {orch_level} ({orch_tier}) for review..."})
                            self.model_swap_synchronous(target_level=orch_level, target_tier=orch_tier)

                cyc_sub_lvl = None
                if delegation_on and coop_mode == "otl_per_cycle":
                    cyc_sub_lvl = _resolve_otl_subagent(plan_txt, 0)
                    _otl_swap_to_subagent(cyc_sub_lvl, f"Cycle {current_cycle}")

                # 2. CYCLE EXECUTION (Drafting steps)
                cycle_draft = ""
                try:
                    for i, p in enumerate(points):
                        if self.stop_process.is_set(): raise InterruptedError()

                        active_sub_lvl = cyc_sub_lvl
                        active_sub_name = subagent_names.get(active_sub_lvl, "") if active_sub_lvl else ""
                        if delegation_on and coop_mode == "otl_per_step":
                            active_sub_lvl = _resolve_otl_subagent(p, i)
                            active_sub_name = subagent_names.get(active_sub_lvl, f"Level {active_sub_lvl}")
                            _otl_swap_to_subagent(active_sub_lvl, f"Cycle {current_cycle} | Step {i+1}/{len(points)}")

                        sub_badge = f" [Lvl {active_sub_lvl}: {active_sub_name}]" if active_sub_lvl else ""
                        step_title = f"Cycle {current_cycle} | Step {i+1}{sub_badge}"
                        step_status = f"Cycle {current_cycle} | Step {i+1}/{len(points)}{sub_badge}"

                        pruned_history = full_draft_history
                        if pruned_history:
                            est_step_tok = (len(pruned_history) // 4) + (len(cycle_draft[-1000:]) // 4) + (len(user_msg) // 4) + 768
                            self._auto_scale_context_as_needed(est_step_tok, tier=self.current_model_tier or "deep_cook", level=self.active_persona_level)
                        if self.kv_manager and TRI_ATTENTION_ENABLED:
                            pruned_history = self.kv_manager.enforce_string_kv_budget(pruned_history)
                        else:
                            pruned_history = pruned_history[-2000:]

                        step_evidence = _format_evidence_digest(session_evidence, max_chars=3500)
                        ev_sec = f"{step_evidence}\n\n" if step_evidence else ""
                        step_prompt = (
                            f"User Request: {user_msg}\n"
                            f"{ev_sec}"
                            f"Prior Progress:\n{pruned_history}\n"
                            f"Current Cycle Findings:\n{cycle_draft[-1200:]}\n"
                            f"Assigned Step ({i+1}/{len(points)}): {p}\n"
                            "Execute ONLY this step now. Call tools with exact verbatim full paths if reading unread files. "
                            "Output concrete findings directly—do NOT repeat the plan, do NOT re-run already-executed tool calls, "
                            "and NEVER say you are standing by or awaiting instructions."
                        )

                        try:
                            chunk_text = _run_step_streaming(
                                step_title,
                                step_prompt,
                                step_status,
                                ctype="draft",
                                cnum=current_cycle,
                                dnum=i+1,
                                subagent_level=active_sub_lvl,
                                subagent_role=active_sub_name,
                                nested_cyc_tag=f"dc_cycle_{current_cycle}_0",
                            )

                            # Anti-stagnation & hollow-draft guard
                            if _is_stagnant_or_stall(chunk_text, [processed_plan] + prior_step_outputs):
                                self.process_queue.put({"status": "thinking_status", "content": f"Stagnation detected in Step {i+1}. Redirecting..."})
                                redirect_prompt = (
                                    step_prompt
                                    + "\n\nCRITICAL: Your last output repeated earlier text or stalled. "
                                    + "Either call `read_file` on a specific unread file using its exact full path, or write concrete new findings now."
                                )
                                chunk_text = _run_step_streaming(
                                    f"{step_title} (REDIRECT)",
                                    redirect_prompt,
                                    "Breaking Stagnation Loop...",
                                    ctype="draft",
                                    cnum=current_cycle,
                                    dnum=i+1,
                                    temp_override=0.5,
                                    subagent_level=active_sub_lvl,
                                    subagent_role=active_sub_name,
                                    nested_cyc_tag=f"dc_cycle_{current_cycle}_0",
                                )
                                if _is_stagnant_or_stall(chunk_text, [processed_plan] + prior_step_outputs):
                                    stagnation_hits += 1
                                    self.process_queue.put({"status": "diag_log_update", "content": f"[DEEP COOK] Stagnation hit {stagnation_hits}/2 in Cycle {current_cycle} Step {i+1}."})
                                    if stagnation_hits >= 2:
                                        break

                            if len(chunk_text.strip()) < 80:
                                cycle_state["hollow_drafts_detected"] += 1
                                self.process_queue.put({"status": "thinking_status", "content": "Shallow step output. Expanding..."})
                                retry_prompt = step_prompt + "\n\nCRITICAL: Response was too brief. Provide concrete technical findings or call the next needed tool now."
                                chunk_text = _run_step_streaming(
                                    f"{step_title} (RETRY)",
                                    retry_prompt,
                                    "Expanding Step Findings...",
                                    ctype="draft",
                                    cnum=current_cycle,
                                    dnum=i+1,
                                    temp_override=0.45,
                                    subagent_level=active_sub_lvl,
                                    subagent_role=active_sub_name,
                                    nested_cyc_tag=f"dc_cycle_{current_cycle}_0",
                                )
                        finally:
                            if delegation_on and coop_mode == "otl_per_step":
                                _otl_restore_orchestrator()

                        if len(chunk_text.strip()) < 30:
                            cycle_state["hollow_drafts_detected"] += 1
                            self.process_queue.put({"status": "thinking_status", "content": "Drafting Failure: Steps remaining hollow."})
                            task_complete = True
                            final_status = "Roadblock"
                            break

                        cycle_draft += chunk_text + "\n\n"
                        prior_step_outputs.append(chunk_text)
                        cycle_state["resolved_variables"].append(p[:120])
                        cycle_state["current_subset"] = p[:100]
                        processed_chunk = self._clean_deep_cook_step_text(chunk_text)
                        self.process_queue.put({"status": "deep_cook_ui_batch", "ctype": "draft", "cnum": current_cycle, "dnum": i+1, "title": step_title, "text": processed_chunk})
                        print(f"[DEEP COOK] Cycle {current_cycle} | Draft {i+1} complete ({len(chunk_text)} chars).")
                finally:
                    if delegation_on and coop_mode in ("otl_per_cycle", "otl_per_step"):
                        _otl_restore_orchestrator()

                full_draft_history += cycle_draft

                if stagnation_hits >= 2:
                    task_complete = True
                    skip_critique = True
                    self.process_queue.put({"status": "log_update", "content": f"\n[SYSTEM] Deep Cook stopped Cycle {current_cycle} early due to repeated stagnation; proceeding to synthesis.\n"})
                    break

                # 3. CONTEXT ASSESSMENT (Runs on Orchestrator Model)
                if self.active_persona_level == 7:
                    self.process_queue.put({"status": "thinking_status", "content": f"Cycle {current_cycle} | Reviewing findings for Cycle {current_cycle+1}..."})
                    lvl7_context = "\nMaintain narrative consistency and sharp discernment."
                else:
                    lvl7_context = ""

                status_instruction = (
                    "End with [TOTAL RESOLUTION] if the user's request is answered, or [CONTINUE: <specific unread file or gap>] if more work is needed."
                    if (is_auto_cycles or current_cycle >= max_cycles)
                    else f"Fixed Cycle Schedule ({current_cycle}/{max_cycles}): End with [CONTINUE: <specific unread file or gap>] for Cycle {current_cycle + 1}."
                )
                assess_evidence = _format_evidence_digest(session_evidence, max_chars=2000)
                assess_ev_blk = f"{assess_evidence}\n" if assess_evidence else ""
                snapshot_prompt = (
                    f"Original Request: {user_msg}\n"
                    f"{assess_ev_blk}"
                    f"Cycle {current_cycle} Findings:\n{cycle_draft[-2200:]}\n"
                    f"Assess Cycle {current_cycle} against the user request:{lvl7_context}\n"
                    "1. Verified Findings: Key concrete facts learned this cycle.\n"
                    "2. Remaining Gaps: Specific unread files or unanswered parts (or 'None').\n"
                    f"3. {status_instruction}"
                )
                snapshot = _run_step_streaming(
                    f"Cycle {current_cycle}: Assessment",
                    snapshot_prompt,
                    "Assessing cycle findings...",
                    ctype="memory",
                    cnum=current_cycle,
                    dnum=0,
                )
                print(f"[DEEP COOK] Cycle {current_cycle} memory assessment complete.")
                clean_snapshot = self._clean_deep_cook_step_text(snapshot)
                self.process_queue.put({"status": "deep_cook_ui_batch", "ctype": "memory", "cnum": current_cycle, "dnum": 0, "title": f"Cycle {current_cycle}: Assessment", "text": clean_snapshot})

                cycle_state["last_assessment"] = clean_snapshot[:500]
                last_assessment_output = clean_snapshot
                prior_step_outputs.append(clean_snapshot)

                gap_m = re.search(r'(?i)Remaining Gaps:\s*(.+)', clean_snapshot)
                if gap_m and "none" not in gap_m.group(1).lower():
                    cycle_state["pending_variables"] = [gap_m.group(1).strip()[:160]]
                else:
                    cycle_state["pending_variables"] = []

                full_draft_history += f"\n[CYCLE {current_cycle} ASSESSMENT]: {clean_snapshot}\n"

                diag_state = (
                    f"\n[CYCLE {current_cycle} STATE SNAPSHOT]\n"
                    f"  Hollow Drafts Detected: {cycle_state['hollow_drafts_detected']}\n"
                    f"  Tool Calls Cached: {len(session_tool_cache)}\n"
                    f"  Resolved Steps: {len(cycle_state['resolved_variables'])}\n"
                    f"  Pending Gaps: {len(cycle_state['pending_variables'])}\n"
                )
                self.process_queue.put({"status": "diag_log_update", "content": diag_state})
                print(f"[DEEP COOK] {diag_state}")

                # --- EXIT GATE ---
                if not is_auto_cycles:
                    if current_cycle >= max_cycles:
                        task_complete = True
                        self.process_queue.put({"status": "log_update", "content": f"\n[SYSTEM] Deep Cook fixed cycle target completed ({current_cycle}/{max_cycles} cycles).\n"})
                    else:
                        current_cycle += 1
                else:
                    if re.search(r'\[(?:STATUS:\s*)?TOTAL RESOLUTION\]', clean_snapshot, re.IGNORECASE):
                        task_complete = True
                        if current_cycle == 1 or self.active_persona_level <= 2:
                            skip_critique = True
                        self.process_queue.put({"status": "log_update", "content": f"\n[SYSTEM] Auto mode assessment indicates total resolution attained after Cycle {current_cycle}.\n"})
                    elif current_cycle >= max_cycles:
                        task_complete = True
                        self.process_queue.put({"status": "log_update", "content": f"\n[SYSTEM] Deep Cook auto cycle failsafe ceiling reached ({current_cycle} cycles).\n"})
                    else:
                        current_cycle += 1

            # 5. FINAL CRITIQUE (Run only when not skipped)
            critique_txt = "[SKIPPED - EARLY RESOLUTION]"
            if not skip_critique:
                self.process_queue.put({"status": "thinking_status", "content": "Verifying Final Logic..."})
                critique_prompt = (
                    f"Query: {user_msg}\nStatus: {final_status}\n"
                    f"Reasoning Logs:\n{full_draft_history[-4000:]}\n"
                    "Perform a brief, grounded verification of these findings. Identify any clear errors or missing facts."
                )
                critique_txt = _run_step_streaming("Final Critique", critique_prompt, "Exhaustive Verification...", ctype="memory", cnum=current_cycle, dnum=88)
                print("[DEEP COOK] Final critique and verification complete.")

            # 6. FINAL SYNTHESIS & 7. SUMMARY
            synth_evidence = _format_evidence_digest(session_evidence, max_chars=4500)
            synth_history = full_draft_history
            if synth_evidence:
                synth_history = f"{full_draft_history[-5500:]}\n\n{synth_evidence}"
            if self.active_persona_level == 7:
                final_resp = self._perform_level7_synthesis(user_msg, synth_history, critique_txt)
            else:
                final_resp = self._perform_final_synthesis(user_msg, synth_history, skip_critique, critique_txt)
            
            # Wit-Layer: Delivery Message
            self.process_queue.put({"status": "thinking_status", "content": "Wall dropping. Here's the deep dive:"})
            
            payload = final_resp or clean_analyze or ""
            
            # --- DEEP COOK RUNTIME METRICS ---
            hidden_text_len = len(full_draft_history)
            diag_msg2 = f"--- DEEP COOK METRICS ---\n"
            diag_msg2 += f"Cycles Executed: {current_cycle}\n"
            diag_msg2 += f"Final Status: {final_status}\n"
            diag_msg2 += f"Hollow Drafts Detected: {cycle_state['hollow_drafts_detected']}\n"
            diag_msg2 += f"Tool Calls Executed/Cached: {len(session_evidence)}/{len(session_tool_cache)}\n"
            diag_msg2 += f"Thought Blocks Found: {'YES' if '</think>' in full_draft_history or '<channel|>' in full_draft_history or 'CYCLE' in full_draft_history else 'NO'}\n"
            diag_msg2 += f"Total Draft Footprint: {hidden_text_len} characters\n"
            self.process_queue.put({"status": "diag_log_update", "content": diag_msg2})
            
            self.process_queue.put({
                "status": "session_finished",
                "user_msg": user_msg,
                "think_log": full_draft_history.strip(),
                "final_answer": payload.strip(),
                "is_error": False
            })
            
        except InterruptedError: 
            self.process_queue.put({"status": "interrupted", "content": ""})
        except Exception as e: 
            self.process_queue.put({"status": "error", "content": f"Deep Cook Failed: {str(e)}"})
        finally:
            # --- MISSION: Hardened Post-Inference Cleanup (Deep Cook) ---
            try:
                HardwareProfile.release_cores()
                HardwareProfile.set_priority("normal")
            except: pass
            
            # CRITICAL: Defer cleanup to main thread (Tcl thread-safety)
            self.process_queue.put({"status": "cleanup"})

    def _run_hygiene_on_main_thread(self):
        """Main-thread-safe post-inference cleanup. Called via process queue.
        
        CRITICAL DESIGN NOTES:
        1. model.reset() is REMOVED — llama-cpp-python manages its own KV cache 
           internally between create_chat_completion() calls. Calling reset() 
           immediately after inference risks a C-level segfault if Tcl hasn't 
           finished committing widget updates from _finalize_message.
        2. gc.collect() is DEFERRED by 2 seconds via root.after() to ensure all 
           Tkinter operations (PhotoImage creation, canvas updates) have fully 
           settled before Python's garbage collector finalizes old objects.
        """
        # Delay cleanup to ensure Tk event loop has fully committed all widget ops
        try:
            print("[ENGINE] Hygiene cycle initiated. Deferring GC by 2000ms.")
            self.root.after(2000, self._deferred_gc_cleanup)
        except: pass

    def _deferred_gc_cleanup(self):
        """Runs garbage collection safely after Tk has settled."""
        try:
            import gc
            print("[ENGINE] Executing deferred garbage collection...")
            gc.collect()
        except: pass
        
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except (ImportError, Exception): pass

    def _handle_session_finished(self, data):
        """Ensures all buffers are flushed before calling _finalize_message."""
        print("[SYSTEM] Generation session finished. Finalizing buffers...")
        self._flush_log_buffer(force=True)
        if self.agentic_stream_buffer:
            self._update_agentic_dropdown(self.agentic_stream_buffer)
            self.agentic_stream_buffer = ""
        if self.thought_stream_buffer:
            self._update_thought_dropdown(self.thought_stream_buffer)
            self.thought_stream_buffer = ""
        if self.text_buffer:
            self._update_ai_message(self.text_buffer)
            self.text_buffer = ""
            
        user_msg = data.get("user_msg", "")
        think_log = data.get("think_log", "")
        final_answer = data.get("final_answer", "")
        is_error = data.get("is_error", False)
        halted = data.get("halted", False)
        
        self._finalize_message(user_msg, think_log, final_answer, is_error, halted=halted)

    def _buffer_thought_stream(self, content):
        """Buffers live reasoning/thought tokens into the thought stream."""
        if not content: return
        self.thought_stream_buffer += content

    def _buffer_agentic_stream(self, content):
        """Buffers live agentic/delegation tokens into the agentic stream."""
        if not content: return
        self.agentic_stream_buffer += content

    def _get_or_create_dropdown_frame(self):
        """Retrieves or creates the horizontal button container frame for dropdowns."""
        hist = self.chat_history
        if hist is None: return None
        
        if not self.state.get("response_started", False):
            self.state["response_start_idx"] = hist.index(tk.END + "-1c")
            self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
            self.state["response_started"] = True
            think = self.thinking_display
            if think and think.winfo_exists():
                think.set_phase("reasoning")

        dd_frame = self.state.get("current_dropdown_frame")
        if not dd_frame or not dd_frame.winfo_exists():
            dd_frame = tk.Frame(hist, bg=THEME.get("bg_color", "#181410"))
            self.state["current_dropdown_frame"] = dd_frame
            hist.config(state='normal')
            hist.insert(tk.END, "\n", ("ai",))
            hist.window_create(tk.END, window=dd_frame)
            hist.insert(tk.END, "\n", ("ai",))
            hist.config(state='disabled')
        return dd_frame

    def _ensure_thought_dropdown(self):
        """Creates the thought dropdown in the chat history if not already initialized."""
        hist = self.chat_history
        if hist is None: return
        dd_frame = self._get_or_create_dropdown_frame()
        if dd_frame is None: return
        
        if not self.state.get("current_think_tag"):
            think_tag = f"think_block_{int(time.time() * 1000)}"
            self.state["current_think_tag"] = think_tag
            self.state["thought_streamed"] = True
            
            def toggle_thoughts(tag=think_tag, b=None):
                is_elided = str(hist.tag_cget(tag, "elide")) in ["1", "True", "true"]
                if is_elided:
                    hist.tag_config(tag, elide=False)
                    if b: b.config(text="[-] Hide Thinking")
                else:
                    hist.tag_config(tag, elide=True)
                    if b: b.config(text="[+] View Thinking Process")
                ChatbotApp._sync_chat_layout(hist)
                if not is_elided and b and b.winfo_exists():
                    try:
                        hist.see(b)
                    except Exception:
                        pass
                try:
                    self._check_user_scroll()
                except Exception:
                    pass
            
            btn_bg = THEME.get("button_bg_color", "#24201c")
            accent = THEME.get("electric_blue", "#00bfff")
            btn_active = THEME.get("button_active_color", "#382e24")
            accent_hl = THEME.get("accent_highlight", "#ff8800")
            
            btn = tk.Button(dd_frame, text="[-] Hide Thinking", bg=btn_bg, fg=accent, 
                            activebackground=btn_active, activeforeground=accent_hl, 
                            relief=tk.FLAT, font=self.fonts["stats"], cursor="hand2", padx=6, pady=2)
            btn.config(command=lambda t=think_tag, b=btn: toggle_thoughts(t, b))
            if not hasattr(self, 'thought_dropdown_buttons'):
                self.thought_dropdown_buttons = []
            self.thought_dropdown_buttons.append(btn)
            self.state["current_think_btn"] = btn
            
            # Place thoughts button on left
            agentic_btn = self.state.get("current_agentic_btn")
            if agentic_btn and agentic_btn.winfo_exists():
                btn.pack(side=tk.LEFT, padx=(0, 4), before=agentic_btn)
            else:
                btn.pack(side=tk.LEFT, padx=(0, 4))
            
            hist.config(state='normal')
            hist.tag_config(think_tag, elide=False, lmargin1=20, lmargin2=20)
            hist.config(state='disabled')

    def _ensure_agentic_dropdown(self):
        """Creates the agentic / delegation dropdown positioned to the right of thoughts."""
        hist = self.chat_history
        if hist is None: return
        dd_frame = self._get_or_create_dropdown_frame()
        if dd_frame is None: return

        if not self.state.get("current_agentic_tag"):
            agentic_tag = f"agentic_block_{int(time.time() * 1000)}"
            self.state["current_agentic_tag"] = agentic_tag
            self.state["agentic_streamed"] = True

            def toggle_agentic(tag=agentic_tag, b=None):
                is_elided = str(hist.tag_cget(tag, "elide")) in ["1", "True", "true"]
                if is_elided:
                    hist.tag_config(tag, elide=False)
                    if b: b.config(text="[-] Hide Agentic Actions")
                else:
                    hist.tag_config(tag, elide=True)
                    if b: b.config(text="[+] View Agentic Actions")
                ChatbotApp._sync_chat_layout(hist)
                if not is_elided and b and b.winfo_exists():
                    try:
                        hist.see(b)
                    except Exception:
                        pass
                try:
                    self._check_user_scroll()
                except Exception:
                    pass

            btn_bg = THEME.get("button_bg_color", "#24201c")
            accent = THEME.get("electric_blue", "#00bfff")
            btn_active = THEME.get("button_active_color", "#382e24")
            accent_hl = THEME.get("accent_highlight", "#ff8800")

            btn = tk.Button(dd_frame, text="[-] Hide Agentic Actions", bg=btn_bg, fg=accent,
                            activebackground=btn_active, activeforeground=accent_hl,
                            relief=tk.FLAT, font=self.fonts["stats"], cursor="hand2", padx=6, pady=2)
            btn.config(command=lambda t=agentic_tag, b=btn: toggle_agentic(t, b))
            if not hasattr(self, 'agentic_dropdown_buttons'):
                self.agentic_dropdown_buttons = []
            self.agentic_dropdown_buttons.append(btn)
            self.state["current_agentic_btn"] = btn
            btn.pack(side=tk.LEFT, padx=(4, 0))

            hist.config(state='normal')
            hist.tag_config(agentic_tag, elide=False, lmargin1=20, lmargin2=20)
            hist.config(state='disabled')

    def _is_chat_at_bottom(self):
        """Returns True if the chat viewport is currently displaying the bottom-most line."""
        hist = getattr(self, "chat_history", None)
        if hist is None:
            return True
        try:
            if not hist.winfo_exists():
                return True
            yv = None
            try:
                yv = hist.yview()
            except Exception:
                yv = None
            if yv and len(yv) >= 2:
                try:
                    if float(yv[1]) < 0.995:
                        return False
                except Exception:
                    pass
            # 1. Exact physical line visibility check (independent of document length)
            dinfo = hist.dlineinfo("end-1c")
            if dinfo is not None:
                return True
            # 2. Viewport fraction fallback for unmapped states (exact bottom >= 0.995)
            if yv and len(yv) >= 2:
                return float(yv[1]) >= 0.995 or (float(yv[0]) == 0.0 and float(yv[1]) >= 1.0)
            return True
        except Exception:
            return True

    def _should_lock_scroll(self) -> bool:
        """Returns True when viewport auto-scroll must be suppressed and preserved."""
        cfg = getattr(self, "config", None) or {}
        if bool(cfg.get("scroll_lock_enabled", False)):
            return True
        if bool(getattr(self, "_user_scrolled_up", False)):
            return True
        if not self._is_chat_at_bottom():
            return True
        return False

    def _capture_scroll_anchor(self, hist):
        """Captures (should_lock, saved_y0, saved_top) prior to chat_history mutation."""
        if hist is None:
            return (False, None, None)
        should_lock = self._should_lock_scroll()
        if not should_lock:
            return (False, None, None)
        saved_y0 = None
        saved_top = None
        try:
            yv = hist.yview()
            if yv and len(yv) >= 1:
                saved_y0 = float(yv[0])
        except Exception:
            saved_y0 = None
        try:
            top_idx = hist.index("@0,0")
            if isinstance(top_idx, str) and re.match(r"^\d+\.\d+$", top_idx):
                saved_top = top_idx
                try:
                    hist.mark_set("_chat_scroll_anchor", top_idx)
                    hist.mark_gravity("_chat_scroll_anchor", tk.LEFT)
                except Exception:
                    pass
        except Exception:
            saved_top = None
        return (True, saved_y0, saved_top)

    def _restore_or_scroll_bottom(self, hist, should_lock, saved_y0, saved_top=None, target="end-1c"):
        """Restores viewport when scroll-locked; otherwise scrolls to target."""
        if hist is None:
            return
        try:
            if should_lock:
                try:
                    if "_chat_scroll_anchor" in hist.mark_names():
                        hist.yview("_chat_scroll_anchor")
                        return
                except Exception:
                    pass
                if saved_top:
                    try:
                        hist.yview(saved_top)
                        return
                    except Exception:
                        pass
                if saved_y0 is not None:
                    hist.yview_moveto(saved_y0)
            else:
                hist.see(target)
        except Exception:
            pass

    def _check_user_scroll(self, event=None):
        """Updates user scroll intent based on whether the bottom line is visible."""
        try:
            if not self._is_chat_at_bottom():
                self._user_scrolled_up = True
            else:
                self._user_scrolled_up = False
        except Exception:
            pass

    def _advance_chronological_end(self, idx_expr=None):
        """Advance the 'last_chronological_end' mark in chat_history so it never moves backward."""
        hist = getattr(self, "chat_history", None)
        if hist is None:
            return
        try:
            target = hist.index(idx_expr if idx_expr is not None else (tk.END + "-1c"))
            if "last_chronological_end" not in hist.mark_names() or hist.compare(target, ">", "last_chronological_end"):
                hist.mark_set("last_chronological_end", target)
                hist.mark_gravity("last_chronological_end", tk.LEFT)
        except Exception:
            pass

    def _get_chronological_floor(self) -> str:
        """Return the maximum safe floor index across user_prompt_end, last_chronological_end, last_tool_call_end, and current_visible_segment_start."""
        hist = getattr(self, "chat_history", None)
        if hist is None:
            return "1.0"
        candidates = ["1.0"]
        try:
            marks = hist.mark_names()
        except Exception:
            marks = ()
        for mk in ("user_prompt_end", "last_chronological_end", "last_tool_call_end"):
            if mk in marks:
                try:
                    candidates.append(hist.index(mk))
                except Exception:
                    pass
        vis_start = (getattr(self, "state", None) or {}).get("current_visible_segment_start")
        if vis_start:
            try:
                candidates.append(hist.index(vis_start))
            except Exception:
                pass
        best = candidates[0]
        for c in candidates[1:]:
            try:
                if hist.compare(c, ">", best):
                    best = c
            except Exception:
                pass
        return best

    @staticmethod
    def _sync_chat_layout(hist):
        """Force Tk Text to recompute display-line geometry and scrollbar range immediately."""
        if hist is None:
            return
        try:
            hist.tk.call(hist._w, "sync")
        except Exception:
            pass
        try:
            hist.update_idletasks()
        except Exception:
            pass

    @staticmethod
    def _insert_proxy_body(hist, entry: Dict[str, Any], text: str, tags):
        """Insert dropdown body text at end_mark using temporary RIGHT gravity, then restore LEFT gravity."""
        if hist is None or not text:
            return
        end_mk = entry["end_mark"]
        try:
            hist.mark_gravity(end_mk, tk.RIGHT)
            hist.insert(end_mk, text, tags)
        finally:
            try:
                hist.mark_gravity(end_mk, tk.LEFT)
            except Exception:
                pass

    @staticmethod
    def _clear_proxy_body(hist, block_id: str, entry: Dict[str, Any]):
        """Delete ONLY spans tagged with block_id so later chat history can never be swallowed."""
        if hist is None:
            return
        try:
            ranges = hist.tag_ranges(block_id)
        except Exception:
            ranges = ()
        for i in range(len(ranges) - 2, -1, -2):
            try:
                hist.delete(ranges[i], ranges[i + 1])
            except Exception:
                pass
        try:
            start_idx = hist.index(entry["start_mark"])
            hist.mark_set(entry["end_mark"], start_idx)
            hist.mark_gravity(entry["end_mark"], tk.LEFT)
        except Exception:
            pass

    @staticmethod
    def _dropdown_button_label(entry: Dict[str, Any], expanded: Optional[bool] = None, title: Optional[str] = None) -> str:
        """Button label for proxy dropdowns; tool-trace pills use ▶/▼, others [+]/[-]."""
        if expanded is None:
            expanded = bool(entry.get("expanded"))
        if title is None:
            title = entry.get("title", "")
        if entry.get("kind") == "tool_trace":
            return f"{'▼' if expanded else '▶'} {title}"
        return f"{'[-]' if expanded else '[+]'} {title}"

    def _create_proxy_dropdown(
        self,
        block_id: str,
        kind: str,
        title: str,
        fg_color: str,
        body_tag: str,
        initial_text: str = "",
        expanded: bool = False,
        nested_cyc_tag: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create an inline chronological proxy-loaded collapsible dropdown in chat_history."""
        if not hasattr(self, "_dropdown_store") or self._dropdown_store is None:
            self._dropdown_store = {}
        if block_id in self._dropdown_store:
            return self._dropdown_store[block_id]

        hist = getattr(self, "chat_history", None)
        if hist is None:
            return {}

        fonts_d = getattr(self, "fonts", {}) or {}
        btn_font = fonts_d.get("stats") or ("Segoe UI", 9)
        log_font = fonts_d.get("log") or ("Consolas", 9)

        btn_text = ChatbotApp._dropdown_button_label({"kind": kind, "expanded": bool(expanded), "title": title})
        btn = tk.Button(
            hist,
            text=btn_text,
            bg=THEME.get("button_bg_color", "#1d1d24"),
            fg=fg_color,
            activebackground=THEME.get("button_active_color", "#382e24"),
            activeforeground=THEME.get("accent_highlight", "#ff8800"),
            relief=tk.FLAT,
            font=btn_font,
            cursor="hand2",
            padx=6,
            pady=2,
        )
        btn.config(command=lambda bid=block_id: ChatbotApp._toggle_proxy_dropdown(self, bid))

        hist.config(state='normal')
        if nested_cyc_tag:
            hist.insert(tk.END, "  ", (nested_cyc_tag, "ai"))
            hist.window_create(tk.END, window=btn)
            hist.tag_add(nested_cyc_tag, "end-2c", "end-1c")
            hist.tag_add("ai", "end-2c", "end-1c")
            hist.insert(tk.END, "\n\n", (nested_cyc_tag, "ai"))
        else:
            hist.insert(tk.END, "\n", ("ai",))
            hist.window_create(tk.END, window=btn)
            hist.insert(tk.END, "\n\n", ("ai",))

        start_mark = f"{block_id}_start"
        end_mark = f"{block_id}_end"
        anchor_idx = hist.index(tk.END + "-2c")
        hist.mark_set(start_mark, anchor_idx)
        hist.mark_gravity(start_mark, tk.LEFT)
        hist.mark_set(end_mark, anchor_idx)
        hist.mark_gravity(end_mark, tk.LEFT)

        if kind == "thought":
            hist.tag_config(body_tag, elide=not expanded, lmargin1=20, lmargin2=20)
            hist.tag_config(block_id, elide=not expanded, lmargin1=20, lmargin2=20)
        else:
            hist.tag_config(body_tag, elide=not expanded, foreground="#9ab0c2", font=log_font, lmargin1=18, lmargin2=18)
            hist.tag_config(block_id, elide=not expanded, foreground="#9ab0c2", font=log_font, lmargin1=18, lmargin2=18)

        entry: Dict[str, Any] = {
            "block_id": block_id,
            "kind": kind,
            "title": title,
            "fg_color": fg_color,
            "body_tag": body_tag,
            "text": str(initial_text or ""),
            "expanded": bool(expanded),
            "sealed": False,
            "btn": btn,
            "start_mark": start_mark,
            "end_mark": end_mark,
            "nested_cyc_tag": nested_cyc_tag,
        }
        self._dropdown_store[block_id] = entry

        if expanded and initial_text:
            base_tag = "md_thought" if kind == "thought" else "ai"
            tags = tuple(t for t in (nested_cyc_tag, body_tag, block_id, base_tag) if t)
            disp = initial_text if initial_text.endswith("\n") else (initial_text + "\n")
            ChatbotApp._insert_proxy_body(hist, entry, disp, tags)

        self._advance_chronological_end(tk.END + "-1c")
        hist.config(state='disabled')
        return entry

    def _append_proxy_dropdown(self, block_id: str, chunk: str):
        """Append text to a proxy dropdown's backing store (and Tk.Text only if expanded)."""
        store = getattr(self, "_dropdown_store", None) or {}
        entry = store.get(block_id)
        if not entry or not chunk:
            return
        entry["text"] += chunk
        if entry.get("expanded"):
            hist = getattr(self, "chat_history", None)
            if hist is None:
                return
            base_tag = "md_thought" if entry.get("kind") == "thought" else "ai"
            tags = tuple(t for t in (entry.get("nested_cyc_tag"), entry.get("body_tag"), block_id, base_tag) if t)
            hist.config(state='normal')
            ChatbotApp._insert_proxy_body(hist, entry, chunk, tags)
            self._advance_chronological_end(entry["end_mark"])
            hist.config(state='disabled')

    def _set_proxy_dropdown(self, block_id: str, full_text: str, new_title: Optional[str] = None):
        """Replace backing text (and update button title) of a proxy dropdown."""
        store = getattr(self, "_dropdown_store", None) or {}
        entry = store.get(block_id)
        if not entry:
            return
        entry["text"] = str(full_text or "")
        if new_title is not None:
            entry["title"] = new_title
            btn = entry.get("btn")
            if btn and hasattr(btn, "winfo_exists") and btn.winfo_exists():
                btn.config(text=ChatbotApp._dropdown_button_label(entry, title=new_title))
        if entry.get("expanded"):
            hist = getattr(self, "chat_history", None)
            if hist is None:
                return
            hist.config(state='normal')
            ChatbotApp._clear_proxy_body(hist, block_id, entry)
            if entry["text"]:
                base_tag = "md_thought" if entry.get("kind") == "thought" else "ai"
                tags = tuple(t for t in (entry.get("nested_cyc_tag"), entry.get("body_tag"), block_id, base_tag) if t)
                disp = entry["text"] if entry["text"].endswith("\n") else (entry["text"] + "\n")
                ChatbotApp._insert_proxy_body(hist, entry, disp, tags)
            self._advance_chronological_end(entry["end_mark"])
            hist.config(state='disabled')

    def _close_proxy_dropdown(self, block_id: str, new_title: Optional[str] = None, collapse: bool = True):
        """Seal a proxy dropdown and optionally collapse/purge its body from Tk.Text."""
        store = getattr(self, "_dropdown_store", None) or {}
        entry = store.get(block_id)
        if not entry:
            return
        entry["sealed"] = True
        if new_title is not None:
            entry["title"] = new_title
        hist = getattr(self, "chat_history", None)
        if collapse and entry.get("expanded") and hist is not None:
            entry["expanded"] = False
            hist.config(state='normal')
            ChatbotApp._clear_proxy_body(hist, block_id, entry)
            try:
                hist.tag_config(block_id, elide=True)
                hist.tag_config(entry["body_tag"], elide=True)
            except Exception:
                pass
            hist.config(state='disabled')
        btn = entry.get("btn")
        if btn and hasattr(btn, "winfo_exists") and btn.winfo_exists():
            btn.config(text=ChatbotApp._dropdown_button_label(entry))

    def _toggle_proxy_dropdown(self, block_id: str):
        """Lazily insert body text on expand and delete it from Tk.Text on collapse without scroll cliff."""
        store = getattr(self, "_dropdown_store", None) or {}
        entry = store.get(block_id)
        hist = getattr(self, "chat_history", None)
        if not entry or hist is None:
            return
        new_expanded = not bool(entry.get("expanded"))
        entry["expanded"] = new_expanded

        was_at_bottom = False
        try:
            was_at_bottom = self._is_chat_at_bottom()
        except Exception:
            pass
        btn = entry.get("btn")
        btn_idx = None
        try:
            btn_idx = hist.index(btn) if btn is not None else hist.index(entry["start_mark"])
        except Exception:
            try:
                btn_idx = hist.index(entry["start_mark"])
            except Exception:
                btn_idx = None
        top_was_inside_body = False
        has_top_anchor = False
        try:
            top_idx = hist.index("@0,0")
            if isinstance(top_idx, str) and re.match(r"^\d+\.\d+$", top_idx):
                hist.mark_set("_toggle_top_anchor", top_idx)
                hist.mark_gravity("_toggle_top_anchor", tk.LEFT)
                has_top_anchor = True
                if not new_expanded:
                    s_idx = hist.index(entry["start_mark"])
                    e_idx = hist.index(entry["end_mark"])
                    if hist.compare(top_idx, ">=", s_idx) and hist.compare(top_idx, "<=", e_idx):
                        top_was_inside_body = True
        except Exception:
            pass

        hist.config(state='normal')
        if new_expanded:
            ChatbotApp._clear_proxy_body(hist, block_id, entry)
            try:
                hist.tag_config(block_id, elide=False)
                hist.tag_config(entry["body_tag"], elide=False)
            except Exception:
                pass
            txt = entry.get("text") or ""
            if txt:
                base_tag = "md_thought" if entry.get("kind") == "thought" else "ai"
                tags = tuple(t for t in (entry.get("nested_cyc_tag"), entry.get("body_tag"), block_id, base_tag) if t)
                disp = txt if txt.endswith("\n") else (txt + "\n")
                ChatbotApp._insert_proxy_body(hist, entry, disp, tags)
                if (
                    entry.get("kind") == "thought"
                    and self.config.get("media_rendering", 2) > 0
                    and self.config.get("inline_markdown", True)
                ):
                    try:
                        self._apply_markdown(
                            hist.index(entry["start_mark"]),
                            hist.index(entry["end_mark"]),
                            (entry["body_tag"], block_id, "md_thought"),
                            is_thought=True,
                        )
                    except Exception:
                        pass
            ChatbotApp._advance_chronological_end(self, entry["end_mark"])
        else:
            ChatbotApp._clear_proxy_body(hist, block_id, entry)
            try:
                hist.tag_config(block_id, elide=True)
                hist.tag_config(entry["body_tag"], elide=True)
            except Exception:
                pass
        hist.config(state='disabled')
        if btn and hasattr(btn, "winfo_exists") and btn.winfo_exists():
            btn.config(text=ChatbotApp._dropdown_button_label(entry, expanded=new_expanded))

        ChatbotApp._sync_chat_layout(hist)
        try:
            if not new_expanded:
                if top_was_inside_body and btn_idx:
                    hist.yview(btn_idx)
                elif has_top_anchor and "_toggle_top_anchor" in hist.mark_names():
                    hist.yview("_toggle_top_anchor")
                elif btn_idx:
                    hist.see(btn_idx)
            else:
                if was_at_bottom:
                    hist.see(entry["end_mark"])
                elif has_top_anchor and "_toggle_top_anchor" in hist.mark_names():
                    hist.yview("_toggle_top_anchor")
        except Exception:
            pass
        finally:
            try:
                if "_toggle_top_anchor" in hist.mark_names():
                    hist.mark_unset("_toggle_top_anchor")
            except Exception:
                pass
        try:
            self._check_user_scroll()
        except Exception:
            pass

    def _handle_thought_close(self):
        """Seal the active thought proxy dropdown so later thoughts open a new chronological block."""
        if getattr(self, "thought_stream_buffer", ""):
            buf = self.thought_stream_buffer
            self.thought_stream_buffer = ""
            self._update_thought_dropdown(buf)
        bid = (getattr(self, "state", None) or {}).get("current_think_block_id")
        if bid:
            self._close_proxy_dropdown(bid, new_title="View Thinking Process", collapse=True)
            self.state["current_think_block_id"] = None
            self.state["current_think_tag"] = None
            self.state["current_think_btn"] = None
            self.state["thought_stream_lead_cleaned"] = False

    def _update_thought_dropdown(self, chunk):
        """Inserts streamed thought chunk into the current chronological proxy thought dropdown."""
        hist = self.chat_history
        if hist is None or not chunk: return
        
        clean_chunk = re.sub(
            r'(?i)<think>|<thought>|\[DRAFT\]|<\|channel>thought|<channel\|thought>|<\|channel\|?>analysis|<\|channel\|?>thought|<\|channel\|?>final|<\|channel\|?>text|<\|channel\|?>assistant|<channel\s*\|?>|<\/think>|<\/thought>|<\/\|think\|>|<\|think\|>|<\|im_start\|?>thought|<\|im_end\|?>|\[\/DRAFT\]|<\|channel>text|<\|channel>assistant|<channel\|>|<\/channel\|>|(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>|<\|start\|>assistant\s+to=[\w.-]+|<\|message\|>|<\|start\|>|<\|end\|>|<\|eom\|>|<\|eot\|>',
            '',
            chunk
        )
        if not self.state.get("thought_stream_lead_cleaned"):
            clean_lower = clean_chunk.lower()
            if clean_lower.startswith("thought\r\n") or clean_lower.startswith("thought\n"):
                clean_chunk = clean_chunk[9:] if clean_lower.startswith("thought\r\n") else clean_chunk[8:]
                self.state["thought_stream_lead_cleaned"] = True
            elif clean_lower.startswith("thought:") or clean_lower.startswith("thought "):
                clean_chunk = clean_chunk[8:]
                self.state["thought_stream_lead_cleaned"] = True
            elif clean_lower.strip() == "thought":
                clean_chunk = ""
            elif clean_chunk.strip():
                clean_chunk = re.sub(r'(?i)^thought\s*', '', clean_chunk)
                self.state["thought_stream_lead_cleaned"] = True

        if not clean_chunk or not clean_chunk.strip(): return
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)

        bid = self.state.get("current_think_block_id")
        if not bid:
            if not self.state.get("response_started", False):
                self.state["response_start_idx"] = hist.index(tk.END + "-1c")
                self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
                self.state["response_started"] = True
                think = getattr(self, "thinking_display", None)
                if think and think.winfo_exists():
                    think.set_phase("reasoning")
            self.chunk_counter = getattr(self, "chunk_counter", 0) + 1
            bid = f"think_block_{int(time.time() * 1000)}_{self.chunk_counter}"
            entry = self._create_proxy_dropdown(
                block_id=bid,
                kind="thought",
                title="View Thinking Process",
                fg_color=THEME.get("electric_blue", "#00bfff"),
                body_tag=bid,
                initial_text="",
                expanded=False,
            )
            self.state["current_think_block_id"] = bid
            self.state["current_think_tag"] = bid
            self.state["current_think_btn"] = entry.get("btn")
            self.state["thought_streamed"] = True
            if not hasattr(self, "thought_dropdown_buttons"):
                self.thought_dropdown_buttons = []
            if entry.get("btn"):
                self.thought_dropdown_buttons.append(entry["btn"])

        self._append_proxy_dropdown(bid, clean_chunk)
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target="end-1c")

    def _update_agentic_dropdown(self, chunk):
        """Inserts streamed agentic / delegation chunk into the chat dropdown."""
        hist = self.chat_history
        if hist is None or not chunk: return
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        self._ensure_agentic_dropdown()
        tag = self.state.get("current_agentic_tag")
        if not tag: return
        
        hist.config(state='normal')
        hist.insert(tk.END, chunk, (tag, "md_thought"))
        hist.config(state='disabled')
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target="end-1c")

    def _buffer_thought_log(self, content):
        """Buffers live reasoning/thought tokens and flushes them to thought_log."""
        if not content: return
        self.log_update_buffer += content
        self._flush_log_buffer()

    def _ensure_nvme_spool(self):
        if getattr(self, "_nvme_spool", None) is None:
            from System.nvme_log_spool import NvmeLogSpool
            self._nvme_spool = NvmeLogSpool(os.path.dirname(os.path.abspath(__file__)))
        return self._nvme_spool

    def _buffer_subagent_log(self, content: str, tag: str = "subagent_body", append_newline: bool = True):
        if not content:
            return
        w = getattr(self, "subagent_log", None)
        if w is not None and w.winfo_exists():
            try:
                w.config(state='normal')
                text = (content if content.endswith("\n") else content + "\n") if append_newline else content
                w.insert(tk.END, text, tag)
                if int(float(w.index("end-1c"))) > 6000:
                    spilled = w.get("1.0", "2000.0")
                    w.delete("1.0", "2000.0")
                    pages = self._ensure_nvme_spool().spill("subagent_log", spilled, tag="subagent_body")
                    w.tag_configure("subagent_spool_link", foreground=THEME.get("electric_blue", "#00d4ff"), underline=True)
                    def _on_spool_click(_e=None, widget=w):
                        try:
                            loaded = self._ensure_nvme_spool().load_latest("subagent_log", n=500)
                            if loaded:
                                widget.config(state='normal')
                                widget.insert("2.0", "\n".join(loaded) + "\n", "subagent_body")
                                widget.config(state='disabled')
                        except Exception:
                            pass
                    w.tag_bind("subagent_spool_link", "<Button-1>", _on_spool_click)
                    w.insert("1.0", f"[NVMe Spool: {pages} archived page(s) saved — click to load]\n", ("subagent_hdr", "subagent_spool_link"))
                if w.yview()[1] >= 0.9:
                    w.see(tk.END)
                w.config(state='disabled')
            except Exception:
                pass

    def _buffer_tool_log(self, content):
        if not content: return
        if self.tool_log and self.tool_log.winfo_exists():
            try:
                self.tool_log.config(state='normal')
                self.tool_log.insert(tk.END, content + "\n\n", "stdout")
                if self.tool_log.yview()[1] >= 0.9:
                    self.tool_log.see(tk.END)
                self.tool_log.config(state='disabled')
            except: pass

    def _buffer_diag_log(self, content):
        if not content: return
        if self.diag_log and self.diag_log.winfo_exists():
            try:
                self.diag_log.config(state='normal')
                self.diag_log.insert(tk.END, content + "\n", "diag")
                if self.diag_log.yview()[1] >= 0.9:
                    self.diag_log.see(tk.END)
                self.diag_log.config(state='disabled')
            except: pass

    def _buffer_terminal_log(self, content):
        if not content:
            return
        term = getattr(self, "terminal_output", None)
        if term is not None and term.winfo_exists():
            try:
                term.config(state="normal")
                term.insert(tk.END, content if content.endswith("\n") else f"{content}\n")
                term.see(tk.END)
                term.config(state="disabled")
            except Exception:
                pass

    def _clear_terminal_output(self):
        term = getattr(self, "terminal_output", None)
        if term is not None and term.winfo_exists():
            try:
                term.config(state="normal")
                term.delete("1.0", tk.END)
                term.config(state="disabled")
            except Exception:
                pass

    def apply_terminal_drawer_visibility(self, visible: Optional[bool] = None):
        show = bool(self.config.get("show_terminal_drawer", True)) if visible is None else bool(visible)
        drawer = getattr(self, "terminal_drawer_frame", None)
        if drawer is None or not drawer.winfo_exists():
            return
        if not show:
            if getattr(self, "_terminal_expanded", False):
                self.toggle_terminal_drawer(expand=False)
            drawer.pack_forget()
            return
        expanded = bool(getattr(self, "_terminal_expanded", False))
        pack_kwargs = {
            "side": tk.BOTTOM,
            "fill": tk.BOTH if expanded else tk.X,
            "expand": expanded,
            "padx": 2,
            "pady": (2, 0),
        }
        tab_bar = getattr(self, "tab_bar_frame", None)
        if tab_bar is not None and tab_bar.winfo_exists() and tab_bar.winfo_manager() == "pack":
            pack_kwargs["after"] = tab_bar
        drawer.pack(**pack_kwargs)

    def toggle_terminal_drawer(self, expand: Optional[bool] = None):
        target_expand = (not getattr(self, "_terminal_expanded", False)) if expand is None else bool(expand)
        self._terminal_expanded = target_expand
        hist = getattr(self, "chat_history", None)
        drawer = getattr(self, "terminal_drawer_frame", None)
        body = getattr(self, "terminal_body_frame", None)
        btn = getattr(self, "terminal_toggle_btn", None)

        if target_expand:
            if not bool(self.config.get("show_terminal_drawer", True)):
                self.config["show_terminal_drawer"] = True
            if getattr(self, "active_tab", "active") != "active" and hasattr(self, "show_active_chat"):
                self.show_active_chat()
            if hist is not None and hist.winfo_exists():
                try:
                    hist.config(height=4)
                    hist.pack_configure(side=tk.TOP, fill=tk.X, expand=False)
                except Exception:
                    pass
            if body is not None and body.winfo_exists():
                body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            if drawer is not None and drawer.winfo_exists():
                try:
                    self.apply_terminal_drawer_visibility(True)
                except Exception:
                    pass
            if btn is not None and btn.winfo_exists():
                btn.config(text=">_ Terminal ▼")
            entry = getattr(self, "terminal_entry", None)
            if entry is not None and entry.winfo_exists():
                entry.focus_set()
        else:
            if body is not None and body.winfo_exists():
                body.pack_forget()
            if drawer is not None and drawer.winfo_exists() and drawer.winfo_manager() == "pack":
                try:
                    drawer.pack_configure(side=tk.BOTTOM, fill=tk.X, expand=False)
                except Exception:
                    pass
            if hist is not None and hist.winfo_exists():
                try:
                    hist.config(height=getattr(self, "_orig_chat_height", 24))
                    hist.pack_configure(side=tk.TOP, fill=tk.BOTH, expand=True)
                except Exception:
                    pass
            if btn is not None and btn.winfo_exists():
                btn.config(text=">_ Terminal ▲")

    def _emit_terminal_log(self, content: str):
        if not content:
            return
        root = getattr(self, "root", None)
        if root is not None:
            try:
                root.after(0, self._buffer_terminal_log, content)
                return
            except Exception:
                pass
        if hasattr(self, "process_queue") and self.process_queue:
            self.process_queue.put({"status": "terminal_log_update", "content": content})

    def _terminal_history_nav(self, delta: int):
        hist = getattr(self, "_terminal_cmd_history", None)
        entry = getattr(self, "terminal_entry", None)
        if not hist or entry is None:
            return "break"
        idx = max(0, min(len(hist), getattr(self, "_terminal_hist_idx", len(hist)) + delta))
        self._terminal_hist_idx = idx
        entry.delete(0, tk.END)
        if idx < len(hist):
            entry.insert(0, hist[idx])
        return "break"

    def _submit_terminal_entry(self):
        entry = getattr(self, "terminal_entry", None)
        if entry is None:
            return
        cmd = entry.get().strip()
        if not cmd:
            return
        hist = getattr(self, "_terminal_cmd_history", None)
        if hist is None:
            self._terminal_cmd_history = []
            hist = self._terminal_cmd_history
        if not hist or hist[-1] != cmd:
            hist.append(cmd)
        self._terminal_hist_idx = len(hist)
        entry.delete(0, tk.END)
        if not getattr(self, "_terminal_expanded", False):
            self.toggle_terminal_drawer(expand=True)
        threading.Thread(target=self.run_terminal_drawer_command, args=(cmd,), daemon=True).start()

    def _confirm_file_access(self, intent: str, target_path: str) -> str:
        """Thread-safe 3-way modal: 'allow_once', 'allow_folder' (saves to expanded_file_roots), or 'deny'."""
        root = getattr(self, "root", None)
        if root is None:
            return "deny"
        folder = target_path if os.path.isdir(target_path) else (os.path.dirname(target_path) or target_path)

        def _show_dialog() -> str:
            choice = ["deny"]
            dlg = tk.Toplevel(root)
            try:
                dlg.title("Approve External File Access")
                dlg.configure(bg=THEME["bg_color"])
                dlg.transient(root)
                dlg.resizable(False, False)
                msg = (
                    f"The AI requested '{intent}' access outside trusted roots:\n\n"
                    f"Path:\n{target_path}\n\n"
                    f"Folder (for Allow Folder):\n{folder}"
                )
                tk.Label(
                    dlg, text=msg, justify="left", wraplength=520,
                    bg=THEME["bg_color"], fg=THEME["fg_color"],
                    font=self.fonts["ui_small"], padx=14, pady=12,
                ).pack(fill="x")
                btn_row = tk.Frame(dlg, bg=THEME["bg_color"])
                btn_row.pack(fill="x", padx=14, pady=(0, 12))

                def _pick(val: str):
                    choice[0] = val
                    try:
                        dlg.grab_release()
                    except Exception:
                        pass
                    dlg.destroy()

                tk.Button(btn_row, text="Allow & Allowlist", command=lambda: _pick("allow_and_allowlist"), bg=THEME["widget_bg_color"], fg="#44dd88", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="left", padx=(0, 4))
                tk.Button(btn_row, text="Allow Folder", command=lambda: _pick("allow_folder"), bg=THEME["widget_bg_color"], fg="#66eeaa", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="left", padx=(0, 4))
                tk.Button(btn_row, text="Allow Once", command=lambda: _pick("allow_once"), bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=self.fonts["ui_small"], padx=8, pady=4).pack(side="left", padx=(0, 4))
                tk.Button(btn_row, text="Deny & Denylist", command=lambda: _pick("deny_and_denylist"), bg=THEME["widget_bg_color"], fg="#ff3333", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="right", padx=(4, 0))
                tk.Button(btn_row, text="Deny", command=lambda: _pick("deny"), bg=THEME["widget_bg_color"], fg="#ff7777", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="right")
                dlg.protocol("WM_DELETE_WINDOW", lambda: _pick("deny"))
                try:
                    dlg.grab_set()
                    dlg.focus_force()
                except Exception:
                    pass
                root.wait_window(dlg)
            except Exception:
                try:
                    dlg.destroy()
                except Exception:
                    pass
                raise
            return choice[0]

        if threading.current_thread() is threading.main_thread():
            try:
                return _show_dialog()
            except Exception:
                return "deny"

        done = threading.Event()
        decision = ["deny"]
        confirm_set = getattr(self, "_active_confirm_events", None)
        if confirm_set is not None:
            confirm_set.add(done)

        def _ask():
            try:
                decision[0] = _show_dialog()
            except Exception:
                decision[0] = "deny"
            finally:
                done.set()

        try:
            root.after(0, _ask)
        except Exception:
            if confirm_set is not None:
                confirm_set.discard(done)
            return "deny"
        try:
            approved = done.wait(timeout=120.0)
        finally:
            if confirm_set is not None:
                confirm_set.discard(done)
        if not approved:
            print("[APPROVAL TIMEOUT] File access approval dialog unanswered after 120s — treating as timeout, not denial.")
            return "approval_timeout"
        return decision[0]

    def _confirm_terminal_command(self, cmd: str, cwd: str, reason: str = "", category: str = "") -> Any:
        """Thread-safe modal: 'allow_once', 'allow_session', 'allow_and_allowlist', 'deny_and_denylist',
        False (deny/headless), or 'approval_timeout' (LES009: timeout != denial)."""
        root = getattr(self, "root", None)
        if root is None:
            return False

        def _show_dialog():
            choice = [False]
            dlg = tk.Toplevel(root)
            try:
                dlg.title("Approve Terminal Command")
                dlg.configure(bg=THEME["bg_color"])
                dlg.transient(root)
                dlg.resizable(False, False)
                header = "The AI requested to run a terminal command:"
                if reason:
                    header += f"\n\nFlagged:\n{reason}"
                header += f"\n\nDirectory:\n{cwd}\n\nCommand:"
                tk.Label(
                    dlg, text=header, justify="left", wraplength=560,
                    bg=THEME["bg_color"], fg=THEME["fg_color"],
                    font=self.fonts["ui_small"], padx=14, pady=0,
                ).pack(fill="x", pady=(12, 4))

                cmd_lines = max(2, min(12, cmd.count("\n") + 2))
                cmd_box = tk.Text(
                    dlg, height=cmd_lines, width=72, wrap="word",
                    bg=THEME["widget_bg_color"], fg=THEME["fg_color"],
                    font=self.fonts["ui_small"], relief="flat", padx=8, pady=6,
                )
                cmd_box.insert("1.0", cmd)
                cmd_box.configure(state="disabled")
                cmd_box.pack(fill="x", padx=14, pady=(0, 10))

                btn_row = tk.Frame(dlg, bg=THEME["bg_color"])
                btn_row.pack(fill="x", padx=14, pady=(0, 12))

                def _pick(val):
                    choice[0] = val
                    try:
                        dlg.grab_release()
                    except Exception:
                        pass
                    dlg.destroy()

                sess_lbl = f"Allow Session ({category})" if category and len(category) <= 22 else "Allow Session"
                tk.Button(btn_row, text="Allow & Allowlist", command=lambda: _pick("allow_and_allowlist"), bg=THEME["widget_bg_color"], fg="#44dd88", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="left", padx=(0, 4))
                tk.Button(btn_row, text=sess_lbl, command=lambda: _pick("allow_session"), bg=THEME["widget_bg_color"], fg="#66eeaa", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="left", padx=(0, 4))
                tk.Button(btn_row, text="Allow Once", command=lambda: _pick("allow_once"), bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=self.fonts["ui_small"], padx=8, pady=4).pack(side="left", padx=(0, 4))
                tk.Button(btn_row, text="Deny & Denylist", command=lambda: _pick("deny_and_denylist"), bg=THEME["widget_bg_color"], fg="#ff3333", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="right", padx=(4, 0))
                tk.Button(btn_row, text="Deny", command=lambda: _pick(False), bg=THEME["widget_bg_color"], fg="#ff7777", font=self.fonts["ui_small"], padx=8, pady=4).pack(side="right")
                dlg.protocol("WM_DELETE_WINDOW", lambda: _pick(False))
                try:
                    dlg.grab_set()
                    dlg.focus_force()
                except Exception:
                    pass
                root.wait_window(dlg)
            except Exception:
                try:
                    dlg.destroy()
                except Exception:
                    pass
                raise
            return choice[0]

        if threading.current_thread() is threading.main_thread():
            try:
                return _show_dialog()
            except Exception:
                return False

        done = threading.Event()
        decision = [False]
        confirm_set = getattr(self, "_active_confirm_events", None)
        if confirm_set is not None:
            confirm_set.add(done)

        def _ask():
            try:
                decision[0] = _show_dialog()
            except Exception:
                decision[0] = False
            finally:
                done.set()

        try:
            root.after(0, _ask)
        except Exception:
            if confirm_set is not None:
                confirm_set.discard(done)
            return False
        try:
            approved = done.wait(timeout=120.0)
        finally:
            if confirm_set is not None:
                confirm_set.discard(done)
        c_ev = getattr(self, "tool_cancel_event", None)
        s_ev = getattr(self, "stop_process", None)
        if (c_ev is not None and c_ev.is_set() is True) or (s_ev is not None and s_ev.is_set() is True):
            return False
        if not approved:
            print("[APPROVAL TIMEOUT] Terminal approval dialog unanswered after 120s — treating as timeout, not denial.")
            return "approval_timeout"
        return decision[0]

    def _confirm_inline_python(self, cmd: str, cwd: str) -> str:
        """Thread-safe 3-way modal: 'allow_once', 'allow_session' (memory only), or 'deny'."""
        root = getattr(self, "root", None)
        if root is None:
            return "deny"

        def _show_dialog() -> str:
            choice = ["deny"]
            dlg = tk.Toplevel(root)
            try:
                dlg.title("Approve Inline Python Command")
                dlg.configure(bg=THEME["bg_color"])
                dlg.transient(root)
                dlg.resizable(False, False)
                msg = (
                    "The AI requested to run inline Python (-c/--command):\n\n"
                    f"Directory:\n{cwd}\n\n"
                    f"Command:\n{cmd}"
                )
                tk.Label(
                    dlg, text=msg, justify="left", wraplength=520,
                    bg=THEME["bg_color"], fg=THEME["fg_color"],
                    font=self.fonts["ui_small"], padx=14, pady=12,
                ).pack(fill="x")
                btn_row = tk.Frame(dlg, bg=THEME["bg_color"])
                btn_row.pack(fill="x", padx=14, pady=(0, 12))

                def _pick(val: str):
                    choice[0] = val
                    try:
                        dlg.grab_release()
                    except Exception:
                        pass
                    dlg.destroy()

                tk.Button(btn_row, text="Allow Once", command=lambda: _pick("allow_once"), bg=THEME["widget_bg_color"], fg=THEME["electric_blue"], font=self.fonts["ui_small"], padx=10, pady=4).pack(side="left", padx=(0, 6))
                tk.Button(btn_row, text="Allow for This Session", command=lambda: _pick("allow_session"), bg=THEME["widget_bg_color"], fg="#44dd88", font=self.fonts["ui_small"], padx=10, pady=4).pack(side="left", padx=(0, 6))
                tk.Button(btn_row, text="Deny", command=lambda: _pick("deny"), bg=THEME["widget_bg_color"], fg="#ff5555", font=self.fonts["ui_small"], padx=10, pady=4).pack(side="right")
                dlg.protocol("WM_DELETE_WINDOW", lambda: _pick("deny"))
                try:
                    dlg.grab_set()
                    dlg.focus_force()
                except Exception:
                    pass
                root.wait_window(dlg)
            except Exception:
                try:
                    dlg.destroy()
                except Exception:
                    pass
                raise
            return choice[0]

        if threading.current_thread() is threading.main_thread():
            try:
                return _show_dialog()
            except Exception:
                return "deny"

        done = threading.Event()
        decision = ["deny"]
        confirm_set = getattr(self, "_active_confirm_events", None)
        if confirm_set is not None:
            confirm_set.add(done)

        def _ask():
            try:
                decision[0] = _show_dialog()
            except Exception:
                decision[0] = "deny"
            finally:
                done.set()

        try:
            root.after(0, _ask)
        except Exception:
            if confirm_set is not None:
                confirm_set.discard(done)
            return "deny"
        try:
            approved = done.wait(timeout=120.0)
        finally:
            if confirm_set is not None:
                confirm_set.discard(done)
        c_ev = getattr(self, "tool_cancel_event", None)
        s_ev = getattr(self, "stop_process", None)
        if (c_ev is not None and c_ev.is_set() is True) or (s_ev is not None and s_ev.is_set() is True):
            return "deny"
        if not approved:
            print("[APPROVAL TIMEOUT] Inline Python approval dialog unanswered after 120s — treating as timeout, not denial.")
            return "approval_timeout"
        return decision[0]

    def run_terminal_drawer_command(self, cmd_str: str, cwd: Optional[str] = None) -> str:
        target_cwd = cwd or getattr(self, "_terminal_cwd", None) or getattr(self, "script_dir", os.getcwd())
        self._emit_terminal_log(f"PS {target_cwd}> {cmd_str}")
        try:
            from System.tool_registry import extract_cd_target, run_shell_command, split_shell_segments
        except Exception:
            extract_cd_target = None
            run_shell_command = None
            split_shell_segments = None

        low = cmd_str.strip()
        segments = split_shell_segments(low) if callable(split_shell_segments) else [low]
        cd_dest = extract_cd_target(segments[0]) if (len(segments) <= 1 and segments and callable(extract_cd_target)) else None
        if cd_dest is None and len(segments) <= 1 and (low.lower().startswith("cd ") or low.lower() == "cd"):
            cd_dest = low[2:].strip().strip('"').strip("'")
            if cd_dest.lower().startswith("/d "):
                cd_dest = cd_dest[3:].strip().strip('"').strip("'")

        if cd_dest is not None:
            if not cd_dest:
                output = target_cwd
            else:
                expanded_dest = os.path.expanduser(cd_dest) if cd_dest.startswith("~") else cd_dest
                new_dir = os.path.abspath(os.path.join(target_cwd, expanded_dest))
                if os.path.isdir(new_dir):
                    self._terminal_cwd = new_dir
                    output = f"Changed directory to {new_dir}"
                    lbl = getattr(self, "terminal_cwd_lbl", None)
                    root = getattr(self, "root", None)
                    if lbl is not None and root is not None:
                        try:
                            root.after(0, lambda d=os.path.basename(new_dir) or new_dir: lbl.config(text=d) if lbl.winfo_exists() else None)
                        except Exception:
                            pass
                else:
                    output = f"[TERMINAL ERROR] Directory not found: {new_dir}"
            self._emit_terminal_log(output)
            return output
        try:
            if callable(run_shell_command):
                _c_ev = getattr(self, "tool_cancel_event", None)
                _p_reg = (getattr(self, "_active_tool_procs", None), getattr(self, "_active_tool_procs_lock", None))
                proc = run_shell_command(cmd_str, cwd=target_cwd, timeout=30, cancel_event=_c_ev, proc_registry=_p_reg)
            else:
                ps_exe = shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"
                wrapped = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $OutputEncoding = [System.Text.Encoding]::UTF8\n" + cmd_str
                cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                proc = subprocess.run(
                    [ps_exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped],
                    shell=False,
                    cwd=target_cwd,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=cflags,
                )
            out_parts = []
            if proc.stdout:
                out_parts.append(proc.stdout.rstrip())
            if proc.stderr:
                out_parts.append(f"[STDERR]\n{proc.stderr.rstrip()}")
            output = "\n".join(out_parts) if out_parts else f"(exit code {proc.returncode})"
        except Exception as e:
            output = f"[TERMINAL ERROR] {e}"
        self._emit_terminal_log(output)
        return output

    def _buffer_log(self, content, is_chat_template=False):
        """Update the System/Error log (⚠), auto-collapsing single or multi-line chat templates with a bottom arrow toggle."""
        if not content: return
        now_ts = time.time()
        low_c = content.lower()
        is_ct = bool(is_chat_template) or (
            "chat_template" in low_c
            or "chat template" in low_c
            or (len(content) > 200 and "{%" in content and "{{" in content)
        )
        # Continue grouping multi-line Jinja continuation chunks into the active collapsed block
        active_ct_tag = getattr(self, "_active_ct_tag", None)
        active_ct_mark = getattr(self, "_active_ct_mark", None)
        active_ct_ts = getattr(self, "_active_ct_ts", 0.0)
        is_continuation = (
            active_ct_tag is not None
            and active_ct_mark is not None
            and (now_ts - active_ct_ts) < 2.0
            and (
                is_ct
                or any(tok in content for tok in ("{%", "%}", "{{", "}}", "add_generation_prompt", "bos_token", "eos_token", "messages"))
                or content.startswith((" ", "\t"))
            )
        )
        if self.error_log and self.error_log.winfo_exists():
            try:
                self.error_log.config(state='normal')
                if is_continuation and active_ct_mark in self.error_log.mark_names():
                    # Append into existing collapsed block right before the toggle button
                    self.error_log.insert(active_ct_mark, f"{content.rstrip()}\n", (active_ct_tag, "stderr"))
                    self._active_ct_ts = now_ts
                elif is_ct:
                    ct_tag = f"ct_{int(now_ts * 1000)}_{random.randint(100, 999)}"
                    ct_mark = f"{ct_tag}_end"
                    self.error_log.insert(tk.END, "\n[CHAT TEMPLATE] ", "stderr")
                    self.error_log.insert(tk.END, f"\n{content.strip()}\n", (ct_tag, "stderr"))
                    self.error_log.mark_set(ct_mark, "end-1c")
                    self.error_log.mark_gravity(ct_mark, tk.RIGHT)
                    self.error_log.tag_config(ct_tag, elide=True)
                    btn_ct = tk.Button(
                        self.error_log,
                        text="▼ Show Chat Template",
                        bg=THEME.get("button_bg_color", "#24201c"),
                        fg=THEME.get("electric_blue", "#00bfff"),
                        relief=tk.FLAT,
                        font=self.fonts.get("stats", ("Consolas", 8)),
                        cursor="hand2",
                        padx=4,
                        pady=1,
                    )
                    def _toggle_ct(t=ct_tag, b=btn_ct):
                        is_el = str(self.error_log.tag_cget(t, "elide")) in ("1", "True", "true")
                        self.error_log.tag_config(t, elide=not is_el)
                        b.config(text="▲ Collapse Chat Template" if is_el else "▼ Show Chat Template")
                    btn_ct.config(command=_toggle_ct)
                    self.error_log.window_create(tk.END, window=btn_ct)
                    self.error_log.insert(tk.END, "\n", "stderr")
                    self._active_ct_tag = ct_tag
                    self._active_ct_mark = ct_mark
                    self._active_ct_ts = now_ts
                else:
                    self._active_ct_tag = None
                    self._active_ct_mark = None
                    self.error_log.insert(tk.END, content + "\n", "stderr")
                if self.error_log.yview()[1] >= 0.9:
                    self.error_log.see(tk.END)
                self.error_log.config(state='disabled')
            except: pass

    def _flush_log_buffer(self, force=False):
        now = time.time()
        if self.log_update_buffer and (force or now - self.last_log_dispatch > 0.2 or len(self.log_update_buffer) > 1000):
            if len(self.log_update_buffer) > 20000:
                overflow = self.log_update_buffer[:-8000]
                pages = self._ensure_nvme_spool().spill("thought_log", overflow, tag="stdout")
                self.log_update_buffer = f"\n[NVMe Spool: saved overflow chunk #{pages}]\n" + self.log_update_buffer[-8000:]
            
            if self.thought_log and self.thought_log.winfo_exists():
                try:
                    self.thought_log.config(state='normal')
                    self.thought_log.insert(tk.END, self.log_update_buffer, "stdout")
                    if self.thought_log.yview()[1] >= 0.9:
                        self.thought_log.see(tk.END)
                    self.thought_log.config(state='disabled')
                except: pass
            
            self.log_update_buffer = ""
            self.last_log_dispatch = now
        
        # Throttling maintenance
        #self.log_update_limit = 20

    def _schedule_queue_poll(self, delay_ms: int = 100) -> None:
        """Schedule a single check_process_queue callback, cancelling any pending timer first."""
        root = getattr(self, "root", None)
        if root is None:
            return
        pending = getattr(self, "_queue_poll_after_id", None)
        if pending is not None:
            try:
                root.after_cancel(pending)
            except Exception:
                pass
            self._queue_poll_after_id = None
        try:
            self._queue_poll_after_id = root.after(delay_ms, self.check_process_queue)
        except Exception:
            self._queue_poll_after_id = None

    def check_process_queue(self):
        """Apex Heartbeat: Processes worker messages with high-frequency UI safety."""
        self._queue_poll_after_id = None
        try:
            now = time.time()
            processed_count = 0
            q_size = self.process_queue.qsize()
            
            # 1. Process messages up to the limit to prevent UI stutter while dynamically clearing bursts
            batch_limit = max(self.log_update_limit, min(q_size, 300))
            while not self.process_queue.empty() and processed_count < batch_limit:
                msg = self.process_queue.get_nowait()
                status = msg.get("status")
                handler = self.queue_handlers.get(status)
                
                if handler:
                    handler(msg)
                else:
                    print(f"Warning: No handler for status '{status}'")
                
                self.process_queue.task_done()
                processed_count += 1

            # 2. Batch Log/Text Updates (The Performance Secret)
            self._flush_log_buffer()

            if self.agentic_stream_buffer:
                self._update_agentic_dropdown(self.agentic_stream_buffer)
                self.agentic_stream_buffer = ""

            if self.thought_stream_buffer:
                self._update_thought_dropdown(self.thought_stream_buffer)
                self.thought_stream_buffer = ""

            should_update = False
            norm_fmt = str(self.config.get("normal_generation_formatting", "inline")).lower()
            mode = self.state.get("streaming_mode", "Buffered")
            
            if self.text_buffer:
                if norm_fmt == "upon_end" or mode == "Mass Dump":
                    should_update = False # Handled upon session completion
                elif norm_fmt == "chunked" or mode == "Experimental Chunking":
                    if len(self.text_buffer) > 300 or (now - self.last_update_time) > 1.2:
                        should_update = True
                elif mode == "Real-time":
                    should_update = True
                else: # Default Buffered / Inline
                    if any(c in self.text_buffer for c in ['. ', '! ', '? ', '\n', '\r']) or \
                       len(self.text_buffer) > 80 or (now - self.last_update_time) > 0.3:
                        should_update = True
            
            if should_update:
                 self._update_ai_message(self.text_buffer)
                 self.text_buffer = ""
                 self.last_update_time = now

            # 3. Dynamic Scaling (Faster ticks when busy)
            has_pending_logs = len(self.log_update_buffer) > 0
            is_busy = self.state["running"] or (SYSTEM_MONITOR_LOADED and 
                                               getattr(self, 'stats_thread', None) and 
                                               self.stats_thread.is_alive())
            
            if is_busy:
                # Optimized Heartbeat: 35ms gives the UI breathing room while maintaining perceived speed
                interval = 35 if (processed_count >= self.log_update_limit or has_pending_logs) else 60
                ChatbotApp._schedule_queue_poll(self, interval)
            else:
                # Idle mode: slow down the clock to save energy
                ChatbotApp._schedule_queue_poll(self, 150)

        except Exception as e:
            err_tb = f"[APEX ERROR] Heartbeat failure: {e}\n{traceback.format_exc()}"
            print(err_tb, file=sys.stderr)
            self.process_queue.put({"status": "error_log_update", "content": err_tb})
            ChatbotApp._schedule_queue_poll(self, 500) # Safety backup

    def _set_progress(self, val):
        if self.timeline_bar is None or not self.timeline_bar.winfo_exists(): return
        if self.timeline_frame is None or not self.timeline_frame.winfo_viewable():
            if self.timeline_frame is not None:
                if self.chat_history is not None and self.chat_history.winfo_exists():
                    self.timeline_frame.pack(side=tk.TOP, fill="x", padx=10, pady=2, before=self.chat_history)
                else:
                    self.timeline_frame.pack(side=tk.TOP, fill="x", padx=10, pady=2)
        
        if self.timeline_bar is not None:
             self.timeline_bar['value'] = val
        if self.progress_label is not None:
             self.progress_label.config(text=f"TIMELINE: {val:.1f}%")
        
        if val >= 100 and self.progress_label is not None:
            self.progress_label.config(text="TIMELINE: ANALYSIS COMPLETE", fg="#ffffff")

    def _get_persona_label(self) -> str:
        """Returns active persona display name: 'Cecilia' for Level 7 or Cecilia mode, 'Serenity' otherwise."""
        lvl = getattr(self, "active_persona_level", 2)
        is_cecilia = (lvl >= 7) or getattr(self, "is_cecilia_active", False)
        return "Cecilia" if is_cecilia else "Serenity"

    def _get_message_persona_label(self, m: dict, file_path: Optional[str] = None) -> str:
        """Returns grounded persona label for a specific history message to prevent level overwrite."""
        if not isinstance(m, dict):
            return self._get_persona_label()

        # 1. Level priority: explicit turn level
        lvl = m.get("level")
        if lvl is not None:
            try:
                return "Cecilia" if int(lvl) >= 7 else "Serenity"
            except (ValueError, TypeError):
                pass

        # 2. File path context priority: inspect filename for level to prevent cross-level corruption
        target_path = file_path or getattr(self, "_active_session_history_path", None)
        if not target_path and hasattr(self, "history_state"):
            target_path = self.history_state.get("current_path")

        if target_path:
            fname = os.path.basename(target_path)
            m_match = re.search(r"_lvls?([0-9_]+)", fname, re.IGNORECASE)
            if m_match:
                try:
                    file_lvls = [int(x) for x in m_match.group(1).split("_") if x.isdigit()]
                    if file_lvls:
                        return "Cecilia" if any(l >= 7 for l in file_lvls) else "Serenity"
                except Exception:
                    pass

        # 3. Explicit message persona (validated)
        role = str(m.get("role", "")).lower()
        persona = str(m.get("persona", "")).strip().capitalize()
        if role == "cecilia":
            return "Cecilia"
        if persona in ("Cecilia", "Serenity"):
            return persona

        # 4. Fallback to active UI label
        return self._get_persona_label()

    def _log_cleaned_tags(self, raw_text: str, tag_clean_pattern: str, tool_block_clean: Optional[str] = None) -> List[str]:
        """Extracts all stripped tags/blocks and logs them to the diagnostic/error log (Backburner TODO)."""
        if not raw_text:
            return []
        found: List[str] = []
        if tool_block_clean:
            for m in re.finditer(tool_block_clean, raw_text):
                blk = m.group(0).strip().replace("\n", " ")[:80]
                if blk and blk not in found:
                    found.append(blk)
        for m in re.finditer(tag_clean_pattern, raw_text):
            t = m.group(0).strip()
            if t and t not in found:
                found.append(t)
        if found:
            msg = f"[CLEANED TAGS ({len(found)})]: {', '.join(found)}"
            pq = getattr(self, "process_queue", None)
            if pq:
                try:
                    pq.put({"status": "diag_log_update", "content": f"\n{msg}"})
                except Exception:
                    pass
        return found

    def _display_user_message(self, msg): 
        hist = self.chat_history
        if hist is None: return
        
        # Consolidate: Hide the separate prompt display
        if hasattr(self, "prompt_display") and self.prompt_display.winfo_exists():
            self.prompt_display.pack_forget()

        hist.config(state='normal')
        self._append_to_chat("\nPrompt: ", "user_lead")
        start_idx = hist.index(tk.END + "-1c")
        self._append_to_chat(f"{msg}\n", "user")
        end_idx = hist.index(tk.END + "-1c")
        self.state["response_start_idx"] = end_idx
        try:
            hist.mark_set("user_prompt_end", end_idx)
            hist.mark_gravity("user_prompt_end", tk.LEFT)
            hist.mark_set("response_start", end_idx)
            hist.mark_gravity("response_start", tk.LEFT)
        except Exception:
            pass
        hist.config(state='disabled')
        
        # Markdown Application (Prompt formatting disabled by default to preserve raw expressions like 3*3*5*5)
        render_mode = self.config.get("media_rendering", 2)
        if render_mode > 0 and self.config.get("format_prompts_markdown", False):
            self._apply_markdown(start_idx, end_idx, ("user",))
        
        if not bool(self.config.get("scroll_lock_enabled", False)):
            self._user_scrolled_up = False
            hist.see(tk.END)

    def _update_ai_message(self, chunk):
        hist = self.chat_history
        if not chunk or hist is None: return
        
        if self.state.get("current_think_block_id"):
            self._handle_thought_close()

        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)

        if not self.state.get("response_started", False):
            think = self.thinking_display
            if think and think.winfo_exists(): think.set_phase("generating")
            self.state["response_start_idx"] = hist.index(tk.END + "-1c")
            self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
            self.state["response_content_start_idx"] = hist.index(tk.END + "-1c")
            self.state["response_started"] = True
            if self.active_persona_level <= 3:
                self.set_avatar_state("explain_direct")
            elif self.active_persona_level in [4, 5]:
                self.set_avatar_state("explain_wise")

        if not self.state.get("current_visible_segment_start"):
            vis_idx = hist.index(tk.END + "-1c")
            floor_idx = self._get_chronological_floor()
            try:
                if hist.compare(vis_idx, "<", floor_idx):
                    vis_idx = floor_idx
            except Exception:
                pass
            self.state["current_visible_segment_start"] = vis_idx

        tag_name = f"chunk_{self.chunk_counter}"
        self.chunk_counter += 1

        hist.config(state='normal')
        hist.insert(tk.END, chunk, (tag_name, "ai"))
        hist.config(state='disabled')
        
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target="end-1c")
            
        bg = hist.cget("bg")
        fg = CHAT_FG_COLORS.get(self.active_persona_level, "#ffffff")
        
        # Initial visibility: Start with a slight offset from bg if fade is slow
        hist.tag_config(tag_name, foreground=bg)
        # Ensure fg is not exactly bg if we want it to be visible after fade
        if fg.lower() == bg.lower():
            fg = THEME["fg_color"] 
            
        self.root.after(10, lambda *args: self._animate_text_fade(tag_name, bg, fg, steps=8))

    def _replace_ai_message(self, text):
        self.text_buffer = ""
        hist = self.chat_history
        if hist is None: return
        if self.state.get("current_think_block_id"):
            self._handle_thought_close()
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)

        if not self.state.get("response_started", False):
            think = self.thinking_display
            if think and think.winfo_exists(): think.set_phase("generating")
            self.state["response_start_idx"] = hist.index(tk.END + "-1c")
            self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
            self.state["response_started"] = True
            self.state["response_content_start_idx"] = hist.index(tk.END + "-1c")

        floor_idx = self._get_chronological_floor()
        start_idx = (
            self.state.get("current_visible_segment_start")
            or self.state.get("response_content_start_idx")
            or self.state.get("response_start_idx")
            or floor_idx
        )
        try:
            if hist.compare(start_idx, "<", floor_idx):
                start_idx = floor_idx
        except Exception:
            start_idx = floor_idx
            
        hist.config(state='normal')
        if start_idx:
            hist.delete(start_idx, tk.END)
        self.state["current_visible_segment_start"] = hist.index(tk.END + "-1c")
        if text:
            clean_preview = re.sub(r'<\|channel>thought|<channel\|>|<start_of_turn>\w*|<end_of_turn>', '', text).strip()
            if clean_preview:
                hist.insert(tk.END, clean_preview, ("ai",))
        hist.config(state='disabled')
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target="end-1c")
    
    def _display_ai_message(self, msg="", is_streaming=True):
        if is_streaming:
            self.state["response_started"] = False
            think = self.thinking_display
            if think and think.winfo_exists(): think.start()
        else:
            self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
            self._append_to_chat(msg, "ai")

    def _append_to_chat(self, text, tag):
        hist = self.chat_history
        if hist is None: return
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        
        hist.config(state='normal')
        hist.insert(tk.END, text, (tag,))
        
        # Memory overhead reduction: Truncate chat history UI if it grows too massive (e.g. 5000 lines)
        if int(float(hist.index('end-1c'))) > 5000:
            hist.delete("1.0", "1000.0")
            saved_top = None
            
        hist.config(state='disabled')
        
        if tag in ["user", "system"] and not bool(self.config.get("scroll_lock_enabled", False)):
            hist.see("end-1c")
        else:
            self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target="end-1c")
        
        bg = hist.cget("bg")
        if tag == "user": fg = "#007acc"
        elif tag == "ai": fg = CHAT_FG_COLORS.get(self.active_persona_level, "#ffffff")
        else: fg = THEME["fg_color"]
        
        hist.tag_config(tag, foreground=fg)

    def _apply_markdown(self, start_idx, end_idx, base_tags=("ai",), is_thought=False):
        """
        Processes Markdown formatting via non-destructive tag overlay, splitting around any
        embedded `window_create` buttons and protected dropdown/thought ranges so Tcl `+ N chars`
        index arithmetic never shifts and dropdown/thought tags are preserved.
        """
        hist = self.chat_history
        if hist is None or not hist.winfo_exists(): return
        
        try:
            segments = []
            if hasattr(hist, "dump"):
                try:
                    win_entries = hist.dump(start_idx, end_idx, window=True)
                except Exception:
                    win_entries = []
                if win_entries:
                    curr_s = hist.index(start_idx)
                    final_e = hist.index(end_idx)
                    for item in win_entries:
                        if len(item) >= 3 and item[0] == "window":
                            w_idx = hist.index(item[2])
                            if hist.compare(curr_s, "<", w_idx):
                                segments.append((curr_s, w_idx))
                            curr_s = hist.index(f"{w_idx} + 1 chars")
                    if hist.compare(curr_s, "<", final_e):
                        segments.append((curr_s, final_e))
            if not segments:
                segments = [(hist.index(start_idx), hist.index(end_idx))]

            if not is_thought:
                protected_spans = []
                try:
                    all_tags = hist.tag_names()
                except Exception:
                    all_tags = ()
                for pt in all_tags:
                    pts = str(pt)
                    if pts == "md_thought" or pts.startswith(("think_block_", "tc_block_", "sa_block_", "agentic_block_")):
                        try:
                            rngs = hist.tag_ranges(pt)
                        except Exception:
                            rngs = ()
                        for i in range(0, len(rngs) - 1, 2):
                            protected_spans.append((hist.index(rngs[i]), hist.index(rngs[i + 1])))
                if protected_spans:
                    filtered_segments = []
                    for s_a, s_b in segments:
                        sub_parts = [(s_a, s_b)]
                        for p_a, p_b in protected_spans:
                            next_parts = []
                            for cur_a, cur_b in sub_parts:
                                if hist.compare(p_b, "<=", cur_a) or hist.compare(p_a, ">=", cur_b):
                                    next_parts.append((cur_a, cur_b))
                                else:
                                    if hist.compare(cur_a, "<", p_a):
                                        next_parts.append((cur_a, p_a))
                                    if hist.compare(p_b, "<", cur_b):
                                        next_parts.append((p_b, cur_b))
                            sub_parts = next_parts
                        filtered_segments.extend(sub_parts)
                    segments = filtered_segments

            hist.config(state='normal')

            for seg_start, seg_end in reversed(segments):
                raw_text = hist.get(seg_start, seg_end)
                if not raw_text:
                    continue
                tag_ranges, replacements = MarkdownEngine.get_overlay_intervals(raw_text, base_tags=base_tags, is_thought=is_thought)
                if not tag_ranges and not replacements:
                    continue

                if replacements:
                    replacements.sort(key=lambda x: x[0], reverse=True)
                    for r_start, r_end, r_text, r_tag in replacements:
                        sub_start = f"{seg_start} + {r_start} chars"
                        sub_end = f"{seg_start} + {r_end} chars"
                        try:
                            existing_tags = tuple(t for t in hist.tag_names(sub_start) if not str(t).startswith("md_"))
                        except Exception:
                            existing_tags = ()
                        merged_tags = tuple(dict.fromkeys(existing_tags + tuple(base_tags) + (r_tag,)))
                        hist.delete(sub_start, sub_end)
                        hist.insert(sub_start, r_text, merged_tags)
                        diff = len(r_text) - (r_end - r_start)
                        new_tags = []
                        for ts, te, tag in tag_ranges:
                            if ts >= r_end:
                                new_tags.append((ts + diff, te + diff, tag))
                            elif te <= r_start:
                                new_tags.append((ts, te, tag))
                            elif ts <= r_start and te >= r_end:
                                new_tags.append((ts, te + diff, tag))
                            elif ts < r_start < te:
                                new_tags.append((ts, r_start, tag))
                            elif ts < r_end < te:
                                new_tags.append((r_start + len(r_text), te + diff, tag))
                        tag_ranges = new_tags

                for t_start, t_end, t_tag in tag_ranges:
                    pos_start = f"{seg_start} + {t_start} chars"
                    pos_end = f"{seg_start} + {t_end} chars"
                    hist.tag_add(t_tag, pos_start, pos_end)
                
            hist.config(state='disabled')
        except Exception as e:
            print(f"[UI SAFETY] Markdown render error: {e}")


    @staticmethod
    def _validate_external_http_url(url: str) -> None:
        """Validate that an external HTTP(S) URL resolves only to public IP addresses (SSRF guard)."""
        parsed = urllib.parse.urlparse(str(url or "").strip())
        scheme = (parsed.scheme or "").lower()
        if scheme not in ("http", "https"):
            raise ValueError(f"Unsupported URL scheme: {scheme or 'none'}")
        host = (parsed.hostname or "").strip().strip("[]")
        if not host:
            raise ValueError("URL missing hostname")
        low_host = host.lower()
        if low_host in ("localhost", "localhost.localdomain") or low_host.endswith((".local", ".internal")):
            raise PermissionError(f"[SSRF BLOCKED] Local hostname blocked: {host}")

        def _check_ip_obj(addr) -> None:
            if (
                addr.is_private
                or addr.is_loopback
                or addr.is_link_local
                or addr.is_multicast
                or addr.is_reserved
                or addr.is_unspecified
            ):
                raise PermissionError(f"[SSRF BLOCKED] Non-public IP address blocked: {addr}")

        try:
            _check_ip_obj(ipaddress.ip_address(host))
            return
        except ValueError:
            pass

        port = parsed.port or (443 if scheme == "https" else 80)
        for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
            ip_str = info[4][0].split("%")[0]
            _check_ip_obj(ipaddress.ip_address(ip_str))

    def _open_safe_url(self, url: str) -> None:
        """Open a user-clicked http(s) URL only when online and non-SSRF."""
        u = str(url or "").strip()
        if u.lower().startswith(("http://", "https://")):
            if is_offline_mode() or bool(self.config.get("offline_mode", False)):
                print(f"[OFFLINE MODE] Blocked opening external URL: {u}")
                return
            try:
                self._validate_external_http_url(u)
            except Exception as err:
                print(f"[SECURITY] Blocked unsafe URL open '{u}': {err}")
                return
            webbrowser.open(u)

    def _safe_fetch_http_bytes(self, url: str, timeout: int = 10, max_bytes: int = 20 * 1024 * 1024) -> bytes:
        """Fetch external HTTP(S) bytes only when online, validating SSRF across redirects and capping size."""
        if is_offline_mode() or bool(self.config.get("offline_mode", False)):
            raise PermissionError(f"[OFFLINE MODE] Blocked external media fetch for: {url}")
        import requests
        headers = {"User-Agent": "SerenityPC/4.0 RichMediaFetcher"}
        current_url = url
        for _ in range(4):
            self._validate_external_http_url(current_url)
            resp = requests.get(current_url, headers=headers, timeout=timeout, stream=True, allow_redirects=False)
            status = getattr(resp, "status_code", 200)
            if isinstance(status, int) and status in (301, 302, 303, 307, 308):
                loc = (getattr(resp, "headers", {}) or {}).get("Location")
                if not loc:
                    raise ValueError("Redirect missing Location header")
                current_url = urllib.parse.urljoin(current_url, loc)
                continue
            resp.raise_for_status()
            hdrs = getattr(resp, "headers", {}) or {}
            c_len = hdrs.get("Content-Length") if hasattr(hdrs, "get") else None
            if isinstance(c_len, (str, int)) and str(c_len).isdigit() and int(c_len) > max_bytes:
                raise ValueError(f"Media exceeds size limit ({c_len} > {max_bytes} bytes)")
            buf = bytearray()
            streamed_valid = False
            if hasattr(resp, "iter_content"):
                for chunk in resp.iter_content(65536):
                    if not isinstance(chunk, (bytes, bytearray)):
                        break
                    streamed_valid = True
                    buf.extend(chunk)
                    if len(buf) > max_bytes:
                        raise ValueError(f"Media stream exceeded {max_bytes} bytes limit")
            if streamed_valid:
                return bytes(buf)
            raw_content = getattr(resp, "content", b"")
            if isinstance(raw_content, (bytes, bytearray)):
                if len(raw_content) > max_bytes:
                    raise ValueError(f"Media exceeded {max_bytes} bytes limit")
                return bytes(raw_content)
            raise ValueError("Empty or invalid HTTP media response")
        raise ValueError("Too many HTTP redirects")

    def _post_process_media(self, start_idx=None):
        """Scans the last message for URLs and media paths using native search."""
        hist = self.chat_history
        if hist is None: return
        
        render_mode = self.config.get("media_rendering", 2)
        # MISSION: Only scan the NEW content. Never scan the entire history.
        if start_idx is None:
            start_idx = self.state.get("response_start_idx", "1.0")
        
        # Regex for Web URLs and local absolute paths (Windows)
        url_pattern = r'(https?://[^\s<>"]+|[a-zA-Z]:\\[^\s<>"]+\.(?:png|jpg|jpeg|gif|webp|mp4|avi|mkv|mov))'
        
        hist.config(state='normal')
        search_idx = start_idx
        while True:
            self.root.update_idletasks()
            # Native Tcl search
            match_start = hist.search(url_pattern, search_idx, stopindex=tk.END, regexp=True)
            if not match_start: break
            
            # Advance search_idx IMMEDIATELY to prevent infinite loop traps
            search_idx = f"{match_start} + 1c"
            
            # Extract a generous tail for Python-side validation
            tail = hist.get(match_start, f"{match_start} + 1000 chars")
            m = re.search(url_pattern, tail)
            if not m:
                continue
            
            url = m.group(0).strip(".,!?;:")
            match_end = hist.index(f"{match_start} + {len(url)} chars")
            
            # Check if it's media (images or videos)
            is_media = any(url.lower().endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".avi", ".mkv", ".mov"])
            is_external_http = url.lower().startswith(("http://", "https://"))
            
            if is_media and render_mode > 0:
                if render_mode == 1 and not is_external_http: # Inline allowed only for local media; external URLs stay click-to-load
                    # 1. Prepare Placeholder
                    if not self.placeholder_img:
                        p_pil = Image.new("RGB", (300, 180), color="#1a1a1a")
                        self.placeholder_img = ImageTk.PhotoImage(p_pil)
                    
                    # 2. Delete the raw URL text and insert the placeholder
                    hist.delete(match_start, match_end)
                    img_name = hist.image_create(match_start, image=self.placeholder_img, padx=10, pady=10)
                    
                    # 3. Insert a small clickable link reference below it
                    self.link_counter += 1
                    link_tag = f"link_media_{self.link_counter}"
                    hist.insert(match_start, f"\n[Media: {os.path.basename(url)}]\n", (link_tag,))
                    hist.tag_config(link_tag, foreground="#00ccff", underline=True)
                    hist.tag_bind(link_tag, "<Button-1>", lambda e, u=url: self._spawn_media_popup(u))
                    
                    # 4. Spawn the population thread (local path only)
                    threading.Thread(target=self._fetch_and_populate_media, args=(url, img_name), daemon=True).start()
                
                else: # Click-to-load Popup (Default render_mode == 2, and always enforced for external HTTP(S) URLs)
                    self.link_counter += 1
                    tag = f"link_popup_{self.link_counter}"
                    hist.delete(match_start, match_end)
                    hist.insert(match_start, f" [View Media: {os.path.basename(url)}] ", (tag,))
                    hist.tag_config(tag, foreground="#ffcc00", underline=True, font=self.fonts["ui_button"])
                    hist.tag_bind(tag, "<Button-1>", lambda e, u=url: self._spawn_media_popup(u))
            else:
                # Standard Text Link
                self.link_counter += 1
                tag = f"link_text_{self.link_counter}"
                hist.tag_add(tag, match_start, match_end)
                hist.tag_config(tag, foreground="#00ccff", underline=True)
                hist.tag_bind(tag, "<Button-1>", lambda e, u=url: self._open_safe_url(u))
        
        hist.config(state='disabled')

    def _fetch_and_populate_media(self, url, img_widget_name):
        """Background thread to fetch media and update the PhotoImage reference."""
        try:
            pil_img = None
            if url.lower().startswith(("http://", "https://")):
                raw_bytes = self._safe_fetch_http_bytes(url, timeout=10)
                pil_img = Image.open(io.BytesIO(raw_bytes))
            else:
                # Local Path
                if any(url.lower().endswith(ext) for ext in [".mp4", ".avi", ".mkv", ".mov"]) and cv2:
                    # Video Frame Extraction
                    cap = cv2.VideoCapture(url)
                    ret, frame = cap.read()
                    if ret:
                        pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                    cap.release()
                elif os.path.exists(url):
                    pil_img = Image.open(url)
            
            if pil_img:
                # Resize for chat UI (Max width 450, max height 600)
                pil_img.thumbnail((450, 600))
                photo = ImageTk.PhotoImage(pil_img)
                
                # Keep reference to prevent garbage collection
                self.media_cache[img_widget_name] = photo
                
                # Update UI (Must be on main thread)
                def update():
                    if self.chat_history:
                        try:
                            self.chat_history.image_configure(img_widget_name, image=photo)
                        except: pass
                self.root.after(0, update)
                
        except Exception as e:
            print(f" > [MEDIA ERROR] Failed to populate {url}: {e}")

    def _spawn_media_popup(self, url):
        """Opens the media in a dedicated, borderless-style Toplevel window."""
        popup = tk.Toplevel(self.root)
        popup.title(f"Media Viewer - {os.path.basename(url)}")
        popup.configure(bg="#0a0a0a")
        
        # Basic Viewer Logic
        loading = tk.Label(popup, text="Loading...", fg="white", bg="#0a0a0a", font=self.fonts["large"])
        loading.pack(padx=50, pady=50)
        
        def load():
            try:
                if url.lower().startswith(("http://", "https://")):
                    raw_bytes = self._safe_fetch_http_bytes(url, timeout=10)
                    pil_img = Image.open(io.BytesIO(raw_bytes))
                else:
                    if any(url.lower().endswith(ext) for ext in [".mp4", ".avi", ".mkv", ".mov"]) and cv2:
                        cap = cv2.VideoCapture(url); ret, frame = cap.read()
                        pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)) if ret else None; cap.release()
                    else: pil_img = Image.open(url)
                
                if pil_img:
                    # Scale to fit screen but keep aspect ratio
                    screen_w = self.root.winfo_screenwidth() * 0.8
                    screen_h = self.root.winfo_screenheight() * 0.8
                    pil_img.thumbnail((screen_w, screen_h))
                    
                    photo = ImageTk.PhotoImage(pil_img)
                    self.media_cache[f"popup_{id(popup)}"] = photo # Keep ref
                    
                    def show():
                        loading.destroy()
                        lbl = tk.Label(popup, image=photo, bg="#0a0a0a")
                        lbl.pack()
                        # Add a "Click to Close" behavior
                        lbl.bind("<Button-1>", lambda e: popup.destroy())
                    self.root.after(0, show)
            except Exception as e:
                err_msg = str(e)
                self.root.after(0, lambda m=err_msg: loading.config(text=f"Error: {m}") if loading.winfo_exists() else None)
        
        threading.Thread(target=load, daemon=True).start()


    def _update_status_label_text(self, full_text, tooltip_text=None):
        """Updates the system status label with compact end-truncation or marquee scrolling (if enabled)."""
        lbl = self.system_status_label
        if lbl is None or not lbl.winfo_exists():
            return
        self._last_status_text = full_text
        tip_val = tooltip_text if tooltip_text is not None else full_text
        if hasattr(lbl, '_serenity_tooltip') and lbl._serenity_tooltip is not None:
            lbl._serenity_tooltip.update_text(tip_val)
            lbl._serenity_tooltip.app = self
        else:
            ToolTip(lbl, tip_val, app=self)

        # Cancel active marquee job
        if getattr(self, '_status_marquee_job', None) is not None:
            try: self.root.after_cancel(self._status_marquee_job)
            except Exception: pass
            self._status_marquee_job = None

        # Reduce filler and compact title to necessary text only
        cleaned = full_text.strip()
        if cleaned.startswith("System: "):
            cleaned = cleaned[8:].strip()
        if "Subagent: " in cleaned:
            pre, _, post = cleaned.partition("Subagent: ")
            cleaned = f"Subagent: {post.strip()}"
        elif "Loaded: " in cleaned:
            pre, _, post = cleaned.partition("Loaded: ")
            cleaned = f"Loaded: {os.path.basename(post.strip())}"
        elif "Selected: " in cleaned:
            pre, _, post = cleaned.partition("Selected: ")
            cleaned = f"Selected: {os.path.basename(post.strip())}"
        elif "Loading " in cleaned and ("gguf" in cleaned.lower() or os.sep in cleaned or "/" in cleaned):
            pre, _, post = cleaned.partition("Loading ")
            cleaned = f"Loading: {os.path.basename(post.strip())}"

        # Adaptive limit based on label width or DPI
        scale_ratio = getattr(self, "scale_factor", 1.0)
        if scale_ratio <= 0.1:
            scale_ratio = 1.0
        lbl_w = lbl.winfo_width()
        if lbl_w > 50:
            char_w = max(6, int(7.5 * scale_ratio))
            limit = max(22, lbl_w // char_w)
        else:
            limit = max(26, int(32 * scale_ratio))

        marquee_on = self.config.get("marquee_text_enabled", False) if hasattr(self, 'config') and self.config else False
        if marquee_on and len(cleaned) > limit:
            padded = cleaned + "   •   "
            def _tick(idx=0):
                if lbl is None or not lbl.winfo_exists():
                    return
                disp = (padded * 2)[idx:idx + limit]
                lbl.config(text=disp)
                next_idx = (idx + 1) % len(padded)
                self._status_marquee_job = self.root.after(220, lambda: _tick(next_idx))
            _tick(0)
        else:
            if len(cleaned) > limit:
                compact = cleaned[:limit - 3] + "..."
            else:
                compact = cleaned
            lbl.config(text=compact)

    def _log_and_display(self, msg): 
        print(f"System: {msg}") 
        lbl = self.system_status_label
        if lbl is not None and lbl.winfo_exists():
            self._update_status_label_text(f"System: {msg}")
            status_timer = self._status_timer
            if status_timer is not None:
                self.root.after_cancel(status_timer)
                self._status_timer = None
            self._status_timer = self.root.after(5000, lambda *args: self._revert_status_label())
        if hasattr(self, 'thinking_display') and self.thinking_display and self.thinking_display.winfo_exists():
            self.thinking_display.update_status(f"System: {msg}")

    @staticmethod
    def _supports_native_tool_declarations(model_obj: Any) -> bool:
        """Returns True when active GGUF model uses a Jinja chat_template that natively renders `tools`."""
        if model_obj is None or getattr(model_obj, "chat_handler", None) is not None:
            return False
        meta = getattr(model_obj, "metadata", None)
        if not isinstance(meta, dict):
            return False
        tpl = meta.get("tokenizer.chat_template", "")
        if not isinstance(tpl, str) or not tpl:
            return False
        chat_fmt = getattr(model_obj, "chat_format", None)
        handlers = getattr(model_obj, "_chat_handlers", None)
        if chat_fmt is not None and isinstance(handlers, dict) and chat_fmt not in handlers:
            return False
        return bool(re.search(r'\{%-?\s*if\b[^%]*\btools\b', tpl))

    @staticmethod
    def _accumulate_delta_tool_calls(acc: Dict[int, Dict[str, Any]], tc_deltas: Any) -> None:
        """Accumulate OpenAI-style streaming delta.tool_calls chunks by index."""
        if not isinstance(tc_deltas, (list, tuple)):
            return
        for pos, item in enumerate(tc_deltas):
            if not isinstance(item, dict):
                continue
            try:
                idx = int(item.get("index", pos))
            except (TypeError, ValueError):
                idx = pos
            entry = acc.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            if item.get("id"):
                entry["id"] = str(item["id"])
            fn = item.get("function")
            if isinstance(fn, dict):
                if fn.get("name"):
                    entry["function"]["name"] += str(fn["name"])
                arg_chunk = fn.get("arguments")
                if arg_chunk is not None:
                    if isinstance(arg_chunk, dict):
                        cur = entry["function"]["arguments"]
                        if isinstance(cur, dict):
                            cur.update(arg_chunk)
                        else:
                            entry["function"]["arguments"] = dict(arg_chunk)
                    else:
                        cur = entry["function"]["arguments"]
                        prefix = json.dumps(cur, ensure_ascii=False) if isinstance(cur, dict) else str(cur or "")
                        entry["function"]["arguments"] = prefix + str(arg_chunk)

    @staticmethod
    def _finalize_structured_tool_calls(acc: Dict[int, Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
        """Convert accumulated delta.tool_calls map into validated (name, args_dict) pairs."""
        results: List[Tuple[str, Dict[str, Any]]] = []
        for idx in sorted(acc.keys()):
            fn = acc[idx].get("function") or {}
            name = str(fn.get("name") or "").strip()
            if not name:
                continue
            raw_args = fn.get("arguments")
            if isinstance(raw_args, dict):
                parsed_args = dict(raw_args)
            elif isinstance(raw_args, str):
                s = raw_args.strip()
                if not s:
                    parsed_args = {}
                else:
                    try:
                        loaded = json.loads(s)
                        parsed_args = loaded if isinstance(loaded, dict) else {}
                    except Exception:
                        parsed_args = {}
            else:
                parsed_args = {}
            results.append((name, parsed_args))
        return results

    @staticmethod
    def _build_native_tool_call_msg(
        executed_records: List[Dict[str, Any]],
        step_thought: str = "",
        model_obj: Any = None,
    ) -> Dict[str, Any]:
        """Serialize assistant tool_calls history matching the active GGUF Jinja template's arguments expectation."""
        meta = getattr(model_obj, "metadata", None) if model_obj is not None else None
        tpl = str(meta.get("tokenizer.chat_template", "")) if isinstance(meta, dict) else ""
        wants_json_str = ("arguments is string" in tpl and "arguments is mapping" not in tpl)
        tool_calls_list = []
        for r in executed_records:
            raw_args = r["args"] if isinstance(r.get("args"), dict) else {}
            serialized_args = json.dumps(raw_args, ensure_ascii=False) if wants_json_str else raw_args
            tool_calls_list.append({
                "id": r["call_id"],
                "type": "function",
                "function": {"name": r["call_name"], "arguments": serialized_args},
            })
        msg: Dict[str, Any] = {
            "role": "assistant",
            "content": "",
            "tool_calls": tool_calls_list,
        }
        if step_thought:
            msg["reasoning_content"] = step_thought
        return msg

    @staticmethod
    def _restore_orchestrator_after_batch(self_app, batch_level, batch_tier):
        """Re-anchor orchestrator after a deferred subagent batch even when model tier matches."""
        if getattr(self_app, "current_model_tier", None) != batch_tier and hasattr(self_app, "model_swap_synchronous"):
            self_app.model_swap_synchronous(target_level=batch_level, target_tier=batch_tier)
        if getattr(self_app, "active_persona_level", None) != batch_level:
            self_app.active_persona_level = batch_level

    @staticmethod
    def _get_tool_calling_mode(model_obj: Any, model_path: str = "") -> str:
        """Return single source-of-truth tool calling mode: 'native_jinja', 'gemma_manual', or 'ptc_fallback'."""
        if ChatbotApp._supports_native_tool_declarations(model_obj):
            return "native_jinja"
        if "gemma" in str(model_path or "").lower():
            return "gemma_manual"
        return "ptc_fallback"

    @staticmethod
    def _supports_native_tool_messages(model_obj: Any) -> bool:
        """Returns True when active GGUF model has a native Jinja chat_template supporting tool_calls + role:tool."""
        if model_obj is None or getattr(model_obj, "chat_handler", None) is not None:
            return False
        meta = getattr(model_obj, "metadata", None)
        if not isinstance(meta, dict):
            return False
        tpl = meta.get("tokenizer.chat_template", "")
        if not isinstance(tpl, str) or "tool_calls" not in tpl:
            return False
        chat_fmt = getattr(model_obj, "chat_format", None)
        handlers = getattr(model_obj, "_chat_handlers", None)
        if chat_fmt is not None and isinstance(handlers, dict) and chat_fmt not in handlers:
            return False
        return any(k in tpl for k in ("tool_response", "role == 'tool'", 'role == "tool"', "!= 'tool'", '!= "tool"'))

    def _tool_call_format_hint(self) -> str:
        """Returns concise model-aligned tool-call syntax reminder for anti-hesitation nudges."""
        model_obj = getattr(self, "model", None)
        tpl = str(((getattr(model_obj, "metadata", None) or {}) if isinstance(getattr(model_obj, "metadata", None), dict) else {}).get("tokenizer.chat_template", ""))
        if "<tool_call>" in tpl and "<function=" in tpl:
            return "use <tool_call><function=NAME><parameter=ARG>VALUE</parameter></function></tool_call>"
        mp = str(getattr(self, "model_path", "") or "").lower()
        if "format_function_declaration" in tpl or "<|tool_call>" in tpl or "gemma" in mp:
            return 'use <|tool_call>call:NAME{arg:<|"|>value<|"|>}<tool_call|>'
        return 'use Python function call syntax e.g. read_file(path="...")'

    @staticmethod
    def _thought_planned_tool_call(think_text: str) -> bool:
        """Returns True when internal reasoning explicitly planned to invoke a tool before stopping with empty output."""
        if not think_text:
            return False
        tail = think_text.strip()[-800:]
        return bool(re.search(
            r'(?i)(?:\b(?:call|invoke|run|execute|use)\s+[`\'"]?(?:read_file|read_file_range|list_directory|write_file|patch_file|organize_files|web_search|run_terminal_command|delegate_subtask|send_peer_message|send_peer_mail|check_serenity_mailbox|pair_serenity_peer|get_system_stats|research_knowledge_search|arxiv_eccc_fetch|lean4_verify|mcsp_circuit_sandbox)\b|'
            r'\b(?:make|emit|initiate|execute)\s+(?:the\s+|these\s+)?tool\s+calls?\b)',
            tail,
        ))

    def _detect_any_tool_calls(self, candidate: str) -> bool:
        """Detects tool calls across PTC, aliases, XML, JSON, and Gemma/legacy tags (mock-safe)."""
        if not candidate:
            return False
        tr = getattr(self, "tool_registry", None)
        if tr is not None and hasattr(tr, "parse_tool_calls"):
            try:
                parsed = tr.parse_tool_calls(candidate)
                if isinstance(parsed, (list, tuple)):
                    return bool(parsed)
            except Exception:
                pass
        return bool(GemmaToolRegistry.parse_tool_calls_static(candidate))

    @staticmethod
    def _is_tool_hesitation(text: str, user_query: Optional[str] = None, mid_chain: bool = False) -> bool:
        """
        Detects when a model hesitates instead of calling/chaining tools:
        1. Explicitly narrates initiating/executing tool calls without actually emitting them (including at the tail of longer replies).
        2. Asks unnecessary permission to continue inspecting/searching ('Would you like me to read...', 'Shall I check...').
        3. Announces an imminent read/inspect/search action and stops without invoking a tool.
        """
        if not text:
            return False
        # Strip reasoning channels first so internal thoughts never trigger false hesitation
        s = ChatbotApp._strip_thoughts_for_tool_check(text).strip()
        if not s or len(s) > 2500:
            return False

        # Tail slice (last 3 non-empty lines / 420 chars) catches multi-paragraph answers that end with "Executing reads now."
        non_empty_lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
        tail_lines = "\n".join(non_empty_lines[-3:]) if non_empty_lines else s
        tail = tail_lines[-420:]

        # 0. Explicit tool-call narration with zero tool calls emitted (always hesitation regardless of user_query wording)
        explicit_narration_pat = (
            r'(?i)(?:\b(?:initiating|executing|making|invoking|running|issuing|starting|triggering|performing)\s+'
            r'(?:these\s+|the\s+|my\s+)?(?:tool\s+calls?|calls?|reads?|file\s+reads?|inspections?|lookups?|checks?|patches?)\s*(?:now)?[.:\u2026]*\s*$|'
            r'\b(?:i\s+am\s+|i\'m\s+)?(?:initiating|making|invoking|executing)\s+(?:these\s+|the\s+)?tool\s+calls?\b|'
            r'\bproceeding\s+with\s+(?:the\s+)?(?:file\s+|directory\s+)?(?:inspection|reads?|checks?|lookup|patch(?:es)?)\s*[:.]?\s*$|'
            r'\bcalling\s+[`\'"]?(?:read_file|read_file_range|list_directory|write_file|patch_file|organize_files|web_search|run_terminal_command|delegate_subtask)\b)'
        )
        if re.search(explicit_narration_pat, tail) or (len(s) <= 1800 and re.search(r'(?i)\b(?:i\s+am\s+|i\'m\s+)?initiating\s+(?:these\s+|the\s+)?tool\s+calls?\s+now\b', s)):
            return True

        if user_query is not None and not mid_chain:
            # On Turn 0, gate softer permission/announcement cues on an actionable prompt
            uq = str(user_query).strip()
            has_action_cue = bool(re.search(
                r'(?i)(?:[A-Za-z]:[\\/]|[\w.-]+\.(?:py|txt|md|json|yaml|yml|toml|js|ts|html|css|log|bat|sh|gguf)\b|'
                r'\b(?:search|look\s*up|find|read|inspect|check|list|folder|directory|files?|write|create|patch|edit|fix|modify|update|debug|move|copy|rename|run|execute|terminal|stats|vram|cpu|rgb|mailbox|peer|image|gif|video|diagram|subagent|delegate|ledger|courier|tool)\b)',
                uq,
            ))
            if not has_action_cue:
                return False

        # 1. Mid-task permission asking / stalling instead of chaining
        if len(s) <= 1200:
            perm_pat = (
                r'(?i)(?:\b(?:would you like me to|shall i|should i|do you want me to|want me to|may i)\s+'
                r'(?:read|open|inspect|check|list|search|look\s*up|examine|scan|fetch|continue|proceed|run|patch|edit)\b|'
                r'\b(?:which (?:file|one|folder|directory) would you like|let me know if you(?:\'d like| want) me to\s+(?:read|check|inspect|search|open|continue|patch|proceed))|'
                r'\b(?:standing by|awaiting (?:your )?(?:command|instructions?)|ready for your command)\b)'
            )
            if re.search(perm_pat, tail if len(s) > 480 else s):
                return True

        # 2. Incomplete action announcement (short reply or tail line announcing a lookup/read/patch without invoking a tool)
        announce_pat = (
            r'(?i)^\s*(?:(?:okay|alright|sure|certainly|got it|understood)[,!.\s]+)?'
            r'(?:let\s+me|let\'s|i\s+will|i\'ll|i\s+am\s+going\s+to|i\'m\s+going\s+to|going\s+to|now\s+i\s+will|next,?\s+i(?:\'ll|\s+will))\s+'
            r'(?:now\s+|first\s+|next\s+|start\s+by\s+|go\s+ahead\s+and\s+)?'
            r'(?:read|reading|check|checking|inspect|inspecting|list|listing|open|opening|search|searching|look\s+up|scan|examine|fetch|query|verify|run|patch|patching|call|calling)\b'
        )
        if len(s) <= 360 and re.search(announce_pat, s) and (s.endswith((":", "...", ".")) or len(non_empty_lines) <= 4):
            return True
        last_line = non_empty_lines[-1] if non_empty_lines else ""
        if len(last_line) <= 200 and re.search(announce_pat, last_line):
            return True
        return False

    @staticmethod
    def _split_step_thought_and_visible(raw_text: str, protocol: str = "generic") -> Tuple[str, str]:
        """Splits pre-closer reasoning (<channel|>, </think>, </thought>) from visible output/tool calls."""
        if not raw_text:
            return "", ""
        thought_blocks: List[str] = []
        rem = raw_text
        # 1. Peel one or more pre-opened thought channels scoped to the active model protocol
        if protocol == "gemma4":
            _pre_close = re.compile(r'(?i)<channel\|>|<\/channel\|?>|<\|channel\|?>\s*(?:final|text|assistant)')
            _pre_open = re.compile(r'(?i)<\|channel>thought|<channel\|thought>|<\|channel\|?>\s*(?:thought|analysis|reasoning)')
            paired = r'(?is)<\|channel>thought(.*?)<channel\|>'
        elif protocol == "think_xml":
            _pre_close = re.compile(r'(?i)<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>')
            _pre_open = re.compile(r'(?i)<(?:think|thought|\|think\||\|thought\|)>|\[THOUGHT\]')
            paired = r'(?is)<(?:think|thought|\|think\|)>(.*?)</(?:think|thought|\|think\|)>|\[THOUGHT\](.*?)\[/THOUGHT\]'
        elif protocol == "inkling":
            _pre_close = re.compile(r'(?i)(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|<\/\|think\|>|<\/think>')
            _pre_open = re.compile(r'(?i)<\|?think\|?>|<\|content_thinking\|>')
            paired = r'(?is)<(?:think|\|think\|)>(.*?)</(?:think|\|think\|)>|(?:<\|message_model\|>)?<\|content_thinking\|>(.*?)(?:(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|<channel\|>)'
        else:
            _pre_close = re.compile(r'(?i)<channel\|>|<\/think>|<\/thought>|<\/\|think\|>|(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>')
            _pre_open = re.compile(r'(?i)<(?:think|thought|\|think\|)>|\[THOUGHT\]|<\|channel>thought|<\|content_thinking\|>')
            paired = (
                r'(?is)<(?:think|thought|\|think\|)>(.*?)</(?:think|thought|\|think\|)>'
                r'|\[THOUGHT\](.*?)\[/THOUGHT\]'
                r'|<\|channel>thought(.*?)<channel\|>'
                r'|(?:<\|message_model\|>)?<\|content_thinking\|>(.*?)(?:(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|<channel\|>)'
            )
        while True:
            _cm = _pre_close.search(rem)
            if not _cm or _pre_open.search(rem[:_cm.start()]):
                break
            pre = re.sub(r'(?i)^(?:\s*<\|channel>thought|\s*(?:<\|message_model\|>)?<\|content_thinking\|>|\s*<(?:think|thought|\|think\|)>|\s*thought\b)\s*', '', rem[:_cm.start()]).strip()
            if pre:
                thought_blocks.append(pre)
            rem = rem[_cm.end():].strip()
        # 2. Explicit paired blocks
        paired_found = False
        for m in re.finditer(paired, rem):
            paired_found = True
            chunk = next((g for g in m.groups() if g is not None), "")
            if chunk.strip():
                thought_blocks.append(chunk.strip())
        if paired_found:
            rem = re.sub(paired, "", rem).strip()
        if thought_blocks or paired_found:
            return "\n".join(thought_blocks), rem
        # Harmony / ATEM thought channels (leading <|message|> or to=self before to=commentary/user/<tool>)
        if protocol in ("harmony_atem", "generic") and (
            raw_text.lstrip().lower().startswith(("<|message|>", "to=self", "<|start|>assistant to=self"))
            or re.search(r'(?i)(?:<\|start\|>assistant\s+)?to=self(?:<\|message\|>)?', raw_text)
        ):
            h_headers = list(re.finditer(
                r'(?i)(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>|<\|start\|>assistant\s+to=(?!self\b)[\w.-]+',
                raw_text,
            ))
            cut_pos = -1
            for hm in h_headers:
                if not re.search(r'(?i)\bto=self\b', raw_text[hm.end():]):
                    cut_pos = hm.end()
                    break
            if cut_pos != -1:
                pre = re.sub(
                    r'(?i)^(?:\s*(?:<\|start\|>assistant\s+to=self(?:<\|message\|>)?|to=self<\|message\|>|<\|message\|>))+|<\|eom\|>',
                    '',
                    raw_text[:hm.start()],
                ).strip()
                post = raw_text[cut_pos:].strip()
                return pre, post
            pre_only = re.sub(
                r'(?i)^(?:\s*(?:<\|start\|>assistant\s+to=self(?:<\|message\|>)?|to=self<\|message\|>|<\|message\|>))+|<\|eom\|>',
                '',
                raw_text,
            ).strip()
            return pre_only, ""
        return "", raw_text.strip()

    _looks_like_tool_hesitation = _is_tool_hesitation

    @staticmethod
    def _strip_thoughts_for_tool_check(text: str) -> str:
        """Strips closed or unclosed thought channels so internal reasoning never leaks into hesitation or tool checks."""
        _, vis = ChatbotApp._split_step_thought_and_visible(text)
        return vis

    def _run_tool_loop(
        self,
        full_resp,
        prompt_str,
        params,
        depth=0,
        system_prompt_override=None,
        tool_cache=None,
        original_query=None,
        collect_evidence=None,
        nested_cyc_tag=None,
        hesitation_retries=0,
        cache_hit_streak=0,
        structured_tool_calls=None,
    ):
        """
        Iterative tool-execution loop (supporting PTC Python, aliases, XML, JSON, and Gemma-4 native tags),
        with reset-on-delegation and an exact-tuple stall circuit breaker.
        """
        if tool_cache is None:
            tool_cache = {}
        # Rule #2: fresh compact receipt buffer for this turn; attached to the
        # persisted assistant message at commit time (see _finalize/commit).
        self._turn_tool_trace = []
        loop_state: Dict[str, Any] = {
            "total_tool_steps": 0,
            "last_call_sig": None,
            "same_call_streak": 0,
            "stall_nudged": False,
        }
        while True:
            status, payload = ChatbotApp._run_tool_loop_step(
                self,
                full_resp,
                prompt_str,
                params,
                depth=depth,
                system_prompt_override=system_prompt_override,
                tool_cache=tool_cache,
                original_query=original_query,
                collect_evidence=collect_evidence,
                nested_cyc_tag=nested_cyc_tag,
                hesitation_retries=hesitation_retries,
                cache_hit_streak=cache_hit_streak,
                structured_tool_calls=structured_tool_calls,
                _loop_state=loop_state,
            )
            if status == "DONE":
                return payload
            (
                full_resp,
                prompt_str,
                params,
                depth,
                hesitation_retries,
                cache_hit_streak,
                structured_tool_calls,
            ) = payload

    def _run_tool_loop_step(
        self,
        full_resp,
        prompt_str,
        params,
        depth=0,
        system_prompt_override=None,
        tool_cache=None,
        original_query=None,
        collect_evidence=None,
        nested_cyc_tag=None,
        hesitation_retries=0,
        cache_hit_streak=0,
        structured_tool_calls=None,
        _loop_state=None,
    ):
        if _loop_state is None:
            _loop_state = {"total_tool_steps": 0, "last_call_sig": None, "same_call_streak": 0, "stall_nudged": False}
        if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
            return "DONE", full_resp
        cfg = getattr(self, "config", {})
        if not isinstance(cfg, dict):
            cfg = {}
        if tool_cache is None:
            tool_cache = {}
        max_tool_depth = int(cfg.get("max_tool_recursion_depth", 420000))
        if depth >= max_tool_depth:
            return "DONE", f"{full_resp}\n\n[SYSTEM]: Tool recursion safety bound ({max_tool_depth}) reached. Returning current output."

        if tool_cache is None:
            tool_cache = {}

        # Validation guard: tools requiring parameters must have arguments
        req_arg_tools = {
            "send_peer_message": ("peer_id", "message"),
            "send_peer_mail": ("peer_id", "body"),
            "web_search": ("query",),
            "read_file": ("path",),
            "read_file_range": ("path",),
            "write_file": ("path", "content"),
            "patch_file": ("path", "target", "replacement"),
            "organize_files": ("action", "source_path"),
            "control_serenitydev": ("action",),
            "delegate_to_serenitydev": ("prompt",),
            "run_terminal_command": ("command",),
            "generate_image": ("prompt",),
            "generate_video": ("prompt",),
            "research_knowledge_search": ("query",),
            "arxiv_eccc_fetch": ("query",),
            "lean4_verify": ("lean_code",),
            "mcsp_circuit_sandbox": ("expr",),
        }

        allowed_tool_names: Optional[set] = None
        if hasattr(self, "tool_registry") and callable(getattr(self.tool_registry, "get_definitions", None)):
            try:
                _orch_lvl_raw = getattr(self, "orchestrator_persona_level", None)
                if isinstance(_orch_lvl_raw, int) and not isinstance(_orch_lvl_raw, bool) and _orch_lvl_raw > 0:
                    _eff_lvl = _orch_lvl_raw
                else:
                    _act_lvl_raw = getattr(self, "active_persona_level", 3)
                    _eff_lvl = int(_act_lvl_raw) if isinstance(_act_lvl_raw, (int, str)) and not isinstance(_act_lvl_raw, bool) else 3
            except (TypeError, ValueError):
                _eff_lvl = 3
            try:
                _defs = self.tool_registry.get_definitions(level=_eff_lvl, user_query=original_query)
                if isinstance(_defs, list):
                    allowed_tool_names = {
                        str(d.get("function", {}).get("name", ""))
                        for d in _defs
                        if isinstance(d, dict) and d.get("function", {}).get("name")
                    }
            except Exception:
                allowed_tool_names = None

        blocked_calls: List[Tuple[str, Dict[str, Any]]] = []
        _known_tool_names = set(req_arg_tools.keys()) | {
            t.get("function", {}).get("name", "") for t in GemmaToolRegistry.DEFAULT_TOOLS if isinstance(t, dict)
        }
        _reg_obj = getattr(getattr(self, "tool_registry", None), "registry", None)
        if _reg_obj is not None and hasattr(_reg_obj, "list_keys"):
            try:
                _known_tool_names |= set(_reg_obj.list_keys())
            except Exception:
                pass

        def _has_req_args(c_name: str, c_args: Any) -> bool:
            if c_name in req_arg_tools:
                req_keys = req_arg_tools[c_name]
                if not isinstance(c_args, dict) or not any(k in c_args for k in req_keys):
                    return False
            return True

        def _is_l5_unres() -> bool:
            if bool(cfg.get("operation_security_unrestriction", False)):
                return True
            try:
                return int(cfg.get("max_subagent_access_tier", 2) or 2) >= 5
            except (TypeError, ValueError):
                return False

        def _is_valid_call(c_name: Optional[str], c_args: Any) -> bool:
            if not c_name:
                return False
            if allowed_tool_names is not None and c_name not in allowed_tool_names and not _is_l5_unres():
                print(f"[SECURITY] Blocking tool '{c_name}' not permitted at persona Lvl {_eff_lvl}.")
                if c_name in _known_tool_names and _has_req_args(c_name, c_args):
                    blocked_calls.append((c_name, dict(c_args) if isinstance(c_args, dict) else {}))
                return False
            return _has_req_args(c_name, c_args)

        channel_proto = ChatbotApp._get_model_channel_protocol(getattr(self, "model", None), getattr(self, "model_path", ""))
        step_thought, parse_target = ChatbotApp._split_step_thought_and_visible(full_resp, protocol=channel_proto)
        if not parse_target:
            parse_target = full_resp

        valid_calls: List[Tuple[str, Dict[str, Any]]] = []

        if structured_tool_calls:
            for c_name, c_args in structured_tool_calls:
                norm_name = GemmaToolRegistry.TOOL_ALIAS_MAP.get(str(c_name).lower(), str(c_name))
                if _is_valid_call(norm_name, c_args):
                    valid_calls.append((norm_name, dict(c_args) if isinstance(c_args, dict) else {}))

        # 0. Modular multi-format tool parser (supporting PTC, Nemotron, MiniCPM, Spark, Olmo, Mistral, JSON)
        if not valid_calls and not blocked_calls and hasattr(self, "tool_registry") and hasattr(self.tool_registry, "parse_tool_calls"):
            try:
                parsed_tools = self.tool_registry.parse_tool_calls(parse_target)
                if isinstance(parsed_tools, (list, tuple)):
                    for c_name, c_args in parsed_tools:
                        if _is_valid_call(c_name, c_args):
                            valid_calls.append((c_name, dict(c_args) if isinstance(c_args, dict) else {}))
                        else:
                            print(f"[TOOL] Suppressing false-positive invocation of '{c_name}' with missing required args {c_args}.")
            except Exception:
                pass

        if not valid_calls and not blocked_calls:
            static_cands = GemmaToolRegistry.parse_tool_calls_static(parse_target)
            for c_name, c_args in static_cands:
                if _is_valid_call(c_name, c_args):
                    valid_calls.append((c_name, dict(c_args) if isinstance(c_args, dict) else {}))
                else:
                    print(f"[TOOL] Suppressing false-positive invocation of '{c_name}' with missing required args {c_args}.")
                    continue

        if (not valid_calls and not (blocked_calls and allowed_tool_names)) or (getattr(self, "stop_process", None) and self.stop_process.is_set() is True):
            return "DONE", full_resp

        if step_thought and depth > 0:
            _prev_st = getattr(self, "_last_step_thought_sig", "")
            _cur_st = step_thought.strip()[:300]
            if _cur_st != _prev_st:
                self._last_step_thought_sig = _cur_st
                try:
                    self.process_queue.put({"status": "thought_log_update", "content": f"\n[Tool Chain Step {depth} Thought]\n{step_thought}\n"})
                except Exception:
                    pass
        if getattr(self, "budget_tracker", None) is not None:
            try:
                _est_step = max(1, (len(str(full_resp or "")) + len(str(step_thought or ""))) // 4)
                self.budget_tracker.add_step_tokens(_est_step, estimated=True)
            except Exception:
                pass

        READ_ONLY_CACHEABLE = {"list_directory", "read_file", "read_file_range", "web_search", "get_system_stats"}
        executed_records: List[Dict[str, Any]] = []

        # --- Budget: Session Cap enforcement (EnvM port, soft halt) ---
        try:
            from System.budget_limits import load_limits as _load_budget_limits
            _sess_cap = int(_load_budget_limits(cfg).get("max_session_tokens", 5000000))
            _tracker = getattr(self, "budget_tracker", None)
            if _tracker is not None and _tracker.session_tokens >= _sess_cap and not _is_l5_unres():
                self.process_queue.put({
                    "status": "log_update",
                    "content": (
                        f"\n[BUDGET] Session token cap reached "
                        f"({_tracker.session_tokens:,} >= {_sess_cap:,}). "
                        f"Tool loop halted; synthesizing from gathered context. "
                        f"Raise 'Session Cap' in Settings > Agents & Deep Cook to continue tokenmaxxing.\n"
                    ),
                })
                return "DONE", full_resp
        except Exception:
            pass

        try:
            _sub_calls = sum(1 for c_name, _ in valid_calls if c_name == "delegate_subtask")
            _defer_batch = _sub_calls >= 2 and cfg.get("delegation_model_mode", "lvl6_7_model") == "per_subagent_model"
            _batch_orch_level = getattr(self, "active_persona_level", 6)
            _batch_orch_tier = getattr(self, "current_model_tier", "transcendent")
            if _defer_batch:
                self._defer_subagent_orch_restore = True
            try:
                for idx, (call_name, args) in enumerate(valid_calls):
                    if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
                        return "DONE", full_resp
                    if _defer_batch and call_name != "delegate_subtask":
                        self._defer_subagent_orch_restore = False
                        if getattr(self, "current_model_tier", None) != _batch_orch_tier and hasattr(self, "model_swap_synchronous"):
                            self.model_swap_synchronous(target_level=_batch_orch_level, target_tier=_batch_orch_tier)

                    call_id = f"tc_{depth}_{idx}_{int(time.time() * 1000) % 1000000}"
                    self.process_queue.put({"status": "thinking_status", "content": f"Executing tool: {call_name}..."})
                    self.process_queue.put({"status": "tool_log_update", "content": f"\n[{time.strftime('%H:%M:%S')}] Executing: {call_name}\nArgs: {args}"})
                    self.process_queue.put({
                        "status": "tool_call_start",
                        "call_id": call_id,
                        "call_name": call_name,
                        "args": args,
                        "nested_cyc_tag": nested_cyc_tag,
                    })

                    cache_key = (call_name, json.dumps(args, sort_keys=True, default=str))
                    cached = False
                    if tool_cache is not None and call_name in READ_ONLY_CACHEABLE and cache_key in tool_cache:
                        cached = True
                        observation = (
                            "[CACHED — ALREADY FETCHED EARLIER. Do NOT call this again with the same arguments; "
                            "chain to unread files/next tools or synthesize the complete answer if all data is gathered.]\n"
                            + tool_cache[cache_key]
                        )
                        ok = True
                        dur_ms = 0.0
                    else:
                        t_tool = time.time()
                        try:
                            observation = self.tool_registry.execute(call_name, args)
                        except Exception as e:
                            observation = f"Notice: Tool '{call_name}' execution encountered an issue ({str(e)}). Proceeding with baseline knowledge."
                            self.process_queue.put({"status": "log_update", "content": f"\n[TOOL FALLBACK] {call_name}: {str(e)}\n"})
                        dur_ms = (time.time() - t_tool) * 1000.0
                        obs_str = str(observation)
                        ok = not (obs_str.startswith("Notice:") or obs_str.startswith("[SECURITY RESTRICTION]") or obs_str.startswith("[USER DENIED]"))
                        if tool_cache is not None and call_name in READ_ONLY_CACHEABLE and ok:
                            tool_cache[cache_key] = obs_str
                        if collect_evidence is not None:
                            collect_evidence.append({
                                "tool": call_name,
                                "args": dict(args),
                                "result": obs_str[:4000],
                                "ok": ok,
                            })

                    obs_str = str(observation)
                    _reg_inner = getattr(getattr(self, "tool_registry", None), "registry", None)
                    _is_known_tool = bool(
                        _reg_inner is not None
                        and hasattr(_reg_inner, "has")
                        and isinstance(getattr(_reg_inner, "_handlers", None), dict)
                        and _reg_inner.has(call_name)
                    )
                    unrecognized_tool = (
                        (not cached)
                        and (not ok)
                        and (not _is_known_tool)
                        and obs_str.startswith(f"Notice: Tool '{call_name}' is not recognized in the registry.")
                    )
                    self.process_queue.put({
                        "status": "tool_call_done",
                        "call_id": call_id,
                        "call_name": call_name,
                        "args": args,
                        "result": obs_str,
                        "ok": ok,
                        "cached": cached,
                        "duration_ms": round(dur_ms, 1),
                    })
                    self.process_queue.put({"status": "tool_log_update", "content": f"Result:\n{obs_str[:1200]}"})
                    executed_records.append({
                        "call_id": call_id,
                        "call_name": call_name,
                        "args": args,
                        "observation": obs_str,
                        "ok": ok,
                        "cached": cached,
                        "unrecognized_tool": unrecognized_tool,
                    })
                    # Optional DMN trace bucket: buffer SUCCESSFUL tool calls only
                    # (exceptions/timeouts/Notice-restricted results never enter here).
                    if ok:
                        try:
                            _trace_buf = getattr(self, "_dmn_turn_tool_records", None)
                            if _trace_buf is None:
                                _trace_buf = []
                                self._dmn_turn_tool_records = _trace_buf
                            _trace_buf.append({
                                "kind": "tool_call",
                                "tool": call_name,
                                "args": args if isinstance(args, dict) else {},
                                "result_preview": obs_str[:2000],
                                "ok": True,
                                "cached": bool(cached),
                                "source": "main_agent_loop",
                            })
                        except Exception:
                            pass
            finally:
                if _defer_batch:
                    self._defer_subagent_orch_restore = False
                    if getattr(self, "current_model_tier", None) != _batch_orch_tier and hasattr(self, "model_swap_synchronous"):
                        self.model_swap_synchronous(target_level=_batch_orch_level, target_tier=_batch_orch_tier)

            if blocked_calls and allowed_tool_names:
                _avail_str = ", ".join(sorted(allowed_tool_names))
                for _b_idx, (_b_name, _b_args) in enumerate(blocked_calls):
                    _b_id = f"tc_{depth}_blk_{_b_idx}_{int(time.time() * 1000) % 1000000}"
                    _b_hint = " Use `read_file_range` instead." if (_b_name == "read_file" and "read_file_range" in allowed_tool_names) else ""
                    _b_obs = f"Notice: Tool '{_b_name}' is disabled or not permitted here.{_b_hint} Available tools: {_avail_str}."
                    self.process_queue.put({"status": "tool_log_update", "content": f"\n[BLOCKED TOOL] {_b_name}: {_b_obs}"})
                    executed_records.append({
                        "call_id": _b_id,
                        "call_name": _b_name,
                        "args": _b_args,
                        "observation": _b_obs,
                        "ok": False,
                        "cached": False,
                        "unrecognized_tool": False,
                    })

            # Rule #2: compact execution receipts for history persistence.
            # Full raw observations stay ephemeral; only digests persist.
            _rt_trace = getattr(self, "_turn_tool_trace", None)
            if _rt_trace is None:
                _rt_trace = []
                self._turn_tool_trace = _rt_trace
            for _rec in executed_records:
                if _rec.get("cached"):
                    continue  # served from cache — not executed this turn
                _rt_trace.append(make_entry(
                    name=_rec.get("call_name", "tool"),
                    args=_rec.get("args") or {},
                    ok=bool(_rec.get("ok", False)),
                    exit_code=None,
                    ms=int(_rec.get("duration_ms") or 0),
                    digest=make_digest(_rec.get("observation"), bool(_rec.get("ok", False))),
                ))

            clean_resp = parse_target

            if (
                executed_records
                and all(r.get("unrecognized_tool", False) for r in executed_records)
                and len(clean_resp.strip()) > 50
            ):
                print("[TOOL] Unrecognized tool notice received and substantial output exists; preserving original output.")
                return "DONE", full_resp

            _loop_state["total_tool_steps"] = int(_loop_state.get("total_tool_steps", 0)) + len(executed_records)
            _delegated_ok = any(r.get("call_name") == "delegate_subtask" and r.get("ok") for r in executed_records)
            _next_depth = 0 if _delegated_ok else (depth + 1)

            _stall_nudge_msg = ""
            import hashlib as _hashlib
            for _rec in executed_records:
                try:
                    _args_bytes = json.dumps(_rec.get("args") or {}, sort_keys=True, default=str).encode("utf-8", errors="replace")
                except Exception:
                    _args_bytes = repr(_rec.get("args")).encode("utf-8", errors="replace")
                _sig = (_rec.get("call_name", ""), _hashlib.sha256(_args_bytes).hexdigest()[:12], bool(_rec.get("ok")))
                if _sig == _loop_state.get("last_call_sig"):
                    _loop_state["same_call_streak"] = int(_loop_state.get("same_call_streak", 0)) + 1
                else:
                    _loop_state["last_call_sig"] = _sig
                    _loop_state["same_call_streak"] = 1
                    _loop_state["stall_nudged"] = False
            if int(_loop_state.get("same_call_streak", 0)) >= 5:
                return "DONE", f"{full_resp}\n\n[STALL BREAKER]: Identical tool call repeated 5x; halting tool loop and returning current output."
            if int(_loop_state.get("same_call_streak", 0)) >= 3 and not _loop_state.get("stall_nudged"):
                _loop_state["stall_nudged"] = True
                _stall_nudge_msg = (
                    "\n[STALL BREAKER] Identical tool call repeated 3x; "
                    "change arguments, inspect a different path, or synthesize final answer."
                )

            max_obs_chars = max(12000, int((getattr(self, "config", {}) or {}).get("tool_output_token_cap", 3072) or 3072) * 4)
            from System.autonomy_core import truncate_tool_output as _truncate_obs
            def _cap_obs(txt: str) -> str:
                return _truncate_obs(txt, token_cap=max_obs_chars // 4)
            mp = getattr(self, "model_path", "")
            is_gemma = isinstance(mp, str) and ("gemma" in mp.lower())
            active_lvl = getattr(self, "active_persona_level", 2)
            if not isinstance(active_lvl, int):
                active_lvl = 2

            all_cached = bool(executed_records) and all(r.get('cached') for r in executed_records)
            next_cache_streak = (cache_hit_streak + 1) if all_cached else 0
            if next_cache_streak >= 3:
                _res_str = "\n\n".join(r["observation"] for r in executed_records)
                if isinstance(prompt_str, list):
                    _stop_p = list(prompt_str) + [{"role": "user", "content": f"[{_res_str}]\n\nDo NOT emit any tool calls. Deliver your complete final answer directly."}]
                else:
                    _stop_p = [{"role": "system", "content": system_prompt_override or PERSONA_PROMPTS.get(active_lvl, "You are Serenity.")}, {"role": "user", "content": f"{_res_str}\n\nDo NOT emit any tool calls. Deliver your complete final answer directly."}]
                _stop_params = {k: v for k, v in (params or {}).items() if k not in ("tools", "tool_choice")}
                _use_cs_stream = (not system_prompt_override and nested_cyc_tag is None and "stream_callback" in inspect.signature(self._run_blocking_inference).parameters)
                if _use_cs_stream:
                    _cs_think = bool(
                        bool((_stop_params.get("chat_template_kwargs") or {}).get("enable_thinking", True))
                        and ChatbotApp._prompt_ends_with_preopened_thought(
                            getattr(self, "model", None),
                            _stop_p,
                            _stop_params.get("chat_template_kwargs"),
                            getattr(self, "model_path", ""),
                        )
                    )
                    _cs_demux = _ChatStreamDemux(
                        self.process_queue,
                        start_in_thought=_cs_think,
                        protocol=channel_proto,
                        thinking_enabled=bool((_stop_params.get("chat_template_kwargs") or {}).get("enable_thinking", True)),
                    )
                    _cs_out = self._run_blocking_inference(_stop_p, _stop_params, stream_callback=_cs_demux.feed)
                    _cs_demux.finish()
                    return "DONE", (_cs_out or _res_str)
                return "DONE", (self._run_blocking_inference(_stop_p, _stop_params) or _res_str)
            use_native_tool_msgs = ChatbotApp._supports_native_tool_messages(getattr(self, "model", None))
            use_native_tool_decls = ChatbotApp._supports_native_tool_declarations(getattr(self, "model", None))
            loop_params = dict(params or {})
            if use_native_tool_decls and not loop_params.get("tools") and hasattr(self, "tool_registry") and hasattr(self.tool_registry, "get_definitions"):
                try:
                    _loop_tools = self.tool_registry.get_definitions(active_lvl, user_query=original_query)
                    if _loop_tools:
                        loop_params["tools"] = _loop_tools
                except Exception:
                    pass

            if use_native_tool_msgs:
                if isinstance(prompt_str, list):
                    base_msgs = list(prompt_str)
                else:
                    if system_prompt_override:
                        sys_native = system_prompt_override
                    else:
                        sys_native = PERSONA_PROMPTS.get(active_lvl, "You are Serenity.")
                        if not loop_params.get("tools"):
                            if is_gemma and hasattr(self, "tool_registry") and hasattr(self.tool_registry, "get_gemma_declarations"):
                                sys_native = f"{sys_native}\n{self.tool_registry.get_gemma_declarations(active_lvl)}".strip()
                            elif hasattr(self, "tool_registry") and hasattr(self.tool_registry, "get_python_stubs"):
                                sys_native = f"{sys_native}\n[PROGRAMMATIC TOOL CALLING]:\n{self.tool_registry.get_python_stubs(active_lvl)}".strip()
                    p_str = str(prompt_str or "")
                    ctx_body = p_str if len(p_str) <= 3500 else (p_str[:1500] + "\n...\n" + p_str[-1500:])
                    orig_hdr = f"Original User Request:\n{original_query}\n\n" if original_query else ""
                    base_msgs = [
                        {"role": "system", "content": sys_native},
                        {"role": "user", "content": f"{orig_hdr}{ctx_body}".strip()},
                    ]

                _tpl_str = str(((getattr(getattr(self, "model", None), "metadata", None) or {}) if isinstance(getattr(getattr(self, "model", None), "metadata", None), dict) else {}).get("tokenizer.chat_template", ""))
                _is_gemma4_native = (channel_proto == "gemma4") or ("<|tool_response>" in _tpl_str and "prev_message_type" in _tpl_str)
                assistant_tc_msg = ChatbotApp._build_native_tool_call_msg(
                    executed_records,
                    step_thought=step_thought,
                    model_obj=getattr(self, "model", None),
                )
                if _is_gemma4_native:
                    # Gemma-4's Jinja template inserts <turn|>\n instead of <|tool_response> if assistant.content is non-empty
                    assistant_tc_msg["content"] = ""
                else:
                    _inline_pre = re.sub(
                        r'(?is)<(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?|tools|functions)[\s\S]*?(?:</(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?|tools|functions)>|$)'
                        r'|\[TOOL_CALLS\][\s\S]*?(?=\n\n|$)'
                        r'|<\|tool_call>[\s\S]*?(?:<tool_call\|>|$)'
                        r'|<ctrl42>call:[\s\S]*?(?:</ctrl42>|<ctrl42>|$)'
                        r'|(?m:^)\s*call:[a-zA-Z_][\w_]*\s*\{[\s\S]*?(?:<tool_call\|>|\}|$)'
                        r'|<function=[\w_]+>[\s\S]*?(?:</function>|$)'
                        r'|:[a-zA-Z_][a-zA-Z0-9_]*:\s*\{[\s\S]*?(?:\}|$)'
                        r'|<\|tool_call>|<tool_call\|>|<\|tool_response>|<tool_response\|>'
                        r'|<think>[\s\S]*?(?:</think>|$)|</think>|<channel\|>'
                        r'|<\|start\|>assistant\s+to=[\w.-]+(?:<\|message\|>)?|<\|eom\|>|<\|eot\|>',
                        '',
                        parse_target or "",
                    ).strip()
                    assistant_tc_msg["content"] = _inline_pre

                tool_resp_msgs = [
                    {
                        "role": "tool",
                        "tool_call_id": r["call_id"],
                        "name": r["call_name"],
                        "content": _cap_obs(r["observation"]),
                    }
                    for r in executed_records
                ]
                new_prompt = base_msgs + [assistant_tc_msg] + tool_resp_msgs
            else:
                if len(executed_records) == 1:
                    rec0 = executed_records[0]
                    executed_summary = f"Executed tool `{rec0['call_name']}` with args: {json.dumps(rec0['args'], ensure_ascii=False, default=str)}"
                    results_block = f"Tool Results ({rec0['call_name']}):\n{_cap_obs(rec0['observation'])}"
                else:
                    executed_summary = "Executed tools: " + ", ".join(
                        f"`{r['call_name']}`({json.dumps(r['args'], ensure_ascii=False, default=str)})"
                        for r in executed_records
                    )
                    results_block = "\n\n".join(
                        f"[TOOL RESULT {i+1}: {r['call_name']} {json.dumps(r['args'], ensure_ascii=False, default=str)}]\n{_cap_obs(r['observation'])}"
                        for i, r in enumerate(executed_records)
                    )

                chain_directive = (
                    "Evaluate these tool results: if more steps or verification are needed, emit the next tool call immediately; "
                    "otherwise deliver the complete, grounded final response directly."
                )

                if isinstance(prompt_str, list):
                    new_prompt = list(prompt_str) + [
                        {"role": "assistant", "content": executed_summary},
                        {"role": "user", "content": f"[{results_block}]\n\nRule: Do not repeat already-cached tool calls. {chain_directive}"},
                    ]
                else:
                    if system_prompt_override:
                        sys_for_loop = system_prompt_override
                    else:
                        sys_for_loop = (
                            f"{PERSONA_PROMPTS.get(active_lvl, 'You are Serenity.')}\n"
                            "[TOOL EXECUTION]: Evaluate the tool outputs below. Call another tool if more evidence or verification is needed; "
                            "otherwise deliver the complete, grounded answer directly."
                        )
                        if is_gemma and hasattr(self, "tool_registry") and hasattr(self.tool_registry, "get_gemma_declarations"):
                            sys_for_loop = f"{sys_for_loop}\n{self.tool_registry.get_gemma_declarations(active_lvl)}".strip()
                        elif hasattr(self, "tool_registry") and hasattr(self.tool_registry, "get_python_stubs"):
                            sys_for_loop = f"{sys_for_loop}\n[PROGRAMMATIC TOOL CALLING]:\n{self.tool_registry.get_python_stubs(active_lvl)}".strip()

                    p_str = str(prompt_str or "")
                    ctx_body = p_str if len(p_str) <= 3500 else (p_str[:1500] + "\n...\n" + p_str[-1500:])
                    orig_hdr = f"Original User Request:\n{original_query}\n\n" if original_query else ""
                    new_prompt = [
                        {"role": "system", "content": sys_for_loop},
                        {
                            "role": "user",
                            "content": (
                                f"{orig_hdr}Step Context:\n{ctx_body}\n\n{results_block}\n\n"
                                f"Rule: Do not repeat already-cached tool calls. {chain_directive}"
                            ),
                        },
                    ]

            if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
                return "DONE", full_resp
            if _stall_nudge_msg:
                if isinstance(new_prompt, list):
                    new_prompt = list(new_prompt) + [{"role": "user", "content": _stall_nudge_msg.strip()}]
                elif isinstance(new_prompt, str):
                    new_prompt = f"{new_prompt}{_stall_nudge_msg}"
            self.process_queue.put({"status": "thinking_status", "content": f"Chaining / evaluating tool results (step {depth + 1})..."})

            use_live_ui_stream = (not system_prompt_override and nested_cyc_tag is None)
            ui_demux = None
            if use_live_ui_stream:
                try:
                    if "stream_callback" in inspect.signature(self._run_blocking_inference).parameters:
                        _loop_think_on = bool(((params or {}).get("chat_template_kwargs") or {}).get("enable_thinking", True))
                        _q4_think = bool(
                            _loop_think_on
                            and ChatbotApp._prompt_ends_with_preopened_thought(
                                getattr(self, "model", None),
                                new_prompt,
                                loop_params.get("chat_template_kwargs"),
                                getattr(self, "model_path", ""),
                            )
                        )
                        ui_demux = _ChatStreamDemux(
                            self.process_queue,
                            start_in_thought=_q4_think,
                            protocol=channel_proto,
                            thinking_enabled=_loop_think_on,
                        )
                except Exception:
                    ui_demux = None

            infer_sig_params = inspect.signature(self._run_blocking_inference).parameters
            next_structured_calls: List[Tuple[str, Dict[str, Any]]] = []
            infer_kw: Dict[str, Any] = {}
            if "out_tool_calls" in infer_sig_params:
                infer_kw["out_tool_calls"] = next_structured_calls
            if ui_demux is not None:
                new_text = self._run_blocking_inference(new_prompt, loop_params, stream_callback=ui_demux.feed, **infer_kw)
                ui_demux.finish()
            else:
                new_text = self._run_blocking_inference(new_prompt, loop_params, **infer_kw)

            if not next_structured_calls and (not new_text or len(new_text.strip()) < 5) and not ChatbotApp._detect_any_tool_calls(self, new_text):
                new_text = results_block if not use_native_tool_msgs else "\n\n".join(r["observation"] for r in executed_records)

            # Mid-chain Anti-Hesitation Gate: if model emitted no next tool call yet stalled/asked permission
            has_hard_block = any(
                r["observation"].startswith(("[USER DENIED]", "[SECURITY RESTRICTION]"))
                for r in executed_records
            )
            if (
                not has_hard_block
                and not next_structured_calls
                and hesitation_retries < int((getattr(self, "config", {}) or {}).get("max_tool_hesitation_nudges", 2) or 0)
                and not ChatbotApp._detect_any_tool_calls(self, new_text)
            ):
                post_t, visible_new = ChatbotApp._split_step_thought_and_visible(new_text, protocol=channel_proto)
                if ChatbotApp._is_tool_hesitation(visible_new, mid_chain=True):
                    if ui_demux is not None and ui_demux.streamed_visible:
                        self.process_queue.put({"status": "streaming_replace", "content": ""})
                    if post_t:
                        try:
                            self.process_queue.put({"status": "thought_log_update", "content": f"\n[Tool Hesitation Recovery Thought]\n{post_t}\n"})
                        except Exception:
                            pass
                    self.process_queue.put({"status": "thinking_status", "content": "Continuing tool chain without hesitation..."})
                    fmt_hint = ChatbotApp._tool_call_format_hint(self)
                    hesitation_prompt = list(new_prompt) + [
                        {"role": "assistant", "content": visible_new or new_text},
                        {
                            "role": "user",
                            "content": (
                                "[SYSTEM CONTINUATION]: Do NOT stop to announce actions or ask permission. "
                                f"Invoke the next required tool(s) immediately now using exact full verbatim paths ({fmt_hint}), "
                                "or if all required evidence is already gathered above, provide the complete final answer now."
                            ),
                        },
                    ]
                    hes_structured_calls: List[Tuple[str, Dict[str, Any]]] = []
                    hes_kw: Dict[str, Any] = {"out_tool_calls": hes_structured_calls} if "out_tool_calls" in infer_sig_params else {}
                    if use_live_ui_stream and "stream_callback" in infer_sig_params:
                        _hes_think_on = bool((loop_params.get("chat_template_kwargs") or {}).get("enable_thinking", True))
                        _hes_think = bool(
                            _hes_think_on
                            and ChatbotApp._prompt_ends_with_preopened_thought(
                                getattr(self, "model", None),
                                hesitation_prompt,
                                loop_params.get("chat_template_kwargs"),
                                getattr(self, "model_path", ""),
                            )
                        )
                        hes_demux = _ChatStreamDemux(
                            self.process_queue,
                            start_in_thought=_hes_think,
                            protocol=channel_proto,
                            thinking_enabled=_hes_think_on,
                        )
                        recovered_text = self._run_blocking_inference(hesitation_prompt, loop_params, stream_callback=hes_demux.feed, **hes_kw)
                        hes_demux.finish()
                    else:
                        recovered_text = self._run_blocking_inference(hesitation_prompt, loop_params, **hes_kw)
                    if hes_structured_calls or (recovered_text and len(recovered_text.strip()) >= 5):
                        new_text = recovered_text
                        new_prompt = hesitation_prompt
                        hesitation_retries += 1
                        if hes_structured_calls:
                            next_structured_calls = hes_structured_calls

            return "NEXT", (
                new_text,
                new_prompt,
                loop_params,
                _next_depth,
                hesitation_retries,
                next_cache_streak,
                next_structured_calls or None,
            )

        except Exception as e:
            last_obs = executed_records[-1]["observation"] if executed_records else str(e)
            last_name = executed_records[-1]["call_name"] if executed_records else "tool"
            fallback_msg = f"I retrieved tool context for `{last_name}`, but encountered a formatting issue ({str(e)}). Here is the tool output:\n\n{last_obs}"
            return "DONE", fallback_msg
      
    def _detect_repetition(self, text, mode=None):
        """
        Detects repetitive generation loops according to the configured mode:
        - 'off': Loop detection disabled (never interrupts).
        - 'lazy': Relaxed detection for coding and repeated tool calling (ignores code blocks/tool syntax, high repetition threshold).
        - 'hyper': Aggressive detection with tight substring matching and stall phrase checks.
        """
        if not text:
            return False
            
        if mode is None:
            mode = self.config.get("repeat_detection_mode", "lazy").lower()
        else:
            mode = str(mode).lower()

        if mode == "off":
            return False

        if mode == "hyper":
            recent = text[-400:]
            n = len(recent)
            
            stall_phrases = ["re-read", "reread", "look again", "let me look", "actually the prompt", "wait, the input"]
            stall_count = sum(recent.lower().count(phrase) for phrase in stall_phrases)
            if stall_count >= 3:
                return True

            min_len = 35
            max_repeats = 3
            if n < min_len * max_repeats:
                return False
            
            seen = set()
            for i in range(n - min_len + 1):
                sub = recent[i:i+min_len]
                if sub in seen:
                    continue
                seen.add(sub)
                if not any(c.isalnum() for c in sub):
                    continue
                if recent.count(sub) >= max_repeats:
                    return True
            return False

        # Default / "lazy" mode:
        # 1. Slice tail and filter out code blocks / tool calls so repetitive code / tool queries don't trigger false positives
        tail = text[-2400:]
        cleaned = _REP_CODE_BLOCK_RE.sub(' [CODE_BLOCK] ', tail)
        cleaned = _REP_XML_TOOL_RE.sub(' [TOOL_CALL] ', cleaned)
        cleaned = _REP_BRACKET_TOOL_RE.sub(' [TOOL_CALL] ', cleaned)
        cleaned = _REP_CALL_TOOL_RE.sub(' [TOOL_CALL] ', cleaned)
        cleaned = _REP_FN_TOOL_RE.sub(' [TOOL_CALL] ', cleaned)


        recent = cleaned[-800:]
        n = len(recent)

        # Check for consecutive repeating identical lines (e.g. spamming the exact same sentence 5+ times)
        lines = [line.strip() for line in recent.split('\n') if len(line.strip()) >= 15]
        if len(lines) >= 5:
            consecutive_count = 1
            for j in range(1, len(lines)):
                if lines[j] == lines[j - 1] and lines[j] not in ["[CODE_BLOCK]", "[TOOL_CALL]"]:
                    consecutive_count += 1
                    if consecutive_count >= 5:
                        return True
                else:
                    consecutive_count = 1

        min_len = 80
        max_repeats = 4
        if n < min_len * max_repeats:
            return False

        seen = set()
        for i in range(n - min_len + 1):
            sub = recent[i:i+min_len]
            if sub in seen:
                continue
            seen.add(sub)
            if not any(c.isalnum() for c in sub):
                continue
            if recent.count(sub) >= max_repeats:
                return True
        return False

    def _clean_latex_artifacts(self, text):
        """Pass-through hygiene: MarkdownEngine handles LaTeX and Math natively during markdown rendering, while cleaning stray literal '/n' tokens."""
        if not text:
            return ""
        return re.sub(r'(?<=\s)/n(?=\s|$)|^/n(?=\s)', '\n', str(text))

    @staticmethod
    def _clean_deep_cook_step_text(raw_text: str) -> str:
        """Strips only XML/channel control tags while preserving 100% of a Deep Cook step's prose and math."""
        if not raw_text:
            return ""
        cleaned = re.sub(
            r'(?i)<\/?think>|<\/?thought>|<\/?\|think\|>|<\|channel\|?>(?:thought|analysis|reasoning|final|text|assistant)|<\/?channel\|>|<\|start\|>assistant\s+to=(?:self|user)(?:<\|message\|>)?|to=(?:self|user)<\|message\|>|<\|eom\|>|<\|eot\|>|<\|im_start\|?>thought|<\|im_end\|?>',
            '',
            raw_text
        )
        return cleaned.strip()

    @staticmethod
    def _split_deep_cook_thought_and_output(raw_text: str) -> Tuple[str, str]:
        """Separates internal thought channel content from visible step output when a closer tag is followed by content."""
        if not raw_text:
            return "", ""
        closers = (
            r'<\/think>', r'<\/thought>', r'<\/\|think\|>', r'<channel\|>', r'<\/channel\|>',
            r'<\|channel>text', r'<\|channel>assistant', r'<\|channel\|>final',
            r'<\|channel\|>text', r'<\|channel\|>assistant',
            r'<\|start\|>assistant\s+to=(?:user|commentary|final)(?:<\|message\|>)?', r'(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>',
            r'(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>',
        )
        last_end = -1
        for pat in closers:
            for m in re.finditer(pat, raw_text, re.IGNORECASE):
                if m.end() > last_end:
                    last_end = m.end()
        if last_end != -1:
            post_clean = ChatbotApp._clean_deep_cook_step_text(raw_text[last_end:])
            if post_clean:
                pre_clean = ChatbotApp._clean_deep_cook_step_text(raw_text[:last_end])
                return pre_clean, post_clean
        return "", ChatbotApp._clean_deep_cook_step_text(raw_text)

    @staticmethod
    def _extract_cycle_plan_points(plan_txt: str, current_cycle: int, min_p: int = 2, max_p: int = 5) -> list:
        """
        Extracts actionable Cycle Plan points from `plan_txt`, autonomously supporting
        between `min_p` (2) and `max_p` (5) steps based on the model's cycle plan while
        ignoring horizontal rules (`---`) and standalone bold section headers (`**Header:**`).
        """
        if not plan_txt or not plan_txt.strip():
            return [
                f"1. Establish core parameters and primary derivations for Cycle {current_cycle}.",
                f"2. Verify boundary conditions and synthesize findings for Cycle {current_cycle}."
            ]

        target_section = plan_txt
        plan_header_matches = list(re.finditer(r'(?im)^(?:\*\*|#+\s*)?(?:Cycle\s*\d+\s*Plan|Execution\s*Plan|Action\s*Plan|Plan\s*for\s*Cycle).*$', plan_txt))
        if plan_header_matches:
            target_section = plan_txt[plan_header_matches[-1].end():]

        def _scan_lines(text_block: str):
            numbered = []
            bullets = []
            for raw_line in text_block.splitlines():
                s = raw_line.strip()
                if not s:
                    continue
                if re.match(r'^[-*_]{3,}$', s):
                    continue
                if re.match(r'^\*\*[^*]+:\*\*$', s):
                    continue
                m_num = re.match(r'^(\d+)[\.\)]\s+(.+)$', s)
                if m_num and len(m_num.group(2).strip()) > 8:
                    numbered.append(s)
                    continue
                m_bul = re.match(r'^[-*]\s+(.+)$', s)
                if m_bul and len(m_bul.group(1).strip()) > 8:
                    bullets.append(s)
            return numbered if numbered else bullets

        candidates = _scan_lines(target_section)
        if not candidates and target_section != plan_txt:
            candidates = _scan_lines(plan_txt)
        if not candidates:
            return [
                f"1. Establish core parameters and primary derivations for Cycle {current_cycle}.",
                f"2. Verify boundary conditions and synthesize findings for Cycle {current_cycle}."
            ]
        if len(candidates) > max_p and target_section == plan_txt:
            selected = candidates[-max_p:]
        else:
            selected = candidates[:max_p]
        if len(selected) < min_p:
            selected.append(f"{len(selected)+1}. Verify constraints, edge cases, and quantitative implications for Cycle {current_cycle}.")
        return selected

    def _handle_deep_cook_ui_start(self, msg):
        """Initializes a new dropdown block for streaming Deep Cook tokens."""
        hist = self.chat_history
        if hist is None: return
        
        ctype = msg.get("ctype")
        cnum = msg.get("cnum", 1)
        default_dnum = 0 if ctype in ("cycle", "memory") else 1
        dnum = msg.get("dnum", default_dnum)
        title = msg.get("title", "")
        
        tag = f"dc_{ctype}_{cnum}_{dnum}"
        body_tag = f"dc_body_{ctype}_{cnum}_{dnum}"
        self.state["current_deep_cook_active_tag"] = tag
        self.state["current_deep_cook_active_body_tag"] = body_tag
        
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        hist.config(state='normal')
        
        if ctype == "cycle":
            self.state["current_deep_cook_cyc_tag"] = tag
            def toggle_cyc(t=tag, b=None, c=cnum):
                self.toggle_cyc_tag(t, b, c)
            
            btn = tk.Button(hist, text=f"[+] View Cycle {cnum}", bg="#202020", fg="#888888", relief=tk.FLAT, font=self.fonts["stats"])
            btn.config(command=lambda t=tag, b=btn, c=cnum: toggle_cyc(t, b, c))
            
            hist.insert(tk.END, "\n", ("ai",))
            hist.window_create(tk.END, window=btn)
            hist.insert(tk.END, "\n", ("ai",))
            hist.insert(tk.END, f"{title}\n", (body_tag, tag, "ai"))
            hist.tag_config(tag, elide=True, foreground="#808080", font=self.fonts["log"])
            self.state[f"nested_tags_{tag}"] = []

        elif ctype == "draft":
            cyc_tag = self.state.get("current_deep_cook_cyc_tag")
            if not cyc_tag:
                cyc_tag = f"dc_cycle_{cnum}_0"
                self.state["current_deep_cook_cyc_tag"] = cyc_tag
            if f"nested_tags_{cyc_tag}" not in self.state: self.state[f"nested_tags_{cyc_tag}"] = []
            if tag not in self.state[f"nested_tags_{cyc_tag}"]:
                self.state[f"nested_tags_{cyc_tag}"].append(tag)
            m_sub = re.search(r'(\[Lvl\s+\d+:[^\]]+\])', str(title or ""))
            sub_lbl = f" {m_sub.group(1)}" if m_sub else ""
            step_lbl = f"Step {dnum}{sub_lbl}"
            def toggle_draft(t=tag, b=None, sl=step_lbl):
                is_elided = str(hist.tag_cget(t, "elide")) in ["1", "True", "true"]
                new_state = not is_elided
                hist.tag_config(t, elide=new_state)
                if b: b.config(text=f"{'[-]' if not new_state else '[+]'} {sl}")

            btn = tk.Button(hist, text=f"[+] {step_lbl}", bg="#151515", fg="#777777", relief=tk.FLAT, font=self.fonts["stats"])
            btn.config(command=lambda t=tag, b=btn, sl=step_lbl: toggle_draft(t, b, sl))
            self.state[f"draft_btn_{tag}"] = (btn, step_lbl)
            
            hist.insert(tk.END, "  ", (cyc_tag, "ai"))
            hist.window_create(tk.END, window=btn)
            hist.tag_add(cyc_tag, "end-2c", "end-1c")
            hist.tag_add("ai", "end-2c", "end-1c")
            hist.insert(tk.END, "\n", (cyc_tag, "ai"))
            hist.insert(tk.END, f"  --- {title} ---\n  ", (body_tag, tag, "ai"))
            hist.tag_config(tag, elide=True, foreground="#707070", font=self.fonts["log"])

        elif ctype == "memory":
            def toggle_mem(t=tag, b=None):
                is_elided = str(hist.tag_cget(t, "elide")) in ["1", "True", "true"]
                new_state = not is_elided
                hist.tag_config(t, elide=new_state)
                if b: b.config(text=f"{'[+]' if new_state else '[-]'} {title or 'Context Assessment'}")

            btn = tk.Button(hist, text=f"[+] {title or 'Context Assessment'}", bg="#1a1a2e", fg="#ababab", relief=tk.FLAT, font=self.fonts["stats"])
            btn.config(command=lambda t=tag, b=btn: toggle_mem(t, b))
            
            hist.insert(tk.END, "\n", ("ai",))
            hist.window_create(tk.END, window=btn)
            hist.insert(tk.END, "\n", ("ai",))
            hist.insert(tk.END, f"--- {title or 'Context Assessment'} ---\n", (body_tag, tag, "ai"))
            hist.tag_config(tag, elide=True, foreground="#ababab", font=self.fonts["log"])

        hist.config(state='disabled')
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)

    def _handle_deep_cook_ui_stream(self, msg):
        """Appends tokens to the currently active Deep Cook UI block."""
        hist = self.chat_history
        if hist is None: return
        
        content = msg.get("content", "")
        ctype = msg.get("ctype")
        cnum = msg.get("cnum", 1)
        default_dnum = 0 if ctype in ("cycle", "memory") else 1
        dnum = msg.get("dnum", default_dnum)
        tag = f"dc_{ctype}_{cnum}_{dnum}" if ctype else self.state.get("current_deep_cook_active_tag")
        body_tag = f"dc_body_{ctype}_{cnum}_{dnum}" if ctype else self.state.get("current_deep_cook_active_body_tag")
        if not content or not tag: return
        
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        hist.config(state='normal')
        tags = [body_tag, tag, "ai"] if body_tag else [tag, "ai"]
        hist.insert(tk.END, content, tuple(tags))
        hist.config(state='disabled')
        if lock_scroll:
            self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)

    def toggle_cyc_tag(self, tag, btn=None, cnum=None):
        hist = getattr(self, 'chat_history', None) or getattr(self, 'hist', None)
        if not hist: return
        is_elided = str(hist.tag_cget(tag, "elide")) in ["1", "True", "true"]
        new_state = not is_elided
        hist.tag_config(tag, elide=new_state)
        nested = self.state.get(f"nested_tags_{tag}", [])
        if new_state:
            for n_tag in nested:
                hist.tag_config(n_tag, elide=True)
                btn_tuple = self.state.get(f"draft_btn_{n_tag}")
                if btn_tuple and btn_tuple[0].winfo_exists():
                    lbl_txt = btn_tuple[1] if isinstance(btn_tuple[1], str) and btn_tuple[1].startswith("Step ") else f"Step {btn_tuple[1]}"
                    btn_tuple[0].config(text=f"[+] {lbl_txt}")
                tool_tuple = self.state.get(f"tool_btn_{n_tag}")
                if tool_tuple and tool_tuple[0].winfo_exists():
                    tc_info = self.state.get("tool_call_ui_registry", {}).get(tool_tuple[1], {})
                    base_lbl = tc_info.get("base_label", tool_tuple[1])
                    tool_tuple[0].config(text=f"[+] {base_lbl}")
        if btn: btn.config(text=f"{'[+] View' if new_state else '[-] Hide'} Cycle {cnum}")
    toggle_cyc = toggle_cyc_tag

    @staticmethod
    def _format_tool_arg_preview(args: Any) -> str:
        """Builds a compact preview string from tool arguments for dropdown button labels."""
        if not isinstance(args, dict) or not args:
            return ""
        val = None
        for key in ("path", "cwd", "query", "command", "source_path", "action", "peer_id", "prompt"):
            if args.get(key):
                val = str(args[key]).strip()
                if key in ("path", "cwd", "source_path"):
                    norm = val.replace("\\", "/").rstrip("/")
                    parts = [p for p in norm.split("/") if p]
                    if len(parts) > 1:
                        val = parts[-1]
                break
        if val is None:
            first_v = next(iter(args.values()), "")
            val = str(first_v).strip()
        if not val:
            return ""
        return val if len(val) <= 44 else (val[:41] + "...")

    def _handle_tool_call_ui_start(self, msg: Dict[str, Any]):
        """Creates an individual collapsed proxy dropdown button in chat_history for a single tool invocation."""
        hist = getattr(self, "chat_history", None)
        if hist is None:
            return
        if getattr(self, "thought_stream_buffer", "") or self.state.get("current_think_block_id"):
            ChatbotApp._handle_thought_close(self)
        if getattr(self, "text_buffer", ""):
            _pending_vis = self.text_buffer
            self.text_buffer = ""
            if hasattr(self, "_update_ai_message"):
                self._update_ai_message(_pending_vis)

        call_id = str(msg.get("call_id") or f"tc_{int(time.time() * 1000)}")
        call_name = str(msg.get("call_name") or "tool")
        args = msg.get("args") or {}
        preview = self._format_tool_arg_preview(args)
        arg_suffix = f" ({preview})" if preview else ""
        base_label = f"🔧 {call_name}{arg_suffix}"

        reg = self.state.setdefault("tool_call_ui_registry", {})
        tc_tag = f"tc_block_{call_id}"
        tc_body_tag = f"tc_body_{call_id}"

        if not self.state.get("deep_cook") and not self.state.get("response_started", False):
            self.state["response_start_idx"] = hist.index(tk.END + "-1c")
            self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
            self.state["response_started"] = True

        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        cyc_tag = msg.get("nested_cyc_tag") or (self.state.get("current_deep_cook_cyc_tag") if self.state.get("deep_cook") else None)
        live_preview_text = f"  Running {call_name}({preview})...\n" if preview else f"  Running {call_name}...\n"

        entry = ChatbotApp._create_proxy_dropdown(
            self,
            block_id=tc_tag,
            kind="tool",
            title=f"{base_label} ...",
            fg_color=THEME.get("accent_highlight", "#ffaa33"),
            body_tag=tc_body_tag,
            initial_text=live_preview_text,
            expanded=False,
            nested_cyc_tag=cyc_tag,
        )
        btn = entry.get("btn")

        reg[call_id] = {
            "block_id": tc_tag,
            "tag": tc_tag,
            "body_tag": tc_body_tag,
            "btn": btn,
            "base_label": f"{base_label} ...",
            "arg_suffix": arg_suffix,
        }

        if cyc_tag:
            nested = self.state.setdefault(f"nested_tags_{cyc_tag}", [])
            if tc_tag not in nested:
                nested.append(tc_tag)
            self.state[f"tool_btn_{tc_tag}"] = (btn, call_id)

        self.state["tool_calls_rendered"] = True
        hist.config(state='normal')
        hist.mark_set("last_tool_call_end", tk.END + "-1c")
        hist.mark_gravity("last_tool_call_end", tk.LEFT)
        ChatbotApp._advance_chronological_end(self, tk.END + "-1c")
        self.state["current_visible_segment_start"] = None
        hist.config(state='disabled')
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)

    def _handle_tool_call_ui_done(self, msg: Dict[str, Any]):
        """Populates full args, result, and completion status inside the per-call proxy tool dropdown."""
        hist = getattr(self, "chat_history", None)
        reg = self.state.get("tool_call_ui_registry", {})
        call_id = str(msg.get("call_id") or "")
        if hist is None or call_id not in reg:
            return

        info = reg[call_id]
        block_id = info.get("block_id") or info["tag"]
        arg_suffix = info.get("arg_suffix", "")

        call_name = str(msg.get("call_name") or "tool")
        ok = bool(msg.get("ok", True))
        cached = bool(msg.get("cached", False))
        dur_ms = float(msg.get("duration_ms") or 0.0)
        icon = "↺" if cached else ("✓" if ok else "✗")
        dur_str = f"{dur_ms / 1000.0:.2f}s" if dur_ms >= 1000.0 else f"{dur_ms:.0f}ms"
        new_base = f"🔧 {call_name}{arg_suffix} {icon} {dur_str}"
        info["base_label"] = new_base

        args = msg.get("args") or {}
        try:
            args_str = json.dumps(args, indent=2, ensure_ascii=False, default=str)
        except Exception:
            args_str = str(args)
        raw_res = str(msg.get("result") or "")
        if len(raw_res) > 8000:
            _lines = raw_res.splitlines(keepends=True)
            _kept, _used = [], 0
            for _ln in _lines:
                if _used + len(_ln) > 8000:
                    break
                _kept.append(_ln)
                _used += len(_ln)
            if _kept:
                res_str = "".join(_kept).rstrip() + f"\n... [truncated: showing {len(_kept)} of {len(_lines)} lines]"
            else:
                res_str = raw_res[:8000] + f"\n... [truncated: showing 0 of {len(_lines)} full lines]"
        else:
            res_str = raw_res

        body_text = f"  Tool: {call_name}\n  Args: {args_str}\n  Result:\n{res_str}\n"
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        ChatbotApp._set_proxy_dropdown(self, block_id, body_text, new_title=new_base)
        try:
            hist.config(state='normal')
            end_mk = f"{block_id}_end"
            if end_mk in hist.mark_names() and hist.compare(f"{end_mk} + 1c", "<=", "end-1c"):
                cmp_target = hist.index(f"{end_mk} + 1c")
            else:
                cmp_target = hist.index(tk.END + "-1c")
            if "last_tool_call_end" not in hist.mark_names() or hist.compare(cmp_target, ">", "last_tool_call_end"):
                hist.mark_set("last_tool_call_end", cmp_target)
                hist.mark_gravity("last_tool_call_end", tk.LEFT)
            ChatbotApp._advance_chronological_end(self, cmp_target)
            hist.config(state='disabled')
        except Exception:
            try:
                hist.config(state='disabled')
            except Exception:
                pass
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)

    def _handle_deep_cook_ui_batch(self, msg):
        """Finalizes a Deep Cook block by replacing streamed text with cleaned content (zero duplication)."""
        hist = self.chat_history
        if hist is None: return
        
        ctype = msg.get("ctype")
        cnum = msg.get("cnum", 1)
        default_dnum = 0 if ctype in ("cycle", "memory") else 1
        dnum = msg.get("dnum", default_dnum)
        text = (msg.get("text") or "").strip()
        if not text:
            return
        
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)
        if ctype in ["cycle", "draft", "memory"]:
            tag = f"dc_{ctype}_{cnum}_{dnum}"
            body_tag = f"dc_body_{ctype}_{cnum}_{dnum}"
            ranges = hist.tag_ranges(body_tag) or hist.tag_ranges(tag)
            hist.config(state='normal')
            tags = (body_tag, tag, "ai")
            
            title = msg.get("title", "")
            if ctype == "draft" and title:
                formatted_body = f"  --- {title} ---\n{text}\n"
            elif ctype == "cycle":
                formatted_body = f"Cycle {cnum}: Plan\n{text}\n"
            else:
                formatted_body = f"--- {title or 'Context Assessment'} ---\n{text}\n"

            if ranges:
                start = hist.index(ranges[0])
                end = hist.index(ranges[-1])
                hist.delete(start, end)
                hist.insert(start, formatted_body, tags)
                body_end = hist.index(f"{start} + {len(formatted_body)} chars")
            else:
                start = hist.index(tk.END + "-1c")
                hist.insert(tk.END, formatted_body, tags)
                body_end = hist.index(tk.END + "-1c")
            hist.config(state='disabled')
            if self.config.get("media_rendering", 2) > 0 and self.config.get("inline_markdown", True):
                self._apply_markdown(start, body_end, tags)
            if lock_scroll:
                self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)
            return

        if ctype == "compilation":
            if not self.state.get("response_started", False):
                    self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
            title = msg.get("title", "")
            if title:
                hist.config(state='normal')
                hist.insert(tk.END, f"\n{title}\n", ("ai", "system"))
                hist.config(state='disabled')
            if text:
                comp_tag = f"comp_block_{id(text[:20])}"
                hist.config(state='normal')
                hist.insert(tk.END, f"{text}\n\n", (comp_tag, "ai"))
                hist.config(state='disabled')
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)

    def get_proposed_model_path(self):
        """Returns the proposed model path for the current persona level or staged multimodal state."""
        # 1. Staged Multimodal check
        if getattr(self, "state", None) and self.state.get("staged_multimodal"):
            staged_type = self.state["staged_multimodal"].get("type", "")
            target_v_tier = f"vision_{staged_type}"
            path = self.model_paths.get(target_v_tier) or self.model_paths.get("vision_multimodal")
            if path:
                return path

        # 2. Deep Cook check
        if getattr(self, "state", None) and self.state.get("deep_cook") and self.model_paths.get("deep_cook"):
            return self.model_paths.get("deep_cook")

        # 3. Persona tier mapping
        tier_map = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
        lvl = getattr(self, "active_persona_level", 3)
        if hasattr(self, 'depth_slider') and self.depth_slider:
            try:
                lvl = int(self.depth_slider.get())
            except Exception:
                pass
        target_tier = tier_map.get(lvl, "low")
        return self.model_paths.get(target_tier, "")

    def _resolve_active_tier(self) -> Tuple[int, str]:
        """Returns (active_level, active_tier_key) for the current UI state."""
        lvl = int(getattr(self, "active_persona_level", 3))
        if hasattr(self, "depth_slider") and self.depth_slider:
            try:
                lvl = int(self.depth_slider.get())
            except Exception:
                pass
        if getattr(self, "state", None) and self.state.get("deep_cook"):
            return lvl, "deep_cook"
        tier_map = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}
        return lvl, tier_map.get(lvl, "low")

    def _apply_template_to_tier_config(self, template_id: str, tier: str) -> bool:
        """Applies a saved custom template slot (T1..T32) onto the specified tier's runtime & config maps."""
        t_data = self.config.get("custom_templates", {}).get(template_id, {})
        if not isinstance(t_data, dict) or not t_data:
            return False
        cfg_map = {
            "temp": ("temp_config", float),
            "top_p": ("top_p_config", float),
            "min_p": ("min_p_config", float),
            "rep": ("repeat_penalty_config", float),
            "pres": ("presence_penalty_config", float),
            "freq": ("frequency_penalty_config", float),
            "top_k": ("top_k_config", int),
            "batch": ("n_batch_config", int),
            "layers": ("gpu_layer_config", int),
            "ctx": ("context_size_config", int),
            "stop": ("stop_strings_config", str),
        }
        for k, (attr, caster) in cfg_map.items():
            if k in t_data and hasattr(self, attr):
                try:
                    val = caster(t_data[k])
                    getattr(self, attr)[tier] = val
                    self.config.setdefault(attr, {})[tier] = val
                except Exception:
                    pass
        if hasattr(self, "save_config"):
            self.save_config()
        return True

    def _on_status_label_click(self, event=None):
        """Opens file picker for active persona level's model, followed by a template selection popup."""
        lvl, tier = self._resolve_active_tier()
        init_dir = self.dirs.get("Models", self.script_dir) if hasattr(self, "dirs") else os.getcwd()
        if not os.path.isdir(init_dir):
            init_dir = getattr(self, "script_dir", os.getcwd())
        p = filedialog.askopenfilename(
            parent=self.root,
            title=f"Select Model for Level {lvl} ({tier.upper()})",
            filetypes=[("GGUF Models", "*.gguf"), ("All Files", "*.*")],
            initialdir=init_dir,
        )
        if not p:
            return
        self.model_paths[tier] = p
        self.config.setdefault("model_paths", {})[tier] = p
        if hasattr(self, "save_config"):
            self.save_config()
        self._revert_status_label()
        self._open_template_followup_popup(tier, lvl, p)

    def _open_template_followup_popup(self, tier: str, level: int, model_path: str):
        """Displays a follow-up popup to pick a parameter template slot for the newly selected model."""
        if hasattr(self, "template_followup_popup") and self.template_followup_popup and self.template_followup_popup.winfo_exists():
            try:
                self.template_followup_popup.destroy()
            except Exception:
                pass

        pop = tk.Toplevel(self.root)
        self.template_followup_popup = pop
        pop.title(f"Template for Level {level} ({tier.upper()})")
        pop.config(bg=THEME["bg_color"], padx=10, pady=8)
        pop.transient(self.root)
        pop.attributes("-topmost", True)

        templates = self.config.get("custom_templates", {})
        options = []
        id_by_label = {}
        for tid, tdata in templates.items():
            if isinstance(tdata, dict) and any(k in tdata for k in ("temp", "top_p", "ctx", "layers", "name")):
                lbl = f"{tid}: {tdata.get('name', tid)}"
                options.append(lbl)
                id_by_label[lbl] = tid

        tk.Label(
            pop,
            text=f"Selected: {os.path.basename(model_path)}",
            bg=THEME["bg_color"],
            fg=THEME["electric_blue"],
            font=self.fonts["bold"],
        ).pack(anchor="w", pady=(0, 4))
        tk.Label(
            pop,
            text=f"Target: Level {level} ({tier.upper()}) — Apply Template?",
            bg=THEME["bg_color"],
            fg=THEME["fg_color"],
            font=self.fonts["ui_small"],
        ).pack(anchor="w", pady=(0, 6))

        tpl_var = tk.StringVar(value=options[0] if options else "")
        if options:
            cb = ttk.Combobox(pop, textvariable=tpl_var, values=options, state="readonly", width=34)
            cb.pack(fill=tk.X, pady=(0, 6))
        else:
            tk.Label(pop, text="No saved templates found.", bg=THEME["bg_color"], fg="#888888", font=self.fonts["ui_small"]).pack(anchor="w", pady=(0, 6))

        load_now_var = tk.BooleanVar(value=bool(self.model is not None))
        tk.Checkbutton(
            pop,
            text="Load / Swap Model Now",
            variable=load_now_var,
            bg=THEME["bg_color"],
            fg=THEME["fg_color"],
            selectcolor=THEME["widget_bg_color"],
            font=self.fonts["ui_small"],
        ).pack(anchor="w", pady=(0, 8))

        def _finish(apply_tpl: bool):
            if apply_tpl and tpl_var.get() in id_by_label:
                tid = id_by_label[tpl_var.get()]
                if self._apply_template_to_tier_config(tid, tier):
                    self._log_and_display(f"Applied {tid} to {tier.upper()} ({os.path.basename(model_path)})")
            do_load = bool(load_now_var.get())
            try:
                pop.destroy()
            except Exception:
                pass
            if do_load and hasattr(self, "model_swap"):
                self.model_swap(target_level=level, target_tier=tier)

        btn_row = tk.Frame(pop, bg=THEME["bg_color"])
        btn_row.pack(fill=tk.X)
        if options:
            tk.Button(
                btn_row,
                text="Apply Template",
                command=lambda: _finish(True),
                bg=THEME["button_active_color"],
                fg="#00ffcc",
                relief=tk.FLAT,
                font=self.fonts["ui_button"],
                padx=8,
                pady=3,
            ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(
            btn_row,
            text="Keep Current Params",
            command=lambda: _finish(False),
            bg=THEME["button_bg_color"],
            fg=THEME["fg_color"],
            relief=tk.FLAT,
            font=self.fonts["ui_button"],
            padx=8,
            pady=3,
        ).pack(side=tk.RIGHT)

        try:
            pop.update_idletasks()
            if hasattr(self, "system_status_label") and self.system_status_label:
                bx = max(20, self.system_status_label.winfo_rootx() - 120)
                by = self.system_status_label.winfo_rooty() + self.system_status_label.winfo_height() + 4
                pop.geometry(f"+{bx}+{by}")
        except Exception:
            pass

    def _revert_status_label(self):
        if self.state.get("active_subagent"):
            sub = self.state["active_subagent"]
            lvl = sub.get("level", "")
            model_name = sub.get("model", "")
            stage = sub.get("stage", "")
            role = sub.get("role", "")
            cyc = sub.get("cycle", "")
            cook_mode = sub.get("cook_mode", "")
            if stage:
                cyc_lbl = f"C{cyc} • " if cyc else ""
                role_lbl = role or f"Lvl {lvl}"
                banner = f"Subagent: [{cyc_lbl}{stage}] {role_lbl}" + (f" | {model_name}" if model_name else "")
                tip = (
                    f"Active Research Subagent:\n"
                    f"Persona Mode: {cook_mode}\n"
                    f"Stage: {stage} (Lvl {lvl})\n"
                    f"Role: {role_lbl}\n"
                    f"Cycle: {cyc or '-'}\n"
                    f"Model: {model_name or 'Active'}"
                )
            else:
                banner = f"Subagent: Lvl {lvl}, {model_name}" if model_name else f"Subagent: Lvl {lvl}"
                tip = f"Active Subagent Running:\nLevel: {lvl}\nModel: {model_name}"
            if hasattr(self, 'system_status_label') and self.system_status_label and self.system_status_label.winfo_exists():
                self._update_status_label_text(banner, tooltip_text=tip)
            if hasattr(self, 'thinking_display') and self.thinking_display and self.thinking_display.winfo_exists():
                self.thinking_display.update_status(banner)
            return

        if hasattr(self, 'system_status_label') and self.system_status_label.winfo_exists():
            if self.model is not None and self.model_path:
                model_name = os.path.basename(self.model_path)
                self._update_status_label_text(f"Loaded: {model_name}", tooltip_text=f"Loaded Model:\n{self.model_path}")
            else:
                proposed = self.get_proposed_model_path()
                if proposed:
                    model_name = os.path.basename(proposed)
                    self._update_status_label_text(f"Selected: {model_name}", tooltip_text=f"Proposed Model (Offloaded):\n{proposed}")
                else:
                    self._update_status_label_text("System: Idle", tooltip_text="System: Idle (No Model Selected)")
        if hasattr(self, 'thinking_display') and self.thinking_display and self.thinking_display.winfo_exists():
            if not self.thinking_display._is_active:
                if self.model is not None and self.model_path:
                    model_name = os.path.basename(self.model_path)
                    self.thinking_display.update_status(f"Loaded: {model_name}")
                else:
                    proposed = self.get_proposed_model_path()
                    if proposed:
                        model_name = os.path.basename(proposed)
                        self.thinking_display.update_status(f"Selected: {model_name}")
                    else:
                        self.thinking_display.update_status("System: Ready")

    def launch_lore_book(self):
        try:
            base_tools_dir = TOOLS_DIR if os.path.exists(TOOLS_DIR) else os.path.join(getattr(self, "script_dir", os.getcwd()), "Tools")
            raw_script_path = os.path.join(base_tools_dir, "lore_book.py")
            tools_dir_real = os.path.realpath(base_tools_dir)
            script_path = os.path.realpath(raw_script_path)
            # Security verification: reject symlinks, verify canonical tools directory boundary, regular file, and read access
            if (not os.path.islink(raw_script_path)
                    and os.path.commonpath([tools_dir_real, script_path]) == tools_dir_real
                    and os.path.isfile(script_path)
                    and os.access(script_path, os.R_OK)):
                subprocess.Popen([sys.executable, script_path], cwd=tools_dir_real, close_fds=True)
            else:
                messagebox.showerror("Error", f"lore_book.py not accessible or failed security validation in {base_tools_dir}")
        except Exception as e:
            self._log_and_display(f"Lore Book Error: {e}")


    def initiate_video_multimodal(self):
        files = filedialog.askopenfilenames(title="Select Video(s)", filetypes=[("Videos", "*.mp4 *.mkv *.avi *.mov")])
        if files:
            for f in files:
                self._add_staged_attachment(f, "video")
            self.set_ui_state()

    def toggle_sizes_popup(self):
        """Toggles the configurable Quick Settings overlay popup."""
        if hasattr(self, 'sizes_popup') and self.sizes_popup and self.sizes_popup.winfo_exists():
            if hasattr(self, '_sizes_save_and_close'):
                self._sizes_save_and_close()
            else:
                self.sizes_popup.destroy()
                self.sizes_popup = None
            return

        popup = tk.Toplevel(self.root)
        self.sizes_popup = popup
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.lift()
        popup.config(bg=THEME["widget_bg_color"], padx=2, pady=2)

        border_frame = tk.Frame(popup, bg=THEME["bg_color"], padx=8, pady=6, 
                                highlightthickness=1, highlightbackground=THEME.get("accent_highlight", "#00ffcc"))
        border_frame.pack(fill=tk.BOTH, expand=True)

        content_frame = tk.Frame(border_frame, bg=THEME["bg_color"])
        content_frame.pack(fill=tk.BOTH, expand=True)

        default_items = ["reasoning_strength", "response_length", "kv_cache", "headroom", "autonomy_research"]
        enabled_items = self.config.get("quick_settings_items", default_items)
        if not isinstance(enabled_items, list) or not enabled_items:
            enabled_items = list(default_items)

        save_hooks = []
        compact_items = [i for i in enabled_items if i != "autonomy_research"]
        has_dmn_panel = ("autonomy_research" in enabled_items)
        cols_per_row = 4 if (len(compact_items) == 4 and not has_dmn_panel) else 3
        row_frames = []
        row_col_counts = []

        def _get_row_frame(row_idx):
            while len(row_frames) <= row_idx:
                if row_frames:
                    tk.Frame(content_frame, height=1, bg=THEME["widget_bg_color"]).pack(fill=tk.X, pady=4)
                rf = tk.Frame(content_frame, bg=THEME["bg_color"])
                rf.pack(fill=tk.X)
                row_frames.append(rf)
                row_col_counts.append(0)
            return row_frames[row_idx], row_idx

        compact_idx = 0

        def _make_col(title_line1, title_line2, full_row=False):
            nonlocal compact_idx
            if full_row:
                rf, _ = _get_row_frame(len(row_frames))
                col = tk.Frame(rf, bg=THEME["bg_color"])
                col.pack(fill=tk.X, padx=2)
                tk.Label(col, text=f"{title_line1} {title_line2}".strip(), font=self.fonts["ui_small"], bg=THEME["bg_color"], fg=THEME.get("electric_blue", "#00d4ff")).pack(anchor="center")
                return col
            r_i = compact_idx // cols_per_row
            rf, _ = _get_row_frame(r_i)
            c_in_row = row_col_counts[r_i]
            if c_in_row > 0:
                sep = tk.Frame(rf, width=1, bg=THEME["widget_bg_color"])
                sep.pack(side=tk.LEFT, fill=tk.Y, padx=4)
            col = tk.Frame(rf, bg=THEME["bg_color"])
            col.pack(side=tk.LEFT, padx=(6 if c_in_row > 0 else 2, 6), fill=tk.Y)
            tk.Label(col, text=title_line1, font=self.fonts["ui_small"], bg=THEME["bg_color"], fg=THEME.get("electric_blue", "#00d4ff")).pack(anchor="center")
            tk.Label(col, text=title_line2, font=self.fonts["ui_small"], bg=THEME["bg_color"], fg=THEME.get("electric_blue", "#00d4ff")).pack(anchor="center")
            row_col_counts[r_i] = c_in_row + 1
            compact_idx += 1
            return col

        for item_id in compact_items + (["autonomy_research"] if has_dmn_panel else []):
            if item_id == "reasoning_strength":
                col = _make_col("Reasoning", "Strength")
                reasoning_opts = ["off", "low", "medium", "high", "xhigh"]
                curr_reason = self.config.get("reasoning_strength", self.config.get("muse_reasoning_strength", "medium")).lower()
                if curr_reason == "minimal": curr_reason = "low"
                elif curr_reason == "maximum": curr_reason = "xhigh"
                elif curr_reason not in reasoning_opts: curr_reason = "medium"
                reason_var = tk.StringVar(value=curr_reason)

                def _on_reason_change(val, opts=reasoning_opts):
                    if val not in opts: return
                    self.config["reasoning_strength"] = val
                    self.config["muse_reasoning_strength"] = val
                    self.save_config()
                    self._log_and_display(f"Reasoning Strength: {val.upper()}")

                reason_menu = ttk.Combobox(col, textvariable=reason_var, values=reasoning_opts, state="readonly", width=9)
                reason_menu.pack(anchor="center", pady=(4, 0))
                reason_menu.bind("<<ComboboxSelected>>", lambda e, m=reason_menu, v=reason_var, fn=_on_reason_change: fn(m.get() or v.get()))
                ToolTip(reason_menu, "Internal thinking effort (off to xhigh) for reasoning-capable models.", app=self)

                def _save_reason(m=reason_menu, v=reason_var, opts=reasoning_opts):
                    vr = m.get() or v.get()
                    if vr in opts and (self.config.get("reasoning_strength") != vr or self.config.get("muse_reasoning_strength") != vr):
                        self.config["reasoning_strength"] = vr
                        self.config["muse_reasoning_strength"] = vr
                        return True
                    return False
                save_hooks.append(_save_reason)

            elif item_id == "response_length":
                col = _make_col("Response", "Length")
                length_opts = ["natural", "mini", "short", "medium", "long", "matched"]
                curr_len = self.config.get("response_length", "natural").lower()
                if curr_len not in length_opts: curr_len = "natural"
                len_var = tk.StringVar(value=curr_len)

                def _on_len_change(val, opts=length_opts):
                    if val not in opts: return
                    self.config["response_length"] = val
                    self.save_config()
                    self._log_and_display(f"Response Target Length: {val.upper()}")

                len_menu = ttk.Combobox(col, textvariable=len_var, values=length_opts, state="readonly", width=9)
                len_menu.pack(anchor="center", pady=(4, 0))
                len_menu.bind("<<ComboboxSelected>>", lambda e, m=len_menu, v=len_var, fn=_on_len_change: fn(m.get() or v.get()))
                ToolTip(len_menu, "Target reply verbosity (natural, mini, short, medium, long, or matched).", app=self)

                def _save_len(m=len_menu, v=len_var, opts=length_opts):
                    vl = m.get() or v.get()
                    if vl in opts and self.config.get("response_length") != vl:
                        self.config["response_length"] = vl
                        return True
                    return False
                save_hooks.append(_save_len)

            elif item_id == "kv_cache":
                col = _make_col("KV Cache", "Format")
                kv_opts = ["q8_0", "q5_1", "q4_0", "fp16"]
                if self.config.get("show_extended_kv_types", False):
                    kv_opts = kv_opts + ["q6_0", "q5_0", "iq4_nl", "turbo3_tcq", "turbo2_tcq"]
                curr_kv = str(self.config.get("k_cache_type", "q8_0")).lower()
                if curr_kv not in kv_opts:
                    kv_opts.append(curr_kv)
                kv_var = tk.StringVar(value=curr_kv)

                def _on_kv_change(val, opts=kv_opts):
                    if val not in opts: return
                    self.config["k_cache_type"] = val
                    self.config["v_cache_type"] = val
                    self.save_config()
                    self._log_and_display(f"KV Cache Format: {val} (applies on next model load/swap)")

                kv_menu = ttk.Combobox(col, textvariable=kv_var, values=kv_opts, state="readonly", width=10)
                kv_menu.pack(anchor="center", pady=(4, 0))
                kv_menu.bind("<<ComboboxSelected>>", lambda e, m=kv_menu, v=kv_var, fn=_on_kv_change: fn(m.get() or v.get()))
                ToolTip(kv_menu, "KV cache quantization format (applies on next model load/swap).", app=self)

                def _save_kv(m=kv_menu, v=kv_var, opts=kv_opts):
                    vk = m.get() or v.get()
                    if vk in opts and (self.config.get("k_cache_type") != vk or self.config.get("v_cache_type") != vk):
                        self.config["k_cache_type"] = vk
                        self.config["v_cache_type"] = vk
                        return True
                    return False
                save_hooks.append(_save_kv)

            elif item_id == "headroom":
                col = _make_col("Response", "Headroom")
                hr_map = [
                    ("U-Fast (16)", 16),
                    ("Fast (8)", 8),
                    ("Balanced (4)", 4),
                    ("Deep (2)", 2),
                ]
                lbl_to_val = {lbl: val for lbl, val in hr_map}
                val_to_lbl = {val: lbl for lbl, val in hr_map}
                curr_ratio = int(self.config.get("max_token_ratio", 4) or 4)
                curr_hr_lbl = val_to_lbl.get(curr_ratio, "Balanced (4)")
                hr_var = tk.StringVar(value=curr_hr_lbl)

                def _on_hr_change(lbl, mapping=lbl_to_val):
                    if lbl not in mapping: return
                    self.config["max_token_ratio"] = mapping[lbl]
                    self.save_config()
                    self._log_and_display(f"Response Headroom: {lbl}")

                hr_menu = ttk.Combobox(col, textvariable=hr_var, values=[lbl for lbl, _ in hr_map], state="readonly", width=11)
                hr_menu.pack(anchor="center", pady=(4, 0))
                hr_menu.bind("<<ComboboxSelected>>", lambda e, m=hr_menu, v=hr_var, fn=_on_hr_change: fn(m.get() or v.get()))
                ToolTip(hr_menu, "Context reserve ratio for reply generation (smaller divisor = larger output budget).", app=self)

                def _save_hr(m=hr_menu, v=hr_var, mapping=lbl_to_val):
                    lbl = m.get() or v.get()
                    if lbl in mapping and self.config.get("max_token_ratio") != mapping[lbl]:
                        self.config["max_token_ratio"] = mapping[lbl]
                        return True
                    return False
                save_hooks.append(_save_hr)

            elif item_id == "history_mode":
                col = _make_col("History", "Mode")
                hist_opts = ["TurboVec", "Keyword", "Off"]
                curr_hm = self.config.get("history_mode", "Keyword")
                if curr_hm not in hist_opts: curr_hm = "Keyword"
                hm_var = tk.StringVar(value=curr_hm)

                def _on_hm_change(val, opts=hist_opts):
                    if val not in opts: return
                    self.config["history_mode"] = val
                    self.config["turbovec_mode"] = "on" if val.lower() == "turbovec" else ("off" if val.lower() == "off" else "fallback")
                    self.save_config()
                    self._log_and_display(f"History Mode: {val}")

                hm_menu = ttk.Combobox(col, textvariable=hm_var, values=hist_opts, state="readonly", width=9)
                hm_menu.pack(anchor="center", pady=(4, 0))
                hm_menu.bind("<<ComboboxSelected>>", lambda e, m=hm_menu, v=hm_var, fn=_on_hm_change: fn(m.get() or v.get()))
                ToolTip(hm_menu, "Long-term memory retrieval method (TurboVec semantic, Keyword match, or Off).", app=self)

                def _save_hm(m=hm_menu, v=hm_var, opts=hist_opts):
                    vh = m.get() or v.get()
                    if vh in opts and self.config.get("history_mode") != vh:
                        self.config["history_mode"] = vh
                        self.config["turbovec_mode"] = "on" if vh.lower() == "turbovec" else ("off" if vh.lower() == "off" else "fallback")
                        return True
                    return False
                save_hooks.append(_save_hm)

            elif item_id == "media_gen_mode":
                col = _make_col("Media", "Gen Mode")
                mg_opts = ["off", "image", "gif", "video"]
                curr_mg = str(self.config.get("media_gen_mode", "off")).lower()
                if curr_mg not in mg_opts: curr_mg = "off"
                mg_var = tk.StringVar(value=curr_mg)

                def _on_mg_change(val, opts=mg_opts):
                    if val not in opts: return
                    self.config["media_gen_mode"] = val
                    self.save_config()
                    if hasattr(self, "media_gen_button") and self.media_gen_button:
                        self.media_gen_button.config(text=self._get_media_gen_label(), fg=self._get_media_gen_color())
                    self._log_and_display(f"Media Gen Mode: {val.upper()}")

                mg_menu = ttk.Combobox(col, textvariable=mg_var, values=mg_opts, state="readonly", width=8)
                mg_menu.pack(anchor="center", pady=(4, 0))
                mg_menu.bind("<<ComboboxSelected>>", lambda e, m=mg_menu, v=mg_var, fn=_on_mg_change: fn(m.get() or v.get()))
                ToolTip(mg_menu, "Toolbar media synthesis mode (off, image, gif, or video).", app=self)

                def _save_mg(m=mg_menu, v=mg_var, opts=mg_opts):
                    vm = m.get() or v.get()
                    if vm in opts and self.config.get("media_gen_mode") != vm:
                        self.config["media_gen_mode"] = vm
                        return True
                    return False
                save_hooks.append(_save_mg)

            elif item_id == "autonomy_research":
                col = _make_col("DMN /", "Research", full_row=True)
                try:
                    from System.autonomy_ui_wiring import build_quick_settings_autonomy_col
                    build_quick_settings_autonomy_col(
                        col,
                        self,
                        save_hooks,
                        close_popup_fn=lambda: getattr(self, "_sizes_save_and_close", lambda: None)(),
                    )
                except Exception as qs_auto_err:
                    tk.Label(col, text=f"Unavailable: {qs_auto_err}", bg=THEME["bg_color"], fg="#ff6666", font=self.fonts["ui_small"]).pack()

        popup.update_idletasks()
        try:
            bx = self.btn_sizes.winfo_rootx()
            by = self.btn_sizes.winfo_rooty() + self.btn_sizes.winfo_height() + 2
            pw = popup.winfo_reqwidth()
            ph = popup.winfo_reqheight()
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            bx = max(8, min(bx, sw - pw - 8))
            by = max(8, min(by, sh - ph - 8))
            popup.geometry(f"+{bx}+{by}")
        except Exception:
            pass

        def _save_and_close():
            if not (hasattr(self, 'sizes_popup') and self.sizes_popup and self.sizes_popup.winfo_exists()):
                return
            try:
                changed = False
                for hook in save_hooks:
                    if hook():
                        changed = True
                if changed:
                    self.save_config()
            except Exception:
                pass
            try:
                self.sizes_popup.destroy()
            except Exception:
                pass
            self.sizes_popup = None

        self._sizes_save_and_close = _save_and_close

        popup.bind("<Escape>", lambda e: _save_and_close())

        def _on_global_click(e):
            if not (hasattr(self, 'sizes_popup') and self.sizes_popup and self.sizes_popup.winfo_exists()):
                return
            try:
                w = e.widget
                if hasattr(self, 'btn_sizes') and w == self.btn_sizes:
                    return
                if w and hasattr(w, 'winfo_toplevel'):
                    top = w.winfo_toplevel()
                    if top == self.sizes_popup:
                        return
                    top_str = str(top).lower()
                    w_str = str(w).lower()
                    if "popdown" in top_str or "popdown" in w_str or "combobox" in top_str or "combobox" in w_str or "listbox" in w_str:
                        return
            except Exception:
                pass
            self.root.after(100, _save_and_close)

        self.root.bind_all("<ButtonPress-1>", _on_global_click, add="+")
        self.root.bind_all("<ButtonPress-2>", _on_global_click, add="+")
        self.root.bind_all("<ButtonPress-3>", _on_global_click, add="+")

        def _on_focus_loss(e=None):
            def _check():
                if not (hasattr(self, 'sizes_popup') and self.sizes_popup and self.sizes_popup.winfo_exists()):
                    return
                try:
                    f = self.root.focus_get()
                    if f is not None:
                        if f.winfo_toplevel() == self.sizes_popup or "popdown" in str(f).lower() or "combobox" in str(f).lower():
                            return
                    x, y = self.sizes_popup.winfo_pointerxy()
                    px, py = self.sizes_popup.winfo_rootx(), self.sizes_popup.winfo_rooty()
                    pw, ph = self.sizes_popup.winfo_width(), self.sizes_popup.winfo_height()
                    if px <= x <= px + pw and py <= y <= py + ph:
                        return
                except Exception:
                    pass
                _save_and_close()
            if hasattr(self, 'root') and self.root:
                self.root.after(150, _check)

        popup.bind("<FocusOut>", _on_focus_loss)
        popup.bind("<Deactivate>", _on_focus_loss)

    def toggle_auto_watch(self):
        """Now functions as the Level 7 xMemory Aggregator Pulse."""
        if self.state.get("xmemory_active"):
            self.state["xmemory_active"] = False
            if hasattr(self, 'btn_watch') and self.btn_watch and self.btn_watch.winfo_exists():
                self.btn_watch.config(text="[🧠] Pulse", bg=THEME["button_bg_color"])
            self._log_and_display("Pulse Aggregator: Standby.")
        else:
            self.state["xmemory_active"] = True
            if hasattr(self, 'btn_watch') and self.btn_watch and self.btn_watch.winfo_exists():
                self.btn_watch.config(text="[🔥] Aggregating", bg="#4a0000")
            self._log_and_display("xMemory active: Decoupling semantic math nodes...")
            self._start_dmn_pondering_thread()

    def _start_dmn_pondering_thread(self):
        """Start the DMN ponder loop at most once. A live thread resumes on its
        own if xmemory_active is re-enabled before it exits its sleep, so a
        second concurrent _run_blocking_inference on the same model never
        happens. Returns True iff a new thread was started."""
        try:
            cur = getattr(self, "_dmn_thread", None)
            if cur is not None and cur.is_alive():
                return False
            t = threading.Thread(target=self._dmn_pondering_cycle, daemon=True)
            self._dmn_thread = t
            t.start()
            return True
        except Exception as exc:
            print(f"[DMN] Failed to start ponder thread: {exc}")
            return False

    def _run_dmn_closed_loop_tick(self):
        """Runs one resumable, interruptible closed-loop DMN training step."""
        import sys
        from pathlib import Path
        ts_dir = os.path.join(self.script_dir, "Training Station")
        if ts_dir not in sys.path:
            sys.path.insert(0, ts_dir)
        from crucible.dmn_training_loop import DmnClosedLoopRunner

        stop_ev = self.state.get("dmn_training_stop")
        if not isinstance(stop_ev, threading.Event):
            stop_ev = threading.Event()
            self.state["dmn_training_stop"] = stop_ev
        if stop_ev.is_set() or self.state.get("running"):
            return

        user_dir = self.get_active_user_dir() if hasattr(self, "get_active_user_dir") else self.dirs["System"]
        raw_sources = str(self.config.get("dmn_study_sources", "S:/Wikiwiki"))
        sources = [p.strip() for p in raw_sources.replace(";", ",").split(",") if p.strip()]
        runner = DmnClosedLoopRunner(
            state_path=Path(user_dir) / "dmn_training_state.json",
            station_config_path=Path(ts_dir) / "station_config.json",
            study_sources=sources,
            merge_threshold=float(self.config.get("dmn_merge_threshold", 0.15)),
            level_plans=self.config.get("dmn_level_plans", {}),
            evacuate_vram_cb=lambda: ChatbotApp._evacuate_model_vram(
                self, "[DMN-LOOP] Evacuating VRAM for QLoRA step...", sleep_sec=0.5
            ),
            log_cb=lambda m: self.process_queue.put({"status": "log_update", "content": f"\n{m}\n"}),
            dry_run=False,
        )
        runner.run_one_step(
            paused_level=getattr(self, "active_persona_level", 3),
            stop_event=stop_ev,
            base_model=getattr(self, "model_path", ""),
        )

    def _dmn_pondering_cycle(self):
        """The Transcendent DMN: Background reflection on current project logic."""
        _prev_ts = (self.state.get("dmn_backbone") or {}).get("timestamp") if isinstance(self.state, dict) else None
        last_simmer = float(_prev_ts) if isinstance(_prev_ts, (int, float)) and not isinstance(_prev_ts, bool) else 0.0
        while self.state.get("xmemory_active"):
            raw_mode = str(self.config.get("dmn_mode", "dmn") or "dmn").strip().lower()
            if raw_mode == "off" or not self.config.get("dmn_enabled", True):
                self.state["xmemory_active"] = False
                break
            # MISSION: Only simmer when idle to prevent GPU/thread collision
            if not self.state["running"] and (raw_mode == "closed_loop" or (raw_mode in ("dmn", "simmer", "classic") and bool(self.config.get("dmn_step_closed_loop", False)))):
                try:
                    self._run_dmn_closed_loop_tick()
                except Exception as e:
                    print(f"[DMN-LOOP ERROR] {e}")
                time.sleep(60)
                continue
            if not self.state["running"] and raw_mode == "research":
                try:
                    from System.autonomy_ui_wiring import ensure_research_orchestrator
                    orch = ensure_research_orchestrator(self)
                    goal = str(getattr(self, "active_research_goal", "") or self.config.get("research_default_goal", "")).strip()
                    if goal and not orch.is_running:
                        sess_id = getattr(self, "active_research_session_id", f"res_{orch.preset}")
                        orch.run_research_loop(
                            session_id=sess_id,
                            problem_title=goal[:120],
                            initial_goal=goal,
                            preset=orch.preset,
                        )
                except Exception as e:
                    print(f"[DMN-RESEARCH ERROR] {e}")
                time.sleep(60)
                continue
            if not self.state["running"] and self.model and raw_mode in ("dmn", "simmer", "classic"):
                # Cooldown gate first: do not walk the tree / re-infer until due.
                # last_simmer is the last ATTEMPT time (success or failure), so a
                # persistently empty/stopped inference backs off instead of
                # hammering the model every 60 s sleep.
                if time.time() - last_simmer <= 300:
                    time.sleep(60)
                    continue
                try:
                    do_peek = bool(self.config.get("dmn_step_workspace_peek", True))
                    peek_parts = []
                    # 1. Semantic Node Extraction (Workspace Awareness)
                    nodes = []
                    max_mtime = 0.0
                    for root, dirs, files in os.walk(self.script_dir):
                        # Filter out noise and protected user/secret paths
                        if any(x in root for x in [".git", "node_modules", "__pycache__", ".gemini", "tmp", ".venv", "Users"]):
                            continue
                        for f in files:
                            if f in ("vault_state.json", "rlhf_logs.json", ".env"):
                                continue
                            if f.endswith(('.py', '.json', '.md', '.agent.md')):
                                full_p = os.path.join(root, f)
                                rel_p = os.path.relpath(full_p, self.script_dir)
                                nodes.append(rel_p)
                                try:
                                    mt = os.path.getmtime(full_p)
                                    if mt > max_mtime:
                                        max_mtime = mt
                                except OSError:
                                    pass
                                # Semantic Peeking: Read architectural files for high-level insights
                                if do_peek and len(nodes) < 8 and os.path.getsize(full_p) < 10000:
                                    try:
                                        with open(full_p, 'r', encoding='utf-8') as sf:
                                            peek = sf.read(600)
                                            peek_parts.append(f"[PEEK {f}]: {peek}")
                                    except Exception:
                                        pass
                        if len(nodes) > 60: break # Performance cap for shallow scan
                    
                    # 2. Context Integration (History DNA)
                    hist_ctx = ""
                    path = self.get_history_path()
                    if path and os.path.exists(path):
                        try:
                            if hasattr(self, "vault_manager") and self.vault_manager:
                                history = self.vault_manager.read_history_messages(path)
                            else:
                                with open(path, 'rb') as f:
                                    history = json.loads(safe_zlib_decompress(f.read()).decode('utf-8'))
                            if isinstance(history, list):
                                # Consolidation: Analyzes broader history (20 messages) for narrative backbone
                                hist_ctx = " ".join(str(m.get('content', '')) for m in history[-20:] if isinstance(m, dict))
                        except Exception:
                            pass
                    recent_context = "\n".join(peek_parts + ([hist_ctx] if hist_ctx else []))

                    # 3. Simmer Phase: Active Background Reflection
                    now = time.time()
                    simmer_fp = (len(nodes), round(max_mtime, 1), len(hist_ctx))
                    if bool(self.config.get("dmn_skip_unchanged", True)) and getattr(self, "_last_dmn_simmer_fp", None) == simmer_fp:
                        last_simmer = now
                        time.sleep(60)
                        continue
                    # Dynamic Simmer Cooldown: 5m if idle and xMemory active, else 10m
                    cooldown = 300  # outer guard already guarantees not running
                    if now - last_simmer > cooldown:
                        print(f"[DMN] Initiating Simmer cycle on {len(nodes)} semantic nodes.")
                        self.process_queue.put({"status": "log_update", "content": f"\n[DMN] Simmering on {len(nodes)} workspace nodes...\n"})
                        
                        # Phase 2: Narrative Integrity & Consolidation
                        simmer_prompt = (
                            "You are the Default Mode Network for SerenityPC. "
                            "Your purpose is to organize background thoughts to enrich future responses. "
                            "Analyze the current workspace architecture and the long-term interaction trajectory.\n\n"
                            f"[WORKSPACE NODES]: {', '.join(nodes[:20])}\n"
                            f"[CONSOLIDATED CONTEXT]: {recent_context[:1500]}\n\n"
                            "Synthesize a 'Backbone' summary with three facets:\n"
                            "1. Workspace State: Architectural insights and current focus.\n"
                            "2. Narrative State: Current tone and interaction momentum.\n"
                            "3. Technical Debt: Unresolved questions or pending tasks.\n"
                            "Output ONLY the backbone summary. Be concise and profound."
                        )
                        
                        _dmn_step_cap = min(512, max(128, int(self.config.get("max_tokens_per_step", 4096) or 4096)))
                        params = {"max_tokens": _dmn_step_cap, "temperature": 0.4, "top_p": 0.9}
                        summary = self._run_blocking_inference(simmer_prompt, params)
                        
                        if summary and not self.state["running"] and self.state.get("xmemory_active") and not (getattr(self, "stop_process", None) and self.stop_process.is_set()): # Final check before commit
                            sanitized = self._sanitize_synthesis_output(summary) if hasattr(self, "_sanitize_synthesis_output") else summary
                            summary_clean = str(sanitized or "").strip().replace("\n", " ")
                            if summary_clean:
                                self._last_dmn_simmer_fp = simmer_fp
                                _bb = dict(self.state.get("dmn_backbone") or {})
                                _bb.update({"last_simmer": summary_clean, "timestamp": time.time(), "node_count": len(nodes)})
                                self.state["dmn_backbone"] = _bb
                                self._save_dmn_backbone()
                                if getattr(self, "semantic_vault", None) is not None:
                                    try:
                                        self.semantic_vault.store_insight(summary_clean, concept_family="dmn_simmer")
                                        do_llm_distill = bool(self.config.get("dmn_step_llm_distill", True))
                                        do_consolidate = bool(self.config.get("dmn_step_consolidate", True))
                                        passes = max(1, min(4, int(self.config.get("dmn_consolidation_passes", 2) or 2))) if do_consolidate else 1
                                        def _dmn_distill(u_in, resp, t_stream, tool_calls_json=None, reasoning_trace=None):
                                            if self.state.get("running") or not self.model or self.stop_process.is_set():
                                                return ""
                                            extra = f"\nTools: {str(tool_calls_json)[:400]}" if tool_calls_json else ""
                                            p_distill = (
                                                "Distill ONE concise, durable technical/conceptual insight (<= 2 sentences) from this turn.\n"
                                                f"User: {str(u_in)[:300]}\nResponse: {str(resp)[:400]}{extra}"
                                            )
                                            out_d = self._run_blocking_inference(p_distill, {"max_tokens": 160, "temperature": 0.3})
                                            if hasattr(self, "_sanitize_synthesis_output"):
                                                out_d = self._sanitize_synthesis_output(out_d)
                                            return str(out_d or "").strip()
                                        self.semantic_vault.simmer(
                                            model_distill_func=_dmn_distill if do_llm_distill else None,
                                            max_passes=passes,
                                            consolidate_insights=do_consolidate,
                                        )
                                    except Exception:
                                        pass
                                if bool(self.config.get("dmn_step_dream_harvest", False)):
                                    try:
                                        import sys as _sys
                                        from pathlib import Path as _Path
                                        ts_dir = os.path.join(self.script_dir, "Training Station")
                                        if ts_dir not in _sys.path:
                                            _sys.path.insert(0, ts_dir)
                                        from harvesters.dmn_dream_harvester import DmnDreamHarvester
                                        user_dir = self.get_active_user_dir() if hasattr(self, "get_active_user_dir") else self.dirs["System"]
                                        dream_out = _Path(user_dir) / "dmn_runs" / "dream_curriculum.jsonl"
                                        dream_out.parent.mkdir(parents=True, exist_ok=True)
                                        DmnDreamHarvester().export_dream_curriculum(str(dream_out))
                                    except Exception:
                                        pass
                                if getattr(self, "active_persona_level", 3) == 7 and getattr(self, "affect_engine", None) is not None:
                                    try:
                                        self.affect_engine.update_state(dt=1.0, interaction_impulse={"valence": 0.05, "arousal": -0.05})
                                        if hasattr(self, "_save_cecilia_affect_state"):
                                            self._save_cecilia_affect_state()
                                    except Exception:
                                        pass
                                self.process_queue.put({"status": "log_update", "content": f"[DMN] Backbone Optimized: {summary_clean}\n"})
                                last_simmer = now
                            else:
                                # Sanitized-empty summary: back off a full cooldown.
                                last_simmer = now
                        else:
                            # Inference returned nothing / was stopped / DMN toggled
                            # off mid-inference: back off instead of retrying in 60 s.
                            last_simmer = now
                        
                except Exception as e:
                    print(f"[DMN ERROR] Cycle failure: {e}")
            
            # Idle sleep duration
            sleep_dur = 120 if self.state["running"] else 60
            time.sleep(sleep_dur)

    def _reset_multimodal_ui(self):
        self.state["staged_multimodal"] = None
        self.state["processing_queue"] = []
        self.state["processing_multimodal"] = False
        self.btn_video.config(text="[🎥] Video", bg=THEME["button_bg_color"], state="normal")
        
        # Reset staged attachments
        if self.state.get("staged_attachments"):
            for a in list(self.state["staged_attachments"]):
                if "token_frame" in a and a["token_frame"].winfo_exists():
                    a["token_frame"].destroy()
            self.state["staged_attachments"] = []
        if hasattr(self, "attachment_frame") and self.attachment_frame is not None:
            self.attachment_frame.pack_forget()

        # Reset Vision Model if loaded
        if self.current_model_tier and self.current_model_tier.startswith("vision_"):
            self.offload_model()
            
        print("[SYSTEM] Multimodal staging, queue, and vision model cleared.")
        if hasattr(self, 'timeline_frame') and self.timeline_frame is not None and self.timeline_frame.winfo_exists():
            self.timeline_frame.pack_forget()
            if self.timeline_bar is not None:
                self.timeline_bar['value'] = 0
            if self.progress_label is not None:
                self.progress_label.config(text="TIMELINE: 0%", fg="#00ffcc")
        self.set_ui_state()

    def initiate_vision_analysis(self, mode, file_path, user_msg=None):
        """Spawns tactical scout vision worker."""
        if self.state["running"]: return
        
        self.state["processing_multimodal"] = True
        self._set_progress(0)
        
        target_tier = f"vision_{mode}"
        tier = self.current_model_tier
        if self.model is None or (tier is not None and tier != target_tier):
             if not self.model_paths.get(target_tier):
                messagebox.showerror("Error", f"Vision model for {mode} not set!")
                return
             self._log_and_display(f"Switching to Vision Engine ({mode})...")
             self.pending_task = {"type": "vision_standard", "message": user_msg, "staged": {"type": mode, "path": file_path}}
             self.model_swap(target_tier=target_tier)
             return

        # Clear staging attachments from the UI and state now that analysis is starting
        if self.state.get("staged_attachments"):
            for a in list(self.state["staged_attachments"]):
                if a["type"] != "document":
                    if "token_frame" in a and a["token_frame"].winfo_exists():
                        a["token_frame"].destroy()
                    self.state["staged_attachments"].remove(a)
        if hasattr(self, "attachment_frame") and self.attachment_frame is not None:
            if not any(a for a in self.state.get("staged_attachments", []) if a["type"] != "document"):
                self.attachment_frame.pack_forget()

        queue = self.state.get("processing_queue", [])
        if not queue:
            if isinstance(file_path, list):
                queue = list(file_path)
            else:
                queue = [file_path]
        
        self._log_and_display(f"Batch analysis in progress...")
        threading.Thread(target=self._batch_vision_worker, args=(mode, queue, user_msg, False), daemon=True).start()
        ChatbotApp._schedule_queue_poll(self, 100)

    def _batch_vision_worker(self, mode, file_queue, user_msg, is_deep_cook):
        """Sequential batch logic for multi-media processing."""
        import traceback
        try:
            # P-Cores for control logic, but decoding will shift to E-Cores
            set_high_performance_affinity() 
            total_videos = len(file_queue)
            overall_success = False
            for v_idx, video_path in enumerate(file_queue):
                if self.stop_process.is_set(): break
                
                filename = os.path.basename(video_path)
                self.process_queue.put({"status": "thinking_status", "content": f"Processing Media {v_idx+1}/{total_videos}"})
                self.process_queue.put({"status": "log_update", "content": f"\n[BATCH] Processing: {filename}\n"})
                
                # Identify or Generate Segments
                results = []
                segment_results = []
                # Model Validation Check
                if not self.model:
                    self.process_queue.put({"status": "log_update", "content": f"\n[FATAL] Model not initialized. Aborting media {filename}.\n"})
                    continue

                if getattr(self.model, "chat_handler", None) is None:
                    if not self._ensure_chat_handler():
                        self.process_queue.put({"status": "error", "content": f"Vision Projector (.mmproj) missing for {filename}. Cannot process images without a vision projector loaded!"})
                        continue

                if mode == "video":
                    # OVERHAULED VIDEO PROCESSING: Single-pass uniform frame sampling (1 fps, max 60)
                    self.process_queue.put({"status": "thinking_status", "content": "Extracting frames at 1 fps..."})
                    frames = VisionHandler.get_video_sampled_frames(video_path, target_fps=1.0)
                    if not frames:
                        self.process_queue.put({"status": "log_update", "content": f"\n[ERROR] Failed to sample frames from {filename}\n"})
                        continue

                    # Gemma 4 Best Practice: images first, then text instruction
                    prompt_content = []
                    for f in frames:
                        prompt_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{f}"}})

                    # Guide prompt to prevent disclaimers
                    video_prompt = user_msg if user_msg else "Describe the sequence of events and actions in this video."
                    video_prompt = f"[Media Grounding - File: {filename} ({video_path})]\nYou are looking at a sequence of frames sampled from a video at 1 frame per second. {video_prompt}"
                    prompt_content.append({"type": "text", "text": video_prompt})

                    self.process_queue.put({"status": "thinking_status", "content": f"Processing {filename} (single-pass, {len(frames)} frames)..."})
                    
                    # Inference
                    VisionHandler.hygiene_gate(self.model)
                    HardwareProfile.pin_to_p_cores()
                    try:
                        sys_prompt = PERSONA_PROMPTS.get(self.active_persona_level, "You are Serenity.")
                        if self.model_path and "muse" in self.model_path.lower() and "glimmer" in self.model_path.lower():
                            r_str = self.config.get("muse_reasoning_strength", "xhigh")
                            if r_str != "off": sys_prompt += f"\nReasoning strength: {r_str}"
                        stream, _ = self._open_guarded_chat_stream(
                            [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": prompt_content}
                            ],
                            self._get_inference_params(),
                            tier=self.current_model_tier,
                            level=self.active_persona_level,
                        )
                        
                        final_analysis = ""
                        in_thought_ch = False
                        thought_stream_buf = ""
                        self.process_queue.put({"status": "thinking_status", "content": f"Analyzing {filename}..."})
                        for chunk in stream:
                            if self.stop_process.is_set(): break
                            delta = chunk.get('choices', [{}])[0].get('delta', {})
                            content = delta.get('content', '')
                            if not content: continue
                            final_analysis += content
                            
                            lower_c = content.lower()
                            if any(op in lower_c for op in ["<think>", "<thought>", "<|think|>", "<|channel>thought", "<|channel|>analysis", "<|channel|>thought", "to=self"]):
                                in_thought_ch = True
                            
                            if in_thought_ch:
                                thought_stream_buf += content
                                if any(cl in lower_c for cl in ["</think>", "</thought>", "</|think|>", "<channel|>", "<|channel>text", "<|channel>assistant", "<|channel|>final", "<|channel|>text", "to=user"]):
                                    in_thought_ch = False
                                    self.process_queue.put({"status": "thought_stream", "content": thought_stream_buf})
                                    thought_stream_buf = ""
                                else:
                                    self.process_queue.put({"status": "thought_stream", "content": content})
                            else:
                                self.process_queue.put({"status": "streaming", "content": content})

                        if final_analysis:
                            # Split thoughts and answer cleanly to guarantee channel isolation
                            think_log, final_ans = VisionHandler.split_thoughts_and_answer(final_analysis)
                            clean_text_to_save = final_analysis
                            
                            # Save strategic analysis output file
                            output_txt = os.path.splitext(video_path)[0] + "_STRATEGIC_analysis.txt"
                            with open(output_txt, "w", encoding="utf-8") as f:
                                f.write(clean_text_to_save)
                            results.append(output_txt)

                            logs_dir = self.dirs.get("Logs") if hasattr(self, "dirs") else os.path.join(self.script_dir, "Logs")
                            try:
                                os.makedirs(logs_dir, exist_ok=True)
                                with open(os.path.join(logs_dir, "vision_analysis.txt"), "a", encoding="utf-8") as vf:
                                    vf.write(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [{filename} - STRATEGIC]\n{clean_text_to_save}\n")
                            except Exception as vle:
                                print(f"[VISION LOG] Error writing to vision_analysis.txt: {vle}")
                            
                            # Clean answer goes to chat segment results, thoughts go to thought log
                            delivery_ans = final_ans if final_ans.strip() else think_log
                            segment_results.append(f"--- Analysis for {filename} ---\n{delivery_ans}\n")
                            if think_log:
                                self.process_queue.put({"status": "log_update", "content": f"\n--- [THOUGHTS: {filename}] ---\n{think_log}\n"})
                            self.process_queue.put({"status": "thinking_status", "content": f"Analyzed: {filename}"})
                    except Exception as e:
                        print(f"[APEX] Video Error on {filename}: {e}\n{traceback.format_exc()}")
                        self.process_queue.put({"status": "log_update", "content": f"\n[ERROR] Failed to process {filename}: {e}\n"})
                    finally:
                        VisionHandler.hygiene_gate(self.model)
                        HardwareProfile.release_cores()
                elif mode == "multimodal":
                    # Sequential Processing for Images, Audio, and Videos
                    import traceback
                    prompt_content = []
                    
                    self.process_queue.put({"status": "thinking_status", "content": f"Extracting/Chunking {filename}..."})
                    
                    try:
                        HardwareProfile.pin_to_p_cores()
                        
                        target_tier = f"vision_{mode}"
                        ext = os.path.splitext(video_path)[1].lower()
                        
                        # Gemma-4 Auto-Vision & Budget Logic
                        final_user_msg, budget = VisionHandler.prepare_vision_query(user_msg if user_msg else "Analyze this media.")
                        
                        # Dynamic Context Check: 1120 budget requires at least 4k context
                        if budget >= 1120:
                            self._expand_context_config(target_tier, 8192)
                        
                        if ext in ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif']:
                            # Image - Use determined budget
                            b64 = VisionHandler.encode_image(video_path, budget=budget, query=user_msg)
                            if b64:
                                prompt_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
                        elif ext in ['.mp3', '.wav', '.ogg', '.flac', '.m4a']:
                            # Audio -> chunks
                            chunks = VisionHandler.get_audio_chunks(video_path, chunk_length_s=30, max_chunks=30)
                            # Modern Gemma E-series MM-Projector audio injection
                            for i, b64 in enumerate(chunks):
                                prompt_content.append({
                                    "type": "input_audio",
                                    "input_audio": {
                                        "data": b64,
                                        "format": "wav"
                                    }
                                })
                        elif ext in ['.mp4', '.mkv', '.avi', '.mov']:
                            # Video -> sample frames at 1 fps (max 60) with budget & zoom detection
                            is_zoom = any(k in (user_msg or "").lower() for k in ["zoom", "crop", "detail", "card", "suit", "rank"])
                            frames = VisionHandler.get_video_sampled_frames(video_path, target_fps=1.0, budget=budget, zoom=is_zoom)
                            for f in frames:
                                prompt_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{f}"}})
                            
                            # Guide prompt for video frames sequence
                            if final_user_msg:
                                final_user_msg = f"You are looking at a sequence of frames sampled from a video at 1 frame per second. {final_user_msg}"
                                
                        final_user_msg = f"[Media Grounding - File: {filename} ({video_path})]\n{final_user_msg}"
                        prompt_content.append({"type": "text", "text": final_user_msg})
                        
                        self.process_queue.put({"status": "thinking_status", "content": f"Processing {filename} via Multimodal Projector..."})
                        
                        # Apply flash attention hygiene and clear KV for the new file 
                        VisionHandler.hygiene_gate(self.model)
                        
                        sys_prompt = PERSONA_PROMPTS.get(self.active_persona_level, "You are Serenity.")
                        if self.model_path and "muse" in self.model_path.lower() and "glimmer" in self.model_path.lower():
                            r_str = self.config.get("muse_reasoning_strength", "xhigh")
                            if r_str != "off": sys_prompt += f"\nReasoning strength: {r_str}"
                        stream, _ = self._open_guarded_chat_stream(
                            [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": prompt_content}
                            ],
                            self._get_inference_params(),
                            tier=self.current_model_tier,
                            level=self.active_persona_level,
                        )
                        
                        final_analysis = ""
                        in_thought_ch = False
                        thought_stream_buf = ""
                        self.process_queue.put({"status": "thinking_status", "content": f"Analyzing {filename}..."})
                        for chunk in stream:
                            if self.stop_process.is_set(): break
                            delta = chunk.get('choices', [{}])[0].get('delta', {})
                            content = delta.get('content', '')
                            if not content: continue
                            final_analysis += content
                            
                            lower_c = content.lower()
                            if any(op in lower_c for op in ["<think>", "<thought>", "<|think|>", "<|channel>thought", "<|channel|>analysis", "<|channel|>thought", "to=self"]):
                                in_thought_ch = True
                            
                            if in_thought_ch:
                                thought_stream_buf += content
                                if any(cl in lower_c for cl in ["</think>", "</thought>", "</|think|>", "<channel|>", "<|channel>text", "<|channel>assistant", "<|channel|>final", "<|channel|>text", "to=user"]):
                                    in_thought_ch = False
                                    self.process_queue.put({"status": "thought_stream", "content": thought_stream_buf})
                                    thought_stream_buf = ""
                                else:
                                    self.process_queue.put({"status": "thought_stream", "content": content})
                            else:
                                self.process_queue.put({"status": "streaming", "content": content})
                            
                        if final_analysis:
                            # Split thoughts and answer cleanly to guarantee channel isolation
                            think_log, final_ans = VisionHandler.split_thoughts_and_answer(final_analysis)
                            clean_text_to_save = final_analysis

                            output_txt = os.path.splitext(video_path)[0] + "_MULTIMODAL_analysis.txt"
                            with open(output_txt, "w", encoding="utf-8") as f:
                                f.write(clean_text_to_save)
                            results.append(output_txt)

                            logs_dir = self.dirs.get("Logs") if hasattr(self, "dirs") else os.path.join(self.script_dir, "Logs")
                            try:
                                os.makedirs(logs_dir, exist_ok=True)
                                with open(os.path.join(logs_dir, "vision_analysis.txt"), "a", encoding="utf-8") as vf:
                                    vf.write(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [{filename} - MULTIMODAL]\n{clean_text_to_save}\n")
                            except Exception as vle:
                                print(f"[VISION LOG] Error writing to vision_analysis.txt: {vle}")
                            
                            # Clean answer goes to chat segment results, thoughts go to thought log
                            delivery_ans = final_ans if final_ans.strip() else think_log
                            segment_results.append(f"--- Analysis for {filename} ---\n{delivery_ans}\n")
                            if think_log:
                                self.process_queue.put({"status": "log_update", "content": f"\n--- [THOUGHTS: {filename}] ---\n{think_log}\n"})
                            self.process_queue.put({"status": "thinking_status", "content": f"Analyzed: {filename}"})
                        
                    except Exception as e:
                        err_tb = f"[APEX] Multimodal Error on {filename}: {e}\n{traceback.format_exc()}"
                        print(err_tb, file=sys.stderr)
                        self.process_queue.put({"status": "error_log_update", "content": err_tb})
                        self.process_queue.put({"status": "log_update", "content": f"\n[ERROR] Failed to process {filename}: {e}\n"})
                    finally:
                        VisionHandler.hygiene_gate(self.model)
                        HardwareProfile.release_cores()
                
                # Reset progress bar for this video
                self.process_queue.put({"status": "video_progress", "content": 0})

                # --- COMPANION SWAP: The Final Unload ---
                # Before synthesis or batch end, kill the Vision instance to free KV Cache space
                print("[APEX] Companion Swap: Unloading Vision Projector for KV Cache expansion...")
                del self.model
                self.model = None
                import gc
                gc.collect()
                if TORCH_AVAILABLE:
                    try:
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                    except: pass
                time.sleep(1.0) # Breathe

                # GRANDMASTER SYNTHESIS (Requires model reload without projector handler)
                if not self.stop_process.is_set() and results:
                    overall_success = True
                    should_synthesize = is_deep_cook or self.config.get("synthesis_in_tactical_mode", False)
                    
                    if not should_synthesize:
                        # Fallback: If synthesis is skipped, deliver the separated clean response to chat
                        final_msg = ""
                        if len(segment_results) == 1:
                            raw_seg = segment_results[0]
                            # Strip the leading header banner cleanly
                            if raw_seg.startswith("--- Analysis for "):
                                parts = raw_seg.split("---\n", 1)
                                final_msg = parts[1].strip() if len(parts) > 1 else raw_seg.strip()
                            else:
                                final_msg = raw_seg.strip()
                        else:
                            file_list = "\n".join([f"- {os.path.basename(r)}" for r in results])
                            final_msg = f"Processing complete. Full findings are in the Backend Logs (Thoughts) and the respective analysis files:\n\n{file_list}"
                        
                        self.process_queue.put({"status": "success", "content": final_msg})
                        self.process_queue.put({"status": "thinking_status", "content": "[COMPLETE] Analysis finished. Synthesis skipped."})
                    else:
                        self.process_queue.put({"status": "thinking_status", "content": "[PROCESS] Reloading for Final Delivery..."})
                        
                        # Trigger a reload to a standard text tier (or same tier but fresh context)
                        # We use model_swap to reload the core weights WITHOUT the vision projector handler
                        # This fulfills the "Companion Swap" mission.
                        self.pending_task = {"type": "synthesis_finalize", "results": results, "filename": filename, "persona": PERSONA_PROMPTS.get(self.active_persona_level, "")}
                        self.model_swap(target_tier=self.current_model_tier)
                        break # Exit worker; handle success will trigger synthesis
            if not overall_success:
                self.process_queue.put({"status": "error", "content": "No media files were successfully analyzed."})

            if self.state.get("deep_cook_behavior") == "oneshot":
                self.process_queue.put({"status": "vision_oneshot_finish"})

        except Exception as e:
            self.process_queue.put({"status": "error", "content": f"Batch Processing Failed: {str(e)}"})

    def _handle_load_success(self, msg):
        self.state["running"] = False
        
        # --- APEX VRAM EVACUATION ---
        if self.model and self.model != msg["model"]:
            print("[APEX] Evacuating old model VRAM...")
            old = self.model
            self.model = None
            ChatbotApp._close_model_instance(old)
            del old
            ChatbotApp._flush_cuda_gc()

        self.model = msg["model"]
        self.active_persona_level = msg["level"]
        self.loaded_persona_level = msg["level"]
        if "tier" in msg: self.current_model_tier = msg["tier"]
        self.set_ui_state(model_loaded=True, generating=False)
        has_pending = bool(self.pending_task)
        self.load_history(render_active=not has_pending)
        if getattr(self, 'turbo_vec', None):
            lookup_mode = self.config.get("history_lookup_mode", "targeted")
            threading.Thread(
                target=self.turbo_vec.ingest_needed_files, 
                args=(self.model_path, self.active_persona_level, lookup_mode, getattr(self, "vault_manager", None)),
                daemon=True
            ).start()
        self.update_persona_display()
        self._refresh_prompt_profiles()
        self.set_avatar_state("pleased")
        self._log_and_display(f"Loaded {os.path.basename(self.model_path)}")
        if not self.pending_task:
            self.root.after(1500, lambda *args: self.set_avatar_state("listening"))

        if self.pending_task:
            t = self.pending_task; self.pending_task = None
            
            # Render history so the UI isn't empty if we were pending
            if t["type"] in ["chat", "deep_cook", "vision_deep", "vision_standard"]:
                self._render_messages_to_active_chat(self.messages)
                if "message" in t:
                    msg_text = t["message"]
                    if isinstance(msg_text, (tuple, list)) and len(msg_text) > 0:
                        msg_text = msg_text[0]
                    if self.user_input and self.user_input.get("1.0", tk.END).strip() == str(msg_text).strip():
                        self.user_input.delete("1.0", tk.END)
                    self.last_user_message = msg_text
                    self._display_user_message(msg_text)
            
            if t["type"] == "deep_cook": self.send_deep_cook_message(t["message"], True)
            elif t["type"] == "chat": self.send_message(t["message"], True)
            elif t["type"] == "vision_deep": self._execute_vision_deep_cook(t["staged"], t["message"])
            elif t["type"] == "vision_standard": 
                self.initiate_vision_analysis(t["staged"]["type"], t["staged"]["path"], t["message"])
            elif t["type"] == "synthesis_finalize":
                 self.process_queue.put({"status": "thinking_status", "content": "[PROCESS] Finalizing Resolution..."})
                 # MISSION: Execute heavy synthesis in background thread to prevent UI freeze
                 threading.Thread(target=self._synthesis_worker, args=(t,), daemon=True).start()

    def _handle_load_error(self, msg):
        self.state["running"] = False
        ChatbotApp._evacuate_model_vram(self, reason="[APEX] Load failed; evacuating partial VRAM/RAM...")
        self.pending_task = None # Clear pending task to prevent ghost triggers
        self.set_ui_state(model_loaded=False)
        self.set_avatar_state("apologetic")
        messagebox.showerror("Load Error", msg.get("content"))

    def _handle_research_lifecycle(self, msg):
        """Syncs selected-level Deep Cook persona header and top-bar state during autonomous research."""
        running = bool(msg.get("running", False))
        self.state["research_running"] = running
        if not running:
            self.state.pop("active_subagent", None)
        if hasattr(self, "update_persona_display"):
            self.update_persona_display()
        if not running:
            self._revert_status_label()

    def _get_display_persona_level(self) -> int:
        """Return active subagent level if one is running, else active_persona_level (display-only)."""
        st = getattr(self, "state", None)
        sub = st.get("active_subagent") if isinstance(st, dict) else None
        if isinstance(sub, dict) and sub.get("level") not in (None, ""):
            try:
                slvl = int(sub["level"])
                if 1 <= slvl <= 7:
                    return slvl
            except (TypeError, ValueError):
                pass
        try:
            return int(getattr(self, "active_persona_level", 3) or 3)
        except (TypeError, ValueError):
            return 3

    def _update_orch_corner_avatar(self, orch_lvl: Optional[int], display_lvl: Optional[int]) -> None:
        """Render translucent Orchestrator corner avatar overlay in bottom-right of avatar box during subagent runs."""
        rp = getattr(self, "right_panel", None)
        if rp is None or not getattr(rp, "winfo_exists", lambda: False)():
            return
        item = getattr(self, "orch_corner_avatar_item", None)
        if (
            orch_lvl is None
            or display_lvl is None
            or int(orch_lvl) == int(display_lvl)
            or not (isinstance(getattr(self, "state", None), dict) and self.state.get("active_subagent"))
        ):
            if item is not None:
                try:
                    rp.itemconfig(item, state="hidden")
                except Exception:
                    pass
            return
        try:
            olvl = int(orch_lvl)
            fname = "Cecilia_01.png" if olvl == 7 else PERSONA_IDLE_MAP.get(olvl, f"lvl{olvl}_serenity_idle.png")
            if olvl == 6 and not os.path.exists(os.path.join(self.dirs.get("Media", ""), fname)):
                fname = "transcendent_serenity.png"
            media_dir = self.dirs.get("Media", "")
            p = os.path.join(media_dir, fname)
            if not os.path.exists(p) and os.path.isdir(media_dir):
                _by_low = {f.lower(): f for f in os.listdir(media_dir)}
                p = os.path.join(media_dir, _by_low.get(fname.lower(), fname))
            if not os.path.exists(p):
                return
            tw, th = self._get_avatar_target_size()
            cw = max(28, int(tw * 0.28))
            ch = max(28, int(th * 0.28))
            raw = Image.open(p).convert("RGBA")
            fit_img = self._fit_image_aspect(raw, cw, ch).convert("RGBA")
            alpha_band = fit_img.split()[3].point(lambda px: int(px * 0.82))
            fit_img.putalpha(alpha_band)
            self._orch_corner_tk_img = ImageTk.PhotoImage(fit_img)
            w_pan, h_pan = rp.winfo_width(), rp.winfo_height()
            bar_win = getattr(self, "budget_bar_window_item", None)
            scale_ratio = max(getattr(self, "scale_factor", 1.0), getattr(self, "_window_scale_factor", 1.0), 1.0)
            bar_h = max(24, int(24 * scale_ratio)) if bar_win is not None else 0
            log_h = max(10, h_pan // 2 - 20 - (bar_h // 2 if bar_win is not None else 0))
            av_y = (10 + log_h + 4 + bar_h + h_pan) / 2 if bar_win is not None else h_pan * 0.75
            cx = (w_pan / 2) + (tw / 2) - (cw / 2) - 4
            cy = av_y + (th / 2) - (ch / 2) - 4
            if item is None:
                self.orch_corner_avatar_item = rp.create_image(cx, cy, image=self._orch_corner_tk_img, anchor="center", state="normal")
            else:
                rp.coords(item, cx, cy)
                rp.itemconfig(item, image=self._orch_corner_tk_img, state="normal")
            rp.lift(self.orch_corner_avatar_item)
        except Exception:
            pass

    def _refresh_subagent_persona_ui(self, display_lvl: int, orch_lvl: Optional[int] = None) -> None:
        """Refresh borders, persona_name_button, avatar, and corner overlay for active subagent or restored orchestrator."""
        try:
            lvl = max(1, min(7, int(display_lvl)))
        except (TypeError, ValueError):
            lvl = 3
        try:
            from serenity_resources import apply_theme_to_global
            apply_theme_to_global(
                self.config.get("theme", "apex"),
                self.config.get("texture_style", "default"),
                self.config.get("dark_mode", False),
                lvl,
                (getattr(self, "model", None) is not None),
                float(self.config.get("texture_intensity", 1.0)),
                color_overrides=self.config.get("color_overrides", {}),
            )
        except Exception:
            pass
        if hasattr(self, "apply_current_theme"):
            try:
                self.apply_current_theme()
            except Exception:
                pass
        if hasattr(self, "persona_name_button") and self.persona_name_button and getattr(self.persona_name_button, "winfo_exists", lambda: False)():
            try:
                name = PERSONA_DISPLAY_INFO.get(lvl, (f"Lvl {lvl}", ""))[0]
                self.persona_name_button.config(text=name, fg=THERMO_COLORS.get(lvl, THEME.get("electric_blue", "#00bfff")))
            except Exception:
                pass
        if hasattr(self, "set_avatar_state"):
            try:
                is_sub = bool(isinstance(getattr(self, "state", None), dict) and self.state.get("active_subagent"))
                av_state = "thinking" if is_sub else PERSONA_IDLE_MAP.get(lvl, "listening")
                self.set_avatar_state(av_state)
            except Exception:
                pass
        self._update_orch_corner_avatar(orch_lvl, lvl)

    def _handle_subagent_status(self, msg):
        """Updates the status banner, borders, persona button, and avatar when subagents are active/inactive."""
        orch_lvl = getattr(self, "orchestrator_persona_level", None)
        if orch_lvl is None:
            orch_lvl = getattr(self, "active_persona_level", 3)
        if msg.get("active"):
            lvl = msg.get("level", "")
            model_name = msg.get("model", "")
            stage = msg.get("stage", "")
            role = msg.get("role", "")
            cyc = msg.get("cycle", "")
            cook_mode = msg.get("cook_mode", "")
            self.state["active_subagent"] = {
                "level": lvl,
                "model": model_name,
                "stage": stage,
                "role": role,
                "cycle": cyc,
                "cook_mode": cook_mode,
            }
            if stage:
                cyc_lbl = f"C{cyc} • " if cyc else ""
                role_lbl = role or f"Lvl {lvl}"
                banner = f"Subagent: [{cyc_lbl}{stage}] {role_lbl}" + (f" | {model_name}" if model_name else "")
                tip = (
                    f"Active Research Subagent:\n"
                    f"Persona Mode: {cook_mode}\n"
                    f"Stage: {stage} (Lvl {lvl})\n"
                    f"Role: {role_lbl}\n"
                    f"Cycle: {cyc or '-'}\n"
                    f"Model: {model_name or 'Active'}"
                )
            else:
                banner = f"Subagent: Lvl {lvl}, {model_name}" if model_name else f"Subagent: Lvl {lvl}"
                tip = f"Active Subagent Running:\nLevel: {lvl}\nModel: {model_name}"
            self._update_status_label_text(banner, tooltip_text=tip)
            if hasattr(self, 'thinking_display') and self.thinking_display and self.thinking_display.winfo_exists():
                self.thinking_display.update_status(banner)
            try:
                self._refresh_subagent_persona_ui(int(lvl), orch_lvl=orch_lvl)
            except (TypeError, ValueError):
                pass
        else:
            self.state.pop("active_subagent", None)
            self._revert_status_label()
            self._refresh_subagent_persona_ui(int(orch_lvl or 3), orch_lvl=orch_lvl)

    def _handle_subagent_spawn(self, msg):
        """Consume orchestration_manager 'subagent_spawn' lifecycle events."""
        lvl = msg.get("level", "?")
        label = msg.get("label", f"Lvl {lvl}")
        sub_id = msg.get("subagent_id", "")
        if sub_id:
            self.state.setdefault("active_subagents", {})[sub_id] = {"level": lvl, "label": label}
        try:
            self._active_subagent_run_id = int(getattr(self, "_active_subagent_run_id", 0)) + 1
        except Exception:
            self._active_subagent_run_id = 1
        run_id = int(self._active_subagent_run_id)
        self._configure_subrun_tags(run_id)
        self._buffer_subagent_log(f"[{time.strftime('%H:%M:%S')}] ▶ {label}", tag="subagent_hdr")
        self._buffer_subagent_log("[▸ Reasoning]", tag=f"subrun_{run_id}_reason_hdr")
        self._buffer_subagent_log("[▾ Response]", tag=f"subrun_{run_id}_resp_hdr")
        self._update_status_label_text(
            f"Spawning: {label}...",
            tooltip_text=f"Initializing Subagent {label}",
        )

    def _configure_subrun_tags(self, run_id: int):
        """Register per-run collapsible reasoning/response tags in the subagent log."""
        w = getattr(self, "subagent_log", None)
        if w is None or not getattr(w, "winfo_exists", lambda: False)():
            return
        try:
            w.config(state='normal')
            w.tag_config(f"subrun_{run_id}_reason", elide=True)
            w.tag_config(f"subrun_{run_id}_resp", elide=False)
            w.tag_config(f"subrun_{run_id}_reason_hdr", foreground="#7aa2c4", elide=False)
            w.tag_config(f"subrun_{run_id}_resp_hdr", foreground="#7aa2c4", elide=False)
            w.tag_bind(f"subrun_{run_id}_reason_hdr", "<Button-1>", lambda _e, rid=run_id, sec="reason": self._toggle_subrun_collapse(rid, sec))
            w.tag_bind(f"subrun_{run_id}_resp_hdr", "<Button-1>", lambda _e, rid=run_id, sec="resp": self._toggle_subrun_collapse(rid, sec))
            w.config(state='disabled')
        except Exception:
            pass

    def _toggle_subrun_collapse(self, run_id: int, section: str):
        """Toggle elide on a subrun's body section when its header is clicked."""
        w = getattr(self, "subagent_log", None)
        if w is None or not getattr(w, "winfo_exists", lambda: False)():
            return
        try:
            raw = str(w.tag_cget(f"subrun_{run_id}_{section}", "elide") or "").strip()
            cur = raw not in ("", "0")
            w.config(state='normal')
            w.tag_config(f"subrun_{run_id}_{section}", elide=not cur)
            w.config(state='disabled')
        except Exception:
            pass

    def _handle_subagent_stream(self, msg):
        """Streams subagent reasoning/output to the thinking display and collapsible subagent log."""
        chunk = msg.get("chunk", "")
        is_thought = bool(msg.get("is_thought", False))
        run_tag = f"subrun_{getattr(self, '_active_subagent_run_id', 0)}_{'reason' if is_thought else 'resp'}"
        if chunk:
            self._buffer_subagent_log(chunk, tag=run_tag, append_newline=False)
        if self.thinking_display and self.thinking_display.winfo_exists():
            preview = chunk[:40].strip() if len(chunk) > 40 else chunk.strip()
            if preview:
                self.thinking_display.update_status(f"Subagent: {preview}...")

    def _handle_subagent_done(self, msg):
        """Consume orchestration_manager 'subagent_done' lifecycle events."""
        lvl = msg.get("level", "?")
        sub_id = msg.get("subagent_id", "")
        dur = msg.get("duration_ms", 0) / 1000.0
        active = self.state.get("active_subagents")
        if isinstance(active, dict) and sub_id:
            active.pop(sub_id, None)
        self._buffer_subagent_log(f"[{time.strftime('%H:%M:%S')}] ✔ Subagent Lvl {lvl} Finished ({dur:.1f}s)", tag="subagent_hdr")
        self._update_status_label_text(
            f"Subagent Lvl {lvl} Finished ({dur:.1f}s)",
            tooltip_text=f"Completed in {dur:.1f} seconds.",
        )

    def _synthesis_worker(self, task):
        """Background worker for master summary generation."""
        try:
            # Use our GIL-safe helper if possible, or a safer streaming call
            # Since generate_master_summary expects the model object, we'll let it run 
            # but we've already ensured it's in a thread.
            print(f"[SYSTEM] Master synthesis worker started for {len(task['results'])} files.")
            _inf_lock = _gate_for(self)
            if _inf_lock.acquire(timeout=600):
                try:
                    summary = generate_master_summary(task["results"], self.model, task["persona"])
                finally:
                    _inf_lock.release()
            else:
                print("[SYNTHESIS WARNING] Inference lock busy >600s; skipping master synthesis.", flush=True)
                summary = ""
            
            # Push results back to UI thread
            self.process_queue.put({
                "status": "session_finished",
                "user_msg": f"Master Overview: {task.get('filename', 'Session')}",
                "think_log": "",
                "final_answer": f"### 🧠 Master Multimodal Overview\n{self._clean_latex_artifacts(summary)}",
                "is_error": False
            })
            self.process_queue.put({"status": "log_update", "content": f"\n--- MASTER OVERVIEW: {task.get('filename')} ---\n{summary}\n"})
        except Exception as e:
            self.process_queue.put({"status": "error", "content": f"Final Synthesis failed: {e}"})

    def _sanitize_synthesis_output(self, raw_text):
        if not raw_text: return ""

        proto = ChatbotApp._get_model_channel_protocol(getattr(self, "model", None), getattr(self, "model_path", ""))
        closers, _, _ = ChatbotApp._get_protocol_clean_patterns(proto)
        closers = list(closers) + [r'<\|turn>model']
        best_split = -1
        for pattern in closers:
            for match in re.finditer(pattern, raw_text, re.IGNORECASE):
                best_split = max(best_split, match.end())

        if best_split != -1:
            cleaned = raw_text[best_split:]
        else:
            cleaned = raw_text

        # 2. Strip paired thinking/draft/cycle blocks that may be unclosed or embedded
        if proto in ("think_xml", "inkling", "generic"):
            cleaned = re.sub(r'(?si)<think>.*?<\/think>', '', cleaned)
            cleaned = re.sub(r'(?si)<thought>.*?<\/thought>', '', cleaned)
            cleaned = re.sub(r'(?si)<\|think\|>.*?<\/\|think\|>', '', cleaned)
        if proto in ("gemma4", "generic"):
            cleaned = re.sub(r'(?si)<\|channel\|?>thought.*?<channel\|>', '', cleaned)
            cleaned = re.sub(r'(?si)<\|channel\|?>analysis.*?(?:<\|channel\|?>final|<channel\|>|$)', '', cleaned)
        cleaned = re.sub(r'(?si)\[DRAFT\].*?\[\/DRAFT\]', '', cleaned)
        cleaned = re.sub(r'(?si)\[STATUS:[^\]]*\]', '', cleaned)
        cleaned = re.sub(r'(?si)\[CURRENT RANGE:[^\]]*\]', '', cleaned)
        cleaned = re.sub(r'(?si)\[CHRONOLOGICAL PROGRESS LOG[^\]]*\]', '', cleaned)
        cleaned = re.sub(r'(?si)\[TOTAL RESOLUTION\]', '', cleaned)
        cleaned = re.sub(r'(?si)\[COMPLETE\]', '', cleaned)
        cleaned = re.sub(r'(?si)\[CYCLE\s*\d+[^\]]*\]', '', cleaned)
        cleaned = re.sub(r'(?si)<(?:[a-zA-Z_][\w.-]*:)?function_calls?>[\s\S]*?(?:<\/(?:[a-zA-Z_][\w.-]*:)?function_calls?>|$)', '', cleaned)
        cleaned = re.sub(r'(?si)--- Cycle \d+ ---', '', cleaned)

        # 3. Strip residual structural / turn tokens (scoped by protocol so quoted foreign tags survive verbatim)
        _, _, tag_pat = ChatbotApp._get_protocol_clean_patterns(proto)
        cleaned = re.sub(tag_pat, '', cleaned)
        for pat in (
            r'<\|turn>system', r'<\|turn>user', r'<\|turn>model', r'<turn\|>',
            r'to=self', r'to=user', r'to=commentary',
            r'\[DIRECT STRIKE MODE\]:?', r'\[DIRECT STRIKE\]:?', r'\[TASK\]:?',
        ):
            cleaned = re.sub(pat, '', cleaned, flags=re.IGNORECASE)

        # 4. Strip model-generated self-prefix (e.g. "Cecilia:", "**Cecilia:**", "Serenity:") at start of output
        cleaned = re.sub(r'^\s*(?:(?:\*\*|\*|__)(?:Cecilia|Serenity|Assistant|AI):(?:\*\*|\*|__)|(?:\*\*|\*|__)?(?:Cecilia|Serenity|Assistant|AI)(?:\*\*|\*|__)?:\s*)+', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'(?<![a-zA-Z0-9_:\\/])(?:/n)+(?![a-z][a-z0-9_]*)', lambda m: '\n' * (len(m.group(0)) // 2), cleaned)

        return cleaned.strip()

    def _looks_like_thought_only(self, text):
        if not text or not text.strip():
            return True
        clean = text.strip()
        if len(clean) < 10:
            return True
        if re.match(r'(?i)^(thought|analysis|plan|draft|review|reasoning)', clean):
            return True
        if re.search(r'(?i)\b(thought|analysis|plan|draft|review|reasoning|goal|task|variable|step)\b', clean) and len(clean.split()) < 20:
            return True
        return False

    def _perform_final_synthesis(self, user_msg, reasoning_history, skip_critique=True, critique_txt="", prompt_override=None):
        """Shared logic to distill thoughts into a final response."""
        if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
            return ""
        try:
            try: self.set_avatar_state("ecstatic")
            except: pass
            self.process_queue.put({"status": "thinking_status", "content": "Finalizing Response..."})
            is_gemma = "gemma" in (self.model_path or "").lower()
            params = self._get_inference_params()
            critique_part = "" if skip_critique else f"Critique Findings: {critique_txt}\n"
            history_subset = reasoning_history[-10000:] if len(reasoning_history) > 10000 else reasoning_history
            synth_params = dict(params)
            synth_params["max_tokens"] = 4096
            synth_params["chat_template_kwargs"] = {
                "enable_thinking": False,
                "reasoning_effort": "low",
                "reasoning_strength": "off"
            }

            instr_text = prompt_override if prompt_override else "Convert the reasoning above into a direct final response. Speak directly to the user now. Output ONLY the final response."
            final_prompt = (
                f"User Query: {user_msg}\n\n"
                f"Reasoning to convert:\n{history_subset}\n\n"
                f"[ORGANIZED BACKEND THOUGHTS]: {self.state.get('dmn_backbone', {}).get('last_simmer', 'N/A')}\n\n"
                f"{critique_part}{instr_text}"
            )

            self.process_queue.put({"status": "thinking_status", "content": "Refining Response..."})
            persona_instr = PERSONA_PROMPTS.get(self.active_persona_level, "You are Serenity.")
            try:
                from System.system_prompt_editor import resolve_prompt
                _syn_cat = "cecilia" if self.active_persona_level == 7 else "persona"
                _syn_tgt = "core" if self.active_persona_level == 7 else str(self.active_persona_level)
                persona_instr = resolve_prompt(_syn_cat, _syn_tgt, persona_instr, app=self)
            except Exception:
                pass
            synth_sys = (
                f"{persona_instr}\n\n"
                "[TASK]: Convert the provided reasoning history into a direct final response. "
                "Speak directly to the user now. Do not use internal monologue tags or your thought process. "
                "Output ONLY the final response text."
            )
            msgs = [
                {"role": "system", "content": synth_sys if is_gemma else "You are Serenity. Deliver the final response based on the reasoning below."},
                {"role": "user", "content": final_prompt}
            ]
            raw_response = self._run_blocking_inference(msgs, synth_params)

            full_compiled_text = self._sanitize_synthesis_output(raw_response)
            if self._looks_like_thought_only(full_compiled_text):
                self.process_queue.put({"status": "log_update", "content": "[SYNTHESIS WARNING] Initial extraction appears thought-like or too short; using direct-strike fallback.\n"})
                strike_prompt = (
                    f"User Query: {user_msg}\n\n"
                    f"Internal Reasoning Context:\n<thoughts>\n{history_subset[-4000:]}\n</thoughts>\n\n"
                    "Based on the reasoning above, provide a helpful, direct final response to the user. "
                    "Output ONLY the final response text. No tags, no thinking, no explanations of your process."
                )
                strike_sys = (
                    f"{persona_instr}\n"
                    "[DIRECT STRIKE MODE]: Output the final response only."
                ) if is_gemma else "You are Serenity."
                msgs_strike = [
                    {"role": "system", "content": strike_sys},
                    {"role": "user", "content": strike_prompt}
                ]
                strike_raw = self._run_blocking_inference(msgs_strike, synth_params)
                strike_text = self._sanitize_synthesis_output(strike_raw)
                if len(strike_text) > len(full_compiled_text):
                    full_compiled_text = strike_text
                self.process_queue.put({"status": "log_update", "content": "[SYNTHESIS] Direct-strike fallback complete.\n"})

            if full_compiled_text and len(full_compiled_text.strip()) > 5:
                self.process_queue.put({"status": "log_update", "content": "[SYNTHESIS] Final response ready.\n"})
                return full_compiled_text

            return None
        except Exception as e:
            self.process_queue.put({"status": "log_update", "content": f"[SYNTHESIS ERROR] {e}\n"})
            print(f"Synthesis Error: {e}")
            return None

    def _perform_level7_synthesis(self, user_msg, reasoning_history, critique_txt=""):
        """Persona-specific distillation for Cecilia (Level 7)."""
        if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
            return ""
        try:
            from serenity_resources import LEVEL7_SYNTHESIS_SYSTEM_PROMPT
            try:
                from System.system_prompt_editor import resolve_prompt
                _l7_sys = resolve_prompt("cecilia", "synthesis", LEVEL7_SYNTHESIS_SYSTEM_PROMPT, app=self)
            except Exception:
                _l7_sys = LEVEL7_SYNTHESIS_SYSTEM_PROMPT
            self.process_queue.put({"status": "thinking_status", "content": "Cecilia is delivering her truth..."})
            params = self._get_inference_params()
            history_subset = reasoning_history[-10000:] if len(reasoning_history) > 10000 else reasoning_history

            dmn_context = ""
            if hasattr(self, "semantic_vault") and self.semantic_vault:
                nodes = self.semantic_vault.get_grounding_for_prompt(user_msg, limit=6)
                if nodes:
                    lines = [f"- [{n['concept_family']}] {n['insight']}" for n in nodes]
                    dmn_context = "[GROUNDED WORLDVIEW & ESSENCE ANCHORS]:\n" + "\n".join(lines) + "\n\n"
            if not dmn_context:
                backbone = self.state.get("dmn_backbone", {}).get("last_simmer")
                if backbone:
                    dmn_context = f"[ORGANIZED BACKEND THOUGHTS]: {backbone}\n\n"

            critique_part = f"\n[CRITIQUE FINDINGS]: {critique_txt}\n" if critique_txt and critique_txt != "[SKIPPED - EARLY RESOLUTION]" else ""

            final_prompt = (
                f"User Query: {user_msg}\n\n"
                f"{dmn_context}"
                f"Hidden Variables & Reasoning Found:\n{history_subset}\n\n"
                f"{critique_part}"
                "Now, fulfill your role as Cecilia. Deliver the final response to the user. "
                "Output ONLY the final response text without internal thought tags or planning commentary."
            )

            synth_params = dict(params)
            synth_params["max_tokens"] = 4096
            synth_params["chat_template_kwargs"] = {
                "enable_thinking": False,
                "reasoning_effort": "low",
                "reasoning_strength": "off"
            }

            msgs = [
                {"role": "system", "content": _l7_sys},
                {"role": "user", "content": final_prompt}
            ]
            can_stream = "stream_callback" in inspect.signature(self._run_blocking_inference).parameters
            if can_stream:
                demux = _ChatStreamDemux(self.process_queue)
                raw_response = self._run_blocking_inference(msgs, synth_params, stream_callback=demux.feed)
                demux.finish()
            else:
                raw_response = self._run_blocking_inference(msgs, synth_params)

            full_compiled_text = self._sanitize_synthesis_output(raw_response)
            if self._looks_like_thought_only(full_compiled_text):
                self.process_queue.put({"status": "log_update", "content": "[LEVEL7 WARNING] Cecilia output appears thought-like; retrying with more direct instruction.\n"})
                if can_stream:
                    self.process_queue.put({"status": "streaming_replace", "content": ""})
                retry_prompt = (
                    f"User Query: {user_msg}\n\n"
                    f"Hidden Variables & Reasoning Found:\n{history_subset}\n\n"
                    "You are Cecilia. Provide the final answer directly. Do not use any thought tags or analysis. "
                    "Only speak the final response."
                )
                retry_msgs = [
                    {"role": "system", "content": _l7_sys},
                    {"role": "user", "content": retry_prompt}
                ]
                retry_raw = self._run_blocking_inference(retry_msgs, synth_params)
                full_compiled_text = self._sanitize_synthesis_output(retry_raw)
                self.process_queue.put({"status": "log_update", "content": "[LEVEL7] Retry complete.\n"})

            self.process_queue.put({"status": "log_update", "content": "[LEVEL7] Cecilia synthesis complete.\n"})
            return full_compiled_text if full_compiled_text else None
        except Exception as e:
            self.process_queue.put({"status": "log_update", "content": f"[LEVEL7 ERROR] {e}\n"})
            print(f"Cecilia Synthesis Error: {e}")
            return f"Cecilia encountered a truth she couldn't yet speak: {str(e)}"

    def _perform_level6_synthesis(self, user_msg, reasoning_history, critique_txt=""):
        """Dedicated executive synthesis for Serenity Prime (Level 6)."""
        if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
            return ""
        try:
            from serenity_resources import LEVEL6_SYNTHESIS_SYSTEM_PROMPT
            try:
                from System.system_prompt_editor import resolve_prompt
                _l6_sys = resolve_prompt("orchestrator", "lvl6_synthesis", LEVEL6_SYNTHESIS_SYSTEM_PROMPT, app=self)
            except Exception:
                _l6_sys = LEVEL6_SYNTHESIS_SYSTEM_PROMPT
            self.process_queue.put({"status": "thinking_status", "content": "Serenity Prime is synthesizing..."})
            params = self._get_inference_params()
            history_subset = reasoning_history[-10000:] if len(reasoning_history) > 10000 else reasoning_history
            critique_part = f"\n[CRITIQUE FINDINGS]: {critique_txt}\n" if critique_txt and critique_txt != "[SKIPPED - EARLY RESOLUTION]" else ""

            final_prompt = (
                f"User Query: {user_msg}\n\n"
                f"Verified Findings & Reasoning:\n{history_subset}\n\n"
                f"{critique_part}"
                "Deliver the complete, grounded, high-clarity final answer directly as Serenity Prime without internal thought tags."
            )
            synth_params = dict(params)
            synth_params["max_tokens"] = 4096
            synth_params["chat_template_kwargs"] = self._build_chat_template_kwargs(False, "off")
            msgs = [
                {"role": "system", "content": _l6_sys},
                {"role": "user", "content": final_prompt}
            ]
            can_stream = "stream_callback" in inspect.signature(self._run_blocking_inference).parameters
            if can_stream:
                demux = _ChatStreamDemux(self.process_queue)
                raw_response = self._run_blocking_inference(msgs, synth_params, stream_callback=demux.feed)
                demux.finish()
            else:
                raw_response = self._run_blocking_inference(msgs, synth_params)

            full_compiled_text = self._sanitize_synthesis_output(raw_response)
            if self._looks_like_thought_only(full_compiled_text):
                self.process_queue.put({"status": "log_update", "content": "[LEVEL6 WARNING] Output appears thought-like; retrying directly.\n"})
                if can_stream:
                    self.process_queue.put({"status": "streaming_replace", "content": ""})
                retry_msgs = [
                    {"role": "system", "content": _l6_sys},
                    {"role": "user", "content": f"User Query: {user_msg}\n\nVerified Findings:\n{history_subset}\n\nOutput ONLY the final answer directly."}
                ]
                if can_stream:
                    retry_demux = _ChatStreamDemux(self.process_queue)
                    retry_raw = self._run_blocking_inference(retry_msgs, synth_params, stream_callback=retry_demux.feed)
                    retry_demux.finish()
                else:
                    retry_raw = self._run_blocking_inference(retry_msgs, synth_params)
                full_compiled_text = self._sanitize_synthesis_output(retry_raw)

            self.process_queue.put({"status": "log_update", "content": "[LEVEL6] Serenity Prime synthesis complete.\n"})
            return full_compiled_text if full_compiled_text else None
        except Exception as e:
            self.process_queue.put({"status": "log_update", "content": f"[LEVEL6 ERROR] {e}\n"})
            print(f"Level 6 Synthesis Error: {e}")
            return f"Serenity Prime synthesis encountered an error: {str(e)}"

    def _finalize_message(self, user_msg, think_log, final_answer, error=False, halted=False):
        is_halted = bool(halted) or bool(self.state.get("was_halted", False)) or bool(getattr(self, "stop_process", None) and self.stop_process.is_set() is True)
        print(f"[SYSTEM] Finalizing message delivery (Error: {error}, Halted: {is_halted}).")
        if not error and final_answer and isinstance(final_answer, str):
            final_answer = self._sanitize_synthesis_output(final_answer)
        self.state["running"] = False
        self.set_ui_state(model_loaded=True, generating=False)
        if self.thinking_display and self.thinking_display.winfo_exists():
            self.thinking_display.stop()
        
        if self.chat_history is None: return

        hist = self.chat_history
        start_idx = self.state.get("response_start_idx")
        try:
            if "response_start" in hist.mark_names():
                start_idx = hist.index("response_start")
            elif "user_prompt_end" in hist.mark_names():
                start_idx = hist.index("user_prompt_end")
        except Exception:
            pass
        
        if error:
            self._append_to_chat(f"\n\n[System Error]: {final_answer}\n\n", "system")
            self.set_avatar_state("apologetic")
            try:
                with open(self.error_log_file, 'a', encoding='utf-8') as f:
                    f.write(f"\n[{time.strftime('%H:%M:%S')}] [System Error]: {final_answer}\n")
            except: pass
            return

        r_str = str(self.config.get("reasoning_strength", self.config.get("muse_reasoning_strength", "medium"))).lower().strip()
        thinking_enabled = (r_str != "off") and bool(self.config.get("thinking_checkbox", True))
        if not thinking_enabled or not think_log or not str(think_log).strip():
            think_log = ""

        # Seal any open thought proxy dropdown cleanly
        if self.state.get("current_think_block_id"):
            ChatbotApp._handle_thought_close(self)

        # Clean up empty thought button/frame if no thoughts exist
        if not think_log and not self.state.get("thought_streamed"):
            btn = self.state.get("current_think_btn")
            if btn and btn.winfo_exists():
                try: btn.destroy()
                except: pass
            self.state["current_think_btn"] = None
            dd_f = self.state.get("current_dropdown_frame")
            if dd_f and dd_f.winfo_exists():
                try:
                    self.root.update_idletasks()
                    if not dd_f.winfo_children():
                        dd_f.destroy()
                        self.state["current_dropdown_frame"] = None
                except: pass

        render_mode = self.config.get("media_rendering", 2)
        inline_md = bool(self.config.get("inline_markdown", True))
        floor_idx = ChatbotApp._get_chronological_floor(self)
        render_start = start_idx if start_idx else floor_idx
        try:
            if hist.compare(render_start, "<", floor_idx):
                render_start = floor_idx
        except Exception:
            render_start = floor_idx
        lock_scroll, saved_y0, saved_top = self._capture_scroll_anchor(hist)

        # 4 & 5. Atomic Reset & UI Rendering (never delete before last_chronological_end, never relocate thought dropdowns)
        has_tool_mark = bool(self.state.get("tool_calls_rendered")) and ("last_tool_call_end" in hist.mark_names())
        _ui_proto = ChatbotApp._get_model_channel_protocol(getattr(self, "model", None), getattr(self, "model_path", ""))
        if not self.state.get("deep_cook"):
            hist.config(state='normal')
            if think_log and thinking_enabled:
                if self.state.get("thought_streamed"):
                    # Streamed thoughts already reside in chronological proxy dropdown(s)
                    tail_start = floor_idx
                    curr_text = hist.get(tail_start, tk.END).strip()
                    if is_halted:
                        render_start = tail_start
                    else:
                        has_leak = ChatbotApp._has_ui_tag_leak(curr_text, protocol=_ui_proto)
                        if has_leak:
                            try: hist.delete(tail_start, tk.END)
                            except: pass
                            if final_answer:
                                self._append_to_chat(final_answer, "ai")
                        elif final_answer and not (curr_text.endswith(final_answer.strip()[-40:]) if len(final_answer) >= 40 else final_answer.strip() in curr_text):
                            if curr_text:
                                try: hist.delete(tail_start, tk.END)
                                except: pass
                            self._append_to_chat(final_answer, "ai")
                        render_start = tail_start
                else:
                    # Non-streamed fallback: create a collapsed proxy dropdown without wiping chronological blocks
                    if is_halted:
                        render_start = floor_idx
                    else:
                        if has_tool_mark or ("last_chronological_end" in hist.mark_names()):
                            del_start = floor_idx
                            try: hist.delete(del_start, tk.END)
                            except: pass
                        else:
                            if start_idx:
                                try:
                                    if hist.compare(start_idx, "<", floor_idx):
                                        start_idx = floor_idx
                                except Exception:
                                    start_idx = floor_idx
                                curr_rendered = hist.get(start_idx, tk.END).strip()
                                has_leak = ChatbotApp._has_ui_tag_leak(curr_rendered, protocol=_ui_proto)
                                if not self.state.get("response_started") or has_leak:
                                    try: hist.delete(start_idx, tk.END)
                                    except: pass
                            else:
                                start_idx = hist.index(tk.END + "-1c")
                            if not self.state.get("response_started"):
                                hist.insert(tk.END, f"\n\n{self._get_persona_label()}: ", "ai_lead")
                                self.state["response_started"] = True
                    self.chunk_counter = getattr(self, "chunk_counter", 0) + 1
                    bid = f"think_block_{int(time.time() * 1000)}_{self.chunk_counter}"
                    entry = ChatbotApp._create_proxy_dropdown(
                        self,
                        block_id=bid,
                        kind="thought",
                        title="View Thinking Process",
                        fg_color=THEME.get("electric_blue", "#00bfff"),
                        body_tag=bid,
                        initial_text=think_log.strip(),
                        expanded=False,
                    )
                    if not hasattr(self, "thought_dropdown_buttons"):
                        self.thought_dropdown_buttons = []
                    if entry.get("btn"):
                        self.thought_dropdown_buttons.append(entry["btn"])
                    hist.config(state='normal')
                    render_start = hist.index(tk.END + "-1c")
                    if final_answer:
                        self._append_to_chat(final_answer, "ai")
            else:
                # No thoughts
                if not self.state.get("response_started", False):
                    self._display_ai_message(final_answer, is_streaming=False)
                    render_start = floor_idx
                else:
                    tail_start = floor_idx
                    curr_text = hist.get(tail_start, tk.END).strip()
                    if is_halted:
                        render_start = tail_start
                    else:
                        has_leak = ChatbotApp._has_ui_tag_leak(curr_text, protocol=_ui_proto)
                        if has_leak:
                            try:
                                hist.delete(tail_start, tk.END)
                            except: pass
                            if not has_tool_mark and "last_chronological_end" not in hist.mark_names():
                                hist.insert(tk.END, f"\n\n{self._get_persona_label()}: ", "ai_lead")
                            render_start = hist.index(tk.END + "-1c")
                            if final_answer:
                                self._append_to_chat(final_answer, "ai")
                        elif final_answer and not (curr_text.endswith(final_answer.strip()[-40:]) if len(final_answer) >= 40 else final_answer.strip() in curr_text):
                            if curr_text:
                                try:
                                    hist.delete(tail_start, tk.END)
                                except: pass
                                if not has_tool_mark and "last_chronological_end" not in hist.mark_names() and not self.state.get("thought_streamed"):
                                    hist.insert(tk.END, f"\n\n{self._get_persona_label()}: ", "ai_lead")
                            render_start = hist.index(tk.END + "-1c")
                            self._append_to_chat(final_answer, "ai")
                        else:
                            render_start = tail_start
            hist.config(state='disabled')
        else:
            # Deep Cook handling: isolate final answer strictly after all cycle/step/memory dropdown buttons
            hist.config(state='normal')
            ans_start = self.state.get("response_content_start_idx")
            if not self.state.get("response_started", False) or not ans_start:
                self._append_to_chat(f"\n\n{self._get_persona_label()}: ", "ai_lead")
                hist.config(state='normal')
                ans_start = hist.index(tk.END + "-1c")
                self.state["response_content_start_idx"] = ans_start
                self.state["response_started"] = True
                if final_answer:
                    hist.insert(tk.END, f"{final_answer}\n", ("ai",))
            else:
                if final_answer:
                    try:
                        hist.delete(ans_start, tk.END)
                    except Exception:
                        pass
                    hist.insert(tk.END, f"{final_answer}\n", ("ai",))
                else:
                    hist.insert(tk.END, "\n", ("ai",))
            hist.config(state='disabled')
            render_start = ans_start

        # Finalize streamed agentic dropdown if present
        if self.state.get("agentic_streamed"):
            agentic_tag = self.state.get("current_agentic_tag")
            agentic_btn = self.state.get("current_agentic_btn")
            if agentic_tag:
                hist.tag_config(agentic_tag, elide=True)
                if agentic_btn and agentic_btn.winfo_exists():
                    agentic_btn.config(text="[+] View Agentic Actions")
                ranges = hist.tag_ranges(agentic_tag)
                if ranges and len(ranges) >= 2 and render_mode > 0:
                    self._apply_markdown(ranges[0], ranges[-1], (agentic_tag, "md_thought"), is_thought=True)

        hist.config(state='normal')
        render_end = hist.index(tk.END + "-1c")
        if render_mode > 0 and inline_md and render_start:
            self._apply_markdown(render_start, render_end, ("ai",))
        if render_mode > 0 and render_start:
            self._post_process_media(start_idx=render_start)
        
        # Embed RLHF Feedback Widget
        if not error and final_answer:
            try:
                rlhf_frame = tk.Frame(hist, bg=THEME["bg_color"])
                lbl_fb = tk.Label(rlhf_frame, text="Feedback: ", bg=THEME["bg_color"], fg="#666666", font=self.fonts["stats"])
                lbl_fb.pack(side=tk.LEFT)
                
                def _submit_up():
                    btn_up.config(state="disabled", fg="#00ff88")
                    btn_down.config(state="disabled", fg="#555555")
                    self._save_rlhf_log(user_msg, final_answer, 1, comment="")

                def _open_downvote_box():
                    btn_up.config(state="disabled", fg="#555555")
                    btn_down.config(state="disabled", fg="#ff4444")
                    if getattr(rlhf_frame, "_downvote_opened", False):
                        return
                    rlhf_frame._downvote_opened = True
                    comment_holder = tk.Frame(rlhf_frame, bg=THEME["bg_color"])
                    comment_holder.pack(side=tk.LEFT, padx=(6, 0))
                    comment_entry = tk.Entry(
                        comment_holder,
                        width=36,
                        bg=THEME.get("widget_bg_color", "#202020"),
                        fg=THEME.get("fg_color", "#ffffff"),
                        insertbackground=THEME.get("fg_color", "#ffffff"),
                        relief=tk.FLAT,
                        font=self.fonts["stats"],
                    )
                    comment_entry.pack(side=tk.LEFT, padx=(0, 4))

                    def _finalize_downvote(with_comment=True):
                        c_val = comment_entry.get().strip() if with_comment else ""
                        try:
                            comment_holder.destroy()
                        except Exception:
                            pass
                        note = f" ({c_val[:32]}...)" if len(c_val) > 32 else (f" ({c_val})" if c_val else "")
                        tk.Label(
                            rlhf_frame,
                            text=f"Recorded{note}",
                            bg=THEME["bg_color"],
                            fg="#888888",
                            font=self.fonts["stats"],
                        ).pack(side=tk.LEFT, padx=(6, 0))
                        self._save_rlhf_log(user_msg, final_answer, -1, comment=c_val)

                    comment_entry.bind("<Return>", lambda _e=None: _finalize_downvote(True))
                    btn_ok = tk.Button(
                        comment_holder,
                        text="OK",
                        bg=THEME.get("button_bg_color", "#24201c"),
                        fg="#00ff88",
                        relief=tk.FLAT,
                        font=self.fonts["stats"],
                        cursor="hand2",
                        padx=6,
                        command=lambda: _finalize_downvote(True),
                    )
                    btn_cancel = tk.Button(
                        comment_holder,
                        text="✕",
                        bg=THEME.get("button_bg_color", "#24201c"),
                        fg="#aaaaaa",
                        relief=tk.FLAT,
                        font=self.fonts["stats"],
                        cursor="hand2",
                        padx=4,
                        command=lambda: _finalize_downvote(False),
                    )
                    btn_ok.pack(side=tk.LEFT, padx=1)
                    btn_cancel.pack(side=tk.LEFT, padx=1)
                    rlhf_frame._comment_entry = comment_entry
                    rlhf_frame._btn_ok = btn_ok
                    rlhf_frame._btn_cancel = btn_cancel
                    try:
                        comment_entry.focus_set()
                    except Exception:
                        pass

                btn_up = tk.Button(rlhf_frame, text="👍", bg=THEME["bg_color"], fg="#00ff88", activebackground=THEME["widget_bg_color"],
                                   relief=tk.FLAT, font=self.fonts["log"], command=_submit_up)
                btn_down = tk.Button(rlhf_frame, text="👎", bg=THEME["bg_color"], fg="#ff4444", activebackground=THEME["widget_bg_color"],
                                     relief=tk.FLAT, font=self.fonts["log"], command=_open_downvote_box)
                btn_up.pack(side=tk.LEFT, padx=2)
                btn_down.pack(side=tk.LEFT, padx=2)
                rlhf_frame._btn_up = btn_up
                rlhf_frame._btn_down = btn_down
                
                hist.insert(tk.END, "\n", ("ai",))
                hist.window_create(tk.END, window=rlhf_frame)
                hist.insert(tk.END, "\n", ("ai",))
            except Exception as fb_err:
                print(f"[UI] RLHF widget embed error: {fb_err}")

        hist.config(state='disabled')
        self._restore_or_scroll_bottom(hist, lock_scroll, saved_y0, saved_top, target=tk.END)

        # PERSISTENCE (Hardened against memory corruption)
        try:
            saved_answer = final_answer
            if is_halted and not saved_answer and start_idx:
                try:
                    saved_answer = hist.get(start_idx, tk.END).strip()
                except Exception:
                    pass
            self.state["was_halted"] = False
            if not error and user_msg and saved_answer:
                final_answer_history = re.sub(r"\n{3,}", "\n\n", saved_answer.replace("<|file_separator|>", "")).strip()
                is_cecilia_turn = (getattr(self, "active_persona_level", 2) >= 7) or getattr(self, "is_cecilia_active", False)
                ai_entry = {
                    "role": "assistant",
                    "content": str(final_answer_history),
                    "level": getattr(self, "active_persona_level", 3),
                    "persona": "Cecilia" if is_cecilia_turn else "Serenity"
                }
                # Rule #2: persist compact tool-execution receipts with the turn
                # (raw tool outputs stay ephemeral; only digests live in history).
                _turn_trace = list(getattr(self, "_turn_tool_trace", []) or [])
                if _turn_trace:
                    ai_entry["tool_trace"] = _turn_trace
                self._turn_tool_trace = []

                if think_log and isinstance(think_log, str) and think_log.strip():
                    ai_entry["reasoning_content"] = re.sub(r"\n{3,}", "\n\n", str(think_log)).strip()
                self.messages.extend([
                    {"role": "user", "content": re.sub(r"\n{3,}", "\n\n", str(user_msg)).strip()}, 
                    ai_entry
                ])
                if self.config.get("ghost_mode", False):
                    self.messages = self.messages[-4:]
                if self.config.get("history_autosave_mode", "End") == "End":
                    self.save_history()

                # Semantic Vault Ingestion & Affect Feedback Loop (Plan C)
                if getattr(self, "active_persona_level", 3) == 7 and hasattr(self, "semantic_vault") and self.semantic_vault:
                    affect_dict = None
                    if hasattr(self, "affect_engine") and self.affect_engine:
                        impulse = {"valence": 0.0, "arousal": 0.0}
                        low_u = str(user_msg).lower()
                        if any(w in low_u for w in ["good", "great", "excellent", "love", "thanks", "impressive", "brilliant"]):
                            impulse["valence"] += 0.1
                        elif any(w in low_u for w in ["bad", "awful", "stupid", "hate", "fail", "wrong"]):
                            impulse["valence"] -= 0.15
                            impulse["arousal"] += 0.1
                        self.affect_engine.update_state(dt=1.0, interaction_impulse=impulse)
                        self._save_cecilia_affect_state()
                        affect_dict = {
                            "valence": self.affect_engine.state.valence,
                            "arousal": self.affect_engine.state.arousal,
                            "dominance": self.affect_engine.state.dominance
                        }
                        st_post = self.affect_engine.state
                        post_mood = self.affect_engine.derive_dynamic_mood()
                        c_post = self.oversight_controller.confidence_state.confidence_c if getattr(self, "oversight_controller", None) else 0.5
                        self.process_queue.put({
                            "status": "thought_log_update",
                            "content": (
                                f"\n[AFFECT ENGINE STATS (3D PAD+C - Post-Turn Update)]\n"
                                f"  PAD+C Vec  : V={st_post.valence:+.3f} | A={st_post.arousal:+.3f} | D={st_post.dominance:+.3f} | C={c_post:.3f} | Mood: {post_mood}\n"
                            )
                        })

                    # Optional DMN bucket storage for successful tool calls & cleaned reasoning traces.
                    # Gated behind config flags; default chat history stays unpolluted.
                    _tool_calls_json_arg = None
                    _reasoning_trace_arg = None
                    try:
                        _save_tools = bool(self.config.get("dmn_save_tool_traces", False))
                        _save_reason = bool(self.config.get("dmn_save_reasoning_traces", False))
                        if _save_tools or _save_reason:
                            _recs = list(getattr(self, "_dmn_turn_tool_records", []) or [])
                            try:
                                from System.orchestration_manager import drain_dmn_trace_records
                                _recs.extend(drain_dmn_trace_records())
                            except Exception:
                                pass
                            _tool_recs = [r for r in _recs if r.get("kind", "tool_call") == "tool_call" and r.get("ok") is True]
                            _sub_traces = [str(r.get("trace", "")).strip() for r in _recs if r.get("kind") == "reasoning" and r.get("ok") is True]
                            if _save_tools and _tool_recs:
                                _tool_calls_json_arg = json.dumps(_tool_recs[:64], ensure_ascii=False, default=str)
                            if _save_reason:
                                _own_trace = re.sub(r"\n{3,}", "\n\n", str(think_log or "")).strip()
                                _all_traces = ([_own_trace] if _own_trace else []) + [t for t in _sub_traces if t]
                                _reasoning_trace_arg = ("\n\n---\n\n".join(_all_traces)[:12000]) if _all_traces else None
                    except Exception:
                        _tool_calls_json_arg = None
                        _reasoning_trace_arg = None
                    else:
                        # Flags off: drain-and-discard so buffered subagent traces
                        # are never attributed to a later turn.
                        if not (_save_tools or _save_reason):
                            try:
                                from System.orchestration_manager import drain_dmn_trace_records
                                drain_dmn_trace_records()
                            except Exception:
                                pass
                    self.semantic_vault.ingest_interaction(
                        user_input=str(user_msg),
                        thought_stream=str(think_log or ""),
                        final_response=str(final_answer),
                        affect_state=affect_dict,
                        tool_calls_json=_tool_calls_json_arg,
                        reasoning_trace=_reasoning_trace_arg
                    )
                    threading.Thread(target=self.semantic_vault.simmer, daemon=True).start()
        except Exception as e:
            print(f"[SYSTEM] Persistence recovery: {e}")

        try:
            self.set_avatar_state("pleased")
        except: pass
        
        self.state["response_started"] = False
        self.state["response_start_idx"] = None
        self.state["response_content_start_idx"] = None
        self.state["current_visible_segment_start"] = None
        self.state.pop("active_subagent", None)
        self.state["thought_streamed"] = False
        self.state["current_think_block_id"] = None
        self.state["current_think_tag"] = None
        self.state["current_think_btn"] = None
        self.state["agentic_streamed"] = False
        self.state["current_agentic_tag"] = None
        self.state["current_agentic_btn"] = None
        self.state["current_dropdown_frame"] = None
        self.state["current_deep_cook_cyc_tag"] = None
        self.state["tool_calls_rendered"] = False
        self._dmn_turn_tool_records = []
        self.state["thought_stream_lead_cleaned"] = False
        self.text_buffer = ""
        self.thought_stream_buffer = ""
        self.agentic_stream_buffer = ""
        self.root.after(1500, lambda *args: self.set_avatar_state("listening"))

    def _save_rlhf_log(self, prompt, answer, rating, comment=""):
        """Saves user feedback (+1 / -1) into System/rlhf_logs.json and updates DMN/Vault."""
        try:
            p = os.path.join(self.dirs["System"], "rlhf_logs.json")
            logs = []
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    logs = json.load(f)
            clean_comment = str(comment or "").strip()
            entry = {
                "timestamp": datetime.now().isoformat(),
                "persona": getattr(self, "active_persona_level", 1),
                "model": self.config.get("model_path", "unknown"),
                "rating": rating,
                "comment": clean_comment,
                "prompt": prompt,
                "answer": answer[:500] if answer else ""
            }
            logs.append(entry)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(logs, f, indent=2)
            
            # Incorporate with DMN (Level 7 & background memory)
            if "dmn_backbone" in self.state and isinstance(self.state["dmn_backbone"], dict):
                self.state["dmn_backbone"]["last_rlhf_rating"] = rating
                self.state["dmn_backbone"]["total_rlhf_count"] = len(logs)
                self._save_dmn_backbone()

            # Persist downvoted mistake avoidance insight into SemanticVault across all levels
            if rating < 0 and getattr(self, "semantic_vault", None) is not None:
                try:
                    reason = clean_comment if clean_comment else "avoid repeating this response pattern"
                    p_snip = " ".join(str(prompt or "").split())[:120]
                    lesson = f"[RLHF AVOID MISTAKE]: On prompt '{p_snip}', user downvoted response ({reason})."
                    self.semantic_vault.store_insight(
                        lesson,
                        concept_family="rlhf_correction",
                        importance_weight=1.5,
                        dominance_weight=0.9,
                    )
                except Exception as vault_err:
                    print(f"[RLHF VAULT WARNING] {vault_err}")

            print(f"[RLHF] Successfully recorded feedback ({rating}) to {p}")
        except Exception as e:
            print(f"[RLHF ERROR] Failed to save feedback: {e}")

    def _run_self_analysis(self):
        """Gathers system configuration and triggers a self-diagnosis report output to the chat window."""
        try:
            vram_mb = getattr(self, "virtual_vram", 0) or self.state.get("virtual_vram", 0)
            model_p = self.config.get("model_path", "None")
            p_level = getattr(self, "active_persona_level", 1)
            rec_mode = self.config.get("budget_recovery_mode", "wrapup")
            markdown_on = self.config.get("inline_markdown", True)
            k_cache = self.config.get("k_cache_type", "q8_0")
            v_cache = self.config.get("v_cache_type", "q4_0")
            
            diag_report = (
                "### 🩺 **Serenity Configuration Self-Analysis Report**\n\n"
                f"- **Active Model**: `{os.path.basename(model_p)}`\n"
                f"- **Persona Level**: `Level {p_level}`\n"
                f"- **VRAM Target**: `{vram_mb / 1024:.2f} GB`\n"
                f"- **KV Cache Config**: `K: {k_cache} | V: {v_cache}`\n"
                f"- **Thought Budget Recovery**: `{rec_mode.upper()}`\n"
                f"- **Inline Markdown Engine**: `{'Enabled' if markdown_on else 'Disabled'}`\n"
                f"- **DMN Reflection Backbone**: `{self.state.get('dmn_backbone', {}).get('node_count', 0)} nodes active`\n"
                f"- **System Status**: `Operational - All Core Pipelines Nominal`\n"
            )
            
            if self.chat_history:
                self.chat_history.config(state='normal')
                self.chat_history.insert(tk.END, f"\n\n🤖 **Serenity Self-Analysis**: \n", "ai_lead")
                self.chat_history.insert(tk.END, diag_report, "ai")
                self.chat_history.config(state='disabled')
                self.chat_history.see(tk.END)
                if self.config.get("media_rendering", 2) > 0:
                    start_idx = self.chat_history.index(tk.END + f"-{len(diag_report)+20}c")
                    end_idx = self.chat_history.index(tk.END + "-1c")
                    self._apply_markdown(start_idx, end_idx, ("ai",))
            print("[SELF-ANALYSIS] Diagnosis report generated successfully.")
        except Exception as err:
            print(f"[SELF-ANALYSIS ERROR] Failed to run self analysis: {err}")

    def _buffer_text(self, text):
        """Append text to the streaming buffer without prematurely marking response_started before UI header insertion."""
        if not self.state.get("response_started"):
            self.set_avatar_state("explain_wise")
        self.text_buffer += text

    def _update_stats_display(self, stats):
        if not hasattr(self, 'stats_labels') or not self.stats_labels: return
        graph_mode = self.config.get("monitor_graph_mode", False)
        try:
            for k, v in stats.items():
                if k in self.stats_labels:
                    val_str = str(v)
                    if graph_mode and "%" in val_str:
                        try:
                            pct = float(val_str.replace("%", "").strip())
                            bars = int(pct / 10)
                            val_str = f"[{'█' * bars}{'░' * (10 - bars)}] {pct:.0f}%"
                        except Exception: pass
                    elif k in ("Power", "CPU Power") and isinstance(v, (int, float)):
                        val_str = f"{v:.1f}W"
                    self.stats_labels[k].config(text=val_str)
        except: pass

    def apply_text_scale(self, scale_pct=100, persist=True):
        """
        Dynamically adjusts font sizes across all UI components and markdown tags.
        Supports continuous scaling (70% - 250%).
        Incorporates window-responsive factor so fonts grow with window size.
        """
        try:
            scale_pct = max(70, min(250, int(scale_pct)))
        except (ValueError, TypeError):
            scale_pct = 100
        
        user_factor = scale_pct / 100.0
        
        responsive_enabled = True
        offsets = {}
        if hasattr(self, 'config') and self.config:
            responsive_enabled = self.config.get("responsive_font_scaling", True)
            offsets = self.config.get("font_size_offsets", {})
        
        win_factor = getattr(self, '_window_scale_factor', 1.0) if responsive_enabled else 1.0
        
        for k, spec in BASE_FONT_SPECS.items():
            if k in self.fonts:
                base_sz = spec.get("size", 10)
                cat_offset = 0
                if k in ("main", "small", "italic", "large", "bold", "md_bold", "md_italic", "md_bold_italic", "md_quote", "md_strike"):
                    cat_offset = offsets.get("chat", 0)
                elif k in ("md_header", "md_header_1", "md_header_2", "md_header_3"):
                    cat_offset = offsets.get("headers", 0)
                elif k in ("log", "log_bold", "md_code", "md_table", "md_thought", "md_math_inline", "md_math_block"):
                    cat_offset = offsets.get("code_log", 0)
                elif k in ("stats", "stats_bold"):
                    cat_offset = offsets.get("stats", 0)
                elif k in ("ui_button", "ui_label", "ui_small"):
                    cat_offset = offsets.get("ui", 0)
                
                adj_base = max(4, base_sz + cat_offset)
                # Per-font responsiveness: UI fonts scale fully, code/log fonts barely change
                resp = _FONT_WINDOW_RESPONSIVENESS.get(k, 1.0)
                effective_win = 1.0 + resp * (win_factor - 1.0)
                new_sz = max(6, int(round(adj_base * user_factor * effective_win)))
                self.fonts[k].configure(size=new_sz)
        
        # Dynamically scale depth_slider trough and thumb size (Option A)
        if hasattr(self, 'depth_slider') and self.depth_slider:
            try:
                scaled_w = max(15, int(15 * win_factor * user_factor))
                scaled_th = max(28, int(30 * win_factor * user_factor))
                self.depth_slider.config(width=scaled_w, sliderlength=scaled_th)
            except Exception: pass

        if persist and hasattr(self, 'config') and self.config is not None:
            self.config["text_scale"] = scale_pct
            if hasattr(self, 'model_paths'):
                self.save_config()

    @staticmethod
    def _sanitize_font_family(family: Optional[str], is_mono: bool = False) -> str:
        """Replace JIS Yen-glyph fonts that render backslash '\\' as '¥' with clean Latin fonts."""
        default_fam = "Consolas" if is_mono else "Segoe UI"
        fam = str(family or "").strip()
        if not fam:
            return default_fam
        low = fam.lower()
        for jis_pat in ("yu gothic", "yugothic", "ms gothic", "msgothic", "ms mincho", "msmincho", "meiryo"):
            if jis_pat in low:
                return default_fam
        return fam

    def apply_font_family(self, ui_family=None, mono_family=None, persist=True):
        """
        Dynamically adjusts font families across all UI components and markdown tags.
        """
        if ui_family is None and hasattr(self, 'config') and self.config:
            ui_family = self.config.get("ui_font", "Segoe UI")
        if mono_family is None and hasattr(self, 'config') and self.config:
            mono_family = self.config.get("mono_font", "Consolas")
            
        ui_family = self._sanitize_font_family(ui_family, is_mono=False)
        mono_family = self._sanitize_font_family(mono_family, is_mono=True)
        
        mono_keys = {
            "log", "log_bold", "stats", "stats_bold",
            "md_thought", "md_math_inline", "md_math_block", "md_table", "md_code"
        }
        
        for k in self.fonts:
            fam = mono_family if k in mono_keys else ui_family
            try:
                self.fonts[k].configure(family=fam)
            except Exception:
                pass
                
        if hasattr(self, 'config') and self.config is not None:
            if persist or self.config.get("ui_font") != ui_family or self.config.get("mono_font") != mono_family:
                self.config["ui_font"] = ui_family
                self.config["mono_font"] = mono_family
                if persist and hasattr(self, 'model_paths'):
                    self.save_config()

    def zoom_in(self, event=None):
        curr_scale = self.config.get("text_scale", 100) if hasattr(self, 'config') and self.config else 100
        new_scale = min(250, curr_scale + 10)
        self.apply_text_scale(new_scale, persist=True)
        return "break"

    def zoom_out(self, event=None):
        curr_scale = self.config.get("text_scale", 100) if hasattr(self, 'config') and self.config else 100
        new_scale = max(70, curr_scale - 10)
        self.apply_text_scale(new_scale, persist=True)
        return "break"

    def zoom_reset(self, event=None):
        self.apply_text_scale(100, persist=True)
        return "break"

    def _on_root_configure(self, event=None):
        """Debounced handler: recompute font scale on window resize."""
        if event and event.widget != self.root:
            return
        if hasattr(self, '_root_resize_job') and self._root_resize_job:
            self.root.after_cancel(self._root_resize_job)
        self._root_resize_job = self.root.after(150, self._apply_responsive_scale)

    def _on_left_resize(self, event):
        """Dynamic wraplength and persona slider scaling (Option A)."""
        if hasattr(self, 'persona_desc_label') and self.persona_desc_label:
            new_width = event.width - 40
            if new_width > 50:
                self.persona_desc_label.config(wraplength=new_width)
        if hasattr(self, 'depth_slider') and self.depth_slider:
            scale_ratio = max(getattr(self, 'scale_factor', 1.0), getattr(self, '_window_scale_factor', 1.0))
            if scale_ratio <= 0.1:
                scale_ratio = 1.0
            dynamic_len = max(90, min(360, int(event.width * 0.26 * scale_ratio)))
            scaled_w = max(15, int(15 * scale_ratio))
            scaled_th = max(28, int(30 * scale_ratio))
            try:
                self.depth_slider.config(length=dynamic_len, width=scaled_w, sliderlength=scaled_th)
            except Exception: pass

    def _apply_responsive_scale(self):
        """Recompute window-responsive scale factor and re-apply text scale."""
        try:
            w = self.root.winfo_width()
            if w < 100:
                return  # Window not yet mapped
            base_w = 960  # Minimum window width
            ratio = max(1.0, w / base_w)
            # Soft linear growth: at 1920px -> factor ~1.4, at 2560px -> factor ~1.67
            self._window_scale_factor = 1.0 + 0.4 * (ratio - 1.0)
        except Exception:
            self._window_scale_factor = 1.0
        curr_scale = self.config.get("text_scale", 100) if hasattr(self, 'config') and self.config else 100
        self.apply_text_scale(curr_scale, persist=False)

    def update_persona_display(self, val=None):
        if self.depth_slider is None: return
        
        if val is not None:
            lvl = int(val)
            self.active_persona_level = lvl
            self.orchestrator_persona_level = lvl
        else:
            lvl = self.active_persona_level
        
        # --- Level 7 Dynamic Hiding: auto-collapse slider to 6 when moving to standard levels 1-6 (unless show_cecilia_slider is active) ---
        show_cecilia = bool(self.config.get("show_cecilia_slider", False)) if hasattr(self, 'config') and self.config else False
        if lvl <= 6 and self.depth_slider.cget('to') == 7 and not getattr(self, '_setting_slider', False) and not show_cecilia:
            self.depth_slider.config(to=6)
        elif show_cecilia and self.depth_slider.cget('to') != 7:
            self.depth_slider.config(to=7)

        # --- Secret Lore Button Toggle & Auto-Hide ---
        if hasattr(self, 'lore_btn') and self.lore_btn is not None:
            if lvl == 7:
                self.lore_btn.pack(side=tk.LEFT, padx=15)
            else:
                self.lore_btn.pack_forget()

        name, desc = PERSONA_DISPLAY_INFO.get(lvl, ("Unknown", "Invalid"))
        if self.state.get("deep_cook") or self.state.get("research_running"):
            try:
                from System.autonomy_core import get_deep_cook_level_info
                cook_title, _cook_desc = get_deep_cook_level_info(lvl)
                name = f"LVL {lvl}: {cook_title}"
            except Exception:
                try:
                    from serenity_resources import DEEP_COOK_SYSTEM_PROMPTS
                    sys_p = DEEP_COOK_SYSTEM_PROMPTS.get(lvl, "")
                    import re
                    match = re.search(r'in (.*?) mode', sys_p, re.IGNORECASE)
                    if match: name = f"LVL {lvl}: {match.group(1).upper()} MODE"
                    else: name = f"LVL {lvl}: DEEP COOK"
                except Exception:
                    name = f"LVL {lvl}: DEEP COOK"
            if self.state.get("research_running"):
                desc = f"{desc} [Research Active]"

        from serenity_resources import apply_theme_to_global
        apply_theme_to_global(
            self.config.get("theme", "apex"),
            self.config.get("texture_style", "default"),
            self.config.get("dark_mode", False),
            lvl,
            (self.model is not None),
            float(self.config.get("texture_intensity", 1.0)),
            color_overrides=self.config.get("color_overrides", {}),
        )
        self.apply_current_theme()
        
        if hasattr(self, 'persona_name_button') and self.persona_name_button is not None:
            if (self.live_agent_process and self.live_agent_process.poll() is None):
                btn_cmd = lambda l=lvl: self._live_persona_swap(l)
            else:
                btn_cmd = lambda l=lvl: self.model_swap(target_level=l)
            self.persona_name_button.config(text=name, 
                                            fg=THERMO_COLORS.get(lvl, THEME["electric_blue"]), 
                                            command=btn_cmd)
        
        if hasattr(self, 'persona_desc_label') and self.persona_desc_label is not None: 
            self.persona_desc_label.config(text=desc, fg=THEME["electric_blue"], bg=THEME["bg_color"])

        # When offloaded, sync proposed selected model
        if self.model is None and getattr(self, '_status_timer', None) is None:
            self._revert_status_label()

    def _on_persona_label_click(self, e):
        self.state["persona_clicks"] += 1
        if self.state["persona_clicks"] >= 6: 
            self.state["persona_clicks"] = 0
            self._load_secret_model_event()

    def _load_secret_model_event(self, e=None):
        self._log_and_display("Level 7 (Cecilia) Unleashed. Adjust settings or click Begin! to load.")
        self.active_persona_level = 7
        self._setting_slider = True
        self.depth_slider.config(to=7)
        self.depth_slider.set(7)
        self._setting_slider = False
        self.update_persona_display(7)
        if self.config.get("auto_load_on_unleash", False):
            self.model_swap(target_level=7)

    def redirect_logs(self):
        sys.stdout = WidgetLogger(self.thought_log, "stdout")
        sys.stderr = FileAndWidgetLogger(
            self.error_log,
            self.error_log_file,
            "stderr",
            chat_template_handler=lambda txt: self._buffer_log(txt, is_chat_template=True),
        )



    def initialize_app(self):
        self._log_and_display("System Ready. Select a persona to begin.")
        self.set_avatar_state("off")
        
        # Restore persistent sticky persona level and range (max 6 unless level 7 active or unlocked via show_cecilia_slider)
        if hasattr(self, 'depth_slider'):
            show_cecilia = bool(self.config.get("show_cecilia_slider", False)) if hasattr(self, 'config') and self.config else False
            max_lvl = 7 if (self.active_persona_level == 7 or show_cecilia) else 6
            self.depth_slider.config(to=max_lvl)
            self.depth_slider.set(self.active_persona_level)
        
        self.update_persona_display(self.active_persona_level)

    def offload_model(self):
        """Explicitly offloads all model resources and multimodal handlers."""
        if self.model and self.config.get("history_autosave_mode", "End") in ("End", "Close"):
            self.save_history()
        
        # Clear Model and Multimodal Resources
        kvm = getattr(self, "kv_manager", None)
        if kvm is not None and callable(getattr(kvm, "set_tokenizer", None)):
            try:
                kvm.set_tokenizer(None)
            except Exception:
                pass
        old = getattr(self, "model", None)
        self.model = None
        ChatbotApp._close_model_instance(old)
        del old
        self.model_path = ""
        self.messages = []
        self.current_model_tier = None
        
        # Explicitly clear Vision Chat Handler
        if hasattr(self, 'chat_handler'):
            ch = getattr(self, 'chat_handler', None)
            if ch is not None:
                try:
                    if callable(getattr(ch, "close", None)):
                        ch.close()
                except Exception:
                    pass
            self.chat_handler = None
        cch = getattr(self, '_cached_chat_handler', None)
        if cch is not None:
            try:
                if callable(getattr(cch, "close", None)):
                    cch.close()
            except Exception:
                pass
        self._cached_chat_handler = None
            
        # Trigger Hygiene Gate for VRAM Flush
        import gc
        gc.collect()
        if TORCH_AVAILABLE and torch.cuda.is_available():
            try: torch.cuda.empty_cache()
            except: pass
        if VisionHandler is not None:
            VisionHandler.hygiene_gate()
        
        # --- Level 7 Auto-Hide on Offload (unless show_cecilia_slider is active) ---
        show_cecilia = bool(self.config.get("show_cecilia_slider", False)) if hasattr(self, 'config') and self.config else False
        if self.depth_slider.cget('to') == 7 and not show_cecilia:
            self.depth_slider.config(to=6)
            if self.active_persona_level == 7:
                self.depth_slider.set(6)
                self.active_persona_level = 6
        
        self.clear_chat_ui()
        self.set_ui_state(model_loaded=False)
        self.update_persona_display(self.active_persona_level) 
        self._reset_multimodal_ui()
        self.set_avatar_state("off") 
        self._log_and_display("All models offloaded. VRAM Cleared.")

    def _get_conversation_level_pipeline(self):
        """Extracts sequence of persona levels invoked for assistant responses in current conversation."""
        pipeline = []
        if hasattr(self, 'messages') and self.messages:
            for m in self.messages:
                if m.get("role") in ("assistant", "ai") and "level" in m:
                    try:
                        pipeline.append(int(m["level"]))
                    except: pass
        if not pipeline and hasattr(self, 'active_persona_level'):
            pipeline = [self.active_persona_level]
        return pipeline

    def _format_level_pipeline(self, pipeline, mode="All"):
        """
        Formats level pipeline according to user setting:
        - 'All': all unique levels used without repeats (e.g. [4, 6, 2, 3])
        - 'full': full pipeline / stacktrace with repeats (e.g. [4, 6, 2, 3, 2, 4])
        - 'ordered': unique levels in numerical order 1-7 (e.g. [2, 3, 4, 6])
        - 'first': first model/level invoked (e.g. [4])
        - 'last': last model/level invoked (e.g. [4])
        """
        if not pipeline:
            return [getattr(self, 'active_persona_level', 3)]

        mode = str(mode).strip()
        if mode == "full":
            return list(pipeline)
        elif mode == "ordered":
            return sorted(list(set(pipeline)))
        elif mode == "first":
            return [pipeline[0]]
        elif mode == "last":
            return [pipeline[-1]]
        else: # "All" (default: unique in first-seen order)
            seen = set()
            unique = []
            for x in pipeline:
                if x not in seen:
                    seen.add(x)
                    unique.append(x)
            return unique

    @staticmethod
    def _format_levels_condensed(levels):
        """
        Condenses a sequence of level integers:
        - [7, 7, 7, 7, 7, 7, 7, 7] -> "7(8)"
        - [7, 7, 7, 5, 5, 2] -> "7(3), 5(2), 2"
        - [7] -> "7"
        """
        if not levels:
            return ""
        runs = []
        current_lvl = levels[0]
        count = 1
        for lvl in levels[1:]:
            if lvl == current_lvl:
                count += 1
            else:
                runs.append((current_lvl, count))
                current_lvl = lvl
                count = 1
        runs.append((current_lvl, count))

        parts = []
        for lvl, cnt in runs:
            if cnt > 1:
                parts.append(f"{lvl}({cnt})")
            else:
                parts.append(f"{lvl}")
        return ", ".join(parts)

    def get_history_path(self): 
        if not self.model_path: return None
        hist_dir = self.get_user_history_dir()
        model_name = os.path.splitext(os.path.basename(self.model_path))[0]

        pipeline = self._get_conversation_level_pipeline()
        mode = self.config.get("history_level_format", "All")
        formatted = self._format_level_pipeline(pipeline, mode)

        # Keep archive titles and filenames concise, no quantity repeats in filename
        unique_lvls = list(dict.fromkeys(formatted))
        if len(unique_lvls) <= 1:
            lvl = unique_lvls[0] if unique_lvls else (formatted[0] if formatted else self.active_persona_level)
            base = f"{model_name}_lvl{lvl}.history"
        else:
            base = f"{model_name}_lvls{'_'.join(str(x) for x in unique_lvls)}.history"

        p_enc = os.path.join(hist_dir, f"{base}.encz")
        p_jsonz = os.path.join(hist_dir, f"{base}.jsonz")
        if os.path.exists(p_enc): return p_enc
        if os.path.exists(p_jsonz): return p_jsonz
        ext = ".jsonz" if self.get_active_username() in ("Default", "Public") else (".encz" if (hasattr(self, 'vault_manager') and self.vault_manager.is_lock_enabled()) else ".jsonz")
        return os.path.join(hist_dir, f"{base}{ext}")

    @staticmethod
    def _deduplicate_history_messages(msg_list):
        """Removes accidental duplicate consecutive user/assistant turns while preserving dialogue order."""
        if not msg_list:
            return []
        deduped = []
        seen_pairs = set()
        i = 0
        while i < len(msg_list):
            m = msg_list[i]
            if not isinstance(m, dict):
                i += 1
                continue
            role = m.get("role", "")
            content = str(m.get("content", "")).strip()
            if deduped and deduped[-1].get("role") == role and str(deduped[-1].get("content", "")).strip() == content:
                i += 1
                continue
            if role == "user" and i + 1 < len(msg_list) and msg_list[i + 1].get("role") in ("assistant", "ai"):
                pair_key = (content, str(msg_list[i + 1].get("content", "")).strip())
                if pair_key in seen_pairs:
                    i += 2
                    continue
                seen_pairs.add(pair_key)
            deduped.append(m)
            i += 1
        return deduped

    def save_history(self):
        if self.config.get("ghost_mode", False):
            return
        if not (path := self.get_history_path()) or not self.messages: return
        try:
            self.messages = self._deduplicate_history_messages(self.messages)
            old_path = getattr(self, "_active_session_history_path", None)
            session_started_fresh = getattr(self, "_session_started_fresh", False)

            # If saving to an existing archive file of the exact same level pipeline, merge without repeating prompts
            msgs_to_write = list(self.messages)
            if os.path.exists(path) and (old_path is None or old_path == path):
                try:
                    if hasattr(self, 'vault_manager'):
                        existing_msgs = self.vault_manager.read_history_messages(path)
                    else:
                        with open(path, 'rb') as rf:
                            existing_msgs = json.loads(safe_zlib_decompress(rf.read()).decode('utf-8'))
                    if isinstance(existing_msgs, list) and existing_msgs:
                        msgs_to_write = self._deduplicate_history_messages(existing_msgs + self.messages)
                except Exception:
                    pass

            if hasattr(self, 'vault_manager'):
                self.vault_manager.write_history_messages(path, msgs_to_write)
            else:
                with open(path, 'wb') as f:
                    f.write(zlib.compress(json.dumps(msgs_to_write).encode('utf-8')))

            # Only remove old_path if it was created during this active session's pipeline evolution
            if old_path and old_path != path and os.path.exists(old_path) and session_started_fresh:
                try: os.remove(old_path)
                except: pass
            self._active_session_history_path = path
            self._session_started_fresh = True
        except Exception as e:
            print(f"History save error: {e}", file=sys.stderr)

    def _render_messages_to_active_chat(self, msg_list, visible_limit=None):
        """Renders recent prompt and AI responses inline in the active chat view (virtualized window)."""
        hist = self.chat_history
        if hist is None: return
        full_list = list(msg_list or [])
        self._active_full_msg_list = full_list
        if visible_limit is None:
            base_lim = max(20, min(200, int(self.config.get("ui_visible_turns", 30) or 30)))
            vis_n = base_lim
        else:
            vis_n = max(20, int(visible_limit))
        hidden_count = max(0, len(full_list) - vis_n)
        render_slice = full_list[-vis_n:] if hidden_count > 0 else full_list

        hist.config(state='normal')
        hist.delete('1.0', tk.END)
        if hidden_count > 0:
            hist.tag_configure("load_older_link", foreground=THEME.get("electric_blue", "#00d4ff"), underline=True)
            def _load_older_cb(_e=None, next_lim=vis_n + 30):
                self._render_messages_to_active_chat(self._active_full_msg_list, visible_limit=next_lim)
            hist.tag_bind("load_older_link", "<Button-1>", _load_older_cb)
            hist.insert(tk.END, f"⬆ Load older turns ({hidden_count} hidden)\n\n", ("system", "load_older_link"))
        for m in render_slice:
            # _apply_markdown / proxy dropdowns may leave the widget disabled;
            # re-enable before every message so inserts never silently drop.
            hist.config(state='normal')
            role = m.get('role', '')
            content = m.get('content', '')
            if isinstance(content, list):
                text_parts = [p.get("text", "") if isinstance(p, dict) and p.get("type") == "text" else str(p) for p in content]
                content_str = " ".join(text_parts)
            else:
                content_str = str(content)
            content_str = re.sub(r"\n{3,}", "\n\n", content_str).strip()
            
            if role == 'user':
                s_idx = hist.index(tk.END + "-1c")
                hist.insert(tk.END, f"\nPrompt: {content_str}\n", ("user",))
                e_idx = hist.index(tk.END + "-1c")
                if self.config.get("media_rendering", 2) > 0 and self.config.get("format_prompts_markdown", False):
                    self._apply_markdown(s_idx, e_idx, ("user",))
            elif role == 'assistant':
                s_idx = hist.index(tk.END + "-1c")
                hist.insert(tk.END, f"\n\n{self._get_message_persona_label(m, file_path=getattr(self, '_active_session_history_path', None))}: ", ("ai_lead",))

                # Rule #2: collapsed inline tool-trace receipt pill (above reply).
                _tt = m.get('tool_trace')
                if isinstance(_tt, list) and _tt:
                    self.chunk_counter = getattr(self, "chunk_counter", 0) + 1
                    _tt_bid = f"hist_tooltrace_{int(time.time() * 1000)}_{self.chunk_counter}"
                    _tt_ms = sum(int(e.get("ms") or 0) for e in _tt if isinstance(e, dict))
                    _tt_n = len(_tt)
                    self._create_proxy_dropdown(
                        block_id=_tt_bid,
                        kind="tool_trace",
                        title=f"{_tt_n} tool call{'s' if _tt_n != 1 else ''} ({_tt_ms / 1000:.1f}s)",
                        fg_color=THEME.get("electric_blue", "#00bfff"),
                        body_tag=_tt_bid,
                        initial_text=format_receipt_block(_tt),
                        expanded=False,
                    )
                    hist.config(state='normal')

                think_content = m.get('reasoning_content') or m.get('think_log')
                if think_content and isinstance(think_content, str) and think_content.strip():
                    self.chunk_counter = getattr(self, "chunk_counter", 0) + 1
                    bid = f"hist_think_{int(time.time() * 1000)}_{self.chunk_counter}"
                    self._create_proxy_dropdown(
                        block_id=bid,
                        kind="thought",
                        title="View Thinking Process",
                        fg_color=THEME.get("electric_blue", "#00bfff"),
                        body_tag=bid,
                        initial_text=think_content.strip(),
                        expanded=False,
                    )
                    hist.config(state='normal')

                ans_start = hist.index(tk.END + "-1c")
                hist.insert(tk.END, f"{content_str}\n", ("ai",))
                e_idx = hist.index(tk.END + "-1c")
                if self.config.get("media_rendering", 2) > 0 and self.config.get("inline_markdown", True):
                    self._apply_markdown(ans_start, e_idx, ("ai",))
        hist.config(state='disabled')
        hist.see(tk.END)
        self._user_scrolled_up = False

    def load_history(self, render_active=True):
        # Default profile starts fresh on every app load
        if not getattr(self, '_initial_history_loaded', False) and self.get_active_username() == "Default":
            self._initial_history_loaded = True
            self.messages = []
            self.clear_chat_ui()
            return

        self._initial_history_loaded = True

        usage = self.config.get("history_usage", "all")
        if usage == "off":
            self.messages = []
            self.clear_chat_ui()
            return

        is_ghost = self.config.get("ghost_mode", False)
        if is_ghost:
            # Ghost mode: retain 2 replies (4 messages) in memory for context
            self.messages = self.messages[-4:] if hasattr(self, 'messages') and self.messages else []
            if render_active:
                self._render_messages_to_active_chat(self.messages)
            return
        if usage == "current_window":
            if self.messages:
                if render_active:
                    self._render_messages_to_active_chat(self.messages)
                return
            self.clear_chat_ui()
            return

        self.messages = []
        self.clear_chat_ui()
        
        self.past_history_view.config(state='normal')
        self.past_history_view.delete('1.0', tk.END)
        self.past_history_view.config(state='disabled')
        
        if (path := self.get_history_path()) and os.path.exists(path):
            try:
                if hasattr(self, 'vault_manager'):
                    self.messages = self.vault_manager.read_history_messages(path)
                else:
                    with open(path, 'rb') as f: 
                        self.messages = json.loads(safe_zlib_decompress(f.read()).decode('utf-8'))
                
                if self.messages and self.messages[-1].get('role') == 'user': 
                    self.messages.pop()
                
                self.past_history_view.config(state='normal')
                for m in self.messages: 
                    who = "You" if m['role'] == 'user' else self._get_message_persona_label(m, file_path=path)
                    tag = "user" if m['role'] == 'user' else "ai"

                    entry = f"{who}: {m['content']}\n{'-'*50}\n\n"
                    self.past_history_view.insert(tk.END, entry, (tag,))
                
                self.past_history_view.config(state='disabled')
                self.past_history_view.yview_moveto(1.0)
                # Keep past history in Archive tab and start active session messages fresh
                # so switching levels does not clone old single-level prompts into new multi-level files
                self._archived_history_messages = list(self.messages)
                self.messages = []
                self._active_session_history_path = None
                self._session_started_fresh = False
                self.clear_chat_ui()
                self._log_and_display("Archive Updated.")
            except PermissionError:
                self._log_and_display("Archive is encrypted. Unlock vault to access.")
            except: 
                self._log_and_display("Archive load failed.")

    def on_closing(self):
        try:
            pos = self._get_current_sash_pos()
            if pos and pos > 50:
                self.config['sash_pos'] = pos
            self.save_config()
        except Exception:
            pass
        self.state["running"] = False
        self.stop_process.set()
        if getattr(self, "network_watchdog", None) is not None:
            try:
                self.network_watchdog.stop(timeout=1.5)
            except Exception:
                pass
        if getattr(self, "p2p_http_server", None) is not None:
            try:
                self.p2p_http_server.stop(timeout=1.5)
            except Exception:
                pass
        if self.model and self.config.get("history_autosave_mode", "End") in ("End", "Close"):
            self.save_history()
        ChatbotApp._evacuate_model_vram(self, reason="[APEX] Shutting down; evacuating VRAM/RAM...")
        if self.live_agent_process: self.live_agent_process.terminate()
        if SYSTEM_MONITOR_LOADED: 
            try: nvidia_ml.nvmlShutdown()
            except: pass
        self.root.destroy()
        
    def load_params(self, tier):
        """Loads tier-specific inference parameters, auto-populating params.json if missing."""
        params_files = [f"params_{tier}.json", "params.json"]
        loaded = False
        
        for p_file in params_files:
            path = os.path.join(self.dirs["System"], p_file)
            if os.path.exists(path):
                try: 
                    with open(path, "r", encoding="utf-8") as f: 
                        data = json.load(f)
                    if isinstance(data, dict) and data:
                        self.params = data
                        print(f"[APEX] Loaded inference overrides from: {p_file}")
                        loaded = True
                        break
                except Exception as e:
                    print(f"Warning: Failed to load {p_file}: {e}")
        
        if not loaded:
            stops = [s.strip() for s in self.stop_strings_config.get(tier, "").split(",") if s.strip()]
            for st in ["<turn|>", "<|turn>", "<|end_of_turn|>", "<eos>", "<|im_end|>", "<|eot_id|>", "You:", "Serenity:"]:
                if st not in stops:
                    stops.append(st)
            
            default_params = {
                "stop": stops,
                "temperature": self.temp_config.get(tier, 0.8),
                "min_p": self.min_p_config.get(tier, 0.05),
                "repeat_penalty": self.repeat_penalty_config.get(tier, 1.0),
                "presence_penalty": self.presence_penalty_config.get(tier, 0.0),
                "frequency_penalty": self.frequency_penalty_config.get(tier, 0.0),
                "top_k": self.top_k_config.get(tier, 64),
                "top_p": self.top_p_config.get(tier, 0.95),
                "dry_multiplier": 0.0,
                "disable_fim_autoswap": True
            }
            default_path = os.path.join(self.dirs["System"], "params.json")
            try:
                with open(default_path, "w", encoding="utf-8") as f:
                    json.dump(default_params, f, indent=2)
                self.params = default_params
                print(f"[APEX] Populated default params.json for tier: {tier}")
            except Exception as e:
                self.params = default_params
                print(f"[APEX] Warning: Could not write params.json: {e}")

    def _get_avatar_target_size(self):
        """Calculates dynamic target dimensions to scale avatar into available right panel canvas space."""
        w, h = 350, 350
        try:
            if hasattr(self, 'right_panel') and self.right_panel and self.right_panel.winfo_exists():
                rw = self.right_panel.winfo_width()
                rh = self.right_panel.winfo_height()
                if rw <= 1:
                    try: rw = int(self.right_panel.cget("width"))
                    except: pass
                if rh <= 1:
                    try: rh = int(self.right_panel.cget("height"))
                    except: pass
                if rw > 50 and rh > 50:
                    w = max(300, rw - 24)
                    h = max(300, int(rh * 0.48))
        except Exception: pass
        return w, h

    def _fit_image_aspect(self, img, target_w=350, target_h=350):
        orig_w, orig_h = img.size
        ratio = min(target_w / float(orig_w), target_h / float(orig_h))
        new_w = max(1, int(orig_w * ratio))
        new_h = max(1, int(orig_h * ratio))
        return img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    def load_all_images(self):
        w, h = self._get_avatar_target_size()

        if not os.path.isdir(self.dirs['Media']):
             messagebox.showwarning("Missing Assets", f"Media folder not found at:\n{self.dirs['Media']}\nAvatar will not display.")
             return

        for state, fname in AVATAR_FILENAMES.items():
            try:
                p = os.path.join(self.dirs["Media"], fname)
                if os.path.exists(p):
                    raw = Image.open(p)
                    self.avatar_pil_images[state] = raw
                    img = self._fit_image_aspect(raw, w, h)
                    self.avatar_states[state] = ImageTk.PhotoImage(img)
                    #print(f"Loaded: {fname}")
            except Exception as e: print(f"Error loading {fname}: {e}")
            
        if not self.avatar_states:
             messagebox.showinfo("Assets Missing", "No avatar images found in Media folder.\nUsing text fallback.")
             
        self.set_avatar_state("off")

    def _set_prefill_avatar_state(self):
        """Sets prefill avatar according to active persona level (Option B)."""
        lvl = getattr(self, "active_persona_level", 3)
        if lvl == 6:
            self.set_avatar_state("meditating")
        elif lvl == 7:
            self.set_avatar_state("cecilia_alt")
        else:
            self.set_avatar_state("thinking")

    def set_avatar_state(self, state):
        if not self.right_panel: return
        if getattr(self, 'ecstatic_timer_id', None) is not None:
            try: self.root.after_cancel(self.ecstatic_timer_id)
            except: pass
            self.ecstatic_timer_id = None
        self.state["avatar_current"] = state 
        target_w, target_h = self._get_avatar_target_size()
        self._current_avatar_dim = (target_w // 20, target_h // 20)
        
        # --- MISSION: Force Cecilia for Level 7 ---
        disp_lvl = self._get_display_persona_level() if hasattr(self, "_get_display_persona_level") else self.active_persona_level
        if disp_lvl == 7:
            fname = "Cecilia_01.png"
            p = os.path.join(self.dirs["Media"], fname)
            if os.path.exists(p):
                try:
                    # Clean up idle timers to prevent state flickering
                    if getattr(self, 'idle_timer_id', None) is not None: 
                        self.root.after_cancel(self.idle_timer_id)
                        self.idle_timer_id = None
                    
                    raw = self.avatar_pil_images.get("cecilia_alt")
                    if raw is None:
                        raw = Image.open(p)
                        self.avatar_pil_images["cecilia_alt"] = raw
                    img = self._fit_image_aspect(raw, target_w, target_h)
                    self.tmp_img = ImageTk.PhotoImage(img)
                    self.right_panel.itemconfig(self.avatar_image_item, state='normal', image=self.tmp_img)
                    self.right_panel.itemconfig(self.avatar_text_item, state='hidden')
                    return # Mission Accomplished: Cecilia is absolute.
                except Exception as e:
                    print(f"[UI] Cecilia load error: {e}")

        if getattr(self, 'idle_timer_id', None) is not None: 
            self.root.after_cancel(self.idle_timer_id)
            self.idle_timer_id = None
        
        mapping = {
            "off": "serenity_off.png",
            "thinking": "serenity_thinking.png",
            "pondering": "serenity_pondering.png",
            "pleased": "serenity_pleased.png",
            "listening": "serenity_greeting.png",
            "confused": "serenity_confused.png",
            "frustrated": "serenity_frustrated.png" if os.path.exists(os.path.join(self.dirs.get("Media", ""), "serenity_frustrated.png")) else "serenity_confused.png",
            "deep_think": "The_Wise_Listener.png",
            "subdued": "subdued_serenity.png",
            "ecstatic": "serenity_ecstatic.png",
            "idea": "serenity_idea.png",
            "apologetic": "sorry_serenity.png",
            "explain_direct": "explain_direct.png",
            "explain_wise": "explain_wise.png",
            "dmn_lvl1": "lvl1_galaxy.jpg",
            "dmn_lvl2": "lvl2_galaxy.jpg",
            "dmn_lvl3": "lvl3_galaxy.jpg",
            "dmn_lvl4": "lvl4_galaxy.jpg",
            "dmn_lvl5": "lvl5_galaxy.jpg",
            "dmn_lvl6": "lvl6_galaxy.jpg",
            "meditating": "Meditating_Serenity.png",
            "transcendent": "transcendent_serenity.png",
            "idle_lvl7": "transcendent_serenity.png",
            "cecilia_alt": "Cecilia_01.png"
        }
        
        fname = mapping.get(state)
        if not fname:
            disp_lvl = self._get_display_persona_level() if hasattr(self, "_get_display_persona_level") else self.active_persona_level
            fname = f"lvl{disp_lvl}_serenity_idle.png"
        
        raw_img = self.avatar_pil_images.get(state)
        if raw_img is not None:
            try:
                img = self._fit_image_aspect(raw_img, target_w, target_h)
                self.tmp_img = ImageTk.PhotoImage(img)
                self.avatar_states[state] = self.tmp_img
                self.right_panel.itemconfig(self.avatar_image_item, state='normal', image=self.tmp_img)
                self.right_panel.itemconfig(self.avatar_text_item, state='hidden')
            except Exception as e:
                print(f"[UI] Avatar render error: {e}")
        elif state in self.avatar_states: 
             self.right_panel.itemconfig(self.avatar_image_item, state='normal', image=self.avatar_states[state])
             self.right_panel.itemconfig(self.avatar_text_item, state='hidden')
        else:
            p = os.path.join(self.dirs["Media"], fname)
            if os.path.exists(p):
                try:
                    raw = Image.open(p)
                    self.avatar_pil_images[state] = raw
                    img = self._fit_image_aspect(raw, target_w, target_h)
                    self.tmp_img = ImageTk.PhotoImage(img)
                    self.avatar_states[state] = self.tmp_img
                    self.right_panel.itemconfig(self.avatar_image_item, state='normal', image=self.tmp_img)
                    self.right_panel.itemconfig(self.avatar_text_item, state='hidden')
                except Exception as e:
                    print(f"Avatar load error: {e}")

        # Track DMN State entry/exit
        if str(state).startswith("dmn"):
            self.state["dmn_active"] = True
            if not self.state.get("dmn_entry_time"):
                self.state["dmn_entry_time"] = time.time()
            stop_ev = self.state.get("dmn_training_stop")
            if isinstance(stop_ev, threading.Event):
                stop_ev.clear()
            _raw_dm = str(self.config.get("dmn_mode", "dmn") or "dmn").strip().lower()
            _cl_on = self.config.get("dmn_enabled", True) and (_raw_dm == "closed_loop" or (_raw_dm in ("dmn", "simmer", "classic") and bool(self.config.get("dmn_step_closed_loop", False))))
            if _cl_on and not self.state.get("running"):
                t = self.state.get("dmn_training_thread")
                if t is None or not t.is_alive():
                    t = threading.Thread(target=self._run_dmn_closed_loop_tick, daemon=True)
                    self.state["dmn_training_thread"] = t
                    t.start()
        else:
            self.state["dmn_active"] = False
            self.state["dmn_entry_time"] = None
            stop_ev = self.state.get("dmn_training_stop")
            if isinstance(stop_ev, threading.Event):
                stop_ev.set()

        if state == "ecstatic":
            self.ecstatic_timer_id = self.root.after(4500, self._revert_ecstatic_avatar)
        elif state == "listening": 
            if getattr(self, "idle_timer_id", None) is not None:
                self.root.after_cancel(self.idle_timer_id)
                self.idle_timer_id = None
            self.idle_timer_id = self.root.after(3000, lambda *args: self._set_persona_idle_state())
        elif state in PERSONA_IDLE_MAP.values() or state in ["idle_lvl1", "idle_lvl2", "idle_lvl3", "idle_lvl4", "idle_lvl5", "idle_lvl6", "idle_lvl7", "transcendent"]:
            if getattr(self, "idle_timer_id", None) is not None:
                self.root.after_cancel(self.idle_timer_id)
                self.idle_timer_id = None
            timeout_sec = self._parse_dmn_timeout_sec()
            if timeout_sec > 0:
                def _on_dmn_idle_timeout():
                    if self.state.get("xmemory_active"):
                        self.set_avatar_state(f"dmn_lvl{self.active_persona_level}")
                        return
                    if self.config.get("dmn_enabled", True) and self.model and not self.state.get("running"):
                        self.state["xmemory_active"] = True
                        _started = self._start_dmn_pondering_thread()
                        _cur = getattr(self, "_dmn_thread", None)
                        if _started or (_cur is not None and _cur.is_alive()):
                            self.set_avatar_state(f"dmn_lvl{self.active_persona_level}")
                        else:
                            self.state["xmemory_active"] = False
                    # Else: model busy / DMN disabled -> leave idle avatar; the
                    # next listening/idle transition re-arms the timer.
                self.idle_timer_id = self.root.after(timeout_sec * 1000, _on_dmn_idle_timeout)

    def _revert_ecstatic_avatar(self):
        """Auto-reverts ecstatic avatar state to listening/idle after 4.5s."""
        self.ecstatic_timer_id = None
        if self.state.get("avatar_current") == "ecstatic":
            self.set_avatar_state("listening")

    def _parse_dmn_timeout_sec(self):
        if not self.config.get("dmn_enabled", True):
            return 0
        if str(self.config.get("dmn_mode", "dmn") or "dmn").strip().lower() == "off":
            return 0
        val = self.config.get("dmn_timeout", "05:00")
        if isinstance(val, bool):
            return 0
        if isinstance(val, (int, float)):
            return int(val) if val > 0 else 0
        s = str(val).strip().lower()
        if s in ("off", "0", "00:00", "none", "disabled", "false", ""):
            return 0
        try:
            parts = [int(p) for p in s.split(":")] if ":" in s else [int(float(s))]
            if not parts or any(p < 0 for p in parts):
                return 0
            # mm:ss or hh:mm:ss; rightmost component is seconds, each step x60.
            total = sum(p * (60 ** i) for i, p in enumerate(reversed(parts)))
            return total if total > 0 else 0
        except (ValueError, OverflowError):
            return 300

    def _set_persona_idle_state(self):
        if self.state.get("avatar_current") == "listening":
            idle_state = PERSONA_IDLE_MAP.get(self.active_persona_level, "listening")
            if idle_state != "listening":
                self.set_avatar_state(idle_state)

    def _position_canvas_elements(self):
        try:
            canvas_r = self.right_panel
            if canvas_r is None or not canvas_r.winfo_exists(): return
            w, h = canvas_r.winfo_width(), canvas_r.winfo_height()
            if w > 1 and h > 1:
                scale_ratio = max(
                    getattr(self, "scale_factor", 1.0),
                    getattr(self, "_window_scale_factor", 1.0),
                    float(self.config.get("text_scale", 100) or 100) / 100.0,
                )
                bar_win = getattr(self, "budget_bar_window_item", None)
                bar_h = max(24, int(24 * scale_ratio)) if bar_win is not None else 0
                log_h = max(10, h // 2 - 20 - (bar_h // 2 if bar_win is not None else 0))

                log_win = self.log_window_item
                if log_win is not None:
                    canvas_r.coords(log_win, w / 2, 10 + log_h / 2)
                    canvas_r.itemconfigure(log_win, width=max(10, w - 20), height=log_h)

                bar_y = 10 + log_h + 4
                if bar_win is not None:
                    canvas_r.coords(bar_win, w / 2, bar_y)
                    canvas_r.itemconfigure(bar_win, width=max(10, w - 20))

                av_y = (bar_y + bar_h + h) / 2 if bar_win is not None else h * 0.75
                av_img = self.avatar_image_item
                if av_img is not None:
                    canvas_r.coords(av_img, w / 2, av_y)

                av_txt = self.avatar_text_item
                if av_txt is not None:
                    canvas_r.coords(av_txt, w / 2, av_y)

                if av_img is not None: canvas_r.lift(av_img)
                if av_txt is not None: canvas_r.lift(av_txt)
                if bar_win is not None: canvas_r.lift(bar_win)
                if getattr(self, "orch_corner_avatar_item", None) is not None and isinstance(getattr(self, "state", None), dict) and self.state.get("active_subagent"):
                    self._update_orch_corner_avatar(
                        getattr(self, "orchestrator_persona_level", None),
                        self._get_display_persona_level(),
                    )

                # Dynamically resize avatar to fill available space upon panel/window resize
                target_w, target_h = self._get_avatar_target_size()
                dim_bucket = (target_w // 20, target_h // 20)
                if dim_bucket != getattr(self, '_current_avatar_dim', None):
                    cur_st = self.state.get("avatar_current", "off")
                    self.set_avatar_state(cur_st)
        except Exception: pass

    def load_config(self):
        if os.path.exists(self.config_file):
            with open(self.config_file, 'r') as f: self.config = ThreadSafeDict(json.load(f))
        
        # Track startup count to initialize blank logs upon 4th startup
        startup_count = self.config.get("startup_count", 0) + 1
        self.config["startup_count"] = startup_count
        
        if startup_count >= 4:
            self.config["startup_count"] = 0
            logs_dir = self.dirs.get("Logs") if hasattr(self, "dirs") else os.path.join(self.script_dir, "Logs")
            err_log = os.path.join(logs_dir, "error_log.txt")
            flt_log = os.path.join(logs_dir, "fault_log.txt")
            for p in [err_log, flt_log]:
                try:
                    if os.path.exists(p):
                        with open(p, 'w', encoding='utf-8') as f:
                            f.truncate(0)
                except Exception as e:
                    print(f"Failed to clear log {p}: {e}")

        # Save only the updated startup count back to file
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    disk_cfg = json.load(f)
                disk_cfg["startup_count"] = self.config["startup_count"]
                with open(self.config_file, 'w') as f:
                    json.dump(disk_cfg, f, indent=4)
            except Exception as e:
                print(f"Failed to write startup count to file: {e}")

        # Merge active user profile config before syncing tier dictionaries & state
        user_dir = self.get_user_dir() if hasattr(self, "get_user_dir") else None
        if user_dir:
            u_cfg_p = os.path.join(user_dir, "config.json")
            if os.path.exists(u_cfg_p):
                try:
                    with open(u_cfg_p, 'r', encoding='utf-8') as f:
                        u_data = json.load(f)
                    if isinstance(u_data, dict):
                        self.config.update(u_data)
                except Exception as e:
                    print(f"[USER] Could not merge user config: {e}")

        for key in ['model_paths', 'gpu_layer_config', 'context_size_config', 'temp_config', 
                    'top_p_config', 'min_p_config', 'repeat_penalty_config', 'frequency_penalty_config',
                    'presence_penalty_config', 'stop_strings_config', 'n_batch_config', 'top_k_config']:
            disk_data = self.config.get(key, {})
            if isinstance(disk_data, dict) and hasattr(self, key):
                getattr(self, key).update(disk_data)
        
        self.sash_pos = self.config.get('sash_pos', -1)
        
        self.state["deep_cook_behavior"] = self.config.get('deep_thought_behavior', "oneshot")
        if self.state["deep_cook_behavior"] == "sticky" and "deep_cook_enabled" in self.config:
            self.state["deep_cook"] = bool(self.config.get("deep_cook_enabled", False))
        self.state["virtual_vram"] = self.config.get('virtual_vram', 0)
        self.active_persona_level = int(self.config.get('active_persona_level', 3))
        self.max_persona_level = int(self.config.get('max_persona_level', 7))
        if self.max_persona_level < 7:
            self.max_persona_level = 7
        
        # Persist streaming and headroom
        self.state["streaming_mode"] = self.config.get('streaming_mode', "Buffered")
        self.config["max_token_ratio"] = self.config.get('max_token_ratio', 4)
        # Initialize UI toggles if missing
        t_mode = self.config.get("turbovec_mode", "fallback")
        derived_hist_mode = "TurboVec" if t_mode == "on" else ("Off" if t_mode == "off" else "Keyword")
        overfill_default = self.config.get("budget_recovery_mode", "wrapup")
        config_defaults = {
            "synthesis_in_tactical_mode": False,
            "show_rgb_button": True,
            "auto_vram_offload": False,
            "speculative_drafting": False,
            "history_lookup_mode": "targeted",
            "k_cache_type": "q8_0",
            "v_cache_type": "q4_0",
            "hao_preset": "Auto",
            "swa_kv_cache": "Auto",
            "media_rendering": 2,
            "history_usage": "all",
            "ghost_mode": False,
            "benchmark_enabled": False,
            "inline_markdown": True,
            "format_prompts_markdown": False,
            "overfill_behavior_mode": overfill_default,
            "ctx_auto_scale_mode": "step_up",
            "halt_behavior_mode": "off",
            "history_mode": derived_hist_mode,
            "monitor_graph_mode": False,
            "offline_mode": False,
            "true_autonomy_enabled": False,
            "operation_security_unrestriction": False,
            "allow_inline_python": False,
            "kiwix_search_enabled": True,
            "kiwix_zim_dir": "",
            "extended_archive_dir": "",
            "fluff_trim_enabled": True,
            "fluff_trim_endpoint": "",
            "auto_backup_before_trim": True,
            "serenity_trim_oversight_mode": "off",
            "cecilia_hybrid_affect_slider": 0.0,
            "kv_trim_oversight_enabled": False,
            "trim_queue_persist": True,
            "trim_oversight_nonblocking": True,
            "tutorial_completed": False,
            "repeat_detection_mode": "lazy",
            "expanded_file_access": False,
            "expanded_file_roots": "",
            "confirm_external_file_ops": False,
            "show_terminal_drawer": True,
            "autonomy_mode": "semi_auto",
            "max_subagent_access_tier": 2,
            "research_preset": "generic",
            "research_model_routing": "shared_active",
            "max_tokens_per_step": 65536,
            "max_tokens_per_cycle": 524288,
            "max_session_tokens": 4292608,
            "tool_output_token_cap": 4096,
            "tool_output_guard": {
                "enabled": True,
                "max_chars_per_call": 12000,
                "head_ratio": 0.6,
                "tail_ratio": 0.4,
                "spill_to_temp_file": True,
                "per_tool_overrides": {
                    "read_file": 24000,
                    "read_file_range": 24000,
                    "run_terminal_command": 12000,
                    "list_directory": 10000,
                },
            },
            "compact_trigger_pct": 80,
            "serenitydev_exposed": True,
            "disabled_tools": [],
            "allow_cecilia_prompt_override": False,
            "dmn_mode": "dmn",
            "dmn_depth": "standard",
            "dmn_step_workspace_peek": True,
            "dmn_step_llm_distill": True,
            "dmn_step_consolidate": True,
            "dmn_consolidation_passes": 2,
            "dmn_step_dream_harvest": False,
            "dmn_step_closed_loop": False,
            "dmn_skip_unchanged": True,
            "true_autonomy_command_allowlist": [],
            "tool_command_allowlist": [],
            "tool_command_denylist": [],
            "research_state_db": os.path.join(_serenity_ext_root(self.script_dir), "research_state.db"),
            "research_knowledge_db": os.path.join(_serenity_ext_root(self.script_dir), "research_knowledge_fts5.db"),
            "lean_project_dir": os.path.join(_serenity_ext_root(self.script_dir), "lean_formalizer"),
        }
        for _k, _v in config_defaults.items():
            self.config.setdefault(_k, _v)
        self.config.setdefault("budget_recovery_mode", self.config["overfill_behavior_mode"])
        try:
            from System.autonomy_core import normalize_dmn_config
            normalize_dmn_config(self.config)
        except Exception:
            pass

        try:
            offline_on = bool(self.config.get("offline_mode", False))
            set_offline_mode(offline_on)
            if not offline_on and self.config.get("true_autonomy_enabled", False):
                self.config["true_autonomy_enabled"] = False
                print("[SECURITY] True Autonomy force-disabled on startup because Offline Mode is OFF.")
        except Exception as ne:
            self.config["true_autonomy_enabled"] = False
            print(f"[OFFLINE] Failed to apply offline guard from config: {ne}")

        if "custom_templates" not in self.config or not self.config["custom_templates"]:
            self.config["custom_templates"] = {
                "T1": {"name": "Thinking (Gen)", "temp": 1.0, "top_p": 0.95, "min_p": 0.0, "rep": 1.0, "pres": 1.5, "top_k": 20, "batch": 512, "layers": -1, 
                    "ctx": 32768, "stop": "###,<|endoftext|>,<|im_end|>,<|turn>,<turn|>,<channel|>,</think>,<eos>"},
                "T2": {"name": "Thinking (Code)", "temp": 0.6, "top_p": 0.95, "min_p": 0.0, "rep": 1.0, "pres": 0.0, "top_k": 20, "batch": 512, "layers": -1, 
                    "ctx": 32768, "stop": "###,<|endoftext|>,<|im_end|>,<|turn>,<turn|>,<channel|>,</think>,<eos>"},
                "T3": {"name": "Vision (Best)", "temp": 0.1, "top_p": 0.9, "min_p": 0.0, "rep": 1.1, "pres": 0.0, "top_k": 64, "batch": 512, "layers": -1, 
                    "ctx": 8192, "stop": "###,<|endoftext|>,<|im_end|>,<|turn>,<turn|>,<channel|>,</think>,<eos>"}
            }
        
        # Sub-chunk size for Vision
        self.sub_chunk_size = int(self.config.get("sub_chunk_size", 8))
        if VisionHandler is not None:
            VisionHandler.SUB_CHUNK_SIZE = self.sub_chunk_size
        
        # Ensure Layer Config is Numeric (Primary Source of Truth)
        # Defer applying auto‑detected layers until configuration is saved.
        if any(v == -1 for v in self.gpu_layer_config.values()):
            # Store recommendations for later use without mutating the config now.
            self._auto_detected_layers = self.run_auto_detect()
            # Keep -1 placeholders in gpu_layer_config; they will be replaced on save.
        
        if hasattr(self, "_load_dmn_backbone"):
            self._load_dmn_backbone()

        # Initialize Deep Cook & Delegation defaults if missing
        for _dk, _dv in [
            ("deep_cook_cycles", "3"),
            ("deep_cook_agent_coop", "otl_per_step"),
            ("deep_cook_formatting", "inline"),
            ("normal_generation_formatting", "inline"),
            ("delegation_enabled", True),
            ("delegation_routing", "orchestrator"),
            ("delegation_model_mode", "lvl6_7_model"),
            ("cecilia_delegation_mode", "shadow_wizard"),
            ("color_overrides", {}),
            ("show_cecilia_slider", False),
            ("delegation_custom_workflow", "verify_adjust_implement"),
            ("delegation_custom_workflows", {}),
            ("endpoint_exposure", "addressed_lvl"),
            ("wake_on_mail", True),
            ("subagent_escalation_gate", "off"),
            ("cecilia_escalation_gate", "one_way_mirror"),
            ("max_session_escalations", 10),
            ("reasoning_strength", self.config.get("muse_reasoning_strength", "medium")),
            ("muse_reasoning_strength", self.config.get("reasoning_strength", "medium")),
            ("response_length", "natural"),
            ("thinking_checkbox", True),
        ]:
            if _dk not in self.config:
                self.config[_dk] = _dv

        try:
            from serenity_resources import resolve_delegation_routing_key
            self.config["delegation_routing"] = resolve_delegation_routing_key(
                self.config.get("delegation_routing", ""),
                self.config.get("delegation_mode", ""),
                self.config.get("delegation_architecture", ""),
            )
            if not isinstance(self.config.get("delegation_custom_workflows"), dict):
                self.config["delegation_custom_workflows"] = {}
            for _dead in (
                "delegation_mode",
                "delegation_chain_preset",
                "subagent_selection_mode",
                "delegation_architecture",
                "delegation_handoff_target",
            ):
                self.config.pop(_dead, None)
            # Part E migration: cecilia_p2p_mode -> cecilia_escalation_gate, subagent_escalation_gate 'open' -> 'on'
            if "cecilia_p2p_mode" in self.config:
                _legacy_cec = str(self.config.pop("cecilia_p2p_mode") or "").strip().lower()
                _cec_map = {
                    "off": "one_way_mirror",
                    "quarantine_gate": "popup",
                    "direct_throne": "open_gate",
                }
                if _legacy_cec in _cec_map and str(self.config.get("cecilia_escalation_gate", "")).strip().lower() in ("", "one_way_mirror"):
                    self.config["cecilia_escalation_gate"] = _cec_map[_legacy_cec]
            _sub_gate = str(self.config.get("subagent_escalation_gate", "off") or "off").strip().lower()
            self.config["subagent_escalation_gate"] = "on" if _sub_gate == "open" else (_sub_gate if _sub_gate in ("off", "popup", "on") else "off")
        except Exception as _mig_e:
            print(f"[DELEGATION MIGRATION] Failed: {_mig_e}")

        if "theme" not in self.config:
            self.config["theme"] = "apex"
        if "texture_style" not in self.config:
            self.config["texture_style"] = "default"
        if "dark_mode" not in self.config:
            self.config["dark_mode"] = False

        # Apply active theme and network guard
        try:
            apply_theme_to_global(
                str(self.config.get("theme", "apex")),
                str(self.config.get("texture_style", "default")),
                bool(self.config.get("dark_mode", False)),
                int(getattr(self, "active_persona_level", 3)),
                bool(self.model is not None),
                float(self.config.get("texture_intensity", 1.0)),
                color_overrides=self.config.get("color_overrides", {}),
            )
        except Exception as te:
            print(f"[THEME] Failed to apply theme from config: {te}")
        
        return self.config

    def apply_current_theme(self):
        """Applies active THEME and TEXTURE_STYLES across all widgets and tags dynamically."""
        from serenity_resources import THEME, TEXTURE_STYLES, THERMO_COLORS
        
        bg = THEME.get("bg_color", "#121214")
        fg = THEME.get("fg_color", "#ffaa44")
        widget_bg = THEME.get("widget_bg_color", "#18181c")
        btn_bg = THEME.get("button_bg_color", "#24201c")
        btn_active = THEME.get("button_active_color", "#382e24")
        trim = THEME.get("trim_color", "#4a3520")
        accent = THEME.get("electric_blue", "#ff7700")
        accent_hl = THEME.get("accent_highlight", "#ff8800")
        accent_sec = THEME.get("accent_secondary", "#ffaa00")
        chat_bg = THEME.get("chat_bg_color", widget_bg)
        chat_fg = THEME.get("chat_fg_color", fg)
        dark_mode = THEME.get("_dark_mode", False)
        
        try:
            self.root.config(bg=bg)
            if hasattr(self, 'paned') and self.paned and self.paned.winfo_exists():
                self.paned.config(bg=bg)
                for p in self.paned.panes():
                    try: self.root.nametowidget(p).config(bg=bg)
                    except: pass
                
            # Frames and Containers
            for frame_attr in ('top_bar_frame', 'tab_bar_frame', 'persona_control_frame', 'desc_container', 
                               'footer_control_frame', 'status_frame', 'history_menu_frame',
                               'stats_frame', 'log_container', 'log_frame'):
                if hasattr(self, frame_attr):
                    f = getattr(self, frame_attr)
                    if f and f.winfo_exists():
                        f.config(bg=bg if "container" in frame_attr or "control" in frame_attr or "frame" in frame_attr else widget_bg)

            # Persona Color Resolution for Prompt & Response Window Borders
            lvl = self._get_display_persona_level() if hasattr(self, "_get_display_persona_level") else getattr(self, 'active_persona_level', 3)
            from serenity_resources import THERMO_COLORS, PERSONA_SECONDARY_COLORS, desaturate_color
            lvl_color = THEME.get("_persona_color", THERMO_COLORS.get(lvl, accent_hl))
            sec_lvl_color = THEME.get("_persona_secondary_color", PERSONA_SECONDARY_COLORS.get(lvl, accent_sec))
            
            is_persona_active = (getattr(self, 'model', None) is not None) or (THEME.get("_theme_name") == "persona")
            response_border = THEME.get("response_border_color", lvl_color if is_persona_active else trim)
            prompt_border = THEME.get("prompt_border_color", sec_lvl_color if is_persona_active else trim)
            prompt_fg = THEME.get("prompt_text_color", accent_sec)
            resp_fg = THEME.get("response_text_color", chat_fg)
            log_fg = THEME.get("log_text_color", accent_sec)
            thought_fg = THEME.get("thought_text_color") or ("#8e99a8" if dark_mode else "#5f6b7a")
            h1_fg = THEME.get("header_1_color", accent_hl)
            h2_fg = THEME.get("header_2_color", accent_sec)
            h3_fg = THEME.get("header_3_color", accent)

            # Prompt Box with Themed Persona Borders (2nd persona color when loaded)
            if hasattr(self, 'input_control_frame') and self.input_control_frame and self.input_control_frame.winfo_exists():
                self.input_control_frame.config(bg=prompt_border, highlightbackground=prompt_border, highlightcolor=accent)
            if hasattr(self, 'attachment_frame') and self.attachment_frame and self.attachment_frame.winfo_exists():
                self.attachment_frame.config(bg=prompt_border)
            if hasattr(self, 'user_input') and self.user_input and self.user_input.winfo_exists():
                self.user_input.config(bg=widget_bg, fg=prompt_fg, insertbackground=accent, 
                                       highlightthickness=1, highlightbackground=prompt_border, highlightcolor=prompt_border)

            # Loading Bar & ThinkingDisplay Theming
            if hasattr(self, 'status_frame') and self.status_frame and self.status_frame.winfo_exists():
                self.status_frame.config(bg=bg)
            if hasattr(self, 'thinking_display') and self.thinking_display and self.thinking_display.winfo_exists():
                self.thinking_display.config(bg=bg)
                if hasattr(self.thinking_display, 'header_frame') and self.thinking_display.header_frame and self.thinking_display.header_frame.winfo_exists():
                    self.thinking_display.header_frame.config(bg=bg)
                if hasattr(self.thinking_display, 'label') and self.thinking_display.label and self.thinking_display.label.winfo_exists():
                    self.thinking_display.label.config(bg=bg, fg=accent)
                if hasattr(self.thinking_display, 'telemetry_label') and self.thinking_display.telemetry_label and self.thinking_display.telemetry_label.winfo_exists():
                    self.thinking_display.telemetry_label.config(bg=bg, fg=accent_sec)
                if hasattr(self.thinking_display, 'progress_container') and self.thinking_display.progress_container and self.thinking_display.progress_container.winfo_exists():
                    self.thinking_display.progress_container.config(bg=bg)
                if hasattr(self.thinking_display, 'gauge_label') and self.thinking_display.gauge_label and self.thinking_display.gauge_label.winfo_exists():
                    self.thinking_display.gauge_label.config(bg=bg, fg=accent_hl)
                if hasattr(self.thinking_display, 'tasks_frame') and self.thinking_display.tasks_frame and self.thinking_display.tasks_frame.winfo_exists():
                    self.thinking_display.tasks_frame.config(bg=bg)
                if hasattr(self.thinking_display, 'task_lines_label') and self.thinking_display.task_lines_label and self.thinking_display.task_lines_label.winfo_exists():
                    self.thinking_display.task_lines_label.config(bg=bg, fg=fg)
                if hasattr(self.thinking_display, 'prayer_label') and self.thinking_display.prayer_label and self.thinking_display.prayer_label.winfo_exists():
                    self.thinking_display.prayer_label.config(bg=bg, fg=accent)

            # Chat History & Tags with Themed Persona Borders (Main persona color for response window)
            if hasattr(self, 'chat_history') and self.chat_history and self.chat_history.winfo_exists():
                self.chat_history.config(bg=chat_bg, fg=resp_fg, highlightthickness=1,
                                         highlightbackground=response_border, highlightcolor=response_border)
                self.chat_history.tag_config("user_lead", foreground=prompt_fg)
                self.chat_history.tag_config("user", foreground=prompt_fg)
                self.chat_history.tag_config("ai_lead", foreground=h1_fg)
                self.chat_history.tag_config("ai", foreground=resp_fg)
                self.chat_history.tag_config("md_header", foreground=h1_fg)
                self.chat_history.tag_config("md_header_1", foreground=h1_fg)
                self.chat_history.tag_config("md_header_2", foreground=h2_fg)
                self.chat_history.tag_config("md_header_3", foreground=h3_fg)
                self.chat_history.tag_config("md_bold", foreground=accent)
                self.chat_history.tag_config("md_italic", foreground=accent_sec)
                self.chat_history.tag_config("md_bold_italic", foreground=h1_fg)
                self.chat_history.tag_config("md_thought", foreground=thought_fg)
                self.chat_history.tag_config("md_thought_bold", foreground=thought_fg)
                self.chat_history.tag_config("md_thought_italic", foreground=thought_fg)
                self.chat_history.tag_config("md_code", foreground=h1_fg, background="#050505" if dark_mode else "#111111")
                self.chat_history.tag_config("md_list", foreground=resp_fg)
                self.chat_history.tag_config("md_math_inline", foreground=accent_sec)
                self.chat_history.tag_config("md_math_block", foreground=accent_sec)
                self.chat_history.tag_config("md_table", foreground=h1_fg)
                self.chat_history.tag_config("md_quote", foreground=accent)
                self.chat_history.tag_config("md_strike", foreground="#7f848e")
                self.chat_history.tag_config("stats", foreground=h1_fg)
                
            if hasattr(self, 'past_history_view') and self.past_history_view and self.past_history_view.winfo_exists():
                self.past_history_view.config(bg=chat_bg, fg=resp_fg, highlightthickness=1,
                                              highlightbackground=response_border, highlightcolor=response_border)
                self.past_history_view.tag_config("user_lead", foreground=prompt_fg)
                self.past_history_view.tag_config("user", foreground=prompt_fg)
                self.past_history_view.tag_config("ai_lead", foreground=h1_fg)
                self.past_history_view.tag_config("ai", foreground=resp_fg)
                self.past_history_view.tag_config("md_header", foreground=h1_fg)
                self.past_history_view.tag_config("md_header_1", foreground=h1_fg)
                self.past_history_view.tag_config("md_header_2", foreground=h2_fg)
                self.past_history_view.tag_config("md_header_3", foreground=h3_fg)
                self.past_history_view.tag_config("md_bold", foreground=accent)
                self.past_history_view.tag_config("md_italic", foreground=accent_sec)
                self.past_history_view.tag_config("md_thought", foreground=thought_fg)
                self.past_history_view.tag_config("md_thought_bold", foreground=thought_fg)
                self.past_history_view.tag_config("md_thought_italic", foreground=thought_fg)
                self.past_history_view.tag_config("md_code", foreground=h1_fg, background="#050505" if dark_mode else "#111111")
                
            if hasattr(self, 'user_input') and self.user_input and self.user_input.winfo_exists():
                self.user_input.config(bg=widget_bg, fg=prompt_fg, insertbackground=accent)
                
            if hasattr(self, 'prompt_display') and self.prompt_display and self.prompt_display.winfo_exists():
                self.prompt_display.config(bg=trim, fg=accent)
                
            if hasattr(self, 'persona_desc_label') and self.persona_desc_label and self.persona_desc_label.winfo_exists():
                self.persona_desc_label.config(bg=bg, fg=accent)

            if hasattr(self, 'desc_container') and self.desc_container and self.desc_container.winfo_exists():
                self.desc_container.config(bg=bg)
                
            # Top Action Buttons & All Controls Overhaul
            all_action_buttons = (
                'load_model_button', 'action_button', 'btn_video', 'btn_watch', 'btn_sizes',
                'btn_clear_queue', 'lock_button', 'rgb_button', 'lore_btn', 'mic_button',
                'send_button', 'deep_thought_button', 'hurry_button', 'ghost_button',
                'history_usage_button', 'history_autosave_button', 'media_gen_button', 'btn_add'
            )
            for btn_attr in all_action_buttons:
                if hasattr(self, btn_attr):
                    b = getattr(self, btn_attr)
                    if b and b.winfo_exists():
                        if btn_attr == 'ghost_button':
                            b.config(bg=btn_bg, fg=self._get_ghost_mode_color())
                        elif btn_attr == 'history_usage_button':
                            b.config(bg=btn_bg, fg=self._get_history_usage_color())
                        elif btn_attr == 'history_autosave_button':
                            b.config(bg=btn_bg, fg=self._get_history_autosave_color())
                        elif btn_attr == 'media_gen_button':
                            b.config(bg=btn_bg, fg=self._get_media_gen_color())
                        elif btn_attr == 'lore_btn':
                            b.config(bg=btn_bg, fg=accent)
                        else:
                            b.config(bg=btn_bg, fg=fg)

            # Thought & Agentic Dropdown Buttons Dynamic Theming
            if hasattr(self, 'thought_dropdown_buttons') and self.thought_dropdown_buttons:
                for tb in list(self.thought_dropdown_buttons):
                    try:
                        if tb and tb.winfo_exists():
                            tb.config(bg=btn_bg, fg=accent, activebackground=btn_active, activeforeground=accent_hl)
                        else:
                            self.thought_dropdown_buttons.remove(tb)
                    except: pass

            if hasattr(self, 'agentic_dropdown_buttons') and self.agentic_dropdown_buttons:
                for ab in list(self.agentic_dropdown_buttons):
                    try:
                        if ab and ab.winfo_exists():
                            ab.config(bg=btn_bg, fg=accent, activebackground=btn_active, activeforeground=accent_hl)
                        else:
                            self.agentic_dropdown_buttons.remove(ab)
                    except: pass

            if hasattr(self, 'btn_active') and self.btn_active and self.btn_active.winfo_exists():
                if getattr(self, 'active_tab', 'active') == 'active':
                    self.btn_active.config(bg=btn_active, fg=fg)
                    if hasattr(self, 'btn_history') and self.btn_history:
                        self.btn_history.config(bg=btn_bg, fg=accent_sec)
                else:
                    self.btn_active.config(bg=btn_bg, fg=accent_sec)
                    if hasattr(self, 'btn_history') and self.btn_history:
                        self.btn_history.config(bg=btn_active, fg=fg)
                        
            if hasattr(self, 'timeline_frame') and self.timeline_frame and self.timeline_frame.winfo_exists():
                self.timeline_frame.config(bg=widget_bg)
                if hasattr(self, 'progress_label') and self.progress_label:
                    self.progress_label.config(bg=widget_bg, fg=accent_hl)

            # System and Telemetry Labels
            if hasattr(self, 'system_status_label') and self.system_status_label and self.system_status_label.winfo_exists():
                self.system_status_label.config(bg=bg, fg=accent)
            if hasattr(self, 'hw_mode_label') and self.hw_mode_label and self.hw_mode_label.winfo_exists():
                self.hw_mode_label.config(bg=bg, fg=accent_hl)
            if hasattr(self, 'p2p_mail_btn') and self.p2p_mail_btn and self.p2p_mail_btn.winfo_exists():
                self.p2p_mail_btn.config(bg=THEME.get("button_bg_color", widget_bg), activebackground=THEME.get("button_active_color", widget_bg))
                self._refresh_p2p_mail_badge()
            if hasattr(self, 'persona_label') and self.persona_label and self.persona_label.winfo_exists():
                self.persona_label.config(bg=bg, fg=accent)

            # Secret Persona / Cecilia Trigger (Blends seamlessly with background)
            if hasattr(self, 'secret_trigger') and self.secret_trigger and self.secret_trigger.winfo_exists():
                self.secret_trigger.config(bg=bg, fg=bg, bd=0, highlightthickness=0)

            # Backend Logs Container, Headers & Action Buttons
            if hasattr(self, 'log_container') and self.log_container and self.log_container.winfo_exists():
                self.log_container.config(bg=bg)
            if hasattr(self, 'log_header_frame') and self.log_header_frame and self.log_header_frame.winfo_exists():
                self.log_header_frame.config(bg=bg)
            if hasattr(self, 'log_header_label') and self.log_header_label and self.log_header_label.winfo_exists():
                self.log_header_label.config(bg=bg, fg=accent)
            if hasattr(self, 'self_analysis_btn') and self.self_analysis_btn and self.self_analysis_btn.winfo_exists():
                self.self_analysis_btn.config(bg=bg, fg=accent)
            if hasattr(self, 'lock_logout_btn') and self.lock_logout_btn and self.lock_logout_btn.winfo_exists():
                self.lock_logout_btn.config(bg=bg, fg=accent)
            if hasattr(self, 'clear_log_btn') and self.clear_log_btn and self.clear_log_btn.winfo_exists():
                self.clear_log_btn.config(bg=bg, fg=accent)
            if hasattr(self, 'log_frame') and self.log_frame and self.log_frame.winfo_exists():
                self.log_frame.config(bg=bg)
            if hasattr(self, 'terminal_drawer_frame') and self.terminal_drawer_frame and self.terminal_drawer_frame.winfo_exists():
                self.terminal_drawer_frame.config(bg=bg)
            if hasattr(self, 'terminal_header_bar') and self.terminal_header_bar and self.terminal_header_bar.winfo_exists():
                self.terminal_header_bar.config(bg=widget_bg)
            if hasattr(self, 'terminal_toggle_btn') and self.terminal_toggle_btn and self.terminal_toggle_btn.winfo_exists():
                self.terminal_toggle_btn.config(bg=btn_bg, fg=accent)
            if hasattr(self, 'terminal_clear_btn') and self.terminal_clear_btn and self.terminal_clear_btn.winfo_exists():
                self.terminal_clear_btn.config(bg=btn_bg, fg=fg)
            if hasattr(self, 'terminal_cwd_lbl') and self.terminal_cwd_lbl and self.terminal_cwd_lbl.winfo_exists():
                self.terminal_cwd_lbl.config(bg=widget_bg)

            # Backend Log Switch Canvas (Tabs & Knob)
            if hasattr(self, 'log_switch_canvas') and self.log_switch_canvas and self.log_switch_canvas.winfo_exists():
                self.log_switch_canvas.config(bg=bg)
                try:
                    self.log_switch_canvas.itemconfig(1, outline=accent, fill=widget_bg)
                    if hasattr(self, 'switch_knob') and self.switch_knob:
                        self.log_switch_canvas.itemconfig(self.switch_knob, fill=accent)
                    active_view = self.state.get("log_view", "thought")
                    icon_map = getattr(self, "_log_switch_icon_ids", None) or {}
                    if icon_map:
                        for view_key, item_id in icon_map.items():
                            self.log_switch_canvas.itemconfig(item_id, fill=bg if active_view == view_key else accent)
                    else:
                        icons = [(3, "thought"), (4, "tool"), (5, "error"), (6, "diag")]
                        for item_id, view_key in icons:
                            self.log_switch_canvas.itemconfig(item_id, fill=bg if active_view == view_key else accent)
                except: pass

            # ScrolledText Logs & Tags
            if hasattr(self, 'subagent_log') and self.subagent_log and self.subagent_log.winfo_exists():
                self.subagent_log.config(bg=widget_bg, fg=log_fg, insertbackground=accent)
                self.subagent_log.tag_config("subagent_hdr", foreground=accent)
            if hasattr(self, 'thought_log') and self.thought_log and self.thought_log.winfo_exists():
                self.thought_log.config(bg=widget_bg, fg=thought_fg, insertbackground=accent)
                self.thought_log.tag_config("stdout", foreground=thought_fg)
                self.thought_log.tag_config("system", foreground=accent)
            if hasattr(self, 'error_log') and self.error_log and self.error_log.winfo_exists():
                self.error_log.config(bg=widget_bg, fg="#ff8a8a" if not dark_mode else "#ff6666", insertbackground=accent)
                self.error_log.tag_config("stderr", foreground="#ff8a8a" if not dark_mode else "#ff6666")
            if hasattr(self, 'tool_log') and self.tool_log and self.tool_log.winfo_exists():
                self.tool_log.config(bg=widget_bg, fg=log_fg, insertbackground=log_fg)
            if hasattr(self, 'diag_log') and self.diag_log and self.diag_log.winfo_exists():
                self.diag_log.config(bg=widget_bg, fg=log_fg, insertbackground=log_fg)
                self.diag_log.tag_config("diag", foreground=log_fg)

            # Telemetry UI & System Stats
            if hasattr(self, 'stats_frame') and self.stats_frame and self.stats_frame.winfo_exists():
                self.stats_frame.config(bg=widget_bg)
            if hasattr(self, 'stats_row_frames'):
                for f in self.stats_row_frames:
                    if f and f.winfo_exists():
                        f.config(bg=widget_bg)
            if hasattr(self, 'stats_title_labels'):
                for lbl in self.stats_title_labels:
                    if lbl and lbl.winfo_exists():
                        lbl.config(bg=widget_bg, fg=fg)
            if hasattr(self, 'stats_labels'):
                for lbl in self.stats_labels.values():
                    if lbl and lbl.winfo_exists():
                        lbl.config(bg=widget_bg, fg=accent)
            if hasattr(self, 'budget_bar_frame') and self.budget_bar_frame and self.budget_bar_frame.winfo_exists():
                self.budget_bar_frame.config(bg=widget_bg, highlightbackground=accent)
            if hasattr(self, 'budget_bar_label') and self.budget_bar_label and self.budget_bar_label.winfo_exists():
                self.budget_bar_label.config(bg=widget_bg, fg=fg)
            if hasattr(self, 'budget_detail_label') and self.budget_detail_label and self.budget_detail_label.winfo_exists():
                self.budget_detail_label.config(bg=widget_bg, fg=fg)

            lvl = self._get_display_persona_level() if hasattr(self, "_get_display_persona_level") else getattr(self, 'active_persona_level', 3)
            lvl_color = THERMO_COLORS.get(lvl, accent_hl)

            if hasattr(self, 'depth_slider') and self.depth_slider and self.depth_slider.winfo_exists():
                self.depth_slider.config(bg=bg, fg=fg, troughcolor=widget_bg, activebackground=lvl_color)

            if hasattr(self, 'persona_name_button') and self.persona_name_button and self.persona_name_button.winfo_exists():
                self.persona_name_button.config(fg=lvl_color)
                    
            if hasattr(self, 'style'):
                try:
                    self.style.configure("Apex.Horizontal.TProgressbar", troughcolor=widget_bg, background=accent_hl)
                except: pass
                
            if getattr(self, 'active_tab', 'active') == 'history':
                self._render_history_menu()
                
            if hasattr(self, '_update_hw_indicator'):
                self._update_hw_indicator()
        except Exception as e:
            print(f"[THEME] Theme re-application warning: {e}")

    def _save_dmn_backbone(self):
        try:
            user_dir = self.get_user_dir()
            p = os.path.join(user_dir, "dmn_backbone.json")
            data = self.state.get("dmn_backbone") if isinstance(getattr(self, "state", None), dict) else None
            if not isinstance(data, dict):
                return
            tmp = p + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4)
            os.replace(tmp, p)
        except (OSError, TypeError, ValueError) as exc:
            print(f"[DMN] Failed to save backbone: {exc}")

    def save_config(self):
        data = dict(self.config)
        data.update({
            'username': self.get_active_username(),
            'main_window': self.root.winfo_geometry(), 'model_paths': self.model_paths,
            'gpu_layer_config': self.gpu_layer_config, 'context_size_config': self.context_size_config,
            'temp_config': self.temp_config,
            'top_p_config': self.top_p_config, 'min_p_config': self.min_p_config,
            'repeat_penalty_config': self.repeat_penalty_config, 'frequency_penalty_config': self.frequency_penalty_config,
            'presence_penalty_config': self.presence_penalty_config,
            'stop_strings_config': self.stop_strings_config, 'n_batch_config': self.n_batch_config,
            'top_k_config': self.top_k_config,
            'sash_pos': self._get_current_sash_pos() if hasattr(self, '_get_current_sash_pos') else self.config.get('sash_pos', -1),
            'deep_thought_behavior': self.state["deep_cook_behavior"],
            'deep_cook_enabled': bool(self.state.get("deep_cook", False)),
            'deep_cook_cycles': self.config.get("deep_cook_cycles", "3"),
            'deep_cook_agent_coop': self.config.get("deep_cook_agent_coop", "otl_per_step"),
            'deep_cook_formatting': self.config.get("deep_cook_formatting", "inline"),
            'normal_generation_formatting': self.config.get("normal_generation_formatting", "inline"),
            'delegation_enabled': bool(self.config.get("delegation_enabled", True)),
            'delegation_routing': self.config.get("delegation_routing", "orchestrator"),
            'delegation_model_mode': self.config.get("delegation_model_mode", "lvl6_7_model"),
            'delegation_custom_workflow': self.config.get("delegation_custom_workflow", "verify_adjust_implement"),
            'delegation_custom_workflows': self.config.get("delegation_custom_workflows", {}),
            'endpoint_exposure': self.config.get("endpoint_exposure", "addressed_lvl"),
            'wake_on_mail': bool(self.config.get("wake_on_mail", True)),
            'subagent_escalation_gate': self.config.get("subagent_escalation_gate", "off"),
            'cecilia_escalation_gate': self.config.get("cecilia_escalation_gate", "one_way_mirror"),
            'max_session_escalations': int(self.config.get("max_session_escalations", 10) or 10),
            'cecilia_delegation_mode': self.config.get("cecilia_delegation_mode", "shadow_wizard"),
            'color_overrides': dict(self.config.get("color_overrides", {})),
            'show_cecilia_slider': bool(self.config.get("show_cecilia_slider", False)),
            'reasoning_strength': self.config.get("reasoning_strength", "medium"),
            'muse_reasoning_strength': self.config.get("muse_reasoning_strength", "medium"),
            'response_length': self.config.get("response_length", "natural"),
            'thinking_checkbox': bool(self.config.get("thinking_checkbox", True)),
            'benchmark_enabled': bool(self.config.get("benchmark_enabled", False)),
            'inline_markdown': bool(self.config.get("inline_markdown", True)),
            'format_prompts_markdown': bool(self.config.get("format_prompts_markdown", False)),
            'overfill_behavior_mode': self.config.get("overfill_behavior_mode", "wrapup"),
            'budget_recovery_mode': self.config.get("budget_recovery_mode", "wrapup"),
            'ctx_auto_scale_mode': self.config.get("ctx_auto_scale_mode", "step_up"),
            'halt_behavior_mode': self.config.get("halt_behavior_mode", "off"),
            'history_mode': self.config.get("history_mode", "Keyword"),
            'turbovec_mode': self.config.get("turbovec_mode", "fallback"),
            'history_autosave_mode': self.config.get("history_autosave_mode", "End"),
            'history_level_format': self.config.get("history_level_format", "All"),
            'monitor_graph_mode': bool(self.config.get("monitor_graph_mode", False)),
            'show_tooltips': bool(self.config.get("show_tooltips", True)),
            'show_terminal_drawer': bool(self.config.get("show_terminal_drawer", True)),
            'dmn_enabled': bool(self.config.get("dmn_enabled", True)),
            'dmn_timeout': self.config.get("dmn_timeout", "05:00"),
            'dmn_mode': str(self.config.get("dmn_mode", "dmn")),
            'dmn_depth': str(self.config.get("dmn_depth", "standard")),
            'dmn_step_workspace_peek': bool(self.config.get("dmn_step_workspace_peek", True)),
            'dmn_step_llm_distill': bool(self.config.get("dmn_step_llm_distill", True)),
            'dmn_step_consolidate': bool(self.config.get("dmn_step_consolidate", True)),
            'dmn_consolidation_passes': int(self.config.get("dmn_consolidation_passes", 2) or 2),
            'dmn_step_dream_harvest': bool(self.config.get("dmn_step_dream_harvest", False)),
            'dmn_step_closed_loop': bool(self.config.get("dmn_step_closed_loop", False)),
            'dmn_skip_unchanged': bool(self.config.get("dmn_skip_unchanged", True)),
            'true_autonomy_command_allowlist': list(self.config.get("true_autonomy_command_allowlist") or []),
            'tool_command_allowlist': [str(s) for s in (self.config.get("tool_command_allowlist") or [])],
            'tool_command_denylist': [str(s) for s in (self.config.get("tool_command_denylist") or [])],
            'dmn_merge_threshold': float(self.config.get("dmn_merge_threshold", 0.15)),
            'dmn_study_sources': self.config.get("dmn_study_sources", "S:/Wikiwiki"),
            'dmn_level_plans': self.config.get("dmn_level_plans", {}),
            'stt_device_index': self.config.get("stt_device_index", None),
            'stt_language': self.config.get("stt_language", "en-US"),
            'multimedia_handling': self.config.get("multimedia_handling", "auto"),
            'image_handling': self.config.get("image_handling", "auto"),
            'marquee_text_enabled': bool(self.config.get("marquee_text_enabled", True)),
            'texture_intensity': float(self.config.get("texture_intensity", 0.5)),
            'virtual_vram': self.state["virtual_vram"],
            'active_persona_level': self.active_persona_level,
            'max_persona_level': self.depth_slider.cget('to') if self.depth_slider else self.max_persona_level,
            'synthesis_in_tactical_mode': self.config.get("synthesis_in_tactical_mode", False),
            'show_rgb_button': self.config.get("show_rgb_button", True),
            'sub_chunk_size': getattr(self, 'sub_chunk_size', 8),
            'custom_templates': self.config.get('custom_templates', {}),
            'streaming_mode': self.state.get("streaming_mode", "Buffered"),
            'max_token_ratio': self.config.get("max_token_ratio", 4),
            'auto_vram_offload': self.config.get("auto_vram_offload", False),
            'speculative_drafting': self.config.get("speculative_drafting", True),
            'history_lookup_mode': self.config.get("history_lookup_mode", "targeted"),
            'k_cache_type': self.config.get("k_cache_type", "q8_0"),
            'v_cache_type': self.config.get("v_cache_type", "q4_0"),
            'hao_preset': self.config.get("hao_preset", "Auto"),
            'swa_kv_cache': self.config.get("swa_kv_cache", "Auto"),
            'media_rendering': self.config.get("media_rendering", 2),
            'history_usage': self.config.get("history_usage", "all"),
            'ghost_mode': self.config.get("ghost_mode", False),
            'dynamic_params_enabled': self.config.get("dynamic_params_enabled", True),
            'startup_count': self.config.get("startup_count", 0),
            'offline_mode': self.config.get("offline_mode", False),
            'true_autonomy_enabled': bool(self.config.get("true_autonomy_enabled", False)) and bool(self.config.get("offline_mode", False)),
            'operation_security_unrestriction': bool(self.config.get("operation_security_unrestriction", False)),
            'max_subagent_access_tier': max(0, min(5, int(self.config.get("max_subagent_access_tier", 2) or 2))),
            'allow_inline_python': bool(self.config.get("allow_inline_python", False)),
            'kiwix_search_enabled': self.config.get("kiwix_search_enabled", True),
            'kiwix_zim_dir': self.config.get("kiwix_zim_dir", ""),
            'extended_archive_dir': self.config.get("extended_archive_dir", ""),
            'fluff_trim_enabled': bool(self.config.get("fluff_trim_enabled", True)),
            'fluff_trim_endpoint': str(self.config.get("fluff_trim_endpoint", "")),
            'auto_backup_before_trim': bool(self.config.get("auto_backup_before_trim", True)),
            'serenity_trim_oversight_mode': str(self.config.get("serenity_trim_oversight_mode", "off")),
            'cecilia_hybrid_affect_slider': float(self.config.get("cecilia_hybrid_affect_slider", 0.0)),
            'kv_trim_oversight_enabled': bool(self.config.get("kv_trim_oversight_enabled", False)),
            'trim_queue_persist': bool(self.config.get("trim_queue_persist", True)),
            'trim_oversight_nonblocking': bool(self.config.get("trim_oversight_nonblocking", True)),
            'expanded_file_access': bool(self.config.get("expanded_file_access", False)),
            'expanded_file_roots': str(self.config.get("expanded_file_roots", "")),
            'confirm_external_file_ops': bool(self.config.get("confirm_external_file_ops", False)),
            'theme': self.config.get("theme", "apex"),
            'texture_style': self.config.get("texture_style", "default"),
            'dark_mode': self.config.get("dark_mode", False),
            'repeat_detection_mode': self.config.get("repeat_detection_mode", "lazy"),
            'status_bar_mode': self.config.get("status_bar_mode", "hybrid"),
            'status_bar_anim_style': self.config.get("status_bar_anim_style", "spinner"),
            'status_bar_dmn_idle': self.config.get("status_bar_dmn_idle", True),
            'status_bar_fallback_info': self.config.get("status_bar_fallback_info", True),
            'status_bar_linger_sec': float(self.config.get("status_bar_linger_sec", 5.0)),
            'settings_window_geometry': self.config.get("settings_window_geometry", "860x950"),
            'vault_modal_geometry': self.config.get("vault_modal_geometry", ""),
            'scroll_lock_enabled': bool(self.config.get("scroll_lock_enabled", False)),
            'user_preferred_name': str(self.config.get("user_preferred_name", "")),
            'user_address_style': str(self.config.get("user_address_style", "Direct / Plain")),
            'user_notes': str(self.config.get("user_notes", "")),
            'tutorial_completed': self.config.get("tutorial_completed", False),
            'text_scale': self.config.get("text_scale", 100),
            'ui_font': self.config.get("ui_font", "Segoe UI"),
            'mono_font': self.config.get("mono_font", "Consolas"),
            'font_size_offsets': self.config.get("font_size_offsets", {"chat": 0, "headers": 0, "code_log": 0, "stats": 0, "ui": 0})
        })
        self.config.update(data)
        with open(self.config_file, 'w') as f: json.dump(data, f, indent=4)
        
        # Also persist to user profile directory
        if hasattr(self, 'get_user_dir'):
            try:
                u_dir = self.get_user_dir()
                os.makedirs(u_dir, exist_ok=True)
                u_cfg = os.path.join(u_dir, "config.json")
                with open(u_cfg, 'w', encoding='utf-8') as uf:
                    json.dump(data, uf, indent=4)
            except Exception as ue:
                print(f"[USER] Failed to save user config: {ue}")

    def _get_inference_params(self, temp_messages=None, **kwargs):
        """Builds the parameter dictionary for llama-cpp-python inference."""
        tier = self.current_model_tier or "low"
        print(f"[INFERENCE] Retrieving parameters for tier: {tier}")
        
        # Automated Architecture-Aware Stop Sequences
        stops = []
        raw_cfg_stops = self.stop_strings_config.get(tier, "")
        if raw_cfg_stops:
            stops = [s.strip() for s in raw_cfg_stops.split(",") if s.strip()]

        m_lower = (self.model_path or "").lower()
        if "muse" in m_lower and "glimmer" in m_lower:
            # Muse Glimmer / Onyx ATEM: Stop on <|end_of_text|> and <|eot|>; NEVER on <|eom|>
            for tok in ["<|end_of_text|>", "<|eot|>"]:
                if tok not in stops: stops.append(tok)
            stops = [s for s in stops if s != "<|eom|>"]
        elif "gemma" in m_lower:
            # Gemma 2 / 4: Official turn & tool-response closers (never stop on <tool_call|> so multi-tool calls chain cleanly)
            for tok in ["<turn|>", "<|turn>", "</turn>", "<|tool_response>", "<tool_response|>", "<eos>", "<|end_of_turn|>"]:
                if tok not in stops: stops.append(tok)
        elif any(k in m_lower for k in ["nemotron", "qwen", "deepseek"]):
            # ChatML & Nemotron turn delimiters
            for tok in ["<|im_end|>", "<|end_of_text|>", "<|endoftext|>", "<extra_id_1>"]:
                if tok not in stops: stops.append(tok)
        else:
            # Standard fallback delimiters
            for tok in ["<|eot_id|>", "<|end_of_text|>", "<|turn|>", "</s>", "<eos>"]:
                if tok not in stops: stops.append(tok)
        
        # Baseline defaults
        inf_params = {
            "temperature": self.temp_config.get(tier, 1.0), # Gemma-4 Official
            "top_p": self.top_p_config.get(tier, 0.95),
            "min_p": self.min_p_config.get(tier, 0.05),
            "repeat_penalty": self.repeat_penalty_config.get(tier, 1.15) if self.repeat_penalty_config.get(tier, 1.0) == 1.0 else self.repeat_penalty_config.get(tier, 1.15),
            "frequency_penalty": self.frequency_penalty_config.get(tier, 0.0),
            "presence_penalty": self.presence_penalty_config.get(tier, 0.0),
            "stop": stops,
            #"add_bos": True, # Ensure official BOS (token 2) is always prepended #TODO: remove if dead code
            "top_k": self.top_k_config.get(tier, 64), # Gemma-4 Official
        }
        
        # Dynamic Max Tokens (Context Headroom Management)
        ctx = self._get_effective_context_size(tier, getattr(self, "active_persona_level", 3))
        if "max_tokens" in self.config and self.config.get("max_tokens"):
            calculated_max = int(self.config["max_tokens"])
        else:
            ratio = int(self.config.get("max_token_ratio", 4))
            if "max_token_ratio" in self.config:
                calculated_max = ctx // max(1, ratio)
            else:
                # Give generous headroom for extended context models (e.g. 256k) up to ctx - 1024
                calculated_max = max(4096, ctx - 1024) if ctx > 8192 else max(256, ctx // ratio)
        
        if self.current_model_tier and self.current_model_tier.startswith("vision_"):
            inf_params["max_tokens"] = max(512, calculated_max)
        else:
            inf_params["max_tokens"] = max(256, calculated_max)

        
        # Live hot-reload and overlay with params_{tier}.json / params.json without clobbering user tier settings in config.json
        self.load_params(self.current_model_tier)
        if hasattr(self, "params") and self.params:
            override_params = dict(self.params)
            
            # Special handling for stop strings: MERGE them rather than overwrite
            if "stop" in override_params and isinstance(override_params["stop"], list):
                inf_params["stop"].extend([s for s in override_params["stop"] if s not in inf_params["stop"]])
                del override_params["stop"]

            tier_specific_file = os.path.join(self.dirs.get("System", "System"), f"params_{tier}.json") if hasattr(self, "dirs") else ""
            has_tier_file = bool(tier_specific_file and os.path.exists(tier_specific_file))
            if not has_tier_file:
                # Preserve user-configured per-tier sampling values from config.json over generic params.json defaults
                for _sk, _cfg_dict in [
                    ("temperature", self.temp_config),
                    ("top_p", self.top_p_config),
                    ("min_p", self.min_p_config),
                    ("repeat_penalty", self.repeat_penalty_config),
                    ("frequency_penalty", self.frequency_penalty_config),
                    ("presence_penalty", self.presence_penalty_config),
                    ("top_k", self.top_k_config),
                ]:
                    if tier in _cfg_dict and _sk in override_params:
                        del override_params[_sk]
                
            inf_params.update(override_params)

        m_lower = (self.model_path or "").lower()
        if "muse" in m_lower and "glimmer" in m_lower:
            inf_params["stop"] = [s for s in inf_params.get("stop", []) if s != "<|eom|>"]
        # Never stop on tool-call closers (<tool_call|>, </tool_call>) so parallel/chained tool calls complete cleanly
        _bad_tool_stops = {"<tool_call|>", "</tool_call>"}
        if any(s in _bad_tool_stops for s in inf_params.get("stop", [])):
            had_gemma_tc = "<tool_call|>" in inf_params.get("stop", [])
            inf_params["stop"] = [s for s in inf_params["stop"] if s not in _bad_tool_stops]
            if had_gemma_tc and "gemma" in m_lower and "<|tool_response>" not in inf_params["stop"]:
                inf_params["stop"].append("<|tool_response>")
            
        r_strength = str(self.config.get("reasoning_strength", self.config.get("muse_reasoning_strength", "medium"))).lower().strip()
        thinking_enabled = (r_strength != "off") and bool(self.config.get("thinking_checkbox", True))
        if thinking_enabled:
            # Never stop on thought closers when thinking is enabled (prevents halting right before answer/tool calls)
            _thought_closer_stops = {"</think>", "</thought>", "<channel|>", "</channel|>"}
            inf_params["stop"] = [s for s in inf_params.get("stop", []) if s not in _thought_closer_stops]
        if "diffusion" not in m_lower:
            inf_params.setdefault("chat_template_kwargs", {}).update(
                self._build_chat_template_kwargs(thinking_enabled, r_strength)
            )

        # --- Sampler Hygiene: Filter unsupported params for llama-cpp-python stability ---
        supported_keys = {
            "temperature", "top_p", "min_p", "repeat_penalty", "frequency_penalty", 
            "presence_penalty", "top_k", "max_tokens", "stop", "stream", 
            "grammar", "logit_bias", "logprobs", "typical_p", "tfs_z", 
            "mirostat_mode", "mirostat_tau", "mirostat_eta", "model", "messages",
            "seed", "echo", "repeat_last_n", "chat_template_kwargs",
            "tools", "tool_choice",
            "diffusion_eb_max_steps", "diffusion_eb_entropy_bound", "diffusion_steps"
        }
        
        filtered_params = {k: v for k, v in inf_params.items() if k in supported_keys}
        
        dropped = set(inf_params.keys()) - set(filtered_params.keys())
        if dropped:
            print(f"[APEX] Sampler Hygiene: Dropping unsupported parameters: {dropped}")

        if "diffusion" in (self.model_path or "").lower():
            filtered_params["max_tokens"] = max(256, min(int(filtered_params.get("max_tokens", 512)), 2048))

        # Dynamic Parameter Auto-Adjustment (Non-destructive in-memory tuning)
        if self.config.get("dynamic_params_enabled", True) and temp_messages:
            prompt_text = ""
            if isinstance(temp_messages, list) and temp_messages:
                for m in reversed(temp_messages):
                    if isinstance(m, dict) and m.get("role") == "user":
                        prompt_text = m.get("content", "")
                        break
            elif isinstance(temp_messages, str):
                prompt_text = temp_messages
            
            if prompt_text:
                adjusted, domain = self.dynamic_param_registry.adjust_params(prompt_text, filtered_params)
                if domain:
                    print(f"[DYNAMIC PARAMS] {domain} task detected -> Adjusted sampling: temp={adjusted.get('temperature'):.2f}, top_p={adjusted.get('top_p'):.2f}, min_p={adjusted.get('min_p'):.2f}")
                    filtered_params = adjusted
            
        return filtered_params
        
    def _run_blocking_inference(self, prompt_or_msgs, params, stream_to_ui=False, stream_callback=None, out_tool_calls=None):
        """GIL-Safe background inference. Forces internal streaming to keep UI responsive."""
        if getattr(self, "stop_process", None) and self.stop_process.is_set() is True:
            return ""
        full_text = ""
        is_gemma = "gemma" in (self.model_path or "").lower()
        
        # 1. THE BREATHER: Let UI process status updates before heavy prefill
        print(f"[INFERENCE] Starting blocking inference ({'Gemma' if is_gemma else 'Standard'}).")
        time.sleep(0.05)
        
        # Ensure we have a working params dict
        safe_params = dict(params)
        safe_params["stream"] = True
        
        try:
            if isinstance(prompt_or_msgs, str):
                # Raw Completion Path (strip chat-only kwargs)
                gen, _ = self._open_guarded_raw_stream(
                    prompt_or_msgs, safe_params, tier=self.current_model_tier, level=self.active_persona_level
                )
                for chunk in gen:
                    if self.stop_process.is_set() is True or (getattr(self, "soft_halt_event", None) and self.soft_halt_event.is_set() is True): break
                    choice = chunk["choices"][0]
                    token = choice.get("text")
                    if token:
                        full_text += token
                        if stream_to_ui:
                            self.process_queue.put({"status": "streaming", "content": token})
                        if callable(stream_callback):
                            try: stream_callback(token)
                            except Exception: pass
                    if choice.get("finish_reason") == "length":
                        print("[INFERENCE] Warning: raw blocking inference hit max_tokens (finish_reason='length').")
            else:
                # Chat Completion Path
                self._ensure_model_chat_format(self.model)
                gen, _ = self._open_guarded_chat_stream(
                    prompt_or_msgs, safe_params, tier=self.current_model_tier, level=self.active_persona_level
                )
                in_reasoning = False
                structured_tc_acc: Dict[int, Dict[str, Any]] = {}
                for chunk in gen:
                    if self.stop_process.is_set() is True or (getattr(self, "soft_halt_event", None) and self.soft_halt_event.is_set() is True): break
                    choice = chunk["choices"][0]
                    delta = choice.get("delta") or {}
                    tc_deltas = delta.get("tool_calls")
                    if tc_deltas:
                        if in_reasoning:
                            in_reasoning = False
                            full_text += "</think>"
                            if callable(stream_callback):
                                try: stream_callback("</think>")
                                except Exception: pass
                        ChatbotApp._accumulate_delta_tool_calls(structured_tc_acc, tc_deltas)
                    rc = delta.get("reasoning_content")
                    if rc:
                        if not in_reasoning:
                            in_reasoning = True
                            full_text += "<think>"
                            if callable(stream_callback):
                                try: stream_callback("<think>")
                                except Exception: pass
                        full_text += rc
                        if callable(stream_callback):
                            try: stream_callback(rc)
                            except Exception: pass
                    txt = delta.get("content")
                    if txt:
                        if in_reasoning:
                            in_reasoning = False
                            full_text += "</think>"
                            if callable(stream_callback):
                                try: stream_callback("</think>")
                                except Exception: pass
                        full_text += txt
                        if stream_to_ui:
                            self.process_queue.put({"status": "streaming", "content": txt})
                        if callable(stream_callback):
                            try: stream_callback(txt)
                            except Exception: pass
                    if choice.get("finish_reason") == "length":
                        print("[INFERENCE] Warning: chat blocking inference hit max_tokens (finish_reason='length').")
                structured_calls = ChatbotApp._finalize_structured_tool_calls(structured_tc_acc)
                if structured_calls:
                    if isinstance(out_tool_calls, list):
                        out_tool_calls.extend(structured_calls)
                    else:
                        for tc_name, tc_args in structured_calls:
                            full_text += f'\n<tool_call>\n{json.dumps({"name": tc_name, "arguments": tc_args}, ensure_ascii=False)}\n</tool_call>'
        except Exception as e:
            print(f"[APEX] Blocking Inference Failure: {e}")
        
        print(f"[INFERENCE] Blocking inference complete. Result length: {len(full_text)} chars.")
        return full_text.strip()

    def run_auto_detect(self, window=None):
        return run_auto_detect(self, window)

    def set_ui_state(self, model_loaded=None, generating=None, loading=None):
        is_loading, is_gen = (loading is True), (generating is True)
        is_loaded = (self.model is not None) if model_loaded is None else model_loaded
        
        btn_load = self.load_model_button
        btn_act = self.action_button
        btn_hurry = self.hurry_button
        btn_deep = self.deep_thought_button
        
        try:
            if btn_load is not None:
                btn_load.config(state='disabled' if is_loading else 'normal')
            
            if btn_act is not None:
                if is_loading: btn_act.config(text="Loading...", state="disabled")
                elif is_gen: btn_act.config(text="Offload", command=self.offload_model, state="disabled")
                elif is_loaded: 
                    btn_act.config(text="Offload", command=self.offload_model, state="normal")
                else: 
                    btn_text = "Begin!"
                    cmd = self.model_swap
                    if self.state.get("staged_multimodal"):
                        staged_type = self.state["staged_multimodal"]["type"]
                        last_intent = self.state.get("last_vision_intent", f"vision_{staged_type}")
                        btn_text = f"Load Vision ({staged_type.title()})"
                        cmd = lambda t=last_intent: self.model_swap(target_tier=t)
                    btn_act.config(text=btn_text, command=cmd, state="normal")
            
            if btn_hurry is not None:
                btn_hurry.config(state='normal' if (is_gen or is_loading) else 'disabled')
            if btn_deep is not None:
                btn_deep.config(state='disabled' if (is_loading or is_gen) else 'normal')
            
            # Synchronize Ghost and History Usage button labels & colors
            if hasattr(self, 'ghost_button') and self.ghost_button is not None:
                self.ghost_button.config(
                    text=self._get_ghost_mode_label(),
                    fg=self._get_ghost_mode_color(),
                    state='disabled' if is_gen else 'normal'
                )
            if hasattr(self, 'history_usage_button') and self.history_usage_button is not None:
                self.history_usage_button.config(
                    text=self._get_history_usage_label(),
                    fg=self._get_history_usage_color(),
                    state='disabled' if is_gen else 'normal'
                )
            if hasattr(self, 'history_autosave_button') and self.history_autosave_button is not None:
                self.history_autosave_button.config(
                    text=self._get_history_autosave_label(),
                    fg=self._get_history_autosave_color(),
                    state='disabled' if is_gen else 'normal'
                )
            if hasattr(self, 'media_gen_button') and self.media_gen_button is not None:
                self.media_gen_button.config(
                    text=self._get_media_gen_label(),
                    fg=self._get_media_gen_color(),
                    state='disabled' if is_gen else 'normal'
                )
            if hasattr(self, 'mic_button') and self.mic_button is not None:
                if not (hasattr(self, 'stt_manager') and self.stt_manager.is_recording):
                    self.mic_button.config(state='disabled' if (is_gen or is_loading) else 'normal')
        except: pass

    def _restore_last_prompt(self, only_if_empty: bool = False):
        """Restores the last submitted prompt into user input (Alt+Up, or Ctrl+Up when empty)."""
        if self.user_input:
            current = self.user_input.get("1.0", "end-1c")
            if only_if_empty and current.strip():
                return None
            last_p = getattr(self, "_last_submitted_prompt", getattr(self, "last_user_message", ""))
            if last_p:
                if current.strip() and current != str(last_p):
                    self._stashed_prompt_draft = current
                try:
                    self.user_input.edit_separator()
                except Exception:
                    pass
                self.user_input.delete("1.0", tk.END)
                self.user_input.insert("1.0", str(last_p))
                try:
                    self.user_input.edit_separator()
                except Exception:
                    pass
                return 'break'
        return None

    def _restore_prompt_draft(self):
        """Restores stashed unsent draft if overwritten by _restore_last_prompt (Alt+Down)."""
        draft = getattr(self, "_stashed_prompt_draft", None)
        if self.user_input and draft:
            try:
                self.user_input.edit_separator()
            except Exception:
                pass
            self.user_input.delete("1.0", tk.END)
            self.user_input.insert("1.0", str(draft))
            self._stashed_prompt_draft = None
            try:
                self.user_input.edit_separator()
            except Exception:
                pass
            return 'break'
        return None

    def _handle_input_key(self, event):
        if getattr(self, "_slash_popup", None) and self._slash_popup.handle_key(event):
            return 'break'
        if event.keysym in ('Return', 'KP_Enter'):
            is_shift = bool(event.state & 0x0001)
            if not is_shift:
                self.send_message()
                return 'break'
            return None

    def clear_current_history(self):
        self.messages = []
        self.clear_chat_ui()
        if hasattr(self, 'past_history_view'):
            self.past_history_view.config(state='normal')
            self.past_history_view.delete('1.0', tk.END)
            self.past_history_view.config(state='disabled')

    def open_settings_window(self):
        is_gen = self.state.get("generating", False) if hasattr(self, "state") else False
        open_settings_window(self, is_generating=is_gen)

    def open_text_scaling_center(self):
        open_text_scaling_center(self)

    def _is_rgb_supported(self):
        """Returns the cached RGB support value, defaulting to False on launch to hide by default."""
        if getattr(self, "_rgb_supported_val", None) is not None:
            return self._rgb_supported_val
        return False

    def _check_rgb_support_async(self):
        """Asynchronously queries RGB support so as to not block the main Tkinter thread on launch."""
        def check():
            supported = self._check_is_rgb_supported_actual()
            self._rgb_supported_val = supported
            if supported and self.config.get("show_rgb_button", True):
                # Safely update UI from the main thread to show it if enabled
                self.root.after(0, lambda: self.rgb_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, before=self.send_button) if hasattr(self, 'rgb_button') and self.rgb_button.winfo_exists() else None)
        threading.Thread(target=check, daemon=True).start()

    def _check_is_rgb_supported_actual(self):
        """Checks if MSI Mystic Light SDK is present and supports compatible hardware."""
        if os.name != "nt":
            return False
        try:
            dll_path = os.path.join(self.script_dir, "Mystic_light_SDK_1.0.0.08", "MysticLight_SDK_x64.dll")
            if not os.path.exists(dll_path):
                return False
            import ctypes
            dll = ctypes.WinDLL(dll_path)
            dll.MLAPI_Initialize.restype = ctypes.c_int
            if dll.MLAPI_Initialize() != 0:
                return False
            
            # Query if compatible device names (Motherboard/GPU) exist
            dll.MLAPI_GetDeviceNameEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
            ctypes.windll.oleaut32.SysAllocString.restype = ctypes.c_void_p
            ctypes.windll.oleaut32.SysAllocString.argtypes = [ctypes.c_wchar_p]
            ctypes.windll.oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
            
            show_rgb = False
            candidates = ["MSI_MB", "MSI_GPU"]
            for cand_name in candidates:
                cand_bstr = ctypes.windll.oleaut32.SysAllocString(cand_name)
                target = ctypes.c_void_p(cand_bstr)
                name_ptr = ctypes.c_void_p()
                if dll.MLAPI_GetDeviceNameEx(target, 0, ctypes.byref(name_ptr)) == 0:
                    show_rgb = True
                    if name_ptr and name_ptr.value:
                        ctypes.windll.oleaut32.SysFreeString(name_ptr)
                if cand_bstr:
                    ctypes.windll.oleaut32.SysFreeString(cand_bstr)
            
            dll.MLAPI_Release()
            return show_rgb
        except:
            return False

    def _initialize_rgb_state(self):
        """Ensures RGB starts in AUTO mode on launch."""
        state_path = os.path.join(self.script_dir, "System", "rgb_state.json")
        try:
            state = {"mode": "auto", "manual_color": [0, 255, 204], "manual_style": "No animation", "brightness": 100}
            if os.path.exists(state_path):
                with open(state_path, 'r') as f:
                    try: saved = json.load(f); state.update(saved)
                    except: pass
            state["mode"] = "auto"
            os.makedirs(os.path.dirname(state_path), exist_ok=True)
            with open(state_path, 'w') as f: json.dump(state, f, indent=4)
            print("[SYSTEM] RGB initialized to AUTO mode.")
        except Exception as e: print(f"Failed to initialize RGB state: {e}")

    def open_rgb_panel(self):
        """Launches the standalone RGB Control Window."""
        try:
            rgb_panel_module = importlib.import_module("System.rgb_panel")
            RGBPanel = rgb_panel_module.RGBPanel
            RGBPanel(self.root)
        except Exception as e: messagebox.showerror("UI Error", f"Could not launch RGB Panel:\n{e}")

    def _set_path(self, tier, labels, window=None, is_projector=False):
        ft = [("Projector", "*.mmproj")] if is_projector else [("GGUF", "*.gguf")]
        p = filedialog.askopenfilename(parent=window, filetypes=ft + [("All Files", "*.*")], initialdir=self.dirs["Models"])
        if p: 
            self.model_paths[tier] = p
            lbl = labels.get(tier)
            if lbl is not None:
                if hasattr(lbl, "set_marquee_text"):
                    lbl.set_marquee_text(os.path.basename(p), new_path=p)
                else:
                    lbl.config(text=os.path.basename(p))
            self.save_config()
            if hasattr(self, '_revert_status_label'):
                try: self._revert_status_label()
                except Exception: pass
        if window: window.lift()

    def _get_ghost_mode_label(self):
        active = self.config.get("ghost_mode", False)
        return "👻 Ghost:\nON" if active else "👻 Ghost:\nOFF"

    def _get_ghost_mode_color(self):
        active = self.config.get("ghost_mode", False)
        return "#00FF7F" if active else THEME["fg_color"]

    def toggle_ghost_mode(self):
        active = not self.config.get("ghost_mode", False)
        self.config["ghost_mode"] = active
        self.save_config()
        self.ghost_button.config(text=self._get_ghost_mode_label(), fg=self._get_ghost_mode_color())
        self._log_and_display(f"Ghost Mode {'Enabled' if active else 'Disabled'}.")

    def _get_history_usage_label(self):
        val = self.config.get("history_usage", "all")
        if val in ["window", "current_window"]:
            return "📚 Hist:\nWindow"
        elif val == "off":
            return "📚 Hist:\nOff"
        return "📚 Hist:\nAll"

    def _get_history_usage_color(self):
        val = self.config.get("history_usage", "all")
        if val in ["window", "current_window"]:
            return "#FFD700"
        elif val == "off":
            return "#FF8A8A"
        return THEME["fg_color"]

    def toggle_history_usage(self):
        modes = ["all", "window", "off"]
        current = self.config.get("history_usage", "all")
        if current == "current_window":
            current = "window"
        if current not in modes:
            current = "all"
        next_idx = (modes.index(current) + 1) % len(modes)
        next_mode = modes[next_idx]
        self.config["history_usage"] = next_mode
        self.save_config()
        self.history_usage_button.config(text=self._get_history_usage_label(), fg=self._get_history_usage_color())
        label_disp = "WINDOW" if next_mode == "window" else next_mode.upper()
        self._log_and_display(f"History usage set to: {label_disp}")

    def _get_history_autosave_label(self):
        val = self.config.get("history_autosave_mode", "End")
        if val == "Close":
            return "💾 Auto:\nClose"
        elif val == "Manual":
            return "💾 Save:\nManual"
        return "💾 Auto:\nEnd"

    def _get_history_autosave_color(self):
        val = self.config.get("history_autosave_mode", "End")
        if val == "Close":
            return "#FFD700"
        elif val == "Manual":
            return "#FF8A8A"
        return THEME.get("electric_blue", "#00d4ff")

    def toggle_history_autosave(self):
        modes = ["End", "Close", "Manual"]
        current = self.config.get("history_autosave_mode", "End")
        if current not in modes:
            current = "End"
        next_mode = modes[(modes.index(current) + 1) % len(modes)]
        self.config["history_autosave_mode"] = next_mode
        self.save_config()
        if hasattr(self, 'history_autosave_button') and self.history_autosave_button:
            self.history_autosave_button.config(
                text=self._get_history_autosave_label(),
                fg=self._get_history_autosave_color()
            )
        self._log_and_display(f"History AutoSave set to: {next_mode.upper()}")

    def _get_media_gen_label(self):
        mode = str(self.config.get("media_gen_mode", "off")).lower().strip()
        if mode == "image":
            return "🎨 Gen:\nIMG"
        elif mode == "gif":
            return "🎞️ Gen:\nGIF"
        elif mode == "video":
            return "🎬 Gen:\nVID"
        return "🎨 Gen:\nOFF"

    def _get_media_gen_color(self):
        mode = str(self.config.get("media_gen_mode", "off")).lower().strip()
        if mode == "image":
            return "#00ffcc"
        elif mode == "gif":
            return "#ff77ff"
        elif mode == "video":
            return "#00ff66"
        return "#888888"

    def toggle_media_gen_mode(self):
        modes = ["off", "image", "gif", "video"]
        curr = str(self.config.get("media_gen_mode", "off")).lower().strip()
        if curr not in modes:
            curr = "off"
        nxt = modes[(modes.index(curr) + 1) % len(modes)]
        self.config["media_gen_mode"] = nxt
        self.save_config()
        if hasattr(self, "media_gen_button") and self.media_gen_button:
            self.media_gen_button.config(text=self._get_media_gen_label(), fg=self._get_media_gen_color())
        self._log_and_display(f"Media Generation mode set to: {nxt.upper()}")

    def run_direct_media_generation(self, prompt_override: Optional[str] = None, mode_override: Optional[str] = None):
        """Directly synthesizes an Image, Animated GIF, or Video from the prompt box or override string."""
        raw_prompt = prompt_override
        if not raw_prompt and hasattr(self, "user_input") and self.user_input:
            try:
                raw_prompt = self.user_input.get("1.0", tk.END).strip()
            except Exception:
                raw_prompt = ""
        if not raw_prompt:
            raw_prompt = "Serenity cybernetic horizon, neon volumetric glow"
        mode = str(mode_override or self.config.get("media_gen_mode", "image")).lower().strip()
        if mode == "off":
            mode = "image"

        self._log_and_display(f"Synthesizing {mode.upper()} from prompt...")
        if hasattr(self, "tool_registry") and self.tool_registry:
            tool_name = "generate_video" if mode in ("gif", "video") else "generate_image"
            threading.Thread(
                target=lambda: self.tool_registry.execute(tool_name, {"prompt": raw_prompt, "type": mode}),
                daemon=True
            ).start()

    def open_media_gen_popup(self, event=None):
        """Opens compact Media Synthesis Studio popup anchored above the bottom-left media_gen_button."""
        if hasattr(self, "media_gen_popup") and self.media_gen_popup and self.media_gen_popup.winfo_exists():
            self.media_gen_popup.destroy()
            self.media_gen_popup = None
            return

        pop = tk.Toplevel(self.root)
        self.media_gen_popup = pop
        pop.title("Media Synthesis Studio")
        pop.geometry("360x250")
        pop.config(bg=THEME["bg_color"], padx=10, pady=8)
        pop.transient(self.root)
        pop.attributes("-topmost", True)

        try:
            if hasattr(self, "media_gen_button") and self.media_gen_button:
                bx = max(20, self.media_gen_button.winfo_rootx() - 40)
                by = max(20, self.media_gen_button.winfo_rooty() - 265)
                pop.geometry(f"360x250+{bx}+{by}")
        except Exception:
            pass

        tk.Label(pop, text="🎬 Serenity Media Synthesis Studio", bg=THEME["bg_color"],
                 fg=THEME.get("electric_blue", "#00ffcc"), font=self.fonts["bold"]).pack(anchor="w", pady=(0, 6))

        r1 = tk.Frame(pop, bg=THEME["bg_color"])
        r1.pack(fill=tk.X, pady=2)
        tk.Label(r1, text="Mode:", bg=THEME["bg_color"], fg=THEME["fg_color"], width=10, anchor="w").pack(side=tk.LEFT)
        m_var = tk.StringVar(value=str(self.config.get("media_gen_mode", "image")))
        m_cb = ttk.Combobox(r1, textvariable=m_var, values=["off", "image", "gif", "video"], state="readonly", width=14)
        m_cb.pack(side=tk.LEFT)

        r2 = tk.Frame(pop, bg=THEME["bg_color"])
        r2.pack(fill=tk.X, pady=2)
        tk.Label(r2, text="Resolution:", bg=THEME["bg_color"], fg=THEME["fg_color"], width=10, anchor="w").pack(side=tk.LEFT)
        res_var = tk.StringVar(value=str(self.config.get("media_gen_resolution", "768x768")))
        res_cb = ttk.Combobox(r2, textvariable=res_var, values=["512x512", "768x768", "1024x1024", "832x480"], state="readonly", width=14)
        res_cb.pack(side=tk.LEFT)

        r3 = tk.Frame(pop, bg=THEME["bg_color"])
        r3.pack(fill=tk.X, pady=2)
        tk.Label(r3, text="Frames / FPS:", bg=THEME["bg_color"], fg=THEME["fg_color"], width=10, anchor="w").pack(side=tk.LEFT)
        frm_var = tk.IntVar(value=int(self.config.get("video_gen_frames", 16)))
        fps_var = tk.IntVar(value=int(self.config.get("video_gen_fps", 8)))
        ttk.Combobox(r3, textvariable=frm_var, values=[8, 16, 24, 33], state="readonly", width=6).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Combobox(r3, textvariable=fps_var, values=[6, 8, 12, 16], state="readonly", width=6).pack(side=tk.LEFT)

        def _apply_and_gen(run_now=False):
            self.config["media_gen_mode"] = m_var.get()
            self.config["media_gen_resolution"] = res_var.get()
            self.config["video_gen_frames"] = int(frm_var.get())
            self.config["video_gen_fps"] = int(fps_var.get())
            self.save_config()
            if hasattr(self, "media_gen_button") and self.media_gen_button:
                self.media_gen_button.config(text=self._get_media_gen_label(), fg=self._get_media_gen_color())
            pop.destroy()
            self.media_gen_popup = None
            if run_now:
                self.run_direct_media_generation(mode_override=m_var.get() if m_var.get() != "off" else "image")

        btn_row = tk.Frame(pop, bg=THEME["bg_color"])
        btn_row.pack(fill=tk.X, pady=(14, 2))
        tk.Button(btn_row, text="✨ Generate Prompt Now", command=lambda: _apply_and_gen(True),
                  bg=THEME["button_active_color"], fg=THEME.get("accent_highlight", "#00ffcc"),
                  font=self.fonts["ui_button"], relief=tk.FLAT, padx=8, pady=4).pack(side=tk.LEFT)
        tk.Button(btn_row, text="Save", command=lambda: _apply_and_gen(False),
                  bg=THEME["button_bg_color"], fg=THEME["fg_color"],
                  font=self.fonts["ui_button"], relief=tk.FLAT, padx=8, pady=4).pack(side=tk.RIGHT)

    def toggle_voice_recording(self):
        """Toggles push-to-record voice input using sounddevice and local STTManager."""
        if not hasattr(self, "stt_manager") or not self.stt_manager.is_available():
            messagebox.showwarning("STT Unavailable", "Audio recording dependencies (sounddevice, speech_recognition) are not available.")
            return

        if not self.stt_manager.is_recording:
            # Start Recording
            dev_idx = self.config.get("stt_device_index", None)
            started = self.stt_manager.start_recording(device_index=dev_idx)
            if started:
                if self.mic_button:
                    self.mic_button.config(text="🔴", fg="#ff4444", bg="#4a0000")
                self._log_and_display("Microphone recording active...")
            else:
                messagebox.showerror("Audio Error", "Failed to start microphone recording. Check audio input device.")
        else:
            # Stop Recording & Begin Transcription
            if self.mic_button:
                self.mic_button.config(text="⏳", fg="#ffd700", bg=THEME["button_bg_color"], state="disabled")
            self._log_and_display("Processing speech-to-text transcription...")
            
            wav_bytes = self.stt_manager.stop_recording()
            if not wav_bytes:
                if self.mic_button:
                    self.mic_button.config(text="🎙️", fg=THEME["fg_color"], bg=THEME["button_bg_color"], state="normal")
                self._log_and_display("No speech detected.")
                return

            lang = self.config.get("stt_language", "en-US")
            
            def _on_stt_done(transcript, err):
                self.process_queue.put({"status": "stt_transcript", "content": transcript, "error": err})

            self.stt_manager.transcribe_wav_bytes(
                wav_bytes,
                language=lang,
                on_complete=_on_stt_done,
                llm_model=self.model if (self.model and getattr(self.model, "chat_handler", None) is not None) else None,
                llm_lock=getattr(self, "_inference_lock", None)
            )

    def _handle_stt_result(self, transcript: str, error: Optional[str] = None):
        """Inserts transcribed speech into user input field and resets mic button UI."""
        if self.mic_button:
            self.mic_button.config(text="🎙️", fg=THEME["fg_color"], bg=THEME["button_bg_color"], state="normal")
        
        if transcript:
            if self.user_input:
                existing = self.user_input.get("1.0", tk.END).strip()
                new_text = f"{existing} {transcript}".strip() if existing else transcript
                self.user_input.delete("1.0", tk.END)
                self.user_input.insert("1.0", new_text)
                self.user_input.see(tk.END)
            self._log_and_display(f"Dictated: \"{transcript}\"")
        elif error:
            self._log_and_display(f"STT: {error}")
        else:
            self._log_and_display("No speech recognized.")

    def _init_turbovec(self):
        try:
            cfg = getattr(self, "config", {}) or {}
            mode = cfg.get("turbovec_mode", "fallback")
            user_hist = self.get_user_history_dir() if hasattr(self, 'get_user_history_dir') else self.dirs["History"]
            user_dir = self.get_user_dir() if hasattr(self, 'get_user_dir') else None
            ext_dir = self.get_extended_archive_dir() if hasattr(self, 'get_extended_archive_dir') else cfg.get("extended_archive_dir", "")
            vault_mgr = getattr(self, "vault_manager", None)
            self.turbo_vec = TurboVecIndex(
                user_hist,
                mode=mode,
                user_dir=user_dir,
                extended_archive_dir=ext_dir,
                vault_manager=vault_mgr,
            )
            if mode != "off":
                lookup_mode = cfg.get("history_lookup_mode", "targeted")
                model_p = getattr(self, "model_path", None)
                lvl = getattr(self, "active_persona_level", 1)
                self.turbo_vec.ingest_needed_files(model_p, lvl, lookup_mode, vault_manager=vault_mgr)
            print(f"[TURBOVEC] Background initialization complete (Mode: {mode.upper()}).")
        except ImportError as e:
            print(f"[TURBOVEC] Optional module not installed: {e}")
        except Exception as e:
            print(f"[TURBOVEC] Background init failed: {e}")

    def soft_reload_turbovec(self):
        """Soft-reloads the TurboVec subsystem without restarting or dropping models."""
        cfg = getattr(self, "config", {}) or {}
        mode = cfg.get("turbovec_mode", "fallback")
        def _reload():
            try:
                print(f"[TURBOVEC] Soft reloading TurboVec subsystem (Target Mode: {mode.upper()})...")
                user_hist = self.get_user_history_dir() if hasattr(self, 'get_user_history_dir') else self.dirs["History"]
                user_dir = self.get_user_dir() if hasattr(self, 'get_user_dir') else None
                ext_dir = self.get_extended_archive_dir() if hasattr(self, 'get_extended_archive_dir') else cfg.get("extended_archive_dir", "")
                vault_mgr = getattr(self, "vault_manager", None)
                self.turbo_vec = TurboVecIndex(
                    user_hist,
                    mode=mode,
                    user_dir=user_dir,
                    extended_archive_dir=ext_dir,
                    vault_manager=vault_mgr,
                )
                if mode != "off":
                    lookup_mode = cfg.get("history_lookup_mode", "targeted")
                    model_p = getattr(self, "model_path", None)
                    lvl = getattr(self, "active_persona_level", 1)
                    self.turbo_vec.ingest_needed_files(model_p, lvl, lookup_mode, vault_manager=vault_mgr)
                print(f"[TURBOVEC] Soft reload complete.")
            except Exception as e:
                print(f"[TURBOVEC] Soft reload error: {e}")
        threading.Thread(target=_reload, daemon=True).start()

sys.excepthook = log_uncaught_exception

if __name__ == "__main__":
    try:
        enable_high_dpi_awareness()
        print("Starting SerenityPC...")
        root = tk.Tk()
        root.withdraw()
        
        # Instantly display the loading screen
        from System.serenity_utils import LoadingScreen
        ls = LoadingScreen(root)
        ls.start_animation()
        
        # Force Tkinter to draw the window right now
        root.update()
        
        # Start background loading thread
        import threading
        load_thread = threading.Thread(target=load_heavy_libraries, daemon=True)
        load_thread.start()
        
        def check_libraries():
            # Check if thread is done
            if load_thread.is_alive():
                # Not done, check again in 50ms
                root.after(50, check_libraries)
            else:
                # Thread finished. Let's verify libraries loaded.
                if not LIBRARIES_LOADED:
                    messagebox.showerror("Dependency Error", EARLY_IMPORT_ERROR_MSG or "Failed to load libraries.")
                    root.quit()
                    return
                
                # Success! Now initialize the main app
                try:
                    app = ChatbotApp(root, ls)
                except Exception as ex:
                    log_uncaught_exception(type(ex), ex, ex.__traceback__)
                    root.quit()
        
        # Start checking
        root.after(50, check_libraries)
        root.mainloop()
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception as e:
        log_uncaught_exception(type(e), e, e.__traceback__)
    finally:
        if SYSTEM_MONITOR_LOADED and nvidia_ml: 
            try: nvidia_ml.nvmlShutdown()
            except: pass