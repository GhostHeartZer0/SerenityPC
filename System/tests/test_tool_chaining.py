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

if os.path.isfile(os.path.join(ROOT, "System", "autonomy_core.py")):
    from System.autonomy_core import AccessTier, TokenBudgetConfig
    from System.autonomous_research_loop import AutonomousResearchOrchestrator
    HAS_AUTONOMY_CORE = True
else:
    AccessTier = None
    TokenBudgetConfig = None
    AutonomousResearchOrchestrator = None
    HAS_AUTONOMY_CORE = False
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
                return 'research_knowledge_search(query="Relativization barrier")' if HAS_AUTONOMY_CORE else 'read_file(path="beta.py")'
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
        first_fn = "lean4_verify" if HAS_AUTONOMY_CORE else "read_file"
        first_arg_k = "lean_code" if HAS_AUTONOMY_CORE else "path"
        text = (
            'Checking proof now:\n'
            f'{first_fn}({first_arg_k}="theorem t (n : Nat) : n = n := rfl")\n'
            'Then writing helper:\n'
            'write_file(path="src/a.py", content="def f(x):\\n    return (x + 1)")\n'
        )
        calls = tr.parse_tool_calls(text)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], first_fn)
        self.assertEqual(calls[0][1][first_arg_k], "theorem t (n : Nat) : n = n := rfl")
        self.assertEqual(calls[1][0], "write_file")
        self.assertEqual(calls[1][1]["path"], "src/a.py")
        self.assertIn("return (x + 1)", calls[1][1]["content"])

    @unittest.skipUnless(HAS_AUTONOMY_CORE, "System.autonomy_core not present in this repo")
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


