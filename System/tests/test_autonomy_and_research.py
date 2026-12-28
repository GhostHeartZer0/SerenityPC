"""Comprehensive verification for Environment M v1.9.0+ autonomy, access tiers,
level customizer (Levels 1-6 + separate Cecilia lock), Plan C Adversary affect,
T1 wrapup/KV rollback, T2 fence-scoped logit bias, Lean 4 + Mathlib4, FTS5 KB,
and compartmentalized Training Station trajectory harvester.
"""

import ast
import json
import os
import sqlite3
import sys
import tempfile
import tkinter as tk
from unittest.mock import MagicMock

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
TS_DIR = os.path.join(ROOT_DIR, "Training Station")
if TS_DIR not in sys.path:
    sys.path.insert(0, TS_DIR)

import main
from System.autonomy_core import (
    AccessTier,
    AutonomyMode,
    DEFAULT_KNOWLEDGE_FTS5_DB,
    DEFAULT_LEAN_PROJECT_DIR,
    KVBranchManager,
    LevelProfileManager,
    TokenBudgetConfig,
    build_lean_fence_logits_processor,
    check_access_tier,
    get_long_horizon_llama_server_args,
    is_inside_lean_code_fence,
    truncate_tool_output,
)
from System.autonomous_research_loop import (
    AutonomousResearchOrchestrator,
    Lean4Verifier,
    ResearchKnowledgeBase,
    ResearchStateLedger,
)
from System.autonomy_ui_wiring import (
    build_quick_settings_autonomy_col,
    init_autonomy_settings_vars,
    inject_agents_tab_autonomy_controls,
    save_autonomy_settings_vars,
)
from System.semantic_vault import SemanticVault


def test_access_tier_gates_and_tool_truncation(monkeypatch):
    app = MagicMock()
    app.config = {"offline_mode": False}
    app.vault_manager.has_full_repo_read_access.return_value = False

    ok0, _ = check_access_tier(AccessTier.READ_ONLY, AccessTier.READ_ONLY, app)
    assert ok0
    ok1_blocked, _ = check_access_tier(AccessTier.RESEARCH_NET, AccessTier.READ_ONLY, app, require_network=True)
    assert not ok1_blocked
    ok3_blocked, _ = check_access_tier(AccessTier.ORCHESTRATOR_MCP, AccessTier.AUTONOMOUS_SYS, app)
    assert not ok3_blocked

    app.vault_manager.has_full_repo_read_access.return_value = True
    ok3_pass, _ = check_access_tier(AccessTier.ORCHESTRATOR_MCP, AccessTier.ORCHESTRATOR_MCP, app)
    assert ok3_pass

    app.config["offline_mode"] = True
    ok_off, _ = check_access_tier(AccessTier.RESEARCH_NET, AccessTier.AUTONOMOUS_SYS, app, require_network=True)
    assert not ok_off

    capped = truncate_tool_output("\n".join(f"line {i}" for i in range(1000)), token_cap=256)
    assert "TRUNCATED" in capped
    assert len(capped.splitlines()) < 300


def test_llama_server_args_verified_flags():
    args = get_long_horizon_llama_server_args("model.gguf", ctx_size=32768)
    joined = " ".join(args)
    assert "-fit off" in joined
    assert "--context-shift" in joined
    assert "--slot-save-path" in joined
    assert "--no-chat-input-special" in args
    assert "--ui-agent" not in args
    assert "-lm" not in args
    assert "--ctx-shift" not in args
    svc_args = get_long_horizon_llama_server_args(
        "model.gguf",
        chat_input_special=True,
        service_sock="llama-svc.sock",
        models_max=2,
        models_memory_margin=2048,
    )
    assert "--chat-input-special" in svc_args
    assert "--service-sock" in svc_args and "llama-svc.sock" in svc_args
    assert "--models-max" in svc_args and "2" in svc_args
    assert "--models-memory-margin" in svc_args and "2048" in svc_args


