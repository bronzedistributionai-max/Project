"""Log and read the case edit history (Audit Log) from/to history_log.

Every edit on any case is recorded here: who edited, what changed, old value
and new value, when, and the operation type. log() does not raise an exception
on failure — a history log failure does not block the original operation.

Usage:
    history_db.log(case_id, 'deadline', '2026-01-01', '2026-06-01', ChangeType.UPDATE)
    records = history_db.get_by_case(case_id)
    today_records = history_db.get_today()
    all_records = history_db.get_all(limit=500)
"""

import logging
import threading
from contextvars import ContextVar

from modules.database import get_connection

# A.2 / R7-1: per-request user identity propagated from the RPC server
# middleware. When a data-layer write happens via RPC, the FastAPI handler
# sets `current_user` from the X-Caller-User header before dispatch. The
# default 'User' preserves backward compatibility for any path that does
# not run under the RPC server.
current_user: ContextVar[str] = ContextVar('current_user', default='User')

# R4-8: client IP address for audit-trail trust model. Set by the FastAPI
# middleware from request.client.host. None for server-mode local edits
# (audit row stores NULL in history_log.ip_address).
current_ip: ContextVar[str | None] = ContextVar('current_ip', default=None)
from utils.setting_keys import ChangeType, Events, SystemKeys
from modules import settings_db

logger = logging.getLogger(__name__)

# ── Consecutive audit failure tracking ────────────────────────────────────
# When failures exceed _FAILURE_ALERT_THRESHOLD, a warning is surfaced
# via event_bus (AUDIT_LOG_FAILURE event) so the user knows audit logging is broken.
_failure_lock = threading.Lock()
_consecutive_failures: int = 0
_FAILURE_ALERT_THRESHOLD: int = 3
_alert_shown: bool = False  # prevent repeated alerts in the same session

# F-07 follow-up (audit 2026-04-19): track consecutive cleanup_old_records
# skips so a "soft leak" (history table never cleaned because a long-held
# writer keeps tripping the 120s timeout day after day) becomes visible
# instead of staying silent. The counter is reset on every successful
# cleanup. After ``_CLEANUP_SKIP_ALERT_THRESHOLD`` consecutive skips,
# we escalate from a per-skip WARNING to an ERROR + DB_HEALTH_DEGRADED
# event so operators see it in the tray + monitoring stream.
_cleanup_skip_lock = threading.Lock()
_consecutive_cleanup_skips: int = 0
_CLEANUP_SKIP_ALERT_THRESHOLD: int = 3

# Allowed fields for sorting history to prevent SQL injection
VALID_ORDER_FIELDS = {
    'changed_at': 'changed_at',
    'case_id': 'case_id',
    'id': 'id',
    'changed_by': 'changed_by',
    'field_name': 'field_name',
    'change_type': 'change_type'
}


