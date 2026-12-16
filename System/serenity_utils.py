# serenity_utils.py
# Helper classes for logging, UI components, and error handling.

import sys
import os
from typing import Any, Dict, List, Optional, Tuple
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

import tkinter as tk
from tkinter import messagebox, ttk
import atexit
import queue
import subprocess
import time
import traceback
import threading
import faulthandler
try:
    import psutil
except ImportError:
    psutil = None
import warnings
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=FutureWarning)
    try:
        import pynvml as nvidia_ml
    except ImportError:
        nvidia_ml = None
from PIL import Image, ImageTk
from serenity_resources import ANIMATION_SEQUENCE, MEDIA_DIR, THEME
import struct
import zlib


def safe_zlib_decompress(compressed: bytes, max_bytes: int = 50 * 1024 * 1024) -> bytes:
    """Decompresses zlib payload with a strict output size limit to prevent zip bombs."""
    decomp = zlib.decompressobj()
    out = decomp.decompress(compressed, max_bytes)
    if decomp.unconsumed_tail:
        raise ValueError("Compressed payload exceeds maximum safe decompression size.")
    return out + decomp.flush()

def bind_entry_limit(entry_widget: tk.Entry, max_len: int = 64):
    """
    Binds a character length constraint to a Tkinter Entry widget
    to prevent UI overflow and scaling issues with long names/paths.
    """
    try:
        def _validate_limit(new_text):
            return len(new_text) <= max_len
        vcmd = (entry_widget.register(_validate_limit), '%P')
        entry_widget.config(validate='key', validatecommand=vcmd)
    except Exception:
        pass
    return entry_widget

