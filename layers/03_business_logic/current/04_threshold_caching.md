# 04 — Threshold Caching

## 1. الغرض

تَفصيل الـ threshold cache في `modules/logic.py`: M-01 + L-2 + L-4 + generation guard + self-healing.

## 2. الفكرة الأساسية

كل cycle يَحتاج 4 settings:
- `ALERT_THRESHOLD` (int).
- `DANGER_THRESHOLD` (int).
- `NOTIFY_EXPIRED` (bool).
- `REPEAT_NOTIFICATIONS` (bool).

بدون cache: 4 DB reads per cycle. مع 1000 cycles/day = 4000 reads زائدة.

**M-01**: single shared cache بين `logic.py` و `cases_db._build_enriched_cases` (الذي يَستخدم thresholds لـ classify على كل row).

## 3. السلوكيات الموجودة

### 3.1 Module-level state

```python
_cached_thresholds: dict | None = None
_cached_thresholds_generation: int | None = None
_thresholds_lock = threading.RLock()

_last_refresh_failed_at: float = 0.0
_REFRESH_RETRY_BACKOFF_SECONDS: float = 30.0
_THRESHOLD_SNAPSHOT_MAX_ATTEMPTS: int = 3
_last_stale_generation_warned: tuple[int | None, int] | None = None

_THRESHOLD_KEYS: frozenset[str] = frozenset({
    NotificationKeys.ALERT_THRESHOLD,
    NotificationKeys.DANGER_THRESHOLD,
    NotificationKeys.NOTIFY_EXPIRED,
    NotificationKeys.REPEAT_NOTIFICATIONS,
})
```

### 3.2 Wire-up: `subscribe_cache_refresh()`

```python
def subscribe_cache_refresh():
    settings_db.register_post_write_hook(_on_settings_written)  # HI-2 path
    event_bus.subscribe(SETTINGS_CHANGED, _on_settings_changed)  # secondary
    _dead_letter_hydrate_from_db()  # Batch 07 / Snake.md 6.6
```

نُودِيَ مرة واحدة في `main._setup_services` و `server.launcher`.

### 3.3 Two refresh channels

#### (أ) Post-write hook (HI-2 — primary، authoritative)
```python
def _on_settings_written(keys: set[str]):
    if keys & _THRESHOLD_KEYS:
        _refresh_thresholds_cache()
```
- synchronous.
- in-process.
- fires BEFORE `set_value` returns.
- any reader sees fresh values immediately.

#### (ب) SETTINGS_CHANGED event (secondary)
```python
def _on_settings_changed(_=None):
    _refresh_thresholds_cache()
```
- queued via `QTimer.singleShot`.
- defensive secondary refresh.
- لو caller writes settings via path bypassing settings_db (direct DB edit + manual publish).

### 3.4 `_read_thresholds_snapshot()` (atomic capture)

```python
for attempt in range(1, _THRESHOLD_SNAPSHOT_MAX_ATTEMPTS+1):  # 3 attempts
    gen_before = settings_db.get_generation()
    thresholds = {
        'alert': settings_db.get_int(ALERT_THRESHOLD),
        'danger': settings_db.get_int(DANGER_THRESHOLD),
        'notify_expired': settings_db.get_bool(NOTIFY_EXPIRED),
        'repeat_notifications': settings_db.get_bool(REPEAT_NOTIFICATIONS),
    }
    gen_after = settings_db.get_generation()
    if gen_before == gen_after:
        return (thresholds, gen_after)
    # generation changed mid-read — retry
raise RuntimeError('could not capture stable snapshot')
```

> **invariant**: لو generation تَغَيَّر بين 4 calls، الـ snapshot قد يَكون mixed-generation. retry حتى نَلتقط 4 reads تحت نفس generation.

### 3.5 `_refresh_thresholds_cache()`

