"""Pre-KV and Pre-Archive Fluff Trimmer for SerenityPC / Environment M.

Routes prose through a local 420M fluff-trim.lora.gguf HTTP endpoint when
loaded, falling back cleanly to regex-based StyleTransplanter filler stripping.
All fenced code blocks, inline code, numbers, paths, and constraint keywords
are guarded against erosion.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, List, Optional, Set, Tuple


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def _is_safe_local_endpoint(url: str) -> bool:
    """Allows only http(s) loopback endpoints (127.0.0.1, localhost, ::1)."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except Exception:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


_THOUGHT_BLOCK_RE = re.compile(
    r"(?:<think>.*?</think>|<\|content_thinking\|>.*?<\|/content_thinking\|>|"
    r"<thought>.*?</thought>|<\|channel>thought.*?<channel\|>)",
    re.DOTALL | re.IGNORECASE,
)
_THOUGHT_TAG_RE = re.compile(
    r"</?(?:think|thought|\|content_thinking\|)>|<\|channel>thought|<channel\|>",
    re.IGNORECASE,
)
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|`[^`\n]+`")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:[.,]\d+)?%?(?![A-Za-z0-9_])")
_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[/\\][^\s\"'`<>|]+|(?:\.{0,2}/)?(?:[\w.-]+/)+[\w.-]+|[\w.-]+\.(?:py|json|jsonz|encz|gguf|db|txt|md|safetensors|jinja|yaml|yml))"
)
_CONSTRAINT_RE = re.compile(
    r"\b(?:MUST|NEVER|ONLY|ALWAYS|REQUIRED|DO NOT|DON'T|FORBIDDEN|EXCEPT|UNLESS|SHALL|NONE|ZERO|FALSE|TRUE)\b"
)

_FILLER_LINE_PATTERNS = [
    re.compile(r"^\s*(?:certainly|sure|sure thing|of course|absolutely|definitely|great question|good question|happy to help|no problem)[!.,:\s]*$", re.IGNORECASE),
    re.compile(r"^\s*(?:let me know if (?:you need|there's|you have) anything else|hope this helps|feel free to ask|i hope that helps|don't hesitate to reach out)[^.\n]*[.!]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:i(?:'d| would) be happy to help(?: you)?(?: with that)?|i understand your request|as an ai(?: language model)?[^.\n]*)[.!]*\s*$", re.IGNORECASE),
]

_FILLER_PREFIX_PATTERNS = [
    re.compile(r"^(?:certainly|sure|sure thing|of course|absolutely|definitely|great question|good question|happy to help)[!.,:\-–—\s]+", re.IGNORECASE),
    re.compile(r"^(?:i(?:'d| would) be happy to (?:help(?: you)?(?: with that)?|assist(?: you)?(?: with that)?|explain|break that down))[.,:\s]+", re.IGNORECASE),
    re.compile(r"^(?:here(?:'s| is) (?:a |the )?(?:concise |quick |brief |detailed )?(?:summary|overview|breakdown|explanation|answer)(?: of (?:that|this|what you asked))?[:.,\s]+)", re.IGNORECASE),
    re.compile(r"^(?:in (?:summary|conclusion)|to summarize|all in all|that being said)[,:\s]+", re.IGNORECASE),
    re.compile(r"^(?:thanks for asking|thank you for (?:asking|sharing|your question))[!.,\s]+", re.IGNORECASE),
]

_FILLER_SUFFIX_PATTERNS = [
    re.compile(r"\s*(?:please )?let me know if (?:you need|you have|there is) anything else[^.!?\n]*[.!?]*\s*$", re.IGNORECASE),
    re.compile(r"\s*(?:i )?hope (?:this|that) helps(?: clear things up)?[!.\s]*$", re.IGNORECASE),
    re.compile(r"\s*feel free to (?:ask|reach out)[^.!?\n]*[.!?]*\s*$", re.IGNORECASE),
]


