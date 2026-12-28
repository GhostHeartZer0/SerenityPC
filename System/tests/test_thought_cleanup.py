import queue
import types
import pytest

import main as app_main
from System.autonomy_core import truncate_tool_output
from System.budget_limits import apply_tool_output_guard, enforce_tool_cap, guard_tool_output
from System.fluff_trimmer import strip_thought_tags
from System.orchestration_manager import OrchestrationManager, _SubagentThoughtDemux, _strip_thought_control_tags
from System.thought_isolation import ThoughtIsolation, strip_reasoning
from System.vision_handler import VisionHandler

LEAKS = [
    "<think>secret</think>Answer",
    "<|think|>secret</|think|>Answer",
    "[THOUGHT]secret[/THOUGHT]Answer",
    "<reasoning>secret</reasoning>Answer",
    "<|channel>thought\nsecret<channel|>Answer",
    "<|content_thinking|>secret<|end_message|><|content_text|>Answer",
    "to=self<|message|>secret<|eom|><|start|>assistant to=user<|message|>Answer",
    "secret</think>Answer",
]


@pytest.mark.parametrize("raw", LEAKS)
def test_strip_reasoning_never_leaks(raw):
    assert strip_reasoning(raw) == "Answer"
    assert strip_thought_tags(raw) == "Answer"


@pytest.mark.parametrize("reply", [
    "Use the `<think>` tag to open reasoning. Then continue.",
    "Close it with `</think>` and you are done.",
    "Inline phrase `use </think> here` and ``<think>`` double backticks stay.",
    "Inkling `<|content_thinking|>` and Gemma `<|channel>thought` stay.",
    "Example:\n```\n<think>demo</think>\n<reasoning>more</reasoning>\n```\nDone.",
])
def test_quoted_markers_survive(reply):
    assert strip_reasoning(reply) == reply
    assert ThoughtIsolation().sanitize_speech(reply) == reply
    assert VisionHandler.split_thoughts_and_answer(reply) == ("", reply)
    assert _strip_thought_control_tags(reply) == reply
    assert app_main.ChatbotApp._split_step_thought_and_visible(reply) == ("", reply)
    assert app_main.ChatbotApp._has_ui_tag_leak(reply) is False


def test_code_fence_cannot_hide_the_real_closer():
    raw = "plan\n```\nnotes\n</think>\n```\nAnswer"
    assert "plan" not in strip_reasoning(raw)


def test_demux_preserves_quoted_tags_and_isolates_midstream_reasoning():
    pq = queue.Queue()
    demux = app_main._ChatStreamDemux(pq, start_in_thought=False, protocol="think_xml", thinking_enabled=True)
    stream = "Here is `<think>` inline. <reasoning>hidden</reasoning> Visible end."
    for i in range(0, len(stream), 3):
        demux.feed(stream[i:i + 3])
    demux.finish()
    evs = [pq.get() for _ in range(pq.qsize())]
    vis = "".join(e["content"] for e in evs if e["status"] == "streaming")
    th = "".join(e["content"] for e in evs if e["status"] == "thought_stream")
    assert "`<think>`" in vis
    assert "Visible end." in vis
    assert "hidden" not in vis
    assert "hidden" in th

    # Subagent demux also preserves quoted tags
    sub_vis = []
    sub_th = []
    sdemux = _SubagentThoughtDemux(
        lambda c: sub_vis.append(c),
        start_in_thought=False,
        thought_emit_fn=lambda c: sub_th.append(c),
    )
    for tok in ["Keep `</think>` intact.\n", "<reasoning>sub secret</reasoning>", "Done."]:
        sdemux.feed(tok)
    sdemux.finish()
    joined_sub = " ".join(sub_vis)
    assert "`</think>`" in joined_sub
    assert "Done." in joined_sub
    assert "sub secret" not in joined_sub
    assert "sub secret" in "".join(sub_th)


def test_stop_strings_never_include_inline_think_tags_even_when_thinking_off():
    app = app_main.ChatbotApp.__new__(app_main.ChatbotApp)
    app.current_model_tier = "low"
    app.model_path = "Qwen4-35B.gguf"
    app.model = None
    app.stop_strings_config = {
        "low": "###, </think>, <channel|>, Serenity:, You:, <|im_end|>, <eos>"
    }
    app.temp_config = {"low": 0.7}
    app.top_p_config = {"low": 0.95}
    app.min_p_config = {"low": 0.05}
    app.repeat_penalty_config = {"low": 1.0}
    app.frequency_penalty_config = {"low": 0.0}
    app.presence_penalty_config = {"low": 0.0}
    app.top_k_config = {"low": 40}
    app.config = {
        "thinking_checkbox": False,
        "reasoning_strength": "off",
        "dynamic_params_enabled": False,
    }
    app.params = {"stop": ["</thought>", "<|channel>", "<tool_call|>"]}
    app.load_params = lambda tier: None
    app._get_effective_context_size = lambda tier, lvl: 32768
    app.dynamic_param_registry = types.SimpleNamespace(adjust_params=lambda p, f: (f, None))

    out = app._get_inference_params([{"role": "user", "content": "hi"}])
    stops = {s.lower() for s in out.get("stop", [])}
    for forbidden in ("</think>", "</thought>", "<channel|>", "<|channel>", "###", "serenity:", "you:", "<tool_call|>"):
        assert forbidden not in stops
    assert "<|im_end|>" in stops
    assert "<eos>" in stops


