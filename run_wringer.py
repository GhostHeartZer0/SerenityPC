import sys
import os
import json
import importlib
from pathlib import Path

# LES011 Night 1 (2026-12-27): keep UTF-8 stdout even under redirected cp1252 handles
# (previous baseline run crashed on a checkmark after lvl1 checkpoint save).
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Add Training Station to sys.path so we can import modules from it
# Current working directory is the root of the project
project_root = Path().resolve()
training_station_dir = project_root / "Training Station"
if str(training_station_dir) not in sys.path:
    sys.path.append(str(training_station_dir))

try:
    WringerFramework = importlib.import_module("benchmarks.wringer.Wringer").WringerFramework
except ImportError as e:
    print(f"Error importing WringerFramework: {e}")
    print("Current sys.path:", sys.path)
    sys.exit(1)

def main():
    # LES011 Night 1 addendum (2026-12-27): CLI-driven so operator can run A/B passes
    # without me touching VRAM. Usage:
    #   python run_wringer.py [model_gguf_path] [levels]
    #     model_gguf_path : absolute path OR project-root-relative path to a .gguf.
    #                       default = NVIDIA-Nemotron-3.5-Bolt-E4B (Night 1 baseline).
    #     levels          : comma-separated (e.g. "lvl1,carwash") or "all" (default all).
    argv_levels = None
    argv_model = None
    if len(sys.argv) >= 2:
        candidate = sys.argv[1]
        argv_model = candidate if os.path.isabs(candidate) else str(project_root / candidate)
    if len(sys.argv) >= 3:
        lv = sys.argv[2].strip().lower()
        argv_levels = None if lv in ("all", "*", "") else [s.strip() for s in lv.split(",") if s.strip()]

    # Default: the Bolt-E4B baseline model (Night 1 reference pass).
    model_rel_path = r"Models\NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q4_K_XL.gguf"
    model_abs_path = argv_model or str(project_root / model_rel_path)

    # levels: None => all levels (full report/charts); list => subset.
    levels = argv_levels

    if not os.path.exists(model_abs_path):
        print(f"Error: Model file not found at {model_abs_path}")
        sys.exit(1)

    print(f"[*] Initializing WringerFramework...")
    # Using default settings: manual_grading=False, weight_speed=False, auto_open_charts=False
    # LES011 Night 1: judge = config 'fast' tier (gemma-4-E4B heretic). Bigger judges
    # (26B/35B tiers) are infeasible under current RAM headroom. Same judge must be used
    # for all A/B comparisons; regrade_report() can re-calibrate later if needed.
    _cfg_path = project_root / "System" / "config.json"
    _judge_path = None
    try:
        with open(_cfg_path, "r", encoding="utf-8") as _f:
            _judge_path = json.load(_f).get("model_paths", {}).get("fast", "") or None
        if _judge_path and not os.path.isfile(_judge_path):
            print(f"[WARN] Judge path missing on disk, falling back to none: {_judge_path}")
            _judge_path = None
    except Exception as _e:
        print(f"[WARN] Could not resolve judge from config: {_e}")
    # LES011 Night 1 addendum: env override lets operators pin a judge per run
    # (e.g. 12B search tier for cross-model judging) without editing config.json.
    _env_judge = os.environ.get("WRINGER_JUDGE", "").strip()
    if _env_judge:
        if os.path.isfile(_env_judge):
            _judge_path = _env_judge
        else:
            print(f"[WARN] WRINGER_JUDGE path missing on disk, ignored: {_env_judge}")
    print(f"Judge model: {_judge_path or '[NONE - default 5.0 scores, NOT baseline-grade]'}")
    wringer = WringerFramework(judge_model_path=_judge_path)

    print(f"[*] Starting Wringer pass on model: {os.path.basename(model_abs_path)}")
    print(f"[*] Target levels: {levels}")
    
    try:
        results = wringer.run_evaluation(model_abs_path, selected_levels=levels, non_interactive=True)
        
        print("\n" + "="*50)
        print("           WRINGER PASS RESULTS           ")
        print("="*50)
        print(f"{'Level':<10} | {'Score':<8} | {'Decode t/s':<12}")
        print("-" * 35)
        
        for lvl, res in results.items():
            score = res.get("average_score", "N/A")
            tps = res.get("decode_tps", "N/A")
            print(f"{lvl:<10} | {score:<8} | {tps:<12}")
        
        print("="*50)

    except KeyboardInterrupt:
        print("\n[!] User interrupted the process.")
    except Exception as e:
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