def enable_high_dpi_awareness():
    """
    Enables Windows High-DPI awareness before Tkinter initialization to prevent blurry scaling.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            try:
                # PROCESS_SYSTEM_DPI_AWARE = 1, PROCESS_PER_MONITOR_DPI_AWARE = 2
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
        except Exception as e:
            print(f"[DPI] Warning setting DPI awareness: {e}")

def patch_llama_deallocator():
    """
    Safely patches llama_cpp._internals.LlamaModel.close to prevent AttributeError
    when deallocating a partially initialized LlamaModel instance.
    """
    try:
        import llama_cpp._internals
        if hasattr(llama_cpp._internals, "LlamaModel"):
            _orig_close = llama_cpp._internals.LlamaModel.close
            def _safe_close(self):
                if not hasattr(self, "sampler"):
                    self.sampler = None
                try:
                    return _orig_close(self)
                except AttributeError:
                    pass
            llama_cpp._internals.LlamaModel.close = _safe_close
    except Exception:
        pass

class BatchRelativeScoresView:
    """
    Maps absolute [n_past : n_past + n_tokens] slices and [idx] lookups into a fixed (n_batch, n_vocab) buffer.
    Prevents ValueError broadcast shape crashes during speculative decoding (e.g. LlamaPromptLookupDecoding
    or GgufDraftModel) where eval() decodes [last_token] + draft_tokens with self._logits_all=True while
    scores is allocated with n_batch rows instead of n_ctx rows.
    """
    def __init__(self, backing_array):
        self._buf = backing_array
        self._n_batch = backing_array.shape[0]
        self._offset = 0
        self._last_len = 1

    @property
    def shape(self):
        return self._buf.shape

    @property
    def dtype(self):
        return self._buf.dtype

    def __getitem__(self, key):
        if isinstance(key, tuple) and len(key) == 2:
            row_key, col_key = key
            if isinstance(row_key, slice):
                start = row_key.start or 0
                stop = row_key.stop if row_key.stop is not None else (start + 1)
                n_tok = max(1, min(self._n_batch, stop - start))
                self._offset = start
                self._last_len = n_tok
                return self._buf[0:n_tok, col_key]
            elif isinstance(row_key, int):
                rel = (row_key - self._offset) if row_key >= 0 else (self._last_len + row_key)
                rel = max(0, min(rel, self._n_batch - 1))
                return self._buf[rel, col_key]
        return self._buf[key]

    def __setitem__(self, key, value):
        self.__getitem__(key)[...] = value

def wrap_model_scores_buffer(model):
    """
    Wraps model.scores in BatchRelativeScoresView if model has scores allocated as an ndarray.
    """
    if model is not None and hasattr(model, "scores") and model.scores is not None:
        try:
            if not isinstance(model.scores, BatchRelativeScoresView):
                model.scores = BatchRelativeScoresView(model.scores)
        except Exception as e:
            print(f"[ENGINE] Warning wrapping model scores buffer: {e}")
    return model

def patch_gguf_architecture(model_path: str, new_arch: str = "llama", default_arch: str = None) -> bool:
    """
    Patches general.architecture and associated key prefixes in a GGUF file header
    if it has an unknown architecture string (e.g. 'muse-glimmer').
    Preserves original architecture for Gemma variants natively supported by newer engines.
    Returns True if successfully patched.
    """
    if default_arch and not new_arch:
        new_arch = default_arch
    if not os.path.exists(model_path):
        return False
    try:
        patched_anything = False
        with open(model_path, "r+b") as f:
            magic = f.read(4)
            if magic != b"GGUF":
                return False
            version = struct.unpack("<I", f.read(4))[0]
            tensor_count = struct.unpack("<Q", f.read(8))[0]
            kv_count = struct.unpack("<Q", f.read(8))[0]

            def read_str_meta(file_obj):
                pos = file_obj.tell()
                length = struct.unpack("<Q", file_obj.read(8))[0]
                val_pos = file_obj.read(length)
                return pos, length, val_pos.decode("utf-8", errors="ignore")

            def skip_value(file_obj, val_type):
                if val_type in [0, 1, 7]: file_obj.read(1)
                elif val_type in [2, 3]: file_obj.read(2)
                elif val_type in [4, 5, 6]: file_obj.read(4)
                elif val_type in [10, 11, 12]: file_obj.read(8)
                elif val_type == 8:
                    length = struct.unpack("<Q", file_obj.read(8))[0]
                    file_obj.read(length)
                elif val_type == 9:
                    item_type = struct.unpack("<I", file_obj.read(4))[0]
                    array_len = struct.unpack("<Q", file_obj.read(8))[0]
                    for _ in range(array_len): skip_value(file_obj, item_type)

            # First pass: collect KV keys and find general.architecture
            kv_records = []
            arch_key_info = None

            for _ in range(kv_count):
                key_pos, key_len, key_str = read_str_meta(f)
                val_type = struct.unpack("<I", f.read(4))[0]
                val_start_pos = f.tell()

                if key_str == "general.architecture":
                    val_str_pos, val_str_len, val_str = read_str_meta(f)
                    arch_key_info = (val_str_pos, val_str_len, val_str.rstrip("\x00"))
                elif val_type == 8: # String value type
                    val_str_pos, val_str_len, val_str = read_str_meta(f)
                    kv_records.append((key_pos, key_len, key_str, val_start_pos, val_type, val_str_pos, val_str_len, val_str.rstrip("\x00")))
                    continue
                else:
                    skip_value(f, val_type)

                kv_records.append((key_pos, key_len, key_str, val_start_pos, val_type, None, None, None))

            if not arch_key_info:
                return False

            val_str_pos, val_str_len, orig_arch = arch_key_info
            orig_arch_clean = orig_arch.rstrip("\x00")
            print(f"[GGUF PATCH] Detected architecture string: '{orig_arch_clean}'")

            # Scan key prefixes and string metadata values in file first
            detected_prefix = None
            tokenizer_model = None
            general_name = None
            for rec in kv_records:
                k_str = rec[2].rstrip("\x00")
                val_str = rec[7].rstrip("\x00") if rec[7] else None
                
                # Dynamically determine the current key prefix used in the file
                if ".context_length" in k_str or ".block_count" in k_str:
                    detected_prefix = k_str.split(".")[0].lower()
                    
                if k_str == "tokenizer.ggml.model" and val_str:
                    tokenizer_model = val_str.lower()
                elif k_str in ("general.name", "general.basename") and val_str:
                    general_name = val_str.lower()

            # Known architectures natively supported by llama.cpp
            KNOWN_NATIVE_ARCHS = {
                "llama", "gemma", "gemma2", "gemma3", "gemma3n", "gemma4", "gemma4-assistant",
                "muse", "glimmer", "muse-glimmer", "nemotron", "nemotron_h", "nemotron_h_moe",
                "gpt-oss", "olmo", "olmo2", "olmoe", "phi", "phi2", "phi3", "deepseek",
                "deepseek2", "deepseek3", "qwen", "qwen2", "qwen3", "qwen3moe", "qwen35", "qwen35moe", "qwen4", "qwen4exp", "granite", "granitemoe",
                "granitehybrid", "command-r", "cohere2", "dbrx", "chatglm", "glm4", "glm4moe",
                "rwkv6", "rwkv7", "chameleon", "bitnet", "t5", "t5encoder", "exaone", "exaone4",
                "exaone-moe", "smollm3", "lfm2", "lfm2moe", "mamba", "mamba2", "jamba",
                "starcoder", "starcoder2", "internlm2", "minicpm", "minicpm3"
            }

            orig_arch_lower = orig_arch_clean.lower()
            model_base = os.path.basename(model_path).lower()

            # --- EDGE CASE GUARD PROTOCOL ---
            # Guard 1: Detect damaged Gemma models that were corrupted to 'llama' by a previous buggy patch pass
            is_corrupted_gemma = False
            gemma_restore_arch = None
            if orig_arch_lower == "llama":
                if tokenizer_model and "gemma" in tokenizer_model:
                    is_corrupted_gemma = True
                    gemma_restore_arch = tokenizer_model
                elif general_name and "gemma" in general_name:
                    is_corrupted_gemma = True
                    gemma_restore_arch = "gemma4" if ("gemma-4" in general_name or "gemma4" in general_name) else ("gemma2" if ("gemma-2" in general_name or "gemma2" in general_name) else "gemma")
                elif "gemma" in model_base:
                    is_corrupted_gemma = True
                    gemma_restore_arch = "gemma4" if ("gemma-4" in model_base or "gemma4" in model_base) else ("gemma2" if ("gemma-2" in model_base or "gemma2" in model_base) else "gemma")

            # Determine target architecture
            if is_corrupted_gemma and gemma_restore_arch:
                print(f"[GGUF GUARD] Detected corrupted Gemma model tagged as llama; auto-restoring to '{gemma_restore_arch}'.")
                target_arch = gemma_restore_arch
            elif any(k in orig_arch_lower for k in ("muse", "glimmer")):
                target_arch = orig_arch_clean
            elif any(k in orig_arch_lower for k in ("gemma",)):
                # Gemma variants are native and strictly incompatible with Llama architecture; NEVER patch to llama
                target_arch = orig_arch_clean
            elif orig_arch_lower == "spark2_5":
                # spark2_5 utilizes fused QKV and sliding-window attention; cannot be patched to llama
                print("[GGUF PATCH] 'spark2_5' is a specialized fused-QKV architecture; preserving original architecture string.")
                target_arch = orig_arch_clean
            elif orig_arch_lower in KNOWN_NATIVE_ARCHS:
                target_arch = orig_arch_clean
            elif detected_prefix == "llama":
                target_arch = "llama"
            else:
                target_arch = new_arch or default_arch or orig_arch_clean

            # Patch general.architecture if needed
            if orig_arch_clean != target_arch:
                target_bytes = target_arch.encode("utf-8")
                if len(target_bytes) <= val_str_len:
                    f.seek(val_str_pos + 8) # skip the 8-byte length prefix
                    f.write(target_bytes + b"\x00" * (val_str_len - len(target_bytes)))
                    print(f"[GGUF PATCH] Patched general.architecture: '{orig_arch_clean}' -> '{target_arch}'")
                    patched_anything = True
                else:
                    print(f"[GGUF PATCH] Cannot patch architecture string: '{target_arch}' is longer than '{orig_arch_clean}'")

            # Auto-heal: Repair unrecognized pre-tokenizers (e.g. minicpm5 -> default)
            for rec in kv_records:
                k_str, val_str_p, val_str_l, val_s = rec[2].rstrip("\x00"), rec[5], rec[6], rec[7]
                if k_str == "tokenizer.ggml.pre" and val_s and val_str_p is not None:
                    if val_s.rstrip("\x00").lower() == "minicpm5":
                        new_pre = "default"
                        new_pre_bytes = new_pre.encode("utf-8")
                        if len(new_pre_bytes) <= val_str_l:
                            f.seek(val_str_p + 8)
                            f.write(new_pre_bytes + b"\x00" * (val_str_l - len(new_pre_bytes)))
                            print(f"[GGUF PATCH] Patched tokenizer.ggml.pre: '{val_s}' -> '{new_pre}'")
                            patched_anything = True

            # Auto-heal: If tokenizer.ggml.model was previously corrupted to 'llama' on a Gemma model, restore it back to 'gemma4' or 'gemma'
            if "gemma" in orig_arch_lower or is_corrupted_gemma:
                for rec in kv_records:
                    k_str, val_str_p, val_str_l, val_s = rec[2].rstrip("\x00"), rec[5], rec[6], rec[7]
                    if k_str == "tokenizer.ggml.model" and val_s and "llama" in val_s.lower() and val_str_p is not None:
                        new_val = gemma_restore_arch or ("gemma4" if val_str_l >= 6 else "gemma")
                        new_val_bytes = new_val.encode("utf-8")
                        if len(new_val_bytes) <= val_str_l:
                            f.seek(val_str_p + 8)
                            f.write(new_val_bytes + b"\x00" * (val_str_l - len(new_val_bytes)))
                            print(f"[GGUF RESTORE] Restored '{k_str}' back to '{new_val}' (was corrupted to '{val_s}')")
                            patched_anything = True

            # Patch key prefixes if the detected prefix doesn't match the target architecture
            if detected_prefix and f"{detected_prefix}." != f"{target_arch}.":
                old_prefix = f"{detected_prefix}."
                new_prefix = f"{target_arch}."
                
                if old_prefix != new_prefix:
                    prefix_patched_count = 0
                    for rec in kv_records:
                        key_pos, key_len, key_str = rec[0], rec[1], rec[2]
                        clean_key = key_str.rstrip("\x00")
                        if clean_key.startswith(old_prefix):
                            # Replace prefix, shift the rest of the string, and pad with \x00 at the end
                            new_key_str = new_prefix + clean_key[len(old_prefix):]
                            new_key_bytes = new_key_str.encode("utf-8")
                            
                            if len(new_key_bytes) <= key_len:
                                padded_bytes = new_key_bytes + b"\x00" * (key_len - len(new_key_bytes))
                                f.seek(key_pos + 8) # skip 8-byte length prefix
                                f.write(padded_bytes)
                                prefix_patched_count += 1
                            else:
                                print(f"[GGUF PATCH] Cannot patch key '{clean_key}' because new key '{new_key_str}' is longer.")

                    if prefix_patched_count > 0:
                        print(f"[GGUF PATCH] Patched {prefix_patched_count} KV key prefixes from '{old_prefix}' to '{new_prefix}'")
                        patched_anything = True

        return patched_anything
    except Exception as patch_err:
        print(f"[GGUF PATCH] Failed to patch model architecture: {patch_err}")
        return False


def patch_llama_chat_template_kwargs():
    """
    Ensures llama_cpp.Llama.create_chat_completion forwards chat_template_kwargs
    and enable_thinking to Jinja chat templates and active self.chat_handler instances.
    Safe fallback for unpatched llama-cpp-python wheels in Legacy; no-op if natively supported.
    """
    try:
        import inspect
        import llama_cpp
        orig = getattr(llama_cpp.Llama, "create_chat_completion", None)
        if not orig or getattr(orig, "_chat_template_kwargs_patched", False):
            return

        sig = inspect.signature(orig)
        if "chat_template_kwargs" in sig.parameters:
            return

        from llama_cpp import llama_chat_format

        def _filter_kwargs_for_handler(handler, tpl_kwargs):
            try:
                hsig = inspect.signature(handler)
                if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in hsig.parameters.values()):
                    return tpl_kwargs
                return {k: v for k, v in tpl_kwargs.items() if k in hsig.parameters}
            except Exception:
                return tpl_kwargs

        def wrapped_create_chat_completion(self, *args, chat_template_kwargs=None, **kwargs):
            template_kwargs = dict(chat_template_kwargs or {})
            if "enable_thinking" in kwargs:
                template_kwargs.setdefault("enable_thinking", kwargs.pop("enable_thinking"))

            if template_kwargs:
                active_ch = getattr(self, "chat_handler", None)
                if active_ch is not None:
                    filtered = _filter_kwargs_for_handler(active_ch, template_kwargs)
                    if filtered:
                        def injected_active_handler(**h_kwargs):
                            h_kwargs.update(filtered)
                            return active_ch(**h_kwargs)
                        self.chat_handler = injected_active_handler
                        try:
                            return orig(self, *args, **kwargs)
                        finally:
                            self.chat_handler = active_ch
                    return orig(self, *args, **kwargs)

                fmt = getattr(self, "chat_format", None) or "chat_template.default"
                handlers = getattr(self, "_chat_handlers", {})
                h = handlers.get(fmt) or llama_chat_format.get_chat_completion_handler(fmt)
                if h:
                    filtered = _filter_kwargs_for_handler(h, template_kwargs)
                    if filtered:
                        def injected_handler(**h_kwargs):
                            h_kwargs.update(filtered)
                            return h(**h_kwargs)
                        orig_h = handlers.get(fmt)
                        handlers[fmt] = injected_handler
                        try:
                            return orig(self, *args, **kwargs)
                        finally:
                            if orig_h is not None:
                                handlers[fmt] = orig_h
                            else:
                                handlers.pop(fmt, None)
            return orig(self, *args, **kwargs)

        wrapped_create_chat_completion._chat_template_kwargs_patched = True
        llama_cpp.Llama.create_chat_completion = wrapped_create_chat_completion
    except Exception as e:
        print(f"[THOUGHT HOOK] Notice: create_chat_completion template wrapper skipped: {e}")


# Run once on import
patch_llama_chat_template_kwargs()


def awaken_live_agent(agent_path):
    """Launches the Live Agent as an independent background process and returns the handle."""
    if not os.path.exists(agent_path):
        print(f"Error: Could not find Live Agent at {agent_path}")
        return None
    
    try:
        # Using subprocess.Popen keeps it running in the background.
        if sys.platform == "win32":
            CREATE_NO_WINDOW = 0x08000000
            proc = subprocess.Popen([sys.executable, agent_path], creationflags=CREATE_NO_WINDOW)
        else:
            proc = subprocess.Popen([sys.executable, agent_path])
        return proc
    except Exception as e:
        print(f"Failed to awaken Live Agent: {e}")
        return None

SPAM_PATTERNS = [
    "is not marked as EOG",
    "create_tensor: loading tensor",
    "llama_model_loader: dumping metadata",
    "llm_load_print_meta:",
    "llm_load_tensors:",
    "ggml_cuda_init: found",
    "ggml_backend_cuda_buffer_type_alloc_buffer",
    "load_tensors: loading",
    "loaded:",
    "Llama.generate:",
]

class WidgetLogger:
    """A class to redirect stdout/stderr to a tkinter Text widget."""
    def __init__(self, widget, tag="stdout", chat_template_handler=None):
        self.widget = widget
        self.tag = tag
        self.chat_template_handler = chat_template_handler
        self._ct_lock = threading.Lock()
        self._in_chat_template = False
        self._last_ct_ts = 0.0
        self._pending_queue = queue.SimpleQueue()
        self.original_stream = sys.__stdout__ if tag == "stdout" else sys.__stderr__
        if self.widget is not None and threading.current_thread() is threading.main_thread():
            try:
                self.widget.after(50, self._poll_queue)
            except Exception:
                pass

    def is_in_chat_template(self):
        with self._ct_lock:
            return self._in_chat_template

    def _is_chat_template_chunk(self, text):
        low = text.lower()
        with self._ct_lock:
            if "chat_template" in low or "chat template" in low:
                self._in_chat_template = True
                self._last_ct_ts = time.time()
                return True
            if self._in_chat_template and (time.time() - self._last_ct_ts) < 2.0:
                stripped = text.strip()
                if not stripped or any(tok in text for tok in ("{%", "%}", "{{", "}}", "add_generation_prompt", "bos_token", "eos_token", "messages")) or text.startswith((" ", "\t")):
                    self._last_ct_ts = time.time()
                    return True
                self._in_chat_template = False
            if len(text) > 200 and "{%" in text and "{{" in text:
                self._in_chat_template = True
                self._last_ct_ts = time.time()
                return True
            return False

    def write(self, text):
        # Filtering spam patterns (preserve chat template dumps for collapsible error log)
        is_ct = self._is_chat_template_chunk(text)
        if not is_ct and any(p in text for p in SPAM_PATTERNS):
            return

        if self.tag == "stdout" and any(k in text for k in ("Traceback (most recent call last):", "[INTERNAL ERROR]", "[APEX ERROR]", "[ERROR]")):
            if sys.stderr is not self and sys.stderr is not None:
                try:
                    sys.stderr.write(text)
                    return
                except Exception:
                    pass

        self._pending_queue.put((is_ct, text))
        if threading.current_thread() is threading.main_thread():
            self._flush_queue()

    def _poll_queue(self):
        self._flush_queue()
        try:
            if self.widget and hasattr(self.widget, 'winfo_exists') and self.widget.winfo_exists():
                self.widget.after(50, self._poll_queue)
        except Exception:
            pass

    def _flush_queue(self):
        items = []
        for _ in range(500):
            try:
                items.append(self._pending_queue.get_nowait())
            except queue.Empty:
                break
        if not items:
            return

        widget_ok = False
        try:
            widget_ok = bool(tk._default_root and self.widget and hasattr(self.widget, 'winfo_exists') and self.widget.winfo_exists())
        except Exception:
            widget_ok = False

        if not widget_ok:
            for _, text in items:
                try:
                    self.original_stream.write(text)
                except Exception:
                    pass
            return

        normal_buf = []
        for is_ct, text in items:
            if is_ct and callable(self.chat_template_handler):
                if normal_buf:
                    self._write_to_widget("".join(normal_buf))
                    normal_buf.clear()
                try:
                    self.chat_template_handler(text)
                    continue
                except Exception:
                    pass
            normal_buf.append(text)
        if normal_buf:
            self._write_to_widget("".join(normal_buf))

    def _write_to_widget(self, text):
        try:
            if hasattr(self.widget, 'winfo_exists') and self.widget.winfo_exists():
                is_scrolled_up = self.widget.yview()[1] < 0.99
                
                self.widget.config(state='normal')
                self.widget.insert(tk.END, text, (self.tag,))
                
                # Trim widget memory overhead (keep max ~3000 lines)
                if int(float(self.widget.index('end-1c'))) > 3000:
                    self.widget.delete("1.0", "500.0")
                
                if not is_scrolled_up:
                    self.widget.see(tk.END)
                    
                self.widget.config(state='disabled')
        except tk.TclError: pass

    def flush(self):
        if threading.current_thread() is threading.main_thread():
            self._flush_queue()
        try: self.original_stream.flush()
        except: pass

class FileAndWidgetLogger:
    """Redirects stdout/stderr to both a widget and a file."""
    def __init__(self, widget, log_file, tag="stderr", chat_template_handler=None):
        self.widget_logger = WidgetLogger(widget, tag, chat_template_handler=chat_template_handler)
        self.log_file = log_file
        self.original_stream = sys.__stderr__
        self._file_lock = threading.Lock()
        self._log_fp = None
        try:
            log_dir = os.path.dirname(log_file)
            if log_dir and not os.path.exists(log_dir): os.makedirs(log_dir, exist_ok=True)
            self._log_fp = open(self.log_file, 'a', encoding='utf-8', buffering=1)
            self._log_fp.write(f"\n--- Log session started at {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            atexit.register(self.close)
        except Exception as e:
            self._log_fp = None
            self.original_stream.write(f"FATAL: Failed to initialize log file {self.log_file}: {e}\n")

    def close(self):
        with self._file_lock:
            if self._log_fp is not None:
                try:
                    self._log_fp.flush()
                    self._log_fp.close()
                except Exception:
                    pass
                self._log_fp = None

    def write(self, text):
        # Filtering spam patterns (preserve chat template chunks)
        low = text.lower()
        is_ct_hint = ("chat_template" in low or "chat template" in low or self.widget_logger.is_in_chat_template())
        if not is_ct_hint and any(p in text for p in SPAM_PATTERNS):
            return

        self.widget_logger.write(text)
        try:
            with self._file_lock:
                if self._log_fp is not None:
                    self._log_fp.write(text)
                else:
                    with open(self.log_file, 'a', encoding='utf-8') as f: f.write(text)
        except Exception as e:
            try:
                self.original_stream.write(f"FATAL: Failed to write to log file: {e}\n")
                self.original_stream.write(text + "\n")
            except: pass

    def flush(self):
        with self._file_lock:
            if self._log_fp is not None:
                try:
                    self._log_fp.flush()
                except Exception:
                    pass
        self.widget_logger.flush()


class LoadingScreen:
    """A visual loading splash screen that runs before the engine initializes."""
    def __init__(self, root):
        self.root = tk.Toplevel(root)
        self.root.overrideredirect(True)
        self.animation_frames = []
        self.current_frame_index = 0
        self.animation_id = None
        self.width, self.height = 360, 380

        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        x = (screen_width // 2) - (self.width // 2)
        y = (screen_height // 2) - (self.height // 2)
        self.root.geometry(f'{self.width}x{self.height}+{x}+{y}')

        self.canvas = tk.Canvas(self.root, width=self.width, height=self.height, bg="#000000", highlightthickness=0)
        self.canvas.pack()
        self.load_animation_images()
        self.canvas.create_text(self.width / 2, self.height - 52, text="Serenity is Awakening...", font=("Open Sans", 11, "bold"), fill="#FFFFFF", tags="splash_text")
        self.canvas.create_text(self.width / 2, self.height - 24, text="Patience is a Virtue...", font=("Open Sans", 9, "italic"), fill="#00FFCC", tags="splash_text")
        self.root.lift()
        self.root.attributes("-topmost", True)

    def load_animation_images(self):
        try:
            image_folder = MEDIA_DIR
            if not os.path.isdir(image_folder):
                print(f"Loading Screen: Media folder not found at {image_folder}", file=sys.stderr)
                return

            for state in ANIMATION_SEQUENCE:
                filename = f"{state}.png"
                if state == "serene_serenity" or state == "idle_nemo": filename = "Serene_Serenity.jpg"
                img_path = os.path.join(image_folder, filename)
                if not os.path.exists(img_path): continue
                with Image.open(img_path) as img:
                    img.thumbnail((self.width - 40, self.height - 110), Image.Resampling.LANCZOS)
                    self.animation_frames.append(ImageTk.PhotoImage(img))
        except Exception as e:
            print(f"Animation load error: {e}", file=sys.stderr)
            
    def start_animation(self):
        if self.animation_frames:
            self.update_animation()

    def update_animation(self):
        if not self.animation_frames or not self.root.winfo_exists(): return
        frame = self.animation_frames[self.current_frame_index]
        self.canvas.delete("anim")
        self.canvas.create_image(self.width / 2, (self.height - 85) / 2 + 10, image=frame, tags="anim")
        self.canvas.tag_raise("splash_text")
        self.current_frame_index = (self.current_frame_index + 1) % len(self.animation_frames)
        self.animation_id = self.root.after(1000, self.update_animation)

    def stop_and_destroy(self):
        try: self.root.after_cancel(self.animation_id)
        except: pass
        self.animation_id = None
        if self.root.winfo_exists(): self.root.destroy()

class HardwareProfile:
    """Auto-detects CPU cores and RAM to optimize inference and background tasking."""
    
    enable_high_dpi_awareness = staticmethod(enable_high_dpi_awareness)
    
    @staticmethod
    def initialize_gpu_acceleration():
        """Links bundled Misc/CUDA DLLs first, then adds the latest system CUDA toolkit to the DLL search path."""
        if sys.platform != "win32": return

        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bundled_candidates = [os.path.join(repo_root, "Misc", "CUDA")]
        if getattr(sys, "frozen", False):
            bundled_candidates.insert(0, os.path.join(os.path.dirname(sys.executable), "Misc", "CUDA"))

        cur_path_parts = os.environ.get("PATH", "").split(os.pathsep)
        for local_cuda in bundled_candidates:
            if os.path.isdir(local_cuda):
                try:
                    if hasattr(os, 'add_dll_directory'):
                        os.add_dll_directory(local_cuda)
                    if local_cuda not in cur_path_parts:
                        os.environ["PATH"] = local_cuda + os.pathsep + os.environ.get("PATH", "")
                        cur_path_parts.insert(0, local_cuda)
                    print(f"[HARDWARE] Apex Bundled CUDA Link Established: {local_cuda}")
                except Exception as e:
                    print(f"[HARDWARE] Bundled CUDA DLL Link Failed ({local_cuda}): {e}")
                break

        import glob
        cuda_path = None
        base_install = r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA"
        
        if os.path.exists(base_install):
            versions = glob.glob(os.path.join(base_install, "v*")) 
            if versions:
                v12 = [v for v in versions if os.path.basename(v).startswith("v12")]
                selected = sorted(v12)[-1] if v12 else sorted(versions)[-1]
                cuda_path = os.path.join(selected, "bin")
        
        if not cuda_path:
            cuda_path = os.environ.get('CUDA_PATH') or os.environ.get('CUDA_HOME')
            if cuda_path and not cuda_path.endswith("bin"):
                cuda_path = os.path.join(cuda_path, "bin")

        if cuda_path and os.path.isdir(cuda_path) and hasattr(os, 'add_dll_directory'):
            try:
                os.add_dll_directory(cuda_path)
                # Also add the lib/x64 path where cublas lives
                lib_path = os.path.join(os.path.dirname(cuda_path), "lib", "x64")
                if os.path.exists(lib_path) and os.path.isdir(lib_path):
                    os.add_dll_directory(lib_path)
                print(f"[HARDWARE] Apex CUDA Link Established: {cuda_path}")
            except Exception as e:
                print(f"[HARDWARE] CUDA DLL Link Failed: {e}")
    
    @staticmethod
    def get_cpu_info():
        """Returns physical and logical core counts."""
        try:
            import psutil
            physical = psutil.cpu_count(logical=False)
            logical = psutil.cpu_count(logical=True)
            return {"physical": physical, "logical": logical}
        except:
            return {"physical": 4, "logical": 8} # Fallback

    @staticmethod
    def get_optimal_threads(is_draft: bool = False) -> int:
        """
        Dynamically determines optimal thread count based on physical and logical core availability.
        Prevents over-threading and thread contention on 4-thread or 8-thread CPUs.
        """
        try:
            import psutil
            physical = psutil.cpu_count(logical=False) or 4
            logical = psutil.cpu_count(logical=True) or 8
            
            if is_draft:
                return max(2, min(4, physical // 2))
                
            if physical <= 4:
                return max(1, min(physical, logical - 1 if logical > 1 else 1))
            else:
                return min(8, physical)
        except Exception:
            return 2 if is_draft else 4


    @staticmethod
    def get_total_ram_gb():
        """Returns total system RAM in GB."""
        try:
            import psutil
            total_bytes = psutil.virtual_memory().total
            return total_bytes / (1024 ** 3)
        except:
            return 8.0 # Fallback

    @staticmethod
    def get_dynamic_core_mask():
        try:
            import psutil
            total = psutil.cpu_count(logical=True)
            if total is None: return None
            if total < 4: return list(range(total))
            if total == 4: return list(range(3)) # Reserve 1
            return list(range(total - 2)) # Reserve 2 for 5+
        except: return None

    @staticmethod
    def get_dynamic_e_core_mask():
        try:
            import psutil
            total = psutil.cpu_count(logical=True)
            if total is None: return None
            if total < 4: return list(range(total))
            if total == 4: return [3] # Focus background on the 1 reserved core
            return [total - 2, total - 1] # Focus background on the 2 reserved cores
        except: return None

    @staticmethod
    def pin_to_p_cores():
        """
        Dynamically assign heavy Inference/Vision tasks to P-core threads/main cores.
        """
        try:
            import psutil
            p = psutil.Process()
            mask = HardwareProfile.get_dynamic_core_mask() or list(range(psutil.cpu_count(logical=True)))
            p.cpu_affinity(mask)
            print("[HARDWARE] Pinning Active (Main Cores)")
        except Exception as e:
            print(f"[HARDWARE] Pinning failed: {e}")

    @staticmethod
    def pin_to_e_cores():
        """Assign background 'Crusher' tasks to reserved/E-core threads."""
        try:
            import psutil
            p = psutil.Process()
            mask = HardwareProfile.get_dynamic_e_core_mask() or list(range(psutil.cpu_count(logical=True)))
            p.cpu_affinity(mask)
            print("[HARDWARE] Background/E-Core Pinning Active")
        except Exception as e:
            print(f"[HARDWARE] background pinning failed: {e}")

    @staticmethod
    def release_cores():
        """Resets affinity to all available cores."""
        try:
            import psutil
            p = psutil.Process()
            count = psutil.cpu_count()
            if count:
                p.cpu_affinity(list(range(count)))
        except: pass

    @staticmethod
    def set_priority(level="normal"):
        try:
            import psutil
            import os
            p = psutil.Process(os.getpid())
            if level == "high":
                p.nice(psutil.HIGH_PRIORITY_CLASS if os.name == 'nt' else -10)
            elif level == "above_normal":
                p.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS if os.name == 'nt' else -5)
                print("[APEX] Priority elevated to ABOVE_NORMAL.")
            else:
                p.nice(psutil.NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0)
        except Exception as e:
            print(f"[HARDWARE] Priority set failed: {e}")


class MediaProcessor:
    """Consolidated engine for auto-watching and batch processing media."""
    def __init__(self, chatbot_app):
        self.app = chatbot_app
        self.stop_event = chatbot_app.stop_process
        self._watcher_thread = None

    def start_watcher(self, folder_path):
        if self._watcher_thread and self._watcher_thread.is_alive():
            return
        self._watcher_thread = threading.Thread(target=self._watcher_loop, args=(folder_path,), daemon=True)
        self._watcher_thread.start()
        print(f"[MEDIA] Watcher started on: {folder_path}")

    def _watcher_loop(self, folder_path):
        """Background file watching loop."""
        known_files = None
        while not self.stop_event.is_set():
            try:
                current_files = set(os.listdir(folder_path))
                if known_files is None:
                    known_files = current_files
                else:
                    new_files = current_files - known_files
                    for f in new_files:
                        if f.endswith((".mp4", ".mkv", ".avi", ".mov")):
                            if self.stop_event.wait(2):
                                return
                            full_path = os.path.join(folder_path, f)
                            root = getattr(self.app, "root", None)
                            if root is not None:
                                try:
                                    root.after(0, lambda p=full_path: self.app.initiate_vision_analysis("video", p, "Analyze recent gameplay."))
                                except Exception:
                                    pass
                    known_files = current_files
                self.stop_event.wait(5)
            except Exception:
                self.stop_event.wait(10)

    @staticmethod
    def get_adaptive_chunk_size(current_size, success):
        """Reduces chunk size by 20% on failure."""
        if not success:
            new_size = int(current_size * 0.8)
            return max(new_size, 1)
        return current_size

class SystemMonitor:
    """Handles GPU/CPU stats monitoring in a separate thread."""
    def __init__(self, chatbot_app):
        self.app = chatbot_app
        self.gpu_handle = None
        self.stop_event = chatbot_app.stop_process
        self.process_queue = chatbot_app.process_queue

    def start(self):
        if nvidia_ml:
            try:
                nvidia_ml.nvmlInit()
                self.gpu_handle = nvidia_ml.nvmlDeviceGetHandleByIndex(0)
                if self.app is not None:
                    self.app.gpu_handle = self.gpu_handle
            except Exception:
                self.gpu_handle = None
            
        threading.Thread(target=self._stats_loop, daemon=True).start()

    @staticmethod
    def _get_cpu_temp(wmi_cimv2=None, wmi_cache=None):
        # 1. Cross-platform / psutil sensors_temperatures
        try:
            if hasattr(psutil, "sensors_temperatures"):
                temps = psutil.sensors_temperatures()
                if temps:
                    for name, entries in temps.items():
                        if entries and entries[0].current > 0:
                            return f"{entries[0].current:.0f}°C"
        except Exception: pass

        # 2. LibreHardwareMonitor / OpenHardwareMonitor via win32com
        for key, ns in (("lhm", "root\\LibreHardwareMonitor"), ("ohm", "root\\OpenHardwareMonitor")):
            try:
                if wmi_cache is not None:
                    w = wmi_cache.get(key)
                    if w is None:
                        continue
                else:
                    import win32com.client
                    w = win32com.client.GetObject(f"winmgmts:\\\\.\\{ns}")
                sensors = w.ExecQuery("SELECT SensorType, Name, Value FROM Sensor")
                for s in sensors:
                    if s.SensorType == 'Temperature' and 'cpu' in str(s.Name).lower():
                        return f"{float(s.Value):.0f}°C"
            except Exception: pass

        # 3. Windows ThermalZoneInformation (root\\cimv2 standard perf counters, non-admin)
        if wmi_cimv2 is None and wmi_cache is None:
            try:
                import win32com.client
                wmi_cimv2 = win32com.client.GetObject("winmgmts:\\\\.\\root\\cimv2")
            except Exception: pass
        if wmi_cimv2:
            try:
                tzs = wmi_cimv2.ExecQuery("SELECT HighPrecisionTemperature, Temperature FROM Win32_PerfFormattedData_Counters_ThermalZoneInformation")
                for tz in tzs:
                    hp = getattr(tz, "HighPrecisionTemperature", None)
                    t = getattr(tz, "Temperature", None)
                    if hp is not None:
                        try:
                            hp_val = float(hp)
                            if hp_val > 2730:
                                c = (hp_val / 10.0) - 273.15
                                if 0 < c < 125:
                                    return f"{c:.0f}°C"
                        except Exception: pass
                    if t is not None:
                        try:
                            t_val = float(t)
                            if t_val > 273:
                                c = t_val - 273.15
                                if 0 < c < 125:
                                    return f"{c:.0f}°C"
                        except Exception: pass
            except Exception: pass

        # 4. MSAcpi_ThermalZoneTemperature (root\\wmi, admin fallback; re-probe if cache missed)
        try:
            w_wmi = wmi_cache.get("wmi") if wmi_cache is not None else None
            if w_wmi is None:
                import win32com.client
                w_wmi = win32com.client.GetObject("winmgmts:\\\\.\\root\\wmi")
                if wmi_cache is not None:
                    wmi_cache["wmi"] = w_wmi
            temp_info = w_wmi.ExecQuery("SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature")
            for t in temp_info:
                c = (float(t.CurrentTemperature) / 10.0) - 273.15
                if 0 < c < 125:
                    return f"{c:.0f}°C"
        except Exception:
            pass

        # 5. Win32_TemperatureProbe (non-admin CIMV2 probe fallback)
        if wmi_cimv2:
            try:
                for p in wmi_cimv2.ExecQuery("SELECT CurrentReading FROM Win32_TemperatureProbe"):
                    val = getattr(p, "CurrentReading", None)
                    if val is not None:
                        c = float(val) / 10.0 if float(val) > 150 else float(val)
                        if 0 < c < 125:
                            return f"{c:.0f}°C"
            except Exception:
                pass

        return "N/A"

    @staticmethod
    def _get_cpu_power(wmi_cimv2=None, cpu_pct=None, wmi_cache=None):
        # 1. LibreHardwareMonitor / OpenHardwareMonitor
        for key, ns in (("lhm", "root\\LibreHardwareMonitor"), ("ohm", "root\\OpenHardwareMonitor")):
            try:
                if wmi_cache is not None:
                    w = wmi_cache.get(key)
                    if w is None:
                        continue
                else:
                    import win32com.client
                    w = win32com.client.GetObject(f"winmgmts:\\\\.\\{ns}")
                sensors = w.ExecQuery("SELECT SensorType, Name, Value FROM Sensor")
                for s in sensors:
                    if s.SensorType == 'Power' and 'cpu' in str(s.Name).lower():
                        return f"{float(s.Value):.1f}W"
            except Exception: pass

        # 2. Windows RAPL Energy Meter Counters (root\\cimv2, non-admin)
        if wmi_cimv2 is None and wmi_cache is None:
            try:
                import win32com.client
                wmi_cimv2 = win32com.client.GetObject("winmgmts:\\\\.\\root\\cimv2")
            except Exception: pass
        if wmi_cimv2:
            try:
                meters = wmi_cimv2.ExecQuery("SELECT Name, Power FROM Win32_PerfFormattedData_PowerMeterCounter_EnergyMeter")
                for m in meters:
                    name = str(getattr(m, "Name", "")).lower()
                    if any(k in name for k in ("pkg", "package", "cpu", "pp0")):
                        try:
                            pwr_mw = float(m.Power)
                            if pwr_mw > 0:
                                return f"{pwr_mw / 1000.0:.1f}W"
                        except Exception: pass
            except Exception: pass

        # 3. Dynamic Load-based TDP Power Estimation Fallback
        try:
            pct = cpu_pct if cpu_pct is not None else psutil.cpu_percent()
            # Standard desktop/mobile TDP curve: Idle base ~8-12W up to 65-125W
            est_watts = 10.0 + (float(pct) / 100.0) * 55.0
            return f"{est_watts:.1f}W"
        except Exception: pass

        return "N/A"

    @staticmethod
    def _get_shared_vram_used_bytes(wmi_cimv2=None):
        if wmi_cimv2 is None:
            try:
                import win32com.client
                wmi_cimv2 = win32com.client.GetObject("winmgmts:\\\\.\\root\\cimv2")
            except Exception: pass
        if wmi_cimv2:
            try:
                perf = wmi_cimv2.ExecQuery("SELECT SharedUsage FROM Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory")
                if perf:
                    total_shared = sum(int(getattr(p, 'SharedUsage', 0)) for p in perf if getattr(p, 'SharedUsage', None) is not None)
                    if total_shared > 0:
                        return total_shared
            except Exception: pass
        return 0

    @staticmethod
    def _get_gpu_adapter_counters(wmi_cimv2=None):
        """Fallback for non-NVML / integrated GPUs via Windows WMI GPU counters."""
        if wmi_cimv2 is None:
            try:
                import win32com.client
                wmi_cimv2 = win32com.client.GetObject("winmgmts:\\\\.\\root\\cimv2")
            except Exception: pass
        ded_used = 0
        shared_used = 0
        if wmi_cimv2:
            try:
                perf = wmi_cimv2.ExecQuery("SELECT DedicatedUsage, SharedUsage FROM Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory")
                for p in perf:
                    ded_val = getattr(p, 'DedicatedUsage', 0)
                    sh_val = getattr(p, 'SharedUsage', 0)
                    if ded_val: ded_used += int(ded_val)
                    if sh_val: shared_used += int(sh_val)
            except Exception: pass
        return ded_used, shared_used

    def _stats_loop(self):
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception: pass

        wmi_cache = {}
        try:
            import win32com.client
            for key, ns in (
                ("cimv2", "root\\cimv2"),
                ("lhm", "root\\LibreHardwareMonitor"),
                ("ohm", "root\\OpenHardwareMonitor"),
                ("wmi", "root\\wmi"),
            ):
                try:
                    wmi_cache[key] = win32com.client.GetObject(f"winmgmts:\\\\.\\{ns}")
                except Exception:
                    wmi_cache[key] = None
        except Exception: pass
        wmi_cimv2 = wmi_cache.get("cimv2")

        try:
            while not self.stop_event.is_set():
                try:
                    stats = {}
                    
                    # System Stats (CPU, RAM, Temp, Power)
                    p = psutil.Process()
                    with p.oneshot():
                        vm = psutil.virtual_memory()
                        cpu_pct_val = psutil.cpu_percent()
                        stats["CPU"] = f"{cpu_pct_val:.1f}%"
                        stats["RAM"] = f"{vm.used / (1024**2):.0f} / {vm.total / (1024**2):.0f} MB"
                    
                    stats["CPU Temp"] = SystemMonitor._get_cpu_temp(wmi_cimv2, wmi_cache=wmi_cache)
                    stats["CPU Power"] = SystemMonitor._get_cpu_power(wmi_cimv2, cpu_pct_val, wmi_cache=wmi_cache)
                    
                    # GPU Stats (NVML & Shared VRAM)
                    shared_total_gb = vm.total / (2 * 1024**3)
                    if nvidia_ml and self.gpu_handle:
                        try:
                            util = nvidia_ml.nvmlDeviceGetUtilizationRates(self.gpu_handle)
                            mem = nvidia_ml.nvmlDeviceGetMemoryInfo(self.gpu_handle)
                            temp = nvidia_ml.nvmlDeviceGetTemperature(self.gpu_handle, nvidia_ml.NVML_TEMPERATURE_GPU)
                            
                            ded_used_gb = mem.used / (1024**3)
                            ded_total_gb = mem.total / (1024**3)
                            
                            shared_used_bytes = SystemMonitor._get_shared_vram_used_bytes(wmi_cimv2)
                            shared_used_gb = shared_used_bytes / (1024**3)
                            
                            tot_used_gb = ded_used_gb + shared_used_gb
                            tot_total_gb = ded_total_gb + shared_total_gb
                            
                            stats["GPU Use"] = f"{util.gpu}%"
                            stats["VRAM"] = f"{mem.used / (1024**2):.0f} / {mem.total / (1024**2):.0f} MB"
                            stats["Shared VRAM"] = f"{shared_used_gb:.2f} / {shared_total_gb:.1f} GB"
                            stats["Total VRAM"] = f"{tot_used_gb:.2f} / {tot_total_gb:.1f} GB"
                            stats["GPU Temp"] = f"{temp}°C"
                            
                            try:
                                pwr_mw = nvidia_ml.nvmlDeviceGetPowerUsage(self.gpu_handle)
                                stats["Power"] = pwr_mw / 1000.0
                            except Exception: pass
                        except Exception: pass
                    else:
                        # Non-NVML / Integrated GPU fallback
                        try:
                            ded_used_bytes, shared_used_bytes = SystemMonitor._get_gpu_adapter_counters(wmi_cimv2)
                            shared_used_gb = shared_used_bytes / (1024**3)
                            ded_used_mb = ded_used_bytes / (1024**2)
                            ded_used_gb = ded_used_bytes / (1024**3)
                            tot_used_gb = ded_used_gb + shared_used_gb
                            
                            stats["GPU Use"] = "0%"
                            stats["VRAM"] = f"{ded_used_mb:.0f} MB"
                            stats["Shared VRAM"] = f"{shared_used_gb:.2f} / {shared_total_gb:.1f} GB"
                            stats["Total VRAM"] = f"{tot_used_gb:.2f} GB"
                            stats["GPU Temp"] = "N/A"
                            stats["Power"] = "N/A"
                        except Exception: pass
                    
                    self.process_queue.put({"status": "stats_update", "stats": stats})
                except Exception: pass
                time.sleep(2)
        finally:
            wmi_cimv2 = None
            wmi_cache.clear()
            try:
                import pythoncom
                pythoncom.CoUninitialize()
            except Exception: pass

def log_uncaught_exception(exc_type, exc_value, exc_traceback):
    """Catches fatal app crashes and saves them to error_log.txt"""
    if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
        return
    error_log_file = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0] if hasattr(sys, 'frozen') else __file__)), "Logs", "error_log.txt")
    try:
        os.makedirs(os.path.dirname(error_log_file), exist_ok=True)
        with open(error_log_file, "a", encoding='utf-8') as f:
            f.write("\n--- UNCAUGHT EXCEPTION ---\n")
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("".join(traceback.format_exception(exc_type, exc_value, exc_traceback)))
            f.write("--- END EXCEPTION ---\n")
    except: pass
    print("--- UNCAUGHT EXCEPTION ---", file=sys.__stderr__)
    traceback.print_exception(exc_type, exc_value, exc_traceback, file=sys.__stderr__)
    for _stream in (sys.stdout, sys.stderr):
        try:
            if _stream is not None and callable(getattr(_stream, "flush", None)):
                _stream.flush()
        except Exception:
            pass
    
    try:
        root = tk.Tk(); root.withdraw()
        messagebox.showerror("Fatal Error", f"A critical error occurred. Please check {os.path.basename(error_log_file)} for details.")
        root.destroy()
    except: pass
_FAULT_LOG_FILE = None


def _close_fault_log():
    global _FAULT_LOG_FILE
    if _FAULT_LOG_FILE is not None:
        try:
            faulthandler.disable()
        except Exception:
            pass
        try:
            _FAULT_LOG_FILE.close()
        except Exception:
            pass
        _FAULT_LOG_FILE = None


def enable_fault_debugging():
    """Enables faulthandler to capture segfaults and hard crashes."""
    global _FAULT_LOG_FILE
    try:
        # Use a dedicated file for faulthandler to avoid mixing with regular logs
        log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Logs")
        if not os.path.exists(log_dir): os.makedirs(log_dir, exist_ok=True)
        _close_fault_log()
        _FAULT_LOG_FILE = open(os.path.join(log_dir, "fault_log.txt"), "a", encoding="utf-8")
        atexit.register(_close_fault_log)
        faulthandler.enable(file=_FAULT_LOG_FILE, all_threads=True)
        print("[DEBUG] Faulthandler enabled. Hard crashes will be logged to Logs/fault_log.txt")
    except Exception as e:
        print(f"[DEBUG] Failed to enable faulthandler: {e}")


# --- GIL-free Thread-Safety Utilities (Python 3.13/3.14+) ---
class ThreadSafeDict(dict):
    """
    A thread-safe dictionary subclass wrapper designed for GIL-free Python (3.13/3.14+).
    Uses a reentrant lock to synchronize all read, write, and deletion operations.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._lock = threading.RLock()

    def __getitem__(self, key):
        with self._lock:
            return super().__getitem__(key)

    def __setitem__(self, key, value):
        with self._lock:
            super().__setitem__(key, value)

    def __delitem__(self, key):
        with self._lock:
            super().__delitem__(key)

    def __contains__(self, key):
        with self._lock:
            return super().__contains__(key)

    def get(self, key, default=None):
        with self._lock:
            return super().get(key, default)

    def setdefault(self, key, default=None):
        with self._lock:
            return super().setdefault(key, default)

    def pop(self, key, default=None):
        with self._lock:
            return super().pop(key, default)

    def popitem(self):
        with self._lock:
            return super().popitem()

    def clear(self):
        with self._lock:
            super().clear()

    def update(self, *args, **kwargs):
        with self._lock:
            super().update(*args, **kwargs)

    def keys(self):
        with self._lock:
            return list(super().keys())

    def values(self):
        with self._lock:
            return list(super().values())

    def items(self):
        with self._lock:
            return list(super().items())

    def copy(self):
        with self._lock:
            return ThreadSafeDict(super().copy())

    def __len__(self):
        with self._lock:
            return super().__len__()

    def __repr__(self):
        with self._lock:
            return super().__repr__()


