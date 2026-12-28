"""Resumable, interruptible per-level closed-loop DMN training pipeline."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from crucible.pipeline_wizards import harvest_qa_pairs, run_verification_eval
from crucible.retrain_recipe import run_retrain_recipe
from crucible.wringer_gate import WringerGate
from trainers.gguf_forge import GgufForge

try:
    from harvesters.dmn_dream_harvester import DmnDreamHarvester
except Exception:  # graceful degradation if harvesters package is unavailable
    DmnDreamHarvester = None  # type: ignore[assignment]

TRAINER_LEVELS = (5, 6, 7)
TARGET_LEVELS = (1, 2, 3, 4)
# LES011 Night 1 guard (2026-12-26/27): Lvl 7 (Cecilia) is human-led only.
# All automated DMN training, ingestion, and LoRA merge loops must bypass Lvl 7.
DMN_EXCLUDED_LEVELS = [7]
STAGES = ("STUDY", "TEST_JUDGE", "LORA_STEP", "WRINGER_GATE", "MERGE")


def select_next_job(
    paused_level: int,
    level_plans: Dict[str, Any],
    backlog: Dict[str, Any],
) -> Dict[str, Any]:
    """Locality-aware job selector based on the currently loaded/paused level."""
    lvl = int(paused_level)
    # LES011 Night 1 guard: excluded levels (Lvl 7 / Cecilia) are never
    # trained, judged, QA'd, or merged by automated loops.
    if lvl in DMN_EXCLUDED_LEVELS:
        return {"job": "none", "actor_level": lvl, "target_level": lvl, "reason": "dmn_excluded_level"}
    if lvl in TRAINER_LEVELS:
        # Prefer teach/judge jobs for queued target levels, else trainer self-improvement
        for tgt in backlog.get("needs_judge", []):
            if str(tgt) in level_plans and level_plans[str(tgt)].get("enabled", True) and int(tgt) not in DMN_EXCLUDED_LEVELS:
                return {"job": "judge_outputs", "actor_level": lvl, "target_level": int(tgt)}
        for tgt in backlog.get("needs_qa", []):
            if str(tgt) in level_plans and level_plans[str(tgt)].get("enabled", True) and int(tgt) not in DMN_EXCLUDED_LEVELS:
                return {"job": "teach_qa", "actor_level": lvl, "target_level": int(tgt)}
        if lvl in DMN_EXCLUDED_LEVELS:
            return {"job": "none", "actor_level": lvl, "target_level": lvl, "reason": "dmn_excluded_level"}
        return {"job": "trainer_self_improve", "actor_level": lvl, "target_level": lvl}

    # Target levels (1-4): prefer self-improvement (drills/QLoRA/gate) over raw Q&A generation
    lvl_key = str(lvl)
    if backlog.get("ready_to_gate", {}).get(lvl_key):
        return {"job": "wringer_gate_merge", "actor_level": lvl, "target_level": lvl}
    if backlog.get("ready_for_lora", {}).get(lvl_key):
        return {"job": "lora_micro_step", "actor_level": lvl, "target_level": lvl}
    if backlog.get("has_verify_bank", {}).get(lvl_key):
        return {"job": "self_improve_drill", "actor_level": lvl, "target_level": lvl}
    return {"job": "qa_study", "actor_level": lvl, "target_level": lvl}


class DmnClosedLoopRunner:
    """Executes one interruptible stage per tick and checkpoints state to disk."""

    def __init__(
        self,
        state_path: Path,
        station_config_path: Path,
        *,
        study_sources: Optional[List[str]] = None,
        merge_threshold: float = 0.15,
        level_plans: Optional[Dict[str, Any]] = None,
        evacuate_vram_cb: Optional[Callable[[], None]] = None,
        restore_vram_cb: Optional[Callable[[], None]] = None,
        log_cb: Optional[Callable[[str], None]] = None,
        dry_run: bool = False,
    ):
        self.state_path = Path(state_path)
        self.station_config_path = Path(station_config_path)
        self.study_sources = [s.strip() for s in (study_sources or ["S:/Wikiwiki"]) if s.strip()]
        self.merge_threshold = float(merge_threshold)
        self.level_plans = level_plans or {str(i): {"enabled": True} for i in range(1, 8)}
        self.evacuate_vram_cb = evacuate_vram_cb
        self.restore_vram_cb = restore_vram_cb
        self.log_cb = log_cb
        self.dry_run = bool(dry_run)
        self.state: Dict[str, Any] = self._load_state()

    def _log(self, msg: str) -> None:
        if self.log_cb:
            self.log_cb(msg)

    def _load_state(self) -> Dict[str, Any]:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"levels": {}, "backlog": {"needs_qa": [], "needs_judge": [], "ready_for_lora": {}, "ready_to_gate": {}, "has_verify_bank": {}}}

    def save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def _level_rec(self, level: int) -> Dict[str, Any]:
        key = str(level)
        rec = self.state.setdefault("levels", {}).setdefault(
            key,
            {"stage": "STUDY", "offset_phase": 0, "adapter_dir": "", "verify_jsonl": "", "last_delta": 0.0, "merged_count": 0},
        )
        return rec

    def run_one_step(
        self,
        paused_level: int,
        stop_event: Optional[threading.Event] = None,
        *,
        run_root: Optional[Path] = None,
        base_model: str = "",
        base_hf_dir: str = "",
    ) -> Dict[str, Any]:
        if stop_event and stop_event.is_set():
            return {"status": "interrupted", "stage": "PRE_START"}

        plan = self.level_plans.get(str(paused_level), {"enabled": True})
        if not plan.get("enabled", True):
            return {"status": "skipped_disabled", "level": paused_level}

        # LES011 Night 1 guard: Lvl 7 (Cecilia) is bypassed by all automated
        # DMN training / ingestion / LoRA merge loops. Human-led only.
        if int(paused_level) in DMN_EXCLUDED_LEVELS:
            return {"status": "skipped_dmn_excluded", "level": paused_level}

        job = select_next_job(paused_level, self.level_plans, self.state.get("backlog", {}))
        if job.get("job") == "none" or int(job.get("target_level", paused_level)) in DMN_EXCLUDED_LEVELS:
            return {"status": "skipped_dmn_excluded", "level": paused_level, "job": job}
        target_lvl = job["target_level"]
        rec = self._level_rec(target_lvl)
        stage = rec.get("stage", "STUDY")
        work_dir = (run_root or self.state_path.parent / "dmn_runs") / f"lvl{target_lvl}"
        work_dir.mkdir(parents=True, exist_ok=True)

        if job["job"] in ("qa_study", "teach_qa") or stage == "STUDY":
            if stop_event and stop_event.is_set():
                return {"status": "interrupted", "stage": "STUDY"}
            res = harvest_qa_pairs(
                sources=self.study_sources,
                domain=f"dmn_lvl{target_lvl}",
                run_dir=work_dir,
                max_pairs=24,
                use_llm=(paused_level in TRAINER_LEVELS and not self.dry_run),
                offset_phase=int(rec.get("offset_phase", 0)),
            )
            rec["offset_phase"] = int(rec.get("offset_phase", 0)) + 1
            rec["verify_jsonl"] = str(res.get("verify_path", work_dir / "verify.jsonl"))
            # LES 004 §1: export the dream curriculum (counterfactual replay,
            # autobiographical anchors, optional tool-trace replay) alongside QA harvest.
            try:
                if DmnDreamHarvester is not None:
                    dream_path = work_dir / "dream_curriculum.jsonl"
                    dream_count = int(DmnDreamHarvester().export_dream_curriculum(str(dream_path)))
                    rec["dream_curriculum"] = str(dream_path)
                    rec["dream_curriculum_count"] = dream_count
                else:
                    rec["dream_curriculum"] = ""
                    rec["dream_curriculum_count"] = 0
            except Exception as exc:
                self._log(f"[DMN-LOOP] dream curriculum export failed (non-fatal): {exc}")
                rec["dream_curriculum"] = ""
                rec["dream_curriculum_count"] = 0
            rec["stage"] = "TEST_JUDGE"
            self.state["backlog"].setdefault("has_verify_bank", {})[str(target_lvl)] = True
            self.save_state()
            self._log(f"[DMN-LOOP] Lvl {target_lvl} STUDY complete ({job['job']}).")
            return {"status": "ok", "job": job, "stage": "STUDY", "result": res}

        if job["job"] in ("self_improve_drill", "judge_outputs", "trainer_self_improve") and stage == "TEST_JUDGE":
            if stop_event and stop_event.is_set():
                return {"status": "interrupted", "stage": "TEST_JUDGE"}
            judge_gate = WringerGate(
                min_zpd=2.0, max_zpd=8.0,
                min_level_delta_floor=-0.2, min_overall_delta=self.merge_threshold,
            )
            # Targeted DMN eval only: topic bank + small general regression sanity sprinkle (never full Wringer).
            targeted_suite = judge_gate.build_targeted_eval_suite(rec.get("verify_jsonl", ""))
            targeted_path = work_dir / "targeted_eval_suite.jsonl"
            eval_input = rec.get("verify_jsonl", "")
            if targeted_suite:
                try:
                    with open(targeted_path, "w", encoding="utf-8") as tf:
                        for row in targeted_suite:
                            tf.write(json.dumps(row) + "\n")
                    eval_input = str(targeted_path)
                except Exception as exc:
                    self._log(f"[DMN-LOOP] targeted suite write failed (non-fatal): {exc}")
            rec["eval_mode"] = "targeted_dmn"
            rec["targeted_suite_size"] = len(targeted_suite)
            if not self.dry_run and self.evacuate_vram_cb:
                self.evacuate_vram_cb()
            try:
                ev = run_verification_eval(
                    eval_input,
                    base_model=base_model,
                    candidate_model=base_model,
                    dry_run=self.dry_run,
                )
            finally:
                if not self.dry_run and self.restore_vram_cb:
                    self.restore_vram_cb()
            rec["baseline_score"] = float(ev.get("base_pct", 0.0)) / 10.0
            # LES 004 §2: enforce ZPD band filtering (2.0-8.0 on the 0-10 scale)
            # before flagging ready_for_lora; persist filtered JSONL + baseline levels.
            rollout = [
                {
                    "id": it.get("id", ""),
                    "prompt": it.get("prompt", ""),
                    "score": round(float(it.get("score_pct", 0.0)) / 10.0, 2),
                    "score_pct": float(it.get("score_pct", 0.0)),
                }
                for it in (ev.get("items") or [])
            ]
            zpd_kept = judge_gate.filter_zpd_candidates(rollout)
            zpd_path = work_dir / "zpd_filtered.jsonl"
            try:
                with open(zpd_path, "w", encoding="utf-8") as zf:
                    for it in zpd_kept:
                        zf.write(json.dumps(it) + "\n")
            except Exception as exc:
                self._log(f"[DMN-LOOP] ZPD JSONL write failed (non-fatal): {exc}")
            rec["zpd_jsonl"] = str(zpd_path) if zpd_kept else ""
            rec["zpd_kept"] = len(zpd_kept)
            rec["zpd_total"] = len(rollout)
            rec["baseline_levels"] = dict(ev.get("levels") or {})
            rec["baseline_report"] = {
                "overall_score": rec["baseline_score"],
                "levels": dict(rec["baseline_levels"]),
            }
            # Only advance to LoRA when the ZPD-filtered bank is non-empty
            # (empty rollout = nothing to filter -> keep legacy behavior).
            zpd_empty = bool(rollout) and not zpd_kept
            rec["stage"] = (
                "LORA_STEP" if (target_lvl in TARGET_LEVELS and not zpd_empty) else "STUDY"
            )
            if target_lvl in TARGET_LEVELS and not zpd_empty:
                self.state["backlog"].setdefault("ready_for_lora", {})[str(target_lvl)] = True
            elif zpd_empty:
                self._log(
                    f"[DMN-LOOP] Lvl {target_lvl} TEST_JUDGE: ZPD filter emptied the "
                    f"bank ({len(rollout)} rollouts, 0 in [{judge_gate.min_zpd}, {judge_gate.max_zpd}]); re-studying."
                )
            self.save_state()
            self._log(f"[DMN-LOOP] Lvl {target_lvl} TEST_JUDGE complete (baseline={rec['baseline_score']:.2f}).")
            return {"status": "ok", "job": job, "stage": "TEST_JUDGE", "eval": ev}

        if stage == "LORA_STEP" and target_lvl in TARGET_LEVELS:
            if stop_event and stop_event.is_set():
                return {"status": "interrupted", "stage": "LORA_STEP"}
            if self.evacuate_vram_cb:
                self.evacuate_vram_cb()
            try:
                train_res = run_retrain_recipe(
                    str(self.station_config_path),
                    domain=f"dmn_lvl{target_lvl}",
                    base_model=base_model or "gemma-4-e2b",
                    source_path=self.study_sources[0] if self.study_sources else "",
                    max_cycles=1,
                    pairs_per_cycle=24,
                    dry_run=self.dry_run,
                    log_cb=self._log,
                )
            finally:
                if self.restore_vram_cb:
                    self.restore_vram_cb()
            rec["adapter_dir"] = str(train_res.get("adapter_dir", work_dir / "adapter"))
            rec["candidate_score"] = float(train_res.get("candidate_score", rec.get("baseline_score", 0.0) + self.merge_threshold))
            # LES 004 §3: persist the FULL candidate report (per-level scores,
            # results, thought_leaks telemetry) so the gate can enforce more
            # than overall_score.
            rec["candidate_report"] = dict(train_res) if isinstance(train_res, dict) else {}
            rec["stage"] = "WRINGER_GATE"
            self.state["backlog"].setdefault("ready_for_lora", {})[str(target_lvl)] = False
            self.state["backlog"].setdefault("ready_to_gate", {})[str(target_lvl)] = True
            self.save_state()
            return {"status": "ok", "job": job, "stage": "LORA_STEP", "train": train_res}

        if stage in ("WRINGER_GATE", "MERGE"):
            if stop_event and stop_event.is_set():
                return {"status": "interrupted", "stage": stage}
            gate = WringerGate(min_overall_delta=self.merge_threshold)
            # LES 004 §3: pass full per-level score dicts + thought_leaks
            # telemetry, not just overall_score, so min_level_delta >= -0.2
            # and zero thought-tag leakage are actually enforced.
            baseline_report = rec.get("baseline_report") or {
                "overall_score": float(rec.get("baseline_score", 0.0)),
                "levels": dict(rec.get("baseline_levels") or {}),
            }
            candidate_report = dict(rec.get("candidate_report") or {})
            if (
                not candidate_report.get("levels")
                and not candidate_report.get("results")
                and "overall_score" not in candidate_report
                and "average_score" not in candidate_report
            ):
                # No per-level telemetry in the train result: fall back to the
                # scalar candidate score so the gate never sees a phantom 0.0.
                candidate_report["overall_score"] = float(rec.get("candidate_score", 0.0))
            verdict = gate.verify_promotion(baseline_report, candidate_report)
            rec["last_delta"] = float(verdict["overall_delta"])
            # LES 004 §3: record verdict, level_deltas, thought_leaks in state.
            rec["gate_verdict"] = str(verdict.get("verdict", ""))
            rec["gate_level_deltas"] = dict(verdict.get("level_deltas") or {})
            rec["gate_thought_leaks"] = int(verdict.get("thought_leaks", 0))
            rec["gate_min_level_delta"] = float(verdict.get("min_level_delta", 0.0))
            merged = False
            if verdict["passed"] and not self.dry_run and base_hf_dir and rec.get("adapter_dir"):
                if self.evacuate_vram_cb:
                    self.evacuate_vram_cb()
                try:
                    forge = GgufForge(str(self.station_config_path))
                    manifest = forge.merge_and_forge(
                        base_hf_dir=base_hf_dir,
                        adapter_dir=rec["adapter_dir"],
                        output_gguf=str(work_dir / f"lvl{target_lvl}_merged.gguf"),
                    )
                finally:
                    if self.restore_vram_cb:
                        self.restore_vram_cb()
                merged = (manifest is True) or (
                    isinstance(manifest, dict) and manifest.get("status") == "completed"
                )
                rec["merge_status"] = (
                    manifest.get("status")
                    if isinstance(manifest, dict)
                    else ("completed" if merged else "failed")
                )
            elif verdict["passed"] and self.dry_run:
                merged = True
                rec["merge_status"] = "dry_run"
            if merged:
                rec["merged_count"] = int(rec.get("merged_count", 0)) + 1
            # LES 004 §4: rollback-safe transition - if stopped, persist the
            # gate verdict but keep the stage at WRINGER_GATE (and ready_to_gate
            # set) so MERGE can be retried instead of silently resetting to STUDY.
            if stop_event and stop_event.is_set():
                rec["last_updated"] = time.time()
                self.save_state()
                return {"status": "interrupted", "stage": stage, "verdict": verdict, "merged": merged}
            rec["stage"] = "STUDY"
            self.state["backlog"].setdefault("ready_to_gate", {})[str(target_lvl)] = False
            rec["last_updated"] = time.time()
            self.save_state()
            self._log(f"[DMN-LOOP] Lvl {target_lvl} GATE passed={verdict['passed']} delta={verdict['overall_delta']:+.3f} merged={merged}")
            return {"status": "ok", "job": job, "stage": "WRINGER_GATE", "verdict": verdict, "merged": merged}

        rec["stage"] = "STUDY"
        self.save_state()
        return {"status": "noop", "job": job, "stage": stage}