def log(case_id: int | None,
        field_name: str | None,
        old_value: str | None,
        new_value: str | None,
        change_type: str,
        changed_by: str | None = None,
        ip_address: str | None = None,
        *,
        conn=None,
        in_transaction: bool = False) -> None:
    """Records an edit in history_log.

    Does not raise an exception on failure — logs the error in logger only.
    This is intentional: an audit log failure must not prevent saving a case or importing.

    Args:
        case_id: Case identifier (or None for a general record).
        field_name: Name of the edited field (None for INSERT/DELETE).
        old_value: Old value (None for INSERT).
        new_value: New value (None for DELETE).
        change_type: Operation type (ChangeType.UPDATE/INSERT/DELETE/IMPORT).
        changed_by: Who performed the edit (default 'User').
        conn: optional existing connection inside a caller's transaction.
            When supplied with ``in_transaction=True`` the INSERT is
            appended to the caller's BEGIN-IMMEDIATE/COMMIT envelope so
            the audit row lands atomically with the business row. If
            commit/rollback is handled by the caller this function
            neither commits nor rolls back.
        in_transaction: signals the caller owns transaction boundaries
            on ``conn``. Ignored when ``conn`` is None.

    DB-03 FIX (2026-04-17): added transactional mode. Previously every
    ``log()`` call acquired ``write_lock`` + a dedicated connection
    and ``commit()``ed separately, so the audit row was a *sibling*
    commit rather than an atomic companion. Under concurrent writes
    from different callers the per-case history ordering could drift
    from the actual case update ordering (two imports committing in
    the order A→B could log history in order B→A if B's log() beat
    A's log() to ``write_lock``). The new ``conn`` parameter lets a
    caller that's already inside its own transaction keep the audit
    row in the same txn — the only honest way to guarantee "what the
    log says happened is what the DB actually did".

    Issue 005 guidance (2026-04-18) — PREFER the transactional mode
    for every NEW call site that has a business write to join:

        # Inside a caller that owns a BEGIN-IMMEDIATE envelope:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('UPDATE cases SET ...', ...)
        history_db.log(
            case_id, field, old, new, ChangeType.UPDATE,
            conn=conn, in_transaction=True,
        )
        conn.commit()    # single atomic commit, audit + business row

    Use the **legacy** (no-``conn``) mode only when there is no
    enclosing business transaction — for example the case row was
    already committed by a separate helper (``case_service``'s
    ``_log_insert_history`` is the canonical legacy example), or the
    audit entry is purely informational (login-attempt logs, shutdown
    markers) with no business row to roll back. In every other case
    the legacy mode can drift ordering and mask commit failures,
    which is the motivation for DB-03 in the first place.
    """
    global _consecutive_failures, _alert_shown
    if changed_by is None:
        changed_by = current_user.get()
    if ip_address is None:
        ip_address = current_ip.get()

    # DB-03 FIX (2026-04-17): fast path for callers inside their own
    # transaction. No write_lock acquisition (caller already holds
    # it), no commit (caller owns boundaries). Exception still
    # captured and swallowed per the legacy best-effort contract, but
    # we deliberately DO NOT rollback the caller's txn on failure —
    # that's their decision to make.
    if conn is not None and in_transaction:
        try:
            conn.execute(
                'INSERT INTO history_log '
                '(case_id, case_id_snapshot, changed_by, field_name, old_value, '
                ' new_value, change_type, ip_address) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (case_id, case_id, changed_by, field_name, old_value, new_value,
                 change_type, ip_address)
            )
            with _failure_lock:
                _consecutive_failures = 0
                _alert_shown = False
            return
        except Exception:
            logger.error(
                'Failed to log history (in-txn): case_id=%s, field=%s, type=%s',
                case_id, field_name, change_type,
                exc_info=True,
            )
            # Fall through to failure accounting + alert threshold logic.
            conn = None  # sentinel so the outer except sees a None conn

    _owned_conn = None
    # Batch 04 / Snake.md 2.5: writer takes write_lock. RLock is
    # reentrant so the common case (history.log called from cases_db
    # inside its own write_lock block) incurs no extra contention.
    from utils.write_lock import write_lock
    try:
        with write_lock:
            _owned_conn = get_connection()
            # Batch 02 / Snake.md 2.7: ``case_id_snapshot`` is a denormalised
            # copy of case_id that SURVIVES the FK ON DELETE SET NULL
            # cascade fired by purge_old_deletions. Legal-deadline audit
            # trails must remain queryable by case-id after hard-delete.
            _owned_conn.execute(
                'INSERT INTO history_log '
                '(case_id, case_id_snapshot, changed_by, field_name, old_value, '
                ' new_value, change_type, ip_address) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (case_id, case_id, changed_by, field_name, old_value, new_value,
                 change_type, ip_address)
            )
            _owned_conn.commit()
        # Reset failure counter AND alert flag on success (H-06) —
        # without resetting _alert_shown, any future failure after recovery
        # is silently swallowed, losing audit signal in a legal app.
        with _failure_lock:
            _consecutive_failures = 0
            _alert_shown = False
    except Exception:
        if _owned_conn is not None:
            try:
                _owned_conn.rollback()
            except Exception:
                pass
        logger.error(
            'Failed to log history: case_id=%s, field=%s, type=%s',
            case_id, field_name, change_type,
            exc_info=True
        )
        # BUG-06 FIX: latch _alert_shown atomically with the threshold check.
        # Previous code (F-15) released the lock before publish(), allowing
        # two concurrent failures to both observe _alert_shown=False and
        # both publish → duplicate alert dialogs to the user. We now set the
        # latch inside the same lock acquisition as the threshold check,
        # so only one thread is ever elected to publish. On publish failure
        # we roll back the latch so a future successful publish can retry
        # (preserving the F-15 intent).
        with _failure_lock:
            _consecutive_failures += 1
            should_alert = (
                _consecutive_failures >= _FAILURE_ALERT_THRESHOLD
                and not _alert_shown
            )
            if should_alert:
                _alert_shown = True  # latch now, rollback if publish fails
        if should_alert:
            try:
                from utils import event_bus
                event_bus.publish(Events.AUDIT_LOG_FAILURE, {
                    'title': 'Audit Log Error',
                    'message': (
                        'Audit log is failing repeatedly — '
                        'case edit history is not being recorded. '
                        'Please check disk space and database integrity.'
                    ),
                })
            except Exception as exc:
                # Publish failed — rollback the latch so the next failure
                # can attempt to publish again (F-15 intent preserved).
                logger.warning('history_db: AUDIT_LOG_FAILURE publish failed: %s', exc)
                with _failure_lock:
                    _alert_shown = False


