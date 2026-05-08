# 02 — Scheduler & Jobs (`scheduler.py`)

## 1. الغرض

`modules/scheduler.py` (1,405 سطر) = الـ "ساعة" التي تُحَرِّك جميع المُهَام الـ scheduled في النظام. يَحوي 9 jobs + circuit breaker + lifecycle management.

> **ملاحظة الملكية**: scheduler حُلِّل أيضاً في Communication/current من زاوية orchestration touched by communication (R5-4 heartbeat). هنا تَحليل **مَلكيته الأساسية = Services & Jobs**.

## 2. الفكرة الأساسية

### 2.1 "ساعة النظام"
- Docstring: `logic.py` يُقَرِّر "مَن"، `scheduler.py` يُقَرِّر "متى".
- لا يَلمس UI مباشرة (إلا عبر tray callbacks + event_bus).

### 2.2 BackgroundScheduler (daemon)
- Single instance.
- daemon=True → killed على process exit.
- 9 jobs registered.

### 2.3 CircuitBreaker integration
- 5 consecutive failures → OPEN (300s cooldown).
- Batch 10: AuthenticationError = permanent، لا تُحْسَب كـ failure.

### 2.4 Cross-mode behavior
- standalone: scheduler runs locally.
- server: scheduler runs على server.
- client: scheduler NOT running (server-side فقط).

## 3. السلوكيات الفعلية

### 3.1 الـ 9 Jobs بالتفصيل

#### Notification Tier (3)

**check_cycle** (interval CHECK_INTERVAL min، default ~5):
- entry: `run_protected_cycle` (line 174).
- breaker check + lock acquire + `logic.run_check_cycle(notification_queue)` + breaker update.
- F-31 lock snapshot pattern.
- Batch 10 AuthenticationError bypass.

**midnight_reset** (cron 00:05 local):
- entry: `_request_midnight_reset` (line 770).
- publishes `MIDNIGHT_RESET_REQUESTED` to event_bus.
- main thread (F-12) handles `cases_db.atomic_reset_notified`.
- CLI-15: explicit `localzone` passed إلى CronTrigger.

**NOTIFY_STARTUP** (one-shot DATE job، per-day dedup):
- entry: `_run_notify_startup_one_shot` (line 1325).
- per-calendar-day dedup via `NOTIFY_STARTUP_LAST_FIRED` setting.
- Latches date NOW قبل firing (Batch 07 / Snake.md 6.10).
- Restart-storm safe.

#### Background Maintenance Tier (4)

**auto_backup** (interval 6h):
- entry: `_backup_database` (line 280).
- WAL `Connection.backup()` (R3-5: لا write_lock).
- Pre-fix 5s timeout → 120s (F-015).
- F-003: explicit try/finally close.
- Issue 012: UTC stamp في filename.
- R4-14: secondary backup path.
- R7-2: backup_retention_count default 30.
- BackupRequiredError raised لو primary + secondary both fail.

**db_optimize** (interval 168h / 7 days):
- entry: `_run_db_optimize` (line 465).
- delegates to `database.optimize_database()` (PRAGMA optimize / VACUUM).

