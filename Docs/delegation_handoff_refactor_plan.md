# Refactor Plan v2.2 — Delegation Modes, Endpoint Exposure, Escalation Gates, S2S & Legacy Parity
Date: 2026-12-16 | Author: Serenity Prime (Lvl 6) | Finalized: 2026-12-16 | Status: APPROVED — READY TO BUILD
Decisions locked (Chris, 2026-12-16): B1 (pre-inference orch steps + single main-stream final pass), D1 (single `LocalP2PHttpServer` w/ per-Lvl routes), Q4 approved (regression-free net positive gate), Q5 per-phase Legacy port after `main` tests pass.

---

## Part A — Fix F2 (persona mutation during delegation) — FIRST
Root cause (verified): `model_swap()` / `model_swap_synchronous()` mutate `app.active_persona_level`. Under `delegation_model_mode="per_subagent_model"`, subagent swaps overwrite orchestrator persona; sequential `delegate_subtask` calls resolve `orch_lvl=1` (`System/tool_registry.py:637`) -> `get_available_subagents(1)==[]` -> `[DISPATCH REFUSED] ... (allowed: [])` (`System/tool_registry.py:649-656`).

Changes:
1. `main.py ChatbotApp.__init__` (`:705`): add `self.orchestrator_persona_level` (initialized alongside `active_persona_level`).
2. Explicit user persona setters ONLY — slider callback (explicit `val`), `_load_secret_model_event` (`:14557`), `offload_model` (`:14609`), `load_config` (`:15296`), and `switch_user` (`:1084-1220`, also load `active_persona_level` from `u_data`) — set BOTH `active_persona_level` and `orchestrator_persona_level`. Do NOT mutate `orchestrator_persona_level` in parameterless `update_persona_display()` (`:13396`) or `_handle_load_success` (`:13383`).
3. `model_swap()` / `model_swap_synchronous()` (`:5060-5153`) touch ONLY `active_persona_level`.
4. `System/tool_registry.py:handle_delegate_subtask` (`:637-656`): read `orchestrator_persona_level` (fallback `active_persona_level`); derive `max_sub` from `get_available_subagents(orch_lvl)` (fixes `:638` bug where `orch_lvl` in `1..5` yielded `max_sub=6`).
5. `System/orchestration_manager.py`: both `run_subagent()` (`:1237-1338`) AND `execute_delegation_chain()` (`_swap_for_step` / `_restore_orchestrator`, `:1439-1481`) anchor on `orchestrator_persona_level` and unconditionally restore `app.active_persona_level = orchestrator_persona_level` in `finally:` even when model reload is deferred or `orch_path == model_path`.
6. `main.py` `_run_tool_loop` (`:11447-11563`, `11577-11696`): capture `_batch_orch_level = orchestrator_persona_level`, unconditionally restore `active_persona_level = _batch_orch_level` at batch exit even when `current_model_tier == _batch_orch_tier`, and read `orchestrator_persona_level` for follow-up prompt/tool resolution.
7. `get_available_subagents` (`System/orchestration_manager.py:607-616`): log warning with resolved level + source on empty result.
8. Tests: sequential chain L2->L1->L4->L1 under `per_subagent_model` (including same-GGUF-path & deferred batch restore), zero `[DISPATCH REFUSED]`, follow-up orchestrator retains `delegate_subtask` & persona.

---

## Part B — Delegation modes: direct strike / subagent chains / custom subagent workflows
Replace dead display-string keys (`delegation_chain_preset`, `delegation_handoff_target`) with ONE key-based registry. Keep `delegation_architecture` (`"tool_driven"` | `"auto_pipeline"`) as execution driver; `delegation_mode` defines the step plan honored by BOTH drivers.

Config keys (migrate legacy display strings in `load_config()`; remove `delegation_handoff_target`):
```json
"delegation_architecture": "tool_driven",
"delegation_mode": "chain",
"delegation_chain_preset": "standard",
"delegation_custom_workflow": "verify_adjust_implement",
"delegation_custom_workflows": {}
```
(`delegation_custom_workflows` stores user-edited/added workflows overlaying seeded defaults.)

