import os
import sys
import struct
import zlib
import bz2
import lzma
import html
import re
from pathlib import Path
from typing import List, Dict, Any, Optional, Generator

try:
    from compression import zstd as _stdlib_zstd
except ImportError:
    _stdlib_zstd = None
try:
    import zstandard as _zstd_pkg
except ImportError:
    _zstd_pkg = None

class ZimArchiveReader:
    """
    Zero-dependency pure Python reader for .zim archives (Kiwix / openZIM format).
    Reads header, mime types, url pointers, directory entries, and decompresses articles.
    """
    ZIM_MAGIC = 0x044D495A  # 'ZIM\x04' in little-endian

    def __init__(self, zim_path: str):
        self.zim_path = str(Path(zim_path).resolve())
        if not os.path.exists(self.zim_path):
            raise FileNotFoundError(f"ZIM archive not found: {self.zim_path}")
        self._f = open(self.zim_path, "rb")
        self._read_header()

    def _read_header(self):
        self._f.seek(0)
        hdr = self._f.read(80)
        if len(hdr) < 80:
            raise ValueError("Invalid ZIM file: header too short")
        (
            magic,
            major_ver,
            minor_ver,
            self.uuid,
            self.article_count,
            self.cluster_count,
            self.url_ptr_pos,
            self.title_ptr_pos,
            self.cluster_ptr_pos,
            self.mime_list_pos,
            self.checksum_pos,
            self.main_page,
            self.layout_page,
        ) = struct.unpack("<IHH16sIIQQQQQII", hdr[:80])

        if magic != self.ZIM_MAGIC:
            raise ValueError(f"Not a valid ZIM file (magic mismatch: {hex(magic)})")

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "path": self.zim_path,
            "filename": os.path.basename(self.zim_path),
            "article_count": self.article_count,
            "cluster_count": self.cluster_count,
            "file_size_mb": round(os.path.getsize(self.zim_path) / (1024 * 1024), 2),
        }

    def close(self):
        if self._f and not self._f.closed:
            self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


