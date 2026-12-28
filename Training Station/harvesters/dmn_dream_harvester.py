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
        self.base_dir = base_dir
        self.vault_db_path = vault_db_path or self._resolve_default_vault_db(base_dir)
        self.rlhf_log_path = rlhf_log_path or str(base_dir / "System" / "rlhf_logs.json")
        self.history_dir = history_dir or str(base_dir / "History")
        self._unseal_vault: Any = None
        self._unseal_init_tried: bool = False

    @staticmethod
    def _resolve_default_vault_db(base_dir: Path) -> str:
        """Resolve active user's semantic_vault.db from System/config.json, falling back to Default."""
        cfg_path = base_dir / "System" / "config.json"
        if cfg_path.is_file():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                uname = str(cfg.get("username") or "").strip()
                if uname:
                    cand = base_dir / "Users" / uname / "semantic_vault.db"
                    if cand.is_file():
                        return str(cand)
            except Exception:
                pass
        return str(base_dir / "Users" / "Default" / "semantic_vault.db")

    def _maybe_unseal(self, value: Optional[str], field_ctx: str) -> Optional[str]:
        """Decrypt PQC-sealed (`pqc_v2:...`) vault columns via SemanticVault._unseal when present."""
        if not isinstance(value, str) or not value.startswith("pqc_v2:"):
            return value
        if not self._unseal_init_tried:
            self._unseal_init_tried = True
            try:
                if str(self.base_dir) not in sys.path:
                    sys.path.insert(0, str(self.base_dir))
                from System.semantic_vault import SemanticVault
                self._unseal_vault = SemanticVault(db_path=self.vault_db_path)
            except Exception:
                self._unseal_vault = None
        if self._unseal_vault is not None:
            try:
                return self._unseal_vault._unseal(value, field_ctx)
            except Exception:
                return value
        return value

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
                    "insight": self._maybe_unseal(r["insight"], "semantic:insight"),
                    "concept_family": r["concept_family"],
                    "importance_weight": r["importance_weight"],
                    "dominance_weight": r["dominance_weight"]
                })
            conn.close()
        except Exception as e:
            print(f"[-] Vault harvest error: {e}")
        return insights

    def harvest_dmn_trace_records(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Harvests optional DMN tool-call/reasoning bucket records (when present).

        Returns [] gracefully on pre-migration vault schemas without the
        tool_calls_json / reasoning_trace columns.
        """
        records = []
        if not os.path.exists(self.vault_db_path):
            return records
        try:
            conn = sqlite3.connect(self.vault_db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT tool_calls_json, reasoning_trace, timestamp
                FROM interaction_history
                WHERE (tool_calls_json IS NOT NULL AND tool_calls_json != '')
                   OR (reasoning_trace IS NOT NULL AND reasoning_trace != '')
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            for r in cursor.fetchall():
                records.append({
                    "source": "dmn_trace_bucket",
                    "tool_calls_json": self._maybe_unseal(r["tool_calls_json"], "semantic:tool_calls_json"),
                    "reasoning_trace": self._maybe_unseal(r["reasoning_trace"], "semantic:reasoning_trace"),
                    "timestamp": r["timestamp"],
                })
            conn.close()
        except sqlite3.OperationalError:
            pass  # Pre-migration schema: bucket columns absent.
        except Exception as e:
            print(f"[-] DMN trace harvest error: {e}")
        return records

    def export_dream_curriculum(self, output_path: str) -> int:
        """Packages RLHF misses, high-dominance insights, and (when present) DMN
        tool/reasoning trace records into a curriculum JSONL."""
        misses = self.harvest_rlhf_misses()
        insights = self.harvest_vault_insights()
        trace_records = self.harvest_dmn_trace_records()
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
            for tr in trace_records:
                record = {
                    "task_type": "tool_trace_replay",
                    "tool_calls_json": tr["tool_calls_json"],
                    "reasoning_trace": tr["reasoning_trace"],
                    "timestamp": tr["timestamp"],
                }
                f.write(json.dumps(record) + "\n")
                count += 1
        return count

