"""Tests for modules.history_db — audit log CRUD and cleanup.

Uses tmp_path to create an isolated test database.
"""

import pytest

from modules import database, history_db, settings_db
from utils.setting_keys import ChangeType, SystemKeys, NotificationActions


@pytest.fixture
def tmp_db(tmp_path):
    """Create an isolated test database and reset module state after test."""
    db_path = tmp_path / 'test.db'

    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    database.initialize(db_path)

    # Create a dummy case so FK references to case_id=1 are valid
    conn = database.get_connection()
    conn.execute("INSERT INTO cases (id, mark_text, exp_date_is_na) VALUES (1, 'TestTM', 1)")
    conn.execute("INSERT INTO cases (id, mark_text, exp_date_is_na) VALUES (2, 'TestTM2', 1)")
    conn.commit()

    yield db_path

    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


# ══════════════════════════════════════════════════════════════════════════
#  log() and get_by_case()
# ══════════════════════════════════════════════════════════════════════════

class TestLogAndGetByCase:
    def test_log_insert_and_retrieve(self, tmp_db):
        history_db.log(1, None, None, 'TM-1', ChangeType.INSERT)
        rows = history_db.get_by_case(1)
        assert len(rows) == 1
        assert rows[0]['case_id'] == 1
        assert rows[0]['change_type'] == 'INSERT'

    def test_log_update_records_old_and_new(self, tmp_db):
        history_db.log(1, 'mark_text', 'Old', 'New', ChangeType.UPDATE)
        rows = history_db.get_by_case(1)
        assert rows[0]['field_name'] == 'mark_text'
        assert rows[0]['old_value'] == 'Old'
        assert rows[0]['new_value'] == 'New'

    def test_multiple_logs_returned(self, tmp_db):
        history_db.log(1, 'f1', 'a', 'b', ChangeType.UPDATE)
        history_db.log(1, 'f2', 'c', 'd', ChangeType.UPDATE)
        rows = history_db.get_by_case(1)
        assert len(rows) == 2
        field_names = {r['field_name'] for r in rows}
        assert field_names == {'f1', 'f2'}

    def test_get_by_case_empty(self, tmp_db):
        assert history_db.get_by_case(999) == []

    def test_log_does_not_raise_on_failure(self, tmp_db):
        # Even with a None case_id, log should not raise
        history_db.log(None, 'field', 'old', 'new', ChangeType.UPDATE)


# ══════════════════════════════════════════════════════════════════════════
#  get_today()
# ══════════════════════════════════════════════════════════════════════════

class TestGetToday:
    def test_returns_records_logged_now(self, tmp_db):
        history_db.log(1, 'status', 'A', 'B', ChangeType.UPDATE)
        rows = history_db.get_today()
        assert len(rows) >= 1

    def test_empty_when_no_records(self, tmp_db):
        assert history_db.get_today() == []


# ══════════════════════════════════════════════════════════════════════════
#  get_all() — ordering and filtering
# ══════════════════════════════════════════════════════════════════════════

class TestGetAll:
    def test_returns_all_records(self, tmp_db):
        history_db.log(1, 'f1', 'a', 'b', ChangeType.INSERT)
        history_db.log(2, 'f2', 'c', 'd', ChangeType.UPDATE)
        rows = history_db.get_all()
        assert len(rows) == 2

    def test_respects_limit(self, tmp_db):
        # Use only valid case_ids (1 and 2 exist in fixture)
        for i in range(10):
            history_db.log(1, 'f', str(i), str(i + 1), ChangeType.UPDATE)
        rows = history_db.get_all(limit=3)
        assert len(rows) == 3

    def test_filter_by_change_type(self, tmp_db):
        history_db.log(1, None, None, 'TM', ChangeType.INSERT)
        history_db.log(1, 'name', 'TM', 'TM2', ChangeType.UPDATE)
        history_db.log(2, None, None, 'TM3', ChangeType.IMPORT)

        inserts = history_db.get_all(change_type='INSERT')
        assert len(inserts) == 1
        assert inserts[0]['change_type'] == 'INSERT'

        updates = history_db.get_all(change_type='UPDATE')
        assert len(updates) == 1

    def test_valid_order_by_columns(self, tmp_db):
        history_db.log(1, 'f', 'a', 'b', ChangeType.UPDATE)
        for col in history_db.VALID_ORDER_FIELDS:
            rows = history_db.get_all(order_by=col)
            assert isinstance(rows, list)

    def test_invalid_order_by_raises_valueerror(self, tmp_db):
        with pytest.raises(ValueError, match='Invalid order_by'):
            history_db.get_all(order_by='DROP TABLE cases')

    def test_sql_injection_blocked(self, tmp_db):
        with pytest.raises(ValueError):
            history_db.get_all(order_by="id; DROP TABLE history_log --")


# ══════════════════════════════════════════════════════════════════════════
#  log_notification / get_notified_today
# ══════════════════════════════════════════════════════════════════════════

class TestNotificationLog:
    def test_log_and_get_notification(self, tmp_db):
        history_db.log_notification(1, NotificationActions.OK)
        rows = history_db.get_notified_today()
        assert len(rows) >= 1
        assert rows[0]['case_id'] == 1
        assert rows[0]['action'] == 'ok'

    def test_get_notified_today_empty(self, tmp_db):
        assert history_db.get_notified_today() == []

    def test_log_notification_does_not_raise(self, tmp_db):
        # Should not raise even with invalid case_id (FK may fail silently)
        history_db.log_notification(99999, 'ok')


# ══════════════════════════════════════════════════════════════════════════
#  cleanup_old_records
# ══════════════════════════════════════════════════════════════════════════

class TestCleanup:
    def test_cleanup_disabled_when_zero(self, tmp_db):
        settings_db.set_value(SystemKeys.HISTORY_RETENTION_DAYS, '0')
        history_db.log(1, 'f', 'a', 'b', ChangeType.UPDATE)
        history_db.cleanup_old_records()
        # Record should still exist (cleanup disabled)
        assert len(history_db.get_all()) == 1

    def test_cleanup_keeps_recent_records(self, tmp_db):
        history_db.log(1, 'f', 'a', 'b', ChangeType.UPDATE)
        settings_db.set_value(SystemKeys.HISTORY_RETENTION_DAYS, '365')
        history_db.cleanup_old_records()
        # Today's record is well within 365 days
        assert len(history_db.get_all()) == 1

    def test_cleanup_deletes_old_records(self, tmp_db):
        conn = database.get_connection()
        # Insert a record with a very old timestamp
        conn.execute(
            "INSERT INTO history_log "
            "(case_id, changed_by, field_name, old_value, new_value, change_type, changed_at) "
            "VALUES (1, 'User', 'f', 'a', 'b', 'UPDATE', '2020-01-01 00:00:00')"
        )
        conn.commit()

        settings_db.set_value(SystemKeys.HISTORY_RETENTION_DAYS, '30')
        history_db.cleanup_old_records()
        assert len(history_db.get_all()) == 0
