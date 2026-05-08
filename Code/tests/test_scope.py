"""Tests for v16 workspace scope feature.

Verifies:
- Schema migration adds 'scope' column with the correct default.
- insert_case stamps the active scope on every new row.
- Reads filter by active scope by default.
- The same trademark/app/country can coexist across scopes.
- get_all_with_status(scope='*') returns ALL workspaces (used by the
  notification scheduler so deadlines fire regardless of which tab is open).
- app_state get/set_active_scope round-trips and validates.
"""

from __future__ import annotations

import pytest

from modules import database, cases_db
from modules.database import (
    SCOPE_TRADEMARKS, SCOPE_LAW, VALID_SCOPES, DEFAULT_SCOPE,
)
from utils import app_state


@pytest.fixture
def tmp_db(tmp_path):
    """Isolated DB with schema v16 ready."""
    db_path = tmp_path / 'scope.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)
    # Always start tests on the trademarks scope.
    app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
    yield db_path
    # Reset active scope so leakage between tests is impossible.
    app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


# ══════════════════════════════════════════════════════════════════════════
#  Schema
# ══════════════════════════════════════════════════════════════════════════

class TestSchema:
    def test_scope_column_exists(self, tmp_db):
        conn = database.get_connection()
        cols = {r[1]: r for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
        assert 'scope' in cols
        # NOT NULL with default.
        assert cols['scope'][3] == 1  # notnull
        assert cols['scope'][4] is not None  # has default

    def test_scope_index_exists(self, tmp_db):
        conn = database.get_connection()
        names = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            ).fetchall()
        }
        assert 'idx_cases_scope' in names

    def test_unique_index_includes_scope(self, tmp_db):
        conn = database.get_connection()
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name='idx_cases_unique'"
        ).fetchone()
        assert row is not None
        assert 'scope' in row[0].lower()


# ══════════════════════════════════════════════════════════════════════════
#  app_state
# ══════════════════════════════════════════════════════════════════════════

class TestActiveScopeState:
    def test_default_is_trademarks(self, tmp_db):
        assert app_state.get_active_scope() == DEFAULT_SCOPE
        assert DEFAULT_SCOPE == SCOPE_TRADEMARKS

    def test_round_trip(self, tmp_db):
        app_state.set_active_scope(SCOPE_LAW, persist=False, publish=False)
        assert app_state.get_active_scope() == SCOPE_LAW
        app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
        assert app_state.get_active_scope() == SCOPE_TRADEMARKS

    def test_invalid_scope_rejected(self, tmp_db):
        with pytest.raises(ValueError):
            app_state.set_active_scope('garbage', persist=False, publish=False)

    def test_valid_scopes_constant(self):
        assert SCOPE_TRADEMARKS in VALID_SCOPES
        assert SCOPE_LAW in VALID_SCOPES
        assert len(VALID_SCOPES) == 2


# ══════════════════════════════════════════════════════════════════════════
#  insert + read with scope
# ══════════════════════════════════════════════════════════════════════════

class TestScopedInsertRead:
    def test_insert_stamps_active_scope(self, tmp_db):
        app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
        cid = cases_db.insert_case({
            'mark_text': 'TMBrand',
            'exp_date': '2026-06-01',
            'exp_date_is_na': 0,
        })
        conn = database.get_connection()
        row = conn.execute('SELECT scope FROM cases WHERE id=?', (cid,)).fetchone()
        assert row[0] == SCOPE_TRADEMARKS

    def test_insert_explicit_scope_overrides_active(self, tmp_db):
        """v23 (2026-04-18): law inserts use LAW-domain columns.
        ``exp_date`` / ``app_no`` / ``country`` are no longer registered
        in the law scope, so the validator rejects them. Law's equivalent
        is ``mark_text`` (Client / Brand Owner) + the native law columns.
        """
        app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
        cid = cases_db.insert_case(
            {'mark_text': 'LawClient', 's_no': '1'},
            scope=SCOPE_LAW,
        )
        conn = database.get_connection()
        row = conn.execute('SELECT scope FROM cases WHERE id=?', (cid,)).fetchone()
        assert row[0] == SCOPE_LAW

    def test_get_all_filters_by_active_scope(self, tmp_db):
        cases_db.insert_case(
            {'mark_text': 'A', 'exp_date': '2026-06-01', 'exp_date_is_na': 0},
            scope=SCOPE_TRADEMARKS,
        )
        # v23: law scope does not register exp_date — use a law-native
        # insert payload.
        cases_db.insert_case(
            {'mark_text': 'B', 's_no': '2'},
            scope=SCOPE_LAW,
        )
        # While active=trademarks, only A is visible.
        app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
        rows = cases_db.get_all_with_status(scope=None)
        names = {r['mark_text'] for r in rows}
        assert 'A' in names and 'B' not in names

        # Switch to law — now only B.
        app_state.set_active_scope(SCOPE_LAW, persist=False, publish=False)
        rows = cases_db.get_all_with_status(scope=None)
        names = {r['mark_text'] for r in rows}
        assert 'B' in names and 'A' not in names

    def test_get_all_star_returns_both(self, tmp_db):
        cases_db.insert_case(
            {'mark_text': 'A', 'exp_date': '2026-06-01', 'exp_date_is_na': 0},
            scope=SCOPE_TRADEMARKS,
        )
        cases_db.insert_case(
            {'mark_text': 'B', 's_no': '1'},
            scope=SCOPE_LAW,
        )
        rows = cases_db.get_all_with_status(scope='*')
        names = {r['mark_text'] for r in rows}
        assert 'A' in names and 'B' in names

    def test_get_filtered_respects_scope(self, tmp_db):
        """v23: cross-scope tests no longer share (app_no, country, exp_date)
        because those columns are scope-exclusive to trademarks. We still
        verify scope isolation using the one column that exists in both
        (mark_text) + each scope's native key (app_no vs
        trademark_no_case_no)."""
        cases_db.insert_case(
            {'mark_text': 'Same', 'app_no': '1', 'country': 'UAE',
             'exp_date': '2026-06-01', 'exp_date_is_na': 0},
            scope=SCOPE_TRADEMARKS,
        )
        cases_db.insert_case(
            {'mark_text': 'Same',
             'trademark_no_case_no': 'Case-1',
             's_no': '1'},
            scope=SCOPE_LAW,
        )
        # Same mark_text in BOTH scopes — must coexist (scope is part
        # of the unique index).
        conn = database.get_connection()
        total = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
        assert total == 2

        app_state.set_active_scope(SCOPE_TRADEMARKS, persist=False, publish=False)
        tm_rows = cases_db.get_filtered({}, scope=None)
        assert len(tm_rows) == 1

        app_state.set_active_scope(SCOPE_LAW, persist=False, publish=False)
        law_rows = cases_db.get_filtered({}, scope=None)
        assert len(law_rows) == 1


