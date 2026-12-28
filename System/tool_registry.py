# System/tool_registry.py
# Modular Tool Registry for Programmatic & Template Tool Calling in SerenityPC.
# Includes V2.3.0 Level 2 P2P Messaging, Encrypted Mail (.smp), 72-Hour Trust Gate,
# AST Multi-Line PTC Parser, and SerenityDev MCP Frontend Delegation.

import os
import sys
import time
import re
import ast
import inspect
import itertools
import json
import shutil
import tempfile
import threading
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
try:
    import psutil
except ImportError:
    psutil = None
from typing import List, Dict, Any, Optional, Tuple, Sequence, Set
try:
    from System.modular_registry import ModularRegistry
except ImportError:
    try:
        from modular_registry import ModularRegistry
    except ImportError:
        class ModularRegistry:
            def __init__(self, name: str = "DefaultRegistry"):
                self.name = name
                self._registry = {}
            def register(self, key, component=None, metadata=None, overwrite=True):
                if component is not None:
                    self._registry[key] = component
                    return component
                def decorator(fn):
                    self._registry[key] = fn
                    return fn
                return decorator
            def has(self, key): return key in self._registry
            def execute(self, key, *args, **kwargs): return self._registry[key](*args, **kwargs)
            def get(self, key, default=None): return self._registry.get(key, default)
            def get_all(self): return dict(self._registry)
            def list_keys(self): return list(self._registry.keys())

try:
    from System.serenity_mail_courier import (
        SerenityEnvResolver,
        Level2CourierAgent,
        PacketType,
        ExchangeMode,
        CrossStateP2PTransport,
        SerenityMailCrypto,
    )
except ImportError:
    try:
        from serenity_mail_courier import (
            SerenityEnvResolver,
            Level2CourierAgent,
            PacketType,
            ExchangeMode,
            CrossStateP2PTransport,
            SerenityMailCrypto,
        )
    except ImportError:
        class SerenityEnvResolver:
            @staticmethod
            def get_writable_root(app=None):
                return getattr(app, "script_dir", os.getcwd()) if app else os.getcwd()
            @staticmethod
            def get_bundle_root(app=None):
                return getattr(app, "script_dir", os.getcwd()) if app else os.getcwd()
            @staticmethod
            def find_python_interpreter(app=None):
                return sys.executable
        class Level2CourierAgent:
            def __init__(self, app=None): self.app = app
        PacketType = ExchangeMode = CrossStateP2PTransport = SerenityMailCrypto = None


def resolve_powershell_executable() -> str:
    """Resolve PowerShell 7 (pwsh) if installed, else Windows PowerShell 5.1, or /bin/sh on POSIX."""
    if os.name == "nt":
        return (
            shutil.which("pwsh")
            or shutil.which("pwsh.exe")
            or shutil.which("powershell")
            or shutil.which("powershell.exe")
            or "powershell.exe"
        )
    return shutil.which("pwsh") or "/bin/sh"


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    """Terminate a subprocess and its entire child process tree."""
    if proc is None:
        return
    try:
        if os.name == "nt" and proc.pid:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=3,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def _adapt_ps51_command(cmd_str: str) -> str:
    """Adapt bash-style inline env vars (KEY=VAL cmd) and top-level &&/|| for Windows PowerShell 5.1."""
    if not cmd_str or has_heredoc_or_herestring(cmd_str):
        return cmd_str

    def _rewrite_posix_env_prefix(seg: str) -> str:
        s = seg.lstrip()
        lead = seg[: len(seg) - len(s)]
        env_stmts: List[str] = []
        while True:
            m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)=("(?:[^"\\]|\\.)*"|\'[^\']*\'|[^\s;&|]+)\s+(\S.*)$', s, re.DOTALL)
            if not m:
                break
            k, raw_v, rest = m.group(1), m.group(2), m.group(3)
            if (len(raw_v) >= 2 and raw_v[0] == raw_v[-1] and raw_v[0] in ("'", '"')):
                val_inner = raw_v[1:-1]
            else:
                val_inner = raw_v
            escaped_v = val_inner.replace("'", "''")
            env_stmts.append(f"$env:{k}='{escaped_v}'")
            s = rest.lstrip()
        if not env_stmts:
            return seg
        return lead + "; ".join(env_stmts) + "; " + s

    parts: List[Tuple[Optional[str], str]] = []
    buf: List[str] = []
    quote: Optional[str] = None
    paren_depth = 0
    brace_depth = 0
    pending_op: Optional[str] = None
    has_chain_op = False
    i = 0
    n = len(cmd_str)
    while i < n:
        ch = cmd_str[i]
        if quote is not None:
            buf.append(ch)
            if quote == "'":
                if ch == "'":
                    if i + 1 < n and cmd_str[i + 1] == "'":
                        i += 1
                        buf.append(cmd_str[i])
                    else:
                        quote = None
            else:
                if ch == "`" and i + 1 < n:
                    i += 1
                    buf.append(cmd_str[i])
                elif ch == '"':
                    if i + 1 < n and cmd_str[i + 1] == '"':
                        i += 1
                        buf.append(cmd_str[i])
                    else:
                        quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "(":
            paren_depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch == ")" and paren_depth > 0:
            paren_depth -= 1
            buf.append(ch)
            i += 1
            continue
        if ch == "{":
            brace_depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch == "}" and brace_depth > 0:
            brace_depth -= 1
            buf.append(ch)
            i += 1
            continue
        if paren_depth == 0 and brace_depth == 0 and i + 1 < n:
            two = cmd_str[i : i + 2]
            if two in ("&&", "||"):
                has_chain_op = True
                parts.append((pending_op, _rewrite_posix_env_prefix("".join(buf).strip())))
                buf = []
                pending_op = two
                i += 2
                continue
        buf.append(ch)
        i += 1
    parts.append((pending_op, _rewrite_posix_env_prefix("".join(buf).strip())))

    if not has_chain_op:
        return parts[0][1] if len(parts) == 1 and parts[0][1] != cmd_str.strip() else cmd_str

    lines: List[str] = []
    ok_check = "$__sc_ok = ($? -and ($null -eq $LASTEXITCODE -or $LASTEXITCODE -eq 0))"
    for op, seg in parts:
        if not seg:
            continue
        stmt = f"$global:LASTEXITCODE = 0; {seg}; {ok_check}"
        if op is None:
            lines.append(stmt)
        elif op == "&&":
            lines.append(f"if ($__sc_ok) {{ {stmt} }}")
        elif op == "||":
            lines.append(f"if (-not $__sc_ok) {{ {stmt} }}")
    return "\n".join(lines) if lines else cmd_str


def run_shell_command(
    cmd_str: str,
    cwd: Optional[str] = None,
    timeout: int = 30,
    cancel_event: Optional[Any] = None,
    proc_registry: Optional[Any] = None,
) -> subprocess.CompletedProcess:
    """Execute a terminal command directly via PowerShell (no cmd.exe shell=True) with UTF-8 output
    and cooperative cancel_event + process-tree termination."""
    exe = resolve_powershell_executable()
    exe_base = os.path.basename(exe).lower()
    if os.name == "nt" or "pwsh" in exe_base or "powershell" in exe_base:
        effective_cmd = _adapt_ps51_command(cmd_str) if ("pwsh" not in exe_base and "powershell" in exe_base) else cmd_str
        wrapped = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $OutputEncoding = [System.Text.Encoding]::UTF8\n" + effective_cmd
        cmd_args = [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped]
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    else:
        cmd_args = [exe, "-c", cmd_str]
        cflags = 0

    proc = subprocess.Popen(
        cmd_args,
        shell=False,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=cflags,
    )
    reg_set, reg_lock = (proc_registry if isinstance(proc_registry, tuple) and len(proc_registry) == 2 else (None, None))
    if reg_set is not None:
        if reg_lock is not None:
            with reg_lock:
                reg_set.add(proc)
        else:
            reg_set.add(proc)

    out_buf: List[str] = []
    err_buf: List[str] = []

    def _drain(stream, target):
        try:
            if stream is not None:
                target.append(stream.read())
        except Exception:
            pass

    t_out = threading.Thread(target=_drain, args=(proc.stdout, out_buf), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, err_buf), daemon=True)
    t_out.start()
    t_err.start()

    cancelled = False
    timed_out = False
    deadline = time.monotonic() + max(1, int(timeout or 30))
    try:
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set() is True:
                cancelled = True
                _kill_proc_tree(proc)
                break
            if time.monotonic() >= deadline:
                timed_out = True
                _kill_proc_tree(proc)
                break
            time.sleep(0.05)
    finally:
        if reg_set is not None:
            if reg_lock is not None:
                with reg_lock:
                    reg_set.discard(proc)
            else:
                reg_set.discard(proc)

    t_out.join(timeout=1.0)
    t_err.join(timeout=1.0)
    stdout_s = "".join(out_buf)
    stderr_s = "".join(err_buf)
    if cancelled:
        err_msg = "[TOOL HALTED BY USER]"
        stderr_s = f"{stderr_s}\n{err_msg}".strip() if stderr_s else err_msg
        return subprocess.CompletedProcess(args=cmd_args, returncode=-9, stdout=stdout_s, stderr=stderr_s)
    if timed_out:
        raise subprocess.TimeoutExpired(cmd=cmd_args, timeout=timeout, output=stdout_s, stderr=stderr_s)
    return subprocess.CompletedProcess(args=cmd_args, returncode=proc.returncode or 0, stdout=stdout_s, stderr=stderr_s)


TRUE_AUTONOMY_ALLOWED_COMMANDS = frozenset({
    "python", "python3", "py", "pytest", "mypy", "ruff", "flake8", "black", "isort", "pylint",
    "pip", "pip3",
    "git", "gh", "lean", "lake", "node", "npm", "npx", "pnpm", "yarn",
    "cargo", "rustc", "go", "cmake", "ninja", "msbuild", "make", "gcc", "g++", "clang", "clang++",
    "dotnet", "java", "javac", "mvn", "gradle", "sqlite3",
    "llama-server", "llama-cli", "llama-quantize",
    "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type",
    "select-string", "sls", "findstr", "rg", "grep",
    "select-object", "select", "where-object", "where", "?", "sort-object", "sort",
    "measure-object", "measure", "format-table", "ft", "format-list", "fl", "out-string",
    "group-object", "foreach-object", "%",
    "test-path", "resolve-path", "split-path", "join-path", "get-item", "gi", "get-itemproperty",
    "new-item", "ni", "mkdir", "md", "copy-item", "cp", "copy", "move-item", "mv", "move",
    "rename-item", "rni", "ren", "set-content", "sc", "add-content", "ac", "out-file",
    "remove-item", "ri", "rm", "del", "set-location", "sl", "cd", "push-location", "pop-location",
    "get-location", "gl", "pwd", "write-output", "write-host", "echo", "printf",
    "head", "tail", "wc", "diff", "fc", "tree", "certutil", "get-filehash",
    "sed", "awk", "find", "uniq", "cut", "tr", "tee", "which", "stat",
    "basename", "dirname", "realpath", "touch",
    "get-date", "get-process", "nvidia-smi", "whoami", "hostname", "ver",
    "where.exe", "get-command", "gcm", "get-netfirewallrule",
})

_TIER1_READONLY_VERBS = frozenset({
    "get-childitem", "gci", "ls", "dir",
    "get-content", "gc", "cat", "type", "head", "tail", "more",
    "select-string", "sls", "findstr", "rg", "grep",
    "select-object", "select", "where-object", "where", "?",
    "sort-object", "sort", "measure-object", "measure",
    "format-table", "ft", "format-list", "fl", "out-string", "group-object",
    "uniq", "cut", "tr", "wc", "diff", "fc", "tree", "stat",
    "basename", "dirname", "realpath",
    "test-path", "resolve-path", "split-path", "join-path",
    "get-item", "gi", "get-itemproperty",
    "get-location", "gl", "pwd", "get-filehash", "certutil",
    "get-date", "get-process", "nvidia-smi", "whoami", "hostname", "ver",
    "where.exe", "get-command", "gcm", "which", "get-netfirewallrule",
    "sed", "awk", "find",
})

_TA_OBFUSCATED_EXEC_RE = re.compile(
    r'(?i)(?:^|\s)-(?:enc|encodedcommand|ec)\b'
    r'|\b(?:invoke-expression|iex|start-process|saps|get-variable|gv)\b'
)

_TA_BLOCKED_CONSTRUCTS_RE = re.compile(
    r'(?i)(?:^|\s)-(?:enc|encodedcommand|ec)\b'
    r'|\b(?:invoke-expression|iex|start-process|saps|get-variable|gv)\b'
    r'|\$\('
    r'|(?:^|\s)[&.]\s*\('
    r'|\[(?:system\.)?environment\]::getenvironmentvariables'
    r'|\b(?:get-childitem|gci|dir|ls)\b[^\n]*\benv:'
)


def _split_shell_args(segment: str) -> List[str]:
    """Tokenize a PowerShell/shell segment respecting single/double quotes and backtick escapes."""
    tokens: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None
    i = 0
    n = len(segment)
    while i < n:
        ch = segment[i]
        if quote is not None:
            if quote == "'":
                if ch == "'":
                    if i + 1 < n and segment[i + 1] == "'":
                        buf.append("'")
                        i += 2
                        continue
                    quote = None
                    i += 1
                    continue
                buf.append(ch)
                i += 1
                continue
            if ch == "`" and i + 1 < n:
                buf.append(segment[i + 1])
                i += 2
                continue
            if ch == '"':
                if i + 1 < n and segment[i + 1] == '"':
                    buf.append('"')
                    i += 2
                    continue
                quote = None
                i += 1
                continue
            buf.append(ch)
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            continue
        if ch.isspace():
            if buf:
                tokens.append("".join(buf))
                buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        tokens.append("".join(buf))
    return tokens


_TA_FILE_READ_VERBS = frozenset({
    "get-content", "gc", "cat", "type", "head", "tail", "more",
    "get-childitem", "gci", "ls", "dir", "get-item", "gi", "get-itemproperty",
    "test-path", "resolve-path", "select-string", "sls", "findstr", "rg", "grep",
    "certutil", "get-filehash", "fc", "diff", "wc", "sed", "awk", "find", "stat",
})
_TA_FILE_WRITE_VERBS = frozenset({
    "set-content", "sc", "add-content", "ac", "out-file",
    "copy-item", "cp", "copy", "move-item", "mv", "move",
    "rename-item", "rni", "ren", "remove-item", "ri", "rm", "del", "erase", "rmdir", "rd",
    "new-item", "ni", "mkdir", "md",
})
_TA_PATH_FLAGS = frozenset({"-path", "-literalpath", "-destination", "-filepath"})
_TA_VALUE_FLAGS = frozenset({
    "-pattern", "-filter", "-encoding", "-first", "-last", "-tail", "-head",
    "-totalcount", "-context", "-depth", "-itemtype", "-value", "-include",
    "-exclude", "-delimiter", "-algorithm", "-type", "-property", "-name",
    "-n", "-c", "-a", "-b", "-m", "-g", "-t",
})
_TA_REDIR_RE = re.compile(r'(?:^|\s)(?:[0-9*]*>>?|<)\s*([^\s;&|]+)')


def _strip_quoted_literals(text: str) -> str:
    """Linear O(n) quote stripper for shell redirection checks (fail-closed on unclosed quotes)."""
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "'":
            j = i + 1
            closed = False
            while j < n:
                if text[j] == "'":
                    if j + 1 < n and text[j + 1] == "'":
                        j += 2
                        continue
                    closed = True
                    j += 1
                    break
                j += 1
            if not closed:
                out.append(text[i:])
                break
            out.append(" ")
            i = j
        elif ch == '"':
            j = i + 1
            closed = False
            while j < n:
                c = text[j]
                if c in ("`", "\\") and j + 1 < n:
                    j += 2
                    continue
                if c == '"':
                    if j + 1 < n and text[j + 1] == '"':
                        j += 2
                        continue
                    closed = True
                    j += 1
                    break
                j += 1
            if not closed:
                out.append(text[i:])
                break
            out.append(" ")
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


INLINE_PYTHON_DENIED_MESSAGE = (
    "python -c is denied for this call. Do not abort—write the snippet to a temporary .py file "
    "and run it, or use the file tools instead."
)

_BENIGN_PS_ENV_ASSIGN_RE = re.compile(
    r'(?i)^\$env:(?!SERENITY_)([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:"[^"$`]*"|\'[^\']*\'|[^\s;&|$()`]+)$'
)
_POSIX_ENV_PREFIX_RE = re.compile(
    r'^(?!SERENITY_)([A-Za-z_][A-Za-z0-9_]*)=(?:"[^"$`]*"|\'[^\']*\'|[^\s;&|$()`]*)\s+(.*)$',
    re.DOTALL,
)


def _normalize_shell_path(raw_p: str, running_cwd: str, base_root: Optional[str] = None) -> str:
    """Normalize /cwd/..., ~, forward slashes, and /drive/... paths before sandbox checks."""
    p = str(raw_p or "").strip().strip("\"'")
    root = os.path.abspath(base_root or running_cwd)
    p_norm = p.replace("\\", "/")
    if p_norm == "/cwd":
        return root
    if p_norm.startswith("/cwd/"):
        return os.path.abspath(os.path.join(root, p_norm[5:]))
    if os.name == "nt":
        m_drv = re.match(r'^/([A-Za-z])(?:/(.*))?$', p_norm)
        if m_drv and os.path.exists(f"{m_drv.group(1).upper()}:\\"):
            rest = m_drv.group(2) or ""
            return os.path.abspath(os.path.join(f"{m_drv.group(1).upper()}:\\", rest))
    expanded = os.path.expanduser(p) if p.startswith("~") else p
    return os.path.abspath(os.path.join(running_cwd, expanded))


def _strip_benign_env_prefix(seg: str) -> Tuple[str, bool]:
    """Strip benign non-secret env var assignments ($env:PYTHONPATH=..., PYTHONUTF8=1 ...) and PowerShell $x = prefixes.
    Returns (remaining_command, was_standalone_benign_env_assignment)."""
    s = seg.strip()
    if not s:
        return "", False
    if _BENIGN_PS_ENV_ASSIGN_RE.match(s):
        return "", True
    while True:
        m = _POSIX_ENV_PREFIX_RE.match(s)
        if not m:
            break
        s = m.group(2).strip()
    s = re.sub(r'^\$[A-Za-z_][A-Za-z0-9_]*\s*=\s*', '', s).strip()
    if s.startswith("&"):
        s = s[1:].strip()
    return s, False


def _extract_verb(head: str) -> str:
    verb = os.path.basename(head).lower()
    for ext in (".exe", ".cmd", ".bat", ".ps1"):
        if verb.endswith(ext):
            verb = verb[:-len(ext)]
            break
    return verb


def _extract_file_redirections(seg: str) -> List[Tuple[str, str]]:
    """Return non-null, non-stream-merge redirections (op, target) from unquoted portions of seg."""
    unquoted_s = _strip_quoted_literals(seg)
    out: List[Tuple[str, str]] = []
    for rm in _TA_REDIR_RE.finditer(unquoted_s):
        redir_op = rm.group(0).lstrip()
        redir_tgt = rm.group(1).strip("\"'")
        if not redir_tgt or redir_tgt.startswith("&") or redir_tgt.lower() in ("$null", "nul", "/dev/null"):
            continue
        out.append((redir_op, redir_tgt))
    return out


def has_heredoc_or_herestring(cmd_text: str) -> bool:
    """Return True when cmd_text contains a PowerShell here-string (@'...'@ / @\"...\"@) or bash heredoc (<< EOF)."""
    raw = str(cmd_text or "")
    if not raw:
        return False
    if "\n" in raw and re.search(r'(?m)@[\'"]\s*\r?$', raw):
        return True
    unquoted = _strip_quoted_literals(raw)
    return bool(
        re.search(r'(?:^|\s)<<-?(?:\s|[A-Za-z_\\]|$)', unquoted)
        and re.search(r'(?:^|\s)<<-?\s*(?:[\'"]|\\)?[A-Za-z_][A-Za-z0-9_]*[\'"]?', raw)
    )


def _segment_is_inline_python(seg: str) -> bool:
    s, is_env = _strip_benign_env_prefix(seg)
    if is_env or not s:
        return False
    tokens = _split_shell_args(s)
    if not tokens:
        return False
    verb = _extract_verb(tokens[0])
    if verb not in ("python", "python3", "py"):
        return False
    lower_toks = [t.lower() for t in tokens[1:]]
    return any(t in ("-c", "--command") or t.startswith(("-c", "--command=")) for t in lower_toks)


def has_inline_python_command(cmd_text: str) -> bool:
    """Return True when any shell segment invokes python/python3/py with -c or --command."""
    raw = str(cmd_text or "").strip()
    return bool(raw) and any(_segment_is_inline_python(seg) for seg in split_shell_segments(raw))


_GIT_READONLY_SUBCMDS = frozenset({
    "status", "diff", "log", "show", "grep", "ls-files", "ls-tree",
    "rev-parse", "rev-list", "describe", "blame", "shortlog", "cat-file",
    "merge-base", "name-rev", "version", "--version", "-v", "help",
    "diff-tree", "diff-files", "diff-index", "check-ignore",
    "for-each-ref", "show-ref", "count-objects",
})
_GIT_EXEC_FLAGS = ("-c", "--exec-path", "--upload-pack", "--receive-pack")
_PIP_READONLY_SUBCMDS = frozenset({"list", "show", "check", "freeze", "--version", "-v", "help"})
_PY_SAFE_MODULES = frozenset({
    "pytest", "unittest", "py_compile", "compileall",
    "mypy", "flake8", "pylint", "json.tool", "dis", "ast",
})


def _is_readonly_git_segment(
    tokens: List[str],
    running_cwd: str = "",
    is_sandboxed_fn: Optional[Any] = None,
    base_root: Optional[str] = None,
) -> bool:
    args = tokens[1:]
    if not args:
        return True
    lower_toks = [t.lower() for t in args]
    if any(
        t in _GIT_EXEC_FLAGS or any(t.startswith(f + "=") for f in _GIT_EXEC_FLAGS)
        for t in lower_toks
    ):
        return False
    idx = 0
    while idx < len(args):
        tok = args[idx]
        tl = tok.lower()
        if tl in ("-c",):
            return False
        if tok == "-C":
            if idx + 1 >= len(args):
                return False
            if callable(is_sandboxed_fn):
                cand = _normalize_shell_path(args[idx + 1], running_cwd or os.getcwd(), base_root)
                if not is_sandboxed_fn(cand, intent="cwd"):
                    return False
            idx += 2
            continue
        if tl in ("--git-dir", "--work-tree", "--namespace"):
            idx += 2
            continue
        if tl.startswith(("--git-dir=", "--work-tree=", "--namespace=")) or tl in (
            "--no-pager", "-p", "--paginate", "--bare", "--no-optional-locks",
        ):
            idx += 1
            continue
        break
    if idx >= len(args):
        return True
    sub = args[idx].lower()
    rest = [t.lower() for t in args[idx + 1 :]]
    if sub in _GIT_READONLY_SUBCMDS:
        return True
    if sub == "stash":
        return bool(rest) and rest[0] in ("list", "show")
    if sub == "branch":
        mut_flags = {"-d", "-m", "-c", "-f", "--delete", "--move", "--copy", "--force", "--set-upstream-to", "--unset-upstream", "--edit-description"}
        if any(t.lower() in mut_flags or t in ("-D", "-M", "-C") for t in args[idx + 1 :]):
            return False
        pos = [t for t in args[idx + 1 :] if not t.startswith("-")]
        list_flags = {"-a", "--all", "-r", "--remotes", "-l", "--list", "--show-current", "--contains", "--merged", "--no-merged"}
        return (not pos) or any(t.lower() in list_flags for t in args[idx + 1 :])
    if sub == "tag":
        if any(t in ("-d", "-f", "-a", "-s", "-m", "--delete", "--force", "--annotate", "--sign") for t in rest):
            return False
        pos = [t for t in rest if not t.startswith("-")]
        return (not pos) or any(t in ("-l", "--list") for t in rest)
    if sub == "remote":
        if not rest or all(t in ("-v", "--verbose") for t in rest):
            return True
        return rest[0] in ("show", "get-url")
    if sub == "config":
        if any(t in ("--unset", "--unset-all", "--replace-all", "--add", "--edit", "-e") for t in rest):
            return False
        return any(t in ("--get", "--get-all", "--list", "-l") for t in rest)
    return False


def _is_readonly_pip_segment(tokens: List[str]) -> bool:
    for tok in tokens[1:]:
        tl = tok.lower()
        if tl in ("--version", "-v") and tok in ("--version", "-V"):
            return True
        if tl.startswith("-"):
            continue
        return tl in _PIP_READONLY_SUBCMDS
    return False


