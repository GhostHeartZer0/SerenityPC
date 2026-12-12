"""
PQC v2 Migration & Cross-Platform Known-Answer Test (KAT) Suite.

Covers:
1. 100% of Docs/pqc_test_vectors.json (all 5 groups + all 4 negative tamper cases).
2. VaultManager v1 PBKDF2 + SERENITY_ENCZ_V1 -> atomic v2 Argon2id + SERENITY_ENCZ_V2 migration.
3. SerenityMailCrypto v2 .smp (0x11 & 0x12), v1 .smp read-only decrypt, serenity-peer://v2/ invites,
   HMAC-fallback removal, and tampered ML-DSA-65 / Ed25519 rejection.
4. SerenityMailboxVault & SemanticVault on-disk pqc_v2: SQLite ciphertext + legacy plaintext read compatibility.
"""

import base64
import contextlib
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from System.pqc_crypto import (
    CTX_ENVELOPE,
    ENCZ_V2_MAGIC,
    IdentityPrivateV2,
    IdentityPublicV2,
    PQC_V2_KDF_ARGON2ID,
    PQC_V2_KDF_OS_HKDF,
    PQC_V2_PREFIX,
    SECRET_V2_PREFIX,
    SMP_V2_MAGIC,
    b64u_decode,
    b64u_encode,
    bridge_decrypt_frame,
    bridge_derive_session_keys,
    compute_vault_verifier_v2,
    derive_argon2id_key,
    encz_v2_decrypt,
    hybrid_kem_decapsulate,
    hybrid_sign,
    hybrid_verify,
    json_v2_open,
    secret_v2_decrypt,
    sign_http_request_v2,
    smp_v2_decrypt,
    verify_http_request_v2,
)
from System.semantic_vault import SemanticVault
from System.serenity_mail_courier import (
    CrossStateP2PTransport,
    InterSerenityEnvelope,
    PacketType,
    SerenityMailCrypto,
    SerenityMailboxVault,
)
from System.vault_manager import VaultManager

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VECTORS_PATH = os.path.join(REPO_ROOT, "Docs", "pqc_test_vectors.json")


class TestPQCWireVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(VECTORS_PATH, "r", encoding="utf-8") as fp:
            cls.vectors = json.load(fp)

    def _load_priv(self, name: str) -> IdentityPrivateV2:
        seeds = self.vectors["identity_v2"][name]["private_seeds_hex"]
        return IdentityPrivateV2(
            kem_x25519_sk=bytes.fromhex(seeds["kem_x25519_sk"]),
            kem_mlkem768_seed=bytes.fromhex(seeds["kem_mlkem768_seed"]),
            sig_ed25519_sk=bytes.fromhex(seeds["sig_ed25519_sk"]),
            sig_mldsa65_seed=bytes.fromhex(seeds["sig_mldsa65_seed"]),
        )

    def test_1_identity_v2_vectors(self):
        for name, d in self.vectors["identity_v2"].items():
            priv = self._load_priv(name)
            pub = priv.public_identity()
            pub_vec = IdentityPublicV2.from_dict(d["public_b64u"])
            self.assertEqual(pub.to_raw_bytes(), pub_vec.to_raw_bytes(), name)
            self.assertEqual(pub.fingerprint(), d["fp_v2"], name)
            self.assertEqual(pub.pk_bind().hex(), d["pk_bind_hex"], name)

    def test_2_argon2id_v2_vectors_and_floor(self):
        pw = self.vectors["argon2id_v2"]["password_utf8"]
        for profile in ("desktop", "mobile"):
            c = self.vectors["argon2id_v2"][profile]
            key = derive_argon2id_key(
                pw, b64u_decode(c["salt_b64u"]), c["m_kib"], c["t"], c["p"], c["len"]
            )
            self.assertEqual(key.hex(), c["derived_key_hex"], profile)
            self.assertEqual(compute_vault_verifier_v2(key), c["vault_verifier_v2"], profile)

        with self.assertRaises(ValueError):
            derive_argon2id_key(pw, os.urandom(16), m_kib=4096, t=3, p=1)
        with self.assertRaises(ValueError):
            derive_argon2id_key(pw, os.urandom(8), m_kib=65536, t=3, p=4)

    def test_3_hybrid_kem_v2_vectors(self):
        bob_priv = self._load_priv("bob")
        for vec in self.vectors["hybrid_kem_v2"]["vectors"]:
            aead_key = hybrid_kem_decapsulate(
                b64u_decode(vec["kem_ct_b64u"]),
                bob_priv,
                b64u_decode(vec["salt_b64u"]),
                vec["domain_label"].encode("ascii"),
            )
            self.assertEqual(aead_key.hex(), vec["aead_key_hex"], vec["producer"])

    def test_4_hybrid_sig_v2_matrix_and_negative_cases(self):
        alice_pub = IdentityPublicV2.from_dict(self.vectors["identity_v2"]["alice"]["public_b64u"])
        for vec in self.vectors["hybrid_sig_v2"]["matrix"]:
            ok = hybrid_verify(
                alice_pub,
                vec["ctx"],
                b64u_decode(vec["payload_b64u"]),
                b64u_decode(vec["sig_v2_b64u"]),
            )
            self.assertTrue(ok, f"{vec['producer']} {vec['ctx']}")

        for neg in self.vectors["hybrid_sig_v2"]["negative_cases"]:
            ok = hybrid_verify(
                alice_pub,
                neg["ctx"],
                b64u_decode(neg["payload_b64u"]),
                b64u_decode(neg["sig_v2_b64u"]),
            )
            self.assertFalse(ok, f"Negative case must fail: {neg['name']}")

    def test_5_envelopes_and_bridge_vectors(self):
        for encz in self.vectors["envelopes_v2"]["serenity_encz_v2"]:
            pt = encz_v2_decrypt(
                b64u_decode(encz["blob_b64u"]),
                bytes.fromhex(encz["key_hex"]),
                encz["context_id"],
            )
            self.assertEqual(pt, b64u_decode(encz["plaintext_b64u"]))

        bob_priv = self._load_priv("bob")
        alice_pub = IdentityPublicV2.from_dict(self.vectors["identity_v2"]["alice"]["public_b64u"])

        smp = self.vectors["envelopes_v2"]["serenity_smp_v2"]
        d1 = smp_v2_decrypt(
            smp["mode_0x11_argon2id"]["blob_b64u"],
            passphrase=smp["mode_0x11_argon2id"]["password_utf8"],
        )
        d2 = smp_v2_decrypt(smp["mode_0x12_hybrid_kem"]["blob_b64u"], own_priv=bob_priv)
        self.assertEqual(d1, smp["inner_envelope"])
        self.assertEqual(d2, smp["inner_envelope"])

        jv2 = self.vectors["envelopes_v2"]["serenity_json_v2"]
        pt_json = json_v2_open(jv2["envelope"], bob_priv, alice_pub)
        self.assertEqual(pt_json, b64u_decode(jv2["plaintext_b64u"]))

        sec = self.vectors["envelopes_v2"]["pqc_v2_secret"]
        pt_sec = secret_v2_decrypt(
            sec["sealed"], bytes.fromhex(sec["master_key_hex"]), sec["field_ctx"]
        )
        self.assertEqual(pt_sec, b64u_decode(sec["plaintext_b64u"]))

        bh = self.vectors["envelopes_v2"]["bridge_handshake_v2"]
        ch, sh = bh["client_hello"], bh["server_hello"]
        c_eph_x = X25519PrivateKey.from_private_bytes(bytes.fromhex(bh["client_eph_x25519_sk_hex"]))
        c_eph_m = MLKEM768PrivateKey.from_seed_bytes(bytes.fromhex(bh["client_eph_mlkem768_seed_hex"]))
        kem_to_c = b64u_decode(sh["kem_ct_to_client"])
        ss_eph_x = c_eph_x.exchange(X25519PublicKey.from_public_bytes(kem_to_c[:32]))
        ss_eph_m = c_eph_m.decapsulate(kem_to_c[32:])
        kem_to_m = b64u_decode(ch["kem_ct_to_master"])
        ss_st_x = X25519PrivateKey.from_private_bytes(bob_priv.kem_x25519_sk).exchange(
            X25519PublicKey.from_public_bytes(kem_to_m[:32])
        )
        ss_st_m = MLKEM768PrivateKey.from_seed_bytes(bob_priv.kem_mlkem768_seed).decapsulate(
            kem_to_m[32:]
        )
        keys = bridge_derive_session_keys(
            ch, b64u_decode(sh["server_nonce"]), kem_to_c, sh["session_id"],
            ss_eph_m, ss_eph_x, ss_st_m, ss_st_x,
        )
        self.assertEqual(keys["transcript_hash"].hex(), bh["transcript_hash_hex"])
        self.assertEqual(keys["c2s_key"].hex(), bh["c2s_key_hex"])
        self.assertEqual(keys["s2c_key"].hex(), bh["s2c_key_hex"])
        self.assertEqual(keys["c2s_iv_prefix"].hex(), bh["c2s_iv_prefix_hex"])
        self.assertEqual(keys["s2c_iv_prefix"].hex(), bh["s2c_iv_prefix_hex"])
        self.assertEqual(keys["auth_key"].hex(), bh["auth_key_hex"])
        self.assertEqual(
            bridge_decrypt_frame(bh["c2s_frame"], b"C2S", keys["c2s_key"], keys["c2s_iv_prefix"], sh["session_id"], 0),
            b64u_decode(bh["c2s_plaintext_b64u"]),
        )
        self.assertEqual(
            bridge_decrypt_frame(bh["s2c_frame"], b"S2C", keys["s2c_key"], keys["s2c_iv_prefix"], sh["session_id"], 0),
            b64u_decode(bh["s2c_plaintext_b64u"]),
        )

    def test_6_http_auth_v2_roundtrip(self):
        alice_priv = self._load_priv("alice")
        alice_pub = alice_priv.public_identity()
        body = b'{"prompt":"status"}'
        hdrs = sign_http_request_v2(alice_priv, "POST", "/mcp", body=body, timestamp=1796544000)
        self.assertTrue(
            verify_http_request_v2(alice_pub, hdrs, "POST", "/mcp", body=body, now_ts=1796544010)
        )
        self.assertFalse(
            verify_http_request_v2(alice_pub, hdrs, "POST", "/mcp", body=body, now_ts=1796544100)
        )


