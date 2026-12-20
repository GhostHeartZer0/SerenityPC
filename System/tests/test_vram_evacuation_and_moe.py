import gc
import os
import struct
import sys
import types
import weakref

import pytest

# Ensure project root is on sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import main
from System.kv_manager import KVManager
from System.settings_ui import run_auto_detect


class _DummyCtx:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _DummyChatHandler:
    def __init__(self):
        self.closed = False
        self.clip_ctx = _DummyCtx()

    def close(self):
        self.closed = True


class _DummyDraftModel:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _DummyLlama:
    def __init__(self):
        self.closed = False
        self.draft_model = _DummyDraftModel()
        self.chat_handler = _DummyChatHandler()
        self.scores = [1.0]
        self._scores = [1.0]
        self.tokenizer_ = object()

    def tokenize(self, data: bytes, add_bos: bool = False):
        return [1, 2, 3]

    def close(self):
        self.closed = True


def _write_minimal_gguf(path: str, block_count: int, expert_count: int):
    """Write a minimal valid GGUF header with block_count and expert_count metadata."""
    kv_pairs = [
        ("gemma4.block_count", 4, block_count),
        ("gemma4.expert_count", 4, expert_count),
        ("gemma4.expert_used_count", 4, 8 if expert_count else 0),
    ]
    with open(path, "wb") as f:
        f.write(b"GGUF")
        f.write(struct.pack("<I", 3))  # version 3
        f.write(struct.pack("<Q", 0))  # tensor_count
        f.write(struct.pack("<Q", len(kv_pairs)))
        for k, vtype, val in kv_pairs:
            kb = k.encode("utf-8")
            f.write(struct.pack("<Q", len(kb)))
            f.write(kb)
            f.write(struct.pack("<I", vtype))
            f.write(struct.pack("<I", val))


def test_evacuate_model_vram_and_offload_model_release_refs():
    # 1. Test _evacuate_model_vram
    app = types.SimpleNamespace()
    app.kv_manager = KVManager()
    mdl = _DummyLlama()
    draft = mdl.draft_model
    ch = mdl.chat_handler
    clip = ch.clip_ctx

    app.model = mdl
    app._cached_chat_handler = ch
    app.chat_handler = ch

    # Wire live tokenizer closure (weakref-backed)
    tok_fn = main.ChatbotApp._get_model_tokenize_fn_for(mdl)
    assert tok_fn is not None
    app.kv_manager.set_tokenizer(tok_fn)

    mdl_ref = weakref.ref(mdl)
    del mdl
    del tok_fn

    main.ChatbotApp._evacuate_model_vram(app, reason="test")
    gc.collect()

    assert app.model is None
    assert app._cached_chat_handler is None
    assert app.chat_handler is None
    assert draft.closed is True
    assert ch.closed is True
    assert clip.closed is True
    assert mdl_ref() is None

    # 2. Test offload_model() delegates to _evacuate_model_vram and frees model
    mdl2 = _DummyLlama()
    mdl2_ref = weakref.ref(mdl2)
    app2 = types.SimpleNamespace(
        model=mdl2,
        model_path="test.gguf",
        messages=[],
        current_model_tier="transcendent",
        config={"history_autosave_mode": "Off", "show_cecilia_slider": False},
        kv_manager=KVManager(),
        chat_handler=mdl2.chat_handler,
        _cached_chat_handler=mdl2.chat_handler,
        active_persona_level=6,
        depth_slider=types.SimpleNamespace(cget=lambda k: 6, config=lambda **kw: None, set=lambda v: None),
        clear_chat_ui=lambda: None,
        set_ui_state=lambda **kw: None,
        update_persona_display=lambda lvl: None,
        _reset_multimodal_ui=lambda: None,
        set_avatar_state=lambda s: None,
        _log_and_display=lambda m: None,
    )
    app2.kv_manager.set_tokenizer(main.ChatbotApp._get_model_tokenize_fn_for(mdl2))
    del mdl2
    main.ChatbotApp.offload_model(app2)
    gc.collect()
    assert app2.model is None
    assert mdl2_ref() is None


