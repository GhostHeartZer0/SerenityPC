import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(ROOT_DIR / "System") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "System"))

from main import ChatbotApp
from System.tool_registry import (
    GemmaToolRegistry,
    extract_cd_target,
    run_shell_command,
    split_shell_segments,
)


def _make_app(tmp_path, model_path="Qwen4-35B-A3B.gguf", tpl=None, extra_cfg=None):
    app = MagicMock(spec=ChatbotApp)
    app.script_dir = str(tmp_path)
    app.dirs = {
        "System": str(tmp_path / "System"),
        "Users": str(tmp_path / "Users"),
        "History": str(tmp_path / "History"),
        "Logs": str(tmp_path / "Logs"),
        "Models": str(tmp_path / "Models"),
    }
    for d in app.dirs.values():
        os.makedirs(d, exist_ok=True)
    app.config = {"offline_mode": False, "expanded_file_access": False}
    if extra_cfg:
        app.config.update(extra_cfg)
    app.active_persona_level = 2
    app.current_model_tier = "search"
    app.model_path = model_path
    app.stop_process = MagicMock()
    app.stop_process.is_set.return_value = False
    app.process_queue = MagicMock()
    app.vault_manager = None
    app._ensure_model_chat_format = MagicMock()
    app._detect_any_tool_calls = lambda c: ChatbotApp._detect_any_tool_calls(app, c)
    app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)

    if tpl is not None:
        m = MagicMock()
        m.chat_handler = None
        m.chat_format = "chat_template.default"
        m._chat_handlers = {"chat_template.default": MagicMock()}
        m.metadata = {"tokenizer.chat_template": tpl}
        app.model = m
    else:
        app.model = None

    tr = GemmaToolRegistry(app)
    app.tool_registry = tr
    return app, tr


def test_all_tool_definitions_conform_to_openai_function_schema(tmp_path):
    _, tr = _make_app(tmp_path)

    for entry in GemmaToolRegistry.DEFAULT_TOOLS:
        assert entry.get("type") == "function"
        assert "function" in entry and isinstance(entry["function"], dict)

    # Include dynamic tool without type to verify get_definitions normalizes it
    tr.tools = list(tr.tools) + [{
        "function": {
            "name": "read_file",
            "description": "Custom dynamic override",
            "parameters": {
                "type": "OBJECT",
                "properties": {"path": {"type": "STRING"}},
                "required": ["path"],
            },
        }
    }]
    defs = tr.get_definitions(level=7)
    assert len(defs) > 0
    for d in defs:
        assert d.get("type") == "function"
        fn = d["function"]
        assert isinstance(fn["name"], str) and fn["name"]
        params = fn["parameters"]
        assert params["type"] == "object"
        for prop in params.get("properties", {}).values():
            assert prop["type"] in ("string", "integer", "number", "boolean", "array", "object")