def test_subagent_never_stops_early_on_length_or_mid_hop_hesitation():
    recorded = []

    class _FakeReg:
        def get_definitions(self, level=2, user_query=None):
            return [{"type": "function", "function": {"name": "list_directory", "description": "list", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]
        def execute(self, name, args):
            return "file_a.py\nfile_b.py"
        def parse_tool_calls(self, text):
            if "call:list_directory" in text:
                return [("list_directory", {"path": "."})]
            return []

    def _fake_infer(msgs, params, stream_callback=None, out_tool_calls=None, out_meta=None):
        recorded.append((len(msgs), dict(params)))
        idx = len(recorded)
        if idx == 1:
            return 'call:list_directory{path:"."}'
        if idx == 2:
            # Hop 1 hesitation should be nudged (previously only hop 0 was nudged!)
            return "I will inspect the files next."
        if idx == 3:
            # Partial response hitting finish_reason == "length"
            if isinstance(out_meta, dict):
                out_meta["finish_reason"] = "length"
            return "Part 1 of answer"
        if isinstance(out_meta, dict):
            out_meta["finish_reason"] = "stop"
        return "Part 2 completed."

    fake_app = types.SimpleNamespace(
        config={"delegation_model_mode": "lvl6_7_model"},
        stop_strings_config={"low": "###, </think>, Serenity:, <|im_end|>"},
        model_paths={"low": "qwen.gguf"},
        model_path="qwen.gguf",
        current_model_tier="low",
        active_persona_level=6,
        tool_registry=_FakeReg(),
        budget_tracker=None,
        process_queue=None,
        _run_blocking_inference=_fake_infer,
    )
    orch = OrchestrationManager(app_ref=fake_app)
    res = orch.run_subagent(
        orchestrator_level=6,
        subagent_level=3,
        task_description="Inspect repo files",
        params={"stop": ["###", "</think>", "<|im_end|>"]},
    )
    assert res["ok"] is True
    assert "Part 1 of answer" in res["output"]
    assert "Part 2 completed." in res["output"]
    assert len(recorded) == 4
    for _, p in recorded:
        stops = {s.lower() for s in p.get("stop", [])}
        assert "###" not in stops
        assert "</think>" not in stops
        assert "serenity:" not in stops


def test_tool_truncation_never_slices_by_characters():
    # Single 50,000-char line must NEVER be sliced mid-line
    single_long_line = "A" * 50000
    assert guard_tool_output(single_long_line, "read_file", max_lines=200) == single_long_line
    assert enforce_tool_cap(single_long_line, {"tool_output_token_cap": 256}) == single_long_line
    assert truncate_tool_output(single_long_line, token_cap=256) == single_long_line
    assert apply_tool_output_guard(single_long_line, "run_terminal_command", {}) == single_long_line

    # Multi-line output truncates strictly on whole-line boundaries
    many_lines = "\n".join(f"line_{i:04d}=" + ("X" * 200) for i in range(3000))
    guarded = guard_tool_output(many_lines, "read_file", max_lines=500, spill_to_file=False)
    assert "line_0000=" in guarded
    assert "line_2999=" in guarded
    assert "TOOL OUTPUT TRUNCATED BY GUARD: 3,000 lines exceeded 500 line limit" in guarded



def test_subagent_never_truncates_over_6_passes_and_emits_85_95_warnings():
    import queue as _q
    from System.tool_registry import GemmaToolRegistry

    pq = _q.Queue()
    pass_count = {"n": 0}

    def _fake_infer(msgs, params, stream_callback=None, out_tool_calls=None, out_meta=None):
        pass_count["n"] += 1
        idx = pass_count["n"]
        chunk = f"chunk_{idx}_" + ("Z" * 160)
        if stream_callback:
            stream_callback(chunk)
        if isinstance(out_meta, dict):
            out_meta["tokens_generated"] = 200
            out_meta["finish_reason"] = "length" if idx < 6 else "stop"
        return chunk

    fake_app = types.SimpleNamespace(
        config={
            "delegation_model_mode": "lvl6_7_model",
            "subagent_token_caps": {"per_level": {"3": 1000}},
        },
        model_paths={"low": "qwen.gguf"},
        model_path="qwen.gguf",
        current_model_tier="low",
        active_persona_level=6,
        tool_registry=None,
        budget_tracker=None,
        process_queue=pq,
        _run_blocking_inference=_fake_infer,
    )
    orch = OrchestrationManager(app_ref=fake_app)
    res = orch.run_subagent(
        orchestrator_level=6,
        subagent_level=3,
        task_description="Long multi-pass output",
        params={"stop": ["<|im_end|>"]},
    )
    assert res["ok"] is True
    assert pass_count["n"] == 6
    for i in range(1, 7):
        assert f"chunk_{i}_" in res["output"]

    msgs = []
    while not pq.empty():
        msgs.append(pq.get())
    warn_texts = [m.get("content", "") for m in msgs if m.get("status") == "subagent_log_update"]
    assert any("TOKEN WARNING (85%)" in w for w in warn_texts)
    assert any("TOKEN WARNING (95%)" in w for w in warn_texts)

    # GemmaToolRegistry.execute must never truncate delegate_subtask even above 5000 lines
    big_sub_out = "\n".join(f"subline_{i}" for i in range(6000))
    dummy_app = types.SimpleNamespace(
        config={"tool_output_token_cap": 256, "tool_output_guard": {"enabled": True, "max_lines_per_call": 200}},
        orchestration_manager=types.SimpleNamespace(
            run_subagent=lambda **kw: {"ok": True, "output": big_sub_out}
        ),
        active_persona_level=6,
        orchestrator_persona_level=6,
    )
    reg = GemmaToolRegistry(dummy_app)
    out = reg.execute("delegate_subtask", {"subagent_level": 2, "task_description": "big"})
    assert "subline_0" in out and "subline_5999" in out
    assert "TRUNCATED" not in out
