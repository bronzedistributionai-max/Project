# 01 — نظرة عامة على Configuration & Identity

## 1. الغرض

طبقة Configuration & Identity تَحفظ:
- **الإعدادات** (app_config.json + local_settings.json + DB-backed settings).
- **الأسرار** (token at-rest عبر 3-tier encryption).
- **الدور** (standalone / server / client).
- **الهوية** (active scope + per-request scope + auto-startup).
- **مَسارات foundation** (BASE_DIR + DATA_DIR + CASE_FILES_DIR + STAGING_DIR).

## 2. الفكرة الأساسية

### 2.1 3 مَستويات للإعدادات

| المستوى | الموقع | المُحْتَوى |
|---------|---------|-----------|
| **Process-wide** | `app_config.json` | role، token، paths، server endpoint، TLS، tuning |
| **Per-PC** | `local_settings.json` | theme، START_ON_BOOT، notifications_enabled_on_this_pc |
| **DB-backed** | `app.db / app_settings table` | thresholds، CHECK_INTERVAL، AUTO_BACKUP، إلخ |

### 2.2 Single source of truth per layer

- `app_config.py` = single source للـ APP_VERSION + role + token (F-11 / R7-4).
- `setting_keys.py` = single source للـ DEFAULTS + Events + StrEnum keys (ME-3 + LO-1).
- `helpers.py` = single source للـ BASE_DIR + DATA_DIR + DB_PATH + BACKUPS_DIR + CASE_FILES_DIR + STAGING_DIR.

### 2.3 3 modes (role-driven)

- **standalone**: client + server في نفس العملية. لا remote auth.
- **server**: server فقط (RPC + DB host). يَكتب config مع token + bind_host + bind_port.
- **client**: client فقط (UI). يَقرأ config مع server_host + server_port + token.

كل mode له required fields مُحَدَّدة في `_REQUIRED_BY_ROLE` (R4-13).

### 2.4 Identity flow

**ليس per-user authentication** — single-user desktop app:
- Token = sole identity proof (server أو client).
- Scope = primary routing dimension (workspace).
- Active scope persisted في settings_db.ACTIVE_SCOPE.
- Per-request scope في ContextVar (R7-1: RPC isolation).

### 2.5 Path unification (2026-04-18)

- `get_base_dir()` دائماً يُعيد LOCALAPPDATA (`%LOCALAPPDATA%/TrademarkMonitor`).
- DEV folder حُذِفت — frozen + dev mode يَستخدمان نفس الـ path.
- DB path: `BASE_DIR / 'data' / 'app.db'`.
- Canonical 4+4+logo column_meta.

## 3. المَكونات الأساسية

### 3.1 app_config.py (645 سطر) — central config

```
load(path?) → dict       # cached after first call
save(config, path?)      # write encrypted token + atomic
update_atomic(updates)   # read-merge-write under single lock
get(key, default)        # typed access
role()                   # 'standalone' | 'server' | 'client'
get_staging_paths()      # (staging_unc, staging_local)
exists()                 # first-run wizard
invalidate_cache()       # next load() re-reads
set_for_tests(cfg)       # test helper
```

**Key invariants**:
- **CFG-01**: serialize read/write under `_config_lock` RLock.
- **F-29 atomic update**: read-merge-write under SINGLE lock acquisition.
- **F-002 fail-closed**: malformed target file → ConfigError + preserve original.
- **F-005 reject empty paths**: prevent `Path("")` resolving to CWD.
- **F-006 explicit ConfigError**: get_staging_paths() raises explicit error not KeyError.
- **F-26 tls_required default True**: prevent silent HTTP downgrade على non-loopback.
- **MAIN-14**: validate plaintext token >= 32 chars AFTER decryption.
- **SRV-10**: token preserved byte-for-byte across DPAPI identities (skip_token_reencrypt=True).
- **CFG-01 fail-hard على encryption**: لا fall back to plaintext.
- **Issue 009**: invalidate cache AFTER canonical-path save.

### 3.2 app_state.py (364 سطر) — identity state

