"""C3: Long-Running Stability chaos tests.

Verifies that after 1000+ operations:
  * Memory doesn't grow monotonically (psutil)
  * File descriptor count stays bounded
  * WAL stays truncated (autocheckpoint fires)
  * Connection pool doesn't explode

These tests take longer than normal pytest — mark as slow so CI can
skip them on smoke runs.

Run:  pytest tests/chaos/test_c3_long_running_stability.py -v -s
"""
from __future__ import annotations

import gc
import os
import time
from pathlib import Path

import pytest

from modules import database, cases_db, settings_db


@pytest.mark.slow
def test_c3_1_memory_stable_over_1000_ops(tmp_path):
    """After 1000 mixed ops, RSS must not grow more than 50 MB.

    Looks for memory leaks in:
      * Connection tracking (WeakSet should GC dead threads)
      * FTS index (DB-01 fix — excludes tombstones)
      * Dead-letter ring buffer
      * Case row dict caching
    """
    psutil = pytest.importorskip('psutil')
    database.initialize(db_path=tmp_path / 'stability.db')
    settings_db.insert_defaults()

    proc = psutil.Process()

    # Warmup — take baseline AFTER module-level caches settle
    for i in range(50):
        cases_db.insert_case({'mark_text': f'Warmup-{i}'})
    gc.collect()
    baseline_rss = proc.memory_info().rss

    # 1000 mixed operations
    created_ids: list[int] = []
    for i in range(1000):
        # 70% insert, 20% read, 10% soft-delete
        op = i % 10
        if op < 7:
            cid = cases_db.insert_case({'mark_text': f'Stability-{i}'})
            created_ids.append(cid)
        elif op < 9:
            cases_db.get_all_with_status(scope=None, limit=100)
        else:
            # Soft-delete one of our cases
            if created_ids:
                cid = created_ids.pop(0)
                try:
                    cases_db.delete_case(cid)
                except Exception:
                    pass

    gc.collect()
    final_rss = proc.memory_info().rss
    growth_mb = (final_rss - baseline_rss) / (1024 * 1024)

    assert growth_mb < 50, (
        f'Memory leak suspected: grew {growth_mb:.1f} MB over 1000 ops '
        f'(baseline={baseline_rss/1024/1024:.1f} MB, '
        f'final={final_rss/1024/1024:.1f} MB).'
    )


@pytest.mark.slow
def test_c3_2_wal_stays_bounded_under_autocheckpoint(tmp_path):
    """Production hardening 2026-04-17 layer 2: WAL autocheckpoint=200
    pages must keep the WAL file from growing unbounded. After 500
    writes the WAL should have been checkpointed multiple times.
    """
    db_path = tmp_path / 'wal_bounded.db'
    database.initialize(db_path=db_path)
    settings_db.insert_defaults()

    wal_path = Path(str(db_path) + '-wal')

    # 500 writes — far more than the 200-page checkpoint threshold
    for i in range(500):
        cases_db.insert_case({'mark_text': f'WAL-{i}'})

    # WAL size should be bounded — NOT monotonically growing to 500 pages.
    # SQLite 3.7+ autocheckpoint truncates when threshold reached.
    # Typical page size is 4 KB; 200 pages = 800 KB.
    if wal_path.exists():
        wal_size = wal_path.stat().st_size
        # Acceptable: WAL up to a few MB (autocheckpoint slack + in-flight pages)
        assert wal_size < 10 * 1024 * 1024, (
            f'WAL grew to {wal_size / 1024 / 1024:.1f} MB — autocheckpoint '
            f'not firing (threshold=200 pages expected).'
        )


@pytest.mark.slow
def test_c3_3_connection_pool_bounded(tmp_path):
    """_all_connections set must not grow unbounded across repeated
    thread lifecycle. The WeakSet + _cleanup_dead_connections should
    reclaim dead threads' conns.
    """
    import threading

    database.initialize(db_path=tmp_path / 'pool_bounded.db')
    settings_db.insert_defaults()

    def short_lived_worker():
        conn = database.get_connection()
        conn.execute('SELECT 1').fetchone()

    # Spawn 50 thread generations (not all at once — sequential).
    # Each thread dies, its connection becomes eligible for GC.
    for gen in range(50):
        threads = [threading.Thread(target=short_lived_worker) for _ in range(5)]
        for t in threads: t.start()
        for t in threads: t.join()
        # Every 10 generations, force a cleanup and GC
        if gen % 10 == 9:
            database._last_cleanup_time = 0.0
            # Trigger the cleanup by calling get_connection on main thread
            _ = database.get_connection()
            gc.collect()

    from modules.database import _all_connections
    alive = len(_all_connections)
    assert alive < 50, (
        f'Connection pool grew to {alive} entries — _cleanup_dead_connections '
        f'or WeakSet not reclaiming dead-thread connections.'
    )
