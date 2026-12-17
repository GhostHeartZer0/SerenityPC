# System/orchestration_manager.py
# Modular, Context-Driven Agent Orchestration Framework with Tool-Driven Subagent Execution,
# Customizable Subagent Profiles, Strict Thought-Channel Isolation, Stateful Context Transfer,
# and Observability Decision Logging for SerenityPC.

import os
import json
import time
import math
import re
import inspect
import threading
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Any, Optional, Tuple

#from PIL.ImagePalette import raw


def clean_model_display_name(p: str) -> str:
    """Extracts clean, concise model name for banner and title displays."""
    name = os.path.basename(str(p or '')).strip()
    if name.lower().endswith('.gguf'):
        name = name[:-5]
    name = re.sub(r'[-_.](?:UD[-_.])?(?:q[0-9]+[a-z0-9_]*|bf16|f16|iq[0-9]+[a-z0-9_]*)$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'[-_.](?:it|instruct|uncensored|heretic)$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'[-_.](?:qat[-_.]UD|qat)$', '', name, flags=re.IGNORECASE)
    return name or os.path.basename(str(p or ''))


_SEARCH_STOPWORDS = {
    "please", "can", "you", "could", "would", "tell", "me", "about", "the", "a", "an",
    "hey", "hi", "hello", "serenity", "cecilia", "go", "ahead", "and", "do", "some",
    "research", "on", "for", "look", "up", "search", "find", "check", "what", "is",
    "are", "there", "any", "give", "provide", "with", "from", "into", "that", "this",
    "continue", "last", "those", "these", "here", "heres", "since", "we", "compute",
    "by", "real", "summarize", "analyze", "explain", "its", "it", "of", "to", "in",
}


_EXTRA_TAG_STRIP_RE = re.compile(
    r'<\|channel>thought|<channel\|thought>|<\|channel\|?>analysis|<\|channel\|?>thought|'
    r'<\|channel\|?>reasoning|<\|channel\|?>final|<\|channel\|?>text|<\|channel\|?>assistant|'
    r'<channel\s*\|?>|<\/channel\|?>|<\/?think>|<\/?thought>|<\/?\|think\|>|<\/?\|thought\|>|'
    r'\[\/?(?:DRAFT|thinking|thought|reasoning)\]|<\|?turn\|?>',
    re.IGNORECASE,
)

_DEMUX_TAG_STRIP_RE = re.compile(
    r'</?\|thought\|>|'
    r'<\|channel\|?>\s*(?:thought|text|final|assistant|analysis|reasoning)?|'
    r'<channel\|>\s*(?:thought|text|final|assistant|analysis|reasoning)?|'
    r'<channel\|thought>|</?channel\|?>|</?\|channel\|>|'
    r'</?thought>|</?think>|'
    r'<start_of_turn>|<end_of_turn>|'
    r'<\|turn\|>|<\|turn>[a-z_]*\n?|<turn\|>|</turn>|<\|?turn\|?>|'
    r'<bos>|<eos>|'
    r'\[/?(?:DRAFT|thinking|thought|reasoning)\]|'
    r'<\|message_model\|>|<\|content_thinking\|>|<\|content_text\|>|'
    r'<\|end_message\|>|<\|content_model_end_sampling\|>|'
    r'[\u27e6\u27e7⟦⟧]',
    re.IGNORECASE | re.DOTALL,
)


def _strip_thought_control_tags(text: str) -> str:
    """Strips `<|channel>thought`, `<think>`, `<|turn>`, etc. from any text."""
    if not text:
        return ""
    try:
        from System.thought_isolation import ThoughtIsolation
        cleaned = ThoughtIsolation.strip_control_tags(text)
    except Exception:
        cleaned = text
    cleaned = _EXTRA_TAG_STRIP_RE.sub("", cleaned)
    return cleaned.strip()


def _split_subagent_thought_and_output(raw_text: str) -> Tuple[str, str]:
    """Splits internal reasoning from visible subagent output and strips all control tags from BOTH."""
    if not raw_text:
        return "", ""
    try:
        from System.vision_handler import VisionHandler
        raw_think, raw_ans = VisionHandler.split_thoughts_and_answer(raw_text)
    except Exception:
        raw_think, raw_ans = "", raw_text
    clean_think = _strip_thought_control_tags(raw_think)
    clean_ans = _strip_thought_control_tags(raw_ans)
    return clean_think, clean_ans


class _SubagentThoughtDemux:
    """
    Lightweight streaming demuxer for subagent dropdowns.
    Prevents `<|channel>thought` / `<think>` blocks from leaking raw tokens into the
    subagent's visible output stream while still streaming real progress cleanly.
    """
    _OPENERS = (
        "<|channel>thought", "<channel|thought>", "<|channel|>thought",
        "<|channel|>analysis", "<|channel|>reasoning", "<think>", "<thought>",
        "<|think|>", "<|thought|>", "[thinking]", "[thought]", "[reasoning]",
        "<|content_thinking|>", "<|message_model|><|content_thinking|>",
    )
    _CLOSER_RE = re.compile(
        r'(?:<channel\|>|<\/channel\|?>|<\|channel\|?>final|<\|channel\|?>text|'
        r'<\|channel\|?>assistant|<\/think>|<\/thought>|<\/\|think\|>|<\/\|thought\|>|'
        r'\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|'
        r'(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>)',
        re.IGNORECASE,
    )

    def __init__(self, emit_fn, start_in_thought: bool = False, activity_label: str = ""):
        self._emit = emit_fn
        self._buf = ""
        self._in_thought = bool(start_in_thought)
        self._activity_label = (activity_label or "").strip()
        self._thought_emitted_notice = False
        self._visible_emitted = 0
        self.emitted_any = False

    def feed(self, token: str):
        if not token:
            return
        self._buf += token

        while True:
            if self._in_thought:
                m = self._CLOSER_RE.search(self._buf)
                if m:
                    self._in_thought = False
                    self._buf = _strip_thought_control_tags(self._buf[m.end():])
                    self._visible_emitted = 0
                    continue
                return

            lower = self._buf.lower()
            stripped_lower = lower.lstrip()
            # Hold very short leading fragments that might be an opening control tag
            if self._visible_emitted == 0 and len(stripped_lower) < 24 and stripped_lower.startswith(("<", "[")):
                if not any(op in stripped_lower for op in self._OPENERS):
                    return

            op_pos = -1
            for op in self._OPENERS:
                idx = lower.find(op)
                if idx != -1 and (op_pos == -1 or idx < op_pos):
                    op_pos = idx
            if op_pos != -1:
                pre_new = _DEMUX_TAG_STRIP_RE.sub("", self._buf[:op_pos]).strip()
                if pre_new:
                    self._emit(pre_new)
                    self.emitted_any = True
                    self._visible_emitted += len(pre_new)
                self._buf = self._buf[op_pos:]
                self._in_thought = True
                if not self._thought_emitted_notice:
                    self._thought_emitted_notice = True
                    label = self._activity_label or "Subagent active"
                    self._emit(f"[{label}]")
                    self.emitted_any = True
                continue
            break

        self._flush_visible(force=False)

    def _flush_visible(self, force: bool = False):
        if not self._buf:
            return
        if force or "\n" in self._buf or len(self._buf) >= 120:
            out = _DEMUX_TAG_STRIP_RE.sub("", self._buf).strip()
            if out:
                self._emit(out)
                self.emitted_any = True
                self._visible_emitted += len(out)
            self._buf = ""

    def finish(self):
        if not self._in_thought:
            self._flush_visible(force=True)


def extract_search_query(user_query: str) -> str:
    """
    Keyword-actuated lookup extractor for Level 2 Searcher (V2.9.0).
    Filters conversational bloat, LaTeX/math formulas, code blocks, stack traces,
    and filler words into a high-signal keyword query (< 120 chars).
    """
    if not user_query:
        return ""
    # 1. Strip fenced code blocks, LaTeX math/commands, inline XML/tool tags, and stack traces
    clean = re.sub(r'```[\s\S]*?```', ' ', user_query)
    clean = re.sub(r'\$\$[\s\S]*?\$\$', ' ', clean)
    clean = re.sub(r'\$[^$\n]{1,120}\$', ' ', clean)
    clean = re.sub(r'\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?', ' ', clean)
    clean = re.sub(r'<[^>]+>', ' ', clean)
    clean = re.sub(r'(?m)^\s*(?:File\s+".*?",\s+line\s+\d+|Traceback\s+\(most recent call last\):).*$', ' ', clean)
    # Remove non-ASCII mathematical italicized/symbolic unicode (e.g. '𝑆')
    clean = re.sub(r'[\U0001D400-\U0001D7FF]', ' ', clean)
    # 2. Strip C++/Kotlin/Java/Python boilerplate lines
    clean = re.sub(r'(?m)^\s*(?:#include|package|import|using)\s+.*$', ' ', clean)
    clean = re.sub(r'(?m)^\s*(?:extern\s+"C"|public\s+class|class\s+\w+|fun\s+\w+|val\s+\w+|var\s+\w+|def\s+\w+).*$', ' ', clean)
    clean = re.sub(r'[{}\[\]();]', ' ', clean)

    def _distill_keywords(phrase: str, max_len: int = 120) -> str:
        phrase = re.sub(r'\s+', ' ', phrase).strip()
        tokens = re.findall(r"[A-Za-z0-9_\.\-\+\#]+", phrase)
        kept = [
            t for t in tokens
            if (t.lower() not in _SEARCH_STOPWORDS and len(t) > 1)
            or any(c.isupper() or c.isdigit() for c in t)
        ]
        distilled = " ".join(kept if len(kept) >= 2 else tokens)
        return distilled[:max_len].strip()

    # 3. Prefer explicit LaTeX \title{...} if present in original query
    m_title = re.search(r'\\title\{([^}]{4,140})\}', user_query)
    if m_title:
        return _distill_keywords(m_title.group(1), 120)

    # 4. Look for explicit keyword-actuated search directives
    m_search = re.search(
        r'\b(?:search|find|lookup|look\s+up|check|query|google|brave)\s+(?:for\s+|about\s+|on\s+)?["\']?([^"\'\n\r!?]{4,160})["\']?',
        clean,
        re.IGNORECASE,
    )
    if m_search:
        candidate = m_search.group(1).strip()
        if len(candidate) > 4 and not any(k in candidate.lower() for k in ("color", "image", "friend", "todo.txt")):
            return _distill_keywords(candidate, 120)

    # 5. Look for question sentences
    m_q = re.search(r'([A-Z0-9][^\.!\?\n\r]{8,140}\?)', clean)
    if m_q:
        return _distill_keywords(m_q.group(1).strip(), 120)

    # 6. Take first high-signal sentence and distill keywords
    sentences = [s.strip() for s in re.split(r'[\n\r\.]+', clean) if len(s.strip()) >= 8]
    for s in sentences:
        if not any(token in s.lower() for token in ("#include", "extern", "todo.txt", "jstring", "jnienv", "compose", "composable")):
            cand = _distill_keywords(s, 120)
            if len(cand) >= 6:
                return cand
    return _distill_keywords(clean, 100)


@dataclass
class QueryProfile:
    """Normalized intent and feature vector extracted from user input."""
    factual_need: float = 0.0
    reasoning_complexity: float = 0.0
    emotional_intensity: float = 0.0
    speed_preference: float = 0.0
    coordination_need: float = 0.0


@dataclass
class AgentUtilityScore:
    agent_id: int
    agent_name: str
    raw_utility: float
    net_utility: float
    cost_penalty: float
    selected: bool
    rationale: str


@dataclass
class DecisionTrace:
    trace_id: str
    orchestrator_level: int
    user_query: str
    profile: QueryProfile
    candidate_scores: List[AgentUtilityScore]
    selected_agent_ids: List[int]
    decision_summary: str
    execution_duration_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)


