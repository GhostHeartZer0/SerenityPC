"""
Serenity Vault Security & Cryptographic Storage Manager.
Provides AES-256-GCM authenticated encryption (SERENITY_ENCZ_V2, read-only V1),
Argon2id master key derivation (with atomic PBKDF2 v1 -> Argon2id v2 migration),
startup lock authentication, and fail-safe transaction-backed archive migration.
"""

import os
import re
import sys
import json
import zlib
import hmac
import shutil
import secrets
import hashlib
import datetime
from typing import Optional, Dict, Any, List, Tuple

try:
    from System.serenity_utils import safe_zlib_decompress
except ImportError:
    try:
        from serenity_utils import safe_zlib_decompress
    except ImportError:
        def safe_zlib_decompress(compressed: bytes, max_bytes: int = 50 * 1024 * 1024) -> bytes:
            decomp = zlib.decompressobj()
            out = decomp.decompress(compressed, max_bytes)
            if decomp.unconsumed_tail:
                raise ValueError("Compressed payload exceeds maximum safe decompression size.")
            return out + decomp.flush()

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    CRYPTO_AVAILABLE = True
except ImportError:
    AESGCM = None
    CRYPTO_AVAILABLE = False

try:
    from System.pqc_crypto import (
        ARGON2ID_DESKTOP,
        ENCZ_V2_MAGIC,
        PQC_V2_KDF_OS_HKDF,
        PQC_V2_PREFIX,
        compute_vault_verifier_v2,
        derive_argon2id_key,
        encz_v2_decrypt,
        encz_v2_encrypt,
        load_or_create_os_master_key,
        secret_v2_decrypt,
        secret_v2_encrypt,
        verify_vault_verifier_v2,
    )
    PQC_V2_AVAILABLE = True
except ImportError:
    try:
        from pqc_crypto import (
            ARGON2ID_DESKTOP,
            ENCZ_V2_MAGIC,
            PQC_V2_KDF_OS_HKDF,
            PQC_V2_PREFIX,
            compute_vault_verifier_v2,
            derive_argon2id_key,
            encz_v2_decrypt,
            encz_v2_encrypt,
            load_or_create_os_master_key,
            secret_v2_decrypt,
            secret_v2_encrypt,
            verify_vault_verifier_v2,
        )
        PQC_V2_AVAILABLE = True
    except ImportError:
        PQC_V2_AVAILABLE = False
        ARGON2ID_DESKTOP = (65536, 3, 4)
        ENCZ_V2_MAGIC = b"SERENITY_ENCZ_V2"
        PQC_V2_PREFIX = "pqc_v2:"


DISCLAIMER_WARNING_TEXT = (
    "======================================================================\n"
    "⚠️ CRITICAL SECURITY & DATA LOSS WARNING ⚠️\n"
    "======================================================================\n"
    "SERENITY PC USES INDUSTRY-GRADE AES-256-GCM AUTHENTICATED ENCRYPTION.\n"
    "THERE IS NO BACKDOOR, MASTER RECOVERY KEY, OR CLOUD RESET MECHANISM.\n\n"
    "IF YOU LOSE OR FORGET YOUR MASTER PASSWORD, ALL ENCRYPTED CHAT ARCHIVES\n"
    "WILL BE PERMANENTLY AND IRREVERSIBLY UNREADABLE. NEITHER SERENITY NOR\n"
    "ANY DEVELOPER CAN RECOVER YOUR ENCRYPTED DATA WITHOUT THE PASSWORD.\n\n"
    "PROCEED ONLY IF YOU HAVE RECORDED OR MEMORIZED YOUR PASSWORD SAFELY.\n"
    "======================================================================"
)


