import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from crucible.dr_zero_auto import _resolve_hf_student
from crucible.pipeline_wizards import GGUFORGE_DIR, ensure_run_dir, harvest_qa_pairs, run_verification_eval
from crucible.proposer_agent import ProposerAgent
from crucible.qa_router import analyze_cycle_yield, classify_qa_route, route_qa_dataset
from crucible.solver_rollout import SolverRollout
from crucible.wringer_gate import WringerGate
from trainers.dense_qlora_grpo import run_dense_training
from trainers.gguf_forge import GgufForge

MONITOR_STATE_PATH = GGUFORGE_DIR / "monitor_state.json"

RECIPE_PRESETS: Dict[str, Dict[str, Any]] = {
    "fluff_trim_420m": {
        "name": "fluff_trim_420m",
        "domain": "fluff_trim",
        "base_model": "gemma-3.1-420m-ghzdoctored-genshin",
        "base_gguf": "Training Station/GGUForge/moe_light_cand1_4x2/gemma-3.1-420M-GHZdoctored-genshin.Q8_0.gguf",
        "reward_profile": "fluff_trim",
        "export_mode": "lora_gguf",
        "save_layernorms": False,
        "lora_rank": 8,
        "lora_alpha": 16,
        "lora_scale": 0.75,
        "max_seq_len": 1024,
        "max_completion_len": 256,
        "sft_epochs": 1.0,
        "sft_lr": 5e-5,
        "grpo_steps": 12,
        "grpo_lr": 8e-6,
        "kl_beta": 0.15,
        "max_pairs": 100,
    }
}


