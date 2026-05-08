"""Batch 02 — Schema v21 regression tests.

Covers Snake.md findings 2.4+2.10, 2.6, 2.7, 2.8, 2.11, 2.14, 2.17.

Each test pins a specific v21 invariant:
  2.4+2.10  idx_cases_unique is a PARTIAL index WHERE deleted_at IS NULL
  2.7       history_log.case_id_snapshot survives FK SET NULL cascade
  2.8       delete_cases_batch + audit share one BEGIN IMMEDIATE
  2.11      FTS AU trigger drops soft-deleted rows out of FTS
  2.6       get_notified_today filters soft-deleted cases
  2.14      _create_all_tables (fresh install) matches upgraded install
"""

from __future__ import annotations

import pytest

from modules import cases_db, database, history_db


# ── 2.14 — fresh install schema matches v21 ───────────────────────────────
def test_fresh_install_is_v21(fresh_db):
    # Batch 07 / Snake.md 6.6 bumped the schema to v22 (persistent
    # dead-letter). The original 2.14 invariant was "fresh install
    # lands at the current schema version"; updated accordingly.
    conn = database.get_connection()
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    assert version >= 21, (
        'Fresh install landed at v%d, expected >= 21' % version
    )


def test_fresh_install_has_all_indexes(fresh_db):
    """Fresh install must have every index the migration path would add."""
    conn = database.get_connection()
    idxs = {
        r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='index' AND name LIKE 'idx_%'"
        ).fetchall()
    }
    for required in (
        'idx_cases_notify_pending',  # v15
        'idx_cases_scope',           # v16
        'idx_cases_deleted_at',      # v20
        'idx_history_case_snapshot', # v21
        'idx_cases_unique',          # partial from v21
    ):
        assert required in idxs, (
            '_create_all_tables is missing %s — fresh install ≠ upgraded install' % required
        )


def test_fresh_install_has_case_id_snapshot(fresh_db):
    """v21 adds history_log.case_id_snapshot — fresh install must have it too."""
    conn = database.get_connection()
    cols = {r[1] for r in conn.execute('PRAGMA table_info(history_log)').fetchall()}
    assert 'case_id_snapshot' in cols


# ── 2.4+2.10 — partial unique index ──────────────────────────────────────
def test_unique_index_has_partial_where_clause(fresh_db):
    conn = database.get_connection()
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_cases_unique'"
    ).fetchone()
    assert row is not None, 'idx_cases_unique missing'
    sql = (row[0] or '').lower()
    assert 'deleted_at' in sql and 'where' in sql, (
        'idx_cases_unique must be a PARTIAL index WHERE deleted_at IS NULL; '
        'got: %r' % row[0]
    )


def test_can_recreate_after_soft_delete(fresh_db):
    """The partial index lets the user re-create a trademark that is
    currently in the 30-day Undo window."""
    cid = cases_db.insert_case({'mark_text': 'PATENT_X', 'country': 'US'})
    cases_db.delete_case(cid)
    # Should NOT raise — the tombstone is excluded from uniqueness.
    new_id = cases_db.insert_case({'mark_text': 'PATENT_X', 'country': 'US'})
    assert new_id != cid
    # Both rows coexist in the physical table: one tombstoned, one live.
    live = cases_db.get_case_by_id(new_id)
    tomb = cases_db._get_case_including_deleted(cid)
    assert live is not None and live['deleted_at'] is None
    assert tomb is not None and tomb['deleted_at'] is not None


def test_two_live_duplicates_still_blocked(fresh_db):
    """Uniqueness is still enforced among LIVE rows.

    Note: SQLite treats each NULL as distinct in unique indexes, so a
    duplicate test must populate every key column (including ``app_no``)
    — matching the validator rule that rows with any empty essential
    are never grouped as duplicates.
    """
    from utils.exceptions import DatabaseError
    cases_db.insert_case({
        'mark_text': 'BLOCK_ME', 'country': 'US', 'app_no': 'AN-1',
    })
    with pytest.raises(DatabaseError, match='already exists'):
        cases_db.insert_case({
            'mark_text': 'BLOCK_ME', 'country': 'US', 'app_no': 'AN-1',
        })


# ── 2.7 — case_id_snapshot survives hard-delete ──────────────────────────
def test_case_id_snapshot_populated_on_log(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'AUDIT_Y', 'country': 'US'})
    history_db.log(
        cid, field_name='country', old_value='US', new_value='CA',
        change_type='UPDATE',
    )
    conn = database.get_connection()
    rows = conn.execute(
        'SELECT case_id, case_id_snapshot FROM history_log '
        'WHERE case_id = ? ORDER BY id DESC LIMIT 1',
        (cid,),
    ).fetchall()
    assert rows
    assert rows[0][0] == cid
    assert rows[0][1] == cid


