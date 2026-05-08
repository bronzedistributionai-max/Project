# 02 — App Config (`app_config.py`)

## 1. الغرض

`utils/app_config.py` (645 سطر) = المصدر الأوحد لـ `app_config.json`. يَحوي role + token + paths + server endpoint + TLS + tuning. يَدعم 3 modes (standalone / server / client) عبر schema مُوَحَّد.

## 2. الفكرة الأساسية

### 2.1 Single-file merged schema (R7-4)
لا server_config.json منفصل. كل شيء في `%LOCALAPPDATA%/TrademarkMonitor/app_config.json`.

### 2.2 Cached load
`load()` يُخَزِّن النتيجة في `_config` global. كل `get()` يُعيد cached value.

### 2.3 Atomic update (F-29)
`update_atomic(updates)` يَقرأ + يَدمج + يَكتب + يُبْطِل cache تحت SINGLE lock acquisition.

### 2.4 Fail-loud validation (R4-13)
Missing role / required field / empty path / short token → `ConfigError` raise. لا silent default.

### 2.5 Token at-rest encrypted
DPAPI envelope على disk. plaintext في memory فقط (Batch 05 / Snake.md 7.20).

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
def load(path=None) → dict
def save(config, path=None) → None
def update_atomic(updates, skip_token_reencrypt=True, path=None) → None
def get(key, default=None) → Any
def role() → str  # 'standalone' | 'server' | 'client'
def get_staging_paths() → tuple[str, str]
def exists() → bool
def invalidate_cache() → None
def set_for_tests(cfg) → None  # test helper

class ConfigError(Exception): ...
```

### 3.2 Schema by role

**All roles**:
- `role` (required): "standalone" | "server" | "client".
- `version` (required): version string.

**Server role**:
- `bind_host`، `bind_port` — listen address/port.
- `token` — bearer token (≥ 32 chars plaintext).
- `files_root_local`، `files_root_unc` — attachment paths.
- `staging_local`، `staging_unc` — staging paths.

**Client role**:
- `server_host`، `server_port`.
- `token`.
- `files_root_unc` — must match server.
- `staging_unc`، `staging_local` — local cache.

**Optional tuning**:
- `rpc_log_level`، `default_query_limit`، `max_workers`.
- `secondary_backup_path`، `backup_retention_count`، `auto_backup_interval_hours`.
- `db_wal_autocheckpoint_pages` (M5، default 200 ≈ 800 KB).
- `db_wal_size_limit_bytes` (M5، default 64 MB).
- `change_log_ring_capacity`، `change_log_retention_days` (M9).
- `watchdog_probe_timeout_seconds` (L4، default 5s).
- `staging_promote_timeout_seconds` (UPLD-01، default 10s، clamp [1, 300]).
- `watchdog_poll_interval_seconds` (L4، default 30s).
- `fts_rebuild_retry_budget` (L6، default 1).
- `settings_restore_worker_wait_timeout_seconds` (Issue 014، default 30s).
- `allowed_caller_users` (M2 / error.md #25، empty disables).
- `tokens` (H2 / error.md #34، per-client registry).
- `tls_auto_generate` (C1 / error.md #34، tri-state None/True/False).
- `tls_fingerprint` (populated by auto-gen).
- `tls_required` (F-26، default True).

### 3.3 CFG-01 atomic write pattern

```python
_config_lock = threading.RLock()
_config: dict | None = None

def load(path=None):
    with _config_lock:
        if _config is not None:
            return _config  # cached
        # parse + validate + cache
        ...
```

### 3.4 F-29 update_atomic flow

```python
def update_atomic(updates, skip_token_reencrypt=True, path=None):
    with _config_lock:
        # 1. Read existing config
        existing = _read_from_disk(path)
        
        # 2. Validate existing (F-002 fail-closed)
        if not _is_valid(existing):
            raise ConfigError("malformed target file")
        
        # 3. Merge updates (SRV-10: token preservation)
        merged = {**existing, **updates}
        if skip_token_reencrypt:
            merged['token'] = existing['token']  # byte-for-byte
        
        # 4. Validate merged (paths، token length)
        _validate(merged)
        
        # 5. Atomic write: tmp + os.replace
        tmp = path.with_suffix('.tmp')
        json.dump(merged, tmp)
        os.replace(tmp, path)
        
        # 6. Issue 009: invalidate cache AFTER canonical-path save
        if path == _CANONICAL_PATH:
            global _config
            _config = None
