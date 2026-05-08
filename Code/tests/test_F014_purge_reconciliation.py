"""F-014 (2026-04-22) — purge must reconcile DB→FS, not fire-and-forget.

Pre-fix: ``scheduler._run_purge_deletions`` hard-deleted expired
soft-deleted rows, then called ``file_manager.delete_case_folder(cid)``
inside a bare ``try/except`` that discarded the ``False`` return.
``delete_case_folder`` returns ``False`` when Explorer / antivirus /
SMB holds a grip on a file during ``shutil.rmtree``. Once the DB row
was gone, no later purge cycle could rediscover the id (because
``cases_db.purge_old_deletions`` only returns freshly-expired rows),
so the orphaned folder persisted indefinitely.

Post-fix: ``_run_purge_deletions`` runs a reconciliation phase after
the write_lock is released:

    valid_ids = cases_db.get_all_ids_including_tombstoned()
    file_manager.cleanup_orphaned_folders(valid_ids)

``valid_ids`` MUST include tombstones — a soft-deleted case still
physically occupies a row and its folder must survive the 30-day
Undo window. If a future refactor narrows the set to live-only IDs,
the orphan cleanup will eagerly wipe documents the user can still
undelete — a user-data-loss bug strictly worse than F-014 itself.

═══ WHY THE TESTS ARE THIS THOROUGH ═══
The bug is the archetypal "silent orphan" pattern: it leaves the
product functionally correct but slowly accumulates garbage the user
never sees. A cosmetic-looking refactor can reintroduce it in any of
three ways — dropping the reconciliation call, passing the wrong
set, or running it inside the write_lock and blocking writers. The
test matrix below pins all three.
"""

from __future__ import annotations

import time

