# Changelog

## [2026-12-27] — Multi-Instance Subagents, Immediate Delegation UI, Quick Settings Halt, `research_lifecycle`, DMN Scan & KV Cache Hit %
- **Multi-Instance Subagent Contexts (`System/orchestration_manager.py`, `System/tool_registry.py`)**: Added `InstanceContextStore` for task-specific disk context (`Lvl 1_1`, `Lvl 1_2`, `new`, `reset`) with per-orchestrator ownership isolation (`Lvl 7` override) and `delegate_subtask` `instance_id`/`context_action` args.
- **Immediate Delegation Preview (`main.py`)**: `_handle_tool_call_ui_start` renders `delegate_subtask` level, `instance_id`, `task_description`, `search_query`, and `context_slice` into the dropdown body immediately on dispatch.
- **Quick Settings Halt Behavior (`main.py`, `System/settings_tabs.py`, `System/settings_ui.py`)**: Added `halt_behavior` (`off`/`wrapup`/`autocont`/`respond`) to Quick Settings popup + Additional Settings checkboxes.
- **`research_lifecycle` Handler & DMN Workspace Scan Fix (`main.py`)**: Registered `"research_lifecycle"` in `ui_handlers` + `_handle_research_lifecycle`, and added `_scan_dmn_workspace_nodes` using relative path parts so `C:\Users\...` workspaces no longer simmer on `0` nodes.
- **KV Cache Hit Rate % Tracking (`System/budget_limits.py`, `System/settings_tabs.py`, `main.py`)**: Added `BudgetTracker.record_kv_cache_hit()` / `kv_cache_session_hit_pct()`, `kv_cache_hit_pct` HUD metric, and `_compute_kv_prefix_match()` prefix tracking in `_open_guarded_chat_stream`.
- **Verified**: `py_compile` clean; `pytest` 5 suites (**59 passed, 0 failed**).

## [2026-12-25] — Settings Reorganization (`Security, Access & Limits`), Subagent Limits + 85%/95% Warnings, Master Tool Exposure & 2026-12-25 Parity Port
- **2026-12-25 Parity Port from Environment M (`System/thought_isolation.py`, `System/fluff_trimmer.py`, `System/synthesis_handler.py`, `System/vision_handler.py`, `System/autonomy_core.py`, `System/budget_limits.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `System/tool_trace.py`, `main.py`)**:
  - Synced thought-leak isolation + quoted-marker protection (`protect_quoted_markers` / `strip_reasoning`), unconditional `_NEVER_STOP_STRINGS` inline-think stop-string hygiene + `_is_pos_in_code` backtick holding, line-based generous tool limits (`truncate_by_lines`, `read_file` 2000/4000, `list_directory` 1000, `tool_output_token_cap=32768`), and subagent auto-continuation (`out_meta` `finish_reason`/`tokens_generated`).
- **Subagent Token Limits (Never Truncated + 85%/95% Warnings), Master Tool Exposure & Settings Reorganization (`System/budget_limits.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `System/autonomy_ui_wiring.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`)**:
  - Added L1–L6 Subagent Token Limits in Settings with live 85%/95% warnings and zero-truncation (`_run_until_complete` up to 64 continuations, `delegate_subtask` bypasses `tool_output_guard`/`enforce_tool_cap`/`_cap_obs`).
  - Renamed Tab 5 to **Security, Access & Limits** (`"Security,\nAccess & Limits"`) with **Tool Call Access Tier (0-5)**, **Budget & Limits**, **Subagent Token Limits**, and **Tool Call Exposure** + **Master Toggle** (`tool_exposure_enabled`); moved **Normal Generation Formatting** and **Deep Cook Formatting / Stream Pacing** to Tab 2 (**Inference & Execution**).
- **Verified**: `py_compile` clean; 10 targeted pytest suites (**136 passed, 0 failed**).

## Current Version: [v1.10.6]

- **Persona-Aware S2S Sender Identity — packet #58 (tri-repo parity)**: Local Lvl↔Lvl S2S envelopes were stamped with the app-level user handle (`config.json` username `GhostHeartZer0` / `serenity_5c1a3c159019`) instead of the sending persona — every internal message showed the EnvM user ID as From. Fix: new `SerenityMailboxVault.persona_sender_name()` classmethod (`System/serenity_mail_courier.py`) resolves S2S sender `name` via `_LOCAL_LVL_CANON` (e.g. "Serenity Lvl 3 (Collaborator)", "Serenity Prime (Lvl 6)"); U2U keeps the user handle by design; `dispatch_peer_packet` + `relay_envelope` now use it so the original persona survives multi-hop relays. `peer_id`/`fp_v2`/signature fields untouched — crypto integrity preserved. Patched across SerenityPC, Environment M, and SerenityPC Local Legacy couriers; py_compile clean + functional verification (s2s/L3, s2s/L6, u2u, None/out-of-range fallback). Notes: active on app restart; historical packets keep old stamps (re-stamp migration pending EnvM unlock). TODO ledger corrections: `read_file` param-drop item marked stale (fixed in v1.10.5); subagent-log `\n` item tag inverted at HEAD — mechanism already fixed, remainder is feature wishlist.

### Version: [v1.10.5]

- **Operation Security Unrestriction — LES009 Tool & Command Approval System (Tri-Repo Parity: `main.py`, `System/autonomy_core.py`, `System/autonomy_ui_wiring.py`, `System/budget_limits.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/tests/test_les009_security_unrestriction.py`)**:
  - **Level 5 Unrestricted Autonomy Tier**: Six-tier `AccessTier` (0–5) in `autonomy_core.py` with backward-compatible `AccessTier.*` aliases, `SECURITY_LEVEL_DESCRIPTIONS`, `is_security_unrestricted()` (unifying `max_subagent_access_tier >= 5` and legacy `operation_security_unrestriction`), and Level 5 bypass in `check_access_tier`, `BudgetTracker` (`can_escalate`/`status_line`/`compact_line`), `GemmaToolRegistry.execute` (`allowed_tools`), `main.py` (`_is_valid_call`/session cap), `_check_file_access`, and `handle_run_terminal_command` (`[LEVEL 5][UNRESTRICTED]`). Tier radios 0–5 in `autonomy_ui_wiring.py` with `(0, 5)` clamp, Level 5 warning, and Quick Settings `orch.max_access_tier` sync.
  - **Allowlist / Denylist Governance & Level 4 High-Risk Prompt**: Config defaults + `save_config` persistence for `tool_command_allowlist`, `tool_command_denylist`, `max_subagent_access_tier`, and `operation_security_unrestriction`; multi-segment denylist-first / allowlist-auto-approve precedence in `handle_run_terminal_command` (Level 5 bypasses both; fixed pre-audit leak where denylist blocked Level 5); Level 4 auto-approves non-high-risk commands and prompts (never session-cached, fail-closed headless) on actual high-risk `sec_err`. `_check_file_access` updated with Level 5 bypass, exact/path/glob matching (no verb-substring collisions), Level 4 read/list auto-allow, and popup allowlist/denylist/timeout handling.
  - **Approval Popups & Timeout ≠ Denial (LES009)**: Added `Allow & Allowlist` and `Deny & Denylist` buttons to `_confirm_terminal_command` and `_confirm_file_access` in `main.py`; 120s unanswered dialogs across `_confirm_terminal_command`, `_confirm_file_access`, and `_confirm_inline_python` return `'approval_timeout'` and emit `[APPROVAL TIMEOUT]` in `tool_registry.py` — never `[USER DENIED]`.
  - **Tab 5 Governance UI**: Two-column **Allowlist (green) / Denylist (red)** Listbox in `settings_tabs.py` (Security tab) with guarded Add/Del persistence via `app.save_config()`.
  - **Verified**: `py_compile` clean; `SerenityPC` & `Local Legacy` `System/tool_registry.py` byte-identical (SHA-256 `a2fac8d4f1314c9c...`); 10 targeted suites (**131 passed, 0 failed** incl. new 10-test `test_les009_security_unrestriction.py` and `test_security_hardening.py` 100% green); full suite **570 passed, 2 skipped, 1 failed** (only pre-existing v1.10.4 `test_mail_and_courier.py::test_4_quarantine_sandbox_and_72h_probationary_gate`).

- **Tool-Trace Persistence, Context Replay, Runtime Grounding & Inline UI Togglebox (Tri-Repo Parity: `System/tool_trace.py` (new), `main.py`, `SerenityPC.spec`, `System/tests/test_tool_trace.py` (new))**:
  - **Rule #2 — Combating Misrepresentation**: `System/tool_trace.py` persists compact per-turn `tool_trace` receipts (`name`, `args` values clamped ≤120 chars, `ok`, `exit_code`, `ms`, ISO `ts`, `digest` ≤240 chars) attached to the assistant message in `.history.jsonz` / `.history.encz`. `make_digest` summarizes observations (`OK | <collapsed preview> | N chars`); legacy entries load cleanly (`[]`), and `inject_receipts` is non-mutating. Added `'System.tool_trace'` to `SerenityPC.spec` `hiddenimports`.
  - **Context Replay**: `_run_tool_loop` resets `self._turn_tool_trace` per turn; `_run_tool_loop_step` records freshly executed calls (cached skips excluded); turn commit attaches `tool_trace` and clears the buffer. `_get_contextual_history_messages` wraps **all four** non-empty return paths in `inject_receipts` (fixed missed `history_usage in ("window", "current_window")` branch), replaying `[Executed tool calls this turn]` into context while reasoning blocks stay stripped.
  - **Runtime Grounding Line**: `_generation_worker` appends the factual local-process grounding line gated on `tool_registry` availability.
  - **Inline UI Togglebox & Live-Bug Fix**: `_render_messages_to_active_chat` resets `hist.config(state='normal')` per message (fixing `_apply_markdown` disabled-state drops) and renders a collapsed `▶ N tool call(s) (X.Xs)` pill (`kind="tool_trace"`) via `_create_proxy_dropdown` + `_dropdown_button_label` (fixed initial button text in `_create_proxy_dropdown` using `_dropdown_button_label` so collapsed pills render `▶` immediately, verified on real Tk `cget("text")`).
  - **Verified**: `test_tool_trace.py` + `test_chronological_proxy_dropdowns.py` **11/11 passed** across SerenityPC, Environment M, and Local Legacy.

### Version: [v1.10.4]

