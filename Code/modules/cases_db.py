"""All read and write operations on the cases table.

Provides Whitelist protection for allowed fields, Optimistic Locking for concurrent edits,
Batch Transactions for marking notifications, and computed fields (days_remaining, deadline_status)
via JOIN with status_types.

Usage:
    case_id = cases_db.insert_case({'mark_text': 'TM', 'exp_date': '2026-06-01'})
    cases_db.update_case(case_id, {'mark_text': 'NEW'}, original_version=1)
    all_cases = cases_db.get_all_with_status()
    cases_db.mark_notified_batch([1, 2, 3])
    cases_db.atomic_reset_notified('2026-02-27')
"""

import logging
import re
import sqlite3
import threading
from datetime import date

from modules.database import get_connection, is_fts_error, fts_retry, _safe_col
from utils.exceptions import DatabaseError
from utils.deadline_status import classify
from utils.date_utils import clean_deadline, to_date, days_remaining
from utils.setting_keys import SQLITE_BATCH_CHUNK, SystemKeys

logger = logging.getLogger(__name__)

# Tracks case IDs with invalid deadlines that have already been warned about (per session).
# Capped at _MAX_WARNED to prevent unbounded memory growth.
_warned_invalid_deadline: set[int] = set()
_MAX_WARNED_INVALID_DEADLINE: int = 10_000
# DB-17 FIX (2026-04-17): once-per-session latch for the NULL-id row
# warning. Prevents log flood when a corrupt DB has many NULL-id rows
# that traverse get_all_with_status() on every UI refresh.
_warned_null_id_once: bool = False

# C-2 / A-3: Shared lock to serialize the daily reset and the check cycle.
# Without it, a cycle that starts before midnight and finishes after midnight
# can race with atomic_reset_notified() and either lose marks or set them on
# the new day. logic.run_check_cycle and atomic_reset_notified must both
# acquire this lock for the duration of their critical section.
_cycle_lock = threading.RLock()


def acquire_cycle_lock():
    """Return the shared cycle lock (for use as a context manager)."""
    return _cycle_lock


def _resolve_scope(scope: str | None) -> str:
    """Return the explicit scope or fall back to the active workspace scope.

    All public read/write functions accept an optional ``scope`` argument so
    callers (notably tests and the import writer) can target a specific
    workspace explicitly. When omitted, queries use whatever workspace the
    UI is currently showing via app_state.get_active_scope().
    """
    if scope is not None:
        return scope
    try:
        from utils import app_state
        return app_state.get_active_scope()
    except Exception:
        from modules.database import DEFAULT_SCOPE
        return DEFAULT_SCOPE

# Defense-in-depth: validates column names before SQL interpolation.
# Primary protection is _check_whitelist(); this guards against corrupted metadata.
_SAFE_COL_NAME = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')


def _clear_deadline_warnings() -> None:
    """Clear the warned-invalid-deadline set.

    Called after update_case() and after import completes so that
    re-introduced invalid formats are warned about again.
    """
    _warned_invalid_deadline.clear()


def _assert_safe_column_names(fields: dict) -> None:
    """Verify all field keys are safe for SQL interpolation (defense-in-depth)."""
    for k in fields:
        if not _SAFE_COL_NAME.match(k):
            raise DatabaseError(f'Unsafe column name rejected: {k!r}')


def _escape_like(term: str) -> str:
    """Escape LIKE wildcard characters (%, _) in user input."""
    return term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


# ═══════════════════════════════════════════════════
# Dynamic whitelist — loaded from column_meta
# ═══════════════════════════════════════════════════
def _get_allowed_fields(scope: str | None = None) -> frozenset:
    """Dynamic whitelist from column_meta_db, scoped per workspace.

    v17: each workspace exposes its own column set, so the whitelist
    must be resolved against the *target* scope of the write — not the
    user's currently active scope. Callers that intend to write into a
    specific workspace (e.g. import_writer when the user picks the
    target tab) MUST pass ``scope`` explicitly. When ``None`` the call
    falls back to the active scope, matching the historical behavior
    used by interactive form saves.
    """
    from modules import column_meta_db
    return column_meta_db.get_allowed_fields(scope)


# Backward-compatible alias — import_writer.py imports this
_ALLOWED_CASE_FIELDS = _get_allowed_fields
# ═══════════════════════════════════════════════════
# Threshold cache (M-01) — single source of truth lives in logic.py
# ═══════════════════════════════════════════════════
# DANGER_THRESHOLD and ALERT_THRESHOLD are needed by _build_enriched_cases()
# on every call. Previously cases_db kept its own cache, duplicating the cache
# in logic.py. Now both modules share a single cache owned by logic.py —
# cases_db reads it lazily to avoid the circular import (logic imports cases_db).
#
# Backwards-compatible shims (subscribe_cache_refresh / refresh_threshold_cache)
# are kept so main.py and any callers continue to work without modification.


def subscribe_cache_refresh() -> None:
    """Delegate to logic.subscribe_cache_refresh (M-01).

    Kept as a shim so main.py's boot sequence does not need to change.
    """
    from modules import logic
    logic.subscribe_cache_refresh()


def refresh_threshold_cache() -> None:
    """Delegate to logic._refresh_thresholds_cache (M-01)."""
    from modules import logic
    logic._refresh_thresholds_cache()
# ⚠️ _ALLOWED_CASE_FIELDS is a function alias imported by import_writer.py.
# It returns the dynamic whitelist from column_meta_db.


# ═══════════════════════════════════════════════════
# Internal functions — lines of defense
# ═══════════════════════════════════════════════════

# Backward-compatible alias — _is_fts_error is now public in database.py
_is_fts_error = is_fts_error

def _validate_case_fields(fields: dict, scope: str | None = None) -> None:
    """Last line of defense before writing — complements CHECK constraints in DB.

    Only checks fields present in fields (to support partial update).
    Uses dynamic column names from essential role mappings.

    F-004: ``scope`` is now plumbed through so cross-workspace inline
    edits resolve the deadline / trademark column from the row's OWN
    workspace. Without this argument the function used to fall back to
    the active workspace, which silently bypassed the
    ``(deadline=value, exp_date_is_na=1)`` consistency check whenever
    the two workspaces mapped those roles to different physical
    columns — quietly disabling notifications for the affected case.

    Raises:
        DatabaseError: If validation fails with a clear message.
    """
    from modules.column_meta_db import get_column_for_role_safe
    deadline_col = get_column_for_role_safe('deadline', scope)
    tm_col = get_column_for_role_safe('trademark_name', scope)

    # When both fields are present, validate their consistency.
    if deadline_col in fields and 'exp_date_is_na' in fields:
        if fields[deadline_col] is None and not fields.get('exp_date_is_na'):
            raise DatabaseError(f'{deadline_col} field is required — unless the case is N/A')
        if fields.get('exp_date_is_na') and fields[deadline_col] is not None:
            raise DatabaseError(
                f'{deadline_col} must be empty when case is marked as N/A '
                f'(exp_date_is_na=1 with an actual date is contradictory)'
            )
    elif deadline_col in fields and fields[deadline_col] is None:
        # Partial update: deadline is None but exp_date_is_na not in fields.
        # This is legitimate if exp_date_is_na=1 is already set in DB (F-08).
        # Rely on DB-level CHECK constraint for safety instead of rejecting.
        pass

    if tm_col in fields:
        if not fields[tm_col] or not str(fields[tm_col]).strip():
            raise DatabaseError(f'{tm_col} field cannot be empty')


def _normalize_deadline_fields(fields: dict, scope: str | None = None) -> None:
    """Normalize the deadline field in-place using the shared utility (M-02).

    Thin wrapper that resolves the dynamic deadline column once and delegates
    to utils.date_utils.normalize_deadline_field — the single source of truth
    for deadline normalization shared with import_writer. ``scope`` lets the
    caller resolve the deadline column for a workspace other than the
    currently active one (used by import_writer when the user picks the
    target tab explicitly).
    """
    from modules import column_meta_db
    from utils.date_utils import normalize_deadline_field
    dl_col = column_meta_db.get_essential_mapping(scope).get('deadline', 'exp_date')
    normalize_deadline_field(fields, dl_col)


def _check_whitelist(fields: dict, scope: str | None = None) -> None:
    """Verifies that all fields are in the whitelist for ``scope``.

    Raises:
        DatabaseError: If disallowed fields are found.
    """
    allowed = _get_allowed_fields(scope)
    invalid_fields = set(fields.keys()) - allowed
    if invalid_fields:
        # R6-17: hint that field names are case-sensitive — the most common
        # cause of this error is uppercase RPC payloads (e.g. 'EXP_DATE').
        raise DatabaseError(
            f'Disallowed fields: {sorted(invalid_fields)}. '
            f'Note: field names are case-sensitive and must be lowercase. '
            f'Use column_meta_db.get_essential_mapping() to discover them.'
        )


def _execute_update(case_id: int, fields: dict,
                    original_version: int) -> int:
    """Internal function for the actual execution of UPDATE with Optimistic Locking.

    Args:
        case_id: Case identifier.
        fields: Modified fields (whitelist-validated).
        original_version: Expected version.

    Returns:
        rowcount — 1 if successful, 0 if conflict.
    """
    _assert_safe_column_names(fields)
    # F-21: acquire the shared write_lock inside the data-layer writer so
    # standalone mode gets the same serialization invariant as server mode
    # (where rpc_app._dispatch_sync already wraps every write call). The
    # lock is an RLock (F-15) so server callers that already hold it are
    # safely re-entrant.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        set_clause = ', '.join(f'"{k}"=?' for k in fields.keys())
        params = (*fields.values(), case_id, original_version)
        # Batch 01 / Snake.md 2.1: ``AND deleted_at IS NULL`` closes the
        # race where a writer saves edits against a row concurrently
        # soft-deleted by another thread. Without the filter the UPDATE
        # lands on the tombstone; the stale edit silently resurfaces on
        # undelete. rowcount=0 now distinguishes OCC conflict from
        # RecordDeletedError via a follow-up SELECT in update_case.
        sql = (
            f'UPDATE cases SET {set_clause}, version=version+1 '
            f'WHERE id=? AND version=? AND deleted_at IS NULL'
        )

        def _do():
            cursor = conn.execute(sql, params)
            conn.commit()
            return cursor.rowcount

        try:
            return fts_retry(_do, conn, f'_execute_update(id={case_id})')
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise


# ═══════════════════════════════════════════════════
# Public interface — CRUD
# ═══════════════════════════════════════════════════

