# System/autonomy_core.py
"""
Core Autonomy Policy, Token Budget & Long-Horizon llama.cpp Guards,
KV-Cache Branch Checkpointing (T1), Fence-Scoped Logit Guard (T2),
and Layered Level/Role Profile Management (Levels 1-6 + Separate Cecilia Lock + Research Roles).
"""

from __future__ import annotations

import ast
import copy
import json
import os
import re
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


def _resolve_extended_storage_root() -> str:
    """Env override -> legacy S: drive (if present) -> workspace-local System/research."""
    env_root = str(os.environ.get("SERENITY_EXTENDED_ARCHIVE_DIR") or "").strip()
    if env_root:
        return env_root
    legacy_root = r"S:\LLM\M Data"
    if os.path.isdir(legacy_root):
        return legacy_root
    workspace_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(workspace_root, "System", "research")


EXTENDED_STORAGE_ROOT = _resolve_extended_storage_root()
DEFAULT_RESEARCH_STATE_DB = os.path.join(EXTENDED_STORAGE_ROOT, "research_state.db")
DEFAULT_KNOWLEDGE_FTS5_DB = os.path.join(EXTENDED_STORAGE_ROOT, "research_knowledge_fts5.db")
DEFAULT_LEAN_PROJECT_DIR = os.path.join(EXTENDED_STORAGE_ROOT, "lean_formalizer")
DEFAULT_ELAN_HOME = os.path.join(EXTENDED_STORAGE_ROOT, "elan")
DEFAULT_XDG_CACHE_HOME = os.path.join(EXTENDED_STORAGE_ROOT, "cache")
DEFAULT_KV_SNAPSHOTS_DIR = os.path.join(EXTENDED_STORAGE_ROOT, "kv_snapshots")


class AccessTier(IntEnum):
    """Six-tier permission matrix (0 legacy read-only; 1-5 active LES009 security levels)."""

    READ_ONLY = 0              # Legacy read-only: local inference + Kiwix ZIM + FTS5 KB
    SANDBOXED_STRICT = 1       # Level 1: Sandboxed strict; allow harmless only, verify paths, ask non-allowlisted
    SANDBOXED_LOW_RISK = 2     # Level 2: Sandboxed capable; allow harmless & low-risk calls
    GUARDED_MEDIUM_ASK = 3     # Level 3: Allow harmless/low-risk; ask permission for medium/high-risk calls
    AUTO_ASK_HIGH_RISK = 4     # Level 4: Auto-approve all except ACTUAL high-risk calls (ask first)
    UNRESTRICTED_AUTONOMY = 5  # Level 5: True uninterrupted autonomy; no pop-ups, no stalls, no timeouts

    # Backward-compatible aliases (existing configs, presets, and tests keep working)
    RESEARCH_NET = 1
    VERIFIED_COMPUTE = 2
    ORCHESTRATOR_MCP = 3
    AUTONOMOUS_SYS = 4


SECURITY_LEVEL_DESCRIPTIONS: Dict[int, str] = {
    1: "Level 1 - Sandboxed Strict: allows obviously harmless ops, verifies paths, asks for non-allowlisted/workspace reads.",
    2: "Level 2 - Sandboxed Capable: allows harmless & low-risk ops inside permitted roots; asks for medium/high-risk.",
    3: "Level 3 - Guarded: auto-allows harmless & low-risk; prompts for medium-risk and high-risk tool calls.",
    4: "Level 4 - Auto (Ask High-Risk): auto-allows all except ACTUAL high-risk tool calls/commands.",
    5: "Level 5 - Unrestricted Autonomy: NO pop-ups, NO stalls, NO timeout auto-denials. Full uninterrupted execution.",
}


class AutonomyMode:
    MANUAL = "manual"
    SEMI_AUTO = "semi_auto"
    FULL_AUTO = "full_auto"
    ALL = (MANUAL, SEMI_AUTO, FULL_AUTO)


DMN_MODES: Tuple[str, ...] = ("off", "dmn", "research")

DMN_DEPTH_PRESETS: Dict[str, Dict[str, Any]] = {
    "light": {
        "dmn_step_workspace_peek": True,
        "dmn_step_llm_distill": False,
        "dmn_step_consolidate": False,
        "dmn_consolidation_passes": 1,
        "dmn_step_dream_harvest": False,
    },
    "standard": {
        "dmn_step_workspace_peek": True,
        "dmn_step_llm_distill": True,
        "dmn_step_consolidate": True,
        "dmn_consolidation_passes": 2,
        "dmn_step_dream_harvest": False,
    },
    "deep": {
        "dmn_step_workspace_peek": True,
        "dmn_step_llm_distill": True,
        "dmn_step_consolidate": True,
        "dmn_consolidation_passes": 3,
        "dmn_step_dream_harvest": True,
    },
}


