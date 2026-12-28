import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from System.codebase_indexer import CodebaseIndexer
from System.tool_registry import GemmaToolRegistry


def test_excludes_bloat_dirs_and_binary_extensions(tmp_path):
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "a.py").write_text("def hidden(): pass\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "b.pyc").write_bytes(b"\x00\x01")
    (tmp_path / "Logs").mkdir()
    (tmp_path / "Logs" / "c.log").write_text("log\n", encoding="utf-8")
    (tmp_path / "Models").mkdir()
    (tmp_path / "Models" / "m.gguf").write_bytes(b"GGUF")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def visible():\n    return 1\n", encoding="utf-8")

    idx = CodebaseIndexer(tmp_path)
    stats = idx.refresh()
    assert stats["total"] == 1
    out = idx.map_codebase()
    assert "src/app.py" in out
    assert ".venv" not in out
    assert "__pycache__" not in out
    assert "Logs" not in out
    assert "Models" not in out


def test_extracts_py_md_ps1_json_symbols(tmp_path):
    (tmp_path / "mod.py").write_text(
        "class Engine:\n    def run(self):\n        pass\n\ndef helper():\n    return True\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# Main Title\n## Setup Steps\n", encoding="utf-8")
    (tmp_path / "launch.ps1").write_text("function Invoke-Run {\n    Write-Output 'ok'\n}\n", encoding="utf-8")
    (tmp_path / "cfg.json").write_text('{"alpha": 1, "beta": 2}\n', encoding="utf-8")

    idx = CodebaseIndexer(tmp_path)
    q_py = idx.map_codebase(query="Engine")
    assert "mod.py" in q_py and "class Engine:L1" in q_py and "method Engine.run:L2" in q_py

    q_md = idx.map_codebase(query="Setup Steps")
    assert "README.md" in q_md and "h2 Setup Steps:L2" in q_md

    q_ps = idx.map_codebase(query="Invoke-Run")
    assert "launch.ps1" in q_ps and "ps Invoke-Run:L1" in q_ps

    q_js = idx.map_codebase(query="alpha")
    assert "cfg.json" in q_js and "key alpha" in q_js


def test_incremental_refresh_and_deletion(tmp_path):
    f1 = tmp_path / "one.py"
    f2 = tmp_path / "two.py"
    f1.write_text("def a(): pass\n", encoding="utf-8")
    f2.write_text("def b(): pass\n", encoding="utf-8")

    idx = CodebaseIndexer(tmp_path)
    s1 = idx.refresh()
    assert s1["updated"] == 2 and s1["total"] == 2

    s2 = idx.refresh()
    assert s2["updated"] == 0 and s2["removed"] == 0

    time.sleep(0.02)
    f1.write_text("def a_updated():\n    return 42\n", encoding="utf-8")
    s3 = idx.refresh()
    assert s3["updated"] == 1
    assert "a_updated" in idx.map_codebase(query="a_updated")

    f2.unlink()
    s4 = idx.refresh()
    assert s4["removed"] == 1 and s4["total"] == 1
    assert "two.py" not in idx.map_codebase()


def test_depth_collapse_and_max_entries(tmp_path):
    deep = tmp_path / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (deep / "deep.py").write_text("def x(): pass\n", encoding="utf-8")

    idx = CodebaseIndexer(tmp_path)
    d1 = idx.map_codebase(depth=1)
    assert "[DIR]  a/ (1 files)" in d1
    assert "deep.py" not in d1

    d4 = idx.map_codebase(depth=4)
    assert "a/b/c/deep.py" in d4


def test_tool_registry_map_codebase_and_definitions(tmp_path):
    (tmp_path / "hello.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    fake_app = SimpleNamespace(
        config={"max_subagent_access_tier": 5, "offline_mode": True, "expanded_file_access": True},
        script_dir=str(tmp_path),
    )
    reg = GemmaToolRegistry(fake_app)

    res = reg.execute("map_codebase", {"query": "greet"})
    assert "hello.py" in res and "def greet:L1" in res

    defs_l6 = {d["function"]["name"] for d in reg.get_definitions(level=6)}
    assert "map_codebase" in defs_l6

    fake_app.config["cecilia_delegation_mode"] = "true_signal"
    defs_l7 = {d["function"]["name"] for d in reg.get_definitions(level=7, user_query="test")}
    assert "map_codebase" in defs_l7


def test_real_workspace_smoke():
    idx = CodebaseIndexer(ROOT)
    out = idx.map_codebase(query="run_with_otl_offload")
    assert "main.py" in out
    assert "run_with_otl_offload" in out
    assert ".venv/" not in out
    assert "Models/" not in out
