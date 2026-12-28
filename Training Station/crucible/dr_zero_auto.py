import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from crucible.proposer_agent import ProposerAgent
from crucible.solver_rollout import SolverRollout
from crucible.style_transplanter import StyleTransplanter
from crucible.wringer_gate import WringerGate
from crucible.pipeline_wizards import ensure_run_dir, harvest_qa_pairs, run_verification_eval
from trainers.dense_qlora_grpo import run_dense_training
from trainers.gguf_forge import GgufForge


def _resolve_hf_student(cfg: Dict[str, Any], requested: str) -> str:
    models_cfg = cfg.get("models") or {}
    sf_map = models_cfg.get("safetensors_sources") or {}
    st_map = models_cfg.get("students") or {}
    cand = str(requested or "").strip()
    if cand in sf_map:
        return str(sf_map[cand])
    cand_low = cand.lower()
    if not cand_low.endswith(".gguf"):
        for k, v in sf_map.items():
            if cand_low in k.lower() or k.lower() in cand_low:
                return str(v)
    if cand in st_map:
        mapped = str(st_map[cand])
        if mapped.lower().endswith(".gguf") and cand in sf_map:
            return str(sf_map[cand])
        if mapped.lower().endswith(".gguf") and "420m" in cand_low:
            for k, v in sf_map.items():
                if "420m" in k.lower():
                    return str(v)
        cand = mapped
    if not cand:
        if isinstance(sf_map, dict) and sf_map:
            return str(next(iter(sf_map.values())))
        if isinstance(st_map, dict) and st_map:
            return str(next(iter(st_map.values())))
        if isinstance(st_map, list) and st_map:
            return str(st_map[0])
    return cand


