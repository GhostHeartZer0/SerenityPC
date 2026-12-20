import ctypes
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from System.dflash_draft_model import DFlashDraftModel
from System.mtp_combo_scanner import find_acceptable_combos, is_dflash_drafter


MUSE_TARGET = r"S:\LLM\Glimmer 1.5\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"
MUSE_DFLASH = r"S:\LLM\Glimmer 1.5\dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"


class TestDFlashScannerAndLattice(unittest.TestCase):
    def test_is_dflash_drafter_by_arch_and_filename(self):
        self.assertTrue(is_dflash_drafter("any_model.gguf", {"general.architecture": "dflash"}))
        self.assertTrue(is_dflash_drafter("C:/models/dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf", {}))
        self.assertFalse(is_dflash_drafter("C:/models/Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf", {"general.architecture": "llama"}))

    def test_find_acceptable_combos_pairs_dflash_with_muse_glimmer(self):
        models = [
            {
                "filename": "Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf",
                "path": r"S:\LLM\Glimmer 1.5\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf",
                "size_gb": 14.6,
                "arch": "llama",
                "vocab_size": 202048,
                "context_len": 1048576,
                "is_assistant_head": False,
                "is_dflash_drafter": False,
                "has_baked_in_mtp": False,
            },
            {
                "filename": "dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf",
                "path": r"S:\LLM\Glimmer 1.5\dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf",
                "size_gb": 1.75,
                "arch": "dflash",
                "vocab_size": 202048,
                "context_len": 1048576,
                "is_assistant_head": False,
                "is_dflash_drafter": True,
                "has_baked_in_mtp": False,
            },
        ]
        combos = find_acceptable_combos(models, vram_gb=6.0)
        self.assertEqual(len(combos), 1)
        self.assertTrue(combos[0]["is_dflash_drafter"])
        self.assertEqual(combos[0]["drafter"]["filename"], "dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf")
        self.assertEqual(combos[0]["drafter_rec_layers"], 0)
        self.assertEqual(combos[0]["fallback"], "DFlash-2 Drafter")

    def test_decode_dflash2_lattice_greedy_and_pmin(self):
        top_k = 3
        n_block = 4
        n_embd = top_k + top_k * top_k
        lattice = np.zeros((n_block, n_embd), dtype=np.float32)

        # Row 1: candidates [101, 102, 103]; pred=0 scores [0.1, 5.0, 0.2] -> picks idx 1 (token 102)
        lattice[1, :3] = [101, 102, 103]
        lattice[1, 3:6] = [0.1, 5.0, 0.2]

        # Row 2: candidates [201, 202, 203]; pred=1 scores [0.0, 0.0, 4.0] -> picks idx 2 (token 203)
        lattice[2, :3] = [201, 202, 203]
        lattice[2, 6:9] = [0.0, 0.0, 4.0]

        # Row 3: candidates [301, 302, 303]; pred=2 scores [0.1, 0.2, 0.15] -> low confidence
        lattice[3, :3] = [301, 302, 303]
        lattice[3, 9:12] = [0.1, 0.2, 0.15]

        self.assertEqual(DFlashDraftModel.decode_dflash2_lattice(lattice, n_block, top_k, p_min=0.0), [102, 203, 302])
        self.assertEqual(DFlashDraftModel.decode_dflash2_lattice(lattice, n_block, top_k, p_min=0.5), [102, 203])


