# Training Station/crucible/research_trajectory_harvester.py
r"""
Compartmentalized Tangent 4 Harvester (Training Station Only).

Strict compartmentalization:
- Zero imports from `System/`
- Never invoked from `System/`
- Reads `S:\LLM\M Data\research_state.db` in read-only SQLite URI mode (`?mode=ro`)
- Exports SFT error-repair pairs, DPO barrier preference pairs, and GRPO prompts + deterministic Lean 4 reward shaping.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_STATE_DB = r"S:\LLM\M Data\research_state.db"
STATION_DIR = Path(__file__).resolve().parents[1]
DEFAULT_EXPORT_DIR = STATION_DIR / "staging_datasets" / "research"

_FORBIDDEN_CHEAT_RES = (
    re.compile(r"\bsorry\b"),
    re.compile(r"\badmit\b"),
    re.compile(r"^\s*axiom\b", re.MULTILINE),
    re.compile(r"\bunsafe\b"),
)


def _strip_lean_comments(code: str) -> str:
    out: List[str] = []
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


def compute_lean_grpo_partial_cap(
    step: int,
    total_steps: int,
    start_cap: float = 0.35,
    end_cap: float = 0.15,
    anneal_fraction: float = 0.45,
) -> float:
    """Linearly anneal Lean 4 partial-reward ceiling from start_cap -> end_cap over first anneal_fraction of steps."""
    if total_steps <= 0 or anneal_fraction <= 0.0:
        return round(float(end_cap), 4)
    anneal_steps = max(1.0, float(total_steps) * float(anneal_fraction))
    t = min(1.0, max(0.0, float(step) / anneal_steps))
    return round(float(start_cap) + (float(end_cap) - float(start_cap)) * t, 4)


def compute_lean_grpo_reward(
    lean_code: str,
    returncode: int,
    diagnostics: str,
    *,
    partial_cap: float = 0.35,
    step: Optional[int] = None,
    total_steps: Optional[int] = None,
    partial_start: float = 0.35,
    partial_end: float = 0.15,
    anneal_fraction: float = 0.45,
) -> float:
    """
    Deterministic, zero-noise GRPO reward oracle for Lean 4 verification trajectories:
    - +1.0 for sorry-free zero-error verified proofs
    - -0.5 for cheat attempts (`sorry`, `admit`, `axiom`, `unsafe`) or empty code
    - Shaped partial reward in [0.05, cap] based on how deep the first compiler error occurs
      (cap defaults to 0.35, or linearly anneals partial_start -> partial_end over anneal_fraction when step/total_steps given)
    """
    if not lean_code or not lean_code.strip():
        return -0.5
    stripped = _strip_lean_comments(lean_code)
    if any(pat.search(stripped) for pat in _FORBIDDEN_CHEAT_RES):
        return -0.5

    has_error = (returncode != 0) or bool(re.search(r":\d+:\d+:\s*error:", diagnostics or "", re.IGNORECASE))
    if not has_error:
        return 1.0

    m_line = re.search(r":(\d+):\d+:\s*error:", diagnostics or "", re.IGNORECASE)
    first_err_line = int(m_line.group(1)) if m_line else 1
    total_lines = max(1, len(lean_code.splitlines()))
    progress = min(1.0, max(0.0, (first_err_line - 1) / total_lines))
    cap = (
        compute_lean_grpo_partial_cap(step, total_steps, start_cap=partial_start, end_cap=partial_end, anneal_fraction=anneal_fraction)
        if (step is not None and total_steps is not None)
        else float(partial_cap)
    )
    floor = min(0.05, cap)
    return round(floor + max(0.0, cap - floor) * progress, 4)


def export_research_trajectories(
    db_path: str = DEFAULT_STATE_DB,
    export_dir: str | Path = DEFAULT_EXPORT_DIR,
) -> Dict[str, int]:
    """Reads `research_state.db` read-only and exports SFT, DPO, and GRPO JSONL datasets."""
    out_dir = Path(export_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not os.path.isfile(db_path):
        return {"sft_lean_repairs": 0, "dpo_barrier_pairs": 0, "grpo_lean_prompts": 0}

    uri = f"file:{Path(db_path).as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT hyp_id, session_id, cycle_num, campaign_preset, statement,
                   barrier_status, barrier_report, lean_code, lean_verified,
                   lean_first_error_line, lean_diagnostics
            FROM hypotheses
            ORDER BY created_at ASC
            """
        ).fetchall()
    finally:
        conn.close()

    sft_rows: List[Dict[str, Any]] = []
    dpo_rows: List[Dict[str, Any]] = []
    grpo_rows: List[Dict[str, Any]] = []

    passed_by_session: Dict[str, List[sqlite3.Row]] = {}
    killed_by_session: Dict[str, List[sqlite3.Row]] = {}

    for r in rows:
        sid = str(r["session_id"])
        if str(r["barrier_status"]).upper() == "PASS":
            passed_by_session.setdefault(sid, []).append(r)
        elif str(r["barrier_status"]).upper() == "KILL":
            killed_by_session.setdefault(sid, []).append(r)

        lean_code = str(r["lean_code"] or "").strip()
        if int(r["lean_verified"] or 0) == 1 and lean_code:
            sft_rows.append({
                "messages": [
                    {"role": "system", "content": "Formalize the approved sub-lemma in valid Lean 4 using Mathlib4."},
                    {"role": "user", "content": str(r["statement"])},
                    {"role": "assistant", "content": f"```lean4\n{lean_code}\n```"},
                ],
                "meta": {"hyp_id": r["hyp_id"], "preset": r["campaign_preset"]},
            })
        if str(r["statement"] or "").strip():
            grpo_rows.append({
                "prompt": str(r["statement"]),
                "hyp_id": r["hyp_id"],
                "prior_verified": int(r["lean_verified"] or 0),
                "prior_first_error_line": int(r["lean_first_error_line"] or 0),
            })

    for sid, kills in killed_by_session.items():
        passes = passed_by_session.get(sid, [])
        if not passes:
            continue
        for idx, k_row in enumerate(kills):
            p_row = passes[idx % len(passes)]
            dpo_rows.append({
                "prompt": f"Propose a non-barrier-blocked sub-lemma for session '{sid}' ({p_row['campaign_preset']}).",
                "chosen": str(p_row["statement"]),
                "rejected": str(k_row["statement"]),
                "kill_reason": str(k_row["barrier_report"] or "")[:400],
            })

    def _write_jsonl(filename: str, items: List[Dict[str, Any]]) -> None:
        with open(out_dir / filename, "w", encoding="utf-8") as fp:
            for item in items:
                fp.write(json.dumps(item, ensure_ascii=False) + "\n")

    _write_jsonl("sft_lean_repairs.jsonl", sft_rows)
    _write_jsonl("dpo_barrier_pairs.jsonl", dpo_rows)
    _write_jsonl("grpo_lean_prompts.jsonl", grpo_rows)

    return {
        "sft_lean_repairs": len(sft_rows),
        "dpo_barrier_pairs": len(dpo_rows),
        "grpo_lean_prompts": len(grpo_rows),
    }


if __name__ == "__main__":
    counts = export_research_trajectories()
    print("[RESEARCH HARVESTER]", json.dumps(counts))
