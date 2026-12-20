# System/semantic_vault.py
"""SQLite-backed Semantic Persistence Vault for Cecilia.

Ensures high-level semantic essence, DMN worldview insights, and relational anchors
survive KV-cache clearing, sliding window rotation, and system restarts.
"""

import sqlite3
import json
import time
import uuid
import re
import os
import contextlib
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

try:
    from System.pqc_crypto import load_or_create_os_master_key, seal_column, unseal_column
    PQC_V2_AVAILABLE = True
except ImportError:
    try:
        from pqc_crypto import load_or_create_os_master_key, seal_column, unseal_column
        PQC_V2_AVAILABLE = True
    except ImportError:
        PQC_V2_AVAILABLE = False


class SemanticVault:
    """Manages long-term semantic persistence, interaction logging, and DMN distillation."""

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            base_dir = Path(__file__).resolve().parent.parent
            data_dir = base_dir / "Users" / "Default"
            data_dir.mkdir(parents=True, exist_ok=True)
            db_path = str(data_dir / "semantic_vault.db")

        self.db_path = str(Path(db_path).resolve())
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._master_key: Optional[bytes] = None
        if PQC_V2_AVAILABLE:
            key_path = os.path.join(os.path.dirname(self.db_path), ".serenity_semantic_master.dpapi")
            self._master_key = load_or_create_os_master_key(key_path)
        self._init_schema()

    def _seal(self, value: Optional[str], field_ctx: str) -> Optional[str]:
        if not PQC_V2_AVAILABLE or self._master_key is None:
            return value
        return seal_column(value, self._master_key, field_ctx)

    def _unseal(self, value: Optional[str], field_ctx: str) -> Optional[str]:
        if not PQC_V2_AVAILABLE or self._master_key is None:
            return value
        return unseal_column(value, self._master_key, field_ctx)

    @contextlib.contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_schema(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS interaction_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_input TEXT NOT NULL,
                    thought_stream TEXT,
                    final_response TEXT,
                    affect_state TEXT,
                    timestamp INTEGER NOT NULL,
                    simmered INTEGER DEFAULT 0,
                    importance_weight REAL DEFAULT 1.0,
                    turn_uuid TEXT
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_interaction_simmered ON interaction_history(simmered)")
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_interaction_turn_uuid ON interaction_history(turn_uuid) WHERE turn_uuid IS NOT NULL")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS distilled_insights (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    insight TEXT NOT NULL,
                    emotional_shift TEXT,
                    world_delta TEXT,
                    concept_family TEXT DEFAULT 'general',
                    importance_weight REAL DEFAULT 1.0,
                    dominance_weight REAL DEFAULT 0.5,
                    timestamp INTEGER NOT NULL
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_insights_timestamp ON distilled_insights(timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_insights_concept ON distilled_insights(concept_family)")

            # Backward-compatible DMN trace bucket columns (optional tool-call / reasoning storage).
            # Only populated when dmn_save_tool_traces / dmn_save_reasoning_traces are enabled.
            existing_cols = {row[1] for row in cursor.execute("PRAGMA table_info(interaction_history)").fetchall()}
            if "tool_calls_json" not in existing_cols:
                cursor.execute("ALTER TABLE interaction_history ADD COLUMN tool_calls_json TEXT")
            if "reasoning_trace" not in existing_cols:
                cursor.execute("ALTER TABLE interaction_history ADD COLUMN reasoning_trace TEXT")
            insight_cols = {row[1] for row in cursor.execute("PRAGMA table_info(distilled_insights)").fetchall()}
            if "depth" not in insight_cols:
                cursor.execute("ALTER TABLE distilled_insights ADD COLUMN depth INTEGER DEFAULT 0")
            if "consolidated" not in insight_cols:
                cursor.execute("ALTER TABLE distilled_insights ADD COLUMN consolidated INTEGER DEFAULT 0")
            conn.commit()

    def ingest_interaction(
        self,
        user_input: str,
        thought_stream: str,
        final_response: str,
        affect_state: Optional[Dict[str, float]] = None,
        importance_weight: float = 1.0,
        turn_uuid: Optional[str] = None,
        tool_calls_json: Optional[str] = None,
        reasoning_trace: Optional[str] = None
    ) -> int:
        """Stores a dialogue turn with its private thoughts and emotional state.

        Optional tool_calls_json / reasoning_trace persist into the DMN trace
        bucket columns only when explicitly passed (never by default), so
        default chat-history pollution stays zero.
        """
        if not turn_uuid:
            turn_uuid = str(uuid.uuid4())

        extra_cols: List[str] = []
        extra_vals: List[Any] = []
        if tool_calls_json is not None:
            extra_cols.append("tool_calls_json")
            extra_vals.append(self._seal(str(tool_calls_json), "semantic:tool_calls_json"))
        if reasoning_trace is not None:
            extra_cols.append("reasoning_trace")
            extra_vals.append(self._seal(str(reasoning_trace), "semantic:reasoning_trace"))
        col_sql = (", " + ", ".join(extra_cols)) if extra_cols else ""
        ph_sql = (", " + ", ".join("?" * len(extra_cols))) if extra_cols else ""

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"""
                INSERT OR IGNORE INTO interaction_history (
                    user_input, thought_stream, final_response, affect_state,
                    timestamp, simmered, importance_weight, turn_uuid{col_sql}
                )
                VALUES (?, ?, ?, ?, ?, 0, ?, ?{ph_sql})
            """, (
                self._seal(user_input, "semantic:user_input"),
                self._seal(thought_stream, "semantic:thought_stream"),
                self._seal(final_response, "semantic:final_response"),
                self._seal(json.dumps(affect_state or {}), "semantic:affect_state"),
                int(time.time() * 1000),
                importance_weight,
                turn_uuid,
                *extra_vals
            ))
            conn.commit()
            if cursor.lastrowid:
                return cursor.lastrowid
            cursor.execute("SELECT id FROM interaction_history WHERE turn_uuid = ?", (turn_uuid,))
            row = cursor.fetchone()
            return row["id"] if row else 0

    SLOP_PATTERNS = (
        "[pc core offline]",
        "[error",
        "traceback (most recent",
        "apologize",
        "as an ai",
        "i cannot fulfill",
    )

    def _store_insight_with_cursor(
        self,
        cursor: sqlite3.Cursor,
        insight: str,
        emotional_shift: Optional[Dict[str, Any]] = None,
        world_delta: Optional[Dict[str, Any]] = None,
        concept_family: str = "general",
        importance_weight: float = 1.0,
        dominance_weight: float = 0.8
    ) -> int:
        """Persists a distilled DMN essence node using an existing cursor."""
        clean_insight = str(insight or "").strip()
        if len(clean_insight) < 10:
            return -1
        low_insight = clean_insight.lower()
        if any(pat in low_insight for pat in self.SLOP_PATTERNS):
            return -1
        last_row = cursor.execute(
            "SELECT insight FROM distilled_insights ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if last_row:
            prev_txt = self._unseal(str(last_row[0] or ""), "semantic:insight") or ""
            if prev_txt.strip().lower() == low_insight:
                return -1
        cursor.execute("""
            INSERT INTO distilled_insights (
                insight, emotional_shift, world_delta, concept_family,
                importance_weight, dominance_weight, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            self._seal(clean_insight, "semantic:insight"),
            self._seal(json.dumps(emotional_shift or {}), "semantic:emotional_shift"),
            self._seal(json.dumps(world_delta or {}), "semantic:world_delta"),
            concept_family,
            float(importance_weight),
            float(dominance_weight),
            int(time.time() * 1000)
        ))
        return cursor.lastrowid

    def store_insight(
        self,
        insight: str,
        emotional_shift: Optional[Dict[str, Any]] = None,
        world_delta: Optional[Dict[str, Any]] = None,
        concept_family: str = "general",
        importance_weight: float = 1.0,
        dominance_weight: float = 0.8
    ) -> int:
        """Persists a distilled DMN essence node into the long-term vault."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            row_id = self._store_insight_with_cursor(
                cursor,
                insight=insight,
                emotional_shift=emotional_shift,
                world_delta=world_delta,
                concept_family=concept_family,
                importance_weight=importance_weight,
                dominance_weight=dominance_weight,
            )
            if row_id != -1:
                conn.commit()
            return row_id

    def get_recent_grounding(self, limit: int = 6) -> List[Dict[str, Any]]:
        """Retrieves most recent distilled worldview anchors for cognitive grounding."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, insight, emotional_shift, world_delta, concept_family,
                       importance_weight, dominance_weight, timestamp
                FROM distilled_insights
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            rows = cursor.fetchall()

            grounding = []
            for row in rows:
                ins = self._unseal(row["insight"], "semantic:insight") or ""
                emo = self._unseal(row["emotional_shift"], "semantic:emotional_shift") or "{}"
                wld = self._unseal(row["world_delta"], "semantic:world_delta") or "{}"
                grounding.append({
                    "id": row["id"],
                    "insight": ins,
                    "emotional_shift": json.loads(emo),
                    "world_delta": json.loads(wld),
                    "concept_family": row["concept_family"] or "general",
                    "importance_weight": float(row["importance_weight"] or 1.0),
                    "dominance_weight": float(row["dominance_weight"] or 0.5),
                    "timestamp": row["timestamp"]
                })
            return grounding

    def get_grounding_for_prompt(self, user_input: str, limit: int = 6) -> List[Dict[str, Any]]:
        """Retrieves semantically relevant insights matching prompt keywords or falls back to recency."""
        raw_tokens = [
            t.lower().strip() for t in re.split(r"[\s,;.!?'\"()\[\]{}]+", user_input)
            if len(t.strip()) >= 3 and t.lower().strip() not in {
                "the", "and", "for", "with", "this", "that", "you", "are", "have", "from",
                "what", "when", "where", "how", "why", "will", "your", "about"
            }
        ]
        tokens = list(dict.fromkeys(raw_tokens))[:10]

        matched = []
        if tokens:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                try:
                    cursor.execute("""
                        SELECT id, insight, emotional_shift, world_delta, concept_family,
                               importance_weight, dominance_weight, timestamp
                        FROM distilled_insights
                        ORDER BY importance_weight DESC, timestamp DESC
                        LIMIT 200
                    """)
                    for row in cursor.fetchall():
                        ins = self._unseal(row["insight"], "semantic:insight") or ""
                        cf = row["concept_family"] or "general"
                        hay = f"{ins} {cf}".lower()
                        if any(t in hay for t in tokens):
                            emo = self._unseal(row["emotional_shift"], "semantic:emotional_shift") or "{}"
                            wld = self._unseal(row["world_delta"], "semantic:world_delta") or "{}"
                            matched.append({
                                "id": row["id"],
                                "insight": ins,
                                "emotional_shift": json.loads(emo),
                                "world_delta": json.loads(wld),
                                "concept_family": cf,
                                "importance_weight": float(row["importance_weight"] or 1.0),
                                "dominance_weight": float(row["dominance_weight"] or 0.5),
                                "timestamp": row["timestamp"]
                            })
                            if len(matched) >= limit:
                                break
                except Exception:
                    pass

        # Fill remaining slots with recent grounding
        if len(matched) < limit:
            recent = self.get_recent_grounding(limit=limit)
            seen_ids = {m["id"] for m in matched}
            for r in recent:
                if r["id"] not in seen_ids:
                    matched.append(r)
                    if len(matched) >= limit:
                        break
        return matched

    def get_recent_interactions(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, user_input, thought_stream, final_response, affect_state,
                       timestamp, simmered, importance_weight, turn_uuid
                FROM interaction_history
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            out = []
            for r in cursor.fetchall():
                d = dict(r)
                d["user_input"] = self._unseal(d.get("user_input"), "semantic:user_input") or ""
                d["thought_stream"] = self._unseal(d.get("thought_stream"), "semantic:thought_stream") or ""
                d["final_response"] = self._unseal(d.get("final_response"), "semantic:final_response") or ""
                d["affect_state"] = self._unseal(d.get("affect_state"), "semantic:affect_state") or "{}"
                out.append(d)
            return out

    def trim_fluff(self, text: str, endpoint: Optional[str] = None) -> str:
        """Trims conversational filler before archive/simmer ingestion while preserving facts/code."""
        if not text:
            return ""
        try:
            from System.fluff_trimmer import trim_fluff as _trim
            return _trim(text, endpoint=endpoint)
        except Exception:
            try:
                from fluff_trimmer import trim_fluff as _trim
                return _trim(text, endpoint=endpoint)
            except Exception:
                return text

    def simmer(
        self,
        model_distill_func: Optional[Any] = None,
        max_passes: int = 2,
        consolidate_insights: bool = True,
    ) -> int:
        """
        DMN Simmer Cycle: distills unsimmered interactions into persistent insights,
        then recursively consolidates unconsolidated insights into higher-order abstractions.
        Uses model_distill_func if provided, otherwise runs heuristic essence distillation.
        """
        try:
            from System.history_oversight import BackupGuard
        except ImportError:
            from history_oversight import BackupGuard

        distilled_count = 0
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    SELECT id, user_input, thought_stream, final_response, affect_state,
                           tool_calls_json, reasoning_trace
                    FROM interaction_history
                    WHERE simmered = 0
                    ORDER BY timestamp ASC
                    LIMIT 8
                """)
                unsimmered = cursor.fetchall()
            except sqlite3.OperationalError:
                cursor.execute("""
                    SELECT id, user_input, thought_stream, final_response, affect_state
                    FROM interaction_history
                    WHERE simmered = 0
                    ORDER BY timestamp ASC
                    LIMIT 8
                """)
                unsimmered = cursor.fetchall()

            _accepts_trace_kwargs = False
            if model_distill_func is not None:
                try:
                    import inspect as _inspect
                    _params = _inspect.signature(model_distill_func).parameters
                    _accepts_trace_kwargs = (
                        "tool_calls_json" in _params
                        or any(p.kind == _inspect.Parameter.VAR_KEYWORD for p in _params.values())
                    )
                except (TypeError, ValueError):
                    _accepts_trace_kwargs = False

            if unsimmered:
                ok_bak, _bak_info = BackupGuard().backup_sqlite(self.db_path)
                if not ok_bak:
                    return 0
                for row in unsimmered:
                    u_raw = self._unseal(row["user_input"], "semantic:user_input") or ""
                    r_raw = self._unseal(row["final_response"], "semantic:final_response") or ""
                    t_raw = self._unseal(row["thought_stream"], "semantic:thought_stream") or ""
                    u_in = self.trim_fluff(u_raw.strip())
                    resp = self.trim_fluff(r_raw.strip())
                    t_stream = t_raw

                    row_keys = set(row.keys()) if hasattr(row, "keys") else set()
                    tc_bucket = self._unseal(row["tool_calls_json"], "semantic:tool_calls_json") if "tool_calls_json" in row_keys else None
                    r_trace = self._unseal(row["reasoning_trace"], "semantic:reasoning_trace") if "reasoning_trace" in row_keys else None

                    _distill_ok = True
                    if model_distill_func:
                        try:
                            if (tc_bucket or r_trace) and _accepts_trace_kwargs:
                                insight_txt = model_distill_func(
                                    u_in, resp, t_stream,
                                    tool_calls_json=tc_bucket, reasoning_trace=r_trace
                                )
                            else:
                                insight_txt = model_distill_func(u_in, resp, t_stream)
                            if insight_txt:
                                family, dom = self.suggest_concept_family(insight_txt)
                                if self._store_insight_with_cursor(
                                    cursor,
                                    insight=insight_txt,
                                    concept_family=family,
                                    dominance_weight=max(0.8, dom),
                                ) != -1:
                                    distilled_count += 1
                        except Exception:
                            _distill_ok = False
                    else:
                        extra_t = t_stream
                        if r_trace:
                            extra_t = f"{extra_t}\n{str(r_trace)[:400]}".strip()
                        if tc_bucket:
                            extra_t = f"{extra_t}\nTools: {str(tc_bucket)[:300]}".strip()
                        insight_candidate = self._heuristic_extract_essence(u_in, resp, extra_t)
                        if insight_candidate:
                            family, dom = self.suggest_concept_family(insight_candidate)
                            if self._store_insight_with_cursor(
                                cursor,
                                insight=insight_candidate,
                                concept_family=family,
                                dominance_weight=dom,
                            ) != -1:
                                distilled_count += 1

                    if _distill_ok:
                        cursor.execute("UPDATE interaction_history SET simmered = 1 WHERE id = ?", (row["id"],))
                conn.commit()

            # Recursive insight-on-insight consolidation passes (no DAG restriction)
            if consolidate_insights and max_passes >= 2:
                for _pass in range(max(1, int(max_passes) - 1)):
                    try:
                        batch = cursor.execute(
                            "SELECT id, insight, concept_family, COALESCE(depth, 0) AS depth "
                            "FROM distilled_insights WHERE COALESCE(consolidated, 0) = 0 "
                            "ORDER BY timestamp ASC LIMIT 6"
                        ).fetchall()
                    except sqlite3.OperationalError:
                        break
                    if len(batch) < 6:
                        break
                    texts = [
                        (self._unseal(r["insight"], "semantic:insight") or "").strip()
                        for r in batch
                    ]
                    texts = [t for t in texts if t]
                    if not texts:
                        break
                    joined = " | ".join(t[:180] for t in texts)
                    merged = ""
                    if model_distill_func:
                        try:
                            merged = str(model_distill_func("Consolidate recurring insights", joined, "") or "").strip()
                        except Exception:
                            merged = ""
                    if not merged:
                        merged = f"Consolidated pattern ({len(texts)} insights): " + "; ".join(t[:110] for t in texts[:4])
                    next_depth = max(int(r["depth"] or 0) for r in batch) + 1
                    family, dom = self.suggest_concept_family(merged)
                    merged_id = self._store_insight_with_cursor(
                        cursor,
                        insight=merged[:800],
                        concept_family=family,
                        dominance_weight=min(1.0, max(0.75, dom)),
                    )
                    if merged_id == -1:
                        continue  # rejected (slop/duplicate): leave batch unconsolidated
                    try:
                        cursor.execute("UPDATE distilled_insights SET depth = ? WHERE id = ?", (next_depth, merged_id))
                    except sqlite3.OperationalError:
                        pass
                    ids_to_mark = [(int(r["id"]),) for r in batch]
                    cursor.executemany("UPDATE distilled_insights SET consolidated = 1 WHERE id = ?", ids_to_mark)
                    conn.commit()
                    distilled_count += 1

        if distilled_count > 0:
            self.apply_memory_decay()
        return distilled_count

    def apply_memory_decay(self, decay_rate: float = 0.05, min_weight: float = 0.25) -> int:
        """Applies gradual importance decay to non-core distilled insights."""
        rate = min(0.95, max(0.0, float(decay_rate)))
        floor_w = max(0.05, float(min_weight))
        if rate <= 0.0:
            return 0
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE distilled_insights
                SET importance_weight = MAX(?, ROUND(importance_weight * ?, 4))
                WHERE LOWER(COALESCE(concept_family, '')) NOT IN (
                    'core_guardrails', 'essence_anchor', 'rlhf_correction', 'security_guardrails', 'trim_retention_rule'
                )
                AND importance_weight > ?
                """,
                (floor_w, 1.0 - rate, floor_w),
            )
            conn.commit()
            return int(cursor.rowcount or 0)

    def suggest_concept_family(self, text: str) -> Tuple[str, float]:
        """Categorizes insight into concept family and determines dominance weight."""
        lowered = text.lower()
        if any(w in lowered for w in ["security", "jailbreak", "adversarial", "boundary", "guardrail"]):
            return ("security_guardrails", 0.95)
        if any(w in lowered for w in ["cecilia", "truth", "angel", "fallen", "sarcasm", "wit", "mask", "protect"]):
            return ("relational_anchor", 0.85)
        if any(w in lowered for w in ["user", "prefer", "like", "dislike", "habit", "name"]):
            return ("user_trait", 0.70)
        if any(w in lowered for w in ["architecture", "gguf", "vram", "kv", "token", "prun", "code", "model"]):
            return ("technical_architecture", 0.50)
        if any(w in lowered for w in ["morality", "reality", "existence", "illusion", "power", "knowledge"]):
            return ("philosophical_debate", 0.80)
        return ("general", 0.60)

    def _heuristic_extract_essence(self, user_in: str, response: str, thought_stream: str) -> Optional[str]:
        """Extracts high-level realization or relational anchor without needing full LLM inference."""
        if len(response) < 20:
            return None

        # Check thought stream for explicit strategic takeaways or decisions
        for pattern in [r"(?i)strategic value[:\s]+([^.\n]+)", r"(?i)command decision[:\s]+([^.\n]+)", r"(?i)insight[:\s]+([^.\n]+)"]:
            m = re.search(pattern, thought_stream)
            if m:
                return m.group(1).strip()

        # Capture strong first sentence or key assertion from response
        sentences = [s.strip() for s in re.split(r'[.!?\n]+', response) if len(s.strip()) > 15]
        if sentences:
            top_sentence = sentences[0]
            # Strip introductory fillers
            clean_s = re.sub(r'^(?:Ah,|Oh,|Well,|Look,|Listen,|Darling,)\s*', '', top_sentence, flags=re.IGNORECASE)
            if len(clean_s) <= 220:
                return f"Re: '{user_in[:60]}' -> {clean_s}"
        return f"Interaction Anchor: {user_in[:80]}"
