#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SerenityPC Local Legacy - fresh-clone one-shot setup (older / pre-AVX2 systems).

Usage:
    python setup.py                 # interactive (or auto when non-tty)
    python setup.py --yes           # fully non-interactive (CI / run.bat)
    python setup.py --yes --cpu     # force pre-AVX2-safe CPU engine
    python setup.py --yes --cuda    # prefer CUDA 12 engine (driver >= R525 required)
    python setup.py --yes --pre-avx2   # force legacy-safe source build flags

Pre-AVX2 note: wheels shipped with older SerenityPC installs were compiled with
GGML_NATIVE=ON / GGML_AVX2=ON / GGML_BMI2=ON and crash pre-Haswell CPUs
(Sandy/Ivy Bridge, Nehalem, Core 2, Bulldozer) with 0xC000001D. This setup scans
local wheels for AVX/VEX code and, when building from source, uses an explicit
SSE4.2-only baseline (GGML_NATIVE=OFF, AVX/AVX2/AVX512/FMA/F16C/BMI2 off).

Stdlib only - no third-party imports may be added to this file.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
CACHE_DIR = ROOT / ".cache"
MIN_PY = (3, 10)
IS_WIN = os.name == "nt"

# Explicit legacy-safe CPU baseline: SSE4.2 only, no AVX/AVX2/AVX512/FMA/F16C/BMI2.
LEGACY_SAFE_CMAKE_FLAGS = (
    "-DGGML_NATIVE=OFF -DGGML_AVX=OFF -DGGML_AVX2=OFF -DGGML_AVX512=OFF "
    "-DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_BMI2=OFF -DGGML_SSE42=ON"
)
# Legacy NVIDIA floor: Maxwell GM20x (GTX 9xx) through Ampere; CUDA 12 only.
LEGACY_CUDA_ARCHS = "50;52;61;75;86"
MIN_CUDA_DRIVER = 12000  # R525+


# helpers

def log(msg: str) -> None:
    print(f"[SETUP] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[SETUP][!] {msg}", flush=True)


def die(msg: str) -> None:
    print(f"[SETUP][X] {msg}", flush=True)


def venv_python(venv_dir: Path) -> Path:
    if IS_WIN:
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def in_venv() -> bool:
    return sys.prefix != sys.base_prefix


def parse_args(argv):
    p = argparse.ArgumentParser(description="SerenityPC Local Legacy setup")
    p.add_argument("--yes", action="store_true", help="non-interactive; accept defaults")
    p.add_argument("--cpu", action="store_true", help="force CPU engine (pre-AVX2-safe build)")
    p.add_argument("--cuda", action="store_true", help="prefer CUDA 12 engine (needs driver >= R525)")
    p.add_argument("--pre-avx2", action="store_true",
                   help="force legacy-safe source build even when newer wheels are available")
    p.add_argument("--engine", choices=["auto", "local", "source", "pypi", "skip"],
                   default="auto", help="inference engine source (default: auto)")
    p.add_argument("--force-engine", action="store_true",
                   help="reinstall/replace llama-cpp-python even if already installed and working")
    p.add_argument("--upgrade-tools", action="store_true",
                   help="force upgrade of pip, wheel, and setuptools")
    p.add_argument("--no-shortcuts", action="store_true", help="skip desktop shortcut creation")
    p.add_argument("--no-venv", action="store_true", help="use the current interpreter; do not create .venv")
    p.add_argument("--no-pause", action="store_true", help="never wait for keypress on failure")
    p.add_argument("--_in_venv", action="store_true", help=argparse.SUPPRESS)
    return p.parse_args(argv)


