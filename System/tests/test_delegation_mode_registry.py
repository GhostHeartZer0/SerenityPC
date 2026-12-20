# System/tests/test_delegation_mode_registry.py
# Subagent Routing registry + custom workflow persistence unit tests.

import sys
import os
import unittest
import tkinter as tk

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from serenity_resources import (
    DELEGATION_ROUTING_MODES,
    DEFAULT_CUSTOM_WORKFLOWS,
    resolve_delegation_routing_key,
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

    def test_routing_modes_and_legacy_migration(self):
        self.assertEqual(set(DELEGATION_ROUTING_MODES.keys()), {"orchestrator", "custom"})
        self.assertEqual(resolve_delegation_routing_key("orchestrator"), "orchestrator")
        self.assertEqual(resolve_delegation_routing_key("custom"), "custom")
        self.assertEqual(resolve_delegation_routing_key("", "custom"), "custom")
        self.assertEqual(resolve_delegation_routing_key("", "chain"), "orchestrator")
        self.assertEqual(resolve_delegation_routing_key("", "direct_strike"), "orchestrator")

    def test_custom_workflow_seed_seven_steps(self):
        self.assertIn("verify_adjust_implement", DEFAULT_CUSTOM_WORKFLOWS)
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
        self.assertEqual(
            [s.get("role") for s in steps],
            [s["role"] for s in get_custom_workflow_steps("verify_adjust_implement")],
        )

    def test_persist_delegation_settings_stores_routing_and_custom_key(self):
        from System.settings_ui import persist_delegation_settings
        app = FakeApp()
        app.config["delegation_mode"] = "chain"
        app.config["delegation_chain_preset"] = "standard"
        vars_dict = {
            "delegation_routing_var": tk.StringVar(value="custom"),
            "delegation_custom_workflow_var": tk.StringVar(value="my_flow"),
            "custom_workflow_steps": [{"lvl": 2, "role": "search", "brief": "Find files"}],
        }
        persist_delegation_settings(app, vars_dict)
        self.assertEqual(app.config["delegation_routing"], "custom")
        self.assertEqual(app.config["delegation_custom_workflow"], "my_flow")
        self.assertNotIn("delegation_mode", app.config)
        self.assertNotIn("delegation_chain_preset", app.config)
        self.assertNotIn("delegation_handoff_target", app.config)
        wf_overlay = app.config.get("delegation_custom_workflows")
        self.assertIsInstance(wf_overlay, dict)
        self.assertIn("my_flow", wf_overlay)
        self.assertEqual(len(wf_overlay["my_flow"]), 1)


if __name__ == "__main__":
    unittest.main()
