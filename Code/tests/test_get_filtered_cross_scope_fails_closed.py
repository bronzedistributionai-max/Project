"""2026-04-24 — regression tests for AUDIT finding F-018.

F-018: ``cases_db.get_filtered`` silently dropped ``column_values`` and
``column_date_ranges`` predicates when called with ``scope='*'``.
The docstring explicitly declared both filters as "Not supported with
scope='*'", but the guards were written as ``if _cv and scope != '*':``
/ ``if _cdr and scope != '*':`` — i.e. "skip if cross-scope" instead
of "raise if cross-scope". The query then executed with the column
filter missing from the WHERE clause and returned broader result sets
than the caller asked for. That is a fail-open query bug: an RPC or
automation caller believes it is filtering across workspaces while
receiving effectively unfiltered data.

The fix raises ``DatabaseError`` as early as possible when either
unsupported filter combination is passed. If cross-scope column
filtering is ever required as a product feature, it should be
implemented explicitly per workspace — not silently relaxed.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def two_scope_db():
    """Seed one row in each scope so cross-scope queries have something
    to (mis-)return."""
    from modules import cases_db, database, settings_db
    tmp = Path(tempfile.mkdtemp()) / 'f018_cross_scope.db'
    database.initialize(db_path=tmp)
    settings_db.insert_defaults()

    cases_db.insert_case({
        'mark_text': 'TM-US', 'app_no': 'APP1', 'country': 'US',
        'exp_date': '2026-06-01', 'exp_date_is_na': 0,
    }, scope='trademarks')
    cases_db.insert_case({
        'mark_text': 'LAW-FR', 'app_no': 'APP2', 'country': 'FR',
        'exp_date': '2030-01-01', 'exp_date_is_na': 0,
    }, scope='law')

    yield database
    try:
        database.close_all()
    except Exception:
        pass


# ── F-018 core: cross-scope + column_values must raise ─────────────────

def test_cross_scope_with_column_values_raises(two_scope_db):
    """F-018 regression: ``column_values`` is documented as unsupported
    with ``scope='*'``. Pre-fix the filter was silently dropped and
    both rows were returned. Post-fix the call raises ``DatabaseError``
    so the caller knows the filter was not applied."""
    from modules import cases_db
    from utils.exceptions import DatabaseError

    with pytest.raises(DatabaseError) as excinfo:
        cases_db.get_filtered(
            {'column_values': {'country': ['US']}}, scope='*',
        )
    msg = str(excinfo.value).lower()
    assert 'column_values' in msg or 'cross-scope' in msg or 'scope' in msg, (
        f'Expected a message naming column_values / scope. Got: {excinfo.value}'
    )


def test_cross_scope_with_column_date_ranges_raises(two_scope_db):
    """F-018 regression, date-range branch. Same class of bug."""
    from modules import cases_db
    from utils.exceptions import DatabaseError

    with pytest.raises(DatabaseError) as excinfo:
        cases_db.get_filtered(
            {'column_date_ranges': {'exp_date': ('2026-01-01', '2026-12-31', False)}},
            scope='*',
        )
    msg = str(excinfo.value).lower()
    assert 'column_date_ranges' in msg or 'cross-scope' in msg or 'scope' in msg


def test_cross_scope_with_both_filters_raises(two_scope_db):
    """Both filters present — should still raise, not silently do either."""
    from modules import cases_db
    from utils.exceptions import DatabaseError

    with pytest.raises(DatabaseError):
        cases_db.get_filtered(
            {
                'column_values': {'country': ['US']},
                'column_date_ranges': {'exp_date': ('2026-01-01', '2026-12-31', False)},
            },
            scope='*',
        )


# ── Empty column filter dicts do NOT trigger the raise ─────────────────

def test_cross_scope_with_empty_column_values_dict_is_allowed(two_scope_db):
    """An empty ``column_values={}`` / ``column_date_ranges={}`` is a
    no-op filter, not an unsupported one. It must not raise; the
    caller just gets all cross-scope rows."""
    from modules import cases_db

    # Should NOT raise — empty dict means "no column-level filter".
    rows = cases_db.get_filtered(
        {'column_values': {}, 'column_date_ranges': {}}, scope='*',
    )
    # Both rows present since we asked for no filters.
    assert len(rows) == 2


def test_cross_scope_without_column_filters_still_works(two_scope_db):
    """Happy path: cross-scope query with ONLY supported filters
    (status filters, scope='*') continues to work unchanged."""
    from modules import cases_db

    rows = cases_db.get_filtered({}, scope='*')
    assert len(rows) == 2
    scopes = sorted(r.get('scope') for r in rows)
    assert scopes == ['law', 'trademarks']


# ── Single-scope path is unchanged ─────────────────────────────────────

def test_single_scope_column_values_filter_still_works(two_scope_db):
    """The single-scope path that the UI actually uses must keep
    working. Only the cross-scope path is changed."""
    from modules import cases_db

    rows = cases_db.get_filtered(
        {'column_values': {'country': ['US']}}, scope='trademarks',
    )
    assert len(rows) == 1
    assert rows[0]['country'] == 'US'


def test_single_scope_column_date_ranges_filter_still_works(two_scope_db):
    from modules import cases_db

    rows = cases_db.get_filtered(
        {'column_date_ranges': {'exp_date': ('2026-01-01', '2026-12-31', False)}},
        scope='trademarks',
    )
    assert len(rows) == 1
    assert rows[0]['exp_date'] == '2026-06-01'
