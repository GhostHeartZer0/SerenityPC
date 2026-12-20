"""Part E Escalation Gates regression & matrix tests."""

import json
import os
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from System.budget_limits import BudgetTracker, estimate_escalation_cost
from System.orchestration_manager import OrchestrationManager
from System.serenity_mail_courier import CrossStateP2PTransport, InterSerenityEnvelope, Level2CourierAgent, PacketType


def _make_orch_app(tmp_path: Path, config=None, is_cpu_only: bool = True):
    app = types.SimpleNamespace()
    app.config = dict(config or {})
    app.dirs = {"root": str(tmp_path)}
    app.script_dir = str(tmp_path)
    app.is_cpu_only = is_cpu_only
    app.gpu_handle = None
    app.orchestrator_persona_level = 6
    app.active_persona_level = 6
    app.current_model_tier = "transcendent"
    app.model_paths = {"transcendent": "fake.gguf", "fast": "fake.gguf"}
    app.model = None
    app.model_path = "fake.gguf"
    app.root = None
    app.budget_tracker = BudgetTracker(app)
    app.stop_process = types.SimpleNamespace(is_set=lambda: False)
    return app


def test_subagent_escalation_gate_three_rungs_and_cap(tmp_path):
    # 1. Off (default): refused
    app = _make_orch_app(tmp_path, {"subagent_escalation_gate": "off"})
    mgr = OrchestrationManager(app)
    res_off = mgr.request_escalation(2, 5, "Need deeper reasoning")
    assert res_off["ok"] is False
    assert res_off["status"] == "escalation_refused"
    assert res_off["gate"] == "subagent_escalation_gate"

    # 2. Popup: headless returns False -> refused; callback True -> granted
    app.config["subagent_escalation_gate"] = "popup"
    res_head = mgr.request_escalation(2, 5, "Need deeper reasoning")
    assert res_head["ok"] is False

    app._confirm_escalation_callback = lambda _t, msg: "CPU / RAM mode" in msg
    res_pop = mgr.request_escalation(2, 5, "Need deeper reasoning")
    assert res_pop["ok"] is True
    assert res_pop["grant"]["one_shot"] is True
    assert res_pop["grant"]["to_lvl"] == 5

    # 3. On + legacy "open" alias + session escalation cap
    app.config["subagent_escalation_gate"] = "open"
    app.config["max_session_escalations"] = 2
    assert app.budget_tracker.escalation_count == 1
    res_on = mgr.request_escalation(2, 5, "Second escalation")
    assert res_on["ok"] is True
    assert app.budget_tracker.escalation_count == 2

    res_cap = mgr.request_escalation(2, 5, "Third escalation over cap")
    assert res_cap["ok"] is False
    assert res_cap["status"] == "escalation_cap_reached"


def test_cecilia_escalation_gate_four_rungs_and_strict_lvl7_separation(tmp_path):
    # Even with subagent_escalation_gate="on", Lvl 7 MUST still follow cecilia_escalation_gate
    app = _make_orch_app(tmp_path, {
        "subagent_escalation_gate": "on",
        "cecilia_escalation_gate": "one_way_mirror",
    })
    mgr = OrchestrationManager(app)
    r1 = mgr.request_escalation(6, 7, "Escalate to Cecilia")
    assert r1["ok"] is False
    assert r1["gate"] == "cecilia_escalation_gate"
    assert r1["rung"] == "one_way_mirror"

    # Rung 2: prime_portal (deny then approve)
    app.config["cecilia_escalation_gate"] = "prime_portal"
    app._prime_portal_triage = lambda f, t, rsn, ctx: (False, "Not warranted")
    r2_deny = mgr.request_escalation(5, 7, "Need Cecilia", context="raw")
    assert r2_deny["ok"] is False
    assert r2_deny["rung"] == "prime_portal"

    app._prime_portal_triage = lambda f, t, rsn, ctx: (True, "Curated packet")
    r2_ok = mgr.request_escalation(5, 7, "Need Cecilia", context="raw")
    assert r2_ok["ok"] is True
    assert r2_ok["curated_context"] == "Curated packet"

    # Rung 3: popup
    app.config["cecilia_escalation_gate"] = "popup"
    app._confirm_escalation_callback = lambda t, m: "Are you sure?" in m
    r3_ok = mgr.request_escalation(6, 7, "Direct check")
    assert r3_ok["ok"] is True
    assert r3_ok["rung"] == "popup"

    # Rung 4: open_gate
    app.config["cecilia_escalation_gate"] = "open_gate"
    r4_ok = mgr.request_escalation(6, 7, "Direct")
    assert r4_ok["ok"] is True
    assert r4_ok["rung"] == "open_gate"


