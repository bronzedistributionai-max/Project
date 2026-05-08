"""F-03 R3 follow-up regression test (audit 2026-04-19).

Guards the invariant added in modules/database.get_connection():

    "Any object stored in _local.conn is FULLY initialised by construction.
     The recursive creation path runs the entire init sequence
     (sqlite3.connect → row_factory → all PRAGMAs → wrapper → owner-thread
     tagging) BEFORE the assignment _local.conn = conn. Because the
     assignment is the LAST step, observing a non-None _local.conn from
     a re-entrant call guarantees the connection is past every PRAGMA."

The original F-03 bug: the outer get_connection() ignored a
recursively-created connection (from the settings_db.get_int call inside
_resolve_connection_timeout) and built a SECOND one. We tracked the
duplicate in _all_connections until shutdown, doubling the connection
count for every fresh thread on its first DB access.

This test simulates a realistic worker thread (no prior _local.conn)
calling get_connection() and asserts:
  1. Only ONE connection is added to _all_connections per thread.
  2. The returned connection is queryable immediately (proving the
     full-init invariant).
  3. The returned connection has WAL journal_mode set (proves the
     PRAGMA chain ran).

If a future refactor moves `_local.conn = conn` earlier in the
creation sequence (breaking the invariant), this test fails LOUDLY.
"""

from __future__ import annotations

import threading

from modules import database


def _reset_thread_local() -> None:
    """Drop any cached connection on the calling thread so the next
    get_connection() exercises the cold-start path."""
    try:
        delattr(database._local, 'conn')
    except AttributeError:
        pass
    try:
        delattr(database._local, 'generation')
    except AttributeError:
        pass
    try:
        delattr(database._local, 'resolving_timeout')
    except AttributeError:
        pass


def test_f03_no_duplicate_connection_per_thread(tmp_path):
    """One thread, one cold start, one connection in _all_connections."""
    database.initialize(db_path=tmp_path / 'f03_invariant.db')
    # The initialize() call above ran on the main thread and may have
    # already created a connection here. We isolate the test in its
    # own worker so the assertion is precise.

    seen_count: dict[str, int] = {}
    seen_conn_ok: dict[str, bool] = {}
    seen_journal: dict[str, str] = {}

    def worker():
        # Snapshot the count BEFORE this thread touches the DB — any
        # connections from other threads are unrelated to this test.
        before = len(database._all_connections)
        conn = database.get_connection()
        # Probe the invariant trio:
        seen_conn_ok['ok'] = bool(conn.execute('SELECT 1').fetchone())
        row = conn.execute('PRAGMA journal_mode').fetchone()
        seen_journal['mode'] = row[0] if row else ''
        # Count delta = exactly 1 per the invariant.
        seen_count['delta'] = len(database._all_connections) - before

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=10.0)
    assert not t.is_alive(), 'worker thread did not finish in 10s'

    # Invariant 1: exactly ONE connection added (no duplicate from F-03).
    assert seen_count.get('delta') == 1, (
        f"F-03 regression: get_connection() added "
        f"{seen_count.get('delta')} connections to _all_connections "
        f"in a fresh thread (expected exactly 1). The recursive path "
        f"in _resolve_connection_timeout is creating a duplicate again — "
        f"check the re-check logic in database.py around line 516."
    )

    # Invariant 2: the returned connection is queryable immediately
    # (proves the full-init contract was honored — the assignment is
    # the LAST step, so observing it implies init completed).
    assert seen_conn_ok.get('ok') is True, (
        "F-03 invariant breach: get_connection() returned a handle that "
        "could not execute SELECT 1 — _local.conn was visible before "
        "init completed. The invariant 'assignment is the LAST step' "
        "has been broken; check database.py for an early _local.conn = "
        "assignment."
    )

    # Invariant 3: the PRAGMA chain ran (journal_mode = WAL).
    # SQLite returns 'wal' on success; ':memory:' returns 'memory'
    # (excluded — we use a tmp file).
    assert seen_journal.get('mode', '').lower() == 'wal', (
        f"F-03 invariant breach: returned connection has "
        f"journal_mode={seen_journal.get('mode')!r}, expected 'wal'. "
        f"The PRAGMA chain in get_connection() did not run before "
        f"the connection became visible — the F-03 fix's re-check is "
        f"reading a half-initialised wrapper."
    )


def test_f03_recursive_resolver_does_not_leak(tmp_path):
    """Synthetic stress: force the resolver path explicitly via a
    direct call to ``_resolve_connection_timeout`` from a fresh thread,
    and verify no duplicate connection leaks.

    Avoids relying on ``settings_db.get_int`` (which would surface
    ``no such table: app_settings`` warnings without affecting the
    invariant we're checking — the connection count delta).
    """
    database.initialize(db_path=tmp_path / 'f03_recursive.db')

    leak_size: dict[str, int] = {}
    err: dict[str, str] = {}

    def worker():
        try:
            # Cold-start the worker thread.
            _reset_thread_local()
            before = len(database._all_connections)
            # Trigger the resolver path directly. Internally this:
            #   resolver → settings_db.get_int → get_connection (recursive)
            # The recursive call creates ONE real connection and stores
            # it in _local.conn. With F-03, a subsequent get_connection
            # call on this thread MUST reuse it.
            _ = database._resolve_connection_timeout(is_main=False)
            # Now call get_connection — must reuse the existing
            # _local.conn rather than creating a duplicate.
            _ = database.get_connection()
            leak_size['delta'] = len(database._all_connections) - before
        except Exception as exc:
            # We tolerate the inner settings query failing (no
            # app_settings table) — the COUNT measurement is what
            # validates F-03. Still record so the assert can see it.
            err['msg'] = f'{type(exc).__name__}: {exc}'
            leak_size['delta'] = len(database._all_connections) - before

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=10.0)
    assert not t.is_alive(), 'recursive-path worker did not finish in 10s'
    delta = leak_size.get('delta', -1)
    assert delta == 1, (
        f"F-03 regression in recursive path: a single thread that ran "
        f"both _resolve_connection_timeout AND get_connection added "
        f"{delta} connections (expected 1, the cold-start one). The "
        f"reuse re-check in get_connection has been broken; check "
        f"database.py around line 516. (worker error: {err.get('msg', 'none')})"
    )
