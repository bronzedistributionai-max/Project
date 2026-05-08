"""Tests for modules.cases_db — CRUD operations with real SQLite (in-memory).

Priority 7: Core database operations.
Uses tmp_path to create isolated test databases.
"""

import pytest
import sqlite3

from modules import database, cases_db
from utils.exceptions import DatabaseError


@pytest.fixture
def tmp_db(tmp_path):
    """Create an isolated test database and reset module state after test."""
    db_path = tmp_path / 'test.db'

    # Reset database module state
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    # Initialize schema
    database.initialize(db_path)

    yield db_path

    # Cleanup
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


# ══════════════════════════════════════════════════════════════════════════
#  Whitelist protection
# ══════════════════════════════════════════════════════════════════════════

class TestWhitelist:
    def test_disallowed_field_raises(self, tmp_db):
        with pytest.raises(DatabaseError, match='Disallowed fields'):
            cases_db.insert_case({'mark_text': 'TM', 'HACKED_FIELD': 'evil'})

    def test_allowed_fields_accepted(self, tmp_db):
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date': '2026-06-01',
            'exp_date_is_na': 0,
        })
        assert case_id > 0


# ══════════════════════════════════════════════════════════════════════════
#  insert_case
# ══════════════════════════════════════════════════════════════════════════

class TestInsertCase:
    def test_insert_returns_id(self, tmp_db):
        case_id = cases_db.insert_case({
            'mark_text': 'MyBrand',
            'exp_date': '2026-06-01',
            'exp_date_is_na': 0,
        })
        assert isinstance(case_id, int)
        assert case_id > 0

    def test_insert_empty_trademark_raises(self, tmp_db):
        with pytest.raises(DatabaseError, match='mark_text'):
            cases_db.insert_case({'mark_text': '', 'exp_date_is_na': 1})

    def test_insert_with_secondary_canonical_field(self, tmp_db):
        """Inserting alongside mark_text, a second canonical text field
        (country) survives the round-trip. Replaces the pre-v24 test
        that used ``classes``; see Option A canonical set."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'country': 'USA',
            'exp_date_is_na': 1,
        })
        case = cases_db.get_case_by_id(case_id)
        assert case['country'] == 'USA'


# ══════════════════════════════════════════════════════════════════════════
#  update_case + optimistic locking
# ══════════════════════════════════════════════════════════════════════════

class TestUpdateCase:
    def test_update_succeeds_with_correct_version(self, tmp_db):
        case_id = cases_db.insert_case({
            'mark_text': 'Original',
            'exp_date_is_na': 1,
        })
        case = cases_db.get_case_by_id(case_id)

        cases_db.update_case(case_id, {'mark_text': 'Updated'}, case['version'])

        updated = cases_db.get_case_by_id(case_id)
        assert updated['mark_text'] == 'Updated'
        assert updated['version'] == case['version'] + 1

    def test_update_with_stale_version_raises(self, tmp_db):
        """PU-5: stale version must raise — no silent overwrite.

        The previous behaviour silently retried the UPDATE with a
        freshly-read current version, which was convenient but caused
        lost updates whenever two writers touched the same field. The
        new contract is "fail loudly so the UI can prompt the user to
        reload" — any caller passing an outdated version receives a
        ``DatabaseError`` and the row is left untouched.
        """
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date_is_na': 1,
        })
        # Update once to bump version to 2
        cases_db.update_case(case_id, {'mark_text': 'V2'}, 1)

        # Now try with stale version 1 — must raise, NOT silently retry.
        with pytest.raises(DatabaseError, match='modified elsewhere'):
            cases_db.update_case(case_id, {'mark_text': 'V3'}, 1)

        # Row must remain untouched at V2.
        final = cases_db.get_case_by_id(case_id)
        assert final['mark_text'] == 'V2'
        assert final['version'] == 2

    def test_update_nonexistent_case_raises(self, tmp_db):
        with pytest.raises(DatabaseError, match='not found'):
            cases_db.update_case(99999, {'mark_text': 'X'}, 1)

    def test_update_secondary_canonical_field(self, tmp_db):
        """Updating a secondary canonical text field (country) after
        insert. Replaces the pre-v24 test that mutated ``classes``."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date_is_na': 1,
        })
        case = cases_db.get_case_by_id(case_id)
        cases_db.update_case(case_id, {'country': 'UAE'}, case['version'])

        updated = cases_db.get_case_by_id(case_id)
        assert updated['country'] == 'UAE'


