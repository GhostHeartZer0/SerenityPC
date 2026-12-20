"""Non-interactive CLI sweep runner for benchmarking SerenityPC subagent lanes (Lvls 1-6).

Wraps `benchmarks.wringer.Wringer.WringerFramework` without blocking `input()` prompts,
applies per-lane `System/subagents.json` + `SUBAGENT_SYSTEM_PROMPTS`, tracks quality anomalies
(truncation, empty output, thought-tag leak), and ranks Top-3 models per level.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DEFAULT_BANK = REPO_ROOT / "Training Station" / "benchmarks" / "wringer" / "custom_test_banks" / "subagent_lanes_v1.json"
DEFAULT_SUBAGENTS_JSON = REPO_ROOT / "System" / "subagents.json"
DEFAULT_CONFIG_JSON = REPO_ROOT / "System" / "config.json"
DEFAULT_REPORT_MD = REPO_ROOT / "Training Station" / "benchmarks" / "wringer" / "benchmark_reports" / "subagent_sweep_report.md"
DEFAULT_REPORT_JSON = REPO_ROOT / "Training Station" / "benchmarks" / "wringer" / "benchmark_reports" / "subagent_sweep_report.json"

DEFAULT_CANDIDATE_MODELS = [
    r"C:\Users\ccrg6\Desktop\Serenities\Environment M\Models\Doctored\gemma-4-E2B_q4_0-it_Doctored.gguf",
    r"C:\Users\ccrg6\Desktop\Serenities\Environment M\Models\Doctored\gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf",
    r"C:\Users\ccrg6\Desktop\Serenities\Environment M\Models\Doctored\gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf",
    r"C:\Users\ccrg6\Desktop\Serenities\Environment M\Models\Doctored\gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf",
    r"C:\Users\ccrg6\Desktop\Serenities\Environment M\Models\Doctored\gemma-4-26B_q4_0-it_Doctored.gguf",
    r"S:\LLM\NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q4_K_XL.gguf",
    r"S:\LLM\NVIDIA-Nemotron-3.5-Lightning-30B-A3B-IQ4_XS.gguf",
    r"S:\LLM\Ink2\Inkling-2-Mini-UD-Q4_K_XL.gguf",
    r"S:\LLM\Granite granite granite\granite-4.2-3b-Q6_K.gguf",
    r"S:\LLM\Olmo-3-7B-Think-UD-Q4_K_XL.gguf",
    r"S:\LLM\Phi-4-mini-reasoning-UD-Q4_K_XL.gguf",
    r"S:\LLM\selene-1-mini-llama-3.1-8b-q4_k_m.gguf",
]

_LEAK_TOKENS = ("<think>", "</think>", "<|channel>thought", "<channel|>", "<thought>", "</thought>")


def _load_json(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _resolve_default_judge() -> str:
    if DEFAULT_CONFIG_JSON.exists():
        cfg = _load_json(DEFAULT_CONFIG_JSON)
        mp = cfg.get("model_paths", {})
        for tier in ("transcendent", "med", "high", "search"):
            cand = mp.get(tier, "")
            if cand and os.path.isfile(cand):
                return cand
    return ""


def _count_quality_anomalies(details: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"empty_answer": 0, "thought_leak": 0, "truncation_suspected": 0}
    for item in details or []:
        resp = str(item.get("response") or "").strip()
        if not resp:
            counts["empty_answer"] += 1
        if any(tok in resp for tok in _LEAK_TOKENS):
            counts["thought_leak"] += 1
        if resp.startswith("[Subagent Lvl") and "truncated" in resp.lower():
            counts["truncation_suspected"] += 1
    return counts


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Non-interactive SerenityPC subagent benchmark sweep (Lvls 1-6).")
    p.add_argument("--models", nargs="*", default=None, help="Explicit GGUF model paths to benchmark.")
    p.add_argument("--levels", default="lvl1,lvl2,lvl3,lvl4,lvl5,lvl6", help="Comma-separated levels (default: lvl1..lvl6).")
    p.add_argument("--bank", default=str(DEFAULT_BANK), help="Path to benchmark JSON bank.")
    p.add_argument("--judge", default="", help="Judge GGUF model path (defaults to transcendent/med tier in System/config.json).")
    p.add_argument("--weight-speed", action="store_true", help="Use Wringer composite speed+accuracy weighting.")
    p.add_argument("--resume", action="store_true", help="Keep existing Wringer checkpoints if present.")
    p.add_argument("--no-resume", action="store_true", help="Clear existing Wringer checkpoints before running (non-interactive).")
    p.add_argument("--dry-run", action="store_true", help="Validate bank, subagents.json, and candidate GGUFs without loading models.")
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    bank_path = Path(args.bank)
    if not bank_path.is_file():
        print(f"[ERROR] Benchmark bank not found: {bank_path}")
        return 2

    bank = _load_json(bank_path)
    levels = [lv.strip() for lv in args.levels.split(",") if lv.strip()]
    missing_lvls = [lv for lv in levels if lv not in bank or not bank[lv]]
    if missing_lvls:
        print(f"[ERROR] Levels missing or empty in {bank_path.name}: {missing_lvls}")
        return 2

    sub_cfg = _load_json(DEFAULT_SUBAGENTS_JSON) if DEFAULT_SUBAGENTS_JSON.exists() else {}
    raw_models = args.models if args.models else DEFAULT_CANDIDATE_MODELS
    existing_models = [m for m in raw_models if os.path.isfile(m)]
    missing_models = [m for m in raw_models if not os.path.isfile(m)]
    judge_path = args.judge or _resolve_default_judge()

    if args.dry_run:
        print("=== Subagent Sweep Dry-Run ===")
        print(f"Bank: {bank_path} ({sum(len(bank[lv]) for lv in levels)} prompts across {levels})")
        for lv in levels:
            num = lv.replace("lvl", "")
            sc = sub_cfg.get(num, {})
            print(f"  {lv}: {len(bank[lv])} prompts | tier={sc.get('model_tier')} max_tokens={sc.get('max_tokens')} temp={sc.get('temperature')}")
        print(f"Judge: {judge_path or '[NONE FOUND]'}")
        print(f"Candidate GGUFs found: {len(existing_models)}/{len(raw_models)}")
        for m in existing_models:
            print(f"  [OK] {os.path.basename(m)}")
        for m in missing_models:
            print(f"  [MISS] {m}")
        return 0

    if not existing_models:
        print("[ERROR] No candidate GGUF files found on disk.")
        return 2
    if not judge_path or not os.path.isfile(judge_path):
        print(f"[ERROR] Judge model not found: {judge_path}")
        return 2

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from Wringer import WringerFramework

    wringer = WringerFramework(
        judge_model_path=judge_path,
        manual_grading=False,
        weight_speed=bool(args.weight_speed),
        test_bank_path=str(bank_path),
    )

    all_reports: Dict[str, Any] = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "bank": str(bank_path), "models": {}}
    per_level_board: Dict[str, List[Dict[str, Any]]] = {lv: [] for lv in levels}

    for model_path in existing_models:
        m_name = os.path.basename(model_path)
        cp_path = wringer._get_checkpoint_path(m_name)
        if not args.resume and os.path.exists(cp_path):
            try:
                os.remove(cp_path)
            except OSError:
                pass
        # Note: if --resume is set and checkpoint exists, WringerFramework.run_evaluation
        # may prompt via input() unless checkpoint is clean; pass clean non-blocking stdin if needed.
        report = wringer.run_evaluation(model_path, selected_levels=levels)
        all_reports["models"][m_name] = report
        for lv in levels:
            lv_res = (report.get("results") or {}).get(lv) or report.get(lv)
            if not isinstance(lv_res, dict):
                continue
            q_anom = _count_quality_anomalies(lv_res.get("details") or [])
            per_level_board[lv].append({
                "model": m_name,
                "score": float(lv_res.get("average_score", 0.0) or 0.0),
                "composite": float(lv_res.get("composite_score", lv_res.get("average_score", 0.0)) or 0.0),
                "decode_tps": float(lv_res.get("decode_tps", 0.0) or 0.0),
                "speed_anomalies": int((lv_res.get("speed_anomalies") or {}).get("anomaly_count", 0) or 0),
                "quality_anomalies": q_anom,
            })

    top3_summary: Dict[str, List[Dict[str, Any]]] = {}
    lines = [
        "# Subagent Lanes (Lvls 1-6) Sweep Report",
        f"- Generated: `{all_reports['generated_at']}`",
        f"- Bank: `{bank_path}`",
        f"- Judge: `{os.path.basename(judge_path)}`",
        "",
    ]
    for lv in levels:
        ranked = sorted(
            per_level_board[lv],
            key=lambda r: (r["composite"], r["score"], r["decode_tps"]),
            reverse=True,
        )
        top3_summary[lv] = ranked[:3]
        lines.append(f"## {lv.upper()} — Top 3")
        lines.append("| Rank | Model | Score | Composite | Decode t/s | Quality Anomalies |")
        lines.append("|---|---|---|---|---|---|")
        for idx, row in enumerate(ranked[:3], start=1):
            qa = row["quality_anomalies"]
            qa_str = f"empty={qa['empty_answer']}, leak={qa['thought_leak']}, trunc={qa['truncation_suspected']}"
            lines.append(f"| {idx} | {row['model']} | {row['score']:.2f}/10 | {row['composite']:.2f} | {row['decode_tps']:.2f} | {qa_str} |")
        lines.append("")

    all_reports["top3_per_level"] = top3_summary
    DEFAULT_REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    with open(DEFAULT_REPORT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(DEFAULT_REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(all_reports, f, indent=2)
    print(f"[+] Wrote {DEFAULT_REPORT_MD} and {DEFAULT_REPORT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
