"""tests/test_auto_recovery.py
============================================================================
Production-grade (2026-04-17): regression tests for ``database.check_recovery_needed``
and ``database.restore_from_backup`` — the WAL-corruption / force-kill recovery path.

The scenario under test:
    User's app is force-killed mid-write. SQLite's crash-recovery protocol
    discards the torn WAL and presents a page-zero empty DB on next startup.
    Before ``initialize()`` creates blank tables, ``check_recovery_needed``
    should detect the empty-DB + recent-backup combo and offer restore.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest

from modules import database


def _make_populated_db(path: Path, case_count: int = 5, schema_version: int = 22) -> None:
    """Create a minimal schema-v22 DB with N live cases."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute(f'PRAGMA user_version = {schema_version}')
        conn.execute(
            '''CREATE TABLE cases (
                id INTEGER PRIMARY KEY,
                trademark TEXT,
                deleted_at TIMESTAMP
            )'''
        )
        for i in range(case_count):
            conn.execute(
                'INSERT INTO cases (id, trademark, deleted_at) VALUES (?, ?, NULL)',
                (i + 1, f'Brand {i}'),
            )
        conn.commit()
    finally:
        conn.close()


def _make_empty_db(path: Path) -> None:
    """Create a page-0 empty SQLite file (no schema, mimics post-crash state)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.close()  # a freshly-closed connection leaves a 4096-byte empty file


class TestCheckRecoveryNeeded:

    def test_fresh_install_no_backups_returns_none(self, tmp_path):
        """Genuine first-run: no DB, no backups → no recovery offer."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        info = database.check_recovery_needed(db, backups)
        assert info is None

    def test_healthy_db_returns_none(self, tmp_path):
        """DB with live cases → nothing to recover."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        _make_populated_db(db, case_count=10)
        info = database.check_recovery_needed(db, backups)
        assert info is None

    def test_missing_db_with_populated_backup_returns_recovery(self, tmp_path):
        """Force-kill scenario: DB gone, backup exists → offer restore."""
        db = tmp_path / 'app.db'  # does NOT exist
        backups = tmp_path / 'backups'
        backups.mkdir()
        backup_file = backups / 'auto_backup_2026-04-16.db'
        _make_populated_db(backup_file, case_count=29)

        info = database.check_recovery_needed(db, backups)
        assert info is not None
        assert info['needs_recovery'] is True
        assert info['latest_backup'] == backup_file
        assert info['latest_backup_cases'] == 29
        assert info['current_db_size'] == 0
        assert 'missing' in info['reason'].lower()

    def test_empty_db_with_populated_backup_returns_recovery(self, tmp_path):
        """Post-crash scenario: DB is 4096-byte empty shell, backup has data."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        backups.mkdir()
        _make_empty_db(db)
        backup_file = backups / 'manual_backup_latest.db'
        _make_populated_db(backup_file, case_count=42)

        info = database.check_recovery_needed(db, backups)
        assert info is not None
        assert info['needs_recovery'] is True
        assert info['latest_backup_cases'] == 42
        # 4096 bytes = single empty page
        assert info['current_db_size'] <= 4096

    def test_empty_db_with_only_empty_backups_returns_none(self, tmp_path):
        """All backups are empty too → genuine first run of project, no recovery."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        backups.mkdir()
        _make_empty_db(db)
        _make_populated_db(backups / 'auto_backup_empty.db', case_count=0)

        info = database.check_recovery_needed(db, backups)
        assert info is None

    def test_picks_newest_valid_backup(self, tmp_path):
        """When multiple backups exist, picks the most recent with cases."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        backups.mkdir()
        _make_empty_db(db)

        old = backups / 'auto_backup_2026-01-01.db'
        _make_populated_db(old, case_count=5)
        # Force old file to appear older
        old_time = time.time() - 48 * 3600
        import os
        os.utime(str(old), (old_time, old_time))

        new = backups / 'auto_backup_2026-04-16.db'
        _make_populated_db(new, case_count=29)

        info = database.check_recovery_needed(db, backups)
        assert info is not None
        assert info['latest_backup'] == new
        assert info['latest_backup_cases'] == 29

    def test_skips_unreadable_backup(self, tmp_path):
        """Corrupt backup is silently skipped — the next valid one is used."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        backups.mkdir()
        _make_empty_db(db)

        corrupt = backups / 'auto_backup_corrupt.db'
        corrupt.write_bytes(b'not a real sqlite file')

        good = backups / 'auto_backup_good.db'
        _make_populated_db(good, case_count=7)
        # Make 'good' older so 'corrupt' is tried first
        old_time = time.time() - 3600
        import os
        os.utime(str(good), (old_time, old_time))

        info = database.check_recovery_needed(db, backups)
        assert info is not None
        assert info['latest_backup'] == good


class TestRestoreFromBackup:

    def test_restores_db_and_quarantines_broken(self, tmp_path):
        """Restore overwrites the target and renames the broken original."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        backups.mkdir()
        _make_empty_db(db)

        backup = backups / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=12)

        database.restore_from_backup(backup, db_path=db)

        # Target now has the backup's content
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 12

        # Broken original was quarantined (renamed with .broken_* suffix)
        broken_files = list(tmp_path.glob('app.db.broken_*'))
        assert len(broken_files) == 1

    def test_removes_stale_wal_and_shm(self, tmp_path):
        """Stale app.db-wal / app.db-shm are removed (quarantined) so SQLite
        does NOT replay them against the freshly-restored DB."""
        db = tmp_path / 'app.db'
        backups = tmp_path / 'backups'
        backups.mkdir()
        _make_empty_db(db)

        # Fabricate stale sidecars — typical post-crash state
        wal = Path(str(db) + '-wal')
        shm = Path(str(db) + '-shm')
        wal.write_bytes(b'stale WAL content')
        shm.write_bytes(b'stale SHM content')

        backup = backups / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=3)

        database.restore_from_backup(backup, db_path=db)

        # Stale sidecars must no longer exist at their original names;
        # they were quarantined with .broken_* suffix.
        assert not wal.exists()
        assert not shm.exists()
        quarantined = list(tmp_path.glob('app.db*.broken_*'))
        # At least the main .db got quarantined (sidecars may have been too)
        assert any('.db.broken_' in q.name for q in quarantined)

    def test_restore_raises_on_missing_backup(self, tmp_path):
        """Graceful error when the caller points at a non-existent backup."""
        db = tmp_path / 'app.db'
        missing = tmp_path / 'does_not_exist.db'
        with pytest.raises(FileNotFoundError):
            database.restore_from_backup(missing, db_path=db)