# ══════════════════════════════════════════════════════════════════════════
#  delete_case
# ══════════════════════════════════════════════════════════════════════════

class TestDeleteCase:
    def test_delete_removes_case(self, tmp_db):
        case_id = cases_db.insert_case({
            'mark_text': 'ToDelete',
            'exp_date_is_na': 1,
        })
        cases_db.delete_case(case_id)
        assert cases_db.get_case_by_id(case_id) is None


# ══════════════════════════════════════════════════════════════════════════
#  delete_cases_batch (F-09: atomic bulk delete)
# ══════════════════════════════════════════════════════════════════════════

class TestDeleteCasesBatch:
    def test_batch_delete_removes_all(self, tmp_db):
        """All cases in the batch should be deleted atomically."""
        ids = [
            cases_db.insert_case({'mark_text': f'TM-{i}', 'exp_date_is_na': 1})
            for i in range(5)
        ]
        deleted = cases_db.delete_cases_batch(ids)
        assert deleted == 5
        for cid in ids:
            assert cases_db.get_case_by_id(cid) is None

    def test_batch_delete_empty_list(self, tmp_db):
        """Empty list should return 0 without error."""
        assert cases_db.delete_cases_batch([]) == 0

    def test_batch_delete_nonexistent_ids(self, tmp_db):
        """IDs not in the database should return count=0, no error."""
        deleted = cases_db.delete_cases_batch([99990, 99991, 99992])
        assert deleted == 0

    def test_batch_delete_mixed_existing_and_nonexistent(self, tmp_db):
        """Only existing cases should be counted as deleted."""
        real_id = cases_db.insert_case({'mark_text': 'Real', 'exp_date_is_na': 1})
        deleted = cases_db.delete_cases_batch([real_id, 99999])
        assert deleted == 1
        assert cases_db.get_case_by_id(real_id) is None

    def test_batch_delete_preserves_other_cases(self, tmp_db):
        """Cases NOT in the batch should remain untouched."""
        keep_id = cases_db.insert_case({'mark_text': 'Keep', 'exp_date_is_na': 1})
        del_id = cases_db.insert_case({'mark_text': 'Delete', 'exp_date_is_na': 1})
        cases_db.delete_cases_batch([del_id])
        assert cases_db.get_case_by_id(keep_id) is not None
        assert cases_db.get_case_by_id(del_id) is None

    def test_count_cases_excludes_soft_deleted_by_default(self, tmp_db):
        """Client cleanup needs a live-row count without touching raw SQL."""
        live_id = cases_db.insert_case({'mark_text': 'Live', 'exp_date_is_na': 1})
        deleted_id = cases_db.insert_case({'mark_text': 'Deleted', 'exp_date_is_na': 1})
        cases_db.delete_case(deleted_id)

        assert cases_db.count_cases(scope='*') == 1
        assert cases_db.count_cases(scope='*', include_deleted=True) == 2
        assert cases_db.count_cases() == 1
        assert cases_db.get_case_by_id(live_id) is not None


# ══════════════════════════════════════════════════════════════════════════
#  get_case_by_id
# ══════════════════════════════════════════════════════════════════════════

class TestGetCaseById:
    def test_returns_dict(self, tmp_db):
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date_is_na': 1,
        })
        case = cases_db.get_case_by_id(case_id)
        assert isinstance(case, dict)
        assert case['id'] == case_id
        assert case['mark_text'] == 'TM'

    def test_nonexistent_returns_none(self, tmp_db):
        assert cases_db.get_case_by_id(99999) is None


# ══════════════════════════════════════════════════════════════════════════
#  mark_notified_batch
# ══════════════════════════════════════════════════════════════════════════

class TestMarkNotifiedBatch:
    def test_empty_list_noop(self, tmp_db):
        """Empty list should not raise."""
        cases_db.mark_notified_batch([])

    def test_marks_cases(self, tmp_db):
        id1 = cases_db.insert_case({'mark_text': 'A', 'exp_date_is_na': 1})
        id2 = cases_db.insert_case({'mark_text': 'B', 'exp_date_is_na': 1})

        cases_db.mark_notified_batch([id1, id2])

        c1 = cases_db.get_case_by_id(id1)
        c2 = cases_db.get_case_by_id(id2)
        assert c1['notified_today'] == 1
        assert c2['notified_today'] == 1


