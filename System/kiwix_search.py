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
            results.append({"source": name, "title": title, "snippet": snippet, "path": path})
        except Exception:
            continue
    return results
#-----------
# LES006 patch — metadata-first search, alpha-browsing, overflow offload
# (Directive #50, item 3). Preserves active context integrity: search returns
# metadata only; divergent/large result sets are offloaded to .md overflow.
# NOTE: LES006 source doc not found in KB/file tree; implemented per the
# directive's own spec (metadata-first + alpha-browsing + .md overflow).
#-----------
import json
from datetime import datetime

ZIM_OVERFLOW_DIR = Path(__file__).resolve().parent / "Logs" / "zim_overflow"
OVERFLOW_CHAR_BUDGET = 1500


def _resolve_zim_dir(zim_dir) -> Path:
    """Resolve the ZIM library root. Explicit arg wins; otherwise read
    config.json 'kiwix_zim_dir' (S:/Wikiwiki on this box)."""
    if zim_dir:
        return Path(zim_dir)
    try:
        cfg_path = Path(__file__).resolve().parent / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        return Path(cfg.get("kiwix_zim_dir") or ".")
    except Exception:
        return Path(".")


def search_kiwix_metadata_first(query: str, zim_dir: Path | str = "",
                                max_results: int = 6) -> List[Dict[str, str]]:
    """LES006 pass 1: metadata-first. Title-suggest + fulltext, but return only
    {source, title, path} — article bodies are never fetched."""
    query = query.strip()
    if not query:
        return []
    archives = _get_archives(str(_resolve_zim_dir(zim_dir)))
    if not archives:
        return []
    out: List[Dict[str, str]] = []
    seen: set = set()

    def add(source: str, title: str, path: str) -> None:
        key = path or title
        if key and key not in seen and len(out) < max_results:
            seen.add(key)
            out.append({"source": source, "title": title, "path": path})

    for name, arch, arch_lock in archives:
        if len(out) >= max_results:
            break
        # pass A: title suggestions (metadata only)
        try:
            with arch_lock:
                if arch.has_title_index:
                    sugg = SuggestionSearcher(arch).suggest(query)
                    for path in sugg.get_results(0, max_results):
                        if len(out) >= max_results:
                            break
                        entry = arch.get_entry_by_path(path)
                        title = getattr(entry, "title", "") or path
                        add(name, title, path)
        except Exception:
            pass
        # pass B: fulltext, metadata only (SearchResult has .title/.path, no body fetch)
        try:
            with arch_lock:
                if arch.has_fulltext_index:
                    res = Searcher(arch).search(Query().set_query(query))
                    if res.get_estimated_matches() > 0:
                        for hit in res.get_results(0, max_results * 3):
                            if len(out) >= max_results:
                                break
                            title = getattr(hit, "title", "") or getattr(hit, "path", "")
                            path = getattr(hit, "path", "") or title
                            add(name, title, path)
        except Exception:
            pass
    return out


def browse_zim_alpha(zim_name: str | None = None, zim_dir: Path | str = "",
                     prefix: str = "", limit: int = 40) -> List[Dict[str, str]]:
    """LES006 pass 2: alpha-browsing. Walks ZIM entries and returns metadata for
    entries whose title starts with `prefix`, sorted alphabetically."""
    archives = _get_archives(str(_resolve_zim_dir(zim_dir)))
    if not archives:
        return []
    out: List[Dict[str, str]] = []
    prefix_l = prefix.lower()
    for name, arch, arch_lock in archives:
        if len(out) >= limit:
            continue
        if zim_name is not None and zim_name.lower() not in name.lower():
            continue
        try:
            with arch_lock:
                # libzim has no titles() iterator; use the title index via
                # SuggestionSearcher with an empty prefix, which returns paths.
                sugg = SuggestionSearcher(arch).suggest(prefix or "")
                paths = list(sugg.get_results(0, max(limit * 8, 64)))
        except Exception:
            continue
        for path in paths:
            if len(out) >= limit:
                break
            try:
                entry = arch.get_entry_by_path(path)
                title = getattr(entry, "title", "") or path
            except Exception:
                title = path
            if not prefix_l or title.lower().startswith(prefix_l):
                out.append({"source": name, "title": title, "path": path})
    out.sort(key=lambda r: r.get("title", "").lower())
    return out[:limit]


def search_kiwix_with_overflow(query: str, zim_dir: Path | str = "",
                               max_results: int = 4,
                               overflow_dir: Path | str | None = None) -> Dict[str, object]:
    """LES006 context-integrity guard. Runs the fulltext search; when results
    are divergent or large (count > max_results or snippet budget exceeded),
    offloads the full set to a .md overflow file and returns an inline summary
    plus the overflow path — active context stays intact."""
    wide = search_kiwix_zims(query, str(_resolve_zim_dir(zim_dir)), max_results=12)
    total_chars = sum(len(r.get("snippet", "")) for r in wide)
    overflow_dir = Path(overflow_dir) if overflow_dir else ZIM_OVERFLOW_DIR
    if len(wide) <= max_results and total_chars <= OVERFLOW_CHAR_BUDGET:
        return {"query": query, "offloaded": False, "total_results": len(wide),
                "inline": wide, "overflow_file": None}
    overflow_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    slug = "".join(c if c.isalnum() else "-" for c in query.lower())[:40].strip("-")
    ofile = overflow_dir / f"zim_overflow_{stamp}_{slug or 'query'}.md"
    lines = [f"# ZIM overflow — {stamp}", f"Query: {query}",
             f"Total results: {len(wide)} ({total_chars} chars, budget {OVERFLOW_CHAR_BUDGET})", ""]
    for i, r in enumerate(wide, 1):
        lines.append(f"## {i}. [{r['source']}] {r['title']}")
        lines.append(f"- path: {r['path']}")
        lines.append(f"- snippet: {r['snippet']}")
        lines.append("")
    ofile.write_text("\n".join(lines), encoding="utf-8")
    inline = wide[:max_results]
    return {"query": query, "offloaded": True, "total_results": len(wide),
            "inline": inline, "overflow_file": str(ofile)}
