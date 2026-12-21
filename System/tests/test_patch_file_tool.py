# System/tests/test_patch_file_tool.py
"""Tests for patch_file tool, .py ast.parse syntax guard, and PTC parsing."""

import os
import shutil
import sys
import tempfile
import unittest

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
for cand in (CURRENT_DIR, os.path.dirname(CURRENT_DIR), os.path.dirname(os.path.dirname(CURRENT_DIR))):
    if cand and cand not in sys.path:
        sys.path.insert(0, cand)

from System.tool_registry import GemmaToolRegistry


class _DummyVaultManager:
    def is_lock_enabled(self) -> bool:
        return True

    def is_locked(self) -> bool:
        return False

    def get_profile_age_hours(self) -> float:
        return 100.0

    def has_full_repo_read_access(self, min_age_hours: float = 72.0) -> bool:
        return True


class _DummyApp:
    def __init__(self, script_dir: str):
        self.script_dir = script_dir
        self.config = {"offline_mode": True}
        self.vault_manager = _DummyVaultManager()


class TestPatchFileTool(unittest.TestCase):
    def setUp(self):
        repo_root = os.path.dirname(os.path.dirname(CURRENT_DIR))
        tmp_parent = os.path.join(repo_root, "tmp")
        os.makedirs(tmp_parent, exist_ok=True)
        self.tmp_dir = tempfile.mkdtemp(prefix="serenity_patch_test_", dir=tmp_parent)
        self.app = _DummyApp(self.tmp_dir)
        self.reg = GemmaToolRegistry(self.app)
        self.patch_fn = lambda args: self.reg.registry.execute("patch_file", args)
        self.write_fn = lambda args: self.reg.registry.execute("write_file", args)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_targeted_patch_preserves_crlf_and_validates_python(self):
        p = os.path.join(self.tmp_dir, "sample.py")
        with open(p, "wb") as f:
            f.write(b"def greet():\r\n    return 'hi'\r\n")

        res = self.patch_fn({
            "path": p,
            "target": "    return 'hi'",
            "replacement": "    return 'hello'",
        })
        self.assertIn("Success: Patched", res)
        with open(p, "rb") as f:
            raw = f.read()
        self.assertEqual(raw, b"def greet():\r\n    return 'hello'\r\n")

    def test_ambiguous_multi_match_and_replace_all(self):
        p = os.path.join(self.tmp_dir, "notes.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("alpha\nbeta\nalpha\n")

        res_amb = self.patch_fn({"path": p, "target": "alpha", "replacement": "omega"})
        self.assertIn("matched 2 times", res_amb)

        res_all = self.patch_fn({"path": p, "target": "alpha", "replacement": "omega", "replace_all": True})
        self.assertIn("2 replacement(s)", res_all)
        with open(p, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "omega\nbeta\nomega\n")

    def test_missing_target_returns_notice(self):
        p = os.path.join(self.tmp_dir, "notes.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("hello world\n")
        res = self.patch_fn({"path": p, "target": "not_here", "replacement": "x"})
        self.assertIn("not found", res)

    def test_drifted_anchor_returns_closest_line_hint(self):
        p = os.path.join(self.tmp_dir, "drift.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("def alpha():\n    return 1\n\ndef compute_total(items):\n    return sum(items)\n")
        res = self.patch_fn({
            "path": p,
            "target": "def compute_total(values):\n    return sum(values)",
            "replacement": "def compute_total(values):\n    return 0",
        })
        self.assertIn("not found", res)
        self.assertIn("Closest anchor near line 4", res)
        self.assertIn("L4: def compute_total(items):", res)

    def test_python_syntax_guard_aborts_bad_patch_and_escaped_write(self):
        p = os.path.join(self.tmp_dir, "mod.py")
        orig = "def ok():\n    return 1\n"
        with open(p, "w", encoding="utf-8") as f:
            f.write(orig)

        bad_patch = self.patch_fn({"path": p, "target": "    return 1", "replacement": "    return ("})
        self.assertIn("Patch aborted", bad_patch)
        with open(p, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), orig)

        bad_write = self.write_fn({"path": p, "content": 'def ok():\\n    return 1\\n'})
        self.assertIn("Write aborted", bad_write)
        with open(p, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), orig)

    def test_sandbox_blocks_protected_path(self):
        protected = os.path.join(self.tmp_dir, ".env")
        res = self.patch_fn({"path": protected, "target": "a", "replacement": "b"})
        self.assertIn("SECURITY RESTRICTION", res)

    def test_definitions_and_ptc_parsing_include_patch_file(self):
        names_default = {t["function"]["name"] for t in self.reg.get_definitions(level=6)}
        names_ts = {t["function"]["name"] for t in self.reg.get_definitions(level=6, user_query="read_file")}
        self.assertIn("patch_file", names_default)
        self.assertIn("patch_file", names_ts)

        calls = GemmaToolRegistry.parse_tool_calls_static(
            'patch_file(path="a.py", target="x = 1", replacement="x = 2")'
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "patch_file")
        self.assertEqual(calls[0][1]["path"], "a.py")


if __name__ == "__main__":
    unittest.main()
