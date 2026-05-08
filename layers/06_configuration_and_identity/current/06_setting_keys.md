# 06 — Setting Keys (`setting_keys.py`)

## 1. الغرض

`utils/setting_keys.py` (206 سطر) = single source of truth لـ:
1. **StrEnum classes** naming rows في `app_settings` table.
2. **DEFAULTS + module constants** replacing scattered magic numbers (ME-3 + LO-1).
3. **Events enum** للـ event_bus.
4. **NotificationActions + ChangeType enums** للـ history_db audit.

## 2. الفكرة الأساسية

### 2.1 Framework-independent
**No imports** من أي project module. لا حتى logger.
- يُسْتَهْلَك من كل الطبقات: settings_db، logic، scheduler، settings_window، colors، import_writer.
- لا circular import risk.

### 2.2 ME-3 centralized thresholds
Pre-fix: `DEFAULT_ALERT_THRESHOLD_DAYS = 30` was duplicated في settings_db + logic + import_writer.
Post-fix: single source.

### 2.3 LO-1 bounded constants
- `SQLITE_BATCH_CHUNK = 500` (max IN-clause 999، headroom).
- `DEAD_LETTER_MAX = 5000` (in-memory retry set bound).

### 2.4 StrEnum values match DB
```python
class NotificationActions(StrEnum):
    OK = 'OK'           # MUST match DB CHECK constraint
    VIEWED_DETAILS = 'VIEWED_DETAILS'
```

If DB schema changes value → enum must follow.

## 3. السلوكيات الفعلية

### 3.1 Module constants

```python
# Lines 30-31
DEFAULT_ALERT_THRESHOLD_DAYS = 30
DEFAULT_DANGER_THRESHOLD_DAYS = 7

# Line 37
SQLITE_BATCH_CHUNK = 500  # LO-1

# Line 42
DEAD_LETTER_MAX = 5000  # LO-1
```

### 3.2 NotificationKeys (lines 45-62)

```python
class NotificationKeys(StrEnum):
    ALERT_THRESHOLD = 'ALERT_THRESHOLD'        # CHECK >= 1 day
    DANGER_THRESHOLD = 'DANGER_THRESHOLD'      # CHECK >= 1 day
    CHECK_INTERVAL = 'CHECK_INTERVAL'          # CHECK >= 1 minute
    NOTIFY_STARTUP = 'NOTIFY_STARTUP'          # bool
    NOTIFY_EXPIRED = 'NOTIFY_EXPIRED'          # bool
    REPEAT_NOTIFICATIONS = 'REPEAT_NOTIFICATIONS'  # bool
```

### 3.3 ColorKeys (lines 64-76)

```python
class ColorKeys(StrEnum):
    EXPIRED = 'COLOR_EXPIRED'
    DANGER = 'COLOR_DANGER'
    WARNING = 'COLOR_WARNING'
    SAFE = 'COLOR_SAFE'
    NA = 'COLOR_NA'
    # Names match DeadlineStatus enum (intentional)
```

### 3.4 SystemKeys (lines 79-106)

```python
class SystemKeys(StrEnum):
    RUN_ON_STARTUP = 'RUN_ON_STARTUP'
    AUTO_BACKUP = 'AUTO_BACKUP'
    MAX_BACKUPS = 'MAX_BACKUPS'                # default = backup_retention_count
    HISTORY_RETENTION_DAYS = 'HISTORY_RETENTION_DAYS'  # >= 30 or 0 to disable
    LAST_RESET_DATE = 'LAST_RESET_DATE'
    NOTIFY_STARTUP_LAST_FIRED = 'NOTIFY_STARTUP_LAST_FIRED'  # Batch 07 / Snake.md 6.10
    ACTIVE_SCOPE = 'ACTIVE_SCOPE'              # workspace identity
    IMPORT_BATCH_SIZE = 'IMPORT_BATCH_SIZE'    # 1-10000
    IMPORT_MAX_ROWS = 'IMPORT_MAX_ROWS'        # 200000 default
    DEAD_LETTER_PERSIST = 'DEAD_LETTER_PERSIST'
    # ... more system settings
```

