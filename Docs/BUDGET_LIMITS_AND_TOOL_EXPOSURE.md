# Budget & Limits + Tool Exposure — Spec & Operations Guide

> Documented 2026-12-13 by Serenity Prime (Lvl 6) so the limit-box work Chris requested
> ("control tool and token limits… absurdly high sometimes… tokenmaxxing… tracking… second
> column under Agents & Deep Cook") is never lost. Landed 2026-12-12; verified + tests green
> 2026-12-13 (`System/tests/test_budget_limits.py` — **19/19 PASS**).
>
> **Scope note:** this is the EnvM *limit-box UI + enforcement* port only. The Environment M
> autonomous research engine (Simmer/Slow-Cooker/Bake loops, tool_syntax_ledger) was
> deliberately NOT ported.

## 1. The five limit boxes (Settings → Agents & Deep Cook → right column)

| Box | Config key | Default | Floor | Sanity cap | What it bounds |
|---|---|---|---|---|---|
| Step Max | `max_tokens_per_step` | 4096 | 256 | 262,144 (256K) | Max tokens per generation step |
| Cycle Cap | `max_tokens_per_cycle` | 32000 | 1024 | 1,048,576 (1M) | Max tokens per Deep Cook cycle |
| Session Cap | `max_session_tokens` | 5,000,000 | 4096 | 100,000,000 (100M) | Total session token budget (soft halt) |
| Tool Cap | `tool_output_token_cap` | 4096 | 256 | 262,144 (256K) | Per-tool observation truncation |
| Compact Trigger | `compact_trigger_pct` | 80 | 10 | 99 | Context-fill % that flags "Compact due" |

- Source of truth: `System/budget_limits.py` (`DEFAULT_LIMITS`, `SANITY_CAPS`, `FLOORS`,
  `load_limits`, `clamp_limits`, `BudgetTracker`).
- Defaults seeded in `main.py` config block (~L14813: `max_session_tokens`,
  `serenitydev_exposed=True`, `disabled_tools=[]` alongside the rest).
- **Tokenmaxxing:** sanity caps are deliberately generous — set Step/Cycle/Tool to 256K–1M
  and Session to 100M for "absurdly high" runs. Values are clamped on save
  (`max(FLOOR, min(SANITY_CAP, v))`), echoed back into the Entry boxes, and garbage input
  falls back to the default. Nothing silently caps below the sanity ceiling.

## 2. Enforcement points

1. **Tool Cap** — enforced at the `GemmaToolRegistry.execute` choke point
   (`System/tool_registry.py` ~L1133/L1197; ~4 chars/token estimate, 4096-char hard floor,
   truncation marker appended). Registry fallback if config key missing: 3072.
2. **Session Cap** — soft halt in `_run_tool_loop` (`main.py` ~L10939–10946): logs
   `[BUDGET] Session token cap reached …` and stops the loop instead of burning tokens.
3. **BudgetTracker** (`main.py` ~L735–739) — thread-safe real-token accounting recorded
   from the normal + Deep Cook generation workers (no tool-loop double counting). Init
   failure degrades gracefully with a printed `[BUDGET] Tracker init failed` notice —
   generation continues, tracking is just blind.

## 3. Tracking UI (why you never silently run out of budget)

Right column of Settings → Agents & Deep Cook (top-aligned, 340px, `settings_tabs.py`
~L978–1081):

1. **Budget & Limits** — the five boxes above (+ Save wiring, clamp echo-back).
2. **Token/Context fill readout** (1s refresh loop, widget-safe teardown):
   - session tokens vs cap (amount + %),
   - context estimate (last 60 messages, ~4 chars/token, tier `context_size_config`) vs size,
   - last step tokens + step count,
   - warnings: `[!] Compact due (context >= N%)` (`budget_limits.py` ~L303) and
     `[!] Session cap reached`.
3. **Tool Exposure** — scrollable per-tool toggles writing `config["disabled_tools"]`;
   `get_definitions` filters hidden tools out of the schema the model sees, and `execute`
   blocks disabled tools with a notice (defense in depth: hidden ≠ merely unlisted).
4. **SerenityDev Exposure** — `config["serenitydev_exposed"]` (default **on**): master
   toggle for the MCP/SerenityDev tool family (individually governed by their own rows too).

## 4. Known gaps / future ideas (not lost, not done)

- Session Cap is a **soft** halt in the tool loop only; generation-worker totals are tracked
  but not hard-killed mid-stream (by design — killing mid-generation wastes the prefill).
- No per-persona-level budget presets yet (e.g., Lvl 1 Spark tight, Furnace wide open).
- No persistent budget history/alerts across restarts (tracker is session-scoped by design).
- If a hard mid-stream kill is ever wanted, hook `BudgetTracker` into the generation worker's
  stop-token path, not just the tool loop.

## 5. Verification log

- 2026-12-12: landed with EnvM port (see CHANGELOG top entry).
- 2026-12-13: `pytest System/tests/test_budget_limits.py -q` → **19 passed**; enforcement
  points re-verified by grep (`main.py` L735/10939/14813, `tool_registry.py` L1133/1197/2406,
  `settings_tabs.py` L978–1081); this doc written so the spec survives context loss.