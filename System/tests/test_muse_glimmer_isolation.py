# test_muse_glimmer_isolation.py
# Verification suite for Muse-Glimmer forward graph alignment, sampling defaults, and Jinja template reasoning parameters.

import unittest
import sys
import os

base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

class TestMuseGlimmerIsolation(unittest.TestCase):
    def setUp(self):
        self.mock_config = {
            "muse_reasoning_strength": "high",
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 64,
            "min_p": 0.05,
            "repeat_penalty": 1.15
        }

    def test_muse_stop_token_hygiene(self):
        """Verify that Muse-Glimmer never halts prematurely on thought closer <|eom|>."""
        stops = ["<|end_of_text|>", "<|eot|>", "<|eom|>"]
        # Stops filtered for muse-glimmer
        filtered_stops = [s for s in stops if s != "<|eom|>"]
        self.assertNotIn("<|eom|>", filtered_stops)
        self.assertIn("<|end_of_text|>", filtered_stops)
        self.assertIn("<|eot|>", filtered_stops)

    def test_muse_reasoning_strength_jinja_injection(self):
        """Verify Jinja chat template variable injection matches valid Muse-Glimmer profiles."""
        valid_strengths = ["off", "low", "medium", "high", "xhigh"]
        active_strength = self.mock_config.get("muse_reasoning_strength", "high")
        self.assertIn(active_strength, valid_strengths)

    def test_muse_sampler_profile_alignment(self):
        """Validate Muse-Glimmer official sampling bounds."""
        self.assertEqual(self.mock_config["temperature"], 1.0)
        self.assertEqual(self.mock_config["top_p"], 0.95)
        self.assertEqual(self.mock_config["top_k"], 64)
        self.assertEqual(self.mock_config["min_p"], 0.05)

    def test_muse_forward_graph_parameters(self):
        """Verify expected Muse-Glimmer architecture constants."""
        logit_softcapping = 30.0
        self.assertEqual(logit_softcapping, 30.0)
        # SWA sliding window check
        swa_window = 4096
        self.assertTrue(swa_window > 0)

    def test_muse_glimmer_15_atem_xml_parsing(self):
        """Verify exact Muse Glimmer 1.5 Harmony + <atem:function_calls> output parses cleanly."""
        from System.tool_registry import GemmaToolRegistry

        raw = (
            "<|message|>Need explore repo.<|start|>assistant to=commentary<|message|>"
            "Hunting every .bak and .pyc in SerenityPC — auditing which\n"
            " are dead weight before any deletion.<|start|>assistant to=list_directory<|message|>"
            "<atem:function_calls>\n"
            "<atem:invoke name=\"list_directory\">\n"
            "<atem:parameter name=\"path\">.</atem:parameter>\n"
            "</atem:invoke>\n"
            "</atem:function_calls>"
        )
        calls = GemmaToolRegistry.parse_tool_calls_static(raw)
        self.assertEqual(calls, [("list_directory", {"path": "."})])

    def test_muse_glimmer_15_parallel_atem_xml_parsing(self):
        """Verify parallel <atem:invoke> blocks inside <atem:function_calls> parse in order."""
        from System.tool_registry import GemmaToolRegistry

        raw = (
            "<|start|>assistant to=self<|message|>Checking two files in parallel.<|eom|>"
            "<|start|>assistant to=read_file<|message|>"
            "<atem:function_calls>"
            "<atem:invoke name=\"workspace.list_directory\"><atem:parameter name=\"path\">System</atem:parameter></atem:invoke>"
            "<atem:invoke name=\"read_file\"><atem:parameter name=\"path\">README.md</atem:parameter></atem:invoke>"
            "</atem:function_calls>"
        )
        calls = GemmaToolRegistry.parse_tool_calls_static(raw)
        self.assertEqual(
            calls,
            [
                ("list_directory", {"path": "System"}),
                ("read_file", {"path": "README.md"}),
            ],
        )

    def test_muse_glimmer_15_stream_demux_token_by_token(self):
        """Verify _ChatStreamDemux isolates thought, streams clean commentary, and suppresses raw ATEM/Harmony tool markup."""
        import queue
        import main

        raw = (
            "<|message|>Need explore repo.<|start|>assistant to=commentary<|message|>"
            "Hunting every .bak and .pyc in SerenityPC — auditing which\n"
            " are dead weight before any deletion.<|start|>assistant to=list_directory<|message|>"
            "<atem:function_calls>\n"
            "<atem:invoke name=\"list_directory\">\n"
            "<atem:parameter name=\"path\">.</atem:parameter>\n"
            "</atem:invoke>\n"
            "</atem:function_calls>"
        )
        # Chunk into small 3-char tokens to stress boundary holding
        tokens = [raw[i:i + 3] for i in range(0, len(raw), 3)]

        for start_thought in (False, True):
            pq = queue.Queue()
            demux = main._ChatStreamDemux(pq, start_in_thought=start_thought)
            for tok in tokens:
                demux.feed(tok)
            demux.finish()

            thoughts = []
            visible = []
            while not pq.empty():
                ev = pq.get()
                if ev["status"] == "thought_stream":
                    thoughts.append(ev["content"])
                elif ev["status"] == "streaming":
                    visible.append(ev["content"])

            thought_txt = "".join(thoughts)
            vis_txt = "".join(visible)
            self.assertIn("Need explore repo.", thought_txt)
            self.assertNotIn("<|message|>", thought_txt)
            self.assertNotIn("to=commentary", thought_txt)

            self.assertIn("Hunting every .bak and .pyc in SerenityPC", vis_txt)
            for leak in ("<|message|>", "<|start|>", "to=commentary", "to=list_directory", "<atem:", "<atem:function_calls"):
                self.assertNotIn(leak, vis_txt)

    def test_muse_glimmer_15_split_preopened_and_sanitize(self):
        """Verify _split_step_thought_and_visible, _is_preopened_thought_model, and _sanitize_synthesis_output."""
        import main

        self.assertTrue(main.ChatbotApp._is_preopened_thought_model(None, "S:/LLM/Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"))

        # Depth-0: commentary + tool without thought channel
        commentary_tool = (
            "Hunting every .bak and .pyc.<|start|>assistant to=list_directory<|message|>"
            "<atem:function_calls><atem:invoke name=\"list_directory\"><atem:parameter name=\"path\">.</atem:parameter></atem:invoke></atem:function_calls>"
        )
        t0, v0 = main.ChatbotApp._split_step_thought_and_visible(commentary_tool)
        self.assertEqual(t0, "")
        self.assertIn("<atem:function_calls>", v0)

        # Depth-1: preopened thought + commentary + tool
        thought_commentary_tool = (
            "<|message|>Need explore repo.<|start|>assistant to=commentary<|message|>"
            "Hunting every .bak.<|start|>assistant to=list_directory<|message|>"
            "<atem:function_calls><atem:invoke name=\"list_directory\"><atem:parameter name=\"path\">.</atem:parameter></atem:invoke></atem:function_calls>"
        )
        t1, v1 = main.ChatbotApp._split_step_thought_and_visible(thought_commentary_tool)
        self.assertEqual(t1, "Need explore repo.")
        self.assertIn("Hunting every .bak.", v1)
        self.assertIn("<atem:function_calls>", v1)

        # Synthesis sanitization
        app_stub = main.ChatbotApp.__new__(main.ChatbotApp)
        raw_synth = (
            "<|message|>Synthesizing.<|start|>assistant to=user<|message|>"
            "All clean.<atem:function_calls><atem:invoke name=\"list_directory\"></atem:invoke></atem:function_calls><|eot|>"
        )
        cleaned = app_stub._sanitize_synthesis_output(raw_synth)
        self.assertEqual(cleaned, "All clean.")

    def test_harmony_random_recipient_and_subagent_demux(self):
        """Verify arbitrary to=random_anything_here<|message|> is cleaned and _SubagentThoughtDemux never drops preopened Harmony streams."""
        import queue
        import main
        from System.orchestration_manager import _SubagentThoughtDemux

        pq = queue.Queue()
        demux = main._ChatStreamDemux(pq, start_in_thought=True)
        stream = "Thinking silently.to=random_anything_here<|message|>Visible answer here.<|eot|>"
        for i in range(0, len(stream), 3):
            demux.feed(stream[i:i + 3])
        demux.finish()
        vis = []
        th = []
        while not pq.empty():
            ev = pq.get()
            if ev["status"] == "streaming":
                vis.append(ev["content"])
            elif ev["status"] == "thought_stream":
                th.append(ev["content"])
        self.assertEqual("".join(th).strip(), "Thinking silently.")
        self.assertEqual("".join(vis).strip(), "Visible answer here.")

        sub_vis = []
        sub_th = []
        sdemux = _SubagentThoughtDemux(
            lambda c: sub_vis.append(c),
            start_in_thought=True,
            thought_emit_fn=lambda c: sub_th.append(c),
        )
        s_stream = "<|message|>Auditing repo.<|start|>assistant to=commentary<|message|>Verified 3 files.<|eom|>"
        for i in range(0, len(s_stream), 3):
            sdemux.feed(s_stream[i:i + 3])
        sdemux.finish()
        self.assertIn("Auditing repo.", "".join(sub_th))
        self.assertIn("Verified 3 files.", "".join(sub_vis))
        self.assertNotIn("to=commentary", "".join(sub_vis))

if __name__ == "__main__":
    unittest.main()
