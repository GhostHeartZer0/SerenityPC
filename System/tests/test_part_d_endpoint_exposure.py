"""Tests for Part D: Endpoint Exposure, Mail-Call Bypass, Peer Metadata, Outbound Lvl, Wake-on-Mail & DeadLetter."""

import json
import os
import queue
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
for cand in (CURRENT_DIR, os.path.dirname(CURRENT_DIR), os.path.dirname(os.path.dirname(CURRENT_DIR))):
    if cand and cand not in sys.path:
        sys.path.insert(0, cand)

from System.pqc_crypto import CTX_AUTH, verify_http_request_v2
from System.serenity_mail_courier import (
    CrossStateP2PTransport,
    InterSerenityEnvelope,
    Level2CourierAgent,
    LocalP2PHttpServer,
    PacketType,
    SerenityMailCrypto,
    SerenityMailboxVault,
    SubagentDiscoveryService,
)
from System.serenity_p2p_ui_wiring import handle_wake_on_mail, wire_serenity_app
from System.tool_registry import GemmaToolRegistry


class _FakeVault:
    def is_lock_enabled(self) -> bool:
        return True

    def is_locked(self) -> bool:
        return False

    def get_profile_age_hours(self) -> float:
        return 120.0

    def has_full_repo_read_access(self, min_age_hours: float = 72.0) -> bool:
        return True


class _FakeApp:
    def __init__(self, root_dir: str, orch_lvl: int = 6, config: dict = None):
        os.makedirs(root_dir, exist_ok=True)
        self.script_dir = root_dir
        self.vault_manager = _FakeVault()
        self.process_queue = queue.Queue()
        self.queue_handlers = {}
        self.orchestrator_persona_level = orch_lvl
        self.active_persona_level = orch_lvl
        self.config = {
            "username": "Tester",
            "offline_mode": False,
            "messaging_default_level": 2,
            "cecilia_escalation_gate": "popup",
            "endpoint_exposure": "active_only",
            "wake_on_mail": False,
        }
        if config:
            self.config.update(config)
        self.swap_calls = 0

    def get_active_username(self) -> str:
        return self.config["username"]

    def model_swap(self, *args, **kwargs):
        self.swap_calls += 1