def test_calculate_dynamic_gpu_layers_moe_vs_dense(tmp_path, monkeypatch):
    monkeypatch.setattr(os.path, "getsize", lambda p: 16 * 1024**3)
    # 16 GiB-scale MoE model (30 blocks -> 31 offloadable layers, 128 experts) on 6GB VRAM budget
    moe_path = str(tmp_path / "gemma-4-26B-A4B-Q4_K_M.gguf")
    _write_minimal_gguf(moe_path, block_count=30, expert_count=128)

    app_moe = types.SimpleNamespace(config={"hao_preset": "Auto"})
    layers_moe = main.ChatbotApp.calculate_dynamic_gpu_layers(
        app_moe, moe_path, ctx_size=8192, targeted_reserve_vram_mb=5400
    )
    assert layers_moe == 31
    assert app_moe._last_moe_plan["is_moe"] is True
    assert app_moe._last_moe_plan["exps_to_cpu"] is True

    # Dense 16 GiB model (30 blocks, 0 experts) on same 6GB VRAM budget with hao_preset="Auto"
    dense_path = str(tmp_path / "gemma-4-16B-dense-Q4_K_M.gguf")
    _write_minimal_gguf(dense_path, block_count=30, expert_count=0)

    app_dense = types.SimpleNamespace(config={"hao_preset": "Auto"})
    layers_dense = main.ChatbotApp.calculate_dynamic_gpu_layers(
        app_dense, dense_path, ctx_size=8192, targeted_reserve_vram_mb=5400
    )
    assert layers_dense < 15
    assert app_dense._last_moe_plan["is_moe"] is False
    assert app_dense._last_moe_plan["exps_to_cpu"] is False


def test_ctypes_tensor_buft_overrides_builder():
    arr, keepalive = main.ChatbotApp._build_tensor_buft_overrides(["exps=CPU"])
    assert arr is not None
    assert len(arr) == 2
    assert arr[0].pattern == b"exps"
    assert arr[0].buft is not None and arr[0].buft != 0
    assert arr[1].pattern is None
    assert arr[1].buft is None
    assert keepalive == [b"exps"]


def test_run_auto_detect_moe_vs_dense_27b(tmp_path):
    sys_dir = str(tmp_path)
    base_paths = {
        "transcendent": "C:/models/gemma-4-26B-A4B-it.gguf",
        "high": "C:/models/Qwen3.8-27B-UD-Q4_K_XL.gguf",
    }

    # 6 GB VRAM + Auto -> MoE=99, Dense 27B=8
    app_6g = types.SimpleNamespace(
        state={"virtual_vram": 6144},
        dirs={"System": sys_dir},
        model_paths=base_paths,
        config={"hao_preset": "Auto"},
        _log_and_display=lambda m: None,
    )
    recs_6g = run_auto_detect(app_6g)
    assert recs_6g["transcendent"] == 99
    assert recs_6g["high"] == 8

    # 8 GB VRAM + Auto -> MoE=99
    app_8g = types.SimpleNamespace(
        state={"virtual_vram": 8192},
        dirs={"System": sys_dir},
        model_paths=base_paths,
        config={"hao_preset": "Auto"},
        _log_and_display=lambda m: None,
    )
    recs_8g = run_auto_detect(app_8g)
    assert recs_8g["transcendent"] == 99

    # 6 GB VRAM + None -> MoE=8
    app_none = types.SimpleNamespace(
        state={"virtual_vram": 6144},
        dirs={"System": sys_dir},
        model_paths=base_paths,
        config={"hao_preset": "None"},
        _log_and_display=lambda m: None,
    )
    recs_none = run_auto_detect(app_none)
    assert recs_none["transcendent"] == 8


def test_resolve_moe_override_config_dense_vs_moe_and_stale_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(main.HardwareProfile, "get_total_ram_gb", staticmethod(lambda: 32.0))
    monkeypatch.setattr(os.path, "getsize", lambda p: 16 * 1024**3)
    monkeypatch.setattr(main.ChatbotApp, "_get_nvml_free_vram_mib", staticmethod(lambda self: 5000.0))

    dense_path = str(tmp_path / "gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf")
    _write_minimal_gguf(dense_path, block_count=42, expert_count=0)

    moe_path = str(tmp_path / "gemma-4-26B-A4B-it-qat-heretic.gguf")
    _write_minimal_gguf(moe_path, block_count=30, expert_count=128)

    # Dense model must NOT receive exps=CPU or use_mmap=False even with hao_preset="exps=CPU"
    # and a stale _last_moe_plan from a previously loaded MoE model.
    for preset in ("exps=CPU", "Auto"):
        app_dense = types.SimpleNamespace(
            config={"hao_preset": preset},
            _last_moe_plan={"model_path": os.path.abspath(moe_path), "is_moe": True, "moe_cache_mib": 1024},
        )
        overrides, use_mmap_val, plan, is_moe = main.ChatbotApp._resolve_moe_override_config(app_dense, dense_path)
        assert overrides == []
        assert use_mmap_val is True
        assert plan == {}
        assert is_moe is False

    # MoE model with "exps=CPU" pins all experts to CPU_REPACK RAM with use_mmap=False
    app_moe_cpu = types.SimpleNamespace(
        config={"hao_preset": "exps=CPU"},
        _last_moe_plan=None,
    )
    overrides, use_mmap_val, plan, is_moe = main.ChatbotApp._resolve_moe_override_config(app_moe_cpu, moe_path)
    assert overrides == ["exps=CPU"]
    assert use_mmap_val is False
    assert is_moe is True

    # MoE model with "Auto" or "CUDA_Host" packs partial GPU expert layers when VRAM fits (>0)
    for preset in ("Auto", "CUDA_Host"):
        app_moe_auto = types.SimpleNamespace(
            config={"hao_preset": preset},
            _last_moe_plan=None,
        )
        overrides, use_mmap_val, plan, is_moe = main.ChatbotApp._resolve_moe_override_config(app_moe_auto, moe_path)
        assert len(overrides) == 1
        assert overrides[0].startswith(r"blk\.(") and overrides[0].endswith(r"|29)\.ffn_.*_exps=CPU")
        assert use_mmap_val is False
        assert is_moe is True

    # MoE model with "None" disables exps=CPU and keeps use_mmap=True
    app_moe_none = types.SimpleNamespace(
        config={"hao_preset": "None"},
        _last_moe_plan={"model_path": os.path.abspath(moe_path), "is_moe": True, "moe_cache_mib": 512},
    )
    overrides, use_mmap_val, plan, is_moe = main.ChatbotApp._resolve_moe_override_config(app_moe_none, moe_path)
    assert overrides == []
    assert use_mmap_val is True
    assert is_moe is True


