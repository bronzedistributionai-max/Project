# 09 — Colors (User Preferences for Row Tinting)

## 1. الغرض

`utils/colors.py` (194 سطر) — row color cache per `DeadlineStatus`. user-customizable عبر settings. cosmetic، event-driven refresh، Double-Check Locking للـ thread safety.

## 2. الفكرة الأساسية

> "Embodies the second principle: 'zero hard-coding' — colors come from DB، not written in code."
>
> "User changes colors from settings_window → colors are refreshed automatically via SETTINGS_CHANGED subscription → table updates."

## 3. السلوكيات الموجودة

### 3.1 الـ State

```python
_DEFAULTS = {
    DeadlineStatus.EXPIRED: '#DC2626',
    DeadlineStatus.DANGER:  '#EA580C',
    DeadlineStatus.WARNING: '#CA8A04',
    DeadlineStatus.SAFE:    '#16A34A',
    DeadlineStatus.NA:      '#9B8FD4',
}

_KEY_MAP = {  # ColorKeys → DeadlineStatus
    ColorKeys.EXPIRED: DeadlineStatus.EXPIRED,
    ...
}

_cache: dict | None = None
_lock = threading.Lock()
_settings_reader = None  # injected
```

### 3.2 Dependency Injection (لا direct DB import)

```python
def set_settings_reader(fn):
    """Inject the settings reader callable — called once from main.py."""
    if fn is None:
        raise RuntimeError(...)
    global _settings_reader
    _settings_reader = fn
```

> "⚠️ Framework-independent: no imports from modules/ or ui/. The settings reader is injected via set_settings_reader() to keep the dependency direction correct (utils/ does not import modules/)."

main.py initialization:
```python
colors.set_settings_reader(settings_db.get_color)
```

### 3.3 Double-Check Locking

```python
def _ensure_initialized():
    if _cache is not None:
        return  # check 1: fast path (no lock)
    with _lock:
        if _cache is not None:
            return  # check 2: safe path (locked)
        try:
            _cache = _load_from_db()
        except Exception:
            _cache = dict(_DEFAULTS)
```

> "Check 1 without lock (fast — 99.9% of calls). Check 2 after lock (safe — only once)."

### 3.4 Public API

```python
def get_row_color(status: DeadlineStatus) -> str:
    _ensure_initialized()
    return _cache.get(status, _DEFAULTS[status])
```

> "Never returns None — double safety net: cache first، then _DEFAULTS."

### 3.5 Auto-refresh

```python
def subscribe_cache_refresh():
    event_bus.subscribe(Events.SETTINGS_CHANGED, _on_settings_changed)

def _on_settings_changed(data=None):
    refresh_cache()

def refresh_cache():
    with _lock:
        try:
            new_values = _load_from_db()
        except Exception:
            new_values = dict(_DEFAULTS)
        if _cache is None:
            _cache = new_values
        else:
            _cache.clear()
            _cache.update(new_values)  # atomic in-place
```

### 3.6 Consistency contract — DELIBERATE EXCEPTION (2026-04-23)

> "settings_db.get_generation() is the authoritative invalidation signal for long-lived settings-derived snapshots، but this cache is the deliberate exception. Row colors are purely cosmetic and get_row_color() sits on a very hot render path; in client mode a per-call generation probe would also become an RPC. We therefore keep colors event-driven via SETTINGS_CHANGED."
>
> "Trade-off accepted: a missed refresh can leave temporarily stale decoration، but it cannot corrupt data or business decisions the way a stale threshold cache would."

## 4. القواعد والضمانات

### 4.1 Never returns None
fallback chain: cache lookup → DEFAULTS dict.

### 4.2 Independent of modules/
no `from modules import ...`. uses dependency injection.

### 4.3 Default fallback على DB failure
لو `_load_from_db()` raises، DEFAULTS used. logger warning. application لا يَسقط.

### 4.4 Atomic in-place refresh
`_cache.clear() + update()` بدلاً من replacement. references stay valid.

### 4.5 Auto-refresh على SETTINGS_CHANGED
event_bus subscription. user changes color → fire event → refresh.

### 4.6 Set settings_reader rejects None
hard error في startup. prevents silently lost reader.

