"""Thread-safe Subagent-to-Subagent collaboration bus with optional NVMe trace."""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional


class SubagentMessageBus:
    """Allows subagents (Lvls 1-7) to post, broadcast, and read peer messages during a run."""

    def __init__(self, trace_path: Optional[str] = None):
        self._lock = threading.Lock()
        self._messages: List[Dict[str, Any]] = []
        self._seq: int = 0
        self._trace_path = trace_path

    def reset(self) -> None:
        with self._lock:
            self._messages.clear()
            self._seq = 0

    def post(self, from_lvl: int, to_target: str, topic: str, body: str) -> Dict[str, Any]:
        with self._lock:
            self._seq += 1
            msg = {
                "seq": self._seq,
                "ts": time.time(),
                "from_lvl": int(from_lvl),
                "to": str(to_target or "all").strip().lower(),
                "topic": str(topic or "note")[:80],
                "body": str(body or "")[:2000],
            }
            self._messages.append(msg)
            if self._trace_path:
                try:
                    os.makedirs(os.path.dirname(self._trace_path), exist_ok=True)
                    with open(self._trace_path, "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(msg, ensure_ascii=False) + "\n")
                except Exception:
                    pass
            return msg

    def read_for(self, level: int, since_seq: int = 0, limit: int = 12) -> List[Dict[str, Any]]:
        lvl_str = str(int(level))
        lvl_tag = f"lvl{lvl_str}"
        with self._lock:
            matched = [
                m for m in self._messages
                if m["seq"] > since_seq
                and m["from_lvl"] != int(level)
                and m["to"] in ("all", "*", lvl_str, lvl_tag)
            ]
            return matched[-limit:]

    def format_inbox(self, level: int, since_seq: int = 0) -> str:
        msgs = self.read_for(level, since_seq=since_seq)
        if not msgs:
            return ""
        lines = ["[SUBAGENT COLLABORATION INBOX]"]
        for m in msgs:
            lines.append(f"- (#{m['seq']} from Lvl {m['from_lvl']} -> {m['to']} | {m['topic']}): {m['body']}")
        return "\n".join(lines)