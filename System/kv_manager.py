from typing import List, Dict, Any, Optional, Callable
from System.tri_attention_core import TriAttentionScorer
try:
    from System.serenity_utils import safe_zlib_decompress
except ImportError:
    from serenity_utils import safe_zlib_decompress
import logging
import numpy as np
import os


class KVManager:
    """
    Manages the context window by pruning messages when they exceed
    the maximum context threshold or computing dynamic auto-scaling targets.
    """
    # App-level context ceiling: highest openly-available context window (Llama 4 Scout,
    # 10,485,760 tok). This replaces the old hard 262144 (256K) app cap; per-model clamping
    # still applies via llama_model_n_ctx_train in ChatbotApp._get_model_max_ctx_cap.
    APP_CTX_CEILING = 10485760
    CTX_LADDER = (2048, 4096, 6144, 8192, 12288, 16384, 24576, 32768, 40860, 49152, 57344, 65536, 81920, 98304, 114688, 131072, 163840, 196608, 229376, 262144, 327680, 393216, 524288, 655360, 786432, 1048576, 2097152, 3145728, 5242880, 10485760)

    def __init__(
        self,
        max_context_tokens: int = APP_CTX_CEILING,
        prune_ratio: float = 0.5,
        fluff_trim_enabled: bool = True,
        fluff_trim_endpoint: Optional[str] = None,
        oversight_controller: Any = None,
        backup_guard: Any = None,
        history_dir: Optional[str] = None,
        vault_manager: Any = None,
        active_level: int = 3,
        kv_trim_oversight_enabled: bool = False,
        tokenize_fn: Optional[Callable[[str], int]] = None,
    ):
        self.max_context_tokens = max_context_tokens
        self.prune_ratio = prune_ratio
        self.fluff_trim_enabled = bool(fluff_trim_enabled)
        self.fluff_trim_endpoint = fluff_trim_endpoint
        self.oversight_controller = oversight_controller
        self.backup_guard = backup_guard
        self.history_dir = history_dir
        self.vault_manager = vault_manager
        self.active_level = int(active_level or 3)
        self.kv_trim_oversight_enabled = bool(kv_trim_oversight_enabled)
        self.tokenize_fn = tokenize_fn if callable(tokenize_fn) else None
        self.scorer = TriAttentionScorer(budget_ratio=prune_ratio)
        self.logger = logging.getLogger("KVManager")

    def set_max_context(self, max_context_tokens: int):
        """Dynamically update maximum context capacity matching active model tier."""
        self.max_context_tokens = max_context_tokens

    def set_tokenizer(self, tokenize_fn: Optional[Callable[[str], int]]):
        """Attach or clear a live model tokenizer callback for exact token counting."""
        self.tokenize_fn = tokenize_fn if callable(tokenize_fn) else None

    def trim_fluff(self, text: str, target_level: Optional[int] = None) -> str:
        """Trims pre-KV filler via OversightController (if attached) or 420M LoRA/StyleTransplanter."""
        if not self.fluff_trim_enabled or not text or not isinstance(text, str):
            return text
        try:
            from System.fluff_trimmer import trim_fluff as _trim
        except Exception:
            try:
                from fluff_trimmer import trim_fluff as _trim
            except Exception:
                return text

        lvl = int(target_level if target_level is not None else self.active_level)
        if self.kv_trim_oversight_enabled and self.oversight_controller is not None:
            gated_text, _verdict = self.oversight_controller.gate_text_trim(
                source_text=text,
                target_level=lvl,
                trimmer_fn=lambda s, improvement_points=None: _trim(
                    s, endpoint=self.fluff_trim_endpoint, improvement_points=improvement_points
                ),
                context_label="kv_turn",
            )
            return gated_text
        return _trim(text, endpoint=self.fluff_trim_endpoint)

    @classmethod
    def compute_scaled_context(cls, current_ctx: int, required_tokens: int, mode: str = "step_up", max_cap: int = APP_CTX_CEILING) -> int:
        """
        Calculates target context window size from CTX_LADDER based on scaling mode:
        - 'step_up': Advances to the next ladder step(s) sufficient to hold required_tokens.
        - '2x': Doubles current_ctx until >= required_tokens (snapped to ladder).
        - 'fit': Selects exact smallest ladder step >= required_tokens.
        """
        cur = max(2048, int(current_ctx or 4096))
        req = max(cur + 1, int(required_tokens))
        m = str(mode or "step_up").lower().strip()

        if m == "2x":
            target = cur
            while target < req and target < max_cap:
                target *= 2
            for step in cls.CTX_LADDER:
                if step >= target:
                    return min(max_cap, step)
            return min(max_cap, target)

        if m == "step_up":
            next_steps = [s for s in cls.CTX_LADDER if s > cur]
            for step in next_steps:
                if step >= req:
                    return min(max_cap, step)
            return min(max_cap, next_steps[-1] if next_steps else max_cap)

        # Default / 'fit': smallest ladder rung >= req
        for step in cls.CTX_LADDER:
            if step >= req and step > cur:
                return min(max_cap, step)
        return min(max_cap, max(cur, req))

    @staticmethod
    def _count_text_tokens(text: str, tokenize_fn: Optional[Callable[[str], int]] = None, chars_per_tok: int = 4) -> int:
        if not text:
            return 0
        if callable(tokenize_fn):
            try:
                toks = int(tokenize_fn(text))
                if toks >= 0:
                    return max(1, toks)
            except Exception:
                pass
        if chars_per_tok <= 3:
            return max(1, (len(text) + 2) // 3)
        return max(1, len(text) // 4)

    def _estimate_tokens(self, content: Any) -> int:
        """Token estimation using live tokenizer when attached, else 4 chars/token fallback."""
        if isinstance(content, str):
            return self._count_text_tokens(content, self.tokenize_fn, chars_per_tok=4)
        if isinstance(content, list):
            total = 0
            for item in content:
                if isinstance(item, dict):
                    if item.get("type") in ("image_url", "input_audio"):
                        total += 576
                    else:
                        txt = item.get("text", "") or str(item.get("image_url", ""))
                        total += self._count_text_tokens(str(txt), self.tokenize_fn, chars_per_tok=4)
                else:
                    total += self._count_text_tokens(str(item), self.tokenize_fn, chars_per_tok=4)
            return max(1, total)
        return 1

    def _get_messages_token_count(self, messages: List[Dict[str, str]]) -> int:
        return sum(self._estimate_tokens(msg.get("content", "")) for msg in messages)

    def enforce_kv_budget(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Evaluates the message list. If it exceeds the maximum context threshold,
        trims non-system conversational fluff cleanly and prunes down to `prune_ratio` * max_context via Tri-Attention.
        """
        orig_toks = [self._estimate_tokens(m.get("content", "")) for m in messages]
        current_tokens = sum(orig_toks)

        # If we have headroom, we don't prune. We use a 90% threshold for triggering
        trigger_threshold = int(self.max_context_tokens * 0.9)

        if current_tokens < trigger_threshold:
            return messages

        if self.backup_guard is not None and self.history_dir:
            ok_bak, bak_info = self.backup_guard.backup_context_payload(
                messages,
                history_dir=self.history_dir,
                vault_manager=self.vault_manager,
                label="kv_messages",
            )
            if not ok_bak:
                self.logger.warning(f"[BackupGuard] Context backup failed ({bak_info}); aborting KV trim/prune.")
                return messages

        self.logger.info(f"[TriAttention] KV Cache overflow detected ({current_tokens} > {trigger_threshold}). Trimming & Pruning...")

        # Work on shallow copies so caller's raw history is never mutated; never alter system prompts or latest user turn
        working_messages: List[Dict[str, Any]] = []
        working_toks: List[int] = []
        last_idx = len(messages) - 1
        for idx, msg in enumerate(messages):
            m_copy = dict(msg)
            content = m_copy.get("content")
            is_mandatory = (m_copy.get("role") == "system" or idx == last_idx)
            tok_cnt = orig_toks[idx]
            if not is_mandatory and isinstance(content, str) and len(content) > 64:
                trimmed = self.trim_fluff(content)
                if trimmed != content:
                    m_copy["content"] = trimmed
                    tok_cnt = self._estimate_tokens(trimmed)
            working_messages.append(m_copy)
            working_toks.append(tok_cnt)

        trimmed_tokens = sum(working_toks)
        if trimmed_tokens < trigger_threshold:
            self.logger.info(f"[TriAttention] Pre-KV Fluff Trim resolved overflow. Tokens: {current_tokens} -> {trimmed_tokens}")
            return working_messages

        target_tokens = int(self.max_context_tokens * self.prune_ratio)
        scores = self.scorer.score_messages(working_messages)
        sorted_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)

        kept_indices = []
        tokens_accumulated = 0

        for idx in sorted_indices:
            msg_tokens = working_toks[idx]
            is_mandatory = (working_messages[idx].get("role") == "system" or idx == last_idx)

            if tokens_accumulated + msg_tokens <= target_tokens or is_mandatory:
                kept_indices.append(idx)
                tokens_accumulated += msg_tokens

        kept_indices = sorted(list(set(kept_indices)))
        pruned_messages = [working_messages[i] for i in kept_indices]
        new_tokens = sum(working_toks[i] for i in kept_indices)

        self.logger.info(f"[TriAttention] KV Pruning Complete. Kept {len(kept_indices)}/{len(messages)} turns. Tokens: {current_tokens} -> {new_tokens}")
        return pruned_messages

    def enforce_string_kv_budget(self, text: str) -> str:
        """
        Prunes a single massive string (like deep cook draft history) using pre-chunk fluff trimming + chunking.
        """
        current_tokens = self._estimate_tokens(text)
        trigger_threshold = int(self.max_context_tokens * 0.9)

        if current_tokens < trigger_threshold:
            return text

        if self.backup_guard is not None and self.history_dir:
            ok_bak, bak_info = self.backup_guard.backup_context_payload(
                text,
                history_dir=self.history_dir,
                vault_manager=self.vault_manager,
                label="kv_string",
            )
            if not ok_bak:
                self.logger.warning(f"[BackupGuard] String context backup failed ({bak_info}); aborting trim/prune.")
                return text

        self.logger.info(f"[TriAttention] String overflow detected ({current_tokens} > {trigger_threshold}). Chunk Trimming & Pruning...")

        chunks = [c.strip() for c in text.split("\n\n") if c.strip()]
        if len(chunks) < 3:
            return text

        trimmed_chunks = [
            self.trim_fluff(c) if idx < len(chunks) - 1 else c
            for idx, c in enumerate(chunks)
        ]

        target_tokens = int(self.max_context_tokens * self.prune_ratio)
        dummy_messages = [{"role": "user", "content": c} for c in trimmed_chunks]

        scores = self.scorer.score_messages(dummy_messages)
        sorted_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)

        kept_indices = []
        tokens_accumulated = 0

        for idx in sorted_indices:
            chunk_tokens = self._estimate_tokens(trimmed_chunks[idx])
            if tokens_accumulated + chunk_tokens <= target_tokens or idx == len(trimmed_chunks) - 1:
                kept_indices.append(idx)
                tokens_accumulated += chunk_tokens

        kept_indices = sorted(list(set(kept_indices)))
        return "\n\n[...] (Sparsified by TriAttention) [...]\n\n".join([trimmed_chunks[i] for i in kept_indices])

    @classmethod
    def _estimate_message_tokens(
        cls,
        msg: Dict[str, Any],
        tokenize_fn: Optional[Callable[[str], int]] = None,
    ) -> int:
        """Conservative token estimate for a chat message including framing, tool_calls, and reasoning."""
        total = 16
        content = msg.get("content", "")
        if isinstance(content, str):
            total += cls._count_text_tokens(content, tokenize_fn, chars_per_tok=3)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    if part.get("type") in ("image_url", "input_audio"):
                        total += 576
                    elif part.get("type") == "text":
                        total += cls._count_text_tokens(str(part.get("text", "")), tokenize_fn, chars_per_tok=3)
                    else:
                        total += cls._count_text_tokens(str(part), tokenize_fn, chars_per_tok=3)
                else:
                    total += cls._count_text_tokens(str(part), tokenize_fn, chars_per_tok=3)
        elif content is not None:
            total += cls._count_text_tokens(str(content), tokenize_fn, chars_per_tok=3)

        if msg.get("reasoning_content"):
            total += cls._count_text_tokens(str(msg.get("reasoning_content")), tokenize_fn, chars_per_tok=3)
        if msg.get("tool_calls"):
            total += cls._count_text_tokens(str(msg.get("tool_calls")), tokenize_fn, chars_per_tok=3)
        return total

    @classmethod
    def _middle_truncate_text(
        cls,
        text: str,
        target_tokens: int,
        max_window_tokens: int,
        tokenize_fn: Optional[Callable[[str], int]] = None,
    ) -> str:
        """Preserves 60% head and 40% tail of text so total tokens <= target_tokens."""
        if not text or target_tokens <= 0:
            return ""
        cur_tok = cls._count_text_tokens(text, tokenize_fn, chars_per_tok=3)
        if cur_tok <= target_tokens:
            return text

        marker = f"\n\n[... middle omitted to fit {max_window_tokens}-token KV context window ...]\n\n"
        marker_tok = cls._count_text_tokens(marker, tokenize_fn, chars_per_tok=3)
        avail_tok = max(16, target_tokens - marker_tok)

        if target_tokens <= marker_tok + 16:
            char_cap = max(32, target_tokens * 2)
            return text[:char_cap]

        char_budget = max(64, int(len(text) * (avail_tok / max(1, cur_tok)) * 0.92))
        for _ in range(5):
            head_chars = max(16, int(char_budget * 0.6))
            tail_chars = max(16, char_budget - head_chars)
            candidate = text[:head_chars] + marker + text[-tail_chars:]
            cand_tok = cls._count_text_tokens(candidate, tokenize_fn, chars_per_tok=3)
            if cand_tok <= target_tokens:
                return candidate
            ratio = avail_tok / max(1, cand_tok)
            char_budget = max(32, int(char_budget * min(0.85, ratio * 0.92)))

        head_chars = max(16, int(char_budget * 0.6))
        tail_chars = max(16, char_budget - head_chars)
        return text[:head_chars] + marker + text[-tail_chars:]

    @classmethod
    def clamp_messages_to_window(
        cls,
        messages: List[Dict[str, Any]],
        max_window_tokens: int,
        reserve_tokens: int = 512,
        tokenize_fn: Optional[Callable[[str], int]] = None,
        safety_scale: float = 1.0,
    ) -> List[Dict[str, Any]]:
        """
        Non-mutating hard clamp guaranteeing prompt messages fit within `max_window_tokens - reserve`.
        Pass 1 drops oldest non-essential turn groups (keeping assistant.tool_calls + tool responses paired).
        Pass 2 middle-truncates oversized messages (and downsamples excess media frames) if still over budget.
        """
        if not messages:
            return []
        max_win = max(256, int(max_window_tokens or 4096))
        min_reserve = min(max(64, int(reserve_tokens)), max(64, max_win // 8))
        scale = min(1.0, max(0.1, float(safety_scale or 1.0)))
        hard_budget = max(64, int((max_win - min_reserve) * scale))

        def _total_toks(seq: List[Dict[str, Any]]) -> int:
            return 64 + sum(cls._estimate_message_tokens(m, tokenize_fn) for m in seq)

        if _total_toks(messages) <= hard_budget:
            return messages

        working = [dict(m) for m in messages]
        has_sys = (working[0].get("role") == "system")
        sys_msg = working[0] if has_sys else None
        body = working[1:] if has_sys else working

        # Group body into atomic turns so assistant.tool_calls + consecutive role=="tool" never split
        groups: List[List[Dict[str, Any]]] = []
        i = 0
        while i < len(body):
            m = body[i]
            grp = [m]
            if m.get("role") == "assistant" and m.get("tool_calls"):
                j = i + 1
                while j < len(body) and body[j].get("role") == "tool":
                    grp.append(body[j])
                    j += 1
                i = j
            elif m.get("role") == "tool" and groups:
                groups[-1].append(m)
                i += 1
                continue
            else:
                i += 1
            groups.append(grp)

        # Pass 1: Drop oldest turn groups using precomputed group token counts + running sum
        group_toks = [sum(cls._estimate_message_tokens(m, tokenize_fn) for m in g) for g in groups]
        sys_toks = cls._estimate_message_tokens(sys_msg, tokenize_fn) if sys_msg is not None else 0
        running_total = 64 + sys_toks + sum(group_toks)
        start_idx = 0
        while start_idx < len(groups) - 1 and running_total > hard_budget:
            running_total -= group_toks[start_idx]
            start_idx += 1
        if start_idx > 0:
            groups = groups[start_idx:]

        kept = ([sys_msg] if sys_msg is not None else []) + [m for g in groups for m in g]
        if running_total <= hard_budget:
            return kept

        # Pass 2: Downsample multimodal parts & middle-truncate oversized messages
        avail_for_msgs = max(32, hard_budget - 64 - (16 * len(kept)))
        if sys_msg is not None and len(kept) > 1:
            sys_tok = cls._estimate_message_tokens(kept[0], tokenize_fn) - 16
            sys_cap = min(sys_tok, max(64, int(avail_for_msgs * 0.35)))
            if sys_tok > sys_cap and isinstance(kept[0].get("content"), str):
                kept[0]["content"] = cls._middle_truncate_text(kept[0]["content"], sys_cap, max_win, tokenize_fn)
            sys_used = cls._estimate_message_tokens(kept[0], tokenize_fn) - 16
            rem_budget = max(32, avail_for_msgs - sys_used)
            targets = kept[1:]
        else:
            rem_budget = avail_for_msgs
            targets = kept

        per_msg_budget = max(32, rem_budget // max(1, len(targets)))
        for m in targets:
            cnt = m.get("content")
            if isinstance(cnt, list):
                media_parts = [p for p in cnt if isinstance(p, dict) and p.get("type") in ("image_url", "input_audio")]
                text_parts = [p for p in cnt if not (isinstance(p, dict) and p.get("type") in ("image_url", "input_audio"))]
                media_cap = max(0, (per_msg_budget // 2) // 576)
                if len(media_parts) > media_cap and media_cap >= 1:
                    step = len(media_parts) / media_cap
                    media_parts = [media_parts[min(len(media_parts) - 1, int(k * step))] for k in range(media_cap)]
                elif media_cap == 0:
                    media_parts = []
                text_budget = max(32, per_msg_budget - (len(media_parts) * 576))
                new_list = list(media_parts)
                for p in text_parts:
                    if isinstance(p, dict) and p.get("type") == "text":
                        p_copy = dict(p)
                        p_copy["text"] = cls._middle_truncate_text(
                            str(p_copy.get("text", "")), text_budget // max(1, len(text_parts)), max_win, tokenize_fn
                        )
                        new_list.append(p_copy)
                    else:
                        new_list.append(p)
                m["content"] = new_list
            elif isinstance(cnt, str):
                m["content"] = cls._middle_truncate_text(cnt, per_msg_budget, max_win, tokenize_fn)

            if m.get("reasoning_content") and cls._estimate_message_tokens(m, tokenize_fn) > per_msg_budget + 16:
                m["reasoning_content"] = cls._middle_truncate_text(
                    str(m["reasoning_content"]), max(16, per_msg_budget // 4), max_win, tokenize_fn
                )

        return kept

    @classmethod
    def clamp_string_to_window(
        cls,
        prompt_str: str,
        max_window_tokens: int,
        reserve_tokens: int = 512,
        tokenize_fn: Optional[Callable[[str], int]] = None,
        safety_scale: float = 1.0,
    ) -> str:
        """Hard-clamps a raw string prompt to fit within `max_window_tokens - reserve`."""
        if not prompt_str:
            return ""
        max_win = max(256, int(max_window_tokens or 4096))
        min_reserve = min(max(64, int(reserve_tokens)), max(64, max_win // 8))
        scale = min(1.0, max(0.1, float(safety_scale or 1.0)))
        hard_budget = max(64, int((max_win - min_reserve) * scale))
        return cls._middle_truncate_text(prompt_str, hard_budget, max_win, tokenize_fn)


class TurboVecIndex:
    _LVL7_FILE_RE = None
    """
    Vault-aware multi-root archive index across History/, active Users/<profile>/,
    and optional extended_archive_dir (.history.jsonz, .history.encz, semantic_vault.db).
    """

    def __init__(
        self,
        history_dir: str,
        mode: str = "on",
        user_dir: Optional[str] = None,
        extended_archive_dir: Optional[str] = None,
        vault_manager: Any = None,
    ):
        import threading
        self.history_dir = os.path.abspath(history_dir) if history_dir else ""
        self.user_dir = os.path.abspath(user_dir) if user_dir else ""
        self.extended_archive_dir = os.path.abspath(extended_archive_dir) if extended_archive_dir else ""
        self.vault_manager = vault_manager
        self.mode = mode.lower() if isinstance(mode, str) else "on"
        self._ingested_files = set()
        self.metadata = []
        self.lock = threading.RLock()
        self.collection = None
        self.embedder = None

        if self.vault_manager is not None and hasattr(self.vault_manager, "register_lock_callback"):
            self.vault_manager.register_lock_callback(self.clear)

        if self.mode == "off":
            print("[TURBOVEC] Mode: OFF (indexing and search disabled).")
            return

        if self.mode == "fallback":
            print("[TURBOVEC] Mode: FALLBACK (keyword index active, heavy vector embeddings bypassed).")
            return

        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

        self._init_collection()

        try:
            from sentence_transformers import SentenceTransformer
            self.embedder = SentenceTransformer('all-MiniLM-L6-v2', device='cpu')
            print("[TURBOVEC] Mode: ON (quantized vector index & MiniLM ready on CPU).")
        except Exception as e:
            print(f"[TURBOVEC] Failed to initialize SentenceTransformer: {e}")
            print("[TURBOVEC] Gracefully falling back to keyword indexing.")
            self.mode = "fallback"

    def _init_collection(self):
        if self.mode != "on":
            self.collection = None
            return
        try:
            import turbovec
            self.collection = turbovec.TurboQuantIndex(384)
        except Exception as e:
            print(f"[TURBOVEC] Failed to initialize TurboQuantIndex: {e}")
            self.collection = None

    def clear(self):
        """Purges all decrypted chunks, metadata, and vectors from RAM."""
        with self.lock:
            self._ingested_files.clear()
            self.metadata.clear()
            self.collection = None
            if self.mode == "on":
                self._init_collection()

    def set_roots(
        self,
        history_dir: Optional[str] = None,
        user_dir: Optional[str] = None,
        extended_archive_dir: Optional[str] = None,
        vault_manager: Any = None,
    ):
        """Updates archive roots and clears cached chunks so stale/cross-profile data cannot linger."""
        with self.lock:
            if history_dir is not None:
                self.history_dir = os.path.abspath(history_dir) if history_dir else ""
            if user_dir is not None:
                self.user_dir = os.path.abspath(user_dir) if user_dir else ""
            if extended_archive_dir is not None:
                self.extended_archive_dir = os.path.abspath(extended_archive_dir) if extended_archive_dir else ""
            if vault_manager is not None:
                self.vault_manager = vault_manager
                if hasattr(self.vault_manager, "register_lock_callback"):
                    self.vault_manager.register_lock_callback(self.clear)
            self.clear()

    def _discover_archive_files(self) -> List[str]:
        roots = []
        seen_roots = set()
        for raw_root in (self.history_dir, self.user_dir, self.extended_archive_dir):
            if not raw_root:
                continue
            abs_r = os.path.abspath(raw_root)
            norm_r = os.path.normcase(abs_r)
            if norm_r not in seen_roots and os.path.isdir(abs_r):
                seen_roots.add(norm_r)
                roots.append(abs_r)

        active_profile = os.path.basename(os.path.normpath(self.user_dir)).lower() if self.user_dir else ""
        excluded_dirs = {
            "backups", "backups_repair", "jsonz to txt", ".tmp",
            "cache", "corpus", "elan", "kv_snapshots", "lean_formalizer", "zim", "models",
        }
        discovered = []
        seen_files = set()
        for scan_root in roots:
            for root_dir, dirs, fnames in os.walk(scan_root):
                base_lower = os.path.basename(root_dir).lower()
                filtered_dirs = []
                for d in dirs:
                    dl = d.lower()
                    if dl in excluded_dirs:
                        continue
                    # Do not leak sibling profiles when scanning extended Users/ roots
                    if base_lower == "users" and active_profile and dl != active_profile:
                        continue
                    filtered_dirs.append(d)
                dirs[:] = filtered_dirs

                for fname in fnames:
                    fl = fname.lower()
                    if ".condensed." in fl:
                        continue
                    if fl.endswith(".history.jsonz") or fl.endswith(".history.encz") or fl == "semantic_vault.db":
                        full_path = os.path.abspath(os.path.join(root_dir, fname))
                        norm_p = os.path.normcase(full_path)
                        if norm_p not in seen_files:
                            seen_files.add(norm_p)
                            discovered.append(full_path)
        return discovered

    def _is_vault_locked(self, vault_manager: Any = None) -> bool:
        vault = vault_manager if vault_manager is not None else getattr(self, "vault_manager", None)
        if vault is None:
            return False
        lock_fn = getattr(vault, "is_locked", None)
        if callable(lock_fn):
            try:
                return bool(lock_fn())
            except Exception:
                return True
        return False

    def _read_semantic_vault_chunks(self, db_path: str, f_model: str = "semantic_vault"):
        import sqlite3
        texts = []
        meta_list = []
        conn = None

        try:
            from System.pqc_crypto import unseal_column as _unseal_col
        except Exception:
            try:
                from pqc_crypto import unseal_column as _unseal_col
            except Exception:
                _unseal_col = None

        def _unseal_val(val: Any, ctx: str) -> str:
            s = str(val or "").strip()
            if not s:
                return ""
            if s.startswith(("pqc_v2:", "pqc_v1:")):
                if _unseal_col is None:
                    return ""
                try:
                    return str(_unseal_col(s, context=ctx) or "").strip()
                except Exception:
                    return ""
            return s

        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "distilled_insights" in tables:
                cols = {r[1] for r in cur.execute("PRAGMA table_info(distilled_insights)").fetchall()}
                insight_col = "insight" if "insight" in cols else ("insight_text" if "insight_text" in cols else "")
                if insight_col:
                    for row in cur.execute(
                        f"SELECT {insight_col}, concept_family FROM distilled_insights ORDER BY timestamp DESC LIMIT 200"
                    ):
                        txt = _unseal_val(row[insight_col], "semantic:insight")
                        if len(txt) > 15:
                            texts.append(txt)
                            meta_list.append({
                                "content": txt,
                                "role": "insight",
                                "file": db_path,
                                "model": f_model,
                                "level": 1,
                                "levels": [1, 2, 3, 4, 5, 6],
                                "persona": str(row["concept_family"] or "").strip().lower(),
                                "encrypted": False,
                            })
            if "interaction_history" in tables:
                for row in cur.execute("SELECT user_input, final_response FROM interaction_history ORDER BY timestamp DESC LIMIT 200"):
                    u = _unseal_val(row["user_input"], "semantic:user_input")
                    a = _unseal_val(row["final_response"], "semantic:final_response")
                    combined = f"{u}\n{a}".strip()
                    if len(combined) > 20:
                        texts.append(combined)
                        meta_list.append({
                            "content": combined,
                            "role": "assistant",
                            "file": db_path,
                            "model": f_model,
                            "level": 1,
                            "levels": [1, 2, 3, 4, 5, 6],
                            "persona": "",
                            "encrypted": False,
                        })
        finally:
            if conn is not None:
                conn.close()
        return texts, meta_list

    @staticmethod
    def _normalize_content(raw_content: Any) -> str:
        if raw_content is None:
            return ""
        if isinstance(raw_content, list):
            return " ".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in raw_content
                if part is not None
            ).strip()
        return str(raw_content)

    def ingest_needed_files(self, active_model_path: Optional[str], active_level: Optional[int], lookup_mode: str, vault_manager: Any = None):
        if self.mode == "off":
            return
        if vault_manager is not None:
            self.vault_manager = vault_manager
            if hasattr(self.vault_manager, "register_lock_callback"):
                self.vault_manager.register_lock_callback(self.clear)

        import re
        import json

        with self.lock:
            vault = vault_manager if vault_manager is not None else getattr(self, "vault_manager", None)
            vault_locked = self._is_vault_locked(vault)
            if vault_locked and any(m.get("encrypted") for m in self.metadata):
                self.clear()

            active_model_name = None
            if active_model_path:
                active_model_name = os.path.splitext(os.path.basename(active_model_path))[0].lower()

            files = self._discover_archive_files()
            files_to_load = []

            for f in files:
                basename = os.path.basename(f)
                blow = basename.lower()
                if blow == "semantic_vault.db":
                    if lookup_mode in ("all", "level", "model", "targeted") and active_level != 7:
                        files_to_load.append((f, "semantic_vault", 1, [1, 2, 3, 4, 5, 6], True))
                    continue

                match = re.search(r"^(.*)_lvls?([0-9_]+)\.history\.(?:jsonz|encz)$", basename, re.IGNORECASE)
                if match:
                    f_model = match.group(1).lower()
                    raw_lvls = match.group(2).split("_")
                    f_levels = [int(x) for x in raw_lvls if x.isdigit()]
                    f_level = f_levels[-1] if f_levels else None
                else:
                    if lookup_mode != "all":
                        continue
                    f_model = os.path.splitext(os.path.splitext(basename)[0])[0].lower()
                    f_levels = [1]
                    f_level = 1

                should_load = False
                is_lvl7_file = (7 in f_levels) or ("cecilia" in blow)
                if is_lvl7_file and active_level != 7:
                    should_load = False
                elif lookup_mode == "targeted":
                    if active_model_name and f_model == active_model_name and active_level is not None and active_level in f_levels:
                        should_load = True
                elif lookup_mode == "model":
                    if active_model_name and f_model == active_model_name:
                        should_load = True
                elif lookup_mode == "level":
                    if active_level is not None and active_level in f_levels:
                        should_load = True
                elif lookup_mode == "all":
                    should_load = True

                if should_load:
                    files_to_load.append((f, f_model, f_level, f_levels, False))

            newly_ingested = 0
            for f, f_model, f_level, f_levels, is_vault_db in files_to_load:
                norm_f = os.path.normcase(os.path.abspath(f))
                if norm_f in self._ingested_files:
                    continue
                try:
                    texts = []
                    temp_metadata = []
                    if is_vault_db:
                        if vault_locked:
                            # Refuse semantic_vault ingestion inside user/encrypted trees when locked
                            u_abs = os.path.normcase(self.user_dir) if self.user_dir else ""
                            if u_abs and norm_f.startswith(u_abs):
                                continue
                        texts, temp_metadata = self._read_semantic_vault_chunks(f, f_model=f_model)
                    else:
                        is_enc = f.lower().endswith(".encz")
                        if is_enc:
                            if vault is None or vault_locked:
                                # Strict security gate: refuse ingestion on encrypted archives when locked
                                continue
                            try:
                                history = vault.read_history_messages(f)
                            except Exception:
                                continue
                        else:
                            with open(f, 'rb') as fp:
                                history = json.loads(safe_zlib_decompress(fp.read()).decode('utf-8'))

                        for msg in history:
                            m_lvl = msg.get("level") if msg.get("level") is not None else f_level
                            m_persona = str(msg.get("persona", "")).strip().lower()
                            if active_level != 7 and (m_lvl == 7 or 7 in f_levels or m_persona == "cecilia"):
                                continue
                            content = self._normalize_content(msg.get("content"))
                            if len(content) > 20:
                                texts.append(content)
                                temp_metadata.append({
                                    "content": content,
                                    "role": msg.get("role"),
                                    "file": f,
                                    "model": f_model,
                                    "level": m_lvl,
                                    "levels": f_levels,
                                    "persona": m_persona,
                                    "encrypted": is_enc,
                                })

                    if texts and self.mode == "on" and self.embedder is not None and self.collection is not None:
                        vecs = self.embedder.encode(texts, convert_to_numpy=True)
                        self.collection.add(vecs.astype(np.float32))
                        self.metadata.extend(temp_metadata)
                        newly_ingested += len(texts)
                    elif texts:
                        self.metadata.extend(temp_metadata)
                        newly_ingested += len(texts)

                    self._ingested_files.add(norm_f)
                except Exception as e:
                    err_str = str(e).lower()
                    if any(k in err_str for k in ["permission", "locked", "decrypt", "tag", "key", "encrypted", "file is not a database"]):
                        continue
                    self._ingested_files.add(norm_f)
                    print(f"[TURBOVEC] Failed to parse archive {f}: {e}")

            if newly_ingested > 0:
                print(f"[TURBOVEC] Ingested {newly_ingested} new chunks. Total indexed: {len(self.metadata)}")

    def search(self, query: str, top_k: int = 3, active_model_path: Optional[str] = None, active_level: Optional[int] = None, lookup_mode: str = "targeted", vault_manager: Any = None):
        if self.mode == "off":
            return []

        import re
        with self.lock:
            vault = vault_manager if vault_manager is not None else getattr(self, "vault_manager", None)
            if self._is_vault_locked(vault) and any(m.get("encrypted") for m in self.metadata):
                self.clear()

            self.ingest_needed_files(active_model_path, active_level, lookup_mode, vault_manager=vault_manager)

            if not self.metadata:
                return []

            vault_locked = self._is_vault_locked(vault)
            active_model_name = None
            if active_model_path:
                active_model_name = os.path.splitext(os.path.basename(active_model_path))[0].lower()

            mask = np.zeros(len(self.metadata), dtype=bool)
            for i, meta in enumerate(self.metadata):
                if vault_locked and (meta.get("encrypted") or str(meta.get("file", "")).lower().endswith(".encz")):
                    mask[i] = False
                    continue

                meta_file = os.path.basename(str(meta.get("file", ""))).lower()
                meta_lvls = meta.get("levels") or []
                meta_lvl7 = meta.get("is_lvl7")
                if meta_lvl7 is None:
                    if TurboVecIndex._LVL7_FILE_RE is None:
                        TurboVecIndex._LVL7_FILE_RE = re.compile(r"_lvls?(?:[0-9_]*_)?7(?:_[0-9_]+)?\.history\.")
                    meta_lvl7 = (
                        meta.get("level") == 7
                        or (7 in meta_lvls)
                        or str(meta.get("persona", "")).strip().lower() == "cecilia"
                        or "cecilia" in meta_file
                        or bool(TurboVecIndex._LVL7_FILE_RE.search(meta_file))
                    )
                    meta["is_lvl7"] = meta_lvl7
                if meta_lvl7 and active_level != 7:
                    mask[i] = False
                    continue

                if meta_file == "semantic_vault.db":
                    mask[i] = (lookup_mode == "all") or (active_level in meta_lvls)
                    continue

                match = False
                if lookup_mode == "targeted":
                    if active_model_name and meta["model"] == active_model_name and active_level is not None and meta["level"] == active_level:
                        match = True
                elif lookup_mode == "model":
                    if active_model_name and meta["model"] == active_model_name:
                        match = True
                elif lookup_mode == "level":
                    if active_level is not None and meta["level"] == active_level:
                        match = True
                elif lookup_mode == "all":
                    match = True

                mask[i] = match

            if not np.any(mask):
                return []

            if self.mode == "on" and self.embedder is not None and self.collection is not None:
                try:
                    query_vec = self.embedder.encode([query], convert_to_numpy=True).astype(np.float32)
                    distances, indices = self.collection.search(query_vec, k=top_k, mask=mask)
                    results = []
                    if len(indices) > 0:
                        for idx in indices[0]:
                            if 0 <= idx < len(self.metadata) and mask[idx]:
                                results.append(self._normalize_content(self.metadata[idx].get("content")))
                    return results
                except Exception as e:
                    print(f"[TURBOVEC] Vector search failed ({e}), falling back to keyword search.")

            query_terms = [t for t in query.lower().split() if len(t) > 3]
            if not query_terms:
                query_terms = [t for t in query.lower().split() if t]
            scored_res = []
            for i, meta in enumerate(self.metadata):
                if mask[i]:
                    content_text = self._normalize_content(meta.get("content"))
                    c_lower = content_text.lower()
                    score = sum(c_lower.count(t) for t in query_terms)
                    if score > 0:
                        scored_res.append((score, content_text))

            scored_res.sort(key=lambda x: x[0], reverse=True)
            return [text for _, text in scored_res[:top_k]]

    def search_snippets(self, query: str, top_k: int = 3, max_chars: int = 240, active_model_path: Optional[str] = None, active_level: Optional[int] = None, lookup_mode: str = "targeted", vault_manager: Any = None) -> List[Dict[str, Any]]:
        """
        Performs targeted keyword/vector history lookup and returns concise matched excerpts
        (never dumping entire history files) for Thought Log backend observability.
        """
        if self.mode == "off" or not query or not query.strip():
            return []
        if vault_manager is not None:
            self.vault_manager = vault_manager
        raw_hits = self.search(query, top_k=top_k, active_model_path=active_model_path, active_level=active_level, lookup_mode=lookup_mode, vault_manager=vault_manager)
        if not raw_hits:
            return []
        import re
        terms = [t.lower() for t in re.findall(r'\w{3,}', query)]
        snippets = []
        for text in raw_hits:
            clean = " ".join(str(text).split())
            best_pos = 0
            for t in terms:
                idx = clean.lower().find(t)
                if idx != -1:
                    best_pos = max(0, idx - 60)
                    break
            excerpt = clean[best_pos : best_pos + max_chars]
            if best_pos > 0:
                excerpt = "..." + excerpt
            if best_pos + max_chars < len(clean):
                excerpt = excerpt + "..."
            matched_kw = [t for t in terms if t in clean.lower()][:5]
            snippets.append({
                "keywords": matched_kw,
                "excerpt": excerpt[:max_chars + 6],
                "char_len": len(excerpt)
            })
        return snippets
