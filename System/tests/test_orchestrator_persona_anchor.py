# System/tests/test_orchestrator_persona_anchor.py
# Part A (F2 fix) regression tests — Delegation/Endpoint/Escalation refactor.
#
# Invariants under test:
#  1. `orchestrator_persona_level` is the delegation anchor; `model_swap*` and
#     subagent dispatch must never move it.
#  2. Every delegation exit path re-anchors `active_persona_level` to the
#     orchestrator level: normal restore, deferred batch exit, same-GGUF-path
#     shortcut, and failed/deferred model reload.
#  3. `delegate_subtask` resolves the orchestrator anchor (not drifted active
#     persona) and never emits [DISPATCH REFUSED] for legitimately visible levels.
#  4. Parameterless `update_persona_display()` is display-only; explicit-val
#     calls (slider callback / explicit setters) move BOTH anchors.
#  5. `get_available_subagents` never fails silently on empty results.

import io
import queue
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from System.orchestration_manager import OrchestrationManager, get_available_subagents
from System.tool_registry import GemmaToolRegistry


class AnchorApp:
    """Headless ChatbotApp stand-in with faithful model_swap_synchronous semantics."""

    def __init__(self, same_gguf=False, per_subagent_model=True):
        orch_path = "/models/orchestrator.gguf"
        tier_paths = {
            "transcendent": orch_path,
            "secret": "/models/cecilia.gguf",
            "high": "/models/high.gguf",
            "med": "/models/med.gguf",
            "low": "/models/low.gguf",
            "fast": "/models/fast.gguf",
            "search": "/models/search.gguf",
        }
        if same_gguf:
            tier_paths = {k: orch_path for k in tier_paths}
        self.config = {
            "delegation_enabled": True,
            "delegation_model_mode": "per_subagent_model" if per_subagent_model else "lvl6_7_model",
            "offline_mode": True,
        }
        self.process_queue = queue.Queue()
        self.model_paths = tier_paths
        self.model_path = orch_path
        self.current_model_tier = "transcendent"
        self.active_persona_level = 6
        self.orchestrator_persona_level = 6
        self.loaded_persona_level = 6
        self.model = None
        self.fonts = {"main": ("Arial", 10)}
        self.tool_registry = GemmaToolRegistry(self)
        self.orchestration_manager = OrchestrationManager(self)
        self._swap_calls = []

    def model_swap_synchronous(self, target_level=None, target_tier=None, **kw):
        self._swap_calls.append((target_level, target_tier))
        self.active_persona_level = target_level
        self.loaded_persona_level = target_level
        self.current_model_tier = target_tier
        self.model_path = self.model_paths.get(target_tier, self.model_path)
        return True

    def _run_blocking_inference(self, msgs, params=None):
        return "Anchor-safe deduction: the invariant holds."

    def _get_inference_params(self):
        return {}


class TestOrchestratorPersonaAnchor(unittest.TestCase):
    def test_sequential_chain_l2_l1_l4_l1_per_subagent_model(self):
        """Sequential L2->L1->L4->L1 under per_subagent_model: zero refusals,
        persona re-anchored to 6 after every step, swaps alternate sub->orch."""
        app = AnchorApp(same_gguf=False)
        mgr = OrchestrationManager(app)
        for i, lvl in enumerate((2, 1, 4, 1)):
            res = mgr.run_subagent(
                orchestrator_level=6,
                subagent_level=lvl,
                task_description=f"Sequential chain step {i + 1}: audit the anchor invariant.",
                search_query="anchor invariant",
                restore_orchestrator=True,
            )
            self.assertTrue(res.get("ok"), res)
            self.assertNotIn("[DISPATCH REFUSED]", res.get("output", ""))
            self.assertEqual(app.active_persona_level, 6, f"drift after step {i + 1}")
            self.assertEqual(app.orchestrator_persona_level, 6)
        # Final swap cycle restored the orchestrator model.
        self.assertEqual(app._swap_calls[-1], (6, "transcendent"))
        self.assertEqual(app.current_model_tier, "transcendent")

    def test_same_gguf_path_chain_reanchors_without_reload(self):
        """Same-GGUF-path shortcut: no model reload happens, yet the persona
        anchor restore still fires unconditionally in `finally`."""
        app = AnchorApp(same_gguf=True)
        app.active_persona_level = 5  # pre-drift; anchor intact at 6
        mgr = OrchestrationManager(app)
        res = mgr.run_subagent(
            orchestrator_level=6,
            subagent_level=2,
            task_description="Same-path shortcut task.",
            search_query="shortcut",
            restore_orchestrator=True,
        )
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(app._swap_calls, [])           # same path -> no reload
        self.assertEqual(app.active_persona_level, 6)   # persona re-anchored anyway
        self.assertEqual(app.orchestrator_persona_level, 6)

    def test_deferred_batch_restore_reanchors_persona(self):
        """Deferred mode (restore_orchestrator=False): drift persists mid-batch,
        then the batch-exit helper re-anchors persona + tier."""
        app = AnchorApp(same_gguf=False)
        mgr = OrchestrationManager(app)
        res = mgr.run_subagent(
            orchestrator_level=6,
            subagent_level=2,
            task_description="Deferred batch task.",
            search_query="defer",
            restore_orchestrator=False,
        )
        self.assertTrue(res.get("ok"), res)
        self.assertNotEqual(app.active_persona_level, 6)  # drift persists mid-batch

        import main as main_mod
        main_mod.ChatbotApp._restore_orchestrator_after_batch(app, 6, "transcendent")
        self.assertEqual(app.active_persona_level, 6)
        self.assertEqual(app.current_model_tier, "transcendent")

    def test_batch_helper_reanchors_persona_even_when_tier_matches(self):
        """Batch-exit contract: persona is restored EVEN when the model tier
        already matches (no swap call, anchor still re-applied)."""
        import main as main_mod
        app = main_mod.ChatbotApp.__new__(main_mod.ChatbotApp)
        app.current_model_tier = "transcendent"
        app.active_persona_level = 2  # drifted
        app.model_swap_synchronous = MagicMock()
        main_mod.ChatbotApp._restore_orchestrator_after_batch(app, 6, "transcendent")
        app.model_swap_synchronous.assert_not_called()  # tier already matches
        self.assertEqual(app.active_persona_level, 6)   # persona still re-anchored


