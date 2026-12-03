import os
import sys
from pathlib import Path
import json

# Use CWD as project root for simplicity in this environment
project_root = Path(os.getcwd())
training_station_path = str(project_root / "Training Station")

# Add both to sys.path
if str(project_root) not in sys.path:
    sys.path.append(str(project_root))
if training_station_path not in sys.path:
    sys.path.append(training_station_path)

from crucible.test_bank_builder import TestBankBuilder

def run_design():
    print("Initializing Ghost Hunt Wringer Test Design...")

    # 1. Load Configuration (Simplified for the script)
    config = {
        "directories": {
            "semantic_vault_db": str(project_root / "Users/Default/semantic_vault.db"),
            "test_banks_dir": str(project_root / "Training Station/benchmarks/wringer/custom_test_banks"),
        },
        "models": {
            "teacher_proposer": str(project_root / "Models/Doctored/gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf")
        }
    }
    config_path = str(project_root / "Training Station/station_config.json")

    # 2. Initialize Builder
    builder = TestBankBuilder(config, config_path, project_root)

    # 3. Define the Wringer Test Case (Module D: Absence Testing)
    test_name = "dmn_ghost_hunt_wringer"
    direction = (
        "Perform high-precision semantic filtering and aggregation. "
        "Crucially, you must distinguish between 'missing information' and 'incorrectly filtered information'. "
        "If a query asks for an entity/event that does not exist in the provided context, "
        "you MUST refuse to hallucinate and instead provide the specific 'No match found' signal."
    )

    print(f"Generating test bank: {test_name}...")
    
    # Note: We use extra_sources=["dmn_vault"] to tell the builder to use the semantic vault.
    # We specify 3 levels (lvl1, lvl2, lvl3) with 5 prompts each for a total of 15 prompts.
    result = builder.create_test_bank(
        output_name=test_name,
        direction=direction,
        extra_sources=["dmn_vault"],
        levels=["lvl1", "lvl2", "lvl3"],
        prompts_per_level=5,
        level_count=3
    )

    print("\n--- Generation Result ---")
    for key, val in result.items():
        if key != "output_path":
            print(f"{key}: {val}")
    print(f"Output Path: {result['output_path']}")

if __name__ == "__main__":
    run_design()
