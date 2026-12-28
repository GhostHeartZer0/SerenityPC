import queue
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
TS_DIR = ROOT / "Training Station"
for p in (str(ROOT), str(TS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import main as app_main
from System.tool_registry import GemmaToolRegistry
from crucible.dmn_training_loop import DMN_EXCLUDED_LEVELS, DmnClosedLoopRunner


def _make_fake_app(tmp_path):
    model_file = tmp_path / "fake_orch.gguf"
    model_file.write_bytes(b"GGUF")
    events = []

    class _FakeModel:
        def __init__(self, tag):
            self.tag = tag

        def close(self):
            events.append(("close", self.tag))

    class _FakeKv:
        def set_tokenizer(self, fn):
            events.append(("set_tokenizer", fn is not None))

    app = SimpleNamespace(
        model=_FakeModel("initial"),
        model_path=str(model_file),
        active_persona_level=6,
        loaded_persona_level=6,
        current_model_tier="transcendent",
        kv_manager=_FakeKv(),
        process_queue=queue.Queue(),
        _inference_lock=threading.RLock(),
        _last_moe_plan=None,
        _cached_chat_handler=None,
        chat_handler=None,
        config={"max_subagent_access_tier": 5, "offline_mode": True},
        script_dir=str(tmp_path),
    )

    def _load_worker(level, tier, is_subagent_swap=False):
        events.append(("load", level, tier, is_subagent_swap))
        return _FakeModel("reloaded")

    app._load_model_worker = _load_worker
    app._refresh_prompt_profiles = lambda: events.append(("refresh_profiles",))
    return app, events


def test_run_with_otl_offload_evacuates_and_restores(tmp_path, monkeypatch):
    app, events = _make_fake_app(tmp_path)
    monkeypatch.setattr(app_main.ChatbotApp, "_get_nvml_free_vram_mib", staticmethod(lambda _s: 5500.0))
    monkeypatch.setattr(app_main.ChatbotApp, "_get_process_rss_mib", staticmethod(lambda: 1000.0))
    monkeypatch.setattr(app_main.ChatbotApp, "_flush_cuda_gc", staticmethod(lambda: events.append(("gc",))))

    seen_model_inside = []

    def _job():
        seen_model_inside.append(app.model)
        return "wringer_ok"

    out = app_main.ChatbotApp.run_with_otl_offload(app, _job, reason="wringer pass")
    assert out == "wringer_ok"
    assert seen_model_inside == [None]
    assert app.model is not None and app.model.tag == "reloaded"
    assert app.active_persona_level == 6
    assert app.current_model_tier == "transcendent"
    assert ("close", "initial") in events
    assert ("load", 6, "transcendent", True) in events
    assert ("refresh_profiles",) in events


def test_run_with_otl_offload_restores_on_exception(tmp_path, monkeypatch):
    app, events = _make_fake_app(tmp_path)
    monkeypatch.setattr(app_main.ChatbotApp, "_get_nvml_free_vram_mib", staticmethod(lambda _s: 5500.0))
    monkeypatch.setattr(app_main.ChatbotApp, "_get_process_rss_mib", staticmethod(lambda: 1000.0))
    monkeypatch.setattr(app_main.ChatbotApp, "_flush_cuda_gc", staticmethod(lambda: None))

    def _boom():
        assert app.model is None
        raise RuntimeError("training failed")

    with pytest.raises(RuntimeError, match="training failed"):
        app_main.ChatbotApp.run_with_otl_offload(app, _boom, reason="unsloth train")

    assert app.model is not None and app.model.tag == "reloaded"
    assert ("load", 6, "transcendent", True) in events


def test_run_terminal_command_otl_flag_and_timeout(tmp_path):
    calls = []
    otl_calls = []

    fake_app = SimpleNamespace(
        config={
            "max_subagent_access_tier": 5,
            "offline_mode": True,
            "expanded_file_access": True,
            "tool_command_denylist": [],
        },
        script_dir=str(tmp_path),
    )

    def _drawer(cmd, cwd=None, timeout=30):
        calls.append((cmd, cwd, timeout))
        return f"ran:{cmd}:t={timeout}"

    def _otl(fn, reason=""):
        otl_calls.append(reason)
        return fn()

    fake_app.run_terminal_drawer_command = _drawer
    fake_app.run_with_otl_offload = _otl

    reg = GemmaToolRegistry(fake_app)

    # Default: no OTL, 30s timeout
    r1 = reg.execute("run_terminal_command", {"command": "Write-Output hi"})
    assert "t=30" in r1
    assert len(otl_calls) == 0

    # OTL enabled: invokes run_with_otl_offload and defaults timeout to 3600s
    r2 = reg.execute("run_terminal_command", {"command": "python run_wringer.py", "otl_offload": True})
    assert "t=3600" in r2
    assert len(otl_calls) == 1

    # Explicit timeout clamped to 14400 max
    r3 = reg.execute("run_terminal_command", {"command": "python train.py", "otl_offload": True, "timeout_sec": 99999})
    assert "t=14400" in r3
    assert len(otl_calls) == 2


def test_run_terminal_command_denylist_blocks_before_otl(tmp_path):
    otl_calls = []
    fake_app = SimpleNamespace(
        config={
            "max_subagent_access_tier": 2,
            "offline_mode": True,
            "tool_command_denylist": ["python"],
        },
        script_dir=str(tmp_path),
        run_with_otl_offload=lambda fn, reason="": otl_calls.append(reason) or fn(),
    )
    reg = GemmaToolRegistry(fake_app)
    res = reg.execute("run_terminal_command", {"command": "python train.py", "otl_offload": True})
    assert "[DENYLIST]" in res
    assert otl_calls == []


def test_dmn_closed_loop_otl_evacuate_and_restore(tmp_path):
    assert 7 in DMN_EXCLUDED_LEVELS
    events = []
    state_file = tmp_path / "dmn_state.json"
    cfg_file = TS_DIR / "station_config.json"
    src_jsonl = tmp_path / "study.jsonl"
    src_jsonl.write_text('{"prompt": "2+2?", "response": "4"}\n', encoding="utf-8")

    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(src_jsonl)],
        evacuate_vram_cb=lambda: events.append("evacuate"),
        restore_vram_cb=lambda: events.append("restore"),
        dry_run=True,
    )
    assert runner.run_one_step(7, run_root=tmp_path)["status"] == "skipped_dmn_excluded"
    runner.run_one_step(2, run_root=tmp_path)  # STUDY
    runner.run_one_step(2, run_root=tmp_path)  # TEST_JUDGE
    r_lora = runner.run_one_step(2, run_root=tmp_path)  # LORA_STEP
    assert r_lora["stage"] == "LORA_STEP"
    assert events == ["evacuate", "restore"]
