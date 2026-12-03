#!/usr/bin/env python3
"""
initiate_gamerenity_forge.py
Autonomous Resonant Model Scanner, QA Capacity Router & Multi-Tier Forge Initiator
Target Path: C:/Users/ccrg6/Desktop/Hub/Serenities/Environment M/Training Station/
"""

import os
import sys
import json
import math
import time
import shutil
import subprocess
from pathlib import Path
from datetime import datetime

STATION_DIR = Path(__file__).resolve().parent
if str(STATION_DIR) not in sys.path:
    sys.path.insert(0, str(STATION_DIR))

from crucible.resonant_scanner import scan_resonant_repository, run_zero_shot_probe
from trainers.moe_upcycler import get_llama_server_args

# ============================================================================
# 1. ENVIRONMENT & HARDWARE PROFILES
# ============================================================================
LLM_ROOT = Path("S:/LLM")
STATION_ROOT = Path("C:/Users/ccrg6/Desktop/Hub/Serenities/Environment M/Training Station")
GGUFORGE_DIR = STATION_ROOT / "GGUForge"
STATION_CONFIG = STATION_ROOT / "station_config.json"
MONITOR_STATE = STATION_ROOT / "monitor_state.json"

PROFILES = {
    "tier_friend_4vram_8ram": {
        "max_vram_gb": 1.45,       # Leaves >2.5GB VRAM for Genshin/NMS on 4GB card
        "max_ram_gb": 0.50,        # Zero system RAM spill (8GB RAM ceiling)
        "prefer_multimodal": True, # Bonus for image-text-to-text (Omni / VL)
        "quant_target": "Q4_0",    # Fast tensor unpack, minimal footprint
        "llama_flags": ["-ngl", "99", "--no-mmap", "-c", "2048", "-fa", "on"]
    },
    "tier_host_6vram_32ram_moe": {
        "max_active_vram_gb": 1.20, # ~420M active params in GPU VRAM alongside game
        "max_inactive_ram_gb": 4.50,# ~3.5B-4.20B inactive experts in 32GB DDR4 RAM
        "target_active_m": 420,
        "target_total_b": 4.20,
        "num_experts": 8,
        "num_experts_per_tok": 2,
        "quant_target": "Q8_0",
        "llama_flags": get_llama_server_args("tier_host", spare_vram_mb=800)
    },
    "tier_division2_tactical": {
        "max_vram_gb": 1.15,        # Ultra-fast tactical "help what do I do" assistant
        "quant_target": "Q4_K_M",
        "max_latency_ms_first_token": 120,
        "llama_flags": ["-ngl", "99", "-c", "2048", "-fa", "on"]
    }
}

# Resonant parameter windows (in Millions of parameters)
RESONANT_BANDS_M = [
    (310, 460, "RESONANT_420M_CORE"),     # Ideal MoE expert & micro-assistant size
    (1100, 1850, "RESONANT_1.7B_SWEET"),  # LFM3-1.7B / Gemma-3-1B dense sweet spot
    (2000, 2450, "RESONANT_2.1B_OMNI"),   # LFM3-Omni-2B / Gemma-4-E2B multimodal band
    (3400, 4300, "RESONANT_4.2B_MOE")     # Full 8-expert MoE total capacity band
]