def test_evacuate_model_vram_clears_last_moe_plan():
    app = types.SimpleNamespace()
    app.kv_manager = KVManager()
    app.model = None
    app._last_moe_plan = {"model_path": "C:/models/moe.gguf", "is_moe": True}
    main.ChatbotApp._evacuate_model_vram(app, reason="test_clear_plan")
    assert app._last_moe_plan is None


def test_create_llama_instance_sets_no_host_with_override_tensors(monkeypatch):
    from llama_cpp import _internals as lcpp_internals
    import llama_cpp as lcpp_mod

    seen = {}

    class _FakeParams:
        def __init__(self):
            self.tensor_buft_overrides = None
            self.no_host = False

    def _fake_lm_init(self_lm, *args, **kwargs):
        p = kwargs.get("params")
        seen["tensor_buft_overrides"] = getattr(p, "tensor_buft_overrides", None)
        seen["no_host"] = getattr(p, "no_host", None)

    class _FakeLlama:
        def __init__(self, **kwargs):
            p = _FakeParams()
            lcpp_internals.LlamaModel.__init__(object.__new__(lcpp_internals.LlamaModel), params=p)

    monkeypatch.setattr(lcpp_internals, "LlamaModel", type("LlamaModel", (), {"__init__": _fake_lm_init}))
    monkeypatch.setattr(lcpp_mod, "Llama", _FakeLlama)
    monkeypatch.setattr(main, "llama_cpp", lcpp_mod)
    monkeypatch.setattr(main, "Llama", _FakeLlama)

    # With override_tensors=["exps=CPU"] -> tensor_buft_overrides set and no_host=True (CPU_REPACK, no Shared VRAM)
    main.ChatbotApp._create_llama_instance(model_path="moe.gguf", override_tensors=["exps=CPU"])
    assert seen["tensor_buft_overrides"] is not None
    assert seen["no_host"] is True

    # With use_cuda_host=True -> opt-in CUDA_Host fast prefill keeps no_host=False
    seen.clear()
    main.ChatbotApp._create_llama_instance(model_path="moe.gguf", override_tensors=["exps=CPU"], use_cuda_host=True)
    assert seen["tensor_buft_overrides"] is not None
    assert seen["no_host"] is False

    # Without override_tensors -> no_host remains False
    seen.clear()
    main.ChatbotApp._create_llama_instance(model_path="dense.gguf", override_tensors=[])
    assert seen["tensor_buft_overrides"] is None
    assert seen["no_host"] is False


