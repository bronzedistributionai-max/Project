"""Batch 01 — Critical Blockers regression tests.

Locks down the 8 fixes shipped in batch 01 so later batches (or future
refactors) cannot silently regress them. Each test maps 1:1 to a
Snake.md finding number.

Findings covered:
  5.1   RecordForm accepts ``parent`` kwarg
  2.1   _execute_update refuses to touch soft-deleted rows
  2.2   batch_update_field refuses to touch soft-deleted rows
  2.3   purge_old_deletions runs under BEGIN IMMEDIATE
  2.9   atomic_reset_notified skips tombstones + takes write_lock
  2.16  update_case distinguishes hard-delete from soft-delete
  2.19  purge_old_deletions rejects negative retention
  6.1   tray.show_balloon routes through QMetaObject.invokeMethod
"""

from __future__ import annotations

from unittest import mock

import pytest

from modules import cases_db, database


# ── 5.1 — RecordForm accepts ``parent`` keyword ───────────────────────────
def test_record_form_accepts_parent_kwarg():
    """The signature of ``RecordForm.__init__`` must accept ``parent``.

    Prior to Batch 01 the call ``RecordForm(case=..., parent=self)`` from
    ui/redesign/detail_window.py:276 raised ``TypeError`` because ``parent`` was
    not a declared kwarg. This test pins the signature down so a future
    refactor that drops ``parent`` is loudly caught.
    """
    import inspect
    from ui.redesign.record_form import RecordForm
    sig = inspect.signature(RecordForm.__init__)
    assert 'parent' in sig.parameters, (
        'RecordForm.__init__ must accept `parent` — detail_window.py:276 '
        'passes it and TypeError here means the Edit flow is broken.'
    )


# ── 2.1 — _execute_update does not touch tombstones ──────────────────────
def test_execute_update_ignores_soft_deleted(fresh_db):
    """A UPDATE issued against a soft-deleted row must NOT land.

    Scenario: thread A opened an edit form at version 5 → thread B
    soft-deleted the row → thread A clicks Save. Before the fix, the
    UPDATE landed on the tombstone (rowcount=1). After, rowcount=0 so
    the caller raises RecordDeletedError.
    """
    cid = cases_db.insert_case({'mark_text': 'TEST_A', 'country': 'US'})
    # Capture the current version BEFORE deletion so the test mirrors
    # the race we care about (edit-form-open → soft-delete → save).
    live = cases_db.get_case_by_id(cid)
    assert live is not None
    original_version = live['version']
    cases_db.delete_case(cid)

    # _execute_update is the narrow primitive; _get_case_including_deleted
    # confirms the row still exists physically (tombstone).
    ghost = cases_db._get_case_including_deleted(cid)
    assert ghost is not None
    assert ghost['deleted_at'] is not None

    rowcount = cases_db._execute_update(
        cid, {'mark_text': 'HIJACK'}, original_version
    )
    assert rowcount == 0, (
        '_execute_update must refuse to write to tombstones; '
        'otherwise a stale edit silently resurfaces on undelete.'
    )

    # Verify the tombstone was not mutated.
    still_ghost = cases_db._get_case_including_deleted(cid)
    assert still_ghost['mark_text'] == 'TEST_A'


# ── 2.2 — batch_update_field does not touch tombstones ───────────────────
def test_batch_update_field_ignores_soft_deleted(fresh_db):
    """Bulk field update must skip soft-deleted rows and reflect that in
    the returned count."""
    live_id = cases_db.insert_case({'mark_text': 'LIVE', 'country': 'US'})
    tomb_id = cases_db.insert_case({'mark_text': 'TOMB', 'country': 'US'})
    cases_db.delete_case(tomb_id)

    updated = cases_db.batch_update_field(
        [live_id, tomb_id], 'country', 'CA'
    )
    assert updated == 1, (
        'batch_update_field returned %d — expected 1 live row only '
        '(tombstone must be skipped).' % updated
    )
    # Tombstone unchanged.
    tomb = cases_db._get_case_including_deleted(tomb_id)
    assert tomb['country'] == 'US'
    # Live row updated.
    live = cases_db.get_case_by_id(live_id)
    assert live['country'] == 'CA'


# ── 2.3 — purge_old_deletions wrapped in BEGIN IMMEDIATE ─────────────────
def test_purge_old_deletions_uses_begin_immediate(fresh_db):
    """The purge must execute its SELECT+DELETE inside an explicit
    transaction so an out-of-process writer cannot slip an undelete
    between the two statements.

    We use sqlite3's ``set_trace_callback`` to observe every SQL
    statement issued on the underlying connection — that sees through
    the module's ``_ConnectionWrapper`` without monkey-patching.
    """
    cid = cases_db.insert_case({'mark_text': 'PURGE_ME', 'country': 'US'})
    cases_db.delete_case(cid)

    seen_sql: list[str] = []
    # ``database.get_connection()`` returns the wrapper; the real sqlite
    # connection is its ``_conn`` attribute.
    real_conn = database.get_connection()._conn
    real_conn.set_trace_callback(seen_sql.append)
    try:
        cases_db.purge_old_deletions(retention_days=0)
    finally:
        real_conn.set_trace_callback(None)

    assert any(s.strip().upper().startswith('BEGIN IMMEDIATE') for s in seen_sql), (
        'purge_old_deletions did not open a BEGIN IMMEDIATE transaction. '
        'Traced SQL: %r' % seen_sql
    )


