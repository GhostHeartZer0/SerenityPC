"""
Unit & integration tests for PQC Dual-Identity (S2S vs U2U),
HTTP route channel enforcement (/p2p/s2s, /p2p/u2u),
offline Dead-Drop / outbox delivery, and proxy dropdown UI delegation.
"""

import json
import os
import queue
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
for cand in (CURRENT_DIR, os.path.dirname(CURRENT_DIR), os.path.dirname(os.path.dirname(CURRENT_DIR))):
    if cand and cand not in sys.path:
        sys.path.insert(0, cand)

from System.pqc_crypto import (
    CHANNEL_S2S,
    CHANNEL_U2U,
    CTX_AUTH_S2S,
    CTX_AUTH_U2U,
    CTX_ENVELOPE_S2S,
    CTX_ENVELOPE_U2U,
    DualIdentityV2,
    IdentityPrivateV2,
    KEM_DOMAIN_S2S,
    KEM_DOMAIN_U2U,
    channel_crypto_domains,
    smp_v2_open_hybrid,
    smp_v2_seal_hybrid,
)
from System.serenity_mail_courier import (
    CrossStateP2PTransport,
    ExchangeMode,
    InterSerenityEnvelope,
    Level2CourierAgent,
    LocalP2PHttpServer,
    PacketType,
    SerenityMailCrypto,
    SerenityMailboxVault,
)
from System.serenity_p2p_ui_wiring import (
    handle_subagent_done,
    handle_subagent_spawn,
    handle_subagent_stream,
)


class _DummyVault:
    def __init__(self, age_hours: float = 100.0):
        self._age = age_hours

    def is_lock_enabled(self) -> bool:
        return True

    def is_locked(self) -> bool:
        return False

    def get_profile_age_hours(self) -> float:
        return self._age

    def has_full_repo_read_access(self, min_age_hours: float = 72.0) -> bool:
        return self._age >= min_age_hours


class _DummyApp:
    def __init__(self, root_dir: str):
        os.makedirs(root_dir, exist_ok=True)
        self.script_dir = root_dir
        self.vault_manager = _DummyVault(100.0)
        self.process_queue = queue.Queue()
        self.config = {
            "username": "Tester",
            "offline_mode": False,
            "messaging_default_level": 2,
            "cecilia_escalation_gate": "popup",
        }

    def get_active_username(self) -> str:
        return self.config["username"]


