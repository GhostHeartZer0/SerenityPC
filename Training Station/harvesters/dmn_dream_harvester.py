import os
import sys
import sqlite3
import json
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

class DmnDreamHarvester:
    """
    Harvests unsimmered interactions from SemanticVault, downvoted prompts from rlhf_logs.json,
    and historical conversations for DMN counterfactual replay and autobiographical LoRA tuning.
    """
    def __init__(
        self,
        vault_db_path: Optional[str] = None,
        rlhf_log_path: Optional[str] = None,
        history_dir: Optional[str] = None
    ):
        base_dir = Path(__file__).resolve().parents[2] # harvesters -> Training Station -> Environment M
        self.vault_db_path = vault_db_path or str(base_dir / "Users" / "Default" / "semantic_vault.db")
        self.rlhf_log_path = rlhf_log_path or str(base_dir / "System" / "rlhf_logs.json")
        self.history_dir = history_dir or str(base_dir / "History")

    def harvest_rlhf_misses(self, min_rating: int = -1) -> List[Dict[str, Any]]:
        """Harvests downvoted interactions needing counterfactual correction."""
        misses = []
        if os.path.exists(self.rlhf_log_path):
            try:
                with open(self.rlhf_log_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    for entry in data:
                        if entry.get("rating", 0) <= min_rating:
                            misses.append({
                                "source": "rlhf_log",
                                "prompt": entry.get("prompt", ""),
                                "bad_response": entry.get("answer", ""),
                                "persona": entry.get("persona", 0),
                                "timestamp": entry.get("timestamp", "")
                            })
            except Exception as e:
                print(f"[-] Failed reading rlhf_logs: {e}")
        return misses

    def harvest_vault_insights(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Extracts distilled worldview insights and unsimmered turns from SemanticVault."""
        insights = []
        if not os.path.exists(self.vault_db_path):
            return insights
        try:
            conn = sqlite3.connect(self.vault_db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT insight, concept_family, importance_weight, dominance_weight, timestamp
                FROM distilled_insights
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            for r in cursor.fetchall():
                insights.append({
                    "insight": r["insight"],
                    "concept_family": r["concept_family"],
                    "importance_weight": r["importance_weight"],
                    "dominance_weight": r["dominance_weight"]
                })
            conn.close()
        except Exception as e:
            print(f"[-] Vault harvest error: {e}")
        return insights

    def export_dream_curriculum(self, output_path: str) -> int:
        """Packages RLHF misses and high-dominance insights into a curriculum JSONL."""
        misses = self.harvest_rlhf_misses()
        insights = self.harvest_vault_insights()
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        count = 0
        with open(output_path, "w", encoding="utf-8") as f:
            for m in misses:
                record = {
                    "task_type": "counterfactual_replay",
                    "prompt": m["prompt"],
                    "flawed_answer": m["bad_response"],
                    "context": f"Persona Level {m['persona']} correction required."
                }
                f.write(json.dumps(record) + "\n")
                count += 1
            for ins in insights:
                record = {
                    "task_type": "autobiographical_anchor",
                    "concept": ins["concept_family"],
                    "insight": ins["insight"],
                    "weight": ins["importance_weight"]
                }
                f.write(json.dumps(record) + "\n")
                count += 1
        return count