def run(cmd, env=None):
    log("$ " + " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], env=env)


# venv bootstrap & relocation repair

def _format_shebang(py_exe: Path) -> bytes:
    s = str(py_exe)
    if any(ch.isspace() for ch in s):
        return f'#!"{s}"\n'.encode("utf-8")
    return f"#!{s}\n".encode("utf-8")


def repair_venv(venv_dir: Path) -> None:
    """Repair pyvenv.cfg, activate scripts, and .exe launcher shebangs after a folder move."""
    if not venv_dir.is_dir():
        return
    scripts_dir = venv_dir / ("Scripts" if IS_WIN else "bin")
    py_exe = venv_python(venv_dir)
    if not py_exe.exists():
        return

    cfg = venv_dir / "pyvenv.cfg"
    if cfg.is_file():
        try:
            lines = cfg.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            exe_val = ""
            for ln in lines:
                if ln.lower().startswith("executable"):
                    exe_val = ln.split("=", 1)[1].strip()
                    break
            new_lines = []
            changed = False
            for ln in lines:
                if ln.lower().startswith("command") and "=" in ln:
                    eol = "\r\n" if ln.endswith("\r\n") else ("\n" if ln.endswith("\n") else "")
                    base_exe = exe_val or "python"
                    desired = f"command = {base_exe} -m venv {venv_dir}{eol}"
                    if ln != desired:
                        new_lines.append(desired)
                        changed = True
                        continue
                new_lines.append(ln)
            if changed:
                cfg.write_text("".join(new_lines), encoding="utf-8")
                log(f"Repaired relocated pyvenv.cfg -> {venv_dir}")
        except Exception as exc:
            warn(f"Could not inspect/repair pyvenv.cfg: {exc}")

    venv_str = str(venv_dir)
    if scripts_dir.is_dir():
        for fn in ("activate", "activate.bat", "activate.fish"):
            f = scripts_dir / fn
            if not f.is_file():
                continue
            try:
                txt = f.read_bytes().decode("utf-8", errors="replace")
                new_txt = txt
                if fn == "activate":
                    new_txt = re.sub(
                        r"VIRTUAL_ENV=\$\(cygpath '[^']*'\)",
                        lambda _m: f"VIRTUAL_ENV=$(cygpath '{venv_str}')",
                        new_txt,
                    )
                    new_txt = re.sub(
                        r"^export VIRTUAL_ENV=.*$",
                        lambda _m: f"export VIRTUAL_ENV='{venv_str}'",
                        new_txt,
                        flags=re.MULTILINE,
                    )
                elif fn == "activate.bat":
                    new_txt = re.sub(
                        r'^set\s+"?VIRTUAL_ENV=[^"\r\n]*"?',
                        lambda _m: f'set "VIRTUAL_ENV={venv_str}"',
                        new_txt,
                        flags=re.MULTILINE | re.IGNORECASE,
                    )
                elif fn == "activate.fish":
                    new_txt = re.sub(
                        r"^set -gx VIRTUAL_ENV\s+'[^']*'",
                        lambda _m: f"set -gx VIRTUAL_ENV '{venv_str}'",
                        new_txt,
                        flags=re.MULTILINE,
                    )
                if new_txt != txt:
                    f.write_bytes(new_txt.encode("utf-8"))
                    log(f"Repaired relocated {fn} -> {venv_dir}")
            except Exception as exc:
                warn(f"Could not repair {fn}: {exc}")

    if IS_WIN and scripts_dir.is_dir():
        repaired_exes = 0
        pyw_exe = scripts_dir / "pythonw.exe"
        for exe in scripts_dir.glob("*.exe"):
            low = exe.name.lower()
            if low in ("python.exe", "pythonw.exe", "python3.exe") or low.startswith(("python3.", "venvlauncher", "venvwlauncher")):
                continue
            try:
                data = exe.read_bytes()
                pk = data.find(b"PK\x03\x04")
                if pk <= 0:
                    continue
                idx = data.rfind(b"#!", 0, pk)
                if idx == -1:
                    continue
                old_sb = data[idx:pk]
                target = pyw_exe if (b"pythonw.exe" in old_sb.lower() and pyw_exe.exists()) else py_exe
                new_sb = _format_shebang(target)
                if old_sb != new_sb:
                    exe.write_bytes(data[:idx] + new_sb + data[pk:])
                    repaired_exes += 1
            except Exception as exc:
                warn(f"Could not repair launcher {exe.name}: {exc}")
        if repaired_exes:
            log(f"Repaired {repaired_exes} relocated script launcher(s) in {scripts_dir}")


def ensure_venv(args) -> int:
    if args.no_venv or in_venv():
        if in_venv():
            repair_venv(Path(sys.prefix))
        return 0
    if not VENV_DIR.exists():
        log(f"Creating virtual environment: {VENV_DIR}")
        rc = run([sys.executable, "-m", "venv", str(VENV_DIR)]).returncode
        if rc != 0:
            die(f"Failed to create virtual environment (exit {rc}).")
            return rc
    else:
        repair_venv(VENV_DIR)
    py = venv_python(VENV_DIR)
    if not py.exists():
        die(f"Virtual environment python not found at {py}. Delete .venv and retry.")
        return 1
    env = dict(os.environ)
    env["PYTHONNOUSERSITE"] = "1"
    env["VIRTUAL_ENV"] = str(VENV_DIR)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    fwd = [a for a in sys.argv[1:] if a != "--_in_venv"]
    log(f"Re-running setup inside {VENV_DIR} ...")
    rc = subprocess.run([str(py), str(ROOT / "setup.py"), *fwd, "--_in_venv"], env=env).returncode
    if rc != 0:
        die(f"Setup failed inside venv (exit {rc}).")
    return rc


def check_python() -> int:
    if sys.version_info < MIN_PY:
        die(f"Python {MIN_PY[0]}.{MIN_PY[1]}+ required (found {sys.version.split()[0]}).")
        return 1
    return 0


# pip helpers

def pip_env() -> dict:
    env = dict(os.environ)
    env["PYTHONNOUSERSITE"] = "1"
    env["PIP_CACHE_DIR"] = str(CACHE_DIR / "pip")
    env["CUDA_CACHE_PATH"] = str(CACHE_DIR / "cuda")
    env["TRITON_CACHE_DIR"] = str(CACHE_DIR / "triton")
    env["TORCH_EXTENSIONS_DIR"] = str(CACHE_DIR / "torch_extensions")
    return env


def pip_install(py: Path, *target, extra_env=None, optional=False) -> bool:
    cmd = [py, "-m", "pip", "install", *target]
    env = pip_env()
    if extra_env:
        env.update(extra_env)
    rc = run(cmd, env=env).returncode
    if rc != 0 and optional:
        warn(f"Optional install step failed (exit {rc}); continuing.")
        return False
    return rc == 0


# hardware detection

def cuda_driver_version() -> int:
    """CUDA driver API version via cuDriverGetVersion (0 = unavailable/failed)."""
    if not IS_WIN:
        return 0
    try:
        dll = ctypes.WinDLL("nvcuda.dll")
        ver = ctypes.c_int(0)
        if dll.cuDriverGetVersion(ctypes.byref(ver)) == 0:
            return int(ver.value)
    except Exception:
        pass
    return 0


def detect_gpu():
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False, None
    try:
        out = subprocess.run(
            [smi, "--query-gpu=compute_cap", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=20,
        )
        caps = [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
        if not caps:
            return True, None
        cap = max(int(round(float(c.replace(".", "")))) for c in caps if c.replace(".", "").isdigit())
        return True, cap
    except Exception:
        return True, None


def find_cuda_root():
    root = os.environ.get("CUDA_PATH") or os.environ.get("CUDA_HOME")
    if root and Path(root).exists():
        return str(Path(root))
    if IS_WIN:
        base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA GPU Computing Toolkit" / "CUDA"
        if base.is_dir():
            v12 = sorted((d for d in base.iterdir() if d.name.lower().startswith("v12")), reverse=True)
            if v12:
                return str(v12[0])
            versions = sorted((d for d in base.iterdir() if d.name.lower().startswith("v")), reverse=True)
            if versions:
                return str(versions[0])
    return None


def cuda_major(cuda_root) -> int:
    if not cuda_root:
        return 0
    for part in Path(cuda_root).name.replace("v", "").split("."):
        if part.isdigit():
            return int(part)
    return 0


def wheel_contains_avx(whl_path: Path):
    """Heuristic AVX/VEX scan of ggml-cpu.dll / llama.dll inside a wheel.

    Returns True (AVX2 code found), False (clean), or None (could not scan).
    Pre-Haswell CPUs raise 0xC000001D Illegal Instruction on such wheels.
    """
    try:
        with zipfile.ZipFile(whl_path) as z:
            for name in z.namelist():
                base = os.path.basename(name).lower()
                if base in ("ggml-cpu.dll", "llama.dll"):
                    data = z.read(name)
                    vzeroupper = data.count(b"\xc5\xf8")
                    vex2 = data.count(b"\xc4\xe2")
                    vex3 = data.count(b"\xc4\xe3")
                    if vzeroupper > 64 or vex2 > 64 or vex3 > 64:
                        return True
        return False
    except Exception:
        return None


# engine install

def find_local_wheels():
    wheels = []
    for d in (ROOT / "wheels", ROOT / "wheels" / "cpu", ROOT / "dist"):
        if d.is_dir():
            wheels.extend(sorted(d.glob("llama_cpp_python-*.whl")))
    return wheels


def find_engine_source():
    for cand in (ROOT / "llama-cpp-python-src", ROOT / "llama-cpp-python-src" / "llama-cpp-python-src"):
        if (cand / "pyproject.toml").exists() and (cand / "llama_cpp").is_dir():
            return cand
    return None


def install_from_release_manifest(py: Path) -> bool:
    manifest_path = ROOT / "System" / "engine_release.json"
    if not manifest_path.exists():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        url = str(manifest.get("url") or "").strip()
        sha256 = str(manifest.get("sha256") or "").strip().lower()
        if not url.startswith("https://") or not sha256:
            warn("Release manifest missing HTTPS url or sha256; refusing unverified engine download.")
            return False
        import urllib.request
        dest_dir = CACHE_DIR / "engine"
        dest_dir.mkdir(parents=True, exist_ok=True)
        fname = os.path.join(str(dest_dir), os.path.basename(url.split("?")[0]) or "engine.whl")
        if not Path(fname).exists():
            log(f"Downloading engine wheel: {url}")
            urllib.request.urlretrieve(url, fname)
        digest = hashlib.sha256(Path(fname).read_bytes()).hexdigest()
        if digest != sha256:
            warn("Engine wheel SHA-256 mismatch - refusing to install; delete the cached file and retry.")
            return False
        return pip_install(py, fname)
    except Exception as exc:
        warn(f"Release-manifest engine install failed: {exc}")
        return False


def _cuda_maj_min(cuda_root):
    if not cuda_root:
        return (0, 0)
    import re
    m = re.search(r"v?(\d+)\.(\d+)", Path(cuda_root).name)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    maj = cuda_major(cuda_root)
    return (maj, 0) if maj else (0, 0)


def _download_wheel(url: str, fname: Path) -> bool:
    import urllib.request
    fname.parent.mkdir(parents=True, exist_ok=True)
    if not fname.exists():
        log(f"Downloading wheelhouse asset: {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "SerenitySetup"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(fname, "wb") as out:
            shutil.copyfileobj(resp, out)
    return fname.exists()


def _pick_release_asset(releases, tag_re, py_tag: str, plat_tag: str, score_fn):
    import re
    candidates = []
    for rel in releases:
        tag = rel.get("tag_name") or ""
        m = re.search(tag_re, tag, re.IGNORECASE)
        if not m:
            continue
        score = score_fn(m)
        if score is None:
            continue
        for asset in rel.get("assets", []):
            name = asset.get("name") or ""
            if not name.endswith(".whl") or plat_tag not in name:
                continue
            if f"-{py_tag}-" in name or "-py3-none-" in name:
                candidates.append((score, rel.get("published_at") or "", name, asset.get("browser_download_url") or ""))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _, _, name, url = candidates[0]
    return (name, url) if url else None


def install_from_wheelhouse(py: Path, args) -> bool:
    """Path B: install prebuilt community wheels (AVX-scanned for Legacy safety)."""
    if args.pre_avx2:
        return False
    import urllib.request
    py_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    plat_tag = "win_amd64" if IS_WIN else "linux_x86_64"
    plat_rx = "win" if IS_WIN else "linux"
    has_gpu, _ = detect_gpu()
    drv = cuda_driver_version() if has_gpu else 0
    cuda_root = find_cuda_root() if (has_gpu and not args.cpu and drv >= MIN_CUDA_DRIVER) else None
    det_cuda = _cuda_maj_min(cuda_root)

    # 1) CUDA wheel from JamePeng/llama-cpp-python GitHub Releases
    if has_gpu and not args.cpu and drv >= MIN_CUDA_DRIVER and (det_cuda[0] >= 12 or args.cuda):
        try:
            req = urllib.request.Request(
                "https://api.github.com/repos/JamePeng/llama-cpp-python/releases?per_page=30",
                headers={"User-Agent": "SerenitySetup"},
            )
            releases = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))

            def _cu_score(m):
                maj, minor = int(m.group(1)), int(m.group(2))
                if det_cuda[0] >= 12 and (maj, minor) > det_cuda:
                    return None
                return (maj, minor)

            picked = _pick_release_asset(
                releases, rf"-cu(\d{{2}})(\d)-{plat_rx}-", py_tag, plat_tag, _cu_score
            )
            if picked:
                name, url = picked
                whl = CACHE_DIR / "engine" / name
                if _download_wheel(url, whl):
                    if wheel_contains_avx(whl):
                        warn(f"Skipping {name}: contains AVX/AVX2 instructions (unsafe on pre-AVX2 CPUs).")
                    elif pip_install(py, str(whl), optional=True):
                        if verify_engine(py, require_gpu=True):
                            return True
                        run([py, "-m", "pip", "uninstall", "-y", "llama-cpp-python"])
        except Exception as exc:
            warn(f"JamePeng CUDA wheelhouse lookup skipped: {exc}")

    # 2) Vulkan wheel from abetlen/llama-cpp-python GitHub Releases
    if not args.cpu and not args.cuda:
        try:
            req = urllib.request.Request(
                "https://api.github.com/repos/abetlen/llama-cpp-python/releases?per_page=15",
                headers={"User-Agent": "SerenitySetup"},
            )
            releases = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
            picked = _pick_release_asset(
                releases, r"^v?(\d+)\.(\d+)\.(\d+)-vulkan$", py_tag,
                "win_amd64" if IS_WIN else "manylinux",
                lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3))),
            )
            if picked:
                name, url = picked
                whl = CACHE_DIR / "engine" / name
                if _download_wheel(url, whl):
                    if wheel_contains_avx(whl):
                        warn(f"Skipping {name}: contains AVX/AVX2 instructions (unsafe on pre-AVX2 CPUs).")
                    elif pip_install(py, str(whl), optional=True):
                        if verify_engine(py, require_gpu=True):
                            return True
                        run([py, "-m", "pip", "uninstall", "-y", "llama-cpp-python"])
        except Exception as exc:
            warn(f"abetlen Vulkan wheelhouse lookup skipped: {exc}")

    # 3) Prebuilt CPU wheel from abetlen index
    if not args.cuda:
        log("Trying prebuilt CPU wheelhouse (abetlen/whl/cpu)...")
        if pip_install(py, "llama-cpp-python", "--extra-index-url",
                       "https://abetlen.github.io/llama-cpp-python/whl/cpu", optional=True):
            if verify_engine(py):
                return True
            run([py, "-m", "pip", "uninstall", "-y", "llama-cpp-python"])
    return False


