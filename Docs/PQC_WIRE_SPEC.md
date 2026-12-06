# Serenity Ecosystem Post-Quantum Cryptography (PQC) Wire & Storage Specification (v2)

**Status:** Normative Specification (Read-Only Deliverable)  
**Target Reference Vectors:** `Docs/pqc_test_vectors.json`  
**Scope:** `SerenityPC` (SPC), `SerenityPC EnvM` (EnvM), `SerenityPC Legacy` (Legacy), `Brainuke`, `SerenityDev`, `SerenityDroid` (including `brainuke_extension`).

---

## 1. Executive Summary & Confirmed Cross-Platform Library Matrix

All six repositories converge on a single hybrid post-quantum cryptographic suite combining **FIPS 203 (`ML-KEM-768`) + X25519** for key encapsulation, **FIPS 204 (`ML-DSA-65`, Pure) + Ed25519** for digital signatures, **RFC 9106 (`Argon2id`)** for password-based key derivation, **HKDF-SHA256** for key expansion, and **AES-256-GCM** for authenticated encryption.

### 1.1 Confirmed Library Matrix

| Platform / Repo | Runtime | Cryptographic Libraries | Packaging / Build Notes |
|---|---|---|---|
| **Python** (`SPC`, `EnvM`, `Legacy`, `Brainuke`, `SerenityDev`) | Python `3.14.7` | `cryptography` (`49.0.0` in `SerenityDev`, `50.0.0` in `SPC`/`EnvM`/`Legacy`, `50.0.1` in `Brainuke`; bundled **OpenSSL 4.0.1**) | **Zero new Python packages required.** Natively exposes `MLKEM768`, `MLDSA65`, `X25519`, `Ed25519`, `HKDF`, `AESGCM`, `Argon2id`. Pre-AVX2 safe (`OPENSSL_ia32cap=0` SSE2 baseline verified: `0.11–0.66 ms`; `_rust.pyd` uses OpenSSL CPUID-guarded dispatch). `Legacy/SerenityPC.spec:67` already includes `cryptography` in `hiddenimports`. |
| **TypeScript** (`SerenityDev` / `SerenityIDE`) | Node `v24.16.0`, VS Code `^1.107.0` | `@noble/post-quantum@0.7.1`, `@noble/curves@2.4.0`, `@noble/hashes@2.4.0` | ESM packages bundled cleanly into CJS `dist/extension.js` via existing `esbuild` (`--bundle --format=cjs --platform=node`, `external: ['vscode']`). Node `crypto` may be used for HKDF-SHA256 / AES-256-GCM. |
| **Android** (`SerenityDroid` / `brainuke_extension`) | AGP `9.3.1`, Kotlin `2.4.10` (`KOTLIN_2_0`), `minSdk=31`, `compileSdk=37`, JVM `21`, `arm64-v8a` | `org.bouncycastle:bcprov-jdk18on:1.87` (**BC Lightweight API**) | **MUST** use `org.bouncycastle.crypto.*` lightweight API directly (`MLKEMKeyPairGenerator`, `MLKEMGenerator`, `MLKEMExtractor`, `MLDSAKeyPairGenerator`, `MLDSASigner`, `X25519*`, `Ed25519*`, `Argon2BytesGenerator`, `HKDFBytesGenerator`, `GCMBlockCipher`) to avoid Android's stripped `"BC"` JCA provider. |

### 1.2 Rejected / Redundant Candidates
- `pqcrypto` (`1.0.0`): Rejected (`pqcrypto.pyd` contains 182 unguarded AVX2/BMI2 instructions; pre-AVX2 crash risk).
- `kyber-py` / `dilithium-py`: Rejected (pure Python; ~130x slower ML-DSA-65 signing).
- `argon2-cffi`: Redundant (`cryptography.hazmat.primitives.kdf.argon2.Argon2id` is already installed and native).
- `PyJWT` (`2.13.0` in `SerenityDev/.venv`): Unused; replaced by `X-PQC-Sig-V2`.

### 1.3 Cross-Platform Serialization & API Pitfalls (Verified 3-Way Interop)
1. **ML-KEM-768 Encapsulation Tuple Order**: Python `MLKEM768PublicKey.encapsulate(pk)` returns `(shared_secret_32b, ciphertext_1088b)` — `(ss, ct)` — whereas `@noble/post-quantum` returns `{ cipherText, sharedSecret }`.
2. **Seed vs. Expanded Private Keys**:
   - Python `private_bytes_raw()` returns **64B** ML-KEM-768 seed (`d || z`) and **32B** ML-DSA-65 seed (`xi`), matching BC `getSeed()`.
   - `@noble` `secretKey` and BC `getEncoded()` default to **2,400B** (ML-KEM-768) and **4,032B** (ML-DSA-65) expanded keys.
   - **Rule**: Persist and serialize **seeds only** (`64B` / `32B`) in `IdentityPrivateV2`; expand on load via `keygen(seed)` in `@noble` or `fromSeed` in BC.
3. **Raw Public Keys Only**: Always serialize raw bytes (`public_bytes_raw()` / `getEncoded()`): `1,184B` ML-KEM-768, `1,952B` ML-DSA-65, `32B` X25519, `32B` Ed25519. **NO ASN.1, SPKI, or PKCS#8** (`private_bytes(PKCS8)` in Python is 54B and non-interoperable).
4. **Pure ML-DSA-65 Context Framing**: `M' = 0x00 || uint8(len(ctx)) || ctx || M_hybrid`. Verified identical across Python `cryptography` (`sign(M_hybrid, context=ctx)`), `@noble` (`sign(M_hybrid, sk, { context: ctx })`), and BC (`ParametersWithContext(key, ctx)`). Note: `@noble` `sign()` is hedged by default; pass `extraEntropy: false` only for deterministic KAT verification.

