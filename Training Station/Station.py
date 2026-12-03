import os
import sys
import subprocess
from pathlib import Path

STATION_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = STATION_DIR.parent  # Training Station -> Environment M

def _bootstrap_venv():
    if __name__ != "__main__":
        return
    project_root = str(PROJECT_ROOT)
    scripts_dir = os.path.join(project_root, ".venv", "Scripts") if sys.platform == "win32" else os.path.join(project_root, ".venv", "bin")
    venv_py = os.path.join(scripts_dir, "python.exe" if sys.platform == "win32" else "python")

    if os.path.exists(venv_py):
        cur_py = os.path.normcase(os.path.abspath(sys.executable))
        tgt_py = os.path.normcase(os.path.abspath(venv_py))
        if cur_py != tgt_py:
            env = os.environ.copy()
            env["VIRTUAL_ENV"] = os.path.join(project_root, ".venv")
            env["PATH"] = scripts_dir + os.pathsep + env.get("PATH", "")
            result = subprocess.run([venv_py, os.path.abspath(__file__)] + sys.argv[1:], env=env, cwd=project_root)
            sys.exit(result.returncode)

    if project_root not in sys.path:
        sys.path.insert(0, project_root)

_bootstrap_venv()

import json
import argparse
from typing import Dict, Any, List

# Station module imports
from harvesters.kiwix_zim_harvester import KiwixZimHarvester
from harvesters.fandom_zim_sync import sync_all as sync_fandom_zims
from harvesters.game_lore_harvester import GameLoreHarvester
from harvesters.dmn_dream_harvester import DmnDreamHarvester
from harvesters.antigravity_harvester import AntigravityHarvester
from crucible.proposer_agent import ProposerAgent
from crucible.solver_rollout import SolverRollout
from crucible.style_transplanter import StyleTransplanter
from crucible.wringer_gate import WringerGate
from crucible.test_bank_builder import TestBankBuilder, CUSTOM_TEST_BANK_DISCLAIMER
from trainers.gguf_forge import GgufForge
from cartridges.game_assistants.gamerenity_core import GamerenityGuideManager

