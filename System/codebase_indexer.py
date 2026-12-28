"""Low-memory incremental directory & symbol indexer for fast codebase mapping."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

EXCLUDED_DIRS = frozenset({
    ".git", ".venv", "venv", "env", "__pycache__", "node_modules",
    ".pytest_cache", ".cache", ".tmp", "tmp", ".vscode", ".idea", ".vs",
    "build", "dist", "logs", "history", "users", "board", "magicmock",
    "models", "gguforge", "raw_traces", "score archive",
    "unsloth_compiled_cache", ".cuda_cache", "llama.cpp",
    "llama-cpp-python-src", "llama-b9592", "llama-diffusion-src",
    "serenitydev", "live", "mystic_light_sdk_1.0.0.08",
    "benchmark_reports", "media", "backups", "editlog", "misc", "old",
    "temp_zip", "test files",
})

EXCLUDED_EXTS = frozenset({
    ".gguf", ".safetensors", ".bin", ".model", ".onnx", ".exe", ".dll",
    ".so", ".dylib", ".whl", ".zip", ".tar", ".gz", ".tgz", ".rar", ".7z",
    ".zim", ".db", ".sqlite", ".sqlite3", ".png", ".jpg", ".jpeg", ".gif",
    ".webp", ".ico", ".mp4", ".mp3", ".wav", ".pdf", ".pyc", ".pyo",
    ".dpapi", ".encz", ".smp", ".bak", ".log", ".htm", ".html",
})

_PY_FALLBACK_RE = re.compile(r"^\s*(class|def|async\s+def)\s+([A-Za-z_]\w*)")
_MD_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)")
_PS_FUNC_RE = re.compile(r"^\s*(?:function|filter|class)\s+([A-Za-z0-9_:-]+)", re.IGNORECASE)
_MAX_SYMBOLS_PER_FILE = 400


def _load_gitignore_patterns(root: Path) -> List[str]:
    gi = root / ".gitignore"
    if not gi.is_file():
        return []
    patterns: List[str] = []
    try:
        for raw in gi.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            patterns.append(line)
    except OSError:
        return []
    return patterns


def _is_gitignored(rel_posix: str, name: str, is_dir: bool, patterns: Sequence[str]) -> bool:
    if not patterns:
        return False
    for pat in patterns:
        dir_only = pat.endswith("/")
        clean = pat.strip("/")
        if not clean:
            continue
        if dir_only and not is_dir:
            continue
        if "/" in clean:
            if fnmatch.fnmatch(rel_posix, clean) or (is_dir and rel_posix.startswith(clean + "/")):
                return True
        else:
            if fnmatch.fnmatch(name, clean):
                return True
    return False


def _detect_lang(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".py":
        return "py"
    if ext == ".md":
        return "md"
    if ext in (".ps1", ".psm1"):
        return "ps1"
    if ext == ".json":
        return "json"
    return ext.lstrip(".") or "txt"


def extract_symbols(
    path: Path,
    lang: str,
    max_bytes: int = 2_000_000,
) -> Tuple[int, List[Tuple[str, str, int]]]:
    """Extract (line_count, [(kind, name, line_no), ...]) with low memory overhead."""
    try:
        sz = path.stat().st_size
    except OSError:
        return 0, []
    if sz > max_bytes:
        return 0, []
    if lang == "json" and sz > 512_000:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return sum(1 for _ in f), []
        except OSError:
            return 0, []

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0, []

    lines = text.splitlines()
    line_count = len(lines)
    symbols: List[Tuple[str, str, int]] = []

    if lang == "py":
        try:
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    symbols.append(("class", node.name, int(node.lineno)))
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            symbols.append(("method", f"{node.name}.{item.name}", int(item.lineno)))
                            if len(symbols) >= _MAX_SYMBOLS_PER_FILE:
                                break
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(("def", node.name, int(node.lineno)))
                if len(symbols) >= _MAX_SYMBOLS_PER_FILE:
                    break
        except SyntaxError:
            for idx, ln in enumerate(lines, 1):
                m = _PY_FALLBACK_RE.match(ln)
                if m:
                    kind = "class" if m.group(1) == "class" else "def"
                    symbols.append((kind, m.group(2), idx))
                    if len(symbols) >= _MAX_SYMBOLS_PER_FILE:
                        break
    elif lang == "md":
        for idx, ln in enumerate(lines, 1):
            m = _MD_HEADING_RE.match(ln)
            if m:
                symbols.append((f"h{len(m.group(1))}", m.group(2).strip()[:80], idx))
                if len(symbols) >= _MAX_SYMBOLS_PER_FILE:
                    break
    elif lang == "ps1":
        for idx, ln in enumerate(lines, 1):
            m = _PS_FUNC_RE.match(ln)
            if m:
                symbols.append(("ps", m.group(1), idx))
                if len(symbols) >= _MAX_SYMBOLS_PER_FILE:
                    break
    elif lang == "json":
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                for k in list(data.keys())[:40]:
                    symbols.append(("key", str(k)[:60], 0))
        except Exception:
            pass

    return line_count, symbols[:_MAX_SYMBOLS_PER_FILE]


def _fmt_size(sz: int) -> str:
    if sz < 1024:
        return f"{sz}B"
    if sz < 1024 * 1024:
        return f"{sz / 1024:.1f}KB"
    return f"{sz / (1024 * 1024):.1f}MB"


def _fmt_syms(syms: List[List[Any]], limit: int = 6) -> str:
    parts: List[str] = []
    for s in syms[:limit]:
        kind, name, ln = s[0], s[1], s[2]
        if ln and int(ln) > 0:
            parts.append(f"{kind} {name}:L{ln}")
        else:
            parts.append(f"{kind} {name}")
    extra = len(syms) - limit
    if extra > 0:
        parts.append(f"+{extra}")
    return ", ".join(parts)


class CodebaseIndexer:
    """Incremental SQLite-backed directory and symbol indexer."""

    def __init__(self, root_dir: str | Path, db_path: Optional[str | Path] = None):
        self.root = Path(root_dir).resolve()
        self.db_path = Path(db_path) if db_path else (self.root / ".cache" / "codebase_index.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS files (
                    rel_path TEXT PRIMARY KEY,
                    parent_dir TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    mtime REAL NOT NULL,
                    lines INTEGER NOT NULL,
                    lang TEXT NOT NULL,
                    symbols_json TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_parent ON files(parent_dir)")

    def _norm_subpath(self, subpath: str) -> str:
        clean = str(subpath or "").replace("\\", "/").strip("/")
        return "" if clean in ("", ".") else clean

    def refresh(self, subpath: str = "") -> Dict[str, Any]:
        t0 = time.perf_counter()
        sub = self._norm_subpath(subpath)
        start_dir = (self.root / sub) if sub else self.root
        if not start_dir.is_dir():
            return {"scanned": 0, "updated": 0, "removed": 0, "total": 0, "ms": 0.0}

        patterns = _load_gitignore_patterns(self.root)
        scope_prefix = f"{sub}/" if sub else ""

        with self._connect() as conn:
            if sub:
                existing_rows = conn.execute(
                    "SELECT rel_path, size, mtime FROM files WHERE rel_path = ? OR rel_path LIKE ?",
                    (sub, scope_prefix + "%"),
                ).fetchall()
            else:
                existing_rows = conn.execute("SELECT rel_path, size, mtime FROM files").fetchall()

            existing = {r[0]: (int(r[1]), float(r[2])) for r in existing_rows}
            seen: set[str] = set()
            upserts: List[Tuple[str, str, int, float, int, str, str]] = []
            scanned = 0

            stack: List[Tuple[Path, str]] = [(start_dir, sub)]
            while stack:
                cur_dir, cur_rel = stack.pop()
                try:
                    with os.scandir(cur_dir) as it:
                        entries = list(it)
                except OSError:
                    continue

                for entry in entries:
                    name = entry.name
                    name_low = name.lower()
                    rel_posix = f"{cur_rel}/{name}" if cur_rel else name
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue

                    if is_dir:
                        if name_low in EXCLUDED_DIRS:
                            continue
                        if _is_gitignored(rel_posix, name, True, patterns):
                            continue
                        stack.append((Path(entry.path), rel_posix))
                        continue

                    ext = os.path.splitext(name_low)[1]
                    if ext in EXCLUDED_EXTS:
                        continue
                    if _is_gitignored(rel_posix, name, False, patterns):
                        continue

                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue

                    scanned += 1
                    seen.add(rel_posix)
                    sz = int(st.st_size)
                    mt = float(st.st_mtime)
                    prev = existing.get(rel_posix)
                    if prev is not None and prev[0] == sz and abs(prev[1] - mt) < 1e-6:
                        continue

                    fpath = Path(entry.path)
                    lang = _detect_lang(fpath)
                    lines, syms = extract_symbols(fpath, lang)
                    parent_dir = cur_rel
                    upserts.append((rel_posix, parent_dir, sz, mt, lines, lang, json.dumps(syms)))

            removed_keys = [k for k in existing.keys() if k not in seen]
            if upserts:
                conn.executemany(
                    """
                    INSERT INTO files(rel_path, parent_dir, size, mtime, lines, lang, symbols_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(rel_path) DO UPDATE SET
                        parent_dir=excluded.parent_dir,
                        size=excluded.size,
                        mtime=excluded.mtime,
                        lines=excluded.lines,
                        lang=excluded.lang,
                        symbols_json=excluded.symbols_json
                    """,
                    upserts,
                )
            if removed_keys:
                conn.executemany("DELETE FROM files WHERE rel_path = ?", [(k,) for k in removed_keys])

            total = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]

        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "scanned": scanned,
            "updated": len(upserts),
            "removed": len(removed_keys),
            "total": int(total),
            "ms": ms,
        }

    def list_workspace_files(
        self,
        exts: Sequence[str] = (".py", ".json", ".md"),
    ) -> Tuple[List[str], float]:
        self.refresh()
        ext_tuple = tuple(e.lower() for e in exts)
        with self._connect() as conn:
            rows = conn.execute("SELECT rel_path, mtime FROM files ORDER BY rel_path").fetchall()
        matched: List[str] = []
        max_mtime = 0.0
        for rel_p, mt in rows:
            if str(rel_p).lower().endswith(ext_tuple):
                matched.append(str(rel_p))
                if float(mt) > max_mtime:
                    max_mtime = float(mt)
        return matched, max_mtime

    def map_codebase(
        self,
        subpath: str = "",
        depth: int = 2,
        query: str = "",
        include_symbols: bool = True,
        max_entries: int = 80,
    ) -> str:
        stats = self.refresh(subpath=subpath)
        sub = self._norm_subpath(subpath)
        depth = max(1, min(6, int(depth)))
        max_entries = max(10, min(300, int(max_entries)))
        q = str(query or "").strip()

        with self._connect() as conn:
            if sub:
                rows = conn.execute(
                    "SELECT rel_path, size, lines, symbols_json FROM files WHERE rel_path LIKE ? ORDER BY rel_path",
                    (f"{sub}/%",),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT rel_path, size, lines, symbols_json FROM files ORDER BY rel_path"
                ).fetchall()

        if q:
            ql = q.lower()
            matches: List[str] = []
            total_matches = 0
            for rel_p, sz, ln, syms_raw in rows:
                syms = json.loads(syms_raw) if syms_raw else []
                path_hit = ql in rel_p.lower()
                sym_hits = [s for s in syms if ql in str(s[1]).lower()]
                if not path_hit and not sym_hits:
                    continue
                total_matches += 1
                if len(matches) < max_entries:
                    meta = f"{ln}L, {_fmt_size(sz)}"
                    if include_symbols and (sym_hits or syms):
                        ordered = sym_hits + [s for s in syms if s not in sym_hits]
                        matches.append(f"{rel_p} ({meta}): {_fmt_syms(ordered, limit=8)}")
                    else:
                        matches.append(f"{rel_p} ({meta})")
            hdr = f"[CODEBASE MAP] query='{q}' matches={total_matches} (idx: {stats['total']} files, {stats['ms']}ms)"
            if not matches:
                return hdr + "\n(no matching files or symbols)"
            if total_matches > max_entries:
                matches.append(f"... (+{total_matches - max_entries} more matches; narrow 'path' or refine 'query')")
            return hdr + "\n" + "\n".join(matches)

        prefix = f"{sub}/" if sub else ""
        collapsed_dirs: Dict[str, int] = {}
        visible_files: List[Tuple[str, int, int, str]] = []

        for rel_p, sz, ln, syms_raw in rows:
            inner = rel_p[len(prefix):] if prefix and rel_p.startswith(prefix) else rel_p
            parts = inner.split("/")
            if len(parts) > depth:
                bucket = "/".join(parts[:depth])
                collapsed_dirs[bucket] = collapsed_dirs.get(bucket, 0) + 1
            else:
                visible_files.append((inner, int(sz), int(ln), syms_raw))

        entries: List[str] = []
        for d_path in sorted(collapsed_dirs.keys()):
            entries.append(f"[DIR]  {d_path}/ ({collapsed_dirs[d_path]} files)")
        for inner, sz, ln, syms_raw in visible_files:
            meta = f"{ln}L, {_fmt_size(sz)}"
            if include_symbols and syms_raw:
                syms = json.loads(syms_raw)
                if syms:
                    entries.append(f"[FILE] {inner} ({meta}): {_fmt_syms(syms, limit=6)}")
                    continue
            entries.append(f"[FILE] {inner} ({meta})")

        shown = entries[:max_entries]
        root_label = sub or "."
        hdr = f"[CODEBASE MAP] root='{root_label}' depth={depth} (idx: {stats['total']} files, {stats['ms']}ms)"
        if not shown:
            return hdr + "\n(no indexed files in scope)"
        if len(entries) > max_entries:
            shown.append(f"... (+{len(entries) - max_entries} more entries; narrow 'path' or pass 'query')")
        return hdr + "\n" + "\n".join(shown)


def map_codebase_view(
    root_dir: str | Path,
    subpath: str = "",
    depth: int = 2,
    query: str = "",
    include_symbols: bool = True,
    max_entries: int = 80,
    db_path: Optional[str | Path] = None,
) -> str:
    """Convenience entrypoint to query or map a workspace directory."""
    return CodebaseIndexer(root_dir, db_path=db_path).map_codebase(
        subpath=subpath,
        depth=depth,
        query=query,
        include_symbols=include_symbols,
        max_entries=max_entries,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Low-memory incremental codebase indexer")
    parser.add_argument("--root", default=".", help="Workspace root directory")
    parser.add_argument("--path", default="", help="Relative subpath inside root")
    parser.add_argument("--depth", type=int, default=2, help="Directory depth (1-6)")
    parser.add_argument("--query", default="", help="Filename or symbol substring")
    parser.add_argument("--no-symbols", action="store_true", help="Omit symbol summaries")
    parser.add_argument("--max-entries", type=int, default=80, help="Max output lines (10-300)")
    args = parser.parse_args()
    print(
        map_codebase_view(
            args.root,
            subpath=args.path,
            depth=args.depth,
            query=args.query,
            include_symbols=not args.no_symbols,
            max_entries=args.max_entries,
        )
    )


if __name__ == "__main__":
    main()
