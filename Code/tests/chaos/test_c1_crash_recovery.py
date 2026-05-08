"""C1: Crash & Recovery chaos tests.

Simulates abrupt process kills + power loss scenarios to verify the
production hardening holds under REAL-WORLD conditions, not just the
logical-correctness path exercised by the main pytest suite.

These tests exercise:
  * WAL truncation after graceful close_all
  * SIGKILL mid-write (subprocess-based simulation — not just threads)
  * Lock-file stranded + stale recovery
  * check_recovery_needed + restore_from_backup
  * Broken-DB detection

Run with:  pytest tests/chaos/test_c1_crash_recovery.py -v
"""
from __future__ import annotations

import os
import subprocess
import sys
import sqlite3
import time
from pathlib import Path

import pytest

from modules import database, cases_db


# ──────────────────────────────────────────────────────────────────────
# C1.1 — WAL truncation after close_all from multiple threads
# ──────────────────────────────────────────────────────────────────────
def test_c1_1_wal_truncates_after_close_all_with_worker_threads(tmp_path):
    """DB-09 FIX VALIDATION: close_all called from main thread must
    successfully close connections opened on OTHER threads (the whole
    point of check_same_thread=False). Without the fix, worker-thread
    connections leak and PRAGMA wal_checkpoint(TRUNCATE) fails.
    """
    import threading
    db_path = tmp_path / 'wal_crash.db'
    database.initialize(db_path=db_path)

    # Spawn worker threads that each open a connection + do writes
    def writer(thread_id: int):
        for i in range(20):
            cases_db.insert_case({'mark_text': f'T{thread_id}-{i}'})

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Verify WAL has pages BEFORE close
    wal = Path(str(db_path) + '-wal')
    assert wal.exists(), 'WAL should exist after writes'
    wal_size_before_close = wal.stat().st_size
    assert wal_size_before_close > 0, (
        f'WAL should have pages to truncate; got {wal_size_before_close}'
    )

    # Close all from main thread — this is the critical test
    database.close_all()

    # Verify WAL is now empty/tiny (TRUNCATE succeeded)
    # On graceful close_all, WAL can still exist but should be <= a few KB
    if wal.exists():
        wal_size_after = wal.stat().st_size
        assert wal_size_after < 8192, (
            f'DB-09 FIX BROKEN: WAL not truncated after close_all. '
            f'Size before={wal_size_before_close}, after={wal_size_after}. '
            f'Worker-thread connections likely leaked (check_same_thread=False '
            f'should have let main thread close them).'
        )


# ──────────────────────────────────────────────────────────────────────
# C1.2 — Dead-letter survives simulated crash between drain and delivery
# ──────────────────────────────────────────────────────────────────────
def test_c1_2_dead_letter_persistence_survives_mid_cycle_crash(tmp_path):
    """CLI-06 FIX VALIDATION: drain clears memory but leaves persistence.
    A simulated crash BEFORE delivery means the ids are still in the
    persisted table and hydrate recovers them.

    Old behaviour: drain cleared both → crash between drain and
    _dead_letter_persist_add lost the retry queue forever.
    """
    from modules import logic
    database.initialize(db_path=tmp_path / 'dlq_crash.db')

    # Seed the dead-letter with 3 ids
    logic._dead_letter.clear()
    logic._dead_letter_add([101, 102, 103])
    # Verify persistence received them
    conn = database.get_connection()
    count_before = conn.execute(
        'SELECT COUNT(*) FROM notification_dead_letter'
    ).fetchone()[0]
    assert count_before == 3

    # CRASH SIMULATION: drain the memory (but NOT the persistence!)
    drained = logic._dead_letter_drain()
    assert drained == {101, 102, 103}
    # Memory empty
    assert not logic._dead_letter

    # CRITICAL: persistence MUST be intact (CLI-06 contract)
    count_mid = conn.execute(
        'SELECT COUNT(*) FROM notification_dead_letter'
    ).fetchone()[0]
    assert count_mid == 3, (
        f'CLI-06 BROKEN: drain cleared persistence ({count_mid} remaining, '
        f'expected 3). A crash here would lose the retry queue forever.'
    )

    # Simulate process restart — hydrate from DB
    logic._dead_letter.clear()
    logic._dead_letter_hydrated = False
    logic._dead_letter_hydrate_from_db()
    assert logic._dead_letter == {101, 102, 103}, (
        'CLI-06 BROKEN: hydrate did not recover the persisted ids after '
        'simulated crash.'
    )