### 3.5 UIKeys (lines 108-118)

```python
class UIKeys(StrEnum):
    COLUMN_VISIBILITY = 'COLUMN_VISIBILITY'
    FONT_SIZE = 'FONT_SIZE'
    THEME = 'THEME'
    PAGE_SIZE = 'PAGE_SIZE'
```

### 3.6 Events (lines 120-186)

```python
class Events(StrEnum):
    # Settings + lifecycle
    SETTINGS_CHANGED = 'SETTINGS_CHANGED'
    SCHEDULER_INTERVAL_CHANGED = 'SCHEDULER_INTERVAL_CHANGED'
    THEME_CHANGED = 'THEME_CHANGED'
    
    # Cases
    CASE_ADDED = 'case_added'
    CASE_UPDATED = 'case_updated'
    CASE_DELETED = 'case_deleted'
    CASE_RESTORED = 'case_restored'  # error.md #27
    
    # Import
    IMPORT_STARTED = 'IMPORT_STARTED'
    IMPORT_COMPLETED = 'IMPORT_COMPLETED'
    IMPORT_PROGRESS_UPDATE = 'IMPORT_PROGRESS_UPDATE'  # R6-15
    IMPORT_IN_PROGRESS_START = 'IMPORT_IN_PROGRESS_START'  # R6-15
    
    # Maintenance
    HISTORY_CLEANED = 'HISTORY_CLEANED'                    # error.md #26
    DELETIONS_PURGED = 'DELETIONS_PURGED'                  # error.md #26
    
    # Health
    DB_HEALTH_DEGRADED = 'DB_HEALTH_DEGRADED'              # error.md #28
    AUDIT_LOG_FAILURE = 'AUDIT_LOG_FAILURE'
    BACKUP_FALLBACK_USED = 'BACKUP_FALLBACK_USED'         # F-38
    
    # Cycle protection
    CIRCUIT_BREAKER_OPENED = 'CIRCUIT_BREAKER_OPENED'
    CIRCUIT_BREAKER_CLOSED = 'CIRCUIT_BREAKER_CLOSED'
    
    # Communication
    SERVER_UNREACHABLE = 'SERVER_UNREACHABLE'
    SERVER_RECONNECTED = 'SERVER_RECONNECTED'
    RPC_DISABLED = 'RPC_DISABLED'                          # R9-2
    RPC_ENABLED = 'RPC_ENABLED'                            # R9-2
    FORCE_RESYNC = 'FORCE_RESYNC'                          # R3-1
    
    # Cycles
    NOTIFICATION_DROPPED = 'NOTIFICATION_DROPPED'
    MIDNIGHT_RESET_REQUESTED = 'MIDNIGHT_RESET_REQUESTED'  # Batch 03
    
    # Sample data
    SAMPLE_DATA_LOADED = 'SAMPLE_DATA_LOADED'              # Batch 07
    
    # Columns/statuses
    COLUMNS_CHANGED = 'COLUMNS_CHANGED'
    STATUSES_CHANGED = 'STATUSES_CHANGED'
    DAILY_RESET_OK = 'daily_reset_ok'
```

### 3.7 NotificationActions (lines 188-195)

```python
class NotificationActions(StrEnum):
    OK = 'OK'                          # MUST match DB CHECK constraint
    VIEWED_DETAILS = 'VIEWED_DETAILS'
```

### 3.8 ChangeType (lines 198-206)

```python
class ChangeType(StrEnum):
    INSERT = 'INSERT'                  # MUST match DB CHECK constraint
    UPDATE = 'UPDATE'
    DELETE = 'DELETE'
    IMPORT = 'IMPORT'
```

## 4. القواعد والضمانات

### 4.1 ME-3 centralized thresholds
**الضمان**: drift between settings_db DEFAULTS و logic / import_writer / scheduler مَحظور (في الكود الحالي).
**Trade-off**: manual sync مع settings_db.insert_defaults() لـ initial DB seed.

