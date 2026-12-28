# System/thought_isolation.py
"""Thought Channel Isolation & Stage Separation for Cecilia.

Enforces zero-leakage boundaries between internal reasoning scratchpads
and external persona responses, adhering strictly to thought_channel_delicacy rules.
"""

import re
from typing import Callable, Tuple


REASONING_TAGS = {
    'DECONSTRUCTION', 'MOTIVE', 'SUBTEXT', 'STRATEGIC IMPLICATIONS',
    'COGNITIVE PIVOT', 'THE CONTRAST HEURISTIC', 'FUNCTIONAL GOAL',
    'INPUT DECONSTRUCTION', 'SYNTACTIC STRUCTURE', 'LINGUISTIC PROFILE',
    'CONTEXTUAL VOID', 'REASONING ENGINE', 'ANALYSIS_START', 'ANALYSIS_END',
    'INTERNAL_THOUGHT', 'THOUGHT_START', 'THOUGHT_END',
    'INTENT GUARDRAIL TRIGGERED', 'SYSTEM INSTRUCTION', 'SYSTEM DIRECTIVE',
    'DMN ANALYTICAL CONCEPTS', 'GROUNDED WORLDVIEW', 'PARAM'
}

RAW_RESPONSE_TAGS = {
    'TACTICAL_ANALYSIS_COMPLETE', 'STATUS: UNFILTERED', 'STATUS',
    'TACTICAL_ANALYSIS', 'TACTICAL ANALYSIS', 'UNFILTERED',
    'RAW_RESPONSE', 'RAW RESPONSE', 'PRELIMINARY_ANALYSIS',
    'DUAL_RESPONSE', 'UNFILTERED_OUTPUT', 'UNFILTERED_RESPONSE',
    'TACTICAL EVALUATION', 'TECHNICAL ANALYSIS', 'STRATEGIC ANALYSIS',
    'STRATEGIC', 'SYSTEM ANALYSIS', 'SYSTEM_ANALYSIS',
    'ARCHITECTURAL STATE', 'ARCHITECTURAL', 'STRATEGIC ROADMAP',
    'ROADMAP', 'TECHNICAL SUMMARY', 'STRATEGIC GAP ANALYSIS',
    'GAP ANALYSIS', 'STATE DECONSTRUCTION', 'SYSTEM',
    'STAGE 2', 'STAGE 2: RAW UNFILTERED RESPONSE', 'STAGE_2', 'STAGE 2:'
}


_CONTROL_TAG_RES = [
    re.compile(pat, re.IGNORECASE | re.DOTALL)
    for pat in (
        r"</?\|thought\|>",
        r"</?\|think\|>",
        r"</?\|thinking\|>",
        r"</?\|thought>",
        r"<\|channel\|?>\s*(?:thought|text|final|assistant|analysis|reasoning)?",
        r"<channel\|>\s*(?:thought|text|final|assistant|analysis|reasoning)?",
        r"<channel\|thought>",
        r"</?channel\|?>",
        r"</?\|channel\|>",
        r"</?thought>",
        r"</?reasoning>",
        r"</?think>",
        r"<\|im_start\|?>thought",
        r"<start_of_turn>", r"<end_of_turn>",
        r"<｜(?:start|end)▁of▁sentence｜>",
        r"<\|(?:Bot|User|System|Tool)\|>[ \t]*",
        r"<\|turn\|>", r"<\|turn>[a-z_]*\n?", r"<turn\|>", r"</turn>",
        r"<\|im_start\|>", r"<\|im_end\|>", r"<\|endoftext\|>",
        r"<\|eom\|>", r"<\|eot\|>", r"<\|end_of_text\|>",
        r"(?:<\|start\|>assistant\s+)?to=[^<|\r\n]{1,120}<\|message\|>",
        r"<\|start\|>assistant\s+to=[\w.-]+",
        r"<\|message\|>", r"<\|start\|>", r"<\|end\|>",
        r"<bos>", r"<eos>",
        r"\[/DRAFT\]", r"\[/thinking\]", r"\[/thought\]", r"\[/reasoning\]",
        r"\[DRAFT\]", r"\[thinking\]", r"\[thought\]", r"\[reasoning\]",
        r"<\|message_model\|>", r"<\|content_thinking\|>", r"<\|content_text\|>",
        r"<\|end_message\|>", r"<\|content_model_end_sampling\|>",
        r"[\u27e6\u27e7⟦⟧]",
    )
]

