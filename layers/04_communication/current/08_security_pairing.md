# 08 — Security + Pairing (`tls_cert.py` + `secret_store.py` + `invite.py`)

## 1. الغرض

3 ملفات يَتعاونون لـ secure deployment:
- **`tls_cert.py`** (582 سطر) — auto-generate self-signed RSA-2048 certs.
- **`secret_store.py`** (662 سطر) — DPAPI/Fernet/plaintext token encryption (3-tier).
- **`invite.py`** (497 سطر) — `tradem://v1/` URI codec للـ pairing.

## 2. الفكرة الأساسية

### 2.1 No CA-chain — fingerprint pinning
TrademarkMonitor لا يُتَوَقَّع تَحويل عملاء إلى CA store. بدلاً من ذلك:
- Server يُولِّد self-signed cert.
- Operator يُشارِك SHA-256 fingerprint مع clients.
- Client يَحْفَظ fingerprint + يَستخدم `urllib3.assert_fingerprint`.
- Cert rotation = fingerprint rotation = re-pairing.

### 2.2 Token at rest = 3-tier encryption
- **Tier 1 (Windows)**: DPAPI LOCAL_MACHINE + per-install entropy (F-27).
- **Tier 2**: Fernet (AES-128-CBC + HMAC-SHA256) مع scrypt-derived key.
- **Tier 3**: plaintext + WARNING (lowest preference).

### 2.3 Pairing = self-describing URI
```
tradem://v1/?h=server&p=8765&t=token...&f=aabbcc...&e=1735689600&g=hmac...&c=crc32
```

Layers of protection:
- **CRC32** (`c=`) — paste truncation.
- **HMAC** (`g=`) — tampering (especially `e=` expiry rebinding).
- **Expiry** (`e=`) — TTL.
- **Rate limit** — clipboard hijacker DoS.

### 2.4 Discovery + pairing separation
- LAN discovery (`lan_discovery.py`) = unauthenticated UDP. Anyone learns server exists.
- Pairing (`invite.py`) = authenticated handshake — token transferred securely via shared invite.

## 3. السلوكيات الموجودة — `tls_cert.py`

### 3.1 Public surface

| Function | الغرض |
|----------|-------|
| `is_available()` → bool | `cryptography` package importable |
| `ensure_self_signed_cert(advertise_host)` → tuple[Path, Path] \| None | generate أو reuse |
| `validate_cert_key_pair(cert_path, key_path)` → None (raises) | 3-step validation |
| `certificate_fingerprint(cert_path)` → str | SHA-256 hex |

### 3.2 ensure_self_signed_cert (idempotent)

```python
def ensure_self_signed_cert(advertise_host):
    if not is_available():
        return None  # cryptography missing — caller falls back to HTTP
    
    cert_path, key_path = _resolve_paths()
    
    if cert_path.exists() and key_path.exists():
        try:
            validate_cert_key_pair(cert_path, key_path)
            return (cert_path, key_path)  # reuse
        except TLSValidationError:
            logger.warning('existing cert/key invalid - regenerating')
    
    # Generate new
    cert, key = _generate_cert_keypair(advertise_host)
    
    # TLS-01: round-trip verification BEFORE returning
    _write_files(cert_path, key_path, cert, key)
    try:
        validate_cert_key_pair(cert_path, key_path)
    except TLSValidationError:
        cert_path.unlink()
        key_path.unlink()
        raise
    
    # F-29: race-free config update
    app_config.update_atomic(...)
    
    return (cert_path, key_path)
```

### 3.3 SAN construction (TLS-02 + SRV-12)

```python
sans = []

# TLS-02: lowercase DNS names
sans.append(x509.DNSName(advertise_host.lower()))
sans.append(x509.DNSName(socket.gethostname().lower()))
sans.append(x509.DNSName('localhost'))

# SRV-12: IPAddress SANs لو advertise_host هو IP literal
if is_ip_literal(advertise_host):
    sans.append(x509.IPAddress(ipaddress.ip_address(advertise_host)))

sans.append(x509.IPAddress(ipaddress.ip_address('127.0.0.1')))
sans.append(x509.IPAddress(ipaddress.ip_address('::1')))
```

Dedup case-insensitively.

### 3.4 TLS-01 round-trip verification