### 4.2 LO-1 bounded constants
**الضمان**: SQLITE_BATCH_CHUNK + DEAD_LETTER_MAX = single source.

### 4.3 No project imports
**الضمان**: framework-independent. usable from any layer.

### 4.4 StrEnum values match DB CHECK constraints
**الضمان**: enum value tests pass DB validation.
**Tripwire**: لو DB schema changes value → enum MUST follow.

### 4.5 Events StrEnum
**الضمان**: typed event constants. consumer ↔ publisher alignment.

### 4.6 Range constraints documented في comments
**الضمان**: caller-side validation reference:
- CHECK_INTERVAL >= 1 minute.
- ALERT_THRESHOLD >= 1 day.
- DANGER_THRESHOLD >= 1 day.
- HISTORY_RETENTION_DAYS >= 30 or 0 to disable.

## 5. الـ Edge cases المُعالَجة

- StrEnum value mismatch مع DB → DB INSERT fails (CHECK constraint).
- Enum string comparison → automatic via StrEnum equality.
- Import-time circular → impossible (no imports from project).
- Renaming enum value → caller-site code changes + DB migration required.

## 6. التَعقيدات

- 206 سطر — small.
- Manual sync between local DEFAULTS و settings_db.insert_defaults() (line 28 comment warns).
- StrEnum values doubly-tied (Python code + DB CHECK constraints).
- Color constant names tied to DeadlineStatus enum (intentional but coupling).

## 7. كسور الحدود

### 7.1 No imports من project
- pure stdlib (StrEnum from enum module).
- Role model.

### 7.2 Used by:
- settings_db (insert_defaults).
- logic.py (threshold reading).
- scheduler.py (job IDs، interval reading).
- settings_window.py (UI for editing).
- colors.py (KEY_MAP).
- import_writer (IMPORT_BATCH_SIZE).
- modules.logic (DEAD_LETTER_MAX).
- event_bus (Events constants).
- history_db (NotificationActions، ChangeType for audit).

### 7.3 Touched by DB layer
- StrEnum values aligned with DB CHECK constraints.
- Migration version-tied.

## 8. الدليل المختصر

**File**: `utils/setting_keys.py` (206 سطر).

**Public**:
- Constants: `DEFAULT_ALERT_THRESHOLD_DAYS=30`, `DEFAULT_DANGER_THRESHOLD_DAYS=7`, `SQLITE_BATCH_CHUNK=500`, `DEAD_LETTER_MAX=5000`.
- Enums: `NotificationKeys`, `ColorKeys`, `SystemKeys`, `UIKeys`, `Events`, `NotificationActions`, `ChangeType`.

**Markers**: ME-3, LO-1, Batch 07 / Snake.md 6.10, R9-2, R3-1, R6-15, Batch 03, error.md #26, error.md #27, F-38, R-Component E.

**Key constraints documented**:
- CHECK_INTERVAL >= 1.
- ALERT_THRESHOLD >= 1 day.
- DANGER_THRESHOLD >= 1 day.
- HISTORY_RETENTION_DAYS >= 30 or 0.
- IMPORT_BATCH_SIZE 1-10000.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- ME-3 centralized thresholds.
- LO-1 bounded constants.
- StrEnum + DB CHECK alignment.
- Events typed enum.
- No project imports.
- Range constraints documented.

### 9.2 ما لا يَنتقل بشكله الحالي
- Manual sync مع settings_db.insert_defaults.
- 206-line single file.
- Color constant names tied to DeadlineStatus (coupling).

### 9.3 ما هو غير مَحسوم
- شَكل الـ constants (Python module vs JSON schema vs DB-driven).
- شَكل الـ enum-DB sync (manual vs migration tool).
- شَكل الـ Events (StrEnum vs message broker schema).
- شَكل الـ DEFAULTS (code vs config vs DB seed).
- هل i18n للـ enum labels (غير الـ values) يُضاف؟
