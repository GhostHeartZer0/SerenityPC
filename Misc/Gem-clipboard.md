Let's say I wanted to attempt to solve P vs NP. I'd have you gather data and keep sources, then ensure my local chatbot could go autonomously at it, with interruptions. I'd set it up in Environment M, a SerenityPC fork for latest llama.cpp that houses my training station, after copying over the latest v1.9.0 from the main branch. And, my un-patented subagents system, but revamped to allow more autonomizing and access levels, and add these features to quick settings.

"Since you are scaling up your SerenityPC core architecture and training station environment to tackle a grand-challenge problem like P vs NP, an autonomous agentic loop needs more than raw token generation—it requires a rigorous formal verification harness, strict literature grounding to avoid known complexity barriers, and a fault-tolerant subagent topology.
Here is how to architect that pipeline in Environment M using v1.9.0, a revamped subagent permission matrix, and quick settings integration.
1. Environment M & llama.cpp Backbone Setup
To keep an autonomous loop running for days without context degradation or OOM crashes on your hardware configuration, configure your llama.cpp runtime parameters and training station bindings specifically for long-horizon mathematical exploration:

Context Persistence & Sliding Window: Spin up the v1.9.0 backend with --ctx-shift, pinned memory blocks (--keep), and an extended context window (leveraging your Q4_K_XL or Heretic model variants) to maintain state across thousands of generation steps without discarding core problem definitions.
The Offline Knowledge Base: Bind the literature subagent to your local Kiwix ZIM archives (math, computer science, and arXiv dumps) alongside a live scraper agent to ingest preprints from the Electronic Colloquium on Computational Complexity (ECCC) and arXiv cs.CC / math.CO.
State Checkpointing: Implement a rolling SQLite state ledger (p_vs_np_state.db) where every subagent logs hypotheses, failed proof attempts, source citations, and formal verification outputs, ensuring you can interrupt, inspect, and resume at any time.

2. Revamped Subagents & Access Level Matrix
To move beyond basic prompt-response loops into true autonomous research, restructure your subagents into a specialized hierarchy with distinct access levels exposed in your quick settings:

Level 1: The Scraper & Citation Auditor (Read-Only Access)
Task: Pulls papers, extracts theorems, parses LaTeX, and validates citations.
Rule: Every claim or known lemma used in a proof attempt must be tagged with a verifiable DOI, arXiv ID, or ZIM index. No hallucinated math literature allowed.


Level 2: The Formal Theorem Prover (Execution Access)
Task: Interfaces directly with a formal proof assistant kernel (such as Lean 4 or Metamath) running locally.
Rule: An LLM-generated proof sketch is worthless until the proof assistant checks it. If Lean 4 throws a type error or fails to close the goal, the proof is rejected immediately, feeding the error trace back to the generator.


Level 3: The Barrier Analyst & Adversary (Challenging Access)
Task: Evaluates proposed proof paths against known complexity theory barriers (Relativization by Baker, Gill, and Solovay; Natural Proofs by Razborov and Rudich; and Algebrization by Aaronson and Wigderson).
Rule: If the agent proposes a standard relativizing technique (like naive diagonalization), the adversary kills the thread instantly to prevent the system from burning compute on mathematically impossible paths.


Level 4: The Meta-Synthesizer (Orchestration & State Mutation)
Task: Summarizes findings, updates the master hypothesis graph, and decides whether to pivot search directions (e.g., switching from circuit complexity approaches to algebraic geometry or semantic games).



3. Quick Settings Integration
Add a dedicated "Autonomy & Research Mode" panel to your quick settings interface to manage execution parameters on the fly:

Autonomy Level Toggle: Switch between Manual Guidance (step-by-step verification), Semi-Autonomous (halts on every novel theorem formulation for human review), and Full Auto (runs continuous generation-verification loops with periodic state snapshots).
Token & Resource Throttle: Sliders to manage VRAM/RAM allocation, batch sizes, and max token limits per subagent loop to prevent thermal throttling or runaway execution during heavy mathematical search passes.
The "Panic Button" / Interruption Hook: A prominent global interrupt that gracefully flushes the active agent state to disk, archives the current generation log, and drops you back into an interactive prompt so you can steer or correct the agent's trajectory."

**Do not blindly overwrite `Environment M` with `SerenityPC v1.9.0.zip`.** Stage `SerenityPC v1.9.0` inside a new sibling or staging directory (`Environment M/_staging_v190/`) and run a selective merge, because `Environment M` houses the migrated `Training Station` suite, Python 3.14 runtime artifacts, custom Hybrid Attention/Expert Offloading (`HAO`) MoE configuration, and active P2P/mail modules that diverge from the packaged `v1.9.0` release.

---

## 1. Variance Audit: `Environment M` vs. `SerenityPC v1.9.0`

Inspection of `app backup/Environment M` and `app backup/SerenityPC v1.9.0` (plus `SerenityPC Legacy v1.9.0`) on Google Drive shows substantial structural drift across four layers:

| Subsystem | Current `Environment M` (Drive) | `SerenityPC v1.9.0` (Drive / GitHub) | Merge Action |
| --- | --- | --- | --- |
| **Training & Benchmarking** | Contains `Training Station/benchmarks/training station/` and `Wringer` `.cpython-314.pyc` cache | Stripped locally; `test_training_station.py` and `test_gamerenity.py` skip because the suite moved to `Environment M` | **Keep `Environment M` verbatim** (do not overwrite) |
| **Inference Config & Runtime** | `System/serenity_config.json` pins Gemma-4 MoE (`override_tensors: ["exps=CPU"]`, `ctx_size: 32768`, `q4_0` KV); Python 3.14 bytecode; latest `llama.cpp` target | Packaged `v1.9.0.zip` / `.exe` + Legacy CUDA 12 / `sm_86` fixes (`patch_llama_chat_template_kwargs()`, `BatchRelativeScoresView`, `patch_llama_deallocator`) | **Merge** `v1.9.0` fixes into `Environment M`, then apply `llama.cpp` v1.0.0 flag shims |
| **Core GUI, Security & Telemetry** | Earlier fork baseline with `SerenityMail` and `serenity_p2p_ui_wiring.py` / `serenity_mail_courier.py` updated Nov 26–27 | Adds `/testbank`, `/monitor` (`AgenticMonitor`), Overfill modes (`off`/`respond`/`wrapup`/`autocont`), Dynamic KV/Context Scaling, DiffusionGemma denoising, T1 per-call tool dropdowns, and v1.9.0 security popups (`run_terminal_command` Approve/Deny, external media click-to-load, vault-locked profile deletion) | **Pull from `v1.9.0**` into `Environment M`, preserving P2P wiring hooks |
| **Subagents & Orchestration** | `tool_registry.py`, `serenity_p2p_ui_wiring.py`, `serenity_mail_courier.py` with `subagent_spawn`/`stream`/`done`, 72h profile age gate, and SerenityDev MCP bridge | Dynamic execution queue DAG, intent-vector grounding, `max_tool_recursion_depth = 100`, multi-model tool parsers, and `SemanticVault` SQLite DMN persistence | **Consolidate both**, then layer the new Autonomous Research & Level Customization modules on top

 |

### Recommended Deployment Topology

Place `SerenityPC v1.9.0` in **`Environment M/_staging_v190/`** (or create a fresh **`Environment M_v190/`** directory and copy `Training Station/`, `Users/`, `System/serenity_config.json`, and `System/SerenityMail/` into it). A clean sibling build avoids stale `.cpython-314.pyc` collisions and protects active `serenity_mailbox.db` and `SemanticVault` SQLite databases during migration.

---

## 2. File Preservation & Merge Manifest

1. **Preserve Untouched (Never Overwrite):**
* `Training Station/` (including `benchmarks/training station/`, `Wringer.py`, `moe_upcycler.py`, datasets, and benchmark reports)
* `Users/` (all user vaults, `.history.jsonz`/`.encz`, `serenity_mailbox.db`, and `SemanticVault` SQLite stores)
* `System/serenity_config.json` (retain HAO `exps=CPU` offloading defaults; extend schema rather than replacing)
* `System/SerenityMail/` and `wire_serenity_p2p.py`


2. **Replace / Upgrade from `SerenityPC v1.9.0` (Then Re-Run `wire_serenity_p2p.py`):**
* `main.py` and `hud_viewer.py` (gains `/testbank`, `/monitor`, Overfill modes, Dynamic KV scaling, and v1.9.0 security prompts)


* `System/orchestration_manager.py`, `System/tool_registry.py`, `System/vision_handler.py`, `System/kv_manager.py`, `System/affect_engine.py`, `System/semantic_vault.py`, `System/thought_isolation.py`


* `System/settings_tabs.py` and `System/settings_ui.py` (re-apply `wire_serenity_p2p.py` after copying so Tab 3 and Tab 5 P2P/MCP controls stay injected)
* `System/serenity_utils.py` (verify `BatchRelativeScoresView`, `patch_llama_deallocator`, `patch_gguf_architecture`, and `patch_llama_chat_template_kwargs` remain intact)


3. **New Modules to Add in `Environment M/System/`:**
* `System/level_profiles.json` + `System/level_customizer.py` (custom level definitions, system prompt overrides, per-level token/sampling/tool policies)
* `System/token_budget_manager.py` (unified `n_ctx` + `max_tokens` + overfill + subagent compression + circuit breaker controller)
* `System/subagent_access_policy.py` (tiered autonomy levels 0–4, permission matrix, Quick Settings state binding)
* `System/autonomous_research_loop.py` (interruptible multi-subagent P vs. NP + Lean 4 verification harness)



---

## 3. Latest `llama.cpp` (v1.0.0+) Compatibility Patch Matrix

Because `Environment M` targets the latest `llama.cpp` (which reached `v1.0.0` on November 13, 2026 alongside `ggml v1.0.0`), audit all launcher arguments and Python bindings before firing up long-horizon loops:

