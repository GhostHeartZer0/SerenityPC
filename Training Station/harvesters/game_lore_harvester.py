import os
import sys
import re
import json
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

class GameLoreHarvester:
    """
    Ingests game guides, manuals, theorycrafting tables, and user-specified folders over time.
    Separates information by game and category (rules, controls, combat, flight, etc.),
    respects scraping/ingestion rate limits, and persists compiled knowledge bases.
    """
    DEFAULT_CATEGORIES = [
        "rules",
        "controls",
        "combat",
        "flight",
        "exploration",
        "economy_crafting",
        "lore_quest",
        "builds_loadouts"
    ]

    def __init__(self, data_root: Optional[str] = None):
        self.data_root = Path(data_root or "Training Station/staging_datasets/user_guides")
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.categories = list(self.DEFAULT_CATEGORIES)

    def classify_text_category(self, text: str) -> str:
        """Categorizes snippet into game categories based on vocabulary heuristics."""
        tl = text.lower()
        if any(w in tl for w in ["flight", "thruster", "pulse engine", "hyperdrive", "warp", "landing gear", "yaw", "pitch"]):
            return "flight"
        if any(w in tl for w in ["combat", "attack", "damage", "crit", "elemental burst", "weapon", "shield", "boss", "dps"]):
            return "combat"
        if any(w in tl for w in ["control", "keybind", "button", "mouse", "stick", "d-pad", "trigger", "shift", "wasd"]):
            return "controls"
        if any(w in tl for w in ["rule", "icd", "gauge theory", "internal cooldown", "mechanic", "scaling", "multiplier"]):
            return "rules"
        if any(w in tl for w in ["craft", "refiner", "recipe", "mora", "primogem", "units", "ferrite", "chromatic metal", "blueprint"]):
            return "economy_crafting"
        if any(w in tl for w in ["build", "artifact", "stat", "rotation", "loadout", "supercharged", "talent", "constellation"]):
            return "builds_loadouts"
        if any(w in tl for w in ["lore", "archon", "quest", "story", "abyss", "celestia", "atlas", "nadia", "monolith"]):
            return "lore_quest"
        return "exploration"

    def compile_folder(
        self,
        folder_path: str,
        game_id: str = "general",
        rate_limit_pause_s: float = 0.05,
        max_files: int = 100
    ) -> Dict[str, Any]:
        """
        Incrementally compiles user-defined guide folders into categorized knowledge bases.
        Respects rate limits to allow background simmering without system freeze.
        """
        src = Path(folder_path)
        if not src.exists():
            return {"error": f"Folder not found: {folder_path}", "compiled_items": 0}

        game_dir = self.data_root / game_id
        game_dir.mkdir(parents=True, exist_ok=True)
        compiled_file = game_dir / "compiled_guides.json"

        existing = {}
        if compiled_file.exists():
            try:
                with open(compiled_file, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except Exception:
                existing = {}

        for cat in self.categories:
            if cat not in existing:
                existing[cat] = []

        supported_exts = {".txt", ".md", ".json", ".csv", ".html"}
        files = [p for p in src.rglob("*") if p.suffix.lower() in supported_exts and p.is_file()][:max_files]

        added_count = 0
        for fpath in files:
            try:
                content = fpath.read_text(encoding="utf-8", errors="ignore").strip()
                if not content or len(content) < 40:
                    continue
                # Split large guide documents into logical sections
                sections = re.split(r'\n(?=#{1,4}\s+|---|\n\n)', content)
                for sec in sections:
                    s_clean = sec.strip()
                    if len(s_clean) < 40:
                        continue
                    cat = self.classify_text_category(s_clean)
                    existing[cat].append({
                        "source": str(fpath.name),
                        "content": s_clean[:2500],
                        "added_at": int(time.time())
                    })
                    added_count += 1
                if rate_limit_pause_s > 0:
                    time.sleep(rate_limit_pause_s)
            except Exception:
                continue

        with open(compiled_file, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2)

        return {
            "game_id": game_id,
            "compiled_items": added_count,
            "category_breakdown": {c: len(existing[c]) for c in self.categories},
            "saved_to": str(compiled_file)
        }

    def get_game_categories(self, game_id: str) -> Dict[str, Any]:
        """Returns categorized info for a specific game."""
        game_dir = self.data_root / game_id
        compiled_file = game_dir / "compiled_guides.json"
        if not compiled_file.exists():
            return {cat: [] for cat in self.categories}
        try:
            with open(compiled_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {cat: [] for cat in self.categories}

    def list_compiled_games(self) -> List[str]:
        """Lists compiled game IDs that have a compiled_guides.json file."""
        if not self.data_root.exists():
            return []
        return [d.name for d in self.data_root.iterdir() if d.is_dir() and (d / "compiled_guides.json").exists()]

    def load_game_knowledge(self, game_id: str) -> List[Dict[str, Any]]:
        """Flattens all categorized guide entries for a compiled game."""
        cats = self.get_game_categories(game_id)
        out = []
        for cat, items in cats.items():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        out.append({"category": cat, "source": item.get("source", ""), "content": item.get("content", "")})
        return out