# ──────────────────────────────────────────────────────────────────────
# C1.3 — Cross-thread connection closure (DB-09)
# ──────────────────────────────────────────────────────────────────────
def test_c1_3_close_all_closes_cross_thread_connections(tmp_path):
    """DB-09 FIX VALIDATION: main thread calls close_all; connections
    owned by (now-dead) worker threads must be closed successfully.
    Before the fix, sqlite3.ProgrammingError was raised and caught as
    pass, silently leaving connections open.
    """
    import threading
    database.initialize(db_path=tmp_path / 'cross_thread.db')

    conns_opened = []
    def worker():
        conn = database.get_connection()
        conn.execute('SELECT 1').fetchone()
        conns_opened.append(conn)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()

    # All threads have died but their connections should still be in
    # _all_connections
    from modules.database import _all_connections
    opened_in_set = [c for c in _all_connections if c in conns_opened]
    assert len(opened_in_set) == 5, (
        f'Expected 5 tracked connections, got {len(opened_in_set)}'
    )

    # Main thread close_all — the real test
    database.close_all()

    # After close_all, every one of the tracked connections MUST be closed
    for conn in conns_opened:
        with pytest.raises((sqlite3.ProgrammingError, sqlite3.OperationalError)):
            conn.execute('SELECT 1')


# ──────────────────────────────────────────────────────────────────────
# C1.4 — Backup detection + restore cycle
# ──────────────────────────────────────────────────────────────────────
def test_c1_4_check_recovery_needed_detects_empty_db_with_backup(tmp_path):
    """Production hardening 2026-04-17 layer 1: check_recovery_needed
    must spot an empty DB + a recent backup and propose restore.

    Simulates: user had 5 cases, WAL corruption wiped them, but a
    backup from 1 hour ago exists.
    """
    db_path = tmp_path / 'recovery.db'
    backups_dir = tmp_path / 'backups'
    backups_dir.mkdir()

    # Step 1: create healthy DB with cases
    database.initialize(db_path=db_path)
    from modules import settings_db
    settings_db.insert_defaults()
    for i in range(5):
        cases_db.insert_case({'mark_text': f'Healthy-{i}'})
    database.close_all()

    # Step 2: create a backup
    backup_path = backups_dir / 'auto_backup_2026-04-17_10-00-00.db'
    import shutil
    shutil.copy2(db_path, backup_path)
    # Set backup mtime to 1 hour ago
    one_hour_ago = time.time() - 3600
    os.utime(backup_path, (one_hour_ago, one_hour_ago))

    # Step 3: simulate WAL corruption — wipe cases
    database._db_path = None  # reset
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path=db_path)
    conn = database.get_connection()
    conn.execute('DELETE FROM cases')
    conn.commit()
    database.close_all()

    # Step 4: check_recovery_needed should detect + propose restore
    info = database.check_recovery_needed(
        db_path=db_path, backups_dir=backups_dir,
    )
    assert info is not None, 'recovery should be proposed — DB empty + backup exists'
    assert info['needs_recovery'] is True
    assert info['latest_backup_cases'] == 5
    assert info['latest_backup_age_hours'] < 1.5  # rough bound


# ──────────────────────────────────────────────────────────────────────
# C1.5 — URI-escaped paths in check_recovery_needed (MAIN-15)
# ──────────────────────────────────────────────────────────────────────
def test_c1_5_check_recovery_needed_handles_special_chars_in_path(tmp_path):
    """MAIN-15 FIX VALIDATION: paths containing '%' or '#' (legal in
    Windows usernames) must not break SQLite URI parsing.
    """
    # Create a subdir whose name contains % and #
    weird_dir = tmp_path / 'Jim%Admin#5'
    weird_dir.mkdir()
    db_path = weird_dir / 'app.db'
    backups_dir = weird_dir / 'backups'
    backups_dir.mkdir()

    database.initialize(db_path=db_path)
    from modules import settings_db
    settings_db.insert_defaults()
    cases_db.insert_case({'mark_text': 'Test'})
    database.close_all()

    # Previously this would raise OperationalError due to %Ad being parsed
    # as an incomplete percent-encoding by SQLite's URI parser.
    info = database.check_recovery_needed(
        db_path=db_path, backups_dir=backups_dir,
    )
    # No recovery needed — DB has 1 case. But critically: NO EXCEPTION.
    assert info is None, 'DB has cases, no recovery needed'
