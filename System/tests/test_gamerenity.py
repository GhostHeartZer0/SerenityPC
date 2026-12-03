import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from System.gamerenity_router import (
    SYSTEM_HARDWARE_PROFILES,
    build_layer2_prompt,
    detect_running_game,
    parse_distilled_instruction,
    resolve_active_game_model,
    resolve_game_model,
    run_cascade_query,
)

CORE_PATH = ROOT / "Training Station" / "cartridges" / "game_assistants" / "gamerenity_core.py"
_spec = importlib.util.spec_from_file_location("gamerenity_core", str(CORE_PATH))
_core_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_core_mod)
GamerenityGuideManager = _core_mod.GamerenityGuideManager
GamerenityIndicator = _core_mod.GamerenityIndicator


def test_detect_running_game_window_and_process():
    assert detect_running_game(window_title="Genshin Impact", process_names=[]) == "genshin"
    assert detect_running_game(window_title="No Man's Sky", process_names=[]) == "nms"
    assert detect_running_game(window_title="Tom Clancy's The Division 2", process_names=[]) == "div2"
    assert detect_running_game(window_title="Visual Studio Code", process_names=["yuanshen.exe"]) == "genshin"
    assert detect_running_game(window_title="Desktop", process_names=["NMS.exe"]) == "nms"
    assert detect_running_game(window_title="Desktop", process_names=["TheDivision2.exe"]) == "div2"
    assert detect_running_game(window_title="Notepad", process_names=["notepad.exe"]) is None


def test_resolve_game_model_override_and_fallback(tmp_path):
    forge = tmp_path / "GGUForge"
    c1 = forge / "dr_zero_genshin_test_20261115" / "cycle_1"
    c1.mkdir(parents=True)
    f16 = c1 / "model_f16.gguf"
    q6 = c1 / "model.Q6_K.gguf"
    f16.write_bytes(b"f16")
    q6.write_bytes(b"q6k")

    override = tmp_path / "override.gguf"
    override.write_bytes(b"ovr")
    cfg = tmp_path / "station_config.json"
    cfg.write_text(json.dumps({"models": {"gamerenity_active_models": {"nms": str(override)}}}), encoding="utf-8")

    # Override wins for nms; genshin falls back to GGUForge ignoring _f16.gguf
    assert resolve_game_model("nms", cfg_path=str(cfg), gguforge_root=str(forge)) == str(override)
    assert resolve_game_model("genshin", cfg_path=str(cfg), gguforge_root=str(forge)) == str(q6)
    assert resolve_game_model("unknown_game", cfg_path=str(cfg), gguforge_root=str(forge)) is None


def test_resolve_live_station_config_models():
    cfg = ROOT / "Training Station" / "station_config.json"
    forge = ROOT / "Training Station" / "GGUForge"
    for game in ("genshin", "nms", "div2"):
        resolved = resolve_game_model(game, cfg_path=str(cfg), gguforge_root=str(forge))
        assert resolved is not None, f"Expected resolved GGUF for {game}"
        assert Path(resolved).exists(), f"Missing resolved GGUF: {resolved}"
        assert "270m" not in Path(resolved).name, f"Rejected 270m model selected: {resolved}"


def test_gamerenity_guide_manager_and_indicator(tmp_path):
    mgr = GamerenityGuideManager(guides_dir=str(tmp_path))
    gdir = tmp_path / "div2"
    gdir.mkdir()
    (gdir / "compiled_guides.json").write_text(
        json.dumps({"combat": [{"title": "Cover", "text": "Use cover."}], "builds_loadouts": []}),
        encoding="utf-8",
    )
    assert mgr.list_games() == ["div2"]
    bd = mgr.get_game_breakdown("div2")
    assert bd["total_entries"] == 1
    assert bd["categories"]["combat"] == 1
    assert mgr.get_category_snippets("div2", "combat")[0]["title"] == "Cover"

    ind = GamerenityIndicator()
    ind.set_capturing(True)
    assert ind.is_capturing is True
    assert ind.state == "recording"
    ind.set_state("armed")
    assert ind.is_capturing is False
    assert ind.state == "armed"
    ind.set_state("error")
    assert ind.is_capturing is False
    assert ind.state == "error"
    ind.set_capturing(False)
    assert ind.is_capturing is False
    assert ind.state == "idle"