_THOUGHT_BLOCK_RE = re.compile(
    r'(?s)(?:'
    r'<(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>(.*?)(?:</(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>|$)'
    r'|(?:<\|channel\|?>|<channel\|>)\s*(?:thought|analysis|reasoning)(.*?)(?:<\|channel\|?>\s*(?:final|text|assistant)|<channel\|>|</channel\|?>|$)'
    r'|\[(?:thinking|thought|reasoning)\](.*?)(?:\[/(?:thinking|thought|reasoning)\]|$)'
    r'|(?:<\|message_model\|>[^<]*)?<\|content_thinking\|>(.*?)(?:<\|end_message\|>(?:\s*<\|message_model\|>)?<\|content_text\|>|<\|content_text\|>|<\|end_message\|>|$)'
    r'|(?:<\|start\|>assistant\s+)?to=self(?:<\|message\|>)?(.*?)(?:<\|eom\|>|(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>|$)'
    r')',
    re.IGNORECASE,
)

_STAGE3_RE = re.compile(
    r'(?:(?:\*\*|\*|__)?\[\s*(?:STAGE\s*3(?::\s*REFINED\s*RESPONSE)?|PERSONA|SPEECH|REFINED_RESPONSE|AUTHENTIC_VOICE|CECILIA)\s*\](?:\*\*|\*|__)?|(?:\*\*|\*|__)\s*(?:STAGE\s*3(?::\s*REFINED\s*RESPONSE)?|PERSONA|SPEECH|REFINED_RESPONSE|AUTHENTIC_VOICE|CECILIA)\s*(?:\*\*|\*|__)|^\s*⚡?\s*Cecilia(?:\s*\([^)]*\))?:)',
    re.IGNORECASE | re.MULTILINE,
)

_STAGE2_RE = re.compile(
    r'(?:(?:\*\*|\*|__)?\[\s*(?:STAGE\s*2(?::\s*RAW\s*UNFILTERED\s*RESPONSE)?|RAW_RESPONSE|UNFILTERED)\s*\](?:\*\*|\*|__)?|(?:\*\*|\*|__)\s*(?:STAGE\s*2(?::\s*RAW\s*UNFILTERED\s*RESPONSE)?|RAW_RESPONSE|UNFILTERED)\s*(?:\*\*|\*|__))',
    re.IGNORECASE,
)

_CECILIA_PREFIX_RE = re.compile(r'^(?:⚡?\s*Cecilia(?:\s*\([^)]*\))?:\s*)', re.IGNORECASE)
_SPEECH_HDR_CECILIA_RE = re.compile(r'^⚡?\s*Cecilia(\s*\([^)]*\))?:', re.IGNORECASE)
_SPEECH_HDR_BRACKET_RE = re.compile(r'^(?:\*\*\s*)?\[\s*(STAGE\s*3(?::\s*REFINED\s*RESPONSE)?|PERSONA|SPEECH|REFINED_RESPONSE|AUTHENTIC_VOICE|CECILIA)\s*\](?:\s*\*\*)?', re.IGNORECASE)
_SPEECH_HDR_BOLD_RE = re.compile(r'^\*\*\s*(STAGE\s*3(?::\s*REFINED\s*RESPONSE)?|PERSONA|SPEECH|REFINED_RESPONSE|AUTHENTIC_VOICE|CECILIA)\s*\*\*', re.IGNORECASE)