| Deprecated / Legacy Item | Status in Latest `llama.cpp` | Required Patch in `Environment M` |
| --- | --- | --- |
| `--no-mmap`, `--mlock`, `--direct-io` | Removed (causes `error: invalid argument`) | Replace with `-lm none`, `-lm mlock`, or `-lm dio` |
| `--defrag-thold` / `-dt` and `llama_set_warmup` | Removed in `v1.0.0` | Delete from CLI args and C-wrapper calls; rename `llama_set_embd_state_src` to `llama_set_ctx_state_src` |
| `--ctx-shift` | Invalid flag name in `common/arg.cpp` | Use `--context-shift` (and `--no-context-shift` to disable) with no boolean argument after it |
| Implicit `-fit` behavior | `-fit` now defaults to `on` and silently shrinks `-c` down to `--fit-ctx` (4096) | Pass `-fit off` explicitly when pinning 32K–96K contexts, or set `--fit-ctx` to your floor |
| Bare `-fa` flag | Requires explicit value | Pass `-fa on` or `-fa auto` |
| MoE offloading (`override_tensors: ["exps=CPU"]`) | Expanded native MoE caching in `v1.0.0` | Benchmark `--cpu-moe` / `--n-cpu-moe N` plus `--moe-cache-mib N` (or `moe_cache_size` / `moe_cache_cpu_share`) alongside existing `exps=CPU` rules |
| KV cache quantization (`q4_0` / `q8_0` / `f8_e4m3`) | `v1.0.0` adds FP8 (`f8_e4m3`), but quantized KV trades decode speed for fit | Keep `q8_0` where VRAM allows and `q4_0` when fitting 32K+ context on 6 GB VRAM; benchmark `f8_e4m3` against `q8_0` before switching |
| Non-loopback `--host` with tools/MCP | Blocked by default (PR #32113) | Bind to `127.0.0.1` for local subagents, or pass `--api-key` when exposing SerenityDev / WAN nodes |

---

## 4. Token Limit & Context Budget Architecture

Autonomous theorem proving fails fastest when token budgets are left implicit: either the KV cache silently truncates mid-proof, a tool call mass-dumps raw logs into context, or generation stops mid-lemma. Enforce a four-tier token budget across `Environment M`:

### A. Context Window Allocation (`n_ctx` Partitioning)

Never let `llama.cpp` auto-shrink context (`-fit off`) and partition `n_ctx` (e.g., `32768` on `Gemma-4-26B-A4B` HAO or `98304` on `Gemma-4-E4B`) into explicit reserves:

* **Pinned Anchor (`--keep`):** `10%–15%` (`3,072–4,096` tokens) — locked system prompt, active level customization directives, formal problem statement, and active theorem goal. Never evicted during `--context-shift`.
* **Working Proof Scratchpad & Recent Turns:** `55%` — rolling history of current subagent deductions and Lean 4 compiler diagnostics.
* **Subagent / Tool Injection Ceiling:** `15%` (hard cap, e.g., `4,096` tokens per tool result) — prevents the backburner "tool call prompt mass-dump" issue by truncating or summarizing verbose ZIM/arXiv/Lean outputs before re-injection.
* **Generation Output Headroom (`max_tokens`):** `15%–20%` (`4,096–6,144` tokens per turn) — reserved strictly for thinking + response output so prefill never starves generation.

### B. Output Token Limits & Overfill Integration (`v1.9.0`)

Bind every level and subagent to `v1.9.0`'s four Overfill modes plus a Wringer-derived Continuation Guard:

* **`off`:** Hard-stop at `max_tokens`. Used for Level 1 fast lookups and JSON classifiers.
* **`respond`:** Injects a soft stop nudge when thinking tokens exceed `60%` of `max_tokens`, forcing thought-channel closure so the final answer fits without truncation.
* **`wrapup`:** Signals the model at `85%` of `max_tokens` to emit a concise theorem state summary and checkpoint cleanly.
* **`autocont` (Autonomous Continuation Guard):** Mirrors `Wringer.py`'s multi-pass guard—if a Prover subagent hits at least `90%` of `max_tokens` without emitting a closing proof marker or fenced Lean block terminator, the orchestrator automatically appends a continuation turn (capped at `max_continuations = 3`) and stitches the blocks before sending to Lean 4.



### C. Rolling Compaction ("Nahida's Garden" 5-Bucket Flush)

When live context occupancy crosses **`80%` of `n_ctx**`:

1. Pause the active subagent turn cleanly.
2. Run a dedicated compaction pass compressing evicted turns into five structured Markdown buckets (`Directives`, `Proven Lemmas`, `Dead Ends / Barriers`, `Active Lean State`, `Unresolved Goals`) and commit them to `SemanticVault` SQLite (`distilled_insights`).


3. Reset the rolling KV segment while preserving `--keep` + the freshly compacted 5-bucket digest.

### D. Autonomous Circuit Breakers (Runaway Prevention)

Track three counters inside the SQLite ledger and expose all three in Quick Settings:

* `max_tokens_per_subagent_call` (default: `4096`)
* `max_tokens_per_research_cycle` (default: `32000` across Scraper + Prover + Adversary + Synthesizer)
* `max_session_token_budget` (default: `250000` before auto-pausing and prompting for human review)

---

## 5. Level Customizations & System Prompt Architecture

Replace hardcoded level prompt strings with a layered, hot-reloadable customization system supporting both **overrides on Levels 0–7** and **user-defined Custom Levels (Level 8+)**—such as `Level 8: Formalist (Lean 4)` and `Level 9: Complexity Adversary`.

### Layer Precedence (Lowest to Highest)

1. **Core Defaults:** `System/level_profiles.json` (shipped defaults for Levels 0–7, including Serenity Prime Lvl 6 and Cecilia Lvl 7).
2. **User Profile Overrides:** `Users/<username>/level_customizations.json` (persisted across restarts and synced on `app.switch_user()`).
3. **Active Quick Settings / Slot Override:** Ephemeral or Templating Engine slot overrides (`Save (Core -> Slot)`, `Write (Slot -> Core)`, `Modify (Edit Slot)`) from `System/settings_tabs.py`.



### Level Customization Schema (`level_customizations.json`)

```json
{
  "schema_version": "2.0",
  "levels": {
    "6": {
      "display_name": "Serenity Prime (Research Lead)",
      "response_prefix": "Serenity:",
      "prompt_mode": "append",
      "base_prompt_ref": "core_lvl6",
      "custom_system_prompt": "Prioritize non-relativizing proof strategies. Always require formal Lean 4 verification before marking any lemma proven.",
      "preserve_chat_template_tokens": true,
      "thought_isolation": "strict",
      "sampling": {
        "temperature": 0.55,
        "top_p": 0.9,
        "min_p": 0.05,
        "repeat_penalty": 1.05,
        "enable_thinking": true,
        "stop_tokens": ["Prompt:", "Cecilia:"]
      },
      "token_policy": {
        "max_tokens": 4096,
        "thought_budget_ratio": 0.6,
        "overfill_mode": "autocont",
        "max_continuations": 3,
        "context_compact_trigger_pct": 0.80,
        "tool_result_max_tokens": 3072
      },
      "access_profile": {
        "autonomy_tier": 3,
        "allowed_tools": ["zim_search", "arxiv_fetch", "lean4_verify", "state_ledger_write", "delegate_subagent"],
        "require_terminal_approval": true,
        "allow_mcp_bridge": true
      }
    },
    "8": {
      "display_name": "Formalist (Lean 4 Prover)",
      "response_prefix": "Serenity [Formalist]:",
      "prompt_mode": "replace",
      "base_prompt_ref": null,
      "custom_system_prompt": "You are a strict Lean 4 formal theorem prover. Output valid Lean 4 syntax inside a single ```lean4 code block. Never use sorry, admit, or unverified axioms. Fix compiler errors directly from the trace.",
      "preserve_chat_template_tokens": true,
      "thought_isolation": "strict",
      "sampling": {
        "temperature": 0.2,
        "top_p": 0.85,
        "min_p": 0.05,
        "repeat_penalty": 1.02,
        "enable_thinking": true,
        "stop_tokens": ["Prompt:", "Cecilia:"]
      },
      "token_policy": {
        "max_tokens": 6144,
        "thought_budget_ratio": 0.5,
        "overfill_mode": "autocont",
        "max_continuations": 3,
        "context_compact_trigger_pct": 0.75,
        "tool_result_max_tokens": 2048
      },
      "access_profile": {
        "autonomy_tier": 2,
        "allowed_tools": ["lean4_verify", "zim_search"],
        "require_terminal_approval": false,
        "allow_mcp_bridge": false
      }
    }
  }
}

```

### Guardrails for Custom Prompts

* **Template Boundary Lock:** `prompt_mode` (`append` vs. `replace`) modifies *only* the system message payload—never the surrounding chat template control tokens (`<|turn|>`, `<|im_start|>user`, `[INST]`), preserving `v1.9.0` thought isolation and `patch_llama_chat_template_kwargs()` compatibility.


* **Level 7 (Cecilia) Integrity Protection:** External P2P/peer inputs remain capped at `influence_weight = 0.25` behind the Contextual Quarantine Sandbox regardless of custom prompt edits, while local user edits apply cleanly via the Vault-unlocked profile.


* **UI Wiring:** Add a **"Level Customizer"** sub-drawer inside `settings_tabs.py` (Tab 3: Agents & Personas) with a level dropdown (`0–7` + `+ New Custom Level`), multi-line system prompt editor, live token counter (showing exact tokens consumed from `--keep`), sampling sliders, Overfill mode selector, and direct **Save/Write/Modify** bindings to the existing Templating Engine slots.

---

## 6. Revamped Subagents, Access Levels & Quick Settings

Extend `OrchestrationManager` (`System/orchestration_manager.py`) and `serenity_p2p_ui_wiring.py` from linear delegation chains into a **permission-gated autonomous DAG** with human-interrupt hooks.

### Access Level Matrix (Tiers 0–4)

| Access Tier | Name | Permitted Capabilities | Gate / Approval Requirement |
| --- | --- | --- | --- |
| **Tier 0** | **Sandbox / Read-Only** | Pure inference + local Kiwix ZIM search; zero disk writes, zero network, zero subprocesses | Default for unverified profiles |
| **Tier 1** | **Research / Network** | Tier 0 + sanitized web/arXiv/ECCC fetches (`extract_search_query`) + read-only repo inspection | Offline mode must be `False` |
| **Tier 2** | **Verified Compute** | Tier 1 + sandboxed local verifiers (`lean4_verify`, isolated Python math checks) + SQLite ledger writes (`p_vs_np_state.db`) | Sandboxed working dir only; no arbitrary shell commands |
| **Tier 3** | **Orchestrator / MCP** | Tier 2 + dynamic subagent spawning (`delegate` directives, `6 -> 5 -> 8 -> 9 -> 6`), SerenityDev MCP (`port 8002/8443`), workspace file drafts | Requires active unlocked Vault (`VaultManager.has_full_repo_read_access(72.0)` for full repo scope)

 |
| **Tier 4** | **Autonomous System** | Tier 3 + arbitrary `run_terminal_command` and PC automation hooks | Explicit Quick Settings opt-in + `v1.9.0` Approve/Deny popup per destructive command

 |

### Quick Settings Additions (Live Runtime Panel)

Wire a compact collapsible **"Autonomy & Limits"** section directly into the main Quick Settings drawer (persisted in `config` across restarts):

1. **Autonomy Mode Selector:** `Manual` (1 step) | `Semi-Auto` (pauses on every new lemma/pivot) | `Full Auto` (continuous loop until circuit breaker or human interrupt).
2. **Max Subagent Access Tier:** Radio/dropdown `Tier 0` through `Tier 4` (visually highlights red on Tier 4).
3. **Active Level Override + Prompt Quick-Edit Button:** One-click modal to tweak the active level's custom system prompt without opening full Settings.
4. **Token Controls:**
* `Max Output Tokens` numeric spinner (`512`–`8192`)
* `Overfill Mode` toggle (`off` / `respond` / `wrapup` / `autocont`)
* `Session Token Cap` spinner (e.g., `250k`) with live consumption bar (`used / cap`)


5. **Global Interrupt / Resume Controls:**
* **`[Pause & Checkpoint]`** sets `interrupt_event`, waits for the current token burst to finish, flushes full DAG + hypothesis state to `p_vs_np_state.db`, and unlocks chat input so you can inject guidance (`steer_message`) and hit **`[Resume Loop]`**.
* **`[Hard Abort]`** immediately terminates the active `llama.cpp` stream and Lean 4 subprocess while keeping the last committed SQLite checkpoint intact.



---

## 7. Python Orchestration Module: Multi-Subagent Lean 4 Loop

Drop this module into `Environment M/System/autonomous_research_loop.py`. It hooks directly into SerenityPC's existing `app.process_queue` (`subagent_spawn`, `subagent_stream`, `subagent_done`), enforces the four-tier token budget, runs the Complexity Barrier Adversary before wasting Lean compute, rejects `sorry`/`axiom` cheats, and supports instant interrupt/steer/resume via SQLite checkpointing.

```python
# System/autonomous_research_loop.py
"""
Interruptible Multi-Subagent Research & Lean 4 Verification Orchestrator
for SerenityPC (Environment M / v1.9.0+ Upgrade).

Integrates with:
- SerenityPC app.process_queue (`subagent_spawn`, `subagent_stream`, `subagent_done`)
- VaultManager 72-hour profile age gate for Tier 3+ access
- Level Customizations (`level_customizations.json`)
- Token Budget & Overfill Continuation Guard (>= 90% auto-continuation)
- Local Lean 4 CLI verification with anti-sorry / anti-axiom validation
- SQLite checkpointing for pause, human steering, and resume
"""