def test_native_jinja_mode_omits_ptc_and_gemma_stubs_and_keeps_tools(tmp_path):
    qwen_tpl = "{%- if tools -%}<tools>{{ tools }}</tools>{%- endif -%}{%- if message.get('tool_calls') -%}tool_response{%- endif -%}"
    gemma_tpl = "{%- if tools -%}{{- format_function_declaration(t) -}}{%- endif -%}{%- if message.get('tool_calls') -%}role == 'tool'{%- endif -%}"

    for mp, tpl in [("Qwen4-35B-A3B.gguf", qwen_tpl), ("gemma-4-26B-A4B-doc.gguf", gemma_tpl)]:
        app, tr = _make_app(tmp_path, model_path=mp, tpl=tpl)
        assert ChatbotApp._get_tool_calling_mode(app.model, mp) == "native_jinja"

        seen_sys = []
        seen_tools = []
        call_n = {"n": 0}

        def fake_infer(msgs, params, **kwargs):
            call_n["n"] += 1
            seen_sys.append(msgs[0]["content"])
            seen_tools.append(params.get("tools"))
            if call_n["n"] == 1:
                return '<tool_call>{"name": "read_file", "arguments": {"path": "b.txt"}}</tool_call>'
            return "<think>Checked b.txt.</think>Done."

        app._run_blocking_inference = fake_infer
        init_msgs = [{"role": "system", "content": "You are Serenity."}, {"role": "user", "content": "Read a and b"}]
        with patch.object(tr, "execute", side_effect=["A body", "B body"]):
            res = ChatbotApp._run_tool_loop(
                app,
                '<tool_call>{"name": "read_file", "arguments": {"path": "a.txt"}}</tool_call>',
                init_msgs,
                {"tools": tr.get_definitions(2)},
                original_query="Read a and b",
            )

        assert res == "<think>Checked b.txt.</think>Done."
        assert len(seen_tools) == 2
        assert all(isinstance(t, list) and len(t) > 0 for t in seen_tools)
        for s in seen_sys:
            assert "[PROGRAMMATIC TOOL CALLING]" not in s
            assert "<|tool>declaration:" not in s

    # Non-native models keep fallback modes
    assert ChatbotApp._get_tool_calling_mode(None, "gemma-4-26B.gguf") == "gemma_manual"
    assert ChatbotApp._get_tool_calling_mode(None, "llama-3-8b.gguf") == "ptc_fallback"


def test_structured_delta_tool_calls_accumulation_and_execution(tmp_path):
    app, tr = _make_app(tmp_path, model_path="Qwen4-35B-A3B.gguf")
    chunks = [
        {"choices": [{"delta": {"reasoning_content": "Need to read file."}, "finish_reason": None}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "read_", "arguments": '{"pa'}}]}, "finish_reason": None}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "file", "arguments": 'th": "notes.txt"}'}}]}, "finish_reason": "tool_calls"}]},
    ]
    app._open_guarded_chat_stream = MagicMock(return_value=(iter(chunks), []))

    captured_calls = []
    text_out = ChatbotApp._run_blocking_inference(
        app,
        [{"role": "user", "content": "Read notes.txt"}],
        {},
        out_tool_calls=captured_calls,
    )
    assert captured_calls == [("read_file", {"path": "notes.txt"})]
    assert "<think>Need to read file.</think>" in text_out

    # When out_tool_calls is omitted, _run_blocking_inference emits parseable fallback <tool_call>
    app._open_guarded_chat_stream = MagicMock(return_value=(iter(chunks), []))
    fallback_text = ChatbotApp._run_blocking_inference(app, [{"role": "user", "content": "Read notes.txt"}], {})
    assert tr.parse_tool_calls(fallback_text) == [("read_file", {"path": "notes.txt"})]

    # _run_tool_loop executes structured_tool_calls directly without needing text markup
    app._run_blocking_inference = MagicMock(return_value="Read notes successfully.")
    with patch.object(tr, "execute", return_value="Notes contents") as mock_exec:
        out = ChatbotApp._run_tool_loop(
            app,
            "<think>Thinking only</think>",
            [{"role": "user", "content": "Read notes.txt"}],
            {},
            structured_tool_calls=[("read_file", {"path": "notes.txt"})],
        )
    mock_exec.assert_called_once_with("read_file", {"path": "notes.txt"})
    assert out == "Read notes successfully."