def inspect_engine(py: Path):
    """Return (ok, version, gpu_offload) for currently installed llama_cpp, or (False, '', False)."""
    code = (
        "import json, llama_cpp; "
        "ver = getattr(llama_cpp, '__version__', 'unknown'); "
        "fn = getattr(llama_cpp, 'llama_supports_gpu_offload', None); "
        "gpu = bool(fn()) if callable(fn) else False; "
        "print(json.dumps({'ver': str(ver), 'gpu': gpu}))"
    )
    try:
        out = subprocess.run([str(py), "-c", code], capture_output=True, text=True, timeout=120)
        if out.returncode != 0:
            return False, "", False
        for ln in reversed(out.stdout.splitlines()):
            ln = ln.strip()
            if ln.startswith("{") and ln.endswith("}"):
                info = json.loads(ln)
                return True, info.get("ver", "unknown"), bool(info.get("gpu", False))
        return True, "unknown", False
    except Exception:
        return False, "", False


def install_engine(py: Path, args) -> bool:
    if args.engine == "skip":
        warn("Engine install skipped (--engine skip). The app will not run without llama_cpp.")
        return True

    if not args.force_engine and not args.pre_avx2 and args.engine == "auto":
        ok, ver, has_gpu_offload = inspect_engine(py)
        if ok:
            has_gpu, _ = detect_gpu()
            drv = cuda_driver_version() if has_gpu else 0
            want_gpu = bool(has_gpu and not args.cpu and drv >= MIN_CUDA_DRIVER)
            if not want_gpu or has_gpu_offload:
                log(f"Keeping existing llama-cpp-python {ver} (gpu_offload={has_gpu_offload}; pass --force-engine to replace).")
                return True
            warn(f"Existing llama-cpp-python {ver} reports gpu_offload=False on a CUDA GPU; checking local/CUDA sources.")

    # 1) Local prebuilt wheels (AVX-scanned; legacy builds may be unsafe on old CPUs)
    if args.engine in ("auto", "local") and not args.pre_avx2:
        for whl in find_local_wheels():
            avx = wheel_contains_avx(whl)
            if avx:
                warn(f"{whl.name} contains AVX/AVX2/BMI2 machine code - it will CRASH "
                     f"(0xC000001D) on pre-Haswell CPUs. Skipping for legacy safety; "
                     f"build a pre-AVX2 engine from source (--engine source) or use a verified pre-AVX2 release wheel.")
                continue
            log(f"Installing local engine wheel: {whl.name}")
            if pip_install(py, str(whl), optional=True):
                return verify_engine(py)
            warn(f"{whl.name} is not compatible with this Python/platform; trying next source.")

    # 2) Pinned GitHub Release wheel (verified pre-AVX2 builds published there)
    if args.engine in ("auto", "local") and install_from_release_manifest(py):
        return verify_engine(py)

    # 3) Path B prebuilt community wheelhouses (skipped when --pre-avx2; AVX-scanned)
    if args.engine == "auto" and not args.pre_avx2 and install_from_wheelhouse(py, args):
        return True

    # 4) Source build (CPU: legacy-safe SSE4.2 baseline; CUDA: legacy arch list)
    if args.engine in ("auto", "source"):
        src = find_engine_source()
        if src:
            return build_from_source(py, args, src)
        if args.engine == "source":
            die("No llama-cpp-python source tree found (expected llama-cpp-python-src/).")
            return False

    # 5) PyPI fallback (runtime shims handle chat_template_kwargs + inkling2_loop)
    if args.engine in ("auto", "pypi"):
        ok, ver, _ = inspect_engine(py)
        if ok and not args.force_engine and args.engine == "auto":
            warn(f"Keeping existing llama-cpp-python {ver} rather than downgrading to PyPI CPU build.")
            return True
        warn("Falling back to PyPI llama-cpp-python (runtime Python shims active). On pre-Haswell CPUs, "
             "prefer a source build (--pre-avx2) or a verified pre-AVX2 release wheel.")
        if pip_install(py, "llama-cpp-python"):
            return verify_engine(py)

    die("Could not install llama-cpp-python from any source.")
    return False


