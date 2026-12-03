"""
Test: Vault Security, Multi-Root Archive Indexing, Lock Purge & Fluff Trimming Fallback
Validates AES-256-GCM encryption, PBKDF2-HMAC-SHA256 derivation, tamper rejection,
multi-root TurboVec indexing across History/, Users/<profile>/, and extended_archive_dir,
VaultManager.lock() RAM purge, and FluffTrimmer deterministic fallback.
"""

import os
import sys
import json
import zlib
import sqlite3
import contextlib
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from System.vault_manager import VaultManager, DISCLAIMER_WARNING_TEXT
from System.kv_manager import KVManager, TurboVecIndex
from System.fluff_trimmer import StyleTransplanter, FluffTrimmer, extract_critical_tokens
from System.serenity_mail_courier import SerenityEnvResolver


class TestVaultManager(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.history_dir = os.path.join(self.temp_dir.name, "History")
        self.state_dir = os.path.join(self.temp_dir.name, "System")
        os.makedirs(self.history_dir, exist_ok=True)
        os.makedirs(self.state_dir, exist_ok=True)
        self.vault = VaultManager(history_dir=self.history_dir, state_dir=self.state_dir)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_disclaimer_present(self):
        self.assertIn("CRITICAL SECURITY & DATA LOSS WARNING", DISCLAIMER_WARNING_TEXT)
        self.assertIn("NO BACKDOOR", DISCLAIMER_WARNING_TEXT)

    def test_password_lifecycle_and_verification(self):
        self.assertFalse(self.vault.is_lock_enabled())
        self.assertFalse(self.vault.is_locked())
        success, msg = self.vault.set_password("SerenitySecret2026!")
        self.assertTrue(success, msg)
        self.assertTrue(self.vault.is_lock_enabled())
        self.assertFalse(self.vault.is_locked())

        self.vault.lock()
        self.assertTrue(self.vault.is_locked())
        self.assertFalse(self.vault.verify_password("wrongpassword"))
        self.assertTrue(self.vault.verify_password("SerenitySecret2026!"))

        unlocked = self.vault.unlock("SerenitySecret2026!")
        self.assertTrue(unlocked)
        self.assertFalse(self.vault.is_locked())

    def test_encryption_and_tamper_detection(self):
        self.vault.set_password("StrongPassword123#")
        sample_data = b"Confidential user conversation with SerenityPC"
        encrypted = self.vault.encrypt_data(sample_data)
        self.assertTrue(encrypted.startswith(VaultManager.HEADER_MAGIC))
        self.assertNotEqual(encrypted, sample_data)
        self.assertEqual(self.vault.decrypt_data(encrypted), sample_data)

        tampered = bytearray(encrypted)
        tampered[-5] ^= 0xFF
        with self.assertRaises(Exception):
            self.vault.decrypt_data(bytes(tampered))

    def test_safe_history_migration_and_rollback(self):
        test_data = [
            ("gemma_lvl1.history.jsonz", [{"role": "user", "content": "Hello L1"}]),
            ("qwen_lvl5.history.jsonz", [{"role": "user", "content": "Analyze code"}]),
            ("cecilia_lvl7.history.jsonz", [{"role": "user", "content": "Level 7 awakened"}]),
        ]
        for fname, msgs in test_data:
            p = os.path.join(self.history_dir, fname)
            with open(p, "wb") as fp:
                fp.write(zlib.compress(json.dumps(msgs).encode("utf-8")))

        success, msg = self.vault.set_password("MasterVaultPass2026!")
        self.assertTrue(success, msg)
        self.assertEqual(len([f for f in os.listdir(self.history_dir) if f.endswith(".history.encz")]), 3)
        self.assertEqual(len([f for f in os.listdir(self.history_dir) if f.endswith(".history.jsonz")]), 0)

        for fname, expected_msgs in test_data:
            enc_name = fname.replace(".history.jsonz", ".history.encz")
            self.assertEqual(self.vault.read_history_messages(os.path.join(self.history_dir, enc_name)), expected_msgs)

        success, msg = self.vault.disable_lock("MasterVaultPass2026!")
        self.assertTrue(success, msg)
        self.assertEqual(len([f for f in os.listdir(self.history_dir) if f.endswith(".history.jsonz")]), 3)
        self.assertEqual(len([f for f in os.listdir(self.history_dir) if f.endswith(".history.encz")]), 0)

    def test_turbovec_multi_root_and_lock_purge(self):
        root = self.temp_dir.name
        user_dir = os.path.join(root, "Users", "Alice")
        ext_dir = os.path.join(root, "ExtendedArchive")
        ext_hist = os.path.join(ext_dir, "History")
        ext_other_user = os.path.join(ext_dir, "Users", "Bob")
        os.makedirs(user_dir, exist_ok=True)
        os.makedirs(ext_hist, exist_ok=True)
        os.makedirs(ext_other_user, exist_ok=True)

        # Encrypted archive in primary history_dir
        secret_msg = "Confidential titanium isotope telemetry code 991827."
        p_local = os.path.join(self.history_dir, "testmodel_lvl1.history.jsonz")
        with open(p_local, "wb") as fp:
            fp.write(zlib.compress(json.dumps([{"role": "assistant", "content": secret_msg}]).encode("utf-8")))
        ok, err = self.vault.set_password("ArchiveLockPass2026!")
        self.assertTrue(ok, err)

        # External plaintext archive & semantic_vault.db inside Alice + ExtendedArchive
        ext_file = os.path.join(ext_hist, "extmodel_lvl2.history.jsonz")
        with open(ext_file, "wb") as fp:
            fp.write(zlib.compress(json.dumps([{"role": "assistant", "content": "Extended archive orbital rendezvous maneuver guide."}]).encode("utf-8")))

        # Sibling user archive in ExtendedArchive/Users/Bob MUST be isolated out
        bob_file = os.path.join(ext_other_user, "bob_lvl1.history.jsonz")
        with open(bob_file, "wb") as fp:
            fp.write(zlib.compress(json.dumps([{"role": "assistant", "content": "Private secret belonging to Bob only."}]).encode("utf-8")))

        db_path = os.path.join(user_dir, "semantic_vault.db")
        with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
            conn.execute("CREATE TABLE distilled_insights (id INTEGER PRIMARY KEY, insight_text TEXT, concept_family TEXT, timestamp REAL)")
            conn.execute("INSERT INTO distilled_insights VALUES (1, 'Persistent vault insight: ALWAYS run verification after edits.', 'system', 1.0)")

        idx = TurboVecIndex(
            self.history_dir,
            mode="fallback",
            user_dir=user_dir,
            extended_archive_dir=ext_dir,
            vault_manager=self.vault,
        )

        # Locked vault MUST refuse encrypted files
        self.vault.lock()
        hits_locked = idx.search("titanium isotope 991827", lookup_mode="all", vault_manager=self.vault)
        self.assertFalse(any("991827" in h for h in hits_locked))

        # Unlock permits encrypted + extended search, while isolating sibling Users/Bob
        self.assertTrue(self.vault.unlock("ArchiveLockPass2026!"))
        hits_unlocked = idx.search("titanium isotope 991827", lookup_mode="all", vault_manager=self.vault)
        self.assertTrue(any("991827" in h for h in hits_unlocked))
        hits_ext = idx.search("orbital rendezvous", lookup_mode="all", vault_manager=self.vault)
        self.assertTrue(any("orbital rendezvous" in h for h in hits_ext))
        hits_insight = idx.search("verification after edits", lookup_mode="all", vault_manager=self.vault)
        self.assertTrue(any("verification after edits" in h for h in hits_insight))
        hits_bob = idx.search("Private secret belonging", lookup_mode="all", vault_manager=self.vault)
        self.assertEqual(hits_bob, [])

        snips = idx.search_snippets("orbital rendezvous", max_chars=240, lookup_mode="all", vault_manager=self.vault)
        self.assertTrue(snips)
        self.assertLessEqual(snips[0]["char_len"], 246)

        # Locking Vault clears RAM metadata immediately
        self.vault.lock()
        self.assertEqual(idx.metadata, [])
        self.assertEqual(idx.search("titanium isotope 991827", lookup_mode="all", vault_manager=self.vault), [])

    def test_fluff_trimmer_fallback_and_resolver(self):
        bloated = (
            "<think>internal chain of thought</think>"
            "Certainly! I'd be happy to help you with that!\n\n"
            "Keep port `8092`, file `S:/LLM/M Data/config.json`, and code:\n"
            "```python\ndef f(x):\n    return x * 2\n```\n"
            "MUST NEVER bind `0.0.0.0`.\n\n"
            "Hope this helps! Let me know if you need anything else!"
        )
        cleaned = StyleTransplanter.clean_filler_phrases(bloated)
        self.assertNotIn("<think>", cleaned)
        self.assertNotIn("Certainly!", cleaned)
        self.assertNotIn("Hope this helps", cleaned)
        self.assertIn("8092", cleaned)
        self.assertIn("S:/LLM/M Data/config.json", cleaned)
        self.assertIn("return x * 2", cleaned)
        self.assertIn("MUST", cleaned)

        trimmer = FluffTrimmer(endpoint="http://127.0.0.1:59999", timeout=0.3)
        fallback_out = trimmer.trim_fluff(bloated)
        self.assertEqual(fallback_out, cleaned)
        self.assertTrue({"8092", "must", "never"} <= {t.lower() for t in extract_critical_tokens(bloated)})

        class _FakeApp:
            config = {"extended_archive_dir": self.temp_dir.name, "username": "Chris"}
            dirs = {"Users": os.path.join(self.temp_dir.name, "Users"), "History": self.history_dir}
        ext_hist = os.path.join(self.temp_dir.name, "History")
        os.makedirs(ext_hist, exist_ok=True)
        roots = SerenityEnvResolver.get_archive_roots(_FakeApp())
        self.assertTrue(any(os.path.normcase(self.temp_dir.name) == os.path.normcase(r) for r in roots))


if __name__ == "__main__":
    unittest.main()
