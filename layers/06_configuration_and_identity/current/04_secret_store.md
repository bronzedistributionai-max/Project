# 04 — Secret Store (`secret_store.py`)

> **ملاحظة الملكية**: `utils/secret_store.py` (662 سطر) = **مَلكية مُشْتَرَكة** بين Configuration & Identity (token at-rest = identity material) و Communication (security support للـ pairing/auth flows). حُلِّل أيضاً في Communication/current. هنا تَحليل من زاوية Identity.

## 1. الغرض

3-tier token encryption:
- **Tier 1 (Windows)**: DPAPI + per-install entropy.
- **Tier 2**: Fernet (AES-128-CBC + HMAC-SHA256) + scrypt-derived key.
- **Tier 3**: plaintext + WARNING.

Self-describing prefixes (`dpapi:`، `fernet:`) → transparent dispatch on decrypt.

## 2. الفكرة الأساسية

### 2.1 Token at-rest = identity material
Bearer token encrypted في app_config.json. **Token presence (decrypted successfully) = sole identity proof** (single-user desktop app).

### 2.2 3-tier degradation
- DPAPI available (Windows + pywin32) → Tier 1.
- Cryptography lib available → Tier 2.
- Else → Tier 3 + WARNING.

### 2.3 Self-describing prefixes
- `dpapi:<base64>` → Tier 1.
- `fernet:<base64>` → Tier 2.
- No prefix → plaintext / legacy.

decrypt() dispatches على prefix. encrypt() prefers highest available tier.

### 2.4 F-004 entropy lock invariant (CRITICAL)
Entire `_get_or_create_entropy()` body MUST run تحت `_entropy_lock`. **DO NOT optimize fast-path** — race condition could orphan entropy.

### 2.5 F-27 per-install entropy
32-byte random file `.secret_entropy.bin` في BASE_DIR. passed as DPAPI `pOptionalEntropy`. mitigates SS-01 LOCAL_MACHINE scope risk.

### 2.6 F-027 cache-integrity check
SHA-256 hash of entropy file checked على every call. mismatch → invalidate + log CRITICAL + re-read.

### 2.7 SS-01 LOCAL_MACHINE scope
DPAPI `CRYPTPROTECT_LOCAL_MACHINE` flag (0x4) — any local user can decrypt. Trade-off:
- **Eliminates**: service-account-can't-decrypt-user-token operational failure.
- **Adds risk**: same-machine local user reads token if reads app_config.json.
- **Mitigation**: F-27 entropy file + LOCALAPPDATA ACL (user-only).

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
def encrypt(plaintext: str) → str:
    """Encrypt plaintext. Returns prefixed string."""

def decrypt(value: str) → str:
    """Decrypt prefixed string. Plaintext pass-through."""

def is_encrypted(value: str) → bool:
    """Check لو value carries prefix."""
```

### 3.2 encrypt() flow

```python
def encrypt(plaintext):
    if _dpapi_available():
        return f"dpapi:{_dpapi_encrypt(plaintext)}"
    elif _cryptography_available():
        return f"fernet:{_fernet_encrypt(plaintext)}"
    else:
        logger.warning("plaintext fallback — install pywin32 or cryptography")
        return plaintext  # Tier 3
```

### 3.3 decrypt() dispatch

```python
def decrypt(value):
    if value.startswith('dpapi:'):
        return _dpapi_decrypt(value[6:])
    elif value.startswith('fernet:'):
        return _fernet_decrypt(value[7:])
    else:
        return value  # plaintext / legacy
```

### 3.4 DPAPI Tier 1 (lines 56-100)

```python
import win32crypt

def _dpapi_encrypt(plaintext):
    entropy = _get_or_create_entropy()  # F-27
    encrypted_blob = win32crypt.CryptProtectData(
        plaintext.encode(),
        '',                           # description
        entropy,                       # pOptionalEntropy (F-27)
        None, None,
        win32crypt.CRYPTPROTECT_LOCAL_MACHINE   # SS-01 flag 0x4
        | win32crypt.CRYPTPROTECT_AUDIT,
    )
    return base64.b64encode(encrypted_blob).decode()

