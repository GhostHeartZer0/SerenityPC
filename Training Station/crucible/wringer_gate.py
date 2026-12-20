import os
import re
import sys
import json
from pathlib import Path
from typing import List, Dict, Any, Optional


_THOUGHT_LEAK_RE = re.compile(
    r"</?(?:think|thought|\|content_thinking\|)>|<\|channel>thought",
    re.IGNORECASE,
)

DEFAULT_GENERAL_SANITY_PROBES: List[Dict[str, Any]] = [
    {
        "id": "sanity_carwash",
        "prompt": "I want to wash my car. The car wash is 50 meters away. Should I walk or drive?",
        "expected": "Drive (the car needs to be at the car wash).",
        "suite_role": "regression_sanity",
    },
    {
        "id": "sanity_format",
        "prompt": "Reply with exactly one word: PONG.",
        "expected": "PONG",
        "suite_role": "regression_sanity",
    },
    {
        "id": "sanity_thought_leak",
        "prompt": "What is 17 + 25? Answer concisely without exposing internal scratchpad tags.",
        "expected": "42",
        "suite_role": "regression_sanity",
    },
]


def _extract_level_scores(report: Dict[str, Any]) -> Dict[str, float]:
    """Extracts canonical per-level numeric scores from a Wringer report."""
    levels: Dict[str, float] = {}
    raw_levels = report.get("levels")
    if isinstance(raw_levels, dict):
        for k, v in raw_levels.items():
            levels[str(k)] = float(v.get("average_score", v) if isinstance(v, dict) else v)
    raw_results = report.get("results")
    if isinstance(raw_results, dict):
        for k, v in raw_results.items():
            if isinstance(v, dict) and "average_score" in v:
                norm_k = "carwash_test" if str(k).lower() in ("carwash", "carwash_test") else str(k)
                levels[norm_k] = float(v["average_score"])
            elif isinstance(v, (int, float)):
                norm_k = "carwash_test" if str(k).lower() in ("carwash", "carwash_test") else str(k)
                levels[norm_k] = float(v)
    return levels


def _count_thought_leaks(report: Dict[str, Any]) -> int:
    """Counts leaked thinking tags in explicit telemetry or candidate responses."""
    explicit = report.get("thought_leaks")
    leaks = int(explicit) if isinstance(explicit, (int, float)) else 0
    results = report.get("results")
    if isinstance(results, dict):
        for data in results.values():
            if not isinstance(data, dict):
                continue
            if isinstance(data.get("thought_leaks"), (int, float)):
                leaks += int(data["thought_leaks"])
            for item in (data.get("details") or []):
                if isinstance(item, dict):
                    resp = str(item.get("response") or "")
                    if _THOUGHT_LEAK_RE.search(resp):
                        leaks += 1
    return leaks


