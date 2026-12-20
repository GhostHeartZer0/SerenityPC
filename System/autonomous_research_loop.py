# System/autonomous_research_loop.py
"""
Interruptible Multi-Subagent Research & Lean 4 Verification Orchestrator
for SerenityPC (Environment M / v1.9.0+ Upgrade).

Features:
- Generic default preset + Lean 4 formalization + Complexity Micro-Frontier + P vs NP Barriers
- Shared Active Model (default) or Per-Role Model Routing
- Local Research Knowledge Base (FTS5 on S:\\LLM\\M Data + Kiwix ZIMs + live arXiv/ECCC)
- Local Lean 4 + Mathlib4 verifier with comment-stripping anti-cheat & error-line extraction
- Plan C Adversary: isolated CognitiveAffectEngine (high dominance, temp <= 0.28)
- T1 Pause & Steer (wrapup flush) + Hard Abort + KVBranchManager rollback
- T2 Fence-scoped Lean logit guard (when running on local llama_cpp.Llama)
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

try:
    from System.autonomy_core import (
        AccessTier,
        AutonomyMode,
        DEFAULT_ELAN_HOME,
        DEFAULT_KNOWLEDGE_FTS5_DB,
        DEFAULT_LEAN_PROJECT_DIR,
        DEFAULT_RESEARCH_STATE_DB,
        DEFAULT_XDG_CACHE_HOME,
        KVBranchManager,
        LevelProfile,
        LevelProfileManager,
        SANDBOX_GRAMMAR_CONSTRAINT,
        TokenBudgetConfig,
        build_lean_fence_logits_processor,
        check_access_tier,
        get_deep_cook_level_info,
        get_role_cook_stage,
        truncate_tool_output,
    )
    from System.affect_engine import CognitiveAffectEngine
    from System.thought_isolation import ThoughtIsolation
except ImportError:
    from autonomy_core import (
        AccessTier,
        AutonomyMode,
        DEFAULT_ELAN_HOME,
        DEFAULT_KNOWLEDGE_FTS5_DB,
        DEFAULT_LEAN_PROJECT_DIR,
        DEFAULT_RESEARCH_STATE_DB,
        DEFAULT_XDG_CACHE_HOME,
        KVBranchManager,
        LevelProfile,
        LevelProfileManager,
        SANDBOX_GRAMMAR_CONSTRAINT,
        TokenBudgetConfig,
        build_lean_fence_logits_processor,
        check_access_tier,
        get_deep_cook_level_info,
        get_role_cook_stage,
        truncate_tool_output,
    )
    from affect_engine import CognitiveAffectEngine
    from thought_isolation import ThoughtIsolation


BUILTIN_CORE_PRESETS = ("generic", "lean4_formalize", "complexity_frontier", "p_vs_np_barriers")

RESEARCH_PRESETS: Dict[str, Dict[str, Any]] = {
    "generic": {
        "title": "Generic Research & Verification (Default)",
        "goal_guidance": (
            "Propose ONE narrow, falsifiable research sub-claim or hypothesis grounded in verifiable citations, "
            "audit assumptions and edge cases, and emit a Lean 4 formalization block when formal mathematical proof applies."
        ),
        "require_lean": False,
        "require_barriers": False,
        "use_adversary": True,
        "long_form_deep_dive": False,
        "max_cycles": 8,
    },
    "lean4_formalize": {
        "title": "Lean 4 + Mathlib4 Theorem Formalization",
        "goal_guidance": (
            "Propose ONE narrow mathematical theorem or helper lemma, cite relevant Mathlib4 modules/declarations, "
            "and produce a complete sorry-free Lean 4 module verified by the local Lean compiler."
        ),
        "require_lean": True,
        "require_barriers": False,
        "use_adversary": True,
        "long_form_deep_dive": False,
        "max_cycles": 8,
    },
    "complexity_frontier": {
        "title": "Complexity Micro-Frontier (Circuits / Hierarchy / MCSP)",
        "goal_guidance": (
            "Propose ONE concrete, formally testable sub-lemma on known micro-frontiers "
            "(e.g., Time/Space Hierarchy, AC0 switching/parity, monotone circuit bounds, or Williams NEXP vs ACC0), "
            "explicitly classify each sub-lemma as GF(2)-linear vs. affine before Lean generation, "
            "audit against complexity barriers, and formalize finite/structural components in Lean 4."
        ),
        "require_lean": True,
        "require_barriers": True,
        "use_adversary": True,
        "long_form_deep_dive": False,
        "max_cycles": 8,
    },
    "p_vs_np_barriers": {
        "title": "P vs NP Barrier-Guided Exploration",
        "goal_guidance": (
            "Propose ONE narrow non-relativizing, non-naturalizable, or non-algebrizing sub-lemma or structural gadget "
            "toward complexity class separation, verify citations against arXiv/ECCC/KB, survive Barrier Adversary falsification, "
            "and formalize checkable claims in Lean 4."
        ),
        "require_lean": True,
        "require_barriers": True,
        "use_adversary": True,
        "long_form_deep_dive": False,
        "max_cycles": 8,
    },
    "custom": {
        "title": "Custom Research & Long-Form Deep Dive",
        "goal_guidance": (
            "Conduct a thorough, evidence-grounded investigation, multi-section synthesis, or advanced technical deep dive "
            "tailored to the user's objective. Build cumulative depth across cycles using available tools and literature."
        ),
        "require_lean": False,
        "require_barriers": False,
        "use_adversary": True,
        "long_form_deep_dive": True,
        "max_cycles": 8,
    },
}


def get_all_research_presets(app: Any = None, user_dir: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Returns built-in presets merged with user's `custom` override and `+ New Custom` named presets."""
    presets = copy.deepcopy(RESEARCH_PRESETS)
    try:
        store = LevelProfileManager.load(app=app, user_dir=user_dir)
        custom_map = store.get("custom_research_presets") or {}
        if isinstance(custom_map, dict):
            for slug, raw_cfg in custom_map.items():
                clean = LevelProfileManager.sanitize_preset_slug(str(slug))
                if clean and clean not in BUILTIN_CORE_PRESETS and isinstance(raw_cfg, dict):
                    presets[clean] = LevelProfileManager.normalize_preset_entry(clean, raw_cfg)
    except Exception:
        pass
    return presets


def save_custom_research_preset(
    slug: str,
    preset_data: Dict[str, Any],
    app: Any = None,
    user_dir: Optional[str] = None,
) -> Tuple[str, str]:
    """Persists a `custom` or named custom preset to `level_customizations.json`."""
    clean = LevelProfileManager.sanitize_preset_slug(slug) or "custom"
    if clean in BUILTIN_CORE_PRESETS:
        clean = "custom"
    normalized = LevelProfileManager.normalize_preset_entry(clean, preset_data)
    store = LevelProfileManager.load(app=app, user_dir=user_dir)
    store.setdefault("custom_research_presets", {})[clean] = normalized
    saved_path = LevelProfileManager.save(store, app=app, user_dir=user_dir)
    return clean, saved_path


def delete_custom_research_preset(
    slug: str,
    app: Any = None,
    user_dir: Optional[str] = None,
) -> bool:
    """Deletes a named custom preset (or resets `custom` override). Built-in core presets are protected."""
    clean = LevelProfileManager.sanitize_preset_slug(slug)
    if not clean or clean in BUILTIN_CORE_PRESETS:
        return False
    store = LevelProfileManager.load(app=app, user_dir=user_dir)
    custom_map = store.get("custom_research_presets") or {}
    if clean in custom_map:
        del custom_map[clean]
        LevelProfileManager.save(store, app=app, user_dir=user_dir)
        return True
    return False