def _dpapi_decrypt(blob_b64):
    blob = base64.b64decode(blob_b64)
    entropy = _get_or_create_entropy()
    try:
        decrypted = win32crypt.CryptUnprotectData(blob, entropy, None, None, 0)
        return decrypted[1].decode()
    except Exception:
        # Legacy fallback (pre-F-27 envelopes carry no entropy)
        decrypted = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
        logger.info("legacy DPAPI envelope decrypted; will re-encrypt على next save")
        return decrypted[1].decode()
```

### 3.5 F-004 entropy lock invariant (lines 115-294)

```python
_entropy_lock = threading.Lock()
_entropy_cache: bytes | None = None
_entropy_cache_hash: str | None = None  # F-027 SHA-256 of file content

def _get_or_create_entropy() → bytes:
    """
    F-004 INVARIANT: Entire body MUST run under _entropy_lock.
    DO NOT optimize fast-path that reads cache outside lock.
    
    Pre-fix race:
    - Thread A: cache empty → enter lock → write file X
    - Thread B: cache empty → enter lock (after A) → reads X → returns X
      ✅ correct
    
    Bug pre-F-004:
    - Thread A: cache empty → write file X → cache = X
    - Thread B: cache empty (raced with A) → write file Y (overwrites X) → cache = Y
    - Thread A returns X (orphan)، Thread B returns Y، disk has Y.
    - Token encrypted by Thread A with X is unrecoverable.
    
    Fix: lock entire body. Thread B waits, sees cache populated, returns matching bytes.
    """
    with _entropy_lock:
        # F-027: cache-integrity check
        if _entropy_cache is not None:
            current_hash = _hash_entropy_file()
            if current_hash != _entropy_cache_hash:
                logger.critical('entropy file mismatch — invalidating cache')
                global _entropy_cache, _entropy_cache_hash
                _entropy_cache = None
                _entropy_cache_hash = None
        
        if _entropy_cache is not None:
            return _entropy_cache
        
        # Read or create
        if entropy_file.exists():
            data = entropy_file.read_bytes()
            if len(data) != 32:
                logger.error('entropy file corrupt (wrong size) — falling back to no-entropy')
                _entropy_cache = None
                return None  # Caller falls back to no-entropy DPAPI path
            _entropy_cache = data
        else:
            # Generate
            _entropy_cache = secrets.token_bytes(32)
            entropy_file.write_bytes(_entropy_cache)
            
            # F-027 verify post-write (AV may modify on write)
            on_disk = entropy_file.read_bytes()
            if on_disk != _entropy_cache:
                # AV filter driver wrote different bytes
                _entropy_cache = on_disk  # bind to disk
                logger.critical('post-write entropy mismatch — bound to disk')
        
        _entropy_cache_hash = hashlib.sha256(_entropy_cache).hexdigest()
        return _entropy_cache
```

### 3.6 Fernet Tier 2 (lines 415-485)

```python
from cryptography.fernet import Fernet

def _fernet_encrypt(plaintext):
    salt = secrets.token_bytes(16)
    password = _machine_fingerprint()  # hostname + getpass.getuser()
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    fernet_key = base64.urlsafe_b64encode(key)
    cipher = Fernet(fernet_key)
    encrypted = cipher.encrypt(plaintext.encode())
    return base64.b64encode(salt + encrypted).decode()

def _machine_fingerprint() → str:
    return f"{platform.node()}:{getpass.getuser()}"
```

### 3.7 Plaintext Tier 3 (lines 23-26، 553-559)

```python
if not _cryptography_available():
    logger.warning(
        'No encryption available. Token stored as plaintext. '
        'Install pywin32 (Windows) or cryptography لـ at-rest encryption.'
    )
    return plaintext  # no prefix
