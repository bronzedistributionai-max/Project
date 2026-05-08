# 08 — Colors Cache (Per-Status Color Mapping)

## 1. الغرض

`utils/colors.py` (194 سطر) — per-status hex color cache لـ table rendering. cosmetic لكن business-adjacent (status-driven).

## 2. الفكرة الأساسية

`get_row_color(DeadlineStatus.EXPIRED) → '#DC2626'`. user يُمكنه تَخصيص الـ colors في settings. الـ cache يَتجنّب DB read لكل cell render.

> "Embodies the second principle: 'zero hard-coding' — colors come from DB, not written in code. User changes colors from settings_window → colors are refreshed automatically via SETTINGS_CHANGED subscription → table updates."

## 3. السلوكيات الموجودة

### 3.1 Defaults

```python
_DEFAULTS = {
    DeadlineStatus.EXPIRED: '#DC2626',
    DeadlineStatus.DANGER:  '#EA580C',
    DeadlineStatus.WARNING: '#CA8A04',
    DeadlineStatus.SAFE:    '#16A34A',
    DeadlineStatus.NA:      '#9B8FD4',
}
```

5-color palette. used when DB unavailable أو user hasn't customized.

### 3.2 Key map

```python
_KEY_MAP = {
    ColorKeys.EXPIRED: DeadlineStatus.EXPIRED,
    ColorKeys.DANGER:  DeadlineStatus.DANGER,
    ColorKeys.WARNING: DeadlineStatus.WARNING,
    ColorKeys.SAFE:    DeadlineStatus.SAFE,
    ColorKeys.NA:      DeadlineStatus.NA,
}
```

DB key (string from `setting_keys.ColorKeys`) → DeadlineStatus enum.

### 3.3 Settings reader injection

```python
_settings_reader = None  # Callable[[str], str | None]

def set_settings_reader(fn):
    if fn is None: raise RuntimeError(...)
    _settings_reader = fn
```

- caller (main.py) injects `settings_db.get_color`.
- `colors.py` لا يَستورد settings_db مباشرة — utils/ stays framework-independent.

### 3.4 Subscribe to SETTINGS_CHANGED

```python
def subscribe_cache_refresh():
    event_bus.subscribe(Events.SETTINGS_CHANGED, _on_settings_changed)
```

نُودِيَ مرة واحدة في main.py بعد event_bus ready.

### 3.5 Double-Check Locking

```python
def _ensure_initialized():
    global _cache
    if _cache is not None:
        return  # check 1 (no lock)
    with _lock:
        if _cache is not None:
            return  # check 2 (with lock)
        try:
            _cache = _load_from_db()
        except Exception:
            _cache = dict(_DEFAULTS)
```

- check 1: 99.9% of calls early-return.
- check 2: only first caller initializes.

### 3.6 `get_row_color(status) → str`

```python
_ensure_initialized()
return _cache.get(status, _DEFAULTS[status])  # double safety net
```

never returns None. always valid hex string.

### 3.7 `refresh_cache()` — atomic

```python
with _lock:
    new_values = _load_from_db()  # or fallback
    if _cache is None:
        _cache = new_values
    else:
        _cache.clear()
        _cache.update(new_values)  # in-place update — preserve reference
```

> **invariant**: don't replace dict reference (other modules may hold reference).

### 3.8 `_load_from_db()`

```python
if _settings_reader is None:
    return dict(_DEFAULTS)
result = {}
for color_key, status in _KEY_MAP.items():
    value = _settings_reader(color_key)
    result[status] = value if value else _DEFAULTS[status]
return result
```

per-key fallback to defaults لو DB returns None.

## 4. القواعد والضمانات

### 4.1 Never returns None
double safety net: cache or defaults.

### 4.2 `set_settings_reader(None)` rejected
RuntimeError. prevents silent loss.

### 4.3 Auto-refresh on SETTINGS_CHANGED
subscriber pattern. main.py wires once.

### 4.4 Double-Check Locking = thread-safe init
99.9% of reads hit fast path (no lock).

### 4.5 In-place dict update
`_cache.clear() + update(...)` preserves reference. callers can hold reference safely.

### 4.6 Framework-independence
no imports from modules/ or ui/. settings reader injected.