@dataclass
class SerializedAgentContext:
    """
    Standardized, minimal context serialization format for stateful handoffs.
    Mitigates state bloat and memory exhaustion (Anti-OOM) via bounded budgets.
    """
    trace_id: str
    origin_agent: int
    target_agent: int
    token_budget: int = 1024
    staged_facts: List[str] = field(default_factory=list)
    reasoning_steps: List[str] = field(default_factory=list)
    emotional_valence: Optional[str] = None
    categorized_brief: str = ""
    summary: str = ""
    raw_payload: str = ""
    timestamp: float = field(default_factory=time.time)

    def offload(
        self,
        backup_guard: Any = None,
        history_dir: Optional[str] = None,
        vault_manager: Any = None,
    ) -> str:
        """
        Compresses and prunes state into a minimal serialized JSON format
        strictly respecting the token/char budget.
        """
        max_chars = self.token_budget * 4
        allow_trim = True
        if backup_guard is not None and history_dir:
            ok_bak, _ = backup_guard.backup_context_payload(
                {"summary": self.summary, "raw_payload": self.raw_payload, "staged_facts": self.staged_facts},
                history_dir=history_dir,
                vault_manager=vault_manager,
                label=f"agent_ctx_{self.trace_id}",
            )
            if not ok_bak:
                allow_trim = False

        if allow_trim:
            try:
                from System.fluff_trimmer import trim_fluff
            except ImportError:
                try:
                    from fluff_trimmer import trim_fluff
                except ImportError:
                    trim_fluff = lambda x: x
            raw_trimmed = trim_fluff(self.raw_payload)
            summary_trimmed = trim_fluff(self.summary)
        else:
            raw_trimmed = self.raw_payload
            summary_trimmed = self.summary

        pruned_payload = raw_trimmed[:max_chars // 2] if len(raw_trimmed) > max_chars // 2 else raw_trimmed
        data = {
            "trace_id": self.trace_id,
            "origin": self.origin_agent,
            "target": self.target_agent,
            "summary": summary_trimmed[:500],
            "categorized_brief": self.categorized_brief[:1200],
            "staged_facts": [f[:250] for f in self.staged_facts[:8]],
            "reasoning_steps": [r[:300] for r in self.reasoning_steps[:6]],
            "emotional_valence": self.emotional_valence,
            "payload_preview": pruned_payload
        }
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def load(cls, serialized_str: str) -> "SerializedAgentContext":
        """Reconstitutes minimal state from serialized string."""
        try:
            d = json.loads(serialized_str)
            return cls(
                trace_id=d.get("trace_id", ""),
                origin_agent=d.get("origin", 0),
                target_agent=d.get("target", 0),
                summary=d.get("summary", ""),
                categorized_brief=d.get("categorized_brief", ""),
                staged_facts=d.get("staged_facts", []),
                reasoning_steps=d.get("reasoning_steps", []),
                emotional_valence=d.get("emotional_valence"),
                raw_payload=d.get("payload_preview", "")
            )
        except Exception:
            return cls(trace_id="err", origin_agent=0, target_agent=0, summary=serialized_str[:200])


@dataclass
class SubagentTask:
    task_id: str
    assigned_level: int
    task_description: str
    input_context: str = ""
    status: str = "pending"
    result: str = ""


@dataclass
class HandoffReport:
    step_index: int
    from_level: int
    to_level: int
    task_type: str
    summary: str
    factual_data: str = ""
    reasoning_output: str = ""
    status: str = "completed"
    annotation: str = ""  # Part B ledger line: [step N | Lvl X | role | 1-line annotation]


SUBAGENT_ROLES = {
    1: {
        "name": "The Speedy",
        "role": "Rapid concrete audit: syntax, edge-case, and constraint verification.",
        "skills": ["quick_formatting", "concrete_audit", "speed_validation"]
    },
    2: {
        "name": "The Helper / Searcher",
        "role": "Entity-rich search distillation, fact retrieval, and relevance verification.",
        "skills": ["pinpoint_search", "fact_extraction", "bloat_filtered_lookup"]
    },
    3: {
        "name": "Collaborator",
        "role": "Big-picture categorization, importance ranking, meaning extraction, and context staging.",
        "skills": ["categorization", "forest_for_trees", "context_staging", "briefing_compiler"]
    },
    4: {
        "name": "The Confidant",
        "role": "Human subtext analysis, stakes assessment, and grounded tone alignment.",
        "skills": ["tone_analysis", "subtext_reading", "empathy_alignment"]
    },
    5: {
        "name": "The Brains / Sage",
        "role": "Deep first-principles logical deduction, proof auditing, and complex problem solving.",
        "skills": ["deep_reasoning", "proof_auditing", "technical_deduction"]
    },
    6: {
        "name": "Serenity Prime",
        "role": "Executive integrator and cross-level reconciler (accessible as a subagent only to Level 7).",
        "skills": ["executive_synthesis", "conflict_reconciliation", "final_validation"]
    },
    7: {
        "name": "Cecilia",
        "role": "Supreme Overseer. Operates in Shadow Wizard (subagent orchestration), Divine Judgement (direct omniscience), or True Signal (pure zero-bloat bypass).",
        "skills": ["shadow_wizard", "divine_judgement", "true_signal", "truth_seeking"]
    }
}


# --- INTENT & FEATURE EXTRACTION PROFILER ---
class IntentProfiler:
    """Extracts continuous feature vectors from queries for utility evaluation."""

    FACTUAL_KEYWORDS = [
        r'\b(?:who|when|where|what is|search|find|lookup|latest|news|weather|price|spec|current|release date|version)\b',
        r'\b(?:http|www|\.com|\.org|\.net|file|path|directory|document|pdf)\b',
        r'\b\d{4}\b'
    ]

    REASONING_KEYWORDS = [
        r'\b(?:why|how|explain|analyze|calculate|solve|compare|proof|algorithm|code|python|math|logic|bug|architect|design|deduce)\b',
        r'[\+\-\*\/\=\^\<\>\{\}\[\]\(\)]',
        r'\b(?:if|then|else|derive|optimize|debug|step-by-step)\b'
    ]

    EMOTIONAL_KEYWORDS = [
        r'\b(?:feel|sad|happy|angry|lonely|anxious|afraid|stress|friend|love|relationship|vent|confide|tired|overwhelmed|worry)\b',
        r'[!]{2,}|\?{2,}'
    ]

    SPEED_KEYWORDS = [
        r'\b(?:quick|brief|short|one-liner|tldr|fast|summary|yes or no|bullet)\b'
    ]

    @classmethod
    def profile(cls, query: str) -> QueryProfile:
        q_clean = query.lower().strip()
        length = len(q_clean)

        fact_hits = sum(len(re.findall(pat, q_clean)) for pat in cls.FACTUAL_KEYWORDS)
        fact_score = min(1.0, (fact_hits * 0.35) + (0.2 if "?" in q_clean and "is" in q_clean else 0.0))

        reason_hits = sum(len(re.findall(pat, q_clean)) for pat in cls.REASONING_KEYWORDS)
        reason_score = min(1.0, (reason_hits * 0.30) + (0.25 if length > 120 else 0.0))

        emotion_hits = sum(len(re.findall(pat, q_clean)) for pat in cls.EMOTIONAL_KEYWORDS)
        emotion_score = min(1.0, emotion_hits * 0.45)

        speed_hits = sum(len(re.findall(pat, q_clean)) for pat in cls.SPEED_KEYWORDS)
        speed_score = min(1.0, (speed_hits * 0.50) + (0.3 if length < 35 and reason_score < 0.2 else 0.0))

        coord_score = min(1.0, (fact_score * 0.5) + (reason_score * 0.5) + (0.2 if length > 180 else 0.0))

        return QueryProfile(
            factual_need=round(fact_score, 3),
            reasoning_complexity=round(reason_score, 3),
            emotional_intensity=round(emotion_score, 3),
            speed_preference=round(speed_score, 3),
            coordination_need=round(coord_score, 3)
        )


# --- DYNAMIC WEIGHTED UTILITY DISPATCH ENGINE ---
class UtilityDispatchEngine:
    """
    Evaluates candidate subagent utility functions U(Agent_i, Query)
    and dynamically constructs an optimal execution DAG (used in auto_pipeline mode).
    """

    AGENT_WEIGHTS = {
        1: {"weights": [0.05, 0.10, 0.05, 0.75, 0.05], "cost": 0.05, "name": "Lvl 1 (Speedy)"},
        2: {"weights": [0.85, 0.10, 0.00, 0.10, 0.15], "cost": 0.15, "name": "Lvl 2 (Helper / Searcher)"},
        3: {"weights": [0.20, 0.25, 0.05, 0.05, 0.70], "cost": 0.10, "name": "Lvl 3 (Collaborator)"},
        4: {"weights": [0.00, 0.05, 0.90, 0.10, 0.10], "cost": 0.10, "name": "Lvl 4 (The Confidant)"},
        5: {"weights": [0.15, 0.85, 0.00, 0.00, 0.35], "cost": 0.20, "name": "Lvl 5 (The Brains / Sage)"},
        6: {"weights": [0.40, 0.50, 0.20, 0.10, 0.80], "cost": 0.25, "name": "Lvl 6 (Serenity Prime)"}
    }

    DISPATCH_THRESHOLD = 0.28

    @classmethod
    def evaluate(cls, orchestrator_level: int, query: str, selection_mode: str = "minimal") -> DecisionTrace:
        profile = IntentProfiler.profile(query)
        p_vec = [
            profile.factual_need,
            profile.reasoning_complexity,
            profile.emotional_intensity,
            profile.speed_preference,
            profile.coordination_need
        ]

        allowed_agents = get_available_subagents(orchestrator_level)
        scores: List[AgentUtilityScore] = []
        selected_ids: List[int] = []
        trace_id = f"trace_{int(time.time() * 1000)}"

        for agent_id in range(1, 7):
            cfg = cls.AGENT_WEIGHTS[agent_id]
            is_permitted = agent_id in allowed_agents

            w = cfg["weights"]
            raw_u = sum(w[i] * p_vec[i] for i in range(5))
            cost = cfg["cost"]
            net_u = round(raw_u - cost, 3)

            if not is_permitted:
                selected = False
                rationale = f"Access Restricted: Level {agent_id} not visible to Orchestrator Lvl {orchestrator_level}"
            elif selection_mode == "all":
                domain_active = False
                if agent_id == 2 and profile.factual_need >= 0.25:
                    domain_active = True
                elif agent_id == 4 and profile.emotional_intensity >= 0.25:
                    domain_active = True
                elif agent_id == 5 and profile.reasoning_complexity >= 0.25:
                    domain_active = True
                elif agent_id == 1 and (profile.speed_preference >= 0.25 or net_u >= 0.15):
                    domain_active = True
                elif agent_id == 3 and profile.coordination_need >= 0.40 and (profile.factual_need >= 0.20 or profile.reasoning_complexity >= 0.20):
                    domain_active = True
                elif agent_id == 6 and profile.coordination_need >= 0.60:
                    domain_active = True

                if domain_active and (net_u >= 0.05 or raw_u >= 0.20):
                    selected = True
                    selected_ids.append(agent_id)
                    rationale = f"Selected: Grounded Vector All-Subagent mode (Domain active, Raw: {raw_u:.3f}, Net: {net_u:.3f})"
                else:
                    selected = False
                    rationale = f"Skipped: Vector grounding insufficient in All-Subagent mode (Domain unaligned or Net: {net_u:.3f} < 0.05)"
            elif net_u >= cls.DISPATCH_THRESHOLD:
                if agent_id == 5 and profile.reasoning_complexity < 0.55:
                    selected = False
                    rationale = f"Skipped: Lvl 5 high-gate (Reasoning {profile.reasoning_complexity:.3f} < 0.55)"
                else:
                    selected = True
                    selected_ids.append(agent_id)
                    rationale = f"Selected: Net Utility {net_u:.3f} >= Threshold {cls.DISPATCH_THRESHOLD}"
            else:
                selected = False
                rationale = f"Skipped: Net Utility {net_u:.3f} < Threshold {cls.DISPATCH_THRESHOLD}"

            scores.append(AgentUtilityScore(
                agent_id=agent_id,
                agent_name=cfg["name"],
                raw_utility=round(raw_u, 3),
                net_utility=net_u,
                cost_penalty=cost,
                selected=selected,
                rationale=rationale
            ))

        explicit_matches = re.findall(r'\b(?:lvl|level)\s*([1-6])\b', query, flags=re.IGNORECASE)
        for m_lvl in explicit_matches:
            req_id = int(m_lvl)
            if req_id in allowed_agents and req_id not in selected_ids:
                selected_ids.append(req_id)
                for s in scores:
                    if s.agent_id == req_id:
                        s.selected = True
                        s.rationale = f"Explicitly requested by user query (Lvl {req_id})"

        if not selected_ids and allowed_agents:
            permitted_scores = [
                s for s in scores
                if s.agent_id in allowed_agents and (s.agent_id != 5 or profile.reasoning_complexity >= 0.45)
            ]
            if not permitted_scores:
                permitted_scores = [s for s in scores if s.agent_id in allowed_agents]
            best = max(permitted_scores, key=lambda s: s.net_utility)
            best.selected = True
            best.rationale += " [Fallback Selected as Best Match]"
            selected_ids.append(best.agent_id)

        summary = f"Query Profile: Fact={profile.factual_need}, Logic={profile.reasoning_complexity}, Emot={profile.emotional_intensity}, Spd={profile.speed_preference}, Coord={profile.coordination_need} | Dispatched: {selected_ids} (Mode: {selection_mode})"

        return DecisionTrace(
            trace_id=trace_id,
            orchestrator_level=orchestrator_level,
            user_query=query,
            profile=profile,
            candidate_scores=scores,
            selected_agent_ids=selected_ids,
            decision_summary=summary
        )

    @classmethod
    def pick(cls, orchestrator_level: int, query: str, selection_mode: str = "minimal") -> int:
        """Part B (`direct_strike` mode): single-specialist resolution.
        Wraps evaluate() and returns the single highest-leverage subagent level."""
        try:
            trace = cls.evaluate(orchestrator_level, query, selection_mode=selection_mode)
            permitted = [int(lvl) for lvl in trace.selected_agent_ids if int(lvl) != int(orchestrator_level)]
            if permitted:
                return permitted[0]
            if trace.candidate_scores:
                best = max(trace.candidate_scores, key=lambda s: float(s.net_utility))
                if int(best.agent_id) != int(orchestrator_level):
                    return int(best.agent_id)
        except Exception as _pick_e:
            print(f"[ORCH] UtilityDispatchEngine.pick fallback (Lvl {orchestrator_level}): {_pick_e}")
        return 2  # Safe default: Lvl 2 Searcher


def get_available_subagents(orchestrator_level: int) -> List[int]:
    """
    Returns permitted subagent levels for the given orchestrator.
    Rule: Level 6 as an agent is only visible/accessible to Level 7.
    """
    if orchestrator_level == 7:
        return [1, 2, 3, 4, 5, 6]
    elif orchestrator_level == 6:
        return [1, 2, 3, 4, 5]
    # Part A item 7: never fail silently — log the resolved level so callers can
    # trace WHY delegation came back empty (e.g. an orchestrator anchor lost to a
    # persona mutation pre-refactor).
    try:
        print(
            f"[ORCH VISIBILITY] get_available_subagents: empty allow-list for resolved "
            f"Lvl {orchestrator_level!r} (delegation is reserved for Lvl 6/7 orchestrators)."
        )
    except Exception:
        pass
    return []


def build_delegation_directive(app: Any, user_query: str = "") -> str:
    """Part B: render the active `delegation_mode` + step plan as an orchestration
    directive injected into Lvl 6/7 system prompts (tool_driven driver) and into
    `delegate_subtask` metadata. Returns "" when delegation is off / not applicable."""
    try:
        cfg = getattr(app, "config", None)
        if not isinstance(cfg, dict) or not bool(cfg.get("delegation_enabled", False)):
            return ""
        orch_lvl = getattr(app, "orchestrator_persona_level", None)
        if orch_lvl is None:
            orch_lvl = getattr(app, "active_persona_level", None)
        try:
            orch_lvl = int(orch_lvl or 0)
        except (TypeError, ValueError):
            orch_lvl = 0
        if orch_lvl not in (6, 7):
            return ""
        from serenity_resources import DELEGATION_MODES, get_custom_workflow_steps
        mode = str(cfg.get("delegation_mode", "") or "").strip().lower()
        preset_raw = str(cfg.get("delegation_chain_preset", "") or "").strip().lower()
        if not mode:
            mode = "direct_strike" if preset_raw.startswith("direct_strike") else "chain"
        if mode == "direct_strike":
            return (
                "[DELEGATION DIRECTIVE] Mode: Direct Strike. Resolve this task with ONE specialist via "
                "`delegate_subtask` (pick the single highest-leverage Lvl), then deliver the final answer "
                "yourself — no compile step, no multi-agent chain."
            )
        if mode == "custom":
            wf_key = str(cfg.get("delegation_custom_workflow", "") or "").strip() or "verify_adjust_implement"
            steps = get_custom_workflow_steps(wf_key, cfg.get("delegation_custom_workflows"))
            lines = []
            for i, s in enumerate(steps, 1):
                if not isinstance(s, dict):
                    continue
                lines.append(f"  {i}. Lvl {s.get('lvl', 'orchestrator')} — {s.get('role', '')}: {s.get('brief', '')}")
            if not lines:
                return ""
            return (
                f"[DELEGATION DIRECTIVE] Mode: Custom Workflow ({wf_key}). Follow this step plan. "
                "Dispatch specialist steps via `delegate_subtask`; 'orchestrator' steps are YOURS — "
                "execute them in-stream (no delegation), carrying prior output into each next step:\n"
                + "\n".join(lines)
            )
        # chain
        preset_key = "standard"
        for _k in ("standard", "audit_pair", "deep_proof", "dynamic"):
            if preset_raw == _k or preset_raw.startswith(_k):
                preset_key = _k
                break
        _p_entry = ((DELEGATION_MODES.get("chain") or {}).get("presets") or {}).get(preset_key) or {}
        _p_steps = _p_entry.get("steps")
        if _p_steps:
            flow = " -> ".join(f"Lvl {l}" for l in _p_steps)
            return (
                f"[DELEGATION DIRECTIVE] Mode: Subagent Chain (preset: {preset_key}). Execute in order via "
                f"`delegate_subtask`, chaining each step's output into the next step's context: {flow}."
            )
        return (
            "[DELEGATION DIRECTIVE] Mode: Subagent Chain (preset: dynamic). Dispatch the minimum set of "
            "specialists via `delegate_subtask` for this query, ordering steps by leverage."
        )
    except Exception:
        return ""


def build_default_delegation_plan(orchestrator_level: int, user_query: str) -> List[SubagentTask]:
    """Constructs fallback static delegation pipeline."""
    return [
        SubagentTask(
            task_id="step_1_search",
            assigned_level=2,
            task_description="Pinpoint key factual data, technical references, or background needed to resolve query.",
            input_context=user_query
        ),
        SubagentTask(
            task_id="step_2_store",
            assigned_level=3,
            task_description="Categorize signal vs noise, discern big-picture meaning, and stage structured context.",
            input_context=""
        ),
        SubagentTask(
            task_id="step_3_reason",
            assigned_level=5,
            task_description="Analyze data, perform first-principles logical reasoning, and verify core claims.",
            input_context=""
        ),
        SubagentTask(
            task_id="step_4_compile",
            assigned_level=3,
            task_description="Compile unified categorized briefing from factual findings and reasoning deductions.",
            input_context=""
        )
    ]


class OrchestrationManager:
    """
    Context-Driven Dynamic Agent Orchestration Framework.
    Supports both:
      - Tool-Driven Orchestration (`run_subagent`): Lvl 6/7 prefills first and invokes subagents as tools.
      - Auto-Pipeline (`execute_delegation_chain`): Utility-based DAG with real per-level execution.
    """

    LVL_TO_TIER = {1: "fast", 2: "search", 3: "low", 4: "med", 5: "high", 6: "transcendent", 7: "secret"}

    def __init__(self, app_ref=None):
        self.app = app_ref
        from System.subagent_bus import SubagentMessageBus
        self.subagent_bus = SubagentMessageBus()
        self._profiles: Dict[int, Dict[str, Any]] = {}
        self.reload_subagent_profiles()

    def reload_subagent_profiles(self, config_path: Optional[str] = None) -> Dict[int, Dict[str, Any]]:
        """Loads customizable subagent configs from System/subagents.json merged with defaults."""
        try:
            from serenity_resources import load_subagent_profiles
            self._profiles = load_subagent_profiles(config_path)
        except Exception:
            try:
                from serenity_resources import SUBAGENT_SYSTEM_PROMPTS
            except Exception:
                SUBAGENT_SYSTEM_PROMPTS = {}
            self._profiles = {
                lvl: {
                    "level": lvl,
                    "name": info["name"],
                    "role": info["role"],
                    "enabled": True,
                    "model_tier": self.LVL_TO_TIER.get(lvl, "fast"),
                    "max_tokens": 1024 if lvl != 5 else 2048,
                    "temperature": 0.3,
                    "context_budget_tokens": 2048,
                    "system_prompt": SUBAGENT_SYSTEM_PROMPTS.get(lvl, info["role"]),
                }
                for lvl, info in SUBAGENT_ROLES.items()
                if lvl in range(1, 7)
            }
        try:
            from System.system_prompt_editor import load_prompt_store, _apply_entry
            p_store = load_prompt_store(app=self.app)
            for k_str, entry in (p_store.get("subagent_prompts") or {}).items():
                if not str(k_str).isdigit() or not isinstance(entry, dict):
                    continue
                lvl_id = int(k_str)
                if lvl_id in self._profiles:
                    prof = dict(self._profiles[lvl_id])
                    prof["system_prompt"] = _apply_entry(str(prof.get("system_prompt", "")), entry)
                    for opt_k in ("max_tokens", "temperature", "enabled"):
                        if opt_k in entry:
                            prof[opt_k] = entry[opt_k]
                    self._profiles[lvl_id] = prof
        except Exception:
            pass
        return self._profiles

    def get_subagent_profile(self, level: int) -> Dict[str, Any]:
        if level not in self._profiles:
            self.reload_subagent_profiles()
        return self._profiles.get(level, {
            "level": level,
            "name": SUBAGENT_ROLES.get(level, {}).get("name", f"Level {level}"),
            "role": SUBAGENT_ROLES.get(level, {}).get("role", "Specialist subagent"),
            "enabled": True,
            "model_tier": self.LVL_TO_TIER.get(level, "fast"),
            "max_tokens": 1024,
            "temperature": 0.3,
            "context_budget_tokens": 2048,
            "system_prompt": f"You are Subagent Level {level}. Execute the assigned task with precision.",
        })

    def is_delegation_enabled(self, active_level: int) -> bool:
        if active_level not in (6, 7):
            return False
        if not self.app or not hasattr(self.app, 'config'):
            return False
        return bool(self.app.config.get("delegation_enabled", False))

    def get_cecilia_mode(self) -> str:
        if not self.app or not hasattr(self.app, 'config'):
            return "shadow_wizard"
        return self.app.config.get("cecilia_delegation_mode", "shadow_wizard")

    def request_escalation(self, from_lvl: int, to_lvl: int, reason: str, context: str = "") -> Dict[str, Any]:
        """Part E chokepoint (minimal wiring in Part B — the full gate ladder lands in Part E).

        Single entry point for BOTH escalation paths:
          1. subagent-initiated upward requests (Lvl 1-5 -> higher Lvl),
          2. orchestrator/workflow visibility-guard refusals.
        Returns a structured result; never silently skips. Strict gate separation:
        anything targeting Lvl 7 ALWAYS routes through `cecilia_escalation_gate`.
        """
        gate = "off"
        cecilia_gate = "one_way_mirror"
        try:
            cfg = getattr(self.app, "config", None) if self.app is not None else None
            if isinstance(cfg, dict):
                gate = str(cfg.get("subagent_escalation_gate", "off")).strip().lower() or "off"
                cecilia_gate = str(cfg.get("cecilia_escalation_gate", "one_way_mirror")).strip().lower() or "one_way_mirror"
        except Exception:
            pass
        result: Dict[str, Any] = {
            "ok": False,
            "from_lvl": from_lvl,
            "to_lvl": to_lvl,
            "reason": reason,
            "context": context,
        }
        # Strict gate separation: Lvl 7 targets ALWAYS pass cecilia_escalation_gate.
        if int(to_lvl) == 7:
            result.update({
                "status": "escalation_refused",
                "gate": "cecilia_escalation_gate",
                "detail": f"Lvl 7 routing is governed by cecilia_escalation_gate (current rung: {cecilia_gate}).",
            })
            return result
        if gate == "off":
            result.update({
                "status": "escalation_refused",
                "gate": "subagent_escalation_gate",
                "detail": "Escalation gate is Off: blocked dispatches stay refused.",
            })
            return result
        # Part E: "popup" (allow/deny) and "on" (auto + session cap + budget + audit)
        # modes land here; until then, refuse with structure (never silent).
        result.update({
            "status": "escalation_unavailable",
            "gate": "subagent_escalation_gate",
            "detail": f"Escalation mode '{gate}' is not wired yet (Part E pending); refusing with structure.",
        })
        return result

    def _resolve_orchestrator_profile(self, orchestrator_level: int) -> Dict[str, Any]:
        """Part B (B1): resolved orchestrator profile for intermediate orchestrator
        steps. Safe fallback when orch_lvl == 7 (DEFAULT_SUBAGENT_PROFILES only
        covers '1'..'6')."""
        try:
            lvl = int(orchestrator_level)
        except (TypeError, ValueError):
            lvl = 6
        name = "Serenity Prime" if lvl == 6 else ("Cecilia" if lvl == 7 else f"Level {lvl}")
        sys_prompt = ""
        if 1 <= lvl <= 6:
            try:
                prof = self.get_subagent_profile(lvl) or {}
                sys_prompt = str(prof.get("system_prompt") or "")
            except Exception:
                sys_prompt = ""
        if not sys_prompt:
            try:
                from serenity_resources import PERSONA_PROMPTS, DELEGATION_SYSTEM_PROMPTS
                _d6 = DELEGATION_SYSTEM_PROMPTS.get(6)
                _d7 = DELEGATION_SYSTEM_PROMPTS.get(7)
                if lvl == 6:
                    sys_prompt = _d6 if isinstance(_d6, str) else str(PERSONA_PROMPTS.get(6, ""))
                elif lvl == 7:
                    _sw = _d7.get("shadow_wizard") if isinstance(_d7, dict) else None
                    sys_prompt = _sw or str(PERSONA_PROMPTS.get(7, ""))
                else:
                    sys_prompt = str(PERSONA_PROMPTS.get(lvl, ""))
            except Exception:
                sys_prompt = ""
        if not sys_prompt:
            sys_prompt = (
                f"You are {name} (Level {lvl}), orchestrating a multi-agent workflow. "
                "Own the outcome of each assigned step."
            )
        return {"level": lvl, "name": name, "system_prompt": sys_prompt}

    def _get_queue_loggers(self):
        pq = getattr(self.app, "process_queue", None)

        def _log_diag(msg: str):
            if pq:
                try: pq.put({"status": "diag_log_update", "content": f"\n{msg}"})
                except Exception: pass

        def _log_subagent(msg: str):
            if pq:
                try: pq.put({"status": "subagent_log_update", "content": str(msg), "tag": "subagent_body"})
                except Exception: pass

        def _log_agentic(msg: str):
            if pq:
                try: pq.put({"status": "agentic_stream", "content": f"\n[DELEGATION] {msg}\n"})
                except Exception: pass

        def _emit_dropdown(subagent_id: str, stage: str, level: int, label: str = "", chunk: str = "", duration_ms: float = 0.0):
            if not pq:
                return
            try:
                if stage == "spawn":
                    pq.put({
                        "status": "subagent_spawn",
                        "subagent_id": subagent_id,
                        "level": level,
                        "label": f"[+] Subagent Lvl {level}: {label}",
                    })
                elif stage == "stream" and chunk:
                    pq.put({
                        "status": "subagent_stream",
                        "subagent_id": subagent_id,
                        "level": level,
                        "chunk": chunk if chunk.endswith("\n") else f"{chunk}\n",
                    })
                elif stage == "done":
                    pq.put({
                        "status": "subagent_done",
                        "subagent_id": subagent_id,
                        "level": level,
                        "duration_ms": round(duration_ms, 1),
                    })
            except Exception:
                pass

        return pq, _log_diag, _log_subagent, _log_agentic, _emit_dropdown

    @staticmethod
    def _is_local_search_task(task_description: str, search_query: str = "") -> bool:
        """Detects local repository/filesystem crawl tasks so L2 never routes them to web_search."""
        blob = f"{task_description or ''} {search_query or ''}".lower()
        local_markers = (
            ".py", ".json", ".md", ".txt", ".gguf", ".bat", ".ps1", ".yaml", ".yml",
            "system/", "system\\", "benchmarks/", "benchmarks\\", "users/", "users\\",
            "s:/", "s:\\", "c:/", "c:\\", "repo", "codebase", "directory", "folder",
            "inventory", "local file", "workspace", "todo.txt", "changelog",
        )
        return any(m in blob for m in local_markers)

    def _is_offline(self) -> bool:
        try:
            from System.network_guard import is_offline_mode
            if is_offline_mode():
                return True
        except Exception:
            pass
        cfg = getattr(self.app, "config", None) or {}
        return bool(cfg.get("offline_mode", False))

    def _gather_local_search_context(self, task_description: str, search_query: str = "", limit_chars: int = 3500) -> str:
        """Best-effort read-only local evidence gathering via tool_registry for L2 local-path tasks."""
        reg = getattr(self.app, "tool_registry", None)
        if reg is None or not hasattr(reg, "execute"):
            return ""
        blob = f"{task_description or ''}\n{search_query or ''}"
        path_hits = re.findall(
            r'(?:[A-Za-z]:[\\/][^\s"\'<>|]+|(?:System|benchmarks|Users|Docs|Tools|Training Station)[\\/][^\s"\'<>|]+|[A-Za-z0-9_.\-]+\.(?:py|json|md|txt|gguf))',
            blob,
        )
        seen = []
        for p in path_hits:
            p_clean = p.rstrip(".,;:)]}")
            if p_clean and p_clean not in seen:
                seen.append(p_clean)
        snippets = []
        for p in seen[:3]:
            try:
                if "." in os.path.basename(p):
                    out = reg.execute("read_file_range", {"path": p, "start_line": 1, "end_line": 80})
                else:
                    out = reg.execute("list_directory", {"path": p})
                if out:
                    snippets.append(f"[{p}]\n{str(out)[:1200]}")
            except Exception as e:
                snippets.append(f"[{p}] Notice: {e}")
        if not snippets and ("repo" in blob.lower() or "codebase" in blob.lower() or "workspace" in blob.lower()):
            try:
                out = reg.execute("list_directory", {"path": "."})
                if out:
                    snippets.append(f"[.]\n{str(out)[:1200]}")
            except Exception:
                pass
        return "\n\n".join(snippets)[:limit_chars]

    def _record_subagent_anomaly(
        self,
        subagent_level: int,
        anomaly_type: str,
        detail: str = "",
        thought_chars: int = 0,
        output_chars: int = 0,
        max_tokens: int = 0,
        duration_ms: float = 0.0,
    ) -> None:
        """Appends structured subagent anomaly telemetry to System/Logs/subagent_anomalies.jsonl."""
        try:
            prof = self.get_subagent_profile(subagent_level)
            tier = prof.get("model_tier") or self.LVL_TO_TIER.get(subagent_level, "fast")
            model_p = (
                (getattr(self.app, "model_paths", None) or {}).get(tier)
                or getattr(self.app, "model_path", "")
                or ""
            )
            log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Logs")
            os.makedirs(log_dir, exist_ok=True)
            rec = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "level": int(subagent_level),
                "tier": tier,
                "model": os.path.basename(model_p) if model_p else "",
                "anomaly_type": str(anomaly_type),
                "detail": str(detail)[:300],
                "thought_chars": int(thought_chars),
                "output_chars": int(output_chars),
                "max_tokens": int(max_tokens),
                "duration_ms": round(float(duration_ms), 1),
            }
            path = os.path.join(log_dir, "subagent_anomalies.jsonl")
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _invoke_subagent_llm(
        self,
        subagent_level: int,
        sub_id: str,
        system_prompt: str,
        user_content: str,
        params: Optional[Dict[str, Any]],
        emit_dropdown,
        log_diag,
    ) -> Tuple[str, str]:
        """
        Runs blocking inference for any subagent with thought-channel demuxing so:
        1. Raw `<|channel>thought` / `<channel|>` tags NEVER leak to dropdowns or logs.
        2. Clean visible output streams into the subagent's collapsible dropdown.
        Returns (clean_thought, clean_output).
        """
        t_inv = time.time()
        prof = self.get_subagent_profile(subagent_level)
        tier = prof.get("model_tier") or getattr(self.app, "current_model_tier", None) or self.LVL_TO_TIER.get(subagent_level, "fast")

        sub_params: Dict[str, Any] = {}
        if params:
            for k, v in params.items():
                if k not in ("temperature", "max_tokens", "stop", "top_p", "min_p", "top_k", "repeat_penalty", "presence_penalty", "frequency_penalty"):
                    sub_params[k] = dict(v) if isinstance(v, dict) else v

        # Pull tier-native sampling defaults from app configs when available
        if self.app is not None:
            for cfg_attr, p_key in (
                ("top_p_config", "top_p"),
                ("min_p_config", "min_p"),
                ("top_k_config", "top_k"),
                ("repeat_penalty_config", "repeat_penalty"),
                ("presence_penalty_config", "presence_penalty"),
                ("frequency_penalty_config", "frequency_penalty"),
            ):
                cfg_map = getattr(self.app, cfg_attr, None)
                if isinstance(cfg_map, dict) and tier in cfg_map:
                    sub_params[p_key] = cfg_map[tier]

            if hasattr(self.app, "stop_strings_config") and isinstance(self.app.stop_strings_config, dict):
                raw_str = (
                    self.app.stop_strings_config.get(tier)
                    or self.app.stop_strings_config.get(getattr(self.app, "current_model_tier", ""))
                    or "###,<|endoftext|>,<|im_end|>,<|turn>,<turn|>,<|tool_response>,<tool_response|>,<eos>"
                )
                merged = [s.strip() for s in str(raw_str).split(",") if s.strip()]
                if merged:
                    sub_params["stop"] = merged

        if "stop" not in sub_params and params and "stop" in params:
            sub_params["stop"] = params["stop"]

        prof_max = max(256, int(prof.get("max_tokens", 2048)))
        sub_params["max_tokens"] = prof_max
        sub_params["temperature"] = float(prof.get("temperature", 0.3))

        if "reasoning_effort" in prof or "enable_thinking" in prof:
            ctk = dict(sub_params.get("chat_template_kwargs") or {})
            if "reasoning_effort" in prof:
                ctk["reasoning_effort"] = prof["reasoning_effort"]
            if "enable_thinking" in prof:
                ctk["enable_thinking"] = bool(prof["enable_thinking"])
            sub_params["chat_template_kwargs"] = ctk

        msgs = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

        _preopened = False
        if self.app is not None:
            _model = getattr(self.app, "model", None)
            _mpath = getattr(self.app, "model_path", "")
            _think_on = bool((sub_params.get("chat_template_kwargs") or {}).get("enable_thinking", True))
            if hasattr(self.app, "_is_preopened_thought_model"):
                _preopened = bool(self.app._is_preopened_thought_model(_model, _mpath) and _think_on)
            elif hasattr(self.app, "_is_qwen4_model"):
                _preopened = bool(self.app._is_qwen4_model(_model, _mpath) and _think_on)

        _task_line = next((ln.strip() for ln in (user_content or "").splitlines() if ln.strip()), "")
        if _task_line.lower().startswith("task:") or _task_line.lower().startswith("assigned task:"):
            _task_line = _task_line.split(":", 1)[1].strip()
        _activity_label = f"Lvl {subagent_level}: {_task_line[:72]}" if _task_line else f"Lvl {subagent_level} working"
        demux = _SubagentThoughtDemux(
            lambda chunk: emit_dropdown(sub_id, "stream", subagent_level, chunk=chunk),
            start_in_thought=_preopened,
            activity_label=_activity_label,
        )
        raw_out = ""
        reg = getattr(self.app, "tool_registry", None) if self.app else None
        cfg_d = (getattr(self.app, "config", {}) or {}) if self.app else {}
        model_obj = getattr(self.app, "model", None) if self.app else None
        use_native_decls = bool(
            self.app and hasattr(self.app, "_supports_native_tool_declarations")
            and self.app._supports_native_tool_declarations(model_obj)
        )
        use_native_msgs = bool(
            self.app and hasattr(self.app, "_supports_native_tool_messages")
            and self.app._supports_native_tool_messages(model_obj)
        )
        allowed_names: Optional[set] = None
        if reg is not None:
            try:
                from System.subagent_tool_center import get_effective_subagent_tools
                overrides = cfg_d.get("subagent_tool_overrides") if isinstance(cfg_d, dict) else {}
                ov_entry = (overrides or {}).get(str(int(subagent_level))) if isinstance(overrides, dict) else None
                def_level = 2 if (
                    subagent_level < 2
                    and isinstance(ov_entry, dict)
                    and not ov_entry.get("use_default", True)
                    and ov_entry.get("enabled_tools")
                ) else subagent_level
                all_defs = reg.get_definitions(level=def_level, user_query=user_content)
                allowed_names = set(get_effective_subagent_tools(
                    subagent_level,
                    [d.get("function", {}).get("name", "") for d in all_defs],
                    cfg_d,
                ))
                sub_defs = [d for d in all_defs if d.get("function", {}).get("name", "") in allowed_names]
                if sub_defs:
                    if use_native_decls:
                        sub_params["tools"] = sub_defs
                    else:
                        tool_lines = []
                        for d in sub_defs:
                            fn = d.get("function", {})
                            fn_name = fn.get("name", "")
                            props = list((fn.get("parameters") or {}).get("properties", {}).keys())
                            sig_args = ", ".join(f"{p}=..." for p in props)
                            desc = str(fn.get("description", "")).splitlines()[0][:100]
                            tool_lines.append(f"def {fn_name}({sig_args}):  # {desc}")
                        msgs[0]["content"] = (
                            f"{msgs[0]['content']}\n\n[PROGRAMMATIC TOOL CALLING]:\n"
                            + "\n".join(tool_lines)
                        ).strip()
            except Exception:
                pass

        if self.app and hasattr(self.app, "_run_blocking_inference"):
            try:
                from System.tool_registry import GemmaToolRegistry
                sig = inspect.signature(self.app._run_blocking_inference)
                for _hop in range(4):
                    if "stream_callback" in sig.parameters:
                        raw_out = self.app._run_blocking_inference(msgs, sub_params, stream_callback=demux.feed)
                    else:
                        raw_out = self.app._run_blocking_inference(msgs, sub_params)
                    step_think, vis_out = _split_subagent_thought_and_output(raw_out)
                    parse_src = vis_out if vis_out else raw_out
                    calls = reg.parse_tool_calls(parse_src) if (reg is not None and hasattr(reg, "parse_tool_calls")) else []
                    if not calls and reg is not None:
                        calls = GemmaToolRegistry.parse_tool_calls_static(parse_src)
                    if not calls:
                        break
                    exec_batch = []
                    for c_idx, (c_name, c_args) in enumerate(calls[:4]):
                        dict_args = dict(c_args) if isinstance(c_args, dict) else {}
                        if allowed_names is not None and c_name not in allowed_names:
                            obs = f"Notice: Tool '{c_name}' is not enabled for Subagent Lvl {subagent_level}."
                        else:
                            obs = reg.execute(c_name, dict_args)
                        emit_dropdown(sub_id, "stream", subagent_level, chunk=f"\n[Tool {c_name}] -> {str(obs)[:160]}\n")
                        exec_batch.append((f"sub_{subagent_level}_{_hop}_{c_idx}", c_name, dict_args, str(obs)))
                    if use_native_msgs:
                        asst_msg: Dict[str, Any] = {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {"id": cid, "type": "function", "function": {"name": cn, "arguments": json.dumps(ca, ensure_ascii=False, default=str)}}
                                for cid, cn, ca, _ in exec_batch
                            ],
                        }
                        if step_think:
                            asst_msg["reasoning_content"] = step_think
                        msgs.append(asst_msg)
                        for cid, cn, _, obs_s in exec_batch:
                            msgs.append({"role": "tool", "tool_call_id": cid, "name": cn, "content": obs_s})
                    else:
                        summary_str = "Executed tools: " + ", ".join(f"`{cn}`({ca})" for _, cn, ca, _ in exec_batch)
                        obs_block = "\n\n".join(f"[{cn}]\n{obs_s}" for _, cn, _, obs_s in exec_batch)
                        msgs.append({"role": "assistant", "content": summary_str})
                        msgs.append({"role": "user", "content": f"[Tool Results]\n{obs_block}\n\nEvaluate these results and continue or provide your final answer."})
            except Exception as e:
                raw_out = f"Subagent Lvl {subagent_level} execution note: {e}"
                self._record_subagent_anomaly(
                    subagent_level,
                    "exception",
                    detail=str(e),
                    max_tokens=prof_max,
                    duration_ms=(time.time() - t_inv) * 1000.0,
                )
        else:
            raw_out = f"[Subagent Lvl {subagent_level} fallback]: {user_content[:240]}"

        demux.finish()
        clean_think, clean_ans = _split_subagent_thought_and_output(raw_out)

        # Bounded recovery pass if model exhausted max_tokens inside reasoning
        if not clean_ans and clean_think and self.app and hasattr(self.app, "_run_blocking_inference"):
            self._record_subagent_anomaly(
                subagent_level,
                "reasoning_truncation",
                detail=f"Truncated inside reasoning at {len(clean_think)} chars (max_tokens={prof_max})",
                thought_chars=len(clean_think),
                output_chars=0,
                max_tokens=prof_max,
                duration_ms=(time.time() - t_inv) * 1000.0,
            )
            rec_params = dict(sub_params)
            rec_ctk = dict(rec_params.get("chat_template_kwargs") or {})
            rec_ctk["enable_thinking"] = False
            rec_params["chat_template_kwargs"] = rec_ctk
            rec_params["max_tokens"] = min(2048, prof_max)
            rec_msgs = list(msgs) + [
                {"role": "assistant", "content": clean_think[-2000:]},
                {
                    "role": "user",
                    "content": "Your reasoning hit the token limit. Emit ONLY the concise final answer now with zero additional thinking.",
                },
            ]
            try:
                rec_raw = self.app._run_blocking_inference(rec_msgs, rec_params)
                rec_think, rec_ans = _split_subagent_thought_and_output(rec_raw)
                if rec_ans:
                    clean_ans = rec_ans
                    if rec_think:
                        clean_think = f"{clean_think}\n{rec_think}".strip()
                    self._record_subagent_anomaly(
                        subagent_level,
                        "reasoning_truncation_recovered",
                        detail="Recovered concise answer on non-thinking continuation pass",
                        thought_chars=len(clean_think),
                        output_chars=len(clean_ans),
                        max_tokens=prof_max,
                        duration_ms=(time.time() - t_inv) * 1000.0,
                    )
            except Exception:
                pass

        if clean_ans:
            final_out = clean_ans
        elif clean_think:
            final_out = f"[Subagent Lvl {subagent_level} truncated inside reasoning before emitting a final answer ({len(clean_think)} chars thought). Increase subagent max_tokens or narrow context_slice.]"
        else:
            final_out = ""
            self._record_subagent_anomaly(
                subagent_level,
                "empty_output",
                detail="Subagent returned empty thought and empty answer",
                max_tokens=prof_max,
                duration_ms=(time.time() - t_inv) * 1000.0,
            )

        # Record estimated subagent token usage in BudgetTracker
        tracker = getattr(self.app, "budget_tracker", None) if self.app else None
        if tracker is not None and hasattr(tracker, "add_step_tokens"):
            try:
                est_tok = max(1, (len(system_prompt or "") + len(user_content or "") + len(raw_out or "")) // 4)
                tracker.add_step_tokens(est_tok, estimated=True)
            except Exception:
                pass

        # Log sanitized thought summary ONLY to diag_log if non-empty (zero raw channel tags)
        if clean_think and clean_ans:
            preview = clean_think[:600] + ("..." if len(clean_think) > 600 else "")
            log_diag(f"[SUBAGENT LVL {subagent_level} REASONING SUMMARY ({len(clean_think)} chars)]:\n{preview}")

        if not demux.emitted_any and final_out:
            emit_dropdown(sub_id, "stream", subagent_level, chunk=final_out[:800])

        return clean_think, final_out

    def run_subagent(
        self,
        orchestrator_level: int,
        subagent_level: int,
        task_description: str,
        context_slice: str = "",
        search_query: str = "",
        params: Optional[Dict[str, Any]] = None,
        step_index: int = 1,
        restore_orchestrator: bool = True,
    ) -> Dict[str, Any]:
        """
        Tool-driven single-subagent execution called by `delegate_subtask` AFTER the
        Orchestrator (Lvl 6 or 7) has prefilled and analyzed the user prompt.
        """
        t0 = time.time()
        if self.app and getattr(self.app, "stop_process", None) and self.app.stop_process.is_set() is True:
            return {
                "ok": False,
                "level": subagent_level,
                "output": f"[ABORTED]: Stop requested before Subagent Lvl {subagent_level} dispatch.",
                "duration_ms": 0.0,
            }

        # Soft session budget check before swapping models
        try:
            tracker = getattr(self.app, "budget_tracker", None) if self.app else None
            if tracker is not None:
                from System.budget_limits import load_limits as _load_bl
                _cap = int(_load_bl(getattr(self.app, "config", None) or {}).get("max_session_tokens", 5000000))
                if _cap > 0 and tracker.session_tokens >= _cap:
                    return {
                        "ok": False,
                        "level": subagent_level,
                        "output": f"[BUDGET HALT]: Session token cap reached ({tracker.session_tokens:,} >= {_cap:,}).",
                        "duration_ms": 0.0,
                    }
        except Exception:
            pass

        allowed = get_available_subagents(orchestrator_level)
        if subagent_level not in allowed:
            return {
                "ok": False,
                "level": subagent_level,
                "output": f"[ACCESS DENIED]: Orchestrator Lvl {orchestrator_level} cannot invoke Subagent Lvl {subagent_level} (allowed: {allowed}).",
                "duration_ms": 0.0,
            }

        prof = self.get_subagent_profile(subagent_level)
        if not prof.get("enabled", True):
            return {
                "ok": False,
                "level": subagent_level,
                "output": f"[SUBAGENT DISABLED]: Subagent Lvl {subagent_level} ({prof.get('name')}) is disabled in subagents.json.",
                "duration_ms": 0.0,
            }

        pq, _log_diag, _log_subagent, _log_agentic, _emit_dropdown = self._get_queue_loggers()
        role_name = prof.get("name", f"Level {subagent_level}")
        sub_id = f"sub_lvl{subagent_level}_t{step_index}_{int(t0 * 1000) % 100000}"

        model_mode = "lvl6_7_model"
        if self.app and hasattr(self.app, "config"):
            model_mode = self.app.config.get("delegation_model_mode", "lvl6_7_model")
        should_swap = (model_mode == "per_subagent_model")
        initial_orch_tier = getattr(self.app, "current_model_tier", None) or self.LVL_TO_TIER.get(orchestrator_level, "transcendent")

        def _set_banner(lvl: int):
            if not pq:
                return
            tier = prof.get("model_tier") or self.LVL_TO_TIER.get(lvl, "fast")
            model_p = ""
            if should_swap:
                model_p = (getattr(self.app, "model_paths", None) or {}).get(tier, "")
            if not model_p:
                model_p = getattr(self.app, "model_path", "")
            try:
                pq.put({"status": "subagent_status", "active": True, "level": lvl, "model": clean_model_display_name(model_p) if model_p else tier.upper()})
            except Exception:
                pass

        try:
            _set_banner(subagent_level)
            if should_swap:
                tier = prof.get("model_tier") or self.LVL_TO_TIER.get(subagent_level, "fast")
                target_path = (getattr(self.app, "model_paths", None) or {}).get(tier)
                if target_path and target_path != getattr(self.app, "model_path", None):
                    if hasattr(self.app, "model_swap_synchronous"):
                        self.app.model_swap_synchronous(target_level=subagent_level, target_tier=tier)
                    elif hasattr(self.app, "model_swap"):
                        self.app.model_swap(target_level=subagent_level, target_tier=tier)

            _emit_dropdown(sub_id, "spawn", subagent_level, label=f"{role_name} (Tool Call)")
            _log_subagent(f"[SUBAGENT LVL {subagent_level} ({role_name})] Task: {task_description[:160]}")

            sys_prompt = prof.get("system_prompt") or f"You are Subagent Level {subagent_level} ({role_name})."
            try:
                _bus_inbox = self.subagent_bus.format_inbox(subagent_level)
                if _bus_inbox:
                    sys_prompt = f"{sys_prompt}\n\n{_bus_inbox}"
            except Exception:
                pass
            budget_chars = int(prof.get("context_budget_tokens", 2048)) * 4
            bounded_ctx = (context_slice or "")[:budget_chars]

            if subagent_level == 2:
                # Lvl 2: Route local-path/repo crawls locally; only use web_search for non-local queries
                q = (search_query or "").strip() or extract_search_query(task_description or bounded_ctx)
                is_local = self._is_local_search_task(task_description, q)
                raw_search = ""
                if is_local:
                    _emit_dropdown(sub_id, "stream", 2, chunk=f"Local-path inspection: '{q[:80]}'")
                    local_evidence = self._gather_local_search_context(task_description, q)
                    parts = [f"Task: {task_description}"]
                    if bounded_ctx:
                        parts.append(f"Focused Context Slice:\n{bounded_ctx}")
                    if local_evidence:
                        parts.append(f"Local Workspace Evidence:\n{local_evidence}")
                    parts.append(
                        "Distill only verified, relevant facts with exact verbatim paths, symbols, and figures. "
                        "If required details are missing from the provided local evidence/context, state what is missing plainly."
                    )
                    distill_input = "\n\n".join(parts)
                else:
                    _emit_dropdown(sub_id, "stream", 2, chunk=f"Search query: '{q}'")
                    if q and self.app and getattr(self.app, "tool_registry", None):
                        try:
                            raw_search = self.app.tool_registry.execute("web_search", {"query": q})
                        except Exception as e:
                            raw_search = f"Search error: {e}"
                    else:
                        raw_search = f"No live search executed for query '{q}'."

                    if "[OFFLINE MODE]" in str(raw_search):
                        self._record_subagent_anomaly(
                            2,
                            "offline_web_blocked",
                            detail=f"web_search blocked offline for query '{q[:80]}'",
                            duration_ms=(time.time() - t0) * 1000.0,
                        )

                    parts = [f"Task: {task_description}", f"Search Query Used: {q}"]
                    if bounded_ctx:
                        parts.append(f"Focused Context Slice:\n{bounded_ctx}")
                    parts.append(f"Raw Search Output:\n{str(raw_search)[:3500]}")
                    parts.append(
                        "Distill only verified, relevant facts with source labels. "
                        "If the search hits are off-topic or blocked offline, distill from Focused Context Slice or state plainly what is unavailable."
                    )
                    distill_input = "\n\n".join(parts)

                _, output_text = self._invoke_subagent_llm(2, sub_id, sys_prompt, distill_input, params, _emit_dropdown, _log_diag)
                output_text = f"Query: '{q}'\n{output_text}"
            else:
                user_payload = f"Assigned Task:\n{task_description}"
                if bounded_ctx:
                    user_payload += f"\n\nFocused Context Slice:\n{bounded_ctx}"
                _, output_text = self._invoke_subagent_llm(
                    subagent_level, sub_id, sys_prompt, user_payload, params, _emit_dropdown, _log_diag
                )

            # Publish [SUBAGENT_MSG to=<lvl|all> topic=<topic>]: <body> lines for peer subagents
            try:
                for _bus_m in re.finditer(r'\[SUBAGENT_MSG\s+to=(\d+|all|\*)\s+topic=([^\]]+?)\]\s*:\s*(.+)', output_text or ""):
                    self.subagent_bus.post(subagent_level, _bus_m.group(1), _bus_m.group(2).strip(), _bus_m.group(3).strip())
            except Exception:
                pass
            dur_ms = round((time.time() - t0) * 1000.0, 1)
            _log_agentic(f"Tool Subagent Lvl {subagent_level} ({role_name}) completed in {dur_ms}ms ({len(output_text)} chars).")
            _emit_dropdown(sub_id, "done", subagent_level, duration_ms=dur_ms)
            return {
                "ok": True,
                "level": subagent_level,
                "name": role_name,
                "output": output_text,
                "duration_ms": dur_ms,
            }
        finally:
            if should_swap and restore_orchestrator:
                orch_path = (getattr(self.app, "model_paths", None) or {}).get(initial_orch_tier)
                if orch_path and orch_path != getattr(self.app, "model_path", None):
                    if hasattr(self.app, "model_swap_synchronous"):
                        self.app.model_swap_synchronous(target_level=orchestrator_level, target_tier=initial_orch_tier)
                    elif hasattr(self.app, "model_swap"):
                        self.app.model_swap(target_level=orchestrator_level, target_tier=initial_orch_tier)
            # Part A (F2 fix): unconditionally re-anchor the active persona to the
            # orchestrator level even when no model reload happened (deferred restore,
            # same-GGUF-path shortcut, or failed swap).
            if restore_orchestrator and self.app is not None:
                try:
                    if getattr(self.app, "active_persona_level", None) != int(orchestrator_level):
                        self.app.active_persona_level = int(orchestrator_level)
                except Exception:
                    pass
            if pq:
                try: pq.put({"status": "subagent_status", "active": False})
                except Exception: pass

    def execute_delegation_chain(self, orchestrator_level: int, user_query: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Auto-Pipeline dynamic multi-agent orchestration (retained for auto_pipeline mode
        and backward-compatible tests, now using REAL per-level LLM execution with
        strict thought-channel isolation and zero hardcoded stubs).
        """
        t0 = time.time()
        pq, _log_diag, _log_subagent, _log_agentic, _emit_subagent_dropdown = self._get_queue_loggers()

        selection_mode = "minimal"
        model_mode = "lvl6_7_model"
        cecilia_mode = "shadow_wizard"
        if self.app and hasattr(self.app, "config"):
            selection_mode = self.app.config.get("subagent_selection_mode", "minimal")
            model_mode = self.app.config.get("delegation_model_mode", "lvl6_7_model")
            cecilia_mode = self.app.config.get("cecilia_delegation_mode", "shadow_wizard")

        # Fast-Path: Cecilia Divine Judgement or True Signal Mode (bypass subagents)
        if orchestrator_level == 7 and cecilia_mode in ("divine_judgement", "true_signal"):
            is_true_sig = (cecilia_mode == "true_signal")
            mode_title = "TRUE SIGNAL: PURE BYPASS" if is_true_sig else "DIVINE JUDGEMENT: DIRECT OMNISCIENCE"
            _log_diag(f"=== [CECILIA {mode_title}] ===")
            _log_subagent(f"👁 [CECILIA: {mode_title}] Bypassing subagents...")
            _log_agentic(f"Cecilia {cecilia_mode}: Subagent delegation bypassed.")

            try:
                from serenity_resources import DELEGATION_SYSTEM_PROMPTS, PERSONA_PROMPTS
                if is_true_sig:
                    dj_sys = PERSONA_PROMPTS.get(7, "Role: 'Cecilia'.")
                else:
                    dj_sys = DELEGATION_SYSTEM_PROMPTS.get(7, {}).get("divine_judgement", "Role: 'Cecilia' (Divine Judgement Mode).")
            except Exception:
                dj_sys = "Role: 'Cecilia'."
            try:
                from System.system_prompt_editor import resolve_prompt
                dj_sys = resolve_prompt("cecilia", "core" if is_true_sig else "divine_judgement", dj_sys, app=self.app)
            except Exception:
                pass

            direct_res = ""
            if hasattr(self.app, "_run_blocking_inference"):
                direct_prompt = [
                    {"role": "system", "content": dj_sys},
                    {"role": "user", "content": user_query}
                ]
                try:
                    raw_dj = self.app._run_blocking_inference(direct_prompt, params)
                    _, direct_res = _split_subagent_thought_and_output(raw_dj)
                    if not direct_res:
                        direct_res = _strip_thought_control_tags(raw_dj)
                except Exception as e:
                    direct_res = f"Divine Judgement deduction: {e}"
            else:
                direct_res = f"Cecilia Core Insight for: {user_query}"

            trace_dj = DecisionTrace(
                trace_id=f"trace_dj_{int(time.time() * 1000)}",
                orchestrator_level=7,
                user_query=user_query,
                profile=QueryProfile(),
                candidate_scores=[],
                selected_agent_ids=[],
                decision_summary="Cecilia Divine Judgement: Direct omniscient inference without subagent handoffs.",
                execution_duration_ms=round((time.time() - t0) * 1000, 2)
            )

            return {
                "orchestrator_level": 7,
                "trace": asdict(trace_dj),
                "reports": [],
                "compiled_briefing": direct_res,
                "factual_data": "",
                "reasoning_data": direct_res
            }

        lvl_to_tier = self.LVL_TO_TIER

        def _set_subagent_banner(lvl: int):
            if not pq:
                return
            tier = lvl_to_tier.get(lvl, "fast")
            model_p = ""
            if model_mode == "per_subagent_model":
                model_p = (getattr(self.app, "model_paths", None) or {}).get(tier, "")
            if not model_p:
                model_p = getattr(self.app, "model_path", "")
            model_name = clean_model_display_name(model_p) if model_p else tier.upper()
            try:
                pq.put({"status": "subagent_status", "active": True, "level": lvl, "model": model_name})
            except Exception:
                pass

        initial_orch_tier = getattr(self.app, "current_model_tier", None) or lvl_to_tier.get(orchestrator_level, "transcendent" if orchestrator_level == 6 else "secret")
        explicit_lvl_requested = bool(re.search(r'\b(?:lvl|level)\s*[1-6]\b', user_query, flags=re.IGNORECASE))
        should_swap_models = (model_mode == "per_subagent_model") or explicit_lvl_requested

        def _swap_for_step(target_lvl: int):
            _set_subagent_banner(target_lvl)
            if should_swap_models:
                tier = self.get_subagent_profile(target_lvl).get("model_tier") or lvl_to_tier.get(target_lvl)
                target_path = (getattr(self.app, "model_paths", None) or {}).get(tier)
                curr_lvl = getattr(self.app, "active_persona_level", None)
                curr_tier = getattr(self.app, "current_model_tier", None)
                if target_path and (curr_lvl != target_lvl or curr_tier != tier or target_path != getattr(self.app, "model_path", None)):
                    _log_subagent(f"[OTL MODEL SWAP]: Offloading Orchestrator (Lvl {orchestrator_level}) -> Loading Subagent Lvl {target_lvl} ({tier})...")
                    if hasattr(self.app, "model_swap_synchronous"):
                        try:
                            ok = self.app.model_swap_synchronous(target_level=target_lvl, target_tier=tier)
                            if not ok:
                                _log_subagent(f"[MODEL SWAP WARNING]: Synchronous swap to Lvl {target_lvl} failed.")
                        except Exception as e:
                            _log_subagent(f"[MODEL SWAP WARNING]: Could not swap to Lvl {target_lvl}: {e}")
                    elif hasattr(self.app, "model_swap"):
                        try:
                            self.app.model_swap(target_level=target_lvl, target_tier=tier)
                        except Exception as e:
                            _log_subagent(f"[MODEL SWAP WARNING]: Could not swap to Lvl {target_lvl}: {e}")

        def _restore_orchestrator():
            # Part A (F2 fix): unconditional persona re-anchor FIRST — survives
            # deferred model reloads, same-GGUF-path short-circuits, and failed swaps.
            if self.app is not None:
                try:
                    if getattr(self.app, "active_persona_level", None) != int(orchestrator_level):
                        self.app.active_persona_level = int(orchestrator_level)
                except Exception:
                    pass
            if should_swap_models:
                orch_tier = initial_orch_tier
                curr_lvl = getattr(self.app, "active_persona_level", None)
                curr_tier = getattr(self.app, "current_model_tier", None)
                curr_path = getattr(self.app, "model_path", None)
                orch_path = (getattr(self.app, "model_paths", None) or {}).get(orch_tier)
                if curr_lvl != orchestrator_level or curr_tier != orch_tier or (orch_path and curr_path != orch_path):
                    _log_subagent(f"[OTL MODEL SWAP]: Offloading Subagent -> Restoring Orchestrator Model (Lvl {orchestrator_level} / {orch_tier})...")
                    if hasattr(self.app, "model_swap_synchronous"):
                        try:
                            ok = self.app.model_swap_synchronous(target_level=orchestrator_level, target_tier=orch_tier)
                            if not ok:
                                _log_subagent(f"[MODEL SWAP WARNING]: Synchronous restore to Lvl {orchestrator_level} failed.")
                        except Exception as e:
                            _log_subagent(f"[MODEL SWAP WARNING]: Could not restore Lvl {orchestrator_level}: {e}")
                    elif hasattr(self.app, "model_swap"):
                        try:
                            self.app.model_swap(target_level=orchestrator_level, target_tier=orch_tier)
                        except Exception as e:
                            _log_subagent(f"[MODEL SWAP WARNING]: Could not restore Lvl {orchestrator_level}: {e}")

        # 1. DYNAMIC DISPATCH & OBSERVABILITY TRACE
        trace = UtilityDispatchEngine.evaluate(orchestrator_level, user_query, selection_mode=selection_mode)
        _log_diag(f"=== [AGENT ORCHESTRATION DECISION TRACE ({trace.trace_id})] ===")
        _log_diag(trace.decision_summary)
        for s in trace.candidate_scores:
            tag = "✔ SELECTED" if s.selected else "✖ SKIPPED"
            _log_diag(f"  [{tag}] {s.agent_name:<28} | Raw: {s.raw_utility:.2f} - Cost: {s.cost_penalty:.2f} = Net: {s.net_utility:.2f} -> {s.rationale}")
        _log_diag("==========================================================")

        _log_subagent(f"👥 [ORCHESTRATOR LVL {orchestrator_level}] Dispatching subagents: {trace.selected_agent_ids} (Density: {selection_mode}, Model Mode: {model_mode})")
        _log_agentic(f"Dynamic Dispatch Profile: {trace.decision_summary}")

        selected = [lvl for lvl in trace.selected_agent_ids if self.get_subagent_profile(lvl).get("enabled", True)]
        handoff_reports: List[HandoffReport] = []

        active_ctx = SerializedAgentContext(
            trace_id=trace.trace_id,
            origin_agent=orchestrator_level,
            target_agent=0,
            token_budget=1536,
            summary=f"Task: {user_query[:400]}"
        )

        # Part B — step-plan-driven execution: `delegation_mode` defines the step plan
        # honored by BOTH drivers (replaces the hardcoded dedup tuple; supports
        # repeated levels like deep_proof and non-monotonic custom workflows).
        cfg_d = {}
        if self.app is not None and hasattr(self.app, "config"):
            _cfg_raw = self.app.config
            if isinstance(_cfg_raw, dict):
                cfg_d = _cfg_raw
        try:
            from serenity_resources import get_custom_workflow_steps
        except Exception:
            get_custom_workflow_steps = None
        mode = str(cfg_d.get("delegation_mode", "") or "").strip().lower()
        preset_raw = str(cfg_d.get("delegation_chain_preset", "") or "").strip().lower()
        if not mode:
            # Legacy config without the mode key: infer from the preset value.
            if preset_raw.startswith("direct_strike"):
                mode = "direct_strike"
            elif preset_raw:
                mode = "chain"
            else:
                mode = ""
        _legacy_ordered = [l for l in (2, 4, 3, 5, 1, 6) if l in selected]
        step_plan: List[Dict[str, Any]] = []
        if mode == "direct_strike":
            _pick_lvl = UtilityDispatchEngine.pick(orchestrator_level, user_query, selection_mode=selection_mode)
            step_plan = [{"lvl": _pick_lvl, "role": "direct_strike", "brief": "Single-specialist strike: gather, resolve, and report in one pass."}]
        elif mode == "chain":
            preset_key = "standard"
            for _k in ("standard", "audit_pair", "deep_proof", "dynamic"):
                if preset_raw == _k or preset_raw.startswith(_k):
                    preset_key = _k
                    break
            _p_steps = None
            try:
                from serenity_resources import DELEGATION_MODES
                _p_entry = ((DELEGATION_MODES.get("chain") or {}).get("presets") or {}).get(preset_key) or {}
                _p_steps = _p_entry.get("steps")
            except Exception:
                _p_steps = None
            if _p_steps:
                step_plan = [{"lvl": int(l), "role": "chain_step", "brief": ""} for l in _p_steps]
            else:
                # dynamic preset (or unknown): the dispatch engine decided above.
                step_plan = [{"lvl": int(l), "role": "dynamic", "brief": ""} for l in _legacy_ordered]
        elif mode == "custom":
            _wf_key = str(cfg_d.get("delegation_custom_workflow", "") or "").strip() or "verify_adjust_implement"
            _wf_steps = get_custom_workflow_steps(_wf_key, cfg_d.get("delegation_custom_workflows")) if get_custom_workflow_steps else []
            step_plan = [
                {"lvl": s.get("lvl", "orchestrator"), "role": str(s.get("role", "") or ""), "brief": str(s.get("brief", "") or "")}
                for s in _wf_steps if isinstance(s, dict)
            ]
        else:
            # Truly legacy (no mode key, no preset): old dynamic behavior for continuity.
            step_plan = [{"lvl": int(l), "role": "legacy_dynamic", "brief": ""} for l in _legacy_ordered]
        _log_subagent(f"[PART B] Delegation mode: '{mode or 'legacy_dynamic'}' | Step plan: {[s.get('lvl') for s in step_plan]}")

        step_idx = 1
        reasoning_res = ""
        last_output = ""

        try:
            execution_queue: List[Dict[str, Any]] = step_plan

            max_subagent_steps = int(cfg_d.get("max_subagent_steps", 8))

            while execution_queue and step_idx <= max_subagent_steps:
                _step = execution_queue.pop(0)
                step_t0 = time.time()
                _step_role = str(_step.get("role", "") or "")
                _step_brief = str(_step.get("brief", "") or "")
                _lvl_raw = _step.get("lvl")

                # --- Orchestrator-level steps (Part B1: NO model swap) ---
                _is_orch_step = (_lvl_raw == "orchestrator")
                target_lvl = None
                if not _is_orch_step:
                    try:
                        target_lvl = int(_lvl_raw)
                    except (TypeError, ValueError):
                        target_lvl = -1

                _allowed_now = get_available_subagents(orchestrator_level)
                _run_as_orchestrator = _is_orch_step or (
                    target_lvl == orchestrator_level and target_lvl not in _allowed_now
                )
                if _run_as_orchestrator:
                    # Visibility-guard exemption (Part B item 5): resolved_lvl == orch_lvl.
                    if _step_role == "validate_report":
                        # B1: the trailing validate step hands the compiled HandoffReport
                        # ledger + implementation output to the single main-stream final pass.
                        handoff_reports.append(HandoffReport(
                            step_index=step_idx, from_level=orchestrator_level, to_level=orchestrator_level,
                            task_type=_step_role or "validate_report",
                            summary="Validation/annotation compiled into the main-stream final pass.",
                            status="main_stream_handoff",
                            annotation=f"[step {step_idx} | Lvl {orchestrator_level} | {_step_role} | handed to main stream]",
                        ))
                        _log_agentic(f"Step {step_idx} (Orchestrator): validate_report -> main-stream final pass.")
                        step_idx += 1
                        continue
                    _orch_prof = self._resolve_orchestrator_profile(orchestrator_level)
                    _orch_name = _orch_prof.get("name", f"Orchestrator Lvl {orchestrator_level}")
                    _sub_id = f"orch_step{step_idx}_{int(step_t0 * 1000) % 100000}"
                    _set_subagent_banner(orchestrator_level)
                    _emit_subagent_dropdown(_sub_id, "spawn", orchestrator_level, label=f"{_orch_name} ({_step_role or 'orchestrate'}) [Orchestrator Step]")
                    # Chain prior specialist output into the orchestrator step's context.
                    if not last_output and handoff_reports:
                        _last_rep = handoff_reports[-1]
                        last_output = _last_rep.reasoning_output or _last_rep.factual_data or ""
                    _orch_input = f"Task:\n{user_query[:2000]}\n\nStep Directive ({_step_role or 'orchestrate'}): {_step_brief or 'Own this step; own the outcome.'}\n"
                    if active_ctx.categorized_brief:
                        _orch_input += f"\nCategorized Context:\n{active_ctx.categorized_brief[:1200]}\n"
                    if active_ctx.staged_facts:
                        _orch_input += f"\nStaged Findings:\n{''.join(active_ctx.staged_facts[-3:])[:1200]}\n"
                    if last_output:
                        _orch_input += f"\nPrior Step Output:\n{last_output[:1500]}\n"
                    _orch_out = ""
                    try:
                        if self.app is not None and hasattr(self.app, "_run_blocking_inference"):
                            _msgs = [
                                {"role": "system", "content": _orch_prof.get("system_prompt") or f"You are {_orch_name}."},
                                {"role": "user", "content": _orch_input},
                            ]
                            _raw_orch = self.app._run_blocking_inference(_msgs, params)
                            _, _orch_out = _split_subagent_thought_and_output(_raw_orch)
                            if not _orch_out:
                                _orch_out = _strip_thought_control_tags(_raw_orch)
                    except Exception as _orch_e:
                        _orch_out = f"[ORCHESTRATOR STEP WARNING] {_orch_e}"
                    _first_line = next((ln.strip() for ln in str(_orch_out).splitlines() if ln.strip()), "no output")
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=orchestrator_level, to_level=orchestrator_level,
                        task_type=_step_role or "orchestrator_step",
                        summary=f"Orchestrator step '{_step_role or 'orchestrate'}' completed ({len(_orch_out)} chars).",
                        reasoning_output=_orch_out, status="completed",
                        annotation=f"[step {step_idx} | Lvl {orchestrator_level} | {_step_role or 'orchestrator_step'} | {_first_line[:70]}]",
                    ))
                    last_output = _orch_out
                    _log_agentic(f"Step {step_idx} (Orchestrator/{_step_role or 'orchestrate'}): {len(_orch_out)} chars.")
                    _emit_subagent_dropdown(_sub_id, "done", orchestrator_level, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1
                    continue

                # --- Visibility guard (Part B item 5): never silently skip ---
                if target_lvl not in _allowed_now:
                    _esc = self.request_escalation(
                        orchestrator_level, target_lvl,
                        f"Workflow step {step_idx} targets Lvl {target_lvl}, not visible to Orchestrator Lvl {orchestrator_level} (allowed: {_allowed_now}).",
                        context=_step_role,
                    )
                    _log_subagent(f"[VISIBILITY GUARD] Step {step_idx} (Lvl {target_lvl}) routed to escalation: {_esc.get('status')} — {_esc.get('detail', '')}")
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=orchestrator_level, to_level=target_lvl,
                        task_type=_step_role or "visibility_guard",
                        summary=f"Step target not visible; escalation {_esc.get('status')}.",
                        status="escalation_requested",
                        annotation=f"[step {step_idx} | Lvl {target_lvl} | {_step_role or 'visibility_guard'} | escalation {_esc.get('status')}]",
                    ))
                    step_idx += 1
                    continue

                prof = self.get_subagent_profile(target_lvl)
                role_name = prof.get("name", f"Level {target_lvl}")
                sys_prompt = prof.get("system_prompt") or f"You are Subagent Level {target_lvl} ({role_name})."
                sub_id = f"sub_lvl{target_lvl}_s{step_idx}_{int(step_t0 * 1000) % 100000}"

                # Level 2: Search + Relevance Distillation
                if target_lvl == 2:
                    _swap_for_step(2)
                    _emit_subagent_dropdown(sub_id, "spawn", 2, label=f"{role_name} (Step {step_idx})")
                    _log_subagent("[DYNAMIC AGENT: Lvl 2 Helper] Initiating fact extraction...")
                    clean_query = extract_search_query(user_query)
                    _emit_subagent_dropdown(sub_id, "stream", 2, chunk=f"Extracted search keywords: '{clean_query}'")
                    search_obs = ""
                    if self._is_local_search_task(user_query, clean_query):
                        search_obs = self._gather_local_search_context(user_query, clean_query) or f"Local context only for '{clean_query or user_query[:50]}'."
                    elif clean_query and hasattr(self.app, "tool_registry") and self.app.tool_registry:
                        try:
                            search_obs = self.app.tool_registry.execute("web_search", {"query": clean_query})
                        except Exception as e:
                            search_obs = f"Search note: {e}"
                    else:
                        search_obs = f"Fact context for '{clean_query or user_query[:50]}' retrieved."

                    if "[OFFLINE MODE]" not in str(search_obs):
                        active_ctx.staged_facts.append(search_obs[:1500])
                        active_ctx.raw_payload += f"\n{search_obs}"
                    _emit_subagent_dropdown(sub_id, "stream", 2, chunk=f"Findings staged ({len(search_obs)} chars): {search_obs[:320]}")

                    next_target = execution_queue[0] if execution_queue else orchestrator_level
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=2, to_level=next_target,
                        task_type="fact_retrieval",
                        summary=f"Retrieved search findings for '{clean_query[:60]}' ({len(search_obs)} chars).",
                        factual_data=search_obs, status="completed"
                    ))
                    _log_agentic(f"Step {step_idx} (Lvl 2): Factual data retrieved for '{clean_query[:50]}' and staged.")
                    _emit_subagent_dropdown(sub_id, "done", 2, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1

                # Level 4: Real Subtext & Emotional Tone Analysis (No hardcoded stub)
                elif target_lvl == 4:
                    _swap_for_step(4)
                    _emit_subagent_dropdown(sub_id, "spawn", 4, label=f"{role_name} (Step {step_idx})")
                    _log_subagent("[DYNAMIC AGENT: Lvl 4 Confidant] Evaluating human subtext & tone...")
                    tone_input = f"User Message:\n{user_query[:2000]}\n\nProvide your concise 2-4 bullet subtext & tone brief."
                    _, tone_out = self._invoke_subagent_llm(4, sub_id, sys_prompt, tone_input, params, _emit_subagent_dropdown, _log_diag)
                    active_ctx.emotional_valence = tone_out
                    next_target = execution_queue[0] if execution_queue else orchestrator_level
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=4, to_level=next_target,
                        task_type="nuance_analysis",
                        summary=f"Analyzed subtext & tone ({len(tone_out)} chars).",
                        factual_data=tone_out, status="completed"
                    ))
                    _log_agentic(f"Step {step_idx} (Lvl 4): Tone & subtext brief staged ({len(tone_out)} chars).")
                    _emit_subagent_dropdown(sub_id, "done", 4, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1

                # Level 3: Real Forest-for-Trees Categorization & Context Packaging
                elif target_lvl == 3:
                    _swap_for_step(3)
                    _emit_subagent_dropdown(sub_id, "spawn", 3, label=f"{role_name} (Step {step_idx})")
                    _log_subagent("[DYNAMIC AGENT: Lvl 3 Collaborator] Categorizing big-picture meaning & packaging state...")
                    staged_str = "\n".join(active_ctx.staged_facts) or "(None yet)"
                    cat_input = (
                        f"User Prompt:\n{user_query[:3500]}\n\n"
                        f"Staged Search/Factual Data:\n{staged_str[:2500]}\n\n"
                        "Categorize into: (1) Core Intent & Big Picture, (2) Load-Bearing Facts & Constraints, "
                        "(3) Conflicts/Assumptions/Gaps, (4) Dropped Noise."
                    )
                    _, cat_out = self._invoke_subagent_llm(3, sub_id, sys_prompt, cat_input, params, _emit_subagent_dropdown, _log_diag)
                    active_ctx.categorized_brief = cat_out
                    offloaded_state = active_ctx.offload()
                    _emit_subagent_dropdown(sub_id, "stream", 3, chunk=f"[State packaged: {len(offloaded_state)} bytes]")
                    next_target = execution_queue[0] if execution_queue else orchestrator_level
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=3, to_level=next_target,
                        task_type="context_staging",
                        summary=f"Categorized big-picture context & packaged state ({len(offloaded_state)} bytes).",
                        factual_data=cat_out, status="completed"
                    ))
                    _log_agentic(f"Step {step_idx} (Lvl 3): Categorized brief & minimal state packaged ({len(offloaded_state)} bytes).")
                    _emit_subagent_dropdown(sub_id, "done", 3, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1

                # Level 5: First-Principles Logical Deduction (Strict Thought Isolation)
                elif target_lvl == 5:
                    _swap_for_step(5)
                    _emit_subagent_dropdown(sub_id, "spawn", 5, label=f"{role_name} (Step {step_idx})")
                    _log_subagent("[DYNAMIC AGENT: Lvl 5 The Brains] Solving core logical constraints...")
                    staged_brief = active_ctx.categorized_brief or "\n".join(active_ctx.staged_facts)
                    prev_deductions = "\n".join(active_ctx.reasoning_steps)
                    prompt_ctx = f"Problem:\n{user_query}\n\nCategorized / Staged Findings:\n{staged_brief[:3000]}"
                    if prev_deductions:
                        prompt_ctx += f"\n\nPrior Draft / Validations:\n{prev_deductions[:2000]}"
                    prompt_ctx += "\n\nDeliver verifiable first-principles deductions directly."

                    _, clean_res = self._invoke_subagent_llm(5, sub_id, sys_prompt, prompt_ctx, params, _emit_subagent_dropdown, _log_diag)
                    reasoning_res = clean_res
                    active_ctx.reasoning_steps.append(clean_res)
                    next_target = execution_queue[0] if execution_queue else orchestrator_level
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=5, to_level=next_target,
                        task_type="logical_deduction",
                        summary=f"Formulated logical deductions ({len(clean_res)} chars).",
                        reasoning_output=clean_res, status="completed"
                    ))
                    _log_agentic(f"Step {step_idx} (Lvl 5): Logical deduction completed ({len(clean_res)} chars).")
                    _emit_subagent_dropdown(sub_id, "done", 5, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1

                    # Optional explicit next-agent delegation tag
                    m_del = re.search(r'(?:<delegate:lvl\s*|delegate_subtask\(subagent_level=)([1-6])', clean_res, re.IGNORECASE)
                    if m_del and len(execution_queue) < 3:
                        req_next = int(m_del.group(1))
                        allowed_sub = get_available_subagents(orchestrator_level)
                        if req_next in allowed_sub and req_next != 5 and sum(1 for _s in execution_queue if _s.get("lvl") == req_next) < 1:
                            execution_queue.append({"lvl": req_next, "role": "dynamic_delegate", "brief": "Dynamic delegation request from Lvl 5."})
                            _log_agentic(f"Dynamic delegation request detected: Invoking Lvl {req_next}.")

                # Level 1: Real Speedy Concrete Audit (No empty 'sanity check passed' stub)
                elif target_lvl == 1:
                    _swap_for_step(1)
                    _emit_subagent_dropdown(sub_id, "spawn", 1, label=f"{role_name} (Step {step_idx})")
                    _log_subagent("[DYNAMIC AGENT: Lvl 1 The Speedy] Running concrete format & accuracy audit...")
                    audit_target = active_ctx.reasoning_steps[-1] if active_ctx.reasoning_steps else (active_ctx.categorized_brief or user_query[:1500])
                    audit_input = (
                        f"User Goal:\n{user_query[:1000]}\n\n"
                        f"Current Findings/Draft to Audit:\n{audit_target[:2500]}\n\n"
                        "Output a tight PASS/FAIL checklist of concrete checks and specific fixes."
                    )
                    _, audit_out = self._invoke_subagent_llm(1, sub_id, sys_prompt, audit_input, params, _emit_subagent_dropdown, _log_diag)
                    next_target = execution_queue[0] if execution_queue else orchestrator_level
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=1, to_level=next_target,
                        task_type="speed_validation",
                        summary=f"Concrete audit completed ({len(audit_out)} chars).",
                        reasoning_output=audit_out, status="completed"
                    ))
                    _log_agentic(f"Step {step_idx} (Lvl 1): Audit completed ({len(audit_out)} chars).")
                    _emit_subagent_dropdown(sub_id, "done", 1, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1

                # Level 6: Serenity Prime Executive Integration (Callable only by Lvl 7)
                elif target_lvl == 6 and orchestrator_level == 7:
                    _swap_for_step(6)
                    _emit_subagent_dropdown(sub_id, "spawn", 6, label=f"{role_name} (Step {step_idx})")
                    _log_subagent("[DYNAMIC AGENT: Lvl 6 Serenity Prime] Reconciling cross-level findings...")
                    exec_input = (
                        f"User Query:\n{user_query[:2000]}\n\n"
                        f"[Lvl 2 Facts]:\n{''.join(active_ctx.staged_facts)[:1500]}\n\n"
                        f"[Lvl 3 Categorized Brief]:\n{active_ctx.categorized_brief[:1500]}\n\n"
                        f"[Lvl 4 Subtext/Tone]:\n{active_ctx.emotional_valence or 'None'}\n\n"
                        f"[Lvl 5 Deductions]:\n{''.join(active_ctx.reasoning_steps)[:2000]}\n\n"
                        "Reconcile contradictions and produce a unified executive synthesis for Cecilia."
                    )
                    _, exec_out = self._invoke_subagent_llm(6, sub_id, sys_prompt, exec_input, params, _emit_subagent_dropdown, _log_diag)
                    active_ctx.reasoning_steps.append(exec_out)
                    handoff_reports.append(HandoffReport(
                        step_index=step_idx, from_level=6, to_level=7,
                        task_type="prime_synthesis",
                        summary=f"Executive cross-level synthesis completed ({len(exec_out)} chars).",
                        reasoning_output=exec_out, status="completed"
                    ))
                    _log_agentic(f"Step {step_idx} (Lvl 6): Executive synthesis completed ({len(exec_out)} chars).")
                    _emit_subagent_dropdown(sub_id, "done", 6, duration_ms=(time.time() - step_t0) * 1000.0)
                    step_idx += 1

        finally:
            _restore_orchestrator()
            if pq:
                try: pq.put({"status": "subagent_status", "active": False})
                except Exception: pass

        # Final Master Briefing Assembly
        facts_summary = "\n".join([f"- {f}" for f in active_ctx.staged_facts]) or "Direct Knowledge"
        cat_summary = f"\n[2. Categorized Big Picture (Lvl 3)]:\n{active_ctx.categorized_brief}\n" if active_ctx.categorized_brief else ""
        reasoning_summary = "\n".join([f"- {r}" for r in active_ctx.reasoning_steps]) or "Standard Inference"
        nuance_summary = f"\n[Tone / Subtext Brief (Lvl 4)]:\n{active_ctx.emotional_valence}" if active_ctx.emotional_valence else ""

        # Part B — HandoffReport ledger: [step N | Lvl X | role | 1-line annotation]
        _ledger_lines = []
        for _r in handoff_reports:
            _ann = getattr(_r, "annotation", "") or (
                f"[step {_r.step_index} | Lvl {_r.from_level} | {_r.task_type} | {str(_r.summary)[:80]}]"
            )
            _ledger_lines.append(_ann)
        ledger_block = "\n".join(_ledger_lines) if _ledger_lines else "(no steps executed)"

        compiled_briefing = (
            f"=== DYNAMIC ORCHESTRATION MASTER BRIEFING ===\n"
            f"[Trace ID]: {trace.trace_id}\n"
            f"[Delegation Mode]: {mode or 'legacy_dynamic'}\n"
            f"[Dispatched Agents]: {selected}\n"
            f"[Handoff Ledger]:\n{ledger_block}\n"
            f"[1. Factual Base]:\n{facts_summary}\n"
            f"{cat_summary}\n"
            f"[3. Core Deductions]:\n{reasoning_summary}"
            f"{nuance_summary}\n"
            f"============================================="
        )

        if mode == "direct_strike" and handoff_reports:
            # B: direct strike output goes straight to the orchestrator (no compile step).
            _ds_rep = handoff_reports[0]
            _ds_raw = (_ds_rep.reasoning_output or _ds_rep.factual_data or "").strip()
            if _ds_raw:
                compiled_briefing = _ds_raw
        if mode == "custom":
            compiled_briefing += (
                "\n[FINAL PASS DIRECTIVE]: Validate the implementation output against the ledger above, "
                "annotate key decisions (1 line each), and deliver the complete, grounded final response."
            )

        trace.execution_duration_ms = round((time.time() - t0) * 1000, 2)
        _log_diag(f"[ORCHESTRATION COMPLETE] Total Execution Duration: {trace.execution_duration_ms}ms")
        _log_subagent(f"[ORCHESTRATOR LVL {orchestrator_level}] Dynamic orchestration synthesized. Delivering final response.")

        return {
            "orchestrator_level": orchestrator_level,
            "trace": asdict(trace),
            "reports": handoff_reports,
            "compiled_briefing": compiled_briefing,
            "factual_data": "\n".join(active_ctx.staged_facts),
            "reasoning_data": reasoning_res
        }


# ==============================================================================
# SMP V3.0 CONTROL PLANE: ROUTING ENGINE & MULTI-HOP SESSION STATE
# ==============================================================================

RULE_HIERARCHICAL = "HIERARCHICAL"
RULE_DIRECT = "DIRECT"


@dataclass
class RouteDecision:
    """Routing plan produced by RoutingEngine for an InterSerenityEnvelope."""
    policy: str
    next_hop_endpoint: Optional[str]
    final_endpoint: Optional[str]
    next_hop_lvl: Optional[int]
    final_lvl: Optional[int]
    target_peer_id: str = ""
    target_role: str = ""
    via_courier: bool = False
    session_id: str = ""
    rationale: str = ""


class RoutingEngine:
    """
    SMP v3.0 Control Plane Router.
    Resolves logical roles (`target_role`), `target_lvl`, or `peer_id` via `SubagentDiscoveryService`,
    applies `RULE_HIERARCHICAL` (multi-hop via L2 Courier) or `RULE_DIRECT`, and tracks session state.
    """

    def __init__(self, discovery_service: Any, default_courier_lvl: int = 2) -> None:
        self.discovery_service = discovery_service
        self.default_courier_lvl = int(default_courier_lvl)
        self._lock = threading.RLock()
        self._sessions: Dict[str, Dict[str, Any]] = {}

    def resolve_route(
        self,
        target_peer_id: str = "",
        target_role: str = "",
        target_lvl: Optional[int] = None,
        routing_policy: Optional[str] = None,
        origin_lvl: Optional[int] = None,
        session_id: str = "",
    ) -> RouteDecision:
        pid = (target_peer_id or "").strip()
        role = (target_role or "").strip()
        policy = (
            routing_policy.strip().upper()
            if isinstance(routing_policy, str) and routing_policy.strip()
            else (RULE_DIRECT if pid else RULE_HIERARCHICAL)
        )
        if policy not in (RULE_HIERARCHICAL, RULE_DIRECT):
            policy = RULE_HIERARCHICAL

        final_entry = self.discovery_service.resolve_entry(
            peer_id=pid or None,
            target_lvl=target_lvl,
            role=role or None,
        )
        final_ep = final_entry.endpoint_url if final_entry is not None else None
        final_lvl = final_entry.target_lvl if (final_entry is not None and final_entry.target_lvl is not None) else target_lvl

        next_hop_ep = final_ep
        next_hop_lvl = final_lvl
        via_courier = False
        rationale = ""

        if policy == RULE_DIRECT or pid:
            policy = RULE_DIRECT
            rationale = f"RULE_DIRECT: direct route to '{pid or role or final_lvl}'."
        elif origin_lvl != self.default_courier_lvl and final_lvl != self.default_courier_lvl:
            courier_entry = self.discovery_service.resolve_entry(target_lvl=self.default_courier_lvl)
            if courier_entry is not None:
                next_hop_ep = courier_entry.endpoint_url
                next_hop_lvl = self.default_courier_lvl
                via_courier = True
                rationale = (
                    f"RULE_HIERARCHICAL: routing via L{self.default_courier_lvl} Courier "
                    f"({next_hop_ep}) -> target ({final_ep or 'unresolved'})."
                )
            else:
                rationale = (
                    f"RULE_HIERARCHICAL: L{self.default_courier_lvl} Courier unavailable; "
                    f"falling back to direct target ({final_ep or 'unresolved'})."
                )
        else:
            rationale = f"RULE_HIERARCHICAL: already at/targeting L{self.default_courier_lvl} Courier."

        decision = RouteDecision(
            policy=policy,
            next_hop_endpoint=next_hop_ep,
            final_endpoint=final_ep,
            next_hop_lvl=next_hop_lvl,
            final_lvl=final_lvl,
            target_peer_id=pid,
            target_role=role,
            via_courier=via_courier,
            session_id=session_id,
            rationale=rationale,
        )

        if session_id:
            now = time.time()
            with self._lock:
                sess = self._sessions.get(session_id, {
                    "session_id": session_id,
                    "created_at": now,
                    "hops": [],
                    "metadata": {},
                })
                sess["updated_at"] = now
                sess["status"] = "routed"
                sess["policy"] = policy
                sess["via_courier"] = via_courier
                sess["hops"].append({
                    "ts": now,
                    "next_hop": next_hop_ep,
                    "final_endpoint": final_ep,
                    "target_role": role,
                    "target_peer_id": pid,
                })
                self._sessions[session_id] = sess

        return decision

    def prepare_routed_envelope(
        self,
        envelope: Any,
        origin_lvl: Optional[int] = None,
        session_id: str = "",
    ) -> Tuple[Any, RouteDecision]:
        rec = dict(getattr(envelope, "recipient", None) or {})
        decision = self.resolve_route(
            target_peer_id=str(rec.get("peer_id") or ""),
            target_role=str(rec.get("target_role") or ""),
            target_lvl=rec.get("target_lvl"),
            routing_policy=rec.get("routing_policy"),
            origin_lvl=origin_lvl,
            session_id=session_id or str(rec.get("session_id") or ""),
        )
        rec["routing_policy"] = decision.policy
        rec["relay_via_lvl2"] = decision.via_courier
        if decision.final_endpoint:
            rec["final_endpoint"] = decision.final_endpoint
        if decision.final_lvl is not None:
            rec["target_lvl"] = decision.final_lvl
        if decision.session_id:
            rec["session_id"] = decision.session_id
        envelope.recipient = rec
        return envelope, decision

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            sess = self._sessions.get(session_id)
            return dict(sess) if sess is not None else None

    def update_session_state(
        self,
        session_id: str,
        status: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                return None
            sess["status"] = status
            sess["updated_at"] = time.time()
            if metadata:
                sess.setdefault("metadata", {}).update(metadata)
            return dict(sess)

    def close_session(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None