```

### 3.8 Legacy DPAPI envelope compat (lines 589-620)

```python
def _dpapi_decrypt(blob_b64):
    try:
        # F-27 path: with entropy
        return win32crypt.CryptUnprotectData(blob, entropy, ...)
    except Exception:
        # Pre-F-27 envelope (no entropy)
        decrypted = win32crypt.CryptUnprotectData(blob, None, ...)
        logger.info('legacy envelope; will re-encrypt على next save')
        return decrypted
```

Backward-compatible forward migration: على next save، token re-encrypted with entropy (transparent upgrade).

### 3.9 SS-01 trade-off justification (lines 58-75)

```python
# CRYPTPROTECT_LOCAL_MACHINE (0x4) vs default (per-user)
#
# Per-user (default):
#   - Bound to specific Windows user profile.
#   - Service account / different user CANNOT decrypt.
#   - More restrictive.
#
# LOCAL_MACHINE (0x4):
#   - Bound to machine، any local user can decrypt.
#   - Service-account-friendly.
#   - Trade-off: same-machine local attacker reads token if reads app_config.json.
#
# Mitigation: F-27 per-install entropy file (LOCALAPPDATA ACL, user-only).
# Without entropy file (or read access), DPAPI decrypt fails.
```

### 3.10 F-027 entropy file integrity (lines 296-325)

```python
# Cache-integrity check on every call:
current_hash = _hash_entropy_file()
if current_hash != _entropy_cache_hash:
    # File changed since last cache populated:
    # - Tampering by attacker.
    # - Restore from backup.
    # - Operator manual edit.
    logger.critical('entropy file mismatch detected')
    _entropy_cache = None
    # Re-read in next branch
