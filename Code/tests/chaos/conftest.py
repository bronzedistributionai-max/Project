"""tests/chaos/conftest.py
============================================================================
Chaos-suite isolation fixtures.

Chaos tests call ``database.initialize(db_path=...)`` directly (not through
``fresh_db``) and live alongside the regular pytest suite that mutates a lot
of module-level state (``_db_path``, thread-local cached connections,
``_all_connections``, ``_db_generation``, dead-letter in-memory queue, etc.).

When the full suite runs chaos tests AFTER non-chaos tests, the residual
state occasionally produces false failures — e.g. the main thread's cached
connection still refers to a tmp DB from a previous test, journal_mode gets
re-initialised late, and the WAL-size assertion in C1.1 observes 0 bytes
because writes went to a stale DB handle.

The autouse fixture below purges every piece of cross-test state that could
leak into a chaos test. After this fixture runs, each chaos test starts from
a deterministic blank slate — equivalent to a fresh Python interpreter for
the purposes of the database layer.
"""

from __future__ import annotations

import threading

import pytest

from modules import database


def _reset_database_module_state() -> None:
    """Drop every piece of database-module state that persists across tests.

    This is more thorough than ``fresh_db``: it also closes any lingering
    connections, bumps the generation counter so any thread-local cached
    connection from a prior test is considered stale, and clears module-
    level caches that would otherwise mask schema-creation bugs.
    """
    # 1. Stop accepting new connections and close the ones we can see.
    try:
        # close_all is idempotent; safe even if nothing is open.
        database.close_all()
    except Exception:
        pass

    # 2. Reset the shutdown latch so the next initialize() is allowed.
    database._is_shutting_down = False

    # 3. Drop the main-thread cached connection reference. close_all()
    #    closes tracked connections but does NOT clear _local.conn, so the
    #    stale check in get_connection() is the only line of defence — and
    #    it can be defeated if the connection was reopened somewhere else.
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    if hasattr(database._local, 'generation'):
        # Force the next get_connection() to rebuild by bumping generation
        # and zeroing the thread-local copy.
        database._local.generation = 0

    # 4. Bump the global generation so ANY thread that still holds a
    #    _local.conn from a previous test will see its generation is
    #    stale on the next get_connection() call.
    database._db_generation += 1

    # 5. Drop the path so a test that calls get_connection() without
    #    initialize() loudly fails instead of writing to a stale file.
    database._db_path = None

    # 6. Empty the tracked-connection set — some entries may be to DB
    #    files that have already been cleaned up by pytest's tmp_path.
    with database._lock:
        database._all_connections.clear()


def _reset_dependent_module_state() -> None:
    """Clear caches in modules that pin state to a specific DB file."""
    # logic.py caches the dead-letter set in process memory; it would
    # otherwise bleed retry-ids from a prior test's DB into the next.
    try:
        from modules import logic
        logic._dead_letter.clear()
        logic._dead_letter_hydrated = False
    except Exception:
        pass

    # column_meta_db / status_db cache column metadata keyed by scope.
    # Fresh DB means fresh scopes — old cached columns must not linger.
    for mod_name in ('column_meta_db', 'status_db'):
        try:
            mod = __import__(f'modules.{mod_name}', fromlist=[mod_name])
            for cache_attr in ('_cache', '_column_cache', '_status_cache'):
                if hasattr(mod, cache_attr):
                    cache = getattr(mod, cache_attr)
                    if hasattr(cache, 'clear'):
                        cache.clear()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def _chaos_isolation():
    """Autouse isolation: full reset before each chaos test, again after.

    The post-test reset protects subsequent (non-chaos) tests in the same
    session from any mess a chaos test might have left behind.
    """
    _reset_database_module_state()
    _reset_dependent_module_state()
    yield
    _reset_database_module_state()
    _reset_dependent_module_state()


@pytest.fixture
def chaos_main_thread_only():
    """Enforce that the main thread is the only thread alive at test start.

    Helps chaos tests that care about thread affinity (like C1.3 which
    counts connections in ``_all_connections``) start from a clean slate.
    If a background thread from a prior test is still joinable, wait for it.
    """
    for t in threading.enumerate():
        if t is threading.main_thread() or t.daemon:
            continue
        try:
            t.join(timeout=2.0)
        except Exception:
            pass
    yield