class TestToolRegistryAndOrchestrationSync(unittest.TestCase):
    def test_colon_prefixed_tool_calls_and_multi_call(self):
        from System.tool_registry import GemmaToolRegistry
        single = ':read_file:{"path":"System/pqc_crypto.py"}'
        parsed_single = GemmaToolRegistry.parse_tool_calls_static(single)
        self.assertEqual(parsed_single, [("read_file", {"path": "System/pqc_crypto.py"})])

        multi = (
            'Reading the file now:: :read_file:{"path":"C:\\\\SerenityPC\\\\System\\\\pqc_crypto.py"} '
            ':list_directory:{"path":"C:\\\\SerenityPC\\\\System"} '
            ':read_file:{"path":"C:\\\\SerenityPC\\\\System\\\\signal_ledger.md"}'
        )
        parsed_multi = GemmaToolRegistry.parse_tool_calls_static(multi)
        self.assertEqual(len(parsed_multi), 3)
        self.assertEqual(parsed_multi[0][0], "read_file")
        self.assertEqual(parsed_multi[1][0], "list_directory")
        self.assertEqual(parsed_multi[2][0], "read_file")

    def test_pair_serenity_peer_aliases_deaddrop_and_errors(self):
        import json
        import tempfile
        from System.tool_registry import GemmaToolRegistry

        app = MagicMock()
        app.config = {}
        tr = GemmaToolRegistry(app)
        tr.courier = MagicMock()
        tr.courier.mailbox.identity = {
            "peer_id": "self_peer",
            "display_name": "Self",
            "fingerprint": "fp123",
            "app_edition": "SerenityPC-Main",
            "ed25519_pub": "aa" * 32,
            "x25519_pub": "bb" * 32,
        }
        tr.courier.mailbox.list_peers.return_value = [{"peer_id": "p1"}]
        tr.courier.mailbox.register_peer_from_invite.return_value = {"peer_id": "p2"}
        tr.courier.mailbox.set_peer_dead_drop.return_value = True

        with tempfile.TemporaryDirectory() as tmpd:
            dd_dir = os.path.join(tmpd, "drop_zone")
            with patch("System.serenity_mail_courier.CrossStateP2PTransport.discover_wan_endpoint", return_value="1.2.3.4:8443"), \
                 patch("System.serenity_mail_courier.CrossStateP2PTransport.generate_invite_code", return_value="INVITE_OK"):
                res_gen = json.loads(tr.execute("pair_serenity_peer", {"action": "generate", "dead_drop_path": dd_dir}))
            self.assertEqual(res_gen["status"], "invite_generated")
            self.assertTrue(os.path.isdir(dd_dir))

            res_dd = json.loads(tr.execute("pair_serenity_peer", {"action": "set_dead_drop", "peer_id": "p1", "dead_drop_path": dd_dir}))
            self.assertEqual(res_dd["status"], "dead_drop_updated")
            tr.courier.mailbox.set_peer_dead_drop.assert_called_once_with("p1", dd_dir)

        res_acc = json.loads(tr.execute("pair_serenity_peer", {"action": "accept", "invite_code": "CODE"}))
        self.assertEqual(res_acc["status"], "peer_paired")

        res_list = json.loads(tr.execute("pair_serenity_peer", {"action": "list"}))
        self.assertEqual(res_list["status"], "ok")
        self.assertEqual(res_list["count"], 1)

        res_err = json.loads(tr.execute("pair_serenity_peer", {"action": "bogus_action"}))
        self.assertEqual(res_err["status"], "error")
        self.assertIn("Unrecognized action", res_err["error"])

    def test_s2s_enforcement_and_outbox_statuses(self):
        import json
        from System.tool_registry import GemmaToolRegistry

        app = MagicMock()
        app.config = {}
        app.messages = [{"role": "user", "content": "hi"}]
        tr = GemmaToolRegistry(app)
        tr.courier = MagicMock()
        tr.courier.dispatch_s2s_packet.return_value = {"status": "sent", "channel": "s2s"}
        tr.courier.mailbox.list_outbox.return_value = [{"id": 1, "status": "queued_offline"}]

        res_msg = json.loads(tr.execute("send_peer_message", {"peer_id": "p1", "message": "hello"}))
        res_mail = json.loads(tr.execute("send_peer_mail", {"peer_id": "p1", "body": "mail body"}))
        res_share = json.loads(tr.execute("share_chat_with_peer", {"peer_id": "p1"}))
        self.assertEqual(res_msg["channel"], "s2s")
        self.assertEqual(res_mail["channel"], "s2s")
        self.assertEqual(res_share["channel"], "s2s")
        self.assertEqual(tr.courier.dispatch_s2s_packet.call_count, 3)

        res_out = json.loads(tr.execute("check_serenity_mailbox", {"folder": "outbox", "sync_deaddrop": False}))
        self.assertEqual(res_out["folder"], "outbox")
        tr.courier.mailbox.list_outbox.assert_called_once_with(("pending", "queued_offline", "failed", "dead_letter"))

    def test_delegate_subtask_no_positional_arg_and_stop_merge_all_tiers(self):
        from System.tool_registry import GemmaToolRegistry
        from System.orchestration_manager import OrchestrationManager, _SubagentThoughtDemux

        app = MagicMock()
        app.config = {}
        app.active_persona_level = 6
        app.current_model_tier = "high"
        app.stop_strings_config = {"high": "<|im_end|>,<eos>", "quick": "<eos>"}
        app._get_inference_params = MagicMock(return_value={"temperature": 0.4})
        app.orchestration_manager = MagicMock()
        app.orchestration_manager.run_subagent.return_value = {"output": "ok"}

        tr = GemmaToolRegistry(app)
        out = tr.execute("delegate_subtask", {"subagent_level": 2, "task_description": "Check"})
        self.assertIn("ok", out)
        app._get_inference_params.assert_called_once_with()

        seen_params = []
        def fake_infer(msgs, params, stream_callback=None):
            seen_params.append(params)
            if stream_callback:
                stream_callback("<think>reasoning</think>final")
            return "<think>reasoning</think>final"

        app._run_blocking_inference = fake_infer
        app._is_qwen4_model = MagicMock(return_value=False)
        mgr = OrchestrationManager(app)
        for lvl in (1, 2, 3, 4, 5, 6):
            _, ans = mgr._invoke_subagent_llm(
                lvl, f"sub_{lvl}", "sys", "Task: Verify tier stop merge", None, lambda *a, **kw: None, lambda *a: None
            )
            self.assertEqual(ans, "final")
            self.assertTrue(seen_params[-1].get("stop"), f"Empty stop for lvl {lvl}")

        emitted = []
        dm = _SubagentThoughtDemux(emitted.append, activity_label="Lvl 2: Inspect auth")
        dm.feed("<think>secret</think>done")
        dm.finish()
        self.assertNotIn("[Reasoning internally...]", emitted)
        self.assertTrue(any("Lvl 2: Inspect auth" in c for c in emitted))
        self.assertTrue(any("done" in c for c in emitted))

    def test_native_tool_declarations_and_stop_hygiene(self):
        import json
        from types import SimpleNamespace

        qwen4_m = SimpleNamespace(
            chat_handler=None,
            chat_format="chat_template.default",
            _chat_handlers={"chat_template.default": object()},
            metadata={"tokenizer.chat_template": "{%- if tools -%}{{ render_tools(tools) }}{%- endif -%}"},
        )
        gemma4_m = SimpleNamespace(
            chat_handler=None,
            chat_format="chat_template.default",
            _chat_handlers={"chat_template.default": object()},
            metadata={"tokenizer.chat_template": "{%- if tools -%}{{ format_function_declaration(tool) }}{%- endif -%}"},
        )
        mm_m = SimpleNamespace(
            chat_handler=object(),
            metadata={"tokenizer.chat_template": "{%- if tools -%}x{%- endif -%}"},
        )
        plain_m = SimpleNamespace(
            chat_handler=None,
            metadata={"tokenizer.chat_template": "{% for m in messages %}{{ m.content }}{% endfor %}"},
        )
        self.assertTrue(ChatbotApp._supports_native_tool_declarations(qwen4_m))
        self.assertTrue(ChatbotApp._supports_native_tool_declarations(gemma4_m))
        self.assertFalse(ChatbotApp._supports_native_tool_declarations(mm_m))
        self.assertFalse(ChatbotApp._supports_native_tool_declarations(plain_m))

        with open(os.path.join(ROOT, "System", "params.json"), "r", encoding="utf-8") as pf:
            pjson = json.load(pf)
        self.assertNotIn("You:", pjson.get("stop", []))
        self.assertNotIn("Serenity:", pjson.get("stop", []))

        app = MagicMock(spec=ChatbotApp)
        app.current_model_tier = "transcendent"
        app.model_path = "Qwen4-35B-A3B.gguf"
        app.model = qwen4_m
        app.active_persona_level = 6
        app.stop_strings_config = {"transcendent": "</think>, </tool_call>, <tool_call|>, <|im_end|>"}
        app.temp_config = {"transcendent": 1.0}
        app.top_p_config = {"transcendent": 0.95}
        app.min_p_config = {"transcendent": 0.0}
        app.repeat_penalty_config = {"transcendent": 1.0}
        app.frequency_penalty_config = {"transcendent": 0.0}
        app.presence_penalty_config = {"transcendent": 0.0}
        app.top_k_config = {"transcendent": 20}
        app.config = {"reasoning_strength": "high", "thinking_checkbox": True, "dynamic_params_enabled": False}
        app._get_effective_context_size.return_value = 32768
        app.load_params = MagicMock()
        app.params = {}
        app._build_chat_template_kwargs = lambda te, rs: ChatbotApp._build_chat_template_kwargs(app, te, rs)
        app._is_qwen4_model = ChatbotApp._is_qwen4_model

        inf = ChatbotApp._get_inference_params(app)
        self.assertNotIn("</think>", inf["stop"])
        self.assertNotIn("</tool_call>", inf["stop"])
        self.assertNotIn("<tool_call|>", inf["stop"])
        self.assertIn("<|im_end|>", inf["stop"])

    def test_long_narration_hesitation_and_thought_planned_tool_call(self):
        long_stall = (
            "I will read the current state of `pqc_crypto.py` and list the directory contents.\n\n"
            "Proceeding with file inspection:\n1. Read `pqc_crypto.py`.\n2. List `System` directory.\n\n"
            "I am initiating these tool calls now.\n\n"
            "Regarding your questions:\n"
            + ("* Detailed commentary about architecture and non-main.py editing. " * 10)
            + "\n\nExecuting reads now."
        )
        self.assertGreater(len(long_stall), 480)
        self.assertTrue(ChatbotApp._is_tool_hesitation(long_stall, user_query="why'd you stop?"))
        self.assertTrue(ChatbotApp._is_tool_hesitation("Making the calls now:", user_query="why'd you stop?"))
        gemma_think_only = "<|channel>thought\nI am initiating tool calls now. Executing reads now.\n<channel|>Verified complete: 42."
        self.assertFalse(ChatbotApp._is_tool_hesitation(gemma_think_only, user_query="begin with Patch 1"))
        self.assertTrue(ChatbotApp._thought_planned_tool_call("Let me call `read_file` on pqc_crypto.py now."))
        self.assertFalse(ChatbotApp._thought_planned_tool_call("The user just greeted me, I will say hello."))

    def test_tool_loop_propagates_native_tools_and_strips_on_cache_break(self):
        from types import SimpleNamespace

        app, tr = _make_mock_app()
        app.model = SimpleNamespace(
            chat_handler=None,
            chat_format="chat_template.default",
            _chat_handlers={"chat_template.default": object()},
            metadata={
                "tokenizer.chat_template": (
                    "{%- if tools -%}{{ render_tools(tools) }}{%- endif -%}"
                    "{%- if message.get('tool_calls') -%}tc{%- endif -%}"
                    "{%- if role == 'tool' -%}tr{%- endif -%}"
                )
            },
        )
        seen_params = []

        def fake_infer(msgs, params):
            seen_params.append(dict(params))
            if "Do NOT emit any tool calls" in str(msgs):
                return "Done without tools."
            return '<tool_call>\n<function=read_file>\n<parameter=path>\na.py\n</parameter>\n</function>\n</tool_call>'

        app._run_blocking_inference = fake_infer
        with patch.object(tr, "execute", return_value="content_a"):
            res = ChatbotApp._run_tool_loop(
                app,
                '<tool_call>\n<function=read_file>\n<parameter=path>\na.py\n</parameter>\n</function>\n</tool_call>',
                [{"role": "user", "content": "Read a.py"}],
                {},
                tool_cache={},
                original_query="Read a.py",
            )
        self.assertEqual(res, "Done without tools.")
        self.assertTrue(seen_params[0].get("tools"))
        self.assertNotIn("tools", seen_params[-1])

    def test_read_file_containing_unrecognized_notice_does_not_abort_tool_loop(self):
        app, tr = _make_mock_app()
        seen_prompts = []

        def fake_infer(msgs, params):
            seen_prompts.append(msgs)
            return "Read main.py successfully; saw the guard string."

        app._run_blocking_inference = fake_infer
        first_resp = (
            "<think>Need to inspect main.py lines.</think>\n"
            "Let me read the relevant lines in main.py right now for you.\n"
            '<tool_call>\n<function=read_file_range>\n<parameter=path>\nmain.py\n</parameter>\n'
            '<parameter=start_line>\n11430\n</parameter>\n<parameter=end_line>\n11445\n</parameter>\n</function>\n</tool_call>'
        )
        obs_with_literal = '11437: and all("is not recognized in the registry" in r["observation"] for r in executed_records)'
        with patch.object(tr, "execute", return_value=obs_with_literal):
            res = ChatbotApp._run_tool_loop(
                app,
                first_resp,
                [{"role": "user", "content": "Read main.py"}],
                {},
                tool_cache={},
                original_query="Read main.py",
            )
        self.assertEqual(res, "Read main.py successfully; saw the guard string.")
        self.assertEqual(len(seen_prompts), 1)

        # Genuine unrecognized tool with >50 chars of prose still preserves original output
        app2, tr2 = _make_mock_app()
        app2._run_blocking_inference = MagicMock()
        prose_plus_fake = (
            "Here is a detailed baseline explanation with plenty of useful context for your question.\n"
            '{"name": "fake_nonexistent_tool", "arguments": {"x": 1}}'
        )
        with patch.object(tr2, "parse_tool_calls", return_value=[("fake_nonexistent_tool", {"x": 1})]):
            res2 = ChatbotApp._run_tool_loop(
                app2,
                prose_plus_fake,
                [{"role": "user", "content": "Explain x"}],
                {},
                tool_cache={},
            )
        self.assertEqual(res2, prose_plus_fake)
        app2._run_blocking_inference.assert_not_called()

    def test_subagent_tool_center_lists_tools_and_fallback(self):
        from System.subagent_tool_center import _list_all_tool_names, get_effective_subagent_tools

        app, _ = _make_mock_app()
        all_names = _list_all_tool_names(app)
        self.assertTrue(all_names)
        self.assertIn("read_file", all_names)
        self.assertIn("read_file_range", all_names)
        self.assertIn("list_directory", all_names)

        cfg_def = {"disabled_tools": ["web_search"], "serenitydev_exposed": False}
        eff_def = get_effective_subagent_tools(2, all_names, cfg_def)
        self.assertNotIn("web_search", eff_def)
        self.assertNotIn("delegate_to_serenitydev", eff_def)

        cfg_custom = {
            "serenitydev_exposed": False,
            "subagent_tool_overrides": {
                "2": {"use_default": False, "enabled_tools": ["read_file", "delegate_to_serenitydev"]},
            },
        }
        eff_custom = get_effective_subagent_tools(2, all_names, cfg_custom)
        self.assertEqual(eff_custom, ["read_file"])

    def test_subagent_tool_loop_thought_isolation_and_native_messages(self):
        from types import SimpleNamespace
        from System.orchestration_manager import OrchestrationManager

        seen_native = []
        app = MagicMock()
        app.config = {"subagent_tool_overrides": {"2": {"use_default": False, "enabled_tools": ["read_file"]}}}
        app.active_persona_level = 6
        app.current_model_tier = "search"
        app.model_path = "Qwen4-35B-A3B.gguf"
        app.model = SimpleNamespace(
            chat_handler=None,
            chat_format="chat_template.default",
            _chat_handlers={"chat_template.default": object()},
            metadata={
                "tokenizer.chat_template": (
                    "{%- if tools -%}{{ render_tools(tools) }}{%- endif -%}"
                    "{%- if message.get('tool_calls') -%}tc{%- endif -%}"
                    "{%- if role == 'tool' -%}tr{%- endif -%}"
                )
            },
        )
        app._supports_native_tool_declarations = lambda m: ChatbotApp._supports_native_tool_declarations(m)
        app._supports_native_tool_messages = lambda m: ChatbotApp._supports_native_tool_messages(m)
        app._get_inference_params = MagicMock(return_value={"temperature": 0.3})
        tr = GemmaToolRegistry(app)
        app.tool_registry = tr

        def fake_native_infer(msgs, params, stream_callback=None):
            seen_native.append(([dict(m) for m in msgs], dict(params)))
            if len(seen_native) == 1:
                return '<think>Ignore list_directory(path=".") inside thought.</think>\nread_file(path="a.py")'
            return "Subagent verified a.py."

        app._run_blocking_inference = fake_native_infer
        mgr = OrchestrationManager(app)
        with patch.object(tr, "execute", return_value="alpha=1") as mock_exec:
            _, ans = mgr._invoke_subagent_llm(
                2, "sub_nat", "System", "Read a.py", None, lambda *a, **kw: None, lambda *a: None
            )
        self.assertEqual(ans, "Subagent verified a.py.")
        mock_exec.assert_called_once_with("read_file", {"path": "a.py"})
        self.assertTrue(seen_native[0][1].get("tools"))
        turn2_msgs = seen_native[1][0]
        asst_tc = [m for m in turn2_msgs if m.get("role") == "assistant"][0]
        self.assertEqual(asst_tc["content"], "")
        self.assertIsInstance(asst_tc["tool_calls"][0]["function"]["arguments"], dict)
        self.assertEqual(asst_tc["tool_calls"][0]["function"]["arguments"], {"path": "a.py"})
        self.assertEqual(turn2_msgs[-1]["role"], "tool")
        self.assertEqual(turn2_msgs[-1]["tool_call_id"], asst_tc["tool_calls"][0]["id"])

        # Non-native fallback: no tools= in params, assistant/user tool results appended
        seen_fb = []
        app.model = None
        def fake_fb_infer(msgs, params, stream_callback=None):
            seen_fb.append(([dict(m) for m in msgs], dict(params)))
            if len(seen_fb) == 1:
                return 'read_file(path="b.py")'
            return "Fallback done."

        app._run_blocking_inference = fake_fb_infer
        with patch.object(tr, "execute", return_value="beta=2"):
            _, ans_fb = mgr._invoke_subagent_llm(
                2, "sub_fb", "System", "Read b.py", None, lambda *a, **kw: None, lambda *a: None
            )
        self.assertEqual(ans_fb, "Fallback done.")
        self.assertNotIn("tools", seen_fb[0][1])
        self.assertIn("def read_file", seen_fb[0][0][0]["content"])
        self.assertEqual(seen_fb[1][0][-1]["role"], "user")
        self.assertIn("beta=2", seen_fb[1][0][-1]["content"])

    def test_qwen4_jinja_template_requires_dict_arguments(self):
        import jinja2
        qwen4_tpl = (
            "{%- for m in messages -%}"
            "{%- if m.get('tool_calls') -%}"
            "{%- for tc in m['tool_calls'] -%}"
            "{%- set args = tc['function']['arguments'] -%}"
            "{%- if args is mapping -%}"
            "{{ tc['function']['name'] }}:{{ args|tojson }}"
            "{%- elif args is not none and (args is not string or (args|trim) != '') -%}"
            "{{ raise_exception('Unexpected argument types. Expected dict.') }}"
            "{%- endif -%}"
            "{%- endfor -%}"
            "{%- endif -%}"
            "{%- endfor -%}"
        )
        env = jinja2.Environment()
        def _raise(msg): raise ValueError(msg)
        tpl = env.from_string(qwen4_tpl)
        rendered = tpl.render(
            messages=[{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": {"path": "a.py"}}}]}],
            raise_exception=_raise,
        )
        self.assertIn("read_file:", rendered)
        with self.assertRaises(ValueError):
            tpl.render(
                messages=[{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.py"}'}}]}],
                raise_exception=_raise,
            )

    def test_xml_param_schema_scalar_coercion_and_gemma4_empty_content(self):
        app, tr = _make_mock_app()
        raw_xml = (
            "<tool_call>\n<function=read_file_range>\n"
            "<parameter=path>\n12345\n</parameter>\n"
            "<parameter=start>\n1\n</parameter>\n"
            "<parameter=end>\n10\n</parameter>\n"
            "</function>\n</tool_call>"
        )
        calls = tr.parse_tool_calls(raw_xml)
        self.assertEqual(calls, [("read_file_range", {"path": "12345", "start": 1, "end": 10})])
        self.assertIsInstance(calls[0][1]["path"], str)
        self.assertIsInstance(calls[0][1]["start"], int)

        # Boolean coercion (must not fall into bool("false") == True)
        raw_bool = (
            "<tool_call>\n<function=write_file>\n"
            "<parameter=path>\na.txt\n</parameter>\n"
            "<parameter=content>\nhi\n</parameter>\n"
            "<parameter=overwrite>\nfalse\n</parameter>\n"
            "</function>\n</tool_call>"
        )
        calls_b = GemmaToolRegistry.parse_tool_calls_static(raw_bool)
        self.assertEqual(calls_b[0][1]["overwrite"], False)

        # Gemma-4 native tool loop must keep assistant_tc_msg["content"] == ""
        app.model = MagicMock()
        app.model.metadata = {"general.architecture": "gemma4", "tokenizer.chat_template": "<|tool_response>prev_message_type tool_calls role == 'tool'"}
        app.model.chat_format = "chat_template.default"
        app.model._chat_handlers = {"chat_template.default": lambda **kw: None}
        app.model.chat_handler = None
        app.model_path = "gemma-4-26B.gguf"
        seen_loop_msgs = []
        def fake_infer_g4(msgs, params, **kw):
            seen_loop_msgs.append(msgs)
            return "<channel|>Done."
        app._run_blocking_inference = fake_infer_g4
        with patch.object(tr, "execute", return_value="ok"):
            out = ChatbotApp._run_tool_loop(
                app,
                "Checking Docs now.<|tool_call>call:list_directory{path:<|\"|>Docs<|\"|>}<tool_call|>",
                [{"role": "system", "content": "S"}, {"role": "user", "content": "List Docs"}],
                {},
            )
        self.assertIn("Done.", out)
        asst_tc = [m for m in seen_loop_msgs[0] if m.get("role") == "assistant" and m.get("tool_calls")]
        self.assertEqual(len(asst_tc), 1)
        self.assertEqual(asst_tc[0]["content"], "")


if __name__ == "__main__":
    unittest.main()
