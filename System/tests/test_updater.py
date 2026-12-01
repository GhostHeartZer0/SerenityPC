"""Tests for Tools/updater.py version scanning and onedir/standalone updates."""

import zipfile
from pathlib import Path

import pytest

from Tools.updater import compare_versions, detect_layout, export_filtered_zip, run_update, scan_version


def _write(path: Path, text: str = "x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_version_scanning_and_compare(tmp_path: Path):
    standalone = tmp_path / "repo"
    _write(standalone / "main.py", "print('hi')")
    _write(standalone / "CHANGELOG.md", "## Current Version:\n\n### Version 1.9.0\n- init\n")
    assert detect_layout(standalone) == "standalone"
    assert scan_version(standalone) == ("1.9.0", "CHANGELOG.md")

    onedir = tmp_path / "dist"
    (onedir / "_internal").mkdir(parents=True)
    _write(onedir / "SerenityPC Legacy v1.8.0.exe", "bin")
    assert detect_layout(onedir) == "onedir"
    assert scan_version(onedir) == ("1.8.0", "SerenityPC Legacy v1.8.0.exe")

    assert compare_versions("1.9.0", "1.8.0") == 1
    assert compare_versions("2.0.0-alpha", "2.0.0") == -1
    assert compare_versions("v1.9.0", "1.9.0") == 0


def test_standalone_to_standalone_preserves_user_data_and_filters(tmp_path: Path):
    src = tmp_path / "src"
    _write(src / "main.py", "v2")
    _write(src / "CHANGELOG.md", "### Version 1.9.1 (Release)\n")
    _write(src / "System" / "tool_registry.py", "new_tool")
    _write(src / "System" / "config.json", '{"secret": "dev"}')
    _write(src / ".git" / "HEAD", "ref")
    _write(src / ".env", "API_KEY=dev")
    _write(src / "wheels" / "pkg.whl", "whl")

    dst = tmp_path / "dst"
    _write(dst / "main.py", "v1")
    _write(dst / "CHANGELOG.md", "### Version 1.9.0 (Release)\n")
    _write(dst / "System" / "config.json", '{"user": "friend"}')
    _write(dst / "Users" / "Default" / "vault.db", "keep")
    _write(dst / ".env", "FRIEND_ENV=1")

    res = run_update(src, dst)
    assert res["applied"] is True
    assert (dst / "main.py").read_text(encoding="utf-8") == "v2"
    assert (dst / "System" / "tool_registry.py").read_text(encoding="utf-8") == "new_tool"
    assert (dst / "System" / "config.json").read_text(encoding="utf-8") == '{"user": "friend"}'
    assert (dst / "Users" / "Default" / "vault.db").read_text(encoding="utf-8") == "keep"
    assert (dst / ".env").read_text(encoding="utf-8") == "FRIEND_ENV=1"
    assert not (dst / ".git").exists()
    assert not (dst / "wheels").exists()


def test_onedir_to_onedir_and_zip_source(tmp_path: Path):
    src_dir = tmp_path / "pkg" / "SerenityPC Legacy v1.9.0"
    _write(src_dir / "SerenityPC Legacy v1.9.0.exe", "new_exe")
    _write(src_dir / "_internal" / "base_library.zip", "new_lib")
    _write(src_dir / "System" / "config.json", "default_cfg")

    zip_path = tmp_path / "release.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for p in src_dir.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(tmp_path / "pkg"))

    dst = tmp_path / "install"
    _write(dst / "SerenityPC Legacy v1.8.0.exe", "old_exe")
    _write(dst / "_internal" / "base_library.zip", "old_lib")
    _write(dst / "System" / "config.json", "user_cfg")
    _write(dst / "Models" / "gemma.gguf", "weights")

    res = run_update(zip_path, dst)
    assert res["applied"] is True
    assert not (dst / "SerenityPC Legacy v1.8.0.exe").exists()
    assert (dst / "SerenityPC Legacy v1.9.0.exe").read_text(encoding="utf-8") == "new_exe"
    assert (dst / "_internal" / "base_library.zip").read_text(encoding="utf-8") == "new_lib"
    assert (dst / "System" / "config.json").read_text(encoding="utf-8") == "user_cfg"
    assert (dst / "Models" / "gemma.gguf").read_text(encoding="utf-8") == "weights"


def test_standalone_to_onedir_warns_and_patches_assets(tmp_path: Path):
    src = tmp_path / "repo"
    _write(src / "main.py", "updated_main")
    _write(src / "CHANGELOG.md", "### Version 1.9.1 (Release)\n")
    _write(src / "System" / "tool_registry.py", "updated_tool")

    dst = tmp_path / "onedir"
    _write(dst / "SerenityPC Legacy v1.9.0.exe", "exe")
    _write(dst / "_internal" / "System" / "tool_registry.py", "old_tool")

    res = run_update(src, dst)
    assert res["applied"] is True
    assert (dst / "_internal" / "System" / "tool_registry.py").read_text(encoding="utf-8") == "updated_tool"
    assert (dst / "System" / "tool_registry.py").read_text(encoding="utf-8") == "updated_tool"
    assert any("main.py" in w for w in res["warnings"])


def test_downgrade_blocked_and_dry_run_safe(tmp_path: Path):
    src = tmp_path / "src"
    _write(src / "main.py", "old")
    _write(src / "CHANGELOG.md", "### Version 1.8.0 (Release)\n")

    dst = tmp_path / "dst"
    _write(dst / "main.py", "new")
    _write(dst / "CHANGELOG.md", "### Version 1.9.0 (Release)\n")

    with pytest.raises(ValueError, match="newer than source"):
        run_update(src, dst)

    dry = run_update(src, dst, force=True, dry_run=True)
    assert dry["applied"] is False
    assert (dst / "main.py").read_text(encoding="utf-8") == "new"


def test_export_filtered_zip_includes_wheels_and_excludes_secrets(tmp_path: Path):
    src = tmp_path / "SerenityPC Local Legacy"
    _write(src / "main.py", "app")
    _write(src / "setup.py", "setup")
    _write(src / "wheels" / "llama.whl", "whl")
    _write(src / ".env", "SECRET")
    _write(src / "System" / "config.json", "cfg")

    out_zip = tmp_path / "drive_bundle.zip"
    count = export_filtered_zip(src, out_zip, include_wheels=True)
    assert count == 3
    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())
    assert "SerenityPC Local Legacy/main.py" in names
    assert "SerenityPC Local Legacy/setup.py" in names
    assert "SerenityPC Local Legacy/wheels/llama.whl" in names
    assert "SerenityPC Local Legacy/.env" not in names
    assert "SerenityPC Local Legacy/System/config.json" not in names


def test_update_preserves_bundled_python_and_cuda(tmp_path: Path):
    src = tmp_path / "src"
    _write(src / "main.py", "new_main")
    _write(src / "CHANGELOG.md", "### Version 1.9.1 (Release)\n")
    _write(src / "python" / "python.exe", "new_py")
    _write(src / "Misc" / "CUDA" / "cudart64_12.dll", "new_dll")

    dst = tmp_path / "dst"
    _write(dst / "main.py", "old_main")
    _write(dst / "CHANGELOG.md", "### Version 1.9.0 (Release)\n")
    _write(dst / "python" / "python.exe", "keep_py")
    _write(dst / "Misc" / "CUDA" / "cudart64_12.dll", "keep_dll")

    res = run_update(src, dst)
    assert res["applied"] is True
    assert (dst / "main.py").read_text(encoding="utf-8") == "new_main"
    assert (dst / "python" / "python.exe").read_text(encoding="utf-8") == "keep_py"
    assert (dst / "Misc" / "CUDA" / "cudart64_12.dll").read_text(encoding="utf-8") == "keep_dll"
