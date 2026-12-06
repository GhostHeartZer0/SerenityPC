import os
import re
import threading
from pathlib import Path
from typing import Dict, List, Tuple

from bs4 import BeautifulSoup
from libzim.reader import Archive
from libzim.search import Query, Searcher
from libzim.suggestion import SuggestionSearcher

_ARCHIVE_LOCK = threading.Lock()
_ARCHIVE_CACHE: Dict[str, Tuple[int, Archive, threading.Lock]] = {}


def _close_archive_quietly(arch: Archive) -> None:
    close_fn = getattr(arch, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _get_archives(zim_dir: str) -> List[Tuple[str, Archive, threading.Lock]]:
    """Returns cached open libzim Archive handles and per-archive locks for all valid .zim files in zim_dir (supports comma/semicolon-separated paths)."""
    raw_dirs = [d.strip() for d in re.split(r"[;,]+", str(zim_dir or "")) if d.strip()]
    ext_zim = os.environ.get("SERENITY_ZIM_DIR", "").strip()
    if ext_zim and os.path.isdir(ext_zim) and ext_zim not in raw_dirs and ext_zim.replace("\\", "/") not in raw_dirs:
        raw_dirs.append(ext_zim)
    out: List[Tuple[str, Archive, threading.Lock]] = []
    with _ARCHIVE_LOCK:
        for d in raw_dirs:
            root = Path(d)
            if not root.exists() or not root.is_dir():
                continue
            for p in sorted(root.glob("*.zim")):
                key = str(p)
                try:
                    mtime = p.stat().st_mtime_ns
                    cached = _ARCHIVE_CACHE.get(key)
                    if cached and cached[0] == mtime:
                        out.append((p.name, cached[1], cached[2]))
                        continue
                    if cached:
                        _close_archive_quietly(cached[1])
                        _ARCHIVE_CACHE.pop(key, None)
                    arch = Archive(key)
                    arch_lock = threading.Lock()
                    _ARCHIVE_CACHE[key] = (mtime, arch, arch_lock)
                    out.append((p.name, arch, arch_lock))
                except Exception:
                    continue
    return out


def _extract_article_snippet(arch: Archive, path: str, max_chars: int = 750) -> Tuple[str, str]:
    """Follows redirects and extracts clean readable text from a ZIM HTML entry."""
    entry = arch.get_entry_by_path(path)
    if entry.is_redirect:
        entry = entry.get_redirect_entry()
    title = entry.title or path
    raw = bytes(entry.get_item().content).decode("utf-8", errors="ignore")
    if "<" not in raw:
        return title, re.sub(r"\s+", " ", raw).strip()[:max_chars]

    raw_bounded = raw[:max(65536, max_chars * 40)]
    soup = BeautifulSoup(raw_bounded, "html.parser")
    for bad in soup.select("script, style, nav, .navbox, .wikia-navbox, .mw-editsection, .toc, .printfooter"):
        bad.decompose()

    chunks: List[str] = []
    total_len = 0
    for node in soup.select("p, li, .pi-data, h2, h3"):
        txt = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if len(txt) >= 20:
            chunks.append(txt)
            total_len += len(txt)
            if total_len >= max_chars + 150:
                break

    text = "\n".join(chunks) if chunks else re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    return title, text[:max_chars].strip()


def search_kiwix_zims(query: str, zim_dir: str, max_results: int = 4) -> List[Dict[str, str]]:
    """
    Searches all valid .zim archives in zim_dir using title suggestions and fulltext index.
    Prioritizes domain-specific archives alongside Wikipedia.
    """
    q = (query or "").strip()
    if not q or not zim_dir:
        return []
    archives = _get_archives(zim_dir)
    if not archives:
        return []

    candidates: List[Tuple[int, str, Archive, threading.Lock, str]] = []
    seen: set = set()

    # 1. Fast title suggestion pass
    for name, arch, arch_lock in archives:
        is_wiki = name.startswith("wikipedia_")
        try:
            with arch_lock:
                if not arch.has_title_index:
                    continue
                res = SuggestionSearcher(arch).suggest(q)
                paths = list(res.get_results(0, 2))
            for path in paths:
                key = (name, path)
                if key not in seen:
                    seen.add(key)
                    candidates.append((1 if is_wiki else 0, name, arch, arch_lock, path))
        except Exception:
            continue

    # 2. Fulltext search pass
    for name, arch, arch_lock in archives:
        is_wiki = name.startswith("wikipedia_")
        try:
            with arch_lock:
                if not arch.has_fulltext_index:
                    continue
                res = Searcher(arch).search(Query().set_query(q))
                if res.get_estimated_matches() <= 0:
                    continue
                paths = list(res.get_results(0, 2))
            for path in paths:
                key = (name, path)
                if key not in seen:
                    seen.add(key)
                    candidates.append((3 if is_wiki else 2, name, arch, arch_lock, path))
        except Exception:
            continue

    candidates.sort(key=lambda x: x[0])

    results: List[Dict[str, str]] = []
    used_resolved: set = set()
    for _, name, arch, arch_lock, path in candidates:
        if len(results) >= max_results:
            break
        try:
            with arch_lock:
                title, snippet = _extract_article_snippet(arch, path)
            dedup_key = (name, title.lower())
            if dedup_key in used_resolved or len(snippet) < 40:
                continue
            used_resolved.add(dedup_key)
            results.append({"source": name, "title": title, "snippet": snippet})
        except Exception:
            continue
    return results