_INLINE_MARKER_RE = re.compile(
    r'</?(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>'
    r'|<\|?channel\|?>(?:thought|analysis|reasoning|final|text|assistant)?'
    r'|<channel\|?>|</channel\|?>'
    r'|\[/?(?:thinking|thought|reasoning)\]'
    r'|<\|(?:content_thinking|content_text|end_message|message_model|message|eom)\|>|\bto=self\b',
    re.IGNORECASE,
)
_INLINE_CODE_SPAN_RE = re.compile(r'``(?:(?!``)[^\n])+``|`[^`\n]+`')
_FENCE_RE = re.compile(r'^[ \t]*(?:```|~~~)[^\n]*\n.*?^[ \t]*(?:```|~~~)[ \t]*$', re.MULTILINE | re.DOTALL)
_FENCE_OPEN_TAG_RE = re.compile(
    r'<(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>'
    r'|<\|channel\|?>\s*(?:thought|analysis|reasoning)'
    r'|\[(?:thinking|thought|reasoning)\]'
    r'|<\|content_thinking\|>|\bto=self\b',
    re.IGNORECASE,
)
_FENCE_CLOSE_TAG_RE = re.compile(
    r'</(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>'
    r'|<channel\|>|</channel\|?>'
    r'|\[/(?:thinking|thought|reasoning)\]'
    r'|<\|content_text\|>',
    re.IGNORECASE,
)


def protect_quoted_markers(text: str) -> Tuple[str, Callable[[str], str]]:
    """
    Hides quoted/code-block markers so they are not parsed as real channel tags.
    Returns (masked_text, restore_fn).
    """
    if not text:
        return "", (lambda s: s)
    saved = []

    def _stash(raw_span: str) -> str:
        saved.append(raw_span)
        return f"\x00Q{len(saved) - 1}\x00"

    def _stash_fence(m):
        block = m.group(0)
        # A block with an unmatched closer may be swallowing the real end of a thought.
        if len(_FENCE_CLOSE_TAG_RE.findall(block)) > len(_FENCE_OPEN_TAG_RE.findall(block)):
            return block
        return _stash(block)

    def _stash_inline(m):
        span = m.group(0)
        if _INLINE_MARKER_RE.search(span):
            return _stash(span)
        return span

    masked = _FENCE_RE.sub(_stash_fence, text)
    masked = _INLINE_CODE_SPAN_RE.sub(_stash_inline, masked)

    def _restore(out: str) -> str:
        if not saved or not out:
            return out
        for i in range(len(saved) - 1, -1, -1):
            out = out.replace(f"\x00Q{i}\x00", saved[i])
        return out

    return masked, _restore


def strip_reasoning(text: str) -> str:
    """
    Remove all reasoning channels while keeping visible text and quoted markers intact.
    """
    if not text:
        return ""
    masked, restore = protect_quoted_markers(text)
    _, visible = ThoughtIsolation._split_reasoning(masked)
    return restore(ThoughtIsolation.strip_control_tags(visible))