```python
# After writing files:
loaded_cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
loaded_key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)

# Public key match check:
if loaded_cert.public_key().public_numbers() != loaded_key.public_key().public_numbers():
    raise TLSValidationError('cert/key public key mismatch')
```

Pre-fix: broken cert+key pair returned to caller → mysterious TLS handshake failures.

### 3.5 F-002 validate_cert_key_pair (3-step)

```python
def validate_cert_key_pair(cert_path, key_path):
    # 1. File exists + non-empty
    if not cert_path.is_file() or cert_path.stat().st_size == 0:
        raise TLSValidationError('cert file missing or empty')
    if not key_path.is_file() or key_path.stat().st_size == 0:
        raise TLSValidationError('key file missing or empty')
    
    # 2. PEM parse
    if not is_available():
        return  # cryptography missing — skip cryptographic checks
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    except Exception as e:
        raise TLSValidationError(f'cert parse failed: {e}') from e
    
    # 3. Key match
    try:
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    except Exception as e:
        raise TLSValidationError(f'key parse failed: {e}') from e
    
    if cert.public_key().public_numbers() != key.public_key().public_numbers():
        raise TLSValidationError('cert/key public key mismatch')
```

Specific error messages لـ operator debugging.

### 3.6 Certificate fingerprint
```python
def certificate_fingerprint(cert_path) → str:
    der_bytes = cert.public_bytes(serialization.Encoding.DER)
    return hashlib.sha256(der_bytes).hexdigest()
```

Used للـ pinning. Returned to operator via /diagnostic.

### 3.7 F-29 atomic config write
```python
app_config.update_atomic(
    cert_path_key=cert_path,
    cert_fingerprint_key=fingerprint,
)
```
Race-free vs concurrent reads/writes.

## 4. السلوكيات الموجودة — `secret_store.py`

### 4.1 Public surface

| Function | الغرض |
|----------|-------|
| `encrypt(plaintext)` → str | self-describing prefix |
| `decrypt(value)` → str | dispatch on prefix |
| `is_encrypted(value)` → bool | check |

### 4.2 Self-describing prefixes

```
"dpapi:..." → DPAPI (Windows Tier 1)
"fernet:..." → Fernet (Tier 2)
no prefix    → plaintext (Tier 3 with WARNING)
```

### 4.3 DPAPI (Tier 1، Windows only)
```python
import win32crypt

def _dpapi_encrypt(plaintext):
    entropy = _get_or_create_entropy()  # F-27 per-install entropy
    encrypted_blob = win32crypt.CryptProtectData(
        plaintext.encode(),
        '',  # description
        entropy,
        None, None,
        win32crypt.CRYPTPROTECT_LOCAL_MACHINE | win32crypt.CRYPTPROTECT_AUDIT,
    )
    return f"dpapi:{base64.b64encode(encrypted_blob).decode()}"
```

**SS-01**: LOCAL_MACHINE scope (any local user can decrypt). Acceptable لأن LOCALAPPDATA ACL مُقَيَّد.
**F-27**: per-install entropy raises bar against same-machine attacker.

### 4.4 F-27 entropy management (CRITICAL)

```python
_entropy_lock = threading.Lock()
_entropy_cache: bytes | None = None
_entropy_cache_hash: str | None = None  # SHA-256 of entropy file content

def _get_or_create_entropy():
    # F-004 INVARIANT: entire body under _entropy_lock
    with _entropy_lock:
        # Check cache
        if _entropy_cache is not None:
            # F-27: cache-integrity check
            current_hash = _hash_entropy_file()
            if current_hash != _entropy_cache_hash:
                # File changed — invalidate cache
                logger.critical('entropy file mismatch detected')
                _entropy_cache = None
        
        if _entropy_cache is not None:
            return _entropy_cache
        
        # Read or create
        if entropy_file.exists():
            _entropy_cache = entropy_file.read_bytes()
            if len(_entropy_cache) != 32:
                logger.error('entropy file corrupt - falling back to no-entropy')
                _entropy_cache = None
                return None
        else:
            # Generate
            _entropy_cache = secrets.token_bytes(32)
            entropy_file.write_bytes(_entropy_cache)
            
            # Verify post-write
            on_disk = entropy_file.read_bytes()
            if on_disk != _entropy_cache:
                # AV filter driver wrote different bytes
                _entropy_cache = on_disk  # bind to disk
                logger.critical('post-write entropy mismatch — bound to disk')
        
        _entropy_cache_hash = hashlib.sha256(_entropy_cache).hexdigest()
        return _entropy_cache
```