def log_batch_delete(
    cases: list[dict],
    changed_by: str | None = None,
    *,
    conn=None,
    in_transaction: bool = False,
) -> None:
    """Log DELETE records for multiple cases.

    Best-effort when called standalone (does not raise). When called from
    inside an existing transaction (``in_transaction=True``, ``conn``
    supplied), audit failures DO raise so the surrounding BEGIN IMMEDIATE
    can roll back both the delete and the audit together.

    Each case dict must have 'id' and may carry the dynamic trademark
    column matching its workspace's ``trademark_name`` essential role.

    Batch 02 / Snake.md 2.7: ``case_id_snapshot`` is written so audit
    rows remain findable after the 30-day purge cascades ``case_id`` to
    NULL.

    Batch 02 / Snake.md 2.8: when ``in_transaction=True`` the caller
    (``cases_db.delete_cases_batch``) is holding its own BEGIN IMMEDIATE.
    We MUST NOT commit here — the caller commits both the soft-delete
    UPDATE and this audit insert together. An insert failure re-raises
    so the whole transaction rolls back; a power loss between business
    commit and audit commit is no longer possible.

    F-008: the audit-trail entry resolves the trademark column PER ROW
    from each case's own ``scope`` value so renamed workspaces still
    record a recognisable old_value.

    Args:
        cases: List of case dicts to log deletion for.
        changed_by: Who performed the deletion.
        conn: Optional caller connection to share a transaction. When
            omitted the function opens its own connection and commits.
        in_transaction: If True, the caller is managing the transaction
            and commit is skipped. Requires ``conn`` to be supplied.
    """
    if not cases:
        return
    if changed_by is None:
        changed_by = current_user.get()
    owns_conn = conn is None
    # Batch 04 / Snake.md 2.5: when we own the connection we take
    # write_lock. When the caller supplied a connection + in_transaction,
    # the caller already holds write_lock (see cases_db.delete_cases_batch).
    if owns_conn:
        from utils.write_lock import write_lock
        _lock_ctx = write_lock
    else:
        # Reentrant no-op context manager — RLock would also work but
        # this avoids double-acquire overhead in the hot path.
        from contextlib import nullcontext
        _lock_ctx = nullcontext()
    try:
        with _lock_ctx:
            from modules import column_meta_db
            # Cache trademark column per scope so we don't pay the lookup
            # cost for every row in a large bulk delete.
            _tm_by_scope: dict[str | None, str] = {}

            def _tm_for(row_scope: str | None) -> str:
                cached = _tm_by_scope.get(row_scope)
                if cached is not None:
                    return cached
                try:
                    cached = column_meta_db.get_column_for_role_safe(
                        'trademark_name', scope=row_scope,
                    )
                except Exception:
                    cached = 'mark_text'
                _tm_by_scope[row_scope] = cached
                return cached

            if owns_conn:
                conn = get_connection()
            conn.executemany(
                'INSERT INTO history_log '
                '(case_id, case_id_snapshot, changed_by, field_name, old_value, '
                ' new_value, change_type) '
                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                [
                    (c['id'], c['id'], changed_by, None,
                     (c.get(_tm_for(c.get('scope'))) or c.get('mark_text')
                      or f"#{c['id']}"),
                     None, ChangeType.DELETE)
                    for c in cases
                ],
            )
            if owns_conn and not in_transaction:
                conn.commit()
            # Reset failure counter AND alert flag on success (same as log(), H-06)
            global _consecutive_failures, _alert_shown
            with _failure_lock:
                _consecutive_failures = 0
                _alert_shown = False
    except Exception:
        if in_transaction:
            # Caller controls the transaction — propagate so they can
            # roll back both the business write and the audit together.
            logger.error(
                'log_batch_delete: in-transaction failure for %d cases — '
                'propagating so the caller can roll back',
                len(cases), exc_info=True,
            )
            raise
        if conn is not None and owns_conn:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.error(
            'log_batch_delete: failed for %d cases', len(cases), exc_info=True
        )


