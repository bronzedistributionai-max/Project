# 05 — Scheduler + Circuit Breaker

## 1. الغرض

`modules/scheduler.py` (1,405 سطر) + `utils/circuit_breaker.py` (257 سطر) = الـ orchestration layer:
- **scheduler**: APScheduler-driven cron jobs (check cycle + 8 housekeeping jobs).
- **circuit_breaker**: state machine يَحمي check cycle من thundering-herd retries على repeated failures.

## 2. الفكرة الأساسية

### 2.1 Scheduler = "ساعة النظام"
Docstring: `logic.py` يُقَرِّر "مَن"، `scheduler.py` يُقَرِّر "متى". لا يَلمس UI مباشرة (فقط عبر tray callbacks + event_bus).

### 2.2 BackgroundScheduler (daemon)
- يُقتَل تلقائياً عند انتهاء main thread.
- single instance، 9 jobs registered.

### 2.3 Circuit Breaker
- 5 consecutive failures → OPEN (300s cooldown).
- HALF_OPEN على expiry → next attempt يُحَدِّد closed/open.
- Dual-clock resilience (Batch 07 / Snake.md 6.18) — wall + monotonic.

### 2.4 Circuit Breaker لا يَرى AuthenticationError
- Batch 10: AuthenticationError = permanent config error (token revoked/expired).
- لا تُحْسَب كـ failure → next cycle retries فوراً (no cooldown).

## 3. السلوكيات الموجودة — Scheduler

### 3.1 الـ 9 Jobs المُسَجَّلة

| Job ID | Trigger | Function | الغرض |
|--------|---------|----------|-------|
| `check_cycle` | interval (CHECK_INTERVAL min، default ~5) | `run_protected_cycle` → `logic.run_check_cycle` | core monitoring |
| `health_check` | interval 60 min | suspend detection + threshold cache log | self-watch |
| `auto_backup` | interval 6 h | `_backup_database()` | WAL backup, F-015 timeout 120s |
| `staging_cleanup` | interval 24 h | `upload_staging.cleanup_orphans` | R4-7 |
| `change_log_heartbeat` | interval 5 min | `rpc_app.record_change('heartbeat')` | R5-4 |
| `db_optimize` | interval 168 h (7 days) | `database.optimize_database` (VACUUM) | maintenance |
| `history_cleanup` | interval 24 h | `history_db.cleanup_old_records` | F-004 |
| `purge_deletions` | interval 24 h | hard-delete soft-deletes past 30d + folder removal | Patch 1 #20 |
| `disk_usage_check` | interval 24 h | warn/critical thresholds | error.md #28 |
| `midnight_reset` | cron 00:05 local | publish `MIDNIGHT_RESET_REQUESTED` | Batch 03 / Snake.md 6.3 |

### 3.2 init() + start() lifecycle
```python
scheduler.init(notification_queue)  # after event_bus.set_root
scheduler.start()                    # start scheduling
scheduler.stop()                     # 10s timeout shutdown
```

- F-31: init() rebinds `_run_cycle_lock` → snapshot locally per cycle (line 211).
- F-31b: refuse init() while previous scheduler running (lines 1096-1112).
- CLI-18: replace module-level lock على every init() so lingering hold لا يَستارفي first tick.

### 3.3 run_protected_cycle (الـ heart)
```python
def run_protected_cycle():
    # F-31 fix: snapshot lock locally
    lock = _run_cycle_lock
    
    # H-3: atomic snapshot_and_try_reset
    was_open, is_open_after = breaker.snapshot_and_try_reset()
    
    if is_open_after:
        return  # still open، skip
    
    if not lock.acquire(blocking=False):
        return  # already running، skip
    
    try:
        candidates = logic.run_check_cycle(_notification_queue)
        breaker.record_success()
    except AuthenticationError:
        # Batch 10: do NOT count as breaker failure
        logger.warning('cycle: auth error - check token')
    except Exception:
        breaker.record_failure()
        raise
    finally:
        lock.release()
```

### 3.4 Circuit breaker callbacks
- `on_open` → publish `CIRCUIT_BREAKER_OPENED` event + show tray balloon.
- `on_half_open` → log info.
- `on_close` (implicit on success) → publish `CIRCUIT_BREAKER_CLOSED` event + restore tray icon.

### 3.5 Disk usage check (error.md #28)
**Thresholds** (configurable):
- WARN: < 20% free.
- CRITICAL: < 5% free.