```

### 3.5 Token encryption integration (Batch 05 / Snake.md 7.20)

#### On load:
```python
raw_token = config['token']
if not raw_token or not isinstance(raw_token, str):
    raise ConfigError("token missing or wrong type")  # MAIN-14 pre-check
plaintext = secret_store.decrypt(raw_token)  # may be no-op if already plaintext
if len(plaintext) < 32:
    raise ConfigError("token too short")  # MAIN-14 post-decrypt check
config['token'] = plaintext  # in-memory plaintext
```

#### On save:
```python
plaintext = config['token']
encrypted = secret_store.encrypt(plaintext)  # CFG-01: fail-hard على error
config['token'] = encrypted
```

### 3.6 SRV-10 token preservation (skip_token_reencrypt=True)

Default: `skip_token_reencrypt=True`. Why?
- لو process A (Windows identity X) writes config، token encrypted by X's DPAPI.
- لو process B (Windows identity Y) calls `update_atomic`، naive re-encryption uses Y's DPAPI → A loses access.
- Fix: preserve byte-for-byte. only re-encrypt if explicitly requested.

### 3.7 F-005 reject empty paths

```python
_PATH_FIELDS_BY_ROLE = {
    'server': ['files_root_local', 'files_root_unc', 'staging_local', 'staging_unc'],
    'client': ['files_root_unc', 'staging_unc', 'staging_local'],
}

for field in _PATH_FIELDS_BY_ROLE[role]:
    value = config.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"path field '{field}' empty or wrong type")
```

Pre-fix: empty string → `Path("")` → CWD resolution → silent misroute.

### 3.8 F-002 fail-closed على malformed target

```python
def update_atomic(updates):
    with _config_lock:
        try:
            existing = json.load(open(path))
            _validate(existing)
        except (json.JSONDecodeError, ConfigError):
            raise ConfigError("target malformed; refusing to overwrite")
        # original file untouched على exception
```

### 3.9 F-006 explicit ConfigError في get_staging_paths

```python
def get_staging_paths():
    cfg = load()
    staging_unc = cfg.get('staging_unc', '').strip()
    staging_local = cfg.get('staging_local', '').strip()
    if not staging_unc or not staging_local:
        raise ConfigError("staging paths missing")  # F-006
    return (staging_unc, staging_local)
```

Pre-fix: `KeyError` raised — caller couldn't tell legitimate missing config from typo.

### 3.10 F-26 tls_required default True

```python
DEFAULTS = {
    'tls_required': True,  # F-26 fix: prevent silent HTTP downgrade
}
```

Operator must opt out explicitly (`tls_required: false`) لـ non-loopback HTTP.

### 3.11 Issue 009 invalidate cache على canonical path save

```python
if path == _CANONICAL_PATH:
    global _config
    _config = None  # next get() re-reads disk
```

Pre-fix: cached value stale بعد save → reads ignored disk update.

### 3.12 STARTUP-01 RLock double-check pattern

```python
def load(path=None):
    if _config is not None:
        return _config  # fast path (no lock)
    with _config_lock:
        if _config is not None:
            return _config  # double-check inside lock
        # parse + validate + cache
```

### 3.13 Atomic write idempotent على .tmp cleanup

```python
try:
    json.dump(merged, tmp_path)
    os.replace(tmp_path, target)
except Exception:
    if tmp_path.exists():
        try:
            tmp_path.unlink()
        except OSError:
            pass  # best-effort
    raise