def get_by_case(case_id: int) -> list[dict]:
    """Returns all edit records for a single case, newest first.

    Batch 02 / Snake.md 2.7: also matches on ``case_id_snapshot`` so
    audit rows whose ``case_id`` was NULLed by the 30-day purge cascade
    remain findable. Without this, the contract "audit every change to
    case #42 forever" silently breaks at the purge mark.

    Args:
        case_id: Case identifier.

    Returns:
        List of dicts, or empty list.
    """
    conn = get_connection()
    rows = conn.execute(
        'SELECT * FROM history_log '
        'WHERE case_id = ? OR case_id_snapshot = ? '
        'ORDER BY changed_at DESC',
        (case_id, case_id),
    ).fetchall()
    return [dict(row) for row in rows]


def get_today() -> list[dict]:
    """Returns all records for today, ordered from newest to oldest.

    Converts local midnight boundaries to UTC for comparison against
    UTC-stored changed_at timestamps.

    Returns:
        List of dicts, or empty list.
    """
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM history_log "
        "WHERE changed_at >= datetime('now', 'localtime', 'start of day', 'utc') "
        "  AND changed_at <  datetime('now', 'localtime', '+1 day', 'start of day', 'utc') "
        "ORDER BY changed_at DESC"
    ).fetchall()
    return [dict(row) for row in rows]


def log_notification(case_id: int, action: str) -> None:
    """Records a user action from the notification window in notification_log.

    Centralizes the write side of notification_log here (alongside the read
    side in get_notified_today()) — consistent with the *_db.py pattern where
    all DB operations for a concern live in one file.

    Does not raise on failure — mirrors the defensive philosophy of log().

    Args:
        case_id: Case identifier.
        action: Action taken ('ok' or 'viewed_details') from NotificationActions.
    """
    conn = None
    # Batch 04 / Snake.md 2.5: writer takes write_lock (RLock, reentrant).
    from utils.write_lock import write_lock
    try:
        with write_lock:
            conn = get_connection()
            conn.execute(
                'INSERT INTO notification_log (case_id, action) VALUES (?, ?)',
                (case_id, action)
            )
            conn.commit()
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.warning('log_notification: case_id=%s, action=%s — %s', case_id, action, exc)