def _write_monitor_state(state: Dict[str, Any]) -> None:
    MONITOR_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    MONITOR_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def get_monitor_status() -> Dict[str, Any]:
    if not MONITOR_STATE_PATH.exists():
        return {"status": "idle", "message": "No active or recent recipe run."}
    try:
        return json.loads(MONITOR_STATE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


def _resolve_domain_sources(cfg: Dict[str, Any], domain: str, source_path: str = "") -> List[str]:
    if source_path.strip():
        return [s.strip() for s in source_path.replace(";", ",").split(",") if s.strip()]
    models_cfg = cfg.get("models") or {}
    dirs_cfg = cfg.get("directories") or {}
    sources: List[str] = []
    dom_low = domain.lower()
    gp_root = Path(dirs_cfg.get("gameplay_sessions_dir") or (Path(__file__).resolve().parents[1] / "staging_datasets" / "gameplay_sessions"))
    for fname in ("weights_train.jsonl", "distilled_qa.jsonl"):
        cand = gp_root / dom_low / fname
        if cand.exists() and cand.stat().st_size > 0:
            sources.append(str(cand))
            break
    gb = (models_cfg.get("game_builds") or {}).get(dom_low)
    if gb:
        sources.extend(s.strip() for s in str(gb).split(",") if s.strip())
    if dom_low == "genshin":
        lore_dir = dirs_cfg.get("game_lore_dir")
        if lore_dir and Path(lore_dir).exists():
            sources.extend(str(p) for p in sorted(Path(lore_dir).glob("*.jsonl"))[:5])
    if not sources:
        sources.append(domain)
    return sources


def _run_trainer_stage(
    cfg: Dict[str, Any],
    cfg_file: Path,
    *,
    mode: str,
    dataset_jsonl: Path,
    out_dir: Path,
    student_model: str,
    lora_rank: int,
    epochs: float,
    max_steps: int,
    max_seq_len: int,
    max_completion_len: int = 512,
    kl_beta: float = 0.02,
    lr_override: Optional[float] = None,
    save_layernorms: bool = False,
    reward_profile: str = "default",
    resume_adapter: Optional[str],
    dry_run: bool,
    log_cb: Callable[[str], None],
) -> Dict[str, Any]:
    train_cfg = cfg.get("training") or {}
    unsloth_py = str((cfg.get("runtimes") or {}).get("unsloth_python") or "")
    lr = float(lr_override) if lr_override is not None else (float(train_cfg.get("learning_rate", 2e-4)) if mode == "sft" else 5e-5)
    if not dry_run and unsloth_py and os.path.exists(unsloth_py):
        trainer_script = str(Path(__file__).resolve().parent.parent / "trainers" / "dense_qlora_grpo.py")
        cmd = [
            unsloth_py, trainer_script,
            "--config", str(cfg_file),
            "--dataset", str(dataset_jsonl),
            "--output", str(out_dir),
            "--base-model", student_model,
            "--mode", mode,
            "--lora-rank", str(lora_rank),
            "--lora-alpha", str(int(train_cfg.get("lora_alpha", 32))),
            "--lora-dropout", str(float(train_cfg.get("lora_dropout", 0.0))),
            "--lr", str(lr),
            "--epochs", str(epochs),
            "--max-steps", str(max_steps),
            "--batch-size", str(int(train_cfg.get("batch_size", 1))),
            "--grad-accum", str(int(train_cfg.get("grad_accum", train_cfg.get("gradient_accumulation_steps", 4)))),
            "--max-seq-len", str(max_seq_len),
            "--max-completion-len", str(max_completion_len),
            "--kl-beta", str(kl_beta),
            "--load-in-4bit", "true",
            "--grad-ckpt", "true",
            "--save-layernorms", "true" if save_layernorms else "false",
            "--reward-profile", str(reward_profile or "default"),
        ]
        if resume_adapter:
            cmd.extend(["--resume-adapter", resume_adapter])
        sub_env = {
            **os.environ,
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
            "TQDM_MININTERVAL": "2.0",
        }
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=sub_env,
        )
        tail_lines: List[str] = []
        assert proc.stdout is not None
        for raw_ln in proc.stdout:
            ln = raw_ln.strip()
            if not ln:
                continue
            tail_lines.append(ln)
            if len(tail_lines) > 30:
                tail_lines.pop(0)
            low = ln.lower()
            if any(k in low for k in ("'loss'", "'reward'", "epoch", "[+]", "[-]", "[*]", "step", "saving", "error", "traceback")):
                log_cb(f"[{mode.upper()}] {ln[:220]}")
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"{mode.upper()} failed (exit {rc}): {' | '.join(tail_lines)[-800:]}")
        manifest_p = out_dir / "train_manifest.json"
        return json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {"status": "completed"}

    return run_dense_training(
        str(cfg_file),
        str(dataset_jsonl),
        str(out_dir),
        base_model=student_model,
        mode=mode,
        lora_rank=lora_rank,
        lora_alpha=int(train_cfg.get("lora_alpha", 32)),
        learning_rate=lr,
        epochs=epochs,
        max_steps=max_steps,
        batch_size=int(train_cfg.get("batch_size", 1)),
        grad_accum=int(train_cfg.get("grad_accum", 4)),
        max_seq_len=max_seq_len,
        max_completion_len=max_completion_len,
        kl_beta=kl_beta,
        load_in_4bit=True,
        grad_ckpt=True,
        save_layernorms=save_layernorms,
        reward_profile=reward_profile,
        resume_adapter=resume_adapter,
        dry_run=dry_run,
    )