```

### 3.14 Configuration thresholds

- `_MIN_TOKEN_LENGTH = 32` (MAIN-14).
- `_REQUIRED_BY_ROLE` dict.
- `_PATH_FIELDS_BY_ROLE` dict.
- `ALLOWED_ROLES = {'standalone', 'server', 'client'}`.

## 4. القواعد والضمانات

### 4.1 CFG-01 atomic config write
**الضمان**: read + parse + validate + write + cache-invalidate ALL تحت `_config_lock`.
**لو ضاع**: race conditions على concurrent reads/writes.

### 4.2 F-29 atomic update_atomic
**الضمان**: lost-update race مَحظور. concurrent updates serialized.
**لو ضاع**: TLS cert update overwriting token update silently.

### 4.3 F-002 fail-closed على malformed target
**الضمان**: malformed config لا يُسْتَبْدَل.
**لو ضاع**: corrupted config overwritten silently.

### 4.4 F-005 reject empty paths
**الضمان**: لا CWD resolution.
**لو ضاع**: attachments stored في process working directory.

### 4.5 F-006 explicit ConfigError
**الضمان**: caller distinguishes missing config من typo.

### 4.6 F-26 tls_required default True
**الضمان**: لا silent HTTP downgrade على non-loopback.

### 4.7 MAIN-14 plaintext token validation
**الضمان**: short token caught بعد decrypt (not on encrypted blob).
**لو ضاع**: silent auth disablement.

### 4.8 SRV-10 token preservation
**الضمان**: cross-DPAPI-identity update لا يُلغي access.
**لو ضاع**: service account update breaks user-level startup.

### 4.9 CFG-01 fail-hard على encryption
**الضمان**: encryption failure raises ConfigError (لا fall back to plaintext).
**لو ضاع**: silent plaintext token على disk.

### 4.10 Issue 009 invalidate cache على save
**الضمان**: subsequent get() reads disk.
**لو ضاع**: stale cached value used.

### 4.11 R4-13 3-role schema
**الضمان**: each role has explicit required fields.
**لو ضاع**: role detection wrong → wrong path routing.

### 4.12 R7-4 single source of truth (APP_VERSION)
**الضمان**: لا scattered version constants.

### 4.13 Batch 05 / Snake.md 7.20 DPAPI on-disk + plaintext in-memory
**الضمان**: file-system attacker لا يَحصل على token plaintext.

### 4.14 STARTUP-01 RLock double-check
**الضمان**: concurrent first-time load() لا يُنتج 2 parses.

## 5. الـ Edge cases المُعالَجة

- Missing config file → ConfigError (first-run wizard).
- Malformed JSON → ConfigError.
- Non-dict root → ConfigError.
- Missing required field → ConfigError مع list.
- Empty path field → ConfigError (F-005).
- Token < 32 chars (after decrypt) → ConfigError (MAIN-14).
- Concurrent save/load → lock serializes (CFG-01).
- Failed .tmp write → best-effort cleanup + target unchanged.
- update_atomic على malformed file → preserved (F-002).
- DPAPI unavailable → ConfigError (CFG-01 fail-hard).
- Cross-DPAPI-identity update → SRV-10 preservation.
- Concurrent first-time load() → STARTUP-01 double-check.
- Cached value stale بعد save → Issue 009 invalidate.
- Empty `staging_*` paths → F-006 explicit ConfigError.

## 6. التَعقيدات

### 6.1 الحجم 645 سطر
mixes:
- Schema definition (REQUIRED_BY_ROLE، PATH_FIELDS_BY_ROLE، DEFAULTS).
- load() / save() / update_atomic() / get() flows.
- Token encryption integration.
- Atomic write + cleanup.
- Validation pipeline.

### 6.2 Module-level globals
`_config`، `_config_lock` — testing requires `set_for_tests` + `invalidate_cache`.

### 6.3 Marker density
~15 markers (CFG-01، MAIN-14، F-002، F-005، F-006، F-009، F-26، F-29، Issue 009، Issue 014، SRV-10، Batch 05 / Snake.md 7.20، STARTUP-01، UPLD-01).

### 6.4 Coupling مع secret_store
encrypt/decrypt called from load/save. لو secret_store changes → app_config breaks.

### 6.5 Hidden contracts
- F-29 cross-process update_atomic semantics.
- SRV-10 token preservation invariant.
- Issue 009 cache invalidation timing.

### 6.6 Hardcoded thresholds
- `_MIN_TOKEN_LENGTH = 32`.
- staging_promote_timeout clamp [1, 300]s.
- Various tuning defaults (M5، M9، L4، L6).

## 7. كسور الحدود

### 7.1 app_config → secret_store
- imports for encrypt/decrypt.
- acceptable cross-cutting (token at-rest).
- **Cross-layer**: secret_store مَلكية مُشْتَرَكة (Communication + Identity).

### 7.2 app_config → utils.helpers (BASE_DIR)
- canonical path location.
- acceptable.

### 7.3 app_config → no domain modules
- لا cases_db / logic / settings_db.
- clean.

### 7.4 No DB writes
- pure file-based config.
- DB-backed settings = settings_db (separate concern).

## 8. الدليل المختصر

**File**: `utils/app_config.py` (645 سطر).

**Public surface**: load، save، update_atomic، get، role، get_staging_paths، exists، invalidate_cache، set_for_tests، ConfigError.

**Globals**: `_config` (dict | None)، `_config_lock` (RLock).

**Constants**: `_MIN_TOKEN_LENGTH=32`، `ALLOWED_ROLES`، `_REQUIRED_BY_ROLE`، `_PATH_FIELDS_BY_ROLE`، `DEFAULTS`.

**Markers**: CFG-01، STARTUP-01، MAIN-14، F-002، F-005، F-006، F-009، F-26、F-29، Issue 009、Issue 014、SRV-10、Batch 05 / Snake.md 7.20、F-11 / R7-4、R4-13、R4-14、R7-2、M2 / error.md #25、M5、M9、L4、L6、H2 / error.md #34、C1 / error.md #34、UPLD-01.

**Atomicity invariants** (lines 440-490):
- I1 Atomicity (tmp + os.replace).
- I2 Cache invariant.
- I3 Lock invariant (single acquisition).
- I4 SRV-10 token preservation.
- I5 No partial state.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً (الضمانات)
- 3-role schema with explicit required fields.
- Token at-rest encrypted (3-tier via secret_store).
- Atomic update under single lock (F-29).
- Fail-closed على malformed target (F-002).
- Reject empty paths (F-005).
- Plaintext token validation post-decrypt (MAIN-14).
- Token preservation across DPAPI identities (SRV-10).
- Fail-hard على encryption failure (CFG-01).
- Cache invalidation على canonical save (Issue 009).
- tls_required default True (F-26).
- Explicit ConfigError messages (F-006).
- DPAPI on-disk + plaintext in-memory (Batch 05 / Snake.md 7.20).
- _MIN_TOKEN_LENGTH = 32.
- Tuning parameters configurable (M5، M9، L4، L6، UPLD-01، Issue 014).

### 9.2 ما لا يَنتقل بشكله الحالي
- 645-line monolithic config.py.
- Module-level globals.
- Coupling مع secret_store implementation details.
- Hardcoded `_REQUIRED_BY_ROLE` + `_PATH_FIELDS_BY_ROLE`.
- Mixed concerns (schema + load/save + atomic + validation + encryption).
- Single-file JSON storage.

### 9.3 ما هو غير مَحسوم
- شَكل الـ persistence (JSON vs YAML vs TOML vs DB).
- شَكل الـ schema validation (manual vs jsonschema vs pydantic).
- شَكل الـ token encryption (DPAPI/Fernet vs HSM vs cloud KMS — راجع secret_store).
- شَكل الـ role detection (config-based vs env-var vs CLI flag).
- شَكل الـ atomic update mechanism (file lock vs DB row vs distributed).
- شَكل الـ tuning (config keys vs env vars vs feature flags).
- هل multi-tenant config يُدعَم؟
- هل cross-platform DPAPI replacement يُضاف؟
- هل migration tool للـ schema versioning يُضاف؟
