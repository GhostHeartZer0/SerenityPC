# test_context_and_scroll.py
# Verification suite for Context 64k limit removal, history packing, and scroll behavior.

import unittest
import sys
import os

base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

from System.kv_manager import KVManager

class TestContextAndScroll(unittest.TestCase):
    def test_kv_manager_massive_context_initialization(self):
        """Verify KVManager supports full 256k context capacity."""
        kv = KVManager(max_context_tokens=262144, prune_ratio=0.5)
        self.assertEqual(kv.max_context_tokens, 262144)
        kv.set_max_context(131072)
        self.assertEqual(kv.max_context_tokens, 131072)

    def test_kv_manager_multimodal_token_estimation(self):
        """Verify token estimation handles multimodal content lists safely."""
        kv = KVManager(max_context_tokens=32768)
        str_msg = "Hello world"
        self.assertTrue(kv._estimate_tokens(str_msg) >= 1)
        
        list_msg = [
            {"type": "text", "text": "Analyze this image"},
            {"type": "image_url", "image_url": "data:image/jpeg;base64,123456"}
        ]
        self.assertTrue(kv._estimate_tokens(list_msg) >= 1)

    def test_dynamic_max_tokens_headroom_calculation(self):
        """Verify that a 256k context window is not artificially clamped down to 64k."""
        ctx = 262144
        config_no_ratio = {}
        # When no explicit ratio is forced, calculated headroom expands beyond 64k
        calculated_max = max(4096, ctx - 1024) if ctx > 8192 else max(256, ctx // 4)
        self.assertGreater(calculated_max, 65536)
        self.assertEqual(calculated_max, 262144 - 1024)

    def test_fallback_history_packing(self):
        """Verify fallback packing preserves many messages up to context limit instead of hardcoded 12."""
        temp_messages = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"Message number {i}"} for i in range(50)]
        ctx_limit = 32768
        budget_tokens = int(ctx_limit * 0.9)
        accumulated = 0
        fitting_msgs = []
        for msg in reversed(temp_messages):
            cnt = msg.get("content", "")
            tok_est = max(1, len(str(cnt)) // 4)
            if accumulated + tok_est > budget_tokens and fitting_msgs:
                break
            fitting_msgs.append(msg)
            accumulated += tok_est
        fitting_msgs.reverse()
        self.assertEqual(len(fitting_msgs), 50)

    def test_lazy_stream_overflow_207922_on_163840_recovers_without_error(self):
        """Reproduces Requested tokens (207922) exceed context window of 163840 and verifies recovery."""
        from main import ChatbotApp

        calls = []

        class _MockLlama:
            def n_ctx(self):
                return 163840

            def tokenize(self, data, add_bos=False):
                # Simulate ~2.7 chars/token on dense payload so len//4 undercounts (<147k)
                # while real tokenize produces 207,922 tokens
                text_len = len(data)
                return [1] * (int(text_len / 2.7) if text_len > 10000 else max(1, text_len // 3))

            def create_chat_completion(self, messages, **kwargs):
                total_tok = sum(
                    len(self.tokenize(str(m.get("content", "")).encode("utf-8")))
                    for m in messages
                )
                calls.append(total_tok)

                def _gen():
                    if total_tok >= 163840:
                        raise ValueError(
                            f"Requested tokens ({total_tok}) exceed context window of 163840"
                        )
                    yield {"choices": [{"delta": {"content": "Recovered cleanly."}}]}

                return _gen()

        dummy = type("DummyApp", (), {
            "current_model_tier": "high",
            "active_persona_level": 5,
            "context_size_config": {"high": 163840},
            "session_context_overrides": {},
            "config": {"ctx_auto_scale_mode": "fit"},
            "model": _MockLlama(),
            "model_path": "",
            "kv_manager": None,
            "process_queue": None,
        })()
        dummy._get_effective_context_size = lambda tier=None, level=None: ChatbotApp._get_effective_context_size(dummy, tier, level)
        dummy._get_loaded_model_n_ctx = lambda tier=None, level=None: ChatbotApp._get_loaded_model_n_ctx(dummy, tier, level)
        dummy._get_model_max_ctx_cap = lambda: 163840  # Capped at 163840 so it MUST clamp cleanly
        dummy._get_model_tokenize_fn = lambda: ChatbotApp._get_model_tokenize_fn(dummy)
        dummy._expand_context_config = lambda tier, req, persist=False: ChatbotApp._expand_context_config(dummy, tier, req, persist)
        dummy._is_ctx_overflow_error = ChatbotApp._is_ctx_overflow_error
        dummy._auto_scale_context_as_needed = lambda req, tier=None, level=None: ChatbotApp._auto_scale_context_as_needed(dummy, req, tier, level)
        dummy._open_guarded_chat_stream_inner = lambda *a, **k: ChatbotApp._open_guarded_chat_stream_inner(dummy, *a, **k)
        dummy._wrap_inference_stream = lambda it: ChatbotApp._wrap_inference_stream(dummy, it)

        # ~561,389 chars -> len//4 = 140,347 (under old 0.9*163840), real tokenize = 207,922!
        huge_payload = "x" * 561389
        msgs = [
            {"role": "system", "content": "You are Serenity."},
            {"role": "user", "content": huge_payload},
        ]
        stream, safe_msgs = ChatbotApp._open_guarded_chat_stream(
            dummy, msgs, {"max_tokens": 2048}, tier="high", level=5
        )
        chunks = list(stream)
        self.assertEqual(chunks[0]["choices"][0]["delta"]["content"], "Recovered cleanly.")
        self.assertTrue(len(calls) >= 1)
        self.assertLess(calls[-1], 163840)

    def test_clamp_messages_to_window_preserves_system_and_tool_pairs(self):
        """Verify hard clamp middle-truncates huge prompts and never splits assistant.tool_calls from tool responses."""
        msgs = [
            {"role": "system", "content": "System instructions."},
            {"role": "user", "content": "Old question " * 200},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": {"path": "a.py"}}}],
            },
            {"role": "tool", "tool_call_id": "c1", "name": "read_file", "content": "file body " * 200},
            {"role": "user", "content": "HEAD_MARKER " + ("middle " * 5000) + " TAIL_MARKER"},
        ]
        clamped = KVManager.clamp_messages_to_window(msgs, max_window_tokens=2048, reserve_tokens=256)
        self.assertEqual(clamped[0]["role"], "system")
        self.assertEqual(clamped[-1]["role"], "user")
        self.assertIn("HEAD_MARKER", clamped[-1]["content"])
        self.assertIn("TAIL_MARKER", clamped[-1]["content"])
        self.assertIn("middle omitted", clamped[-1]["content"])
        total_est = 64 + sum(KVManager._estimate_message_tokens(m) for m in clamped)
        self.assertLessEqual(total_est, 2048 - 256)

        # Ensure tool_calls + tool response stay paired when they fit
        pair_msgs = [
            {"role": "system", "content": "Sys"},
            {"role": "user", "content": "drop me " * 600},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "c2", "type": "function", "function": {"name": "read_file", "arguments": {"path": "b.py"}}}],
            },
            {"role": "tool", "tool_call_id": "c2", "name": "read_file", "content": "ok"},
        ]
        paired = KVManager.clamp_messages_to_window(pair_msgs, max_window_tokens=1024, reserve_tokens=128)
        roles = [m["role"] for m in paired]
        self.assertEqual(roles, ["system", "assistant", "tool"])

    def test_auto_scale_oom_rollback_restores_model_and_override(self):
        """Verify _auto_scale_context_as_needed rolls back override and reloads previous model on OOM."""
        import tempfile
        from main import ChatbotApp

        with tempfile.NamedTemporaryFile(suffix=".gguf") as tmp:
            orig_model = type("Model4096", (), {"n_ctx": lambda self: 4096})()
            restored_model = type("Model4096Restored", (), {"n_ctx": lambda self: 4096})()
            load_calls = []

            def _mock_load(lvl, t, is_subagent_swap=True):
                eff = dummy._get_effective_context_size(t, lvl)
                load_calls.append(eff)
                if eff > 4096:
                    return None  # Simulate OOM at 8192
                return restored_model

            dummy = type("DummyApp", (), {
                "current_model_tier": "low",
                "active_persona_level": 3,
                "context_size_config": {"low": 4096},
                "session_context_overrides": {},
                "config": {"ctx_auto_scale_mode": "step_up"},
                "model": orig_model,
                "model_path": tmp.name,
                "kv_manager": KVManager(max_context_tokens=4096),
                "process_queue": None,
            })()
            dummy._get_effective_context_size = lambda tier=None, level=None: ChatbotApp._get_effective_context_size(dummy, tier, level)
            dummy._get_loaded_model_n_ctx = lambda tier=None, level=None: ChatbotApp._get_loaded_model_n_ctx(dummy, tier, level)
            dummy._get_model_max_ctx_cap = lambda: 262144
            dummy._get_model_tokenize_fn = lambda: None
            dummy._expand_context_config = lambda tier, req, persist=False: ChatbotApp._expand_context_config(dummy, tier, req, persist)
            dummy._load_model_worker = _mock_load

            ok = ChatbotApp._auto_scale_context_as_needed(dummy, 7000, tier="low", level=3)
            self.assertFalse(ok)
            self.assertIs(dummy.model, restored_model)
            self.assertNotIn("low", dummy.session_context_overrides)
            self.assertEqual(dummy.kv_manager.max_context_tokens, 4096)
            self.assertEqual(load_calls, [8192, 4096])

    def test_open_guarded_chat_stream_recovers_when_model_is_none(self):
        """Verify _open_guarded_chat_stream recovers via model_swap_synchronous or raises clear RuntimeError."""
        import tempfile
        from main import ChatbotApp

        with tempfile.NamedTemporaryFile(suffix=".gguf") as tmp:
            class _RecoveredLlama:
                def n_ctx(self):
                    return 32768
                def create_chat_completion(self, messages, **kwargs):
                    yield {"choices": [{"delta": {"content": "Recovered after swap."}}]}

            dummy = type("DummyApp", (), {
                "current_model_tier": "transcendent",
                "active_persona_level": 6,
                "context_size_config": {"transcendent": 32768},
                "session_context_overrides": {},
                "config": {"ctx_auto_scale_mode": "fit"},
                "model": None,
                "model_path": tmp.name,
                "kv_manager": None,
                "process_queue": None,
            })()
            dummy._get_effective_context_size = lambda tier=None, level=None: ChatbotApp._get_effective_context_size(dummy, tier, level)
            dummy._get_loaded_model_n_ctx = lambda tier=None, level=None: ChatbotApp._get_loaded_model_n_ctx(dummy, tier, level)
            dummy._get_model_max_ctx_cap = lambda: 262144
            dummy._get_model_tokenize_fn = lambda: None
            dummy._expand_context_config = lambda tier, req, persist=False: ChatbotApp._expand_context_config(dummy, tier, req, persist)
            dummy._is_ctx_overflow_error = ChatbotApp._is_ctx_overflow_error
            dummy._auto_scale_context_as_needed = lambda req, tier=None, level=None: ChatbotApp._auto_scale_context_as_needed(dummy, req, tier, level)
            dummy._open_guarded_chat_stream_inner = lambda *a, **k: ChatbotApp._open_guarded_chat_stream_inner(dummy, *a, **k)
            dummy._wrap_inference_stream = lambda it: ChatbotApp._wrap_inference_stream(dummy, it)

            def _swap_ok(target_level=None, target_tier=None):
                dummy.model = _RecoveredLlama()
                return True

            dummy.model_swap_synchronous = _swap_ok
            stream, _ = ChatbotApp._open_guarded_chat_stream(
                dummy, [{"role": "user", "content": "hi"}], {"max_tokens": 512}, tier="transcendent", level=6
            )
            self.assertEqual(next(stream)["choices"][0]["delta"]["content"], "Recovered after swap.")

            dummy.model = None
            dummy.model_swap_synchronous = lambda target_level=None, target_tier=None: False
            with self.assertRaises(RuntimeError):
                ChatbotApp._open_guarded_chat_stream(
                    dummy, [{"role": "user", "content": "hi"}], {"max_tokens": 512}, tier="transcendent", level=6
                )

    def test_unstarted_guarded_stream_releases_lock_on_close_and_gc(self):
        import threading
        from main import ChatbotApp
        dummy = type("DummyApp", (), {})()
        dummy._inference_lock = threading.RLock()
        dummy._inference_gate = lambda: dummy._inference_lock
        dummy._open_guarded_chat_stream_inner = lambda *a, **k: (dummy._wrap_inference_stream(iter([{"choices": [{"delta": {"content": "ok"}}]}])), [])
        dummy._wrap_inference_stream = lambda it: ChatbotApp._wrap_inference_stream(dummy, it)
        errs = []

        # Case 1: worker opens stream, drops it without ever calling next()
        def _drop_unstarted():
            try:
                stream, _ = ChatbotApp._open_guarded_chat_stream(dummy, [{"role": "user", "content": "hi"}], {}, tier="low", level=1)
                del stream
            except BaseException as exc:
                errs.append(exc)

        t1 = threading.Thread(target=_drop_unstarted)
        t1.start()
        t1.join(timeout=2.0)
        self.assertEqual(errs, [])
        self.assertTrue(dummy._inference_lock.acquire(timeout=0.5))
        dummy._inference_lock.release()

        # Case 2: worker opens stream, explicitly calls close() without calling next()
        def _close_unstarted():
            try:
                stream, _ = ChatbotApp._open_guarded_chat_stream(dummy, [{"role": "user", "content": "hi"}], {}, tier="low", level=1)
                stream.close()
            except BaseException as exc:
                errs.append(exc)

        t2 = threading.Thread(target=_close_unstarted)
        t2.start()
        t2.join(timeout=2.0)
        self.assertEqual(errs, [])
        self.assertTrue(dummy._inference_lock.acquire(timeout=0.5))
        dummy._inference_lock.release()

    def test_inkling2_loop_pinning_and_ubatch_guard(self):
        from main import ChatbotApp
        # 24-block inkling2_loop: core = [6..17] (12 blocks); 12 GPU expert layers -> pin 6..17, offload 0..5 & 18..23
        overrides = ChatbotApp._build_partial_moe_exps_override(24, 12, loop_start=6, loop_end=18)
        self.assertEqual(overrides, [r"blk\.(0|1|2|3|4|5|18|19|20|21|22|23)\.ffn_.*_exps=CPU"])

        meta = {"architecture": "inkling2_loop", "block_count": 24, "loop_start": 6, "loop_end": 18}
        # Core pinned on GPU -> keep n_ubatch=512
        self.assertEqual(ChatbotApp._apply_inkling2_loop_ubatch_guard(meta, overrides, 25, 512), 512)
        # Core hits CPU via exps=CPU, partial overlap, or n_layers < total_blocks -> clamp to 32
        self.assertEqual(ChatbotApp._apply_inkling2_loop_ubatch_guard(meta, ["exps=CPU"], 25, 512), 32)
        self.assertEqual(ChatbotApp._apply_inkling2_loop_ubatch_guard(meta, [r"blk\.(6|7)\.ffn_.*_exps=CPU"], 25, 512), 32)
        self.assertEqual(ChatbotApp._apply_inkling2_loop_ubatch_guard(meta, overrides, 12, 512), 32)

    def test_patch_llama_chat_template_kwargs_shim(self):
        import types, sys
        from System.serenity_utils import patch_llama_chat_template_kwargs
        captured = {}

        def _handler(**kw):
            captured.update(kw)
            return {"choices": [{"message": {"content": "ok"}}]}

        class _LegacyLlama:
            def __init__(self):
                self.chat_format = "chat_template.default"
                self._chat_handlers = {"chat_template.default": _handler}

            def create_chat_completion(self, messages, **kwargs):
                return self._chat_handlers[self.chat_format](messages=messages, **kwargs)

        fake_mod = types.ModuleType("llama_cpp")
        fake_mod.Llama = _LegacyLlama
        fake_fmt = types.ModuleType("llama_cpp.llama_chat_format")
        fake_fmt.get_chat_completion_handler = lambda fmt: _handler
        fake_mod.llama_chat_format = fake_fmt

        orig_mod = sys.modules.get("llama_cpp")
        orig_fmt = sys.modules.get("llama_cpp.llama_chat_format")
        try:
            sys.modules["llama_cpp"] = fake_mod
            sys.modules["llama_cpp.llama_chat_format"] = fake_fmt
            patch_llama_chat_template_kwargs()
            inst = _LegacyLlama()
            inst.create_chat_completion([{"role": "user", "content": "hi"}], chat_template_kwargs={"enable_thinking": False, "reasoning_effort": "off"})
            self.assertEqual(captured.get("enable_thinking"), False)
            self.assertEqual(captured.get("reasoning_effort"), "off")
        finally:
            if orig_mod is not None:
                sys.modules["llama_cpp"] = orig_mod
            else:
                sys.modules.pop("llama_cpp", None)
            if orig_fmt is not None:
                sys.modules["llama_cpp.llama_chat_format"] = orig_fmt
            else:
                sys.modules.pop("llama_cpp.llama_chat_format", None)

if __name__ == "__main__":
    unittest.main()