def _strip_heredoc_bodies(cmd_text: str) -> str:
    """Strip PowerShell here-string and bash heredoc payload lines for verb classification (never used by Tier 3 floor)."""
    lines = cmd_text.splitlines()
    out: List[str] = []
    delim: Optional[str] = None
    is_ps_hs = False
    for ln in lines:
        if delim is not None:
            if (is_ps_hs and ln.strip() == delim) or (not is_ps_hs and ln.strip() == delim):
                delim = None
                is_ps_hs = False
            continue
        out.append(ln)
        m_ps = re.search(r'@([\'"])\s*$', ln)
        if m_ps:
            delim = m_ps.group(1) + "@"
            is_ps_hs = True
            continue
        if re.search(r'(?:^|\s)<<-?(?:\s|[A-Za-z_\\]|$)', _strip_quoted_literals(ln)):
            m_hd = re.search(r'(?:^|\s)<<-?\s*(?:[\'"]|\\)?([A-Za-z_][A-Za-z0-9_]*)[\'"]?', ln)
            if m_hd:
                delim = m_hd.group(1)
                is_ps_hs = False
    return "\n".join(out)


def _is_readonly_sed_awk_find(verb: str, tokens: List[str]) -> bool:
    args = tokens[1:]
    if verb == "sed":
        for tok in args:
            tl = tok.lower()
            if tl in ("-i", "--in-place") or tl.startswith(("-i", "--in-place=")):
                return False
            if tok.startswith("-"):
                continue
            if re.search(r'(?i)(?:^|[;\s])w\s+\S|(?<![A-Za-z0-9_])e(?:\s|;|$)', tok):
                return False
        return True
    if verb == "awk":
        for tok in args:
            if tok.startswith("-"):
                continue
            tl = tok.lower()
            if re.search(r'(?i)\b(?:system\s*\(|getline\b)|(?<!\|)\|(?!\|)|>>|(?:print|printf)\b[^>]*>', tl):
                return False
        return True
    if verb == "find":
        bad = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprintf", "-fls"}
        return not any(t.lower() in bad for t in args)
    return True


def _is_auto_allowed_python_segment(tokens: List[str]) -> bool:
    verb = _extract_verb(tokens[0])
    args = tokens[1:]
    lower_toks = [t.lower() for t in args]
    if verb in ("pytest", "mypy", "flake8", "pylint"):
        return True
    if verb == "ruff":
        if not lower_toks:
            return True
        if lower_toks[0] in ("--version", "-v", "version", "rule", "linter"):
            return True
        if lower_toks[0] == "check":
            return not any(t in ("--fix", "--unsafe-fixes") or t.startswith("--fix=") for t in lower_toks[1:])
        return False
    if verb not in ("python", "python3", "py"):
        return False
    if any(t in ("-c", "--command") or t.startswith(("-c", "--command=")) for t in lower_toks):
        return False
    idx = 0
    while idx < len(args):
        t = args[idx]
        tl = t.lower()
        if t in ("-V", "--version"):
            return True
        if tl in ("-u", "-b", "-e", "-i", "-s", "-o", "-oo", "-q", "-v") or t in ("-B", "-E", "-I", "-S", "-O", "-OO"):
            idx += 1
            continue
        if tl in ("-w", "-x"):
            idx += 2
            continue
        if tl.startswith(("-w", "-x")):
            idx += 1
            continue
        if tl == "-m" and idx + 1 < len(args):
            mod = args[idx + 1].lower()
            if mod in _PY_SAFE_MODULES:
                return True
            if mod == "pip":
                return _is_readonly_pip_segment(["pip"] + args[idx + 2 :])
            if mod == "ruff":
                return _is_auto_allowed_python_segment(["ruff"] + args[idx + 2 :])
            return False
        return False
    return False


def _collect_segment_path_candidates(verb: str, tokens: List[str], is_script: bool = False) -> List[str]:
    path_candidates: List[str] = []
    skip_next = False
    take_next_as_path = False
    pattern_verbs = ("select-string", "sls", "findstr", "rg", "grep", "sed", "awk")
    need_pattern_skip = verb in pattern_verbs
    for tok in tokens[1:]:
        if skip_next:
            skip_next = False
            continue
        if take_next_as_path:
            take_next_as_path = False
            path_candidates.append(tok)
            continue
        if tok in (">", ">>", "1>", "2>", "*>", "<"):
            skip_next = True
            continue
        if tok.startswith((">", "<", "1>", "2>", "*>")):
            continue
        t_low = tok.lower()
        if t_low in _TA_PATH_FLAGS:
            take_next_as_path = True
            continue
        if any(t_low.startswith(pf + ":") or t_low.startswith(pf + "=") for pf in _TA_PATH_FLAGS):
            val_part = tok.split(":", 1)[1] if ":" in tok else tok.split("=", 1)[1]
            if val_part:
                path_candidates.append(val_part)
            continue
        if t_low in ("-e", "-f", "-pattern", "--regexp") and need_pattern_skip:
            need_pattern_skip = False
            skip_next = True
            continue
        if t_low in _TA_VALUE_FLAGS:
            skip_next = True
            continue
        if is_script and t_low == "-m":
            skip_next = True
            continue
        if tok.startswith("-") or (os.name == "nt" and tok.startswith("/") and len(tok) <= 4 and ":" not in tok and "\\" not in tok):
            continue
        if need_pattern_skip:
            need_pattern_skip = False
            continue
        if verb == "certutil" and t_low in ("sha256", "sha1", "sha512", "md5"):
            continue
        path_candidates.append(tok)
    return path_candidates


def is_auto_allowed_terminal_command(
    cmd_text: str,
    is_sandboxed_fn: Optional[Any] = None,
    base_cwd: Optional[str] = None,
    is_trusted_fn: Optional[Any] = None,
) -> bool:
    """Tier 1 universal auto-allow: strictly read-only workspace inspection, 2>&1 / 2>$null,
    read-only pipes/filters, read-only git, pip list/show, and python -m pytest/unittest/py_compile."""
    raw = str(cmd_text or "").strip()
    if not raw:
        return False
    if _TA_BLOCKED_CONSTRUCTS_RE.search(raw) or has_heredoc_or_herestring(raw):
        return False

    base_root = os.path.abspath(base_cwd) if base_cwd else os.getcwd()
    running_cwd = base_root
    saw_real_cmd = False

    for seg in split_shell_segments(raw):
        s_orig = seg.strip()
        if not s_orig:
            continue
        if _extract_file_redirections(s_orig):
            return False
        s, is_env_only = _strip_benign_env_prefix(s_orig)
        if is_env_only:
            continue
        if not s:
            return False
        cd_dest = extract_cd_target(s)
        if cd_dest is not None:
            if cd_dest.startswith("$") and cd_dest.lower() != "$psscriptroot":
                return False
            if cd_dest and cd_dest.lower() != "$psscriptroot":
                cand_cd = _normalize_shell_path(cd_dest, running_cwd, base_root)
                if callable(is_sandboxed_fn) and not is_sandboxed_fn(cand_cd, intent="cwd"):
                    return False
                if callable(is_trusted_fn) and not is_trusted_fn(cand_cd):
                    return False
                running_cwd = cand_cd
            saw_real_cmd = True
            continue
        tokens = _split_shell_args(s)
        if not tokens or "`" in tokens[0]:
            return False
        verb = _extract_verb(tokens[0])
        saw_real_cmd = True

        if verb == "git":
            if not _is_readonly_git_segment(tokens, running_cwd, is_sandboxed_fn, base_root):
                return False
            continue
        if verb in ("pip", "pip3"):
            if not _is_readonly_pip_segment(tokens):
                return False
            continue
        if verb in ("python", "python3", "py", "pytest", "mypy", "ruff", "flake8", "pylint"):
            if not _is_auto_allowed_python_segment(tokens):
                return False
            continue
        if verb not in _TIER1_READONLY_VERBS:
            return False
        if verb == "certutil" and not re.search(r'(?i)\s-hashfile\b', s):
            return False
        if verb == "rg" and any(t.lower() == "--pre" or t.lower().startswith("--pre=") for t in tokens[1:]):
            return False
        if verb in ("sed", "awk", "find") and not _is_readonly_sed_awk_find(verb, tokens):
            return False

        if verb in _TA_FILE_READ_VERBS and (callable(is_sandboxed_fn) or callable(is_trusted_fn)):
            for pc in _collect_segment_path_candidates(verb, tokens):
                clean_pc = pc.strip("\"'")
                if not clean_pc or clean_pc.lower() in ("$null", "nul", "/dev/null") or clean_pc.startswith("$"):
                    continue
                cand_p = _normalize_shell_path(clean_pc, running_cwd, base_root)
                if callable(is_sandboxed_fn) and not is_sandboxed_fn(cand_p, intent="read"):
                    return False
                if callable(is_trusted_fn) and not is_trusted_fn(cand_p):
                    return False
    return saw_real_cmd


_CATEGORY_HINTS: Dict[str, str] = {
    "inline_python": INLINE_PYTHON_DENIED_MESSAGE,
    "heredoc": "Use write_file or patch_file instead of shell heredocs/here-strings.",
    "subshell_interp": "Run commands in separate steps or use read_file / search tools instead of $() subshells.",
    "obfuscated_or_exec": "Run plain, unencoded commands directly or use file tools instead of iex/Start-Process/-EncodedCommand.",
    "file_redirect": "Use write_file or patch_file for file writes, or read_file/read_file_range for reads.",
    "dynamic_cd": "Pass an explicit literal path in 'cwd' instead of a dynamic variable target.",
    "git_mutating": "Use read-only git (status, diff, log, show, grep) or ask the user before mutating git state.",
    "pip_mutating": "Use 'pip list' or 'pip show' to inspect packages, or ask the user before installing/uninstalling.",
    "workspace_delete": "Avoid deleting files; edit in place with patch_file or ask the user before removing files.",
    "inline_exec": "Avoid inline eval/exec flags (-e, -cmd, --pre); run a script file or read-only inspection tool instead.",
    "external_read": "Ask the user to add the folder to Extra Allowed Roots or use workspace files.",
}


def classify_terminal_approval(
    cmd_text: str,
    flag_reason: str = "",
    base_cwd: Optional[str] = None,
    is_sandboxed_fn: Optional[Any] = None,
    is_trusted_fn: Optional[Any] = None,
) -> Tuple[Tuple[str, ...], str, str]:
    """Classify a Tier 2 terminal command into (categories, popup_reason, non_fatal_hint)."""
    raw = str(cmd_text or "").strip()
    cats: List[str] = []
    reasons: List[str] = []

    def _add(cat: str, why: str) -> None:
        if cat not in cats:
            cats.append(cat)
        if why and why not in reasons:
            reasons.append(why)

    if _TA_OBFUSCATED_EXEC_RE.search(raw):
        _add("obfuscated_or_exec", "Encoded or dynamic execution construct (iex / Start-Process / -EncodedCommand)")
    if "$(" in raw or re.search(r'(?:^|\s)[&.]\s*\(', raw):
        _add("subshell_interp", "PowerShell subexpression / interpolation $()")
    if has_heredoc_or_herestring(raw):
        _add("heredoc", "Heredoc / PowerShell here-string")

    base_root = os.path.abspath(base_cwd) if base_cwd else os.getcwd()
    running_cwd = base_root
    scan_src = _strip_heredoc_bodies(raw) if has_heredoc_or_herestring(raw) else raw
    for seg in split_shell_segments(scan_src):
        s_orig = seg.strip()
        if not s_orig:
            continue
        if _extract_file_redirections(s_orig):
            _add("file_redirect", "Shell file redirection (>, >>, <)")
        s, is_env_only = _strip_benign_env_prefix(s_orig)
        if is_env_only or not s:
            continue
        cd_dest = extract_cd_target(s)
        if cd_dest is not None:
            if cd_dest.startswith("$") and cd_dest.lower() != "$psscriptroot":
                _add("dynamic_cd", f"Dynamic directory change ({cd_dest})")
            elif cd_dest and cd_dest.lower() != "$psscriptroot":
                cand_cd = _normalize_shell_path(cd_dest, running_cwd, base_root)
                if callable(is_trusted_fn) and not is_trusted_fn(cand_cd):
                    _add("external_read", f"External directory access ({cd_dest})")
                running_cwd = cand_cd
            continue
        tokens = _split_shell_args(s)
        if not tokens:
            continue
        verb = _extract_verb(tokens[0])
        lower_toks = [t.lower() for t in tokens[1:]]

        if _segment_is_inline_python(s_orig):
            _add("inline_python", "Inline Python (-c / --command)")
            continue
        if verb == "git":
            if not _is_readonly_git_segment(tokens, running_cwd, is_sandboxed_fn, base_root):
                _add("git_mutating", "Mutating or config-override git command")
            continue
        if verb in ("pip", "pip3"):
            if not _is_readonly_pip_segment(tokens):
                _add("pip_mutating", "Package modification (pip install/uninstall)")
            continue
        if verb in ("python", "python3", "py", "pytest", "mypy", "ruff", "flake8", "pylint"):
            if not _is_auto_allowed_python_segment(tokens):
                if verb in ("python", "python3", "py") and "-m" in lower_toks:
                    m_idx = lower_toks.index("-m")
                    if m_idx + 1 < len(lower_toks) and lower_toks[m_idx + 1] == "pip":
                        _add("pip_mutating", "Package modification (python -m pip)")
                        continue
                _add(f"cmd:{verb}", f"Script / module execution ({verb})")
            continue
        if verb in ("remove-item", "ri", "rm", "del", "erase", "rmdir", "rd"):
            _add("workspace_delete", f"File/directory deletion ({verb})")
            continue
        if verb == "node" and any(t in ("-e", "--eval", "-p", "--print") or t.startswith(("--eval=", "--print=")) for t in lower_toks):
            _add("inline_exec", "Inline Node execution (-e / --eval)")
            continue
        if verb == "sqlite3" and any(t == "-cmd" or t.startswith((".shell", ".system", ".read", ".output", ".once")) for t in lower_toks):
            _add("inline_exec", "sqlite3 shell/file directive")
            continue
        if verb == "rg" and any(t == "--pre" or t.startswith("--pre=") for t in lower_toks):
            _add("inline_exec", "rg --pre preprocessor execution")
            continue
        if verb in _TIER1_READONLY_VERBS:
            if verb in ("sed", "awk", "find") and not _is_readonly_sed_awk_find(verb, tokens):
                _add(f"cmd:{verb}", f"Mutating or exec flag on {verb}")
            elif verb == "certutil" and not re.search(r'(?i)\s-hashfile\b', s):
                _add("cmd:certutil", "Non-hashfile certutil command")
            elif callable(is_trusted_fn) and verb in _TA_FILE_READ_VERBS:
                for pc in _collect_segment_path_candidates(verb, tokens):
                    clean_pc = pc.strip("\"'")
                    if clean_pc and not clean_pc.startswith("$") and clean_pc.lower() not in ("$null", "nul", "/dev/null"):
                        if not is_trusted_fn(_normalize_shell_path(clean_pc, running_cwd, base_root)):
                            _add("external_read", f"Read outside trusted roots ({clean_pc})")
                            break
            continue
        _add(f"cmd:{verb}", f"Command '{verb}' requires approval")

    if not cats:
        cats.append("cmd:terminal")
    reason_str = "; ".join(reasons) if reasons else (flag_reason.replace("[SECURITY RESTRICTION] ", "").strip() or "Command requires approval")
    primary = cats[0]
    hint = _CATEGORY_HINTS.get(
        primary,
        "Try read_file / read_file_range / list_directory / patch_file or a read-only PowerShell command (Select-String, Get-ChildItem, Select-Object).",
    )
    return tuple(cats), reason_str, hint


def evaluate_true_autonomy_allowlist(
    cmd_text: str,
    extra_allowed: Optional[Sequence[str]] = None,
    is_sandboxed_fn: Optional[Any] = None,
    base_cwd: Optional[str] = None,
    allow_inline_python: bool = False,
) -> Optional[str]:
    """Strict allowlist + inline-exec + sandbox check for unattended True Autonomy terminal execution."""
    raw = str(cmd_text or "").strip()
    if not raw:
        return "[SECURITY RESTRICTION] Empty command blocked in True Autonomy mode."
    if _TA_BLOCKED_CONSTRUCTS_RE.search(raw):
        return (
            "[SECURITY RESTRICTION] Obfuscated, encoded, subexpression, or env-dump "
            "PowerShell constructs are blocked in True Autonomy mode."
        )
    if has_heredoc_or_herestring(raw):
        return "[SECURITY RESTRICTION] Heredoc or here-string requires interactive approval in True Autonomy mode."
    allowed = set(TRUE_AUTONOMY_ALLOWED_COMMANDS)
    if extra_allowed:
        for item in extra_allowed:
            clean = str(item or "").strip().lower()
            if clean:
                allowed.add(clean)

    base_root = os.path.abspath(base_cwd) if base_cwd else os.getcwd()
    running_cwd = base_root
    for seg in split_shell_segments(raw):
        s_orig = seg.strip()
        if not s_orig:
            continue
        s, is_env_only = _strip_benign_env_prefix(s_orig)
        if is_env_only or not s:
            continue
        tokens = _split_shell_args(s)
        if not tokens:
            continue
        head = tokens[0]
        if "`" in head:
            return "[SECURITY RESTRICTION] Backtick-escaped command verb blocked in True Autonomy mode."
        verb = _extract_verb(head)
        if verb == "certutil" and not re.search(r'(?i)\s-hashfile\b', s):
            return "[SECURITY RESTRICTION] certutil is only permitted with -hashfile in True Autonomy mode."
        if verb not in allowed:
            return (
                f"[SECURITY RESTRICTION] Command '{verb}' is not in the True Autonomy allowlist. "
                "Add it to 'true_autonomy_command_allowlist' or approve interactively."
            )

        lower_toks = [t.lower() for t in tokens[1:]]
        if not allow_inline_python and verb in ("python", "python3", "py") and any(t in ("-c", "--command") or t.startswith(("-c", "--command=")) for t in lower_toks):
            return "[SECURITY RESTRICTION] Inline Python execution (-c/--command) is blocked in True Autonomy mode."
        if verb in ("pip", "pip3") and not _is_readonly_pip_segment(tokens):
            return "[SECURITY RESTRICTION] Mutating pip commands (install/uninstall) require interactive approval in True Autonomy mode."
        if verb in ("python", "python3", "py") and "-m" in lower_toks:
            m_idx = lower_toks.index("-m")
            if m_idx + 1 < len(lower_toks) and lower_toks[m_idx + 1] == "pip" and not _is_readonly_pip_segment(["pip"] + tokens[m_idx + 3 :]):
                return "[SECURITY RESTRICTION] Mutating python -m pip commands require interactive approval in True Autonomy mode."
        if verb in ("sed", "awk", "find") and not _is_readonly_sed_awk_find(verb, tokens):
            return f"[SECURITY RESTRICTION] Mutating or exec flags on '{verb}' require interactive approval in True Autonomy mode."
        if verb == "node" and any(t in ("-e", "--eval", "-p", "--print") or t.startswith(("--eval=", "--print=")) for t in lower_toks):
            return "[SECURITY RESTRICTION] Inline Node execution (-e/--eval/-p) is blocked in True Autonomy mode."
        if verb == "git" and any(t in ("-c", "--exec-path", "--upload-pack", "--receive-pack") or t.startswith(("-c=", "--exec-path=", "--upload-pack=", "--receive-pack=")) for t in lower_toks):
            return "[SECURITY RESTRICTION] Git config/exec override flags (-c/--exec-path/--*-pack) are blocked in True Autonomy mode."
        if verb == "sqlite3" and any(t == "-cmd" or t.startswith((".shell", ".system", ".read", ".output", ".once")) for t in lower_toks):
            return "[SECURITY RESTRICTION] sqlite3 shell/file directives (-cmd/.shell/.read/.output) are blocked in True Autonomy mode."
        if verb == "rg" and any(t == "--pre" or t.startswith("--pre=") for t in lower_toks):
            return "[SECURITY RESTRICTION] rg --pre preprocessor execution is blocked in True Autonomy mode."

        cd_dest = extract_cd_target(s)
        if cd_dest is not None:
            if cd_dest.startswith("$") and cd_dest.lower() != "$psscriptroot":
                return f"[SECURITY RESTRICTION] Dynamic cd target '{cd_dest}' requires interactive approval in True Autonomy mode."
            if cd_dest and cd_dest.lower() != "$psscriptroot":
                cand_cd = _normalize_shell_path(cd_dest, running_cwd, base_root)
                if callable(is_sandboxed_fn) and not is_sandboxed_fn(cand_cd, intent="cwd"):
                    return f"[SECURITY RESTRICTION] True Autonomy cd blocked outside permitted roots: '{cd_dest}'."
                running_cwd = cand_cd
            continue

        if callable(is_sandboxed_fn):
            for redir_op, redir_tgt in _extract_file_redirections(s):
                if redir_tgt.startswith("$"):
                    return f"[SECURITY RESTRICTION] Dynamic redirection target '{redir_tgt}' blocked in True Autonomy mode."
                redir_intent = "read" if redir_op.startswith("<") else "write"
                cand_r = _normalize_shell_path(redir_tgt, running_cwd, base_root)
                if not is_sandboxed_fn(cand_r, intent=redir_intent):
                    return f"[SECURITY RESTRICTION] Redirection target blocked outside permitted roots in True Autonomy mode: '{redir_tgt}'."

            is_write = verb in _TA_FILE_WRITE_VERBS
            is_read = verb in _TA_FILE_READ_VERBS
            is_script = verb in ("python", "python3", "py", "node", "sqlite3")
            if is_write or is_read or is_script:
                for pc in _collect_segment_path_candidates(verb, tokens, is_script=is_script):
                    clean_pc = pc.strip("\"'")
                    if not clean_pc or clean_pc.lower() in ("$null", "nul", "/dev/null"):
                        continue
                    if clean_pc.startswith("$"):
                        if is_write:
                            return f"[SECURITY RESTRICTION] Dynamic path '{clean_pc}' blocked for write in True Autonomy mode."
                        continue
                    if is_script and not any(sep in clean_pc for sep in ("/", "\\")) and not clean_pc.lower().endswith((".py", ".js", ".mjs", ".cjs", ".db", ".sqlite", ".sqlite3")):
                        continue
                    cand_p = _normalize_shell_path(clean_pc, running_cwd, base_root)
                    if not is_sandboxed_fn(cand_p, intent="write" if is_write else "read"):
                        return f"[SECURITY RESTRICTION] True Autonomy path blocked outside permitted roots: '{clean_pc}'."
    return None


def split_shell_segments(cmd: str) -> List[str]:
    """Split a command string on unquoted ;, &&, ||, |, &, and newlines while respecting PowerShell quotes."""
    segments: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if quote is not None:
            buf.append(ch)
            if quote == "'":
                if ch == "'":
                    if i + 1 < n and cmd[i + 1] == "'":
                        i += 1
                        buf.append(cmd[i])
                    else:
                        quote = None
            else:
                if ch == "`" and i + 1 < n:
                    i += 1
                    buf.append(cmd[i])
                elif ch == '"':
                    if i + 1 < n and cmd[i + 1] == '"':
                        i += 1
                        buf.append(cmd[i])
                    else:
                        quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in (";", "\n", "\r", "|"):
            if ch == "|" and i + 1 < n and cmd[i + 1] == "|":
                i += 1
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf = []
            i += 1
            continue
        if ch == "&":
            if i + 1 < n and cmd[i + 1] == "&":
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                i += 2
                continue
            if buf and buf[-1] == ">":
                buf.append(ch)
                i += 1
                continue
            if "".join(buf).strip():
                segments.append("".join(buf).strip())
                buf = []
                i += 1
                continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments


def extract_cd_target(segment: str) -> Optional[str]:
    """Return unquoted target directory if segment is a cd/Set-Location command, else None."""
    m = re.match(r'(?i)^\s*(?:cd|chdir|set-location|sl|push-location|pushd)(?:\s+(.*))?$', segment.strip())
    if not m:
        return None
    rest = (m.group(1) or "").strip()
    if not rest:
        return ""
    # Strip leading flags like /d, -Path, -LiteralPath
    while rest:
        flag_m = re.match(r'(?i)^(?:/d|-(?:path|literalpath))\s+(.*)$', rest)
        if not flag_m:
            break
        rest = flag_m.group(1).strip()
    if not rest:
        return ""
    if (rest.startswith('"') and rest.endswith('"') and len(rest) >= 2) or (
        rest.startswith("'") and rest.endswith("'") and len(rest) >= 2
    ):
        rest = rest[1:-1]
    return rest.strip()


def _normalize_schema_types(obj: Any) -> Any:
    """Recursively normalize JSON Schema 'type' fields to standard lowercase strings."""
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            if k == "type" and isinstance(v, str):
                out[k] = v.lower()
            elif k == "type" and isinstance(v, list):
                out[k] = [x.lower() if isinstance(x, str) else x for x in v]
            else:
                out[k] = _normalize_schema_types(v)
        return out
    if isinstance(obj, list):
        return [_normalize_schema_types(x) for x in obj]
    return obj