class VaultManager:
    """Manages master password verification, AES-256-GCM encryption, and safe file migration."""
    
    PBKDF2_ITERATIONS = 250_000
    SALT_SIZE = 16
    NONCE_SIZE = 12
    MIN_PASSWORD_LENGTH = 8
    HEADER_MAGIC = ENCZ_V2_MAGIC
    LEGACY_HEADER_MAGIC = b"SERENITY_ENCZ_V1"
    KDF_PROFILE_V2 = "argon2id-v2-std"

    def __init__(self, history_dir: str, state_dir: str):
        self.history_dir = os.path.abspath(history_dir)
        self.state_dir = os.path.abspath(state_dir)
        self.default_state_dir = self.state_dir
        self.state_file = os.path.join(self.state_dir, "vault_state.json")
        
        self._session_key: Optional[bytes] = None
        self._is_locked: bool = True
        self._lock_callbacks = []
        self._state: Dict[str, Any] = self._load_state()

        if self._state.get("lock_enabled", False):
            self._is_locked = True
            self._auto_unlock_from_env()
        else:
            self._is_locked = False

    def set_user_context(self, user_dir: Optional[str] = None, history_dir: Optional[str] = None):
        """Switches the active vault context to a specific user's directory and history."""
        target_hist = os.path.abspath(history_dir) if history_dir else self.history_dir
        target_state_dir = self.state_dir
        target_state_file = self.state_file
        if user_dir:
            u_dir_abs = os.path.abspath(user_dir)
            u_state_file = os.path.join(u_dir_abs, "vault_state.json")
            if os.path.exists(u_state_file):
                target_state_dir = u_dir_abs
                target_state_file = u_state_file
            else:
                target_state_dir = getattr(self, "default_state_dir", self.state_dir)
                target_state_file = os.path.join(target_state_dir, "vault_state.json")

        if target_state_file == self.state_file:
            self.history_dir = target_hist
            if not self._is_locked and self._session_key:
                return

        self.history_dir = target_hist
        self.state_dir = target_state_dir
        self.state_file = target_state_file
        self._state = self._load_state()
        self._session_key = None
        self._notify_lock_callbacks()
        if self._state.get("lock_enabled", False):
            self._is_locked = True
            self._auto_unlock_from_env()
        else:
            self._is_locked = False

    def create_profile_vault(self, user_dir: str, history_dir: str, password: str) -> Tuple[bool, str]:
        """Initializes a new vault state for a newly created profile with its own password."""
        if not self.is_crypto_available():
            return False, "Cryptography package (AESGCM) is not available."
        if not password or len(password) < self.MIN_PASSWORD_LENGTH:
            return False, f"Password must be at least {self.MIN_PASSWORD_LENGTH} characters long."

        u_dir_abs = os.path.abspath(user_dir)
        h_dir_abs = os.path.abspath(history_dir)
        os.makedirs(u_dir_abs, exist_ok=True)
        os.makedirs(h_dir_abs, exist_ok=True)

        new_salt = secrets.token_bytes(self.SALT_SIZE)
        m_kib, t, p = ARGON2ID_DESKTOP
        new_key = self.derive_key(password, new_salt, kdf_version=2, m_kib=m_kib, t=t, p=p)
        new_verifier = self._compute_verifier(new_key, kdf_version=2)

        now_iso = datetime.datetime.now().isoformat()
        state = {
            "lock_enabled": True,
            "kdf_version": 2,
            "kdf_profile": self.KDF_PROFILE_V2,
            "m_kib": m_kib,
            "t": t,
            "p": p,
            "salt_hex": new_salt.hex(),
            "verifier_hash": new_verifier,
            "verifier_v2": new_verifier,
            "auto_lock_seconds": 0,
            "created_at": now_iso,
            "last_migration": now_iso
        }
        state_file = os.path.join(u_dir_abs, "vault_state.json")
        with open(state_file, "w", encoding="utf-8") as fp:
            json.dump(state, fp, indent=4)

        # Set active context to this new profile and keep it unlocked
        self.state_dir = u_dir_abs
        self.state_file = state_file
        self.history_dir = h_dir_abs
        self._state = state
        self._session_key = new_key
        self._is_locked = False
        return True, "Vault password set successfully."

    def _find_env_file(self) -> Optional[str]:
        """Locates the .env file in workspace root or state parent directory."""
        candidates = [
            os.path.join(self.state_dir, ".env"),
            os.path.join(os.path.dirname(self.state_dir), ".env"),
            os.path.join(os.getcwd(), ".env"),
        ]
        for p in candidates:
            if os.path.isfile(p):
                return p
        return None

    def _unseal_env_value(self, raw_val: str) -> str:
        if raw_val and raw_val.startswith(PQC_V2_PREFIX) and PQC_V2_AVAILABLE:
            key_file = os.path.join(self.state_dir, ".serenity_env_master.dpapi")
            master_key = load_or_create_os_master_key(key_file)
            return secret_v2_decrypt(raw_val, master_key, field_ctx="env:storage_key").decode("utf-8")
        return raw_val

    def get_env_storage_key(self, env_path: Optional[str] = None) -> Optional[str]:
        """Reads encrypted storage key / password from .env or os.environ (supports pqc_v2:)."""
        target = env_path or self._find_env_file()
        if target and os.path.isfile(target):
            try:
                with open(target, "r", encoding="utf-8") as fp:
                    for line in fp:
                        line = line.strip()
                        if not line or line.startswith("#") or "=" not in line:
                            continue
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v = v.strip().strip("'\"")
                        if k in ("SERENITY_ENCRYPTED_STORAGE_KEY", "SERENITY_STORAGE_KEY", "SERENITY_VAULT_KEY", "SERENITY_VAULT_PASSWORD") and v:
                            return self._unseal_env_value(v)
            except Exception as e:
                print(f"[VAULT] Warning: Failed reading .env file: {e}", file=sys.stderr)
        for var in ("SERENITY_ENCRYPTED_STORAGE_KEY", "SERENITY_STORAGE_KEY", "SERENITY_VAULT_KEY", "SERENITY_VAULT_PASSWORD"):
            if val := os.environ.get(var):
                try:
                    return self._unseal_env_value(val.strip().strip("'\""))
                except Exception as e:
                    print(f"[VAULT] Warning: Failed unsealing env {var}: {e}", file=sys.stderr)
        return None

    def _auto_unlock_from_env(self):
        """Attempts auto-unlocking if a valid encrypted storage key or master password is provided in .env."""
        if not self.is_lock_enabled() or not self.is_crypto_available():
            return
        env_val = self.get_env_storage_key()
        if not env_val:
            return
        try:
            kdf_ver = self._active_kdf_version()
            stored_v = str(self._state.get("verifier_v2") or self._state.get("verifier_hash", ""))
            # Check if hex 32-byte key
            if len(env_val) == 64 and all(c in "0123456789abcdefABCDEF" for c in env_val):
                candidate_key = bytes.fromhex(env_val)
                verifier = self._compute_verifier(candidate_key, kdf_version=kdf_ver)
                if hmac.compare_digest(verifier, stored_v):
                    self._session_key = candidate_key
                    self._is_locked = False
                    print("[VAULT] Serenity Vault unlocked automatically via .env storage key.")
                    return
            # Check if password
            if self.unlock(env_val):
                print("[VAULT] Serenity Vault unlocked automatically via .env master password.")
        except Exception as e:
            print(f"[VAULT] Note: .env key auto-unlock did not match: {e}", file=sys.stderr)

    @classmethod
    def sync_env_storage_key(cls, storage_key: str, env_path: Optional[str] = None, state_dir: Optional[str] = None) -> bool:
        """Safely updates or appends the DPAPI-sealed pqc_v2: SERENITY_ENCRYPTED_STORAGE_KEY in .env (fails closed)."""
        if not storage_key:
            return False
        if not PQC_V2_AVAILABLE:
            print("[VAULT] Refusing to write plaintext storage key to .env: PQC v2 unavailable.", file=sys.stderr)
            return False
        target = env_path or os.path.join(os.getcwd(), ".env")
        try:
            s_dir = state_dir or os.path.join(os.path.dirname(os.path.abspath(target)), "System")
            master_key = load_or_create_os_master_key(os.path.join(s_dir, ".serenity_env_master.dpapi"))
            if str(storage_key).startswith(PQC_V2_PREFIX):
                plaintext_key = secret_v2_decrypt(
                    storage_key, master_key, field_ctx="env:storage_key"
                )
            else:
                plaintext_key = storage_key
            encrypted_val = secret_v2_encrypt(
                plaintext_key, master_key, field_ctx="env:storage_key", kdf_id=PQC_V2_KDF_OS_HKDF
            )
        except Exception as e:
            print(f"[VAULT] Failed to seal .env storage key: {e}", file=sys.stderr)
            return False
        lines = []
        key_found = False
        env_var_name = "SERENITY_ENCRYPTED_STORAGE_KEY"
        if os.path.isfile(target):
            try:
                with open(target, "r", encoding="utf-8") as fp:
                    lines = fp.readlines()
            except Exception:
                lines = []

        new_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped.startswith("#") and "=" in stripped:
                k = stripped.split("=", 1)[0].strip()
                if k in (env_var_name, "SERENITY_STORAGE_KEY", "SERENITY_VAULT_KEY"):
                    new_lines.append(f"{env_var_name}={encrypted_val}\n")
                    key_found = True
                    continue
            new_lines.append(line)

        if not key_found:
            if new_lines and not new_lines[-1].endswith("\n"):
                new_lines[-1] += "\n"
            new_lines.append(f"{env_var_name}={encrypted_val}\n")

        try:
            with open(target, "w", encoding="utf-8") as fp:
                fp.writelines(new_lines)
            if os.name != "nt":
                try:
                    os.chmod(target, 0o600)
                except OSError:
                    pass
            return True
        except Exception as e:
            print(f"[VAULT] Failed to sync .env storage key: {e}", file=sys.stderr)
            return False

    def _load_state(self) -> Dict[str, Any]:
        """Loads vault configuration state from disk."""
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r", encoding="utf-8") as fp:
                    return json.load(fp)
            except Exception as e:
                print(f"[VAULT] Warning: Failed to read vault state: {e}", file=sys.stderr)
        return {
            "lock_enabled": False,
            "salt_hex": "",
            "verifier_hash": "",
            "auto_lock_seconds": 0,
            "last_migration": None
        }

    @staticmethod
    def _atomic_write_bytes(target_path: str, data: bytes):
        parent = os.path.dirname(os.path.abspath(target_path))
        os.makedirs(parent, exist_ok=True)
        tmp_path = f"{target_path}.{os.getpid()}.{os.urandom(4).hex()}.tmp"
        try:
            with open(tmp_path, "wb") as fp:
                fp.write(data)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp_path, target_path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise

    def _save_state(self):
        """Persists vault configuration state to disk."""
        os.makedirs(self.state_dir, exist_ok=True)
        payload = json.dumps(self._state, indent=2).encode("utf-8")
        self._atomic_write_bytes(self.state_file, payload)

    def is_crypto_available(self) -> bool:
        return CRYPTO_AVAILABLE and AESGCM is not None

    def is_lock_enabled(self) -> bool:
        return bool(self._state.get("lock_enabled", False))

    def is_locked(self) -> bool:
        return self.is_lock_enabled() and self._is_locked

    def get_profile_age_hours(self) -> float:
        """Returns the age of the active user profile/vault in hours."""
        ts_candidates = []
        for key in ("created_at", "last_migration"):
            raw_iso = self._state.get(key)
            if raw_iso and isinstance(raw_iso, str):
                try:
                    dt = datetime.datetime.fromisoformat(raw_iso)
                    ts_candidates.append(dt.timestamp())
                except Exception:
                    pass
        if self.state_dir != getattr(self, "default_state_dir", self.state_dir):
            for path_cand in (self.state_file, os.path.join(self.state_dir, "config.json")):
                if path_cand and os.path.exists(path_cand):
                    try:
                        ts_candidates.append(os.path.getctime(path_cand))
                    except Exception:
                        pass
        elif self.state_file and os.path.exists(self.state_file):
            try:
                ts_candidates.append(os.path.getctime(self.state_file))
            except Exception:
                pass
        if not ts_candidates:
            return 0.0
        oldest_ts = min(ts_candidates)
        now_ts = datetime.datetime.now().timestamp()
        return max(0.0, (now_ts - oldest_ts) / 3600.0)

    def has_full_repo_read_access(self, min_age_hours: float = 72.0) -> bool:
        """
        Grants full repository read access ONLY if:
        1. User profile has a master password enabled (lock_enabled == True),
        2. Vault is currently unlocked, and
        3. Profile is at least `min_age_hours` (72 hours) old.
        """
        if not self.is_lock_enabled() or self.is_locked():
            return False
        if not self._state.get("salt_hex") or not self._state.get("verifier_hash"):
            return False
        return self.get_profile_age_hours() >= float(min_age_hours)

    def get_auto_lock_seconds(self) -> int:
        return int(self._state.get("auto_lock_seconds", 0))

    def set_auto_lock_seconds(self, seconds: int):
        self._state["auto_lock_seconds"] = max(0, int(seconds))
        self._save_state()

    def _active_kdf_version(self) -> int:
        if "kdf_version" in self._state:
            return int(self._state["kdf_version"])
        return 1 if self._state.get("salt_hex") else 2

    def derive_key(
        self,
        password: str,
        salt: bytes,
        kdf_version: Optional[int] = None,
        m_kib: Optional[int] = None,
        t: Optional[int] = None,
        p: Optional[int] = None,
    ) -> bytes:
        """Derives a 256-bit AES key using Argon2id (v2) or legacy PBKDF2-HMAC-SHA256 (v1)."""
        ver = int(kdf_version) if kdf_version is not None else self._active_kdf_version()
        if ver == 1:
            return hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt,
                self.PBKDF2_ITERATIONS,
            )
        if not PQC_V2_AVAILABLE:
            raise RuntimeError("System.pqc_crypto (Argon2id) is required for v2 key derivation.")
        def_m, def_t, def_p = ARGON2ID_DESKTOP
        return derive_argon2id_key(
            password,
            salt,
            m_kib=int(m_kib if m_kib is not None else self._state.get("m_kib", def_m)),
            t=int(t if t is not None else self._state.get("t", def_t)),
            p=int(p if p is not None else self._state.get("p", def_p)),
        )

    def _compute_verifier(self, key: bytes, kdf_version: Optional[int] = None) -> str:
        """Computes HMAC-SHA256 verifier (v2) or legacy SHA-256 verifier (v1)."""
        ver = int(kdf_version) if kdf_version is not None else self._active_kdf_version()
        if ver == 1:
            return hashlib.sha256(key + b"SERENITY_VAULT_VERIFIER_TAG").hexdigest()
        return compute_vault_verifier_v2(key)

    def verify_password(self, password: str) -> bool:
        """Validates the password against the stored verifier hash (v2 or v1)."""
        if not self.is_lock_enabled():
            return True

        salt_hex = self._state.get("salt_hex", "")
        kdf_ver = self._active_kdf_version()
        stored_verifier = (
            self._state.get("verifier_v2") or self._state.get("verifier_hash", "")
            if kdf_ver >= 2
            else self._state.get("verifier_hash", "")
        )
        if not salt_hex or not stored_verifier:
            return False

        salt = bytes.fromhex(salt_hex)
        key = self.derive_key(password, salt, kdf_version=kdf_ver)
        verifier = self._compute_verifier(key, kdf_version=kdf_ver)
        return hmac.compare_digest(verifier, stored_verifier)

    def _upgrade_v1_to_v2(self, password: str, old_key: bytes) -> bytes:
        """Atomically migrates a v1 PBKDF2 vault & archives to Argon2id v2 + SERENITY_ENCZ_V2."""
        m_kib, t, p = ARGON2ID_DESKTOP
        new_salt = secrets.token_bytes(self.SALT_SIZE)
        new_key = self.derive_key(password, new_salt, kdf_version=2, m_kib=m_kib, t=t, p=p)
        new_verifier = self._compute_verifier(new_key, kdf_version=2)

        ok, msg = self._migrate_vault_files(source_key=old_key, target_key=new_key, to_encrypted=True)
        if not ok:
            raise RuntimeError(f"v1->v2 archive migration failed: {msg}")

        # Migrate trim_pending_queue.encz if present in state_dir
        q_path = os.path.join(self.state_dir, "trim_pending_queue.encz")
        if os.path.isfile(q_path):
            with open(q_path, "rb") as fp:
                q_raw = fp.read()
            if q_raw.startswith(self.LEGACY_HEADER_MAGIC):
                q_plain = self.decrypt_data(q_raw, custom_key=old_key, context_id="trim_pending_queue")
                q_v2 = self.encrypt_data(q_plain, custom_key=new_key, context_id="trim_pending_queue")
                self._atomic_write_bytes(q_path, q_v2)

        now_iso = datetime.datetime.now().isoformat()
        self._state["kdf_version"] = 2
        self._state["kdf_profile"] = self.KDF_PROFILE_V2
        self._state["m_kib"] = m_kib
        self._state["t"] = t
        self._state["p"] = p
        self._state["salt_hex"] = new_salt.hex()
        self._state["verifier_hash"] = new_verifier
        self._state["verifier_v2"] = new_verifier
        if not self._state.get("created_at"):
            self._state["created_at"] = self._state.get("last_migration") or now_iso
        self._state["last_migration"] = now_iso
        self._save_state()
        return new_key

    def unlock(self, password: str) -> bool:
        """Attempts to unlock the vault, upgrading v1 PBKDF2 vaults atomically to Argon2id v2."""
        if not self.is_lock_enabled():
            self._is_locked = False
            return True

        if not self.is_crypto_available():
            raise RuntimeError("Cryptography library is required for vault decryption.")

        salt_hex = self._state.get("salt_hex", "")
        kdf_ver = self._active_kdf_version()
        stored_verifier = (
            self._state.get("verifier_v2") or self._state.get("verifier_hash", "")
            if kdf_ver >= 2
            else self._state.get("verifier_hash", "")
        )
        if not salt_hex or not stored_verifier:
            return False

        salt = bytes.fromhex(salt_hex)
        key = self.derive_key(password, salt, kdf_version=kdf_ver)
        verifier = self._compute_verifier(key, kdf_version=kdf_ver)

        if hmac.compare_digest(verifier, stored_verifier):
            if kdf_ver == 1 and PQC_V2_AVAILABLE:
                key = self._upgrade_v1_to_v2(password, key)
                print("[VAULT] Migrated v1 PBKDF2 vault atomically to Argon2id v2.")
            self._session_key = key
            self._is_locked = False
            print("[VAULT] Serenity Vault unlocked successfully.")
            return True
        return False

    def register_lock_callback(self, callback):
        """Registers a zero-arg callable invoked whenever the vault locks or switches user."""
        if callable(callback) and callback not in self._lock_callbacks:
            self._lock_callbacks.append(callback)

    def _notify_lock_callbacks(self):
        for cb in list(getattr(self, "_lock_callbacks", [])):
            try:
                cb()
            except Exception as e:
                print(f"[VAULT] Lock callback error: {e}")

    def lock(self):
        """Immediately locks the vault, purges the session key, and clears transient search buffers."""
        if self.is_lock_enabled():
            self._session_key = None
            self._is_locked = True
            print("[VAULT] Serenity Vault locked.")
        self._notify_lock_callbacks()

    def set_password(self, new_password: str, current_password: Optional[str] = None) -> Tuple[bool, str]:
        """
        Enables lock or updates master password.
        Re-encrypts all existing histories with full backup & rollback safety.
        """
        if not self.is_crypto_available():
            return False, "Cryptography package (AESGCM) is not available."

        if not new_password or len(new_password) < self.MIN_PASSWORD_LENGTH:
            return False, f"Master password must be at least {self.MIN_PASSWORD_LENGTH} characters long."

        was_enabled = self.is_lock_enabled()
        old_key = self._session_key

        if was_enabled:
            if not current_password or not self.verify_password(current_password):
                return False, "Current master password verification failed."
            old_salt = bytes.fromhex(self._state["salt_hex"])
            old_key = self.derive_key(current_password, old_salt, kdf_version=self._active_kdf_version())

        # 1. Derive new v2 Argon2id key & verifier
        m_kib, t, p = ARGON2ID_DESKTOP
        new_salt = secrets.token_bytes(self.SALT_SIZE)
        new_key = self.derive_key(new_password, new_salt, kdf_version=2, m_kib=m_kib, t=t, p=p)
        new_verifier = self._compute_verifier(new_key, kdf_version=2)

        # 2. Transactional migration with rollback
        success, msg = self._migrate_vault_files(
            source_key=old_key,
            target_key=new_key,
            to_encrypted=True
        )
        if not success:
            return False, f"Migration failed. Rollback executed: {msg}"

        # 3. Update state
        now_iso = datetime.datetime.now().isoformat()
        self._state["lock_enabled"] = True
        self._state["kdf_version"] = 2
        self._state["kdf_profile"] = self.KDF_PROFILE_V2
        self._state["m_kib"] = m_kib
        self._state["t"] = t
        self._state["p"] = p
        self._state["salt_hex"] = new_salt.hex()
        self._state["verifier_hash"] = new_verifier
        self._state["verifier_v2"] = new_verifier
        if not self._state.get("created_at"):
            self._state["created_at"] = self._state.get("last_migration") or now_iso
        self._state["last_migration"] = now_iso
        self._save_state()

        self._session_key = new_key
        self._is_locked = False
        return True, "Master password set and history archives encrypted successfully."

    def encrypt_vault(self, password: str, target_history_dir: Optional[str] = None) -> Tuple[bool, str]:
        """
        Encrypts plaintext history files (.jsonz -> .encz) using master password.
        If vault is not enabled yet, sets password and enables vault lock.
        If vault is already enabled, verifies password and executes safe transactional migration.
        """
        if not self.is_crypto_available():
            return False, "Cryptography package (AESGCM) is not available."

        if not password or len(password) < self.MIN_PASSWORD_LENGTH:
            return False, f"Master password must be at least {self.MIN_PASSWORD_LENGTH} characters long."

        if not self.is_lock_enabled():
            return self.set_password(password)

        if not self.verify_password(password):
            return False, "Master password verification failed."

        salt = bytes.fromhex(self._state["salt_hex"])
        key = self.derive_key(password, salt)

        orig_hist = self.history_dir
        if target_history_dir:
            self.history_dir = os.path.abspath(target_history_dir)

        try:
            success, msg = self._migrate_vault_files(
                source_key=key,
                target_key=key,
                to_encrypted=True
            )
            if not success:
                return False, f"Encryption failed. Rollback executed: {msg}"

            self._session_key = key
            self._is_locked = False
            self._state["last_migration"] = datetime.datetime.now().isoformat()
            self._save_state()
            return True, f"Active profile history archives encrypted successfully."
        finally:
            if target_history_dir:
                self.history_dir = orig_hist

    def disable_lock(self, current_password: str) -> Tuple[bool, str]:
        """
        Disables vault lock and decrypts all `.encz` archives back to `.jsonz`.
        Full rollback safety included.
        """
        if not self.is_lock_enabled():
            return True, "Vault lock is already disabled."

        if not self.verify_password(current_password):
            return False, "Current master password verification failed."

        salt = bytes.fromhex(self._state["salt_hex"])
        current_key = self.derive_key(current_password, salt)

        # Decrypt all files back to .jsonz
        success, msg = self._migrate_vault_files(
            source_key=current_key, 
            target_key=None, 
            to_encrypted=False
        )
        if not success:
            return False, f"Decryption migration failed. Rollback executed: {msg}"

        self._state["lock_enabled"] = False
        self._state["salt_hex"] = ""
        self._state["verifier_hash"] = ""
        self._state["verifier_v2"] = ""
        self._state["last_migration"] = datetime.datetime.now().isoformat()
        self._save_state()

        self._session_key = None
        self._is_locked = False
        return True, "Vault lock disabled and all archives decrypted to plaintext format."

    def encrypt_data(
        self, data_bytes: bytes, custom_key: Optional[bytes] = None, context_id: str = "history"
    ) -> bytes:
        """
        Encrypts arbitrary bytes using AES-256-GCM in SERENITY_ENCZ_V2 format.
        """
        key = custom_key or self._session_key
        if not key:
            raise PermissionError("Vault is locked or master key is missing.")
        if not self.is_crypto_available() or not PQC_V2_AVAILABLE:
            raise RuntimeError("Cryptography (AESGCM + pqc_crypto) is required for AES-256-GCM.")
        return encz_v2_encrypt(data_bytes, key, context_id=context_id, compress=False)

    def decrypt_data(
        self, payload_bytes: bytes, custom_key: Optional[bytes] = None, context_id: str = "history"
    ) -> bytes:
        """
        Decrypts SERENITY_ENCZ_V2 (and read-only legacy SERENITY_ENCZ_V1) AES-256-GCM payloads.
        """
        key = custom_key or self._session_key
        if not key:
            raise PermissionError("Vault is locked or master key is missing.")
        if not self.is_crypto_available():
            raise RuntimeError("Cryptography library is required for AES-256-GCM.")

        if payload_bytes.startswith(self.HEADER_MAGIC):
            if not PQC_V2_AVAILABLE:
                raise RuntimeError("System.pqc_crypto is required for SERENITY_ENCZ_V2 decryption.")
            return encz_v2_decrypt(payload_bytes, key, context_id=context_id)

        if payload_bytes.startswith(self.LEGACY_HEADER_MAGIC):
            offset = len(self.LEGACY_HEADER_MAGIC)
            nonce = payload_bytes[offset : offset + self.NONCE_SIZE]
            ciphertext = payload_bytes[offset + self.NONCE_SIZE :]
            return AESGCM(key).decrypt(nonce, ciphertext, self.LEGACY_HEADER_MAGIC)

        raise ValueError("Payload does not contain valid Serenity Vault encryption header.")

    def read_history_messages(self, path: str) -> List[Dict[str, Any]]:
        """
        Safely reads and decrypts history messages directly in memory.
        Supports both plaintext `.history.jsonz` and encrypted `.history.encz` (V2 & V1).
        """
        if not os.path.exists(path):
            raise FileNotFoundError(f"History file not found: {path}")

        with open(path, "rb") as fp:
            raw_data = fp.read()

        if (
            path.endswith(".encz")
            or raw_data.startswith(self.HEADER_MAGIC)
            or raw_data.startswith(self.LEGACY_HEADER_MAGIC)
        ):
            if self.is_locked() or not self._session_key:
                raise PermissionError("Vault is locked. Master password required to read encrypted archive.")
            decrypted_compressed = self.decrypt_data(raw_data)
            decompressed = safe_zlib_decompress(decrypted_compressed).decode("utf-8")
            return json.loads(decompressed)
        else:
            decompressed = safe_zlib_decompress(raw_data).decode("utf-8")
            return json.loads(decompressed)

    def backup_history_archive(self, path: str, backup_root: Optional[str] = None) -> Tuple[bool, str]:
        """Creates a fail-closed, ciphertext-preserving pre-modification backup of a history archive."""
        try:
            from System.history_oversight import BackupGuard
        except ImportError:
            from history_oversight import BackupGuard
        return BackupGuard().backup_file(path, backup_root=backup_root)

    def write_history_messages(self, path: str, messages: List[Dict[str, Any]]):
        """
        Safely compresses and encrypts history messages to disk.
        If vault is active, writes to `.history.encz`.
        Centralized whitespace guard: collapses 3+ consecutive newlines and
        strips content edges so stripped tool/thought blocks never stack
        excess blank padding between turns. Framing/encryption untouched.
        """
        sanitized: List[Dict[str, Any]] = []
        for _m in messages:
            if isinstance(_m, dict) and isinstance(_m.get("content"), str):
                _m = dict(_m)
                _m["content"] = re.sub(r"\n{3,}", "\n\n", _m["content"]).strip()
            sanitized.append(_m)
        json_bytes = json.dumps(sanitized).encode("utf-8")
        compressed = zlib.compress(json_bytes)

        if self.is_lock_enabled():
            if not self._session_key:
                raise PermissionError("Vault lock is enabled and locked; refusing to write plaintext history.")
            if path.endswith(".encz"):
                target_path = path
            elif path.endswith(".jsonz"):
                target_path = path[:-6] + ".encz"
            else:
                target_path = path + ".encz"
            encrypted_payload = self.encrypt_data(compressed)
            self._atomic_write_bytes(target_path, encrypted_payload)
            # Remove old unencrypted file if path changed
            if target_path != path and os.path.exists(path):
                try: os.remove(path)
                except: pass
        else:
            if path.endswith(".jsonz"):
                target_path = path
            elif path.endswith(".encz"):
                target_path = path[:-5] + ".jsonz"
            else:
                target_path = path + ".jsonz"
            self._atomic_write_bytes(target_path, compressed)

    def _migrate_vault_files(
        self, 
        source_key: Optional[bytes], 
        target_key: Optional[bytes], 
        to_encrypted: bool
    ) -> Tuple[bool, str]:
        """
        [TRANSACTION-SAFE BATCH MIGRATION WITH AUTOMATIC BACKUP & ROLLBACK]
        Guarantees zero data loss:
        1. Backs up all history files to a temporary directory.
        2. Encrypts or decrypts every file and verifies that the output decrypts/parses accurately.
        3. If any failure occurs, restores the entire backup and aborts cleanly.
        """
        if not os.path.exists(self.history_dir):
            return True, "No history directory found."

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = os.path.join(self.history_dir, "backups", f"migration_backup_{timestamp}")
        os.makedirs(backup_dir, exist_ok=True)

        try:
            # 1. Discover all history files (root + user subdirectories)
            all_files_rel = []
            for root, dirs, files in os.walk(self.history_dir):
                dirs[:] = [d for d in dirs if d != "backups"]
                for f in files:
                    if f.endswith(".history.jsonz") or f.endswith(".history.encz"):
                        rel_path = os.path.relpath(os.path.join(root, f), self.history_dir)
                        all_files_rel.append(rel_path)

            if not all_files_rel:
                shutil.rmtree(backup_dir, ignore_errors=True)
                return True, "No history files to migrate."

            print(f"[VAULT] Backing up {len(all_files_rel)} history archives to {backup_dir}...")
            for rel_f in all_files_rel:
                src = os.path.join(self.history_dir, rel_f)
                dst = os.path.join(backup_dir, rel_f)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)

            # 2. Execute migration step-by-step with verification
            staged_deletions = []
            staged_creations = []

            for rel_f in all_files_rel:
                src_path = os.path.join(self.history_dir, rel_f)
                with open(src_path, "rb") as fp:
                    raw_data = fp.read()

                # A. Obtain original decompressed JSON content
                if (
                    rel_f.endswith(".encz")
                    or raw_data.startswith(self.HEADER_MAGIC)
                    or raw_data.startswith(self.LEGACY_HEADER_MAGIC)
                ):
                    if not source_key:
                        raise ValueError(f"Cannot decrypt {rel_f} without source master key.")
                    decrypted_raw = self.decrypt_data(raw_data, custom_key=source_key)
                    decompressed_str = safe_zlib_decompress(decrypted_raw).decode("utf-8")
                else:
                    decompressed_str = safe_zlib_decompress(raw_data).decode("utf-8")

                # Verify JSON structure
                parsed_json = json.loads(decompressed_str)

                # B. Prepare transformed payload
                compressed_bytes = zlib.compress(json.dumps(parsed_json).encode("utf-8"))

                if to_encrypted:
                    target_filename = rel_f.replace(".history.jsonz", ".history.encz")
                    target_path = os.path.join(self.history_dir, target_filename)
                    os.makedirs(os.path.dirname(target_path), exist_ok=True)
                    transformed_data = self.encrypt_data(compressed_bytes, custom_key=target_key)
                    
                    # Verify immediately that transformed data can be decrypted and verified
                    verify_decomp = safe_zlib_decompress(self.decrypt_data(transformed_data, custom_key=target_key)).decode("utf-8")
                    if verify_decomp != json.dumps(parsed_json):
                        raise ValueError(f"Integrity verification failed for {target_filename}")
                else:
                    target_filename = rel_f.replace(".history.encz", ".history.jsonz")
                    target_path = os.path.join(self.history_dir, target_filename)
                    os.makedirs(os.path.dirname(target_path), exist_ok=True)
                    transformed_data = compressed_bytes
                    
                    verify_decomp = safe_zlib_decompress(transformed_data).decode("utf-8")
                    if verify_decomp != json.dumps(parsed_json):
                        raise ValueError(f"Integrity verification failed for {target_filename}")

                # Write target file atomically
                self._atomic_write_bytes(target_path, transformed_data)
                staged_creations.append(target_path)

                if target_path != src_path:
                    staged_deletions.append(src_path)

            # 3. If all files verified successfully, remove old obsolete files
            for old_path in staged_deletions:
                if os.path.exists(old_path):
                    os.remove(old_path)

            if to_encrypted:
                shutil.rmtree(backup_dir, ignore_errors=True)
                print(f"[VAULT] Successfully migrated and verified {len(all_files_rel)} encrypted archives.")
            else:
                print(f"[VAULT] Successfully migrated {len(all_files_rel)} archives (Backup retained at {backup_dir}).")
            return True, "Migration completed successfully."

        except Exception as e:
            print(f"[VAULT] FATAL MIGRATION ERROR: {e}. INITIATING AUTOMATIC ROLLBACK...", file=sys.stderr)
            # Automatic Rollback
            try:
                for created in staged_creations:
                    if os.path.exists(created):
                        try: os.remove(created)
                        except: pass
                for root, dirs, files in os.walk(backup_dir):
                    for f in files:
                        b_file = os.path.join(root, f)
                        rel_b = os.path.relpath(b_file, backup_dir)
                        restore_path = os.path.join(self.history_dir, rel_b)
                        os.makedirs(os.path.dirname(restore_path), exist_ok=True)
                        shutil.copy2(b_file, restore_path)
                print("[VAULT] Rollback complete. Original archives restored intact.", file=sys.stderr)
            except Exception as rollback_err:
                print(f"[VAULT] CRITICAL: Rollback encountered error: {rollback_err}", file=sys.stderr)

            return False, str(e)
