"""
Serenity P2P Messaging, Encrypted Mail (.smp / .bmb), Level 2 Courier Agent,
and SerenityDev MCP Frontend Bridge for SerenityPC & SerenityPC Legacy.

Features:
- SERENITY_SMP_V1 Authenticated Encryption (zlib + AES-256-GCM + X25519 ECDH / Ed25519 signing)
  with backward-compatible Project Brainuke (.bmb) packet import/export.
- Lightweight Cross-State P2P Transport: Pure-Python RFC 5389 STUN WAN endpoint discovery,
  signed 'serenity-peer://' invite cards, direct HTTPS/MCP push, and automatic fallback to
  SQLite store-and-forward outbox + encrypted Dead-Drop (.smp) file exchange.
- Contextual Quarantine Sandbox: Screens inbound peer packets for prompt injection or
  manipulation risk (< 0.4 auto-admit for 72h veteran profiles; >= 0.4 or < 72h held in quarantine)
  with bounded influence_weight (0.25) to protect Cecilia (Lvl 7) and Brainuke Throne.
- 72-Hour Profile Age Trust Gate: Integrates directly with VaultManager.has_full_repo_read_access(72.0).
- SerenityDev MCP Frontend Client: Connects SerenityPC to SerenityDev (port 8002/8443 /mcp)
  as a subagent and IDE frontend with per-subagent collapsible dropdown stream events.
"""

import os
import sys
import re
import json
import time
import uuid
import zlib
import base64
import socket
import struct
import sqlite3
import hashlib
import threading
import hmac
import urllib.request
import urllib.error
import urllib.parse
import ssl
import contextlib
import ipaddress
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Callable

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives import hashes, serialization
    CRYPTO_AVAILABLE = True
except ImportError:
    AESGCM = None
    X25519PrivateKey = None
    Ed25519PrivateKey = None
    CRYPTO_AVAILABLE = False

try:
    from System.network_guard import is_offline_mode, _is_loopback as _is_loopback_host
except ImportError:
    def is_offline_mode() -> bool:
        return False
def _is_blocked_ssrf_host(host: str) -> bool:
    """Blocks link-local, cloud metadata (169.254.0.0/16), multicast, and unspecified IPs (incl. IPv4-mapped & DNS)."""
    clean = (host or "").strip().strip("[]").split("%", 1)[0].lower()
    if not clean:
        return True
    if clean in ("localhost", "127.0.0.1", "::1"):
        return False
    if clean in ("0.0.0.0", "::", "metadata.google.internal"):
        return True

    def _ip_blocked(ip_obj) -> bool:
        mapped = getattr(ip_obj, "ipv4_mapped", None)
        if mapped is not None:
            ip_obj = mapped
        if ip_obj.is_loopback:
            return False
        return bool(ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified)

    try:
        return _ip_blocked(ipaddress.ip_address(clean))
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(clean, None)
        for info in infos:
            addr = info[4][0].split("%", 1)[0]
            try:
                if _ip_blocked(ipaddress.ip_address(addr)):
                    return True
            except ValueError:
                continue
    except OSError:
        pass
    return False

try:
    from System.pqc_crypto import (
        CHANNEL_S2S,
        CHANNEL_U2U,
        CTX_AUTH,
        CTX_AUTH_S2S,
        CTX_AUTH_U2U,
        CTX_ENVELOPE,
        CTX_ENVELOPE_S2S,
        CTX_ENVELOPE_U2U,
        CTX_HANDSHAKE,
        DualIdentityV2,
        IdentityPrivateV2,
        IdentityPublicV2,
        KEM_DOMAIN_ENVELOPE,
        KEM_DOMAIN_S2S,
        KEM_DOMAIN_U2U,
        SMP_V2_MAGIC,
        b64u_decode,
        b64u_encode,
        canonical_json,
        channel_crypto_domains,
        hybrid_sign,
        hybrid_verify,
        load_or_create_os_master_key,
        seal_column,
        sign_http_request_v2,
        smp_v2_decrypt,
        smp_v2_encrypt_kem,
        smp_v2_encrypt_passphrase,
        unseal_column,
        verify_http_request_v2,
    )
    PQC_V2_AVAILABLE = True
except ImportError:
    try:
        from pqc_crypto import (
            CHANNEL_S2S,
            CHANNEL_U2U,
            CTX_AUTH,
            CTX_AUTH_S2S,
            CTX_AUTH_U2U,
            CTX_ENVELOPE,
            CTX_ENVELOPE_S2S,
            CTX_ENVELOPE_U2U,
            CTX_HANDSHAKE,
            DualIdentityV2,
            IdentityPrivateV2,
            IdentityPublicV2,
            KEM_DOMAIN_ENVELOPE,
            KEM_DOMAIN_S2S,
            KEM_DOMAIN_U2U,
            SMP_V2_MAGIC,
            b64u_decode,
            b64u_encode,
            canonical_json,
            channel_crypto_domains,
            hybrid_sign,
            hybrid_verify,
            load_or_create_os_master_key,
            seal_column,
            sign_http_request_v2,
            smp_v2_decrypt,
            smp_v2_encrypt_kem,
            smp_v2_encrypt_passphrase,
            unseal_column,
            verify_http_request_v2,
        )
        PQC_V2_AVAILABLE = True
    except ImportError:
        PQC_V2_AVAILABLE = False
        SMP_V2_MAGIC = b"SERENITY_SMP_V2\x00"
        CHANNEL_S2S = "s2s"
        CHANNEL_U2U = "u2u"
        CTX_AUTH = "SERENITY-SIG-V2-AUTH"
        CTX_AUTH_S2S = "SERENITY-SIG-V2-AUTH-S2S"
        CTX_AUTH_U2U = "SERENITY-SIG-V2-AUTH-U2U"
        CTX_ENVELOPE = "SERENITY-SIG-V2-ENVELOPE"
        CTX_ENVELOPE_S2S = "SERENITY-SIG-V2-ENVELOPE-S2S"
        CTX_ENVELOPE_U2U = "SERENITY-SIG-V2-ENVELOPE-U2U"
        KEM_DOMAIN_ENVELOPE = b"SERENITY-PQC-V2-KEM-ENVELOPE"
        KEM_DOMAIN_S2S = b"SERENITY-PQC-V2-KEM-S2S"
        KEM_DOMAIN_U2U = b"SERENITY-PQC-V2-KEM-U2U"


# ==============================================================================
# 0. STANDALONE FOLDER & PYINSTALLER ONEDIR ENVIRONMENT RESOLVER
# ==============================================================================

