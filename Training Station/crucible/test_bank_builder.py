import os
import json
from pathlib import Path
from typing import List, Dict, Any, Optional

from harvesters.kiwix_zim_harvester import KiwixZimHarvester
from harvesters.dmn_dream_harvester import DmnDreamHarvester
from harvesters.game_lore_harvester import GameLoreHarvester
from crucible.proposer_agent import ProposerAgent

CUSTOM_TEST_BANK_DISCLAIMER = (
    "Warning! These tests contain many prompts. and may take a very long time to run. "
    "If the model does 1-2t/s, please reconsider. However, your progress will still be saved."
)

DB_SETTING_KEYS = [
    ("zim_dir", "Kiwix ZIM Archives Directory", "dir"),
    ("game_lore_dir", "Game Lore Archives Directory", "dir"),
    ("user_guides_dir", "Compiled User Guides Directory", "dir"),
    ("semantic_vault_db", "DMN Semantic Vault SQLite DB", "file"),
    ("rlhf_logs", "RLHF Feedback Logs JSON", "file"),
    ("history_dir", "Chat History Directory", "dir"),
    ("test_banks_dir", "Custom Wringer Test Banks Directory", "dir"),
]


class TestBankBuilder:
    """
    Creates Wringer-compatible custom test banks from any combination of Kiwix ZIM archives,
    outlined Training Station databases, and/or user-provided direction, with auto-suggest.
    """
    def __init__(self, config: Dict[str, Any], config_path: str, project_root: Path):
        self.config = config
        self.config_path = config_path
        self.project_root = project_root
        self.dirs = self.config.setdefault("directories", {})

    def _resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else (self.project_root / p)

    def get_database_status(self) -> List[Dict[str, Any]]:
        """Inspects all outlined database paths from station_config.json."""
        status = []
        for key, label, kind in DB_SETTING_KEYS:
            raw = self.dirs.get(key, "")
            resolved = self._resolve_path(raw) if raw else None
            exists = bool(resolved and resolved.exists())
            count = 0
            if exists:
                if kind == "dir":
                    count = sum(1 for _ in resolved.iterdir())
                else:
                    count = 1
            status.append({
                "key": key,
                "label": label,
                "kind": kind,
                "configured_path": raw,
                "resolved_path": str(resolved) if resolved else "",
                "exists": exists,
                "item_count": count,
            })
        return status

    def setup_databases(self, updates: Dict[str, str], create_missing_dirs: bool = True) -> List[Dict[str, Any]]:
        """Updates database paths in station_config.json and optionally creates missing directories."""
        for key, val in updates.items():
            if val is not None and str(val).strip():
                self.dirs[key] = str(val).strip()
        if create_missing_dirs:
            for key, _, kind in DB_SETTING_KEYS:
                raw = self.dirs.get(key, "")
                if raw and kind == "dir" and key in ("user_guides_dir", "test_banks_dir", "staging_datasets_dir"):
                    self._resolve_path(raw).mkdir(parents=True, exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=2)
        return self.get_database_status()

    def auto_suggest_structures(self) -> Dict[str, Any]:
        """
        Browses previously outlined databases in station_config.json to suggest
        candidate custom test bank structures. Flags if databases need setup.
        """
        db_status = self.get_database_status()
        available_dbs = [d for d in db_status if d["exists"] and d["key"] != "test_banks_dir"]
        if not available_dbs:
            return {
                "needs_setup": True,
                "disclaimer": CUSTOM_TEST_BANK_DISCLAIMER,
                "db_status": db_status,
                "suggestions": [],
            }

        suggestions: List[Dict[str, Any]] = []

        # 1. Kiwix ZIM archives
        zim_raw = self.dirs.get("zim_dir", "")
        if zim_raw:
            zim_path = self._resolve_path(zim_raw)
            if zim_path.exists():
                zims = KiwixZimHarvester(str(zim_path)).list_available_zims()
                for z in zims:
                    stem = Path(z["filename"]).stem
                    suggestions.append({
                        "id": f"zim_{stem}",
                        "title": f"ZIM Deep-Dive: {stem}",
                        "source_type": "zim",
                        "zim_paths": [z["path"]],
                        "extra_sources": [],
                        "direction": f"Test factual recall, multi-hop reasoning, and technical precision from {stem}.",
                        "suggested_levels": ["lvl1", "lvl2", "lvl3"],
                        "estimated_prompts": 30,
                    })
                if len(zims) >= 2:
                    suggestions.append({
                        "id": "zim_cross_domain_mix",
                        "title": f"Cross-Domain ZIM Gauntlet ({len(zims[:4])} archives)",
                        "source_type": "zim_combo",
                        "zim_paths": [z["path"] for z in zims[:4]],
                        "extra_sources": [],
                        "direction": "Synthesize cross-domain reasoning across multiple ZIM knowledge bases.",
                        "suggested_levels": ["lvl2", "lvl3", "lvl4"],
                        "estimated_prompts": 45,
                    })

        # 2. Game Lore / User Guides
        guides_raw = self.dirs.get("user_guides_dir", "")
        if guides_raw:
            guides_path = self._resolve_path(guides_raw)
            if guides_path.exists():
                games = GameLoreHarvester(str(guides_path)).list_compiled_games()
                for g in games:
                    suggestions.append({
                        "id": f"guides_{g}",
                        "title": f"Game Mechanics & Lore: {g}",
                        "source_type": "user_guides",
                        "zim_paths": [],
                        "extra_sources": [f"user_guides:{g}"],
                        "direction": f"Evaluate rules, builds, controls, and lore accuracy for {g}.",
                        "suggested_levels": ["lvl1", "lvl2"],
                        "estimated_prompts": 20,
                    })

        # 3. DMN Semantic Vault & RLHF Misses
        vault_raw = self.dirs.get("semantic_vault_db", "")
        rlhf_raw = self.dirs.get("rlhf_logs", "")
        dmn_harvester = DmnDreamHarvester(
            vault_db_path=str(self._resolve_path(vault_raw)) if vault_raw else None,
            rlhf_log_path=str(self._resolve_path(rlhf_raw)) if rlhf_raw else None,
        )
        if vault_raw and self._resolve_path(vault_raw).exists():
            insights = dmn_harvester.harvest_vault_insights(limit=10)
            if insights:
                suggestions.append({
                    "id": "dmn_vault_recall",
                    "title": f"DMN Semantic Vault Recall ({len(insights)} recent insights)",
                    "source_type": "dmn_vault",
                    "zim_paths": [],
                    "extra_sources": ["dmn_vault"],
                    "direction": "Test long-term memory recall and synthesis from DMN semantic vault insights.",
                    "suggested_levels": ["lvl3", "lvl4"],
                    "estimated_prompts": min(30, len(insights) * 2),
                })
        if rlhf_raw and self._resolve_path(rlhf_raw).exists():
            misses = dmn_harvester.harvest_rlhf_misses()
            if misses:
                suggestions.append({
                    "id": "rlhf_regression_suite",
                    "title": f"RLHF Regression Suite ({len(misses)} logged misses)",
                    "source_type": "rlhf",
                    "zim_paths": [],
                    "extra_sources": ["rlhf"],
                    "direction": "Verify previously downvoted or failed interactions are now answered accurately.",
                    "suggested_levels": ["lvl2", "lvl4"],
                    "estimated_prompts": min(40, len(misses)),
                })

        return {
            "needs_setup": False,
            "disclaimer": CUSTOM_TEST_BANK_DISCLAIMER,
            "db_status": db_status,
            "suggestions": suggestions,
        }

    def resolve_levels(self, level_count: int = 3, custom_levels: Optional[List[str]] = None) -> List[str]:
        """Resolves target level keys from explicit names or desired level count (lvl1..lvlN)."""
        cleaned = [str(x).strip() for x in (custom_levels or []) if str(x).strip()]
        if cleaned:
            return cleaned
        count = max(1, int(level_count))
        return [f"lvl{i}" for i in range(1, count + 1)]

    def create_test_bank(
        self,
        output_name: str,
        zim_paths: Optional[List[str]] = None,
        direction: Optional[str] = None,
        extra_sources: Optional[List[str]] = None,
        levels: Optional[List[str]] = None,
        prompts_per_level: int = 10,
        level_count: int = 3,
        is_overlay: bool = False,
    ) -> Dict[str, Any]:
        """
        Builds a Wringer-compatible test bank or overlay template JSON from any combination
        of ZIM archives, outlined DB sources, and/or custom direction.
        """
        target_levels = self.resolve_levels(level_count=level_count, custom_levels=levels)
        total_needed = len(target_levels) * max(1, prompts_per_level)
        seeds: List[Dict[str, Any]] = []

        # Harvest ZIM seeds
        if zim_paths:
            per_zim = max(5, (total_needed // len(zim_paths)) + 2)
            harvester = KiwixZimHarvester(str(self._resolve_path(self.dirs.get("zim_dir", "S:/Wikiwiki"))))
            for zp in zim_paths:
                if os.path.exists(zp):
                    seeds.extend(harvester.harvest_text_samples(zp, max_samples=per_zim))

        # Harvest extra outlined DB seeds
        for src in (extra_sources or []):
            if src == "dmn_vault":
                vp = self._resolve_path(self.dirs.get("semantic_vault_db", ""))
                if vp.exists():
                    seeds.extend(DmnDreamHarvester(vault_db_path=str(vp)).harvest_vault_insights(limit=total_needed))
            elif src == "rlhf":
                rp = self._resolve_path(self.dirs.get("rlhf_logs", ""))
                if rp.exists():
                    seeds.extend(DmnDreamHarvester(rlhf_log_path=str(rp)).harvest_rlhf_misses())
            elif src.startswith("user_guides:"):
                game_id = src.split(":", 1)[1]
                gp = self._resolve_path(self.dirs.get("user_guides_dir", ""))
                if gp.exists():
                    for item in GameLoreHarvester(str(gp)).load_game_knowledge(game_id):
                        seeds.append({"content": item.get("content", ""), "source": f"{game_id}:{item.get('category', 'general')}"})

        teacher_path = self.config.get("models", {}).get("teacher_proposer")
        proposer = ProposerAgent(teacher_model_path=teacher_path)
        domain = direction.strip() if direction and direction.strip() else "custom_knowledge"
        proposals = proposer.generate_proposals_with_llm(seeds, domain=domain, max_proposals=total_needed) if seeds else []
        if len(proposals) < total_needed and seeds:
            existing_prompts = {p["prompt"] for p in proposals}
            for p in proposer.generate_proposals_offline(seeds, domain=domain):
                if p["prompt"] not in existing_prompts:
                    proposals.append(p)
                    if len(proposals) >= total_needed:
                        break

        # Direction-only or top-up synthesis when seeds are absent/fewer than total_needed
        idx = len(proposals)
        while len(proposals) < total_needed:
            idx += 1
            dir_text = direction.strip() if direction and direction.strip() else "general multi-step reasoning and instruction following"
            proposals.append({
                "prompt": f"[{dir_text}] Task #{idx}: Analyze a complex edge case, explain underlying constraints, and provide a concise verified solution.",
                "reference": f"Evaluates adherence to direction: {dir_text}. Must address edge case, constraints, and clear conclusion.",
            })

        bank: Dict[str, List[Dict[str, str]]] = {}
        cursor = 0
        for lvl in target_levels:
            lvl_items = []
            for _ in range(prompts_per_level):
                p = proposals[cursor % len(proposals)]
                cursor += 1
                lvl_items.append({
                    "prompt": p["prompt"],
                    "reference": p.get("reference", ""),
                })
            bank[lvl] = lvl_items

        out_dir = self._resolve_path(self.dirs.get("test_banks_dir", "Training Station/benchmarks/wringer/custom_test_banks"))
        if is_overlay:
            out_dir = out_dir / "overlays"
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_name = output_name if output_name.endswith(".json") else f"{output_name}.json"
        out_path = out_dir / safe_name
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(bank, f, indent=2)

        return {
            "disclaimer": CUSTOM_TEST_BANK_DISCLAIMER,
            "output_path": str(out_path),
            "is_overlay": is_overlay,
            "levels": {k: len(v) for k, v in bank.items()},
            "total_prompts": sum(len(v) for v in bank.values()),
            "seed_count": len(seeds),
        }