import pytest


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Isolate the DB and CASE_FILES_DIR per test.

    Returns a bag with handles the tests use frequently.
    """
    from modules import cases_db, database, file_manager, scheduler

    db_path = tmp_path / 'test.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)

    case_files_dir = tmp_path / 'case_files'
    case_files_dir.mkdir()
    monkeypatch.setattr(file_manager, 'CASE_FILES_DIR', case_files_dir)

    # Force the mtime branch of cleanup_orphaned_folders so the tests
    # can control folder age via ``os.utime``. On Windows the production
    # code uses ``st_ctime`` which has no portable setter; forcing the
    # non-Windows path lets this file run the same way on any CI.
    # ``sys`` is imported inside the function body, not at module level,
    # so we patch the stdlib attribute directly — pytest restores it
    # at teardown.
    import sys as _sys
    monkeypatch.setattr(_sys, 'platform', 'linux')

    class Bag:
        pass
    bag = Bag()
    bag.db_path = db_path
    bag.case_files_dir = case_files_dir
    bag.cases_db = cases_db
    bag.database = database
    bag.file_manager = file_manager
    bag.scheduler = scheduler

    yield bag

    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


def _insert_case(cases_db, mark_text='TM'):
    return cases_db.insert_case({'mark_text': mark_text, 'exp_date_is_na': 1})


def _make_folder(case_files_dir, case_id, *, age_seconds=600):
    """Create a case folder with a stub file and backdate its mtime.

    ``cleanup_orphaned_folders`` skips folders younger than 300s to
    avoid racing fresh inserts. The tests backdate by default to 600s
    so they don't accidentally land inside that window.
    """
    import os as _os
    folder = case_files_dir / str(case_id)
    folder.mkdir()
    (folder / 'stub.txt').write_text('payload', encoding='utf-8')
    old = time.time() - age_seconds
    _os.utime(folder, (old, old))
    return folder


def _backdate_deleted_at(database_module, case_id, days_ago):
    """Push a row's ``deleted_at`` into the past so the retention
    window has expired. Uses direct SQL because there is no public
    API for "pretend this was deleted N days ago"."""
    conn = database_module.get_connection()
    conn.execute(
        "UPDATE cases SET deleted_at = datetime('now', ?) WHERE id = ?",
        (f'-{days_ago} days', case_id),
    )
    conn.commit()


# ── get_all_ids_including_tombstoned: the new DB helper ────────────────

class TestGetAllIdsIncludingTombstoned:
    """The cleanup set MUST include soft-deleted rows, otherwise the
    reconciliation wipes Undo-window folders. This is the load-bearing
    semantic of the helper and deserves direct tests, not just
    indirect ones via the purge job.
    """

    def test_returns_live_ids(self, isolated):
        live_id = _insert_case(isolated.cases_db, 'live')
        result = isolated.cases_db.get_all_ids_including_tombstoned()
        assert live_id in result

    def test_returns_tombstoned_ids(self, isolated):
        """A soft-deleted case is still a row — its id MUST be present
        so its folder is not reaped by cleanup_orphaned_folders during
        the Undo window."""
        tomb_id = _insert_case(isolated.cases_db, 'tomb')
        isolated.cases_db.delete_case(tomb_id)
        result = isolated.cases_db.get_all_ids_including_tombstoned()
        assert tomb_id in result, (
            'F-014 regression: tombstoned ids missing from '
            'get_all_ids_including_tombstoned(). Wiring this into '
            'cleanup_orphaned_folders would delete the folder of a '
            'soft-deleted case still inside the Undo window.'
        )

    def test_hard_deleted_ids_are_absent(self, isolated):
        """After purge_old_deletions removes a row, its id is gone
        from the DB entirely — the reconciliation MUST see it as an
        orphan candidate."""
        cid = _insert_case(isolated.cases_db, 'hard')
        isolated.cases_db.delete_case(cid)
        _backdate_deleted_at(isolated.database, cid, days_ago=40)
        isolated.cases_db.purge_old_deletions(retention_days=30)

        result = isolated.cases_db.get_all_ids_including_tombstoned()
        assert cid not in result


# ── Purge + reconciliation: the main F-014 scenario ────────────────────

class TestPurgeReconciliation:
    """End-to-end: ``_run_purge_deletions`` + reconciliation phase.

    These are the tests that would have caught F-014 if they had
    existed. The ``delete_case_folder`` call is monkey-patched to
    return False unconditionally, simulating the Explorer / AV /
    SMB grip that triggers the production bug. Pre-fix the folder
    would persist after purge; post-fix the reconciliation phase
    removes it on the same run.
    """

    def test_reconciliation_removes_folder_when_inline_delete_fails(
        self, isolated, monkeypatch,
    ):
        """The canonical F-014 scenario. This is THE regression test.

        Pre-fix: ``delete_case_folder`` returns False, scheduler
        drops the signal, folder persists forever.
        Post-fix: reconciliation phase runs after write_lock release,
        sees the folder whose id is no longer in the DB, removes it.
        """
        cid = _insert_case(isolated.cases_db, 'will-purge')
        folder = _make_folder(isolated.case_files_dir, cid)
        isolated.cases_db.delete_case(cid)
        _backdate_deleted_at(isolated.database, cid, days_ago=40)

        # Simulate Explorer/AV grip: the inline delete_case_folder call
        # during the purge loop fails to remove the folder. We do NOT
        # patch cleanup_orphaned_folders — the test's whole point is
        # that the reconciliation pass is the SECOND chance.
        original_delete = isolated.file_manager.delete_case_folder

        def _failing_inline_delete(case_id):
            # Do nothing and return False, matching the production
            # behaviour described in file_manager.py:333-340 when
            # shutil.rmtree leaves the folder on disk.
            return False

        monkeypatch.setattr(
            isolated.file_manager, 'delete_case_folder',
            _failing_inline_delete,
        )

        isolated.scheduler._run_purge_deletions()

        assert not folder.exists(), (
            'F-014 regression: folder persists after purge. The '
            'reconciliation phase in _run_purge_deletions either '
            'was not called, was called with the wrong id set, or '
            'was silently broken.'
        )

        # Belt-and-braces: also confirm the DB row is gone. If the
        # purge itself silently failed, the folder would "correctly"
        # persist (its id is still in the DB) and the above assertion
        # could pass vacuously. This catches that.
        valid = isolated.cases_db.get_all_ids_including_tombstoned()
        assert cid not in valid

        # Avoid a bogus warning in teardown — restore the real
        # delete_case_folder so any later cleanup can run.
        monkeypatch.setattr(
            isolated.file_manager, 'delete_case_folder', original_delete,
        )

    def test_reconciliation_preserves_tombstoned_case_folder(
        self, isolated,
    ):
        """Critical safety invariant: a soft-deleted case is STILL in
        the DB (deleted_at populated, row present). Its attachment
        folder MUST survive reconciliation, otherwise the user's
        Undo-window documents get silently deleted — worse than F-014.
        """
        cid = _insert_case(isolated.cases_db, 'tomb-keep')
        folder = _make_folder(isolated.case_files_dir, cid)
        isolated.cases_db.delete_case(cid)
        # NOT backdated: deleted_at = now, inside retention → purge
        # finds nothing → reconciliation still runs and must skip
        # this folder.

        isolated.scheduler._run_purge_deletions()

        assert folder.exists(), (
            'F-014 regression WORSE than the original: the '
            'reconciliation pass deleted the folder of a case still '
            'inside the 30-day Undo window. Check that '
            'get_all_ids_including_tombstoned includes tombstones.'
        )

    def test_reconciliation_preserves_live_case_folder(self, isolated):
        """Sanity: live cases keep their folders. A regression here
        would mean we're wiping active data."""
        cid = _insert_case(isolated.cases_db, 'live-keep')
        folder = _make_folder(isolated.case_files_dir, cid)

        isolated.scheduler._run_purge_deletions()

        assert folder.exists()

    def test_reconciliation_skips_young_orphan_folder(self, isolated):
        """Age guard (5-minute threshold) is the only protection
        against racing a concurrent insert that just created the
        folder a split second before the row. Pin it so an
        over-eager refactor that removes the guard cannot land.
        """
        # Create an orphan directly (no DB row) that is "too young".
        import os as _os
        young_folder = isolated.case_files_dir / '99999'
        young_folder.mkdir()
        (young_folder / 'stub.txt').write_text('x', encoding='utf-8')
        # 60 seconds old — comfortably below the 300s threshold.
        recent = time.time() - 60
        _os.utime(young_folder, (recent, recent))

        isolated.scheduler._run_purge_deletions()

        assert young_folder.exists(), (
            'F-014 safety regression: the 5-minute age guard in '
            'cleanup_orphaned_folders did not apply. Without it, a '
            'concurrent import creating (folder, then row) can lose '
            'its folder if the scheduler wakes in between.'
        )

    def test_reconciliation_removes_pre_existing_orphan(self, isolated):
        """Legacy orphans from previous failed passes — or from any
        codepath that leaves a folder without a row — should be
        cleaned up too. This is why the reconciliation runs
        unconditionally, not gated on ``purged_ids``.
        """
        # Create an orphan folder directly (no DB row, backdated old).
        orphan = _make_folder(isolated.case_files_dir, 88888, age_seconds=3600)

        isolated.scheduler._run_purge_deletions()

        assert not orphan.exists()

    def test_reconciliation_is_idempotent(self, isolated):
        """Running the purge twice in a row must not cause flaky
        behaviour. The second run should see no orphans left to
        remove (first run cleaned them) and complete silently.
        """
        orphan = _make_folder(isolated.case_files_dir, 77777, age_seconds=3600)

        isolated.scheduler._run_purge_deletions()
        assert not orphan.exists()

        # Second run — must be a no-op, not an error.
        isolated.scheduler._run_purge_deletions()
        assert not orphan.exists()