class ResearchStateLedger:
    """Persistent WAL-mode SQLite ledger for autonomous research pause, steering, dead-ends, and resume."""

    def __init__(self, db_path: str = DEFAULT_RESEARCH_STATE_DB) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    problem_title TEXT NOT NULL,
                    preset TEXT DEFAULT 'generic',
                    status TEXT NOT NULL,
                    cycle_count INTEGER DEFAULT 0,
                    tokens_used INTEGER DEFAULT 0,
                    compacted_digest TEXT DEFAULT '',
                    wrapup_note TEXT DEFAULT '',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hypotheses (
                    hyp_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    cycle_num INTEGER NOT NULL,
                    campaign_preset TEXT DEFAULT 'generic',
                    role TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    thought_trace TEXT DEFAULT '',
                    citations_json TEXT DEFAULT '[]',
                    barrier_status TEXT DEFAULT 'pending',
                    barrier_report TEXT DEFAULT '',
                    lean_code TEXT DEFAULT '',
                    lean_verified INTEGER DEFAULT 0,
                    lean_first_error_line INTEGER DEFAULT 0,
                    lean_diagnostics TEXT DEFAULT '',
                    kv_rolled_back INTEGER DEFAULT 0,
                    tokens_spent INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dead_ends (
                    dead_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    cycle_num INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS steering_notes (
                    note_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    note_text TEXT NOT NULL,
                    consumed INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tool_syntax_ledger (
                    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    cycle_num INTEGER NOT NULL,
                    tool_name TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    query_or_expr TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    raw_output TEXT DEFAULT '',
                    is_error INTEGER DEFAULT 0,
                    updated_at REAL NOT NULL,
                    UNIQUE(session_id, cache_key)
                );
                CREATE TABLE IF NOT EXISTS session_gate_state (
                    session_id TEXT PRIMARY KEY,
                    awaiting_post_reset_arxiv INTEGER DEFAULT 0,
                    sandbox_turns_without_lean INTEGER DEFAULT 0,
                    last_reset_cycle INTEGER DEFAULT 0,
                    updated_at REAL NOT NULL
                );
                """
            )

    def create_or_resume_session(self, session_id: str, problem_title: str, preset: str = "generic") -> Dict[str, Any]:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            if row:
                return dict(row)
            conn.execute(
                """
                INSERT INTO sessions (session_id, problem_title, preset, status, cycle_count, tokens_used, compacted_digest, wrapup_note, updated_at)
                VALUES (?, ?, ?, 'running', 0, 0, '', '', ?)
                """,
                (session_id, problem_title, preset, now),
            )
            return {
                "session_id": session_id,
                "problem_title": problem_title,
                "preset": preset,
                "status": "running",
                "cycle_count": 0,
                "tokens_used": 0,
                "compacted_digest": "",
                "wrapup_note": "",
                "updated_at": now,
            }

    def update_session(
        self,
        session_id: str,
        *,
        status: Optional[str] = None,
        cycle_count: Optional[int] = None,
        tokens_delta: int = 0,
        compacted_digest: Optional[str] = None,
        wrapup_note: Optional[str] = None,
    ) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status, cycle_count, tokens_used, compacted_digest, wrapup_note FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return
            conn.execute(
                """
                UPDATE sessions
                SET status = ?, cycle_count = ?, tokens_used = ?, compacted_digest = ?, wrapup_note = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (
                    status if status is not None else row["status"],
                    cycle_count if cycle_count is not None else row["cycle_count"],
                    int(row["tokens_used"]) + int(tokens_delta),
                    compacted_digest if compacted_digest is not None else row["compacted_digest"],
                    wrapup_note if wrapup_note is not None else row["wrapup_note"],
                    time.time(),
                    session_id,
                ),
            )

    def log_hypothesis(
        self,
        *,
        session_id: str,
        cycle_num: int,
        campaign_preset: str,
        role: str,
        statement: str,
        thought_trace: str = "",
        citations: Optional[List[str]] = None,
        barrier_status: str = "pending",
        barrier_report: str = "",
        lean_code: str = "",
        lean_verified: bool = False,
        lean_first_error_line: int = 0,
        lean_diagnostics: str = "",
        kv_rolled_back: bool = False,
        tokens_spent: int = 0,
    ) -> str:
        hyp_id = f"hyp_{uuid.uuid4().hex[:10]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO hypotheses (
                    hyp_id, session_id, cycle_num, campaign_preset, role, statement, thought_trace,
                    citations_json, barrier_status, barrier_report, lean_code, lean_verified,
                    lean_first_error_line, lean_diagnostics, kv_rolled_back, tokens_spent, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hyp_id, session_id, cycle_num, campaign_preset, role, statement, thought_trace,
                    json.dumps(citations or []), barrier_status, barrier_report, lean_code,
                    1 if lean_verified else 0, int(lean_first_error_line), lean_diagnostics,
                    1 if kv_rolled_back else 0, int(tokens_spent), time.time(),
                ),
            )
        return hyp_id

    def log_dead_end(self, session_id: str, cycle_num: int, reason: str, summary: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO dead_ends (session_id, cycle_num, reason, summary, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, cycle_num, reason, summary[:1500], time.time()),
            )

    def add_steering_note(self, session_id: str, note_text: str) -> None:
        if not note_text or not note_text.strip():
            return
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO steering_notes (session_id, note_text, consumed, created_at) VALUES (?, ?, 0, ?)",
                (session_id, note_text.strip(), time.time()),
            )

    def pop_steering_notes(self, session_id: str) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT note_id, note_text FROM steering_notes WHERE session_id = ? AND consumed = 0 ORDER BY note_id ASC",
                (session_id,),
            ).fetchall()
            if rows:
                conn.executemany("UPDATE steering_notes SET consumed = 1 WHERE note_id = ?", [(r["note_id"],) for r in rows])
            return [r["note_text"] for r in rows]

    def get_recent_summary(self, session_id: str, limit: int = 5) -> str:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT cycle_num, role, barrier_status, lean_verified, substr(statement, 1, 280) AS snippet
                FROM hypotheses WHERE session_id = ? ORDER BY created_at DESC LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            dead = conn.execute(
                "SELECT cycle_num, reason, substr(summary, 1, 200) AS summary FROM dead_ends WHERE session_id = ? ORDER BY dead_id DESC LIMIT 5",
                (session_id,),
            ).fetchall()
        lines = []
        for r in reversed(rows):
            ver = "VERIFIED" if r["lean_verified"] else "UNVERIFIED"
            lines.append(f"[Cycle {r['cycle_num']} | {r['role']} | Barrier={r['barrier_status']} | {ver}] {r['snippet']}")
        if dead:
            lines.append("Dead-End Graveyard (avoid repeating):")
            for d in reversed(dead):
                lines.append(f"  - [Cycle {d['cycle_num']} | {d['reason']}] {d['summary']}")
        return "\n".join(lines)

    def count_trailing_kills(self, session_id: str) -> int:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT barrier_status FROM hypotheses WHERE session_id = ? ORDER BY cycle_num DESC, created_at DESC LIMIT 12",
                (session_id,),
            ).fetchall()
        streak = 0
        for r in rows:
            if str(r["barrier_status"] or "").upper() == "KILL":
                streak += 1
            else:
                break
        return streak

    LEDGER_MARKER = "[PERSISTENT TOOL & SYNTAX LEDGER]"

    def record_tool_execution(
        self,
        session_id: str,
        cycle_num: int,
        tool_name: str,
        cache_key: str,
        query_or_expr: str,
        summary: str,
        raw_output: str = "",
        is_error: bool = False,
    ) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tool_syntax_ledger (
                    session_id, cycle_num, tool_name, cache_key, query_or_expr, summary, raw_output, is_error, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, cache_key) DO UPDATE SET
                    cycle_num = excluded.cycle_num,
                    tool_name = excluded.tool_name,
                    query_or_expr = excluded.query_or_expr,
                    summary = excluded.summary,
                    raw_output = CASE WHEN excluded.is_error = 0 AND excluded.raw_output != '' THEN excluded.raw_output ELSE tool_syntax_ledger.raw_output END,
                    is_error = excluded.is_error,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    int(cycle_num),
                    str(tool_name),
                    str(cache_key),
                    str(query_or_expr)[:400],
                    str(summary)[:500],
                    str(raw_output)[:12000],
                    1 if is_error else 0,
                    now,
                ),
            )

    def load_session_tool_cache(self, session_id: str) -> Dict[Tuple[str, str], str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tool_name, cache_key, raw_output
                FROM tool_syntax_ledger
                WHERE session_id = ? AND is_error = 0 AND raw_output != ''
                  AND tool_name IN ('exact_circuit_sandbox', 'arxiv_eccc_fetch', 'lean4_verify', 'research_knowledge_search')
                """,
                (session_id,),
            ).fetchall()
        return {(str(r["tool_name"]), str(r["cache_key"])): str(r["raw_output"]) for r in rows}

    def get_gate_state(self, session_id: str) -> Dict[str, int]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT awaiting_post_reset_arxiv, sandbox_turns_without_lean, last_reset_cycle FROM session_gate_state WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if not row:
            return {"awaiting_post_reset_arxiv": 0, "sandbox_turns_without_lean": 0, "last_reset_cycle": 0}
        return {
            "awaiting_post_reset_arxiv": int(row["awaiting_post_reset_arxiv"] or 0),
            "sandbox_turns_without_lean": int(row["sandbox_turns_without_lean"] or 0),
            "last_reset_cycle": int(row["last_reset_cycle"] or 0),
        }

    def update_gate_state(
        self,
        session_id: str,
        *,
        awaiting_post_reset_arxiv: Optional[int] = None,
        sandbox_turns_without_lean: Optional[int] = None,
        last_reset_cycle: Optional[int] = None,
    ) -> None:
        p_arxiv = None if awaiting_post_reset_arxiv is None else int(awaiting_post_reset_arxiv)
        p_sbx = None if sandbox_turns_without_lean is None else int(sandbox_turns_without_lean)
        p_rst = None if last_reset_cycle is None else int(last_reset_cycle)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_gate_state (session_id, awaiting_post_reset_arxiv, sandbox_turns_without_lean, last_reset_cycle, updated_at)
                VALUES (?, COALESCE(?, 0), COALESCE(?, 0), COALESCE(?, 0), ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    awaiting_post_reset_arxiv = COALESCE(?, session_gate_state.awaiting_post_reset_arxiv),
                    sandbox_turns_without_lean = COALESCE(?, session_gate_state.sandbox_turns_without_lean),
                    last_reset_cycle = COALESCE(?, session_gate_state.last_reset_cycle),
                    updated_at = excluded.updated_at
                """,
                (session_id, p_arxiv, p_sbx, p_rst, time.time(), p_arxiv, p_sbx, p_rst),
            )

    def format_tool_and_syntax_ledger(self, session_id: str, max_items: int = 8) -> str:
        with self._connect() as conn:
            sbx_rows = conn.execute(
                "SELECT cycle_num, query_or_expr, summary FROM tool_syntax_ledger WHERE session_id = ? AND tool_name = 'exact_circuit_sandbox' AND is_error = 0 ORDER BY updated_at DESC LIMIT ?",
                (session_id, max_items),
            ).fetchall()
            arxiv_rows = conn.execute(
                "SELECT cycle_num, query_or_expr, summary FROM tool_syntax_ledger WHERE session_id = ? AND tool_name = 'arxiv_eccc_fetch' AND is_error = 0 ORDER BY updated_at DESC LIMIT ?",
                (session_id, max_items),
            ).fetchall()
            err_rows = conn.execute(
                "SELECT cycle_num, tool_name, query_or_expr, summary FROM tool_syntax_ledger WHERE session_id = ? AND is_error = 1 ORDER BY updated_at DESC LIMIT 5",
                (session_id,),
            ).fetchall()
        lines = [
            f"{self.LEDGER_MARKER}:",
            f"- Syntax Rules: {SANDBOX_GRAMMAR_CONSTRAINT}",
            "- Sandbox Scope Gate: exact_circuit_sandbox is strictly a small-n (1 <= n <= 5) counterexample filter; transition to a concrete sorry-free lean4_verify theorem skeleton within 2 turns.",
            "- GF(2) Classification: before generating any Lean block for a circuit/algebra claim, explicitly classify the claim as GF(2)-linear vs. affine and state the classification in the proposal/ledger.",
            "- Compiler-First Gating: never emit 'Constraint Adherence Confirmed' (or any adherence/verification claim) without a PASSING lean4_verify exit code on a concrete finite model (e.g., Fin 2 -> Bool or Matrix).",
            "- Falsification Rule: when a counterexample trace fails to hit v_target, revise the hypothesis (or prove an impossibility/invariance lemma) BEFORE attempting any complexity claim.",
            "- Cached exact_circuit_sandbox Expressions (do NOT re-run identically):",
        ]
        if sbx_rows:
            for r in reversed(sbx_rows):
                lines.append(f"  * [C{r['cycle_num']}] {r['query_or_expr']} -> {r['summary']}")
        else:
            lines.append("  * None yet.")
        lines.append("- Pulled arxiv_eccc_fetch Queries (already indexed in FTS5):")
        if arxiv_rows:
            for r in reversed(arxiv_rows):
                lines.append(f"  * [C{r['cycle_num']}] {r['query_or_expr']} -> {r['summary']}")
        else:
            lines.append("  * None yet.")
        lines.append("- Negative Syntax / Tool Constraints (avoid repeating):")
        if err_rows:
            for r in reversed(err_rows):
                lines.append(f"  * [C{r['cycle_num']} | {r['tool_name']}] {r['query_or_expr']} -> REJECTED: {r['summary']}")
        else:
            lines.append("  * None yet.")
        return "\n".join(lines)

    @classmethod
    def strip_tool_ledger_block(cls, text: str) -> str:
        raw = str(text or "")
        idx = raw.find(cls.LEDGER_MARKER)
        if idx == -1:
            return raw.strip()
        return raw[:idx].strip()

    @classmethod
    def attach_tool_ledger_block(cls, text: str, ledger_blk: str) -> str:
        clean = cls.strip_tool_ledger_block(text)
        blk = str(ledger_blk or "").strip()
        if not blk:
            return clean
        return f"{clean}\n\n{blk}".strip() if clean else blk


