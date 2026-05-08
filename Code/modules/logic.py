"""
modules/logic.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Determine which cases deserve notification and deliver them to notification_queue.

The "heart" of the monitoring system — gathers data from DB + settings from settings
and applies check logic and delivers the result to Queue.

Does not know about scheduling (scheduler.py).
Does not know about display (notifier.py).
Can be called from terminal without scheduler:
    import queue
    from modules import logic
    q = queue.Queue()
    logic.run_check_cycle(q)

Data flow:
    cases_db ──┐
               ├──► logic.py ──► notification_queue ──► main.py ──► notifier.py
    settings_db ┘                                        (main thread)

⚠️ Most important ordering rule in this file:
    DB first ← then Queue always.
    With the dead-letter mechanism (F-01 / G-1), the worst case is now
    "delayed by one cycle" rather than "permanently missing", because any
    case whose mark/queue path fails is pushed to a dead-letter set and
    re-attempted on the next cycle (and cleared at midnight reset).
    A double notification is still impossible: dead-letter cases are
    de-duplicated against the main candidate loop via added_ids (H-2).
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from datetime import date

from modules import cases_db, settings_db
from utils.deadline_status import DeadlineStatus
from utils.exceptions import DatabaseError, ImportValidationError
from utils.write_lock import write_lock  # Step 10 / F-9
from utils.setting_keys import (
    DEAD_LETTER_MAX,
    DEFAULT_ALERT_THRESHOLD_DAYS,
    DEFAULT_DANGER_THRESHOLD_DAYS,
    NotificationKeys,
)

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Threshold cache — avoids 3 DB reads per scheduler cycle
# Refreshed automatically on SETTINGS_CHANGED (subscribe_cache_refresh).
# ──────────────────────────────────────────────────────────────────────────────
_cached_thresholds: dict | None = None
_cached_thresholds_generation: int | None = None
_thresholds_lock = threading.RLock()

# L-4: throttle the fallback DB-direct read path when the threshold
# refresh fails. Without this, every reader (UI table refresh,
# scheduler tick, _build_enriched_cases on every fetch) hammers the
# settings DB on every call after a single transient failure. We
# remember the last failure timestamp and skip retrying within the
# back-off window.
_last_refresh_failed_at: float = 0.0
_REFRESH_RETRY_BACKOFF_SECONDS: float = 30.0
_THRESHOLD_SNAPSHOT_MAX_ATTEMPTS: int = 3
_last_stale_generation_warned: tuple[int | None, int] | None = None

# HI-2: keys whose writes must invalidate the threshold cache. Kept in sync
# with the keys read by _refresh_thresholds_cache.
_THRESHOLD_KEYS: frozenset[str] = frozenset({
    NotificationKeys.ALERT_THRESHOLD,
    NotificationKeys.DANGER_THRESHOLD,
    NotificationKeys.NOTIFY_EXPIRED,
    NotificationKeys.REPEAT_NOTIFICATIONS,
})

# F-01: Dead-letter set for cases whose mark/unmark/queue path failed.
# Holds case IDs that DB believes were notified (notified_today=1) but the
# user never actually saw because both queue.put_nowait AND the rollback
# unmark_notified_batch raised. Without retry these cases would be silently
# lost until midnight reset. Each cycle attempts to re-deliver them first.
_dead_letter: set[int] = set()
_dead_letter_lock = threading.Lock()
# LGC-01 FIX (2026-04-17): serialise the persist (DB-write) side of the
# dead-letter pipeline so two threads running ``_dead_letter_persist_add``
# at the same time can't have their INSERT OR IGNOREs interleave against
# the SQLite connection, and so a persist running from one thread
# doesn't race against ``_dead_letter_persist_remove`` on another. The
# in-memory ``_dead_letter_lock`` covers the set but releases BEFORE the
# DB write happens (to keep the hot in-memory path fast), so previously
# the DB was reachable from two callers simultaneously. This lock is
# intentionally separate from ``_dead_letter_lock`` to avoid widening
# the in-memory critical section with disk I/O.
_dead_letter_persist_lock = threading.Lock()
# LO-1: bound is centralized in utils.setting_keys.DEAD_LETTER_MAX so
# every chunked / bounded structure across the project shares one
# definition. The local alias keeps the historical name in the rest
# of this file's diagnostic strings unchanged.
_DEAD_LETTER_MAX = DEAD_LETTER_MAX
# Batch 07 / Snake.md 6.6: the in-memory set is mirrored to a DB
# table so a process restart does NOT lose the retry queue. The
# ``_dead_letter_hydrated`` latch prevents duplicate hydrations if
# ``_dead_letter_hydrate_from_db`` is called more than once by mistake
# (idempotent; the DB is still authoritative).
_dead_letter_hydrated: bool = False


def _dead_letter_persist_add(case_ids) -> None:
    """Best-effort write of new dead-letter ids to the DB.

    Never raises — a DB failure here must not abort the scheduler
    cycle. The in-memory set is authoritative for the current
    process; persistence is a best-effort safety net for restart.

    LGC-01 FIX (2026-04-17): hold ``_dead_letter_persist_lock`` for the
    duration of the DB write so a concurrent caller (another cycle's
    retry path, or a failure from a parallel ``_should_notify``) cannot
    interleave its own INSERT-then-commit against the same connection.
    The in-memory set is updated by the caller *before* this runs, and
    is protected by its own lock — the fast-path reader never waits on
    the DB write.
    """
    if not case_ids:
        return
    with _dead_letter_persist_lock:
        try:
            from modules import database
            conn = database.get_connection()
            conn.executemany(
                'INSERT OR IGNORE INTO notification_dead_letter (case_id) '
                'VALUES (?)',
                [(int(cid),) for cid in case_ids],
            )
            conn.commit()
        except Exception as exc:
            logger.debug('logic: dead-letter persist failed: %s', exc)


def _dead_letter_persist_clear() -> None:
    """Best-effort wipe of the persisted dead-letter rows.

    LGC-01 FIX (2026-04-17): shares the persist-lock so a concurrent
    add does not land rows during the clear's one-shot DELETE → commit.
    """
    with _dead_letter_persist_lock:
        try:
            from modules import database
            conn = database.get_connection()
            conn.execute('DELETE FROM notification_dead_letter')
            conn.commit()
        except Exception as exc:
            logger.debug('logic: dead-letter persist clear failed: %s', exc)


def _dead_letter_persist_remove(case_ids) -> None:
    """CLI-06 FIX (2026-04-17): remove ONLY the delivered ids from the
    persisted dead-letter table.

    Replaces the previous drain-then-clear pattern which wiped the
    persisted set BEFORE delivery had been confirmed. Under the old
    code, a crash between clear and re-persist (cases_db raise → add
    back → SIGTERM) lost the entire retry queue forever. The new
    pattern only removes ids whose delivery was confirmed by a
    successful ``cases_db.mark_notified_batch`` commit.

    Silent on failure — DB-level retries handle transient errors, and
    a surviving persisted row just means the id will be retried on
    next cycle (harmless duplicate).
    """
    if not case_ids:
        return
    # LGC-01 FIX (2026-04-17): persist-lock covers remove too so an
    # add ↔ remove interleave cannot land two overlapping transactions.
    with _dead_letter_persist_lock:
        try:
            from modules import database
            conn = database.get_connection()
            ids_list = list({int(cid) for cid in case_ids})
            chunk_size = 900  # SQLite variable limit guard
            for i in range(0, len(ids_list), chunk_size):
                batch = ids_list[i:i + chunk_size]
                placeholders = ','.join('?' for _ in batch)
                conn.execute(
                    f'DELETE FROM notification_dead_letter '
                    f'WHERE case_id IN ({placeholders})',
                    batch,
                )
            conn.commit()
        except Exception as exc:
            logger.debug('logic: dead-letter persist remove failed: %s', exc)


def _dead_letter_hydrate_from_db() -> None:
    """Load persisted dead-letter ids into the in-memory set.

    Called once at startup by ``subscribe_cache_refresh`` (which is
    wired from ``main._setup_services`` / ``server.launcher``). Safe
    to call multiple times — later calls are no-ops.
    """
    global _dead_letter_hydrated  # noqa: PLW0603
    with _dead_letter_lock:
        if _dead_letter_hydrated:
            return
        _dead_letter_hydrated = True
    try:
        from modules import database
        conn = database.get_connection()
        rows = conn.execute(
            'SELECT case_id FROM notification_dead_letter '
            'ORDER BY added_at'
        ).fetchall()
    except Exception as exc:
        logger.debug('logic: dead-letter hydrate failed: %s', exc)
        return
    ids = [int(r[0]) for r in rows]
    if not ids:
        return
    with _dead_letter_lock:
        remaining = _DEAD_LETTER_MAX - len(_dead_letter)
        if remaining > 0:
            _dead_letter.update(ids[:remaining])
    logger.info(
        'logic: dead-letter hydrated %d id(s) from DB', min(len(ids), _DEAD_LETTER_MAX),
    )


def _dead_letter_add(case_ids) -> None:
    """Add ``case_ids`` to the dead-letter set, filling remaining capacity.

    Previously this function dropped the *entire* incoming batch when the
    set was at or near capacity. That defeated the dead-letter mechanism
    in exactly the situation it was designed for: a backlog of failed
    notifications. We now insert as many IDs as fit and only log the true
    overflow (HI-3).

    Batch 07 / Snake.md 6.6: also persisted to the DB so a restart
    resumes the retry queue instead of silently losing it.
    """
    incoming = list(case_ids)
    if not incoming:
        return
    with _dead_letter_lock:
        remaining = _DEAD_LETTER_MAX - len(_dead_letter)
        if remaining <= 0:
            logger.error(
                'logic: dead-letter set is full (%d) — dropping %d cases',
                _DEAD_LETTER_MAX, len(incoming),
            )
            return
        if len(incoming) > remaining:
            dropped = len(incoming) - remaining
            logger.error(
                'logic: dead-letter near capacity — keeping %d/%d cases, '
                'dropping %d (set max=%d)',
                remaining, len(incoming), dropped, _DEAD_LETTER_MAX,
            )
            incoming = incoming[:remaining]
        _dead_letter.update(incoming)
    # Persist outside the lock — DB write is serialised by write_lock
    # higher up; we just don't want to block the in-memory mutation
    # path on IO.
    _dead_letter_persist_add(incoming)


def _dead_letter_drain() -> set[int]:
    """CLI-06 FIX (2026-04-17): drain the in-memory set but LEAVE the
    persisted copy intact.

    Previously this method cleared both memory and disk; if delivery
    then failed (DatabaseError from mark_notified_batch) and the
    process died before ``_dead_letter_add`` could re-persist, the ids
    were lost forever. Now we only clear in-memory; the caller is
    responsible for calling ``_dead_letter_persist_remove(confirmed_ids)``
    AFTER the commit succeeds, or leaving the persisted rows alone on
    failure so the next cycle's hydrate picks them up.
    """
    with _dead_letter_lock:
        ids = set(_dead_letter)
        _dead_letter.clear()
    return ids


def reset_dead_letter() -> None:
    """Clear the dead-letter set (called from atomic daily reset)."""
    with _dead_letter_lock:
        _dead_letter.clear()
    _dead_letter_persist_clear()


def subscribe_cache_refresh() -> None:
    """Wire the threshold cache to settings updates — call once from main.py.

    Two channels:
        1. settings_db post-write hook (synchronous, in-process). This is
           the authoritative path: the cache is invalidated *before*
           settings_db.set_value/set_many returns control, so any reader
           on any thread sees fresh values immediately (HI-2).
        2. event_bus SETTINGS_CHANGED (queued via QTimer.singleShot).
           Kept as a defensive secondary refresh in case a future caller
           writes settings through some path that bypasses settings_db
           (e.g. direct DB edit followed by a manual publish).

    Contract clarification (2026-04-23):
        The hook/event paths are accelerators, not the only correctness
        boundary. ``_get_thresholds()`` also compares the cached snapshot's
        settings generation against ``settings_db.get_generation()`` and
        self-heals on mismatch. Any future long-lived settings-derived cache
        in this process should follow the same pattern: generation check for
        correctness, hook/event for latency.
    """
    settings_db.register_post_write_hook(_on_settings_written)
    from utils import event_bus
    from utils.setting_keys import Events
    event_bus.subscribe(Events.SETTINGS_CHANGED, _on_settings_changed)
    # Batch 07 / Snake.md 6.6: pull any dead-letter ids persisted by a
    # previous process back into the in-memory set. Safe to call here
    # because ``subscribe_cache_refresh`` runs once at startup after
    # ``database.initialize`` so the table is guaranteed to exist.
    _dead_letter_hydrate_from_db()


def _on_settings_written(keys: set[str]) -> None:
    """Synchronous post-write hook from settings_db (HI-2).

    Refresh the threshold cache only when one of the threshold keys was
    actually written — avoids unnecessary refreshes for unrelated settings
    (colors, UI prefs, etc.) on every save.
    """
    if keys & _THRESHOLD_KEYS:
        _refresh_thresholds_cache()


def _on_settings_changed(_=None) -> None:
    _refresh_thresholds_cache()


def _read_thresholds_snapshot() -> tuple[dict[str, object], int]:
    """Capture a stable settings snapshot for the threshold cache.

    ``settings_db.get_generation()`` is the authoritative monotonic signal
    that some settings write committed. A cache that stores settings-derived
    state beyond the current call is only safe if the generation observed
    during capture matches the generation when the read completes.

    We retry a few times because a concurrent settings save/reset can land in
    the middle of the four individual getter calls below. If the generation
    keeps changing across every attempt, treat that as an unstable snapshot
    and let the caller log/fallback instead of caching a split-brain mix.
    """
    last_before: int | None = None
    last_after: int | None = None
    for attempt in range(1, _THRESHOLD_SNAPSHOT_MAX_ATTEMPTS + 1):
        gen_before = settings_db.get_generation()
        thresholds = {
            'alert':          settings_db.get_int(NotificationKeys.ALERT_THRESHOLD),
            'danger':         settings_db.get_int(NotificationKeys.DANGER_THRESHOLD),
            'notify_expired': settings_db.get_bool(NotificationKeys.NOTIFY_EXPIRED),
            'repeat_notifications': settings_db.get_bool(NotificationKeys.REPEAT_NOTIFICATIONS),
        }
        gen_after = settings_db.get_generation()
        if gen_before == gen_after:
            return thresholds, gen_after
        last_before = gen_before
        last_after = gen_after
        logger.debug(
            'logic: threshold snapshot changed mid-read (%s -> %s), '
            'retrying (%d/%d)',
            gen_before,
            gen_after,
            attempt,
            _THRESHOLD_SNAPSHOT_MAX_ATTEMPTS,
        )
    raise RuntimeError(
        'logic: could not capture a stable threshold snapshot '
        f'after {_THRESHOLD_SNAPSHOT_MAX_ATTEMPTS} attempts '
        f'(last {last_before} -> {last_after})'
    )


def _refresh_thresholds_cache() -> None:
    global _cached_thresholds
    global _cached_thresholds_generation
    global _last_refresh_failed_at
    global _last_stale_generation_warned
    try:
        thresholds, generation = _read_thresholds_snapshot()
        # L-2 fix: validate the pair ONCE at refresh time (i.e. once per
        # settings change) instead of on every ``classify()`` call. The
        # previous design fired a per-classify warning de-duped through
        # a module-level set in deadline_status.py that grew without
        # bound and never cleared after the user fixed the config —
        # which meant a corrected misconfiguration could never produce
        # a fresh warning. Logging here makes the warning observable
        # exactly once per change, in the right place.
        _danger = thresholds['danger']
        _alert = thresholds['alert']
        if _danger < 0 or _alert < 0 or _danger >= _alert:
            logger.warning(
                'logic: invalid threshold config (danger=%d, alert=%d) — '
                'classify() will clamp at runtime so DANGER stays reachable. '
                'Please correct the notification thresholds in Settings.',
                _danger, _alert,
            )
        with _thresholds_lock:
            _cached_thresholds = thresholds
            _cached_thresholds_generation = generation
            _last_refresh_failed_at = 0.0  # clear back-off after success
            _last_stale_generation_warned = None
        logger.debug(
            'logic: thresholds refreshed at generation %s — %s',
            generation,
            _cached_thresholds,
        )
    except Exception:
        # HI-1 sibling: include traceback so a settings DB hiccup that
        # leaves the cache stale is debuggable, not just a one-line warning.
        with _thresholds_lock:
            _last_refresh_failed_at = time.monotonic()
        logger.warning(
            'logic: failed to refresh threshold cache — keeping old values',
            exc_info=True,
        )


# ──────────────────────────────────────────────────────────────────────────────
# Internal helper functions
# ──────────────────────────────────────────────────────────────────────────────

def _get_thresholds() -> dict:
    """Return cached thresholds, populating the cache on first call.

    Uses a module-level cache refreshed on SETTINGS_CHANGED to avoid
    3 DB reads per scheduler cycle. Falls back to DB read if cache is empty.

    L-4: a single failed refresh used to make every subsequent reader
    hammer the settings DB on the fallback path. We now throttle the
    refresh attempts via ``_last_refresh_failed_at`` so a transient DB
    hiccup costs at most one attempt per ``_REFRESH_RETRY_BACKOFF_SECONDS``
    window. The hardcoded defaults from setting_keys (ME-3) remain the
    last-resort safety net.
    """
    global _last_stale_generation_warned
    with _thresholds_lock:
        cached_thresholds = (
            dict(_cached_thresholds) if _cached_thresholds is not None else None
        )
        cached_generation = _cached_thresholds_generation
        last_warned = _last_stale_generation_warned
        if cached_thresholds is not None:
            current_generation = settings_db.get_generation()
            if cached_generation == current_generation:
                return cached_thresholds
            if last_warned != (cached_generation, current_generation):
                logger.warning(
                    'logic: threshold cache generation mismatch '
                    '(cached=%s, current=%s) — forcing refresh',
                    cached_generation,
                    current_generation,
                )
                _last_stale_generation_warned = (
                    cached_generation,
                    current_generation,
                )
        backed_off = (
            _last_refresh_failed_at > 0
            and (time.monotonic() - _last_refresh_failed_at)
                < _REFRESH_RETRY_BACKOFF_SECONDS
        )

    if cached_thresholds is not None or not backed_off:
        # Either first call ever, or enough time has passed since the
        # last failed refresh to retry the DB read, or the cached
        # snapshot's generation drifted and we need to self-heal.
        _refresh_thresholds_cache()
        with _thresholds_lock:
            if _cached_thresholds is not None:
                return dict(_cached_thresholds)

    # Extreme fallback: refresh failed AND we're inside the back-off
    # window. Build the dict from the centralized defaults so a stale
    # cache or a degraded settings DB cannot strand callers without a
    # workable threshold pair.
    return {
        'alert':          DEFAULT_ALERT_THRESHOLD_DAYS,
        'danger':         DEFAULT_DANGER_THRESHOLD_DAYS,
        'notify_expired': True,
        'repeat_notifications': False,
    }


def threshold_cache_health() -> dict[str, int | bool | None]:
    """Return an observation-only health snapshot for the threshold cache.

    This helper intentionally does NOT refresh the cache. It exists for
    scheduler / health-check observability so we can detect a stale
    generation even before a caller reaches ``_get_thresholds()``.

    Returned fields:
        has_cache:     whether any threshold snapshot is currently cached
        cached_gen:    generation attached to the cached snapshot
        current_gen:   latest committed settings generation
        is_stale:      True when the cached snapshot generation drifted
        age:           ``current_gen - cached_gen`` (or None when no cache)
    """
    with _thresholds_lock:
        has_cache = _cached_thresholds is not None
        cached_generation = _cached_thresholds_generation if has_cache else None

    current_generation = settings_db.get_generation()
    is_stale = (
        has_cache
        and cached_generation is not None
        and cached_generation != current_generation
    )
    age = None
    if has_cache and cached_generation is not None:
        age = max(current_generation - cached_generation, 0)
    return {
        'has_cache': has_cache,
        'cached_gen': cached_generation,
        'current_gen': current_generation,
        'is_stale': is_stale,
        'age': age,
    }


def _should_notify(deadline_status: DeadlineStatus, thresholds: dict) -> bool:
    """Should this case receive a notification based on its deadline status?

    Relies on deadline_status pre-computed in get_all_with_status()
    via classify() — single source of truth, no recalculation.

    Decision table:
        EXPIRED  → thresholds['notify_expired'] (can be disabled)
        DANGER   → True always
        WARNING  → True always
        SAFE     → False always
        NA       → False always

    ════════════════════════════════════════════════════════════════════
    DESIGN DECISION (audit 2026-04-19, F-09-withdrawn) — read before
    "fixing" the EXPIRED branch:
    ════════════════════════════════════════════════════════════════════
    EXPIRED has NO upper bound BY DESIGN. A case expired N days ago
    (whether N=1 or N=365) fires a daily notification as long as:
      * notify_expired toggle is ON, AND
      * the case status is still ``is_monitored=1`` (e.g. "Ongoing").

    The notification stream stops ONLY when the user takes one of three
    explicit actions:
      1. Updates ``exp_date`` (renewal) → days_remaining becomes
         positive → SAFE → silent.
      2. Changes the case status to one with ``is_monitored=0``
         (Closed / Abandoned) → filter 3 in
         ``logic._run_cycle_locked`` excludes the case.
      3. Disables the ``Notify for expired cases`` toggle → every
         EXPIRED case goes silent (blunt instrument; rare).

    This is the user-facing contract for a legal-deadline tracker:
    "nag every day until I act." Silencing expired cases after N days
    via a "grace window" was specifically PROPOSED and REJECTED in the
    2026-04-19 audit because it would let a forgotten case slip
    silently — the exact failure mode the application exists to prevent.
    See GOOD.md for the full deliberation.
    ════════════════════════════════════════════════════════════════════

    Args:
        deadline_status: Case status from DeadlineStatus enum.
        thresholds: dict from _get_thresholds() containing notify_expired.

    Returns:
        True if the user should be notified about this case.
    """
    if deadline_status == DeadlineStatus.EXPIRED:
        return thresholds['notify_expired']

    if deadline_status in (DeadlineStatus.DANGER, DeadlineStatus.WARNING):
        return True

    if deadline_status in (DeadlineStatus.SAFE, DeadlineStatus.NA):
        return False

    # L-5 fix: any value outside the known DeadlineStatus enum is a
    # programming bug — most likely an enum value was added without
    # extending this dispatch. Falling through to ``return False``
    # silently was unsafe because the missing branch would suppress
    # notifications without any signal. Logging at ERROR level surfaces
    # the bug without altering the fail-safe default.
    logger.error(
        '_should_notify: unknown DeadlineStatus value %r — '
        'treating as SAFE (no notification). This indicates a code '
        'bug or schema drift; check the DeadlineStatus enum.',
        deadline_status,
    )
    return False


# ──────────────────────────────────────────────────────────────────────────────
# Public functions
# ──────────────────────────────────────────────────────────────────────────────

def get_cases_to_notify(
    notification_queue: queue.Queue,  # type: ignore[type-arg]
    *,
    cases_fetcher=None,       # Callable[[], list] | None
    thresholds_fetcher=None,  # Callable[[], dict] | None
) -> None:
    """Determine cases due for notification and deliver them to Queue.

    Steps:
    1. Fetch all cases with their statuses from cases_db.get_all_with_status().
    2. Fetch thresholds once from settings_db.
    3. Filter for each case:
       - Skip notified_today=1 (already notified today).
       - Skip deadline_is_na=1 (no deadline).
       - Skip is_monitored=0 (status does not need monitoring — e.g. CLOSED).
    4. Check _should_notify() for each candidate case.
    5. If no candidates → return without touching DB or Queue.
    6. DB first: cases_db.mark_notified_batch() to record notified_today=1.
    7. Queue second: put_nowait(candidates) — if full → warning only.

    ⚠️ DB before Queue order is intentional:
        Guarantees no double notification even if Queue is full or put fails.
        Worst case = missing one notification (acceptable).
        The reverse = double notification (unacceptable).

    Args:
        notification_queue: Queue read by main.py via check_queue().
                            The full list is placed as a single item — not one item per case.
        cases_fetcher: Optional callable returning list of case dicts.
                       Defaults to cases_db.get_all_with_status.
                       Inject a mock in tests to avoid requiring a real DB.
        thresholds_fetcher: Optional callable returning thresholds dict.
                            Defaults to _get_thresholds (reads from settings_db).
                            Inject a mock in tests for threshold isolation.
    """
    _fetch_cases = cases_fetcher or cases_db.get_all_with_status
    _fetch_thresholds = thresholds_fetcher or _get_thresholds

    # C-2 / A-3: serialize against atomic_reset_notified() so a cycle that
    # straddles midnight cannot lose marks or apply them on the new day.
    #
    # F-001 fix: lock-ordering contract from utils/write_lock.py is
    #     write_lock → cases_db._cycle_lock → ...
    # so write_lock MUST be acquired BEFORE cycle_lock. The previous
    # ordering (cycle_lock outside, write_lock inside the inner mark/
    # unmark calls) was the inverse and could deadlock against
    # main._daily_reset which already holds write_lock then enters
    # atomic_reset_notified (which itself acquires cycle_lock).
    with write_lock:
        with cases_db.acquire_cycle_lock():
            _run_cycle_locked(notification_queue, _fetch_cases, _fetch_thresholds)


def _run_cycle_locked(notification_queue, _fetch_cases, _fetch_thresholds) -> None:
    # Snapshot date at cycle start — used to detect midnight crossing (F-03)
    cycle_date = date.today().isoformat()

    # ── Steps 1-2: Fetch data and thresholds ─────────────────────────
    try:
        cases = _fetch_cases()
    except (DatabaseError, ImportValidationError) as exc:
        # Do NOT re-raise: recoverable DB errors should not trip the circuit
        # breaker in scheduler.run_protected_cycle after 5 transient hiccups
        # (CR-05). Skip this cycle — the next scheduled run will retry.
        logger.error(
            'get_cases_to_notify: failed to fetch cases due to error: %s — skipping this cycle',
            exc
        )
        return
    except Exception as exc:
        logger.exception(
            'get_cases_to_notify: unexpected error while fetching cases: %s — skipping this cycle',
            exc
        )
        return
    thresholds = _fetch_thresholds()

    # ── Steps 3-4: Filtering and checking ────────────────────────────
    candidates: list[dict] = []

    repeat_mode = thresholds.get('repeat_notifications', False)

    # F-01 / G-1: re-deliver any dead-lettered cases from a previous cycle.
    # We drain into a SNAPSHOT first so any failure path below can restore
    # the IDs to the dead-letter set — otherwise a transient mark/queue
    # failure on the same cycle would silently lose them again, defeating
    # the whole point of the dead-letter mechanism.
    dead_ids_snapshot: set[int] = _dead_letter_drain()
    # H-2: track which IDs are already in candidates so the main loop below
    # cannot add them a second time. Without this, repeat_mode bypasses the
    # notified_today filter and the dead-letter case would be appended twice
    # to the candidates list (and then mark_notified_batch would receive
    # duplicate IDs, with `len(candidates)` overstating the real count).
    added_ids: set[int] = set()
    if dead_ids_snapshot:
        cases_by_id = {c['id']: c for c in cases if c.get('id') in dead_ids_snapshot}
        for cid in dead_ids_snapshot:
            case = cases_by_id.get(cid)
            if case is not None:
                candidates.append(case)
                added_ids.add(cid)
        logger.warning(
            'logic: re-delivering %d/%d dead-lettered case(s) from previous cycle',
            len(added_ids), len(dead_ids_snapshot),
        )

    for case in cases:
        cid = case.get('id')
        # H-2: skip cases already brought in via the dead-letter restore.
        if cid is not None and cid in added_ids:
            continue

        # Filter 1: already notified today? (skipped when repeat mode is ON)
        if not repeat_mode and case.get('notified_today'):
            continue

        # Filter 2: deadline is N/A?
        if case.get('exp_date_is_na'):
            continue

        # Filter 3: is the status monitored?
        # Cases without a status (is_monitored is None) are treated as monitored.
        # Only explicitly excluded statuses (is_monitored=0) should be skipped.
        is_monitored = case.get('is_monitored')
        if is_monitored is not None and int(is_monitored) == 0:
            continue
        # Main check: does it deserve notification?
        deadline_status = case.get('deadline_status')
        if deadline_status is not None and _should_notify(deadline_status, thresholds):
            candidates.append(case)
            if cid is not None:
                added_ids.add(cid)

    # ── Step 5: No candidates → exit silently ────────────────────────
    if not candidates:
        # L-3 fix: previously the entire dead_ids_snapshot was dropped
        # on this no-op exit with the rationale "the drain already
        # cleared them — desired behavior". That was correct ONLY for
        # IDs whose cases were truly deleted; for IDs whose cases still
        # exist but skipped notification this cycle (filtered out by
        # is_monitored, notified_today, status change, threshold edit
        # mid-cycle, etc.), the dead-letter slot was lost forever
        # without justification. The fix is to distinguish "missing
        # from cases" from "still present but skipped" and re-add only
        # the still-present ones.
        if dead_ids_snapshot:
            # F-006 fix: only re-add dead-letter IDs whose cases STILL
            # QUALIFY for notification (i.e. they would have been in
            # `candidates` if delivery had succeeded). The previous
            # code checked against the full `cases` list, which was too
            # broad — it re-added cases in SAFE status, already-notified
            # cases, etc., filling the bounded dead-letter set with
            # ineligible IDs. Now we re-apply the same qualification
            # filters used in the main loop above.
            qualifying_ids: set[int] = set()
            for c in cases:
                cid = c.get('id')
                if cid is None or cid not in dead_ids_snapshot:
                    continue
                if c.get('exp_date_is_na'):
                    continue
                _im = c.get('is_monitored')
                if _im is not None and int(_im) == 0:
                    continue
                _ds = c.get('deadline_status')
                if _ds is not None and _should_notify(_ds, thresholds):
                    qualifying_ids.add(cid)
            if qualifying_ids:
                _dead_letter_add(qualifying_ids)
                logger.info(
                    'logic: %d dead-letter case(s) restored on no-op cycle '
                    '(case still qualifies for notification); %d dropped '
                    '(deleted or no longer qualifies)',
                    len(qualifying_ids),
                    len(dead_ids_snapshot) - len(qualifying_ids),
                )
        logger.debug('get_cases_to_notify: no cases due for notification in this cycle')
        return

    logger.info(
        'get_cases_to_notify: %d cases due for notification', len(candidates)
    )

    # ── Date freshness guard (F-03) ──────────────────────────────────
    # If the date changed since cycle start (midnight boundary crossed),
    # these candidates are stale — the daily reset will clear notified_today
    # and the next cycle will re-evaluate on the new day.
    if date.today().isoformat() != cycle_date:
        logger.warning(
            'get_cases_to_notify: date changed during cycle '
            '(started %s, now %s) — discarding %d stale candidates',
            cycle_date, date.today().isoformat(), len(candidates),
        )
        # L-3 fix: previously the dead_ids_snapshot was dropped here on
        # the assumption that the midnight reset would clear it anyway.
        # That assumption breaks if the reset has not yet run, or if it
        # fails. Restore the snapshot so the next cycle can retry.
        # ``atomic_reset_notified`` is idempotent against an already-empty
        # set, so re-adding here is safe even if the reset eventually
        # runs and clears them again.
        if dead_ids_snapshot:
            _dead_letter_add(dead_ids_snapshot)
        return

    # ── Step 6: DB first ← then Queue ────────────────────────────────
    # In repeat mode, cases are already notified_today=1 from a previous cycle,
    # so marking them again is a redundant DB write. Skip it.
    #
    # L-6 design note: when ``mark_notified_batch`` raises because one or
    # more case IDs were deleted between the read and the mark (race
    # against an interactive delete from the UI), the WHOLE cycle is
    # rolled back. This is intentional: the all-or-nothing contract is
    # what guarantees no double notification, which is the most important
    # invariant of this module. The cost is at most a single delayed
    # cycle (the next scheduled tick re-fetches and re-tries the
    # remaining cases). A partial-retry path would complicate the rollback
    # and the dead-letter snapshot reasoning without changing the
    # worst-case outcome.
    if not repeat_mode:
        case_ids = [c['id'] for c in candidates]
        # ═══ CROSS-LAYER CONTRACT (F-011, 2026-04-22) ═══
        # This block relies on an EXPLICIT, LOAD-BEARING contract with
        # ``cases_db.mark_notified_batch``:
        #
        #   1. On ANY inability to mark every requested id as a LIVE row
        #      (``deleted_at IS NULL``), mark_notified_batch MUST:
        #        a. roll back the open transaction (no row stays with
        #           notified_today=1), AND
        #        b. raise ``DatabaseError``.
        #   2. A successful return means every id was marked atomically.
        #      There is no "partial success" path.
        #
        # We read this as an EXCEPTION-DRIVEN protocol, not a return-
        # value one, because the handling of a tombstone race is the
        # SAME as the handling of any other write failure (disk full,
        # schema drift, connection loss) — abort the cycle, restore the
        # dead-letter snapshot, emit the mark-failure event. Collapsing
        # all these into ``except DatabaseError`` is what keeps this
        # handler short and correct.
        #
        # ⚠️ DO NOT REFACTOR ``mark_notified_batch`` to return a status
        # code without also updating this block. A silent switch to a
        # return-value API would leave the ``try/except`` swallowing the
        # new signal and cause F-011 to regress as a silent bug: the
        # except block never fires, queue.put_nowait runs, deleted cases
        # get notified. The test suite in
        # ``tests/test_F011_mark_notified_tombstone.py`` pins this
        # contract at both the unit and cross-layer level.
        # ═══════════════════════════════════════════════
        try:
            # F-001 fix: write_lock is now held by the outer
            # ``get_cases_to_notify`` (acquired BEFORE cycle_lock per the
            # documented contract). The inner ``with write_lock:`` was
            # the wrong-order half of the deadlock and is removed; the
            # RLock semantics also meant the inner re-acquire was a no-op
            # for the same thread.
            cases_db.mark_notified_batch(case_ids)
        except DatabaseError as exc:
            # G-5: include the actual IDs (capped to 50) so on-call can
            # identify which cases were affected without grep'ing the DB.
            logger.error(
                'get_cases_to_notify: failed to mark %d cases as notified '
                '(ids[:50]=%s): %s',
                len(case_ids), case_ids[:50], exc,
            )
            # G-1: restore dead-letter snapshot so a transient failure does
            # not silently drop yesterday's recovered notifications.
            if dead_ids_snapshot:
                _dead_letter_add(dead_ids_snapshot)
            _publish_mark_failure(len(candidates), exc)
            return
        except Exception as exc:
            logger.exception(
                'get_cases_to_notify: unexpected error marking %d notifications '
                '(ids[:50]=%s): %s',
                len(case_ids), case_ids[:50], exc,
            )
            if dead_ids_snapshot:
                _dead_letter_add(dead_ids_snapshot)
            _publish_mark_failure(len(candidates), exc)
            return

    # Queue is bounded (CR-03). If full we MUST roll back the marks we just
    # wrote (C-1) — otherwise the cases are silently lost: notified_today=1
    # in DB but the user never saw them and the next cycle will skip them.
    try:
        notification_queue.put_nowait(candidates)
        # ───────────────────────────────────────────────────────────
        # CLI-06 FIX (2026-04-17): delivery confirmed — now and only
        # now is it safe to remove these ids from the persisted
        # dead-letter table. The old code wiped the persisted copy
        # inside _dead_letter_drain BEFORE delivery, so a crash
        # between drain and successful put would lose the entire
        # retry queue. Now the persisted DB is the source of truth
        # until delivery succeeds.
        # ───────────────────────────────────────────────────────────
        if dead_ids_snapshot:
            _dead_letter_persist_remove(dead_ids_snapshot)
    except queue.Full:
        # F-001 fix: ALWAYS restore the dead-letter snapshot on queue.Full,
        # regardless of repeat_mode. The previous code only restored it
        # inside the ``if not repeat_mode`` branch, so a queue-full event
        # in repeat mode silently dropped every dead-lettered case until
        # the next midnight reset — defeating the dead-letter contract.
        #
        # F-25 clarification: in repeat_mode the in-flight ``candidates``
        # themselves are NOT unmarked here — repeat_mode never marked
        # them in the first place, so there is nothing to roll back. They
        # are still re-fetched on the next cycle because the repeat-mode
        # selection path does not gate on ``notified_today``; restoring
        # only the dead-letter snapshot is correct, and the candidates
        # are retried automatically. The previous comment conflated the
        # two cases and made it look like cases were being silently
        # dropped — they are not.
        snapshot_consumed = False
        if not repeat_mode:
            try:
                # F-001 fix: write_lock already held by the outer
                # ``get_cases_to_notify``. Inner re-acquire removed.
                cases_db.unmark_notified_batch([c['id'] for c in candidates])
            except Exception as exc:
                # F-01: rollback failed — DB still says notified_today=1 but
                # the user never saw the notification. Push these IDs to the
                # dead-letter set so the next cycle tries to re-deliver them
                # instead of losing them permanently until midnight reset.
                # Include the original snapshot so nothing is lost.
                merged = {c['id'] for c in candidates} | dead_ids_snapshot
                _dead_letter_add(merged)
                snapshot_consumed = True
                logger.error(
                    'get_cases_to_notify: queue full AND rollback failed — '
                    '%d notifications added to dead-letter for retry: %s',
                    len(candidates), exc,
                )
        else:
            # Batch 07 / Snake.md 6.15: belt-and-braces — also
            # dead-letter the NEW candidates in repeat mode. The
            # pre-batch comment argued that repeat-mode selection is
            # not gated on ``notified_today`` so candidates are
            # "automatically retried next cycle"; that's true only
            # while the scheduler keeps running. If the scheduler
            # stops (CB open, process shutdown mid-modal) between
            # this drop and the next cycle, the candidates are lost
            # silently. Adding them to the dead-letter set costs one
            # set insertion and makes the retry guarantee
            # unconditional — the next successful cycle drains them
            # whether the selection path re-picks them up or not.
            new_ids = {c['id'] for c in candidates}
            merged = new_ids | dead_ids_snapshot
            _dead_letter_add(merged)
            snapshot_consumed = True
        if not snapshot_consumed and dead_ids_snapshot:
            _dead_letter_add(dead_ids_snapshot)
        logger.warning(
            'get_cases_to_notify: notification_queue full (%d candidates dropped) — '
            'main thread may be stalled',
            len(candidates),
        )
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(Events.NOTIFICATION_DROPPED, {
                'count': len(candidates),
                'reason': 'queue_full',
            })
        except Exception:
            # ME-9: event bus may be shutting down. Log at debug to keep
            # the failure visible without flooding production logs.
            logger.debug(
                'get_cases_to_notify: NOTIFICATION_DROPPED publish failed',
                exc_info=True,
            )


def _publish_mark_failure(count: int, exc: Exception) -> None:
    """Publish a mark_notified failure event so the UI can surface it."""
    try:
        from utils import event_bus
        from utils.setting_keys import Events
        event_bus.publish(Events.AUDIT_LOG_FAILURE, {
            'title': 'Notification Marking Failed',
            'message': (
                f'Failed to record {count} notifications as sent. '
                f'They may be re-sent on the next cycle.\n\nError: {exc}'
            ),
        })
    except Exception:
        # ME-9: event bus may be shutting down. Keep at debug so the
        # failure is visible during diagnostics without flooding logs.
        logger.debug(
            '_publish_mark_failure: event bus publish failed',
            exc_info=True,
        )


def run_check_cycle(
    notification_queue: queue.Queue,  # type: ignore[type-arg]
    *,
    cases_fetcher=None,       # Callable[[], list] | None
    thresholds_fetcher=None,  # Callable[[], dict] | None
) -> None:
    """Run a full check cycle — main entry point.

    Called from:
    - scheduler.py (via run_protected_cycle) in scheduler thread.
    - Manually from terminal for testing.

    Wrapper around get_cases_to_notify with clear logging for cycle start and end.
    Future extension point: DB health check, temp file cleanup, etc.

    Args:
        notification_queue: Queue passed to get_cases_to_notify.
        cases_fetcher: Optional callable — injected in tests to avoid a real DB.
        thresholds_fetcher: Optional callable — injected in tests for threshold isolation.
    """
    logger.info('run_check_cycle: starting check cycle')
    get_cases_to_notify(
        notification_queue,
        cases_fetcher=cases_fetcher,
        thresholds_fetcher=thresholds_fetcher,
    )
    logger.info('run_check_cycle: check cycle finished')
