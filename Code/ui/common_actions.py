"""
ui/common_actions.py
═════════════════════════════════════════════════════════════════════════════
Shared actions for the UI layer (e.g., delete confirmation).
Centralizes logic that can be triggered from multiple places (context menu, keyboard shortcuts).
"""

import logging
import threading

from PyQt6.QtWidgets import QMessageBox, QWidget

from modules import cases_db, history_db, column_meta_db
from utils import event_bus
from utils.exceptions import DatabaseError
from utils.setting_keys import ChangeType, Events

logger = logging.getLogger(__name__)

# F-12: real lock guarding the delete reentrancy guards. The previous
# `getattr(fn, "_is_running")` flag was a TOCTOU race when invoked from
# event_bus callbacks dispatched outside the main GUI thread.
_delete_lock = threading.Lock()

def confirm_and_delete(case: dict, parent: QWidget) -> bool:
    """Prompt the user for confirmation and delete the case if confirmed.

    Args:
        case: The case dictionary containing at least 'id' and optionally 'mark_text'.
        parent: The parent QWidget for the message box.

    Returns:
        True if the case was deleted, False if canceled or failed.

    F-36 fix (2026-04-19): the ``_delete_lock`` now wraps ONLY the DB
    write portion (delete_case + history_db.log + event publish), NOT
    the user-facing confirmation modal. Pre-fix: holding the lock across
    the modal blocked every other window's delete UI for as long as the
    user contemplated their decision — the secondary windows silently
    returned False with no UI feedback ("phantom-dead button"). The DB
    layer's own write_lock + DatabaseError handling cover the "two windows
    delete the same case" race, so this lock only needs to serialise the
    CRITICAL SECTION proper.
    """
    case_id = None
    name = '<unknown>'

    # ── Pre-modal: resolve case_id + name (cheap, no DB writes) ──────────
    case_id = case.get('id') if isinstance(case, dict) else None
    if not case_id:
        return False

    # F-008: resolve the trademark column from the case's OWN scope so
    # the confirmation dialog shows the recognisable name even when the
    # workspace renamed the trademark column. Falls back to mark_text and
    # then to "#<id>" so the dialog never displays an empty string.
    try:
        tm_col = column_meta_db.get_column_for_role_safe(
            'trademark_name', scope=case.get('scope'),
        )
    except Exception:
        tm_col = 'mark_text'
    name = case.get(tm_col) or case.get('mark_text') or f"#{case_id}"

    # ── Modal confirmation — NO LOCK held ────────────────────────────────
    # Multiple confirm dialogs across windows are now allowed. The DB-level
    # write_lock (inside cases_db.delete_case) + the catch on DatabaseError
    # below handle the race where two users actually click Yes on the same
    # case at the same time.
    #
    # Batch 09 / Snake.md 5.5: explicit Yes | No with default=No so
    # Enter/Space on an unfocused dialog does NOT delete the case.
    reply = QMessageBox.question(
        parent,
        'Confirm Delete',
        f'Are you sure you want to delete the case "{name}"?\n\nThis action cannot be undone.',
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if reply != QMessageBox.StandardButton.Yes:
        return False

    # ── Critical section — lock guards ONLY the write + audit + publish ─
    # F-36 fix: lock acquired AFTER the modal so it never wraps user think
    # time. F-12 (reentrancy guard) preserved by the same lock — concurrent
    # writes still serialise here.
    #
    # F-36 patch (2026-04-19): brief retry with timeout instead of
    # ``blocking=False``. Pre-patch: a tight race where another window
    # was mid-delete-write when the user clicked Yes here returned False
    # immediately, forcing the user to retry manually. Post-patch: 0.5s
    # blocking acquire absorbs the typical write window (DB writes for a
    # single delete are ~10ms) — the user's click "just works" most of
    # the time, while a genuinely-stuck lock still surfaces the visible
    # dialog instead of waiting forever.
    if not _delete_lock.acquire(blocking=True, timeout=0.5):
        QMessageBox.information(
            parent,
            'Delete In Progress',
            f'Another delete is currently being processed. '
            f'Please try deleting "{name}" again in a moment.',
        )
        return False

    # F-22: wrap the rest in try/finally so any exception cannot leak
    # the delete lock and silently disable every future delete.
    try:

        # PU-2: Delete FIRST, then log the audit entry.
        # Patch 1 (#20): delete_case now soft-deletes and returns a
        # snapshot. A ``None`` return means the row was already soft-
        # deleted by another window — treat it the same as the pre-#20
        # "already deleted" path.
        try:
            snapshot = cases_db.delete_case(case_id)
        except DatabaseError as exc:
            logger.info(
                'confirm_and_delete: case #%d already absent (%s)',
                case_id, exc,
            )
            QMessageBox.information(
                parent,
                'Already Deleted',
                f'Case "{name}" no longer exists — '
                f'it may have been deleted by another window.',
            )
            return False
        if snapshot is None:
            QMessageBox.information(
                parent,
                'Already Deleted',
                f'Case "{name}" was already deleted.',
            )
            return False
        logger.info('Case soft-deleted via central action: "%s" (#%d)', name, case_id)

        # Log AFTER successful delete. ``case_id`` is still valid (the
        # row is only soft-deleted), so the FK stays live — history
        # queries keep pointing at the row until the 30-day purge.
        history_db.log(
            case_id=case_id,
            field_name=None,
            old_value=f'#{case_id} {name}',
            new_value=None,
            change_type=ChangeType.DELETE,
        )

        # Patch 1 (#20): DO NOT delete the attachment folder here.
        # The scheduled purge (modules.scheduler._run_purge_deletions)
        # removes it when the 30-day retention expires. Keeping the
        # folder lets Undo restore the case with its files intact.

        # Publish event — the table will refresh and the row will vanish.
        event_bus.publish(Events.CASE_DELETED)

        # Patch 1 (#20): offer an Undo toast on the top-level window.
        try:
            from ui.undo_toast import UndoToast

            def _undo() -> None:
                if cases_db.undelete_case(case_id):
                    history_db.log(
                        case_id=case_id,
                        field_name=None,
                        old_value=None,
                        new_value=f'#{case_id} {name}',
                        change_type=ChangeType.UPDATE,
                    )
                    # error.md #27: publish ``CASE_RESTORED`` (not
                    # ``CASE_ADDED``). The case already existed —
                    # emitting CASE_ADDED confused the change_log
                    # protocol: other clients received an "insert" event
                    # for a row that was already in their cache,
                    # triggering duplicate-row UI glitches. Semantically
                    # the restore is closer to UPDATE (matches what
                    # history_log records above) so we give it its own
                    # distinct event kind and leave CASE_ADDED for truly
                    # new rows.
                    event_bus.publish(Events.CASE_RESTORED, {'id': case_id})
                    logger.info('Case restored via undo: #%d', case_id)

            toast_parent = parent.window() if parent is not None else None
            if toast_parent is not None:
                toast = UndoToast(toast_parent, f'Deleted "{name}".', _undo)
                toast.show_at_bottom()
        except Exception as toast_exc:
            # Toast failures must never prevent the delete from being
            # visible — the delete already happened, the toast is just UI.
            logger.debug('undo toast could not be shown: %s', toast_exc)

        return True

    except Exception as exc:
        logger.error('Failed to delete case #%d: %s', case_id, exc)
        QMessageBox.critical(
            parent,
            'Delete Failed',
            f'Could not delete case "{name}".\n'
            f'Please close any open windows for this case and try again.',
        )
        return False
    finally:
        _delete_lock.release()


def confirm_and_delete_many(cases: list[dict], parent: QWidget) -> int:
    """Prompt the user for confirmation and delete multiple cases.

    Args:
        cases: List of case dicts, each containing at least 'id' and optionally 'mark_text'.
        parent: The parent QWidget for the message box.

    Returns:
        Number of successfully deleted cases.
    """
    if not _delete_lock.acquire(blocking=False):
        return 0

    # F-22: wrap from the lock-acquire point onward in try/finally so
    # any exception in the pre-dialog setup (e.g. a malformed entry
    # in ``cases``) cannot leak the delete lock.
    try:
        valid_cases = [
            c for c in cases if isinstance(c, dict) and c.get('id')
        ]
        if not valid_cases:
            return 0

        count = len(valid_cases)
        # Batch 09 / Snake.md 5.5: explicit Yes | No, default=No.
        reply = QMessageBox.question(
            parent,
            'Confirm Delete',
            f'Are you sure you want to delete {count} cases?\n\n'
            f'This action cannot be undone.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return 0

        deleted = 0
        try:
            # Batch 02 / Snake.md 2.8: ``delete_cases_batch`` now writes
            # the audit rows INSIDE its own BEGIN IMMEDIATE transaction,
            # snapshotting the pre-delete state so the recorded
            # trademark text matches the row at delete time. Calling
            # ``log_batch_delete`` externally here would double-record
            # every deletion, so we no longer do.
            #
            # Historical note (F-008): the previous order wrote DELETE
            # rows via ``log_batch_delete`` in a separate self-committing
            # transaction BEFORE the atomic batch delete, which could
            # leave orphan audit entries if the delete rolled back. Now
            # that both writes share one transaction, orphan entries
            # AND skipped entries are both impossible.
            case_ids = [c['id'] for c in valid_cases]
            deleted = cases_db.delete_cases_batch(case_ids)

            # Patch 1 (#20): attachment folders stay on disk until the
            # scheduled purge fires so Undo can restore case files too.

            # 4. If the LIVE table is now empty, drop all non-essential
            #    columns so stale schema left over from previous imports
            #    doesn't linger. Count through cases_db so client mode
            #    stays on the RPC-safe data path instead of touching a
            #    local SQLite connection that may not exist.
            try:
                remaining = cases_db.count_cases(scope='*')
                if remaining == 0:
                    removed = column_meta_db.delete_non_essential_columns()
                    if removed:
                        logger.info(
                            'Auto-cleanup: dropped %d non-essential columns after full wipe: %s',
                            len(removed), removed,
                        )
            except Exception as exc:
                logger.warning('Auto-cleanup of non-essential columns failed: %s', exc)

        except Exception as exc:
            # PU-12: ``delete_cases_batch`` is atomic — when it raises,
            # the whole transaction has been rolled back and ``deleted``
            # is still 0. Showing "X of Y were deleted before the error"
            # was misleading because there is no partial-success path
            # here. State the actual outcome instead so users do not
            # build decisions on a fictitious partial count.
            logger.error('Bulk delete failed: %s', exc)
            QMessageBox.critical(
                parent,
                'Delete Failed',
                f'Could not delete the {count} selected case(s).\n'
                f'The operation was rolled back — no cases were deleted.\n\n'
                f'Error: {exc}',
            )
            return 0

        # 2026-04-23: UI-layer CASE_DELETED publish removed. Data layer
        # (cases_db.delete_cases_batch) now fires it from the server
        # process after commit, so this duplicate publish would cause
        # subscribers to refresh the table twice (visible flicker in
        # standalone mode). Change-log dedup absorbs the duplicate in
        # cross-client path, but local subscribers run both times.
        return deleted
    finally:
        _delete_lock.release()
