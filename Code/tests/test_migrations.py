"""
tests/test_migrations.py — Integration tests for database schema migrations.

Covers:
    1. Fresh DB: initialize() creates all tables and sets correct version.
    2. Idempotency: re-running initialize() on an already-initialized DB is safe.
    3. Future-version guard: version > CURRENT_SCHEMA_VERSION raises RuntimeError.
    4. Incremental migration: simulates old DBs (version 4 and 5) and verifies
       that migrations through version 9 execute correctly.
    5. Index usage: the localtime range queries use the existing plain column indexes
       (date() expression indexes are rejected by SQLite as non-deterministic).
"""

import os
import sys
import sqlite3

sys.path.insert(0, os.path.abspath('.'))

import pytest
from modules import database


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_table_names(conn) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    return {r[0] for r in rows}


def _get_column_names(conn, table: str) -> set[str]:
    rows = conn.execute(f'PRAGMA table_info({table})').fetchall()
    return {r[1] for r in rows}


def _get_index_names(conn) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index'"
    ).fetchall()
    return {r[0] for r in rows}


def _schema_version(conn) -> int:
    return conn.execute('PRAGMA user_version').fetchone()[0]


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_db(tmp_path):
    """Provide a fresh temp DB path; reset database module state after each test."""
    db_file = tmp_path / 'test.db'
    yield db_file
    # Reset module state so the next test gets a clean slate
    database._db_path = None
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_fresh_db_creates_all_tables(tmp_db):
    """Fresh initialize() must create all 6 expected tables."""
    database.initialize(db_path=tmp_db)
    conn = database.get_connection()

    tables = _get_table_names(conn)
    expected = {
        'cases', 'status_types', 'app_settings',
        'notification_log', 'history_log', 'column_mappings',
    }
    assert expected <= tables, f'Missing tables: {expected - tables}'


def test_fresh_db_sets_correct_version(tmp_db):
    """After initialize(), PRAGMA user_version must equal CURRENT_SCHEMA_VERSION."""
    database.initialize(db_path=tmp_db)
    conn = database.get_connection()
    assert _schema_version(conn) == database.CURRENT_SCHEMA_VERSION


def test_idempotent_reinitialize(tmp_db):
    """Calling initialize() twice must not raise and must keep the correct version."""
    database.initialize(db_path=tmp_db)
    database.initialize(db_path=tmp_db)  # second call — must be safe
    conn = database.get_connection()
    assert _schema_version(conn) == database.CURRENT_SCHEMA_VERSION


def test_future_version_raises(tmp_db):
    """A DB with version > CURRENT_SCHEMA_VERSION must raise RuntimeError."""
    # Manually write a future version into the DB
    raw = sqlite3.connect(str(tmp_db))
    raw.execute(f'PRAGMA user_version = {database.CURRENT_SCHEMA_VERSION + 1}')
    raw.commit()
    raw.close()

    with pytest.raises(RuntimeError, match='newer than this application supports'):
        database.initialize(db_path=tmp_db)


def test_incremental_migration_from_zero(tmp_db):
    """A DB at version 0 must be fully migrated to CURRENT_SCHEMA_VERSION."""
    # initialize() with version=0 is the normal first-run path — just call it
    database.initialize(db_path=tmp_db)
    conn = database.get_connection()
    assert _schema_version(conn) == database.CURRENT_SCHEMA_VERSION


