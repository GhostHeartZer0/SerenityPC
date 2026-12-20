import ctypes
import os
from typing import List, Optional

import numpy as np


class DFlashDraftModel:
    """In-process DFlash / DFlash-2 speculative drafter backed by llama.cpp C API."""

    def __init__(
        self,
        target_llm,
        draft_model_path: str,
        n_gpu_layers: int = 0,
        n_ctx: Optional[int] = None,
        n_threads: Optional[int] = None,
        n_max: Optional[int] = None,
        p_min: float = 0.0,
    ):
        import llama_cpp.llama_cpp as lc

        self._lc = lc
        self._closed = False
        self._target_llm = target_llm
        self._orig_eval = None
        self._orig_reset = None
        self._model_dft = None
        self._ctx_dft = None
        self._batch = None
        self._batch_inject = None
        self._target_ctx_p = None
        self.target_layer_ids: List[int] = []
        self.use_dev_features = False
        self._pending_verify = False
        self.draft_calls = 0
        self.draft_tokens_proposed = 0

        target_ctx = getattr(target_llm, "_ctx", None)
        target_mdl = getattr(target_llm, "_model", None)
        target_ctx_p = getattr(target_ctx, "ctx", None)
        target_model_p = getattr(target_mdl, "model", None)
        if not target_ctx_p or not target_model_p:
            raise ValueError("Target Llama instance has no active model/context.")
        self._target_ctx_p = target_ctx_p

        mparams = lc.llama_model_default_params()
        mparams.n_gpu_layers = int(n_gpu_layers)
        mparams.use_mmap = True
        self._model_dft = lc.llama_model_load_from_file(draft_model_path.encode("utf-8"), mparams)
        if not self._model_dft:
            raise RuntimeError(f"Failed to load DFlash model: {draft_model_path}")

        try:
            self.variant = int(lc.llama_model_dflash_variant(self._model_dft))
            if self.variant not in (lc.LLAMA_DFLASH_VARIANT_DFLASH, lc.LLAMA_DFLASH_VARIANT_DFLASH2):
                raise ValueError(f"Model is not DFlash/DFlash2 (variant={self.variant}): {draft_model_path}")

            self.selector_top_k = int(lc.llama_model_dflash_selector_top_k(self._model_dft))
            n_lids = int(lc.llama_model_target_layer_ids_n(self._model_dft))
            if n_lids <= 0:
                raise ValueError(f"DFlash model reports no target_layer_ids: {draft_model_path}")
            lids_ptr = lc.llama_model_target_layer_ids(self._model_dft)
            self.target_layer_ids = [int(lids_ptr[i]) for i in range(n_lids)]

            self.n_embd_tgt = int(lc.llama_model_n_embd(target_model_p))
            self.n_embd_dec = int(lc.llama_model_n_embd(self._model_dft))
            self.n_embd_enc = len(self.target_layer_ids) * self.n_embd_tgt

            self.block_size = self._meta_int(b"dflash.block_size", 16)
            self.causal_attn = self._meta_bool(b"dflash.attention.causal", False)

            vocab_dft = lc.llama_model_get_vocab(self._model_dft)
            self.mask_token_id = int(lc.llama_vocab_mask(vocab_dft))
            self._n_vocab_dft = int(lc.llama_vocab_n_tokens(vocab_dft))

            self.n_draft = min(int(n_max), self.block_size - 1) if n_max else (self.block_size - 1)
            self.p_min = float(p_min)

            if n_threads is None:
                try:
                    from System.serenity_utils import HardwareProfile
                    n_threads = HardwareProfile.get_optimal_threads(is_draft=True)
                except Exception:
                    n_threads = 2

            tgt_n_ctx = int(target_llm.n_ctx()) if callable(getattr(target_llm, "n_ctx", None)) else int(getattr(target_llm, "_n_ctx", 4096))
            resolved_n_ctx = int(n_ctx) if n_ctx else tgt_n_ctx
            self._n_ctx_dft = resolved_n_ctx

            cparams = lc.llama_context_default_params()
            cparams.n_ctx = resolved_n_ctx
            cparams.n_batch = max(512, self.block_size)
            cparams.n_ubatch = max(512, self.block_size)
            cparams.n_seq_max = 1
            cparams.n_threads = int(n_threads)
            cparams.n_threads_batch = int(n_threads)
            cparams.ctx_other = target_ctx_p

            self._ctx_dft = lc.llama_init_from_model(self._model_dft, cparams)
            if not self._ctx_dft:
                raise RuntimeError("llama_init_from_model failed for DFlash context.")

            for lid in self.target_layer_ids:
                lc.llama_set_embeddings_layer_inp(target_ctx_p, int(lid), True)

            ascending = all(a < b for a, b in zip(self.target_layer_ids, self.target_layer_ids[1:]))
            if ascending and os.environ.get("LLAMA_DFLASH_DEV", "1") != "0":
                lc.llama_set_embeddings_layer_inp_dev(target_ctx_p, True)
                if lc.llama_supports_embd_row(self._ctx_dft):
                    self.use_dev_features = True
                else:
                    lc.llama_set_embeddings_layer_inp_dev(target_ctx_p, False)

            nextn_masked = self.variant != lc.LLAMA_DFLASH_VARIANT_DFLASH2
            lc.llama_set_embeddings_nextn(self._ctx_dft, True, nextn_masked)
            lc.llama_set_causal_attn(self._ctx_dft, self.causal_attn)

            self._batch = lc.llama_batch_ext_init(self._ctx_dft)
            self._batch_inject = lc.llama_batch_ext_init(self._ctx_dft)
            if not self._batch or not self._batch_inject:
                raise RuntimeError("llama_batch_ext_init failed for DFlash.")

            self._orig_eval = target_llm.eval
            self._orig_reset = target_llm.reset
            target_llm.eval = self._wrapped_eval
            target_llm.reset = self._wrapped_reset
            target_llm.draft_model = self
        except Exception:
            self.close()
            raise

    def _meta_int(self, key: bytes, default: int) -> int:
        buf = ctypes.create_string_buffer(32)
        if self._lc.llama_model_meta_val_str(self._model_dft, key, buf, ctypes.sizeof(buf)) >= 0:
            try:
                return int(buf.value.decode("utf-8", errors="ignore").strip())
            except ValueError:
                pass
        return default

    def _meta_bool(self, key: bytes, default: bool) -> bool:
        buf = ctypes.create_string_buffer(32)
        if self._lc.llama_model_meta_val_str(self._model_dft, key, buf, ctypes.sizeof(buf)) >= 0:
            return buf.value.decode("utf-8", errors="ignore").strip().lower() == "true"
        return default

    def _wrapped_reset(self):
        if self._orig_reset is not None:
            self._orig_reset()
        if not self._closed and self._ctx_dft:
            mem = self._lc.llama_get_memory(self._ctx_dft)
            if mem:
                self._lc.llama_memory_clear(mem, True)

    def _wrapped_eval(self, tokens):
        if self._closed or not tokens:
            return self._orig_eval(tokens)

        lc = self._lc
        tgt = self._target_llm
        tgt._ctx.kv_cache_seq_rm(-1, tgt.n_tokens, -1)
        mem_dft = lc.llama_get_memory(self._ctx_dft)
        if mem_dft:
            lc.llama_memory_seq_rm(mem_dft, 0, tgt.n_tokens, -1)

        need_all_logits = bool(tgt._logits_all or self._pending_verify)
        self._pending_verify = False

        for i in range(0, len(tokens), tgt.n_batch):
            batch = tokens[i : min(len(tokens), i + tgt.n_batch)]
            n_past = tgt.n_tokens
            n_tok = len(batch)
            tgt._batch.set_batch(batch=batch, n_past=n_past, logits_all=need_all_logits)
            tgt._ctx.decode(tgt._batch)
            self._inject_target_features(n_past, n_tok)
            tgt.input_ids[n_past : n_past + n_tok] = batch
            if tgt._logits_all:
                rows, cols = n_tok, tgt._n_vocab
                logits = np.ctypeslib.as_array(tgt._ctx.get_logits(), shape=(rows * cols,))
                tgt.scores[n_past : n_past + n_tok, :].reshape(-1)[::] = logits
            tgt.n_tokens += n_tok
            tgt._requires_eval = False

    def _inject_target_features(self, n_past: int, n_rows: int) -> None:
        lc = self._lc
        n_ubatch = max(1, int(lc.llama_n_ubatch(self._ctx_dft)))

        for offset in range(0, n_rows, n_ubatch):
            n_chunk = min(n_ubatch, n_rows - offset)
            lc.llama_batch_ext_clear(self._batch_inject)
            buf = None  # Keep host feature buffer alive through llama_process

            if self.use_dev_features:
                for i in range(n_chunk):
                    row = offset + i
                    p = n_past + row
                    pos_arr = (lc.llama_pos * 4)(p, p, p, 0)
                    idx = lc.llama_batch_ext_add_embd_row(self._batch_inject, 0, row)
                    lc.llama_batch_ext_set_pos(self._batch_inject, idx, pos_arr)
                    lc.llama_batch_ext_set_output_logits(self._batch_inject, idx, False)
            else:
                buf = np.empty((n_chunk, self.n_embd_enc), dtype=np.float32)
                for k, lid in enumerate(self.target_layer_ids):
                    ptr = lc.llama_get_embeddings_layer_inp(self._target_ctx_p, int(lid))
                    if not ptr:
                        raise RuntimeError(f"DFlash: target layer {lid} input embedding not extracted.")
                    layer_arr = np.ctypeslib.as_array(ptr, shape=(n_rows, self.n_embd_tgt))
                    buf[:, k * self.n_embd_tgt : (k + 1) * self.n_embd_tgt] = layer_arr[offset : offset + n_chunk, :]

                for i in range(n_chunk):
                    row_ptr = buf[i].ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                    embd = lc.llama_embd(row_ptr, 1, self.n_embd_enc)
                    idx = lc.llama_batch_ext_add_embd(self._batch_inject, 0, embd)
                    p = n_past + offset + i
                    pos_arr = (lc.llama_pos * 4)(p, p, p, 0)
                    lc.llama_batch_ext_set_pos(self._batch_inject, idx, pos_arr)
                    lc.llama_batch_ext_set_output_logits(self._batch_inject, idx, False)

            rc = lc.llama_process(self._ctx_dft, lc.LLAMA_PROCESS_TYPE_DECODE, self._batch_inject)
            del buf
            if rc != 0:
                raise RuntimeError(f"DFlash feature injection llama_process failed (rc={rc}).")

    @staticmethod
    def decode_dflash2_lattice(
        lattice: np.ndarray, n_block: int, top_k: int, p_min: float = 0.0
    ) -> List[int]:
        """Walk the DFlash-2 selector lattice greedily across positions 1..n_block-1."""
        if top_k <= 0 or n_block <= 1:
            return []
        drafted: List[int] = []
        predecessor = 0
        for i in range(1, n_block):
            row = lattice[i]
            start = top_k + predecessor * top_k
            scores = row[start : start + top_k]
            predecessor = int(np.argmax(scores))
            if p_min > 0.0:
                shifted = scores - scores[predecessor]
                inv_prob = float(np.sum(np.exp(shifted)))
                if inv_prob <= 0.0 or (1.0 / inv_prob) < p_min:
                    break
            drafted.append(int(row[predecessor]))
        return drafted

    def __call__(self, input_ids, **kwargs):
        if self._closed or len(input_ids) == 0:
            return np.array([], dtype=np.intc)

        lc = self._lc
        pos0 = len(input_ids) - 1
        id_last = int(input_ids[-1])
        max_draft = min(self.n_draft, self._n_ctx_dft - pos0 - 1)
        if max_draft <= 0:
            return np.array([], dtype=np.intc)

        mem_dft = lc.llama_get_memory(self._ctx_dft)
        if mem_dft:
            lc.llama_memory_seq_rm(mem_dft, 0, pos0, -1)

        n_block = max_draft + 1
        want_logits = self.variant == lc.LLAMA_DFLASH_VARIANT_DFLASH
        lc.llama_batch_ext_clear(self._batch)
        for i in range(n_block):
            tok = id_last if i == 0 else self.mask_token_id
            idx = lc.llama_batch_ext_add_token(self._batch, 0, tok)
            p = pos0 + i
            pos_arr = (lc.llama_pos * 4)(p, p, p, 0)
            lc.llama_batch_ext_set_pos(self._batch, idx, pos_arr)
            lc.llama_batch_ext_set_output_logits(self._batch, idx, want_logits)

        rc = lc.llama_process(self._ctx_dft, lc.LLAMA_PROCESS_TYPE_DECODE, self._batch)
        if rc != 0:
            if mem_dft:
                lc.llama_memory_seq_rm(mem_dft, 0, pos0, -1)
            return np.array([], dtype=np.intc)

        drafted: List[int] = []
        if self.variant == lc.LLAMA_DFLASH_VARIANT_DFLASH2:
            lattice_ptr = lc.llama_get_embeddings_nextn(self._ctx_dft)
            if lattice_ptr:
                lattice = np.ctypeslib.as_array(lattice_ptr, shape=(n_block, self.n_embd_dec))
                drafted = self.decode_dflash2_lattice(
                    lattice, n_block, self.selector_top_k, self.p_min
                )
        else:
            for i in range(1, n_block):
                lptr = lc.llama_get_logits_ith(self._ctx_dft, i)
                if not lptr:
                    break
                logits = np.ctypeslib.as_array(lptr, shape=(self._n_vocab_dft,))
                drafted.append(int(np.argmax(logits)))

        if mem_dft:
            lc.llama_memory_seq_rm(mem_dft, 0, pos0, -1)

        self._pending_verify = bool(drafted)
        self.draft_calls += 1
        self.draft_tokens_proposed += len(drafted)
        return np.array(drafted, dtype=np.intc)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        lc = self._lc

        if self._target_llm is not None:
            if self._orig_eval is not None:
                try:
                    self._target_llm.eval = self._orig_eval
                except Exception:
                    pass
            if self._orig_reset is not None:
                try:
                    self._target_llm.reset = self._orig_reset
                except Exception:
                    pass
            if getattr(self._target_llm, "draft_model", None) is self:
                try:
                    self._target_llm.draft_model = None
                except Exception:
                    pass

        if self._target_ctx_p:
            for lid in self.target_layer_ids:
                try:
                    lc.llama_set_embeddings_layer_inp(self._target_ctx_p, int(lid), False)
                except Exception:
                    pass
            if self.use_dev_features:
                try:
                    lc.llama_set_embeddings_layer_inp_dev(self._target_ctx_p, False)
                except Exception:
                    pass

        for attr, fn in (
            ("_batch", lc.llama_batch_ext_free),
            ("_batch_inject", lc.llama_batch_ext_free),
            ("_ctx_dft", lc.llama_free),
            ("_model_dft", lc.llama_model_free),
        ):
            handle = getattr(self, attr, None)
            if handle:
                setattr(self, attr, None)
                try:
                    fn(handle)
                except Exception:
                    pass

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