def test_main_game_command_and_autoroute_present():
    main_src = (ROOT / "main.py").read_text(encoding="utf-8", errors="replace")
    assert 'raw_msg.lower().startswith("/game")' in main_src
    assert 'self.config.get("gamerenity_auto_route", False)' in main_src
    assert 'target_tier="gamerenity"' in main_src


def test_hardware_profiles_and_distill_parsers():
    assert set(SYSTEM_HARDWARE_PROFILES.keys()) == {"sys1_6gb_32gb", "sys2_4gb_8gb"}
    assert SYSTEM_HARDWARE_PROFILES["sys1_6gb_32gb"]["games"] == ["genshin", "nms", "div2"]
    assert SYSTEM_HARDWARE_PROFILES["sys2_4gb_8gb"]["games"] == ["genshin", "nms"]

    pkt = parse_distilled_instruction("GAME: fire\nLANE: combat\nFTS: NONE\nCMD: Explain Vaporize gauge theory")
    assert pkt["game"] == "genshin"
    assert pkt["lane"] == "combat"
    assert pkt["fts"] == "NONE"
    assert pkt["cmd"] == "Explain Vaporize gauge theory"

    prompt = build_layer2_prompt(pkt, fts_hits=[{"response": "Pyro on Hydro = 1.5x"}])
    assert prompt.startswith("Verified FTS5:")
    assert "[genshin] Explain Vaporize gauge theory" in prompt


def test_run_cascade_query_with_fts5_and_thought_strip(tmp_path):
    import sqlite3

    db_p = tmp_path / "fts.db"
    con = sqlite3.connect(str(db_p))
    con.execute("CREATE VIRTUAL TABLE qa_fts USING fts5(id UNINDEXED, domain, prompt, response)")
    con.execute(
        "INSERT INTO qa_fts(id, domain, prompt, response) VALUES (?, ?, ?, ?)",
        ("1", "nms", "Star color hyperdrive", "Indium Drive unlocks Yellow, Red, Green, and Blue stars."),
    )
    con.commit()
    con.close()

    class _MockLlm:
        def __init__(self, reply: str):
            self.reply = reply
            self.seen = []

        def create_chat_completion(self, messages, **kw):
            self.seen.append(messages[0]["content"])
            return {"choices": [{"message": {"content": self.reply}}], "usage": {"completion_tokens": 12}}

    l1 = _MockLlm("GAME: nms\nLANE: fts5\nFTS: Indium Drive\nCMD: Which hyperdrive unlocks all star colors")
    l2 = _MockLlm("<|channel>thought\nChecking Indium.<channel|>Install Indium Drive.")
    res = run_cascade_query(
        "yo sorry mic scuffed uh which hyperdrive unlocks all stars in nms lol",
        l1,
        l2,
        fts_db=str(db_p),
    )
    assert res["distilled"]["game"] == "nms"
    assert len(res["fts_hits"]) == 1
    assert "Verified FTS5:" in res["layer2_prompt"]
    assert res["response"] == "Install Indium Drive."
    assert res["compression_ratio"] > 1.0