class KiwixZimHarvester:
    """
    Extracts text snippets, technical articles, and QA seeds from Kiwix .zim files
    under S:/Wikiwiki or user-specified directories without internet access.
    """
    def __init__(self, zim_root: Optional[str] = None):
        self.zim_root = zim_root or "S:/Wikiwiki"

    def list_available_zims(self) -> List[Dict[str, Any]]:
        res = []
        p = Path(self.zim_root)
        if not p.exists():
            return res
        for f in p.glob("*.zim"):
            res.append({
                "path": str(f.resolve()),
                "filename": f.name,
                "size_mb": round(f.stat().st_size / (1024 * 1024), 2)
            })
        return res

    @staticmethod
    def clean_html_to_markdown(html_content: str) -> str:
        """Lightweight HTML stripper converting paragraphs, headers, and code to clean text."""
        if not html_content:
            return ""
        text = re.sub(r'(?is)<(script|style|head|nav|svg).*?</\1>', ' ', html_content)
        text = re.sub(r'(?i)<br\s*/?>', '\n', text)
        text = re.sub(r'(?i)</p>', '\n\n', text)
        text = re.sub(r'(?i)</h[1-6]>', '\n\n', text)
        text = re.sub(r'(?i)</li>', '\n', text)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = html.unescape(text)
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
        text = re.sub(r'[ \t]+', ' ', text)
        text = re.sub(r'\n\s*\n+', '\n\n', text)
        return text.strip()

    @staticmethod
    def _is_readable_prose(text: str) -> bool:
        if not text or len(text) < 80:
            return False
        low = text.lower()
        code_noise = ("!function(", "function(", "var ", "window.", "document.", "mathjax.hub", "font-family:", "border-radius:", "@media ", "license", "jdenticon", "typeof ")
        if any(tok in low for tok in code_noise):
            return False
        total = len(text)
        alnum_space = sum(1 for c in text if c.isalnum() or c in " .,;:'\"-?!()\n")
        if (alnum_space / total) < 0.84:
            return False
        words = re.findall(r'[A-Za-z]{2,}', text)
        return len(words) >= 14

    @staticmethod
    def _decompress_cluster(comp_type: int, comp_data: bytes) -> bytes:
        if comp_type in (0, 1):
            return comp_data
        if comp_type == 2:
            return zlib.decompress(comp_data)
        if comp_type == 3:
            return bz2.decompress(comp_data)
        if comp_type == 4:
            return lzma.decompress(comp_data)
        if comp_type == 5:
            if _stdlib_zstd is not None:
                return _stdlib_zstd.decompress(comp_data)
            if _zstd_pkg is not None:
                return _zstd_pkg.ZstdDecompressor().decompress(comp_data)
            raise RuntimeError("zstd cluster encountered but no zstd decoder is available")
        raise ValueError(f"Unsupported ZIM cluster compression type: {comp_type}")

    def harvest_text_samples(self, zim_path: str, max_samples: int = 50, min_len: int = 150, offset_phase: int = 0) -> List[Dict[str, Any]]:
        """Harvests clean, decompressed article text chunks from a ZIM archive."""
        samples: List[Dict[str, Any]] = []
        try:
            with ZimArchiveReader(zim_path) as zr:
                cc = zr.cluster_count
                if cc <= 0:
                    return samples
                f = zr._f
                # Sample enough strided clusters to reach compressed text clusters in image-heavy maxi ZIMs
                n_clusters = min(cc, max(32, max_samples * 4))
                step = max(1, cc // n_clusters)
                start = (offset_phase % step) if step > 1 else 0
                cluster_indices = list(range(start, cc, step))[:n_clusters]

                for c_idx in cluster_indices:
                    if len(samples) >= max_samples:
                        break
                    f.seek(zr.cluster_ptr_pos + 8 * c_idx)
                    p0 = struct.unpack("<Q", f.read(8))[0]
                    if c_idx + 1 < cc:
                        p1 = struct.unpack("<Q", f.read(8))[0]
                    else:
                        f.seek(0, os.SEEK_END)
                        p1 = f.tell()
                    if p1 <= p0 + 1 or (p1 - p0) > 64 * 1024 * 1024:
                        continue

                    f.seek(p0)
                    cinfo = f.read(1)[0]
                    comp_data = f.read(p1 - p0 - 1)
                    try:
                        raw = self._decompress_cluster(cinfo & 0x0F, comp_data)
                    except Exception:
                        continue

                    extended = bool(cinfo & 0x10)
                    sz = 8 if extended else 4
                    fmt = "<Q" if extended else "<I"
                    if len(raw) < sz * 2:
                        continue
                    off0 = struct.unpack(fmt, raw[:sz])[0]
                    n_offs = off0 // sz
                    if n_offs < 2 or off0 > len(raw):
                        continue
                    offs = struct.unpack("<" + ("Q" if extended else "I") * n_offs, raw[:off0])

                    for i in range(len(offs) - 1):
                        if len(samples) >= max_samples:
                            break
                        blob = raw[offs[i]:offs[i + 1]]
                        if len(blob) < min_len or len(blob) > 512_000:
                            continue
                        low_b = blob[:512].lower()
                        if b"<html" not in low_b and b"<!doctype" not in low_b and b"<p>" not in blob:
                            continue
                        decoded = blob.decode("utf-8", errors="ignore")
                        p_matches = re.findall(r"(?is)<p[^>]*>(.*?)</p>", decoded)
                        if p_matches:
                            cleaned = self.clean_html_to_markdown("\n\n".join(p_matches))
                        else:
                            cleaned = self.clean_html_to_markdown(decoded)
                        paras = [p.strip() for p in cleaned.split("\n\n") if len(p.strip()) >= min_len and self._is_readable_prose(p.strip())]
                        if not paras:
                            continue
                        excerpt = "\n\n".join(paras[:3])[:1800]
                        samples.append({
                            "source_zim": os.path.basename(zim_path),
                            "offset": p0,
                            "content": excerpt,
                        })
        except Exception as e:
            print(f"[-] Zim harvest error ({zim_path}): {e}")
        return samples

