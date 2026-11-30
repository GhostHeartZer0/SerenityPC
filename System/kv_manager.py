from typing import List, Dict, Any, Optional, Callable
from System.tri_attention_core import TriAttentionScorer
import logging
import numpy as np
import os

class KVManager:
    """
    Manages the context window by pruning messages when they exceed
    the maximum context threshold or computing dynamic auto-scaling targets.
    """
    CTX_LADDER = (2048, 4096, 6144, 8192, 12288, 16384, 24576, 32768, 40860, 49152, 57344, 65536, 81920, 98304, 114688, 131072, 163840, 196608, 229376, 262144)

    def __init__(self, max_context_tokens: int = 262144, prune_ratio: float = 0.5, tokenize_fn: Optional[Callable[[str], int]] = None): #TODO: make this dymanic, tied to chosen setting.
        # Default target of 262144 (256k) for massive context windows, dynamically updated on model load
        self.max_context_tokens = max_context_tokens
        self.prune_ratio = prune_ratio
        self.tokenize_fn = tokenize_fn if callable(tokenize_fn) else None
        self.scorer = TriAttentionScorer(budget_ratio=prune_ratio)
        self.logger = logging.getLogger("KVManager")

    def set_max_context(self, max_context_tokens: int):
        """Dynamically update maximum context capacity matching active model tier."""
        self.max_context_tokens = max_context_tokens

    def set_tokenizer(self, tokenize_fn: Optional[Callable[[str], int]]):
        """Attach or clear a live model tokenizer callback for exact token counting."""
        self.tokenize_fn = tokenize_fn if callable(tokenize_fn) else None

    @classmethod
    def compute_scaled_context(cls, current_ctx: int, required_tokens: int, mode: str = "step_up", max_cap: int = 262144) -> int:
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

    def enforce_kv_budget(self, messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        Evaluates the message list. If it exceeds the maximum context threshold,
        it prunes the sequence down to `prune_ratio` * max_context via Tri-Attention.
        """
        current_tokens = self._get_messages_token_count(messages)
        
        # If we have headroom, we don't prune. We use a 90% threshold for triggering
        trigger_threshold = int(self.max_context_tokens * 0.9)
        
        if current_tokens < trigger_threshold:
            return messages
            
        self.logger.info(f"[TriAttention] KV Cache overflow detected ({current_tokens} > {trigger_threshold}). Pruning...")
        
        # Calculate how many messages we can afford based on average tokens per message
        # Let's target the exact budget fraction of the total token count
        target_tokens = int(self.max_context_tokens * self.prune_ratio)
        
        # Score the messages
        scores = self.scorer.score_messages(messages)
        
        # Sort indices by score descending, keep adding until budget is full
        sorted_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        
        kept_indices = []
        tokens_accumulated = 0
        
        # Always keep System and the last User message if possible
        for idx in sorted_indices:
            msg_tokens = self._estimate_tokens(messages[idx].get("content", ""))
            
            # System and last request are mandatory
            is_mandatory = (messages[idx].get("role") == "system" or idx == len(messages) - 1)
            
            if tokens_accumulated + msg_tokens <= target_tokens or is_mandatory:
                kept_indices.append(idx)
                tokens_accumulated += msg_tokens
                
        # Chronologically sort the allowed indices
        kept_indices = sorted(list(set(kept_indices)))
        
        pruned_messages = [messages[i] for i in kept_indices]
        new_tokens = self._get_messages_token_count(pruned_messages)
        
        self.logger.info(f"[TriAttention] KV Pruning Complete. Kept {len(kept_indices)}/{len(messages)} turns. Tokens: {current_tokens} -> {new_tokens}")
        
        return pruned_messages

    def enforce_string_kv_budget(self, text: str) -> str:
        """Prunes a single massive string (like deep cook draft history) via Tri-Attention."""
        current_tokens = self._estimate_tokens(text)
        trigger_threshold = int(self.max_context_tokens * 0.9)
        if current_tokens < trigger_threshold:
            return text
        chunks = [c.strip() for c in text.split("\n\n") if c.strip()]
        if len(chunks) < 3:
            return text
        target_tokens = int(self.max_context_tokens * self.prune_ratio)
        dummy_messages = [{"role": "user", "content": c} for c in chunks]
        scores = self.scorer.score_messages(dummy_messages)
        sorted_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        kept_indices = []
        tokens_accumulated = 0
        for idx in sorted_indices:
            chunk_tokens = self._estimate_tokens(chunks[idx])
            if tokens_accumulated + chunk_tokens <= target_tokens or idx == len(chunks) - 1:
                kept_indices.append(idx)
                tokens_accumulated += chunk_tokens
        kept_indices = sorted(list(set(kept_indices)))
        return "\n\n[...] (Sparsified by TriAttention) [...]\n\n".join([chunks[i] for i in kept_indices])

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

        while len(groups) > 1:
            candidate = ([sys_msg] if sys_msg is not None else []) + [m for g in groups for m in g]
            if _total_toks(candidate) <= hard_budget:
                return candidate
            groups.pop(0)

        kept = ([sys_msg] if sys_msg is not None else []) + [m for g in groups for m in g]
        if _total_toks(kept) <= hard_budget:
            return kept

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
        
    def enforce_string_kv_budget(self, text: str) -> str:
        """
        Prunes a single massive string (like deep cook draft history) using chunking.
        """
        current_tokens = self._estimate_tokens(text)
        trigger_threshold = int(self.max_context_tokens * 0.9)
        
        if current_tokens < trigger_threshold:
            return text
            
        self.logger.info(f"[TriAttention] String overflow detected ({current_tokens} > {trigger_threshold}). Chunk Pruning...")
        
        # Chunk text loosely by paragraphs
        chunks = [c.strip() for c in text.split("\n\n") if c.strip()]
        if len(chunks) < 3: return text # Too few chunks to safely prune
        
        target_tokens = int(self.max_context_tokens * self.prune_ratio)
        dummy_messages = [{"role": "user", "content": c} for c in chunks]
        
        scores = self.scorer.score_messages(dummy_messages)
        sorted_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        
        kept_indices = []
        tokens_accumulated = 0
        
        for idx in sorted_indices:
            chunk_tokens = self._estimate_tokens(chunks[idx])
            # Keep the very final chunk (most recent reasoning) always
            if tokens_accumulated + chunk_tokens <= target_tokens or idx == len(chunks) - 1:
                kept_indices.append(idx)
                tokens_accumulated += chunk_tokens
                
        kept_indices = sorted(list(set(kept_indices)))
        pruned_text = "\n\n[...] (Sparsified by TriAttention) [...]\n\n".join([chunks[i] for i in kept_indices])
        return pruned_text


class TurboVecIndex:
    def __init__(self, history_dir, mode: str = "on"):
        import os
        import threading
        self.history_dir = history_dir
        self.mode = mode.lower() if isinstance(mode, str) else "on"
        self._ingested_files = set()
        self.metadata = []
        self.lock = threading.RLock()
        self.collection = None
        self.embedder = None

        if self.mode == "off":
            print("[TURBOVEC] Mode: OFF (indexing and search disabled).")
            return

        if self.mode == "fallback":
            print("[TURBOVEC] Mode: FALLBACK (keyword index active, heavy vector embeddings bypassed).")
            return

        # Mode == "on": Set quiet environment to eliminate HF Hub warnings & progress bar spam
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

        try:
            import turbovec
            self.collection = turbovec.TurboQuantIndex(384)
        except Exception as e:
            print(f"[TURBOVEC] Failed to initialize TurboQuantIndex: {e}")

        try:
            from sentence_transformers import SentenceTransformer
            self.embedder = SentenceTransformer('all-MiniLM-L6-v2', device='cpu')
            print("[TURBOVEC] Mode: ON (quantized vector index & MiniLM ready on CPU).")
        except Exception as e:
            print(f"[TURBOVEC] Failed to initialize SentenceTransformer: {e}")
            print("[TURBOVEC] Gracefully falling back to keyword indexing.")
            self.mode = "fallback"

    def ingest_needed_files(self, active_model_path: Optional[str], active_level: Optional[int], lookup_mode: str):
        if self.mode == "off":
            return

        import glob
        import os
        import re
        import json
        import zlib

        with self.lock:
            active_model_name = None
            if active_model_path:
                active_model_name = os.path.splitext(os.path.basename(active_model_path))[0].lower()

            files = [os.path.join(self.history_dir, fname) for fname in os.listdir(self.history_dir) if fname.endswith(".history.jsonz") or fname.endswith(".history.encz")] if os.path.exists(self.history_dir) else []
            files_to_load = []

            for f in files:
                basename = os.path.basename(f)
                match = re.search(r"^(.*)_lvls?([0-9_]+)\.history\.(?:jsonz|encz)$", basename)
                if not match:
                    continue
                
                f_model = match.group(1).lower()
                raw_lvls = match.group(2).split("_")
                f_levels = [int(x) for x in raw_lvls if x.isdigit()]
                f_level = f_levels[-1] if f_levels else None

                should_load = False
                if lookup_mode == "targeted":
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
                    files_to_load.append((f, f_model, f_level))

            newly_ingested = 0
            for f, f_model, f_level in files_to_load:
                if f in self._ingested_files:
                    continue
                try:
                    if f.endswith(".encz") and getattr(self, "vault_manager", None) is not None:
                        history = self.vault_manager.read_history_messages(f)
                    else:
                        with open(f, 'rb') as fp:
                            history = json.loads(zlib.decompress(fp.read()).decode('utf-8'))
                    
                    texts = []
                    temp_metadata = []
                    for msg in history:
                        content = msg.get("content", "")
                        if len(content) > 20:
                            texts.append(content)
                            temp_metadata.append({
                                "content": content,
                                "role": msg.get("role"),
                                "file": f,
                                "model": f_model,
                                "level": f_level
                            })
                    
                    if texts and self.mode == "on" and self.embedder is not None and self.collection is not None:
                        vecs = self.embedder.encode(texts, convert_to_numpy=True)
                        self.collection.add(vecs.astype(np.float32))
                        self.metadata.extend(temp_metadata)
                        newly_ingested += len(texts)
                    elif texts:
                        self.metadata.extend(temp_metadata)
                        newly_ingested += len(texts)

                    self._ingested_files.add(f)
                except Exception as e:
                    print(f"[TURBOVEC] Failed to parse history {f}: {e}")

            if newly_ingested > 0:
                print(f"[TURBOVEC] Ingested {newly_ingested} new chunks. Total indexed: {len(self.metadata)}")

    def search(self, query: str, top_k: int = 3, active_model_path: Optional[str] = None, active_level: Optional[int] = None, lookup_mode: str = "targeted"):
        if self.mode == "off":
            return []

        import numpy as np
        
        with self.lock:
            self.ingest_needed_files(active_model_path, active_level, lookup_mode)
            
            if not self.metadata:
                return []

            active_model_name = None
            if active_model_path:
                active_model_name = os.path.splitext(os.path.basename(active_model_path))[0].lower()

            mask = np.zeros(len(self.metadata), dtype=bool)
            for i, meta in enumerate(self.metadata):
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

            # Vector similarity search if mode is ON
            if self.mode == "on" and self.embedder is not None and self.collection is not None:
                try:
                    query_vec = self.embedder.encode([query], convert_to_numpy=True).astype(np.float32)
                    distances, indices = self.collection.search(query_vec, k=top_k, mask=mask)
                    
                    results = []
                    if len(indices) > 0:
                        for idx in indices[0]:
                            if 0 <= idx < len(self.metadata):
                                results.append(self.metadata[idx]["content"])
                    return results
                except Exception as e:
                    print(f"[TURBOVEC] Vector search failed ({e}), falling back to keyword search.")

            # Fallback keyword search
            query_terms = [t for t in query.lower().split() if len(t) > 3]
            scored_res = []
            for i, meta in enumerate(self.metadata):
                if mask[i]:
                    c_lower = meta["content"].lower()
                    score = sum(c_lower.count(t) for t in query_terms)
                    if score > 0:
                        scored_res.append((score, meta["content"]))
            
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
        raw_hits = self.search(query, top_k=top_k, active_model_path=active_model_path, active_level=active_level, lookup_mode=lookup_mode)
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
                "excerpt": excerpt,
                "char_len": len(excerpt)
            })
        return snippets
