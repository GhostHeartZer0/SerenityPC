"""Regression tests for same-instance S2S local Lvl-to-Lvl pairing, messaging, and runtime context."""

import json
import os
import queue
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from System.serenity_mail_courier import (
    Level2CourierAgent,
    LocalP2PHttpServer,
    SerenityMailboxVault,
    build_s2s_runtime_context,
)
from System.tool_registry import GemmaToolRegistry


class _FakeVault:
    def is_lock_enabled(self): return True
    def is_locked(self): return False
    def get_profile_age_hours(self): return 120.0
    def has_full_repo_read_access(self, min_age_hours=72.0): return True


def _make_app(tmp_path: Path, orch_lvl: int = 6, config=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    app = SimpleNamespace()
    app.script_dir = str(tmp_path)
    app.dirs = {"root": str(tmp_path), "Users": str(tmp_path / "Users")}
    app.vault_manager = _FakeVault()
    app.process_queue = queue.Queue()
    app.queue_handlers = {}
    app.orchestrator_persona_level = orch_lvl
    app.active_persona_level = orch_lvl
    app.swap_calls = 0
    app.model_swap = lambda *a, **kw: setattr(app, "swap_calls", app.swap_calls + 1)
    app.config = {
        "username": "Tester",
        "offline_mode": False,
        "endpoint_exposure": "addressed_lvl",
        "wake_on_mail": True,
        "cecilia_escalation_gate": "popup",
        "cecilia_delegation_mode": "shadow_wizard",
        "subagent_endpoints": {
            "1": "http://127.0.0.1:8001/mcp",
            "3": "http://127.0.0.1:8003/mcp",
            "7": "http://127.0.0.1:8007/mcp",
        },
    }
    if config:
        app.config.update(config)
    app.get_active_username = lambda: app.config["username"]
    return app


def test_same_instance_local_lvl_s2s_end_to_end_zero_otl(tmp_path):
    app = _make_app(tmp_path)
    courier = Level2CourierAgent(app)
    app.courier_agent = courier
    srv = LocalP2PHttpServer(courier=courier, host="127.0.0.1", port=0)
    app.p2p_http_server = srv
    assert srv.start()
    try:
        reg = GemmaToolRegistry(app)
        reg.courier = courier
        pair_res = json.loads(reg.execute("pair_serenity_peer", {"action": "pair_local_level"}))
        assert pair_res["status"] == "local_levels_paired"
        assert pair_res["count"] == 7

        peers_res = json.loads(reg.execute("pair_serenity_peer", {"action": "list_peers"}))
        assert peers_res["status"] == "ok"
        assert any(p["peer_id"] == "local_lvl3" and p.get("persona_lvl") == 3 and p.get("has_pqc_s2s") for p in peers_res["peers"])

        # Prime (Lvl 6) sends S2S message to Lvl 3 over live loopback HTTP + PQC v2 auth with ZERO OTL swap
        send_res = json.loads(reg.execute("send_peer_message", {
            "peer_id": "lvl3",
            "message": "Stage these audit findings without swapping models.",
        }))
        assert send_res["status"] in ("delivered_live", "delivered_local"), send_res
        assert app.swap_calls == 0

        # Lvl 3 runtime context sees unread S2S message immediately
        ctx3 = build_s2s_runtime_context(app, 3)
        assert "[S2S INBOX — Lvl 3 has 1 unread message(s)]" in ctx3
        assert "Stage these audit findings" in ctx3

        # check_serenity_mailbox with target_level=3 and mark_read=True reads & drains transient exposure
        mb_res = json.loads(reg.execute("check_serenity_mailbox", {
            "folder": "inbox",
            "target_level": 3,
            "unread_only": True,
            "mark_read": True,
        }))
        assert mb_res["count"] == 1
        assert mb_res["messages"][0]["target_level"] == 3
        assert mb_res["messages"][0]["is_read"] == 1
        assert not srv.is_lvl_exposed(3)
    finally:
        srv.stop()


def test_heal_stale_self_and_orphan_loopback_peers(tmp_path):
    app = _make_app(tmp_path)
    vault = SerenityMailboxVault(db_path=str(tmp_path / "Users" / "Tester" / "serenity_mailbox.db"))
    ident = vault.identity
    # Insert stale pre-PQC self row and orphan dead-port cecilia row
    vault.register_peer(
        peer_id=ident["peer_id"],
        display_name="Tester",
        ed25519_public_hex="00" * 32,
        x25519_public_hex="11" * 32,
        fingerprint="deadbeef",
        allow_overwrite=True,
    )
    vault.register_peer(
        peer_id="cecilia",
        display_name="Cecilia",
        endpoint_url="http://127.0.0.1:8007/mcp",
        ed25519_public_hex="22" * 32,
        x25519_public_hex="33" * 32,
        fingerprint="orphan77",
        allow_overwrite=True,
    )
    vault.sync_local_level_peers("http://127.0.0.1:8006")
    self_peer = vault.get_peer(ident["peer_id"])
    cec_peer = vault.get_peer("cecilia")
    assert self_peer["fp_v2"] == ident["fp_v2"]
    assert cec_peer["endpoint_url"] == "http://127.0.0.1:8006/p2p/lvl/7"
    assert cec_peer["fp_v2"] == ident["fp_v2"]