def test_get_by_case_survives_hard_delete(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'AUDIT_Z', 'country': 'US'})
    history_db.log(
        cid, field_name='country', old_value='US', new_value='CA',
        change_type='UPDATE',
    )
    cases_db.delete_case(cid)

    # Backdate + purge = hard-delete; FK SET NULL cascades to case_id.
    conn = database.get_connection()
    conn.execute(
        "UPDATE cases SET deleted_at = datetime('now', '-45 days') WHERE id = ?",
        (cid,),
    )
    conn.commit()
    cases_db.purge_old_deletions(retention_days=30)

    # Pre-Batch-02 this would return [] (case_id is NULL after cascade).
    # With case_id_snapshot we can still find the audit trail.
    rows = history_db.get_by_case(cid)
    assert any(r.get('change_type') == 'UPDATE' for r in rows), (
        'Audit trail lost at hard-delete: case_id_snapshot not queried.'
    )


# ── 2.8 — delete_cases_batch writes audit in same transaction ────────────
def test_delete_cases_batch_writes_audit_atomically(fresh_db):
    ids = [
        cases_db.insert_case({'mark_text': 'A', 'country': 'US'}),
        cases_db.insert_case({'mark_text': 'B', 'country': 'US'}),
        cases_db.insert_case({'mark_text': 'C', 'country': 'US'}),
    ]
    assert cases_db.delete_cases_batch(ids) == 3
    # Each id should have exactly ONE DELETE audit entry (no duplicates
    # from the old pattern where common_actions ALSO called log_batch_delete).
    conn = database.get_connection()
    for cid in ids:
        count = conn.execute(
            "SELECT COUNT(*) FROM history_log "
            "WHERE (case_id = ? OR case_id_snapshot = ?) "
            "  AND change_type = 'DELETE'",
            (cid, cid),
        ).fetchone()[0]
        assert count == 1, (
            'Expected exactly 1 DELETE audit per case, got %d for id=%d' % (count, cid)
        )


def test_delete_cases_batch_audit_carries_trademark(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'TM_NAME', 'country': 'US'})
    cases_db.delete_cases_batch([cid])
    conn = database.get_connection()
    row = conn.execute(
        "SELECT old_value FROM history_log "
        "WHERE case_id_snapshot = ? AND change_type = 'DELETE'",
        (cid,),
    ).fetchone()
    assert row is not None
    assert row[0] == 'TM_NAME'


# ── 2.11 — FTS AU trigger drops soft-deleted rows ────────────────────────
def test_fts_trigger_removes_soft_deleted_row(fresh_db):
    """When a row is soft-deleted (UPDATE flips deleted_at from NULL),
    the FTS index must not re-insert it — the row should drop out.
    """
    cid = cases_db.insert_case({'mark_text': 'SEARCHABLE_Q', 'country': 'US'})
    conn = database.get_connection()
    # Confirm the row is in FTS via the live trigger.
    hit_before = conn.execute(
        "SELECT rowid FROM cases_fts WHERE cases_fts MATCH 'SEARCHABLE_Q'"
    ).fetchone()
    assert hit_before is not None
    assert hit_before[0] == cid

    cases_db.delete_case(cid)
    hit_after = conn.execute(
        "SELECT rowid FROM cases_fts WHERE cases_fts MATCH 'SEARCHABLE_Q'"
    ).fetchone()
    assert hit_after is None, (
        'FTS AU trigger re-inserted a soft-deleted row — 2.11 regressed.'
    )


def test_fts_trigger_restores_row_on_undelete(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'ROUNDTRIP_R', 'country': 'US'})
    cases_db.delete_case(cid)
    cases_db.undelete_case(cid)
    conn = database.get_connection()
    hit = conn.execute(
        "SELECT rowid FROM cases_fts WHERE cases_fts MATCH 'ROUNDTRIP_R'"
    ).fetchone()
    assert hit is not None and hit[0] == cid, (
        'Undeleted row did not re-enter FTS — round trip is broken.'
    )


# ── 2.6 — get_notified_today filters soft-deleted ────────────────────────
def test_get_notified_today_hides_soft_deleted_cases(fresh_db):
    cid_live = cases_db.insert_case({'mark_text': 'LIVE_LEAK', 'country': 'US'})
    cid_tomb = cases_db.insert_case({'mark_text': 'TOMB_LEAK', 'country': 'US'})
    history_db.log_notification(cid_live, 'ok')
    history_db.log_notification(cid_tomb, 'ok')
    cases_db.delete_case(cid_tomb)

    rows = history_db.get_notified_today()
    # The dict carries case_id from the notification_log.
    case_ids = [r.get('case_id') for r in rows]
    assert cid_live in case_ids
    # The tombstoned case's mark_text must NOT surface via the LEFT JOIN.
    leaked = [r for r in rows if r.get('case_id') == cid_tomb
              and r.get('mark_text') == 'TOMB_LEAK']
    assert leaked == [], (
        'get_notified_today leaked a soft-deleted case name — 2.6 regressed.'
    )
