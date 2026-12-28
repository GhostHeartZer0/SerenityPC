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


_ESCALATION_LEDGER_LOCK = threading.Lock()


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
    r'<channel\s*\|?>|<\/channel\|?>|<\/?think>|<\/?thought>|<\/?reasoning>|<\/?\|think\|>|<\/?\|thought\|>|<\/?\|thinking\|>|'
    r'\[\/?(?:DRAFT|thinking|thought|reasoning)\]|<\|?turn\|?>|'
    r'(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>|'
    r'<\|start\|>assistant\s+to=[\w.-]+|<\|message\|>|<\|eom\|>|<\|eot\|>|<\|end_of_text\|>',
    re.IGNORECASE,
)

_DEMUX_TAG_STRIP_RE = re.compile(
    r'</?\|thought\|>|'
    r'<\|channel\|?>\s*(?:thought|text|final|assistant|analysis|reasoning)?|'
    r'<channel\|>\s*(?:thought|text|final|assistant|analysis|reasoning)?|'
    r'<channel\|thought>|</?channel\|?>|</?\|channel\|>|'
    r'</?thought>|</?think>|</?reasoning>|</?\|thinking\|>|'
    r'<start_of_turn>|<end_of_turn>|'
    r'<\|turn\|>|<\|turn>[a-z_]*\n?|<turn\|>|</turn>|<\|?turn\|?>|'
    r'<bos>|<eos>|'
    r'\[/?(?:DRAFT|thinking|thought|reasoning)\]|'
    r'<\|message_model\|>|<\|content_thinking\|>|<\|content_text\|>|'
    r'<\|end_message\|>|<\|content_model_end_sampling\|>|'
    r'(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>|'
    r'<\|start\|>assistant\s+to=[\w.-]+|<\|message\|>|<\|eom\|>|<\|eot\|>|<\|end_of_text\|>|'
    r'[\u27e6\u27e7⟦⟧]',
    re.IGNORECASE | re.DOTALL,
)

_SUBAGENT_NEVER_STOP_STRINGS = frozenset({
    "<think>", "</think>", "<thought>", "</thought>",
    "<reasoning>", "</reasoning>",
    "<|think|>", "</|think|>", "<|thought|>", "</|thought|>",
    "<|thinking|>", "</|thinking|>",
    "<channel|>", "</channel|>", "<|channel>", "<|channel|>", "<|channel>thought",
    "<|content_thinking|>", "<|content_text|>",
    "[thought]", "[/thought]", "[thinking]", "[/thinking]", "[reasoning]", "[/reasoning]",
    "<tool_call|>", "</tool_call>", "<|tool_call|>",
    "###", "you:", "serenity:",
})


def _sub_is_pos_in_code(text: str, pos: int) -> bool:
    if pos <= 0 or not text:
        return False
    prefix = text[:pos]
    in_fence = False
    in_inline = False
    inline_len = 0
    i = 0
    n = len(prefix)
    at_start = True
    while i < n:
        ch = prefix[i]
        if at_start:
            j = i
            while j < n and prefix[j] in (" ", "\t"):
                j += 1
            if j - i <= 3 and prefix[j:j + 3] in ("```", "~~~"):
                in_fence = not in_fence
                in_inline = False
                nl = prefix.find("\n", j + 3)
                if nl == -1:
                    return True
                i = nl + 1
                at_start = True
                continue
        if ch == "\n":
            at_start = True
            in_inline = False
            i += 1
            continue
        at_start = False
        if not in_fence and ch == "`":
            k = i
            while k < n and prefix[k] == "`":
                k += 1
            blen = k - i
            if not in_inline:
                in_inline = True
                inline_len = blen
            elif blen == inline_len:
                in_inline = False
                inline_len = 0
            i = k
            continue
        i += 1
    return in_fence or in_inline


def _strip_thought_control_tags(text: str) -> str:
    """Strips `<|channel>thought`, `<think>`, `<|turn>`, etc. while preserving quoted markers."""
    if not text:
        return ""
    try:
        from System.thought_isolation import ThoughtIsolation, protect_quoted_markers
        masked, restore = protect_quoted_markers(text)
        cleaned = ThoughtIsolation.strip_control_tags(masked)
        cleaned = _EXTRA_TAG_STRIP_RE.sub("", cleaned)
        return restore(cleaned).strip()
    except Exception:
        return _EXTRA_TAG_STRIP_RE.sub("", text).strip()


# ---- Optional DMN tool/reasoning trace sink----
# Buffered here during subagent execution and drained by main.py only when
# dmn_save_tool_traces / dmn_save_reasoning_traces are enabled in config.json.
# FAILED / errored / timed-out calls must never be recorded (caller gates on ok).
_DMN_TRACE_SINK: List[Dict[str, Any]] = []
_DMN_TRACE_MAX = 256


def record_dmn_trace(kind: str, **fields) -> None:
    """Buffers a successful subagent tool-call or reasoning record for optional DMN bucketing."""
    try:
        rec: Dict[str, Any] = {"kind": kind, "ts": int(time.time() * 1000)}
        rec.update(fields)
        _DMN_TRACE_SINK.append(rec)
        while len(_DMN_TRACE_SINK) > _DMN_TRACE_MAX:
            _DMN_TRACE_SINK.pop(0)
    except Exception:
        pass