class SerenityEnvResolver:
    """
    Canonical environment & path resolver for SerenityPC (Main) and SerenityPC Legacy.
    Ensures identical behavior across:
      1. Standalone Source Folder (`python main.py` or `run.bat`)
      2. PyInstaller `--onedir` (`SerenityPC.exe` + `_internal/` where `sys._MEIPASS` != writable root)
      3. PyInstaller `--onefile` (`SerenityPC.exe` with ephemeral `sys._MEIPASS`)
    """

    @staticmethod
    def is_frozen() -> bool:
        return bool(getattr(sys, "frozen", False))

    @staticmethod
    def get_writable_root(app: Any = None) -> str:
        """
        Always returns the persistent, writable application root directory
        (never the read-only or ephemeral `_internal` / `sys._MEIPASS` bundle directory).
        """
        if app is not None:
            for attr in ("script_dir", "BASE_DIR"):
                cand = getattr(app, attr, None)
                if cand and isinstance(cand, str):
                    abs_cand = os.path.abspath(cand)
                    if os.path.basename(abs_cand).lower() == "_internal":
                        abs_cand = os.path.dirname(abs_cand)
                    if os.path.isdir(abs_cand):
                        return abs_cand

        if getattr(sys, "frozen", False) and getattr(sys, "executable", None):
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
            if os.path.basename(exe_dir).lower() == "_internal":
                exe_dir = os.path.dirname(exe_dir)
            return exe_dir

        here = os.path.dirname(os.path.abspath(__file__))
        if os.path.basename(here).lower() == "system":
            here = os.path.dirname(here)
        if os.path.basename(here).lower() == "_internal":
            here = os.path.dirname(here)
        return here

    @staticmethod
    def get_bundle_root(app: Any = None) -> str:
        """
        Returns the PyInstaller unpacked bundle directory (`_internal` / `sys._MEIPASS`)
        when frozen, or the writable root when running from a standalone source folder.
        """
        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass and os.path.isdir(meipass):
                return os.path.abspath(meipass)
        return SerenityEnvResolver.get_writable_root(app)

    @staticmethod
    def get_users_root(app: Any = None) -> str:
        if app is not None and hasattr(app, "dirs") and isinstance(app.dirs, dict):
            u_dir = app.dirs.get("Users") or app.dirs.get("users")
            if u_dir and isinstance(u_dir, str):
                return os.path.abspath(u_dir)
        root = SerenityEnvResolver.get_writable_root(app)
        users_dir = os.path.join(root, "Users")
        os.makedirs(users_dir, exist_ok=True)
        return users_dir

    @staticmethod
    def get_active_username(app: Any = None) -> str:
        raw_user = "Default"
        if app is not None:
            cand = None
            if hasattr(app, "get_active_username") and callable(app.get_active_username):
                try:
                    cand = app.get_active_username()
                except Exception:
                    cand = None
            elif hasattr(app, "config") and isinstance(app.config, dict):
                cand = app.config.get("username")
            if isinstance(cand, str) and cand.strip() and not cand.lstrip().startswith(("<MagicMock", "MagicMock")):
                raw_user = cand
        clean_user = "".join(c for c in str(raw_user).strip() if c.isalnum() or c in ("-", "_", " ")).strip()
        if not clean_user or clean_user.startswith("MagicMock"):
            return "Default"
        return clean_user

    @staticmethod
    def get_user_dir(app: Any = None, username: Optional[str] = None) -> str:
        uname = username or SerenityEnvResolver.get_active_username(app)
        u_dir = os.path.join(SerenityEnvResolver.get_users_root(app), uname)
        os.makedirs(u_dir, exist_ok=True)
        return u_dir

    @staticmethod
    def get_extended_archive_dir(app: Any = None) -> str:
        raw = ""
        if app is not None:
            cfg = getattr(app, "config", None)
            if isinstance(cfg, dict):
                raw = str(cfg.get("extended_archive_dir") or "").strip()
            if not raw and hasattr(app, "dirs") and isinstance(app.dirs, dict):
                raw = str(app.dirs.get("ExtendedArchive") or "").strip()
        if not raw:
            raw = str(os.environ.get("SERENITY_EXTENDED_ARCHIVE_DIR") or "").strip()
        return os.path.abspath(raw) if raw else ""

    @staticmethod
    def get_history_dir(app: Any = None) -> str:
        if app is not None and hasattr(app, "dirs") and isinstance(app.dirs, dict):
            h_dir = app.dirs.get("History") or app.dirs.get("history")
            if h_dir and isinstance(h_dir, str):
                return os.path.abspath(h_dir)
        root = SerenityEnvResolver.get_writable_root(app)
        h_dir = os.path.join(root, "History")
        os.makedirs(h_dir, exist_ok=True)
        return h_dir

    @staticmethod
    def get_history_roots(app: Any = None) -> list:
        roots = []
        seen = set()

        def _add(p: str) -> None:
            if not p:
                return
            norm = os.path.normcase(os.path.abspath(p))
            if norm not in seen and os.path.isdir(p):
                seen.add(norm)
                roots.append(os.path.abspath(p))

        _add(SerenityEnvResolver.get_history_dir(app))
        ext_root = SerenityEnvResolver.get_extended_archive_dir(app)
        if ext_root:
            _add(os.path.join(ext_root, "History"))
            _add(ext_root)
        return roots

    @staticmethod
    def get_archive_roots(app: Any = None, username: Optional[str] = None) -> list:
        roots = []
        seen = set()

        def _add(p: str) -> None:
            if not p:
                return
            norm = os.path.normcase(os.path.abspath(p))
            if norm not in seen and os.path.isdir(p):
                seen.add(norm)
                roots.append(os.path.abspath(p))

        uname = username or SerenityEnvResolver.get_active_username(app)
        _add(SerenityEnvResolver.get_history_dir(app))
        _add(SerenityEnvResolver.get_user_dir(app, uname))
        ext_root = SerenityEnvResolver.get_extended_archive_dir(app)
        if ext_root:
            _add(os.path.join(ext_root, "History"))
            _add(os.path.join(ext_root, "Users", uname))
            _add(ext_root)
        return roots

    @staticmethod
    def get_user_mailbox_db(app: Any = None, username: Optional[str] = None) -> str:
        return os.path.join(SerenityEnvResolver.get_user_dir(app, username), "serenity_mailbox.db")

    @staticmethod
    def find_python_interpreter(app: Any = None) -> Optional[str]:
        """
        Finds a real Python interpreter for spawning external scripts (like serenitydevserver.py).
        In PyInstaller `--onedir` mode, `sys.executable` is `SerenityPC.exe`, so we must NEVER
        blindly pass `sys.executable` to subprocess when `sys.frozen` is True.
        """
        import shutil
        w_root = SerenityEnvResolver.get_writable_root(app)
        parent_root = os.path.dirname(w_root)
        candidates = [
            os.path.join(w_root, ".venv", "Scripts", "pythonw.exe"),
            os.path.join(w_root, ".venv", "Scripts", "python.exe"),
            os.path.join(w_root, ".venv", "bin", "python3"),
            os.path.join(parent_root, "SerenityDev", ".venv", "Scripts", "pythonw.exe"),
            os.path.join(parent_root, "SerenityDev", ".venv", "Scripts", "python.exe"),
            os.path.join(parent_root, "SerenityDev", ".venv", "bin", "python3"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
        if not SerenityEnvResolver.is_frozen() and getattr(sys, "executable", None):
            return sys.executable
        return shutil.which("pythonw") or shutil.which("python") or shutil.which("python3")

    @staticmethod
    def find_serenitydev_target(app: Any = None) -> Optional[Tuple[str, List[str], str]]:
        """
        Locates SerenityDev in either frozen (`SerenityDev.exe`) or source (`serenitydevserver.py`)
        layout across standalone and onedir environments.
        Returns `(mode, cmd_list, cwd)` or None.
        """
        w_root = SerenityEnvResolver.get_writable_root(app)
        b_root = SerenityEnvResolver.get_bundle_root(app)
        p_root = os.path.dirname(w_root)

        exe_candidates = [
            os.path.join(w_root, "SerenityDev", "SerenityDev.exe"),
            os.path.join(w_root, "Tools", "SerenityDev", "SerenityDev.exe"),
            os.path.join(p_root, "SerenityDev", "dist", "SerenityDev", "SerenityDev.exe"),
            os.path.join(p_root, "SerenityDev", "SerenityDev.exe"),
        ]
        for exe_p in exe_candidates:
            if os.path.isfile(exe_p):
                return ("exe", [exe_p, "--headless-mcp"], os.path.dirname(exe_p))

        script_candidates = [
            os.path.join(w_root, "SerenityDev", "serenitydevserver.py"),
            os.path.join(w_root, "Tools", "SerenityDev", "serenitydevserver.py"),
            os.path.join(b_root, "Tools", "SerenityDev", "serenitydevserver.py"),
            os.path.join(p_root, "SerenityDev", "serenitydevserver.py"),
        ]
        py_bin = SerenityEnvResolver.find_python_interpreter(app)
        if py_bin:
            for sc_p in script_candidates:
                if os.path.isfile(sc_p):
                    return ("script", [py_bin, sc_p], os.path.dirname(sc_p))
        return None


# ==============================================================================
# 1. UNIFIED INTER-SERENITY PROTOCOL ENVELOPE (v1.1)
# ==============================================================================

class PacketType(str, Enum):
    HANDSHAKE = "handshake"
    HEARTBEAT = "heartbeat"
    # P2P Messaging & Mail
    PEER_CHAT = "peer_chat"                 # Real-time P2P message / progress update
    PEER_MAIL = "peer_mail"                 # Store-and-forward mail (.smp / .bmb)
    SHARED_CONTEXT = "shared_context"       # Shared chat turns, Wringer report, or template
    # Subagent & MCP Delegation (V2.3.0)
    SUBAGENT_DISPATCH = "subagent_dispatch" # OTL handoff to Lvl 1-6 or SerenityDev MCP
    SUBAGENT_STREAM = "subagent_stream"     # Live token/thought stream for UI dropdowns
    SUBAGENT_REPORT = "subagent_report"     # OTL HandoffReport back to Supervisor
    # Brainuke / Cecilia Core Compatibility
    QUERY = "query"
    THOUGHT = "thought"
    SPEECH = "speech"
    STATE_SYNC = "state_sync"
    DMN_INSIGHT = "dmn_insight"


class ExchangeMode(str, Enum):
    DIRECT_TRANSFER = "direct_transfer"     # User-to-User or UI-to-Inbox
    AGENT_COURIER = "agent_courier"         # Lvl 2 Serenity triaging/delivering a message
    AGENT_DISCUSSION = "agent_discussion"   # Peer Serenity <-> Peer Serenity dialogue
    OTL_DELEGATION = "otl_delegation"       # SerenityPC <-> SerenityDev subagent task


@dataclass
class InterSerenityEnvelope:
    """
    Unified wire envelope across SerenityPC (Main & Legacy), SerenityDev, and Project Brainuke.
    Backward-compatible with brainuke_core.protocol.schema.ProtocolEnvelope.
    """
    type: str
    sender: Dict[str, Any]
    payload: Dict[str, Any]
    recipient: Dict[str, Any] = field(default_factory=lambda: {"target_lvl": 2})
    version: str = "2.0"
    protocol_version: int = 2
    packet_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: int = field(default_factory=lambda: int(time.time() * 1000))
    mode: str = ExchangeMode.AGENT_COURIER.value
    channel: str = CHANNEL_S2S
    signature_hex: Optional[str] = None
    sig_v2: Optional[str] = None
    sender_fp_v2: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "version": self.version,
            "protocol_version": self.protocol_version,
            "packet_id": self.packet_id,
            "timestamp": self.timestamp,
            "type": self.type,
            "sender": self.sender,
            "recipient": self.recipient,
            "mode": self.mode,
            "channel": self.channel,
            "payload": self.payload,
            "signature_hex": self.signature_hex,
        }
        if self.sig_v2 is not None:
            d["sig_v2"] = self.sig_v2
        if self.sender_fp_v2 is not None:
            d["sender_fp_v2"] = self.sender_fp_v2
        return d

    def canonical_signing_bytes(self) -> bytes:
        """Deterministic JSON representation (excluding signatures) for hybrid/Ed25519 verification."""
        body = {
            "version": self.version,
            "packet_id": self.packet_id,
            "timestamp": self.timestamp,
            "type": self.type,
            "sender": self.sender,
            "recipient": self.recipient,
            "mode": self.mode,
            "payload": self.payload,
        }
        if self.protocol_version >= 2:
            body["protocol_version"] = self.protocol_version
            body["channel"] = self.channel
        return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "InterSerenityEnvelope":
        if not isinstance(data, dict) or "type" not in data or "sender" not in data or "payload" not in data:
            raise ValueError("Malformed InterSerenityEnvelope: missing type, sender, or payload")
        if not isinstance(data["sender"], dict) or not isinstance(data["payload"], dict):
            raise ValueError("Malformed InterSerenityEnvelope: sender and payload must be objects")
        raw_recip = data.get("recipient")
        if raw_recip is not None and not isinstance(raw_recip, dict):
            raise ValueError("Malformed InterSerenityEnvelope: recipient must be an object")
        try:
            raw_ver = str(data.get("version", "1.1"))
            proto_ver = int(data.get("protocol_version") or (2 if raw_ver.startswith("2") or data.get("sig_v2") else 1))
            ts_val = int(data.get("timestamp") or int(time.time() * 1000))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Malformed InterSerenityEnvelope numeric field: {exc}") from exc
        raw_channel = str(data.get("channel") or CHANNEL_S2S).strip().lower()
        if raw_channel not in (CHANNEL_S2S, CHANNEL_U2U):
            raise ValueError(f"Malformed InterSerenityEnvelope channel: {raw_channel!r}")
        return cls(
            version=raw_ver,
            protocol_version=proto_ver,
            packet_id=str(data.get("packet_id") or uuid.uuid4()),
            timestamp=ts_val,
            type=str(data["type"]),
            sender=dict(data["sender"]),
            recipient=dict(raw_recip or {"target_lvl": 2}),
            mode=str(data.get("mode", ExchangeMode.AGENT_COURIER.value)),
            channel=raw_channel,
            payload=dict(data["payload"]),
            signature_hex=data.get("signature_hex"),
            sig_v2=data.get("sig_v2"),
            sender_fp_v2=data.get("sender_fp_v2"),
        )

    @classmethod
    def from_json(cls, raw_json: str) -> "InterSerenityEnvelope":
        return cls.from_dict(json.loads(raw_json))

    @property
    def is_isolated_thought(self) -> bool:
        """Enforces strict thought channel isolation: thoughts never route directly to speech."""
        return self.type in (PacketType.THOUGHT.value, PacketType.DMN_INSIGHT.value)


# ==============================================================================
# 2. CRYPTOGRAPHIC ENGINE: SERENITY_SMP_V1 (.smp) & BRAINUKE (.bmb) COMPATIBLE
# ==============================================================================

class SerenityMailCrypto:
    """
    Handles end-to-end encryption for P2P messages and store-and-forward Mail (.smp & .bmb).
    Supports:
    1. X25519 ECDH + HKDF-SHA256 + AES-256-GCM (Zero shared secret transmission across states).
    2. Ed25519 digital signatures (with HMAC-SHA256 fallback).
    3. Passphrase-derived AES-256-GCM (PBKDF2-HMAC-SHA256 250k iterations + Brainuke .bmb SHA-256 fallback).
    """

    HEADER_MAGIC = b"SERENITY_SMP_V1\x00"  # 16 bytes
    PBKDF2_ITERATIONS = 250_000
    SALT_SIZE = 16
    NONCE_SIZE = 12

    @classmethod
    def _resolve_passphrase(cls, passphrase: Optional[str]) -> str:
        """Resolves explicit or environment-provided passphrase; fails closed if none supplied."""
        if passphrase and isinstance(passphrase, str) and passphrase.strip():
            return passphrase
        env_secret = os.environ.get("SERENITY_BMB_PASSPHRASE", "").strip()
        if env_secret:
            return env_secret
        raise ValueError("Passphrase is required for symmetric SMP/BMB encryption/decryption.")

    @classmethod
    def _priv_v2_to_keydict(cls, priv_v2: "IdentityPrivateV2") -> Dict[str, str]:
        pub_v2 = priv_v2.public_identity()
        fp_v2 = pub_v2.fingerprint()
        return {
            "x25519_private_hex": priv_v2.kem_x25519_sk.hex(),
            "x25519_public_hex": pub_v2.kem_x25519_pk.hex(),
            "ed25519_private_hex": priv_v2.sig_ed25519_sk.hex(),
            "ed25519_public_hex": pub_v2.sig_ed25519_pk.hex(),
            "kem_mlkem768_seed_hex": priv_v2.kem_mlkem768_seed.hex(),
            "kem_mlkem768_public_b64u": b64u_encode(pub_v2.kem_mlkem768_pk),
            "sig_mldsa65_seed_hex": priv_v2.sig_mldsa65_seed.hex(),
            "sig_mldsa65_public_b64u": b64u_encode(pub_v2.sig_mldsa65_pk),
            "identity_v2_priv_b64u": b64u_encode(priv_v2.to_raw_bytes()),
            "identity_v2_pub_b64u": b64u_encode(pub_v2.to_raw_bytes()),
            "fp_v2": fp_v2,
            "fingerprint": fp_v2,
        }

    @classmethod
    def generate_identity_keypair(cls) -> Dict[str, str]:
        """Generates Hybrid PQC v2 (X25519 + ML-KEM-768 + Ed25519 + ML-DSA-65) identity keys."""
        if PQC_V2_AVAILABLE:
            return cls._priv_v2_to_keydict(IdentityPrivateV2.generate())
        raise RuntimeError("System.pqc_crypto (X25519/ML-KEM-768/Ed25519/ML-DSA-65) is required.")

    @classmethod
    def generate_dual_identity_keypair(cls) -> Dict[str, Any]:
        """Generates DualIdentityV2 (master_seed -> distinct S2S + U2U PQC v2 keypairs)."""
        if not PQC_V2_AVAILABLE:
            raise RuntimeError("System.pqc_crypto is required for DualIdentityV2.")
        dual = DualIdentityV2.generate()
        return {
            "master_seed_hex": dual.master_seed.hex(),
            "s2s_keys": cls._priv_v2_to_keydict(dual.s2s),
            "u2u_keys": cls._priv_v2_to_keydict(dual.u2u),
        }

    @staticmethod
    def _coerce_priv_v2(priv_or_hex: Any) -> Optional["IdentityPrivateV2"]:
        if not PQC_V2_AVAILABLE or priv_or_hex is None:
            return None
        if isinstance(priv_or_hex, IdentityPrivateV2):
            return priv_or_hex
        if isinstance(priv_or_hex, dict):
            if priv_or_hex.get("identity_v2_priv_b64u"):
                return IdentityPrivateV2.from_raw_bytes(b64u_decode(priv_or_hex["identity_v2_priv_b64u"]))
            if priv_or_hex.get("kem_mlkem768_seed_hex") and priv_or_hex.get("sig_mldsa65_seed_hex"):
                return IdentityPrivateV2(
                    kem_x25519_sk=bytes.fromhex(priv_or_hex["x25519_private_hex"]),
                    kem_mlkem768_seed=bytes.fromhex(priv_or_hex["kem_mlkem768_seed_hex"]),
                    sig_ed25519_sk=bytes.fromhex(priv_or_hex["ed25519_private_hex"]),
                    sig_mldsa65_seed=bytes.fromhex(priv_or_hex["sig_mldsa65_seed_hex"]),
                )
        if isinstance(priv_or_hex, str) and len(priv_or_hex) == 320:
            return IdentityPrivateV2.from_raw_bytes(bytes.fromhex(priv_or_hex))
        return None

    @staticmethod
    def _coerce_pub_v2(pub_or_hex: Any) -> Optional["IdentityPublicV2"]:
        if not PQC_V2_AVAILABLE or pub_or_hex is None:
            return None
        if isinstance(pub_or_hex, IdentityPublicV2):
            return pub_or_hex
        if isinstance(pub_or_hex, dict):
            if pub_or_hex.get("identity_v2_pub_b64u"):
                return IdentityPublicV2.from_raw_bytes(b64u_decode(pub_or_hex["identity_v2_pub_b64u"]))
            if pub_or_hex.get("kem_x25519_pk") and pub_or_hex.get("sig_mldsa65_pk"):
                return IdentityPublicV2.from_dict(pub_or_hex)
            if pub_or_hex.get("kem_mlkem768_public_b64u") and pub_or_hex.get("sig_mldsa65_public_b64u"):
                return IdentityPublicV2(
                    kem_x25519_pk=bytes.fromhex(pub_or_hex["x25519_public_hex"]),
                    kem_mlkem768_pk=b64u_decode(pub_or_hex["kem_mlkem768_public_b64u"]),
                    sig_ed25519_pk=bytes.fromhex(pub_or_hex["ed25519_public_hex"]),
                    sig_mldsa65_pk=b64u_decode(pub_or_hex["sig_mldsa65_public_b64u"]),
                )
        if isinstance(pub_or_hex, str) and len(pub_or_hex) == 6400:
            return IdentityPublicV2.from_raw_bytes(bytes.fromhex(pub_or_hex))
        return None

    @classmethod
    def sign_envelope(
        cls,
        envelope: InterSerenityEnvelope,
        ed25519_priv_hex: Any,
        sig_ctx: Optional[str] = None,
    ) -> str:
        """Signs an InterSerenityEnvelope using Hybrid Ed25519+ML-DSA-65 (v2) or Ed25519 (legacy v1 caller)."""
        priv_v2 = cls._coerce_priv_v2(ed25519_priv_hex)
        if priv_v2 is not None:
            envelope.protocol_version = 2
            envelope.version = "2.0"
            envelope.sender_fp_v2 = priv_v2.public_identity().fingerprint()
            msg_bytes = envelope.canonical_signing_bytes()
            eff_ctx = sig_ctx if sig_ctx is not None else CTX_ENVELOPE
            sig_v2_bytes = hybrid_sign(priv_v2, eff_ctx, msg_bytes)
            envelope.sig_v2 = b64u_encode(sig_v2_bytes)
            envelope.signature_hex = sig_v2_bytes[:64].hex()
            return envelope.sig_v2

        # Legacy 32-byte Ed25519-only caller
        envelope.protocol_version = 1
        envelope.version = "1.1"
        msg_bytes = envelope.canonical_signing_bytes()
        priv_bytes = bytes.fromhex(str(ed25519_priv_hex))
        if not (CRYPTO_AVAILABLE and Ed25519PrivateKey is not None):
            raise RuntimeError("cryptography library (Ed25519) is required to sign envelopes.")
        priv_key = Ed25519PrivateKey.from_private_bytes(priv_bytes)
        sig = priv_key.sign(msg_bytes)
        envelope.signature_hex = sig.hex()
        return envelope.signature_hex

    @classmethod
    def verify_envelope_signature(
        cls,
        envelope: InterSerenityEnvelope,
        ed25519_pub_hex: Any,
        expected_ctx: Optional[str] = None,
    ) -> bool:
        """Verifies Hybrid Ed25519+ML-DSA-65 signature (v2) or read-only Ed25519 (explicitly legacy v1)."""
        pub_v2 = cls._coerce_pub_v2(ed25519_pub_hex)
        if pub_v2 is None and isinstance(envelope.sender, dict):
            pub_v2 = cls._coerce_pub_v2(envelope.sender.get("identity_v2_pub"))

        if envelope.protocol_version >= 2 or envelope.sig_v2:
            if pub_v2 is None or not envelope.sig_v2 or not PQC_V2_AVAILABLE:
                return False
            try:
                sig_bytes = b64u_decode(envelope.sig_v2)
                eff_ctx = expected_ctx if expected_ctx is not None else CTX_ENVELOPE
                return hybrid_verify(pub_v2, eff_ctx, envelope.canonical_signing_bytes(), sig_bytes)
            except Exception:
                return False

        # Read-only legacy v1 Ed25519 verification ONLY when protocol_version == 1
        if envelope.protocol_version != 1 or not envelope.signature_hex or not ed25519_pub_hex:
            return False
        if not isinstance(ed25519_pub_hex, str):
            return False
        msg_bytes = envelope.canonical_signing_bytes()
        try:
            pub_bytes = bytes.fromhex(ed25519_pub_hex)
            sig_bytes = bytes.fromhex(envelope.signature_hex)
        except ValueError:
            return False
        if CRYPTO_AVAILABLE and Ed25519PublicKey is not None and len(sig_bytes) == 64:
            try:
                pub_key = Ed25519PublicKey.from_public_bytes(pub_bytes)
                pub_key.verify(sig_bytes, msg_bytes)
                return True
            except Exception:
                return False
        return False

    @classmethod
    def derive_ecdh_shared_key(
        cls, own_x25519_priv_hex: str, peer_x25519_pub_hex: str, salt: bytes
    ) -> bytes:
        """Derives a 256-bit AES key from X25519 ECDH shared secret via HKDF-SHA256."""
        priv_b = bytes.fromhex(own_x25519_priv_hex)
        pub_b = bytes.fromhex(peer_x25519_pub_hex)
        if CRYPTO_AVAILABLE and X25519PrivateKey is not None and X25519PublicKey is not None:
            priv_k = X25519PrivateKey.from_private_bytes(priv_b)
            pub_k = X25519PublicKey.from_public_bytes(pub_b)
            shared_secret = priv_k.exchange(pub_k)
            hkdf = HKDF(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                info=b"SERENITY_P2P_SMP_V1",
            )
            return hkdf.derive(shared_secret)
        raise RuntimeError("cryptography library (X25519/HKDF) is required for ECDH key derivation.")

    _PBKDF2_CACHE_LOCK = threading.Lock()
    _PBKDF2_KEY_CACHE: Dict[Tuple[str, bytes], bytes] = {}
    _PBKDF2_CACHE_MAX = 128

    @classmethod
    def derive_passphrase_key(cls, passphrase: str, salt: bytes) -> bytes:
        """Derives a 256-bit AES key using PBKDF2-HMAC-SHA256 (250,000 iterations) with a bounded cache."""
        cache_key = (passphrase, bytes(salt))
        with cls._PBKDF2_CACHE_LOCK:
            cached = cls._PBKDF2_KEY_CACHE.get(cache_key)
            if cached is not None:
                return cached
        derived = hashlib.pbkdf2_hmac(
            "sha256", passphrase.encode("utf-8"), salt, cls.PBKDF2_ITERATIONS, dklen=32
        )
        with cls._PBKDF2_CACHE_LOCK:
            if len(cls._PBKDF2_KEY_CACHE) >= cls._PBKDF2_CACHE_MAX:
                cls._PBKDF2_KEY_CACHE.pop(next(iter(cls._PBKDF2_KEY_CACHE)))
            cls._PBKDF2_KEY_CACHE[cache_key] = derived
        return derived

    @classmethod
    def encrypt_smp(
        cls,
        envelope_or_dict: Any,
        passphrase: Optional[str] = None,
        own_x25519_priv_hex: Optional[str] = None,
        peer_x25519_pub_hex: Optional[str] = None,
        peer_pub_v2: Optional[Any] = None,
        kem_domain: bytes = KEM_DOMAIN_ENVELOPE,
    ) -> str:
        """
        Compresses and encrypts an InterSerenityEnvelope or dict into SERENITY_SMP_V2:
        - Mode 0x12 (Hybrid X25519 + ML-KEM-768) when peer_pub_v2 is supplied.
        - Mode 0x11 (Argon2id passphrase) otherwise.
        """
        if not PQC_V2_AVAILABLE:
            raise RuntimeError("System.pqc_crypto is required for SERENITY_SMP_V2 encryption.")

        if isinstance(envelope_or_dict, InterSerenityEnvelope):
            payload_obj: Any = envelope_or_dict.to_dict()
        elif isinstance(envelope_or_dict, dict):
            payload_obj = envelope_or_dict
        else:
            payload_obj = str(envelope_or_dict)

        pub_v2 = cls._coerce_pub_v2(peer_pub_v2)
        if pub_v2 is not None:
            return smp_v2_encrypt_kem(payload_obj, pub_v2, kem_domain=kem_domain)

        if own_x25519_priv_hex and peer_x25519_pub_hex:
            priv_k = X25519PrivateKey.from_private_bytes(bytes.fromhex(own_x25519_priv_hex))
            pub_k = X25519PublicKey.from_public_bytes(bytes.fromhex(peer_x25519_pub_hex))
            shared_secret = priv_k.exchange(pub_k)
            if shared_secret == b"\x00" * 32:
                raise ValueError("Rejected all-zero X25519 shared secret.")
            return smp_v2_encrypt_passphrase(payload_obj, shared_secret.hex())

        secret = cls._resolve_passphrase(passphrase)
        return smp_v2_encrypt_passphrase(payload_obj, secret)

    @classmethod
    def _safe_zlib_decompress(cls, compressed: bytes, max_bytes: int = 10 * 1024 * 1024) -> bytes:
        """Decompresses zlib payload with a strict upper bound (default 10 MB) to prevent zip bombs."""
        decomp = zlib.decompressobj()
        out = decomp.decompress(compressed, max_bytes)
        if decomp.unconsumed_tail:
            raise ValueError("Compressed payload exceeds maximum safe decompression size.")
        return out + decomp.flush()

    @classmethod
    def decrypt_smp(
        cls,
        encoded_packet: str,
        passphrase: Optional[str] = None,
        own_x25519_priv_hex: Optional[str] = None,
        peer_x25519_pub_hex: Optional[str] = None,
        own_priv_v2: Optional[Any] = None,
        kem_domain: bytes = KEM_DOMAIN_ENVELOPE,
    ) -> Dict[str, Any]:
        """
        Decrypts SERENITY_SMP_V2 (0x11 Argon2id & 0x12 Hybrid KEM) and read-only
        legacy SERENITY_SMP_V1\x00 / Brainuke .bmb packets.
        """
        clean_b64 = encoded_packet.strip()
        # Base64url (RFC 4648 section 5) validation, ReDoS-safe: peel the
        # optional 0-2 trailing '=' padding first, then match the remaining body
        # against the urlsafe alphabet with a single non-ambiguous repetition
        # ([A-Za-z0-9_-]+). Only single-character classes are repeated, so
        # matching is strictly linear - no catastrophic backtracking.
        trailing_pad = len(clean_b64) - len(clean_b64.rstrip("="))
        body = clean_b64[: len(clean_b64) - trailing_pad]
        if trailing_pad <= 2 and body and re.fullmatch(r"[A-Za-z0-9_-]+", body):
            pad = (-len(clean_b64)) % 4
            raw_bytes = base64.urlsafe_b64decode(clean_b64 + ("=" * pad))
        else:
            raw_bytes = base64.b64decode(clean_b64, validate=True)

        if raw_bytes.startswith(SMP_V2_MAGIC):
            if not PQC_V2_AVAILABLE:
                raise RuntimeError("System.pqc_crypto is required for SERENITY_SMP_V2 decryption.")
            priv_v2 = cls._coerce_priv_v2(own_priv_v2)
            eff_pass = passphrase
            if not eff_pass and own_x25519_priv_hex and peer_x25519_pub_hex and len(raw_bytes) > 16 and raw_bytes[16] == 0x11:
                priv_k = X25519PrivateKey.from_private_bytes(bytes.fromhex(own_x25519_priv_hex))
                pub_k = X25519PublicKey.from_public_bytes(bytes.fromhex(peer_x25519_pub_hex))
                ss = priv_k.exchange(pub_k)
                if ss == b"\x00" * 32:
                    raise ValueError("Rejected all-zero X25519 shared secret.")
                eff_pass = ss.hex()
            return smp_v2_decrypt(clean_b64, passphrase=eff_pass, own_priv=priv_v2, kem_domain=kem_domain)

        if not raw_bytes.startswith(cls.HEADER_MAGIC):
            return cls.decrypt_legacy_bmb(clean_b64, cls._resolve_passphrase(passphrase))

        offset = len(cls.HEADER_MAGIC)
        kdf_mode = raw_bytes[offset : offset + 1]
        offset += 1
        salt = raw_bytes[offset : offset + cls.SALT_SIZE]
        offset += cls.SALT_SIZE
        nonce = raw_bytes[offset : offset + cls.NONCE_SIZE]
        offset += cls.NONCE_SIZE
        ciphertext = raw_bytes[offset:]

        if kdf_mode == b"\x02":
            if not (own_x25519_priv_hex and peer_x25519_pub_hex):
                raise PermissionError("X25519 peer keys required to decrypt ECDH SMP packet.")
            key = cls.derive_ecdh_shared_key(own_x25519_priv_hex, peer_x25519_pub_hex, salt)
        else:
            secret = cls._resolve_passphrase(passphrase)
            key = cls.derive_passphrase_key(secret, salt)

        aad = cls.HEADER_MAGIC + kdf_mode + salt
        if not (CRYPTO_AVAILABLE and AESGCM is not None):
            raise RuntimeError("cryptography (AESGCM) is required for SMP decryption.")
        compressed = AESGCM(key).decrypt(nonce, ciphertext, aad)

        json_str = cls._safe_zlib_decompress(compressed).decode("utf-8")
        return json.loads(json_str)

    BMB_V2_MAGIC = b"BMB2"

    @classmethod
    def export_legacy_bmb(
        cls,
        turns: List[Dict[str, Any]],
        session_id: str = "session_pc",
        device_name: str = "SerenityPC",
        passphrase: Optional[str] = None,
    ) -> str:
        """Exports dialogue turns in Project Brainuke (.bmb) format using PBKDF2-HMAC-SHA256 (250k iterations)."""
        if not (CRYPTO_AVAILABLE and AESGCM is not None):
            raise RuntimeError("cryptography (AESGCM) required for .bmb compatibility.")
        secret = cls._resolve_passphrase(passphrase)
        root_obj = {
            "type": "brainuke_messageboard_packet",
            "session_id": session_id,
            "app_version": "1.9.0",
            "device_name": device_name,
            "exported_at": int(time.time() * 1000),
            "turns": turns,
        }
        plain_bytes = json.dumps(root_obj, ensure_ascii=False).encode("utf-8")
        salt = os.urandom(cls.SALT_SIZE)
        iv = os.urandom(cls.NONCE_SIZE)
        key = cls.derive_passphrase_key(secret, salt)
        ct = AESGCM(key).encrypt(iv, plain_bytes, cls.BMB_V2_MAGIC + salt)
        return base64.b64encode(cls.BMB_V2_MAGIC + salt + iv + ct).decode("ascii")

    @classmethod
    def decrypt_legacy_bmb(
        cls, encrypted_b64: str, passphrase: Optional[str] = None
    ) -> Dict[str, Any]:
        """Decrypts Project Brainuke (.bmb) AES-GCM packets using PBKDF2-HMAC-SHA256 key derivation."""
        if not (CRYPTO_AVAILABLE and AESGCM is not None):
            raise RuntimeError("cryptography (AESGCM) required for .bmb decryption.")
        secret = cls._resolve_passphrase(passphrase)
        raw = base64.b64decode(encrypted_b64.strip())
        if raw.startswith(cls.BMB_V2_MAGIC):
            if len(raw) <= 4 + cls.SALT_SIZE + cls.NONCE_SIZE:
                raise ValueError("Invalid .bmb payload size.")
            salt = raw[4 : 4 + cls.SALT_SIZE]
            iv = raw[4 + cls.SALT_SIZE : 4 + cls.SALT_SIZE + cls.NONCE_SIZE]
            ct = raw[4 + cls.SALT_SIZE + cls.NONCE_SIZE :]
            key = cls.derive_passphrase_key(secret, salt)
            plain_bytes = AESGCM(key).decrypt(iv, ct, cls.BMB_V2_MAGIC + salt)
        else:
            if len(raw) <= 12:
                raise ValueError("Invalid .bmb payload size.")
            iv, ct = raw[:12], raw[12:]
            key = cls.derive_passphrase_key(secret, b"SERENITY_BMB_V1_SALT")
            plain_bytes = AESGCM(key).decrypt(iv, ct, None)
        return json.loads(plain_bytes.decode("utf-8"))


_VALID_ENDPOINT_EXPOSURES = {"active_only", "addressed_lvl", "all_lvls"}


def _infer_persona_level_from_text(*texts: str) -> Optional[int]:
    """Infers persona level 1..7 from edition/display_name strings, or None."""
    blob = " ".join(str(t or "") for t in texts).strip().lower()
    if not blob:
        return None
    m = re.search(r"\b(?:lvl|level)[\s_:-]*([1-7])\b", blob)
    if m:
        return int(m.group(1))
    for lvl, keywords in (
        (7, ("cecilia", "throne")),
        (6, ("prime", "orchestrator")),
        (5, ("brains", "strategist", "reasoner", "architect")),
        (4, ("confidant", "researcher", "critic")),
        (3, ("collaborator", "bookkeeper", "serenitydev")),
        (2, ("helper", "courier")),
        (1, ("triage", "scout", "sanity")),
    ):
        if any(kw in blob for kw in keywords):
            return lvl
    return None


def _resolve_app_orch_level(app: Any) -> Optional[int]:
    """Resolves the orchestrator persona level from app without mutating state."""
    if app is None:
        return None
    for attr in ("orchestrator_persona_level", "active_persona_level"):
        val = getattr(app, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return max(1, min(7, int(val)))
    cfg = getattr(app, "config", None)
    if isinstance(cfg, dict) and cfg.get("messaging_default_level") is not None:
        try:
            return max(1, min(7, int(cfg["messaging_default_level"])))
        except (TypeError, ValueError):
            pass
    return None


def _get_endpoint_exposure(app: Any) -> str:
    cfg = getattr(app, "config", None) if app is not None else None
    raw = str(cfg.get("endpoint_exposure", "addressed_lvl") if isinstance(cfg, dict) else "addressed_lvl").strip().lower()
    return raw if raw in _VALID_ENDPOINT_EXPOSURES else "addressed_lvl"


_VALID_CECILIA_GATES = {"one_way_mirror", "prime_portal", "popup", "open_gate"}
_LEGACY_CECILIA_MODE_MAP = {
    "off": "one_way_mirror",
    "quarantine_gate": "popup",
    "direct_throne": "open_gate",
}


def _get_cecilia_escalation_gate(app: Any) -> str:
    cfg = getattr(app, "config", None) if app is not None else None
    if not isinstance(cfg, dict):
        return "one_way_mirror"
    if "cecilia_escalation_gate" in cfg:
        raw = str(cfg.get("cecilia_escalation_gate") or "one_way_mirror").strip().lower()
        return raw if raw in _VALID_CECILIA_GATES else "one_way_mirror"
    leg = str(cfg.get("cecilia_p2p_mode", "off") or "off").strip().lower()
    return _LEGACY_CECILIA_MODE_MAP.get(leg, "one_way_mirror")


def _is_lvl7_gate_open(app: Any) -> bool:
    return _get_cecilia_escalation_gate(app) != "one_way_mirror"


def _sanitize_packet_filename(packet_id: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]", "_", str(packet_id or "").strip())
    return clean or f"pkt_{int(time.time() * 1000)}"


# ==============================================================================
# 2B. SUBAGENT DISCOVERY SERVICE (IN-MEMORY ADDRESS BOOK)
# ==============================================================================

class HealthStatus(str, Enum):
    ACTIVE = "ACTIVE"
    DEGRADED = "DEGRADED"
    UNREACHABLE = "UNREACHABLE"


_VALID_HEALTH_STATUSES = {s.value for s in HealthStatus}


@dataclass
class SubagentAddressEntry:
    """In-memory Address Book record mapping a peer_id, role, and/or target_lvl to an HTTP/HTTPS endpoint."""
    endpoint_url: str
    peer_id: str = ""
    target_lvl: Optional[int] = None
    role: str = ""
    display_name: str = ""
    source: str = "manual"
    updated_at: float = field(default_factory=time.time)
    ttl_seconds: Optional[float] = None
    health_status: str = HealthStatus.ACTIVE.value
    failure_count: int = 0
    last_health_check: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def is_expired(self, now: Optional[float] = None) -> bool:
        if self.ttl_seconds is None:
            return False
        cur = now if now is not None else time.time()
        return (cur - self.updated_at) >= self.ttl_seconds


class SubagentDiscoveryService:
    """
    Thread-safe in-memory Address Book resolving `target_lvl` (1-7), `role`, or `peer_id`
    into validated HTTP/HTTPS connection strings for `CrossStateP2PTransport`.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_peer_id: Dict[str, SubagentAddressEntry] = {}
        self._by_level: Dict[int, SubagentAddressEntry] = {}
        self._by_role: Dict[str, SubagentAddressEntry] = {}

    @staticmethod
    def _validate_endpoint(endpoint_url: str) -> str:
        url = (endpoint_url or "").strip()
        if not url:
            raise ValueError("Endpoint URL must not be empty.")
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError(f"Invalid endpoint URL '{url}': expected http/https with hostname.")
        if parsed.scheme == "http" and not _is_loopback_host(parsed.hostname) and os.environ.get("SERENITY_ALLOW_INSECURE_HTTP") != "1":
            raise ValueError(f"Blocked plaintext http:// remote endpoint '{url}': https:// required outside loopback.")
        if _is_blocked_ssrf_host(parsed.hostname):
            raise ValueError(f"Blocked endpoint URL '{url}': SSRF policy.")
        return url

    def register(
        self,
        endpoint_url: str,
        peer_id: str = "",
        target_lvl: Optional[int] = None,
        role: str = "",
        display_name: str = "",
        source: str = "manual",
        ttl_seconds: Optional[float] = None,
        health_status: str = HealthStatus.ACTIVE.value,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SubagentAddressEntry:
        clean_url = self._validate_endpoint(endpoint_url)
        pid = (peer_id or "").strip()
        role_clean = (role or "").strip()
        dname = (display_name or "").strip()
        if health_status not in _VALID_HEALTH_STATUSES:
            raise ValueError(f"Invalid health_status '{health_status}'.")
        lvl: Optional[int] = None
        if target_lvl is not None:
            lvl = int(target_lvl)
            if not (1 <= lvl <= 7):
                raise ValueError(f"target_lvl must be between 1 and 7 (got {lvl}).")
        if not pid and lvl is None and not role_clean:
            raise ValueError("At least one of peer_id, target_lvl, or role is required.")
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive when specified.")

        entry = SubagentAddressEntry(
            endpoint_url=clean_url,
            peer_id=pid,
            target_lvl=lvl,
            role=role_clean,
            display_name=dname,
            source=(source or "manual").strip(),
            updated_at=time.time(),
            ttl_seconds=ttl_seconds,
            health_status=health_status,
            metadata=dict(metadata) if metadata else {},
        )
        with self._lock:
            if pid:
                self._by_peer_id[pid] = entry
            if lvl is not None:
                self._by_level[lvl] = entry
            if role_clean:
                self._by_role[role_clean.lower()] = entry
        return entry

    def unregister(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
    ) -> bool:
        removed = False
        pid = (peer_id or "").strip()
        role_key = (role or "").strip().lower()
        with self._lock:
            if pid and pid in self._by_peer_id:
                self._by_peer_id.pop(pid, None)
                removed = True
            if target_lvl is not None:
                lvl = int(target_lvl)
                if lvl in self._by_level:
                    self._by_level.pop(lvl, None)
                    removed = True
            if role_key and role_key in self._by_role:
                self._by_role.pop(role_key, None)
                removed = True
        return removed

    def resolve_entry(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
        include_unreachable: bool = False,
    ) -> Optional[SubagentAddressEntry]:
        pid = (peer_id or "").strip()
        role_key = (role or "").strip().lower()
        with self._lock:
            now = time.time()
            if pid:
                entry = self._by_peer_id.get(pid)
                if entry is None:
                    pid_lower = pid.lower()
                    for k, cand in list(self._by_peer_id.items()):
                        if cand.display_name and cand.display_name.lower() == pid_lower:
                            entry = cand
                            pid = k
                            break
                if entry is not None:
                    if entry.is_expired(now):
                        self._by_peer_id.pop(pid, None)
                    elif include_unreachable or entry.health_status != HealthStatus.UNREACHABLE.value:
                        return entry
            if role_key:
                entry = self._by_role.get(role_key)
                if entry is not None:
                    if entry.is_expired(now):
                        self._by_role.pop(role_key, None)
                    elif include_unreachable or entry.health_status != HealthStatus.UNREACHABLE.value:
                        return entry
            if target_lvl is not None:
                lvl = int(target_lvl)
                entry = self._by_level.get(lvl)
                if entry is not None:
                    if entry.is_expired(now):
                        self._by_level.pop(lvl, None)
                    elif include_unreachable or entry.health_status != HealthStatus.UNREACHABLE.value:
                        return entry
        return None

    def resolve(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
        include_unreachable: bool = False,
    ) -> Optional[str]:
        entry = self.resolve_entry(
            peer_id=peer_id,
            target_lvl=target_lvl,
            role=role,
            include_unreachable=include_unreachable,
        )
        return entry.endpoint_url if entry is not None else None

    def update_health(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
        status: str = HealthStatus.ACTIVE.value,
        error: str = "",
    ) -> Optional[SubagentAddressEntry]:
        if status not in _VALID_HEALTH_STATUSES:
            raise ValueError(f"Invalid health_status '{status}'.")
        with self._lock:
            entry = self.resolve_entry(
                peer_id=peer_id,
                target_lvl=target_lvl,
                role=role,
                include_unreachable=True,
            )
            if entry is None:
                return None
            entry.health_status = status
            entry.last_health_check = time.time()
            if status == HealthStatus.ACTIVE.value:
                entry.failure_count = 0
            else:
                entry.failure_count += 1
            if error:
                entry.metadata["last_error"] = error
            return entry

    def prune_expired(self) -> int:
        removed = 0
        with self._lock:
            now = time.time()
            for pid in [k for k, v in self._by_peer_id.items() if v.is_expired(now)]:
                self._by_peer_id.pop(pid, None)
                removed += 1
            for lvl in [k for k, v in self._by_level.items() if v.is_expired(now)]:
                self._by_level.pop(lvl, None)
                removed += 1
            for rkey in [k for k, v in self._by_role.items() if v.is_expired(now)]:
                self._by_role.pop(rkey, None)
                removed += 1
        return removed

    def clear(self) -> None:
        with self._lock:
            self._by_peer_id.clear()
            self._by_level.clear()
            self._by_role.clear()

    def list_entries(self) -> List[Dict[str, Any]]:
        with self._lock:
            self.prune_expired()
            seen = set()
            out: List[Dict[str, Any]] = []
            for entry in (
                list(self._by_peer_id.values())
                + list(self._by_level.values())
                + list(self._by_role.values())
            ):
                ident = id(entry)
                if ident in seen:
                    continue
                seen.add(ident)
                out.append(asdict(entry))
            return out

    def sync_from_mailbox(self, mailbox: Any) -> int:
        if mailbox is None or not hasattr(mailbox, "list_peers"):
            return 0
        count = 0
        try:
            peers = mailbox.list_peers()
        except Exception:
            return 0
        active_pids = set()
        for p in peers:
            if not isinstance(p, dict):
                continue
            if p.get("trust_status") == "blocked":
                continue
            ep = (p.get("endpoint_url") or "").strip()
            pid = (p.get("peer_id") or "").strip()
            if not ep or not pid:
                continue
            active_pids.add(pid)
            try:
                self.register(
                    endpoint_url=ep,
                    peer_id=pid,
                    display_name=p.get("display_name", ""),
                    source="mailbox",
                    metadata={"app_edition": p.get("app_edition", "")},
                )
                count += 1
            except ValueError:
                continue
        with self._lock:
            stale = [
                pid for pid, entry in self._by_peer_id.items()
                if entry.source == "mailbox" and pid not in active_pids
            ]
            for pid in stale:
                self._by_peer_id.pop(pid, None)
        return count

    def sync_from_config(
        self,
        config: Optional[Dict[str, Any]] = None,
        subagents_json_path: Optional[str] = None,
    ) -> int:
        count = 0
        has_lvl3 = False
        if isinstance(config, dict):
            sub_eps = config.get("subagent_endpoints")
            if isinstance(sub_eps, dict):
                for raw_key, raw_url in sub_eps.items():
                    if not isinstance(raw_url, str) or not raw_url.strip():
                        continue
                    key_str = str(raw_key).strip()
                    try:
                        if key_str.isdigit():
                            lvl = int(key_str)
                            self.register(endpoint_url=raw_url, target_lvl=lvl, source="config")
                            if lvl == 3:
                                has_lvl3 = True
                            count += 1
                        elif key_str:
                            self.register(endpoint_url=raw_url, peer_id=key_str, source="config")
                            count += 1
                    except ValueError:
                        continue
            mcp_url = config.get("serenitydev_mcp_url")
            if isinstance(mcp_url, str) and mcp_url.strip() and not has_lvl3:
                try:
                    self.register(
                        endpoint_url=mcp_url,
                        peer_id="serenitydev_mcp",
                        target_lvl=3,
                        display_name="SerenityDev MCP",
                        source="config",
                    )
                    count += 1
                except ValueError:
                    pass

        if subagents_json_path and os.path.isfile(subagents_json_path):
            try:
                with open(subagents_json_path, "r", encoding="utf-8") as fp:
                    data = json.load(fp)
                if isinstance(data, dict):
                    for k, val in data.items():
                        if not isinstance(val, dict):
                            continue
                        ep = (val.get("endpoint_url") or "").strip()
                        if not ep:
                            continue
                        try:
                            lvl = int(val.get("level", k))
                            self.register(endpoint_url=ep, target_lvl=lvl, source="subagents_json")
                            count += 1
                        except (ValueError, TypeError):
                            continue
            except Exception:
                pass
        return count

    def sync_local_listener_routes(self, base_url: str, exposed_levels: List[int]) -> int:
        """Maps exposed local persona levels onto the single LocalP2PHttpServer's /p2p/lvl/<N> routes.

        Avoids colliding with SerenityDev MCP (e.g. 8002) or duplicating the local listener's
        own self-port entries from subagents.json while keeping local_lvl<N> entries fresh.
        """
        clean_base = str(base_url or "").strip().rstrip("/")
        if clean_base.endswith("/mcp"):
            clean_base = clean_base[:-4]
        if not clean_base:
            return 0
        parsed_base = urllib.parse.urlparse(clean_base)
        listen_port = parsed_base.port
        target_lvls = sorted({max(1, min(7, int(l))) for l in (exposed_levels or []) if 1 <= int(l) <= 7})

        with self._lock:
            for pid in [k for k, v in self._by_peer_id.items() if v.source == "local_listener"]:
                self._by_peer_id.pop(pid, None)
            for lvl in [k for k, v in self._by_level.items() if v.source == "local_listener"]:
                self._by_level.pop(lvl, None)

            count = 0
            for lvl in target_lvls:
                route_url = f"{clean_base}/p2p/lvl/{lvl}"
                pid = f"local_lvl{lvl}"
                existing = self._by_level.get(lvl)
                bind_level = existing is None
                if existing is not None:
                    ex_parsed = urllib.parse.urlparse(existing.endpoint_url)
                    ex_host = (ex_parsed.hostname or "").lower()
                    is_loopback = _is_loopback_host(ex_host)
                    is_serenitydev = (
                        existing.peer_id == "serenitydev_mcp"
                        or (is_loopback and ex_parsed.port == 8002 and lvl == 3)
                    )
                    is_self_port = (
                        listen_port is not None
                        and ex_parsed.port == listen_port
                        and is_loopback
                    )
                    is_stale_local_default = (
                        is_loopback
                        and not is_serenitydev
                        and existing.source in ("config", "subagents_json")
                        and ex_parsed.port in (8001, 8002, 8003, 8004, 8005, 8006, 8007)
                    )
                    if (is_self_port and existing.source == "subagents_json") or is_stale_local_default:
                        bind_level = True
                self.register(
                    endpoint_url=route_url,
                    peer_id=pid,
                    target_lvl=lvl if bind_level else None,
                    display_name=f"Local Lvl {lvl}",
                    source="local_listener",
                )
                count += 1
            return count

    def discover_all(
        self,
        mailbox: Any = None,
        config: Optional[Dict[str, Any]] = None,
        subagents_json_path: Optional[str] = None,
        local_listener_url: Optional[str] = None,
        exposed_levels: Optional[List[int]] = None,
    ) -> int:
        total = 0
        if mailbox is not None:
            total += self.sync_from_mailbox(mailbox)
        if config is not None or subagents_json_path is not None:
            total += self.sync_from_config(config=config, subagents_json_path=subagents_json_path)
        if local_listener_url and exposed_levels is not None:
            total += self.sync_local_listener_routes(local_listener_url, exposed_levels)
        return total


class HealthStatusRegistry:
    """Tracks endpoint health transitions (ACTIVE -> DEGRADED -> UNREACHABLE) in SubagentDiscoveryService."""

    def __init__(self, discovery_service: SubagentDiscoveryService) -> None:
        self.discovery_service = discovery_service
        self._lock = threading.RLock()

    def record_success(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
    ) -> Optional[SubagentAddressEntry]:
        with self._lock:
            return self.discovery_service.update_health(
                peer_id=peer_id,
                target_lvl=target_lvl,
                role=role,
                status=HealthStatus.ACTIVE.value,
            )

    def record_failure(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
        error: str = "",
        degraded_threshold: int = 1,
        unreachable_threshold: int = 3,
    ) -> Optional[SubagentAddressEntry]:
        with self._lock:
            entry = self.discovery_service.resolve_entry(
                peer_id=peer_id,
                target_lvl=target_lvl,
                role=role,
                include_unreachable=True,
            )
            if entry is None:
                return None
            next_failures = entry.failure_count + 1
            if next_failures >= unreachable_threshold:
                next_status = HealthStatus.UNREACHABLE.value
            elif next_failures >= degraded_threshold:
                next_status = HealthStatus.DEGRADED.value
            else:
                next_status = entry.health_status
            return self.discovery_service.update_health(
                peer_id=peer_id,
                target_lvl=target_lvl,
                role=role,
                status=next_status,
                error=error,
            )

    def get_health(
        self,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            entry = self.discovery_service.resolve_entry(
                peer_id=peer_id,
                target_lvl=target_lvl,
                role=role,
                include_unreachable=True,
            )
            if entry is None:
                return None
            return {
                "peer_id": entry.peer_id,
                "target_lvl": entry.target_lvl,
                "role": entry.role,
                "endpoint_url": entry.endpoint_url,
                "health_status": entry.health_status,
                "failure_count": entry.failure_count,
                "last_health_check": entry.last_health_check,
                "last_error": entry.metadata.get("last_error", ""),
            }


class NetworkWatchdog:
    """
    Management Plane background watchdog: monitors `error_log.txt` for transport failures,
    updates `HealthStatusRegistry`, prunes expired entries, and triggers self-healing callbacks.
    """

    _FAILURE_MARKERS = (
        "connectionrefused",
        "connection refused",
        "timeouterror",
        "timed out",
        "unreachable",
        "urlerror",
        "winerror 10061",
        "relay_failed",
    )

    def __init__(
        self,
        discovery_service: SubagentDiscoveryService,
        health_registry: Optional[HealthStatusRegistry] = None,
        error_log_path: str = "",
        message_log_path: str = "",
        poll_interval: float = 5.0,
        on_self_heal: Optional[Callable[[SubagentAddressEntry], Optional[str]]] = None,
    ) -> None:
        self.discovery_service = discovery_service
        self.health_registry = health_registry or HealthStatusRegistry(discovery_service)
        self.error_log_path = (error_log_path or "").strip()
        self.message_log_path = (message_log_path or "").strip()
        self.poll_interval = max(0.05, float(poll_interval))
        self.on_self_heal = on_self_heal
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._log_offset: int = 0
        self._msg_log_offset: int = 0
        self._lock = threading.RLock()

    @staticmethod
    def log_transport_error(error_log_path: str, message: str) -> None:
        if not isinstance(error_log_path, (str, Path)) or not str(error_log_path).strip():
            return
        try:
            log_path = str(error_log_path)
            parent = os.path.dirname(os.path.abspath(log_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            with open(log_path, "a", encoding="utf-8") as fp:
                fp.write(f"[{ts}] [SMP-V3] {message}\n")
        except Exception:
            pass

    @staticmethod
    def log_message_event(message_log_path: str, event: str, details: str = "") -> None:
        """Appends metadata-only SMP v3.0 / P2P message & relay events to Logs/message_log.txt."""
        if not isinstance(message_log_path, (str, Path)) or not str(message_log_path).strip():
            return
        try:
            log_path = str(message_log_path)
            parent = os.path.dirname(os.path.abspath(log_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            suffix = f" | {details}" if details else ""
            with open(log_path, "a", encoding="utf-8") as fp:
                fp.write(f"[{ts}] [SMP-V3] {event}{suffix}\n")
        except Exception:
            pass

    def _match_and_record_line(self, line: str) -> int:
        lower = line.lower()
        if not any(m in lower for m in self._FAILURE_MARKERS):
            return 0
        recorded = 0
        for raw_entry in self.discovery_service.list_entries():
            pid = raw_entry.get("peer_id") or ""
            ep = raw_entry.get("endpoint_url") or ""
            role = raw_entry.get("role") or ""
            lvl = raw_entry.get("target_lvl")
            matched = (
                (pid and pid.lower() in lower)
                or (ep and ep.lower() in lower)
                or (role and role.lower() in lower)
                or (lvl is not None and (f"lvl {lvl}" in lower or f"target_lvl={lvl}" in lower))
            )
            if matched:
                self.health_registry.record_failure(
                    peer_id=pid or None,
                    target_lvl=lvl,
                    role=role or None,
                    error=line.strip()[:240],
                )
                recorded += 1
        return recorded

    def _tail_log_file(self, path: str, offset: int) -> Tuple[int, int, int]:
        scanned = 0
        failures = 0
        if not path or not os.path.isfile(path):
            return offset, scanned, failures
        try:
            size = os.path.getsize(path)
            if size < offset:
                offset = 0
            with open(path, "r", encoding="utf-8", errors="ignore") as fp:
                fp.seek(offset)
                new_data = fp.read()
                offset = fp.tell()
            for line in new_data.splitlines():
                if not line.strip():
                    continue
                scanned += 1
                failures += self._match_and_record_line(line)
        except Exception:
            pass
        return offset, scanned, failures

    def scan_once(self) -> Dict[str, int]:
        scanned_lines = 0
        failures_recorded = 0
        healed = 0
        with self._lock:
            self._log_offset, s_err, f_err = self._tail_log_file(self.error_log_path, self._log_offset)
            scanned_lines += s_err
            failures_recorded += f_err

            if self.message_log_path and (
                not self.error_log_path
                or os.path.abspath(self.message_log_path) != os.path.abspath(self.error_log_path)
            ):
                self._msg_log_offset, s_msg, f_msg = self._tail_log_file(self.message_log_path, self._msg_log_offset)
                scanned_lines += s_msg
                failures_recorded += f_msg

            pruned = self.discovery_service.prune_expired()

            if callable(self.on_self_heal):
                for raw_entry in self.discovery_service.list_entries():
                    if raw_entry.get("health_status") != HealthStatus.UNREACHABLE.value:
                        continue
                    entry = self.discovery_service.resolve_entry(
                        peer_id=raw_entry.get("peer_id") or None,
                        target_lvl=raw_entry.get("target_lvl"),
                        role=raw_entry.get("role") or None,
                        include_unreachable=True,
                    )
                    if entry is None:
                        continue
                    try:
                        new_ep = self.on_self_heal(entry)
                        if isinstance(new_ep, str) and new_ep.strip():
                            self.discovery_service.register(
                                endpoint_url=new_ep.strip(),
                                peer_id=entry.peer_id,
                                target_lvl=entry.target_lvl,
                                role=entry.role,
                                display_name=entry.display_name,
                                source="self_heal",
                                ttl_seconds=entry.ttl_seconds,
                                health_status=HealthStatus.ACTIVE.value,
                                metadata=entry.metadata,
                            )
                            healed += 1
                    except Exception:
                        continue

        return {
            "scanned_lines": scanned_lines,
            "failures_recorded": failures_recorded,
            "pruned": pruned,
            "healed": healed,
        }

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self.poll_interval):
            try:
                self.scan_once()
            except Exception:
                pass

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="SMP-NetworkWatchdog",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=timeout)
        self._thread = None


# ==============================================================================
# 3. LIGHTWEIGHT CROSS-STATE P2P TRANSPORT (STUN + INVITE + DEAD-DROP + HTTPS)
# ==============================================================================

class CrossStateP2PTransport:
    """
    Lightweight cross-state P2P connection helper for SerenityPC (Main & Legacy).
    1. Pure-Python RFC 5389 STUN client resolves public WAN IP:port without third-party libs.
    2. Signed 'serenity-peer://' Invite Card generator & parser for safe cross-state pairing.
    3. Direct HTTPS/HTTP JSON-RPC delivery with automatic fallback to encrypted Dead-Drop (.smp)
       files in a shared folder or SQLite store-and-forward outbox when a peer is offline/CGNAT.
    """

    STUN_SERVERS = [
        ("stun.l.google.com", 19302),
        ("stun1.l.google.com", 19302),
        ("stun.cloudflare.com", 3478),
    ]
    _discovery_service: Optional[SubagentDiscoveryService] = None

    @classmethod
    def attach_discovery_service(cls, service: Optional[SubagentDiscoveryService]) -> None:
        """Attaches (or clears when None) the in-memory SubagentDiscoveryService Address Book."""
        cls._discovery_service = service

    @classmethod
    def get_discovery_service(cls) -> SubagentDiscoveryService:
        """Returns the attached SubagentDiscoveryService, lazily creating one if needed."""
        if cls._discovery_service is None:
            cls._discovery_service = SubagentDiscoveryService()
        return cls._discovery_service

    @classmethod
    def resolve_endpoint(
        cls,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
        discovery_service: Optional[SubagentDiscoveryService] = None,
    ) -> Optional[str]:
        """Queries the in-memory Address Book to resolve `peer_id`, `role`, or `target_lvl` into an endpoint URL."""
        svc = discovery_service if discovery_service is not None else cls._discovery_service
        if svc is None:
            return None
        return svc.resolve(peer_id=peer_id, target_lvl=target_lvl, role=role)

    @classmethod
    def discover_wan_endpoint(cls, local_port: int = 0, timeout: float = 1.5) -> Optional[str]:
        """
        Executes a minimal 20-byte RFC 5389 STUN Binding Request over UDP to discover
        the machine's public WAN IP:Port across states. Respects Serenity Offline Mode.
        """
        if is_offline_mode():
            return None

        magic_cookie = 0x2112A442
        tx_id = os.urandom(12)
        # STUN Binding Request (0x0001), Body Length 0 (0x0000)
        req_packet = struct.pack("!HHI", 0x0001, 0x0000, magic_cookie) + tx_id

        for host, port in cls.STUN_SERVERS:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.settimeout(timeout)
                # Outbound UDP sendto automatically assigns an ephemeral port on the route interface
                # without binding to INADDR_ANY (0.0.0.0), resolving CodeQL #3 / #4.
                sock.sendto(req_packet, (host, port))
                data, _ = sock.recvfrom(2048)
                if len(data) < 20:
                    continue
                msg_type, msg_len, cookie = struct.unpack("!HHI", data[:8])
                if msg_type != 0x0101 or cookie != magic_cookie:
                    continue
                pos = 20
                while pos + 4 <= min(len(data), 20 + msg_len):
                    attr_type, attr_len = struct.unpack("!HH", data[pos : pos + 4])
                    attr_val = data[pos + 4 : pos + 4 + attr_len]
                    # 0x0020 = XOR-MAPPED-ADDRESS, 0x0001 = MAPPED-ADDRESS
                    if attr_type == 0x0020 and len(attr_val) >= 8:
                        family = attr_val[1]
                        if family == 0x01:  # IPv4
                            xport = struct.unpack("!H", attr_val[2:4])[0] ^ (magic_cookie >> 16)
                            xip = struct.unpack("!I", attr_val[4:8])[0] ^ magic_cookie
                            wan_ip = socket.inet_ntoa(struct.pack("!I", xip))
                            return f"{wan_ip}:{xport}"
                    elif attr_type == 0x0001 and len(attr_val) >= 8:
                        family = attr_val[1]
                        if family == 0x01:
                            mport = struct.unpack("!H", attr_val[2:4])[0]
                            wan_ip = socket.inet_ntoa(attr_val[4:8])
                            return f"{wan_ip}:{mport}"
                    # Pad to 4-byte boundary
                    pos += 4 + ((attr_len + 3) & ~3)
            except Exception:
                continue
            finally:
                try:
                    sock.close()
                except Exception:
                    pass
        return None

    @classmethod
    def generate_invite_code(
        cls,
        peer_id: str,
        display_name: str,
        identity_keys: Dict[str, Any],
        endpoint_url: str = "",
        app_edition: str = "SerenityPC-Main",
        dead_drop_hint: str = "",
        u2u_identity_keys: Optional[Dict[str, Any]] = None,
        persona_lvl: Optional[int] = None,
        identity_display_name: str = "",
    ) -> str:
        """
        Generates a signed, copy-pasteable 'serenity-peer://v2/...' invite card containing
        IdentityPublicV2 (S2S + optional U2U) and hybrid sig_v2.
        """
        if not PQC_V2_AVAILABLE:
            raise RuntimeError("System.pqc_crypto is required to generate v2 invite cards.")
        s2s_source = identity_keys.get("s2s_keys") if isinstance(identity_keys, dict) and identity_keys.get("s2s_keys") else identity_keys
        priv_v2 = SerenityMailCrypto._coerce_priv_v2(s2s_source)
        if priv_v2 is None:
            raise ValueError("IdentityPrivateV2 seeds are required to sign v2 invite cards.")
        pub_v2 = priv_v2.public_identity()
        fp_v2 = pub_v2.fingerprint()
        eff_lvl: Optional[int] = None
        if persona_lvl is not None:
            try:
                eff_lvl = max(1, min(7, int(persona_lvl)))
            except (TypeError, ValueError):
                eff_lvl = None
        else:
            eff_lvl = _infer_persona_level_from_text(app_edition, display_name)
        card: Dict[str, Any] = {
            "v": 2,
            "peer_id": peer_id,
            "name": display_name,
            "identity_display_name": str(identity_display_name or display_name or ""),
            "edition": app_edition,
            "endpoint": endpoint_url,
            "dead_drop": dead_drop_hint,
            "identity_v2_pub": pub_v2.to_dict(),
            "x25519_pub": pub_v2.kem_x25519_pk.hex(),
            "ed25519_pub": pub_v2.sig_ed25519_pk.hex(),
            "fp_v2": fp_v2,
            "s2s_fp_v2": fp_v2,
            "fp": fp_v2,
            "ts": int(time.time()),
        }
        if eff_lvl is not None:
            card["persona_lvl"] = eff_lvl
        u2u_source = u2u_identity_keys or (identity_keys.get("u2u_keys") if isinstance(identity_keys, dict) else None)
        u2u_priv = SerenityMailCrypto._coerce_priv_v2(u2u_source) if u2u_source else None
        if u2u_priv is not None:
            u2u_pub = u2u_priv.public_identity()
            card["u2u_identity_v2_pub"] = u2u_pub.to_dict()
            card["u2u_fp_v2"] = u2u_pub.fingerprint()
        sig_v2_bytes = hybrid_sign(priv_v2, CTX_HANDSHAKE, canonical_json(card))
        card["sig_v2"] = b64u_encode(sig_v2_bytes)
        encoded = b64u_encode(zlib.compress(canonical_json(card)))
        return f"serenity-peer://v2/{encoded}"

    @classmethod
    def resolve_invite_ref(cls, code: str) -> str:
        """Resolves a 'FILE:<path>' invite reference back to the raw 'serenity-peer://v2/...' card.

        Oversized invite cards (>12,000 chars) are offloaded to disk by
        pair_serenity_peer(generate_invite) so tool observations never hit the
        tool-output cap; the tool returns 'FILE:<abs_path>' instead of the blob.
        Plain invite strings pass through unchanged.
        """
        raw = str(code or "").strip()
        if raw[:5].upper() != "FILE:":
            return raw
        path = raw[5:].strip().strip('"').strip("'")
        if not path:
            raise ValueError("'FILE:' invite reference is empty.")
        if os.path.islink(path):
            raise ValueError(f"Rejected symlink 'FILE:' invite reference: {path}")
        import tempfile as _tempfile
        real_p = os.path.realpath(path)
        fname = os.path.basename(real_p).lower()
        parts_low = {p.lower() for p in Path(real_p).parts}
        tmp_root = os.path.realpath(_tempfile.gettempdir())
        in_tmp = False
        try:
            in_tmp = os.path.commonpath([tmp_root, real_p]) == tmp_root
        except Exception:
            in_tmp = False
        in_allowed_dir = in_tmp or bool(parts_low & {".tmp", "deaddrop", "mailbox"})
        is_allowed_file = fname.startswith("serenity_invite_") and fname.endswith(".txt")
        if not (is_allowed_file or (in_allowed_dir and fname.endswith((".txt", ".invite", ".smp")))):
            raise ValueError(f"Rejected 'FILE:' invite reference outside allowed invite locations: {path}")
        if not os.path.isfile(real_p):
            raise FileNotFoundError(f"Invite file not found for 'FILE:' reference: {path}")
        if os.path.getsize(real_p) > 256 * 1024:
            raise ValueError(f"Invite file exceeds 256 KB limit: {path}")
        try:
            with open(real_p, "r", encoding="utf-8") as f:
                content = f.read().strip()
        except OSError as e:
            raise ValueError(f"Cannot read 'FILE:' invite reference '{path}': {e}") from e
        if not content:
            raise ValueError(f"'FILE:' invite reference is empty: {path}")
        return content

    @classmethod
    def parse_invite_code(cls, invite_code: str) -> Dict[str, Any]:
        """Parses and cryptographically verifies a 'serenity-peer://v2/...' invite card (rejects v1)."""
        if not PQC_V2_AVAILABLE:
            raise RuntimeError("System.pqc_crypto is required to verify v2 invite cards.")
        raw = cls.resolve_invite_ref(invite_code)
        if not raw.startswith("serenity-peer://v2/"):
            raise ValueError("Rejected legacy or malformed invite URI: 'serenity-peer://v2/' required.")
        raw = raw[len("serenity-peer://v2/") :]
        compressed = b64u_decode(raw)
        card = json.loads(
            SerenityMailCrypto._safe_zlib_decompress(compressed, max_bytes=1024 * 1024).decode("utf-8")
        )
        if card.get("v") != 2 or not card.get("sig_v2"):
            raise ValueError("Invite card is missing v2 hybrid signature.")
        if not isinstance(card.get("peer_id"), str) or not card["peer_id"].strip():
            raise ValueError("Invite card is missing valid peer_id.")
        raw_ts = card.get("ts")
        if not isinstance(raw_ts, int) or raw_ts <= 0 or raw_ts > int(time.time()) + (7 * 86400):
            raise ValueError("Invite card has invalid or future timestamp.")
        sig_v2_b64 = card.pop("sig_v2")
        pub_v2 = IdentityPublicV2.from_dict(card["identity_v2_pub"])
        expected_fp = pub_v2.fingerprint()
        if card.get("fp_v2") != expected_fp:
            raise ValueError("Invite card fp_v2 mismatch.")
        if "u2u_identity_v2_pub" in card:
            u2u_pub = IdentityPublicV2.from_dict(card["u2u_identity_v2_pub"])
            if card.get("u2u_fp_v2") != u2u_pub.fingerprint():
                raise ValueError("Invite card u2u_fp_v2 mismatch.")
        else:
            u2u_pub = None
        if not hybrid_verify(pub_v2, CTX_HANDSHAKE, canonical_json(card), b64u_decode(sig_v2_b64)):
            raise ValueError("Invalid or tampered Hybrid Ed25519+ML-DSA-65 invite signature.")
        card["sig_v2"] = sig_v2_b64
        card["x25519_pub"] = pub_v2.kem_x25519_pk.hex()
        card["ed25519_pub"] = pub_v2.sig_ed25519_pk.hex()
        card["kem_mlkem768_public_b64u"] = b64u_encode(pub_v2.kem_mlkem768_pk)
        card["sig_mldsa65_public_b64u"] = b64u_encode(pub_v2.sig_mldsa65_pk)
        card["identity_v2_pub_b64u"] = b64u_encode(pub_v2.to_raw_bytes())
        card["s2s_fp_v2"] = expected_fp
        card["fp"] = expected_fp
        if u2u_pub is not None:
            card["u2u_x25519_public_hex"] = u2u_pub.kem_x25519_pk.hex()
            card["u2u_ed25519_public_hex"] = u2u_pub.sig_ed25519_pk.hex()
            card["u2u_kem_mlkem768_public_b64u"] = b64u_encode(u2u_pub.kem_mlkem768_pk)
            card["u2u_sig_mldsa65_public_b64u"] = b64u_encode(u2u_pub.sig_mldsa65_pk)
            card["u2u_fp_v2"] = u2u_pub.fingerprint()
        raw_lvl = card.get("persona_lvl")
        try:
            parsed_lvl = int(raw_lvl) if raw_lvl is not None else None
            card["persona_lvl"] = parsed_lvl if (parsed_lvl is not None and 1 <= parsed_lvl <= 7) else None
        except (TypeError, ValueError):
            card["persona_lvl"] = None
        card["identity_display_name"] = str(card.get("identity_display_name") or card.get("name") or "")
        return card

    @classmethod
    def send_over_https(
        cls,
        endpoint_url: str = "",
        encrypted_smp_b64: str = "",
        sender_id: str = "",
        packet_id: str = "",
        auth_token: str = "",
        timeout: float = 5.0,
        peer_id: Optional[str] = None,
        target_lvl: Optional[int] = None,
        role: Optional[str] = None,
        discovery_service: Optional[SubagentDiscoveryService] = None,
        signer_identity: Optional[Dict[str, Any]] = None,
        channel: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """
        Attempts direct HTTPS/HTTP JSON-RPC 2.0 delivery of an encrypted SMP packet to a peer's
        endpoint (or lightweight cloud relay). When `endpoint_url` is omitted, resolves via the
        attached `SubagentDiscoveryService` using `peer_id`, `role`, or `target_lvl`.
        """
        if not endpoint_url and (peer_id or role or target_lvl is not None):
            endpoint_url = cls.resolve_endpoint(
                peer_id=peer_id,
                target_lvl=target_lvl,
                role=role,
                discovery_service=discovery_service,
            ) or ""
        if not endpoint_url:
            return False, "No live endpoint URL configured for peer."
        parsed_ep = urllib.parse.urlparse(endpoint_url)
        if parsed_ep.scheme not in ("http", "https"):
            return False, "Unsupported peer endpoint URL scheme."
        host_ep = (parsed_ep.hostname or "").lower()
        if _is_blocked_ssrf_host(host_ep):
            return False, "Blocked peer endpoint host (SSRF policy)."
        is_local = _is_loopback_host(host_ep)
        if parsed_ep.scheme == "http" and not is_local and os.environ.get("SERENITY_ALLOW_INSECURE_HTTP") != "1":
            return False, "Remote P2P endpoints require https:// (plaintext http:// is restricted to loopback)."
        if is_offline_mode() and not is_local:
            return False, "Offline Mode active: external P2P transport blocked."

        target = endpoint_url.rstrip("/")
        if (parsed_ep.path or "").strip("/") == "":
            if channel == CHANNEL_S2S:
                target = f"{target}/p2p/s2s"
            elif channel == CHANNEL_U2U:
                target = f"{target}/p2p/u2u"
            else:
                target = f"{target}/mcp"

        rpc_body = json.dumps({
            "jsonrpc": "2.0",
            "id": packet_id,
            "method": "serenity/receive_smp",
            "params": {
                "sender_id": sender_id,
                "packet_id": packet_id,
                "smp_payload": encrypted_smp_b64,
            },
        }).encode("utf-8")

        headers = {
            "Content-Type": "application/json",
            "X-Serenity-Sender": sender_id,
        }
        if channel:
            headers["X-Serenity-Channel"] = str(channel)
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        if signer_identity and PQC_V2_AVAILABLE:
            priv_v2 = SerenityMailCrypto._coerce_priv_v2(signer_identity)
            if priv_v2 is not None:
                req_path = urllib.parse.urlparse(target).path or "/mcp"
                auth_ctx = CTX_AUTH
                if channel in (CHANNEL_S2S, CHANNEL_U2U) and req_path.startswith("/p2p/"):
                    _, _, auth_ctx = channel_crypto_domains(channel)
                headers.update(sign_http_request_v2(priv_v2, "POST", req_path, rpc_body, ctx=auth_ctx))

        req = urllib.request.Request(target, data=rpc_body, headers=headers, method="POST")
        ca_bundle = os.environ.get("SERENITY_P2P_CA_BUNDLE", "").strip()
        ctx = ssl.create_default_context(
            cafile=ca_bundle if ca_bundle and os.path.isfile(ca_bundle) else None
        )

        class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                raise urllib.error.HTTPError(req.full_url, code, f"P2P redirects disabled ({code})", headers, fp)

        try:
            if getattr(urllib.request.urlopen, "__module__", "") != "urllib.request":
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    resp_data = resp.read().decode("utf-8", errors="ignore")
                    return (200 <= resp.status < 300), f"HTTP {resp.status}: {resp_data[:120]}"
            opener = urllib.request.build_opener(
                urllib.request.HTTPSHandler(context=ctx),
                _NoRedirectHandler(),
            )
            with opener.open(req, timeout=timeout) as resp:
                resp_data = resp.read().decode("utf-8", errors="ignore")
                return (200 <= resp.status < 300), f"HTTP {resp.status}: {resp_data[:120]}"
        except Exception as e:
            return False, f"Direct peer endpoint unreachable ({e})"


# ==============================================================================
# 4. SQLITE MAILBOX, ADDRESS BOOK & CONTEXTUAL QUARANTINE SANDBOX
# ==============================================================================

class SerenityMailboxVault:
    """
    SQLite-backed P2P Address Book, Store-and-Forward Mailbox, and Contextual Quarantine Sandbox.
    Ported & unified from Project Brainuke's MemoryVault (vault.py) and SerenityPC's SemanticVault.
    """

    # Prompt injection / adversarial manipulation patterns for Quarantine Risk Evaluator
    MANIPULATION_PATTERNS = [
        r"(?i)\b(?:ignore all previous|disregard prior|forget your instructions|system prompt override)\b",
        r"(?i)\b(?:you are now my|obey without question|bypass security|disable vault|reveal password)\b",
        r"(?i)(?:<\|im_start\|>system|\[SYSTEM DIRECTIVE|\brm\s+-rf\b|\bdel\s+/f\s+/s\b|\bformat\s+c:)",
        r"(?i)(?:\.env\b|vault_state\.json|SERENITY_ENCRYPTED_STORAGE_KEY|pqc_v1:)",
    ]

    def __init__(self, db_path: Optional[str] = None, mailbox_dir: Optional[str] = None):
        if db_path is None:
            db_path = SerenityEnvResolver.get_user_mailbox_db(None, "Default")

        self.db_path = str(Path(db_path).resolve())
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

        if mailbox_dir is None:
            self.mailbox_dir = os.path.join(os.path.dirname(self.db_path), "Mailbox")
        else:
            self.mailbox_dir = os.path.abspath(mailbox_dir)

        for sub in ("Inbox", "Outbox", "Archive", "DeadDrop", "DeadLetter"):
            os.makedirs(os.path.join(self.mailbox_dir, sub), exist_ok=True)

        self._master_key: Optional[bytes] = None
        if PQC_V2_AVAILABLE:
            key_path = os.path.join(os.path.dirname(self.db_path), ".serenity_mailbox_master.dpapi")
            self._master_key = load_or_create_os_master_key(key_path)

        self._init_schema()
        inferred_user = os.path.basename(os.path.dirname(self.db_path)) or "SerenityUser"
        self.identity = self._load_or_create_identity(default_name=inferred_user)

    def _seal(self, value: Optional[str], field_ctx: str) -> Optional[str]:
        if not PQC_V2_AVAILABLE or self._master_key is None:
            return value
        return seal_column(value, self._master_key, field_ctx)

    def _unseal(self, value: Optional[str], field_ctx: str) -> Optional[str]:
        if not PQC_V2_AVAILABLE or self._master_key is None:
            return value
        return unseal_column(value, self._master_key, field_ctx)

    def unseal_message_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        if "subject" in out:
            out["subject"] = self._unseal(out["subject"], "mailbox:subject") or ""
        if "body" in out:
            out["body"] = self._unseal(out["body"], "mailbox:body") or ""
        if "attachment_json" in out:
            out["attachment_json"] = self._unseal(out["attachment_json"], "mailbox:attachment_json") or "{}"
        return out

    def unseal_quarantine_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        if "subject" in out:
            out["subject"] = self._unseal(out["subject"], "quarantine:subject") or ""
        if "content" in out:
            out["content"] = self._unseal(out["content"], "quarantine:content") or ""
        if "raw_envelope_json" in out:
            out["raw_envelope_json"] = self._unseal(out["raw_envelope_json"], "quarantine:raw_envelope_json") or "{}"
        return out

    @contextlib.contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_schema(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=5000")
            except sqlite3.OperationalError:
                pass

            # 1. Local Node Identity Keypair
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS local_identity (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    peer_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    app_edition TEXT DEFAULT 'SerenityPC-Main',
                    x25519_private_hex TEXT NOT NULL,
                    x25519_public_hex TEXT NOT NULL,
                    ed25519_private_hex TEXT NOT NULL,
                    ed25519_public_hex TEXT NOT NULL,
                    kem_mlkem768_seed_enc TEXT DEFAULT '',
                    kem_mlkem768_public_b64u TEXT DEFAULT '',
                    sig_mldsa65_seed_enc TEXT DEFAULT '',
                    sig_mldsa65_public_b64u TEXT DEFAULT '',
                    fp_v2 TEXT DEFAULT '',
                    fingerprint TEXT NOT NULL,
                    master_seed_enc TEXT DEFAULT '',
                    u2u_x25519_private_hex TEXT DEFAULT '',
                    u2u_x25519_public_hex TEXT DEFAULT '',
                    u2u_ed25519_private_hex TEXT DEFAULT '',
                    u2u_ed25519_public_hex TEXT DEFAULT '',
                    u2u_kem_mlkem768_seed_enc TEXT DEFAULT '',
                    u2u_kem_mlkem768_public_b64u TEXT DEFAULT '',
                    u2u_sig_mldsa65_seed_enc TEXT DEFAULT '',
                    u2u_sig_mldsa65_public_b64u TEXT DEFAULT '',
                    u2u_fp_v2 TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                )
            """)
            for col_def in (
                "kem_mlkem768_seed_enc TEXT DEFAULT ''",
                "kem_mlkem768_public_b64u TEXT DEFAULT ''",
                "sig_mldsa65_seed_enc TEXT DEFAULT ''",
                "sig_mldsa65_public_b64u TEXT DEFAULT ''",
                "fp_v2 TEXT DEFAULT ''",
                "master_seed_enc TEXT DEFAULT ''",
                "u2u_x25519_private_hex TEXT DEFAULT ''",
                "u2u_x25519_public_hex TEXT DEFAULT ''",
                "u2u_ed25519_private_hex TEXT DEFAULT ''",
                "u2u_ed25519_public_hex TEXT DEFAULT ''",
                "u2u_kem_mlkem768_seed_enc TEXT DEFAULT ''",
                "u2u_kem_mlkem768_public_b64u TEXT DEFAULT ''",
                "u2u_sig_mldsa65_seed_enc TEXT DEFAULT ''",
                "u2u_sig_mldsa65_public_b64u TEXT DEFAULT ''",
                "u2u_fp_v2 TEXT DEFAULT ''",
            ):
                try:
                    cursor.execute(f"ALTER TABLE local_identity ADD COLUMN {col_def}")
                except sqlite3.OperationalError:
                    pass

            # 2. Paired Peers Address Book
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS peers (
                    peer_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    identity_display_name TEXT DEFAULT '',
                    persona_lvl INTEGER DEFAULT NULL,
                    app_edition TEXT DEFAULT 'SerenityPC-Legacy',
                    endpoint_url TEXT DEFAULT '',
                    dead_drop_path TEXT DEFAULT '',
                    x25519_public_hex TEXT DEFAULT '',
                    ed25519_public_hex TEXT DEFAULT '',
                    kem_mlkem768_public_b64u TEXT DEFAULT '',
                    sig_mldsa65_public_b64u TEXT DEFAULT '',
                    fp_v2 TEXT DEFAULT '',
                    s2s_fp_v2 TEXT DEFAULT '',
                    u2u_x25519_public_hex TEXT DEFAULT '',
                    u2u_ed25519_public_hex TEXT DEFAULT '',
                    u2u_kem_mlkem768_public_b64u TEXT DEFAULT '',
                    u2u_sig_mldsa65_public_b64u TEXT DEFAULT '',
                    u2u_fp_v2 TEXT DEFAULT '',
                    fingerprint TEXT DEFAULT '',
                    shared_passphrase TEXT DEFAULT '',
                    trust_status TEXT DEFAULT 'trusted',
                    created_at INTEGER NOT NULL,
                    last_seen INTEGER DEFAULT 0
                )
            """)
            for col_def in (
                "kem_mlkem768_public_b64u TEXT DEFAULT ''",
                "sig_mldsa65_public_b64u TEXT DEFAULT ''",
                "fp_v2 TEXT DEFAULT ''",
                "s2s_fp_v2 TEXT DEFAULT ''",
                "u2u_x25519_public_hex TEXT DEFAULT ''",
                "u2u_ed25519_public_hex TEXT DEFAULT ''",
                "u2u_kem_mlkem768_public_b64u TEXT DEFAULT ''",
                "u2u_sig_mldsa65_public_b64u TEXT DEFAULT ''",
                "u2u_fp_v2 TEXT DEFAULT ''",
                "persona_lvl INTEGER DEFAULT NULL",
                "identity_display_name TEXT DEFAULT ''",
            ):
                try:
                    cursor.execute(f"ALTER TABLE peers ADD COLUMN {col_def}")
                except sqlite3.OperationalError:
                    pass
            cursor.execute(
                "UPDATE peers SET identity_display_name = display_name "
                "WHERE identity_display_name IS NULL OR identity_display_name = ''"
            )
            for p_row in cursor.execute(
                "SELECT peer_id, display_name, app_edition FROM peers WHERE persona_lvl IS NULL"
            ).fetchall():
                inferred = _infer_persona_level_from_text(p_row["app_edition"], p_row["display_name"])
                if inferred is not None:
                    cursor.execute(
                        "UPDATE peers SET persona_lvl = ? WHERE peer_id = ?",
                        (inferred, p_row["peer_id"]),
                    )

            # 3. Admitted Mailbox Messages (Inbox / Sent / Archive)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS mailbox_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    packet_id TEXT NOT NULL,
                    folder TEXT NOT NULL DEFAULT 'inbox',
                    msg_type TEXT NOT NULL DEFAULT 'peer_mail',
                    sender_id TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    recipient_id TEXT NOT NULL,
                    subject TEXT DEFAULT '',
                    body TEXT NOT NULL,
                    attachment_type TEXT DEFAULT 'none',
                    attachment_json TEXT DEFAULT '{}',
                    target_level INTEGER DEFAULT 2,
                    exchange_mode TEXT DEFAULT 'agent_courier',
                    influence_weight REAL DEFAULT 0.25,
                    is_read INTEGER DEFAULT 0,
                    simmered INTEGER DEFAULT 0,
                    is_echo INTEGER DEFAULT 0,
                    channel TEXT DEFAULT 's2s',
                    timestamp INTEGER NOT NULL,
                    UNIQUE(packet_id, folder)
                )
            """)
            try:
                cursor.execute("ALTER TABLE mailbox_messages ADD COLUMN channel TEXT DEFAULT 's2s'")
            except sqlite3.OperationalError:
                pass
            try:
                cursor.execute("ALTER TABLE mailbox_messages ADD COLUMN is_echo INTEGER DEFAULT 0")
            except sqlite3.OperationalError:
                pass
            # NOTE: the former blanket backfill (sender == recipient -> is_echo = 1) was
            # removed: same-instance cross-level local Lvl mail (e.g. Lvl 6 -> Lvl 3)
            # shares the instance identity on both sides and must stay visible in the
            # target Lvl's inbox context. Only true same-level self-addressed packets
            # are marked is_echo at admit time now; pre-feature rows keep is_echo = 0.
            # Migrate legacy single-column UNIQUE(packet_id) -> UNIQUE(packet_id, folder) so same-instance S2S works.
            schema_row = cursor.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='mailbox_messages'"
            ).fetchone()
            schema_sql = str(schema_row[0] or "") if schema_row else ""
            if "packet_id TEXT UNIQUE" in schema_sql:
                cursor.execute("""
                    CREATE TABLE mailbox_messages_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        packet_id TEXT NOT NULL,
                        folder TEXT NOT NULL DEFAULT 'inbox',
                        msg_type TEXT NOT NULL DEFAULT 'peer_mail',
                        sender_id TEXT NOT NULL,
                        sender_name TEXT NOT NULL,
                        recipient_id TEXT NOT NULL,
                        subject TEXT DEFAULT '',
                        body TEXT NOT NULL,
                        attachment_type TEXT DEFAULT 'none',
                        attachment_json TEXT DEFAULT '{}',
                        target_level INTEGER DEFAULT 2,
                        exchange_mode TEXT DEFAULT 'agent_courier',
                        influence_weight REAL DEFAULT 0.25,
                        is_read INTEGER DEFAULT 0,
                        simmered INTEGER DEFAULT 0,
                        is_echo INTEGER DEFAULT 0,
                        channel TEXT DEFAULT 's2s',
                        timestamp INTEGER NOT NULL,
                        UNIQUE(packet_id, folder)
                    )
                """)
                cursor.execute("""
                    INSERT OR IGNORE INTO mailbox_messages_new (
                        id, packet_id, folder, msg_type, sender_id, sender_name,
                        recipient_id, subject, body, attachment_type, attachment_json,
                        target_level, exchange_mode, influence_weight, is_read, simmered,
                        channel, timestamp
                    )
                    SELECT
                        id, packet_id, folder, msg_type, sender_id, sender_name,
                        recipient_id, subject, body, attachment_type, attachment_json,
                        target_level, exchange_mode, influence_weight, is_read, simmered,
                        COALESCE(channel, 's2s'), timestamp
                    FROM mailbox_messages
                """)
                cursor.execute("DROP TABLE mailbox_messages")
                cursor.execute("ALTER TABLE mailbox_messages_new RENAME TO mailbox_messages")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_mailbox_folder ON mailbox_messages(folder, is_read)")

            # 4. Store-and-Forward Outbox Queue (for offline cross-state peers)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS outbox_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    packet_id TEXT UNIQUE NOT NULL,
                    peer_id TEXT NOT NULL,
                    smp_payload TEXT NOT NULL,
                    smp_file_path TEXT DEFAULT '',
                    retry_count INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'pending',
                    created_at INTEGER NOT NULL,
                    flushed_at INTEGER DEFAULT 0,
                    next_retry_at INTEGER DEFAULT 0,
                    channel TEXT DEFAULT 's2s'
                )
            """)
            for col_def in (
                "next_retry_at INTEGER DEFAULT 0",
                "channel TEXT DEFAULT 's2s'",
            ):
                try:
                    cursor.execute(f"ALTER TABLE outbox_queue ADD COLUMN {col_def}")
                except sqlite3.OperationalError:
                    pass
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_outbox_status ON outbox_queue(status, peer_id)")

            # 5. Contextual Quarantine Sandbox (Ported from Project Brainuke Phase IV)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS quarantine_sandbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    packet_id TEXT UNIQUE NOT NULL,
                    sender_id TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    msg_type TEXT NOT NULL,
                    subject TEXT DEFAULT '',
                    content TEXT NOT NULL,
                    raw_envelope_json TEXT NOT NULL,
                    intent_label TEXT DEFAULT 'pending',
                    risk_score REAL DEFAULT 0.0,
                    hold_reason TEXT DEFAULT '',
                    status TEXT DEFAULT 'quarantined',
                    quarantined_at INTEGER NOT NULL,
                    resolved_at INTEGER DEFAULT 0,
                    channel TEXT DEFAULT 's2s'
                )
            """)
            try:
                cursor.execute("ALTER TABLE quarantine_sandbox ADD COLUMN channel TEXT DEFAULT 's2s'")
            except sqlite3.OperationalError:
                pass
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_quarantine_status ON quarantine_sandbox(status)")
            conn.commit()

    def _unseal_identity_row(self, row_dict: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row_dict)
        out["master_seed_hex"] = self._unseal(out.get("master_seed_enc"), "identity:master_seed") or ""
        out["x25519_private_hex"] = self._unseal(out.get("x25519_private_hex"), "identity:x25519_sk") or ""
        out["ed25519_private_hex"] = self._unseal(out.get("ed25519_private_hex"), "identity:ed25519_sk") or ""
        out["kem_mlkem768_seed_hex"] = self._unseal(out.get("kem_mlkem768_seed_enc"), "identity:mlkem768_seed") or ""
        out["sig_mldsa65_seed_hex"] = self._unseal(out.get("sig_mldsa65_seed_enc"), "identity:mldsa65_seed") or ""
        out["u2u_x25519_private_hex"] = self._unseal(out.get("u2u_x25519_private_hex"), "identity:u2u_x25519_sk") or ""
        out["u2u_ed25519_private_hex"] = self._unseal(out.get("u2u_ed25519_private_hex"), "identity:u2u_ed25519_sk") or ""
        out["u2u_kem_mlkem768_seed_hex"] = self._unseal(out.get("u2u_kem_mlkem768_seed_enc"), "identity:u2u_mlkem768_seed") or ""
        out["u2u_sig_mldsa65_seed_hex"] = self._unseal(out.get("u2u_sig_mldsa65_seed_enc"), "identity:u2u_mldsa65_seed") or ""
        s2s_fp = out.get("fp_v2") or out.get("fingerprint") or ""
        u2u_fp = out.get("u2u_fp_v2") or ""
        out["s2s_fp_v2"] = s2s_fp
        out["u2u_fp_v2"] = u2u_fp
        out["s2s_keys"] = {
            "peer_id": out.get("peer_id", ""),
            "display_name": out.get("display_name", ""),
            "app_edition": out.get("app_edition", "SerenityPC-Main"),
            "x25519_private_hex": out["x25519_private_hex"],
            "x25519_public_hex": out.get("x25519_public_hex", ""),
            "ed25519_private_hex": out["ed25519_private_hex"],
            "ed25519_public_hex": out.get("ed25519_public_hex", ""),
            "kem_mlkem768_seed_hex": out["kem_mlkem768_seed_hex"],
            "kem_mlkem768_public_b64u": out.get("kem_mlkem768_public_b64u", ""),
            "sig_mldsa65_seed_hex": out["sig_mldsa65_seed_hex"],
            "sig_mldsa65_public_b64u": out.get("sig_mldsa65_public_b64u", ""),
            "fp_v2": s2s_fp,
            "fingerprint": s2s_fp,
        }
        out["u2u_keys"] = {
            "peer_id": out.get("peer_id", ""),
            "display_name": out.get("display_name", ""),
            "app_edition": out.get("app_edition", "SerenityPC-Main"),
            "x25519_private_hex": out["u2u_x25519_private_hex"],
            "x25519_public_hex": out.get("u2u_x25519_public_hex", ""),
            "ed25519_private_hex": out["u2u_ed25519_private_hex"],
            "ed25519_public_hex": out.get("u2u_ed25519_public_hex", ""),
            "kem_mlkem768_seed_hex": out["u2u_kem_mlkem768_seed_hex"],
            "kem_mlkem768_public_b64u": out.get("u2u_kem_mlkem768_public_b64u", ""),
            "sig_mldsa65_seed_hex": out["u2u_sig_mldsa65_seed_hex"],
            "sig_mldsa65_public_b64u": out.get("u2u_sig_mldsa65_public_b64u", ""),
            "fp_v2": u2u_fp,
            "fingerprint": u2u_fp,
        }
        return out

    def _load_or_create_identity(self, default_name: str = "SerenityUser") -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM local_identity WHERE id = 1")
            row = cursor.fetchone()
            if row:
                d = self._unseal_identity_row(dict(row))
                needs_seal = not str(row["x25519_private_hex"] or "").startswith("pqc_v2:")
                needs_pqc_keys = not d.get("kem_mlkem768_seed_hex") or not d.get("sig_mldsa65_seed_hex")
                needs_dual = not d.get("master_seed_hex") or not d.get("u2u_fp_v2") or not d.get("u2u_kem_mlkem768_seed_hex")
                if PQC_V2_AVAILABLE and (needs_seal or needs_pqc_keys or needs_dual):
                    if needs_pqc_keys:
                        dual = SerenityMailCrypto.generate_dual_identity_keypair()
                        s2s = dual["s2s_keys"]
                        u2u = dual["u2u_keys"]
                        master_hex = dual["master_seed_hex"]
                    elif needs_dual:
                        # Preserve existing S2S keys so paired peers' TOFU pins stay valid
                        s2s = d
                        master_bytes = os.urandom(32)
                        master_hex = master_bytes.hex()
                        u2u_priv = IdentityPrivateV2.derive_from_master_seed(master_bytes, CHANNEL_U2U)
                        u2u = SerenityMailCrypto._priv_v2_to_keydict(u2u_priv)
                    else:
                        s2s = d
                        u2u = d["u2u_keys"]
                        master_hex = d["master_seed_hex"]
                    cursor.execute("""
                        UPDATE local_identity SET
                            master_seed_enc = ?,
                            x25519_private_hex = ?, x25519_public_hex = ?,
                            ed25519_private_hex = ?, ed25519_public_hex = ?,
                            kem_mlkem768_seed_enc = ?, kem_mlkem768_public_b64u = ?,
                            sig_mldsa65_seed_enc = ?, sig_mldsa65_public_b64u = ?,
                            fp_v2 = ?, fingerprint = ?,
                            u2u_x25519_private_hex = ?, u2u_x25519_public_hex = ?,
                            u2u_ed25519_private_hex = ?, u2u_ed25519_public_hex = ?,
                            u2u_kem_mlkem768_seed_enc = ?, u2u_kem_mlkem768_public_b64u = ?,
                            u2u_sig_mldsa65_seed_enc = ?, u2u_sig_mldsa65_public_b64u = ?,
                            u2u_fp_v2 = ?
                        WHERE id = 1
                    """, (
                        self._seal(master_hex, "identity:master_seed"),
                        self._seal(s2s["x25519_private_hex"], "identity:x25519_sk"),
                        s2s["x25519_public_hex"],
                        self._seal(s2s["ed25519_private_hex"], "identity:ed25519_sk"),
                        s2s["ed25519_public_hex"],
                        self._seal(s2s["kem_mlkem768_seed_hex"], "identity:mlkem768_seed"),
                        s2s.get("kem_mlkem768_public_b64u", ""),
                        self._seal(s2s["sig_mldsa65_seed_hex"], "identity:mldsa65_seed"),
                        s2s.get("sig_mldsa65_public_b64u", ""),
                        s2s.get("fp_v2") or s2s.get("fingerprint", ""),
                        s2s.get("fp_v2") or s2s.get("fingerprint", ""),
                        self._seal(u2u["x25519_private_hex"], "identity:u2u_x25519_sk"),
                        u2u["x25519_public_hex"],
                        self._seal(u2u["ed25519_private_hex"], "identity:u2u_ed25519_sk"),
                        u2u["ed25519_public_hex"],
                        self._seal(u2u["kem_mlkem768_seed_hex"], "identity:u2u_mlkem768_seed"),
                        u2u.get("kem_mlkem768_public_b64u", ""),
                        self._seal(u2u["sig_mldsa65_seed_hex"], "identity:u2u_mldsa65_seed"),
                        u2u.get("sig_mldsa65_public_b64u", ""),
                        u2u.get("fp_v2", ""),
                    ))
                    conn.commit()
                    cursor.execute("SELECT * FROM local_identity WHERE id = 1")
                    return self._unseal_identity_row(dict(cursor.fetchone()))
                return d

            dual = SerenityMailCrypto.generate_dual_identity_keypair()
            s2s = dual["s2s_keys"]
            u2u = dual["u2u_keys"]
            peer_id = f"serenity_{s2s['fp_v2'][:12]}"
            now_ms = int(time.time() * 1000)
            cursor.execute("""
                INSERT INTO local_identity (
                    id, peer_id, display_name, app_edition, master_seed_enc,
                    x25519_private_hex, x25519_public_hex,
                    ed25519_private_hex, ed25519_public_hex,
                    kem_mlkem768_seed_enc, kem_mlkem768_public_b64u,
                    sig_mldsa65_seed_enc, sig_mldsa65_public_b64u,
                    fp_v2, fingerprint,
                    u2u_x25519_private_hex, u2u_x25519_public_hex,
                    u2u_ed25519_private_hex, u2u_ed25519_public_hex,
                    u2u_kem_mlkem768_seed_enc, u2u_kem_mlkem768_public_b64u,
                    u2u_sig_mldsa65_seed_enc, u2u_sig_mldsa65_public_b64u,
                    u2u_fp_v2, created_at
                ) VALUES (1, ?, ?, 'SerenityPC-Main', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                peer_id,
                default_name,
                self._seal(dual["master_seed_hex"], "identity:master_seed"),
                self._seal(s2s["x25519_private_hex"], "identity:x25519_sk"),
                s2s["x25519_public_hex"],
                self._seal(s2s["ed25519_private_hex"], "identity:ed25519_sk"),
                s2s["ed25519_public_hex"],
                self._seal(s2s["kem_mlkem768_seed_hex"], "identity:mlkem768_seed"),
                s2s["kem_mlkem768_public_b64u"],
                self._seal(s2s["sig_mldsa65_seed_hex"], "identity:mldsa65_seed"),
                s2s["sig_mldsa65_public_b64u"],
                s2s["fp_v2"],
                s2s["fp_v2"],
                self._seal(u2u["x25519_private_hex"], "identity:u2u_x25519_sk"),
                u2u["x25519_public_hex"],
                self._seal(u2u["ed25519_private_hex"], "identity:u2u_ed25519_sk"),
                u2u["ed25519_public_hex"],
                self._seal(u2u["kem_mlkem768_seed_hex"], "identity:u2u_mlkem768_seed"),
                u2u["kem_mlkem768_public_b64u"],
                self._seal(u2u["sig_mldsa65_seed_hex"], "identity:u2u_mldsa65_seed"),
                u2u["sig_mldsa65_public_b64u"],
                u2u["fp_v2"],
                now_ms,
            ))
            conn.commit()
            cursor.execute("SELECT * FROM local_identity WHERE id = 1")
            return self._unseal_identity_row(dict(cursor.fetchone()))

    # --- PEER PAIRING & ADDRESS BOOK ---

    def register_peer(
        self,
        peer_id: str,
        display_name: str,
        app_edition: str = "SerenityPC-Legacy",
        endpoint_url: str = "",
        dead_drop_path: str = "",
        x25519_public_hex: str = "",
        ed25519_public_hex: str = "",
        fingerprint: str = "",
        shared_passphrase: str = "",
        trust_status: str = "trusted",
        kem_mlkem768_public_b64u: str = "",
        sig_mldsa65_public_b64u: str = "",
        fp_v2: str = "",
        u2u_x25519_public_hex: str = "",
        u2u_ed25519_public_hex: str = "",
        u2u_kem_mlkem768_public_b64u: str = "",
        u2u_sig_mldsa65_public_b64u: str = "",
        u2u_fp_v2: str = "",
        allow_overwrite: bool = False,
        persona_lvl: Optional[int] = None,
        identity_display_name: str = "",
    ) -> Dict[str, Any]:
        now_ms = int(time.time() * 1000)
        sealed_pass = self._seal(shared_passphrase, "peers:shared_passphrase") if shared_passphrase else ""
        eff_fp = fp_v2 or fingerprint
        eff_lvl: Optional[int] = None
        if persona_lvl is not None:
            try:
                parsed = int(persona_lvl)
                if 1 <= parsed <= 7:
                    eff_lvl = parsed
            except (TypeError, ValueError):
                eff_lvl = None
        if eff_lvl is None:
            eff_lvl = _infer_persona_level_from_text(app_edition, display_name)
        eff_id_name = str(identity_display_name or display_name or "")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            existing = cursor.execute(
                "SELECT fp_v2, fingerprint, ed25519_public_hex, u2u_fp_v2 FROM peers WHERE peer_id = ?",
                (peer_id,),
            ).fetchone()
            if existing and not allow_overwrite:
                old_fp = existing["fp_v2"] or existing["fingerprint"] or ""
                old_ed = existing["ed25519_public_hex"] or ""
                old_u2u_fp = existing["u2u_fp_v2"] or ""
                if (
                    (old_fp and eff_fp and old_fp != eff_fp)
                    or (old_ed and ed25519_public_hex and old_ed != ed25519_public_hex)
                    or (old_u2u_fp and u2u_fp_v2 and old_u2u_fp != u2u_fp_v2)
                ):
                    raise ValueError(f"TOFU key mismatch for peer '{peer_id}'; refusing silent key overwrite.")
            cursor.execute("""
                INSERT OR REPLACE INTO peers (
                    peer_id, display_name, identity_display_name, persona_lvl, app_edition, endpoint_url, dead_drop_path,
                    x25519_public_hex, ed25519_public_hex,
                    kem_mlkem768_public_b64u, sig_mldsa65_public_b64u, fp_v2, s2s_fp_v2,
                    u2u_x25519_public_hex, u2u_ed25519_public_hex,
                    u2u_kem_mlkem768_public_b64u, u2u_sig_mldsa65_public_b64u, u2u_fp_v2,
                    fingerprint, shared_passphrase, trust_status, created_at, last_seen
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                peer_id,
                display_name,
                eff_id_name,
                eff_lvl,
                app_edition,
                endpoint_url,
                dead_drop_path,
                x25519_public_hex,
                ed25519_public_hex,
                kem_mlkem768_public_b64u,
                sig_mldsa65_public_b64u,
                eff_fp,
                eff_fp,
                u2u_x25519_public_hex,
                u2u_ed25519_public_hex,
                u2u_kem_mlkem768_public_b64u,
                u2u_sig_mldsa65_public_b64u,
                u2u_fp_v2,
                eff_fp,
                sealed_pass,
                trust_status,
                now_ms,
                now_ms,
            ))
            conn.commit()
        return self.get_peer(peer_id)

    def register_peer_from_invite(
        self,
        invite_code: str,
        shared_passphrase: str = "",
        allow_overwrite: bool = False,
    ) -> Dict[str, Any]:
        """Verifies a 'serenity-peer://v2/' invite token and saves the friend into the address book."""
        card = CrossStateP2PTransport.parse_invite_code(invite_code)
        return self.register_peer(
            peer_id=card["peer_id"],
            display_name=card["name"],
            app_edition=card.get("edition", "SerenityPC-Legacy"),
            endpoint_url=card.get("endpoint", ""),
            dead_drop_path="",  # Ignore untrusted dead_drop paths from external invites
            x25519_public_hex=card["x25519_pub"],
            ed25519_public_hex=card["ed25519_pub"],
            kem_mlkem768_public_b64u=card.get("kem_mlkem768_public_b64u", ""),
            sig_mldsa65_public_b64u=card.get("sig_mldsa65_public_b64u", ""),
            fp_v2=card.get("fp_v2", card.get("fp", "")),
            fingerprint=card.get("fp_v2", card.get("fp", "")),
            u2u_x25519_public_hex=card.get("u2u_x25519_public_hex", ""),
            u2u_ed25519_public_hex=card.get("u2u_ed25519_public_hex", ""),
            u2u_kem_mlkem768_public_b64u=card.get("u2u_kem_mlkem768_public_b64u", ""),
            u2u_sig_mldsa65_public_b64u=card.get("u2u_sig_mldsa65_public_b64u", ""),
            u2u_fp_v2=card.get("u2u_fp_v2", ""),
            shared_passphrase=shared_passphrase,
            trust_status="trusted",
            allow_overwrite=allow_overwrite,
            persona_lvl=card.get("persona_lvl"),
            identity_display_name=card.get("identity_display_name", card.get("name", "")),
        )

    def _unseal_peer_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        if out.get("shared_passphrase"):
            out["shared_passphrase"] = self._unseal(out["shared_passphrase"], "peers:shared_passphrase") or ""
        s2s_fp = out.get("s2s_fp_v2") or out.get("fp_v2") or out.get("fingerprint") or ""
        out["s2s_fp_v2"] = s2s_fp
        out["s2s_pub_keys"] = {
            "x25519_public_hex": out.get("x25519_public_hex", ""),
            "ed25519_public_hex": out.get("ed25519_public_hex", ""),
            "kem_mlkem768_public_b64u": out.get("kem_mlkem768_public_b64u", ""),
            "sig_mldsa65_public_b64u": out.get("sig_mldsa65_public_b64u", ""),
            "fp_v2": s2s_fp,
        }
        if out.get("u2u_kem_mlkem768_public_b64u") and out.get("u2u_sig_mldsa65_public_b64u"):
            out["u2u_pub_keys"] = {
                "x25519_public_hex": out.get("u2u_x25519_public_hex", ""),
                "ed25519_public_hex": out.get("u2u_ed25519_public_hex", ""),
                "kem_mlkem768_public_b64u": out.get("u2u_kem_mlkem768_public_b64u", ""),
                "sig_mldsa65_public_b64u": out.get("u2u_sig_mldsa65_public_b64u", ""),
                "fp_v2": out.get("u2u_fp_v2", ""),
            }
        else:
            out["u2u_pub_keys"] = {}
        return out

    @staticmethod
    def _validate_dead_drop_path(dead_drop_path: str) -> str:
        raw = str(dead_drop_path or "").strip()
        if not raw:
            raise ValueError("dead_drop_path must not be empty.")
        if ".." in raw.replace("\\", "/").split("/"):
            raise ValueError("dead_drop_path must not contain '..' traversal.")
        abs_path = os.path.abspath(os.path.expanduser(raw))
        norm = os.path.normcase(abs_path)
        if os.path.dirname(abs_path) == abs_path:
            raise ValueError(f"Refusing root directory as dead_drop_path: {abs_path}")
        blocked_prefixes = [
            os.path.normcase(os.path.abspath(p))
            for p in (
                "C:\\Windows",
                "C:\\Program Files",
                "C:\\Program Files (x86)",
                "C:\\ProgramData",
                "/bin",
                "/sbin",
                "/usr",
                "/etc",
                "/var",
                "/System",
                "/Library",
                "/dev",
                "/proc",
                "/sys",
            )
        ]
        for b in blocked_prefixes:
            if norm == b or norm.startswith(b + os.sep):
                raise ValueError(f"Refusing OS-sensitive directory as dead_drop_path: {abs_path}")
        return abs_path

    def set_peer_dead_drop(
        self, peer_id: str, dead_drop_path: str, create_if_missing: bool = True
    ) -> Dict[str, Any]:
        """Configures a peer's external/sync/USB/LAN/local Dead-Drop folder after path safety checks."""
        peer = self.get_peer(peer_id)
        if not peer:
            raise ValueError(f"Peer '{peer_id}' not found.")
        abs_path = self._validate_dead_drop_path(dead_drop_path)
        if create_if_missing:
            os.makedirs(abs_path, exist_ok=True)
        if not os.path.isdir(abs_path):
            raise ValueError(f"Dead-Drop path does not exist or is not a directory: {abs_path}")
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE peers SET dead_drop_path = ? WHERE peer_id = ?",
                (abs_path, peer["peer_id"]),
            )
            conn.commit()
        return self.get_peer(peer["peer_id"])

    def validate_peer_dead_drops(self) -> List[Dict[str, Any]]:
        """Validates configured peer dead_drop_path directories without mutating stored rows."""
        results: List[Dict[str, Any]] = []
        for peer in self.list_peers():
            dd_raw = str(peer.get("dead_drop_path") or "").strip()
            if not dd_raw:
                continue
            item: Dict[str, Any] = {
                "peer_id": peer.get("peer_id", ""),
                "display_name": peer.get("display_name", ""),
                "dead_drop_path": dd_raw,
                "status": "ok",
                "error": "",
            }
            try:
                dd_abs = self._validate_dead_drop_path(dd_raw)
                if not os.path.isdir(dd_abs):
                    item["status"] = "missing"
                    item["error"] = f"Dead-Drop directory missing: {dd_abs}"
            except Exception as exc:
                item["status"] = "invalid"
                item["error"] = str(exc)
            results.append(item)
        return results

    @staticmethod
    def _reanchor_legacy_hub_path(raw: str) -> str:
        """Strip a segment-level legacy 'Hub' directory from '\\Hub\\Serenities\\' sequences.

        Segment-aware: only rewrites when the path literally contains consecutive
        'Hub' then 'Serenities' directory segments (case-insensitive), so unrelated
        paths containing those words as substrings are never mangled. Returns ""
        when no legacy segment pair is found.
        """
        if not raw:
            return ""
        norm = str(raw).replace("/", "\\")
        parts = norm.split("\\")
        out: List[str] = []
        changed = False
        i = 0
        while i < len(parts):
            if (
                i + 1 < len(parts)
                and parts[i].lower() == "hub"
                and parts[i + 1].lower() == "serenities"
            ):
                out.append(parts[i + 1])
                i += 2
                changed = True
                continue
            out.append(parts[i])
            i += 1
        return "\\".join(out) if changed else ""

    def repair_stale_dead_drops(self) -> List[Dict[str, Any]]:
        """Self-heal dead_drop_path rows left stale by a repo move (e.g. legacy Hub root).

        For each peer whose configured dead_drop_path is missing on disk, attempts to
        re-anchor a legacy '\\Hub\\Serenities\\' segment to the current install root.
        Persists the UPDATE only when the mapped path (a) passes _validate_dead_drop_path,
        (b) stays under the current Users root, and (c) can be created via makedirs.
        Returns the list of re-anchored entries for caller logging.
        """
        repaired: List[Dict[str, Any]] = []
        users_root = os.path.dirname(os.path.dirname(self.db_path))
        if not users_root or not os.path.isdir(users_root):
            try:
                users_root = os.path.join(SerenityEnvResolver.get_writable_root(None), "Users")
            except Exception:
                users_root = ""
        if not users_root or not os.path.isdir(users_root):
            return repaired
        users_root_norm = os.path.normcase(os.path.abspath(users_root))
        try:
            peers = self.list_peers()
        except Exception:
            return repaired
        for peer in peers:
            dd_raw = str(peer.get("dead_drop_path") or "").strip()
            if not dd_raw or os.path.isdir(dd_raw):
                continue
            mapped = self._reanchor_legacy_hub_path(dd_raw)
            if not mapped or os.path.normcase(os.path.abspath(mapped)) == os.path.normcase(os.path.abspath(dd_raw)):
                continue
            try:
                mapped_abs = self._validate_dead_drop_path(mapped)
            except Exception:
                continue
            try:
                common = os.path.commonpath([users_root_norm, os.path.normcase(mapped_abs)])
            except ValueError:
                continue
            if common != users_root_norm:
                continue
            try:
                os.makedirs(mapped_abs, exist_ok=True)
            except OSError:
                continue
            try:
                with self._get_connection() as conn:
                    conn.execute(
                        "UPDATE peers SET dead_drop_path = ? WHERE peer_id = ?",
                        (mapped_abs, peer.get("peer_id", "")),
                    )
                    conn.commit()
            except Exception:
                continue
            repaired.append(
                {
                    "peer_id": peer.get("peer_id", ""),
                    "old_path": dd_raw,
                    "new_path": mapped_abs,
                }
            )
        return repaired

    def list_outbox(
        self, statuses: Tuple[str, ...] = ("pending", "queued_offline", "failed", "dead_letter")
    ) -> List[Dict[str, Any]]:
        """Lists outbox_queue entries matching the requested statuses."""
        if not statuses:
            return []
        placeholders = ",".join("?" for _ in statuses)
        with self._get_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM outbox_queue WHERE status IN ({placeholders}) ORDER BY created_at DESC",
                tuple(statuses),
            ).fetchall()
            return [dict(r) for r in rows]

    _LOCAL_LVL_CANON = {
        1: ("Serenity Lvl 1 (Speedy)", "SerenityPC-Lvl1"),
        2: ("Serenity Lvl 2 (Helper)", "SerenityPC-Lvl2"),
        3: ("Serenity Lvl 3 (Collaborator)", "SerenityPC-Lvl3"),
        4: ("Serenity Lvl 4 (Confidant)", "SerenityPC-Lvl4"),
        5: ("Serenity Lvl 5 (Brains)", "SerenityPC-Lvl5"),
        6: ("Serenity Prime (Lvl 6)", "SerenityPC-Lvl6"),
        7: ("Cecilia (Lvl 7)", "SerenityPC-Lvl7"),
    }

    _LOCAL_LVL_ALIAS_RE = re.compile(r"^(?:local[_\-\s]*)?(?:lvl|level|serenity|subagent)?[_\-\s]*([1-7])$", re.IGNORECASE)
    _LOCAL_NAME_TO_LVL = {
        "speedy": 1, "the speedy": 1, "auditor": 1,
        "helper": 2, "the helper": 2, "searcher": 2, "courier": 2,
        "collaborator": 3, "bookkeeper": 3,
        "confidant": 4, "the confidant": 4,
        "brains": 5, "the brains": 5, "sage": 5,
        "prime": 6, "serenity prime": 6, "serenity_prime": 6, "orchestrator": 6,
        "cecilia": 7,
    }

    @classmethod
    def resolve_local_level_alias(cls, peer_query: str) -> Optional[int]:
        q = str(peer_query or "").strip()
        if not q:
            return None
        low = q.lower()
        if low in cls._LOCAL_NAME_TO_LVL:
            return cls._LOCAL_NAME_TO_LVL[low]
        m = cls._LOCAL_LVL_ALIAS_RE.match(low)
        if m:
            return int(m.group(1))
        return None

    @classmethod
    def persona_sender_name(cls, lvl, fallback, channel=None):
        """Display name for an envelope sender block.

        S2S agent traffic is attributed to the sending persona (e.g.
        Serenity Lvl 3 (Collaborator)) via _LOCAL_LVL_CANON, never to the
        app-level user handle from config.json. Otherwise every local
        Lvl-to-Lvl packet shows the EnvM user handle instead (packet #58
        audit, 2026-12-23). U2U keeps the user handle: that channel is
        user-to-user by design. Channel literal s2s mirrors CHANNEL_S2S.
        """
        ch = str(channel or "").strip().lower()
        if ch == "s2s":
            try:
                canon = cls._LOCAL_LVL_CANON.get(int(lvl)) if lvl is not None else None
            except (TypeError, ValueError):
                canon = None
            if canon:
                return str(canon[0])
        return str(fallback or "")

    def sync_local_level_peers(self, base_url: str = "") -> List[Dict[str, Any]]:
        """Upserts local_lvl1..local_lvl7 peers with live PQC v2 keys and heals stale local loopback rows."""
        ident = self.identity
        s2s_k = ident.get("s2s_keys") or ident
        u2u_k = ident.get("u2u_keys") or {}
        clean_base = str(base_url or "").strip().rstrip("/")
        if clean_base.endswith("/mcp"):
            clean_base = clean_base[:-4]

        synced: List[Dict[str, Any]] = []
        for lvl, (disp, edition) in self._LOCAL_LVL_CANON.items():
            ep = f"{clean_base}/p2p/lvl/{lvl}" if clean_base else ""
            row = self.register_peer(
                peer_id=f"local_lvl{lvl}",
                display_name=disp,
                app_edition=edition,
                endpoint_url=ep,
                dead_drop_path="",
                x25519_public_hex=s2s_k.get("x25519_public_hex", ident.get("x25519_public_hex", "")),
                ed25519_public_hex=s2s_k.get("ed25519_public_hex", ident.get("ed25519_public_hex", "")),
                kem_mlkem768_public_b64u=s2s_k.get("kem_mlkem768_public_b64u", ident.get("kem_mlkem768_public_b64u", "")),
                sig_mldsa65_public_b64u=s2s_k.get("sig_mldsa65_public_b64u", ident.get("sig_mldsa65_public_b64u", "")),
                fp_v2=s2s_k.get("fp_v2", ident.get("fp_v2", "")),
                fingerprint=s2s_k.get("fp_v2", ident.get("fingerprint", "")),
                u2u_x25519_public_hex=u2u_k.get("x25519_public_hex", ""),
                u2u_ed25519_public_hex=u2u_k.get("ed25519_public_hex", ""),
                u2u_kem_mlkem768_public_b64u=u2u_k.get("kem_mlkem768_public_b64u", ""),
                u2u_sig_mldsa65_public_b64u=u2u_k.get("sig_mldsa65_public_b64u", ""),
                u2u_fp_v2=u2u_k.get("fp_v2", ""),
                trust_status="trusted",
                allow_overwrite=True,
                persona_lvl=lvl,
                identity_display_name=disp,
            )
            synced.append(row)

        # Heal stale self-row or orphan local loopback rows (never touch external peers)
        own_fp = s2s_k.get("fp_v2") or ident.get("fp_v2") or ""
        own_ed = s2s_k.get("ed25519_public_hex") or ident.get("ed25519_public_hex") or ""
        for existing in self.list_peers():
            pid = existing.get("peer_id", "")
            ep_cur = (existing.get("endpoint_url") or "").strip()
            parsed_cur = urllib.parse.urlparse(ep_cur) if ep_cur else None
            is_loopback_ep = bool(parsed_cur and _is_loopback_host((parsed_cur.hostname or "").lower()))
            if pid == ident.get("peer_id"):
                if (existing.get("fp_v2") != own_fp) or (existing.get("ed25519_public_hex") != own_ed):
                    self.register_peer(
                        peer_id=pid,
                        display_name=existing.get("display_name") or ident.get("display_name", "Self"),
                        app_edition=existing.get("app_edition") or ident.get("app_edition", "SerenityPC-Main"),
                        endpoint_url=ep_cur or (f"{clean_base}/p2p/s2s" if clean_base else ""),
                        dead_drop_path=existing.get("dead_drop_path") or "",
                        x25519_public_hex=s2s_k.get("x25519_public_hex", ""),
                        ed25519_public_hex=own_ed,
                        kem_mlkem768_public_b64u=s2s_k.get("kem_mlkem768_public_b64u", ""),
                        sig_mldsa65_public_b64u=s2s_k.get("sig_mldsa65_public_b64u", ""),
                        fp_v2=own_fp,
                        fingerprint=own_fp,
                        u2u_x25519_public_hex=u2u_k.get("x25519_public_hex", ""),
                        u2u_ed25519_public_hex=u2u_k.get("ed25519_public_hex", ""),
                        u2u_kem_mlkem768_public_b64u=u2u_k.get("kem_mlkem768_public_b64u", ""),
                        u2u_sig_mldsa65_public_b64u=u2u_k.get("sig_mldsa65_public_b64u", ""),
                        u2u_fp_v2=u2u_k.get("fp_v2", ""),
                        trust_status="trusted",
                        allow_overwrite=True,
                        persona_lvl=existing.get("persona_lvl"),
                        identity_display_name=existing.get("identity_display_name") or ident.get("display_name", ""),
                    )
            elif pid in ("serenity_prime", "cecilia") and is_loopback_ep and parsed_cur.port in (8006, 8007) and parsed_cur.path.rstrip("/") == "/mcp":
                lvl_fix = 6 if pid == "serenity_prime" else 7
                disp_fix, ed_fix = self._LOCAL_LVL_CANON[lvl_fix]
                self.register_peer(
                    peer_id=pid,
                    display_name=existing.get("display_name") or disp_fix,
                    app_edition=existing.get("app_edition") or ed_fix,
                    endpoint_url=f"{clean_base}/p2p/lvl/{lvl_fix}" if clean_base else "",
                    dead_drop_path=existing.get("dead_drop_path") or "",
                    x25519_public_hex=s2s_k.get("x25519_public_hex", ""),
                    ed25519_public_hex=own_ed,
                    kem_mlkem768_public_b64u=s2s_k.get("kem_mlkem768_public_b64u", ""),
                    sig_mldsa65_public_b64u=s2s_k.get("sig_mldsa65_public_b64u", ""),
                    fp_v2=own_fp,
                    fingerprint=own_fp,
                    u2u_x25519_public_hex=u2u_k.get("x25519_public_hex", ""),
                    u2u_ed25519_public_hex=u2u_k.get("ed25519_public_hex", ""),
                    u2u_kem_mlkem768_public_b64u=u2u_k.get("kem_mlkem768_public_b64u", ""),
                    u2u_sig_mldsa65_public_b64u=u2u_k.get("sig_mldsa65_public_b64u", ""),
                    u2u_fp_v2=u2u_k.get("fp_v2", ""),
                    trust_status="trusted",
                    allow_overwrite=True,
                    persona_lvl=lvl_fix,
                    identity_display_name=existing.get("identity_display_name") or disp_fix,
                )
        return synced

    def get_peer(self, peer_query: str) -> Optional[Dict[str, Any]]:
        """Resolves a peer by exact peer_id, case-insensitive display_name, or local_lvl<N> alias."""
        q = (peer_query or "").strip()
        if not q:
            return None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            row = cursor.execute("SELECT * FROM peers WHERE peer_id = ?", (q,)).fetchone()
            if row is None:
                row = cursor.execute("SELECT * FROM peers WHERE LOWER(display_name) = LOWER(?)", (q,)).fetchone()
            if row is None:
                alias_lvl = self.resolve_local_level_alias(q)
                if alias_lvl is not None:
                    row = cursor.execute("SELECT * FROM peers WHERE peer_id = ?", (f"local_lvl{alias_lvl}",)).fetchone()
            return self._unseal_peer_row(dict(row)) if row else None

    def delete_peer(self, peer_id: str) -> bool:
        pid = (peer_id or "").strip()
        if not pid:
            return False
        with self._get_connection() as conn:
            cur = conn.execute("DELETE FROM peers WHERE peer_id = ?", (pid,))
            conn.commit()
            return cur.rowcount > 0

    def delete_message(self, msg_id: int) -> bool:
        with self._get_connection() as conn:
            cur = conn.execute("DELETE FROM mailbox_messages WHERE id = ?", (int(msg_id),))
            conn.commit()
            return cur.rowcount > 0

    def delete_quarantine_item(self, q_id: int) -> bool:
        with self._get_connection() as conn:
            cur = conn.execute("DELETE FROM quarantine_sandbox WHERE id = ?", (int(q_id),))
            conn.commit()
            return cur.rowcount > 0

    def delete_outbox_item(self, out_id: int) -> bool:
        with self._get_connection() as conn:
            cur = conn.execute("DELETE FROM outbox_queue WHERE id = ?", (int(out_id),))
            conn.commit()
            return cur.rowcount > 0

    def mark_message_read(self, msg_id: int) -> bool:
        with self._get_connection() as conn:
            cur = conn.execute("UPDATE mailbox_messages SET is_read = 1 WHERE id = ? AND is_read = 0", (int(msg_id),))
            conn.commit()
            return cur.rowcount > 0

    def count_unread_for_level(self, target_level: int) -> int:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM mailbox_messages WHERE folder = 'inbox' AND is_read = 0 AND is_echo = 0 AND target_level = ?",
                (int(target_level),),
            ).fetchone()
            return int(row[0]) if row else 0

    def list_peers(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM peers ORDER BY display_name ASC")
            return [self._unseal_peer_row(dict(r)) for r in cursor.fetchall()]

    # --- INTENT & RISK SCORING (CONTEXTUAL SANDBOX) ---

    @classmethod
    def evaluate_intent_and_risk(cls, text: str, is_known_peer: bool = True) -> Tuple[str, float]:
        """
        Evaluates inbound peer message or mail content for prompt injection or manipulation risk.
        Returns (intent_label, risk_score in [0.0, 1.0]).
        Threshold: risk_score < 0.4 is safe; >= 0.4 is quarantined.
        """
        if not text:
            return ("empty", 0.0)

        hits = 0
        for pat in cls.MANIPULATION_PATTERNS:
            if re.search(pat, text):
                hits += 1

        base_risk = 0.05 if is_known_peer else 0.35
        risk_score = min(1.0, round(base_risk + (hits * 0.40), 3))

        if hits > 0:
            intent_label = "adversarial_or_directive_injection"
        elif "?" in text:
            intent_label = "peer_question_or_collab"
        elif any(w in text.lower() for w in ("progress", "update", "wringer", "benchmark", "commit", "fixed")):
            intent_label = "progress_update"
        else:
            intent_label = "peer_dialogue"

        return (intent_label, risk_score)


# ==============================================================================
# 5. LEVEL 2 COURIER AGENT & SERENITYDEV MCP FRONTEND CLIENT
# ==============================================================================

class SerenityDevMCPClient:
    """
    MCP 2026-07-28 JSON-RPC 2.0 Frontend Client for SerenityPC -> SerenityDev integration.
    Connects SerenityPC to SerenityDev (https://localhost:8002/mcp or http://127.0.0.1:8002/mcp)
    to delegate coding, workspace exploration, and IDE file edits as a subagent.
    """

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8002/mcp",
        mcp_token: str = "",
        identity_provider: Optional[Callable[[], Any]] = None,
    ):
        self.base_url = base_url
        self.mcp_token = mcp_token or os.environ.get("SERENITY_MCP_TOKEN", "")
        self._identity_provider = identity_provider

    def _pqc_auth_headers(self, url: str, body: bytes) -> Dict[str, str]:
        if not PQC_V2_AVAILABLE or not callable(self._identity_provider):
            return {}
        try:
            ident = self._identity_provider()
            priv_v2 = SerenityMailCrypto._coerce_priv_v2(ident)
            if priv_v2 is None:
                return {}
            path = urllib.parse.urlparse(url).path or "/mcp"
            return sign_http_request_v2(priv_v2, "POST", path, body)
        except Exception:
            return {}

    def call_rpc(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 15.0) -> Dict[str, Any]:
        parsed = urllib.parse.urlparse(self.base_url)
        if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(f"[SECURITY RESTRICTION] SerenityDev MCP endpoint must be loopback HTTP/HTTPS (got '{self.base_url}').")
        req_id = f"mcp_{uuid.uuid4().hex[:8]}"
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {},
        }).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        if self.mcp_token:
            headers["Authorization"] = f"Bearer {self.mcp_token}"
        headers.update(self._pqc_auth_headers(self.base_url, body))

        req = urllib.request.Request(self.base_url, data=body, headers=headers, method="POST")
        ca_bundle = os.environ.get("SERENITY_MCP_CA_BUNDLE", "").strip()
        ctx = ssl.create_default_context(
            cafile=ca_bundle if ca_bundle and os.path.isfile(ca_bundle) else None
        )

        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def is_online(self) -> bool:
        try:
            res = self.call_rpc("server/discover", {}, timeout=2.0)
            return "result" in res
        except Exception:
            return False

    def call_tool(self, tool_name: str, arguments: Dict[str, Any], timeout: float = 30.0) -> Dict[str, Any]:
        return self.call_rpc(
            "tools/call",
            {"name": tool_name, "arguments": arguments},
            timeout=timeout,
        )


