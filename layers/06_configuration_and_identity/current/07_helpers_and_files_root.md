# 07 — Helpers + Files Root (`helpers.py` + `files_root.py`)

## 1. الغرض

ملفان foundation:
- **`utils/helpers.py`** (187 سطر) = path foundation (BASE_DIR + DATA_DIR + DB_PATH + ensure_dirs + cleanup_backups).
- **`utils/files_root.py`** (96 سطر) = role-based attachment root routing.

## 2. الفكرة الأساسية

### 2.1 helpers.py = single source for paths
APP_NAME + BASE_DIR + DATA_DIR + DB_PATH + BACKUPS_DIR + CASE_FILES_DIR + STAGING_DIR.

كل module يَستورد من هنا — لا duplication.

### 2.2 2026-04-18 path unification
**Pre-fix**: dev mode used project folder، frozen used LOCALAPPDATA → DB divergence + bugs على cross-mode operations.

**Post-fix**: `get_base_dir()` ALWAYS returns `%LOCALAPPDATA%/TrademarkMonitor` (frozen + dev).

### 2.3 F-11 NO mkdir at module import
Pre-fix: `BASE_DIR.mkdir(...)` called at import time → permission issues + side effects.

Post-fix: `ensure_dirs()` called from `main()` at startup ONLY.

### 2.4 F-002 fail-loud per-path
Each mkdir في own try/except → caller can identify exact failing path via `DataDirectoryError.path`.

### 2.5 files_root.py = role-based routing
```
no config (first-run / standalone) → CASE_FILES_DIR (local)
role=client → files_root_unc (UNC path)
role=server → files_root_local (or CASE_FILES_DIR fallback)
role=standalone → CASE_FILES_DIR
```

### 2.6 F-001 + F-005 fail-closed
Pre-fix: silent exception swallow → fall back to local disk.
Post-fix: raise ConfigError على misconfig.

## 3. السلوكيات الفعلية — helpers.py

### 3.1 Constants (lines 21-48)

```python
APP_NAME = 'TrademarkMonitor'
BASE_DIR = get_base_dir()                  # %LOCALAPPDATA%/TrademarkMonitor
DATA_DIR = BASE_DIR / 'data'
DB_PATH = DATA_DIR / 'app.db'
BACKUPS_DIR = DATA_DIR / 'backups'
CASE_FILES_DIR = DATA_DIR / 'case_files'
STAGING_DIR = DATA_DIR / '_staging'        # R2-11
```

### 3.2 get_base_dir() (lines 24-40)

```python
def get_base_dir() → Path:
    # 2026-04-18 unification: always LOCALAPPDATA
    localappdata = os.environ.get('LOCALAPPDATA')
    if localappdata:
        return Path(localappdata) / APP_NAME
    # Fallback: home/AppData/Local
    return Path.home() / 'AppData' / 'Local' / APP_NAME
```

**Lines 27-32 docstring**:
> "Pre-fix dev mode forked to project folder, caused DB divergence between frozen + dev."

### 3.3 F-11 NO mkdir at import

```python
# Line 39 comment:
# Do NOT mkdir here. ensure_dirs() called from main() at startup only.
```

### 3.4 ensure_dirs() (lines 74-131) — F-002 fail-loud

```python
def ensure_dirs() → None:
    """Create all required directories. F-002: fail-loud per-path."""
    paths = [BASE_DIR, DATA_DIR, BACKUPS_DIR, CASE_FILES_DIR, STAGING_DIR]
    for path in paths:
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise DataDirectoryError(
                f"failed to create {path}: {e}",
                path=path
            ) from e
```

### 3.5 DataDirectoryError (lines 50-71)

```python
class DataDirectoryError(Exception):
    """F-002: per-path attribution. Caller can branch on .path."""
    def __init__(self, message, path):
        super().__init__(message)
        self.path = path  # Path object for diagnostic
```

### 3.6 cleanup_backups (lines 146-187)

