"""
modules/scheduler.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Schedule the check cycle (logic.run_check_cycle) at regular intervals.
    Protect the system from repeated errors via CircuitBreaker.
    Automatically reschedule when CHECK_INTERVAL changes via event_bus.

The "clock" of the monitoring system:
    logic.py     decides "who deserves notification"
    scheduler.py decides "when the check happens"

Does not touch UI — the only effect is via tray callbacks.

Flow:
    APScheduler thread → run_protected_cycle()
                       → CircuitBreaker
                       → logic.run_check_cycle(notification_queue)
                       → notification_queue
                       → main.py (main thread)
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED
from apscheduler.triggers.cron import CronTrigger

from modules import logic, settings_db
from utils import event_bus
from utils.circuit_breaker import CircuitBreaker
from utils.exceptions import AuthenticationError
from utils.setting_keys import Events, NotificationKeys, SystemKeys

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Module state — populated in init()
# ──────────────────────────────────────────────────────────────────────────────

_scheduler: BackgroundScheduler | None = None
_notification_queue: queue.Queue | None = None  # type: ignore[type-arg]
_initialized: bool = False

_JOB_ID = 'check_cycle'  # fixed job ID — for modifying and rescheduling later
_HEALTH_JOB_ID = 'health_check'  # periodic health status log
_AUTO_BACKUP_JOB_ID = 'auto_backup'  # daily automatic backup
_OPTIMIZE_JOB_ID = 'db_optimize'  # weekly database optimization
_DISK_USAGE_JOB_ID = 'disk_usage_check'  # error.md #28: daily disk-usage probe
_STAGING_CLEANUP_JOB_ID = 'staging_cleanup'  # R4-7: daily _staging sweep
_CHANGE_LOG_HEARTBEAT_JOB_ID = 'change_log_heartbeat'  # R5-4: 5-min heartbeat
_HISTORY_CLEANUP_JOB_ID = 'history_cleanup'  # F-004: daily history log cleanup
_PURGE_DELETIONS_JOB_ID = 'purge_deletions'  # Patch 1 (#20): hard-delete past 30 days
_MIDNIGHT_RESET_JOB_ID = 'midnight_reset'    # Batch 03: cron trigger @ 00:05 local

# ──────────────────────────────────────────────────────────────────────────────
# Circuit Breaker — at module level because it needs persistent state across cycles
# ──────────────────────────────────────────────────────────────────────────────

def _on_breaker_half_open() -> None:
    """Fires when the circuit breaker enters half-open state."""
    logger.info('Circuit Breaker: half-open — will attempt a test cycle...')


# Batch 07 / Snake.md 6.9: cross-id concurrency guard for the check
# cycle. APScheduler's ``max_instances=1`` is scoped to a SINGLE job
# id, so the interval job and the ``_startup`` one-shot (different ids)
# can legitimately run concurrently. Two concurrent cycles both try to
# mark the same candidates, one of them rolls back via the atomic
# ``mark_notified_batch`` check, the other succeeds — but the debug
# log is confusing and the round-trip is wasted work. A non-blocking
# lock here short-circuits the second cycle cleanly.
_run_cycle_lock = threading.Lock()


def _capture_scheduler_exception(exc: BaseException, *, job: str) -> None:
    """Batch 07 / Snake.md 6.7: forward scheduler-job failures to Sentry.

    APScheduler's own EVENT_JOB_ERROR fires inside the worker thread
    but our local ``except Exception`` swallows the traceback before
    Python's top-level excepthook sees it — Sentry's default logging
    integration never gets a chance to upload the event. Every
    scheduler ``_run_*`` wrapper calls this helper so background-job
    failures reach Sentry alongside main-thread crashes. Safe no-op
    when Sentry is disabled or ``sentry_setup`` is not importable.
    """
    try:
        from utils import sentry_setup
        sentry_setup.capture_exception(exc, job=job)
    except Exception as sentry_exc:  # pragma: no cover — Sentry must never crash us
        logger.debug(
            'scheduler: sentry capture for job %s failed: %s', job, sentry_exc,
        )


# ──────────────────────────────────────────────────────────────────────────────
# Tray callbacks — internal, always protected by try/except
# ──────────────────────────────────────────────────────────────────────────────

def _on_breaker_open() -> None:
    """Called when CircuitBreaker opens (5 consecutive failures).

    Publishes CIRCUIT_BREAKER_OPENED so tray.py can change its icon.
    Also shows a Windows balloon tip via the tray icon to actively alert the user,
    since a mere icon change is easy to miss.
    Using event_bus decouples scheduler from tray — no direct module reference needed.
    Protected by try/except — its failure does not bring down the system.
    """
    logger.error(
        'Circuit Breaker: open — scheduling stopped after 5 consecutive failures'
    )
    try:
        event_bus.publish(Events.CIRCUIT_BREAKER_OPENED)
    except Exception as exc:
        logger.warning('_on_breaker_open: failed to publish event: %s', exc)

    # Show a Windows balloon notification so the user notices the error.
    # Import is deferred to avoid circular dependency (tray → scheduler → tray).
    # sys.modules check avoids triggering a fresh import in an error path.
    import sys
    _tray = sys.modules.get('modules.tray')
    if _tray is not None and hasattr(_tray, 'show_balloon'):
        try:
            _tray.show_balloon(
                'Monitoring Paused',
                'Background monitoring stopped after repeated errors.\n'
                'It will retry automatically in 5 minutes.',
            )
        except Exception as exc:
            logger.debug('_on_breaker_open: balloon notification failed: %s', exc)
    else:
        logger.warning('_on_breaker_open: modules.tray not loaded yet — balloon suppressed')


# F-09: pass module-level callables directly. The previous lambdas
# were gratuitous indirection and subtly masked the binding, making
# any future refactor prone to re-introducing the GC-of-lambda bug
# that weakref-based subscribers historically suffered.
breaker = CircuitBreaker(
    max_failures=5,
    reset_after_seconds=300,
    on_open=_on_breaker_open,
    on_half_open=_on_breaker_half_open,
)


def _restore_tray_icon() -> None:
    """Restore the tray icon to normal after a successful test cycle (Half-Open).

    Publishes CIRCUIT_BREAKER_CLOSED so tray.py restores its icon.
    Called only if the breaker was open before the cycle (was_open=True)
    to prevent firing the event on every successful cycle.
    """
    try:
        event_bus.publish(Events.CIRCUIT_BREAKER_CLOSED)
    except Exception as exc:
        logger.warning('_restore_tray_icon: failed to publish event: %s', exc)


# ──────────────────────────────────────────────────────────────────────────────
# Protected check cycle
# ──────────────────────────────────────────────────────────────────────────────

def run_protected_cycle() -> None:
    """Run a single check cycle protected by CircuitBreaker.

    Called from APScheduler in a background thread — does not touch UI.

    Critical operation order:
    1. was_open = breaker.is_open   ← save state before try_reset
    2. breaker.try_reset()          ← transition OPEN → Half-Open if timeout elapsed
    3. if breaker.is_open: return   ← check after try_reset (do not reverse order!)
    4. logic.run_check_cycle(q)     ← execute check
    5. breaker.record_success()
    6. if was_open: _restore_tray_icon()  ← only once after recovery

    ⚠️ try_reset() before is_open — never reverse this order:
        is_open first → if OPEN → return → try_reset never reached → open forever!
        try_reset first → resets if timeout elapsed → is_open becomes False → tries.

    Batch 07 / Snake.md 6.9: non-blocking guard against concurrent
    interval + startup-one-shot runs. APScheduler's ``max_instances=1``
    scopes to one job id; the ``_startup`` suffix is a different id so
    both can fire within seconds of each other. The non-blocking
    ``acquire`` returns immediately — if another cycle is already
    running we just skip this tick. Better than queueing and doing
    the same work twice.
    """
    # F-31 fix (2026-04-19): snapshot the lock object locally BEFORE
    # acquire so a concurrent stop()/init() cycle that rebinds
    # ``_run_cycle_lock`` cannot cause our finally-release to target a
    # DIFFERENT lock instance than the one we acquired. Without this
    # snapshot, the release at the end of this function looks up
    # ``_run_cycle_lock`` from the module global (Python late-binding
    # semantics) — and if init() ran in between, that global now points
    # at a fresh Lock that was never acquired. RLock.release() would
    # then raise ``RuntimeError: cannot release unlocked lock`` and the
    # exception would propagate into APScheduler's listener kill switch.
    # The CLI-18 FIX comment in init() (claiming the OLD lock release is
    # a "no-op") is documented-but-wrong; this snapshot makes it true.
    lock = _run_cycle_lock
    if not lock.acquire(blocking=False):
        logger.debug(
            'run_protected_cycle: another cycle is already running — skipping'
        )
        return
    try:
        _run_cycle_body()
    finally:
        lock.release()


def _run_cycle_body() -> None:
    """Body of ``run_protected_cycle`` factored out so batch 07 can
    wrap it with the cross-id non-blocking lock without deepening
    indentation. All existing behaviour preserved verbatim."""
    # Steps 1-3 atomic (H-3): snapshot was_open, try half-open, re-check — all
    # under a single lock acquisition to eliminate the TOCTOU window where a
    # concurrent record_failure() could desync was_open vs. is_open.
    was_open, still_open = breaker.snapshot_and_try_reset()
    if still_open:
        return

    # Steps 4-5: execute check and record result
    if _notification_queue is None:
        logger.warning('run_protected_cycle: notification_queue is None — init() not complete yet, skipping')
        return

    try:
        _start = time.monotonic()
        logic.run_check_cycle(_notification_queue)
        logger.debug('run_protected_cycle: cycle completed in %.3fs', time.monotonic() - _start)
        breaker.record_success()
        # Reset the _job_listener reschedule counter on any successful cycle
        global _listener_reschedule_count  # noqa: PLW0603
        with _listener_reschedule_lock:
            _listener_reschedule_count = 0

        # Step 6: restore icon only if coming from an error state
        if was_open:
            logger.info('run_protected_cycle: circuit breaker recovered — resuming normal operation')
            _restore_tray_icon()

    except Exception as exc:
        logger.error('run_protected_cycle: cycle failed: %s', exc, exc_info=True)
        # Batch 07 / Snake.md 6.7: APScheduler catches job exceptions
        # and dispatches EVENT_JOB_ERROR; our own local except then
        # swallows the traceback. Without an explicit capture here the
        # error never reaches Sentry even though we always wanted it
        # to. ``capture_exception`` is a safe no-op when Sentry is
        # disabled / not configured.
        _capture_scheduler_exception(exc, job=_JOB_ID)
        # Batch 10 (post-campaign gap): AuthenticationError is a
        # permanent config issue (expired/revoked token, HTTP 401/403),
        # NOT a transient network fault. Counting it as a breaker
        # failure silences the scheduler for the full cooldown window
        # and hides the real problem behind a generic "circuit open"
        # skip. Sentry + error log still record it; we only skip
        # record_failure() so the next cycle retries the moment the
        # user rotates the token.
        if isinstance(exc, AuthenticationError):
            return
        breaker.record_failure()


# ──────────────────────────────────────────────────────────────────────────────
# Response to interval change
# ──────────────────────────────────────────────────────────────────────────────

def _run_auto_backup() -> None:
    """Create an automatic daily backup if AUTO_BACKUP is enabled.

    Reads the AUTO_BACKUP setting from DB. If disabled, exits silently.
    Uses sqlite3.Connection.backup() for a consistent copy (WAL-safe).
    Verifies backup integrity with PRAGMA integrity_check before keeping it.
    Cleans up old auto-backups according to MAX_BACKUPS setting.

    Does not raise — backup failure is logged but does not affect the app.

    R3-5: WAL backup contract (binding).
        Connection.backup() in WAL mode does NOT block writers — it copies
        the database file in pages while the WAL absorbs concurrent
        writes. This function therefore MUST NOT acquire write_lock,
        and any future code touching this path is forbidden from doing
        so. Concurrent RPC writers + this backup share the file safely
        through SQLite's own locking + the 60-second connection timeout
        on the backup connection.
    """
    try:
        if not settings_db.get_bool(SystemKeys.AUTO_BACKUP):
            logger.debug('_run_auto_backup: AUTO_BACKUP is disabled — skipping')
            return

        import sqlite3
        from pathlib import Path
        from utils.date_utils import utc_filename_stamp
        from utils.helpers import BACKUPS_DIR, cleanup_backups, DB_PATH

        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        # Issue 012 FIX (2026-04-18): UTC stamp avoids DST fall-back
        # filename collisions (two backups at the same local 01:30 on
        # DST-rollback day would otherwise overwrite each other).
        stamp = utc_filename_stamp()
        backup_path = Path(BACKUPS_DIR) / f'auto_backup_{stamp}.db'

        # Use a dedicated connection with a long timeout instead of
        # database.get_connection() — conn.backup() holds a read lock for
        # the entire copy duration, and the main thread's 5s timeout would
        # cause "database is locked" errors if the backup takes longer.
        # F-015 audit fix: increase timeout to 120s and ensure the connection
        # is closed promptly so WAL checkpoint during shutdown can succeed.
        src_conn = sqlite3.connect(str(DB_PATH), timeout=120)
        try:
            src_conn.execute('PRAGMA journal_mode=WAL')
            backup_conn = sqlite3.connect(str(backup_path))
            try:
                src_conn.backup(backup_conn)
            finally:
                backup_conn.close()
        finally:
            src_conn.close()

        # F-003 fix: verify integrity using explicit try/finally close.
        # ``sqlite3.Connection.__exit__`` only commits/rolls back — it does
        # NOT close the connection — so the previous ``with`` form leaked
        # the file handle on the success path, intermittently breaking
        # the cleanup_backups() unlink that follows on Windows.
        vc = sqlite3.connect(str(backup_path))
        try:
            result = vc.execute('PRAGMA quick_check').fetchone()
        finally:
            vc.close()
        if result[0] != 'ok':
            logger.error(
                '_run_auto_backup: integrity check failed: %s — deleting corrupt backup',
                result[0],
            )
            try:
                backup_path.unlink()
            except Exception as rm_exc:
                logger.warning('_run_auto_backup: could not delete corrupt backup: %s', rm_exc)
            return

        logger.info('_run_auto_backup: backup created: %s', backup_path.name)

        # Clean up old auto-backups
        # R7-2: prefer backup_retention_count from app_config.json (default 30)
        # over the legacy MAX_BACKUPS setting. Falls back to MAX_BACKUPS if
        # the config field is missing.
        try:
            max_n = None
            try:
                from utils import app_config
                if app_config.exists():
                    max_n = int(app_config.get('backup_retention_count') or 0)
            except Exception:
                max_n = None
            if not max_n or max_n < 1:
                max_n = settings_db.get_int(SystemKeys.MAX_BACKUPS)
            cleanup_backups('auto_backup_', max_n=max_n)
        except Exception as cleanup_exc:
            logger.debug('_run_auto_backup: cleanup_backups failed (non-critical): %s', cleanup_exc)

        # R4-14: secondary backup path for disaster recovery (server HDD failure).
        # Configured via app_config.json `secondary_backup_path`. The job copies
        # the validated backup to that location too — typically a USB drive or
        # another office PC's share. Failures are logged but never raised.
        _copy_to_secondary_backup(backup_path)

    except Exception as exc:
        logger.error('_run_auto_backup: failed: %s', exc, exc_info=True)
        _capture_scheduler_exception(exc, job=_AUTO_BACKUP_JOB_ID)


def _copy_to_secondary_backup(src_backup: Path) -> None:
    """R4-14: copy a successful backup to the configured secondary path."""
    try:
        from utils import app_config
        if not app_config.exists():
            return
        secondary = app_config.get('secondary_backup_path', '')
        if not secondary:
            return
        import shutil
        from pathlib import Path
        dest_dir = Path(secondary)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src_backup.name
        shutil.copy2(src_backup, dest)
        logger.info('_run_auto_backup: secondary copy at %s', dest)
        # R7-2: also cap retention on the secondary location.
        try:
            max_n = int(app_config.get('backup_retention_count') or 30)
            existing = sorted(
                dest_dir.glob('auto_backup_*.db'),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in existing[max_n:]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except Exception:
            pass
    except Exception as exc:
        logger.warning('_run_auto_backup: secondary copy failed: %s', exc)
        # F-012 fix: publish an event so the UI can surface the failure
        # instead of silently losing the disaster-recovery copy.
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(Events.DB_HEALTH_DEGRADED, {
                'reason': 'secondary_backup_failed',
                'error': str(exc),
            })
        except Exception:
            pass


def _run_change_log_heartbeat() -> None:
    """R5-4: insert a heartbeat row in the server's change_log every 5 min.

    Two purposes:
        1. Confirms the change-log writer is alive (tail -f visible signal).
        2. Advances `_change_seq` so the persistence layer survives long
           idle periods correctly — without this, an idle office could go
           hours between writes and a server restart would have no anchor.
    """
    try:
        from server import rpc_app
        if rpc_app._change_persistence_enabled:
            rpc_app.record_change(kind='heartbeat', payload=None)
    except Exception as exc:
        logger.debug('_run_change_log_heartbeat: %s', exc)


def _run_staging_cleanup() -> None:
    """R4-7: daily sweep of orphaned _staging\\<uuid>\\ directories.

    Mirrors the startup sweep in utils.upload_staging.cleanup_orphans()
    but runs on the live server so long-uptime instances do not accumulate
    abandoned wizard uploads.
    """
    try:
        from utils import upload_staging
        removed = upload_staging.cleanup_orphans(max_age_seconds=3600)
        if removed:
            logger.info('_run_staging_cleanup: removed %d orphan staging dirs', removed)
    except Exception as exc:
        logger.warning('_run_staging_cleanup: failed: %s', exc)
        _capture_scheduler_exception(exc, job=_STAGING_CLEANUP_JOB_ID)


def _run_db_optimize() -> None:
    """Run PRAGMA optimize on the database weekly.

    Delegates to database.optimize_database() which handles errors internally.
    """
    try:
        from modules import database
        database.optimize_database()
    except Exception as exc:
        logger.warning('_run_db_optimize: failed: %s', exc)
        _capture_scheduler_exception(exc, job=_OPTIMIZE_JOB_ID)


def _run_history_cleanup() -> None:
    """F-004: daily history log cleanup on a background thread.

    Previously ran on the main thread inside _daily_reset() under
    write_lock, which froze the UI for seconds on large history tables.
    Running here keeps the DELETE off the GUI thread.

    error.md #26: publish ``HISTORY_CLEANED`` after the commit so
    clients viewing the audit-log UI know their cached pagination
    is now out of date — without this, deleted history rows were
    still visible until the user manually refreshed.
    """
    try:
        from modules import history_db
        from utils.write_lock import write_lock
        with write_lock:
            history_db.cleanup_old_records()
    except Exception as exc:
        logger.warning('_run_history_cleanup: failed: %s', exc)
        _capture_scheduler_exception(exc, job=_HISTORY_CLEANUP_JOB_ID)
        return
    # Publish AFTER commit — a lost event is better than a published
    # event for an action that never actually happened.
    try:
        from utils import event_bus
        from utils.setting_keys import Events
        event_bus.publish(Events.HISTORY_CLEANED, None)
    except Exception as exc:
        logger.debug('_run_history_cleanup: publish failed: %s', exc)


_SOFT_DELETE_RETENTION_DAYS: int = 30

# error.md #28 — thresholds for the disk-usage warning. ``WARN`` fires
# a one-shot warning event when free space crosses below 20% ; ``CRITICAL``
# escalates below 5% and is re-emitted on every tick so the operator
# cannot miss it. Tunable via app_config.json if a deployment needs
# different ratios (e.g. a tiny VM with 90% headroom as normal).
_DISK_USAGE_WARN_FRACTION: float = 0.20   # < 20% free → WARN
_DISK_USAGE_CRITICAL_FRACTION: float = 0.05  # < 5% free → CRITICAL


# Module-level state so we fire the WARN transition exactly once per
# sustained low-space episode rather than on every 24-hour tick.
_last_disk_usage_level: str = 'ok'  # 'ok' | 'warn' | 'critical'


def _run_disk_usage_check() -> None:
    """Daily probe of the DB volume's free-space ratio.

    error.md #28: the system had no mechanism to warn an operator
    before a full disk crashed writes. A silent ENOSPC during a WAL
    checkpoint can corrupt the change_log (per #23), so we catch the
    approach a day early and publish an event the tray icon / UI
    banner subscribes to.

    Implementation uses ``shutil.disk_usage`` — stdlib, no deps. The
    probed path is the DB file's parent directory; if the DB lives
    on an SMB share, this reports the share's free space, which is
    exactly what we want (the app writes there, not the local C:).
    """
    global _last_disk_usage_level
    try:
        import shutil
        from modules import database
        db_path = database._db_path
        if db_path is None:
            return  # not initialised yet — probe will fire on next tick
        probe_dir = db_path.parent
        usage = shutil.disk_usage(str(probe_dir))
        free_fraction = usage.free / usage.total if usage.total > 0 else 1.0
    except Exception as exc:
        logger.warning('_run_disk_usage_check: probe failed: %s', exc)
        return

    if free_fraction < _DISK_USAGE_CRITICAL_FRACTION:
        level = 'critical'
    elif free_fraction < _DISK_USAGE_WARN_FRACTION:
        level = 'warn'
    else:
        level = 'ok'

    # Only publish on level change OR when already critical (re-emit
    # every tick so a missed event doesn't silence the alarm). This
    # keeps steady-state healthy operation quiet.
    if level == _last_disk_usage_level and level != 'critical':
        return
    _last_disk_usage_level = level

    try:
        from utils import event_bus
        from utils.setting_keys import Events
        event_bus.publish(
            getattr(Events, 'DB_HEALTH_DEGRADED', 'db_health_degraded'),
            {
                'reason': f'disk_usage_{level}',
                'free_bytes': usage.free,
                'total_bytes': usage.total,
                'free_fraction': round(free_fraction, 4),
                'path': str(probe_dir),
            },
        )
        # Log verbosity mirrors severity so the file-log shows the
        # transition at a level appropriate to its urgency.
        if level == 'critical':
            logger.error(
                'disk usage CRITICAL: %.1f%% free on %s',
                free_fraction * 100, probe_dir,
            )
        elif level == 'warn':
            logger.warning(
                'disk usage low: %.1f%% free on %s',
                free_fraction * 100, probe_dir,
            )
        else:
            logger.info(
                'disk usage recovered: %.1f%% free on %s',
                free_fraction * 100, probe_dir,
            )
    except Exception as exc:
        logger.debug('_run_disk_usage_check: publish failed: %s', exc)


def _run_purge_deletions() -> None:
    """Patch 1 (#20): hard-delete cases whose soft-delete is past retention.

    Runs daily. Also removes attachment folders for the purged rows so
    orphaned files do not accumulate forever.

    Batch 07 / Snake.md 6.14: the folder deletion loop runs INSIDE the
    same ``write_lock`` acquisition as the DB purge. Previously the
    sequence was:
        1. ``cases_db.purge_old_deletions`` → under write_lock → commit
        2. lock released
        3. for each purged id → ``delete_case_folder`` (outside lock)

    Between steps 1 and 3 a concurrent ``undelete_case`` could flip a
    row back to live (the row was hard-deleted by step 1 so the
    undelete rowcount is 0 and no-ops, but if the user had created a
    replacement with the same id via a restore pathway — future work —
    the folder belonging to the restored case would be deleted by
    step 3). Holding the lock across BOTH the DB purge and the
    folder delete removes the window.

    F-014 (2026-04-22): even with the lock contract above, the per-id
    ``delete_case_folder`` call can return False when a transient
    Explorer / AV / SMB grip prevents ``shutil.rmtree`` from draining
    the directory. Pre-fix, that return was silently dropped inside a
    bare ``try/except`` and the DB row was already gone — the folder
    was permanently orphaned because no later purge cycle could
    rediscover the id (``purge_old_deletions`` only returns freshly-
    expired soft-deletes). The fix below adds a reconciliation phase
    that runs after the write_lock is released:

        * build the set of every id still physically present in the
          ``cases`` table (live + tombstoned),
        * ask ``cleanup_orphaned_folders`` to remove any folder whose
          id is outside that set.

    This is the DB→FS reconciliation the audit called out. It is
    idempotent (safe to re-run), OS-lock-tolerant (just logs and
    skips folders it cannot remove this pass), and age-gated (the
    cleanup helper skips folders younger than 5 minutes to avoid
    racing fresh inserts). Running OUTSIDE write_lock is deliberate:
    an FS scan across a large ``CASE_FILES_DIR`` must not block
    concurrent DB writers — the age guard already handles the only
    race it could otherwise create.
    """
    purged_ids: list[int] = []
    try:
        from modules import cases_db, file_manager
        from utils.write_lock import write_lock
        with write_lock:
            purged_ids = list(cases_db.purge_old_deletions(
                retention_days=_SOFT_DELETE_RETENTION_DAYS,
            ))
            for cid in purged_ids:
                try:
                    file_manager.delete_case_folder(cid)
                except Exception as exc:
                    logger.warning(
                        '_run_purge_deletions: file folder cleanup for '
                        'case #%d failed: %s', cid, exc,
                    )
    except Exception as exc:
        logger.warning('_run_purge_deletions: failed: %s', exc)
        _capture_scheduler_exception(exc, job=_PURGE_DELETIONS_JOB_ID)
        return

    # F-014 reconciliation phase — runs unconditionally (not gated on
    # ``purged_ids``) so legacy orphans from previous failed passes
    # and orphans from any other codepath get picked up too. Failures
    # here must NOT abort the scheduler; reconciliation is best-effort
    # by design, and the DB purge above has already succeeded.
    try:
        from modules import cases_db, file_manager
        valid_ids = cases_db.get_all_ids_including_tombstoned()
        removed, failed = file_manager.cleanup_orphaned_folders(valid_ids)
        if removed:
            logger.info(
                '_run_purge_deletions: reconciliation removed %d '
                'orphaned folder(s)', removed,
            )
        # F-014 observability: a non-zero ``failed`` count means at
        # least one orphan folder survived this pass (OS grip, AV
        # scan, SMB lease). Per-folder WARNINGs already log the
        # filename + exception, so we don't repeat them here — we
        # publish a single AUDIT_LOG_FAILURE so ops tooling (mirrors
        # the F-011 mark-failure pattern) gets a real-time signal
        # instead of waiting for someone to grep the file logs.
        #
        # ─ KNOWN LIMITATION (F-014, 2026-04-22) ─
        # No deduplication on this event stream. A folder that is
        # PERMANENTLY stuck (corrupted path, revoked permission,
        # unplugged external drive) will re-emit AUDIT_LOG_FAILURE
        # every daily purge run. Accepted because:
        #   * transient OS grip is the expected failure mode and
        #     self-heals on the next pass; the re-emit is the
        #     correct signal for "try again tomorrow" tracking,
        #   * desktop installs restart frequently enough that an
        #     in-memory dedup window would reset daily and add
        #     machinery without changing the steady-state noise,
        #   * persistent dedup (or attempt counters) would re-open
        #     the failure-tracking-table question rejected above —
        #     same trade-off, same answer until we see real noise.
        #
        # TRIPWIRE FOR FUTURE WORK: if support reports noise from
        # this event or we observe the SAME folder name in
        # AUDIT_LOG_FAILURE for 7+ consecutive daily cycles, that's
        # the evidence to re-evaluate. Either add a persistent
        # attempt counter (F-014 follow-up) or surface the stuck
        # folder in the settings UI for manual intervention.
        if failed:
            try:
                from utils import event_bus
                from utils.setting_keys import Events
                event_bus.publish(Events.AUDIT_LOG_FAILURE, {
                    'title': 'Orphan Folder Cleanup Residual',
                    'message': (
                        f'{failed} orphaned case folder(s) could not '
                        f'be removed this pass; {removed} removed '
                        f'successfully. Transient OS grip expected; '
                        f'next daily reconciliation will retry.'
                    ),
                })
            except Exception:
                # Event bus may be shutting down — the per-folder
                # WARNINGs and the aggregate summary log inside
                # cleanup_orphaned_folders still carry the signal.
                logger.debug(
                    '_run_purge_deletions: AUDIT_LOG_FAILURE publish failed',
                    exc_info=True,
                )
    except Exception as exc:
        # The purge itself succeeded, so log-and-continue is correct
        # here: next cycle will retry reconciliation. Raising would
        # confuse APScheduler's circuit breaker for a cosmetic
        # cleanup failure.
        logger.warning(
            '_run_purge_deletions: reconciliation pass failed: %s', exc,
        )
    # error.md #26: broadcast the list of ids actually purged so
    # clients can evict them from any cached soft-delete listing.
    # Skip publishing when nothing was purged — empty event is noise.
    if purged_ids:
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(
                Events.DELETIONS_PURGED, {'purged_ids': purged_ids},
            )
        except Exception as exc:
            logger.debug('_run_purge_deletions: publish failed: %s', exc)


def _request_midnight_reset() -> None:
    """Batch 03 / Snake.md 6.3: APScheduler cron fires at 00:05 local.

    Publishes ``MIDNIGHT_RESET_REQUESTED`` on the event_bus so a
    main-thread subscriber (``main._on_midnight_reset_requested``) can
    call ``cases_db.atomic_reset_notified`` under write_lock +
    _cycle_lock WITHOUT violating the function's main-thread-only
    assertion (F-12). The Qt-tick fallback in ``main._daily_reset``
    remains — whichever path notices the date rollover first wins,
    because ``atomic_reset_notified`` writes ``LAST_RESET_DATE=today``
    and the second caller's pre-check short-circuits.

    This path guarantees a reset even when:
      - the user sits on a modal dialog across midnight,
      - a long import holds write_lock past 00:00,
      - the laptop is suspended at the rollover (APScheduler's
        coalesce=True collapses the missed runs into a single fire
        at wake — still better than waiting for the next scheduler
        cycle to notice).
    """
    try:
        from utils import event_bus
        event_bus.publish(Events.MIDNIGHT_RESET_REQUESTED, None)
        logger.info('_request_midnight_reset: cron fired → published event')
    except Exception as exc:
        logger.warning('_request_midnight_reset: publish failed: %s', exc)


# Batch 07 / Snake.md 6.8: laptop resume detection state. We compare
# ``time.monotonic()`` deltas between health-check ticks; a gap
# significantly larger than the scheduled interval indicates the
# process was suspended (laptop sleep, container pause). On detection
# we fire one immediate ``run_protected_cycle`` to catch up — the
# APScheduler missed-run coalescing is weak in this case because it
# reports MISSED instead of executing for misfires > grace window.
_LAST_HEALTH_TICK: float = 0.0
# Interval between ticks is 60 minutes; trigger on a gap > 2x that
# plus a 60s safety margin for scheduling jitter.
_SUSPEND_DETECT_THRESHOLD_SECONDS: float = 2 * 3600 + 60
_THRESHOLD_CACHE_WAS_STALE: bool | None = None


def _log_threshold_cache_health_transition() -> None:
    """Edge-triggered observability for logic.py's threshold cache.

    Observation only: this helper must NEVER refresh the cache itself.
    ``logic._get_thresholds()`` remains the sole correction path. We only
    log state transitions here so production logs reveal a stale cache even
    if no caller has touched the thresholds yet.

    Process-local by design: after a restart we intentionally forget the
    prior state and allow the next health tick to emit a self-contained
    warning again if the cache is already stale.
    """
    global _THRESHOLD_CACHE_WAS_STALE  # noqa: PLW0603
    try:
        status = logic.threshold_cache_health()
    except Exception as exc:
        logger.debug(
            'Health check: threshold cache health probe failed: %s', exc,
        )
        return

    has_cache = bool(status['has_cache'])
    is_stale = bool(status['is_stale'])
    cached_gen = status['cached_gen']
    current_gen = status['current_gen']
    age = status['age']

    if not has_cache:
        _THRESHOLD_CACHE_WAS_STALE = None
        return

    if is_stale and _THRESHOLD_CACHE_WAS_STALE is not True:
        logger.warning(
            'Health check: threshold cache became stale — '
            'auto-heal will occur on next use '
            '(age=%s, cached_gen=%s, current_gen=%s)',
            age,
            cached_gen,
            current_gen,
        )
    elif not is_stale and _THRESHOLD_CACHE_WAS_STALE is True:
        logger.info(
            'Health check: threshold cache recovered '
            '(age=%s, cached_gen=%s, current_gen=%s)',
            age,
            cached_gen,
            current_gen,
        )

    _THRESHOLD_CACHE_WAS_STALE = is_stale


def _log_health_status() -> None:
    """Periodic health check — logs scheduler and circuit breaker status every hour.

    Provides a regular heartbeat in the log file so that production issues
    can be diagnosed without opening the application. If the log stops
    showing these entries, it means the scheduler or the app has hung.

    Batch 07 / Snake.md 6.8: also detects a resume-from-suspend gap
    in ``time.monotonic()``. On detection we fire an immediate
    ``run_protected_cycle`` so a laptop that slept across midnight
    doesn't miss the first post-wake check window. The midnight
    cron (batch 03) covers the date rollover side; this covers the
    "alert a case that went DANGER while we were asleep" side.
    """
    global _LAST_HEALTH_TICK  # noqa: PLW0603
    if _scheduler is None:
        return  # shutting down — skip health check
    state = 'OPEN' if breaker.is_open else 'CLOSED (healthy)'
    job = _scheduler.get_job(_JOB_ID) if _scheduler else None
    next_run = str(job.next_run_time) if job and job.next_run_time else 'N/A'
    logger.info(
        'Health check: scheduler=running | circuit_breaker=%s | next_cycle=%s',
        state, next_run,
    )
    _log_threshold_cache_health_transition()

    now = time.monotonic()
    if _LAST_HEALTH_TICK:
        gap = now - _LAST_HEALTH_TICK
        if gap > _SUSPEND_DETECT_THRESHOLD_SECONDS:
            logger.warning(
                'Health check: detected %.1fs gap since previous tick '
                '(threshold %.1fs) — likely resume from suspend. '
                'Firing catch-up cycle.',
                gap, _SUSPEND_DETECT_THRESHOLD_SECONDS,
            )
            # CLI-05 FIX (2026-04-17): schedule the catch-up as a ONE-SHOT
            # DATE job instead of calling run_protected_cycle() inline.
            # The inline call ran inside this very worker thread,
            # competing with the regular interval job for the executor
            # slot AND holding the health-check thread hostage until the
            # catch-up cycle finished (potentially 10+ seconds). A date
            # job drops the work onto the executor queue where
            # APScheduler's max_instances=1 semantics + _run_cycle_lock
            # naturally dedupe it against any concurrent cycle.
            try:
                from datetime import datetime as _dt, timedelta as _td
                _scheduler.add_job(
                    run_protected_cycle,
                    'date',
                    run_date=_dt.now() + _td(seconds=1),
                    id=_JOB_ID + '_resume_catchup',
                    replace_existing=True,
                )
            except Exception as exc:
                logger.warning(
                    'Health check: could not schedule catch-up cycle: %s', exc,
                )
    _LAST_HEALTH_TICK = now


def _on_interval_changed(data=None) -> None:
    """Called via event_bus when CHECK_INTERVAL changes from settings_window.

    Reads the new value directly from DB (single source of truth) and reschedules.

    Args:
        data: Ignored — value is read from settings_db not from event data.
    """
    new_interval = settings_db.get_int(NotificationKeys.CHECK_INTERVAL)
    _reschedule_job(new_interval)


def _reschedule_job(interval_minutes: int) -> None:
    """Reschedule the job with a new interval — atomic (reschedule not remove+add).

    reschedule_job is atomic: replaces the trigger in place — no gap between removal and addition.
    APScheduler is thread-safe: can be called from any thread.

    Args:
        interval_minutes: New interval in minutes (must be ≥ 1).
    """
    if _scheduler is None:
        logger.warning('_reschedule_job: scheduler is not initialized — call init() first')
        return

    # Validate minimum value
    if interval_minutes < 1:
        logger.warning(
            '_reschedule_job: invalid interval (%d) — using default minimum of 1 minute',
            interval_minutes
        )
        interval_minutes = 1

    try:
        _scheduler.reschedule_job(
            _JOB_ID,
            trigger='interval',
            minutes=interval_minutes,
        )
        # F-002 fix: keep misfire_grace_time aligned with the new interval.
        # reschedule_job only replaces the trigger; without modify_job the
        # grace value frozen at start() (initial_interval * 120 s) becomes
        # stale and triggers spurious EVENT_JOB_MISSED on every cycle when
        # the interval is increased — eventually exhausting the bounded
        # _MAX_LISTENER_RESCHEDULES counter and stopping auto-recovery.
        _scheduler.modify_job(
            _JOB_ID,
            # F-019 fix: minimum 300s grace so slow cycles on large DBs
            # don't trigger spurious misfire reschedule loops.
            misfire_grace_time=max(interval_minutes * 60 * 2, 300),
        )
        _grace = max(interval_minutes * 60 * 2, 300)
        logger.info(
            '_reschedule_job: rescheduled — new interval: %d minutes '
            '(grace %d s)',
            interval_minutes, _grace,
        )
    except Exception as exc:
        logger.error('_reschedule_job: rescheduling failed: %s', exc)


# ──────────────────────────────────────────────────────────────────────────────
# Public functions
# ──────────────────────────────────────────────────────────────────────────────

_MAX_LISTENER_RESCHEDULES: int = 5
"""Maximum consecutive reschedule attempts from _job_listener before giving up.

Prevents an infinite reschedule loop when the error is at the APScheduler
infrastructure level (not caught by CircuitBreaker which only protects
application-level errors inside run_protected_cycle).
"""
_listener_reschedule_count: int = 0
_listener_reschedule_lock = threading.Lock()
# Batch 07 / Snake.md 6.17: timestamp of the last increment. We decay
# the counter by 1 per ``_LISTENER_RESCHEDULE_DECAY_SECONDS`` of
# quiescence so a system that had four missed runs over three months
# doesn't trip the kill switch on the fifth. Without this, every
# reschedule moves the counter towards the kill switch permanently.
_listener_reschedule_last_incr: float = 0.0
_LISTENER_RESCHEDULE_DECAY_SECONDS: float = 3600.0  # forgive one per hour


def _job_listener(event) -> None:
    """Listener for unexpected APScheduler job errors or missed cycles.

    Tries to automatically reschedule the system so it doesn't freeze permanently.
    Tracks consecutive reschedule attempts and stops after _MAX_LISTENER_RESCHEDULES
    to prevent an infinite loop when the error is structural (e.g., thread pool
    exhaustion). The counter resets on any successful cycle via record_success()
    in run_protected_cycle().

    F-002 fix: the bounded counter now covers BOTH the job-error branch
    AND the EVENT_JOB_MISSED branch. Previously the miss path was
    completely unbounded, so a clock jump / system suspend could trigger
    an unbounded reschedule storm even though the documented safety net
    only applied to errors. The miss path is the more likely real-world
    trigger (laptop suspend/resume, NTP step) than a job-error path.
    """
    global _listener_reschedule_count  # noqa: PLW0603

    is_error = bool(event.exception)
    is_missed = (
        not is_error
        and getattr(event, 'code', None) == EVENT_JOB_MISSED
    )
    if not (is_error or is_missed):
        return

    if _scheduler is None:
        return

    # F-002: bounded counter — applies to BOTH branches.
    # Batch 07 / Snake.md 6.17: decay the counter before incrementing.
    # Every ``_LISTENER_RESCHEDULE_DECAY_SECONDS`` of quiescence
    # since the last increment drops the counter by one. Prevents the
    # "four misses over three months then the fifth kills the scheduler"
    # failure mode.
    global _listener_reschedule_last_incr  # noqa: PLW0603
    now = time.monotonic()
    with _listener_reschedule_lock:
        if _listener_reschedule_last_incr > 0:
            # analysis/004 (2026-04-18): clamp to non-negative so a
            # backward step on time.monotonic() (paused VM, non-invariant
            # TSC) does not produce a negative ``idle`` which would
            # silently round to ``forgiven = 0`` (best case) or, after a
            # long enough backward step, wrap into a huge positive value
            # under floor-division semantics — both are wrong. Treat any
            # backward step as "no decay this tick" until the clock
            # catches up.
            idle = max(0.0, now - _listener_reschedule_last_incr)
            forgiven = int(idle // _LISTENER_RESCHEDULE_DECAY_SECONDS)
            if forgiven > 0:
                _listener_reschedule_count = max(
                    0, _listener_reschedule_count - forgiven,
                )
        _listener_reschedule_count += 1
        _listener_reschedule_last_incr = now
        count = _listener_reschedule_count
    if count > _MAX_LISTENER_RESCHEDULES:
        logger.error(
            '_job_listener: exceeded %d consecutive reschedule attempts — '
            'stopping auto-reschedule to prevent infinite loop',
            _MAX_LISTENER_RESCHEDULES,
        )
        return

    if is_error:
        logger.error('Scheduler job error (%s): %s', event.job_id, event.exception,
                     exc_info=event.traceback)
    else:
        logger.warning(
            'Scheduler job %s missed its run time. Coalescing or rescheduling...',
            event.job_id,
        )

    try:
        # Read interval directly to avoid stale memory
        interval = settings_db.get_int(NotificationKeys.CHECK_INTERVAL)
        _reschedule_job(interval if interval >= 1 else 1)
    except Exception as exc:
        logger.error(
            'Failed to auto-reschedule after %s: %s',
            'job error' if is_error else 'missed job', exc,
        )


def init(notification_queue: queue.Queue) -> None:  # type: ignore[type-arg]
    """Initialize the scheduler — called once from main.py before start().

    Must be called after event_bus.set_root() because it registers a callback.
    Must be called after creating notification_queue.

    Args:
        notification_queue: Queue passed to logic.run_check_cycle.
    """
    global _notification_queue, _scheduler, _initialized, _run_cycle_lock
    global _LAST_HEALTH_TICK, _listener_reschedule_count
    global _listener_reschedule_last_incr, _last_disk_usage_level

    # Guard: prevent duplicate initialization and duplicate subscriptions
    if _initialized:
        logger.warning(
            'init: scheduler already initialized — '
            'ignoring duplicate call to prevent double subscriptions'
        )
        return

    # F-31b patch (2026-04-19): refuse to init while a previous scheduler
    # is still running. Pre-patch: a caller that called init() without
    # first awaiting stop() to fully complete (or that called init while
    # a worker thread was mid-cycle) would re-bind module globals
    # underneath an active worker — exactly the race the F-31 lock-
    # snapshot fix mitigates AT THE WORKER end. This guard catches it
    # at the INIT end too: if we see ``_scheduler.running``, the previous
    # lifecycle has not torn down. Refusing here turns a silent
    # concurrent-state bug into a loud RuntimeError the caller can
    # diagnose.
    if _scheduler is not None and getattr(_scheduler, 'running', False):
        raise RuntimeError(
            'F-31b: scheduler.init() called while previous scheduler is '
            'still running. Call scheduler.stop() and await its return '
            'before re-initialising. Concurrent re-init re-binds module '
            'globals under an active worker thread.'
        )

    # CLI-18 FIX (2026-04-17) + F-31 follow-up (2026-04-19): replace the
    # module-level cross-cycle lock on every init() so a lingering hold
    # from a previous scheduler lifecycle (stop() that timed out on a
    # long cycle) can't starve the first tick of the new scheduler.
    #
    # F-31 fix in run_protected_cycle() snapshots the lock locally before
    # acquire/release — that closes the late-binding race that the
    # original CLI-18 comment ("releases it onto a dead reference (no-op)")
    # got wrong. With both fixes in place, the rebind here is safe:
    # in-flight workers release their snapshotted (old) lock; new cycles
    # acquire the fresh lock.
    _run_cycle_lock = threading.Lock()

    # F-31b fix (2026-04-19): reset state that should NOT survive across
    # init() cycles. Without this, stale state from a previous lifecycle
    # blocks the fresh scheduler before its first tick:
    #   - breaker stuck OPEN → cycles skipped for up to reset_after_seconds.
    #   - _listener_reschedule_count near kill switch → first miss trips it.
    #   - _LAST_HEALTH_TICK in the past → spurious "resume from suspend"
    #     catch-up cycle on the next tick.
    #   - _last_disk_usage_level stale → first disk check might silently
    #     skip a re-emit it should have done.
    breaker.reset()
    _LAST_HEALTH_TICK = 0.0
    _listener_reschedule_count = 0
    _listener_reschedule_last_incr = 0.0
    _last_disk_usage_level = 'ok'  # matches the module-level default

    _initialized = True

    _notification_queue = notification_queue

    # Subscribe to interval change event — after event_bus.set_root → safe
    event_bus.subscribe(Events.SCHEDULER_INTERVAL_CHANGED, _on_interval_changed)

    # BackgroundScheduler(daemon=True):
    # daemon=True → killed automatically when main thread ends → program closes cleanly
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_listener(_job_listener, EVENT_JOB_ERROR | EVENT_JOB_MISSED)

    logger.info('init: scheduler initialized')


def start() -> None:
    """Start scheduling — called from main.py after init().

    Reads CHECK_INTERVAL from settings_db and adds a job to the schedule.
    next_run_time=None prevents immediate execution — first cycle after {interval} minutes.
    max_instances=1 prevents cycle accumulation if the check takes longer than the interval.
    """
    if _scheduler is None:
        logger.error('start: scheduler is not initialized — call init() first')
        return

    interval = settings_db.get_int(NotificationKeys.CHECK_INTERVAL)

    if interval < 1:
        logger.warning(
            'start: invalid CHECK_INTERVAL (%d) in settings — using default 1 minute',
            interval
        )
        interval = 1
        # Update the setting in the database
        settings_db.set_value(NotificationKeys.CHECK_INTERVAL, '1')

    _scheduler.add_job(
        run_protected_cycle,
        'interval',
        minutes=interval,
        id=_JOB_ID,
        replace_existing=True,     # protection against calling start() twice
        next_run_time=None,        # no immediate execution — app needs time to initialize
        max_instances=1,           # cycles do not accumulate if check took longer than interval
        # F-019 fix: minimum 300s so slow cycles on large DBs don't loop.
        misfire_grace_time=max(interval * 60 * 2, 300),
        coalesce=True,             # combine multiple missed cycles into one
    )

    # Health check job — logs scheduler status every 60 minutes for diagnostics
    _scheduler.add_job(
        _log_health_status,
        'interval',
        minutes=60,
        id=_HEALTH_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # Auto-backup job — R4-14: 6h interval (was 24h) so disaster-recovery
    # data loss is bounded to 6 hours instead of a full day. Respects the
    # AUTO_BACKUP setting at run time.
    _scheduler.add_job(
        _run_auto_backup,
        'interval',
        hours=6,
        id=_AUTO_BACKUP_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # R4-7 / R2-14: periodic _staging cleanup (orphaned upload dirs).
    # The startup sweep handles immediate cleanup; this job covers
    # long-running servers that don't restart for weeks.
    _scheduler.add_job(
        _run_staging_cleanup,
        'interval',
        hours=24,
        id=_STAGING_CLEANUP_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # R5-4: change_log heartbeat — keeps the seq advancing during idle
    # periods so a server restart can resume cleanly. Cheap (one INSERT
    # every 5 minutes); silently no-op if change_log persistence is off.
    _scheduler.add_job(
        _run_change_log_heartbeat,
        'interval',
        minutes=5,
        id=_CHANGE_LOG_HEARTBEAT_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # Database optimize job — runs weekly (PRAGMA optimize)
    _scheduler.add_job(
        _run_db_optimize,
        'interval',
        hours=168,  # 7 days
        id=_OPTIMIZE_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # F-004: daily history log cleanup — moved from main._daily_reset()
    # to avoid freezing the UI thread on large DELETE operations.
    _scheduler.add_job(
        _run_history_cleanup,
        'interval',
        hours=24,
        id=_HISTORY_CLEANUP_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # Patch 1 (#20): daily purge of soft-deleted rows past the 30-day
    # retention window. Runs alongside history cleanup so both GC tasks
    # share the same hourly cadence window.
    _scheduler.add_job(
        _run_purge_deletions,
        'interval',
        hours=24,
        id=_PURGE_DELETIONS_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # error.md #28: daily disk-usage probe. Fires a DB_HEALTH_DEGRADED
    # event when the DB volume drops below the configured free-space
    # thresholds so the tray icon / UI banner can alert the operator
    # BEFORE an out-of-space write corrupts the WAL.
    _scheduler.add_job(
        _run_disk_usage_check,
        'interval',
        hours=24,
        id=_DISK_USAGE_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # Batch 03 / Snake.md 6.3: midnight reset cron trigger.
    # Fires at 00:05 local (5-minute grace so midnight-adjacent writes
    # land cleanly before the reset) and publishes MIDNIGHT_RESET_REQUESTED
    # which the main thread handles via the event bus. 24h misfire grace
    # ensures a missed run (suspended laptop) still fires once on wake.
    # CLI-15 FIX (2026-04-17): explicitly pass the current local timezone
    # so the cron trigger fires at local-wall-clock 00:05 REGARDLESS of
    # future TZ changes. APScheduler's default pins the scheduler-level
    # timezone at construction time, so a laptop that moves zones after
    # the scheduler started would silently fire at the old zone's 00:05.
    try:
        from tzlocal import get_localzone as _get_localzone
        _midnight_tz = _get_localzone()
    except Exception:
        _midnight_tz = None  # APScheduler will fall back to its default
    _scheduler.add_job(
        _request_midnight_reset,
        CronTrigger(hour=0, minute=5, timezone=_midnight_tz) if _midnight_tz
            else CronTrigger(hour=0, minute=5),
        id=_MIDNIGHT_RESET_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=86400,
    )

    _scheduler.start()
    logger.info('start: scheduling started — interval: %d minutes', interval)
    
    # Check NOTIFY_STARTUP and run a forced cycle shortly after startup if enabled
    # We add a 5-second delay to ensure the UI mainloop has fully started and can display popups
    if settings_db.get_bool(NotificationKeys.NOTIFY_STARTUP):
        # Batch 07 / Snake.md 6.10: per-day dedup. A user who
        # relaunches the app ten times in one day previously got the
        # startup notification ten times; now it fires at most once
        # per calendar day regardless of restart frequency. The
        # underlying ``run_protected_cycle`` still runs — only the
        # "startup one-shot cycle" is gated.
        from datetime import date as _date
        today_iso = _date.today().isoformat()
        try:
            last_fired = settings_db.get(SystemKeys.NOTIFY_STARTUP_LAST_FIRED) or ''
        except Exception:
            last_fired = ''
        if last_fired == today_iso:
            logger.info(
                'start: NOTIFY_STARTUP already fired today (%s) — '
                'skipping the one-shot cycle', today_iso,
            )
        else:
            logger.info('start: NOTIFY_STARTUP is enabled — queuing immediate check cycle')
            from datetime import datetime, timedelta
            _scheduler.add_job(
                run_protected_cycle,
                'date',
                run_date=datetime.now() + timedelta(seconds=5),
                id=_JOB_ID + '_startup',
                replace_existing=True,
            )
            # Latch the date NOW — before the job fires — so even if
            # the app crashes after the latch but before the one-shot
            # runs, the next restart today won't re-queue it.
            try:
                settings_db.upsert(SystemKeys.NOTIFY_STARTUP_LAST_FIRED, today_iso)
            except Exception as exc:
                logger.warning(
                    'start: could not persist NOTIFY_STARTUP_LAST_FIRED: %s', exc,
                )


_SHUTDOWN_TIMEOUT_SECONDS: int = 10
"""Maximum seconds to wait for the current job to finish on shutdown.

wait=True ensures the running cycle completes its DB writes before
database.close_all() is called. The timeout prevents an indefinitely
hung job from blocking the shutdown sequence — after the timeout,
the process continues closing (daemon=True on the scheduler thread
guarantees the job thread is killed when the process exits).
"""


def stop() -> None:
    """Stop the scheduler — called when the application closes.

    Uses a background thread + join(timeout) to bound the wait time.
    If the job does not finish within _SHUTDOWN_TIMEOUT_SECONDS, shutdown
    proceeds anyway — the daemon scheduler thread is then killed by the OS
    when the process exits, so no data corruption occurs (WAL protects the DB).
    """
    global _initialized, _scheduler, _notification_queue

    if _scheduler is not None and _scheduler.running:
        import threading as _threading

        def _do_shutdown():
            _scheduler.shutdown(wait=True)

        t = _threading.Thread(target=_do_shutdown, daemon=True, name='scheduler-shutdown')
        t.start()
        t.join(timeout=_SHUTDOWN_TIMEOUT_SECONDS)
        if t.is_alive():
            logger.warning(
                'stop: scheduler did not finish within %ds — proceeding with shutdown',
                _SHUTDOWN_TIMEOUT_SECONDS,
            )
        else:
            logger.info('stop: scheduler stopped')

    event_bus.unsubscribe(Events.SCHEDULER_INTERVAL_CHANGED, _on_interval_changed)

    _initialized = False
    _scheduler = None
    _notification_queue = None
    # Reset allows clean re-initialization if needed (e.g., after restart)
