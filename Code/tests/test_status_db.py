"""Tests for modules.status_db — CRUD for status_types table.

Uses tmp_path to create an isolated test database.
"""

import pytest

from modules import database, status_db, cases_db
from utils.exceptions import DatabaseError


@pytest.fixture
def tmp_db(tmp_path):
    """Create an isolated test database and reset module state after test."""
    db_path = tmp_path / 'test.db'

    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    database.initialize(db_path)

    yield db_path

    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


# ══════════════════════════════════════════════════════════════════════════
#  insert_defaults
# ══════════════════════════════════════════════════════════════════════════

class TestInsertDefaults:
    def test_defaults_created(self, tmp_db):
        status_db.insert_defaults()
        statuses = status_db.get_all()
        names = {s['name'] for s in statuses}
        assert 'Ongoing' in names
        assert 'CLOSED' in names
        assert 'N/A' in names
        assert 'Registered' in names

    def test_defaults_idempotent(self, tmp_db):
        status_db.insert_defaults()
        status_db.insert_defaults()
        statuses = status_db.get_all()
        names = [s['name'] for s in statuses]
        assert names.count('Ongoing') == 1


# ══════════════════════════════════════════════════════════════════════════
#  get_all / get_by_id / get_by_name
# ══════════════════════════════════════════════════════════════════════════

class TestGetters:
    def test_get_all_ordered_by_sort_order(self, tmp_db):
        status_db.insert_defaults()
        statuses = status_db.get_all()
        orders = [s['sort_order'] for s in statuses]
        assert orders == sorted(orders)

    def test_get_by_id(self, tmp_db):
        sid = status_db.add('TestStatus')
        result = status_db.get_by_id(sid)
        assert result is not None
        assert result['name'] == 'TestStatus'

    def test_get_by_id_nonexistent(self, tmp_db):
        assert status_db.get_by_id(9999) is None

    def test_get_by_name_case_insensitive(self, tmp_db):
        status_db.add('MyStatus')
        result = status_db.get_by_name('mystatus')
        assert result is not None
        assert result['name'] == 'MyStatus'

    def test_get_by_name_not_found(self, tmp_db):
        assert status_db.get_by_name('NonExistent') is None


# ══════════════════════════════════════════════════════════════════════════
#  add
# ══════════════════════════════════════════════════════════════════════════

class TestAdd:
    def test_add_returns_id(self, tmp_db):
        sid = status_db.add('New Status')
        assert sid > 0

    def test_add_with_custom_fields(self, tmp_db):
        sid = status_db.add('Custom', color_hex='#FF0000', is_monitored=0, sort_order=5)
        s = status_db.get_by_id(sid)
        assert s['color_hex'] == '#FF0000'
        assert s['is_monitored'] == 0
        assert s['sort_order'] == 5

    def test_add_empty_name_raises(self, tmp_db):
        with pytest.raises(DatabaseError, match='empty'):
            status_db.add('')

    def test_add_whitespace_name_raises(self, tmp_db):
        with pytest.raises(DatabaseError, match='empty'):
            status_db.add('   ')

    def test_add_duplicate_name_raises(self, tmp_db):
        status_db.add('Unique')
        with pytest.raises(DatabaseError, match='already exists'):
            status_db.add('Unique')

    def test_add_strips_whitespace(self, tmp_db):
        sid = status_db.add('  Padded  ')
        s = status_db.get_by_id(sid)
        assert s['name'] == 'Padded'


# ══════════════════════════════════════════════════════════════════════════
#  update
# ══════════════════════════════════════════════════════════════════════════

class TestUpdate:
    def test_update_name(self, tmp_db):
        sid = status_db.add('OldName')
        status_db.update(sid, name='NewName')
        s = status_db.get_by_id(sid)
        assert s['name'] == 'NewName'

    def test_update_color(self, tmp_db):
        sid = status_db.add('Colored')
        status_db.update(sid, color_hex='#123456')
        s = status_db.get_by_id(sid)
        assert s['color_hex'] == '#123456'

    def test_update_is_monitored(self, tmp_db):
        sid = status_db.add('Mon', is_monitored=1)
        status_db.update(sid, is_monitored=0)
        s = status_db.get_by_id(sid)
        assert s['is_monitored'] == 0

    def test_update_no_fields_is_noop(self, tmp_db):
        sid = status_db.add('NoOp')
        status_db.update(sid)  # should not raise

    def test_update_empty_name_raises(self, tmp_db):
        sid = status_db.add('Valid')
        with pytest.raises(DatabaseError, match='empty'):
            status_db.update(sid, name='   ')

    def test_update_duplicate_name_raises(self, tmp_db):
        sid1 = status_db.add('First')
        sid2 = status_db.add('Second')
        with pytest.raises(DatabaseError, match='already exists'):
            status_db.update(sid2, name='First')

    def test_update_same_name_ok(self, tmp_db):
        sid = status_db.add('Same')
        status_db.update(sid, name='Same')  # renaming to itself should work
        s = status_db.get_by_id(sid)
        assert s['name'] == 'Same'


# ══════════════════════════════════════════════════════════════════════════
#  delete
# ══════════════════════════════════════════════════════════════════════════

class TestDelete:
    def test_delete_unlinked_status(self, tmp_db):
        sid = status_db.add('ToDelete')
        status_db.delete(sid)
        assert status_db.get_by_id(sid) is None

    def test_delete_linked_status_raises(self, tmp_db):
        sid = status_db.add('Linked')
        cases_db.insert_case({'mark_text': 'TM', 'status_id': sid, 'exp_date_is_na': 1})
        # Batch 04 / Snake.md 2.15: status_db.delete now names live vs
        # tombstone populations distinctly so the user understands
        # whether they need to re-assign or just wait for the purge.
        with pytest.raises(DatabaseError, match='live case'):
            status_db.delete(sid)

    def test_delete_nonexistent_no_error(self, tmp_db):
        # Deleting a non-existent ID should not raise
        status_db.delete(9999)
