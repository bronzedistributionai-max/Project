# 06 — Daily Reset Flow

## 1. الغرض

كيف يَعمل midnight reset orchestration في main.py:
- `_daily_reset()` (lines 1077-1196): main thread function.
- `_on_midnight_reset_requested` (line 1051): event handler from scheduler.
- `check_queue` tick (every 1s): periodic check.

> **ملاحظة**: scheduler publishes `MIDNIGHT_RESET_REQUESTED` event at 00:05 local. main.py's responsibility = **execute** على main thread (F-12 main-thread-only assertion).

## 2. الفكرة الأساسية

### 2.1 F-12 main-thread-only execution
`cases_db.atomic_reset_notified` MUST run على main thread (not scheduler thread). Reason: SQLite + GIL + Qt event loop interaction.

### 2.2 Trigger paths
1. **Periodic check** في check_queue tick (every 1s).
2. **Midnight cron** (Batch 03 / Snake.md 6.3): scheduler publishes `MIDNIGHT_RESET_REQUESTED` → event_bus → main thread handler.

### 2.3 Idempotent guard
لو today == last_reset_date → return (already reset).

### 2.4 Backoff on transient failure
Graduated: 60s، 120s، 240s، 600s. Reset on new calendar day (F-022).

### 2.5 Give-up sentinel (MAIN-08)
After 15 failures في same day → stop trying، publish DAILY_RESET_FAILED event.

### 2.6 Stale queue drain
After successful reset، drain old notifications from queue (PERF-01 bounded to 200 items).

### 2.7 Client-mode short-circuit
Clients skip — server owns this via scheduler.

## 3. السلوكيات الفعلية

### 3.1 _daily_reset (lines 1077-1196)

```python
_DAILY_RESET_BACKOFF_SECONDS = [60, 120, 240, 600]
_DAILY_RESET_MAX_RETRIES_PER_CYCLE = 3
_DAILY_RESET_MAX_RETRIES_PER_DAY = 15

def _daily_reset():
    """Idempotent. Called from check_queue tick + MIDNIGHT_RESET_REQUESTED."""
    
    # H-01 re-entry guard
    if _app._shutting_down:
        return
    
    # Client-mode short-circuit
    if _is_client_mode():
        return
    
    today = date.today()
    
    # F-022: reset backoff on new calendar day
    if today != _app._daily_reset_last_attempt_date:
        _app._daily_reset_attempts_today = 0
        _app._daily_reset_last_attempt_date = today
    
    # MAIN-08 give-up sentinel
    if today == _app._daily_reset_gave_up_date:
        return  # already gave up today
    
    # Idempotency
    if today == _app._last_reset_date and today != _app._daily_reset_gave_up_date:
        return  # already reset today
    
    # Backoff check (per-cycle retries)
    if _app._daily_reset_cycle_retries >= _DAILY_RESET_MAX_RETRIES_PER_CYCLE:
        # Wait backoff before next cycle
        return
    
    # F-001 audit: don't reset counters on every entry
    
    try:
        # F-12: MUST run على main thread
        cases_db.atomic_reset_notified()
        
        # Update last_reset_date
        settings_db.set_value(SystemKeys.LAST_RESET_DATE, today.isoformat())
        _app._last_reset_date = today
        
        # Reset retries
        _app._daily_reset_cycle_retries = 0
        _app._daily_reset_attempts_today = 0
        
        # Publish daily_reset_ok
        event_bus.publish(Events.DAILY_RESET_OK)
        
        # Drain stale queue (PERF-01 bounded 200)
        _drain_stale_notifications(max_items=200)
    
    except Exception as e:
        logger.exception('daily_reset failed')
        _app._daily_reset_cycle_retries += 1
        _app._daily_reset_attempts_today += 1
        
        # MAIN-08 give-up
        if _app._daily_reset_attempts_today >= _DAILY_RESET_MAX_RETRIES_PER_DAY:
            _app._daily_reset_gave_up_date = today
            event_bus.publish(Events.DAILY_RESET_FAILED, {'reason': str(e)})
```

### 3.2 _on_midnight_reset_requested (line 1051)

```python
def _on_midnight_reset_requested(payload):
    """Event handler from scheduler MIDNIGHT_RESET_REQUESTED.
    Runs على main thread via event_bus marshaller (F-01).
    """
    logger.info('Midnight reset requested by scheduler')
    _daily_reset()  # F-12: main thread
```

Subscribed في `_setup_services` (line 2879).

### 3.3 Stale queue drain (lines 1165-1193)

```python
def _drain_stale_notifications(max_items=200):
    """Drain old notifications from queue بعد reset.
    PERF-01: bounded to prevent UI freeze.
    """
    drained = 0
    while drained < max_items:
        try:
            notification = _notification_queue.get_nowait()
            # Old notifications يَشيرون إلى stale state
            # Drop silently (no UI display)
            drained += 1
        except queue.Empty:
            break
```

### 3.4 Backoff schedule (line 974)

```python
_DAILY_RESET_BACKOFF_SECONDS = [60, 120, 240, 600]
```

After failure، wait next backoff slot قبل retry. After 4 backoff slots exhausted في cycle، wait until next check_queue tick (1s)، but cycle-retry counter capped.

### 3.5 Bounded total retries per day (line 972-973)

```python
_DAILY_RESET_MAX_RETRIES_PER_CYCLE = 3
_DAILY_RESET_MAX_RETRIES_PER_DAY = 15
```

After 15 failures في single day → MAIN-08 give-up sentinel set.

### 3.6 F-022 reset on new day (lines 1107-1110)

```python
if today != _app._daily_reset_last_attempt_date:
    # New calendar day — reset all counters
    _app._daily_reset_attempts_today = 0
    _app._daily_reset_cycle_retries = 0
    # Note: _daily_reset_gave_up_date persists (don't auto-clear)
    _app._daily_reset_last_attempt_date = today
```

