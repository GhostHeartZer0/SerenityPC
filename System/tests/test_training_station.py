import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
STATION_DIR = BASE_DIR / "Training Station"
if not STATION_DIR.is_dir():
    ALT_STATION = BASE_DIR.parent / "Environment M" / "Training Station"
    if ALT_STATION.is_dir():
        STATION_DIR = ALT_STATION
        BASE_DIR = ALT_STATION.parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
if str(STATION_DIR) not in sys.path:
    sys.path.insert(0, str(STATION_DIR))

from harvesters.kiwix_zim_harvester import KiwixZimHarvester
from harvesters.game_lore_harvester import GameLoreHarvester
from harvesters.dmn_dream_harvester import DmnDreamHarvester
from harvesters.fluff_trim_harvester import harvest_fluff_trim_pairs
from crucible.solver_rollout import SolverRollout
from crucible.wringer_gate import WringerGate
from crucible.retrain_recipe import RECIPE_PRESETS, run_recipe_preset
from trainers.dense_qlora_grpo import compute_fluff_trim_reward, run_dense_training
from trainers.gguf_forge import GgufForge


class TestTrainingStation(unittest.TestCase):

    def test_zim_harvester_discovery(self):
        harvester = KiwixZimHarvester("S:/Wikiwiki")
        zims = harvester.list_available_zims()
        self.assertIsInstance(zims, list)
        if zims:
            self.assertTrue(any("zim" in z["filename"].lower() for z in zims))

    def test_thought_isolation_in_solver_rollout(self):
        raw_output = "<think>\nComputing trajectory delta...\nDone.\n</think>\nFinal Answer: 42"
        res = SolverRollout.isolate_thought_and_response(raw_output)
        self.assertIn("Computing trajectory delta", res["thought"])
        self.assertEqual("Final Answer: 42", res["response"])
        self.assertNotIn("<think>", res["response"])
        self.assertNotIn("Computing trajectory delta", res["response"])

    def test_wringer_zpd_gate(self):
        gate = WringerGate(min_zpd=2.0, max_zpd=8.0)
        candidates = [
            {"prompt": "p1", "score": 9.5},
            {"prompt": "p2", "score": 6.0},
            {"prompt": "p3", "score": 1.0},
            {"prompt": "p4", "score": 4.5},
        ]
        kept = gate.filter_zpd_candidates(candidates)
        self.assertEqual(len(kept), 2)
        self.assertEqual([c["prompt"] for c in kept], ["p2", "p4"])

    def test_game_lore_categorization_and_compilation(self):
        harvester = GameLoreHarvester()
        self.assertEqual(harvester.classify_text_category("Pulse engine jump to warp station"), "flight")
        self.assertEqual(harvester.classify_text_category("Crit rate 75% with elemental burst scaling"), "combat")
        self.assertEqual(harvester.classify_text_category("Hold Shift to sprint and press Space to glide"), "controls")

    def test_dmn_dream_harvester_read(self):
        d_harvester = DmnDreamHarvester()
        misses = d_harvester.harvest_rlhf_misses()
        self.assertIsInstance(misses, list)

    def test_fluff_trim_pipeline_and_420m_guards(self):
        self.assertIn("fluff_trim_420m", RECIPE_PRESETS)
        cfg_p = str(STATION_DIR / "station_config.json")
        with tempfile.TemporaryDirectory() as td:
            harvested = harvest_fluff_trim_pairs(cfg_path=cfg_p, output_dir=td, max_pairs=24)
            self.assertGreaterEqual(harvested["total"], 16)
            self.assertTrue(Path(harvested["train_path"]).is_file())

            # Hard rule: 420M forces save_layernorms=False
            man = run_dense_training(
                cfg_p,
                harvested["train_path"],
                os.path.join(td, "adp"),
                base_model="S:/LLM/M Data/Training_Isolated/gemma-3.1-420M-GHZdoctored-genshin",
                mode="grpo",
                save_layernorms=True,
                reward_profile="fluff_trim",
                dry_run=True,
            )
            self.assertFalse(man["hyperparams"]["save_layernorms"])
            self.assertTrue(man["hyperparams"]["is_420m_upscale"])

            # Hard rule: merge_and_forge blocked on 420M
            forge = GgufForge(config_path=cfg_p)
            with self.assertRaises(ValueError):
                forge.merge_and_forge("S:/LLM/M Data/Training_Isolated/gemma-3.1-420M-GHZdoctored-genshin", td, os.path.join(td, "bad.gguf"), dry_run=True)

            # GRPO fluff_trim reward scores concise factual retention above bloated filler
            src = "Certainly! I'd be happy to help you! Set port `8092` and `save_layernorms=False`. Hope this helps! Let me know if you need anything else!"
            good = compute_fluff_trim_reward(src, "Set port `8092` and `save_layernorms=False`.")
            eroded = compute_fluff_trim_reward(src, "Sure thing! I can help.")
            leaky = compute_fluff_trim_reward(src, "<think>x</think>Set port `8092` and `save_layernorms=False`.")
            self.assertGreater(good["total"], eroded["total"])
            self.assertLess(leaky["thought_penalty"], 0.0)

        dry_summary = run_recipe_preset(cfg_p, preset_name="fluff_trim_420m", dry_run=True)
        self.assertTrue(dry_summary["dry_run"])
        self.assertFalse(dry_summary["save_layernorms"])
        self.assertEqual(dry_summary["reward_profile"], "fluff_trim")

    def test_custom_banks_lvl5_to_lvl7_populated(self):
        banks_dir = STATION_DIR / "benchmarks" / "wringer" / "custom_test_banks"
        for name in ("custom1.json", "Wiki Trivia.json", "zim_cross_domain_mix.json"):
            data = json.loads((banks_dir / name).read_text(encoding="utf-8"))
            for lvl in ("lvl5", "lvl6", "lvl7"):
                self.assertGreaterEqual(len(data.get(lvl, [])), 3, f"{name} missing {lvl}")


if __name__ == "__main__":
    unittest.main()
