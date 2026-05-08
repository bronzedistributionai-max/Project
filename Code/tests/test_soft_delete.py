"""Patch 1 (#20): soft-delete + undelete + purge tests.

Uses the ``fresh_db`` conftest fixture so each test starts from a clean
DB with the v20 schema. No network/UI dependencies — the tests exercise
the data layer contract exclusively.
"""

from __future__ import annotations

import pytest

from modules import cases_db, database


# ── delete_case ─────────────────────────────────────────────────────────
def test_delete_case_returns_snapshot(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Alpha', 'country': 'US'})
    snapshot = cases_db.delete_case(cid)
    assert snapshot is not None
    assert snapshot['id'] == cid
    assert snapshot['mark_text'] == 'Alpha'


def test_delete_case_hides_from_get_by_id(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Beta', 'country': 'US'})
    cases_db.delete_case(cid)
    assert cases_db.get_case_by_id(cid) is None


def test_delete_case_hides_from_get_filtered(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Gamma', 'country': 'US'})
    cases_db.delete_case(cid)
    rows = cases_db.get_filtered({})
    assert all(r['id'] != cid for r in rows)


def test_delete_case_hides_from_get_all_with_status(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Delta', 'country': 'US'})
    cases_db.delete_case(cid)
    rows = cases_db.get_all_with_status()
    assert all(r['id'] != cid for r in rows)


def test_delete_case_missing_raises(fresh_db):
    from utils.exceptions import DatabaseError
    with pytest.raises(DatabaseError):
        cases_db.delete_case(99999)


def test_delete_case_twice_second_returns_none(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Eps', 'country': 'US'})
    first = cases_db.delete_case(cid)
    second = cases_db.delete_case(cid)
    assert first is not None
    assert second is None  # already soft-deleted


def test_delete_case_marks_deleted_at_timestamp(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Zeta', 'country': 'US'})
    cases_db.delete_case(cid)
    conn = database.get_connection()
    row = conn.execute(
        'SELECT deleted_at FROM cases WHERE id = ?', (cid,),
    ).fetchone()
    assert row is not None
    assert row['deleted_at'] is not None


# ── undelete_case ───────────────────────────────────────────────────────
def test_undelete_restores_visibility(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Eta', 'country': 'US'})
    cases_db.delete_case(cid)
    assert cases_db.get_case_by_id(cid) is None

    assert cases_db.undelete_case(cid) is True
    row = cases_db.get_case_by_id(cid)
    assert row is not None
    assert row['id'] == cid


def test_undelete_missing_returns_false(fresh_db):
    assert cases_db.undelete_case(99999) is False


def test_undelete_live_row_returns_false(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Theta', 'country': 'US'})
    # Never soft-deleted — undelete is a no-op.
    assert cases_db.undelete_case(cid) is False


# ── Batch paths ─────────────────────────────────────────────────────────
def test_delete_cases_batch_soft_deletes(fresh_db):
    ids = [
        cases_db.insert_case({'mark_text': f'B{i}', 'country': 'US'})
        for i in range(3)
    ]
    count = cases_db.delete_cases_batch(ids)
    assert count == 3
    for cid in ids:
        assert cases_db.get_case_by_id(cid) is None


def test_delete_cases_batch_skips_already_deleted(fresh_db):
    cid1 = cases_db.insert_case({'mark_text': 'Iota', 'country': 'US'})
    cid2 = cases_db.insert_case({'mark_text': 'Kappa', 'country': 'US'})
    cases_db.delete_case(cid1)  # already soft-deleted
    count = cases_db.delete_cases_batch([cid1, cid2])
    # Only cid2 was live, so only one new soft-delete happened.
    assert count == 1


def test_undelete_cases_batch_restores(fresh_db):
    ids = [
        cases_db.insert_case({'mark_text': f'R{i}', 'country': 'US'})
        for i in range(3)
    ]
    cases_db.delete_cases_batch(ids)
    restored = cases_db.undelete_cases_batch(ids)
    assert restored == 3
    for cid in ids:
        assert cases_db.get_case_by_id(cid) is not None


# ── purge_old_deletions ────────────────────────────────────────────────
def test_purge_removes_rows_past_retention(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Old', 'country': 'US'})
    cases_db.delete_case(cid)
    # Backdate the soft-delete to 40 days ago.
    conn = database.get_connection()
    conn.execute(
        "UPDATE cases SET deleted_at = datetime('now', '-40 days') WHERE id = ?",
        (cid,),
    )
    conn.commit()
    purged = cases_db.purge_old_deletions(retention_days=30)
    assert cid in purged
    # Physically gone.
    row = conn.execute(
        'SELECT id FROM cases WHERE id = ?', (cid,),
    ).fetchone()
    assert row is None


def test_purge_keeps_recent_deletions(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Fresh', 'country': 'US'})
    cases_db.delete_case(cid)
    purged = cases_db.purge_old_deletions(retention_days=30)
    assert cid not in purged
    # Still present on disk (soft-deleted only).
    conn = database.get_connection()
    row = conn.execute(
        'SELECT deleted_at FROM cases WHERE id = ?', (cid,),
    ).fetchone()
    assert row is not None
    assert row['deleted_at'] is not None


def test_purge_skips_live_rows(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'Alive', 'country': 'US'})
    purged = cases_db.purge_old_deletions(retention_days=0)
    # Retention=0 means "purge anything past now" but live rows have
    # deleted_at IS NULL and MUST be left alone.
    assert cid not in purged
    assert cases_db.get_case_by_id(cid) is not None


# ── Cross-query isolation ───────────────────────────────────────────────
def test_status_delete_blocked_while_soft_deleted_cases_reference_it(fresh_db):
    """Soft-deleted rows still hold the status_id until the 30-day purge.

    Deleting the status while those rows exist would leave undelete_case
    pointing at a dangling foreign key, so the delete must be refused.
    """
    from modules import status_db
    from utils.exceptions import DatabaseError
    sid = status_db.add('DemoStatus', '#ffffff', 1)
    cid = cases_db.insert_case({
        'mark_text': 'WithStatus', 'country': 'US', 'status_id': sid,
    })
    cases_db.delete_case(cid)  # soft-delete
    with pytest.raises(DatabaseError):
        status_db.delete(sid)
    # After the purge the row is physically gone and the status can be removed.
    conn = database.get_connection()
    conn.execute(
        "UPDATE cases SET deleted_at = datetime('now', '-40 days') WHERE id = ?",
        (cid,),
    )
    conn.commit()
    cases_db.purge_old_deletions(retention_days=30)
    status_db.delete(sid)  # must not raise
    assert status_db.get_by_id(sid) is None