def build_from_source(py: Path, args, src: Path) -> bool:
    has_gpu, cap = detect_gpu()
    drv = cuda_driver_version() if has_gpu else 0
    cuda_root = find_cuda_root() if (has_gpu and not args.cpu and drv >= MIN_CUDA_DRIVER) else None
    major = cuda_major(cuda_root)
    env_extra = {"FORCE_CMAKE": "1"}

    if cuda_root and major >= 12:
        archs = str(cap) if cap else LEGACY_CUDA_ARCHS
        # Never target architectures the installed CUDA toolkit dropped (CUDA 13 removed sm_50/61).
        if major >= 13:
            archs = ";".join(a for a in archs.split(";") if int(a) >= 70) or "80;86"
        cmake = (f"-DGGML_CUDA=ON -DGGML_CUDA_FA=ON -DGGML_CUDA_FA_ALL_QUANTS=ON "
                 f"-DCMAKE_CUDA_ARCHITECTURES={archs}")
        if IS_WIN:
            cmake += f' -T "cuda={cuda_root}"'
            env_extra["CUDA_PATH"] = cuda_root
            env_extra["CUDA_HOME"] = cuda_root
        log(f"Building CUDA engine from {src} (archs={archs}, CUDA {major}, driver {drv})")
        if pip_install(py, str(src), extra_env={**env_extra, "CMAKE_ARGS": cmake}, optional=True):
            return verify_engine(py)
        if not args.cuda:
            warn("CUDA build failed; falling back to legacy-safe CPU build.")
    else:
        if has_gpu and drv and drv < MIN_CUDA_DRIVER:
            warn(f"CUDA driver {drv} < {MIN_CUDA_DRIVER} (R525+) - using CPU engine.")
        log(f"Building pre-AVX2-safe CPU engine from {src}")
    if pip_install(py, str(src), extra_env={"CMAKE_ARGS": LEGACY_SAFE_CMAKE_FLAGS}, optional=True):
        return verify_engine(py)
    if not args.cuda:
        return False
    warn("CUDA engine build failed; installing PyPI CPU engine instead.")
    return pip_install(py, "llama-cpp-python") and verify_engine(py)


