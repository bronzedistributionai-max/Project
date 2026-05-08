# 11 — Settings DB Relation (`settings_db.py`) — Touched-by

> **ملاحظة الملكية**: `modules/settings_db.py` (684 سطر) **ليس مَملوكاً لـ Configuration & Identity**. مَلكيته الأساسية = **Database layer** (حُلِّل في `02_database/current/`). حُلِّل هنا فقط من زاوية cross-layer relation مع Configuration & Identity.

## 1. الغرض

`modules/settings_db.py` = DB-backed settings store. الـ third tier من الإعدادات (بعد app_config.json + local_settings.json):
- `app_settings` table: key-value pairs.
- thresholds (ALERT_THRESHOLD, DANGER_THRESHOLD، CHECK_INTERVAL، إلخ).
- system flags (AUTO_BACKUP، NOTIFY_STARTUP، NOTIFY_EXPIRED، REPEAT_NOTIFICATIONS).
- UI preferences (THEME، PAGE_SIZE، COLUMN_VISIBILITY).
- ACTIVE_SCOPE persistence.

## 2. علاقتها بـ Configuration & Identity

### 2.1 setting_keys.py defines the schema
- StrEnum classes (NotificationKeys، SystemKeys، UIKeys، إلخ) MUST match DB CHECK constraints.
- DEFAULTS في `setting_keys` MUST sync with `settings_db.insert_defaults()`.

### 2.2 app_state.load_active_scope_from_settings()
- Calls `settings_db.get_string(SystemKeys.ACTIVE_SCOPE)`.
- Persists across restarts.

### 2.3 Generation guard (M-01)
- `settings_db.get_generation()` exposed لـ logic threshold cache invalidation.
- Cross-layer contract documented في BL preservation summary.

### 2.4 Post-write hook (HI-2)
- `settings_db.register_post_write_hook(callback)` — synchronous post-commit notification.
- Used by logic لـ threshold cache refresh.

### 2.5 Atomic operations
- `set_value(key, value)` under write_lock.
- `set_value_atomic(key, value)` — F-018 hardening.

## 3. Cross-layer Contracts

### 3.1 ME-3 sync
**Configuration & Identity** (setting_keys.py):
```python
DEFAULT_ALERT_THRESHOLD_DAYS = 30
DEFAULT_DANGER_THRESHOLD_DAYS = 7
```

**Database** (settings_db.insert_defaults):
```python
INSERT INTO app_settings VALUES
    ('ALERT_THRESHOLD', '30'),
    ('DANGER_THRESHOLD', '7'),
```

**Manual sync required** — line 28 comment في setting_keys warns.

### 3.2 R5-4 generation guard
**Configuration & Identity** (setting_keys.py): defines key.
**Database** (settings_db): exposes `get_generation()`.
**BL** (logic.py): consumes generation للـ cache invalidation.

### 3.3 ACTIVE_SCOPE persistence
**Configuration & Identity** (app_state.py): in-memory `_active_scope` + ContextVar.
**Database** (settings_db.py): persists `ACTIVE_SCOPE` row.
**Identity flow**: load_active_scope_from_settings() على main boot → set_active_scope().

## 4. ما تَملكه Configuration & Identity حول settings_db

- **Schema definition** (StrEnum keys في setting_keys.py).
- **DEFAULTS values** (في setting_keys.py).
- **Range constraints** (documented في setting_keys comments).
- **app_state.load_active_scope_from_settings()** (boot flow).

## 5. ما لا تَملكه Configuration & Identity

- **DB schema migration** (Database layer).
- **Atomic SQL operations** (Database layer).
- **Generation guard implementation** (Database layer + BL).
- **Post-write hook delivery** (Database layer + cross-cutting).
- **Lock acquisition** (write_lock = cross-cutting).

## 6. ما يَنتقل سلوكياً (cross-layer)

- 3-tier settings architecture (file، per-PC، DB).
- StrEnum + DB CHECK alignment.
- ACTIVE_SCOPE persistence + load على boot.
- Generation guard pattern (between Identity defines + DB exposes + BL consumes).
- DEFAULTS single source في setting_keys.
- Manual ME-3 sync responsibility.

## 7. ما لا يَنتقل بشكله الحالي

- Manual sync between setting_keys.DEFAULTS و settings_db.insert_defaults() = brittle.
- No automated drift detection.
- Documented في comments فقط.

## 8. الدليل المختصر

**File**: `modules/settings_db.py` (684 سطر).

**Public surface (relevant for Identity)**:
- `get_string(key, default=None)`.
- `get_int(key, default=None)`.
- `get_bool(key, default=False)`.
- `set_value(key, value)`.
- `set_value_atomic(key, value)`.
- `get_generation()`.
- `register_post_write_hook(callback)`.
- `insert_defaults()` (boot setup).

**Cross-layer markers**:
- ME-3 (sync مع setting_keys.DEFAULTS).
- M-01 (generation guard).
- HI-2 (synchronous post-write hook).
- F-018 (atomic set).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً (Cross-layer guarantees)
- 3-tier settings (file + per-PC + DB).
- Schema alignment (StrEnum + DB CHECK).
- DEFAULTS single source (setting_keys).
- ACTIVE_SCOPE persistence flow.
- Generation guard pattern.

### 9.2 ما لا يَنتقل بشكله الحالي
- Manual sync (setting_keys.DEFAULTS ↔ settings_db.insert_defaults).
- 684-line settings_db single file.

### 9.3 Ownership Note
- **Schema definition**: Configuration & Identity (setting_keys).
- **DB-backed storage**: Database layer (settings_db).
- **Cross-layer contracts**: shared (ME-3 sync، M-01 generation، HI-2 hook).

### 9.4 Cross-layer guarantees المَطلوب الحفاظ عليها

**يَجِب على `future/`**:
- الحفاظ على schema-DB alignment (أي تَغيير في schema = تَحديث في كلا الطبقتين).
- الحفاظ على generation guard pattern (regardless of mechanism).
- الحفاظ على post-write hook synchronous semantics (HI-2).
- الحفاظ على ACTIVE_SCOPE persistence (مَكان التَخزين مَفتوح).
- الحفاظ على DEFAULTS single source (مَكان التَعريف مَفتوح).

**مرشح للحسم في `future/`**:
- مَن يَملك schema definition (Configuration vs Database vs shared).
- شَكل الـ sync (manual vs migration tool vs single source).
- شَكل الـ DB-backed settings (SQLite table vs file vs DB-of-config).
