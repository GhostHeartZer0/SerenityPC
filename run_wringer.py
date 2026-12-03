import sys
import os
import importlib
from pathlib import Path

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
    # The model file path relative to the project root
    model_rel_path = r"Models\Doctored\gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf"
    model_abs_path = str(project_root / model_rel_path)
    
    # Levels requested by the user
    levels = ["lvl1", "lvl2", "lvl3"]

    if not os.path.exists(model_abs_path):
        print(f"Error: Model file not found at {model_abs_path}")
        sys.exit(1)

    print(f"[*] Initializing WringerFramework...")
    # Using default settings: manual_grading=False, weight_speed=False, auto_open_charts=False
    wringer = WringerFramework()

    print(f"[*] Starting Wringer pass on model: {os.path.basename(model_abs_path)}")
    print(f"[*] Target levels: {levels}")
    
    try:
        results = wringer.run_evaluation(model_abs_path, selected_levels=levels)
        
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
