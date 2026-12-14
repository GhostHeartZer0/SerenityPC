# System/expert_workflow.py
"""Canonical orchestration taxonomy + ExPERT 5-stage workflow (single source of truth).

SerenityPC owns this module; SerenityDev (serenity_core/orchestrator/autonomy.py)
optionally loads it via SERENITY_TAXONOMY_PATH to stay DRY across both systems.

FOUR ORTHOGONAL AXES — never entangle them:
  persona    = voice / identity            (Lvl 0-7, serenity_resources.PERSONA_PROMPTS)
  autonomy   = heat / loop budget          (Lvl 0-7, AUTONOMY_LEVEL_SPECS)
  permission = tool safety                 (4 strings, PERMISSION_LEVEL_SPECS)
  workflow   = stage discipline            (ExPERT, WORKFLOW_STAGES below)

Deep Cook is NOT a separate stage machine: it is the ExPERT workflow running under
autonomy 7 with an unbounded loop budget and auto-continue. The legacy 4-phase list
(analyze/thought/draft/refine) maps 1:1 onto ExPERT stages; ExPERT adds the Test gate.

PERSONA LOCK: CORE_OUTPUT_CONTRACT and WORKFLOW_STAGES are structural. Edits to
persona prompt text (serenity_resources.PERSONA_PROMPTS) require explicit approval.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

SCHEMA_VERSION = "1.0"

#-----------
# Axis 2: autonomy / heat (loop budget). Mirrors SerenityDev AUTONOMY_LEVEL_SPECS.
#-----------
AUTONOMY_LEVEL_SPECS: Dict[int, Dict[str, Any]] = {
    0: {"level": 0, "name": "OBSERVE MODE", "allow_writes": False, "allow_commands": False,
        "max_loops": 6, "guidance": "Strictly read-only exploration. File writes and terminal commands are disabled."},
    1: {"level": 1, "name": "BURN MODE", "allow_writes": True, "allow_commands": False,
        "max_loops": 8, "guidance": "Rapid, minimal, high-velocity pass; strip excess overhead. Terminal commands disabled."},
    2: {"level": 2, "name": "SIMMER MODE", "allow_writes": True, "allow_commands": False,
        "max_loops": 12, "guidance": "Pinpoint fact retrieval, clean edits, strict scope discipline. Terminal commands disabled."},
    3: {"level": 3, "name": "BAKE MODE", "allow_writes": True, "allow_commands": True,
        "max_loops": 16, "guidance": "Structured multi-phase progression, clean edits, and verified command execution."},
    4: {"level": 4, "name": "SLOW COOKER MODE", "allow_writes": True, "allow_commands": True,
        "max_loops": 25, "guidance": "Patient, steady weighing of underlying architecture, nuance, and observed facts."},
    5: {"level": 5, "name": "FURNACE MODE", "allow_writes": True, "allow_commands": True,
        "max_loops": 40, "guidance": "Maximum-heat technical deduction and rigorous test/build verification."},
    6: {"level": 6, "name": "TRANSCENDENT MODE", "allow_writes": True, "allow_commands": True,
        "max_loops": 75, "guidance": "Holistic cross-level synthesis integrating speed, search, structure, and multi-worker delegation."},
    7: {"level": 7, "name": "DEEP COOK", "allow_writes": True, "allow_commands": True,
        "max_loops": 1000, "guidance": "Full autonomous multi-cycle ExPERT execution with exhaustive verification until completion."},
}

#-----------
# Axis 3: permission (tool safety).
#-----------
PERMISSION_LEVEL_SPECS: Dict[str, Dict[str, Any]] = {
    "read_only": {"id": "read_only", "label": "Read-Only (Observe)",
                  "allow_writes": False, "allow_commands": False, "ask_commands": False,
                  "max_loops": 8, "guidance": "Strictly read-only exploration. File writes and terminal commands are disabled."},
    "edit": {"id": "edit", "label": "Edit Files (No Commands)",
             "allow_writes": True, "allow_commands": False, "ask_commands": False,
             "max_loops": 20, "guidance": "Scoped file inspection and edits enabled. Terminal command execution is disabled."},
    "ask_command": {"id": "ask_command", "label": "Ask Before Commands",
                    "allow_writes": True, "allow_commands": True, "ask_commands": True,
                    "max_loops": 30, "guidance": "File edits enabled; non-allowlisted terminal commands require interactive user approval."},
    "full_auto": {"id": "full_auto", "label": "Full Auto",
                  "allow_writes": True, "allow_commands": True, "ask_commands": False,
                  "max_loops": 100, "guidance": "Autonomous file edits and safe command execution enabled until task completion."},
}

#-----------
# Axis 4: workflow — ExPERT 5-stage discipline (CANONICAL).
#-----------
WORKFLOW_STAGES: List[Dict[str, str]] = [
    {"id": "examine", "label": "Examine",
     "detail": "Inspect relevant files, symbols, and logs first (`read_file`, `grep_search`, `semantic_search`). Do not call `create_or_update_plan` before gathering evidence."},
    {"id": "plan", "label": "Plan",
     "detail": "Call `create_or_update_plan` with concrete file-anchored steps, edge cases, and dependencies grounded in observed code."},
    {"id": "execute", "label": "Execute",
     "detail": "Apply minimal clean changes directly or via W1-W4 workers following the active plan."},
    {"id": "refine", "label": "Refine",
     "detail": "Check LSP diagnostics, edge cases, and diffs; iteratively refine until clean."},
    {"id": "test", "label": "Test",
     "detail": "Run targeted tests/builds and summarize verified results. No answer is final until the Test gate passes."},
]

STAGE_ORDER: Tuple[str, ...] = tuple(s["id"] for s in WORKFLOW_STAGES)

# Legacy Deep Cook 4-phase list -> canonical ExPERT stage ids (back-compat shim).
DEEP_COOK_PHASE_TO_EXPERT: Dict[str, str] = {
    "analyze": "examine",
    "thought": "plan",
    "cycle": "plan",
    "draft": "execute",
    "refine": "refine",
    "assessment": "refine",
    "critique": "test",
    "test": "test",
}


def clamp_autonomy_level(level: Any) -> int:
    try:
        return max(0, min(7, int(level)))
    except Exception:
        return 3


def get_autonomy_spec(level: Any) -> Dict[str, Any]:
    return dict(AUTONOMY_LEVEL_SPECS[clamp_autonomy_level(level)])


def normalize_permission_level(val: Any) -> str:
    """Normalize string permission level or legacy int autonomy level (0-7)."""
    if isinstance(val, str):
        cleaned = val.strip().lower()
        if cleaned in PERMISSION_LEVEL_SPECS:
            return cleaned
        if cleaned.isdigit():
            val = int(cleaned)
    try:
        lvl = int(val)
        if lvl <= 0:
            return "read_only"
        if lvl <= 2:
            return "edit"
        if lvl <= 4:
            return "ask_command"
        return "full_auto"
    except Exception:
        return "ask_command"


def get_permission_spec(val: Any) -> Dict[str, Any]:
    return dict(PERMISSION_LEVEL_SPECS[normalize_permission_level(val)])


def resolve_role(autonomy: Any = 3, permission: Any = None) -> Dict[str, Any]:
    """Canonical role derivation: ONE (autonomy, permission) pair -> full spec bundle.

    Single source of truth for the C2 axis-entanglement fix: never overload a
    persona level with autonomy semantics; derive the bundle explicitly.
    """
    lvl = clamp_autonomy_level(autonomy)
    perm_id = normalize_permission_level(permission if permission is not None else lvl)
    return {
        "autonomy_level": lvl,
        "autonomy": dict(AUTONOMY_LEVEL_SPECS[lvl]),
        "permission_id": perm_id,
        "permission": dict(PERMISSION_LEVEL_SPECS[perm_id]),
        "workflow": "expert",
        "stages": list(WORKFLOW_STAGES),
    }


def format_workflow_guidance(enabled: bool) -> str:
    """Return the ExPERT 5-stage prompt directive when the workflow is enabled."""
    if not enabled:
        return ""
    lines = ["Optional ExPERT 5-Stage Workflow Enabled (Examine -> Plan -> Execute -> Refine -> Test):"]
    for idx, st in enumerate(WORKFLOW_STAGES, start=1):
        lines.append(f"{idx}. {st['label']}: {st['detail']}")
    lines.append("Rule: Stage 1 (Examine) MUST complete before `create_or_update_plan`: evidence first, plan second.")
    lines.append("Rule: The Test gate is mandatory — no answer is final until verified results are summarized.")
    return "\n".join(lines)


#-----------
# Shared output contract (DRY — referenced by composed prompts; never restated inline).
#-----------
CORE_OUTPUT_CONTRACT = (
    "Output contract: no decorative emojis, no preamble or sign-off, no raw thought-channel tags, "
    "exact full verbatim paths (never '...'), immediate tool calls without announcing permission, "
    "and no stall phrases ('stand by', 'running in background')."
)

# ExPERT Test-gate directive injected into Deep Cook when expert workflow is enabled.
DEEP_COOK_TEST_DIRECTIVE = (
    "Phase: TEST (ExPERT gate 5/5). Verify the final answer against the original request using "
    "concrete evidence: re-run the decisive tool call or read the load-bearing file if any claim is "
    "unverified. Output ONLY: [TEST: PASS] or [TEST: FAIL] plus at most 3 lines naming exact "
    "unverified claims, failing checks, and the minimal fix. Never emit generic 'all good' text."
)

# ExPERT stage directive injected per Deep Cook phase when expert workflow is enabled.
EXPERT_STAGE_DIRECTIVES: Dict[str, str] = {
    "examine": "ExPERT stage EXAMINE (1/5): gather evidence with real tool calls before any plan is written.",
    "plan": "ExPERT stage PLAN (2/5): every step must be anchored to files/facts already observed via tools.",
    "execute": "ExPERT stage EXECUTE (3/5): apply only the assigned step; do not re-plan or re-run executed tools.",
    "refine": "ExPERT stage REFINE (4/5): reconcile findings against the request; name residual gaps exactly.",
    "test": "ExPERT stage TEST (5/5): verify with evidence before the answer is considered final.",
}


def get_expert_stage_directive(phase_key: str) -> str:
    stage_id = DEEP_COOK_PHASE_TO_EXPERT.get(str(phase_key or "").strip().lower())
    if not stage_id:
        return ""
    return EXPERT_STAGE_DIRECTIVES.get(stage_id, "")


def stage_index(stage_id: str) -> int:
    try:
        return STAGE_ORDER.index(str(stage_id).strip().lower())
    except ValueError:
        return -1


#-----------
# Axis 5: fan-out / coordination law. Distilled from the verified native-swarm
# harness skills (provenance below). Orthogonal to axes 2-4: this governs WHEN
# and HOW MUCH to parallelize, never voice, heat, or tool safety.
#-----------
SWARM_PROVENANCE: Dict[str, Dict[str, Any]] = {
    "native_swarm": {"path": r"F:\agsw\agsw\native_swarm\SKILL.md",
                     "bytes": 20850, "sha256_16": "9193e18e748c351b"},
    "native_swarm_coordination": {"path": r"F:\agsw\agsw\native_swarm_coordination\SKILL.md",
 "bytes": 24288, "sha256_16": "8a71169b54d82d20"},
    "swarm_monitor": {"path": r"F:\agsw\agsw\swarm_monitor\SKILL.md",
                      "bytes": 5897, "sha256_16": "462cd202225cb08e"},
    "swarm_narrator": {"path": r"F:\agsw\agsw\swarm_narrator\SKILL.md",
                       "bytes": 11674, "sha256_16": "beb1c6b476ca499a"},
    "swarm_pane": {"path": r"F:\agsw\agsw\swarm_pane\SKILL.md",
                   "bytes": 2066, "sha256_16": "64d9281a62c2568a"},
}

# Sizing law: default to a single pass. Parallelize only on genuinely disjoint work.
FANOUT_LAW: Dict[str, Any] = {
    "default_slices": 1,
    "min_slices_for_parallel": 2,
    "max_slices_without_channels": 8,
    "verifier_per_authors": (3, 4),
    "owner_per_deliverable": True,
    "solo_readonly_probe_before_authors": False,
}

ROLE_DISJOINTNESS: Dict[str, str] = {
    "author": "owns its slice end to end: discovery, edit, test. Never edits another author's paths.",
    "verifier": "reports defects by exact path and never edits product files; deletes temp check scripts.",
    "integrator": "lands verified slices into the live build; never re-implements slice logic.",
    "narrator": "writes status artifacts only; never posts, never edits code, never answers the user.",
    "monitor": "never does the work; posts at most one message per tick, to one named member.",
    "coordinator": "reads, judges, dispatches. Implementation by the coordinator is an unwatched swarm.",
}

# Stall predicate, verbatim semantics: every live member except the monitor is
# idle AND the job is unfinished. One member `working` => NOT a stall.
STALL_PREDICATE = ("stalled = all(live_members - {monitor}) in {'waiting','stopped'} "
                   "and not job_done; any member 'working' => not stalled")

BRIEF_CONTRACT: Tuple[str, ...] = (
    "owned_paths", "off_limits_paths", "non_obvious_knowns", "done_bar", "shared_interface",
)

def size_delegation(n_slices: Any = 1, coupled: bool = False) -> Dict[str, Any]:
    """Resolve fan-out: slices, verifiers, and whether parallelism is warranted at all."""
    try:
        n = max(1, int(n_slices))
    except Exception:
        n = 1
    if coupled or n < FANOUT_LAW["min_slices_for_parallel"]:
        return {"slices": 1, "verifiers": 0, "parallel": False,
                "rationale": "coupled or single-artifact work: one owner, no fan-out overhead"}
    lo, hi = FANOUT_LAW["verifier_per_authors"]
    verifiers = max(1, -(-n // hi)) if n >= hi * 2 else 0
    return {"slices": n, "verifiers": verifiers, "parallel": True,
            "channels": n > FANOUT_LAW["max_slices_without_channels"],
            "rationale": f"{n} disjoint slices; verifier ratio 1:{hi}"}

FANOUT_RULE_TEXT = (
    "Fan-out law: delegate only when the work splits into genuinely independent slices with disjoint "
    "owned paths; otherwise answer in one pass. Never run two subagents on the same artifact, and a "
    "verifier subagent reports defects by exact path - it never edits product files. Every brief must "
    "state owned paths, off-limits paths, non-obvious knowns, and the done bar; cite prior findings by "
    "id instead of restating them."
)

def format_fanout_guidance(enabled: bool) -> str:
    if not enabled:
        return ""
    parts = [FANOUT_RULE_TEXT, "Sizing: " + str(size_delegation(1))]
    parts.append("Roles: " + "; ".join(f"{k} - {v}" for k, v in ROLE_DISJOINTNESS.items()))
    parts.append("Stall: " + STALL_PREDICATE)
    return "\n".join(parts)
