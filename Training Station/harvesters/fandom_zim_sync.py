import argparse
import asyncio
import hashlib
import html as html_lib
import json
import os
import posixpath
import re
import shutil
import sqlite3
import struct
import time
import urllib.parse
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import aiohttp
import bs4
import requests
from libzim.reader import Archive
from libzim.writer import Compression, Creator, Hint, Item, StringProvider

USER_AGENT = "SerenityPC-WikiSync/1.0 (offline-zim-builder)"
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "station_config.json"
DEFAULT_ZIM_DIR = Path("S:/Wikiwiki")

DIV1_CATS = frozenset({
    "The Division",
    "Encounters",
    "Missing Agents",
})
DIV1_SUFFIX = " in The Division"
DIV2_MARKERS = ("The Division 2", "(TD2)", "TD2")
DIV2_EXTRA_CATS = frozenset({
    "Artifacts",
    "Control Points",
    "Hyenas",
    "Outcasts",
    "True Sons",
    "Black Tusk",
    "Black Tusk Specialist Unit",
    "Manhunt Targets",
    "Snitch",
})

OFFLINE_CSS = """
:root { color-scheme: light dark; }
body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; line-height: 1.55; max-width: 1020px; margin: 1.5rem auto; padding: 0 1.25rem; }
h1, h2, h3 { border-bottom: 1px solid rgba(128,128,128,0.25); padding-bottom: 0.2rem; }
table, .wikitable, .article-table { border-collapse: collapse; margin: 0.8rem 0; max-width: 100%; overflow-x: auto; display: block; }
th, td { border: 1px solid rgba(128,128,128,0.35); padding: 0.35rem 0.6rem; text-align: left; vertical-align: top; }
.portable-infobox { float: right; clear: right; width: 290px; margin: 0 0 1rem 1.25rem; border: 1px solid rgba(128,128,128,0.35); border-radius: 6px; padding: 0.65rem; font-size: 0.92rem; }
.portable-infobox .pi-title { font-size: 1.1rem; font-weight: 700; margin: 0 0 0.4rem; }
.portable-infobox .pi-data { display: flex; gap: 0.5rem; padding: 0.25rem 0; border-top: 1px solid rgba(128,128,128,0.2); }
.portable-infobox .pi-data-label { font-weight: 600; min-width: 95px; }
pre, code { background: rgba(128,128,128,0.14); padding: 0.15rem 0.35rem; border-radius: 4px; }
a.ext { opacity: 0.78; }
.zim-meta { font-size: 0.85rem; opacity: 0.7; margin-bottom: 1rem; }
@media (max-width: 720px) { .portable-infobox { float: none; width: auto; margin: 0 0 1rem 0; } }
""".strip()


@dataclass(frozen=True)
class WikiSpec:
    key: str
    host: str
    title: str
    name: str
    prefix: str
    description: str
    tags: str
    filter_mode: str = "all"

    @property
    def api_url(self) -> str:
        return f"https://{self.host}/api.php"


WIKI_SPECS: Dict[str, WikiSpec] = {
    "genshin": WikiSpec(
        key="genshin",
        host="genshin-impact.fandom.com",
        title="Genshin Impact Wiki",
        name="genshin-impact_en_all",
        prefix="genshin-impact.fandom.com_en_all",
        description="Genshin Impact Fandom Wiki (synced via MediaWiki API)",
        tags="fandom;gaming;genshin-impact",
    ),
    "nms": WikiSpec(
        key="nms",
        host="nomanssky.fandom.com",
        title="No Man's Sky Wiki",
        name="nomanssky_en_all",
        prefix="nomanssky.fandom.com_en_all",
        description="No Man's Sky Fandom Wiki (synced via MediaWiki API)",
        tags="fandom;gaming;no-mans-sky",
    ),
    "div2": WikiSpec(
        key="div2",
        host="thedivision.fandom.com",
        title="The Division 2 Wiki",
        name="thedivision2_en_all",
        prefix="thedivision2.fandom.com_en_all",
        description="The Division 2 + shared lore from The Division Wiki (Division 1 skipped)",
        tags="fandom;gaming;the-division-2",
        filter_mode="div2_shared",
    ),
}


class WikiZimItem(Item):
    """Lightweight ZIM writer item backed by UTF-8 string or raw bytes."""

    def __init__(self, path: str, title: str, mimetype: str, content: str | bytes, front_article: bool = True, compress: bool = True):
        super().__init__()
        self._path = path
        self._title = title
        self._mimetype = mimetype
        self._content = content
        self._hints = {
            Hint.FRONT_ARTICLE: 1 if front_article else 0,
            Hint.COMPRESS: 1 if compress else 0,
        }

    def get_path(self) -> str:
        return self._path

    def get_title(self) -> str:
        return self._title

    def get_mimetype(self) -> str:
        return self._mimetype

    def get_hints(self) -> dict:
        return self._hints

    def get_contentprovider(self) -> StringProvider:
        return StringProvider(self._content)