def test_native_history_serialization_renders_with_qwen4_and_gemma4_jinja_templates():
    from llama_cpp.llama_chat_format import Jinja2ChatFormatter

    # Exact patterns from Qwen4 and Gemma-4 GGUF templates
    qwen_tpl = (
        "{%- for m in messages -%}"
        "{%- if m.role == 'assistant' and m.get('tool_calls') -%}"
        "{%- for tc in m.tool_calls -%}"
        "{%- if tc.function.arguments is mapping -%}"
        "{{ tc.function.name }}:{% for k, v in tc.function.arguments | items %}{{ k }}={{ v }}{% endfor %}"
        "{%- else -%}{{ raise_exception('Unexpected argument types. Expected dict.') }}{%- endif -%}"
        "{%- endfor -%}"
        "{%- elif m.role == 'tool' -%}[TOOL:{{ m.tool_call_id }}={{ m.content }}]{%- endif -%}"
        "{%- endfor -%}"
    )
    gemma_tpl = (
        "{%- for m in messages -%}"
        "{%- if m.role == 'assistant' and m.get('tool_calls') -%}"
        "{%- for tc in m.tool_calls -%}"
        "{%- if tc.function.arguments is mapping -%}"
        "<|tool_call>call:{{ tc.function.name }}{{'{'}}{% for k, v in tc.function.arguments | dictsort %}{{ k }}:{{ v }}{% endfor %}{{'}'}}<tool_call|>"
        "{%- endif -%}"
        "{%- endfor -%}"
        "{%- endif -%}"
        "{%- endfor -%}"
    )

    records = [{"call_id": "tc_0_0", "call_name": "read_file", "args": {"path": "a.txt"}, "observation": "ok"}]
    for tpl, expected in [(qwen_tpl, "read_file:path=a.txt"), (gemma_tpl, "<|tool_call>call:read_file{path:a.txt}<tool_call|>")]:
        m_obj = MagicMock()
        m_obj.metadata = {"tokenizer.chat_template": tpl}
        asst_msg = ChatbotApp._build_native_tool_call_msg(records, step_thought="inspecting", model_obj=m_obj)
        assert isinstance(asst_msg["tool_calls"][0]["function"]["arguments"], dict)
        assert asst_msg["reasoning_content"] == "inspecting"
        fmt = Jinja2ChatFormatter(template=tpl, eos_token="<eos>", bos_token="<bos>")
        rendered = fmt(messages=[asst_msg, {"role": "tool", "tool_call_id": "tc_0_0", "name": "read_file", "content": "ok"}])
        assert expected in rendered.prompt


def test_powershell_execution_semicolon_preservation_cd_drawer_and_safety(tmp_path):
    # 1. Segment splitter preserves quoted semicolons and splits unquoted ones
    segs = split_shell_segments('cd "C:\\My;Dir" && git status; echo "a;b"')
    assert segs == ['cd "C:\\My;Dir"', "git status", 'echo "a;b"']
    assert extract_cd_target('cd /d "C:\\Repo"') == r"C:\Repo"
    assert extract_cd_target("Set-Location -Path System") == "System"

    # 2. Compound command preserves ';' verbatim (no ';' -> '&&' mutation) and returns UTF-8 output
    proc = run_shell_command('Write-Output "alpha"; Write-Output "beta — ✓"', cwd=str(tmp_path))
    assert proc.returncode == 0
    assert "alpha" in proc.stdout
    assert "beta — ✓" in proc.stdout

    # 3. Drawer standalone cd updates _terminal_cwd cleanly (no UnboundLocalError)
    sub = tmp_path / "subdir"
    sub.mkdir()
    drawer_app = ChatbotApp.__new__(ChatbotApp)
    drawer_app.script_dir = str(tmp_path)
    drawer_app._terminal_cwd = str(tmp_path)
    drawer_app.process_queue = MagicMock()
    drawer_app._emit_terminal_log = MagicMock()
    cd_out = ChatbotApp.run_terminal_drawer_command(drawer_app, f'cd "{sub}"')
    assert "Changed directory to" in cd_out
    assert drawer_app._terminal_cwd == str(sub)

    # 4. Sandbox & PowerShell safety guards
    app, tr = _make_app(tmp_path, extra_cfg={"expanded_file_access": False})
    app.vault_manager = MagicMock()
    app.vault_manager.has_full_repo_read_access.return_value = True
    app._confirm_terminal_command = MagicMock(return_value=True)
    observed_cmds = []
    app.run_terminal_drawer_command = lambda cmd, cwd=None: (observed_cmds.append(cmd) or "ok")

    # Semicolon command inside sandbox passes verbatim without && rewrite
    assert tr.execute("run_terminal_command", {"command": "git status; git log -n 1"}) == "ok"
    assert observed_cmds[-1] == "git status; git log -n 1"

    # Compound cd inside sandbox allowed; compound cd escaping sandbox blocked
    assert tr.execute("run_terminal_command", {"command": f'cd "{sub}" && git status'}) == "ok"
    outside = tmp_path.parent
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": f'cd "{sub}"; cd "{outside}"'})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": r'cd /d "C:\Windows" && dir'})

    # PowerShell sensitive, destructive, and offline commands blocked
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "Get-Content .env"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "gc vault_state.json"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "Write-Output $env:SERENITY_ENCRYPTED_STORAGE_KEY"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "Remove-Item -Recurse -Force C:\\"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": "Clear-Disk -Number 0"})
    assert "SECURITY RESTRICTION" in tr.execute("run_terminal_command", {"command": r"Remove-ItemProperty -Path HKLM:\SOFTWARE\Test -Name Foo"})

    app.config["offline_mode"] = True
    assert "OFFLINE MODE" in tr.execute("run_terminal_command", {"command": "Invoke-WebRequest https://example.com"})
    assert "OFFLINE MODE" in tr.execute("run_terminal_command", {"command": "Test-NetConnection example.com"})
    assert "OFFLINE MODE" in tr.execute("run_terminal_command", {"command": "Resolve-DnsName example.com"})