class TrainingStation:
    """
    Unified entrypoint for SerenityPC Automated Training Station.
    Orchestrates zero-internet curriculum harvesting, Dr. Zero crucible,
    model fine-tuning, and Gamerenity game-guide management.
    """
    def __init__(self, config_path: str = None):
        cfg_file = config_path or str(STATION_DIR / "station_config.json")
        self.config_path = cfg_file
        self.config = {}
        if os.path.exists(cfg_file):
            with open(cfg_file, "r", encoding="utf-8") as f:
                self.config = json.load(f)

        self.zim_harvester = KiwixZimHarvester(self.config.get("directories", {}).get("zim_dir"))
        self.game_harvester = GameLoreHarvester(self.config.get("directories", {}).get("user_guides_dir"))
        self.dmn_harvester = DmnDreamHarvester()
        self.antigravity_harvester = AntigravityHarvester()
        self.proposer = ProposerAgent()
        self.solver = SolverRollout()
        self.transplanter = StyleTransplanter()
        self.wringer_gate = WringerGate()
        self.test_bank_builder = TestBankBuilder(self.config, cfg_file, PROJECT_ROOT)
        self.forge = GgufForge(cfg_file)
        self.gamerenity_mgr = GamerenityGuideManager(self.config.get("directories", {}).get("user_guides_dir"))

    def print_status(self):
        print("=" * 60)
        print("        SERENITY PC - TRAINING STATION V1.0")
        print("=" * 60)
        zims = self.zim_harvester.list_available_zims()
        print(f"[*] Kiwix ZIM Archives Available: {len(zims)}")
        for z in zims[:5]:
            print(f"    - {z['filename']} ({z['size_mb']} MB)")
        if len(zims) > 5:
            print(f"    ... and {len(zims) - 5} more.")

        games = self.gamerenity_mgr.list_games()
        print(f"[*] Gamerenity Compiled Games: {len(games)} ({', '.join(games) if games else 'None'})")

        vault_insights = self.dmn_harvester.harvest_vault_insights(limit=5)
        print(f"[*] DMN Vault Recent Insights: {len(vault_insights)}")
        rlhf_misses = self.dmn_harvester.harvest_rlhf_misses()
        print(f"[*] RLHF Misses Available for Dream Replay: {len(rlhf_misses)}")
        print("=" * 60)

    def sync_game_zims(self, keys: List[str] = None, include_images: bool = False):
        """Incrementally syncs Genshin, No Man's Sky, and Division 2 ZIM archives."""
        out_dir = self.config.get("directories", {}).get("zim_dir")
        return sync_fandom_zims(keys or None, out_dir=out_dir, include_images=include_images)

    def harvest_game_guides(self, folder_path: str, game_id: str):
        print(f"[*] Harvesting guides from: {folder_path} for game '{game_id}'...")
        res = self.game_harvester.compile_folder(folder_path, game_id=game_id)
        print(f"[+] Complete. Added {res.get('compiled_items', 0)} categorized sections.")
        print(f"    Breakdown: {res.get('category_breakdown', {})}")

    def show_gamerenity_category(self, game_id: str, category: str):
        snippets = self.gamerenity_mgr.get_category_snippets(game_id, category)
        print(f"\n--- Gamerenity [{game_id.upper()}] :: Category: {category} ({len(snippets)} entries) ---")
        for i, s in enumerate(snippets, 1):
            print(f"[{i}] Source: {s.get('source', 'unknown')}")
            print(f"    {s.get('content', '')[:250]}...\n")

    def setup_databases_interactive(self):
        print("\n--- Training Station Database Setup ---")
        status = self.test_bank_builder.get_database_status()
        updates = {}
        for item in status:
            state = f"OK ({item['item_count']})" if item["exists"] else "MISSING/UNCONFIGURED"
            print(f"[{state}] {item['label']} ({item['key']}): {item['configured_path']}")
            new_val = input(f"  Enter new path for {item['key']} (or Enter to keep): ").strip()
            if new_val:
                updates[item["key"]] = new_val
        self.test_bank_builder.setup_databases(updates, create_missing_dirs=True)
        print("[+] Database settings saved.")

    def show_auto_suggest(self):
        print(f"\n[!] {CUSTOM_TEST_BANK_DISCLAIMER}\n")
        res = self.test_bank_builder.auto_suggest_structures()
        if res["needs_setup"]:
            print("[-] No outlined databases found. Setup required first.")
            ans = input("Run database setup now? (y/n, default=y): ").strip().lower()
            if ans != "n":
                self.setup_databases_interactive()
                res = self.test_bank_builder.auto_suggest_structures()
        suggestions = res.get("suggestions", [])
        print(f"[+] Auto-Suggested Test Structures ({len(suggestions)}):")
        for idx, s in enumerate(suggestions, 1):
            print(f"  {idx}. [{s['source_type']}] {s['title']} | Levels: {','.join(s['suggested_levels'])} | ~{s['estimated_prompts']} prompts")
            print(f"     Direction: {s['direction']}")
        return res

    def launch_gui(self):
        from station_ui import launch_station_ui
        launch_station_ui(self)


