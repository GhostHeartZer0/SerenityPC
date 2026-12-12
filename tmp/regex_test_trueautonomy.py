# -*- coding: utf-8 -*-
"""Empirical test: spec destructive_cmd_pat (Step 5) vs Prime amendment.
Task 2.1 evidence (Cecilia manifest). Run: EnvM venv python."""
import re

ORIG = re.compile(
    r'(?i)(?:\b(?:format|diskpart|bcdedit|shutdown|reboot|reg\s+delete|cipher\s+/w)\b|'
    r'\brm\s+-[^\n]*r[^\n]*f\s+(?:/|~|\*|[A-Za-z]:[\\/])|'
    r'\b(?:del|erase|rd|rmdir)\s+/[sqf\s]+(?:[A-Za-z]:\\(?:\s|$|\*)|\\windows\b|\\users\b))'
)

PROP = re.compile(
    r'(?i)(?:'
    r'(?:^|[&|;\n])\s*(?:format(?:\.com)?|diskpart|bcdedit|shutdown|reboot|reg(?:\.exe)?\s+delete|cipher\s+/w)\b'
    r'|\brm\s+-[^\n]*r[^\n]*f\s+(?:/|~|\*|[A-Za-z]:[\\/]|\.\\?(?![A-Za-z0-9_]))'
    r'|\b(?:del|erase|rmdir|rd)\b(?=[^\n]*\s/s\b)'
    r'|\b(?:del|erase|rmdir|rd)\s+/[sqf\s]+(?:[A-Za-z]:\\(?:\s|$|\*)|\\windows\b|\\users\b|\.+(?=\s|$))'
    r')'
)

# (command, expected_blocked_under_true_autonomy, note)
CORPUS = [
    ("format C:", True, "TP disk format"),
    ("format.com /q C:", True, "TP format.com is the real utility"),
    ("formatter", False, "not the format command"),
    ("reformat", False, "not the format command"),
    ("echo format", False, "FP fix: word as argument"),
    ("type shutdown.txt", False, "FP fix: word as filename argument"),
    ("diskpart", True, "TP interactive disk tool"),
    ("shutdown /s /t 0", True, "TP"),
    ("  shutdown /r /t 0", True, "TP leading whitespace"),
    ("reboot", True, "TP"),
    ("reg delete HKLM\\Software\\Foo /f", True, "TP"),
    ("reg.exe delete HKLM\\Software\\Foo /f", True, "FN fix: .exe suffix"),
    ("cipher /w:C", True, "TP wipe free space"),
    ("cipher /w", True, "TP"),
    ("cipher /c", False, "not destructive"),
    ("bcdedit /set {current} safeboot minimal", True, "TP (recovery = manual, per D.2)"),
    ("rm -rf /", True, "TP"),
    ("rm -rf ~", True, "TP"),
    ("rm -rf C:\\", True, "TP"),
    ("rm -rf C:/", True, "TP"),
    ("rm -rf *", True, "TP"),
    ("rm -rf .", True, "FN fix: current dir"),
    ("rm -rf ./", True, "FN fix"),
    ("rm -rf ../", True, "FN fix"),
    ("rm -rf ..", True, "FN fix"),
    ("rm -rf .git", False, "decision: repo-local, recoverable; NOT blocked"),
    ("rm file.txt", False, "targeted delete allowed"),
    ("rm -r folder", False, "recursive w/o force: allowed (documented)"),
    ("rm -fr /", False, "original flag-order quirk kept (r-then-f); documented FN"),
    ("git rm -rf build/", False, "recoverable via git"),
    ("del /f /q temp.txt", False, "targeted allowed"),
    ("del /q /f \"C:\\path with spaces\\file.txt\"", False, "targeted quoted allowed"),
    ("del /s /q build\\", True, "FN fix: recursive quiet delete"),
    ("del /s temp.txt", True, "FN fix: recursive"),
    ("del /q C:\\", True, "TP drive root"),
    ("del /q C:\\projects\\build\\temp.obj", False, "targeted drive-path file allowed (no /s)"),
    ("del /f /s /q C:\\", True, "TP"),
    ("erase /s /q x", True, "erase alias recursive"),
    ("rd /s /q node_modules", True, "FN fix"),
    ("rd /s node_modules", True, "FN fix (no /q)"),
    ("rd /q .", True, "dot target"),
    ("rmdir /s /q C:\\Windows", True, "TP"),
    ("rmdir /s /q C:\\Users", True, "TP"),
    ("rmdir /s /q \"C:\\build dir\"", True, "TP recursive quoted"),
    ("dir", False, "allowed"),
    ("dir /s /b", False, "allowed"),
    ("foo && format C:", True, "TP after separator"),
    ("foo & shutdown /s", True, "TP after single &"),
    ("echo hi | reboot", True, "TP after pipe"),
    ("cd C:\\ && del /s /q build", True, "TP after && chain"),
    ("type reboot.log", False, "FP fix"),
    ("cmd /c format C:", False, "documented residual FN (wrapper); floor not prison"),
    ("del C:\\nonexistent_dir", False, "rd/del without /s only empty dirs: allowed"),
    ("echo foo\necho bar\nformat C:", True, "TP newline-separated command position"),
    ("type reboot.log\nshutdown /s /t 0", True, "TP second line command position"),
]

def run(regex, name):
    print(f"== {name} ==")
    fails = 0
    for cmd, expected, note in CORPUS:
        got = bool(regex.search(cmd))
        ok = got == expected
        if not ok:
            fails += 1
        print(f"{'PASS' if ok else 'FAIL'} | blocked={got!s:5} expected={expected!s:5} | {cmd} | {note}")
    print(f"-- {name}: {len(CORPUS)-fails}/{len(CORPUS)} pass, {fails} fail --\n")
    return fails

f1 = run(ORIG, "ORIGINAL (spec Step 5)")
f2 = run(PROP, "PROPOSED (Prime amendment)")
print("SUMMARY:", "ORIG fails", f1, "| PROP fails", f2)