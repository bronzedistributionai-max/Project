"""Tests for atomic_ddl_transaction — F-16: Migration atomicity.

Verifies that table-rebuild migrations are fully atomic:
DDL operations (CREATE TABLE, DROP TABLE, ALTER TABLE RENAME)
are rolled back on failure, preventing inconsistent schema state.
"""

import sqlite3
import pytest

from modules import database
from modules.database import atomic_ddl_transaction


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_db(tmp_path):
    """Provide a fresh initialized DB; reset module state after each test."""
    db_file = tmp_path / 'test.db'
    database.initialize(db_path=db_file)
    yield db_file
    database._db_path = None
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


# ══════════════════════════════════════════════════════════════════════════════
#  atomic_ddl_transaction — core behavior
# ══════════════════════════════════════════════════════════════════════════════

class TestAtomicDdlTransaction:
    def test_commits_on_success(self, tmp_db):
        """Table rebuild should commit atomically on clean exit."""
        conn = database.get_connection()

        # Create a test table with data
        conn.execute('CREATE TABLE test_src (id INTEGER PRIMARY KEY, name TEXT)')
        conn.execute("INSERT INTO test_src VALUES (1, 'Alice')")
        conn.execute("INSERT INTO test_src VALUES (2, 'Bob')")
        conn.commit()

        # Rebuild: rename → create new → copy → drop old
        with atomic_ddl_transaction(conn):
            conn.execute('ALTER TABLE test_src RENAME TO _test_src_old')
            conn.execute('CREATE TABLE test_src (id INTEGER PRIMARY KEY, name TEXT, age INTEGER)')
            conn.execute('INSERT INTO test_src (id, name) SELECT id, name FROM _test_src_old')
            conn.execute('DROP TABLE _test_src_old')

        # Verify new table exists with data
        rows = conn.execute('SELECT * FROM test_src ORDER BY id').fetchall()
        assert len(rows) == 2
        assert rows[0]['name'] == 'Alice'

        # Old table should be gone
        old_exists = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='_test_src_old'"
        ).fetchone()[0]
        assert old_exists == 0

    def test_rolls_back_on_error(self, tmp_db):
        """Exception during rebuild should rollback all DDL — original table restored."""
        conn = database.get_connection()

        conn.execute('CREATE TABLE test_tbl (id INTEGER PRIMARY KEY, val TEXT)')
        conn.execute("INSERT INTO test_tbl VALUES (1, 'original')")
        conn.commit()

        with pytest.raises(RuntimeError, match='intentional'):
            with atomic_ddl_transaction(conn):
                conn.execute('ALTER TABLE test_tbl RENAME TO _test_tbl_old')
                conn.execute('CREATE TABLE test_tbl (id INTEGER PRIMARY KEY, val TEXT, extra TEXT)')
                # Fail before completing
                raise RuntimeError('intentional failure')

        # Original table should be restored (RENAME rolled back)
        rows = conn.execute('SELECT * FROM test_tbl').fetchall()
        assert len(rows) == 1
        assert rows[0]['val'] == 'original'

        # Temp table should NOT exist
        old_exists = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='_test_tbl_old'"
        ).fetchone()[0]
        assert old_exists == 0

    def test_rolls_back_after_drop_table(self, tmp_db):
        """Even DROP TABLE is rolled back if the transaction fails afterward."""
        conn = database.get_connection()

        conn.execute('CREATE TABLE victim (id INTEGER PRIMARY KEY, data TEXT)')
        conn.execute("INSERT INTO victim VALUES (1, 'important')")
        conn.commit()

        with pytest.raises(RuntimeError, match='post-drop'):
            with atomic_ddl_transaction(conn):
                conn.execute('CREATE TABLE victim_new (id INTEGER PRIMARY KEY, data TEXT)')
                conn.execute('INSERT INTO victim_new SELECT * FROM victim')
                conn.execute('DROP TABLE victim')
                # Fail AFTER drop — the critical window
                raise RuntimeError('post-drop failure')

        # victim table should be restored by rollback
        rows = conn.execute('SELECT * FROM victim').fetchall()
        assert len(rows) == 1
        assert rows[0]['data'] == 'important'

    def test_foreign_keys_off_parameter(self, tmp_db):
        """foreign_keys_off=True disables FK during transaction, re-enables after."""
        conn = database.get_connection()

        # Verify FK is ON before
        fk_before = conn.execute('PRAGMA foreign_keys').fetchone()[0]
        assert fk_before == 1

        with atomic_ddl_transaction(conn, foreign_keys_off=True):
            fk_during = conn.execute('PRAGMA foreign_keys').fetchone()[0]
            assert fk_during == 0

        # FK should be restored after
        fk_after = conn.execute('PRAGMA foreign_keys').fetchone()[0]
        assert fk_after == 1

    def test_foreign_keys_restored_on_error(self, tmp_db):
        """foreign_keys should be restored even when the transaction fails."""
        conn = database.get_connection()

        with pytest.raises(RuntimeError):
            with atomic_ddl_transaction(conn, foreign_keys_off=True):
                raise RuntimeError('fail')

        fk_after = conn.execute('PRAGMA foreign_keys').fetchone()[0]
        assert fk_after == 1

    def test_restores_isolation_level(self, tmp_db):
        """isolation_level should be restored after both success and failure."""
        conn = database.get_connection()
        raw = object.__getattribute__(conn, '_conn')
        original_level = raw.isolation_level

        # Success path
        with atomic_ddl_transaction(conn):
            pass
        assert raw.isolation_level == original_level

        # Failure path
        with pytest.raises(RuntimeError):
            with atomic_ddl_transaction(conn):
                raise RuntimeError('fail')
        assert raw.isolation_level == original_level