```python
_DEFAULT_MAX_BACKUPS = 5

def cleanup_backups(prefix: str, max_n: int) → None:
    """
    Keep only most recent max_n backup files matching {prefix}*.db.
    Used for: app_backup_*.db, manual_backup_*.db, pre_import_*.db.
    
    max_n passed by caller (NOT from settings_db) to avoid circular import.
    """
    if max_n < 1:
        logger.warning(f"max_n={max_n} invalid; using default {_DEFAULT_MAX_BACKUPS}")
        max_n = _DEFAULT_MAX_BACKUPS
    
    backups = sorted(BACKUPS_DIR.glob(f"{prefix}*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[max_n:]:
        try:
            old.unlink()
        except OSError as e:
            logger.warning(f"failed to remove {old}: {e}")
            # continue (non-fatal)
```

## 4. السلوكيات الفعلية — files_root.py

### 4.1 get() flow (lines 19-96)

```python
def get() → Path:
    """Role-based attachment root."""
    
    # No config exists → first-run / standalone fallback
    if not app_config.exists():
        return CASE_FILES_DIR
    
    # Load config (may raise ConfigError — F-001 fail-closed)
    cfg = app_config.load()
    role = cfg['role']
    
    if role == 'client':
        unc = cfg.get('files_root_unc', '')
        if not unc:
            raise ConfigError("client role missing files_root_unc")  # F-001 fail-closed
        return Path(unc)
    
    elif role == 'server':
        local = cfg.get('files_root_local', '')
        if not local:
            raise ConfigError("server role missing files_root_local")  # F-005 defence-in-depth
        return Path(local)
    
    else:  # standalone
        return CASE_FILES_DIR
```

### 4.2 F-001 (lines 34-45)
Pre-fix: blanket `except: return CASE_FILES_DIR` swallowed all errors.
Post-fix: raise ConfigError. caller decides.

### 4.3 F-005 (lines 80-93)
Pre-fix: empty `files_root_local` → `Path("")` → CWD.
Post-fix: explicit empty check + ConfigError.

## 5. القواعد والضمانات

### 5.1 helpers — 2026-04-18 path unification
**الضمان**: frozen + dev share same DB.
**لو ضاع**: DB divergence → "where did my data go?" bugs.

### 5.2 helpers — F-11 NO mkdir at import
**الضمان**: import side-effect-free.
**لو ضاع**: permission errors على import (e.g. read-only mount).

### 5.3 helpers — F-002 fail-loud per-path
**الضمان**: caller knows exact failing path.
**لو ضاع**: generic "directory creation failed" أحياناً.

### 5.4 helpers — DataDirectoryError preserves __cause__
**الضمان**: full traceback.

### 5.5 helpers — cleanup_backups graceful على unlink failure
**الضمان**: failure على one file لا يَمْنَع cleanup للأخرى.

### 5.6 helpers — cleanup_backups max_n parameter (NOT from settings_db)
**الضمان**: لا circular import.

### 5.7 helpers — No imports from utils/modules
**الضمان**: framework-independent foundation.

### 5.8 files_root — F-001 fail-closed
**الضمان**: misconfig surfaces as ConfigError.
**لو ضاع**: attachments stored locally while DB points elsewhere.

### 5.9 files_root — F-005 defence-in-depth
**الضمان**: empty server path detected at routing time (not just config load).

### 5.10 files_root — Standalone fallback
**الضمان**: first-run / standalone works without config.

## 6. الـ Edge cases المُعالَجة

### helpers
- LOCALAPPDATA env var unset → fallback to home/AppData/Local.
- Directory already exists → mkdir(..., exist_ok=True) succeeds.
- Permission denied على mkdir → DataDirectoryError raised.
- Backup glob matches zero files → loop returns normally.
- Backup unlink fails → log + continue.
- max_n < 1 → use _DEFAULT_MAX_BACKUPS (5).
- Concurrent cleanup_backups → idempotent (file may be deleted by other process، caught + continue).