def test_subagent_multihop_tool_calling_refusal_recovery_and_local_range_args(tmp_path):
    from System.budget_limits import BudgetTracker
    from System.orchestration_manager import OrchestrationManager

    qwen_tpl = "{%- if tools -%}<tools>{{ tools }}</tools>{%- endif -%}{%- if message.get('tool_calls') -%}tool_response{%- endif -%}"
    app, tr = _make_app(
        tmp_path,
        model_path="Qwen4-35B-A3B.gguf",
        tpl=qwen_tpl,
        extra_cfg={"delegation_model_mode": "lvl6_7_model", "offline_mode": True},
    )
    app.budget_tracker = BudgetTracker(app)
    app.orchestrator_persona_level = 6
    app.active_persona_level = 6
    app.model_paths = {"search": "Qwen4-35B-A3B.gguf", "high": "Qwen4-35B-A3B.gguf", "fast": "Qwen4-35B-A3B.gguf"}

    # Create real local file inside tmp_path/Users so L2 local read_file_range works
    target_dir = tmp_path / "Users" / "demo"
    target_dir.mkdir(parents=True)
    sample_file = target_dir / "notes.py"
    sample_file.write_text("VALUE = 42\n", encoding="utf-8")

    orch = OrchestrationManager(app_ref=app)

    # 1. _gather_local_search_context must pass 'start'/'end' (not 'start_line'/'end_line')
    ctx_out = orch._gather_local_search_context(f"Inspect {sample_file}")
    assert "VALUE = 42" in ctx_out

    # 2. Subagent Lvl 5 executes 5 sequential tool hops (structured delta.tool_calls + refusal recovery on hop 0)
    recorded = []
    step = {"n": 0}

    def fake_sub_infer(msgs, params, stream_callback=None, out_tool_calls=None):
        step["n"] += 1
        recorded.append((list(msgs), dict(params)))
        if step["n"] == 1:
            # Simulates initial refusal / directive echo before tool recovery nudge
            return "The provided context_slice is insufficient. [DELEGATION DIRECTIVE]"
        if 2 <= step["n"] <= 6:
            # 5 sequential tool calls via structured out_tool_calls
            out_tool_calls.append(("read_file", {"path": f"{target_dir}/notes.py"}))
            return "<think>Reading file step.</think>"
        return "Verified VALUE = 42 across 5 hops."

    app._run_blocking_inference = fake_sub_infer
    with patch.object(tr, "execute", return_value="VALUE = 42") as mock_exec:
        res = orch.run_subagent(
            orchestrator_level=6,
            subagent_level=5,
            task_description="Verify VALUE in notes.py",
            params={"tools": [{"type": "function", "function": {"name": "delegate_subtask"}}]},
        )

    assert res["ok"] is True
    assert res["output"] == "Verified VALUE = 42 across 5 hops."
    assert mock_exec.call_count == 5
    # Native Jinja mode: tools= passed cleanly without [PROGRAMMATIC TOOL CALLING] stubs
    assert "[PROGRAMMATIC TOOL CALLING]" not in recorded[0][0][0]["content"]
    assert isinstance(recorded[0][1].get("tools"), list) and len(recorded[0][1]["tools"]) > 0
    # Hop history uses dict arguments matching Qwen4/Gemma-4
    asst_tc = next(m for m in recorded[2][0] if m.get("role") == "assistant" and m.get("tool_calls"))
    assert isinstance(asst_tc["tool_calls"][0]["function"]["arguments"], dict)

    # 3. Lvl 1 (default-mirror uses Lvl 2 pool, never orchestrator's delegate_subtask; 0 tools when overridden)
    l1_seen_params = []

    def fake_l1_infer(msgs, params, stream_callback=None, out_tool_calls=None):
        l1_seen_params.append(dict(params))
        return "[PASS] Verified."

    app._run_blocking_inference = fake_l1_infer
    res_l1 = orch.run_subagent(
        orchestrator_level=6,
        subagent_level=1,
        task_description="Audit output",
        params={"tools": [{"type": "function", "function": {"name": "delegate_subtask"}}], "tool_choice": "auto"},
    )
    assert res_l1["ok"] is True
    assert "tool_choice" not in l1_seen_params[0]
    l1_tool_names = [t.get("function", {}).get("name") for t in l1_seen_params[0].get("tools", [])]
    assert "read_file" in l1_tool_names
    assert "delegate_subtask" not in l1_tool_names

    app.config["subagent_tool_overrides"] = {"1": {"use_default": False, "enabled_tools": []}}
    try:
        res_l1_empty = orch.run_subagent(
            orchestrator_level=6,
            subagent_level=1,
            task_description="Audit output",
            params={"tools": [{"type": "function", "function": {"name": "delegate_subtask"}}], "tool_choice": "auto"},
        )
        assert res_l1_empty["ok"] is True
        assert "tools" not in l1_seen_params[1]
        assert "tool_choice" not in l1_seen_params[1]
    finally:
        app.config.pop("subagent_tool_overrides", None)

    # 4. Subagent tool loop must NOT strip <function=...> / <tool_call> when prose precedes tool call
    xml_step = {"n": 0}

    def fake_xml_sub_infer(msgs, params, stream_callback=None, out_tool_calls=None):
        xml_step["n"] += 1
        if xml_step["n"] == 1:
            return (
                "<think>Plan.</think>Checking System now.\n"
                "<function=list_directory><parameter=path>System</parameter></function>\n"
                "<function=read_file_range><parameter=path>System/notes.py</parameter><parameter=start>1</parameter><parameter=end>5</parameter></function>"
            )
        return "Verified XML batch output."

    app._run_blocking_inference = fake_xml_sub_infer
    with patch.object(tr, "execute", side_effect=["notes.py", "VALUE = 42"]) as mock_xml_exec:
        res_xml = orch.run_subagent(
            orchestrator_level=6,
            subagent_level=5,
            task_description="Check System and read notes.py",
        )
    assert res_xml["ok"] is True
    assert mock_xml_exec.call_count == 2
    assert res_xml["output"] == "Verified XML batch output."