def get_notified_today() -> list[dict]:
    """Returns notification records sent today from notification_log.

    Reads from notification_log (not history_log) with LEFT JOIN on cases
    to add trademark and country. Architectural exception to avoid
    creating a file for a single function.

    F-006: trademark / country are resolved PER ROW using each case's
    own ``scope`` value. The previous version hardcoded the active
    workspace's columns into the JOIN and silently rendered every
    cross-workspace row as blank. We now select all cases columns plus
    scope, then look up the right physical column in Python using the
    {scope: mapping} dictionary built once for every scope present.

    F-007 fix (kept): the inner subquery joins on MAX(sent_at) per
    case_id so the projected nl.* columns come from the latest row
    deterministically.

    Returns:
        List of dicts with notification data + case data.
    """
    from modules import column_meta_db

    conn = get_connection()
    # F-02: explicit column aliases. The previous ``SELECT nl.*, c.*``
    # produced duplicate column names (id, case_id, created_at, version)
    # across notification_log and cases; dict(row) collapsed them
    # last-wins so d['id'] silently became the case row id instead of
    # the notification_log row id. Qualifying and aliasing every column
    # eliminates the ambiguity for every consumer.
    # Batch 02 / Snake.md 2.6: filter out soft-deleted cases via the
    # LEFT JOIN predicate. Without this, a case a user just deleted
    # (soft-delete, invisible elsewhere) still surfaces in the
    # Notification History panel — misleading the user into thinking
    # the row is still live. We keep rows whose ``c.id IS NULL`` so
    # hard-deleted cases (purged → FK SET NULL on notification_log)
    # still appear with blank case columns; that's the intentional
    # "audit after purge" behaviour.
    rows = conn.execute(
        "SELECT nl.id AS notif_id, nl.sent_at, nl.action, nl.case_id, "
        "       c.* "
        "FROM notification_log nl "
        "JOIN ("
        # DB-04 FIX (2026-04-17): tie-break on the rowid (== INTEGER
        # PRIMARY KEY AUTOINCREMENT) rather than the timestamp. Two
        # notifications for the same case in the same millisecond
        # (which happens when a single cycle dispatches several reasons
        # back-to-back, or under clock-coarsening virtualisation) share
        # the same ``sent_at`` so the previous MAX(sent_at)+equality
        # JOIN would match BOTH rows and duplicate the case in the
        # result set. ``MAX(rowid)`` is monotonic within the AUTOINC
        # column so it always resolves to exactly one row per case.
        "    SELECT case_id, MAX(rowid) AS last_rowid "
        "    FROM notification_log "
        "    WHERE sent_at >= datetime('now', 'localtime', 'start of day', 'utc') "
        "      AND sent_at <  datetime('now', 'localtime', '+1 day', 'start of day', 'utc') "
        "    GROUP BY case_id"
        ") latest "
        # F-017 FIX (2026-04-24): join ONLY on last_rowid. The previous
        # predicate also compared ``latest.case_id = nl.case_id``, which
        # silently dropped every purged-case audit row because SQLite
        # three-valued logic treats ``NULL = NULL`` as UNKNOWN (not TRUE).
        # Purged cases have ``case_id = NULL`` via the
        # ``ON DELETE SET NULL`` FK, so the outer
        # ``WHERE nl.case_id IS NULL OR c.id IS NULL OR ...`` clause —
        # which was specifically added to preserve these rows — never
        # got to see them. Dropping the case_id equality is safe
        # because ``rowid`` is already unique across ``notification_log``
        # (INTEGER PRIMARY KEY AUTOINCREMENT) and each GROUP BY group's
        # ``MAX(rowid)`` is unique across groups by construction — no
        # two groups share a rowid.
        "  ON latest.last_rowid = nl.rowid "
        "LEFT JOIN cases c "
        "  ON nl.case_id = c.id AND c.deleted_at IS NULL "
        "WHERE nl.case_id IS NULL OR c.id IS NULL OR c.deleted_at IS NULL "
        "ORDER BY nl.sent_at DESC"
    ).fetchall()

    # Per-scope mapping cache so each scope's metadata is read once.
    _mapping_cache: dict[str | None, dict[str, str]] = {}

    def _cols_for(row_scope: str | None) -> tuple[str, str]:
        cached = _mapping_cache.get(row_scope)
        if cached is None:
            try:
                m = column_meta_db.get_essential_mapping(row_scope)
            except Exception:
                m = {}
            cached = {
                'trademark_name': m.get('trademark_name', 'mark_text'),
                'country': m.get('country', 'country'),
            }
            _mapping_cache[row_scope] = cached
        return cached['trademark_name'], cached['country']

    out: list[dict] = []
    for row in rows:
        d = dict(row)
        row_scope = d.get('scope')
        tm_col, country_col = _cols_for(row_scope)
        # Project the per-scope columns into the canonical mark_text /
        # country keys consumed by every existing caller.
        d['mark_text'] = d.get(tm_col) or d.get('mark_text')
        d['country'] = d.get(country_col) or d.get('country')
        out.append(d)
    return out