```
# Pause/resume (UI integration)
pause_notifications() / resume_notifications()
is_notifications_paused() / pause_count()  # F-17 RLock + Batch 07 / Snake.md 6.13 diagnostic

# Scope (identity)
get_active_scope()                # singleton + ContextVar fallback
set_active_scope(scope)
load_active_scope_from_settings()
set_current_scope(scope)          # R7-1: per-request ContextVar
reset_current_scope()

# Import slot (cross-cutting)
try_acquire_import_slot()
release_import_slot()
is_import_active()
import_slot()                     # F-04 context manager
register_import_canceller()       # G-10 cancellation
signal_import_cancel()
wait_for_import_idle()             # F-18 Qt event loop pumping
```

**Key invariants**:
- **F-17 RLock**: re-entrant for callbacks.
- **R7-1 ContextVar**: per-request scope isolation (RPC-only).
- **R6-6 → F-012**: freeze/unfreeze removed (ContextVar isolation sufficient).
- **G-10 cancellation protocol**.
- **F-04 import slot context manager**.

### 3.3 secret_store.py (662 سطر) — token at-rest

> **مَلكية مُشْتَرَكة مع Communication**.

```
# 3-tier dispatch
dpapi:<base64>  → DPAPI (Windows Tier 1)
fernet:<base64> → Fernet AES-128-CBC + HMAC (Tier 2)
plaintext       → no prefix + WARNING (Tier 3)

# Functions
encrypt(plaintext) → str
decrypt(value) → str
is_encrypted(value) → bool
```

**Key invariants**:
- **F-004 entropy lock**: entire `_get_or_create_entropy()` body under `_entropy_lock` (CRITICAL — DO NOT loosen).
- **F-27 per-install entropy**: 32-byte file + DPAPI pOptionalEntropy.
- **F-027 cache-integrity check**: SHA-256 hash on every call.
- **SS-01 LOCAL_MACHINE scope**: any local user can decrypt (justified + F-27 entropy raises bar).
- **Self-describing prefixes**.
- **Legacy DPAPI envelope compat**: pre-F-27 envelopes still decrypt.

### 3.4 local_settings.py (134 سطر) — per-PC

```
PATH = BASE_DIR / 'local_settings.json'
DEFAULTS = {'theme': 'light', 'START_ON_BOOT': False, 'notifications_enabled_on_this_pc': True}

get(key, default)
set(key, value)        # F-008 atomic with _lock
all()                  # merged DEFAULTS + file
```

**Key invariants**:
- **F-008 lock**: serialize concurrent set() calls.
- **Permissive read** (returns {}) vs **strict mode** (write path raises).
- **R3-6 notifications_enabled_on_this_pc**.
- **Atomic write** (tmp + os.replace).

### 3.5 setting_keys.py (206 سطر) — constants

```
DEFAULT_ALERT_THRESHOLD_DAYS = 30
DEFAULT_DANGER_THRESHOLD_DAYS = 7
SQLITE_BATCH_CHUNK = 500
DEAD_LETTER_MAX = 5000

class NotificationKeys(StrEnum): ...   # ALERT_THRESHOLD، DANGER_THRESHOLD، CHECK_INTERVAL، NOTIFY_STARTUP، NOTIFY_EXPIRED، REPEAT_NOTIFICATIONS
class ColorKeys(StrEnum): ...           # EXPIRED، DANGER، WARNING، SAFE، NA
class SystemKeys(StrEnum): ...          # RUN_ON_STARTUP، AUTO_BACKUP، MAX_BACKUPS، HISTORY_RETENTION_DAYS، إلخ
class UIKeys(StrEnum): ...              # COLUMN_VISIBILITY، FONT_SIZE، THEME، PAGE_SIZE
class Events(StrEnum): ...              # 15+ event types
class NotificationActions(StrEnum): ... # OK، VIEWED_DETAILS
class ChangeType(StrEnum): ...          # UPDATE، INSERT، DELETE، IMPORT
```

**Key invariants**:
- **ME-3**: centralized thresholds (no scattered magic numbers).
- **LO-1**: bounded batch + dead-letter.
- **No imports** — framework-independent.
- StrEnum values match DB CHECK constraints.