class TestVaultAndCourierPQCMigration(unittest.TestCase):
    def test_vault_v1_pbkdf2_to_v2_argon2id_atomic_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist_dir = os.path.join(tmp, "History")
            sys_dir = os.path.join(tmp, "System")
            os.makedirs(hist_dir, exist_ok=True)
            os.makedirs(sys_dir, exist_ok=True)

            password = "LegacyVaultPassword2026!"
            salt = secrets.token_bytes(16)
            v1_key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 250_000)
            v1_verifier = hashlib.sha256(v1_key + b"SERENITY_VAULT_VERIFIER_TAG").hexdigest()

            with open(os.path.join(sys_dir, "vault_state.json"), "w", encoding="utf-8") as fp:
                json.dump({
                    "lock_enabled": True,
                    "salt_hex": salt.hex(),
                    "verifier_hash": v1_verifier,
                    "auto_lock_seconds": 0,
                }, fp)

            sample_msgs = [{"role": "user", "content": "Preserve this legacy turn!"}]
            v1_magic = b"SERENITY_ENCZ_V1"
            nonce = secrets.token_bytes(12)
            ct = AESGCM(v1_key).encrypt(nonce, zlib.compress(json.dumps(sample_msgs).encode("utf-8")), v1_magic)
            hist_path = os.path.join(hist_dir, "legacy_lvl1.history.encz")
            with open(hist_path, "wb") as fp:
                fp.write(v1_magic + nonce + ct)

            # Also seed legacy trim_pending_queue.encz
            q_nonce = secrets.token_bytes(12)
            q_plain = zlib.compress(json.dumps({"pending": [{"id": "q1"}]}).encode("utf-8"))
            q_ct = AESGCM(v1_key).encrypt(q_nonce, q_plain, v1_magic)
            q_path = os.path.join(sys_dir, "trim_pending_queue.encz")
            with open(q_path, "wb") as fp:
                fp.write(v1_magic + q_nonce + q_ct)

            vm = VaultManager(history_dir=hist_dir, state_dir=sys_dir)
            self.assertTrue(vm.is_locked())
            self.assertTrue(vm.unlock(password))
            self.assertFalse(vm.is_locked())

            # State upgraded to Argon2id v2
            with open(os.path.join(sys_dir, "vault_state.json"), "r", encoding="utf-8") as fp:
                st = json.load(fp)
            self.assertEqual(st["kdf_version"], 2)
            self.assertEqual(st["kdf_profile"], "argon2id-v2-std")
            self.assertTrue(st["verifier_v2"])

            # History & queue re-encrypted to SERENITY_ENCZ_V2 without data loss
            with open(hist_path, "rb") as fp:
                self.assertTrue(fp.read(16).startswith(ENCZ_V2_MAGIC))
            self.assertEqual(vm.read_history_messages(hist_path), sample_msgs)

            with open(q_path, "rb") as fp:
                q_raw = fp.read()
                self.assertTrue(q_raw.startswith(ENCZ_V2_MAGIC))
            self.assertEqual(
                json.loads(zlib.decompress(vm.decrypt_data(q_raw, context_id="trim_pending_queue")).decode("utf-8")),
                {"pending": [{"id": "q1"}]},
            )

            # .env pqc_v2: sealing & auto-unlock
            env_path = os.path.join(tmp, ".env")
            self.assertTrue(VaultManager.sync_env_storage_key(password, env_path=env_path, state_dir=sys_dir))
            with open(env_path, "r", encoding="utf-8") as fp:
                self.assertIn("pqc_v2:", fp.read())
            vm2 = VaultManager(history_dir=hist_dir, state_dir=sys_dir)
            self.assertFalse(vm2.is_locked())

    def test_courier_v2_smp_v1_readonly_invites_and_tamper(self):
        alice = SerenityMailCrypto.generate_identity_keypair()
        bob = SerenityMailCrypto.generate_identity_keypair()

        env = InterSerenityEnvelope(
            type=PacketType.PEER_MAIL.value,
            sender={"peer_id": "alice", "name": "Alice"},
            recipient={"peer_id": "bob", "target_lvl": 2},
            payload={"subject": "Hybrid PQC", "body": "X25519+ML-KEM-768 + Ed25519+ML-DSA-65"},
        )
        SerenityMailCrypto.sign_envelope(env, alice)
        self.assertEqual(env.protocol_version, 2)
        self.assertTrue(env.sig_v2)

        # Mode 0x12 Hybrid KEM
        smp_kem = SerenityMailCrypto.encrypt_smp(env, peer_pub_v2=bob)
        self.assertTrue(b64u_decode(smp_kem).startswith(SMP_V2_MAGIC))
        dec_kem = SerenityMailCrypto.decrypt_smp(smp_kem, own_priv_v2=bob)
        rec_env = InterSerenityEnvelope.from_dict(dec_kem)
        self.assertTrue(SerenityMailCrypto.verify_envelope_signature(rec_env, alice))

        # Tamper sig_v2 -> must reject
        raw_sig = bytearray(b64u_decode(rec_env.sig_v2))
        raw_sig[10] ^= 0xFF
        rec_env.sig_v2 = b64u_encode(bytes(raw_sig))
        self.assertFalse(SerenityMailCrypto.verify_envelope_signature(rec_env, alice))

        # Mode 0x11 Argon2id
        smp_pass = SerenityMailCrypto.encrypt_smp(env, passphrase="strong-p2p-passphrase")
        self.assertEqual(
            SerenityMailCrypto.decrypt_smp(smp_pass, passphrase="strong-p2p-passphrase")["payload"]["subject"],
            "Hybrid PQC",
        )

        # Read-only legacy SERENITY_SMP_V1\x00 decrypt
        v1_salt = os.urandom(16)
        v1_nonce = os.urandom(12)
        v1_key = SerenityMailCrypto.derive_passphrase_key("legacy-v1-pass", v1_salt)
        v1_aad = SerenityMailCrypto.HEADER_MAGIC + b"\x01" + v1_salt
        v1_ct = AESGCM(v1_key).encrypt(v1_nonce, zlib.compress(b'{"hello":"v1"}'), v1_aad)
        v1_b64 = base64.urlsafe_b64encode(SerenityMailCrypto.HEADER_MAGIC + b"\x01" + v1_salt + v1_nonce + v1_ct).decode("ascii")
        self.assertEqual(SerenityMailCrypto.decrypt_smp(v1_b64, passphrase="legacy-v1-pass"), {"hello": "v1"})

        # Invite v2 roundtrip + v1 HMAC rejection
        inv_v2 = CrossStateP2PTransport.generate_invite_code("alice", "Alice", alice)
        self.assertTrue(inv_v2.startswith("serenity-peer://v2/"))
        parsed = CrossStateP2PTransport.parse_invite_code(inv_v2)
        self.assertEqual(parsed["fp_v2"], alice["fp_v2"])
        with self.assertRaises(ValueError):
            CrossStateP2PTransport.parse_invite_code("serenity-peer://legacy_hmac_token")

    def test_sqlite_on_disk_pqc_v2_and_legacy_plaintext_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            mb_db = os.path.join(tmp, "serenity_mailbox.db")
            mb = SerenityMailboxVault(db_path=mb_db)
            mb.register_peer(peer_id="p1", display_name="PeerOne", shared_passphrase="peer-secret-value")

            with contextlib.closing(sqlite3.connect(mb_db)) as conn:
                row_id = conn.execute(
                    "SELECT x25519_private_hex, ed25519_private_hex, kem_mlkem768_seed_enc, sig_mldsa65_seed_enc FROM local_identity WHERE id = 1"
                ).fetchone()
                for col in row_id:
                    self.assertTrue(str(col).startswith(SECRET_V2_PREFIX))
                row_peer = conn.execute("SELECT shared_passphrase FROM peers WHERE peer_id = 'p1'").fetchone()
                self.assertTrue(str(row_peer[0]).startswith(SECRET_V2_PREFIX))

            self.assertEqual(mb.get_peer("p1")["shared_passphrase"], "peer-secret-value")

            sv_db = os.path.join(tmp, "semantic_vault.db")
            sv = SemanticVault(db_path=sv_db)
            sv.ingest_interaction("Secret user prompt", "Private thought stream", "Final response")
            sv.store_insight("Distilled secret worldview anchor", concept_family="relational_anchor")

            # Legacy plaintext row injected directly must still read cleanly
            with contextlib.closing(sqlite3.connect(sv_db)) as conn:
                row_ih = conn.execute("SELECT user_input, thought_stream, final_response FROM interaction_history").fetchone()
                for col in row_ih:
                    self.assertTrue(str(col).startswith(SECRET_V2_PREFIX))
                row_ins = conn.execute("SELECT insight FROM distilled_insights").fetchone()
                self.assertTrue(str(row_ins[0]).startswith(SECRET_V2_PREFIX))
                conn.execute(
                    "INSERT INTO distilled_insights (insight, emotional_shift, world_delta, concept_family, importance_weight, dominance_weight, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("Legacy plaintext insight row", "{}", "{}", "general", 1.0, 0.5, 1),
                )
                conn.commit()

            grounding = sv.get_recent_grounding(limit=5)
            texts = [g["insight"] for g in grounding]
            self.assertIn("Distilled secret worldview anchor", texts)
            self.assertIn("Legacy plaintext insight row", texts)

    def test_codeql_remediation_pbkdf2_cache_and_env_fail_closed(self):
        # 1. PBKDF2 cache key without fast-hashing passphrase
        salt_a = b"0123456789abcdef"
        salt_b = b"fedcba9876543210"
        k1 = SerenityMailCrypto.derive_passphrase_key("cache-pass-1", salt_a)
        k2 = SerenityMailCrypto.derive_passphrase_key("cache-pass-1", salt_a)
        k3 = SerenityMailCrypto.derive_passphrase_key("cache-pass-2", salt_a)
        k4 = SerenityMailCrypto.derive_passphrase_key("cache-pass-1", salt_b)
        self.assertEqual(len(k1), 32)
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)
        self.assertNotEqual(k1, k4)

        # 2. VaultManager.sync_env_storage_key must fail closed when PQC v2 is unavailable or sealing raises
        with tempfile.TemporaryDirectory() as tmp:
            env_path = os.path.join(tmp, ".env")
            sys_dir = os.path.join(tmp, "System")
            os.makedirs(sys_dir, exist_ok=True)

            with patch("System.vault_manager.PQC_V2_AVAILABLE", False):
                self.assertFalse(VaultManager.sync_env_storage_key("raw-secret", env_path=env_path, state_dir=sys_dir))
            self.assertFalse(os.path.exists(env_path))

            with patch("System.vault_manager.secret_v2_encrypt", side_effect=RuntimeError("seal boom")):
                self.assertFalse(VaultManager.sync_env_storage_key("raw-secret", env_path=env_path, state_dir=sys_dir))
            self.assertFalse(os.path.exists(env_path))

            # Already-sealed pqc_v2: value is validated and re-sealed cleanly
            self.assertEqual(PQC_V2_PREFIX, "pqc_v2:")
            self.assertEqual(SECRET_V2_PREFIX, PQC_V2_PREFIX)
            self.assertEqual(PQC_V2_KDF_ARGON2ID, 0x01)
            self.assertEqual(PQC_V2_KDF_OS_HKDF, 0x02)
            self.assertTrue(VaultManager.sync_env_storage_key("raw-secret", env_path=env_path, state_dir=sys_dir))
            with open(env_path, "r", encoding="utf-8") as fp:
                first_line = fp.read().strip()
            sealed_token = first_line.split("=", 1)[1]
            self.assertTrue(sealed_token.startswith(PQC_V2_PREFIX))

            self.assertTrue(VaultManager.sync_env_storage_key(sealed_token, env_path=env_path, state_dir=sys_dir))
            vm = VaultManager(history_dir=os.path.join(tmp, "History"), state_dir=sys_dir)
            self.assertEqual(vm.get_env_storage_key(env_path=env_path), "raw-secret")

    def test_b64u_strict_and_http_nonce_replay(self):
        from System.pqc_crypto import IdentityPrivateV2, sign_http_request_v2, verify_http_request_v2
        with self.assertRaises(ValueError):
            b64u_decode("abc+def/ghi=")

        priv = IdentityPrivateV2.generate()
        pub = priv.public_identity()
        hdrs = sign_http_request_v2(priv, "POST", "/mcp", b'{"ok":true}')
        self.assertTrue(verify_http_request_v2(pub, hdrs, "POST", "/mcp", b'{"ok":true}'))
        # Replayed nonce must be rejected
        self.assertFalse(verify_http_request_v2(pub, hdrs, "POST", "/mcp", b'{"ok":true}'))


if __name__ == "__main__":
    unittest.main()
