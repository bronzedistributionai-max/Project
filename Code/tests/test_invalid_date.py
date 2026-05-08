"""Test that invalid dates in the database don't crash get_all_with_status."""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath('.'))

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
    yield database.get_connection()
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


def test_invalid_date_does_not_crash(isolated_db):
    """get_all_with_status must handle invalid dates gracefully."""
    conn = isolated_db

    tm_col = column_meta_db.get_column_for_role_safe('trademark_name')
    deadline_col = column_meta_db.get_column_for_role_safe('deadline')

    # Insert a case with an invalid date directly via SQL
    conn.execute(
        f'INSERT INTO cases ({tm_col}, {deadline_col}) VALUES (?, ?)',
        ('Test Bad Date TM', '31-02-2026'),
    )
    conn.commit()

    # This should not raise
    results = cases_db.get_all_with_status()
    assert len(results) >= 1

    # Find the test case
    found = [r for r in results if r.get(tm_col) == 'Test Bad Date TM']
    assert len(found) == 1
    # days_remaining should be None for invalid dates
    assert found[0].get('days_remaining') is None

    # Cleanup
    conn.execute(f"DELETE FROM cases WHERE {tm_col} = 'Test Bad Date TM'")
    conn.commit()