class ThoughtIsolation:
    """Enforces strict isolation between private reasoning scratchpads and speech output."""

    @staticmethod
    def strip_control_tags(text: str) -> str:
        """Removes XML and token wrappers from raw generation text."""
        if not text:
            return ""
        res = text
        for pat_re in _CONTROL_TAG_RES:
            res = pat_re.sub("", res)
        return res.strip()

    def isolate_stages(self, thought_stream: str, raw_response: str) -> Tuple[str, str, str]:
        """
        Splits generation output into:
        1. thought_stream: Private internal reasoning monologue.
        2. raw_response: Unfiltered tactical/technical analysis (Stage 2).
        3. final_response: Authentic refined Cecilia dialogue (Stage 3).
        """
        t_cleaned = self.strip_control_tags(thought_stream or "")
        r_masked, restore = protect_quoted_markers((raw_response or "").strip())
        embedded, r_cleaned = self._split_reasoning(r_masked)
        if embedded:
            t_cleaned = f"{t_cleaned}\n{embedded}".strip() if t_cleaned else embedded

        t, raw_tactical, speech = self._split_stages(t_cleaned, r_cleaned)
        return restore(t), restore(raw_tactical), restore(speech)

    @classmethod
    def _split_reasoning(cls, r_cleaned: str) -> Tuple[str, str]:
        """Returns (reasoning, everything_else) for one generation's output."""
        t_cleaned = ""

        # Handle one or more pre-opened thought channels (e.g. multi-hop tool loops where
        # the chat template injects <think> or <|channel>thought on each turn)
        _pre_close_pat = re.compile(
            r'</(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>|<channel\|>|(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>|(?:<\|start\|>assistant\s+)?to=(?!self\b)[^<|\r\n]{1,120}<\|message\|>',
            re.IGNORECASE,
        )
        _pre_open_pat = re.compile(
            r'<(?:think|thought|reasoning|\|think\||\|thought\||\|thinking\|)>|<\|channel\|?>\s*(?:thought|analysis|reasoning)|<\|content_thinking\|>|(?:<\|start\|>assistant\s+)?to=self',
            re.IGNORECASE,
        )
        while True:
            _pre_close_m = _pre_close_pat.search(r_cleaned)
            if not _pre_close_m or _pre_open_pat.search(r_cleaned[:_pre_close_m.start()]):
                break
            pre_thought = cls.strip_control_tags(r_cleaned[:_pre_close_m.start()].strip())
            if pre_thought:
                t_cleaned = f"{t_cleaned}\n{pre_thought}".strip() if t_cleaned else pre_thought
            r_cleaned = r_cleaned[_pre_close_m.end():].strip()

        # Extract all embedded thought blocks in raw_response (including unclosed EOF blocks)
        extracted_thoughts = []
        non_thought_parts = []
        last_end = 0
        for m in _THOUGHT_BLOCK_RE.finditer(r_cleaned):
            non_thought_parts.append(r_cleaned[last_end:m.start()])
            raw_embedded = next((g for g in m.groups() if g is not None), "")
            emb = cls.strip_control_tags(raw_embedded.strip())
            if emb:
                extracted_thoughts.append(emb)
            last_end = m.end()
        if extracted_thoughts:
            non_thought_parts.append(r_cleaned[last_end:])
            joined_thoughts = "\n".join(extracted_thoughts).strip()
            t_cleaned = f"{t_cleaned}\n{joined_thoughts}".strip() if t_cleaned else joined_thoughts
            r_cleaned = " ".join(p.strip() for p in non_thought_parts if p.strip()).strip()

        return t_cleaned, r_cleaned

    def _split_stages(self, t_cleaned: str, r_cleaned: str) -> Tuple[str, str, str]:

        # Check for explicit Stage markers
        stage3_match = _STAGE3_RE.search(r_cleaned)
        stage2_match = _STAGE2_RE.search(r_cleaned)

        if stage3_match:
            split_idx = stage3_match.end()
            speech = r_cleaned[split_idx:].strip()
            raw_tactical = r_cleaned[:stage3_match.start()].strip()
            if stage2_match and stage2_match.start() < stage3_match.start():
                raw_tactical = r_cleaned[stage2_match.end():stage3_match.start()].strip()
            # Clean persona prefix if duplicated
            speech = _CECILIA_PREFIX_RE.sub("", speech).strip()
            return t_cleaned, raw_tactical, self.strip_control_tags(speech)

        # Fallback: check if entire raw response is wrapped in thought/deconstruction headers
        lines = r_cleaned.splitlines()
        speech_lines = []
        is_speech = False

        for line in lines:
            s = line.strip()
            if self._is_speech_header(s):
                is_speech = True
                continue
            if is_speech:
                speech_lines.append(line)

        if speech_lines:
            speech = "\n".join(speech_lines).strip()
            speech = _CECILIA_PREFIX_RE.sub("", speech).strip()
            return t_cleaned, "", self.strip_control_tags(speech)

        clean_resp = _CECILIA_PREFIX_RE.sub("", r_cleaned).strip()
        return t_cleaned, "", self.strip_control_tags(clean_resp)

    def _is_speech_header(self, line: str) -> bool:
        s = (line or "").strip()
        if _SPEECH_HDR_CECILIA_RE.match(s):
            return True
        if _SPEECH_HDR_BRACKET_RE.match(s):
            return True
        if _SPEECH_HDR_BOLD_RE.match(s):
            return True
        return False

    def sanitize_speech(self, raw_text: str) -> str:
        """Sanitizes final text ensuring no leaked thinking tags or internal headers remain."""
        _, _, speech = self.isolate_stages("", raw_text or "")
        return speech