class TestPartDEndpointExposure(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="serenity_part_d_")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _pair_nodes(self, courier_a: Level2CourierAgent, courier_b: Level2CourierAgent, ep_b: str = "", lvl_b=None):
        inv_a = CrossStateP2PTransport.generate_invite_code(
            peer_id=courier_a.mailbox.identity["peer_id"],
            display_name="NodeA",
            identity_keys=courier_a.mailbox.identity,
            persona_lvl=6,
            identity_display_name="NodeA Prime",
        )
        inv_b = CrossStateP2PTransport.generate_invite_code(
            peer_id=courier_b.mailbox.identity["peer_id"],
            display_name="NodeB",
            identity_keys=courier_b.mailbox.identity,
            endpoint_url=ep_b,
            persona_lvl=lvl_b,
            identity_display_name="NodeB Helper",
        )
        peer_a_on_b = courier_b.mailbox.register_peer_from_invite(inv_a)
        peer_b_on_a = courier_a.mailbox.register_peer_from_invite(inv_b)
        return peer_a_on_b, peer_b_on_a

    def test_active_only_vs_addressed_lvl_mail_call_bypass_and_pqc_reply(self):
        app_a = _FakeApp(os.path.join(self.tmp_dir, "a"), orch_lvl=6)
        app_b = _FakeApp(
            os.path.join(self.tmp_dir, "b"),
            orch_lvl=6,
            config={"endpoint_exposure": "active_only", "wake_on_mail": True, "mail_call_ttl_seconds": 300},
        )
        courier_a = Level2CourierAgent(app_a)
        courier_b = Level2CourierAgent(app_b)
        wake_events = []
        courier_b.wake_on_mail_hook = wake_events.append

        srv_b = LocalP2PHttpServer(courier=courier_b, host="127.0.0.1", port=0)
        app_b.p2p_http_server = srv_b
        self.assertTrue(srv_b.start())
        try:
            _, peer_b_on_a = self._pair_nodes(courier_a, courier_b, ep_b=srv_b.base_url, lvl_b=3)

            # 1. active_only: Lvl 3 route rejects with 403 while active is Lvl 6
            with self.assertRaises(urllib.error.HTTPError) as ctx_403:
                urllib.request.urlopen(f"http://127.0.0.1:{srv_b.port}/p2p/lvl/3", timeout=2.0)
            self.assertEqual(ctx_403.exception.code, 403)

            with urllib.request.urlopen(f"http://127.0.0.1:{srv_b.port}/p2p/lvl/6", timeout=2.0) as resp_6:
                self.assertEqual(resp_6.status, 200)

            # 2. addressed_lvl: inbound .smp targeting Lvl 3 transiently exposes Lvl 3, no model swap, fires wake_on_mail
            app_b.config["endpoint_exposure"] = "addressed_lvl"
            res_send = courier_a.dispatch_s2s_packet(
                peer_query=peer_b_on_a["peer_id"],
                packet_type=PacketType.PEER_MAIL,
                subject="Mail-Call Bypass",
                body="Deliver to Lvl 3 without swap",
                target_level=3,
            )
            # Send explicitly to /p2p/lvl/3 and verify PQC v2 signed HTTP response
            rpc_body = json.dumps({
                "jsonrpc": "2.0",
                "id": "call_1",
                "method": "serenity/receive_smp",
                "params": {"sender_id": courier_a.mailbox.identity["peer_id"], "smp_payload": res_send["smp_payload"]},
            }).encode("utf-8")
            req = urllib.request.Request(
                f"http://127.0.0.1:{srv_b.port}/p2p/lvl/3",
                data=rpc_body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            # Note: first send via dispatch_s2s_packet went to base_url -> /p2p/s2s (admitted), so test a fresh packet on /p2p/lvl/3
            res_send2 = courier_a.dispatch_s2s_packet(
                peer_query=peer_b_on_a["peer_id"],
                packet_type=PacketType.PEER_MAIL,
                subject="Direct Lvl3 Route",
                body="Hit /p2p/lvl/3 directly",
                target_level=3,
            )
            # Manually post a fresh packet to /p2p/lvl/3 with offline peer endpoint cleared so it doesn't hit /p2p/s2s first
            with courier_a.mailbox._get_connection() as conn:
                conn.execute("UPDATE peers SET endpoint_url = '' WHERE peer_id = ?", (peer_b_on_a["peer_id"],))
                conn.commit()
            res_send3 = courier_a.dispatch_s2s_packet(
                peer_query=peer_b_on_a["peer_id"],
                packet_type=PacketType.PEER_MAIL,
                subject="Route Lvl3",
                body="Fresh packet for /p2p/lvl/3",
                target_level=3,
            )
            rpc_body3 = json.dumps({
                "jsonrpc": "2.0",
                "id": "call_3",
                "method": "serenity/receive_smp",
                "params": {"sender_id": courier_a.mailbox.identity["peer_id"], "smp_payload": res_send3["smp_payload"]},
            }).encode("utf-8")
            req3 = urllib.request.Request(
                f"http://127.0.0.1:{srv_b.port}/p2p/lvl/3",
                data=rpc_body3,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req3, timeout=2.0) as resp3:
                raw_resp = resp3.read()
                resp_json = json.loads(raw_resp.decode("utf-8"))
                self.assertEqual(resp3.status, 200)
                node_b_pub = SerenityMailCrypto._coerce_pub_v2(courier_b.mailbox.identity["s2s_keys"])
                self.assertTrue(
                    verify_http_request_v2(node_b_pub, dict(resp3.headers), "RESPONSE", "/p2p/lvl/3", raw_resp, ctx=CTX_AUTH)
                )
            self.assertEqual(resp_json["result"]["target_level"], 3)
            self.assertEqual(resp_json["result"]["responder"]["persona_lvl"], 3)
            self.assertEqual(resp_json["result"]["responder"]["identity_display_name"], courier_b.mailbox.identity["display_name"])
            self.assertEqual(app_b.swap_calls, 0)
            self.assertEqual(app_b.active_persona_level, 6)
            self.assertTrue(srv_b.is_lvl_exposed(3))
            self.assertGreaterEqual(len(wake_events), 1)
            self.assertEqual(wake_events[-1]["target_level"], 3)

            # Drain unread messages for Lvl 3 -> transient exposure deregisters
            with courier_b.mailbox._get_connection() as conn:
                ids = [r[0] for r in conn.execute("SELECT id FROM mailbox_messages WHERE folder='inbox' AND target_level=3").fetchall()]
            for mid in ids:
                courier_b.mailbox.mark_message_read(mid)
            drained = srv_b.prune_drained_exposures(courier_b.mailbox)
            self.assertIn(3, drained)
            self.assertFalse(srv_b.is_lvl_exposed(3))
        finally:
            srv_b.stop()

    def test_all_lvls_and_discovery_route_mapping_no_collision(self):
        app_b = _FakeApp(
            os.path.join(self.tmp_dir, "all"),
            orch_lvl=6,
            config={
                "endpoint_exposure": "all_lvls",
                "cecilia_escalation_gate": "one_way_mirror",
                "serenitydev_mcp_url": "http://127.0.0.1:8002/mcp",
            },
        )
        courier_b = Level2CourierAgent(app_b)
        srv_b = LocalP2PHttpServer(courier=courier_b, host="127.0.0.1", port=0)
        app_b.p2p_http_server = srv_b
        self.assertTrue(srv_b.start())
        try:
            self.assertEqual(srv_b.get_exposed_levels(), [1, 2, 3, 4, 5, 6])
            app_b.config["cecilia_escalation_gate"] = "popup"
            self.assertEqual(srv_b.get_exposed_levels(), [1, 2, 3, 4, 5, 6, 7])

            courier_b._refresh_discovery_book()
            # Lvl 3 keeps SerenityDev 8002, while local_lvl3 points to /p2p/lvl/3
            self.assertEqual(courier_b.discovery_service.resolve(target_lvl=3), "http://127.0.0.1:8002/mcp")
            self.assertEqual(courier_b.discovery_service.resolve(peer_id="local_lvl3"), f"http://127.0.0.1:{srv_b.port}/p2p/lvl/3")
            self.assertEqual(courier_b.discovery_service.resolve(target_lvl=5), f"http://127.0.0.1:{srv_b.port}/p2p/lvl/5")
        finally:
            srv_b.stop()

    def test_peers_schema_migration_backfill_and_invite_backcompat(self):
        db_path = os.path.join(self.tmp_dir, "legacy_peers.db")
        with sqlite3.connect(db_path) as conn:
            conn.execute("""
                CREATE TABLE peers (
                    peer_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    app_edition TEXT DEFAULT 'SerenityPC-Legacy',
                    endpoint_url TEXT DEFAULT '',
                    dead_drop_path TEXT DEFAULT '',
                    x25519_public_hex TEXT DEFAULT '',
                    ed25519_public_hex TEXT DEFAULT '',
                    fingerprint TEXT DEFAULT '',
                    shared_passphrase TEXT DEFAULT '',
                    trust_status TEXT DEFAULT 'trusted',
                    created_at INTEGER NOT NULL,
                    last_seen INTEGER DEFAULT 0
                )
            """)
            conn.execute(
                "INSERT INTO peers (peer_id, display_name, app_edition, created_at) VALUES (?, ?, ?, ?)",
                ("cecilia_p", "cecilia", "SerenityPC-Lvl7", 1000),
            )
            conn.execute(
                "INSERT INTO peers (peer_id, display_name, app_edition, created_at) VALUES (?, ?, ?, ?)",
                ("prime_p", "serenity_prime", "SerenityPC-Main", 1000),
            )
            conn.commit()

        vault = SerenityMailboxVault(db_path=db_path)
        cec = vault.get_peer("cecilia_p")
        pri = vault.get_peer("prime_p")
        self.assertEqual(cec["persona_lvl"], 7)
        self.assertEqual(cec["identity_display_name"], "cecilia")
        self.assertEqual(pri["persona_lvl"], 6)
        self.assertEqual(pri["identity_display_name"], "serenity_prime")

        inv = CrossStateP2PTransport.generate_invite_code(
            peer_id=vault.identity["peer_id"],
            display_name="PrimeNode",
            identity_keys=vault.identity,
            persona_lvl=6,
            identity_display_name="Serenity Prime",
        )
        parsed = CrossStateP2PTransport.parse_invite_code(inv)
        self.assertEqual(parsed["persona_lvl"], 6)
        self.assertEqual(parsed["identity_display_name"], "Serenity Prime")

    def test_outbound_dest_lvl_and_courier_lvl_and_unclamped_trusted_receive(self):
        app_a = _FakeApp(os.path.join(self.tmp_dir, "out_a"), orch_lvl=6)
        app_b = _FakeApp(
            os.path.join(self.tmp_dir, "out_b"),
            orch_lvl=7,
            config={"endpoint_exposure": "addressed_lvl", "cecilia_escalation_gate": "popup"},
        )
        courier_a = Level2CourierAgent(app_a)
        courier_b = Level2CourierAgent(app_b)

        inv_b = CrossStateP2PTransport.generate_invite_code(
            peer_id=courier_b.mailbox.identity["peer_id"],
            display_name="Cecilia",
            identity_keys=courier_b.mailbox.identity,
            persona_lvl=7,
            identity_display_name="Cecilia (Lvl 7)",
        )
        inv_a = CrossStateP2PTransport.generate_invite_code(
            peer_id=courier_a.mailbox.identity["peer_id"],
            display_name="PrimeNode",
            identity_keys=courier_a.mailbox.identity,
            persona_lvl=6,
            identity_display_name="Serenity Prime",
        )
        courier_a.mailbox.register_peer_from_invite(inv_b)
        courier_b.mailbox.register_peer_from_invite(inv_a)

        tr = GemmaToolRegistry(app_a)
        tr.courier = courier_a
        res = json.loads(tr.execute("send_peer_mail", {"peer_id": "Cecilia", "body": "Hello Lvl 7"}))
        self.assertEqual(res["target_level"], 7)

        # Verify sender.persona_lvl == 6 (orchestrator_persona_level) and trusted receive does NOT clamp 7 -> 2 when endpoint_exposure != active_only
        rec = courier_b.receive_smp_packet(res["smp_payload"])
        self.assertEqual(rec["status"], "admitted")
        self.assertEqual(rec["target_level"], 7)

        # Verify envelope sender metadata
        with courier_a.mailbox._get_connection() as conn:
            sent_row = conn.execute("SELECT * FROM mailbox_messages WHERE folder='sent'").fetchone()
            self.assertEqual(sent_row["target_level"], 7)

    def test_outbox_dead_letter_after_5_retries_and_wake_handler(self):
        app = _FakeApp(os.path.join(self.tmp_dir, "dl"), orch_lvl=6, config={"wake_on_mail": True})
        wire_serenity_app(app)
        handle_wake_on_mail(app, {"target_level": 3, "sender": "PeerX", "subject": "Ping"})
        self.assertEqual(len(app._wake_on_mail_notices), 1)

        courier = Level2CourierAgent(app)
        other_keys = SerenityMailCrypto.generate_dual_identity_keypair()["s2s_keys"]
        courier.mailbox.register_peer(
            peer_id="dead_peer",
            display_name="DeadPeer",
            endpoint_url="http://127.0.0.1:59998/mcp",
            x25519_public_hex=other_keys["x25519_public_hex"],
            ed25519_public_hex=other_keys["ed25519_public_hex"],
            kem_mlkem768_public_b64u=other_keys["kem_mlkem768_public_b64u"],
            sig_mldsa65_public_b64u=other_keys["sig_mldsa65_public_b64u"],
            fp_v2=other_keys["fp_v2"],
        )
        res = courier.dispatch_s2s_packet("dead_peer", PacketType.PEER_MAIL, "Subj", "Body")
        pkt_id = res["packet_id"]

        # Simulate 5 failed retry attempts via poll_deaddrop_and_outbox(force_retry=True)
        for i in range(5):
            courier.poll_deaddrop_and_outbox(force_retry=True)

        out_items = courier.mailbox.list_outbox()
        self.assertEqual(len(out_items), 1)
        self.assertEqual(out_items[0]["status"], "dead_letter")
        self.assertEqual(out_items[0]["retry_count"], 5)

        dl_file = os.path.join(courier.mailbox.mailbox_dir, "DeadLetter", f"{pkt_id}.md")
        self.assertTrue(os.path.isfile(dl_file))
        with open(dl_file, "r", encoding="utf-8") as fp:
            self.assertIn(pkt_id, fp.read())

        tr = GemmaToolRegistry(app)
        tr.courier = courier
        mb_out = json.loads(tr.execute("check_serenity_mailbox", {"folder": "outbox", "sync_deaddrop": False}))
        self.assertEqual(mb_out["count"], 1)
        self.assertEqual(mb_out["items"][0]["status"], "dead_letter")


if __name__ == "__main__":
    unittest.main()
