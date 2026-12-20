"""Part F S2S pairing matrix tests (GhostHeartZer0 -> Serenity Prime, Cecilia 4-rung gate,
Mail-call bypass, all_lvls exposure, DeadLetter, and DeadDrop sync).
"""

import json
import os
import sys
import types
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from System.serenity_mail_courier import (
    CrossStateP2PTransport,
    InterSerenityEnvelope,
    Level2CourierAgent,
    LocalP2PHttpServer,
    PacketType,
)


class _Vault:
    def is_lock_enabled(self): return True
    def is_locked(self): return False
    def get_profile_age_hours(self): return 120.0
    def has_full_repo_read_access(self, min_age_hours=72.0): return True


def _make_node(root: Path, username: str, orch_lvl: int = 6, config=None):
    root.mkdir(parents=True, exist_ok=True)
    app = types.SimpleNamespace()
    app.script_dir = str(root)
    app.dirs = {"root": str(root)}
    app.vault_manager = _Vault()
    app.orchestrator_persona_level = orch_lvl
    app.active_persona_level = orch_lvl
    app.swap_calls = 0
    app.model_swap = lambda *a, **kw: setattr(app, "swap_calls", app.swap_calls + 1)
    app.config = {
        "username": username,
        "offline_mode": False,
        "messaging_default_level": 2,
        "cecilia_escalation_gate": "one_way_mirror",
        "endpoint_exposure": "active_only",
        "wake_on_mail": True,
        "mail_call_ttl_seconds": 300,
    }
    if config:
        app.config.update(config)
    return app, Level2CourierAgent(app)


def _pair(courier_a: Level2CourierAgent, lvl_a: int, name_a: str, courier_b: Level2CourierAgent, lvl_b: int, name_b: str, ep_b: str = "", dd_b: str = ""):
    inv_a = CrossStateP2PTransport.generate_invite_code(
        peer_id=courier_a.mailbox.identity["peer_id"],
        display_name=name_a,
        identity_keys=courier_a.mailbox.identity,
        persona_lvl=lvl_a,
        identity_display_name=name_a,
    )
    inv_b = CrossStateP2PTransport.generate_invite_code(
        peer_id=courier_b.mailbox.identity["peer_id"],
        display_name=name_b,
        identity_keys=courier_b.mailbox.identity,
        endpoint_url=ep_b,
        persona_lvl=lvl_b,
        identity_display_name=name_b,
    )
    courier_b.mailbox.register_peer_from_invite(inv_a)
    peer_b = courier_a.mailbox.register_peer_from_invite(inv_b)
    if dd_b:
        courier_a.mailbox.set_peer_dead_drop(peer_b["peer_id"], dd_b)
    return peer_b