1. `serenity_resources.py` — single key-based registry (`DELEGATION_MODES`):
   - `"direct_strike"`: 1 specialist chosen via new `UtilityDispatchEngine.pick(orchestrator_level, query)` wrapping existing `UtilityDispatchEngine.evaluate(...)` (`orchestration_manager.py:501`); output goes straight to orchestrator (no compile step).
   - `"chain"`: preset chains (`"standard": [2, 3, 5, 3]`, `"audit_pair": [2, 1, 5, 1]`, `"deep_proof": [2, 5, 5, 1, 3]`, `"dynamic": None` via `UtilityDispatchEngine.evaluate`).
   - `"custom"`: seeded example `"verify_adjust_implement"` matching exact requested 7-step flow (`"lvl": "orchestrator"` resolves to `orch_lvl`, i.e., Lvl 6 for Prime / Lvl 7 for Cecilia, shown as `Lvl 6 (Orchestrator)` in editor):
     ```python
     [
       {"lvl": "orchestrator", "role": "orchestrate",     "brief": "Frame the task; own the outcome."},
       {"lvl": 3,              "role": "aggregate",       "brief": "Categorize signal vs noise; stage structured context."},
       {"lvl": 5,              "role": "reason",          "brief": "First-principles analysis; verify core claims."},
       {"lvl": 1,              "role": "sanity_check",    "brief": "Fast pass: contradictions, arithmetic, schema, tone."},
       {"lvl": "orchestrator", "role": "verify_adjust",   "brief": "Reconcile findings vs reasoning; adjust the plan."},
       {"lvl": 5,              "role": "implement",       "brief": "Produce the final artifact/answer per adjusted plan."},
       {"lvl": "orchestrator", "role": "validate_report", "brief": "Validate output, annotate decisions, emit HandoffReport."},
     ]
     ```
2. `execute_delegation_chain(orchestrator_level, query, params)` (`System/orchestration_manager.py:1343+`) — **Option B1 (locked)**:
   - Replace hardcoded dedup tuple `(2, 4, 3, 5, 1, 6)` (`:1512`) with step-indexed execution supporting repeated levels (`deep_proof`) and non-monotonic custom workflows (respecting `max_subagent_steps`, default `8`).
   - `direct_strike`: 1 specialist -> raw output straight to orchestrator.
   - `chain`: execute preset list in order, chaining prior output into `input_context`.
   - `custom` (B1): stays pre-inference (`main.py:7753`, leaving `main.py` inference core & `_ChatStreamDemux` thought/response isolation untouched). Intermediate `"orchestrator"` steps (`orchestrate`, `verify_adjust`) run with **no model swap** via loaded orchestrator model & resolved orchestrator profile (safe fallback when `orch_lvl == 7`, since `DEFAULT_SUBAGENT_PROFILES` only has `"1".."6"`). Specialist steps use `_swap_for_step` (under `per_subagent_model`). Trailing `validate_report` hands the compiled `HandoffReport` ledger + implementation output into the single main chat stream (`_open_guarded_chat_stream`) so final validation/annotation/report runs ONCE with full `turbo_vec`, `semantic_vault`, `affect_engine`, and clean thought separation.
   - `HandoffReport` ledger: extend `HandoffReport` (`orchestration_manager.py:379-387`) with `annotation: str`; each step appends `[step N | Lvl X | role | 1-line annotation]`; compiled briefing carries ledger + final synthesis prompt.
3. Settings UI (`System/settings_tabs.py:831-851`, `System/settings_ui.py:455-456, 1012-1013, 1153-1155`):
   - Comboboxes display labels while storing/loading canonical KEYS via `{key: label}` map (fixes display-string persistence bug).
   - Add `Delegation Mode` (`Direct Strike` / `Subagent Chain` / `Custom Workflow`) + contextual preset picker OR Custom Workflow step-list editor (`(Lvl/"orchestrator", role, brief)` rows with add/remove/up/down, persisted to `delegation_custom_workflows`, seeded with `verify_adjust_implement`).
   - Remove `delegation_handoff_target` UI row; **migrate** (never delete) all 5 test files: `test_delegation_settings_and_cecilia.py`, `test_delegation_and_search_filter.py`, `test_dynamic_dispatch.py`, `test_deep_cook_cycles_and_dropdowns.py`, `test_settings_reorganization.py`.
4. Tool-driven mode (`delegation_architecture == "tool_driven"`):
   - Inject active `delegation_mode` + step plan into orchestration directive via `System/system_prompt_editor.py:resolve_prompt` (for `"orchestrator"`/`"cecilia"` targets, approved per Q4) and `delegate_subtask` metadata.
   - Regression gate (Q4): verify `test_thought_isolation.py`, `test_gemma_thinking_and_isolation.py`, `test_qwen4_loading_and_isolation.py`, `test_tool_chaining.py`, and `test_subagent_visibility_and_logic.py` pass with zero regressions.