# ─── F-005 (2026-04-22) — atomic commit/rollback regression tests ─────────
#
# Pre-fix scenarios:
#   Branch A — sidecar rename failure was logged + ignored. A stale
#     app.db-wal survived next to the restored app.db → SQLite replayed
#     it on the next open, partially undoing the restore.
#   Branch B — shutil.copy2 failed AFTER app.db had been renamed. The
#     caller showed "will continue with current database" but app.db
#     was no longer at the canonical path → _setup_database created a
#     fresh blank DB.
#
# Post-fix both scenarios raise; the fix tracks every rename/replace
# and undoes them in reverse order on any failure. These tests pin the
# new contract: either the restore commits atomically (validated), or
# it rolls back leaving the pre-restore state intact.


class TestRestoreFromBackupAtomicCommit:

    def test_F005_corrupt_backup_is_rejected_before_any_rename(self, tmp_path):
        """Step 1 invariant: the SOURCE integrity check runs BEFORE any
        filesystem mutation. A corrupt backup must NOT cause the original
        to be renamed away — the caller's error path promises "current
        database will continue" and the current database must still be
        there.
        """
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=5)
        # "Backup" that is NOT a valid SQLite DB.
        backup = tmp_path / 'corrupt_backup.db'
        backup.write_bytes(b'this is not SQLite, just garbage')

        with pytest.raises(RuntimeError, match='not a valid'):
            database.restore_from_backup(backup, db_path=db)

        # Original untouched — no .broken_* files exist.
        assert db.exists()
        assert not list(tmp_path.glob('app.db.broken_*')), (
            'F-005 regression: corrupt backup triggered original rename '
            'before validation — the caller will be stranded if we now '
            'fail the copy.'
        )
        # Content preserved — the original cases are still there.
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 5

    def test_F005_scenario_B_copy_failure_rolls_back_original(
        self, tmp_path, monkeypatch,
    ):
        """Scenario B regression: if ``shutil.copy2`` fails AFTER the
        original has been renamed, the rollback MUST put the original
        back at the canonical path. Pre-fix the original was stranded
        and ``_setup_database`` created a blank DB over it."""
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=7)
        backup = tmp_path / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=12)

        # Inject a copy2 failure. Post-fix the copy runs BEFORE any
        # rename, so the failure must be caught and propagate
        # without mutating the canonical path at all — meaning the
        # rollback path is not even reached in this specific case,
        # but the observable INVARIANT (original still at canonical
        # path, content unchanged) is identical.
        import shutil as _real_shutil
        real_copy2 = _real_shutil.copy2

        def _failing_copy2(src, dst, *a, **k):  # noqa: ARG001 — signature-compat stub
            # Simulate disk-full / ACL-block during the copy phase.
            raise OSError('simulated disk-full during restore copy')

        monkeypatch.setattr(_real_shutil, 'copy2', _failing_copy2)

        with pytest.raises(RuntimeError, match='could not copy backup'):
            database.restore_from_backup(backup, db_path=db)

        # Un-patch before the assertion-side queries (don't leak the
        # fault injection into sqlite3's own file I/O).
        monkeypatch.setattr(_real_shutil, 'copy2', real_copy2)

        # CORE invariant: original DB is STILL at the canonical path.
        assert db.exists(), (
            'F-005 regression: copy failure stranded the original. '
            'Pre-fix the rename ran before the copy, so this assertion '
            'would now fail — the original would sit at app.db.broken_*.'
        )
        # Content preserved.
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 7
        # No tmp debris left behind.
        assert not list(tmp_path.glob('*.restore_*.tmp')), (
            'tmp file leaked — cleanup-on-failure not complete'
        )

    def test_F005_scenario_A_sidecar_failure_aborts_before_swap(
        self, tmp_path, monkeypatch,
    ):
        """Scenario A regression (updated for review feedback, 2026-04-22):

        Sidecar quarantine is now the FIRST step of the commit phase
        (step 4a), BEFORE the tmp→app.db swap. A failure there aborts
        BEFORE the swap runs — the original DB and its sidecars are
        untouched. No rollback is needed because no commit-phase work
        ran successfully yet.

        Previous ordering (quarantine-after-swap) would have a window
        where the newly-restored app.db coexisted with the stale WAL,
        and anything that opened the DB in that window (AV, Windows
        Search, a refactor that adds a pre-init probe) would trigger
        SQLite's WAL replay against the restored DB. The new ordering
        eliminates that window by construction.

        End state observable to the caller is IDENTICAL to the old
        ordering (original at canonical path, exception raised) — the
        test's assertions are unchanged. Only the internal mechanism
        differs.
        """
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=4)
        backup = tmp_path / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=20)

        # Put a stale WAL next to the original — the exact state a
        # post-crash app would see.
        wal = Path(str(db) + '-wal')
        wal.write_bytes(b'stale WAL content')

        # Inject a failure into the sidecar rename. We can't easily
        # make the REAL rename fail on a local tmp_path, so we patch
        # Path.rename and only raise for the sidecar path — the
        # commit-phase rename of app.db itself still succeeds.
        real_rename = Path.rename

        def _selective_failing_rename(self, target):
            if str(self).endswith('-wal') and '.broken_' in str(target):
                raise PermissionError(
                    'simulated AV-held WAL quarantine failure'
                )
            return real_rename(self, target)

        monkeypatch.setattr(Path, 'rename', _selective_failing_rename)

        with pytest.raises(RuntimeError, match='Rolled back'):
            database.restore_from_backup(backup, db_path=db)

        # Restore the real rename so our verification queries + sqlite
        # operations are not distorted by the patch.
        monkeypatch.setattr(Path, 'rename', real_rename)

        # Rollback must have restored the ORIGINAL at the canonical
        # path — NOT the backup. User sees their original 4 cases, not
        # a partial 20.
        assert db.exists()
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 4, (
            f'F-005 regression: rollback did not restore the original. '
            f'Expected 4 cases (original), got {count}. Pre-fix the '
            f'function would have returned "success" with the backup\'s '
            f'20 cases PLUS the stale WAL which would then partially '
            f'undo the restore.'
        )
        # No tmp debris.
        assert not list(tmp_path.glob('*.restore_*.tmp'))

    def test_F005_post_restore_validation_catches_corrupt_copy(
        self, tmp_path, monkeypatch,
    ):
        """Step 4d invariant: an ``os.replace`` that succeeded at the
        filesystem level but produced an unusable DB (NTFS driver bug,
        filter-driver interception, disk error post-open-check) must be
        caught by the post-restore integrity check and trigger rollback.
        Without this, a silently-corrupted restore would be reported to
        the user as "Recovery Complete" and the next ``initialize``
        would fail with a cryptic SQLite error.
        """
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=2)
        backup = tmp_path / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=9)

        # Allow the source + tmp validations to pass normally, then
        # corrupt the post-swap validation by monkey-patching the
        # helper to raise ONLY on the third (post-replace) call.
        call_count = [0]
        real_validate = database._validate_sqlite_db_readable

        def _validate_with_late_failure(path):
            call_count[0] += 1
            # Calls 1 (source) and 2 (tmp) pass normally — this is
            # the load-bearing happy path for steps 1 and 3. Call 3
            # (post-replace) simulates the NTFS / filter-driver edge
            # case where the committed file is unreadable even though
            # all prior steps checked out.
            if call_count[0] >= 3:
                raise RuntimeError('simulated post-replace corruption')
            return real_validate(path)

        monkeypatch.setattr(
            database, '_validate_sqlite_db_readable',
            _validate_with_late_failure,
        )

        with pytest.raises(RuntimeError, match='Rolled back'):
            database.restore_from_backup(backup, db_path=db)

        # Rollback restored the original.
        monkeypatch.setattr(
            database, '_validate_sqlite_db_readable', real_validate,
        )
        assert db.exists()
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 2, (
            'F-005 regression: post-restore validation did not trigger '
            'rollback. User would have seen Recovery Complete against a '
            'corrupt DB.'
        )

    def test_F005_happy_path_still_atomic_and_validated(self, tmp_path):
        """Sanity: the pre-fix success path still works end-to-end.
        Source validated → copy → tmp validated → commit → sidecars
        quarantined → post-validation → return. All invariants hold:
        target_db has backup content, original + sidecars quarantined,
        no tmp leaks.
        """
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=3)
        wal = Path(str(db) + '-wal')
        wal.write_bytes(b'stale WAL')
        shm = Path(str(db) + '-shm')
        shm.write_bytes(b'stale SHM')

        backup = tmp_path / 'auto_backup_ok.db'
        _make_populated_db(backup, case_count=15)

        database.restore_from_backup(backup, db_path=db)

        # Target holds backup content.
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 15
        # Original + sidecars quarantined.
        broken = list(tmp_path.glob('app.db*.broken_*'))
        # At least one broken file (the main .db). WAL + SHM MAY have
        # been quarantined too (they existed pre-call).
        assert any(b.name.endswith(b.name.split('.broken_')[0].split('.')[-1]) or
                   '.db.broken_' in b.name for b in broken)
        assert not wal.exists(), 'stale WAL must be gone from canonical path'
        assert not shm.exists(), 'stale SHM must be gone from canonical path'
        # No tmp leaks.
        assert not list(tmp_path.glob('*.restore_*.tmp'))


    # ─── F-005 review follow-up (2026-04-22) — invariant enforcement ───

    @pytest.mark.parametrize('failure_point', [
        'source_validation',
        'copy2',
        'tmp_validation',
        'sidecar_quarantine',
        'original_rename',
        'tmp_replace',
        'post_validation',
    ])
    def test_F005_state_preserved_on_every_failure_injection_point(
        self, failure_point, tmp_path, monkeypatch,
    ):
        """LOAD-BEARING INVARIANT: at function exit (success OR any
        failure), the canonical path + its sidecars are either
        ENTIRELY the pre-call state OR ENTIRELY the validated backup.
        No partial states. No stale sidecars paired with a new DB.
        No stranded originals.

        This parameterised test injects a failure at EACH step of the
        pipeline (source validation, copy2, tmp validation, sidecar
        quarantine, original rename, tmp replace, post-validation)
        and asserts that the canonical path matches the pre-call
        state exactly — same bytes, same sidecars, same metadata.

        A future refactor that reorders steps, skips the rollback,
        or loosens the rollback's coverage will fail this test for
        the specific failure point it broke.
        """
        import hashlib

        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=6)
        # Pre-populate sidecars so the test exercises the sidecar
        # quarantine path too.
        wal = Path(str(db) + '-wal')
        shm = Path(str(db) + '-shm')
        wal.write_bytes(b'pre-restore WAL content')
        shm.write_bytes(b'pre-restore SHM content')

        backup = tmp_path / 'auto_backup.db'
        _make_populated_db(backup, case_count=42)

        # Capture pre-call fingerprints of every file at the
        # canonical path. If ANY byte differs after a failed restore,
        # the rollback is incomplete.
        def _fingerprint(path: Path) -> str | None:
            if not path.exists():
                return None
            return hashlib.sha256(path.read_bytes()).hexdigest()

        pre_db = _fingerprint(db)
        pre_wal = _fingerprint(wal)
        pre_shm = _fingerprint(shm)

        # Install the failure injection matching ``failure_point``.
        if failure_point == 'source_validation':
            # Corrupt the backup file so step 1 rejects it.
            backup.write_bytes(b'garbage, not a SQLite header')
        elif failure_point == 'copy2':
            import shutil as _real_shutil
            monkeypatch.setattr(
                _real_shutil, 'copy2',
                lambda *a, **k: (_ for _ in ()).throw(
                    OSError('injected copy2 failure')
                ),
            )
        elif failure_point == 'tmp_validation':
            # Let the copy complete, but fail validation on the tmp path.
            import shutil as _real_shutil
            real_copy2 = _real_shutil.copy2

            def _copy_then_corrupt(src, dst, *a, **k):
                real_copy2(src, dst, *a, **k)
                Path(dst).write_bytes(b'corrupt post-copy')  # overwrite
            monkeypatch.setattr(_real_shutil, 'copy2', _copy_then_corrupt)
        elif failure_point == 'sidecar_quarantine':
            # Fail on sidecar rename during step 4a.
            real_rename = Path.rename
            def _selective_fail(self, target):
                if str(self).endswith('-wal'):
                    raise PermissionError('injected sidecar quarantine fail')
                return real_rename(self, target)
            monkeypatch.setattr(Path, 'rename', _selective_fail)
        elif failure_point == 'original_rename':
            # Fail on original rename during step 4b. Sidecars may
            # have quarantined first; the rollback must un-quarantine
            # them.
            real_rename = Path.rename
            def _selective_fail(self, target):
                # The original rename targets "app.db.broken_*" whose
                # source ends with 'app.db' exactly (no extension).
                if str(self).endswith('app.db') and '.broken_' in str(target):
                    raise PermissionError('injected original rename fail')
                return real_rename(self, target)
            monkeypatch.setattr(Path, 'rename', _selective_fail)
        elif failure_point == 'tmp_replace':
            # Fail on the atomic swap (step 4c). At this point
            # sidecars + original are both quarantined; rollback must
            # restore all of them.
            real_replace = Path.replace
            def _selective_fail(self, target):
                # tmp → target_db is the commit replace. tmp is at
                # '*.restore_*.tmp'.
                if '.restore_' in str(self) and str(self).endswith('.tmp'):
                    raise PermissionError('injected tmp_replace fail')
                return real_replace(self, target)
            monkeypatch.setattr(Path, 'replace', _selective_fail)
        elif failure_point == 'post_validation':
            # Let everything succeed, then fail the post-validation.
            real_validate = database._validate_sqlite_db_readable
            call_count = [0]
            def _fail_only_post(path):
                call_count[0] += 1
                # Calls 1 (source) + 2 (tmp) pass. Call 3 (post-
                # swap, against target_db) fails.
                if call_count[0] >= 3:
                    raise RuntimeError('injected post_validation fail')
                return real_validate(path)
            monkeypatch.setattr(
                database, '_validate_sqlite_db_readable', _fail_only_post,
            )
        else:
            pytest.fail(f'unknown failure_point: {failure_point}')

        # Run the restore expecting failure.
        try:
            database.restore_from_backup(backup, db_path=db)
            raised = None
        except Exception as exc:
            raised = exc

        # Restore any patched functions so the verification-side
        # reads are not distorted.
        monkeypatch.undo()

        # ─── INVARIANT ASSERTIONS ─────────────────────────────────────
        # All injected points MUST produce an exception — none of them
        # are legitimate success paths.
        assert raised is not None, (
            f'failure injection at {failure_point!r} did not raise — '
            f'the pipeline silently tolerated an injected fault.'
        )

        # Canonical path fingerprint is UNCHANGED from pre-call.
        post_db = _fingerprint(db)
        post_wal = _fingerprint(wal)
        post_shm = _fingerprint(shm)

        assert post_db == pre_db, (
            f'F-005 invariant broken at {failure_point!r}: app.db '
            f'content changed after a failed restore. Pre-fix '
            f'fingerprint {pre_db!r}, post {post_db!r}.'
        )
        assert post_wal == pre_wal, (
            f'F-005 invariant broken at {failure_point!r}: app.db-wal '
            f'content changed after a failed restore.'
        )
        assert post_shm == pre_shm, (
            f'F-005 invariant broken at {failure_point!r}: app.db-shm '
            f'content changed after a failed restore.'
        )

        # No tmp leak — cleanup path ran in every failure branch.
        assert not list(tmp_path.glob('*.restore_*.tmp')), (
            f'F-005 invariant broken at {failure_point!r}: tmp file '
            f'left behind after a failed restore.'
        )

    # ─── F-005 runtime guard (2026-04-22 review follow-up #2) ──────────
    # The sidecars-first ordering closes the filesystem-level race, but
    # SQLite runtime state (OS file locks, journal mode, connection
    # pool caches) is a separate concern. The ``_restore_in_progress``
    # flag converts "no caller opens the DB during restore" from a
    # documented assumption into an enforced rule. Tests below pin:
    #   * get_connection raises while the flag is set
    #   * the flag is correctly set/cleared around restore_from_backup
    #   * a concurrent get_connection from a background thread sees the
    #     guard even while restore is mid-execution

    def test_F005_guard_blocks_get_connection_when_flag_set(
        self, monkeypatch,
    ):
        """Unit test: while ``_restore_in_progress`` is True, any call
        to ``database.get_connection`` raises ``ProgrammingError`` with
        a message naming the restore-in-progress state. A future
        refactor that adds a startup DB touch between ``ensure_dirs``
        and ``_setup_database`` hits this guard immediately — far
        better than the pre-fix silent corruption.

        Scope note: this test is intentionally NARROW. It proves the
        guard check fires BEFORE any DB initialisation work (the code
        path ``get_connection`` takes when the flag is set returns
        early via raise). That's why it does NOT need ``initialize``
        to have run — the "early raise" is exactly the invariant
        being pinned. A test that additionally exercises the flag-
        cleared path would need initialise + a test-owned DB, which
        is the domain of the other F-005 tests (they run a full
        restore through the public entry point).
        """
        # Test-infrastructure reset: earlier tests in random order may
        # have called ``close_all`` which latches ``_is_shutting_down``.
        # That flag is checked BEFORE our restore guard in
        # ``get_connection``, so without the reset the wrong error
        # surfaces. Order the resets explicitly.
        monkeypatch.setattr(database, '_is_shutting_down', False)

        assert database._restore_in_progress is False

        # Manually latch the guard as if restore_from_backup had set it.
        database._restore_in_progress = True
        try:
            with pytest.raises(
                sqlite3.ProgrammingError,
                match='restore in progress',
            ):
                database.get_connection()
        finally:
            database._restore_in_progress = False

    def test_F005_guard_cleared_on_successful_restore(self, tmp_path):
        """Invariant: the flag is False after a successful restore
        returns. If this ever regressed (e.g. someone moved the
        ``_restore_in_progress = False`` out of the ``finally``),
        every subsequent get_connection would fail for the rest of
        the process lifetime.
        """
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=2)
        backup = tmp_path / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=5)

        assert database._restore_in_progress is False
        database.restore_from_backup(backup, db_path=db)
        assert database._restore_in_progress is False, (
            'F-005 runtime guard not cleared after successful restore — '
            'every future get_connection in this process would now fail.'
        )

    def test_F005_guard_cleared_on_failed_restore(self, tmp_path):
        """Same invariant on the failure path: the flag MUST clear
        even when restore_from_backup raises. The finally clause is
        the load-bearing mechanism — a future refactor that moves
        the flag cleanup out of finally would strand the flag True
        after any rollback, poisoning all subsequent DB access.
        """
        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=2)
        # Corrupt backup so the restore fails at step 1 (source
        # validation). That path raises BEFORE any filesystem mutation
        # — exercises the flag-clear-on-early-failure path.
        bad_backup = tmp_path / 'corrupt.db'
        bad_backup.write_bytes(b'not SQLite')

        with pytest.raises(RuntimeError):
            database.restore_from_backup(bad_backup, db_path=db)

        assert database._restore_in_progress is False, (
            'F-005 runtime guard not cleared after failed restore — '
            'finally clause is broken.'
        )

    def test_F005_concurrent_get_connection_during_restore_raises(
        self, tmp_path, monkeypatch,
    ):
        """Integration test: a background thread that calls
        ``get_connection`` WHILE restore is mid-execution must hit the
        guard and raise. Without this, a future early-scheduler /
        signal-handler / pre-init probe that races the restore would
        silently mutate the DB during the filesystem transaction.

        We slow the restore's copy2 step to give the background
        thread a deterministic window to enter get_connection while
        the flag is set.
        """
        import threading
        import shutil as _real_shutil

        # Reset shutdown flag — earlier tests' close_all may have
        # latched it (see the unit-test guard above for the same note).
        monkeypatch.setattr(database, '_is_shutting_down', False)

        db = tmp_path / 'app.db'
        _make_populated_db(db, case_count=3)
        monkeypatch.setattr(database, 'DB_PATH', db)
        database._db_generation += 1

        backup = tmp_path / 'auto_backup_test.db'
        _make_populated_db(backup, case_count=9)

        restore_reached_mid = threading.Event()
        let_restore_continue = threading.Event()
        real_copy2 = _real_shutil.copy2

        def _slow_copy2(src, dst, *a, **k):
            # Real copy first so the tmp path has valid content for
            # step 3 (tmp validation); then gate on the test signal.
            real_copy2(src, dst, *a, **k)
            restore_reached_mid.set()
            # Wait for the worker thread to observe the guard before
            # allowing restore to complete.
            let_restore_continue.wait(timeout=5.0)

        monkeypatch.setattr(_real_shutil, 'copy2', _slow_copy2)

        worker_exc: list[BaseException | None] = [None]

        def _concurrent_opener():
            try:
                # Wait until restore is mid-execution (flag is set).
                restore_reached_mid.wait(timeout=5.0)
                # This MUST raise — the guard is active.
                database.get_connection()
                worker_exc[0] = AssertionError(
                    'get_connection returned a connection during restore '
                    '— runtime guard did NOT fire.'
                )
            except sqlite3.ProgrammingError as exc:
                # Expected. Keep the exception for assertion below.
                worker_exc[0] = exc
            except Exception as exc:
                worker_exc[0] = exc
            finally:
                # Let restore proceed regardless of outcome so we don't
                # hang the test suite.
                let_restore_continue.set()

        t = threading.Thread(target=_concurrent_opener)
        t.start()
        try:
            database.restore_from_backup(backup, db_path=db)
        finally:
            let_restore_continue.set()  # belt-and-braces
            t.join(timeout=5.0)

        # Restore completed successfully (flag cleared).
        assert database._restore_in_progress is False

        # The worker saw the guard.
        assert worker_exc[0] is not None
        assert isinstance(worker_exc[0], sqlite3.ProgrammingError), (
            f'worker thread expected sqlite3.ProgrammingError but got '
            f'{type(worker_exc[0]).__name__}: {worker_exc[0]}'
        )
        assert 'restore in progress' in str(worker_exc[0]).lower(), (
            f'guard message changed — check refactor: {worker_exc[0]}'
        )

        # And the restore itself committed correctly despite the
        # concurrent attempt — the guard is a REFUSAL of the
        # concurrent open, not a cancellation of the restore.
        database.close_all()
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 9

    def test_F005_canonical_path_unreachable_during_restore(
        self, tmp_path, monkeypatch,
    ):
        """OS-level isolation invariant (review follow-up v2): during
        ``restore_from_backup``'s commit phase, the canonical
        ``DATA_DIR/app.db`` path MUST be unreachable — not merely
        blocked-by-Python-flag, but ACTUALLY MISSING at the filesystem
        level. This closes the last gap left by invariant #3 (which
        only guards ``database.get_connection``).

        Any caller — ``sqlite3.connect`` directly, an AV scanner, a
        migration script, an external process — that attempts to
        resolve the canonical path during restore must receive
        ``FileNotFoundError`` / ``ERROR_PATH_NOT_FOUND`` because the
        parent directory is renamed to
        ``DATA_DIR.__restore_in_progress__/``.

        Test strategy: gate on a barrier in the middle of the commit
        phase (via monkey-patched ``copy2`` that signals the test
        thread, waits for release). In the test thread, assert that
        ``sqlite3.connect(original_canonical_path)`` fails.
        """
        import threading
        import shutil as _real_shutil

        monkeypatch.setattr(database, '_is_shutting_down', False)

        db = tmp_path / 'data' / 'app.db'
        _make_populated_db(db, case_count=3)
        backup = tmp_path / 'auto_backup.db'
        _make_populated_db(backup, case_count=9)

        # Gate in the middle of the restore: release the test thread
        # once the directory has been isolated, and block restore
        # until the test has verified the unreachability.
        restore_reached_commit = threading.Event()
        test_done_verifying = threading.Event()
        real_replace = type(db).replace

        def _gated_replace(self, target):
            # This runs INSIDE the isolated directory — by the time
            # we hit this, ``data_dir.rename(isolated_dir)`` has
            # already happened. The canonical path is unreachable.
            restore_reached_commit.set()
            test_done_verifying.wait(timeout=5.0)
            return real_replace(self, target)

        monkeypatch.setattr(type(db), 'replace', _gated_replace)

        canonical_error: list[BaseException | None] = [None]

        def _verify_canonical_unreachable():
            try:
                restore_reached_commit.wait(timeout=5.0)
                # Attempt a DIRECT ``sqlite3.connect`` on the canonical
                # path. Pre-fix (no directory isolation), this would
                # create a new blank file (OPEN_ALWAYS behaviour) and
                # race the restore. Post-fix, the parent directory is
                # missing → CreateFileW fails with ERROR_PATH_NOT_FOUND.
                try:
                    conn = sqlite3.connect(
                        f'file:{db}?mode=rw', uri=True, timeout=1,
                    )
                    conn.close()
                    canonical_error[0] = AssertionError(
                        f'sqlite3.connect succeeded on canonical path '
                        f'{db} during restore — directory isolation is '
                        f'NOT active. Any external caller could race '
                        f'the restore.'
                    )
                except sqlite3.OperationalError as exc:
                    # Expected: "unable to open database file".
                    canonical_error[0] = exc
                except Exception as exc:
                    canonical_error[0] = exc
            finally:
                test_done_verifying.set()

        t = threading.Thread(target=_verify_canonical_unreachable)
        t.start()
        try:
            database.restore_from_backup(backup, db_path=db)
        finally:
            test_done_verifying.set()
            t.join(timeout=5.0)

        # Verifier saw the expected "path not found / unable to open".
        err = canonical_error[0]
        assert err is not None, (
            'verifier thread produced no result — test setup broke'
        )
        assert isinstance(err, sqlite3.OperationalError), (
            f'canonical path was REACHABLE during restore — isolation '
            f'failed. Expected sqlite3.OperationalError (unable to open), '
            f'got {type(err).__name__}: {err}'
        )
        assert 'unable to open' in str(err).lower(), (
            f'unexpected error message — check that OS actually returned '
            f'path-not-found: {err}'
        )

        # Restore itself completed successfully.
        assert database._restore_in_progress is False
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 9
        # Isolation directory cleaned up on success.
        assert not (tmp_path / ('data' + '.__restore_in_progress__')).exists()

    def test_F005_do_restore_from_backup_direct_call_raises(self, tmp_path):
        """Private-helper enforcement: calling ``_do_restore_from_backup``
        without going through the public ``restore_from_backup`` wrapper
        bypasses the ``_restore_in_progress`` flag set/clear. Pre-review-
        v2 this was guarded only by a docstring warning; post-fix the
        helper asserts the flag at entry.

        A future refactor / test helper / debug tool that reaches for
        the private helper directly hits this guard immediately instead
        of silently running the state machine without connection
        isolation.
        """
        db = tmp_path / 'data' / 'app.db'
        db.parent.mkdir(parents=True)
        _make_populated_db(db, case_count=1)
        backup = tmp_path / 'backup.db'
        _make_populated_db(backup, case_count=2)

        # Ensure the flag is False — this is the precondition the guard
        # checks for.
        assert database._restore_in_progress is False

        with pytest.raises(RuntimeError, match='called directly'):
            database._do_restore_from_backup(
                backup, db, '.broken_test_direct_call',
            )

        # The public entry point still works normally afterwards.
        database.restore_from_backup(backup, db_path=db)
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 2

    def test_F005_isolation_falls_back_when_rename_blocked(
        self, tmp_path, monkeypatch, caplog,
    ):
        """Availability invariant (review follow-up v3): the OS-level
        directory isolation is BEST-EFFORT, not mandatory. On Windows,
        a directory rename fails with ``ERROR_SHARING_VIOLATION`` if
        any file inside has an open handle — commonly an antivirus
        scan of a case-file or backup in progress. Making the rename
        a hard precondition would trade a theoretical attack vector
        (external ``sqlite3 app.db`` CLI during startup recovery) for
        frequent user-visible "restore failed, try again" under normal
        AV activity.

        Post-fix behaviour: if the rename fails, log a clear WARNING
        + continue with the 3-layer protection (sidecars-first +
        runtime guard + validation) that already closes the original
        F-005 bug class completely. The user's restore succeeds; the
        operator sees the degradation in logs and can tighten the
        environment next time.

        Pre-fix (review follow-up v2) behaviour: the rename failure
        aborted the whole restore with an error the user could rarely
        action (they don't know which AV scanner to pause). This test
        pins the new availability contract.
        """
        import logging
        import shutil as _real_shutil

        monkeypatch.setattr(database, '_is_shutting_down', False)

        db = tmp_path / 'data' / 'app.db'
        _make_populated_db(db, case_count=4)
        wal = Path(str(db) + '-wal')
        wal.write_bytes(b'stale WAL content')

        backup = tmp_path / 'backup.db'
        _make_populated_db(backup, case_count=11)

        # Inject a rename failure ONLY on the data directory rename.
        # Other renames (sidecar quarantine, app.db quarantine inside
        # data/) must succeed so the 3-layer fallback path is exercised.
        real_rename = Path.rename
        data_dir = db.parent

        def _selective_fail(self, target):
            # The isolation rename is: data/ → data.__restore_in_progress__/
            # Match both source-side and target-side markers so the
            # test is robust to implementation choices.
            if str(self) == str(data_dir) and '.__restore_in_progress__' in str(target):
                raise PermissionError(
                    'simulated AV lock on file inside data directory'
                )
            return real_rename(self, target)

        monkeypatch.setattr(Path, 'rename', _selective_fail)

        with caplog.at_level(logging.WARNING, logger='modules.database'):
            # Restore must SUCCEED even though isolation rename failed.
            database.restore_from_backup(backup, db_path=db)

        # Un-patch before content assertions (sqlite3 uses rename
        # internally for journal replay on open).
        monkeypatch.setattr(Path, 'rename', real_rename)

        # Restore completed — backup content is at the canonical path.
        assert db.exists()
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 11, (
            'F-005 review-v3 regression: fallback path did not complete '
            'the restore — availability invariant broken.'
        )
        # Stale WAL was still quarantined (sidecars-first ordering
        # still ran inside the fallback path).
        assert not wal.exists()

        # WARNING log produced so operators can see the degradation.
        warning_msgs = [
            r.getMessage() for r in caplog.records
            if r.levelno >= logging.WARNING
            and r.name == 'modules.database'
        ]
        assert any(
            'OS-level directory isolation NOT available' in m
            for m in warning_msgs
        ), (
            f'F-005 review-v3: fallback must log a WARNING with the '
            f'exact marker text so operators can grep / alert on it. '
            f'Got warnings: {warning_msgs!r}'
        )

        # Isolation directory was never created (rename failed before
        # any content moved), so no cleanup needed for it.
        assert not (tmp_path / ('data' + '.__restore_in_progress__')).exists()

        # Runtime guard cleared even on the fallback path — the
        # ``_restore_in_progress`` flag is set/cleared by the public
        # wrapper, not by the isolation step, so it remains correct
        # regardless of whether isolation engaged.
        assert database._restore_in_progress is False

    def test_F005_stale_isolation_directory_refuses_restore(self, tmp_path):
        """If a previous restore crashed mid-operation, the isolated
        directory (``DATA_DIR.__restore_in_progress__``) may survive
        on disk. A subsequent restore MUST refuse rather than merge
        (which would silently mix content from two restore attempts)
        or overwrite (which would destroy forensic state).

        The operator gets a clear message naming the stale directory
        + the recovery action.
        """
        db = tmp_path / 'data' / 'app.db'
        db.parent.mkdir(parents=True)
        _make_populated_db(db, case_count=1)
        backup = tmp_path / 'backup.db'
        _make_populated_db(backup, case_count=2)

        # Simulate a crashed-prior-restore leftover: the isolated
        # directory exists (contains whatever was in data/ at crash).
        stale_dir = tmp_path / ('data' + '.__restore_in_progress__')
        stale_dir.mkdir()
        (stale_dir / 'app.db').write_bytes(b'stale crashed-restore content')

        with pytest.raises(RuntimeError, match='stale isolation directory'):
            database.restore_from_backup(backup, db_path=db)

        # Original canonical path untouched — no partial restore.
        conn = sqlite3.connect(str(db))
        try:
            count = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 1
        # Stale dir preserved for forensics.
        assert stale_dir.exists()

    def test_F005_concurrent_restore_refused(self, tmp_path, monkeypatch):
        """Defensive: if a restore is already running, a second call
        into ``restore_from_backup`` MUST refuse — two concurrent
        restores would fight over the tmp path and sidecar
        quarantines. Never reached in practice (restore is single-
        main-thread), but the check prevents a future mistake from
        silently corrupting state.
        """
        database._restore_in_progress = True
        try:
            db = tmp_path / 'app.db'
            _make_populated_db(db, case_count=1)
            backup = tmp_path / 'auto_backup.db'
            _make_populated_db(backup, case_count=2)
            with pytest.raises(
                RuntimeError, match='already in progress',
            ):
                database.restore_from_backup(backup, db_path=db)
        finally:
            database._restore_in_progress = False

    def test_F005_fresh_install_failed_restore_leaves_no_db(
        self, tmp_path, monkeypatch,
    ):
        """Corner case: the canonical path had NO app.db on entry
        (brand-new install, or user deleted the DB manually). A failed
        restore must NOT magically create an empty or partial DB at
        the canonical path — that would mislead ``_setup_database``
        into thinking a database exists and initialising over it.

        Invariant restated for the "nothing → nothing" case: if pre-
        state had no file, post-failure state has no file either.
        """
        db = tmp_path / 'app.db'
        assert not db.exists()  # pre-condition — fresh install state.

        backup = tmp_path / 'auto_backup.db'
        _make_populated_db(backup, case_count=7)

        # Inject a failure at the swap step.
        import shutil as _real_shutil
        monkeypatch.setattr(
            _real_shutil, 'copy2',
            lambda *a, **k: (_ for _ in ()).throw(OSError('injected copy fail')),
        )

        with pytest.raises(RuntimeError):
            database.restore_from_backup(backup, db_path=db)

        monkeypatch.undo()

        # app.db MUST still be absent. Pre-fix a variant of this bug
        # could have left a half-written tmp or an empty placeholder.
        assert not db.exists(), (
            'F-005 regression: a failed restore created a file at the '
            'canonical path that did not exist on entry. '
            '_setup_database would now skip the creation path and try '
            'to open a phantom file.'
        )
        # No quarantined debris either — there was nothing to quarantine.
        assert not list(tmp_path.glob('app.db.broken_*'))
        # No tmp leak.
        assert not list(tmp_path.glob('*.restore_*.tmp'))


class TestWalAutocheckpointPragma:
    """Production-grade: verify the aggressive WAL autocheckpoint threshold
    is actually applied to every new connection."""

    def test_autocheckpoint_threshold_is_200_pages(self, tmp_path, monkeypatch):
        """The per-connection setup in ``database.get_connection`` must set
        ``wal_autocheckpoint`` to 200, not SQLite's default 1000.

        This is a direct behavioural assertion: the purpose of the tight
        threshold is to limit how much unflushed WAL can accumulate and
        thus how much data a force-kill can lose.
        """
        db_path = tmp_path / 'app.db'
        # Point the module at the temp DB and initialise
        database.initialize(db_path)
        try:
            conn = database.get_connection()
            setting = conn.execute('PRAGMA wal_autocheckpoint').fetchone()[0]
            assert setting == 200, (
                f'Expected wal_autocheckpoint=200 for production safety, '
                f'got {setting}'
            )
        finally:
            database.close_all()
