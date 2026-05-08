"""C5 + C6: Data Integrity Chaos tests.

Verifies the data-integrity fixes hold under edge-case scenarios:

  * DB-14: UPSERT works when LAST_RESET_DATE row is missing
  * DB-01: FTS rebuild excludes tombstones
  * DB-05/06: audit rows written inside transactions
  * CLI-07: is_na / days inconsistency produces warning
  * CLI-12: copy_logo atomic replace preserves old on failure
  * CLI-10: excel row-count + memory guard
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import pandas as pd
import pytest

from modules import database, cases_db, settings_db, history_db
from utils.deadline_status import DeadlineStatus


# ──────────────────────────────────────────────────────────────────────
# C5.1 — DB-14: UPSERT LAST_RESET_DATE works when row absent
# ──────────────────────────────────────────────────────────────────────
def test_c5_1_atomic_reset_notified_upserts_when_row_absent(tmp_path):
    """DB-14 FIX VALIDATION: simulate insert_defaults failing (row
    absent) and verify atomic_reset_notified still sets LAST_RESET_DATE
    via the new UPSERT pattern — not silently no-op.
    """
    database.initialize(db_path=tmp_path / 'upsert.db')
    settings_db.insert_defaults()
    # Now delete JUST the LAST_RESET_DATE row to simulate the broken state
    conn = database.get_connection()
    conn.execute("DELETE FROM app_settings WHERE key = 'last_reset_date'")
    conn.commit()

    # Verify absent
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'last_reset_date'"
    ).fetchone()
    assert row is None

    # Seed a case (notified_today is not a user-writable field — mark it
    # separately via the proper API).
    cid = cases_db.insert_case({'mark_text': 'X'})
    cases_db.mark_notified(cid)

    # Call the reset — MUST upsert the row
    cases_db.atomic_reset_notified('2026-04-17')

    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'last_reset_date'"
    ).fetchone()
    assert row is not None, (
        'DB-14 BROKEN: atomic_reset_notified silently no-op\'d when the '
        'LAST_RESET_DATE row was absent. UPSERT should have created it.'
    )
    assert row['value'] == '2026-04-17'


# ──────────────────────────────────────────────────────────────────────
# C5.2 — DB-01: FTS rebuild excludes tombstones
# ──────────────────────────────────────────────────────────────────────
def test_c5_2_fts_rebuild_excludes_soft_deleted(tmp_path):
    """DB-01 FIX VALIDATION: rebuild_fts_index must NOT inject rows
    with deleted_at IS NOT NULL (tombstones). Otherwise search returns
    rowids that the outer query filters out.
    """
    # VALIDATION: use a completely fresh DB path to avoid state bleed
    # from other chaos tests in the same process.
    db_path = tmp_path / 'fts_tombstone_isolated.db'
    # Reset global _db_path to force re-initialisation
    database._db_path = None
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path=db_path)
    settings_db.insert_defaults()

    # Live cases
    live_ids = [
        cases_db.insert_case({'mark_text': 'AliveMark1'}),
        cases_db.insert_case({'mark_text': 'AliveMark2'}),
        cases_db.insert_case({'mark_text': 'AliveMark3'}),
    ]
    # Soft-deleted cases
    dead_ids = [
        cases_db.insert_case({'mark_text': 'DeadMark1'}),
        cases_db.insert_case({'mark_text': 'DeadMark2'}),
    ]
    for did in dead_ids:
        cases_db.delete_case(did)

    # Rebuild FTS — this is the critical path
    database.rebuild_fts_index()

    # Verify FTS does NOT contain any of the tombstone rowids.
    conn = database.get_connection()
    fts_rowids = {
        r[0] for r in conn.execute(
            'SELECT rowid FROM cases_fts'
        ).fetchall()
    }
    # DB-01 invariant: no tombstone rowid may appear in FTS.
    for did in dead_ids:
        assert did not in fts_rowids, (
            f'DB-01 BROKEN: tombstone rowid {did} present in FTS after rebuild'
        )
    # And all live rowids MUST be present.
    for lid in live_ids:
        assert lid in fts_rowids, (
            f'DB-01 BROKEN: live rowid {lid} missing from FTS after rebuild'
        )


# ──────────────────────────────────────────────────────────────────────
# C5.3 — DB-05: delete_case writes audit row
# ──────────────────────────────────────────────────────────────────────
def test_c5_3_delete_case_writes_audit_row(tmp_path):
    """DB-05 FIX VALIDATION: delete_case (single) must write a
    history_log row, not just via the UI path.
    """
    database.initialize(db_path=tmp_path / 'audit_delete.db')
    settings_db.insert_defaults()

    cid = cases_db.insert_case({'mark_text': 'AuditTarget'})

    # Call the RPC-like path directly (no UI — tests the back-end fix)
    cases_db.delete_case(cid)

    # Verify a history_log row exists for this deletion
    conn = database.get_connection()
    rows = conn.execute(
        'SELECT field_name, new_value, change_type '
        'FROM history_log WHERE case_id = ? OR case_id_snapshot = ?',
        (cid, cid)
    ).fetchall()
    delete_rows = [
        r for r in rows
        if (r['field_name'] or '').startswith('__deleted__')
    ]
    assert delete_rows, (
        f'DB-05 BROKEN: no history_log audit row for delete_case({cid}). '
        f'Found rows: {[dict(r) for r in rows]}'
    )


# ──────────────────────────────────────────────────────────────────────
# C5.4 — DB-06: undelete_case writes audit row
# ──────────────────────────────────────────────────────────────────────
def test_c5_4_undelete_case_writes_audit_row(tmp_path):
    """DB-06 FIX VALIDATION."""
    database.initialize(db_path=tmp_path / 'audit_undel.db')
    settings_db.insert_defaults()

    cid = cases_db.insert_case({'mark_text': 'UndelTarget'})
    cases_db.delete_case(cid)
    restored = cases_db.undelete_case(cid)
    assert restored is True

    conn = database.get_connection()
    rows = conn.execute(
        'SELECT field_name FROM history_log '
        'WHERE case_id = ? OR case_id_snapshot = ?',
        (cid, cid)
    ).fetchall()
    restore_rows = [r for r in rows if r['field_name'] == '__restored__']
    assert restore_rows, (
        f'DB-06 BROKEN: no __restored__ history_log row after undelete. '
        f'Rows: {[dict(r) for r in rows]}'
    )


# ──────────────────────────────────────────────────────────────────────
# C5.5 — CLI-07: classify warns on is_na/days inconsistency
# ──────────────────────────────────────────────────────────────────────
def test_c5_5_classify_warns_on_inconsistent_state(caplog):
    """CLI-07 FIX VALIDATION: classify(days=365, is_na=True) must log
    a LOUD warning (and still return NA defensively).
    """
    from utils import deadline_status as _ds

    # Reset the dedup set so we get a fresh warning
    _ds._INCONSISTENCY_SEEN.clear()

    with caplog.at_level(logging.WARNING, logger='utils.deadline_status'):
        result = _ds.classify(days=365, is_na=True, danger_threshold=7, alert_threshold=30)
        assert result == _ds.DeadlineStatus.NA

    warnings = [r for r in caplog.records if 'INCONSISTENT STATE' in r.message]
    assert warnings, (
        f'CLI-07 BROKEN: no inconsistency warning logged. '
        f'All records: {[r.message for r in caplog.records]}'
    )


# ──────────────────────────────────────────────────────────────────────
# C5.6 — CLI-12: copy_logo atomic replace preserves old on failure
# ──────────────────────────────────────────────────────────────────────
def test_c5_6_copy_logo_preserves_old_on_copy_failure(tmp_path, monkeypatch):
    """CLI-12 FIX VALIDATION: if shutil.copy2 fails after partial write
    to the .tmp file, the original dest must remain intact (NOT
    truncated to the partial bytes).
    """
    from modules import file_manager
    import shutil

    # Setup: existing logo file at the dest
    case_id = 9999
    # Point CASE_FILES_DIR to tmp_path for isolation
    monkeypatch.setattr(file_manager, 'CASE_FILES_DIR', tmp_path)
    logo_folder = tmp_path / str(case_id) / file_manager._LOGO_FOLDER_NAME
    logo_folder.mkdir(parents=True)
    original_content = b'ORIGINAL_LOGO_DATA_12345'
    src_original = tmp_path / 'original_src.png'
    src_original.write_bytes(original_content)
    # First copy succeeds → dest holds original bytes
    filename = file_manager.copy_logo(case_id, str(src_original))
    assert filename == 'original_src.png'
    dest = logo_folder / filename
    assert dest.read_bytes() == original_content

    # Now simulate a failing shutil.copy2 on the SECOND attempt
    call_count = {'n': 0}
    real_copy2 = shutil.copy2

    def _failing_copy2(src, dst, *a, **kw):
        call_count['n'] += 1
        if call_count['n'] == 1:
            # First call in the test (second overall): fail mid-write
            # by partially writing then raising
            Path(dst).write_bytes(b'partial_')
            raise OSError(28, 'No space left on device (simulated)')
        return real_copy2(src, dst, *a, **kw)

    monkeypatch.setattr(shutil, 'copy2', _failing_copy2)

    # Try to replace with a new logo — this SHOULD fail gracefully
    new_src = tmp_path / 'new_src.png'
    new_src.write_bytes(b'NEW_DATA_ABCDEF')
    result = file_manager.copy_logo(case_id, str(new_src))
    assert result is None, 'copy_logo should return None on failure'

    # CRITICAL: the original dest file must STILL have its original bytes
    # (CLI-12 atomic replace) — NOT the partial bytes.
    assert dest.exists(), 'original logo should still exist'
    assert dest.read_bytes() == original_content, (
        f'CLI-12 BROKEN: original logo corrupted after failed copy. '
        f'Got {dest.read_bytes()!r}, expected {original_content!r}'
    )

    # And the .tmp file should be cleaned up
    tmp_file = logo_folder / (filename + '.tmp')
    assert not tmp_file.exists(), 'tmp file should be cleaned up on failure'


# ──────────────────────────────────────────────────────────────────────
# C5.7 — CLI-10: xlsx row-count guard fires BEFORE full load
# ──────────────────────────────────────────────────────────────────────
def test_c5_7_excel_importer_rejects_oversize_before_load(tmp_path):
    """CLI-10 FIX VALIDATION: a 250k-row file is rejected via the
    openpyxl metadata probe in <3 seconds — NOT after a 30-second
    pd.read_excel memory hog.
    """
    from modules import excel_importer

    # Build a 250k-row xlsx
    path = tmp_path / 'big.xlsx'
    df = pd.DataFrame({'col1': range(250_000)})
    df.to_excel(path, index=False)

    t0 = time.monotonic()
    with pytest.raises(ValueError, match='rows'):
        excel_importer.read_file(
            str(path), column_mapping={'col1': 'mark_text'},
        )
    elapsed = time.monotonic() - t0

    # Pre-load probe should reject in under a few seconds; the old code
    # took 20+ seconds because it called pd.read_excel first.
    assert elapsed < 10, (
        f'CLI-10 BROKEN: row-count check took {elapsed:.1f}s — '
        f'should be <10s via openpyxl metadata probe, not full load.'
    )


# ──────────────────────────────────────────────────────────────────────
# C5.8 — case_service.update_case auto-clears exp_date when is_na=True
# ──────────────────────────────────────────────────────────────────────
def test_c5_8_update_case_auto_clears_exp_date_on_is_na(tmp_path):
    """CLI-07 cross-layer fix: setting exp_date_is_na=True in
    case_service.update_case must auto-clear the deadline column so
    classify() doesn't later see the inconsistent state.
    """
    from modules import case_service
    database.initialize(db_path=tmp_path / 'auto_clear.db')
    settings_db.insert_defaults()

    cid = cases_db.insert_case({
        'mark_text': 'AutoClearCase',
        'exp_date': '2025-12-31',
        'exp_date_is_na': 0,
    })

    # Update with is_na=True but WITHOUT explicitly setting exp_date
    case_service.update_case(cid, {'exp_date_is_na': True}, original_version=1)

    case = cases_db.get_case_by_id(cid)
    assert case['exp_date'] is None, (
        f'CLI-07 BROKEN: exp_date should auto-clear when is_na toggled to True. '
        f'Got {case["exp_date"]!r}'
    )
    assert case['exp_date_is_na'] in (1, True)