```

## 4. القواعد والضمانات

### 4.1 F-004 entropy lock invariant
**الضمان**: 2 concurrent first-time callers receive IDENTICAL bytes matching on-disk file.
**Tripwires**: 
- DO NOT loosen entropy lock.
- DO NOT add fast-path that reads cache outside lock.
- DO NOT split lock across check + write.
**لو ضاع**: orphan entropy bytes → tokens unrecoverable.

### 4.2 F-27 per-install entropy
**الضمان**: SS-01 LOCAL_MACHINE scope mitigated.
**لو ضاع**: same-machine attacker decrypts token easily.

### 4.3 F-027 cache-integrity check
**الضمان**: tampering / restore detected mid-process.
**لو ضاع**: cached stale bytes used.

### 4.4 SS-01 LOCAL_MACHINE justified
**الضمان**: service-account scenarios work.
**Trade-off**: requires LOCALAPPDATA ACL discipline.

### 4.5 Self-describing prefixes
**الضمان**: clean degradation (DPAPI → Fernet → plaintext).
**لو ضاع**: cross-tier confusion.

### 4.6 Legacy envelope compat
**الضمان**: pre-F-27 saved tokens decryptable.
**لو ضاع**: upgrade path broken.

### 4.7 Forward migration على next save
**الضمان**: legacy tokens transparently upgraded.

### 4.8 Tier 3 plaintext WARNING
**الضمان**: operator visibility.
**Trade-off**: degraded posture acceptable في dev.

### 4.9 Post-write entropy verification
**الضمان**: AV interference detected.

### 4.10 Entropy file corruption handling
**الضمان**: wrong-size file → log + fall back to no-entropy DPAPI.

## 5. الـ Edge cases المُعالَجة

- DPAPI unavailable على Windows → fall back to Fernet.
- Fernet unavailable → plaintext + WARNING.
- Entropy file corrupted (wrong size) → reject + log + fall back.
- Entropy file lost mid-process → F-027 cache-integrity check triggers re-read.
- Post-write entropy mismatch (AV) → bind cache to disk + log CRITICAL.
- Pre-F-27 envelope → fallback path (no entropy) → re-encrypt على next save.
- Concurrent first-time entropy access → F-004 lock serializes.
- NTP backward step → not handled (Fernet/scrypt deterministic; clock not used).
- machine_fingerprint changes (hostname rename) → Fernet decrypt fails → plaintext fallback (rare).
- Token preserves across DPAPI identity changes (cross-process، different Windows users) → SRV-10 in app_config (skip_token_reencrypt=True).

## 6. التَعقيدات

- 662 سطر — moderate-large.
- 3-tier dispatch + entropy management.
- F-004 entropy lock invariant = high-stakes (subtle bugs corrupt all blobs).
- F-027 cache integrity adds complexity.
- pywin32 dependency على Windows.
- Multiple cipher libraries (cryptography for Fernet).
- SS-01 trade-off documented + justified.

## 7. كسور الحدود

### 7.1 secret_store → utils.helpers
- imports BASE_DIR for entropy file path.
- acceptable cross-cutting.

### 7.2 secret_store → win32crypt + cryptography.fernet
- platform-specific imports.
- Tier 1 + Tier 2 dispatch.

### 7.3 secret_store → no project modules
- standalone primitive.
- Role model.

### 7.4 Consumed by app_config (Identity)
- encrypt على save.
- decrypt على load.
- is_encrypted check.

### 7.5 Consumed by Communication (indirect via app_config)
- token = bearer token = primary auth material.
- TLS fingerprint stored separately (in app_config).

## 8. الدليل المختصر

**File**: `utils/secret_store.py` (662 سطر).

**Public surface**: encrypt, decrypt, is_encrypted.

**State**: `_entropy_cache`, `_entropy_cache_hash`, `_entropy_lock`.

**Constants**:
- DPAPI flag `CRYPTPROTECT_LOCAL_MACHINE = 0x4`.
- DPAPI flag `CRYPTPROTECT_AUDIT`.
- Fernet scrypt: N=2^14, r=8, p=1, dklen=32.
- Entropy file size: 32 bytes.

**Markers**: SS-01، F-004، F-27 / F-027، error.md #24.

**Key tests pinned**:
- `test_F004_concurrent_first_call_returns_identical_bytes_matching_disk`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- 3-tier degradation (DPAPI → Fernet → plaintext).
- Self-describing prefixes pattern.
- F-004 entropy lock invariant (CRITICAL، tripwire-protected).
- F-27 per-install entropy.
- F-027 cache-integrity check.
- SS-01 LOCAL_MACHINE justification.
- Legacy envelope compat.
- Forward migration على save.
- Post-write verification.
- Tier 3 WARNING visibility.

### 9.2 ما لا يَنتقل بشكله الحالي
- Module-level globals (`_entropy_cache`، `_entropy_cache_hash`، `_entropy_lock`).
- pywin32 dependency على Windows (DPAPI Tier 1).
- Hardcoded scrypt parameters.
- Tier 3 plaintext fallback (security WARNING-only).
- Hardcoded file path (`.secret_entropy.bin`).

### 9.3 ما هو غير مَحسوم
- شَكل الـ key encryption (DPAPI/Fernet vs HSM vs cloud KMS vs OS keychain).
- شَكل الـ entropy distribution (per-install file vs hardware vs server-issued).
- شَكل الـ tier degradation (graceful fallback vs strict).
- شَكل الـ cross-platform support (Windows DPAPI replacement).
- شَكل الـ key rotation (manual vs automatic vs cloud-managed).
- هل HSM / smartcard support يُضاف؟
- هل cloud secret manager (AWS KMS، Azure Key Vault) يُدعَم؟
- هل per-tenant entropy لـ multi-tenant deployments؟

### 9.4 Ownership Note
secret_store مَلكية مُشْتَرَكة:
- **Configuration & Identity** (token at-rest = identity material).
- **Communication / Security** (auth + pairing).

في `future/`، single owner يَجِب أن يُحَدَّد. الطبقة الأخرى تَلتزم بالـ contract (encrypt/decrypt/is_encrypted) لكن التنفيذ في طبقة واحدة فقط.