# ============================================================================
# 2. S:\LLM RESONANT MODEL SCANNER & SCORER
# ============================================================================
def estimate_params_and_traits(entry_path: Path) -> dict:
    """Inspects an HF folder or GGUF file in S:\LLM for resonant alignment & vision capability."""
    name_lower = entry_path.name.lower()
    is_multimodal = any(k in name_lower for k in ["omni", "vl", "vision", "e2b", "mmproj"])
    is_teacher = "26b" in name_lower or "heretic" in name_lower

    # Check config.json if HF directory
    config_file = entry_path / "config.json" if entry_path.is_dir() else None
    hidden_size, num_layers, est_params_m = 0, 0, 0.0

    if config_file and config_file.exists():
        try:
            cfg = json.loads(config_file.read_text(encoding="utf-8"))
            hidden_size = cfg.get("hidden_size", cfg.get("text_config", {}).get("hidden_size", 0))
            num_layers = cfg.get("num_hidden_layers", cfg.get("text_config", {}).get("num_hidden_layers", 0))
            vocab_size = cfg.get("vocab_size", cfg.get("text_config", {}).get("vocab_size", 262144))
            inter_size = cfg.get("intermediate_size", cfg.get("text_config", {}).get("intermediate_size", hidden_size * 4))
            if hidden_size and num_layers:
                # Approximate transformer param math (in Millions)
                embed_m = (vocab_size * hidden_size) / 1e6
                layer_m = num_layers * ((4 * hidden_size * hidden_size) + (3 * hidden_size * inter_size)) / 1e6
                est_params_m = round(embed_m + layer_m, 1)
        except Exception:
            pass

    # Fallback heuristic from filename or file size
    if est_params_m == 0:
        for tag, val in [("270m", 270), ("28l", 324), ("324m", 324), ("420m", 420),
                         ("1b", 1000), ("1.2b", 1200), ("1.7b", 1730), ("2b", 2170),
                         ("e2b", 2300), ("2.6b", 2600), ("3b", 3000), ("26b", 26000)]:
            if tag in name_lower:
                est_params_m = float(val)
                break
        if est_params_m == 0 and entry_path.is_file() and entry_path.suffix == ".gguf":
            size_mb = entry_path.stat().st_size / (1024 * 1024)
            est_params_m = round(size_mb * 1.4, 1)

    # Check resonant band alignment
    resonant_tag = "OFF_RESONANCE"
    resonance_bonus = 0.0
    for low, high, label in RESONANT_BANDS_M:
        if low <= est_params_m <= high:
            resonant_tag = label
            # Closer to 420M, 1730M, 2170M, or 4200M gets higher resonance score
            resonance_bonus = 15.0
            break

    # Tensor-core multiple alignment (hidden_size divisible by 64)
    tensor_aligned = (hidden_size % 64 == 0) if hidden_size > 0 else True
    if tensor_aligned:
        resonance_bonus += 5.0

    return {
        "name": entry_path.name,
        "path": str(entry_path),
        "is_dir": entry_path.is_dir(),
        "est_params_m": est_params_m,
        "hidden_size": hidden_size,
        "num_layers": num_layers,
        "is_multimodal": is_multimodal,
        "is_teacher": is_teacher,
        "resonant_band": resonant_tag,
        "resonance_score": resonance_bonus
    }


def scan_llm_repository(root: Path) -> list:
    print(f"[*] Scanning {root} for resonant models and base checkpoints...")
    candidates = []
    if not root.exists():
        print(f"[!] Warning: {root} not mounted or found. Returning empty scan.")
        return candidates

    seen_paths = set()
    for item in root.iterdir():
        if item.name.startswith("."):
            continue
        if item.is_dir():
            # Check if it's an HF model dir or a container folder like Training_Isolated
            if (item / "config.json").exists() or any(item.glob("*.gguf")):
                info = estimate_params_and_traits(item)
                candidates.append(info)
                seen_paths.add(str(item))
            else:
                for sub in item.iterdir():
                    if sub.is_dir() or sub.suffix == ".gguf":
                        info = estimate_params_and_traits(sub)
                        candidates.append(info)
                        seen_paths.add(str(sub))
        elif item.suffix == ".gguf" and str(item) not in seen_paths:
            candidates.append(estimate_params_and_traits(item))

    candidates.sort(key=lambda x: (not x["is_teacher"], x["resonance_score"], -abs(x["est_params_m"] - 1700)), reverse=True)
    return candidates


