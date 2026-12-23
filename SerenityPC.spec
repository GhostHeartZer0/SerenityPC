# -*- mode: python ; coding: utf-8 -*-
import os
import re
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

app_version = "1.10.3"
changelog_path = os.path.join(os.path.dirname(os.path.abspath(SPEC)), "CHANGELOG.md") if 'SPEC' in globals() and SPEC else "CHANGELOG.md"
if os.path.exists(changelog_path):
    try:
        with open(changelog_path, "r", encoding="utf-8") as f:
            _cl_text = f.read()
            match = (
                re.search(r"##\s*Current Version:\s*\[?v?([^\s\]\n]+)\]?", _cl_text)
                or re.search(r"## Current Version:\s*\n+### Version\s+([^\s\n]+)", _cl_text)
                or re.search(r"^### Version\s+([^\s\n]+)\s*\(Release\)", _cl_text, re.MULTILINE)
            )
            if match:
                app_version = match.group(1).strip()
    except Exception:
        pass

exe_name = os.environ.get("APP_NAME") or f"SerenityPC Legacy v{app_version}"

def _collect_clean_system_datas():
    """Allowlist static code/assets under System/ and exclude live user DBs, keys, configs, and logs."""
    out = []
    skip_dirs = {"Media", "Logs", "vault", "research", "tests", "__pycache__"}
    allowed_exts = {".py", ".ico", ".png", ".svg", ".md", ".txt"}
    allowed_json = {"serenity_config.json", "subagents.json"}
    blocked_names = {
        "config.json", "vault_state.json", "rlhf_logs.json",
        "dmn_backbone.json", "rgb_state.json",
    }
    for root, dirs, files in os.walk("System"):
        dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
        for fname in files:
            low = fname.lower()
            if low in blocked_names or low.startswith(".env"):
                continue
            if low.endswith((".db", ".sqlite", ".sqlite3", ".dpapi", ".encz", ".bak", ".log", ".smp")):
                continue
            _, ext = os.path.splitext(low)
            if ext in allowed_exts or low in allowed_json:
                src = os.path.join(root, fname)
                out.append((src, os.path.relpath(root, ".")))
    return out


datas = [
    ('Media', 'Media'),
    ('Media', 'System/Media'),
    ('Docs', 'Docs'),
    ('Tools', 'Tools'),
    ('serenity_resources.py', '.'),
] + _collect_clean_system_datas()

if os.path.exists('Models/For More Models....txt'):
    datas.append(('Models/For More Models....txt', 'Models'))

# Collect llama_cpp data files excluding development-only static libraries (*.lib)
datas += [d for d in collect_data_files('llama_cpp') if not d[0].endswith('.lib')]
binaries = collect_dynamic_libs('llama_cpp')

# Add CUDA 12 toolkit DLL search paths if present
cuda_bin = r'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.6\bin'
if os.path.exists(cuda_bin):
    for dll in ['cudart64_12.dll', 'cublas64_12.dll', 'cublasLt64_12.dll']:
        dll_path = os.path.join(cuda_bin, dll)
        if os.path.exists(dll_path):
            binaries.append((dll_path, '.'))

a = Analysis(
    ['main.py'],
    pathex=['.', 'System', 'Tools'],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        'llama_cpp',
        'psutil',
        'pynvml',
        'PIL',
        'PIL.Image',
        'PIL.ImageTk',
        'numpy',
        'requests',
        'cryptography',
        'cryptography.hazmat.primitives.asymmetric.mlkem',
        'cryptography.hazmat.primitives.asymmetric.mldsa',
        'cryptography.hazmat.primitives.kdf.argon2',
        'sounddevice',
        'pyttsx3',
        'pystray',
        'uvicorn',
        'fastapi',
        'windnd',
        'cv2',
        'speech_recognition',
        'standard_aifc',
        'tkinter',
        'tkinter.ttk',
        'tkinter.filedialog',
        'tkinter.messagebox',
        'tkinter.scrolledtext',
        'tkinter.font',
        'tkinter.simpledialog',
        'System',
        'System.serenity_mail_courier',
        'System.serenity_p2p_ui_wiring',
        'System.orchestration_manager',
        'System.mtp_combo_scanner',
        'System.affect_engine',
        'System.semantic_vault',
        'System.thought_isolation',
        'System.tool_trace',
        'System.agentic_monitor',
        'System.gamerenity_router',
        'System.kiwix_search',
        'System.media_generator',
        'System.skills_registry',
        'sqlite3',
        '_sqlite3',
        '_cffi_backend',
        'System.serenity_utils',
        'System.kv_manager',
        'System.tool_registry',
        'System.autonomy_core',
        'System.autonomous_research_loop',
        'System.autonomy_ui_wiring',
        'System.settings_tabs',
        'System.modular_registry',
        'System.markdown_engine',
        'System.settings_ui',
        'System.vault_manager',
        'System.pqc_crypto',
        'pqc_crypto',
        'System.network_guard',
        'System.stt_manager',
        'System.vision_handler',
        'System.synthesis_handler',
        'System.settings_manager',
        'System.diffusion_wrapper',
        'System.gguf_draft_model',
        'System.tri_attention_core',
        'System.exact_circuit_sandbox_guard',
        'System.fluff_trimmer',
        'System.history_oversight',
        'System.system_prompt_editor',
        'System.expert_workflow',
        'System.budget_limits',
        'System.nvme_log_spool',
        'System.subagent_bus',
        'System.subagent_tool_center',
        'serenity_resources',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'torch',
        'torchvision',
        'torchaudio',
        'bitsandbytes',
        'triton',
        'benchmarks',
        'pytest',
        'unittest',
        'test',
        'IPython',
        'matplotlib',
        'scipy',
        'pandas',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

icon_path = 'System/serenity.ico' if os.path.exists('System/serenity.ico') else None

build_mode = os.environ.get("BUILD_MODE", "onedir").strip().lower()

if build_mode == "onefile":
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name=exe_name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=icon_path,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=exe_name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=icon_path,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name=exe_name,
    )
