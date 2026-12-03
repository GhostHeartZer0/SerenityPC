"""Tests for fail-closed pre-trim backups, 4-way Serenity oversight,
Lvl 7 Cecilia Hybrid Affect Slider ('C'), non-blocking queue, and diff generation.
"""

import json
import os
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from System.history_oversight import (
    BackupGuard,
    OversightController,
    get_condensed_sidecar_path,
    get_original_history_path,
    is_condensed_sidecar,
)
from System.kv_manager import KVManager, TurboVecIndex
from System.semantic_vault import SemanticVault
from System.vault_manager import VaultManager


class TestHistoryOversightAndBackup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hist_dir = os.path.join(self.tmp.name, "History")
        self.sys_dir = os.path.join(self.tmp.name, "System")
        self.user_dir = os.path.join(self.tmp.name, "Users", "Tester")
        os.makedirs(self.hist_dir, exist_ok=True)
        os.makedirs(self.sys_dir, exist_ok=True)
        os.makedirs(self.user_dir, exist_ok=True)
        self.guard = BackupGuard()

    def tearDown(self):
        self.tmp.cleanup()

    def test_backup_auto_creates_missing_dir_and_preserves_encz(self):
        vault = VaultManager(history_dir=self.hist_dir, state_dir=self.sys_dir)
        ok, msg = vault.set_password("StrongVaultPass2026!")
        self.assertTrue(ok, msg)

        enc_path = os.path.join(self.hist_dir, "gemma_lvl3.history.encz")
        msgs = [{"role": "user", "content": "Keep port 8092"}, {"role": "assistant", "content": "Sure!"}]
        vault.write_history_messages(enc_path, msgs)

        backup_sub = os.path.join(self.hist_dir, "backups", "pre_trim")
        self.assertFalse(os.path.exists(backup_sub))

        ok_bak, bak_path = vault.backup_history_archive(enc_path)
        self.assertTrue(ok_bak, bak_path)
        self.assertTrue(os.path.isdir(backup_sub))
        self.assertTrue(os.path.isfile(bak_path))
        with open(bak_path, "rb") as fp:
            raw = fp.read()
        self.assertTrue(raw.startswith(VaultManager.HEADER_MAGIC))
        self.assertNotIn(b"8092", raw)

    def test_fail_closed_kv_and_simmer_on_backup_failure(self):
        vault = VaultManager(history_dir=self.hist_dir, state_dir=self.sys_dir)
        vault.set_password("StrongVaultPass2026!")
        vault.lock()

        kv = KVManager(
            max_context_tokens=100,
            prune_ratio=0.5,
            fluff_trim_enabled=True,
            backup_guard=self.guard,
            history_dir=self.hist_dir,
            vault_manager=vault,
        )
        big_msgs = [
            {"role": "system", "content": "System prompt."},
            {"role": "user", "content": "Certainly! " + ("alpha " * 120)},
            {"role": "assistant", "content": "Of course! " + ("beta " * 120)},
            {"role": "user", "content": "Final question"},
        ]
        out_msgs = kv.enforce_kv_budget(big_msgs)
        self.assertEqual(out_msgs, big_msgs)

        db_path = os.path.join(self.user_dir, "semantic_vault.db")
        sv = SemanticVault(db_path=db_path)
        row_id = sv.ingest_interaction("Certainly! Keep 42.", "", "Hope this helps! Value is 42.")
        self.assertGreater(row_id, 0)

        with patch.object(BackupGuard, "backup_sqlite", return_value=(False, "Disk read-only")):
            distilled = sv.simmer()
        self.assertEqual(distilled, 0)
        recent = sv.get_recent_interactions(limit=5)
        self.assertEqual(recent[0]["simmered"], 0)

    def test_serenity_four_way_oversight_queue_diff_and_thought_isolation(self):
        thoughts = []
        raw_txt = (
            "Certainly! I'd be happy to help you with that!\n"
            "Keep port 8092 and path S:/LLM/S Data/config.json.\n"
            "Hope this helps! Let me know if you need anything else!"
        )

        # 1. off -> returns raw untouched
        ctrl_off = OversightController(serenity_mode="off", backup_guard=self.guard)
        res_off, v_off = ctrl_off.gate_text_trim(raw_txt, target_level=3)
        self.assertEqual(res_off, raw_txt)
        self.assertFalse(v_off.approved)

        # 2. cecilia -> auto-approves valid trim, strips thought tags from LLM critique
        def _fake_infer(_prompt, _params):
            return '<|channel>thought\nSecret reasoning.<channel|>{"approved": true, "points": []}'

        ctrl_cec = OversightController(
            serenity_mode="cecilia",
            backup_guard=self.guard,
            inference_fn=_fake_infer,
            thought_log_cb=thoughts.append,
        )
        res_cec, v_cec = ctrl_cec.gate_text_trim(raw_txt, target_level=3)
        self.assertTrue(v_cec.approved)
        self.assertIn("8092", res_cec)
        self.assertNotIn("Certainly!", res_cec)
        self.assertTrue(any("Secret reasoning" in t for t in thoughts))

        # 3. both -> Cecilia pre-critiques then queues non-blocking with Diff?
        ctrl_both = OversightController(serenity_mode="both", nonblocking=True, backup_guard=self.guard)
        committed = []
        res_both, v_both = ctrl_both.gate_text_trim(
            raw_txt, target_level=2, on_commit=committed.append, context_label="chat_lvl2"
        )
        self.assertEqual(res_both, raw_txt)
        self.assertTrue(v_both.queued)
        pending = ctrl_both.list_pending()
        self.assertEqual(len(pending), 1)
        diff = pending[0].get_diff()
        self.assertIn("-Certainly!", diff)

        ok_res, _msg, final_cand = ctrl_both.resolve_proposal(pending[0].proposal_id, approved=True)
        self.assertTrue(ok_res)
        self.assertEqual(len(committed), 1)
        self.assertIn("8092", final_cand)

    def test_cecilia_hybrid_affect_slider_and_decay_protection(self):
        db_path = os.path.join(self.user_dir, "semantic_vault.db")
        sv = SemanticVault(db_path=db_path)
        state_path = os.path.join(self.user_dir, "trim_oversight_state.json")
        raw_txt = "Certainly! Preserve anchor alpha_99.\nHope this helps!"

        # Slider 0.0 -> always User queued
        ctrl = OversightController(
            cecilia_slider=0.0,
            nonblocking=True,
            state_path=state_path,
            backup_guard=self.guard,
            semantic_vault=sv,
        )
        _r0, v0 = ctrl.gate_text_trim(raw_txt, target_level=7)
        self.assertTrue(v0.queued)
        c_before = ctrl.confidence_state.confidence_c
        ctrl.resolve_proposal(
            v0.proposal_id,
            approved=True,
            improvement_points=["Always preserve alpha_99 anchor verbatim"],
        )
        self.assertGreater(ctrl.confidence_state.confidence_c, c_before)

        # Slider 1.0 -> Cecilia autonomous gate
        ctrl.configure(cecilia_slider=1.0)
        r1, v1 = ctrl.gate_text_trim(raw_txt, target_level=7)
        self.assertTrue(v1.approved)
        self.assertIn("alpha_99", r1)

        # Stored trim_retention_rule survives memory decay
        sv.apply_memory_decay(decay_rate=0.5, min_weight=0.1)
        nodes = sv.get_recent_grounding(limit=5)
        rule_nodes = [n for n in nodes if n["concept_family"] == "trim_retention_rule"]
        self.assertTrue(rule_nodes)
        self.assertGreaterEqual(rule_nodes[0]["importance_weight"], 0.9)

    def test_nonbreaking_defaults_no_self_loop_and_no_global_affect_mutation(self):
        class FakeAffectEngine:
            def __init__(self):
                self.calls = 0

            def update_state(self, **_kwargs):
                self.calls += 1

        fake_affect = FakeAffectEngine()
        ctrl = OversightController(affect_engine=fake_affect, backup_guard=self.guard)
        self.assertEqual(ctrl.serenity_mode, "off")
        self.assertEqual(ctrl.cecilia_slider, 0.0)
        self.assertEqual(ctrl.confidence_state.confidence_c, 0.0)
        self.assertTrue(ctrl.persist_queue)

        # Cecilia autonomous approval (slider=1.0) must NOT self-inflate C or touch global affect_engine
        ctrl.configure(serenity_mode="cecilia", cecilia_slider=1.0)
        raw_txt = "Certainly! Preserve port 8092.\nHope this helps!"
        _r, v = ctrl.gate_text_trim(raw_txt, target_level=7)
        self.assertTrue(v.approved)
        self.assertEqual(ctrl.confidence_state.confidence_c, 0.0)
        self.assertEqual(fake_affect.calls, 0)

        # User approval via queue updates C, but still never mutates global affect_engine
        ctrl.configure(cecilia_slider=0.0)
        _r2, v2 = ctrl.gate_text_trim(raw_txt, target_level=7)
        self.assertTrue(v2.queued)
        ctrl.resolve_proposal(v2.proposal_id, approved=True)
        self.assertGreater(ctrl.confidence_state.confidence_c, 0.0)
        self.assertEqual(fake_affect.calls, 0)

    def test_sidecar_helpers_turbovec_skip_queue_persist_and_kv_optin(self):
        orig = os.path.join(self.hist_dir, "chat_lvl3.history.jsonz")
        sidecar = get_condensed_sidecar_path(orig)
        self.assertTrue(sidecar.endswith(".condensed.jsonz"))
        self.assertTrue(is_condensed_sidecar(sidecar))
        self.assertFalse(is_condensed_sidecar(orig))
        self.assertEqual(get_original_history_path(sidecar), orig)

        with open(orig, "wb") as fp:
            fp.write(zlib.compress(json.dumps([{"role": "user", "content": "hi"}]).encode("utf-8")))
        with open(sidecar, "wb") as fp:
            fp.write(zlib.compress(json.dumps([{"role": "user", "content": "hi"}]).encode("utf-8")))

        idx = TurboVecIndex(history_dir=self.hist_dir, user_dir=self.user_dir)
        discovered = idx._discover_archive_files()
        self.assertIn(os.path.abspath(orig), discovered)
        self.assertNotIn(os.path.abspath(sidecar), discovered)

        # Queue persistence across controller restart (default persist_queue=True)
        q_path = os.path.join(self.user_dir, "trim_pending_queue.json")
        ctrl1 = OversightController(
            serenity_mode="user", nonblocking=True, queue_path=q_path, persist_queue=True, backup_guard=self.guard
        )
        _r, v = ctrl1.gate_text_trim(
            "Certainly! Keep value 42.\nHope this helps!",
            target_level=3,
            source_path=orig,
            sidecar_path=sidecar,
        )
        self.assertTrue(v.queued)
        ctrl2 = OversightController(
            serenity_mode="user", nonblocking=True, queue_path=q_path, persist_queue=True, backup_guard=self.guard
        )
        pending = ctrl2.list_pending()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].sidecar_path, sidecar)

        # KVManager leaves oversight off by default even if controller is attached
        ctrl_off_kv = OversightController(serenity_mode="user", nonblocking=True, backup_guard=self.guard)
        kv_default = KVManager(fluff_trim_enabled=True, oversight_controller=ctrl_off_kv)
        self.assertFalse(kv_default.kv_trim_oversight_enabled)
        trimmed_direct = kv_default.trim_fluff("Certainly! Keep 8092.\nHope this helps!")
        self.assertNotIn("Certainly!", trimmed_direct)
        self.assertEqual(len(ctrl_off_kv.list_pending()), 0)

        kv_optin = KVManager(fluff_trim_enabled=True, oversight_controller=ctrl_off_kv, kv_trim_oversight_enabled=True)
        raw_s = "Certainly! Keep 8092.\nHope this helps!"
        self.assertEqual(kv_optin.trim_fluff(raw_s), raw_s)
        self.assertEqual(len(ctrl_off_kv.list_pending()), 1)


if __name__ == "__main__":
    unittest.main()