def verify_engine(py: Path, require_gpu: bool = False) -> bool:
    ok, ver, has_gpu = inspect_engine(py)
    if not ok:
        warn("llama_cpp import test failed.")
        return False
    if require_gpu and not has_gpu:
        warn(f"llama_cpp {ver} installed without GPU offload support (gpu_offload=False).")
        return False
    log(f"llama-cpp-python OK (version {ver}, gpu_offload={has_gpu}).")
    return True


# seeding

def seed_workspace() -> None:
    for rel in ("Logs", "History", "Models", "Users/Default", "System",
                ".cache/cuda", ".cache/triton", ".cache/torch_extensions", ".cache/pip"):
        (ROOT / rel).mkdir(parents=True, exist_ok=True)

    env_stub = ROOT / ".env"
    if not env_stub.exists():
        env_stub.write_text(
            "# SerenityPC Local Legacy environment stub.\n"
            "# Uncomment and fill in only if you use encrypted storage / PQC seed material.\n"
            "# PQC_SEED=\n"
            "# SERENITY_ENCRYPTED_STORAGE_KEY=\n",
            encoding="utf-8",
        )
        log("Created .env stub.")


def make_shortcuts(py: Path, args) -> None:
    if args.no_shortcuts or not IS_WIN:
        return
    script = ROOT / "System" / "shortcuts.py"
    if not script.exists():
        return
    try:
        rc = run([py, str(script)]).returncode
        if rc != 0:
            warn(f"Shortcut creation exited {rc} (non-fatal).")
    except Exception as exc:
        warn(f"Shortcut creation failed (non-fatal): {exc}")