class TestDelegateSubtaskAnchorRouting(unittest.TestCase):
    def test_delegate_uses_anchor_not_drifted_active(self):
        """F2 core regression: active persona drifted to 2, anchor intact at 6 —
        dispatch must resolve Lvl 6 from the anchor and succeed."""
        app = AnchorApp()
        app.active_persona_level = 2
        res = app.tool_registry.execute("delegate_subtask", {
            "subagent_level": 2,
            "task_description": "Gather facts about quasar spectra.",
            "search_query": "quasar spectra",
        })
        self.assertNotIn("[DISPATCH REFUSED]", res)
        self.assertNotIn("[DISPATCH UNAVAILABLE]", res)
        self.assertTrue(res.startswith("[SUBAGENT LVL 2 DISPATCH]"), res)
        self.assertEqual(app.active_persona_level, 6)  # re-anchored after dispatch
        self.assertEqual(app.orchestrator_persona_level, 6)

    def test_delegate_falls_back_without_anchor_attr(self):
        """Legacy app objects without the anchor attribute fall back to the
        active persona level instead of crashing."""
        app = AnchorApp()
        del app.orchestrator_persona_level
        res = app.tool_registry.execute("delegate_subtask", {
            "subagent_level": 1,
            "task_description": "Sanity check this claim.",
        })
        self.assertTrue(res.startswith("[SUBAGENT LVL 1 DISPATCH]"), res)

    def test_delegate_lvl6_under_lvl6_orchestrator_refused(self):
        """Lvl 6 is never a subagent of a Lvl 6 orchestrator; refusal carries
        the truthful allow-list."""
        app = AnchorApp()
        res = app.tool_registry.execute("delegate_subtask", {
            "subagent_level": 6,
            "task_description": "Self-dispatch attempt.",
        })
        self.assertIn("[DISPATCH REFUSED]", res)
        self.assertIn("[1, 2, 3, 4, 5]", res)

    def test_dispatch_unavailable_for_non_orchestrator_anchor(self):
        """Lvls 1-5 have no visible subagents: structured UNAVAILABLE notice,
        never a silent skip or a misleading 1..6 range."""
        app = AnchorApp()
        app.orchestrator_persona_level = 3
        res = app.tool_registry.execute("delegate_subtask", {
            "subagent_level": 2,
            "task_description": "Should be unavailable.",
        })
        self.assertIn("[DISPATCH UNAVAILABLE]", res)
        self.assertNotIn("out of range", res)

    def test_followup_orchestrator_retains_delegate_subtask(self):
        """After a delegation round-trip the orchestrator persona still resolves
        to Lvl 6 and its tool surface still includes delegate_subtask."""
        app = AnchorApp()
        mgr = OrchestrationManager(app)
        mgr.run_subagent(
            orchestrator_level=6,
            subagent_level=2,
            task_description="Warm-up task.",
            search_query="warmup",
            restore_orchestrator=True,
        )
        self.assertEqual(app.orchestrator_persona_level, 6)
        defs = app.tool_registry.get_definitions(
            level=app.orchestrator_persona_level, user_query="follow up"
        )
        names = {d.get("function", {}).get("name", "") for d in defs}
        self.assertIn("delegate_subtask", names)


class TestPersonaDisplaySetters(unittest.TestCase):
    def _make_app(self):
        import main as main_mod
        app = main_mod.ChatbotApp.__new__(main_mod.ChatbotApp)
        app.config = {}
        app.state = {"deep_cook": False}
        app.model = None
        app._status_timer = None
        app.active_persona_level = 6
        app.orchestrator_persona_level = 6
        slider = MagicMock()
        slider.cget.return_value = 6
        app.depth_slider = slider
        app.apply_current_theme = lambda: None
        app._revert_status_label = lambda: None
        return app

    def test_explicit_val_moves_both_anchors(self):
        import serenity_resources
        app = self._make_app()
        with patch.object(serenity_resources, "apply_theme_to_global", lambda *a, **k: None):
            app.update_persona_display(5)
        self.assertEqual(app.active_persona_level, 5)
        self.assertEqual(app.orchestrator_persona_level, 5)

    def test_paramless_refresh_is_display_only(self):
        import serenity_resources
        app = self._make_app()
        app.active_persona_level = 4
        with patch.object(serenity_resources, "apply_theme_to_global", lambda *a, **k: None):
            app.update_persona_display()
        self.assertEqual(app.active_persona_level, 4)
        self.assertEqual(app.orchestrator_persona_level, 6)  # anchor untouched


class TestVisibilityWarning(unittest.TestCase):
    def test_get_available_subagents_warns_on_empty(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            allowed = get_available_subagents(4)
        self.assertEqual(allowed, [])
        self.assertIn("empty allow-list", buf.getvalue())


if __name__ == "__main__":
    unittest.main()