class ThreadSafeList(list):
    """
    A thread-safe list subclass wrapper designed for GIL-free Python (3.13/3.14+).
    Uses a reentrant lock to synchronize all read, write, and iteration operations.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._lock = threading.RLock()

    def append(self, item):
        with self._lock:
            super().append(item)

    def extend(self, iterable):
        with self._lock:
            super().extend(iterable)

    def insert(self, index, item):
        with self._lock:
            super().insert(index, item)

    def remove(self, item):
        with self._lock:
            super().remove(item)

    def pop(self, index=-1):
        with self._lock:
            return super().pop(index)

    def clear(self):
        with self._lock:
            super().clear()

    def __getitem__(self, index):
        with self._lock:
            if isinstance(index, slice):
                return ThreadSafeList(super().__getitem__(index))
            return super().__getitem__(index)

    def __setitem__(self, index, value):
        with self._lock:
            super().__setitem__(index, value)

    def __delitem__(self, index):
        with self._lock:
            super().__delitem__(index)

    def __len__(self):
        with self._lock:
            return super().__len__()

    def __iter__(self):
        with self._lock:
            return iter(list(super().__iter__()))

    def __repr__(self):
        with self._lock:
            return super().__repr__()

    def copy(self):
        with self._lock:
            return ThreadSafeList(super().copy())


class DynamicStatusWidget(tk.Frame):
    """
    Advanced configurable status & loading display for SerenityPC.
    Supports:
    - Active Generation Tasks (prefill, reasoning, generating, loading, synthesis)
    - Percentage Gauge (Model loading % & TTFT / Estimated completion)
    - Selectable Canvas Animations (Spinner, Pulse, Orbit)
    - Serenity Prayer with smooth text fading
    - DMN Idle Timer
    - Hybrid / Smart mode (Auto-switches states and reports final t/s)
    - Fallback telemetry info (Persona level, KV cache size/quant)
    """
    def __init__(self, parent, app=None, *args, **kwargs):
        super().__init__(parent, bg=THEME["bg_color"], *args, **kwargs)
        self.app = app
        
        # State trackers
        self._is_active = False
        self._current_phase = "idle"
        self._start_time = 0.0
        self._ttft = 0.0
        self._token_count = 0
        self._tokens_per_sec = 0.0
        self._estimated_total_tokens = 0
        self._status_text = "Ready"
        self._anim_angle = 0
        self._anim_job = None
        self._prayer_idx = 0
        self._prayer_alpha = 0.0
        self._prayer_direction = 1
        self._prayer_pause_counter = 0
        self._idle_start_time = time.time()
        self._idle_timer_job = None
        
        # UI Components
        self.header_frame = tk.Frame(self, bg=THEME["bg_color"])
        self.header_frame.pack(side=tk.TOP, fill=tk.X, padx=5, pady=2)
        
        lbl_font = self.app.fonts["italic"] if self.app and hasattr(self.app, "fonts") and "italic" in self.app.fonts else ("Segoe UI", 10, "italic")
        tel_font = self.app.fonts["stats"] if self.app and hasattr(self.app, "fonts") and "stats" in self.app.fonts else ("Consolas", 8)
        gauge_font = self.app.fonts["stats_bold"] if self.app and hasattr(self.app, "fonts") and "stats_bold" in self.app.fonts else ("Consolas", 8, "bold")
        task_font = self.app.fonts["stats"] if self.app and hasattr(self.app, "fonts") and "stats" in self.app.fonts else ("Consolas", 8)
        
        self.label = tk.Label(
            self.header_frame, text="System: Ready", font=lbl_font,
            fg=THEME["electric_blue"], bg=THEME["bg_color"], anchor="w"
        )
        self.label.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)

        self.telemetry_label = tk.Label(
            self.header_frame, text="", font=tel_font,
            fg="#888888", bg=THEME["bg_color"], anchor="e"
        )
        self.telemetry_label.pack(side=tk.RIGHT, padx=5)

        self.progress_container = tk.Frame(self, bg=THEME["bg_color"])
        self.progress_container.pack(side=tk.TOP, fill=tk.X, padx=5, pady=(0, 2))

        self.progress = ttk.Progressbar(self.progress_container, mode='determinate', length=150)
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        self.gauge_label = tk.Label(
            self.progress_container, text="", font=gauge_font,
            fg="#00ffcc", bg=THEME["bg_color"], width=18, anchor="e"
        )
        self.gauge_label.pack(side=tk.RIGHT, padx=5)

        self.anim_canvas = tk.Canvas(self.header_frame, width=24, height=24, bg=THEME["bg_color"], highlightthickness=0)
        
        self.tasks_frame = tk.Frame(self, bg=THEME["bg_color"])
        self.task_lines_label = tk.Label(
            self.tasks_frame, text="", font=task_font,
            fg="#a0c0e0", bg=THEME["bg_color"], justify=tk.LEFT, anchor="w"
        )
        self.task_lines_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        self.prayer_label = tk.Label(
            self, text="", font=lbl_font,
            fg=THEME["electric_blue"], bg=THEME["bg_color"], justify=tk.CENTER
        )

        self._start_idle_loop()

    def _get_config(self, key, default):
        if self.app and hasattr(self.app, 'config'):
            return self.app.config.get(key, default)
        return default

    def set_phase(self, phase: str, details: str = "", tokens: int = 0, speed: float = 0.0, progress_val: float = -1):
        if not self.winfo_exists(): return
        self._current_phase = phase
        if tokens > 0: self._token_count = tokens
        if speed > 0: self._tokens_per_sec = speed

        mode = self._get_config("status_bar_mode", "hybrid")
        
        if phase == "loading":
            self._status_text = f"[Loading Model] {details}"
            if progress_val >= 0:
                self.progress["mode"] = "determinate"
                self.progress["value"] = progress_val
                self.gauge_label.config(text=f"LOAD: {progress_val:.0f}%")
            else:
                self.progress["mode"] = "indeterminate"
        elif phase == "prefill":
            self._status_text = f"[Prefill / Ingest] {details}"
            self.gauge_label.config(text="PREFILL...")
        elif phase == "reasoning":
            self._status_text = f"[Reasoning / Deep Thoughts] {details}"
            self.gauge_label.config(text="THINKING...")
        elif phase == "generating":
            ttft_str = f"TTFT: {self._ttft:.2f}s | " if self._ttft > 0 else ""
            speed_str = f"{self._tokens_per_sec:.1f} t/s" if self._tokens_per_sec > 0 else f"{self._token_count} tok"
            self._status_text = f"[Generating] {ttft_str}{speed_str}"
            if self._estimated_total_tokens > 0:
                pct = min(100.0, (self._token_count / self._estimated_total_tokens) * 100.0)
                self.progress["mode"] = "determinate"
                self.progress["value"] = pct
                self.gauge_label.config(text=f"{pct:.0f}% ({speed_str})")
            else:
                self.gauge_label.config(text=speed_str)
        elif phase == "complete":
            speed_str = f"{self._tokens_per_sec:.1f} t/s" if self._tokens_per_sec > 0 else ""
            self._status_text = f"Complete. {speed_str}".strip()
            self.gauge_label.config(text=speed_str if speed_str else "DONE")
            self.progress["value"] = 100
        else:
            self._status_text = details if details else "Ready"
            self.gauge_label.config(text="")

        self.label.config(text=self._status_text)
        self._update_multiline_tasks()
        self._update_fallback_info()

    def record_ttft(self, ttft_sec: float):
        self._ttft = ttft_sec

    def set_estimated_tokens(self, total: int):
        self._estimated_total_tokens = total

    def _update_multiline_tasks(self):
        if not self.winfo_exists(): return
        lines = [
            f"• Phase: {self._current_phase.upper()}",
            f"• Tokens: {self._token_count} | Speed: {self._tokens_per_sec:.1f} t/s",
        ]
        if self._ttft > 0:
            lines.append(f"• TTFT: {self._ttft:.2f}s")
        self.task_lines_label.config(text="  ".join(lines))

    def _update_fallback_info(self):
        if not self.winfo_exists(): return
        if not self._get_config("status_bar_fallback_info", True):
            self.telemetry_label.config(text="")
            return

        parts = []
        if self.app:
            lvl = getattr(self.app, 'active_persona_level', 3)
            parts.append(f"Lvl {lvl}")
            if hasattr(self.app, 'context_size_config') and hasattr(self.app, 'current_model_tier'):
                tier = self.app.current_model_tier
                ctx = self.app.context_size_config.get(tier, "Default")
                parts.append(f"Ctx: {ctx}")
            if hasattr(self.app, 'config'):
                quant = self.app.config.get("flash_attention_kv", self.app.config.get("k_cache_type", "q8_0"))
                parts.append(f"KV: {quant}")
        
        self.telemetry_label.config(text=" | ".join(parts))

    def start(self):
        if not self.winfo_exists(): return
        for job_attr in ("_anim_job", "_prayer_job", "_linger_job"):
            job_id = getattr(self, job_attr, None)
            if job_id:
                try:
                    self.after_cancel(job_id)
                except Exception:
                    pass
                setattr(self, job_attr, None)
        self._is_active = True
        self._start_time = time.time()
        self._token_count = 0
        self._tokens_per_sec = 0.0
        self._ttft = 0.0
        self.pack(side=tk.TOP, fill=tk.X, padx=10, pady=4)
        
        mode = self._get_config("status_bar_mode", "hybrid")
        
        if mode == "tasks":
            self.progress_container.pack_forget()
            self.prayer_label.pack_forget()
            self.anim_canvas.pack_forget()
            self.tasks_frame.pack(side=tk.TOP, fill=tk.X, padx=5, pady=2)
        elif mode == "percentage":
            self.tasks_frame.pack_forget()
            self.prayer_label.pack_forget()
            self.anim_canvas.pack_forget()
            self.progress_container.pack(side=tk.TOP, fill=tk.X, padx=5, pady=(0, 2))
            self.progress["mode"] = "indeterminate"
            self.progress.start(10)
        elif mode == "animation":
            self.tasks_frame.pack_forget()
            self.progress_container.pack_forget()
            self.prayer_label.pack_forget()
            self.anim_canvas.pack(side=tk.RIGHT, padx=5)
            self._start_canvas_animation()
        elif mode == "prayer":
            self.tasks_frame.pack_forget()
            self.progress_container.pack_forget()
            self.anim_canvas.pack_forget()
            self.prayer_label.pack(side=tk.TOP, fill=tk.X, padx=5, pady=4)
            self._start_prayer_animation()
        else:  # hybrid
            self.tasks_frame.pack_forget()
            self.prayer_label.pack_forget()
            self.anim_canvas.pack_forget()
            self.progress_container.pack(side=tk.TOP, fill=tk.X, padx=5, pady=(0, 2))
            self.progress["mode"] = "indeterminate"
            self.progress.start(15)

        self._update_fallback_info()

    def stop(self, final_status: str = ""):
        if not self.winfo_exists(): return
        self._is_active = False
        self._idle_start_time = time.time()
        
        if self._anim_job:
            try: self.after_cancel(self._anim_job)
            except Exception: pass
            self._anim_job = None
            
        if hasattr(self, '_prayer_job') and self._prayer_job:
            try: self.after_cancel(self._prayer_job)
            except Exception: pass
            self._prayer_job = None

        if hasattr(self, '_linger_job') and self._linger_job:
            try: self.after_cancel(self._linger_job)
            except Exception: pass
            self._linger_job = None
        
        try:
            self.progress.stop()
        except Exception: pass
        
        mode = self._get_config("status_bar_mode", "hybrid")
        linger_sec = float(self._get_config("status_bar_linger_sec", 5.0))
        linger_ms = max(500, int(linger_sec * 1000))
        if mode == "hybrid":
            self.set_phase("complete")
            self._linger_job = self.after(linger_ms, self._transition_to_idle)
        else:
            self._transition_to_idle()

    def _transition_to_idle(self):
        if not self.winfo_exists(): return
        if self._is_active: return
        self.tasks_frame.pack_forget()
        self.prayer_label.pack_forget()
        self.anim_canvas.pack_forget()
        self.progress_container.pack_forget()
        
        show_dmn = self._get_config("status_bar_dmn_idle", True)
        if not show_dmn:
            self.label.config(text="System: Ready")
            self.gauge_label.config(text="")
        else:
            self._update_idle_display()

    def update_status(self, text):
        if not self.winfo_exists(): return
        self._status_text = text
        self.label.config(text=text)

    def _start_canvas_animation(self):
        if not self.winfo_exists(): return
        anim_style = self._get_config("status_bar_anim_style", "spinner")
        self.anim_canvas.delete("all")
        w, h = 24, 24
        cx, cy = w / 2, h / 2
        r = 8
        import math
        self._anim_angle = (self._anim_angle + 20) % 360
        rad = math.radians(self._anim_angle)

        if anim_style == "spinner":
            x2 = cx + r * math.cos(rad)
            y2 = cy + r * math.sin(rad)
            self.anim_canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#333333", width=2)
            self.anim_canvas.create_line(cx, cy, x2, y2, fill="#00ffcc", width=2)
        elif anim_style == "pulse":
            scale = 0.5 + 0.5 * math.sin(rad)
            pr = max(2, int(r * scale))
            self.anim_canvas.create_oval(cx - pr, cy - pr, cx + pr, cy + pr, fill="#00ffcc", outline="")
        else:  # orbit
            x2 = cx + r * math.cos(rad)
            y2 = cy + r * math.sin(rad)
            self.anim_canvas.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill="#888888", outline="")
            self.anim_canvas.create_oval(x2 - 3, y2 - 3, x2 + 3, y2 + 3, fill="#00ffcc", outline="")

        if self._is_active:
            self._anim_job = self.after(50, self._start_canvas_animation)

    def _start_prayer_animation(self):
        if not self.winfo_exists(): return
        if not self._is_active: return
        lines = [
            "God, grant me the serenity to accept the things I cannot change,",
            "The courage to change the things I can,",
            "And the wisdom to know the difference."
        ]
        line = lines[self._prayer_idx]
        
        # Smooth transition color fade from gentle slate-cyan to brilliant electric cyan
        r = int(50 * (1.0 - self._prayer_alpha))
        g = int(140 + 115 * self._prayer_alpha)
        b = int(180 + 75 * self._prayer_alpha)
        hex_col = f"#{r:02x}{g:02x}{b:02x}"
        self.prayer_label.config(text=line, fg=hex_col)

        if self._prayer_direction == 1:
            self._prayer_alpha += 0.05
            if self._prayer_alpha >= 1.0:
                self._prayer_alpha = 1.0
                self._prayer_direction = 0
                self._prayer_pause_counter = 35
        elif self._prayer_direction == 0:
            self._prayer_pause_counter -= 1
            if self._prayer_pause_counter <= 0:
                self._prayer_direction = -1
        elif self._prayer_direction == -1:
            self._prayer_alpha -= 0.05
            if self._prayer_alpha <= 0.0:
                self._prayer_alpha = 0.0
                self._prayer_direction = 2
                self._prayer_pause_counter = 12
        elif self._prayer_direction == 2:
            self._prayer_pause_counter -= 1
            if self._prayer_pause_counter <= 0:
                self._prayer_idx = (self._prayer_idx + 1) % len(lines)
                self._prayer_direction = 1

        self._prayer_job = self.after(50, self._start_prayer_animation)

    def _start_idle_loop(self):
        self._update_idle_display()
        self._idle_timer_job = self.after(1000, self._start_idle_loop)

    def _update_idle_display(self):
        if self._is_active: return
        if not self.winfo_exists(): return
        
        show_dmn = self._get_config("status_bar_dmn_idle", True)
        mode = self._get_config("status_bar_mode", "hybrid")

        # DMN State: Track actual time in DMN state
        dmn_active = False
        dmn_entry_time = None
        if self.app and hasattr(self.app, 'state'):
            cur_av = str(self.app.state.get("avatar_current", ""))
            dmn_active = self.app.state.get("dmn_active", False) or cur_av.startswith("dmn")
            dmn_entry_time = self.app.state.get("dmn_entry_time")

        if dmn_active:
            if not dmn_entry_time:
                dmn_entry_time = time.time()
                if self.app and hasattr(self.app, 'state'):
                    self.app.state["dmn_entry_time"] = dmn_entry_time

            dmn_sec = int(time.time() - dmn_entry_time)
            m, s = divmod(dmn_sec, 60)
            h, m = divmod(m, 60)
            time_str = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

            dmn_status = "[DMN Idle]"
            if self.app and hasattr(self.app, 'state'):
                if self.app.state.get("auto_watch", False) or self.app.state.get("xmemory_active", False):
                    dmn_status = "[DMN Simmering]"

            self.label.config(text=f"{dmn_status} Time in DMN: {time_str}")
            self._update_fallback_info()
            return

        # Rotating information cycle in Hybrid/Smart Mode during normal idle
        if mode == "hybrid":
            self._rotation_cycle = getattr(self, "_rotation_cycle", 0) + 1
            step = (self._rotation_cycle // 3) % 4
            
            if step == 1:
                lvl = getattr(self.app, 'active_persona_level', 3) if self.app else 3
                tier = (getattr(self.app, 'current_model_tier', 'low') or 'None') if self.app else 'low'
                m_p = getattr(self.app, 'model_path', '') if self.app else ''
                m_name = os.path.basename(m_p) if m_p else 'None'
                self.label.config(text=f"[Lvl {lvl}] {str(tier).upper()} | Model: {m_name}")
                self._update_fallback_info()
                return
            elif step == 2:
                ctx = "Default"
                quant = "q8_0"
                if self.app:
                    if hasattr(self.app, 'context_size_config') and hasattr(self.app, 'current_model_tier'):
                        ctx = self.app.context_size_config.get(self.app.current_model_tier, "Default")
                    if hasattr(self.app, 'config'):
                        quant = self.app.config.get("k_cache_type", "q8_0")
                self.label.config(text=f"[Context / Cache] Ctx: {ctx} | KV: {quant}")
                self._update_fallback_info()
                return
            elif step == 3 and (self._tokens_per_sec > 0 or self._ttft > 0):
                ttft_txt = f"Last TTFT: {self._ttft:.2f}s" if self._ttft > 0 else ""
                spd_txt = f"Speed: {self._tokens_per_sec:.1f} t/s" if self._tokens_per_sec > 0 else ""
                stats_str = " | ".join([p for p in [ttft_txt, spd_txt] if p])
                self.label.config(text=f"[Telemetry] {stats_str}")
                self._update_fallback_info()
                return

        if not show_dmn:
            self.label.config(text="System: Ready")
            self.gauge_label.config(text="")
            self._update_fallback_info()
            return

        timeout_sec = 300
        if self.app and hasattr(self.app, '_parse_dmn_timeout_sec'):
            timeout_sec = self.app._parse_dmn_timeout_sec()
        
        idle_sec = int(time.time() - self._idle_start_time)
        rem_sec = max(0, timeout_sec - idle_sec)
        m, s = divmod(rem_sec, 60)
        self.label.config(text=f"[Idle] Next DMN in: {m:02d}:{s:02d}")
        self._update_fallback_info()

    def destroy(self):
        if getattr(self, '_idle_timer_job', None):
            try: self.after_cancel(self._idle_timer_job)
            except Exception: pass
            self._idle_timer_job = None
        if getattr(self, '_anim_job', None):
            try: self.after_cancel(self._anim_job)
            except Exception: pass
            self._anim_job = None
        if getattr(self, '_prayer_job', None):
            try: self.after_cancel(self._prayer_job)
            except Exception: pass
            self._prayer_job = None
        if getattr(self, '_linger_job', None):
            try: self.after_cancel(self._linger_job)
            except Exception: pass
            self._linger_job = None
        super().destroy()


class ThinkingDisplay(DynamicStatusWidget):
    def __init__(self, parent, app=None, *args, **kwargs):
        super().__init__(parent, app=app, *args, **kwargs)


# =========================================================================
# LINGER-HOVER HELP BOXES (TOOLTIPS)
# =========================================================================

class ToolTip:
    """
    Linger-hover help box for Tkinter widgets.
    Displays a sleek themed description after hovering for a specified delay.
    Respects app.config['show_tooltips'] toggle.
    """
    def __init__(self, widget, text_or_callable, delay_ms: int = 1500, app=None, wraplength: int = 300):
        # Clean up any existing tooltip bound to this widget to prevent multi-tooltip stacking
        old_tip = getattr(widget, '_serenity_tooltip', None)
        if old_tip is not None and old_tip is not self:
            try:
                old_tip.unbind()
            except Exception:
                pass

        self.widget = widget
        self.text_or_callable = text_or_callable
        self.delay_ms = delay_ms
        self.app = app
        self.wraplength = wraplength
        self.tip_window = None
        self._after_id = None
        self._bind_ids = []
        try:
            self.widget._serenity_tooltip = self
        except Exception:
            pass

        try:
            self._bind_ids.append(("<Enter>", self.widget.bind("<Enter>", self._on_enter, add="+")))
            self._bind_ids.append(("<Leave>", self.widget.bind("<Leave>", self._on_leave, add="+")))
            self._bind_ids.append(("<ButtonPress>", self.widget.bind("<ButtonPress>", self._on_leave, add="+")))
            self._bind_ids.append(("<Unmap>", self.widget.bind("<Unmap>", self._on_leave, add="+")))
            self._bind_ids.append(("<Destroy>", self.widget.bind("<Destroy>", self._on_destroy, add="+")))
        except Exception:
            pass

    def unbind(self):
        """Cancels scheduled timers, destroys active tip window, and unbinds event listeners."""
        self._unschedule()
        self._hide()
        if hasattr(self, '_bind_ids') and self.widget:
            try:
                if self.widget.winfo_exists():
                    for seq, b_id in self._bind_ids:
                        if b_id:
                            try:
                                self.widget.unbind(seq, b_id)
                            except Exception:
                                pass
            except Exception:
                pass
            self._bind_ids = []

    def update_text(self, text_or_callable):
        """Updates tooltip content and clears any open popup immediately."""
        self.text_or_callable = text_or_callable
        self._unschedule()
        self._hide()

    @property
    def text(self):
        return self.text_or_callable() if callable(self.text_or_callable) else self.text_or_callable

    def _on_enter(self, event=None):
        self._schedule()

    def _on_leave(self, event=None):
        self._unschedule()
        self._hide()

    def _on_destroy(self, event=None):
        self._unschedule()
        self._hide()

    def _schedule(self):
        self._unschedule()
        if self.app and hasattr(self.app, 'config'):
            if not self.app.config.get("show_tooltips", True):
                return
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _unschedule(self):
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        if self.tip_window or not self.widget.winfo_exists():
            return
        if self.app and hasattr(self.app, 'config'):
            if not self.app.config.get("show_tooltips", True):
                return
        
        text = self.text_or_callable() if callable(self.text_or_callable) else self.text_or_callable
        if not text:
            return

        try:
            x = self.widget.winfo_rootx() + 15
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            
            # Boundary guard: keep within screen geometry
            scr_w = self.widget.winfo_screenwidth()
            scr_h = self.widget.winfo_screenheight()
            if x + self.wraplength + 40 > scr_w:
                x = max(10, scr_w - self.wraplength - 50)
            if y + 80 > scr_h:
                y = max(10, self.widget.winfo_rooty() - 60)

            self.tip_window = tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{x}+{y}")
            tw.attributes("-topmost", True)

            bg_col = THEME.get("widget_bg_color", "#121212")
            fg_col = THEME.get("fg_color", "#ffffff")
            accent = THEME.get("electric_blue", "#007acc")

            frame = tk.Frame(tw, bg=bg_col, highlightbackground=accent, highlightthickness=1, bd=0, padx=8, pady=5)
            frame.pack()

            tip_font = self.app.fonts["ui_small"] if self.app and hasattr(self.app, "fonts") and "ui_small" in self.app.fonts else ("Segoe UI", 9)
            lbl = tk.Label(frame, text=text, justify=tk.LEFT,
                           bg=bg_col, fg=fg_col,
                           font=tip_font,
                           wraplength=self.wraplength)
            lbl.pack()
        except Exception:
            self._hide()

    def _hide(self):
        if self.tip_window:
            try:
                self.tip_window.destroy()
            except Exception:
                pass
            self.tip_window = None


# =========================================================================
# TRANSLUCENT TUTORIAL OVERLAY & WALKTHROUGH
# =========================================================================

TUTORIAL_SCREENS = [
    {
        "area": "Overview",
        "target_key": "overview",
        "badge": "1 / 9",
        "title": "🌟 Welcome to Serenity PC",
        "subtitle": "High-Performance Local AI Engine & Persona Intelligence",
        "desc": (
            "Serenity PC is a fully local, privacy-first AI companion platform built on quantized llama.cpp "
            "and Gemma-4 architectures.\n\n"
            "• Zero Cloud Tethering: Everything runs natively on your GPU and CPU.\n"
            "• Isolated Contexts: Multi-tier personas, multimodal vision, and encrypted memory archives.\n"
            "• Real-Time Thought Channels: Stream internal reasoning separate from final answers."
        ),
        "hint": "Tip: Use Left/Right Arrow keys or the buttons below to navigate."
    },
    {
        "area": "Top Action Bar & Status",
        "target_key": "top_bar",
        "badge": "2 / 9",
        "title": "⚡ Top Action Bar, Controls & Telemetry",
        "subtitle": "Model Loading, Execution Controls & Dynamic Pipeline Tracking",
        "desc": (
            "The top action bar provides core engine controls and live telemetry:\n\n"
            "• [Settings] & [Begin!]: Access configuration and instantly load or swap the active model tier.\n"
            "• Multimodal Controls: [🎥 Video] for video frame analysis, [🧠 Pulse] for idle observation, and [Clear] for staging.\n"
            "• Active Chat / History Archive Tabs: Switch between live chat and searchable past conversation archives.\n"
            "• Dynamic Status Area: Displays real-time phase tracking, tokens/sec speed, TTFT, and DMN idle timer.\n"
            "• Hardware & Security Badges: Indicates hardware execution mode and offline network guard status."
        ),
        "hint": "Click [Settings] in the top bar to customize hardware allocations, themes, and KV formats."
    },
    {
        "area": "Persona Matrix",
        "target_key": "persona",
        "badge": "3 / 9",
        "title": "🧠 Persona Hierarchy & Evolution (Lvl 1 - 7)",
        "subtitle": "Modular Complexity from Direct Utility to Transcendent Wisdom",
        "desc": (
            "Adjust the bottom Persona Slider from Level 1 to Level 6 to modulate depth and personality:\n\n"
            "• Lvl 1 - 2: Concise, direct utility and rapid facts.\n"
            "• Lvl 3 - 5: Balanced reasoning, thoughtful synthesis, and deep technical mastery.\n"
            "• Lvl 6: Serenity Prime — comprehensive multi-angle philosophical synthesis.\n"
            "• Lvl 7 (Secret): Double-click the space between 'Persona:' and the slider to evolve the interface into Cecilia."
        ),
        "hint": "Each persona maintains separate dialogue history and memory context."
    },
    {
        "area": "Console & Speech",
        "target_key": "console",
        "badge": "4 / 9",
        "title": "💬 Multi-Input Console & Offline Speech-to-Text",
        "subtitle": "Direct Text, Audio Dictation, and Media Multimodal Attachments",
        "desc": (
            "Engage with Serenity using multiple native input modalities:\n\n"
            "• [🎙️]: Click to record speech offline using local speech recognition.\n"
            "• [+] Attachments: Drag-and-drop or click '+' to attach images, documents, and video slices.\n"
            "• [👻 Ghost Mode]: Temporarily stops session logging for private, non-persisted chats.\n"
            "• [📚 History]: Toggles history lookup across past conversations."
        ),
        "hint": "Press Enter to send, or Shift+Enter to insert a new line."
    },
    {
        "area": "Reasoning Logs",
        "target_key": "logs",
        "badge": "5 / 9",
        "title": "🔬 Streaming Answers & Isolated Thought Channels",
        "subtitle": "Demuxed Internal Reasoning & LaTeX Math Formatting",
        "desc": (
            "Advanced models generate internal reasoning before emitting final answers:\n\n"
            "• Real-Time Demuxing: Internal thinking is routed live into Thought Logs and expandable dropdowns.\n"
            "• Collapsible Reasoning: Expand the thought block in any response to view the model's inner logic.\n"
            "• Full Markdown Engine: Automatic rendering of LaTeX math ($...$), code blocks, and GFM tables."
        ),
        "hint": "Hover over elements to see linger help tooltips explaining active features."
    },
    {
        "area": "History & Vault",
        "target_key": "history",
        "badge": "6 / 9",
        "title": "🗄️ Multi-User Archives & AES-256 Vault Encryption",
        "subtitle": "Deep Search and Enterprise Cryptographic Protection",
        "desc": (
            "Manage and safeguard all conversational archives:\n\n"
            "• History Archive Tab: Unified search with Level filters, Date filters, and deep text query.\n"
            "• User Profiles: Switch profiles in Settings to keep separate workspaces and DMN reflections.\n"
            "• Secure Vault: Encrypt all histories with a Master Password and inactivity auto-lock."
        ),
        "hint": "Switch between 'Active Chat' and 'History Archive' at the top of the chat area."
    },
    {
        "area": "Deep Cook & Debate",
        "target_key": "deep_cook",
        "badge": "7 / 9",
        "title": "⚔️ Deep Cook Cycles",
        "subtitle": "Recursive Problem Solving",
        "desc": (
            "Harness advanced generation modes for complex reasoning:\n\n"
            "• Deep Cook Button: Activates multi-cycle recursive synthesis for heavy coding and logic problems.\n"
            "• Repetition Guard: Configurable loop detectors ('lazy', 'hyper', 'off') prevent generation stalls."
        ),
        "hint": "Deep Cook behavior can be toggled between One-Shot and Toggle Mode in Settings."
    },
    {
        "area": "Settings & Tuning",
        "target_key": "settings",
        "badge": "8 / 9",
        "title": "⚙️ Complete Settings Walkthrough",
        "subtitle": "Modular 6-Tab Architecture, Sampling Presets, Themes & Cryptographic Vault",
        "desc": (
            "The Settings Window (click [Settings] in the top bar) is organized into 6 dedicated tabs:\n\n"
            "• Models & Params: Balanced 2-column engine tier setup with 32-slot Templating Engine below (Write requires 'Copy', auto-returns to Modify).\n"
            "• Inference: Push-radio controls for HAO, Overfill Behavior, separate Halt options, KV cache, History Mode (TurboVec, Keyword, Off), and Muse Reasoning.\n"
            "• Agents: Single-column pipeline delegation chain, subagent density, Cecilia mode, and handoff reporting.\n"
            "• Additional Settings: Offline mode, hardware/multimedia inputs, and dedicated Loading Bar & Status Area configuration.\n"
            "• Users & Security: Multi-user profiles, identity personalization, and AES-256-GCM Secure Vault encryption.\n"
            "• Personalize: Live theme preview swatches, side-by-side UI/Log typography, texture finishes & intensity, Dark Mode, and Scaling Center.\n"
            "• Generation Guard: Remains accessible during generation with model weights safely locked."
        ),
        "hint": "Click [Settings] in the top bar anytime to access hardware tuning and visual customization."
    },
    {
        "area": "Complete",
        "target_key": "complete",
        "badge": "9 / 9",
        "title": "🚀 You're Ready to Begin!",
        "subtitle": "Explore Serenity PC at Your Own Pace",
        "desc": (
            "You have completed the interface walkthrough.\n\n"
            "• Replay Anytime: Click '[🚀 Start Tutorial Walkthrough]' in Settings whenever needed.\n"
            "• Instant Help: Hover over buttons and controls to view descriptions.\n"
            "• Get Started: Select a persona level, type your prompt, and click [Begin!] or [Send]."
        ),
        "hint": "Click Finish or press Escape to start your session."
    }
]


class TutorialOverlay:
    """
    Translucent overlay modal guiding the user through Serenity PC's core features.
    Features progress tracking, dynamic spotlight framing around active UI sections,
    and adaptive card placement.
    """
    def __init__(self, parent_app, on_finish=None):
        self.app = parent_app
        self.on_finish = on_finish
        self.current_step = 0
        self.total_steps = len(TUTORIAL_SCREENS)
        self.win = None
        self._build_ui()

    def _build_ui(self):
        root = getattr(self.app, 'root', None)
        if not root or not root.winfo_exists():
            return

        self.win = win = tk.Toplevel(root)
        win.title("Serenity PC - Tutorial Walkthrough")
        win.transient(root)
        win.grab_set()

        # Geometry & Translucency
        try:
            rw = root.winfo_width()
            rh = root.winfo_height()
            rx = root.winfo_rootx()
            ry = root.winfo_rooty()
            if rw < 400 or rh < 300:
                rw, rh = 960, 640
                rx, ry = 100, 100
            win.geometry(f"{rw}x{rh}+{rx}+{ry}")
        except Exception:
            win.geometry("960x640")

        bg_col = THEME.get("bg_color", "#000000")
        card_bg = THEME.get("widget_bg_color", "#121212")
        accent = THEME.get("electric_blue", "#007acc")
        fg_col = THEME.get("fg_color", "#ffffff")

        win.config(bg=bg_col)
        try:
            win.attributes("-alpha", 0.72)
        except Exception:
            pass

        # Interactive Canvas for spotlight highlights
        self.canvas = tk.Canvas(win, bg=bg_col, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # Centered / Floating Modal Card
        self.card = tk.Frame(self.canvas, bg=card_bg, highlightbackground=accent, highlightthickness=2, bd=0, padx=22, pady=16)

        # Bottom Action Bar (Back, Skip, Next/Finish) - pack from BOTTOM first so never pushed off
        btn_bar = tk.Frame(self.card, bg=card_bg)
        btn_bar.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))

        btn_font = self.app.fonts["ui_button"] if self.app and hasattr(self.app, "fonts") and "ui_button" in self.app.fonts else ("Segoe UI", 9, "bold")
        small_font = self.app.fonts["ui_small"] if self.app and hasattr(self.app, "fonts") and "ui_small" in self.app.fonts else ("Segoe UI", 9)
        title_font = self.app.fonts["large"] if self.app and hasattr(self.app, "fonts") and "large" in self.app.fonts else ("Segoe UI", 13, "bold")
        body_font = self.app.fonts["main"] if self.app and hasattr(self.app, "fonts") and "main" in self.app.fonts else ("Segoe UI", 10)

        self.btn_back = tk.Button(btn_bar, text="< Back", command=self.prev_step,
                                  bg=THEME.get("button_bg_color", "#202020"), fg=fg_col,
                                  font=btn_font, padx=14, pady=4, relief=tk.FLAT)
        self.btn_back.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_skip = tk.Button(btn_bar, text="Skip Tutorial", command=self.skip,
                                  bg=card_bg, fg="#ffaa00",
                                  font=small_font, padx=10, pady=4, relief=tk.FLAT)
        self.btn_skip.pack(side=tk.LEFT)

        self.btn_next = tk.Button(btn_bar, text="Next >", command=self.next_step,
                                  bg=THEME.get("button_active_color", "#007acc"), fg=fg_col,
                                  font=btn_font, padx=18, pady=4, relief=tk.FLAT)
        self.btn_next.pack(side=tk.RIGHT)

        # Hint Banner - pack above bottom buttons
        self.hint_lbl = tk.Label(self.card, text="", font=small_font,
                                 bg=card_bg, fg="#888888", anchor="w", justify=tk.LEFT)
        self.hint_lbl.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 4))

        # Header Frame: Area tag + Progress Badge
        header_f = tk.Frame(self.card, bg=card_bg)
        header_f.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        self.area_lbl = tk.Label(header_f, text="OVERVIEW", font=btn_font,
                                 bg=card_bg, fg=accent)
        self.area_lbl.pack(side=tk.LEFT)

        self.badge_lbl = tk.Label(header_f, text="Step 1 of 9", font=btn_font,
                                  bg=THEME.get("button_bg_color", "#202020"), fg=fg_col, padx=8, pady=2)
        self.badge_lbl.pack(side=tk.RIGHT)

        # Progress Bar
        self.prog_var = tk.DoubleVar(value=1.0)
        self.progress_bar = ttk.Progressbar(self.card, variable=self.prog_var, maximum=float(self.total_steps),
                                            orient=tk.HORIZONTAL, mode="determinate")
        self.progress_bar.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        # Title & Subtitle
        self.title_lbl = tk.Label(self.card, text="", font=title_font,
                                  bg=card_bg, fg=THEME.get("accent_highlight", "#00ffcc"), anchor="w", justify=tk.LEFT)
        self.title_lbl.pack(side=tk.TOP, fill=tk.X, pady=(0, 1))

        self.sub_lbl = tk.Label(self.card, text="", font=small_font,
                                bg=card_bg, fg=accent, anchor="w", justify=tk.LEFT)
        self.sub_lbl.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        # Separator line
        sep = tk.Frame(self.card, height=1, bg=THEME.get("trim_color", "#333333"))
        sep.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        # Body Text - expands dynamically in remaining central space
        self.body_lbl = tk.Label(self.card, text="", font=body_font,
                                 bg=card_bg, fg=fg_col, anchor="nw", justify=tk.LEFT, wraplength=720)
        self.body_lbl.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(0, 2))

        # Dynamic text wrap on card resize
        self.card.bind("<Configure>", lambda e: self.body_lbl.config(wraplength=max(220, e.width - 32)))

        # Keyboard Navigation
        win.bind("<Left>", lambda e: self.prev_step())
        win.bind("<Right>", lambda e: self.next_step())
        win.bind("<Return>", lambda e: self.next_step())
        win.bind("<Escape>", lambda e: self.skip())
        win.protocol("WM_DELETE_WINDOW", self.skip)

        # Re-render spotlight on window resize
        self._resize_job = None
        def _on_win_configure(e):
            if e.widget == win:
                if self._resize_job:
                    win.after_cancel(self._resize_job)
                self._resize_job = win.after(100, self._render_step)
        win.bind("<Configure>", _on_win_configure)

        try:
            win.update_idletasks()
        except Exception:
            pass
        self._render_step()

    def _get_target_widgets(self, key: str) -> List[Any]:
        app = self.app
        if not app:
            return []
        widgets = []
        if key in ["avatar_status", "top_bar"]:
            for attr in ["top_bar_frame", "tab_bar_frame", "load_model_button", "action_button", "btn_video", "btn_watch", "btn_clear_queue", "btn_active", "btn_history", "system_status_label", "hw_mode_label", "status_frame", "thinking_display"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        elif key == "persona":
            for attr in ["persona_control_frame", "persona_label", "depth_slider", "persona_name_button", "desc_container", "persona_desc_label"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        elif key == "console":
            for attr in ["input_control_frame", "user_input", "attachment_frame", "mic_button", "ghost_button", "history_usage_button", "history_autosave_button", "media_gen_button", "send_button", "deep_thought_button", "hurry_button", "rgb_button", "footer_control_frame"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        elif key == "logs":
            for attr in ["chat_frame", "chat_history", "right_panel", "log_container", "thought_log"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        elif key == "history":
            for attr in ["tab_bar_frame", "btn_active", "btn_history"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        elif key == "deep_cook":
            for attr in ["deep_thought_button", "hurry_button"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        elif key == "settings":
            for attr in ["load_model_button"]:
                w = getattr(app, attr, None)
                if w and hasattr(w, "winfo_exists") and w.winfo_exists():
                    widgets.append(w)
        return widgets

    def _get_target_bounds(self, target_key: str):
        widgets = self._get_target_widgets(target_key)
        if not widgets or not self.win or not self.win.winfo_exists():
            return None
        
        try:
            self.win.update_idletasks()
            wx = self.win.winfo_rootx()
            wy = self.win.winfo_rooty()
            
            min_x = 999999
            min_y = 999999
            max_x = -999999
            max_y = -999999
            found = False
            
            for w in widgets:
                if hasattr(w, "winfo_exists") and w.winfo_exists():
                    try:
                        w_x = w.winfo_rootx() - wx
                        w_y = w.winfo_rooty() - wy
                        w_w = w.winfo_width()
                        w_h = w.winfo_height()
                        if w_w > 10 and w_h > 10:
                            min_x = min(min_x, w_x)
                            min_y = min(min_y, w_y)
                            max_x = max(max_x, w_x + w_w)
                            max_y = max(max_y, w_y + w_h)
                            found = True
                    except Exception:
                        pass
            if found and max_x > min_x and max_y > min_y:
                return (min_x, min_y, max_x, max_y)
        except Exception:
            pass
        return None

    def _render_step(self):
        if not self.win or not self.win.winfo_exists():
            return
        if self.current_step < 0:
            self.current_step = 0
        if self.current_step >= self.total_steps:
            self._complete()
            return

        screen = TUTORIAL_SCREENS[self.current_step]
        self.area_lbl.config(text=screen["area"].upper())
        self.badge_lbl.config(text=f"Step {self.current_step + 1} of {self.total_steps}")
        self.prog_var.set(float(self.current_step + 1))
        self.title_lbl.config(text=screen["title"])
        self.sub_lbl.config(text=screen["subtitle"])
        self.body_lbl.config(text=screen["desc"])
        self.hint_lbl.config(text=screen["hint"])

        if self.current_step == 0:
            self.btn_back.config(state=tk.DISABLED)
        else:
            self.btn_back.config(state=tk.NORMAL)

        if self.current_step == self.total_steps - 1:
            self.btn_next.config(text="Finish Tutorial 🚀", bg=THEME.get("accent_highlight", "#00ffcc"), fg="#000000")
        else:
            self.btn_next.config(text="Next >", bg=THEME.get("button_active_color", "#007acc"), fg=THEME.get("fg_color", "#ffffff"))

        # Visual Section Spotlight & Card Repositioning
        if hasattr(self, 'canvas') and self.canvas and self.canvas.winfo_exists():
            self.canvas.delete("spotlight")
            try:
                self.win.update_idletasks()
            except Exception:
                pass
            win_w = max(600, self.win.winfo_width())
            win_h = max(400, self.win.winfo_height())
            bounds = self._get_target_bounds(screen.get("target_key", ""))
            
            if bounds:
                bx1, by1, bx2, by2 = bounds
                pad = 8
                bx1, by1 = max(4, bx1 - pad), max(4, by1 - pad)
                bx2, by2 = min(win_w - 4, bx2 + pad), min(win_h - 4, by2 + pad)
                
                # Multi-layered glowing neon frame
                self.canvas.create_rectangle(bx1 - 4, by1 - 4, bx2 + 4, by2 + 4,
                                             outline="#003366", width=4, tags="spotlight")
                self.canvas.create_rectangle(bx1 - 2, by1 - 2, bx2 + 2, by2 + 2,
                                             outline="#007acc", width=2, tags="spotlight")
                self.canvas.create_rectangle(bx1, by1, bx2, by2,
                                             outline="#00ffcc", width=2, tags="spotlight")
                
                # Section Badge Banner
                badge_text = f" 📍 SECTION IN FOCUS: {screen['area'].upper()} "
                badge_y = by1 - 12 if by1 > 30 else by2 + 14
                badge_font = self.app.fonts["ui_button"] if self.app and hasattr(self.app, "fonts") and "ui_button" in self.app.fonts else ("Segoe UI", 9, "bold")
                self.canvas.create_text(bx1 + 10, badge_y, text=badge_text,
                                        font=badge_font, fill="#00ffcc", anchor="w", tags="spotlight")
                
                # Adaptive Smart Placement for the dialog card
                target_mid_x = (bx1 + bx2) / 2
                
                if target_mid_x > win_w * 0.50:
                    # Target is on right half (e.g. Avatar/Logs): position card on left
                    c_w = min(560, max(420, int(win_w * 0.48)))
                    c_h = min(540, max(380, win_h - 60))
                    c_x = 24
                    c_y = max(20, (win_h - c_h) // 2)
                elif by1 > win_h * 0.45:
                    # Target is at the bottom (e.g. Console / Persona Slider): position card in top half
                    c_w = min(780, max(460, win_w - 60))
                    c_h = min(480, max(360, int(by1 - 30)))
                    c_x = (win_w - c_w) // 2
                    c_y = 20
                elif by2 < win_h * 0.55:
                    # Target is at top (e.g. Settings toolbar / tabs): position card in bottom half
                    c_y = max(20, int(by2 + 20))
                    c_w = min(780, max(460, win_w - 60))
                    c_h = min(500, max(360, win_h - c_y - 30))
                    c_x = (win_w - c_w) // 2
                else:
                    c_w = min(780, max(460, win_w - 80))
                    c_h = min(480, max(360, win_h - 80))
                    c_x = (win_w - c_w) // 2
                    c_y = (win_h - c_h) // 2
            else:
                c_w = min(800, max(480, win_w - 80))
                c_h = min(500, max(380, win_h - 80))
                c_x = (win_w - c_w) // 2
                c_y = (win_h - c_h) // 2

            # Safety clamp so card never exceeds window bounds
            if c_x + c_w > win_w - 10:
                c_w = max(320, win_w - c_x - 10)
            if c_y + c_h > win_h - 10:
                c_y = max(10, win_h - c_h - 10)
                if c_y + c_h > win_h - 10:
                    c_h = max(260, win_h - c_y - 10)

            self.card.place(x=c_x, y=c_y, width=c_w, height=c_h, relx=0, rely=0, relwidth=0, relheight=0)

    def next_step(self):
        if self.current_step < self.total_steps - 1:
            self.current_step += 1
            self._render_step()
        else:
            self._complete()

    def prev_step(self):
        if self.current_step > 0:
            self.current_step -= 1
            self._render_step()

    def skip(self):
        self._complete()

    def _complete(self):
        if getattr(self, "_resize_job", None) and self.win:
            try:
                self.win.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        if self.app and hasattr(self.app, 'config'):
            self.app.config["tutorial_completed"] = True
            if hasattr(self.app, 'save_config'):
                self.app.save_config()
        if self.win:
            try:
                self.win.grab_release()
                self.win.destroy()
            except Exception:
                pass
            self.win = None
        if self.on_finish:
            try:
                self.on_finish()
            except Exception:
                pass


def setup_marquee_label(lbl, text, app=None, limit=22, full_path=None, interval_ms=220):
    """
    Configures a label with marquee scrolling if text exceeds limit.
    Honors app.config['marquee_text_enabled'] (continuous scrolling when enabled,
    fallback compact truncation with hover marquee when disabled).
    Safe cleanup of after jobs on widget destroy.
    """
    if lbl is None:
        return

    old_job = getattr(lbl, "_marquee_job", None)
    if old_job:
        try:
            lbl.after_cancel(old_job)
        except Exception:
            pass
        lbl._marquee_job = None

    cleaned = (text or "").strip()
    if not cleaned:
        cleaned = "Not Set"

    full_p = full_path if full_path is not None else cleaned
    if full_p and full_p != "Not Set":
        ToolTip(lbl, f"Full Path: {full_p}", app=app)

    marquee_on = False
    if app and hasattr(app, "config") and isinstance(app.config, dict):
        marquee_on = bool(app.config.get("marquee_text_enabled", False))

    compact = cleaned if len(cleaned) <= limit else f"{cleaned[:limit - 3]}..."
    padded = cleaned + "   •   "
    lbl._marquee_padded = padded
    lbl._marquee_compact = compact

    if len(cleaned) > limit and marquee_on:
        def _tick(idx=0):
            if not lbl.winfo_exists():
                return
            p = getattr(lbl, "_marquee_padded", padded)
            disp = (p * 2)[idx:idx + limit]
            lbl.config(text=disp)
            next_idx = (idx + 1) % len(p)
            lbl._marquee_job = lbl.after(interval_ms, lambda: _tick(next_idx))
        _tick(0)
    else:
        lbl.config(text=compact)
        if len(cleaned) > limit:
            def _on_hover_enter(event=None):
                if getattr(lbl, "_hover_scrolling", False):
                    return
                lbl._hover_scrolling = True
                def _hover_tick(idx=0):
                    if not lbl.winfo_exists() or not getattr(lbl, "_hover_scrolling", False):
                        return
                    p = getattr(lbl, "_marquee_padded", padded)
                    disp = (p * 2)[idx:idx + limit]
                    lbl.config(text=disp)
                    next_idx = (idx + 1) % len(p)
                    lbl._marquee_job = lbl.after(interval_ms, lambda: _hover_tick(next_idx))
                _hover_tick(0)

            def _on_hover_leave(event=None):
                lbl._hover_scrolling = False
                job = getattr(lbl, "_marquee_job", None)
                if job:
                    try:
                        lbl.after_cancel(job)
                    except Exception:
                        pass
                    lbl._marquee_job = None
                if lbl.winfo_exists():
                    lbl.config(text=getattr(lbl, "_marquee_compact", compact))

            if not getattr(lbl, "_marquee_hover_bound", False):
                lbl._marquee_hover_bound = True
                lbl.bind("<Enter>", _on_hover_enter, add="+")
                lbl.bind("<Leave>", _on_hover_leave, add="+")

    def _on_destroy(event=None):
        job = getattr(lbl, "_marquee_job", None)
        if job:
            try:
                lbl.after_cancel(job)
            except Exception:
                pass
            lbl._marquee_job = None

    if not getattr(lbl, "_marquee_destroy_bound", False):
        lbl._marquee_destroy_bound = True
        lbl.bind("<Destroy>", _on_destroy, add="+")

    def set_text(new_text, new_path=None):
        setup_marquee_label(lbl, new_text, app=app, limit=limit, full_path=new_path, interval_ms=interval_ms)

    lbl.set_marquee_text = set_text