class TestDualIdentityAndOffline(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="serenity_dual_id_")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_dual_identity_derivation_and_domain_separation(self):
        seed = os.urandom(32)
        dual1 = DualIdentityV2.from_master_seed(seed)
        dual2 = DualIdentityV2.from_master_seed(seed)
        self.assertEqual(dual1.s2s.to_raw_bytes(), dual2.s2s.to_raw_bytes())
        self.assertEqual(dual1.u2u.to_raw_bytes(), dual2.u2u.to_raw_bytes())
        self.assertNotEqual(dual1.s2s_public().fingerprint(), dual1.u2u_public().fingerprint())

        self.assertEqual(channel_crypto_domains("s2s"), (CTX_ENVELOPE_S2S, KEM_DOMAIN_S2S, CTX_AUTH_S2S))
        self.assertEqual(channel_crypto_domains("u2u"), (CTX_ENVELOPE_U2U, KEM_DOMAIN_U2U, CTX_AUTH_U2U))
        with self.assertRaises(ValueError):
            channel_crypto_domains("invalid")
        with self.assertRaises(ValueError):
            IdentityPrivateV2.derive_from_master_seed(b"short", "s2s")

        pkt = smp_v2_seal_hybrid({"hello": "u2u"}, dual1.u2u_public(), kem_domain=KEM_DOMAIN_U2U)
        opened = smp_v2_open_hybrid(pkt, own_priv=dual1.u2u, kem_domain=KEM_DOMAIN_U2U)
        self.assertEqual(opened["hello"], "u2u")
        with self.assertRaises(Exception):
            smp_v2_open_hybrid(pkt, own_priv=dual1.u2u, kem_domain=KEM_DOMAIN_S2S)

    def test_vault_dual_identity_and_legacy_migration(self):
        db_path = os.path.join(self.tmp_dir, "legacy.db")
        mb_dir = os.path.join(self.tmp_dir, "mb_legacy")
        # Create a legacy v1/v2 DB without master_seed_enc or u2u columns
        with sqlite3.connect(db_path) as conn:
            conn.execute("""
                CREATE TABLE local_identity (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    peer_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    app_edition TEXT DEFAULT 'SerenityPC-Main',
                    x25519_private_hex TEXT NOT NULL,
                    x25519_public_hex TEXT NOT NULL,
                    ed25519_private_hex TEXT NOT NULL,
                    ed25519_public_hex TEXT NOT NULL,
                    kem_mlkem768_seed_enc TEXT DEFAULT '',
                    kem_mlkem768_public_b64u TEXT DEFAULT '',
                    sig_mldsa65_seed_enc TEXT DEFAULT '',
                    sig_mldsa65_public_b64u TEXT DEFAULT '',
                    fp_v2 TEXT DEFAULT '',
                    fingerprint TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
            """)
            legacy_keys = SerenityMailCrypto.generate_identity_keypair()
            conn.execute(
                """
                INSERT INTO local_identity (
                    id, peer_id, display_name, x25519_private_hex, x25519_public_hex,
                    ed25519_private_hex, ed25519_public_hex,
                    kem_mlkem768_seed_enc, kem_mlkem768_public_b64u,
                    sig_mldsa65_seed_enc, sig_mldsa65_public_b64u,
                    fp_v2, fingerprint, created_at
                ) VALUES (1, ?, 'Legacy', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1000)
                """,
                (
                    f"serenity_{legacy_keys['fp_v2'][:12]}",
                    legacy_keys["x25519_private_hex"],
                    legacy_keys["x25519_public_hex"],
                    legacy_keys["ed25519_private_hex"],
                    legacy_keys["ed25519_public_hex"],
                    legacy_keys["kem_mlkem768_seed_hex"],
                    legacy_keys["kem_mlkem768_public_b64u"],
                    legacy_keys["sig_mldsa65_seed_hex"],
                    legacy_keys["sig_mldsa65_public_b64u"],
                    legacy_keys["fp_v2"],
                    legacy_keys["fp_v2"],
                ),
            )
            conn.commit()

        vault = SerenityMailboxVault(db_path=db_path, mailbox_dir=mb_dir)
        ident = vault.identity
        self.assertEqual(ident["s2s_fp_v2"], legacy_keys["fp_v2"])
        self.assertTrue(ident["u2u_fp_v2"])
        self.assertNotEqual(ident["s2s_fp_v2"], ident["u2u_fp_v2"])
        self.assertTrue(ident["master_seed_hex"])

    def test_s2s_vs_u2u_channel_separation_and_http_routes(self):
        app_a = _DummyApp(os.path.join(self.tmp_dir, "node_a"))
        app_b = _DummyApp(os.path.join(self.tmp_dir, "node_b"))
        courier_a = Level2CourierAgent(app_a)
        courier_b = Level2CourierAgent(app_b)

        srv_b = LocalP2PHttpServer(courier=courier_b, host="127.0.0.1", port=0)
        self.assertTrue(srv_b.start())
        try:
            inv_a = CrossStateP2PTransport.generate_invite_code(
                peer_id=courier_a.mailbox.identity["peer_id"],
                display_name="NodeA",
                identity_keys=courier_a.mailbox.identity,
            )
            inv_b = CrossStateP2PTransport.generate_invite_code(
                peer_id=courier_b.mailbox.identity["peer_id"],
                display_name="NodeB",
                identity_keys=courier_b.mailbox.identity,
                endpoint_url=srv_b.endpoint_url,
            )
            peer_a_on_b = courier_b.mailbox.register_peer_from_invite(inv_a)
            peer_b_on_a = courier_a.mailbox.register_peer_from_invite(inv_b)
            self.assertTrue(peer_a_on_b["u2u_fp_v2"])
            self.assertNotEqual(peer_a_on_b["s2s_fp_v2"], peer_a_on_b["u2u_fp_v2"])

            # 1. Dispatch S2S over HTTP (/p2p/s2s)
            res_s2s = courier_a.dispatch_s2s_packet(
                peer_query=peer_b_on_a["peer_id"],
                packet_type=PacketType.PEER_MAIL,
                subject="S2S Job",
                body="Run diagnostic",
            )
            self.assertEqual(res_s2s["status"], "delivered_live")
            self.assertEqual(res_s2s["channel"], "s2s")

            # 2. Dispatch U2U over HTTP (/p2p/u2u)
            res_u2u = courier_a.dispatch_u2u_message(
                peer_query=peer_b_on_a["peer_id"],
                subject="Hello friend",
                body="User-to-user direct note",
            )
            self.assertEqual(res_u2u["status"], "delivered_live")
            self.assertEqual(res_u2u["channel"], "u2u")

            # 3. Cross-channel rejection: U2U packet cannot be received on expected_channel="s2s"
            with self.assertRaises(ValueError):
                courier_b.receive_smp_packet(res_u2u["smp_payload"], expected_channel="s2s")
            with self.assertRaises(ValueError):
                courier_b.receive_smp_packet(res_s2s["smp_payload"], expected_channel="u2u")

            # 4. Verify channels stored in mailbox_messages on B
            with courier_b.mailbox._get_connection() as conn:
                rows = conn.execute(
                    "SELECT channel, msg_type FROM mailbox_messages WHERE folder='inbox' ORDER BY id ASC"
                ).fetchall()
                channels = [r["channel"] for r in rows]
                self.assertEqual(channels, ["s2s", "u2u"])
        finally:
            srv_b.stop()

    def test_offline_deaddrop_and_outbox_queue_isolation(self):
        app_a = _DummyApp(os.path.join(self.tmp_dir, "off_a"))
        app_b = _DummyApp(os.path.join(self.tmp_dir, "off_b"))
        courier_a = Level2CourierAgent(app_a)
        courier_b = Level2CourierAgent(app_b)

        inv_a = CrossStateP2PTransport.generate_invite_code(
            peer_id=courier_a.mailbox.identity["peer_id"],
            display_name="OffA",
            identity_keys=courier_a.mailbox.identity,
        )
        inv_b = CrossStateP2PTransport.generate_invite_code(
            peer_id=courier_b.mailbox.identity["peer_id"],
            display_name="OffB",
            identity_keys=courier_b.mailbox.identity,
        )
        courier_b.mailbox.register_peer_from_invite(inv_a)
        peer_b = courier_a.mailbox.register_peer_from_invite(inv_b)

        # Path safety checks on set_peer_dead_drop
        with self.assertRaises(ValueError):
            courier_a.mailbox.set_peer_dead_drop(peer_b["peer_id"], "../escape")
        with self.assertRaises(ValueError):
            courier_a.mailbox.set_peer_dead_drop(peer_b["peer_id"], "C:\\Windows\\System32")

        # 1. No endpoint and no dead_drop_path -> queued_offline (never 'pending')
        res_q = courier_a.dispatch_u2u_message(peer_b["peer_id"], "Offline1", "Body1")
        self.assertEqual(res_q["status"], "queued_store_and_forward")
        out_rows = courier_a.mailbox.list_outbox(("queued_offline",))
        self.assertEqual(len(out_rows), 1)
        self.assertEqual(courier_a.mailbox.list_outbox(("pending",)), [])

        # 2. Configure external Dead-Drop folder -> delivered_deaddrop
        ext_dd = os.path.join(self.tmp_dir, "usb_sync_drop")
        courier_a.mailbox.set_peer_dead_drop(peer_b["peer_id"], ext_dd, create_if_missing=True)
        res_dd = courier_a.dispatch_u2u_message(peer_b["peer_id"], "USB Note", "Body2")
        self.assertEqual(res_dd["status"], "delivered_deaddrop")
        smp_files = [f for f in os.listdir(ext_dd) if f.endswith(".smp")]
        self.assertEqual(len(smp_files), 1)

        # 3. Copy .smp to B's DeadDrop and poll while offline_mode=True
        b_dd = os.path.join(courier_b.mailbox.mailbox_dir, "DeadDrop")
        os.makedirs(b_dd, exist_ok=True)
        with open(os.path.join(ext_dd, smp_files[0]), "r", encoding="utf-8") as src:
            with open(os.path.join(b_dd, smp_files[0]), "w", encoding="utf-8") as dst:
                dst.write(src.read())

        with patch("System.serenity_mail_courier.is_offline_mode", return_value=True):
            poll_res = courier_b.poll_deaddrop_and_outbox()
        self.assertEqual(poll_res["imported_count"], 1)
        self.assertEqual(poll_res["imported"][0]["result"]["channel"], "u2u")

    def test_subagent_proxy_dropdown_delegation(self):
        app = MagicMock()
        app.config = {"subagent_dropdown_mode": "per_subagent"}
        app._subagent_ui_registry = {}
        app._create_proxy_dropdown = MagicMock()
        app._append_proxy_dropdown = MagicMock()
        app._close_proxy_dropdown = MagicMock()

        handle_subagent_spawn(app, {"subagent_id": "sa_1", "label": "Courier", "level": 2})
        app._create_proxy_dropdown.assert_called_once()
        handle_subagent_stream(app, {"subagent_id": "sa_1", "chunk": "Working..."})
        app._append_proxy_dropdown.assert_called_once_with("sa_block_sa_1", "  Working...")
        handle_subagent_done(app, {"subagent_id": "sa_1", "duration_ms": 250.0})
        app._close_proxy_dropdown.assert_called_once()