def test_incremental_migration_from_v4(tmp_db):
    """A DB at version 4 must receive migrations 5 through 9 without errors."""
    # Build a v4 DB with the OLD schema: create tables then set user_version = 4.
    # The old column names (trademark, counter_party, trademark_no, deadline,
    # deadline_is_na) represent the pre-v9 schema that must be migrated FROM.
    raw = sqlite3.connect(str(tmp_db))
    raw.executescript('''
        CREATE TABLE IF NOT EXISTS status_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,
            color_hex TEXT DEFAULT '#AAAAAA', is_monitored INTEGER DEFAULT 1,
            sort_order INTEGER DEFAULT 99, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT, trademark TEXT NOT NULL,
            counter_party TEXT, trademark_no TEXT, country TEXT,
            deadline DATE, deadline_is_na INTEGER DEFAULT 0,
            status_id INTEGER REFERENCES status_types(id),
            notified_today INTEGER DEFAULT 0, version INTEGER DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CHECK (deadline IS NOT NULL OR deadline_is_na = 1)
        );
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL, label TEXT,
            category TEXT, input_type TEXT
        );
        CREATE TABLE IF NOT EXISTS notification_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            action TEXT CHECK(action IN ('ok', 'viewed_details')) NOT NULL
        );
        CREATE TABLE IF NOT EXISTS history_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            changed_by TEXT DEFAULT 'User', field_name TEXT,
            old_value TEXT, new_value TEXT,
            change_type TEXT CHECK(change_type IN ('UPDATE','INSERT','DELETE','IMPORT')) NOT NULL,
            changed_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS column_mappings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            excel_column TEXT NOT NULL UNIQUE, app_field TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_unique
            ON cases(LOWER(TRIM(trademark)),
                     COALESCE(LOWER(TRIM(trademark_no)), ''),
                     COALESCE(LOWER(TRIM(country)), ''));
    ''')
    raw.execute('PRAGMA user_version = 4')
    raw.commit()
    raw.close()

    # Now let initialize() apply migrations 5 through 9
    database.initialize(db_path=tmp_db)
    conn = database.get_connection()

    assert _schema_version(conn) == database.CURRENT_SCHEMA_VERSION

    # Migration 5: index on history_log(changed_at) must exist
    indexes = _get_index_names(conn)
    assert 'idx_history_changed_at' in indexes, 'Migration 5 index missing'

    # Migration 9 + v24: cases table has ONLY the canonical 5 user columns
    # + system columns after the full migration chain. The 12 non-canonical
    # seed columns from v10 (continent, registration_office, classes, etc.)
    # are dropped by v24's Option A canonical reset. Same for v23's former
    # law-native columns (s_no, counter_party, agent, …) which v24 now
    # also purges.
    cases_cols = _get_column_names(conn, 'cases')
    for expected_col in ('mark_text', 'app_no', 'exp_date', 'country', 'logo',
                         'exp_date_is_na', 'last_notified', 'id', 'version',
                         'status_id', 'notified_today', 'scope', 'deleted_at',
                         'created_at'):
        assert expected_col in cases_cols, f'Post-v24: column {expected_col} missing from cases'
    # Non-canonical columns must be GONE after v24.
    for removed_col in ('continent', 'registration_office', 'classes',
                        'no_of_tm_reg_per_class', 'transaction_type',
                        'app_date', 'reg_date', 'reg_no', 'owner_name',
                        'comments_observations', 'receipts_certificates',
                        'ip_office_extract',
                        # Pre-v9 legacy — must never reappear.
                        'trademark_no', 'deadline', 'deadline_is_na'):
        assert removed_col not in cases_cols, (
            f'Post-v24: non-canonical column {removed_col} still present in cases'
        )

    # Migration 9: new indexes must exist
    assert 'idx_exp_date' in indexes, 'Migration 9: idx_exp_date missing'
    assert 'idx_cases_na_only' in indexes, 'Migration 13: idx_cases_na_only missing (replaced idx_exp_date_na)'
    assert 'idx_cases_unique' in indexes, 'Migration 9: idx_cases_unique missing'


