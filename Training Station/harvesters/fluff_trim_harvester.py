"""Fluff-Trimmer Dataset Harvester for 420M SFT + GRPO training.

Pulls paired bloated-vs-trimmed examples from:
1. SemanticVault (`interaction_history` + `distilled_insights`)
2. RLHF logs (`System/rlhf_logs.json`)
3. Curated synthetic turns preserving code blocks, numbers, paths, and hard constraints.
4. Disjoint general-instruction replay examples (`general_replay`) + local weights QA
   to prevent unconditional brevity / early-EOS collapse on open-ended tasks.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from System.fluff_trimmer import StyleTransplanter, compute_retention_ratio, strip_thought_tags
except Exception:
    StyleTransplanter = None
    compute_retention_ratio = lambda s, c: 1.0
    strip_thought_tags = lambda t: (t or "").strip()


SYSTEM_TRIM_INSTRUCTION = (
    "Trim conversational pleasantries, filler, and hedging cleanly. "
    "Preserve EVERY number, code block, identifier, file path, and hard constraint verbatim."
)

_OPENERS = [
    "Certainly! I'd be happy to help you with that.",
    "Great question! Let me break that down for you clearly.",
    "Sure thing! Here is a helpful overview of what you need:",
    "Absolutely! Thanks for asking about this. Below are the details:",
    "Of course! I completely understand what you're looking for. Here you go:",
]

_CLOSERS = [
    "Hope this helps! Please let me know if you need anything else.",
    "Feel free to ask if you have any further questions or want more details!",
    "Let me know if there's anything else I can assist you with today!",
    "I hope that clears things up—don't hesitate to reach out anytime.",
]

_CORE_PAYLOADS: List[Dict[str, str]] = [
    {
        "clean": "Set `save_layernorms=False` in `dense_qlora_grpo.py`. Do NOT run `merge_and_unload()` on the 45-layer Gemma-3 420M upscale; export standalone `.lora.gguf` via `convert_lora_to_gguf.py`.",
        "fluff": "Certainly! I'd be very happy to help you configure your training run.\n\nBasically, you should make sure you set `save_layernorms=False` in `dense_qlora_grpo.py`. Also, as an important note, do NOT run `merge_and_unload()` on the 45-layer Gemma-3 420M upscale, and instead be sure to export standalone `.lora.gguf` via `convert_lora_to_gguf.py`.\n\nHope this helps! Let me know if you need anything else!",
    },
    {
        "clean": "Vault security check:\n```python\nif vault_manager.is_locked():\n    return []\n```\nMUST clear RAM via `TurboVecIndex.clear()` inside `VaultManager.lock()`.",
        "fluff": "Great question! Let me walk you through how we can enforce vault security cleanly in our codebase.\n\nFirst, take a look at this snippet:\n```python\nif vault_manager.is_locked():\n    return []\n```\nIn addition to that check, your code MUST clear RAM via `TurboVecIndex.clear()` inside `VaultManager.lock()` so nothing lingers.\n\nFeel free to ask if you need more help!",
    },
    {
        "clean": "Archive roots: `History/`, `Users/<profile>/`, and optional `S:/LLM/S Data`. Bound search excerpts to `max_chars=240`.",
        "fluff": "Of course! Here is a quick breakdown of the configured archive locations you asked about.\n\nThe archive roots include `History/`, `Users/<profile>/`, and optional `S:/LLM/S Data`. To keep logs clean, bound search excerpts to `max_chars=240`.\n\nLet me know if there's anything else I can assist you with!",
    },
    {
        "clean": "Wringer gate rules: `overall_delta >= 0.0`, `min_level_delta >= -0.2` across `lvl1`–`lvl7` + `carwash_test`, ZERO `<think>` or `<|content_thinking|>` leakage.",
        "fluff": "Sure thing! I'd be happy to explain the promotion criteria for the Wringer gate.\n\nTo pass promotion, require `overall_delta >= 0.0` and `min_level_delta >= -0.2` across `lvl1`–`lvl7` + `carwash_test`, along with ZERO `<think>` or `<|content_thinking|>` leakage.\n\nI hope this summary is useful to you!",
    },
    {
        "clean": "Gemma-3 420M params: 45 layers, `hidden_size=640`, `intermediate_size=2048`, `head_dim=256`, `sliding_window=512`, `rms_norm_eps=1e-6`.",
        "fluff": "Thanks for asking! Here are the exact architectural parameters for the model:\n\nGemma-3 420M params: 45 layers, `hidden_size=640`, `intermediate_size=2048`, `head_dim=256`, `sliding_window=512`, `rms_norm_eps=1e-6`.\n\nPlease don't hesitate to reach out if you have any more questions!",
    },
    {
        "clean": "Budget warning: server timeout is `12.5s`, max retries `3`, fallback port `8092`. NEVER bind to `0.0.0.0` unless explicitly requested.",
        "fluff": "Absolutely! Let me share those network configuration limits with you right away.\n\nBudget warning: server timeout is `12.5s`, max retries `3`, fallback port `8092`. Remember to NEVER bind to `0.0.0.0` unless explicitly requested.\n\nHope this helps clear things up!",
    },
    {
        "clean": "GGUF norm shift: subtract `1.0` in float32 from `*norm.weight` tensors before casting to `bfloat16` safetensors in `S:/LLM/M Data/Training_Isolated/gemma-3.1-420M-GHZdoctored-genshin`.",
        "fluff": "Great question! When reconstructing weights back to HuggingFace format, there is one really important detail to keep in mind.\n\nGGUF norm shift: subtract `1.0` in float32 from `*norm.weight` tensors before casting to `bfloat16` safetensors in `S:/LLM/M Data/Training_Isolated/gemma-3.1-420M-GHZdoctored-genshin`.\n\nLet me know if you want me to explain anything else!",
    },
    {
        "clean": "SQLite fix:\n```python\nwith sqlite3.connect(db_path, timeout=5.0) as conn:\n    conn.execute(\"PRAGMA journal_mode=WAL\")\n```\nCloses transaction cleanly before child helpers run.",
        "fluff": "Certainly! Database lock errors can be super frustrating, so let me break down the exact solution for you.\n\n```python\nwith sqlite3.connect(db_path, timeout=5.0) as conn:\n    conn.execute(\"PRAGMA journal_mode=WAL\")\n```\nThis closes transaction cleanly before child helpers run.\n\nHappy to help anytime—just ask if anything else comes up!",
    },
    {
        "clean": "Invoice #4821: Subtotal `$1,245.50`, tax `8.25%` (`$102.75`), total DUE `$1,348.25` by `2026-12-15`.",
        "fluff": "Sure thing! I reviewed the billing details carefully and summarized them below for your convenience.\n\nInvoice #4821: Subtotal `$1,245.50`, tax `8.25%` (`$102.75`), total DUE `$1,348.25` by `2026-12-15`.\n\nPlease let me know if you need help reviewing any other numbers!",
    },
    {
        "clean": "Run pytest:\n`pytest System/tests/test_vault_security.py System/tests/test_wringer_checkpointing.py -q`\nONLY report passing checks after final edits.",
        "fluff": "Of course! Here is the exact command you can run in your terminal to execute the test suite:\n\n`pytest System/tests/test_vault_security.py System/tests/test_wringer_checkpointing.py -q`\nAs a strict rule, ONLY report passing checks after final edits.\n\nHope that helps you verify everything smoothly!",
    },
    {
        "clean": "GRPO settings: `kl_beta=0.08`, `learning_rate=1.5e-5`, `max_seq_len=1024`, `max_completion_len=256`, `load_in_4bit=True`. Target compression `2.5x–4.0x` only while retention `>= 0.90`.",
        "fluff": "Certainly! Let's go over the recommended hyperparameters for your GRPO stage so you stay well within your 6GB VRAM budget.\n\nGRPO settings: `kl_beta=0.08`, `learning_rate=1.5e-5`, `max_seq_len=1024`, `max_completion_len=256`, `load_in_4bit=True`. Target compression `2.5x–4.0x` only while retention `>= 0.90`.\n\nFeel free to reach out if you'd like to tune these further!",
    },
    {
        "clean": "HTTP `POST /v1/chat/completions` timeout `2.0s`. Fallback: call `StyleTransplanter.clean_filler_phrases(text)` if endpoint returns non-200 or retention `< 0.85`.",
        "fluff": "Great question! Reliability is super important when running local microservices. Here is how the fallback logic works:\n\nHTTP `POST /v1/chat/completions` timeout `2.0s`. Fallback: call `StyleTransplanter.clean_filler_phrases(text)` if endpoint returns non-200 or retention `< 0.85`.\n\nHope this explanation was helpful!",
    },
    {
        "clean": "Git workflow: NEVER force-push `main`. Create branch `fix/archive-lock`, commit `System/kv_manager.py`, verify diff is clean.",
        "fluff": "Sure! Maintaining a clean repository history is always a great practice. Here are the key steps to follow:\n\nGit workflow: NEVER force-push `main`. Create branch `fix/archive-lock`, commit `System/kv_manager.py`, verify diff is clean.\n\nLet me know if you need help resolving any merge conflicts!",
    },
    {
        "clean": "Genshin cryo resonance: +15% CRIT Rate against Cryo-affected or Frozen enemies. Pair Shenhe E (`+15%` Skill/Burst DMG) with Ayaka Burst (20 ticks over `5.0s`).",
        "fluff": "Absolutely! Let me give you a quick tactical rundown of Cryo Resonance optimization in Genshin Impact.\n\nGenshin cryo resonance: +15% CRIT Rate against Cryo-affected or Frozen enemies. Pair Shenhe E (`+15%` Skill/Burst DMG) with Ayaka Burst (20 ticks over `5.0s`).\n\nHope this helps you clear Spiral Abyss faster!",
    },
    {
        "clean": "Required files:\n- `System/kv_manager.py`\n- `System/vault_manager.py`\n- `System/fluff_trimmer.py`\nDo NOT edit persona prompt tables without explicit approval.",
        "fluff": "I'd be glad to list the exact workspace files involved in this milestone for you!\n\nRequired files:\n- `System/kv_manager.py`\n- `System/vault_manager.py`\n- `System/fluff_trimmer.py`\nRemember: Do NOT edit persona prompt tables without explicit approval.\n\nPlease let me know if you want me to check anything else!",
    },
    {
        "clean": "Inspect `C:/Logs/worker.log` starting at offset `4096`. MUST close SQLite handle before `TemporaryDirectory.cleanup()` runs on Windows.",
        "fluff": "Great catch! Let me explain how to handle temporary database cleanup safely on Windows.\n\nInspect `C:/Logs/worker.log` starting at offset `4096`. MUST close SQLite handle before `TemporaryDirectory.cleanup()` runs on Windows.\n\nHope this helps!",
    },
]

_FILLER_TEMPLATES = [
    "To give you the most accurate and helpful response possible, I want to start by acknowledging your request.\n\n{core}\n\nTo summarize, the information above covers the key facts you asked about. Please let me know if you need anything else!",
    "{opener}\n\nWhen looking closely at this topic, there are a few important details worth keeping in mind before moving forward:\n\n{core}\n\n{closer}",
    "{opener}\n\nIn general, it's always a good idea to double-check the exact specifics. Here is what you need:\n{core}\n\nAll in all, following those exact points will ensure everything goes smoothly. {closer}",
]

# Disjoint general-instruction replay bank (zero overlap with test_bank.json or FLUFF_EROSION_PROBES)
_GENERAL_REPLAY_PAYLOADS: List[Dict[str, str]] = [
    {
        "prompt": "Help me structure a weekend camping trip for four beginners; include gear, food, and safety sections.",
        "response": "1. **Shelter & Sleep**: Tent rated for expected wind, ground tarp, sleeping pads, and temperature-appropriate sleeping bags.\n2. **Cooking & Water**: Portable stove, fuel canister, 4L water per person per day, water filter, and non-perishable meals.\n3. **Navigation & Safety**: Offline trail map, headlamp with spare batteries, first-aid kit, rain shell, and emergency whistle.\n4. **Camp Etiquette**: Store scented items away from tents and extinguish campfires cold before leaving.",
    },
    {
        "prompt": "Outline a focused 4-week study schedule for learning Linear Algebra from scratch.",
        "response": "1. **Week 1 (Vectors & Spaces)**: Vector operations, dot products, linear combinations, span, and linear independence.\n2. **Week 2 (Matrices & Systems)**: Gaussian elimination, matrix inverses, rank-nullity theorem, and LU decomposition.\n3. **Week 3 (Eigenvalues & Orthogonality)**: Determinants, eigenvalues/eigenvectors, Gram-Schmidt process, and orthogonal projections.\n4. **Week 4 (Decompositions)**: Singular Value Decomposition (SVD), PCA intuition, and solving least-squares problems.",
    },
    {
        "prompt": "How can I build a sustainable evening wind-down routine when working rotating late shifts?",
        "response": "Consistent cueing helps your circadian rhythm adjust even when clock hours shift. Anchor a 30-minute wind-down buffer after work: dim bright overhead lights, avoid heavy meals or caffeine in your final 4 hours awake, keep your bedroom cool and blackout-dark, and write down next-day tasks briefly so rumination does not carry into bed.",
    },
    {
        "prompt": "I feel burned out after finishing a huge solo software release and cannot seem to relax. What helps?",
        "response": "Post-sprint exhaustion is common when adrenaline drops suddenly after high-focus delivery. Give yourself explicit permission for low-cognitive recovery—step away from screens for walks or tactile hobbies, normalize a brief dip in motivation, and reconnect with friends without talking about work until your baseline energy returns.",
    },
    {
        "prompt": "Interpret what this journal reflection suggests emotionally: 'I walked through an empty train station where every clock ticked backwards, holding a suitcase that grew lighter with every step.'",
        "response": "Emotionally, the imagery points to transitioning away from past obligations or heavy stress. An empty station with backward clocks often reflects tension between nostalgia and moving on, while the suitcase growing lighter signals gradual relief from accumulated burdens as you let go.",
    },
    {
        "prompt": "Why do creative collaborations sometimes feel energizing and draining at the exact same time?",
        "response": "Creative work blends high personal stakes with vulnerability: sharing unfinished ideas invites momentum and fresh perspective from others, yet negotiating differing tastes and fear of judgment requires continuous emotional regulation.",
    },
    {
        "prompt": "Provide 20 concise single-sentence SQL and database reliability rules for production backends.",
        "response": "1. Always parameterize SQL queries to prevent injection attacks.\n2. Add indexes selectively on frequent filter and join columns.\n3. Avoid SELECT * on wide production tables.\n4. Keep database transactions as short as possible.\n5. Set explicit statement and lock timeouts on worker connections.\n6. Use connection pooling to cap concurrent backend sessions.\n7. Enable Write-Ahead Logging (WAL) for read-heavy SQLite workloads.\n8. Paginate large result sets with keyset cursors instead of deep OFFSET.\n9. Enforce foreign keys and NOT NULL constraints in schema definitions.\n10. Store UTC timestamps consistently across all tables.\n11. Avoid N+1 query loops inside web request handlers.\n12. Run schema migrations inside reversible, tested deployment steps.\n13. Back up databases automatically and rehearse restores periodically.\n14. Separate analytical reporting queries from latency-sensitive OLTP traffic.\n15. Monitor slow-query logs for sequential table scans.\n16. Handle deadlock retries idempotently at the service boundary.\n17. Close database cursors and connections deterministically via context managers.\n18. Version database migrations sequentially in source control.\n19. Archive or partition append-only audit logs before tables bloat.\n20. Verify index usage with EXPLAIN QUERY PLAN before shipping new queries.",
    },
    {
        "prompt": "List 20 crisp single-sentence Linux command-line hygiene rules for debugging servers.",
        "response": "1. Always check disk space (`df -h`) and inodes (`df -i`) first on failing hosts.\n2. Inspect recent service logs with `journalctl -u <svc> -n 100`.\n3. Quote shell variables containing paths (`\"$VAR\"`) consistently.\n4. Test destructive `rm` or `find` globs with `ls` or `-print` before running.\n5. Never chmod 777 directories to mask permission mismatches.\n6. Check listening sockets cleanly using `ss -tulpn`.\n7. Pin absolute script interpreters inside cron and systemd unit files.\n8. Keep SSH agent forwarding disabled on untrusted bastion hosts.\n9. Rotate log files via `logrotate` so `/var/log` never fills rootfs.\n10. Capture failing command exit codes explicitly in CI scripts.\n11. Use `set -euo pipefail` in non-trivial Bash automation.\n12. Compare config diffs cleanly before reloading daemons.\n13. Verify DNS resolution alongside raw IP reachability when triaging timeouts.\n14. Run unprivileged services under dedicated least-privilege users.\n15. Monitor memory pressure and OOM kills with `dmesg -T`.\n16. Avoid piping unverified remote scripts straight into `sh`.\n17. Check open file descriptor limits (`ulimit -n`) for high-connection servers.\n18. Document manual hotfixes in configuration management immediately.\n19. Keep swap configured reasonably or monitor cgroup limits closely.\n20. Verify checksums after copying large binary artifacts across hosts.",
    },
    {
        "prompt": "A baker needs to frost 6 dozen cupcakes, and it takes 4 minutes per half-dozen. How long in minutes will all cupcakes take sequentially?",
        "response": "Six dozen equals 12 half-dozen batches. At 4 minutes per half-dozen, frosting all cupcakes takes 12 * 4 = 48 minutes.",
    },
    {
        "prompt": "I left my wet umbrella leaning against a dryer that is 10 meters down the hall. To dry the umbrella inside the dryer, do I need to carry the umbrella there or just walk myself?",
        "response": "You must carry the umbrella with you to the dryer, because the umbrella itself needs to be placed inside the dryer to dry.",
    },
    {
        "prompt": "A farmer puts 5 roosters in a coop that already holds 12 hens. Assuming no animals leave or hatch, how many eggs will the roosters lay in a week?",
        "response": "Zero eggs. Roosters are male chickens and cannot lay eggs.",
    },
    {
        "prompt": "If a submarine dives vertically down 120 meters and then rises 45 meters, what is its net depth below the surface?",
        "response": "120 - 45 = 75 meters below the surface.",
    },
    {
        "prompt": "Explain why hash tables provide O(1) average lookup time yet can degrade to O(n) in the worst case.",
        "response": "Hash tables distribute keys across buckets via a hash function for constant-time indexing on average. If poorly chosen hashes or adversarial inputs map most keys to the same bucket, lookups degenerate into scanning a single chain or probing sequence of length O(n).",
    },
    {
        "prompt": "Compare HTTP status codes 401 Unauthorized and 403 Forbidden concisely.",
        "response": "401 Unauthorized means the client lacks valid authentication credentials, whereas 403 Forbidden means credentials were understood (or missing authorization suffices) and the server refuses permission regardless.",
    },
    {
        "prompt": "Why does atmospheric pressure decrease with altitude?",
        "response": "Atmospheric pressure at any height equals the weight per unit area of the air column above it; as altitude increases, less air mass remains overhead and density drops.",
    },
    {
        "prompt": "Explain why copper is widely used for household electrical wiring instead of silver.",
        "response": "Although silver has slightly higher conductivity (~6% higher), copper offers high conductivity and ductility at a fraction of silver's cost and resists tarnishing cleanly inside insulated terminations.",
    },
    {
        "prompt": "In Python, why is `is` unsuitable for comparing arbitrary integers or strings instead of `==`?",
        "response": "`is` checks object identity in memory rather than value equality. Small integers or interned strings may happen to share references unpredictably across CPython versions, causing subtle bugs.",
    },
    {
        "prompt": "Describe what happens physically when water boils at lower temperatures on a high mountain.",
        "response": "Boiling begins when a liquid's vapor pressure equals surrounding ambient pressure. Because air pressure is lower at high altitude, water reaches matching vapor pressure at a lower temperature (below 100 C).",
    },
    {
        "prompt": "Give a clear, direct design checklist for auditing an API endpoint before production deployment.",
        "response": "1. Validate input schemas, types, and length limits strictly at the boundary.\n2. Enforce authentication and per-resource authorization checks before database access.\n3. Add rate limiting, bounded request timeouts, and structured error responses without stack trace leaks.\n4. Verify idempotency on retries and cover happy/failure paths with automated tests.",
    },
    {
        "prompt": "Why does TCP use a three-way handshake instead of a single SYN packet to start a connection?",
        "response": "A three-way handshake (SYN, SYN-ACK, ACK) confirms both peers can send and receive packets and synchronizes initial sequence numbers bidirectionally before application data flows.",
    },
    {
        "prompt": "Summarize the difference between symmetric AES encryption and asymmetric RSA signing.",
        "response": "Symmetric AES uses one shared secret key for fast bulk confidentiality, whereas RSA uses a private key to generate verifiable digital signatures checked by anyone holding the corresponding public key.",
    },
    {
        "prompt": "What causes seasons on Earth: orbital distance from the Sun or axial tilt?",
        "response": "Seasons are caused primarily by Earth's ~23.5-degree axial tilt, which changes sunlight angle and daylight duration between hemispheres throughout the year.",
    },
    {
        "prompt": "Briefly explain why floating-point addition like `0.1 + 0.2 == 0.3` evaluates to False in IEEE-754.",
        "response": "Decimal fractions such as 0.1 and 0.2 have repeating non-terminating representations in binary floating point, introducing tiny rounding differences that accumulate.",
    },
    {
        "prompt": "Outline three non-blocking habits for managing acute workplace anxiety.",
        "response": "1. Name the concrete next action rather than holding vague worries in working memory.\n2. Take a 2-minute slow-exhale breathing reset away from notifications.\n3. Separate controllable tasks right now from external unknowns and schedule one focused block.",
    },
]


def _make_record(bloated: str, clean: str, source_tag: str) -> Dict[str, Any]:
    b = strip_thought_tags(bloated).strip()
    c = strip_thought_tags(clean).strip()
    prompt = f"{SYSTEM_TRIM_INSTRUCTION}\n\nInput:\n{b}"
    return {
        "prompt": prompt,
        "response": c,
        "source_text": b,
        "target_text": c,
        "task_type": "fluff_trim",
        "source": source_tag,
    }


def _make_replay_record(prompt: str, response: str, source_tag: str) -> Dict[str, Any]:
    return {
        "prompt": strip_thought_tags(prompt).strip(),
        "response": strip_thought_tags(response).strip(),
        "source_text": "",
        "target_text": strip_thought_tags(response).strip(),
        "task_type": "general_replay",
        "source": source_tag,
    }


def _harvest_semantic_vault(db_paths: List[Path], max_items: int = 30) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for db_path in db_paths:
        if not db_path.is_file():
            continue
        conn = None
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "interaction_history" not in tables:
                continue
            sql_rows = cur.execute(
                "SELECT user_input, final_response FROM interaction_history ORDER BY timestamp DESC LIMIT ?",
                (max_items,),
            ).fetchall()
            for r in sql_rows:
                raw_resp = strip_thought_tags(str(r["final_response"] or "").strip())
                if len(raw_resp) < 60:
                    continue
                cleaned = StyleTransplanter.clean_filler_phrases(raw_resp) if StyleTransplanter else raw_resp
                if len(cleaned) < int(len(raw_resp) * 0.90) and compute_retention_ratio(raw_resp, cleaned) >= 0.85:
                    rows.append(_make_record(raw_resp, cleaned, f"semantic_vault:{db_path.name}"))
                elif len(cleaned) <= 500:
                    bloated = (
                        "Certainly! I'd be happy to help you with that right away.\n\n"
                        f"{cleaned}\n\n"
                        "Hope this helps! Let me know if you need anything else!"
                    )
                    rows.append(_make_record(bloated, cleaned, f"semantic_vault_wrapped:{db_path.name}"))
        except Exception:
            continue
        finally:
            if conn is not None:
                conn.close()
    return rows


def _harvest_rlhf_logs(rlhf_path: Path, max_items: int = 24) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not rlhf_path.is_file():
        return rows
    try:
        data = json.loads(rlhf_path.read_text(encoding="utf-8"))
    except Exception:
        return rows
    items = data if isinstance(data, list) else (data.get("logs", []) if isinstance(data, dict) else [])
    for entry in items[: max_items * 2]:
        if not isinstance(entry, dict):
            continue
        raw = strip_thought_tags(str(entry.get("response") or entry.get("assistant") or entry.get("output") or "").strip())
        if len(raw) < 60:
            continue
        cleaned = StyleTransplanter.clean_filler_phrases(raw) if StyleTransplanter else raw
        if len(cleaned) <= 520 and compute_retention_ratio(raw, cleaned) >= 0.85:
            bloated = raw if len(cleaned) < int(len(raw) * 0.9) else (
                f"Great question! Let me break that down clearly for you.\n\n{cleaned}\n\n"
                "Please let me know if there's anything else I can assist you with!"
            )
            rows.append(_make_record(bloated, cleaned, "rlhf_logs"))
        if len(rows) >= max_items:
            break
    return rows


def _harvest_replay_rows(max_items: int = 36, seed: int = 42) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = [
        _make_replay_record(item["prompt"], item["response"], "general_replay_curated")
        for item in _GENERAL_REPLAY_PAYLOADS
    ]
    local_qa = BASE_DIR / "Training Station" / "staging_datasets" / "gameplay_sessions" / "genshin" / "weights_train.jsonl"
    if local_qa.is_file():
        try:
            lines = [ln.strip() for ln in local_qa.read_text(encoding="utf-8").splitlines() if ln.strip()]
            rng = random.Random(seed)
            rng.shuffle(lines)
            for ln in lines[:12]:
                obj = json.loads(ln)
                p = str(obj.get("prompt") or obj.get("instruction") or "").strip()
                a = str(obj.get("response") or obj.get("output") or "").strip()
                if len(p) > 15 and len(a) > 35:
                    rows.append(_make_replay_record(p, a, "general_replay_genshin"))
        except Exception:
            pass
    rng = random.Random(seed)
    rng.shuffle(rows)
    return rows[:max_items]


def _generate_curated_pairs(target_count: int = 64, seed: int = 42) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    pairs: List[Dict[str, Any]] = []
    for item in _CORE_PAYLOADS:
        pairs.append(_make_record(item["fluff"], item["clean"], "curated_exact"))

    while len(pairs) < target_count:
        item = _CORE_PAYLOADS[len(pairs) % len(_CORE_PAYLOADS)]
        opener = rng.choice(_OPENERS)
        closer = rng.choice(_CLOSERS)
        tmpl = rng.choice(_FILLER_TEMPLATES)
        bloated = tmpl.format(opener=opener, closer=closer, core=item["clean"])
        pairs.append(_make_record(bloated, item["clean"], "synthetic_fluff"))
    return pairs


def harvest_fluff_trim_pairs(
    cfg_path: Optional[str] = None,
    output_dir: Optional[str] = None,
    max_pairs: int = 100,
    seed: int = 42,
) -> Dict[str, Any]:
    """Builds balanced ~65% fluff_trim + ~35% general_replay SFT/GRPO datasets."""
    cfg_file = Path(cfg_path) if cfg_path else (BASE_DIR / "Training Station" / "station_config.json")
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.is_file() else {}
    dirs_cfg = cfg.get("directories") or {}

    vault_candidates: List[Path] = []
    raw_vault = dirs_cfg.get("semantic_vault_db")
    if raw_vault:
        vp = Path(raw_vault)
        vault_candidates.append(vp if vp.is_absolute() else BASE_DIR / vp)
    ext_dir = dirs_cfg.get("extended_archive_dir")
    if ext_dir and Path(ext_dir).is_dir():
        vault_candidates.extend(Path(ext_dir).rglob("semantic_vault.db"))

    rlhf_raw = dirs_cfg.get("rlhf_logs") or "System/rlhf_logs.json"
    rlhf_path = Path(rlhf_raw) if Path(rlhf_raw).is_absolute() else BASE_DIR / rlhf_raw

    vault_rows = _harvest_semantic_vault(vault_candidates, max_items=24)
    rlhf_rows = _harvest_rlhf_logs(rlhf_path, max_items=20)
    trim_budget = max(24, int(round(max_pairs * 0.65)))
    replay_budget = max(12, max_pairs - trim_budget)

    trim_rows: List[Dict[str, Any]] = vault_rows + rlhf_rows
    curated_rows = _generate_curated_pairs(target_count=max(32, trim_budget - len(trim_rows)), seed=seed)
    trim_rows.extend(curated_rows)
    replay_rows = _harvest_replay_rows(max_items=replay_budget, seed=seed)

    def _dedup(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen = set()
        out = []
        for r in items:
            key = (r.get("task_type"), r.get("prompt"), r.get("response"))
            if key not in seen:
                seen.add(key)
                out.append(r)
        return out

    rng = random.Random(seed)
    unique_trim = _dedup(trim_rows)[:trim_budget]
    unique_replay = _dedup(replay_rows)[:replay_budget]
    rng.shuffle(unique_trim)
    rng.shuffle(unique_replay)

    t_split = max(1, int(len(unique_trim) * 0.85))
    r_split = max(1, int(len(unique_replay) * 0.85))
    train_rows = unique_trim[:t_split] + unique_replay[:r_split]
    verify_rows = unique_trim[t_split:] + unique_replay[r_split:]
    if not verify_rows:
        verify_rows = train_rows[:4]
    rng.shuffle(train_rows)

    out_root = Path(output_dir) if output_dir else (BASE_DIR / "Training Station" / "staging_datasets" / "fluff_trim")
    out_root.mkdir(parents=True, exist_ok=True)
    train_path = out_root / "fluff_trim_train.jsonl"
    verify_path = out_root / "fluff_trim_verify.jsonl"

    train_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in train_rows) + "\n",
        encoding="utf-8",
    )
    verify_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in verify_rows) + "\n",
        encoding="utf-8",
    )

    return {
        "train_path": str(train_path),
        "verify_path": str(verify_path),
        "total": len(train_rows) + len(verify_rows),
        "train_count": len(train_rows),
        "verify_count": len(verify_rows),
        "sources": {
            "semantic_vault": len(vault_rows),
            "rlhf_logs": len(rlhf_rows),
            "curated_synthetic_trim": len(unique_trim),
            "general_replay": len(unique_replay),
        },
    }


if __name__ == "__main__":
    summary = harvest_fluff_trim_pairs()
    print(json.dumps(summary, indent=2))