**State machine** (line 522): `_last_disk_usage_level: 'ok' | 'warn' | 'critical'`.
- Transition events emitted via DB_HEALTH_DEGRADED.
- CRITICAL re-emits every tick (operator can't miss).

### 3.6 Health check + suspend detection (Batch 07 / Snake.md 6.8)

```python
gap = time.monotonic() - _LAST_HEALTH_TICK
if gap > 7260:  # 2× 60min interval + 60s
    # laptop wake / VM resume detected
    # fire one-shot DATE job for catch-up cycle (CLI-05: not inline)
    scheduler.add_job(catch_up_cycle, 'date', ...)
```

**Why one-shot DATE job**: inline catch-up runs على health-check thread، competing مع interval job for executor slot.

### 3.7 R5-4 change_log heartbeat
كل 5 دقائق، scheduler يُنادي `rpc_app.record_change('heartbeat')`:
- يُحَرِّك `_change_seq` للأمام.
- يَكتب persistent SQLite row.
- يُؤَكِّد writer alive للـ clients (long-poll receivers).

### 3.8 Auto backup (F-015)
- `conn.backup()` يَستخدم WAL — لا يُحَجِّز writers.
- Pre-fix: 5s timeout على backup connection. fail على slow share.
- Post-fix: 120s timeout (F-015).
- F-003: explicit try/finally close (connection backup `with` form لا يُغْلِق).
- Issue 012: UTC timestamp في filename (DST-safe).

### 3.9 R4-14 secondary backup
- Configurable `secondary_backup_path` في app_config.
- copy validated backup إلى USB drive / office PC share.
- retains per `backup_retention_count` (R7-2: default 30).

### 3.10 Purge deletions (Patch 1 #20 + Batch 07 / Snake.md 6.14)
```
hold write_lock for ENTIRE phase:
  ├── DB purge (DELETE FROM cases WHERE deleted_at < cutoff)
  └── folder deletion loop (file_manager.delete_case_folder)

reconciliation (F-014, post-lock):
  └── audit AUDIT_LOG_FAILURE for stuck folders
```

**KNOWN LIMITATION** (line 689-709):
لا dedup على AUDIT_LOG_FAILURE for stuck orphan folders. re-emits daily.
**TRIPWIRE**: لو 7+ consecutive cycles same folder → add persistent attempt counter or surface في settings UI.

### 3.11 Midnight reset (Batch 03 / Snake.md 6.3)
- Cron: 00:05 local (5-min grace).
- publishes `MIDNIGHT_RESET_REQUESTED` to event_bus.
- main thread (F-12 main-thread-only assertion) يُنادي `cases_db.atomic_reset_notified`.
- CLI-15: explicit `localzone` passed إلى CronTrigger — fires at local-wall-clock regardless of TZ changes.

### 3.12 EVENT_JOB_MISSED listener + reschedule loop (Batch 07 / Snake.md 6.17)

```python
@scheduler.add_listener(EVENT_JOB_MISSED)
def on_missed(event):
    if event.job_id == 'check_cycle':
        if _listener_reschedule_count >= _MAX_LISTENER_RESCHEDULES:  # 5
            return  # bail out
        _listener_reschedule_count += 1
        scheduler.reschedule_job(...)
```

**Decay** (analysis/004): -1/hour. system مع 4 misses في 3 months لا يَفْقِد budget.
**Backward time-step**: clamp idle to non-negative (paused VM، non-invariant TSC).

### 3.13 NOTIFY_STARTUP one-shot per day (Batch 07 / Snake.md 6.10)
- cron one-shot DATE job.
- per-day dedup via `NOTIFY_STARTUP_LAST_FIRED` setting.
- latches date NOW قبل firing — لا restart-storm.

### 3.14 Misfire grace alignment (F-002 + F-019)
- على `SCHEDULER_INTERVAL_CHANGED` event، misfire_grace_time مُحَدَّث.
- Minimum 300s (F-019) لـ منع spurious EVENT_JOB_MISSED على slow cycles.

### 3.15 Sentry forwarding (Batch 07 / Snake.md 6.7)
```python
def _capture_scheduler_exception(exc):
    sentry_setup.capture_exception(exc)
```
APScheduler's local except swallows traceback before Python's top-level excepthook → forward to Sentry explicitly.

## 4. السلوكيات الموجودة — Circuit Breaker

### 4.1 State machine
```
       record_success
   ┌──────────────────┐
   ▼                  │
CLOSED ── failures>=5 ──► OPEN ── time elapsed ──► HALF_OPEN
   ▲                                                  │
   └──────── record_success ──────────────────────────┘
                                                      │
                                                      ▼
                                                 record_failure → OPEN again
```

### 4.2 Constructor
```python
breaker = CircuitBreaker(
    max_failures=5,
    reset_after_seconds=300,
    on_open=callback,
    on_half_open=callback,
)
```

### 4.3 Methods
- `record_failure()` — increment count, set `opened_at` لو threshold reached.
- `record_success()` — clear count + opened_at.
- `reset()` — hard clear (F-31b: distinct from record_success).
- `try_reset()` → bool — if expired → transition to half-open.
- `snapshot_and_try_reset()` → tuple[bool, bool] — atomic (was_open, is_open_after) (H-3).
- `is_open` — property.

### 4.4 CB-01 invariant
**Required**: `count >= max ⇔ opened_at is not None`.
- Re-asserted على every state mutation.
- Inside `_assert_invariant_locked` — DO NOT remove or move outside lock.

### 4.5 Dual-clock (Batch 07 / Snake.md 6.18)
```python
self._opened_at_monotonic = time.monotonic()
self._opened_at_wall = time.time()
```

VM suspend → `time.monotonic()` may freeze. wall-clock advances. checked together لـ resilience.

### 4.6 NTP backward step (analysis/004)
```python
elapsed = max(0.0, time.time() - opened_at_wall)
```
clamps to zero. backward step treated as "no decay".

### 4.7 Atomic snapshot_and_try_reset (H-3)
```python
def snapshot_and_try_reset():
    with self._lock:
        was_open = self._is_open_unlocked()
        if was_open and self._has_elapsed_unlocked():
            self._transition_to_half_open_unlocked()
        is_open_after = self._is_open_unlocked()
    return (was_open, is_open_after)
```

Pre-fix: separate `was_open` check + `try_reset` calls had TOCTOU window. concurrent record_failure could desync.

### 4.8 Callbacks fired outside lock
لـ منع deadlock لو callback يَستهلك locks أخرى (e.g., publish event).

## 5. القواعد والضمانات

### 5.1 Scheduler

#### 5.1.1 daemon=True (auto-cleanup)
**الضمان**: scheduler thread يُقتَل عند process exit.
**لو ضاع**: orphaned scheduler عند crash.

#### 5.1.2 Non-blocking lock (Batch 07 / Snake.md 6.9)
**الضمان**: concurrent interval + startup-one-shot لا يُسَبِّبون double-cycle.
**لو ضاع**: duplicate notifications.

#### 5.1.3 F-31 lock snapshot
**الضمان**: re-init أثناء active worker لا يُسَبِّب lock-instance mismatch.
**لو ضاع**: random concurrency races على lifecycle transitions.

#### 5.1.4 H-3 atomic snapshot_and_try_reset
**الضمان**: TOCTOU window في was_open + try_reset مَحظور.
**لو ضاع**: stuck OPEN state forever.

#### 5.1.5 Auth error bypass (Batch 10)
**الضمان**: revoked token لا يَفتح circuit breaker.
**لو ضاع**: manual recovery required بعد token rotation.

#### 5.1.6 Reschedule decay (Batch 07 / Snake.md 6.17)
**الضمان**: long-running systems لا يَنفَذ reschedule budget.
**لو ضاع**: 5 misses في year → kill switch.

#### 5.1.7 Per-day NOTIFY_STARTUP dedup (Batch 07 / Snake.md 6.10)
**الضمان**: restart-storm لا يُنتج multiple NOTIFY_STARTUP.
**لو ضاع**: notification spam.

#### 5.1.8 CLI-15 explicit local TZ
**الضمان**: midnight cron fires at local-wall-clock regardless of future TZ changes.
**لو ضاع**: notification timing drifts بعد TZ change.

#### 5.1.9 R5-4 change_log heartbeat
**الضمان**: clients يَعرفون writer alive، cursor advances.
**لو ضاع**: long-poll clients يَفقدون contact مع server.

#### 5.1.10 Backup WAL contract (R3-5)
**الضمان**: backup لا يُحَجِّز writers.
**Tripwire** (lines 290-297): backup MUST NOT acquire write_lock، forbidden code change.

#### 5.1.11 F-015 backup timeout 120s
**الضمان**: slow share لا يُسَبِّب "database is locked" error.
**لو ضاع**: backups fail على slow networks.

#### 5.1.12 F-003 backup connection close
**الضمان**: file handle مُحَرَّر على Windows.
**لو ضاع**: file lock للـ backup file بعد completion.

#### 5.1.13 Issue 012 UTC filename stamp
**الضمان**: DST fall-back لا يَخلق duplicate filenames.
**لو ضاع**: backup overwrite في DST transition.

#### 5.1.14 R4-14 secondary backup
**الضمان**: disaster recovery (USB / office PC) محفوظ.
**لو ضاع**: single point of failure.

#### 5.1.15 Patch 1 #20 + Batch 07 / Snake.md 6.14 — atomic purge
**الضمان**: concurrent undelete لا يُحْيي row بعد folder deletion.
**لو ضاع**: row references missing folder.

### 5.2 Circuit Breaker

#### 5.2.1 CB-01 invariant
**الضمان**: state always consistent.
**لو ضاع**: stuck OPEN forever.

#### 5.2.2 Dual-clock resilience (Batch 07 / Snake.md 6.18)
**الضمان**: VM suspend لا يُجَمِّد breaker.
**لو ضاع**: 5-min cooldown becomes infinite.

#### 5.2.3 NTP backward step clamp
**الضمان**: clock skew لا يُسَبِّب negative elapsed.
**لو ضاع**: arithmetic error / wrong state.

#### 5.2.4 Callbacks outside lock
**الضمان**: لا deadlock مع callback subsystems.
**لو ضاع**: deadlock على `on_open` publishing event.

## 6. الـ Edge cases المُعالَجة

### 6.1 Laptop wake mid-cycle
- Health check detects monotonic gap > 7260s.
- One-shot DATE job for catch-up.
- not inline (CLI-05) — لا compete مع interval slot.

### 6.2 Wake across midnight
- Separate midnight cron (00:05) handles date rollover.
- Health check catches post-wake notifications.

### 6.3 Scheduler restart during cycle
- F-31b: refuse re-init while previous worker active.
- F-31: snapshot lock locally — release acts على correct instance.

### 6.4 EVENT_JOB_MISSED storm
- Bounded reschedules (5).
- Decay 1/hour.
- non-negative idle clamp.

### 6.5 Concurrent record_failure during snapshot_and_try_reset
- H-3: single lock acquisition. atomic.

### 6.6 NTP step backward
- max(0, ...) clamp.
- breaker remains in current state until clock catches up.

### 6.7 Stop() while job running
- Daemon thread: 10s shutdown timeout.
- لو timeout exceeded → log warning + proceed (process exit kills daemon).

### 6.8 Backup file locked by AV
- F-015 120s timeout.
- F-003 explicit close.

### 6.9 Disk fills mid-cycle
- error.md #28 disk_usage_check fires DB_HEALTH_DEGRADED.
- CRITICAL re-emits every tick.

### 6.10 Midnight reset on system clock change
- CLI-15 explicit localzone — TZ changes فقط بعد restart take effect.
- LAST_RESET_DATE inside BEGIN IMMEDIATE (SCH-01) — idempotent guard.

## 7. المشاكل أو التعقيدات

### 7.1 scheduler.py الحجم
1,405 سطر — يَخلط:
- Cron registration (9 jobs).
- run_protected_cycle.
- Listener reschedule.
- Circuit breaker callbacks.
- Backup logic.
- Cleanup logic.
- Sentry forwarding.

### 7.2 Module-level globals
~20 globals (_scheduler، breaker، _run_cycle_lock، _listener_reschedule_count، _LAST_HEALTH_TICK، إلخ).

### 7.3 Hidden contracts
- F-12 main-thread-only `atomic_reset_notified`.
- R3-5 backup MUST NOT acquire write_lock.
- F-31 lock snapshot pattern.

### 7.4 Marker density
~30 markers including F-NN، Patch 1 #N، Batch 03/07 / Snake.md X.Y، error.md #28، analysis/004، CLI-NN، CB-01.

### 7.5 Coupling مع APScheduler
لو scheduler library يَتَغَيَّر → wholesale rewrite.

## 8. الكسور الحدودية

### 8.1 scheduler → logic + cases_db + history_db + database
- Direct imports for orchestration. acceptable لأنها coordination layer.

### 8.2 scheduler → upload_staging + file_manager
- Cross-concern integration (cleanup orphans، delete folders).

### 8.3 scheduler → server.rpc_app (R5-4 heartbeat)
- imports `record_change` directly.
- KNOWN coupling — heartbeat must touch change_log.

### 8.4 scheduler → tray (UI)
- imports `tray.show_balloon` for breaker open notification.
- acceptable cross-cutting (UI is consumer of breaker events).

### 8.5 scheduler → sentry_setup
- imports `capture_exception` for error forwarding.
- acceptable cross-cutting.

### 8.6 circuit_breaker = clean
- Pure state machine. only `threading.Lock` + `time` + logging.
- Role model.

## 9. الدليل المختصر

**Files**:
- `modules/scheduler.py` (1,405 سطر).
- `utils/circuit_breaker.py` (257 سطر).

**scheduler public surface**:
- `init(notification_queue)` — line 1075.
- `start()` — line 1157.
- `stop()` — line 1373.
- `run_protected_cycle()` — line 174.

**circuit_breaker public surface**:
- `CircuitBreaker(max_failures, reset_after_seconds, on_open, on_half_open)`.
- `.record_failure()`، `.record_success()`، `.reset()`.
- `.try_reset()`، `.snapshot_and_try_reset()`.
- `.is_open`.

**Constants**:
- scheduler: `_MAX_LISTENER_RESCHEDULES=5`، `_LISTENER_RESCHEDULE_DECAY_SECONDS=3600`، `_SHUTDOWN_TIMEOUT_SECONDS=10`، `_SUSPEND_DETECT_THRESHOLD_SECONDS=7260`، `_DISK_USAGE_WARN_FRACTION=0.20`، `_DISK_USAGE_CRITICAL_FRACTION=0.05`، `_SOFT_DELETE_RETENTION_DAYS=30`.
- circuit_breaker: defaults max_failures=5، reset_after_seconds=300.

**Markers**:
- scheduler: F-002، F-003، F-004، F-009، F-014، F-015، F-019، F-031، F-031b، CLI-05، CLI-15، CLI-18، Patch 1 #20، Batch 03 / Snake.md 6.3، Batch 07 / Snake.md 6.7-6.18، Batch 10، error.md #28، analysis/004، Issue 012، R3-5، R4-7، R4-14، R5-4، R7-2، H-3.
- circuit_breaker: CB-01، Batch 07 / Snake.md 6.18، analysis/004، F-31b، H-3.

## 10. ملاحظات للمستقبل

### 10.1 ما يَنتقل سلوكياً

**scheduler**:
- 9-job topology (check + 8 housekeeping).
- run_protected_cycle pattern.
- F-31 lock snapshot.
- AuthenticationError bypass (Batch 10).
- Reschedule budget + decay.
- Per-day dedup for one-shots.
- Explicit localzone for cron.
- R5-4 change_log heartbeat.
- F-015 120s backup timeout.
- F-003 explicit connection close.
- Issue 012 UTC filename stamp.
- R4-14 secondary backup.
- Patch 1 #20 + Batch 07 / Snake.md 6.14 atomic purge.
- error.md #28 disk thresholds.
- Suspend detection (gap > 2× interval + 60s).
- Catch-up via DATE job (not inline).
- Sentry forwarding for swallowed exceptions.

**circuit_breaker**:
- 3-state machine (CLOSED، OPEN، HALF_OPEN).
- 5-failure threshold + 300s cooldown.
- CB-01 invariant.
- Dual-clock resilience.
- NTP backward step clamp.
- H-3 atomic snapshot.
- Callbacks outside lock.

### 10.2 ما لا يَنتقل بشكله الحالي

**scheduler**:
- 1,405-line monolith.
- Module-level globals.
- APScheduler coupling.
- Hardcoded 9-job list.
- Mixed concerns (orchestration + backup + cleanup + audit + Sentry).
- Direct UI coupling (tray).
- Direct rpc_app coupling (R5-4 heartbeat).

**circuit_breaker**:
- Standalone (clean) — role model.
- شَكل الـ callbacks may evolve.

### 10.3 ما هو غير مَحسوم في current

- شَكل الـ scheduler library (APScheduler vs other vs custom).
- شَكل الـ job topology (single class vs registry vs declarative config).
- شَكل الـ circuit breaker integration (per-cycle vs per-resource vs per-tenant).
- هل suspend detection يَكون OS-event-based vs polling?
- هل R5-4 heartbeat يَكون scheduler concern vs server-only?
- هل midnight reset يَكون cron vs event-driven vs RTOS-style?
- هل scheduler يُدار من server-side فقط في multi-server setup?