def run_automated_dr_zero(
    cfg_path: str,
    *,
    domain: str = "general",
    source_path: str = "",
    base_model: str = "",
    cycles: int = 1,
    min_zpd: float = 2.0,
    max_zpd: float = 8.0,
    quant_type: str = "Q6_K",
    max_steps: int = -1,
    max_pairs: Optional[int] = None,
    epochs: Optional[float] = None,
    lora_rank: Optional[int] = None,
    dry_run: bool = True,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Automated 1-click Dr. Zero Crucible loop: Harvest -> Propose -> Rollout/Isolate -> Transplant/ZPD -> Train/Forge -> Gate."""
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    cfg_file = Path(cfg_path)
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    models_cfg = cfg.get("models") or {}
    train_cfg = cfg.get("training") or {}
    teacher_model = str(models_cfg.get("teacher_proposer") or "")
    student_model = _resolve_hf_student(cfg, base_model)
    if not dry_run and (not student_model or student_model.lower().endswith(".gguf")):
        raise ValueError(f"Live QLoRA requires an HF safetensors model directory (got '{student_model}'). Select a key/path from safetensors_sources.")

    model_tag = Path(student_model).name or "model"
    run_name = f"dr_zero_{domain}_{model_tag}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    run_dir = ensure_run_dir(run_name)
    _log(f"[Dr. Zero] Run dir: {run_dir} | Student: {student_model}")

    proposer = ProposerAgent(teacher_model)
    solver = SolverRollout(student_model)
    gate = WringerGate(min_zpd=min_zpd, max_zpd=max_zpd)
    forge = GgufForge(config_path=str(cfg_file))

    st_map = models_cfg.get("students") or {}
    base_eval_gguf = student_model
    if isinstance(st_map, dict) and base_model in st_map and str(st_map[base_model]).lower().endswith(".gguf"):
        base_eval_gguf = str(st_map[base_model])

    cycle_reports: List[Dict[str, Any]] = []
    for c in range(1, max(1, cycles) + 1):
        c_dir = run_dir / f"cycle_{c}"
        c_dir.mkdir(parents=True, exist_ok=True)
        _log(f"[Cycle {c}/{cycles}] Stage 1: Seed Harvest...")
        raw_sp = str(source_path or "").strip()
        if raw_sp and Path(raw_sp).exists():
            sources = [raw_sp]
        else:
            sources = [s.strip() for s in raw_sp.replace(";", ",").split(",") if s.strip()]
        dirs_cfg = cfg.get("directories") or {}
        guides_dir = str(dirs_cfg.get("user_guides_dir") or dirs_cfg.get("game_guides") or "")
        effective_pairs = int(max_pairs) if max_pairs is not None and int(max_pairs) > 0 else min(72, 24 * max(1, len(sources)))
        harvested = harvest_qa_pairs(
            sources,
            domain,
            c_dir,
            max_pairs=effective_pairs,
            use_llm=not dry_run and bool(teacher_model),
            teacher_model=teacher_model,
            verify_ratio=0.25,
            game_guides_dir=guides_dir or None,
        )
        _log(f"[Cycle {c}/{cycles}] Harvested {harvested['total']} pairs ({harvested['train_count']} train / {harvested['verify_count']} verify).")

        _log(f"[Cycle {c}/{cycles}] Stage 2: Propose + Rollout + Thought Isolation...")
        train_lines = Path(harvested["train_path"]).read_text(encoding="utf-8").splitlines()
        train_rows = [json.loads(ln) for ln in train_lines if ln.strip()]
        llm_props: List[Dict[str, Any]] = []
        if not dry_run and teacher_model and train_rows:
            seed_recs = [{"content": f"{r['prompt']} {r['response']}", "source": r.get("id", "seed")} for r in train_rows]
            llm_props = proposer.generate_proposals_with_llm(seed_recs, domain=domain, max_proposals=len(train_rows))

        rollouts: List[Dict[str, Any]] = []
        for idx, row in enumerate(train_rows):
            prop = llm_props[idx] if idx < len(llm_props) else None
            if prop is None:
                off = proposer.generate_proposals_offline([{"content": f"{row['prompt']} {row['response']}", "source": row.get("id", "seed")}], domain=domain)
                prop = off[0] if off else {"prompt": row["prompt"], "complexity_depth": 3}
            prop_prompt = prop["prompt"]
            rec = solver.format_rollout_record(prop_prompt, str(row.get("response") or ""))
            if row.get("thought"):
                rec["thought"] = str(row["thought"])
                rec["has_reasoning"] = True
            # Use proposer complexity_depth in [1..5] mapped onto [min_zpd..max_zpd], else mid-band 5.0
            if idx < len(llm_props) and prop.get("complexity_depth") is not None:
                depth = float(prop.get("complexity_depth") or 3.0)
                rec["zpd_score"] = round(min_zpd + ((depth - 1.0) / 4.0) * max(1.0, (max_zpd - min_zpd)), 2)
            elif "zpd_score" in row and isinstance(row["zpd_score"], (int, float)):
                rec["zpd_score"] = float(row["zpd_score"])
            else:
                rec["zpd_score"] = round((min_zpd + max_zpd) / 2.0, 2)
            rollouts.append(rec)

        _log(f"[Cycle {c}/{cycles}] Stage 3: Style Transplant + ZPD Filter [{min_zpd}, {max_zpd}]...")
        zpd_kept = gate.filter_zpd_candidates(rollouts)
        if not zpd_kept:
            zpd_kept = rollouts

        zpd_jsonl = c_dir / "zpd_train.jsonl"
        zpd_jsonl.write_text(
            "\n".join(json.dumps({"prompt": r["prompt"], "response": r["response"], "zpd_score": r["zpd_score"]}, ensure_ascii=False) for r in zpd_kept) + "\n",
            encoding="utf-8",
        )
        _log(f"[Cycle {c}/{cycles}] Kept {len(zpd_kept)}/{len(rollouts)} ZPD-filtered records.")

        _log(f"[Cycle {c}/{cycles}] Stage 4: Train QLoRA & Forge GGUF ({quant_type})...")
        adapter_dir = c_dir / "adapter"
        unsloth_py = str((cfg.get("runtimes") or {}).get("unsloth_python") or "")
        eff_rank = int(lora_rank) if lora_rank is not None and int(lora_rank) > 0 else int(train_cfg.get("lora_rank", 16))
        eff_epochs = float(epochs) if epochs is not None and float(epochs) > 0 else float(train_cfg.get("epochs", 1.0))
        if not dry_run and unsloth_py and os.path.exists(unsloth_py):
            trainer_script = str(Path(__file__).resolve().parent.parent / "trainers" / "dense_qlora_grpo.py")
            cmd = [
                unsloth_py, trainer_script,
                "--config", str(cfg_file),
                "--dataset", str(zpd_jsonl),
                "--output", str(adapter_dir),
                "--base-model", student_model,
                "--mode", "sft",
                "--lora-rank", str(eff_rank),
                "--lora-alpha", str(int(train_cfg.get("lora_alpha", 32))),
                "--lora-dropout", str(float(train_cfg.get("lora_dropout", 0.0))),
                "--lr", str(float(train_cfg.get("learning_rate", 2e-4))),
                "--epochs", str(eff_epochs),
                "--max-steps", str(max_steps),
                "--batch-size", str(int(train_cfg.get("batch_size", 1))),
                "--grad-accum", str(int(train_cfg.get("gradient_accumulation_steps", 4))),
                "--max-seq-len", str(int(train_cfg.get("max_seq_length", 2048))),
                "--load-in-4bit", str(bool(train_cfg.get("load_in_4bit", True))).lower(),
                "--grad-ckpt", "true",
            ]
            sub_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=sub_env)
            if proc.stdout:
                _log(proc.stdout.strip())
            if proc.returncode != 0:
                raise RuntimeError(f"Training failed (exit {proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")
            manifest_p = adapter_dir / "train_manifest.json"
            train_res = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {"status": "completed"}
        else:
            train_res = run_dense_training(
                str(cfg_file),
                str(zpd_jsonl),
                str(adapter_dir),
                base_model=student_model,
                mode="sft",
                lora_rank=eff_rank,
                lora_alpha=int(train_cfg.get("lora_alpha", 32)),
                lora_dropout=float(train_cfg.get("lora_dropout", 0.0)),
                learning_rate=float(train_cfg.get("learning_rate", 2e-4)),
                epochs=eff_epochs,
                max_steps=max_steps,
                batch_size=int(train_cfg.get("batch_size", 1)),
                grad_accum=int(train_cfg.get("gradient_accumulation_steps", 4)),
                max_seq_len=int(train_cfg.get("max_seq_length", 2048)),
                load_in_4bit=bool(train_cfg.get("load_in_4bit", True)),
                dry_run=dry_run,
            )

        out_gguf = c_dir / f"{run_name}_c{c}.{quant_type}.gguf"
        forge_res = forge.merge_and_forge(
            student_model,
            str(adapter_dir),
            str(out_gguf),
            quant_type=quant_type,
            dry_run=dry_run,
        )

        _log(f"[Cycle {c}/{cycles}] Stage 5: Wringer Promotion Gate...")
        if not dry_run and forge_res.get("status") != "completed":
            eval_res = {"mode": "forge_failed", "count": 0, "base_pct": 0.0, "cand_pct": 0.0, "delta_pct": 0.0, "items": [], "weak_items": [], "suggestions": [f"Forge failed ({forge_res.get('status')}); skipped live GGUF gate."]}
            gate_res = {"baseline_score": 0.0, "candidate_score": 0.0, "delta": 0.0, "promoted": False, "verdict": "REJECTED (FORGE FAILED)"}
        else:
            eval_res = run_verification_eval(
                harvested["verify_path"],
                base_eval_gguf,
                str(out_gguf),
                dry_run=dry_run,
            )
            gate_res = gate.verify_promotion(
                {"overall_score": eval_res["base_pct"]},
                {"overall_score": eval_res["cand_pct"]},
            )
        _log(f"[Cycle {c}/{cycles}] Gate: base={eval_res['base_pct']}% -> cand={eval_res['cand_pct']}% (delta={eval_res['delta_pct']}%) | promoted={gate_res['promoted']}")

        cycle_reports.append({
            "cycle": c,
            "harvested": harvested["total"],
            "zpd_kept": len(zpd_kept),
            "train": train_res.get("status"),
            "forge": forge_res.get("status"),
            "output_gguf": str(out_gguf),
            "eval": eval_res,
            "gate": gate_res,
        })

    summary = {
        "run_dir": str(run_dir),
        "domain": domain,
        "student_model": student_model,
        "quant_type": quant_type,
        "dry_run": dry_run,
        "cycles": cycle_reports,
    }
    (run_dir / "dr_zero_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_automated_dr_zero_batch(
    cfg_path: str,
    *,
    models: List[str],
    sources: List[Tuple[str, str]],
    cycles: int = 1,
    min_zpd: float = 2.0,
    max_zpd: float = 8.0,
    quant_type: str = "Q6_K",
    max_steps: int = -1,
    max_pairs: Optional[int] = None,
    epochs: Optional[float] = None,
    lora_rank: Optional[int] = None,
    dry_run: bool = True,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Run Automated Dr. Zero across multiple (model x domain/source) pairs sequentially."""
    results: List[Dict[str, Any]] = []
    for m in models:
        for dom, src in sources:
            if log_cb:
                log_cb(f"\n=== Batch Run: model={m} | domain={dom} | source={src} ===")
            try:
                res = run_automated_dr_zero(
                    cfg_path,
                    domain=dom,
                    source_path=src,
                    base_model=m,
                    cycles=cycles,
                    min_zpd=min_zpd,
                    max_zpd=max_zpd,
                    quant_type=quant_type,
                    max_steps=max_steps,
                    max_pairs=max_pairs,
                    epochs=epochs,
                    lora_rank=lora_rank,
                    dry_run=dry_run,
                    log_cb=log_cb,
                )
                results.append({"model": m, "domain": dom, "source": src, "status": "ok", "summary": res})
            except Exception as exc:
                results.append({"model": m, "domain": dom, "source": src, "status": f"error: {exc}"})
    return {"total": len(results), "dry_run": dry_run, "runs": results}
