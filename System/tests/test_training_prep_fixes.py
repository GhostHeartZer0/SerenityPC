"""Unit tests for pre-Dec-30 Training Prep pipeline fixes & live multi-hop trace logger."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TS_DIR = ROOT / "Training Station"
for p in (ROOT, TS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from System.tool_trace import (
    append_live_trace_jsonl,
    build_live_trace_hop,
    build_live_trace_record,
)
from crucible.pipeline_wizards import harvest_qa_pairs
from harvesters.dmn_dream_harvester import DmnDreamHarvester
from trainers.dense_qlora_grpo import build_assistant_only_labels, dump_label_mask_preview


class _MiniGemma4Tok:
    """Minimal word/tag tokenizer for deterministic Gemma-4 loss-mask unit testing."""

    SPECIALS = [
        "<|turn>system\n",
        "<|turn>user\n",
        "<|turn>model\n",
        "<turn|>",
        "<|tool_call>",
        "<tool_call|>",
        "<|tool_response>",
        "<tool_response|>",
    ]

    def __init__(self):
        self.pad_token_id = 0
        self._tok2id = {"<pad>": 0}
        self._id2tok = {0: "<pad>"}
        for s in self.SPECIALS:
            self._intern(s)

    def _intern(self, tok: str) -> int:
        if tok not in self._tok2id:
            tid = len(self._tok2id)
            self._tok2id[tok] = tid
            self._id2tok[tid] = tok
        return self._tok2id[tok]

    def encode(self, text: str, add_special_tokens: bool = False):
        out = []
        i = 0
        while i < len(text):
            matched = False
            for sp in self.SPECIALS:
                if text.startswith(sp, i):
                    out.append(self._intern(sp))
                    i += len(sp)
                    matched = True
                    break
            if matched:
                continue
            j = i
            while j < len(text) and not any(text.startswith(sp, j) for sp in self.SPECIALS) and not text[j].isspace():
                j += 1
            if j == i:
                out.append(self._intern(text[i]))
                i += 1
            else:
                out.append(self._intern(text[i:j]))
                i = j
        return out

    def decode(self, ids, skip_special_tokens: bool = False):
        return "".join(self._id2tok.get(i, "?") for i in ids)


def test_gemma4_span_masking_masks_system_user_and_tool_response_keeps_call_and_turn_close():
    tok = _MiniGemma4Tok()
    rendered = (
        "<|turn>system\nBe terse.<turn|>\n"
        "<|turn>user\nFind artifacts.<turn|>\n"
        "<|turn>model\n"
        "<|tool_call>call:zim_search{q:HuTao}<tool_call|>"
        "<|tool_response>response:zim_search{value:4pc MH}<tool_response|>"
        "Use 4pc MH.<turn|>\n"
    )
    ids = tok.encode(rendered)
    labels = build_assistant_only_labels(ids, tok)

    # Helper to find exact token index of special markers
    def idx_of(marker):
        return ids.index(tok.encode(marker)[0])

    i_model = idx_of("<|turn>model\n")
    i_tc_open = idx_of("<|tool_call>")
    i_tr_open = idx_of("<|tool_response>")
    i_tr_close = idx_of("<tool_response|>")
    i_final_close = len(ids) - 1 - list(reversed(ids)).index(tok.encode("<turn|>")[0])

    assert all(l == -100 for l in labels[: i_model + 1]), "system + user + model header must be -100"
    assert all(labels[i] == ids[i] for i in range(i_tc_open, i_tr_open)), "tool_call must be unmasked"
    assert all(labels[i] == -100 for i in range(i_tr_open, i_tr_close + 1)), "tool_response must be -100"
    assert all(labels[i] == ids[i] for i in range(i_tr_close + 1, i_final_close + 1)), "final answer + <turn|> must be unmasked"

    preview = dump_label_mask_preview(ids, labels, tok)
    assert "TRAIN" in preview and "MASK" in preview


def test_pipeline_wizards_disjoint_train_verify_split_and_dir_expansion(tmp_path):
    src_dir = tmp_path / "src_dir"
    src_dir.mkdir()
    src_jsonl = src_dir / "items.jsonl"
    src_jsonl.write_text(
        "\n".join(json.dumps({"prompt": f"Question {i}?", "response": f"Detailed answer {i}."}) for i in range(10)) + "\n",
        encoding="utf-8",
    )
    hv = harvest_qa_pairs([str(src_dir)], "unitdom", tmp_path / "run_out", max_pairs=10, verify_ratio=0.2)
    train_ids = {json.loads(l)["id"] for l in Path(hv["train_path"]).read_text(encoding="utf-8").splitlines() if l.strip()}
    verify_ids = {json.loads(l)["id"] for l in Path(hv["verify_path"]).read_text(encoding="utf-8").splitlines() if l.strip()}
    assert len(verify_ids) == 2
    assert len(train_ids) == 8
    assert train_ids.isdisjoint(verify_ids), f"Train/verify leakage: {train_ids & verify_ids}"


def test_live_trace_logger_captures_inline_hops_failure_recovery_and_writes_jsonl(tmp_path):
    h0 = build_live_trace_hop(
        0,
        "Checking index.<|tool_call>call:zim_search{q:x}<tool_call|>",
        "Try exact query.",
        [{"call_id": "c1", "call_name": "zim_search", "args": {"q": "x"}, "observation": "Notice: no hits", "ok": False, "cached": False}],
    )
    h1 = build_live_trace_hop(
        1,
        "Broadening query.",
        "Fallback term.",
        [{"call_id": "c2", "call_name": "zim_search", "args": {"q": "y"}, "observation": "Found Y", "ok": True, "cached": False}],
    )
    assert h0["inline_text"] == "Checking index."
    rec = build_live_trace_record(
        "What is Y?",
        "Y is found.",
        [h0, h1],
        system_prompt="System prompt.",
        level=2,
        model_name="gemma-4-12B.gguf",
        final_thought="Done.",
    )
    assert rec["hop_count"] == 2
    assert rec["tool_count"] == 2
    assert rec["inline_turn_count"] == 2
    assert rec["has_failure"] is True
    assert rec["has_failure_recovery"] is True
    roles = [m["role"] for m in rec["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "tool", "assistant"]
    assert rec["messages"][2]["content"] == "Checking index."
    assert rec["messages"][2]["tool_calls"][0]["function"]["arguments"] == {"q": "x"}

    out_path = append_live_trace_jsonl(rec, tmp_path)
    assert out_path and Path(out_path).is_file()
    loaded = json.loads(Path(out_path).read_text(encoding="utf-8").splitlines()[0])
    assert loaded["id"] == rec["id"]
    # Non-dir root (e.g. MagicMock in tests) must return None cleanly
    assert append_live_trace_jsonl(rec, object()) is None


def test_dmn_dream_harvester_resolves_active_user_and_unseals_pqc_if_present(tmp_path):
    dh = DmnDreamHarvester()
    assert Path(dh.vault_db_path).name == "semantic_vault.db"
    # Plaintext fallback on custom DB still works cleanly
    custom_db = tmp_path / "plain_vault.db"
    import sqlite3
    conn = sqlite3.connect(custom_db)
    conn.execute("CREATE TABLE interaction_history (tool_calls_json TEXT, reasoning_trace TEXT, timestamp INTEGER)")
    conn.execute("INSERT INTO interaction_history VALUES (?, ?, ?)", ('[{"tool":"read_file"}]', "step 1", 100))
    conn.commit()
    conn.close()
    dh_plain = DmnDreamHarvester(vault_db_path=str(custom_db))
    recs = dh_plain.harvest_dmn_trace_records(limit=5)
    assert len(recs) == 1
    assert recs[0]["tool_calls_json"] == '[{"tool":"read_file"}]'


def test_subagent_invocation_persists_multihop_live_trace(tmp_path):
    """Subagent multi-hop tool calls + final answer must persist to live_traces/ when enabled."""
    from types import SimpleNamespace
    from System.orchestration_manager import OrchestrationManager

    calls_seen = []

    class _FakeReg:
        def get_definitions(self, *_a, **_kw):
            return [{"type": "function", "function": {"name": "web_search", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}]
        def parse_tool_calls(self, text):
            return []
        def execute(self, name, args):
            calls_seen.append((name, args))
            return "Kiwix Offline Results for 'git stash':\n\n[Kiwix: devdocs_en_git | git-stash]\nSaves dirty working tree."

    turn = {"n": 0}
    def _fake_infer(msgs, params, stream_callback=None, out_tool_calls=None):
        turn["n"] += 1
        if turn["n"] == 1:
            if isinstance(out_tool_calls, list):
                out_tool_calls.append(("web_search", {"query": "git stash"}))
            return "Looking up git stash."
        return "Use `git stash push` to shelve uncommitted changes."

    fake_app = SimpleNamespace(
        script_dir=str(tmp_path),
        model_path="Models/Doctored/gemma-4-E4B.gguf",
        model=None,
        config={"dmn_save_tool_traces": True, "dmn_save_reasoning_traces": True, "max_subagent_access_tier": 4},
        tool_registry=_FakeReg(),
        _run_blocking_inference=_fake_infer,
        process_queue=None,
        stop_process=None,
        soft_halt_event=None,
    )
    om = OrchestrationManager(app_ref=fake_app)
    _, ans = om._invoke_subagent_llm(
        subagent_level=2,
        system_prompt="You are Serenity Lvl 2.",
        user_content="How do I stash changes in git?",
        params={"temperature": 0.2},
        sub_id="sub_test_1",
        emit_dropdown=lambda *a, **kw: None,
        log_diag=lambda *a, **kw: None,
    )
    assert "git stash push" in ans
    assert calls_seen == [("web_search", {"query": "git stash"})]
    trace_files = list((tmp_path / "Training Station" / "staging_datasets" / "live_traces").glob("*.jsonl"))
    assert len(trace_files) == 1
    row = json.loads(trace_files[0].read_text(encoding="utf-8").splitlines()[0])
    assert row["domain"] == "subagent_lvl_2"
    assert row["level"] == 2
    assert row["hop_count"] == 1
    assert row["tool_count"] == 1
    assert row["messages"][-1]["content"] == "Use `git stash push` to shelve uncommitted changes."