def test_level_customizer_preserves_slider_and_cecilia_lock(tmp_path):
    user_dir = tmp_path / "Users" / "Tester"
    app = MagicMock()
    app.config = {"allow_cecilia_prompt_override": False, "username": "Tester"}
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users")}

    store = LevelProfileManager.default_store()
    store["standard_levels"]["6"] = {"prompt_mode": "append", "custom_system_prompt": "Focus on formal proofs."}
    store["cecilia_override"] = {"enabled": True, "prompt_mode": "replace", "custom_system_prompt": "OVERRIDDEN"}
    LevelProfileManager.save(store, app=app, user_dir=str(user_dir))

    # Levels 1-6 apply cleanly
    p6 = LevelProfileManager.resolve_persona_system_prompt(6, "BASE6", app=app, user_dir=str(user_dir))
    assert "BASE6" in p6 and "Focus on formal proofs." in p6

    # Level 7 Cecilia stays locked when allow_cecilia_prompt_override is False (default)
    p7_locked = LevelProfileManager.resolve_persona_system_prompt(7, "BASE_CECILIA", app=app, user_dir=str(user_dir))
    assert p7_locked == "BASE_CECILIA"

    # Unlocks ONLY when explicitly toggled True
    app.config["allow_cecilia_prompt_override"] = True
    p7_unlocked = LevelProfileManager.resolve_persona_system_prompt(7, "BASE_CECILIA", app=app, user_dir=str(user_dir))
    assert p7_unlocked == "OVERRIDDEN"

    # Main slider never exceeds 6/7
    src = open(os.path.join(ROOT_DIR, "main.py"), "r", encoding="utf-8").read()
    assert "to=8" not in src and "max_lvl = 8" not in src


def test_t2_fence_scoped_logit_guard():
    assert is_inside_lean_code_fence("Here is the code:\n```lean4\ntheorem foo : 1 = 1 := by\n")
    assert not is_inside_lean_code_fence("```lean4\ntheorem foo := rfl\n```\nDone.")
    assert not is_inside_lean_code_fence("<|thought|>Maybe avoid sorry here\n```lean4\n")

    fake_model = MagicMock()
    fake_model.tokenize.side_effect = lambda b, **_kw: [42] if b == b"sorry" else ([43] if b == b"admit" else [1, 2])
    fake_model.detokenize.return_value = b"```lean4\ntheorem x : True := by\n"
    proc = build_lean_fence_logits_processor(fake_model)
    assert proc is not None

    scores = [0.5] * 64
    out = proc([1, 2, 3], scores)
    assert out[42] == -100.0 and out[43] == -100.0

    # Inside thought block: untouched!
    fake_model.detokenize.return_value = b"<|content_thinking|>thinking about sorry\n"
    scores2 = [0.5] * 64
    out2 = proc([1, 2, 3], scores2)
    assert out2[42] == 0.5


def test_orchestrator_plan_c_t1_kv_rollback_and_semantic_vault(tmp_path):
    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.ORCHESTRATOR_MCP),
        "research_preset": "complexity_frontier",
        "offline_mode": True,
    }
    app.affect_engine = MagicMock()
    app.affect_engine.state = "UNTOUCHED"
    app.vault_manager.has_full_repo_read_access.return_value = True
    app.semantic_vault = SemanticVault(db_path=str(tmp_path / "sv.db"))

    fake_state = {"snap": 1}
    app.model = MagicMock()
    app.model.save_state.return_value = fake_state

    calls = []

    def fake_llm(sys_p, user_p, gkw):
        calls.append((gkw.get("role_id"), gkw.get("temperature")))
        role = gkw.get("role_id")
        if role == "auditor":
            return "Claim: trivial parity bound [DOI:10.1137/0204037].", 120
        if role == "adversary":
            assert gkw["temperature"] <= 0.28
            return "KILL: Rediscovered naive relativizing diagonalization.", 90
        return "Directives: pivot away from diagonalization.", 80

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm,
        db_path=str(tmp_path / "state.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
    )
    res = orch.run_research_loop("s_kill", "P vs NP", "Test barrier kill", max_cycles=1)
    assert res["status"] == "completed_batch"
    # App's Level 7 affect engine was never mutated
    assert app.affect_engine.state == "UNTOUCHED"
    assert not app.affect_engine.update_state.called
    # SemanticVault persisted via store_insight
    insights = app.semantic_vault.get_recent_grounding(limit=5)
    assert any("s_kill" in r["insight"] for r in insights)

    # T1 Pause & Steer wrapup + steering note persistence
    orch.request_pause_and_steer(steering_note="Try monotone circuit lower bounds", session_id="s_pause")
    res_p = orch.run_research_loop("s_pause", "P vs NP", "Goal", max_cycles=2)
    assert res_p["status"] == "completed_batch" or res_p["status"] == "paused"
    # Verify KVBranchManager rollback path
    kv = KVBranchManager()
    ckpt = kv.save_branch_checkpoint(app.model, [{"role": "user", "content": "root"}], "b1")
    restored_kv, msgs = kv.rollback_branch_checkpoint(app.model, ckpt)
    assert restored_kv and msgs[0]["content"] == "root"
    app.model.load_state.assert_called_with(fake_state)