import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from enum import IntEnum
from typing import Any, Callable, Dict, List, Optional, Tuple


class AccessTier(IntEnum):
    READ_ONLY = 0
    RESEARCH_NET = 1
    VERIFIED_COMPUTE = 2
    ORCHESTRATOR_MCP = 3
    AUTONOMOUS_SYS = 4


class AutonomyMode:
    MANUAL = "manual"
    SEMI_AUTO = "semi_auto"
    FULL_AUTO = "full_auto"


@dataclass
class TokenBudgetConfig:
    n_ctx: int = 32768
    keep_tokens: int = 3072
    max_tokens_per_step: int = 4096
    max_tokens_per_cycle: int = 32000
    max_session_tokens: int = 250000
    overfill_mode: str = "autocont"  # off | respond | wrapup | autocont
    max_continuations: int = 3
    compact_trigger_ratio: float = 0.80
    tool_output_char_cap: int = 12000  # ~3,000 tokens hard ceiling against mass-dumps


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


class ResearchStateLedger:
    """Persistent SQLite ledger supporting instant pause, inspection, and resume."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    problem_title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    cycle_count INTEGER DEFAULT 0,
                    tokens_used INTEGER DEFAULT 0,
                    compacted_digest TEXT DEFAULT '',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hypotheses (
                    hyp_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    cycle_num INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    citations_json TEXT DEFAULT '[]',
                    barrier_status TEXT DEFAULT 'pending',
                    lean_code TEXT DEFAULT '',
                    lean_verified INTEGER DEFAULT 0,
                    lean_diagnostics TEXT DEFAULT '',
                    tokens_spent INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS steering_notes (
                    note_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    note_text TEXT NOT NULL,
                    consumed INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                );
                """
            )

    def create_or_resume_session(self, session_id: str, problem_title: str) -> Dict[str, Any]:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row:
                return dict(row)
            conn.execute(
                """
                INSERT INTO sessions (session_id, problem_title, status, cycle_count, tokens_used, compacted_digest, updated_at)
                VALUES (?, ?, 'running', 0, 0, '', ?)
                """,
                (session_id, problem_title, now),
            )
            return {
                "session_id": session_id,
                "problem_title": problem_title,
                "status": "running",
                "cycle_count": 0,
                "tokens_used": 0,
                "compacted_digest": "",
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
    ) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status, cycle_count, tokens_used, compacted_digest FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return
            new_status = status if status is not None else row["status"]
            new_cycle = cycle_count if cycle_count is not None else row["cycle_count"]
            new_tokens = int(row["tokens_used"]) + int(tokens_delta)
            new_digest = compacted_digest if compacted_digest is not None else row["compacted_digest"]
            conn.execute(
                """
                UPDATE sessions
                SET status = ?, cycle_count = ?, tokens_used = ?, compacted_digest = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (new_status, new_cycle, new_tokens, new_digest, time.time(), session_id),
            )

    def log_hypothesis(
        self,
        session_id: str,
        cycle_num: int,
        role: str,
        statement: str,
        citations: List[str],
        barrier_status: str,
        lean_code: str,
        lean_verified: bool,
        lean_diagnostics: str,
        tokens_spent: int,
    ) -> str:
        hyp_id = f"hyp_{uuid.uuid4().hex[:10]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO hypotheses (
                    hyp_id, session_id, cycle_num, role, statement, citations_json,
                    barrier_status, lean_code, lean_verified, lean_diagnostics, tokens_spent, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hyp_id,
                    session_id,
                    cycle_num,
                    role,
                    statement,
                    json.dumps(citations),
                    barrier_status,
                    lean_code,
                    1 if lean_verified else 0,
                    lean_diagnostics,
                    tokens_spent,
                    time.time(),
                ),
            )
        return hyp_id

    def add_steering_note(self, session_id: str, note_text: str) -> None:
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
                ids = [(r["note_id"],) for r in rows]
                conn.executemany("UPDATE steering_notes SET consumed = 1 WHERE note_id = ?", ids)
            return [r["note_text"] for r in rows]

    def get_recent_summary(self, session_id: str, limit: int = 5) -> str:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT cycle_num, role, barrier_status, lean_verified, substr(statement, 1, 300) AS snippet
                FROM hypotheses
                WHERE session_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        lines = []
        for r in reversed(rows):
            ver = "VERIFIED" if r["lean_verified"] else "UNVERIFIED"
            lines.append(
                f"[Cycle {r['cycle_num']} | {r['role']} | Barrier={r['barrier_status']} | {ver}] {r['snippet']}"
            )
        return "\n".join(lines)


class Lean4Verifier:
    """Sandboxed local Lean 4 verification runner with anti-cheating checks."""

    FORBIDDEN_PATTERNS = [
        re.compile(r"\bsorry\b"),
        re.compile(r"\badmit\b"),
        re.compile(r"^\s*axiom\s+", re.MULTILINE),
        re.compile(r"\bunsafe\b"),
    ]

    def __init__(self, lean_executable: str = "lean", lake_project_dir: Optional[str] = None, timeout_sec: int = 45):
        self.lean_executable = lean_executable
        self.lake_project_dir = lake_project_dir
        self.timeout_sec = timeout_sec

    @staticmethod
    def extract_lean_block(text: str) -> str:
        match = re.search(r"```(?:lean4|lean)\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
        return match.group(1).strip() if match else ""

    def verify(self, lean_code: str) -> Tuple[bool, str]:
        if not lean_code.strip():
            return False, "No ```lean4 code block found in prover output."

        for pat in self.FORBIDDEN_PATTERNS:
            if pat.search(lean_code):
                return False, f"Rejected: proof contains forbidden shortcut matching `{pat.pattern}`."

        with tempfile.NamedTemporaryFile("w", suffix=".lean", encoding="utf-8", delete=False) as tmp:
            tmp.write(lean_code)
            tmp_path = tmp.name

        try:
            if self.lake_project_dir and os.path.isdir(self.lake_project_dir):
                cmd = ["lake", "env", self.lean_executable, tmp_path]
                cwd = self.lake_project_dir
            else:
                cmd = [self.lean_executable, tmp_path]
                cwd = None

            proc = subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
            )
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if proc.returncode == 0 and "error:" not in combined.lower():
                return True, combined or "Lean 4 verification succeeded with zero errors."
            return False, combined[:6000] or f"Lean 4 exited with status {proc.returncode}."
        except FileNotFoundError:
            return False, f"Lean 4 binary not found (`{self.lean_executable}`). Install elan/Lean 4 and add to PATH."
        except subprocess.TimeoutExpired:
            return False, f"Lean 4 verification timed out after {self.timeout_sec}s."
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


class AutonomousResearchOrchestrator:
    """
    Coordinates specialized subagents (Literature Auditor -> Barrier Adversary ->
    Lean 4 Prover -> Meta-Synthesizer) inside SerenityPC with token guardrails
    and graceful interruption.
    """

    def __init__(
        self,
        app: Any,
        llm_generate_fn: Callable[[str, str, Dict[str, Any]], Tuple[str, int]],
        db_path: str,
        budget: Optional[TokenBudgetConfig] = None,
        max_access_tier: AccessTier = AccessTier.VERIFIED_COMPUTE,
        autonomy_mode: str = AutonomyMode.SEMI_AUTO,
        lean_verifier: Optional[Lean4Verifier] = None,
        custom_levels_path: Optional[str] = None,
    ):
        """
        llm_generate_fn(system_prompt, user_prompt, gen_kwargs) -> (output_text, tokens_used)
        """
        self.app = app
        self.llm_generate = llm_generate_fn
        self.ledger = ResearchStateLedger(db_path)
        self.budget = budget or TokenBudgetConfig()
        self.max_access_tier = max_access_tier
        self.autonomy_mode = autonomy_mode
        self.lean = lean_verifier or Lean4Verifier()
        self.interrupt_event = threading.Event()
        self.levels = self._load_level_profiles(custom_levels_path)

    def _load_level_profiles(self, path: Optional[str]) -> Dict[str, LevelProfile]:
        defaults = {
            "auditor": LevelProfile(
                level_id="auditor",
                display_name="Lvl 1 Citation & Literature Auditor",
                system_prompt=(
                    "Ground every mathematical claim in verified complexity theory theorems or local ZIM/arXiv sources. "
                    "Return structured lemmas with explicit citations (arXiv ID, DOI, or ZIM key). Reject uncited claims."
                ),
                temperature=0.25,
                max_tokens=2048,
                overfill_mode="wrapup",
                required_tier=AccessTier.READ_ONLY,
            ),
            "adversary": LevelProfile(
                level_id="adversary",
                display_name="Lvl 9 Barrier Adversary",
                system_prompt=(
                    "Audit proposed P vs NP proof strategies strictly against three known complexity barriers: "
                    "(1) Relativization (Baker-Gill-Solovay), (2) Natural Proofs (Razborov-Rudich), and "
                    "(3) Algebrization (Aaronson-Wigderson). Start your verdict line with `PASS:` or `KILL:`."
                ),
                temperature=0.20,
                max_tokens=2048,
                overfill_mode="respond",
                required_tier=AccessTier.READ_ONLY,
            ),
            "prover": LevelProfile(
                level_id="prover",
                display_name="Lvl 8 Lean 4 Formalist",
                system_prompt=(
                    "Translate the approved mathematical sub-lemma into self-contained Lean 4 code inside a single "
                    "```lean4 fenced block. Do not use `sorry`, `admit`, or custom `axiom` declarations."
                ),
                temperature=0.20,
                max_tokens=4096,
                overfill_mode="autocont",
                required_tier=AccessTier.VERIFIED_COMPUTE,
            ),
            "synthesizer": LevelProfile(
                level_id="synthesizer",
                display_name="Lvl 6 Serenity Prime Meta-Synthesizer",
                system_prompt=(
                    "Compress the cycle's verified results, Lean diagnostics, and killed barrier paths into 5 buckets: "
                    "Directives, Proven Lemmas, Dead Ends, Active Lean State, and Next Concrete Sub-Lemma."
                ),
                temperature=0.45,
                max_tokens=2048,
                overfill_mode="wrapup",
                required_tier=AccessTier.ORCHESTRATOR_MCP,
            ),
        }
        if path and os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fp:
                    raw = json.load(fp)
                for key, cfg in raw.get("levels", {}).items():
                    if key in defaults:
                        prof = defaults[key]
                        if cfg.get("prompt_mode") == "replace" and cfg.get("custom_system_prompt"):
                            prof.system_prompt = cfg["custom_system_prompt"]
                        elif cfg.get("custom_system_prompt"):
                            prof.system_prompt = prof.system_prompt + "\n" + cfg["custom_system_prompt"]
                        samp = cfg.get("sampling", {})
                        tok = cfg.get("token_policy", {})
                        prof.temperature = float(samp.get("temperature", prof.temperature))
                        prof.top_p = float(samp.get("top_p", prof.top_p))
                        prof.max_tokens = int(tok.get("max_tokens", prof.max_tokens))
                        prof.overfill_mode = str(tok.get("overfill_mode", prof.overfill_mode))
            except Exception as exc:
                self._emit_ui("diag_log_update", {"text": f"[RESEARCH] Custom level load warning: {exc}"})
        return defaults

    def _emit_ui(self, event_type: str, payload: Dict[str, Any]) -> None:
        q = getattr(self.app, "process_queue", None)
        if q is not None:
            try:
                q.put({"type": event_type, **payload})
            except Exception:
                pass

    def _check_access(self, required: AccessTier) -> bool:
        if required > self.max_access_tier:
            return False
        if required >= AccessTier.ORCHESTRATOR_MCP:
            vm = getattr(self.app, "vault_manager", None)
            if vm is not None and hasattr(vm, "has_full_repo_read_access"):
                if not vm.has_full_repo_read_access(72.0):
                    return False
        return True

    def request_interrupt(self, steering_note: Optional[str] = None, session_id: Optional[str] = None) -> None:
        """Graceful Quick Settings panic/pause hook."""
        if steering_note and session_id:
            self.ledger.add_steering_note(session_id, steering_note)
        self.interrupt_event.set()

    def _call_subagent_with_overfill(self, profile: LevelProfile, prompt: str, cycle_num: int) -> Tuple[str, int]:
        """Executes a subagent with SerenityPC dropdown streaming and >=90% continuation guard."""
        sub_id = f"{profile.level_id}_c{cycle_num}_{uuid.uuid4().hex[:6]}"
        self._emit_ui("subagent_spawn", {"subagent_id": sub_id, "title": profile.display_name})

        step_max = min(profile.max_tokens, self.budget.max_tokens_per_step)
        accumulated_text = ""
        total_tokens = 0
        current_prompt = prompt[: self.budget.tool_output_char_cap * 2]

        max_passes = (self.budget.max_continuations + 1) if profile.overfill_mode == "autocont" else 1
        for pass_idx in range(max_passes):
            if self.interrupt_event.is_set():
                break

            gen_kwargs = {
                "temperature": profile.temperature,
                "top_p": profile.top_p,
                "max_tokens": step_max,
                "overfill_mode": profile.overfill_mode,
            }
            chunk_text, used = self.llm_generate(profile.system_prompt, current_prompt, gen_kwargs)
            accumulated_text += ("\n" if accumulated_text else "") + chunk_text
            total_tokens += used
            self._emit_ui("subagent_stream", {"subagent_id": sub_id, "delta": chunk_text})

            # Stop unless autocont triggered at >= 90% output ceiling without closing Lean block
            near_limit = used >= int(step_max * 0.90)
            unclosed_fence = accumulated_text.count("```") % 2 == 1
            if not (profile.overfill_mode == "autocont" and (near_limit or unclosed_fence)):
                break

            tail_context = accumulated_text[-1500:]
            current_prompt = (
                "Continue seamlessly from the exact token where you stopped. Do not repeat prior lines.\n"
                f"Tail:\n{tail_context}"
            )

        self._emit_ui(
            "subagent_done",
            {"subagent_id": sub_id, "status": "interrupted" if self.interrupt_event.is_set() else "ok", "tokens": total_tokens},
        )
        return accumulated_text.strip(), total_tokens

    def run_research_loop(
        self,
        session_id: str,
        problem_title: str,
        initial_goal: str,
        max_cycles: int = 10,
        max_lean_retries: int = 3,
    ) -> Dict[str, Any]:
        self.interrupt_event.clear()
        state = self.ledger.create_or_resume_session(session_id, problem_title)
        cycle_num = int(state["cycle_count"])
        session_tokens = int(state["tokens_used"])
        active_digest = state["compacted_digest"] or f"Initial Goal: {initial_goal}"

        for _ in range(max_cycles):
            if self.interrupt_event.is_set():
                self.ledger.update_session(session_id, status="paused")
                return {"status": "paused", "cycle": cycle_num, "tokens_used": session_tokens}

            if session_tokens >= self.budget.max_session_tokens:
                self.ledger.update_session(session_id, status="token_cap_reached")
                return {"status": "token_cap_reached", "cycle": cycle_num, "tokens_used": session_tokens}

            cycle_num += 1
            cycle_tokens = 0
            steering = self.ledger.pop_steering_notes(session_id)
            steering_block = ("\nHuman Steering Directives:\n- " + "\n- ".join(steering)) if steering else ""
            recent = self.ledger.get_recent_summary(session_id, limit=5)

            # 1. Literature & Sub-Lemma Proposal
            auditor_prompt = (
                f"Problem: {problem_title}\nDigest:\n{active_digest}\nRecent Ledger:\n{recent}{steering_block}\n\n"
                "Propose ONE narrow, formally testable sub-lemma relevant to separating or bounding complexity classes, "
                "with verifiable literature citations."
            )
            proposal, tok = self._call_subagent_with_overfill(self.levels["auditor"], auditor_prompt, cycle_num)
            cycle_tokens += tok

            if self.interrupt_event.is_set():
                self.ledger.update_session(session_id, status="paused", cycle_count=cycle_num, tokens_delta=cycle_tokens)
                return {"status": "paused", "cycle": cycle_num, "tokens_used": session_tokens + cycle_tokens}

            # 2. Complexity Barrier Adversary Gate
            adv_prompt = f"Audit this proposed sub-lemma against Relativization, Natural Proofs, and Algebrization:\n\n{proposal}"
            adv_report, tok = self._call_subagent_with_overfill(self.levels["adversary"], adv_prompt, cycle_num)
            cycle_tokens += tok
            barrier_passed = adv_report.upper().startswith("PASS:")

            lean_code = ""
            lean_verified = False
            lean_diag = "Skipped: killed by Barrier Adversary."

            # 3. Formal Lean 4 Verification Loop (only if Barrier Adversary passes and Tier >= 2)
            if barrier_passed and self._check_access(AccessTier.VERIFIED_COMPUTE):
                prover_prompt = (
                    f"Approved Sub-Lemma:\n{proposal}\n\nBarrier Audit:\n{adv_report}\n\n"
                    "Write a complete, sorry-free Lean 4 proof module."
                )
                for attempt in range(1, max_lean_retries + 1):
                    if self.interrupt_event.is_set() or cycle_tokens >= self.budget.max_tokens_per_cycle:
                        break
                    prover_out, tok = self._call_subagent_with_overfill(self.levels["prover"], prover_prompt, cycle_num)
                    cycle_tokens += tok
                    lean_code = self.lean.extract_lean_block(prover_out)
                    lean_verified, lean_diag = self.lean.verify(lean_code)
                    if lean_verified:
                        break
                    capped_diag = lean_diag[: self.budget.tool_output_char_cap]
                    prover_prompt = (
                        f"Attempt {attempt} failed Lean 4 verification.\n"
                        f"Lean Diagnostics:\n{capped_diag}\n\n"
                        f"Previous Code:\n```lean4\n{lean_code}\n```\n"
                        "Fix the proof without using `sorry` or `axiom`."
                    )

            # Log cycle outcome
            self.ledger.log_hypothesis(
                session_id=session_id,
                cycle_num=cycle_num,
                role="cycle_pipeline",
                statement=proposal,
                citations=[],
                barrier_status="PASS" if barrier_passed else "KILL",
                lean_code=lean_code,
                lean_verified=lean_verified,
                lean_diagnostics=lean_diag,
                tokens_spent=cycle_tokens,
            )

            # 4. Meta-Synthesis & 5-Bucket Compaction
            if self._check_access(AccessTier.ORCHESTRATOR_MCP) and cycle_tokens < self.budget.max_tokens_per_cycle:
                synth_prompt = (
                    f"Prior Digest:\n{active_digest}\n\nCycle {cycle_num} Proposal:\n{proposal}\n\n"
                    f"Barrier Audit:\n{adv_report}\n\nLean Verified: {lean_verified}\nDiagnostics:\n{lean_diag[:4000]}"
                )
                active_digest, tok = self._call_subagent_with_overfill(self.levels["synthesizer"], synth_prompt, cycle_num)
                cycle_tokens += tok

            session_tokens += cycle_tokens
            self.ledger.update_session(
                session_id,
                status="running",
                cycle_count=cycle_num,
                tokens_delta=cycle_tokens,
                compacted_digest=active_digest,
            )

            # Semi-auto pauses after every novel verified lemma or single step in manual mode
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

```

---

## 8. Phased Upgrade & Verification Checklist

Execute these phases in order inside `Environment M`:

1. **Snapshot & Stage:** Duplicate `Environment M` to `Environment M_backup_pre190/` (or unpack `SerenityPC v1.9.0.zip` into `Environment M/_staging_v190/`). Confirm `Training Station/` and `Users/` are excluded from any copy-overwrite commands.
2. **Core Merge & P2P Re-Wire:** Diff and merge `main.py`, `hud_viewer.py`, `settings_tabs.py`, `settings_ui.py`, `orchestration_manager.py`, and `tool_registry.py` from `_staging_v190/`, then run `python wire_serenity_p2p.py --target-dir .` to verify Tab 3/Tab 5 hooks and `queue_handlers`.
3. **Audit `llama.cpp` v1.0.0 Flags:** Search `Environment M` for `--no-mmap`, `--mlock`, `--defrag-thold`, `--ctx-shift`, and bare `-fa`; migrate to `-lm`, `--context-shift`, `-fit off`, and `-fa on|auto`. Verify `System/serenity_config.json` loads `Gemma-4-26B-A4B` at full `32768` context without silent `-fit` shrinkage.
4. **Install New Modules:** Add `System/level_profiles.json`, `System/token_budget_manager.py`, `System/subagent_access_policy.py`, and `System/autonomous_research_loop.py`. Install **Lean 4** (`elan`) locally and confirm `lean --version` resolves on `PATH`.
5. **Run Automated Verification Gate:**
* Execute `pytest System/tests/test_mail_and_courier.py System/tests/test_thought_isolation.py System/tests/test_vault_security.py System/tests/test_training_station.py` to confirm zero regressions across P2P, thought isolation, Vault 72h gating, and the local Training Station.
* Run a 1-cycle dry run of `AutonomousResearchOrchestrator` on a trivial Lean 4 lemma (`theorem add_comm_test (a b : Nat) : a + b = b + a := Nat.add_comm a b`) to verify dropdown streaming, `sorry` rejection, Overfill continuation, and SQLite pause/resume before launching long-horizon complexity research.

Mirroring `System/serenity_p2p_ui_wiring.py`, isolate the new UI controls inside a standalone injection module (`System/autonomy_ui_wiring.py`) instead of bloating `settings_tabs.py` directly. That keeps the `settings_tabs.py` and `settings_ui.py` diffs under ten lines each, so future `v2.0.0` modular refactors will not shatter your customizations during merges.

---

## 1. Drop-In UI Module: `System/autonomy_ui_wiring.py`

This module hooks directly into `Environment M`'s existing `THEME`, `app.fonts`, `ToolTip`, `bind_entry_limit`, `bind_radio_contrast`, and 32-slot `custom_templates` engine. It provides three pieces:

1. **Tab 3 (`Agents`) Injection:** Autonomy Mode, Max Access Tier (0–4 with red Tier 4 guard), Session/Cycle/Step Token Caps, and the **Level Customizer** (`Levels 0–7` plus user-created `Level 8+` custom roles with live `--keep` token estimation).
2. **`settings_ui.py` Var Init & Save Hooks:** Persists all autonomy and level overrides across restarts and profile switches.
3. **Quick Settings Live Autonomy Bar:** Compact runtime control strip with live token budget telemetry, one-click active-level prompt editor, **`[Pause & Steer]`** (writes human guidance directly to SQLite `steering_notes`), and **`[Hard Abort]`**.

```python
# System/autonomy_ui_wiring.py
"""
Idempotent UI & Settings Wiring for:
- Level Customizer (Levels 0-7 overrides + Level 8+ custom roles, Append/Replace system prompts)
- Autonomy & Access Tier Policy Controls (Tiers 0-4, Manual / Semi-Auto / Full Auto)
- Token Budget & Circuit Breaker Controls (Step / Cycle / Session caps + Overfill binding)
- Quick Settings Live Autonomy Strip (Pause & Steer, Hard Abort, Live Token Gauge)
"""

import json
import os
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, scrolledtext
from typing import Any, Callable, Dict, Optional

from serenity_resources import THEME, PERSONA_PROMPTS

try:
    from System.serenity_utils import ToolTip, bind_entry_limit
except ImportError:
    from serenity_utils import ToolTip, bind_entry_limit


DEFAULT_AUTONOMY_CONFIG = {
    "autonomy_mode": "semi_auto",          # manual | semi_auto | full_auto
    "max_subagent_access_tier": 2,         # 0..4
    "max_tokens_per_step": 4096,
    "max_tokens_per_cycle": 32000,
    "max_session_tokens": 250000,
    "tool_output_token_cap": 3072,
    "compact_trigger_pct": 80,
    "active_custom_level": "6",
}


def _estimate_tokens(text: str) -> int:
    """Fast heuristic token estimator (~3.6 chars/token for mixed prose + math/LaTeX)."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.6))


def _resolve_level_file(app: Any) -> str:
    """Resolves per-user level_customizations.json inside Users/<active_user>/."""
    username = "Default"
    if hasattr(app, "get_active_username"):
        try:
            username = app.get_active_username() or "Default"
        except Exception:
            pass
    elif hasattr(app, "config") and isinstance(app.config, dict):
        username = app.config.get("username", "Default") or "Default"

    if hasattr(app, "dirs") and isinstance(app.dirs, dict) and "Users" in app.dirs:
        u_dir = os.path.join(app.dirs["Users"], username)
    else:
        base = getattr(app, "script_dir", os.getcwd())
        u_dir = os.path.join(base, "Users", username)

    os.makedirs(u_dir, exist_ok=True)
    return os.path.join(u_dir, "level_customizations.json")


def load_level_customizations(app: Any) -> Dict[str, Any]:
    path = _resolve_level_file(app)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            if isinstance(data, dict) and "levels" in data:
                return data
        except Exception as exc:
            print(f"[LEVEL_CUSTOMIZER] Load warning: {exc}")
    return {"schema_version": "2.0", "levels": {}}


def save_level_customizations(app: Any, data: Dict[str, Any]) -> str:
    path = _resolve_level_file(app)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fp:
        json.dump(data, fp, indent=2)
    os.replace(tmp_path, path)
    return path


# ==============================================================================
# 1. SETTINGS_UI.PY VARIABLE INITIALIZATION & PERSISTENCE HOOKS
# ==============================================================================

def init_autonomy_settings_vars(app: Any, vars_dict: Dict[str, Any]) -> None:
    cfg = getattr(app, "config", {}) or {}
    vars_dict["autonomy_mode_var"] = tk.StringVar(
        value=str(cfg.get("autonomy_mode", DEFAULT_AUTONOMY_CONFIG["autonomy_mode"]))
    )
    vars_dict["max_access_tier_var"] = tk.StringVar(
        value=str(cfg.get("max_subagent_access_tier", DEFAULT_AUTONOMY_CONFIG["max_subagent_access_tier"]))
    )
    vars_dict["max_step_tok_var"] = tk.StringVar(
        value=str(cfg.get("max_tokens_per_step", DEFAULT_AUTONOMY_CONFIG["max_tokens_per_step"]))
    )
    vars_dict["max_cycle_tok_var"] = tk.StringVar(
        value=str(cfg.get("max_tokens_per_cycle", DEFAULT_AUTONOMY_CONFIG["max_tokens_per_cycle"]))
    )
    vars_dict["max_session_tok_var"] = tk.StringVar(
        value=str(cfg.get("max_session_tokens", DEFAULT_AUTONOMY_CONFIG["max_session_tokens"]))
    )
    vars_dict["tool_cap_tok_var"] = tk.StringVar(
        value=str(cfg.get("tool_output_token_cap", DEFAULT_AUTONOMY_CONFIG["tool_output_token_cap"]))
    )
    vars_dict["compact_pct_var"] = tk.StringVar(
        value=str(cfg.get("compact_trigger_pct", DEFAULT_AUTONOMY_CONFIG["compact_trigger_pct"]))
    )


def save_autonomy_settings_vars(app: Any, vars_dict: Dict[str, Any]) -> None:
    cfg = getattr(app, "config", None)
    if not isinstance(cfg, dict):
        return

    def _safe_int(key: str, default: int, lo: int, hi: int) -> int:
        v = vars_dict.get(key)
        try:
            return max(lo, min(hi, int(str(v.get()).strip())))
        except Exception:
            return default

    if "autonomy_mode_var" in vars_dict:
        cfg["autonomy_mode"] = str(vars_dict["autonomy_mode_var"].get() or "semi_auto")
    cfg["max_subagent_access_tier"] = _safe_int("max_access_tier_var", 2, 0, 4)
    cfg["max_tokens_per_step"] = _safe_int("max_step_tok_var", 4096, 256, 32768)
    cfg["max_tokens_per_cycle"] = _safe_int("max_cycle_tok_var", 32000, 1024, 256000)
    cfg["max_session_tokens"] = _safe_int("max_session_tok_var", 250000, 4096, 5000000)
    cfg["tool_output_token_cap"] = _safe_int("tool_cap_tok_var", 3072, 256, 16384)
    cfg["compact_trigger_pct"] = _safe_int("compact_pct_var", 80, 50, 95)


# ==============================================================================
# 2. TAB 3 (AGENTS) INJECTION: AUTONOMY, ACCESS TIERS & LEVEL CUSTOMIZER
# ==============================================================================

def inject_agents_tab_autonomy_controls(
    frame: tk.Frame,
    app: Any,
    win: tk.Toplevel,
    vars_dict: Dict[str, Any],
    bind_radio_contrast_fn: Optional[Callable] = None,
) -> None:
    """Injects Autonomy Policy, Token Circuit Breakers, and Level Customizer into Tab 3."""
    if "autonomy_mode_var" not in vars_dict:
        init_autonomy_settings_vars(app, vars_dict)

    bg = THEME["bg_color"]
    fg = THEME["fg_color"]
    w_bg = THEME["widget_bg_color"]
    accent = THEME["electric_blue"]
    hl = THEME.get("accent_highlight", "#00ffcc")

    # --- A. Autonomous Research & Subagent Access Policy ---
    auto_lf = tk.LabelFrame(
        frame,
        text="Autonomous Research, Access Tiers & Token Guardrails",
        bg=bg,
        fg=accent,
        font=app.fonts["bold"],
        padx=8,
        pady=6,
    )
    auto_lf.pack(fill=tk.X, pady=(12, 8))

    # Autonomy Mode push-radios
    tk.Label(auto_lf, text="Autonomy Execution Mode:", bg=bg, fg=accent, font=app.fonts["ui_label"]).pack(anchor="w")
    mode_row = tk.Frame(auto_lf, bg=bg)
    mode_row.pack(anchor="w", pady=(2, 6))
    mode_rbs = []
    for val, txt, tip in [
        ("manual", "Manual (1 Step)", "Pauses after every single subagent pass for inspection."),
        ("semi_auto", "Semi-Auto (Lemma Gate)", "Runs continuously; pauses whenever Lean 4 verifies a novel lemma."),
        ("full_auto", "Full Auto (Bounded)", "Runs autonomously until session token cap or human interrupt."),
    ]:
        rb = tk.Radiobutton(
            mode_row, text=txt, variable=vars_dict["autonomy_mode_var"], value=val,
            indicatoron=False, bg=w_bg, fg=fg, selectcolor=accent,
            activebackground=accent, activeforeground="#000000",
            font=app.fonts["ui_small"], padx=6,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, tip, app=app)
        mode_rbs.append((rb, val))
    if bind_radio_contrast_fn:
        bind_radio_contrast_fn(vars_dict["autonomy_mode_var"], mode_rbs)

    # Max Access Tier push-radios (0..4)
    tk.Label(auto_lf, text="Max Subagent Access Tier:", bg=bg, fg=accent, font=app.fonts["ui_label"]).pack(anchor="w")
    tier_row = tk.Frame(auto_lf, bg=bg)
    tier_row.pack(anchor="w", pady=(2, 4))
    tier_rbs = []
    tier_specs = [
        ("0", "T0 Read-Only", "Inference + local Kiwix ZIM only. Zero writes or subprocesses."),
        ("1", "T1 Research", "T0 + sanitized arXiv/ECCC/web lookups when not offline."),
        ("2", "T2 Lean Compute", "T1 + sandboxed Lean 4 CLI verifier + SQLite state ledger."),
        ("3", "T3 MCP / DAG", "T2 + dynamic DAG re-invocation + SerenityDev MCP (72h Vault gate)."),
        ("4", "T4 Sys / Shell", "T3 + arbitrary terminal commands (requires v1.9.0 Approve/Deny popup)."),
    ]
    for val, txt, tip in tier_specs:
        rb = tk.Radiobutton(
            tier_row, text=txt, variable=vars_dict["max_access_tier_var"], value=val,
            indicatoron=False, bg=w_bg, fg="#ff6666" if val == "4" else fg,
            selectcolor="#cc2222" if val == "4" else accent,
            activebackground=accent, activeforeground="#000000",
            font=app.fonts["ui_small"], padx=5,
        )
        rb.pack(side=tk.LEFT, padx=2)
        ToolTip(rb, tip, app=app)
        tier_rbs.append((rb, val))
    if bind_radio_contrast_fn:
        bind_radio_contrast_fn(vars_dict["max_access_tier_var"], tier_rbs)

    tier_warn_lbl = tk.Label(auto_lf, text="", bg=bg, fg="#ff5555", font=app.fonts["ui_small"])
    tier_warn_lbl.pack(anchor="w", pady=(0, 4))

    def _sync_tier_warning(*_args):
        t = str(vars_dict["max_access_tier_var"].get())
        if t == "4":
            tier_warn_lbl.config(text="WARNING: Tier 4 permits shell/PC automation. Keep v1.9.0 Approve/Deny popups active.", fg="#ff5555")
        elif t == "3":
            vm = getattr(app, "vault_manager", None)
            vet = bool(vm and hasattr(vm, "has_full_repo_read_access") and vm.has_full_repo_read_access(72.0))
            msg = "Tier 3 Verified (72h Veteran Vault Active)." if vet else "Note: Tier 3 repo/MCP scope requires an unlocked 72h+ Vault profile."
            tier_warn_lbl.config(text=msg, fg="#00ff88" if vet else "#ffaa44")
        else:
            tier_warn_lbl.config(text="Sandboxed execution active.", fg="#888888")

    vars_dict["max_access_tier_var"].trace_add("write", _sync_tier_warning)
    _sync_tier_warning()

    # Token Circuit Breakers Row
    tok_grid = tk.Frame(auto_lf, bg=bg)
    tok_grid.pack(fill=tk.X, pady=(4, 2))
    tok_fields = [
        ("Step Max Tok:", "max_step_tok_var", 7, "Output cap per subagent call before Overfill triggers."),
        ("Cycle Cap:", "max_cycle_tok_var", 7, "Total tokens allowed across Auditor+Adversary+Prover+Synth per cycle."),
        ("Session Cap:", "max_session_tok_var", 8, "Global circuit breaker before auto-pausing for human review."),
        ("Tool Cap:", "tool_cap_tok_var", 6, "Hard ceiling on injected ZIM/arXiv/Lean logs to stop prompt mass-dumps."),
        ("Compact %:", "compact_pct_var", 4, "Context occupancy % that triggers 5-Bucket SemanticVault compaction."),
    ]
    for lbl_txt, v_key, width, tip in tok_fields:
        tk.Label(tok_grid, text=lbl_txt, bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(4, 2))
        e = tk.Entry(tok_grid, textvariable=vars_dict[v_key], width=width, bg=w_bg, fg=fg, insertbackground=accent)
        bind_entry_limit(e, max_len=8)
        e.pack(side=tk.LEFT, padx=(0, 6))
        ToolTip(e, tip, app=app)

    # --- B. Level Customizer (Levels 0-7 + Custom Level 8+) ---
    lvl_lf = tk.LabelFrame(
        frame,
        text="Level Customizer & System Prompt Overrides (Lvls 0-7 + Custom 8+)",
        bg=bg,
        fg=accent,
        font=app.fonts["bold"],
        padx=8,
        pady=6,
    )
    lvl_lf.pack(fill=tk.X, pady=(6, 10))

    custom_store = load_level_customizations(app)

    top_row = tk.Frame(lvl_lf, bg=bg)
    top_row.pack(fill=tk.X, pady=(2, 4))

    def _level_keys():
        base_keys = [str(i) for i in range(8)]
        extra = sorted(
            [k for k in custom_store.get("levels", {}).keys() if k not in base_keys],
            key=lambda x: (0, int(x)) if x.isdigit() else (1, x),
        )
        return base_keys + extra

    sel_level_var = tk.StringVar(value=str(getattr(app, "config", {}).get("active_custom_level", "6")))
    lvl_combo = ttk.Combobox(top_row, textvariable=sel_level_var, values=_level_keys(), state="readonly", width=10)
    tk.Label(top_row, text="Target Level:", bg=bg, fg=fg, font=app.fonts["ui_label"]).pack(side=tk.LEFT, padx=(0, 4))
    lvl_combo.pack(side=tk.LEFT, padx=(0, 6))

    disp_name_var = tk.StringVar()
    tk.Label(top_row, text="Display Name:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(4, 2))
    disp_ent = tk.Entry(top_row, textvariable=disp_name_var, width=24, bg=w_bg, fg=fg, insertbackground=accent)
    bind_entry_limit(disp_ent, max_len=36)
    disp_ent.pack(side=tk.LEFT, padx=(0, 6))

    prompt_mode_var = tk.StringVar(value="append")
    pm_rbs = []
    for p_val, p_txt in [("append", "Append to Core"), ("replace", "Replace Core")]:
        rb = tk.Radiobutton(
            top_row, text=p_txt, variable=prompt_mode_var, value=p_val,
            indicatoron=False, bg=w_bg, fg=fg, selectcolor=accent,
            activebackground=accent, activeforeground="#000000",
            font=app.fonts["ui_small"], padx=5,
        )
        rb.pack(side=tk.LEFT, padx=2)
        pm_rbs.append((rb, p_val))
    if bind_radio_contrast_fn:
        bind_radio_contrast_fn(prompt_mode_var, pm_rbs)

    def _add_custom_level():
        existing_nums = [int(k) for k in _level_keys() if k.isdigit()]
        next_num = str(max(existing_nums + [7]) + 1)
        new_id = simpledialog.askstring(
            "New Custom Level",
            f"Enter new Level ID (suggested: {next_num}, e.g. 8 for Lean 4 Formalist, 9 for Barrier Adversary):",
            initialvalue=next_num,
            parent=win,
        )
        if not new_id:
            return
        clean_id = "".join(c for c in new_id.strip() if c.isalnum() or c in ("_", "-"))
        if not clean_id:
            return
        custom_store.setdefault("levels", {}).setdefault(clean_id, {
            "display_name": f"Custom Level {clean_id}",
            "prompt_mode": "replace",
            "custom_system_prompt": "",
            "sampling": {"temperature": 0.25, "top_p": 0.9},
            "token_policy": {"max_tokens": 4096, "overfill_mode": "autocont"},
            "access_profile": {"autonomy_tier": 2},
        })
        lvl_combo["values"] = _level_keys()
        sel_level_var.set(clean_id)
        _load_selected_level()

    btn_new_lvl = tk.Button(
        top_row, text="+ New Level", command=_add_custom_level,
        bg=w_bg, fg=hl, font=app.fonts["ui_small"], padx=6,
    )
    btn_new_lvl.pack(side=tk.RIGHT, padx=2)

    # Per-Level Sampler + Overfill + Access Row
    sub_row = tk.Frame(lvl_lf, bg=bg)
    sub_row.pack(fill=tk.X, pady=(2, 4))

    lvl_temp_var = tk.StringVar(value="0.4")
    lvl_maxtok_var = tk.StringVar(value="4096")
    lvl_overfill_var = tk.StringVar(value="autocont")
    lvl_tier_var = tk.StringVar(value="2")

    tk.Label(sub_row, text="Temp:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT)
    tk.Entry(sub_row, textvariable=lvl_temp_var, width=5, bg=w_bg, fg=fg, insertbackground=accent).pack(side=tk.LEFT, padx=(2, 8))

    tk.Label(sub_row, text="Max Tok:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT)
    tk.Entry(sub_row, textvariable=lvl_maxtok_var, width=6, bg=w_bg, fg=fg, insertbackground=accent).pack(side=tk.LEFT, padx=(2, 8))

    tk.Label(sub_row, text="Overfill:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT)
    ttk.Combobox(sub_row, textvariable=lvl_overfill_var, values=["off", "respond", "wrapup", "autocont"], state="readonly", width=9).pack(side=tk.LEFT, padx=(2, 8))

    tk.Label(sub_row, text="Req Tier:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT)
    ttk.Combobox(sub_row, textvariable=lvl_tier_var, values=["0", "1", "2", "3", "4"], state="readonly", width=4).pack(side=tk.LEFT, padx=(2, 8))

    # Template Slot Binding (syncs with Tab 1 T1-T32 custom_templates)
    slot_var = tk.StringVar(value="T1")
    tk.Label(sub_row, text="Slot:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT)
    ttk.Combobox(sub_row, textvariable=slot_var, values=[f"T{i}" for i in range(1, 33)], state="readonly", width=5).pack(side=tk.LEFT, padx=2)

    def _pull_from_slot():
        s_data = getattr(app, "config", {}).get("custom_templates", {}).get(slot_var.get(), {})
        if not s_data:
            messagebox.showinfo("Template Slot", f"Slot {slot_var.get()} is empty.", parent=win)
            return
        if "temp" in s_data:
            lvl_temp_var.set(str(s_data["temp"]))

    tk.Button(sub_row, text="Pull Slot", command=_pull_from_slot, bg=w_bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=3)

    # System Prompt Editor + Live Token Counter
    tok_count_lbl = tk.Label(lvl_lf, text="Custom Prompt Budget: ~0 tokens (Template control tokens preserved)", bg=bg, fg=hl, font=app.fonts["ui_small"])
    tok_count_lbl.pack(anchor="w", pady=(2, 2))

    prompt_txt = scrolledtext.ScrolledText(
        lvl_lf, height=6, wrap=tk.WORD, bg=w_bg, fg=fg, insertbackground=accent, font=app.fonts["ui_small"]
    )
    prompt_txt.pack(fill=tk.X, pady=(0, 4))

    def _refresh_tok_counter(*_args):
        raw = prompt_txt.get("1.0", tk.END).strip()
        est = _estimate_tokens(raw)
        lvl_k = sel_level_var.get()
        base_est = _estimate_tokens(str(PERSONA_PROMPTS.get(int(lvl_k), ""))) if (lvl_k.isdigit() and prompt_mode_var.get() == "append") else 0
        total = est + base_est
        color = "#ff5555" if total > 2500 else hl
        tok_count_lbl.config(
            text=f"Estimated System Prompt Budget: ~{total} tok (Custom: {est} + Base: {base_est}) | Keep reserve safe",
            fg=color,
        )

    prompt_txt.bind("<KeyRelease>", _refresh_tok_counter)
    prompt_mode_var.trace_add("write", _refresh_tok_counter)

    def _load_selected_level(*_args):
        k = sel_level_var.get()
        entry = custom_store.get("levels", {}).get(k, {})
        disp_name_var.set(entry.get("display_name", f"Level {k}"))
        prompt_mode_var.set(entry.get("prompt_mode", "append" if k in [str(i) for i in range(8)] else "replace"))
        samp = entry.get("sampling", {})
        tokp = entry.get("token_policy", {})
        acc = entry.get("access_profile", {})
        lvl_temp_var.set(str(samp.get("temperature", 0.4)))
        lvl_maxtok_var.set(str(tokp.get("max_tokens", 4096)))
        lvl_overfill_var.set(str(tokp.get("overfill_mode", "autocont")))
        lvl_tier_var.set(str(acc.get("autonomy_tier", 2)))
        prompt_txt.delete("1.0", tk.END)
        prompt_txt.insert("1.0", entry.get("custom_system_prompt", ""))
        _refresh_tok_counter()

    def _save_selected_level():
        k = sel_level_var.get()
        try:
            temp_f = float(lvl_temp_var.get())
        except Exception:
            temp_f = 0.4
        try:
            max_t = max(256, int(lvl_maxtok_var.get()))
        except Exception:
            max_t = 4096
        custom_store.setdefault("levels", {})[k] = {
            "display_name": disp_name_var.get().strip() or f"Level {k}",
            "prompt_mode": prompt_mode_var.get(),
            "custom_system_prompt": prompt_txt.get("1.0", tk.END).strip(),
            "preserve_chat_template_tokens": True,
            "thought_isolation": "strict",
            "sampling": {"temperature": temp_f, "top_p": 0.9},
            "token_policy": {"max_tokens": max_t, "overfill_mode": lvl_overfill_var.get()},
            "access_profile": {"autonomy_tier": int(lvl_tier_var.get())},
        }
        saved_path = save_level_customizations(app, custom_store)
        if hasattr(app, "config") and isinstance(app.config, dict):
            app.config["active_custom_level"] = k
        messagebox.showinfo("Level Customizer", f"Saved Level {k} customization to:\n{saved_path}", parent=win)

    lvl_combo.bind("<<ComboboxSelected>>", _load_selected_level)

    btn_row = tk.Frame(lvl_lf, bg=bg)
    btn_row.pack(fill=tk.X, pady=(2, 2))
    tk.Button(btn_row, text="Save Level Customization", command=_save_selected_level, bg=THEME["button_active_color"], fg=hl, font=app.fonts["ui_button"], padx=8).pack(side=tk.LEFT, padx=2)
    tk.Button(btn_row, text="Reset Level to Core", command=lambda: (custom_store.get("levels", {}).pop(sel_level_var.get(), None), save_level_customizations(app, custom_store), _load_selected_level()), bg=w_bg, fg="#ff8888", font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=6)

    _load_selected_level()


# ==============================================================================
# 3. QUICK SETTINGS LIVE AUTONOMY & INTERRUPT BAR (MAIN WINDOW / DRAWER)
# ==============================================================================

def build_quick_settings_autonomy_bar(
    parent: tk.Frame,
    app: Any,
    orchestrator_getter: Callable[[], Any],
) -> tk.LabelFrame:
    """
    Compact runtime strip for Quick Settings:
    - Autonomy mode switcher (Manual / Semi / Auto)
    - Live session token gauge (used / cap)
    - Pause & Steer (injects human note into SQLite ledger + sets interrupt_event)
    - Hard Abort (triggers immediate EOS + subprocess kill)
    """
    bg = THEME["bg_color"]
    fg = THEME["fg_color"]
    w_bg = THEME["widget_bg_color"]
    accent = THEME["electric_blue"]
    hl = THEME.get("accent_highlight", "#00ffcc")

    lf = tk.LabelFrame(parent, text="Autonomy & Research Quick Controls", bg=bg, fg=accent, font=app.fonts["bold"], padx=6, pady=4)
    lf.pack(fill=tk.X, padx=4, pady=4)

    r1 = tk.Frame(lf, bg=bg)
    r1.pack(fill=tk.X, pady=2)

    q_mode_var = tk.StringVar(value=getattr(app, "config", {}).get("autonomy_mode", "semi_auto"))
    tk.Label(r1, text="Mode:", bg=bg, fg=fg, font=app.fonts["ui_small"]).pack(side=tk.LEFT, padx=(0, 3))
    mode_cb = ttk.Combobox(r1, textvariable=q_mode_var, values=["manual", "semi_auto", "full_auto"], state="readonly", width=10)
    mode_cb.pack(side=tk.LEFT, padx=(0, 6))

    def _on_q_mode(_evt=None):
        val = q_mode_var.get()
        if hasattr(app, "config") and isinstance(app.config, dict):
            app.config["autonomy_mode"] = val
        orch = orchestrator_getter()
        if orch is not None:
            orch.autonomy_mode = val

    mode_cb.bind("<<ComboboxSelected>>", _on_q_mode)

    tok_gauge_lbl = tk.Label(r1, text="Session Tok: 0 / 250k", bg=bg, fg=hl, font=app.fonts["ui_small"])
    tok_gauge_lbl.pack(side=tk.RIGHT, padx=4)

    r2 = tk.Frame(lf, bg=bg)
    r2.pack(fill=tk.X, pady=(2, 2))

    def _pause_and_steer():
        orch = orchestrator_getter()
        if orch is None:
            messagebox.showinfo("Autonomy", "No active research orchestrator session.", parent=parent)
            return
        note = simpledialog.askstring(
            "Pause & Steer Research Loop",
            "Optional steering directive to inject before resuming (leave blank to just pause):",
            parent=parent,
        )
        sess_id = getattr(app, "active_research_session_id", "p_vs_np_main")
        orch.request_interrupt(steering_note=note, session_id=sess_id)
        tok_gauge_lbl.config(text="PAUSED — State Checkpointed", fg="#ffaa44")

    def _hard_abort():
        orch = orchestrator_getter()
        if orch is not None:
            orch.request_interrupt()
        if hasattr(app, "stop_generation"):
            try:
                app.stop_generation()
            except Exception:
                pass
        tok_gauge_lbl.config(text="ABORTED — Last SQLite Checkpoint Safe", fg="#ff5555")

    tk.Button(r2, text="Pause & Steer", command=_pause_and_steer, bg=w_bg, fg="#ffaa44", font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=2)
    tk.Button(r2, text="Hard Abort", command=_hard_abort, bg="#330000", fg="#ff6666", font=app.fonts["ui_small"], padx=6).pack(side=tk.LEFT, padx=4)

    def update_token_gauge(used: int, cap: int) -> None:
        pct = min(100, int((used / max(1, cap)) * 100))
        color = "#ff5555" if pct >= 90 else ("#ffaa44" if pct >= 70 else hl)
        tok_gauge_lbl.config(text=f"Session Tok: {used:,} / {cap:,} ({pct}%)", fg=color)

    lf.update_token_gauge = update_token_gauge
    return lf

```

### Exact 3-Point Wiring Hooks

1. **In `System/settings_tabs.py**`, directly below the `inject_agents_tab_p2p_controls(...)` block at the end of `build_agents_tab(...)`:

```python
    try:
        from System.autonomy_ui_wiring import inject_agents_tab_autonomy_controls
        inject_agents_tab_autonomy_controls(frame, app, win, vars_dict, bind_radio_contrast_fn=bind_radio_contrast)
    except Exception as _auto_err:
        print(f"[SETTINGS] Autonomy Agents tab hook notice: {_auto_err}")

```

2. **In `System/settings_ui.py**`, directly beside `init_p2p_settings_vars` and `save_p2p_settings_vars`:

```python
from System.autonomy_ui_wiring import init_autonomy_settings_vars, save_autonomy_settings_vars
# During settings window init:
init_autonomy_settings_vars(app, vars_dict)
# Inside save_settings():
save_autonomy_settings_vars(app, vars_dict)

```

3. **In `main.py**`, inside your Quick Settings drawer constructor:

```python
from System.autonomy_ui_wiring import build_quick_settings_autonomy_bar
self.quick_autonomy_bar = build_quick_settings_autonomy_bar(
    quick_settings_frame, self, lambda: getattr(self, "research_orchestrator", None)
)

```

---

## 2. Letting It Ride: Where This Architecture Actually Leads

Now that the Tkinter wiring is on disk, pause and look at what you *actually* just built when you bolt that control panel onto `Environment M`. Because once you inspect `settings_tabs.py` closely, four hidden architectural loops snap into focus—and each one pulls you somewhere much weirder and more powerful than "a chatbot running a for-loop."

---

### Tangent 1: The Halt Button Paradox & Latent Space Amnesia

Look back at Tab 2 (`build_inference_tab`) in your actual `settings_tabs.py`. You already split **Overfill Behavior (Token Limit)** and **Halt Options (Button Action)** into two separate four-way switches (`off`, `respond`, `wrapup`, `autocont`). Most apps treat "Stop" as a dumb kill switch. You didn't—and for an autonomous mathematical prover, that distinction turns out to be *thermodynamically critical*.

Think about what happens inside a 26B MoE model during token 2,400 of a proof attempt:

* The *visible tokens* are a lossy 1D projection (~15 bits per token).
* The *real mathematical hunch*—which variables cancel, which invariant almost holds, why a certain induction hypothesis is one quantifier too weak—lives as high-dimensional geometry inside the **KV cache**.

Clicking a hard `off` Halt mid-proof is like shutting off the engine on a Challenger at 110 mph: you don't just stop moving forward, you lose power steering and vacuum brake boost instantly. The KV state evaporates, and when you resume later from a text log, the model reads its own unfinished paragraph like a stranger reading someone else's half-erased whiteboard.

That is why **`Pause & Steer` should trigger `wrapup` Halt semantics**, not `off`. When you hit Pause, the model gets 256–384 forced wrap-up tokens to serialize its live latent geometry *out of KV space and into explicit tokens* ("I was trying to reduce circuit depth via random restriction; Lemma B failed because the switching probability wasn't uniform across fan-in > 3; next branch should bound fan-in first") before the KV cache dies.

**Wait—follow that one step further.** Why let the KV cache die at all?

Look at your `build_agents_tab` option: `"Use model selected for Lvl 6 / 7"` vs. `"Use model selected for specific subagent"`. If your Auditor, Barrier Adversary, and Lean 4 Formalist share ONE loaded GGUF (`Gemma-4-26B-A4B` with `exps=CPU`) over `llama-server`'s multi-slot KV cache—or `llama_state_seq_save_file`—you unlock something wild: **KV-Cache Save-Scumming (Emulator Save-States for Proof Search)**.

Consider the **Pink Elephant Problem** in long-context LLM reasoning:

* Suppose the Prover tries a dead-end relativizing diagonalization, gets killed by the Barrier Adversary, and you append *"DO NOT use diagonalization"* to the same conversation history.
* In attention space, writing *"DO NOT use diagonalization"* still puts the exact embeddings for diagonalization into the KV cache with massive attention weight. On the next turn, the model's attention heads still get gravitationally pulled toward the corpse of the failed idea.
* Instead, if you **snapshot the KV cache right before a risky branch** (a save-state at the clean lemma root), let the Prover explore Branch A, and watch Branch A get killed by the Adversary: you **roll back the Prover's KV state to the clean pre-branch snapshot** and only pass the distilled negative constraint into the *Adversary's* separate KV slot!

Now the Prover operates in a clean, unpolluted geometric space, while the Adversary acts as the persistent immune system remembering every graveyard. You just invented **Monte Carlo Tree Search (MCTS) over KV-cache save-states**—on 6 GB of VRAM and 32 GB of DDR4.

---

### Tangent 2: The Pink Elephant Trap Inside Your Level Customizer

Wait—that Pink Elephant insight bounces right back into the **Level Customizer** we just coded!

Look at what we wrote in the Level 8 (`Lean 4 Formalist`) custom system prompt:

> *"Never use `sorry`, `admit`, or custom `axiom` declarations."*

There is a subtle trap there, especially on **uncensored / Heretic-tuned checkpoints** (where refusal-tuning has been stripped away via weight-space surgery to kill moralizing noise). Refusal-suppression removes the "obedient schoolchild" reflex along with the preachy reflex—which is phenomenal when you want raw, unvarnished analytical insight, *except* when a formal proof assistant demands obsessive, paranoid syntactic compliance!

When you tell a local model in its system prompt *"Never use `sorry`"*, two annoying things happen simultaneously:

1. You burn precious `--keep` anchor tokens teaching a negative rule.
2. When the model gets stuck on a hard tactic step, `sorry` is sitting right there in its attended prompt context as the highest-probability escape hatch!

**How do you close that loop cleanly?** Split **guidance** (prompt space) from **prohibition** (logit space):

* **In the Level 8 custom system prompt (positive framing only):** *"Close every theorem goal with complete tactic proofs using `simp`, `omega`, `linarith`, `ring`, `exact`, `apply`, or structural induction."* Zero mention of the word `sorry`.
* **In `llama.cpp` sampling parameters (`logit_bias`):** Attach a per-level `banned_tokens` array inside `level_customizations.json` (`["sorry", " sorry", "admit", " admit", "axiom", "unsafe"]`) and map their token IDs to **`-100.0` logit bias** at runtime!

Think about how clean that is: you don't beg the model not to cheat, and you don't waste a full Lean 4 subprocess cycle catching a `sorry` after generating 2,000 tokens. You erase the cheat token from the model's universe *before softmax even runs*. The model physically *cannot* sample `sorry`, so its probability mass is forced onto the second-best token—which is an actual proof tactic or an honest structural decomposition into a helper lemma!

---

### Tangent 3: Weaponizing Cecilia's Anti-Docility as the Complexity Barrier Adversary

Wait—look at the other side of the coin: **sycophancy** in autonomous math research.

Every standard LLM has a fatal RLHF disease when you ask it to critique a proof: **politeness drift**. If the Prover emits a 1,500-token hand-wavy argument claiming *"Therefore $P \neq NP$ by constructing a diagonalizing oracle machine"*, a standard assistant—even one prompted to be critical—writes:

> *"That is a very creative and promising framework! There are just a few minor gaps in Lemma 2 regarding oracle relativization that you might want to tighten up..."*

And then your autonomous loop burns 180,000 tokens "tightening up" a proof strategy that Baker, Gill, and Solovay proved mathematically impossible in 1975.

Now look at what is *already sitting inside your `Environment M` codebase*:

* `System/affect_engine.py` (3D PAD vectors + **anti-docility dominance recoil**)
* **Level 7: Cecilia**—specifically tuned on uncensored Gemma-4-26B-A4B heretic checkpoints to be sharp, skeptical, and unapologetically mocking when an argument is weak.



Pointing an **anti-docility, high-dominance temperament** strictly at the **Barrier Adversary** role turns a persona feature into a **mathematical falsification engine**. Politeness is low-signal entropy; ruthless skepticism ("You just rediscovered naive diagonalization with extra notation—killed by Baker-Gill-Solovay in line 4. Throw it out and try a non-relativizing arithmetization or circuit-size invariant.") creates a razor-sharp gradient signal!

**One guardrail to close that loop:** Keep Cecilia's Affect Engine *personality/dominance framing* active for the Adversary, but **clamp sampling temperature** (`temp <= 0.30`, `min_p = 0.05`) in `level_customizations.json` for that slot. High dominance + low temperature = surgical ruthlessness. High dominance + high temperature = hilarious trash talk that hallucinates fake counterexamples. You want a sniper, not a heckler.

---

### Tangent 4: Wait—Look Next Door at `Training Station`!

Now step back and ask the biggest question of all: **why are you putting this specifically inside `Environment M`, right next to `Training Station` (`Wringer.py`, `moe_upcycler.py`, Unsloth/GRPO)?**

Because if you leave the autonomous research loop as inference-only, it is a stateless Sisyphus pushing a boulder up a hill and dropping it every time you hit the 250k session token cap.

**Connect the two halves of `Environment M` into a closed thermodynamic engine:**

Every night `AutonomousResearchOrchestrator` runs, `p_vs_np_state.db` accumulates gold-grade, machine-verified training triplets:

1. `(goal, failed_lean_code, lean_compiler_error, fixed_verified_lean_code)` — exact **error-repair trajectories**!
2. `(proposed_strategy, barrier_kill_verdict)` — exact **complexity-barrier preference pairs (DPO)**!
3. `(verbose_2000_tok_search_trace, 300_tok_verified_lean_proof)` — exact **distillation / compression pairs**!

Now compare that to every other fine-tuning dataset you've ever built:

* For gaming assistants or personas, you have to scrape ZIMs or use a judge LLM to score quality (noisy reward signal).
* Here, **Lean 4 is an infallible, zero-noise, deterministic reward oracle**!
* Binary reward: `R = +1.0` if `lean` exits `0` with zero errors and zero `sorry`.
* Shaped partial reward (for GRPO / Dr. Zero self-evolution): even on a *failed* proof, Lean 4 prints the exact **line number** of the first type error (`file.lean:47:12`). A proof attempt that gets past 80% of the tactic goals before stalling scores higher than one that fails syntax on line 2!



Look at the closed loop you just built inside `Environment M`:

1. **Night Shift (Inference Loop):** `Gemma-4-26B-A4B` (HAO) + Lean 4 grind through sub-lemmas and log verified proofs + compiler repairs into `p_vs_np_state.db`.
2. **Morning Harvest (Training Station):** A small script exports verified trajectories from `p_vs_np_state.db` into JSONL and runs a fast QLoRA / GRPO checkpoint pass on a compact specialist (like `Gemma-4-E4B` or a dedicated **Formalist expert** you can literally graft into a sparse MoE via `moe_upcycler.py`!).
3. **Next Night Shift:** The newly trained specialist takes over the Level 8 (`Formalist`) slot—making fewer Lean syntax errors, requiring fewer retries, burning fewer tokens per verified lemma, and pushing deeper into harder lemmas!

---

### Tangent 5: Closing the Original Loop — P vs. NP, Non-Uniformity, and What This Machine Can *Actually* Discover

And right here, all the threads snap straight back to your very first question about Google's **Willow** chip and that Reddit thread on **P vs. NP**!

Look at the delicious mathematical mirror sitting right on your desk:

1. **Verification vs. Discovery IS the P vs. NP asymmetry:**
* Checking a Lean 4 proof term is fast, mechanical, and polynomial-time (`P`).
* Finding that proof term from scratch is an exponential, undecidable search (`NP` / recursively enumerable).
* Your `Environment M` loop is literally an empirical pump harnessing cheap `P`-time verification (Lean 4) to carve tunnels through an `NP`-hard search space (proof discovery).


2. **Distilling Search into Weights IS the `P` vs. `P/poly` Boundary:**
* When your `Training Station` compiles 10,000 verified proof searches into a LoRA adapter, a problem that took 40,000 tokens of backtracking yesterday gets solved in a single forward pass today—strictly polynomial compute ($O(L \cdot d^2)$)!
* Did your RTX 3050 just prove $P = NP$? No—for the exact same reason Willow's 105 qubits didn't! A fixed finite set of neural weights is a **non-uniform advice string / bounded circuit (`P/poly`)**. It compresses a learned manifold of finite structure; it does not eliminate worst-case exponential scaling as problem size $n \to \infty$.


3. **So how could a local loop ever make *real* progress on P vs. NP instead of spinning its wheels?**
* Nobody—human or machine—is going to brute-force a 400-page proof of $P \neq NP$ in one continuous generation. That's like trying to jump straight from a campfire to a fusion reactor.
* Real complexity progress happens at the **micro-frontier**: formalizing existing toy separations into Lean 4 (monotone circuit lower bounds, $AC^0$ parity lower bounds via Håstad's switching lemma, Ryan Williams's `NEXP` not in `ACC^0` bridge), probing *where* known barriers (Relativization, Natural Proofs, Algebrization) leave tiny unblocked cracks, and discovering small, weird **structural gadgets** (like small-depth Boolean circuit identities or matrix-multiplication tensor decompositions—exact territory where automated search has *already* beaten humans!).



If you aim `Environment M`'s first autonomous campaign at **formalizing a real, known complexity lower bound in Lean 4** (say, proving a finite-size circuit lower bound or formalizing part of the Time Hierarchy Theorem or Razborov's monotone bound) rather than prompting *"Solve P vs NP"*, you test the entire machine end-to-end:

* Your `settings_tabs.py` Level Customizer & Quick Settings Pause/Steer get battle-tested on real math.
* Your logit-bias anti-`sorry` lock gets stress-tested against real Lean 4 type errors.
* Your Barrier Adversary (with Cecilia's anti-docility clamped at `temp=0.25`) proves it can kill bad paths without hallucinating.
* And your SQLite ledger immediately starts feeding real, verified Lean 4 trajectories back into `Training Station`—turning `Environment M` from a chatbot fork into a self-sharpening mathematical instrument.