# main

def _packaging_tools_healthy(py: Path) -> bool:
    code = (
        "import pip, wheel, setuptools; "
        "v = getattr(setuptools, '__version__', ''); "
        "assert v and not v.startswith('0.dev0')"
    )
    return subprocess.run([str(py), "-c", code], capture_output=True).returncode == 0


def main(argv) -> int:
    args = parse_args(argv)

    if not args._in_venv and not args.no_venv and not in_venv():
        return ensure_venv(args)
    if in_venv():
        repair_venv(Path(sys.prefix))

    if check_python() != 0:
        return 1

    py = Path(sys.executable)
    log(f"Python {sys.version.split()[0]} @ {py}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if args.upgrade_tools or not _packaging_tools_healthy(py):
        pip_install(py, "--upgrade", "pip", "wheel", "setuptools", optional=True)
        pip_install(py, "ninja", optional=True)

    req = ROOT / "requirements.txt"
    if req.exists():
        if not pip_install(py, "-r", str(req)):
            die("Core requirements install failed.")
            return 1
    else:
        warn("requirements.txt missing - skipping core dependency install.")

    if not args.yes and args.engine == "auto" and sys.stdin.isatty():
        choice = input("Engine install: [A]uto [L]ocal [S]ource [P]yPI? (default A): ").strip().lower()
        args.engine = {"a": "auto", "l": "local", "s": "source", "p": "pypi"}.get(choice, "auto")
    if args.engine == "skip":
        pass
    elif not install_engine(py, args):
        return 1

    seed_workspace()
    make_shortcuts(py, args)

    log("=" * 60)
    log("Setup complete.")
    log(f"  venv:   {VENV_DIR if VENV_DIR.exists() else '(current interpreter)'}")
    log("  launch: run.bat   (or: .venv\\Scripts\\python.exe main.py)")
    log("  models: drop .gguf files into the Models\\ folder")
    log("=" * 60)
    return 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    if code != 0 and sys.stdin.isatty() and "--no-pause" not in sys.argv:
        try:
            input("Setup failed - press Enter to close...")
        except Exception:
            pass
    sys.exit(code)