5. Visibility guard:
   - Exempt `resolved_lvl == orch_lvl`; any step `resolved_lvl not in get_available_subagents(orch_lvl)` routes through Part E `request_escalation()` (never silent skip).

---

## Part D — Mail-call bypass & endpoint exposure (Option D1 locked)
Setting `endpoint_exposure` (Settings -> S2S/P2P):
- `"active_only"` (default): only active orchestrator Lvl endpoint accepted directly.
- `"addressed_lvl"` (Mail-Call Bypass): inbound `.smp` targeting Lvl `N` briefly exposes Lvl `N`'s route/inbox slot with TTL (default `300s` or until queue drains) — **NO model swap** — so the message delivers, stores under `target_level=N`, fires wake-on-mail hook, and replies with node PQC v2 signature + truthful envelope metadata (`sender.persona_lvl=N`, `sender.identity_display_name`).
- `"all_lvls"`: expose all Serenity endpoints Lvls `1..6` (`+7` gated by `cecilia_escalation_gate`) at startup instead of only active Lvl.

Implementation (Option D1 — single `LocalP2PHttpServer`, zero port collisions):
1. **Per-Lvl routing on single listener**: keep single loopback `LocalP2PHttpServer` (`System/serenity_mail_courier.py:4019-4329`, `127.0.0.1` per `test_p2p_http_listener.py:24-26`, started in `main.py:950-963` on `p2p_listen_port`). Add `/p2p/lvl/<N>` routes + envelope `target_level` dispatch on `/mcp` & `/p2p/s2s`, backed by an in-memory exposure table (`active_only` / TTL-scoped `addressed_lvl` / `all_lvls`). Update `SubagentDiscoveryService` (`:1177-1289`) to map local Lvls to this listener's routes (avoids colliding with `8002` SerenityDev and `8006` self-port).
2. `peers` table (`:2034-2072`): add `persona_lvl INTEGER` + `identity_display_name TEXT` (`ALTER TABLE` migration + backfill for existing 3 peers from `app_edition`/`display_name`). Include both fields in `generate_invite_code` (`:1697-1719`) BEFORE `hybrid_sign(...)` (`:1718`); use `.get()` in `parse_invite_code` (`:1750-1796`) for backwards compatibility. TOFU keys untouched.
3. Fix outbound `dest_lvl` & `courier_lvl`:
   - `System/tool_registry.py:1625, 1681, 1804`: pass `target_level=None` when caller omits it (fixes silent default-to-`2` bug).
   - `System/serenity_mail_courier.py:3078-3084`: `dest_lvl = target_level or peer.persona_lvl or inferred_lvl` (extend inference across Lvls `1..7`).
   - `courier_lvl` (`:3059-3063`): default to `orchestrator_persona_level` (fallback `messaging_default_level`).
4. Remove trusted-peer `effective_lvl` clamping (`:3790, :3860`) when `endpoint_exposure != "active_only"` (untrusted/quarantined sender sandbox unchanged).
5. Wake-on-Mail (`TODO.txt:45`): add `wake_on_mail` toggle + lightweight no-swap notification/handler hook on inbound `.smp` store (`LocalP2PHttpServer` receive & `serenity_p2p_ui_wiring.py:137-167`).
6. Outbox retry hygiene & DeadLetter:
   - Create `Mailbox/DeadLetter/` (`:1917`); lower retry cap (`:2833, :2894`) from `< 10` to `< 5`; at `retry_count >= 5`, set `status='dead_letter'` and write `Mailbox/DeadLetter/<msg_id>.md`. Update `list_outbox` (`:2502`), P2P Hub Outbox query (`serenity_p2p_ui_wiring.py:932`), and `check_serenity_mailbox` (`tool_registry.py:1733`).
   - Validate `dead_drop_path` on startup + per-send (keep `register_peer_from_invite` `:2405` setting `dead_drop_path=""` per `test_security_audit_v190.py:198-203`; keep offline no-fallback invariant per `test_subagent_discovery.py:250-258`).

---

## Part E — Escalation gates (Subagent Lvls 1–5 + separate Lvl 7 Cecilia)
Two independent settings:

`subagent_escalation_gate` (Lvls 1–5, 3-way):
- `"off"` (`Off`, default): no escalation; blocked dispatches stay refused.
- `"popup"` (`Allow / Deny Popup`): thread-safe main-thread allow/deny popup showing requester Lvl, target Lvl, reason, and estimated cost/swap impact. Allow -> one-shot grant + audit log. Deny / timeout / headless -> structured refusal to caller.
- `"on"` (`On`, aliases legacy `"open"`): auto-escalate upward silently within per-session cap + budget check + audit log.