```python
try:
    thresholds, generation = _read_thresholds_snapshot()
    
    # L-2: validate ONCE per refresh
    if danger < 0 or alert < 0 or danger >= alert:
        logger.warning('invalid threshold config (danger=, alert=) — classify will clamp')
    
    with _thresholds_lock:
        _cached_thresholds = thresholds
        _cached_thresholds_generation = generation
        _last_refresh_failed_at = 0.0
        _last_stale_generation_warned = None
    
except Exception:
    with _thresholds_lock:
        _last_refresh_failed_at = time.monotonic()
    logger.warning('failed to refresh — keeping old values', exc_info=True)
```

### 3.6 `_get_thresholds()` — public reader

```python
with _thresholds_lock:
    cached = dict(_cached_thresholds) if _cached_thresholds else None
    cached_gen = _cached_thresholds_generation
    
    if cached:
        current_gen = settings_db.get_generation()
        if cached_gen == current_gen:
            return cached  # fast path
        # else: generation drift detected — log + force refresh
    
    backed_off = (
        _last_refresh_failed_at > 0
        and (time.monotonic() - _last_refresh_failed_at) < _REFRESH_RETRY_BACKOFF_SECONDS
    )

if cached or not backed_off:
    _refresh_thresholds_cache()
    if _cached_thresholds:
        return dict(_cached_thresholds)

# Extreme fallback
return {
    'alert': DEFAULT_ALERT_THRESHOLD_DAYS,
    'danger': DEFAULT_DANGER_THRESHOLD_DAYS,
    'notify_expired': True,
    'repeat_notifications': False,
}
```

### 3.7 `threshold_cache_health()` — observability

```python
return {
    'has_cache': bool,
    'cached_gen': int | None,
    'current_gen': int,
    'is_stale': bool,
    'age': int | None,
}
```

intentional: **does NOT refresh**. للـ scheduler/health-check observability.

## 4. القواعد والضمانات

### 4.1 Generation guard = correctness boundary
الـ post-write hook + event_bus = **latency helpers** فقط. الـ `_get_thresholds` يَفحص `settings_db.get_generation()` على كل reader call.

> **2026-04-23 contract**: any future long-lived settings-derived cache في هذا process MUST follow the same pattern: generation check for correctness، hook/event for latency.

### 4.2 Atomic snapshot (3-retry)
`_read_thresholds_snapshot` يَلتقط (generation_before، 4 values، generation_after) atomically. لو generation drift → retry. 3 attempts max.

### 4.3 self-heal على generation mismatch
لو cached_gen != current_gen، `_get_thresholds` يَ trigger `_refresh_thresholds_cache` فوراً. لا يَنتظر hook أو event.

### 4.4 stale generation warning dedup
`_last_stale_generation_warned: tuple[old, new]`. لو same pair detected ثانية، لا re-log (spam prevention).

### 4.5 L-4 back-off على refresh failures
1 failed refresh → 30 second back-off قبل retry. يَمنع reader من hammering DB في كل call بعد transient failure.

### 4.6 Extreme fallback = hardcoded defaults
DEFAULT_ALERT_THRESHOLD_DAYS، DEFAULT_DANGER_THRESHOLD_DAYS من `setting_keys`. مَركَّزة (ME-3).

### 4.7 RLock = re-entrant
`_thresholds_lock = RLock()`. caller يُمكنه acquire ضمن thread نفسه recursively.

### 4.8 L-2 validation فقط مرة per change
warning يُولَد في `_refresh_thresholds_cache` (per settings change)، ليس في `classify` (per call).

### 4.9 Threshold keys filter
`_THRESHOLD_KEYS` frozenset. لو write على settings غير threshold-related، الـ hook لا يَ trigger refresh (avoid wasted reads).

## 5. الحالات الخاصة والـ edge cases

### 5.1 First call ever
`_cached_thresholds is None` → refresh → return populated cache.

### 5.2 Refresh fails on first call
- exception caught.
- `_last_refresh_failed_at = now`.
- back-off active.
- `_get_thresholds` returns extreme fallback (defaults).

### 5.3 Generation drift detected mid-cycle
- log warning (deduped).
- force refresh.
- return fresh values.
- next call: cached matches → fast path.

