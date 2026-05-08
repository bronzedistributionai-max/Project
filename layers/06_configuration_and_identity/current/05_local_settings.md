# 05 — Local Settings (`local_settings.py`)

## 1. الغرض

`utils/local_settings.py` (134 سطر) = per-machine settings file. 3 keys فقط لا تُزامَن مع shared app_settings DB:
- `theme` (light/dark).
- `START_ON_BOOT` (auto-startup flag).
- `notifications_enabled_on_this_pc` (R3-6).

## 2. الفكرة الأساسية

### 2.1 Why per-PC?
- **theme**: user preference، may differ per PC (laptop vs desktop).
- **START_ON_BOOT**: Windows Registry flag، per-PC inherently.
- **notifications_enabled_on_this_pc** (R3-6): client PC may want notifications muted while server PC notifies.

### 2.2 File location
`%LOCALAPPDATA%/TrademarkMonitor/local_settings.json`.

### 2.3 Permissive read، strict write
- `_read(strict=False)`: returns {} على parse error (read paths tolerate corruption).
- `_read(strict=True)`: raises على parse error (write paths refuse to overwrite malformed).

### 2.4 F-008 atomic write
`set()` wraps read-modify-write في `_lock`. concurrent set() calls serialized.

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
PATH = BASE_DIR / 'local_settings.json'
DEFAULTS = {
    'theme': 'light',
    'START_ON_BOOT': False,
    'notifications_enabled_on_this_pc': True,
}

def get(key, default=None) → Any
def set(key, value) → None
def all() → dict

class LocalSettingsError(Exception): ...
```

### 3.2 _read flow

```python
def _read(strict=False) → dict:
    if not PATH.exists():
        return {}
    
    try:
        data = json.loads(PATH.read_text())
    except (json.JSONDecodeError, OSError) as e:
        if strict:
            raise LocalSettingsError(f"failed to parse {PATH}: {e}") from e
        logger.error("local_settings malformed; using defaults")
        return {}
    
    if not isinstance(data, dict):
        if strict:
            raise LocalSettingsError("root not dict")
        logger.error("local_settings root not dict; using defaults")
        return {}
    
    return data
```

### 3.3 _write atomic

```python
def _write(data):
    tmp = PATH.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps(data, indent=2))
        os.replace(tmp, PATH)  # atomic
    except OSError as e:
        logger.warning(f"local_settings write failed: {e}")
```

### 3.4 set() under lock (F-008)

```python
_lock = threading.Lock()

def set(key, value):
    with _lock:
        try:
            data = _read(strict=True)  # refuse overwrite if malformed
        except LocalSettingsError:
            logger.error("local_settings malformed; refusing to overwrite")
            raise
        data[key] = value
        _write(data)
```

### 3.5 get() fallback chain

```python
def get(key, default=None):
    data = _read()  # permissive
    if key in data:
        return data[key]
    if key in DEFAULTS:
        return DEFAULTS[key]
    return default
```

### 3.6 all() merged

```python
def all() → dict:
    data = _read()
    return {**DEFAULTS, **data}  # file overrides defaults
```

## 4. القواعد والضمانات

### 4.1 F-008 atomic write
**الضمان**: concurrent set() calls serialized. لا lost-update race.
**لو ضاع**: 2 saves concurrent → one wins, other's value lost.

### 4.2 Permissive read
**الضمان**: corrupted file لا يُحَطِّم app على read.
**Trade-off**: silent fall-back to defaults — user may not see error.

### 4.3 F-002-class strict write
**الضمان**: malformed file لا يُسْتَبْدَل.
**لو ضاع**: corrupted file overwritten + recovery hard.

### 4.4 Atomic write pattern
**الضمان**: tmp + os.replace = atomic. لا partial writes.

### 4.5 R3-6 notifications_enabled_on_this_pc
**الضمان**: per-PC mute (e.g. quiet client PC).
**لو ضاع**: forced notifications على every PC.

### 4.6 BASE_DIR location
**الضمان**: per-user file (LOCALAPPDATA scope).
**لو ضاع**: cross-user data leak.

## 5. الـ Edge cases المُعالَجة

- File missing → `_read` returns {}، `get()` falls back to DEFAULTS.
- Root not dict → log error، treated as empty.
- Parse error in read path → permissive {} + DEFAULTS.
- Parse error in write path → strict raises LocalSettingsError.
- Write failure → log warning، execution continues (caller doesn't see exception).
- Concurrent set() → lock serializes.
- Get() with key not in DEFAULTS and not in file → returns user-supplied default.
- Set() value of any type → JSON serialization may fail (caller responsible).

## 6. التَعقيدات

- 134 سطر — small.
- Dual read modes (permissive vs strict) = subtle distinction.
- No validation on values written — caller responsible for schema.
- get() doesn't hold lock — read may race with concurrent write (acceptable for read-heavy).

## 7. كسور الحدود

### 7.1 local_settings → utils.helpers (BASE_DIR)
- canonical path location.
- acceptable.

### 7.2 No DB
- pure file-based.

### 7.3 No imports from project modules
- pure stdlib (json، threading، logging).
- Role model.

### 7.4 Consumed by:
- main.py (theme على startup).
- settings_window.py (UI for editing).
- notifier.py (R3-6 check).
- startup_manager.py (linked to START_ON_BOOT).

## 8. الدليل المختصر

**File**: `utils/local_settings.py` (134 سطر).

**Public**: PATH، DEFAULTS، get، set، all، LocalSettingsError.

**State**: `_lock` (Lock).

**Markers**: F-008، R3-6، R-Component E، F-002-class.

**Key thresholds**: PATH = BASE_DIR / 'local_settings.json'.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Per-PC scope concept.
- Permissive read / strict write distinction.
- F-008 atomic set().
- Atomic write pattern (tmp + replace).
- DEFAULTS fallback chain.
- R3-6 per-PC opt-out for notifications.

### 9.2 ما لا يَنتقل بشكله الحالي
- Module-level globals.
- No validation على written values.
- Hardcoded 3-key schema.

### 9.3 ما هو غير مَحسوم
- شَكل الـ per-PC storage (file vs registry vs DB).
- شَكل الـ schema validation (none vs JSON schema vs dataclass).
- شَكل الـ multi-PC sync (none vs explicit sync vs replicated).
- هل theme + START_ON_BOOT يُمكنان الـ مزامنة عبر cloud؟
