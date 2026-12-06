"""Fail-closed pre-trim backups and hierarchical history trimming oversight.

Provides:
- BackupGuard: Atomic, verified pre-modification backups for .history.jsonz,
  .history.encz (ciphertext-preserving), semantic_vault.db, and KV payloads.
  Creates missing backup directories or aborts without mutating source data.
- RollingConfidenceState: Tracks a rolling window of trim approvals/rejections
  and retained terms to compute Cecilia's confidence affect 'C' in [0.0, 1.0].
- OversightController: 4-way Serenity oversight (off | cecilia | both | user)
  and Lvl 7 Cecilia Hybrid Affect Slider (0.0=User -> 1.0=Cecilia) with
  non-blocking review queue and on-demand unified diff generation.
"""
from __future__ import annotations

import datetime
import difflib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from System.fluff_trimmer import (
        compute_retention_ratio,
        strip_thought_tags,
        trim_fluff as default_trim_fluff,
    )
except ImportError:
    from fluff_trimmer import (
        compute_retention_ratio,
        strip_thought_tags,
        trim_fluff as default_trim_fluff,
    )


ENCZ_MAGIC = b"SERENITY_ENCZ_V2"
ENCZ_MAGICS = (b"SERENITY_ENCZ_V2", b"SERENITY_ENCZ_V1")
VALID_SERENITY_MODES = ("off", "cecilia", "both", "user")


def is_condensed_sidecar(path: str) -> bool:
    """Returns True if path points to a condensed sidecar archive."""
    low = os.path.basename(str(path or "")).lower()
    return low.endswith(".condensed.jsonz") or low.endswith(".condensed.encz")


def get_condensed_sidecar_path(path: str) -> str:
    """Maps a .history.jsonz/.encz archive path to its .condensed sidecar path."""
    if not path:
        return ""
    if is_condensed_sidecar(path):
        return path
    low = path.lower()
    if low.endswith(".history.jsonz"):
        return path[:-14] + ".condensed.jsonz"
    if low.endswith(".history.encz"):
        return path[:-13] + ".condensed.encz"
    if low.endswith(".jsonz"):
        return path[:-6] + ".condensed.jsonz"
    if low.endswith(".encz"):
        return path[:-5] + ".condensed.encz"
    return path + ".condensed.jsonz"


def get_original_history_path(path: str) -> str:
    """Maps a .condensed sidecar path back to its original .history path."""
    if not path:
        return ""
    low = path.lower()
    if low.endswith(".condensed.jsonz"):
        return path[:-16] + ".history.jsonz"
    if low.endswith(".condensed.encz"):
        return path[:-15] + ".history.encz"
    return path


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_unified_diff(source: str, candidate: str, label: str = "history") -> str:
    """Computes a compact unified diff on demand for the UI 'Diff?' toggle."""
    src_lines = (source or "").splitlines(keepends=True)
    cand_lines = (candidate or "").splitlines(keepends=True)
    diff = difflib.unified_diff(
        src_lines,
        cand_lines,
        fromfile=f"{label} (original)",
        tofile=f"{label} (trimmed)",
        n=2,
    )
    out = "".join(diff).strip()
    return out or "(No textual differences)"


