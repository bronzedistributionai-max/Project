"""2026-04-24 — regression tests for AUDIT finding F-015.

F-015: ``column_meta_db.add_column(..., essential_role='trademark_name')``
committed the role in ``column_meta`` but NEVER rebuilt the dependent
indexes (``idx_cases_unique``, ``idx_exp_date``,
``idx_cases_status_deadline``) nor the FTS5 triggers. Result: metadata
said trademark_name → my_mark while SQLite still enforced uniqueness
against mark_text — silent duplicate protection drift.

``set_essential_role()`` does rebuild correctly, with compensating
rollback on rebuild failure. The fix threads every role-at-creation
call through that same code path so ``add_column`` and
``set_essential_role`` share ONE source of truth for
"role-change ⇒ rebuild + rollback".

These tests lock the contract:
1) After ``add_column(..., essential_role=<X>)``, the role-driven DB
   structures must reference the NEW column, not the pre-existing
   canonical column.
2) Both trademark_name (idx_cases_unique, FTS triggers) and deadline
   (idx_exp_date, idx_cases_status_deadline) are covered.
3) The scope-separation invariant holds: assigning the role in the
   trademarks scope must not touch the law scope's indexes.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def fresh_db():
    """Isolated DB through the full migration chain (canonical v24)."""
    from modules import database
    tmp = Path(tempfile.mkdtemp()) / 'f015.db'
    database.initialize(db_path=tmp)
    yield database
    try:
        database.close_all()
    except Exception:
        pass


def _index_sql(conn, name: str) -> str | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (name,)
    ).fetchone()
    return row[0] if row else None


def _trigger_sql(conn, name: str) -> str | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?", (name,)
    ).fetchone()
    return row[0] if row else None


# ── add_column(essential_role='trademark_name') realigns idx_cases_unique ──

def test_add_column_with_trademark_name_role_rebuilds_unique_index(fresh_db):
    """F-015 regression: idx_cases_unique must track the NEW trademark
    column the moment add_column(role='trademark_name') returns."""
    from modules import column_meta_db
    from modules.database import get_connection

    conn = get_connection()

    # Pre-condition: canonical index on mark_text.
    before = _index_sql(conn, 'idx_cases_unique')
    assert before is not None
    assert '"mark_text"' in before
    assert '"my_mark"' not in before

    column_meta_db.add_column(
        'My Mark', column_type='text',
        column_name='my_mark', essential_role='trademark_name',
        scope='trademarks',
    )

    # Post-condition: index tracks my_mark, not mark_text.
    after = _index_sql(conn, 'idx_cases_unique')
    assert after is not None, 'idx_cases_unique disappeared after add_column'
    assert '"my_mark"' in after, (
        f'F-015 regression: role moved to my_mark but idx_cases_unique '
        f'still references: {after}'
    )
    assert '"mark_text"' not in after, (
        f'F-015 regression: idx_cases_unique still references the OLD '
        f'trademark column mark_text after the role moved: {after}'
    )


def test_add_column_with_trademark_name_role_rebuilds_fts_triggers(fresh_db):
    """F-015 regression: the FTS5 triggers that feed ``cases_fts`` must
    source the trademark text from the NEW column, otherwise search
    silently indexes stale data."""
    from modules import column_meta_db, database
    from modules.database import get_connection

    if not database.is_fts_available():
        pytest.skip('FTS5 not available on this SQLite build')

    conn = get_connection()

    column_meta_db.add_column(
        'My Mark', column_type='text',
        column_name='my_mark', essential_role='trademark_name',
        scope='trademarks',
    )

    # After the role moves, the INSERT trigger must pull mark_text from
    # new.my_mark (the new role target), not new.mark_text.
    ai_sql = _trigger_sql(conn, 'cases_fts_ai') or ''
    assert 'new."my_mark"' in ai_sql, (
        f'F-015 regression: FTS insert trigger still reads from the old '
        f'trademark column: {ai_sql}'
    )


# ── add_column(essential_role='deadline') realigns deadline indexes ────

def test_add_column_with_deadline_role_rebuilds_deadline_indexes(fresh_db):
    """F-015 regression: idx_exp_date and idx_cases_status_deadline must
    track the NEW deadline column. Without the rebuild, notification
    queries and ORDER BY deadline plans silently stop using the index."""
    from modules import column_meta_db
    from modules.database import get_connection

    conn = get_connection()

    column_meta_db.add_column(
        'Hearing Date', column_type='date',
        column_name='hearing_date', essential_role='deadline',
        scope='trademarks',
    )

    exp_sql = _index_sql(conn, 'idx_exp_date') or ''
    assert '"hearing_date"' in exp_sql, (
        f'F-015 regression: idx_exp_date still references the old '
        f'deadline column: {exp_sql}'
    )

    composite_sql = _index_sql(conn, 'idx_cases_status_deadline') or ''
    assert '"hearing_date"' in composite_sql, (
        f'F-015 regression: idx_cases_status_deadline still references '
        f'the old deadline column: {composite_sql}'
    )


# ── Scope invariant ─────────────────────────────────────────────────────

def test_add_column_role_in_trademarks_scope_does_not_steal_law_role(fresh_db):
    """The rebuild in the trademarks scope must not clobber the law
    scope's role assignment. column_meta row for the law scope remains
    intact, and the role-consumer query (get_column_for_role) returns
    the scope-local answer.
    """
    from modules import column_meta_db

    # Baseline: both scopes point trademark_name → mark_text (v24 canonical).
    assert column_meta_db.get_column_for_role('trademark_name', scope='trademarks') == 'mark_text'
    assert column_meta_db.get_column_for_role('trademark_name', scope='law') == 'mark_text'

    # Assign role in trademarks scope only.
    column_meta_db.add_column(
        'My Mark', column_type='text',
        column_name='my_mark', essential_role='trademark_name',
        scope='trademarks',
    )

    assert column_meta_db.get_column_for_role('trademark_name', scope='trademarks') == 'my_mark'
    # Law scope is untouched.
    assert column_meta_db.get_column_for_role('trademark_name', scope='law') == 'mark_text', (
        'F-015 regression: assigning role in trademarks scope leaked into '
        'the law scope'
    )


# ── End-to-end: uniqueness actually enforces against the NEW column ────

def test_uniqueness_post_add_column_enforces_new_column(fresh_db):
    """The ultimate proof: after add_column(role='trademark_name'),
    inserting two rows with the SAME my_mark but different mark_text
    must be rejected by the unique constraint. Pre-fix the rebuild
    did not happen so idx_cases_unique still enforced against mark_text
    — the uniqueness promise was broken.
    """
    import sqlite3
    from modules import cases_db, column_meta_db
    from modules.database import get_connection

    column_meta_db.add_column(
        'My Mark', column_type='text',
        column_name='my_mark', essential_role='trademark_name',
        scope='trademarks',
    )

    # First row: my_mark='DuplicateMark', app_no='A1', country='UAE'.
    cases_db.insert_case({
        'my_mark': 'DuplicateMark',
        'app_no': 'A1',
        'country': 'UAE',
        'exp_date_is_na': 1,
    })

    # Second row: SAME my_mark + app_no + country → must collide.
    with pytest.raises(Exception) as excinfo:
        cases_db.insert_case({
            'my_mark': 'DuplicateMark',
            'app_no': 'A1',
            'country': 'UAE',
            'exp_date_is_na': 1,
        })
    # The raised error must mention uniqueness/integrity; otherwise
    # the index is not enforcing what we asked it to.
    msg = str(excinfo.value).lower()
    assert any(
        token in msg
        for token in ('unique', 'duplicate', 'already', 'integrity')
    ), (
        f'F-015 regression: second row with identical my_mark was NOT '
        f'rejected. The unique index is not enforcing against the new '
        f'role column. Error: {excinfo.value!r}'
    )