def normalize_dmn_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize DMN 3-way mode ('off'|'dmn'|'research'), depth, and step toggles in-place."""
    if not isinstance(cfg, dict):
        return {}
    raw_mode = str(cfg.get("dmn_mode", "dmn") or "dmn").strip().lower()
    if raw_mode == "closed_loop":
        cfg["dmn_mode"] = "dmn"
        cfg["dmn_enabled"] = True
        cfg["dmn_step_closed_loop"] = True
    elif raw_mode == "simmer":
        cfg["dmn_mode"] = "dmn"
    elif raw_mode == "off" or cfg.get("dmn_enabled", True) is False:
        cfg["dmn_mode"] = "off"
        cfg["dmn_enabled"] = False
    elif raw_mode not in ("dmn", "research"):
        cfg["dmn_mode"] = "dmn"
        cfg["dmn_enabled"] = True
    else:
        cfg["dmn_mode"] = raw_mode
    if cfg["dmn_mode"] != "off":
        cfg["dmn_enabled"] = True

    depth = str(cfg.get("dmn_depth", "standard") or "standard").strip().lower()
    if depth not in DMN_DEPTH_PRESETS:
        depth = "standard"
    cfg["dmn_depth"] = depth

    preset = DMN_DEPTH_PRESETS[depth]
    for k, v in preset.items():
        if k not in cfg:
            cfg[k] = v
    try:
        passes = int(cfg.get("dmn_consolidation_passes", preset["dmn_consolidation_passes"]) or 2)
    except (TypeError, ValueError):
        passes = int(preset["dmn_consolidation_passes"])
    cfg["dmn_consolidation_passes"] = max(1, min(4, passes))
    cfg.setdefault("dmn_step_closed_loop", False)
    cfg["dmn_step_closed_loop"] = bool(cfg["dmn_step_closed_loop"])
    cfg.setdefault("dmn_skip_unchanged", True)
    cfg["dmn_skip_unchanged"] = bool(cfg["dmn_skip_unchanged"])
    return cfg


def apply_dmn_depth_preset(cfg: Dict[str, Any], depth: str) -> Dict[str, Any]:
    """Apply a DMN depth preset without altering the opt-in closed-loop training flag."""
    if not isinstance(cfg, dict):
        return {}
    clean = str(depth or "standard").strip().lower()
    if clean not in DMN_DEPTH_PRESETS:
        clean = "standard"
    cfg["dmn_depth"] = clean
    for k, v in DMN_DEPTH_PRESETS[clean].items():
        cfg[k] = v
    return cfg


DEFAULT_AUTONOMY_CONFIG: Dict[str, Any] = {
    "autonomy_mode": AutonomyMode.SEMI_AUTO,
    "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
    "research_preset": "generic",
    "research_model_routing": "shared_active",  # shared_active | per_role
    "research_role_tiers": {},
    "max_tokens_per_step": 4096,
    "max_tokens_per_cycle": 32000,
    "max_session_tokens": 250000,
    "tool_output_token_cap": 3072,
    "compact_trigger_pct": 80,
    "allow_cecilia_prompt_override": False,     # Strictly OFF by default
    "active_custom_level": "6",
    "active_research_role": "prover",
    "research_state_db": DEFAULT_RESEARCH_STATE_DB,
    "research_knowledge_db": DEFAULT_KNOWLEDGE_FTS5_DB,
    "lean_project_dir": DEFAULT_LEAN_PROJECT_DIR,
}


DEEP_COOK_LEVEL_MODES: Dict[int, Tuple[str, str]] = {
    1: ("BURN MODE", "Rapid, minimal, high-velocity pass; strip all excess overhead."),
    2: ("SIMMER MODE", "Pinpoint fact retrieval, clean summarization, and strict scope discipline."),
    3: ("BAKE MODE", "Structured multi-phase progression and clean architectural organization."),
    4: ("SLOW COOKER MODE", "Patient, steady weighing of underlying intent, nuance, and observed facts."),
    5: ("FURNACE MODE", "Maximum-heat technical deduction and rigorous evidence verification."),
    6: ("TRANSCENDENT MODE", "Holistic cross-level synthesis integrating speed, search, structure, nuance, and rigor."),
    7: ("CECILIA • DEEP COOK", "Incisive, unflinching analytical edge cutting straight through fluff to hidden truths."),
}


RESEARCH_ROLE_COOK_MAP: Dict[str, Tuple[str, int, str]] = {
    "auditor": ("Simmer", 2, "Literature & Fact Gatherer"),
    "adversary": ("Slow Cooker", 4, "Flaw & Barrier Adversary"),
    "prover": ("Furnace", 5, "Deep-Dive Executor & Prover"),
    "synthesizer": ("Bake", 3, "Long-Form Structure & Digest"),
}


def get_deep_cook_level_info(level: Any) -> Tuple[str, str]:
    """Returns (mode_title, intensity_guidance) for the selected persona level (1..7)."""
    try:
        lvl = int(level)
    except Exception:
        lvl = 6
    lvl = max(1, min(7, lvl))
    return DEEP_COOK_LEVEL_MODES[lvl]


def get_role_cook_stage(role_id: str, fallback_label: str = "") -> Tuple[str, int, str]:
    """Maps a research subagent role to its separate Deep Cook stage (stage_name, stage_lvl, stage_desc)."""
    key = str(role_id or "").strip().lower()
    if key in RESEARCH_ROLE_COOK_MAP:
        return RESEARCH_ROLE_COOK_MAP[key]
    return ("Custom Cook", 3, fallback_label or (role_id.title() if role_id else "Custom Role"))


@dataclass
class TokenBudgetConfig:
    """Explicit n_ctx reserves and runaway circuit breakers."""

    n_ctx: int = 32768
    keep_tokens: int = 3072
    max_tokens_per_step: int = 4096
    max_tokens_per_cycle: int = 32000
    max_session_tokens: int = 250000
    overfill_mode: str = "autocont"  # off | respond | wrapup | autocont
    max_continuations: int = 3
    compact_trigger_ratio: float = 0.80
    tool_output_token_cap: int = 3072

    @property
    def tool_output_char_cap(self) -> int:
        return max(1024, int(self.tool_output_token_cap) * 4)

    @classmethod
    def from_app_config(cls, cfg: Optional[Dict[str, Any]]) -> "TokenBudgetConfig":
        cfg = cfg or {}
        pct = max(50, min(95, int(cfg.get("compact_trigger_pct", 80) or 80)))
        return cls(
            n_ctx=max(4096, int(cfg.get("n_ctx", 32768) or 32768)),
            keep_tokens=max(512, int(cfg.get("keep_tokens", 3072) or 3072)),
            max_tokens_per_step=max(256, int(cfg.get("max_tokens_per_step", 4096) or 4096)),
            max_tokens_per_cycle=max(1024, int(cfg.get("max_tokens_per_cycle", 32000) or 32000)),
            max_session_tokens=max(4096, int(cfg.get("max_session_tokens", 250000) or 250000)),
            overfill_mode=str(cfg.get("overfill_behavior_mode", "autocont") or "autocont"),
            compact_trigger_ratio=pct / 100.0,
            tool_output_token_cap=max(256, int(cfg.get("tool_output_token_cap", 3072) or 3072)),
        )


def truncate_tool_output(text: str, token_cap: int = 3072) -> str:
    """Hard ceiling on injected ZIM/arXiv/Lean logs to block prompt mass-dumps."""
    raw = str(text or "")
    char_cap = max(512, int(token_cap) * 4)
    if len(raw) <= char_cap:
        return raw
    lines = raw.splitlines(keepends=True)
    total_lines = len(lines)
    half = char_cap // 2
    head, head_len = [], 0
    for ln in lines:
        if head_len + len(ln) > half:
            break
        head.append(ln)
        head_len += len(ln)
    tail, tail_len = [], 0
    for ln in reversed(lines[len(head):]):
        if tail_len + len(ln) > half:
            break
        tail.append(ln)
        tail_len += len(ln)
    tail.reverse()
    if not head and not tail:
        return (
            raw[:half].rstrip()
            + f"\n\n... [TRUNCATED: showing 0/{total_lines} full lines (oversized line clipped to budget)] ...\n\n"
            + raw[-half:].lstrip()
        )
    omitted = max(0, total_lines - len(head) - len(tail))
    return (
        "".join(head).rstrip()
        + f"\n\n... [TRUNCATED: omitted {omitted} of {total_lines} lines (showing first {len(head)} + last {len(tail)} lines) to protect context budget] ...\n\n"
        + "".join(tail).lstrip()
    )


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimator (~3.6 chars/token for mixed prose + LaTeX/Lean)."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.6))


def get_long_horizon_llama_server_args(
    model_path: str,
    *,
    ctx_size: int = 32768,
    keep_tokens: int = 3072,
    host: str = "127.0.0.1",
    port: int = 8091,
    api_key: Optional[str] = None,
    override_tensors: Optional[str] = "exps=CPU",
    n_gpu_layers: int = 99,
    flash_attn: str = "auto",
    slot_save_path: str = DEFAULT_KV_SNAPSHOTS_DIR,
    chat_input_special: bool = False,
    service_sock: Optional[str] = None,
    models_max: Optional[int] = None,
    models_memory_margin: Optional[int] = None,
) -> List[str]:
    """
    Build llama-server CLI args verified against llama.cpp 0.9.0-dev+ (build 12347+):
    uses `-fit off` (prevents silent shrink to 4096), `--context-shift`,
    `-fa auto|on|off`, and `--slot-save-path`. Never emits invalid `-lm` or `--ctx-shift`.
    """
    args = [
        "-m", str(model_path),
        "--host", str(host),
        "--port", str(port),
        "-c", str(max(2048, int(ctx_size))),
        "-fit", "off",
        "--context-shift",
        "--keep", str(max(0, int(keep_tokens))),
        "-ngl", str(int(n_gpu_layers)),
        "-fa", str(flash_attn or "auto"),
        "--no-webui",
    ]
    if override_tensors:
        args.extend(["-ot", str(override_tensors)])
    if slot_save_path:
        os.makedirs(slot_save_path, exist_ok=True)
        args.extend(["--slot-save-path", str(slot_save_path)])
    args.append("--chat-input-special" if chat_input_special else "--no-chat-input-special")
    if service_sock:
        args.extend(["--service-sock", str(service_sock)])
    if models_max is not None:
        args.extend(["--models-max", str(int(models_max))])
    if models_memory_margin is not None:
        args.extend(["--models-memory-margin", str(int(models_memory_margin))])
    if api_key:
        args.extend(["--api-key", str(api_key)])
    return args


def is_security_unrestricted(app: Any = None, cfg: Optional[Dict[str, Any]] = None) -> bool:
    """True when Level 5 Unrestricted Autonomy (max_subagent_access_tier >= 5)
    or legacy operation_security_unrestriction flag is enabled."""
    if cfg is None and app is not None:
        cfg = getattr(app, "config", None)
    if not isinstance(cfg, dict):
        return False
    if bool(cfg.get("operation_security_unrestriction", False)):
        return True
    try:
        return int(cfg.get("max_subagent_access_tier", 2) or 2) >= int(AccessTier.UNRESTRICTED_AUTONOMY)
    except (TypeError, ValueError):
        return False


def check_access_tier(
    required: AccessTier,
    max_tier: AccessTier,
    app: Any = None,
    require_network: bool = False,
) -> Tuple[bool, str]:
    """Enforces AccessTier bounds, Offline Mode, and 72h Vault gate for Tier 3+."""
    if int(max_tier) >= int(AccessTier.UNRESTRICTED_AUTONOMY) or is_security_unrestricted(app):
        return True, "ok"
    if int(required) > int(max_tier):
        return False, f"Blocked: requires Tier {int(required)} ({required.name}), max configured is Tier {int(max_tier)}."
    if require_network:
        try:
            from System.network_guard import is_offline_mode
            if is_offline_mode():
                return False, "Blocked: Offline Mode is active."
        except Exception:
            pass
        cfg = getattr(app, "config", {}) if app is not None else {}
        if isinstance(cfg, dict) and cfg.get("offline_mode", False):
            return False, "Blocked: config.offline_mode is enabled."
    if int(required) >= int(AccessTier.ORCHESTRATOR_MCP) and app is not None:
        vm = getattr(app, "vault_manager", None)
        if vm is not None and hasattr(vm, "has_full_repo_read_access"):
            try:
                if not vm.has_full_repo_read_access(72.0):
                    return False, "Blocked: Tier 3+ repo/MCP orchestration requires an unlocked 72h+ Vault profile."
            except Exception:
                pass
    return True, "ok"


@dataclass
class KVBranchCheckpoint:
    tag: str
    messages: List[Dict[str, Any]]
    llama_state: Any = None
    kv_supported: bool = False


class KVBranchManager:
    """
    Tangent 1: KV-Cache Save-States for proof search.
    Snapshots pre-branch state (holding at most 1 active snapshot in RAM to guard 32GB DDR4)
    so killed/failed branches roll back cleanly without polluting attention with dead ends.
    """

    def __init__(self, snapshot_dir: str = DEFAULT_KV_SNAPSHOTS_DIR) -> None:
        self.snapshot_dir = snapshot_dir
        self._active_checkpoint: Optional[KVBranchCheckpoint] = None

    def save_branch_checkpoint(self, model: Any, messages: Sequence[Dict[str, Any]], tag: str) -> KVBranchCheckpoint:
        self._active_checkpoint = None  # Drop prior snapshot first to keep RAM bounded
        msg_copy = copy.deepcopy(list(messages))
        llama_state = None
        kv_ok = False
        if model is not None and hasattr(model, "save_state"):
            try:
                llama_state = model.save_state()
                kv_ok = llama_state is not None
            except Exception:
                llama_state = None
                kv_ok = False
        ckpt = KVBranchCheckpoint(tag=tag, messages=msg_copy, llama_state=llama_state, kv_supported=kv_ok)
        self._active_checkpoint = ckpt
        return ckpt

    def rollback_branch_checkpoint(self, model: Any, checkpoint: Optional[KVBranchCheckpoint] = None) -> Tuple[bool, List[Dict[str, Any]]]:
        ckpt = checkpoint or self._active_checkpoint
        if ckpt is None:
            return False, []
        restored_kv = False
        if ckpt.kv_supported and ckpt.llama_state is not None and model is not None and hasattr(model, "load_state"):
            try:
                model.load_state(ckpt.llama_state)
                restored_kv = True
            except Exception:
                restored_kv = False
        restored_msgs = copy.deepcopy(ckpt.messages)
        self._active_checkpoint = None
        return restored_kv, restored_msgs


# Thought-channel patterns used so Lean logit bias never fires while reasoning
_THOUGHT_OPEN_RE = re.compile(r"(?:<think>|<thought>|<\|think\|>|<\|thought\|>|<\|channel>thought|<\|content_thinking\|>)", re.IGNORECASE)
_THOUGHT_CLOSE_RE = re.compile(
    r"(?:</think>|</thought>|</\|think\|>|</\|thought\|>|<channel\|>|<\|channel>text|<\|channel\|>final|<\|channel\|>text|<\|channel>assistant|</channel\|>|\[/thought\]|<\|content_text\|>|<\|end_message\|>)",
    re.IGNORECASE,
)
_STATE_TOKEN_RE = re.compile(
    r"```([a-zA-Z0-9_-]*)|" + _THOUGHT_OPEN_RE.pattern + "|" + _THOUGHT_CLOSE_RE.pattern,
    re.IGNORECASE,
)
_PARTIAL_MARKER_TAIL_RE = re.compile(r"(?:```[a-zA-Z0-9_-]*|<[^>]*|\[[^\]]*)$")


def _scan_fence_thought_state(
    text: str,
    in_thought: bool = False,
    in_fence: bool = False,
    is_lean: bool = False,
) -> Tuple[bool, bool, bool]:
    """Advances (in_thought, in_fence, is_lean) across `text`."""
    if not text:
        return in_thought, in_fence, is_lean
    for m in _STATE_TOKEN_RE.finditer(text):
        tok = m.group(0)
        if tok.startswith("```"):
            if not in_thought:
                lang = (m.group(1) or "").strip().lower()
                if not in_fence:
                    in_fence = True
                    is_lean = lang in ("lean", "lean4", "")
                else:
                    in_fence = False
                    is_lean = False
        elif _THOUGHT_OPEN_RE.fullmatch(tok):
            in_thought = True
        else:
            in_thought = False
    return in_thought, in_fence, is_lean


def is_inside_lean_code_fence(tail_text: str) -> bool:
    """
    Returns True iff `tail_text` currently sits inside an active ```lean / ```lean4
    code fence and NOT inside an unclosed thought block.
    """
    if not tail_text:
        return False
    in_thought, in_fence, is_lean = _scan_fence_thought_state(tail_text)
    return (not in_thought) and in_fence and is_lean


def _resolve_single_token_bans(model: Any, words: Sequence[str]) -> List[int]:
    """Resolves exact single-token IDs for banned Lean cheat keywords (never subword prefixes)."""
    if model is None or not hasattr(model, "tokenize"):
        return []
    banned_ids: List[int] = []
    for w in words:
        try:
            toks = model.tokenize(w.encode("utf-8"), add_bos=False, special=False)
            if isinstance(toks, list) and len(toks) == 1:
                tid = int(toks[0])
                if tid not in banned_ids:
                    banned_ids.append(tid)
        except Exception:
            continue
    return banned_ids


def build_lean_fence_logits_processor(
    model: Any,
    banned_words: Sequence[str] = ("sorry", " sorry", "\nsorry", "admit", " admit", "unsafe", " unsafe"),
    tail_token_window: int = 256,
) -> Optional[Callable[[Any, Any], Any]]:
    """
    Tangent 2 (Practical Guard): Suppresses `sorry`/`admit`/`unsafe` single-token IDs
    with -100.0 logit bias ONLY when actively inside a ```lean / ```lean4 code block,
    leaving thought channels and prose unconstrained.
    """
    banned_ids = _resolve_single_token_bans(model, banned_words)
    if not banned_ids or not hasattr(model, "detokenize"):
        return None

    prev_ids: List[int] = []
    in_thought = False
    in_fence = False
    is_lean = False
    carry = ""

    def _processor(input_ids: Any, scores: Any) -> Any:
        nonlocal prev_ids, in_thought, in_fence, is_lean, carry
        try:
            seq_all = list(input_ids) if hasattr(input_ids, "__len__") else []
            if len(seq_all) <= len(prev_ids) or (prev_ids and seq_all[:len(prev_ids)] != prev_ids):
                prev_ids = []
                in_thought = False
                in_fence = False
                is_lean = False
                carry = ""
            delta_ids = seq_all[len(prev_ids):]
            if delta_ids:
                raw = model.detokenize(delta_ids)
                delta = raw.decode("utf-8", errors="ignore") if isinstance(raw, (bytes, bytearray)) else str(raw)
                prev_ids = seq_all
                carry += delta
                pm = _PARTIAL_MARKER_TAIL_RE.search(carry)
                if pm and (len(carry) - pm.start()) <= 32:
                    ready, carry = carry[:pm.start()], carry[pm.start():]
                else:
                    ready, carry = carry, ""
                if ready:
                    in_thought, in_fence, is_lean = _scan_fence_thought_state(ready, in_thought, in_fence, is_lean)
            cur_thought, cur_fence, cur_lean = _scan_fence_thought_state(carry, in_thought, in_fence, is_lean)
            if (not cur_thought) and cur_fence and cur_lean:
                for tid in banned_ids:
                    if 0 <= tid < len(scores):
                        scores[tid] = -100.0
        except Exception:
            pass
        return scores

    return _processor


@dataclass
class LevelProfile:
    level_id: str
    display_name: str
    system_prompt: str
    temperature: float = 0.4
    top_p: float = 0.9
    max_tokens: int = 4096
    overfill_mode: str = "autocont"
    required_tier: AccessTier = AccessTier.VERIFIED_COMPUTE
    positive_only_lean_guard: bool = False


SANDBOX_GRAMMAR_CONSTRAINT = (
    "Sandbox variables are 0-indexed (x0..x{n-1}). Use ONLY bitwise operators &, |, ^, ~. Never use *, +, or placeholder text."
)


DEFAULT_RESEARCH_ROLES: Dict[str, Dict[str, Any]] = {
    "auditor": {
        "display_name": "Literature & Citation Auditor",
        "system_prompt": (
            "Ground every mathematical claim in verified complexity theory theorems, Mathlib4 modules, "
            "or local ZIM/FTS5/arXiv sources. Tag every non-trivial lemma with an explicit citation "
            "(arXiv:..., ECCC:..., DOI:..., Mathlib..., or ZIM:...). Reject uncited claims. "
            + SANDBOX_GRAMMAR_CONSTRAINT
        ),
        "temperature": 0.25,
        "top_p": 0.9,
        "max_tokens": 2048,
        "overfill_mode": "wrapup",
        "required_tier": int(AccessTier.READ_ONLY),
    },
    "adversary": {
        "display_name": "Complexity Barrier Adversary (Anti-Docility)",
        "system_prompt": (
            "You are a ruthless, unsparing falsification engine auditing proposed complexity-theory sub-lemmas. "
            "Test strictly against known barriers: (1) Relativization (Baker-Gill-Solovay 1975), "
            "(2) Natural Proofs (Razborov-Rudich 1997), (3) Algebrization (Aaronson-Wigderson 2009), "
            "and missing edge cases or circular hypotheses. Begin your first line strictly with `PASS:` or `KILL:`."
        ),
        "temperature": 0.22,
        "top_p": 0.85,
        "max_tokens": 2048,
        "overfill_mode": "respond",
        "required_tier": int(AccessTier.READ_ONLY),
    },
    "prover": {
        "display_name": "Lean 4 Formalist (Positive Tactic Framing)",
        "system_prompt": (
            "Translate the approved mathematical sub-lemma into complete, self-contained Lean 4 code inside a single "
            "```lean4 fenced block. Close every theorem goal cleanly using Mathlib4 lemmas and valid tactics "
            "(`simp`, `omega`, `linarith`, `ring`, `exact`, `apply`, `cases`, `induction`, `decide`). "
            "Fix compiler diagnostics directly from the Lean trace."
        ),
        "temperature": 0.20,
        "top_p": 0.85,
        "max_tokens": 4096,
        "overfill_mode": "autocont",
        "required_tier": int(AccessTier.VERIFIED_COMPUTE),
    },
    "synthesizer": {
        "display_name": "Meta-Synthesizer (5-Bucket Digest)",
        "system_prompt": (
            "Compress the cycle's verified results, Lean diagnostics, and killed barrier paths into exactly 5 sections: "
            "Directives, Proven Lemmas, Dead Ends, Active Lean State, and Next Concrete Sub-Lemma."
        ),
        "temperature": 0.40,
        "top_p": 0.9,
        "max_tokens": 2048,
        "overfill_mode": "wrapup",
        "required_tier": int(AccessTier.READ_ONLY),
    },
}


class LevelProfileManager:
    """
    Manages per-user level & research role customizations (`level_customizations.json`):
    - `standard_levels`: strictly Levels 1-6 (main UI slider never exceeds 6/7).
    - `cecilia_override`: Level 7 Cecilia prompt override, strictly OFF by default (`enabled: False`),
      requiring explicit toggle (`allow_cecilia_prompt_override`) to take effect.
    - `research_roles`: separate from main persona slider (`auditor`, `adversary`, `prover`, `synthesizer`, custom).
    - `custom_research_presets`: user-editable `custom` and `+ New Custom` named research presets.
    """

    SCHEMA_VERSION = "2.2"
    STANDARD_LEVEL_KEYS = ("1", "2", "3", "4", "5", "6")

    @staticmethod
    def sanitize_preset_slug(name: str) -> str:
        raw = str(name or "").strip().lower().replace(" ", "_")
        clean = "".join(c for c in raw if c.isalnum() or c in ("_", "-")).strip("_-")
        return clean[:40]

    @staticmethod
    def normalize_preset_entry(slug: str, raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        src = raw if isinstance(raw, dict) else {}
        try:
            max_cyc = max(1, min(50, int(src.get("max_cycles", 8) or 8)))
        except Exception:
            max_cyc = 8
        title = str(src.get("title") or slug.replace("_", " ").replace("-", " ").title()).strip()[:120]
        guidance = str(src.get("goal_guidance") or "").strip()
        if not guidance:
            guidance = (
                "Conduct a thorough, evidence-grounded investigation, multi-section synthesis, or advanced technical deep dive "
                "tailored to the user's objective. Build cumulative depth across cycles using available tools and literature."
            )
        return {
            "title": title,
            "goal_guidance": guidance,
            "require_lean": bool(src.get("require_lean", False)),
            "require_barriers": bool(src.get("require_barriers", False)),
            "use_adversary": bool(src.get("use_adversary", True)),
            "long_form_deep_dive": bool(src.get("long_form_deep_dive", True)),
            "max_cycles": max_cyc,
        }

    @staticmethod
    def resolve_user_file(app: Any = None, user_dir: Optional[str] = None) -> str:
        if user_dir:
            os.makedirs(user_dir, exist_ok=True)
            return os.path.join(user_dir, "level_customizations.json")
        username = "Default"
        if app is not None and hasattr(app, "get_active_username"):
            try:
                username = app.get_active_username() or "Default"
            except Exception:
                pass
        elif app is not None and isinstance(getattr(app, "config", None), dict):
            username = app.config.get("username", "Default") or "Default"
        if app is not None and isinstance(getattr(app, "dirs", None), dict) and "Users" in app.dirs:
            u_dir = os.path.join(app.dirs["Users"], username)
        else:
            base = getattr(app, "script_dir", os.getcwd()) if app is not None else os.getcwd()
            u_dir = os.path.join(base, "Users", username)
        os.makedirs(u_dir, exist_ok=True)
        return os.path.join(u_dir, "level_customizations.json")

    @classmethod
    def default_store(cls) -> Dict[str, Any]:
        return {
            "schema_version": cls.SCHEMA_VERSION,
            "standard_levels": {},
            "cecilia_override": {
                "enabled": False,
                "prompt_mode": "append",
                "custom_system_prompt": "",
            },
            "research_roles": copy.deepcopy(DEFAULT_RESEARCH_ROLES),
            "custom_research_presets": {},
        }

    @classmethod
    def load(cls, app: Any = None, user_dir: Optional[str] = None) -> Dict[str, Any]:
        store = cls.default_store()
        raw = None
        try:
            try:
                from System.system_prompt_editor import load_prompt_store
            except ImportError:
                from system_prompt_editor import load_prompt_store
            raw = load_prompt_store(app=app, user_dir=user_dir)
        except Exception:
            path = cls.resolve_user_file(app=app, user_dir=user_dir)
            if os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as fp:
                        raw = json.load(fp)
                except Exception as exc:
                    print(f"[LEVEL_CUSTOMIZER] Load warning: {exc}")
        if isinstance(raw, dict):
            for extra_k in ("orchestrator_prompts", "subagent_prompts", "deep_cook_prompts"):
                if isinstance(raw.get(extra_k), dict):
                    store[extra_k] = copy.deepcopy(raw[extra_k])
            if isinstance(raw.get("standard_levels"), dict):
                for k, v in raw["standard_levels"].items():
                    if str(k) in cls.STANDARD_LEVEL_KEYS and isinstance(v, dict):
                        store["standard_levels"][str(k)] = v
            if isinstance(raw.get("cecilia_override"), dict):
                store["cecilia_override"].update(raw["cecilia_override"])
            if isinstance(raw.get("research_roles"), dict):
                for rk, rv in raw["research_roles"].items():
                    if isinstance(rv, dict):
                        base_r = copy.deepcopy(DEFAULT_RESEARCH_ROLES.get(rk, {}))
                        base_r.update(rv)
                        store["research_roles"][rk] = base_r
            if isinstance(raw.get("custom_research_presets"), dict):
                for pk, pv in raw["custom_research_presets"].items():
                    slug = cls.sanitize_preset_slug(str(pk))
                    if slug and isinstance(pv, dict):
                        store["custom_research_presets"][slug] = cls.normalize_preset_entry(slug, pv)
        return store

    @classmethod
    def save(cls, data: Dict[str, Any], app: Any = None, user_dir: Optional[str] = None) -> str:
        try:
            try:
                from System.system_prompt_editor import save_prompt_store, load_prompt_store
            except ImportError:
                from system_prompt_editor import save_prompt_store, load_prompt_store
            latest = load_prompt_store(app=app, user_dir=user_dir)
            merged = copy.deepcopy(latest)
            merged.update(data)
            return save_prompt_store(merged, app=app, user_dir=user_dir)
        except Exception:
            path = cls.resolve_user_file(app=app, user_dir=user_dir)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fp:
                json.dump(data, fp, indent=2)
            os.replace(tmp, path)
            return path

    @classmethod
    def resolve_persona_system_prompt(
        cls,
        level: int,
        base_prompt: str,
        app: Any = None,
        user_dir: Optional[str] = None,
    ) -> str:
        """
        Applies user customizations cleanly to system prompt payload ONLY (never template tokens).
        Level 7 (Cecilia) stays untouched unless BOTH `app.config['allow_cecilia_prompt_override']`
        and `store['cecilia_override']['enabled']` are explicitly True.
        """
        try:
            try:
                from System.system_prompt_editor import resolve_prompt
            except ImportError:
                from system_prompt_editor import resolve_prompt
            if int(level) == 7:
                return resolve_prompt("cecilia", "core", base_prompt, app=app, user_dir=user_dir)
            return resolve_prompt("persona", str(level), base_prompt, app=app, user_dir=user_dir)
        except Exception:
            pass
        store = cls.load(app=app, user_dir=user_dir)
        if int(level) == 7:
            cfg = getattr(app, "config", {}) if app is not None else {}
            global_ok = bool(cfg.get("allow_cecilia_prompt_override", False)) if isinstance(cfg, dict) else False
            cec_cfg = store.get("cecilia_override") or {}
            if not (global_ok and bool(cec_cfg.get("enabled", False))):
                return base_prompt
            custom = str(cec_cfg.get("custom_system_prompt", "")).strip()
            if not custom:
                return base_prompt
            if cec_cfg.get("prompt_mode") == "replace":
                return custom
            return f"{base_prompt}\n{custom}".strip()

        lvl_key = str(level)
        if lvl_key not in cls.STANDARD_LEVEL_KEYS:
            return base_prompt
        entry = (store.get("standard_levels") or {}).get(lvl_key)
        if not isinstance(entry, dict):
            return base_prompt
        custom = str(entry.get("custom_system_prompt", "")).strip()
        if not custom:
            return base_prompt
        if entry.get("prompt_mode") == "replace":
            return custom
        return f"{base_prompt}\n{custom}".strip()

    @classmethod
    def get_research_profiles(cls, app: Any = None, user_dir: Optional[str] = None) -> Dict[str, LevelProfile]:
        store = cls.load(app=app, user_dir=user_dir)
        roles: Dict[str, LevelProfile] = {}
        for role_id, cfg in (store.get("research_roles") or {}).items():
            samp = cfg.get("sampling", {}) if isinstance(cfg.get("sampling"), dict) else {}
            tokp = cfg.get("token_policy", {}) if isinstance(cfg.get("token_policy"), dict) else {}
            acc = cfg.get("access_profile", {}) if isinstance(cfg.get("access_profile"), dict) else {}
            sys_p = str(cfg.get("custom_system_prompt") or cfg.get("system_prompt") or "").strip()
            if not sys_p and role_id in DEFAULT_RESEARCH_ROLES:
                sys_p = DEFAULT_RESEARCH_ROLES[role_id]["system_prompt"]
            try:
                req_tier = AccessTier(int(acc.get("autonomy_tier", cfg.get("required_tier", 2))))
            except (ValueError, TypeError):
                req_tier = AccessTier.VERIFIED_COMPUTE
            roles[role_id] = LevelProfile(
                level_id=role_id,
                display_name=str(cfg.get("display_name", role_id.title())),
                system_prompt=sys_p,
                temperature=float(samp.get("temperature", cfg.get("temperature", 0.3))),
                top_p=float(samp.get("top_p", cfg.get("top_p", 0.9))),
                max_tokens=int(tokp.get("max_tokens", cfg.get("max_tokens", 4096))),
                overfill_mode=str(tokp.get("overfill_mode", cfg.get("overfill_mode", "autocont"))),
                required_tier=req_tier,
                positive_only_lean_guard=(role_id == "prover"),
            )
        return roles


# ==============================================================================
# Exact Small-n (1 <= n <= 5) Boolean Circuit & Truth-Table Sandbox
# ==============================================================================

def _parse_small_n_truth_table(spec: str, n: int) -> int:
    """Parses a named Boolean function, bitstring/hex literal, or safe AST expression on x0..x{n-1} into a 2^n-bit int."""
    raw = str(spec or "").strip()
    if not raw:
        raise ValueError("Empty Boolean expression.")
    if len(raw) > 512:
        raise ValueError(f"Boolean expression exceeds 512 characters. {SANDBOX_GRAMMAR_CONSTRAINT}")
    N = 1 << n
    mask_all = (1 << N) - 1
    low = raw.lower().replace("-", "_").replace(" ", "_")

    # Named built-in functions
    if low in ("parity", "xor"):
        return sum((1 << x) for x in range(N) if (x.bit_count() & 1) == 1)
    if low in ("majority", "maj"):
        return sum((1 << x) for x in range(N) if (x.bit_count() * 2) >= n)
    if low == "and":
        return 1 << (N - 1)
    if low == "or":
        return mask_all ^ 1
    if low == "bent":
        if n < 2:
            return 0
        out = 0
        for x in range(N):
            bit = 0
            for i in range(0, n - 1, 2):
                bit ^= ((x >> i) & 1) & ((x >> (i + 1)) & 1)
            if bit:
                out |= (1 << x)
        return out
    if low in ("mux", "address"):
        if n == 1:
            return sum((1 << x) for x in range(N) if (x & 1))
        if n == 2:
            return sum((1 << x) for x in range(N) if (x & 1) and ((x >> 1) & 1))
        return sum((1 << x) for x in range(N) if (((x >> 1) & 1) if (x & 1) == 0 else ((x >> 2) & 1)))
    if low == "mod3":
        return sum((1 << x) for x in range(N) if (x.bit_count() % 3) == 0)
    if low == "tribes":
        if n < 4:
            return sum((1 << x) for x in range(N) if (x.bit_count() * 2) >= n)
        return sum((1 << x) for x in range(N) if (((x & 1) and ((x >> 1) & 1)) or (((x >> 2) & 1) and ((x >> 3) & 1))))
    if low in ("lfsr", "gold"):
        out = 0
        for x in range(N):
            x0 = x & 1
            x1 = (x >> 1) & 1 if n > 1 else 0
            x2 = (x >> 2) & 1 if n > 2 else 0
            x3 = (x >> 3) & 1 if n > 3 else 0
            if (x0 & x1) ^ (x1 & x2) ^ x0 ^ x3:
                out |= (1 << x)
        return out

    # Bitstring of exact length 2^n
    if len(raw) == N and set(raw) <= {"0", "1"}:
        return int(raw, 2)
    # Hex / binary / decimal integer literal
    if re.fullmatch(r"0x[0-9a-fA-F]+|0b[01]+|\d+", raw):
        return int(raw, 0) & mask_all

    # Safe AST Boolean expression on x0..x{n-1}
    try:
        try:
            from System.exact_circuit_sandbox_guard import validate_circuit_expression_boundary
        except ImportError:
            from exact_circuit_sandbox_guard import validate_circuit_expression_boundary
        guard_err = validate_circuit_expression_boundary(raw, n_vars=n)
        if guard_err:
            raise ValueError(f"{guard_err} {SANDBOX_GRAMMAR_CONSTRAINT}")
    except ImportError:
        pass
    if "..." in raw or "<" in raw or ">" in raw or "placeholder" in low:
        raise ValueError(f"Placeholder text rejected in '{raw}'. {SANDBOX_GRAMMAR_CONSTRAINT}")
    try:
        tree = ast.parse(raw, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid Boolean expression '{raw}': {exc}. {SANDBOX_GRAMMAR_CONSTRAINT}") from exc
    if sum(1 for _ in ast.walk(tree)) > 128:
        raise ValueError(f"Boolean expression AST exceeds 128 nodes. {SANDBOX_GRAMMAR_CONSTRAINT}")

    def _eval_node(node: ast.AST, x: int) -> int:
        if isinstance(node, ast.Expression):
            return _eval_node(node.body, x)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (bool, int)):
                return 1 if int(node.value) & 1 else 0
            raise ValueError(f"Unsupported constant: {node.value!r}. {SANDBOX_GRAMMAR_CONSTRAINT}")
        if isinstance(node, ast.Name):
            name = node.id.lower()
            if name == "true":
                return 1
            if name == "false":
                return 0
            m = re.fullmatch(r"x([0-9]+)", name)
            if m:
                idx = int(m.group(1))
                if idx < 0 or idx >= n:
                    raise ValueError(f"Variable x{idx} out of range for n={n} (use x0..x{n-1}). {SANDBOX_GRAMMAR_CONSTRAINT}")
                return (x >> idx) & 1
            raise ValueError(f"Unknown variable '{node.id}' (use x0..x{n-1}). {SANDBOX_GRAMMAR_CONSTRAINT}")
        if isinstance(node, ast.UnaryOp):
            val = _eval_node(node.operand, x)
            if isinstance(node.op, (ast.Invert, ast.Not)):
                return val ^ 1
            raise ValueError(f"Unsupported unary op: {type(node.op).__name__}. {SANDBOX_GRAMMAR_CONSTRAINT}")
        if isinstance(node, ast.BinOp):
            lval = _eval_node(node.left, x)
            rval = _eval_node(node.right, x)
            if isinstance(node.op, ast.BitAnd):
                return lval & rval
            if isinstance(node.op, ast.BitOr):
                return lval | rval
            if isinstance(node.op, ast.BitXor):
                return lval ^ rval
            raise ValueError(f"Unsupported binary op: {type(node.op).__name__}. {SANDBOX_GRAMMAR_CONSTRAINT}")
        if isinstance(node, ast.BoolOp):
            vals = [_eval_node(v, x) for v in node.values]
            if isinstance(node.op, ast.And):
                return 1 if all(vals) else 0
            if isinstance(node.op, ast.Or):
                return 1 if any(vals) else 0
            raise ValueError(f"Unsupported bool op: {type(node.op).__name__}. {SANDBOX_GRAMMAR_CONSTRAINT}")
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            lval = _eval_node(node.left, x)
            rval = _eval_node(node.comparators[0], x)
            if isinstance(node.ops[0], ast.Eq):
                return 1 if lval == rval else 0
            if isinstance(node.ops[0], ast.NotEq):
                return 1 if lval != rval else 0
            raise ValueError(f"Unsupported comparison: {type(node.ops[0]).__name__}. {SANDBOX_GRAMMAR_CONSTRAINT}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            fn = node.func.id.lower()
            args = [_eval_node(a, x) for a in node.args]
            if fn == "xor":
                res = 0
                for a in args:
                    res ^= a
                return res
            if fn in ("and_", "and"):
                return 1 if args and all(args) else 0
            if fn in ("or_", "or"):
                return 1 if any(args) else 0
            if fn in ("maj", "majority") and args:
                return 1 if (sum(args) * 2) >= len(args) else 0
            if fn == "mux" and len(args) == 3:
                return args[1] if args[0] == 0 else args[2]
            raise ValueError(f"Unsupported helper call '{node.func.id}'. {SANDBOX_GRAMMAR_CONSTRAINT}")
        raise ValueError(f"Disallowed AST node: {type(node).__name__}. {SANDBOX_GRAMMAR_CONSTRAINT}")

    out_tt = 0
    for x in range(N):
        if _eval_node(tree, x):
            out_tt |= (1 << x)
    return out_tt


def _exact_min_circuit_size(
    target_tt: int,
    n: int,
    basis: str = "full",
    max_gates: int = 6,
    budget_sec: float = 0.45,
) -> Dict[str, Any]:
    """Exact iterative-deepening 2-input gate synthesis (free wire inversions) for 1 <= n <= 5."""
    N = 1 << n
    mask_all = (1 << N) - 1
    norm = lambda f: min(f, f ^ mask_all)
    target_norm = norm(target_tt & mask_all)
    if target_norm == 0:
        return {"min_gates": 0, "exact": True, "bound_label": "0 (constant)", "witness": []}

    inputs = [sum((1 << x) for x in range(N) if (x >> i) & 1) for i in range(n)]
    init_names = {norm(inputs[i]): f"x{i}" for i in range(n)}
    if target_norm in init_names:
        return {"min_gates": 0, "exact": True, "bound_label": f"0 ({init_names[target_norm]})", "witness": []}

    use_xor = str(basis or "full").strip().lower() != "aig"
    capped_max = max(1, min(7, int(max_gates or 6)))
    t_deadline = time.perf_counter() + budget_sec
    dead_states: set = set()
    timed_out = False

    def _op_label(a_val: int, b_val: int, nv: int) -> str:
        na, nb = a_val ^ mask_all, b_val ^ mask_all
        if norm(a_val & b_val) == nv:
            return "AND"
        if norm(a_val & nb) == nv:
            return "AND_NOT"
        if norm(na & b_val) == nv:
            return "NOT_AND"
        if norm(na & nb) == nv:
            return "NOR"
        return "XOR"

    def _dfs(wires: frozenset, rem: int, path: List[Tuple[int, int, int, str]]) -> Optional[List[Tuple[int, int, int, str]]]:
        nonlocal timed_out
        if time.perf_counter() > t_deadline:
            timed_out = True
            return None
        key = (wires, rem)
        if key in dead_states:
            return None
        w_list = sorted(wires)
        k = len(w_list)
        next_cands: Dict[int, Tuple[int, int, str]] = {}
        for i in range(k):
            a = w_list[i]
            na = a ^ mask_all
            for j in range(i + 1, k):
                b = w_list[j]
                nb = b ^ mask_all
                ops = (a & b, a & nb, na & b, na & nb, a ^ b) if use_xor else (a & b, a & nb, na & b, na & nb)
                for val in ops:
                    nv = norm(val)
                    if nv == target_norm:
                        return path + [(a, b, nv, _op_label(a, b, nv))]
                    if rem > 1 and nv != 0 and nv not in wires and nv not in next_cands:
                        next_cands[nv] = (a, b, _op_label(a, b, nv))
        if rem > 1:
            ordered = sorted(
                next_cands.items(),
                key=lambda item: min((item[0] ^ target_norm).bit_count(), (item[0] ^ target_norm ^ mask_all).bit_count()),
            )
            for nc, (a, b, lbl) in ordered:
                res = _dfs(wires | {nc}, rem - 1, path + [(a, b, nc, lbl)])
                if res is not None:
                    return res
                if timed_out:
                    return None
        dead_states.add(key)
        return None

    init_set = frozenset(init_names.keys())
    for g in range(1, capped_max + 1):
        dead_states.clear()
        timed_out = False
        sol = _dfs(init_set, g, [])
        if sol is not None:
            val_to_name = dict(init_names)
            witness: List[str] = []
            for idx, (a, b, nv, lbl) in enumerate(sol):
                g_name = f"g{n + idx}"
                witness.append(f"{g_name} = {lbl}({val_to_name.get(a, '?')}, {val_to_name.get(b, '?')})")
                val_to_name[nv] = g_name
            return {"min_gates": g, "exact": True, "bound_label": f"{g} (exact)", "witness": witness}
        if timed_out:
            return {"min_gates": g, "exact": False, "bound_label": f">={g} (search budget cap)", "witness": []}
    return {"min_gates": capped_max + 1, "exact": False, "bound_label": f">{capped_max} (max_gates cap)", "witness": []}


def _analyze_truth_table(tt: int, n: int, basis: str = "full", max_gates: int = 6) -> Dict[str, Any]:
    """Computes exact MCSP size, F_2 ANF degree, sensitivity, Walsh-Hadamard spectrum, and rectangle bounds."""
    N = 1 << n
    mask_all = (1 << N) - 1
    tt &= mask_all

    # 1. Exact Minimum Circuit Size
    circ = _exact_min_circuit_size(tt, n, basis=basis, max_gates=max_gates)

    # 2. Exact GF(2) ANF via Mobius Transform
    anf = [(tt >> i) & 1 for i in range(N)]
    for bit in range(n):
        step = 1 << bit
        for m in range(N):
            if m & step:
                anf[m] ^= anf[m ^ step]
    gf2_degree = max((m.bit_count() for m, c in enumerate(anf) if c), default=0)
    anf_monomials = sum(anf)
    terms: List[str] = []
    for m, c in enumerate(anf):
        if c:
            if m == 0:
                terms.append("1")
            else:
                vars_in_m = [f"x{i}" for i in range(n) if (m >> i) & 1]
                terms.append(vars_in_m[0] if len(vars_in_m) == 1 else "(" + " & ".join(vars_in_m) + ")")
            if len(terms) >= 12:
                break
    anf_expr = " ^ ".join(terms) + (" ^ ..." if anf_monomials > 12 else "") if terms else "0"

    # 3. Exact Sensitivity & Total Influence
    sens_sum = 0
    max_sens = 0
    for x in range(N):
        fx = (tt >> x) & 1
        s_x = sum(1 for i in range(n) if ((tt >> (x ^ (1 << i))) & 1) != fx)
        sens_sum += s_x
        if s_x > max_sens:
            max_sens = s_x

    # 4. Exact Walsh-Hadamard Spectrum (over {-1, +1})
    wh = [1 if ((tt >> x) & 1) == 0 else -1 for x in range(N)]
    h = 1
    while h < N:
        for i in range(0, N, h * 2):
            for j in range(i, i + h):
                u, v = wh[j], wh[j + h]
                wh[j] = u + v
                wh[j + h] = u - v
        h *= 2
    walsh_abs = [abs(v) for v in wh]
    walsh_max_abs = max(walsh_abs) if walsh_abs else 0
    spectral_support = sum(1 for v in walsh_abs if v != 0)
    is_bent = (n % 2 == 0) and all(v == (1 << (n // 2)) for v in walsh_abs)

    # 5. Exact Communication Matrix GF(2) Rank & Largest Monochromatic Rectangle
    n_x = n // 2 if n > 1 else 1
    n_y = n - n_x
    rows_n = 1 << n_x
    cols_n = 1 << n_y
    col_mask_all = (1 << cols_n) - 1
    row_masks: List[int] = []
    for r in range(rows_n):
        rm = 0
        for c in range(cols_n):
            x = r | (c << n_x)
            if (tt >> x) & 1:
                rm |= (1 << c)
        row_masks.append(rm)

    # GF(2) rank via Gaussian elimination over row bitmasks
    pivots: Dict[int, int] = {}
    for rm in row_masks:
        cur = rm
        while cur:
            msb = cur.bit_length() - 1
            if msb in pivots:
                cur ^= pivots[msb]
            else:
                pivots[msb] = cur
                break
    comm_gf2_rank = len(pivots)

    # Exact largest monochromatic combinatorial rectangle A x B
    max_rect_0 = 0
    max_rect_1 = 0
    for a_mask in range(1, 1 << rows_n):
        a_cnt = a_mask.bit_count()
        common_1 = col_mask_all
        common_0 = col_mask_all
        for r in range(rows_n):
            if (a_mask >> r) & 1:
                rm = row_masks[r]
                common_1 &= rm
                common_0 &= (rm ^ col_mask_all)
        area_1 = a_cnt * common_1.bit_count()
        area_0 = a_cnt * common_0.bit_count()
        if area_1 > max_rect_1:
            max_rect_1 = area_1
        if area_0 > max_rect_0:
            max_rect_0 = area_0
    max_mono_rect_area = max(max_rect_0, max_rect_1)

    return {
        "n": n,
        "truth_table_hex": f"0x{tt:0{max(1, N // 4)}x}",
        "ones_count": tt.bit_count(),
        "min_gates": circ["min_gates"],
        "exact_gates": circ["exact"],
        "gate_bound": circ["bound_label"],
        "gate_witness": circ["witness"],
        "gf2_degree": gf2_degree,
        "anf_monomials": anf_monomials,
        "anf_expr": anf_expr,
        "max_sensitivity": max_sens,
        "total_influence": round(sens_sum / float(N), 4),
        "walsh_max_abs": walsh_max_abs,
        "spectral_support": spectral_support,
        "is_bent": is_bent,
        "comm_split": f"{n_x}+{n_y}",
        "comm_gf2_rank": comm_gf2_rank,
        "max_mono_rect_0": max_rect_0,
        "max_mono_rect_1": max_rect_1,
        "max_mono_rect_area": max_mono_rect_area,
        "mono_rect_density": round(max_mono_rect_area / float(N), 4),
    }


def run_exact_circuit_sandbox(
    expr: str,
    n: int = 4,
    mask_expr: str = "",
    basis: str = "full",
    max_gates: int = 6,
) -> Dict[str, Any]:
    """Runs exact Boolean circuit & structural complexity analysis strictly on 1 <= n <= 5."""
    try:
        n_int = int(n)
    except Exception:
        return {"ok": False, "error": f"Invalid variable count n={n!r}; expected integer 1..5."}
    if n_int < 1 or n_int > 5:
        return {
            "ok": False,
            "error": (
                f"Rejected: exact_circuit_sandbox strictly constrains n to 1..5 (2^2 to 2^32 truth-table space; got n={n_int}). "
                "Use n=4 or n=5 for exact MCSP gate counts, GF(2) degree, and combinatorial rectangle bounds."
            ),
        }
    try:
        sig_tt = _parse_small_n_truth_table(expr, n_int)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    sig_stats = _analyze_truth_table(sig_tt, n_int, basis=basis, max_gates=max_gates)
    out: Dict[str, Any] = {"ok": True, "n": n_int, "basis": str(basis or "full"), "expr": expr, "signal": sig_stats}

    if mask_expr and str(mask_expr).strip():
        try:
            msk_tt = _parse_small_n_truth_table(mask_expr, n_int)
        except ValueError as exc:
            return {"ok": False, "error": f"Mask expression error: {exc}"}
        msk_stats = _analyze_truth_table(msk_tt, n_int, basis=basis, max_gates=max_gates)
        comb_stats = _analyze_truth_table(sig_tt ^ msk_tt, n_int, basis=basis, max_gates=max_gates)
        out["mask_expr"] = mask_expr
        out["mask"] = msk_stats
        out["xor_masked"] = comb_stats
        out["deltas"] = {
            "min_gates_delta": comb_stats["min_gates"] - sig_stats["min_gates"],
            "gf2_degree_delta": comb_stats["gf2_degree"] - sig_stats["gf2_degree"],
            "max_mono_rect_delta": comb_stats["max_mono_rect_area"] - sig_stats["max_mono_rect_area"],
            "spectral_support_delta": comb_stats["spectral_support"] - sig_stats["spectral_support"],
            "comm_gf2_rank_delta": comb_stats["comm_gf2_rank"] - sig_stats["comm_gf2_rank"],
        }
    return out


def format_exact_circuit_sandbox_report(res: Dict[str, Any]) -> str:
    """Formats `run_exact_circuit_sandbox` output into a concise, deterministic report."""
    if not res.get("ok"):
        return str(res.get("error") or "Sandbox error.")

    def _fmt_block(label: str, s: Dict[str, Any]) -> str:
        wit = (" | Witness: " + "; ".join(s["gate_witness"])) if s.get("gate_witness") else ""
        return (
            f"[{label}] tt={s['truth_table_hex']} ones={s['ones_count']}/{1 << s['n']} | "
            f"MCSP_gates={s['gate_bound']}{wit}\n"
            f"  GF(2) deg={s['gf2_degree']} (monomials={s['anf_monomials']}): {s['anf_expr']}\n"
            f"  Sensitivity: max={s['max_sensitivity']}, avg={s['total_influence']} | "
            f"Walsh: max_abs={s['walsh_max_abs']}, support={s['spectral_support']}/{1 << s['n']}, bent={s['is_bent']}\n"
            f"  Comm({s['comm_split']}): GF(2)_rank={s['comm_gf2_rank']}, "
            f"max_mono_rect={s['max_mono_rect_area']} (0-rect={s['max_mono_rect_0']}, 1-rect={s['max_mono_rect_1']}, density={s['mono_rect_density']})"
        )

    lines = [
        f"EXACT CIRCUIT SANDBOX (n={res['n']}, 2^n={1 << res['n']}, basis={res['basis']})",
        _fmt_block(f"SIGNAL: {res['expr']}", res["signal"]),
    ]
    if "xor_masked" in res:
        lines.append(_fmt_block(f"MASK: {res['mask_expr']}", res["mask"]))
        lines.append(_fmt_block("SIGNAL ^ MASK", res["xor_masked"]))
        d = res["deltas"]
        lines.append(
            f"[DELTAS (Signal -> Signal^Mask)] gates={d['min_gates_delta']:+d}, "
            f"gf2_deg={d['gf2_degree_delta']:+d}, comm_rank={d['comm_gf2_rank_delta']:+d}, "
            f"max_mono_rect={d['max_mono_rect_delta']:+d}, spectral_support={d['spectral_support_delta']:+d}"
        )
    return "\n".join(lines)
