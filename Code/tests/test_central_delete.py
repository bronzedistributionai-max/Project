"""Test centralized confirm_and_delete functionality."""

import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.abspath('.'))

from PyQt6.QtWidgets import QApplication, QWidget, QMessageBox
from ui.common_actions import confirm_and_delete
from modules import database, cases_db, column_meta_db


@pytest.fixture(autouse=True)
def isolated_db(tmp_path):
    """Create an isolated test database."""
    db_path = tmp_path / 'test.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)
    column_meta_db.refresh_cache()
    yield
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


app = QApplication.instance() or QApplication(sys.argv)


def test_confirm_and_delete():
    """confirm_and_delete should delete the case when user confirms."""
    parent = QWidget()

    tm_col = column_meta_db.get_column_for_role_safe('trademark_name')
    deadline_col = column_meta_db.get_column_for_role_safe('deadline')

    case_id = cases_db.insert_case({
        tm_col: 'TEST_TM_FOR_DELETE',
        'country': 'TEST',
        deadline_col: '2026-12-31',
    })

    case = cases_db.get_case_by_id(case_id)

    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
        result = confirm_and_delete(case, parent)

    assert result, 'Deletion should return True'
    assert cases_db.get_case_by_id(case_id) is None, 'Case should be deleted from DB'
    parent.close()


def test_F36_lock_not_held_during_modal():
    """F-36 (2026-04-19): the ``_delete_lock`` must NOT be held while
    ``QMessageBox.question`` is displayed.

    Pre-fix: the lock was acquired BEFORE the modal — meaning a second
    window's delete attempt during user think-time would silently
    return False with no UI feedback (phantom-dead button). Post-fix:
    the lock guards only the post-confirmation critical section.

    We verify by snapshotting the lock state from inside the patched
    ``QMessageBox.question`` (which simulates the modal being open).
    """
    from ui import common_actions

    parent = QWidget()
    tm_col = column_meta_db.get_column_for_role_safe('trademark_name')

    case_id = cases_db.insert_case({
        tm_col: 'TEST_F36_MODAL',
        'country': 'TEST',
    })
    case = cases_db.get_case_by_id(case_id)

    # Snapshot whether the lock is held at the moment QMessageBox would
    # be visible to the user. Pre-fix: held=True (silent block of other
    # windows). Post-fix: held=False (other windows can show their own
    # confirm dialogs in parallel).
    snapshot = {'lock_held_during_modal': None}

    def _spy_question(*_args, **_kwargs):
        # Probe the lock state — try to acquire from THIS thread without
        # blocking. If acquire succeeds, the lock was free → we release
        # immediately so the test continues normally.
        got = common_actions._delete_lock.acquire(blocking=False)
        snapshot['lock_held_during_modal'] = not got
        if got:
            common_actions._delete_lock.release()
        return QMessageBox.StandardButton.Yes

    with patch.object(QMessageBox, 'question', side_effect=_spy_question):
        result = confirm_and_delete(case, parent)

    assert result is True, 'F-36 test setup: delete should still succeed.'
    assert snapshot['lock_held_during_modal'] is False, (
        'F-36 regressed: _delete_lock was HELD while QMessageBox.question '
        'was running. This blocks other windows from showing their own '
        'confirm dialogs (silent return False = phantom-dead UI). The '
        'lock must wrap only the post-confirmation write critical section.'
    )
    parent.close()


def test_F36_concurrent_lock_contention_surfaces_dialog():
    """F-36: when the lock IS contended (rare race — two windows both
    confirm at the same instant), the secondary caller must see a
    visible dialog ("Delete in Progress") instead of silently returning
    False. Pre-fix: silent False = phantom-dead UI; post-fix: clear
    dialog so the user knows to retry.
    """
    from ui import common_actions

    parent = QWidget()
    tm_col = column_meta_db.get_column_for_role_safe('trademark_name')
    case_id = cases_db.insert_case({
        tm_col: 'TEST_F36_CONTENTION',
        'country': 'TEST',
    })
    case = cases_db.get_case_by_id(case_id)

    # Hold the lock from the test thread to simulate another delete in flight.
    common_actions._delete_lock.acquire()
    info_calls: list = []

    def _spy_info(*args, **kwargs):
        info_calls.append((args, kwargs))
        return QMessageBox.StandardButton.Ok

    try:
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes), \
             patch.object(QMessageBox, 'information', side_effect=_spy_info):
            result = confirm_and_delete(case, parent)
    finally:
        common_actions._delete_lock.release()

    assert result is False, 'F-36: contended delete must return False.'
    assert len(info_calls) == 1, (
        f'F-36 regressed: contended delete did NOT surface a visible '
        f'dialog. Got {len(info_calls)} info dialogs (expected 1). The '
        f'pre-fix silent return False is the exact UX bug F-36 fixes.'
    )
    parent.close()


def test_confirm_and_delete_many_uses_rpc_safe_count_for_cleanup():
    """Batch delete cleanup must not reach for a local DB connection.

    Client mode proxies ``cases_db`` / ``column_meta_db`` but does NOT
    initialize a local SQLite handle. The UI helper should therefore ask
    ``cases_db.count_cases`` for the live-row count instead of calling
    ``database.get_connection()`` directly.
    """
    from ui import common_actions

    parent = QWidget()
    fake_cases = [{'id': 101, 'mark_text': 'One'}]

    assert not hasattr(common_actions, 'get_connection')

    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes), \
         patch.object(common_actions.cases_db, 'delete_cases_batch', return_value=1) as delete_mock, \
         patch.object(common_actions.cases_db, 'count_cases', return_value=0) as count_mock, \
         patch.object(common_actions.column_meta_db, 'delete_non_essential_columns', return_value=['legacy_col']) as cleanup_mock, \
         patch.object(common_actions.event_bus, 'publish') as publish_mock, \
         patch.object(common_actions.logger, 'warning') as warning_mock:
        deleted = common_actions.confirm_and_delete_many(fake_cases, parent)

    assert deleted == 1
    delete_mock.assert_called_once_with([101])
    count_mock.assert_called_once_with(scope='*')
    cleanup_mock.assert_called_once_with()
    publish_mock.assert_called_once()
    warning_mock.assert_not_called()
    parent.close()