class BackupGuard:
    """Fail-closed backup manager. Never mutates source data if backup fails."""

    def __init__(self, max_digest_cache: int = 128):
        self._lock = threading.RLock()
        self._seen_digests: List[str] = []
        self._max_digest_cache = max(8, int(max_digest_cache))

    @staticmethod
    def prune_old_backups(backup_dir: str, prefix: str, keep: int = 10) -> int:
        """Keeps only the newest `keep` .bak files matching `prefix` in `backup_dir`."""
        if not backup_dir or not os.path.isdir(backup_dir) or keep < 1:
            return 0
        try:
            matches = sorted(
                f for f in os.listdir(backup_dir)
                if f.startswith(prefix) and f.endswith(".bak")
            )
            removed = 0
            for old_name in matches[:-keep] if len(matches) > keep else ():
                try:
                    os.remove(os.path.join(backup_dir, old_name))
                    removed += 1
                except OSError:
                    pass
            return removed
        except OSError:
            return 0

    @staticmethod
    def _resolve_backup_dir(src_path: str, backup_root: Optional[str] = None) -> str:
        if backup_root:
            return os.path.abspath(backup_root)
        parent = os.path.dirname(os.path.abspath(src_path))
        return os.path.join(parent, "backups", "pre_trim")

    def backup_file(self, src_path: str, backup_root: Optional[str] = None) -> Tuple[bool, str]:
        """Atomically copies src_path into backup_dir with size + SHA-256 verification."""
        if not src_path or not os.path.isfile(src_path):
            return False, f"Source file does not exist: {src_path}"
        try:
            target_dir = self._resolve_backup_dir(src_path, backup_root=backup_root)
            os.makedirs(target_dir, exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            bname = os.path.basename(src_path)
            final_path = os.path.join(target_dir, f"{bname}.{ts}.bak")
            tmp_path = final_path + f".{os.getpid()}.tmp"

            src_size = os.path.getsize(src_path)
            src_hash = _sha256_file(src_path)

            with open(src_path, "rb") as src_fp, open(tmp_path, "wb") as dst_fp:
                shutil.copyfileobj(src_fp, dst_fp, length=65536)
                dst_fp.flush()
                os.fsync(dst_fp.fileno())

            os.replace(tmp_path, final_path)

            if os.path.getsize(final_path) != src_size:
                return False, "Backup size verification mismatch."
            if _sha256_file(final_path) != src_hash:
                return False, "Backup SHA-256 verification mismatch."
            if src_path.lower().endswith(".encz"):
                with open(final_path, "rb") as chk:
                    hdr = chk.read(16)
                    if not hdr.startswith(ENCZ_MAGICS):
                        return False, "Encrypted backup failed SERENITY_ENCZ_V2/V1 header check."
            return True, final_path
        except Exception as err:
            return False, f"File backup failed: {err}"

    def backup_sqlite(self, db_path: str, backup_root: Optional[str] = None) -> Tuple[bool, str]:
        """Creates an online SQLite backup and verifies integrity via PRAGMA quick_check."""
        if not db_path or not os.path.isfile(db_path):
            return False, f"SQLite DB does not exist: {db_path}"
        src_conn = None
        dst_conn = None
        try:
            target_dir = self._resolve_backup_dir(db_path, backup_root=backup_root)
            os.makedirs(target_dir, exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            bname = os.path.basename(db_path)
            final_path = os.path.join(target_dir, f"{bname}.{ts}.bak")
            tmp_path = final_path + f".{os.getpid()}.tmp"

            src_conn = sqlite3.connect(db_path, timeout=10.0)
            dst_conn = sqlite3.connect(tmp_path, timeout=10.0)
            src_conn.backup(dst_conn)
            chk_row = dst_conn.execute("PRAGMA quick_check").fetchone()
            dst_conn.close()
            dst_conn = None
            src_conn.close()
            src_conn = None

            if not chk_row or str(chk_row[0]).lower() != "ok":
                return False, f"SQLite backup integrity check failed: {chk_row}"
            os.replace(tmp_path, final_path)
            self.prune_old_backups(target_dir, prefix=f"{bname}.", keep=5)
            return True, final_path
        except Exception as err:
            return False, f"SQLite backup failed: {err}"
        finally:
            for c in (dst_conn, src_conn):
                if c is not None:
                    try:
                        c.close()
                    except Exception:
                        pass

    def backup_context_payload(
        self,
        payload: Any,
        history_dir: str,
        vault_manager: Any = None,
        label: str = "kv_ctx",
    ) -> Tuple[bool, str]:
        """Snapshots an in-memory KV/context payload before trimming; encrypts if Vault is enabled."""
        if not history_dir:
            return False, "No history directory configured for context backup."
        try:
            raw_bytes = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            digest = _sha256_bytes(raw_bytes)
            with self._lock:
                if digest in self._seen_digests:
                    return True, f"dedup:{digest[:12]}"

            target_dir = os.path.join(os.path.abspath(history_dir), "backups", "pre_trim")
            os.makedirs(target_dir, exist_ok=True)

            compressed = zlib.compress(raw_bytes)
            use_enc = bool(
                vault_manager is not None
                and hasattr(vault_manager, "is_lock_enabled")
                and vault_manager.is_lock_enabled()
            )
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            safe_label = re.sub(r"[^A-Za-z0-9_.-]+", "_", label or "kv_ctx")
            ext = ".history.encz" if use_enc else ".history.jsonz"
            final_path = os.path.join(target_dir, f"{safe_label}_{ts}_{digest[:8]}{ext}")
            tmp_path = final_path + f".{os.getpid()}.tmp"

            if use_enc:
                if vault_manager.is_locked():
                    return False, "Vault is locked; cannot write encrypted context backup."
                out_bytes = vault_manager.encrypt_data(compressed)
            else:
                out_bytes = compressed

            with open(tmp_path, "wb") as fp:
                fp.write(out_bytes)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp_path, final_path)

            if os.path.getsize(final_path) <= 0:
                return False, "Context backup wrote 0 bytes."
            with self._lock:
                self._seen_digests.append(digest)
                if len(self._seen_digests) > self._max_digest_cache:
                    self._seen_digests.pop(0)
            return True, final_path
        except Exception as err:
            return False, f"Context backup failed: {err}"


@dataclass
class OversightVerdict:
    approved: bool
    reviewer: str
    reason: str = ""
    improvement_points: List[str] = field(default_factory=list)
    queued: bool = False
    proposal_id: str = ""
    confidence_c: float = 0.0


@dataclass
class TrimProposal:
    proposal_id: str
    source_text: str
    candidate_text: str
    target_level: int
    mode: str
    retention_ratio: float
    confidence_c: float
    affect_slider: float
    context_label: str = "history"
    reviewer_notes: str = ""
    improvement_points: List[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    source_path: str = ""
    sidecar_path: str = ""
    backup_path: str = ""
    on_commit: Optional[Callable[[str], None]] = None

    def get_diff(self) -> str:
        return compute_unified_diff(self.source_text, self.candidate_text, label=self.context_label)

    def token_savings_pct(self) -> float:
        src_len = max(1, len(self.source_text))
        saved = max(0, src_len - len(self.candidate_text))
        return round((saved / float(src_len)) * 100.0, 1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "source_text": self.source_text,
            "candidate_text": self.candidate_text,
            "target_level": int(self.target_level),
            "mode": self.mode,
            "retention_ratio": float(self.retention_ratio),
            "confidence_c": float(self.confidence_c),
            "affect_slider": float(self.affect_slider),
            "context_label": self.context_label,
            "reviewer_notes": self.reviewer_notes,
            "improvement_points": list(self.improvement_points),
            "created_at": float(self.created_at),
            "source_path": self.source_path,
            "sidecar_path": self.sidecar_path,
            "backup_path": self.backup_path,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TrimProposal":
        return cls(
            proposal_id=str(data.get("proposal_id", "")),
            source_text=str(data.get("source_text", "")),
            candidate_text=str(data.get("candidate_text", "")),
            target_level=int(data.get("target_level", 3)),
            mode=str(data.get("mode", "user")),
            retention_ratio=float(data.get("retention_ratio", 1.0)),
            confidence_c=float(data.get("confidence_c", 0.0)),
            affect_slider=float(data.get("affect_slider", 0.0)),
            context_label=str(data.get("context_label", "history")),
            reviewer_notes=str(data.get("reviewer_notes", "")),
            improvement_points=list(data.get("improvement_points", []) or []),
            created_at=float(data.get("created_at", time.time())),
            source_path=str(data.get("source_path", "")),
            sidecar_path=str(data.get("sidecar_path", "")),
            backup_path=str(data.get("backup_path", "")),
        )


class RollingConfidenceState:
    """Maintains rolling retention context and Cecilia confidence affect 'C'."""

    def __init__(self, state_path: Optional[str] = None, window_size: int = 20):
        self.state_path = os.path.abspath(state_path) if state_path else None
        self.window_size = max(5, int(window_size))
        self.confidence_c: float = 0.0
        self.recent_decisions: List[Dict[str, Any]] = []
        self.pinned_terms: List[str] = []
        self._lock = threading.RLock()
        self._io_lock = threading.Lock()
        if self.state_path:
            self.load()

    def load(self) -> bool:
        if not self.state_path or not os.path.isfile(self.state_path):
            return False
        try:
            with open(self.state_path, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            with self._lock:
                self.confidence_c = max(0.0, min(1.0, float(data.get("confidence_c", 0.0))))
                self.recent_decisions = list(data.get("recent_decisions", []))[-self.window_size :]
                self.pinned_terms = list(data.get("pinned_terms", []))[-40:]
            return True
        except Exception:
            return False

    def save(self) -> bool:
        if not self.state_path:
            return False
        tmp = None
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            with self._lock:
                payload = {
                    "confidence_c": round(self.confidence_c, 4),
                    "recent_decisions": self.recent_decisions[-self.window_size :],
                    "pinned_terms": self.pinned_terms[-40:],
                    "updated_at": time.time(),
                }
            with self._io_lock:
                tmp = f"{self.state_path}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
                with open(tmp, "w", encoding="utf-8") as fp:
                    json.dump(payload, fp, indent=2)
                    fp.flush()
                    os.fsync(fp.fileno())
                os.replace(tmp, self.state_path)
            return True
        except Exception:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            return False

    def record_decision(
        self,
        approved: bool,
        retention_ratio: float,
        improvement_points: Optional[List[str]] = None,
    ) -> float:
        with self._lock:
            ret = max(0.0, min(1.0, float(retention_ratio)))
            if approved:
                self.confidence_c = min(1.0, self.confidence_c + (0.06 * max(0.25, ret)))
            else:
                self.confidence_c = max(0.0, self.confidence_c - 0.12)

            pts = [str(p).strip() for p in (improvement_points or []) if str(p).strip()]
            for pt in pts:
                for tok in re.findall(r"[A-Za-z0-9_./:-]{3,}", pt):
                    if tok not in self.pinned_terms:
                        self.pinned_terms.append(tok)
            self.pinned_terms = self.pinned_terms[-40:]

            self.recent_decisions.append(
                {
                    "approved": bool(approved),
                    "retention": round(ret, 4),
                    "improvement_points": pts[:6],
                    "ts": time.time(),
                }
            )
            self.recent_decisions = self.recent_decisions[-self.window_size :]
            c_val = self.confidence_c
        self.save()
        return c_val

    def get_pinned_terms(self) -> List[str]:
        with self._lock:
            return list(self.pinned_terms)


class OversightController:
    """Coordinates fail-closed backups, Cecilia/User gating, and non-blocking review queue."""

    def __init__(
        self,
        serenity_mode: str = "off",
        cecilia_slider: float = 0.0,
        nonblocking: bool = True,
        state_path: Optional[str] = None,
        queue_path: Optional[str] = None,
        persist_queue: bool = True,
        backup_guard: Optional[BackupGuard] = None,
        inference_fn: Optional[Callable[[Any, Dict[str, Any]], str]] = None,
        thought_log_cb: Optional[Callable[[str], None]] = None,
        affect_engine: Any = None,
        semantic_vault: Any = None,
        queue_changed_cb: Optional[Callable[[int], None]] = None,
        vault_manager: Any = None,
    ):
        self.backup_guard = backup_guard or BackupGuard()
        self.confidence_state = RollingConfidenceState(state_path=state_path)
        self.queue_path = os.path.abspath(queue_path) if queue_path else None
        self.persist_queue = bool(persist_queue)
        self.inference_fn = inference_fn
        self.thought_log_cb = thought_log_cb
        self.affect_engine = affect_engine
        self.semantic_vault = semantic_vault
        self.queue_changed_cb = queue_changed_cb
        self.vault_manager = None
        self._lock = threading.RLock()
        self._io_lock = threading.Lock()
        self._pending: Dict[str, TrimProposal] = {}
        self.serenity_mode = self._norm_mode(serenity_mode)
        self.cecilia_slider = max(0.0, min(1.0, float(cecilia_slider)))
        self.nonblocking = bool(nonblocking)
        self._attach_vault_manager(vault_manager)
        if self.persist_queue and self.queue_path:
            self.load_pending_queue()

    def _attach_vault_manager(self, vault_manager: Any) -> None:
        if vault_manager is None:
            return
        if self.vault_manager is not vault_manager:
            self.vault_manager = vault_manager
            if hasattr(vault_manager, "register_lock_callback"):
                try:
                    vault_manager.register_lock_callback(self.on_vault_locked)
                except Exception:
                    pass

    def on_vault_locked(self) -> None:
        """Clears pending trim proposals from RAM when Vault locks or user switches."""
        with self._lock:
            self._pending.clear()
        if self.queue_changed_cb:
            try:
                self.queue_changed_cb(0)
            except Exception:
                pass

    def _encrypted_queue_path(self) -> str:
        if not self.queue_path:
            return ""
        if self.queue_path.lower().endswith(".encz"):
            return self.queue_path
        if self.queue_path.lower().endswith(".json"):
            return self.queue_path[:-5] + ".encz"
        return self.queue_path + ".encz"

    @staticmethod
    def _norm_mode(mode: str) -> str:
        m = str(mode or "off").strip().lower()
        return m if m in VALID_SERENITY_MODES else "off"

    def save_pending_queue(self) -> bool:
        """Atomically persists pending TrimProposals to disk (encrypted .encz when Vault is enabled)."""
        if not self.persist_queue or not self.queue_path:
            return False
        vm = self.vault_manager
        use_enc = bool(vm is not None and hasattr(vm, "is_lock_enabled") and vm.is_lock_enabled())
        if use_enc and hasattr(vm, "is_locked") and vm.is_locked():
            return False
        tmp = None
        try:
            with self._lock:
                items = [p.to_dict() for p in self._pending.values()]
            raw_bytes = json.dumps({"pending": items, "updated_at": time.time()}, indent=2).encode("utf-8")
            target_path = self._encrypted_queue_path() if use_enc else self.queue_path
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            if use_enc:
                try:
                    out_bytes = vm.encrypt_data(zlib.compress(raw_bytes), context_id="trim_pending_queue")
                except TypeError:
                    out_bytes = vm.encrypt_data(zlib.compress(raw_bytes))
            else:
                out_bytes = raw_bytes
            with self._io_lock:
                tmp = f"{target_path}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
                with open(tmp, "wb") as fp:
                    fp.write(out_bytes)
                    fp.flush()
                    os.fsync(fp.fileno())
                os.replace(tmp, target_path)
                if use_enc and target_path != self.queue_path and os.path.isfile(self.queue_path):
                    try:
                        os.remove(self.queue_path)
                    except OSError:
                        pass
            return True
        except Exception:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            return False

    def load_pending_queue(self) -> int:
        """Loads persisted pending TrimProposals from disk into memory (refuses if Vault is locked)."""
        if not self.persist_queue or not self.queue_path:
            return 0
        vm = self.vault_manager
        use_enc = bool(vm is not None and hasattr(vm, "is_lock_enabled") and vm.is_lock_enabled())
        if use_enc and hasattr(vm, "is_locked") and vm.is_locked():
            return 0
        enc_path = self._encrypted_queue_path()
        try:
            if use_enc and enc_path and os.path.isfile(enc_path):
                with open(enc_path, "rb") as fp:
                    raw_enc = fp.read()
                try:
                    dec = vm.decrypt_data(raw_enc, context_id="trim_pending_queue")
                except TypeError:
                    dec = vm.decrypt_data(raw_enc)
                except Exception:
                    dec = vm.decrypt_data(raw_enc)
                try:
                    from System.vault_manager import safe_zlib_decompress
                except ImportError:
                    from vault_manager import safe_zlib_decompress
                data = json.loads(safe_zlib_decompress(dec).decode("utf-8"))
            elif os.path.isfile(self.queue_path):
                with open(self.queue_path, "r", encoding="utf-8") as fp:
                    data = json.load(fp)
            else:
                return 0
            loaded = 0
            with self._lock:
                for raw_item in data.get("pending", []) or []:
                    if not isinstance(raw_item, dict):
                        continue
                    prop = TrimProposal.from_dict(raw_item)
                    if prop.proposal_id and prop.proposal_id not in self._pending:
                        self._pending[prop.proposal_id] = prop
                        loaded += 1
            return loaded
        except Exception:
            return 0

    def configure(
        self,
        serenity_mode: Optional[str] = None,
        cecilia_slider: Optional[float] = None,
        nonblocking: Optional[bool] = None,
        state_path: Optional[str] = None,
        queue_path: Optional[str] = None,
        persist_queue: Optional[bool] = None,
        vault_manager: Any = None,
    ):
        with self._lock:
            if vault_manager is not None:
                self._attach_vault_manager(vault_manager)
            if serenity_mode is not None:
                self.serenity_mode = self._norm_mode(serenity_mode)
            if cecilia_slider is not None:
                self.cecilia_slider = max(0.0, min(1.0, float(cecilia_slider)))
            if nonblocking is not None:
                self.nonblocking = bool(nonblocking)
            if state_path and state_path != self.confidence_state.state_path:
                self.confidence_state = RollingConfidenceState(state_path=state_path)
            if persist_queue is not None:
                self.persist_queue = bool(persist_queue)
            if queue_path:
                abs_q = os.path.abspath(queue_path)
                if abs_q != self.queue_path:
                    self.queue_path = abs_q
                    self._pending.clear()
                    if self.persist_queue:
                        self.load_pending_queue()

    def _emit_thought(self, text: str):
        if self.thought_log_cb and text and text.strip():
            try:
                self.thought_log_cb(text.strip())
            except Exception:
                pass

    def _cecilia_evaluate(self, source_text: str, candidate_text: str, target_level: int) -> OversightVerdict:
        """Evaluates proposed trim using retention invariants + optional LLM critique."""
        retention = compute_retention_ratio(source_text, candidate_text)
        c_val = self.confidence_state.confidence_c
        points: List[str] = []

        if not candidate_text or not candidate_text.strip():
            return OversightVerdict(
                approved=False,
                reviewer="cecilia",
                reason="Candidate trim is empty.",
                improvement_points=["Preserve core factual content."],
                confidence_c=c_val,
            )

        if retention < 0.85:
            points.append(f"Critical token retention dropped to {retention:.0%}; preserve numbers, code, paths, and constraints.")
            return OversightVerdict(
                approved=False,
                reviewer="cecilia",
                reason="Critical token retention below 85% threshold.",
                improvement_points=points,
                confidence_c=c_val,
            )

        if self.inference_fn is not None:
            prompt = [
                {
                    "role": "system",
                    "content": (
                        "You are reviewing a proposed history/context trim for retention quality. "
                        "Reply ONLY with valid JSON: {\"approved\": true|false, \"points\": [\"...\"]}. "
                        "Reject if any concrete fact, number, path, code, or user constraint was lost."
                    ),
                },
                {
                    "role": "user",
                    "content": f"TARGET LEVEL: {target_level}\n\n[ORIGINAL]:\n{source_text[:1500]}\n\n[PROPOSED TRIM]:\n{candidate_text[:1500]}",
                },
            ]
            try:
                raw = self.inference_fn(prompt, {"max_tokens": 180, "temperature": 0.1})
                visible = strip_thought_tags(raw or "")
                if raw and visible != raw.strip():
                    self._emit_thought(f"[Cecilia Trim Critique Thought]\n{raw}")
                m = re.search(r"\{[\s\S]*\}", visible)
                if m:
                    parsed = json.loads(m.group(0))
                    ok = bool(parsed.get("approved", True))
                    pts = [str(p).strip() for p in parsed.get("points", []) if str(p).strip()]
                    return OversightVerdict(
                        approved=ok,
                        reviewer="cecilia",
                        reason="Cecilia LLM rubric check.",
                        improvement_points=pts,
                        confidence_c=c_val,
                    )
            except Exception:
                pass

        return OversightVerdict(
            approved=True,
            reviewer="cecilia",
            reason=f"Retention verified ({retention:.0%}).",
            confidence_c=c_val,
        )

    def _enqueue_proposal(self, proposal: TrimProposal) -> None:
        with self._lock:
            self._pending[proposal.proposal_id] = proposal
            count = len(self._pending)
        self.save_pending_queue()
        if self.queue_changed_cb:
            try:
                self.queue_changed_cb(count)
            except Exception:
                pass

    def list_pending(self) -> List[TrimProposal]:
        with self._lock:
            return list(self._pending.values())

    def _apply_affect_feedback(self, approved: bool, improvement_points: Optional[List[str]] = None) -> None:
        # Confidence C stays isolated to trim oversight; never mutate global persona PAD affect_engine.
        if self.semantic_vault is not None and improvement_points and hasattr(self.semantic_vault, "store_insight"):
            for pt in improvement_points:
                clean_pt = str(pt).strip()
                if len(clean_pt) >= 10:
                    try:
                        self.semantic_vault.store_insight(
                            f"Trim retention rule: {clean_pt}",
                            concept_family="trim_retention_rule",
                            importance_weight=0.95,
                            dominance_weight=0.85,
                        )
                    except Exception:
                        pass

    def resolve_proposal(
        self,
        proposal_id: str,
        approved: bool,
        improvement_points: Optional[List[str]] = None,
        trimmer_fn: Optional[Callable[..., str]] = None,
    ) -> Tuple[bool, str, Optional[str]]:
        """Resolves a queued TrimProposal with User Approve or Disapprove + Improvement Points."""
        with self._lock:
            prop = self._pending.get(proposal_id)
            if prop is None:
                return False, "Proposal not found.", None

        pts = [str(p).strip() for p in (improvement_points or []) if str(p).strip()]
        new_c = self.confidence_state.record_decision(
            approved=approved,
            retention_ratio=prop.retention_ratio,
            improvement_points=pts,
        )
        self._apply_affect_feedback(approved=approved, improvement_points=pts)

        if approved:
            with self._lock:
                popped = self._pending.pop(proposal_id, None)
                if popped is None:
                    return False, "Proposal already resolved.", None
                count = len(self._pending)
            self.save_pending_queue()
            if self.queue_changed_cb:
                try:
                    self.queue_changed_cb(count)
                except Exception:
                    pass
            if popped.on_commit:
                try:
                    popped.on_commit(popped.candidate_text)
                except Exception as err:
                    return False, f"Commit callback failed: {err}", None
            else:
                commit_target = popped.sidecar_path or popped.source_path
                if commit_target:
                    tmp_commit = None
                    try:
                        parent_dir = os.path.dirname(os.path.abspath(commit_target))
                        if parent_dir:
                            os.makedirs(parent_dir, exist_ok=True)
                        with self._io_lock:
                            tmp_commit = f"{commit_target}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
                            with open(tmp_commit, "w", encoding="utf-8") as fp:
                                fp.write(popped.candidate_text)
                                fp.flush()
                                os.fsync(fp.fileno())
                            os.replace(tmp_commit, commit_target)
                    except Exception as err:
                        if tmp_commit and os.path.exists(tmp_commit):
                            try:
                                os.remove(tmp_commit)
                            except OSError:
                                pass
                        return False, f"Fallback commit failed: {err}", None
            return True, f"Approved (Confidence C={new_c:.2f}).", popped.candidate_text

        if pts and trimmer_fn is not None:
            combined_pts = self.confidence_state.get_pinned_terms() + pts
            retrimmed = trimmer_fn(prop.source_text, improvement_points=combined_pts)
            if retrimmed and retrimmed.strip() and retrimmed != prop.candidate_text:
                with self._lock:
                    prop.candidate_text = retrimmed
                    prop.retention_ratio = compute_retention_ratio(prop.source_text, retrimmed)
                    prop.confidence_c = new_c
                    prop.improvement_points.extend(pts)
                self.save_pending_queue()
                return False, "Re-trimmed with improvement points; awaiting approval.", retrimmed

        with self._lock:
            if self._pending.pop(proposal_id, None) is None:
                return False, "Proposal already resolved.", None
            count = len(self._pending)
        self.save_pending_queue()
        if self.queue_changed_cb:
            try:
                self.queue_changed_cb(count)
            except Exception:
                pass
        return False, f"Rejected; original preserved (Confidence C={new_c:.2f}).", prop.source_text

    def gate_text_trim(
        self,
        source_text: str,
        target_level: int = 3,
        trimmer_fn: Optional[Callable[..., str]] = None,
        backup_fn: Optional[Callable[[], Tuple[bool, str]]] = None,
        on_commit: Optional[Callable[[str], None]] = None,
        context_label: str = "history",
        blocking_review_cb: Optional[Callable[[TrimProposal], Tuple[bool, List[str]]]] = None,
        source_path: str = "",
        sidecar_path: str = "",
        backup_path: str = "",
    ) -> Tuple[str, OversightVerdict]:
        """Runs fail-closed backup, trims candidate, and enforces Serenity/Cecilia oversight."""
        c_val = self.confidence_state.confidence_c
        if not source_text or not isinstance(source_text, str):
            return source_text, OversightVerdict(approved=False, reviewer="none", reason="Empty text.", confidence_c=c_val)

        if target_level < 7 and self.serenity_mode == "off":
            return source_text, OversightVerdict(approved=False, reviewer="off", reason="Oversight mode is off.", confidence_c=c_val)

        if backup_fn is not None:
            ok, info = backup_fn()
            if not ok:
                return source_text, OversightVerdict(
                    approved=False,
                    reviewer="backup_guard",
                    reason=f"Backup failed; mutation aborted: {info}",
                    confidence_c=c_val,
                )

        fn = trimmer_fn or default_trim_fluff
        pinned = self.confidence_state.get_pinned_terms()
        candidate = fn(source_text, improvement_points=pinned)
        if not candidate or candidate.strip() == source_text.strip():
            return source_text, OversightVerdict(approved=True, reviewer="noop", reason="No trim needed.", confidence_c=c_val)

        retention = compute_retention_ratio(source_text, candidate)
        use_cecilia = False
        use_user = False
        reviewer_notes = ""

        if target_level < 7:
            mode = self.serenity_mode
            use_cecilia = mode in ("cecilia", "both")
            use_user = mode in ("both", "user")
        else:
            slider = self.cecilia_slider
            if slider <= 0.0:
                use_user = True
            elif slider >= 1.0:
                use_cecilia = True
            else:
                effective = c_val * retention
                if effective >= (1.0 - slider) and retention >= 0.85:
                    use_cecilia = True
                else:
                    use_user = True

        if use_cecilia:
            verdict = self._cecilia_evaluate(source_text, candidate, target_level)
            if not verdict.approved:
                for _ in range(2):
                    if not verdict.improvement_points:
                        break
                    merged_pts = self.confidence_state.get_pinned_terms() + verdict.improvement_points
                    candidate = fn(source_text, improvement_points=merged_pts)
                    retention = compute_retention_ratio(source_text, candidate)
                    verdict = self._cecilia_evaluate(source_text, candidate, target_level)
                    if verdict.approved:
                        break
            if not verdict.approved:
                # Autonomous Cecilia rejections do not alter user-driven confidence C.
                return source_text, verdict
            reviewer_notes = verdict.reason

        if use_user:
            prop = TrimProposal(
                proposal_id=f"trim_{uuid.uuid4().hex[:10]}",
                source_text=source_text,
                candidate_text=candidate,
                target_level=target_level,
                mode=self.serenity_mode if target_level < 7 else f"cecilia_slider({self.cecilia_slider:.2f})",
                retention_ratio=retention,
                confidence_c=c_val,
                affect_slider=self.cecilia_slider,
                context_label=context_label,
                reviewer_notes=reviewer_notes,
                source_path=source_path,
                sidecar_path=sidecar_path,
                backup_path=backup_path,
                on_commit=on_commit,
            )
            if blocking_review_cb is not None:
                user_ok, user_pts = blocking_review_cb(prop)
                if not user_ok and user_pts:
                    prop.improvement_points.extend(user_pts)
                    candidate = fn(source_text, improvement_points=self.confidence_state.get_pinned_terms() + user_pts)
                    retention = compute_retention_ratio(source_text, candidate)
                    user_ok, user_pts2 = blocking_review_cb(
                        TrimProposal(
                            proposal_id=prop.proposal_id,
                            source_text=source_text,
                            candidate_text=candidate,
                            target_level=target_level,
                            mode=prop.mode,
                            retention_ratio=retention,
                            confidence_c=c_val,
                            affect_slider=self.cecilia_slider,
                            context_label=context_label,
                            reviewer_notes="Re-trimmed with your improvement points.",
                        )
                    )
                    user_pts = user_pts + (user_pts2 or [])
                new_c = self.confidence_state.record_decision(user_ok, retention, user_pts)
                self._apply_affect_feedback(user_ok, user_pts)
                if not user_ok:
                    return source_text, OversightVerdict(
                        approved=False,
                        reviewer="user",
                        reason="User rejected proposed trim.",
                        improvement_points=user_pts,
                        confidence_c=new_c,
                    )
                if on_commit:
                    on_commit(candidate)
                return candidate, OversightVerdict(approved=True, reviewer="user", reason="User approved.", confidence_c=new_c)

            self._enqueue_proposal(prop)
            return source_text, OversightVerdict(
                approved=False,
                reviewer="user_queue",
                reason="Queued for non-blocking user review.",
                queued=True,
                proposal_id=prop.proposal_id,
                confidence_c=c_val,
            )

        # Autonomous Cecilia approval does not self-inflate confidence C (only User verdicts move C).
        if on_commit:
            on_commit(candidate)
        return candidate, OversightVerdict(
            approved=True,
            reviewer="cecilia",
            reason=reviewer_notes or "Cecilia approved.",
            confidence_c=c_val,
        )