### 3.6 helpers.py (187 سطر) — path foundation

```
APP_NAME = 'TrademarkMonitor'
BASE_DIR = get_base_dir()                # %LOCALAPPDATA%/TrademarkMonitor
DATA_DIR = BASE_DIR / 'data'
DB_PATH = DATA_DIR / 'app.db'
BACKUPS_DIR = DATA_DIR / 'backups'
CASE_FILES_DIR = DATA_DIR / 'case_files'
STAGING_DIR = DATA_DIR / '_staging'      # R2-11

ensure_dirs()                            # F-002 fail-loud per-path try
cleanup_backups(prefix, max_n)
DataDirectoryError                       # F-002 with .path attribute
```

**Key invariants**:
- **F-11 NO mkdir at module import** — `ensure_dirs()` from `main()` only.
- **2026-04-18 path unification**: same LOCALAPPDATA for frozen + dev.
- **F-002 fail-loud**: per-path try/except + DataDirectoryError.

### 3.7 startup_manager.py (212 سطر) — Windows auto-startup

```
enable() / disable() / is_enabled()  # HKCU\Software\Microsoft\Windows\CurrentVersion\Run
```

**Key invariants**:
- **MAIN-11**: ALWAYS quote executable path (handle `&`، `^`، `%` metacharacters).
- **Frozen check**: skip Registry ops في dev mode.
- **Path mismatch detection**: `os.path.normcase()`.
- Windows-only.

### 3.8 files_root.py (96 سطر) — role-based attachment root

```
get() → Path
  - no config → CASE_FILES_DIR (first-run / standalone fallback)
  - role=client → files_root_unc (UNC)
  - role=server → files_root_local (local) | CASE_FILES_DIR fallback
  - role=standalone → CASE_FILES_DIR
```

**Key invariants**:
- **F-001**: لا silent exception swallow — raise ConfigError instead.
- **F-005 defence-in-depth**: server role + empty files_root_local → ConfigError.
- Fail-closed على misconfig.

### 3.9 path_safety.py (194 سطر) — sanitization (touched-by)

> **مَلكية أساسية: cross-cutting File Safety**. حُلِّل هنا لأن file_manager + upload_staging + import pipeline يَسْتَهْلِكونه.

```
assert_inside(path, root) → Path  # PathEscapeError
sanitize_user_filename(name) → str  # UnsafeFilenameError
is_safe_subfolder_name(name) → bool
```

**Key invariants**:
- **PATH-01**: `os.path.realpath()` + `Path.relative_to()` لـ collapse `..` + UNC variants.
- **M6**: NFC normalization قبل character checks.
- **Documented non-defense**: symlinked root TOCTOU (operator responsibility).
- **Windows reserved names**: CON، PRN، AUX، إلخ.

### 3.10 messages.py (95 سطر) — Arabic catalog (touched-by)

> **مَلكية أساسية: UI/Error Reporting**. حُلِّل هنا لأنه يُسْتَخدَم لتَحويل ConfigError إلى Arabic.

```
MESSAGES dict (27 keys × Arabic strings)
msg(key, **kwargs) → str
has_key(key) → bool
all_keys() → list[str]
```

**Key invariants**:
- **R4-3**: Arabic UI catalog.
- **No i18n framework** — hardcoded.
- **Graceful fallback**: missing key returns key itself.

### 3.11 settings_db.py (684 سطر) — DB-backed settings (touched-by)

> **مَلكية أساسية: Database layer**. حُلِّل في `02_database/current/`. هنا فقط relation-summary (راجع 11_settings_db_relation.md).

## 4. السلوكيات load-bearing الأساسية

### 4.1 CFG-01 atomic config write
read + parse + validate + merge + .tmp write + os.replace + cache-invalidate ALL تحت `_config_lock`.

### 4.2 F-29 atomic update_atomic
read + merge + write + invalidate تحت SINGLE lock acquisition.

### 4.3 F-002 fail-closed validation
Malformed target / missing required fields / empty paths → ConfigError. لا silent default.

### 4.4 F-005 reject empty path strings
prevent `Path("")` → CWD resolution.

