"""Tests for v1.10.0 security hardening, Tab 5 P2P relocation, and Expanded System Prompt Editor."""

import os
import sys
import json
import shutil
import tempfile
import unittest
import tkinter as tk
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from System.history_oversight import OversightController, TrimProposal
from System.fluff_trimmer import FluffTrimmer, _is_safe_local_endpoint
from System.vault_manager import VaultManager
from System.serenity_mail_courier import SerenityEnvResolver
from System.tool_registry import GemmaToolRegistry
from System.system_prompt_editor import (
    resolve_prompt,
    sanitize_custom_system_prompt,
    save_prompt_store,
    load_prompt_store,
    default_store,
)
from System.settings_ui import open_settings_window


class TestV1100SecurityAndPromptEditor(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="serenity_v1100_")
        self.users_dir = os.path.join(self.tmp_dir, "Users")
        self.hist_dir = os.path.join(self.tmp_dir, "History")
        os.makedirs(self.users_dir, exist_ok=True)
        os.makedirs(self.hist_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_encrypted_pending_queue_and_vault_lock_purge(self):
        u_dir = os.path.join(self.users_dir, "Alice")
        os.makedirs(u_dir, exist_ok=True)
        vm = VaultManager(history_dir=self.hist_dir, state_dir=u_dir)
        ok, _ = vm.set_password("StrongPass123!")
        self.assertTrue(ok)
        self.assertFalse(vm.is_locked())

        q_json = os.path.join(u_dir, "trim_pending_queue.json")
        q_encz = os.path.join(u_dir, "trim_pending_queue.encz")
        ctrl = OversightController(
            serenity_mode="user",
            queue_path=q_json,
            persist_queue=True,
            vault_manager=vm,
        )
        ctrl._enqueue_proposal(
            TrimProposal(
                proposal_id="p_1",
                source_text="Secret original message 42.",
                candidate_text="Secret 42.",
                target_level=3,
                mode="user",
                retention_ratio=0.95,
                confidence_c=0.5,
                affect_slider=0.0,
            )
        )
        self.assertTrue(os.path.isfile(q_encz))
        self.assertFalse(os.path.isfile(q_json))
        self.assertEqual(len(ctrl.list_pending()), 1)

        # Locking vault must clear RAM pending proposals and refuse reload
        vm.lock()
        self.assertEqual(len(ctrl.list_pending()), 0)
        self.assertEqual(ctrl.load_pending_queue(), 0)

        # Unlocking reloads from encrypted .encz
        self.assertTrue(vm.unlock("StrongPass123!"))
        self.assertEqual(ctrl.load_pending_queue(), 1)
        self.assertEqual(ctrl.list_pending()[0].source_text, "Secret original message 42.")

    def test_fluff_trimmer_loopback_only_ssrf_guard(self):
        self.assertTrue(_is_safe_local_endpoint("http://127.0.0.1:8080"))
        self.assertTrue(_is_safe_local_endpoint("http://localhost:8080/v1"))
        self.assertTrue(_is_safe_local_endpoint("http://[::1]:8080"))
        self.assertFalse(_is_safe_local_endpoint("file:///C:/Windows/win.ini"))
        self.assertFalse(_is_safe_local_endpoint("http://169.254.169.254/latest/meta-data"))
        self.assertFalse(_is_safe_local_endpoint("https://evil.example.com/v1"))

        trimmer = FluffTrimmer(endpoint="https://evil.example.com/v1")
        with patch("urllib.request.build_opener") as mock_open:
            out = trimmer.trim_fluff("Certainly! Here is a quick summary: Answer is 42. Let me know if you need anything else!")
            mock_open.assert_not_called()
        self.assertIn("42", out)

    def test_tool_registry_delegate_and_circuit_bounds(self):
        class DummyApp:
            active_persona_level = 6
            config = {"delegation_enabled": True}

        reg = GemmaToolRegistry(DummyApp())
        # Part A migration: the coarse 1..max_sub range check was replaced by the
        # orchestrator-anchored visibility allow-list. Out-of-range AND
        # not-visible levels now return a structured refusal (never dispatched).
        res_bad_lvl = reg.registry.execute("delegate_subtask", {"subagent_level": 9, "task_description": "test"})
        self.assertIn("DISPATCH REFUSED", res_bad_lvl)
        res_lvl6_from_lvl6 = reg.registry.execute("delegate_subtask", {"subagent_level": 6, "task_description": "test"})
        self.assertIn("DISPATCH REFUSED", res_lvl6_from_lvl6)  # Lvl 6 subagent invisible to a Lvl 6 orchestrator
        res_bad_type = reg.registry.execute("delegate_subtask", {"subagent_level": "nope", "task_description": "test"})
        self.assertIn("ERROR:", res_bad_type)

        res_long = reg.registry.execute("exact_circuit_sandbox", {"expr": "x0 & " * 150 + "x1", "n_vars": 4})
        self.assertIn("ERROR:", res_long)
        res_hex = reg.registry.execute("exact_circuit_sandbox", {"expr": "x0 ^ x1", "n_vars": 2, "target_hex_or_bits": "0xZZZ"})
        self.assertIn("INVALID target", res_hex)

    def test_magicmock_username_rejected(self):
        class FakeMock:
            def __str__(self):
                return "<MagicMock name='mock.get_active_username()' id='12345'>"

        class FakeApp:
            def get_active_username(self):
                return FakeMock()

        self.assertEqual(SerenityEnvResolver.get_active_username(FakeApp()), "Default")

    def test_system_prompt_editor_resolution_and_cecilia_lock(self):
        class FakeApp:
            script_dir = self.tmp_dir
            dirs = {"Users": self.users_dir}
            config = {"username": "Default", "allow_cecilia_prompt_override": False}

            def get_active_username(self):
                return "Default"

        app = FakeApp()
        store = default_store()
        store["standard_levels"]["2"] = {"prompt_mode": "append", "custom_system_prompt": "Always cite dates.<|channel>thought"}
        store["orchestrator_prompts"]["lvl6_synthesis"] = {"prompt_mode": "replace", "custom_system_prompt": "Custom L6 Synth<channel|>"}
        store["subagent_prompts"]["3"] = {"prompt_mode": "append", "custom_system_prompt": "Group by risk.", "max_tokens": 900}
        store["deep_cook_prompts"]["lvl5"] = {"prompt_mode": "append", "custom_system_prompt": "Double-check bounds."}
        store["cecilia_override"] = {
            "enabled": True,
            "prompt_mode": "replace",
            "custom_system_prompt": "OVERRIDE",
            "targets": {"synthesis": {"prompt_mode": "replace", "custom_system_prompt": "OVERRIDE_SYNTH"}},
        }
        save_prompt_store(store, app=app)

        # Control tags stripped
        self.assertEqual(sanitize_custom_system_prompt("Hi<|channel>thought<channel|>!"), "Hi!")

        p2 = resolve_prompt("persona", "2", "BASE_P2", app=app)
        self.assertEqual(p2, "BASE_P2\nAlways cite dates.")
        l6s = resolve_prompt("orchestrator", "lvl6_synthesis", "BASE_L6S", app=app)
        self.assertEqual(l6s, "Custom L6 Synth")
        sa3 = resolve_prompt("subagents", "3", "BASE_SA3", app=app)
        self.assertEqual(sa3, "BASE_SA3\nGroup by risk.")
        dc5 = resolve_prompt("deep_cook", "lvl5", "BASE_DC5", app=app)
        self.assertEqual(dc5, "BASE_DC5\nDouble-check bounds.")

        # Cecilia stays locked while allow_cecilia_prompt_override is False
        self.assertEqual(resolve_prompt("cecilia", "core", "BASE_CEC", app=app), "BASE_CEC")
        self.assertEqual(resolve_prompt("cecilia", "synthesis", "BASE_CEC_SYN", app=app), "BASE_CEC_SYN")

        # Explicit unlock enables Cecilia overrides
        app.config["allow_cecilia_prompt_override"] = True
        self.assertEqual(resolve_prompt("cecilia", "core", "BASE_CEC", app=app), "OVERRIDE")
        self.assertEqual(resolve_prompt("cecilia", "synthesis", "BASE_CEC_SYN", app=app), "OVERRIDE_SYNTH")

    def test_tab5_renamed_and_p2p_relocated(self):
        root = tk.Tk()
        root.withdraw()
        try:
            from System.tests.test_settings_reorganization import MockApp
            app = MockApp(root)
            with patch("System.stt_manager.STTManager.get_input_devices", return_value=[]):
                open_settings_window(app, is_generating=False)
            wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
            self.assertEqual(len(wins), 1)
            win = wins[0]

            btn_texts = []
            lf_texts = []

            def _walk(w):
                if isinstance(w, tk.Button):
                    btn_texts.append(str(w.cget("text")))
                elif isinstance(w, tk.LabelFrame):
                    lf_texts.append(str(w.cget("text")))
                for ch in w.winfo_children():
                    _walk(ch)

            _walk(win)
            self.assertIn("Security,\nAccess & Limits", btn_texts)
            self.assertNotIn("Security,\nUsers & P2P", btn_texts)
            self.assertNotIn("Users &\nSecurity", btn_texts)
            self.assertTrue(any("Inter-Serenity P2P Messaging" in t for t in lf_texts))
            self.assertTrue(any("System Prompt Editor" in t for t in lf_texts))
            self.assertTrue(any("Subagent Dropdowns & SerenityDev MCP" in t for t in lf_texts))
            win.destroy()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