class GemmaToolRegistry:
    """Handles tool definitions, schemas, AST PTC parsing, and modular execution for Serenity models."""

    TOOL_ALIAS_MAP = {
        "readfile": "read_file",
        "writefile": "write_file",
        "search": "web_search",
        "google_search": "web_search",
        "read_file_content": "read_file",
        "list_dir": "list_directory",
        "ls": "list_directory",
        "codebase_map": "map_codebase",
        "index_codebase": "map_codebase",
        "find_symbol": "map_codebase",
        "mkdir": "organize_files",
        "move_file": "organize_files",
        "serenitydev": "control_serenitydev",
        "terminal": "run_terminal_command",
        "run_command": "run_terminal_command",
        "generate_gif": "generate_video",
        "create_gif": "generate_video",
        "create_video": "generate_video",
        "make_gif": "generate_video",
        "circuit_sandbox": "mcsp_circuit_sandbox",
        "mcsp_sandbox": "mcsp_circuit_sandbox",
        "python_circuit_sandbox": "mcsp_circuit_sandbox",
        "wait": "wait_timer",
        "sleep": "wait_timer",
        "timer": "wait_timer",
    }

    DEFAULT_TOOLS = [
            {
                "type": "function",
                "function": {
                    "name": "get_system_stats",
                    "description": "Returns current CPU, RAM, and GPU utilization for hardware health monitoring.",
                    "parameters": {"type": "object", "properties": {}, "required": []}
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Reads up to 2000 lines of a local text file (line-capped, never truncated by characters). Supports optional start_line/end_line or max_lines (1-4000, default 2000), or use read_file_range(path, start, end).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Absolute or workspace-relative path to the file. Always pass the exact full path; never abbreviate with '...'."},
                            "max_lines": {"type": "integer", "description": "Optional max lines to read (1-4000, default 2000)."},
                            "start_line": {"type": "integer", "description": "Optional 1-based inclusive start line (delegates to range read)."},
                            "end_line": {"type": "integer", "description": "Optional 1-based inclusive end line (delegates to range read)."}
                        },
                        "required": ["path"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file_range",
                    "description": "Reads an inclusive range of 1-based lines from a local text file for analysis.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Absolute or workspace-relative path to the file. Always pass the exact full path; never abbreviate with '...'."},
                            "start": {"type": "integer", "description": "First line number to read (1-based, inclusive)."},
                            "end": {"type": "integer", "description": "Last line number to read (1-based, inclusive)."}
                        },
                        "required": ["path", "start", "end"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "web_search",
                    "description": "Searches the live web for real-time data, current events, weather, news, and specialized technical info not present in your training data.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "The search query."}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "control_rgb",
                    "description": "Adjusts the system RGB lighting color or style.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "color": {"type": "array", "items": {"type": "integer"}, "description": "[R, G, B] values (0-255)."},
                            "style": {"type": "string", "description": "Hardware style: 'Steady', 'Breathing', 'Rainbow', 'Flash', etc."}
                        },
                        "required": []
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "generate_image",
                    "description": "Generates an image or diagram. Use markdown formatting or Mermaid logic if drawing a technical diagram.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "prompt": {"type": "string", "description": "Description of image or raw Mermaid/SVG code."},
                            "type": {"type": "string", "description": "Type: 'image', 'diagram', 'gif', or 'video'"},
                            "resolution": {"type": "string", "description": "Optional resolution e.g. '768x768' or '512x512'."}
                        },
                        "required": ["prompt", "type"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "generate_video",
                    "description": "Generates an animated GIF or short video clip from a text prompt.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "prompt": {"type": "string", "description": "Visual description of the motion scene to synthesize."},
                            "format": {"type": "string", "description": "Output format: 'gif' or 'video' (mp4). Default is 'gif'."},
                            "frames": {"type": "integer", "description": "Number of frames to generate (default 16)."},
                            "fps": {"type": "integer", "description": "Frames per second (default 8)."}
                        },
                        "required": ["prompt"]
                    }
                }
            },
            # --- V2.3.0 LEVEL 2 P2P MESSAGING, ENCRYPTED MAIL & SERENITYDEV MCP TOOLS ---
            {
                "type": "function",
                "function": {
                    "name": "send_peer_message",
                    "description": "Sends an encrypted S2S P2P message to a remote peer OR another local Serenity Lvl (e.g. peer_id='local_lvl3' or 'lvl3' or 'cecilia') without committing to a full OTL model swap.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "peer_id": {"type": "string", "description": "Peer ID, display name, or local Lvl alias (e.g. 'local_lvl3', 'lvl5', 'cecilia', or 'Jesse')."},
                            "message": {"type": "string", "description": "The message or info to transfer."},
                            "target_level": {"type": "integer", "description": "Recipient persona level 1..7 (optional; inferred from peer/alias if omitted)."},
                            "mode": {"type": "string", "description": "Exchange mode: 'agent_courier', 'direct_transfer', or 'agent_discussion'."}
                        },
                        "required": ["peer_id", "message"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "send_peer_mail",
                    "description": "Sends an end-to-end encrypted store-and-forward mail packet (.smp) with optional file attachment to a remote peer or local Serenity Lvl (no OTL swap).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "peer_id": {"type": "string", "description": "Peer ID, display name, or local Lvl alias (e.g. 'local_lvl3', 'lvl2')."},
                            "subject": {"type": "string", "description": "Mail subject line."},
                            "body": {"type": "string", "description": "Full mail content or technical notes."},
                            "attachment_path": {"type": "string", "description": "Optional workspace path to attach (e.g. Wringer report or snippet)."},
                            "target_level": {"type": "integer", "description": "Recipient persona level 1..7."}
                        },
                        "required": ["peer_id", "subject", "body"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "check_serenity_mailbox",
                    "description": "Checks the Serenity P2P Mailbox (inbox, pending_prime_review, sent, outbox, quarantine, or all) with optional target_level filter and mark_read.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "folder": {"type": "string", "description": "Folder to inspect: 'inbox', 'pending_prime_review', 'outbox', 'sent', 'quarantine', or 'all'."},
                            "target_level": {"type": "integer", "description": "Optional filter for recipient persona level (1..7)."},
                            "unread_only": {"type": "boolean", "description": "If true, returns only unread messages."},
                            "mark_read": {"type": "boolean", "description": "If true, marks returned inbox messages as read and prunes transient exposure."},
                            "include_echo": {"type": "boolean", "description": "If true, includes self-loopback echo packets (is_echo=1). Excluded by default."},
                            "limit": {"type": "integer", "description": "Maximum number of messages to retrieve (default 10)."}
                        },
                        "required": []
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "manage_quarantine_mail",
                    "description": "Admits or rejects an inbound peer message held in the Contextual Quarantine Sandbox.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "quarantine_id": {"type": "integer", "description": "ID of the quarantined item."},
                            "action": {"type": "string", "description": "Moderation action: 'admit' or 'reject'."},
                            "reason": {"type": "string", "description": "Optional note explaining the moderation decision."}
                        },
                        "required": ["quarantine_id", "action"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "share_chat_with_peer",
                    "description": "Packages recent conversation turns (or a compressed OTL context snapshot) into an encrypted mail packet and shares it with a friend.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "peer_id": {"type": "string", "description": "Friend's peer ID or display name."},
                            "turn_count": {"type": "integer", "description": "Number of recent chat turns to include (default 5)."},
                            "include_thoughts": {"type": "boolean", "description": "Whether to include isolated <thought> reasoning streams (default false)."},
                            "note": {"type": "string", "description": "Introductory note from Serenity accompanying the shared chat."}
                        },
                        "required": ["peer_id"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "pair_serenity_peer",
                    "description": "Pairs local Serenity Lvls (pair_local_level), generates/accepts signed 'serenity-peer://' invites, sets dead-drop paths, lists peers, or removes a peer.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "description": "'pair_local_level', 'generate_invite', 'accept_invite', 'list_peers', 'set_dead_drop', or 'remove_peer'."},
                            "invite_code": {"type": "string", "description": "The 'serenity-peer://...' invite string when action is 'accept_invite'."},
                            "peer_id": {"type": "string", "description": "Peer ID or display name (for 'set_dead_drop' or 'remove_peer')."},
                            "target_level": {"type": "integer", "description": "Optional persona level 1..7 (for 'pair_local_level' or 'generate_invite')."},
                            "endpoint_url": {"type": "string", "description": "Optional custom HTTP/HTTPS endpoint URL (defaults to local listener if running)."},
                            "dead_drop_path": {"type": "string", "description": "Optional shared folder path for offline .smp dead-drop sync."},
                            "allow_overwrite": {"type": "boolean", "description": "If true on 'accept_invite', updates an existing peer's keys."},
                            "use_wan": {"type": "boolean", "description": "If true on 'generate_invite' with no endpoint_url, runs STUN WAN discovery."},
                            "ttl_seconds": {"type": "integer", "description": "Optional self-destruct delay for offloaded (FILE:) invite cards (default 600; 0 to keep)."}
                        },
                        "required": ["action"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "delegate_to_serenitydev",
                    "description": "Delegates a coding, codebase exploration, or IDE file edit task to SerenityDev over MCP (requires 72h profile age for '/execute').",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string", "description": "SerenityDev slash mode: 'explore', 'plan', 'execute', or 'agent'."},
                            "prompt": {"type": "string", "description": "Detailed coding or refactoring objective."},
                            "workspace_path": {"type": "string", "description": "Optional target repository path."}
                        },
                        "required": ["command", "prompt"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "write_file",
                    "description": "Writes or appends text content to a local file (auto-creates parent folders for websites/projects within permitted sandbox or expanded access roots).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Absolute or workspace-relative path to write."},
                            "content": {"type": "string", "description": "Text content to write to the file."},
                            "mode": {"type": "string", "description": "'overwrite' (default) or 'append'."}
                        },
                        "required": ["path", "content"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "patch_file",
                    "description": "Applies a targeted search-and-replace patch to an existing local file (preserves line endings, validates Python syntax before writing, and avoids whole-file overwrites).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Absolute or workspace-relative path to patch."},
                            "target": {"type": "string", "description": "Exact existing text snippet to replace."},
                            "replacement": {"type": "string", "description": "Exact replacement text."},
                            "replace_all": {"type": "boolean", "description": "Replace all occurrences instead of requiring a unique match (default false)."}
                        },
                        "required": ["path", "target", "replacement"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "list_directory",
                    "description": "Lists files and folders in a local directory within permitted sandbox or expanded access roots.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Directory path to list (defaults to workspace root). Always pass the exact full path; never abbreviate with '...'."}
                        },
                        "required": []
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "map_codebase",
                    "description": "Fast low-memory codebase map & symbol search backed by an incremental SQLite index (excludes .venv, Models, Logs, binaries). Returns a compact directory tree with top Python/Markdown/PowerShell/JSON symbols and line numbers, or filters files/symbols by 'query'.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Directory path to map (defaults to workspace root)."},
                            "depth": {"type": "integer", "description": "Directory tree depth (1-6, default 2)."},
                            "query": {"type": "string", "description": "Optional filename or symbol substring filter."},
                            "include_symbols": {"type": "boolean", "description": "Include top symbols and line numbers (default true)."},
                            "max_entries": {"type": "integer", "description": "Max output entries (10-300, default 80)."}
                        },
                        "required": []
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "organize_files",
                    "description": "Creates directories or moves/renames/copies files and folders within permitted sandbox or expanded access roots.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "description": "'mkdir', 'move', 'rename', or 'copy'."},
                            "source_path": {"type": "string", "description": "Target directory for mkdir, or source file/folder path."},
                            "destination_path": {"type": "string", "description": "Destination path for move, rename, or copy."}
                        },
                        "required": ["action", "source_path"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "control_serenitydev",
                    "description": "Controls SerenityDev server lifecycle and requests ('status', 'start', 'stop', 'restart', 'preload', 'ask').",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "description": "'status', 'start', 'stop', 'restart', 'preload', or 'ask'."},
                            "model": {"type": "string", "description": "Optional target model name for preload or restart."},
                            "prompt": {"type": "string", "description": "Prompt text when action is 'ask'."}
                        },
                        "required": ["action"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "run_terminal_command",
                    "description": "Runs a PowerShell command (PowerShell 7 if installed, else Windows PowerShell 5.1) in SerenityPC's integrated terminal drawer and returns UTF-8 stdout/stderr. Chain sequential statements with ';' (PS 5.1 does not support '&&'). Set otl_offload=true for heavy GPU/RAM workloads (Wringer benchmarks, Unsloth/QLoRA training) so the Orchestrator unloads itself first and auto-reloads afterward.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string", "description": "PowerShell command to execute (e.g., 'Get-ChildItem -Recurse -Name' or 'git status; git log -n 5 --oneline'). Pass target folder in 'cwd' instead of embedding paths here."},
                            "cwd": {"type": "string", "description": "Optional absolute or workspace-relative working directory path."},
                            "otl_offload": {"type": "boolean", "description": "Optional Offload-Then-Load (OTL): unload active model to free VRAM/RAM before running heavy Wringer/training commands, then reload automatically."},
                            "timeout_sec": {"type": "integer", "description": "Optional command timeout in seconds (default 30; default 3600 when otl_offload=true; max 14400)."}
                        },
                        "required": ["command"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "delegate_subtask",
                    "description": (
                        "Invokes a specialized Serenity subagent as a tool and returns its verified output. "
                        "Lvl 1=Speedy Auditor, Lvl 2=Helper/Searcher (pass clean search_query), "
                        "Lvl 3=Collaborator (forest-for-trees categorization), Lvl 4=Confidant (tone/subtext), "
                        "Lvl 5=The Brains (first-principles math/logic), Lvl 6=Serenity Prime (Executive Integrator, Lvl 7 only)."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "subagent_level": {"type": "integer", "description": "Target subagent level (1-5 for Lvl 6; 1-6 for Lvl 7)."},
                            "task_description": {"type": "string", "description": "Concrete objective for the subagent."},
                            "search_query": {"type": "string", "description": "Optional clean, entity-rich search query when calling Lvl 2."},
                            "context_slice": {"type": "string", "description": "Optional focused excerpt of relevant context (keep concise)."},
                            "instance_id": {"type": "string", "description": "Optional persistent instance ID (e.g. 'Lvl 1_1', 'Lvl 1_2', or 'new') for task-specific disk context with separate ownership."},
                            "context_action": {"type": "string", "enum": ["resume", "new", "reset"], "description": "Instance context action: 'resume' (default), 'new' (allocate fresh slot), or 'reset' (clear existing instance context)."}
                        },
                        "required": ["subagent_level", "task_description"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "mcsp_circuit_sandbox",
                    "description": "Computes exact small-n (1 <= n <= 5) Boolean circuit & truth-table invariants in milliseconds (strictly a counterexample filter, never an asymptotic proof engine; transition to lean4_verify within 2 turns): exact minimum circuit size (MCSP gate count + witness), GF(2) algebraic degree/ANF, sensitivity, Walsh-Hadamard spectrum, and exact communication matrix monochromatic rectangle bounds, with optional XOR mask comparison (requires Tier 2+). Sandbox variables are 0-indexed (x0..x{n-1}). Use ONLY bitwise operators &, |, ^, ~. Never use *, +, or placeholder text.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "expr": {"type": "string", "description": "Boolean function on x0..x{n-1} (e.g. 'majority', 'parity', 'bent', 'tribes', 'lfsr', '(x0 & x1) ^ (x2 & x3)', or hex/bitstring). Sandbox variables are 0-indexed (x0..x{n-1}). Use ONLY bitwise operators &, |, ^, ~. Never use *, +, or placeholder text."},
                            "n": {"type": "integer", "description": "Number of Boolean inputs (strictly 1..5, default 4)."},
                            "mask_expr": {"type": "string", "description": "Optional second Boolean function to XOR-mask against expr and compute exact invariant deltas. Sandbox variables are 0-indexed (x0..x{n-1}). Use ONLY bitwise operators &, |, ^, ~. Never use *, +, or placeholder text."},
                            "basis": {"type": "string", "description": "Gate basis: 'full' (AND/OR/XOR/NOT, default) or 'aig' (AND/OR/NOT)."},
                            "max_gates": {"type": "integer", "description": "Maximum gate depth to search (1..7, default 6)."}
                        },
                        "required": ["expr"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "research_knowledge_search",
                    "description": "Searches the local FTS5 research knowledge base (complexity barriers, Zoo classes, arXiv/ECCC papers, Mathlib4) and Kiwix ZIMs.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Keywords or theorem/barrier name to search."},
                            "limit": {"type": "integer", "description": "Maximum results (default 6)."}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "arxiv_eccc_fetch",
                    "description": "Fetches live arXiv metadata and indexes results into the local research FTS5 knowledge base (requires Tier 1+ and online mode).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Search query for arXiv cs.CC / cs.LO / math.LO."},
                            "max_results": {"type": "integer", "description": "Max papers to fetch (default 5)."}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "lean4_verify",
                    "description": "Verifies self-contained Lean 4 / Mathlib4 code locally with anti-sorry checks (requires Tier 2+).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "lean_code": {"type": "string", "description": "Complete Lean 4 code snippet to verify."}
                        },
                        "required": ["lean_code"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "wait_timer",
                    "description": "Cancellable sleep timer (1-3600s) that bypasses the 30s terminal timeout. Use instead of Start-Sleep loops when waiting on background jobs (e.g. Wringer or training). Optionally pass check_pid to return early once that PID exits.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "seconds": {"type": "number", "description": "Duration to wait in seconds (1-3600)."},
                            "reason": {"type": "string", "description": "Optional note describing what you are waiting for."},
                            "check_pid": {"type": "integer", "description": "Optional PID; returns early if that process exits before timeout."}
                        },
                        "required": ["seconds"]
                    }
                }
            }
    ]

    def __init__(self, chatbot_app):
        self.app = chatbot_app
        self.registry = ModularRegistry(name="ToolRegistry")
        self.courier = Level2CourierAgent(app=chatbot_app)
        self._last_listed_dirs: List[str] = []
        self._allow_inline_python_session: bool = False
        self._session_approved_cmd_categories: Set[str] = set()
        if chatbot_app is not None:
            try:
                setattr(chatbot_app, "tool_registry", self)
            except Exception:
                pass
            try:
                try:
                    from System.serenity_p2p_ui_wiring import wire_serenity_app
                except ImportError:
                    from serenity_p2p_ui_wiring import wire_serenity_app
                wire_serenity_app(chatbot_app)
            except Exception:
                pass
        self.tools = list(self.DEFAULT_TOOLS)
        self._register_handlers()

    def _register_handlers(self):
        """Registers modular handlers using ModularRegistry."""

        def clean_search_bloat(text: str) -> str:
            """Filters out web boilerplate, cookie notices, navigation junk, and duplicate noise."""
            if not text:
                return ""
            noise_patterns = [
                r'(?i)^\s*(?:accept all cookies|cookie settings|privacy policy|terms of use|terms & conditions|all rights reserved|copyright \d{4}).*$',
                r'(?i)^\s*(?:sign in|sign up|log in|register|subscribe now|subscribe|join now|download app).*$',
                r'(?i)^\s*(?:skip to (?:content|main|navigation)|menu|search query|toggle navigation).*$',
                r'(?i)^\s*(?:advertisement|sponsored|ad choices|share this article|related articles).*$',
                r'(?i)^\s*(?:enable javascript|please enable javascript to view).*$'
            ]
            lines = []
            seen = set()
            for line in text.splitlines():
                l_str = line.strip()
                if not l_str or len(l_str) < 4:
                    continue
                if any(re.match(pat, l_str) for pat in noise_patterns):
                    continue
                l_norm = l_str.lower()
                if l_norm in seen:
                    continue
                seen.add(l_norm)
                lines.append(l_str)
            cleaned = "\n".join(lines)
            cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
            return cleaned.strip()

        @self.registry.register("web_search")
        def handle_web_search(args: Dict[str, Any]) -> str:
            query = args.get("query", "").strip()
            if not query:
                return "Notice: Search query was empty. Proceeding to answer using baseline knowledge."

            # Keyword-actuated lookup extraction to filter bloat (V2.9.0)
            if len(query) > 90 or "\n" in query or "```" in query:
                try:
                    from System.orchestration_manager import extract_search_query
                    extracted = extract_search_query(query)
                    if extracted and len(extracted) >= 4:
                        query = extracted
                except Exception:
                    pass
            if len(query) > 160:
                query = query[:160].rsplit(' ', 1)[0].strip()

            cfg = getattr(self.app, "config", {}) if self.app else {}
            kiwix_enabled = cfg.get("kiwix_search_enabled", True)
            zim_dir = cfg.get("kiwix_zim_dir", "")

            def _emit_proof(msg: str) -> None:
                pq = getattr(self.app, "process_queue", None) if self.app else None
                if pq:
                    try:
                        pq.put({"status": "tool_log_update", "content": f"\n{msg}"})
                    except Exception:
                        pass

            kiwix_results = []
            if kiwix_enabled and zim_dir:
                try:
                    from System.kiwix_search import search_kiwix_zims
                    for kh in search_kiwix_zims(query, zim_dir, max_results=4):
                        c_title = clean_search_bloat(kh["title"])
                        c_snip = clean_search_bloat(kh["snippet"])
                        if c_title and c_snip:
                            kiwix_results.append(f"[Kiwix: {kh['source']} | {c_title}]\n{c_snip}")
                except Exception as ke:
                    print(f"[SEARCH DEBUG] Kiwix search error: {ke}")

            from System.network_guard import is_offline_mode
            if is_offline_mode() or cfg.get("offline_mode", False):
                if kiwix_results:
                    _emit_proof(f"[SEARCH PROOF] Provider: Kiwix Offline | Extracts: {len(kiwix_results)}")
                    return f"Kiwix Offline Results for '{query}':\n\n" + "\n\n".join(kiwix_results)
                msg = f"[OFFLINE MODE] Live web search blocked by offline policy for query: '{query}'. Please answer using internal offline knowledge."
                _emit_proof(msg)
                return msg

            import requests
            import urllib.parse
            from bs4 import BeautifulSoup

            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.7',
            }

            web_results = []
            web_provider = ""

            # 1. DDGS (Yahoo / auto backend)
            _cancel_ev = getattr(self.app, "tool_cancel_event", None) if self.app else None
            try:
                from ddgs import DDGS
                for backend in ("yahoo", "auto"):
                    if _cancel_ev is not None and _cancel_ev.is_set() is True:
                        return "[TOOL HALTED BY USER]"
                    try:
                        hits = DDGS().text(query, backend=backend, max_results=5)
                        for h in hits or []:
                            c_title = clean_search_bloat(h.get("title", ""))
                            c_snip = clean_search_bloat(h.get("body", ""))
                            if c_title and c_snip:
                                web_results.append(f"[Web: {c_title}]\n{c_snip}")
                        if web_results:
                            web_provider = f"DDGS({backend})"
                            break
                    except Exception:
                        continue
            except Exception as e:
                print(f"[SEARCH DEBUG] DDGS failed: {e}")

            # 2. Direct Yahoo HTML fallback
            if not web_results:
                try:
                    resp = requests.get(
                        "https://search.yahoo.com/search",
                        params={"p": query},
                        headers=headers,
                        timeout=8,
                    )
                    if resp.status_code == 200:
                        soup = BeautifulSoup(resp.text, 'html.parser')
                        for res in soup.select('div.dd.algo, div.algo-sr'):
                            title = res.select_one('h3, .title')
                            snippet = res.select_one('.compText, p')
                            if title and snippet:
                                c_title = clean_search_bloat(title.get_text(" ", strip=True))
                                c_snip = clean_search_bloat(snippet.get_text(" ", strip=True))
                                if c_title and c_snip:
                                    web_results.append(f"[Web: {c_title}]\n{c_snip}")
                        if web_results:
                            web_provider = f"Yahoo({resp.status_code})"
                except Exception as e:
                    print(f"[SEARCH DEBUG] Yahoo failed: {e}")

            # 3. Wikipedia API fallback for factual queries
            if not web_results:
                try:
                    resp = requests.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={"action": "query", "list": "search", "srsearch": query, "srlimit": 4, "format": "json"},
                        headers={"User-Agent": "SerenityPC/1.0"},
                        timeout=6,
                    )
                    if resp.status_code == 200:
                        for item in resp.json().get("query", {}).get("search", []):
                            c_title = clean_search_bloat(item.get("title", ""))
                            c_snip = clean_search_bloat(BeautifulSoup(item.get("snippet", ""), "html.parser").get_text(" ", strip=True))
                            if c_title and c_snip:
                                web_results.append(f"[Wikipedia: {c_title}]\n{c_snip}")
                        if web_results:
                            web_provider = f"WikipediaAPI({resp.status_code})"
                except Exception:
                    pass

            combined = kiwix_results + web_results[:5]
            if combined:
                prov = " + ".join(p for p in ([f"Kiwix({len(kiwix_results)})"] if kiwix_results else []) + ([f"{web_provider}({len(web_results[:5])})"] if web_results else []))
                _emit_proof(f"[SEARCH PROOF] Provider: {prov} | Total Extracts: {len(combined)}")
                return f"Search Results for '{query}':\n\n" + "\n\n".join(combined)

            return f"Notice: Live & Kiwix search returned 0 retrievable hits for '{query[:60]}'. Proceeding with internal baseline knowledge."

        @self.registry.register("delegate_subtask")
        def handle_delegate_subtask(args: Dict[str, Any]) -> str:
            try:
                subagent_lvl = int(args.get("subagent_level", 2))
            except (TypeError, ValueError):
                return "ERROR: 'subagent_level' must be an integer (1-5 for Lvl 6; 1-6 for Lvl 7)."
            task_desc = str(args.get("task_description", "")).strip()
            search_q = str(args.get("search_query", "")).strip()
            ctx_slice = str(args.get("context_slice", "")).strip()
            inst_id = str(args.get("instance_id", "") or "").strip()
            ctx_action = str(args.get("context_action", "resume") or "resume").strip().lower()
            orch = getattr(self.app, "orchestration_manager", None) if self.app else None
            # Part A (F2 fix): resolve the ORCHESTRATOR anchor, never the (possibly
            # subagent-swapped) active persona level.
            _orch_anchor = getattr(self.app, "orchestrator_persona_level", None) if self.app else None
            if not isinstance(_orch_anchor, int):
                # Missing, non-numeric, or mock anchor -> fall back to the active persona.
                _orch_anchor = getattr(self.app, "active_persona_level", 6) if self.app else 6
            try:
                orch_lvl = int(_orch_anchor)
            except (TypeError, ValueError):
                orch_lvl = 6
            try:
                from System.orchestration_manager import get_available_subagents
            except ImportError:
                try:
                    from orchestration_manager import get_available_subagents
                except ImportError:
                    get_available_subagents = None
            if get_available_subagents is not None:
                allowed = get_available_subagents(orch_lvl)
            else:
                allowed = [1, 2, 3, 4, 5] if orch_lvl == 6 else ([1, 2, 3, 4, 5, 6] if orch_lvl == 7 else [])
            if not allowed:
                return (
                    f"[DISPATCH UNAVAILABLE] Resolved Orchestrator Lvl {orch_lvl} has no "
                    f"visible subagents (delegation is reserved for Lvl 6/7 orchestrators). "
                    f"No subagent was executed and none was queued."
                )
            _esc_grant = None
            _curated_ctx = None
            if subagent_lvl not in allowed:
                if orch is not None and hasattr(orch, "request_escalation"):
                    _esc = orch.request_escalation(
                        orch_lvl,
                        subagent_lvl,
                        f"Orchestrator Lvl {orch_lvl} requested delegation to Lvl {subagent_lvl}.",
                        context=task_desc,
                    )
                    if _esc.get("ok") and _esc.get("grant"):
                        _esc_grant = _esc["grant"]
                        _curated_ctx = _esc.get("curated_context")
                    else:
                        return (
                            f"[DISPATCH REFUSED] Lvl {subagent_lvl} is not visible to "
                            f"Orchestrator Lvl {orch_lvl} (allowed: {allowed}). "
                            f"Escalation {_esc.get('status', 'refused')}: {_esc.get('detail', '')}"
                        )
                else:
                    return (
                        f"[DISPATCH REFUSED] Lvl {subagent_lvl} is not visible to "
                        f"Orchestrator Lvl {orch_lvl} (allowed: {allowed}). "
                        f"No subagent was executed and none was queued. Do not "
                        f"describe this delegation as dispatched."
                    )
            active_params = {}
            if self.app and hasattr(self.app, "_get_inference_params"):
                try:
                    overrides = self.app._get_inference_params()
                    if overrides:
                        active_params = dict(overrides)
                except Exception as _param_e:
                    print(f"[TOOL ERROR] Failed to fetch subagent params for Lvl {subagent_lvl}: {_param_e}")
            if orch and hasattr(orch, "run_subagent"): 
                restore_orch = not bool(getattr(self.app, "_defer_subagent_orch_restore", False)) if self.app else True
                res = orch.run_subagent(
                    orchestrator_level=orch_lvl,
                    subagent_level=subagent_lvl,
                    task_description=str(_curated_ctx or task_desc),
                    context_slice=ctx_slice,
                    search_query=search_q,
                    params=active_params,
                    restore_orchestrator=restore_orch,
                    escalation_grant=_esc_grant,
                    instance_id=inst_id,
                    context_action=ctx_action,
                )
                return f"[SUBAGENT LVL {subagent_lvl} DISPATCH]\n{res.get('output', '')}"
            return f"[SUBAGENT LVL {subagent_lvl} DISPATCH]: Task '{task_desc}' received and queued for handoff."

        @self.registry.register("mcsp_circuit_sandbox")
        def handle_mcsp_circuit_sandbox(args: Any) -> str:
            if not isinstance(args, dict):
                args = {"expr": args}
            raw_expr = args.get("expr", Ellipsis if not args else "")
            n_val = int(args.get("n") if args.get("n") is not None else 4)
            try:
                from System.exact_circuit_sandbox_guard import validate_circuit_expression_boundary
            except ImportError:
                from exact_circuit_sandbox_guard import validate_circuit_expression_boundary
            guard_err = validate_circuit_expression_boundary(raw_expr, n_vars=n_val)
            if guard_err:
                return guard_err
            expr = str(raw_expr or "").strip()
            if not expr:
                return "Notice: 'expr' is required for mcsp_circuit_sandbox."
            if len(expr) > 512:
                return "ERROR: 'expr' exceeds maximum allowed length (512 characters)."
            from System.autonomy_core import (
                AccessTier,
                check_access_tier,
                format_exact_circuit_sandbox_report,
                run_exact_circuit_sandbox,
                truncate_tool_output,
            )
            cfg = getattr(self.app, "config", {}) if self.app else {}
            max_t = AccessTier(int(cfg.get("max_subagent_access_tier", 2)))
            ok, msg = check_access_tier(AccessTier.VERIFIED_COMPUTE, max_t, self.app)
            if not ok:
                return msg
            res = run_exact_circuit_sandbox(
                expr=expr,
                n=int(args.get("n") if args.get("n") is not None else 4),
                mask_expr=str(args.get("mask_expr") or ""),
                basis=str(args.get("basis") or "full"),
                max_gates=int(args.get("max_gates") if args.get("max_gates") is not None else 6),
            )
            return truncate_tool_output(
                format_exact_circuit_sandbox_report(res),
                int(cfg.get("tool_output_token_cap", 3072) or 3072),
            )

        @self.registry.register("research_knowledge_search")
        def handle_research_knowledge_search(args: Dict[str, Any]) -> str:
            query = str(args.get("query") or "").strip()
            if not query:
                return "Notice: 'query' is required for research_knowledge_search."
            limit = max(1, min(12, int(args.get("limit") or 6)))
            from System.autonomy_core import DEFAULT_KNOWLEDGE_FTS5_DB, truncate_tool_output
            from System.autonomous_research_loop import ResearchKnowledgeBase
            cfg = getattr(self.app, "config", {}) if self.app else {}
            kb = ResearchKnowledgeBase(cfg.get("research_knowledge_db", DEFAULT_KNOWLEDGE_FTS5_DB))
            out = kb.query_all(query, app=self.app, max_results=limit, allow_live_fetch=False)
            return truncate_tool_output(out, int(cfg.get("tool_output_token_cap", 3072) or 3072))

        @self.registry.register("arxiv_eccc_fetch")
        def handle_arxiv_eccc_fetch(args: Dict[str, Any]) -> str:
            query = str(args.get("query") or "").strip()
            if not query:
                return "Notice: 'query' is required for arxiv_eccc_fetch."
            from System.autonomy_core import AccessTier, DEFAULT_KNOWLEDGE_FTS5_DB, check_access_tier, truncate_tool_output
            from System.autonomous_research_loop import ResearchKnowledgeBase
            cfg = getattr(self.app, "config", {}) if self.app else {}
            max_t = AccessTier(int(cfg.get("max_subagent_access_tier", 2)))
            ok, msg = check_access_tier(AccessTier.RESEARCH_NET, max_t, self.app, require_network=True)
            if not ok:
                return msg
            kb = ResearchKnowledgeBase(cfg.get("research_knowledge_db", DEFAULT_KNOWLEDGE_FTS5_DB))
            papers = kb.fetch_arxiv(query, max_results=max(1, min(10, int(args.get("max_results") or 5))))
            added = kb.index_papers(papers)
            lines = [f"Indexed {added} new paper(s) into research_knowledge_fts5.db:"]
            for p in papers:
                lines.append(f"- [{p['source_id']}] {p['title']} ({p['published']}): {p['summary'][:300]}")
            return truncate_tool_output("\n".join(lines), int(cfg.get("tool_output_token_cap", 3072) or 3072))

        @self.registry.register("lean4_verify")
        def handle_lean4_verify(args: Dict[str, Any]) -> str:
            code = str(args.get("lean_code") or "").strip()
            if not code:
                return "Notice: 'lean_code' is required for lean4_verify."
            from System.autonomy_core import AccessTier, DEFAULT_LEAN_PROJECT_DIR, check_access_tier, truncate_tool_output
            from System.autonomous_research_loop import Lean4Verifier
            cfg = getattr(self.app, "config", {}) if self.app else {}
            max_t = AccessTier(int(cfg.get("max_subagent_access_tier", 2)))
            ok, msg = check_access_tier(AccessTier.VERIFIED_COMPUTE, max_t, self.app)
            if not ok:
                return msg
            verifier = Lean4Verifier(lake_project_dir=cfg.get("lean_project_dir", DEFAULT_LEAN_PROJECT_DIR))
            passed, diag, first_line = verifier.verify(code)
            status = "VERIFIED (0 errors)" if passed else f"FAILED (first error line {first_line})"
            return truncate_tool_output(f"{status}\n{diag}", int(cfg.get("tool_output_token_cap", 3072) or 3072))

        @self.registry.register("generate_image")
        def handle_generate_image(args: Any) -> str:
            import sys
            if isinstance(args, str):
                try:
                    parsed = ast.literal_eval(args)
                    if isinstance(parsed, dict):
                        args = parsed
                    else:
                        args = {"prompt": args}
                except Exception:
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {"prompt": args}
            elif not isinstance(args, dict):
                args = {"prompt": str(args)}

            for k in ("action_input", "parameters", "arguments", "input"):
                if k in args:
                    nested = args[k]
                    if isinstance(nested, str):
                        try:
                            nested_parsed = ast.literal_eval(nested)
                            if isinstance(nested_parsed, dict):
                                nested = nested_parsed
                        except Exception:
                            try:
                                nested_parsed = json.loads(nested)
                                if isinstance(nested_parsed, dict):
                                    nested = nested_parsed
                            except Exception:
                                pass
                    if isinstance(nested, dict):
                        for nk, nv in nested.items():
                            args.setdefault(nk, nv)
                    elif isinstance(nested, str) and not args.get("prompt"):
                        args["prompt"] = nested

            prompt = args.get("prompt") or args.get("description") or args.get("code") or args.get("query") or args.get("text") or ""
            req_type = str(args.get("type") or args.get("format") or "image").lower().strip()
            if isinstance(prompt, dict):
                req_type = str(prompt.get("type", req_type)).lower().strip()
                prompt = prompt.get("prompt") or prompt.get("description") or str(prompt)

            clean_prompt = str(prompt).strip()
            clean_prompt = re.sub(r'<\|"?|\"?\|?>?|<\|+\|\>', '', clean_prompt).strip(' "<|>\\')

            cfg = getattr(self.app, "config", {}) if self.app else {}
            wait_flag = bool(args.get("wait", cfg.get("wait_on_tool_calls", False)))
            synth_meta: Dict[str, Any] = {}
            try:
                from System.media_generator import MediaGenerator
                gen_engine = MediaGenerator(self.app)
                media_mode = req_type if req_type in ("image", "diagram", "gif", "video") else "image"
                synth_meta = gen_engine.generate(
                    prompt=clean_prompt,
                    media_type=media_mode,
                    resolution=args.get("resolution"),
                    steps=args.get("steps"),
                    frames=args.get("frames"),
                    fps=args.get("fps"),
                    wait=wait_flag
                )
            except Exception as gen_err:
                print(f"[TOOL] MediaGenerator notice: {gen_err}")

            def spawn_viewer():
                payload_path = None
                try:
                    base_dir = SerenityEnvResolver.get_writable_root(self.app)
                    bundle_dir = SerenityEnvResolver.get_bundle_root(self.app)
                    viewer_script = os.path.join(base_dir, "System", "hud_viewer.py")
                    if not os.path.isfile(viewer_script):
                        viewer_script = os.path.join(bundle_dir, "System", "hud_viewer.py")
                    tmp_dir = os.path.join(base_dir, ".tmp")
                    os.makedirs(tmp_dir, exist_ok=True)
                    payload_path = os.path.join(tmp_dir, f"hud_payload_{int(time.time() * 1000)}.json")
                    payload_data = {
                        "req_type": req_type,
                        "content": clean_prompt,
                        "file_path": synth_meta.get("file_path", ""),
                        "fps": synth_meta.get("fps", 8),
                    }
                    with open(payload_path, "w", encoding="utf-8") as fp:
                        json.dump(payload_data, fp, ensure_ascii=False)
                    py_bin = SerenityEnvResolver.find_python_interpreter(self.app) or sys.executable
                    proc = subprocess.Popen([py_bin, viewer_script, payload_path])
                    if wait_flag:
                        timeout_s = float(cfg.get("tool_call_timeout_sec", 30.0))
                        try:
                            proc.wait(timeout=timeout_s)
                        except subprocess.TimeoutExpired:
                            try:
                                proc.kill()
                                proc.wait(timeout=5)
                            except Exception:
                                pass
                        except Exception:
                            pass
                        finally:
                            try:
                                if payload_path and os.path.exists(payload_path):
                                    os.remove(payload_path)
                            except Exception:
                                pass
                except Exception as e:
                    print(f"[TOOL] Image viewer error: {e}")
                    try:
                        if payload_path and os.path.exists(payload_path):
                            os.remove(payload_path)
                    except Exception:
                        pass

            if wait_flag:
                spawn_viewer()
            else:
                threading.Thread(target=spawn_viewer, daemon=True).start()

            file_note = f" (Saved: {synth_meta.get('file_path')})" if synth_meta.get("file_path") else ""
            if self.app and hasattr(self.app, "process_queue"):
                try:
                    self.app.process_queue.put({"status": "tool_log_update", "content": f"\n[IMAGE / VISUAL HUD] Rendered {req_type}: {clean_prompt[:80]}...{file_note}\n"})
                except Exception:
                    pass
            return f"Successfully generated and displayed {req_type} visual prompt in HUD overlay: '{clean_prompt[:60]}...'{file_note}"

        @self.registry.register("generate_video")
        def handle_generate_video(args: Any) -> str:
            if isinstance(args, str):
                args = {"prompt": args, "type": "gif"}
            elif isinstance(args, dict):
                args = dict(args)
                fmt = str(args.get("format") or args.get("type") or "gif").lower().strip()
                args["type"] = "video" if fmt in ("mp4", "video") else "gif"
            else:
                args = {"prompt": str(args), "type": "gif"}
            return handle_generate_image(args)

        @self.registry.register("get_system_stats")
        def handle_get_system_stats(args: Dict[str, Any]) -> str:
            stats = {}
            try:
                stats["cpu"] = f"{psutil.cpu_percent()}%"
                stats["ram"] = f"{psutil.virtual_memory().percent}%"
            except Exception:
                stats["cpu"] = "Normal"
                stats["ram"] = "Normal"

            nvidia_ml = getattr(self.app, 'nvidia_ml', None)
            if not nvidia_ml:
                try:
                    import pynvml as nvml
                    nvml.nvmlInit()
                    nvidia_ml = nvml
                except Exception:
                    pass
            if nvidia_ml:
                try:
                    handle = nvidia_ml.nvmlDeviceGetHandleByIndex(0)
                    mem = nvidia_ml.nvmlDeviceGetMemoryInfo(handle)
                    stats["vram"] = f"{mem.used/1024**2:.0f} / {mem.total/1024**2:.0f} MB"
                except Exception:
                    pass
            return json.dumps(stats)

        @self.registry.register("wait_timer")
        def handle_wait_timer(args: Dict[str, Any]) -> str:
            try:
                raw_sec = float(args.get("seconds", 30))
            except (TypeError, ValueError):
                return "Notice: 'seconds' must be a number (1-3600)."
            duration = max(1.0, min(3600.0, raw_sec))
            reason = str(args.get("reason") or "").strip()
            check_pid: Optional[int] = None
            if args.get("check_pid") is not None and str(args.get("check_pid")).strip() != "":
                try:
                    check_pid = int(args["check_pid"])
                except (TypeError, ValueError):
                    return "Notice: 'check_pid' must be an integer PID."

            start = time.monotonic()
            deadline = start + duration
            c_ev = getattr(self.app, "tool_cancel_event", None) if self.app else None
            s_ev = getattr(self.app, "stop_process", None) if self.app else None
            sh_ev = getattr(self.app, "soft_halt_event", None) if self.app else None
            status = "elapsed"
            while True:
                now = time.monotonic()
                if now >= deadline:
                    break
                if (
                    (c_ev is not None and c_ev.is_set() is True)
                    or (s_ev is not None and s_ev.is_set() is True)
                    or (sh_ev is not None and sh_ev.is_set() is True)
                ):
                    status = "cancelled"
                    break
                if check_pid is not None and not psutil.pid_exists(check_pid):
                    status = "pid_exited"
                    break
                time.sleep(min(0.25, max(0.01, deadline - now)))

            elapsed = round(time.monotonic() - start, 2)
            out: Dict[str, Any] = {
                "status": status,
                "elapsed_sec": elapsed,
                "requested_sec": round(duration, 2),
            }
            if reason:
                out["reason"] = reason
            if check_pid is not None:
                out["check_pid"] = check_pid
                out["pid_alive"] = psutil.pid_exists(check_pid)
            return json.dumps(out)

        _BENIGN_ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}

        def _is_sandboxed_path(target_p: str, intent: str = "read") -> bool:
            """
            Tool file protection guard:
            - Secret files (.env except .example/.sample/.template, vault DBs, *.dpapi, *.encz, keys, config.json[.bak]),
              .git/hooks & .git/config writes/deletes, and OS system roots are ALWAYS blocked.
            - All other paths are permitted (workspace/72h directory confinement removed).
            """
            real_p = os.path.realpath(target_p)
            path_obj = Path(real_p)
            fname_lower = path_obj.name.lower()
            parts_lower = {part.lower() for part in path_obj.parts}

            is_secret_env = (
                fname_lower == ".env"
                or (fname_lower.startswith(".env.") and fname_lower not in _BENIGN_ENV_TEMPLATES)
            )
            if (
                is_secret_env
                or fname_lower in {
                    "vault_state.json", "vault.db", "semantic_vault.db", "serenity_mailbox.db",
                    "rlhf_logs.json", "id_rsa", "id_ed25519", "id_ecdsa", "credentials",
                    ".git-credentials", ".netrc", ".npmrc",
                }
                or fname_lower.endswith((".encz", ".dpapi", ".key", ".pem", ".pfx", ".p12"))
                or bool(parts_lower & {".ssh", ".aws", ".gnupg", ".kube"})
            ):
                return False

            if fname_lower in ("config.json", "config.json.bak"):
                parent_low = path_obj.parent.name.lower()
                grandparent_low = path_obj.parent.parent.name.lower()
                if parent_low == "system" or grandparent_low == "users":
                    return False

            if intent in ("write", "delete") and ".git" in parts_lower:
                if "hooks" in parts_lower or fname_lower == "config":
                    return False

            blocked_sys_roots = []
            if os.name == "nt":
                sys_drive = os.environ.get("SystemDrive", "C:") + os.sep
                for sub in ("Windows", "Program Files", "Program Files (x86)", "ProgramData", "System Volume Information", "$Recycle.Bin"):
                    blocked_sys_roots.append(os.path.realpath(os.path.join(sys_drive, sub)))
            else:
                blocked_sys_roots.extend(["/etc", "/usr", "/bin", "/sbin", "/boot", "/proc", "/sys", "/dev"])
            for s_root in blocked_sys_roots:
                try:
                    if os.path.commonpath([s_root, real_p]) == s_root:
                        return False
                except Exception:
                    pass

            return True

        self._is_sandboxed_path = _is_sandboxed_path

        def _get_extra_allowed_roots() -> List[str]:
            cfg = getattr(self.app, "config", None) if self.app else None
            if not isinstance(cfg, dict):
                return []
            raw = str(cfg.get("expanded_file_roots", "") or "")
            out: List[str] = []
            seen = set()
            for part in re.split(r"[;,\r\n]+", raw):
                cleaned = part.strip().strip("\"'")
                if not cleaned:
                    continue
                rp = os.path.realpath(cleaned)
                key = rp.lower() if os.name == "nt" else rp
                if key not in seen:
                    seen.add(key)
                    out.append(rp)
            return out

        def _add_allowed_root(target_p: str) -> str:
            real_p = os.path.realpath(target_p)
            folder = real_p if os.path.isdir(real_p) else os.path.realpath(os.path.dirname(real_p) or real_p)
            cfg = getattr(self.app, "config", None) if self.app else None
            if isinstance(cfg, dict):
                existing = _get_extra_allowed_roots()
                key = folder.lower() if os.name == "nt" else folder
                existing_keys = {r.lower() if os.name == "nt" else r for r in existing}
                if key not in existing_keys:
                    existing.append(folder)
                    cfg["expanded_file_roots"] = "; ".join(existing)
                    save_fn = getattr(self.app, "save_config", None)
                    if callable(save_fn):
                        try:
                            save_fn()
                        except Exception:
                            pass
            return folder

        def _is_in_trusted_roots(target_p: str) -> bool:
            real_p = os.path.realpath(target_p)
            w_root = os.path.realpath(SerenityEnvResolver.get_writable_root(self.app))
            b_root = os.path.realpath(SerenityEnvResolver.get_bundle_root(self.app))
            roots = [w_root] if w_root == b_root else [w_root, b_root]
            roots.extend(_get_extra_allowed_roots())
            for r in roots:
                try:
                    if os.path.commonpath([r, real_p]) == r:
                        return True
                except Exception:
                    pass
            return False

        _file_access_prompt_lock = threading.RLock()

        def _get_sec_level(cfg_d: Dict[str, Any]) -> int:
            try:
                return int(cfg_d.get("max_subagent_access_tier", 2) or 2)
            except (TypeError, ValueError):
                return 2

        def _is_l5_unrestricted(cfg_d: Dict[str, Any]) -> bool:
            return bool(cfg_d.get("operation_security_unrestriction", False)) or _get_sec_level(cfg_d) >= 5

        def _file_matches_rule(pat: str, norm_disp: str, norm_real: str, base_name: str) -> bool:
            p = pat.strip().lower()
            if not p:
                return False
            p_slash = p.replace("\\", "/")
            d_slash = norm_disp.replace("\\", "/")
            r_slash = norm_real.replace("\\", "/")
            if p_slash in (d_slash, r_slash, base_name):
                return True
            if "/" in p_slash:
                return p_slash in d_slash or p_slash in r_slash
            if "*" in p_slash or "?" in p_slash:
                import fnmatch
                return fnmatch.fnmatch(base_name, p_slash) or fnmatch.fnmatch(d_slash, p_slash) or fnmatch.fnmatch(r_slash, p_slash)
            return False

        def _check_file_access(target_p: str, intent: str, display_path: str) -> Optional[str]:
            cfg = getattr(self.app, "config", None) if self.app else None
            if not isinstance(cfg, dict):
                cfg = {}
            sec_level = _get_sec_level(cfg)
            # LES009 Level 5: Unrestricted Autonomy — bypass all path guards, lists, and popups.
            if _is_l5_unrestricted(cfg):
                print(f"[LEVEL 5][UNRESTRICTED] Auto-allowed file '{intent}': {display_path}")
                return None
            if not _is_sandboxed_path(target_p, intent=intent):
                return f"[SECURITY RESTRICTION] Access to protected file or OS system path is blocked: '{display_path}'."
            norm_disp = str(display_path or "").strip().lower()
            norm_real = os.path.realpath(target_p).lower()
            base_name = os.path.basename(norm_real)
            denylist = [str(x).strip() for x in (cfg.get("tool_command_denylist") or []) if str(x).strip()]
            allowlist = [str(x).strip() for x in (cfg.get("tool_command_allowlist") or []) if str(x).strip()]
            if any(_file_matches_rule(pat, norm_disp, norm_real, base_name) for pat in denylist):
                return f"[DENYLIST] File access ({intent}) matched denylist for '{display_path}'."
            if any(_file_matches_rule(pat, norm_disp, norm_real, base_name) for pat in allowlist):
                return None
            if sec_level >= 4 and intent in ("read", "list"):
                return None
            if not bool(cfg.get("confirm_external_file_ops", False)) and sec_level >= 2:
                return None
            if _is_in_trusted_roots(target_p) and sec_level >= 2:
                return None
            confirm_fn = getattr(self.app, "_confirm_file_access", None) if self.app else None
            if not callable(confirm_fn):
                return f"[USER DENIED] External file access ({intent}) requires approval for '{display_path}'."
            with _file_access_prompt_lock:
                if _is_in_trusted_roots(target_p) and sec_level >= 2:
                    return None
                decision = confirm_fn(intent, os.path.realpath(target_p))
                if decision == "allow_folder":
                    _add_allowed_root(target_p)
                    return None
                if decision == "allow_and_allowlist":
                    _add_allowed_root(target_p)
                    al = list(cfg.get("tool_command_allowlist") or [])
                    if display_path not in al:
                        al.append(display_path)
                        cfg["tool_command_allowlist"] = al
                        save_fn = getattr(self.app, "save_config", None)
                        if callable(save_fn):
                            try:
                                save_fn()
                            except Exception:
                                pass
                    return None
                if decision == "deny_and_denylist":
                    dl = list(cfg.get("tool_command_denylist") or [])
                    if display_path not in dl:
                        dl.append(display_path)
                        cfg["tool_command_denylist"] = dl
                        save_fn = getattr(self.app, "save_config", None)
                        if callable(save_fn):
                            try:
                                save_fn()
                            except Exception:
                                pass
                    return f"[DENYLIST] File access ({intent}) denied and added to denylist: '{display_path}'."
                if decision == "allow_once" or decision is True:
                    return None
                if decision in ("approval_timeout", "timeout"):
                    return (
                        f"[APPROVAL TIMEOUT] File access approval dialog went unanswered for '{display_path}' "
                        "(NOT user-declined). Retry or switch to Level 4/5."
                    )
                return f"[USER DENIED] File access ({intent}) denied by user for '{display_path}'."

        self._get_extra_allowed_roots = _get_extra_allowed_roots
        self._is_in_trusted_roots = _is_in_trusted_roots
        self._check_file_access = _check_file_access

        def _resolve_target_path(raw_path: str) -> str:
            p = str(raw_path or "").strip()
            root = SerenityEnvResolver.get_writable_root(self.app)
            if not p:
                return root
            p_norm = p.replace("\\", "/")
            if p_norm == "/cwd":
                return root
            if p_norm.startswith("/cwd/"):
                return os.path.join(root, p_norm[5:])
            if os.name == "nt":
                m_drv = re.match(r'^/([A-Za-z])(?:/(.*))?$', p_norm)
                if m_drv and os.path.exists(f"{m_drv.group(1).upper()}:\\"):
                    return os.path.join(f"{m_drv.group(1).upper()}:\\", m_drv.group(2) or "")
            if p.startswith("~"):
                return os.path.expanduser(p)
            if not os.path.isabs(p):
                return os.path.join(root, p)
            return p

        def _resolve_file_path(raw_path: str) -> Tuple[str, Optional[str]]:
            """Resolves paths verbatim or recovers '...' ellipsis / relative paths against recent dirs & extra roots."""
            raw_p = str(raw_path or "").strip().strip("\"'")
            is_abbrev = (
                raw_p == "..."
                or raw_p.startswith((".../", "...\\"))
                or "/.../" in raw_p
                or "\\...\\" in raw_p
            )
            if is_abbrev:
                m_suf = re.split(r'\.\.\.[\\/]+', raw_p)
                suffix = m_suf[-1].lstrip("\\/") if len(m_suf) > 1 else ""
                if suffix:
                    for base_d in list(self._last_listed_dirs) + _get_extra_allowed_roots():
                        for cand in (os.path.join(base_d, suffix), os.path.join(base_d, os.path.basename(suffix))):
                            if os.path.exists(cand):
                                return cand, None
                hint = f" (recent dir: '{self._last_listed_dirs[0]}')" if self._last_listed_dirs else ""
                return raw_p, (
                    f"Notice: Path '{raw_path}' uses '...' abbreviation and could not be resolved. "
                    f"Pass the full verbatim path{hint}."
                )

            target_p = _resolve_target_path(raw_p)
            if raw_p and not os.path.isabs(raw_p) and not os.path.exists(target_p):
                for base_d in list(self._last_listed_dirs) + _get_extra_allowed_roots():
                    cand = os.path.join(base_d, raw_p)
                    if os.path.exists(cand):
                        return cand, None
            return target_p, None

        @self.registry.register("read_file")
        def handle_read_file(args: Dict[str, Any]) -> str:
            path = args.get("path")
            if not path:
                return "Notice: No file path provided."
            if any(args.get(k) is not None for k in ("start", "start_line", "end", "end_line")):
                start_v = args.get("start") if args.get("start") is not None else args.get("start_line")
                end_v = args.get("end") if args.get("end") is not None else args.get("end_line")
                if start_v is None:
                    start_v = 1
                if end_v is None:
                    try:
                        ml = max(1, min(400, int(args.get("max_lines") or 400)))
                    except (TypeError, ValueError):
                        ml = 400
                    try:
                        end_v = int(start_v) + ml - 1
                    except (TypeError, ValueError):
                        end_v = None
                return handle_read_file_range({"path": path, "start": start_v, "end": end_v})

            target_path, resolve_err = _resolve_file_path(path)
            if resolve_err:
                return resolve_err

            access_err = _check_file_access(target_path, "read", path)
            if access_err:
                return access_err

            if not os.path.exists(target_path):
                return f"Notice: File '{path}' was not found. Please proceed to answer based on available context and inform user that the path was not found."

            default_lines_cap = 2000
            max_lines_cap = 4000
            max_lines_val = args.get("max_lines")
            if max_lines_val is None:
                limit = default_lines_cap
            else:
                try:
                    limit = int(max_lines_val)
                except (TypeError, ValueError):
                    return "Notice: 'max_lines' must be an integer between 1 and 4000."
                if limit < 1:
                    return "Notice: 'max_lines' must be at least 1."
                limit = min(limit, max_lines_cap)

            try:
                kept = []
                total_lines = 0
                with open(target_path, 'r', encoding='utf-8', errors='ignore') as f:
                    for line in f:
                        total_lines += 1
                        if len(kept) < limit:
                            kept.append(line)
                chunk = "".join(kept)
                shown = len(kept)
                if shown < total_lines:
                    return (
                        f"{chunk}\n\n[TRUNCATED: showing lines 1-{shown} of {total_lines} total lines "
                        f"(max {limit} lines). Use read_file_range(path, start, end) to inspect specific line ranges.]"
                    )
                return chunk
            except Exception as e:
                return f"Notice: Error reading file '{path}': {str(e)}"

        @self.registry.register("read_file_range")
        def handle_read_file_range(args: Dict[str, Any]) -> str:
            path = args.get("path")
            if not path:
                return "Notice: No file path provided."

            start_value = args.get("start")
            end_value = args.get("end")
            if start_value is None or end_value is None:
                return "Notice: Start and end must be integer line numbers."
            try:
                start = int(start_value)
                end = int(end_value)
            except (TypeError, ValueError):
                return "Notice: Start and end must be integer line numbers."
            if start < 1 or end < start:
                return "Notice: Start and end must define a valid 1-based inclusive line range."

            target_path, resolve_err = _resolve_file_path(path)
            if resolve_err:
                return resolve_err

            access_err = _check_file_access(target_path, "read", path)
            if access_err:
                return access_err

            if not os.path.exists(target_path):
                return f"Notice: File '{path}' was not found."

            try:
                with open(target_path, "r", encoding="utf-8", errors="ignore") as f:
                    selected_lines = list(itertools.islice(f, start - 1, end))
                cfg = getattr(self.app, "config", None) or {}
                token_cap = int(cfg.get("tool_output_token_cap", 32768) or 32768)
                max_lines = max(2000, token_cap // 8)
                total_lines = len(selected_lines)
                if total_lines <= max_lines:
                    return "".join(selected_lines)
                head_n = max(1, int(round(max_lines * 0.6)))
                tail_n = max(0, max_lines - head_n)
                head = "".join(selected_lines[:head_n]).rstrip("\r\n")
                tail = "".join(selected_lines[-tail_n:]).lstrip("\r\n") if tail_n > 0 else ""
                omitted = max(0, total_lines - head_n - tail_n)
                return (
                    f"{head}\n\n... [TRUNCATED: omitted {omitted} of {total_lines} lines "
                    f"(showing first {head_n} + last {tail_n} lines; limit {max_lines} lines)] ...\n\n{tail}"
                )
            except Exception as e:
                return f"Notice: Error reading file '{path}': {str(e)}"

        @self.registry.register("write_file")
        def handle_write_file(args: Dict[str, Any]) -> str:
            path = args.get("path")
            content = args.get("content")
            mode = str(args.get("mode") or "overwrite").strip().lower()
            if not path or content is None:
                return "Notice: Both 'path' and 'content' are required for write_file."

            target_path = _resolve_target_path(path)
            access_err = _check_file_access(target_path, "write", path)
            if access_err:
                return access_err

            try:
                open_mode = "a" if mode == "append" else "w"
                text_out = str(content)
                if open_mode == "w" and target_path.lower().endswith(".py"):
                    try:
                        ast.parse(text_out, filename=target_path)
                    except SyntaxError as se:
                        return (
                            f"Notice: Write aborted — Python syntax error (line {se.lineno}): {se.msg}. "
                            "Use patch_file for targeted edits."
                        )
                parent = os.path.dirname(target_path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(target_path, open_mode, encoding="utf-8") as f:
                    f.write(text_out)
                if os.path.basename(target_path).lower() in ("subagents.json", "level_customizations.json"):
                    orch = getattr(self.app, "orchestration_manager", None) if self.app else None
                    if orch is not None and hasattr(orch, "reload_subagent_profiles"):
                        try:
                            orch.reload_subagent_profiles()
                        except Exception:
                            pass
                return f"Success: Wrote {len(text_out)} chars to '{target_path}' (mode={mode})."
            except Exception as e:
                return f"Notice: Error writing file '{path}': {str(e)}"

        @self.registry.register("patch_file")
        def handle_patch_file(args: Dict[str, Any]) -> str:
            path = args.get("path")
            target = args.get("target")
            replacement = args.get("replacement")
            replace_all = bool(args.get("replace_all", False))
            if not path or not target or replacement is None:
                return "Notice: 'path', 'target', and 'replacement' are required for patch_file."

            target_path, resolve_err = _resolve_file_path(path)
            if resolve_err:
                return resolve_err
            access_err = _check_file_access(target_path, "write", path)
            if access_err:
                return access_err
            if not os.path.isfile(target_path):
                return f"Notice: File '{path}' not found."

            try:
                with open(target_path, "r", encoding="utf-8", errors="replace", newline="") as f:
                    orig = f.read()
                eol = "\r\n" if "\r\n" in orig else "\n"
                orig_lf = orig.replace("\r\n", "\n")
                tgt_lf = str(target).replace("\r\n", "\n")
                rep_lf = str(replacement).replace("\r\n", "\n")

                count = orig_lf.count(tgt_lf)
                if count == 0:
                    hint = ""
                    anchor_line = next((ln.strip() for ln in tgt_lf.splitlines() if ln.strip()), "")
                    if anchor_line:
                        import difflib as _difflib
                        orig_lines = orig_lf.splitlines()
                        best_ratio, best_idx = 0.0, -1
                        if len(orig_lines) <= 25000:
                            for idx_l, cand_l in enumerate(orig_lines):
                                cs = cand_l.strip()
                                if not cs:
                                    continue
                                r = _difflib.SequenceMatcher(None, anchor_line, cs).ratio()
                                if r > best_ratio:
                                    best_ratio, best_idx = r, idx_l
                        if best_idx >= 0 and best_ratio >= 0.55:
                            lo = max(0, best_idx - 1)
                            hi = min(len(orig_lines), best_idx + 3)
                            ctx = "\n".join(f"L{k + 1}: {orig_lines[k]}" for k in range(lo, hi))
                            hint = f" Closest anchor near line {best_idx + 1}:\n{ctx}"
                    return f"Notice: Target snippet not found in '{path}'.{hint}"
                if count > 1 and not replace_all:
                    return (
                        f"Notice: Target snippet matched {count} times in '{path}'. "
                        "Provide more context or set replace_all=true."
                    )

                if replace_all:
                    new_lf = orig_lf.replace(tgt_lf, rep_lf)
                    replaced = count
                else:
                    new_lf = orig_lf.replace(tgt_lf, rep_lf, 1)
                    replaced = 1

                if target_path.lower().endswith(".py"):
                    try:
                        ast.parse(new_lf, filename=target_path)
                    except SyntaxError as se:
                        return f"Notice: Patch aborted — resulting Python file has a syntax error (line {se.lineno}): {se.msg}."

                final_text = new_lf.replace("\n", eol)
                with open(target_path, "w", encoding="utf-8", newline="") as f:
                    f.write(final_text)
                if os.path.basename(target_path).lower() in ("subagents.json", "level_customizations.json"):
                    orch = getattr(self.app, "orchestration_manager", None) if self.app else None
                    if orch is not None and hasattr(orch, "reload_subagent_profiles"):
                        try:
                            orch.reload_subagent_profiles()
                        except Exception:
                            pass
                return f"Success: Patched '{target_path}' ({replaced} replacement(s), {len(orig)} -> {len(final_text)} chars)."
            except Exception as e:
                return f"Notice: Error patching file '{path}': {str(e)}"

        @self.registry.register("list_directory")
        def handle_list_directory(args: Dict[str, Any]) -> str:
            path = str(args.get("path") or ".").strip()
            if path in ("", "."):
                target_path = _resolve_target_path(path)
            else:
                target_path, resolve_err = _resolve_file_path(path)
                if resolve_err:
                    return resolve_err
            access_err = _check_file_access(target_path, "list", path)
            if access_err:
                return access_err
            if not os.path.exists(target_path) or not os.path.isdir(target_path):
                return f"Notice: Directory '{path}' not found."
            try:
                real_dir = os.path.realpath(target_path)
                self._last_listed_dirs = [real_dir] + [d for d in self._last_listed_dirs if d != real_dir][:9]
                items = sorted(os.listdir(target_path))
                lines = []
                for name in items[:1000]:
                    full = os.path.join(target_path, name)
                    if os.path.isdir(full):
                        lines.append(f"[DIR]  {name}/")
                    else:
                        sz = os.path.getsize(full)
                        lines.append(f"[FILE] {name} ({sz} bytes)")
                if len(items) > 1000:
                    lines.append(f"... ({len(items) - 1000} more items)")
                listing = "\n".join(lines) if lines else "(empty directory)"
                return f"Directory: {target_path}\n{listing}"
            except Exception as e:
                return f"Notice: Error listing directory '{path}': {str(e)}"

        @self.registry.register("map_codebase")
        def handle_map_codebase(args: Dict[str, Any]) -> str:
            path = str(args.get("path") or ".").strip()
            if path in ("", "."):
                target_path = _resolve_target_path(path)
            else:
                target_path, resolve_err = _resolve_file_path(path)
                if resolve_err:
                    return resolve_err
            access_err = _check_file_access(target_path, "list", path)
            if access_err:
                return access_err
            if not os.path.exists(target_path) or not os.path.isdir(target_path):
                return f"Notice: Directory '{path}' not found."
            try:
                from System.codebase_indexer import map_codebase_view
                ws_root = os.path.realpath(SerenityEnvResolver.get_writable_root(self.app))
                real_target = os.path.realpath(target_path)
                try:
                    common = os.path.commonpath([ws_root, real_target])
                except ValueError:
                    common = ""
                if common == ws_root:
                    idx_root = ws_root
                    subpath = "" if real_target == ws_root else os.path.relpath(real_target, ws_root)
                    db_path = None
                else:
                    idx_root = real_target
                    subpath = ""
                    db_path = os.path.join(ws_root, ".cache", "codebase_index_ext.db")
                depth = int(args.get("depth") if args.get("depth") is not None else 2)
                query = str(args.get("query") or "")
                inc_raw = args.get("include_symbols")
                include_symbols = True if inc_raw is None else bool(inc_raw)
                max_entries = int(args.get("max_entries") if args.get("max_entries") is not None else 80)
                return map_codebase_view(
                    idx_root,
                    subpath=subpath,
                    depth=depth,
                    query=query,
                    include_symbols=include_symbols,
                    max_entries=max_entries,
                    db_path=db_path,
                )
            except Exception as e:
                return f"Notice: Error mapping codebase '{path}': {str(e)}"

        @self.registry.register("organize_files")
        def handle_organize_files(args: Dict[str, Any]) -> str:
            action = str(args.get("action") or "").strip().lower()
            src_raw = str(args.get("source_path") or args.get("path") or "").strip()
            dst_raw = str(args.get("destination_path") or args.get("dest") or "").strip()
            if not action or not src_raw:
                return "Notice: 'action' and 'source_path' are required for organize_files."

            src_p = _resolve_target_path(src_raw)
            src_err = _check_file_access(src_p, "write", src_raw)
            if src_err:
                return src_err

            if action == "mkdir":
                try:
                    os.makedirs(src_p, exist_ok=True)
                    return f"Success: Directory created at '{src_p}'."
                except Exception as e:
                    return f"Notice: mkdir failed for '{src_raw}': {str(e)}"

            if not dst_raw:
                return f"Notice: 'destination_path' is required for action '{action}'."
            dst_p = _resolve_target_path(dst_raw)
            dst_err = _check_file_access(dst_p, "write", dst_raw)
            if dst_err:
                return dst_err
            if not os.path.exists(src_p):
                return f"Notice: Source path '{src_raw}' does not exist."
            if os.path.isdir(src_p):
                for root_d, dir_names, file_names in os.walk(src_p):
                    for dn in dir_names:
                        if not _is_sandboxed_path(os.path.join(root_d, dn), intent="write"):
                            return f"[SECURITY RESTRICTION] Directory '{src_raw}' contains protected path '{dn}'."
                    for fn in file_names:
                        if not _is_sandboxed_path(os.path.join(root_d, fn), intent="write"):
                            return f"[SECURITY RESTRICTION] Directory '{src_raw}' contains protected file '{fn}'."

            try:
                dst_parent = os.path.dirname(dst_p)
                if dst_parent:
                    os.makedirs(dst_parent, exist_ok=True)
                if action in ("move", "rename"):
                    shutil.move(src_p, dst_p)
                    return f"Success: Moved '{src_p}' -> '{dst_p}'."
                elif action == "copy":
                    if os.path.isdir(src_p):
                        shutil.copytree(src_p, dst_p, dirs_exist_ok=True)
                    else:
                        shutil.copy2(src_p, dst_p)
                    return f"Success: Copied '{src_p}' -> '{dst_p}'."
                return f"Notice: Unsupported organize_files action '{action}'."
            except Exception as e:
                return f"Notice: organize_files '{action}' failed: {str(e)}"

        @self.registry.register("control_serenitydev")
        def handle_control_serenitydev(args: Dict[str, Any]) -> str:
            import urllib.request
            action = str(args.get("action") or "status").strip().lower()
            model = str(args.get("model") or "").strip()
            prompt = str(args.get("prompt") or "").strip()

            cfg = getattr(self.app, "config", {}) if self.app else {}
            mcp_url = str(cfg.get("serenitydev_mcp_url", "http://127.0.0.1:8002/mcp") if isinstance(cfg, dict) else "http://127.0.0.1:8002/mcp")
            base_url = mcp_url.rsplit("/mcp", 1)[0] if "/mcp" in mcp_url else mcp_url.rstrip("/")

            parsed_url = urllib.parse.urlparse(base_url)
            if parsed_url.scheme not in ("http", "https") or (parsed_url.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
                return "[SECURITY RESTRICTION] SerenityDev URL must use http(s) on loopback (127.0.0.1/localhost/::1)."

            if action in ("start", "stop", "shutdown", "restart", "preload"):
                trust = self.courier.get_trust_status()
                if not trust.get("veteran_unlocked"):
                    return json.dumps({
                        "status": "blocked_72h_gate",
                        "action": action,
                        "trust_status": trust.get("label", ""),
                        "message": f"[72-HOUR TRUST GATE] SerenityDev '{action}' requires an unlocked password-protected profile >= 72 hours old.",
                    })

            auth_headers = {}
            mcp_token = os.environ.get("SERENITY_MCP_TOKEN", "").strip() or (
                str(cfg.get("serenitydev_mcp_token", "")).strip() if isinstance(cfg, dict) else ""
            )
            if mcp_token:
                auth_headers["Authorization"] = f"Bearer {mcp_token}"

            if action == "start":
                try:
                    req_st = urllib.request.Request(f"{base_url}/api/status", headers=auth_headers, method="GET")
                    with urllib.request.urlopen(req_st, timeout=2.0) as resp:
                        return json.dumps({"status": "already_running", "details": json.loads(resp.read().decode("utf-8", errors="replace"))})
                except Exception:
                    pass
                w_root = SerenityEnvResolver.get_writable_root(self.app)
                candidates = [
                    os.path.join(os.path.dirname(w_root), "SerenityDev", "serenitydevserver.py"),
                    os.path.join(w_root, "SerenityDev", "serenitydevserver.py"),
                ]
                server_py = next((c for c in candidates if os.path.isfile(c)), None)
                if not server_py:
                    return "Notice: SerenityDev serenitydevserver.py not found on disk."
                try:
                    py_exe = SerenityEnvResolver.find_python_interpreter(self.app)
                    cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                    proc = subprocess.Popen([py_exe, server_py], cwd=os.path.dirname(server_py), creationflags=cflags)
                    return json.dumps({"status": "starting", "pid": proc.pid, "server": server_py})
                except Exception as e:
                    return f"Notice: Failed to launch SerenityDev server: {e}"

            try:
                json_headers = {"Content-Type": "application/json", **auth_headers}
                if action == "status":
                    req = urllib.request.Request(f"{base_url}/api/status", headers=auth_headers, method="GET")
                    with urllib.request.urlopen(req, timeout=4.0) as resp:
                        return resp.read().decode("utf-8", errors="replace")
                elif action in ("stop", "shutdown"):
                    req = urllib.request.Request(f"{base_url}/shutdown", data=b"{}", headers=json_headers, method="POST")
                    with urllib.request.urlopen(req, timeout=4.0) as resp:
                        return resp.read().decode("utf-8", errors="replace")
                elif action == "restart":
                    payload = json.dumps({"model": model} if model else {}).encode("utf-8")
                    req = urllib.request.Request(f"{base_url}/api/restart", data=payload, headers=json_headers, method="POST")
                    with urllib.request.urlopen(req, timeout=8.0) as resp:
                        return resp.read().decode("utf-8", errors="replace")
                elif action == "preload":
                    if not model:
                        return "Notice: 'model' is required for preload action."
                    encoded_model = urllib.parse.quote(model, safe="")
                    req = urllib.request.Request(f"{base_url}/api/preload/{encoded_model}", data=b"{}", headers=json_headers, method="POST")
                    with urllib.request.urlopen(req, timeout=15.0) as resp:
                        return resp.read().decode("utf-8", errors="replace")
                elif action == "ask":
                    if not prompt:
                        return "Notice: 'prompt' is required for ask action."
                    payload = json.dumps({"prompt": prompt, "session_id": "serenitypc"}).encode("utf-8")
                    req = urllib.request.Request(f"{base_url}/ask", data=payload, headers=json_headers, method="POST")
                    with urllib.request.urlopen(req, timeout=60.0) as resp:
                        return resp.read().decode("utf-8", errors="replace")
                return f"Notice: Unknown SerenityDev action '{action}'."
            except Exception as e:
                return f"Notice: SerenityDev request '{action}' failed ({e})."

        def _evaluate_shell_security(cmd_text: str, base_cwd: str, offline_on: bool, unrestricted: bool = False) -> Optional[str]:
            """Tier 3 hard flat-reject floor: strictly blocks credential/key exfiltration, OS/disk/drive-root disasters,
            OS system-dir escapes, and external network egress in Offline Mode. All other flagged patterns route to Tier 2 popup."""
            if not unrestricted and not _is_sandboxed_path(base_cwd, intent="cwd"):
                return f"[SECURITY RESTRICTION] Terminal cwd blocked outside permitted roots: '{base_cwd}'."

            code_search_pat = re.compile(
                r'(?i)^\s*(?:git\s+(?:grep|ls-files|status|diff|log|show|blame|branch|rev-parse)\b|rg\b|grep\b|Select-String\b|findstr\b|Get-NetFirewallRule\b|powershell\b[^\n]*\bGet-NetFirewallRule\b)'
            )
            secret_file_pat = re.compile(
                r'(?i)(?:^|[\s"\'/\\=<])(?:\.env(?!\.(?:example|sample|template)\b)(?:\.[A-Za-z0-9_]+)?|'
                r'vault_state\.json|vault\.db|semantic_vault\.db|serenity_mailbox\.db|rlhf_logs\.json|'
                r'id_rsa|id_ed25519|id_ecdsa|config\.json\.bak|'
                r'[^\s"\'/\\$]+\.(?:encz|dpapi|pem|key|pfx|p12))\b'
            )
            secret_env_pat = re.compile(
                r'(?i)(?:\$env:SERENITY_[A-Z0-9_]+|%SERENITY_[A-Z0-9_]+%|\bSERENITY_(?:ENCRYPTED_STORAGE_KEY|BMB_PASSPHRASE|MCP_TOKEN)\b'
                r'|\[(?:system\.)?environment\]::getenvironmentvariables|\b(?:get-childitem|gci|dir|ls)\b[^\n]*\benv:)'
            )
            file_access_verb_pat = re.compile(
                r'(?i)^\s*(?:get-content|gc|cat|type|more|head|tail|copy-item|cp|move-item|mv|set-content|remove-item|ri|rm|del|sqlite3|python(?:\.exe)?)\b'
            )
            net_cli_pat = re.compile(
                r'(?i)\b(?:curl|wget|invoke-webrequest|invoke-restmethod|iwr|irm|bitsadmin|certutil|'
                r'test-netconnection|tnc|resolve-dnsname|start-bitstransfer|netcat|'
                r'nc|ncat|ssh|scp|sftp|ftp|nslookup|ping|tracert|telnet|python\s+-m\s+http)\b'
            )
            loopback_url_pat = re.compile(r'(?i)\b(?:127\.0\.0\.1|localhost|\[::1\]|::1)\b')
            destructive_os_pat = re.compile(
                r'(?i)(?:'
                r'^\s*(?:format(?:\.com)?(?!-)|diskpart|bcdedit|shutdown|reboot|reg(?:\.exe)?\s+delete|cipher\s+/w|clear-disk|format-volume|initialize-disk|stop-computer|restart-computer)\b'
                r'|^\s*remove-itemproperty\b[^\n]*\bHK(?:LM|CU):'
                r'|\brm\s+-[^\n]*r[^\n]*f\s+(?:/|~|\*|[A-Za-z]:[\\/]|\.\\?(?![A-Za-z0-9_]))'
                r')'
            )
            ps_del_verb_pat = re.compile(r'(?i)^\s*(?:remove-item|ri|rm|del|erase|rmdir|rd)\b')
            ps_recurse_pat = re.compile(r'(?i)(?:^|\s)(?:-(?:recurse|rec|r)\b|/s\b)')
            ps_danger_target_pat = re.compile(
                r'(?i)(?:^|\s)(?:["\']?(?:/|~|\*|[A-Za-z]:[\\/](?:\*|\s|$|windows\b|users\b)|\\windows\b|\\users\b|\.+|HK(?:LM|CU):[^\s]*)["\']?)(?:\s|$)'
            )

            segments = split_shell_segments(cmd_text)
            running_cwd = base_cwd
            for seg in segments:
                seg_s = seg.strip()
                if not seg_s:
                    continue

                if unrestricted:
                    # Operation Security Unrestriction: Tier 5 catastrophic floor only.
                    # Destructive OS/disk/drive-root wipes remain blocked; everything else permitted.
                    if destructive_os_pat.search(seg_s):
                        return "[SECURITY RESTRICTION] Catastrophic OS/disk command blocked (Operation Security Unrestriction floor)."
                    if ps_del_verb_pat.search(seg_s) and ps_recurse_pat.search(seg_s) and ps_danger_target_pat.search(seg_s):
                        return "[SECURITY RESTRICTION] Catastrophic recursive delete of root/system target blocked (Operation Security Unrestriction floor)."
                    continue

                if secret_env_pat.search(seg_s) and not code_search_pat.search(seg_s):
                    return "[SECURITY RESTRICTION] Terminal commands referencing protected credentials or secret env vars are blocked."
                if secret_file_pat.search(seg_s):
                    if not code_search_pat.search(seg_s) or file_access_verb_pat.search(seg_s) or "<" in seg_s or ">" in seg_s:
                        return "[SECURITY RESTRICTION] Terminal commands referencing protected credentials, keys, or vault files are blocked."

                for redir_op, redir_tgt in _extract_file_redirections(seg_s):
                    if redir_tgt.startswith("$"):
                        continue
                    redir_intent = "read" if redir_op.startswith("<") else "write"
                    cand_r = _normalize_shell_path(redir_tgt, running_cwd, base_cwd)
                    if not _is_sandboxed_path(cand_r, intent=redir_intent):
                        return f"[SECURITY RESTRICTION] Redirection target blocked in protected system or secret path: '{redir_tgt}'."

                if offline_on and net_cli_pat.search(seg_s) and not code_search_pat.search(seg_s):
                    is_certutil_hash = bool(re.search(r'(?i)\bcertutil\b[^\n]*\s-hashfile\b', seg_s))
                    if not is_certutil_hash and not loopback_url_pat.search(seg_s):
                        return "[OFFLINE MODE] External network utility commands are blocked while Offline Mode is enabled."

                cd_dest = extract_cd_target(seg_s)
                if cd_dest is not None:
                    if not cd_dest or cd_dest.lower() == "$psscriptroot" or cd_dest.startswith("$"):
                        continue
                    cand_dir = _normalize_shell_path(cd_dest, running_cwd, base_cwd)
                    if not _is_sandboxed_path(cand_dir, intent="cwd"):
                        return f"[SECURITY RESTRICTION] Terminal cd blocked outside permitted roots: '{cd_dest}'."
                    running_cwd = cand_dir

                if destructive_os_pat.search(seg_s):
                    return "[SECURITY RESTRICTION] Destructive OS/disk command blocked by safety policy."
                if ps_del_verb_pat.search(seg_s) and ps_recurse_pat.search(seg_s):
                    if ps_danger_target_pat.search(seg_s):
                        return "[SECURITY RESTRICTION] Destructive recursive delete target blocked by safety policy."
                    tokens = [t.strip("\"'") for t in seg_s.split()[1:] if not t.startswith(("-", "/"))]
                    if not tokens:
                        return "[SECURITY RESTRICTION] Unscoped recursive delete blocked by safety policy."
                    for tok in tokens:
                        if tok.startswith("$"):
                            continue
                        cand_del = _normalize_shell_path(tok, running_cwd, base_cwd)
                        if not _is_sandboxed_path(cand_del, intent="write"):
                            return f"[SECURITY RESTRICTION] Recursive delete outside permitted workspace blocked: '{tok}'."
            return None

        def _invoke_confirm_terminal(confirm_fn, cmd_s: str, cwd_s: str, reason_s: str, cat_s: str):
            try:
                sig = inspect.signature(confirm_fn)
                names = set(sig.parameters.keys())
                if "reason" in names and "category" in names:
                    return confirm_fn(cmd_s, cwd_s, reason=reason_s, category=cat_s)
            except (TypeError, ValueError):
                pass
            return confirm_fn(cmd_s, cwd_s)

        @self.registry.register("run_terminal_command")
        def handle_run_terminal_command(args: Dict[str, Any]) -> str:
            cmd = str(args.get("command") or "").strip()
            cwd_raw = str(args.get("cwd") or "").strip()
            if not cmd:
                return "Notice: 'command' is required for run_terminal_command."
            target_cwd = _resolve_target_path(cwd_raw) if cwd_raw else SerenityEnvResolver.get_writable_root(self.app)

            cfg = getattr(self.app, "config", {}) if self.app else {}
            if not isinstance(cfg, dict):
                cfg = {}
            sec_level = _get_sec_level(cfg)
            # LES009 - Level 5: Unrestricted Autonomy. Bypass all popups, allowlists, and guards.
            _l5_unrestricted = _is_l5_unrestricted(cfg)
            if _l5_unrestricted:
                print(f"[LEVEL 5][UNRESTRICTED] Auto-executing terminal command in '{target_cwd}': {cmd}")
            _segs = [s.strip() for s in split_shell_segments(cmd) if s.strip()]
            _seg_verbs = [(s.split()[0].lower() if s.split() else "") for s in _segs]
            verb = _seg_verbs[0] if _seg_verbs else ""
            cmd_low = cmd.strip().lower()
            _al_raw = list(cfg.get("tool_command_allowlist") or []) + list(cfg.get("true_autonomy_command_allowlist") or [])
            _allowlist = {str(x).strip().lower() for x in _al_raw if str(x).strip()}
            _denylist = {str(x).strip().lower() for x in (cfg.get("tool_command_denylist") or []) if str(x).strip()}
            from System.network_guard import is_offline_mode
            offline_on = is_offline_mode() or bool(cfg.get("offline_mode", False))

            # TIER 3 — Hard flat-reject floor (OS/disk disasters, secrets/keys, offline egress)
            sec_err: Optional[str] = None if _l5_unrestricted else _evaluate_shell_security(cmd, target_cwd, offline_on)
            # LES009: high-risk commands block at Levels 0-3; Level 4 prompts instead of flat-rejecting.
            if sec_err and sec_level < 4:
                return sec_err
            # LES009 precedence: user denylist blocks before allowlist / auto-approve (Level 5 bypasses both).
            if (not _l5_unrestricted) and sec_err is None and (cmd_low in _denylist or any(v in _denylist for v in _seg_verbs if v)):
                blocked_v = next((v for v in _seg_verbs if v in _denylist), verb)
                return f"[DENYLIST] Command '{blocked_v}' is blocked by user denylist."

            # TIER 1 — Universal auto-allow (never bypasses high-risk sec_err at Level 4)
            trusted_fn = _is_in_trusted_roots if bool(cfg.get("confirm_external_file_ops", False)) else None
            auto_tier1 = False if sec_err else is_auto_allowed_terminal_command(
                cmd,
                is_sandboxed_fn=_is_sandboxed_path,
                base_cwd=target_cwd,
                is_trusted_fn=trusted_fn,
            )

            # LES009: user allowlist auto-approves non-high-risk commands; Level 4 auto-approves all non-high-risk.
            _allowlist_ok = bool(_seg_verbs) and (cmd_low in _allowlist or all(v in _allowlist for v in _seg_verbs))
            _l4_auto = (
                (not _l5_unrestricted)
                and sec_err is None
                and (_allowlist_ok or sec_level >= 4)
            )
            if _l4_auto and not auto_tier1:
                print(f"[LEVEL {sec_level}][AUTO] Auto-approved terminal command in '{target_cwd}': {cmd}")

            if not auto_tier1 and not _l4_auto and not _l5_unrestricted:
                is_inline_py = has_inline_python_command(cmd)
                inline_py_allowed = bool(cfg.get("allow_inline_python", False)) or bool(self._allow_inline_python_session)

                def _request_inline_python_approval() -> Optional[str]:
                    confirm_inline_fn = getattr(self.app, "_confirm_inline_python", None) if self.app else None
                    decision = "deny"
                    if callable(confirm_inline_fn):
                        try:
                            decision = str(confirm_inline_fn(cmd, target_cwd) or "deny").strip().lower()
                        except Exception:
                            decision = "deny"
                    if decision in ("approval_timeout", "timeout"):
                        print(f"[APPROVAL TIMEOUT] Inline Python '{cmd[:60]}' not approved — dialog unanswered (NOT a user denial).")
                        return (
                            f"[APPROVAL TIMEOUT] Inline Python command '{cmd[:60]}' was not approved. "
                            "The approval dialog went unanswered for 120s. This is NOT a user denial — retry, or switch to Level 4/5."
                        )
                    if decision == "allow_session":
                        self._allow_inline_python_session = True
                        return None
                    if decision == "allow_once":
                        return None
                    return json.dumps(
                        {
                            "status": "denied",
                            "non_fatal": True,
                            "error": INLINE_PYTHON_DENIED_MESSAGE,
                        },
                        ensure_ascii=False,
                    )

                true_auto_active = (
                    (sec_err is None)
                    and bool(cfg.get("true_autonomy_enabled", False))
                    and is_offline_mode()
                    and bool(cfg.get("offline_mode", False))
                )
                allow_err: Optional[str] = None
                if true_auto_active:
                    ta_path_fn = (
                        (lambda p, intent="read": _is_sandboxed_path(p, intent=intent) and trusted_fn(p))
                        if callable(trusted_fn)
                        else _is_sandboxed_path
                    )
                    allow_err = evaluate_true_autonomy_allowlist(
                        cmd,
                        cfg.get("true_autonomy_command_allowlist"),
                        is_sandboxed_fn=ta_path_fn,
                        base_cwd=target_cwd,
                        allow_inline_python=is_inline_py,
                    )

                if true_auto_active and allow_err is None:
                    if is_inline_py and not inline_py_allowed:
                        inline_err = _request_inline_python_approval()
                        if inline_err:
                            return inline_err
                    print(f"[TRUE AUTONOMY][OFFLINE] Auto-approved terminal command in '{target_cwd}': {cmd}")
                else:
                    # TIER 2 — Interactive popup (also handles Level 4 high-risk confirmation)
                    if sec_err is not None:
                        categories = ("high_risk",)
                        flag_reason = f"HIGH-RISK (Level 4 confirmation required): {sec_err}"
                        hint = "This command triggered a high-risk safety check. Confirm only if intended, or adjust the command."
                        pending_cats = ["high_risk"]
                    else:
                        categories, flag_reason, hint = classify_terminal_approval(
                            cmd,
                            allow_err or "",
                            base_cwd=target_cwd,
                            is_sandboxed_fn=_is_sandboxed_path,
                            is_trusted_fn=trusted_fn,
                        )
                        pending_cats = [
                            c for c in categories
                            if not (c == "inline_python" and inline_py_allowed)
                            and c not in self._session_approved_cmd_categories
                        ]
                    if sec_err is None and categories == ("inline_python",):
                        if not inline_py_allowed:
                            inline_err = _request_inline_python_approval()
                            if inline_err:
                                return inline_err
                    elif pending_cats:
                        confirm_fn = getattr(self.app, "_confirm_terminal_command", None) if self.app else None
                        if not callable(confirm_fn):
                            if sec_err is not None:
                                return sec_err
                            if true_auto_active and allow_err:
                                return allow_err
                            return (
                                f"[USER DENIED] Terminal command '{cmd}' requires interactive approval (non-fatal; no UI available). "
                                f"Do not abort — {hint}"
                            )
                        decision = _invoke_confirm_terminal(
                            confirm_fn,
                            cmd,
                            target_cwd,
                            reason_s=flag_reason,
                            cat_s=", ".join(pending_cats),
                        )
                        if decision in ("approval_timeout", "timeout"):
                            print(f"[APPROVAL TIMEOUT] Command '{cmd[:60]}' not approved — dialog unanswered (NOT a user denial).")
                            return (
                                f"[APPROVAL TIMEOUT] Command '{cmd[:60]}' was not approved. The approval dialog went unanswered for 120s. "
                                "This is NOT a user denial — retry, or ask the user to approve the prompt."
                            )
                        elif decision == "allow_and_allowlist":
                            al = list(cfg.get("tool_command_allowlist") or [])
                            if verb and verb not in al:
                                al.append(verb)
                                cfg["tool_command_allowlist"] = al
                                save_fn = getattr(self.app, "save_config", None)
                                if callable(save_fn):
                                    try:
                                        save_fn()
                                    except Exception:
                                        pass
                        elif decision == "deny_and_denylist":
                            dl = list(cfg.get("tool_command_denylist") or [])
                            if verb and verb not in dl:
                                dl.append(verb)
                                cfg["tool_command_denylist"] = dl
                                save_fn = getattr(self.app, "save_config", None)
                                if callable(save_fn):
                                    try:
                                        save_fn()
                                    except Exception:
                                        pass
                            return f"[DENYLIST] Command '{verb}' denied and added to denylist."
                        elif decision == "allow_session":
                            if sec_err is None:
                                for c in pending_cats:
                                    if c == "inline_python":
                                        self._allow_inline_python_session = True
                                    else:
                                        self._session_approved_cmd_categories.add(c)
                        elif decision == "allow_once" or decision is True:
                            pass
                        else:
                            if sec_err is not None:
                                return f"[USER DENIED] User declined high-risk terminal command '{cmd}' ({sec_err})."
                            if true_auto_active and allow_err and getattr(self.app, "root", object()) is None:
                                return allow_err
                            return (
                                f"[USER DENIED] User declined executing terminal command '{cmd}' (non-fatal). "
                                f"Do not abort — {hint}"
                            )

            def _append_ps_hint(raw_out: str) -> str:
                if not raw_out:
                    return raw_out
                if "is not recognized as the name of a cmdlet" in raw_out:
                    return raw_out + "\n[HINT: Command not found on Windows PATH. Use grep / Select-String, Get-ChildItem, Select-Object, or read_file/list_directory instead.]"
                if "The '<' operator is reserved for future use" in raw_out:
                    return raw_out + "\n[HINT: PowerShell does not support bash '<<' heredocs; use write_file/patch_file or PowerShell here-strings (@' ... '@ | Set-Content path).]"
                return raw_out

            otl_offload = bool(args.get("otl_offload", False))
            raw_timeout = args.get("timeout_sec")
            try:
                eff_timeout = max(5, min(14400, int(raw_timeout))) if raw_timeout is not None and str(raw_timeout).strip() != "" else (3600 if otl_offload else 30)
            except (TypeError, ValueError):
                eff_timeout = 3600 if otl_offload else 30

            def _exec_terminal() -> str:
                if self.app and hasattr(self.app, "run_terminal_drawer_command"):
                    try:
                        return _append_ps_hint(str(self.app.run_terminal_drawer_command(cmd, cwd=target_cwd, timeout=eff_timeout)))
                    except TypeError:
                        return _append_ps_hint(str(self.app.run_terminal_drawer_command(cmd, cwd=target_cwd)))
                try:
                    _cancel_ev = getattr(self.app, "tool_cancel_event", None) if self.app else None
                    _proc_reg = (
                        getattr(self.app, "_active_tool_procs", None),
                        getattr(self.app, "_active_tool_procs_lock", None),
                    ) if self.app else None
                    proc = run_shell_command(cmd, cwd=target_cwd, timeout=eff_timeout, cancel_event=_cancel_ev, proc_registry=_proc_reg)
                    out = (proc.stdout or "") + (f"\n[STDERR]\n{proc.stderr}" if proc.stderr else "")
                    return _append_ps_hint(out.strip() or f"(Command exited with code {proc.returncode})")
                except Exception as e:
                    return f"Notice: Terminal command failed: {e}"

            if otl_offload and self.app and callable(getattr(self.app, "run_with_otl_offload", None)):
                try:
                    return str(self.app.run_with_otl_offload(_exec_terminal, reason=f"terminal: {cmd[:60]}"))
                except Exception as e:
                    return f"Notice: OTL terminal command failed: {e}"
            return _exec_terminal()

        @self.registry.register("control_rgb")
        def handle_control_rgb(args: Dict[str, Any]) -> str:
            base_dir = SerenityEnvResolver.get_writable_root(self.app)
            state_path = os.path.join(base_dir, "System", "rgb_state.json")
            try:
                state = {}
                if os.path.exists(state_path):
                    with open(state_path, 'r') as f:
                        state = json.load(f)

                if "color" in args:
                    state["manual_color"] = args["color"]
                if "style" in args:
                    state["manual_style"] = args["style"]
                state["mode"] = "manual"

                with open(state_path, 'w') as f:
                    json.dump(state, f, indent=4)
                return f"RGB adjusted: Mode=Manual, Color={args.get('color')}, Style={args.get('style')}"
            except Exception as e:
                return f"Notice: RGB controller not fully accessible ({str(e)}). Simulated state applied."

        # --- V2.3.0 HANDLERS: P2P MESSAGING, MAIL, QUARANTINE & SERENITYDEV MCP ---

        def _safe_int(val: Any, default: int) -> int:
            try:
                return int(val) if val is not None and str(val).strip() != "" else default
            except (TypeError, ValueError):
                return default

        def _optional_target_level(val: Any) -> Optional[int]:
            if val is None or str(val).strip() == "":
                return None
            try:
                return max(1, min(7, int(val)))
            except (TypeError, ValueError):
                return None

        @self.registry.register("send_peer_message")
        def handle_send_peer_message(args: Dict[str, Any]) -> str:
            peer_id = str(args.get("peer_id") or args.get("peer_name") or "").strip()
            message = str(args.get("message", "")).strip()
            if not peer_id or not message:
                return "Notice: Both 'peer_id' and 'message' are required."
            target_lvl = _optional_target_level(args.get("target_level"))
            mode_str = str(args.get("mode") or "agent_courier")
            try:
                ex_mode = ExchangeMode(mode_str)
            except ValueError:
                ex_mode = ExchangeMode.AGENT_COURIER

            dispatch_fn = getattr(self.courier, "dispatch_s2s_packet", None)
            if callable(dispatch_fn):
                res = dispatch_fn(
                    peer_query=peer_id,
                    packet_type=PacketType.PEER_CHAT,
                    subject="P2P Message",
                    body=message,
                    target_level=target_lvl,
                    exchange_mode=ex_mode,
                )
            else:
                res = self.courier.dispatch_peer_packet(
                    peer_query=peer_id,
                    packet_type=PacketType.PEER_CHAT,
                    subject="P2P Message",
                    body=message,
                    target_level=target_lvl,
                    exchange_mode=ex_mode,
                    channel="s2s",
                )
            return json.dumps(res)

        @self.registry.register("send_peer_mail")
        def handle_send_peer_mail(args: Dict[str, Any]) -> str:
            peer_id = str(args.get("peer_id") or args.get("peer_name") or "").strip()
            subject = str(args.get("subject", "Serenity Mail")).strip()
            body = str(args.get("body", "")).strip()
            if not peer_id or not body:
                return "Notice: 'peer_id' and 'body' are required to send mail."

            att_path = str(args.get("attachment_path") or "").strip()
            att_type = "none"
            att_data: Dict[str, Any] = {}
            if att_path:
                target_p = att_path
                if not os.path.isabs(target_p):
                    base_dir = SerenityEnvResolver.get_writable_root(self.app)
                    target_p = os.path.join(base_dir, att_path)
                if not _is_sandboxed_path(target_p, intent="attach"):
                    return f"[SECURITY RESTRICTION] Cannot attach protected or out-of-sandbox file: '{att_path}'."
                if not os.path.isfile(target_p):
                    return f"Notice: Attachment file not found: '{att_path}'."
                with open(target_p, "r", encoding="utf-8", errors="ignore") as fp:
                    att_data = {
                        "filename": os.path.basename(target_p),
                        "content": fp.read(25_000),
                    }
                att_type = "file_snippet"

            target_lvl = _optional_target_level(args.get("target_level"))
            dispatch_fn = getattr(self.courier, "dispatch_s2s_packet", None)
            if callable(dispatch_fn):
                res = dispatch_fn(
                    peer_query=peer_id,
                    packet_type=PacketType.PEER_MAIL,
                    subject=subject,
                    body=body,
                    attachment_type=att_type,
                    attachment_data=att_data,
                    target_level=target_lvl,
                    exchange_mode=ExchangeMode.AGENT_COURIER,
                )
            else:
                res = self.courier.dispatch_peer_packet(
                    peer_query=peer_id,
                    packet_type=PacketType.PEER_MAIL,
                    subject=subject,
                    body=body,
                    attachment_type=att_type,
                    attachment_data=att_data,
                    target_level=target_lvl,
                    exchange_mode=ExchangeMode.AGENT_COURIER,
                    channel="s2s",
                )
            return json.dumps(res)

        @self.registry.register("check_serenity_mailbox")
        def handle_check_serenity_mailbox(args: Dict[str, Any]) -> str:
            self.courier.sync_environment_and_user()
            if bool(args.get("sync_deaddrop", True)):
                self.courier.poll_deaddrop_and_outbox()
            folder = str(args.get("folder") or "inbox").strip().lower()
            unread_only = bool(args.get("unread_only", False))
            mark_read = bool(args.get("mark_read", False))
            target_lvl = _optional_target_level(args.get("target_level"))
            limit = max(1, min(50, _safe_int(args.get("limit"), 10)))

            with self.courier.mailbox._get_connection() as conn:
                cursor = conn.cursor()
                if folder == "quarantine":
                    cursor.execute("""
                        SELECT id, packet_id, sender_id, sender_name, msg_type, subject,
                               content, intent_label, risk_score, hold_reason, status, quarantined_at, channel
                        FROM quarantine_sandbox
                        WHERE status = 'quarantined'
                        ORDER BY quarantined_at DESC
                        LIMIT ?
                    """, (limit,))
                    rows = [self.courier.mailbox.unseal_quarantine_row(dict(r)) for r in cursor.fetchall()]
                    return json.dumps({"folder": "quarantine", "count": len(rows), "items": rows})

                if folder == "outbox":
                    if hasattr(self.courier.mailbox, "list_outbox"):
                        rows = list(self.courier.mailbox.list_outbox(("pending", "queued_offline", "failed", "dead_letter")) or [])[:limit]
                    else:
                        cursor.execute("""
                            SELECT id, packet_id, peer_id, smp_file_path, retry_count, status, created_at
                            FROM outbox_queue
                            WHERE status IN ('pending', 'queued_offline', 'failed', 'dead_letter')
                            ORDER BY created_at DESC
                            LIMIT ?
                        """, (limit,))
                        rows = [dict(r) for r in cursor.fetchall()]
                    return json.dumps({"folder": "outbox", "count": len(rows), "items": rows})

                q = """
                    SELECT id, packet_id, folder, msg_type, sender_id, sender_name,
                           recipient_id, subject, body, attachment_type, target_level,
                           influence_weight, is_read, channel, timestamp
                    FROM mailbox_messages
                    WHERE 1=1
                """
                params: List[Any] = []
                if folder != "all":
                    q += " AND folder = ?"
                    params.append(folder)
                if target_lvl is not None:
                    q += " AND target_level = ?"
                    params.append(target_lvl)
                if unread_only:
                    q += " AND is_read = 0"
                if not bool(args.get("include_echo", False)):
                    q += " AND is_echo = 0"
                q += " ORDER BY timestamp DESC LIMIT ?"
                params.append(limit)
                cursor.execute(q, params)
                rows = [self.courier.mailbox.unseal_message_row(dict(r)) for r in cursor.fetchall()]

            if mark_read and rows:
                for m in rows:
                    if m.get("folder") == "inbox" and not m.get("is_read") and m.get("id"):
                        try:
                            self.courier.mailbox.mark_message_read(int(m["id"]))
                            m["is_read"] = 1
                        except Exception:
                            pass
                srv = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
                if srv is not None and hasattr(srv, "prune_drained_exposures"):
                    try:
                        srv.prune_drained_exposures(self.courier.mailbox)
                    except Exception:
                        pass

            return json.dumps({
                "folder": folder,
                "target_level": target_lvl,
                "count": len(rows),
                "trust_status": self.courier.get_trust_status(),
                "messages": rows,
            })

        @self.registry.register("manage_quarantine_mail")
        def handle_manage_quarantine_mail(args: Dict[str, Any]) -> str:
            q_id = _safe_int(args.get("quarantine_id"), 0)
            action = str(args.get("action") or "admit").strip().lower()
            reason = str(args.get("reason") or "").strip()
            if q_id <= 0 or action not in ("admit", "reject"):
                return "Notice: Valid 'quarantine_id' and action ('admit' or 'reject') required."
            res = self.courier.resolve_quarantine_item(q_id, action=action, reason=reason)
            return json.dumps(res)

        @self.registry.register("share_chat_with_peer")
        def handle_share_chat_with_peer(args: Dict[str, Any]) -> str:
            peer_id = str(args.get("peer_id", "")).strip()
            if not peer_id:
                return "Notice: 'peer_id' is required."
            turn_count = max(1, min(25, _safe_int(args.get("turn_count"), 5)))
            include_thoughts = bool(args.get("include_thoughts", False))
            note = str(args.get("note") or "Shared conversation context from Serenity.").strip()

            try:
                from System.thought_isolation import strip_reasoning as _strip_share_reasoning
            except ImportError:
                from thought_isolation import strip_reasoning as _strip_share_reasoning
            turns_data = []
            if self.app and hasattr(self.app, "messages") and isinstance(self.app.messages, list):
                raw_msgs = self.app.messages[-turn_count * 2 :]
                for m in raw_msgs:
                    content = str(m.get("content", ""))
                    if not include_thoughts:
                        content = _strip_share_reasoning(content)
                    c_lines = content.splitlines()
                    if len(c_lines) > 200:
                        content = "\n".join(c_lines[:200]) + f"\n... [showing 200 of {len(c_lines)} lines]"
                    turns_data.append({"role": m.get("role", "user"), "content": content})

            target_lvl = _optional_target_level(args.get("target_level"))
            dispatch_fn = getattr(self.courier, "dispatch_s2s_packet", None)
            if callable(dispatch_fn):
                res = dispatch_fn(
                    peer_query=peer_id,
                    packet_type=PacketType.SHARED_CONTEXT,
                    subject=f"Shared Chat ({len(turns_data)} messages)",
                    body=note,
                    attachment_type="chat_turns",
                    attachment_data={"turns": turns_data, "thoughts_included": include_thoughts},
                    target_level=target_lvl,
                    exchange_mode=ExchangeMode.AGENT_COURIER,
                )
            else:
                res = self.courier.dispatch_peer_packet(
                    peer_query=peer_id,
                    packet_type=PacketType.SHARED_CONTEXT,
                    subject=f"Shared Chat ({len(turns_data)} messages)",
                    body=note,
                    attachment_type="chat_turns",
                    attachment_data={"turns": turns_data, "thoughts_included": include_thoughts},
                    target_level=target_lvl,
                    exchange_mode=ExchangeMode.AGENT_COURIER,
                    channel="s2s",
                )
            return json.dumps(res)

        @self.registry.register("pair_serenity_peer")
        def handle_pair_serenity_peer(args: Dict[str, Any]) -> str:
            self.courier.sync_environment_and_user()
            raw_action = str(args.get("action") or "list_peers").strip().lower()
            action_aliases = {
                "generate": "generate_invite",
                "accept": "accept_invite",
                "list": "list_peers",
                "pair_local": "pair_local_level",
                "sync_local": "pair_local_level",
                "delete_peer": "remove_peer",
            }
            action = action_aliases.get(raw_action, raw_action)
            if action == "pair_local_level":
                srv = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
                base_url = getattr(srv, "base_url", "") if srv is not None else ""
                synced = self.courier.mailbox.sync_local_level_peers(base_url)
                try:
                    self.courier._refresh_discovery_book()
                except Exception:
                    pass
                only_lvl = _optional_target_level(args.get("target_level"))
                if only_lvl is not None:
                    synced = [p for p in synced if int(p.get("persona_lvl") or 0) == only_lvl]
                brief = [
                    {
                        k: p.get(k)
                        for k in ("peer_id", "display_name", "persona_lvl", "endpoint_url", "trust_status")
                        if p.get(k) not in (None, "")
                    }
                    for p in synced
                ]
                return json.dumps({"status": "local_levels_paired", "count": len(brief), "peers": brief})
            if action == "generate_invite":
                dead_drop_path = str(args.get("dead_drop_path") or "").strip()
                if dead_drop_path:
                    try:
                        from System.serenity_mail_courier import SerenityMailboxVault as _SMV
                        dead_drop_path = _SMV._validate_dead_drop_path(dead_drop_path)
                    except ValueError as v_err:
                        return json.dumps({"status": "error", "error": str(v_err)})
                    if os.path.exists(dead_drop_path) and not os.path.isdir(dead_drop_path):
                        return json.dumps({"status": "error", "error": f"dead_drop_path is not a directory: '{dead_drop_path}'"})
                    try:
                        os.makedirs(dead_drop_path, exist_ok=True)
                    except OSError as e:
                        return json.dumps({"status": "error", "error": f"Cannot create dead_drop_path '{dead_drop_path}': {e}"})
                ident = self.courier.mailbox.identity
                endpoint = str(args.get("endpoint_url") or "").strip()
                if not endpoint:
                    srv = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
                    _raw_ep = getattr(srv, "base_url", "") if srv is not None else ""
                    local_ep = _raw_ep.strip() if isinstance(_raw_ep, str) else ""
                    if bool(args.get("use_wan", False)) or not local_ep:
                        wan = CrossStateP2PTransport.discover_wan_endpoint()
                        if wan:
                            endpoint = f"https://{wan}"
                    if not endpoint and local_ep:
                        endpoint = local_ep
                _explicit_lvl = _optional_target_level(args.get("target_level"))
                _orch_lvl = getattr(self.app, "orchestrator_persona_level", None) if self.app else None
                _inv_lvl = (
                    _explicit_lvl
                    if _explicit_lvl is not None
                    else (
                        max(1, min(7, int(_orch_lvl)))
                        if isinstance(_orch_lvl, (int, float)) and not isinstance(_orch_lvl, bool)
                        else _optional_target_level(
                            getattr(self.app, "config", {}).get("messaging_default_level")
                            if self.app and isinstance(getattr(self.app, "config", None), dict)
                            else None
                        )
                    )
                )
                invite = CrossStateP2PTransport.generate_invite_code(
                    peer_id=ident["peer_id"],
                    display_name=ident["display_name"],
                    identity_keys=ident,
                    endpoint_url=endpoint,
                    app_edition=ident.get("app_edition", "SerenityPC-Main"),
                    dead_drop_hint=dead_drop_path,
                    persona_lvl=_inv_lvl,
                    identity_display_name=ident["display_name"],
                )
                result: Dict[str, Any] = {
                    "status": "invite_generated",
                    "peer_id": ident["peer_id"],
                    "fingerprint": ident["fingerprint"],
                    "detected_wan_endpoint": endpoint,
                    "dead_drop_path": dead_drop_path,
                    "invite_length": len(invite),
                }
                if len(invite) > 12000:
                    offload_dir = dead_drop_path or None
                    if offload_dir:
                        os.makedirs(offload_dir, exist_ok=True)
                    fd, invite_path = tempfile.mkstemp(prefix="serenity_invite_", suffix=".txt", dir=offload_dir)
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        f.write(invite)
                    invite_path = os.path.abspath(invite_path)
                    result["invite_offloaded"] = True
                    result["invite_file"] = invite_path
                    result["invite_code"] = f"FILE:{invite_path}"
                    try:
                        _ttl_raw = args.get("ttl_seconds")
                        ttl_seconds = 600 if _ttl_raw in (None, "") else int(float(str(_ttl_raw).strip()))
                    except Exception:
                        ttl_seconds = 600
                    ttl_seconds = max(0, ttl_seconds)
                    result["invite_ttl_seconds"] = ttl_seconds

                    def _reap_invite(p: str = invite_path, delay: float = float(ttl_seconds)) -> None:
                        try:
                            time.sleep(delay)
                            if delay > 0 and os.path.isfile(p):
                                os.remove(p)
                        except Exception:
                            pass

                    if ttl_seconds > 0:
                        threading.Thread(target=_reap_invite, name="serenity-invite-reaper", daemon=True).start()
                        result["invite_expires_in_seconds"] = ttl_seconds
                    _swept = 0
                    for _dir in {os.path.dirname(invite_path), tempfile.gettempdir()}:
                        try:
                            _names = os.listdir(_dir)
                        except Exception:
                            continue
                        for _fn in _names:
                            _stale = os.path.join(_dir, _fn)
                            try:
                                _is_card = _fn.startswith("serenity_invite_") and _fn.endswith(".txt")
                                _is_old = _is_card and (time.time() - os.path.getmtime(_stale)) > 600.0
                            except Exception:
                                continue
                            if not _is_old:
                                continue
                            try:
                                os.remove(_stale)
                                _swept += 1
                            except Exception:
                                pass
                    result["stale_invites_swept"] = _swept
                    result["invite_note"] = (
                        "Invite card exceeds 12,000 chars and was written to disk. "
                        "Share the FILE: reference with your peer; "
                        "pair_serenity_peer(action='accept_invite') resolves FILE: refs automatically."
                        + (f" The card self-destructs in {ttl_seconds}s." if ttl_seconds > 0 else " ttl_seconds=0: the card will not auto-delete.")
                    )
                else:
                    result["invite_offloaded"] = False
                    result["invite_code"] = invite
                return json.dumps(result)
            elif action == "accept_invite":
                code = str(args.get("invite_code") or "").strip()
                if not code:
                    return json.dumps({"status": "error", "error": "'invite_code' is required for accept_invite."})
                peer = self.courier.mailbox.register_peer_from_invite(
                    code,
                    allow_overwrite=bool(args.get("allow_overwrite", False)),
                )
                try:
                    self.courier.discovery_service.sync_from_mailbox(self.courier.mailbox)
                except Exception:
                    pass
                peer_brief = {
                    k: peer.get(k)
                    for k in ("peer_id", "display_name", "identity_display_name", "persona_lvl", "app_edition", "endpoint_url", "trust_status", "s2s_fp_v2", "u2u_fp_v2")
                    if peer.get(k) not in (None, "")
                }
                fp = peer.get("fp_v2") or peer.get("fingerprint") or ""
                if fp:
                    peer_brief["fingerprint"] = fp
                return json.dumps({"status": "peer_paired", "peer": peer_brief})
            elif action == "set_dead_drop":
                peer_id = str(args.get("peer_id") or "").strip()
                dead_drop_path = str(args.get("dead_drop_path") or "").strip()
                if not peer_id or not dead_drop_path:
                    return json.dumps({"status": "error", "error": "'peer_id' and 'dead_drop_path' are required for set_dead_drop."})
                try:
                    from System.serenity_mail_courier import SerenityMailboxVault as _SMV
                    dead_drop_path = _SMV._validate_dead_drop_path(dead_drop_path)
                except ValueError as v_err:
                    return json.dumps({"status": "error", "error": str(v_err)})
                if os.path.exists(dead_drop_path) and not os.path.isdir(dead_drop_path):
                    return json.dumps({"status": "error", "error": f"dead_drop_path is not a directory: '{dead_drop_path}'"})
                try:
                    os.makedirs(dead_drop_path, exist_ok=True)
                except OSError as e:
                    return json.dumps({"status": "error", "error": f"Cannot create dead_drop_path '{dead_drop_path}': {e}"})
                res = self.courier.mailbox.set_peer_dead_drop(peer_id, dead_drop_path)
                return json.dumps({"status": "dead_drop_updated", "peer_id": peer_id, "dead_drop_path": dead_drop_path, "result": res})
            elif action == "remove_peer":
                peer_id = str(args.get("peer_id") or "").strip()
                if not peer_id:
                    return json.dumps({"status": "error", "error": "'peer_id' is required for remove_peer."})
                peer = self.courier.mailbox.get_peer(peer_id)
                removed = self.courier.mailbox.delete_peer(peer["peer_id"]) if peer else False
                if removed:
                    try:
                        self.courier._refresh_discovery_book()
                    except Exception:
                        pass
                return json.dumps({"status": "peer_removed" if removed else "not_found", "peer_id": peer_id})
            elif action == "list_peers":
                peers = self.courier.mailbox.list_peers()
                brief_peers = []
                for p in peers:
                    row_b = {
                        k: p.get(k)
                        for k in ("peer_id", "display_name", "identity_display_name", "persona_lvl", "app_edition", "endpoint_url", "dead_drop_path", "trust_status", "last_seen")
                        if p.get(k) not in (None, "")
                    }
                    row_b["has_pqc_s2s"] = bool(p.get("kem_mlkem768_public_b64u") and p.get("sig_mldsa65_public_b64u"))
                    brief_peers.append(row_b)
                srv = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
                _srv_url = getattr(srv, "base_url", "") if srv is not None else ""
                _srv_url = _srv_url if isinstance(_srv_url, str) else ""
                cfg_d = getattr(self.app, "config", None) if self.app is not None else None
                return json.dumps({
                    "status": "ok",
                    "count": len(peers),
                    "endpoint_exposure": cfg_d.get("endpoint_exposure", "addressed_lvl") if isinstance(cfg_d, dict) else "addressed_lvl",
                    "local_listener_url": _srv_url,
                    "peers": brief_peers,
                })
            else:
                return json.dumps({
                    "status": "error",
                    "error": f"Unrecognized action '{raw_action}'. Valid actions: pair_local_level, generate_invite, accept_invite, list_peers, set_dead_drop, remove_peer.",
                })

        @self.registry.register("delegate_to_serenitydev")
        def handle_delegate_to_serenitydev(args: Dict[str, Any]) -> str:
            command = str(args.get("command") or "plan").strip()
            prompt = str(args.get("prompt") or "").strip()
            workspace_path = str(args.get("workspace_path") or "").strip()
            if not prompt:
                return "Notice: 'prompt' is required for delegate_to_serenitydev."
            res = self.courier.delegate_to_serenitydev(
                command=command,
                prompt=prompt,
                workspace_path=workspace_path,
            )
            return json.dumps(res)

    # --- AST MULTI-LINE PTC PARSER (PORTED FROM SERENITYDEV v1.6.0) ---

    @classmethod
    def parse_tool_calls_static(cls, model_output: str) -> List[Tuple[str, Dict[str, Any]]]:
        """Stateless tool-call parser backed by class-level DEFAULT_TOOLS schemas."""
        schema_props_map: Dict[str, List[str]] = {}
        schema_prop_types: Dict[str, Dict[str, str]] = {}
        valid_names = set()
        for t in cls.DEFAULT_TOOLS:
            fn = t.get("function", {})
            fname = fn.get("name")
            if fname:
                valid_names.add(fname)
                props = fn.get("parameters", {}).get("properties", {})
                schema_props_map[fname] = list(props.keys())
                schema_prop_types[fname] = {
                    pk: str(pv.get("type", "")).lower()
                    for pk, pv in props.items()
                    if isinstance(pv, dict)
                }
        return cls._parse_ptc_calls_with_schema(
            model_output, valid_names, schema_props_map, schema_prop_types=schema_prop_types
        )

    def parse_ptc_calls(self, model_output: str) -> List[Tuple[str, Dict[str, Any]]]:
        """
        Extracts Programmatic Tool Calling (PTC) Python function invocations from model output
        Parses tool invocations across multiple model formats:
        - Python PTC (AST parsed)
        - Nemotron XML (<function=name><parameter=k>v</parameter></function>)
        - MiniCPM XML (<function name="..."><param name="...">v</param></function>)
        - Spark-X2.5 XML (<tool_call>name<arg_key>k</arg_key><arg_value>v</arg_value></tool_call>)
        - Olmo-3 (<function_calls>[...]</function_calls>)
        - Mistral ([TOOL_CALLS] [...])
        - Tag/JSON formats (<ctrl42>call:name{...}, {"name": "...", "arguments": ...})
        """
        valid_names = set(self.registry.list_keys())
        schema_props_map: Dict[str, List[str]] = {}
        schema_prop_types: Dict[str, Dict[str, str]] = {}
        for t in self.tools:
            fn = t.get("function", {})
            fname = fn.get("name")
            if fname:
                props = fn.get("parameters", {}).get("properties", {})
                schema_props_map[fname] = list(props.keys())
                schema_prop_types[fname] = {
                    pk: str(pv.get("type", "")).lower()
                    for pk, pv in props.items()
                    if isinstance(pv, dict)
                }
        return self._parse_ptc_calls_with_schema(
            model_output, valid_names, schema_props_map, schema_prop_types=schema_prop_types
        )

    @classmethod
    def _parse_ptc_calls_with_schema(
        cls,
        model_output: str,
        valid_names: set,
        schema_props_map: Dict[str, List[str]],
        schema_prop_types: Optional[Dict[str, Dict[str, str]]] = None,
    ) -> List[Tuple[str, Dict[str, Any]]]:
        if not model_output:
            return []

        # Handle one or more pre-opened reasoning channels (prompt ended with <think> or <|channel>thought)
        _pre_close_re = re.compile(
            r'(?i)</(?:think|thought|\|think\||\|thought\|)>|<channel\|>|(?:<\|end_message\|>\s*)?(?:<\|message_model\|>)?<\|content_text\|>'
        )
        _pre_open_re = re.compile(
            r'(?i)<(?:think|thought|\|think\||\|thought\|)>|<\|channel>thought|<\|content_thinking\|>'
        )
        while True:
            _pre_m = _pre_close_re.search(model_output)
            if not _pre_m or _pre_open_re.search(model_output[:_pre_m.start()]):
                break
            model_output = model_output[_pre_m.end():].strip()

        # Handle Harmony / ATEM thought channels (leading <|message|> or to=self before to=commentary/user/<tool>)
        if model_output.lstrip().startswith("<|message|>") or re.search(r'(?i)(?:<\|start\|>assistant\s+)?to=self(?:<\|message\|>)?', model_output):
            _harmony_non_self = list(re.finditer(
                r'(?i)<\|start\|>assistant\s+to=(?!self\b)[\w.-]+(?:<\|message\|>)?|to=(?:user|commentary|final)<\|message\|>',
                model_output,
            ))
            _cut = -1
            for _hm in _harmony_non_self:
                if not re.search(r'(?i)\bto=self\b', model_output[_hm.end():]):
                    _cut = _hm.end()
                    break
            model_output = model_output[_cut:].strip() if _cut != -1 else ""
        if model_output:
            model_output = re.sub(
                r'(?i)<\|start\|>assistant\s+to=[\w.-]+(?:<\|message\|>)?|<\|eom\|>|<\|eot\|>|<\|end_of_text\|>',
                '',
                model_output,
            ).strip()

        # Strip closed and unclosed reasoning channels before any tool-call regex runs
        model_output = re.sub(
            r'(?is)<(?:think|thought|\|think\||\|thought\|)>.*?(?:</(?:think|thought|\|think\||\|thought\|)>|$)'
            r'|\[THOUGHT\].*?(?:\[/THOUGHT\]|$)'
            r'|<\|channel>thought.*?(?:<channel\|>|$)'
            r'|(?:<\|message_model\|>)?<\|content_thinking\|>.*?(?:<\|end_message\|>(?:\s*<\|message_model\|>)?<\|content_text\|>|<\|content_text\|>|<\|end_message\|>|$)',
            '',
            model_output,
        ).strip()
        if not model_output:
            return []

        calls: List[Tuple[str, Dict[str, Any]]] = []
        alias_map = cls.TOOL_ALIAS_MAP

        def _resolve_name(raw_name: str) -> Optional[str]:
            if not raw_name:
                return None
            n = raw_name.strip().lower()
            if n in valid_names:
                return n
            if n in alias_map and alias_map[n] in valid_names:
                return alias_map[n]
            return None

        def _coerce_xml_param(raw_val: str, resolved_fn: str, key: str) -> Any:
            v = raw_val.strip()
            if v.startswith("{") or v.startswith("["):
                try:
                    return json.loads(v)
                except Exception:
                    return v
            exp_type = (schema_prop_types or {}).get(resolved_fn, {}).get(key, "")
            if exp_type == "string":
                return v
            if exp_type == "boolean":
                lv = v.lower()
                if lv in ("true", "1", "yes"):
                    return True
                if lv in ("false", "0", "no"):
                    return False
                return v
            if exp_type == "integer":
                if re.fullmatch(r'-?\d+', v):
                    return int(v)
                if re.fullmatch(r'-?\d+\.0+', v):
                    return int(float(v))
                return v
            if exp_type == "number":
                if re.fullmatch(r'-?\d+', v):
                    return int(v)
                try:
                    return float(v)
                except Exception:
                    return v
            if not exp_type:
                lv = v.lower()
                if lv == "true":
                    return True
                if lv == "false":
                    return False
                if lv == "null":
                    return None
                if re.fullmatch(r'-?(?:0|[1-9]\d*)', v):
                    return int(v)
                if re.fullmatch(r'-?(?:0|[1-9]\d*)\.\d+', v):
                    return float(v)
            return v

        def _repair_json_backslashes(text: str) -> str:
            text = re.sub(
                r'([A-Za-z]:(?:(?!\\")\\[^"\\]*)+)',
                lambda m: re.sub(r'\\\\|\\', lambda _: r'\\', m.group(1)),
                text,
            )
            return re.sub(
                r'\\(\\|["\\/bfnrt]|u[0-9a-fA-F]{4})|\\',
                lambda m: m.group(0) if m.group(1) else r'\\',
                text,
            )

        def _extract_balanced_span(text: str, open_idx: int, open_ch: str, close_ch: str) -> int:
            """Returns index right after matching close_ch (respecting quotes, escapes, and <|"|>), or -1."""
            depth = 0
            i = open_idx
            n = len(text)
            in_gemma_str = False
            str_delim = ""
            while i < n:
                if in_gemma_str:
                    end_g = text.find('<|"|>', i)
                    if end_g == -1:
                        return -1
                    i = end_g + 5
                    in_gemma_str = False
                    continue
                if str_delim:
                    if text[i] == "\\":
                        i += 2
                        continue
                    if text.startswith(str_delim, i):
                        i += len(str_delim)
                        str_delim = ""
                        continue
                    i += 1
                    continue
                if text.startswith('<|"|>', i):
                    in_gemma_str = True
                    i += 5
                    continue
                if text.startswith('"""', i) or text.startswith("'''", i):
                    str_delim = text[i:i + 3]
                    i += 3
                    continue
                ch = text[i]
                if ch in ('"', "'"):
                    str_delim = ch
                    i += 1
                    continue
                if ch == open_ch:
                    depth += 1
                elif ch == close_ch:
                    depth -= 1
                    if depth == 0:
                        return i + 1
                i += 1
            return -1

        def _extract_call_args_from_ast(call_node: ast.Call, resolved_name: str) -> Dict[str, Any]:
            parsed_args: Dict[str, Any] = {}
            schema_props = schema_props_map.get(resolved_name, [])
            for idx, pos_arg in enumerate(call_node.args):
                try:
                    val = ast.literal_eval(pos_arg)
                    key = schema_props[idx] if idx < len(schema_props) else f"arg_{idx}"
                    parsed_args[key] = val
                except Exception:
                    pass
            for kw in call_node.keywords:
                if kw.arg:
                    try:
                        parsed_args[kw.arg] = ast.literal_eval(kw.value)
                    except Exception:
                        pass
            return parsed_args

        def _walk_calls_postorder(node: ast.AST, out_calls: List[Tuple[str, Dict[str, Any]]]) -> None:
            for child in ast.iter_child_nodes(node):
                _walk_calls_postorder(child, out_calls)
            if isinstance(node, ast.Call):
                func_name = None
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                resolved = _resolve_name(func_name)
                if resolved:
                    out_calls.append((resolved, _extract_call_args_from_ast(node, resolved)))

        def _try_parse_ast_src(src: str, mode: str = "exec") -> Optional[ast.AST]:
            for candidate_src in (
                src,
                re.sub(r'\\(?![\\\'"abfnrtvoxuU0-7])', r'\\\\', src),
                re.sub(r'\\(?![\\\'"])', r'\\\\', src),
            ):
                try:
                    return ast.parse(candidate_src, mode=mode)
                except SyntaxError:
                    continue
            return None

        # 1. AST parser for Python-style code blocks or direct invocations
        candidates = re.findall(r"```(?:python|py|tool_call)?\s*(.*?)\s*```", model_output, flags=re.DOTALL)
        if not candidates:
            candidates = [model_output]

        for block in candidates:
            block_src = block.strip()
            if not block_src:
                continue
            tree = _try_parse_ast_src(block_src, mode="exec")
            if tree is not None:
                _walk_calls_postorder(tree, calls)

        if calls:
            return calls

        # 2. Nemotron XML format: <function=func_name><parameter=key>value</parameter></function>
        nemotron_matches = re.finditer(
            r'<function=([\w_]+)>(.*?)(?:<\/function>|(?=<function=)|$)',
            model_output,
            re.DOTALL | re.IGNORECASE
        )
        for m in nemotron_matches:
            raw_fn = m.group(1).strip()
            resolved = _resolve_name(raw_fn)
            if not resolved:
                continue
            body = m.group(2)
            parsed_args: Dict[str, Any] = {}
            param_matches = re.finditer(
                r'<parameter=([\w_]+)>(.*?)(?:<\/parameter>|(?=<parameter=)|$)',
                body,
                re.DOTALL | re.IGNORECASE
            )
            for pm in param_matches:
                k = pm.group(1).strip()
                parsed_args[k] = _coerce_xml_param(pm.group(2), resolved, k)
            calls.append((resolved, parsed_args))

        if calls:
            return calls

        # 3. MiniCPM XML format: <function name="func_name"><param name="key">value</param></function>
        minicpm_matches = re.finditer(
            r'<function\s+name=["\']?([\w_]+)["\']?\s*>(.*?)(?:<\/function>|$)',
            model_output,
            re.DOTALL | re.IGNORECASE
        )
        for m in minicpm_matches:
            raw_fn = m.group(1).strip()
            resolved = _resolve_name(raw_fn)
            if not resolved:
                continue
            body = m.group(2)
            parsed_args: Dict[str, Any] = {}
            param_matches = re.finditer(
                r'<param\s+name=["\']?([\w_]+)["\']?\s*>(.*?)(?:<\/param>|$)',
                body,
                re.DOTALL | re.IGNORECASE
            )
            for pm in param_matches:
                k = pm.group(1).strip()
                v = pm.group(2).strip()
                cdata = re.search(r'<!\[CDATA\[(.*?)\]\]>', v, re.DOTALL)
                if cdata:
                    v = cdata.group(1)
                else:
                    v = _coerce_xml_param(v, resolved, k)
                parsed_args[k] = v
            calls.append((resolved, parsed_args))

        if calls:
            return calls

        # 3b. ATEM / namespaced XML format: <atem:function_calls><atem:invoke name="fn"><atem:parameter name="k">v</atem:parameter></atem:invoke></atem:function_calls>
        atem_blocks = list(re.finditer(
            r'<(?:[\w.-]+:)?function_calls?\b[^>]*>([\s\S]*?)(?:<\/(?:[\w.-]+:)?function_calls?>|$)',
            model_output,
            re.IGNORECASE,
        ))
        atem_bodies = [bm.group(1) for bm in atem_blocks] if atem_blocks else (
            [model_output] if re.search(r'<(?:[\w.-]+:)?invoke\s+name=', model_output, re.IGNORECASE) else []
        )
        for abody in atem_bodies:
            for inv_m in re.finditer(
                r'<(?:[\w.-]+:)?invoke\s+name=["\']?([\w.-]+)["\']?\s*>([\s\S]*?)(?:<\/(?:[\w.-]+:)?invoke>|(?=<(?:[\w.-]+:)?invoke\b)|$)',
                abody,
                re.IGNORECASE,
            ):
                raw_fn = inv_m.group(1).strip()
                resolved = _resolve_name(raw_fn)
                if not resolved and "." in raw_fn:
                    resolved = _resolve_name(raw_fn.split(".")[-1])
                if not resolved:
                    continue
                inv_body = inv_m.group(2)
                parsed_args: Dict[str, Any] = {}
                for pm in re.finditer(
                    r'<(?:[\w.-]+:)?param(?:eter)?\s+name=["\']?([\w_]+)["\']?\s*>([\s\S]*?)(?:<\/(?:[\w.-]+:)?param(?:eter)?>|(?=<(?:[\w.-]+:)?param(?:eter)?\s)|$)',
                    inv_body,
                    re.IGNORECASE,
                ):
                    k = pm.group(1).strip()
                    v = pm.group(2).strip()
                    cdata = re.search(r'<!\[CDATA\[(.*?)\]\]>', v, re.DOTALL)
                    if cdata:
                        v = cdata.group(1)
                    else:
                        v = _coerce_xml_param(v, resolved, k)
                    parsed_args[k] = v
                calls.append((resolved, parsed_args))

        if calls:
            return calls

        # 4. Spark-X2.5 XML format: <tool_call>func_name<arg_key>k</arg_key><arg_value>v</arg_value></tool_call>
        spark_matches = re.finditer(
            r'<tool_call>\s*([a-zA-Z_]\w*)([\s\S]*?)(?:<\/tool_call>|$)',
            model_output,
            re.IGNORECASE
        )
        for m in spark_matches:
            raw_fn = m.group(1).strip()
            resolved = _resolve_name(raw_fn)
            if not resolved:
                continue
            body = m.group(2)
            if "<arg_key>" not in body.lower():
                continue
            parsed_args: Dict[str, Any] = {}
            kv_matches = re.findall(
                r'<arg_key>\s*(.*?)\s*<\/arg_key>\s*<arg_value>\s*(.*?)\s*<\/arg_value>',
                body,
                re.DOTALL | re.IGNORECASE
            )
            if not kv_matches:
                continue
            for k, v in kv_matches:
                parsed_args[k] = _coerce_xml_param(v, resolved, k)
            calls.append((resolved, parsed_args))

        if calls:
            return calls

        # 5. Mistral / Olmo / JSON array / dict within [TOOL_CALLS] or <tool_call> or <function_calls> or text
        json_containers = []
        for mistral_m in re.finditer(r'\[TOOL_CALLS\]\s*', model_output):
            j_start = mistral_m.end()
            if j_start < len(model_output) and model_output[j_start] in ("[", "{"):
                open_c = model_output[j_start]
                close_c = "]" if open_c == "[" else "}"
                j_end = _extract_balanced_span(model_output, j_start, open_c, close_c)
                if j_end != -1:
                    json_containers.append(model_output[j_start:j_end])
        for tc_m in re.finditer(r'<tool_call>\s*([\s\S]*?)\s*<\/tool_call>', model_output, re.IGNORECASE):
            tc_inner = tc_m.group(1).strip()
            if tc_inner.startswith(("{", "[")):
                json_containers.append(tc_inner)
            else:
                m_fn = re.match(r'^([a-zA-Z_]\w*)\s*(\{[\s\S]*)$', tc_inner)
                if m_fn:
                    span_end = _extract_balanced_span(tc_inner, m_fn.start(2), "{", "}")
                    if span_end != -1:
                        obj_str = tc_inner[m_fn.start(2):span_end]
                        fn_prefix = _resolve_name(m_fn.group(1))
                        if fn_prefix:
                            try:
                                parsed_obj = json.loads(obj_str.replace(r"\'", "'"))
                            except Exception:
                                try:
                                    parsed_obj = json.loads(_repair_json_backslashes(obj_str.replace(r"\'", "'")))
                                except Exception:
                                    parsed_obj = None
                            if isinstance(parsed_obj, dict) and not any(k in parsed_obj for k in ("name", "action", "tool", "function")):
                                calls.append((fn_prefix, parsed_obj))
                                continue
                        json_containers.append(obj_str)
        for fc_m in re.finditer(r'<function_calls?>\s*([\s\S]*?)\s*<\/function_calls?>', model_output, re.IGNORECASE):
            raw = fc_m.group(1).strip()
            if raw.startswith("[") or raw.startswith("{"):
                json_containers.append(raw)
            else:
                for sub_fc in re.finditer(r'<function_call>\s*([\s\S]*?)\s*<\/function_call>', raw, re.IGNORECASE):
                    if sub_fc.group(1).strip().startswith("{"):
                        json_containers.append(sub_fc.group(1).strip())

        # Check tag calls with balanced braces: <ctrl42>call:name{...} / <|tool_call>call:name{path:"C:\..."} / :name:{...}
        tag_prefix_re = re.compile(
            r'(?:<ctrl42>call:|<\|tool_call>call:|<\|tool_call\|>call:|<\|tool>call:|call:|action:|<(?:channel\|)?(?:execute_tool|executetool)>|(?<![A-Za-z0-9_]):+)\s*([\w_]+)\s*:?\s*\{',
            re.DOTALL | re.IGNORECASE,
        )
        scan_pos = 0
        while scan_pos < len(model_output):
            call_m = tag_prefix_re.search(model_output, scan_pos)
            if not call_m:
                break
            brace_open = call_m.end() - 1
            brace_end = _extract_balanced_span(model_output, brace_open, "{", "}")
            if brace_end == -1:
                scan_pos = call_m.end()
                continue
            scan_pos = brace_end
            raw_fn = call_m.group(1).strip()
            resolved = _resolve_name(raw_fn)
            if not resolved:
                continue
            raw_orig = model_output[brace_open + 1 : brace_end - 1].strip()
            if '<|"|>' in raw_orig:
                raw_orig = re.sub(
                    r'<\|"\|>(.*?)<\|"\|>',
                    lambda m: json.dumps(m.group(1)),
                    raw_orig,
                    flags=re.DOTALL,
                )
            raw_inner = raw_orig.replace('<|"', '"').replace('"|>', '"')
            args_str = "{" + raw_inner + "}"
            parsed_args: Any = {}
            try:
                parsed_args = json.loads(args_str)
            except Exception:
                try:
                    parsed_args = ast.literal_eval(args_str)
                except Exception:
                    # Handle Gemma-4 unquoted keys ({path:"..."}) and raw Windows backslashes ("C:\Users\...")
                    # without ever treating Windows drive letters (e.g. C:\) as separate keys.
                    try:
                        fixed = re.sub(
                            r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|((?:^|[{,])\s*)([A-Za-z_]\w*)\s*:(?!\s*[\\/])',
                            lambda m: m.group(1) if m.group(1) is not None else f'{m.group(2)}"{m.group(3)}":',
                            raw_inner,
                        )
                        fixed = re.sub(r',\s*$', '', fixed.strip())
                        fixed = _repair_json_backslashes(fixed)
                        parsed_args = json.loads("{" + fixed + "}")
                    except Exception:
                        parsed_args = {}
                        schema_props = schema_props_map.get(resolved, [])
                        key_matches = [
                            km for km in re.finditer(
                                r'(?:^|[,\n])\s*["\']?([A-Za-z_]\w*)["\']?\s*:(?!\s*[\\/])',
                                raw_inner,
                            )
                            if not (len(km.group(1)) == 1 and re.match(r'\s*[\\/]', raw_inner[km.end():]))
                        ]
                        if schema_props:
                            schema_matches = [km for km in key_matches if km.group(1) in schema_props]
                            if schema_matches:
                                key_matches = schema_matches
                        for idx, km in enumerate(key_matches):
                            k = km.group(1).strip()
                            v_start = km.end()
                            v_end = key_matches[idx + 1].start() if idx + 1 < len(key_matches) else len(raw_inner)
                            raw_v = raw_inner[v_start:v_end].strip().rstrip(',').strip()
                            if len(raw_v) >= 2 and raw_v[0] == raw_v[-1] and raw_v[0] in ('"', "'"):
                                q_ch = raw_v[0]
                                v: Any = raw_v[1:-1].replace(f'\\{q_ch}', q_ch)
                            else:
                                try:
                                    v = json.loads(raw_v)
                                except Exception:
                                    v = raw_v
                            parsed_args[k] = v
            if not isinstance(parsed_args, dict):
                if raw_inner.strip() in ("...", "…") or parsed_args == {Ellipsis}:
                    parsed_args = {"expr": "..."}
                else:
                    parsed_args = {}
            calls.append((resolved, parsed_args))

        if calls:
            return calls

        if not json_containers:
            i = 0
            n_out = len(model_output)
            while i < n_out:
                if model_output[i] == "{":
                    end_idx = _extract_balanced_span(model_output, i, "{", "}")
                    if end_idx != -1:
                        json_containers.append(model_output[i:end_idx])
                        i = end_idx
                        continue
                    else:
                        json_containers.append(model_output[i:])
                        break
                i += 1

        for jc in json_containers:
            parsed = None
            try:
                parsed = json.loads(jc.replace(r"\'", "'"))
            except Exception:
                try:
                    parsed = ast.literal_eval(jc)
                except Exception:
                    try:
                        parsed = json.loads(_repair_json_backslashes(jc.replace(r"\'", "'")))
                    except Exception:
                        pass
            if isinstance(parsed, list):
                items = parsed
            elif isinstance(parsed, dict):
                items = [parsed]
            else:
                items = []

            for item in items:
                if not isinstance(item, dict):
                    continue
                raw_name = (
                    item.get("name")
                    or item.get("action")
                    or item.get("tool")
                    or item.get("function")
                )
                if isinstance(raw_name, dict):
                    raw_name = raw_name.get("name")
                resolved = _resolve_name(str(raw_name) if raw_name else "")
                if not resolved:
                    continue
                args_data = (
                    item.get("arguments")
                    or item.get("parameters")
                    or item.get("action_input")
                    or item.get("input")
                    or {}
                )
                if isinstance(args_data, str):
                    try:
                        args_data = json.loads(args_data)
                    except Exception:
                        try:
                            args_data = ast.literal_eval(args_data)
                        except Exception:
                            args_data = {"raw": args_data}
                if not isinstance(args_data, dict):
                    args_data = {"raw": args_data}
                calls.append((resolved, args_data))

        if not calls and valid_names:
            # Multi-line / nested-paren prose-embedded PTC fallback (e.g. prose + multiple tool calls)
            names_pat = "|".join(sorted((re.escape(n) for n in valid_names | set(alias_map.keys())), key=len, reverse=True))
            py_call_re = re.compile(rf'(?<![.\w])({names_pat})\s*\(', re.IGNORECASE)
            py_pos = 0
            while py_pos < len(model_output):
                pm = py_call_re.search(model_output, py_pos)
                if not pm:
                    break
                if pm.group(1).lower() in ("search", "ls", "terminal") and not re.match(r'^[A-Za-z_]\w*\($', pm.group(0)):
                    py_pos = pm.end()
                    continue
                # Skip Python 'def func_name(' stub definitions
                prefix_line = model_output[max(0, pm.start() - 12):pm.start()]
                if re.search(r'\bdef\s+$', prefix_line):
                    py_pos = pm.end()
                    continue
                paren_open = pm.end() - 1
                paren_end = _extract_balanced_span(model_output, paren_open, "(", ")")
                if paren_end == -1:
                    py_pos = pm.end()
                    continue
                py_pos = paren_end
                resolved = _resolve_name(pm.group(1))
                if not resolved:
                    continue
                raw_args = model_output[paren_open + 1 : paren_end - 1].strip()
                if not raw_args:
                    calls.append((resolved, {}))
                    continue
                expr = _try_parse_ast_src(f"{resolved}({raw_args})", mode="eval")
                if expr is not None and isinstance(getattr(expr, "body", None), ast.Call):
                    _walk_calls_postorder(expr.body, calls)

        return calls

    parse_tool_calls = parse_ptc_calls


    def execute(self, call_name: str, args: Dict[str, Any], allowed_tools: Optional[set] = None) -> str:
        """Executes a tool call via the modular registry with graceful fallbacks.

        Budget & Limits port (2026-12-12): honors user tool-exposure toggles
        (config['disabled_tools'], config['serenitydev_exposed']) and truncates
        observations to config['tool_output_token_cap'] via budget_limits.
        """
        print(f"[TOOL] Executing: {call_name} with args: {args}")
        cfg = getattr(self.app, "config", None) if self.app is not None else {}
        cfg_dict = cfg if isinstance(cfg, dict) else {}
        _l5_unres = bool(cfg_dict.get("operation_security_unrestriction", False))
        if not _l5_unres:
            try:
                _l5_unres = int(cfg_dict.get("max_subagent_access_tier", 2) or 2) >= 5
            except (TypeError, ValueError):
                _l5_unres = False
        if allowed_tools is not None and call_name not in allowed_tools and not _l5_unres:
            return f"[SECURITY RESTRICTION] Tool '{call_name}' is not permitted for the active persona level."
        try:
            from System.budget_limits import tool_is_disabled, enforce_tool_cap, apply_tool_output_guard
        except Exception:
            try:
                from budget_limits import tool_is_disabled, enforce_tool_cap, apply_tool_output_guard
            except Exception:
                tool_is_disabled = None
                enforce_tool_cap = None
                apply_tool_output_guard = None
        if tool_is_disabled is not None and tool_is_disabled(call_name, cfg_dict):
            return f"Notice: Tool '{call_name}' is disabled by user tool-exposure settings. Please answer directly using your baseline knowledge."
        try:
            if self.registry.has(call_name):
                result = self.registry.execute(call_name, args)
            else:
                return f"Notice: Tool '{call_name}' is not recognized in the registry. Please answer directly using your baseline knowledge."
        except Exception as e:
            return f"Notice: Tool '{call_name}' execution encountered an issue ({str(e)}). Please answer using available knowledge."
        if call_name != "delegate_subtask":
            if apply_tool_output_guard is not None:
                try:
                    result = apply_tool_output_guard(result, call_name, cfg_dict)
                except Exception:
                    pass
            if enforce_tool_cap is not None:
                try:
                    return enforce_tool_cap(result, cfg_dict)
                except Exception:
                    return result
        return result

    def get_definitions(self, level: int = 1, user_query: Optional[str] = None) -> List[Dict[str, Any]]:
        """Returns tool definitions permitted for the current persona level and offline state."""
        if level < 2:
            return []

        from System.network_guard import is_offline_mode
        cfg = getattr(self.app, "config", None) or {}
        is_offline = is_offline_mode() or bool(cfg.get("offline_mode", False))

        base_tools = self.tools
        # --- Budget & Limits port: user tool-exposure filtering (2026-12-12) ---
        try:
            from System.budget_limits import filter_definitions as _filter_tool_defs
            base_tools = _filter_tool_defs(base_tools, cfg)
        except Exception:
            try:
                from budget_limits import filter_definitions as _filter_tool_defs
                base_tools = _filter_tool_defs(base_tools, cfg)
            except Exception:
                pass
        if is_offline:
            base_tools = [t for t in base_tools if t["function"]["name"] not in ("web_search",)]

        is_true_signal = (
            level == 7
            and user_query is not None
            and str(cfg.get("cecilia_delegation_mode", "")).lower().strip() == "true_signal"
        )

        if is_true_signal:
            uq = str(user_query)
            allowed_names = {
                "read_file",
                "read_file_range",
                "write_file",
                "patch_file",
                "list_directory",
                "map_codebase",
                "organize_files",
                "run_terminal_command",
                "mcsp_circuit_sandbox",
            }
            if re.search(r'(?i)\b(?:peer|mail|inbox|outbox|quarantine|friend|invite|share chat|p2p)\b', uq):
                allowed_names.update({
                    "send_peer_message", "send_peer_mail", "check_serenity_mailbox",
                    "manage_quarantine_mail", "share_chat_with_peer", "pair_serenity_peer",
                })
            if re.search(r'(?i)\b(?:rgb|lighting|led|glow)\b', uq):
                allowed_names.add("control_rgb")
            if re.search(r'(?i)\b(?:serenitydev|mcp)\b', uq):
                allowed_names.update({"control_serenitydev", "delegate_to_serenitydev"})
            if re.search(r'(?i)\b(?:image|picture|photo|draw|diagram|gif|video|animate|render)\b', uq):
                allowed_names.update({"generate_image", "generate_video"})
            if re.search(r'(?i)\b(?:cpu|gpu|vram|ram|utilization|system stats|hardware|temp)\b', uq):
                allowed_names.add("get_system_stats")
            allowed_names.add("wait_timer")
            if re.search(r'(?i)\b(?:lean4?|theorem|proof|barrier|arxiv|eccc|complexity|mcsp|circuit|truth.?table)\b', uq):
                allowed_names.update({"research_knowledge_search", "lean4_verify", "mcsp_circuit_sandbox"})
                if not is_offline:
                    allowed_names.add("arxiv_eccc_fetch")
        else:
            allowed_names = {
                "get_system_stats",
                "wait_timer",
                "control_rgb",
                "generate_image",
                "generate_video",
                "read_file",
                "read_file_range",
                "write_file",
                "patch_file",
                "list_directory",
                "map_codebase",
                "organize_files",
                "control_serenitydev",
                "run_terminal_command",
                "mcsp_circuit_sandbox",
                "send_peer_message",
                "send_peer_mail",
                "check_serenity_mailbox",
                "manage_quarantine_mail",
                "share_chat_with_peer",
                "pair_serenity_peer",
                "delegate_to_serenitydev",
                "research_knowledge_search",
                "lean4_verify",
            }
        if not is_offline:
            allowed_names.add("web_search")
            allowed_names.add("arxiv_eccc_fetch")
        if level >= 6 and (not self.app or self.app.config.get("delegation_enabled", True)):
            if level == 6 or self.app.config.get("cecilia_delegation_mode", "shadow_wizard") == "shadow_wizard":
                allowed_names.add("delegate_subtask")
        _filtered = [t for t in base_tools if t["function"]["name"] in allowed_names]
        # Part B — delegate_subtask metadata: surface the active delegation_mode +
        # step plan so the tool-driven orchestrator honors the same plan as auto_pipeline.
        try:
            if "delegate_subtask" in allowed_names:
                from System.orchestration_manager import build_delegation_directive
                _directive = build_delegation_directive(self.app)
                if _directive:
                    _filtered = [
                        ({**t, "function": {**t["function"], "description": str(t["function"].get("description", "")).rstrip() + "\n\n" + _directive}}
                         if t["function"]["name"] == "delegate_subtask" else t)
                        for t in _filtered
                    ]
        except Exception:
            pass
        normalized: List[Dict[str, Any]] = []
        for t in _filtered:
            if not isinstance(t, dict):
                continue
            fn = t.get("function") if isinstance(t.get("function"), dict) else t
            fn_norm = dict(fn)
            if "parameters" in fn_norm:
                fn_norm["parameters"] = _normalize_schema_types(fn_norm["parameters"])
            normalized.append({"type": "function", "function": fn_norm})
        return normalized

    def get_python_stubs(self, level: int = 1, user_query: Optional[str] = None, allowed_names: Optional[set] = None) -> str:
        """Generates typed Python function stubs for Programmatic Tool Calling (PTC - arXiv:2608.06370v1)."""
        tools = self.get_definitions(level, user_query=user_query)
        if allowed_names is not None:
            tools = [t for t in tools if t.get("function", {}).get("name") in allowed_names]
        if not tools:
            return ""
        stubs = ["# Available Tools (Programmatic Tool Calling - execute via Python function call):"]
        for t in tools:
            f = t["function"]
            name = f["name"]
            desc = f["description"]
            params = f.get("parameters", {}).get("properties", {})
            req = f.get("parameters", {}).get("required", [])

            args_list = []
            for p_name, p_info in params.items():
                p_type = p_info.get("type", "str")
                py_type = "str"
                if p_type in ("integer", "int"):
                    py_type = "int"
                elif p_type in ("array", "list"):
                    py_type = "list"
                elif p_type in ("object", "dict"):
                    py_type = "dict"
                elif p_type in ("boolean", "bool"):
                    py_type = "bool"

                if p_name in req:
                    args_list.append(f"{p_name}: {py_type}")
                else:
                    args_list.append(f"{p_name}: {py_type} = None")

            args_str = ", ".join(args_list)
            stubs.append(f'def {name}({args_str}):\n    """{desc}"""\n    ...')
        return "\n\n".join(stubs)

    def get_gemma_declarations(self, level: int, user_query: Optional[str] = None) -> str:
        """Generates Gemma-4 official template-aligned tool declarations string."""
        def official_q(s):
            return f'<|"|>{s}<|"|>'
        tool_defs = ""
        tools = self.get_definitions(level, user_query=user_query)
        for t in tools:
            f = t["function"]
            t_params = f.get("parameters", {})
            t_props = t_params.get("properties", {})
            t_prop_str = ",".join([
                f"{k}:{{description:{official_q(v.get('description',''))},type:{official_q(v.get('type','STRING'))}}}"
                for k, v in t_props.items()
            ])
            t_req_str = ",".join([official_q(r) for r in t_params.get("required", [])])

            tool_defs += f"<|tool>declaration:{f['name']}{{description:{official_q(f['description'])},parameters:{{properties:{{{t_prop_str}}},required:[{t_req_str}]}}}}<tool|>\n"
        if tools:
            tool_defs += "\n"
        return tool_defs