---

## 2. Normative Byte-Level Specification

### 2.1 Canonical Encodings & Identity Primitives

- **Base64url (`b64u`)**: RFC 4648 URL-safe alphabet (`-`, `_`). Encode **without** `=` padding; decode **accepting optional** `=` padding.
- **Canonical JSON**: UTF-8 encoding, `sort_keys=True`, compact separators `(",", ":")`, `ensure_ascii=False`. All timestamps are integer Unix seconds (`int`).
- **Public Identity (`IdentityPublicV2`, raw concatenation, 3,200 bytes total)**:
  ```
  IdentityPublicV2 = kem_x25519_pk(32) || kem_mlkem768_pk(1184) || sig_ed25519_pk(32) || sig_mldsa65_pk(1952)
  ```
- **Private Identity (`IdentityPrivateV2`, encrypted at rest only, raw/seed, 160 bytes total)**:
  ```
  IdentityPrivateV2 = kem_x25519_sk(32) || kem_mlkem768_seed(64) || sig_ed25519_sk(32) || sig_mldsa65_seed(32)
  ```
  - `kem_mlkem768_seed`: FIPS 203 `d || z` (64B).
  - `sig_ed25519_sk`: RFC 8032 seed (32B).
  - `sig_mldsa65_seed`: FIPS 204 `xi` (32B).
- **Identity Fingerprint v2 (`fp_v2`, 32 lowercase hex chars)**:
  ```
  fp_v2 = SHA-256(b"SERENITY-FP-V2\x00" || kem_x25519_pk(32) || kem_mlkem768_pk(1184) || sig_ed25519_pk(32) || sig_mldsa65_pk(1952)).hexdigest()[:32]
  ```

### 2.2 Hybrid KEM Combiner (`X25519 + ML-KEM-768` -> `HKDF-SHA256`)

Given recipient public keys `(rcpt_x25519_pk[32], rcpt_mlkem768_pk[1184])`, fresh ephemeral X25519 keypair `(eph_sk[32], eph_pk[32])`, `salt_16b[16]`, and `domain_label`:

1. `ss_x25519 = X25519(eph_sk, rcpt_x25519_pk)` (32B). **MUST reject if `ss_x25519 == b"\x00" * 32`** (both encapsulator and decapsulator).
2. `(ss_mlkem[32], mlkem_ct[1088]) = ML-KEM-768.encapsulate(rcpt_mlkem768_pk)`.
3. `kem_ct = eph_pk(32) || mlkem_ct(1088)` (**1,120B**).
4. `ikm = ss_mlkem(32) || ss_x25519(32)` (**64B**).
5. `transcript_hash = SHA-256(eph_pk(32) || rcpt_x25519_pk(32) || mlkem_ct(1088) || rcpt_mlkem768_pk(1184))` (**32B**).
6. `info = domain_label || b"\x00" || transcript_hash(32)` (for standalone envelopes, `domain_label = b"SERENITY-PQC-V2-KEM-ENVELOPE"`).
7. `aead_key = HKDF-SHA256(ikm=ikm, salt=salt_16b, info=info, length=32)` (**32B**).

### 2.3 Hybrid Digital Signatures (`Ed25519 + ML-DSA-65`, Pure FIPS 204)

Given signer keys `(sig_ed25519_sk[32], sig_ed25519_pk[32], sig_mldsa65_seed[32], sig_mldsa65_pk[1952])`, ASCII domain string `ctx` (`1 <= len(ctx) <= 255`), and `payload` bytes:

1. `pk_bind = SHA-256(b"SERENITY-ID-V2\x00" || sig_ed25519_pk(32) || sig_mldsa65_pk(1952))` (**32B**).
2. Normative `ctx` values:
   - `SERENITY-SIG-V2-ENVELOPE`
   - `SERENITY-SIG-V2-HANDSHAKE`
   - `SERENITY-SIG-V2-AUTH`
   - `SERENITY-SIG-V2-MANIFEST`
   - `SERENITY-SIG-V2-ARTIFACT`
3. `M_hybrid = b"SERENITY-HYBRID-SIG-V2\x00" || uint8(len(ctx)) || ctx || pk_bind(32) || SHA-256(payload)(32)`.
4. `ed_sig = Ed25519.sign(ed25519_sk, M_hybrid)` (**64B**).
5. `ml_sig = ML-DSA-65.sign(mldsa65_sk, M_hybrid, context=ctx)` (**3,309B**, Pure ML-DSA `M' = 0x00 || len(ctx) || ctx || M_hybrid`).
6. `sig_v2 = ed_sig || ml_sig` (**3,373B**).
7. **Verification Rule**: Verifier **MUST** validate `len(sig_v2) == 3373`, recompute `pk_bind` and `M_hybrid`, and verify **BOTH** `Ed25519` (`sig_v2[0:64]`) and `ML-DSA-65` (`sig_v2[64:3373]`, `context=ctx`). Failure of either component **MUST** reject.

### 2.4 Password KDF (`Argon2id`, RFC 9106) & v1 PBKDF2 Migration