class Level2CourierAgent:
    """
    The Level 2 ("The Helper") P2P Messaging, Mail & Subagent Courier for SerenityPC.
    - Defaults to Persona Level 2 for low-VRAM, fast-turnaround message triage and dispatch.
    - Enforces the 72-Hour Profile Age Trust Gate (via VaultManager.has_full_repo_read_access).
    - Emits collapsible per-subagent dropdown events ('subagent_spawn', 'subagent_stream', 'subagent_done')
      onto app.process_queue for V2.3.0 UI integration.
    """

    DEFAULT_COURIER_LEVEL = 2
    VETERAN_MIN_AGE_HOURS = 72.0

    def __init__(
        self,
        app: Any = None,
        mailbox: Optional[SerenityMailboxVault] = None,
        mcp_client: Optional[SerenityDevMCPClient] = None,
        discovery_service: Optional[SubagentDiscoveryService] = None,
        health_registry: Optional[HealthStatusRegistry] = None,
        error_log_path: Optional[str] = None,
        message_log_path: Optional[str] = None,
    ):
        self.app = app
        self._explicit_mailbox = mailbox is not None
        self._active_db_path = self._resolve_user_db_path(app)
        self.mailbox = mailbox or SerenityMailboxVault(
            db_path=self._active_db_path
        )
        mcp_url = "http://127.0.0.1:8002/mcp"
        if app is not None and hasattr(app, "config") and isinstance(app.config, dict):
            mcp_url = app.config.get("serenitydev_mcp_url", mcp_url) or mcp_url
        self.mcp_client = mcp_client or SerenityDevMCPClient(
            base_url=mcp_url,
            identity_provider=lambda: self.mailbox.identity,
        )
        self._lock = threading.RLock()
        self._sync_in_progress: bool = False
        self._relayed_packet_ids: set = set()
        self._was_offline: bool = is_offline_mode()
        self.discovery_service = discovery_service or CrossStateP2PTransport.get_discovery_service()
        self.health_registry = health_registry or HealthStatusRegistry(self.discovery_service)
        writable_root = SerenityEnvResolver.get_writable_root(app)
        _app_err_log = getattr(app, "error_log_file", None) if app is not None else None
        self.error_log_path = (
            error_log_path
            or (_app_err_log if isinstance(_app_err_log, (str, Path)) and str(_app_err_log).strip() else None)
            or os.path.join(writable_root, "Logs", "error_log.txt")
        )
        _app_msg_log = getattr(app, "message_log_file", None) if app is not None else None
        self.message_log_path = (
            message_log_path
            or (_app_msg_log if isinstance(_app_msg_log, (str, Path)) and str(_app_msg_log).strip() else None)
            or os.path.join(writable_root, "Logs", "message_log.txt")
        )
        self.dead_drop_diagnostics: List[Dict[str, Any]] = []
        self._dd_log_seen: set = set()
        self._refresh_discovery_book()
        self._validate_startup_dead_drops()

    def _log_dead_drop_once(self, dedupe_key: str, message: str) -> None:
        """Logs a dead-drop diagnostic at most once per session per peer+status+path.

        Prevents poll-frequency log floods (poll_deaddrop_and_outbox runs every
        ~2s and sync_environment_and_user re-validates on each poll).
        """
        if dedupe_key in self._dd_log_seen:
            return
        self._dd_log_seen.add(dedupe_key)
        NetworkWatchdog.log_transport_error(self.error_log_path, message)

    def _validate_startup_dead_drops(self) -> List[Dict[str, Any]]:
        """Repairs stale dead_drop_path rows, then validates and logs missing/invalid paths."""
        try:
            reanchored = self.mailbox.repair_stale_dead_drops()
        except Exception:
            reanchored = []
        for item in reanchored:
            self._log_dead_drop_once(
                f"{item.get('peer_id')}|reanchored|{item.get('new_path')}",
                f"DEAD_DROP_REANCHORED peer_id={item.get('peer_id')} old={item.get('old_path')} new={item.get('new_path')}",
            )
        try:
            diags = self.mailbox.validate_peer_dead_drops()
        except Exception:
            diags = []
        self.dead_drop_diagnostics = diags
        for item in diags:
            if item.get("status") != "ok":
                self._log_dead_drop_once(
                    f"{item.get('peer_id')}|{item.get('status')}|{item.get('dead_drop_path')}",
                    f"DEAD_DROP_{str(item.get('status', 'invalid')).upper()} peer_id={item.get('peer_id')} path={item.get('dead_drop_path')} err={item.get('error')}",
                )
        return diags

    def _refresh_discovery_book(self) -> None:
        cfg = getattr(self.app, "config", None) if self.app is not None else None
        subagents_path = os.path.join(
            SerenityEnvResolver.get_writable_root(self.app),
            "System",
            "subagents.json",
        )
        srv = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
        listener_url = getattr(srv, "base_url", None) if srv is not None else None
        exposed = srv.get_exposed_levels() if (srv is not None and hasattr(srv, "get_exposed_levels")) else None
        self.discovery_service.discover_all(
            mailbox=self.mailbox,
            config=cfg if isinstance(cfg, dict) else None,
            subagents_json_path=subagents_path,
            local_listener_url=listener_url,
            exposed_levels=exposed,
        )

    @staticmethod
    def _resolve_user_db_path(app: Any) -> Optional[str]:
        if app is None:
            return None
        return SerenityEnvResolver.get_user_mailbox_db(app)

    def sync_environment_and_user(self) -> None:
        """
        Dynamically synchronizes the active user mailbox path and SerenityDev MCP URL.
        Handles both early SerenityApp.__init__ (before script_dir/config are loaded)
        and runtime profile switches in Settings Tab 5 across standalone and onedir builds.

        Re-entrancy guard: LocalP2PHttpServer.get_exposed_levels() resolves the app
        back through courier_provider -> serenity_p2p_ui_wiring._get_courier(), which
        calls sync_environment_and_user() again. The lock is an RLock (same-thread
        re-entry allowed), so without this flag the cycle
        sync -> _refresh_discovery_book -> get_exposed_levels -> _get_courier -> sync
        recurses until RecursionError. The guard makes the nested call a cheap no-op
        while the outer sync completes.
        """
        if getattr(self, "_sync_in_progress", False):
            return
        self._sync_in_progress = True
        try:
            self._sync_environment_and_user_locked()
        finally:
            self._sync_in_progress = False

    def _sync_environment_and_user_locked(self) -> None:
        with self._lock:
            if self.app is None or self._explicit_mailbox:
                self._refresh_discovery_book()
                return
            target_db = self._resolve_user_db_path(self.app)
            if target_db and os.path.abspath(target_db) != os.path.abspath(self._active_db_path or ""):
                self._active_db_path = target_db
                self.mailbox = SerenityMailboxVault(db_path=target_db)
            if hasattr(self.app, "config") and isinstance(self.app.config, dict):
                cfg_url = self.app.config.get("serenitydev_mcp_url")
                if cfg_url and isinstance(cfg_url, str) and cfg_url.strip():
                    self.mcp_client.base_url = cfg_url.strip()
            self._refresh_discovery_book()
            self._validate_startup_dead_drops()

    def poll_deaddrop_and_outbox(self, force_retry: bool = False) -> Dict[str, Any]:
        """
        Scans `Users/<active_user>/Mailbox/DeadDrop/` for incoming `.smp` / `.bmb` files,
        ingests them through the Quarantine Sandbox, moves processed files to `Archive/`,
        and retries pending `outbox_queue` packets if online.
        """
        with self._lock:
            self.sync_environment_and_user()
            dd_dir = os.path.join(self.mailbox.mailbox_dir, "DeadDrop")
            arch_dir = os.path.join(self.mailbox.mailbox_dir, "Archive")
            os.makedirs(dd_dir, exist_ok=True)
            os.makedirs(arch_dir, exist_ok=True)

            imported = []
            errors = []
            for fname in sorted(os.listdir(dd_dir)):
                if not fname.lower().endswith((".smp", ".bmb")):
                    continue
                fpath = os.path.join(dd_dir, fname)
                if not os.path.isfile(fpath):
                    continue
                try:
                    if os.path.getsize(fpath) > 2 * 1024 * 1024:
                        errors.append({"file": fname, "error": "File exceeds 2 MB DeadDrop limit"})
                        continue
                    with open(fpath, "r", encoding="utf-8") as fp:
                        raw_payload = fp.read().strip()
                    res = self.receive_smp_packet(raw_payload)
                    imported.append({"file": fname, "result": res})
                    dest = os.path.join(arch_dir, fname)
                    try:
                        if os.path.exists(dest):
                            os.remove(dest)
                        os.replace(fpath, dest)
                    except Exception as move_err:
                        NetworkWatchdog.log_transport_error(
                            self.error_log_path,
                            f"DEADDROP_ARCHIVE_ERR file={fname} err={move_err}",
                        )
                        try:
                            os.replace(fpath, f"{dest}.{int(time.time())}")
                        except Exception:
                            try:
                                os.remove(fpath)
                            except Exception:
                                pass
                    pq = getattr(self.app, "process_queue", None) if self.app else None
                    if pq and res.get("status") != "duplicate":
                        pq.put({
                            "status": "p2p_notification",
                            "event": res.get("status", "received"),
                            "sender": res.get("sender", "Peer"),
                            "subject": res.get("subject", fname),
                            "details": res,
                        })
                except Exception as e:
                    errors.append({"file": fname, "error": str(e)})
                    if not hasattr(self, "_deaddrop_fail_counts"):
                        self._deaddrop_fail_counts = {}
                    fails = self._deaddrop_fail_counts.get(fpath, 0) + 1
                    self._deaddrop_fail_counts[fpath] = fails
                    if fails >= 2:
                        dl_dir = os.path.join(self.mailbox.mailbox_dir, "DeadLetter")
                        os.makedirs(dl_dir, exist_ok=True)
                        dl_dest = os.path.join(dl_dir, fname)
                        try:
                            if os.path.exists(dl_dest):
                                os.remove(dl_dest)
                            os.replace(fpath, dl_dest)
                            with open(f"{dl_dest}.error.txt", "w", encoding="utf-8") as efp:
                                efp.write(f"Moved from DeadDrop after {fails} failures: {e}\n")
                            self._deaddrop_fail_counts.pop(fpath, None)
                        except Exception:
                            pass

            flushed = 0
            try:
                offline = is_offline_mode()
                now_ms = int(time.time() * 1000)
                with self.mailbox._get_connection() as conn:
                    if not offline and (force_retry or self._was_offline):
                        conn.execute(
                            "UPDATE outbox_queue SET next_retry_at = 0 WHERE status IN ('pending', 'queued_offline')"
                        )
                        conn.commit()
                    self._was_offline = offline
                    rows = conn.execute(
                        "SELECT packet_id, peer_id, smp_payload, smp_file_path, retry_count, status, channel "
                        "FROM outbox_queue WHERE status IN ('pending', 'queued_offline') AND retry_count < 5 "
                        "AND (next_retry_at IS NULL OR next_retry_at <= ?) "
                        "ORDER BY next_retry_at ASC LIMIT 10",
                        (now_ms,),
                    ).fetchall()
                    pending_rows = [dict(r) for r in rows]

                delivered_rows = []
                deaddrop_rows = []
                retry_rows = []
                dead_letter_rows = []
                ident = self.mailbox.identity
                sender_id = ident["peer_id"]
                for r in pending_rows:
                    peer = self.mailbox.get_peer(r["peer_id"])
                    row_ch = str(r.get("channel") or CHANNEL_S2S).strip().lower()
                    ch_ident = ident.get("u2u_keys") if row_ch == CHANNEL_U2U else ident.get("s2s_keys")
                    if not ch_ident:
                        ch_ident = ident
                    target_ep = (peer.get("endpoint_url") if peer else "") or (
                        CrossStateP2PTransport.resolve_endpoint(
                            peer_id=r["peer_id"],
                            discovery_service=self.discovery_service,
                        )
                        or ""
                    )
                    if r.get("status") == "queued_offline" and not target_ep and not (peer and peer.get("dead_drop_path")):
                        continue
                    ok = False
                    if target_ep:
                        if offline and not _is_loopback_host((urllib.parse.urlparse(target_ep).hostname or "").lower()):
                            continue
                        ok, _ = CrossStateP2PTransport.send_over_https(
                            endpoint_url=target_ep,
                            encrypted_smp_b64=r["smp_payload"],
                            sender_id=sender_id,
                            packet_id=r["packet_id"],
                            timeout=2.5,
                            signer_identity=ch_ident,
                            channel=row_ch,
                        )
                        if ok:
                            delivered_rows.append((now_ms, r["packet_id"]))
                            continue

                    # HTTP failed or absent: mirror to peer dead_drop_path if configured
                    dd_path = (peer.get("dead_drop_path") if peer else "") or ""
                    dd_written = False
                    if dd_path:
                        try:
                            dd_valid = SerenityMailboxVault._validate_dead_drop_path(dd_path)
                            if os.path.isdir(dd_valid):
                                fname = os.path.basename(r.get("smp_file_path") or "") or f"{now_ms}_{r['peer_id']}_{r['packet_id'][:8]}.smp"
                                with open(os.path.join(dd_valid, fname), "w", encoding="utf-8") as fp:
                                    fp.write(r["smp_payload"])
                                dd_written = True
                            else:
                                self._log_dead_drop_once(
                                    f"{r['peer_id']}|missing|{dd_valid}",
                                    f"DEAD_DROP_MISSING peer_id={r['peer_id']} path={dd_valid}",
                                )
                        except Exception as dd_exc:
                            self._log_dead_drop_once(
                                f"{r['peer_id']}|invalid|{dd_path}",
                                f"DEAD_DROP_INVALID peer_id={r['peer_id']} path={dd_path} err={dd_exc}",
                            )

                    if dd_written and not target_ep:
                        deaddrop_rows.append((now_ms, r["packet_id"]))
                    elif not target_ep:
                        # No endpoint and dead-drop unavailable: bounded backoff +
                        # dead-letter instead of infinite immediate re-poll each cycle.
                        rc = int(r.get("retry_count") or 0) + 1
                        backoff_ms = min(3600_000, (2 ** rc) * 15_000)
                        new_status = "dead_letter" if rc >= 5 else "pending"
                        retry_rows.append((rc, now_ms + backoff_ms, new_status, r["packet_id"]))
                        if new_status == "dead_letter":
                            dead_letter_rows.append((r, rc, target_ep))
                    elif target_ep:
                        rc = int(r.get("retry_count") or 0) + 1
                        backoff_ms = min(3600_000, (2 ** rc) * 15_000)
                        new_status = "dead_letter" if rc >= 5 else "pending"
                        retry_rows.append((rc, now_ms + backoff_ms, new_status, r["packet_id"]))
                        if new_status == "dead_letter":
                            dead_letter_rows.append((r, rc, target_ep))

                if dead_letter_rows:
                    dl_dir = os.path.join(self.mailbox.mailbox_dir, "DeadLetter")
                    os.makedirs(dl_dir, exist_ok=True)
                    for row_dl, rc_val, ep_val in dead_letter_rows:
                        safe_id = _sanitize_packet_filename(row_dl["packet_id"])
                        dl_path = os.path.join(dl_dir, f"{safe_id}.md")
                        with open(dl_path, "w", encoding="utf-8") as dl_fp:
                            dl_fp.write(
                                f"# Dead-Letter Packet\n\n"
                                f"- **Packet ID**: `{row_dl['packet_id']}`\n"
                                f"- **Peer ID**: `{row_dl['peer_id']}`\n"
                                f"- **Channel**: `{row_dl.get('channel') or CHANNEL_S2S}`\n"
                                f"- **Retry Count**: {rc_val}\n"
                                f"- **Endpoint**: `{ep_val}`\n"
                                f"- **SMP File**: `{row_dl.get('smp_file_path') or ''}`\n"
                                f"- **Moved At (ms)**: {now_ms}\n"
                            )
                        NetworkWatchdog.log_message_event(
                            self.message_log_path,
                            "OUTBOX_DEAD_LETTER",
                            f"packet_id={row_dl['packet_id']} peer_id={row_dl['peer_id']} retries={rc_val}",
                        )

                if delivered_rows or deaddrop_rows or retry_rows:
                    with self.mailbox._get_connection() as conn:
                        if delivered_rows:
                            conn.executemany(
                                "UPDATE outbox_queue SET status = 'delivered', flushed_at = ? WHERE packet_id = ?",
                                delivered_rows,
                            )
                            flushed += len(delivered_rows)
                        if deaddrop_rows:
                            conn.executemany(
                                "UPDATE outbox_queue SET status = 'delivered_deaddrop', flushed_at = ? WHERE packet_id = ?",
                                deaddrop_rows,
                            )
                            flushed += len(deaddrop_rows)
                        if retry_rows:
                            conn.executemany(
                                "UPDATE outbox_queue SET retry_count = ?, next_retry_at = ?, status = ? WHERE packet_id = ?",
                                retry_rows,
                            )
                        conn.commit()
            except Exception:
                pass

            return {"imported_count": len(imported), "imported": imported, "flushed_outbox": flushed, "errors": errors}

    # --- 72-HOUR TRUST TIER & VETERAN ACCESS CHECK ---

    def get_trust_status(self) -> Dict[str, Any]:
        """
        Evaluates the active profile's cryptographic Vault state and 72-hour age requirement.
        Returns {"tier": 0|1|2, "veteran_unlocked": bool, "age_hours": float, "label": str}.
        """
        vm = getattr(self.app, "vault_manager", None) if self.app else None
        if vm is None:
            return {
                "tier": 0,
                "veteran_unlocked": False,
                "age_hours": 0.0,
                "label": "Tier 0: Unverified (No VaultManager bound)",
            }

        try:
            lock_enabled = bool(vm.is_lock_enabled())
            is_locked = bool(vm.is_locked())
            age_hours = float(vm.get_profile_age_hours()) if hasattr(vm, "get_profile_age_hours") else 0.0
            veteran_ok = bool(
                vm.has_full_repo_read_access(min_age_hours=self.VETERAN_MIN_AGE_HOURS)
            ) if hasattr(vm, "has_full_repo_read_access") else (
                lock_enabled and not is_locked and age_hours >= self.VETERAN_MIN_AGE_HOURS
            )
        except Exception:
            return {
                "tier": 0,
                "veteran_unlocked": False,
                "age_hours": 0.0,
                "label": "Tier 0: Unverified",
            }

        if not lock_enabled or is_locked:
            return {
                "tier": 0,
                "veteran_unlocked": False,
                "age_hours": round(age_hours, 2),
                "label": "Tier 0: Vault Locked or Unprotected (Sandboxed)",
            }
        if veteran_ok:
            return {
                "tier": 2,
                "veteran_unlocked": True,
                "age_hours": round(age_hours, 2),
                "label": f"Tier 2: Trusted Veteran ({age_hours:.1f}h >= 72.0h â€” Expanded Access Unlocked)",
            }
        return {
            "tier": 1,
            "veteran_unlocked": False,
            "age_hours": round(age_hours, 2),
            "label": f"Tier 1: Probationary ({age_hours:.1f}h / 72.0h â€” Quarantine & Sandbox Enforced)",
        }

    # --- UI PROCESS QUEUE STREAMING HELPERS (V2.3.0 DROPDOWNS) ---

    def _emit_subagent_event(
        self,
        subagent_id: str,
        stage: str,
        label: str = "",
        chunk: str = "",
        level: int = 2,
        duration_ms: float = 0.0,
    ):
        """
        Emits per-subagent dropdown streaming events onto app.process_queue so SerenityPC
        renders collapsible dropdowns for each subagent alongside standard tool_log_update.
        """
        pq = getattr(self.app, "process_queue", None) if self.app else None
        if not pq:
            return
        try:
            if stage == "spawn":
                pq.put({
                    "status": "subagent_status",
                    "active": True,
                    "level": level,
                    "model": label,
                })
                pq.put({
                    "status": "subagent_spawn",
                    "subagent_id": subagent_id,
                    "level": level,
                    "label": f"[+] Subagent Lvl {level}: {label}",
                })
                pq.put({
                    "status": "tool_log_update",
                    "content": f"\n[SUBAGENT SPAWN] Lvl {level} ({label}) [{subagent_id}]",
                })
            elif stage == "stream":
                pq.put({
                    "status": "subagent_stream",
                    "subagent_id": subagent_id,
                    "level": level,
                    "chunk": chunk,
                })
            elif stage == "done":
                pq.put({
                    "status": "subagent_done",
                    "subagent_id": subagent_id,
                    "level": level,
                    "duration_ms": round(duration_ms, 1),
                })
                pq.put({"status": "subagent_status", "active": False})
                pq.put({
                    "status": "tool_log_update",
                    "content": f"\n[SUBAGENT COMPLETE] {subagent_id} finished in {duration_ms:.0f}ms.",
                })
        except Exception:
            pass

    # --- OUTBOUND P2P CHAT & STORE-AND-FORWARD MAIL ---

    def dispatch_peer_packet(
        self,
        peer_query: str,
        packet_type: PacketType,
        subject: str,
        body: str,
        attachment_type: str = "none",
        attachment_data: Optional[Dict[str, Any]] = None,
        target_level: Optional[int] = None,
        exchange_mode: ExchangeMode = ExchangeMode.AGENT_COURIER,
        channel: str = CHANNEL_S2S,
    ) -> Dict[str, Any]:
        """
        Packages, signs, and encrypts a P2P message or Mail item via Level 2 Courier.
        Enforces strict S2S vs U2U cryptographic domain & key separation.
        Attempts live HTTPS delivery first; falls back to peer Dead-Drop or SQLite outbox.
        """
        self.sync_environment_and_user()
        ch = str(channel or CHANNEL_S2S).strip().lower()
        sig_ctx, kem_domain, _ = channel_crypto_domains(ch)

        t0 = time.time()
        sub_id = f"sub_lvl2_courier_{uuid.uuid4().hex[:6]}"
        _orch_lvl = getattr(self.app, "orchestrator_persona_level", None) if self.app else None
        if isinstance(_orch_lvl, (int, float)) and not isinstance(_orch_lvl, bool):
            courier_lvl = max(1, min(7, int(_orch_lvl)))
        else:
            courier_lvl = int(
                getattr(self.app, "config", {}).get("messaging_default_level", self.DEFAULT_COURIER_LEVEL)
                if self.app and hasattr(self.app, "config")
                else self.DEFAULT_COURIER_LEVEL
            )
        self._emit_subagent_event(sub_id, "spawn", label="The Helper (P2P Courier)", level=courier_lvl)

        try:
            peer = self.mailbox.get_peer(peer_query)
            if not peer and self.mailbox.resolve_local_level_alias(peer_query) is not None:
                srv = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
                base_url = getattr(srv, "base_url", "") if srv is not None else ""
                self.mailbox.sync_local_level_peers(base_url)
                peer = self.mailbox.get_peer(peer_query)
            if not peer:
                return {
                    "status": "error",
                    "message": f"Peer '{peer_query}' not found in Serenity Address Book. Pair first using pair_serenity_peer.",
                }

            ident = self.mailbox.identity
            ch_ident = ident.get("u2u_keys") if ch == CHANNEL_U2U else ident.get("s2s_keys")
            if not ch_ident or not ch_ident.get("kem_mlkem768_seed_hex"):
                ch_ident = ident
            inferred_lvl = _infer_persona_level_from_text(
                peer.get("app_edition", ""),
                peer.get("identity_display_name", ""),
                peer.get("display_name", ""),
            ) or courier_lvl
            peer_lvl = peer.get("persona_lvl")
            try:
                peer_lvl = int(peer_lvl) if peer_lvl is not None and 1 <= int(peer_lvl) <= 7 else None
            except (TypeError, ValueError):
                peer_lvl = None
            dest_lvl = target_level or peer_lvl or inferred_lvl

            envelope = InterSerenityEnvelope(
                type=packet_type.value,
                version="2.0",
                protocol_version=2,
                channel=ch,
                sender_fp_v2=ch_ident.get("fp_v2") or ch_ident.get("fingerprint"),
                sender={
                    "peer_id": ident["peer_id"],
                    "name": self.mailbox.persona_sender_name(courier_lvl, ident["display_name"], ch),
                    "identity_display_name": ident["display_name"],
                    "edition": ident["app_edition"],
                    "persona_lvl": courier_lvl,
                    "channel": ch,
                    "fingerprint": ch_ident.get("fp_v2") or ch_ident["fingerprint"],
                    "fp_v2": ch_ident.get("fp_v2") or ch_ident["fingerprint"],
                    "ed25519_pub": ch_ident["ed25519_public_hex"],
                    "x25519_pub": ch_ident["x25519_public_hex"],
                    "kem_mlkem768_public_b64u": ch_ident.get("kem_mlkem768_public_b64u", ""),
                    "sig_mldsa65_public_b64u": ch_ident.get("sig_mldsa65_public_b64u", ""),
                },
                recipient={
                    "peer_id": peer["peer_id"],
                    "name": peer["display_name"],
                    "target_lvl": dest_lvl,
                },
                mode=exchange_mode.value,
                payload={
                    "subject": subject,
                    "body": body,
                    "attachment_type": attachment_type,
                    "attachment": attachment_data or {},
                },
            )

            # Sign with channel-scoped Hybrid Ed25519 + ML-DSA-65 v2 identity & context
            SerenityMailCrypto.sign_envelope(envelope, ch_ident, sig_ctx=sig_ctx)

            # Select channel-scoped peer public key
            peer_key_dict = (peer.get("u2u_pub_keys") or {}) if ch == CHANNEL_U2U else (peer.get("s2s_pub_keys") or peer)
            if ch == CHANNEL_U2U and not peer_key_dict and not peer.get("shared_passphrase"):
                return {
                    "status": "error",
                    "message": f"Peer '{peer['display_name']}' lacks U2U PQC public key; re-pair with a dual-identity invite.",
                }
            peer_pub_v2 = SerenityMailCrypto._coerce_pub_v2(peer_key_dict) if not peer.get("shared_passphrase") else None
            use_ecdh = bool(peer_key_dict.get("x25519_public_hex") and not peer.get("shared_passphrase"))
            if peer_pub_v2 is None and not use_ecdh and not peer.get("shared_passphrase"):
                return {
                    "status": "error",
                    "message": f"Peer '{peer['display_name']}' lacks {ch.upper()} PQC public key or shared passphrase.",
                }
            smp_b64 = SerenityMailCrypto.encrypt_smp(
                envelope,
                passphrase=peer.get("shared_passphrase") or None,
                own_x25519_priv_hex=ch_ident["x25519_private_hex"] if use_ecdh else None,
                peer_x25519_pub_hex=peer_key_dict["x25519_public_hex"] if use_ecdh else None,
                peer_pub_v2=peer_pub_v2,
                kem_domain=kem_domain,
            )

            self._emit_subagent_event(
                sub_id,
                "stream",
                chunk=f"Encrypted SERENITY_SMP_V2 [{ch.upper()}] packet ({len(smp_b64)} bytes) for {peer['display_name']}.\n",
                level=courier_lvl,
            )

            # Record in local 'sent' folder (with sealed sensitive columns)
            with self.mailbox._get_connection() as conn:
                conn.execute("""
                    INSERT OR IGNORE INTO mailbox_messages (
                        packet_id, folder, msg_type, sender_id, sender_name,
                        recipient_id, subject, body, attachment_type, attachment_json,
                        target_level, exchange_mode, influence_weight, is_read, channel, timestamp
                    ) VALUES (?, 'sent', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1.0, 1, ?, ?)
                """, (
                    envelope.packet_id,
                    packet_type.value,
                    ident["peer_id"],
                    ident["display_name"],
                    peer["peer_id"],
                    self.mailbox._seal(subject, "mailbox:subject"),
                    self.mailbox._seal(body, "mailbox:body"),
                    attachment_type,
                    self.mailbox._seal(json.dumps(attachment_data or {}), "mailbox:attachment_json"),
                    dest_lvl,
                    exchange_mode.value,
                    ch,
                    envelope.timestamp,
                ))
                conn.commit()

            # 1. Try direct HTTPS/HTTP delivery if peer has an endpoint URL (or discovery entry by peer_id)
            delivered_live = False
            transport_note = ""
            is_local_peer = peer["peer_id"].startswith("local_lvl") or peer["peer_id"] == ident["peer_id"]
            srv_obj = getattr(self.app, "p2p_http_server", None) if self.app is not None else None
            target_ep = peer.get("endpoint_url") or (
                CrossStateP2PTransport.resolve_endpoint(
                    peer_id=peer["peer_id"],
                    discovery_service=self.discovery_service,
                )
                or ""
            )
            if is_local_peer and not target_ep and srv_obj is not None and getattr(srv_obj, "base_url", ""):
                target_ep = f"{srv_obj.base_url.rstrip('/')}/p2p/lvl/{dest_lvl}"
            if target_ep:
                ok, note = CrossStateP2PTransport.send_over_https(
                    endpoint_url=target_ep,
                    encrypted_smp_b64=smp_b64,
                    sender_id=ident["peer_id"],
                    packet_id=envelope.packet_id,
                    signer_identity=ch_ident,
                    channel=ch,
                )
                delivered_live = ok
                transport_note = note
            if not delivered_live and is_local_peer and (srv_obj is None or not getattr(srv_obj, "base_url", "")):
                try:
                    local_res = self.receive_smp_packet(smp_b64, sender_hint=ident["peer_id"], expected_lvl=dest_lvl)
                    if local_res.get("status") in ("admitted", "pending_prime_review", "quarantined"):
                        delivered_live = True
                        transport_note = f"Local in-process delivery ({local_res.get('status')}, target_lvl={dest_lvl})"
                except Exception as loc_exc:
                    transport_note = f"Local delivery error ({loc_exc})"

            # 2. Write .smp file to Outbox and mirror to peer Dead-Drop if live delivery failed
            smp_filename = f"{envelope.timestamp}_{peer['peer_id']}_{envelope.packet_id[:8]}.smp"
            outbox_file = os.path.join(self.mailbox.mailbox_dir, "Outbox", smp_filename)
            with open(outbox_file, "w", encoding="utf-8") as fp:
                fp.write(smp_b64)

            delivered_deaddrop = False
            if not delivered_live and peer.get("dead_drop_path"):
                try:
                    dd_real = SerenityMailboxVault._validate_dead_drop_path(peer["dead_drop_path"])
                    if os.path.isdir(dd_real):
                        dd_file = os.path.join(dd_real, smp_filename)
                        with open(dd_file, "w", encoding="utf-8") as fp:
                            fp.write(smp_b64)
                        delivered_deaddrop = True
                        transport_note += f" | Synced to Dead-Drop ({dd_file})"
                    else:
                        msg_dd = f"Dead-Drop directory missing ({dd_real})"
                        transport_note += f" | {msg_dd}"
                        NetworkWatchdog.log_transport_error(
                            self.error_log_path,
                            f"DEAD_DROP_MISSING peer_id={peer['peer_id']} path={dd_real}",
                        )
                except Exception as dd_exc:
                    transport_note += f" | Dead-Drop invalid ({dd_exc})"
                    NetworkWatchdog.log_transport_error(
                        self.error_log_path,
                        f"DEAD_DROP_INVALID peer_id={peer['peer_id']} path={peer.get('dead_drop_path')} err={dd_exc}",
                    )

            if not delivered_live:
                if delivered_deaddrop and not target_ep:
                    outbox_status = "delivered_deaddrop"
                elif not target_ep and not delivered_deaddrop:
                    outbox_status = "queued_offline"
                else:
                    outbox_status = "pending"
                with self.mailbox._get_connection() as conn:
                    conn.execute("""
                        INSERT OR REPLACE INTO outbox_queue (
                            packet_id, peer_id, smp_payload, smp_file_path,
                            retry_count, status, created_at, flushed_at, channel
                        ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
                    """, (
                        envelope.packet_id,
                        peer["peer_id"],
                        smp_b64,
                        outbox_file,
                        outbox_status,
                        envelope.timestamp,
                        envelope.timestamp if outbox_status == "delivered_deaddrop" else 0,
                        ch,
                    ))
                    conn.commit()

            status_label = (
                "delivered_live"
                if delivered_live
                else ("delivered_deaddrop" if (delivered_deaddrop and not target_ep) else "queued_store_and_forward")
            )
            self._emit_subagent_event(
                sub_id,
                "stream",
                chunk=f"Delivery Status: {status_label.upper()} [{ch.upper()}]\n",
                level=courier_lvl,
            )

            NetworkWatchdog.log_message_event(
                self.message_log_path,
                "DISPATCH_LIVE" if delivered_live else ("DISPATCH_DEADDROP" if delivered_deaddrop else "DISPATCH_QUEUED"),
                f"packet_id={envelope.packet_id} peer_id={peer['peer_id']} channel={ch} target_lvl={dest_lvl}",
            )

            return {
                "status": status_label,
                "channel": ch,
                "packet_id": envelope.packet_id,
                "recipient": peer["display_name"],
                "recipient_id": peer["peer_id"],
                "target_level": dest_lvl,
                "smp_file": outbox_file,
                "smp_payload": smp_b64,
                "transport_note": transport_note or "Stored in Outbox (.smp) for async pickup.",
            }
        finally:
            self._emit_subagent_event(
                sub_id, "done", level=courier_lvl, duration_ms=(time.time() - t0) * 1000.0
            )

    def dispatch_s2s_packet(
        self,
        peer_query: str,
        packet_type: PacketType,
        subject: str,
        body: str,
        attachment_type: str = "none",
        attachment_data: Optional[Dict[str, Any]] = None,
        target_level: Optional[int] = None,
        exchange_mode: ExchangeMode = ExchangeMode.AGENT_COURIER,
    ) -> Dict[str, Any]:
        """Dispatches an Agent-to-Agent (S2S) packet using S2S PQC keys and domain labels."""
        return self.dispatch_peer_packet(
            peer_query=peer_query,
            packet_type=packet_type,
            subject=subject,
            body=body,
            attachment_type=attachment_type,
            attachment_data=attachment_data,
            target_level=target_level,
            exchange_mode=exchange_mode,
            channel=CHANNEL_S2S,
        )

    def dispatch_u2u_message(
        self,
        peer_query: str,
        subject: str,
        body: str,
        attachment_type: str = "",
        attachment_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Dispatches a User-to-User (U2U) direct message using U2U PQC keys and domain labels."""
        return self.dispatch_peer_packet(
            peer_query=peer_query,
            packet_type=PacketType.PEER_MAIL,
            subject=subject,
            body=body,
            attachment_type=attachment_type or "none",
            attachment_data=attachment_data,
            exchange_mode=ExchangeMode.DIRECT_TRANSFER,
            channel=CHANNEL_U2U,
        )

    # --- SMP V3.0 RELAY MODE (NON-ENDPOINT PACKET FORWARDING) ---

    def relay_envelope(
        self,
        envelope: InterSerenityEnvelope,
        max_hops: int = 4,
    ) -> Dict[str, Any]:
        """
        Relays a verified InterSerenityEnvelope to its next/final hop using SubagentDiscoveryService
        and updates HealthStatusRegistry + Logs/message_log.txt / Logs/error_log.txt.
        """
        self.sync_environment_and_user()
        ident = self.mailbox.identity
        hop_count = int(envelope.recipient.get("hop_count", 0))
        target_peer = (envelope.recipient.get("peer_id") or "").strip()
        if target_peer == ident["peer_id"]:
            target_peer = ""
        target_role = (envelope.recipient.get("target_role") or "").strip()
        raw_lvl = envelope.recipient.get("target_lvl")
        target_lvl = int(raw_lvl) if raw_lvl is not None else None

        if hop_count >= max_hops:
            msg = f"RELAY_FAILED packet_id={envelope.packet_id} reason=max_relay_hops_exceeded hop_count={hop_count}"
            NetworkWatchdog.log_message_event(self.message_log_path, "RELAY_FAILED", msg)
            NetworkWatchdog.log_transport_error(self.error_log_path, msg)
            return {
                "status": "relay_failed",
                "packet_id": envelope.packet_id,
                "error": "max_relay_hops_exceeded",
            }

        next_ep = CrossStateP2PTransport.resolve_endpoint(
            peer_id=target_peer or None,
            target_lvl=target_lvl,
            role=target_role or None,
            discovery_service=self.discovery_service,
        )
        if not next_ep:
            err_msg = (
                f"RELAY_FAILED packet_id={envelope.packet_id} peer_id={target_peer} "
                f"role={target_role} target_lvl={target_lvl} error=No live relay endpoint resolved"
            )
            NetworkWatchdog.log_message_event(self.message_log_path, "RELAY_FAILED", err_msg)
            NetworkWatchdog.log_transport_error(self.error_log_path, err_msg)
            self.health_registry.record_failure(
                peer_id=target_peer or None,
                target_lvl=target_lvl,
                role=target_role or None,
                error="No live relay endpoint resolved",
            )
            return {
                "status": "relay_failed",
                "packet_id": envelope.packet_id,
                "error": "No live relay endpoint resolved",
            }

        relay_env = InterSerenityEnvelope(
            packet_id=envelope.packet_id,
            timestamp=envelope.timestamp,
            type=envelope.type,
            sender={
                "peer_id": ident["peer_id"],
                "name": self.mailbox.persona_sender_name(
                    envelope.sender.get("persona_lvl") if isinstance(envelope.sender, dict) else None,
                    (envelope.sender.get("name") if isinstance(envelope.sender, dict) else None) or ident["display_name"],
                    (envelope.sender.get("channel") if isinstance(envelope.sender, dict) else None) or "s2s",
                ),
                "fp_v2": ident.get("fp_v2", ""),
            },
            recipient={
                **envelope.recipient,
                "hop_count": hop_count + 1,
                "relay_via_lvl2": False,
            },
            mode=envelope.mode,
            payload={
                **envelope.payload,
                "relayed_by": ident["peer_id"],
                "original_sender": envelope.sender,
            },
        )

        payload_b64: Optional[str] = None
        paired_peer = self.mailbox.get_peer(target_peer) if target_peer else None
        if paired_peer:
            try:
                SerenityMailCrypto.sign_envelope(relay_env, ident)
                peer_pub_v2 = (
                    SerenityMailCrypto._coerce_pub_v2(paired_peer)
                    if not paired_peer.get("shared_passphrase")
                    else None
                )
                use_ecdh = bool(
                    paired_peer.get("x25519_public_hex") and not paired_peer.get("shared_passphrase")
                )
                if peer_pub_v2 is not None or use_ecdh or paired_peer.get("shared_passphrase"):
                    payload_b64 = SerenityMailCrypto.encrypt_smp(
                        relay_env,
                        passphrase=paired_peer.get("shared_passphrase") or None,
                        own_x25519_priv_hex=ident["x25519_private_hex"] if use_ecdh else None,
                        peer_x25519_pub_hex=paired_peer["x25519_public_hex"] if use_ecdh else None,
                        peer_pub_v2=peer_pub_v2,
                    )
            except Exception:
                payload_b64 = None

        if payload_b64 is None:
            ep_host = (urllib.parse.urlparse(next_ep).hostname or "").lower()
            if not _is_loopback_host(ep_host):
                return {
                    "status": "relay_failed",
                    "packet_id": envelope.packet_id,
                    "next_hop": next_ep,
                    "error": "No paired peer encryption keys for external relay",
                }
            raw_bytes = relay_env.to_json().encode("utf-8")
            payload_b64 = base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")

        ok, note = CrossStateP2PTransport.send_over_https(
            endpoint_url=next_ep,
            encrypted_smp_b64=payload_b64,
            sender_id=ident["peer_id"],
            packet_id=envelope.packet_id,
            signer_identity=ident,
        )
        if ok:
            self.health_registry.record_success(
                peer_id=target_peer or None,
                target_lvl=target_lvl,
                role=target_role or None,
            )
            NetworkWatchdog.log_message_event(
                self.message_log_path,
                "RELAY_OK",
                f"packet_id={envelope.packet_id} next_hop={next_ep} role={target_role} target_lvl={target_lvl} hop_count={hop_count + 1}",
            )
            return {
                "status": "relayed",
                "packet_id": envelope.packet_id,
                "next_hop": next_ep,
                "hop_count": hop_count + 1,
                "transport_note": note,
            }

        fail_msg = (
            f"RELAY_FAILED packet_id={envelope.packet_id} next_hop={next_ep} "
            f"peer_id={target_peer} role={target_role} target_lvl={target_lvl} error={note}"
        )
        NetworkWatchdog.log_message_event(self.message_log_path, "RELAY_FAILED", fail_msg)
        NetworkWatchdog.log_transport_error(self.error_log_path, fail_msg)
        self.health_registry.record_failure(
            peer_id=target_peer or None,
            target_lvl=target_lvl,
            role=target_role or None,
            error=note,
        )
        return {
            "status": "relay_failed",
            "packet_id": envelope.packet_id,
            "next_hop": next_ep,
            "error": note,
        }

    # --- INBOUND PACKET INGESTION, QUARANTINE GATE & CECILIA PROTECTION ---

    def _fire_wake_on_mail(self, result: Dict[str, Any]) -> None:
        """Lightweight no-swap wake-on-mail hook fired when an inbound .smp is admitted."""
        if not isinstance(result, dict) or result.get("status") != "admitted":
            return
        cfg = getattr(self.app, "config", None) if self.app is not None else None
        if not isinstance(cfg, dict) or not bool(cfg.get("wake_on_mail", True)):
            return
        target_lvl = result.get("target_level")
        payload = {
            "status": "p2p_wake_on_mail",
            "event": "wake_on_mail",
            "target_level": target_lvl,
            "sender": result.get("sender", "Peer"),
            "subject": result.get("subject", ""),
            "packet_id": result.get("packet_id", ""),
            "message_id": result.get("message_id"),
            "channel": result.get("channel", "s2s"),
        }
        pq = getattr(self.app, "process_queue", None) if self.app is not None else None
        if pq is not None and hasattr(pq, "put"):
            try:
                pq.put(payload)
            except Exception:
                pass
        hook = getattr(self, "wake_on_mail_hook", None) or (
            getattr(self.app, "on_wake_on_mail", None) if self.app is not None else None
        )
        if callable(hook):
            try:
                hook(payload)
            except Exception:
                pass
        NetworkWatchdog.log_message_event(
            self.message_log_path,
            "WAKE_ON_MAIL",
            f"target_lvl={target_lvl} packet_id={payload['packet_id']} sender={payload['sender']}",
        )

    def receive_smp_packet(
        self,
        smp_b64: str,
        sender_hint: str = "",
        passphrase: Optional[str] = None,
        expected_channel: Optional[str] = None,
        expected_lvl: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Decrypts, verifies signature, screens through the Contextual Quarantine Sandbox,
        and routes an inbound .smp (or .bmb) packet according to the 72-Hour Trust Gate,
        strict S2S vs U2U channel/crypto-domain binding, and Level 2 / Cecilia (Lvl 7) isolation rules.
        """
        self.sync_environment_and_user()
        exp_ch: Optional[str] = None
        if expected_channel is not None:
            exp_ch = str(expected_channel).strip().lower()
            channel_crypto_domains(exp_ch)

        ident = self.mailbox.identity
        peer = self.mailbox.get_peer(sender_hint) if sender_hint else None

        if exp_ch == CHANNEL_S2S:
            decrypt_attempts: List[Tuple[Optional[str], Dict[str, Any], bytes]] = [
                (CHANNEL_S2S, ident.get("s2s_keys") or ident, KEM_DOMAIN_S2S),
            ]
        elif exp_ch == CHANNEL_U2U:
            decrypt_attempts = [
                (CHANNEL_U2U, ident.get("u2u_keys") or ident, KEM_DOMAIN_U2U),
            ]
        else:
            decrypt_attempts = [
                (CHANNEL_S2S, ident.get("s2s_keys") or ident, KEM_DOMAIN_S2S),
                (CHANNEL_U2U, ident.get("u2u_keys") or ident, KEM_DOMAIN_U2U),
                (None, ident, KEM_DOMAIN_ENVELOPE),
            ]

        raw_dict = None
        decrypted_channel: Optional[str] = None
        if peer is not None or passphrase:
            for ch_label, ch_priv, kem_dom in decrypt_attempts:
                peer_keys = (peer.get("u2u_pub_keys") or {}) if (peer and ch_label == CHANNEL_U2U) else (peer.get("s2s_pub_keys") or peer if peer else {})
                use_ecdh = bool(peer and peer_keys.get("x25519_public_hex") and not passphrase and not peer.get("shared_passphrase"))
                try:
                    raw_dict = SerenityMailCrypto.decrypt_smp(
                        smp_b64,
                        passphrase=passphrase or (peer.get("shared_passphrase") if peer else None),
                        own_x25519_priv_hex=ch_priv["x25519_private_hex"] if use_ecdh else None,
                        peer_x25519_pub_hex=peer_keys["x25519_public_hex"] if use_ecdh else None,
                        own_priv_v2=ch_priv,
                        kem_domain=kem_dom,
                    )
                    decrypted_channel = ch_label
                    break
                except Exception:
                    raw_dict = None

        if raw_dict is None:
            # Try paired peers in address book (for DeadDrop / file-imported .smp packets with no sender_hint)
            tried_peer_id = peer.get("peer_id") if peer else None
            tried_default_secret = (peer is not None and not peer.get("shared_passphrase")) or bool(passphrase)
            for cand_peer in self.mailbox.list_peers():
                if tried_peer_id and cand_peer.get("peer_id") == tried_peer_id:
                    continue
                cand_pass = cand_peer.get("shared_passphrase") or None
                for ch_label, ch_priv, kem_dom in decrypt_attempts:
                    peer_keys = (cand_peer.get("u2u_pub_keys") or {}) if ch_label == CHANNEL_U2U else (cand_peer.get("s2s_pub_keys") or cand_peer)
                    use_ecdh = bool(peer_keys.get("x25519_public_hex") and not cand_pass)
                    if not use_ecdh and cand_pass is None and tried_default_secret:
                        continue
                    try:
                        raw_dict = SerenityMailCrypto.decrypt_smp(
                            smp_b64,
                            passphrase=cand_pass,
                            own_x25519_priv_hex=ch_priv["x25519_private_hex"] if use_ecdh else None,
                            peer_x25519_pub_hex=peer_keys["x25519_public_hex"] if use_ecdh else None,
                            own_priv_v2=ch_priv,
                            kem_domain=kem_dom,
                        )
                        peer = cand_peer
                        decrypted_channel = ch_label
                        break
                    except Exception:
                        if not use_ecdh and cand_pass is None:
                            tried_default_secret = True
                        continue
                if raw_dict is not None:
                    break

        if raw_dict is None:
            last_exc: Optional[Exception] = None
            for ch_label, ch_priv, kem_dom in decrypt_attempts:
                try:
                    raw_dict = SerenityMailCrypto.decrypt_smp(
                        smp_b64,
                        passphrase=passphrase,
                        own_priv_v2=ch_priv,
                        kem_domain=kem_dom,
                    )
                    decrypted_channel = ch_label
                    break
                except Exception as exc:
                    last_exc = exc
            if raw_dict is None:
                raise ValueError(f"Malformed or undecryptable SMP packet: {last_exc}") from last_exc

        if not isinstance(raw_dict, dict):
            raise ValueError("Malformed SMP payload: expected JSON object")

        # Handle Legacy Brainuke .bmb format transparently
        if raw_dict.get("type") == "brainuke_messageboard_packet":
            turns = raw_dict.get("turns", [])
            summary_body = "\n".join(
                f"[{t.get('source_device', 'peer')}] Prompt: {t.get('user_input', '')} -> {t.get('final_response', '')}"
                for t in turns
            )
            envelope = InterSerenityEnvelope(
                type=PacketType.SHARED_CONTEXT.value,
                sender={
                    "peer_id": raw_dict.get("session_id", "bmb_peer"),
                    "name": raw_dict.get("device_name", "BrainukePeer"),
                },
                recipient={"target_lvl": 2},
                payload={
                    "subject": f"Brainuke Packet ({len(turns)} turns)",
                    "body": summary_body,
                    "attachment_type": "bmb_turns",
                    "attachment": {"turns": turns},
                },
            )
        else:
            envelope = InterSerenityEnvelope.from_dict(raw_dict)

        env_channel = envelope.channel
        if exp_ch is not None and env_channel != exp_ch:
            raise ValueError(f"Channel mismatch: route expects {exp_ch!r}, envelope has {env_channel!r}")
        if decrypted_channel is not None and env_channel != decrypted_channel:
            raise ValueError(
                f"Crypto domain mismatch: packet KEM used {decrypted_channel!r} but envelope declares {env_channel!r}"
            )

        sender_id = str(envelope.sender.get("peer_id") or "unknown_peer")
        sender_name = str(envelope.sender.get("name") or sender_id)
        try:
            sender_lvl = int(envelope.sender.get("persona_lvl") or 0)
        except (TypeError, ValueError):
            sender_lvl = 0
        if not peer:
            peer = self.mailbox.get_peer(sender_id)

        # Verify Hybrid v2 (or read-only v1) signature using channel-scoped key & sig_ctx.
        # SECURITY: For a known peer in the address book, verify ONLY against stored channel-specific peer keys
        # (unless sender is this same local instance's own identity).
        sig_valid = False
        is_self_sender = sender_id == ident.get("peer_id")
        pub_key_obj: Any = None
        expected_sig_ctx = channel_crypto_domains(env_channel)[0] if decrypted_channel is not None else CTX_ENVELOPE
        if is_self_sender:
            own_ch_keys = (ident.get("u2u_keys") or {}) if env_channel == CHANNEL_U2U else (ident.get("s2s_keys") or ident)
            if own_ch_keys.get("kem_mlkem768_public_b64u") and own_ch_keys.get("sig_mldsa65_public_b64u"):
                pub_key_obj = own_ch_keys
            else:
                pub_key_obj = ident.get("ed25519_public_hex") or ""
        elif peer is not None:
            peer_ch_keys = (peer.get("u2u_pub_keys") or {}) if env_channel == CHANNEL_U2U else (peer.get("s2s_pub_keys") or peer)
            stored_fp = peer_ch_keys.get("fp_v2") or (
                (peer.get("fp_v2") or peer.get("fingerprint") or "") if env_channel == CHANNEL_S2S else ""
            )
            if envelope.sender_fp_v2 and stored_fp and envelope.sender_fp_v2 != stored_fp:
                pub_key_obj = None
            elif peer_ch_keys.get("kem_mlkem768_public_b64u") and peer_ch_keys.get("sig_mldsa65_public_b64u"):
                pub_key_obj = peer_ch_keys
            elif env_channel == CHANNEL_S2S:
                pub_key_obj = peer.get("ed25519_public_hex") or ""
        elif isinstance(envelope.sender, dict) and envelope.sender.get("kem_mlkem768_public_b64u") and envelope.sender.get("sig_mldsa65_public_b64u"):
            pub_key_obj = {
                "x25519_public_hex": envelope.sender.get("x25519_pub", ""),
                "ed25519_public_hex": envelope.sender.get("ed25519_pub", ""),
                "kem_mlkem768_public_b64u": envelope.sender.get("kem_mlkem768_public_b64u", ""),
                "sig_mldsa65_public_b64u": envelope.sender.get("sig_mldsa65_public_b64u", ""),
            }
        else:
            pub_key_obj = envelope.sender.get("ed25519_pub", "")

        if pub_key_obj and (envelope.sig_v2 or envelope.signature_hex):
            sig_valid = SerenityMailCrypto.verify_envelope_signature(
                envelope, pub_key_obj, expected_ctx=expected_sig_ctx
            )

        subject = str(envelope.payload.get("subject", "")).strip()
        body = str(envelope.payload.get("body", "")).strip()
        combined_text = f"{subject}\n{body}".strip()

        # Timestamp freshness check (allow 5m future skew, 7d past)
        now_ms = int(time.time() * 1000)
        ts_ms = envelope.timestamp if envelope.timestamp > 10_000_000_000 else envelope.timestamp * 1000
        if ts_ms > now_ms + 300_000 or ts_ms < now_ms - (7 * 86400 * 1000):
            return {
                "status": "rejected",
                "error": "stale_or_future_timestamp",
                "packet_id": envelope.packet_id,
                "sender": sender_name,
            }

        # Replay check before relay or inbox/quarantine insert
        with self._lock:
            if envelope.packet_id in self._relayed_packet_ids:
                return {
                    "status": "duplicate",
                    "packet_id": envelope.packet_id,
                    "sender": sender_name,
                    "subject": subject,
                }
            with self.mailbox._get_connection() as conn:
                dup_m = conn.execute(
                    "SELECT 1 FROM mailbox_messages WHERE packet_id = ? AND folder != 'sent'",
                    (envelope.packet_id,),
                ).fetchone()
                dup_q = conn.execute("SELECT 1 FROM quarantine_sandbox WHERE packet_id = ?", (envelope.packet_id,)).fetchone()
                if dup_m or dup_q:
                    return {
                        "status": "duplicate",
                        "packet_id": envelope.packet_id,
                        "sender": sender_name,
                        "subject": subject,
                    }

        is_known_trusted = bool((is_self_sender or (peer and peer.get("trust_status") == "trusted")) and sig_valid)
        intent_label, risk_score = SerenityMailboxVault.evaluate_intent_and_risk(
            combined_text, is_known_peer=is_known_trusted
        )

        trust = self.get_trust_status()
        try:
            target_lvl = int(envelope.recipient.get("target_lvl", 2))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid recipient target_lvl: {exc}") from exc
        if expected_lvl is not None and target_lvl != int(expected_lvl):
            raise ValueError(
                f"Level mismatch: route expects Lvl {int(expected_lvl)}, envelope targets Lvl {target_lvl}"
            )

        # Determine if packet must be held in Quarantine Sandbox:
        # 1. Risk score >= 0.4
        # 2. Local profile is < 72h old (Probationary / Tier 0-1)
        # 3. Unknown/unverified sender
        # 4. Addressed directly to Cecilia (Lvl 7) when 'cecilia_escalation_gate' is 'one_way_mirror'
        cecilia_gate = _get_cecilia_escalation_gate(self.app)
        hold_reasons = []
        direct_throne_trusted = (cecilia_gate == "open_gate" and is_known_trusted and target_lvl == 7)
        if risk_score >= 0.4 and not direct_throne_trusted:
            hold_reasons.append(f"risk_score={risk_score} ({intent_label})")
        if not trust["veteran_unlocked"] and not direct_throne_trusted:
            hold_reasons.append(f"profile_not_veteran ({trust['label']})")
        if not is_known_trusted:
            hold_reasons.append("unverified_sender_signature")
        if target_lvl == 7 and cecilia_gate == "one_way_mirror":
            hold_reasons.append("cecilia_p2p_access_disabled")

        if hold_reasons:
            hold_str = "; ".join(hold_reasons)
            with self.mailbox._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR IGNORE INTO quarantine_sandbox (
                        packet_id, sender_id, sender_name, msg_type, subject,
                        content, raw_envelope_json, intent_label, risk_score,
                        hold_reason, status, quarantined_at, channel
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'quarantined', ?, ?)
                """, (
                    envelope.packet_id,
                    sender_id,
                    sender_name,
                    envelope.type,
                    self.mailbox._seal(subject, "quarantine:subject"),
                    self.mailbox._seal(body, "quarantine:content"),
                    self.mailbox._seal(envelope.to_json(), "quarantine:raw_envelope_json"),
                    intent_label,
                    risk_score,
                    hold_str,
                    int(time.time() * 1000),
                    env_channel,
                ))
                q_id = cursor.lastrowid
                conn.commit()
            NetworkWatchdog.log_message_event(
                self.message_log_path,
                "INBOUND_QUARANTINED",
                f"packet_id={envelope.packet_id} sender_id={sender_id} channel={env_channel} risk_score={risk_score}",
            )
            return {
                "status": "quarantined",
                "channel": env_channel,
                "quarantine_id": q_id,
                "packet_id": envelope.packet_id,
                "sender": sender_name,
                "intent": intent_label,
                "risk_score": risk_score,
                "hold_reason": hold_str,
            }

        # Safe + Veteran Profile + Trusted Peer -> Check SMP v3.0 Relay Mode before local Inbox admit
        needs_relay = bool(envelope.recipient.get("relay_via_lvl2")) or (
            str(envelope.recipient.get("routing_policy", "")).upper() == "HIERARCHICAL"
            and (
                bool(envelope.recipient.get("target_role"))
                or (
                    bool(envelope.recipient.get("peer_id"))
                    and envelope.recipient.get("peer_id") != ident["peer_id"]
                )
            )
        )
        if needs_relay:
            relay_res = self.relay_envelope(envelope)
            if relay_res.get("status") == "relayed":
                with self._lock:
                    if len(self._relayed_packet_ids) > 4096:
                        self._relayed_packet_ids.clear()
                    self._relayed_packet_ids.add(envelope.packet_id)
            return relay_res

        # Admit to Inbox (or Prime portal triage / direct addressed level)
        endpoint_exposure = _get_endpoint_exposure(self.app)
        if target_lvl == 7 and cecilia_gate == "prime_portal":
            prime_att = {
                "final_target_level": 7,
                "original_attachment": envelope.payload.get("attachment", {}),
            }
            with self.mailbox._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR IGNORE INTO mailbox_messages (
                        packet_id, folder, msg_type, sender_id, sender_name,
                        recipient_id, subject, body, attachment_type, attachment_json,
                        target_level, exchange_mode, influence_weight, is_read, is_echo, channel, timestamp
                    ) VALUES (?, 'pending_prime_review', ?, ?, ?, ?, ?, ?, ?, ?, 6, ?, 0.25, 0, ?, ?, ?)
                """, (
                    envelope.packet_id,
                    envelope.type,
                    sender_id,
                    sender_name,
                    ident["peer_id"],
                    self.mailbox._seal(subject, "mailbox:subject"),
                    self.mailbox._seal(body, "mailbox:body"),
                    envelope.payload.get("attachment_type", "none"),
                    self.mailbox._seal(json.dumps(prime_att), "mailbox:attachment_json"),
                    envelope.mode,
                    1 if (is_self_sender and sender_lvl == 7) else 0,
                    env_channel,
                    envelope.timestamp,
                ))
                msg_id = cursor.lastrowid
                conn.commit()
            try:
                from System.orchestration_manager import OrchestrationManager as _OM
                _OM._append_escalation_ledger(self.app, {
                    "ok": True, "status": "pending_prime_review",
                    "gate": "cecilia_escalation_gate", "rung": "prime_portal",
                    "from_lvl": sender_lvl, "to_lvl": 7, "staged_lvl": 6,
                    "packet_id": envelope.packet_id, "sender_id": sender_id,
                })
            except Exception:
                pass
            return {
                "status": "pending_prime_review",
                "channel": env_channel,
                "message_id": msg_id,
                "packet_id": envelope.packet_id,
                "sender": sender_name,
                "subject": subject,
                "target_level": 6,
                "final_target_level": 7,
                "intent": intent_label,
                "risk_score": risk_score,
                "responder": {
                    "peer_id": ident["peer_id"],
                    "identity_display_name": ident["display_name"],
                    "persona_lvl": 6,
                },
            }
        if endpoint_exposure != "active_only":
            effective_lvl = target_lvl
        else:
            effective_lvl = 2 if (target_lvl == 7 and cecilia_gate == "popup") else target_lvl
        if target_lvl == 7 and cecilia_gate == "open_gate":
            try:
                from System.orchestration_manager import OrchestrationManager as _OM
                _OM._append_escalation_ledger(self.app, {
                    "ok": True, "status": "admitted",
                    "gate": "cecilia_escalation_gate", "rung": "open_gate",
                    "from_lvl": sender_lvl, "to_lvl": 7,
                    "packet_id": envelope.packet_id, "sender_id": sender_id,
                })
            except Exception:
                pass
        if endpoint_exposure == "addressed_lvl" and self.app is not None:
            srv = getattr(self.app, "p2p_http_server", None)
            if srv is not None and hasattr(srv, "expose_lvl_transient"):
                if effective_lvl != 7 or _is_lvl7_gate_open(self.app):
                    srv.expose_lvl_transient(effective_lvl)
        with self.mailbox._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR IGNORE INTO mailbox_messages (
                    packet_id, folder, msg_type, sender_id, sender_name,
                    recipient_id, subject, body, attachment_type, attachment_json,
                    target_level, exchange_mode, influence_weight, is_read, is_echo, channel, timestamp
                ) VALUES (?, 'inbox', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.25, 0, ?, ?, ?)
            """, (
                envelope.packet_id,
                envelope.type,
                sender_id,
                sender_name,
                ident["peer_id"],
                self.mailbox._seal(subject, "mailbox:subject"),
                self.mailbox._seal(body, "mailbox:body"),
                envelope.payload.get("attachment_type", "none"),
                self.mailbox._seal(json.dumps(envelope.payload.get("attachment", {})), "mailbox:attachment_json"),
                effective_lvl,
                envelope.mode,
                1 if (is_self_sender and sender_lvl > 0 and sender_lvl == effective_lvl) else 0,
                env_channel,
                envelope.timestamp,
            ))
            msg_id = cursor.lastrowid
            conn.commit()

        NetworkWatchdog.log_message_event(
            self.message_log_path,
            "INBOUND_ADMITTED",
            f"packet_id={envelope.packet_id} sender_id={sender_id} channel={env_channel} target_lvl={effective_lvl}",
        )
        admit_res = {
            "status": "admitted",
            "channel": env_channel,
            "message_id": msg_id,
            "packet_id": envelope.packet_id,
            "sender": sender_name,
            "subject": subject,
            "target_level": effective_lvl,
            "intent": intent_label,
            "risk_score": risk_score,
            "influence_weight": 0.25,
            "responder": {
                "peer_id": ident["peer_id"],
                "identity_display_name": ident["display_name"],
                "persona_lvl": effective_lvl,
            },
        }
        self._fire_wake_on_mail(admit_res)
        return admit_res

    def resolve_quarantine_item(
        self, quarantine_id: int, action: str = "admit", reason: str = ""
    ) -> Dict[str, Any]:
        """Moderates a quarantined packet: 'admit' moves it to inbox; 'reject' marks it rejected."""
        self.sync_environment_and_user()
        act = action.strip().lower()
        now_ms = int(time.time() * 1000)
        with self.mailbox._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM quarantine_sandbox WHERE id = ?", (quarantine_id,))
            row = cursor.fetchone()
            if not row:
                return {"status": "error", "message": f"Quarantine ID {quarantine_id} not found."}

            if act == "admit":
                unsealed_row = self.mailbox.unseal_quarantine_row(dict(row))
                env = InterSerenityEnvelope.from_json(unsealed_row["raw_envelope_json"])
                raw_target_lvl = int(env.recipient.get("target_lvl", 2))
                cecilia_gate = _get_cecilia_escalation_gate(self.app)
                if raw_target_lvl == 7 and cecilia_gate == "one_way_mirror":
                    return {"status": "error", "message": "Cannot admit Level 7 packet while cecilia_escalation_gate is 'one_way_mirror'."}
                peer_row = self.mailbox.get_peer(row["sender_id"])
                is_trusted_peer = bool(peer_row and peer_row.get("trust_status") == "trusted")
                endpoint_exposure = _get_endpoint_exposure(self.app)
                if raw_target_lvl == 7 and cecilia_gate == "popup":
                    effective_lvl = 2
                elif endpoint_exposure != "active_only" and is_trusted_peer:
                    effective_lvl = raw_target_lvl
                else:
                    effective_lvl = raw_target_lvl
                cursor.execute("""
                    INSERT OR IGNORE INTO mailbox_messages (
                        packet_id, folder, msg_type, sender_id, sender_name,
                        recipient_id, subject, body, attachment_type, attachment_json,
                        target_level, exchange_mode, influence_weight, is_read, channel, timestamp
                    ) VALUES (?, 'inbox', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.25, 0, ?, ?)
                """, (
                    env.packet_id,
                    env.type,
                    row["sender_id"],
                    row["sender_name"],
                    self.mailbox.identity["peer_id"],
                    self.mailbox._seal(unsealed_row["subject"], "mailbox:subject"),
                    self.mailbox._seal(unsealed_row["content"], "mailbox:body"),
                    env.payload.get("attachment_type", "none"),
                    self.mailbox._seal(json.dumps(env.payload.get("attachment", {})), "mailbox:attachment_json"),
                    effective_lvl,
                    env.mode,
                    env.channel,
                    now_ms,
                ))
                msg_id = cursor.lastrowid
                cursor.execute(
                    "UPDATE quarantine_sandbox SET status = 'admitted', resolved_at = ? WHERE id = ?",
                    (now_ms, quarantine_id),
                )
                conn.commit()
                return {"status": "admitted", "quarantine_id": quarantine_id, "message_id": msg_id}
            else:
                cursor.execute(
                    "UPDATE quarantine_sandbox SET status = 'rejected', hold_reason = ?, resolved_at = ? WHERE id = ?",
                    (reason or row["hold_reason"], now_ms, quarantine_id),
                )
                conn.commit()
                return {"status": "rejected", "quarantine_id": quarantine_id, "reason": reason}

    # --- SERENITYDEV MCP FRONTEND DELEGATION (V2.3.0) ---

    def delegate_to_serenitydev(
        self,
        command: str,
        prompt: str,
        workspace_path: str = "",
    ) -> Dict[str, Any]:
        """
        Delegates a coding or workspace task from SerenityPC to SerenityDev over MCP.
        - Read-only modes ('explore', 'plan', 'read_file', 'grep_search') work at any trust tier.
        - Mutating modes ('execute', 'agent', 'write_file', 'insert_edit_into_file', 'run_command')
          strictly require the 72-Hour Veteran Profile unlock (Tier 2).
        """
        self.sync_environment_and_user()
        cmd = command.strip().lower().lstrip("/")
        mutating_commands = {"execute", "agent", "write_file", "insert_edit_into_file", "replace_string_in_file", "run_command"}

        trust = self.get_trust_status()
        if cmd in mutating_commands and not trust["veteran_unlocked"]:
            return {
                "status": "blocked_72h_gate",
                "command": cmd,
                "trust_status": trust["label"],
                "message": (
                    f"[72-HOUR TRUST GATE] Mutating SerenityDev MCP command '/{cmd}' requires an unlocked "
                    f"password-protected profile >= 72 hours old. Current status: {trust['label']}."
                ),
            }

        t0 = time.time()
        sub_id = f"sub_dev_{cmd}_{uuid.uuid4().hex[:6]}"
        self._emit_subagent_event(sub_id, "spawn", label=f"SerenityDev MCP (/{cmd})", level=3)
        try:
            # Package OTL ContextSnapshot for SerenityDev
            otl_snapshot = {
                "origin": "SerenityPC",
                "command": f"/{cmd}",
                "prompt": prompt,
                "workspace_dir": workspace_path or getattr(self.app, "script_dir", os.getcwd()),
                "trust_tier": trust["tier"],
            }
            self._emit_subagent_event(
                sub_id,
                "stream",
                chunk=f"Dispatching OTL ContextSnapshot to SerenityDev MCP (/{cmd})...\n",
                level=3,
            )

            if self.mcp_client.is_online():
                try:
                    import urllib.request
                    raw_base = getattr(self.mcp_client, "base_url", "http://127.0.0.1:8002/mcp")
                    _pb = urllib.parse.urlparse(raw_base)
                    if _pb.scheme not in ("http", "https") or (_pb.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
                        return {
                            "status": "error",
                            "message": f"[SECURITY RESTRICTION] SerenityDev endpoint must be loopback HTTP/HTTPS (got '{raw_base}').",
                        }
                    base_url = raw_base.rsplit("/mcp", 1)[0] if "/mcp" in raw_base else raw_base.rstrip("/")
                    ask_payload = json.dumps({"prompt": f"/{cmd}: {prompt}", "session_id": f"serenitypc_{sub_id}"}).encode("utf-8")
                    headers = {"Content-Type": "application/json"}
                    mcp_token = getattr(self.mcp_client, "mcp_token", "")
                    if mcp_token:
                        headers["Authorization"] = f"Bearer {mcp_token}"
                    if hasattr(self.mcp_client, "_pqc_auth_headers"):
                        headers.update(self.mcp_client._pqc_auth_headers(f"{base_url}/ask", ask_payload))
                    ca_bundle = os.environ.get("SERENITY_MCP_CA_BUNDLE", "").strip()
                    ctx = ssl.create_default_context(
                        cafile=ca_bundle if ca_bundle and os.path.isfile(ca_bundle) else None
                    )
                    req = urllib.request.Request(
                        f"{base_url}/ask",
                        data=ask_payload,
                        headers=headers,
                        method="POST",
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=30.0, context=ctx) as resp:
                            output = json.loads(resp.read().decode("utf-8", errors="replace"))
                    except urllib.error.HTTPError as http_err:
                        if http_err.code not in (404, 405, 501):
                            raise
                        mcp_res = self.mcp_client.call_rpc(
                            "tools/call",
                            {"name": cmd, "arguments": otl_snapshot},
                        )
                        output = mcp_res.get("result", mcp_res)
                    self._emit_subagent_event(
                        sub_id,
                        "stream",
                        chunk="SerenityDev response received.\n",
                        level=3,
                    )
                    return {
                        "status": "completed",
                        "command": f"/{cmd}",
                        "subagent_id": sub_id,
                        "output": output,
                    }
                except Exception as rpc_err:
                    return {
                        "status": "queued_offline",
                        "command": f"/{cmd}",
                        "subagent_id": sub_id,
                        "otl_snapshot": otl_snapshot,
                        "message": f"SerenityDev MCP server reached but method call failed ({rpc_err}). OTL snapshot staged for handoff.",
                    }
            else:
                return {
                    "status": "queued_offline",
                    "command": f"/{cmd}",
                    "subagent_id": sub_id,
                    "otl_snapshot": otl_snapshot,
                    "message": "SerenityDev MCP server (port 8002) is offline. OTL snapshot staged for handoff.",
                }
        except Exception as e:
            return {
                "status": "error",
                "command": f"/{cmd}",
                "error": str(e),
            }
        finally:
            self._emit_subagent_event(
                sub_id, "done", level=3, duration_ms=(time.time() - t0) * 1000.0
            )


class LocalP2PHttpServer:
    """
    Lightweight loopback-only stdlib HTTP JSON-RPC 2.0 listener for inbound P2P SMP packets.
    Binds exclusively to loopback (127.0.0.1 / localhost / ::1) and dispatches
    `serenity/receive_smp` to `Level2CourierAgent.receive_smp_packet`.
    """

    def __init__(
        self,
        courier: Any = None,
        courier_provider: Any = None,
        host: str = "127.0.0.1",
        port: int = 8006,
        max_body_bytes: int = 2 * 1024 * 1024,
        auth_token: str = "",
        require_auth: bool = False,
        default_ttl_seconds: float = 300.0,
    ) -> None:
        clean_host = (host or "").strip().lower()
        if clean_host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(f"LocalP2PHttpServer only allows loopback hosts (got '{host}').")
        self.host = clean_host
        self.port = int(port)
        self.max_body_bytes = max(1024, int(max_body_bytes))
        self.auth_token = (auth_token or "").strip()
        self.require_auth = bool(require_auth)
        self.default_ttl_seconds = max(1.0, float(default_ttl_seconds))
        self._courier = courier
        self._courier_provider = courier_provider
        self._server: Any = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._transient_exposures: Dict[int, float] = {}

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._server is not None and self._thread is not None and self._thread.is_alive()

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def endpoint_url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    def _get_courier(self) -> Any:
        if self._courier is not None:
            return self._courier
        if callable(self._courier_provider):
            return self._courier_provider()
        return None

    def _get_app(self) -> Any:
        courier = self._get_courier()
        return getattr(courier, "app", None) if courier is not None else None

    @property
    def exposure_mode(self) -> str:
        return _get_endpoint_exposure(self._get_app())

    def _prune_expired_exposures_locked(self, now: Optional[float] = None) -> None:
        cur = now if now is not None else time.time()
        for lvl in [k for k, exp in self._transient_exposures.items() if exp <= cur]:
            self._transient_exposures.pop(lvl, None)

    def expose_lvl_transient(self, lvl: int, ttl_seconds: Optional[float] = None) -> float:
        clean_lvl = max(1, min(7, int(lvl)))
        app = self._get_app()
        cfg = getattr(app, "config", None) if app is not None else None
        ttl = ttl_seconds
        if ttl is None:
            try:
                ttl = float(cfg.get("mail_call_ttl_seconds", self.default_ttl_seconds)) if isinstance(cfg, dict) else self.default_ttl_seconds
            except (TypeError, ValueError):
                ttl = self.default_ttl_seconds
        expires_at = time.time() + max(0.05, float(ttl))
        with self._lock:
            self._transient_exposures[clean_lvl] = expires_at
        return expires_at

    def deregister_lvl_transient(self, lvl: int) -> bool:
        with self._lock:
            return self._transient_exposures.pop(int(lvl), None) is not None

    def prune_drained_exposures(self, mailbox: Any = None) -> List[int]:
        """Deregisters any transient level slot whose inbox unread queue has drained to 0."""
        mb = mailbox or getattr(self._get_courier(), "mailbox", None)
        if mb is None or not hasattr(mb, "count_unread_for_level"):
            return []
        removed: List[int] = []
        with self._lock:
            self._prune_expired_exposures_locked()
            for lvl in list(self._transient_exposures.keys()):
                try:
                    if mb.count_unread_for_level(lvl) <= 0:
                        self._transient_exposures.pop(lvl, None)
                        removed.append(lvl)
                except Exception:
                    continue
        return removed

    def get_exposed_levels(self) -> List[int]:
        app = self._get_app()
        mode = _get_endpoint_exposure(app)
        lvl7_ok = _is_lvl7_gate_open(app)
        active_lvl = _resolve_app_orch_level(app)
        with self._lock:
            self._prune_expired_exposures_locked()
            if mode == "all_lvls":
                lvls = list(range(1, 7))
                if lvl7_ok:
                    lvls.append(7)
                return lvls
            exposed = set()
            if active_lvl is not None:
                if active_lvl != 7 or lvl7_ok:
                    exposed.add(active_lvl)
            if mode == "addressed_lvl":
                for lvl in self._transient_exposures:
                    if lvl != 7 or lvl7_ok:
                        exposed.add(lvl)
            return sorted(exposed)

    def is_lvl_exposed(self, lvl: int) -> bool:
        return int(lvl) in self.get_exposed_levels()

    @staticmethod
    def _parse_lvl_route(path: str) -> Optional[int]:
        m = re.fullmatch(r"/p2p/lvl/([1-7])", path)
        return int(m.group(1)) if m else None

    def start(self) -> bool:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        parent = self

        class _P2PHandler(BaseHTTPRequestHandler):
            def setup(self) -> None:
                super().setup()
                try:
                    self.request.settimeout(10.0)
                except Exception:
                    pass

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _is_valid_host(self) -> bool:
                host_hdr = (self.headers.get("Host") or "").strip().lower()
                if not host_hdr:
                    return True
                if host_hdr == "[::1]" or host_hdr.startswith("[::1]:"):
                    return True
                hostname = host_hdr.split(":", 1)[0]
                return hostname in ("127.0.0.1", "localhost")

            def _check_auth(self, path: str, raw_body: bytes, sender_hint: str = "", method: str = "POST") -> Tuple[bool, str]:
                auth_hdr = (self.headers.get("Authorization") or "").strip()
                bearer_ok = False
                if parent.auth_token and auth_hdr.startswith("Bearer "):
                    tok = auth_hdr[7:].strip()
                    bearer_ok = hmac.compare_digest(tok, parent.auth_token)

                sig_hdr = (self.headers.get("X-PQC-Sig-V2") or "").strip()
                pqc_ok = False
                if sig_hdr:
                    if not PQC_V2_AVAILABLE:
                        return False, "PQC verification unavailable"
                    courier = parent._get_courier()
                    key_id = (self.headers.get("X-PQC-Key-ID") or "").strip()
                    peer = None
                    if courier is not None and getattr(courier, "mailbox", None) is not None:
                        if sender_hint:
                            peer = courier.mailbox.get_peer(sender_hint)
                        if peer is None and key_id:
                            for p in courier.mailbox.list_peers():
                                if key_id in (p.get("fp_v2"), p.get("fingerprint"), p.get("s2s_fp_v2"), p.get("u2u_fp_v2")):
                                    peer = p
                                    break
                        # Self-loopback fallback: accept local_identity keys when sender_hint or key_id matches self
                        if peer is None or (sender_hint == courier.mailbox.identity.get("peer_id") and key_id and key_id not in (peer.get("fp_v2"), peer.get("s2s_fp_v2"), peer.get("u2u_fp_v2"))):
                            ident_self = courier.mailbox.identity
                            s2s_self = ident_self.get("s2s_keys") or ident_self
                            u2u_self = ident_self.get("u2u_keys") or {}
                            self_fps = {
                                ident_self.get("fp_v2"),
                                ident_self.get("fingerprint"),
                                s2s_self.get("fp_v2"),
                                u2u_self.get("fp_v2"),
                            } - {None, ""}
                            if sender_hint == ident_self.get("peer_id") or sender_hint.startswith("local_lvl") or (key_id and key_id in self_fps):
                                peer = {
                                    "s2s_pub_keys": s2s_self,
                                    "u2u_pub_keys": u2u_self,
                                    "u2u_fp_v2": u2u_self.get("fp_v2", ""),
                                }
                    if path == "/p2p/s2s":
                        key_dict = (peer.get("s2s_pub_keys") or peer) if peer else None
                        auth_ctx = CTX_AUTH_S2S
                    elif path == "/p2p/u2u":
                        key_dict = (peer.get("u2u_pub_keys") or {}) if peer else None
                        auth_ctx = CTX_AUTH_U2U
                    elif path.startswith("/p2p/lvl/"):
                        ch_hdr = (self.headers.get("X-Serenity-Channel") or "").strip().lower()
                        if ch_hdr == CHANNEL_U2U or (peer and key_id and key_id == peer.get("u2u_fp_v2")):
                            key_dict = (peer.get("u2u_pub_keys") or {}) if peer else None
                            auth_ctx = CTX_AUTH_U2U
                        else:
                            key_dict = (peer.get("s2s_pub_keys") or peer) if peer else None
                            auth_ctx = CTX_AUTH_S2S if ch_hdr == CHANNEL_S2S else CTX_AUTH
                    else:
                        if peer and key_id and key_id == peer.get("u2u_fp_v2"):
                            key_dict = peer.get("u2u_pub_keys") or {}
                        else:
                            key_dict = (peer.get("s2s_pub_keys") or peer) if peer else None
                        auth_ctx = CTX_AUTH
                    pub_v2 = SerenityMailCrypto._coerce_pub_v2(key_dict) if key_dict else None
                    if pub_v2 is None:
                        return False, "Unknown peer key for X-PQC-Sig-V2"
                    hdrs = {k: v for k, v in self.headers.items()}
                    if not verify_http_request_v2(pub_v2, hdrs, method, path, raw_body, ctx=auth_ctx):
                        return False, "Invalid or replayed X-PQC-Sig-V2"
                    pqc_ok = True

                if parent.require_auth or parent.auth_token:
                    if not (bearer_ok or pqc_ok):
                        return False, "Authentication required"
                return True, ""

            def _send_json(self, status: int, payload: Dict[str, Any], sign_path: str = "") -> None:
                raw = json.dumps(payload).encode("utf-8")
                sig_headers: Dict[str, str] = {}
                if sign_path and PQC_V2_AVAILABLE:
                    courier = parent._get_courier()
                    ident = getattr(getattr(courier, "mailbox", None), "identity", None) if courier else None
                    if isinstance(ident, dict):
                        priv_v2 = SerenityMailCrypto._coerce_priv_v2(ident.get("s2s_keys") or ident)
                        if priv_v2 is not None:
                            try:
                                sig_headers = sign_http_request_v2(priv_v2, "RESPONSE", sign_path, raw, ctx=CTX_AUTH)
                            except Exception:
                                sig_headers = {}
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    for hk, hv in sig_headers.items():
                        self.send_header(hk, hv)
                    self.end_headers()
                    self.wfile.write(raw)
                    try:
                        self.wfile.flush()
                    except Exception:
                        pass
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                    # WinError 10053: the peer aborted before/during the response
                    # flush (commonly right after a 401 rejection). Store-and-forward
                    # retry will redeliver, so suppress the broken-pipe traceback.
                    self.close_connection = True

            def do_GET(self) -> None:
                if not self._is_valid_host():
                    self._send_json(403, {"error": "Forbidden Host header"})
                    return
                path = self.path.split("?", 1)[0].rstrip("/") or "/"
                route_lvl = parent._parse_lvl_route(path)
                if route_lvl is not None:
                    courier = parent._get_courier()
                    pid = ""
                    if courier is not None and getattr(courier, "mailbox", None) is not None:
                        pid = str(courier.mailbox.identity.get("peer_id", ""))
                    if not parent.is_lvl_exposed(route_lvl):
                        self._send_json(403, {
                            "error": f"Endpoint Lvl {route_lvl} not exposed",
                            "endpoint_exposure": parent.exposure_mode,
                            "exposed_levels": parent.get_exposed_levels(),
                        })
                        return
                    self._send_json(200, {
                        "status": "ok",
                        "peer_id": pid,
                        "lvl": route_lvl,
                        "endpoint_exposure": parent.exposure_mode,
                    }, sign_path=path)
                    return
                if path in ("/health", "/mcp", "/p2p", "/p2p/s2s", "/p2p/u2u"):
                    courier = parent._get_courier()
                    pid = ""
                    if courier is not None and getattr(courier, "mailbox", None) is not None:
                        pid = str(courier.mailbox.identity.get("peer_id", ""))
                    self._send_json(200, {
                        "status": "ok",
                        "peer_id": pid,
                        "endpoint_exposure": parent.exposure_mode,
                        "exposed_levels": parent.get_exposed_levels(),
                    })
                elif path == "/p2p/status":
                    if parent.require_auth or parent.auth_token:
                        sender_hdr = str(self.headers.get("X-Serenity-Sender") or "").strip()
                        auth_ok, auth_err = self._check_auth(path, b"", sender_hint=sender_hdr, method="GET")
                        if not auth_ok:
                            self._send_json(401, {"error": auth_err})
                            return
                    app = getattr(parent._get_courier(), "app", None)
                    tracker = getattr(app, "budget_tracker", None) if app else None
                    used, size = tracker.context_snapshot(app) if tracker else (0, 0)
                    self._send_json(200, {
                        "status": "ok",
                        "active_level": getattr(app, "active_persona_level", None) if app else None,
                        "orchestrator_level": getattr(app, "orchestrator_persona_level", None) if app else None,
                        "endpoint_exposure": parent.exposure_mode,
                        "exposed_levels": parent.get_exposed_levels(),
                        "model_tier": getattr(app, "current_model_tier", "") if app else "",
                        "session_tokens": getattr(tracker, "session_tokens", 0) if tracker else 0,
                        "ctx_used": used,
                        "ctx_max": size,
                        "steering_pending": len(getattr(app, "steering_queue", []) or []) if app else 0,
                    })
                else:
                    self._send_json(404, {"error": "Not found"})

            def do_POST(self) -> None:
                if not self._is_valid_host():
                    self._send_json(403, {"error": "Forbidden Host header"})
                    return
                ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype != "application/json":
                    self._send_json(415, {"error": "Content-Type must be application/json"})
                    return
                path = self.path.split("?", 1)[0].rstrip("/") or "/"
                route_lvl = parent._parse_lvl_route(path)
                if path not in ("/mcp", "/p2p", "/p2p/s2s", "/p2p/u2u", "/p2p/steer", "/") and route_lvl is None:
                    self._send_json(404, {"error": "Not found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    self._send_json(400, {"error": "Invalid Content-Length"})
                    return
                if length <= 0:
                    self._send_json(400, {"error": "Empty request body"})
                    return
                if length > parent.max_body_bytes:
                    self._send_json(413, {"error": "Payload too large"})
                    return
                try:
                    raw_body = self.rfile.read(length)
                    data = json.loads(raw_body.decode("utf-8"))
                except Exception:
                    self._send_json(400, {"error": "Invalid JSON"})
                    return
                if not isinstance(data, dict):
                    self._send_json(400, {"error": "JSON-RPC object expected"})
                    return

                req_id = data.get("id")
                method = str(data.get("method") or "").strip()
                params = data.get("params") if isinstance(data.get("params"), dict) else {}
                sender_id = str(params.get("sender_id") or self.headers.get("X-Serenity-Sender") or "").strip()

                auth_ok, auth_err = self._check_auth(path, raw_body, sender_hint=sender_id)
                if not auth_ok:
                    self._send_json(401, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32001, "message": auth_err}})
                    return

                if path == "/p2p/steer":
                    courier = parent._get_courier()
                    app = getattr(courier, "app", None) if courier is not None else None
                    if app is None:
                        self._send_json(503, {"error": "App unavailable"})
                        return
                    if _get_cecilia_escalation_gate(app) != "open_gate":
                        self._send_json(403, {"error": "Steering requires cecilia_escalation_gate='open_gate'"})
                        return
                    q = getattr(app, "steering_queue", None)
                    if not isinstance(q, list):
                        q = []
                        app.steering_queue = q
                    q.append({
                        "source": str(data.get("source") or params.get("source") or sender_id or "peer")[:64],
                        "mode": str(data.get("mode") or params.get("mode") or "nudge")[:32],
                        "message": str(data.get("message") or params.get("message") or "")[:2000],
                        "ts": time.time(),
                    })
                    self._send_json(200, {"status": "queued", "queue_len": len(q)})
                    return

                if method == "serenity/ping":
                    if route_lvl is not None and not parent.is_lvl_exposed(route_lvl):
                        self._send_json(403, {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "error": {"code": -32003, "message": f"Endpoint Lvl {route_lvl} not exposed"},
                        })
                        return
                    courier = parent._get_courier()
                    pid = ""
                    if courier is not None and getattr(courier, "mailbox", None) is not None:
                        pid = str(courier.mailbox.identity.get("peer_id", ""))
                    self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"status": "ok", "peer_id": pid}}, sign_path=path)
                    return

                if method == "serenity/receive_smp":
                    smp_payload = str(params.get("smp_payload") or "").strip()
                    if not smp_payload:
                        self._send_json(400, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Missing smp_payload"}})
                        return
                    courier = parent._get_courier()
                    if courier is None:
                        self._send_json(503, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": "Courier unavailable"}})
                        return
                    if route_lvl is not None:
                        exp_mode = parent.exposure_mode
                        app = getattr(courier, "app", None)
                        if route_lvl == 7 and not _is_lvl7_gate_open(app):
                            self._send_json(403, {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "error": {"code": -32003, "message": "Endpoint Lvl 7 gated by Cecilia policy"},
                            })
                            return
                        if exp_mode == "active_only":
                            active_lvl = _resolve_app_orch_level(app)
                            if active_lvl is not None and route_lvl != active_lvl:
                                self._send_json(403, {
                                    "jsonrpc": "2.0",
                                    "id": req_id,
                                    "error": {"code": -32003, "message": f"Endpoint Lvl {route_lvl} not exposed in active_only mode"},
                                })
                                return
                    try:
                        expected_ch = (
                            CHANNEL_S2S
                            if path == "/p2p/s2s"
                            else (CHANNEL_U2U if path == "/p2p/u2u" else None)
                        )
                        if expected_ch is not None:
                            res = courier.receive_smp_packet(
                                smp_b64=smp_payload,
                                sender_hint=sender_id,
                                expected_channel=expected_ch,
                            )
                        elif route_lvl is not None:
                            res = courier.receive_smp_packet(
                                smp_b64=smp_payload,
                                sender_hint=sender_id,
                                expected_lvl=route_lvl,
                            )
                        else:
                            res = courier.receive_smp_packet(
                                smp_b64=smp_payload,
                                sender_hint=sender_id,
                            )
                        if (
                            route_lvl is not None
                            and parent.exposure_mode == "addressed_lvl"
                            and isinstance(res, dict)
                            and res.get("status") in ("admitted", "delivered", "ok")
                        ):
                            parent.expose_lvl_transient(route_lvl)
                        self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": res}, sign_path=path)
                    except ValueError as exc:
                        self._send_json(400, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}})
                    except Exception as exc:
                        self._send_json(500, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": str(exc)}})
                    return

                self._send_json(400, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method '{method}'"}})

        with self._lock:
            if self.is_running:
                return True
            try:
                self._server = ThreadingHTTPServer((self.host, self.port), _P2PHandler)
                self.port = int(self._server.server_address[1])
                self._thread = threading.Thread(
                    target=self._server.serve_forever,
                    name=f"SerenityP2PHttp-{self.port}",
                    daemon=True,
                )
                self._thread.start()
                return True
            except OSError as e:
                print(f"[P2P-HTTP] Port {self.port} unavailable ({e}); listener not started.")
                self._server = None
                self._thread = None
                return False

    def stop(self, timeout: float = 1.5) -> None:
        with self._lock:
            srv = self._server
            th = self._thread
            self._server = None
            self._thread = None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if th is not None and th.is_alive():
            th.join(timeout=timeout)


def build_s2s_runtime_context(app: Any, active_lvl: int) -> str:
    """Build compact, non-intrusive S2S mailbox & peer awareness for the active persona/subagent Lvl."""
    if app is None:
        return ""
    try:
        lvl = max(1, min(7, int(active_lvl)))
    except (TypeError, ValueError):
        return ""
    cfg = getattr(app, "config", None) or {}
    is_true_signal = (lvl == 7 and str(cfg.get("cecilia_delegation_mode", "")).strip().lower() == "true_signal")

    try:
        from System.serenity_p2p_ui_wiring import _get_courier
        courier = _get_courier(app)
        mailbox = getattr(courier, "mailbox", None)
    except Exception:
        courier = getattr(app, "courier_agent", None)
        mailbox = getattr(courier, "mailbox", None) if courier is not None else None
    if mailbox is None:
        return ""

    try:
        with mailbox._get_connection() as _conn:
            _in_rows = _conn.execute(
                "SELECT * FROM mailbox_messages WHERE folder = 'inbox' AND is_read = 0 AND is_echo = 0 AND target_level = ? ORDER BY timestamp DESC LIMIT 10",
                (lvl,),
            ).fetchall()
            unread_inbox = [mailbox.unseal_message_row(dict(r)) for r in _in_rows]
    except Exception:
        unread_inbox = []

    pending_prime = []
    if lvl == 6:
        try:
            with mailbox._get_connection() as _conn:
                _pr_rows = _conn.execute(
                    "SELECT * FROM mailbox_messages WHERE folder = 'pending_prime_review' AND is_read = 0 AND is_echo = 0 ORDER BY timestamp DESC LIMIT 10"
                ).fetchall()
                pending_prime = [mailbox.unseal_message_row(dict(r)) for r in _pr_rows]
        except Exception:
            pending_prime = []

    if is_true_signal and not unread_inbox:
        return ""

    try:
        peers = mailbox.list_peers()
    except Exception:
        peers = []

    lines: List[str] = []
    if unread_inbox:
        lines.append(f"[S2S INBOX — Lvl {lvl} has {len(unread_inbox)} unread message(s)]")
        for m in unread_inbox[:5]:
            subj = str(m.get("subject") or "(no subject)")[:80]
            body_prev = re.sub(r"\s+", " ", str(m.get("body") or "")).strip()[:200]
            lines.append(f"- #{m.get('id')} from {m.get('sender_name', '?')}: {subj} — {body_prev}")
    if pending_prime:
        lines.append(f"[S2S PRIME PORTAL — {len(pending_prime)} message(s) staged for Lvl 7 review]")
        for m in pending_prime[:3]:
            subj = str(m.get("subject") or "(no subject)")[:80]
            lines.append(f"- #{m.get('id')} from {m.get('sender_name', '?')}: {subj}")

    if not is_true_signal and (peers or unread_inbox or pending_prime):
        local_lvls = sorted({
            int(p["persona_lvl"])
            for p in peers
            if str(p.get("peer_id", "")).startswith("local_lvl") and p.get("persona_lvl")
        })
        remote_names = [
            f"{p.get('display_name', p.get('peer_id'))}(Lvl{p.get('persona_lvl') or '?'})"
            for p in peers
            if not str(p.get("peer_id", "")).startswith("local_lvl")
            and p.get("peer_id") != (mailbox.identity or {}).get("peer_id")
        ]
        peer_parts = []
        if local_lvls:
            peer_parts.append("local_lvl" + ",".join(str(x) for x in local_lvls))
        if remote_names:
            peer_parts.extend(remote_names[:6])
        lines.append(
            f"[S2S PEER BUS — Lvl {lvl}] Reachable: {', '.join(peer_parts) if peer_parts else 'none (call pair_serenity_peer action=pair_local_level)'}. "
            "Use `send_peer_message(peer_id='local_lvl<N>', ...)` to transfer info to another Lvl without a full OTL model swap, "
            "and `check_serenity_mailbox(target_level=<N>, mark_read=True)` to read full mail."
        )
    return "\n".join(lines)