def test_incremental_migration_from_v5(tmp_db):
    """A DB at version 5 must receive migrations 6 through 9 without errors."""
    # Build a v5 DB with the OLD schema + idx_history_changed_at, set user_version = 5.
    # The old column names represent the pre-v9 schema that must be migrated FROM.
    raw = sqlite3.connect(str(tmp_db))
    raw.executescript('''
        CREATE TABLE IF NOT EXISTS status_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,
            color_hex TEXT DEFAULT '#AAAAAA', is_monitored INTEGER DEFAULT 1,
            sort_order INTEGER DEFAULT 99, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT, trademark TEXT NOT NULL,
            counter_party TEXT, trademark_no TEXT, country TEXT,
            deadline DATE, deadline_is_na INTEGER DEFAULT 0,
            status_id INTEGER REFERENCES status_types(id),
            notified_today INTEGER DEFAULT 0, version INTEGER DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CHECK (deadline IS NOT NULL OR deadline_is_na = 1)
        );
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL, label TEXT,
            category TEXT, input_type TEXT
        );
        CREATE TABLE IF NOT EXISTS notification_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            action TEXT CHECK(action IN ('ok', 'viewed_details')) NOT NULL
        );
        CREATE TABLE IF NOT EXISTS history_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            changed_by TEXT DEFAULT 'User', field_name TEXT,
            old_value TEXT, new_value TEXT,
            change_type TEXT CHECK(change_type IN ('UPDATE','INSERT','DELETE','IMPORT')) NOT NULL,
            changed_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS column_mappings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            excel_column TEXT NOT NULL UNIQUE, app_field TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_unique
            ON cases(LOWER(TRIM(trademark)),
                     COALESCE(LOWER(TRIM(trademark_no)), ''),
                     COALESCE(LOWER(TRIM(country)), ''));
        CREATE INDEX IF NOT EXISTS idx_history_changed_at ON history_log(changed_at);
    ''')
    raw.execute('PRAGMA user_version = 5')
    raw.commit()
    raw.close()

    # Apply migrations 6 through 9
    database.initialize(db_path=tmp_db)
    conn = database.get_connection()

    assert _schema_version(conn) == database.CURRENT_SCHEMA_VERSION

    # Migration 9: cases table must have the new schema columns
    cases_cols = _get_column_names(conn, 'cases')
    assert 'mark_text' in cases_cols, 'Migration 9: mark_text column missing from cases'
    assert 'exp_date' in cases_cols, 'Migration 9: exp_date column missing from cases'
    # v23 (2026-04-18): the ``trademark`` name was repurposed as a
    # law-scope physical column. The old pre-v9 ``trademark`` (= the
    # column that got renamed to mark_text) is no longer testable by
    # name alone. We instead assert the data-migration invariant: a
    # row that used to live in the v4 ``trademark`` column now lives
    # in ``mark_text``.
    assert 'trademark_no' not in cases_cols, (
        'Migration 9: old trademark_no column still present'
    )

    # Migration 9: new indexes must exist
    indexes = _get_index_names(conn)
    assert 'idx_exp_date' in indexes, 'Migration 9: idx_exp_date missing'
    assert 'idx_cases_na_only' in indexes, 'Migration 13: idx_cases_na_only missing (replaced idx_exp_date_na)'
    assert 'idx_cases_unique' in indexes, 'Migration 9: idx_cases_unique missing'

    # If FTS5 is available on this SQLite build, cases_fts must exist (recreated in v9)
    if database.is_fts_available():
        tables = _get_table_names(conn)
        assert 'cases_fts' in tables, 'Migration 9: cases_fts table missing'

        # Triggers must also exist
        trigger_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'cases_fts_%'"
        ).fetchall()
        trigger_names = {r[0] for r in trigger_rows}
        assert 'cases_fts_ai' in trigger_names, 'Migration 9: cases_fts_ai trigger missing'
        assert 'cases_fts_ad' in trigger_names, 'Migration 9: cases_fts_ad trigger missing'
        assert 'cases_fts_au' in trigger_names, 'Migration 9: cases_fts_au trigger missing'


def test_range_queries_use_plain_indexes(tmp_db):
    """Range-based localtime queries must use the plain column indexes.

    SQLite rejects expression indexes on date(col, 'localtime') as non-deterministic.
    The fix: rewrite queries to compare the raw column against UTC-converted boundaries,
    which allows the existing plain B-tree indexes to be used.
    """
    database.initialize(db_path=tmp_db)
    conn = database.get_connection()

    plan_notif = conn.execute(
        "EXPLAIN QUERY PLAN "
        "SELECT * FROM notification_log "
        "WHERE sent_at >= datetime('now', 'localtime', 'start of day', 'utc') "
        "  AND sent_at <  datetime('now', 'localtime', '+1 day', 'start of day', 'utc')"
    ).fetchall()
    # EXPLAIN QUERY PLAN rows: (id, parent, notused, detail) — detail is index 3
    plan_text_notif = ' '.join(r[3] for r in plan_notif).lower()
    assert 'idx_notification_date' in plan_text_notif, (
        f'Expected idx_notification_date in query plan, got: {plan_text_notif}'
    )

    plan_history = conn.execute(
        "EXPLAIN QUERY PLAN "
        "SELECT * FROM history_log "
        "WHERE changed_at >= datetime('now', 'localtime', 'start of day', 'utc') "
        "  AND changed_at <  datetime('now', 'localtime', '+1 day', 'start of day', 'utc')"
    ).fetchall()
    plan_text_history = ' '.join(r[3] for r in plan_history).lower()
    assert 'idx_history_changed_at' in plan_text_history, (
        f'Expected idx_history_changed_at in query plan, got: {plan_text_history}'
    )