### 4.7 `subscribe_cache_refresh` order requirement
> "Must be called AFTER event_bus.set_root() and BEFORE MainWindow creation so that colors refresh before UI subscribers react to the same event."

### 4.8 Cosmetic only — no business decisions
explicit trade-off: stale colors acceptable. لا threshold-style generation guard.

## 5. الحالات الخاصة والـ edge cases

### 5.1 First call ever
- `_cache is None` → check 1 fails.
- lock acquired → `_load_from_db()` called.
- result cached.
- return value.

### 5.2 Concurrent first calls
- thread A: check 1 fails.
- thread B: check 1 fails.
- thread A: acquires lock، loads.
- thread B: waits، acquires lock، check 2 succeeds (already loaded).
- both return same cached value.

### 5.3 settings_reader not set
- `_load_from_db()` returns DEFAULTS unchanged.
- application uses DEFAULTS forever (until set_settings_reader called).

### 5.4 _settings_reader returns None for some keys
- per-key fallback: `result[status] = value if value else _DEFAULTS[status]`.

### 5.5 SETTINGS_CHANGED with non-color key
- `refresh_cache()` فيُنفَّذ unconditionally. wasteful (4 reads even لو notify_expired changed).
- logic.py uses `_THRESHOLD_KEYS` filter. colors.py لا. acceptable cost لأن colors.refresh = 5 reads.

### 5.6 Client mode (RPC)
- `get_color` RPC call. لا extra cost beyond standard read.
- generation probe deliberately skipped — would be additional RPC على hot path.

### 5.7 Theme switch
- theme = QSS file (not in colors.py).
- colors.py = row tinting per status.
- separate concerns.

## 6. المشاكل أو التعقيدات

### 6.1 No filter على event subscription
كل SETTINGS_CHANGED → refresh. لو settings تَتَغَيَّر بكثرة (theme، threshold)، refresh wasted.

### 6.2 5 keys (status × color) hardcoded
new status type added → `_KEY_MAP` لا يَتعامل تلقائياً. requires code update + DB ColorKeys constant.

### 6.3 Generation guard skipped (deliberate)
documented trade-off. لكن لو future business decision derived from color (مثلاً، dashboard widget colored by row count + status color)، might need re-evaluation.

### 6.4 Defaults hardcoded في الكود
`_DEFAULTS` dict. لو designer wants palette change، code update.

## 7. الكسور الحدودية

- لا direct imports من modules/.
- `from utils.deadline_status import DeadlineStatus` — same layer.
- `from utils.setting_keys import ColorKeys` — Cross-cutting (constants).
- event_bus + settings_reader injected.

> exemplary clean Domain Logic adapter — module-level singleton + DI pattern.

## 8. الدليل المختصر

- الملف: `utils/colors.py` (194 سطر).
- Functions: `set_settings_reader`, `subscribe_cache_refresh`, `_on_settings_changed`, `_load_from_db`, `_ensure_initialized`, `get_row_color`, `refresh_cache`.
- State: `_cache`, `_lock`, `_settings_reader`, `_DEFAULTS`, `_KEY_MAP`.
- Markers: 2026-04-23 (deliberate exception from generation guard pattern).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمانات)
- **Never returns None** — fallback chain.
- **Default fallback على DB failure**.
- **Atomic in-place refresh**.
- **Auto-refresh على SETTINGS_CHANGED**.
- **Dependency injection** (لا modules/ imports).
- **Set reader rejects None** (hard fail-fast).
- **Subscribe order** — colors before UI subscribers.
- **Deliberate cosmetic exception** — generation guard skipped لـ hot path.

### 9.2 ما لا يَجب نسخه
- module-level singleton — قد يَكون scoped DI.
- 5 keys hardcoded — قد يَكون dynamic per-status.
- Double-Check Locking — قد يَكون lazy property.
- DEFAULTS hardcoded — قد يَكون design system tokens.

### 9.3 الـ open questions
- هل colors يَنتمي لـ UI (cosmetic) أم Business Logic (per-status concept)؟
- هل client-mode RPC overhead على per-call generation acceptable؟ (currently no)
- هل palette swappable runtime (light/dark independent من status colors)؟
