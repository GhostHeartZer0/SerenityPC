import os
import queue
import struct
import sys
import types

import pytest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import main
from System.mtp_combo_scanner import scan_model_directories
from System.orchestration_manager import _SubagentThoughtDemux
from System.serenity_utils import patch_gguf_architecture
from System.thought_isolation import ThoughtIsolation
from System.vision_handler import VisionHandler


QWEN4_LIVE_PATH = r"C:\Users\ccrg6\Desktop\Serenities\Environment M\Models\Qwen4\Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"


def _write_qwen4_synthetic_gguf(path: str):
    """Write a minimal valid GGUF v3 header mimicking qwen4exp metadata + tensors."""
    kv_pairs = [
        ("general.architecture", 8, "qwen4exp"),
        ("tokenizer.ggml.pre", 8, "qwen4"),
        ("qwen4exp.block_count", 4, 41),
        ("qwen4exp.expert_count", 4, 256),
        ("qwen4exp.expert_used_count", 4, 8),
        ("qwen4exp.nextn_predict_layers", 4, 1),
        ("qwen4exp.full_attention_interval", 4, 4),
        ("qwen4exp.attention.head_count_kv", 4, 2),
        ("qwen4exp.attention.key_length", 4, 256),
        ("qwen4exp.attention.value_length", 4, 256),
        ("qwen4exp.ple.layers", 9, (4, [1])),
    ]
    tensors = [
        ("token_embd.weight", (2048, 248320), 14, 0),
        ("per_layer_token_embd.weight", (128, 1000), 20, 333 * 1024 * 1024),
        ("blk.0.attn_q.weight", (2048, 8192), 8, 400 * 1024 * 1024),
        ("blk.0.ffn_gate_exps.weight", (2048, 512, 256), 23, 450 * 1024 * 1024),
        ("blk.40.nextn.enorm.weight", (2048,), 0, 866 * 1024 * 1024),
    ]
    with open(path, "wb") as f:
        f.write(b"GGUF")
        f.write(struct.pack("<I", 3))
        f.write(struct.pack("<Q", len(tensors)))
        f.write(struct.pack("<Q", len(kv_pairs)))
        for k, vt, val in kv_pairs:
            kb = k.encode("utf-8")
            f.write(struct.pack("<Q", len(kb)))
            f.write(kb)
            f.write(struct.pack("<I", vt))
            if vt == 4:
                f.write(struct.pack("<I", val))
            elif vt == 8:
                vb = val.encode("utf-8")
                f.write(struct.pack("<Q", len(vb)))
                f.write(vb)
            elif vt == 9:
                et, items = val
                f.write(struct.pack("<IQ", et, len(items)))
                for it in items:
                    f.write(struct.pack("<I", it))
        for name, dims, tt, off in tensors:
            nb = name.encode("utf-8")
            f.write(struct.pack("<Q", len(nb)))
            f.write(nb)
            f.write(struct.pack("<I", len(dims)))
            for d in dims:
                f.write(struct.pack("<Q", d))
            f.write(struct.pack("<IQ", tt, off))


def test_read_gguf_header_meta_qwen4_synthetic_and_live(tmp_path):
    syn = str(tmp_path / "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf")
    _write_qwen4_synthetic_gguf(syn)
    meta = main.ChatbotApp._read_gguf_header_meta(syn)
    assert meta["header_parsed"] is True
    assert meta["architecture"] == "qwen4exp"
    assert meta["tokenizer_pre"] == "qwen4"
    assert meta["has_lazy_ple"] is True
    assert meta["block_count"] == 41
    assert meta["expert_count"] == 256
    assert meta["nextn_predict_layers"] == 1
    assert meta["full_attention_interval"] == 4
    assert meta["head_count_kv"] == 2
    assert meta["key_length"] == 256
    assert meta["value_length"] == 256
    # token_embd, per_layer_token_embd, and blk.40.nextn excluded from non_exp_mb
    assert 40.0 <= meta["non_exp_mb"] <= 60.0

    if os.path.exists(QWEN4_LIVE_PATH):
        live_meta = main.ChatbotApp._read_gguf_header_meta(QWEN4_LIVE_PATH)
        assert live_meta["architecture"] == "qwen4exp"
        assert live_meta["has_lazy_ple"] is True
        assert live_meta["block_count"] == 41
        assert live_meta["expert_count"] == 256
        assert 1800.0 <= live_meta["non_exp_mb"] <= 2600.0


def test_hybrid_kv_cache_estimate_qwen4():
    kv_q8q4 = main.ChatbotApp._estimate_kv_cache_vram_mb(
        32768,
        k_fmt="q8_0",
        v_fmt="q4_0",
        arch="qwen4exp",
        block_count=40,
        full_attn_interval=4,
        head_count_kv=2,
        key_length=256,
        value_length=256,
    )
    kv_q8q8 = main.ChatbotApp._estimate_kv_cache_vram_mb(
        32768,
        k_fmt="q8_0",
        v_fmt="q8_0",
        arch="qwen4exp",
        block_count=40,
        full_attn_interval=4,
        head_count_kv=2,
        key_length=256,
        value_length=256,
    )
    assert 350.0 <= kv_q8q4 <= 500.0
    assert 420.0 <= kv_q8q8 <= 580.0
    assert kv_q8q8 > kv_q8q4