**F-004 invariant** (lines 238-294): entire body MUST run under `_entropy_lock`. Two concurrent callers MUST receive identical bytes matching on-disk file.

**Tripwires**:
- DO NOT move cache-integrity check outside lock.
- DO NOT move generate branch outside lock.
- DO NOT replace with "fast path" reading cache outside lock.
- DO NOT assume entropy file never changes mid-process.

### 4.5 Fernet (Tier 2)
```python
def _fernet_encrypt(plaintext, password):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    fernet_key = base64.urlsafe_b64encode(key)
    cipher = Fernet(fernet_key)
    encrypted = cipher.encrypt(plaintext.encode())
    return f"fernet:{base64.b64encode(salt + encrypted).decode()}"
```

Used على non-Windows أو لو DPAPI fails.

### 4.6 Plaintext fallback (Tier 3)
```python
if not Fernet_available:
    logger.warning('storing token as plaintext - install cryptography for encryption')
    return plaintext  # no prefix
```

Stored as-is. WARNING emitted (visible في logs + Settings dialog).

### 4.7 Decrypt dispatch
```python
def decrypt(value):
    if value.startswith('dpapi:'):
        return _dpapi_decrypt(value[6:])
    if value.startswith('fernet:'):
        return _fernet_decrypt(value[7:])
    return value  # plaintext pass-through
```

### 4.8 Legacy DPAPI envelope (no entropy)
```python
def _dpapi_decrypt(blob):
    entropy = _get_or_create_entropy()
    try:
        return win32crypt.CryptUnprotectData(blob, entropy, ...)
    except Exception:
        # Pre-F-27 envelope — try without entropy
        return win32crypt.CryptUnprotectData(blob, None, ...)
```

Backwards-compatible with pre-F-27 saved tokens.

### 4.9 F-027 permission audit
على startup، secret_store يَتحقق من ACL على entropy file. لو world-readable → log CRITICAL.

## 5. السلوكيات الموجودة — `invite.py`

### 5.1 Public surface

| Function | الغرض |
|----------|-------|
| `encode(host, port, token, ...)` → str | build URI |
| `decode(invite, now_fn=None, check_dns=False)` → dict | verify + parse |
| `from_server_config(cfg)` → str | convenience builder |

**Exceptions**:
- `InviteError` — generic (CRC، HMAC، malformed).
- `InviteExpiredError` — TTL exceeded.
- `InviteRateLimitError` — decode rate limited.

### 5.2 URI structure
```
tradem://v1/?
  h=server.local         # host
  &p=8765                # port
  &t=token-base64        # token
  &f=aabbccdd...         # SHA-256 cert fingerprint (error.md #34 / C1)
  &u=path/to/files       # files_root_unc (URL-encoded)
  &s=path/to/staging     # staging_unc
  &l=local/staging       # staging_local (server-side path)
  &v=2.0.0               # version
  &e=1735689600          # expiry (Unix epoch seconds)
  &g=base64-hmac         # HMAC signature (F-25)
  &c=hexcrc              # CRC32 (paste truncation)
```

### 5.3 encode flow
```python
def encode(...):
    # Build params dict
    params = {
        'h': host,
        'p': str(port),
        't': token,
        ...
    }
    
    # Add expiry
    params['e'] = str(int(time.time()) + ttl_seconds)
    
    # Compute HMAC over canonical sorted params (F-25)
    canonical = '&'.join(f'{k}={v}' for k, v in sorted(params.items()))
    hmac_sig = hmac.new(SHARED_SECRET, canonical.encode(), 'sha256').digest()
    params['g'] = base64.urlsafe_b64encode(hmac_sig).decode()
    
    # CRC32 over full body
    body = urlencode(params)
    crc = format(binascii.crc32(body.encode()), '08x')
    
    return f"tradem://v1/?{body}&c={crc}"
```

### 5.4 decode flow + protections

