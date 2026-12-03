"""
Tests for chained tool calling, anti-hesitation continuation recovery,
cache-hit loop breaking, thought-separation safety, balanced inline PTC parsing,
and research-role chained tool execution.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from System.autonomy_core import AccessTier, TokenBudgetConfig
from System.autonomous_research_loop import AutonomousResearchOrchestrator
from System.tool_registry import GemmaToolRegistry
from main import ChatbotApp


def _make_mock_app(config=None):
    app = MagicMock(spec=ChatbotApp)
    app.config = config if config is not None else {}
    app.active_persona_level = 3
    app.model_path = "qwen3-coder.gguf"
    app.stop_process = MagicMock()
    app.stop_process.is_set.return_value = False
    app.process_queue = MagicMock()
    app.script_dir = ROOT
    tr = GemmaToolRegistry(app)
    app.tool_registry = tr
    app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)
    return app, tr


class TestChainedToolCalling(unittest.TestCase):
    def test_three_step_sequential_tool_chain_list_prompt(self):
        app, tr = _make_mock_app()
        seen_prompts = []

        def fake_infer(msgs, params):
            seen_prompts.append(msgs)
            step = len(seen_prompts)
            if step == 1:
                return 'read_file(path="alpha.py")'
            if step == 2:
                return 'research_knowledge_search(query="Relativization barrier")'
            return "Verified alpha.py against Relativization barrier: complete."

        app._run_blocking_inference = fake_infer
        first_resp = 'list_directory(path="System")'
        init_msgs = [
            {"role": "system", "content": "System"},
            {"role": "user", "content": "Inspect System and check barrier."},
        ]

        with patch.object(
            tr,
            "execute",
            side_effect=[
                "alpha.py",
                "def solve(): return 1",
                "Baker-Gill-Solovay (1975) relativization barrier",
            ],
        ) as mock_exec:
            res = ChatbotApp._run_tool_loop(
                app,
                first_resp,
                init_msgs,
                {},
                tool_cache={},
                original_query="Inspect System and check barrier.",
            )

        self.assertEqual(mock_exec.call_count, 3)
        self.assertEqual(res, "Verified alpha.py against Relativization barrier: complete.")
        # Step 1 follow-up should encourage chaining, not premature single-shot completion
        follow1 = seen_prompts[0][-1]["content"]
        self.assertIn("emit the next tool call immediately", follow1)
        self.assertNotIn("Deliver the final response now based on these results", follow1)

    def test_batch_plus_sequential_followup_str_prompt(self):
        app, tr = _make_mock_app()
        seen_prompts = []

        def fake_infer(msgs, params):
            seen_prompts.append(msgs)
            if len(seen_prompts) == 1:
                return 'read_file(path="notes.md")'
            return "Batch and follow-up complete."

        app._run_blocking_inference = fake_infer
        first_resp = 'list_directory(path="docs")\nget_system_stats()'

        with patch.object(
            tr,
            "execute",
            side_effect=["notes.md", '{"cpu": "12%"}', "Docs body"],
        ) as mock_exec:
            res = ChatbotApp._run_tool_loop(
                app,
                first_resp,
                "Read docs and check stats",
                {},
                tool_cache={},
                original_query="Read docs and check stats",
            )

        self.assertEqual(mock_exec.call_count, 3)
        self.assertEqual(res, "Batch and follow-up complete.")
        # Non-Gemma string follow-up retains Python stubs so chained calls continue seamlessly
        self.assertIn("[TOOL EXECUTION]", seen_prompts[0][0]["content"])
        self.assertIn("def read_file", seen_prompts[0][0]["content"])

    def test_mid_chain_hesitation_recovery_and_bound(self):
        app, tr = _make_mock_app({"max_tool_hesitation_nudges": 2})
        calls = {"n": 0}

        def fake_infer(msgs, params):
            calls["n"] += 1
            if calls["n"] == 1:
                return "I see foo.py in the listing. Next I will read foo.py. Would you like me to proceed?"
            if calls["n"] == 2:
                return 'read_file(path="foo.py")'
            return "Finished reading foo.py: contains helper()."

        app._run_blocking_inference = fake_infer
        with patch.object(tr, "execute", side_effect=["foo.py", "def helper(): pass"]) as mock_exec:
            res = ChatbotApp._run_tool_loop(
                app,
                'list_directory(path="src")',
                [{"role": "user", "content": "Inspect src/foo.py"}],
                {},
                tool_cache={},
            )

        self.assertEqual(mock_exec.call_count, 2)
        self.assertEqual(calls["n"], 3)
        self.assertEqual(res, "Finished reading foo.py: contains helper().")

        # Bounded cap: if model keeps hesitating indefinitely, stops after max_tool_hesitation_nudges=1
        app2, tr2 = _make_mock_app({"max_tool_hesitation_nudges": 1})
        nudge_calls = {"n": 0}

        def always_hesitate(msgs, params):
            nudge_calls["n"] += 1
            return "Shall I continue inspecting the file?"

        app2._run_blocking_inference = always_hesitate
        with patch.object(tr2, "execute", return_value="foo.py"):
            res2 = ChatbotApp._run_tool_loop(
                app2,
                'list_directory(path="src")',
                [{"role": "user", "content": "Check src"}],
                {},
                tool_cache={},
            )

        self.assertLessEqual(nudge_calls["n"], 3)  # bounded hesitation nudge cap
        self.assertEqual(res2, "Shall I continue inspecting the file?")

    def test_thought_isolation_prevents_false_hesitation(self):
        think_only_defer = "<think>Let me check foo.py next.</think>\nFinal verified answer: 42."
        inkling_defer = "<|content_thinking|>Next I'll inspect bar.py<|content_text|>All done and verified."
        visible_defer = "<think>Analyzing...</think>\nNext, I'll check foo.py. Should I proceed?"

        self.assertFalse(ChatbotApp._looks_like_tool_hesitation(think_only_defer))
        self.assertFalse(ChatbotApp._looks_like_tool_hesitation(inkling_defer))
        self.assertTrue(ChatbotApp._looks_like_tool_hesitation(visible_defer))

    def test_cached_repeat_loop_breaker(self):
        app, tr = _make_mock_app()
        infer_count = {"n": 0}

        def looping_infer(msgs, params):
            infer_count["n"] += 1
            if "Do NOT emit any tool calls" in str(msgs):
                return "Synthesized answer after loop break."
            return 'read_file(path="same.txt")'

        app._run_blocking_inference = looping_infer
        with patch.object(tr, "execute", return_value="file body") as mock_exec:
            res = ChatbotApp._run_tool_loop(
                app,
                'read_file(path="same.txt")',
                [{"role": "user", "content": "Read same.txt"}],
                {},
                tool_cache={},
            )

        self.assertEqual(mock_exec.call_count, 1)
        self.assertLessEqual(infer_count["n"], 4)
        self.assertEqual(res, "Synthesized answer after loop break.")

    def test_balanced_inline_ptc_nested_parens_and_multiline(self):
        _, tr = _make_mock_app()
        text = (
            'Checking proof now:\n'
            'lean4_verify(lean_code="theorem t (n : Nat) : n = n := rfl")\n'
            'Then writing helper:\n'
            'write_file(path="src/a.py", content="def f(x):\\n    return (x + 1)")\n'
        )
        calls = tr.parse_tool_calls(text)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "lean4_verify")
        self.assertEqual(calls[0][1]["lean_code"], "theorem t (n : Nat) : n = n := rfl")
        self.assertEqual(calls[1][0], "write_file")
        self.assertEqual(calls[1][1]["path"], "src/a.py")
        self.assertIn("return (x + 1)", calls[1][1]["content"])

    def test_research_orchestrator_call_role_chained_tools_and_tier_gate(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp_path = Path(tmpdir)
            app, tr = _make_mock_app()

            # 1) READ_ONLY blocks lean4_verify cleanly while permitting research_knowledge_search
            seen_prompts_ro = []

            def fake_llm_ro(sys_p, user_p, gkw):
                seen_prompts_ro.append((sys_p, user_p))
                if len(seen_prompts_ro) == 1:
                    return 'research_knowledge_search(query="AC0 parity")\nlean4_verify(lean_code="theorem x : True := trivial")', 40
                return "PASS: Grounded claim under Tier 0.", 20

            orch_ro = AutonomousResearchOrchestrator(
                app=app,
                llm_generate_fn=fake_llm_ro,
                db_path=str(tmp_path / "state_ro.db"),
                knowledge_db_path=str(tmp_path / "kb_ro.db"),
                max_access_tier=AccessTier.READ_ONLY,
            )
            with patch.object(tr, "execute", return_value="Furst-Saxe-Sipser parity bound") as mock_exec_ro:
                out_ro, _, tok_ro = orch_ro._call_role("auditor", "Investigate parity", cycle_num=1)

            self.assertEqual(mock_exec_ro.call_count, 1)
            self.assertEqual(mock_exec_ro.call_args[0][0], "research_knowledge_search")
            self.assertIn("[TOOL BLOCKED: `lean4_verify`", seen_prompts_ro[1][1])
            self.assertEqual(out_ro, "PASS: Grounded claim under Tier 0.")
            self.assertEqual(tok_ro, 60)

            # 2) VERIFIED_COMPUTE chains research_knowledge_search -> lean4_verify -> final output
            seen_prompts_vc = []

            def fake_llm_vc(sys_p, user_p, gkw):
                seen_prompts_vc.append((sys_p, user_p))
                step = len(seen_prompts_vc)
                if step == 1:
                    return 'research_knowledge_search(query="Nat commutativity")', 25
                if step == 2:
                    return 'lean4_verify(lean_code="theorem add_zero_eq (n : Nat) : n + 0 = n := rfl")', 30
                return "PASS: Verified theorem add_zero_eq cleanly.", 20

            orch_vc = AutonomousResearchOrchestrator(
                app=app,
                llm_generate_fn=fake_llm_vc,
                db_path=str(tmp_path / "state_vc.db"),
                knowledge_db_path=str(tmp_path / "kb_vc.db"),
                max_access_tier=AccessTier.VERIFIED_COMPUTE,
                budget=TokenBudgetConfig(max_tokens_per_cycle=5000),
            )
            with patch.object(
                tr,
                "execute",
                side_effect=["Mathlib Nat.add_zero", "VERIFIED (0 errors)"],
            ) as mock_exec_vc:
                out_vc, _, tok_vc = orch_vc._call_role("prover", "Prove n + 0 = n", cycle_num=2)

            self.assertEqual(mock_exec_vc.call_count, 2)
            self.assertEqual(mock_exec_vc.call_args_list[0][0][0], "research_knowledge_search")
            self.assertEqual(mock_exec_vc.call_args_list[1][0][0], "lean4_verify")
            self.assertEqual(out_vc, "PASS: Verified theorem add_zero_eq cleanly.")
            self.assertEqual(tok_vc, 75)


if __name__ == "__main__":
    unittest.main()