def test_capture_engine_truthful_green_light_and_toggles(tmp_path, monkeypatch):
    import time as _time
    from PIL import Image
    import cartridges.game_assistants.gamerenity_recorder as gr

    # Disable OS audio/video/OCR subprocesses in unit test
    class _NoopSub:
        def __init__(self, *a, **kw):
            self.clips = []
            self.is_running = False
        def start(self): pass
        def stop(self): pass
        def set_paused(self, _): pass
        def submit(self, _): pass
        def start_segment(self, *a, **kw): return None
        def stop_segment(self): pass

    monkeypatch.setattr(gr, "WasapiLoopbackCapture", _NoopSub)
    monkeypatch.setattr(gr, "MicCapture", _NoopSub)
    monkeypatch.setattr(gr, "FfmpegVideoRecorder", _NoopSub)
    monkeypatch.setattr(gr, "WinRtOcrWorker", _NoopSub)
    monkeypatch.setattr(gr, "capture_screen_image", lambda bbox=None: Image.new("RGB", (640, 360), (40, 120, 80)))

    # 1. All harvesters disabled -> cannot enter recording
    bad_cfg = gr.GamerenityCaptureConfig(
        output_root=str(tmp_path / "sessions"),
        harvest_visual=False,
        harvest_audio=False,
        harvest_gameplay=False,
    )
    bad_eng = gr.GamerenityCaptureEngine(bad_cfg)
    assert bad_eng.start() is False
    assert bad_eng.state == "error"
    assert bad_eng.get_stats()["is_capturing"] is False

    # 2. Focus gate: Notepad focused -> armed (NOT recording / NOT green)
    fg_state = {"val": (None, "Notepad", None)}
    monkeypatch.setattr(gr, "detect_foreground_game", lambda _cm="": fg_state["val"])

    cfg = gr.GamerenityCaptureConfig(
        target_game="genshin",
        output_root=str(tmp_path / "sessions"),
        only_when_game_focused=True,
        record_video=False,
        visual_interval_s=0.4,
        gameplay_poll_s=0.5,
    )
    eng = gr.GamerenityCaptureEngine(cfg)
    assert eng.start() is True
    _time.sleep(0.45)
    assert eng.state == "armed"
    assert eng.get_stats()["is_capturing"] is False

    # 3. Switch focus to Genshin Impact -> recording (green), writes keyframe + bookmark
    fg_state["val"] = ("genshin", "Genshin Impact", (0, 0, 1280, 720))
    _time.sleep(0.65)
    assert eng.state == "recording"
    assert eng.get_stats()["is_capturing"] is True
    assert eng.get_stats()["keyframes"] >= 1

    eng.add_bookmark("Spiral Abyss chamber test")
    eng.update_toggles(visual=False, audio=True, gameplay=True)
    stats = eng.stop()
    assert eng.state == "idle"
    assert stats["bookmarks"] >= 1
    sdir = Path(stats["session_dir"])
    assert (sdir / "session_meta.json").exists()
    assert (sdir / "events.jsonl").exists()
    assert len(list((sdir / "frames").glob("*.jpg"))) >= 1


