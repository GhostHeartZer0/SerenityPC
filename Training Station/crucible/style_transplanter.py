import os
import sys
import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

class StyleTransplanter:
    """
    Transforms robotic, overly verbose, or formatting-stiff outputs
    (e.g., raw Nemotron/Phi/Olmo rollouts) into natural, direct Gemma-4 / Serenity
    conversational style while preserving exact math and factual precision.
    """
    STYLE_SYSTEM_PROMPT = (
        "You are an expert style transplanter for Gemma-4 / Serenity AI.\n"
        "Your mission: Take the draft reasoning and response below and rewrite the external response "
        "into clear, natural, direct, highly conversational prose without corporate AI filler, "
        "apologies, or disclaimers. Preserve all mathematical, logical, and factual deductions intact.\n"
        "Maintain clean separation between thoughts and final answer."
    )

    @staticmethod
    def clean_filler_phrases(text: str) -> str:
        """Strips generic conversational throat-clearing."""
        patterns = [
            r"^(?:Certainly!|Sure!|Of course!|Here is the answer:|As an AI model,)\s*",
            r"^(?:I hope this helps!|Let me know if you need anything else!|Feel free to ask!)\s*",
            r"\b(?:Please note that|It is important to remember that)\b"
        ]
        res = text
        for p in patterns:
            res = re.sub(p, "", res, flags=re.IGNORECASE | re.MULTILINE)
        return res.strip()

    def transplanter_heuristic_pass(self, draft_thought: str, draft_response: str) -> Dict[str, str]:
        """Fast offline heuristic refinement without invoking heavy LLM inference."""
        cleaned_response = self.clean_filler_phrases(draft_response)
        return {
            "thought": draft_thought.strip(),
            "response": cleaned_response
        }

