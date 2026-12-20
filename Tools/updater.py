"""SerenityPC Version Scanner & Updater for +internal (onedir) and standalone folders."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent

# Directories and files excluded when reading from a standalone/dev source repo
SOURCE_EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "env", "ENV", "__pycache__", ".pytest_cache",
    ".cache", ".tmp", "tmp", ".serenity_cache", "build", "dist", ".vscode",
    ".idea", ".vs", "Logs", "History", "Users", "Models", "scratch", "Misc",
    "benchmark_reports", "debate_reports", "temp_zip", ".agents",
    "unsloth_compiled_cache", ".cuda_cache", "test files",
}

SOURCE_EXCLUDE_FILES = {
    ".env", "desktop.ini", "Thumbs.db", "ehthumbs.db", ".DS_Store",
    "wringer_highscores.json", "Deep Cook Latest.txt", "Notepad.txt",
    "removedcode.txt", "build_log.txt", "build_log_utf8.txt", "stderr",
}

SOURCE_EXCLUDE_REL_PATHS = {
    "System/config.json",
    "System/rgb_state.json",
    "System/vault_state.json",
    "System/rlhf_logs.json",
    "System/dmn_backbone.json",
    "System/subagents.json",
    "System/trim_pending_queue.json",
    "System/trim_pending_queue.encz",
    "System/trim_oversight_state.json",
    "System/.pyre_configuration",
    "System/vault",
    "System/Logs",
    "Live/Logs",
    "Media/Generated",
}

SOURCE_EXCLUDE_EXTS = {
    ".pyc", ".pyo", ".pyd", ".log", ".db", ".sqlite", ".sqlite3",
    ".gguf", ".safetensors", ".bin", ".onnx", ".bak",
}

# Target paths that must NEVER be overwritten or deleted during an update
PRESERVED_REL_PATHS = {
    "Users", "History", "Logs", "Models", ".venv", ".env", ".cache", ".tmp",
    ".serenity_cache", "python", "Misc/CUDA", "Media/Generated", "System/Logs",
    "System/config.json", "System/rgb_state.json", "System/vault",
    "System/vault_state.json", "System/rlhf_logs.json", "System/dmn_backbone.json",
    "System/subagents.json", "System/trim_pending_queue.json", "System/trim_pending_queue.encz",
    "System/trim_oversight_state.json", "backups",
}

PRESERVED_EXTS = {".db", ".sqlite", ".sqlite3", ".env", ".key", ".pem", ".encz"}

EXE_VERSION_RE = re.compile(r"SerenityPC(?:\s+Legacy)?\s+v?(\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?)\.exe$", re.IGNORECASE)
CHANGELOG_PATTERNS = [
    re.compile(r"##\s*Current Version:\s*\n+###\s*Version\s+([^\s\n]+)"),
    re.compile(r"^###\s*Version\s+([^\s\n]+)\s*\(Release\)", re.MULTILINE),
    re.compile(r"^###\s*Version\s+([^\s\n]+)", re.MULTILINE),
]


def parse_version_tuple(ver: Optional[str]) -> Tuple[int, int, int, int, str]:
    """Convert a version string like 'v1.9.0-beta' into a sortable tuple."""
    if not ver:
        return (0, 0, 0, -1, "")
    clean = ver.strip().lstrip("vV")
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-(.+))?$", clean)
    if not m:
        return (0, 0, 0, -1, clean)
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    suffix = m.group(4) or ""
    # Release (no suffix) sorts higher than pre-release (-alpha, -beta, etc.)
    is_release = 1 if not suffix else 0
    return (major, minor, patch, is_release, suffix.lower())


def compare_versions(a: Optional[str], b: Optional[str]) -> int:
    """Return -1 if a < b, 0 if a == b, 1 if a > b."""
    ta, tb = parse_version_tuple(a), parse_version_tuple(b)
    return (ta > tb) - (ta < tb)


def detect_layout(root: Path) -> str:
    """Detect whether root is 'onedir' (_internal), 'standalone' (main.py), or 'unknown'."""
    if not root.exists() or not root.is_dir():
        return "unknown"
    if (root / "_internal").is_dir():
        return "onedir"
    if (root / "main.py").is_file():
        return "standalone"
    return "unknown"


def scan_version(root: Path) -> Tuple[Optional[str], str]:
    """Scan a directory for its SerenityPC version and return (version, source_hint)."""
    if not root.exists():
        return None, "missing"

    # 1. Explicit manifest if present
    for manifest_name in ("version.json", "_internal/version.json"):
        mf = root / manifest_name
        if mf.is_file():
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                if data.get("version"):
                    return str(data["version"]).lstrip("vV"), manifest_name
            except Exception:
                pass

    # 2. PyInstaller exe name (e.g. SerenityPC Legacy v1.9.0.exe)
    for item in root.iterdir():
        if item.is_file() and item.suffix.lower() == ".exe":
            m = EXE_VERSION_RE.search(item.name)
            if m:
                return m.group(1), item.name

    # 3. CHANGELOG.md (root or _internal)
    for cl_name in ("CHANGELOG.md", "_internal/CHANGELOG.md"):
        cl = root / cl_name
        if cl.is_file():
            try:
                text = cl.read_text(encoding="utf-8", errors="ignore")
                for pat in CHANGELOG_PATTERNS:
                    m = pat.search(text)
                    if m:
                        return m.group(1).strip().lstrip("vV"), cl_name
            except Exception:
                pass

    return None, "unknown"


def _norm_rel(rel: Path) -> str:
    return rel.as_posix()


def is_preserved_target(rel: Path) -> bool:
    """Return True if target relative path belongs to user/runtime state."""
    rel_str = _norm_rel(rel)
    for p in PRESERVED_REL_PATHS:
        if rel_str == p or rel_str.startswith(p + "/"):
            return True
    if rel.suffix.lower() in PRESERVED_EXTS or rel_str.endswith(".p2p.bak"):
        return True
    return False


def is_excluded_source(rel: Path, include_wheels: bool = False) -> bool:
    """Return True if source relative path should be filtered out of standalone updates."""
    parts = rel.parts
    if any(part in SOURCE_EXCLUDE_DIRS for part in parts):
        return True
    if not include_wheels and parts and parts[0] == "wheels":
        return True
    if rel.name in SOURCE_EXCLUDE_FILES or rel.name.startswith("crash_"):
        return True
    rel_str = _norm_rel(rel)
    for p in SOURCE_EXCLUDE_REL_PATHS:
        if rel_str == p or rel_str.startswith(p + "/"):
            return True
    if rel.suffix.lower() in SOURCE_EXCLUDE_EXTS or rel_str.endswith(".p2p.bak"):
        return True
    return False


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _files_differ(src: Path, dst: Path) -> bool:
    if not dst.exists():
        return True
    if src.stat().st_size != dst.stat().st_size:
        return True
    return _file_sha256(src) != _file_sha256(dst)


def _resolve_zip_root(tmp_dir: Path) -> Path:
    entries = [p for p in tmp_dir.iterdir() if p.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return tmp_dir


def _collect_standalone_ops(src_root: Path, dst_root: Path, include_wheels: bool) -> List[Tuple[Path, Path]]:
    ops: List[Tuple[Path, Path]] = []
    for cur_root, dirs, files in os.walk(src_root):
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(src_root)
        dirs[:] = [
            d for d in dirs
            if not is_excluded_source(rel_dir / d, include_wheels=include_wheels)
        ]
        for fname in files:
            rel = rel_dir / fname
            if is_excluded_source(rel, include_wheels=include_wheels):
                continue
            if is_preserved_target(rel) and (dst_root / rel).exists():
                continue
            src_file = src_root / rel
            dst_file = dst_root / rel
            if _files_differ(src_file, dst_file):
                ops.append((src_file, dst_file))
    return ops


def _collect_onedir_to_onedir_ops(src_root: Path, dst_root: Path) -> Tuple[List[Tuple[Path, Path]], List[Path]]:
    ops: List[Tuple[Path, Path]] = []
    stale_exes: List[Path] = []
    src_exes = {p.name for p in src_root.iterdir() if p.is_file() and EXE_VERSION_RE.search(p.name)}
    for p in dst_root.iterdir():
        if p.is_file() and EXE_VERSION_RE.search(p.name) and p.name not in src_exes:
            stale_exes.append(p)

    for cur_root, dirs, files in os.walk(src_root):
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(src_root)
        dirs[:] = [d for d in dirs if not is_preserved_target(rel_dir / d)]
        for fname in files:
            rel = rel_dir / fname
            if is_preserved_target(rel) and (dst_root / rel).exists():
                continue
            src_file = src_root / rel
            dst_file = dst_root / rel
            if _files_differ(src_file, dst_file):
                ops.append((src_file, dst_file))
    return ops, stale_exes


def _collect_standalone_to_onedir_ops(src_root: Path, dst_root: Path) -> Tuple[List[Tuple[Path, Path]], List[str]]:
    """Patch data/script assets inside an onedir install from a standalone repo."""
    ops: List[Tuple[Path, Path]] = []
    warnings: List[str] = []
    asset_dirs = ("System", "Media", "Docs", "Tools")
    asset_files = ("serenity_resources.py", "CHANGELOG.md")

    for dname in asset_dirs:
        src_dir = src_root / dname
        if not src_dir.is_dir():
            continue
        for cur_root, dirs, files in os.walk(src_dir):
            cur_path = Path(cur_root)
            rel_from_root = cur_path.relative_to(src_root)
            dirs[:] = [d for d in dirs if not is_excluded_source(rel_from_root / d)]
            for fname in files:
                rel = rel_from_root / fname
                if is_excluded_source(rel):
                    continue
                if is_preserved_target(rel):
                    continue
                src_file = src_root / rel
                for target_base in (dst_root, dst_root / "_internal"):
                    dst_file = target_base / rel
                    if _files_differ(src_file, dst_file):
                        ops.append((src_file, dst_file))

    for fname in asset_files:
        src_file = src_root / fname
        if src_file.is_file():
            for target_base in (dst_root, dst_root / "_internal"):
                dst_file = target_base / fname
                if _files_differ(src_file, dst_file):
                    ops.append((src_file, dst_file))

    if (src_root / "main.py").is_file():
        warnings.append("main.py / compiled PYZ in _internal cannot be updated from standalone source; rebuild onedir for main.py changes.")
    return ops, warnings


def _safe_extract_zip(
    zf: zipfile.ZipFile,
    dest_dir: Path,
    max_total_bytes: int = 2 * 1024 * 1024 * 1024,
) -> None:
    """Safely extract zip members, rejecting zip-slip, symlinks, and oversized payloads."""
    dest_real = dest_dir.resolve()
    total_bytes = 0
    for info in zf.infolist():
        name = info.filename
        if not name or name.startswith(("/", "\\")):
            raise ValueError(f"Unsafe zip member path (absolute): {name}")
        norm = name.replace("\\", "/")
        parts = [p for p in norm.split("/") if p]
        if any(p == ".." for p in parts) or (parts and ":" in parts[0]):
            raise ValueError(f"Unsafe zip member path (traversal/drive): {name}")
        unix_mode = (info.external_attr >> 16) & 0o170000
        if unix_mode == 0o120000:
            raise ValueError(f"Unsafe zip symlink rejected: {name}")
        total_bytes += max(0, int(info.file_size or 0))
        if total_bytes > max_total_bytes:
            raise ValueError("Zip archive exceeds maximum uncompressed size limit.")
        target = (dest_real / norm).resolve()
        if target != dest_real and dest_real not in target.parents:
            raise ValueError(f"Unsafe zip member escapes destination: {name}")
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info, "r") as src_f, open(target, "wb") as dst_f:
            shutil.copyfileobj(src_f, dst_f)


def run_update(
    source: Path,
    target: Path,
    mode: str = "auto",
    dry_run: bool = False,
    scan_only: bool = False,
    include_wheels: bool = False,
    run_setup: bool = False,
    force: bool = False,
    expected_sha256: str = "",
) -> Dict[str, object]:
    """Scan versions and apply update from source (dir/zip) to target (onedir/standalone)."""
    tmp_ctx = None
    try:
        if source.is_file() and source.suffix.lower() == ".zip":
            import hashlib
            sha_expected = (expected_sha256 or "").strip().lower()
            sidecar = Path(str(source) + ".sha256")
            if not sha_expected and sidecar.is_file():
                sha_expected = sidecar.read_text(encoding="utf-8").strip().split()[0].lower()
            if sha_expected:
                h = hashlib.sha256()
                with open(source, "rb") as zfp:
                    for chunk in iter(lambda: zfp.read(65536), b""):
                        h.update(chunk)
                if h.hexdigest().lower() != sha_expected:
                    raise ValueError(f"Archive SHA-256 mismatch for {source.name}")
            elif run_setup:
                raise ValueError("Refusing --setup on unverified zip archive without expected_sha256 or .sha256 sidecar.")
            tmp_ctx = tempfile.TemporaryDirectory(prefix="serenity_upd_")
            with zipfile.ZipFile(source, "r") as zf:
                _safe_extract_zip(zf, Path(tmp_ctx.name))
            src_root = _resolve_zip_root(Path(tmp_ctx.name))
        else:
            src_root = source

        src_layout = detect_layout(src_root)
        dst_layout = detect_layout(target) if mode == "auto" else mode
        if dst_layout == "unknown" and src_layout != "unknown":
            dst_layout = src_layout

        src_ver, src_hint = scan_version(src_root)
        dst_ver, dst_hint = scan_version(target)

        result: Dict[str, object] = {
            "source_root": str(src_root),
            "source_layout": src_layout,
            "source_version": src_ver,
            "source_hint": src_hint,
            "target_root": str(target),
            "target_layout": dst_layout,
            "target_version": dst_ver,
            "target_hint": dst_hint,
            "version_cmp": compare_versions(src_ver, dst_ver) if (src_ver and dst_ver) else None,
            "files_changed": 0,
            "warnings": [],
            "applied": False,
        }

        if scan_only:
            return result

        if src_layout == "unknown":
            raise ValueError(f"Unrecognized source layout at {src_root}")
        if dst_layout not in ("onedir", "standalone"):
            raise ValueError(f"Unrecognized target layout '{dst_layout}' at {target}")
        if src_layout == "onedir" and dst_layout == "standalone" and not force:
            raise ValueError("Cannot update standalone folder from compiled onedir bundle without --force.")

        if src_ver and dst_ver and compare_versions(src_ver, dst_ver) < 0 and not force:
            raise ValueError(f"Target version ({dst_ver}) is newer than source ({src_ver}). Pass --force to downgrade.")

        stale_exes: List[Path] = []
        warnings: List[str] = []
        if dst_layout == "standalone":
            ops = _collect_standalone_ops(src_root, target, include_wheels=include_wheels)
        elif src_layout == "onedir":
            ops, stale_exes = _collect_onedir_to_onedir_ops(src_root, target)
        else:
            ops, warnings = _collect_standalone_to_onedir_ops(src_root, target)

        req_changed = any(dst.name == "requirements.txt" for _, dst in ops)
        result["files_changed"] = len(ops)
        result["stale_exes"] = [str(p) for p in stale_exes]
        result["warnings"] = warnings
        result["requirements_changed"] = req_changed

        if dry_run:
            result["pending_files"] = [str(dst) for _, dst in ops]
            return result

        target.mkdir(parents=True, exist_ok=True)
        for src_file, dst_file in ops:
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)

        for old_exe in stale_exes:
            try:
                old_exe.unlink()
            except OSError as e:
                warnings.append(f"Could not remove old exe {old_exe.name}: {e}")

        if dst_layout == "standalone" and run_setup and (target / "setup.py").is_file():
            py_exe = target / ".venv" / "Scripts" / "python.exe"
            cmd = [str(py_exe if py_exe.is_file() else sys.executable), str(target / "setup.py")]
            subprocess.check_call(cmd, cwd=str(target))

        result["applied"] = True
        return result
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def export_filtered_zip(source: Path, out_zip: Path, include_wheels: bool = True) -> int:
    """Package filtered standalone repo (with wheels by default) into a Drive-ready .zip."""
    ops = _collect_standalone_ops(source, Path("__nonexistent_target__"), include_wheels=include_wheels)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    root_name = source.name
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src_file, _ in ops:
            arcname = Path(root_name) / src_file.relative_to(source)
            zf.write(src_file, arcname.as_posix())
    return len(ops)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="SerenityPC Version Scanner & Updater (+internal onedir / standalone)")
    parser.add_argument("--source", type=Path, default=REPO_ROOT, help="Source folder or .zip (default: current repo)")
    parser.add_argument("--target", type=Path, help="Target SerenityPC install folder")
    parser.add_argument("--export-zip", type=Path, help="Export filtered standalone bundle (+wheels) to .zip for Drive")
    parser.add_argument("--mode", choices=["auto", "onedir", "standalone"], default="auto", help="Target layout mode")
    parser.add_argument("--scan", action="store_true", help="Scan versions and layouts only")
    parser.add_argument("--dry-run", action="store_true", help="Show pending file updates without writing")
    parser.add_argument("--include-wheels", action="store_true", help="Include wheels/ when updating standalone")
    parser.add_argument("--no-wheels", action="store_true", help="Exclude wheels/ when using --export-zip")
    parser.add_argument("--setup", action="store_true", help="Run setup.py after standalone update")
    parser.add_argument("--force", action="store_true", help="Allow downgrade or cross-layout update")
    args = parser.parse_args(argv)

    if args.export_zip is not None:
        count = export_filtered_zip(args.source.resolve(), args.export_zip.resolve(), include_wheels=not args.no_wheels)
        print(f"[V] Exported {count} file(s) to {args.export_zip.resolve()}")
        return 0

    target = args.target
    if target is None:
        raw = input("Target SerenityPC folder path: ").strip().strip('"')
        if not raw:
            print("[!] No target path provided.")
            return 1
        target = Path(raw)

    try:
        res = run_update(
            source=args.source.resolve(),
            target=target.resolve(),
            mode=args.mode,
            dry_run=args.dry_run,
            scan_only=args.scan,
            include_wheels=args.include_wheels,
            run_setup=args.setup,
            force=args.force,
        )
    except Exception as e:
        print(f"[X] Update failed: {e}")
        return 1

    print(f"Source: {res['source_layout']} | v{res['source_version'] or '?'} ({res['source_hint']})")
    print(f"Target: {res['target_layout']} | v{res['target_version'] or '?'} ({res['target_hint']})")
    for w in res.get("warnings", []):
        print(f"[!] {w}")
    if args.scan:
        return 0
    if args.dry_run:
        print(f"[DRY-RUN] {res['files_changed']} file(s) would update.")
        return 0
    print(f"[V] Updated {res['files_changed']} file(s).")
    if res.get("requirements_changed") and not args.setup and res["target_layout"] == "standalone":
        print("[*] requirements.txt changed. Run setup.py or pass --setup to sync .venv.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