# ══════════════════════════════════════════════════════════════════════════
#  atomic_reset_notified
# ══════════════════════════════════════════════════════════════════════════

class TestAtomicResetNotified:
    def test_resets_all_notified(self, tmp_db):
        id1 = cases_db.insert_case({'mark_text': 'A', 'exp_date_is_na': 1})
        cases_db.mark_notified_batch([id1])

        cases_db.atomic_reset_notified('2026-03-11')

        c1 = cases_db.get_case_by_id(id1)
        assert c1['notified_today'] == 0


# ══════════════════════════════════════════════════════════════════════════
#  F-13: Write-time date normalization
# ══════════════════════════════════════════════════════════════════════════

class TestWriteNormalization:
    def test_insert_normalizes_date_to_iso(self, tmp_db):
        """Non-ISO date format should be normalized to YYYY-MM-DD on insert."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date': 'April 26, 2026',
            'exp_date_is_na': 0,
        })
        case = cases_db.get_case_by_id(case_id)
        assert case['exp_date'] == '2026-04-26'

    def test_update_normalizes_date_to_iso(self, tmp_db):
        """Non-ISO date format should be normalized to YYYY-MM-DD on update."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date': '2026-01-01',
            'exp_date_is_na': 0,
        })
        case = cases_db.get_case_by_id(case_id)
        cases_db.update_case(case_id, {'exp_date': '26/04/2026'}, case['version'])
        updated = cases_db.get_case_by_id(case_id)
        assert updated['exp_date'] == '2026-04-26'

    def test_insert_preserves_already_iso(self, tmp_db):
        """ISO dates should pass through unchanged."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date': '2026-04-26',
            'exp_date_is_na': 0,
        })
        case = cases_db.get_case_by_id(case_id)
        assert case['exp_date'] == '2026-04-26'

    def test_insert_preserves_unparseable_date(self, tmp_db):
        """Unparseable dates should be preserved as-is (best-effort normalization)."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date': 'not-a-date',
            'exp_date_is_na': 0,
        })
        case = cases_db.get_case_by_id(case_id)
        assert case['exp_date'] == 'not-a-date'


# ══════════════════════════════════════════════════════════════════════════
#  F-13: SQL julianday() days_remaining computation
# ══════════════════════════════════════════════════════════════════════════

class TestSqlDaysRemaining:
    def test_days_remaining_computed_for_iso_dates(self, tmp_db):
        """ISO dates should have days_remaining computed via SQL julianday()."""
        from datetime import date, timedelta
        future = (date.today() + timedelta(days=30)).isoformat()
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date': future,
            'exp_date_is_na': 0,
        })
        cases = cases_db.get_all_with_status()
        case = next(c for c in cases if c['id'] == case_id)
        assert case['days_remaining'] == 30
        # Ensure internal SQL field is not exposed
        assert '_sql_days_remaining' not in case

    def test_days_remaining_none_for_na_cases(self, tmp_db):
        """Cases with exp_date_is_na=1 should have days_remaining=None."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date_is_na': 1,
        })
        cases = cases_db.get_all_with_status()
        case = next(c for c in cases if c['id'] == case_id)
        assert case['days_remaining'] is None

    def test_days_remaining_none_for_empty_date(self, tmp_db):
        """Cases with no exp_date should have days_remaining=None."""
        case_id = cases_db.insert_case({
            'mark_text': 'TM',
            'exp_date_is_na': 1,
        })
        cases = cases_db.get_all_with_status()
        case = next(c for c in cases if c['id'] == case_id)
        assert case['days_remaining'] is None

    def test_status_classification_matches(self, tmp_db):
        """Deadline status should be correctly classified from SQL-computed days."""
        from datetime import date, timedelta
        from utils.deadline_status import DeadlineStatus
        expired = (date.today() - timedelta(days=5)).isoformat()
        case_id = cases_db.insert_case({
            'mark_text': 'Expired TM',
            'exp_date': expired,
            'exp_date_is_na': 0,
        })
        cases = cases_db.get_all_with_status()
        case = next(c for c in cases if c['id'] == case_id)
        assert case['deadline_status'] == DeadlineStatus.EXPIRED
        assert case['days_remaining'] == -5