- **Desktop Profile (`argon2id-v2-std`)**: `m_kib = 65536` (64 MiB), `t = 3`, `p = 4`, `len = 32`, `salt = 16B` CSPRNG.
- **Mobile Profile (`argon2id-v2-mobile`)**: `m_kib = 32768` (32 MiB), `t = 3`, `p = 2`, `len = 32`, `salt = 16B` CSPRNG.
- **Decrypt Parameter Floor**: Reject any stored/received Argon2id parameters with `m_kib < 19456`, `t < 2`, `p < 1`, or `len(salt) < 16`.
- **Vault Verifier v2**:
  ```
  vault_verifier_v2 = HMAC-SHA256(derived_key, b"SERENITY_VAULT_VERIFIER_V2").hexdigest()
  ```
  Compare using constant-time `hmac.compare_digest` (or equivalent).
- **v1 PBKDF2 Migration**:
  - v1 (`PBKDF2-HMAC-SHA256`, `250,000` iterations, `16B` salt) is **read-only decrypt**.
  - On successful v1 unlock, atomically re-encrypt all vault/archive artifacts under `Argon2id` v2 and update `vault_state.json` to `kdf_version: 2` (`kdf_profile`, `m_kib`, `t`, `p`, `salt_hex`, `verifier_hash`).

### 2.5 Versioned v2 Wire & Storage Formats

#### 2.5.1 `SERENITY_ENCZ_V2` (Local Encrypted History / Queue Archives)
```
header = b"SERENITY_ENCZ_V2"(16) || flags(1) || nonce(12)
body   = zlib.compress(plaintext) if (flags & 0x01) else plaintext
aad    = b"SERENITY_ENCZ_V2"(16) || flags(1) || context_id_utf8
output = header || AES-256-GCM(key, nonce, body, aad)
```
- `flags`: `0x01` = zlib-compressed, `0x00` = raw. Reject unknown flag bits.
- `context_id_utf8`: e.g. `history:<user_id>` or `trim_pending_queue`.

#### 2.5.2 `SERENITY_SMP_V2` (P2P / DeadDrop Envelope & Invite URI v2)
Outer wire representation: `urlsafe_b64(raw_packet)` (no `=` padding).
- **Mode `0x11` (Argon2id Passphrase)**:
  ```
  header = b"SERENITY_SMP_V2\x00"(16) || 0x11(1) || uint32_be(m_kib)(4) || uint16_be(t)(2) || uint8(p)(1) || salt(16)
  aad    = header[0:40]
  output = header || nonce(12) || AES-256-GCM(key, nonce, zlib(canonical_json), aad)
  ```
- **Mode `0x12` (Hybrid KEM)**:
  ```
  header = b"SERENITY_SMP_V2\x00"(16) || 0x12(1) || kem_ct(1120) || salt(16)
  aad    = header[0:1153]
  output = header || nonce(12) || AES-256-GCM(aead_key, nonce, zlib(canonical_json), aad)
  ```
- **Inner Payload (`InterSerenityEnvelopeV2`)**: Canonical JSON containing `protocol_version: 2`, `sender_fp_v2`, `sig_v2` (signed with `ctx = "SERENITY-SIG-V2-ENVELOPE"`), message metadata, and payload.
- **Invite URI v2**:
  ```
  serenity-peer://v2/<urlsafe_b64(zlib(canonical_json))>
  ```
  Carries `IdentityPublicV2` (3,200B b64u) + `sig_v2` (3,373B b64u). **HMAC fallback is REMOVED.**
- **Legacy Read-Only Compatibility**: `.smp` v1 (`SERENITY_SMP_V1\x00`) and `.bmb` v1/v2 remain read-only decryptable; hardcoded passphrase (`SERENITY_BMB_PASSPHRASE`, `SerenityBrainukeSharedThroneKey2025!`) is deprecated and **removed on write**.

#### 2.5.3 `SERENITY_JSON_V2` (Structured JSON Hybrid Envelope)
```json
{
  "v": 2,
  "alg": "X25519-MLKEM768-HKDFSHA256-AES256GCM",
  "kid": "<fp32>",
  "salt": "<b64u16>",
  "kem_ct": "<b64u1120>",
  "nonce": "<b64u12>",
  "aad_ctx": "<ascii>",
  "ct": "<b64u>",
  "sig": {
    "alg": "Ed25519-MLDSA65",
    "kid": "<fp32>",
    "ctx": "SERENITY-SIG-V2-ENVELOPE",
    "val": "<b64u3373>"
  }
}
```
- `AAD = b"SERENITY-JSON-V2\x00" || kid_ascii || b"\x00" || aad_ctx_ascii || b"\x00" || salt(16) || kem_ct(1120)`.
- `sig.val` signs the plaintext payload (or canonical envelope body) under `SERENITY-SIG-V2-ENVELOPE` using the sender's `IdentityPrivateV2`.

#### 2.5.4 `pqc_v2:` Secret String Format (`.env`, Configs, Vaults)
```
"pqc_v2:" + urlsafe_b64(bytes([0x02, kdf_id]) || salt(16) || nonce(12) || AES-256-GCM(key, nonce, pt, aad))
```
- `aad = b"SERENITY_SECRET_V2" || bytes([0x02, kdf_id]) || salt(16) || field_ctx_utf8`
- `kdf_id`:
  - `0x01`: Argon2id-derived key.
  - `0x02`: OS-protected master key (Windows DPAPI / AndroidKeyStore / VSCode `SecretStorage`) expanded via `HKDF-SHA256(master_key, salt, b"SERENITY_SECRET_V2\x00" || field_ctx_utf8, 32)`.