def test_lean4_mathlib_verifier_and_knowledge_base():
    verifier = Lean4Verifier(lake_project_dir=DEFAULT_LEAN_PROJECT_DIR, timeout_sec=90)
    # Anti-cheat rejections
    ok_sorry, msg_sorry, _ = verifier.verify("theorem bad : 1 = 1 := by sorry")
    assert not ok_sorry and "sorry" in msg_sorry.lower()

    ok_ax, msg_ax, _ = verifier.verify("axiom cheat : False\ntheorem bad : False := cheat")
    assert not ok_ax and "axiom" in msg_ax.lower()

    # Comment-safe verification against live Mathlib4
    ok_real, msg_real, line_no = verifier.verify(
        "import Mathlib.Data.Nat.Basic\n-- comment mentioning sorry is fine\ntheorem live_ok (a b : Nat) : a + b = b + a := Nat.add_comm a b\n"
    )
    assert ok_real, f"Live Lean 4 Mathlib4 check failed: {msg_real}"
    assert line_no == 0

    # Live FTS5 Knowledge Base
    kb = ResearchKnowledgeBase(DEFAULT_KNOWLEDGE_FTS5_DB)
    hits_b = kb.search_local("Relativization Baker Gill Solovay", limit=4)
    hits_z = kb.search_local("NEXP ACC0 Williams", limit=4)
    hits_m = kb.search_local("TuringMachine Computability", limit=4)
    assert hits_b and any(h["kind"] == "BARRIER" for h in hits_b)
    assert hits_z
    assert hits_m


