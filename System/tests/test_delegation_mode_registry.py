# System/tests/test_delegation_mode_registry.py
# Part B — delegation mode registry + settings persistence unit tests.
# Verifies: canonical KEY/label round-trips, legacy display-string migration,
# the seeded 7-step verify_adjust_implement workflow, and that the settings
# save path persists KEYS (never labels) and the custom workflow overlay.

import sys
import os
import unittest
import tkinter as tk

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from serenity_resources import (
    DELEGATION_MODES,
    DELEGATION_MODE_LABELS,
    DELEGATION_CHAIN_PRESET_LABELS,
    delegation_mode_label,
    delegation_mode_key,
    delegation_preset_label,
    delegation_preset_key,
    resolve_delegation_mode_key,
    resolve_delegation_preset_key,
    get_custom_workflow_steps,
)


class FakeApp:
    def __init__(self):
        self.config = {}


class TestDelegationModeRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def test_label_key_roundtrip(self):
        for key in ("direct_strike", "chain", "custom"):
            self.assertEqual(delegation_mode_key(delegation_mode_label(key)), key)
        for key in ("standard", "audit_pair", "deep_proof", "dynamic"):
            self.assertEqual(delegation_preset_key(delegation_preset_label(key)), key)

    def test_legacy_display_strings_migrate(self):
        self.assertEqual(
            resolve_delegation_mode_key("", "direct_strike (L2 Search -> L6/7 Approve)"),
            "direct_strike",
        )
        self.assertEqual(resolve_delegation_preset_key("dynamic_utility"), "dynamic")
        self.assertEqual(delegation_mode_key("Subagent Chain (ordered preset DAG)"), "chain")
        self.assertEqual(delegation_preset_key("standard (L2 Search -> L3 Store -> L5 Reason -> L6/7 Approve)"), "standard")

    def test_custom_workflow_seed_seven_steps(self):
        steps = get_custom_workflow_steps("verify_adjust_implement")
        self.assertEqual(len(steps), 7)
        self.assertEqual(
            [s.get("lvl") for s in steps],
            ["orchestrator", 3, 5, 1, "orchestrator", 5, "orchestrator"],
        )
        self.assertEqual(steps[0]["role"], "orchestrate")
        self.assertEqual(steps[-1]["role"], "validate_report")

    def test_unknown_workflow_falls_back_to_seed(self):
        steps = get_custom_workflow_steps("no_such_workflow")
        self.assertEqual([s.get("role") for s in steps], [s["role"] for s in get_custom_workflow_steps("verify_adjust_implement")])

    def test_persist_delegation_settings_stores_keys(self):
        from System.settings_ui import persist_delegation_settings
        app = FakeApp()
        vars_dict = {
            "delegation_mode_var": tk.StringVar(value=delegation_mode_label("custom")),
            "chain_preset_var": tk.StringVar(value=delegation_preset_label("deep_proof")),
            "delegation_custom_workflow_var": tk.StringVar(value="verify_adjust_implement"),
            "custom_workflow_steps": get_custom_workflow_steps("verify_adjust_implement"),
        }
        persist_delegation_settings(app, vars_dict)
        self.assertEqual(app.config["delegation_mode"], "custom")
        self.assertEqual(app.config["delegation_chain_preset"], "deep_proof")
        self.assertEqual(app.config["delegation_custom_workflow"], "verify_adjust_implement")
        wf_overlay = app.config.get("delegation_custom_workflows")
        self.assertIsInstance(wf_overlay, dict)
        self.assertIn("verify_adjust_implement", wf_overlay)
        self.assertEqual(len(wf_overlay["verify_adjust_implement"]), 7)

    def test_persist_legacy_direct_strike_label_selects_mode(self):
        from System.settings_ui import persist_delegation_settings
        app = FakeApp()
        vars_dict = {"chain_preset_var": tk.StringVar(value="direct_strike (L2 Search -> L6/7 Approve)")}
        persist_delegation_settings(app, vars_dict)
        self.assertEqual(app.config["delegation_mode"], "direct_strike")

    def test_handoff_target_is_dead(self):
        """The dead delegation_handoff_target key is never resurrected by the save path."""
        from System.settings_ui import persist_delegation_settings
        app = FakeApp()
        vars_dict = {
            "delegation_mode_var": tk.StringVar(value=delegation_mode_label("chain")),
            "chain_preset_var": tk.StringVar(value=delegation_preset_label("standard")),
        }
        persist_delegation_settings(app, vars_dict)
        self.assertNotIn("delegation_handoff_target", app.config)


if __name__ == "__main__":
    unittest.main()