def test_resolve_moe_override_keeps_mmap_for_qwen4_ple(tmp_path, monkeypatch):
    monkeypatch.setattr(main.HardwareProfile, "get_total_ram_gb", staticmethod(lambda: 32.0))
    monkeypatch.setattr(main.ChatbotApp, "_get_nvml_free_vram_mib", staticmethod(lambda self: 5200.0))

    q4 = str(tmp_path / "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf")
    _write_qwen4_synthetic_gguf(q4)
    app = types.SimpleNamespace(config={"hao_preset": "Auto"}, _last_moe_plan=None)
    overrides, use_mmap_val, _plan, is_moe = main.ChatbotApp._resolve_moe_override_config(app, q4, n_ctx=32768)
    assert is_moe is True
    assert use_mmap_val is True
    assert overrides


def test_create_llama_instance_bridges_n_rs_seq(monkeypatch):
    from llama_cpp import _internals as lcpp_internals
    import llama_cpp as lcpp_mod

    seen = {}

    class _FakeCParams:
        def __init__(self):
            self.n_rs_seq = 0

    def _fake_lc_init(self_lc, *args, **kwargs):
        p = kwargs.get("params")
        seen["n_rs_seq"] = getattr(p, "n_rs_seq", None)

    class _FakeLlama:
        def __init__(self, **kwargs):
            cp = _FakeCParams()
            lcpp_internals.LlamaContext.__init__(object.__new__(lcpp_internals.LlamaContext), params=cp)

    monkeypatch.setattr(lcpp_internals, "LlamaContext", type("LlamaContext", (), {"__init__": _fake_lc_init}))
    monkeypatch.setattr(lcpp_mod, "Llama", _FakeLlama)
    monkeypatch.setattr(main, "llama_cpp", lcpp_mod)
    monkeypatch.setattr(main, "Llama", _FakeLlama)

    main.ChatbotApp._create_llama_instance(model_path="qwen4.gguf", n_rs_seq=2)
    assert seen["n_rs_seq"] == 2


def test_build_chat_template_kwargs_qwen4_and_jinja():
    app = types.SimpleNamespace(
        model=types.SimpleNamespace(metadata={"general.architecture": "qwen4exp"}),
        model_path="Qwen4-35B-A3B.gguf",
    )
    app._is_qwen4_model = main.ChatbotApp._is_qwen4_model
    kw_med = main.ChatbotApp._build_chat_template_kwargs(app, True, "medium")
    kw_off = main.ChatbotApp._build_chat_template_kwargs(app, False, "low")
    assert kw_med == {"enable_thinking": True, "reasoning_effort": "high"}
    assert kw_off == {"enable_thinking": False, "reasoning_effort": "off"}

    if os.path.exists(QWEN4_LIVE_PATH):
        from llama_cpp import llama_chat_format as lcf
        tmpl = None
        with open(QWEN4_LIVE_PATH, "rb") as f:
            _, _, _, n_kv = struct.unpack("<4sIQQ", f.read(24))
            for _ in range(n_kv):
                k = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
                vt = struct.unpack("<I", f.read(4))[0]
                if vt in (0, 1, 7): f.seek(1, 1)
                elif vt in (2, 3): f.seek(2, 1)
                elif vt in (4, 5, 6): f.seek(4, 1)
                elif vt in (10, 11, 12): f.seek(8, 1)
                elif vt == 8:
                    v = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
                    if k == "tokenizer.chat_template":
                        tmpl = v
                elif vt == 9:
                    et, cnt = struct.unpack("<IQ", f.read(12))
                    if et in (0, 1, 7): f.seek(cnt, 1)
                    elif et in (2, 3): f.seek(cnt * 2, 1)
                    elif et in (4, 5, 6): f.seek(cnt * 4, 1)
                    elif et in (10, 11, 12): f.seek(cnt * 8, 1)
                    elif et == 8:
                        for _ in range(cnt):
                            f.seek(struct.unpack("<Q", f.read(8))[0], 1)
        fmt = lcf.Jinja2ChatFormatter(template=tmpl, eos_token="<|im_end|>", bos_token="")
        r_on = fmt(messages=[{"role": "user", "content": "Hi"}], **kw_med)
        r_off = fmt(messages=[{"role": "user", "content": "Hi"}], **kw_off)
        assert r_on.prompt.endswith("<|im_start|>assistant\n<think>")
        assert r_off.prompt.endswith("<|im_start|>assistant\n<think></think>")


def test_enable_control_token_detokenize_qwen4():
    calls = []

    class _FakeModel:
        metadata = {"general.architecture": "qwen4exp"}

        def detokenize(self, tokens, prev_tokens=None, special=False):
            calls.append((tokens, prev_tokens, special))
            return b"</think>"

    m = _FakeModel()
    main._enable_control_token_detokenize(m)
    out = m.detokenize([248069], prev_tokens=[1])
    assert out == b"</think>"
    assert calls[-1][2] is True