# ============================================================================
# 3. GAME TRACK SELECTION & EXPERIMENT PLANNER
# ============================================================================
def select_optimal_models(candidates: list) -> dict:
    """Assigns the best models from S:\LLM to Friend, Host MoE, and Division 2 tracks."""
    usable = [c for c in candidates if not c["is_teacher"] and c["est_params_m"] > 0]

    # 1. Friend Track (4GB VRAM / 8GB RAM): Prefer 1.5B-2.3B Multimodal (Omni/E2B) or LFM3-1.7B
    friend_pool = [c for c in usable if 250 <= c["est_params_m"] <= 2450]
    friend_pool.sort(key=lambda c: (
        c["is_multimodal"],
        c["resonant_band"] in ("RESONANT_2.1B_OMNI", "RESONANT_1.7B_SWEET"),
        c["resonance_score"]
    ), reverse=True)
    friend_pick = friend_pool[0] if friend_pool else None

    # 2. Host MoE Base Seed (~324M - 420M active seed to upcycle into 8x420M = ~3.5B-4.2B MoE)
    moe_seed_pool = [c for c in usable if 250 <= c["est_params_m"] <= 600 and c["is_dir"]]
    moe_seed_pool.sort(key=lambda c: (
        c["resonant_band"] == "RESONANT_420M_CORE",
        -abs(c["est_params_m"] - 420)
    ), reverse=True)
    moe_seed_pick = moe_seed_pool[0] if moe_seed_pool else friend_pick

    # 3. Division 2 Fast Tactical Track (Low-latency 1B-1.7B or 420M resonant model)
    div2_pool = [c for c in usable if 300 <= c["est_params_m"] <= 1850]
    div2_pool.sort(key=lambda c: (
        c["resonant_band"] in ("RESONANT_1.7B_SWEET", "RESONANT_420M_CORE"),
        c["resonance_score"]
    ), reverse=True)
    div2_pick = div2_pool[0] if div2_pool else friend_pick

    return {
        "friend_genshin_nms": friend_pick,
        "host_moe_seed": moe_seed_pick,
        "division2_tactical": div2_pick
    }


def build_training_manifest(selections: dict) -> dict:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return {
        "forge_session_id": f"resonant_gamerenity_{timestamp}",
        "created_at": datetime.now().isoformat(),
        "graduation_rule": {
            "pass_score_min": 19,
            "total_questions": 20,
            "target_pct": 95.0,
            "consecutive_passes_required": 3,
            "intermediate_sft_gate": True
        },
        "hyperparameters": {
            "sft_lr": 2e-5,
            "sft_epochs": 3,
            "strip_duplicate_bos": True,
            "train_on_responses_only": True,
            "grpo_max_completion_length": 512,
            "grpo_beta": 0.02,
            "grpo_num_generations": 8
        },
        "tracks": [
            {
                "track_id": "track_1_friend_genshin",
                "domain": "genshin",
                "target_hardware": "tier_friend_4vram_8ram",
                "base_model": selections["friend_genshin_nms"],
                "mode": "dense_or_omni_q4_0",
                "qa_routing": {
                    "weights": ["elemental_reactions", "team_rotations", "character_roles", "walkthrough_steps"],
                    "sqlite_fts5_rag": ["exact_talent_multipliers", "material_counts", "domain_schedules"]
                }
            },
            {
                "track_id": "track_2_friend_nms",
                "domain": "nms",
                "target_hardware": "tier_friend_4vram_8ram",
                "base_model": selections["friend_genshin_nms"],
                "mode": "dense_or_omni_q4_0",
                "ab_test_unified_with_genshin": True,
                "qa_routing": {
                    "weights": ["star_system_classes", "solar_ship_vesper_sail", "awakenings_walkthrough", "hazard_survival"],
                    "sqlite_fts5_rag": ["exact_refiner_ratios", "glyph_coordinates", "trade_surge_multipliers"]
                }
            },
            {
                "track_id": "track_3_host_moe_genshin_nms",
                "domain": "genshin_nms_moe",
                "target_hardware": "tier_host_6vram_32ram_moe",
                "base_model": selections["host_moe_seed"],
                "mode": "sparse_upcycle_8x_top2_moe",
                "target_active_params_m": 420,
                "target_total_params_b": 4.20,
                "experts": [
                    "exp0_genshin_combat_rotations",
                    "exp1_genshin_builds_artifacts",
                    "exp2_genshin_world_walkthroughs",
                    "exp3_nms_starships_star_cores",
                    "exp4_nms_crafting_refining_bases",
                    "exp5_nms_quests_walkthroughs",
                    "exp6_shared_rag_tool_synthesizer",
                    "exp7_shared_vision_voice_concise_formatter"
                ]
            },
            {
                "track_id": "track_4_division2_tactical",
                "domain": "division2",
                "target_hardware": "tier_division2_tactical",
                "base_model": selections["division2_tactical"],
                "mode": "fast_tactical_assistant",
                "qa_routing": {
                    "weights": [
                        "emergency_what_do_i_do_triage",
                        "summit_multi_directive_counters",
                        "expertise_printer_filament_farming",
                        "hunter_rogue_agent_counterplay",
                        "striker_heartbreaker_skill_build_synergies"
                    ],
                    "sqlite_fts5_rag": ["named_item_drop_sources", "exact_brand_set_percentages"]
                }
            }
        ]
    }