def run_retrain_recipe(
    cfg_path: str,
    *,
    domain: str = "genshin",
    base_model: str = "gemma-3-270m-doctored",
    source_path: str = "",
    target_pct: float = 85.0,
    max_cycles: int = 12,
    patience: int = 3,
    pairs_per_cycle: int = 80,
    lora_rank: int = 16,
    max_seq_len: int = 1024,
    max_completion_len: int = 512,
    sft_epochs: float = 3.0,
    sft_lr: Optional[float] = None,
    kl_beta: float = 0.02,
    quant_type: str = "Q4_K_M",
    use_sft: bool = True,
    use_grpo: bool = True,
    cleanup_intermediates: bool = True,
    dry_run: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Full post-train recipe with Freeze Points, Target % early-stop, SFT->GRPO, and small-footprint cleanup.
    """
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    cfg_file = Path(cfg_path)
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    models_cfg = cfg.get("models") or {}
    teacher_model = str(models_cfg.get("teacher_proposer") or "")
    student_model = _resolve_hf_student(cfg, base_model)
    if not dry_run and (not student_model or student_model.lower().endswith(".gguf")):
        raise ValueError(f"Live post-train requires HF safetensors dir (got '{student_model}').")

    sources = _resolve_domain_sources(cfg, domain, source_path)
    guides_dir = str((cfg.get("directories") or {}).get("user_guides_dir") or "")
    model_tag = Path(student_model).name or base_model
    run_name = f"recipe_{domain}_{model_tag}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    run_dir = ensure_run_dir(run_name)

    proposer = ProposerAgent(teacher_model)
    solver = SolverRollout(student_model)
    gate = WringerGate(min_zpd=2.0, max_zpd=8.0)
    forge = GgufForge(config_path=str(cfg_file))

    best_pct = 0.0
    best_adapter: Optional[Path] = None
    best_gguf: Optional[Path] = None
    eval_base_gguf: Optional[Path] = None
    no_improve = 0
    stop_reason = "MAX_CYCLES"
    cycle_reports: List[Dict[str, Any]] = []
    double_down_carryover: List[Dict[str, Any]] = []

    state: Dict[str, Any] = {
        "run_name": run_name,
        "run_dir": str(run_dir),
        "domain": domain,
        "model": student_model,
        "quant_type": quant_type,
        "target_pct": target_pct,
        "max_cycles": max_cycles,
        "current_cycle": 0,
        "stage": "init",
        "best_pct": best_pct,
        "best_gguf": "",
        "status": "running",
        "dry_run": dry_run,
    }
    _write_monitor_state(state)
    _log(f"[Recipe] Start {run_name} | target={target_pct}% | max_cycles={max_cycles} | quant={quant_type} | dry={dry_run}")

    if not dry_run and best_gguf is None:
        state["stage"] = "baseline_gguf"
        _write_monitor_state(state)
        base_gguf = run_dir / f"base_model.{quant_type}.gguf"
        need_quant = quant_type.upper() not in ("F16", "BF16", "F32")
        conv_target = (run_dir / "base_model_f16.gguf") if need_quant else base_gguf
        _log(f"[Recipe] Preparing baseline GGUF for true eval ({quant_type})...")
        if forge.convert_hf_to_gguf(student_model, str(conv_target), outtype="f16"):
            if need_quant:
                _log(f"[Recipe] Quantizing baseline GGUF -> {quant_type}...")
                if forge.quantize_gguf(str(conv_target), str(base_gguf), quant_type=quant_type):
                    eval_base_gguf = base_gguf
                conv_target.unlink(missing_ok=True)
            else:
                eval_base_gguf = base_gguf
        if eval_base_gguf is None:
            raise RuntimeError(f"convert_hf_to_gguf failed for baseline model: {student_model}")

    for c in range(1, max(1, max_cycles) + 1):
        c_dir = run_dir / f"cycle_{c}"
        c_dir.mkdir(parents=True, exist_ok=True)
        state.update({"current_cycle": c, "stage": "harvest"})
        _write_monitor_state(state)

        _log(f"[Cycle {c}/{max_cycles}] Harvest slice (phase={c - 1}, pairs={pairs_per_cycle})...")
        harvested = harvest_qa_pairs(
            sources,
            domain,
            c_dir,
            max_pairs=pairs_per_cycle,
            use_llm=not dry_run and bool(teacher_model),
            teacher_model=teacher_model,
            verify_ratio=0.2,
            game_guides_dir=guides_dir or None,
            offset_phase=c - 1,
        )
        train_rows = [json.loads(ln) for ln in Path(harvested["train_path"]).read_text(encoding="utf-8").splitlines() if ln.strip()]
        routed = route_qa_dataset(train_rows)
        train_rows = routed["weights_rows"] + double_down_carryover
        verify_p = Path(harvested["verify_path"])
        if verify_p.exists():
            v_rows = [json.loads(ln) for ln in verify_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            v_weights = [r for r in v_rows if classify_qa_route(r.get("prompt", ""), r.get("response", "")) == "weights"] or v_rows
            verify_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in v_weights) + "\n", encoding="utf-8")
        _log(f"[Cycle {c}/{max_cycles}] QA Router: weights={routed['weights_count']} | fts5={routed['fts_count']} | carryover={len(double_down_carryover)}")
        rollouts: List[Dict[str, Any]] = []
        for row in train_rows:
            rec = solver.format_rollout_record(row["prompt"], str(row.get("response") or ""))
            if row.get("thought"):
                rec["thought"] = str(row["thought"])
                rec["has_reasoning"] = True
            if "zpd_score" in row and isinstance(row["zpd_score"], (int, float)):
                rec["zpd_score"] = float(row["zpd_score"])
            elif "quality_score" in row and isinstance(row["quality_score"], (int, float)):
                # Map 1..5 rubric onto 2.0..8.0 ZPD band cleanly (no synthetic modulo)
                rec["zpd_score"] = round(2.0 + (max(1.0, min(5.0, float(row["quality_score"]))) - 1.0) * 1.5, 2)
            else:
                rec["zpd_score"] = 5.0
            rollouts.append(rec)
        zpd_kept = gate.filter_zpd_candidates(rollouts) or rollouts
        zpd_jsonl = c_dir / "zpd_train.jsonl"
        zpd_jsonl.write_text(
            "\n".join(json.dumps({"prompt": r["prompt"], "response": r["response"]}, ensure_ascii=False) for r in zpd_kept) + "\n",
            encoding="utf-8",
        )

        active_adapter: Optional[Path] = best_adapter
        cand_gguf: Optional[Path] = None
        eval_res: Dict[str, Any] = {}
        forge_res: Dict[str, Any] = {}
        sft_dir = c_dir / "adapter_sft"
        sft_gguf = c_dir / f"{run_name}_c{c}_sft.{quant_type}.gguf"
        sft_pct = best_pct

        if use_sft:
            # Stage A: SFT (resumes from frozen best_adapter if available)
            state["stage"] = "sft"
            _write_monitor_state(state)
            _log(f"[Cycle {c}/{max_cycles}] Stage A: SFT ({len(zpd_kept)} rows, resume={bool(best_adapter)})...")
            _run_trainer_stage(
                cfg, cfg_file, mode="sft", dataset_jsonl=zpd_jsonl, out_dir=sft_dir,
                student_model=student_model, lora_rank=lora_rank, epochs=sft_epochs, max_steps=-1,
                max_seq_len=max_seq_len, max_completion_len=max_completion_len, kl_beta=kl_beta,
                lr_override=sft_lr,
                resume_adapter=str(best_adapter) if best_adapter else None,
                dry_run=dry_run, log_cb=_log,
            )

            # Intermediate Verify: measure SFT before GRPO
            state["stage"] = "forge_sft"
            _write_monitor_state(state)
            _log(f"[Cycle {c}/{max_cycles}] Forging SFT checkpoint -> {quant_type} GGUF...")
            sft_forge = forge.merge_and_forge(student_model, str(sft_dir), str(sft_gguf), quant_type=quant_type, dry_run=dry_run)
            state["stage"] = "verify_sft"
            _write_monitor_state(state)
            if not dry_run and sft_forge.get("status") != "completed":
                sft_eval = {"base_pct": best_pct, "cand_pct": 0.0, "delta_pct": -best_pct, "mode": "forge_failed"}
            else:
                _log(f"[Cycle {c}/{max_cycles}] Running SFT verification benchmark...")
                sft_eval = run_verification_eval(harvested["verify_path"], str(best_gguf or eval_base_gguf or student_model), str(sft_gguf), dry_run=dry_run)
                if c == 1 and best_pct == 0.0:
                    best_pct = float(sft_eval["base_pct"])
            sft_pct = float(sft_eval["cand_pct"])
            _log(f"[Cycle {c}/{max_cycles}] SFT Verify: sft={sft_pct}% (baseline/best={best_pct}%)")

            active_adapter = sft_dir
            cand_gguf = sft_gguf
            eval_res = sft_eval
            forge_res = sft_forge

        if use_grpo:
            state["stage"] = "grpo"
            _write_monitor_state(state)
            grpo_dir = c_dir / "adapter_grpo"
            grpo_resume = str(sft_dir) if use_sft else (str(best_adapter) if best_adapter else None)
            _log(f"[Cycle {c}/{max_cycles}] Stage B: GRPO (resume={bool(grpo_resume)}, max_comp={max_completion_len}, beta={kl_beta})...")
            _run_trainer_stage(
                cfg, cfg_file, mode="grpo", dataset_jsonl=zpd_jsonl, out_dir=grpo_dir,
                student_model=student_model, lora_rank=lora_rank, epochs=1.0, max_steps=-1,
                max_seq_len=max_seq_len, max_completion_len=max_completion_len, kl_beta=kl_beta,
                resume_adapter=grpo_resume,
                dry_run=dry_run, log_cb=_log,
            )
            state["stage"] = "forge"
            _write_monitor_state(state)
            _log(f"[Cycle {c}/{max_cycles}] Forging GRPO checkpoint -> {quant_type} GGUF...")
            grpo_gguf = c_dir / f"{run_name}_c{c}.{quant_type}.gguf"
            grpo_forge = forge.merge_and_forge(student_model, str(grpo_dir), str(grpo_gguf), quant_type=quant_type, dry_run=dry_run)
            state["stage"] = "verify"
            _write_monitor_state(state)
            if not dry_run and grpo_forge.get("status") != "completed":
                grpo_eval = {"base_pct": best_pct, "cand_pct": 0.0, "delta_pct": -best_pct, "mode": "forge_failed"}
            else:
                _log(f"[Cycle {c}/{max_cycles}] Running GRPO verification benchmark...")
                grpo_eval = run_verification_eval(harvested["verify_path"], str(best_gguf or eval_base_gguf or student_model), str(grpo_gguf), dry_run=dry_run)
                if not use_sft and c == 1 and best_pct == 0.0:
                    best_pct = float(grpo_eval["base_pct"])
            grpo_pct = float(grpo_eval["cand_pct"])
            _log(f"[Cycle {c}/{max_cycles}] GRPO Verify: grpo={grpo_pct}% vs {'sft' if use_sft else 'best'}={sft_pct if use_sft else best_pct}%")
            if (not use_sft) or (grpo_pct >= sft_pct):
                active_adapter, cand_gguf, eval_res, forge_res = grpo_dir, grpo_gguf, grpo_eval, grpo_forge
                if cleanup_intermediates and sft_gguf.is_file():
                    sft_gguf.unlink(missing_ok=True)
            else:
                _log(f"[Cycle {c}/{max_cycles}] GRPO regressed ({grpo_pct}% < {sft_pct}%), keeping SFT checkpoint.")
                if cleanup_intermediates and grpo_gguf.is_file():
                    grpo_gguf.unlink(missing_ok=True)

        if not dry_run and forge_res.get("status") != "completed":
            gate_res = {"promoted": False, "verdict": "REJECTED (FORGE FAILED)"}
        else:
            gate_res = gate.verify_promotion({"overall_score": best_pct}, {"overall_score": eval_res["cand_pct"]})

        cand_pct = float(eval_res["cand_pct"])
        improved = gate_res["promoted"] and cand_pct >= best_pct
        if improved:
            prev_gguf, prev_adapter = best_gguf, best_adapter
            best_pct = cand_pct
            best_adapter = run_dir / "best_frozen_adapter"
            best_gguf = run_dir / f"best_frozen.{quant_type}.gguf"
            if active_adapter.exists():
                shutil.rmtree(best_adapter, ignore_errors=True)
                shutil.copytree(active_adapter, best_adapter)
            if cand_gguf.exists():
                shutil.copy2(cand_gguf, best_gguf)
                shutil.copy2(cand_gguf, run_dir / f"{model_tag}.{quant_type}.gguf")
            no_improve = 0
            freeze_action = "FROZEN_BEST"
            if cleanup_intermediates and prev_gguf and prev_gguf.exists() and prev_gguf != best_gguf:
                pass  # best_frozen overwrites in-place for minimal disk footprint
        else:
            no_improve += 1
            freeze_action = "ROLLED_BACK"

        if cleanup_intermediates:
            for p in (sft_dir, c_dir / "adapter_grpo", cand_gguf):
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                elif p.is_file():
                    p.unlink(missing_ok=True)

        yield_info = analyze_cycle_yield(eval_res.get("items") or [], train_rows)
        double_down_carryover = yield_info["double_down_items"] * 2
        state.update({
            "best_pct": best_pct,
            "best_gguf": str(best_gguf or ""),
            "last_cand_pct": cand_pct,
            "last_action": freeze_action,
            "yield_shifted_fts": yield_info["shifted_to_fts"],
            "yield_double_down": len(double_down_carryover),
        })
        _write_monitor_state(state)
        _log(f"[Cycle {c}/{max_cycles}] Verify: cand={cand_pct}% | best={best_pct}% | {freeze_action} (fts_shift={yield_info['shifted_to_fts']}, 2x={len(double_down_carryover)})")

        cycle_reports.append({
            "cycle": c,
            "harvested": harvested["total"],
            "zpd_kept": len(zpd_kept),
            "cand_pct": cand_pct,
            "best_pct": best_pct,
            "freeze_action": freeze_action,
            "gate": gate_res,
        })

        if best_pct >= target_pct:
            stop_reason = f"TARGET_REACHED ({best_pct}% >= {target_pct}%)"
            _log(f"[Recipe] {stop_reason}")
            break
        if (c == 3 or best_pct >= 55.0) and not state.get("early_checkin_emitted"):
            state["early_checkin_emitted"] = True
            state["early_checkin"] = {"cycle": c, "best_pct": best_pct, "gguf": str(best_gguf or "")}
            _write_monitor_state(state)
            _log(f"[EARLY_CHECKIN] cycle={c} best={best_pct}% gguf={best_gguf}")
        if no_improve >= patience:
            stop_reason = f"PLATEAU_STOP ({patience} cycles without improvement)"
            _log(f"[Recipe] {stop_reason}")
            break

    if cleanup_intermediates and best_gguf and best_gguf.exists() and eval_base_gguf and eval_base_gguf.exists():
        eval_base_gguf.unlink(missing_ok=True)

    state.update({"stage": "done", "status": "completed", "stop_reason": stop_reason})
    _write_monitor_state(state)
    summary = {**state, "cycles": cycle_reports}
    (run_dir / "recipe_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_recipe_preset(
    cfg_path: str,
    preset_name: str = "fluff_trim_420m",
    *,
    dry_run: bool = False,
    skip_wringer: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Runs a registered /recipe preset (e.g. fluff_trim_420m -> SFT -> GRPO -> .lora.gguf + Before/After Wringer)."""
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        else:
            print(msg)

    key = str(preset_name or "").strip().lower()
    if key not in RECIPE_PRESETS:
        raise ValueError(f"Unknown recipe preset '{preset_name}'. Available: {list(RECIPE_PRESETS.keys())}")
    preset = dict(RECIPE_PRESETS[key])

    cfg_file = Path(cfg_path)
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    station_root = cfg_file.resolve().parent
    base_dir = station_root.parent
    student_model = _resolve_hf_student(cfg, preset["base_model"])
    if not dry_run and (not student_model or not os.path.isdir(student_model)):
        raise ValueError(f"420M HF base directory missing: '{student_model}'")

    raw_base_gguf = str((cfg.get("models") or {}).get("fluff_trim_base_gguf") or preset["base_gguf"])
    base_gguf_p = Path(raw_base_gguf)
    if not base_gguf_p.is_absolute():
        base_gguf_p = base_dir / base_gguf_p

    raw_lora_out = str((cfg.get("models") or {}).get("fluff_trim_lora") or f"Training Station/GGUForge/{key}/{key}.lora.gguf")
    final_lora_p = Path(raw_lora_out)
    if not final_lora_p.is_absolute():
        final_lora_p = base_dir / final_lora_p

    run_name = f"{key}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    run_dir = ensure_run_dir(run_name)
    dataset_dir = run_dir / "dataset"
    sft_dir = run_dir / "adapter_sft"
    grpo_dir = run_dir / "adapter_grpo"
    cand_lora_p = run_dir / f"{key}.lora.gguf"

    state: Dict[str, Any] = {
        "preset": key,
        "run_name": run_name,
        "run_dir": str(run_dir),
        "model": student_model,
        "base_gguf": str(base_gguf_p),
        "save_layernorms": False,
        "reward_profile": preset["reward_profile"],
        "stage": "harvest",
        "status": "running",
        "dry_run": dry_run,
    }
    _write_monitor_state(state)

    from harvesters.fluff_trim_harvester import harvest_fluff_trim_pairs
    harvested = harvest_fluff_trim_pairs(
        cfg_path=str(cfg_file),
        output_dir=str(dataset_dir),
        max_pairs=int(preset.get("max_pairs", 120)),
    )
    _log(f"[Preset {key}] Harvested {harvested['total']} pairs ({harvested['sources']})")

    baseline_report: Dict[str, Any] = {"overall_score": 0.0, "levels": {}, "thought_leaks": 0}
    candidate_report: Dict[str, Any] = {"overall_score": 0.0, "levels": {}, "thought_leaks": 0}
    gate = WringerGate()
    forge = GgufForge(config_path=str(cfg_file))

    if not dry_run and not skip_wringer and base_gguf_p.is_file():
        state["stage"] = "wringer_baseline"
        _write_monitor_state(state)
        from benchmarks.wringer.Wringer import WringerFramework
        judge_p = str((cfg.get("models") or {}).get("judge_model") or "")
        wf = WringerFramework(judge_model_path=judge_p if os.path.exists(judge_p) else None)
        _log(f"[Preset {key}] Running BEFORE Wringer erosion baseline on {base_gguf_p.name}...")
        baseline_report = wf.run_fluff_erosion_pass(str(base_gguf_p), non_interactive=True)

    # Stage A: SFT (save_layernorms MUST be False for 420M)
    state["stage"] = "sft"
    _write_monitor_state(state)
    _run_trainer_stage(
        cfg, cfg_file,
        mode="sft",
        dataset_jsonl=Path(harvested["train_path"]),
        out_dir=sft_dir,
        student_model=student_model,
        lora_rank=int(preset["lora_rank"]),
        epochs=float(preset["sft_epochs"]),
        max_steps=-1,
        max_seq_len=int(preset["max_seq_len"]),
        max_completion_len=int(preset["max_completion_len"]),
        kl_beta=float(preset["kl_beta"]),
        lr_override=float(preset["sft_lr"]),
        save_layernorms=False,
        reward_profile=str(preset["reward_profile"]),
        resume_adapter=None,
        dry_run=dry_run,
        log_cb=_log,
    )

    # Stage B: GRPO with fluff_trim reward (save_layernorms=False)
    state["stage"] = "grpo"
    _write_monitor_state(state)
    _run_trainer_stage(
        cfg, cfg_file,
        mode="grpo",
        dataset_jsonl=Path(harvested["train_path"]),
        out_dir=grpo_dir,
        student_model=student_model,
        lora_rank=int(preset["lora_rank"]),
        epochs=1.0,
        max_steps=int(preset["grpo_steps"]),
        max_seq_len=int(preset["max_seq_len"]),
        max_completion_len=int(preset["max_completion_len"]),
        kl_beta=float(preset["kl_beta"]),
        lr_override=float(preset["grpo_lr"]),
        save_layernorms=False,
        reward_profile=str(preset["reward_profile"]),
        resume_adapter=str(sft_dir),
        dry_run=dry_run,
        log_cb=_log,
    )

    lora_scale = float(preset.get("lora_scale", 1.0))
    sft_lora_p = run_dir / f"{key}_sft.lora.gguf"

    # Stage C: Standalone .lora.gguf export (NEVER merge_and_unload on 420M)
    state["stage"] = "forge_lora_gguf"
    _write_monitor_state(state)
    selected_lora_p = cand_lora_p
    if dry_run:
        forge_ok = True
        cand_lora_p.with_suffix(".forge_manifest.json").write_text(
            json.dumps({
                "export_mode": "lora_gguf",
                "base_model": student_model,
                "adapter_dir": str(grpo_dir),
                "output_lora_gguf": str(cand_lora_p),
                "save_layernorms": False,
                "merge_and_unload": False,
                "dry_run": True,
            }, indent=2),
            encoding="utf-8",
        )
    else:
        forge_ok = forge.forge_lora_gguf(str(grpo_dir), str(cand_lora_p), base_model=student_model)
        if sft_dir.is_dir():
            forge.forge_lora_gguf(str(sft_dir), str(sft_lora_p), base_model=student_model)

    if not forge_ok:
        gate_res = {"promoted": False, "verdict": "REJECTED (LORA_GGUF FORGE FAILED)"}
    elif not dry_run and not skip_wringer and base_gguf_p.is_file():
        state["stage"] = "wringer_candidate"
        _write_monitor_state(state)
        from benchmarks.wringer.Wringer import WringerFramework
        judge_p = str((cfg.get("models") or {}).get("judge_model") or "")
        wf = WringerFramework(judge_model_path=judge_p if os.path.exists(judge_p) else None)
        _log(f"[Preset {key}] Running AFTER Wringer erosion gate with {cand_lora_p.name} (scale={lora_scale})...")
        candidate_report = wf.run_fluff_erosion_pass(
            str(base_gguf_p),
            lora_path=str(cand_lora_p),
            lora_scale=lora_scale,
            non_interactive=True,
        )
        gate_res = gate.verify_promotion(baseline_report, candidate_report)
        if not gate_res.get("promoted") and sft_lora_p.is_file():
            _log(f"[Preset {key}] GRPO gate rejected ({gate_res.get('verdict')}); testing SFT fallback {sft_lora_p.name}...")
            sft_report = wf.run_fluff_erosion_pass(
                str(base_gguf_p),
                lora_path=str(sft_lora_p),
                lora_scale=lora_scale,
                non_interactive=True,
            )
            sft_gate = gate.verify_promotion(baseline_report, sft_report)
            if sft_gate.get("promoted"):
                selected_lora_p = sft_lora_p
                candidate_report = sft_report
                gate_res = sft_gate
                _log(f"[Preset {key}] SFT checkpoint passed erosion gate -> selected {sft_lora_p.name}")
    else:
        gate_res = gate.verify_promotion(baseline_report, candidate_report)

    if not dry_run and gate_res.get("promoted") and selected_lora_p.is_file():
        final_lora_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(selected_lora_p, final_lora_p)
        _log(f"[Preset {key}] PROMOTED LoRA -> {final_lora_p}")
    elif not dry_run:
        _log(f"[Preset {key}] {gate_res.get('verdict')} - adapter NOT promoted to {final_lora_p}")

    state.update({
        "stage": "done",
        "status": "completed" if (dry_run or gate_res.get("promoted")) else "rejected",
        "lora_gguf": str(final_lora_p if gate_res.get("promoted") and final_lora_p.is_file() else selected_lora_p),
        "harvested": harvested,
        "baseline": baseline_report,
        "candidate": candidate_report,
        "gate": gate_res,
    })
    _write_monitor_state(state)
    (run_dir / "preset_summary.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state
