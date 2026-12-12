# System/tests/test_subagent_discovery.py
"""
Unit & Integration Tests for SubagentDiscoveryService (In-Memory Address Book),
CrossStateP2PTransport endpoint resolution, and Level2CourierAgent wiring.
"""

import json
import os
import queue
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
for cand in (CURRENT_DIR, os.path.dirname(CURRENT_DIR), os.path.dirname(os.path.dirname(CURRENT_DIR))):
    if cand and cand not in sys.path:
        sys.path.insert(0, cand)

from System.network_guard import disable_offline_mode, enable_offline_mode
from System.serenity_mail_courier import (
    CrossStateP2PTransport,
    Level2CourierAgent,
    PacketType,
    SerenityMailboxVault,
    SubagentDiscoveryService,
)


class _DummyVaultManager:
    def is_lock_enabled(self) -> bool:
        return True

    def is_locked(self) -> bool:
        return False

    def get_profile_age_hours(self) -> float:
        return 100.0

    def has_full_repo_read_access(self, min_age_hours: float = 72.0) -> bool:
        return True


class _DummyApp:
    def __init__(self, script_dir: str, config: dict | None = None):
        self.script_dir = script_dir
        self.vault_manager = _DummyVaultManager()
        self.process_queue = queue.Queue()
        self.config = config or {
            "username": "Chris",
            "offline_mode": False,
            "messaging_default_level": 2,
            "cecilia_p2p_mode": "quarantine_gate",
        }

    def get_active_username(self) -> str:
        return self.config["username"]