### 5.4 4 settings reads cross generation boundary
3 attempts to get atomic snapshot. لو fail → RuntimeError (caller `_refresh_thresholds_cache` catches → logs warning، keeps old cache).

### 5.5 settings_db.get_generation() always increases
monotonic counter. cached_gen < current_gen = stale.

### 5.6 hook fires لكن invalidate_cache فشل
hook is synchronous. لو `_invalidate_cache` raises، settings_db's `set_value` propagates exception. caller (UI) sees error.

### 5.7 Multiple threads call _get_thresholds simultaneously
- all read cache under lock.
- لو cache populated و generation matches → return.
- لو drift detected → all trigger _refresh? no — first one in lock will refresh، subsequent will see fresh cache.

### 5.8 settings_db.get_int returns None
- defaults to 0 (or whatever default `get_int` returns).
- L-2 validation flags as invalid.

## 6. المشاكل أو التعقيدات

### 6.1 4-call snapshot has retry overhead
worst case: 3 × 4 = 12 settings reads قبل extreme fallback. typically < 1.

### 6.2 logic ← settings_db circular guard
`logic._refresh_thresholds_cache` → `settings_db.get_int` → potentially `database.get_connection` (which calls `_resolve_connection_timeout` → `settings_db.get_int`). circular guard في database.py (`_local.resolving_timeout`).

### 6.3 stale_generation_warned dedup ad-hoc
single `tuple` للـ "last seen". لو 3 distinct drifts، الـ third re-logs the second.

### 6.4 RLock re-entrancy = invisible
re-entrant acquire لا يُفَعِّل deadlock detection. لو developer يَكتب `acquire → DB call → acquire` في نفس thread، invisible bug.

### 6.5 No cache statistics
hit/miss rates غير مُتاحة. لا metrics للـ observability beyond `threshold_cache_health`.

### 6.6 hook fires for unrelated settings keys
filter `keys & _THRESHOLD_KEYS` يَتم بعد call. لو settings_db يُكَرِّر hook لـ N keys، hook fires N times حتى لو لا يوجد threshold key. acceptable لأن early-exit سريع.

## 7. الكسور الحدودية

- يَستورد `from modules import cases_db, settings_db` — Domain ← Repository.
- يَستورد `from modules import database` (للـ dead-letter persistence).
- `register_post_write_hook` على settings_db = tight coupling.
- `event_bus.subscribe(SETTINGS_CHANGED)` = acceptable cross-cutting.

## 8. الدليل المختصر

- الملف: `modules/logic.py` lines 55-531.
- Functions: `subscribe_cache_refresh`، `_on_settings_written`، `_on_settings_changed`، `_read_thresholds_snapshot`، `_refresh_thresholds_cache`، `_get_thresholds`، `threshold_cache_health`.
- Module state: `_cached_thresholds`، `_cached_thresholds_generation`، `_thresholds_lock`، `_last_refresh_failed_at`، `_THRESHOLD_KEYS`.
- Markers: M-01، L-2، L-4، HI-1، HI-2، ME-3، 2026-04-23 contract.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Generation-guarded cache** = correctness boundary، لا hook-only.
- **Atomic snapshot** للـ multi-key reads.
- **Self-heal** على drift detection.
- **Back-off** على transient failures.
- **Extreme fallback** يَضمن caller لا يَعلق بدون thresholds.
- **Hook (sync) + event (async)** = double channel.
- **Validation once per change** (L-2)، not per read.
- **Dedup on warnings** ضد spam.
- **Observability helper** (cache_health) بدون side effects.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- module-level globals — قد يَكون structured cache service.
- 4-key settings hardcoded — قد يَكون declarative threshold schema.
- 3-attempt retry hardcoded — قد يَكون configurable.
- Domain ← Repository imports — يَستحق DI.

### 9.3 الـ open questions
- thresholds per-scope (workspace-aware)?
- distributed cache (multi-server consistency)?
- typed thresholds schema (instead of string keys + int parsing)?
- cache invalidation tracing (audit trail لكل refresh)?
- thresholds preview (user-time-shifted "what would happen if I change danger to X")?
