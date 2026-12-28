import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TS_DIR = ROOT / "Training Station"
if str(TS_DIR) not in sys.path:
    sys.path.insert(0, str(TS_DIR))

from crucible.dmn_training_loop import DmnClosedLoopRunner, select_next_job
from crucible.wringer_gate import WringerGate


def test_trainer_level_prefers_teach_and_judge():
    plans = {str(i): {"enabled": True} for i in range(1, 8)}
    j1 = select_next_job(6, plans, {"needs_judge": [2], "needs_qa": [1]})
    assert j1 == {"job": "judge_outputs", "actor_level": 6, "target_level": 2}
    j2 = select_next_job(5, plans, {"needs_judge": [], "needs_qa": [3]})
    assert j2 == {"job": "teach_qa", "actor_level": 5, "target_level": 3}
    j3 = select_next_job(6, plans, {"needs_judge": [], "needs_qa": []})
    assert j3["job"] == "trainer_self_improve"
    j4 = select_next_job(7, plans, {"needs_judge": [], "needs_qa": []})
    assert j4["job"] == "none" and j4.get("reason") == "dmn_excluded_level"


def test_target_level_prefers_self_improvement_over_qa():
    plans = {str(i): {"enabled": True} for i in range(1, 8)}
    j_lora = select_next_job(2, plans, {"ready_for_lora": {"2": True}, "has_verify_bank": {"2": True}})
    assert j_lora["job"] == "lora_micro_step"
    j_drill = select_next_job(2, plans, {"has_verify_bank": {"2": True}})
    assert j_drill["job"] == "self_improve_drill"
    j_study = select_next_job(2, plans, {})
    assert j_study["job"] == "qa_study"


def test_wringer_gate_respects_merge_threshold_slider():
    gate = WringerGate(min_overall_delta=0.25)
    fail_res = gate.verify_promotion({"overall_score": 8.0}, {"overall_score": 8.15})
    assert fail_res["passed"] is False
    pass_res = gate.verify_promotion({"overall_score": 8.0}, {"overall_score": 8.30})
    assert pass_res["passed"] is True


def test_study_exports_dream_curriculum(tmp_path):
    """LES 004 §1: STUDY must export dream_curriculum.jsonl alongside QA harvest."""
    state_file = tmp_path / "dmn_training_state.json"
    cfg_file = TS_DIR / "station_config.json"
    src_jsonl = tmp_path / "study.jsonl"
    src_jsonl.write_text('{"prompt": "What is 2+2?", "response": "4"}\n', encoding="utf-8")
    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(src_jsonl)],
        dry_run=True,
    )
    r = runner.run_one_step(2, run_root=tmp_path)
    assert r["stage"] == "STUDY"
    dream = tmp_path / "lvl2" / "dream_curriculum.jsonl"
    assert dream.exists(), "dream_curriculum.jsonl must be exported during STUDY"
    rec = runner.state["levels"]["2"]
    assert rec.get("dream_curriculum") == str(dream)
    assert isinstance(rec.get("dream_curriculum_count"), int)


def _make_big_study(tmp_path, rows=30):
    src_jsonl = tmp_path / "study_big.jsonl"
    lines = [
        '{"prompt": "Q%d: what is %d+%d?", "response": "%d"}\n' % (i, i, i, 2 * i)
        for i in range(rows)
    ]
    src_jsonl.write_text("".join(lines), encoding="utf-8")
    return src_jsonl


