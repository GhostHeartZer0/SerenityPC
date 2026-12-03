import os
import sys
import subprocess
import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

class AntigravityHarvester:
    """
    Harvests Git commits, diffs, SerenityDev MCP interactions, and test cases
    to build long-horizon coding datasets and GRPO unit-test verification rewards.
    """
    def __init__(self, repo_root: Optional[str] = None):
        base = Path(__file__).resolve().parents[2] # harvesters -> Training Station -> Environment M
        self.repo_root = Path(repo_root or base)

    def harvest_recent_git_diffs(self, max_commits: int = 25) -> List[Dict[str, Any]]:
        """Harvests recent commit messages and diffs to create coding task pairs."""
        traces = []
        try:
            cmd = ["git", "log", f"-n{max_commits}", "--pretty=format:%H%x00%s%x00%b%x1f"]
            res = subprocess.run(cmd, cwd=str(self.repo_root), capture_output=True, text=True, errors="ignore")
            if res.returncode != 0:
                return traces
            raw_entries = res.stdout.split("\x1f")
            for entry in raw_entries:
                parts = entry.strip().split("\x00")
                if len(parts) >= 2:
                    commit_hash = parts[0].strip()
                    subject = parts[1].strip()
                    body = parts[2].strip() if len(parts) > 2 else ""
                    if not commit_hash or not subject:
                        continue
                    # Fetch commit diff
                    diff_cmd = ["git", "show", "--format=", "--stat=80", "-p", commit_hash]
                    diff_res = subprocess.run(diff_cmd, cwd=str(self.repo_root), capture_output=True, text=True, errors="ignore")
                    diff_text = diff_res.stdout.strip()
                    if diff_text and len(diff_text) < 25000:
                        traces.append({
                            "commit_hash": commit_hash,
                            "task_description": f"{subject}\n{body}".strip(),
                            "patch": diff_text[:12000]
                        })
        except Exception as e:
            print(f"[-] Antigravity harvester error: {e}")
        return traces

    def export_coding_dataset(self, output_path: str) -> int:
        diffs = self.harvest_recent_git_diffs()
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        count = 0
        with open(output_path, "w", encoding="utf-8") as f:
            for d in diffs:
                f.write(json.dumps(d) + "\n")
                count += 1
        return count

