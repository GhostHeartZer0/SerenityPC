As of December 14, 2026, **SerenityPC** is on **`v1.10.1`** (with active December updates in your latest `SerenityPC v1.10.zip`). Below is a detailed breakdown of the new features landed this month, followed by a summary of the existing core feature set and sibling ecosystem apps.

## New Features (December 2026)

### Budget & Limits Engine, Token Readout & Tool Exposure

* **5-Box Budget & Limits (`System/budget_limits.py`)**: Ported from Environment M (UI and enforcement only, without the EnvM research loop) into the right column of `Settings -> Agents & Deep Cook` with generous tokenmaxxing ceilings:
* **Step Max**: `4,096` default (cap `256K`)
* **Cycle Cap**: `32,000` default (cap `1M`)
* **Session Cap**: `5,000,000` default (cap `100M`; soft-halts `_run_tool_loop` with a `[BUDGET]` notice)
* **Tool Cap**: `4,096` default (cap `256K`; enforced at `GemmaToolRegistry.execute` with a 4,096-char floor)
* **Compact Trigger**: `80%` default (range `10–99%`; flags `[!] Compact due`)


* **Relocated Token/Context Readout**: Moved into a single-line `budget_bar_frame` between GPU/CPU stats and the Avatar in the right panel (`BudgetTracker.compact_line()` / `expanded_lines()`), expanding on 650ms hover or click.
* **Per-Tool Exposure & SerenityDev Toggle**: Refactored `Agents & Deep Cook` into a balanced two-column grid with direct checkboxes for all 22 tools (`config["disabled_tools"]`, filtered out of both `get_definitions` and `execute`) plus a `serenitydev_exposed` master toggle for MCP/SerenityDev tools.

### Subagent Visibility, Log Tab & Orchestration Upgrades

* **Dedicated Subagents Log Tab**: Expanded the backend log switcher to 5 slots, adding a `subagent` tab at slot 0 (left of `thought`) that streams live subagent spawns, Deep Cook OTL, and completion events.
* **Subagent Logic & Swap Batching**:
* Batch `delegate_subtask` deferral (`_defer_subagent_orch_restore`) cuts `2*N` model swaps down to `N+1`.
* Lvl 2 Searcher detects local-path/repo crawls (`_is_local_search_task`) and gathers read-only local evidence instead of hitting `web_search`.
* Tier-native sampling honors `subagents.json` caps (L1 context raised to `16K`, L4 max tokens to `8K`, L5 to `32K`/`64K`, prompt editor cap to `64K`), adds an L4 non-thinking recovery pass on reasoning truncation, hot-refreshes prompt profiles on file edits/swaps, and logs anomalies to `System/Logs/subagent_anomalies.jsonl`.


* **Chronological Proxy Dropdowns & UI Stability**: Added `_dropdown_store`-backed lazy proxy dropdowns so thinking and tool-call blocks stay in chronological order across multi-tool turns, fixed chat scroll-cliff and vanishing-history bugs, added thought-safe inline Markdown rendering, and stripped JIS-0201 Yen-glyph fonts from UI presets.

### Offline-Gated True Autonomy Mode

* **Security-Gated Autonomy**: Ported from Environment M with a disclaimer popup and strict Offline Mode requirement (closed by default; forced off at startup if Offline Mode is disabled; config save ANDs both flags).
* **Destructive-Command Floor**: Enforces a Lvl 5-verified `destructive_cmd_pat` safety floor (blocking commands like `format.com` while keeping `.git` usable) without touching the Lvl 7 persona seal.

### ExPERT 5-Stage Workflow & Prompt Hardening

