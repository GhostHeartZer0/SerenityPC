"""NVMe disk spool for large Tkinter log windows (zero truncation)."""
from __future__ import annotations

import json
import os
import threading
import time
from typing import List, Tuple


class NvmeLogSpool:
    """Spills oldest UI log chunks to NVMe JSONL and reloads pages on demand."""

    def __init__(self, base_dir: str, session_id: str | None = None):
        sid = session_id or time.strftime("%Y%m%d_%H%M%S")
        self.spool_dir = os.path.join(base_dir, "System", "Logs", "spool", sid)
        os.makedirs(self.spool_dir, exist_ok=True)
        self._lock = threading.Lock()
        self._pages: dict[str, int] = {}

    def _path(self, channel: str) -> str:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in channel)
        return os.path.join(self.spool_dir, f"{safe}.jsonl")

    def spill(self, channel: str, text: str, tag: str = "stdout") -> int:
        if not text:
            return self._pages.get(channel, 0)
        rec = json.dumps({"ts": time.time(), "tag": tag, "text": text}, ensure_ascii=False)
        with self._lock:
            with open(self._path(channel), "a", encoding="utf-8") as fh:
                fh.write(rec + "\n")
            self._pages[channel] = self._pages.get(channel, 0) + 1
            return self._pages[channel]

    def load_latest(self, channel: str, max_records: int = 1) -> Tuple[List[Tuple[str, str]], int]:
        """Pops up to max_records from the tail of the spool file (most-recent spilled first)."""
        path = self._path(channel)
        with self._lock:
            if not os.path.exists(path):
                return [], 0
            with open(path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()
            if not lines:
                return [], 0
            take = min(max_records, len(lines))
            kept, popped = lines[:-take], lines[-take:]
            with open(path, "w", encoding="utf-8") as fh:
                fh.writelines(kept)
            self._pages[channel] = len(kept)
            out: List[Tuple[str, str]] = []
            for ln in popped:
                try:
                    obj = json.loads(ln)
                    out.append((str(obj.get("text", "")), str(obj.get("tag", "stdout"))))
                except Exception:
                    continue
            return out, len(kept)

    def spilled_count(self, channel: str) -> int:
        with self._lock:
            return self._pages.get(channel, 0)