def strip_thought_tags(text: str) -> str:
    """Removes leaked thinking blocks and orphan thought tags."""
    if not text:
        return ""
    cleaned = _THOUGHT_BLOCK_RE.sub("", text)
    # Strip any remaining pre-opened reasoning segments ending in </think>, </thought>, or <channel|>
    cleaned = re.sub(r"(?is)^.*(?:</(?:think|thought)>|<channel\|>)", "", cleaned)
    cleaned = _THOUGHT_TAG_RE.sub("", cleaned)
    # Collapse blank-line gaps left behind by removed thought blocks.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_critical_tokens(text: str, extra_points: Optional[List[str]] = None) -> Set[str]:
    """Extracts facts, numbers, paths, inline/fenced code tokens, and constraint keywords."""
    if not text:
        return set()
    tokens: Set[str] = set()
    for m in _CODE_BLOCK_RE.finditer(text):
        snippet = m.group(0).strip("`").strip()
        if snippet:
            for sub in re.findall(r"[A-Za-z_][A-Za-z0-9_./:-]{1,}|-?\d+(?:\.\d+)?", snippet):
                tokens.add(sub.lower())
    for m in _NUMBER_RE.finditer(text):
        tokens.add(m.group(0).lower())
    for m in _PATH_RE.finditer(text):
        tokens.add(m.group(0).replace("\\", "/").rstrip(".,:;)`'\"").lower())
    for m in _CONSTRAINT_RE.finditer(text):
        tokens.add(m.group(0).upper())
    if extra_points:
        low_src = text.lower()
        for pt in extra_points:
            for tok in re.findall(r"[A-Za-z0-9_./:-]{3,}", str(pt)):
                if tok.lower() in low_src:
                    tokens.add(tok.lower())
    return tokens


def compute_retention_ratio(source: str, candidate: str, extra_points: Optional[List[str]] = None) -> float:
    """Returns fraction [0.0, 1.0] of critical source tokens retained in candidate."""
    req = extract_critical_tokens(source, extra_points=extra_points)
    if not req:
        return 1.0 if candidate.strip() else 0.0
    cand_lower = candidate.lower().replace("\\", "/")
    cand_upper = candidate.upper()
    hits = 0
    for tok in req:
        if tok.isupper():
            if tok in cand_upper:
                hits += 1
        elif tok in cand_lower:
            hits += 1
    return hits / float(len(req))


class StyleTransplanter:
    """Deterministic fallback fluff stripper preserving code, numbers, and paths."""

    @staticmethod
    def clean_filler_phrases(text: str, improvement_points: Optional[List[str]] = None) -> str:
        if not text or not isinstance(text, str):
            return "" if text is None else str(text)

        cleaned = strip_thought_tags(text)
        if not cleaned:
            return ""

        preserved: List[str] = []

        def _stash(match: re.Match) -> str:
            idx = len(preserved)
            preserved.append(match.group(0))
            return f"__SERENITY_CODE_TOKEN_{idx}__"

        masked = _CODE_BLOCK_RE.sub(_stash, cleaned)
        pinned_lower = [
            tok.lower()
            for pt in (improvement_points or [])
            for tok in re.findall(r"[A-Za-z0-9_./:-]{3,}", str(pt))
        ]

        kept_lines: List[str] = []
        for raw_line in masked.splitlines():
            line = raw_line
            line_low = line.lower()
            is_pinned = any(tok in line_low for tok in pinned_lower)
            if not is_pinned:
                if any(pat.match(line) for pat in _FILLER_LINE_PATTERNS):
                    continue
                indent_len = len(line) - len(line.lstrip(" \t"))
                indent = line[:indent_len]
                body = line[indent_len:]
                for pat in _FILLER_PREFIX_PATTERNS:
                    new_body = pat.sub("", body)
                    if new_body != body:
                        body = new_body.lstrip(" \t")
                for pat in _FILLER_SUFFIX_PATTERNS:
                    body = pat.sub("", body).rstrip()
                line = (indent + body) if body.strip() else ""
            if line.strip():
                kept_lines.append(line.rstrip())
            elif kept_lines and kept_lines[-1] != "":
                kept_lines.append("")

        while kept_lines and kept_lines[-1] == "":
            kept_lines.pop()

        out = "\n".join(kept_lines)
        if not pinned_lower:
            for pat in _FILLER_SUFFIX_PATTERNS:
                out = pat.sub("", out).rstrip()

        for idx, block in enumerate(preserved):
            out = out.replace(f"__SERENITY_CODE_TOKEN_{idx}__", block)

        if not out.strip():
            return cleaned
        return out


