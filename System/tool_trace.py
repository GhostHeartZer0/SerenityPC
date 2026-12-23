"""Compact tool-call trace persistence + context replay receipts (Rule #2).

Combats misrepresentation: every assistant turn that executed real tools
persists a tiny receipt list (``tool_trace``) into ``.history.jsonz`` /
``.history.encz``. When context is rebuilt for inference, those receipts are
replayed as a plain-text block so the model (and the user) can see proof of
real execution instead of treating history as synthetic.

Design constraints:
- Entries stay tiny: arg values truncated to <= 120 chars, digests <= 240 chars.
- Full raw tool outputs are NEVER stored in the main history (ephemeral only).
- Legacy history entries without ``tool_trace`` load cleanly (default ``[]``).
- Receipt blocks are plain text; they must not collide with thought-isolation
  tag patterns (no angle-bracket tags, no control sequences).
"""

from __future__ import annotations

import datetime as _dt
import os
import platform
from typing import Any, Dict, List, Optional

RECEIPT_HEADER = "[Executed tool calls this turn]"
MAX_ARG_VALUE_CHARS = 120
MAX_DIGEST_CHARS = 240


def _truncate(value: Any, limit: int) -> str:
    """Clamp a value to `limit` chars, marking elision with '...'."""
    text = value if isinstance(value, str) else str(value)
    if len(text) > limit:
        return text[: max(0, limit - 3)] + "..."
    return text


def truncate_args(args: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a copy of `args` with every value clamped to MAX_ARG_VALUE_CHARS."""
    out: Dict[str, Any] = {}
    for key, value in (args or {}).items():
        out[_truncate(key, 60)] = _truncate(value, MAX_ARG_VALUE_CHARS)
    return out


def make_digest(observation: Any, ok: bool) -> str:
    """Build a <=240-char summary of a raw tool observation.

    Never carries the full payload — just status, a whitespace-collapsed head
    preview, and the total character count when truncation applies.
    """
    text = observation if isinstance(observation, str) else str(observation or "")
    text = " ".join(text.split())
    status = "OK" if ok else "FAIL"
    if not text:
        return f"{status} (empty output)"
    if len(text) <= 160:
        digest = f"{status} | {text}"
    else:
        digest = f"{status} | {text[:157]}... | {len(text):,} chars"
    return _truncate(digest, MAX_DIGEST_CHARS)


def make_entry(
    name: str,
    args: Optional[Dict[str, Any]],
    ok: bool,
    exit_code: Optional[int],
    ms: int,
    digest: str,
) -> Dict[str, Any]:
    """Build one compact, persistence-safe tool_trace entry."""
    try:
        exit_val: Optional[int] = int(exit_code) if exit_code is not None else None
    except (TypeError, ValueError):
        exit_val = None
    try:
        ms_val = int(ms)
    except (TypeError, ValueError):
        ms_val = 0
    return {
        "name": str(name),
        "args": truncate_args(args),
        "ok": bool(ok),
        "exit_code": exit_val,
        "ms": ms_val,
        "ts": _dt.datetime.now().isoformat(timespec="seconds"),
        "digest": _truncate(str(digest or ""), MAX_DIGEST_CHARS),
    }


def format_short_args(args: Optional[Dict[str, Any]]) -> str:
    """Compact 'k=v, k=v' rendering with clamped values (replay/UI safe)."""
    parts: List[str] = []
    for key, value in (args or {}).items():
        parts.append(f"{key}={_truncate(value, MAX_ARG_VALUE_CHARS)!r}")
    return ", ".join(parts)


def format_receipt_block(trace: Optional[List[Dict[str, Any]]]) -> str:
    """Render the replay block injected before an assistant message.

    Format (one line per call)::

        [Executed tool calls this turn]
        - read_file(path='System/tool_registry.py', start=1) -> OK (42 ms) | 200 lines | 7,842 B
    """
    lines: List[str] = [RECEIPT_HEADER]
    for entry in trace or []:
        if not isinstance(entry, dict):
            continue
        status = "OK" if entry.get("ok") else "FAIL"
        ms = entry.get("ms", 0)
        digest = entry.get("digest", "")
        args_str = format_short_args(entry.get("args") or {})
        lines.append(
            f"- {entry.get('name', 'tool')}({args_str}) -> {status} ({ms} ms) | {digest}"
        )
    return "\n".join(lines)


def inject_receipts(msg_list: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Return a copy of `msg_list` with receipt blocks prepended to assistant
    messages that carry a non-empty ``tool_trace``.

    - Reasoning/thinking content is never touched (it lives in a separate key
      and is stripped downstream; receipts contain no thinking material).
    - Original dicts are not mutated; modified messages are shallow copies.
    - Messages without ``tool_trace`` pass through unchanged (legacy safe).
    """
    out: List[Dict[str, Any]] = []
    for msg in msg_list or []:
        if not isinstance(msg, dict):
            out.append(msg)
            continue
        trace = msg.get("tool_trace") or []
        content = msg.get("content")
        if (
            msg.get("role") == "assistant"
            and isinstance(trace, list)
            and trace
            and isinstance(content, str)
            and content.strip()
        ):
            receipt = format_receipt_block(trace)
            msg = dict(msg)
            msg["content"] = f"{receipt}\n\n{content}"
        out.append(msg)
    return out


def runtime_grounding_line(cwd: Optional[str] = None) -> str:
    """One concise, plain factual line asserting live local execution."""
    cwd = cwd or os.getcwd()
    os_name = platform.system() or "unknown OS"
    return (
        f"Runtime: Live local desktop process on {os_name}. Workspace root: {cwd}. "
        "Tools execute directly against real local files and processes\u2014prior "
        "[Executed tool calls this turn] lines are real execution receipts, not simulated history."
    )


def system_grounding_lines(tools_enabled: bool, cwd: Optional[str] = None) -> List[str]:
    """Grounding lines for the system prompt builder; empty when tools are off."""
    if not tools_enabled:
        return []
    return [runtime_grounding_line(cwd)]