### 4.7 2026-04-23 contract: deliberate exception to generation guard
> "Row colors are purely cosmetic and `get_row_color()` sits on a very hot render path; in client mode a per-call generation probe would also become an RPC."

trade-off accepted: missed refresh = stale decoration (cosmetic only). cannot corrupt data or business decisions.

### 4.8 Defaults on init failure
`_load_from_db` exception → DEFAULTS. never crashes table render.

## 5. الحالات الخاصة والـ edge cases

### 5.1 First call before `set_settings_reader`
- `_load_from_db` returns DEFAULTS (`_settings_reader is None` check).
- cache populated with DEFAULTS.
- subsequent `get_row_color` works.
- when user sets reader later، next refresh switches to DB values.

### 5.2 Custom hex stored as malformed
- `_settings_reader(key)` returns truthy garbage.
- `_load_from_db` accepts as-is.
- `get_row_color` returns garbage to caller.
- caller (Qt) may fail to render → fallback color or rendered as black.
- UI-side validation needed (in settings_window).

### 5.3 SETTINGS_CHANGED fires بدون color keys changed
`refresh_cache` reloads all 5 colors. wasteful but correct.

### 5.4 Multi-thread first call race
- thread A: `_cache is None` → enter lock.
- thread B: `_cache is None` → wait.
- A acquires، loads، releases.
- B acquires، sees `_cache is not None` → exit early.
- ✅ no double-load.

### 5.5 Refresh during render
- refresh holds lock، clear() + update().
- render holds reference to dict — sees mid-update state.
- mid-update: 3 keys old + 2 keys new.
- harmless — colors are cosmetic.

### 5.6 client mode (RPC for settings)
- `_settings_reader` = `settings_db.get_color` proxied via RPC.
- _load_from_db = 5 RPC calls.
- happens once per refresh (not per render).
- acceptable.

## 6. المشاكل أو التعقيدات

### 6.1 No generation guard (deliberate)
2026-04-23 contract justifies. lets stale colors persist لو event missed. acceptable for cosmetic data.

### 6.2 Mid-update dict visible to readers
clear() + update() not atomic. half-old-half-new dict visible briefly. cosmetic so acceptable.

### 6.3 Hex color validation absent
caller responsibility. settings_window validates UI-side، colors.py doesn't.

### 6.4 5 colors hardcoded
لو enum DeadlineStatus extended (e.g. EXPIRED_LONG)، `_KEY_MAP` و `_DEFAULTS` must extend. not enforced.

### 6.5 Module-level globals
`_settings_reader`، `_cache`، `_lock`. testing requires setup/teardown.

## 7. الكسور الحدودية

- لا يَستورد modules/.
- يَستورد `utils.deadline_status.DeadlineStatus` و `utils.setting_keys.ColorKeys`.
- subscribes to event_bus.
- pure utility module.

> **clean module** — مَطلوب نقل الـ injection pattern.

## 8. الدليل المختصر

- الملف: `utils/colors.py` (194 سطر).
- Functions: `set_settings_reader`، `subscribe_cache_refresh`، `get_row_color`، `refresh_cache`.
- Internal: `_load_from_db`، `_ensure_initialized`، `_on_settings_changed`.
- Module state: `_DEFAULTS`، `_KEY_MAP`، `_cache`، `_lock`، `_settings_reader`.
- Markers: 2026-04-23 contract (deliberate generation-guard exception).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Never returns None** — double safety net.
- **DI for settings reader** — utils/ framework-independent.
- **Auto-refresh on SETTINGS_CHANGED**.
- **Double-Check Locking** للـ thread-safe init.
- **In-place dict update** preserves reference.
- **Defaults on failure**.
- **Cosmetic data exception** for generation guard (trade-off).

### 9.2 ما لا يَجب نسخه (التنفيذ)
- module-level `_cache` — قد يَكون scoped service.
- DI via `set_settings_reader(fn)` — قد يَكون constructor injection.
- 5 hardcoded statuses — قد يَكون enum-driven.
- subscribe pattern — قد يَكون reactive computed.

### 9.3 الـ open questions
- color customization per-scope (workspace-level)?
- accessibility (contrast checks)?
- color blindness modes?
- runtime palette theming?
- per-user customization (vs per-machine)?