- **Removed**: `pqc_v1:` `SHAKE-256` XOR fallback and MAC-only hardware entropy key derivation (`get_machine_entropy()`).

#### 2.5.5 Bifurcated Bridge Handshake (`Brainuke` <-> `SerenityDroid`, 1-RTT over HTTPS/ADB `:8443`)
- **Endpoint**: `POST /api/v2/bridge/handshake` (replaces unauthenticated `POST /api/v1/pairing/handshake` and hardcoded `defaultAuthToken`).
- **Out-of-Band Pairing Prerequisite**: QR code or ADB-provisioned single-use `pairing_otp` + pinned `fp_v2` / `IdentityPublicV2` on both sides.
- **`ClientHello`**:
  - `v`: `2`
  - `client_fp_v2`: 32-hex-char fingerprint
  - `client_nonce`: 32B (`b64u`)
  - `timestamp`: int Unix seconds (server **MUST** enforce `|now - timestamp| <= 60s`)
  - `client_eph_x25519_pk`: 32B (`b64u`)
  - `client_eph_mlkem768_pk`: 1,184B (`b64u`)
  - `kem_ct_to_master`: 1,120B (`b64u`, encapsulated to master's pinned `IdentityPublicV2`, producing `ss_static_mlkem`, `ss_static_x25519`)
  - `client_sig`: 3,373B (`b64u`, `SERENITY-SIG-V2-HANDSHAKE` over canonical `ClientHello` without `client_sig`)
- **`ServerHello`**:
  - `v`: `2`
  - `session_id`: UTF-8 session identifier
  - `server_nonce`: 32B (`b64u`)
  - `kem_ct_to_client`: 1,120B (`b64u`, encapsulated to client's ephemeral `(client_eph_x25519_pk, client_eph_mlkem768_pk)`, producing `ss_eph_mlkem`, `ss_eph_x25519`)
  - `th = SHA-256(canonical(ClientHello) || server_nonce(32) || kem_ct_to_client(1120) || session_id_utf8)` (32B)
  - `server_sig`: 3,373B (`b64u`, `SERENITY-SIG-V2-HANDSHAKE` over `th`)
- **Session Key Derivation**:
  ```
  ikm  = ss_eph_mlkem(32) || ss_eph_x25519(32) || ss_static_mlkem(32) || ss_static_x25519(32)  # 128B
  salt = client_nonce(32) || server_nonce(32)                                                    # 64B
  info = b"SERENITY-PQC-V2-BRIDGE-SESSION\x00" || th(32)
  okm  = HKDF-SHA256(ikm=ikm, salt=salt, info=info, length=104)
  ```
  Key schedule slices:
  - `c2s_key`: `okm[0:32]`
  - `s2c_key`: `okm[32:64]`
  - `c2s_iv_prefix`: `okm[64:68]` (4B)
  - `s2c_iv_prefix`: `okm[68:72]` (4B)
  - `auth_key`: `okm[72:104]` (32B)
- **Record Framing (REST Uplink & SSE Downlink)**:
  ```json
  {"v": 2, "sid": "<session_id>", "seq": N, "ct": "<b64u>"}
  ```
  - `nonce = iv_prefix(4) || uint64_be(seq)` (12B).
  - `aad = b"SERENITY-BRIDGE-V2\x00" || dir || sid_utf8 || b"\x00" || uint64_be(seq)`, where `dir` is `b"C2S"` or `b"S2C"`.
  - **Strict Monotonicity & Rekey**: Receiver **MUST** enforce `seq > last_rx_seq` (reject replay/out-of-order). Both sides **MUST** rekey after `2^20` messages or `3600s` session age.

#### 2.5.6 `SerenityDev` `:8002` Auth & Dynamic Tool Manifest
- **HTTP Request Auth Headers**:
  - `X-PQC-Sig-V2`: `b64u(sig_v2)` (`SERENITY-SIG-V2-AUTH` over `METHOD\nPATH\nTIMESTAMP\nNONCE\nSHA256_HEX(BODY)`)
  - `X-PQC-Key-ID`: `<fp_v2>`
  - `X-PQC-Timestamp`: integer Unix seconds (server **MUST** enforce `|now - ts| <= 30s`)
  - `X-PQC-Nonce`: unique per-request nonce (replay-checked within ±30s window)
  - Client keys/tokens in VS Code **MUST** be stored in `vscode.SecretStorage` (removing plaintext `serenitydev.mcpToken`).
- **Dynamic Tool Manifest (`.serenity/tools/manifest.pqc.json`)**:
  - Canonical JSON mapping tool filenames -> SHA-256 hashes, signed with `SERENITY-SIG-V2-MANIFEST`. Replaces ephemeral in-memory `_approved_tool_hashes`.
- **Brainuke Autonomous Research Artifacts**:
  - `SubagentDispatcher`, `SelfHealingIDE` patches, and `MessageBoard` posts signed with `SERENITY-SIG-V2-ARTIFACT`.

---

## 3. Complete 6-Repo Surface Migration Matrix

### 3.1 `SerenityPC`, `SerenityPC EnvM`, `SerenityPC Legacy`
*(Crypto/vault/P2P code is functionally identical across SPC, EnvM, and Legacy modulo CRLF/LF.)*

| Surface | Exact File & Line Numbers | Current v1 Mechanism | Target v2 Migration |
|---|---|---|---|
| **P2P Crypto & `.smp` / `.bmb`** | `System/serenity_mail_courier.py:348-675` (`InterSerenityEnvelope`, `SerenityMailCrypto`) | X25519+Ed25519; `sha256(ed+x)[:24]`; PBKDF2 250k; `SERENITY_SMP_V1\x00`; `.bmb` hardcoded passphrase `SERENITY_BMB_PASSPHRASE` (`L410-417`) | `IdentityPublicV2`/`IdentityPrivateV2`, `fp_v2`, `SERENITY_SMP_V2` (`0x11` Argon2id, `0x12` Hybrid KEM), `SERENITY-SIG-V2-ENVELOPE`; `.smp` v1 & `.bmb` read-only decrypt |
| **Invite URI & Transport** | `System/serenity_mail_courier.py:682-874` (`CrossStateP2PTransport`, `generate_invite_code` L754-789, `parse_invite_code` L792-814, `send_over_https` L817-873) | `serenity-peer://` w/ HMAC-SHA256 fallback (`L784`) | `serenity-peer://v2/` w/ `IdentityPublicV2` + `sig_v2`; remove HMAC fallback |
| **Mailbox SQLite** | `System/serenity_mail_courier.py:880-1164` (`SerenityMailboxVault`), `Users/<user>/serenity_mailbox.db` (`L226-227`) | Plaintext SQLite (`x25519_private_hex`, `ed25519_private_hex`, `shared_passphrase`) | Encrypt private seeds (`pqc_v2:`) & sensitive columns; `IdentityPrivateV2` |
| **MCP Client** | `System/serenity_mail_courier.py:1170-1215, 1972-2001` (`SerenityDevMCPClient`) | Bearer `SERENITY_MCP_TOKEN` to `127.0.0.1:8002/mcp` | Add `X-PQC-Sig-V2` (`SERENITY-SIG-V2-AUTH`) + `X-PQC-Key-ID` |
| **Local Vault & `.encz`** | `System/vault_manager.py:60-769` (`derive_key` L347-354, `_compute_verifier` L356-358, `encrypt_data`/`decrypt_data` L547-582, `_migrate_vault_files` L645-769) | PBKDF2 250k; `sha256(key+tag)`; `SERENITY_ENCZ_V1`; `.env` `SERENITY_*` keys (`L162-246`) | `Argon2id` (`argon2id-v2-std`), `HMAC-SHA256` verifier v2, `SERENITY_ENCZ_V2`, `pqc_v2:` env secrets, atomic v1->v2 migration |
| **Trim Queue & Guard** | `System/history_oversight.py:111+, 514-576` (`BackupGuard`, `TrimProposalQueue`) | `vault_manager.encrypt_data` (`SERENITY_ENCZ_V1`) | Automatic upgrade via `SERENITY_ENCZ_V2` (`context_id="trim_pending_queue"`) |
| **Semantic Vault** | `System/semantic_vault.py`, `Users/Default/semantic_vault.db` | Plaintext SQLite (`interaction_history`, `distilled_insights`) | Field/column encryption (`pqc_v2:`) or SQLite-level AEAD envelope |
| **UI & Main Auth** | `System/settings_tabs.py:965-966, 1327-1812`, `System/settings_ui.py:414, 525-695, 890-891, 961-1109`, `System/serenity_p2p_ui_wiring.py:546+, 750-996`, `main.py:696, 995-1045, 1129-1150, 1319-1379, 5006-5018, 13086-13289` | v1 vault modals, auto-lock, user switch | Update KDF profile display/modals for Argon2id v2 & v2 P2P invites |
| **Packaging / Hooks** | `EnvM/requirements.txt` (0B), `Tools/pre_commit_secret_check.py`, `Legacy/SerenityPC.spec:67` | EnvM `requirements.txt` empty; EnvM pre-commit omits `vault_state\.json`, `\.encz`, `\.p2p\.bak` | Sync `EnvM/requirements.txt` & `EnvM/Tools/pre_commit_secret_check.py`; `Legacy/SerenityPC.spec` already ready |

### 3.2 `Brainuke`

| Surface | Exact File & Line Numbers | Current v1 Mechanism | Target v2 Migration |
|---|---|---|---|
| **Bridge Server & Auth** | `brainuke_throne/server/main.py:113-132` (`verify_machine_token`), `:166-196` (SSE `/subscriptions/listen`), `:390-410` (`/api/v1/pairing/handshake`), `:779-797`, `:1197-1200` (`:8443`) | Unauthenticated `/api/v1/pairing/handshake`; static `SHA3-512` machine token; plaintext SSE/REST JSON; unused `WebSocket` import (`L18`) | `POST /api/v2/bridge/handshake` (OOB OTP + pinned `fp_v2`); encrypted REST/SSE record framing (`SERENITY-BRIDGE-V2`); remove v1 pairing |
| **TLS & CA Downloader** | `brainuke_throne/tls/provisioner.py:65-80` (`ensure_adb_reverse`), `:117-227` (`ensure_root_ca_and_cert`), `:230-264` (`CADownloaderServer` `:8080`) | Unauthenticated HTTP `:8080` CA download; unencrypted RSA PEMs; `cecilia_ui.py:105-111` `CERT_NONE` fallback | Pin `IdentityPublicV2` via ADB/QR; remove `CERT_NONE` fallback; deprecate unauthenticated `:8080` |
| **Android Bridge Client** | `brainuke_extension/.../MainActivity.kt:89, 103-104, 136-138`, `ThroneClient.kt:68-71, 83-105, 186-202`, `BrainukeModels.kt:8-200`, `network_security_config.xml:1-17` | Hardcoded `defaultAuthToken="<legacy-32hex-token>"`; plaintext `SharedPreferences("brainuke_prefs")` | Remove hardcoded token; BC `1.87` lightweight API; `AndroidKeyStore` master key; `POST /api/v2/bridge/handshake` + encrypted framing |
| **Offline `.bmb` & Room** | `brainuke_extension/.../MessageBoardCrypto.kt:19-149`, `BrainukeDatabase.kt:18-41` (`serenity_droid_master.db`) | Hardcoded `DEFAULT_PASSPHRASE` (`L21`); `SHA-256` key; plaintext Room DB | `SERENITY_SMP_V2` / `SERENITY_JSON_V2`; `.bmb` read-only decrypt; encrypt Room sensitive fields w/ `pqc_v2:` |
| **KeyVault & MemoryVault** | `brainuke_core/security/key_vault.py:16-114`, `brainuke_core/memory/vault.py:16-800` (`data/brainuke_master.db`) | Unused `pqc_v1:` (`SHAKE-256` XOR / MAC entropy); plaintext 32.7 MB SQLite | Implement `pqc_v2:` (`kdf_id=0x02` DPAPI); encrypt `MemoryVault` sensitive columns/payloads |
| **Research Artifacts** | `brainuke_core/cognition/subagent_dispatcher.py:56-156` (`L143-148`), `SelfHealingIDE`, `MessageBoard` | Unsigned insights/patches/posts | Sign/verify with `SERENITY-SIG-V2-ARTIFACT` |
| **Local LLM Client** | `llama_client.py:22`, `simmer_bus.py:16-188`, `deep_cook.py:8-86` | Plaintext HTTP `127.0.0.1:8081` | Loopback-only binding enforced; optional `X-PQC-Sig-V2` if exposed |

### 3.3 `SerenityDev`

| Surface | Exact File & Line Numbers | Current v1 Mechanism | Target v2 Migration |
|---|---|---|---|
| **FastAPI `:8002` Auth** | `serenity_core/api/routes.py:129-150, 1844-1858, 1979-1983`, `serenity_core/security/middleware.py:17, 26-95` | Localhost bypass; fake `X-PQC-Signature` (`SHA3-512` MAC); `Bearer`/`X-API-Key` fallback | Enforce `X-PQC-Sig-V2` (`SERENITY-SIG-V2-AUTH`), `X-PQC-Key-ID`, `X-PQC-Timestamp` (±30s), `X-PQC-Nonce` |
| **TS Extension & SecretStorage** | `src/workbench/httpClient.ts:4-76`, `src/workbench/inlineEditAndDiff.ts:185-195`, `src/extension.ts:474-484, 679, 1579`, `package.json:332-336`, `esbuild.js` | Plaintext `serenitydev.mcpToken`; sends `Bearer` only; 0 `SecretStorage` refs | Bundle `@noble/*` in `esbuild.js`; store `IdentityPrivateV2` seeds in `vscode.SecretStorage`; sign `:8002` requests |
| **MCP & Native HTTPS** | `serenity_core/mcp/server.py:240-278, 549-692`, `start_native_mcp.py:80-320` (`:8443` / `:8089`), `ide_build/serenity_main.mjs:45-225` | `verify_mcp_auth` localhost bypass; `:8089` unauthenticated CA HTTP; `/api/shutdown` unauthenticated | Require `X-PQC-Sig-V2` on MCP/shutdown; pin `IdentityPublicV2` for `:8443` |
| **JetBrains Plugin** | `jetbrains-plugin/src/main/kotlin/SerenityDevAction.kt:73-82`, `build.gradle.kts:15` | Plain HTTP `localhost:8002/ask` w/ `X-API-Key` + `Bearer` | Add `bcprov-jdk18on:1.87` + `X-PQC-Sig-V2` signing |
| **Dynamic Tools** | `serenity_core/tools/dynamic_tools.py:27-55, 132-182`, `serenity_core/tools/approval.py:42-138`, `src/workbench/commandApproval.ts:26-101` | Ephemeral in-memory `_approved_tool_hashes` | Persist `.serenity/tools/manifest.pqc.json` signed with `SERENITY-SIG-V2-MANIFEST` |
| **Vault, `.env` & LTM** | `serenity_core/security/vault.py:20-269`, `seal_secrets.py:14-120`, `encrypt_key.py:1-33`, `startup.py:97-131`, `semantic_vault.py`, `state.py:278+` | `pqc_v1:` (`SHAKE-256` XOR fallback, MAC entropy); `session_state.pqc` non-rotating key; plaintext `semantic_vault.db` | `pqc_v2:` (`kdf_id=0x02` DPAPI + HKDF); real key rotation on `/api/session/rotate`; encrypt `semantic_vault.db` |

### 3.4 `SerenityDroid`

| Surface | Exact File & Line Numbers | Current v1 Mechanism | Target v2 Migration |
|---|---|---|---|
| **Build & Dependencies** | `gradle/libs.versions.toml`, `app/build.gradle.kts:11-86`, `serenity_npu/build.gradle.kts`, `app/proguard-rules.pro:1-21` | Zero crypto dependencies; no ProGuard keep rules for BC | Add `org.bouncycastle:bcprov-jdk18on:1.87` to `libs.versions.toml` & `app/build.gradle.kts`; add BC keep rules |
| **Local Storage & Backup** | `app/src/main/java/com/example/serenitydroid/data/SettingsRepository.kt:71, 144-184`, `ChatViewModel.kt:948-1075`, `AndroidManifest.xml:5-17`, `res/xml/backup_rules.xml`, `data_extraction_rules.xml` | Plaintext `SharedPreferences`; plaintext `filesDir/sessions/<id>.json`; `allowBackup="true"` | `AndroidKeyStore` AES-256-GCM master key (`gallery/data/DataStoreRepository.kt:90-245` pattern) + `pqc_v2:` (`kdf_id=0x02`); `Argon2id` mobile profile (`32768 KiB, t=3, p=2`); set `allowBackup="false"` |
| **Bridge & P2P Courier** | *Absent in `:app` & `:serenity_npu`* | None implemented | Implement `POST /api/v2/bridge/handshake` + encrypted REST/SSE + `SERENITY_SMP_V2` / `SERENITY_JSON_V2` via BC lightweight API |
| **External Network** | `net/GoogleDriveDownloader.kt:13-120`, `serenity_md_viewer/MdViewerActivity.kt:143` | Platform default TLS; CDN `marked.min.js` | Keep platform TLS for Drive; bundle `marked.min.js` locally or enforce SRI |

---

## 4. v1 -> v2 Migration, Fallback, Atomicity & Downgrade-Resistance Rules

1. **Write-v2-Only Policy**: All new keys, envelopes, vault files, secrets, invites, and manifests **MUST** be written exclusively in v2 formats (`Argon2id`, `SERENITY_ENCZ_V2`, `SERENITY_SMP_V2`, `SERENITY_JSON_V2`, `pqc_v2:`, `serenity-peer://v2/`).
2. **Read-Only v1 Decrypt (Storage Only)**:
   - `VaultManager` (`PBKDF2-HMAC-SHA256`, `SERENITY_ENCZ_V1`) and `SerenityMailCrypto` (`SERENITY_SMP_V1\x00`, `.bmb` v1/v2) **MAY** decrypt legacy v1 files at rest for migration.
   - On successful v1 vault unlock, immediately perform an atomic re-encryption (`temp_file.write` -> `fsync` -> `os.replace`, guarded by `BackupGuard`) to `Argon2id` v2 and `SERENITY_ENCZ_V2`, updating `vault_state.json` (`kdf_version: 2`).
3. **Strict Downgrade Rejection (Wire & Auth)**:
   - **MUST REJECT** v1 pairing (`/api/v1/pairing/handshake`), hardcoded `defaultAuthToken`, hardcoded `.bmb` passphrases on write, `serenity-peer://` v1 HMAC-fallback invites, `pqc_v1:` `SHAKE-256` XOR fallback, and unsigned dynamic tools.
   - **MUST REJECT** any `Argon2id` parameters below `m_kib=19456, t=2, p=1, len(salt)=16`.
   - **MUST REJECT** any `HybridSigV2` where either `Ed25519` or `ML-DSA-65` fails, or any `HybridKEMV2` where `ss_x25519` is all-zeros.
   - **MUST REJECT** bridge/auth timestamps outside `±60s` (bridge) or `±30s` (SerenityDev `:8002`), and non-monotonic `seq` numbers.

---

## 5. Persona & Thought-Channel Isolation Boundary Table

**MANDATORY RULE**: Explicit user permission is required before editing any persona logic. The files below **MUST NOT** be modified during PQC migration unless explicitly authorized. Crypto/storage layers wrap serialized outputs *externally* without altering prompt construction, persona weights, VAD/affect math, or thought-channel tag parsing.

| Repo | Flagged File(s) & Symbols | Boundary / Isolation Rule |
|---|---|---|
| **SPC / EnvM / Legacy** | `System/serenity_mail_courier.py:385-388` (`is_isolated_thought`), `:1218-1228, 1493-1551, 1766-1861` (`Level2CourierAgent`, `cecilia_p2p_mode`, `influence_weight=0.25`) | Envelope crypto wraps serialized `InterSerenityEnvelopeV2` bytes only; do not alter courier persona routing or influence weights. |
| **SPC / EnvM / Legacy** | `System/serenity_p2p_ui_wiring.py:212-309, 411-429, 642-680` (`PERSONA_SECONDARY_COLORS`, `cecilia_p2p_mode_var`) | UI P2P modals only; leave persona colors/mode logic untouched. |
| **SPC / EnvM / Legacy** | `System/history_oversight.py:627-680` (`strip_thought_tags`, `_emit_thought`, `Cecilia Trim Critique Thought`) | Only `TrimProposalQueue` (`L514-576`) upgrades via `VaultManager.encrypt_data` (`SERENITY_ENCZ_V2`). |
| **SPC / EnvM / Legacy** | `System/semantic_vault.py:50-117, 299-363` (`ingest_interaction`, `simmer`), `System/vault_manager.py:327-338` (`has_full_repo_read_access`) | Encrypt `thought_stream`/`final_response` columns transparently; do not alter `simmer()` or autonomy gating. |
| **Brainuke** | `brainuke_core/affect/engine.py`, `brainuke_core/affect/state.py`, `brainuke_core/cognition/orchestrator.py` (`CECILIA_CORE_PROMPT` L11-17, L62-455), `thought_channel.py`, `thought_isolation.py`, `protocol/schema.py:89-92`, `serenity_resources.py:385-485+`, `cecilia_ui.py` | **ZERO edits.** Transport/storage layers encrypt/sign serialized JSON payloads only. |
| **Brainuke (`brainuke_extension`)** | `ThoughtIsolator.kt:7-83`, `BrainukeModels.kt:241-287` (`ModelType`, `strictThoughtIsolation`) | **ZERO edits.** `ThroneClient` encrypts/decrypts JSON frames at the transport boundary. |
| **SerenityDev** | `serenity_core/inference/formatting.py`, `serenity_core/orchestrator/engine.py:243-381, 605-615, 869-933` (`StreamingThoughtFilter`), `src/workbench/chatWebviewHtml.ts:71-77, 738-964, 1126-1132`, `src/extension.ts:487-500, 696, 1605-1606` | **ZERO edits.** Auth/IPC layer signs HTTP requests and encrypts vaults without touching streaming thought filters. |
| **SerenityDroid** | `model/Persona.kt:6-18`, `ChatViewModel.kt:135-154`, `engine/InferenceManager.kt:106-123, 656-690`, `ui/SerenityHomeScreen.kt:737-795`, `ControlTagStrippingTest.kt:19-21` | **ZERO edits** to persona/thought parsing. `ChatViewModel` session persistence (`L948-1075`) encrypts serialized session JSON at rest only. |

---

## 6. Isolated Wave Execution Plan

Each wave executes in isolated branches/workspaces and **MUST** pass `Docs/pqc_test_vectors.json` cross-runtime KATs before merging.

### Wave 1 (W1): Core PQC Primitives, KDF & Local Vaults
- **Deliverables**:
  - Python shared `pqc_v2` module (`IdentityPublicV2`, `IdentityPrivateV2`, `fp_v2`, `HybridKEMV2`, `HybridSigV2`, `Argon2id`, `SERENITY_ENCZ_V2`, `pqc_v2:`) deployed to `SPC`, `EnvM`, `Legacy`, `Brainuke`, `SerenityDev`.
  - TypeScript `@noble/post-quantum@0.7.1` + `@noble/curves@2.4.0` + `@noble/hashes@2.4.0` core module in `SerenityDev` (verified via `esbuild`).
  - Android `org.bouncycastle:bcprov-jdk18on:1.87` lightweight API module in `SerenityDroid` (+ `brainuke_extension`) + ProGuard rules.
  - `Argon2id` + `SERENITY_ENCZ_V2` + `pqc_v2:` in `VaultManager` (`SPC`/`EnvM`/`Legacy`), `SerenityKeyVault` (`SerenityDev`), `KeyVault` (`Brainuke`), and `SettingsRepository`/`ChatViewModel` (`SerenityDroid`, `allowBackup="false"`).
- **Gate**: 100% pass on `Docs/pqc_test_vectors.json` across all 5 runtime configurations (`cryptography 50.0.0`, `cryptography 49.0.0`, `OPENSSL_ia32cap=0`, Node `@noble`, Java `bcprov-jdk18on:1.87`).

### Wave 2 (W2): Wire Protocols, P2P Courier & Bridge Handshake
- **Deliverables**:
  - `SERENITY_SMP_V2` (`0x11` & `0x12`), `SERENITY_JSON_V2`, and `serenity-peer://v2/` in `serenity_mail_courier.py` (`SPC`/`EnvM`/`Legacy`) and `SerenityDroid`.
  - `POST /api/v2/bridge/handshake` + encrypted REST/SSE record framing (`SERENITY-BRIDGE-V2`) in `Brainuke` (`main.py`) and `SerenityDroid`/`brainuke_extension` (`ThroneClient.kt`).
  - `SerenityDev` `:8002` `X-PQC-Sig-V2` auth middleware + `vscode.SecretStorage` migration + JetBrains plugin `X-PQC-Sig-V2` + `SerenityDevMCPClient` `X-PQC-Sig-V2`.
- **Gate**: End-to-end 1-RTT bridge handshake + encrypted SSE/REST loopback tests; `:8002` auth & replay-rejection tests; P2P `.smp` v2 cross-decrypt tests.

### Wave 3 (W3): Signed Manifests/Artifacts, SQLite At-Rest Encryption & Downgrade Lockout
- **Deliverables**:
  - `.serenity/tools/manifest.pqc.json` (`SERENITY-SIG-V2-MANIFEST`) in `SerenityDev` (`dynamic_tools.py`).
  - `SERENITY-SIG-V2-ARTIFACT` signing/verification in `Brainuke` (`subagent_dispatcher.py`, `SelfHealingIDE`, `MessageBoard`).
  - SQLite/Room at-rest encryption for `serenity_mailbox.db`, `semantic_vault.db`, `brainuke_master.db`, `serenity_droid_master.db`.
  - Atomic v1 -> v2 vault migration verification + full removal of v1 pairing, hardcoded tokens/passphrases, `pqc_v1:` XOR fallback, and unauthenticated localhost bypasses.
  - Sync `EnvM/requirements.txt` and `EnvM/Tools/pre_commit_secret_check.py`.
- **Gate**: Full regression suites across all 6 repos + negative downgrade/tamper test suite.