- **3-Tier Popup-First Terminal Guard, Shell Parsing & PS 5.1 Chaining (`System/tool_registry.py`, `main.py`, `System/tests/test_v1103_dmn_and_security.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Collapsed `run_terminal_command` into three tiers so useful dev/coding commands never flat-reject before user approval: **Tier 1 Auto-Allow** (`is_auto_allowed_terminal_command`: workspace reads, `2>&1`/`2>$null`, read-only pipes/filters, POSIX `grep`/`rg`/`sed -n`/`awk`/`find`/`wc`/`head`/`tail`/`diff`, read-only `git`, `pip list`/`show`/`check`/`freeze`, `python -m pytest`/`unittest`/`py_compile`, safe `cd` + benign `$env:`/`KEY=VAL` chains), **Tier 2 Interactive 3-Way Popup** (upgraded `_confirm_terminal_command` to thread-safe `Allow Once` / `Allow for This Session` / `Deny` modal with per-category session memory and non-fatal recovery hints across `$(...)`, heredocs/here-strings, file redirections, mutating `git`, `pip install`, `python -c`, workspace deletes, dynamic `cd`, external reads, and flagged True Autonomy commands when UI is present), and **Tier 3 Hard Floor** (OS/disk/drive-root disasters, credential/key/vault exfil, offline network egress, and headless unattended fallback).
  - Fixed `split_shell_segments` splitting on `&` inside `2>&1`/`1>&2`, added `_adapt_ps51_command` for Windows PowerShell 5.1 `&&`/`||` and leading `KEY=VAL` env prefixes, added `/cwd/` + `/drive/` + `~` normalization and `read_file` optional `start_line`/`end_line` handling, and added 1-line recovery hints on PowerShell missing-command / bash-`<<` errors.
  - Verified: `py_compile` clean; 7 targeted security/terminal pytest suites passed across `SerenityPC` (79), `Environment M` (74, 1 skipped), and `SerenityPC Local Legacy` (79).

- **Inline Python 3-Way Approval Prompt & Non-Fatal Denial (`System/tool_registry.py`, `main.py`, `System/tests/test_v1103_dmn_and_security.py`)**:
  - Replaced flat inline-Python (`python -c` / `python3 -c` / `py -c`) rejection with a thread-safe 3-way approval modal (`_confirm_inline_python`: `Allow Once`, `Allow for This Session` in-memory only, `Deny`) and optional config-only `allow_inline_python: bool = False` gate.
  - On deny or headless mode, `run_terminal_command` now returns a structured non-fatal JSON error (`status="denied"`, `non_fatal=True`) guiding the agent to write a temp `.py` file or use file tools, while keeping all secret/key/path-sandbox/allowlist checks intact.

- **Extra Allowed Roots UI, 3-Way External File Access Popup & `/cwd/` Mapping (`main.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `System/tests/test_security_hardening.py`, `System/tests/test_todo_fixes.py`, `System/tests/test_v1103_dmn_and_security.py`, `System/tests/test_security_audit_v190.py`, `System/tests/test_native_tools_and_powershell.py`, `System/tests/test_patch_file_tool.py`)**:
  - Removed workspace/expanded-root/72h directory confinement from `_is_sandboxed_path` while preserving secret-file (`.env`, vault DBs, `*.encz`/`*.dpapi`/keys, `config.json[.bak]`), `.git/hooks` / `.git/config`, and OS system-root blocks; mapped virtual `/cwd/` (and `\cwd\`) prefixes to workspace root in `_resolve_target_path` and added extra-root fallback in `_resolve_file_path`.
  - Added **Extra Allowed Roots** (`expanded_file_roots` with `Add Folder...` / `Clear`, persisted in `save_config` and surfaced in `[LOCAL FILE ACCESS]` system prompts) and optional **Allow/Deny Popup for External File Ops** (`confirm_external_file_ops` + thread-safe 3-way `_confirm_file_access` modal: `Allow Folder (Save Root)` / `Allow Once` / `Deny`) across Additional Settings and `GemmaToolRegistry`.
  - Fixed `_confirm_file_access` `tk.Frame(..., pady=(0, 12))` `TclError` that left orphaned buttonless popups, added `dlg.destroy()` error cleanup, and serialized concurrent `_check_file_access` prompts with `threading.RLock()` + trusted-root re-check.
  - Verified: `py_compile` clean (`main.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`); `pytest` across security/tool suites.

- **Cascade 3 BOS/Template Alignment, WSP Inspection, Template-Driven Pre-Opened Thought Detection & Protocol-Scoped Cleaning (`main.py`, `System/tool_registry.py`, `System/orchestration_manager.py`, `System/tests/test_thought_isolation.py`, `System/tests/test_tool_chaining.py`, `System/tests/test_chronological_proxy_dropdowns.py`)**:
  - **Cascade 3 (`nemotron_h_moe`, 52 blocks) WSP & Template Alignment**: Read-only spectral inspection confirmed weights are healthy (zero NaN/Inf; `W_O` hesitation alignment 2–4x lower than `Nemotron-3.5-Lightning`, lower router kurtosis `6.61` vs `8.45`). Added `_patch_model_bos_chat_handler` (in-memory `_BosAligningFormatter` on `chat_template.default` when `add_bos_token=true` and Jinja template omits `{{ bos_token }}`, fixing Cascade 3 missing `<s>` BOS id=1) and set `truncate_history_thinking=True` when supported by the template.
  - **Template-Driven Pre-Opened Thought Detection**: Added `ChatbotApp._get_model_channel_protocol` and `_prompt_ends_with_preopened_thought` (cached per-model Jinja tail probe for Turn 0 vs post-`tool` vs post-`user` nudge), replacing filename guessing across `_is_preopened_thought_model`, `_generation_worker`, `_run_tool_loop_step` (removing `use_native_tool_msgs and is_gemma`), soft-halt, and `System/orchestration_manager.py` (per-hop `demux` reset).
  - **Gemma-4 Native Tool Turn Boundary & XML Scalar Typing**: Forced `assistant_tc_msg["content"] = ""` on Gemma-4 native tool templates so `prev_message_type == 'tool_response'` never breaks on `<turn|>\n<|channel>thought\n`, and hardened `_inline_pre` for non-Gemma models. Added schema-aware `_coerce_xml_param` (`int`, `float`, `bool`, `str`-preserving) across Nemotron/MiniCPM/ATEM/Spark XML parsers in `System/tool_registry.py`.
  - **Muse-Glimmer-1.5 Alignment**: Added `muse`/`glimmer` to `_enable_control_token_detokenize` (preserves `<|eom|>`/`<|eot|>`) and removed the hardcoded `Reasoning strength: {r_strength}` prose override so Muse's Jinja template emits official numeric strength.
  - **Unified `_ChatStreamDemux`, Protocol-Scoped Cleaners & UI Finalization**: Unified Turn-0 streaming onto `_ChatStreamDemux`; scoped `_ChatStreamDemux`, `_split_step_thought_and_visible`, `_get_protocol_clean_patterns`, and `_sanitize_synthesis_output` by model protocol so quoted foreign tags (`</think>`/`<think>`) survive verbatim; removed `\nFinal Answer:`/`Final Answer:` prose slicing; added thought-mode `<`/`[` and visible-mode `call:` tail-holding plus empty-thought suppression; flushed `thought_stream_buffer`/`text_buffer` at `_handle_tool_call_ui_start`; hardened `_has_ui_tag_leak` and delete-before-replace in `_finalize_message`.
  - **Verified**: `py_compile` clean; 11 targeted pytest suites (**123 passed**); live real-Tkinter UI end-to-end runs across Cascade 3 (`BOS=[1]`), Gemma-4-E4B, Gemma-4-26B, Nemotron-Bolt-E4B, and Granite-4.2-3B (0 leaks, intact quoted tags, chronological `[THOUGHT]`→`[TOOL]`→`[THOUGHT]`→`RESPONSE`).

- **Tool-Call/Thought Order, Shell-Guard Hardening, Markdown Fence Fix, Configurable VRAM Floor & Patch Anchor Hints (`main.py`, `System/tool_registry.py`, `System/thought_isolation.py`, `System/fluff_trimmer.py`, `System/markdown_engine.py`, `System/settings_ui.py`, `System/settings_tabs.py`)**:
  - **Tool-call & thought-channel order**: Filtered `[LOCAL FILE ACCESS]` / `[AUTONOMOUS TOOL CHAINING]` system prompts to enabled tools only; fed blocked/disabled tool notices (e.g. disabled `read_file` -> `read_file_range`) back into `_run_tool_loop_step` without executing handlers instead of dumping raw `call:read_file{...}` to chat; stripped `<|tool_call>...` and bare `call:name{...}` across `tool_block_clean` (using scoped `(?m:^)` so Python 3.11+ compiles cleanly without breaking multi-line `$` anchors), streaming suppressors, and `_finalize_message` leak checks; enabled Gemma-4 post-tool pre-opened `<|channel>thought\n` demux (`use_native_tool_msgs and is_gemma`); upgraded multi-hop pre-opened `</think>`/`<channel|>` loops across `ThoughtIsolation.isolate_stages`, `fluff_trimmer.strip_thought_tags`, `GemmaToolRegistry._parse_ptc_calls_with_schema`, `_split_step_thought_and_visible`, and `_sanitize_synthesis_output` (`finditer` + removed trailing `<turn|>` split); cleared stale `state["was_halted"] = False` in `_prep_generation`.
  - **Shell-guard fragility**: Replaced the backtracking `unquoted_s` regex in `evaluate_true_autonomy_allowlist` with a deterministic linear `O(n)` `_strip_quoted_literals` scanner (fail-closed on unclosed quotes, PowerShell `` `" `` / `""` / `''` aware).
  - **Markdown highlight inversion**: Allowed newline-free fences (`\r?\n?`) and guarded inline backticks (`(?<!`)`...`(?!`)`) across `MarkdownEngine._parse_inline_spans`, `parse_to_spans`, `get_overlay_intervals`, and `_scan_overlay_line`.
  - **VRAM floor & retry thrashing**: Added `apex_vram_floor_mb` setting (default `420` MB, `0` = disabled) next to `VRAM Target (GB)` in Settings, wired it into APEX self-heal (bounded `vram_layer_offset > -6` to stop thrashing), `_try_soft_clear_model`, and `calculate_dynamic_gpu_layers`.
  - **Anchor drift**: Added closest-line anchor hint (`Closest anchor near line N`) on `patch_file` mismatch in `System/tool_registry.py`.

### Version: [v1.10.3]
- **Gemma 4 SWA KV Overestimate Fix & Dynamic MoE Popular-Expert GPU Cache Wiring (`main.py`, `System/tests/test_vram_evacuation_and_moe.py`)**:
  - Guarded `_estimate_kv_cache_vram_mb` non-SWA `attn_layer_count` branch with `(sliding_window <= 0 or swa_full)` so Gemma 4's per-layer `head_count_kv` array no longer overestimates 80k SWA KV as 10,800 MiB (actual ~534 MiB), restoring static GPU expert layer offloading (e.g., 5/30 layers on 6 GB VRAM instead of 0/30).
  - Computed non-overlapping leftover `moe_cache_mib` (after subtracting static `gpu_exp_layers * per_layer_exp_mb`) in both `calculate_dynamic_gpu_layers` and `_resolve_moe_override_config`, and bridged `moe_cache_size` (bytes) + `moe_cache_cpu_share` directly onto `llama_context_params` in `_create_llama_instance` so leftover VRAM caches popular experts across CPU-offloaded MoE layers (fixing Cascade 3 / Gemma 4 / Qwen4 idle VRAM).
  - Verified: `pytest System/tests/test_vram_evacuation_and_moe.py System/tests/test_qwen4_loading_and_isolation.py System/tests/test_v1103_dmn_and_security.py -q` (**36 passed**).

- **Cecilia Audit Verification, V1–V5 Security Hardening & TODO L1–18 Parity (`main.py`, `System/tool_registry.py`, `System/serenity_mail_courier.py`, `System/serenity_utils.py`, `System/thought_isolation.py`, `System/vision_handler.py`, `System/orchestration_manager.py`)**:
  - **Security (V1–V5)**: Verified Cecilia audit (distinguishing misattributed `ast.literal_eval` / `/shutdown` client calls / dead `awaken_live_agent` from real gaps); fixed PowerShell-accurate quote & `&` splitting in `split_shell_segments` / `_evaluate_shell_security` (V1); blocked inline-exec flags (`python -c`, `node -e`, `git -c/--upload-pack/--receive-pack/--exec-path`, `sqlite3 -cmd/.shell/.read/.output`, `rg --pre`), quoted-literal redir false positives, and unsandboxed file/redirection paths in True Autonomy (V2); enforced per-persona `allowed_tool_names` in `GemmaToolRegistry.execute` & `_run_tool_loop_step` with `MagicMock`-safe `_eff_lvl` resolution (V3); gated `/p2p/steer` on `_get_cecilia_escalation_gate == "open_gate"` and deferred `expose_lvl_transient` until after `receive_smp_packet` admission (V4); enforced `[::1]` IPv6 Host checks, HTTPS-only non-loopback `send_over_https` / `_validate_endpoint` (preserving mocked-`urlopen` test compat), and hardened `awaken_live_agent` against symlinks/non-`.py`/root escapes (V5).
  - **TODO L1–18 Fixes**: Stripped Harmony `to=<channel><|message|>` across demux/history/thought/vision/orchestrator cleaners; added `build_subagent_capabilities_summary` for Orchestrator; fixed GGUF array (`val_type == 9`) `.attention.head_count_kv` parsing, hybrid Mamba+Attn KV VRAM estimation, `250.0` MB floor, and sparse `exp_block_indices` MoE offload parity (Lvl 3 Nemotron-3.5-30B-A3B & Lvl 6 Qwen4-35B-A3B); added `_SubagentThoughtDemux`, stripped thinking/tool closers from `stop`, enabled `max_subagent_tool_hops` / `max_tool_recursion_depth` (>=16, default 420000) + 3x/5x stall breaker, OTL `_otl_tool_recursion_depth` reset, and recovery-pass logging; fixed stale subagent persona display (`_get_display_persona_level`, `_refresh_subagent_persona_ui`) and added Orchestrator corner avatar overlay (`_update_orch_corner_avatar`).
  - **Verified**: `py_compile` clean; full `pytest System/tests -q` passed (**541 passed, 2 skipped, 0 failed**).

- **Git Tracking Hygiene (`.gitignore`, `Docs/delegation_handoff_refactor_plan.md`)**:
  - Untracked `Docs/delegation_handoff_refactor_plan.md` via `git rm --cached` and added it to `.gitignore` under non-critical locally-authored plans.

- **DMN Center, 3-Way `Off/DMN/Research` Mode, Quick Settings Multi-Row Layout & Tooltip Polish (`System/autonomy_core.py`, `System/autonomy_ui_wiring.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`)**:
  - Consolidated DMN controls into **DMN Center** in Additional Settings (`Off / DMN / Research` 3-way mode, `Light / Standard / Deep` depth presets, `Consolidation Passes` 1–4, per-step toggles incl. opt-in heavy `Closed-Loop Training`, `Skip Unchanged Idle Ticks`, and `DMN Traces`).
  - Reflowed `toggle_sizes_popup` Quick Settings into 2–3 compact rows with screen-edge clamping, dedicated full-width `DMN / Research` row (`Off / DMN / Research` + `Depth` + `Closed-Loop`), and concise tooltips across Quick Settings, Additional Settings, and Agents autonomy controls.
- **Pre-v1.10.3 Security & Release Packaging Hardening (`SerenityPC.spec`, `build_exe.bat`, `System/autonomous_research_loop.py`, `System/tool_registry.py`, `System/serenity_mail_courier.py`, `Tools/updater.py`, `System/budget_limits.py`, `System/orchestration_manager.py`, `System/shortcuts.py`, `System/hud_viewer.py`, `setup.py`, `System/vault_manager.py`, `main.py`)**:
  - **Packaging**: Allowlisted static `System/` files in `SerenityPC.spec` (excludes live `Users/`, `config.json`, `vault_state.json`, `*.db`, `*.dpapi`, `*.encz`, `Logs/`, `.env*`), fixed version regex, added v1.10.3 `hiddenimports`, and bumped `build_exe.bat` to `v1.10.3`.
  - **Execution & Sandbox**: Blocked Lean 4 elaboration/IO escapes (`#eval`, `run_cmd`, `elab`, `macro`, `initialize`, `include_str`, `IO.`/`System.`/`Process.`/`FS.`, mid-line `axiom`) in `Lean4Verifier`; added `TRUE_AUTONOMY_ALLOWED_COMMANDS` allowlist + obfuscation/env-dump guard in `System/tool_registry.py`; protected `.git/hooks` and `.git/config` from unattended writes.
  - **Networking & Update**: Enabled `require_auth=True` + per-session CSPRNG `auth_token` on `LocalP2PHttpServer` in `main.py` and auth-gated `/p2p/status`; hardened SSRF checks (`ipv4_mapped`, DNS resolution, disabled HTTP redirects, `SubagentDiscoveryService._validate_endpoint`); restricted `resolve_invite_ref` `FILE:` reads to invite paths/256 KB; added `_safe_extract_zip` + SHA-256 verification in `Tools/updater.py` and fail-closed HTTPS/SHA-256 check in `setup.py`.
  - **Temp & Secrets**: Switched tool/subagent spills to `mkstemp`/`0o600`, replaced VBS temp file in `System/shortcuts.py` with env-parameterized PowerShell COM, deleted `hud_payload_*.json` after load in `System/hud_viewer.py`, capped arXiv XML reads (`2 MB` + `defusedxml` when available), and `0o600`-chmodded `.env` on POSIX.
  - **Verified**: `py_compile` clean; `System/tests/test_v1103_dmn_and_security.py` + 11 security/DMN/settings/budget suites passed (**113 passed**).

- **LES 004 Parity, Full DMN Closed-Loop Port, Autonomous Research/DMN Toggle & LIMIT BUSTER (3-Repo Parity)**:
  - **DMN Closed-Loop (`Training Station/`)**: Ported full portable Training Station DMN closed-loop from Environment M (`crucible/dmn_training_loop.py`, `wringer_gate.py`, `proposer_agent.py`, `solver_rollout.py`, `qa_router.py`, `dr_zero_auto.py`, `style_transplanter.py`, `test_bank_builder.py`, `retrain_recipe.py`, `research_trajectory_harvester.py`, guarded `pipeline_wizards.py`, `harvesters/dmn_dream_harvester.py`, `kiwix_zim_harvester.py`, `fluff_trim_harvester.py`, `trainers/dense_qlora_grpo.py`, `gguf_forge.py`); wired `_run_dmn_closed_loop_tick` into `main.py`; added `WringerGate.build_targeted_eval_suite` (topic items + <=3 general regression sanity probes — never full Wringer in DMN); fixed `bool(manifest)` merge-gate bug; ported `System/tests/test_dmn_closed_loop.py` (11/11 passed).
  - **Autonomous Research & DMN/Research Toggle (`System/autonomy_core.py`, `System/autonomous_research_loop.py`, `System/autonomy_ui_wiring.py`, `System/exact_circuit_sandbox_guard.py`, `System/tool_registry.py`, `main.py`, `System/settings_tabs.py`, `System/settings_ui.py`)**: Ported Autonomous Research with custom trajectory presets, Kiwix + FTS5 relevance filtering, `/research` slash command, research tools (`research_knowledge_search`, `arxiv_eccc_fetch`, `lean4_verify`), and Quick Settings `DMN/Research` (`simmer` | `closed_loop` | `research`) toggle switch.
  - **LES 004 `tool_output_guard`**: Added `[TOOL GUARD] Clamped ...` backend log line, `per_tool_max_chars` alias support, and Quick Settings `tool_output_guard` column. Preserved all Part E escalation helpers in `System/budget_limits.py`.
  - **LIMIT BUSTER (`System/budget_limits.py`, `System/subagents.json`, `serenity_resources.py`, `System/orchestration_manager.py`, `main.py`)**: Synced zero-truncation subagent caps (`max_tokens: 420000`, `context_budget_tokens: 32768..163840`) + `get_subagent_max_tokens` tier floors (6144 L1–L4, 8192+ L5+) + disk-pointer raw trace spill in `SerializedAgentContext.offload()`; refactored `_run_tool_loop` to iterative `while True:` with reset-on-delegation (`delegate_subtask` resets `depth = 0`) and exact-tuple `(tool_name, args_hash, ok)` stall circuit breaker (nudge at 3x, halt at 5x); hooked `spill_aged_tool_outputs` pre-`[CTX AUTO-SCALE]`; added chat UI virtualization (`ui_visible_turns` + clickable `⬆ Load older turns`) and bound `NvmeLogSpool.load_latest` click handler in `_buffer_subagent_log`.

- **DMN (Default Mode Network) Pipeline Hardening — 9 review fixes (`main.py`, `System/semantic_vault.py`, `System/orchestration_manager.py`)**:
  - `main.py`: `_parse_dmn_timeout_sec` no longer collapses `0`/negatives/`True`/`"01:02:03"` to 1 second — zero/negative/bool → `0` (disabled), `mm:ss`/`hh:mm:ss` correctly weighted, garbage → `300`; single-flight `_start_dmn_pondering_thread()` replaces the non-atomic `xmemory_active` bool race (idle timeout + Pulse toggle can no longer spawn concurrent `_run_blocking_inference` on the same model/KV); `last_simmer` is now the last **attempt** (all failure paths back off, gated before the tree walk) and is seeded from the persisted backbone `timestamp`; commit re-checks `xmemory_active` + `stop_process` (TOCTOU); backbone save is copy-on-write + `tmp` + `os.replace`; `_load_dmn_backbone` falls through corrupt/non-dict files to the System fallback.
  - `System/semantic_vault.py`: `simmer()` marks `simmered=1` only when distillation completes without exception (transient failures retry); a rejected/slop consolidation merge (`_store_insight_with_cursor == -1`) no longer consumes the input batch.
  - `System/orchestration_manager.py`: `_ok_obs` includes user cancellation (cancelled/halted subagent calls can't enter the success bucket); flags-off post-turn `else` drains-and-discards stale subagent traces.
  - Verified: AST-extracted timeout parser 14/14 cases; `SemanticVault` temp-DB tests (raising distill leaves rows unmarked, good distill marks both, slop merge leaves ≥6 insights unconsolidated); trace sink record/drain round-trip; vault/grounding suites 16/16.
- **Lvl 5 ("The Brains") anchor refinement (`serenity_resources.py`)**: verification now happens internally; visible output is conclusion-first (Verdict → failing/load-bearing step + cause → conclusion, proof skeleton ≤ 5 lines) with a hard ≤ 200-word cap unless a full derivation is explicitly requested — cuts decode burn on the slow-decoding Lvl 5 core without touching rigor. Per-level decode hook confirmed present: `System/orchestration_manager.py` reads `max_tokens`/`temperature` from the subagent profile (`prof.get(...)`) into `sub_params`.
- **Cross-repo v1.10.3 port sync**: Environment M received the DMN parser/single-flight fixes, delegation routing runtime + settings UI + persistence, and the Lvl 5 anchor (65/65 targeted tests green); Serenity Live received a standalone DMN port (`System/semantic_vault.py` + idle-simmer cycle in `serenity_live.py`). Details in each repo's CHANGELOG.

- **Per-Tool-Call Output Guard (`System/budget_limits.py`, `System/tool_registry.py`, `main.py`, `System/settings_tabs.py`, `System/tests/test_budget_limits.py`)**:
  - Added `DEFAULT_TOOL_OUTPUT_GUARD`, `load_tool_output_guard`, `guard_tool_output`, and `apply_tool_output_guard` in `System/budget_limits.py` (default `enabled=True`, `max_chars_per_call=12000`, `60/40` head+tail split, `spill_to_temp_file=True` writing full raw output to temp file, JSON-safe envelope for JSON outputs, and per-tool overrides: `read_file`/`read_file_range` 24,000, `list_directory` 10,000, `run_terminal_command` 12,000).
  - Wired `apply_tool_output_guard` into `GemmaToolRegistry.execute` in `System/tool_registry.py` (runs before observations enter history / `[CTX AUTO-SCALE]` calculates tokens) and added `tool_output_guard` defaults in `main.py`.
  - Exposed `Guard Cap (chars):`, `Output Guard`, and `Spill to Temp` controls in `System/settings_tabs.py` backed by `save_budget_vars` (`writeback=False` safe).
  - Verified: `pytest System/tests/test_budget_limits.py System/tests/test_native_tools_and_powershell.py -q` — **35 passed**.

- **Muse Glimmer 1.5 Harmony/ATEM Channel Isolation & `<atem:function_calls>` Tool Parsing (`System/tool_registry.py`, `main.py`, `System/orchestration_manager.py`, `System/vision_handler.py`, `System/tests/test_muse_glimmer_isolation.py`, `System/tests/test_thought_isolation.py`)**:
  - Added ATEM / namespaced XML tool-call parser (`<atem:function_calls><atem:invoke name="..."><atem:parameter name="...">...</atem:parameter></atem:invoke></atem:function_calls>`) and Harmony pre-opened thought stripping (`<|message|>`, `to=self`, `to=commentary`, `to=<tool>`) in `GemmaToolRegistry._parse_ptc_calls_with_schema`.
  - Updated `_ChatStreamDemux`, `_STREAM_CLOSERS_RE`, `_STREAM_TRANSITION_HEADER_RE`, `_STREAM_THOUGHT_OPENERS_CLEAN_RE`, `_STREAM_MID_TOOL_RE`, `_is_preopened_thought_model`, `_generation_worker`, `_update_thought_dropdown`, `_tool_call_format_hint`, `_split_step_thought_and_visible`, `_run_tool_loop` (`_inline_pre`), `_sanitize_synthesis_output`, and `_handle_session_finished` leak checks in `main.py` (plus synced `System/orchestration_manager.py` and `System/vision_handler.py`).
  - Added regression tests in `System/tests/test_muse_glimmer_isolation.py` covering the exact Muse Glimmer 1.5 Harmony + `<atem:function_calls>` output, parallel ATEM calls, token-by-token `_ChatStreamDemux`, `_split_step_thought_and_visible`, and `_sanitize_synthesis_output`.
  - Updated `System/tests/test_native_tools_and_powershell.py` (`test_subagent_multihop_tool_calling_refusal_recovery_and_local_range_args`) for `FIX-A` Lvl 1 default-mirror parity (verifies Lvl 2 pool without inheriting `delegate_subtask`, plus `subagent_tool_overrides` 0-tools path).

- **Native In-Process DFlash / DFlash-2 Speculative Decoding (`System/dflash_draft_model.py`, `System/mtp_combo_scanner.py`, `main.py`, `System/tests/test_dflash_draft_model.py`)**:
  - Added `DFlashDraftModel` wrapping `llama.cpp` 0.3.38 C API (`ctx_other`, `llama_set_embeddings_layer_inp*`, `llama_batch_ext_*`, `llama_process`, `llama_get_embeddings_nextn`) to inject target layer-input features and decode DFlash / DFlash-2 blocks post-load without triggering `logits_all=True` OOM at long context.
  - Updated `System/mtp_combo_scanner.py` (`is_dflash_drafter`, `find_acceptable_combos`, UI status badge) and `main.py` (post-load attach + safe `draft.close()` teardown on runtime fallback).
  - Verified: `pytest System/tests/test_dflash_draft_model.py System/tests/test_muse_glimmer_isolation.py System/tests/test_needs_fixing_deep_verify.py -v` — 19 passed (including live `Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf` + `dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf`).

- **S2S Local Lvl-to-Lvl Messaging, No-DAG Recursion, Simplified Subagent Routing, HUD 2-Line, Intent Security & Halt Wiring (`main.py`, `serenity_resources.py`, `System/serenity_mail_courier.py`, `System/serenity_p2p_ui_wiring.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `System/semantic_vault.py`, `System/serenity_utils.py`)**:
  - **S2S Fix (Zero-OTL Lvl-to-Lvl)**: Migrated `mailbox_messages` to `UNIQUE(packet_id, folder)` + scoped replay check (`folder != 'sent'`), added self-loopback PQC v2 HTTP auth & signature verification, fixed `sender_lvl` `NameError`, added `sync_local_level_peers()` + local alias resolution (`lvl1..7`, `local_lvl1..7`, persona names) + stale self/orphan loopback heal, fixed `sync_local_listener_routes` `config` port clobber while keeping `8002` SerenityDev, fixed `queued_offline` retry + DeadDrop poison cap, defaulted `endpoint_exposure="addressed_lvl"` & `wake_on_mail=True`, upgraded `pair_serenity_peer`/`check_serenity_mailbox`, fixed `_regen_invite` `UnboundLocalError`, and injected `build_s2s_runtime_context()` into main & subagent runs (no static persona edits).
  - **Subagent Routing Cleanup**: Removed preset chains (`direct_strike`, `standard`, `audit_pair`, `deep_proof`, `dynamic`), `Subagent Density`, and `Delegation Architecture` clutter; replaced with `delegation_routing` (`orchestrator` — 0 or many freely — vs `custom` user-editable step list with `+ New`/`Del` and fixed `delegation_custom_workflow_var` persistence).
  - **No-DAG Recursion & DMN**: Replaced `cycle_guard` (`depth >= 2`) and strictly-upward `escalate_to_level` block with configurable `max_recursion_depth` (default 8) and full `1..7` lateral/downward/upward recursion; raised `max_subagent_steps` to 16; unlocked DMN for Lvl 6+ (excluding `true_signal`), wired `dmn_enabled`/`dmn_timeout` idle trigger, and added recursive `depth`/`consolidated` insight consolidation in `SemanticVault.simmer` with guarded LLM distillation.
  - **HUD & SerenityDev UI**: Split `HUD Readout (pick 2-3):` onto 2 lines in `settings_tabs.py`, nested `delegate_to_serenitydev`/`control_serenitydev` under `SerenityDev Exposure (MCP tools)` with live state sync, and added nested live-sync traces in `settings_ui.py`.
  - **Intent-Based Security**: Split `_is_sandboxed_path` by `intent` (`read`/`list`/`cwd` vs `write`/`delete`/`attach`), added `.dpapi` and `config.json.bak` blocks, loosened `.env.example`/non-vault `.sqlite`/workspace reads, honed shell guard (`Format-Table`, code search, `$obj.key`, scoped workspace cleanup, offline loopback allowed; real secrets/OS wipes blocked), and added loopback guard to `SerenityDevMCPClient.call_rpc` & `delegate_to_serenitydev`.
  - **Halt Button & `autocont` Recovery**: Decoupled `app_shutdown_event` from `stop_process` (`SystemMonitor`/`MediaProcessor`), switched `run_shell_command` to cancellable `Popen` with process-tree kill, added `_execute_tool_cancellable`, wired all 4 `halt_behavior_mode` settings (`off`, `autocont` stuck-tool stop + resume, `wrapup`, `respond`) with 2nd-press hard-stop valve across main, Deep Cook, tool loop, and `OrchestrationManager`.
  - **Verified**: `py_compile` clean; `System/tests/test_s2s_local_lvl_messaging.py` + `System/tests/test_halt_modes_and_hud.py` + full `pytest System/tests` passing.

- **Restore Deep Cook `except`/`finally` & `_handle_session_finished` header (`main.py`)**:
  - Restored 58 missing lines in `main.py` (`_generation_worker_deep_cook` `except`/`finally`, `_run_hygiene_on_main_thread`, `_deferred_gc_cleanup`, and `_handle_session_finished` header/buffer-flush) fixing `IndentationError` at line 9401.

- **Optional DMN Tool-Trace Storage, Whitespace Cleanup & Live Ctx Readout (`main.py`, `System/semantic_vault.py`, `System/orchestration_manager.py`, `System/settings_ui.py`, `System/settings_tabs.py`, `System/vault_manager.py`, `System/fluff_trimmer.py`, `Tools/repair_history.py`, `System/budget_limits.py`, `System/tests/test_budget_limits.py`)**:
  - Ported Part 1 (optional `tool_calls_json`/`reasoning_trace` DB migration, PQC-sealed ingest, `simmer` kwarg-gated forwarding, bounded subagent trace sink, main-loop `ok=True` trace buffering, and Settings UI toggles defaulting `False`) and Part 2 (centralized `\n{3,} -> \n\n` + edge `.strip()` across `main.py` save/render paths, `vault_manager.py`, `fluff_trimmer.py`, and `Tools/repair_history.py`) from `Environment M`.
  - Fixed live `Ctx` readout in `BudgetTracker.context_snapshot`: added `set_live_prompt_tokens()`, wired `_open_guarded_chat_stream_inner`, `_open_guarded_raw_stream_inner`, `add_step_tokens(..., prompt_tokens=...)`, and `clear_chat_ui` reset, included `reasoning_content` + `model.n_tokens`, and queried live `model.n_ctx()` for the denominator.

- **Restore `_ensure_agentic_dropdown` & `_ensure_thought_dropdown` (`main.py`)**:
  - Restored the accidentally sheared tail of `_ensure_thought_dropdown` and definition of `_ensure_agentic_dropdown` in `main.py` so `check_process_queue` and `_handle_session_finished` no longer raise `AttributeError: 'ChatbotApp' object has no attribute '_ensure_agentic_dropdown'` when `agentic_stream_buffer` is non-empty (which skipped UI buffer flushes and prevented `_finalize_message` from clearing `state["running"]`).
  - Verified: `py_compile` clean; `pytest System/tests/test_chronological_proxy_dropdowns.py System/tests/test_thought_isolation.py System/tests/test_tool_chaining.py System/tests/test_gemma_thinking_and_isolation.py System/tests/test_qwen4_loading_and_isolation.py` — **52 passed, 1 skipped**.
- **Inline Prose Preservation Around Tool Calls (`main.py`)**:
  - `_ChatStreamDemux.feed` now flushes pre-tool inline text as a `streaming` delta before latching `_suppress_tool` (no more token suppression before tool tags); Turn-0 tool entry `streaming_replace` preserves `final_answer or ""` instead of clearing the chat bubble; `_run_tool_loop` keeps tool-markup-stripped inline prose in the native assistant history message (`assistant_tc_msg["content"] = _inline_pre` derived from `parse_target` via `_build_native_tool_call_msg`).
  - Removed the two mid-chain `streaming_replace: ""` wipes (after `ui_demux.finish()` and `hes_demux.finish()`) so streamed inline prose before subsequent tool steps survives; the anti-hesitation-gate clear inside `if ChatbotApp._is_tool_hesitation(...)` and the chronological floor (`_handle_tool_call_ui_start` / `last_tool_call_end`) are untouched, and `_suppress_tool` still latches on `_TOOL_PREFIX_RE` so no raw tool markup leaks into `chat_history`.
  - Verified: `py_compile` clean; `pytest System/tests/test_tool_chaining.py System/tests/test_chronological_proxy_dropdowns.py` — **20 passed, 1 skipped**.
- **Subagent Context Rule Update (`serenity_resources.py`)**:
  - Updated `_SUBAGENT_CONTEXT_RULE` (Option B, approved) so subagents prioritize attached tools when `context_slice` lacks facts, never echo system directives, and still avoid addressing the user directly or fabricating results.
- **Subagent Multi-Hop Tool Calling & Thought-Strip Fix (`System/orchestration_manager.py`, `System/tests/test_native_tools_and_powershell.py`)**:
  - Fixed `_invoke_subagent_llm` stripping `<tool_call>` / `<function=...>` blocks before `parse_tool_calls()` (switched loop parsing from `_split_subagent_thought_and_output` / `VisionHandler._TOOL_BLOCK_CLEAN_RE` to `_split_step_thought_and_visible` + raw fallback), fixed `_gather_local_search_context` `read_file_range` args (`start`/`end`), excluded `tools`/`tool_choice` from inherited `sub_params` so tool-less subagents never inherit orchestrator tools, aligned `_invoke_subagent_llm` with `_get_tool_calling_mode()` + `out_tool_calls` + `_build_native_tool_call_msg()` (`dict` `arguments`), raised hop cap `4 -> 8` with final-hop synthesis pass, added alias normalization + hop-0 refusal/directive-echo recovery nudge, and verified live on both `gemma-4-26B-A4B-doc` and `Qwen4-35B-A3B`.
- **Native Tool-Calling Standardization & PowerShell Terminal Migration (`main.py`, `System/tool_registry.py`, `System/tests/test_native_tools_and_powershell.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Standardized all 22 `GemmaToolRegistry.DEFAULT_TOOLS` entries and `get_definitions()` outputs to strict OpenAI format (`"type": "function"`, lowercase JSON Schema types).
  - Added `ChatbotApp._get_tool_calling_mode()` (`native_jinja` vs `gemma_manual` / `ptc_fallback`) so native Jinja `tools=` turns never inject conflicting `[PROGRAMMATIC TOOL CALLING]` or `<|tool>declaration:` stubs into `sys_clean`, `sys_msg`, `sys_native`, or `sys_for_loop` across main chat, Deep Cook, and `_run_tool_loop` (`tools=` preserved on `depth > 0`).
  - Added OpenAI-standard `delta["tool_calls"]` accumulation (`_accumulate_delta_tool_calls`, `_finalize_structured_tool_calls`) in the main stream loop, Deep Cook stream, and `_run_blocking_inference` (`out_tool_calls`), keeping `parse_tool_calls()` as text fallback, and centralized `_build_native_tool_call_msg()` to preserve `dict` `arguments` + isolated `reasoning_content` for Qwen4 and Gemma-4 Jinja templates.
  - Migrated `handle_run_terminal_command` and `run_terminal_drawer_command` from `cmd.exe` (`shell=True`) to direct PowerShell (`pwsh` if present, else Windows PowerShell 5.1) via `resolve_powershell_executable()` / `run_shell_command()` (`shell=False`, UTF-8 output encoding), removed `; -> &&` rewriting, fixed the missing `else:` branch on standalone `cd <dir>`, replaced naive `cd` prefix checks with quote-aware `split_shell_segments()` / `extract_cd_target()`, and updated PowerShell destructive/offline/schema guards.
  - Verified against live Qwen4 and Gemma-4 Doctored GGUF Jinja templates (`Jinja2ChatFormatter`) and `System/tests/test_native_tools_and_powershell.py`.
- **Tool-Call `arguments` Dict Fix (`main.py`, `System/orchestration_manager.py`, `System/tests/test_tool_chaining.py`)**:
  - Switched `tool_calls[].function.arguments` back from JSON `str` to `dict` so Qwen4's Jinja `chat_template` (`Unexpected argument types. Expected dict.`) and Gemma4 `dictsort` render cleanly across multi-hop tool chains (`17 passed, 1 skipped` in `test_tool_chaining.py`).
- **Parts E, F, G — Escalation Gates, Live S2S Backfill & Legacy Parity (`System/budget_limits.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `System/serenity_mail_courier.py`, `System/serenity_p2p_ui_wiring.py`, `System/settings_tabs.py`, `main.py`)**:
  - Implemented 3-rung `subagent_escalation_gate` (`off`/`popup`/`on`) and strict Lvl 7 4-rung `cecilia_escalation_gate` (`one_way_mirror`/`prime_portal`/`popup`/`open_gate`), `escalate_to_level` tool, `BudgetTracker.escalation_count` + `estimate_escalation_cost`, `System/Logs/escalation_ledger.jsonl`, `cecilia_p2p_mode` migration + UI sync, 6 migrated test files, `test_part_e_escalation_gates.py` (5/5), and `test_part_f_s2s_matrix.py` (1/1); ported to `Legacy` (`479 passed, 4 skipped`).
- **GGUF Header Guard Hardening & Qwen4 Auto-Restore (`System/serenity_utils.py`, `System/tests/test_qwen4_loading_and_isolation.py`)**:
  - Hardened `patch_gguf_architecture` to read headers in `"rb"` mode first (opening `"r+b"` only when a known safe repair is queued), added Guard 2 (`is_corrupted_qwen4` auto-restoring `llama`-corrupted Qwen4 headers to `qwen4exp`/`qwen4`/`qwen4exp_ple`), synced `KNOWN_NATIVE_ARCHS`, and removed the destructive fallback that overwrote unknown architectures to `llama`.
  - Added `test_patch_gguf_architecture_restores_corrupted_qwen4` and `test_patch_gguf_architecture_never_corrupts_unknown_arch` (`11 passed` in `System/tests/test_qwen4_loading_and_isolation.py`).
- **Setup & Relocated `.venv` Hardening (`setup.py`)**:
  - Added `repair_venv()` to `setup.py` (`ensure_venv` + `in_venv()` startup) to repair stale paths in `pyvenv.cfg`, `Scripts/activate*`, and Windows `Scripts/*.exe` entry-point launcher shebangs after folder moves.
  - Prevented `setup.py` from clobbering working `llama-cpp-python` builds or corrupting `setuptools` metadata: added `inspect_engine()`, `--force-engine`, `--upgrade-tools`, `_packaging_tools_healthy()`, and `verify_engine(..., require_gpu=True)` for CUDA wheelhouse probes so existing CUDA/patched engines are preserved under `--engine auto`.
- **Part D — Mail-Call Bypass, Per-Lvl Routes, Peer Metadata, Wake-on-Mail & DeadLetter (`System/serenity_mail_courier.py`, `System/tool_registry.py`, `System/serenity_p2p_ui_wiring.py`, `main.py`)**:
  - Single loopback `LocalP2PHttpServer` (Option D1) now serves `/p2p/lvl/<N>` (`1..7`) backed by `endpoint_exposure` (`"active_only"` default, `"addressed_lvl"` TTL-scoped / drain-pruned mail-call bypass with zero model swaps + PQC v2 signed HTTP responses + truthful `responder` metadata, `"all_lvls"` exposing 1..6 + Cecilia-gated 7); `SubagentDiscoveryService.sync_local_listener_routes` maps local Lvls cleanly without colliding with `8002` SerenityDev or self-port `subagents.json`.
  - `peers` schema migration + backfill (`persona_lvl`, `identity_display_name`), signed in `generate_invite_code` and `.get()`-parsed in `parse_invite_code`; outbound `send_peer_message`/`send_peer_mail`/`share_chat_with_peer` pass `target_level=None` when omitted; `courier_lvl` defaults to `orchestrator_persona_level`, `dest_lvl = target_level or peer.persona_lvl or inferred_lvl` (Lvls 1..7); removed trusted-peer `effective_lvl` clamping when `endpoint_exposure != "active_only"`.
  - Added `wake_on_mail` toggle + no-swap `p2p_wake_on_mail` queue/hook dispatch; lowered outbox retry cap `< 5` moving failed packets to `status='dead_letter'` + `Mailbox/DeadLetter/<packet_id>.md`; added `validate_peer_dead_drops` startup/per-send checks + `NetworkWatchdog` path type guards (`MagicMock` safety); updated `list_outbox`, P2P Hub Outbox, `check_serenity_mailbox`, and `test_tool_chaining.py`; added `System/tests/test_part_d_endpoint_exposure.py` (5 tests).
- **Verification (`main` + `Legacy`)**: `py_compile` clean; `main` `pytest System/tests` — **472 passed, 3 skipped**; `Legacy` `pytest System/tests` — **470 passed, 4 skipped** (Parts A, B, and D in lockstep parity).

## [v1.10.2] — Delegation/Endpoint/Escalation Refactor
**Orchestrator Persona Anchor (fix: persona mutation during delegation) (`main.py`, `System/tool_registry.py`, `System/orchestration_manager.py`)**:
  - Added `ChatbotApp.orchestrator_persona_level` — the immutable delegation anchor. Mutated ONLY by explicit user persona setters (slider callback w/ explicit `val`, `_load_secret_model_event`, `offload_model`, `load_config`, `switch_user`); `model_swap()`/`model_swap_synchronous()` and subagent dispatch never move it. Parameterless `update_persona_display()` is display-only.
  - `delegate_subtask` (`System/tool_registry.py`) resolves the orchestrator anchor (never the subagent-drifted `active_persona_level`), derives the allow-list from `get_available_subagents(orch_lvl)`, and returns structured `[DISPATCH UNAVAILABLE]` / `[DISPATCH REFUSED]` instead of silently misrouting.
  - `get_available_subagents` logs the resolved level on empty results (never fails silently); `run_subagent` / `_restore_orchestrator` re-anchor `active_persona_level` unconditionally in `finally` (survives deferred reloads, same-GGUF-path shortcuts, failed swaps); `_run_tool_loop` batch anchor/restore + follow-up prompt resolution anchor on `orchestrator_persona_level` via new `_restore_orchestrator_after_batch`.
  - New regression suite `System/tests/test_orchestrator_persona_anchor.py` (12 tests: sequential L2->L1->L4->L1 under `per_subagent_model`, same-GGUF re-anchor, deferred batch exit, tier-match restore). Migrated `test_v1100_security_and_prompt_editor.py` delegate-bounds assertions to the visibility allow-list.
- **Delegation Modes: Direct Strike / Subagent Chains / Custom Workflows (`serenity_resources.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`)**:
  - New canonical key-based `DELEGATION_MODES` registry (`direct_strike` via new `UtilityDispatchEngine.pick`, `chain` presets `standard/audit_pair/deep_proof/dynamic`, `custom` seeded with the requested 7-step `verify_adjust_implement` flow: Orchestrator -> L3 aggregate -> L5 reason -> L1 sanity -> Orchestrator verify/adjust -> L5 implement -> Orchestrator validate/report). `{key: label}` + reverse maps; comboboxes DISPLAY labels, config stores KEYS.
  - `execute_delegation_chain` now executes a step-indexed plan (replaces the hardcoded `(2,4,3,5,1,6)` dedup tuple): repeated levels, non-monotonic custom flows, `max_subagent_steps` cap (default 8), `"orchestrator"` steps run in-stream with NO model swap (`_resolve_orchestrator_profile`, safe at Lvl 7), trailing `validate_report` hands the `HandoffReport` ledger (new `annotation` field: `[step N | Lvl X | role | note]`) to the single main-stream final pass (Option B1 — inference core untouched).
  - `build_delegation_directive(app, query)` injects the active mode + step plan into Lvl 6/7 system prompts (`main.py` pre-inference path) and into `delegate_subtask` tool metadata (tool-driven driver honors the same plan).
  - Settings (Agents tab): new `Delegation Mode` combo + contextual `Chain Preset` picker (Chain only) + `Custom Workflow` picker with a full step-list editor (Lvl/role/brief rows, add/remove/up/down, persisted to `delegation_custom_workflows` overlay); removed the dead `Handoff Reporting Target` row; single persistence path `persist_delegation_settings` (keys, never labels; migrates legacy display strings, resurrects nothing).
  - Config migration in `load_config`/save-state: `delegation_mode` / `delegation_chain_preset` / `delegation_custom_workflow` / `delegation_custom_workflows` canonicalized; dead `delegation_handoff_target` popped (migrated, never deleted). Migrated all 5 legacy test files; new `System/tests/test_delegation_mode_registry.py` (7 tests).
- **Verification (main)**: `py_compile` clean; full `pytest System/tests` — **467 passed, 3 skipped**; Q4 regression gate (`test_thought_isolation`, `test_gemma_thinking_and_isolation`, `test_qwen4_loading_and_isolation`, `test_tool_chaining`, `test_subagent_visibility_and_logic`) zero regressions — thought/response isolation intact.

- **Git Hygiene — Untrack & Purge `Tools/pre_commit_secret_check.py` (`.gitignore`)**: Removed `Tools/pre_commit_secret_check.py` from git history via `git filter-repo` to stop GitHub secret-scanning false positives, kept local copy for `.git/hooks/pre-commit`, and added to `.gitignore`.
- **Tool-Calling Harness, Unrecognized-Tool Guard & Subagent Tool Center (`main.py`, `System/params.json`, `System/subagent_tool_center.py`, `System/orchestration_manager.py`, `System/tests/test_tool_chaining.py`)**:
  - Replaced substring check `"is not recognized in the registry" in r["observation"]` in `_run_tool_loop` with structured `unrecognized_tool` flag (`not cached and not ok and not _is_known_tool and obs_str.startswith(...)`) so reading `main.py` lines containing that literal string no longer aborts the tool loop with 0 chars; removed `parse_target != full_resp` `<think>` parse fallback.
  - Ported native Jinja `tools=` declarations (`_supports_native_tool_declarations`), `loop_params["tools"]` propagation (stripped on cache-hit break), `tools_est` KV clamping/auto-scale `chat_template_kwargs` preservation, `"tools"`/`"tool_choice"` in `_get_inference_params` `supported_keys`, `</tool_call>`/`<tool_call|>` and thinking-closer stop-hygiene, `params.json` `"You:"`/`"Serenity:"` removal, and Turn-0/mid-chain anti-hesitation recovery (`_thought_planned_tool_call`, `_tool_call_format_hint`, `_strip_thoughts_for_tool_check`); serialized `tool_calls[].function.arguments` as a JSON **string** (`json.dumps(..., ensure_ascii=False, default=str)` in `main.py` and `System/orchestration_manager.py`) — llama-cpp-python `0.3.37` renders `{{ tool_call.function.arguments }}` verbatim and the OpenAI spec requires a string, so the prior Python `dict` broke hop-2+ tool-call exposure (Python-repr history / `| fromjson` template blowups) even though Qwen4/Gemma4 accept JSON-back; `test_tool_chaining.py` now pins a JSON-parseable `str`.
  - Fixed blank `Subagent Tool Center` (`ModularRegistry.list_keys()`/`_handlers` + `DEFAULT_TOOLS` fallback, scrollable canvas, level-switch save, `Default` sync with `serenitydev_exposed`) and upgraded `_invoke_subagent_llm` in `orchestration_manager.py` (thought-isolated parsing, `allowed_names` enforcement, native `tool_calls`+`tool_call_id` vs `assistant`/`user` fallback).
  - Verified: `py_compile` clean; `pytest` **75 passed, 1 skipped** across 6 suites (`test_tool_chaining.py`, `test_subagent_visibility_and_logic.py`, `test_qwen4_loading_and_isolation.py`, `test_thought_isolation.py`, `test_gemma_thinking_and_isolation.py`, `test_budget_limits.py`).
- **Settings `Agents & Deep Cook` Layout (`System/settings_tabs.py`)**: Replaced `pack(side=tk.RIGHT)` + `pack_propagate(False)` + `height=220` nested `Tool Exposure` scrollbox with balanced `grid` (`build_agents_tab`), 2x4 cycle radio grid, narrower comboboxes, and direct 22-tool checkbox list (eliminates column-2 blank void, horizontal clipping, and `<MouseWheel>` hijack).
- **Token / Context Readout Relocated (`System/budget_limits.py`, `main.py`)**: Added `BudgetTracker.compact_line()` / `expanded_lines()` and placed single-line `budget_bar_frame` between GPU/CPU stats (`log_window_item`) and Avatar in `right_panel` (`_position_canvas_elements` + `apply_current_theme`), expanding on 650ms hover (160ms leave grace) or click.
- **Chat Scroll-Cliff & Vanishing-History Fix (`main.py`, `System/serenity_p2p_ui_wiring.py`)**: Fixed `end_mark` `tk.RIGHT` gravity in `_create_proxy_dropdown` (rests `tk.LEFT`, temporary `RIGHT` only during `_insert_proxy_body`), added tag-scoped `_clear_proxy_body`, `_sync_chat_layout` + button scroll anchoring on collapse, `_chat_scroll_anchor` mark during locked updates, and safe `last_tool_call_end` placement.
- **Subagents Log Tab & Live Streaming (`main.py`, `System/orchestration_manager.py`, `System/serenity_p2p_ui_wiring.py`)**: Expanded `log_switch_canvas` to 5 slots (`subagent` 🤖 at slot 0 left of `thought` 🗨 at slot 1, keeping `thought` default), added `subagent_log`, `_buffer_subagent_log`, `subagent_log_update`, and routed `_log_subagent`, Deep Cook OTL, and `handle_subagent_spawn/stream/done` live into `subagent_log`.
- **Subagent Logic & OTL Refresh (`System/system_prompt_editor.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `main.py`)**:
  - Raised `system_prompt_editor.py` max token cap `16384 -> 65536`; updated `_invoke_subagent_llm` for tier-native sampling, `subagents.json` `temperature` & `max_tokens` (removed 4096 clamp), `_is_preopened_thought_model`, L4 non-thinking recovery pass on reasoning truncation, `BudgetTracker` token accounting, and `System/Logs/subagent_anomalies.jsonl` ledger.
  - L2 Searcher (`run_subagent` / `execute_delegation_chain`) detects local-path/repo crawls (`_is_local_search_task`) and gathers read-only local evidence without `web_search`; preserves `context_slice`; logs `offline_web_blocked` anomalies.
  - Batch `delegate_subtask` deferral (`_defer_subagent_orch_restore`) cuts `2*N` swaps to `N+1`; `stop_process` & session cap checked before swapping; `_refresh_prompt_profiles()` wired on OTL/model swaps and `subagents.json`/`level_customizations.json` `write_file`/`patch_file`.
- **Subagent Benchmark & Sweep CLI (`benchmarks/wringer/custom_test_banks/subagent_lanes_v1.json`, `benchmarks/wringer/run_subagent_sweep.py`)**: Added 36-task non-saturated benchmark across `lvl1..lvl6` and non-interactive sweep runner with quality-anomaly tracking (`--dry-run` exited 0, 12/12 GGUFs found).
- **Budget & Limits Port (EnvM UI + Enforcement), Tool Exposure & Spec (`System/budget_limits.py`, `Docs/BUDGET_LIMITS_AND_TOOL_EXPOSURE.md`, `main.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`)**:
  - Ported `BudgetTracker` and 5 limit boxes with defaults/floors/sanity caps: Step Max (`max_tokens_per_step`=4096, up to 256K), Cycle Cap (`max_tokens_per_cycle`=32000, up to 1M), Session Cap (`max_session_tokens`=5000000, up to 100M), Tool Cap (`tool_output_token_cap`=4096, up to 256K), Compact Trigger (`compact_trigger_pct`=80, up to 99%); clamped and echoed on save.
  - Enforced Tool Cap at `GemmaToolRegistry.execute` (~4 chars/token, 4096-char floor, truncation marker) and Session Cap soft halt in `_run_tool_loop` (`[BUDGET] Session token cap reached`); tracked real tokens from normal + Deep Cook workers; added Token/Context fill readout (amount + %, last-60-message context estimate, 1s refresh loop), per-tool Exposure toggles (`disabled_tools`), and `serenitydev_exposed` toggle (default on).
  - Documented spec and known gaps in `Docs/BUDGET_LIMITS_AND_TOOL_EXPOSURE.md` (EnvM research engine deliberately not ported).
- **Verification**: `py_compile` clean; `pytest` **84 passed** across 9 suites (`test_subagent_visibility_and_logic.py`, `test_budget_limits.py` 19/19, `test_chronological_proxy_dropdowns.py`, `test_context_and_scroll.py`, `test_settings_reorganization.py`, `test_delegation_and_search_filter.py`, `test_delegation_settings_and_cecilia.py`, `test_v1100_security_and_prompt_editor.py`, `test_thought_isolation.py`).

## [1.10.1] — 2026-12-12 (`56cd9a1`, commits `8d22659`..`56cd9a1`)
- **Fresh-Clone Readiness, Path B Wheelhouses & Runtime Shims (`4a78483`, `56cd9a1`; `setup.py`, `main.py`, `System/serenity_utils.py`, `run.bat`, `Tools/build_engine.ps1`, `System/engine_release.example.json`, `serenitypc_readme.md`)**:
  - Rewrote `setup.py` (`.venv` bootstrap, engine fallback chain, CLI flags, `install_from_wheelhouse()` for `JamePeng` CUDA -> `abetlen` Vulkan -> `abetlen` CPU), trimmed `requirements.txt` + added `requirements-training.txt`, rewrote portable `run.bat`, fixed `main.py` `Users`/media casing + `LIVE_ICON`, and updated `Tools/build_engine.ps1` (`vswhere` + dynamic archs).
  - Ported `patch_llama_chat_template_kwargs()` to `System/serenity_utils.py` (`_create_llama_instance`) and added `inkling2_loop` Issue `#32755` looped-core GPU pinning + `n_ubatch=32` clamp in `main.py`.
  - Post-audit fixes: `--no-venv` / active-venv handling in `setup.py`, `.cache/*` seeding, TTY prompt preserving explicit `--engine`, `build_engine.ps1` backtick parse fix, valid JSON in `engine_release.example.json`, and `serenitypc_readme.md` dedup.
- **Git Hygiene, True Autonomy Floor, SMP v3.0, ExPERT & Qwen4 (`9d32d36`; `.gitignore`, `Tools/pre_commit_secret_check.py`, `main.py`, `serenity_resources.py`, `System/*`)**:
  - Hardened `.gitignore` + `Tools/pre_commit_secret_check.py` (blocking private/scratch/state/manifest trees while allowing `--diff-filter=d`) and untracked 12 previously tracked private/state files via `git rm --cached`.
  - Landed True Autonomy parity patch (Steps 1–9, `System/tool_registry.py`, `System/settings_ui.py`, `System/settings_tabs.py`, `main.py`) + amended `destructive_cmd_pat` floor; Persona/Lvl 7 seal untouched, autonomy gate closed by default.
  - Added SMP v3.0 control/relay & discovery (`SubagentDiscoveryService`, `HealthStatusRegistry`, `NetworkWatchdog`, `Level2CourierAgent.relay_envelope` with `max_hops`, `RoutingEngine` in `orchestration_manager.py`).
  - Integrated canonical `System/expert_workflow.py` (5-stage ExPERT workflow + mandatory Test gate in `main.py` Deep Cook + `DEEP_COOK_SYSTEM_PROMPTS` DRY refactor in `serenity_resources.py` + `SerenityDev` `autonomy.py` bridge) and hardened `SUBAGENT_SYSTEM_PROMPTS` (1–6) & `DELEGATION_SYSTEM_PROMPTS` (6, 7) with `PERSONA_PROMPTS` byte-identical.
  - Added Qwen4 (`qwen4exp`) optimal loading, lazy Engram SSD mmap (`14.11 GiB` RSS), `n_rs_seq=2` Ctypes bridge, `kv_overrides={'tokenizer.ggml.pre': 'qwen35'}` retry, `_enable_control_token_detokenize`, pre-opened `<think>` isolation, and secondary split-GGUF filtering (`44 passed` across 6 suites + live `8.02s` E2E).
- **Formatting, Proxy Dropdowns, Streaming, Tool Parser & S2S/U2U P2P (`5e76171`; `main.py`, `serenity_resources.py`, `System/*`)**:
  - Removed JIS-0201 Yen-mapping fonts from `DEFAULT_UI_FONTS`/`UI_FONT_OPTIONS`, set muted `thought_text_color`, and wired `presence_penalty_config`/`stop_strings_config` persistence.
  - Hardened `STANDALONE_SLASH_REGEX` and thought-safe markdown tags (`md_thought`, `md_code`, `md_thought_bold`, `md_thought_italic`); added `_dropdown_store` lazy chronological proxy dropdowns (`_create_proxy_dropdown`/`_toggle_proxy_dropdown`), Qwen4/Inkling-2/Gemma4 streaming + `:fn_name:{...}` tool parsing, and `ChatbotApp._log_cleaned_tags` `SyntaxError` fix.
  - Added `CHANNEL_S2S`/`CHANNEL_U2U` domain separation, `DualIdentityV2`, `/p2p/s2s` and `/p2p/u2u` routes, `set_peer_dead_drop`/`list_outbox`/`queued_offline`, and S2S-only agent tool enforcement (`150 passed, 1 skipped` in SPC).
- **Media Synthesis Fix (`33f28be`; `System/media_generator.py`)**: Added `"--!>" in prompt` to diagram-mode conditional on line 401.
- **CodeQL High-Severity Security Fixes (`0654c89`; `System/serenity_mail_courier.py`, `System/vault_manager.py`, `System/pqc_crypto.py`, `System/tests/test_pqc_crypto_v2.py`)**: Removed unsalted `hashlib.sha256` on `passphrase` in `derive_passphrase_key` (CodeQL #14), made `VaultManager.sync_env_storage_key` fail closed without plaintext fallback, and switched internal prefix/KDF constants to `PQC_V2_*` (CodeQL #1).
- **Wave 1 Hybrid PQC v2 & Argon2id Migration (`e65826d`; `System/pqc_crypto.py`, `vault_manager.py`, `history_oversight.py`, `serenity_mail_courier.py`, `semantic_vault.py`, `tool_registry.py`, `serenity_p2p_ui_wiring.py`, `settings_tabs.py`, `settings_ui.py`)**: Added `IdentityPublicV2`/`IdentityPrivateV2`, `X25519 + ML-KEM-768`, `Ed25519 + ML-DSA-65`, `Argon2id` (`65536 KiB, t=3, p=4`), `SERENITY_ENCZ_V2`/`SMP_V2`/`JSON_V2`, DPAPI `pqc_v2:` sealing, `X-PQC-Sig-V2` HTTP auth, and 100% `Docs/pqc_test_vectors.json` verification.
- **Wave 2 Optimizations, `0.3.37` Wheel, VRAM Evacuation & MoE Partial GPU (`8d22659`; `main.py`, `System/*`, `benchmarks/wringer/Wringer.py`)**:
  - Removed per-token `time.sleep(0.001)`, precompiled streaming/markdown/tool regexes, throttled `_detect_repetition`, and optimized KV prefix cache / GGUF header scan / `FileAndWidgetLogger` / `AgenticMonitor`.
  - Upgraded `.venv` to unified `llama-cpp-python 0.3.37` CUDA superset wheel; added deterministic `_evacuate_model_vram()` (`_heapmin()` + double `gc.collect()`), binary GGUF header parsing in `calculate_dynamic_gpu_layers()`, Ctypes `tensor_buft_overrides` (`no_host=True` `CPU_REPACK` default + opt-in `"CUDA_Host"` HAO preset, cutting 26B-A4B Shared VRAM `12.41 GB -> 0.28 GB`, packing `5/30` GPU expert layers on 6GB RTX 3050), `swa_full=False`, and inline vision projector no-loop fix (`333 passed, 1 failed` in pre-PQC baseline).

## [1.10.0] — 2026-12-01 (`3c0bed3`, tag `v1.10.0`)
- **Tab 5 `Security, Users & P2P` & Expanded System Prompt Editor (`System/system_prompt_editor.py`, `System/serenity_p2p_ui_wiring.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`, `System/orchestration_manager.py`)**: Renamed Tab 5, moved P2P Courier & Cecilia Gatekeeper controls from Tab 3, and added per-user `level_customizations` editor (Standalone 1–6, Lvl 6 Orchestrator/Synthesis, Subagents 1–6, Deep Cook phases, locked-by-default Cecilia Lvl 7 override, `sanitize_custom_system_prompt`).
- **Post-v1.9.0 Vulnerability Hardening (`System/history_oversight.py`, `System/fluff_trimmer.py`, `System/tool_registry.py`, `System/serenity_mail_courier.py`, `System/settings_ui.py`, `main.py`)**: Encrypted `trim_pending_queue.encz` with RAM purge on Vault lock, restricted `FluffTrimmer` to loopback `_is_safe_local_endpoint` + 262,144-byte cap, enforced `handle_delegate_subtask` privilege bounds, `handle_exact_circuit_sandbox` AST/hex guards, `MagicMock` username guard, and 8-char Vault password minimum.
- **Wringer Persona Honing (Lvls 1, 2, 3, 5) & Judge Calibration (`serenity_resources.py`, `benchmarks/wringer/Wringer.py`, `benchmarks/wringer/persona_reports/OG_vs_v1.10.0_comparison.md`)**: Honed `PERSONA_PROMPTS[1, 2, 3, 5]` (`Serenity_1` `10.00`, `Serenity_2` `10.00`, `Serenity_3` `9.81`, `Serenity_5` `9.06`; Lvls 4, 6, 7 untouched; `0` thought leaks, `0` anchor fails).
- **3-Mode Cecilia (`true_signal`), Tool-Driven Orchestration, `exact_circuit_sandbox` & Color Overrides (`serenity_resources.py`, `main.py`, `System/orchestration_manager.py`, `System/exact_circuit_sandbox_guard.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`)**: Added `"true_signal"` mode (-65.3% sys-prompt prefill), defaulted `delegation_architecture` to `"tool_driven"`, added `_ChatStreamDemux`, separated Lvl 6/7 synthesis, added `exact_circuit_sandbox` + `DEFAULT_COLOR_OVERRIDES` (11 keys).
- **KV / Context Auto-Scaling, `BackupGuard`, 4-Way Trim Oversight & `FluffTrimmer` (`System/kv_manager.py`, `System/history_oversight.py`, `System/fluff_trimmer.py`, `System/semantic_vault.py`, `System/vault_manager.py`, `main.py`)**: Added live tokenizer window clamping, `_open_guarded_chat_stream`/`_open_guarded_raw_stream`, `llama_model_n_ctx_train` ceiling + OOM rollback, fail-closed `BackupGuard` (`backups/pre_trim/`, `keep=5`), 4-way `serenity_trim_oversight_mode`, Archive `🧹 Condense` sidecars, multi-root `extended_archive_dir` TurboVec indexing, and `FluffTrimmer`.
- **Updater & Versioning Backport (`Tools/updater.py`, `System/tests/test_updater.py`, `VERSIONING.md`, `.gitignore`, `Tools/pre_commit_secret_check.py`)**: Backported `Tools/updater.py` and `VERSIONING.md` from `Legacy`, preserving `subagents.json`, `trim_pending_queue*`, `trim_oversight_state.json`, `level_customizations*`, and `backups/`.

---

### Version 1.9.0 (Release)
- **Multi-Hop Tool Chaining, Stop-Token Healing & Anti-Hesitation Gates (`main.py`, `System/tool_registry.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Removed `<tool_call|>` from `stop_strings_config` defaults and stripped legacy `<tool_call|>` entries in `_get_inference_params` (ensuring `<|tool_response>` + `<turn|>` are present for Gemma) so multi-tool / parallel `<|tool_call>call:...<tool_call|>` turns are never truncated after the first call.
  - Aligned standard chat (`_generation_worker`) with Deep Cook by injecting native Gemma `<|tool>declaration:...<tool|>` schemas on Gemma models (`get_python_stubs` on non-Gemma), adding `[AUTONOMOUS TOOL CHAINING]` directives across standard and Deep Cook paths, suppressing raw `<|tool_call` / `[TOOL_CALLS]` / `<function=` markup from Turn-0 UI streaming, and routing all `TOOL_ALIAS_MAP` invocations (`_detect_any_tool_calls`) into `_run_tool_loop`.
  - Upgraded `_run_tool_loop` (`main.py`) with native OpenAI/Gemma Jinja `assistant.tool_calls` + `role: "tool"` + `reasoning_content` continuation (`_supports_native_tool_messages`) so Gemma-4 / Qwen / Mistral / Nemotron stay inside their native multi-step tool loop, replaced one-and-done `"Deliver the final response now"` / `[DIRECT STRIKE]` prompts on fallback paths with multi-step chaining evaluation while preserving Python stubs, initialized default `tool_cache` in standard chat, and isolated prefilled post-tool reasoning (`_split_step_thought_and_visible`).
  - Added bounded Turn-0 and mid-chain anti-hesitation gates (`_is_tool_hesitation`, `hesitation_retries <= 2`, respecting `[USER DENIED]` / `[SECURITY RESTRICTION]` blocks) to automatically continue when models announce a tool call or ask unnecessary permission instead of executing/chaining.
  - Hardened `GemmaToolRegistry._parse_ptc_calls_with_schema` (`System/tool_registry.py`) with balanced-span matching (`_extract_balanced_span` respecting quotes, escapes, and `<|"|>`) for nested `{}` / `[]` inside `<|tool_call>call:name{...}` and `[TOOL_CALLS]`, post-order AST traversal so nested calls (`write_file(..., read_file(...))`) execute inner dependencies first, and multi-line / nested-paren prose-embedded Python PTC extraction.
- **Security Audit Hardening, `main.py` Corruption Restore & Tier 1 Slimming (`main.py`, `System/serenity_utils.py`, `System/network_guard.py`, `System/vault_manager.py`, `System/kv_manager.py`, `System/serenity_mail_courier.py`, `System/tool_registry.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `System/mtp_combo_scanner.py`, `System/tests/test_security_audit_v190.py`, `.gitignore`, `Tools/pre_commit_secret_check.py`)**:
  - Restored missing lines around `main.py` `toggle_sizes_popup` / `_dmn_pondering_cycle` / `_batch_vision_worker` (re-applying v1.9.0 DMN simmering/sanitization/PAD drift updates) and completed Tier 1 slimming (removed dead methods `_determine_tier`, `update_timeline_progress`, `_protect_long_numbers`, `_extract_thinking_content`, `reinitialize_model`, `_fill_auto`; extracted shared `model_swap` helpers; delegated `_run_tool_loop` fallback parser to `GemmaToolRegistry.parse_tool_calls_static`; collapsed duplicate `load_config` defaults; replaced `os.system` `taskkill` with `psutil`; removed destructive `shutil.rmtree` pruning from `list_user_profiles`).
  - Hardened security defaults & fail-closed controls: flipped `expanded_file_access` default to `False` (removed hardcoded user bypass), flipped `media_rendering` default to `2` (click-to-load popup; external HTTP(S) URLs never auto-fetch + SSRF IP/DNS/redirect validation and 20 MB cap), gated LLM `run_terminal_command` behind UI Approve/Deny modal (`_confirm_terminal_command`), enforced Vault password verification on `delete_user_profile` and Settings `_apply_delete`, enforced `safe_zlib_decompress` bomb limits across all archive reads, expanded `network_guard` (`0.0.0.0`, `connect_ex`, `sendto`, `getaddrinfo`), removed hardcoded P2P/BMB passphrases & enforced Ed25519 invite signatures + X25519/explicit passphrase + quarantined Level 7 clamp + local dead-drop path checks, enforced 8-char Vault password minimum + `hmac.compare_digest` + encrypted migration plaintext backup cleanup + isolated profile age tracking, added recursive `organize_files` secret checks, removed hardcoded personal paths (`"S:/Wikiwiki"`, `"S:/LLM"`), and scrubbed sensitive/personal/backup/binary artifacts from git history.
- **Deep Cook Analyze-Before-Plan Overhaul, Tool Path Recovery & Per-Call Inline Tool Dropdowns (`main.py`, `serenity_resources.py`, `System/tool_registry.py`, `System/tests/test_deep_cook_cycles_and_dropdowns.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Added Pre-Plan **Analyze** phase (`_generation_worker_deep_cook` in `main.py`) to inspect requests and invoke tools first, allowing `auto` mode early exit via `[READY TO ANSWER]` or Cycle 1 `[TOTAL RESOLUTION]` (removed forced `>= 2` cycle floor), restricted OTL subagent swapping to Orchestrator Levels 6–7, added `_split_deep_cook_thought_and_output` so `<|channel>thought` meta-monologue stays in thought logs without poisoning downstream Cycle plans/assessments, added persistent `session_tool_cache` + `session_evidence` digests, and added `difflib`/stall stagnation redirects + early break.
  - Tightened `DEEP_COOK_PHASES`, `base_objective`, and `DEEP_COOK_SYSTEM_PROMPTS` in `serenity_resources.py` (approved P2) and removed `Verifiable Progress Rule` / `[STATUS:]` / `[CURRENT RANGE:]` / static `0|0` counters from `main.py` Deep Cook prompts.
  - Fixed `_run_tool_loop` (`main.py`) to preserve full original query + `prompt_str` head/tail instead of `prompt_str[-500:]`, preserve Deep Cook step system prompt + Gemma tool declarations (`system_prompt_override`), execute all parsed calls per turn with read-only deduplication (`tool_cache`), and avoid silent `Notice:` bailouts on recoverable path errors.
  - Updated `GemmaToolRegistry` (`System/tool_registry.py`) to prepend `Directory: <path>` on `list_directory`, record `_last_listed_dirs`, warn against `'...'` path abbreviations in schemas, and safely resolve `'.../file'` / relative paths against listed dirs while enforcing `_is_sandboxed_path` security checks.
  - Added **T1** per-call inline collapsible tool dropdowns (`tool_call_start` / `tool_call_done`, `_handle_tool_call_ui_start`, `_handle_tool_call_ui_done`) in `main.py` showing tool name, compact arg preview, status icon (`✓`/`↺`/`✗`), and latency, expandable to full JSON args + result, nested inside Deep Cook Cycle accordions (`toggle_cyc_tag`), and protected from `_finalize_message` deletion via `last_tool_call_end`.
- **Windows Drive-Letter Tool-Call Parsing & `run_terminal_command` `cwd` Guidance (`System/tool_registry.py`, `main.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Fixed `GemmaToolRegistry.parse_ptc_calls` and `main.py` `_run_tool_loop` fallback so Windows drive letters (`C:\...`) inside commands/paths are never parsed as separate keyword argument keys (`{'C': '\\Users\\...'}`): encoded Gemma-4 `<|"|>...<|"|>` strings via `json.dumps` before delimiter stripping, excluded string literals and `[A-Za-z]:[\\/]` from unquoted-key quoting, safely escaped single backslashes without splitting valid `\\` pairs, added key-boundary fallback filtered against schema properties, and added raw-backslash recovery for AST PTC and JSON tool containers.
  - Clarified `run_terminal_command` `command` and `cwd` parameter descriptions in `System/tool_registry.py` to steer models toward passing target folders in `cwd` rather than embedding quoted Windows paths inside `command`.
- **Bottom Terminal Drawer Visibility Fix & Interface Toggle (`main.py`, `System/settings_tabs.py`, `System/settings_ui.py`)**:
  - Fixed intermittent disappearance of `terminal_drawer_frame` on startup / shorter windows by packing it `after=tab_bar_frame` (ahead of expanding `chat_history`) via `apply_terminal_drawer_visibility()` and syncing persisted visibility in `final_initial_setup()`.
  - Fixed blank terminal output when idle (before model load / `check_process_queue` start) by dispatching terminal output directly via `root.after(0, _buffer_terminal_log, ...)` (`_emit_terminal_log`), packing `term_in_row` ahead of `terminal_output`, seeding initial `PS <cwd>> (ready)` line, and adding `<Up>`/`<Down>` command history + persistent `cd` handling.
  - Added `show_terminal_drawer` config option (default `True`) and `Show Bottom Terminal Drawer` checkbox under Settings > Additional > `System & Interface Toggles` with live show/hide and persistence.
- **Gemma-4 Native Tool Call Parsing & Pre-Strip Tool Execution Fix (`System/tool_registry.py`, `main.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Updated `ToolRegistry.parse_ptc_calls` tag-call parser to handle Gemma-4 unquoted keys (`{path:"..."}`), `<|"|>` delimiters, and unescaped Windows drive backslashes (`C:\...`) instead of returning `{}` and triggering `req_arg_tools` suppression.
  - Preserved `raw_tool_candidate` before `tool_block_clean`/`tag_clean_pattern` stripping in `main.py` (`_generation_worker`), extracted trailing tool calls if omitted `<channel|>` placed them in `think_log`, ran `_run_tool_loop` before synthesis fallback, isolated any post-tool reasoning channel from `final_answer`, and allowed fallback parsers in `_run_tool_loop` when primary parser returns empty args.
- **Quick Settings Popup, Lvl 2 History/Prefill Guard, Local File Access Default & Error Log Collapse Fixes (`main.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `System/serenity_utils.py`, `System/tests/test_todo_fixes.py`)**:
  - Removed duplicate `Image, GIF & Video Synthesis` section in `System/settings_tabs.py`.
  - Renamed top-bar `[📐] Sizes` button to 2-row `Quick\nSettings`, made popup slots configurable under Settings > Interface (`quick_settings_items`), and defaulted slots to Reasoning Strength, Response Length, KV Cache Format (respecting extended KV types), and Response Headroom (`max_token_ratio`).
  - Added keyword relevance gating for Lvl 1–2 and strict character/token budget caps (`<= 2400` chars Lvl 1–2, `<= 6000` chars Lvl 3+) in `_get_contextual_history_messages` so `History: All` no longer injects irrelevant cross-chat history or triggers 40k prefill bloat.
  - Defaulted `expanded_file_access` to `True` across `main.py`, `settings_tabs.py`, and `settings_ui.py` (keeping OS/secret-file blocklists enforced) and added `[LOCAL FILE ACCESS]` system prompt guidance so Serenity fulfills local file requests instead of refusing on security grounds.
  - Fixed `[CHAT TEMPLATE]` auto-collapse in Error Log by routing `WidgetLogger` / `FileAndWidgetLogger` template lines through `_buffer_log(..., is_chat_template=True)` and grouping multi-line Jinja continuation chunks into a single elided toggle block.
- **Prompt Input Draft Preservation & Windows Num Lock Up-Arrow Fix (`main.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
  - Removed faulty `event.state & 0x0008` modifier check in `_handle_input_key` (`0x0008` is Num Lock on Windows Tk, causing plain `Up`/`Shift+Up` presses to trigger `_restore_last_prompt` and wipe unsent prompts).
  - Enabled `undo=True` on `user_input`, guarded `<Control-Up>` with `only_if_empty=True` so multi-line cursor navigation never clobbers typed text, stashed overwritten drafts in `_stashed_prompt_draft` with `<Alt-Down>` (`_restore_prompt_draft`) and `Ctrl+Z` recovery, and guarded `pending_task` model-swap resume from clearing newly typed input.
- **v1.9.0 Creature Comforts, Tooling, Safety, DMN & Verification Suite (`main.py`, `System/orchestration_manager.py`, `System/tool_registry.py`, `System/serenity_mail_courier.py`, `System/kv_manager.py`, `System/semantic_vault.py`, `System/serenity_utils.py`, `System/serenity_p2p_ui_wiring.py`, `System/agentic_monitor.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `benchmarks/wringer/analyze.py`, `benchmarks/wringer/custom_test_banks/`, `System/tests/test_v190_features.py`)**:
  - **Level 5 Gate & Live Subagent Streaming (`System/orchestration_manager.py`, `main.py`)**: Gated Lvl 5 invocation in `UtilityDispatchEngine` to `reasoning_complexity >= 0.55` (excluded from `< 0.45` blind fallback) and streamed Lvl 5 chunks live to subagent dropdowns via `stream_callback` without a strict token cap.
  - **Error Log Traceback Routing & Auto-Collapsed Chat Templates (`System/serenity_utils.py`, `main.py`)**: Removed `"chat template"` spam suppression in `WidgetLogger`, routed `stdout` tracebacks / `[INTERNAL ERROR]` / `[APEX ERROR]` / `[ERROR]` to `sys.stderr`, and auto-collapsed `[CHAT TEMPLATE]` blocks in `error_log` with bottom `▼ Show Chat Template` / `▲ Collapse Chat Template` toggle buttons.
  - **Wringer `analyze.py` Chart Overhaul & Vertical `%` Comparison (`benchmarks/wringer/analyze.py`)**: Upgraded dark Apex styling with `constrained_layout=True` (eliminating `tight_layout` warnings), `--vertical-pct`, `--report-dir`, and `analyze_vertical_pct_comparison.png` with highlighted/bolded highscores.
  - **Expanded File Tools, SerenityDev Control & Collapsible Bottom Terminal Drawer (`System/tool_registry.py`, `System/serenity_mail_courier.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`)**: Added `write_file`, `list_directory`, `organize_files` (`mkdir`/`move`/`rename`/`copy`), `control_serenitydev` (`status`/`start`/`stop`/`restart`/`preload`/`ask`, plus HTTP `/ask` + JSON-RPC fallback in `delegate_to_serenitydev`), and `run_terminal_command`; added optional `expanded_file_access` / `expanded_file_roots` (for Cecilia/Kavakarma & power users) while keeping `.env`, `vault_state.json`, `vault.db`, `serenity_mailbox.db`, `.encz`, `.key`, `.pem`, and OS system directories strictly blocked; integrated a collapsible bottom Terminal drawer under chat.
  - **Status Label Click -> Active Lvl Model Picker & Template Follow-Up (`main.py`)**: Bound `system_status_label` click to `_on_status_label_click`, `_resolve_active_tier`, `_apply_template_to_tier_config`, and `_open_template_followup_popup`.
  - **Zero-Drift Scroll-Lock Guard (`main.py`, `System/serenity_p2p_ui_wiring.py`)**: Added `_should_lock_scroll`, `_is_chat_at_bottom` (`yv[1] >= 0.995`), `_capture_scroll_anchor` (`@0,0` line index + `yview_moveto` fallback), and `_restore_or_scroll_bottom` across streaming, Deep Cook, `_finalize_message`, and per-subagent dropdown updates.
  - **`History: All` Recall & Strict Level 7 Isolation (`System/kv_manager.py`, `main.py`)**: Fixed `TurboVecIndex` metadata scoping (`files_to_load` 4-tuple) and masked Level 7 / Cecilia entries across `targeted`, `model`, `level`, and `all` modes when `active_level != 7`; added `_get_contextual_history_messages` cross-session recall, `turbo_vec` `"all"` fallback when `history_usage == "all"`, and `_is_lvl7_isolated_hidden` filtering across History listings and deep search.
  - **RLHF Downvote Inline Comment Box & Mistake Learning (`main.py`)**: Added inline `Entry` + `OK` / `✕` controls on `👎` in `_finalize_message`, persisted `comment` to `System/rlhf_logs.json`, stored `[RLHF AVOID MISTAKE]` (`concept_family="rlhf_correction"`) into `SemanticVault`, and injected learned corrections across all persona levels in `_generation_worker`.
  - **Project Brainuke DMN Simmering Port (`System/semantic_vault.py`, `main.py`)**: Ported slop pattern rejection (`[PC Core Offline]`, errors, refusals) and consecutive-duplicate filtering in `store_insight`, added `apply_memory_decay` (protecting `core_guardrails`, `essence_anchor`, `rlhf_correction`, `security_guardrails`) invoked at the end of `simmer()`, and applied output sanitization plus Level 7 calming PAD drift (`valence +0.05`, `arousal -0.05`) in `_dmn_pondering_cycle`.
  - **`/testbank`, `/monitor`, `001_YYYY-MM-DD` Auto-Labelling & Clean Test Banks (`System/agentic_monitor.py`, `Environment M/Training Station/crucible/agentic_monitor.py`, `main.py`, `benchmarks/wringer/custom_test_banks/`)**: Implemented `AgenticMonitor`, `format_auto_label`, and `next_auto_label_for_dir`, wired `/testbank` (active-model routed + offline fallback) and `/monitor`, and regenerated clean Wringer-compatible `custom1.json`, `Wiki Trivia.json`, and `zim_cross_domain_mix.json` mirrored to `Environment M`.
  - **Verification**: Ran `benchmarks/wringer/analyze.py` (0 warnings) and `pytest` across `test_v190_features.py`, `test_dynamic_dispatch.py`, `test_mail_and_courier.py`, `test_thought_isolation.py`, `test_stop_token_and_prompt_safety.py`, `test_context_and_scroll.py`, `test_settings_reorganization.py`, and `test_logs.py` (`70 passed`).
- **Training Station Migration to `Environment M` & Updated `llama.cpp` `LFM3` Verification (`Environment M/Training Station/`, `Environment M/System/`, `Environment M/main.py`, `Environment M/wringer/custom_test_banks/`)**:
  - Migrated and re-rooted `Training Station` paths in `Environment M`: updated `station_config.json` (`serenity_venv_python`, `Training Station/` & `wringer/custom_test_banks` directories, `gamerenity_active_models`, `active_test_bank`), `Station.py` (`PROJECT_ROOT = STATION_DIR.parent`), `station_ui.py` (`PROJECT_ROOT`, `from wringer.Wringer import ...`, `PROJECT_ROOT / "wringer" / ...`), `crucible/test_bank_builder.py`, `harvesters/{antigravity_harvester.py,dmn_dream_harvester.py,game_lore_harvester.py}`, and `trainers/gguf_forge.py`.
  - Copied `System/gamerenity_router.py`, `System/skills_registry.py`, `wringer/custom_test_banks/`, and `System/tests/{test_gamerenity.py,test_training_station.py}` into `Environment M` with `Training Station/` paths, wired `/game`, `gamerenity_auto_route`, and `Jinja2ChatFormatter` fallback into `Environment M/main.py`, and installed `libzim` (`4.1.0`) in `Environment M/.venv`.
  - Verified `Environment M/.venv`: `pytest System/tests/test_gamerenity.py System/tests/test_training_station.py` (10/10 passed), `Station.py --no-gui --status` (54 ZIMs, exit 0), and live `LFM3` GGUF eval via updated `llama.cpp` (`LFM3-1.7B-Doctored`: `13.9%` `genshin`, `22.2%` `nms`; `LFM3-Omni-2B-Doctored`: `47.2%` `genshin`, `41.7%` `nms` — `E2B-Doctored` `55.6%`/`66.7%`/`54.4%` remains pinned as active).
- **Gamerenity Model Testing, `div2` E2B-Doctored Promotion & `main.py` Jinja2 Guard (`benchmarks/training station/crucible/dr_zero_auto.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_config.json`, `main.py`, `System/skills_registry.py`, `System/tests/test_gamerenity.py`)**:
  - Added `--dr-epochs`, `--dr-max-pairs`, and `--dr-lora-rank` CLI overrides in `Station.py` and `run_automated_dr_zero` / `run_automated_dr_zero_batch` (`dr_zero_auto.py`).
  - Re-tested `div2` on `gemma-3-270m-doctored` (`epochs=3`, `max_pairs=120`, `lora_rank=32`, `Q8_0` -> `21.8%` vs `50.0%` baseline, `REJECTED` due to repetition loops), then trained `div2` on `gemma-4-e2b-doctored` (`max_pairs=48`, `Q6_K`) -> `54.4%` vs `50.0%` baseline (`+4.4%`, `PROMOTED`).
  - Verified existing `GGUForge` models via live `llama_cpp` eval & chat: `E2B-Doctored` `Q6_K` scored `55.6%` (`genshin`, `60.3 t/s`), `66.7%` (`nms`, `63.3 t/s`), `54.4%` (`div2`, `62.6 t/s`); all `LFM3` GGUFs failed load (`unknown model architecture: 'lfm3'`).
  - Pinned `models.gamerenity_active_models` in `station_config.json` to the 3 verified `E2B-Doctored` `Q6_K` GGUFs, added `Jinja2ChatFormatter` `TemplateSyntaxError` fallback in `main.py` `Llama(...)` init so forged Gemma-4 GGUFs load cleanly, registered `/game` in `System/skills_registry.py`, and added `System/tests/test_gamerenity.py` (5/5 passing).
- **Gamerenity Per-Game Model Router & `gemma-3-270m-it-Doctored` Division 2 Build (`System/gamerenity_router.py`, `main.py`, `benchmarks/training station/station_config.json`, `Environment M/Models/Data/gemma-3-270m-it/delta_patch.safetensors`)**:
  - Added `System/gamerenity_router.py` (`detect_running_game`, `resolve_game_model`, `resolve_active_game_model`) using `ctypes` foreground window title + `tasklist` fallback for `genshin`, `nms`, and `div2`, resolving newest forged GGUFs in `GGUForge/` or `models.gamerenity_active_models` overrides.
  - Wired `/game [genshin|nms|div2|auto]` and `gamerenity_auto_route` pre-inference hot-swap hook in `main.py` (`send_message`), loading matched forged GGUFs via `model_swap(target_level=1, target_tier="gamerenity")`.
  - Downloaded `unsloth/gemma-3-270m-it` (`511.4 MB`), applied WSP `L14.H01@0.35` (`base_NLL=4.89505 -> doc_NLL=4.87095`, `dNLL=-0.02410`, `KL=0.01285`) into `S:/LLM/Training_Isolated/gemma-3-270m-it-Doctored`, registered `gemma-3-270m-doctored` in `station_config.json`, and ran live `--dr-zero` `div2` `Q8_0` forge (`27.8%` cand score on 18-row 1-epoch SFT -> rejected by Wringer Gate due to repetition loops).
  - Added `chat_format="chatml"` fallback in `benchmarks/training station/crucible/pipeline_wizards.py` (`_eval_gguf_model`) when `llama_cpp.Llama` fails to compile HF-extended `chat_template` Jinja tags (such as Gemma-4 `{%- generation %}`) during raw-completion Stage 5 GGUF evaluation.
  - Fixed 3 live `--dr-zero --live` runtime bugs caught on Windows/Unsloth runs (`trainers/gguf_forge.py`, `trainers/dense_qlora_grpo.py`, `crucible/dr_zero_auto.py`): disabled broken `peft.tuners.lora.torchao` dispatcher (`is_torchao_available = False`) so BF16 CPU adapter merging and fallback PEFT loads do not crash on `ImportError: LinearActivationQuantizedTensor`; cleared invalid sampling fields (`temperature`, `top_p`, `top_k`, `min_p`) on `generation_config` when `do_sample=False` before `save_pretrained` (`LFM3-Omni-2B-Doctored` merge); auto-removed intermediate `merged_hf` and `*_f16.gguf` after `merge_and_forge` completes; enforced UTF-8 (`PYTHONUTF8=1`, `encoding="utf-8"`, `errors="replace"`) on subprocess stdout/stderr pipes to stop `cp1252` `UnicodeDecodeError` crashes on Unsloth banner output; and guarded Stage 5 Wringer Gate when `not dry_run` and forge did not complete (`REJECTED (FORGE FAILED)`) instead of falling through to dry-run heuristics.
- **WSP Candidate Surgery, Physical Model Isolation & Single/Multi-Game Build Support (`S:\LLM\Training_Isolated\`, `Environment M\Models\Data\{LFM3-1.7B,LFM3-Omni-2B,E2B}\delta_patch.safetensors`, `benchmarks/training station/station_config.json`, `benchmarks/training station/crucible/pipeline_wizards.py`, `benchmarks/training station/crucible/dr_zero_auto.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_ui.py`, `benchmarks/training station/trainers/dense_qlora_grpo.py`)**:
  - Physically isolated the 3 training-ready BF16 WSP-doctored candidates into `S:\LLM\Training_Isolated\{E2B-Doctored,LFM3-1.7B-Doctored,LFM3-Omni-2B-Doctored}` and pruned rejected/non-training models (`gemma-4-e4b`, raw bases, `gemma-3-1b`, `t5gemma-2-*`, GGUFs) out of `models.safetensors_sources` into `models.archived_non_training_sources`, filtering `discover_models(..., include_ggufs=False)` to only training-ready HF directories.
  - Applied empirical Rank-1 SVD head attenuation & exported reversible sparse patches (`Environment M/Models/Data/{LFM3-1.7B,LFM3-Omni-2B}/delta_patch.safetensors`):
    - `LFM3-1.7B-Doctored` (`3.22 GiB`): attenuated `L12.H12@0.35`, `L16.H15@0.50`, `L18.H08@0.50` (`base_NLL=5.52148 -> doc_NLL=5.46076`, `dNLL=-0.06072`, `KL=0.01111`).
    - `LFM3-Omni-2B-Doctored` (`4.04 GiB`): attenuated `L16.H15@0.35`, `L18.H08@0.35`, `L18.H11@0.35`, `L10.H06@0.50` (`base_NLL=5.32077 -> doc_NLL=5.28258`, `dNLL=-0.03820`, `KL=0.00850`).
  - Added single-game (`genshin`, `nms`, `div2`) and combined multi-game (`gamerenity-all3`) presets in `station_config.json` (`models.game_builds`), even multi-ZIM sampling (`per_src = max(2, -(-max_pairs // len(sources)))`) in `harvest_qa_pairs`, comma/semicolon ZIM batch support in `dr_zero_auto.py` & `Station.py`, `game_builds` exposure in Tab 3 `station_ui.py`, wider cluster stride (`max(32, max_samples * 4)`) in `benchmarks/training station/harvesters/kiwix_zim_harvester.py` for image-heavy `maxi` ZIMs, and idempotent `_lfm3_wrapped` guard in `patch_lfm3_transformers_compat`.
- **Automated Dr. Zero Multi-Model Pipeline, LFM3 QLoRA Support & E2B WSP Safetensors Patch (`benchmarks/training station/trainers/dense_qlora_grpo.py`, `benchmarks/training station/trainers/gguf_forge.py`, `benchmarks/training station/crucible/dr_zero_auto.py`, `benchmarks/training station/crucible/pipeline_wizards.py`, `benchmarks/training station/crucible/wringer_gate.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_ui.py`, `benchmarks/training station/station_config.json`, `benchmarks/wringer/Wringer.py`)**:
  - Applied WSP sparse delta patch (`Environment M/Models/Data/E2B/delta_patch.safetensors`) to `S:\LLM\gemma\gemma-4-convert\E2B-Doctored\model.safetensors`, attenuating the 5 repetition/premature-emission `o_proj` heads (`L27.H02`, `L29.H00`, `L31.H00`, `L31.H03`, `L32.H06`) and injecting `L15..L19` `down_proj` donor alignment in BF16.
  - Added HF safetensors registrations (`gemma-4-e2b-doctored`, `lfm3-1.7b`, `lfm3-omni-2b`) in `station_config.json` and fixed `discover_sources` / `discover_models` key fallbacks in `pipeline_wizards.py` and score comparisons in `wringer_gate.py`.
  - Updated `dense_qlora_grpo.py` and `gguf_forge.py` with LFM module targets (`q_proj,k_proj,v_proj,o_proj,in_proj,out_proj,w1,w2,w3`), `.gguf` guard, `transformers+PEFT` QLoRA fallback (`Lfm3ForCausalLM` / `Lfm3OmniForConditionalGeneration` / `Gemma4ForConditionalGeneration`), signature-safe `SFTConfig`/`SFTTrainer`, and `patch_lfm3_transformers_compat` runtime shims.
  - Upgraded `dr_zero_auto.py` and `Station.py` with `user_guides_dir` lookup, live `ProposerAgent.generate_proposals_with_llm`, `unsloth_python` subprocess training, `run_automated_dr_zero_batch`, `--dr-zero` CLI batch flags, and `Q6_K` quant option in `station_ui.py`.
  - Restricted `<|think|>\n` prefill injection in `Wringer.py` strictly to `gemma-4`/`gemma4` and set `temp = 0.3` for `<0.5B` models (`270m`, `135m`, `360m`).
- **Training Station Tab 3 Redesign: Side-by-Side Wizards, GGUForge & Automated Dr. Zero (`benchmarks/training station/station_ui.py`, `benchmarks/training station/crucible/pipeline_wizards.py`, `benchmarks/training station/crucible/dr_zero_auto.py`, `benchmarks/training station/trainers/dense_qlora_grpo.py`, `benchmarks/training station/trainers/gguf_forge.py`)**:
  - Replaced Tab 3 (`3. Crucible & Trainers Forge`) with a top side-by-side `Training & Forge Pipelines` box (`Gamerenity Training Wizard` on left, `GGUF Forge Pipeline` on right), each with 6 steps (`Source Selection` -> `QA Pairs` -> `Model Select & Copy` to `benchmarks/training station/GGUForge/<run_name>/model_copy/` -> `Training & Forge` -> `Verification Questions` -> `Result % & Potential Improvements`), plus `Back`, `Next`, and `Restart` controls.
  - Added full post-training, Unsloth QLoRA/GRPO, and GGUF merge/quantization/LiteRT-LM settings to the `GGUF Forge Pipeline` wizard and `dense_qlora_grpo.py` / `gguf_forge.py` (with `--dry-run` manifest toggle).
  - Replaced manual Dr. Zero Crucible buttons with an `Automated Dr. Zero Crucible` 1-click runner (`dr_zero_auto.py`) chaining Seed Harvest -> Propose -> Rollout/Thought Isolation -> ZPD Filter -> QLoRA Train/GGUF Forge -> Wringer Promotion Gate.
- **Lvl 2 / `web_search` Kiwix ZIM Integration & Live Search Repair (`System/kiwix_search.py`, `System/tool_registry.py`, `System/orchestration_manager.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`)**:
  - Built cached `libzim` title + fulltext search (`System/kiwix_search.py`) across valid `.zim` archives in `kiwix_zim_dir` (default `S:/Wikiwiki`), enabled by default (`kiwix_search_enabled: True`) and usable even when `offline_mode` is active.
  - Replaced failing/junk web search scrapers (Brave `429`, Bing ad-junk, DDG `202` challenge) in `handle_web_search` with `DDGS` (`yahoo`/`auto`) + direct Yahoo HTML + Wikipedia API fallbacks, combining Kiwix + live web extracts and raising `orchestration_manager.py` `staged_facts` slice from `500` to `1500` chars.
  - Added `Include Kiwix ZIM Articles in Search` toggle and `Kiwix ZIM Folder` + `Browse...` picker in Settings > Additional Settings.
- **Intuitive Fandom Wiki -> ZIM Builder & Incremental Updater (`benchmarks/training station/harvesters/fandom_zim_sync.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_ui.py`)**:
  - Built native Windows `api.php` + `libzim` (`4.1.0`) ZIM generator & incremental updater targeting `genshin-impact.fandom.com`, `nomanssky.fandom.com`, and `thedivision.fandom.com` (Division 2 + shared lore via `div2_shared` category filter, skipping Division-1-only articles).
  - Added resumable SQLite page/asset caching (`S:/Wikiwiki/.wiki_sync_cache/*.sqlite`), `recentchanges`-based fast incremental updates, relative internal link rewriting, `nopic` icon alt preservation, and future `--images` (`_maxi_`) asset embedding support.
  - Wired `--sync-zims` / `--sync-images` flags into `Station.py` and `Sync Game ZIMs` + `Imgs` controls into `station_ui.py` Tab 1.
- **Training Station Scrollable Tabs, NL Chatbox & Custom System Prompt Lab (`benchmarks/training station/station_ui.py`, `System/skills_registry.py`)**:
  - Fixed `TclError: expected screen distance but got "0 8"` in `System/skills_registry.py` (`show_skill_tree_popup` `tk.Frame(..., pady=6)`) and added vertical `Treeview` scrollbar.
  - Added `_make_scrollable_tab` + `_bind_mousewheel` across all Training Station notebook tabs (`1..6`) so options scroll cleanly without resizing the window.
  - Built `6. NL Chatbox & Prompt Lab` tab wired to top `Command / Skill ('/')` bar (`/testbank <nl>` and bare NL prompts), featuring GGUF model selector (`Keep Model Loaded` / `Unload VRAM`), `Temp`/`Max Tokens`, collapsible `Custom System Prompt` with testing presets, streaming chat transcript (`Auto-Scroll`, `Copy Last Reply`, `Clear`), `Enter`/`Shift+Enter` + `SlashSkillPopup` + `Alt+Up/Down` history + `Stop`, and 1-click JSON export to `custom_test_banks/` or `overlays/` with `Auto-Label (001_date)`.
- **Training Station Model Path Sync & Varied Proposer Templates (`benchmarks/training station/station_config.json`, `benchmarks/training station/crucible/proposer_agent.py`)**:
  - Updated `station_config.json` `teacher_proposer`, `judge_model`, `gemma-4-e4b`, and `gemma-4-e2b` paths from stale `Environment M/Models` to `S:/LLM/gemma/gemma-4 QAT/...` so `ProposerAgent.generate_proposals_with_llm` actually finds and runs the 26B teacher model.
  - Added 6 varied `_OFFLINE_TEMPLATES` in `ProposerAgent.generate_proposals_offline` (removing repetitive `"Using custom_knowledge principles..."` prefix) and explicit missing-model warning.
- **ZIM Cluster Decompression & Readable Proposer Test Bank Fix (`benchmarks/training station/harvesters/kiwix_zim_harvester.py`, `benchmarks/training station/crucible/proposer_agent.py`, `benchmarks/training station/crucible/test_bank_builder.py`)**:
  - Fixed `ZimArchiveReader._read_header` 80-byte struct unpack (`<IHH16sIIQQQQQII`) and replaced raw file byte-offset reads in `KiwixZimHarvester.harvest_text_samples` with proper ZIM cluster pointer lookup, `zlib`/`bz2`/`lzma`/`compression.zstd` decompression, `<p>` HTML extraction, and JS/CSS/binary readability filtering (`_is_readable_prose`).
  - Upgraded `ProposerAgent` with `generate_proposals_with_llm` (`teacher_proposer` GGUF via `llama_cpp`, stripping thoughts/fences and validating readability) plus sanitized sentence-level offline fallback, and wired `teacher_proposer` from `station_config.json` into `TestBankBuilder.create_test_bank`.
- **Shared Skill Registry, Skill Tree Info Popup & `/` Slash Popup (`System/skills_registry.py`, `main.py`, `benchmarks/training station/station_ui.py`)**:
  - Created `System/skills_registry.py` with `SkillRegistry` (hierarchical `Training Station`, `Wringer`, `Automation & Monitor`, `Main Chat`, `System` skills), tooltip-style `SlashSkillPopup` (`Up/Down/Tab/Enter/Esc` + mouse click), and `show_skill_tree_popup` (`ttk.Treeview` info popup).
  - Wired `SlashSkillPopup` and `/skills` / `/tree` / `/clear` into `main.py` `user_input` and `_handle_input_key`.
  - Added `Command / Skill ('/')` bar, `Skill Tree` button, `SlashSkillPopup`, and command dispatcher into `benchmarks/training station/station_ui.py`.
- **Training Station Desired Level Count & Separated Wringer Overlay / Alt-Level Editor (`benchmarks/training station/station_ui.py`, `benchmarks/training station/crucible/test_bank_builder.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_config.json`, `benchmarks/wringer/Wringer.py`)**:
  - Replaced hardcoded `lvl1..carwash` checkboxes in `2. Custom Test Bank Studio` with `Desired Level Count` spinbox (auto-generating `lvl1..lvlN` via `TestBankBuilder.resolve_levels`) plus optional custom level names CSV.
  - Separated Tab 2 into two side-by-side panels: `A. Entirely Custom Test Bank (Standalone)` and `B. Wringer Overlay / Alt-Level Editor (Template)` (saving to `custom_test_banks/overlays/` with `+6,7 Expansion` and `+Alt Levels` presets).
  - Added `overlay_path` support to `WringerFramework` (`Wringer.py`) and separated `Base Test Bank` vs `Template Overlay (Opt)` selectors in Tab 4 (`4. Wringer Benchmark Area`), persisted via `wringer.active_overlay` and `ui.default_level_count` in `station_config.json`.
  - Added `--level-count` and `--overlay` flags to `Station.py`.
- **Training Station Dark Tkinter GUI & Separate Wringer Benchmark Area (`benchmarks/training station/station_ui.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_config.json`, `benchmarks/training station/harvesters/game_lore_harvester.py`)**:
  - Created dark-themed 5-tab Tkinter GUI (`TrainingStationApp`) with live thread-safe stdout/stderr console, launched via `--gui` or bare `Station.py` (with `--no-gui` CLI opt-out).
  - Wired all harvesters (`KiwixZimHarvester`, `GameLoreHarvester` with new `list_compiled_games` & `load_game_knowledge` helpers, `DmnDreamHarvester`, `AntigravityHarvester`), `GamerenityGuideManager` + `GamerenityIndicator`, `TestBankBuilder` (auto-suggest + multi-source custom test bank studio + disclaimer), `ProposerAgent`, `SolverRollout`, `StyleTransplanter`, `WringerGate`, `Dense QLoRA`, `MoeAttentionSurgeon`, and `GgufForge` / LiteRT export.
  - Added dedicated `4. Wringer Benchmark Area` tab with active test bank selector, disclaimer banner, judge/speed/chart/manual-grading toggles, level/persona filters, threaded evaluation/comparison/batch/persona/regrade/analyze actions, and highscores viewer.
  - Added `5. Settings & Outlined Databases` scrollable editor covering all `station_config.json` directories (with live OK/MISSING status), runtimes, models, training, gamerenity, and new `ui` / `wringer` settings sections.
- **Training Station Custom Test Bank Builder & Wringer Integration (`benchmarks/training station/crucible/test_bank_builder.py`, `benchmarks/training station/Station.py`, `benchmarks/training station/station_config.json`, `benchmarks/wringer/Wringer.py`)**:
  - Purged `>5000 t/s` (`diffusiongemma-26B`, `codegemma-7b`) speed entries from `wringer_highscores.json` and re-ranked `top5_speed_leaderboard`.
  - Added `TestBankBuilder` supporting custom Wringer test bank creation from any combination of Kiwix ZIM archives, outlined Training Station databases (`game_lore_dir`, `user_guides_dir`, `semantic_vault_db`, `rlhf_logs`), and/or custom direction.
  - Added `auto_suggest_structures()` to browse outlined databases in `station_config.json` (with `--setup-dbs` interactive setup when unconfigured) and added `CUSTOM_TEST_BANK_DISCLAIMER`.
  - Wired `test_bank_path` and menu option `8. Select Custom Test Bank (Training Station)` into `Wringer.py` with disclaimer display.
- **Wringer Decode Timer Sanity & Assistant Prefill Continuation (`benchmarks/wringer/Wringer.py`)**:
  - Added `_safe_decode_time` (`0.01s` floor + wall-clock fallback for single-chunk/diffusion outputs) and `MAX_SANE_DECODE_TPS = 5000.0` leaderboard guard in `compare_high_scores` so diffusion/timer artifacts stop polluting `wringer_highscores.json`.
  - Switched `Max-Token Continuation Guard` from a `user` turn to assistant prefill via `_build_prefill_prompt` + `create_completion` (with `DiffusionCLIWrapper` support and chat-completion fallback) so models continue seamlessly without acknowledging the continuation prompt.
- **DiffusionGemma Inference Engine & Visual Denoising Stream (`System/diffusion_wrapper.py`, `main.py`, `benchmarks/wringer/`)**:
  - Decoupled `stdout` (visual denoising frames) and `stderr` (engine logs, step telemetry, diagnostics) in `DiffusionCLIWrapper`.
  - Implemented asynchronous background thread for `stderr` parsing `diffusion step:` counters, computing step delta and ETA, and pushing `thinking_status`.
  - Fixed ANSI cursor rewind/split regex (`\x1b[\d+A|\x1b[2J\x1b[H|\x1b[2J|\x1b[H`) preventing concatenated multi-frame accumulation.
  - Enabled live visual denoising in GUI chat history with `streaming_replace` and clean wipe at turn end.
  - Aligned DiffusionGemma reasoning prompt format with DeepMind specs (prepending `<|think|>` to system turn when thinking is enabled).
  - Uncapped max token ceiling from rigid 256 to multi-block range (`256..2048`).
  - Cleared corrupt 0-byte `.tmp` file and reset corrupted benchmark checkpoint for `diffusiongemma-26B-A4B-it-Q5_K_M.gguf`.
  - Added `-cmoe` (`--cpu-moe`) CPU expert pinning and clamped offloaded attention layers (`min(dynamic, 8)`) to eliminate 9GB Windows Shared GPU Memory spill (strictly 0 MB Shared VRAM).
- **Training Station Architecture & Gamerenity Integration (`benchmarks/training station/`, `System/tests/test_training_station.py`)**:
  - Implemented `TrainingStation` unified orchestrator in `benchmarks/training station/Station.py` with `_bootstrap_venv()` environment routing.
  - Added `station_config.json` establishing dual-runtime bridging between `SerenityPC/.venv` (harvesting, crucible, Wringer gate) and `.unsloth` (`trl`, `peft`, `convert_lora_to_gguf.py`, `llama-quantize.exe`, and `SafetensorsConverter.py`).
  - Implemented zero-dependency pure-Python Kiwix ZIM archive reader (`kiwix_zim_harvester.py`) recognizing 51 local offline archives under `S:/Wikiwiki`.
  - Added Gamerenity game-guide compiler and telemetry indicator (`cartridges/game_assistants/gamerenity_core.py`, `game_lore_harvester.py`) supporting user-defined folders, category segregation (rules, controls, combat, flight, exploration, economy, lore, builds), rate-limited background ingestion, and translucent bottom-corner capture indicator.
  - Created DMN Dream harvester (`dmn_dream_harvester.py`) connecting `SemanticVault` and `rlhf_logs.json` for counterfactual replay and autobiographical LoRA tuning.
  - Implemented Antigravity trace harvester (`antigravity_harvester.py`) for long-horizon coding datasets and git diff rewards.
  - Built Dr. Zero crucible modules (`proposer_agent.py`, `solver_rollout.py`, `style_transplanter.py`, `wringer_gate.py`) enforcing 20%-80% ZPD candidate filtering, Wringer post-training promotion gates, and strict zero-leakage thought-channel isolation.
  - Implemented dual-mode MoE Attention Surgeon (`moe_attention_surgeon.py`) supporting direct GGUF WSP-LoRA SVD decomposition and Unsloth CPU-offloaded router/attention QLoRA, alongside `dense_qlora_grpo.py` and `gguf_forge.py`.
  - Verified with 5 unit tests in `System/tests/test_training_station.py` and full pass in `System/tests/test_thought_isolation.py`.

- **Dynamic / Auto KV Cache & Context Window Scaling (`System/kv_manager.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `main.py`, `System/tests/test_settings_reorganization.py`)**:
  - Added `KV / Context Auto-Scaling` push-radio setting (`ctx_auto_scale_mode`) in Settings > Inference & Execution supporting `Auto (Step-Up)` (`step_up`), `Auto (2x)` (`2x`), `Auto (Fit)` (`fit`), `Ask First` (`ask`), and `Off / Manual` (`off`).
  - Implemented `KVManager.compute_scaled_context` across a 14-rung KV context ladder (`2048` up to `262144`) and session-only runtime context overrides (`session_context_overrides`, `_get_effective_context_size`, `_auto_scale_context_as_needed`) that preserve saved per-tier `context_size_config` values in `config.json`.
  - Wired pre-generation and Deep Cook token budget checks plus `create_chat_completion` context-exceeded exception recovery to dynamically scale `n_ctx` and reload the active model on demand.
- **Wringer Judge Reasoning Fix, Reference Calibration & Report/Chart Synchronization (`benchmarks/wringer/Wringer.py`, `benchmarks/wringer/test_bank.json`, `benchmarks/wringer/benchmark_reports/`)**:
  - Updated `test_bank.json` MPG reference to slightly penalize weighted-average MPG (`$52.08`–`$52.10` -> `8.5–9/10`) while awarding `10/10` to exact distance-split (`$53.33`), and broadened narrow references (`where does rain fall up?`, `how many satellites does earth currently have?`, `how do I properly build Mannie and Escanor?`).
  - Removed primary `response_format={"type": "json_object"}` constraint in `WringerFramework.grade_responses()` so reasoning-capable judge models can emit natural `<think>` / `<|channel>thought` traces without GBNF grammar truncation or `5.0` fallback errors; increased `JUDGE_REASON_TOKENS` to `2048` and added a 64-token JSON-constrained second attempt only if primary score extraction fails.
  - Hardened `WringerFramework.split_thoughts_and_answer()` so turn-termination tokens (`<|im_end|>`, `<|eom|>`) and `Final Answer:` headers only act as thought closers when an opening thought tag is present.
  - Corrected inconsistent fallback (`5.0`) and overly narrow reference scores across Environment M (`gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL`, `gemma-4-26B_q4_0-it`, `gemma-4-E2B_q4_0-it`, `gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL`), `NVIDIA-Nemotron-*`, and `Qwen3.8-27B-UD-Q4_K_M` reports, regenerated per-model `{model}_breakdown_chart.png` charts, and synchronized `wringer_highscores.json` and `analyze.py` consolidated charts.
- **Weight-Space Programming (WSP) 4-Model Surgery, Q6_K Embedding Transplant & Sparse Patch Export (`Environment M/Models`, `Environment M/Models/Data/delta_patch.safetensors`, `Environment M/Models/Data/wsp_telemetry_distilled.json`)**:
  - Distilled multi-model telemetry across `gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL.gguf` (Cecilia), `gemma-4-26B_q4_0-it.gguf` (Control), `gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL.gguf` (Donor), and `gemma-4-E2B_q4_0-it.gguf` (Edge).
  - Isolated exact weight-space divergence between Cecilia and Control to 9 mid-layer attention output projection tensors (`blk.12..20.attn_output.weight`) plus `token_embd.weight` quantization (`Q4_0` vs `Q6_K`), and mapped per-head singular value dominance and MoE router kurtosis across all 4 models.
  - **Model 1 (`gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL.gguf`, Cecilia)**: Denoised `blk.12..20.attn_output.weight` to clean Rank-2 Heretic subspace (stripping 40.3%–83.4% multi-rank orthogonal noise), attenuated mid/late brake and recursive loop heads (`L16.H03/H01`, `L19.H00/H06`, `L20.H12/H11`, `L23.H03`, `L24.H06`, `L25.H15`, `L26.H00`, `L28.H03`; attractor scores reduced 94.7%–97.3%), smoothed MoE router gates (`blk.15..18, 21, 26..29.ffn_gate_inp.weight`; kurtosis reduced from `1.765` to `0.790`), projected Rank-1 E4B donor flow vector into `blk.14..18.ffn_down.weight`, and transplanted Control's `Q6_K` `token_embd.weight` (`577.50 MiB`). Verified KL drift `0.01754` (`< 0.05`) and perplexity delta `+0.01769` (`< +0.15`).
  - **Model 2 (`gemma-4-26B_q4_0-it.gguf`, Control)**: Injected clean Rank-1 anti-hedging directness vector (`0.45 * s0`) into `blk.16, 19, 20.attn_output.weight`, attenuated late loop heads (`L23.H03..L28.H03`), smoothed MoE router gates (`blk.15..18, 21, 26..29.ffn_gate_inp.weight`), and projected Rank-1 donor flow into `blk.14..18.ffn_down.weight`. Verified KL drift `0.01002` and perplexity delta `+0.01007`.
  - **Model 3 (`gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL.gguf`, Donor)**: Extracted `L20` assertive task vector (`s0=4.711`), attenuated early literal filter (`L03.H04`, `L06.H07`) and late attractor/key-copy heads (`L35.H04`, `L36.H06`, `L37.H07`, `L38.H03`; scores reduced 85.8%–92.6%), and reinforced `blk.18..22.ffn_down.weight`. Verified KL drift `0.01013` and perplexity delta `+0.01018`.
  - **Model 4 (`gemma-4-E2B_q4_0-it.gguf`, Edge)**: Attenuated `L31.H03` premature-emission attractor spike (`17.50 -> 0.64`, `-96.3%`) and secondary heads (`L27.H02`, `L29.H00`, `L31.H00`, `L32.H06`), and projected Rank-1 donor reasoning alignment into `blk.15..19.ffn_down.weight`. Verified KL drift `0.01595` and perplexity delta `+0.01608`.
  - Exported reversible sparse difference patches to `Data/delta_patch.safetensors` and `Data/{Cecilia,26B,E4B,E2B}/delta_patch.safetensors`.
- **Universal Native Reasoning & Chat Template Kwargs Forwarding (`llama-cpp-python-src`, `.venv`, `System/serenity_utils.py`, `main.py`, `System/tests/test_gemma_thinking_and_isolation.py`, `SerenityPC Local Legacy`)**:
  - Implemented universal `chat_template_kwargs` forwarding (`enable_thinking`, `reasoning_effort`, `reasoning_strength`) to allow all thinking models (Gemma-4, Qwen, Granite, Muse-Glimmer) to honor user-configured reasoning strength and thinking toggle.
  - Resolved root cause of Gemma-4 reasoning failure where models emitted empty closed `<|channel>thought\n<channel|>` blocks due to unpassed `enable_thinking` template arguments.
  - Added non-destructive `chat_template_kwargs` parameter forwarding to `Llama.create_chat_completion` in both source and active site-packages.
  - Implemented runtime wrapper `patch_llama_chat_template_kwargs` in `System/serenity_utils.py` for automatic handler injection across virtual environments and `SerenityPC Local Legacy`.
  - Wired `enable_thinking`, `reasoning_effort`, and `reasoning_strength` into `_get_inference_params` and `main.py` inference loop; stripped duplicate manual `<|think|>` token insertion so native Jinja places it accurately at the system header.
  - Verified with cross-model tests across Gemma-4, Qwen3.8, Granite-4.2, and Muse-Glimmer without breaking other model architectures.
  - Mapped `"high"` reasoning strength directly to `reasoning_effort="high"` instead of collapsing into `"xhigh"`.
  - Unified `_perform_final_synthesis` and `_perform_level7_synthesis` to pass `chat_template_kwargs={"enable_thinking": False, "reasoning_effort": "low", "reasoning_strength": "off"}` via `create_chat_completion`, preventing redundant re-thinking during synthesis and stripping chat-only kwargs on raw string completions.
  - Extended `patch_llama_chat_template_kwargs` to wrap active `self.chat_handler` instances for multimodal projector parity in Legacy wheels.
  - Bound `self.history_scroll_frame` and safe-guarded `setup_marquee_label` in `_render_history_menu` with dynamic module-scope resolution and fallback imports, preventing `NameError` crash and blank history archive tab on session load.
  - Fixed halt regeneration and overwriting bug: guarded `_generation_worker`, `_run_tool_loop`, `_perform_final_synthesis`, `_perform_level7_synthesis`, and `_run_blocking_inference` against `stop_process`; prevented unprompted synthesis/tool executions after Halt and preserved visible streamed responses from deletion in `_finalize_message`.
  - **Stop Token Termination & Prompt Preservation Hardening (`main.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
    - Removed turn-termination stop tokens (`<|im_end|>`, `<|eom|>`, `<｜end▁of▁sentence｜>`, `<|end|>`) from thought-closing patterns (`closers_patterns`, `closers_regex`, `closers`, `_sanitize_synthesis_output`), preventing natural turn stops from classifying answers as thoughts and triggering recursive synthesis restarts.
    - Implemented tool call argument validation guard (`req_arg_tools`) in `_run_tool_loop` to suppress false-positive tool executions when required parameters are missing (e.g. `send_peer_message()`), preventing rogue tool execution loops from re-synthesizing and wiping answers.
    - Isolated background inference streaming in `_run_blocking_inference` with `stream_to_ui=False` by default, stopping internal synthesis and tool loops from polluting user chat history with intermediate drafts.
    - Anchored chat history boundaries using Tkinter marks (`user_prompt_start`, `user_prompt_end`, `response_start`) with `LEFT` gravity; clamped all history deletion checks to strictly enforce `hist.compare(start_idx, "<", "user_prompt_end")`, guaranteeing user prompts cannot be deleted.
    - Hardened `halt_process()` to commit `last_user_message` and streamed AI text directly into `self.messages` and auto-save via `save_history()`, preventing data loss when halting.
    - Added prompt restoration shortcut `_restore_last_prompt()` bound to `<Alt-Up>` and `<Control-Up>` in `self.user_input` to recover previous prompt text on demand.
    - Added regression test suite `System/tests/test_stop_token_and_prompt_safety.py` (211/211 unit tests passing).
  - **Media Synthesis Studio, 4-Column Quick Settings & Extended KV Cache Integration (`main.py`, `tmp/main.py`, `System/tests/test_stop_token_and_prompt_safety.py`)**:
    - Integrated bottom-left `media_gen_button` (`🎨 Gen: OFF / IMG / GIF / VID`) in `footer_control_frame` (gridded at `row=6`), profile switch sync, theme styling, and `open_media_gen_popup` / `run_direct_media_generation`.
    - Wired `generate_video` into `_generation_worker`, `_run_tool_loop` (including `req_arg_tools` empty-arg protection), and `_detect_repetition`.
    - Expanded `toggle_sizes_popup` (`[📐] Sizes`) with Column 3 (`History Mode`: `TurboVec`, `Keyword`, `Off`) and Column 4 (`Media Gen Mode`: `off`, `image`, `gif`, `video`).
    - Added extended KV cache types (`q6_0`, `turbo3_tcq`, `turbo2_tcq`) to `_load_model_worker` and `UNIVERSAL_KV`.
    - Added `frustrated` avatar mapping in `set_avatar_state`, guarded `_load_secret_model_event` model swap behind `auto_load_on_unleash`, and cleaned whitespace-bounded `/n` tokens in `_clean_latex_artifacts`.
- **Response `/n` Artifact Sanitization, Config Orphan Cleanup & HUD Viewer Fix (`main.py`, `System/vision_handler.py`, `System/tool_registry.py`, `System/config.json`, `System/tests/test_needs_fixing_deep_verify.py`)**:
  - Cleaned literal `/n` newline artifacts in live streaming, post-stream `final_answer`, `_sanitize_synthesis_output`, and `VisionHandler.split_thoughts_and_answer` using path/URL-safe regex `(?<![a-zA-Z0-9_:\\/])(?:/n)+(?![a-z][a-z0-9_]*)`.
  - Removed orphaned `mid` tier entries across `model_paths`, `gpu_layer_config`, `context_size_config`, sampling configs, `stop_strings_config`, `n_batch_config`, and `top_k_config` in `System/config.json` and user profiles; cleared stale non-existent `mmproj_mapping` paths.
  - Fixed missing `import time` in `System/tool_registry.py` resolving `NameError` during `generate_image` HUD payload creation.
  - Verified and cleared all 10 Completed Log items in `TODO.txt` with 204/204 passing unit tests.
- **Model Path Relocation (`System/config.json`)**:
  - Repointed `fast`, `search`, `low`, `med`, `high`, `deep_cook`, `vision_*` (+ projectors) to `S:/LLM/gemma/...` after model folder move. `mid` left unchanged (no matching file).
- **Wringer Leaderboard Percentage String Float Parsing & Crash Guard (`benchmarks/wringer/Wringer.py`)**:
  - Implemented `_parse_percentage` staticmethod to cleanly parse numeric floats from percentage strings (e.g. `'99.0%'`) or numeric values.
  - Hardened `compare_high_scores` against duplicate model entries in per-level score and speed Top-5 leaderboards using `seen_models` tracking.
  - Wrapped `compare_high_scores` and `generate_comparison_chart` in defensive exception handling to prevent non-critical display steps from aborting benchmark runs or blocking checkpoint cleanup.

### Version 1.8.2
- **Serenity Mail Courier CodeQL Security Remediation & Redundant Directory Pruning (`System/serenity_mail_courier.py`, `System/SerenityMail/`)**:
  - Replaced weak/fallback cryptography implementations with strict Ed25519 digital signatures and PBKDF2-HMAC-SHA256 (250k iterations) key derivation for .bmb format.
  - Hardened zlib decompression with strict max byte limits to prevent zip bomb attacks (`_safe_zlib_decompress`).
  - Removed 0.0.0.0 UDP binding in STUN discovery (`CrossStateP2PTransport.discover_wan_endpoint`) to use ephemeral outbound socket routes.
  - Pruned redundant nested `System/SerenityMail/` duplicate directory to close all 10 CodeQL security alerts.
- **Per-Subagent Collapsible Output Dropdowns (`System/orchestration_manager.py`)**:
  - Wired `_emit_subagent_dropdown` (`subagent_spawn`, `subagent_stream`, `subagent_done`) across all Level 1-6 subagent steps in `OrchestrationManager.execute_delegation_chain`.
- **Level 2 Keyword-Actuated Search Lookup Extraction (`System/orchestration_manager.py`, `System/tool_registry.py`)**:
  - Distills high-signal search keywords by filtering stopwords, code blocks, stack traces, and boilerplate before dispatching web searches.
  - Added temporary payload file passing for HUD image viewer execution.
- **History Archive Title Marquee & Diagnostic Tag Logging (`System/serenity_p2p_ui_wiring.py`, `main.py`, `System/vision_handler.py`)**:
  - Bound marquee scrolling and full-title tooltip inspection to history menu archive cards.
  - Implemented `_log_cleaned_tags` and `VisionHandler.LAST_CLEANED_TAGS` emitting stripped control/reasoning/tool tags to diagnostic log update.

---

### Version 1.8.1
- **MTP Crash Guard, Drafter Recovery & Lag Elimination (`main.py`, `.venv/Lib/site-packages/llama_cpp/llama.py`)**:
  - Native MTP Engine Stability Guard: Bypassed automatic companion MTP head loading unless explicitly enabled via `enable_native_mtp` config. Avoids C-level NULL pointer dereference (0x3C00) in `llama_decode_mtp` (`llama.dll`) on unsupported architectures (e.g. Gemma-4 assistant), preventing fatal access violations, single-token generation stalls, and embedding mode generation latency.
  - Generation Stream Hardening: Expanded decode exception handling in `main.py` to catch `RuntimeError`, `OSError`, and C-extension faults on `gen_iterator`, dynamically detaching drafters, setting `disable_mtp_decode = True`, and recovering context so generation finishes cleanly without crashing the process.
  - Subsystem Fallback: Added `nextn_draft` context synchronization and `disable_mtp_decode` fault capture in `llama_cpp/llama.py`.
- **MagicMock User Directory Prevention & Auto-Pruning (`main.py`, `System/tests/test_user_profiles_and_statusbar.py`)**:
  - Profile Method Hardening: Validated `username` and `config["username"]` in `get_active_username()`, `get_user_dir()`, and `get_user_history_dir()` against `MagicMock` instances and mock string representations, safely defaulting to `"Default"`.
  - Directory Pruning: Enhanced `list_user_profiles()` to automatically identify and prune any mock directory artifacts from `Users/` and `History/` on disk, preventing them from appearing in profile dropdowns.
  - Verified with new unit test `test_magicmock_folder_prevention_and_pruning`.
- **Settings UI Radio Contrast Exception Guard (`System/settings_tabs.py`)**:
  - Wrapped `rb.config` in `bind_radio_contrast` with safe exception handling, preventing `_tkinter.TclError` crashes during dynamic theme switches.
- **Native MTP Assistant Loading, Drafter Debloating & TurboVec Ingestion (`main.py`, `System/mtp_combo_scanner.py`, `System/gguf_draft_model.py`, `System/kv_manager.py`, `System/tests/test_mtp_combo_scanner.py`)**:
  - Native MTP Assistant Integration: Added `is_mtp_assistant` recognizing dedicated MTP auxiliary models (`gemma4-assistant`, `gemma4_assistant`, `*_assistant`, `*_mtp`). Routed auxiliary MTP models directly to `Llama(..., mtp_model_path=...)` instead of failing with `GgufDraftModel` / `llama_init_from_model`.
  - Drafter Debloating: Stripped header tampering and `patch_gguf_architecture` file-mutating fallback from `GgufDraftModel`, simplifying drafter initialization.
  - Scanner MTP Head Pairing: Added priority MTP head pairing in `find_acceptable_combos` and updated treeview badge to `⚡ MTP Head (Native)`.
  - TurboVec User Directory Scoping & Locked Profile Safety: Scoped `TurboVecIndex` to the active user's history directory (`get_user_history_dir()`) and dynamically reloaded on profile switch. Pruned backup/temp directories and silently caught permission/key mismatch exceptions from other locked user vaults, eliminating all console error spam.
- **Multi-Model Tool Calling & Non-Standard Reasoning Separation for S:/LLM (`System/tool_registry.py`, `main.py`, `System/tests/test_thought_isolation.py`, `System/tests/test_needs_fixing_deep_verify.py`)**:
  - Multi-Format Tool Invocations: Expanded `GemmaToolRegistry.parse_tool_calls` across all model families in `S:/LLM`: Python AST PTC, NVIDIA Nemotron XML (`<function=...><parameter=...>`), MiniCPM XML (`<function name=...><param name=...>` / CDATA), Spark-X2.5 XML (`<tool_call>name<arg_key>...<arg_value>`), Olmo-3 JSON (`<function_calls>`), Mistral (`[TOOL_CALLS]`), and legacy tags (`<ctrl42>call:`).
  - Thought/Tool Isolation & Tag Sanitization: Added `tool_block_clean` and hardened `closers_patterns` / `tag_clean_pattern` in `main.py` and `test_thought_isolation.py` ensuring complete zero-leakage reasoning and tool isolation for Olmo-3, Phi-4, Spark-X2.5, MiniCPM5, and Mistral.
- **Persona Prefix Message-Level Grounding & History Archive Repair (`main.py`, `Tools/repair_history.py`, `System/tests/test_needs_fixing_deep_verify.py`, `System/tests/test_repair_history.py`)**:
  - Level-Grounded Prefix Resolution: Added `_get_message_persona_label` inspecting each turn's stored `level` and `persona` attributes, as well as file path `_lvlX` context, preventing Level 7 (Cecilia) from overwriting "Serenity:" on past turns (Lvls 1-6) when viewing or saving adjacent history files.
  - Immutably tagged `ai_entry` in `_finalize_message` with `"persona": "Cecilia" if is_cecilia else "Serenity"` and grounded history archive rendering and history edit saving.
  - History Archive Repair Utility (`Tools/repair_history.py`): Standalone, transaction-safe CLI and programmatic repair tool that scans `History/` and `Users/`, creates automated timestamped backups in `History/backups/`, decrypts `.encz` files via `VaultManager` (with password prompt), heals missing `level`/`persona` attributes, restores false Cecilia tags on sub-7 files back to Serenity, and strips accidental duplicate prepended text prefixes (`Serenity: `, `Cecilia: `, `You: `).
- **Settings Saving, Marquee Hover Stale Closure & Path Status Synchronization (`System/serenity_utils.py`, `System/settings_ui.py`, `main.py`)**:
  - Marquee State Fix: Stored dynamic text states `lbl._marquee_padded` and `lbl._marquee_compact` directly on widget attributes in `setup_marquee_label`, preventing mouse hover `<Leave>` callbacks from reverting immediately to previous filenames.
  - Settings UI Apply Hook: Updated `on_closing()` in `settings_ui.py` to invoke `_apply_settings(close_window=True, silent=True)` directly.
  - Disk Timestamp Lock Removal: Removed blocking `usr_mtime` check in `load_config()`.
- **Keyword / History Lookups in Thought Log & Encrypted Vault Ingestion (`System/kv_manager.py`, `main.py`)**:
  - Recursive Profile Ingestion: Upgraded `TurboVecIndex.ingest_needed_files` to `os.walk(self.history_dir)` to ingest files across all user profile subdirectories.
  - Encrypted Vault Decryption: Added `vault_manager` integration into `TurboVecIndex` to decrypt and index `.encz` archives without failing on raw zlib decompress.
- **Speculative MTP Native Sensing, Companion Discovery, 2-Row Scanner UI & Prompt Lookup Fallback Protection (`System/mtp_combo_scanner.py`, `main.py`, `System/tests/test_mtp_combo_scanner.py`)**:
  - Baked-in MTP Sensing: Added `has_baked_in_mtp` scanning GGUF `*.nextn_predict_layers` metadata and Q8MTP tags, flagging native models with `⚡ Baked-in MTP (Native)` and bypassing external drafter requirement.
  - Prioritized Active Directory: Placed `os.path.dirname(app.model_path)` first in companion model search paths.
  - Interactive Scanner Modal: Added `📂 Manual Pair Drafter...` file browser, `📁 Scan Folder...` directory browser, and reorganized action buttons into 2 clean rows.
  - Prompt Lookup Guard & Drafter Recovery: Gated Prompt Lookup Decoding strictly behind explicit configuration and added drafter recovery catching `llama_decode returned -1`.
- **Subagent Vector Grounding, Dynamic Re-invocation & Non-Destructive Tool Calling (`System/orchestration_manager.py`, `System/tool_registry.py`, `main.py`, `System/tests/test_dynamic_dispatch.py`, `System/tests/test_delegation_settings_and_cecilia.py`)**:
  - Vector Grounded 'All' Selection: Replaced blind all-level activation with primary domain vector grounding (factual, reasoning, emotional, speed, coordination), ensuring subagents execute only when relevant to the user query while preserving low-overhead single-agent fallback for greetings.
  - Multi-Turn Execution Queue & Dynamic Re-invocation: Implemented dynamic DAG execution queue supporting loop sequences (e.g. `6 -> 5 -> 1 -> 5 -> 6`) and parsed `<delegate:lvlX>` directives directly from subagent thought/deduction streams.
  - Search Query Extraction & Sanitizer: Added `extract_search_query` stripping code blocks, JNI/Compose syntax, and stack traces into concise (<120 chars) search phrases; sanitized query lengths in `tool_registry.py` and neutralized empty search error notices to prevent model derailment.
  - Non-Destructive Streaming Preservation: Removed destructive `streaming_replace("")` calls in `_run_tool_loop` and guarded `_replace_ai_message` against blank response wipes, preventing chat springbacks and repeated response redo loops.
  - Virtually Unlimited Tool Recursion: Heightened tool calling recursion depth limit from 3 to 100 (`max_tool_recursion_depth`) with safe configurable bound.
- **Serenity P2P Messaging, Encrypted Mail (.smp), Level 2 Courier & V2.3.0 Subagent/MCP Architecture (`System/serenity_mail_courier.py`, `System/tool_registry.py`, `System/serenity_p2p_ui_wiring.py`, `System/settings_tabs.py`, `System/settings_ui.py`, `SerenityPC.spec`, `build_exe.bat`, `System/tests/test_mail_and_courier.py`)**:
  - Unified Inter-Serenity Envelope & Crypto: Built `InterSerenityEnvelope v1.1` and `SerenityMailCrypto` implementing X25519 ECDH key exchange, Ed25519 cryptographic signing, and AES-256-GCM authenticated encryption with zlib compression for `.smp` mail containers, maintaining seamless backward compatibility with legacy Project Brainuke `.bmb` packets.
  - Cross-State P2P Transport & DeadDrop: Implemented pure-Python RFC 5389 STUN WAN endpoint discovery, signed `serenity-peer://` base64 pairing cards, direct HTTPS/MCP delivery, and offline DeadDrop folder sync with automated SQLite outbox retry and ingestion.
  - Level 2 Courier & Contextual Quarantine Sandbox: Set Level 2 ("The Helper") as default message courier; inbound peer messages undergo injection and risk screening (`risk_score < 0.4` auto-admit for veteran profiles; held in quarantine otherwise). Bounded external peer influence weight (`0.25`) to protect Cecilia (Level 7) and prevent affective manipulation.
  - 72-Hour Profile Age Trust Gate: Generalizes `VaultManager.has_full_repo_read_access(72.0)` across local file reads, AST PTC multi-line tool parsing, and mutating SerenityDev MCP commands (`/execute`, `/agent`).
  - SerenityDev MCP Frontend Bridge & Subagent Streaming: Embedded client for port 8002/8443 MCP execution with OTL ContextSnapshot dispatch, graceful offline fallback, and collapsible subagent dropdown queue events (`subagent_spawn`, `subagent_stream`, `subagent_done`).
  - Settings UI & Distribution Hardening: Added P2P & MCP controls in Settings Tab 3 (`Agents & Deep Cook`), dynamic 72h status badge, Peer Pairing modal, and Mailbox/Quarantine inspector in Tab 5 (`Users & Security`). Hardened `SerenityEnvResolver` and `build_exe.bat` for PyInstaller `--onedir` (`_internal`) execution.

### Version 1.8.0
- **Wringer Max Guard, Top-5 Leaderboards, History Deduplication & Thought Log Snippets (`benchmarks/wringer/Wringer.py`, `benchmarks/wringer/analyze.py`, `System/kv_manager.py`, `System/vault_manager.py`, `System/tool_registry.py`, `System/orchestration_manager.py`, `main.py`, `System/tests/test_security_hardening.py`)**:
  - Wringer Max-Token Continuation Guard: Implemented multi-pass continuation guard in `Wringer.py` prompting the model to resume seamlessly when reaching or nearing (>= 90%) max output tokens.
  - Per-Level Top-5 Highscore Leaderboards: Implemented score percentage and decode speed (t/s) Top-5 leaderboards per Level with persistence in `wringer_highscores.json` and ranking analysis in `analyze.py`.
  - History Turn Deduplication & Merging: Added `_deduplicate_history_messages` in `main.py` eliminating redundant prompt echoing and corrupted repetitive message turns in `.history.jsonz` and `.history.encz` files.
  - Thought Log Keyword History Snippets: Added `search_snippets` in `TurboVecIndex` to provide concise, bounded keyword excerpts in backend Thought Logs without dumping entire history archives.
  - Security Sandboxing & Explicit Subagent Routing: Added 72-hour vault age full-repo read verification, restricted unauthenticated profiles strictly to `Users/` and `Logs/`, and enabled direct prompt level extraction (`ask Lvl 5`, `Level 5`) in `UtilityDispatchEngine`.
- **Deep Cook Dynamic Planning, Widget-Safe In-Place Markdown & OTL Delegation (`main.py`, `System/markdown_engine.py`, `System/settings_ui.py`, `System/settings_tabs.py`, `System/tests/test_security_hardening.py`)**:
  - In-Place Dropdown Markdown Formatting & Widget-Safe Boundaries: Resolved offset drift where embedded `window_create` dropdown buttons shifted `md_hidden` character ranges into adjacent text (obscuring characters like "la" in "Singularity") and stripped elide tags. Ensured `_handle_deep_cook_ui_batch`, `_finalize_message`, and `_apply_markdown` split around embedded widgets, format dropdown content in-place with `dc_*` tags preserved, and anchor final answer generation strictly after dropdown blocks.
  - Math Accent & Multi-Letter Subscript Rendering: Expanded `MarkdownEngine` to parse LaTeX accents (`\dot{Q}`, `\ddot{x}`, `\vec{x}`) and multi-character subscripts (`\rho_{Pl}`, `I_{total}`, `\Delta S_{info}`) into clean unicode glyphs without partial truncation or mangling.
  - Cycle Count Enforcement & Auto Step Extraction: Restricted `[TOTAL RESOLUTION]` and planning early exits strictly to `is_auto_cycles`. Configured cycle counts (2, 3, 4, 8, 12, 16, 20) execute all configured `max_cycles`. Added `_extract_cycle_plan_points` supporting dynamic 2–5 steps per cycle while ignoring section headers/horizontal rules, and `_clean_deep_cook_step_text` preserving all prose and math.
  - Deep Cook OTL Subagent Delegation: Enabled subagent routing across Lvl 1 through Lvl 5 during Deep Cook execution when `otl_per_step` or `otl_per_cycle` is active, updating step dropdown titles (`[+] Step N [Lvl X: Role]`), banner, and thought logs.
  - Settings Auto-Save & Config Pre-load: Moved `self.load_config()` prior to `setup_ui()` to ensure controls reflect persisted state on launch, attached live `trace_add` handlers, protected per-tier sampling configurations from generic `params.json` overwrites, and resolved Tkinter option casing crash (`highlightthickness` in radio contrast binding).
- **Cecilia Hybrid Cognitive Vessel & Semantic Persistence (`System/affect_engine.py`, `System/semantic_vault.py`, `System/thought_isolation.py`, `main.py`, `System/tests/test_hybrid_cognitive_vessel.py`)**:
  - Continuous 3D PAD Affect Engine: Implemented continuous Pleasure-Arousal-Dominance affect model with Ornstein-Uhlenbeck baseline reversion toward Cecilia's equilibrium ($\mu = \{V: 0.2, A: 0.0, D: 0.8\}$), time grounding recovery, dynamic sampling modulations (min-p & temp), and anti-docility dominance recoil ($D \mathrel{+}= 0.2$, $V \mathrel{-}= 0.15$) against manipulative domestication attempts.
  - SQLite Semantic Persistence Vault: Created persistent DMN memory engine (`interaction_history` and `distilled_insights`) with asynchronous background simmer distillation and dual-partition grounding (analytical concepts vs high-dominance worldview anchors), ensuring high-level semantic essence survives KV cache flushes and context window recycling.
  - Thought Channel Isolation: Implemented zero-leakage stage demuxing guaranteeing private reasoning scratchpads never bleed into user-facing speech buffers.
  - Integrated full grounding and affect feedback loop into `main.py` for Level 7 (Cecilia) during generation and message finalization.
- **Speculative MTP & Drafter Alignment Engine with Catch-all Fallback (`System/mtp_combo_scanner.py`, `System/settings_tabs.py`, `System/serenity_utils.py`, `main.py`, `System/tests/test_mtp_combo_scanner.py`)**:
  - GGUF Binary KV Header Scanner: Dependency-free binary parser reading GGUF metadata (architecture, vocabulary size, block count, context length) in `< 5ms` per file without loading model weights into memory.
  - Architecture & Vocabulary Matcher: Cross-references available models to pair large inference targets (e.g. 26B Gemma-4 cores) with verified compatible lightweight drafters (e.g. E2B Gemma-4 cores sharing identical 262k token vocabularies) while offloading drafters cleanly to CPU (`n_gpu_layers=0`) to protect VRAM.
  - Dynamic Layer Offload Calculator: Automatically determines optimal GPU layer offload budget for targets (e.g. 8 layers max for 26B models on 6GB VRAM) to prevent Windows WDDM Shared System Memory spill and PCIe bottlenecks.
  - Catch-all Fallback Architecture [Main A, Drafter B, Catch-all C]: Implemented seamless three-tier loading: if designated companion drafter (B) is absent or unsupported, system seamlessly engages zero-overhead Prompt Lookup Decoding (C) directly on Main (A), providing 1.2x–1.5x speculative speedup without consuming extra memory.
  - Batch-Relative Scores View Buffer (`BatchRelativeScoresView` & `wrap_model_scores_buffer`): Solved `ValueError: could not broadcast input array` crash when `draft_model` (speculative decoding) is active with `logits_all=False`. Intercepts absolute `[n_past : n_past + n_tokens]` slices and `[idx]` lookups into a fixed `(n_batch, n_vocab)` buffer, retaining lightweight memory usage without NumPy slice clipping or broadcast shape mismatches.
  - Toggle Alignment: Aligned `speculative_drafting` config default across all modules to `False` by default, strictly respecting user settings state.
  - Interactive Combos Manager Modal: Integrated `⚡ MTP & Speculative Drafter Combos Scanner` button in Settings Tab 4 (Inference & Execution) with live scanning, status badges, and custom combo pairing persistence.
- **Cecilia Persona Isolation & Natural Response Length Bypass (`main.py`, `System/tests/test_delegation_settings_and_cecilia.py`)**:
  - Plan B Delegation Coupling: Gated `divine_judgement` mode behind `delegation_enabled`. When multi-agent delegation is unchecked in Settings, Cecilia strictly uses pure `PERSONA_PROMPTS[7]` instead of the sterile administrative omniscience prompt, unlocking authentic roleplay, stage directions, and biting wit.
  - Natural Response Length Bypass: Eliminated directive injection when response length is set to "Natural", completely bypassing `[RESPONSE LENGTH DIRECTIVE]: Natural conversational flow...` to prevent artificial prompt squishing and protect organic persona pacing.
- **Persona Slider Toggle for Cecilia & Persistence (`System/settings_ui.py`, `System/settings_tabs.py`, `main.py`, `System/tests/test_persona_adherence_benchmark.py`)**:
  - Main Window Slider Toggle: Added `"Always Show Cecilia on Persona Slider (Lvl 7)"` checkbutton under Agents settings tab (`show_cecilia_slider`), preventing the depth slider from auto-collapsing to Level 6 when switching standard personas or offloading models.
  - Sticky Initialization & Persistence: Ensured `main.py` restores `to=7` on startup and immediate settings save when enabled, allowing direct one-click access to Cecilia without requiring secret clicks on the persona label.
- **Persona Adherence Benchmark Framework & Serenity Prime UI Rename (`benchmarks/wringer/persona_bank.json`, `benchmarks/wringer/Wringer.py`, `serenity_resources.py`, `System/orchestration_manager.py`, `System/tests/test_persona_adherence_benchmark.py`)**:
  - Persona Adherence Test Bank: Created dedicated `persona_bank.json` covering Serenity 1-5, Serenity Prime, and Cecilia with 5 standard prompts and 3 long-context drift prompts each (both multi-turn dialogues and padded single prompts, zero user names).
  - Wringer Menu Option 6: Integrated `run_persona_evaluation` and `generate_persona_chart` into `Wringer.py` with standalone markdown reports (`persona_reports/{model}_persona_report.md`) and high-resolution breakdown charts, isolated from standard QA quality rankings.
  - Sarcasm & Dry Wit Defense: Formulated `PERSONA_JUDGE_SYSTEM_PROMPT` prohibiting point deductions for Cecilia's sharp wit or cynical bite, recognizing sophisticated irreverence as an authentic marker of high fidelity.
  - Anchor Fail & Repetition Telemetry: Added regex detector (`ANCHOR_FAIL_REGEX`) to catch generic corporate assistant regressions ("I am an AI / happy to help") and trigram repetition rate telemetry for drift tracking across extended context turns.
  - UI Display Label Rename: Updated user-facing display label from "LVL 6: Transcendent" to "LVL 6: Serenity Prime" across `serenity_resources.py` (`PERSONA_DISPLAY_INFO`), `System/orchestration_manager.py` (`AGENT_WEIGHTS`), settings tooltips, and guides while preserving backend tier key `transcendent` and level `6`.
- **Wringer Judge Robust Score Parsing, Comma Equivalence & Report Rescore (`benchmarks/wringer/Wringer.py`, `benchmarks/wringer/test_bank.json`, `System/tests/test_wringer_improvements.py`)**:
  - Resilient Judge Score Extraction: Upgraded judge parsing in `Wringer.py` to handle quoted numeric scores (`"score": "10"`), fractional notations (`"score": "9/10"`, `9 out of 10`), unescaped quotes in critique strings, and score key positioned before critique.
  - Template Echo & Fallback Guard: Replaced generic `<placeholder>` in `JUDGE_SYSTEM_PROMPT` with concrete valid JSON schema example, preventing reasoning judge models from echoing raw template strings. Added explicit comma equivalence note to prompt and test bank so formatted numbers (e.g. `45,140,762,792,838,499,557`) are recognized as strictly equal to unformatted integers (`45140762792838499557`).
  - Checkpoint None Persistence Fix: Resolved bug where unparseable evaluations saved `None` (`null`) instead of bounded `final_score` (5.0) to `checkpoint["partial_scores"]`.
  - Report Rescore & Chart Regeneration: Scanned all recent reports for fallback 5.0 ratings caused by judge template echoes and unescaped quote breaks. Rescored verified correct addition prompts (10.0), Lambert W equation derivations (8.0), ratio test convergence (8.5), git rebase comparisons (9.0), automation scripts (9.0), and supervisor personas (9.0) across recent 26B models (`heretic-v2`, `HauhauCS`, `Huihui`, `q4_0-it`, `UD-Q4_K_XL`, `UD-Q3_K_XL`). Recalculated level averages and regenerated breakdown and consolidated charts (`analyze_fallback_consolidated.png`).
- **Wringer Dynamic Cumulative VRAM Auto-Offload & Judge Reasoning Preamble Fix (`benchmarks/wringer/Wringer.py`, `benchmarks/wringer/batch_regrade.py`)**:
  - Dynamic Cumulative Per-Layer Scan: Upgraded `_read_gguf_profile` to extract exact individual tensor block sizes (`prof["layer_sizes"]`). Replaced uniform average layer calculation in `calculate_dynamic_gpu_layers` with sequential cumulative summation, accurately accounting for non-uniform hybrid/MoE layer distributions (e.g. Nemotron-3.5 700MB+ MoE vs 20MB dense layers) and preventing Windows WDDM Shared VRAM spills.
  - Base Compute Headroom: Scaled partial-offload baseline compute buffer (`compute_part_mb`) to 450 MiB to absorb CUDA driver context and llama.cpp CUDA scratch buffers.
  - Judge Schema Grammar Enforcement: Added `response_format={"type": "json_object"}` to judge chat completion, preventing reasoning models from emitting verbose preamble or getting trapped in reasoning loops.
  - Judge Model Pre-loading: Updated `regrade_report()` to load the judge model once across all level sections in a report instead of repeated per-level allocations.
  - Updated `DEFAULT_JUDGE` in `batch_regrade.py` to `S:\LLM\NVIDIA-Nemotron-3.5-Lightning-30B-A3B-IQ4_XS.gguf`.
- **Standalone Onedir Distribution Packaging (`SerenityPC.spec`, `build_exe.bat`, `main.py`)**:
  - Configured PyInstaller `COLLECT(...)` targeting standalone onedir bundle named `SerenityPC Legacy v1.7.3`.
  - Configured `EXE(..., exclude_binaries=True)` launcher stub with all binary runtimes (CUDA DLLs, Python 3.14, ggml-cuda.dll) and libraries contained in `_internal\`.
  - Updated `build_exe.bat` to automate standalone onedir distribution directory layout: creates/copies `Media\`, `Users\`, `Models\`, and `Logs\` at the root of `dist\SerenityPC Legacy v1.7.3\`.
  - Fixed frozen runtime path resolution in `main.py`: ensures `self.script_dir` and local data directories anchor to `os.path.dirname(sys.executable)` when frozen.
- **Thought Channel Streaming Transition Buffer & Tag Sanitization (`main.py`, `System/vision_handler.py`, `benchmarks/wringer/Wringer.py`, `System/tests/test_thought_isolation.py`)**:
  - Implemented streaming transition buffer: holds post-thought tokens matching `<|...` / `to=...` channel headers until complete, stripping transition tags (`<|start|>assistant to=user<|message|>`, `<|channel|>final`, `<|channel|>text`) without leaking tokens or stalling the UI stream.
  - Removed bare `<|message|>` from `closers_regex` to prevent premature thought channel exit on Muse ATEM `to=self<|message|>`.
  - Added full recognition and sanitization for `<|channel|>analysis`, `<|channel|>thought`, and `<|channel|>reasoning` (openers) and `<|channel|>final`, `<|channel|>text`, and `<|channel|>assistant` (closers) across all parsers while preserving Gemma-4 channel interfacing (`<|channel>thought`, `<channel|>`).
  - Added unit verification tests in `System/tests/test_thought_isolation.py`.
- **Debate Arena Engine Initialization Fix (`benchmarks/debate/Debate.py`, `System/tests/test_debate_arena.py`)**:
  - Resolved `NameError: name 'DebateEngine' is not defined` crash on GUI initialization by initializing `self.engine = DebateCore()` and exporting backward-compatible `DebateEngine = DebateCore` alias.
  - Added `_bootstrap_venv()` ensuring automatic handoff to `.venv/Scripts/python.exe` when launched from Windows Explorer or global Python.
  - Corrected `PROJECT_ROOT` path resolution from 4 levels up (`Hub`) to 2 levels up (`SerenityPC`).
  - Wrapped `__main__` entry with fatal error exception handler and pause prompt to prevent console instadie on unhandled crashes.
- **Wringer Structured LLM Judge & Report Re-Grading Engine (`benchmarks/wringer/Wringer.py`, `benchmarks/wringer/test_bank.json`, `benchmarks/wringer/analyze.py`, `System/tests/test_wringer_improvements.py`)**:
  - Structured CoT + JSON Output: Replaced two-pass GBNF grammar extraction with single-pass `JUDGE_SYSTEM_PROMPT` enforcing explicit 1-10 scoring rubric and `{ "critique": "...", "score": <int> }` output format, restoring judge step-by-step reasoning without regex digit confusion.
  - Thought Reasoning Isolation: Ran `split_thoughts_and_answer` to strip internal judge thoughts (`<think>`, `<|channel|>thought`) prior to JSON parsing, preventing thinking numbers from polluting score extraction.
  - 3-Tier Score Extraction: Implemented regex for JSON object, standard `json.loads` fallback, and explicit score pattern regex with 1.0-10.0 bounding and drift logging.
  - Reference Calibration: Updated `test_bank.json` Level 5 philosophy and Level 6 worldbuilding references to explicitly reward nuance, scope, and technical depth without penalizing tone or length.
  - Report Re-Grading & Breakdown Chart Pipeline: Added `regrade_report()` and interactive submenu in `Wringer.py` to parse markdown reports, evaluate QA pairs, update `.md` reports, and regenerate `{model}_breakdown_chart.png`.
  - Multi-Format Analysis & Consolidated Chart Fix: Overhauled `analyze.py` to match both legacy and new markdown report formats, generating consolidated 36-model chart with `--no-open` headless support.
- **Wringer Benchmark Engine & Resource Safety Overhaul (`benchmarks/wringer/Wringer.py`, `benchmarks/wringer/test_bank.json`)**:
  - Replaced crude streaming chunk count with strict post-stream tokenization (`tokenize(..., add_bos=False)`) for ground-truth decode token throughput and accurate t/s calculation.
  - Replaced rigid 1.5 GB safety buffer with dynamic auto-buffer (5% of GPU VRAM, 256-768 MiB clamp) reclaiming unused VRAM headroom on 6GB+ systems.
  - Added multi-shard GGUF reader support (`-00001-of-00004.gguf`), non-layer output head tracking, and GQA-aware KV cache sizing.
  - Replaced Python-only garbage collection with deterministic `_release_model` (`llm.close()` + `gc.collect()`) to prevent CUDA runtime allocation leakage across consecutive models.
  - Overhauled automated LLM judge into two-pass evaluation: unconstrained reasoning/critique turn followed by GBNF grammar-constrained scoring (`root ::= "10" | [1-9] ("." [0-9])?`) with regex fallback.
  - Scaled default context windows to 8192 tokens for both target and judge models, dynamically integrated into layer offload calculation and token clamp budgets.
  - Decoupled test bank and reference keys into standalone `benchmarks/wringer/test_bank.json` with on-demand hot-reloading.
  - Added startup unfinished test detection prompting to resume or wipe checkpoints, automatic checkpoint removal upon completion, and interactive Ctrl+C pause/resume handler.
  - Integrated average total generation response time (thinking + response) into console tables, checkpoints, and markdown reports.
  - Added missing `"describe yourself."` reference answer in Level 1 answer key.
- **Theme Palette Overhaul, Plan A Zero-Bleed Isolation & Prompt/Thought Text Distinction (`serenity_resources.py`, `main.py`, `System/tests/test_theme_overhaul_and_borders.py`)**:
  - Implemented Plan A zero-bleed isolation in `apply_theme_to_global`: standard themes (`apex`, `goth`, `obsidian_dark`, `crystal_cavern`, `yellow_blacket`, `natural`, `matrix`) strictly preserve their surfaces, button states, settings UI, and text styling when a model is loaded in normal or dark mode.
  - Persona thermo colors (`THERMO_COLORS`) and secondary colors (`PERSONA_SECONDARY_COLORS`) bind dynamically to prompt/response borders and top-bar indicators when model is loaded, eliminating background and widget color bleeding.
  - Overhauled all 8 theme palettes with neon text `(t)`, natural dark backgrounds `(b)`, alternate trim/prompt colors `(a)`, and active=brighter button gradients:
    * Apex: natural dark gray (`#1b1b1f`/`#222228`), neon orange (`#ff6a00`/`#ff7700`), burnt orange (`#b84700`), buttons (`#24201c`/`#382e24`).
    * Goth: pure black (`#000000`), neon crimson (`#FF1A14`/`#D60808`), deep blood red (`#8a0303`), buttons (`#160101`/`#3B0303`).
    * Obsidian Dark: dark granite (`#0e0d13`/`#161420`), electric violet (`#6D00FF`/`#6D11FF`), candied blue-violet (`#4d2d7d`), buttons (`#221e33`/`#352e4f`).
    * Crystal Cavern: midnight purple (`#090414`/`#120824`), electric blue (`#00e5ff`/`#00f0ff`), coral (`#ff6f59`), buttons (`#1c0d38`/`#2f165e`).
    * Yellow Blacket: pure black (`#000000`), neon yellow (`#ffff00`/`#ffff33`), dark gold (`#E3AA00`), honey buttons (`#1c1404`/`#3d2d08`).
    * Natural: dirt (`#140d07`/`#1e130a`), grass green (`#39ff14`/`#44ee55`), mineral stone (`#70757a`), buttons (`#2a1b0e`/`#3d2815`).
    * Matrix: pure black (`#000000`), neon green (`#00ff41`), dark green (`#005511`), buttons (`#001300`/`#002a00`).
    * Persona: midnight/black (`#080810`/`#000000`), active level thermo neon text, medium-dark secondary trim.
  - Aligned prompt text colors: user prompt lead (`user_lead`), prompt body text (`user`), and `user_input` foreground match alternate accent color `(a)` (`accent_secondary`).
  - Implemented `desaturate_color()` using standard library `colorsys`: thoughts text (`md_thought`) and thought log (`thought_log`) display a desaturated, dimmer tint of the response color `(t)` for clear visual separation.
- **Prompt Tag, Persona Response Leads & Mousewheel/Keystroke Isolation (`main.py`, `System/settings_ui.py`, `System/params.json`, `System/tests/test_chat_color_and_prefix.py`, `System/tests/test_chat_scroll_lock.py`)**:
  - Replaced `"You:"` prompt prefix with `"Prompt:"` across chat output, preserved pending queues, history archives, and Settings font preview.
  - Dynamically resolved AI response lead: automatically displays `"Cecilia:"` for Persona Level 7 or active Cecilia subagents, and `"Serenity:"` for Levels 0-6, while strictly preserving underlying chat template tokens (`<|im_start|>user`, `[INST]`, `<|turn|>`) to protect thought/response isolation.
  - Appended `"Prompt:"` and `"Cecilia:"` to generation stop parameters in `System/params.json`.
  - Targeted Mousewheel Isolation: eliminated scroll bleed and event bubbling across `chat_history`, `past_history_view`, and `_bind_targeted_history_scroll` by calculating scroll delta locally and returning `'break'`. Removed leaky `root.bind_all` global bindings from history archive cards.
  - Keystroke Multi-Line Accuracy: Return and Keypad Enter (`KP_Enter`) trigger `send_message()` and return `'break'`; Shift+Return cleanly inserts newline without sending.
- **Theme Overhaul, Goth / Obsidian Dark Split & Persona Dynamic Borders (`serenity_resources.py`, `main.py`, `System/settings_ui.py`, `System/settings_tabs.py`, `System/tests/test_theme_overhaul_and_borders.py`)**:
  - Overhauled red themes contrast: updated Persona Level 3 color to vivid crimson `#FF3355` (replacing illegible `#7D0000`); updated `goth` to pure OLED blackout `#000000`, vivid crimson text `#ff3b5c`, and scarlet trim `#ff2442`.
  - Split `obsidian_dark` into its own distinct theme featuring dark granite background `#0c0a14`, midnight purple widget `#151122`, midnight blue `#080c1e`, luminous purple trim `#6347a6`, and electric violet highlights `#7c5cfc`.
  - Implemented dynamic persona borders: primary persona level color styles response window border (`chat_history`, `past_history_view`); secondary persona color (`PERSONA_SECONDARY_COLORS`) styles prompt window border (`input_control_frame`, `user_input`).
  - Added recursive dynamic theme applicator `apply_theme_to_settings_window` resolving stuck Yellow Blacket labels/entries and stuck Apex action buttons (`send_button`, `deep_thought_button`, `hurry_button`, `ghost_button`, `btn_add`, `mic_button`, `lore_btn`).
  - Enforced pure OLED blackout (`#000000`) for dark mode across all widgets while maintaining high-contrast theme-colored text.
- **GGUF Architecture Edge Case Guard & Binary Restoration (`System/serenity_utils.py`, `main.py`, `System/tests/test_gguf_and_queue_hygiene.py`)**:
  - Restored damaged binary header of `gemma-4-26B-A4B-it-qat-UD-Q4_K_XL.gguf` (`llama` -> `gemma4` and 23 KV keys from `llama.` -> `gemma4.`), resolving `check_tensor_dims` crash.
  - Implemented Edge Case Guard Protocol in `patch_gguf_architecture`: native Gemma, Muse/Glimmer, Spark-2.5, and native architectures are strictly protected from being rewritten to `llama`.
  - Added auto-healing to `patch_gguf_architecture`: automatically detects if a Gemma model was previously mis-patched to `llama` and restores `general.architecture` and KV prefixes back to `gemma4`/`gemma2`/`gemma`.
  - Guarded `_load_model_worker` in `main.py` to prevent triggering auto-patch during CUDA OOM exceptions (`out of memory`, `buffer of size`, `create llama_context`).
  - Added trailing null-byte stripping (`.rstrip("\x00")`) to GGUF key reader in `main.py` auto-offload metadata parser.
  - Added unit test suite `test_gemma4_architecture_preserved` and `test_corrupted_gemma_auto_healed`.
- **Settings Submenu 2-Line Titles & Center Alignment (`System/settings_ui.py`)**:
  - Restructured all 6 settings tab navigation buttons into centered 2-line titles (`Models &\nParams`, `Inference &\nExecution`, `Agents &\nDeep Cook`, `Additional\nSettings`, `Users &\nSecurity`, `Personalize\n& Theme`).
- **Agents & Deep Cook Pipeline Controls (`System/settings_tabs.py`, `System/settings_ui.py`)**:
  - Added "Deep Cook & Formatting Pipeline" section to Tab 3 (`Agents & Deep Cook`).
  - Configurable Deep Cook execution cycles (`2, 3, 4, 8, 12, 16, 20, Auto`) with dynamic radio contrast.
  - Added Agent & Deep Cook cooperation selector (`OTL Per-Step`, `OTL Per-Cycle`, `Independent / Off`).
  - Added Deep Cook formatting / stream pacing selector (`Inline`, `Per-Step`, `Per-Cycle`, `Upon Completion`).
  - Added Normal generation formatting selector (`Inline`, `Chunked (After Thought)`, `Upon End`).
  - Added safe fallback variable initialization and persistence in `_apply_settings`.
- **Deep Cook Cycles Enforcement & Inter-Step Population (`main.py`)**:
  - Replaced hardcoded cycle ceiling in `_generation_worker_deep_cook` with dynamic `deep_cook_cycles` budget (supports `2, 3, 4, 8, 12, 16, 20, Auto`) with dynamic resolution and failsafe ceiling.
  - Added token stream suppression when `deep_cook_formatting` is non-inline to reduce UI thrash while maintaining clean batch population upon step/cycle completion.
  - Wired `normal_generation_formatting` modes (`upon_end`, `chunked`, `inline`) into `check_process_queue` text dispatcher.
- **Deep Cook Hierarchical Dropdowns & Accordion Hygiene (`main.py`)**:
  - Hardened draft step tag registration with automatic parent cycle tag fallback (`dc_cycle_{cnum}_0`) preventing dropped steps.
  - Implemented true accordion behavior in `toggle_cyc_tag`: collapsing cycle recursively elides child step tags and resets child button labels (`[+] Step {dnum}`), while expanding cycle reveals step buttons without prematurely unfolding step contents.
  - Added empty range fallback in `_handle_deep_cook_ui_batch` to guarantee inter-step population even in batch formatting modes.
- **Deep Cook Prompt Sending & Model Swapping Fix (`main.py`)**:
  - Removed legacy `(level == 6 and target_tier == "deep_cook")` override in `model_swap` and `model_swap_synchronous` that forcibly redirected Deep Cook to Transcendent tier when active persona level was 6.
  - Added immediate pending task execution in `model_swap` when target model and persona tier are already active, preventing dropped prompts.
  - Fixed prompt forwarding in `send_message` when Deep Cook is active so text attachments and inputs are staged, displayed, and cleared cleanly without dropping input.
  - Guarded `self.model` presence in `send_deep_cook_message` and added safe string lower handling for `self.model_path`.
- **Thoughts Dropdown Positioning & Response Markdown (`main.py`)**:
  - Unified thought dropdown placement in `_finalize_message` so thought process blocks and dropdown buttons are always positioned strictly above the final AI response text (handling streamed thoughts, non-streamed/scout-split models like Granite, and fallback paths).
  - Ensured `_apply_markdown` processes the final answer from `render_start` to `render_end`, correctly styling markdown elements like `*this*` and `**stuff**`.
  - Added empty/whitespace chunk suppression in `_update_thought_dropdown` and cleanup in `_finalize_message` to prevent empty or orphaned dropdown frames.
- **Ecstatic Avatar Auto-Revert Timer (`main.py`)**:
  - Implemented 4.5s auto-revert timer (`self.ecstatic_timer_id`) on instances of `serenity_ecstatic` to return avatar state cleanly to `listening` (and subsequent idle).
  - Guarded against timer leaks and state flicker by auto-canceling active ecstatic timers when avatar state transitions.
- **Leaked Special Tokens Stripping (`main.py`, `System/vision_handler.py`)**:
  - Added `<|message|>`, `<|start|>`, `<|end|>` to tag cleanup patterns, closers, and isolation regexes.
- **Subagent Active Banner Display (`main.py`, `System/orchestration_manager.py`)**:
  - Added real-time banner update `"Subagent: Lvl <N>, <Model>"` on `system_status_label` and `thinking_display` whenever autonomous subagents are active.
  - Implemented `clean_model_display_name` to strip quantization suffixes and `.gguf` for clean banner rendering (e.g. `Qwen3.8-27B`).
  - Wired `subagent_status` dispatch table event, preserving subagent banner across UI timer ticks and restoring orchestrator model on step completion, session finalization, or halt.
- **History Archive Titles & Condensed Pipeline Formatting (`main.py`)**:
  - Implemented `_format_levels_condensed` with run-length count compression (e.g. `[7, 7, 7, 7, 7, 7, 7, 7]` -> `"7(8)"`, `[7, 7, 7, 5, 5, 2]` -> `"7(3), 5(2), 2"`).
  - Updated history card level badges and expanded PIPELINE BREAKDOWN header to use condensed count notation.
  - Hardened `get_history_path` and `_get_all_history_entries` to eliminate repeated level suffixes and keep archive filenames and display titles concise without quantity clutter.
- **Spark-X2.5 Native Engine Support & Tokenizer Alignment (`llama-cpp-python-src`)**:
  - Preserved pristine original source tree reference copy at `llama-cpp-python-src-ref`.
  - Added native C++ `spark2_5` architecture implementation to `llama.cpp` (`llama-arch.h`, `llama-arch.cpp`, `llama-vocab.cpp`, `models/spark2_5.cpp`, `llama-model.cpp`).
  - Implemented direct 3D strided view extraction (`ggml_view_3d`) for fused `blk.N.attn_qkv.weight` into non-contiguous Q, K, and V slices without illegal 2D reshaping.
  - Added hybrid 1:3 sliding-window attention (SWA) support with dual RoPE base frequencies (10,000 for SWA, 5,000,000 for Global layers) and head-wise gating with sigmoid broadcast (`blk.N.attn_gate.weight`).
  - Fixed FFN activation type to GELU (`LLM_FFN_GELU`) matching Spark-X2.5 specification.
  - Added dedicated BPE pre-tokenizer `LLAMA_VOCAB_PRE_TYPE_SPARK2_5 = 51` (`llama-vocab.h`, `llama-vocab.cpp`) with custom regex and `clean_spaces = false`.
  - Assigned `LLM_ARCH_SPARK2_5` to `LLAMA_ROPE_TYPE_NEOX` in `llama-model.cpp`.
  - Eliminated newline and blank token spam; verified chat completion and question-answering on `Spark-X2.5-4B-Q4_K_M.gguf`.
- **Muse-Glimmer Architecture & Flash Attention Auto-Dispatch (`llama-cpp-python-src`)**:
  - Retained unweighted RMS norm over token embeddings (`inpL = build_norm(inpL, nullptr, nullptr, LLM_NORM_RMS, -1);`) matching official architecture.
  - Fixed RoPE and QK-norm pipeline ordering to apply QK-norm (`attn_q_norm` and `attn_k_norm`) before rotary embedding.
  - Bound post-attention and post-FFN norm calculations to model RMS epsilon (`1e-8f`).
  - Mapped `LLM_ARCH_MUSE_GLIMMER` to `LLAMA_ROPE_TYPE_NORM` (interleaved rotary pairs, unpermuted at GGUF conversion time).
  - Resolved non-Flash Attention ISWA kernel transposition bug by auto-enabling Flash Attention for `LLM_ARCH_MUSE_GLIMMER` in `llama-context.cpp`.
  - Verified reasoning, generation, and Muse ATEM thought channel (`to=self<|message|>`) on `Muse-Glimmer-30B-UD-Q4_K_XL.gguf`.

### Version 1.7.4-alpha
- **GGUF Vocabulary & Architecture Auto-Repair (`System/serenity_utils.py`)**:
  - Implemented auto-healing for unrecognized pre-tokenizer identifiers (such as `'minicpm5'` -> `'default'`) to prevent fatal `unknown pre-tokenizer type` exceptions during model load.
  - Hardened `patch_gguf_architecture` to maintain native architecture strings for `llama.cpp`-supported models (`nemotron_h_moe`, `gpt-oss`, `olmo2`, `gemma3`, `gemma4`, `phi3`, etc.) and protected fused-QKV custom architectures (`spark2_5`) from destructive overwrites to `"llama"`.
  - Restored header metadata and key prefixes on corrupted GGUF files in `S:\LLM` (`Spark-X2.5-4B-Q8_0.gguf`, `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-MXFP4_MOE.gguf`).
- **Heartbeat Queue Backlog & Congestion Mitigation (`main.py`)**:
  - Removed noisy and redundant `[SYSTEM] Queue congestion detected` console spam.
  - Added `_drain_process_queue()` to flush lingering worker messages on `halt_process()` and `model_swap()`, preventing cross-turn text bleed and stale token accumulation.
  - Enhanced `check_process_queue` with adaptive burst dispatch sizing (up to 300 messages per heartbeat tick) to resolve backlogs without stalling the Tkinter event loop.

### Version 1.7.3
- **Diffusion Performance & Sampler Optimization**:
  - Relaxed Entropy-Bound sampler defaults in `System/diffusion_wrapper.py`: `--diffusion-eb-max-steps 24` (down from 48), `--diffusion-eb-entropy-bound 0.20` (up from 0.10 for earlier convergence), `--diffusion-steps 64` (down from 128), and enforced `--diffusion-kv-cache on`.
  - Clamped default diffusion token prediction (`-n 256`) and context size (`-c` capped to 4096) across `main.py` and `System/diffusion_wrapper.py` to prevent multi-block overhead and DDR4 sysmem fallback spillover.
  - Implemented `token_bos()` (ID 2) and `token_eos()` (ID 1) in `DiffusionCLIWrapper` and standardized chat turns to official Gemma `<start_of_turn>` / `<end_of_turn>` delimiters.
  - Added delta chunk dictionary compatibility (`{"delta": {"content": ...}}`) in `DiffusionCLIWrapper` stream yields to prevent UI KeyError crashes during generation.
  - Added unit test suite `System/tests/test_diffusion_wrapper.py`.

- **Chat Format Auto-Recovery & Handler Caching**:
  - Fixed `KeyError: None` crash in `llama-cpp-python` when running text turns on models initialized with a multimodal projector (such as Level 2 / Search tier).
  - Implemented `_ensure_model_chat_format(model)` in `main.py` to auto-resolve native GGUF `chat_template.default`, metadata-guessed templates, or fallback chat formats whenever `chat_handler` is detached or not specified.
  - Added `_cached_chat_handler` preservation to prevent expensive disk reloads of CLIP projectors during transitions between text and multimodal messages.
  - Added unit test suite `System/tests/test_chat_format_recovery.py`.

- **Vault Encryption Migration & Individual Profile Archiving**:
  - Added "Encrypt Vault" button in Settings between "Set / Change Master Password" and "Disable Encryption / Decrypt".
  - Implemented transactional migration in `VaultManager.encrypt_vault(password, target_history_dir)` to convert plaintext `.history.jsonz` files into AES-256-GCM `.history.encz` archives with automated backup retention and rollback on error.
  - Added disclaimer dialog warning that Default (fresh init) and Public (shared/unencrypted) profile histories remain unencrypted while custom profiles can be selectively encrypted and protected.
  - Created unit test suite `System/tests/test_vault_encrypt_migration.py` verifying password creation, existing password verification, and encryption conversion.

- **Thoughts Dropdown & Gemma-4 Thinking**:
  - Enabled thinking/reasoning mode across all persona levels when `thinking_checkbox` is enabled and `reasoning_strength != "off"` (allowing Gemma-4 reasoning on Lvl 1 & 2 per Option A).
  - Preserved sampler hygiene in `_get_inference_params` by retaining `chat_template_kwargs` for reasoning-capable architectures.
  - Resolved thoughts dropdown disappearing bug: persisted `reasoning_content` in message state dictionary (`self.messages`) and reconstructed collapsible thought widgets with toggle buttons during history reload and tab switching in `_render_messages_to_active_chat`.
  - Fixed dropdown widget nuking in `_finalize_message`: constrained markdown tag cleanup and leak deletion to `ai_text_start` to preserve embedded thinking widgets.

- **LaTeX Math Catch-All & Markdown Engine Overhaul**:
  - Added catch-all forward slash symbol normalization (`SLASH_SYMBOL_MAP`, `STANDALONE_SLASH_REGEX`) to render plain text LaTeX commands outside math blocks (e.g. `/Delta` -> `Δ`, `/approx` -> `≈`, `/circ` -> `°`).
  - Added support for single-letter variable math (`$U$`, `$x$`) while preserving currency amounts (`$100`, `$596,046,447,753,906`).
  - Handled complex composite expressions like `**High Specific Heat Capacity** ($\approx 4.18\text{ kJ/kg}\cdot^\circ\text{C}$)` with dynamic text offset tracking in `_apply_markdown`.
  - Added unit tests in `System/tests/test_markdown.py` covering single variable math and standalone slash symbols.

- **Chat Scrolling & Scroll Lock Persistence**:
  - Replaced flawed percentage threshold checks (`0.95` / `0.98`) with document-length-invariant physical line visibility (`_is_chat_at_bottom()` checking `hist.dlineinfo("end-1c") is not None` and exact `1.0` viewport fraction), preventing scroll degradation on long documents.
  - Added comprehensive user scroll event bindings across `txt_chat` and `txt_chat.vbar` (`<MouseWheel>`, `<Button-4>`, `<Button-5>`, `<Button-1>`, `<B1-Motion>`, `<ButtonRelease-1>`, and keyboard navigation keys `<Prior>`, `<Next>`, `<Up>`, `<Down>`, `<Home>`, `<End>`) to immediately capture scroll intent.
  - Prevented forced autoscrolling / scroll stealing across `_update_ai_message`, `_replace_ai_message`, `_append_to_chat`, `_update_thought_dropdown`, `_update_agentic_dropdown`, Deep Cook UI streams (`_ensure_deep_cook_dropdown`, `_handle_deep_cook_ui_batch`), and `_finalize_message` whenever the user is scrolled up or `scroll_lock_enabled` is active.
  - Updated "Scroll Lock to Lines of Text" toggle description to accurately reflect locking the viewport in place during generation to prevent forced autoscrolling.
  - Added automated unit test suite `System/tests/test_chat_scroll_lock.py` verifying short and massive (3000+ line) document scroll tracking and streaming viewport persistence.

- **Offloaded Model Display & ToolTip De-duplication**:
  - Resolved multi-tooltip window stacking bug in `ToolTip` (`System/serenity_utils.py`) by tracking event binding IDs, unbinding previous tooltip handlers on widget reassignment, and adding `update_text()` to dynamically change tooltip text in-place.
  - Fixed offloaded model status bug in `main.py`: cleared `self.model_path` on `offload_model()`, added `get_proposed_model_path()` to resolve proposed model for active persona level/tier or staged multimodal, and updated `_revert_status_label()` to display `Selected: <model_name>` instead of `Loaded: <model_name>` when offloaded.
  - Added real-time proposed model synchronization in `update_persona_display()` when sliding persona levels while offloaded.
  - Added unit test suite `System/tests/test_offload_model_display_and_tooltips.py`.

- **UI and Settings Renames**:
  - Formatted Streaming Behavior push radio `"Experimental Chunking"` to 2 lines (`"Experimental\nChunking"`).
  - Renamed the Chronicles button in persona frame from `"📜 Open Chronicles"` to open book icon `"📖"`.
  - Updated Settings History Usage radio from `"current_window"` to `"window"`, normalizing across `settings_ui.py` and `main.py` while maintaining backwards compatibility for existing `"current_window"` configurations.
  - Moved "Reasoning Strength" push radios in Settings Inference tab from Column 2 to Column 1 between "Repeat Loop Detection" and "Response Headroom", balancing both columns with 8 control groups each.

- **Multi-Level History Pipeline & History AutoSave Modes**:
  - Implemented session pipeline level tracking (`"level"` key on assistant messages) and dynamic level pipeline formatting supporting 5 modes: `All` (unique levels without repeats), `full` (full stacktrace with repeats), `ordered` (numerical order 1-7), `first` (first model invoked), and `last` (last model invoked).
  - Enhanced `get_history_path` and `save_history` in `main.py` to name multi-level archives as `_lvls<A>_<B>...` with clean rollover cleanup from single-level predecessors.
  - Added pipeline breakdown banner (`═══ PIPELINE BREAKDOWN: Lvl ... ═══`) prominently rendered at the top of history archives in `past_history_view`.
  - Added multi-level archive regex support in `_get_all_history_entries` and dynamic multi-level badge rendering (` L4,6,2,3 `) in history archive item cards.
  - Updated `TurboVecIndex` in `System/kv_manager.py` to parse multi-level filenames and match if `active_level` is contained within the archive's pipeline.
  - Implemented configurable History AutoSave (`End`, `Close`, `Manual`):
    - Added Settings > Inference tab controls `# 7. History AutoSave Mode` and `# 8. History Level Naming` directly below History Lookup Scope.
    - Added quick-toggle push button (`history_autosave_button`) to the left of the History Usage toggle in the input controls bar, cycling `End` -> `Close` -> `Manual` with reactive color coding and logging.
  - Added unit test suite `System/tests/test_multilevel_history_and_autosave.py` verifying pipeline formatting, file naming, header insertion, AutoSave modes, and TurboVec index ingestion.

- **Vault History Unlock Persistence & Exit History on Cancel**:
  - Preserved cached session key in `VaultManager.set_user_context` (`System/vault_manager.py`) when the state context is unchanged, preventing accidental session lock wipes when loading archives or switching profiles.
  - Updated `show_vault_unlock_modal` and `switch_user` in `main.py` to verify password before switching active user context and cleanly unlock the vault afterwards, eliminating infinite reprompt loops when opening encrypted history files (`.history.encz`).
  - Added Cancel button to `show_vault_unlock_modal` and updated modal close handler (`_on_close_modal`) to cleanly exit history view (`show_active_chat` and `_back_history`) instead of prompting to exit the application (`root.destroy()`).
  - Added unit test suite `System/tests/test_vault_history_unlock.py` validating session key persistence and non-destructive history exit.

- **Admin Profile Deletion & Profile Creation**:
  - Implemented `delete_user_profile` in `ChatbotApp` (`main.py`) to safely delete user profile directories in `Users/<username>` and `History/<username>`, protecting system profiles (`Default`, `Public`) and cleanly falling back to `Default` if the active profile is deleted.
  - Added `"Delete Profile"` button in Tab 5 (Users & Security) with confirmation prompt and master password verification when the vault is locked.
  - Resolved "half profile" issue: modified `_open_create_profile_wizard` in `settings_tabs.py` to authenticate and switch before creating disk directories, eliminating orphaned folders on password cancellation or switch failure.
  - Cleaned up half-created test profiles (`Jesse` and `Kavakarma`).
  - Added unit test suite `System/tests/test_profile_deletion.py` covering system profile protection, directory deletion, active user fallback, and atomic creation failure recovery.

- **Dedicated Profile Creation & Setup Wizard**:
  - Split the combined `"Switch / Create Profile"` button into distinct `"Switch Profile"` and `"Create Profile"` buttons in Tab 5 (Users & Security).
  - Implemented `_open_create_profile_wizard` modal dialog providing a guided setup flow for:
    - Profile Username / ID (with validation and duplicate collision protection).
    - Preferred Name / Call Sign.
    - Addressing Style (`Direct / Plain`, `Warm / Familiar`, `Formal / Respectful`, `Silent / Unnamed`).
    - Color Theme selection and Dark Mode toggle.
  - Automatically initializes profile directory (`Users/<username>/config.json`), switches to the new profile, and synchronizes active UI settings variables.
  - Added test suite `System/tests/test_profile_wizard.py` covering split buttons, modal form inputs, validation, and profile activation.

### Version 1.7.2
- **Model Titles Marquee Scrolling & Cores Naming Transition**:
  - Replaced static truncation on model title labels with `setup_marquee_label`, smoothly scrolling filenames across tier blocks when `marquee_text_enabled` is active, with compact truncation and hover-activated marquee when disabled.
  - Added dynamic path updater integration in `_set_path` and automated cleanup of scrolling timer handles upon widget destruction.
  - Renamed Settings "Text & Inline Engines" section header to "Cores (Models):" with dedicated `ToolTip` on the word "Models" explaining "Large Language Models. Neural weights powering reasoning and conversation."
  - Renamed individual engine tier titles to "Core:" (e.g. `Core: FAST (Lvl 1)`), vision section to "Vision Cores:", and updated UI references from engines to cores in model contexts.
- **Startup Single Password Prompt & Modal Scaling**:
  - Eliminated duplicate master password prompt at startup by gating auto-lock to actual profile transitions (`old_un != clean_un`) and adding `skip_lock_prompt` support to `switch_user`.
  - Added scaling factor support and geometry persistence (`vault_modal_geometry` saved in config) to `show_vault_unlock_modal`, preserving user dimensions across app restarts.
- **Backend Logs High-DPI Canvas & Icon Bleed Resolution**:
  - Replaced hardcoded 104x28 canvas and 24px slot spacing with dynamic DPI/scale-ratio sizing (`_log_slot_w = max(34, int(32 * scale_ratio))`).
  - Added explicit font sizing to log switcher canvas text icons to prevent symbol glyph overflow on High-DPI screens.
  - Dynamically calculated click thresholds and knob slide coordinates (`2 + slot_idx * sw`) and added padding to adjacent utility buttons.
- **Cecilia Persona Prefix & Deep Cook Tag Isolation (Option B)**:
  - Ensured `_get_persona_label()` returns `"Cecilia"` strictly for Level 7 and `"Serenity"` otherwise, removing duplicate conflicting helper methods.
  - Removed duplicate persona prefix output from Deep Cook cycle initiation, rendering cycles as anonymous background reasoning blocks.
  - Upgraded `_sanitize_synthesis_output` and `_finalize_message` to strip model-generated self-prefixes (`Cecilia:`, `**Cecilia:**`, `Serenity:`) and isolate thought tags, Gemma turn tokens, and Deep Cook tracking tags from the final response.
- **History Archive Scroll & Canvas TclError Fix**:
  - Added `_unbind_history_mousewheel` to safely detach global `<MouseWheel>`, `<Button-4>`, and `<Button-5>` bindings from the root application when leaving, switching views, or re-rendering.
  - Added `winfo_exists()` checks and automated cleanup to history canvas mousewheel callbacks and configure handlers, preventing `_tkinter.TclError: invalid command name` exceptions after canvas destruction.
  - Bound `<Destroy>` on history canvas to ensure immediate cleanup of lingering global scroll hooks.
- **Deep Cook Cycles Dropdowns Minimization**:
  - Fixed Tkinter elision checking in `toggle_cyc`, `toggle_draft`, and `toggle_mem` (`str(hist.tag_cget(t, "elide")) in ["1", "True", "true"]`), allowing collapsed states to toggle properly upon click.
  - Tagged embedded Tk step buttons with `cyc_tag` upon creation so embedded controls collapse cleanly along with text.
  - Recursively elided and un-elided all tracked `nested_tags_{t}` when toggling master cycle dropdowns.
- **4K UI & Sliders Dynamic Scaling**:
  - Persona slider: Dynamically scaled `depth_slider` trough thickness (`width`), thumb size (`sliderlength`), and dynamic length by combining DPI scale factor and window resize factor (`max(scale_factor, _window_scale_factor)`); expanded max length clamp from 160px to `min(360, int(event.width * 0.26 * scale_ratio))` on 4K.
  - Settings sliders: Dynamically scaled `sc_scale` (video sub-chunk size) and `linger_scale` (status linger time) in Additional Settings tab, and `tex_scale` (texture intensity) in Personalize tab.
  - Text scaling center: Scaled `scale_slider` and category offset sliders `s` trough width and thumb size with DPI scale factor.
- **LaTeX Math Engine Overhaul**:
  - Added recursive balanced-delimiter extraction `_extract_balanced_braces` to handle arbitrary nested LaTeX braces.
  - Normalized and supported `/frac` (with nested fractions), `/sum` (with sub/sup limits), `/times` (`×`), `/mathbf`, `/left`, `/right`, and multiline equation wrappers.
  - Quad dollars: Extended math delimiters to support quad dollars (`$$$$`).
  - Currency protection: Implemented regex protection for standalone currency amounts (`$596,046,447,753,906` and `$200`) so they are never erroneously paired or mangled as math spans.
- **Status Bar, Hardware Badge & Footer Layout**:
  - Anchored `hw_mode_label` (`[APEX]`) to the right (`side=tk.RIGHT`) before `system_status_label`, ensuring hardware badge is never pushed off-screen.
  - Added `_update_status_label_text` with filler removal ("Loaded: <basename>"), end-truncation (`...`), and full path preservation in ToolTip.
  - Converted footer control buttons to dual lines (`Deep\nCook`, `Ghost:\nOFF`, `Hist:\nAll`, `[🌈]\nRGB`) for compact fitting across panel widths.
  - Added Universal Marquee Toggle (`marquee_text_enabled`) in Settings -> Personalize (Appearance) tab.
- **Dynamic Avatar Panel Scaling**:
  - Replaced hardcoded 350x350 box with `_get_avatar_target_size` responsive to right panel canvas dimensions (`max(300, rw - 24)`, `max(300, int(rh * 0.48))`).
  - Cached raw uncompressed PIL images in `self.avatar_pil_images` for high-quality Lanczos re-scaling.
  - Added quantized dimension tracking in `_position_canvas_elements` to dynamically re-scale active avatar when right panel or sash is resized.

### Version 1.7.1
- **Markdown Engine & Prompt Formatting Overhaul**:
  - **Prompt Markdown Exclusion Setting**: Added configurable `format_prompts_markdown` setting (default `False` / OFF) under Settings -> Toggles; user prompts are excluded from markdown formatting by default, preserving raw expressions and math notation.
  - **Non-Destructive Visual Overlay**: Refactored `_apply_markdown` in `main.py` and added `get_overlay_intervals` in `System/markdown_engine.py`; formats bold, italic, code, strike, lists, and blockquotes using Tkinter tag overlays (`md_hidden` with `elide=True`) without deleting or mutating source characters in the text buffer.
  - **Arithmetic Multiplication Preservation**: Added regex word/alphanumeric boundary protection to `MarkdownEngine` italic and bold patterns, preventing arithmetic expressions (such as `3*3*5*5` or `a*b*c`) and power syntax (`3**2`) from being stripped or mangled into italics.
  - **LaTeX Symbol Order Safety**: Sorted `LATEX_SYMBOLS` keys by length descending to prevent shorter prefixes (`\in`) from corrupting longer symbols (`\infty` into `∈fty`).
### Version 1.7.0
- **Stability & Defect Fixes (Needs Fixing Resolutions)**:
  - **Sash & Window Geometry**: Persisted mid-split sash position (`sash_pos`) across restarts; persisted settings window size (`settings_window_geometry`) on close and apply.
  - **Multimodal Token Streaming & Isolation**: Fixed token count estimation ballooning on base64 images; implemented token streaming for multimodal tasks with strict thought channel separation (`thought_stream` / `streaming`).
  - **Status Bar & Linger Overhaul**: Added `winfo_exists()` checks to eliminate Tkinter background teardown errors; added configurable linger duration (`status_bar_linger_sec`); added smart info rotation during idle while preserving active DMN states.
  - **Scroll Lock**: Added toggle in Settings -> Additional Settings; prevents forced autoscrolling when reviewing backlog text during inference.
  - **Prefill Avatars**: Standardized prefill avatar transitions (Option B): Lvl 1-5 use `serenity_thinking.png`, Lvl 6 uses `Meditating_Serenity.png`, Lvl 7 uses `Cecilia_01.png`.
  - **Vision Log Standardization**: Standardized vision log filenames (`_STRATEGIC_analysis.txt` / `_MULTIMODAL_analysis.txt` + `Logs/vision_analysis.txt`).
  - **MTP Drafting Architecture Fallback**: Replaced crashing exception with architecture compatibility fallback and graceful degradation without freezing Tk event loops or worker threads.
  - **Templating Engine**: Added explicit active mode buttons (`Save & Write`, `Save & Save`, `Save & Close`) and single-click return to modify mode upon tier write.
  - **User Profile Isolation & Security**: Outgoing profile automatically locked on switch; locked private profiles require password verification before loading; usernames, themes, settings, and histories kept isolated.
- **Accelerate Security Patch (CVE-2026-69112)**:
  - Upgraded `accelerate` from `1.14.0` to `1.15.0` in `requirements.txt` and `.venv`.
  - Resolves path traversal and denial of service vulnerability in sharded checkpoint weight_map entries (`load_checkpoint_in_model` / `load_checkpoint_and_dispatch`).
- **Settings Window Modular Reorganization**:
  - Refactored monolithic settings dialog into 6 specialized tabs: `Models & Params`, `Inference`, `Agents`, `Additional Settings`, `Users & Security`, and `Personalize`.
  - Decoupled tab UI construction into `System/settings_tabs.py` while keeping coordinator bindings in `System/settings_ui.py`.
- **Models & Params Tab**:
  - Implemented balanced 2-column layout with model path truncation preventing long filenames from overflowing column borders.
  - Relocated dynamic parameter auto-tune toggle into the parameter control block.
  - Positioned 32-slot Templating Engine below model tiers; write mode requires clicking '📋 Copy' on the target tier and automatically returns to 'Modify' mode.
- **Inference Tab**:
  - Renamed Global Engine & Memory Overrides to Inference with uniform 2-column HAO push-radio layout.
  - Separated natural token context limit behavior (`Overfill Behavior`: `off`, `respond`, `wrapup`, `autocont`) from button interruption (`Halt Options`: `off` for immediate EOS injection cutoff, `wrapup`, `autocont`, `respond`).
  - Added History Mode push-radios with `TurboVec`, `Keyword`, and `Off` options, maintaining bidirectional synchronization with legacy `turbovec_mode`.
  - Added Deep Cook toggle mode, SWA offload, and quantized K/V cache formats.
- **Agents, Additional Settings, Users & Personalize**:
  - Agents: Single-column delegation pipeline controls (Enable toggle, Subagent Model, Subagent Density, Cecilia Mode, Delegation Chain, Handoff Reporting).
  - Additional Settings: Offline mode to Enable Tooltips, response length, hardware/multimedia inputs, and dedicated Loading Bar & Status Area configuration.
  - Users & Security: Multi-user selector, profile visibility toggles, user identity styling, and Cryptographic Secure Vault with auto-lock timer.
  - Personalize: Theme selection cards with live color preview swatches, side-by-side UI & Log typography, side-by-side texture style & intensity, Dark Mode toggle, and button link to the Text Scaling Center.
- **Generation-State Guarding**:
  - Decoupled Settings window access from generation state in `main.py` (`btn_load` only disabled during `is_loading`), allowing settings to be inspected and configured while awaiting text responses.
  - Selectively disabled generation-sensitive widgets (model paths, layer allocations, Auto-Detect) with an active warning banner while generation is in flight.
- **Tutorial & Test Suite**:
  - Updated Screen 8 in `TUTORIAL_SCREENS` (`System/serenity_utils.py`) to document all 6 modular settings tabs.
  - Added unit test suite `System/tests/test_settings_reorganization.py` verifying tab rendering, radio options, template copy behavior, generation guarding, and persistence.

### Version 1.6.2
- **Desktop.ini Purge & Repository Hygiene**:
  - Purged 13,306 orphaned Google Drive `desktop.ini` artifacts across the `Hub` tree and stripped legacy `ReadOnly` folder attributes across 18,725 directories.
  - Added `desktop.ini` blocker pattern to `Tools/pre_commit_secret_check.py` to prevent staging and committing system metadata files.
  - Added `Tools/purge_desktop_ini.py` utility for automated cleanup.
- **Zero History Isolation When History Off**:
  - Fixed `history_usage == "off"` across chat dispatch and inference generation (`send_chat_message`, `_generation_worker`), guaranteeing strictly zero past turns are injected into active inference context.
  - Hardened `load_history` so that `history_usage == "off"` takes precedence over `ghost_mode`, preventing retained ghost messages from feeding past context into inference threads.
- **Thought Channel Isolation & Vanishing/Leaking Fixes**:
  - Stream demuxer in `_generation_worker` now isolates thought tokens from response tokens without premature lead flushing, routing thoughts strictly to `thought_stream` when thinking is active.
  - Eliminated empty "vanished" thought dropdowns by destroying empty dropdown frames when `think_log` has no text and only rendering dropdown widgets when non-empty thought content arrives.
  - Fixed thought leak in `_finalize_message` where matching thought tags caused an empty `pass`, leaving thoughts inside the visible answer buffer. Leaked thought openers and closers are wiped clean from final visible text.
- **Reasoning Strength Options Refinement**:
  - Removed `minimal` and `maximum` reasoning levels from UI dropdowns and settings radio buttons, standardizing on 5 levels: `off`, `low`, `medium`, `high`, `xhigh`.
  - Added backward compatibility mapping (`minimal` -> `low`, `maximum` -> `xhigh`) for existing user configs.
- **Sizes Popup & Settings Instant Auto-Persistence**:
  - Added write traces on `reason_var` and `len_var` in the `[📐] Sizes` popup overlay and `reasoning_var` and `resp_len_var` in Settings UI to save changes immediately upon selection or click-away without requiring explicit dialog saves.
  - Hardened click-away detection to prevent clicks on combobox drop-down popdowns from prematurely closing the popup without persisting values.
- **Verification**:
  - Created `System/tests/test_history_off_mode.py` and updated `System/tests/test_sizes_and_reasoning.py` and `System/tests/test_thought_isolation.py`.
- **Reasoning Strength & Gemma-4 Thinking Expansion**:
  - Expanded reasoning effort settings to 7 distinct granular levels (`off`, `minimal`, `low`, `medium`, `high`, `xhigh`, `maximum`).
  - Added strict `<|think|>` gate for Gemma-4 models: omitting the thinking tag entirely when set to `off`, and injecting calibrated reasoning depth directives for active thinking levels.
  - Preserved backward compatibility with legacy `muse_reasoning_strength` config key.
- **Configurable Target Response Length**:
  - Implemented configurable response sizing: `natural` (injects proportional conversational pacing: direct and concise for simple questions, expansive only when depth required), `mini` (2 concise sentences maximum), `short` (1-2 paragraphs), `medium` (moderate standard depth), `long` (comprehensive depth), and `matched` (dynamically calibrates output scale against the user's prompt length).
  - Protected Thought Channel Isolation: all response length directives explicitly target the final answer to prevent premature truncation of internal reasoning loops.
- **Top Bar 'Sizes' Popup Overlay**:
  - Swapped top-bar `Pulse` button for new `[📐] Sizes` button.
  - Implemented dual-dropdown transient popup overlay featuring stacked titles (`Reasoning` above `Strength`, `Response` above `Length`) with combobox selectors, persistent config sync, and auto-dismissal.
  - Hardened overlay z-order with `-topmost` and `lift()` to guarantee it stays in front of the main window without falling behind.
  - Integrated click-away listener with combobox popdown protection, saving config and closing immediately upon clicks outside or focus loss.
- **Mid-Split Sash Persistence Hardening**:
  - Bound global release tracking (`bind_all("<ButtonRelease-1>")`) with deferred execution so user split adjustments are captured regardless of where the mouse is released.
  - Removed config-clobbering side effects from `_apply_sash_pos` and added mapped-width retry checks, preventing premature clamping on startup from corrupting saved sash preferences.
  - Synchronized in-memory `self.config` dictionary directly during `save_config`.
- **DMN / Pulse Off-Mode in Settings**:
  - Replaced top-bar Pulse trigger with dedicated `Active` toggle checkbox and disabled timeout detection (`Off`, `00:00`) inside Settings, keeping idle background simmer strictly in settings.
- **Automated Verification**:
  - Created `System/tests/test_sizes_and_reasoning.py` covering reasoning levels, Gemma-4 thought gating, response length modes, thought channel isolation, overlay click-away save logic, and mid-split sash persistence.

### Version 1.6.1
- **Security Hardening (AI Hacking Defense)**:
  - Installed automated Git pre-commit hook (`Tools/pre_commit_secret_check.py` and `.git/hooks/pre-commit`) blocking secret leaks, private keys, API keys, and sensitive local files (`.env`, `System/vault/*`, `System/config.json`).
  - Strict dependency pinning in `requirements.txt` to guard against AI dependency hallucination and upstream supply-chain poisoning.
  - Hardened HUD overlay generation in `System/tool_registry.py` by removing runtime script generation in `scratch/temp_viewer.py` in favor of a static entry point (`System/hud_viewer.py`) with parameterized execution.
- **Documentation & User Guide Overhaul**:
  - Refactored `Welcome!.txt` with structured sections, corrected typos, updated setup and launcher instructions (`SETUPfile.py`, `System/shortcuts.py`), and clarified inference tuning, persona matrix, multimodal projectors, and DMN descriptions.
  - Restructured `README.md` focusing first on quick description and purpose, quick setup guide, basic usage workflow, and decreasingly verbose feature/hardware specifications.
  - Refined prerequisites section with CUDA 12.6+/13.x toolchains, MSVC compiler build tools, and expanded author/library credits and licenses.
- **AI / User Text Color Separation & Persona Prefix Fix**:
  - Differentiated all persona levels in `serenity_resources.py` `CHAT_FG_COLORS` (`#28FF27` for Lvl 0, `#FFF8E1` for Lvl 1, `#FFC299` for Lvl 2, `#FF9999` for Lvl 3, `#E0B0FF` for Lvl 4, `#99FF99` for Lvl 5, `#00FFFF` for Lvl 6, `#00FF88` for Lvl 7), completely eliminating color collisions with user text.
  - Updated `_display_user_message` in `main.py` to insert `You: ` under `user_lead` and the message text under `user` tag, ensuring user text remains electric blue / cyan without inheriting base AI tag colors.
  - Implemented `_get_persona_label` on `ChatbotApp` class and ensured `_update_ai_message`, `_finalize_message`, and `_display_ai_message` output the proper persona name prefix (e.g., `Serenity: ` on Lvl 2).
  - Updated `_apply_theme_to_widgets` across `chat_history` and `past_history_view` to enforce high-contrast distinction between `user` and `ai` text.
  - Added unit test suite `System/tests/test_chat_color_and_prefix.py` validating color uniqueness and persona mapping.
- **Desktop Shortcut GUI Launch Fix**:
  - Updated `shortcuts.py` to reliably resolve windowless `pythonw.exe` without case mismatch or path corruption, preventing blank console windows from spawning on desktop icon click.
- **Granite 4.2 Alignment & Test Suite**:
  - Added unit test suite `System/tests/test_granite_chat_template.py` verifying llama.cpp/Jinja2 template rendering across thinking, non-thinking, low-effort modes, and history thinking truncation.
  - Added Granite 4.2 thinking and non-thinking output separation test cases to `System/tests/test_thought_isolation.py`, verifying zero thought leakage.
- **Agentic Stream & Dedicated Dropdown Separation**:
  - Isolated subagent delegation traces and dynamic dispatch progression from model reasoning into dedicated `agentic_stream` queue event in `System/orchestration_manager.py`.
  - Implemented dual side-by-side dropdown buttons in `main.py` (`_ensure_agentic_dropdown` / `_ensure_thought_dropdown`) within a horizontal button frame container in `chat_history`, placing `[+] View Agentic Actions` to the right of `[+] View Thinking Process`.
  - Enforced independent collapsible state management, tag isolation (`agentic_block_*` vs `think_block_*`), markdown styling, and dynamic palette theming across both dropdown widgets.
- **Subagent Model Swapping & Orchestration Synchronization**:
  - Implemented `model_swap_synchronous` in `main.py` with `threading.Event` done triggers for dynamic multi-agent delegation in `per_subagent_model` mode.
  - Resolved blank response window bug: prevented subagent model loading from calling asynchronous GUI `model_swap()`, `halt_process()`, or `clear_chat_ui()`.
  - Added `is_subagent_swap` isolation in `_load_model_worker` to avoid firing `load_success` history reload handlers during active generation.
  - Updated `System/orchestration_manager.py` to prioritize `model_swap_synchronous` with automatic orchestrator model restoration before generating final responses.
  - Hardened `_finalize_message` in `main.py` to unconditionally deliver system error messages to the chat interface even if generation failed prior to `response_started`.
  - Added unit test `test_delegation_dynamic_model_swap_synchronous` to `System/tests/test_dynamic_dispatch.py`.

### Version 1.6.0
- **Wringer Benchmark Test Import & Bootstrap Path Fix**:
  - Corrected `wringer_dir` resolution in `test_wringer_checkpointing.py` to point to `benchmarks/wringer`.
  - Fixed project root traversal and added `__main__` guard to `_bootstrap_venv()` in `Wringer.py` to prevent import recursion during unit test runs.
- **Build & Packaging Debloat**:
  - Excluded heavy `Models/` directory from bundled datas in `SerenityPC.spec`.
  - Audited and eliminated residual `torch` references across `System/vision_handler.py`.
  - Added explicit build exclusions in `SerenityPC.spec` (`torch`, `bitsandbytes`, `triton`, `scipy`, `matplotlib`, `pytest`, `unittest`) saving multiple gigabytes and accelerating packaging.
- **Security Hardening & Sandboxing**:
  - Implemented OS permission, canonical path, and readability validation in `launch_lore_book` preventing arbitrary executable launching.
  - Added ReDoS mitigations to `_parse_and_stage_filename_imports` bounding input length (`<= 10000` chars) and regex token length (`<= 260` chars).
  - Added DoS throttling with `threading.Semaphore(2)` and search debounce generation tracking in `_async_deep_history_search`.
  - Sandboxed `read_file` and `read_file_range` in `System/tool_registry.py` to strictly restrict file access inside Serenity workspace directories and reject external path traversals.
  - Added unit test suite `System/tests/test_security_hardening.py` verifying sandboxing, ReDoS safety, and lore book execution permissions.
- **UI State & Mid Split Persistence**:
  - Bound sash release and configure triggers ensuring mid split sash position persists across app restarts and profile switches.
- **Testing & Verification**:
  - Added unit test suite `System/tests/test_delegation_settings_and_cecilia.py` verifying Delegation section settings for Lvls 6 & 7 (`delegation_enabled`, `cecilia_delegation_mode`, `subagent_selection_mode`, `delegation_model_mode`, `delegation_chain_preset`, `delegation_handoff_target`) and Cecilia Shadow Wizard vs Divine Judgement prompt separation, subagent hierarchy visibility, and multi-agent dispatch execution.
  - Implemented direct omniscience fast-path in `System/orchestration_manager.py` for Cecilia Level 7 `divine_judgement` mode bypassing subagent handoffs.
  - Added `get_available_subagents` utility in `System/orchestration_manager.py` to dynamically filter visible subagents based on parent level (1-5 visible to Level 6 supervisor).
- **Multimodal & Architecture Routing Fixes**:
  - Added `_is_native_encoder_decoder_model` detection to `main.py` recognizing unified native encoder/decoder architectures (e.g. 12B) without external CLIP `.mmproj` projectors.
  - Enforced native mode non-fallback guarantee in `send_message` so native mode always utilizes the active model directly without swapping to the vision model.
  - Refined `_find_projector_for_model` to strictly search for `.mmproj` files (`.mmproj`, `.mmproj.gguf`, `mmproj*.gguf`) and prioritize adjacent model directory projectors.
  - Added automatic MTP Speculative Drafting bypass for models smaller than 4GB with settings UI annotation and tracking in `TODO.txt` line 37.
  - Preserved native `gemma` architecture header integrity in `System/gguf_draft_model.py` preventing invalid `llama` architecture patching on Gemma MTP/assistant draft heads.
  - Preserved explicit manual mapping priority in `_find_projector_for_model` while safely bypassing auto-discovery for native encoder/decoder models.
- **GUI, Diagnostics & Type Safety Fixes**:
  - Added model existence and loading guards to `send_message` inline media handler and `_generation_worker` in `main.py` preventing `NoneType` `create_chat_completion` crashes when uninitialized.
  - Unpacked `parent` keyword argument conditionally across `main.py` dialogs (`askyesno`) to eliminate `None` type mismatch warning.
  - Removed duplicate declarations of `on_closing`, `zoom_in`, `zoom_out`, `zoom_reset`, and `_load_dmn_backbone` in `main.py`.
  - Fixed unbound/undefined variables in `main.py` (`recent_context` in `_dmn_pondering_cycle`, `prompt_str` -> `prompt` in Deep Cook sub-task tool loop, `LEVEL7_SYNTHESIS_SYSTEM_PROMPT` scope, and `traceback` / `requests` lazy imports).
  - Fixed audio format validation in `System/vision_handler.py` to support `.ogg` and `.m4a` files alongside `.wav`, `.mp3`, and `.flac`.
  - Enforced thought channel isolation in `_batch_vision_worker` using `split_thoughts_and_answer` to route internal reasoning strictly to Thought Logs and deliver clean final answers without truncation.
  - Added model load check to `initiate_vision_analysis` to prevent uninitialized media worker execution, and updated batch abort diagnostic log to distinguish audio/video media.
  - Fixed tuple query rendering in chat UI by unwrapping `(query, budget)` tuple before dispatching to `_display_user_message`.
  - Fixed thought log routing in `_batch_vision_worker` so direct answers are not echoed into `[THOUGHTS: <file>]` blocks when no reasoning tags are present.
  - Patched GGUF assistant architecture header handling in `patch_gguf_architecture` for standalone draft model compatibility.
  - Fixed missing `if final_ans:` fallbacks for thought log output in both audio and video batch processors to ensure reasoning is logged even when no explicit reasoning tags are present.
- **KV Cache Footprint & Context Scaling Calibration**:
  - Calibrated Level 5 (Sage) default context window to `65536` (64k) in `serenity_resources.py` to prevent runaway host RAM/VRAM exhaustion.
  - Removed artificial 35% VRAM cap on KV cache estimation in `calculate_dynamic_gpu_layers` across `main.py` and `benchmarks/debate/Debate.py`, ensuring dynamic layer auto-offload accurately computes full KV allocation at massive context sizes (64k - 256k) and prevents CUDA OOM crashes.
- **Autonomous Subagent Chaining & Model Consolidation**:
  - Injected anti-stall directive into `DELEGATION_SYSTEM_PROMPTS` in `serenity_resources.py` eliminating conversational delay loops and enforcing full 1-turn autonomous solutions.
  - Added Subagent Density configuration (`subagent_selection_mode`: `minimal` vs `all`) in `System/settings_ui.py` and `System/orchestration_manager.py`.
  - Added Multi-Agent Execution Engine model modes (`delegation_model_mode`: `lvl6_7_model` vs `per_subagent_model`) with smooth dynamic offload/load model swapping via `app.model_swap`.
  - Streamed live subagent dispatching and task execution milestones into UI Tool Log (`tool_log_update`).
  - Wired backend delegation chain directly into inference loop in `main.py` for Lvl 6 & 7.
- **Context-Driven Dynamic Agent Orchestration Framework**:
  - Implemented `IntentProfiler` & `UtilityDispatchEngine` in `System/orchestration_manager.py` replacing static linear chains with a real-time weighted utility function $U(Agent_i, Query)$ that dynamically selects and routes optimal subagents based on factual, reasoning, emotional, and speed profiles.
  - Enforced subagent permission invariant: Level 6 as an agent is strictly accessible only to Level 7 (Cecilia).
  - Architected `SerializedAgentContext` with `Offload/Load` protocol and bounded token budgets to eliminate context bloat and prevent Out-of-Memory (Anti-OOM) errors during inter-agent handoffs.
  - Added Observability Layer (`DecisionTrace`) logging query feature vectors, candidate utility scoring tables, chosen execution paths, and exclusion rationales to diagnostics telemetry without chat output leakage.
- **Search Bloat Filter**:
  - Added HTML boilerplate, cookie notice, ad copy, navigation noise, and deduplication filter (`clean_search_bloat`) to `GemmaToolRegistry.handle_web_search` in `System/tool_registry.py`.
- **Cecilia Shadow Wizard & Divine Judgement Modes**:
  - Integrated *Shadow Wizard* (multi-agent orchestration god mode) and *Divine Judgement* (direct one-way mirror omniscience) persona modes in `serenity_resources.py` and `main.py`.
- **Delegation Settings Section**:
  - Added interactive Delegation & Subagents panel to `System/settings_ui.py` with toggleable delegation enable switch, Cecilia mode radiobuttons, delegation chain presets, subagent density toggles, execution engine model options, and handoff target routing.

## Historic Versions:

### Version 1.5.7 -alpha
- **Chat Tab Header & System Status Label Fix**:
  - Aligned background color of `system_status_label`, `hw_mode_label`, `tab_bar_frame`, and `chat_frame` to `bg_color` (`THEME["bg_color"]`), eliminating mismatched trim color blocks in the top right corner of the chat tab header.
  - Initialized default status text to `"System: Idle"` with proper theme electric blue accent foreground color.
- **Console Log & UI Typography Overhaul**:
  - Overhauled Console Log / Code font choices to `Doto`, `Inconsolata`, `Noto Sans Mono`, `Lucida Sans Console`, `Palatino Linotype`, `Tajawal`, `MV Boli`, and `Didact Gothic`.
  - Added `Modern Antiqua`, `Quicksand`, and `UnifrakturMaguntia` to UI Font choices.
  - Purged disliked fonts (`Arial`, `Calibri`, `Franklin Gothic Medium`, `Georgia`, `Impact`, `Lucida Sans Unicode`, `Trebuchet MS`) from UI font selection options.
  - Positioned Code / Log Font dropdown directly below UI Font dropdown and fixed grid row alignment for Scaling Center launch button.
- **UI Entry Limits & Input Safeguards**:
  - Added `bind_entry_limit` validation helper in `serenity_utils.py` to bind max character constraints across all text box and entry widgets (VRAM, DMN timeout, parameters, profile call signs, vault passwords, auto-lock timeout, search bar, and debate topic/contestant inputs) preventing UI grid scaling and overflow defects.
- **Theme-Aware Typing Cursor Colorization**:
  - Synchronized `insertbackground` cursor color to theme accent color (`THEME["electric_blue"]` / `accent_highlight` / `accent_sec` / `accent_hl`) across prompt input (`user_input`), search bar (`search_entry`), master password modals, all backend log consoles (`thought_log`, `error_log`, `tool_log`, `diag_log`), and settings input fields.

### Version 1.5.6 -alpha
- **Context 64k Hard Cap & Dynamic Headroom Allocation**:
  - Removed artificial 64k clamp in `main.py:_get_inference_params` for large context models; dynamic calculation now respects explicit `max_tokens` and allocates full context headroom up to 256k (`ctx - 1024`).
  - Updated `System/kv_manager.py` max context token capacity default to 256k (`262144`) with dynamic `set_max_context` runtime resizing and multimodal token estimation.
  - Implemented token-budgeted fallback message packing in `main.py`, preserving complete session history up to model token budget when KV pruning is bypassed instead of hardcoded 12 messages.
- **Auto-Scroll Intent & Smooth Navigation**:
  - Added user scroll intent tracking on `chat_history` via mouse wheel and scrollbar bindings (`_user_scrolled_up`).
  - Relaxed strict `0.98` lock threshold and prevented streaming chunks or markdown formatting from snapping downwards when user is inspecting earlier messages.
- **Dynamic Theming & Persona Outline Indicators**:
  - Implemented dynamic outline border synchronization across Dark Mode ON (blackout + persona-colored borders) and Dark Mode OFF (midnight persona background + persona-colored borders).
  - Dynamically synchronized `input_control_frame`, `user_input`, and `chat_frame` with active persona colors on slider change or model load.
- **Texture Modifiers & Intensity Controls**:
  - Added `Texture Intensity` slider (0%–100%) in Settings UI under Texture Style.
  - Wired `texture_intensity` parameter to `apply_theme_to_global` in `serenity_resources.py` and saved to `app.config`.
- **Level 6 Electric Blue Palette Update**:
  - Updated Level 6 (The Transcendent One) to Electric Blue palette: `#00D4FF` accents (`THERMO_COLORS[6]`), `#001a2e` Midnight Electric Blue background (`CHAT_BG_COLORS[6]`), and `#00FFFF` Electric Cyan text (`CHAT_FG_COLORS[6]`).
- **Tutorial Unleash Instructions Alignment**:
  - Synchronized Tutorial Slide 3 in `System/serenity_utils.py` to explain dual Level 7 unlock triggers (6 clicks on 'Persona:' header or double-click secret anchor).
- **Custom Profile Name & User Addressing Preference (Phase 5)**:
  - Added Preferred Name / Call Sign and Addressing Style (`Direct / Plain`, `Warm / Familiar`, `Formal / Respectful`, `Silent / Unnamed`) fields to User Profile Settings.
  - Injected user identity directives into system prompts dynamically across standard and deep cook workflows while preserving thought channel isolation.
  - Added test suite `System/tests/test_profile_custom_name.py`.
- **Multimodal Projector (.mmproj) Lookup & Fallback Selection**:
  - Implemented intelligent `_find_projector_for_model` hierarchy: persistent `mmproj_mapping`, adjacent directory scan, model parameter size tag matching (`12B`, `26B-A4B`, `E4B`, `E2B`), and interactive file dialog registration wizard identical to MTP drafter.
  - Prevented incompatible dimension binding (e.g. 2560-dim E4B projector on 3840-dim 12B model).
  - Added dedicated Projector selector button and display directly in Settings UI under Multimedia Handling.
  - Added automatic fallback to dedicated Vision model tier in `send_message` if native projector is unavailable.
  - Created test suite `System/tests/test_mmproj_lookup.py`.
- **Graceful Import Fallbacks & Test Hardening**:
  - Added graceful try-except fallbacks for `psutil` and `cv2` imports across `serenity_utils.py`, `tool_registry.py`, and `System/tests/`.
  - Added `System/tests/test_context_and_scroll.py` and `System/tests/test_muse_glimmer_isolation.py`.

### Version 1.5.5
- **Context Window & Session History Restoration**:
  - Removed hardcoded 64k default tier clamps; aligned Level 5 Sage context defaults with 256k (`262144`).
- **History Archive Header Overflow & Button Visibility**:
  - Fixed action button clipping in `_render_history_menu` content view by packing action frame (`act_frame` with Edit/Save and Delete buttons) to the right before packing title label.
  - Constrained archive title display text with ellipsis (`...`) truncation at 32 characters while preserving full title in hover tooltip.
  - Reordered history list view card header to pack date/size metadata rightward before display name expansion.
- **Multimedia Handling Expansion (Images, Audio, Video)**:
  - Expanded Settings UI and runtime configuration from `image_handling` to `multimedia_handling` (with backward compatibility), supporting automated, dedicated vision model, and native multimodal routing for image, audio, and video attachments.
- **Standalone Packaging (PyInstaller)**:
  - Created `SerenityPC.spec` targeting `onedir` distribution, no-console windowed mode, and automated package data/hidden import discovery (`chromadb`, `onnxruntime`, `pystray`, `pyttsx3`, `uvicorn`).
  - Added missing system monitoring and standard library hidden imports (`unittest`, `pynvml`, `psutil`) to `SerenityPC.spec` to resolve standalone build fatal errors and PyTorch C API abort crashes.
  - Added `build_exe.bat` for one-click clean PyInstaller builds.
  - Kept runtime `Models/` and `System/` folders modular for dynamic runtime access.

### Version 1.5.4
- **Live Reasoning Stream to Chat Dropdown**:
  - Wired streaming reasoning tokens (`thought_stream`) directly to an interactive, live-updating collapsible dropdown in `chat_history` during inference.
  - Implemented `_ensure_thought_dropdown()` and `_update_thought_dropdown()` with tag stripping, real-time expanding/collapsing, and automatic markdown formatting upon completion.
  - Mirrored live reasoning tokens to background `thought_log` buffer without blocking UI rendering.
- **CUDA 12.6 Toolkit Prioritization & DLL Link Alignment**:
  - Updated `HardwareProfile.initialize_gpu_acceleration()` in `System/serenity_utils.py` to prioritize CUDA `v12*` (12.6) over higher non-binary matching versions (`v13.3`), aligning DLL search paths with compiled `llama-cpp-python` CUDA 12 binaries (`cudart64_12.dll`, `cublas64_12.dll`).
- **Thought Stream Demuxing & Terminal Leakage Isolation**:
  - Fixed terminal stdout leak where streaming reasoning tokens were written to stdout with newline per token via `_buffer_log`; routed live reasoning chunks directly to `self.thought_log` via `_buffer_thought_log` without spamming the terminal console.
  - Hardened streaming opener detection and post-generation scout & split logic in `main.py` to recognize bare `thought\n` / `thought\r\n` prefixes (occurring when Gemma 4 chat templates omit `<|channel>`), ensuring reasoning tokens are held in lead buffer and routed exclusively to `ThinkingDisplay` / collapsible thought buckets.
  - Added test coverage in `System/tests/test_thought_isolation.py` (`test_bare_thought_channel_split`, `test_bare_thought_channel_only_thoughts`).
- **Locked Profile Swap Verification in Settings**:
  - Added password entry authentication barrier in `System/settings_ui.py` (`_verify_vault_unlock`): switching to any encrypted private profile in Settings now prompts for Master Password before switching workspaces.
- **Cecilia & Level 7 Dark Emerald / Neon Green Theme Overhaul**:
  - Updated Level 7 dynamic color `THERMO_COLORS[7]` to dark emerald (`#005a36`) in `serenity_resources.py`.
  - Updated Level 7 chat background (`#021a12`), foreground (`#00ff66`), and input box text (`#00ff66`).
  - Added dedicated `"cecilia"` theme preset and updated dynamic `"persona"` theme to adopt dark emerald (`#02140e`/`#062218`/`#005a36`) and neon green (`#00ff66`) highlights whenever Cecilia is active.
- **Mid Split Sash & Font Scalings Persistence**:
  - Resolved sash position loss by implementing safe coordinate extraction helper `_get_current_sash_pos()` in `main.py` and capturing sash release across `self.paned` and `self.root`.
  - Added explicit restoration of persisted text scaling factor, UI/mono font families, and sash coordinates during `final_initial_setup()` and profile switching in `switch_user()`.
- **Onyx / ATEM Thought Channel Streaming & Demuxing**:
  - Integrated native ATEM delimiters (`to=self<|message|>`, `<|start|>assistant to=self`, `<|eom|>`, `<|start|>assistant to=user<|message|>`) into `_run_generation_worker`, scout/split logic, and `_sanitize_synthesis_output` in `main.py`.
  - Routed Muse-Glimmer reasoning traces cleanly into `ThinkingDisplay` while ensuring user-facing output buffers receive only clean response text.
  - Exempted Muse/ATEM models from manual system prompt reasoning injection, preserving native Jinja template variables (`reasoning_strength: high`).
- **Muse-Glimmer SWA Flash Attention Gating**:
  - Automatically disabled Flash Attention (`flash_attn = False`) for Muse-Glimmer models when using unquantized (`f16`/`fp16`) KV cache in `main.py` to prevent CUDA kernel sliding window masking conflicts.
- **Automated Stop Sequence Resolution & Settings Cleanup**:
  - Automated stop tag handling dynamically in `_get_inference_params` (`main.py`) by mapping stop tokens to loaded model architectures (Gemma 2/4 turn closers, Muse Glimmer ATEM `<|end_of_text|>` / `<|eot|>`, Nemotron/Qwen/DeepSeek ChatML delimiters) with protection preventing reasoning tokens (`<|eom|>`) from prematurely halting generation.
  - Removed manual `"Stop Tokens (comma sep):"` input field from the Settings UI template editor window (`System/settings_ui.py`).
  - Verified multi-format thought channel demuxing and dropdown isolation across Gemma 4 `<|channel>thought`, Muse Glimmer `<|start|>assistant to=self`, DeepSeek `<think>`, and Deep Cook reasoning passes.

### Version 1.5.3

- **Persona Dynamic Theme**:
  - Added "Persona (Level Dynamic)" theme palette in `serenity_resources.py` that colorizes the entire UI dynamically based on the active persona level (Level 1 Gold, Level 2 Orange, Level 3 Deep Red, Level 4 Violet, Level 5 Green, Level 6 Void Purple, Level 7 Cecilia Cyan/Blue).
  - Applied real-time UI theme morphing on slider movement and extra neon highlight glows when models are loaded.
- **Dark Mode (OLED Blackout)**:
  - Added dedicated Dark Mode / OLED Blackout toggle in `System/settings_ui.py` and `serenity_resources.py`.
  - Power-saving mode forces all window, container, chat, and widget backgrounds to pure `#000000` with high-contrast electric neon text.
- **Frosted Glass Texture Style Integration**:
  - Moved Frosted Glass from a standalone checkbox into the "Texture Style" dropdown options across `serenity_resources.py` and `System/settings_ui.py`.
- **Per-User Profile Configurations & Settings Persistence**:
  - Created isolated `Users/<user>/config.json` configuration profiles for `GhostHeartZer0`, `Default`, and `Public`.
  - Upgraded `switch_user()` and `save_config()` in `main.py` to persist and load window geometry (`main_window`), `sash_pos`, text scaling, font offsets, and themes cleanly per user.
- **Full UI Alignment & Complete Neon Tag Theming**:
  - Overhauled `apply_current_theme()` in `main.py` to dynamically theme all parent and child frames, toolbars, buttons, labels, and text views.
  - Replaced hardcoded `#ffffff` white text across markdown tags (`md_bold`, `md_italic`, `md_bold_italic`, `md_list`, `md_math_inline`, `md_math_block`, `md_table`, `md_quote`) with theme-adaptive neon accents.
- **Settings UI Radio Button High-Contrast Styling**:
  - Implemented dynamic text color switching on push-style radio buttons (`HAO Preset`, `SWA Offload`, `Streaming Behavior`, `Response Headroom`, `Repeat Loop Detection`, and `Custom Templates`) to render `#000000` (black) text when selected against bright neon highlights.
- **Backend Logs & Telemetry UI Dynamic Theming**:
  - Bound all Backend Logs headers, self-analysis / lock & logout / clear action buttons, switch canvas tabs, log text areas (`thought_log`, `error_log`, `tool_log`, `diag_log`), and telemetry stat frames/labels (`stats_labels`, `stats_row_frames`, `stats_title_labels`) to `apply_current_theme()` in `main.py`.
- **Prompt Box Themed Border & Focus Highlighting**:
  - Encapsulated `input_control_frame`, `attachment_frame`, and `user_input` in dynamic `trim_color` and `accent` highlight borders across all theme presets.
- **Dedicated 3-Line Loading & Status Bar Area**:
  - Relocated `status_frame` / `ThinkingDisplay` to a dedicated top-level row directly above the Settings, Begin, Video, Pulse, and Clear buttons, providing an uncluttered 3-line footprint for engine status, determinate/indeterminate progress bar & gauge, and telemetry tasks.
- **System Engine Status & Telemetry Integration**:
  - Integrated `_log_and_display()` and `_revert_status_label()` with `ThinkingDisplay` so engine events, model load states, DMN timers, and live token generation telemetry reflect continuously in the status bar.
- **Thought Channel Response Window Dropdown Isolation**:
  - Encapsulated internal model thoughts and reasoning in the active chat window inside dedicated, collapsible dropdown containers (`[+] View Thinking Process` / `[-] Hide Thinking`) using `md_thought` rendering, keeping reasoning cleanly separated from final response prose per the thought channel delicacy rule.
  - Linked thought dropdown buttons to `apply_current_theme()` for dynamic palette re-theming.
- **Muse-Glimmer Model Graph Alignment**:
  - Aligned `muse-glimmer.cpp` forward graph with official upstream PR 26841: added embedding RMS norm after `tok_embd`, gated SWA RoPE, normalized post-attention and post-FFN layers (`build_norm`), and verified logit softcapping.
- **Footer Control Bar Space Optimization**:
  - Removed duplicate bottom-left `[🔒] Lock` button from footer control bar (already consolidated in logs header), providing dedicated spacing for `History Usage` and `Ghost Mode` controls.

---

### Version 1.5.2

- **Muse-Glimmer `llama.cpp` Architecture Correction & Recompilation**:
  - Gated RoPE to Sliding Window Attention (SWA) layers only (`use_rope = is_swa || swa_type == LLAMA_SWA_TYPE_NONE`) while keeping Global layers NoPE in `muse-glimmer.cpp`.
  - Supported `f_attention_scale`, output projection bias `bo`, and logit scaling `f_logit_scale` in `muse-glimmer.cpp`.
  - Loaded `LLM_KV_ATTENTION_SCALE` and `LLM_KV_ATTN_LOGIT_SOFTCAPPING` and created optional bias tensors (`bq`, `bk`, `bv`, `bo`) in `llama-model.cpp`.
  - Triggered clean rebuild via MSVC and CUDA 13.3 (`sm_86`).
- **Comprehensive Theme & UI Dark Mode Overhaul**:
  - Overhauled theme palettes in `serenity_resources.py`:
    - **Apex**: Dark gray (`#121214`) + neon orange (`#ff7700`) steampunk aesthetic.
    - **Goth / Obsidian**: Pure deep black (`#000000`) + vivid blood red text (`#ff1a40`) with dark crimson trims.
    - **Crystal Cavern**: Deep magenta (`#d0006f`), electric blue (`#00e5ff`), with crystal yellow/green/indigo accents.
    - **Yellow Blacket**: Pure black (`#000000`) + bright neon yellow text (`#ffee00`).
    - **Natural**: Earthy dark brown (`#120c06`) + vibrant moss/lime green text (`#55ee77`).
    - **Matrix**: Pure black (`#000000`) + digital green text (`#00ff41`).
    - Removed deprecated `Fractal Logic` theme.
  - Enhanced `apply_current_theme()` in `main.py` to dynamically re-style all frames, chat text tags, log viewers, stats, depth sliders, and persona level highlights.
  - Fixed Settings "Apply" button in `System/settings_ui.py` to update visible settings window widgets immediately without needing to close the modal.
  - Removed deprecated `Glitch FX` radio controls from `System/settings_ui.py`.
  - Fixed settings window scroll sensitivity by maintaining mousewheel bindings while hovering over child frames and labels.

---

### Version 1.5.1

- **Global Text Scaling & Typography Consistency Fix**:
  - Bound explicit named fonts (`self.fonts["ui_button"]`, `self.fonts["ui_label"]`, `self.fonts["ui_small"]`, `self.fonts["stats"]`, `self.fonts["main"]`) to previously unscaled widgets across main application, navigation tabs, control footers, dialogs, and settings windows.
  - Enhanced `apply_text_scale` with per-category font size offset adjustment support (`chat`, `headers`, `code_log`, `stats`, `ui`) and optional `responsive_font_scaling` flag.
- **Bottom-Left Lock Button**:
  - Added `[🔒] Lock` button to the bottom-left footer control bar in `main.py` (`ctrl_frame`).
  - Implemented `lock_app()` method in `ChatbotApp` to manually lock Serenity Vault and prompt for master password configuration when unconfigured.
- **Default & Public User Profiles Architecture & Log Header Controls**:
  - Configured `Default` profile to initialize with fresh, ephemeral session history on app startup, always accessible when vault is locked.
  - Added dedicated `Public` user profile with persistent unencrypted history storage in `History/Public/` (`.jsonz`), accessible without unlocking private vault.
  - Added visibility checkboxes in `System/settings_ui.py` allowing authenticated users to show or hide `Default` and `Public` profiles from the profile switcher combobox.
  - Compacted self-analysis trigger in log header to looking glass icon (`🔍`) and added `Lock & Logout` button (`🔒`) bound to `ChatbotApp.lock_and_logout()`.
- **Text Size & Scaling Center Modal**:
  - Added "Text size & Scaling Center" window and launcher in `System/settings_ui.py` (`open_text_scaling_center`).
  - Integrated global scale slider (70% - 250%) with 8 quick presets (`85%`, `100%`, `115%`, `125%`, `140%`, `160%`, `180%`, `200%`), UI/Mono font comboboxes, per-category size offset sliders (-4 to +8pt), window-responsive scaling toggle, and real-time live markdown text preview box.
  - Exposed `open_text_scaling_center()` on `ChatbotApp` and embedded direct launcher button inside Settings UI.

---

### Version 1.5.0 [Stable]

- **Llama Local Source Recompilation & Build Toolchain Optimization**:
  - Recompiled local `llama-cpp-python` with CUDA 13.3 (`sm_86`) and MSVC 14.51 (VS 18 BuildTools) with full CUDA offloading enabled.
  - Updated `Tools/build_engine.ps1` with CUDA 13.3 targeting, unsupported compiler bypass flags, and dynamic VS 18 / 2019 toolchain fallback.
- **UI Dynamic Auto-Scaling, High-DPI Awareness & 1080p Layout Alignment**:
  - Implemented `enable_high_dpi_awareness()` in `System/serenity_utils.py` and invoked on startup before `tk.Tk()` initialization to eliminate blurry scaling on Windows high-DPI displays.
  - Normalized inverted and oversized `self.fonts` hierarchy in `main.py` (`small: 9pt`, `main/italic: 10pt`, `bold: 11pt`, `large: 12pt`, markdown fonts: `9-12pt`).
  - Added dynamic persona slider length auto-scaling in `_on_left_resize` (`70-160px`) and tightened padding across persona control widgets to eliminate horizontal text clipping and keep attachment (`+`) and dictation (`🎙️`) buttons accessible at compact resolutions.
  - Added responsive centered default geometry for 1080p displays with `minsize(960, 600)`.
  - Added persistent PanedWindow sash split position tracking: bound `<ButtonRelease-1>` on `self.paned` to persist `sash_pos` dynamically and registered `WM_DELETE_WINDOW` to write layout changes on exit.
  - Implemented `.env` encrypted storage key handling in `System/vault_manager.py` (`SERENITY_ENCRYPTED_STORAGE_KEY` and `SERENITY_VAULT_PASSWORD` auto-unlock, safe sync, and validation).
  - Added automated test suite `System/tests/test_ui_scaling_and_dpi.py` and expanded `System/tests/test_vault_security.py`.
- **Image Generation & ReAct / JSON Tool Calling Support**:
  - Implemented balanced-brace JSON action block parsing in `main.py` (`_run_tool_loop`), properly intercepting `{"action": "generate_image", "action_input": ...}` ReAct tool calls without falling through to raw text or meta-commentary dumps.
  - Added robust nested argument decoding (handling stringified JSON, single-quoted python dictionaries, and raw prompt strings) in `handle_generate_image` in `System/tool_registry.py`.
  - Replaced hardcoded `python` subprocess call with `sys.executable` in `spawn_viewer` and restyled the HUD overlay with dark theme and electric blue accents.
  - Enabled `generate_image` and `read_file` in `get_definitions` starting at Level 2+.
- **Telemetry Population (VRAM, Total RAM, CPU Temp, CPU Power) Fix & Verification**:
  - Initialized thread-local COM context (`pythoncom.CoInitialize()` / `pythoncom.CoUninitialize()`) in `SystemMonitor._stats_loop` to support reliable background WMI performance counter querying.
  - Implemented `root\cimv2:Win32_PerfFormattedData_Counters_ThermalZoneInformation` non-admin queries for `CPU Temp` with Kelvin to Celsius conversion (`HighPrecisionTemperature` and `Temperature`), with multi-tier fallbacks to `LibreHardwareMonitor`, `OpenHardwareMonitor`, `root\wmi:MSAcpi_ThermalZoneTemperature`, and `psutil`.
  - Implemented `root\cimv2:Win32_PerfFormattedData_PowerMeterCounter_EnergyMeter` RAPL hardware counter queries (`RAPL_Package0_PKG`, `RAPL_Package0_PP0`) for `CPU Power` in milliwatts, with multi-tier fallbacks to hardware monitors and dynamic CPU load-based TDP estimation curve.
  - Resolved `SharedUsage` WMI query failure in `_get_shared_vram_used_bytes` and added non-NVML / integrated GPU adapter counter fallback (`Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory`) for dedicated and shared VRAM.
  - Updated `_update_stats_display` in `main.py` to format both string and numeric power metrics uniformly (`XX.XW`) in standard and graph modes.
- **Text Size & UI Font Scaling Options**:
  - Implemented dynamic proportional font scaling in `main.py` via `apply_text_scale(scale_pct)` (70% - 250%), updating all `tkFont.Font` bindings across chat, markdown, logs, telemetry, and controls in real time.
  - Re-proportioned base font specifications in `BASE_FONT_SPECS`: boosted main chat / prompt / response readability (`main/bold: 13pt`, `large/headers: 15-17pt`, `ui_button/ui_label: 11pt`) while keeping backend console and telemetry compact (`log: 9pt`, `stats: 8pt`).
  - Switched default font family from missing `Open Sans` to native `Segoe UI` (guaranteed on Windows) to prevent silent fallback font distortion.
  - Added Font Family selection dropdowns ("UI Font" and "Code / Log Font") in `System/settings_ui.py` with 14 popular UI choices and 5 monospace choices with live preview and auto-persistence upon selection.
  - Eliminated all hardcoded `font=(...)` tuples across `main.py`, `settings_ui.py`, and `serenity_utils.py`, routing all UI elements through `self.fonts[...]` so scale and family changes propagate globally.
  - Added "Text Size / Scale" preset dropdown (`85% (Compact)` to `200% (Maximum)`) in `System/settings_ui.py` with immediate auto-persistence on change.
  - Replaced global window-level mousewheel listener in `System/settings_ui.py` with targeted hover-bound scrolling, preventing accidental main window scroll bleed while navigating settings comboboxes and controls.
  - Added global browser-style zoom keyboard shortcuts: `Ctrl + Plus` / `Ctrl + Equal` (Zoom In +10%), `Ctrl + Minus` (Zoom Out -10%), and `Ctrl + 0` (Reset to 100%).
  - Added automated test suite `System/tests/test_text_scaling.py` covering scale hierarchy, boundaries, and font family switching.

---

### Version 1.4.6

- **Loading Bar & Status Area Verification**:
  - Verified hybrid status tracking, TTFT calculation, active task gauges, and Serenity Prayer animation transitions.
- **Tutorial & Info Hover Verification**:
  - Verified 9-step tutorial overlay alignment, non-blocking alpha darkening, and 1.5s tooltip timers across controls.

---

## Version 1.4.5

- **Tutorial & Tooltip Enhancements**:
  - Updated Tutorial Step 2 with focused spotlight bounding box wrapping the Top Action Bar (`top_bar_frame`, `tab_bar_frame`, controls, and telemetry badges).
  - Lightened tutorial overlay background darkening (`-alpha 0.72`) for greater clarity and visibility of the underlying application.
  - Replaced Tutorial Step 8 with a complete, structured Settings walkthrough covering hardware allocation, auto-detect, 32-slot templating, KV cache quants, themes, material textures, and AES-256 Vault encryption.
  - Set default `ToolTip` linger delay to 1.5s (`delay_ms = 1500`) across the application.
  - Expanded hover tooltips across words, titles, labels, entries, and controls throughout `main.py` and `System/settings_ui.py`.
  - Fixed undefined variable `stt_lang_var` in `System/settings_ui.py`.
- **Loading Bar & Status Transition Overhaul**:
  - Fixed premature status bar termination in `main.py` (`_update_ai_message` / `_replace_ai_message`) by updating phase to `generating` instead of calling `think.stop()`, allowing loading progress, TTFT/speed gauges, animations, and Serenity Prayer to remain active and smoothly transition throughout stream generation until final completion.
  - Resolved Serenity Prayer animation freeze and blank screen bug in `System/serenity_utils.py` by repairing the phase cycle state machine and implementing smooth contrast color interpolation.
  - Replaced hardcoded static `"Waking up the experts... (SATA speeds, hang tight)"` string in `_load_model()` with dynamic model loading and prefill phases.
- **Settings Window Enhancements & Dialog Hierarchy**:
  - Added dedicated `[Apply]` button to `System/settings_ui.py` allowing instant runtime parameter application without closing the settings window.
  - Attached `win.transient(app.root)` and `t_win.transient(win)` with `parent=win` modal dialogues, preventing the Settings window from falling behind the main application when modifying or applying templates.
- **User Profile Discovery Filtering**:
  - Updated `list_user_profiles()` in `main.py` to exclude internal utility directories (`backups`, `backups_repair`, and `jsonz to txt`).
- **BF16 KV Cache Removal**:
  - Removed unsupported/crashing `bf16` KV cache type from `System/settings_ui.py`, `main.py`, and `System/tests/benchmarks/debate/Debate.py`.
- **Tutorial Cutoff Prevention & Persistence Fix**:
  - Restructured `TutorialOverlay` widget packing in `System/serenity_utils.py` with bottom-pinned action bar (`< Back`, `Skip`, `Next`) and hint banner to prevent vertical layout truncation.
  - Added live window dimension synchronization, bounds clamping, and `<Configure>` resize listener to keep the tutorial card and spotlight highlight aligned inside the window.
  - Persisted `tutorial_completed` flag in `save_config()` and initialized default in `load_config()` in `main.py`, preventing the walkthrough from re-appearing on subsequent startups.
- **STT Trigger Relocation & Label Cleanup**:
  - Moved STT dictation trigger button (`self.mic_button`) to the persona control bar immediately to the right of the `+` attachment button in `main.py`.
  - Streamlined button label to clean microphone emoji `🎙️` (recording `🔴` / dictating `⏳`) removing redundant text word.
- **Tool Calling Graceful Fallbacks & Mass-Dump Fix**:
  - Implemented resilient fallback observations across `web_search`, `read_file`, `get_system_stats`, `control_rgb`, and `generate_image` in `System/tool_registry.py`.
  - Added `streaming_replace` queue dispatch in `_run_tool_loop` in `main.py`, cleanly scrubbing raw tool execution syntax before live-streaming synthesized answers.
  - Enhanced `_finalize_message` in `main.py` to apply markdown in-place over already-streamed content, eliminating post-tool response mass-dumping and flickering.
- **DMN State Idle Timer Accuracy**:
  - Added state-aware `dmn_active` and `dmn_entry_time` timestamp tracking in `set_avatar_state()` in `main.py`.
  - Updated `DynamicStatusWidget._update_idle_display()` in `System/serenity_utils.py` to display exact elapsed time in DMN state (`[DMN Active] Time in DMN: mm:ss` / `[DMN Simmering]`) when in DMN mode, and countdown (`[Idle] Next DMN in: mm:ss`) during normal idle.
- **Tutorial Interactive Section Spotlighting & Adaptive Layout**:
  - Upgraded `TutorialOverlay` in `System/serenity_utils.py` with dynamic target bounding box resolution across all 9 interface areas (`Avatar & Status Area`, `Persona Matrix`, `Console & Speech`, `Reasoning Logs`, `History & Vault`, `Deep Cook & Debate`, `Settings & Tuning`).
  - Added multi-layered glowing neon spotlight frames (`#00ffcc` / `#007acc`) drawn live around active target UI components with contextual section banners (`📍 SECTION IN FOCUS: ...`).
  - Implemented adaptive smart dialog card positioning (top, bottom, left, or center) so highlighted UI sections remain fully unobstructed and visible during walkthrough.
- **Wringer Benchmark Incremental Checkpointing & Auto-Resumption**:
  - Implemented atomic per-prompt and per-level persistent caching in `System/tests/benchmarks/wringer/Wringer.py` saving directly to `{model_name}_checkpoint.json`.
  - Added incremental `(IN PROGRESS - AUTO-CHECKPOINTED)` markdown report export after each level.
  - Enabled auto-resumption skipping already evaluated levels and reusing cached prompt responses on restart.
- **Bugfixes & Startup Initialization Safety**:
  - Imported `shutil` in `main.py` resolving `NameError: name 'shutil' is not defined` during legacy flat history migration.
  - Reordered `ChatbotApp.__init__` container definitions so `self.config` and dict configs are initialized before invoking `_load_dmn_backbone()`.
  - Added defensive `hasattr` validation to `ChatbotApp.get_active_username()` to prevent premature attribute lookup crashes during early initialization.
  - Added `self._load_dmn_backbone()` refresh inside `load_config()` to sync active user mind state on startup and config reloads.
- **Linger-Hover Help Boxes (ToolTips) & UI Descriptions**:
  - Implemented `ToolTip` class in `System/serenity_utils.py` featuring configurable delay timing (`delay_ms=500`), boundary-safe screen placement, theme-aligned styling (`widget_bg_color`, `electric_blue` border), and automatic text wrapping.
  - Added global hover tooltip toggle checkbox (`Enable Hover Tooltips / Help`) to `System/settings_ui.py` persisting to `System/config.json` (`show_tooltips`).
  - Attached contextual tooltips across key UI components in `main.py` and `System/settings_ui.py` including Model Settings, Begin / Model Swap, Video Multimodal, Pulse Watch, Active Chat / History tabs, User Input, Send, Offline STT Dictation, Deep Cook, Halt, Ghost Mode, History Usage, Persona Slider, Attachment Menu, and hardware options.
- **Translucent Tutorial Overlay & 9-Area Walkthrough**:
  - Created `TutorialOverlay` in `System/serenity_utils.py` with multi-screen glassmorphic interface (`-alpha 0.94`), progress tracking bar, and `Step X of 9` badge indicator.
  - Designed distinct walkthrough modules covering all major subsystems:
    1. *Welcome & System Overview*: Local inference, zero cloud telemetry, and isolated memory.
    2. *Avatar & Status Area*: Emotion reflections, generation phases, and DMN idle timer.
    3. *Persona Hierarchy*: Slider navigation across Levels 1-6 and Cecilia secret unlock.
    4. *Input Console & Dictation*: Text prompt, offline STT mic, media attachments, Ghost Mode, and History toggles.
    5. *Reasoning & Thought Channels*: Real-time stream demuxing, collapsible dropdowns, and LaTeX markdown rendering.
    6. *History & Cryptographic Vault*: Multi-user archives, deep search, and AES-256-GCM encryption.
    7. *Deep Cook & Debate Arena*: Multi-round recursive cycles and agent debate pacing.
    8. *Settings & Hardware Tuning*: Layer allocation, Quantized KV caches, and theme customization.
    9. *Quick Start*: Session completion, tooltips, and ready prompt.
  - Added skip and back/next navigation controls with keyboard bindings (`Left`, `Right`, `Enter`, `Escape`).
  - Implemented first-run auto-launch watchdog (`tutorial_completed: false`) on initial startup and added persistent manual launch button (`[🚀 Tutorial Walkthrough]`) to the top action bar in `System/settings_ui.py`.

---

### Version 1.4.4

- **Loading Bar & Status Area Overhaul**:
  - Replaced static indeterminate ping-pong progress bar with `DynamicStatusWidget` in `System/serenity_utils.py` and `main.py`.
  - Added multi-phase generation tracking (`[Loading Model]`, `[Prefill]`, `[Reasoning / Thoughts]`, `[Generating]`, `[Complete]`).
  - Added percentage gauge tracking TTFT and estimated duration without visual overlap.
  - Added selectable canvas animations (`spinner`, `pulse`, `orbit`).
  - Added smooth Serenity Prayer text fader with long transition pauses.
  - Added DMN idle timer mode and hybrid smart mode displaying finish speed (`t/s`).
  - Added fallback telemetry displaying active persona level, KV cache format, and context size.
  - Added loading bar configuration panel in `System/settings_ui.py`.
- **Username Profile & Mind State Isolation**:
  - Implemented multi-user profile separation with directory namespaces: `History/<username>/` and `Users/<username>/` under Serenity root.
  - Preserved backward compatibility by auto-migrating legacy root archives to `History/Default/`.
  - Added user switching via `switch_user()` in `main.py`, reloading scoped history archives and isolated user `dmn_backbone.json` reflection state.
  - Updated `VaultManager` in `System/vault_manager.py` to recursively scan, encrypt, decrypt, and migrate user subdirectory archives safely with zero data loss.
  - Added User Profile selection and creation UI controls to `System/settings_ui.py`.

---

### Version 1.4.3

- **Wringer Speed Telemetry & Graph Popup Overhaul**:
  - **Streaming Tokens/Sec (`t/s`) Telemetry**: Added per-prompt streaming token measurement in `System/tests/benchmarks/wringer/Wringer.py` calculating precise prefill (`t/s`), decode (`t/s`), and overall generation speed (`t/s`).
  - **Outlier / Anomaly Detection**: Integrated interquartile range (IQR) detection (`detect_anomalies_and_stats`) to track speed spikes/drops and report clean means along with an `anomaly_count`.
  - **Separate High-Scores & Speed Weighting**: Separated quality score and decode speed highscore records in `wringer_highscores.json`. Added user weighting toggle (`n` = strictly separate, `y` = 75% quality + 25% throughput composite score).
  - **Redone Graph Popup Handling**: Redesigned chart layouts with dual-axis quality and speed visualization, disabled disruptive auto-popups by default, and added menu actions for on-demand opening of generated charts and report folders.
- **Edge Cases & Button State Fixes**:
  - **Prompt Visibility Preservation During Model Load**: Updated `clear_chat_ui(preserve_pending=True)` to retain pending user prompt in `chat_history` during dynamic model swaps and asynchronous engine loads.
  - **Button State & Color Synchronization**: Updated `set_ui_state()` and `final_initial_setup()` to dynamically synchronize `ghost_button` and `history_usage_button` labels, colors, and disabled states with `self.config` on launch and during inference.
  - **History Search Bar / Pinned Prompt Collision Fix**: Made `show_active_chat()` check whether `prompt_display` contains text before packing, preventing empty grey prompt bars from appearing as residual search bars after switching tabs.
- **Offline Speech-to-Text (STT) Integration**:
  - Created `STTManager` in `System/stt_manager.py` using `sounddevice` for microphone PCM recording and local `speech_recognition` (offline Sphinx, local Vosk, or multimodal LLM ASR fallback).
  - Added push-to-record `[🎙️] Mic` button to UI footer controls in `main.py` with dynamic recording (`[🔴 Rec...]`) and transcription (`[⏳ Dictating...]`) indicators.
  - Added audio input device selection and language dropdowns in `System/settings_ui.py`.
- **Offline Tool Declaration Enforcement**:
  - Updated `get_definitions()` in `System/tool_registry.py` to strictly omit `web_search` and remote internet services from model system prompts and programmatic stubs when Offline Mode is active.

---

### Version 1.4.2

- **nvidia-ml-py Official Migration**:
  - Replaced deprecated `pynvml` package in `requirements.txt` with official `nvidia-ml-py>=13.610.0`.
  - Uninstalled deprecated PyPI redirector package from `.venv`, resolving runtime `FutureWarning` deprecation warnings on NVML initialization and GPU telemetry retrieval.
  - Updated system monitoring import diagnostics and warnings in `main.py`.
- **Repeat Detection & Loop Handling Overhaul**:
  - Re-architected `_detect_repetition` in `main.py` to support three configurable operational modes:
    - **`off`**: Fully disables stream repetition checks for unrestrained code generation, data manipulation, and batch tasks.
    - **`lazy` (Default)**: Sanitizes markdown code fences (` ```...``` `) and tool-call signatures (`web_search(...)`, `action:...`, `<ctrl42>call:...`) before checking repetition; raises repetition thresholds (`min_len=80`, `max_repeats=4` across an 800-character window, or 5+ consecutive identical lines) to prevent false-positive inference abortion during programming and multi-turn tool calling.
    - **`hyper`**: Strict loop detector (`min_len=35`, `max_repeats=3` across 400 characters) with stall-phrase loop detection (`re-read`, `reread`, `look again`, etc.).
  - Added "Repeat Loop Detection:" setting radio buttons in `System/settings_ui.py` (Global Engine Overrides) and persisted selection to `System/config.json` (`repeat_detection_mode`).
  - Cleaned up duplicate `_run_tool_loop` method definition in `main.py`.
  - Added unit test suite `System/tests/test_repeat_detection.py` validating mode behavior across tool calls, code blocks, and degenerate loops.
- **Fully Offline Mode Toggle**:
  - Built `NetworkGuard` in `System/network_guard.py` with system-level `socket.socket.connect` and `socket.create_connection` interception, blocking outbound external network traffic while allowing local loopback (`127.0.0.1`, `localhost`).
  - Added offline guard checks to `handle_web_search` in `System/tool_registry.py`, preventing remote HTTP requests and browser launching with clear user-facing refusal telemetry.
  - Added network fetch guards to `_fetch_and_populate_media` and `_spawn_media_popup` in `main.py`.
  - Added "Fully Offline Mode (Block Net)" checkbox in `System/settings_ui.py` and `[OFFLINE]` status badge to hardware/status telemetry bar in `main.py`.
- **History Window Refresh States & Offload Void Fix**:
  - Added explicit tab state tracking (`self.active_tab = "active" | "history"`) in `main.py`.
  - Made `clear_chat_ui()` tab-aware: when on the History Archive tab, it preserves `history_menu_frame` and invokes `_render_history_menu()` to update file sizes, timestamps, and newly archived sessions without leaving the window blank upon model offload.
  - Resolved history view disappearance when swapping or offloading models.
- **Theme & Dark Mode Overhaul**:
  - Added comprehensive theme palettes in `serenity_resources.py`: **Apex Dark (Default)**, **Goth / Obsidian Dark**, **Crystal Cavern**, and **Fractal Logic**.
  - Added 6 modular texture styles: `default` (original flat), `gloss` (polished sheen), `metallic` (brushed gunmetal), `muted` (soft matte), `iridescent` (prismatic shimmer), and `pearlescent` (luminous pearl luster).
  - Added **Frosted Glass Texture** toggle modifier for soft diffusion and glassmorphic card backgrounds.
  - Implemented dynamic runtime theme applier `apply_current_theme()` in `main.py` and `apply_theme_to_global()` in `serenity_resources.py` with live Theme & Texture dropdowns in `System/settings_ui.py`.
- **UI Spacing & Scaling Offsets**:
  - Added `root.minsize(960, 640)` enforcing minimum window geometry to eliminate widget overlap on resize.
  - Integrated `main_window` geometry persistence and sash positioning in `save_config_to_file()` and `final_initial_setup()`.
  - Padded and constrained right canvas log container in `_position_canvas_elements` to maintain centered alignment without clipping adjacent widgets.
- **Muse-Glimmer Onyx/ATEM Architecture Alignment**:
  - Mapped `muse-glimmer` architecture string lookup to `LLM_ARCH_QWEN2` in `llama-arch.cpp` and `serenity_utils.py`.
  - Added per-head `attn_q_norm` and `attn_k_norm` RMS normalization in tensor loader (`llama-model.cpp`) and graph builder (`models/qwen2.cpp`) executed prior to RoPE.
  - Aligned sampling stop tokens (`<|end_of_text|>`, `<|eot|>`) and filtered `<|eom|>` in `main.py` to prevent premature generation cutoffs.

---

### Version 1.4.1

- **Thought Channel Isolation & Dropdown Fix**:
  - Added missing `<thought>` / `</thought>`, `</|think|>`, `<|im_start|>thought`, and `<|im_end|>` delimiters to inference scout & split logic (`closers`, opener detection, `tag_clean_pattern`) in `main.py` and `_sanitize_synthesis_output`.
  - Fixed issue where Qwen3.8 native `<thought>` tags were stripped but thoughts failed to demux into the UI dropdown due to missing closer delimiters in scout splitting.
  - Added unit test suite in `System/tests/test_thought_isolation.py` verifying thought isolation across Qwen, DeepSeek, Gemma, and ChatML formats.
- **Wringer Benchmark .venv Self-Bootstrap & Click Execution**:
  - Added `_bootstrap_venv()` to `Wringer.py` before non-standard imports to auto-detect and re-execute within the workspace `.venv` upon file double-click or global Python invocation.
  - Added crash-protection traceback capture in `__main__` to prevent instant terminal closure on unhandled errors.
  - Installed `matplotlib` into workspace `.venv` and added it to `requirements.txt`.
  - Fixed chart generation in `Wringer.py` and `analyze.py` to sort level axes sequentially (`lvl1`..`lvl7`, `carwash_test`) rather than by score descending.
  - Regenerated all 26 model breakdown chart PNGs and consolidated comparison charts.
  - Integrated `split_thoughts_and_answer` into `Wringer.py` and formatted internal model reasoning into `<details><summary>Reasoning</summary></details>` collapsible blocks in `.md` reports.
  - Retroactively converted all existing `.md` benchmark reports to format reasoning in dedicated `<details>` dropdowns.
- **Thought Channel Protocol Alignment & Nemotron Meta-Loop Fix**:
  - Replaced contradictory meta-restriction prompt injections with clean architecture-aware reasoning directives (`is_nemotron`, `is_qwen`, `is_deepseek`, `is_gemma`) in `main.py` and `Wringer.py`.
  - Built real-time streaming thought demuxer in `_generation_worker`: live thinking tokens route directly to the Thought Log (`tool_log_update`), while chat streaming is held until post-closer to eliminate draft preamble and UI rewrite flicker.
  - Added pre-thought draft rollback protection (`streaming_replace`) if speculative text is emitted prior to late `<think>` opening.
  - Added unit test case in `test_thought_isolation.py` validating draft preamble isolation before thinking blocks.

---

### Version 1.4.0 [Stable] [1.6.2]

- **History Archive Usability**:
  - Rebuilt the History Archive into a unified search and filter interface in `main.py`.
  - Added Level filter dropdown (`All Levels`, `Level 1` through `Level 7`), Date filter dropdown (`All Dates`, `Today`, `Yesterday`, `Past 7 Days`, `Past 30 Days`, `Older`), and Sort dropdown (`Newest First`, `Oldest First`, `Name A-Z`, `Name Z-A`, `Size (Largest)`).
  - Integrated targeted mousewheel scrolling bound strictly to the history canvas on mouse enter/leave, preventing scroll events from bleeding into outer chat/UI widgets.
  - Implemented real-time archive title search alongside deep full-text background search of compressed `.history.jsonz` message bodies, displaying matched dialogue snippets and highlighting occurrences inside conversation view.
- **Vision & Image Recognition Alignment**:
  - Implemented heuristic contour card ROI detection (`crop_active_playing_area`) in `System/vision_handler.py` to isolate card clusters and auto-crop active playing areas from poker/card tables, removing wasted background felt.
  - Added symbol pixel density enhancement (`enhance_symbol_clarity`) utilizing LAB color space CLAHE and unsharp masking to ensure 6 vs 9 numerals and Heart vs Diamond suit serifs remain crisp.
  - Configured high-fidelity Lanczos-4 scaling and 4:4:4 chroma JPEG encoding (`IMWRITE_JPEG_SAMPLING_FACTOR_444`) to eliminate red color bleed on card suits.
- **App Lock & History Encryption**:
  - Built `VaultManager` in `System/vault_manager.py` with AES-256-GCM authenticated encryption and PBKDF2-HMAC-SHA256 (250,000 rounds) key derivation.
  - Implemented transactional batch archive migration (`.history.jsonz` <-> `.history.encz`) backed by automatic timestamped backups and instant full rollback if any verification error occurs.
  - Added loud ALL-CAPS permanent data loss security disclaimer warnings before master password configuration.
  - Created modal startup lock screen (`show_vault_unlock_modal`) and background inactivity watchdog in `main.py` with dual minutes slider, typeable seconds entry, and quick presets (`Off`, `15s`, `30s`, `45s`, `5m`, `15m`, `30m`).
  - Added full Security & Vault Settings UI panel in `System/settings_ui.py`.
- **Pre-Start Splash Realignment**:
  - Re-aligned `LoadingScreen` geometry in `System/serenity_utils.py` to 360x380, constrained avatar thumbnail scaling bounds to 320x270, and raised splash notification text above canvas items to prevent the "Loading... please wait. This'll only take a minute or two." message from overlapping or being cut off by the avatar image.
- **Dynamic Parameter Auto-Adjustment Engine**:
  - Implemented intelligent, in-memory domain-specific sampling adjustments in `System/modular_registry.py` (`DynamicParamRegistry`) and `main.py`.
  - Automatically lowers temperature and increases `min_p` for Coding and Math tasks; adjusts parameters dynamically for Creative writing and Factual extractions.
  - Non-destructive: preserves the user's permanent settings on disk and includes a Settings UI toggle (`dynamic_params_enabled`).
- **Modular Registry Pattern**:
  - Built reusable, extensible `ModularRegistry` in `System/modular_registry.py` supporting decorator-based registration (`@registry.register(key)`), metadata tagging, introspection, and safe execution dispatch.
  - Refactored `System/tool_registry.py` (`GemmaToolRegistry`) to eliminate monolithic `if-elif` chains.
- **Full Flash Attention Quantized KV Matrix**:
  - Enabled full KV cache quantization suite across `System/settings_ui.py`, `main.py`, and `Debate.py`: `fp16`, `bf16`, `q8_0`, `q5_1`, `q5_0`, `q4_1`, `q4_0`, `iq4_nl`, and `f32`.
- **Pip Environment Hygiene**:
  - Validated strict `.venv` isolation against external global python packages (`ai-edge-litert`, `litert-torch`, `foundry-local-sdk`, `qai-hub`).
- **Real-Time Diffusion Visual Denoising & Time-Grounding**:
  - Updated `System/diffusion_wrapper.py` with dynamic ANSI clear-screen frame parsing, live step tracking (`Denoising: Step X/Y`), real-time step latency calculation, and ETA telemetry.
- **Debate Mode Enhancements**:
  - Built `LoadingSpinner` Canvas animation widget for model loading and generation states.
  - Added **Speedy** vs **Simmer** pacing level descriptors (`max_tokens`, `temperature`, tailored debate system instructions).
  - Fixed multi-round crash in `Debate.py` by enforcing strictly alternating `user`/`assistant` Jinja message histories.
  - Resolved regression where persistence code was misplaced within `_run_self_analysis()`, preventing the active window from accumulating chat context and causing models to forget previous turns.
- **Markdown, Math & Table Engine Overhaul**:
  - Rewrote `System/markdown_engine.py` with a direct non-destructive interval-based parser that eliminates all placeholder strings and null bytes (`\x00`), fixing `CODE.` placeholder rendering and clipboard copy-paste cutoff bugs.
  - Implemented GFM table parsing with aligned Unicode box-drawing grids (`┌─┬─┐`, `│...│`, `├─┼─┤`, `└─┴─┘`) and column alignment handling (`:---`, `:---:`, `---:`).
  - Implemented LaTeX-to-Unicode math converter supporting fractions, roots, summations, integrals, Greek characters, superscripts, and subscripts.
  - Added code block isolation: comments (`#`), multiplication (`*`), and variables (`$`, `_`) inside code blocks are completely protected from inline styling.
  - Disambiguated currency (`$100`) from math equations and `snake_case_variables` from italics.
- **Thought Channel Protocol Alignment & Real-Time Stream Demuxing**:
  - Added lookahead streaming buffer in `_generation_worker` in `main.py` to prevent partial thought tags (`<|channel>`, `<think>`) from momentarily leaking to the Chat UI on Gemma-4 / Qwen models before demuxing kicks in.
  - Fixed thought/answer separation so direct non-thought responses are never mistakenly classified as thinking logs or re-synthesized.
  - Streamlined real-time demuxing to seamlessly route internal reasoning to background buffers while streaming clean final answers.

---

### Version 1.3.5

- **Engine Tier & Level Mapping Realignment**:
  - Swapped **Secret** and **Live** engine tier slots:
    - **Engine: Transcendent (Lvl 6)**: Formerly "Live", now assigned to Level 6 (The Transcendent One).
    - **Engine: Secret (Lvl 7)**: Assigned to Level 7 (Cecilia evolved unlock).
  - Renamed all `"Live"` tier identifiers across `config.json`, `settings_ui.py`, and `main.py` to `"transcendent"`.
- **Persona Level Hierarchy Swap**:
  - Promoted **The Transcendent One** to standard visible **Level 6** (`PERSONA_DISPLAY_INFO`, `PERSONA_PROMPTS`, `DEEP_COOK_SYSTEM_PROMPTS`, `CONTEXT_SIZE_MAP`), providing seamless out-of-the-box slider access from Level 1 through 6.
  - Re-anchored **Cecilia** as evolved **Level 7** secret unlock persona, triggered via 6-click persona header event.
  - Added dynamic slider auto-hide behavior: slider auto-collapses to `to=6` when navigating to levels 1–6 or upon model offload, expanding to `to=7` only upon secret unlock.
  - Migrated all Cecilia synthesis pipelines (`_perform_level7_synthesis`), generation channels, lore extraction, and dedicated avatar assets (`Cecilia_01.png`) to Level 7 with backwards-compatible aliases.
  - Migrated and swapped all existing chat history archives in `History/` between `_lvl6` and `_lvl7`.
  - Fixed slider auto-clamp bug to preserve Level 7 without falling back to Level 6.
- **Flash Attention All-Quants Compilation Flag**:
  - Updated `setup.py` and recompiled local `llama_cpp_python` engine with `-DGGML_CUDA_FA_ALL_QUANTS=ON` to ensure Flash Attention kernel coverage across all quantized KV cache configurations.
- **Quantized KV Cache Flash Attention Auto-Enforcement**:
  - Configured `main.py` to automatically enforce `flash_attn = True` whenever quantized KV caches (`q8_0`, `q4_0`) are selected, preventing context creation failures (`Failed to create llama_context`).
- **Muse Glimmer QK-Norm & Gated Attention Graph**:
  - Implemented QK RMSNorm (`attn_q_norm`, `attn_k_norm`) and post-norm (`post_attention_norm`, `post_ffw_norm`) evaluation in `models/llama.cpp` and `models/llama-iswa.cpp`.
  - Added native gated attention evaluation (`wqkv_gate` with sigmoid activation projection) to LLaMA forward graph.
  - Loaded `f_final_logit_softcapping` and `f_attention_scale` in `llama-model.cpp` and applied tanh softcapping in `models/llama.cpp`, resolving attention saturation loops.

---

### Version 1.3.4

- **Gemma-4 C++ Kernel & RoPE Alignment**:
  - Reclassified `LLM_TENSOR_ROPE_FREQS` as `LLM_TENSOR_LAYER_INPUT` in `llama-arch.cpp` and updated `gemma4.cpp` to load global `rope_freqs.weight` across all non-SWA layers, restoring correct positional embeddings.
  - Aligned Gemma-4 attention kernel, value vector RMSNorm (`Vcur = ggml_rms_norm(ctx0, Vcur, hparams.f_norm_rms_eps)`), LayerScale (`out_scale`), and attention scaling (`f_attention_scale = 1.0f`) with verified working reference (`gemma4-iswa.cpp`).
  - Corrected `per_layer_proj` tensor dimension ordering (`{n_embd_per_layer, n_embd}`) in `gemma4.cpp`, resolving `check_tensor_dims` crash on Gemma-4 E4B models.
  - Removed layer number suffix from non-repeating input layer tensor definitions (`per_layer_model_proj` and `per_layer_proj_norm`) in `gemma4.cpp`, resolving `input/output layer tensor used with a layer number` crash.
  - Registered `tokenizer_pre == "gemma4"` mapping to `LLAMA_VOCAB_PRE_TYPE_GEMMA4` in `llama-vocab.cpp`.
  - Added `il < swa_layers.size()` bounds check in `llama_hparams::is_swa` (`llama-hparams.cpp`), preventing `invalid vector subscript` assertions when loading models with differing SWA patterns or MTP assist models.
- **Native Gemma-4 MTP Assistant & Speculative Decoding**:
  - Added native architecture support for standalone MTP assistant models.
  - Implemented transparent KV fallback resolution (`find_gguf_key_compat`), dynamic `embedding_length_out` / `n_embd_backbone` projection mapping (`nextn.*` and `mtp.*`), automatic KV cache instantiation for standalone draft models, and contiguous view slicing for shared attention keys.
- **Muse Glimmer Native Architecture Mapping & Auxiliary Tensor Tolerance**:
  - Added `"muse-glimmer"` and `"muse_glimmer"` string lookup mappings directly to `llm_arch_from_string` in `llama-arch.cpp`.
  - Updated `llama_model_loader::done_getting_tensors()` in `llama-model-loader.cpp` to tolerate models containing auxiliary/post-norm tensors (`n_created < n_tensors`) without failing on tensor count assertions.
- **NVIDIA Nemotron 3.5 Lightning Hybrid SSM/MoE & Partial RoPE**:
  - Added hybrid Mamba2 SSM + MoE auto-detection in `llama-model-loader.cpp` when models are exported under architecture label `"llama"`.
  - Added transparent key fallback (`llama.*` -> `nemotron_h_moe.*`) for hyperparameters and array keys.
  - Relaxed strict `n_rot == n_embd_head_k` equality checks in `llama-model.cpp`, `models/llama.cpp`, and `models/llama-iswa.cpp` to support partial rotary dimensions (`n_rot: 84` with head size `128`).
- **UI Drag-and-Drop Hook Guard**:
  - Added null and attribute check (`windnd is not None and hasattr(windnd, "hook_dropfiles")`) in `main.py`, preventing startup exceptions on systems without active drag-and-drop extensions.

---

### Version 1.3.3

- **DRY Sampler Ctypes ABI Fix**:
  - Fixed memory alignment corruption in sampler chain by adding `n_ctx_train` (`ctypes.c_int32`) to `llama_sampler_init_dry` signature in `llama_cpp.py` and passing `llama_model_n_ctx_train(model.model)` in `_internals.py`.
- **Penalties Sampler ABI Fix**:
  - Fixed ABI signature mismatch for `llama_sampler_init_penalties` in `llama_cpp.py` and `_internals.py` by removing obsolete leading `n_vocab` argument, eliminating infinite single-token repeat spam (`1111...`, `IIII...`).
- **Context Params Struct Alignment**:
  - Aligned Python `llama_context_params` `_fields_` with upstream `llama.h`. Removed obsolete `n_outputs_max`/`ctx_other` fields and inserted missing `ctx_type`, resolving memory offset corruption and `"Unsupported ctx type"` failures.
- **Ctypes Dynamic Symbol Resolution & Safe Deallocator**:
  - Wrapped `getattr(lib, name)` in `_ctypes_extensions.py` within `llama_cpp` with exception handling for missing/optional exported symbols, preventing fatal `AttributeError` import crashes on customized `llama.cpp` builds.
  - Added safe attribute guards to `LlamaModel.close()` in `_internals.py` to prevent deallocator crashes during cleanup of partially initialized models.

---

### Version 1.3.2

- **Gemma-4 Thought Channel & Clean Answer Delivery**:
  - Verified thought channel extraction and separation (`<|channel>thought...<channel|>`) routing reasoning steps into the UI Thought Log and final answers (`final_answer`) directly to the active Chat tab with zero tag bleed.
  - Added `r'<\|?turn\|?>'` across all structural tag stripping patterns in `main.py`.
- **Native Embedded Jinja Template Integration**:
  - Unified chat generation and Deep Cook pipelines in `main.py` through `self.model.create_chat_completion(...)`.
  - Eliminated manual raw string token concatenation and `<|think|>` system pollution, allowing models to use their native GGUF embedded Jinja template (`tokenizer.chat_template`).
- **Programmatic Tool Calling (PTC) & Clean Stubs (arXiv:2608.06370v1)**:
  - Transitioned tool declarations from verbose Gemma pseudo-JSON tags to typed Python stubs via `get_python_stubs()` in `System/tool_registry.py`.
  - Upgraded `_run_tool_loop` and `_generation_worker` in `main.py` to parse and execute Python function calls with full post-inference tag sanitization.
- **Sampler Parameter Stabilization in `params.json`**:
  - Reset sampler penalties to recommended baseline (`repeat_penalty: 1.0`, `presence_penalty: 0.0`, `frequency_penalty: 0.0`, `temperature: 0.8`, `min_p: 0.05`) in `System/params.json`.
  - Removed harmful `+1.0` logit bias injection from `main.py`.
  - Updated `load_params()` to auto-populate `params.json` on model load.
- **KV Cache Memory Reset & Format Restriction**:
  - Fixed state leakage where previous session tokens remained in VRAM by enforcing clean sequence reset (`seq_id = -1`) in `_internals.py`.
  - Restricted KV cache format options strictly to verified universal formats (`fp16`, `q8_0`, `q4_0`), purging broken/deprecated formats (`q5_1`, `turbo3_tcq`, etc.).
- **Speculative Drafting Safety & Drafter Auto-Discovery**:
  - Set speculative drafting to default off (`speculative_drafting: false`) with live tier reload upon toggle in Settings UI.
  - Removed silent `LlamaPromptLookupDecoding` fallback in `main.py` when no assistant model is loaded.
  - Added automatic detection for `dflash` and `drafter` keyword filenames in `main.py`.
- **Vision Projector Guard**:
  - Prevented `Llava15ChatHandler` from attaching to `self.model.chat_handler` during non-multimodal text inference, preventing text context corruption.

---

### Version 1.3.1

- **CUDA 13.3+ MSVC Toolchain Auto-Discovery**:
  - Integrated `get_msvc_env()` to auto-discover and load Visual Studio MSVC environment (`vcvarsall.bat x64`) across `setup.py` and `SETUPfile.py`.
  - Sanitized PATH by stripping conflicting MinGW/w64devkit compilers and legacy CUDA versions.
- **Fast Parallel CUDA Compilation & Native GPU Auto-Detection**:
  - Optimized build pipeline by auto-detecting local GPU compute capability (`nvidia-smi`) and setting `CMAKE_BUILD_PARALLEL_LEVEL` to all available CPU threads with live verbose progress.
- **Runtime Library Synchronization**:
  - Updated `setup.py` to automatically deploy all 12 compiled DLLs and libraries directly to `.venv\Lib\site-packages\llama_cpp\lib` post-build.
- **Setup Orchestrator & Deployment Separation**:
  - Separated developer personal setup (`setup.py`, git-ignored) from user-facing deployment (`SETUPfile.py`, git-tracked) with 4-pass self-correcting fallback installation loop.
- **TurboVec 3-Way Mode Toggle**:
  - Added 3-way control (`on`, `fallback`, `off`) for the TurboVec history indexing subsystem in `settings_ui.py` and `kv_manager.py`, allowing bypass of heavy PyTorch/transformers dependencies in fallback mode.
- **Dynamic CPU Thread Allocation**:
  - Added `HardwareProfile.get_optimal_threads()` to calculate thread counts dynamically based on physical/logical core counts, replacing hardcoded thread counts across model loaders.

---

### Version 1.3.0 [Stable] [1.5.3]

- **Markdown Engine Optimization**:
  - Refactored `_apply_markdown` to run formatting steps iteratively instead of recursively, optimizing table parsing and math tag rendering to eliminate UI thread pauses.
- **Thought Budget Recovery**:
  - Added `budget_recovery_mode` setting (`off`, `respond`, `wrapup`, `autocont`) with automated synthesis pass when generation hits token budget within reasoning blocks.
- **Post-Generation RLHF Feedback**:
  - Embedded 👍/👎 feedback buttons into chat message outputs, saving user ratings to `System/rlhf_logs.json` and integrating stats into DMN backbone memory.
- **Self-Analysis Feature**:
  - Added "Self-Analysis" status button in Backend Logs header that generates a live configuration status report in the chat window.
- **Legacy PC Hardware & CUDA Setup Auto-Gathering & Upgrades**:
  - Added pre-flight Python bitness/version/RAM checks, CPU AVX/AVX2 capability scans, and CUDA Toolkit / Compute Capability checks to `setup.py`.
  - Implemented `activate_local_venv()` for automatic workspace `.venv` detection with `--global` support for targeting system Python environments, and `gather_missing_tools()` to automatically download, locate, and PATH-inject missing build tools (`cmake`, `ninja`, `git`, `nvcc`, `MSVC`).
  - Configured universal PTX compilation range (`sm_50` through `sm_90+`) to ensure zero-recompile runtime portability on older/other GPUs. Resolved pip file-locking (`WinError 5`) on satisfied requirements and added non-interactive `--rebuild` CLI automation.

---

### Version 1.2.2

- **MTP Assistant Search**: Added `MTP` keyword matching to MTP assistant model auto-detection.
- **Avatar Aspect Ratio Scaling**: Preserved image aspect ratios when resizing avatar icons (`_fit_image_aspect`).
- **Settings UI Headers**: Titled Engines section (`Text/Inline Engines`).
- **System Monitor Graph Mode**: Fixed system monitor graph vs line mode formatting and display updates.
- **UI Persona Controls**: Set Level 7 to fill slider position 6 directly when Level 6 is hidden.
- **Loading Splash Notification**: Added pre-start message (`Loading... please wait. This'll only take a minute or two.`).
- **History & Chat Cleanup**: Prevented old history messages from popping up in active chat during model loads by keeping active chat fresh on model swap and preserving history archive in Archive tab. Fixed prompt positioning bugs on pending prompt submission.
- **Bidirectional Slider Trap**: Fixed persona slider jumping logic so sliding downwards from level 7 past hidden level 6 correctly lands on level 5.
- **Telemetry Enhancements**: Added `root\LibreHardwareMonitor` namespace queries for CPU Temperature and CPU Power telemetries in addition to `OpenHardwareMonitor` and WMI fallbacks.
- **Git Ignore Hardening**: Added recursive `**/[dD]esktop.ini` and `**/Thumbs.db` pattern rules to `.gitignore`.

---

### Version 1.2.1

- **Avatar Visual States & Transitions**: Mapped pre-UI startup splash to `The_Wise_Listener`, generation error states to `sorry_serenity` (`apologetic`), prefill phase to `Meditating_Serenity`, response generation to `explain_wise`, and Level 7 persona to `transcendent_serenity`. Configured 3-second transition from `serenity_greeting` to persona idle images, added DMN Timeout setting (`min:sec` format in UI), and fixed model load `pending_task` timer override edge cases.
- **Verified MTP works**: Loaded lvl 7 with gemma-4-26b-a4b and saw a response roughly 5t/s faster.

---

### Version 1.2.0

- **GGUF KV Cache Benchmark**: Integrated live KV cache memory benchmark on model load (calculates FP16 baseline vs active quantized bit-width memory, tokens/sec speedup ratio, and MB saved).
- **Deep Cook Vision Pipeline**: Wired image routing to `vision_multimodal` and added `vision_deep` pending task execution post-model swap.
- **Tool Parsing Overhaul**: Expanded tool call regex parsing in `_generation_worker_deep_cook` and `_run_tool_loop` to support `<execute_tool>`, `<executetool>`, `action:`, and normalized `readfile` mapping to `read_file`.
- **Thought Channel & Prompt Hygiene**: Customized system prompt constraints and prefill handling for Gemma and Diffusion architectures to prevent invalid `<think>` tag insertions; added fallback extraction when LaTeX cleaning strips response text.
- **UI & Controls**: Preserved Level 7 persona slider availability when Live diffusion models are active. Deferred History Archive menu rendering so initial button state accurately displays "Edit". Added dump icon next to backend log slider to clear active log view.
- **Updated gemma-4 chat templates** to the july release, boasting improved benchmark scores, tool call handling, and thought handling.

---

### Version 1.1.0

- **System Monitoring**: Fixed Shared VRAM to show `[usage / total GB]`. Added CPU Temp and CPU Power usage. Replaced disk usage with total VRAM use (Dedicated + Shared) and aligned items evenly. Added a setting to toggle between graph vs line for each system monitor item.
- **Grounding & Relevancy**: Added filename imports for image and document grounding. Included time grounding in relevancy.
- **Avatar Updates**: Made the Serenity avatar more intuitive. Added states like `The_Wise_Listener` for startup, `sorry_serenity` for failed generation, and incorporated `explain_direct` and `explain_wise` based on levels. Preserved `subdued_serenity` for model loading.
- **UI & Chat Interface**: Ensured the original prompt is always visible above thoughts and response, including in ghost mode. Fixed an issue where 'Serenity:' appeared instead of 'Cecilia:'. Cleaned up markdown formatting and optimized handling for tables and math. Added an inline markdown setting.
- **Settings Reorganization**: Moved engines to the top. Grouped dynamic, speculative, and ghost checkboxes. Doubled available templating saves and added a thinking checkbox.
- **New Modes**: Added a new Debate Mode where models are pitted against each other (e.g., 'Cecilia vs The Transcendent One'). Added a "Benchmark?" setting to toggle the loading benchmark.
- **Backend & Caching**: Localized TEMP/TMP and CUDA compiler cache paths to the workspace to bypass Windows security policy blocks. Ensured all subprocess backends (MSVC, CMake, Pip, PyTorch, Triton) respect the localized variables.
- **Models**: Mapped MOE router sizes.
- **Fixes**: Resolved licensing issues and added credits.

### Version 1.0.0-alpha.1 - 2026-03-10
**Added**:
- Initial 5-level prototype app for local AI inference.
- GPU offload layer slider for CUDA-enabled hardware.
- Standalone Tkinter chat user interface.

### Legacy Release (v1.0.0 - ye_olde_serenity)

- **Tkinter Control Panel**: Simple desktop GUI for local chatbot operation.
- **Persona Levels**: Introduced five levels of response complexity and formatting.
- **Model Tiers**: Initial support for low, mid, high, and secret tiers using Gemma-3n-E4B-it.
- **GPU Optimization**: Turbo Mode (+3 GPU layers) and Lite Mode (CPU-only execution).
- **History Compression**: Integrated zlib compression for chat history logs.
- **Widget Logging**: Redirected stderr/stdout logs to the UI control panel.