class TestDeadDropRepairDedupeAndBackoff(unittest.TestCase):
    """Regression tests for the 2026-12-17 dead-drop fix:
    stale Hub-root dead_drop_path self-heal, session log dedupe, and
    bounded backoff for endpoint-less packets with unavailable dead drops."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="serenity_dd_fix_")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _make_vault(self, profile="Tester"):
        db_path = os.path.join(self.tmp_dir, "Serenities", "Users", profile, "serenity_mailbox.db")
        return SerenityMailboxVault(db_path=db_path)

    def _add_peer(self, vault, peer_id):
        import time as _time
        with vault._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO peers (peer_id, display_name, created_at) VALUES (?, ?, ?)",
                (peer_id, "Peer-" + peer_id, int(_time.time() * 1000)),
            )
            conn.commit()

    def test_reanchor_helper_is_segment_aware(self):
        self.assertEqual(
            SerenityMailboxVault._reanchor_legacy_hub_path(r"C:\a\Hub\Serenities\b\c"),
            r"C:\a\Serenities\b\c",
        )
        self.assertEqual(SerenityMailboxVault._reanchor_legacy_hub_path(r"C:\a\MyHubSerenities\b"), "")
        self.assertEqual(SerenityMailboxVault._reanchor_legacy_hub_path(r"C:\a\Hub\Other\b"), "")
        self.assertEqual(SerenityMailboxVault._reanchor_legacy_hub_path(""), "")

    def test_repair_reanchors_legacy_hub_stale_row(self):
        vault = self._make_vault()
        self._add_peer(vault, "peer_legacy")
        self._add_peer(vault, "peer_other")
        users_root = os.path.dirname(os.path.dirname(vault.db_path))
        legacy = os.path.join(self.tmp_dir, "Hub", "Serenities", "Users", "Tester", "Mailbox", "DeadDrop")
        other_missing = os.path.join(self.tmp_dir, "no_such_root", "DeadDrop")
        self.assertFalse(os.path.isdir(legacy))
        with vault._get_connection() as conn:
            conn.execute("UPDATE peers SET dead_drop_path = ? WHERE peer_id = ?", (legacy, "peer_legacy"))
            conn.execute("UPDATE peers SET dead_drop_path = ? WHERE peer_id = ?", (other_missing, "peer_other"))
            conn.commit()

        repaired = vault.repair_stale_dead_drops()
        self.assertEqual(len(repaired), 1)
        self.assertEqual(repaired[0]["peer_id"], "peer_legacy")
        expected_new = os.path.join(users_root, "Tester", "Mailbox", "DeadDrop")
        self.assertEqual(os.path.normcase(repaired[0]["new_path"]), os.path.normcase(expected_new))
        self.assertTrue(os.path.isdir(expected_new))
        row = vault.get_peer("peer_legacy")
        self.assertEqual(os.path.normcase(str(row["dead_drop_path"])), os.path.normcase(expected_new))
        # Non-legacy missing path must be left untouched (no blind re-anchoring)
        self.assertEqual(vault.get_peer("peer_other")["dead_drop_path"], other_missing)

    def test_dedupe_log_and_bounded_backoff(self):
        import time as _time
        vault = self._make_vault()
        err_log = os.path.join(self.tmp_dir, "err.txt")
        msg_log = os.path.join(self.tmp_dir, "msg.txt")
        app = _DummyApp(os.path.join(self.tmp_dir, "app"))
        with patch("System.serenity_mail_courier.is_offline_mode", return_value=False):
            courier = Level2CourierAgent(
                app, mailbox=vault, error_log_path=err_log, message_log_path=msg_log
            )
            self._add_peer(vault, "peer_nodd")
            missing_dd = os.path.join(self.tmp_dir, "nowhere", "DeadDrop")
            with vault._get_connection() as conn:
                conn.execute(
                    "UPDATE peers SET dead_drop_path = ?, endpoint_url = '' WHERE peer_id = ?",
                    (missing_dd, "peer_nodd"),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO outbox_queue "
                    "(packet_id, peer_id, smp_payload, smp_file_path, retry_count, status, created_at, next_retry_at, channel) "
                    "VALUES (?, ?, ?, '', 0, 'pending', ?, 0, 's2s')",
                    ("pkt_dd_1", "peer_nodd", "ZGlkLW5vdC1kZWxpdmVy", int(_time.time() * 1000)),
                )
                conn.commit()

            courier.poll_deaddrop_and_outbox()
            with vault._get_connection() as conn:
                row1 = dict(conn.execute(
                    "SELECT retry_count, status, next_retry_at FROM outbox_queue WHERE packet_id = 'pkt_dd_1'"
                ).fetchone())
            self.assertEqual(row1["retry_count"], 1)
            self.assertEqual(row1["status"], "pending")
            self.assertGreater(row1["next_retry_at"], 0)

            # Second poll: row is held by backoff; log must contain exactly one DEAD_DROP_MISSING
            courier.poll_deaddrop_and_outbox()
            contents = ""
            if os.path.exists(err_log):
                with open(err_log, "r", encoding="utf-8") as f:
                    contents = f.read()
            self.assertEqual(contents.count("DEAD_DROP_MISSING"), 1)

            # Near retry cap: next failure must dead-letter the packet
            with vault._get_connection() as conn:
                conn.execute(
                    "UPDATE outbox_queue SET retry_count = 4, next_retry_at = 0 WHERE packet_id = 'pkt_dd_1'"
                )
                conn.commit()
            courier.poll_deaddrop_and_outbox()
            with vault._get_connection() as conn:
                row2 = dict(conn.execute(
                    "SELECT retry_count, status FROM outbox_queue WHERE packet_id = 'pkt_dd_1'"
                ).fetchone())
            self.assertEqual(row2["status"], "dead_letter")
            self.assertEqual(row2["retry_count"], 5)
            dl_dir = os.path.join(vault.mailbox_dir, "DeadLetter")
            dl_files = [f for f in os.listdir(dl_dir) if f.endswith(".md")] if os.path.isdir(dl_dir) else []
            self.assertEqual(len(dl_files), 1)


if __name__ == "__main__":
    unittest.main()