# ══════════════════════════════════════════════════════════════════════════════
#  Table-rebuild pattern (simulates v11 migration)
# ══════════════════════════════════════════════════════════════════════════════

class TestMigrationRollback:
    def test_v11_pattern_rollback_preserves_cases(self, tmp_db):
        """Simulates v11 table-rebuild: failure after DROP TABLE restores cases."""
        conn = database.get_connection()

        # Insert test data into the real cases table
        conn.execute(
            "INSERT INTO cases (mark_text, exp_date_is_na) VALUES ('TestTM', 1)"
        )
        conn.commit()

        original_count = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
        assert original_count == 1

        with pytest.raises(RuntimeError, match='simulated v11'):
            with atomic_ddl_transaction(conn, foreign_keys_off=True):
                # Mimic v11: create temp, copy, drop original, then fail
                cols_info = conn.execute('PRAGMA table_info(cases)').fetchall()
                col_names = [f'"{r[1]}"' for r in cols_info]
                col_names_str = ', '.join(col_names)

                # Simplified temp table (just copy structure)
                conn.execute(
                    f'CREATE TABLE cases_test_tmp AS SELECT * FROM cases WHERE 0'
                )
                conn.execute(
                    f'INSERT INTO cases_test_tmp SELECT * FROM cases'
                )
                conn.execute('DROP TABLE cases')
                # Fail before RENAME — the critical window
                raise RuntimeError('simulated v11 failure')

        # cases table should be restored
        count = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
        assert count == 1
        row = conn.execute('SELECT mark_text FROM cases').fetchone()
        assert row['mark_text'] == 'TestTM'


# ══════════════════════════════════════════════════════════════════════════════
#  Column operations atomicity
# ══════════════════════════════════════════════════════════════════════════════

class TestAtomicColumnOperations:
    def test_add_column_atomic_success(self, tmp_db):
        """add_column should create both physical column and metadata atomically."""
        from modules import column_meta_db

        col_name = column_meta_db.add_column('Test Field', 'text', column_name='test_field')
        assert col_name == 'test_field'

        conn = database.get_connection()

        # Physical column exists
        cols = {r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
        assert 'test_field' in cols

        # Metadata exists
        meta = conn.execute(
            'SELECT * FROM column_meta WHERE column_name = ?', ('test_field',)
        ).fetchone()
        assert meta is not None
        assert meta['display_name'] == 'Test Field'

    def test_delete_column_atomic_success(self, tmp_db):
        """delete_column should remove both physical column and metadata."""
        from modules import column_meta_db

        # Add then delete
        column_meta_db.add_column('Temp Col', 'text', column_name='temp_col')
        column_meta_db.delete_column('temp_col')

        conn = database.get_connection()

        # Metadata should be gone
        meta = conn.execute(
            'SELECT * FROM column_meta WHERE column_name = ?', ('temp_col',)
        ).fetchone()
        assert meta is None