def test_distill_session_and_pipeline_integration(tmp_path):
    import sqlite3
    from cartridges.game_assistants.gamerenity_recorder import distill_session

    station_dir = str(ROOT / "Training Station")
    if station_dir not in sys.path:
        sys.path.insert(0, station_dir)
    from crucible.pipeline_wizards import harvest_qa_pairs
    from crucible.retrain_recipe import _resolve_domain_sources

    sdir = tmp_path / "sessions" / "genshin" / "session_20261125_120000"
    (sdir / "frames").mkdir(parents=True)
    (sdir / "audio").mkdir(parents=True)
    (sdir / "session_meta.json").write_text(
        json.dumps({"session_id": "session_20261125_120000", "game": "genshin", "started_at": "2026-11-25T12:00:00"}),
        encoding="utf-8",
    )
    (sdir / "events.jsonl").write_text(
        json.dumps({"ts": 1.0, "type": "bookmark", "note": "Vaporize reaction triggers 1.5x Pyro multiplier on Hydro aura in Spiral Abyss.", "frame": ""}) + "\n",
        encoding="utf-8",
    )
    (sdir / "ocr_snippets.jsonl").write_text(
        "\n".join([
            json.dumps({"ts": 2.0, "type": "hud_ocr", "game": "genshin", "category": "combat", "frame": "", "text": "Elemental Burst cooldown ready Bennett attack buff active during boss rotation."}),
            json.dumps({"ts": 3.0, "type": "hud_ocr", "game": "genshin", "category": "lore_quest", "frame": "", "text": "Archon Quest dialogue with Zhongli in Liyue Harbor regarding the Rite of Descension."}),
        ]) + "\n",
        encoding="utf-8",
    )

    fts_db = tmp_path / "fts.db"
    guides_dir = tmp_path / "guides"
    cfg_p = tmp_path / "station_config.json"
    cfg_p.write_text(
        json.dumps({
            "directories": {
                "user_guides_dir": str(guides_dir),
                "gameplay_sessions_dir": str(tmp_path / "sessions"),
            },
            "models": {"gamerenity_system_profiles": {"sys2_4gb_8gb": {"fts5_db": str(fts_db)}}},
        }),
        encoding="utf-8",
    )

    res = distill_session(
        str(sdir),
        cfg_path=str(cfg_p),
        transcribe_audio=False,
        caption_frames=False,
        use_teacher_llm=False,
        index_fts5=True,
        update_guides=True,
    )
    assert res["qa_total"] >= 3
    assert res["added_weights"] >= 1
    assert Path(res["weights_train_path"]).exists()
    assert Path(res["distilled_qa_path"]).exists()
    assert (guides_dir / "genshin" / "compiled_guides.json").exists()
    assert fts_db.exists()

    con = sqlite3.connect(str(fts_db))
    cnt = con.execute("SELECT COUNT(*) FROM qa_fts").fetchone()[0]
    con.close()
    assert cnt >= 1

    # Verify harvest_qa_pairs handles GamerenityGuideManager breakdown cleanly
    hv = harvest_qa_pairs(["genshin"], "genshin", tmp_path / "hv_out", max_pairs=6, game_guides_dir=str(guides_dir))
    assert hv["total"] >= 1

    # Verify _resolve_domain_sources picks up gameplay_sessions/genshin/weights_train.jsonl
    cfg_obj = json.loads(cfg_p.read_text(encoding="utf-8"))
    resolved = _resolve_domain_sources(cfg_obj, "genshin")
    assert Path(resolved[0]).name == "weights_train.jsonl"