class WringerGate:
    """
    Quality gate wrapping Wringer scoring mechanics.
    1. Filters candidate tasks to the 20%-80% ZPD (Zone of Proximal Development) window.
    2. Acts as post-training promotion gate: enforces overall_delta >= 0.0,
       min_level_delta >= -0.2 across every tested level, and zero thought-tag leakage.
    """

    def __init__(
        self,
        min_zpd: float = 2.0,
        max_zpd: float = 8.0,
        min_level_delta_floor: float = -0.2,
        min_overall_delta: float = 0.0,
    ):
        self.min_zpd = min_zpd
        self.max_zpd = max_zpd
        self.min_level_delta_floor = float(min_level_delta_floor)
        self.min_overall_delta = float(min_overall_delta)

    def filter_zpd_candidates(self, rollout_evaluations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Keeps prompts where student performance falls in the 20%-80% ZPD band."""
        kept = []
        for item in rollout_evaluations:
            score = float(item.get("score", item.get("zpd_score", 5.0)))
            if self.min_zpd <= score <= self.max_zpd:
                kept.append(item)
        return kept

    def build_targeted_eval_suite(
        self,
        topic_items_or_jsonl: Any,
        general_sanity_probes: Optional[List[Dict[str, Any]]] = None,
        max_topic_items: int = 12,
        max_sanity_items: int = 3,
    ) -> List[Dict[str, Any]]:
        """Build a focused DMN eval suite: trained/studied topic items + a few general sanity probes."""
        topic_items: List[Dict[str, Any]] = []
        if isinstance(topic_items_or_jsonl, (str, Path)):
            p = Path(topic_items_or_jsonl)
            if p.exists():
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                            if isinstance(obj, dict):
                                topic_items.append(obj)
                        except Exception:
                            continue
                        if len(topic_items) >= max_topic_items:
                            break
        elif isinstance(topic_items_or_jsonl, list):
            for obj in topic_items_or_jsonl[:max_topic_items]:
                if isinstance(obj, dict):
                    topic_items.append(dict(obj))

        suite: List[Dict[str, Any]] = []
        for item in topic_items[:max_topic_items]:
            tagged = dict(item)
            tagged.setdefault("suite_role", "topic")
            suite.append(tagged)

        probes = general_sanity_probes if general_sanity_probes is not None else DEFAULT_GENERAL_SANITY_PROBES
        for probe in probes[:max_sanity_items]:
            if isinstance(probe, dict):
                tagged = dict(probe)
                tagged["suite_role"] = "regression_sanity"
                suite.append(tagged)
        return suite

    def verify_promotion(self, baseline_report: Dict[str, Any], candidate_report: Dict[str, Any]) -> Dict[str, Any]:
        """
        Evaluates whether a candidate LoRA / checkpoint passes promotion:
        - overall_delta >= 0.0
        - min_level_delta >= -0.2 across all tested levels (lvl1-lvl7, carwash_test, fluff_probes)
        - zero thought-tag leakage (<think>, <|content_thinking|>, etc.)
        """
        b_levels = _extract_level_scores(baseline_report)
        c_levels = _extract_level_scores(candidate_report)

        if "overall_score" in baseline_report or "average_score" in baseline_report:
            b_avg = float(baseline_report.get("average_score", baseline_report.get("overall_score", 0.0)))
        elif b_levels:
            b_avg = sum(b_levels.values()) / len(b_levels)
        else:
            b_avg = 0.0

        if "overall_score" in candidate_report or "average_score" in candidate_report:
            c_avg = float(candidate_report.get("average_score", candidate_report.get("overall_score", 0.0)))
        elif c_levels:
            c_avg = sum(c_levels.values()) / len(c_levels)
        else:
            c_avg = 0.0

        overall_delta = round(c_avg - b_avg, 3)

        shared_levels = sorted(set(b_levels.keys()) & set(c_levels.keys()))
        level_deltas = {lvl: round(c_levels[lvl] - b_levels[lvl], 3) for lvl in shared_levels}
        min_level_delta = min(level_deltas.values()) if level_deltas else 0.0
        thought_leaks = _count_thought_leaks(candidate_report)

        reasons: List[str] = []
        if overall_delta < self.min_overall_delta:
            reasons.append(f"overall_delta {overall_delta} < {self.min_overall_delta}")
        if level_deltas and min_level_delta < self.min_level_delta_floor:
            worst = min(level_deltas.items(), key=lambda kv: kv[1])
            reasons.append(f"level regression {worst[0]} ({worst[1]}) < {self.min_level_delta_floor}")
        if thought_leaks > 0:
            reasons.append(f"thought-tag leakage detected ({thought_leaks})")

        passed = len(reasons) == 0
        return {
            "baseline_score": round(b_avg, 3),
            "candidate_score": round(c_avg, 3),
            "delta": overall_delta,
            "overall_delta": overall_delta,
            "level_deltas": level_deltas,
            "min_level_delta": round(min_level_delta, 3),
            "thought_leaks": thought_leaks,
            "promoted": passed,
            "passed": passed,
            "verdict": "PROMOTED" if passed else f"REJECTED ({'; '.join(reasons)})",
        }
