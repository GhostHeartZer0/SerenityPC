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
import json as _json
import os
import platform
import re as _re
import threading as _threading
import uuid as _uuid
from typing import Any, Callable, Dict, List, Optional

_LIVE_TRACE_LOCK = _threading.Lock()
_INLINE_TAG_STRIP_RE = _re.compile(
    r"(?is)<(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?|tools|functions)[\s\S]*?"
    r"(?:</(?:[a-zA-Z_][\w.-]*:)?(?:tool_call|function_calls?|tools|functions)>|$)"
    r"|\[TOOL_CALLS\][\s\S]*?(?=\n\n|$)"
    r"|<\|tool_call>[\s\S]*?(?:<tool_call\|>|$)"
    r"|<ctrl42>call:[\s\S]*?(?:</ctrl42>|<ctrl42>|$)"
    r"|(?m:^)\s*call:[a-zA-Z_][\w_]*\s*\{[\s\S]*?(?:<tool_call\|>|\}|$)"
    r"|<function=[\w_]+>[\s\S]*?(?:</function>|$)"
    r"|<think>[\s\S]*?(?:</think>|$)|</think>|<\|channel>thought[\s\S]*?(?:<channel\|>|$)|<channel\|>"
)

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


def build_live_trace_hop(
    depth: int,
    inline_text: str,
    step_thought: str,
    executed_records: List[Dict[str, Any]],
    *,
    cap_fn: Optional[Callable[[str], str]] = None,
    save_reasoning: bool = True,
) -> Dict[str, Any]:
    """Capture one full tool-loop hop (inline assistant prose, thought, exact calls,
    and guarded tool results — including failed/blocked calls for recovery training)."""
    clean_inline = _INLINE_TAG_STRIP_RE.sub("", str(inline_text or "")).strip()
    clean_thought = str(step_thought or "").strip() if save_reasoning else ""
    calls: List[Dict[str, Any]] = []
    results: List[Dict[str, Any]] = []
    for idx, rec in enumerate(executed_records or []):
        cid = str(rec.get("call_id") or f"hop{depth}_tc{idx}")
        cname = str(rec.get("call_name") or "tool")
        raw_args = rec.get("args")
        args_dict = dict(raw_args) if isinstance(raw_args, dict) else {"raw": str(raw_args)}
        obs = str(rec.get("observation") or "")
        if callable(cap_fn):
            try:
                obs = str(cap_fn(obs))
            except Exception:
                obs_lines = obs.splitlines()
                if len(obs_lines) > 2000:
                    obs = "\n".join(obs_lines[:1200] + [f"... [truncated {len(obs_lines) - 2000} lines] ..."] + obs_lines[-800:])
        else:
            obs_lines = obs.splitlines()
            if len(obs_lines) > 2000:
                obs = "\n".join(obs_lines[:1200] + [f"... [truncated {len(obs_lines) - 2000} lines] ..."] + obs_lines[-800:])
        calls.append({
            "id": cid,
            "type": "function",
            "function": {"name": cname, "arguments": args_dict},
        })
        results.append({
            "tool_call_id": cid,
            "name": cname,
            "ok": bool(rec.get("ok", False)),
            "cached": bool(rec.get("cached", False)),
            "content": obs,
        })
    return {
        "depth": int(depth),
        "inline_text": clean_inline,
        "thought": clean_thought,
        "tool_calls": calls,
        "tool_results": results,
    }


def build_live_trace_record(
    user_input: str,
    final_response: str,
    hops: Optional[List[Dict[str, Any]]] = None,
    *,
    system_prompt: str = "",
    level: int = 3,
    model_name: str = "",
    final_thought: str = "",
    save_reasoning: bool = True,
    domain: str = "live_runtime",
) -> Dict[str, Any]:
    """Build a training-ready OpenAI/Gemma-4 multi-hop JSONL trace preserving
    per-hop inline assistant prose, tool calls (dict args), guarded tool results
    (including failures), and the final grounded response."""
    messages: List[Dict[str, Any]] = []
    if system_prompt and str(system_prompt).strip():
        messages.append({"role": "system", "content": str(system_prompt).strip()})
    messages.append({"role": "user", "content": str(user_input or "").strip()})

    total_tools = 0
    seen_failure = False
    recovered_after_failure = False
    inline_count = 0

    for hop in hops or []:
        tcalls = hop.get("tool_calls") or []
        tresults = hop.get("tool_results") or []
        if not tcalls:
            continue
        inline_txt = str(hop.get("inline_text") or "").strip()
        if inline_txt:
            inline_count += 1
        asst_msg: Dict[str, Any] = {
            "role": "assistant",
            "content": inline_txt,
            "tool_calls": tcalls,
        }
        ht = str(hop.get("thought") or "").strip()
        if save_reasoning and ht:
            asst_msg["reasoning_content"] = ht
        messages.append(asst_msg)
        for tr in tresults:
            total_tools += 1
            ok_flag = bool(tr.get("ok", False))
            if not ok_flag:
                seen_failure = True
            elif seen_failure:
                recovered_after_failure = True
            messages.append({
                "role": "tool",
                "tool_call_id": str(tr.get("tool_call_id") or ""),
                "name": str(tr.get("name") or "tool"),
                "content": str(tr.get("content") or ""),
            })

    final_msg: Dict[str, Any] = {
        "role": "assistant",
        "content": str(final_response or "").strip(),
    }
    ft = str(final_thought or "").strip()
    if save_reasoning and ft:
        final_msg["reasoning_content"] = ft
    messages.append(final_msg)

    ts = _dt.datetime.now().isoformat(timespec="seconds")
    return {
        "id": f"live_{_dt.datetime.now().strftime('%Y%m%d_%H%M%S')}_{_uuid.uuid4().hex[:8]}",
        "domain": str(domain or "live_runtime"),
        "level": int(level),
        "model": str(model_name or ""),
        "ts": ts,
        "quality_score": 4,
        "hop_count": len([h for h in (hops or []) if h.get("tool_calls")]),
        "tool_count": total_tools,
        "inline_turn_count": inline_count,
        "has_failure": seen_failure,
        "has_failure_recovery": bool(seen_failure and (recovered_after_failure or bool(final_msg["content"]))),
        "messages": messages,
    }


def append_live_trace_jsonl(record: Dict[str, Any], root_dir: Any) -> Optional[str]:
    """Thread-safely append one live trace JSONL record under
    `<root_dir>/Training Station/staging_datasets/live_traces/YYYY-MM-DD.jsonl`."""
    if not isinstance(root_dir, (str, os.PathLike)):
        return None
    root_str = os.fspath(root_dir)
    if not root_str or not os.path.isdir(root_str):
        return None
    out_dir = os.path.join(root_str, "Training Station", "staging_datasets", "live_traces")
    day_file = os.path.join(out_dir, f"{_dt.datetime.now().strftime('%Y-%m-%d')}.jsonl")
    line = _json.dumps(record, ensure_ascii=False, default=str) + "\n"
    with _LIVE_TRACE_LOCK:
        os.makedirs(out_dir, exist_ok=True)
        with open(day_file, "a", encoding="utf-8") as fh:
            fh.write(line)
    return day_file