def test_gamerenity_ui_import_and_shortcut():
    ui_path = ROOT / "Training Station" / "cartridges" / "game_assistants" / "gamerenity_ui.py"
    spec = importlib.util.spec_from_file_location("gamerenity_ui", str(ui_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "GamerenityMiniUI")
    assert (ROOT / "run_gamerenity.bat").exists()
    assert Path(r"C:\Users\ccrg6\Desktop\Gamerenity.lnk").exists()


def test_detect_foreground_game_unmocked_no_crash():
    import cartridges.game_assistants.gamerenity_recorder as gr

    g, title, rect = gr.detect_foreground_game()
    assert g is None or isinstance(g, str)
    assert isinstance(title, str)
    assert rect is None or (isinstance(rect, tuple) and len(rect) == 4)
    assert isinstance(gr.is_current_process_admin(), bool)


def test_detect_foreground_game_elevated_null_hwnd_fallback(monkeypatch):
    import ctypes
    import cartridges.game_assistants.gamerenity_recorder as gr

    monkeypatch.setattr(ctypes.windll.user32, "GetForegroundWindow", lambda: 0)
    monkeypatch.setattr(gr, "_scan_running_game_procs", lambda _cm="": ("genshin", "GenshinImpact.exe", 43032))
    g, title, rect = gr.detect_foreground_game()
    assert g == "genshin"
    assert "GenshinImpact.exe" in title
    assert rect is not None and rect[2] > 0 and rect[3] > 0


def test_winrt_ocr_worker_real_jpeg(tmp_path):
    import time as _time
    from PIL import Image, ImageDraw, ImageFont
    import cartridges.game_assistants.gamerenity_recorder as gr

    img_p = tmp_path / "hud_ocr.jpg"
    im = Image.new("RGB", (680, 140), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except Exception:
        font = ImageFont.load_default()
    dr.text((20, 42), "SPIRAL ABYSS ELEMENTAL MASTERY", fill=(0, 0, 0), font=font)
    im.save(img_p, format="JPEG", quality=92)

    out = []
    errs = []
    w = gr.WinRtOcrWorker(on_result=lambda _p, t: out.append(t), on_log=errs.append)
    w.start()
    w.submit(img_p)
    for _ in range(40):
        if out:
            break
        _time.sleep(0.15)
    w.stop()
    assert out, f"Expected WinRT OCR to read JPEG, logs={errs}"
    joined = " ".join(out).upper()
    assert "SPIRAL" in joined or "ELEMENTAL" in joined


def test_ffmpeg_video_recorder_crop_filter_and_backoff(tmp_path, monkeypatch):
    import subprocess
    import time as _time
    import cartridges.game_assistants.gamerenity_recorder as gr

    rec = gr.FfmpegVideoRecorder(tmp_path, fps=5, backend="ddagrab")
    cmd = rec._build_cmd("ddagrab", tmp_path / "c1.mp4", (10, 20, 650, 380))
    assert "-filter_complex" in cmd
    assert "-vf" not in cmd
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "crop=640:360:10:20" in fc

    class _DeadProc:
        stderr = None
        def poll(self):
            return 1

    calls = {"n": 0}
    def _fake_popen(*a, **kw):
        calls["n"] += 1
        return _DeadProc()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    monkeypatch.setattr(_time, "sleep", lambda _s: None)
    assert rec.start_segment() is None
    assert calls["n"] == 1
    assert rec.start_segment() is None  # Backoff skips immediate retry
    assert calls["n"] == 1


def test_offline_speech_fallback_on_wav(tmp_path, monkeypatch):
    import wave
    import numpy as np
    import cartridges.game_assistants.gamerenity_recorder as gr

    wav_p = tmp_path / "sample.wav"
    with wave.open(str(wav_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(np.zeros(8000, dtype=np.int16).tobytes())

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    logs = []
    res = gr._transcribe_audio_batch([wav_p], "", "tiny.en", logs.append)
    assert isinstance(res, dict)
    assert any("Windows Speech fallback" in ln for ln in logs)


def test_gamerenity_ui_tooltips_and_live_job_status(monkeypatch):
    ui_path = ROOT / "Training Station" / "cartridges" / "game_assistants" / "gamerenity_ui.py"
    spec = importlib.util.spec_from_file_location("gamerenity_ui_live", str(ui_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    monkeypatch.setattr(
        mod,
        "get_monitor_status",
        lambda: {"status": "running", "current_cycle": 2, "max_cycles": 4, "stage": "sft", "best_pct": 74.0},
    )
    app = mod.GamerenityMiniUI(instance_lock=False)
    app.withdraw()
    try:
        # Verify rich tooltip coverage for short descriptors
        tip_texts = " || ".join(t.text for t in app._tooltips)
        assert len(app._tooltips) >= 28
        for key_term in ("SFT", "GRPO", "Dry Run", "Quant", "Cycles", "Pairs", "FTS5", "Whisper", "VLM"):
            assert key_term in tip_texts, f"Missing tooltip descriptor for {key_term}"

        # Hover popup show/hide smoke check
        app._tooltips[0].show()
        app._tooltips[0].hide()

        # Verify Step 2 live running header + progress status updates
        app._set_job_running("train", "Starting GPU Train (genshin / lfm3-omni-2b-doctored)...")
        app._log("[SFT] {'loss': 0.812, 'epoch': 1.0}")
        app._tick()
        assert "TRAINING" in app.lbl_status.cget("text")
        assert "Cycle 2/4" in app.lbl_train_res.cget("text")
        assert "Stage A: SFT" in app.lbl_train_res.cget("text")
        assert str(app.btn_train.cget("state")) == "disabled"
        assert str(app.btn_distill.cget("state")) == "disabled"

        # Verify Step 1 live distilling status updates
        app._set_job_running("distill", "Starting session_1...")
        app._log("[Distill 4/5] Building 432 structured QA pairs...")
        app._tick()
        assert "DISTILLING" in app.lbl_status.cget("text")
        assert "432 structured QA" in app.lbl_distill_res.cget("text")

        app._set_job_finished()
        assert str(app.btn_train.cget("state")) == "normal"
        assert str(app.btn_distill.cget("state")) == "normal"
        assert hasattr(app, "btn_verify_analyzer")
        assert hasattr(app, "btn_discard")
    finally:
        app.destroy()


def test_pii_scrub_trim_dedup_and_16khz_mono():
    import numpy as np
    import cartridges.game_assistants.gamerenity_recorder as gr

    dirty = "65 mS Destroy all the Pufferfruit 0/1 @ Chat Vodyanitsa Charlotte Chiori cpu memory usage UID: 615953558"
    clean = gr.sanitize_gameplay_text(dirty)
    assert "615953558" not in clean
    assert "UID" not in clean.upper()
    assert "Vodyanitsa" not in clean
    assert "memory usage" not in clean.lower()
    assert "Pufferfruit" in clean

    raw_seeds = [
        {"content": dirty, "source": "hud_ocr", "frame_path": "frames/f1.jpg", "category": "exploration"},
        {"content": "67 ms Pestroy all the Pufferfruit 011 O Chat Charlotte Chiori Clorinde UID: 615953558", "source": "hud_ocr", "frame_path": "frames/f2.jpg", "category": "exploration"},
        {"content": "Ch iori C Io rinde UID: 615953558", "source": "hud_ocr", "frame_path": "frames/f3.jpg", "category": "exploration"},
        {"content": "Elemental Reaction Using Swirl increases the range of other elements effects in combat.", "source": "hud_ocr", "frame_path": "frames/f4.jpg", "category": "combat"},
    ]
    kept, stats = gr.trim_and_dedup_seeds(raw_seeds)
    assert len(kept) == 2
    assert stats["filler_dropped"] >= 1
    assert stats["dedup_dropped"] >= 1

    # 48kHz stereo -> 16kHz mono ~6x fewer bytes
    stereo_48k = np.zeros((48000, 2), dtype=np.int16)
    mono_16k, sr = gr._downsample_pcm_16k_mono(stereo_48k, 2, 48000, target_sr=16000)
    assert sr == 16000
    assert mono_16k.ndim == 1
    assert mono_16k.shape[0] == 16000


def test_integration_verification_and_confirmed_discard_security(tmp_path):
    import cartridges.game_assistants.gamerenity_recorder as gr

    sessions_root = tmp_path / "sessions"
    sdir = sessions_root / "genshin" / "session_20261125_220000"
    (sdir / "frames").mkdir(parents=True)
    (sdir / "video").mkdir(parents=True)
    (sdir / "audio").mkdir(parents=True)
    (sdir / "video" / "clip_001.mp4").write_bytes(b"0" * 200_000)
    (sdir / "audio" / "sys_0001.wav").write_bytes(b"0" * 100_000)
    (sdir / "frames" / "frame_0001.jpg").write_bytes(b"0" * 50_000)
    (sdir / "session_meta.json").write_text(
        json.dumps({"session_id": "session_20261125_220000", "game": "genshin", "started_at": "2026-11-25T22:00:00"}),
        encoding="utf-8",
    )
    (sdir / "ocr_snippets.jsonl").write_text(
        "\n".join([
            json.dumps({"ts": 1.0, "type": "hud_ocr", "game": "genshin", "category": "combat", "frame": "frames/frame_0001.jpg", "text": "Vaporize reaction deals 1.5x Pyro damage on Hydro aura during boss rotation UID: 615953558"}),
            json.dumps({"ts": 2.0, "type": "hud_ocr", "game": "genshin", "category": "lore_quest", "frame": "frames/frame_0001.jpg", "text": "Archon Quest dialogue with Zhongli in Liyue Harbor regarding the Rite of Descension."}),
        ]) + "\n",
        encoding="utf-8",
    )

    fts_db = tmp_path / "fts.db"
    guides_dir = tmp_path / "guides"
    cfg_p = tmp_path / "station_config.json"
    cfg_p.write_text(
        json.dumps({
            "gamerenity": {"output_root": str(sessions_root)},
            "directories": {"user_guides_dir": str(guides_dir), "gameplay_sessions_dir": str(sessions_root)},
            "models": {"gamerenity_system_profiles": {"sys2_4gb_8gb": {"fts5_db": str(fts_db)}}},
        }),
        encoding="utf-8",
    )

    # 1. Before distill -> cannot discard even with confirmed=True
    with pytest.raises(RuntimeError):
        gr.discard_harvested_session(str(sdir), cfg_path=str(cfg_p), confirmed=True)

    # 2. Distill -> 100% verified & PII scrubbed
    res = gr.distill_session(str(sdir), cfg_path=str(cfg_p), transcribe_audio=False, caption_frames=False, index_fts5=True, update_guides=True)
    assert res["integration"]["verified_100_pct"] is True
    assert res["integration"]["checks"]["pii_scrubbed_secure"] is True

    # 3. Unconfirmed discard blocked
    with pytest.raises(PermissionError):
        gr.discard_harvested_session(str(sdir), cfg_path=str(cfg_p), confirmed=False)

    # 4. Path outside sessions_root blocked
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (outside / "session_meta.json").write_text("{}", encoding="utf-8")
    with pytest.raises(PermissionError):
        gr.discard_harvested_session(str(outside), cfg_path=str(cfg_p), confirmed=True)

    # 5. Confirmed discard after 100% verified integration succeeds & preserves receipt
    disc = gr.discard_harvested_session(str(sdir), cfg_path=str(cfg_p), confirmed=True)
    assert disc["discarded"] is True
    assert disc["freed_mb"] >= 0.3
    assert not (sdir / "video").exists()
    assert not (sdir / "audio").exists()
    assert not (sdir / "frames").exists()
    assert (sdir / "integration_receipt.json").exists()
    assert (sdir / "session_qa.jsonl").exists()

    # 6. Orphan 0-content test session pruned by GC
    empty_s = sessions_root / "genshin" / "session_20261125_180000"
    (empty_s / "frames").mkdir(parents=True)
    (empty_s / "session_meta.json").write_text(json.dumps({"session_id": "session_20261125_180000", "game": "genshin", "status": "completed", "distilled": False}), encoding="utf-8")
    gc_out = gr.run_gamerenity_gc(cfg_path=str(cfg_p), prune_empty_sessions=True)
    assert "session_20261125_180000" in gc_out["pruned_empty_sessions"]
    assert not empty_s.exists()

    # 7. Auto-Verifier deletes raw contents shortly after checking 100% verified integration
    sdir2 = sessions_root / "genshin" / "session_20261125_223000"
    (sdir2 / "video").mkdir(parents=True)
    (sdir2 / "video" / "clip_001.mp4").write_bytes(b"v" * 150_000)
    (sdir2 / "session_meta.json").write_text(
        json.dumps({"session_id": "session_20261125_223000", "game": "genshin", "started_at": "2026-11-25T22:30:00"}),
        encoding="utf-8",
    )
    (sdir2 / "ocr_snippets.jsonl").write_text(
        json.dumps({"ts": 5.0, "type": "hud_ocr", "game": "genshin", "category": "combat", "frame": "", "text": "Elemental Mastery increases Swirl and Hyperbloom reaction damage significantly."}) + "\n",
        encoding="utf-8",
    )
    res2 = gr.distill_session(
        str(sdir2),
        cfg_path=str(cfg_p),
        transcribe_audio=False,
        caption_frames=False,
        index_fts5=True,
        update_guides=True,
        auto_purge_raw=True,
        auto_purge_delay_s=0.05,
    )
    assert res2["auto_purge"]["purged"] is True
    assert not (sdir2 / "video").exists()
    assert (sdir2 / "integration_receipt.json").exists()
    assert (sdir2 / "session_qa.jsonl").exists()