# ══════════════════════════════════════════════════════════════════════════
#  Cross-scope uniqueness
# ══════════════════════════════════════════════════════════════════════════

class TestCrossScopeUniqueness:
    def test_same_key_different_scopes_ok(self, tmp_db):
        """The unique index includes scope — same trademark in two
        workspaces must NOT raise IntegrityError.

        v23 (2026-04-18): the law insert uses a law-native payload
        because ``app_no``/``country``/``exp_date`` are no longer
        registered in the law scope after the v23 seed cleanup.
        """
        cases_db.insert_case(
            {'mark_text': 'X', 'app_no': '1', 'country': 'UAE',
             'exp_date': '2026-06-01', 'exp_date_is_na': 0},
            scope=SCOPE_TRADEMARKS,
        )
        # Second insert with the same mark_text in law scope — must
        # coexist because scope is part of the unique index.
        cases_db.insert_case(
            {'mark_text': 'X',
             'trademark_no_case_no': 'Case-1',
             's_no': '1'},
            scope=SCOPE_LAW,
        )

    def test_same_key_same_scope_blocked(self, tmp_db):
        """Within a single scope, the unique index still rejects duplicates."""
        cases_db.insert_case(
            {'mark_text': 'Y', 'app_no': '2', 'country': 'EG',
             'exp_date': '2026-06-01', 'exp_date_is_na': 0},
            scope=SCOPE_TRADEMARKS,
        )
        from utils.exceptions import DatabaseError
        with pytest.raises(DatabaseError):
            cases_db.insert_case(
                {'mark_text': 'Y', 'app_no': '2', 'country': 'EG',
                 'exp_date': '2026-06-01', 'exp_date_is_na': 0},
                scope=SCOPE_TRADEMARKS,
            )


# ══════════════════════════════════════════════════════════════════════════
#  get_all_keys (used by import duplicate detection)
# ══════════════════════════════════════════════════════════════════════════

class TestGetAllKeysScoped:
    def test_returns_only_target_scope(self, tmp_db):
        """v23 (2026-04-18): law insert uses law-native payload."""
        cases_db.insert_case(
            {'mark_text': 'TM', 'app_no': '1', 'country': 'UAE',
             'exp_date': '2026-06-01', 'exp_date_is_na': 0},
            scope=SCOPE_TRADEMARKS,
        )
        cases_db.insert_case(
            {'mark_text': 'LW',
             'trademark_no_case_no': 'Case-LW-1',
             's_no': '1'},
            scope=SCOPE_LAW,
        )
        tm_keys = cases_db.get_all_keys(scope=SCOPE_TRADEMARKS)
        law_keys = cases_db.get_all_keys(scope=SCOPE_LAW)
        # Each scope returns only its own row.
        assert len(tm_keys) == 1
        assert len(law_keys) == 1
        # Both scopes' trademark_name role resolves to mark_text, so the
        # same physical column holds the value in both.
        from modules import column_meta_db
        tm_col = column_meta_db.get_essential_mapping().get('trademark_name', 'mark_text')
        assert tm_keys[0][tm_col] == 'TM'
        assert law_keys[0][tm_col] == 'LW'
