# System/tests/test_p2p_http_listener.py
"""Tests for LocalP2PHttpServer and TurboVec semantic_vault schema compatibility."""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.request
from unittest.mock import MagicMock

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
for cand in (CURRENT_DIR, os.path.dirname(CURRENT_DIR), os.path.dirname(os.path.dirname(CURRENT_DIR))):
    if cand and cand not in sys.path:
        sys.path.insert(0, cand)

from System.kv_manager import TurboVecIndex
from System.serenity_mail_courier import CrossStateP2PTransport, LocalP2PHttpServer


class TestLocalP2PHttpServer(unittest.TestCase):
    def test_rejects_non_loopback_host(self):
        with self.assertRaises(ValueError):
            LocalP2PHttpServer(host="0.0.0.0", port=0)

    def test_health_and_receive_smp_dispatch(self):
        mock_courier = MagicMock()
        mock_courier.mailbox.identity = {"peer_id": "serenity_prime"}
        mock_courier.receive_smp_packet.return_value = {"status": "received", "packet_id": "pkt_1"}

        srv = LocalP2PHttpServer(courier=mock_courier, host="127.0.0.1", port=0)
        self.assertTrue(srv.start())
        try:
            self.assertTrue(srv.is_running)
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/health", timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(body["status"], "ok")
                self.assertEqual(body["peer_id"], "serenity_prime")

            ok, msg = CrossStateP2PTransport.send_over_https(
                endpoint_url=srv.endpoint_url,
                encrypted_smp_b64="c21wX3Rlc3Q=",
                sender_id="cecilia",
                packet_id="pkt_1",
            )
            self.assertTrue(ok)
            self.assertIn("HTTP 200", msg)
            mock_courier.receive_smp_packet.assert_called_once_with(
                smp_b64="c21wX3Rlc3Q=",
                sender_hint="cecilia",
            )
        finally:
            srv.stop(timeout=1.5)
            self.assertFalse(srv.is_running)

    def test_http_hardening_host_content_type_auth_and_bad_smp(self):
        mock_courier = MagicMock()
        mock_courier.mailbox.identity = {"peer_id": "serenity_prime"}
        mock_courier.receive_smp_packet.side_effect = ValueError("Malformed SMP")

        srv = LocalP2PHttpServer(courier=mock_courier, host="127.0.0.1", port=0, auth_token="secret-tok")
        self.assertTrue(srv.start())
        try:
            base = f"http://127.0.0.1:{srv.port}/mcp"
            # 1. Bad Host -> 403
            req_host = urllib.request.Request(base, data=b"{}", headers={"Host": "evil.example", "Content-Type": "application/json"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as ctx_host:
                urllib.request.urlopen(req_host, timeout=2.0)
            self.assertEqual(ctx_host.exception.code, 403)

            # 2. Non-JSON Content-Type -> 415
            req_ct = urllib.request.Request(base, data=b"{}", headers={"Content-Type": "text/plain"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as ctx_ct:
                urllib.request.urlopen(req_ct, timeout=2.0)
            self.assertEqual(ctx_ct.exception.code, 415)

            # 3. Missing auth token -> 401
            body = json.dumps({"jsonrpc": "2.0", "id": "1", "method": "serenity/receive_smp", "params": {"smp_payload": "bad"}}).encode("utf-8")
            req_noauth = urllib.request.Request(base, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as ctx_auth:
                urllib.request.urlopen(req_noauth, timeout=2.0)
            self.assertEqual(ctx_auth.exception.code, 401)

            # 4. Valid auth + malformed SMP (ValueError) -> 400
            req_bad_smp = urllib.request.Request(
                base,
                data=body,
                headers={"Content-Type": "application/json", "Authorization": "Bearer secret-tok"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx_smp:
                urllib.request.urlopen(req_bad_smp, timeout=2.0)
            self.assertEqual(ctx_smp.exception.code, 400)
        finally:
            srv.stop(timeout=1.5)


class TestTurboVecSemanticVaultSchema(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="turbovec_sv_test_")
        self.db_path = os.path.join(self.tmp_dir, "semantic_vault.db")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_reads_insight_column_without_insight_text_error(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE distilled_insights ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "insight TEXT NOT NULL, "
            "concept_family TEXT DEFAULT 'general', "
            "timestamp INTEGER NOT NULL)"
        )
        cur.execute(
            "CREATE TABLE interaction_history ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "user_input TEXT NOT NULL, "
            "final_response TEXT, "
            "timestamp INTEGER NOT NULL)"
        )
        cur.execute(
            "INSERT INTO distilled_insights (insight, concept_family, timestamp) VALUES (?, ?, ?)",
            ("Always preserve markdown indentation in fluff trimmer.", "architecture", 1000),
        )
        cur.execute(
            "INSERT INTO interaction_history (user_input, final_response, timestamp) VALUES (?, ?, ?)",
            ("How is P2P wired?", "LocalP2PHttpServer listens on 127.0.0.1:8006/mcp.", 1001),
        )
        conn.commit()
        conn.close()

        idx = object.__new__(TurboVecIndex)
        texts, meta = idx._read_semantic_vault_chunks(self.db_path)
        self.assertEqual(len(texts), 2)
        self.assertEqual(meta[0]["role"], "insight")
        self.assertIn("markdown indentation", texts[0])
        self.assertEqual(meta[1]["role"], "assistant")
        self.assertIn("LocalP2PHttpServer", texts[1])


if __name__ == "__main__":
    unittest.main()