def get_all(order_by: str = 'changed_at', limit: int = 500,
            change_type: str | None = None) -> list[dict]:
    """Returns the full log up to a maximum limit, ordered dynamically.

    Args:
        order_by: The column to sort by. Must be in VALID_ORDER_FIELDS.
        limit: Maximum number of records (default 500).
        change_type: Optional filter — one of 'INSERT', 'UPDATE', 'DELETE', 'IMPORT'.
                     None returns all types.

    Returns:
        List of dicts.

    Raises:
        ValueError: If an invalid order_by column is provided.
    """
    if order_by not in VALID_ORDER_FIELDS:
        raise ValueError(f"Invalid order_by '{order_by}'. Allowed: {list(VALID_ORDER_FIELDS.keys())}")

    sort_column = VALID_ORDER_FIELDS[order_by]
    conn = get_connection()

    if change_type is not None:
        query = (
            "SELECT * FROM history_log "
            f"WHERE change_type = ? "
            f"ORDER BY {sort_column} DESC, id DESC LIMIT ?"
        )
        rows = conn.execute(query, (change_type, limit)).fetchall()
    else:
        query = (
            "SELECT * FROM history_log "
            f"ORDER BY {sort_column} DESC, id DESC LIMIT ?"
        )
        rows = conn.execute(query, (limit,)).fetchall()

    return [dict(row) for row in rows]


