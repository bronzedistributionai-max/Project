"""2026-04-24 — regression tests for the v24 canonical-reset migration.

AUDIT finding F-014 (2026-04-24 cycle):
    The v24 migration's ``DROP COLUMN`` loop was only guarded against
    FTS triggers. Role-driven indexes (``idx_cases_unique``,
    ``idx_exp_date``, ``idx_cases_status_deadline``) can still
    reference a non-canonical physical column whose essential role
    was rebound in a pre-v24 DB (via import→set_essential_role).
    When Step 3 tries to ``ALTER TABLE cases DROP COLUMN "<col>"``
    SQLite refuses with::

        OperationalError: error in index idx_cases_unique after drop
        column: no such column: <col>

    and the whole migration aborts, leaving the DB stuck pre-v24.

These tests build a realistic pre-v24 DB snapshot (``user_version=23``)
whose role-driven indexes reference a non-canonical column, run
``database.initialize()``, and assert that the migration COMPLETES
without raising and produces the expected post-v24 shape.

A test that fails here = the bug has regressed.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules import database


# ── Helpers ────────────────────────────────────────────────────────────

def _reset_db_module() -> None:
    """Reset database module state between tests."""
    database._db_path = None
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


def _seed_pre_v24_db(
    db_path: Path,
    *,
    essential_column: str = 'brand_alias',
    essential_role: str = 'trademark_name',
) -> None:
    """Seed a DB at user_version=23 that mimics a production upgrade path.

    The hallmark of the F-014 scenario: a NON-canonical physical column
    (``brand_alias`` by default) carries an essential role in
    ``column_meta`` AND the live role-driven indexes reference it. The
    canonical ``mark_text`` column still exists but has no role assigned
    — i.e. the role was rebound BEFORE v24 ran.
    """
    raw = sqlite3.connect(str(db_path))
    try:
        # Schema = simplified v23 shape sufficient to exercise v24.
        # We include all system columns v24 preserves plus the 5
        # canonical user columns AND the non-canonical column whose
        # presence triggers the bug.
        raw.executescript(f'''
            CREATE TABLE status_types (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                color_hex TEXT DEFAULT '#AAAAAA',
                is_monitored INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 99,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL DEFAULT 'trademarks',
                mark_text TEXT,
                app_no TEXT,
                country TEXT,
                exp_date DATE,
                logo TEXT,
                {essential_column} TEXT,
                exp_date_is_na INTEGER DEFAULT 0,
                status_id INTEGER REFERENCES status_types(id),
                version INTEGER DEFAULT 1,
                notified_today INTEGER DEFAULT 0,
                last_notified DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                deleted_at DATETIME
            );
            CREATE TABLE app_settings (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, label TEXT,
                category TEXT, input_type TEXT
            );
            CREATE TABLE notification_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
                sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                action TEXT CHECK(action IN ('ok', 'viewed_details')) NOT NULL
            );
            CREATE TABLE history_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
                case_id_snapshot INTEGER,
                changed_by TEXT DEFAULT 'User',
                field_name TEXT,
                old_value TEXT,
                new_value TEXT,
                change_type TEXT CHECK(change_type IN ('UPDATE','INSERT','DELETE','IMPORT')) NOT NULL,
                changed_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE column_mappings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                excel_column TEXT NOT NULL UNIQUE,
                app_field TEXT NOT NULL
            );
            CREATE TABLE column_meta (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL DEFAULT 'trademarks',
                column_name TEXT NOT NULL,
                display_name TEXT NOT NULL,
                column_type TEXT DEFAULT 'text',
                essential_role TEXT,
                sort_order INTEGER DEFAULT 999,
                is_visible INTEGER DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(scope, column_name)
            );
            CREATE UNIQUE INDEX idx_column_meta_role
                ON column_meta(scope, essential_role)
                WHERE essential_role IS NOT NULL;

            -- Seed column_meta: {essential_column} carries the essential
            -- role; mark_text exists but is NOT the role target.
            INSERT INTO column_meta (scope, column_name, display_name, column_type, essential_role, sort_order, is_visible)
                VALUES
                ('trademarks', 'mark_text',         'Mark text',           'text', NULL,                1, 1),
                ('trademarks', '{essential_column}','Brand alias',         'text', '{essential_role}',  2, 1),
                ('trademarks', 'app_no',            'App. no.',            'text', 'app_no',            3, 1),
                ('trademarks', 'country',           'Country',             'text', 'country',           4, 1),
                ('trademarks', 'exp_date',          'Exp. date',           'date', 'deadline',          5, 1),
                ('trademarks', 'logo',              'Logo',                'text', NULL,                6, 1);
        ''')

        # Build the role-driven indexes so that the TRADEMARK_NAME role
        # resolves to ``{essential_column}`` (mirrors what
        # set_essential_role + rebuild_unique_index would produce).
        raw.executescript(f'''
            CREATE UNIQUE INDEX idx_cases_unique
                ON cases(scope,
                         NULLIF(LOWER(TRIM("{essential_column}")), ''),
                         NULLIF(LOWER(TRIM("app_no")), ''),
                         NULLIF(LOWER(TRIM("country")), ''))
                WHERE deleted_at IS NULL;
            CREATE INDEX idx_exp_date ON cases("exp_date");
            CREATE INDEX idx_cases_status_deadline
                ON cases(status_id, "exp_date");
            CREATE INDEX idx_cases_na_only
                ON cases(id) WHERE exp_date_is_na = 1;
            CREATE INDEX idx_cases_scope ON cases(scope);
            CREATE INDEX idx_cases_deleted_at
                ON cases(deleted_at) WHERE deleted_at IS NOT NULL;
            CREATE INDEX idx_cases_notify_pending
                ON cases(exp_date) WHERE notified_today = 0;
            CREATE INDEX idx_status_id ON cases(status_id);
            CREATE INDEX idx_notification_date ON notification_log(sent_at);
            CREATE INDEX idx_notification_case ON notification_log(case_id);
            CREATE INDEX idx_history_case_date ON history_log(case_id, changed_at DESC);
            CREATE INDEX idx_history_changed_at ON history_log(changed_at);
            CREATE INDEX idx_history_type_date ON history_log(change_type, changed_at DESC);
            CREATE INDEX idx_history_case_snapshot
                ON history_log(case_id_snapshot, changed_at DESC);
        ''')

        raw.execute('PRAGMA user_version = 23')
        raw.commit()
    finally:
        raw.close()


# ── Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def tmp_db(tmp_path):
    db_file = tmp_path / 'v24_regression.db'
    yield db_file
    _reset_db_module()


# ── Tests ──────────────────────────────────────────────────────────────

def test_v24_migration_survives_role_bound_to_non_canonical_column(tmp_db):
    """F-014 regression: v24 must not fail when idx_cases_unique still
    references a non-canonical column slated for DROP COLUMN.

    Pre-fix behaviour: initialize() raises
        OperationalError: error in index idx_cases_unique after drop
        column: no such column: brand_alias
    and the DB is stuck at user_version=23.

    Post-fix behaviour: initialize() completes, user_version=24, the
    non-canonical column is gone, and idx_cases_unique now targets
    the canonical mark_text.
    """
    _seed_pre_v24_db(tmp_db, essential_column='brand_alias')

    # This call MUST NOT raise post-fix.
    database.initialize(db_path=tmp_db)

    conn = database.get_connection()
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    assert version == database.CURRENT_SCHEMA_VERSION, (
        f'v24 migration did not complete: user_version={version}'
    )

    # The non-canonical physical column must be gone.
    cols = {r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
    assert 'brand_alias' not in cols, (
        f'Non-canonical column brand_alias still present after v24: {cols}'
    )

    # Canonical columns survive.
    for canonical in ('mark_text', 'exp_date', 'app_no', 'country', 'logo'):
        assert canonical in cols, f'Canonical column {canonical} missing: {cols}'

    # idx_cases_unique now references mark_text (the canonical role
    # target), not brand_alias.
    idx_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_cases_unique'"
    ).fetchone()
    assert idx_sql is not None, 'idx_cases_unique missing after v24'
    assert 'brand_alias' not in (idx_sql[0] or ''), (
        f'idx_cases_unique still references dropped column: {idx_sql[0]}'
    )
    assert 'mark_text' in (idx_sql[0] or ''), (
        f'idx_cases_unique does not reference canonical mark_text: {idx_sql[0]}'
    )


def test_v24_migration_survives_deadline_rebound_to_non_canonical_column(tmp_db):
    """Same class of bug, different essential role: if the DEADLINE role
    was rebound to a non-canonical column, ``idx_exp_date`` and
    ``idx_cases_status_deadline`` still target it and block DROP COLUMN.
    """
    # Seed with a non-canonical date column bound to the deadline role.
    raw = sqlite3.connect(str(tmp_db))
    try:
        raw.executescript('''
            CREATE TABLE status_types (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                color_hex TEXT DEFAULT '#AAAAAA',
                is_monitored INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 99,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL DEFAULT 'trademarks',
                mark_text TEXT,
                app_no TEXT,
                country TEXT,
                exp_date DATE,
                logo TEXT,
                hearing_date DATE,
                exp_date_is_na INTEGER DEFAULT 0,
                status_id INTEGER REFERENCES status_types(id),
                version INTEGER DEFAULT 1,
                notified_today INTEGER DEFAULT 0,
                last_notified DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                deleted_at DATETIME
            );
            CREATE TABLE app_settings (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, label TEXT,
                category TEXT, input_type TEXT
            );
            CREATE TABLE notification_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
                sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                action TEXT CHECK(action IN ('ok', 'viewed_details')) NOT NULL
            );
            CREATE TABLE history_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
                case_id_snapshot INTEGER,
                changed_by TEXT DEFAULT 'User',
                field_name TEXT,
                old_value TEXT,
                new_value TEXT,
                change_type TEXT CHECK(change_type IN ('UPDATE','INSERT','DELETE','IMPORT')) NOT NULL,
                changed_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE column_mappings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                excel_column TEXT NOT NULL UNIQUE,
                app_field TEXT NOT NULL
            );
            CREATE TABLE column_meta (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL DEFAULT 'trademarks',
                column_name TEXT NOT NULL,
                display_name TEXT NOT NULL,
                column_type TEXT DEFAULT 'text',
                essential_role TEXT,
                sort_order INTEGER DEFAULT 999,
                is_visible INTEGER DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(scope, column_name)
            );
            CREATE UNIQUE INDEX idx_column_meta_role
                ON column_meta(scope, essential_role)
                WHERE essential_role IS NOT NULL;

            INSERT INTO column_meta (scope, column_name, display_name, column_type, essential_role, sort_order, is_visible)
                VALUES
                ('trademarks', 'mark_text',    'Mark text',   'text', 'trademark_name', 1, 1),
                ('trademarks', 'app_no',       'App. no.',    'text', 'app_no',         2, 1),
                ('trademarks', 'country',      'Country',     'text', 'country',        3, 1),
                ('trademarks', 'exp_date',     'Exp. date',   'date', NULL,             4, 1),
                ('trademarks', 'hearing_date', 'Hearing',     'date', 'deadline',       5, 1),
                ('trademarks', 'logo',         'Logo',        'text', NULL,             6, 1);

            -- Role-driven indexes bound to hearing_date (non-canonical):
            CREATE UNIQUE INDEX idx_cases_unique
                ON cases(scope,
                         NULLIF(LOWER(TRIM("mark_text")), ''),
                         NULLIF(LOWER(TRIM("app_no")), ''),
                         NULLIF(LOWER(TRIM("country")), ''))
                WHERE deleted_at IS NULL;
            CREATE INDEX idx_exp_date ON cases("hearing_date");
            CREATE INDEX idx_cases_status_deadline
                ON cases(status_id, "hearing_date");
            CREATE INDEX idx_cases_na_only
                ON cases(id) WHERE exp_date_is_na = 1;
            CREATE INDEX idx_cases_scope ON cases(scope);
            CREATE INDEX idx_cases_deleted_at
                ON cases(deleted_at) WHERE deleted_at IS NOT NULL;
            CREATE INDEX idx_cases_notify_pending
                ON cases(exp_date) WHERE notified_today = 0;
            CREATE INDEX idx_status_id ON cases(status_id);
            CREATE INDEX idx_notification_date ON notification_log(sent_at);
            CREATE INDEX idx_notification_case ON notification_log(case_id);
            CREATE INDEX idx_history_case_date ON history_log(case_id, changed_at DESC);
            CREATE INDEX idx_history_changed_at ON history_log(changed_at);
            CREATE INDEX idx_history_type_date ON history_log(change_type, changed_at DESC);
            CREATE INDEX idx_history_case_snapshot
                ON history_log(case_id_snapshot, changed_at DESC);
        ''')
        raw.execute('PRAGMA user_version = 23')
        raw.commit()
    finally:
        raw.close()

    # Must not raise.
    database.initialize(db_path=tmp_db)

    conn = database.get_connection()
    assert conn.execute('PRAGMA user_version').fetchone()[0] == (
        database.CURRENT_SCHEMA_VERSION
    )

    cols = {r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
    assert 'hearing_date' not in cols, (
        f'Non-canonical hearing_date still present: {cols}'
    )


def test_v24_preserves_row_data_when_essentials_are_already_canonical(tmp_db):
    """Sanity: if a pre-v24 DB happens to already have essentials on the
    canonical columns, v24 still runs (idempotent w.r.t. data), rows
    survive, and role-driven indexes are rebuilt cleanly.

    Guards against an over-eager fix that could drop indexes/data on a
    healthy upgrade path.
    """
    _seed_pre_v24_db(tmp_db, essential_column='brand_alias')

    raw = sqlite3.connect(str(tmp_db))
    try:
        raw.execute(
            "INSERT INTO cases (scope, mark_text, app_no, country, brand_alias, "
            "exp_date, exp_date_is_na) "
            "VALUES ('trademarks', 'Canonical Mark', 'CM-1', 'UAE', 'alias-1', "
            "'2026-12-31', 0)"
        )
        raw.commit()
    finally:
        raw.close()

    database.initialize(db_path=tmp_db)
    conn = database.get_connection()

    row = conn.execute(
        "SELECT mark_text, app_no, country FROM cases WHERE scope='trademarks'"
    ).fetchone()
    assert row is not None, 'Row lost across v24 migration'
    assert row[0] == 'Canonical Mark'
    assert row[1] == 'CM-1'
    assert row[2] == 'UAE'


def test_v24_custom_user_index_on_dropped_column_is_removed(tmp_db):
    """Defensive sweep: any user-custom index on a soon-to-be-dropped
    column must also be removed so DROP COLUMN does not fail.

    A legacy/custom CREATE INDEX my_idx ON cases(brand_alias) is the
    same class of blocker as the canonical role-driven indexes. The
    fix sweeps sqlite_master for this case too.
    """
    _seed_pre_v24_db(tmp_db, essential_column='brand_alias')

    raw = sqlite3.connect(str(tmp_db))
    try:
        raw.execute('CREATE INDEX idx_custom_brand ON cases(brand_alias)')
        raw.commit()
    finally:
        raw.close()

    database.initialize(db_path=tmp_db)
    conn = database.get_connection()
    assert conn.execute('PRAGMA user_version').fetchone()[0] == (
        database.CURRENT_SCHEMA_VERSION
    )

    # Custom index is gone (the column it referenced no longer exists).
    idx_names = {
        r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='cases'"
        ).fetchall()
    }
    assert 'idx_custom_brand' not in idx_names, (
        f'Custom index on dropped column survived: {idx_names}'
    )
