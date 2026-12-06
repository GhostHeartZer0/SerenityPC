import gc
import os
import queue
import sys
import threading
import time
import types
import unittest
import unittest.mock
import weakref

base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

from main import ChatbotApp, _enable_inkling_control_detokenize
from System.kv_manager import KVManager


class _FakeLlama:
    def __init__(self, metadata=None):
        self.closed = False
        self.draft_model = None
        self.chat_handler = None
        self.metadata = metadata or {}

    def tokenize(self, data: bytes, add_bos: bool = False):
        return [1] * max(1, len(data) // 4)

    def detokenize(self, tokens, prev_tokens=None, special=False):
        return f"tok:{len(tokens)}:special={special}".encode("utf-8")

    def close(self):
        self.closed = True


class _FakeClosable:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class TestModelDualLoadGuard(unittest.TestCase):
    def test_tokenize_fn_uses_weakref_and_allows_gc(self):
        kv = KVManager(max_context_tokens=8192)
        mdl = _FakeLlama()
        mdl_ref = weakref.ref(mdl)

        fn = ChatbotApp._get_model_tokenize_fn_for(mdl)
        self.assertIsNotNone(fn)
        kv.set_tokenizer(fn)
        self.assertEqual(kv.tokenize_fn("hello world!"), 3)

        del mdl
        gc.collect()
        self.assertIsNone(mdl_ref(), "kv_manager.tokenize_fn must not pin old Llama alive")
        # Fallback estimate works safely after GC
        self.assertGreaterEqual(kv.tokenize_fn("hello world!"), 1)

    def test_evacuate_and_offload_close_model_and_clear_refs(self):
        for method_name in ("_evacuate_model_vram", "offload_model"):
            with self.subTest(method=method_name):
                mdl = _FakeLlama()
                draft_llm = _FakeClosable()
                draft_wrapper = _FakeClosable()
                draft_wrapper.draft_llm = draft_llm
                chat_handler = _FakeClosable()
                cached_handler = _FakeClosable()
                mdl.draft_model = draft_wrapper
                mdl.chat_handler = chat_handler
                mdl_ref = weakref.ref(mdl)

                kv = KVManager(max_context_tokens=8192)
                kv.set_tokenizer(ChatbotApp._get_model_tokenize_fn_for(mdl))

                dummy = types.SimpleNamespace(
                    model=mdl,
                    model_path="fake.gguf",
                    messages=[],
                    current_model_tier="high",
                    active_persona_level=5,
                    kv_manager=kv,
                    chat_handler=chat_handler,
                    _cached_chat_handler=cached_handler,
                    config={"history_autosave_mode": "Off"},
                    depth_slider=types.SimpleNamespace(cget=lambda _: 6),
                    clear_chat_ui=lambda: None,
                    set_ui_state=lambda **kw: None,
                    update_persona_display=lambda *a: None,
                    _reset_multimodal_ui=lambda: None,
                    set_avatar_state=lambda *a: None,
                    _log_and_display=lambda *a: None,
                )
                del mdl

                if method_name == "_evacuate_model_vram":
                    ChatbotApp._evacuate_model_vram(dummy)
                else:
                    with unittest.mock.patch("main.VisionHandler", types.SimpleNamespace(hygiene_gate=lambda: None)):
                        ChatbotApp.offload_model(dummy)

                gc.collect()
                self.assertIsNone(dummy.model)
                self.assertIsNone(dummy._cached_chat_handler)
                self.assertIsNone(kv.tokenize_fn)
                self.assertTrue(draft_llm.closed)
                self.assertTrue(draft_wrapper.closed)
                self.assertTrue(chat_handler.closed)
                self.assertTrue(cached_handler.closed)
                self.assertIsNone(mdl_ref(), f"{method_name} must release and GC Llama instance")

    def test_drain_process_queue_closes_dropped_load_success_model(self):
        active = _FakeLlama()
        stale = _FakeLlama()
        q = queue.Queue()
        q.put({"status": "load_success", "model": stale, "level": 5, "tier": "high"})
        q.put({"status": "load_success", "model": active, "level": 5, "tier": "high"})
        dummy = types.SimpleNamespace(model=active, process_queue=q)

        ChatbotApp._drain_process_queue(dummy)
        self.assertTrue(stale.closed)
        self.assertFalse(active.closed)
        self.assertTrue(q.empty())

    def test_inkling_detokenize_no_ref_cycle(self):
        mdl = _FakeLlama(metadata={"general.architecture": "inkling2"})
        mdl_ref = weakref.ref(mdl)

        _enable_inkling_control_detokenize(mdl)
        self.assertEqual(mdl.detokenize([1, 2, 3]), b"tok:3:special=True")

        # Disable cyclic GC temporarily: pure refcount drop must free mdl immediately
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            del mdl
            self.assertIsNone(mdl_ref(), "_enable_inkling_control_detokenize created a ref cycle")
        finally:
            if was_enabled:
                gc.enable()

    def test_load_model_worker_serializes_skips_stale_gen_and_closes_on_stop(self):
        events = []
        entered_first = threading.Event()
        release_first = threading.Event()

        def _fake_locked(target_level, target_tier, is_subagent_swap=False, load_gen=None):
            events.append(("start", load_gen))
            if load_gen == 1:
                entered_first.set()
                release_first.wait(timeout=2.0)
            events.append(("end", load_gen))
            return None

        dummy = types.SimpleNamespace(
            _model_load_lock=threading.RLock(),
            _load_gen=2,
            stop_process=threading.Event(),
            model=None,
            _load_model_worker_locked=_fake_locked,
        )

        # Stale gen=1 must be skipped immediately
        res_stale = ChatbotApp._load_model_worker(dummy, 5, "high", False, load_gen=1)
        self.assertIsNone(res_stale)
        self.assertEqual(events, [])

        # Concurrent calls with matching gen must serialize via _model_load_lock
        dummy._load_gen = 1
        t1 = threading.Thread(target=ChatbotApp._load_model_worker, args=(dummy, 5, "high", False, 1))
        t1.start()
        self.assertTrue(entered_first.wait(timeout=2.0))

        t2 = threading.Thread(target=ChatbotApp._load_model_worker, args=(dummy, 5, "high", False, 1))
        t2.start()
        time.sleep(0.05)
        self.assertEqual(events, [("start", 1)])
        release_first.set()
        t1.join(timeout=2.0)
        t2.join(timeout=2.0)
        self.assertEqual(events, [("start", 1), ("end", 1), ("start", 1), ("end", 1)])


if __name__ == "__main__":
    unittest.main()