def cleanup_old_records() -> None:
    """Delete history_log and notification_log records older than
    HISTORY_RETENTION_DAYS days.

    Called once per day from main.py during the daily reset sequence,
    immediately after cases_db.atomic_reset_notified().

    Design decisions:
        - Time-based retention (not count-based) ensures old data is
          removed regardless of activity level. A low-traffic month
          should not preserve records from 3 years ago.
        - HISTORY_RETENTION_DAYS = 0 disables cleanup entirely,
          allowing the user to opt out of automatic deletion.
        - notification_log is cleaned with the same interval since
          it has no display limit and also grows unbounded.
        - Does NOT raise exceptions — same defensive philosophy as log():
          a cleanup failure must not disrupt normal application flow.
        - Uses a single transaction for both tables to minimize lock time.

    Settings:
        HISTORY_RETENTION_DAYS (SystemKeys.HISTORY_RETENTION_DAYS):
            Number of days to retain records. Default: 365. Set to 0
            to disable. Configurable from the Settings window.
    """
    try:
        retention_days = settings_db.get_int(SystemKeys.HISTORY_RETENTION_DAYS)
    except Exception as exc:
        logger.warning('cleanup_old_records: failed to read retention setting: %s', exc)
        return

    # 0 means cleanup is disabled — respect user preference
    if retention_days <= 0:
        logger.debug(
            'cleanup_old_records: HISTORY_RETENTION_DAYS = %d — cleanup disabled',
            retention_days
        )
        return

    # F-07 follow-up: declare module-globals we may mutate at function
    # scope (Python requires ``global`` BEFORE first use in any branch).
    global _consecutive_cleanup_skips
    _CLEANUP_BATCH_SIZE = 1000
    conn = None
    total_history_deleted = 0
    total_notif_deleted = 0
    # DB-03 FIX (2026-04-17): acquire write_lock before BEGIN IMMEDIATE.
    # Previously this writer opened a transaction directly, violating the
    # lock-ordering contract and racing with scheduler/RPC writes at
    # midnight. write_lock is RLock so nested acquisition is safe.
    # F-07: use a bounded acquire so a long-held writer (large import,
    # backup) cannot park the APScheduler worker indefinitely. Cleanup is
    # a maintenance task and is safe to defer to the next scheduled run
    # — far safer than blocking forever on a worker thread the scheduler
    # might otherwise need for notifications/backups.
    from utils import write_lock as _wl
    _LOCK_TIMEOUT_SECONDS = 120.0
    _got_lock = _wl.write_lock.acquire(timeout=_LOCK_TIMEOUT_SECONDS)
    if not _got_lock:
        # F-07 follow-up: count consecutive skips so a stuck writer
        # holding the lock day after day becomes a loud signal instead
        # of a silent "history never gets cleaned" leak.
        with _cleanup_skip_lock:
            _consecutive_cleanup_skips += 1
            _skip_count = _consecutive_cleanup_skips
        if _skip_count >= _CLEANUP_SKIP_ALERT_THRESHOLD:
            logger.error(
                'cleanup_old_records: SKIPPED %d times consecutively — '
                'history_log/notification_log are accumulating without '
                'pruning. A writer (import? backup?) is persistently '
                'holding write_lock past the %ds timeout. Investigate.',
                _skip_count, int(_LOCK_TIMEOUT_SECONDS),
            )
            try:
                from utils import event_bus
                from utils.setting_keys import Events
                event_bus.publish(
                    getattr(Events, 'DB_HEALTH_DEGRADED', 'db_health_degraded'),
                    {
                        'reason': 'cleanup_old_records_skip_streak',
                        'consecutive_skips': _skip_count,
                        'timeout_seconds': int(_LOCK_TIMEOUT_SECONDS),
                    },
                )
            except Exception:
                pass  # event_bus may be unavailable during shutdown
        else:
            logger.warning(
                'cleanup_old_records: could not acquire write_lock within %ds '
                '— deferring cleanup to the next scheduled run. A long-running '
                'writer is currently holding the lock. (skip #%d)',
                int(_LOCK_TIMEOUT_SECONDS), _skip_count,
            )
        return
    try:
        conn = get_connection()

        # H-11: single transaction wrapping both tables. Previously each
        # batch committed independently, so a failure half-way through left
        # half the records purged and half not — and the misleading
        # "previous batches already committed" message obscured the actual
        # state. Now: either every old record across both tables is deleted,
        # or none are. Batching is preserved as inner LIMITed DELETEs purely
        # to keep the per-statement temp index small; no per-batch commit.
        # Batch 03 / Snake.md 2.18: drop the triple time conversion.
        # ``changed_at`` and ``sent_at`` are both stored via SQLite
        # CURRENT_TIMESTAMP (UTC text). The old chain
        # ``datetime('now','localtime', -N days, 'utc')`` first shifted
        # to the server's local TZ, did -N days in local math, then
        # reconverted to UTC — which produced a 1-hour drift across
        # DST boundaries (the wall-clock N-day offset is not the same
        # as N*86400 seconds when a DST transition lies inside the
        # window). Comparing UTC directly against UTC is both simpler
        # and DST-proof: the retention window is exactly N*86400
        # seconds regardless of the user's locale.
        conn.execute('BEGIN IMMEDIATE')
        while True:
            result = conn.execute(
                "DELETE FROM history_log WHERE rowid IN ("
                "  SELECT rowid FROM history_log "
                "  WHERE changed_at < datetime('now', ? || ' days') "
                "  LIMIT ?"
                ")",
                (f'-{int(retention_days)}', _CLEANUP_BATCH_SIZE)
            )
            deleted = result.rowcount
            total_history_deleted += deleted
            if deleted < _CLEANUP_BATCH_SIZE:
                break

        while True:
            result = conn.execute(
                "DELETE FROM notification_log WHERE rowid IN ("
                "  SELECT rowid FROM notification_log "
                "  WHERE sent_at < datetime('now', ? || ' days') "
                "  LIMIT ?"
                ")",
                (f'-{int(retention_days)}', _CLEANUP_BATCH_SIZE)
            )
            deleted = result.rowcount
            total_notif_deleted += deleted
            if deleted < _CLEANUP_BATCH_SIZE:
                break

        conn.commit()

        # F-07 follow-up: a successful cleanup (even one that deleted 0
        # rows because retention is satisfied) means the writer-lock
        # contention skip-streak is over. Reset the counter so the next
        # legitimate skip starts a fresh streak instead of inheriting
        # historical noise.
        with _cleanup_skip_lock:
            if _consecutive_cleanup_skips > 0:
                logger.info(
                    'cleanup_old_records: skip-streak cleared '
                    '(was %d consecutive skips)',
                    _consecutive_cleanup_skips,
                )
                _consecutive_cleanup_skips = 0

        if total_history_deleted > 0 or total_notif_deleted > 0:
            logger.info(
                'cleanup_old_records: deleted %d history records and '
                '%d notification records older than %d days',
                total_history_deleted, total_notif_deleted, retention_days
            )
        else:
            logger.debug(
                'cleanup_old_records: no records older than %d days found',
                retention_days
            )

    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception as rb_exc:
                logger.warning('cleanup_old_records: rollback also failed: %s', rb_exc)
        logger.error(
            'cleanup_old_records: failed — entire transaction rolled back, '
            'no records deleted: %s', exc, exc_info=True,
        )
    finally:
        # F-07: release ONLY if we actually acquired (an early-return
        # for the timeout path skips the release entirely).
        if _got_lock:
            try:
                _wl.write_lock.release()
            except Exception:
                pass