def drain_dmn_trace_records() -> List[Dict[str, Any]]:
    """Returns and clears all buffered DMN trace records."""
    out = list(_DMN_TRACE_SINK)
    _DMN_TRACE_SINK.clear()
    return out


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
    Streaming demuxer for subagent dropdowns.
    Routes `<|channel>thought` / `<think>` / Harmony `to=self` reasoning into the
    collapsible Reasoning section (`thought_emit_fn`) while streaming visible output
    to `emit_fn` without dropping tokens or leaking raw channel tags.
    """
    _OPENERS = (
        "<|channel>thought", "<channel|thought>", "<|channel|>thought",
        "<|channel|>analysis", "<|channel|>reasoning", "<think>", "<thought>", "<reasoning>",
        "<|think|>", "<|thought|>", "<|thinking|>", "[thinking]", "[thought]", "[reasoning]",
        "<|content_thinking|>", "<|message_model|><|content_thinking|>",
        "to=self<|message|>", "<|start|>assistant to=self", "to=self",
    )
    _CLOSER_RE = re.compile(
        r'(?:<channel\|>|<\/channel\|?>|<\|channel\|?>final|<\|channel\|?>text|'
        r'<\|channel\|?>assistant|<\/think>|<\/thought>|<\/reasoning>|<\/\|think\|>|<\/\|thought\|>|<\/\|thinking\|>|'
        r'\[\/thinking\]|\[\/thought\]|\[\/reasoning\]|'
        r'(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|'
        r'<\|eom\|>|(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>)',
        re.IGNORECASE,
    )

    def __init__(self, emit_fn, start_in_thought: bool = False, activity_label: str = "", thought_emit_fn=None):
        self._emit = emit_fn
        self._thought_emit = thought_emit_fn
        self._buf = ""
        self._in_thought = bool(start_in_thought)
        self._activity_label = (activity_label or "").strip()
        self._thought_emitted_notice = False
        self._visible_emitted = 0
        self.emitted_any = False

    def _emit_thought_chunk(self, text: str) -> None:
        if not text:
            return
        clean = _DEMUX_TAG_STRIP_RE.sub("", text)
        if clean and self._thought_emit is not None:
            self._thought_emit(clean)
            self.emitted_any = True

    def feed(self, token: str):
        if not token:
            return
        self._buf += token

        while True:
            if self._in_thought:
                m = self._CLOSER_RE.search(self._buf)
                if m:
                    self._emit_thought_chunk(self._buf[:m.start()])
                    self._in_thought = False
                    self._buf = _strip_thought_control_tags(self._buf[m.end():])
                    self._visible_emitted = 0
                    continue
                # Flush safe thought prefix while holding potential partial closer
                t_hold = 0
                for marker, win in (("<|start|>", 160), ("to=", 140), ("<|", 96), ("<", 24), ("[", 24)):
                    idx = self._buf.rfind(marker)
                    if idx != -1 and len(self._buf) - idx < win:
                        t_hold = max(t_hold, len(self._buf) - idx)
                emit_len = len(self._buf) - t_hold
                if emit_len > 0 and (emit_len >= 64 or "\n" in self._buf[:emit_len]):
                    self._emit_thought_chunk(self._buf[:emit_len])
                    self._buf = self._buf[emit_len:]
                return

            lower = self._buf.lower()
            stripped_lower = lower.lstrip()
            # Hold very short leading fragments that might be an opening control tag
            if self._visible_emitted == 0 and len(stripped_lower) < 28 and stripped_lower.startswith(("<", "[", "to=")):
                if not any(op in stripped_lower for op in self._OPENERS) and not stripped_lower.startswith("<|message|>"):
                    return
            if self._visible_emitted == 0 and stripped_lower.startswith("<|message|>"):
                self._in_thought = True
                self._buf = self._buf.lstrip()[len("<|message|>"):]
                continue

            op_pos = -1
            for op in self._OPENERS:
                search_i = 0
                while True:
                    idx = lower.find(op, search_i)
                    if idx == -1:
                        break
                    if _sub_is_pos_in_code(self._buf, idx):
                        search_i = idx + len(op)
                        continue
                    if op_pos == -1 or idx < op_pos:
                        op_pos = idx
                    break
            if op_pos != -1:
                pre_new = self._strip_visible_tags(self._buf[:op_pos]).strip()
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

    @staticmethod
    def _strip_visible_tags(text: str) -> str:
        if not text:
            return ""
        try:
            from System.thought_isolation import protect_quoted_markers
            masked, restore = protect_quoted_markers(text)
            return restore(_DEMUX_TAG_STRIP_RE.sub("", masked))
        except Exception:
            return _DEMUX_TAG_STRIP_RE.sub("", text)

    def _flush_visible(self, force: bool = False):
        if not self._buf:
            return
        if force or "\n" in self._buf or len(self._buf) >= 120:
            out = self._strip_visible_tags(self._buf).strip()
            if out:
                self._emit(out)
                self.emitted_any = True
                self._visible_emitted += len(out)
            self._buf = ""

    def finish(self):
        if self._in_thought:
            self._emit_thought_chunk(self._buf)
            self._buf = ""
        else:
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

        raw_trace_path = ""
        raw_lines = raw_trimmed.splitlines(keepends=True)
        max_preview_lines = max(200, self.token_budget // 8)
        if len(raw_lines) > max_preview_lines:
            try:
                import tempfile
                from pathlib import Path
                spool_dir = Path(tempfile.gettempdir()) / "serenity_subagent_traces"
                spool_dir.mkdir(parents=True, exist_ok=True)
                safe_tid = re.sub(r"[^a-zA-Z0-9_-]", "_", str(self.trace_id or "trace"))[:40] or "trace"
                fd, tp_str = tempfile.mkstemp(prefix=f"subagent_trace_{safe_tid}_", suffix=".txt", dir=str(spool_dir))
                with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as tf:
                    tf.write(raw_trimmed)
                if os.name != "nt":
                    try:
                        os.chmod(tp_str, 0o600)
                    except OSError:
                        pass
                raw_trace_path = tp_str
                kb = len(raw_trimmed.encode("utf-8", errors="replace")) / 1024.0
                pruned_payload = (
                    f"{''.join(raw_lines[:max_preview_lines]).rstrip()}\n"
                    f"[Full raw trace ({len(raw_lines)} lines, {kb:.1f} KB): {raw_trace_path} — readable via read_file]"
                )
            except Exception:
                pruned_payload = "".join(raw_lines[:max_preview_lines])
        else:
            pruned_payload = raw_trimmed
        data = {
            "trace_id": self.trace_id,
            "origin": self.origin_agent,
            "target": self.target_agent,
            "summary": summary_trimmed[:500],
            "categorized_brief": self.categorized_brief[:1200],
            "staged_facts": [f[:250] for f in self.staged_facts[:8]],
            "reasoning_steps": [r[:300] for r in self.reasoning_steps[:6]],
            "emotional_valence": self.emotional_valence,
            "payload_preview": pruned_payload,
            "raw_trace_path": raw_trace_path,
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
    and dynamically constructs an execution graph (cycles and recursion allowed).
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


def build_subagent_capabilities_summary(app: Any) -> str:
    """Build a compact, deterministic summary of live subagent capabilities for Lvl 6/7 Orchestrators."""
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
        if orch_lvl == 7 and str(cfg.get("cecilia_delegation_mode", "") or "").strip().lower() == "true_signal":
            return ""

        allowed = get_available_subagents(orch_lvl)
        if not allowed:
            return ""

        om = getattr(app, "orchestration_manager", None)
        reg = getattr(app, "tool_registry", None)
        model_paths = getattr(app, "model_paths", None) or cfg.get("model_paths") or {}
        model_mode = str(cfg.get("delegation_model_mode", "lvl6_7_model") or "lvl6_7_model")
        esc_gate = str(cfg.get("subagent_escalation_gate", "off") or "off").strip().lower()
        default_hops = int(cfg.get("max_subagent_tool_hops") or cfg.get("max_tool_recursion_depth") or 420000)

        all_tool_names: List[str] = []
        if reg is not None and hasattr(reg, "get_definitions"):
            try:
                all_tool_names = [
                    str(d.get("function", {}).get("name", ""))
                    for d in (reg.get_definitions(level=2) or [])
                    if isinstance(d, dict) and d.get("function", {}).get("name")
                ]
            except Exception:
                all_tool_names = []

        try:
            from System.subagent_tool_center import get_effective_subagent_tools
        except Exception:
            get_effective_subagent_tools = None
        try:
            from System.budget_limits import get_subagent_max_tokens
        except Exception:
            get_subagent_max_tokens = None

        lines: List[str] = []
        for lvl in allowed:
            prof = om.get_subagent_profile(lvl) if (om is not None and hasattr(om, "get_subagent_profile")) else dict(SUBAGENT_ROLES.get(lvl, {}))
            role = prof.get("name") or SUBAGENT_ROLES.get(lvl, {}).get("name", f"Level {lvl}")
            enabled = bool(prof.get("enabled", True))
            tier = prof.get("model_tier") or OrchestrationManager.LVL_TO_TIER.get(lvl, "fast")
            m_path = (model_paths.get(tier) if model_mode == "per_subagent_model" else getattr(app, "model_path", "")) or model_paths.get(tier, "")
            m_name = os.path.basename(str(m_path)) if m_path else f"tier:{tier}"
            skills = ", ".join(SUBAGENT_ROLES.get(lvl, {}).get("skills", []) or []) or "general"
            ctx_tok = int(prof.get("context_budget_tokens", 32768) or 32768)
            max_tok = get_subagent_max_tokens(lvl, prof, cfg) if get_subagent_max_tokens else int(prof.get("max_tokens", 8192) or 8192)
            hops = int(prof.get("max_tool_hops") or default_hops)
            if get_effective_subagent_tools and all_tool_names:
                eff_tools = get_effective_subagent_tools(lvl, all_tool_names, cfg)
                tools_str = ", ".join(eff_tools[:12]) + (f" (+{len(eff_tools) - 12})" if len(eff_tools) > 12 else "") if eff_tools else "none"
            else:
                tools_str = "default"
            status_tag = "enabled" if enabled else "DISABLED"
            lines.append(
                f"  - Lvl {lvl} ({role}) [{status_tag}]: model={m_name} (tier={tier}, mode={model_mode}) | "
                f"skills=[{skills}] | tools=[{tools_str}] | ctx={ctx_tok}, max_out={max_tok}, max_hops={hops}"
            )
        if not lines:
            return ""
        return f"[SUBAGENT CAPABILITIES] (escalation_gate={esc_gate}):\n" + "\n".join(lines)
    except Exception:
        return ""


def build_delegation_directive(app: Any, user_query: str = "") -> str:
    """Return custom workflow directive ONLY when delegation_enabled is True AND
    delegation_routing == 'custom'. In 'orchestrator' mode, return '' so Lvls 6/7
    freely choose 0 or many subagents without preset script bloat."""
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
        from serenity_resources import resolve_delegation_routing_key, get_custom_workflow_steps
        routing = resolve_delegation_routing_key(
            cfg.get("delegation_routing", ""),
            cfg.get("delegation_mode", ""),
            cfg.get("delegation_architecture", ""),
        )
        if routing != "custom":
            return ""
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
            f"[DELEGATION DIRECTIVE] Custom Setup ({wf_key}). Follow this step plan. "
            "Dispatch specialist steps via `delegate_subtask`; 'orchestrator' steps are YOURS — "
            "execute them in-stream (no delegation), carrying prior output into each next step:\n"
            + "\n".join(lines)
        )
    except Exception:
        return ""


class InstanceContextStore:
    """Task-specific disk context store for named subagent instances (e.g., Lvl 1_1, Lvl 1_2).

    Enforces separate ownership per orchestrator level (Lvl 7 may access any instance)
    and atomic disk persistence under <Users>/<username>/InstanceContexts/ or <System>/InstanceContexts/.
    """

    MAX_TURNS = 12

    def __init__(self, app_ref: Any = None):
        self.app = app_ref
        self._lock = threading.Lock()

    def _get_root(self) -> str:
        import tempfile
        app = self.app
        if app is not None:
            dirs = getattr(app, "dirs", None)
            cfg = getattr(app, "config", None)
            if isinstance(dirs, dict):
                users_dir = dirs.get("Users")
                uname = ""
                if isinstance(cfg, dict):
                    uname = str(cfg.get("username", "") or "").strip()
                if users_dir and uname and os.path.isdir(users_dir):
                    safe_u = re.sub(r"[^A-Za-z0-9_.-]", "_", uname) or "Default"
                    root = os.path.join(users_dir, safe_u, "InstanceContexts")
                    os.makedirs(root, exist_ok=True)
                    return root
                sys_dir = dirs.get("System")
                if sys_dir:
                    root = os.path.join(sys_dir, "InstanceContexts")
                    os.makedirs(root, exist_ok=True)
                    return root
        root = os.path.join(tempfile.gettempdir(), "serenity_instance_contexts")
        os.makedirs(root, exist_ok=True)
        return root

    @staticmethod
    def normalize_instance_id(level: int, instance_id: str) -> str:
        """Normalize instance IDs like '1_1', 'lvl1_2', 'Lvl 1_1' -> 'Lvl 1_1' (traversal-safe)."""
        lvl = max(1, int(level or 1))
        raw = str(instance_id or "").strip()
        raw = re.sub(r"[./\\]+", "_", raw)
        m = re.match(r"^(?:lvl\s*)?(\d+)[_\-\s]+([A-Za-z0-9_-]+)$", raw, re.IGNORECASE)
        if m:
            slot = re.sub(r"[^A-Za-z0-9_-]", "", m.group(2)) or "1"
            return f"Lvl {lvl}_{slot}"
        cleaned = re.sub(r"[^A-Za-z0-9_-]", "", raw)
        if not cleaned or cleaned.lower() == "new":
            return f"Lvl {lvl}_1"
        if cleaned.lower().startswith(f"lvl{lvl}_"):
            slot = cleaned[len(f"lvl{lvl}_"):] or "1"
            return f"Lvl {lvl}_{slot}"
        return f"Lvl {lvl}_{cleaned}"

    @staticmethod
    def _to_slug(norm_id: str) -> str:
        return re.sub(r"[^A-Za-z0-9_-]", "_", norm_id.replace(" ", "_"))

    def _path_for(self, norm_id: str) -> str:
        return os.path.join(self._get_root(), f"{self._to_slug(norm_id)}.json")

    def resolve_instance_id(self, level: int, instance_id: str = "") -> str:
        """Return normalized instance ID, allocating next unused Lvl {level}_{N} when empty/'new'."""
        lvl = max(1, int(level or 1))
        raw = str(instance_id or "").strip()
        if not raw or raw.lower() == "new":
            root = self._get_root()
            used = set()
            prefix = f"Lvl_{lvl}_"
            try:
                for fn in os.listdir(root):
                    if fn.startswith(prefix) and fn.endswith(".json"):
                        used.add(fn[len(prefix):-5])
            except OSError:
                pass
            idx = 1
            while str(idx) in used:
                idx += 1
            return f"Lvl {lvl}_{idx}"
        return self.normalize_instance_id(lvl, raw)

    def load_context(self, instance_id: str, level: int, owner_level: int) -> Tuple[bool, Dict[str, Any], str]:
        """Load task-specific instance context from disk and verify level + ownership."""
        lvl = max(1, int(level or 1))
        owner = int(owner_level or 6)
        raw_m = re.match(r"^(?:lvl\s*)?(\d+)[_\-\s]+([A-Za-z0-9_-]+)$", str(instance_id or "").strip(), re.IGNORECASE)
        if raw_m and int(raw_m.group(1)) != lvl:
            return False, {}, (
                f"[INSTANCE OWNERSHIP ERROR] Instance '{instance_id}' targets Lvl {raw_m.group(1)}, "
                f"cannot load into Subagent Lvl {lvl}."
            )
        norm_id = self.normalize_instance_id(lvl, instance_id)
        path = self._path_for(norm_id)
        with self._lock:
            if not os.path.exists(path):
                return True, {
                    "instance_id": norm_id,
                    "level": lvl,
                    "owner_level": owner,
                    "turns": [],
                    "summary": "",
                }, ""
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                return False, {}, f"[INSTANCE CONTEXT ERROR] Failed to read '{norm_id}': {e}"
        if not isinstance(data, dict):
            return False, {}, f"[INSTANCE CONTEXT ERROR] Corrupt context for '{norm_id}'."
        stored_lvl = int(data.get("level", lvl) or lvl)
        stored_owner = int(data.get("owner_level", owner) or owner)
        if stored_lvl != lvl:
            return False, {}, (
                f"[INSTANCE OWNERSHIP ERROR] Instance '{norm_id}' belongs to Subagent Lvl {stored_lvl}, "
                f"cannot load into Lvl {lvl}."
            )
        if owner != 7 and stored_owner != owner:
            return False, {}, (
                f"[INSTANCE OWNERSHIP ERROR] Instance '{norm_id}' is owned by Orchestrator Lvl {stored_owner}, "
                f"denied for Lvl {owner}."
            )
        return True, data, ""

    def save_turn(
        self,
        instance_id: str,
        level: int,
        owner_level: int,
        task: str,
        context_slice: str,
        output: str,
        duration_ms: float = 0.0,
    ) -> str:
        """Append a turn to the instance's disk context and write atomically."""
        lvl = max(1, int(level or 1))
        owner = int(owner_level or 6)
        norm_id = self.normalize_instance_id(lvl, instance_id)
        path = self._path_for(norm_id)
        with self._lock:
            data: Dict[str, Any] = {
                "instance_id": norm_id,
                "level": lvl,
                "owner_level": owner,
                "turns": [],
                "summary": "",
            }
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        data = loaded
                except Exception:
                    pass
            turns = list(data.get("turns") or [])
            turns.append({
                "ts": time.time(),
                "task": str(task or "")[:2000],
                "context_slice": str(context_slice or "")[:2000],
                "output": str(output or "")[:6000],
                "duration_ms": round(float(duration_ms or 0.0), 1),
            })
            if len(turns) > self.MAX_TURNS:
                turns = turns[-self.MAX_TURNS:]
            data["instance_id"] = norm_id
            data["level"] = lvl
            data.setdefault("owner_level", owner)
            data["turns"] = turns
            data["updated_at"] = time.time()
            data["summary"] = str(output or "").strip()[:300]
            tmp_path = f"{path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, path)
            return path

    @staticmethod
    def format_prior_context(data: Dict[str, Any], max_chars: int = 6000) -> str:
        """Format saved turns into a bounded context header for subagent user payload."""
        turns = (data or {}).get("turns") or []
        if not turns:
            return ""
        norm_id = str(data.get("instance_id") or "instance")
        lines = [f"[PERSISTENT INSTANCE CONTEXT: {norm_id} ({len(turns)} prior turn(s))]"]
        for i, t in enumerate(turns, 1):
            tsk = str(t.get("task") or "").strip()[:400]
            out = str(t.get("output") or "").strip()[:1200]
            lines.append(f"--- Turn {i} ---\nTask: {tsk}\nResult: {out}")
        joined = "\n".join(lines)
        if len(joined) > max_chars:
            joined = joined[:max_chars].rstrip() + "\n...[truncated]..."
        return joined

    def reset_instance(self, instance_id: str, level: int, owner_level: int) -> Tuple[bool, str]:
        """Clear an existing instance's disk context after verifying ownership."""
        ok, _data, err = self.load_context(instance_id, level, owner_level)
        if not ok:
            return False, err
        norm_id = self.normalize_instance_id(level, instance_id)
        path = self._path_for(norm_id)
        with self._lock:
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError as e:
                    return False, f"[INSTANCE RESET ERROR] {e}"
        return True, f"Instance '{norm_id}' context reset."

    def list_instances(self, level: Optional[int] = None, owner_level: Optional[int] = None) -> List[Dict[str, Any]]:
        """List saved subagent instances, optionally filtered by level and owner_level."""
        root = self._get_root()
        out: List[Dict[str, Any]] = []
        try:
            files = sorted(os.listdir(root))
        except OSError:
            return out
        for fn in files:
            if not fn.endswith(".json"):
                continue
            p = os.path.join(root, fn)
            try:
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if not isinstance(d, dict):
                    continue
                if level is not None and int(d.get("level", -1)) != int(level):
                    continue
                if owner_level is not None and int(owner_level) != 7 and int(d.get("owner_level", -1)) != int(owner_level):
                    continue
                out.append({
                    "instance_id": d.get("instance_id", fn[:-5]),
                    "level": d.get("level"),
                    "owner_level": d.get("owner_level"),
                    "turn_count": len(d.get("turns") or []),
                    "updated_at": d.get("updated_at"),
                    "path": p,
                })
            except Exception:
                continue
        return out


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
        self.instance_store = InstanceContextStore(app_ref)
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
                    "max_tokens": 420000,
                    "temperature": 0.3,
                    "context_budget_tokens": 65536,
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
            "max_tokens": 420000,
            "temperature": 0.3,
            "context_budget_tokens": 65536,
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

    def _confirm_escalation_popup(self, title: str, message: str) -> bool:
        """Thread-safe main-thread allow/deny popup (120s timeout; False when headless)."""
        cb = getattr(self.app, "_confirm_escalation_callback", None) if self.app is not None else None
        if callable(cb):
            try:
                return bool(cb(title, message))
            except Exception:
                return False
        root = getattr(self.app, "root", None) if self.app is not None else None
        if root is None:
            return False
        try:
            from tkinter import messagebox
        except Exception:
            return False
        if threading.current_thread() is threading.main_thread():
            try:
                return bool(messagebox.askyesno(title, message, icon="warning", default=messagebox.NO, parent=root))
            except Exception:
                return False
        done = threading.Event()
        decision = [False]

        def _ask():
            try:
                decision[0] = bool(messagebox.askyesno(title, message, icon="warning", default=messagebox.NO, parent=root))
            except Exception:
                decision[0] = False
            finally:
                done.set()

        try:
            root.after(0, _ask)
        except Exception:
            return False
        done.wait(timeout=120.0)
        return bool(decision[0])

    @staticmethod
    def _append_escalation_ledger(app: Any, entry: Dict[str, Any]) -> None:
        """Append one JSONL audit record to System/Logs/escalation_ledger.jsonl (thread-safe)."""
        try:
            dirs = getattr(app, "dirs", None) if app is not None else None
            base_dir = (dirs.get("root") if isinstance(dirs, dict) else None) or getattr(app, "script_dir", None) or os.getcwd()
            log_path = os.path.join(str(base_dir), "System", "Logs", "escalation_ledger.jsonl")
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}
            with _ESCALATION_LEDGER_LOCK:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except Exception:
            pass

    def request_escalation(
        self,
        from_lvl: int,
        to_lvl: int,
        reason: str,
        context: str = "",
        depth: int = 0,
    ) -> Dict[str, Any]:
        """Part E escalation chokepoint for BOTH subagent-initiated upward requests
        and orchestrator/workflow visibility-guard refusals.

        Strict gate separation: anything targeting Lvl 7 ALWAYS routes through
        `cecilia_escalation_gate` (even when `subagent_escalation_gate == 'on'`).
        """
        cfg = getattr(self.app, "config", None) if self.app is not None else None
        cfg = cfg if isinstance(cfg, dict) else {}

        raw_sub = str(cfg.get("subagent_escalation_gate", "off") or "off").strip().lower()
        gate = "on" if raw_sub == "open" else (raw_sub if raw_sub in ("off", "popup", "on") else "off")

        if "cecilia_escalation_gate" in cfg:
            raw_cec = str(cfg.get("cecilia_escalation_gate") or "one_way_mirror").strip().lower()
        else:
            _leg = str(cfg.get("cecilia_p2p_mode", "off") or "off").strip().lower()
            raw_cec = {"off": "one_way_mirror", "quarantine_gate": "popup", "direct_throne": "open_gate"}.get(_leg, "one_way_mirror")
        cecilia_gate = raw_cec if raw_cec in ("one_way_mirror", "prime_portal", "popup", "open_gate") else "one_way_mirror"

        try:
            from System.budget_limits import estimate_escalation_cost, load_limits as _load_bl
        except ImportError:
            estimate_escalation_cost = lambda _a, _l: "CPU / RAM mode"
            _load_bl = lambda _c: {"max_session_tokens": 5000000}

        cost_est = estimate_escalation_cost(self.app, int(to_lvl))
        result: Dict[str, Any] = {
            "ok": False,
            "from_lvl": int(from_lvl),
            "to_lvl": int(to_lvl),
            "reason": reason,
            "context": context,
            "cost_estimate": cost_est,
        }

        _max_rec_depth = 8
        try:
            _max_rec_depth = max(1, min(32, int(cfg.get("max_recursion_depth", 8) or 8)))
        except (TypeError, ValueError):
            _max_rec_depth = 8
        if int(depth) >= _max_rec_depth:
            result.update({
                "status": "escalation_refused",
                "gate": "recursion_limit",
                "detail": f"Max recursion depth ({_max_rec_depth}) reached.",
            })
            self._append_escalation_ledger(self.app, result)
            return result

        tracker = getattr(self.app, "budget_tracker", None) if self.app is not None else None

        def _grant(gate_name: str, rung: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            if tracker is not None and hasattr(tracker, "record_escalation"):
                tracker.record_escalation()
            grant = {
                "from_lvl": int(from_lvl),
                "to_lvl": int(to_lvl),
                "gate": gate_name,
                "rung": rung,
                "one_shot": True,
                "depth": int(depth) + 1,
            }
            result.update({
                "ok": True,
                "status": "escalation_granted",
                "gate": gate_name,
                "rung": rung,
                "detail": f"Escalation Lvl {from_lvl} -> Lvl {to_lvl} granted via {gate_name} ({rung}).",
                "grant": grant,
            })
            if extra:
                result.update(extra)
            self._append_escalation_ledger(self.app, result)
            return result

        def _refuse(gate_name: str, rung: str, detail: str, status: str = "escalation_refused") -> Dict[str, Any]:
            result.update({"ok": False, "status": status, "gate": gate_name, "rung": rung, "detail": detail})
            self._append_escalation_ledger(self.app, result)
            return result

        # Strict gate separation: Lvl 7 targets ALWAYS pass cecilia_escalation_gate.
        if int(to_lvl) == 7:
            if cecilia_gate == "one_way_mirror":
                return _refuse("cecilia_escalation_gate", "one_way_mirror", "Lvl 7 Cecilia is in One-way mirror (Off) mode.")
            if cecilia_gate == "open_gate":
                return _grant("cecilia_escalation_gate", "open_gate")
            if cecilia_gate == "popup":
                allowed_pop = self._confirm_escalation_popup(
                    "Escalate to Lvl 7 Cecilia",
                    f"Are you sure? Make sure you're prepared...\n\nRequester: Lvl {from_lvl}\nTarget: Lvl 7 (Cecilia)\nReason: {reason}\nEstimated Cost: {cost_est}",
                )
                if allowed_pop:
                    return _grant("cecilia_escalation_gate", "popup")
                return _refuse("cecilia_escalation_gate", "popup", "User denied or headless timeout on Cecilia escalation popup.")
            if cecilia_gate == "prime_portal":
                triage_cb = getattr(self.app, "_prime_portal_triage", None) if self.app is not None else None
                if callable(triage_cb):
                    try:
                        approved, curated = triage_cb(int(from_lvl), 7, reason, context)
                    except Exception as _te:
                        return _refuse("cecilia_escalation_gate", "prime_portal", f"Prime portal triage error: {_te}")
                    if approved:
                        return _grant("cecilia_escalation_gate", "prime_portal", {"curated_context": str(curated or context)})
                    return _refuse("cecilia_escalation_gate", "prime_portal", str(curated or "Lvl 6 Prime denied escalation to Cecilia."))
                if self.app is not None and hasattr(self.app, "_run_blocking_inference"):
                    try:
                        triage_msgs = [
                            {"role": "system", "content": "You are Serenity Prime (Lvl 6) gating escalation to Lvl 7 Cecilia. Reply APPROVE: <curated brief> or DENY: <reason>."},
                            {"role": "user", "content": f"From Lvl {from_lvl}. Reason: {reason}\nContext: {context[:1200]}"},
                        ]
                        triage_out = str(self.app._run_blocking_inference(triage_msgs, {"max_tokens": 256, "temperature": 0.2}) or "").strip()
                        if triage_out.upper().startswith("APPROVE"):
                            return _grant("cecilia_escalation_gate", "prime_portal", {"curated_context": triage_out})
                        return _refuse("cecilia_escalation_gate", "prime_portal", triage_out or "Prime portal denied escalation.")
                    except Exception as _pe:
                        return _refuse("cecilia_escalation_gate", "prime_portal", f"Prime portal inference error: {_pe}")
                return _refuse("cecilia_escalation_gate", "prime_portal", "Prime portal requires active Lvl 6 Prime triage; none available.")

        # Lvls 1-5 (and Lvl 6 from <6): governed by subagent_escalation_gate.
        if gate == "off":
            return _refuse("subagent_escalation_gate", "off", "Escalation gate is Off: blocked dispatches stay refused.")

        esc_cnt = int(getattr(tracker, "escalation_count", 0)) if tracker is not None else 0
        esc_cap = tracker.max_escalations(cfg) if (tracker is not None and hasattr(tracker, "max_escalations")) else int(cfg.get("max_session_escalations", 10) or 10)

        if gate == "popup":
            allowed_pop = self._confirm_escalation_popup(
                "Allow Subagent Escalation?",
                f"Requester: Lvl {from_lvl}\nTarget: Lvl {to_lvl}\nReason: {reason}\nSession Escalations: {esc_cnt}/{esc_cap}\nEstimated Cost: {cost_est}",
            )
            if allowed_pop:
                return _grant("subagent_escalation_gate", "popup")
            return _refuse("subagent_escalation_gate", "popup", "User denied or headless timeout on subagent escalation popup.")

        # gate == "on"
        if tracker is not None and hasattr(tracker, "can_escalate"):
            can_esc, cnt_now, cap_now = tracker.can_escalate(cfg)
            if not can_esc:
                return _refuse(
                    "subagent_escalation_gate", "on",
                    f"Session escalation cap reached ({cnt_now}/{cap_now}).",
                    status="escalation_cap_reached",
                )
        if tracker is not None:
            tok_cap = int(_load_bl(cfg).get("max_session_tokens", 5000000) or 0)
            if tok_cap > 0 and int(getattr(tracker, "session_tokens", 0)) >= tok_cap:
                return _refuse(
                    "subagent_escalation_gate", "on",
                    f"Session token cap reached ({tracker.session_tokens:,} >= {tok_cap:,}).",
                    status="escalation_cap_reached",
                )
        return _grant("subagent_escalation_gate", "on")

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

        def _emit_dropdown(subagent_id: str, stage: str, level: int, label: str = "", chunk: str = "", duration_ms: float = 0.0, is_thought: bool = False):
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
                        "is_thought": bool(is_thought),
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
                    out = reg.execute("read_file_range", {"path": p, "start": 1, "end": 80})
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
        escalation_depth: int = 0,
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
                if k not in ("temperature", "max_tokens", "stop", "top_p", "min_p", "top_k", "repeat_penalty", "presence_penalty", "frequency_penalty", "tools", "tool_choice"):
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
                    or "<|endoftext|>,<|im_end|>,<|turn>,<turn|>,<|tool_response>,<tool_response|>,<eos>"
                )
                merged = [s.strip() for s in str(raw_str).split(",") if s.strip() and s.strip().lower() not in _SUBAGENT_NEVER_STOP_STRINGS]
                if merged:
                    sub_params["stop"] = merged

        if "stop" not in sub_params and params and isinstance(params.get("stop"), list):
            sub_params["stop"] = [s for s in params["stop"] if isinstance(s, str) and s.strip().lower() not in _SUBAGENT_NEVER_STOP_STRINGS]

        _check_sub_warn = None
        warn_limit = 0
        try:
            from System.budget_limits import (
                get_subagent_max_tokens as _get_sub_max,
                load_subagent_token_caps as _load_sub_caps,
                check_subagent_limit_warnings as _check_sub_warn,
            )
            _cfg_obj = getattr(self.app, "config", None) if self.app else None
            prof_max = _get_sub_max(subagent_level, prof, _cfg_obj)
            warn_limit = int(_load_sub_caps(_cfg_obj)["per_level"].get(str(int(subagent_level)), prof_max) or prof_max)
        except Exception:
            prof_max = max(6144 if int(subagent_level) <= 4 else 8192, int(prof.get("max_tokens", 6144)))
            warn_limit = prof_max
        sub_params["max_tokens"] = prof_max
        sub_params["temperature"] = float(prof.get("temperature", 0.3))

        _pq_warn = getattr(self.app, "process_queue", None) if self.app else None
        _warn_state = {"cum_tokens": 0, "stream_chars": 0, "warned": set()}

        def _emit_limit_warnings(est_total_tokens: int) -> None:
            if _check_sub_warn is None or warn_limit <= 0:
                return
            for _thresh, _wmsg in _check_sub_warn(est_total_tokens, warn_limit, _warn_state["warned"], level=subagent_level):
                try:
                    log_diag(_wmsg)
                except Exception:
                    pass
                if _pq_warn is not None:
                    try:
                        _pq_warn.put({"status": "subagent_log_update", "content": _wmsg})
                    except Exception:
                        pass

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
            if hasattr(self.app, "_prompt_ends_with_preopened_thought"):
                _preopened = bool(self.app._prompt_ends_with_preopened_thought(_model, msgs, sub_params.get("chat_template_kwargs"), _mpath) and _think_on)
            elif hasattr(self.app, "_is_preopened_thought_model"):
                _preopened = bool(self.app._is_preopened_thought_model(_model, _mpath) and _think_on)
            elif hasattr(self.app, "_is_qwen4_model"):
                _preopened = bool(self.app._is_qwen4_model(_model, _mpath) and _think_on)

        _task_line = next((ln.strip() for ln in (user_content or "").splitlines() if ln.strip()), "")
        if _task_line.lower().startswith("task:") or _task_line.lower().startswith("assigned task:"):
            _task_line = _task_line.split(":", 1)[1].strip()
        _activity_label = f"Lvl {subagent_level}: {_task_line[:72]}" if _task_line else f"Lvl {subagent_level} working"
        demux = _SubagentThoughtDemux(
            lambda chunk: emit_dropdown(sub_id, "stream", subagent_level, chunk=chunk, is_thought=False),
            start_in_thought=_preopened,
            activity_label=_activity_label,
            thought_emit_fn=lambda chunk: emit_dropdown(sub_id, "stream", subagent_level, chunk=chunk, is_thought=True),
        )
        raw_out = ""
        reg = getattr(self.app, "tool_registry", None) if self.app else None
        cfg_d = (getattr(self.app, "config", {}) or {}) if self.app else {}
        model_obj = getattr(self.app, "model", None) if self.app else None
        _mpath_str = str(getattr(self.app, "model_path", "") or "") if self.app else ""
        try:
            from main import ChatbotApp as _AppCls
        except Exception:
            _AppCls = None
        if _AppCls is not None:
            tc_mode = _AppCls._get_tool_calling_mode(model_obj, _mpath_str)
            use_native_decls = (tc_mode == "native_jinja")
            use_native_msgs = _AppCls._supports_native_tool_messages(model_obj)
        else:
            use_native_decls = bool(
                self.app and hasattr(self.app, "_supports_native_tool_declarations")
                and self.app._supports_native_tool_declarations(model_obj)
            )
            use_native_msgs = bool(
                self.app and hasattr(self.app, "_supports_native_tool_messages")
                and self.app._supports_native_tool_messages(model_obj)
            )
            tc_mode = "native_jinja" if use_native_decls else ("gemma_manual" if "gemma" in _mpath_str.lower() else "ptc_fallback")
        allowed_names: Optional[set] = None
        sub_defs: List[Dict[str, Any]] = []
        if reg is not None:
            try:
                from System.subagent_tool_center import get_effective_subagent_tools
                overrides = cfg_d.get("subagent_tool_overrides") if isinstance(cfg_d, dict) else {}
                ov_entry = (overrides or {}).get(str(int(subagent_level))) if isinstance(overrides, dict) else None
                # FIX-A (2026-12-19, tri-repo parity): get_definitions(level=1)
                # returns [] by design, which starved the Lvl 1 Speedy Auditor of
                # every tool on the default-mirror path. Base pool for subagent
                # Lvl < 2 now always comes from Lvl 2 defs; get_effective_subagent_tools
                # still applies per-level overrides and disabled-tool filters.
                def_level = 2 if subagent_level < 2 else subagent_level
                all_defs = reg.get_definitions(level=def_level, user_query=user_content)
                allowed_names = set(get_effective_subagent_tools(
                    subagent_level,
                    [d.get("function", {}).get("name", "") for d in all_defs],
                    cfg_d,
                ))
                sub_defs = [d for d in all_defs if d.get("function", {}).get("name", "") in allowed_names]
                _sub_gate = str(cfg_d.get("subagent_escalation_gate", "off") or "off").strip().lower() if isinstance(cfg_d, dict) else "off"
                _max_rec_depth = 8
                try:
                    _max_rec_depth = max(1, min(32, int((cfg_d or {}).get("max_recursion_depth", 8) or 8)))
                except (TypeError, ValueError):
                    _max_rec_depth = 8
                if 1 <= int(subagent_level) <= 6 and _sub_gate != "off" and int(escalation_depth) < _max_rec_depth:
                    allowed_names.add("escalate_to_level")
                    sub_defs.append({
                        "type": "function",
                        "function": {
                            "name": "escalate_to_level",
                            "description": "Call or recurse into any agent level (1-6, or 7 if Cecilia gate allows) when another specialist pass or verification loop is needed.",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "target_level": {"type": "integer", "description": "Target agent level 1..7 (lateral, downward, or upward)."},
                                    "reason": {"type": "string", "description": "Why this call/recursion is required."},
                                    "context": {"type": "string", "description": "Focused context to pass to target level."},
                                },
                                "required": ["target_level", "reason"],
                            },
                        },
                    })
                if sub_defs:
                    if tc_mode == "native_jinja":
                        sub_params["tools"] = sub_defs
                    elif tc_mode == "gemma_manual":
                        def _oq(s: Any) -> str:
                            return f'<|"|>{s}<|"|>'
                        gemma_lines = []
                        for d in sub_defs:
                            fn = d.get("function", {})
                            t_params = fn.get("parameters", {})
                            t_props = t_params.get("properties", {})
                            t_prop_str = ",".join(
                                f"{k}:{{description:{_oq(v.get('description', ''))},type:{_oq(v.get('type', 'STRING'))}}}"
                                for k, v in t_props.items()
                            )
                            t_req_str = ",".join(_oq(r) for r in t_params.get("required", []))
                            gemma_lines.append(
                                f"<|tool>declaration:{fn.get('name', '')}{{description:{_oq(fn.get('description', ''))},"
                                f"parameters:{{properties:{{{t_prop_str}}},required:[{t_req_str}]}}}}<tool|>"
                            )
                        msgs[0]["content"] = f"{msgs[0]['content']}\n\n" + "\n".join(gemma_lines)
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
                    msgs[1]["content"] = (
                        f"{msgs[1]['content']}\n\n"
                        "[TOOLS ACTIVE]: Use the provided tools directly (chaining multiple calls across turns if needed) "
                        "to inspect files, search, or verify claims before answering. Do not report missing data when a tool can fetch it, "
                        "and never echo system directives."
                    )
            except Exception:
                pass

        if self.app and hasattr(self.app, "_run_blocking_inference"):
            try:
                from System.tool_registry import GemmaToolRegistry
                sig = inspect.signature(self.app._run_blocking_inference)
                supports_stream_cb = "stream_callback" in sig.parameters
                supports_out_tc = "out_tool_calls" in sig.parameters
                supports_out_meta = "out_meta" in sig.parameters
                try:
                    max_hops = max(16, int(prof.get("max_tool_hops") or cfg_d.get("max_subagent_tool_hops") or cfg_d.get("max_tool_recursion_depth") or 420000))
                except (TypeError, ValueError):
                    max_hops = 420000
                did_exec_last_hop = False
                nudges_used = 0
                max_sub_nudges = max(3, int(cfg_d.get("max_tool_hesitation_nudges", 3) or 3))
                last_batch_sig = None
                same_batch_streak = 0
                stall_nudged = False
                sub_live_hops: List[Dict[str, Any]] = []

                def _run_until_complete(pass_msgs, pass_params, out_tc=None, track_tool_calls=True):
                    _cur_msgs = list(pass_msgs)
                    _full = ""
                    _last_meta: Dict[str, Any] = {}
                    _prev_chunk = None
                    for _cont_pass in range(65):
                        _s_ev = getattr(self.app, "stop_process", None) if self.app else None
                        _sf_ev = getattr(self.app, "soft_halt_event", None) if self.app else None
                        if _cont_pass > 0 and ((_s_ev is not None and _s_ev.is_set() is True) or (_sf_ev is not None and _sf_ev.is_set() is True)):
                            break
                        _warn_state["stream_chars"] = 0
                        _pass_meta: Dict[str, Any] = {}
                        _ikw: Dict[str, Any] = {}
                        if supports_stream_cb:
                            def _warn_stream_cb(chunk):
                                if chunk:
                                    _warn_state["stream_chars"] += len(str(chunk))
                                    _emit_limit_warnings(_warn_state["cum_tokens"] + (_warn_state["stream_chars"] // 4))
                                demux.feed(chunk)
                            _ikw["stream_callback"] = _warn_stream_cb
                        if supports_out_tc and out_tc is not None:
                            _ikw["out_tool_calls"] = out_tc
                        if supports_out_meta:
                            _ikw["out_meta"] = _pass_meta
                        _chunk = self.app._run_blocking_inference(_cur_msgs, pass_params, **_ikw)
                        _last_meta = _pass_meta
                        _gen_tok = _pass_meta.get("tokens_generated")
                        _warn_state["cum_tokens"] += int(_gen_tok) if isinstance(_gen_tok, int) and _gen_tok > 0 else max(0, len(str(_chunk or "")) // 4)
                        _warn_state["stream_chars"] = 0
                        _emit_limit_warnings(_warn_state["cum_tokens"])
                        if _cont_pass == 0:
                            _full = _chunk or ""
                        else:
                            if not _chunk or _chunk == _prev_chunk:
                                break
                            _full = f"{_full}\n{_chunk}".strip() if _full else _chunk
                        _prev_chunk = _chunk
                        if _pass_meta.get("finish_reason") != "length":
                            break
                        if track_tool_calls and out_tc:
                            break
                        if (_s_ev is not None and _s_ev.is_set() is True) or (_sf_ev is not None and _sf_ev.is_set() is True):
                            break
                        _cur_msgs = list(_cur_msgs) + [
                            {"role": "assistant", "content": _full},
                            {
                                "role": "user",
                                "content": "[SYSTEM CONTINUATION]: Your previous output reached the token limit mid-response. Continue seamlessly from the exact point you stopped and finish your complete answer or remaining tool call without repeating prior text.",
                            },
                        ]
                    return _full, _last_meta

                for _hop in range(max_hops):
                    _stop_ev = getattr(self.app, "stop_process", None) if self.app else None
                    _soft_ev = getattr(self.app, "soft_halt_event", None) if self.app else None
                    if (_stop_ev is not None and _stop_ev.is_set() is True) or (_soft_ev is not None and _soft_ev.is_set() is True):
                        break
                    did_exec_last_hop = False
                    hop_structured_calls: List[Tuple[str, Dict[str, Any]]] = []
                    if _hop > 0 and self.app is not None and hasattr(self.app, "_prompt_ends_with_preopened_thought"):
                        _hop_pre = bool(
                            self.app._prompt_ends_with_preopened_thought(
                                getattr(self.app, "model", None),
                                msgs,
                                sub_params.get("chat_template_kwargs"),
                                getattr(self.app, "model_path", ""),
                            )
                            and bool((sub_params.get("chat_template_kwargs") or {}).get("enable_thinking", True))
                        )
                        demux = _SubagentThoughtDemux(
                            lambda chunk: emit_dropdown(sub_id, "stream", subagent_level, chunk=chunk, is_thought=False),
                            start_in_thought=_hop_pre,
                            activity_label=_activity_label,
                            thought_emit_fn=lambda chunk: emit_dropdown(sub_id, "stream", subagent_level, chunk=chunk, is_thought=True),
                        )
                    raw_out, hop_meta = _run_until_complete(msgs, sub_params, out_tc=hop_structured_calls, track_tool_calls=True)
                    if _AppCls is not None and hasattr(_AppCls, "_split_step_thought_and_visible"):
                        step_think, vis_out = _AppCls._split_step_thought_and_visible(raw_out)
                    else:
                        step_think, vis_out = "", (raw_out or "").strip()
                    parse_src = vis_out if vis_out else raw_out
                    calls: List[Tuple[str, Dict[str, Any]]] = list(hop_structured_calls)
                    if not calls:
                        calls = reg.parse_tool_calls(parse_src) if (reg is not None and hasattr(reg, "parse_tool_calls")) else []
                    if not calls and reg is not None:
                        calls = GemmaToolRegistry.parse_tool_calls_static(parse_src)
                    if not calls and raw_out and raw_out != parse_src:
                        tc_m = re.search(
                            r'(?:<\|tool_call>call:|<ctrl42>call:|<\|tool_call\|>call:|<\|tool>call:|call:[\w_]+\s*\{|(?<![A-Za-z0-9_]):[\w_]+:\s*\{|<tool_call>|\[TOOL_CALLS\]|<function=[\w_]+>|<function\s+name=|<\|start\|>assistant\s+to=(?!user\b|commentary\b|final\b|self\b)[\w.-]+|<(?:[a-zA-Z_][\w.-]*:)?function_calls?\b)[\s\S]*$',
                            raw_out,
                            re.IGNORECASE,
                        )
                        if tc_m:
                            cand = tc_m.group(0).strip()
                            calls = reg.parse_tool_calls(cand) if (reg is not None and hasattr(reg, "parse_tool_calls")) else GemmaToolRegistry.parse_tool_calls_static(cand)
                    if not calls:
                        vis_low = (vis_out or "").lower()
                        looks_like_tool_refusal = bool(
                            sub_defs
                            and nudges_used < max_sub_nudges
                            and not ((_stop_ev is not None and _stop_ev.is_set() is True) or (_soft_ev is not None and _soft_ev.is_set() is True))
                            and (
                                ("insufficient" in vis_low and ("context_slice" in vis_low or "missing" in vis_low))
                                or "cannot access" in vis_low
                                or "do not have access" in vis_low
                                or "no tools" in vis_low
                                or "[delegation directive]" in vis_low
                                or "output contract:" in vis_low
                                or (_AppCls is not None and _AppCls._is_tool_hesitation(vis_out, mid_chain=True))
                            )
                        )
                        if looks_like_tool_refusal:
                            nudges_used += 1
                            msgs.append({"role": "assistant", "content": vis_out or "(Stopped before calling tools.)"})
                            msgs.append({
                                "role": "user",
                                "content": (
                                    "[TOOL CONTINUATION]: You have live tools attached. Do NOT echo directives or claim missing context—call the needed tool(s) immediately now to inspect/verify, then deliver your final answer."
                                ),
                            })
                            continue
                        break
                    exec_batch = []
                    batch_sigs = []
                    for c_idx, (c_name, c_args) in enumerate(calls[:64]):
                        _stop_ev = getattr(self.app, "stop_process", None) if self.app else None
                        _soft_ev = getattr(self.app, "soft_halt_event", None) if self.app else None
                        if (_stop_ev is not None and _stop_ev.is_set() is True) or (_soft_ev is not None and _soft_ev.is_set() is True):
                            break
                        norm_name = GemmaToolRegistry.TOOL_ALIAS_MAP.get(str(c_name).lower(), str(c_name))
                        dict_args = dict(c_args) if isinstance(c_args, dict) else {}
                        _sub_cancelled = False
                        if norm_name == "escalate_to_level":
                            try:
                                _tgt = int(dict_args.get("target_level", 0))
                            except (TypeError, ValueError):
                                _tgt = 0
                            _rsn = str(dict_args.get("reason", "") or "Subagent requested escalation")
                            _ctx = str(dict_args.get("context", "") or user_content[:1200])
                            if _tgt < 1 or _tgt > 7:
                                obs = f"[ESCALATION REFUSED]: target_level ({_tgt}) must be between 1 and 7."
                            else:
                                _esc_res = self.request_escalation(subagent_level, _tgt, _rsn, context=_ctx, depth=escalation_depth)
                                if _esc_res.get("ok") and _esc_res.get("grant"):
                                    _sub_res = self.run_subagent(
                                        orchestrator_level=subagent_level,
                                        subagent_level=_tgt,
                                        task_description=_esc_res.get("curated_context") or _ctx or _rsn,
                                        params=params,
                                        restore_orchestrator=False,
                                        escalation_grant=_esc_res["grant"],
                                        escalation_depth=escalation_depth + 1,
                                    )
                                    obs = str(_sub_res.get("output", ""))
                                else:
                                    obs = f"[ESCALATION {_esc_res.get('status', 'refused').upper()}]: {_esc_res.get('detail', '')}"
                        elif allowed_names is not None and norm_name not in allowed_names:
                            obs = f"Notice: Tool '{norm_name}' is not enabled for Subagent Lvl {subagent_level}."
                        else:
                            _sub_cancelled = False
                            if (
                                self.app is not None
                                and isinstance(getattr(self.app, "tool_cancel_event", None), threading.Event)
                                and hasattr(self.app, "_execute_tool_cancellable")
                                and callable(self.app._execute_tool_cancellable)
                            ):
                                obs, _sub_cancelled = self.app._execute_tool_cancellable(norm_name, dict_args)
                            else:
                                obs = reg.execute(norm_name, dict_args)
                            if _sub_cancelled:
                                _tc_ev = getattr(self.app, "tool_cancel_event", None)
                                if _tc_ev is not None and not (_stop_ev is not None and _stop_ev.is_set() is True):
                                    _tc_ev.clear()
                        _obs_preview = str(obs)
                        _ok_obs = not (
                            _sub_cancelled
                            or _obs_preview.startswith("Notice:")
                            or _obs_preview.startswith("[SECURITY RESTRICTION]")
                            or _obs_preview.startswith("[USER DENIED]")
                            or _obs_preview.startswith("[TOOL HALTED BY USER")
                        )
                        if _ok_obs:
                            record_dmn_trace(
                                "tool_call",
                                tool=norm_name,
                                args=dict_args,
                                result_preview=_obs_preview[:2000],
                                ok=True,
                                source=f"subagent_lvl_{subagent_level}",
                            )
                        emit_dropdown(sub_id, "stream", subagent_level, chunk=f"\n[Tool {norm_name}] -> {str(obs)[:160]}\n")
                        exec_batch.append((f"sub_{subagent_level}_{_hop}_{c_idx}", norm_name, dict_args, str(obs), _ok_obs))
                        batch_sigs.append((norm_name, json.dumps(dict_args, sort_keys=True, default=str), _ok_obs))
                    did_exec_last_hop = True
                    if bool(cfg_d.get("dmn_save_tool_traces", False)) and exec_batch:
                        try:
                            from System.tool_trace import build_live_trace_hop as _build_sub_hop
                            sub_live_hops.append(_build_sub_hop(
                                depth=_hop,
                                inline_text=vis_out or "",
                                step_thought=step_think or "",
                                executed_records=[
                                    {
                                        "call_id": cid,
                                        "call_name": cn,
                                        "args": ca,
                                        "observation": obs_s,
                                        "ok": ok_f,
                                        "cached": False,
                                    }
                                    for cid, cn, ca, obs_s, ok_f in exec_batch
                                ],
                                save_reasoning=bool(cfg_d.get("dmn_save_reasoning_traces", False)),
                            ))
                        except Exception:
                            pass
                    cur_batch_sig = tuple(batch_sigs)
                    if cur_batch_sig and cur_batch_sig == last_batch_sig:
                        same_batch_streak += 1
                    else:
                        last_batch_sig = cur_batch_sig
                        same_batch_streak = 1
                    if same_batch_streak >= 5:
                        break
                    if use_native_msgs:
                        if _AppCls is not None:
                            asst_msg = _AppCls._build_native_tool_call_msg(
                                [
                                    {"call_id": cid, "call_name": cn, "args": ca}
                                    for cid, cn, ca, _, _ in exec_batch
                                ],
                                step_thought=step_think,
                                model_obj=model_obj,
                            )
                        else:
                            asst_msg = {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {"id": cid, "type": "function", "function": {"name": cn, "arguments": ca}}
                                    for cid, cn, ca, _, _ in exec_batch
                                ],
                            }
                            if step_think:
                                asst_msg["reasoning_content"] = step_think
                        msgs.append(asst_msg)
                        for cid, cn, _, obs_s, _ in exec_batch:
                            msgs.append({"role": "tool", "tool_call_id": cid, "name": cn, "content": obs_s})
                    else:
                        summary_str = "Executed tools: " + ", ".join(f"`{cn}`({ca})" for _, cn, ca, _, _ in exec_batch)
                        obs_block = "\n\n".join(f"[{cn}]\n{obs_s}" for _, cn, _, obs_s, _ in exec_batch)
                        msgs.append({"role": "assistant", "content": summary_str})
                        msgs.append({"role": "user", "content": f"[Tool Results]\n{obs_block}\n\nEvaluate these results and call another tool if needed or provide your final answer."})
                    if same_batch_streak >= 3 and not stall_nudged:
                        stall_nudged = True
                        msgs.append({"role": "user", "content": "[STALL CIRCUIT BREAKER]: You repeated the exact same tool call(s) 3 times. Call a DIFFERENT tool/path or deliver your final answer now."})
                _halted_loop = (
                    (getattr(self.app, "stop_process", None) is not None and self.app.stop_process.is_set() is True)
                    or (getattr(self.app, "soft_halt_event", None) is not None and self.app.soft_halt_event.is_set() is True)
                ) if self.app else False
                if did_exec_last_hop and not _halted_loop:
                    synth_params = {k: v for k, v in sub_params.items() if k not in ("tools", "tool_choice")}
                    msgs.append({"role": "user", "content": "Tool hop limit reached. Deliver your concise final grounded answer now from the tool results gathered above."})
                    raw_out, _ = _run_until_complete(msgs, synth_params, out_tc=None, track_tool_calls=False)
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

        # Optional DMN reasoning-trace record: only for completed (successful) subagent turns.
        if clean_think and clean_ans:
            record_dmn_trace(
                "reasoning",
                trace=re.sub(r"\n{3,}", "\n\n", clean_think).strip()[:4000],
                ok=True,
                source=f"subagent_lvl_{subagent_level}",
            )

        # Bounded recovery pass if model exhausted max_tokens inside reasoning (skip if halted)
        _halted_sub = (
            (getattr(self.app, "stop_process", None) is not None and self.app.stop_process.is_set() is True)
            or (getattr(self.app, "soft_halt_event", None) is not None and self.app.soft_halt_event.is_set() is True)
        ) if self.app else False
        if not _halted_sub and not clean_ans and clean_think and self.app and hasattr(self.app, "_run_blocking_inference"):
            self._record_subagent_anomaly(
                subagent_level,
                "reasoning_truncation",
                detail=f"Truncated inside reasoning at {len(clean_think)} chars (max_tokens={prof_max})",
                thought_chars=len(clean_think),
                output_chars=0,
                max_tokens=prof_max,
                duration_ms=(time.time() - t_inv) * 1000.0,
            )
            rec_params = {k: v for k, v in sub_params.items() if k not in ("tools", "tool_choice")}
            rec_ctk = dict(rec_params.get("chat_template_kwargs") or {})
            rec_ctk["enable_thinking"] = False
            rec_params["chat_template_kwargs"] = rec_ctk
            rec_params["max_tokens"] = prof_max
            _think_tail = "\n".join(clean_think.splitlines()[-200:])
            rec_msgs = list(msgs) + [
                {"role": "assistant", "content": _think_tail},
                {
                    "role": "user",
                    "content": "Emit ONLY your complete final answer now with zero additional thinking or tool calls.",
                },
            ]
            try:
                rec_raw, _ = _run_until_complete(rec_msgs, rec_params, out_tc=None, track_tool_calls=False)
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
            self._record_subagent_anomaly(
                subagent_level,
                "empty_answer_after_reasoning",
                detail=f"Empty visible answer after {len(clean_think)} chars thought (max_tokens={prof_max})",
                thought_chars=len(clean_think),
                output_chars=0,
                max_tokens=prof_max,
                duration_ms=(time.time() - t_inv) * 1000.0,
            )
            final_out = f"[Subagent Lvl {subagent_level} produced reasoning ({len(clean_think)} chars) without a final visible answer.]"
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

        # Persist completed subagent multi-hop trajectory to live_traces/ for training use
        if clean_ans and bool(cfg_d.get("dmn_save_tool_traces", False)) and self.app is not None:
            try:
                from System.tool_trace import (
                    append_live_trace_jsonl as _append_sub_trace,
                    build_live_trace_record as _build_sub_rec,
                )
                _sub_mpath = getattr(self.app, "model_path", "")
                _sub_mname = os.path.basename(_sub_mpath) if isinstance(_sub_mpath, str) and _sub_mpath else ""
                _save_r = bool(cfg_d.get("dmn_save_reasoning_traces", False))
                _sub_rec = _build_sub_rec(
                    user_input=user_content,
                    final_response=final_out,
                    hops=sub_live_hops if "sub_live_hops" in locals() else [],
                    system_prompt=system_prompt,
                    level=int(subagent_level),
                    model_name=_sub_mname,
                    final_thought=clean_think if _save_r else "",
                    save_reasoning=_save_r,
                    domain=f"subagent_lvl_{subagent_level}",
                )
                _append_sub_trace(_sub_rec, getattr(self.app, "script_dir", None))
            except Exception:
                pass

        if not demux.emitted_any and final_out:
            emit_dropdown(sub_id, "stream", subagent_level, chunk=final_out)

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
        escalation_grant: Optional[Dict[str, Any]] = None,
        escalation_depth: int = 0,
        instance_id: str = "",
        context_action: str = "resume",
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
                from System.budget_limits import load_limits as _load_bl, check_subagent_limit_warnings as _check_sess_warn
                _cap = int(_load_bl(getattr(self.app, "config", None) or {}).get("max_session_tokens", 5000000))
                if _cap > 0 and tracker.session_tokens >= _cap:
                    return {
                        "ok": False,
                        "level": subagent_level,
                        "output": f"[BUDGET HALT]: Session token cap reached ({tracker.session_tokens:,} >= {_cap:,}).",
                        "duration_ms": 0.0,
                    }
                if _cap > 0:
                    _sess_warned = getattr(tracker, "_subagent_warned_pcts", None)
                    if not isinstance(_sess_warned, set):
                        _sess_warned = set()
                        setattr(tracker, "_subagent_warned_pcts", _sess_warned)
                    for _, _swm in _check_sess_warn(tracker.session_tokens, _cap, _sess_warned, level=subagent_level):
                        _pq_s = getattr(self.app, "process_queue", None)
                        if _pq_s is not None:
                            _pq_s.put({"status": "subagent_log_update", "content": _swm})
        except Exception:
            pass

        allowed = get_available_subagents(orchestrator_level)
        _grant_ok = (
            isinstance(escalation_grant, dict)
            and escalation_grant.get("one_shot") is True
            and int(escalation_grant.get("to_lvl", -1)) == int(subagent_level)
        )
        if subagent_level not in allowed and not _grant_ok:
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

        # Optional multi-instance persistent disk context (e.g., Lvl 1_1, Lvl 1_2)
        inst_id = ""
        inst_prior_ctx = ""
        _act = str(context_action or "resume").strip().lower()
        if str(instance_id or "").strip() or _act == "new":
            inst_id = self.instance_store.resolve_instance_id(subagent_level, instance_id)
            if _act == "reset":
                ok_rst, err_rst = self.instance_store.reset_instance(inst_id, subagent_level, orchestrator_level)
                if not ok_rst:
                    return {
                        "ok": False,
                        "level": subagent_level,
                        "instance_id": inst_id,
                        "output": err_rst,
                        "duration_ms": 0.0,
                    }
            ok_ctx, ctx_data, err_ctx = self.instance_store.load_context(inst_id, subagent_level, orchestrator_level)
            if not ok_ctx:
                return {
                    "ok": False,
                    "level": subagent_level,
                    "instance_id": inst_id,
                    "output": err_ctx,
                    "duration_ms": 0.0,
                }
            inst_prior_ctx = InstanceContextStore.format_prior_context(ctx_data)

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

            _inst_tag = f" [{inst_id}]" if inst_id else ""
            _emit_dropdown(sub_id, "spawn", subagent_level, label=f"{role_name}{_inst_tag} (Tool Call)")
            _log_subagent(f"[SUBAGENT LVL {subagent_level}{_inst_tag} ({role_name})] Task: {task_description[:160]}")

            sys_prompt = prof.get("system_prompt") or f"You are Subagent Level {subagent_level} ({role_name})."
            try:
                _bus_inbox = self.subagent_bus.format_inbox(subagent_level)
                if _bus_inbox:
                    sys_prompt = f"{sys_prompt}\n\n{_bus_inbox}"
            except Exception:
                pass
            try:
                from System.serenity_mail_courier import build_s2s_runtime_context
                _s2s_sub_ctx = build_s2s_runtime_context(self.app, subagent_level)
                if _s2s_sub_ctx:
                    sys_prompt = f"{sys_prompt}\n\n{_s2s_sub_ctx}"
            except Exception:
                pass
            _ctx_lines = (context_slice or "").splitlines(keepends=True)
            _ctx_line_cap = max(2000, int(prof.get("context_budget_tokens", 65536) or 65536) // 16)
            bounded_ctx = "".join(_ctx_lines[:_ctx_line_cap]) if len(_ctx_lines) > _ctx_line_cap else (context_slice or "")

            if subagent_level == 2:
                # Lvl 2: Route local-path/repo crawls locally; only use web_search for non-local queries
                q = (search_query or "").strip() or extract_search_query(task_description or bounded_ctx)
                is_local = self._is_local_search_task(task_description, q)
                raw_search = ""
                if is_local:
                    _emit_dropdown(sub_id, "stream", 2, chunk=f"Local-path inspection: '{q[:80]}'")
                    local_evidence = self._gather_local_search_context(task_description, q)
                    parts = [f"Task: {task_description}"]
                    if inst_prior_ctx:
                        parts.append(inst_prior_ctx)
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
                    if inst_prior_ctx:
                        parts.append(inst_prior_ctx)
                    if bounded_ctx:
                        parts.append(f"Focused Context Slice:\n{bounded_ctx}")
                    _sr_lines = str(raw_search).splitlines(keepends=True)
                    _sr_bounded = "".join(_sr_lines[:1000]) if len(_sr_lines) > 1000 else str(raw_search)
                    parts.append(f"Raw Search Output:\n{_sr_bounded}")
                    parts.append(
                        "Distill only verified, relevant facts with source labels. "
                        "If the search hits are off-topic or blocked offline, distill from Focused Context Slice or state plainly what is unavailable."
                    )
                    distill_input = "\n\n".join(parts)

                _, output_text = self._invoke_subagent_llm(
                    2, sub_id, sys_prompt, distill_input, params, _emit_dropdown, _log_diag,
                    escalation_depth=escalation_depth,
                )
                output_text = f"Query: '{q}'\n{output_text}"
            else:
                user_payload = f"Assigned Task:\n{task_description}"
                if inst_prior_ctx:
                    user_payload += f"\n\n{inst_prior_ctx}"
                if bounded_ctx:
                    user_payload += f"\n\nFocused Context Slice:\n{bounded_ctx}"
                _, output_text = self._invoke_subagent_llm(
                    subagent_level, sub_id, sys_prompt, user_payload, params, _emit_dropdown, _log_diag,
                    escalation_depth=escalation_depth,
                )

            # Publish [SUBAGENT_MSG to=<lvl|all> topic=<topic>]: <body> lines for peer subagents
            try:
                for _bus_m in re.finditer(r'\[SUBAGENT_MSG\s+to=(\d+|all|\*)\s+topic=([^\]]+?)\]\s*:\s*(.+)', output_text or ""):
                    self.subagent_bus.post(subagent_level, _bus_m.group(1), _bus_m.group(2).strip(), _bus_m.group(3).strip())
            except Exception:
                pass
            dur_ms = round((time.time() - t0) * 1000.0, 1)
            _saved_ctx_path = ""
            if inst_id:
                try:
                    _saved_ctx_path = self.instance_store.save_turn(
                        inst_id, subagent_level, orchestrator_level,
                        task_description, bounded_ctx, output_text, duration_ms=dur_ms,
                    )
                except Exception:
                    _saved_ctx_path = ""
            _log_agentic(f"Tool Subagent Lvl {subagent_level} ({role_name}) completed in {dur_ms}ms ({len(output_text)} chars).")
            _emit_dropdown(sub_id, "done", subagent_level, duration_ms=dur_ms)
            res_dict = {
                "ok": True,
                "level": subagent_level,
                "name": role_name,
                "output": output_text,
                "duration_ms": dur_ms,
            }
            if inst_id:
                res_dict["instance_id"] = inst_id
                if _saved_ctx_path:
                    res_dict["context_path"] = _saved_ctx_path
            return res_dict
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

        cfg_d = {}
        if self.app is not None and hasattr(self.app, "config"):
            _cfg_raw = self.app.config
            if isinstance(_cfg_raw, dict):
                cfg_d = _cfg_raw
        try:
            from serenity_resources import resolve_delegation_routing_key, get_custom_workflow_steps
            routing = resolve_delegation_routing_key(
                cfg_d.get("delegation_routing", ""),
                cfg_d.get("delegation_mode", ""),
                cfg_d.get("delegation_architecture", ""),
            )
        except Exception:
            get_custom_workflow_steps = None
            routing = "custom" if str(cfg_d.get("delegation_routing", "")).lower() == "custom" else "orchestrator"

        step_plan: List[Dict[str, Any]] = []
        if routing == "custom" and get_custom_workflow_steps is not None:
            _wf_key = str(cfg_d.get("delegation_custom_workflow", "") or "").strip() or "verify_adjust_implement"
            _wf_steps = get_custom_workflow_steps(_wf_key, cfg_d.get("delegation_custom_workflows"))
            step_plan = [
                {"lvl": s.get("lvl", "orchestrator"), "role": str(s.get("role", "") or ""), "brief": str(s.get("brief", "") or "")}
                for s in _wf_steps if isinstance(s, dict)
            ]
        else:
            step_plan = [{"lvl": int(l), "role": "dynamic", "brief": ""} for l in selected]
        mode = routing
        _log_subagent(f"[ROUTING] Mode: '{mode}' | Step plan: {[s.get('lvl') for s in step_plan]}")

        step_idx = 1
        reasoning_res = ""
        last_output = ""

        try:
            execution_queue: List[Dict[str, Any]] = step_plan

            max_subagent_steps = int(cfg_d.get("max_subagent_steps", 64))

            while execution_queue and step_idx <= max_subagent_steps:
                _stop_ev = getattr(self.app, "stop_process", None) if self.app else None
                _soft_ev = getattr(self.app, "soft_halt_event", None) if self.app else None
                if (_stop_ev is not None and _stop_ev.is_set() is True) or (_soft_ev is not None and _soft_ev.is_set() is True):
                    break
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

                # --- Visibility guard (Part B item 5 + Part E): never silently skip ---
                if target_lvl not in _allowed_now:
                    _esc = self.request_escalation(
                        orchestrator_level, target_lvl,
                        f"Workflow step {step_idx} targets Lvl {target_lvl}, not visible to Orchestrator Lvl {orchestrator_level} (allowed: {_allowed_now}).",
                        context=_step_role,
                    )
                    _log_subagent(f"[VISIBILITY GUARD] Step {step_idx} (Lvl {target_lvl}) routed to escalation: {_esc.get('status')} — {_esc.get('detail', '')}")
                    if not _esc.get("ok"):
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

                    # Optional explicit next-agent delegation tag (cycles/recursion allowed within max_subagent_steps)
                    m_del = re.search(r'(?:<delegate:lvl\s*|\[DELEGATE:\s*Lvl\s*|delegate_subtask\(subagent_level=)([1-6])', clean_res, re.IGNORECASE)
                    if m_del and (step_idx + len(execution_queue)) <= max_subagent_steps:
                        req_next = int(m_del.group(1))
                        allowed_sub = get_available_subagents(orchestrator_level)
                        if req_next in allowed_sub:
                            execution_queue.append({"lvl": req_next, "role": "dynamic_delegate", "brief": "Recursive/follow-up delegation request from Lvl 5."})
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
            f"=== CUSTOM WORKFLOW MASTER BRIEFING ===\n"
            f"[Trace ID]: {trace.trace_id}\n"
            f"[Routing]: {mode or 'orchestrator'}\n"
            f"[Dispatched Agents]: {selected}\n"
            f"[Handoff Ledger]:\n{ledger_block}\n"
            f"[1. Factual Base]:\n{facts_summary}\n"
            f"{cat_summary}\n"
            f"[3. Core Deductions]:\n{reasoning_summary}"
            f"{nuance_summary}\n"
            f"============================================="
        )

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