def insert_case(fields: dict, *, scope: str | None = None) -> int:
    """Inserts a new case and returns the id.

    Validates whitelist and validation before insertion.
    version starts at 1 (default value in DB).
    The 'scope' field is auto-populated from the active workspace scope
    (or the explicit ``scope`` argument) — callers do not pass it directly.

    Args:
        fields: dict with allowed fields (from _ALLOWED_CASE_FIELDS).
        scope: Workspace scope to insert into. None → active scope.

    Returns:
        id of the new case.

    Raises:
        DatabaseError: If fields are disallowed or validation fails.
    """
    # v17: resolve the target scope FIRST so the whitelist and deadline
    # normalization both use the same workspace as the row insert. The
    # active scope is used as a fallback only when the caller did not
    # pick one explicitly.
    target_scope = _resolve_scope(scope)
    _validate_case_fields(fields, target_scope)
    _check_whitelist(fields, target_scope)
    _normalize_deadline_fields(fields, target_scope)
    _assert_safe_column_names(fields)

    # v16: stamp the workspace scope onto every new row.
    fields = dict(fields)
    fields['scope'] = target_scope

    # F-002 fix: acquire write_lock so standalone mode gets the same
    # serialization invariant as server mode (mirroring _execute_update).
    # RLock is safe for server callers that already hold it.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        columns = ', '.join(f'"{k}"' for k in fields.keys())
        placeholders = ', '.join('?' for _ in fields)
        # error.md #32 (M4): reserve a change_log seq INSIDE the same
        # transaction that creates the ``cases`` row so a server crash
        # between the two INSERTs is impossible. The helper is loaded
        # via late import so cases_db stays usable on a client / in a
        # test harness that doesn't import the server package.
        _rpc_app = None
        try:
            from server import rpc_app as _rpc_app  # type: ignore
        except Exception:
            _rpc_app = None  # standalone / client mode — no atomic path

        def _do():
            cursor = conn.execute(
                f'INSERT INTO cases ({columns}) VALUES ({placeholders})',
                tuple(fields.values())
            )
            new_id = cursor.lastrowid
            # Reserve the change_log row in THIS transaction. Returns
            # None when persistence is disabled — caller's commit
            # proceeds unchanged and the legacy async subscriber path
            # still records to the in-memory ring.
            _change_entry = None
            if _rpc_app is not None:
                try:
                    _change_entry = _rpc_app.reserve_change_seq_in_txn(
                        conn, kind='case_added', payload={'id': new_id},
                    )
                except Exception as _cx:
                    # Any failure here must abort the txn — otherwise
                    # the case commits but the atomic contract is
                    # broken. conn.rollback runs in the outer except
                    # block below via the raise.
                    logger.error(
                        'insert_case: atomic change_log reserve failed: %s',
                        _cx, exc_info=True,
                    )
                    raise
            conn.commit()
            # Post-commit: expose the reserved entry to readers and
            # fire the event_bus for local subscribers. Safe to call
            # None — publish_change_after_commit no-ops on that input.
            if _change_entry is not None and _rpc_app is not None:
                try:
                    _rpc_app.publish_change_after_commit(_change_entry)
                except Exception as _px:
                    # The row is already durable — a publish failure
                    # is observational only. Log and keep going.
                    logger.warning(
                        'insert_case: publish_change_after_commit '
                        'failed for seq=%s: %s',
                        _change_entry.get('seq'), _px,
                    )
            return new_id

        try:
            last_id = fts_retry(_do, conn, 'insert_case')
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if 'idx_cases_unique' in str(exc):
                raise DatabaseError(
                    'A case with this mark text, app number, and country already exists.'
                ) from exc
            raise DatabaseError(str(exc)) from exc
    logger.info('Case inserted: id=%d', last_id)
    return last_id


def update_case(case_id: int, fields: dict,
                original_version: int) -> int:
    """Updates a case with strict Optimistic Locking — no silent retry.

    PU-5: Earlier versions of this function silently retried a conflict
    by re-reading the current row version and re-issuing the same UPDATE.
    That retry was convenient but unsafe in a multi-window workflow:
    when two writers updated the *same* field of the *same* row, the
    later caller's retry would simply overwrite the first writer's
    change — a classic lost-update with no UI feedback. For a legal
    deadline app the cost of a single lost edit (a missed renewal note,
    a wrong status) is far higher than the inconvenience of asking the
    user to reopen the form on a rare conflict.

    The new contract: any version mismatch raises ``DatabaseError`` with
    a message the UI can present verbatim. Callers must catch the error
    and prompt the user to reload the case before re-attempting.

    Algorithm:
        1. Single attempt with ``original_version``.
        2. On 0 rowcount: distinguish "case missing" from "version
           mismatch" by reading the current row, then raise the
           appropriate ``DatabaseError``.

    Args:
        case_id: Case identifier.
        fields: Modified fields.
        original_version: The version read by the caller.

    Returns:
        The new row version after a successful update. Callers chaining
        further updates (e.g. attaching files immediately after saving
        the form fields — see ``modules.case_service``) must thread this
        value into their next call as ``original_version``.

    Raises:
        DatabaseError: If fields are disallowed, the case is gone, or
            the version no longer matches (concurrent edit detected).
    """
    # Batch 01 / Snake.md 2.16: pre-flight distinguishes the three
    # failure modes BEFORE any validation or SQL runs:
    #   - row never existed / hard-deleted → RecordDeletedError(soft=False)
    #   - row soft-deleted (tombstoned)     → RecordDeletedError(soft=True)
    #   - row live → continue as before
    # Without this check the UPDATE path silently treated a tombstone as
    # an OCC conflict (misleading message) or wrote to a tombstone
    # (before finding 2.1 added the deleted_at filter on the UPDATE).
    from utils.exceptions import RecordDeletedError
    pre_flight = _get_case_including_deleted(case_id)
    if pre_flight is None:
        raise RecordDeletedError(
            'Case not found — it has been permanently deleted.',
            soft_deleted=False,
        )
    if pre_flight.get('deleted_at') is not None:
        raise RecordDeletedError(
            'Case is in the Undo window — restore it before editing.',
            soft_deleted=True,
        )

    # v17: resolve the row's actual scope so the whitelist and deadline
    # column are looked up against the workspace the row lives in.
    # Without this lookup an inline-edit on a case from the law
    # workspace performed while the trademarks tab is active would
    # validate against the trademarks column set, rejecting fields that
    # are perfectly valid for that row's own scope.
    row_scope = pre_flight.get('scope')

    _validate_case_fields(fields, row_scope)
    _check_whitelist(fields, row_scope)
    _normalize_deadline_fields(fields, row_scope)

    # F-006 fix: targeted dedup-set discard. The previous code wiped the
    # entire ``_warned_invalid_deadline`` set on EVERY update, defeating
    # the per-session de-duplication and re-emitting the same warning on
    # every UI refresh after any save. We only forget the warning for
    # THIS case, and only when the update actually rewrites the deadline
    # column for this row's scope.
    try:
        from modules import column_meta_db as _cmdb_for_dedup
        _dl_col_for_dedup = _cmdb_for_dedup.get_essential_mapping(row_scope).get(
            'deadline', 'exp_date',
        )
    except Exception:
        _dl_col_for_dedup = None
    if _dl_col_for_dedup is not None and _dl_col_for_dedup in fields:
        _warned_invalid_deadline.discard(case_id)

    if _execute_update(case_id, fields, original_version) == 0:
        # Either the row is gone, was soft-deleted between the pre-flight
        # and the UPDATE, or another writer bumped the version. Batch 01
        # / Snake.md 2.16: check ALL THREE states distinctly so the UI
        # knows whether Restore is possible (R8-7/R8-12).
        from utils.exceptions import OptimisticLockError, RecordDeletedError
        still_present = _get_case_including_deleted(case_id)
        if still_present is None:
            raise RecordDeletedError(
                'Case was permanently deleted during save.',
                soft_deleted=False,
            )
        if still_present.get('deleted_at') is not None:
            raise RecordDeletedError(
                'Case was moved to the Undo window during save — restore it and try again.',
                soft_deleted=True,
            )
        current = dict(still_present)
        logger.info(
            'Optimistic lock conflict for case %d: caller had version %d, '
            'current is %d. Fields being updated: %s.',
            case_id, original_version, current['version'],
            list(fields.keys()),
        )
        # R8-7: enrich with last-changer info from history_log so the UI
        # can tell the user WHO modified the row.
        changed_by = None
        changed_at = None
        try:
            from modules import history_db
            recent = history_db.get_by_case(case_id)
            if recent:
                changed_by = recent[0].get('changed_by')
                changed_at = recent[0].get('changed_at')
        except Exception:
            pass
        raise OptimisticLockError(
            'Case was modified elsewhere — please reopen and try again.',
            changed_by=changed_by,
            changed_at=changed_at,
        )

    # First attempt succeeded → row is now at original_version+1.
    return original_version + 1


