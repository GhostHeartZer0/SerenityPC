"""
Unit Tests for:
1. exact_circuit_sandbox Boolean evaluator + Ellipsis ('...') parser-boundary guard.
2. 3-Mode Cecilia (shadow_wizard, divine_judgement, true_signal) tool visibility & delegation bypass.
3. _ChatStreamDemux whitespace preservation, thought isolation, and tool-tag suppression.
4. Custom Border & Text Color Overrides (serenity_resources.apply_theme_to_global + Settings UI).
"""

import os
import sys
import queue
import unittest
import tkinter as tk

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from System.tool_registry import GemmaToolRegistry
from System.orchestration_manager import OrchestrationManager
from serenity_resources import DELEGATION_SYSTEM_PROMPTS, PERSONA_PROMPTS, apply_theme_to_global, THEME
from main import _ChatStreamDemux


class _MockApp:
    def __init__(self, mode="shadow_wizard", delegation_enabled=True):
        self.config = {
            "delegation_enabled": delegation_enabled,
            "cecilia_delegation_mode": mode,
            "offline_mode": False,
        }
        self.active_persona_level = 7
        self.process_queue = queue.Queue()

    def _run_blocking_inference(self, prompt, params):
        return "Cecilia direct response."


class TestTrueSignalCircuitAndColors(unittest.TestCase):
    def test_exact_circuit_sandbox_majority_and_mismatch(self):
        tr = GemmaToolRegistry(None)
        res = tr.execute(
            "exact_circuit_sandbox",
            {"expr": "(x0 & x1) | (x1 & x2) | (x0 & x2)", "n_vars": 3, "target_hex_or_bits": "0x17"},
        )
        self.assertIn("truth_table_bits: 00010111", res)
        self.assertIn("truth_table_hex: 0x17", res)
        self.assertIn("target_match: True", res)

        bad = tr.execute(
            "exact_circuit_sandbox",
            {"expr": "x0 & x1 & x2", "n_vars": 3, "target_hex_or_bits": "0x17"},
        )
        self.assertIn("target_match: False", bad)
        self.assertIn("first_mismatch:", bad)

    def test_exact_circuit_sandbox_ellipsis_boundary_and_tag_parse(self):
        tr = GemmaToolRegistry(None)
        expected_prefix = "ERROR: Placeholder '...' detected."
        for bad_expr in ("...", "…", "x0 & ... & x1", Ellipsis):
            out = tr.execute("exact_circuit_sandbox", {"expr": bad_expr, "n_vars": 4})
            self.assertTrue(out.startswith(expected_prefix), f"Got: {out}")

        parsed = tr.parse_ptc_calls("<|tool_call>call:exact_circuit_sandbox{...}<tool_call|>")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0][0], "exact_circuit_sandbox")
        out2 = tr.execute(parsed[0][0], parsed[0][1])
        self.assertTrue(out2.startswith(expected_prefix), f"Got: {out2}")

    def test_three_mode_cecilia_tool_visibility_and_bloat_filter(self):
        self.assertIn("shadow_wizard", DELEGATION_SYSTEM_PROMPTS[7])
        self.assertIn("divine_judgement", DELEGATION_SYSTEM_PROMPTS[7])
        self.assertIn("true_signal", DELEGATION_SYSTEM_PROMPTS[7])
        self.assertEqual(DELEGATION_SYSTEM_PROMPTS[7]["true_signal"], PERSONA_PROMPTS[7])

        # Shadow Wizard exposes delegate_subtask
        tr_sw = GemmaToolRegistry(_MockApp("shadow_wizard"))
        names_sw = {t["function"]["name"] for t in tr_sw.get_definitions(7)}
        self.assertIn("delegate_subtask", names_sw)
        self.assertIn("exact_circuit_sandbox", names_sw)

        # Divine Judgement hides delegate_subtask
        tr_dj = GemmaToolRegistry(_MockApp("divine_judgement"))
        names_dj = {t["function"]["name"] for t in tr_dj.get_definitions(7)}
        self.assertNotIn("delegate_subtask", names_dj)

        # True Signal hides delegate_subtask AND filters niche tools unless cued
        tr_ts = GemmaToolRegistry(_MockApp("true_signal"))
        names_ts_plain = {t["function"]["name"] for t in tr_ts.get_definitions(7, user_query="Audit this proof.")}
        self.assertNotIn("delegate_subtask", names_ts_plain)
        self.assertNotIn("control_rgb", names_ts_plain)
        self.assertNotIn("send_peer_mail", names_ts_plain)
        self.assertIn("read_file", names_ts_plain)
        self.assertIn("exact_circuit_sandbox", names_ts_plain)

        names_ts_rgb = {t["function"]["name"] for t in tr_ts.get_definitions(7, user_query="Set RGB lighting to emerald.")}
        self.assertIn("control_rgb", names_ts_rgb)

    def test_true_signal_delegation_chain_bypass(self):
        app = _MockApp("true_signal")
        orch = OrchestrationManager(app)
        res = orch.execute_delegation_chain(7, "Tell me the truth.", {})
        self.assertEqual(len(res.get("reports", [])), 0)
        self.assertIn("Cecilia direct response.", res.get("compiled_briefing", ""))

    def test_chat_stream_demux_preserves_whitespace_and_isolates_thoughts(self):
        pq = queue.Queue()
        demux = _ChatStreamDemux(pq)
        tokens = [
            "<|channel>thought\n",
            "Internal ",
            "reasoning step.\n",
            "<channel|>\n",
            "Hello ",
            "world!\n\n",
            "Line two.",
        ]
        for tok in tokens:
            demux.feed(tok)
        demux.finish()

        streamed = []
        thoughts = []
        while not pq.empty():
            ev = pq.get()
            if ev.get("status") == "streaming":
                streamed.append(ev.get("content", ""))
            elif ev.get("status") == "thought_log_update":
                thoughts.append(ev.get("content", ""))

        joined_stream = "".join(streamed)
        joined_thought = "".join(thoughts)
        self.assertEqual(joined_stream, "Hello world!\n\nLine two.")
        self.assertIn("Internal reasoning step.", joined_thought)
        self.assertNotIn("<|channel>", joined_stream)
        self.assertNotIn("Internal reasoning", joined_stream)

    def test_chat_stream_demux_suppresses_tool_calls(self):
        pq = queue.Queue()
        demux = _ChatStreamDemux(pq)
        for tok in ["<|tool_call>call:read_file", '{path:"TODO.txt"}', "<tool_call|>"]:
            demux.feed(tok)
        demux.finish()
        self.assertFalse(demux.streamed_visible)
        self.assertTrue(pq.empty())

    def test_color_overrides_resolution_and_reset(self):
        apply_theme_to_global(
            theme_name="apex",
            texture_style="default",
            dark_mode=False,
            active_level=6,
            model_loaded=True,
            color_overrides={
                "prompt_border": "#112233",
                "response_border": "#445566",
                "header_1": "#778899",
                "header_2": "#aabbcc",
                "log_text": "#ddeeff",
            },
        )
        self.assertEqual(THEME["prompt_border_color"], "#112233")
        self.assertEqual(THEME["response_border_color"], "#445566")
        self.assertEqual(THEME["header_1_color"], "#778899")
        self.assertEqual(THEME["header_2_color"], "#aabbcc")
        self.assertEqual(THEME["log_text_color"], "#ddeeff")

        # Clearing overrides reverts cleanly to persona/theme defaults
        apply_theme_to_global(
            theme_name="apex",
            texture_style="default",
            dark_mode=False,
            active_level=6,
            model_loaded=True,
            color_overrides={},
        )
        self.assertNotEqual(THEME["prompt_border_color"], "#112233")


if __name__ == "__main__":
    unittest.main()