**history_cleanup** (interval 24h):
- entry: `_run_history_cleanup` (line 478).
- F-004: moved من main thread إلى background.
- delegates to `history_db.cleanup_old_records` تحت write_lock.
- publishes `HISTORY_CLEANED` (error.md #26).

**purge_deletions** (interval 24h):
- entry: `_run_purge_deletions` (line 601).
- Patch 1 #20 + Batch 07 / Snake.md 6.14:
  - hold write_lock for ENTIRE phase:
    - DB purge (`cases_db.purge_old_deletions(retention_days=30)`).
    - folder deletion loop (`file_manager.delete_case_folder`).
- F-014 reconciliation phase (post-lock):
  - `cases_db.get_all_ids_including_tombstoned`.
  - `file_manager.cleanup_orphaned_folders`.
  - audit `AUDIT_LOG_FAILURE` for stuck folders.
- publishes `DELETIONS_PURGED` مع `purged_ids`.
- KNOWN LIMITATION (lines 689-709): no dedup على AUDIT_LOG_FAILURE — re-emits daily.

#### Health/Observability Tier (2 + 1)

**health_check** (interval 60 min):
- entry: `_run_health_check` (line 847).
- suspend detection (Batch 07 / Snake.md 6.8): gap > 7260s in monotonic() → laptop wake / VM resume.
- CLI-05: catch-up via one-shot DATE job (NOT inline).
- threshold cache health edge-trigger (`_THRESHOLD_CACHE_WAS_STALE`).

**disk_usage_check** (interval 24h):
- entry: `_run_disk_usage_check` (line 525).
- error.md #28: thresholds 20% WARN / 5% CRITICAL.
- state machine `_last_disk_usage_level: 'ok' | 'warn' | 'critical'`.
- CRITICAL re-emits every tick (operator can't miss).
- publishes `DB_HEALTH_DEGRADED` with reason + free_bytes + total_bytes + free_fraction + path.

**change_log_heartbeat** (interval 5 min):
- entry: `_run_change_log_heartbeat` (line 431).
- R5-4: calls `rpc_app.record_change(kind='heartbeat')`.
- advances `_change_seq` للأمام.
- confirms writer alive للـ clients.
- silently no-op لو persistence off.

#### File Service Tier (1)

**staging_cleanup** (interval 24h):
- entry: `_run_staging_cleanup` (line 448).
- R4-7: delegates to `upload_staging.cleanup_orphans()`.
- mirrors startup sweep لـ long-uptime instances.

### 3.2 init() + start() + stop() lifecycle

```python
scheduler.init(notification_queue)  # after event_bus.set_root
scheduler.start()                    # start scheduling
scheduler.stop()                     # 10s timeout shutdown
```

#### init() — lines 1075-1154
- creates BackgroundScheduler.
- subscribes `SCHEDULER_INTERVAL_CHANGED` event.
- registers `_job_listener` for EVENT_JOB_ERROR + EVENT_JOB_MISSED.
- resets stale state: `breaker`، `_LAST_HEALTH_TICK`، `_listener_reschedule_count`، `_last_disk_usage_level`.
- **F-31 + CLI-18**: rebind `_run_cycle_lock` (replace module global on every init).
- **F-31b** (lines 1096-1112): refuse init() while previous scheduler still running.

#### start() — lines 1157-1359
- adds 9 jobs to scheduler.
- coalesce=True + max_instances=1 على jobs.
- starts BackgroundScheduler.
- queues NOTIFY_STARTUP one-shot.

#### stop() — lines 1373-1405
- background thread waits up to 10s for `_scheduler.shutdown(wait=True)`.
- daemon=True ensures process exit kills زومبي.
- LCH-02-style WARNING لو timeout exceeded (here implicit).
- unsubscribes event_bus.
- resets globals.

### 3.3 run_protected_cycle (lines 174-220)

```python
def run_protected_cycle():
    # F-31: snapshot lock locally
    lock = _run_cycle_lock
    
    # H-3: atomic snapshot_and_try_reset
    was_open, is_open_after = breaker.snapshot_and_try_reset()
    
    if is_open_after:
        return  # still open, skip
    
    if not lock.acquire(blocking=False):
        return  # already running, skip (Batch 07 / Snake.md 6.9)
    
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
        lock.release()  # F-31: acts on snapshotted lock
```

### 3.4 Circuit breaker callbacks
- `on_open` → `_on_breaker_open` (line 123):
  - publish `CIRCUIT_BREAKER_OPENED` event.
  - tray.show_balloon (deferred import).
  - tray-balloon failure logged، non-fatal.
- `on_half_open` → log info.
- Recovery (success بعد half-open) → `_restore_tray_icon` (line 165):
  - publish `CIRCUIT_BREAKER_CLOSED`.
  - was_open check: only fire once per recovery.

### 3.5 Disk usage state machine (lines 522-598)

```python
_last_disk_usage_level: 'ok' | 'warn' | 'critical'

# Transition events emitted on level change
# CRITICAL re-emits every tick (operator can't miss)
```

### 3.6 Suspend detection (Batch 07 / Snake.md 6.8)

```python
gap = time.monotonic() - _LAST_HEALTH_TICK
if gap > 7260:  # 2× 60min interval + 60s
    # laptop wake / VM resume detected
    scheduler.add_job(catch_up_cycle, 'date', ...)  # CLI-05: not inline
```

### 3.7 EVENT_JOB_MISSED listener + reschedule (Batch 07 / Snake.md 6.17)

```python
@scheduler.add_listener(EVENT_JOB_MISSED)
def on_missed(event):
    if event.job_id == 'check_cycle':
        if _listener_reschedule_count >= 5:  # F-002 cap
            return  # bail out
        _listener_reschedule_count += 1
        scheduler.reschedule_job(...)
```

- Decay (analysis/004): -1/hour. system مع 4 misses في 3 months لا يَفْقِد budget.
- Backward time-step: clamp idle to non-negative.

### 3.8 NOTIFY_STARTUP per-day dedup (Batch 07 / Snake.md 6.10)

```python
last_fired = settings_db.get_string(SystemKeys.NOTIFY_STARTUP_LAST_FIRED)
today = date.today().isoformat()
if last_fired == today:
    return  # already fired today
settings_db.set_value(SystemKeys.NOTIFY_STARTUP_LAST_FIRED, today)  # latch BEFORE firing
# fire one-shot job
```

Restart-storm لا يُنتج multiple NOTIFY_STARTUP في نفس اليوم.

### 3.9 Misfire grace alignment (F-002 + F-019)

- على `SCHEDULER_INTERVAL_CHANGED` event، misfire_grace_time مُحَدَّث.
- Minimum 300s (F-019) لـ منع spurious EVENT_JOB_MISSED على slow cycles.

### 3.10 Sentry forwarding (Batch 07 / Snake.md 6.7)

```python
def _capture_scheduler_exception(exc):
    sentry_setup.capture_exception(exc)
```

APScheduler's local except swallows traceback before Python's top-level excepthook → forward to Sentry explicitly.

### 3.11 Auto backup details (lines 280-429)

- `Connection.backup()` уses WAL (R3-5: لا write_lock contention).
- Pre-fix 5s timeout على backup connection → 120s (F-015).
- F-003: explicit try/finally close (with form لا يُغْلِق connection).
- Issue 012: UTC timestamp في filename (DST fall-back safe).
- R4-14: copy validated backup إلى `secondary_backup_path` (configurable).
- R7-2: retention via `backup_retention_count` (default 30).
- F-38 fix: two-layer fallback (primary + %TEMP%).
- BackupRequiredError → translate to ImportFailedError downstream.

## 4. القواعد والضمانات

### 4.1 daemon=True (auto-cleanup)
**الضمان**: scheduler thread يُقتَل عند process exit.

### 4.2 Non-blocking lock (Batch 07 / Snake.md 6.9)
**الضمان**: concurrent interval + startup-one-shot لا يُسَبِّبون double-cycle.

### 4.3 F-31 lock snapshot
**الضمان**: re-init أثناء active worker لا يُسَبِّب lock-instance mismatch.

### 4.4 H-3 atomic snapshot_and_try_reset
**الضمان**: TOCTOU window في was_open + try_reset مَحظور.

### 4.5 Auth error bypass (Batch 10)
**الضمان**: revoked token لا يَفتح circuit breaker.

### 4.6 Reschedule decay (Batch 07 / Snake.md 6.17)
**الضمان**: long-running systems لا يَنفَذ reschedule budget.

### 4.7 Per-day NOTIFY_STARTUP dedup
**الضمان**: restart-storm لا يُنتج multiple NOTIFY_STARTUP.

### 4.8 CLI-15 explicit local TZ
**الضمان**: midnight cron fires at local-wall-clock regardless of TZ change.

### 4.9 R5-4 change_log heartbeat
**الضمان**: clients يَعرفون writer alive، cursor advances.

### 4.10 R3-5 backup write_lock prohibition
**الضمان**: backup لا يُحَجِّز writers.
**Tripwire**: backup MUST NOT acquire write_lock.

### 4.11 F-015 backup timeout 120s
**الضمان**: slow share لا يُسَبِّب "database is locked".

### 4.12 F-003 backup connection close
**الضمان**: file handle مُحَرَّر على Windows.

### 4.13 Issue 012 UTC filename stamp
**الضمان**: DST fall-back لا يَخلق duplicate filenames.

### 4.14 R4-14 secondary backup
**الضمان**: disaster recovery (USB / office PC).

### 4.15 Patch 1 #20 + Batch 07 / Snake.md 6.14 — atomic purge
**الضمان**: concurrent undelete لا يُحْيي row بعد folder deletion.

### 4.16 F-014 reconciliation phase
**الضمان**: orphaned folders surfaced via AUDIT_LOG_FAILURE.

### 4.17 error.md #28 disk thresholds
**الضمان**: silent disk fill caught قبل ENOSPC corruption.

### 4.18 CLI-05 catch-up DATE job
**الضمان**: suspend-detect لا يَتسابق مع interval slot.

## 5. الـ Edge cases المُعالَجة

### 5.1 Laptop wake mid-cycle
- Health check detects monotonic gap > 7260s.
- One-shot DATE job for catch-up.

### 5.2 Wake across midnight
- Separate midnight cron handles date rollover.
- Health check catches post-wake notifications.

### 5.3 Scheduler restart during cycle
- F-31b: refuse re-init while previous worker active.
- F-31: snapshot lock locally.

### 5.4 EVENT_JOB_MISSED storm
- Bounded reschedules (5).
- Decay 1/hour.
- non-negative idle clamp.

### 5.5 Concurrent record_failure during snapshot_and_try_reset
- H-3: single lock acquisition.

### 5.6 NTP step backward
- max(0, ...) clamp.

### 5.7 Stop() while job running
- Daemon thread: 10s shutdown timeout.

### 5.8 Backup file locked by AV
- F-015 120s timeout.
- F-003 explicit close.

### 5.9 Disk fills mid-cycle
- error.md #28 disk_usage_check fires DB_HEALTH_DEGRADED.
- CRITICAL re-emits every tick.

### 5.10 Midnight reset on system clock change
- CLI-15 explicit localzone — TZ changes فقط بعد restart take effect.

### 5.11 Backup primary + secondary both fail
- F-38: BackupRequiredError raised.

### 5.12 Restart storm multiple NOTIFY_STARTUP
- Batch 07 / Snake.md 6.10: per-day latch.

## 6. التَعقيدات

### 6.1 الحجم 1,405 سطر
mixes:
- Cron registration (9 jobs).
- run_protected_cycle.
- Listener reschedule.
- Circuit breaker callbacks.
- Backup logic.
- Cleanup logic.
- Sentry forwarding.

### 6.2 Module-level globals (~20)
`_scheduler`، `breaker`، `_run_cycle_lock`، `_listener_reschedule_count`، `_LAST_HEALTH_TICK`، `_last_disk_usage_level`، `_THRESHOLD_CACHE_WAS_STALE`، إلخ.

### 6.3 Hidden contracts
- F-12 main-thread-only `atomic_reset_notified`.
- R3-5 backup MUST NOT acquire write_lock.
- F-31 lock snapshot pattern.

### 6.4 Marker density
~30 markers.

### 6.5 Coupling مع APScheduler
لو scheduler library يَتَغَيَّر → wholesale rewrite.

### 6.6 KNOWN LIMITATION: AUDIT_LOG_FAILURE no dedup
Stuck folders re-emit daily. tripwire: 7+ consecutive cycles → revisit.

## 7. كسور الحدود

### 7.1 scheduler → logic + cases_db + history_db + database
- Direct imports for orchestration. acceptable لأنها coordination layer.

### 7.2 scheduler → upload_staging + file_manager
- Cross-concern integration (cleanup orphans، delete folders).

### 7.3 scheduler → server.rpc_app (R5-4 heartbeat)
- imports `record_change` directly.
- **Cross-layer guarantee**: مَلكية مُشْتَرَكة مع Communication.

### 7.4 scheduler → tray (UI)
- imports `tray.show_balloon` for breaker open notification.
- **Cross-layer**: UI is consumer of scheduler events.

### 7.5 scheduler → sentry_setup
- imports `capture_exception`. acceptable cross-cutting.

### 7.6 scheduler → tzlocal
- `get_localzone` للـ midnight cron.

## 8. الدليل المختصر

**Files**: `modules/scheduler.py` (1,405 سطر).

**Public surface**:
- `init(notification_queue)` — line 1075.
- `start()` — line 1157.
- `stop()` — line 1373.
- `run_protected_cycle()` — line 174.

**Constants**:
- `_MAX_LISTENER_RESCHEDULES=5`.
- `_LISTENER_RESCHEDULE_DECAY_SECONDS=3600`.
- `_SHUTDOWN_TIMEOUT_SECONDS=10`.
- `_SUSPEND_DETECT_THRESHOLD_SECONDS=7260`.
- `_DISK_USAGE_WARN_FRACTION=0.20`.
- `_DISK_USAGE_CRITICAL_FRACTION=0.05`.
- `_SOFT_DELETE_RETENTION_DAYS=30`.

**Markers**: F-002، F-003، F-004، F-009، F-014، F-015، F-019، F-031، F-031b، CLI-05، CLI-15، CLI-18، Patch 1 #20، Batch 03 / Snake.md 6.3، Batch 07 / Snake.md 6.7-6.18، Batch 10، error.md #28، analysis/004، Issue 012، R3-5، R4-7، R4-14، R5-4، R7-2، H-3.

**Events published**:
- `CIRCUIT_BREAKER_OPENED` / `CIRCUIT_BREAKER_CLOSED`.
- `HISTORY_CLEANED` / `DELETIONS_PURGED`.
- `DB_HEALTH_DEGRADED` (disk + secondary backup failure).
- `AUDIT_LOG_FAILURE` (stuck folders).
- `MIDNIGHT_RESET_REQUESTED`.
- `BACKUP_FALLBACK_USED` (F-38 — via _run_purge_deletions error path).

**Events subscribed**:
- `SCHEDULER_INTERVAL_CHANGED`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- 9-job topology + circuit breaker integration.
- Job lifecycle pattern (init → start → stop).
- F-31 lock snapshot.
- AuthenticationError bypass.
- Reschedule budget + decay.
- Per-day dedup.
- Explicit localzone.
- Suspend detection.
- Catch-up DATE job.
- Sentry forwarding.
- Backup WAL contract (R3-5).
- Atomic purge + reconciliation.
- Disk threshold state machine.
- 120s backup timeout.
- UTC backup filenames.
- Secondary backup + retention.

### 9.2 ما لا يَنتقل بشكله الحالي
- 1,405-line monolith.
- Module-level globals.
- APScheduler coupling.
- Hardcoded 9-job list.
- Direct UI coupling (tray).
- Direct rpc_app coupling (R5-4 heartbeat).
- AUDIT_LOG_FAILURE no dedup (KNOWN LIMITATION).

### 9.3 ما هو غير مَحسوم في current
- شَكل الـ scheduler library.
- شَكل الـ job topology (single class vs registry vs declarative config).
- شَكل الـ circuit breaker integration.
- شَكل الـ R5-4 heartbeat ownership.
- هل suspend detection يَكون OS-event-based؟
- هل scheduler يُدار من server-side فقط في multi-server setup؟