def test_qwen4_preopened_thought_isolation_zero_leak():
    # 1. _ChatStreamDemux with start_in_thought=True
    q = queue.Queue()
    demux = main._ChatStreamDemux(q, start_in_thought=True)
    for tok in ["Secret ", "internal reasoning.", "</think>", "Visible ", "answer!"]:
        demux.feed(tok)
    demux.finish()
    thoughts, visible = [], []
    while not q.empty():
        ev = q.get()
        if ev["status"] == "thought_log_update":
            thoughts.append(ev["content"])
        elif ev["status"] == "streaming":
            visible.append(ev["content"])
    assert "Secret" in "".join(thoughts)
    assert "Secret" not in "".join(visible)
    assert "".join(visible) == "Visible answer!"

    # 2. _SubagentThoughtDemux with start_in_thought=True
    sub_chunks = []
    sdemux = _SubagentThoughtDemux(sub_chunks.append, start_in_thought=True)
    sdemux.feed("Hidden chain of thought</think>Clean subagent result.")
    sdemux.finish()
    joined_sub = "".join(sub_chunks)
    assert "Hidden chain" not in joined_sub
    assert "Clean subagent result." in joined_sub

    # 3. ThoughtIsolation.isolate_stages (closed and unclosed pre-opened)
    iso = ThoughtIsolation()
    t1, _, r1 = iso.isolate_stages("", "Private thought</think>Public answer")
    assert "Private thought" in t1
    assert r1 == "Public answer"

    # 4. VisionHandler.split_thoughts_and_answer
    t2, r2 = VisionHandler.split_thoughts_and_answer("Private thought</think>Public answer")
    assert "Private thought" in t2
    assert r2 == "Public answer"


def test_scan_model_directories_skips_secondary_splits(tmp_path):
    p1 = tmp_path / "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"
    p2 = tmp_path / "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf"
    _write_qwen4_synthetic_gguf(str(p1))
    p2.write_bytes(b"GGUF")
    found = scan_model_directories([str(tmp_path)])
    names = [m["filename"] for m in found]
    assert "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf" in names
    assert "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf" not in names


def test_patch_gguf_architecture_preserves_qwen4exp(tmp_path):
    q4 = str(tmp_path / "qwen4.gguf")
    _write_qwen4_synthetic_gguf(q4)
    assert patch_gguf_architecture(q4) is False
    meta = main.ChatbotApp._read_gguf_header_meta(q4)
    assert meta["architecture"] == "qwen4exp"


def _write_kv_gguf(path: str, kvs):
    with open(path, "wb") as f:
        f.write(b"GGUF")
        f.write(struct.pack("<IQQ", 3, 0, len(kvs)))
        for k, vtype, val in kvs:
            kb = k.encode("utf-8")
            f.write(struct.pack("<Q", len(kb)) + kb + struct.pack("<I", vtype))
            if vtype == 8:
                vb = val.encode("utf-8")
                f.write(struct.pack("<Q", len(vb)) + vb)
            elif vtype == 4:
                f.write(struct.pack("<I", val))
            elif vtype == 9:
                it, items = val
                f.write(struct.pack("<IQ", it, len(items)))
                for x in items:
                    f.write(struct.pack("<I", x))


def test_patch_gguf_architecture_restores_corrupted_qwen4(tmp_path):
    from gguf import GGUFReader

    q4 = str(tmp_path / "corrupt_qwen4.gguf")
    _write_kv_gguf(
        q4,
        [
            ("general.architecture", 8, "llama\x00\x00\x00"),
            ("tokenizer.ggml.pre", 8, "qwen4"),
            ("llama.block_count\x00\x00\x00", 4, 41),
            ("llama.rope.dimension_count\x00\x00\x00", 4, 64),
            ("llama.ple.layers\x00\x00\x00", 9, (4, [1])),
        ],
    )
    assert patch_gguf_architecture(q4) is True
    r = GGUFReader(q4, "r")
    assert all("\x00" not in k for k in r.fields)
    arch_f = r.fields["general.architecture"]
    assert bytes(arch_f.parts[arch_f.data[0]]).decode("utf-8") == "qwen4exp"
    assert "qwen4exp.block_count" in r.fields
    assert "qwen4exp.rope.dimension_count" in r.fields
    assert patch_gguf_architecture(q4) is False


def test_patch_gguf_architecture_never_corrupts_unknown_arch(tmp_path):
    p = str(tmp_path / "future_model.gguf")
    _write_kv_gguf(
        p,
        [
            ("general.architecture", 8, "future_arch_v9"),
            ("future_arch_v9.block_count", 4, 32),
        ],
    )
    with open(p, "rb") as f:
        before = f.read()
    assert patch_gguf_architecture(p) is False
    with open(p, "rb") as f:
        assert f.read() == before