### files_root
- No config file exists → CASE_FILES_DIR (first-run).
- Role unknown (future role addition) → CASE_FILES_DIR fallback (line 96).
- Client config missing files_root_unc → ConfigError.
- Server config missing/empty files_root_local → ConfigError.
- UNC path syntactically valid but unreachable → Path() succeeds (no preflight check; consumers handle).

## 7. التَعقيدات

### helpers
- 187 سطر — small.
- BASE_DIR computed at import → lifecycle assumption (LOCALAPPDATA env).
- DataDirectoryError dual representation (message + path).
- _DEFAULT_MAX_BACKUPS = 5 hardcoded.

### files_root
- 96 سطر — small.
- Lazy import of app_config (line 53) لـ delay validation.
- F-001 vs F-005 distinction: silent-swallow removed (F-001) + defence-in-depth empty check (F-005).

## 8. كسور الحدود

### 8.1 helpers → no project imports
- pure stdlib.
- **Role model**.

### 8.2 helpers → consumed by:
- local_settings (BASE_DIR).
- secret_store (BASE_DIR for entropy).
- database (DB_PATH).
- file_manager (CASE_FILES_DIR).
- upload_staging (STAGING_DIR).
- import_writer (BACKUPS_DIR + cleanup_backups).
- scheduler (cleanup_backups).

### 8.3 files_root → app_config (lazy)
- imports app_config in function body.
- raises ConfigError (acceptable cross-cutting).

### 8.4 files_root → consumed by:
- file_manager (per-case folder routing).

## 9. الدليل المختصر

**Files**:
- `utils/helpers.py` (187 سطر).
- `utils/files_root.py` (96 سطر).

**helpers public surface**:
- Constants: APP_NAME, BASE_DIR, DATA_DIR, DB_PATH, BACKUPS_DIR, CASE_FILES_DIR, STAGING_DIR.
- Functions: get_base_dir, ensure_dirs, cleanup_backups.
- Exception: DataDirectoryError.

**files_root public surface**: get().

**Markers**:
- helpers: F-11، F-002، 2026-04-18 unification, R2-11.
- files_root: F-001، F-005.

**Constants**:
- helpers: APP_NAME='TrademarkMonitor'، _DEFAULT_MAX_BACKUPS=5.

## 10. ملاحظات للمستقبل

### 10.1 ما يَنتقل سلوكياً

**helpers**:
- Single source of truth for paths.
- 2026-04-18 unification (LOCALAPPDATA dev + frozen).
- F-11 NO mkdir at import.
- F-002 fail-loud per-path (DataDirectoryError with .path).
- ensure_dirs() called from main() only.
- cleanup_backups graceful على unlink failure.
- No project imports (clean foundation).

**files_root**:
- Role-based attachment routing.
- F-001 fail-closed (no silent exception swallow).
- F-005 defence-in-depth (empty path check).
- Standalone fallback.

### 10.2 ما لا يَنتقل بشكله الحالي

**helpers**:
- BASE_DIR computed at import (lifecycle assumption).
- Hardcoded _DEFAULT_MAX_BACKUPS = 5.
- Hardcoded subdirectory names (data، backups، case_files، _staging).
- Windows-favorable LOCALAPPDATA naming.

**files_root**:
- Hardcoded role list.
- Lazy app_config import pattern.

### 10.3 ما هو غير مَحسوم

- شَكل الـ path foundation (helpers vs DI vs config-driven).
- شَكل الـ ensure_dirs (called from main vs declarative bootstrap).
- شَكل الـ cleanup_backups (sync vs async vs scheduled job).
- شَكل الـ role-based routing (config-driven vs strategy pattern).
- هل cross-platform path conventions يُدعَمن (LOCALAPPDATA Windows-specific)?
- هل multi-user / multi-instance على same machine يُدعَم؟