#### 5.4.1 INV-01 rate limit (lines 231-273)
```python
_decode_attempts = []  # list of timestamps
_decode_attempts_lock = threading.Lock()
_DECODE_RATE_LIMIT = 30
_DECODE_WINDOW_SECONDS = 60

def _enforce_rate_limit(now):
    with _decode_attempts_lock:
        # Remove expired
        cutoff = now - _DECODE_WINDOW_SECONDS
        _decode_attempts[:] = [t for t in _decode_attempts if t >= cutoff]
        
        if len(_decode_attempts) >= _DECODE_RATE_LIMIT:
            raise InviteRateLimitError(...)
        
        _decode_attempts.append(now)
```

Blocks clipboard hijacker DoS.

#### 5.4.2 Whitespace + quote stripping
```python
invite = invite.strip().strip('"').strip("'")
```

Tolerates paste artifacts.

#### 5.4.3 CRC32 verification (paste truncation)
```python
body, crc = invite.rsplit('&c=', 1)
expected_crc = format(binascii.crc32(body.encode()), '08x')
if crc != expected_crc:
    raise InviteError('invite truncated or corrupted')
```

#### 5.4.4 HMAC verification (F-25 tampering)
```python
params = parse_qs(body)
provided_hmac = params.pop('g', None)

# Recompute over remaining params
canonical = '&'.join(f'{k}={v}' for k, v in sorted(params.items()))
expected_hmac = hmac.new(SHARED_SECRET, canonical.encode(), 'sha256').digest()

if not hmac.compare_digest(provided_hmac, expected_hmac):
    raise InviteError('invite tampered')
```

**F-25 deprecation**: invites without `g` field deprecated بعد 2026-05-01. Pre-deprecation = WARN.

#### 5.4.5 Expiry check (TTL)
```python
expiry = int(params['e'])
if (now_fn or time.time)() > expiry:
    raise InviteExpiredError(...)  # subclass for UI to distinguish
```

#### 5.4.6 Optional DNS resolution (SRV-14)
```python
def decode(invite, ..., check_dns=False):
    ...
    if check_dns:
        # error.md #30: informational warning
        try:
            socket.gethostbyname(host)
        except socket.gaierror:
            logger.warning('host could not resolve via DNS')
```

**SRV-14**: defaults to `check_dns=False` so paste doesn't exfiltrate clipboard victim hits to attacker domain.

### 5.5 from_server_config (convenience)
```python
def from_server_config(cfg):
    return encode(
        host=cfg['advertise_host'],
        port=cfg['rpc_port'],
        token=cfg['token'],
        files_root_unc=cfg['files_root_unc'],
        staging_unc=cfg['staging_unc'],
        staging_local=cfg['staging_local'],
        version=APP_VERSION,
        ttl_seconds=cfg.get('invite_ttl_seconds', 3600),
        tls_fingerprint=cfg.get('cert_fingerprint', ''),
    )
```

## 6. القواعد والضمانات

### 6.1 tls_cert

#### 6.1.1 TLS-02 lowercase SAN
**الضمان**: case-insensitive hostname matching مع older TLS stacks.
**لو ضاع**: random handshake failures على mixed-case hostnames.

#### 6.1.2 SRV-12 IPAddress SAN
**الضمان**: IP-literal advertise_host يَعمل.
**لو ضاع**: pinning works عبر hostname لكن fails على IP.

#### 6.1.3 TLS-01 round-trip verification
**الضمان**: broken cert+key pair لا يَخرج من ensure_self_signed_cert.
**لو ضاع**: server starts with broken TLS → mysterious handshake errors.

#### 6.1.4 F-002 3-step validation
**الضمان**: file-exist + parse + key-match all checked.
**لو ضاع**: silent acceptance of corrupted cert files.

#### 6.1.5 F-29 atomic config write
**الضمان**: race-free fingerprint persistence.
**لو ضاع**: half-written config on concurrent writers.

### 6.2 secret_store

#### 6.2.1 F-004 entropy lock invariant
**الضمان**: 2 concurrent callers → identical bytes.
**Tripwires**: DO NOT loosen lock.
**لو ضاع**: orphan entropy values، some encrypted blobs undecryptable.

#### 6.2.2 F-27 per-install entropy
**الضمان**: same-machine attacker لا يَستخدم DPAPI without entropy.
**لو ضاع**: local privilege escalation = token theft.

