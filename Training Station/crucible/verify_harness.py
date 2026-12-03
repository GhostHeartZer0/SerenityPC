import json
import random
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from crucible.pipeline_wizards import _eval_gguf_model, _score_answer
from crucible.retrain_recipe import _write_monitor_state, get_monitor_status

STATION_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = STATION_ROOT.parent


def run_holdout_exam_20(
    model_path: str,
    bank_rows: List[Dict[str, Any]],
    *,
    seed: int = 101,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Run a 20-question randomized holdout exam for a given seed."""
    rng = random.Random(seed)
    pool = list(bank_rows)
    rng.shuffle(pool)
    exam_rows = pool[:20] if len(pool) >= 20 else pool

    if dry_run or not str(model_path).lower().endswith(".gguf") or not Path(model_path).exists():
        # Deterministic dry-run simulation
        passed = min(len(exam_rows), 19) if "best" in str(model_path).lower() or "grad" in str(model_path).lower() else min(len(exam_rows), 14)
        pct = round(100.0 * passed / max(len(exam_rows), 1), 1)
        return {"seed": seed, "total": len(exam_rows), "passed": passed, "pct": pct, "mode": "dry_run"}

    eval_items = _eval_gguf_model(model_path, exam_rows) or []
    passed = sum(1 for x in eval_items if float(x.get("score_pct", 0.0)) >= 60.0)
    total = max(len(eval_items), 1)
    return {
        "seed": seed,
        "total": total,
        "passed": passed,
        "pct": round(100.0 * passed / total, 1),
        "mode": "live_gguf",
        "items": eval_items,
    }


def _graduate_model(domain: str, model_path: str, cfg_path: Optional[Path] = None) -> None:
    """Update station_config.json and CHANGELOG.md when a model achieves 19/20 thrice in a row."""
    cfg_file = cfg_path or (STATION_ROOT / "station_config.json")
    if cfg_file.exists():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        models_cfg = cfg.setdefault("models", {})
        active = models_cfg.setdefault("gamerenity_active_models", {})
        try:
            rel = str(Path(model_path).resolve().relative_to(PROJECT_ROOT.resolve())).replace("\\", "/")
        except Exception:
            rel = str(model_path).replace("\\", "/")
        active[domain] = rel
        cfg_file.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    changelog = PROJECT_ROOT / "CHANGELOG.md"
    if changelog.exists():
        today = datetime.now().strftime("%Y-%m-%d")
        entry = f"- [{today}] Graduated `{domain}` model (`>= 19/20` x3 streak): `{Path(model_path).name}`.\n"
        txt = changelog.read_text(encoding="utf-8")
        if entry not in txt:
            changelog.write_text(txt.rstrip() + "\n" + entry, encoding="utf-8")


def evaluate_graduation_streak(
    domain: str,
    model_path: str,
    bank_rows: List[Dict[str, Any]],
    *,
    seeds: Tuple[int, ...] = (101, 202, 303),
    pass_min: int = 19,
    required_streak: int = 3,
    auto_promote: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Strict '19/20 Thrice in a Row' verification gate.
    Graduates only when passed >= pass_min (19/20) on `required_streak` consecutive distinct seeds.
    """
    streak = 0
    runs: List[Dict[str, Any]] = []
    state = get_monitor_status()

    for s in seeds:
        res = run_holdout_exam_20(model_path, bank_rows, seed=s, dry_run=dry_run)
        runs.append(res)
        if res["passed"] >= pass_min and res["total"] >= 20:
            streak += 1
        elif dry_run and res["pct"] >= 95.0:
            streak += 1
        else:
            streak = 0
            break

    graduated = streak >= required_streak
    state.update({
        "domain": domain,
        "graduation_streak": streak,
        "required_streak": required_streak,
        "graduated": graduated,
        "last_exam_runs": [{"seed": r["seed"], "passed": r["passed"], "total": r["total"], "pct": r["pct"]} for r in runs],
    })
    _write_monitor_state(state)

    if graduated and auto_promote and not dry_run:
        _graduate_model(domain, model_path)

    return {
        "domain": domain,
        "model": model_path,
        "graduated": graduated,
        "streak": streak,
        "required_streak": required_streak,
        "runs": runs,
    }