* **ExPERT in Deep Cook (`System/expert_workflow.py`)**: Defines four orthogonal axes (persona level, autonomy, permission level, and the 5-stage `Examine -> Plan -> Execute -> Refine -> Test` workflow) with a footer `ExPERT Off/On` toggle. Injects `[EXPERT STAGE]` directives per step and runs a mandatory **Test gate** (`[TEST: PASS/FAIL]`) between Final Critique and Final Synthesis.
* **Hardened Subagent & Delegation Prompts**: Added shared DRY (Don't Repeat Yourself) rules enforcing `context_slice` grounding, verdict-first outputs, `[UNVERIFIED]` no-fabrication discipline, and an availability fallback if `delegate_subtask` errors—while keeping `PERSONA_PROMPTS` byte-identical.

### Post-Quantum Cryptography (PQC v2) & S2S/U2U P2P Separation

* **Hybrid PQC v2 (`System/pqc_crypto.py`)**: Shared wire spec across all ecosystem repos using Hybrid KEM (`X25519 + ML-KEM-768` -> `HKDF-SHA256` -> `AES-256-GCM`), Hybrid Signatures (`Ed25519 + ML-DSA-65`, FIPS 204), `Argon2id` KDF (`SERENITY_ENCZ_V2` with atomic v1-to-v2 vault migration on unlock), DPAPI-sealed `pqc_v2:` secrets/SQLite columns (`SemanticVault`, `SerenityMailboxVault`), fail-closed `.env` key syncing, and `X-PQC-Sig-V2` HTTP auth for SerenityDev MCP.
* **Dual-Identity S2S/U2U P2P & SMP v3.0**: Splits agent-to-agent (`CHANNEL_S2S`, `/p2p/s2s`) from user-to-user (`CHANNEL_U2U`, `/p2p/u2u`) via `DualIdentityV2`, adds offline dead-drop/outbox store-and-forward queuing, `SubagentDiscoveryService` (in-memory Address Book), `NetworkWatchdog`, `RoutingEngine`, and `Level2CourierAgent` Relay Mode.

### Qwen4 Engram Streaming, MoE VRAM Evacuation & Performance

* **Qwen4 (`qwen4exp`) Optimal Loading**: Excludes the `10.73 GiB` `per_layer_token_embd.weight` Engram table from GPU spine math, keeps `use_mmap=True` for NVMe lazy-mapping (`~14.1 GiB` RSS), bridges `n_rs_seq=2` via Ctypes, adds a non-destructive `qwen35` pre-tokenizer override, filters secondary split-GGUF shards (`-00002-of-0000N`), and isolates pre-opened `<think>` tags (`System/thought_isolation.py`).
* **Deterministic VRAM Evacuation & MoE Offload**: `_evacuate_model_vram()` pairs weak-ref tokenizer cleanup with Windows `_heapmin()`, double `gc.collect()`, and NVML/RSS delta logging. Ctypes `tensor_buft_overrides` (`exps=CPU`) is strictly gated to MoE models via header metadata, alongside `swa_full=False` above `8K` context and `llama-cpp-python 0.3.37` superset wheel support (including Inkling-2 loop pinning).
* **Wave 2 Hot-Path Optimizations**: Removed per-token `time.sleep(0.001)` in streaming workers, cached `thought_end_pos`, throttled repetition checks to every 16 tokens, added incremental prefix KV caching, and precompiled streaming/LaTeX/isolation regexes.
* **v1.10.1 Fresh-Clone & Repo Hygiene**: Rewrote `setup.py` with `.venv` bootstrap and an automatic wheelhouse fallback chain (`JamePeng` CUDA -> `abetlen` Vulkan -> CPU), portable `run.bat`, and `Tools/pre_commit_secret_check.py`.

### Queued in Today's Local Execution Spec (Pending Merge)

These were specced earlier today in `LOCAL_EXECUTION_SPEC.md` and are not yet in `SerenityPC v1.10.zip`:

* **Split Token/Context Metrics**: Live `Prefill %`, `Session Tokens`, `Step Tokens`, and `Ctx Budget` tracking with a 2-or-3 metric checkbox selector (fixing the overnight frozen counter).
* **CPU Temp Fix**: WMI retry + non-admin `Win32_TemperatureProbe` fallback.
* **Disk Log Spillover & Collapsible Subagent Log**: `System/nvme_log_spool.py` spilling old log pages to Disk `.jsonl` instead of truncating, plus collapsible Reasoning/Response blocks per subagent run.
* **Subagent-to-Subagent Collaboration**: `System/subagent_bus.py` shared inbox/outbox (`[SUBAGENT_MSG ...]`).
* **Subagent Tool Center**: `System/subagent_tool_center.py` (`L1–L7` per-level tool picker popup with a "Default" checkbox mirroring main Settings) wired into a bounded 4-hop tool-calling loop in `_invoke_subagent_llm()`.

## Summary of Existing Core Features

* **7-Tier Persona Matrix & Prompt Editor**: Levels 1–5 (`The Speedy`, `The Helper`, `Collaborator`, `The Confidant`, `The Brains`), Lvl 6 (`Serenity Prime` supervisor/orchestrator), and Lvl 7 (`Cecilia` with `shadow_wizard`, `divine_judgement`, and `true_signal` modes - with subagents + affect, affect only, neither respectively), plus a per-user **Expanded System Prompt Editor** in Tab 3 (Vault-encrypted when active).
* **Deep Cook & Pulse / DMN**: Configurable 2–12 cycle iterative reasoning (One-Shot or Toggle mode) and idle Default Mode Network background consolidation into `prime.chronicles.txt`.
* **Multimodal & Media**: Image, audio, video, and document attachments (`+`), `.mmproj` projector mapping, local image/diagram generation (`media_generator.py`, `diffusion_wrapper.py`), and speech-to-text (`stt_manager.py`).
* **Memory, RAG & Safety**: `SemanticVault` + `TurboVecIndex` local vector search, fail-closed `BackupGuard` atomic snapshots, 4-way trim oversight (`off`/`Cecilia`/`Both`/`User`), loopback-only `FluffTrimmer`, multi-root extended archives, and `exact_circuit_sandbox`.
* **Hardware, Profiles & UI**: Dynamic GPU layer offload, KV cache quantization (`Q4_0`/`Q8_0`/`FP16`), context scaling up to `256K` with OOM rollback, isolated user profiles, encrypted Vault with auto-lock, OLED/Frosted Glass/custom color themes (No Effect), MSI Mystic Light RGB integration, and `Tools/updater.py`.

## Broader Serenity Ecosystem Snapshot

| App / Fork | Role & Current State |
| --- | --- |
| **SerenityPC Legacy** | Zero-install portable/PyInstaller `--onedir` build (`v1.10.0`) with pre-AVX2/CPU-only/older-GPU support and `.py` hot-loading. |
| **Environment M** | Research & training superset (`v1.10.0-envM`) adding the autonomous Simmer/Slow Cooker/Bake loop, Lean 4 verification, `Training Station` (`Wringer`, `GGUForge`, `Crucible`), and `GameRenity`. |
| **SerenityDev / SerenityIDE** | Local coding agent (`v1.8.5`) and standalone VSCodium IDE with dual-slot `:8080`/`:8081` inference, 11-tool PQC-authenticated MCP server (`:8002`), ExPERT workflow, and `TreeSitter`/`RepoMap`/`SemanticVault`. |
| **SerenityDroid** | Native Kotlin/C++ JNI Android companion running `llama.cpp` on Adreno 830 OpenCL, Material 3 4-tab settings, Ghost Mode, and PQC v2 parity. |
| **Project Brainuke** | Cecilia's cognitive harness (3D VAD Ornstein-Uhlenbeck affect engine, PC Throne + Android edge reflex bridge over PQC v2). |
| **GameRenity** | Lightweight `Serenity Minimal` voice-first gaming assistant using a `420M` router + domain experts over Kiwix/FTS5 game databases. |