def test_cycle_guard_and_run_subagent_grant_and_ledger(tmp_path):
    app = _make_orch_app(tmp_path, {"subagent_escalation_gate": "on"})
    app._run_blocking_inference = lambda msgs, params, **kw: "Completed via grant."
    mgr = OrchestrationManager(app)

    # Depth >= max_recursion_depth (default 8) blocked; depth=2 is allowed for recursion!
    r_depth2 = mgr.request_escalation(3, 5, "Depth 2 allowed", depth=2)
    assert r_depth2["ok"] is True

    r_deep = mgr.request_escalation(3, 5, "Too deep", depth=8)
    assert r_deep["ok"] is False
    assert r_deep["gate"] == "recursion_limit"

    # run_subagent without grant when Lvl 2 -> Lvl 5 is not visible
    denied = mgr.run_subagent(orchestrator_level=2, subagent_level=5, task_description="Analyze")
    assert denied["ok"] is False
    assert "[ACCESS DENIED]" in denied["output"]

    # run_subagent with one-shot grant
    esc = mgr.request_escalation(2, 5, "Analyze")
    assert esc["ok"] is True
    granted = mgr.run_subagent(
        orchestrator_level=2,
        subagent_level=5,
        task_description="Analyze",
        escalation_grant=esc["grant"],
    )
    assert granted["ok"] is True
    assert "Completed via grant." in granted["output"]

    # Audit ledger written cleanly to System/Logs/escalation_ledger.jsonl
    ledger = tmp_path / "System" / "Logs" / "escalation_ledger.jsonl"
    assert ledger.exists()
    lines = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= 2
    assert any(entry.get("status") == "escalation_granted" for entry in lines)


def test_estimate_escalation_cost_cpu_safe():
    assert estimate_escalation_cost(None, 5) == "CPU / RAM mode"
    dummy = types.SimpleNamespace(is_cpu_only=True, gpu_handle=None)
    assert estimate_escalation_cost(dummy, 7) == "CPU / RAM mode"


def test_prime_portal_async_p2p_staging_no_swap(tmp_path):
    # Sender A -> Receiver B (prime_portal): stages packet in pending_prime_review at Lvl 6
    class _Vault:
        def is_lock_enabled(self): return True
        def is_locked(self): return False
        def get_profile_age_hours(self): return 120.0
        def has_full_repo_read_access(self, min_age_hours=72.0): return True

    app_a = _make_orch_app(tmp_path / "a", {"username": "Alice"})
    app_a.vault_manager = _Vault()
    app_b = _make_orch_app(tmp_path / "b", {
        "username": "Bob",
        "cecilia_escalation_gate": "prime_portal",
        "endpoint_exposure": "active_only",
    })
    app_b.vault_manager = _Vault()

    courier_a = Level2CourierAgent(app_a)
    courier_b = Level2CourierAgent(app_b)
    inv_a = CrossStateP2PTransport.generate_invite_code(
        peer_id=courier_a.mailbox.identity["peer_id"],
        display_name="Alice",
        identity_keys=courier_a.mailbox.identity,
        persona_lvl=6,
        identity_display_name="Alice",
    )
    courier_b.mailbox.register_peer_from_invite(inv_a)
    inv_b = CrossStateP2PTransport.generate_invite_code(
        peer_id=courier_b.mailbox.identity["peer_id"],
        display_name="Bob",
        identity_keys=courier_b.mailbox.identity,
        persona_lvl=7,
        identity_display_name="Cecilia",
    )
    peer_b = courier_a.mailbox.register_peer_from_invite(inv_b)

    pkt = courier_a.dispatch_s2s_packet(
        peer_query=peer_b["peer_id"],
        packet_type=PacketType.PEER_MAIL,
        subject="For Cecilia",
        body="Please review",
        target_level=7,
    )
    res = courier_b.receive_smp_packet(pkt["smp_payload"])
    assert res["status"] == "pending_prime_review"
    assert res["target_level"] == 6
    assert res["final_target_level"] == 7