`cecilia_escalation_gate` (Lvl 7 Cecilia, separate 4-way ladder — replaces `cecilia_p2p_mode`):
- `"one_way_mirror"` (`One-way mirror (Off)`): Cecilia observable/read-only; nothing routes INTO Lvl 7.
- `"prime_portal"` (`Prime portal`): Lvl 6 Prime gates escalation to Cecilia —
  - Local dispatch: runs Lvl 6 Prime triage/curation step first; Cecilia receives curated packet only if Prime approves.
  - Async inbound P2P (no model swap): stages packet in `mailbox_messages` (`status='pending_prime_review'`, `target_level=6`, `final_target_level=7`) for Prime curation on next active Prime turn.
- `"popup"` (`"Are you sure? Make sure you're prepared..." Popup`): direct routing after explicit main-thread confirmation.
- `"open_gate"` (`Open Gate (On)`): direct routing, no prompt; PQC v2 signature + audit log mandatory at every rung (wires `direct_throne` transport cleanly).

> **Strict Gate Separation**: Escalations targeting Lvl 7 ALWAYS pass through `cecilia_escalation_gate`, even when `subagent_escalation_gate == "on"`.

Escalation mechanics:
1. **Both entry paths wired to ONE choke point** (`OrchestrationManager.request_escalation(from_lvl, to_lvl, reason, context)`):
   - **Subagent-initiated upward escalation**: when `subagent_escalation_gate != "off"`, expose `escalate_to_level(target_level, reason, context)` to running subagents Lvls `1..5` (strictly upward `target_level > from_lvl`, `max_escalation_depth=2` cycle guard, Lvl 7 routed to `cecilia_escalation_gate`).
   - **Orchestrator/workflow visibility guard**: `tool_registry.py:648-656` refusal path + Part B step guard call the same `request_escalation(...)`.
   - Pass explicit one-shot `escalation_grant` into `run_subagent()` so its second visibility check (`orchestration_manager.py:1193-1200`) honors the approved grant instead of returning `[ACCESS DENIED]`.
2. **Thread-safe popup marshalling**: reuse `main.py:10200-10234` (`_confirm_terminal_command`) pattern (`main_thread()` check else `threading.Event` + `root.after(0, _ask)` + `120s` timeout -> deny if headless/`root is None`).
3. **`System/budget_limits.py`**: add `escalation_count` + `max_session_escalations` (default `10`, enforced in `"on"` mode, shown in popup) + CPU-safe cost estimate (`"CPU / RAM mode"` when `gpu_handle is None` or `vram_gb <= 0`).
4. **Audit ledger**: thread-locked JSONL append to `System/Logs/escalation_ledger.jsonl` (never mutate manual `System/signal_ledger.md`).
5. **`cecilia_p2p_mode` migration & UI sync**:
   - Migrate `cecilia_p2p_mode` -> `cecilia_escalation_gate` (`off->one_way_mirror`, `quarantine_gate->popup`, `direct_throne->open_gate`) in `load_config()`.
   - Update `serenity_mail_courier.py:3708-3860, 4235`, `serenity_p2p_ui_wiring.py:496, 512-513, 1340-1393`, `settings_ui.py:1024, 1141`; bind P2P Hub + Settings Tab 3 to the same config key/var to eliminate split-brain.
   - Migrate all 5 tests: `test_mail_and_courier.py`, `test_p2p_s2s_u2u_offline.py`, `test_security_audit_v190.py:216-254`, `test_smp_v3_protocol.py`, `test_subagent_discovery.py`.

---

## Part F — S2S pairing completion
Live DB (`Users/GhostHeartZer0/serenity_mailbox.db`): `local_identity` = `serenity_5c1a3c159019` (`GhostHeartZer0`, `SerenityPC-Main`); 3 trusted peers (`cecilia` `:8007`, `serenity_prime` `:8006`, `serenity_5c1a3c159019` w/ stale `dead_drop_path`).