def main():
    parser = argparse.ArgumentParser(description="SerenityPC Training Station CLI")
    parser.add_argument("--gui", action="store_true", help="Launch Training Station Tkinter GUI dashboard")
    parser.add_argument("--no-gui", action="store_true", help="Run CLI without launching GUI when no flags are provided")
    parser.add_argument("--status", action="store_true", help="Display station status and data availability")
    parser.add_argument("--harvest-guides", nargs=2, metavar=("FOLDER", "GAME_ID"), help="Compile game guides from folder")
    parser.add_argument("--view-game", nargs=2, metavar=("GAME_ID", "CATEGORY"), help="View categorized game knowledge")
    parser.add_argument("--export-dreams", metavar="OUTPUT_JSONL", help="Export DMN dream curriculum")
    parser.add_argument("--export-coding", metavar="OUTPUT_JSONL", help="Export Antigravity coding dataset")
    parser.add_argument("--setup-dbs", action="store_true", help="Configure/verify outlined databases in station_config.json")
    parser.add_argument("--auto-suggest", action="store_true", help="Browse outlined databases for potential test structures")
    parser.add_argument("--create-test-bank", metavar="NAME", help="Create a custom Wringer test bank JSON")
    parser.add_argument("--zims", nargs="*", default=[], help="ZIM archive paths for custom test bank")
    parser.add_argument("--direction", default="", help="Custom direction/focus for test bank generation")
    parser.add_argument("--levels", nargs="*", default=None, help="Explicit Wringer level names (overrides --level-count)")
    parser.add_argument("--level-count", type=int, default=3, help="Desired number of levels (lvl1..lvlN)")
    parser.add_argument("--overlay", action="store_true", help="Save as Wringer overlay/alt-level template")
    parser.add_argument("--prompts-per-level", type=int, default=10, help="Number of prompts per level")
    parser.add_argument("--sync-zims", nargs="*", default=None, metavar="WIKI", help="Incrementally sync Fandom game ZIMs (genshin, nms, div2)")
    parser.add_argument("--sync-images", action="store_true", help="Include wiki images when running --sync-zims")
    parser.add_argument("--dr-zero", action="store_true", help="Run Automated Dr. Zero Crucible pipeline (batch over --dr-models x --dr-sources)")
    parser.add_argument("--dr-models", nargs="+", default=[], help="Model keys or HF dirs for --dr-zero")
    parser.add_argument("--dr-sources", nargs="+", default=[], help="Source entries as domain=path (or path) for --dr-zero")
    parser.add_argument("--dr-cycles", type=int, default=1, help="Cycles per Dr. Zero run")
    parser.add_argument("--dr-quant", default="Q6_K", help="Output GGUF quant type for --dr-zero")
    parser.add_argument("--dr-steps", type=int, default=-1, help="Max training steps per cycle (-1 = full epochs)")
    parser.add_argument("--dr-epochs", type=float, default=None, help="Override training epochs for --dr-zero")
    parser.add_argument("--dr-max-pairs", type=int, default=None, help="Override harvested QA pair count for --dr-zero")
    parser.add_argument("--dr-lora-rank", type=int, default=None, help="Override LoRA rank for --dr-zero")
    parser.add_argument("--live", action="store_true", help="Execute live training/forge instead of dry-run for --dr-zero")
    args = parser.parse_args()

    station = TrainingStation()

    if args.gui or (len(sys.argv) == 1 and not args.no_gui):
        station.launch_gui()
        return

    if args.status or (len(sys.argv) == 1 and args.no_gui):
        station.print_status()

    if args.setup_dbs:
        station.setup_databases_interactive()

    if args.auto_suggest:
        station.show_auto_suggest()

    if args.create_test_bank:
        print(f"\n[!] {CUSTOM_TEST_BANK_DISCLAIMER}\n")
        out = station.test_bank_builder.create_test_bank(
            output_name=args.create_test_bank,
            zim_paths=args.zims,
            direction=args.direction,
            levels=args.levels,
            level_count=args.level_count,
            prompts_per_level=args.prompts_per_level,
            is_overlay=args.overlay,
        )
        print(f"[+] Created custom Wringer test bank: {out['output_path']} ({out['total_prompts']} prompts, {out['seed_count']} seeds)")

    if args.harvest_guides:
        station.harvest_game_guides(args.harvest_guides[0], args.harvest_guides[1])

    if args.view_game:
        station.show_gamerenity_category(args.view_game[0], args.view_game[1])

    if args.export_dreams:
        count = station.dmn_harvester.export_dream_curriculum(args.export_dreams)
        print(f"[+] Exported {count} dream records to {args.export_dreams}")

    if args.export_coding:
        count = station.antigravity_harvester.export_coding_dataset(args.export_coding)
        print(f"[+] Exported {count} coding records to {args.export_coding}")

    if args.sync_zims is not None:
        station.sync_game_zims(args.sync_zims or None, include_images=args.sync_images)

    if args.dr_zero:
        from crucible.dr_zero_auto import run_automated_dr_zero_batch

        models_cfg = station.config.get("models") or {}
        sf_map = models_cfg.get("safetensors_sources") or {}
        builds_map = models_cfg.get("game_builds") or {}
        models = args.dr_models or list(sf_map.keys()) or [next(iter(sf_map.values()), "")]
        pairs = []
        for s in (args.dr_sources or ["gamerenity-all3"]):
            if "=" in s:
                dom, sp = s.split("=", 1)
                sp = builds_map.get(sp, sp)
            elif s in builds_map:
                dom, sp = s, str(builds_map[s])
            else:
                dom, sp = Path(s).stem.split("_")[0] or "general", s
            pairs.append((dom, sp))
        res = run_automated_dr_zero_batch(
            station.config_path,
            models=models,
            sources=pairs,
            cycles=args.dr_cycles,
            quant_type=args.dr_quant,
            max_steps=args.dr_steps,
            max_pairs=args.dr_max_pairs,
            epochs=args.dr_epochs,
            lora_rank=args.dr_lora_rank,
            dry_run=not args.live,
            log_cb=print,
        )
        print(json.dumps(res, indent=2))

if __name__ == "__main__":
    main()