# ── Defensive: reconciliation failures must not abort the purge ────────

class TestReconciliationIsolatedFromPurge:
    """The DB purge is the load-bearing operation; reconciliation is
    best-effort cleanup. A failure in the cleanup pass MUST NOT mask
    a successful purge or trip APScheduler's circuit breaker.
    """

    def test_cleanup_exception_does_not_propagate(
        self, isolated, monkeypatch,
    ):
        """If ``cleanup_orphaned_folders`` raises (bad FS state,
        permission error, etc.), the purge run must still count as
        a success. Otherwise transient FS issues would repeatedly
        fail the scheduler job and eventually open the circuit
        breaker — converting a cosmetic cleanup glitch into a
        retention-stopped incident.
        """
        def _raising_cleanup(_valid_ids):
            raise OSError('simulated FS permission error')

        monkeypatch.setattr(
            isolated.file_manager,
            'cleanup_orphaned_folders',
            _raising_cleanup,
        )

        # The purge itself (DB-side) must still succeed.
        cid = _insert_case(isolated.cases_db, 'survives')
        isolated.cases_db.delete_case(cid)
        _backdate_deleted_at(isolated.database, cid, days_ago=40)

        # This must NOT raise — the whole point of the defensive
        # try/except around the reconciliation pass.
        isolated.scheduler._run_purge_deletions()

        # Sanity: DB purge actually happened.
        valid = isolated.cases_db.get_all_ids_including_tombstoned()
        assert cid not in valid

    def test_reconciliation_runs_outside_write_lock(self):
        """A design-level pin: the reconciliation phase must run
        AFTER the ``with write_lock:`` block exits. Running inside
        the lock would serialise an FS scan across potentially
        thousands of folders against every DB writer, hurting
        throughput for a cosmetic cleanup.

        Verified by source inspection — runtime verification would
        require instrumenting the lock, which is more brittle than
        pinning the code structure.
        """
        import inspect
        from modules import scheduler
        src = inspect.getsource(scheduler._run_purge_deletions)

        with_lock = src.index('with write_lock:')
        # The ``except Exception`` that closes the outer try/with-lock
        # block. Searching from with_lock forward skips any earlier
        # ``except`` text that might appear in the docstring.
        except_block = src.index('except Exception as exc:', with_lock)
        # The ACTUAL reconciliation call — not the docstring mention.
        # Searching AFTER the except_block skips the docstring, which
        # explains the call by name near the top of the function.
        cleanup_call = src.index(
            'cleanup_orphaned_folders(', except_block,
        )
        assert with_lock < except_block < cleanup_call, (
            'F-014 design regression: reconciliation pass is no '
            'longer OUTSIDE the write_lock block. Running an FS '
            'scan while holding the write_lock blocks concurrent '
            'DB writers for the duration of the scan.'
        )


