"""TST-01 FIX (2026-04-17): rewritten as proper pytest.

The previous file called ``database.initialize()`` without a
``db_path=`` argument — landing on the developer's production DB.
Now uses ``tmp_path`` and real assertions.
"""
from __future__ import annotations

import threading
import time

from modules import database


def test_dead_thread_connections_are_cleaned_up(tmp_path):
    """Fifty worker threads each open a connection and then die.
    The cleanup path (_cleanup_dead_connections) must reclaim them
    so the _all_connections set does not grow unbounded across
    the app's lifetime.
    """
    database.initialize(db_path=tmp_path / 'db_leaks.db')

    def worker():
        conn = database.get_connection()
        conn.execute('SELECT 1').fetchone()
        # Intentionally DO NOT close — simulates thread lifecycle
        # where APScheduler / uvicorn pool workers exit without
        # explicit conn.close().

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Give Python GC a tick — cleanup runs opportunistically.
    time.sleep(0.05)

    # Main-thread call triggers _cleanup_dead_connections (time-throttled
    # but runs on boundary crossings). Force by resetting timestamp.
    database._last_cleanup_time = 0.0
    conn_main = database.get_connection()
    conn_main.execute('SELECT 1').fetchone()

    # Accept a generous upper bound: main thread + a few stragglers
    # still joining after the .join() call above (esp. on slow CI).
    alive_count = len(database._all_connections)
    assert alive_count <= 10, (
        f'expected <= 10 live connections after 50 worker threads '
        f'exited (main + stragglers), got {alive_count}'
    )