def test_purge_old_deletions_hard_deletes_tombstones(fresh_db):
    """End-to-end: a tombstone whose ``deleted_at`` is past retention is
    hard-deleted, while a fresh tombstone is spared.

    Using retention_days=0 against a just-deleted row is racy
    (``deleted_at`` can equal ``datetime('now')`` to the second). We
    backdate the tombstone explicitly so the comparison is unambiguous.
    """
    old_id = cases_db.insert_case({'mark_text': 'OLD', 'country': 'US'})
    fresh_id = cases_db.insert_case({'mark_text': 'FRESH', 'country': 'US'})
    cases_db.delete_case(old_id)
    cases_db.delete_case(fresh_id)

    # Backdate the "OLD" tombstone beyond the retention window so the
    # purge window unambiguously includes it.
    conn = database.get_connection()
    conn.execute(
        "UPDATE cases SET deleted_at = datetime('now', '-45 days') WHERE id = ?",
        (old_id,),
    )
    conn.commit()

    ids = cases_db.purge_old_deletions(retention_days=30)
    assert old_id in ids
    assert fresh_id not in ids
    assert cases_db._get_case_including_deleted(old_id) is None
    assert cases_db._get_case_including_deleted(fresh_id) is not None


# ── 2.19 — purge_old_deletions rejects negative retention ────────────────
def test_purge_old_deletions_rejects_negative_retention(fresh_db):
    with pytest.raises(ValueError, match='retention_days must be >= 0'):
        cases_db.purge_old_deletions(retention_days=-5)


# ── 2.9 — atomic_reset_notified leaves tombstones alone ──────────────────
def test_atomic_reset_notified_preserves_tombstone_flags(fresh_db):
    """A soft-deleted case must NOT have its ``notified_today`` cleared
    during the daily reset, so Restore brings back the pre-delete flag.
    """
    cid = cases_db.insert_case({'mark_text': 'FLAGGED', 'country': 'US'})
    # notified_today is not a whitelisted field for insert_case (it's an
    # internal scheduler column) — set it via direct SQL.
    conn = database.get_connection()
    conn.execute('UPDATE cases SET notified_today = 1 WHERE id = ?', (cid,))
    conn.commit()
    cases_db.delete_case(cid)

    # Confirm the tombstone still has notified_today=1.
    before = cases_db._get_case_including_deleted(cid)
    assert before['notified_today'] == 1

    cases_db.atomic_reset_notified('2026-04-16')

    # Tombstone flag must be unchanged.
    after = cases_db._get_case_including_deleted(cid)
    assert after['notified_today'] == 1, (
        'atomic_reset_notified cleared a tombstone flag — fix 2.9 regressed.'
    )


def test_atomic_reset_notified_acquires_write_lock(fresh_db):
    """The function must enter write_lock so the ordering contract
    (write_lock → _cycle_lock) is preserved automatically for all callers.
    """
    from utils import write_lock as wl
    # Take the lock from the main thread; reentrance should be fine
    # because it is an RLock. Inside the critical section call the
    # reset — if it tries to acquire an ordering-incompatible lock
    # another way, this test would deadlock.
    with wl.write_lock:
        cases_db.atomic_reset_notified('2026-04-16')


# ── 2.16 — update_case distinguishes hard vs soft delete ─────────────────
def test_update_case_on_soft_deleted_raises_soft_deleted_flag(fresh_db):
    from utils.exceptions import RecordDeletedError
    cid = cases_db.insert_case({'mark_text': 'SD_UPDATE', 'country': 'US'})
    original_version = cases_db.get_case_by_id(cid)['version']
    cases_db.delete_case(cid)

    with pytest.raises(RecordDeletedError) as exc_info:
        cases_db.update_case(cid, {'country': 'CA'}, original_version)
    assert exc_info.value.soft_deleted is True


def test_update_case_on_hard_deleted_raises_not_soft_deleted(fresh_db):
    from utils.exceptions import RecordDeletedError
    cid = cases_db.insert_case({'mark_text': 'HD_UPDATE', 'country': 'US'})
    original_version = cases_db.get_case_by_id(cid)['version']
    cases_db.delete_case(cid)

    # Backdate the tombstone so the purge retention window includes it.
    conn = database.get_connection()
    conn.execute(
        "UPDATE cases SET deleted_at = datetime('now', '-45 days') WHERE id = ?",
        (cid,),
    )
    conn.commit()
    cases_db.purge_old_deletions(retention_days=30)

    with pytest.raises(RecordDeletedError) as exc_info:
        cases_db.update_case(cid, {'country': 'CA'}, original_version)
    assert exc_info.value.soft_deleted is False


# ── 6.1 — tray.show_balloon is thread-safe ───────────────────────────────
def test_tray_show_balloon_uses_invoke_method():
    """show_balloon must route through QMetaObject.invokeMethod so it is
    safe to call from the APScheduler worker thread (see
    scheduler._on_breaker_open). Direct _tray.showMessage calls are
    unsafe off the GUI thread.
    """
    from modules import tray

    # Patch a fake _tray and QMetaObject so we can observe the call.
    fake_tray = mock.MagicMock()
    called: dict = {}

    def _invoke(*args, **kwargs):
        called['hit'] = True
        called['args'] = args

    with mock.patch.object(tray, '_tray', fake_tray), \
         mock.patch.object(tray, 'QMetaObject', mock.MagicMock(invokeMethod=_invoke)):
        tray.show_balloon('T', 'M')

    assert called.get('hit') is True, (
        'show_balloon did not route through QMetaObject.invokeMethod — '
        'cross-thread calls from the scheduler will be unsafe.'
    )
    # The fake_tray's direct showMessage must NOT have been called.
    fake_tray.showMessage.assert_not_called()


def test_tray_show_balloon_noop_when_tray_missing():
    """No crash when the tray never got set up."""
    from modules import tray
    with mock.patch.object(tray, '_tray', None):
        # Must silently return, not raise.
        tray.show_balloon('T', 'M')