#### 6.2.3 F-027 cache-integrity check
**الضمان**: tampering / restore detected mid-process.
**لو ضاع**: AV-modified entropy used silently.

#### 6.2.4 SS-01 LOCAL_MACHINE acceptable
**Justification**: LOCALAPPDATA ACL = user-restricted.

#### 6.2.5 Tier 3 plaintext WARNING
**الضمان**: operator يَعرف security posture.
**Tripwire**: لو cryptography unavailable → log WARNING + still functional.

#### 6.2.6 Legacy DPAPI compat
**الضمان**: pre-F-27 saved tokens يَستمرون يَعملون.
**لو ضاع**: upgrade path broken.

### 6.3 invite

#### 6.3.1 CRC32 paste-truncation detection
**الضمان**: clipboard truncation caught.
**لو ضاع**: silent accept of partial invites → connection failures.

#### 6.3.2 HMAC tampering detection (F-25)
**الضمان**: expiry rebinding مَحظور.
**لو ضاع**: expired invites can be revived by changing `e=`.

#### 6.3.3 Expiry TTL
**الضمان**: stale invites refused.
**لو ضاع**: leaked invite valid forever.

#### 6.3.4 INV-01 decode rate limit
**الضمان**: clipboard hijacker DoS مَحظور.
**لو ضاع**: malicious script generating 1000 fake invites/sec hangs UI.

#### 6.3.5 SRV-14 check_dns default False
**الضمان**: paste doesn't exfiltrate clipboard.
**لو ضاع**: every paste hits attacker DNS server.

#### 6.3.6 F-25 deprecation window
**الضمان**: HMAC enforcement gradual.
**لو ضاع**: old invites broken on day 1 = operator pain.

## 7. الـ Edge cases المُعالَجة

### 7.1 cryptography package missing
- `is_available()` → False.
- `ensure_self_signed_cert` returns None → caller falls back to HTTP.
- `validate_cert_key_pair` skips cryptographic checks (file checks remain).

### 7.2 Cert exists but invalid
- `validate_cert_key_pair` raises → regenerate (log WARNING).

### 7.3 Cert/key public key mismatch (impossible but caught)
- TLS-01: delete files + raise.

### 7.4 Config write failure during cert generation
- Non-fatal. cert returned. next launch re-detects.

### 7.5 Concurrent entropy file access
- F-004 lock serializes.

### 7.6 Entropy file corrupted (wrong size)
- Reject + log error + return None → fall back to legacy no-entropy DPAPI.

### 7.7 Entropy file lost mid-process
- F-027 cache-integrity check triggers re-read.

### 7.8 Post-write entropy mismatch (AV)
- Bind cache to disk + log CRITICAL.

### 7.9 Pre-F-27 envelope decrypt
- Fallback path: try without entropy.

### 7.10 NTP backward step
- Not handled (Fernet/scrypt deterministic; clock not used).

### 7.11 Empty invite string
- InviteError.

### 7.12 Whitespace + quotes in paste
- Stripped.

### 7.13 CRC mismatch
- InviteError + hint paste truncation.

### 7.14 HMAC mismatch
- InviteError + hint tampering.

### 7.15 Past expiry
- InviteExpiredError (subclass for UI distinction).

### 7.16 Rate limit exceeded
- InviteRateLimitError (bubbles to caller).

### 7.17 IP literal advertise_host
- SRV-12 IPAddress SAN added.

### 7.18 Mixed-case hostname
- TLS-02 lowercase + dedup.

## 8. المشاكل أو التعقيدات

### 8.1 tls_cert
- 582 سطر — moderate.
- Dependency على `cryptography` package — not always available.
- Mixed concerns (generation + validation + fingerprint + config write).

### 8.2 secret_store
- 662 سطر — moderate.
- 3-tier dispatch logic.
- F-004 lock invariant = high-stakes (subtle bugs corrupt all encrypted blobs).
- F-027 cache-integrity check = adds complexity.
- pywin32 dependency على Windows.

### 8.3 invite
- 497 سطر — moderate.
- 4-layer protection chain (CRC + HMAC + expiry + rate-limit).
- F-25 deprecation window = ad-hoc deadline.
- Shared secret hardcoded في source (HMAC key visible).

### 8.4 Hidden contracts
- TLS fingerprint passed via /diagnostic, /metrics, invite — multiple paths.
- F-004 invariant invisible من call sites.
- F-25 enforcement window time-coupled.