def test_test_judge_filters_zpd_band_and_persists(tmp_path):
    """LES 004 §2: rollout evals pass through the ZPD gate before ready_for_lora."""
    state_file = tmp_path / "dmn_training_state.json"
    cfg_file = TS_DIR / "station_config.json"
    src_jsonl = _make_big_study(tmp_path)
    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(src_jsonl)],
        merge_threshold=0.15,
        dry_run=True,
    )
    runner.run_one_step(2, run_root=tmp_path)   # STUDY
    r = runner.run_one_step(2, run_root=tmp_path)  # TEST_JUDGE
    assert r["stage"] == "TEST_JUDGE"
    rec = runner.state["levels"]["2"]
    assert rec["zpd_total"] > 0
    assert 0 < rec["zpd_kept"] < rec["zpd_total"], (
        "dry-run scores cycle 6.8/7.4/8.0/8.6 - the 8.6 band must be filtered"
    )
    zpd_path = tmp_path / "lvl2" / "zpd_filtered.jsonl"
    assert zpd_path.exists()
    import json as _json
    for line in zpd_path.read_text(encoding="utf-8").splitlines():
        item = _json.loads(line)
        assert 2.0 <= float(item["score"]) <= 8.0
    assert rec.get("baseline_report", {}).get("overall_score") is not None


def test_gate_rejects_per_level_regression():
    """LES 004 §3: min_level_delta >= -0.2 is enforced across per-level scores."""
    gate = WringerGate(min_overall_delta=0.0, min_level_delta_floor=-0.2)
    baseline = {"levels": {"1": 8.0, "2": 7.0}, "overall_score": 7.5}
    candidate = {"levels": {"1": 8.0, "2": 6.5}, "overall_score": 7.6}
    res = gate.verify_promotion(baseline, candidate)
    assert res["passed"] is False
    assert res["level_deltas"]["2"] == -0.5
    assert "level regression" in res["verdict"]


def test_gate_rejects_thought_tag_leaks():
    """LES 004 §3: any thought-tag leakage auto-rejects promotion."""
    gate = WringerGate(min_overall_delta=0.0)
    baseline = {"overall_score": 7.5}
    candidate = {"overall_score": 8.0, "thought_leaks": 2}
    res = gate.verify_promotion(baseline, candidate)
    assert res["passed"] is False
    assert res["thought_leaks"] == 2
    assert "leakage" in res["verdict"]


def test_dry_run_merge_parity_and_verdict_persistence(tmp_path):
    """LES 004 §4: dry run simulates merge parity, records verdict in state,
    and never touches GgufForge; verdict/level_deltas/thought_leaks persist."""
    state_file = tmp_path / "dmn_training_state.json"
    cfg_file = TS_DIR / "station_config.json"
    src_jsonl = _make_big_study(tmp_path)
    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(src_jsonl)],
        merge_threshold=0.15,
        dry_run=True,
    )
    runner.run_one_step(2, run_root=tmp_path)  # STUDY
    runner.run_one_step(2, run_root=tmp_path)  # TEST_JUDGE
    r_lora = runner.run_one_step(2, run_root=tmp_path)  # LORA_STEP
    assert r_lora["stage"] == "LORA_STEP"
    r_gate = runner.run_one_step(2, run_root=tmp_path)  # WRINGER_GATE
    assert r_gate["stage"] == "WRINGER_GATE"
    assert r_gate["merged"] is True  # dry-run parity: merge simulated, not forged
    rec = runner.state["levels"]["2"]
    assert rec.get("gate_verdict") == "PROMOTED"
    assert isinstance(rec.get("gate_level_deltas"), dict)
    assert rec.get("gate_thought_leaks") == 0
    assert rec["merged_count"] == 1


def test_runner_resumes_evacuates_vram_and_handles_interrupt(tmp_path):
    evac_calls = []
    state_file = tmp_path / "dmn_training_state.json"
    cfg_file = TS_DIR / "station_config.json"
    src_jsonl = tmp_path / "study.jsonl"
    src_jsonl.write_text('{"prompt": "What is 2+2?", "response": "4"}\n', encoding="utf-8")

    stop_ev = threading.Event()
    stop_ev.set()
    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(src_jsonl)],
        merge_threshold=0.15,
        evacuate_vram_cb=lambda: evac_calls.append(1),
        dry_run=True,
    )
    assert runner.run_one_step(2, stop_event=stop_ev, run_root=tmp_path)["status"] == "interrupted"

    stop_ev.clear()
    r1 = runner.run_one_step(2, stop_event=stop_ev, run_root=tmp_path)
    assert r1["stage"] == "STUDY" and state_file.exists()
    r2 = runner.run_one_step(2, stop_event=stop_ev, run_root=tmp_path)
    assert r2["stage"] == "TEST_JUDGE"
    r3 = runner.run_one_step(2, stop_event=stop_ev, run_root=tmp_path)
    assert r3["stage"] == "LORA_STEP" and len(evac_calls) == 1
    r4 = runner.run_one_step(2, stop_event=stop_ev, run_root=tmp_path)
    assert r4["stage"] == "WRINGER_GATE" and r4["merged"] is True