def test_part_f_s2s_matrix_end_to_end(tmp_path):
    # 1. GhostHeartZer0 -> Serenity Prime (addressed Lvl 6)
    app_gh, c_gh = _make_node(tmp_path / "gh", "GhostHeartZer0", orch_lvl=6)
    app_sp, c_sp = _make_node(tmp_path / "sp", "Serenity Prime", orch_lvl=6, config={"endpoint_exposure": "addressed_lvl"})
    srv_sp = LocalP2PHttpServer(courier=c_sp, host="127.0.0.1", port=0)
    app_sp.p2p_http_server = srv_sp
    assert srv_sp.start()
    try:
        peer_sp = _pair(c_gh, 6, "GhostHeartZer0", c_sp, 6, "Serenity Prime", ep_b="")
        pkt = c_gh.dispatch_s2s_packet(peer_sp["peer_id"], PacketType.PEER_MAIL, "Ping Prime", "Hello Prime", target_level=6)
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv_sp.port}/p2p/lvl/6",
            data=json.dumps({
                "jsonrpc": "2.0", "id": "p1", "method": "serenity/receive_smp",
                "params": {"sender_id": c_gh.mailbox.identity["peer_id"], "smp_payload": pkt["smp_payload"]},
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        res = body["result"]
        assert res["status"] == "admitted"
        assert res["responder"]["persona_lvl"] == 6
        assert app_sp.swap_calls == 0

        # 2. Mail-call bypass to Lvl 3 while active is Lvl 6
        wake_hits = []
        c_sp.wake_on_mail_hook = wake_hits.append
        pkt3 = c_gh.dispatch_s2s_packet(peer_sp["peer_id"], PacketType.PEER_MAIL, "Bypass Lvl 3", "Hi L3", target_level=3)
        r3 = c_sp.receive_smp_packet(pkt3["smp_payload"])
        assert r3["status"] == "admitted"
        assert r3["target_level"] == 3
        assert len(wake_hits) == 1
        assert app_sp.swap_calls == 0
        srv_sp.deregister_lvl_transient(3)
        assert 3 not in srv_sp.get_exposed_levels()

        # 3. all_lvls exposure
        app_sp.config["endpoint_exposure"] = "all_lvls"
        assert set(srv_sp.get_exposed_levels()) >= {1, 2, 3, 4, 5, 6}
    finally:
        srv_sp.stop()

    # 4. Node -> Cecilia across all 4 cecilia_escalation_gate rungs
    app_cec, c_cec = _make_node(tmp_path / "cec", "Cecilia", orch_lvl=7, config={"endpoint_exposure": "active_only"})
    peer_cec = _pair(c_gh, 6, "GhostHeartZer0", c_cec, 7, "Cecilia")
    for rung, expected_status, expected_lvl in [
        ("one_way_mirror", "quarantined", None),
        ("prime_portal", "pending_prime_review", 6),
        ("popup", "admitted", 2),
        ("open_gate", "admitted", 7),
    ]:
        app_cec.config["cecilia_escalation_gate"] = rung
        pkt_c = c_gh.dispatch_s2s_packet(peer_cec["peer_id"], PacketType.PEER_MAIL, f"Rung {rung}", "Body", target_level=7)
        rc = c_cec.receive_smp_packet(pkt_c["smp_payload"])
        assert rc["status"] == expected_status
        if expected_lvl is not None:
            assert rc["target_level"] == expected_lvl

    # 5. DeadLetter (>= 5 retries) & valid DeadDrop sync
    app_dead, c_dead = _make_node(tmp_path / "dead", "OfflineNode", orch_lvl=6)
    peer_dead = _pair(c_gh, 6, "GhostHeartZer0", c_dead, 6, "OfflineNode", ep_b="http://127.0.0.1:1")
    res_fail = c_gh.dispatch_s2s_packet(peer_dead["peer_id"], PacketType.PEER_MAIL, "Unreachable", "Test retry")
    pid = res_fail["packet_id"]
    for _ in range(5):
        c_gh.poll_deaddrop_and_outbox(force_retry=True)
    dl_file = Path(c_gh.mailbox.mailbox_dir) / "DeadLetter" / f"{pid}.md"
    assert dl_file.is_file()

    # Valid DeadDrop sync: GhostHeartZer0 -> OfflineNode's DeadDrop folder
    dd_dir = os.path.join(c_dead.mailbox.mailbox_dir, "DeadDrop")
    os.makedirs(dd_dir, exist_ok=True)
    peer_dd = _pair(c_gh, 6, "GhostHeartZer0", c_dead, 6, "OfflineNode", ep_b="", dd_b=dd_dir)
    res_dd = c_gh.dispatch_s2s_packet(peer_dd["peer_id"], PacketType.PEER_MAIL, "DeadDrop OK", "Sync body")
    assert res_dd.get("status") == "delivered_deaddrop"
    sync_res = c_dead.poll_deaddrop_and_outbox()
    with c_dead.mailbox._get_connection() as _conn:
        _inbox_cnt = _conn.execute("SELECT COUNT(*) FROM mailbox_messages WHERE folder='inbox'").fetchone()[0]
    assert _inbox_cnt >= 1 or sync_res.get("ingested", 0) >= 1