# ── Observability signals (F-014 addendum) ─────────────────────────────

class TestReconciliationObservability:
    """Pin the aggregate failure signal so chronic OS-grip issues
    are visible to operators without grep+count across runs.

    Three channels carry the signal:
      1. Per-folder WARNING inside cleanup_orphaned_folders (pre-existing).
      2. Aggregate WARNING summary when ``failed > 0`` (new).
      3. ``AUDIT_LOG_FAILURE`` event_bus publish from the scheduler
         (new, mirrors F-011's _publish_mark_failure pattern).

    Without channels 2 and 3, a folder stuck behind a persistent
    Explorer / AV grip logs the same WARNING every day with no
    aggregation — operators who want to know "is this chronic?"
    have to build their own correlation across runs.
    """

    def _install_failing_rmtree_for(
        self, monkeypatch, file_manager, failing_folder_name,
    ):
        """Make ``shutil.rmtree`` fail ONLY for a specific folder so
        we get one controlled failure without poisoning unrelated
        cleanup work in the same run."""
        import shutil as _shutil
        real_rmtree = _shutil.rmtree

        def _selective_rmtree(path, *args, **kwargs):
            from pathlib import Path as _P
            if _P(path).name == failing_folder_name:
                raise PermissionError('simulated Explorer / AV grip')
            return real_rmtree(path, *args, **kwargs)

        monkeypatch.setattr(file_manager.shutil, 'rmtree', _selective_rmtree)

    def test_cleanup_returns_attempted_and_removed_counts(
        self, isolated, monkeypatch,
    ):
        """``cleanup_orphaned_folders`` must now return a tuple of
        ``(removed, failed)`` so the caller can distinguish clean
        runs from partial-failure runs. Pinned directly on the
        function — scheduler-level test below exercises the full
        signal path.
        """
        # One orphan that will succeed, one that will fail.
        _make_folder(isolated.case_files_dir, 1001, age_seconds=3600)
        _make_folder(isolated.case_files_dir, 1002, age_seconds=3600)
        self._install_failing_rmtree_for(
            monkeypatch, isolated.file_manager, '1002',
        )

        result = isolated.file_manager.cleanup_orphaned_folders(set())
        assert isinstance(result, tuple) and len(result) == 2, (
            'F-014 API regression: cleanup_orphaned_folders must '
            'return (removed, failed). A refactor back to bare int '
            'hides partial-failure runs from the scheduler and '
            'silences the aggregate-failure signal.'
        )
        removed, failed = result
        assert removed == 1
        assert failed == 1

    def test_scheduler_publishes_audit_log_failure_on_residual(
        self, isolated, monkeypatch,
    ):
        """When reconciliation leaves residual orphans on disk, the
        scheduler must publish ``Events.AUDIT_LOG_FAILURE`` to the
        event bus so ops tooling sees the signal in real time. This
        mirrors F-011's _publish_mark_failure pattern — the system
        has exactly one real-time failure channel and this event
        joins it rather than inventing a new one.
        """
        _make_folder(isolated.case_files_dir, 2001, age_seconds=3600)
        _make_folder(isolated.case_files_dir, 2002, age_seconds=3600)
        self._install_failing_rmtree_for(
            monkeypatch, isolated.file_manager, '2002',
        )

        captured: list[tuple[object, dict]] = []
        from utils import event_bus

        original_publish = event_bus.publish

        def _capture(topic, payload):
            captured.append((topic, payload))
            # Also call the real publisher so any subscribers still
            # see the event — ensures the test is non-intrusive for
            # anything else in the process.
            return original_publish(topic, payload)

        monkeypatch.setattr(event_bus, 'publish', _capture)

        isolated.scheduler._run_purge_deletions()

        from utils.setting_keys import Events
        audit_failures = [
            payload for topic, payload in captured
            if topic == Events.AUDIT_LOG_FAILURE
            and 'Orphan Folder Cleanup' in payload.get('title', '')
        ]
        assert len(audit_failures) == 1, (
            f'F-014 observability regression: scheduler did not '
            f'publish AUDIT_LOG_FAILURE when reconciliation had '
            f'residual failures. Operators lose the real-time '
            f'signal and must grep logs. Captured events: {captured}'
        )
        msg = audit_failures[0].get('message', '')
        # Sanity: the message must include the counts so ops can
        # distinguish "1 failure" from "100 failures" without
        # opening the log file.
        assert 'could not' in msg.lower() or 'failed' in msg.lower()

    def test_scheduler_does_not_publish_when_all_clean(
        self, isolated, monkeypatch,
    ):
        """No residual failures ⇒ no AUDIT_LOG_FAILURE publish. A
        spurious publish on clean runs would train operators to
        ignore the signal ("always red"), rendering it useless when
        real failures occur.
        """
        _make_folder(isolated.case_files_dir, 3001, age_seconds=3600)
        # No failing rmtree patch — everything removes cleanly.

        captured: list[tuple[object, dict]] = []
        from utils import event_bus

        original_publish = event_bus.publish

        def _capture(topic, payload):
            captured.append((topic, payload))
            return original_publish(topic, payload)

        monkeypatch.setattr(event_bus, 'publish', _capture)

        isolated.scheduler._run_purge_deletions()

        from utils.setting_keys import Events
        audit_failures = [
            payload for topic, payload in captured
            if topic == Events.AUDIT_LOG_FAILURE
            and 'Orphan Folder Cleanup' in payload.get('title', '')
        ]
        assert audit_failures == [], (
            'F-014 noise regression: AUDIT_LOG_FAILURE was published '
            'on a clean reconciliation run. Cry-wolf on a red '
            'channel degrades the signal for real failures.'
        )