def test_build_partial_moe_exps_override_and_swa_kv_estimate(tmp_path):
    assert main.ChatbotApp._build_partial_moe_exps_override(30, 0) == ["exps=CPU"]
    assert main.ChatbotApp._build_partial_moe_exps_override(30, 30) == []
    pat = main.ChatbotApp._build_partial_moe_exps_override(30, 4)
    assert len(pat) == 1
    assert pat[0].startswith(r"blk\.(4|5|")
    assert pat[0].endswith(r"|29)\.ffn_.*_exps=CPU")

    # Hybrid SWA KV estimate at 262k should be ~2880 MiB (not 4800+ MiB)
    swa_262k = main.ChatbotApp._estimate_kv_cache_vram_mb(262144, sliding_window=1024)
    assert 2500.0 <= swa_262k <= 3100.0
    full_262k = main.ChatbotApp._estimate_kv_cache_vram_mb(262144, sliding_window=0)
    assert full_262k > 4500.0

    # Quantized K=q8_0, V=q5_1 at 81920 SWA ubatch=512 matches llama.cpp ~861 MiB
    swa_80k_q8q5 = main.ChatbotApp._estimate_kv_cache_vram_mb(
        81920, sliding_window=1024, k_fmt="q8_0", v_fmt="q5_1", n_ubatch=512
    )
    assert 830.0 <= swa_80k_q8q5 <= 900.0

    # 6GB RTX 3050 (5645 MiB free) fits 5/30 expert layers for 26B Q4_0 with >=550 MiB floor; respects layer_offset
    gpu_k, _ = main.ChatbotApp._compute_moe_gpu_exp_layers(
        vram_budget_mb=5645.0,
        spine_mb=1504.1,
        kv_mb=swa_80k_q8q5,
        per_layer_exp_mb=408.38,
        total_blocks=30,
        n_ubatch=512,
        vram_floor_mb=550.0,
    )
    assert gpu_k == 5
    gpu_k_drop, _ = main.ChatbotApp._compute_moe_gpu_exp_layers(
        vram_budget_mb=5645.0,
        spine_mb=1504.1,
        kv_mb=swa_80k_q8q5,
        per_layer_exp_mb=408.38,
        total_blocks=30,
        n_ubatch=512,
        vram_floor_mb=550.0,
        layer_offset=-1,
    )
    assert gpu_k_drop == 4

    # Matching _last_moe_plan with gpu_exp_layers=5 emits partial regex
    moe_path = str(tmp_path / "gemma-4-26B-A4B.gguf")
    _write_minimal_gguf(moe_path, block_count=30, expert_count=128)
    app = types.SimpleNamespace(
        config={"hao_preset": "Auto"},
        _last_moe_plan={
            "model_path": os.path.abspath(moe_path),
            "is_moe": True,
            "total_blocks": 30,
            "gpu_exp_layers": 5,
            "sliding_window": 1024,
        },
    )
    overrides, use_mmap_val, plan, is_moe = main.ChatbotApp._resolve_moe_override_config(app, moe_path, n_ctx=81920)
    assert is_moe is True
    assert use_mmap_val is False
    assert overrides == main.ChatbotApp._build_partial_moe_exps_override(30, 5)


def test_gemma4_swa_array_head_count_kv_and_moe_cache_bridge(monkeypatch):
    # Gemma 4 26B A4B has array head_count_kv (attn_layer_count=30, max=8) AND sliding_window=1024.
    # SWA branch must win over non-SWA sparse-attention branch so KV estimate matches real ~534 MiB (not 10,800 MiB).
    kv_g4 = main.ChatbotApp._estimate_kv_cache_vram_mb(
        81920,
        sliding_window=1024,
        k_fmt="q4_0",
        v_fmt="q4_0",
        n_ubatch=512,
        swa_full=False,
        arch="gemma4",
        block_count=30,
        head_count_kv=8,
        key_length=512,
        value_length=512,
        attn_layer_count=30,
    )
    assert 500.0 <= kv_g4 <= 570.0

    # _create_llama_instance bridges moe_cache_mib -> cparams.moe_cache_size (bytes) + moe_cache_cpu_share
    from llama_cpp import _internals as lcpp_internals
    import llama_cpp as lcpp_mod

    seen = {}

    class _FakeCtxParams:
        def __init__(self):
            self.moe_cache_size = 0
            self.moe_cache_cpu_share = 0.0

    def _fake_lc_init(self_lc, *args, **kwargs):
        p = kwargs.get("params")
        seen["moe_cache_size"] = getattr(p, "moe_cache_size", 0)
        seen["moe_cache_cpu_share"] = getattr(p, "moe_cache_cpu_share", 0.0)

    class _FakeLlama:
        def __init__(self, **kwargs):
            p = _FakeCtxParams()
            lcpp_internals.LlamaContext.__init__(object.__new__(lcpp_internals.LlamaContext), params=p)

    monkeypatch.setattr(lcpp_internals, "LlamaContext", type("LlamaContext", (), {"__init__": _fake_lc_init}))
    monkeypatch.setattr(lcpp_mod, "Llama", _FakeLlama)
    monkeypatch.setattr(main, "llama_cpp", lcpp_mod)
    monkeypatch.setattr(main, "Llama", _FakeLlama)

    main.ChatbotApp._create_llama_instance(model_path="moe.gguf", moe_cache_mib=742, moe_cache_cpu_share=0.90)
    assert seen["moe_cache_size"] == 742 * 1024 * 1024
    assert abs(seen["moe_cache_cpu_share"] - 0.90) < 1e-6