### 4.5 F-26 tls_required default True
prevent silent HTTP downgrade على non-loopback.

### 4.6 MAIN-14 plaintext token validation
≥ 32 chars AFTER DPAPI decryption، NOT before.

### 4.7 SRV-10 token preservation across DPAPI identities
skip_token_reencrypt=True → byte-for-byte preservation.

### 4.8 F-004 entropy lock invariant (secret_store)
entire `_get_or_create_entropy()` body under `_entropy_lock`. DO NOT optimize fast-path.

### 4.9 F-27 + F-027 entropy + cache integrity
per-install 32-byte file + SHA-256 hash check on every call.

### 4.10 SS-01 LOCAL_MACHINE scope justification
LOCALAPPDATA ACL + F-27 entropy raises bar.

### 4.11 F-008 local_settings lock
serialize concurrent set() calls.

### 4.12 F-11 NO mkdir at import
ensure_dirs() from main() only.

### 4.13 F-002 helpers fail-loud
per-path try + DataDirectoryError preserves __cause__.

### 4.14 2026-04-18 path unification
frozen + dev share LOCALAPPDATA.

### 4.15 R7-1 ContextVar scope isolation
per-request scope set by middleware. RPC isolation without whitelist.

### 4.16 F-012 freeze/unfreeze removed
ContextVar isolation sufficient.

### 4.17 F-17 RLock re-entrant
callbacks safe.

### 4.18 F-001 / F-005 files_root fail-closed
no silent exception swallow + defence-in-depth empty path check.

### 4.19 MAIN-11 always-quote startup path
metacharacter handling.

### 4.20 ME-3 + LO-1 centralized constants
no scattered magic numbers.

### 4.21 PATH-01 + M6 sanitization
collapse + NFC + Windows reserved.

### 4.22 R4-13 3-role schema
required fields per role.

### 4.23 Issue 009 invalidate cache AFTER canonical save
prevent stale reads.

### 4.24 F-001 file legacy DPAPI compat
backward migration on next save.

### 4.25 R3-6 per-PC notifications opt-out
local_settings flag.

### 4.26 R2-11 STAGING_DIR
shared upload staging root.

### 4.27 R7-2 backup_retention_count configurable
default 30.

### 4.28 R4-14 secondary_backup_path
disaster recovery.

### 4.29 H2 + error.md #34 token registry
per-client tokens (Communication-side).

### 4.30 C1 + error.md #34 TLS auto-generate tri-state
None / True / False.

### 4.31 M2 + error.md #25 caller allowlist
allowed_caller_users.

### 4.32 M5 WAL tuning
db_wal_autocheckpoint_pages + db_wal_size_limit_bytes.

### 4.33 M9 change_log retention
ring + retention_days.

### 4.34 L4 watchdog tuning
probe_timeout + poll_interval.

### 4.35 L6 FTS rebuild retry budget

### 4.36 Issue 014 settings restore worker timeout
30s default.

### 4.37 UPLD-01 staging_promote_timeout clamp
[1, 300]s.

### 4.38 Batch 05 / Snake.md 7.20 DPAPI on-disk + plaintext in-memory

## 5. ما يَنتقل سلوكياً (preview)

> التَفاصيل في 19. مُجَرَّد preview:

- 3-role schema (standalone / server / client).
- 3-tier token encryption with self-describing prefixes.
- ContextVar-based per-request scope (R7-1).
- Atomic config update under single lock.
- Fail-closed validation.
- Path unification (LOCALAPPDATA).
- Centralized DEFAULTS + Events.
- 25+ historical fixes encoded.

## 6. ما لا يَنتقل بشكله الحالي (preview)

> التَفاصيل في 19:

- secret_store ownership shared with Communication (needs single owner).
- path_safety + messages = support primitives (not Configuration owned).
- settings_db = Database owned (Configuration just consumes).
- Tier 3 plaintext fallback (security WARNING-only).
- Legacy DPAPI envelope compat (deprecation pathway TBD).
- Manual sync between setting_keys.DEFAULTS + settings_db.insert_defaults.
- Windows-only DPAPI + Registry.
- Hardcoded Arabic in messages.