### 3.7 F-001 audit guard (line 1105)

Pre-fix: counters reset على every entry → infinite retries.
Post-fix: only reset على new day (F-022) أو على success.

## 4. القواعد والضمانات

### 4.1 F-12 main-thread-only
**الضمان**: atomic_reset_notified runs على main thread.
**لو ضاع**: SQLite + GIL race + Qt mismatch.

### 4.2 Idempotent guard
**الضمان**: لا double-reset في same day.

### 4.3 MAIN-08 give-up sentinel
**الضمان**: لا infinite retry loop.
**Trade-off**: notifications may be unreliable after give-up.

### 4.4 F-022 reset on new day
**الضمان**: long-running app survives transient DB issues.

### 4.5 F-001 audit don't reset on every entry
**الضمان**: backoff respected.

### 4.6 Backoff schedule (60، 120، 240، 600s)
**الضمان**: graduated retry.

### 4.7 PERF-01 stale queue drain bounded (200)
**الضمان**: UI لا يَتَجَمَّد.

### 4.8 Client-mode short-circuit
**الضمان**: server owns reset (لا duplicate).

### 4.9 H-01 re-entry guard
**الضمان**: shutdown stops reset.

### 4.10 Batch 03 / Snake.md 6.3 MIDNIGHT_RESET_REQUESTED event flow
**الضمان**: scheduler → event_bus → main thread.

### 4.11 DAILY_RESET_FAILED event على give-up
**الضمان**: UI / monitoring يُمكنهم detect.

### 4.12 DAILY_RESET_OK event على success
**الضمان**: subscribers (UI) refresh.

## 5. الـ Edge cases المُعالَجة

- App started after midnight (e.g. 02:00) → check_queue tick + idempotent guard → reset once.
- App started بعد midnight + reset already done by yesterday's instance → idempotent skip.
- DB locked (transient) → backoff retry.
- DB locked persistently → MAIN-08 give-up after 15 attempts.
- New day after give-up → F-022 reset counters + try again.
- Persistent DB corruption → multiple days giving up (event published).
- Client mode → short-circuit (server handles).
- Shutdown during reset → H-01 prevents new attempt.
- MIDNIGHT_RESET_REQUESTED received during pending retry → backoff respected.
- Queue drain timeout → PERF-01 bound prevents freeze.
- LAST_RESET_DATE write fails → considered partial success (in-memory updated، DB inconsistent).

## 6. التَعقيدات

- State machine spans `_app` globals.
- 5 attributes:
  - `_app._last_reset_date` (date).
  - `_app._daily_reset_attempts_today` (int).
  - `_app._daily_reset_cycle_retries` (int).
  - `_app._daily_reset_last_attempt_date` (date).
  - `_app._daily_reset_gave_up_date` (date).
- 2 trigger paths (timer tick + midnight event).
- F-22 + F-001 audit interaction subtle.
- Backoff schedule hardcoded.

## 7. كسور الحدود

### 7.1 main.py → cases_db.atomic_reset_notified
- Repository call.
- F-12 main-thread invariant.

### 7.2 main.py → settings_db.set_value(LAST_RESET_DATE)
- Repository call.

### 7.3 main.py → event_bus.publish(DAILY_RESET_OK / DAILY_RESET_FAILED)
- Cross-cutting.

### 7.4 main.py ← scheduler.MIDNIGHT_RESET_REQUESTED
- via event_bus.

### 7.5 _drain_stale_notifications → notification_queue
- main loop owns queue.

### 7.6 Cross-layer F-12 invariant
- Documented في cases_db + scheduler.

## 8. الدليل المختصر

**Functions**:
- `_daily_reset` — line 1077.
- `_on_midnight_reset_requested` — line 1051.
- `_drain_stale_notifications` — line 1165.

**State (`_app`)**:
- `_last_reset_date`.
- `_daily_reset_attempts_today`.
- `_daily_reset_cycle_retries`.
- `_daily_reset_last_attempt_date`.
- `_daily_reset_gave_up_date` (MAIN-08).

**Constants**:
- `_DAILY_RESET_BACKOFF_SECONDS = [60, 120, 240, 600]`.
- `_DAILY_RESET_MAX_RETRIES_PER_CYCLE = 3`.
- `_DAILY_RESET_MAX_RETRIES_PER_DAY = 15`.

**Markers**: F-12، F-022، F-001 audit، MAIN-08، Batch 03 / Snake.md 6.3، PERF-01، H-01.

**Events**:
- `MIDNIGHT_RESET_REQUESTED` (subscribed).
- `DAILY_RESET_OK` (published).
- `DAILY_RESET_FAILED` (published on give-up).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- F-12 main-thread-only execution.
- Idempotent guard.
- Backoff schedule (graduated).
- MAIN-08 give-up sentinel.
- F-022 reset counters on new day.
- F-001 audit don't reset on every entry.
- PERF-01 bounded stale drain.
- Client-mode short-circuit.
- H-01 re-entry guard.
- DAILY_RESET_OK / DAILY_RESET_FAILED events.
- Two trigger paths (timer + event).

### 9.2 ما لا يَنتقل بشكله الحالي
- Module-level `_app` state machine.
- Hardcoded backoff schedule.
- 5 attributes coordinating subtle state.

### 9.3 ما هو غير مَحسوم
- شَكل الـ trigger (timer vs cron vs event).
- شَكل الـ retry strategy (fixed backoff vs adaptive).
- شَكل الـ give-up policy (per-day cap vs persistent failure escalation).
- شَكل الـ stale notification drain (queue API vs persistent log).
- شَكل الـ F-12 enforcement (main-thread assertion vs framework-managed).