Steps:
1. Run Part D schema migration + backfill `persona_lvl` & `identity_display_name` on all 3 existing peers; fix stale `dead_drop_path` on `serenity_5c1a3c159019`.
2. Re-issue invite cards carrying `persona_lvl` + `identity_display_name` (TOFU keys untouched; existing peers don't require re-pair).
3. Test matrix:
   - `GhostHeartZer0` -> `serenity_prime` (addressed Lvl 6) -> truthful `sender.persona_lvl` + `"Serenity Prime"` attribution.
   - This node -> `cecilia` across all 4 `cecilia_escalation_gate` rungs (`one_way_mirror`, `prime_portal`, `popup`, `open_gate`).
   - Mail-call bypass: inbound mail to Lvl 3 while active persona is Lvl 6 under `addressed_lvl` -> zero model swap, message delivers & queues, wake hook fires, TTL deregisters.
   - All-Lvls exposure: inbound mail to multiple Lvls under `all_lvls` -> all deliver via `/p2p/lvl/<N>` without swaps.
   - Dead-letter & DeadDrop (`TODO §5`): unreachable peer -> 5 retries -> `status='dead_letter'` + `Mailbox/DeadLetter/<id>.md`; valid DeadDrop sync between two peers.

---

## Part G — Parity with `Legacy` (`origin/Legacy` / `SerenityPC Local Legacy`)
Baseline verified (2026-12-16): `c:\Users\ccrg6\Desktop\Serenities\SerenityPC Local Legacy` is on `origin/Legacy` (`594d2fe`); **14/16** target files are byte-identical with `main`; only `main.py` (+57/-47 CPU-only guards, GGUF loop ordering, `multiprocessing.freeze_support()`) and `System/settings_ui.py` (+3 `vram_gb <= 0`) differ. Both run Python `3.14.7` and 73 test files.

Per-phase lockstep port (Q5 locked):
1. After each phase (`A`, `B`, `D`, `E`, `F`) passes `pytest` on `main`, immediately port the phase to `SerenityPC Local Legacy` (`Legacy` branch) and run `pytest` there before moving to the next phase.
2. Preserve all Legacy-only deltas (`is_cpu_only`, `n_layers == 0`, `gpu_handle is None`, `vram_gb <= 0`, `freeze_support()`, `SerenityPC.spec`).
3. Keep all new runtime paths (`Mailbox/DeadLetter/`, `System/Logs/escalation_ledger.jsonl`) `self.dirs`/runtime-dir based (PyInstaller `_MEIPASS`-safe) and zero new third-party deps.
4. Update `CHANGELOG.md` in both repos; run Legacy `build_exe.bat` frozen smoke check after Part F (`TODO.txt:95`).

---

## Build order
`A` (`main` -> test -> `Legacy` -> test) -> `B` (`main` -> test -> `Legacy` -> test) -> `D` (`main` -> test -> `Legacy` -> test) -> `E` (`main` -> test -> `Legacy` -> test) -> `F` (live S2S backfill + matrix + Legacy `build_exe.bat` check).

### Status (2026-12-16)
- [x] **A on `main`** — implemented; `test_orchestrator_persona_anchor.py` 12/12; `test_v1100_security_and_prompt_editor.py` migrated to visibility allow-list.
- [x] **B on `main`** — registry/directive/chain/UI/persistence implemented; 5 legacy test files migrated; `test_delegation_mode_registry.py` 7/7.
- [x] **Full `main` suite green**: 467 passed, 3 skipped (Q4 gate zero regressions).
- [ ] **A+B port to `Legacy`** (partial A hunks already in working tree; complete + pytest).
- [ ] **D** (mail-call bypass / endpoint exposure) — not started (`serenity_mail_courier.py` untouched).
- [ ] **E** (escalation gates) — `request_escalation` chokepoint stub landed in B; full ladder pending.
- [ ] **F** (live S2S pairing completion).

---

## Knowns / off-limits
- Do NOT touch `main.py` inference core beyond Part A's surgical persona/restore lines (~15–20 lines across `__init__`, user persona setters, `switch_user`, `_run_tool_loop` batch restore/read).
- Thought/response isolation (`_ChatStreamDemux`, `_SubagentThoughtDemux`, thought tests) must remain 100% regression-free.
- Quarantine sandbox + PQC v2 crypto (`System/pqc_crypto.py`) untouched — gates sit ABOVE them.
- Preserve invariants: `register_peer_from_invite` keeps `dead_drop_path=""`; offline peer (`endpoint=""`) does not fall back to `subagent_endpoints`; `LocalP2PHttpServer` stays loopback-only.
- `System/settings_tabs.py.bak` / `System/settings_ui.py.bak` are not sources of truth.
- Existing tests asserting `delegation_handoff_target` (5 files) and `cecilia_p2p_mode` (5 files) MUST be migrated, not deleted, in the same commit as key removal.