def get_case_by_id(case_id: int) -> dict | None:
    """Returns a single case as a dict (with all columns), or None.

    Args:
        case_id: Case identifier.

    Returns:
        dict with all case fields including version, or None.
    """
    conn = get_connection()
    # Patch 1 (#20): soft-deleted rows are invisible to every user-facing
    # read. Undo uses ``undelete_case`` directly; there is no public API
    # that returns a soft-deleted row to callers.
    row = conn.execute(
        'SELECT * FROM cases WHERE id = ? AND deleted_at IS NULL',
        (case_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def _get_case_including_deleted(case_id: int) -> dict | None:
    """Internal — fetch a case row even when it's soft-deleted.

    Batch 01 / Snake.md 2.16: ``update_case`` needs to distinguish
    "row physically gone" (hard-deleted via purge) from "row tombstoned"
    (recoverable via Undo) so the UI can offer Restore in the second
    case. This helper is the ONLY read path that ignores ``deleted_at``
    and is kept private so external callers cannot accidentally leak
    tombstones into user-facing views.
    """
    conn = get_connection()
    row = conn.execute(
        'SELECT * FROM cases WHERE id = ?',
        (case_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def delete_case(case_id: int) -> dict | None:
    """Soft-delete a case (Patch 1, #20).

    Sets ``deleted_at = CURRENT_TIMESTAMP`` instead of removing the row.
    The case becomes invisible to every user-facing read path
    (``get_case_by_id``, ``get_filtered``, …) but is kept on disk for a
    30-day undo window before ``purge_old_deletions`` hard-deletes it.

    Returns a snapshot of the row so the caller can surface an Undo toast
    and replay the case if requested. ``None`` is returned when the row
    is already absent or already soft-deleted — the Undo path is unsafe
    once the scheduled purge has removed the physical row, so callers
    should not offer Undo on ``None``.

    ME-8 contract preserved: a delete of a missing row raises
    DatabaseError. Calling delete on an already-soft-deleted row is a
    no-op (idempotent) and returns ``None``.

    Args:
        case_id: Case identifier.

    Returns:
        Snapshot dict of the case as it was just before soft-deletion,
        or ``None`` if the case was already deleted.

    Raises:
        DatabaseError: If the case never existed.
    """
    # F-002 fix: acquire write_lock for standalone mode consistency.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()

        def _do() -> dict | None:
            # Existence check: fetch WITHOUT the deleted_at filter so we
            # can distinguish "never existed" from "already soft-deleted".
            # DB-16 FIX (2026-04-17): wrap SELECT+UPDATE in BEGIN IMMEDIATE
            # so another writer cannot mutate the row between the two
            # statements. The snapshot returned for Undo now corresponds
            # exactly to the row that was soft-deleted.
            conn.execute('BEGIN IMMEDIATE')
            try:
                row = conn.execute(
                    'SELECT * FROM cases WHERE id = ?', (case_id,),
                ).fetchone()
                if row is None:
                    conn.rollback()
                    raise DatabaseError(
                        f'delete_case: case id={case_id} not found — nothing deleted.'
                    )
                snapshot = dict(row)
                if snapshot.get('deleted_at') is not None:
                    # Already soft-deleted — nothing to do; caller should not
                    # offer Undo for it.
                    conn.rollback()
                    return None
                conn.execute(
                    'UPDATE cases SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?',
                    (case_id,),
                )
                # DB-05 FIX (2026-04-17): write audit row INSIDE the txn so
                # every delete path (UI, RPC, script, test) produces a
                # history_log entry — not just the UI layer. Matches the
                # pattern in delete_cases_batch (Batch 02 / 2.8).
                # VALIDATION UPDATE (2026-04-17): write directly via the
                # caller's connection.
                #
                # Issue 005 FIX (2026-04-18): the former comment claimed
                # ``history_db.log`` did not accept ``conn`` /
                # ``in_transaction`` kwargs — that was true BEFORE DB-03
                # FIX (same date), which added exactly those kwargs for
                # this use case. The direct ``conn.execute`` below is
                # now functionally equivalent to
                # ``history_db.log(conn=conn, in_transaction=True)``
                # and is kept in place to avoid churning audited code,
                # but the two paths are interchangeable and new callers
                # should prefer the helper for readability.
                try:
                    from utils.setting_keys import ChangeType as _CT
                    import threading as _th
                    from modules.history_db import current_user as _cu, current_ip as _cip
                    try:
                        _changed_by = _cu.get() or 'System'
                    except LookupError:
                        _changed_by = 'System'
                    try:
                        _ip_addr = _cip.get() or ''
                    except LookupError:
                        _ip_addr = ''
                    conn.execute(
                        'INSERT INTO history_log '
                        '(case_id, case_id_snapshot, changed_by, field_name, old_value, '
                        'new_value, change_type, ip_address) '
                        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                        (case_id, case_id, _changed_by, '__deleted__',
                         None, 'soft-deleted', _CT.DELETE, _ip_addr)
                    )
                except Exception as _audit_exc:
                    # BUG-02 FIX: re-raise so the outer except rolls back
                    # both the UPDATE and the audit INSERT atomically. The
                    # previous code logged a warning and then committed the
                    # UPDATE anyway, producing a soft-delete without an
                    # audit row — a legal-compliance gap.
                    logger.error(
                        'delete_case: history_log audit row failed for id=%d '
                        '— rolling back the delete: %s',
                        case_id, _audit_exc,
                    )
                    raise
                conn.commit()
                return snapshot
            except DatabaseError:
                # already rolled back above
                raise
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise

        snapshot = fts_retry(_do, conn, f'delete_case(id={case_id})')
    # PU-9: drop the id from the warned-invalid-deadline dedup set so a
    # future case that recycles the same SQLite rowid still produces a
    # fresh log entry when its data is bad. Without this discard the
    # set could silence diagnostics for the entire session.
    _warned_invalid_deadline.discard(case_id)
    logger.info('Case soft-deleted: id=%d', case_id)
    return snapshot


def undelete_case(case_id: int) -> bool:
    """Reverse a soft-delete (Patch 1, #20).

    Returns True when the row was restored, False when the id is unknown
    or was never soft-deleted. Safe to call on a missing row.
    """
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        # DB-06 FIX (2026-04-17): write audit row inside the same txn as
        # the UPDATE so every undelete path (UI, RPC, script) produces a
        # history_log entry — mirrors delete_case (DB-05).
        try:
            conn.execute('BEGIN IMMEDIATE')
            cursor = conn.execute(
                'UPDATE cases SET deleted_at = NULL '
                'WHERE id = ? AND deleted_at IS NOT NULL',
                (case_id,),
            )
            restored = cursor.rowcount > 0
            if restored:
                # VALIDATION UPDATE (2026-04-17): write audit row via the
                # caller's connection directly — history_db.log acquires
                # its own lock and its own connection, which cannot be
                # used from inside our BEGIN IMMEDIATE.
                try:
                    from utils.setting_keys import ChangeType as _CT
                    from modules.history_db import current_user as _cu, current_ip as _cip
                    try:
                        _changed_by = _cu.get() or 'System'
                    except LookupError:
                        _changed_by = 'System'
                    try:
                        _ip_addr = _cip.get() or ''
                    except LookupError:
                        _ip_addr = ''
                    conn.execute(
                        'INSERT INTO history_log '
                        '(case_id, case_id_snapshot, changed_by, field_name, old_value, '
                        'new_value, change_type, ip_address) '
                        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                        (case_id, case_id, _changed_by, '__restored__',
                         'soft-deleted', None, _CT.UPDATE, _ip_addr)
                    )
                except Exception as _audit_exc:
                    # BUG-03 FIX: re-raise so the outer except rolls back
                    # the UPDATE. Previously the warning path committed
                    # the restore without an audit row.
                    logger.error(
                        'undelete_case: history audit failed for id=%d '
                        '— rolling back the restore: %s',
                        case_id, _audit_exc,
                    )
                    raise
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
    if restored:
        logger.info('Case restored from soft-delete: id=%d', case_id)
    return restored


def purge_old_deletions(
    retention_days: int = 30,
    *,
    scope: str | None = None,
) -> list[int]:
    """Hard-delete rows whose soft-delete is past the retention window.

    Patch 1 (#20): run daily by the scheduler. Returns the list of ids
    that were purged so the caller (scheduler) can clean up attachment
    folders for those cases after the DB rows are gone.

    Batch 01 / Snake.md 2.3, 2.19: the SELECT+DELETE are wrapped in a
    ``BEGIN IMMEDIATE`` transaction so an out-of-process writer (another
    app instance, SQLite CLI, DB browser) cannot flip a row back to
    live between the two statements and have the DELETE remove a
    genuinely-restored row. Negative retention is rejected up front
    because SQLite's ``datetime('now', '--5 days')`` silently flips
    sign and would purge every tombstone.

    DB-10 FIX (2026-04-17): added optional ``scope`` filter. v17 of
    the schema partitioned ``cases`` into workspaces (``trademarks``
    / ``law``) but the original purge query was scope-agnostic — a
    user cleaning up old deletions from the trademarks tab would
    also silently hard-delete 30-day-old deletions from the law tab,
    crossing a workspace boundary the rest of the app never crosses.
    The scheduler keeps the default ``scope=None`` (purge all, matching
    legacy behaviour) so no behaviour change for the unattended path;
    a UI "Clean up this workspace" button can pass the active scope
    to restrict the purge to exactly what the user sees.
    """
    rd = int(retention_days)
    if rd < 0:
        raise ValueError(
            f'purge_old_deletions: retention_days must be >= 0, got {retention_days}'
        )
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            # DB-10 FIX: build the WHERE clause dynamically so scope=None
            # preserves the legacy "all workspaces" semantics exactly.
            _where = (
                "WHERE deleted_at IS NOT NULL "
                "  AND deleted_at < datetime('now', ?)"
            )
            _params: list = [f'-{rd} days']
            if scope is not None:
                _where += " AND scope = ?"
                _params.append(scope)
            ids = [
                r[0] for r in conn.execute(
                    f'SELECT id FROM cases {_where}', _params,
                ).fetchall()
            ]
            if ids:
                placeholders = ','.join('?' for _ in ids)
                # Belt-and-braces: re-assert deleted_at inside the txn so a
                # concurrent undelete that slipped past the SELECT cannot be
                # hard-deleted here.
                _del_sql = (
                    f'DELETE FROM cases '
                    f'WHERE id IN ({placeholders}) AND deleted_at IS NOT NULL'
                )
                _del_params: list = list(ids)
                if scope is not None:
                    _del_sql += ' AND scope = ?'
                    _del_params.append(scope)
                conn.execute(_del_sql, _del_params)
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        if ids:
            logger.info(
                'purge_old_deletions: hard-deleted %d row(s) past %d-day '
                'retention (scope=%s)',
                len(ids), rd, scope if scope is not None else '<all>',
            )
        return ids


def get_all_ids_including_tombstoned() -> set[int]:
    """Return every case id physically present in the cases table.

    F-014 (2026-04-22): consumed by
    ``file_manager.cleanup_orphaned_folders`` as the reconciliation
    set. A case folder is an orphan ONLY if its id is absent from the
    DB entirely — i.e. the row has been hard-deleted by
    ``purge_old_deletions``. A soft-deleted (tombstoned) row is still
    physically present because the 30-day Undo window needs the
    attachment folder to survive.

    ⚠️ DO NOT filter on ``deleted_at IS NULL`` here. If this set ever
    drops tombstoned rows, the orphan-cleanup job will wipe the
    attachment folders of soft-deleted cases currently inside the
    Undo window, permanently losing user documents. The pre-F-014
    code had NO reconciliation so this risk did not exist; the act
    of wiring cleanup creates the risk, which is why this helper is
    named for exactly the semantic it provides.

    Returns:
        Set of case ids for every row in the ``cases`` table,
        regardless of ``deleted_at`` state.
    """
    conn = get_connection()
    # Plain read — no BEGIN IMMEDIATE / write_lock needed. WAL +
    # snapshot isolation lets this run concurrently with writers.
    return {r[0] for r in conn.execute('SELECT id FROM cases').fetchall()}


def delete_cases_batch(case_ids: list[int]) -> int:
    """Soft-delete multiple cases atomically (Patch 1, #20).

    Rows already soft-deleted are untouched; ``rowcount`` reflects only
    the rows flipped from live to deleted by this call. The transaction
    is all-or-nothing so a crash mid-batch cannot leave half the list in
    a deleted state.

    Batch 02 / Snake.md 2.8: the audit INSERTs are folded into the
    SAME ``BEGIN IMMEDIATE`` as the UPDATE so a power loss between the
    soft-delete commit and the audit commit is impossible. Audit
    failure now rolls back the delete — a deliberate contract change
    from "audit is best-effort" (legal-deadline audit integrity is
    worth aborting a destructive op).

    FTS5 error recovery: rollback → rebuild_fts_index() → retry entire batch.
    notification_log and history_log records still reference the row by id
    (foreign key ON DELETE SET NULL fires only on physical delete during
    the scheduled purge, so audit trails remain intact during the window).

    Args:
        case_ids: List of case IDs to delete.

    Returns:
        Number of rows newly soft-deleted.
    """
    if not case_ids:
        return 0

    # F-002 fix: acquire write_lock for standalone mode consistency.
    from utils.write_lock import write_lock
    chunk_size = SQLITE_BATCH_CHUNK  # LO-1: shared constant

    with write_lock:
        conn = get_connection()

        def _run_batch() -> int:
            count = 0
            conn.execute('BEGIN IMMEDIATE')
            # Snapshot each row's pre-delete state so the per-row audit
            # entries carry the correct trademark text. We fetch inside
            # the txn (post-BEGIN IMMEDIATE) so a concurrent writer
            # cannot mutate the values between fetch and write.
            pre_delete_rows: list[dict] = []
            for i in range(0, len(case_ids), chunk_size):
                batch = case_ids[i:i + chunk_size]
                placeholders = ','.join('?' for _ in batch)
                fetched = conn.execute(
                    f'SELECT * FROM cases '
                    f'WHERE id IN ({placeholders}) AND deleted_at IS NULL',
                    batch,
                ).fetchall()
                pre_delete_rows.extend(dict(r) for r in fetched)

                cursor = conn.execute(
                    f'UPDATE cases SET deleted_at = CURRENT_TIMESTAMP '
                    f'WHERE id IN ({placeholders}) AND deleted_at IS NULL',
                    batch,
                )
                count += cursor.rowcount

            # Batch 02 / Snake.md 2.8: audit rows inserted INSIDE the
            # BEGIN IMMEDIATE. ``in_transaction=True`` tells history_db
            # not to commit and to propagate errors so this txn rolls
            # back both halves atomically.
            if pre_delete_rows:
                from modules import history_db
                history_db.log_batch_delete(
                    pre_delete_rows, conn=conn, in_transaction=True,
                )
            conn.commit()
            return count

        try:
            total = fts_retry(_run_batch, conn, 'delete_cases_batch')
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    # PU-9: drop every deleted id from the warned-invalid-deadline set
    # so SQLite rowid recycling does not silence diagnostics for new
    # rows that happen to land on the same id.
    for cid in case_ids:
        _warned_invalid_deadline.discard(cid)

    logger.info('delete_cases_batch: %d of %d cases soft-deleted', total, len(case_ids))
    # 2026-04-23 fix: see ``batch_update_field`` — same class of bug.
    # Publish CASE_DELETED from the data layer so server-side event_bus
    # fires regardless of whether the call arrived via RPC.
    if total > 0:
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(Events.CASE_DELETED)
        except Exception as _pub_exc:
            logger.warning(
                'delete_cases_batch: event_bus.publish(CASE_DELETED) '
                'failed: %s', _pub_exc,
            )
    return total


def undelete_cases_batch(case_ids: list[int]) -> int:
    """Reverse a soft-delete for multiple cases (Patch 1, #20)."""
    if not case_ids:
        return 0
    from utils.write_lock import write_lock
    chunk_size = SQLITE_BATCH_CHUNK
    with write_lock:
        conn = get_connection()
        total = 0
        conn.execute('BEGIN IMMEDIATE')
        # DB-06 FIX (2026-04-17): collect restored ids so we can audit
        # each one inside the same transaction. Previously any restore
        # via RPC/script produced no history row.
        restored_ids: list[int] = []
        try:
            for i in range(0, len(case_ids), chunk_size):
                batch = case_ids[i:i + chunk_size]
                placeholders = ','.join('?' for _ in batch)
                # Capture the actually-restored ids first (only rows that
                # had deleted_at != NULL at UPDATE time).
                to_restore = [
                    r[0] for r in conn.execute(
                        f'SELECT id FROM cases '
                        f'WHERE id IN ({placeholders}) AND deleted_at IS NOT NULL',
                        batch,
                    ).fetchall()
                ]
                cursor = conn.execute(
                    f'UPDATE cases SET deleted_at = NULL '
                    f'WHERE id IN ({placeholders}) AND deleted_at IS NOT NULL',
                    batch,
                )
                total += cursor.rowcount
                restored_ids.extend(to_restore)
            # Audit rows inside the same txn so a commit-or-rollback atom
            # covers both the UPDATE and the log.
            # VALIDATION UPDATE (2026-04-17): write via the caller's conn
            # directly (see undelete_case rationale).
            if restored_ids:
                try:
                    from utils.setting_keys import ChangeType as _CT
                    from modules.history_db import current_user as _cu, current_ip as _cip
                    try:
                        _changed_by = _cu.get() or 'System'
                    except LookupError:
                        _changed_by = 'System'
                    try:
                        _ip_addr = _cip.get() or ''
                    except LookupError:
                        _ip_addr = ''
                    for _cid in restored_ids:
                        conn.execute(
                            'INSERT INTO history_log '
                            '(case_id, case_id_snapshot, changed_by, field_name, old_value, '
                            'new_value, change_type, ip_address) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                            (_cid, _cid, _changed_by, '__restored__',
                             'soft-deleted', None, _CT.UPDATE, _ip_addr)
                        )
                except Exception as _audit_exc:
                    # BUG-04 FIX: re-raise so the outer except rolls back
                    # the entire batch UPDATE + any audit rows written so
                    # far. Previously a mid-batch audit failure committed
                    # ALL restores but only audited a prefix of them.
                    logger.error(
                        'undelete_cases_batch: audit rows failed — rolling '
                        'back %d restore(s): %s',
                        len(restored_ids), _audit_exc,
                    )
                    raise
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
    if total:
        logger.info('undelete_cases_batch: %d case(s) restored', total)
    return total


def batch_update_field(case_ids: list[int], field: str, value,
                       *, scope: str | None = None) -> int:
    """Update a single field for multiple cases in one transaction.

    Only whitelisted fields are allowed. Increments version for each case.
    Uses chunked batches (900 per chunk) to stay within SQLite's 999-variable
    limit — same pattern as mark_notified_batch().

    Args:
        case_ids: List of case IDs to update.
        field: The field name to update (must be in _ALLOWED_CASE_FIELDS).
        value: The new value for the field.
        scope: Workspace whose whitelist to validate against. None → active
               scope (F-004 audit fix).

    Returns:
        Number of rows actually updated.

    Raises:
        DatabaseError: If the field is not allowed.
    """
    if field not in _get_allowed_fields(scope):
        raise DatabaseError(f'Field not allowed: {field}')
    if not _SAFE_COL_NAME.match(field):
        raise DatabaseError(f'Unsafe column name rejected: {field!r}')
    if not case_ids:
        return 0

    # F-002 fix: acquire write_lock for standalone mode consistency.
    from utils.write_lock import write_lock
    chunk_size = SQLITE_BATCH_CHUNK  # LO-1: shared constant

    with write_lock:
        conn = get_connection()

        def _run_batch() -> int:
            """Execute the full batch inside a single BEGIN IMMEDIATE transaction.

            Batch 01 / Snake.md 2.2: ``AND deleted_at IS NULL`` prevents
            bulk updates from clobbering tombstones that a concurrent
            soft-delete created mid-selection. Returned count reflects
            live rows only — callers that asserted
            ``count == len(case_ids)`` must tolerate the gap.
            """
            count = 0
            conn.execute('BEGIN IMMEDIATE')
            for i in range(0, len(case_ids), chunk_size):
                batch = case_ids[i:i + chunk_size]
                placeholders = ','.join('?' for _ in batch)
                sql = (
                    f'UPDATE cases SET "{field}" = ?, version = version + 1 '
                    f'WHERE id IN ({placeholders}) AND deleted_at IS NULL'
                )
                params = [value] + list(batch)
                cursor = conn.execute(sql, params)
                count += cursor.rowcount
            conn.commit()
            return count

        try:
            total_count = fts_retry(_run_batch, conn, 'batch_update_field')
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    logger.info('batch_update_field: %s=%r for %d cases (%d updated)',
                 field, value, len(case_ids), total_count)
    # 2026-04-23 fix: publish CASE_UPDATED from inside the data layer so
    # the server-side event_bus fires when the call originated from a
    # client RPC. Without this, the UI layer's local event_bus.publish
    # only reaches the CALLER's process — in client mode the server UI
    # never refreshes after bulk Change Status / Assign Owner. Safe in
    # standalone mode too; the UI-layer publish becomes a harmless
    # duplicate (event_bus subscribers dedupe visually via a short
    # refresh throttle).
    if total_count > 0:
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(Events.CASE_UPDATED)
        except Exception as _pub_exc:
            logger.warning(
                'batch_update_field: event_bus.publish(CASE_UPDATED) '
                'failed: %s', _pub_exc,
            )
    return total_count


# ═══════════════════════════════════════════════════
# Read with computed fields
# ═══════════════════════════════════════════════════

def _build_enriched_cases(rows, *, single_scope: str | None = None) -> list[dict]:
    """Converts SQL rows into list[dict] with computed fields.

    L-1 fix: enrichment is now scope-aware. Each row carries its own
    ``scope`` value (added in v16) and each workspace can map the
    ``deadline`` essential role to a different physical column. The
    previous version resolved one deadline column from the *active*
    scope and applied it to every row, which silently classified
    every row from the non-active scope as ``N/A`` whenever the two
    workspaces used different physical columns — and the notification
    scheduler would silently miss half the cases.

    The fix:
        * Build a ``{scope: deadline_column}`` map up-front for every
          scope present in the row set.
        * For each row, look up the deadline column from its OWN
          ``scope`` value before reading the date string and computing
          ``days_remaining``.
        * Ignore the SQL-computed ``_sql_days_remaining`` for rows
          whose scope did not match the SQL fast-path column. Caller
          guarantees this only happens when ``single_scope`` is set.

    Args:
        rows: SELECT results with JOIN (sqlite3.Row objects).
        single_scope: When the caller knows every row belongs to the
            same scope (the SQL was filtered by ``scope = ?``), pass it
            here so we can keep the ``_sql_days_remaining`` fast path.
            For cross-scope queries (``scope='*'``) leave this ``None``
            and the function will recompute days in Python — slower but
            correct because each row's deadline column may differ.

    Returns:
        List of dicts with computed 'days_remaining' and 'deadline_status'.
    """
    # Read from the single shared cache in logic.py (lazy import avoids
    # circular dependency — logic imports cases_db at module load time).
    # logic._get_thresholds() has its own throttled fallback that returns
    # hardcoded defaults on persistent failure; it never raises. Rows will
    # be classified with those defaults silently if the settings table is
    # unreachable — there is no "thresholds unavailable" banner today.
    from modules import logic
    _thr = logic._get_thresholds()
    danger_threshold = _thr['danger']
    alert_threshold = _thr['alert']

    # L-1 fix: build {scope -> deadline_column} for every scope that
    # actually appears in this row set. For single-scope queries this
    # is a one-entry map; for cross-scope queries it lets us look up
    # the right column for each row individually.
    from modules import column_meta_db
    scopes_present: set[str] = set()
    for r in rows:
        s = r['scope'] if 'scope' in r.keys() else None
        if s:
            scopes_present.add(s)
    if not scopes_present and single_scope:
        scopes_present.add(single_scope)

    dl_by_scope: dict[str, str] = {}
    for s in scopes_present:
        dl_by_scope[s] = column_meta_db.get_essential_mapping(s).get(
            'deadline', 'exp_date',
        )
    # Fall-back column for rows that somehow have an empty scope value
    # (legacy data, raw INSERTs that bypassed insert_case). The active
    # scope's mapping is the safest default — same behaviour as the
    # pre-L-1 code, only used for rows we can't classify by scope.
    _fallback_dl_col = (
        column_meta_db.get_essential_mapping().get('deadline', 'exp_date')
    )

    result: list[dict] = []
    for row in rows:
        case = dict(row)
        # Pop internal SQL-computed field (not exposed to consumers)
        sql_days = case.pop('_sql_days_remaining', None)

        # L-1 fix: resolve the deadline column from the row's own
        # scope, not the active scope.
        row_scope = case.get('scope')
        _dl_col = dl_by_scope.get(row_scope, _fallback_dl_col)

        exp_date_val = case.get(_dl_col)
        case['exp_date_invalid'] = False  # Default to valid

        # The SQL fast path is only safe when (a) we know the caller
        # filtered to a single scope AND (b) the SQL was built with the
        # same column we just resolved for this row. For cross-scope
        # queries (single_scope is None) the SQL computed
        # _sql_days_remaining against ONE column for all rows, so it
        # can be wrong for rows from another scope — recompute in
        # Python instead.
        use_sql_fast_path = (
            single_scope is not None
            and row_scope == single_scope
            and sql_days is not None
        )

        if case.get('exp_date_is_na') or not exp_date_val:
            # No deadline — skip all computation
            case['days_remaining'] = None
        elif use_sql_fast_path:
            # Fast path (F-13): SQL julianday() already computed days_remaining
            # Works for ISO-formatted dates (the majority after write normalization)
            case['days_remaining'] = sql_days
        else:
            # Slow path: cross-scope read OR non-ISO date in DB —
            # parse and diff in Python.
            try:
                parsed = to_date(clean_deadline(exp_date_val))
                if parsed is not None:
                    case['days_remaining'] = days_remaining(parsed)
                else:
                    case['days_remaining'] = None
            except Exception as exc:
                case_id = case.get('id')
                # ME-10: never store ``None`` in the dedup set — it would
                # poison subsequent lookups for every other unidentified
                # row and silently suppress their warnings.
                if case_id is None:
                    # DB-17 FIX (2026-04-17): once-per-session latch for
                    # the NULL-id case. Without it, a corrupt DB with
                    # many NULL-id rows would flood the log on every UI
                    # refresh (which calls get_all_with_status).
                    global _warned_null_id_once
                    if not _warned_null_id_once:
                        _warned_null_id_once = True
                        logger.warning(
                            "Data integrity: invalid %s in case with no id: %s "
                            "— treating as None (further warnings for NULL-id "
                            "rows suppressed this session)",
                            _dl_col, exc,
                        )
                elif case_id not in _warned_invalid_deadline:
                    if len(_warned_invalid_deadline) < _MAX_WARNED_INVALID_DEADLINE:
                        _warned_invalid_deadline.add(case_id)
                    logger.warning(
                        "Data integrity: invalid %s in case id=%s: %s — treating as None",
                        _dl_col, case_id, exc,
                    )
                case['days_remaining'] = None
                case['exp_date_invalid'] = True

        # Calculate deadline_status via classify
        case['deadline_status'] = classify(
            case['days_remaining'],
            bool(case.get('exp_date_is_na')),
            danger_threshold,
            alert_threshold
        )
        result.append(case)

    return result


def get_all_with_status(*, scope: str | None = '*', limit: int | None = None) -> list[dict]:
    """Returns all cases with status data + days_remaining + deadline_status.

    Performs LEFT JOIN with status_types to add status_name, status_color, is_monitored.
    Cases without a status appear with status_name = None.
    Ordered by deadline (nearest first), NULLs last — for single-scope
    queries only; cross-scope queries are returned in id order because
    each scope may use a different physical deadline column.

    Args:
        scope: Workspace filter.
            - ``'*'`` (default) → ALL workspaces. The notification scheduler
              relies on this so deadlines from BOTH the trademarks and the
              law workspace fire alerts regardless of which tab the user
              currently has open. L-1 fix: this path skips the SQL
              ``julianday`` fast path because each row may use a
              different physical deadline column; ``_build_enriched_cases``
              recomputes in Python per row.
            - ``None`` → use the active scope from app_state.
            - explicit string → that scope only.

    Returns:
        List of dicts — each dict contains all cases columns + JOIN columns + computed fields.
    """
    from modules import column_meta_db
    conn = get_connection()

    # R3-3: optional LIMIT cap.
    _limit_clause = ''
    _limit_params: list = []
    if limit is not None and limit > 0:
        _limit_clause = ' LIMIT ?'
        _limit_params = [int(limit)]

    if scope == '*':
        # L-1 fix: cross-scope query — cannot pick a single deadline
        # column safely. Skip the SQL fast path and let
        # ``_build_enriched_cases`` resolve the right column per row.
        # Patch 1 (#20): filter out soft-deleted rows.
        rows = conn.execute(
            'SELECT cases.*, '
            'status_types.name AS status_name, '
            'status_types.color_hex AS status_color, '
            'status_types.is_monitored, '
            'NULL AS _sql_days_remaining '
            'FROM cases '
            'LEFT JOIN status_types ON cases.status_id = status_types.id '
            'WHERE cases.deleted_at IS NULL '
            'ORDER BY cases.id'
            f'{_limit_clause}',
            _limit_params,
        ).fetchall()
        return _build_enriched_cases(rows, single_scope=None)

    # Single-scope path: the deadline column is consistent for every
    # row, so the SQL ``julianday`` fast path is safe.
    target_scope = _resolve_scope(scope)
    _dl_col = _safe_col(
        column_meta_db.get_essential_mapping(target_scope).get('deadline', 'exp_date')
    )
    # Patch 1 (#20): soft-deleted rows hidden from every read.
    rows = conn.execute(
        'SELECT cases.*, '
        'status_types.name AS status_name, '
        'status_types.color_hex AS status_color, '
        'status_types.is_monitored, '
        f'CAST(julianday(cases."{_dl_col}") - julianday(date(\'now\', \'localtime\')) AS INTEGER) '
        f'AS _sql_days_remaining '
        'FROM cases '
        'LEFT JOIN status_types ON cases.status_id = status_types.id '
        'WHERE cases.scope = ? AND cases.deleted_at IS NULL '
        f'ORDER BY cases."{_dl_col}" IS NULL, cases."{_dl_col}"'
        f'{_limit_clause}',
        [target_scope] + _limit_params,
    ).fetchall()
    return _build_enriched_cases(rows, single_scope=target_scope)


def count_cases(*, scope: str | None = '*', include_deleted: bool = False) -> int:
    """Return the number of cases visible under the requested scope.

    Args:
        scope: Workspace filter.
            - ``'*'`` (default) -> count across all workspaces.
            - ``None`` -> active workspace.
            - explicit string -> that workspace only.
        include_deleted: When ``False`` (default), count only live rows
            where ``deleted_at IS NULL``. When ``True``, count both live
            and soft-deleted rows.

    Returns:
        Number of rows matching the requested visibility.
    """
    conn = get_connection()
    conditions: list[str] = []
    params: list = []

    if not include_deleted:
        conditions.append('deleted_at IS NULL')

    if scope != '*':
        conditions.append('scope = ?')
        params.append(_resolve_scope(scope))

    sql = 'SELECT COUNT(*) FROM cases'
    if conditions:
        sql += ' WHERE ' + ' AND '.join(conditions)

    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row is not None else 0


def get_all_keys(*, scope: str | None = None) -> list[dict]:
    """Returns minimal case data for duplicate detection only.

    Fetches the fields required by import_validator.validate() to build
    the existing_keys map: id + the three duplicate-key role columns
    (trademark_name, app_no, country).

    Uses dynamic column names from column_meta_db essential role mappings.
    The returned dicts use the actual DB column names as keys so that
    _make_key() can look them up directly.

    Args:
        scope: Workspace to scan. None → active scope. Duplicate detection
            is per-workspace by design: the same trademark/app/country can
            legitimately exist in BOTH workspaces (the unique index in
            v16 includes scope), so we must only compare against rows in
            the target workspace.

    Returns:
        List of dicts with keys: id, <trademark_col>, <app_col>, <country_col>.
    """
    # L-1 sibling: resolve essential columns against the TARGET scope,
    # not the active scope. The previous code read the active scope's
    # mapping then queried rows from a (possibly different) target
    # scope, so a cross-workspace duplicate check could read the wrong
    # physical columns.
    from modules import column_meta_db
    target_scope = _resolve_scope(scope)
    mapping = column_meta_db.get_essential_mapping(target_scope)
    tm_col = _safe_col(mapping.get('trademark_name', 'mark_text'))
    app_col = _safe_col(mapping.get('app_no', 'app_no'))
    country_col = _safe_col(mapping.get('country', 'country'))

    conn = get_connection()
    # Patch 1 (#20): exclude soft-deleted rows from duplicate detection so
    # an import does not see a ghost case blocking a legitimate re-entry.
    rows = conn.execute(
        f'SELECT id, "{tm_col}", "{app_col}", "{country_col}" '
        f'FROM cases WHERE scope = ? AND deleted_at IS NULL ORDER BY id',
        (target_scope,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_filtered(filters: dict, *, scope: str | None = None, limit: int | None = None) -> list[dict]:
    """Returns filtered cases with status data + computed fields.

    Supported filters:
        - 'status_id' (int): Filter by single status ID.
        - 'status_ids' (list[int]): Filter by multiple status IDs using IN.
        - 'status_names' (list[str]): Filter by multiple status names (STRICT).
        - 'status_name' (str): Filter by single status name (STRICT).
        - 'no_status' (bool): If True, return only cases with no status (status_id IS NULL).
        - 'country' (str): Filter by country exact match.
        - 'search_country' (str): Filter by country subset.
        - 'search' (str): Search in mark_text, app_no, owner_name.
        - 'exp_date_is_na' (int): 0 to exclude N/A, 1 to show N/A only.
        - 'exp_date_from' (str): ISO date string — only cases with exp_date >= this date.
        - 'exp_date_to' (str): ISO date string — only cases with exp_date <= this date.
        - 'column_values' (dict[str, list]): Multi-column IN filter — e.g.
          {'country': ['US', 'UK'], 'logo': [None]}. None in the list means
          "(Blank)" — NULL or empty string. Column names are whitelisted against
          column_meta's allowed fields for the target scope. Not supported with
          scope='*' (column names are per-workspace).
        - 'column_date_ranges' (dict[str, tuple]): Multi-column date BETWEEN
          filter — e.g. {'exp_date': ('2026-01-01', '2026-12-31', False)}. Tuple
          is (from_iso, to_iso, include_blank). Either date can be None (open
          bound). include_blank=True keeps rows with NULL/empty dates. Not
          supported with scope='*'.

    ⚠️ STRICT status filtering behavior:
        'status_name' and 'status_names' filter on status_types.name via
        LEFT JOIN. Cases with status_id IS NULL (no status assigned) and
        cases with a deleted status (orphaned status_id) are EXCLUDED from
        results when any status_name filter is active. This is intentional:
        filtering by a specific status should return only cases explicitly
        assigned to that status.
        To retrieve unassigned cases, use the 'no_status' filter instead.

    Args:
        filters: dict with the requested filters.

    Returns:
        Filtered list of dicts with status data and computed fields.
    """
    # L-1 sibling: ``get_filtered`` is per-workspace by design (the UI
    # main_window calls it with scope=None which resolves to active),
    # so we can safely look up the filter columns against the resolved
    # target scope. The cross-scope path (scope='*') is supported for
    # API completeness but the SQL fast path is only valid when the
    # target scope is a single workspace; for cross-scope queries we
    # fall back to the active scope's deadline column for SQL ordering
    # and let ``_build_enriched_cases`` recompute days per row.

    # F-018 (2026-04-24): fail closed when ``scope='*'`` is combined
    # with ``column_values`` or ``column_date_ranges``. Both filters
    # are physical-column-keyed, and the physical column that serves a
    # given role can differ per workspace (F-010 / F-03 context), so
    # applying either filter across scopes would either miss rows in
    # workspaces that use a different physical column or accidentally
    # match a same-named column that carries different semantics.
    # The pre-fix branches silently skipped the filter blocks — the
    # caller got a broader result set than they asked for with no
    # error. Now we raise at the top of the function so the caller
    # sees the contract, not a fail-open query. If cross-scope column
    # filtering is ever needed, iterate per workspace or run the
    # query once per scope and merge client-side.
    if scope == '*':
        _cv_early = filters.get('column_values')
        _cdr_early = filters.get('column_date_ranges')
        if _cv_early:
            raise DatabaseError(
                "column_values is not supported with scope='*' — the "
                "underlying physical columns can differ per workspace. "
                "Call get_filtered once per scope and merge the results "
                "client-side, or pass scope='trademarks' / scope='law' "
                "explicitly."
            )
        if _cdr_early:
            raise DatabaseError(
                "column_date_ranges is not supported with scope='*' — "
                "the deadline / date columns can map to different "
                "physical columns per workspace. Call get_filtered "
                "once per scope and merge, or pass an explicit scope."
            )

    from modules import column_meta_db
    target_scope = _resolve_scope(scope) if scope != '*' else None
    _filt_mapping = column_meta_db.get_essential_mapping(target_scope)
    _country_col = _safe_col(_filt_mapping.get('country', 'country'))
    _deadline_col = _safe_col(_filt_mapping.get('deadline', 'exp_date'))

    conditions: list[str] = []
    params: list = []

    # Patch 1 (#20): always exclude soft-deleted rows. Inserted as the
    # first condition so the indexed deleted_at filter short-circuits the
    # rest of the WHERE clause.
    conditions.append('cases.deleted_at IS NULL')

    # v16: scope filter — defaults to the active workspace. Pass scope='*'
    # to bypass and search across all workspaces.
    if scope != '*':
        conditions.append('cases.scope = ?')
        params.append(target_scope)

    if 'status_id' in filters:
        conditions.append('cases.status_id = ?')
        params.append(filters['status_id'])

    if filters.get('no_status'):
        conditions.append('cases.status_id IS NULL')

    if 'status_ids' in filters and filters['status_ids']:
        placeholders = ','.join('?' for _ in filters['status_ids'])
        conditions.append(f'cases.status_id IN ({placeholders})')
        params.extend(filters['status_ids'])

    # F-010: under cross-scope queries (scope='*') the resolved
    # ``_country_col`` belongs to the *active* workspace; applying it as
    # a filter silently drops rows from any other workspace whose
    # country role maps to a different physical column. Same root cause
    # as the F-03 fix on the date-range branch below — gate these
    # column-bound filters on the single-scope path. Cross-scope
    # callers that need a country filter should iterate per workspace
    # or query each scope explicitly.
    if 'country' in filters and scope != '*':
        conditions.append(f'cases."{_country_col}" = ?')
        params.append(filters['country'])

    if 'search_country' in filters and scope != '*':
        country_term = f"%{_escape_like(filters['search_country'])}%"
        conditions.append(f'cases."{_country_col}" LIKE ? ESCAPE \'\\\'')
        params.append(country_term)

    if 'exp_date_is_na' in filters:
        conditions.append('cases.exp_date_is_na = ?')
        params.append(filters['exp_date_is_na'])

    # F-03: under cross-scope queries (scope='*') the deadline column
    # resolved above belongs to the *active* workspace — applying it in
    # date-range filters silently drops rows from any other workspace
    # whose deadline role maps to a different physical column. Only
    # apply date-range filters on the single-scope path.
    if 'exp_date_from' in filters and scope != '*':
        conditions.append(f'cases."{_deadline_col}" >= ?')
        params.append(filters['exp_date_from'])

    if 'exp_date_to' in filters and scope != '*':
        conditions.append(f'cases."{_deadline_col}" <= ?')
        params.append(filters['exp_date_to'])

    if 'search' in filters:
        from modules.database import is_fts_available
        # Strip null bytes and non-printable characters to prevent FTS5 query errors
        clean_search = ''.join(c for c in filters['search'] if c.isprintable())
        if is_fts_available() and clean_search and len(clean_search) >= 3:
            # FTS5 trigram: fast indexed substring search, case-insensitive.
            # Requires at least 3 characters — trigram tokenizer splits text
            # into 3-char tokens, so shorter queries return no matches.
            # ⚠️ Escaping: double-quote wrapping handles special FTS5 chars.
            # Depends on cases_fts using tokenize='trigram' (see database.py schema).
            fts_term = '"' + clean_search.replace('"', '""') + '"'
            conditions.append(
                'cases.id IN (SELECT rowid FROM cases_fts WHERE cases_fts MATCH ?)'
            )
            params.append(fts_term)
        elif clean_search:
            # Fallback: LIKE-based search (used when FTS5 is unavailable
            # or when the search term is shorter than 3 characters)
            # Uses dynamic column names from essential role mappings.
            # L-1 sibling: resolve against the target scope so the LIKE
            # query reads the correct physical columns for this
            # workspace.
            #
            # F-010: under cross-scope queries (scope='*') ``target_scope``
            # is None and the mapping falls back to the *active*
            # workspace, so the LIKE search would silently miss rows
            # from any other workspace whose trademark/app columns map
            # to different physical names. Build the OR clause across
            # EVERY scope's essential columns instead. This is the same
            # class of fix the date-range / country filters got above
            # but it MUST find rows here (search is the user's main
            # tool for finding cases) so we expand instead of skipping.
            from modules import column_meta_db
            from modules.database import VALID_SCOPES
            search_term = f"%{_escape_like(clean_search)}%"

            if scope == '*':
                # Collect every scope's trademark/app/owner columns and
                # de-duplicate to keep the SQL clause compact.
                _tm_cols: set[str] = set()
                _app_cols: set[str] = set()
                _owner_present = False
                for _s in VALID_SCOPES:
                    _m = column_meta_db.get_essential_mapping(_s)
                    _tm_cols.add(_safe_col(_m.get('trademark_name', 'mark_text')))
                    _app_cols.add(_safe_col(_m.get('app_no', 'app_no')))
                    if 'owner_name' in column_meta_db.get_user_columns(_s):
                        _owner_present = True
                _search_parts: list[str] = []
                _search_params: list = []
                for _c in sorted(_tm_cols) + sorted(_app_cols):
                    _search_parts.append(f'cases."{_c}" LIKE ? ESCAPE \'\\\'')
                    _search_params.append(search_term)
                if _owner_present:
                    _search_parts.append("cases.owner_name LIKE ? ESCAPE '\\'")
                    _search_params.append(search_term)
                conditions.append(f'({" OR ".join(_search_parts)})')
                params.extend(_search_params)
            else:
                _mapping = column_meta_db.get_essential_mapping(target_scope)
                _tm = _safe_col(_mapping.get('trademark_name', 'mark_text'))
                _app = _safe_col(_mapping.get('app_no', 'app_no'))
                _search_parts = [
                    f'cases."{_tm}" LIKE ? ESCAPE \'\\\'',
                    f'cases."{_app}" LIKE ? ESCAPE \'\\\'',
                ]
                _search_params = [search_term, search_term]
                _user_cols = set(column_meta_db.get_user_columns(target_scope))
                if 'owner_name' in _user_cols:
                    _search_parts.append("cases.owner_name LIKE ? ESCAPE '\\'")
                    _search_params.append(search_term)
                conditions.append(f'({" OR ".join(_search_parts)})')
                params.extend(_search_params)

    # STRICT: filters on status_types.name via LEFT JOIN.
    # Cases with status_id IS NULL are excluded automatically
    # because NULL = 'value' is always FALSE in SQL.
    # This is intentional — see docstring for details.
    if 'status_name' in filters:
        conditions.append('status_types.name = ?')
        params.append(filters['status_name'])

    # STRICT: same behavior for list of status names.
    if 'status_names' in filters and filters['status_names']:
        placeholders = ','.join('?' for _ in filters['status_names'])
        conditions.append(f'status_types.name IN ({placeholders})')
        params.extend(filters['status_names'])

    # Smart multi-column filter (DONIG.md §4.1): per-column IN clause with
    # "(Blank)" bucket for NULL / empty string. Column names are validated
    # against the target scope's allowed fields so user-supplied keys cannot
    # inject SQL. Cross-scope (scope='*') is refused because column identity
    # isn't portable across workspaces — the caller should narrow scope first.
    #
    # Special case: ``status_name`` is a virtual UI column backed by the
    # LEFT JOIN on status_types.name (not in column_meta / cases table).
    # We translate it to a status_types.name IN (...) predicate, with
    # ``None`` in the list meaning "unassigned" (cases.status_id IS NULL)
    # — unlike the STRICT ``status_names`` key which excludes NULL.
    _cv = filters.get('column_values')
    if _cv and scope != '*':
        _allowed_cols = column_meta_db.get_allowed_fields(target_scope)
        for _col, _vals in _cv.items():
            if not _vals:
                continue  # empty list = no filter for this column
            if _col == 'status_name':
                _nonnull = [v for v in _vals if v is not None]
                _has_blank = any(v is None for v in _vals)
                _parts: list[str] = []
                if _nonnull:
                    _placeholders = ','.join('?' for _ in _nonnull)
                    _parts.append(
                        f'status_types.name IN ({_placeholders})'
                    )
                    params.extend(_nonnull)
                if _has_blank:
                    _parts.append('cases.status_id IS NULL')
                if _parts:
                    conditions.append(f'({" OR ".join(_parts)})')
                continue
            if _col not in _allowed_cols:
                raise DatabaseError(
                    f'column_values: unknown column {_col!r} for scope '
                    f'{target_scope!r}'
                )
            _safe = _safe_col(_col)
            _nonnull = [v for v in _vals if v is not None]
            _has_blank = any(v is None for v in _vals)
            _parts: list[str] = []
            if _nonnull:
                _placeholders = ','.join('?' for _ in _nonnull)
                _parts.append(f'cases."{_safe}" IN ({_placeholders})')
                params.extend(_nonnull)
            if _has_blank:
                _parts.append(
                    f'cases."{_safe}" IS NULL OR cases."{_safe}" = \'\''
                )
            if _parts:
                conditions.append(f'({" OR ".join(_parts)})')

    # Smart date-range filter for date columns. Tuple shape:
    # (from_iso | None, to_iso | None, include_blank: bool).
    _cdr = filters.get('column_date_ranges')
    if _cdr and scope != '*':
        _allowed_cols = column_meta_db.get_allowed_fields(target_scope)
        for _col, _range in _cdr.items():
            if not _range:
                continue
            if _col not in _allowed_cols:
                raise DatabaseError(
                    f'column_date_ranges: unknown column {_col!r} for scope '
                    f'{target_scope!r}'
                )
            _safe = _safe_col(_col)
            _from, _to, _include_blank = (list(_range) + [None, None, False])[:3]
            _range_parts: list[str] = []
            if _from:
                _range_parts.append(f'cases."{_safe}" >= ?')
                params.append(_from)
            if _to:
                _range_parts.append(f'cases."{_safe}" <= ?')
                params.append(_to)
            if _range_parts:
                _range_clause = ' AND '.join(_range_parts)
                if _include_blank:
                    conditions.append(
                        f'(({_range_clause}) OR cases."{_safe}" IS NULL '
                        f'OR cases."{_safe}" = \'\')'
                    )
                else:
                    conditions.append(f'({_range_clause})')
            elif _include_blank:
                # Only blank requested (no date bounds) → return only blanks.
                conditions.append(
                    f'(cases."{_safe}" IS NULL OR cases."{_safe}" = \'\')'
                )

    where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ''

    conn = get_connection()

    # F-03: for cross-scope queries the deadline column is not
    # consistent across rows, so neither the SQL julianday() fast path
    # nor an ORDER BY on that column is safe. Fall back to ordering by
    # cases.id and let ``_build_enriched_cases`` recompute days per row.
    if scope == '*':
        _select_days = 'NULL AS _sql_days_remaining '
        _order_by = 'ORDER BY cases.id'
    else:
        _select_days = (
            f'CAST(julianday(cases."{_deadline_col}") - '
            f'julianday(date(\'now\', \'localtime\')) AS INTEGER) '
            f'AS _sql_days_remaining '
        )
        _order_by = (
            f'ORDER BY cases."{_deadline_col}" IS NULL, '
            f'cases."{_deadline_col}"'
        )

    # R3-3: optional LIMIT cap. The api_client proxy injects a default
    # (default_query_limit, 2000) for client-mode reads so first-launch
    # payloads stay under ~4 MB. None = unlimited (legacy behaviour).
    _limit_clause = ''
    _limit_params: list = []
    if limit is not None and limit > 0:
        _limit_clause = ' LIMIT ?'
        _limit_params = [int(limit)]

    # F-07: wrap in fts_retry so a transient FTS index desync doesn't blow
    # up the main list view. fts_retry rebuilds the index and retries once.
    def _do_query():
        return conn.execute(
            'SELECT cases.*, '
            'status_types.name AS status_name, '
            'status_types.color_hex AS status_color, '
            'status_types.is_monitored, '
            f'{_select_days}'
            'FROM cases '
            'LEFT JOIN status_types ON cases.status_id = status_types.id'
            f'{where_clause} '
            f'{_order_by}'
            f'{_limit_clause}',
            params + _limit_params
        ).fetchall()

    rows = fts_retry(_do_query, conn, 'get_filtered')
    # L-1 fix: pass single_scope so the SQL fast path can be trusted
    # when the caller filtered to a specific workspace; for cross-scope
    # filters (scope='*') leave it ``None`` so the per-row Python path
    # picks the correct deadline column.
    return _build_enriched_cases(rows, single_scope=target_scope)


# ─────────────────────────────────────────────────────────────────────
# Smart filter: distinct values per column (DONIG.md §4.1)
# ─────────────────────────────────────────────────────────────────────
def get_distinct_column_values(
    column_name: str,
    *,
    scope: str | None = None,
    other_filters: dict | None = None,
) -> list:
    """Return the sorted distinct values of ``column_name`` among live cases.

    Powers the per-column filter popup (funnel on table headers). Supports
    cascading: when ``other_filters`` is provided, the distinct query applies
    those predicates so only values that coexist with the current filter
    state are returned.

    Args:
        column_name: Physical column name. Must be in the target scope's
            allowed fields — otherwise ``DatabaseError``. This is the
            whitelist-vs-injection defense; don't skip it.
        scope: Workspace scope. ``None`` → active scope via
            ``_resolve_scope``. ``'*'`` is NOT supported — column identity is
            per-workspace and pooling distinct values across scopes would
            mix apples and oranges.
        other_filters: Any subset of the filter dict accepted by
            ``get_filtered``. Used as AND predicates for cascading. The
            caller MUST NOT include ``column_values[column_name]`` or
            ``column_date_ranges[column_name]`` in this dict — the popup's
            own selection must not narrow its own value list (otherwise
            unticking a value would make it vanish). Strip before calling.

    Returns:
        List of values ordered case-insensitively, ascending. At most one
        element is ``None`` — the "(Blank)" bucket, emitted only when at
        least one NULL or empty-string value exists for that column. The
        None element, if present, sits at the end of the list.

    Raises:
        DatabaseError: if ``scope='*'`` or if the column isn't whitelisted.
    """
    if scope == '*':
        raise DatabaseError(
            'get_distinct_column_values: cross-scope not supported — '
            'column identity is per-workspace'
        )
    from modules import column_meta_db as _cm
    target_scope = _resolve_scope(scope)

    # status_name is a virtual UI column backed by the LEFT JOIN on
    # status_types.name. It is NOT in column_meta, so the allowed-fields
    # gate must step aside; the special SELECT below runs the JOIN.
    is_status_virtual = (column_name == 'status_name')
    if not is_status_virtual and column_name not in _cm.get_allowed_fields(target_scope):
        raise DatabaseError(
            f'get_distinct_column_values: column {column_name!r} not in '
            f'allowed fields for scope {target_scope!r}'
        )
    safe_col = _safe_col(column_name) if not is_status_virtual else 'status_name'

    # Cascading predicates. We reuse get_filtered's WHERE-building logic by
    # constructing a throwaway SELECT that returns only rowids — but doing
    # it inline keeps us independent of get_filtered's column-bound ORDER
    # BY and JOINs (neither of which this query needs). The set of filter
    # keys we honor here intentionally mirrors get_filtered so the popup
    # sees the same universe the table will see.
    conditions: list[str] = ['cases.deleted_at IS NULL', 'cases.scope = ?']
    params: list = [target_scope]

    of = other_filters or {}

    # Status (same semantics as get_filtered).
    if 'status_id' in of:
        conditions.append('cases.status_id = ?')
        params.append(of['status_id'])
    if of.get('no_status'):
        conditions.append('cases.status_id IS NULL')
    if 'status_ids' in of and of['status_ids']:
        _ph = ','.join('?' for _ in of['status_ids'])
        conditions.append(f'cases.status_id IN ({_ph})')
        params.extend(of['status_ids'])

    # column_values on OTHER columns (caller already stripped self).
    # Track whether we need the status_types JOIN so the WHERE clause can
    # reference status_types.name. Initialized outside the ``if _cv`` block
    # because the SQL assembly below reads it unconditionally.
    _status_join_needed = False
    _cv = of.get('column_values')
    if _cv:
        _allowed_cols = _cm.get_allowed_fields(target_scope)
        for _c, _vals in _cv.items():
            if _c == column_name:
                continue  # defensive: don't let caller's mistake narrow self
            if not _vals:
                continue
            if _c == 'status_name':
                # Special-case: virtual column backed by status_types JOIN.
                _nonnull = [v for v in _vals if v is not None]
                _has_blank = any(v is None for v in _vals)
                _parts: list[str] = []
                if _nonnull:
                    _ph = ','.join('?' for _ in _nonnull)
                    _parts.append(f'status_types.name IN ({_ph})')
                    params.extend(_nonnull)
                if _has_blank:
                    _parts.append('cases.status_id IS NULL')
                if _parts:
                    conditions.append(f'({" OR ".join(_parts)})')
                    _status_join_needed = True
                continue
            if _c not in _allowed_cols:
                continue
            _s = _safe_col(_c)
            _nonnull = [v for v in _vals if v is not None]
            _has_blank = any(v is None for v in _vals)
            _parts: list[str] = []
            if _nonnull:
                _ph = ','.join('?' for _ in _nonnull)
                _parts.append(f'cases."{_s}" IN ({_ph})')
                params.extend(_nonnull)
            if _has_blank:
                _parts.append(f'cases."{_s}" IS NULL OR cases."{_s}" = \'\'')
            if _parts:
                conditions.append(f'({" OR ".join(_parts)})')

    # column_date_ranges on OTHER columns.
    _cdr = of.get('column_date_ranges')
    if _cdr:
        _allowed_cols = _cm.get_allowed_fields(target_scope)
        for _c, _rng in _cdr.items():
            if _c == column_name or not _rng or _c not in _allowed_cols:
                continue
            _s = _safe_col(_c)
            _from, _to, _include_blank = (list(_rng) + [None, None, False])[:3]
            _rp: list[str] = []
            if _from:
                _rp.append(f'cases."{_s}" >= ?')
                params.append(_from)
            if _to:
                _rp.append(f'cases."{_s}" <= ?')
                params.append(_to)
            if _rp:
                _rc = ' AND '.join(_rp)
                if _include_blank:
                    conditions.append(
                        f'(({_rc}) OR cases."{_s}" IS NULL '
                        f'OR cases."{_s}" = \'\')'
                    )
                else:
                    conditions.append(f'({_rc})')
            elif _include_blank:
                conditions.append(
                    f'(cases."{_s}" IS NULL OR cases."{_s}" = \'\')'
                )

    # Free-text search (FTS or LIKE) — mirrors get_filtered so the popup's
    # value list matches what would end up in the table.
    _search = of.get('search')
    if _search:
        from modules.database import is_fts_available
        clean = ''.join(c for c in _search if c.isprintable())
        if is_fts_available() and len(clean) >= 3:
            fts_term = '"' + clean.replace('"', '""') + '"'
            conditions.append(
                'cases.id IN (SELECT rowid FROM cases_fts WHERE '
                'cases_fts MATCH ?)'
            )
            params.append(fts_term)
        elif clean:
            _map = _cm.get_essential_mapping(target_scope)
            _tm = _safe_col(_map.get('trademark_name', 'mark_text'))
            _app = _safe_col(_map.get('app_no', 'app_no'))
            term = f'%{_escape_like(clean)}%'
            conditions.append(
                f'(cases."{_tm}" LIKE ? ESCAPE \'\\\' OR '
                f'cases."{_app}" LIKE ? ESCAPE \'\\\')'
            )
            params.extend([term, term])

    where = ' WHERE ' + ' AND '.join(conditions)
    conn = get_connection()

    if is_status_virtual:
        sql = (
            'SELECT DISTINCT status_types.name AS v FROM cases '
            'LEFT JOIN status_types ON cases.status_id = status_types.id'
            f'{where}'
        )
    else:
        # Pull the JOIN in when cascading filters include a status_name
        # predicate so the resulting WHERE can reference status_types.name.
        _join = (
            ' LEFT JOIN status_types ON cases.status_id = status_types.id'
            if _status_join_needed else ''
        )
        sql = (
            f'SELECT DISTINCT cases."{safe_col}" AS v FROM cases'
            f'{_join}{where}'
        )

    def _do():
        return conn.execute(sql, params).fetchall()

    rows = fts_retry(_do, conn, 'get_distinct_column_values')

    # Collapse NULL and empty-string into a single (Blank) bucket. Sort
    # strings case-insensitively, keep None at the tail so the UI renders
    # "(Blank)" last.
    has_blank = False
    text_values: list[str] = []
    for r in rows:
        v = r[0]
        if v is None or (isinstance(v, str) and v.strip() == ''):
            has_blank = True
        else:
            text_values.append(str(v))
    text_values.sort(key=lambda s: s.casefold())
    return text_values + ([None] if has_blank else [])


# ═══════════════════════════════════════════════════
# Notification management — Batch + Atomic
# ═══════════════════════════════════════════════════

def mark_notified(case_id: int) -> None:
    """Records notified_today=1 for a single case.

    ME-7: verifies the row actually existed. Without this check, marking a
    deleted case was silently treated as success — inconsistent with
    ``mark_notified_batch`` which already enforces an all-or-nothing
    guarantee on rowcount.

    F-011 (2026-04-22): ``AND deleted_at IS NULL`` added to the UPDATE.
    A soft-deleted case physically exists (tombstone with ``deleted_at``
    populated); without this filter the UPDATE matched the tombstone and
    rowcount reported success, so the rollback-on-race contract this
    docstring advertises was a lie. The scheduler then queued a
    notification for a case the user had just deleted.

    Args:
        case_id: Case identifier.

    Raises:
        DatabaseError: If the case no longer exists or has been
            soft-deleted. The transaction is rolled back; the database is
            unchanged.
    """
    # DB-02 FIX (2026-04-17): acquire the shared write_lock before opening
    # BEGIN IMMEDIATE. Previously this function opened a writer transaction
    # directly, violating the lock-ordering contract in utils/write_lock.py
    # and causing occasional 'database is locked' errors when the scheduler
    # cycle raced concurrent imports/RPC writes. write_lock is an RLock,
    # so re-entry via the RPC dispatcher path (which also holds the lock)
    # is safe.
    from utils import write_lock as _wl
    with _wl.write_lock:
        today_local = date.today().isoformat()
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            cursor = conn.execute(
                'UPDATE cases SET notified_today = 1, last_notified = ? '
                'WHERE id = ? AND deleted_at IS NULL',
                (today_local, case_id),
            )
            if cursor.rowcount == 0:
                conn.rollback()
                raise DatabaseError(
                    f'mark_notified: case id={case_id} no longer exists '
                    f'or was soft-deleted (race between fetch and mark) '
                    f'— rolled back.'
                )
            conn.commit()
        except DatabaseError:
            raise
        except Exception:
            conn.rollback()
            raise


def mark_notified_batch(case_ids: list[int]) -> None:
    """Records notified_today=1 for a group of cases in a single transaction.

    Uses BEGIN IMMEDIATE to prevent deadlock with main thread.
    If the operation fails — including a partial-match between requested
    IDs and actually-updated rows — the entire transaction is rolled back
    and DatabaseError is raised. The caller (logic.get_cases_to_notify)
    catches this and skips the cycle so no inconsistent state ever leaks
    to the queue: either every requested case is marked, or none.

    SQLite limits the number of variables to 999. To bypass this limit,
    the update is executed in sequential batches (chunks). rowcount is
    verified against the chunk size after each chunk so a deleted case
    (race between get_all_with_status() and mark_notified_batch()) is
    detected immediately instead of being silently dropped.

    F-011 (2026-04-22): ``AND deleted_at IS NULL`` added to the UPDATE.
    Rationale: ``get_cases_to_notify`` selects only live rows, but between
    the SELECT and this UPDATE the user can soft-delete a case via the UI
    or RPC. A soft-deleted case still physically exists (the tombstone is
    kept so the Undo window works), so without this filter the UPDATE
    matched the tombstone and rowcount equaled len(batch) even when a
    race occurred — the all-or-nothing contract above was silently
    broken and the deleted case was queued to the user anyway.

    ═══ CRITICAL INVARIANT (F-011) ═══
    The UPDATE WHERE-clause MUST include ``AND deleted_at IS NULL``. This
    is not a style choice — it is the predicate that makes rowcount an
    honest signal of live-row matches. If a future refactor removes this
    filter:
      * the tombstone race returns silently,
      * the existing rowcount-mismatch → rollback chain never fires
        (because rowcount will equal len(batch) on tombstones),
      * the caller queues notifications for deleted cases.

    The transaction + rollback + early-break machinery below is LOAD-
    BEARING only together with the predicate. Do not split them.
    ═══════════════════════════════════

    Args:
        case_ids: List of case identifiers.

    Raises:
        DatabaseError: If any requested ID could not be marked (missing
            or soft-deleted). The transaction has been rolled back; the
            database is unchanged.
    """
    if not case_ids:
        return

    # DB-02 FIX (2026-04-17): acquire write_lock before BEGIN IMMEDIATE.
    # See mark_notified() for rationale.
    from utils import write_lock as _wl
    with _wl.write_lock:
        # Use Python's local date — consistent with date.today() used in
        # _daily_reset(). SQLite's date("now") returns UTC which can differ
        # from local time near midnight, causing missed or duplicate notifications.
        today_local = date.today().isoformat()
        chunk_size = SQLITE_BATCH_CHUNK  # LO-1: shared constant
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')

            missing_total = 0
            for i in range(0, len(case_ids), chunk_size):
                batch = case_ids[i:i + chunk_size]
                placeholders = ','.join('?' for _ in batch)
                cursor = conn.execute(
                    f'UPDATE cases SET notified_today = 1, '
                    f'last_notified = ? '
                    f'WHERE id IN ({placeholders}) '
                    f'AND deleted_at IS NULL',
                    [today_local, *batch]
                )
                # All-or-nothing guarantee: if a row is missing (deleted between
                # the read and the mark), abort the whole batch instead of
                # leaving the queue thinking everything was marked successfully.
                if cursor.rowcount != len(batch):
                    missing_total = len(batch) - cursor.rowcount
                    # PU-10: stop iterating as soon as we know the batch
                    # will be rolled back. The previous loop kept executing
                    # additional UPDATE chunks (potentially thousands of
                    # rows) only to throw all that I/O away when the
                    # ``raise`` below tripped the rollback. Breaking early
                    # cuts wasted writes by an order of magnitude on large
                    # cycles.
                    break

            if missing_total > 0:
                raise DatabaseError(
                    f'mark_notified_batch: {missing_total} of {len(case_ids)} '
                    f'requested case(s) no longer exist or were soft-deleted '
                    f'— rolling back. Cases were likely deleted between '
                    f'fetch and mark.'
                )

            conn.commit()
        except Exception:
            conn.rollback()
            raise


def unmark_notified_batch(case_ids: list[int]) -> None:
    """Roll back notified_today=1 for a group of cases (C-1 rollback path).

    Used by logic.get_cases_to_notify() when the notification queue is full
    after mark_notified_batch() has already written notified_today=1.
    Without this rollback, those cases would be silently lost — DB says
    "notified" but the user never saw the notification.

    F-005 fix: only roll back ``notified_today``. The previous version
    also reset ``last_notified = NULL``, which silently destroyed the
    cumulative "date this case was last successfully notified, ever"
    history for any case that had been notified on a previous day. The
    rollback path only needs to undo today's mark; it must not erase
    legitimate historical state. The slightly-optimistic ``last_notified``
    value (today, even though the user never saw the notification) is
    acceptable — that field is informational and the next successful
    notification will overwrite it correctly.
    """
    if not case_ids:
        return
    # DB-02 FIX (2026-04-17): acquire write_lock before BEGIN IMMEDIATE.
    from utils import write_lock as _wl
    with _wl.write_lock:
        chunk_size = SQLITE_BATCH_CHUNK  # LO-1: shared constant
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            for i in range(0, len(case_ids), chunk_size):
                batch = case_ids[i:i + chunk_size]
                placeholders = ','.join('?' for _ in batch)
                conn.execute(
                    f'UPDATE cases SET notified_today = 0 '
                    f'WHERE id IN ({placeholders})',
                    list(batch),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def atomic_reset_notified(today: str) -> None:
    """Atomic operation: reset notified_today=0 for all cases + update last_reset_date.

    Uses BEGIN IMMEDIATE to prevent deadlock.
    Either both succeed or both fail.

    ⚠️ Architectural exception: This function writes to app_settings (not only cases)
    to guarantee atomicity — splitting it into two files breaks atomicity.

    Args:
        today: Today's date in ISO format (example: '2026-02-27').

    F-12 / Batch 07 (Snake.md 6.4+6.5): invocation contract relaxed.

    The legacy contract required the MAIN THREAD. The reason — a
    thread-local connection + double-held cycle+writer locks — is no
    longer load-bearing now that:
      * batch 01 folded ``write_lock`` INSIDE this function so the
        lock-ordering contract is enforced unconditionally, and
      * batch 03 added a midnight ``CronTrigger`` that ALREADY
        marshals via event_bus to the main thread before calling us.

    The main-thread assertion was blocking the correct architectural
    fix: a scheduler worker thread calling us directly (instead of
    jumping through event_bus) is now fine because:
      1. we self-acquire ``write_lock`` (RLock, reentrant);
      2. ``_cycle_lock`` is acquired under it, preserving lock order;
      3. SQLite's writer lock is taken by BEGIN IMMEDIATE, not the
         thread-local connection.

    We KEEP a soft warning so any surprising non-main-thread caller
    is still visible in logs — useful forensic signal, not a crash.
    """
    import threading as _threading
    if _threading.current_thread() is not _threading.main_thread():
        logger.info(
            'atomic_reset_notified: called from non-main thread (%s) — '
            'permitted as of batch 07 (write_lock is self-acquired).',
            _threading.current_thread().name,
        )
    # Batch 01 / Snake.md 2.9: fold write_lock INSIDE the function so the
    # documented lock-ordering contract (write_lock → _cycle_lock) is
    # enforced automatically for every caller. RLock is reentrant, so
    # callers that already hold write_lock (future scheduler cron path)
    # pay no extra cost.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        # C-2: hold the cycle lock so a check cycle running concurrently cannot
        # mark notifications across the midnight boundary.
        with _cycle_lock:
            try:
                conn.execute('BEGIN IMMEDIATE')
                # ─────────────────────────────────────────────────────────
                # SCH-01 FIX (2026-04-17): idempotent guard. Two code paths
                # race at midnight: (a) the APScheduler cron trigger at
                # 00:05 local, and (b) main._daily_reset observing the
                # date roll via the Qt tick. Both call us. The previous
                # guard was a check-then-act on ``LAST_RESET_DATE`` OUTSIDE
                # the DB transaction — under concurrent invocation both
                # callers saw the old date, both ran the UPDATE, and the
                # second INSERT...ON CONFLICT happily clobbered the first.
                # Harmless per se, but it meant the cycle ran twice,
                # doubling SQLite write load at the worst possible moment
                # (when the server is also flushing WAL after the day's
                # accumulation). Now we check LAST_RESET_DATE INSIDE
                # BEGIN IMMEDIATE: the second caller reads the just-
                # committed value and short-circuits without re-issuing
                # the UPDATE on ``cases``.
                # ─────────────────────────────────────────────────────────
                _cur = conn.execute(
                    'SELECT value FROM app_settings WHERE key = ?',
                    (SystemKeys.LAST_RESET_DATE,),
                ).fetchone()
                if _cur is not None and _cur[0] == today:
                    # Another caller already reset for this date — idempotent
                    # skip. Commit (no-op) to release BEGIN IMMEDIATE cleanly.
                    conn.commit()
                    logger.info(
                        'atomic_reset_notified: %s already recorded — '
                        'skipping duplicate reset (idempotent).', today,
                    )
                    return
                # Batch 01 / Snake.md 2.9: tombstones must stay untouched
                # so a restored case's ``notified_today`` reflects its
                # pre-delete state. Without the filter, a purge-then-
                # undelete sequence would resurface with a clean flag and
                # spam the user.
                conn.execute(
                    'UPDATE cases SET notified_today = 0 WHERE deleted_at IS NULL'
                )
                # DB-14 FIX (2026-04-17): UPSERT instead of bare UPDATE.
                # If ``insert_defaults`` had failed (disk full, migration
                # half-run), the LAST_RESET_DATE row was absent and the
                # UPDATE silently affected 0 rows, letting _daily_reset
                # re-fire every tick while thinking it had succeeded.
                conn.execute(
                    'INSERT INTO app_settings (key, value) VALUES (?, ?) '
                    'ON CONFLICT(key) DO UPDATE SET value = excluded.value',
                    (SystemKeys.LAST_RESET_DATE, today)
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        # H-1 (revert of G-6): clear dead-letter AFTER successful commit.
        # If we cleared before commit and the commit then failed, the
        # rollback would leave DB rows at notified_today=1 while the
        # in-memory dead-letter was empty — silent permanent loss until
        # next midnight reset. Clearing post-commit is best-effort: in the
        # super-rare case where this raises, the next cycle will see those
        # IDs in the dead-letter set and re-deliver them, which is benign
        # because their DB rows are now notified_today=0 anyway.
        # F-13: both cleanups are best-effort post-commit work.
        try:
            _warned_invalid_deadline.clear()
            from modules import logic
            logic.reset_dead_letter()
        except Exception as exc:
            logger.warning('atomic_reset_notified: post-commit cleanup failed: %s', exc)
        logger.info('Daily reset completed for %s', today)


def reset_all() -> None:
    """Reset notified_today=0 for all cases (manual/testing use)."""
    # DB-02 FIX (2026-04-17): acquire write_lock before BEGIN IMMEDIATE.
    from utils import write_lock as _wl
    with _wl.write_lock:
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('UPDATE cases SET notified_today = 0')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