## 9. الكسور الحدودية

### 9.1 tls_cert → cryptography directly
- imports `x509`، `serialization`، `rsa`.
- لو library يَتَغَيَّر → wholesale rewrite.

### 9.2 tls_cert → app_config
- writes fingerprint + paths.

### 9.3 secret_store → win32crypt + cryptography.fernet
- platform-specific imports.

### 9.4 secret_store → utils.helpers
- imports `BASE_DIR` للـ entropy file path.

### 9.5 invite → no app modules (clean)
- Pure utility.
- Role model.

### 9.6 invite shared secret
- `SHARED_SECRET` constant in source. visible في binary.
- Acceptable لـ paste-truncation/tampering detection (not for confidentiality).

## 10. الدليل المختصر

**Files**:
- `utils/tls_cert.py` (582 سطر).
- `utils/secret_store.py` (662 سطر).
- `utils/invite.py` (497 سطر).

**tls_cert public surface**: `is_available`، `ensure_self_signed_cert`، `validate_cert_key_pair`، `certificate_fingerprint`.

**secret_store public surface**: `encrypt`، `decrypt`، `is_encrypted`.

**invite public surface**: `encode`، `decode`، `from_server_config` + 3 exceptions.

**Markers**:
- tls_cert: TLS-01، TLS-02، F-002، F-29، SRV-12.
- secret_store: SS-01، F-27، F-027 patch، F-004.
- invite: F-25، INV-01، SRV-14، error.md #30، error.md #34 (C1).

**Constants**:
- secret_store: entropy file path، DPAPI flags.
- invite: `SHARED_SECRET`، `_DECODE_RATE_LIMIT=30`، `_DECODE_WINDOW_SECONDS=60`، F25 enforcement date `2026-05-01`.
- tls_cert: RSA key size (2048)، validity (10 years).

## 11. ملاحظات للمستقبل

### 11.1 ما يَنتقل سلوكياً

**tls_cert**:
- Self-signed + fingerprint pinning model.
- TLS-02 lowercase SAN.
- SRV-12 IPAddress SAN لـ IP literal.
- TLS-01 round-trip verification.
- F-002 3-step validation.
- F-29 atomic config write.
- Idempotent ensure().

**secret_store**:
- Self-describing prefixes (dpapi:، fernet:، plaintext).
- 3-tier fallback chain.
- F-004 entropy lock invariant.
- F-27 per-install entropy.
- F-027 cache-integrity check.
- Legacy DPAPI envelope compat.
- SS-01 LOCAL_MACHINE justification.
- Tier 3 plaintext WARNING (security visibility).

**invite**:
- Self-describing tradem://v1/ URI.
- 4-layer protection (CRC + HMAC + expiry + rate-limit).
- F-25 HMAC deprecation window pattern.
- INV-01 decode rate limit.
- SRV-14 check_dns default False.
- Whitespace/quote tolerant.
- Distinct exception types for UI.

### 11.2 ما لا يَنتقل بشكله الحالي

**tls_cert**:
- Direct `cryptography` library coupling.
- Hardcoded RSA-2048 + 10-year validity.
- Single-file 582-line implementation.

**secret_store**:
- pywin32 dependency على Windows.
- Module-level globals (`_entropy_cache`، `_entropy_cache_hash`).
- Tier 3 plaintext fallback (security WARNING-only).
- Hardcoded scrypt parameters.

**invite**:
- Hardcoded `SHARED_SECRET` constant (visible في binary).
- Module-level `_decode_attempts` list (process-wide rate limit).
- F-25 deprecation date hardcoded (2026-05-01).
- 11-parameter URI (long).

### 11.3 ما هو غير مَحسوم في current

- شَكل الـ trust model (fingerprint pin vs CA chain vs SPKI hash).
- شَكل الـ key encryption (DPAPI/Fernet vs HSM vs cloud KMS).
- شَكل الـ pairing (URI invite vs QR code vs out-of-band).
- شَكل الـ cert rotation flow.
- هل HSM / smartcard support يُضاف؟
- هل HMAC `SHARED_SECRET` يُسْتَبْدَل بـ certificate-bound key?
- هل invite يُسَلَّم via push notification / cloud signaling?