def resolve_zim_dir(out_dir: Optional[str] = None) -> Path:
    if out_dir:
        return Path(out_dir)
    if DEFAULT_CONFIG_PATH.exists():
        try:
            cfg = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
            d = cfg.get("directories", {}).get("zim_dir")
            if d:
                return Path(d)
        except Exception:
            pass
    return DEFAULT_ZIM_DIR


def title_to_path(title: str) -> str:
    slug = title.strip().replace(" ", "_")
    slug = re.sub(r"/+", "/", slug).lstrip("/")
    if slug:
        slug = slug[0].upper() + slug[1:]
    if not slug or slug in ("mainPage", "-/style.css") or slug.startswith("_assets/"):
        slug = f"article_{hashlib.sha1(title.encode('utf-8')).hexdigest()[:10]}"
    return slug


def is_page_included(spec: WikiSpec, categories: List[str]) -> bool:
    """Filters out Division-1-only articles when filter_mode == 'div2_shared'."""
    if spec.filter_mode != "div2_shared":
        return True
    is_d1 = any(c in DIV1_CATS or c.endswith(DIV1_SUFFIX) or "(TD1)" in c for c in categories)
    is_d2 = any(any(m in c for m in DIV2_MARKERS) or c in DIV2_EXTRA_CATS for c in categories)
    return not (is_d1 and not is_d2)


def _fallback_png_48(color_rgb: Tuple[int, int, int] = (24, 130, 180)) -> bytes:
    """Minimal valid 48x48 RGB PNG icon for Kiwix catalog display."""
    w = h = 48
    r, g, b = color_rgb
    row = b"\x00" + bytes([r, g, b]) * w
    raw = zlib.compress(row * h, 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def _extract_img_url(img: bs4.Tag) -> str:
    for attr in ("data-src", "data-image-src", "src"):
        val = (img.get(attr) or "").strip()
        if val and not val.startswith("data:"):
            if val.startswith("//"):
                return "https:" + val
            return val
    return ""


def _strip_cb_query(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    qs = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k != "cb"]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(qs), ""))


def _asset_path_for_url(url: str) -> str:
    clean = _strip_cb_query(url)
    ext = Path(urllib.parse.urlsplit(clean).path).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico"}:
        ext = ".png"
    digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:20]
    return f"_assets/{digest}{ext}"


def _clean_article_html(
    raw_html: str,
    title: str,
    page_path: str,
    host: str,
    known_paths: Set[str],
    include_images: bool,
    asset_map: Dict[str, str],
) -> Tuple[str, List[str]]:
    """Sanitizes Fandom action=parse HTML, rewrites wiki links, and handles nopic/images."""
    soup = bs4.BeautifulSoup(raw_html or "", "html.parser")
    for node in soup.select("script, style, noscript, iframe, .mw-editsection, .wikia-ad, .ad-slot, .noprint, [data-tracking]"):
        node.decompose()

    parent_dir = posixpath.dirname(page_path)
    css_rel = posixpath.relpath("-/style.css", parent_dir) if parent_dir else "-/style.css"

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("/wiki/"):
            target_raw, _, frag = href[6:].partition("#")
            target_title = urllib.parse.unquote(target_raw)
            target_path = title_to_path(target_title)
            if target_path in known_paths:
                rel = posixpath.relpath(target_path, parent_dir) if parent_dir else target_path
                a["href"] = f"{rel}#{frag}" if frag else rel
            else:
                a["href"] = f"https://{host}/wiki/{target_raw}" + (f"#{frag}" if frag else "")
                a["class"] = list(set((a.get("class") or []) + ["ext"]))
        elif href.startswith("/"):
            a["href"] = f"https://{host}{href}"
            a["class"] = list(set((a.get("class") or []) + ["ext"]))

    needed_assets: List[str] = []
    for img in soup.find_all("img"):
        if include_images:
            url = _extract_img_url(img)
            if not url:
                img.decompose()
                continue
            canon = _strip_cb_query(url)
            apath = asset_map.get(canon) or _asset_path_for_url(canon)
            if canon not in asset_map:
                needed_assets.append(url)
            img["src"] = posixpath.relpath(apath, parent_dir) if parent_dir else apath
            for attr in ("data-src", "data-image-src", "srcset", "data-srcset", "loading"):
                img.attrs.pop(attr, None)
        else:
            alt = (img.get("alt") or "").strip()
            is_filename = bool(re.search(r"\.(png|jpe?g|gif|webp|svg)$", alt, re.I))
            width_val = str(img.get("width") or "").strip()
            is_small = width_val.isdigit() and int(width_val) <= 48
            parent = img.parent
            parent_has_text = bool(parent and parent.name == "a" and parent.get_text(strip=True))
            if alt and not is_filename and is_small and not parent_has_text:
                img.replace_with(f" {alt} ")
            else:
                img.decompose()

    esc_title = html_lib.escape(title)
    body_html = str(soup)
    doc = (
        f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{esc_title}</title>"
        f"<link rel=\"stylesheet\" href=\"{css_rel}\"></head>"
        f"<body><main><h1>{esc_title}</h1>{body_html}</main></body></html>"
    )
    return doc, needed_assets


