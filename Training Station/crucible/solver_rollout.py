import os
import sys
import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

class SolverRollout:
    """
    Executes student model candidate rollouts across training prompts.
    Enforces strict thought channel isolation and schema separation
    adhering to thought_channel_delicacy rules.
    """
    def __init__(self, student_model_path: Optional[str] = None):
        self.student_model_path = student_model_path

    @staticmethod
    def isolate_thought_and_response(raw_output: str) -> Dict[str, str]:
        """
        Splits reasoning channel from external response without leakage.
        Integrates with Wringer regex patterns and System/thought_isolation.py.
        """
        if not raw_output:
            return {"thought": "", "response": ""}
        
        # Check standard reasoning enclosures
        m = re.search(r'(?s)<(?:think|thought|\|thought\|)>(.*?)</(?:think|thought|\|thought\|)>', raw_output, re.IGNORECASE)
        if m:
            thought_part = m.group(1).strip()
            ans_part = (raw_output[:m.start()] + " " + raw_output[m.end():]).strip()
        else:
            # Check turn-based / channel tokens
            channel_match = re.search(r'(?is)(?:<\|channel>thought|<\|start\|>assistant\s+to=self)(.*?)(?:<\|channel>text|<\|start\|>assistant\s+to=user|<\|im_end\|>|$)', raw_output)
            if channel_match:
                thought_part = channel_match.group(1).strip()
                ans_part = raw_output[channel_match.end():].strip()
            else:
                thought_part = ""
                ans_part = raw_output.strip()

        # Sanitize any stray control or turn boundary tags
        tag_strip_pattern = r'(?i)</?think>|</?thought>|<start_of_turn>|<end_of_turn>|<\|im_start\|?>|<\|im_end\|?>|<\|eom\|>|<\|channel\|?>[a-z_]*'
        thought_clean = re.sub(tag_strip_pattern, '', thought_part).strip()
        ans_clean = re.sub(tag_strip_pattern, '', ans_part).strip()

        return {
            "thought": thought_clean,
            "response": ans_clean
        }

    def format_rollout_record(
        self,
        prompt: str,
        raw_output: str,
        student_id: str = "student",
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Formats clean rollout record for GRPO/SFT staging datasets."""
        isolated = self.isolate_thought_and_response(raw_output)
        return {
            "prompt": prompt,
            "student_id": student_id,
            "thought": isolated["thought"],
            "response": isolated["response"],
            "has_reasoning": bool(isolated["thought"]),
            "metadata": metadata or {}
        }

