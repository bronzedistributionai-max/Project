"""2026-04-24 — regression tests for AUDIT finding F-017.

F-017: ``history_db.get_notified_today()`` joined the
"latest-per-case" subquery back to ``notification_log`` via::

    ON latest.case_id = nl.case_id AND latest.last_rowid = nl.rowid

When a case is hard-deleted / purged, SQLite's
``ON DELETE SET NULL`` action on ``notification_log.case_id`` turns
the column into ``NULL`` so the audit row survives the purge. But
``NULL = NULL`` is not true in SQL three-valued logic, so the
INNER JOIN silently drops every such row BEFORE the outer ``WHERE
nl.case_id IS NULL OR ...`` clause can preserve it. The "Today's
Alerts" surface therefore hides purged-case audit rows that the
schema explicitly promised to keep visible.

The fix simplifies the join to ``ON latest.last_rowid = nl.rowid``
only. ``rowid`` is unique across ``notification_log`` (it is the
INTEGER PRIMARY KEY AUTOINCREMENT); each subquery group maps to
exactly one rowid; no two groups share a rowid. The ``case_id``
equality was redundant AND the vector for the NULL-unsafe bug.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def fresh_db():
    from modules import database, settings_db
    tmp = Path(tempfile.mkdtemp()) / 'f017_null_join.db'
    database.initialize(db_path=tmp)
    settings_db.insert_defaults()
    yield database
    try:
        database.close_all()
    except Exception:
        pass


# ── Core F-017: purged audit row must survive get_notified_today ──────

def test_get_notified_today_preserves_purged_notification_rows(fresh_db):
    """F-017 regression: a notification_log row whose case was purged
    (``case_id`` is now NULL because of ON DELETE SET NULL) must still
    appear in ``get_notified_today`` so the user keeps the audit trail.
    """
    from modules import database, history_db

    conn = database.get_connection()
    conn.execute(
        "INSERT INTO notification_log (case_id, sent_at, action) "
        "VALUES (NULL, datetime('now','localtime'), 'ok')"
    )
    conn.commit()

    rows = history_db.get_notified_today()
    assert len(rows) == 1, (
        f'F-017 regression: purged notification row was dropped by the '
        f'NULL-unsafe JOIN. Expected 1 row, got {len(rows)}. '
        f'Raw rows: {rows}'
    )
    assert rows[0]['case_id'] is None
    assert rows[0]['action'] == 'ok'


def test_get_notified_today_keeps_live_case_rows(fresh_db):
    """Sanity: the fix must not break the happy path. A notification
    for a LIVE case continues to appear with the case columns joined."""
    from modules import cases_db, database, history_db

    case_id = cases_db.insert_case({
        'mark_text': 'LIVE-MARK',
        'app_no': 'APP-LIVE',
        'country': 'US',
        'exp_date_is_na': 1,
    })

    conn = database.get_connection()
    conn.execute(
        "INSERT INTO notification_log (case_id, sent_at, action) "
        "VALUES (?, datetime('now','localtime'), 'ok')",
        (case_id,),
    )
    conn.commit()

    rows = history_db.get_notified_today()
    live_rows = [r for r in rows if r['case_id'] == case_id]
    assert len(live_rows) == 1
    # The case columns were projected via the LEFT JOIN.
    assert live_rows[0].get('mark_text') == 'LIVE-MARK'


def test_get_notified_today_mixes_live_and_purged(fresh_db):
    """End-to-end: a live row and a purged row must BOTH appear. Pre-fix
    the purged row disappeared silently, leaving only the live one."""
    from modules import cases_db, database, history_db

    case_id = cases_db.insert_case({
        'mark_text': 'LIVE-MIX',
        'app_no': 'APP-MIX',
        'country': 'US',
        'exp_date_is_na': 1,
    })
    conn = database.get_connection()
    conn.execute(
        "INSERT INTO notification_log (case_id, sent_at, action) "
        "VALUES (?, datetime('now','localtime'), 'ok')",
        (case_id,),
    )
    conn.execute(
        "INSERT INTO notification_log (case_id, sent_at, action) "
        "VALUES (NULL, datetime('now','localtime'), 'ok')"
    )
    conn.commit()

    rows = history_db.get_notified_today()
    assert len(rows) == 2, (
        f'F-017 regression: expected both live and purged rows; '
        f'got {len(rows)}. Rows: {rows}'
    )
    case_ids = sorted(
        (-1 if r['case_id'] is None else r['case_id']) for r in rows
    )
    assert -1 in case_ids  # placeholder for NULL
    assert case_id in case_ids


# ── Latest-per-case invariant unchanged by the fix ─────────────────────

def test_get_notified_today_returns_latest_per_case(fresh_db):
    """If a case has TWO notifications today, only the latest one
    should appear (one row per case). The fix preserves this semantic
    by relying on MAX(rowid) in the subquery, which remains unique
    within each GROUP BY case_id group.
    """
    from modules import cases_db, database, history_db

    case_id = cases_db.insert_case({
        'mark_text': 'TWO-NOTIF',
        'app_no': 'APP-2N',
        'country': 'US',
        'exp_date_is_na': 1,
    })
    conn = database.get_connection()
    # Two notifications for the same case, same day.
    conn.execute(
        "INSERT INTO notification_log (case_id, sent_at, action) "
        "VALUES (?, datetime('now','localtime'), 'ok')",
        (case_id,),
    )
    conn.execute(
        "INSERT INTO notification_log (case_id, sent_at, action) "
        "VALUES (?, datetime('now','localtime'), 'viewed_details')",
        (case_id,),
    )
    conn.commit()

    rows = history_db.get_notified_today()
    case_rows = [r for r in rows if r['case_id'] == case_id]
    assert len(case_rows) == 1, (
        f'Expected exactly one row per case (latest wins). Got: {case_rows}'
    )
    # The SECOND insert has the higher rowid so its action ('viewed_details')
    # must be the one that survives.
    assert case_rows[0]['action'] == 'viewed_details'


# ── Multiple purged rows collapse to the latest one (documented) ──────

def test_multiple_purged_notifications_collapse_to_latest(fresh_db):
    """Three purged-case notifications (all with ``case_id=NULL``) are
    GROUPed together — SQLite treats NULLs as equal under GROUP BY —
    so only the most recent one (highest rowid) surfaces. This matches
    the "latest per case" semantics the query name promises; "no case"
    is treated as one group.
    """
    from modules import database, history_db

    conn = database.get_connection()
    for _ in range(3):
        conn.execute(
            "INSERT INTO notification_log (case_id, sent_at, action) "
            "VALUES (NULL, datetime('now','localtime'), 'ok')"
        )
    conn.commit()

    rows = history_db.get_notified_today()
    null_rows = [r for r in rows if r['case_id'] is None]
    assert len(null_rows) == 1, (
        f'NULL-case group should collapse to ONE row (latest). '
        f'Got {len(null_rows)}: {null_rows}'
    )
