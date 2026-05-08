"""Test that mark_notified_batch handles > 999 items (SQLite variable limit).

Converted from script-style test to pytest with isolated temp DB
to avoid destructive operations on the production database.
"""

import pytest

from modules import database, cases_db, column_meta_db


@pytest.fixture()
def isolated_db(tmp_path):
    db_path = tmp_path / 'test.db'

    # Reset database module state
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    database.initialize(db_path)
    column_meta_db.refresh_cache()
    yield database.get_connection()

    # Cleanup
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


def test_mark_notified_batch_over_999(isolated_db):
    """mark_notified_batch must chunk IDs to stay within SQLite's 999-variable limit."""
    conn = isolated_db

    # Use dynamic column names from essential roles
    tm_col = column_meta_db.get_column_for_role_safe('trademark_name')
    deadline_col = column_meta_db.get_column_for_role_safe('deadline')
    app_col = column_meta_db.get_column_for_role_safe('app_no')

    for i in range(2500):
        cases_db.insert_case({
            'country': f'TEST_COUNTRY_{i}',
            tm_col: f'TEST_TM_{i}',
            app_col: f'TM_{i}',
            deadline_col: '2026-12-31',
        })

    all_cases = conn.execute('SELECT id FROM cases').fetchall()
    all_ids = [c['id'] for c in all_cases]
    assert len(all_ids) == 2500

    cases_db.mark_notified_batch(all_ids)

    updated = conn.execute(
        'SELECT COUNT(*) FROM cases WHERE notified_today = 1'
    ).fetchone()[0]
    assert updated == 2500