# ============================================================================
# 4. ENTRYPOINT & LAUNCHER
# ============================================================================
def main():
    print("=" * 72)
    print("  SERENITY TRAINING STATION :: RESONANT GAMERENITY FORGE INITIATOR")
    print("=" * 72)

    candidates = scan_llm_repository(LLM_ROOT)
    print(f"[+] Found {len(candidates)} model entries in {LLM_ROOT}:")
    for c in candidates[:10]:
        mm_flag = " [OMNI/VISION]" if c["is_multimodal"] else ""
        print(f"    - {c['name']:<48} | ~{c['est_params_m']:>6.1f}M | {c['resonant_band']}{mm_flag}")

    selections = select_optimal_models(candidates)
    print("\n[+] Selected Optimal Base Models per Track:")
    for role, model in selections.items():
        m_name = model["name"] if model else "NONE_FOUND"
        m_params = f"{model['est_params_m']}M" if model else "N/A"
        print(f"    * {role:<22} -> {m_name} ({m_params})")

    manifest = build_training_manifest(selections)
    manifest_path = STATION_ROOT / "resonant_forge_manifest.json"
    STATION_ROOT.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\n[+] Wrote Resonant Forge Manifest -> {manifest_path}")

    # Update monitor_state.json so Training Station UI / Wringer tracks the queue
    monitor_payload = {
        "session_id": manifest["forge_session_id"],
        "status": "INITIALIZED_READY",
        "target_pct": 95.0,
        "required_streak": 3,
        "current_streak": 0,
        "active_track": "track_1_friend_genshin",
        "updated_at": datetime.now().strftime("%H:%M:%S")
    }
    MONITOR_STATE.write_text(json.dumps(monitor_payload, indent=2), encoding="utf-8")
    print(f"[+] Updated Monitor State -> {MONITOR_STATE}")

    if "--launch" in sys.argv:
        print("\n[*] Launching Track 1 via retrain_recipe...")
        from crucible.retrain_recipe import run_retrain_recipe
        track1 = manifest["tracks"][0]
        base_info = track1.get("base_model") or {}
        base_path = base_info.get("path") or "gemma-3-270m-doctored"
        summary = run_retrain_recipe(
            str(STATION_CONFIG),
            domain=track1.get("domain", "genshin"),
            base_model=base_path,
            target_pct=95.0,
            sft_lr=2e-5,
            quant_type="Q4_0",
            log_cb=print,
        )
        print(f"[+] Track 1 finished: {summary.get('stop_reason')} | best={summary.get('best_pct')}%")
    else:
        print("\n[i] Dry-scan complete. Inspect 'resonant_forge_manifest.json' then run with '--launch' to start.")


if __name__ == "__main__":
    main()