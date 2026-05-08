"""C4: Lock-Ordering Chaos tests.

Validates that under deliberate contention, the project's lock-ordering
contract (write_lock → cases_db._cycle_lock → …) holds without deadlock.

Stress scenarios:
  * Multiple writers simultaneously want write_lock
  * Long-held write_lock with queued waiters
  * Scheduler cycle racing RPC writes
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pytest

from modules import database, cases_db, settings_db
from utils import write_lock as wl


# ──────────────────────────────────────────────────────────────────────
# C4.1 — 20 writers serializing through write_lock → no deadlock, all commit
# ──────────────────────────────────────────────────────────────────────
def test_c4_1_twenty_writers_serialize_cleanly(tmp_path):
    """With DB-02 fix (all writers under write_lock) + RLock reentrancy,
    20 threads each doing an insert + update must all complete within
    reasonable time — proving no deadlock and proper queueing.
    """
    # Reset singletons so we pick up a fresh DB regardless of test order
    database._db_path = None
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path=tmp_path / 'lockchaos.db')
    settings_db.insert_defaults()
    # Warm up the main-thread connection so migrations finish before
    # workers race to create their own connections.
    database.get_connection().execute('SELECT 1').fetchone()

    errors: list[str] = []
    durations: list[float] = []
    lock = threading.Lock()

    def worker(worker_id: int):
        t0 = time.monotonic()
        try:
            cid = cases_db.insert_case({'mark_text': f'W{worker_id}'})
            # Now mark it notified (mark_notified acquires write_lock)
            cases_db.mark_notified(cid)
            # Then soft-delete (delete_case acquires write_lock)
            cases_db.delete_case(cid)
            with lock:
                durations.append(time.monotonic() - t0)
        except Exception as exc:
            with lock:
                errors.append(f'W{worker_id}: {type(exc).__name__}: {exc}')

    # Spawn 20 threads concurrently — they'll all queue on write_lock
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    start = time.monotonic()
    for t in threads: t.start()
    for t in threads: t.join(timeout=30)  # 30s budget max

    total_time = time.monotonic() - start

    # No thread stuck
    alive = [t for t in threads if t.is_alive()]
    assert not alive, (
        f'Deadlock: {len(alive)} threads still alive after 30s budget'
    )

    # No errors (especially no 'database is locked')
    assert not errors, (
        f'Lock chaos produced errors:\n  ' + '\n  '.join(errors[:10])
    )

    # Completed in reasonable time (20 writers × ~10ms/op ≈ 200ms total;
    # even under contention should be <5s)
    assert total_time < 15, (
        f'20 writers took {total_time:.1f}s — likely serialization bottleneck'
    )


# ──────────────────────────────────────────────────────────────────────
# C4.2 — write_lock timeout works (3s fallback from SRV-16)
# ──────────────────────────────────────────────────────────────────────
def test_c4_2_write_lock_timeout_enforced(tmp_path):
    """Holder keeps write_lock for 5 seconds. A waiter using
    acquire(timeout=3.0) must return False, NOT wait forever.
    """
    database.initialize(db_path=tmp_path / 'locktimeout.db')
    settings_db.insert_defaults()

    holder_released = threading.Event()
    waiter_result: dict = {}

    def holder():
        with wl.write_lock:
            time.sleep(5)
            holder_released.set()

    def waiter():
        # Give holder a moment to acquire
        time.sleep(0.1)
        t0 = time.monotonic()
        got = wl.write_lock.acquire(timeout=3.0)
        waiter_result['elapsed'] = time.monotonic() - t0
        waiter_result['got'] = got
        if got:
            wl.write_lock.release()

    t_hold = threading.Thread(target=holder)
    t_wait = threading.Thread(target=waiter)
    t_hold.start()
    t_wait.start()
    t_wait.join(timeout=10)
    t_hold.join(timeout=10)

    assert waiter_result.get('got') is False, (
        'waiter should have timed out — write_lock timeout=3.0 not enforced'
    )
    assert 2.8 < waiter_result['elapsed'] < 3.5, (
        f'waiter elapsed {waiter_result["elapsed"]:.2f}s — '
        f'expected ~3.0s timeout'
    )


# ──────────────────────────────────────────────────────────────────────
# C4.3 — mark_notified_batch + delete_cases_batch concurrent (DB-02)
# ──────────────────────────────────────────────────────────────────────
def test_c4_3_mark_notified_and_delete_batch_race(tmp_path):
    """Prior to DB-02 fix, mark_notified_batch opened BEGIN IMMEDIATE
    without write_lock → raced delete_cases_batch (which DID hold the
    lock) and produced sporadic 'database is locked'. After DB-02 fix,
    both paths acquire write_lock → clean serialization.
    """
    database.initialize(db_path=tmp_path / 'markvsdelete.db')
    settings_db.insert_defaults()

    # Seed 100 cases
    ids = [cases_db.insert_case({'mark_text': f'B-{i}'}) for i in range(100)]

    errors: list[str] = []
    lock = threading.Lock()

    def mark_all():
        try:
            cases_db.mark_notified_batch(ids[:50])
        except Exception as exc:
            with lock:
                errors.append(f'mark: {type(exc).__name__}: {exc}')

    def delete_all():
        try:
            cases_db.delete_cases_batch(ids[50:])
        except Exception as exc:
            with lock:
                errors.append(f'delete: {type(exc).__name__}: {exc}')

    # Fire concurrently
    t1 = threading.Thread(target=mark_all)
    t2 = threading.Thread(target=delete_all)
    t1.start(); t2.start()
    t1.join(timeout=15); t2.join(timeout=15)

    locked_errors = [e for e in errors if 'locked' in e.lower()]
    assert not locked_errors, (
        f'DB-02 BROKEN: {len(locked_errors)} "database is locked" errors:\n  '
        + '\n  '.join(locked_errors[:5])
    )
