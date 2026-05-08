"""Round 8 tests — R8-7, R8-12, R8-13 (staging progress callback)."""

import pytest

from modules import cases_db, history_db
from utils.exceptions import (
    DatabaseError, OptimisticLockError, RecordDeletedError,
)


def test_record_deleted_error_subclasses_database_error():
    assert issubclass(RecordDeletedError, DatabaseError)
    assert issubclass(OptimisticLockError, DatabaseError)


def test_update_deleted_case_raises_record_deleted(fresh_db):
    with pytest.raises(RecordDeletedError, match='not found'):
        cases_db.update_case(99999, {'mark_text': 'X'}, original_version=1)


def test_update_version_mismatch_raises_optimistic_lock(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'A'}, scope='trademarks')
    # Bump version once
    cases_db.update_case(cid, {'mark_text': 'B'}, original_version=1)
    # Stale version → OCC
    with pytest.raises(OptimisticLockError) as exc_info:
        cases_db.update_case(cid, {'mark_text': 'C'}, original_version=1)
    err = exc_info.value
    # Enrichment fields exist (may be None if no history was logged)
    assert hasattr(err, 'changed_by')
    assert hasattr(err, 'changed_at')


def test_optimistic_lock_enriched_with_history(fresh_db):
    cid = cases_db.insert_case({'mark_text': 'A'}, scope='trademarks')
    from modules.history_db import ChangeType
    history_db.log(cid, 'mark_text', 'A', 'B', ChangeType.UPDATE, changed_by='alice')
    cases_db.update_case(cid, {'mark_text': 'B'}, original_version=1)
    with pytest.raises(OptimisticLockError) as exc_info:
        cases_db.update_case(cid, {'mark_text': 'C'}, original_version=1)
    assert exc_info.value.changed_by == 'alice'
    assert exc_info.value.changed_at is not None


def test_copy_with_progress_invokes_callback_for_large_files(tmp_path):
    """R8-13: files >5MB stream through chunked copy with progress callback."""
    from utils import upload_staging
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (6 * 1024 * 1024))
    dst = tmp_path / "out.bin"
    calls = []
    upload_staging._copy_with_progress(src, dst, lambda c, t: calls.append((c, t)))
    assert dst.read_bytes() == src.read_bytes()
    assert len(calls) >= 2
    assert calls[-1][0] == calls[-1][1]


def test_copy_with_progress_skips_callback_for_small_files(tmp_path):
    from utils import upload_staging
    src = tmp_path / "small.bin"
    src.write_bytes(b"y" * 1024)
    dst = tmp_path / "out.bin"
    calls = []
    upload_staging._copy_with_progress(src, dst, lambda c, t: calls.append((c, t)))
    assert dst.read_bytes() == src.read_bytes()
    assert calls == []


def test_record_form_has_disconnect_handlers():
    """R8-14 / R8-6: RecordForm exposes the gating handlers for the Save button."""
    from ui.redesign import record_form
    for name in (
        '_on_server_unreachable',
        '_on_server_reconnected',
        '_on_import_blocking',
        '_on_import_unblocking',
    ):
        assert hasattr(record_form.RecordForm, name), f'missing {name}'