class TestSubagentDiscoveryService(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="serenity_discovery_test_")
        os.makedirs(os.path.join(self.tmp_dir, "Users", "Chris"), exist_ok=True)
        os.makedirs(os.path.join(self.tmp_dir, "Users", "Jesse"), exist_ok=True)
        CrossStateP2PTransport.attach_discovery_service(None)

    def tearDown(self):
        CrossStateP2PTransport.attach_discovery_service(None)
        disable_offline_mode()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_register_and_resolve_precedence(self):
        svc = SubagentDiscoveryService()
        svc.register(
            endpoint_url="https://peer-alpha.example.com/mcp",
            peer_id="peer_alpha",
            display_name="AlphaNode",
        )
        svc.register(
            endpoint_url="http://127.0.0.1:8005/mcp",
            target_lvl=5,
        )

        # Direct peer_id, case-insensitive display_name, and target_lvl
        self.assertEqual(svc.resolve(peer_id="peer_alpha"), "https://peer-alpha.example.com/mcp")
        self.assertEqual(svc.resolve(peer_id="alphanode"), "https://peer-alpha.example.com/mcp")
        self.assertEqual(svc.resolve(target_lvl=5), "http://127.0.0.1:8005/mcp")

        # peer_id takes precedence over target_lvl when both are provided
        self.assertEqual(
            svc.resolve(peer_id="peer_alpha", target_lvl=5),
            "https://peer-alpha.example.com/mcp",
        )
        # Fallback to target_lvl when peer_id is unknown
        self.assertEqual(
            svc.resolve(peer_id="unknown_peer", target_lvl=5),
            "http://127.0.0.1:8005/mcp",
        )

    def test_validation_rejects_bad_inputs(self):
        svc = SubagentDiscoveryService()
        with self.assertRaises(ValueError):
            svc.register(endpoint_url="ftp://bad.example.com", peer_id="p1")
        with self.assertRaises(ValueError):
            svc.register(endpoint_url="https://ok.example.com")  # missing peer_id & target_lvl
        with self.assertRaises(ValueError):
            svc.register(endpoint_url="https://ok.example.com", target_lvl=0)
        with self.assertRaises(ValueError):
            svc.register(endpoint_url="https://ok.example.com", target_lvl=8)
        with self.assertRaises(ValueError):
            svc.register(endpoint_url="https://ok.example.com", peer_id="p1", ttl_seconds=0)

    def test_ttl_expiry_prune_and_unregister(self):
        svc = SubagentDiscoveryService()
        entry = svc.register(
            endpoint_url="http://127.0.0.1:9001/mcp",
            peer_id="ephemeral_peer",
            target_lvl=4,
            ttl_seconds=0.05,
        )
        entry.updated_at = time.time() - 1.0  # force expired

        self.assertIsNone(svc.resolve(peer_id="ephemeral_peer"))
        self.assertIsNone(svc.resolve(target_lvl=4))

        svc.register(endpoint_url="http://127.0.0.1:9002/mcp", peer_id="p2", ttl_seconds=0.05).updated_at -= 1.0
        self.assertEqual(svc.prune_expired(), 1)

        svc.register(endpoint_url="http://127.0.0.1:9003/mcp", peer_id="p3", target_lvl=2)
        self.assertEqual(len(svc.list_entries()), 1)
        self.assertTrue(svc.unregister(peer_id="p3", target_lvl=2))
        self.assertEqual(len(svc.list_entries()), 0)

    def test_sync_from_mailbox_and_config(self):
        db_path = os.path.join(self.tmp_dir, "Users", "Chris", "serenity_mailbox.db")
        vault = SerenityMailboxVault(db_path=db_path)
        vault.register_peer(
            peer_id="trusted_peer",
            display_name="TrustedPeer",
            endpoint_url="https://trusted.example.com/mcp",
            trust_status="trusted",
        )
        vault.register_peer(
            peer_id="blocked_peer",
            display_name="BlockedPeer",
            endpoint_url="https://blocked.example.com/mcp",
            trust_status="blocked",
        )
        vault.register_peer(
            peer_id="offline_peer",
            display_name="OfflinePeer",
            endpoint_url="",
            trust_status="trusted",
        )

        subagents_json = os.path.join(self.tmp_dir, "subagents.json")
        with open(subagents_json, "w", encoding="utf-8") as fp:
            json.dump(
                {
                    "6": {"level": 6, "endpoint_url": "http://127.0.0.1:8006/mcp"},
                    "7": {"level": 7, "endpoint_url": "invalid-scheme"},
                },
                fp,
            )

        svc = SubagentDiscoveryService()
        total = svc.discover_all(
            mailbox=vault,
            config={
                "serenitydev_mcp_url": "http://127.0.0.1:8002/mcp",
                "subagent_endpoints": {
                    "4": "http://127.0.0.1:8004/mcp",
                    "helper_node": "http://127.0.0.1:8010/mcp",
                },
            },
            subagents_json_path=subagents_json,
        )

        self.assertEqual(total, 5)
        self.assertEqual(svc.resolve(peer_id="trusted_peer"), "https://trusted.example.com/mcp")
        self.assertIsNone(svc.resolve(peer_id="blocked_peer"))
        self.assertIsNone(svc.resolve(peer_id="offline_peer"))
        self.assertEqual(svc.resolve(target_lvl=3), "http://127.0.0.1:8002/mcp")
        self.assertEqual(svc.resolve(target_lvl=4), "http://127.0.0.1:8004/mcp")
        self.assertEqual(svc.resolve(peer_id="helper_node"), "http://127.0.0.1:8010/mcp")
        self.assertEqual(svc.resolve(target_lvl=6), "http://127.0.0.1:8006/mcp")
        self.assertIsNone(svc.resolve(target_lvl=7))

    def test_transport_send_over_https_resolves_from_discovery_and_respects_offline_mode(self):
        svc = SubagentDiscoveryService()
        svc.register(endpoint_url="http://127.0.0.1:8099", target_lvl=5)
        svc.register(endpoint_url="https://remote-peer.example.com/mcp", peer_id="remote_1")
        CrossStateP2PTransport.attach_discovery_service(svc)

        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read.return_value = b'{"jsonrpc":"2.0","result":{"ok":true}}'
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            ok, msg = CrossStateP2PTransport.send_over_https(
                encrypted_smp_b64="c21w",
                sender_id="chris_1",
                packet_id="pkt_1",
                target_lvl=5,
            )
            self.assertTrue(ok)
            self.assertIn("HTTP 200", msg)
            req = mock_open.call_args[0][0]
            self.assertEqual(req.full_url, "http://127.0.0.1:8099/mcp")

        # Offline mode still blocks non-loopback resolved endpoints
        enable_offline_mode()
        ok_off, msg_off = CrossStateP2PTransport.send_over_https(
            encrypted_smp_b64="c21w",
            sender_id="chris_1",
            packet_id="pkt_2",
            peer_id="remote_1",
        )
        self.assertFalse(ok_off)
        self.assertIn("Offline Mode", msg_off)

    def test_courier_dispatch_uses_discovery_for_peer_id_only(self):
        app = _DummyApp(
            self.tmp_dir,
            config={
                "username": "Chris",
                "offline_mode": False,
                "messaging_default_level": 2,
                "serenitydev_mcp_url": "http://127.0.0.1:8002/mcp",
                "subagent_endpoints": {"2": "http://127.0.0.1:8002/mcp"},
            },
        )
        courier = Level2CourierAgent(app=app)

        # Pair Jesse with NO endpoint_url in SQLite
        jesse_db = os.path.join(self.tmp_dir, "Users", "Jesse", "serenity_mailbox.db")
        jesse_vault = SerenityMailboxVault(db_path=jesse_db)
        invite = CrossStateP2PTransport.generate_invite_code(
            peer_id=jesse_vault.identity["peer_id"],
            display_name="Jesse",
            identity_keys=jesse_vault.identity,
            endpoint_url="",
        )
        courier.mailbox.register_peer_from_invite(invite)

        # 1. Even though target_lvl=2 exists in discovery_service, offline Jesse must NOT route to Lvl 2
        res_offline = courier.dispatch_peer_packet(
            peer_query="Jesse",
            packet_type=PacketType.PEER_MAIL,
            subject="Offline Check",
            body="Should queue.",
            target_level=2,
        )
        self.assertEqual(res_offline["status"], "queued_store_and_forward")

        # 2. Register Jesse's peer_id in discovery_service -> dispatch delivers live via HTTPS
        courier.discovery_service.register(
            endpoint_url="http://127.0.0.1:8091/mcp",
            peer_id=jesse_vault.identity["peer_id"],
            display_name="Jesse",
        )
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read.return_value = b'{"ok":true}'
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            res_live = courier.dispatch_peer_packet(
                peer_query="Jesse",
                packet_type=PacketType.PEER_MAIL,
                subject="Discovery Live",
                body="Delivered via Address Book.",
                target_level=2,
            )
            self.assertEqual(res_live["status"], "delivered_live")
            req = mock_open.call_args[0][0]
            self.assertEqual(req.full_url, "http://127.0.0.1:8091/mcp")


if __name__ == "__main__":
    unittest.main()