class WikiSyncCache:
    """SQLite cache enabling resumable full crawls and fast incremental updates."""

    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self.conn = sqlite3.connect(str(db_path))
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                k TEXT PRIMARY KEY,
                v TEXT
            );
            CREATE TABLE IF NOT EXISTS pages (
                pageid INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                path TEXT NOT NULL,
                lastrevid INTEGER NOT NULL DEFAULT 0,
                timestamp TEXT,
                categories TEXT DEFAULT '[]',
                is_redirect INTEGER NOT NULL DEFAULT 0,
                redirect_target TEXT,
                included INTEGER NOT NULL DEFAULT 1,
                html_gz BLOB
            );
            CREATE INDEX IF NOT EXISTS idx_pages_path ON pages(path);
            CREATE INDEX IF NOT EXISTS idx_pages_inc ON pages(included, is_redirect);
            CREATE TABLE IF NOT EXISTS assets (
                url TEXT PRIMARY KEY,
                path TEXT NOT NULL,
                mime TEXT NOT NULL,
                data BLOB NOT NULL
            );
            """
        )
        self.conn.commit()

    def get_meta(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self.conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)", (key, value))
        self.conn.commit()

    def existing_rev_map(self) -> Dict[int, Tuple[int, bool]]:
        rows = self.conn.execute("SELECT pageid, lastrevid, html_gz IS NOT NULL FROM pages").fetchall()
        return {r[0]: (r[1], bool(r[2])) for r in rows}

    def upsert_page_meta(self, rows: List[Tuple[int, str, str, int, str, str, int, Optional[str], int]]) -> None:
        self.conn.executemany(
            """
            INSERT INTO pages(pageid, title, path, lastrevid, timestamp, categories, is_redirect, redirect_target, included)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(pageid) DO UPDATE SET
                title=excluded.title,
                path=excluded.path,
                lastrevid=excluded.lastrevid,
                timestamp=excluded.timestamp,
                categories=excluded.categories,
                is_redirect=excluded.is_redirect,
                redirect_target=excluded.redirect_target,
                included=excluded.included,
                html_gz=CASE WHEN pages.lastrevid != excluded.lastrevid THEN NULL ELSE pages.html_gz END
            """,
            rows,
        )
        self.conn.commit()

    def update_html_batch(self, items: List[Tuple[bytes, int]]) -> None:
        self.conn.executemany("UPDATE pages SET html_gz=? WHERE pageid=?", items)
        self.conn.commit()

    def prune_missing_pages(self, live_pageids: Set[int]) -> int:
        existing = {r[0] for r in self.conn.execute("SELECT pageid FROM pages").fetchall()}
        gone = list(existing - live_pageids)
        for i in range(0, len(gone), 500):
            chunk = gone[i:i + 500]
            placeholders = ",".join("?" * len(chunk))
            self.conn.execute(f"DELETE FROM pages WHERE pageid IN ({placeholders})", chunk)
        if gone:
            self.conn.commit()
        return len(gone)

    def delete_by_titles(self, titles: List[str]) -> None:
        for t in titles:
            self.conn.execute("DELETE FROM pages WHERE title=?", (t,))
        if titles:
            self.conn.commit()

    def pending_parse_pages(self) -> List[Tuple[int, str]]:
        return self.conn.execute(
            "SELECT pageid, title FROM pages WHERE included=1 AND is_redirect=0 AND html_gz IS NULL ORDER BY pageid"
        ).fetchall()

    def counts(self) -> Dict[str, int]:
        art = self.conn.execute("SELECT COUNT(*) FROM pages WHERE included=1 AND is_redirect=0 AND html_gz IS NOT NULL").fetchone()[0]
        red = self.conn.execute("SELECT COUNT(*) FROM pages WHERE included=1 AND is_redirect=1").fetchone()[0]
        skip = self.conn.execute("SELECT COUNT(*) FROM pages WHERE included=0").fetchone()[0]
        pend = self.conn.execute("SELECT COUNT(*) FROM pages WHERE included=1 AND is_redirect=0 AND html_gz IS NULL").fetchone()[0]
        ast = self.conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
        return {"articles": art, "redirects": red, "skipped": skip, "pending": pend, "assets": ast}

    def close(self) -> None:
        self.conn.close()


def _api_get_sync(session: requests.Session, api_url: str, params: Dict[str, Any]) -> Dict[str, Any]:
    for attempt in range(5):
        resp = session.get(api_url, params=params, timeout=30)
        if resp.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(2 ** attempt, 16))
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return {}


def _enumerate_nonredirects(session: requests.Session, spec: WikiSpec, log: Callable[[str], None]) -> Tuple[List[Tuple], Set[int]]:
    params: Dict[str, Any] = {
        "action": "query",
        "generator": "allpages",
        "gapnamespace": 0,
        "gapfilterredir": "nonredirects",
        "gaplimit": 50,
        "prop": "info|categories",
        "cllimit": "max",
        "format": "json",
    }
    rows: List[Tuple] = []
    live_ids: Set[int] = set()
    batch_n = 0
    while True:
        data = _api_get_sync(session, spec.api_url, params)
        for pid_str, p in data.get("query", {}).get("pages", {}).items():
            pid = int(pid_str)
            if pid <= 0:
                continue
            title = p["title"]
            cats = [c["title"].removeprefix("Category:") for c in p.get("categories", [])]
            inc = 1 if is_page_included(spec, cats) else 0
            rows.append((
                pid,
                title,
                title_to_path(title),
                int(p.get("lastrevid", 0)),
                p.get("touched", ""),
                json.dumps(cats, ensure_ascii=False),
                0,
                None,
                inc,
            ))
            live_ids.add(pid)
        batch_n += 1
        if batch_n % 50 == 0:
            log(f"  [{spec.key}] indexed {len(rows):,} articles...")
        if "continue" not in data:
            break
        params.update(data["continue"])
    return rows, live_ids


def _enumerate_redirects(session: requests.Session, spec: WikiSpec, log: Callable[[str], None]) -> Tuple[List[Tuple], Set[int]]:
    params: Dict[str, Any] = {
        "action": "query",
        "list": "allpages",
        "apnamespace": 0,
        "apfilterredir": "redirects",
        "aplimit": 500,
        "format": "json",
    }
    all_redirs: List[Tuple[int, str]] = []
    while True:
        data = _api_get_sync(session, spec.api_url, params)
        for item in data.get("query", {}).get("allpages", []):
            all_redirs.append((int(item["pageid"]), item["title"]))
        if "continue" not in data:
            break
        params.update(data["continue"])

    rows: List[Tuple] = []
    live_ids: Set[int] = set()
    for i in range(0, len(all_redirs), 50):
        chunk = all_redirs[i:i + 50]
        titles_str = "|".join(t for _, t in chunk)
        data = _api_get_sync(session, spec.api_url, {
            "action": "query",
            "titles": titles_str,
            "redirects": 1,
            "prop": "info",
            "format": "json",
        })
        q = data.get("query", {})
        norm_map = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir_map = {r["from"]: r["to"] for r in q.get("redirects", [])}
        for pid, title in chunk:
            canon = norm_map.get(title, title)
            target = redir_map.get(canon)
            hops = 0
            while target in redir_map and hops < 5:
                target = redir_map[target]
                hops += 1
            if not target:
                continue
            rows.append((pid, title, title_to_path(title), 1, "", "[]", 1, target, 1))
            live_ids.add(pid)
    if rows:
        log(f"  [{spec.key}] indexed {len(rows):,} redirects.")
    return rows, live_ids


async def _fetch_parse_async(
    spec: WikiSpec,
    pending: List[Tuple[int, str]],
    cache: WikiSyncCache,
    workers: int,
    log: Callable[[str], None],
) -> Tuple[int, int]:
    if not pending:
        return 0, 0
    conn = aiohttp.TCPConnector(limit=workers)
    headers = {"User-Agent": USER_AGENT}
    sem = asyncio.Semaphore(workers)
    buf: List[Tuple[bytes, int]] = []
    done = 0
    errors = 0
    t0 = time.time()

    async with aiohttp.ClientSession(connector=conn, headers=headers) as client:
        async def one(pid: int, title: str) -> None:
            nonlocal done, errors
            params = {
                "action": "parse",
                "page": title,
                "prop": "text",
                "disableeditsection": 1,
                "format": "json",
            }
            async with sem:
                for attempt in range(5):
                    try:
                        async with client.get(spec.api_url, params=params, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                            if resp.status in (429, 500, 502, 503, 504):
                                await asyncio.sleep(min(2 ** attempt, 16))
                                continue
                            if resp.status != 200:
                                errors += 1
                                return
                            data = await resp.json()
                            parse_obj = data.get("parse")
                            if not parse_obj or "text" not in parse_obj:
                                errors += 1
                                return
                            raw_html = parse_obj["text"].get("*", "")
                            buf.append((zlib.compress(raw_html.encode("utf-8"), 6), pid))
                            done += 1
                            if len(buf) >= 100:
                                flush = buf[:]
                                buf.clear()
                                cache.update_html_batch(flush)
                            if done % 500 == 0:
                                dt = max(0.1, time.time() - t0)
                                rate = done / dt
                                rem_min = (len(pending) - done - errors) / max(0.1, rate) / 60.0
                                log(f"  [{spec.key}] parsed {done:,}/{len(pending):,} ({rate:.1f} pg/s, ~{rem_min:.1f}m left, errs={errors})")
                            return
                    except Exception:
                        await asyncio.sleep(min(2 ** attempt, 10))
                errors += 1

        await asyncio.gather(*[one(pid, title) for pid, title in pending])
        if buf:
            cache.update_html_batch(buf)
            buf.clear()
    return done, errors


async def _fetch_assets_async(
    urls: List[str],
    cache: WikiSyncCache,
    workers: int,
    log: Callable[[str], None],
) -> None:
    if not urls:
        return
    conn = aiohttp.TCPConnector(limit=workers)
    sem = asyncio.Semaphore(workers)
    buf: List[Tuple[str, str, str, bytes]] = []
    done = 0

    async with aiohttp.ClientSession(connector=conn, headers={"User-Agent": USER_AGENT}) as client:
        async def one(url: str) -> None:
            nonlocal done
            canon = _strip_cb_query(url)
            apath = _asset_path_for_url(canon)
            async with sem:
                for attempt in range(4):
                    try:
                        async with client.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                            if resp.status in (429, 500, 502, 503, 504):
                                await asyncio.sleep(min(2 ** attempt, 8))
                                continue
                            if resp.status != 200:
                                return
                            mime = resp.headers.get("Content-Type", "image/png").split(";")[0].strip()
                            blob = await resp.read()
                            buf.append((canon, apath, mime, blob))
                            done += 1
                            if len(buf) >= 50:
                                cache.conn.executemany(
                                    "INSERT OR REPLACE INTO assets(url, path, mime, data) VALUES(?, ?, ?, ?)",
                                    buf,
                                )
                                cache.conn.commit()
                                buf.clear()
                            if done % 250 == 0:
                                log(f"  [assets] downloaded {done:,}/{len(urls):,} images...")
                            return
                    except Exception:
                        await asyncio.sleep(1)

        await asyncio.gather(*[one(u) for u in urls])
        if buf:
            cache.conn.executemany(
                "INSERT OR REPLACE INTO assets(url, path, mime, data) VALUES(?, ?, ?, ?)",
                buf,
            )
            cache.conn.commit()


def _try_incremental_rc(
    session: requests.Session,
    spec: WikiSpec,
    cache: WikiSyncCache,
    since_ts: str,
    log: Callable[[str], None],
) -> Optional[Tuple[int, int]]:
    """Queries MediaWiki recentchanges since last sync. Returns None if window expired."""
    params: Dict[str, Any] = {
        "action": "query",
        "list": "recentchanges",
        "rcnamespace": 0,
        "rcstart": since_ts,
        "rcdir": "newer",
        "rclimit": 500,
        "rcprop": "title|ids|timestamp|loginfo",
        "format": "json",
    }
    changed_titles: Set[str] = set()
    deleted_titles: List[str] = []
    latest_ts = since_ts
    rc_count = 0

    while True:
        data = _api_get_sync(session, spec.api_url, params)
        if "error" in data:
            return None
        events = data.get("query", {}).get("recentchanges", [])
        rc_count += len(events)
        for ev in events:
            ts = ev.get("timestamp", "")
            if ts > latest_ts:
                latest_ts = ts
            title = ev.get("title")
            if not title:
                continue
            if ev.get("type") == "log" and ev.get("logaction") in ("delete", "move"):
                deleted_titles.append(title)
                if ev.get("logaction") == "move":
                    target = (ev.get("logparams") or {}).get("target_title")
                    if target:
                        changed_titles.add(target)
            else:
                changed_titles.add(title)
        if "continue" not in data:
            break
        params.update(data["continue"])

    # If oldest event is far newer than since_ts or rc hit retention cap, verify via full scan if >30d old
    try:
        dt_since = datetime.fromisoformat(since_ts.replace("Z", "+00:00"))
        if (datetime.now(timezone.utc) - dt_since).days > 28:
            return None
    except Exception:
        return None

    if deleted_titles:
        cache.delete_by_titles(deleted_titles)

    titles_list = sorted(changed_titles)
    rows: List[Tuple] = []
    for i in range(0, len(titles_list), 50):
        chunk = titles_list[i:i + 50]
        res = _api_get_sync(session, spec.api_url, {
            "action": "query",
            "titles": "|".join(chunk),
            "prop": "info|categories",
            "cllimit": "max",
            "format": "json",
        })
        for pid_str, p in res.get("query", {}).get("pages", {}).items():
            pid = int(pid_str)
            if pid <= 0:
                continue
            t = p["title"]
            if "redirect" in p:
                rres = _api_get_sync(session, spec.api_url, {"action": "query", "titles": t, "redirects": 1, "format": "json"})
                rmap = {r["from"]: r["to"] for r in rres.get("query", {}).get("redirects", [])}
                target = rmap.get(t)
                if target:
                    rows.append((pid, t, title_to_path(t), int(p.get("lastrevid", 1)), p.get("touched", ""), "[]", 1, target, 1))
                continue
            cats = [c["title"].removeprefix("Category:") for c in p.get("categories", [])]
            inc = 1 if is_page_included(spec, cats) else 0
            rows.append((pid, t, title_to_path(t), int(p.get("lastrevid", 0)), p.get("touched", ""), json.dumps(cats, ensure_ascii=False), 0, None, inc))
    if rows:
        cache.upsert_page_meta(rows)
    cache.set_meta("last_rc_ts", latest_ts)
    log(f"  [{spec.key}] incremental check: {rc_count} rc events -> {len(rows)} changed/new pages, {len(deleted_titles)} deleted.")
    return len(rows), len(deleted_titles)


def pack_zim_from_cache(
    spec: WikiSpec,
    cache: WikiSyncCache,
    out_dir: Path,
    include_images: bool = False,
    workers: int = 16,
    keep_old: bool = False,
    log: Callable[[str], None] = print,
) -> Path:
    """Packs cached HTML/redirects/assets into a Kiwix-ready .zim archive."""
    out_dir.mkdir(parents=True, exist_ok=True)
    flavour = "maxi" if include_images else "nopic"
    date_tag = datetime.now(timezone.utc).strftime("%Y-%m")
    full_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    final_path = out_dir / f"{spec.prefix}_{flavour}_{date_tag}.zim"
    tmp_path = out_dir / f"{spec.prefix}_{flavour}_{date_tag}.zim.tmp"
    if tmp_path.exists():
        tmp_path.unlink()

    known_rows = cache.conn.execute("SELECT path, is_redirect, redirect_target FROM pages WHERE included=1").fetchall()
    known_paths: Set[str] = {r[0] for r in known_rows if r[1] == 0}
    for path, is_redir, target in known_rows:
        if is_redir == 1 and target and title_to_path(target) in known_paths:
            known_paths.add(path)

    asset_map: Dict[str, str] = {}
    if include_images:
        asset_map = {r[0]: r[1] for r in cache.conn.execute("SELECT url, path FROM assets").fetchall()}
        # First pass to discover any missing image URLs in HTML
        missing_urls: Dict[str, str] = {}
        cur = cache.conn.execute("SELECT html_gz FROM pages WHERE included=1 AND is_redirect=0 AND html_gz IS NOT NULL")
        for (hgz,) in cur:
            soup = bs4.BeautifulSoup(zlib.decompress(hgz).decode("utf-8", "ignore"), "html.parser")
            for img in soup.find_all("img"):
                u = _extract_img_url(img)
                if u:
                    c = _strip_cb_query(u)
                    if c not in asset_map and c not in missing_urls:
                        missing_urls[c] = u
        if missing_urls:
            log(f"  [{spec.key}] downloading {len(missing_urls):,} new images...")
            asyncio.run(_fetch_assets_async(list(missing_urls.values()), cache, workers, log))
            asset_map = {r[0]: r[1] for r in cache.conn.execute("SELECT url, path FROM assets").fetchall()}

    log(f"  [{spec.key}] packing ZIM -> {final_path.name}...")
    creator = Creator(tmp_path)
    creator.config_compression(Compression.zstd)
    creator.config_indexing(True, "eng")
    creator.config_nbworkers(4)

    added_articles: Set[str] = set()
    sample_links: List[Tuple[str, str]] = []

    with creator:
        creator.add_metadata("Title", spec.title)
        creator.add_metadata("Description", spec.description)
        creator.add_metadata("Language", "eng")
        creator.add_metadata("Creator", "Fandom Wiki Contributors")
        creator.add_metadata("Publisher", "SerenityPC")
        creator.add_metadata("Date", full_date)
        creator.add_metadata("Name", spec.name)
        creator.add_metadata("Flavour", flavour)
        creator.add_metadata("Source", spec.host)
        creator.add_metadata("Scraper", "fandom_zim_sync 1.0")
        pic_tag = "_pictures:yes" if include_images else "_pictures:no"
        creator.add_metadata("Tags", f"{spec.tags};{pic_tag};_videos:no;_details:yes;_ftindex:yes")
        creator.add_illustration(_fallback_png_48(), 48)

        creator.add_item(WikiZimItem("-/style.css", "style.css", "text/css", OFFLINE_CSS, front_article=False))

        if include_images:
            for _, apath, mime, blob in cache.conn.execute("SELECT url, path, mime, data FROM assets"):
                if apath not in added_articles:
                    creator.add_item(WikiZimItem(apath, apath, mime, blob, front_article=False, compress=False))
                    added_articles.add(apath)

        cur = cache.conn.execute(
            "SELECT title, path, html_gz FROM pages WHERE included=1 AND is_redirect=0 AND html_gz IS NOT NULL ORDER BY title"
        )
        packed_n = 0
        for title, path, hgz in cur:
            if path in added_articles:
                continue
            raw_html = zlib.decompress(hgz).decode("utf-8", "ignore")
            doc_html, _ = _clean_article_html(raw_html, title, path, spec.host, known_paths, include_images, asset_map)
            creator.add_item(WikiZimItem(path, title, "text/html", doc_html, front_article=True))
            added_articles.add(path)
            packed_n += 1
            if packed_n % 5000 == 0:
                log(f"  [{spec.key}] packed {packed_n:,} articles...")
            if len(sample_links) < 120:
                sample_links.append((title, path))

        redir_cur = cache.conn.execute("SELECT title, path, redirect_target FROM pages WHERE included=1 AND is_redirect=1")
        redir_count = 0
        for title, path, target in redir_cur:
            if not target or path in added_articles:
                continue
            target_path = title_to_path(target)
            if target_path in added_articles:
                creator.add_redirection(path, title, target_path, {Hint.FRONT_ARTICLE: 0})
                added_articles.add(path)
                redir_count += 1

        # Main landing page
        links_html = "".join(f'<li><a href="{html_lib.escape(p)}">{html_lib.escape(t)}</a></li>' for t, p in sample_links)
        main_html = (
            f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{html_lib.escape(spec.title)}</title>"
            f"<link rel=\"stylesheet\" href=\"-/style.css\"></head><body><main>"
            f"<h1>{html_lib.escape(spec.title)}</h1>"
            f"<p class=\"zim-meta\">Source: {spec.host} | Synced: {full_date} | "
            f"Articles: {len(added_articles) - redir_count:,} | Redirects: {redir_count:,} | Flavour: {flavour}</p>"
            f"<p>Use Kiwix search to jump to any page, or browse initial entries below:</p>"
            f"<ul>{links_html}</ul></main></body></html>"
        )
        creator.add_item(WikiZimItem("mainPage", spec.title, "text/html", main_html, front_article=False))
        creator.set_mainpath("mainPage")

    # Verify archive before replacing any previous ZIM
    arch = Archive(str(tmp_path))
    _ = arch.article_count
    del arch

    os.replace(tmp_path, final_path)
    for sidecar in out_dir.glob(f"{tmp_path.name}_*"):
        try:
            if sidecar.is_dir():
                shutil.rmtree(sidecar, ignore_errors=True)
            else:
                sidecar.unlink()
        except Exception:
            pass
    cache.set_meta("last_packed_flavour", flavour)
    cache.set_meta("last_packed_file", final_path.name)

    if not keep_old:
        for old in out_dir.glob(f"{spec.prefix}_*.zim"):
            if old.name != final_path.name:
                try:
                    old.unlink()
                except Exception:
                    pass
    return final_path


def sync_wiki(
    key: str,
    out_dir: Optional[str] = None,
    include_images: bool = False,
    workers: int = 16,
    force_full: bool = False,
    force_pack: bool = False,
    max_pages: Optional[int] = None,
    keep_old: bool = False,
    log: Callable[[str], None] = print,
) -> Dict[str, Any]:
    """Synchronizes one Fandom wiki incrementally (or full on first run) and builds its .zim."""
    if key not in WIKI_SPECS:
        raise ValueError(f"Unknown wiki key '{key}'. Expected one of: {', '.join(WIKI_SPECS)}")
    spec = WIKI_SPECS[key]
    zim_dir = resolve_zim_dir(out_dir)
    cache = WikiSyncCache(zim_dir / ".wiki_sync_cache" / f"{spec.key}.sqlite")
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    try:
        log(f"[*] Syncing {spec.title} ({spec.host})...")
        sync_start_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        last_full = cache.get_meta("last_full_ts")
        last_rc = cache.get_meta("last_rc_ts")

        did_incremental = False
        changed_count = 0
        if last_full and last_rc and not force_full:
            inc_res = _try_incremental_rc(session, spec, cache, last_rc, log)
            if inc_res is not None:
                did_incremental = True
                changed_count = inc_res[0] + inc_res[1]

        if not did_incremental:
            log(f"  [{spec.key}] enumerating live pages & categories...")
            art_rows, art_ids = _enumerate_nonredirects(session, spec, log)
            red_rows, red_ids = _enumerate_redirects(session, spec, log)
            cache.upsert_page_meta(art_rows + red_rows)
            pruned = cache.prune_missing_pages(art_ids | red_ids)
            if pruned:
                log(f"  [{spec.key}] pruned {pruned} deleted pages.")
            cache.set_meta("last_full_ts", sync_start_ts)
            cache.set_meta("last_rc_ts", sync_start_ts)
            changed_count = len(art_rows)

        pending = cache.pending_parse_pages()
        if max_pages is not None and max_pages > 0:
            pending = pending[:max_pages]

        parsed_ok = parsed_err = 0
        if pending:
            log(f"  [{spec.key}] fetching rendered HTML for {len(pending):,} pages (workers={workers})...")
            parsed_ok, parsed_err = asyncio.run(_fetch_parse_async(spec, pending, cache, workers, log))

        flavour = "maxi" if include_images else "nopic"
        last_file = cache.get_meta("last_packed_file", "")
        needs_pack = (
            force_pack
            or parsed_ok > 0
            or changed_count > 0
            or cache.get_meta("last_packed_flavour") != flavour
            or not (last_file and (zim_dir / last_file).exists())
        )
        zim_path = zim_dir / last_file if last_file else None
        if needs_pack:
            zim_path = pack_zim_from_cache(spec, cache, zim_dir, include_images=include_images, workers=workers, keep_old=keep_old, log=log)
        else:
            log(f"  [{spec.key}] already up-to-date ({last_file}).")

        stats = cache.counts()
        log(f"[+] {spec.key} ready: {zim_path} | articles={stats['articles']:,}, redirects={stats['redirects']:,}, pending={stats['pending']:,}, skipped={stats['skipped']:,}")
        return {"key": key, "zim_path": str(zim_path), "parsed": parsed_ok, "errors": parsed_err, **stats}
    finally:
        session.close()
        cache.close()


def sync_all(keys: Optional[List[str]] = None, **kwargs: Any) -> List[Dict[str, Any]]:
    targets = keys or list(WIKI_SPECS.keys())
    return [sync_wiki(k, **kwargs) for k in targets]


def print_status(out_dir: Optional[str] = None) -> None:
    zim_dir = resolve_zim_dir(out_dir)
    print(f"ZIM Directory: {zim_dir}")
    for key, spec in WIKI_SPECS.items():
        db = zim_dir / ".wiki_sync_cache" / f"{key}.sqlite"
        zims = sorted(zim_dir.glob(f"{spec.prefix}_*.zim"))
        zim_info = f"{zims[-1].name} ({zims[-1].stat().st_size / (1024 * 1024):.1f} MB)" if zims else "missing"
        if db.exists():
            c = WikiSyncCache(db)
            st = c.counts()
            rc = c.get_meta("last_rc_ts", "never")
            c.close()
            print(f"  - {key:7s}: {zim_info} | cached={st['articles']:,} redir={st['redirects']:,} pending={st['pending']:,} skipped={st['skipped']:,} | last_sync={rc}")
        else:
            print(f"  - {key:7s}: {zim_info} | cache=none")


def main() -> None:
    parser = argparse.ArgumentParser(description="Intuitive MediaWiki api.php -> ZIM builder/updater for Genshin, No Man's Sky, and Division 2.")
    parser.add_argument("targets", nargs="*", help="Optional action (update|status|pack) and/or wiki keys (genshin, nms, div2). Default: update all.")
    parser.add_argument("--out-dir", default=None, help="Output ZIM directory (defaults to station_config.json directories.zim_dir).")
    parser.add_argument("--images", action="store_true", help="Include wiki images (_maxi_ build instead of _nopic_).")
    parser.add_argument("--workers", type=int, default=16, help="Concurrent HTTP requests (default: 16).")
    parser.add_argument("--full", action="store_true", help="Force full page inventory diff instead of recentchanges.")
    parser.add_argument("--force-pack", action="store_true", help="Rebuild .zim even if 0 pages changed.")
    parser.add_argument("--max-pages", type=int, default=None, help="Limit newly parsed pages per run (for testing/staged sync).")
    parser.add_argument("--keep-old", action="store_true", help="Keep superseded dated .zim files.")
    args = parser.parse_args()

    raw_targets = list(args.targets)
    action = "update"
    if raw_targets and raw_targets[0] in ("update", "status", "pack"):
        action = raw_targets.pop(0)
    unknown = [w for w in raw_targets if w not in WIKI_SPECS]
    if unknown:
        parser.error(f"Unknown wiki key(s): {', '.join(unknown)}. Valid keys: {', '.join(WIKI_SPECS)}")
    keys = raw_targets or list(WIKI_SPECS.keys())

    if action == "status":
        print_status(args.out_dir)
        return
    if action == "pack":
        zim_dir = resolve_zim_dir(args.out_dir)
        for k in keys:
            c = WikiSyncCache(zim_dir / ".wiki_sync_cache" / f"{k}.sqlite")
            try:
                p = pack_zim_from_cache(WIKI_SPECS[k], c, zim_dir, include_images=args.images, workers=args.workers, keep_old=args.keep_old)
                print(f"[+] Packed {p}")
            finally:
                c.close()
        return
    sync_all(
        keys,
        out_dir=args.out_dir,
        include_images=args.images,
        workers=args.workers,
        force_full=args.full,
        force_pack=args.force_pack,
        max_pages=args.max_pages,
        keep_old=args.keep_old,
    )


if __name__ == "__main__":
    main()