def test_gate_failed_merge_manifest_does_not_increment_merged_count(tmp_path, monkeypatch):
    """Non-completed GgufForge manifest dict must NOT count as merged=True."""
    import crucible.dmn_training_loop as dtl

    state_file = tmp_path / "dmn_training_state.json"
    cfg_file = TS_DIR / "station_config.json"
    src_jsonl = _make_big_study(tmp_path)
    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(src_jsonl)],
        merge_threshold=0.15,
        dry_run=False,
    )
    runner.state["levels"]["2"] = {
        "stage": "WRINGER_GATE",
        "baseline_score": 6.0,
        "baseline_levels": {"lvl2": 6.0},
        "adapter_dir": str(tmp_path / "adapter"),
        "candidate_report": {"overall_score": 6.5, "levels": {"lvl2": 6.5}, "thought_leaks": 0},
        "merged_count": 0,
    }
    runner.state["backlog"]["ready_to_gate"]["2"] = True
    runner.save_state()

    class _FailForge:
        def __init__(self, *_a, **_kw):
            pass

        def merge_and_forge(self, **_kw):
            return {"status": "merge_failed: oom"}

    monkeypatch.setattr(dtl, "GgufForge", _FailForge)
    res = runner.run_one_step(2, base_hf_dir=str(tmp_path / "base"), run_root=tmp_path)
    assert res["stage"] == "WRINGER_GATE"
    assert res["verdict"]["passed"] is True
    assert res["merged"] is False
    assert runner.state["levels"]["2"]["merged_count"] == 0
    assert runner.state["levels"]["2"]["merge_status"] == "merge_failed: oom"


def test_targeted_dmn_suite_focuses_on_topic_plus_sanity_sprinkle(tmp_path):
    """WringerGate inside DMN must use targeted topic suite + <=3 general sanity Qs, never full Wringer."""
    import json
    gate = WringerGate()
    topic_jsonl = tmp_path / "verify.jsonl"
    topic_jsonl.write_text(
        "\n".join(json.dumps({"id": f"t_{i}", "prompt": f"Topic Q{i}"}) for i in range(20)) + "\n",
        encoding="utf-8",
    )
    suite = gate.build_targeted_eval_suite(topic_jsonl, max_topic_items=12, max_sanity_items=3)
    topic_rows = [r for r in suite if r.get("suite_role") == "topic"]
    sanity_rows = [r for r in suite if r.get("suite_role") == "regression_sanity"]
    assert len(topic_rows) == 12
    assert 1 <= len(sanity_rows) <= 3

    state_file = tmp_path / "dmn_training_state.json"
    cfg_file = TS_DIR / "station_config.json"
    runner = DmnClosedLoopRunner(
        state_path=state_file,
        station_config_path=cfg_file,
        study_sources=[str(_make_big_study(tmp_path))],
        dry_run=True,
    )
    runner.run_one_step(2, run_root=tmp_path)  # STUDY
    r_judge = runner.run_one_step(2, run_root=tmp_path)  # TEST_JUDGE
    assert r_judge["stage"] == "TEST_JUDGE"
    rec = runner.state["levels"]["2"]
    assert rec.get("eval_mode") == "targeted_dmn"
    assert rec.get("targeted_suite_size", 0) <= 15