def test_compartmentalized_training_station_harvester(tmp_path):
    harvester_path = os.path.join(TS_DIR, "crucible", "research_trajectory_harvester.py")
    tree = ast.parse(open(harvester_path, "r", encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("System")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("System")

    from crucible.research_trajectory_harvester import (
        compute_lean_grpo_reward,
        export_research_trajectories,
    )

    assert compute_lean_grpo_reward("theorem t : True := by sorry", 0, "") == -0.5
    assert compute_lean_grpo_reward("theorem t : True := trivial", 0, "") == 1.0
    partial = compute_lean_grpo_reward("a\nb\nc\nd\n", 1, "x.lean:3:1: error: unknown")
    assert 0.05 < partial < 1.0

    db_p = tmp_path / "state.db"
    ledger = ResearchStateLedger(str(db_p))
    ledger.create_or_resume_session("s1", "Test")
    ledger.log_hypothesis(
        session_id="s1", cycle_num=1, campaign_preset="p_vs_np_barriers", role="cycle_pipeline",
        statement="Good claim", barrier_status="PASS",
        lean_code="theorem ok : True := trivial", lean_verified=True,
    )
    ledger.log_hypothesis(
        session_id="s1", cycle_num=2, campaign_preset="p_vs_np_barriers", role="cycle_pipeline",
        statement="Bad relativizing claim", barrier_status="KILL", barrier_report="Relativizes",
    )

    out_dir = tmp_path / "exports"
    counts = export_research_trajectories(str(db_p), out_dir)
    assert counts["sft_lean_repairs"] == 1
    assert counts["dpo_barrier_pairs"] == 1
    assert counts["grpo_lean_prompts"] == 2
    assert (out_dir / "sft_lean_repairs.jsonl").is_file()
    assert (out_dir / "dpo_barrier_pairs.jsonl").is_file()


def test_tab3_and_quick_settings_ui_smoke(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        app = MagicMock()
        app.root = root
        app.config = {"allow_cecilia_prompt_override": False, "username": "Tester"}
        app.get_active_username.return_value = "Tester"
        app.dirs = {"Users": str(tmp_path / "Users")}
        app.fonts = {"bold": ("Segoe UI", 9, "bold"), "ui_label": ("Segoe UI", 9), "ui_small": ("Segoe UI", 8)}
        app.vault_manager.has_full_repo_read_access.return_value = True

        vars_dict = {}
        init_autonomy_settings_vars(app, vars_dict)
        assert vars_dict["research_preset_var"].get() == "generic"
        assert vars_dict["research_routing_var"].get() == "shared_active"
        assert vars_dict["allow_cecilia_override_var"].get() is False

        frame = tk.Frame(root)
        inject_agents_tab_autonomy_controls(frame, app, root, vars_dict)
        save_autonomy_settings_vars(app, vars_dict)
        assert app.config["allow_cecilia_prompt_override"] is False

        qs_col = tk.Frame(root)
        hooks = []
        build_quick_settings_autonomy_col(qs_col, app, hooks)
        assert len(hooks) == 1
    finally:
        root.destroy()


def test_unclipped_streaming_and_tier2_bake_synthesis(tmp_path):
    import queue
    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
        "research_preset": "generic",
        "offline_mode": True,
        "username": "Tester",
    }
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users")}
    app.active_persona_level = 5
    app.model_path = "S:/Models/gemma-4-26B.gguf"
    app.process_queue = queue.Queue()

    long_claim = "LONG_CLAIM_START " + ("X" * 1800) + " LONG_CLAIM_END"

    def fake_llm(sys_p, user_p, gkw):
        assert "FURNACE MODE" in sys_p
        cb = gkw.get("stream_callback")
        role = gkw.get("role_id")
        if role == "auditor":
            if callable(cb):
                cb(long_claim[:900])
                cb(long_claim[900:])
            return long_claim, 500
        if role == "adversary":
            return "PASS: Grounded claim.", 60
        if role == "synthesizer":
            return "Directives: Continue.\nProven Lemmas: None.\nDead Ends: None.\nActive Lean State: Idle.\nNext Concrete Sub-Lemma: Step 2.", 90
        return "ok", 20

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm,
        db_path=str(tmp_path / "state.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
    )
    res = orch.run_research_loop("s_stream", "Stream Test", "Verify unclipped stream", max_cycles=1)
    assert res["status"] == "completed_batch"

    events = []
    while not app.process_queue.empty():
        events.append(app.process_queue.get_nowait())

    streamed = "".join(e.get("chunk", "") for e in events if e.get("status") == "subagent_stream")
    assert "LONG_CLAIM_END" in streamed
    assert any(e.get("status") == "research_lifecycle" and e.get("running") is True for e in events)
    assert any(e.get("status") == "research_lifecycle" and e.get("running") is False for e in events)
    assert any(e.get("status") == "subagent_status" and e.get("stage") == "Bake" for e in events)

    with sqlite3.connect(str(tmp_path / "state.db")) as conn:
        row = conn.execute("SELECT compacted_digest FROM sessions WHERE session_id='s_stream'").fetchone()
        assert row and "Next Concrete Sub-Lemma: Step 2." in row[0]


def test_lean4_tagged_error_line_parsing():
    diag = "S:\\LLM\\M Data\\lean_formalizer\\tmp.lean:10:8: error(lean.unknownIdentifier): Unknown constant `Nat.refl`"
    assert Lean4Verifier.parse_first_error_line(diag) == 10


def test_custom_named_presets_long_form_deep_dive_and_cook_ui(tmp_path):
    from System.autonomous_research_loop import (
        delete_custom_research_preset,
        get_all_research_presets,
        save_custom_research_preset,
    )
    from System.autonomy_core import get_deep_cook_level_info, get_role_cook_stage

    assert get_deep_cook_level_info(1)[0] == "BURN MODE"
    assert get_deep_cook_level_info(2)[0] == "SIMMER MODE"
    assert get_deep_cook_level_info(3)[0] == "BAKE MODE"
    assert get_deep_cook_level_info(4)[0] == "SLOW COOKER MODE"
    assert get_deep_cook_level_info(5)[0] == "FURNACE MODE"
    assert get_deep_cook_level_info(6)[0] == "TRANSCENDENT MODE"
    assert get_deep_cook_level_info(7)[0] == "CECILIA • DEEP COOK"

    assert get_role_cook_stage("auditor")[0] == "Simmer"
    assert get_role_cook_stage("adversary")[0] == "Slow Cooker"
    assert get_role_cook_stage("prover")[0] == "Furnace"
    assert get_role_cook_stage("synthesizer")[0] == "Bake"

    app = MagicMock()
    app.config = {"autonomy_mode": AutonomyMode.FULL_AUTO, "max_subagent_access_tier": 2, "offline_mode": True, "username": "Tester"}
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users")}
    app.active_persona_level = 4

    slug, _ = save_custom_research_preset(
        "My Deep Dive",
        {
            "title": "My Deep Dive",
            "goal_guidance": "Deep dive into distributed consensus.",
            "long_form_deep_dive": True,
            "use_adversary": True,
            "require_barriers": False,
            "require_lean": False,
            "max_cycles": 2,
        },
        app=app,
    )
    assert slug == "my_deep_dive"
    all_p = get_all_research_presets(app)
    assert "custom" in all_p and "my_deep_dive" in all_p

    seen_roles = []

    def fake_llm(_sys_p, _user_p, gkw):
        r = gkw.get("role_id")
        seen_roles.append(r)
        if r == "auditor":
            return "Section 1: Raft vs Paxos safety invariants.", 100
        if r == "adversary":
            return "PASS: Well-scoped section.", 50
        if r == "prover":
            return "### Deep-Dive Analysis\nDetailed quorum intersection proof sketch.", 200
        return "Cumulative Synthesis: Section 1 completed.", 80

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm,
        db_path=str(tmp_path / "state_dd.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
        preset=slug,
    )
    res = orch.run_research_loop("s_dd", "Consensus", "Compare Raft and Paxos", max_cycles=1, preset=slug)
    assert res["status"] == "completed_batch"
    assert seen_roles == ["auditor", "adversary", "prover", "synthesizer"]

    with sqlite3.connect(str(tmp_path / "state_dd.db")) as conn:
        st = conn.execute("SELECT statement, lean_diagnostics FROM hypotheses WHERE session_id='s_dd'").fetchone()
        assert "Deep-Dive Execution (Furnace)" in st[0]
        assert "Long-form deep-dive section completed" in st[1]

    assert delete_custom_research_preset(slug, app=app) is True
    assert slug not in get_all_research_presets(app)


def test_exact_circuit_sandbox_small_n_and_cap(tmp_path):
    from System.autonomy_core import run_exact_circuit_sandbox
    from System.tool_registry import GemmaToolRegistry

    bad = run_exact_circuit_sandbox("parity", n=64)
    assert bad["ok"] is False and "1..5" in bad["error"]

    bent = run_exact_circuit_sandbox("bent", n=4, basis="full", max_gates=6)
    assert bent["ok"] is True
    sig = bent["signal"]
    assert sig["gf2_degree"] == 2
    assert sig["is_bent"] is True
    assert sig["exact_gates"] is True and sig["min_gates"] == 3
    assert len(sig["gate_witness"]) == 3
    assert sig["comm_gf2_rank"] >= 1
    assert sig["max_mono_rect_area"] >= 1

    app = MagicMock()
    app.config = {"max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE), "offline_mode": True}
    app.dirs = {"Users": str(tmp_path / "Users"), "History": str(tmp_path / "History"), "System": str(tmp_path / "System")}
    reg = GemmaToolRegistry(app)
    out = reg.execute("mcsp_circuit_sandbox", {"expr": "parity", "n": 4, "mask_expr": "x0 & x1", "basis": "full"})
    assert "EXACT CIRCUIT SANDBOX (n=4, 2^n=16, basis=full)" in out
    assert "[DELTAS (Signal -> Signal^Mask)]" in out


def test_prose_search_parenthetical_not_false_positive_tool_call(tmp_path):
    from System.tool_registry import GemmaToolRegistry

    app = MagicMock()
    app.config = {"offline_mode": False}
    app.dirs = {"Users": str(tmp_path / "Users"), "History": str(tmp_path / "History"), "System": str(tmp_path / "System")}
    reg = GemmaToolRegistry(app)

    assert reg.parse_tool_calls("My state uses heuristic search (FTS5) and Lean 4.") == []
    calls = reg.parse_tool_calls(
        'research_knowledge_search(query="hardness magnification")\n'
        'mcsp_circuit_sandbox(expr="majority", n=4)'
    )
    assert [c[0] for c in calls] == ["research_knowledge_search", "mcsp_circuit_sandbox"]


def test_mandatory_tool_gate_blocks_ungrounded_simmer_prose(tmp_path):
    from System.tool_registry import GemmaToolRegistry

    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
        "research_preset": "custom",
        "offline_mode": True,
        "username": "Tester",
    }
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users"), "History": str(tmp_path / "History"), "System": str(tmp_path / "System")}
    app.active_persona_level = 7
    reg = GemmaToolRegistry(app)
    app.tool_registry = reg

    # Case 1: Simmer refuses to emit any tool call -> Slow Cooker must NOT run
    adv_calls = []

    def fake_llm_no_tools(_sys_p, _user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            return "Next Concrete Action Plan: Standing by for execution of Step 1.", 50
        if r == "adversary":
            adv_calls.append(1)
            return "PASS: should not reach", 20
        return "Digest updated.", 30

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm_no_tools,
        db_path=str(tmp_path / "gate1.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
    )
    orch._force_tool_gate_for_test = True
    res = orch.run_research_loop("s_gate1", "MCSP Gate", "Test tool gate", max_cycles=1, preset="custom")
    assert res["status"] == "completed_batch"
    assert adv_calls == []

    # Case 2: Simmer first stalls, gate nudges, Simmer calls mcsp_circuit_sandbox -> Slow Cooker runs
    aud_turns = [0]
    adv_calls2 = []

    def fake_llm_recovers(_sys_p, user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            aud_turns[0] += 1
            if aud_turns[0] == 1:
                return "Status: Standing by for execution of Step 1.", 40
            if aud_turns[0] == 2:
                return 'mcsp_circuit_sandbox(expr="bent", n=4)', 40
            assert "EXACT CIRCUIT SANDBOX" in user_p
            return "Verified bent function MCSP_gates=3, gf2_deg=2.", 60
        if r == "adversary":
            adv_calls2.append(user_p)
            return "KILL: Needs parity comparison.", 40
        return "Digest updated.", 30

    orch2 = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm_recovers,
        db_path=str(tmp_path / "gate2.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
    )
    orch2._force_tool_gate_for_test = True
    orch2.run_research_loop("s_gate2", "MCSP Gate 2", "Test tool recovery", max_cycles=1, preset="custom")
    assert len(adv_calls2) == 1
    assert "MCSP_gates=3" in adv_calls2[0]


def test_bake_hard_reset_after_three_consecutive_kills(tmp_path):
    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
        "research_preset": "p_vs_np_barriers",
        "offline_mode": True,
        "username": "Tester",
    }
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users")}
    app.active_persona_level = 7

    kb = ResearchKnowledgeBase(str(tmp_path / "kb.db"))
    kb.ensure_schema()
    kb.index_papers([{
        "source_id": "arXiv:1810.03817",
        "source_type": "arxiv",
        "title": "Hardness Magnification for MCSP",
        "authors": "Oliveira, Santhanam",
        "published": "2018-10-09",
        "categories": "cs.CC",
        "summary": "Hardness magnification amplifies weak MCSP bounds.",
        "url": "https://arxiv.org/abs/1810.03817",
    }])

    synth_prompts = []

    def fake_llm(_sys_p, user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            return "Claim on MCSP [arXiv:1810.03817].", 60
        if r == "adversary":
            return "KILL: Algebrization / statistical proxy.", 50
        synth_prompts.append(user_p)
        if "HARD_RESET TRIGGERED" in user_p:
            return "HARD_RESET:\nDirectives: Fresh MCSP start.\nNext Concrete Sub-Lemma: mcsp_circuit_sandbox(expr='bent', n=4).", 70
        return "POISONED_NOISY_TIMESERIES_PREMISE: keep trying noise.", 60

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm,
        db_path=str(tmp_path / "reset.db"),
        knowledge_db_path=str(tmp_path / "kb.db"),
    )
    res = orch.run_research_loop("s_reset", "P vs NP Barriers", "Investigate MCSP magnification", max_cycles=3, preset="p_vs_np_barriers")
    assert res["status"] == "completed_batch"
    assert len(synth_prompts) == 3
    assert "HARD_RESET TRIGGERED (3 consecutive KILLs)" in synth_prompts[2]
    assert "POISONED_NOISY_TIMESERIES_PREMISE" not in synth_prompts[2]
    assert "Oliveira" in synth_prompts[2] or "Hardness Magnification" in synth_prompts[2]

    with sqlite3.connect(str(tmp_path / "reset.db")) as conn:
        row = conn.execute("SELECT compacted_digest FROM sessions WHERE session_id='s_reset'").fetchone()
        assert row and row[0].startswith("HARD_RESET:")


def test_sandbox_grammar_constraint_in_prompt_schema_and_parser(tmp_path):
    from System.autonomy_core import (
        DEFAULT_RESEARCH_ROLES,
        SANDBOX_GRAMMAR_CONSTRAINT,
        run_exact_circuit_sandbox,
    )
    from System.tool_registry import GemmaToolRegistry

    expected = "Sandbox variables are 0-indexed (x0..x{n-1}). Use ONLY bitwise operators &, |, ^, ~. Never use *, +, or placeholder text."
    assert SANDBOX_GRAMMAR_CONSTRAINT == expected
    assert expected in DEFAULT_RESEARCH_ROLES["auditor"]["system_prompt"]

    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
        "offline_mode": True,
        "username": "Tester",
    }
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users"), "History": str(tmp_path / "History"), "System": str(tmp_path / "System")}
    app.active_persona_level = 6

    # Even with an older saved auditor prompt in level_customizations.json, _call_role injects the constraint
    old_store = LevelProfileManager.default_store()
    old_store["research_roles"]["auditor"]["system_prompt"] = "Legacy saved auditor prompt without grammar."
    LevelProfileManager.save(old_store, app=app)

    reg = GemmaToolRegistry(app)
    app.tool_registry = reg
    sbx_def = next(t["function"] for t in reg.get_definitions(6) if t["function"]["name"] == "mcsp_circuit_sandbox")
    assert expected in sbx_def["description"]
    assert expected in sbx_def["parameters"]["properties"]["expr"]["description"]
    assert expected in sbx_def["parameters"]["properties"]["mask_expr"]["description"]
    assert expected in reg.get_python_stubs(6, allowed_names={"mcsp_circuit_sandbox"})

    seen_sys = []

    def fake_llm(sys_p, _user_p, _gkw):
        seen_sys.append(sys_p)
        return "Grounded claim [arXiv:1810.03817].", 30

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm,
        db_path=str(tmp_path / "g.db"),
        knowledge_db_path=str(tmp_path / "kb.db"),
    )
    orch._call_role("auditor", "Test prompt", 1, extra_kwargs={"enable_tools": True, "enforce_tool_gate": False})
    assert seen_sys and expected in seen_sys[0]

    bad_ops = run_exact_circuit_sandbox("x0 * x1 + x2", n=4)
    assert bad_ops["ok"] is False and expected in bad_ops["error"]

    bad_placeholder = run_exact_circuit_sandbox("x0 & ...", n=4)
    assert bad_placeholder["ok"] is False and expected in bad_placeholder["error"]

    good = run_exact_circuit_sandbox("bent", n=4)
    assert good["ok"] is True
    assert "*" not in good["signal"]["anf_expr"]
    assert "&" in good["signal"]["anf_expr"]


def test_bake_kill_and_hard_reset_preserve_tool_and_syntax_ledger(tmp_path):
    from System.tool_registry import GemmaToolRegistry

    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
        "research_preset": "p_vs_np_barriers",
        "offline_mode": True,
        "username": "Tester",
    }
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users"), "History": str(tmp_path / "History"), "System": str(tmp_path / "System")}
    app.active_persona_level = 7
    reg = GemmaToolRegistry(app)
    app.tool_registry = reg

    aud_turns = [0]
    seen_aud_prompts = []
    seen_synth_prompts = []

    def fake_llm(_sys_p, user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            seen_aud_prompts.append(user_p)
            aud_turns[0] += 1
            if aud_turns[0] == 1:
                return 'mcsp_circuit_sandbox(expr="x0 * x1", n=4)', 30
            if aud_turns[0] == 2:
                return 'mcsp_circuit_sandbox(expr="(x0 & x1) ^ (x2 & x3)", n=4)', 30
            return "Verified bent circuit MCSP_gates=3 [arXiv:1810.03817].", 40
        if r == "adversary":
            return "KILL: Needs asymptotic separation.", 30
        seen_synth_prompts.append(user_p)
        if "HARD_RESET TRIGGERED" in user_p:
            return "HARD_RESET:\nDirectives: Pivot cleanly.", 40
        return "Digest after KILL.", 30

    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=fake_llm,
        db_path=str(tmp_path / "ledger.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
    )
    orch.ledger.record_tool_execution(
        "s_ledger",
        1,
        "arxiv_eccc_fetch",
        '{"query": "hardness magnification MCSP"}',
        "hardness magnification MCSP",
        "Indexed 3 new paper(s)",
        raw_output="Indexed 3 new paper(s)",
        is_error=False,
    )
    res = orch.run_research_loop("s_ledger", "MCSP", "Test ledger persistence", max_cycles=3, preset="p_vs_np_barriers")
    assert res["status"] == "completed_batch"
    assert len(seen_synth_prompts) == 3
    assert "[PERSISTENT TOOL & SYNTAX LEDGER]" in seen_synth_prompts[0]
    assert "[PERSISTENT TOOL & SYNTAX LEDGER]" in seen_synth_prompts[2]
    assert "x0 * x1" in seen_synth_prompts[2]
    assert "hardness magnification MCSP" in seen_synth_prompts[2]
    assert "(x0 & x1) ^ (x2 & x3)" in seen_synth_prompts[2]

    cache = orch.ledger.load_session_tool_cache("s_ledger")
    assert any(k[0] == "mcsp_circuit_sandbox" for k in cache)

    with sqlite3.connect(str(tmp_path / "ledger.db")) as conn:
        row = conn.execute("SELECT compacted_digest FROM sessions WHERE session_id='s_ledger'").fetchone()
        assert row and row[0].startswith("HARD_RESET:")
        assert "[PERSISTENT TOOL & SYNTAX LEDGER]" in row[0]


def test_post_reset_arxiv_first_turn_gate_and_two_turn_sandbox_lean_gate(tmp_path, monkeypatch):
    from System.tool_registry import GemmaToolRegistry

    app = MagicMock()
    app.config = {
        "autonomy_mode": AutonomyMode.FULL_AUTO,
        "max_subagent_access_tier": int(AccessTier.VERIFIED_COMPUTE),
        "research_preset": "p_vs_np_barriers",
        "offline_mode": False,
        "username": "Tester",
    }
    app.get_active_username.return_value = "Tester"
    app.dirs = {"Users": str(tmp_path / "Users"), "History": str(tmp_path / "History"), "System": str(tmp_path / "System")}
    app.active_persona_level = 7
    reg = GemmaToolRegistry(app)
    app.tool_registry = reg

    # Stub arxiv_eccc_fetch & lean4_verify handlers for deterministic offline unit testing
    arxiv_queries = []
    lean_calls = []
    reg.registry.register("arxiv_eccc_fetch", lambda args: (arxiv_queries.append(args["query"]) or "Indexed 2 new paper(s) into research_knowledge_fts5.db:\n- [arXiv:2401.00001] MCSP Bounds"))
    reg.registry.register("lean4_verify", lambda args: (lean_calls.append(args["lean_code"]) or "VERIFIED (0 errors)\nLean 4 verification succeeded with zero errors."))

    # 1. Post-HARD_RESET Turn-1 arxiv_eccc_fetch gate: rejects Turn-1 sandbox, forces arxiv_eccc_fetch
    orch = AutonomousResearchOrchestrator(
        app=app,
        llm_generate_fn=lambda *_: ("", 0),
        db_path=str(tmp_path / "gates.db"),
        knowledge_db_path=str(tmp_path / "empty_kb.db"),
    )
    orch.ledger.create_or_resume_session("s_gates", "Gates", preset="p_vs_np_barriers")
    orch.ledger.update_session("s_gates", compacted_digest="HARD_RESET:\nDirectives: Fresh start.")
    orch.ledger.update_gate_state("s_gates", awaiting_post_reset_arxiv=1, sandbox_turns_without_lean=0)

    c1_turns = [0]
    c1_prompts = []

    def fake_c1(_sys_p, user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            c1_turns[0] += 1
            c1_prompts.append(user_p)
            if c1_turns[0] == 1:
                return 'mcsp_circuit_sandbox(expr="bent", n=4)', 20
            if c1_turns[0] == 2:
                return 'arxiv_eccc_fetch(query="hardness magnification circuit lower bounds")', 20
            return "Grounded proposal [arXiv:2401.00001].", 30
        if r == "adversary":
            return "KILL: Need Lean skeleton.", 20
        return "Digest C1.", 20

    orch.llm_generate = fake_c1
    orch._force_tool_gate_for_test = True
    orch.run_research_loop("s_gates", "Gates", "Test gates", max_cycles=1, preset="p_vs_np_barriers")
    assert arxiv_queries == ["hardness magnification circuit lower bounds"]
    assert any("POST-RESET MANDATORY ARXIV GATE" in p for p in c1_prompts)
    assert orch.ledger.get_gate_state("s_gates")["awaiting_post_reset_arxiv"] == 0

    # 2. 2-turn mcsp_circuit_sandbox -> lean4_verify gate:
    # Blocks 3rd consecutive sandbox call and forces concrete theorem skeleton via lean4_verify
    s_turns = [0]
    s_prompts = []

    def fake_sandbox_to_lean(_sys_p, user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            s_turns[0] += 1
            s_prompts.append(user_p)
            if s_turns[0] == 1:
                return 'mcsp_circuit_sandbox(expr="bent", n=4)', 20
            if s_turns[0] == 2:
                return 'mcsp_circuit_sandbox(expr="parity", n=4)', 20
            if s_turns[0] == 3:
                return 'mcsp_circuit_sandbox(expr="majority", n=4)', 20
            if s_turns[0] == 4:
                return 'lean4_verify(lean_code="theorem xor_self_zero (a : Bool) : xor a a = false := by cases a <;> rfl")', 30
            return "Verified finite counterexample filter + Lean 4 theorem [arXiv:2401.00001].", 40
        if r == "adversary":
            return "PASS: Clean Lean 4 skeleton.", 20
        return "Digest C2.", 20

    orch.llm_generate = fake_sandbox_to_lean
    orch._call_role(
        "auditor",
        "Check bent vs parity and formalize.",
        2,
        extra_kwargs={"enforce_tool_gate": True, "max_role_tool_steps": 7},
    )
    assert any("TOOL BLOCKED BY 2-TURN SANDBOX->LEAN GATE" in p for p in s_prompts)
    assert len(lean_calls) == 1
    assert orch._last_role_sandbox_streak == 0

    # 3. Cross-cycle KILL when Simmer stays in sandbox after Cycle 1 without moving to lean4_verify on Cycle 2
    orch.ledger.create_or_resume_session("s_kill_lean", "Kill Lean", preset="p_vs_np_barriers")
    orch.ledger.update_gate_state("s_kill_lean", awaiting_post_reset_arxiv=0, sandbox_turns_without_lean=1)
    adv_seen = []

    def fake_refuses_lean(_sys_p, _user_p, gkw):
        r = gkw.get("role_id")
        if r == "auditor":
            return "Still talking about sandbox without lean4_verify.", 20
        if r == "adversary":
            adv_seen.append(1)
            return "PASS: should not reach", 20
        return "Digest.", 20

    orch.llm_generate = fake_refuses_lean
    orch.run_research_loop("s_kill_lean", "Kill Lean", "Test 2-turn kill", max_cycles=1, preset="p_vs_np_barriers")
    assert adv_seen == []
    with sqlite3.connect(str(tmp_path / "gates.db")) as conn:
        row = conn.execute("SELECT reason FROM dead_ends WHERE session_id='s_kill_lean' ORDER BY dead_id DESC LIMIT 1").fetchone()
        assert row and row[0] == "missing_lean4_skeleton"