class ResearchKnowledgeBase:
    """
    Unified Literature & Formal Reference Lookup:
    - Local SQLite FTS5 (`papers_fts`, `barriers_fts`, `classes_fts`, `mathlib_fts`)
    - Local Kiwix `.zim` archives (`System/kiwix_search.py`)
    - Live arXiv Atom API & ECCC technical report fetch (when Tier >= 1 and not offline)
    """

    CITATION_RE = re.compile(
        r"\b(?:arXiv:\s*\d{4}\.\d{4,5}(?:v\d+)?|ECCC:\s*TR\d{2}-\d+|DOI:\s*10\.\d{4,9}/\S+|Mathlib\.[A-Za-z0-9_.]+|ZIM:[^\s\]\)]+)",
        re.IGNORECASE,
    )

    def __init__(self, db_path: str = DEFAULT_KNOWLEDGE_FTS5_DB) -> None:
        self.db_path = db_path

    @contextlib.contextmanager
    def _connect(self, timeout: float = 15.0, row_factory: Any = None) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=timeout)
        if row_factory is not None:
            conn.row_factory = row_factory
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def ensure_schema(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        with self._connect(timeout=15.0) as conn:
            conn.executescript(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(
                    source_id, source_type, title, authors, published, categories, summary, url
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS barriers_fts USING fts5(
                    barrier_id, name, citation, formal_statement, blocked_techniques, escape_routes
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS classes_fts USING fts5(
                    class_name, definition, inclusions, separations, notes
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS mathlib_fts USING fts5(
                    module_path, declaration_name, kind, signature
                );
                """
            )

    @staticmethod
    def _fts_query(raw: str) -> str:
        tokens = re.findall(r"[A-Za-z0-9_]{2,}", str(raw or ""))
        if not tokens:
            return ""
        return " OR ".join(f'"{t}"' for t in tokens[:8])

    def search_local(self, query: str, limit: int = 6) -> List[Dict[str, str]]:
        if not os.path.isfile(self.db_path):
            return []
        q = self._fts_query(query)
        if not q:
            return []
        hits: List[Dict[str, str]] = []
        per_table = max(2, limit // 2)
        with self._connect(timeout=10.0, row_factory=sqlite3.Row) as conn:
            tables = [
                ("barriers_fts", lambda r: ("BARRIER", r["citation"], r["name"], f"{r['formal_statement']} | Blocked: {r['blocked_techniques']} | Escape: {r['escape_routes']}")),
                ("classes_fts", lambda r: ("ZOO", f"Zoo:{r['class_name']}", r["class_name"], f"{r['definition']} | Inclusions: {r['inclusions']} | Separations: {r['separations']}")),
                ("papers_fts", lambda r: ("PAPER", r["source_id"], r["title"], f"{r['authors']} ({r['published']}) — {r['summary']}")),
                ("mathlib_fts", lambda r: ("MATHLIB", r["module_path"], f"{r['kind']} {r['declaration_name']}", r["signature"])),
            ]
            for tbl, fmt in tables:
                try:
                    rows = conn.execute(
                        f"SELECT * FROM {tbl} WHERE {tbl} MATCH ? ORDER BY bm25({tbl}) LIMIT ?",
                        (q, per_table),
                    ).fetchall()
                    for r in rows:
                        kind, cite, title, snip = fmt(r)
                        hits.append({"kind": kind, "citation": str(cite), "title": str(title), "snippet": str(snip)[:500]})
                except sqlite3.OperationalError:
                    continue
        return hits[:limit]

    _RELEVANCE_STOPWORDS = frozenset({
        "the", "and", "for", "with", "from", "that", "this", "into", "over",
        "under", "about", "which", "their", "then", "than", "are", "was",
        "were", "has", "have", "does", "proof", "claim",
    })

    @classmethod
    def _query_domain_tokens(cls, query: str) -> set:
        toks = {t.lower() for t in re.findall(r"[A-Za-z0-9_]{3,}", str(query or ""))}
        return toks - cls._RELEVANCE_STOPWORDS

    @classmethod
    def _filter_relevant_hits(cls, query: str, hits: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """LES 004: drop citations that share no domain token with the query
        instead of stitching off-domain noise into the synthesis."""
        q_tokens = cls._query_domain_tokens(query)
        if not q_tokens:
            return hits
        kept = []
        for h in hits:
            blob = f"{h.get('title', '')} {h.get('citation', '')} {h.get('snippet', '')}".lower()
            if any(t in blob for t in q_tokens):
                kept.append(h)
        return kept

    def fetch_arxiv(
        self,
        query: str,
        max_results: int = 5,
        timeout_sec: int = 12,
        categories: Optional[Sequence[str]] = None,
    ) -> List[Dict[str, str]]:
        import ssl
        cats = [str(c).strip() for c in (categories or ()) if str(c).strip()]
        if cats:
            cat_clause = " OR ".join(f"cat:{c}" for c in cats)
            search_q = f"({cat_clause}) AND all:{query}"
        else:
            search_q = f"all:{query}"
        url = (
            "https://export.arxiv.org/api/query?"
            + urllib.parse.urlencode({"search_query": search_q, "start": 0, "max_results": max_results})
        )
        req = urllib.request.Request(url, headers={"User-Agent": "SerenityPC-EnvironmentM/1.9"})
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=timeout_sec, context=ctx) as resp:
            xml_bytes = resp.read(2 * 1024 * 1024)
        try:
            import defusedxml.ElementTree as _DefusedET  # type: ignore
            root = _DefusedET.fromstring(xml_bytes)
        except ImportError:
            root = ET.fromstring(xml_bytes)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        out: List[Dict[str, str]] = []
        for entry in root.findall("a:entry", ns):
            raw_id = (entry.findtext("a:id", "", ns) or "").strip()
            arxiv_id = raw_id.rsplit("/", 1)[-1]
            title = re.sub(r"\s+", " ", entry.findtext("a:title", "", ns) or "").strip()
            summary = re.sub(r"\s+", " ", entry.findtext("a:summary", "", ns) or "").strip()
            published = (entry.findtext("a:published", "", ns) or "")[:10]
            authors = ", ".join((a.findtext("a:name", "", ns) or "").strip() for a in entry.findall("a:author", ns)[:5])
            cats = " ".join(c.attrib.get("term", "") for c in entry.findall("a:category", ns))
            if arxiv_id and title:
                out.append({
                    "source_id": f"arXiv:{arxiv_id}",
                    "source_type": "arxiv",
                    "title": title,
                    "authors": authors,
                    "published": published,
                    "categories": cats,
                    "summary": summary[:1200],
                    "url": raw_id,
                })
        return out

    def index_papers(self, papers: List[Dict[str, str]]) -> int:
        if not papers:
            return 0
        self.ensure_schema()
        added = 0
        with self._connect(timeout=15.0) as conn:
            existing_ids = {r[0] for r in conn.execute("SELECT source_id FROM papers_fts").fetchall()}
            for p in papers:
                sid = str(p.get("source_id", "")).strip()
                if not sid or sid in existing_ids:
                    continue
                conn.execute(
                    "INSERT INTO papers_fts (source_id, source_type, title, authors, published, categories, summary, url) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        sid, p.get("source_type", "arxiv"), p.get("title", ""),
                        p.get("authors", ""), p.get("published", ""),
                        p.get("categories", ""), p.get("summary", ""), p.get("url", ""),
                    ),
                )
                existing_ids.add(sid)
                added += 1
        return added

    def query_all(
        self,
        query: str,
        app: Any = None,
        max_results: int = 6,
        allow_live_fetch: bool = False,
        categories: Optional[Sequence[str]] = None,
    ) -> str:
        sections: List[str] = []
        local_hits = self._filter_relevant_hits(query, self.search_local(query, limit=max_results))
        if local_hits:
            sections.append(
                "[LOCAL FTS5 KNOWLEDGE BASE]:\n"
                + "\n".join(f"- [{h['kind']} | {h['citation']}] {h['title']}: {h['snippet']}" for h in local_hits)
            )
        cfg = getattr(app, "config", {}) if app is not None else {}
        zim_dir = cfg.get("kiwix_zim_dir", "") if isinstance(cfg, dict) else ""
        if cfg.get("kiwix_search_enabled", True) if isinstance(cfg, dict) else True:
            try:
                from System.kiwix_search import search_kiwix_zims
                from System.autonomy_core import EXTENDED_STORAGE_ROOT as _ext_root
                zim_hits = self._filter_relevant_hits(
                    query, search_kiwix_zims(query, zim_dir or os.path.join(_ext_root, "zim"), max_results=3)
                )
                if zim_hits:
                    sections.append(
                        "[KIWIX ZIM EXTRACTS]:\n"
                        + "\n".join(f"- [ZIM:{z['source']} | {z['title']}] {z['snippet']}" for z in zim_hits)
                    )
            except Exception:
                pass
        if allow_live_fetch:
            try:
                papers = self.fetch_arxiv(query, max_results=3, categories=categories)
                if not papers and categories:
                    papers = self.fetch_arxiv(query, max_results=3)
                if papers:
                    self.index_papers(papers)
                    sections.append(
                        "[LIVE ARXIV FETCH]:\n"
                        + "\n".join(f"- [{p['source_id']}] {p['title']} ({p['published']}): {p['summary'][:350]}" for p in papers)
                    )
            except Exception as exc:
                sections.append(f"[LIVE ARXIV NOTICE]: {exc}")
        return "\n\n".join(sections) if sections else "No matching literature entries found in local FTS5 or Kiwix ZIMs."

    @classmethod
    def extract_citations(cls, text: str) -> List[str]:
        return sorted(set(m.group(0).replace(" ", "") for m in cls.CITATION_RE.finditer(text or "")))


class Lean4Verifier:
    """
    Sandboxed local Lean 4 + Mathlib4 verification runner with comment-stripping
    anti-cheating checks and first-error-line extraction.
    """

    FORBIDDEN_PATTERNS = (
        re.compile(r"\bsorry\b"),
        re.compile(r"\badmit\b"),
        re.compile(r"\baxiom\b"),
        re.compile(r"\bunsafe\b"),
        re.compile(r"\bimplemented_by\b"),
        re.compile(r"@\[\s*extern\b"),
        re.compile(r"\bextern\b"),
        re.compile(r"#eval\b"),
        re.compile(r"\brun_cmd\b"),
        re.compile(r"\brun_meta\b"),
        re.compile(r"\belab(?:_rules)?\b"),
        re.compile(r"\bmacro(?:_rules)?\b"),
        re.compile(r"\bsyntax\b"),
        re.compile(r"\b(?:builtin_)?initialize\b"),
        re.compile(r"\binclude_str\b"),
        re.compile(r"\b(?:IO|System|Process|FS)\s*\."),
    )

    def __init__(
        self,
        lean_executable: Optional[str] = None,
        lake_project_dir: Optional[str] = DEFAULT_LEAN_PROJECT_DIR,
        elan_home: str = DEFAULT_ELAN_HOME,
        timeout_sec: int = 90,
    ) -> None:
        self.elan_home = elan_home
        self.lean_executable = lean_executable or self._resolve_bin("lean.exe" if os.name == "nt" else "lean")
        self.lake_executable = self._resolve_bin("lake.exe" if os.name == "nt" else "lake")
        self.lake_project_dir = lake_project_dir
        self.timeout_sec = timeout_sec
        self._active_proc: Optional[subprocess.Popen] = None

    def _resolve_bin(self, name: str) -> str:
        cand = os.path.join(self.elan_home, "bin", name)
        if os.path.isfile(cand):
            return cand
        return name.replace(".exe", "") if name.endswith(".exe") else name

    def _build_env(self) -> Dict[str, str]:
        env = dict(os.environ)
        env["ELAN_HOME"] = self.elan_home
        env["XDG_CACHE_HOME"] = DEFAULT_XDG_CACHE_HOME
        bin_dir = os.path.join(self.elan_home, "bin")
        if os.path.isdir(bin_dir) and bin_dir not in env.get("PATH", ""):
            env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
        return env

    @staticmethod
    def extract_lean_block(text: str) -> str:
        matches = re.findall(r"```(?:lean4|lean)\s*\n(.*?)```", text or "", re.DOTALL | re.IGNORECASE)
        return matches[-1].strip() if matches else ""

    @staticmethod
    def strip_lean_comments(code: str) -> str:
        # Remove line comments and nested /- ... -/ block comments before cheat scanning
        out = []
        i, n, depth = 0, len(code), 0
        while i < n:
            if depth == 0 and code[i : i + 2] == "--":
                nl = code.find("\n", i)
                i = n if nl == -1 else nl
                continue
            if code[i : i + 2] == "/-":
                depth += 1
                i += 2
                continue
            if depth > 0 and code[i : i + 2] == "-/":
                depth -= 1
                i += 2
                continue
            if depth == 0:
                out.append(code[i])
            i += 1
        return "".join(out)

    LEAN_ERROR_RE = re.compile(r":(\d+):\d+:\s*error(?:\([^)]*\))?:", re.IGNORECASE)

    @staticmethod
    def parse_first_error_line(diagnostics: str) -> int:
        m = Lean4Verifier.LEAN_ERROR_RE.search(diagnostics or "")
        return int(m.group(1)) if m else 0

    def abort_active(self) -> None:
        proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass

    def verify(self, lean_code: str) -> Tuple[bool, str, int]:
        if not lean_code.strip():
            return False, "No ```lean4 code block found in prover output.", 0

        stripped = self.strip_lean_comments(lean_code)
        for pat in self.FORBIDDEN_PATTERNS:
            if pat.search(stripped):
                return False, f"Rejected: proof contains forbidden shortcut matching `{pat.pattern}`.", 0
        if not re.search(r"\b(?:theorem|lemma|example|def)\b", stripped):
            return False, "Rejected: Lean block contains no theorem/lemma/example/def declaration.", 0

        use_lake = bool(self.lake_project_dir and os.path.isdir(self.lake_project_dir) and (
            os.path.isfile(os.path.join(self.lake_project_dir, "lakefile.lean"))
            or os.path.isfile(os.path.join(self.lake_project_dir, "lakefile.toml"))
        ))
        tmp_dir = self.lake_project_dir if use_lake else None
        with tempfile.NamedTemporaryFile("w", suffix=".lean", encoding="utf-8", dir=tmp_dir, delete=False) as tmp:
            tmp.write(lean_code)
            tmp_path = tmp.name

        try:
            if use_lake:
                cmd = [self.lake_executable, "env", self.lean_executable, tmp_path]
                cwd = self.lake_project_dir
            else:
                cmd = [self.lean_executable, tmp_path]
                cwd = None

            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=self._build_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self._active_proc = proc
            try:
                stdout, stderr = proc.communicate(timeout=self.timeout_sec)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                return False, f"Lean 4 verification timed out after {self.timeout_sec}s.", 0
            finally:
                self._active_proc = None

            combined = ((stdout or "") + "\n" + (stderr or "")).strip()
            has_err = bool(self.LEAN_ERROR_RE.search(combined)) or proc.returncode != 0
            if not has_err:
                return True, combined or "Lean 4 verification succeeded with zero errors.", 0
            first_line = self.parse_first_error_line(combined)
            return False, combined[:6000] or f"Lean 4 exited with status {proc.returncode}.", first_line
        except FileNotFoundError:
            return False, f"Lean 4 binary not found (`{self.lean_executable}`). Check S:\\LLM\\M Data\\elan\\bin.", 0
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


class AutonomousResearchOrchestrator:
    """
    Coordinates Auditor -> Barrier/Flaw Adversary -> Lean 4 Prover -> Meta-Synthesizer
    inside SerenityPC with shared-active or per-role routing, T1 Pause/Wrapup & KV rollback,
    T2 fence-scoped logit guard, Plan C isolated Adversary affect, and SQLite ledgering.
    """

    CONCRETE_RESEARCH_TOOLS = frozenset({
        "arxiv_eccc_fetch",
        "lean4_verify",
        "exact_circuit_sandbox",
        "research_knowledge_search",
        "read_file",
        "read_file_range",
        "web_search",
    })

    def __init__(
        self,
        app: Any = None,
        llm_generate_fn: Optional[Callable[[str, str, Dict[str, Any]], Tuple[str, int]]] = None,
        db_path: Optional[str] = None,
        knowledge_db_path: Optional[str] = None,
        budget: Optional[TokenBudgetConfig] = None,
        max_access_tier: AccessTier = AccessTier.VERIFIED_COMPUTE,
        autonomy_mode: str = AutonomyMode.SEMI_AUTO,
        preset: Optional[str] = None,
        model_routing: str = "shared_active",
        lean_verifier: Optional[Lean4Verifier] = None,
    ) -> None:
        cfg = getattr(app, "config", {}) if app is not None and isinstance(getattr(app, "config", None), dict) else {}
        self.app = app
        self.llm_generate = llm_generate_fn or self._default_app_generate
        self.ledger = ResearchStateLedger(db_path or cfg.get("research_state_db", DEFAULT_RESEARCH_STATE_DB))
        self.kb = ResearchKnowledgeBase(knowledge_db_path or cfg.get("research_knowledge_db", DEFAULT_KNOWLEDGE_FTS5_DB))
        self.budget = budget or TokenBudgetConfig.from_app_config(cfg)
        self.max_access_tier = AccessTier(int(cfg.get("max_subagent_access_tier", int(max_access_tier))))
        self.autonomy_mode = str(cfg.get("autonomy_mode", autonomy_mode) or AutonomyMode.SEMI_AUTO)
        all_presets = get_all_research_presets(app)
        resolved_preset = preset if preset in all_presets else str(cfg.get("research_preset", "generic"))
        self.preset = resolved_preset if resolved_preset in all_presets else "generic"
        self.model_routing = str(cfg.get("research_model_routing", model_routing) or "shared_active")
        self.lean = lean_verifier or Lean4Verifier(lake_project_dir=cfg.get("lean_project_dir", DEFAULT_LEAN_PROJECT_DIR))
        self.kv_branch = KVBranchManager()
        # Plan C: Isolated anti-docility affect engine strictly for the Adversary role
        self.adversary_affect = CognitiveAffectEngine(
            baseline_mu={"v": -0.1, "a": 0.25, "d": 0.85},
            base_temp=0.22,
            base_min_p=0.05,
        )
        self.wrapup_interrupt_event = threading.Event()
        self.hard_abort_event = threading.Event()
        self.is_running = False
        self.active_session_id = "research_main"
        self.role_profiles = LevelProfileManager.get_research_profiles(app=app)
        self.on_token_update: Optional[Callable[[int, int], None]] = None
        self._last_role_executed_tools: List[str] = []
        self._last_role_gate_enforced: bool = False
        self._last_role_missing_gate: str = ""
        self._last_role_sandbox_streak: int = 0

    @staticmethod
    def _is_concrete_lean_skeleton(lean_code: str) -> bool:
        code = str(lean_code or "").strip()
        if not code:
            return False
        stripped = Lean4Verifier.strip_lean_comments(code)
        for pat in Lean4Verifier.FORBIDDEN_PATTERNS:
            if pat.search(stripped):
                return False
        return bool(re.search(r"\b(?:theorem|lemma|example)\b", stripped))

    def _emit_ui(self, status_key: str, payload: Dict[str, Any]) -> None:
        pq = getattr(self.app, "process_queue", None)
        if pq is not None:
            try:
                pq.put({"status": status_key, **payload})
            except Exception:
                pass

    def _default_app_generate(self, system_prompt: str, user_prompt: str, gen_kwargs: Dict[str, Any]) -> Tuple[str, int]:
        if self.app is None or getattr(self.app, "model", None) is None:
            raise RuntimeError("No local model loaded in SerenityPC. Load a model or pass llm_generate_fn.")
        role_id = gen_kwargs.get("role_id", "")
        if self.model_routing == "per_role" and hasattr(self.app, "model_swap_synchronous"):
            tier_map = (getattr(self.app, "config", {}) or {}).get("research_role_tiers", {})
            target_tier = tier_map.get(role_id)
            if target_tier and target_tier != getattr(self.app, "current_model_tier", None):
                try:
                    self.app.model_swap_synchronous(target_level=getattr(self.app, "active_persona_level", 6), target_tier=target_tier)
                except Exception:
                    pass
        msgs = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
        params: Dict[str, Any] = {
            "temperature": float(gen_kwargs.get("temperature", 0.3)),
            "top_p": float(gen_kwargs.get("top_p", 0.9)),
            "max_tokens": int(gen_kwargs.get("max_tokens", self.budget.max_tokens_per_step)),
        }
        if gen_kwargs.get("min_p") is not None:
            params["min_p"] = float(gen_kwargs["min_p"])
        if gen_kwargs.get("stop"):
            params["stop"] = gen_kwargs["stop"]
        else:
            stop_cfg = getattr(self.app, "stop_strings_config", None)
            cur_tier = getattr(self.app, "current_model_tier", None)
            if isinstance(stop_cfg, dict) and cur_tier and stop_cfg.get(cur_tier):
                stops = [s.strip() for s in str(stop_cfg[cur_tier]).split(",") if s.strip()]
                if stops:
                    params["stop"] = stops
        if gen_kwargs.get("lean_logit_guard") and getattr(self.app, "model", None) is not None:
            proc = build_lean_fence_logits_processor(self.app.model)
            if proc is not None:
                params["logits_processor"] = [proc]
        stream_cb = gen_kwargs.get("stream_callback")
        if callable(stream_cb):
            try:
                raw = self.app._run_blocking_inference(msgs, params, stream_callback=stream_cb)
            except TypeError:
                raw = self.app._run_blocking_inference(msgs, params)
        else:
            raw = self.app._run_blocking_inference(msgs, params)
        est_tok = max(1, len(raw or "") // 4)
        return raw, est_tok

    def request_pause_and_steer(self, steering_note: Optional[str] = None, session_id: Optional[str] = None) -> None:
        """T1: Graceful Pause & Steer — triggers wrapup checkpoint instead of blind amnesia."""
        sid = session_id or self.active_session_id
        if steering_note:
            self.ledger.add_steering_note(sid, steering_note)
        self.wrapup_interrupt_event.set()

    def request_hard_abort(self) -> None:
        """T1: Immediate EOS / subprocess kill while leaving last SQLite commit intact."""
        self.hard_abort_event.set()
        self.wrapup_interrupt_event.set()
        self.lean.abort_active()
        if self.app is not None and hasattr(self.app, "halt_process"):
            try:
                self.app.halt_process()
            except Exception:
                pass

    def _run_wrapup_flush(self, session_id: str, partial_context: str) -> str:
        """T1: Requests a 256-token wrapup serialization of active latent hunch before pausing."""
        if self.hard_abort_event.is_set():
            return ""
        try:
            prompt = (
                "PAUSE & WRAPUP (max 256 tokens): Serialize your current mathematical hunch, active variables, "
                "why the last branch succeeded or stalled, and the exact next branch to test on resume:\n\n"
                + partial_context[-2400:]
            )
            txt, _ = self.llm_generate(
                "Serialize live working state concisely.",
                prompt,
                {"temperature": 0.2, "max_tokens": 256, "role_id": "synthesizer"},
            )
            thought_w, raw_t, clean_w = ThoughtIsolation().isolate_stages("", txt)
            note = (clean_w or raw_t or txt).strip()
            self.ledger.update_session(session_id, status="paused", wrapup_note=note[:2000])
            return note
        except Exception:
            self.ledger.update_session(session_id, status="paused")
            return ""

    def _role_allowed_tools(self) -> set:
        """Returns tool names permitted for the active max_access_tier inside autonomous research cycles."""
        allowed = {"research_knowledge_search"}
        if int(self.max_access_tier) >= int(AccessTier.RESEARCH_NET):
            allowed.update({"arxiv_eccc_fetch", "web_search"})
        if int(self.max_access_tier) >= int(AccessTier.VERIFIED_COMPUTE):
            allowed.update({"lean4_verify", "exact_circuit_sandbox", "read_file", "read_file_range", "list_directory"})
        return allowed

    def _call_role(self, role_id: str, prompt: str, cycle_num: int, extra_sys: str = "", extra_kwargs: Optional[Dict[str, Any]] = None) -> Tuple[str, str, int]:
        profile = self.role_profiles.get(role_id) or LevelProfile(role_id, role_id.title(), "Respond concisely.")
        try:
            sel_lvl = int(getattr(self.app, "active_persona_level", 6) or 6) if self.app is not None else 6
        except Exception:
            sel_lvl = 6
        cook_mode_name, cook_intensity = get_deep_cook_level_info(sel_lvl)
        stage_name, stage_lvl, _stage_desc = get_role_cook_stage(role_id, profile.display_name)
        model_label = os.path.basename(getattr(self.app, "model_path", "") or "") if self.app is not None else ""

        sub_id = f"res_{role_id}_c{cycle_num}_{uuid.uuid4().hex[:6]}"
        self._emit_ui("subagent_status", {
            "active": True,
            "level": stage_lvl,
            "stage": stage_name,
            "role": profile.display_name,
            "cycle": cycle_num,
            "cook_mode": cook_mode_name,
            "model": model_label,
        })
        self._emit_ui("thinking_status", {"content": f"[C{cycle_num} • {stage_name}] {profile.display_name} ({cook_mode_name})"})
        start_log = f"\n[RESEARCH C{cycle_num} | LVL {sel_lvl}: {cook_mode_name} -> {stage_name.upper()}: {profile.display_name}] Running...\n"
        self._emit_ui("log_update", {"content": start_log})
        self._emit_ui("tool_log_update", {"content": start_log.strip()})
        self._emit_ui("subagent_spawn", {"subagent_id": sub_id, "level": stage_lvl, "label": f"[{stage_name}] {profile.display_name} (C{cycle_num})"})
        step_t0 = time.time()

        step_max = min(profile.max_tokens, self.budget.max_tokens_per_step)
        cook_directive = f"[ACTIVE RESEARCH COOK INTENSITY — LVL {sel_lvl} {cook_mode_name}]: {cook_intensity}"
        sys_p = f"{cook_directive}\n{profile.system_prompt}\n{extra_sys}".strip() if extra_sys else f"{cook_directive}\n{profile.system_prompt}".strip()
        if role_id == "auditor" and SANDBOX_GRAMMAR_CONSTRAINT not in sys_p:
            sys_p = f"{sys_p}\n{SANDBOX_GRAMMAR_CONSTRAINT}"
        ek = extra_kwargs or {}

        tool_reg = getattr(self.app, "tool_registry", None) if self.app is not None else None
        tools_active = (
            tool_reg is not None
            and ek.get("enable_tools", True)
            and hasattr(tool_reg, "parse_tool_calls")
            and hasattr(tool_reg, "execute")
        )
        allowed_tools = self._role_allowed_tools() if tools_active else set()
        if tools_active:
            stubs = ""
            if hasattr(tool_reg, "get_python_stubs"):
                try:
                    stubs = tool_reg.get_python_stubs(level=6, allowed_names=allowed_tools)
                except TypeError:
                    stubs = tool_reg.get_python_stubs(level=6)
            if not stubs:
                stubs = "Permitted tools: " + ", ".join(sorted(allowed_tools))
            sandbox_hint = (
                f"\nFor Boolean circuit / MCSP / truth-table / communication-matrix checks, call "
                "`exact_circuit_sandbox(expr=..., n=4, mask_expr=...)` strictly on small n (1 <= n <= 5) "
                "as a finite counterexample filter ONLY (never as an asymptotic proof engine), "
                f"and move to a concrete `lean4_verify(lean_code='theorem ...')` skeleton within 2 turns. {SANDBOX_GRAMMAR_CONSTRAINT}"
                if "exact_circuit_sandbox" in allowed_tools
                else ""
            )
            sys_p = (
                f"{sys_p}\n[RESEARCH TOOL CHAINING]: You may call permitted tools directly via Python syntax "
                "(e.g. `research_knowledge_search(query='...')`) and chain multiple sequential or batched calls "
                "until your output is grounded and verified. Never hesitate, narrate intentions, or ask permission."
                f"{sandbox_hint}\n{stubs}"
            ).strip()

        is_real_tool_reg = tools_active and ("mock" not in type(tool_reg).__module__.lower())
        enforce_gate = (
            bool(ek.get("enforce_tool_gate"))
            if "enforce_tool_gate" in ek
            else (bool(ek.get("require_concrete_tool")) and is_real_tool_reg)
        )
        self._last_role_executed_tools = []
        self._last_role_gate_enforced = enforce_gate
        self._last_role_missing_gate = ""
        self._last_role_sandbox_streak = 0
        executed_concrete_tools: List[str] = []
        gate_nudges = 0
        require_first_turn_arxiv = bool(enforce_gate and ek.get("require_first_turn_arxiv") and ("arxiv_eccc_fetch" in allowed_tools))
        post_reset_arxiv_done = not require_first_turn_arxiv
        arxiv_gate_nudges = 0
        can_lean_gate = bool(enforce_gate and role_id == "auditor" and ("lean4_verify" in allowed_tools))
        sandbox_streak = int(ek.get("initial_sandbox_streak", 0) or 0) if can_lean_gate else 0
        must_lean_this_turn = (sandbox_streak >= 1) and can_lean_gate
        lean_skeleton_done = False
        lean_gate_nudges = 0
        talk_only_nudged = False

        total_tok = 0
        thought_parts: List[str] = []
        final_answer = ""
        clean_step = ""
        cur_prompt = truncate_tool_output(prompt, self.budget.tool_output_token_cap * 2)
        passes = (self.budget.max_continuations + 1) if profile.overfill_mode == "autocont" else 1
        max_tool_steps = int(ek.get("max_role_tool_steps", 8 if role_id == "auditor" else 6)) if tools_active else 1
        role_tool_cache: Dict[Tuple[str, str], str] = self.ledger.load_session_tool_cache(self.active_session_id) if tools_active else {}
        repeat_cached_hits = 0
        hesitation_nudged = False
        hesitation_re = re.compile(
            r'(?i)(?:\b(?:would you like me to|shall i|should i|do you want me to)\s+(?:proceed|continue|check|read|search|verify|fetch|run)|'
            r'(?:standing by|awaiting)\s+(?:for\s+)?execution\b|next\s+concrete\s+action\s+plan\b|'
            r'(?:^|[.!?\n]\s*)(?:next,?\s*i(?:\'ll| will)|let me (?:now )?(?:check|read|search|verify|fetch|run)|i(?:\'ll| will) (?:now |next )?(?:check|read|search|verify|fetch|run))\b)'
        )

        for tool_step in range(max_tool_steps):
            if self.hard_abort_event.is_set() or self.wrapup_interrupt_event.is_set():
                break
            if tool_step > 0 and total_tok >= self.budget.max_tokens_per_cycle:
                break

            accumulated = ""
            step_prompt = cur_prompt
            for _ in range(passes):
                if self.hard_abort_event.is_set() or self.wrapup_interrupt_event.is_set():
                    break
                gkw: Dict[str, Any] = {
                    "temperature": profile.temperature,
                    "top_p": profile.top_p,
                    "max_tokens": step_max,
                    "overfill_mode": profile.overfill_mode,
                    "role_id": role_id,
                    "lean_logit_guard": profile.positive_only_lean_guard,
                }
                if ek:
                    gkw.update({
                        k: v for k, v in ek.items()
                        if k not in (
                            "enable_tools",
                            "max_role_tool_steps",
                            "require_concrete_tool",
                            "enforce_tool_gate",
                            "require_first_turn_arxiv",
                            "initial_sandbox_streak",
                        )
                    })
                streamed_live = False

                def _on_tok(tok_txt: str) -> None:
                    nonlocal streamed_live
                    if tok_txt:
                        streamed_live = True
                        self._emit_ui("subagent_stream", {"subagent_id": sub_id, "level": stage_lvl, "chunk": tok_txt})

                gkw.setdefault("stream_callback", _on_tok)
                chunk, used = self.llm_generate(sys_p, step_prompt, gkw)
                accumulated += ("\n" if accumulated else "") + chunk
                total_tok += int(used)
                if not streamed_live and chunk:
                    self._emit_ui("subagent_stream", {"subagent_id": sub_id, "level": stage_lvl, "chunk": chunk})

                near_limit = used >= int(step_max * 0.90)
                unclosed_fence = accumulated.count("```") % 2 == 1
                if not (profile.overfill_mode == "autocont" and (near_limit or unclosed_fence)):
                    break
                step_prompt = "Continue seamlessly from the exact token where you stopped. Do not repeat prior lines.\nTail:\n" + accumulated[-1500:]

            thought, raw_t, answer = ThoughtIsolation().isolate_stages("", accumulated)
            if thought.strip():
                thought_parts.append(thought.strip())
            clean_step = (answer or raw_t or ("" if thought.strip() else accumulated)).strip()

            parsed_calls: List[Tuple[str, Dict[str, Any]]] = []
            if tools_active and clean_step:
                try:
                    raw_parsed = tool_reg.parse_tool_calls(clean_step)
                    if isinstance(raw_parsed, (list, tuple)):
                        for item in raw_parsed:
                            if isinstance(item, (list, tuple)) and len(item) >= 2 and isinstance(item[0], str) and isinstance(item[1], dict):
                                parsed_calls.append((item[0], item[1]))
                except Exception:
                    parsed_calls = []

            if parsed_calls and tool_step + 1 < max_tool_steps:
                if (
                    not post_reset_arxiv_done
                    and not any(c_name == "arxiv_eccc_fetch" and str(c_args.get("query") or "").strip() for c_name, c_args in parsed_calls)
                ):
                    if arxiv_gate_nudges < 2:
                        arxiv_gate_nudges += 1
                        self._emit_ui(
                            "tool_log_update",
                            {"content": f"[RESEARCH C{cycle_num} | POST-RESET ARXIV GATE] Turn 1 requires arxiv_eccc_fetch (#{arxiv_gate_nudges})..."},
                        )
                        cur_prompt = (
                            f"{truncate_tool_output(prompt, self.budget.tool_output_token_cap)}\n\n"
                            "[POST-RESET MANDATORY ARXIV GATE]: On the very first turn after HARD_RESET, "
                            "you MUST invoke `arxiv_eccc_fetch(query='...')` with a fresh query not already in "
                            "`Pulled arxiv_eccc_fetch Queries` before running sandbox or synthesis tools. Emit `arxiv_eccc_fetch(...)` now."
                        )
                        continue

                observations: List[str] = []
                all_step_cached = True
                step_ran_valid_sandbox = False
                for c_name, c_args in parsed_calls:
                    if c_name not in allowed_tools:
                        all_step_cached = False
                        observations.append(
                            f"[TOOL BLOCKED: `{c_name}` requires higher AccessTier than {int(self.max_access_tier)}]"
                        )
                        continue
                    if c_name == "exact_circuit_sandbox" and can_lean_gate and sandbox_streak >= 2 and not lean_skeleton_done:
                        all_step_cached = False
                        must_lean_this_turn = True
                        observations.append(
                            "[TOOL BLOCKED BY 2-TURN SANDBOX->LEAN GATE: 2 sandbox turns already elapsed without formalization. "
                            "Use exact_circuit_sandbox strictly as a counterexample filter, never an asymptotic proof engine. "
                            "Invoke `lean4_verify(lean_code='theorem ...')` now.]"
                        )
                        continue
                    cache_key = (c_name, json.dumps(c_args, sort_keys=True, default=str))
                    is_err = False
                    if cache_key in role_tool_cache:
                        obs = "[CACHED — ALREADY EXECUTED]\n" + role_tool_cache[cache_key]
                    else:
                        all_step_cached = False
                        try:
                            obs = str(tool_reg.execute(c_name, c_args))
                        except Exception as exc:
                            obs = f"Notice: Tool '{c_name}' failed ({exc})."
                        obs = truncate_tool_output(obs, self.budget.tool_output_token_cap)
                        if c_name == "exact_circuit_sandbox":
                            is_err = not obs.startswith("EXACT CIRCUIT SANDBOX")
                            q_lbl = f"expr={c_args.get('expr')!r}, n={c_args.get('n', 4)}, mask={c_args.get('mask_expr', '')!r}, basis={c_args.get('basis', 'full')!r}"
                            obs_lines = obs.splitlines()
                            sum_txt = obs_lines[1].strip() if (not is_err and len(obs_lines) > 1) else obs[:200]
                            self.ledger.record_tool_execution(
                                self.active_session_id, cycle_num, c_name, cache_key[1], q_lbl, sum_txt,
                                raw_output="" if is_err else obs, is_error=is_err,
                            )
                        elif c_name == "arxiv_eccc_fetch":
                            is_err = obs.startswith("Notice:") or obs.startswith("Blocked:")
                            q_lbl = str(c_args.get("query") or "")
                            sum_txt = obs.splitlines()[0].strip() if obs.splitlines() else obs[:200]
                            self.ledger.record_tool_execution(
                                self.active_session_id, cycle_num, c_name, cache_key[1], q_lbl, sum_txt,
                                raw_output="" if is_err else obs, is_error=is_err,
                            )
                        elif c_name == "lean4_verify":
                            code_arg = str(c_args.get("lean_code") or "")
                            is_skel = self._is_concrete_lean_skeleton(code_arg)
                            is_err = obs.startswith("Notice:") or obs.startswith("Blocked:") or not is_skel
                            q_lbl = next(
                                (ln.strip() for ln in code_arg.splitlines() if re.search(r"\b(?:theorem|lemma|example)\b", ln)),
                                code_arg[:80],
                            )
                            sum_txt = obs.splitlines()[0].strip() if obs.splitlines() else obs[:200]
                            if not is_skel and not (obs.startswith("Notice:") or obs.startswith("Blocked:")):
                                sum_txt = "Rejected: lean_code must contain a concrete sorry-free theorem/lemma/example skeleton."
                            self.ledger.record_tool_execution(
                                self.active_session_id, cycle_num, c_name, cache_key[1], q_lbl, sum_txt,
                                raw_output="" if is_err else obs, is_error=is_err,
                            )
                        else:
                            is_err = obs.startswith("Notice:") or obs.startswith("[TOOL BLOCKED")
                        if not is_err:
                            role_tool_cache[cache_key] = obs
                    if c_name in self.CONCRETE_RESEARCH_TOOLS and not is_err:
                        executed_concrete_tools.append(c_name)
                    if c_name == "arxiv_eccc_fetch" and not is_err:
                        post_reset_arxiv_done = True
                        self.ledger.update_gate_state(self.active_session_id, awaiting_post_reset_arxiv=0)
                    if c_name == "exact_circuit_sandbox" and not is_err:
                        step_ran_valid_sandbox = True
                    if c_name == "lean4_verify" and not is_err and self._is_concrete_lean_skeleton(str(c_args.get("lean_code") or "")):
                        lean_skeleton_done = True
                        sandbox_streak = 0
                        must_lean_this_turn = False
                    self._emit_ui("subagent_stream", {"subagent_id": sub_id, "level": stage_lvl, "chunk": f"[TOOL {c_name}]: {obs[:240]}"})
                    observations.append(f"[{c_name} {json.dumps(c_args, ensure_ascii=False, default=str)}]\n{obs}")

                if can_lean_gate and step_ran_valid_sandbox and not lean_skeleton_done:
                    sandbox_streak += 1
                    if sandbox_streak >= 2:
                        must_lean_this_turn = True
                        observations.append(
                            "[MANDATORY SANDBOX->LEAN GATE (Turn 2/2 REACHED)]: Further exact_circuit_sandbox calls are LOCKED. "
                            "Transition immediately to `lean4_verify(lean_code='theorem ...')` with a concrete sorry-free theorem/lemma skeleton."
                        )
                    else:
                        observations.append(
                            "[SANDBOX COUNTEREXAMPLE FILTER (Turn 1/2)]: Move to a concrete `lean4_verify(lean_code='theorem ...')` "
                            "theorem skeleton within at most 1 more turn (<=2 turns total)."
                        )

                repeat_cached_hits = (repeat_cached_hits + 1) if all_step_cached else 0
                if repeat_cached_hits >= 2 and post_reset_arxiv_done and not (must_lean_this_turn and not lean_skeleton_done):
                    final_answer = clean_step
                    break

                obs_blob = "\n\n".join(observations)
                cur_prompt = (
                    f"{truncate_tool_output(prompt, self.budget.tool_output_token_cap)}\n\n"
                    f"[TOOL OBSERVATION (Step {tool_step + 1})]:\n{obs_blob}\n\n"
                    "If further tool calls are needed, emit them directly now; otherwise deliver your final role output."
                )
                continue

            if not post_reset_arxiv_done:
                if arxiv_gate_nudges < 2 and tool_step + 1 < max_tool_steps:
                    arxiv_gate_nudges += 1
                    self._emit_ui(
                        "tool_log_update",
                        {"content": f"[RESEARCH C{cycle_num} | POST-RESET ARXIV GATE] Forcing arxiv_eccc_fetch on Turn 1 (#{arxiv_gate_nudges})..."},
                    )
                    cur_prompt = (
                        f"{truncate_tool_output(prompt, self.budget.tool_output_token_cap)}\n\n"
                        f"[PRIOR DRAFT REJECTED — POST-RESET ARXIV GATE]:\n{clean_step[-700:]}\n\n"
                        "[MANDATORY POST-RESET ARXIV GATE]: On the very first turn after HARD_RESET, do NOT complain about FTS5 "
                        "or emit prose. Call `arxiv_eccc_fetch(query='...')` right now with a fresh complexity-theory query."
                    )
                    continue
                self._last_role_missing_gate = "post_reset_arxiv_eccc_fetch"
                final_answer = clean_step
                break

            if (
                enforce_gate
                and not executed_concrete_tools
                and gate_nudges < 2
                and tool_step + 1 < max_tool_steps
            ):
                gate_nudges += 1
                self._emit_ui(
                    "tool_log_update",
                    {"content": f"[RESEARCH C{cycle_num} | {stage_name.upper()} TOOL GATE] 0 concrete tools executed; forcing tool execution (#{gate_nudges})..."},
                )
                cur_prompt = (
                    f"{truncate_tool_output(prompt, self.budget.tool_output_token_cap)}\n\n"
                    f"[PRIOR UNGROUNDED DRAFT (REJECTED — ZERO TOOLS EXECUTED)]:\n{clean_step[-900:]}\n\n"
                    "[MANDATORY TOOL EXECUTION GATE]: Do NOT write 'Standing by for execution' or stop at an action plan. "
                    f"Emit at least ONE concrete tool call right now ({', '.join(sorted(allowed_tools))}) — e.g. "
                    "`exact_circuit_sandbox(expr='majority', n=4, mask_expr='bent')`, `arxiv_eccc_fetch(query='...')`, "
                    "or `lean4_verify(lean_code='...')` — and ground your analysis in its real output."
                )
                continue

            if can_lean_gate and (must_lean_this_turn or sandbox_streak >= 2) and not lean_skeleton_done:
                if lean_gate_nudges < 2 and tool_step + 1 < max_tool_steps:
                    lean_gate_nudges += 1
                    self._emit_ui(
                        "tool_log_update",
                        {"content": f"[RESEARCH C{cycle_num} | SANDBOX->LEAN GATE] Forcing lean4_verify theorem skeleton (#{lean_gate_nudges})..."},
                    )
                    cur_prompt = (
                        f"{truncate_tool_output(prompt, self.budget.tool_output_token_cap)}\n\n"
                        f"[PRIOR DRAFT REJECTED — 2-TURN SANDBOX->LEAN GATE]:\n{clean_step[-700:]}\n\n"
                        "[MANDATORY LEAN 4 FORMALIZATION GATE]: You already used `exact_circuit_sandbox` as a counterexample filter. "
                        "Emit a concrete sorry-free `lean4_verify(lean_code='theorem ...')` theorem/lemma skeleton right now."
                    )
                    continue
                self._last_role_missing_gate = "lean4_verify_within_2_turns"
                final_answer = clean_step
                break

            if (
                enforce_gate
                and role_id == "auditor"
                and not talk_only_nudged
                and tool_step + 1 < max_tool_steps
            ):
                needs_arxiv_call = (
                    "arxiv_eccc_fetch" in allowed_tools
                    and "arxiv_eccc_fetch" not in executed_concrete_tools
                    and bool(re.search(
                        r"(?i)(?:execute|run|invoke|call|ingest\w*)\b[^\n]{0,60}\barxiv(?:_eccc_fetch)?\b|"
                        r"(?:environmental|indoor\s+air|iaq|feynman-vernon|semantic\s+(?:gap|mismatch|vacuum))[^\n]{0,120}\bfts5\b",
                        clean_step,
                    ))
                )
                needs_lean_call = (
                    "lean4_verify" in allowed_tools
                    and not lean_skeleton_done
                    and bool(re.search(r"(?i)(?:execute|run|invoke|call|draft)\b[^\n]{0,60}\blean\s*4?(?:_verify|\s+skeleton)?\b", clean_step))
                )
                if needs_arxiv_call or needs_lean_call:
                    talk_only_nudged = True
                    req_tools = " and ".join(
                        (["`arxiv_eccc_fetch(query='...')`"] if needs_arxiv_call else [])
                        + (["`lean4_verify(lean_code='theorem ...')`"] if needs_lean_call else [])
                    )
                    cur_prompt = (
                        f"{truncate_tool_output(prompt, self.budget.tool_output_token_cap)}\n\n"
                        f"[PRIOR DRAFT REJECTED — TALKING ABOUT TOOLS WITHOUT INVOKING THEM]:\n{clean_step[-700:]}\n\n"
                        f"[MANDATORY TOOL INVOCATION]: Stop talking about {req_tools} or complaining about FTS5 noise. "
                        f"Invoke {req_tools} directly right now."
                    )
                    continue

            if (
                tools_active
                and not hesitation_nudged
                and tool_step + 1 < max_tool_steps
                and hesitation_re.search(clean_step[-300:] if len(clean_step) > 500 else clean_step)
            ):
                hesitation_nudged = True
                cur_prompt = (
                    f"{cur_prompt}\n\n[PRIOR OUTPUT]:\n{clean_step[-600:]}\n\n"
                    "[TOOL CHAIN CONTINUATION]: Execute the next tool call directly or emit the final role output now without hesitating."
                )
                continue

            final_answer = clean_step
            break

        if not final_answer:
            final_answer = clean_step
        self._last_role_executed_tools = list(executed_concrete_tools)
        self._last_role_sandbox_streak = 0 if lean_skeleton_done else sandbox_streak
        if role_id == "auditor":
            self.ledger.update_gate_state(self.active_session_id, sandbox_turns_without_lean=self._last_role_sandbox_streak)
        dur_ms = round((time.time() - step_t0) * 1000.0, 1)
        done_log = f"[RESEARCH C{cycle_num} | {stage_name.upper()}: {profile.display_name}] Completed in {dur_ms / 1000.0:.1f}s (~{total_tok} tok).\n"
        self._emit_ui("log_update", {"content": done_log})
        self._emit_ui("tool_log_update", {"content": done_log.strip()})
        self._emit_ui("subagent_done", {"subagent_id": sub_id, "level": stage_lvl, "duration_ms": dur_ms})
        return final_answer.strip(), "\n".join(thought_parts).strip(), total_tok

    def _compact_into_semantic_vault(self, digest: str, session_id: str) -> None:
        ok, _ = check_access_tier(AccessTier.ORCHESTRATOR_MCP, self.max_access_tier, self.app)
        if not ok or self.app is None:
            return
        sv = getattr(self.app, "semantic_vault", None)
        if sv is None:
            return
        try:
            if hasattr(sv, "store_insight"):
                sv.store_insight(
                    f"[{session_id}] {digest[:1500]}",
                    concept_family="autonomous_research",
                    dominance_weight=0.5,
                )
            elif hasattr(sv, "add_insight"):
                sv.add_insight(
                    concept_family="autonomous_research",
                    insight=f"[{session_id}] {digest[:1500]}",
                    dominance_weight=0.5,
                )
        except Exception:
            pass

    def _select_hard_reset_seed_query(
        self,
        active_preset: str,
        preset_cfg: Dict[str, Any],
        problem_title: str,
        initial_goal: str,
        reset_epoch: int,
    ) -> Tuple[str, Optional[Tuple[str, ...]]]:
        """Selects clean, domain-grounded seed query for Bake HARD_RESET after 3 consecutive KILLs."""
        recent_snip = self.ledger.get_recent_summary(self.active_session_id, limit=3).lower()
        combined = f"{problem_title} {initial_goal} {preset_cfg.get('goal_guidance', '')} {recent_snip}".lower()
        complexity_markers = ("barrier", "mcsp", "magnification", "algebriz", "circuit", "natural proof", "p vs np")
        if active_preset in ("p_vs_np_barriers", "complexity_frontier") or any(m in combined for m in complexity_markers):
            seeds = (
                "Oliveira Santhanam hardness magnification MCSP",
                "non-algebrizing circuit lower bounds communication complexity",
                "Williams NEXP ACC0 circuit satisfiability lower bounds",
            )
            return seeds[reset_epoch % len(seeds)], ("cs.CC", "cs.LO", "math.LO")
        drift_words = {"noisy", "time-series", "familiarization", "iaq", "autoencoder"}
        tokens = [t for t in re.findall(r"[A-Za-z0-9_-]{3,}", f"{problem_title} {initial_goal}") if t.lower() not in drift_words]
        clean_q = " ".join(tokens[:8]) or str(preset_cfg.get("title") or problem_title)
        return clean_q, None

    def run_research_loop(
        self,
        session_id: str,
        problem_title: str,
        initial_goal: str,
        max_cycles: Optional[int] = None,
        max_lean_retries: int = 3,
        preset: Optional[str] = None,
    ) -> Dict[str, Any]:
        self.wrapup_interrupt_event.clear()
        self.hard_abort_event.clear()
        self.is_running = True
        self.active_session_id = session_id
        all_presets = get_all_research_presets(self.app)
        active_preset = preset if preset in all_presets else (self.preset if self.preset in all_presets else "generic")
        preset_cfg = all_presets[active_preset]
        eff_max_cycles = int(max_cycles) if max_cycles is not None else int(preset_cfg.get("max_cycles", 8) or 8)
        eff_max_cycles = max(1, min(50, eff_max_cycles))

        try:
            sel_lvl = int(getattr(self.app, "active_persona_level", 6) or 6) if self.app is not None else 6
        except Exception:
            sel_lvl = 6
        cook_mode_name, _ = get_deep_cook_level_info(sel_lvl)
        self._emit_ui("research_lifecycle", {
            "running": True,
            "session_id": session_id,
            "preset": active_preset,
            "cook_mode": cook_mode_name,
        })
        start_banner = (
            f"\n[RESEARCH START] Session='{session_id}' | Preset='{active_preset}' "
            f"| Persona=LVL {sel_lvl}: {cook_mode_name} | Cycles={eff_max_cycles}\n"
        )
        self._emit_ui("log_update", {"content": start_banner})
        self._emit_ui("tool_log_update", {"content": start_banner.strip()})

        try:
            state = self.ledger.create_or_resume_session(session_id, problem_title, preset=active_preset)
            cycle_num = int(state["cycle_count"])
            session_tokens = int(state["tokens_used"])
            active_digest = state["compacted_digest"] or f"Initial Goal: {initial_goal}"
            if state.get("wrapup_note"):
                active_digest += f"\n\n[PRIOR WRAPUP HANDOFF]:\n{state['wrapup_note']}"

            is_long_form = bool(preset_cfg.get("long_form_deep_dive", False))
            use_adversary = bool(preset_cfg.get("use_adversary", True))
            require_barriers = bool(preset_cfg.get("require_barriers", False))
            require_lean = bool(preset_cfg.get("require_lean", False))
            seed_kb_cache: Dict[Tuple[bool, Optional[Tuple[str, ...]]], str] = {}

            for _ in range(eff_max_cycles):
                if self.hard_abort_event.is_set():
                    self.ledger.update_session(session_id, status="aborted")
                    return {"status": "aborted", "cycle": cycle_num, "tokens_used": session_tokens}
                if self.wrapup_interrupt_event.is_set():
                    wrap = self._run_wrapup_flush(session_id, active_digest)
                    return {"status": "paused", "cycle": cycle_num, "tokens_used": session_tokens, "wrapup_note": wrap}
                if session_tokens >= self.budget.max_session_tokens:
                    self.ledger.update_session(session_id, status="token_cap_reached")
                    return {"status": "token_cap_reached", "cycle": cycle_num, "tokens_used": session_tokens}

                cycle_num += 1
                cycle_tokens = 0
                steering = self.ledger.pop_steering_notes(session_id)
                steer_blk = ("\nHuman Steering Directives:\n- " + "\n- ".join(steering)) if steering else ""
                recent = self.ledger.get_recent_summary(session_id, limit=5)

                net_ok, _ = check_access_tier(AccessTier.RESEARCH_NET, self.max_access_tier, self.app, require_network=True)
                kb_cats = ("cs.CC", "cs.LO", "math.LO") if active_preset in ("complexity_frontier", "p_vs_np_barriers") else None
                kb_cache_key = (net_ok, kb_cats)
                if kb_cache_key not in seed_kb_cache:
                    seed_kb_cache[kb_cache_key] = truncate_tool_output(
                        self.kb.query_all(f"{problem_title} {initial_goal}", app=self.app, allow_live_fetch=net_ok, categories=kb_cats),
                        self.budget.tool_output_token_cap,
                    )
                kb_ctx = seed_kb_cache[kb_cache_key]

                # 1. Simmer / Auditor Proposal
                gate_state = self.ledger.get_gate_state(session_id)
                can_fetch_arxiv = bool(net_ok and int(self.max_access_tier) >= int(AccessTier.RESEARCH_NET))
                post_reset_due = bool(gate_state["awaiting_post_reset_arxiv"]) or active_digest.lstrip().upper().startswith("HARD_RESET:")
                if post_reset_due and not can_fetch_arxiv:
                    self.ledger.update_gate_state(session_id, awaiting_post_reset_arxiv=0)
                    post_reset_due = False
                clean_digest_for_view = ResearchStateLedger.strip_tool_ledger_block(active_digest)
                tool_ledger_blk = self.ledger.format_tool_and_syntax_ledger(session_id)
                gate_banner_parts: List[str] = []
                if post_reset_due:
                    gate_banner_parts.append(
                        "POST-RESET ARXIV GATE: On Turn 1, invoke `arxiv_eccc_fetch(query='...')` with a fresh complexity-theory query not already in `Pulled arxiv_eccc_fetch Queries`."
                    )
                if gate_state["sandbox_turns_without_lean"] >= 1:
                    gate_banner_parts.append(
                        f"SANDBOX->LEAN 2-TURN GATE: {gate_state['sandbox_turns_without_lean']} sandbox turn(s) already elapsed without formalization; invoke `lean4_verify(lean_code='theorem ...')` with a concrete sorry-free skeleton this cycle."
                    )
                gate_banner = ("\n\n[ACTIVE TOOL GATES]:\n- " + "\n- ".join(gate_banner_parts)) if gate_banner_parts else ""
                aud_task = (
                    "Gather grounded evidence, cite concrete sources/files, and propose the next high-value deep-dive "
                    "section or technical angle without repeating prior sections."
                    if is_long_form
                    else (
                        "Propose ONE narrow, testable sub-claim with explicit citations. "
                        "Explicitly classify the claim as GF(2)-linear vs. affine BEFORE any Lean generation, "
                        "and do not claim constraint adherence without a passing lean4_verify exit code."
                    )
                )
                aud_prompt = (
                    f"Campaign Preset: {preset_cfg['title']}\nProblem: {problem_title}\n"
                    f"Guidance: {preset_cfg['goal_guidance']}\n\nDigest:\n{clean_digest_for_view}\n\n"
                    f"{tool_ledger_blk}\n\n"
                    f"Recent Ledger:\n{recent}{steer_blk}\n\nGrounded Literature:\n{kb_ctx}{gate_banner}\n\n"
                    f"{aud_task}"
                )
                aud_kw: Dict[str, Any] = {
                    "require_concrete_tool": True,
                    "require_first_turn_arxiv": post_reset_due,
                    "initial_sandbox_streak": gate_state["sandbox_turns_without_lean"],
                }
                if getattr(self, "_force_tool_gate_for_test", False):
                    aud_kw["enforce_tool_gate"] = True
                proposal, prop_thought, tok = self._call_role("auditor", aud_prompt, cycle_num, extra_kwargs=aud_kw)
                cycle_tokens += tok
                citations = ResearchKnowledgeBase.extract_citations(proposal)
                aud_gate_enforced = self._last_role_gate_enforced
                aud_executed_tools = list(self._last_role_executed_tools)
                aud_missing_gate = self._last_role_missing_gate

                if self.hard_abort_event.is_set() or self.wrapup_interrupt_event.is_set():
                    wrap = self._run_wrapup_flush(session_id, proposal) if not self.hard_abort_event.is_set() else ""
                    self.ledger.update_session(session_id, status="aborted" if self.hard_abort_event.is_set() else "paused", cycle_count=cycle_num, tokens_delta=cycle_tokens)
                    return {"status": "aborted" if self.hard_abort_event.is_set() else "paused", "cycle": cycle_num, "tokens_used": session_tokens + cycle_tokens, "wrapup_note": wrap}

                # 2. Slow Cooker / Barrier & Flaw Adversary (Plan C isolated CognitiveAffectEngine, temp <= 0.28)
                if aud_missing_gate == "post_reset_arxiv_eccc_fetch":
                    barrier_passed = False
                    adv_report = (
                        "KILL: [POST-RESET ARXIV GATE] Simmer failed to invoke `arxiv_eccc_fetch` on the very first turn after HARD_RESET."
                    )
                    gate_msg = f"[RESEARCH C{cycle_num} | POST-RESET ARXIV GATE KILL] Simmer skipped arxiv_eccc_fetch on Turn 1."
                    self._emit_ui("log_update", {"content": f"\n{gate_msg}\n"})
                    self._emit_ui("tool_log_update", {"content": gate_msg})
                    self.ledger.log_dead_end(session_id, cycle_num, "missing_post_reset_arxiv", proposal[:300])
                elif aud_missing_gate == "lean4_verify_within_2_turns":
                    barrier_passed = False
                    adv_report = (
                        "KILL: [SANDBOX->LEAN 2-TURN GATE] Simmer failed to move from `exact_circuit_sandbox` to a concrete "
                        "`lean4_verify` theorem skeleton within 2 turns."
                    )
                    gate_msg = f"[RESEARCH C{cycle_num} | SANDBOX->LEAN GATE KILL] Simmer stayed in sandbox >2 turns without lean4_verify."
                    self._emit_ui("log_update", {"content": f"\n{gate_msg}\n"})
                    self._emit_ui("tool_log_update", {"content": gate_msg})
                    self.ledger.log_dead_end(session_id, cycle_num, "missing_lean4_skeleton", proposal[:300])
                elif aud_gate_enforced and not aud_executed_tools:
                    barrier_passed = False
                    adv_report = (
                        "KILL: [TOOL GATE] Simmer emitted prose without executing any concrete tool "
                        "(arxiv_eccc_fetch, exact_circuit_sandbox, lean4_verify, or research_knowledge_search). "
                        "Bypassing Slow Cooker prose critique."
                    )
                    gate_msg = f"[RESEARCH C{cycle_num} | TOOL GATE KILL] Simmer executed 0 concrete tools; bypassing Slow Cooker."
                    self._emit_ui("log_update", {"content": f"\n{gate_msg}\n"})
                    self._emit_ui("tool_log_update", {"content": gate_msg})
                    self.ledger.log_dead_end(session_id, cycle_num, "no_tool_executed", proposal[:300])
                elif use_adversary:
                    self.adversary_affect.update_state(dt=1.0, interaction_impulse={"d": 0.1, "a": 0.1})
                    cog = self.adversary_affect.get_sampling_params()
                    adv_temp = min(0.28, cog.temperature)
                    adv_sys_extra = f"[AFFECT TEMPERAMENT]: {self.adversary_affect.derive_dynamic_mood()} ({cog.tone_descriptor}). Zero sycophancy."
                    adv_prompt = (
                        f"Audit this proposed {'deep-dive section' if is_long_form else 'sub-claim'}. "
                        f"{'Check Relativization, Natural Proofs, and Algebrization rigorously. ' if require_barriers else 'Check factual grounding, contradictions, missing edge cases, and shallow claims. '}"
                        f"Start line 1 strictly with `PASS:` or `KILL:`.\n\n{proposal}"
                    )
                    adv_report, _, tok = self._call_role(
                        "adversary", adv_prompt, cycle_num,
                        extra_sys=adv_sys_extra,
                        extra_kwargs={"temperature": adv_temp, "min_p": max(0.05, cog.min_p)},
                    )
                    cycle_tokens += tok
                    barrier_passed = adv_report.strip().upper().startswith("PASS:")
                    self._emit_ui("tool_log_update", {"content": f"[RESEARCH C{cycle_num} | SLOW COOKER] Verdict: {'PASS' if barrier_passed else 'KILL'}"})
                else:
                    adv_report = "PASS: Adversary step disabled in preset."
                    barrier_passed = True

                # 3. Furnace / Formal Lean 4 Prover or Long-Form Deep-Dive Execution
                lean_code = ""
                lean_verified = False
                first_err_line = 0
                lean_diag = "Skipped: killed by Adversary." if not barrier_passed else "Not requested for preset."
                kv_rolled_back = False
                deep_dive_out = ""

                run_lean = barrier_passed and (require_lean or "```lean" in proposal.lower() or ("lean4_verify" in aud_executed_tools))
                tier2_ok, tier2_msg = check_access_tier(AccessTier.VERIFIED_COMPUTE, self.max_access_tier, self.app)
                if run_lean and not tier2_ok:
                    lean_diag = f"Lean skipped ({tier2_msg})"
                elif run_lean and tier2_ok:
                    active_model = getattr(self.app, "model", None) if self.app is not None else None
                    ckpt = self.kv_branch.save_branch_checkpoint(active_model, [{"role": "user", "content": proposal}], f"{session_id}_c{cycle_num}")
                    prover_prompt = (
                        f"Approved Sub-Claim:\n{proposal}\n\nAdversary Audit:\n{adv_report}\n\n"
                        f"Mathlib/Literature Context:\n{kb_ctx[:3000]}\n\nWrite a complete, sorry-free Lean 4 module."
                    )
                    for attempt in range(1, max_lean_retries + 1):
                        if self.hard_abort_event.is_set() or self.wrapup_interrupt_event.is_set() or cycle_tokens >= self.budget.max_tokens_per_cycle:
                            break
                        prover_out, _, tok = self._call_role("prover", prover_prompt, cycle_num)
                        cycle_tokens += tok
                        lean_code = self.lean.extract_lean_block(prover_out)
                        lean_verified, lean_diag, first_err_line = self.lean.verify(lean_code)
                        self._emit_ui("tool_log_update", {"content": f"[RESEARCH C{cycle_num} | FURNACE LEAN #{attempt}] verified={lean_verified} err_line={first_err_line}"})
                        if lean_verified:
                            self.ledger.update_gate_state(session_id, sandbox_turns_without_lean=0)
                            break
                        capped_diag = truncate_tool_output(lean_diag, self.budget.tool_output_token_cap)
                        prover_prompt = (
                            f"Attempt {attempt} compiler diagnostics (first error line {first_err_line}):\n{capped_diag}\n\n"
                            f"Previous Code:\n```lean4\n{lean_code}\n```\nRevise the proof tactics cleanly so every goal closes."
                        )
                    aborted = self.hard_abort_event.is_set() or self.wrapup_interrupt_event.is_set()
                    if lean_verified or aborted:
                        self.kv_branch._active_checkpoint = None
                    else:
                        cur_model = getattr(self.app, "model", None) if self.app is not None else None
                        rollback_model = active_model if (self.model_routing != "per_role" and cur_model is active_model) else None
                        self.kv_branch.rollback_branch_checkpoint(rollback_model, ckpt)
                        kv_rolled_back = True
                        self.ledger.log_dead_end(session_id, cycle_num, "lean_failed", f"{proposal[:220]} -> {lean_diag[:300]}")
                elif barrier_passed and is_long_form and cycle_tokens < self.budget.max_tokens_per_cycle and not self.hard_abort_event.is_set() and not self.wrapup_interrupt_event.is_set():
                    deep_dive_prompt = (
                        f"Campaign Preset: {preset_cfg['title']}\nProblem: {problem_title}\n"
                        f"Approved Angle / Section Plan:\n{proposal}\n\n"
                        f"Adversary Audit:\n{adv_report}\n\n"
                        f"Prior Synthesis:\n{active_digest}\n\n"
                        f"Literature / Context:\n{kb_ctx[:3000]}\n\n"
                        "Execute a thorough, concrete, evidence-backed long-form deep-dive section advancing this investigation."
                    )
                    deep_dive_out, _, tok = self._call_role(
                        "prover",
                        deep_dive_prompt,
                        cycle_num,
                        extra_sys=(
                            "Operate in Long-Form Deep-Dive Execution mode (Furnace): produce thorough, concrete, "
                            "evidence-backed technical prose, derivations, or structured analysis (Lean 4 code fence optional unless requested)."
                        ),
                    )
                    cycle_tokens += tok
                    lean_diag = "Long-form deep-dive section completed."
                elif not barrier_passed and not aud_missing_gate and not (aud_gate_enforced and not aud_executed_tools):
                    self.ledger.log_dead_end(session_id, cycle_num, "barrier_kill", adv_report[:400])

                statement_record = f"{proposal}\n\n### Deep-Dive Execution (Furnace)\n{deep_dive_out}" if deep_dive_out else proposal
                self.ledger.log_hypothesis(
                    session_id=session_id,
                    cycle_num=cycle_num,
                    campaign_preset=active_preset,
                    role="cycle_pipeline",
                    statement=statement_record,
                    thought_trace=prop_thought,
                    citations=citations,
                    barrier_status="PASS" if barrier_passed else "KILL",
                    barrier_report=adv_report[:2000],
                    lean_code=lean_code,
                    lean_verified=lean_verified,
                    lean_first_error_line=first_err_line,
                    lean_diagnostics=lean_diag,
                    kv_rolled_back=kv_rolled_back,
                    tokens_spent=cycle_tokens,
                )

                # 4. Bake / Meta-Synthesis (runs at all tiers for SQLite/RAM digest; SemanticVault write stays Tier 3 gated)
                trailing_kills = self.ledger.count_trailing_kills(session_id)
                hard_reset_due = (not barrier_passed) and (trailing_kills >= 3) and (trailing_kills % 3 == 0)
                if not self.hard_abort_event.is_set() and not self.wrapup_interrupt_event.is_set():
                    if hard_reset_due:
                        seed_query, seed_cats = self._select_hard_reset_seed_query(
                            active_preset, preset_cfg, problem_title, initial_goal, trailing_kills // 3
                        )
                        seed_lit = ""
                        if net_ok:
                            try:
                                papers = self.kb.fetch_arxiv(seed_query, max_results=4, categories=seed_cats)
                                if not papers and seed_cats:
                                    papers = self.kb.fetch_arxiv(seed_query, max_results=4)
                                if papers:
                                    self.kb.index_papers(papers)
                                    seed_kb_cache.clear()
                                    self.ledger.record_tool_execution(
                                        session_id,
                                        cycle_num,
                                        "arxiv_eccc_fetch",
                                        json.dumps({"query": seed_query, "source": "hard_reset_seed"}, sort_keys=True),
                                        seed_query,
                                        f"HARD_RESET seed ({len(papers)} papers)",
                                        is_error=False,
                                    )
                                    seed_lit = "[LIVE ARXIV HARD-RESET SEED]:\n" + "\n".join(
                                        f"- [{p['source_id']}] {p['title']} ({p['published']}): {p['summary'][:320]}"
                                        for p in papers
                                    )
                            except Exception:
                                seed_lit = ""
                        if not seed_lit:
                            seed_lit = self.kb.query_all(seed_query, app=self.app, allow_live_fetch=False, categories=seed_cats)
                        self.ledger.update_gate_state(
                            session_id,
                            awaiting_post_reset_arxiv=(1 if can_fetch_arxiv else 0),
                            sandbox_turns_without_lean=0,
                            last_reset_cycle=cycle_num,
                        )
                        tool_ledger_blk = self.ledger.format_tool_and_syntax_ledger(session_id)
                        with self.ledger._connect() as conn:
                            dead_rows = conn.execute(
                                "SELECT cycle_num, reason, substr(summary, 1, 180) AS summary FROM dead_ends WHERE session_id = ? ORDER BY dead_id DESC LIMIT 6",
                                (session_id,),
                            ).fetchall()
                        dead_blk = "\n".join(f"- [C{r['cycle_num']} | {r['reason']}] {r['summary']}" for r in reversed(dead_rows)) or "None."
                        reset_msg = (
                            f"[RESEARCH C{cycle_num} | BAKE HARD_RESET] {trailing_kills} consecutive KILLs -> "
                            f"Wiping Active Lean State & premise (preserving Tool & Syntax Ledger); re-seeding from '{seed_query}'."
                        )
                        self._emit_ui("log_update", {"content": f"\n{reset_msg}\n"})
                        self._emit_ui("tool_log_update", {"content": reset_msg})
                        hard_reset_prompt = (
                            f"HARD_RESET TRIGGERED ({trailing_kills} consecutive KILLs).\n"
                            f"Fresh Seed Query: {seed_query}\n\n"
                            f"Fresh Grounded Seed Literature:\n{truncate_tool_output(seed_lit, self.budget.tool_output_token_cap)}\n\n"
                            f"{tool_ledger_blk}\n\n"
                            f"Dead-End Graveyard (FORBIDDEN — do NOT repeat):\n{dead_blk}\n\n"
                            "Emit a clean 5-bucket digest starting strictly with `HARD_RESET:`. "
                            "Wipe Active Lean State to a clean slate, discard all prior unverified/drifted premises, "
                            "preserve the Tool & Syntax Ledger constraints above, and set Next Concrete Sub-Lemma to an "
                            "immediate `arxiv_eccc_fetch(...)` Turn-1 refresh followed by `exact_circuit_sandbox(...)` -> `lean4_verify(...)`."
                        )
                        hard_reset_sys = (
                            "Start strictly with `HARD_RESET:`. Discard prior drifted premises completely while preserving "
                            "Tool & Syntax Ledger constraints, and anchor the reset digest to the fresh seed literature and concrete tool calls."
                        )
                        active_digest, _, tok = self._call_role("synthesizer", hard_reset_prompt, cycle_num, extra_sys=hard_reset_sys)
                        if not active_digest.strip().upper().startswith("HARD_RESET:"):
                            active_digest = "HARD_RESET:\n" + active_digest.strip()
                        active_digest = ResearchStateLedger.attach_tool_ledger_block(active_digest, tool_ledger_blk)
                        cycle_tokens += tok
                        self._compact_into_semantic_vault(active_digest, session_id)
                    elif cycle_tokens < self.budget.max_tokens_per_cycle:
                        tool_ledger_blk = self.ledger.format_tool_and_syntax_ledger(session_id)
                        clean_prior_digest = ResearchStateLedger.strip_tool_ledger_block(active_digest)
                        synth_prompt = (
                            f"Prior Digest:\n{clean_prior_digest}\n\n"
                            f"{tool_ledger_blk}\n\n"
                            f"Cycle {cycle_num} Claim:\n{proposal}\n\n"
                            + (f"Furnace Deep-Dive Output:\n{deep_dive_out[:3500]}\n\n" if deep_dive_out else "")
                            + f"Adversary:\n{adv_report}\n\nLean Verified: {lean_verified}\nDiagnostics:\n{lean_diag[:2500]}"
                        )
                        synth_extra = (
                            "Maintain a rich Cumulative Long-Form Deep-Dive Synthesis across cycles: preserve concrete findings, "
                            "completed sections, citations, dead ends, and the exact next frontier to investigate."
                            if is_long_form
                            else ""
                        )
                        active_digest, _, tok = self._call_role("synthesizer", synth_prompt, cycle_num, extra_sys=synth_extra)
                        active_digest = ResearchStateLedger.attach_tool_ledger_block(active_digest, tool_ledger_blk)
                        cycle_tokens += tok
                        self._compact_into_semantic_vault(active_digest, session_id)

                session_tokens += cycle_tokens
                self.ledger.update_session(
                    session_id,
                    status="running",
                    cycle_count=cycle_num,
                    tokens_delta=cycle_tokens,
                    compacted_digest=active_digest,
                )
                if callable(self.on_token_update):
                    try:
                        self.on_token_update(session_tokens, self.budget.max_session_tokens)
                    except Exception:
                        pass

                if self.autonomy_mode == AutonomyMode.MANUAL or (self.autonomy_mode == AutonomyMode.SEMI_AUTO and lean_verified):
                    self.ledger.update_session(session_id, status="awaiting_human_review")
                    return {
                        "status": "awaiting_human_review",
                        "cycle": cycle_num,
                        "lean_verified": lean_verified,
                        "tokens_used": session_tokens,
                    }

            self.ledger.update_session(session_id, status="completed_batch")
            return {"status": "completed_batch", "cycle": cycle_num, "tokens_used": session_tokens}
        finally:
            self.is_running = False
            self._emit_ui("subagent_status", {"active": False})
            self._emit_ui("research_lifecycle", {"running": False, "session_id": session_id})