class TestDFlashDraftModelLifecycle(unittest.TestCase):
    def test_wrapped_eval_host_copy_and_idempotent_close(self):
        fake_lc = MagicMock()
        fake_lc.LLAMA_DFLASH_VARIANT_DFLASH = 0
        fake_lc.LLAMA_DFLASH_VARIANT_DFLASH2 = 1
        fake_lc.LLAMA_PROCESS_TYPE_DECODE = 1
        fake_lc.llama_pos = ctypes.c_int32
        fake_lc.llama_model_default_params.return_value = SimpleNamespace(n_gpu_layers=0, use_mmap=True)
        fake_lc.llama_model_load_from_file.return_value = 1001
        fake_lc.llama_model_dflash_variant.return_value = 1
        fake_lc.llama_model_dflash_selector_top_k.return_value = 4
        fake_lc.llama_model_target_layer_ids_n.return_value = 2
        fake_lc.llama_model_target_layer_ids.return_value = (ctypes.c_int32 * 2)(2, 14)
        fake_lc.llama_model_n_embd.side_effect = [8, 16]
        fake_lc.llama_model_meta_val_str.return_value = -1
        fake_lc.llama_model_get_vocab.return_value = 2001
        fake_lc.llama_vocab_mask.return_value = 201818
        fake_lc.llama_vocab_n_tokens.return_value = 202048
        fake_lc.llama_context_default_params.return_value = SimpleNamespace(
            n_ctx=0, n_batch=0, n_ubatch=0, n_seq_max=0, n_threads=0, n_threads_batch=0, ctx_other=None
        )
        fake_lc.llama_init_from_model.return_value = 3001
        fake_lc.llama_supports_embd_row.return_value = False
        fake_lc.llama_batch_ext_init.side_effect = [4001, 4002]
        fake_lc.llama_get_memory.return_value = 5001
        fake_lc.llama_n_ubatch.return_value = 512
        fake_lc.llama_batch_ext_add_embd.side_effect = lambda b, s, e: 0
        fake_lc.llama_process.return_value = 0

        layer2 = (ctypes.c_float * 16)(*([1.0] * 16))
        layer14 = (ctypes.c_float * 16)(*([2.0] * 16))
        p_layer2 = ctypes.cast(layer2, ctypes.POINTER(ctypes.c_float))
        p_layer14 = ctypes.cast(layer14, ctypes.POINTER(ctypes.c_float))
        fake_lc.llama_get_embeddings_layer_inp.side_effect = lambda ctx, lid: p_layer2 if lid == 2 else p_layer14
        fake_lc.llama_embd.side_effect = lambda ptr, nr, ne: (ptr, nr, ne)

        orig_eval = MagicMock()
        orig_reset = MagicMock()
        target_ctx = SimpleNamespace(ctx=9001, kv_cache_seq_rm=MagicMock())
        target_llm = SimpleNamespace(
            _ctx=target_ctx,
            _model=SimpleNamespace(model=9002),
            _logits_all=False,
            _requires_eval=True,
            n_tokens=0,
            n_batch=16,
            input_ids=np.zeros(64, dtype=np.int32),
            _batch=SimpleNamespace(set_batch=MagicMock()),
            n_ctx=lambda: 64,
            eval=orig_eval,
            reset=orig_reset,
        )
        target_ctx.decode = MagicMock()

        import llama_cpp.llama_cpp as real_lc  # Ensure package is initialized before patching submodule
        with patch.dict("sys.modules", {"llama_cpp.llama_cpp": fake_lc}), patch.object(
            sys.modules["llama_cpp"], "llama_cpp", fake_lc
        ):
            draft = DFlashDraftModel(target_llm, "dummy.gguf", n_gpu_layers=0)
            self.assertFalse(draft.use_dev_features)
            self.assertIs(target_llm.draft_model, draft)

            draft._pending_verify = True
            target_llm.eval([10, 11])
            target_llm._batch.set_batch.assert_called_once_with(batch=[10, 11], n_past=0, logits_all=True)
            self.assertEqual(target_llm.n_tokens, 2)
            self.assertFalse(draft._pending_verify)
            fake_lc.llama_memory_seq_rm.assert_called_with(5001, 0, 0, -1)
            self.assertEqual(fake_lc.llama_batch_ext_add_embd.call_count, 2)

            draft.close()
            draft.close()
            self.assertIs(target_llm.eval, orig_eval)
            self.assertIs(target_llm.reset, orig_reset)
            self.assertIsNone(target_llm.draft_model)
            self.assertEqual(fake_lc.llama_batch_ext_free.call_count, 2)
            fake_lc.llama_free.assert_called_once_with(3001)
            fake_lc.llama_model_free.assert_called_once_with(1001)


@unittest.skipUnless(
    os.path.exists(MUSE_TARGET) and os.path.exists(MUSE_DFLASH),
    "Muse Glimmer 1.5 GGUF or DFlash-2 GGUF not present on disk",
)
class TestLiveMuseGlimmerDFlash2(unittest.TestCase):
    def test_live_muse_glimmer_1_5_with_dflash2(self):
        from llama_cpp import Llama

        llm = Llama(
            model_path=MUSE_TARGET,
            n_gpu_layers=10,
            n_ctx=512,
            n_batch=256,
            n_ubatch=256,
            flash_attn=True,
            logits_all=False,
            verbose=False,
        )
        draft = None
        try:
            draft = DFlashDraftModel(llm, MUSE_DFLASH, n_gpu_layers=0)
            self.assertEqual(draft.variant, 1)
            self.assertEqual(draft.selector_top_k, 16)

            tokens = llm.tokenize(b"def fibonacci(n):\n")
            generated = []
            for tok in llm.generate(tokens, temp=0.0):
                generated.append(tok)
                if len(generated) >= 20:
                    break

            self.assertEqual(len(generated), 20)
            self.assertGreater(draft.draft_calls, 0)
            self.assertGreater(draft.draft_tokens_proposed, 0)
            decoded = llm.detokenize(generated).decode("utf-8", errors="replace")
            self.assertTrue(len(decoded.strip()) > 0)
        finally:
            if draft is not None:
                draft.close()
            llm.close()