class FluffTrimmer:
    """Runtime gateway routing pre-KV / pre-archive text through 420M LoRA when active."""

    def __init__(self, endpoint: Optional[str] = None, timeout: float = 2.0):
        self.endpoint = (endpoint or "").strip()
        self.timeout = max(0.3, float(timeout))

    def _resolve_endpoint(self, endpoint: Optional[str] = None) -> str:
        url = (endpoint if endpoint is not None else self.endpoint) or os.environ.get("SERENITY_FLUFF_TRIM_URL", "")
        return str(url).strip().rstrip("/")

    def trim_fluff(
        self,
        text: str,
        endpoint: Optional[str] = None,
        min_retention: float = 0.85,
        timeout: Optional[float] = None,
        improvement_points: Optional[List[str]] = None,
    ) -> str:
        """Trims conversational fluff via 420M+LoRA endpoint, falling back to StyleTransplanter."""
        if not text or not isinstance(text, str):
            return "" if text is None else str(text)

        fallback = StyleTransplanter.clean_filler_phrases(text, improvement_points=improvement_points)
        base_url = self._resolve_endpoint(endpoint)
        if not base_url or not _is_safe_local_endpoint(base_url) or len(text.strip()) < 48:
            return fallback

        chat_url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/v1/chat/completions"
        if base_url.endswith("/v1"):
            chat_url = f"{base_url}/chat/completions"
        if not _is_safe_local_endpoint(chat_url):
            return fallback

        req_timeout = float(timeout) if timeout is not None else self.timeout
        max_tokens = min(512, max(64, int(len(text) / 3) + 32))
        extra_rule = ""
        if improvement_points:
            joined_pts = "; ".join(str(p).strip() for p in improvement_points if str(p).strip())
            if joined_pts:
                extra_rule = f" Also enforce these oversight retention points: {joined_pts}."
        payload: dict[str, Any] = {
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Trim conversational pleasantries and filler cleanly. "
                        "Preserve EVERY number, code block, identifier, file path, and constraint verbatim."
                        f"{extra_rule}"
                    ),
                },
                {"role": "user", "content": text},
            ],
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "stream": False,
        }
        try:
            body = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                chat_url,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _NO_REDIRECT_OPENER.open(req, timeout=req_timeout) as resp:
                if getattr(resp, "status", 200) != 200:
                    return fallback
                data = json.loads(resp.read(262144).decode("utf-8", errors="replace"))
            if not isinstance(data, dict):
                return fallback
            choices = data.get("choices") or []
            if not isinstance(choices, list) or not choices:
                return fallback
            first_choice = choices[0] if isinstance(choices[0], dict) else {}
            message = first_choice.get("message") or {}
            if not isinstance(message, dict):
                return fallback
            raw_out = message.get("content") or ""
            if not isinstance(raw_out, str):
                raw_out = str(raw_out)
            candidate = strip_thought_tags(raw_out)
            if not candidate or len(candidate) > len(text):
                return fallback
            if compute_retention_ratio(text, candidate, extra_points=improvement_points) < min_retention:
                return fallback
            return candidate
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            return fallback


_DEFAULT_TRIMMER = FluffTrimmer()


def trim_fluff(
    text: str,
    endpoint: Optional[str] = None,
    min_retention: float = 0.85,
    timeout: Optional[float] = None,
    improvement_points: Optional[List[str]] = None,
) -> str:
    """Module-level helper for pre-KV / pre-archive fluff trimming."""
    return _DEFAULT_TRIMMER.trim_fluff(
        text,
        endpoint=endpoint,
        min_retention=min_retention,
        timeout=timeout,
        improvement_points=improvement_points,
    )
