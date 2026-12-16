#!/usr/bin/env python3
"""
Pre-commit hook to scan staged files for potential secrets and private files.
Walks the staged diff (excluding deletions) and checks for patterns such as API keys,
private keys, user data, chat history, board files, local configs, and vault databases.
"""

import sys
import re
import subprocess

BLOCKED_FILES = [
    r"^\.env$",
    r"^.*\.env(\..+)?$",
    r"^.*\.pem$",
    r"^.*\.key$",
    r"^.*\.pfx$",
    r"^.*\.p12$",
    r"^.*id_(rsa|ed25519)$",
    r"^Users/.*",
    r"^History/.*",
    r"^Board/.*",
    r"^Logs/.*",
    r"^Media/Generated/.*",
    r"^Misc/.*",
    r"^scratch/.*",
    r"^build/.*",
    r"^\.?tmp/.*",
    r"^\.vscode/.*",
    r"^MagicMock/.*",
    r"^System/vault/.*",
    r"^.*vault_state\.json$",
    r"^.*rlhf_logs\.json$",
    r"^.*dmn_backbone\.json$",
    r"^.*rgb_state\.json$",
    r"^System/subagents\.json$",
    r"^System/config\.json$",
    r"^System/\.pyre_configuration$",
    r"^System/PATCH_MANIFEST\.json$",
    r"^System/prime_handoff.*\.md$",
    r"^Training Station/station_config\.json$",
    r"^Training Station/monitor_state\.json$",
    r"^.*trim_pending_queue.*$",
    r"^.*trim_oversight_state\.json$",
    r"^.*level_customizations.*$",
    r"^.*/backups/.*",
    r"^.*\.history\.(encz|jsonz)$",
    r"^.*\.smp$",
    r"^.*\.encz$",
    r"^.*\.dpapi$",
    r"^.*\.db$",
    r"^.*\.sqlite3?$",
    r"^.*\.p2p\.bak$",
    r"^.*\.bak(_.*)?$",
    r"^.*\.exe$",
    r"^.*[Dd]esktop\.ini$",
]

SECRET_PATTERNS = [
    (r"(?i)(api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key)\s*[:=]\s*['\"][A-Za-z0-9_\-\.]{16,}['\"]", "High-entropy API/auth token"),
    (r"-----BEGIN (RSA|EC|DSA|OPENSSH|PRIVATE) KEY-----", "Unencrypted private key"),
    (r"(?i)bearer\s+[A-Za-z0-9_\-\.]{24,}", "Bearer token"),
    (r"(?i)ghp_[A-Za-z0-9]{36}", "GitHub personal access token"),
    (r"(?i)sk-[A-Za-z0-9]{32,}", "OpenAI API key"),
    (r"(?i)AIza[0-9A-Za-z-_]{35}", "Google API key"),
]


# Defense-in-depth: redact secret-shaped tokens from any text before it reaches
# the console/CI logs. Each alternative is a fixed literal prefix followed by a
# bounded single-character-class run, so matching is linear (ReDoS-safe).
_SECRET_SCRUB_RE = re.compile(
    r"(?i)(?:ghp_|sk-|AIza|xox[baprs]-|AKIA|-----BEGIN)[A-Za-z0-9_\-\.]{4,}"
)


def _scrub_for_log(text: str) -> str:
    """Return *text* with any secret-shaped token replaced by ``[REDACTED]``.

    Violation messages are built from repo-relative filenames and static category
    labels only; this scrubber guarantees that even a future regression cannot
    leak a secret value (token/key/PEM header) into the pre-commit output.
    """
    return _SECRET_SCRUB_RE.sub("[REDACTED]", text)


def check_staged_files():
    try:
        # Exclude deleted files (diff-filter=d) so `git rm --cached` cleanup commits pass!
        res = subprocess.check_output(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=d"],
            text=True,
        )
    except Exception as e:
        print(f"[SECURITY CHECK] Failed to check staged files: {e}")
        return 0

    staged_files = [f.strip() for f in res.splitlines() if f.strip()]
    if not staged_files:
        return 0

    violations = []

    for filename in staged_files:
        for blocked_pat in BLOCKED_FILES:
            if re.match(blocked_pat, filename, re.IGNORECASE):
                violations.append(f"Blocked file staged: {filename} matches sensitive pattern '{blocked_pat}'")

    for filename in staged_files:
        try:
            diff_text = subprocess.check_output(
                ["git", "diff", "--cached", "-U0", "--", filename],
                text=True,
                errors="replace",
            )
        except Exception:
            continue

        for line in diff_text.splitlines():
            if not line.startswith("+") or line.startswith("+++"):
                continue
            added_content = line[1:]
            for pat, desc in SECRET_PATTERNS:
                if re.search(pat, added_content):
                    violations.append(f"Potential secret in {filename}: matches {desc}")
                    break

    if violations:
        print("\n" + "=" * 70)
        print("[SECURITY CHECK ERROR] Commit rejected. Potential secrets/private files detected:")
        # Violation strings carry only repo-relative filenames and static
        # rule-category labels -- never matched secret content. _scrub_for_log()
        # is defense-in-depth so even a future edit cannot leak a secret token
        # to the console/CI logs (see 'sensitive data in logs' guidance).
        for v in violations:
            print(f" - {_scrub_for_log(v)}")
        print("=" * 70)
        print("If this is a false positive, verify the file or use 'git commit --no-verify'.\n")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(check_staged_files())
