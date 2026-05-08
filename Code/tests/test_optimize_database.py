"""tests/test_optimize_database.py
============================================================================
F-21 (2026-04-19) regression tests for ``modules.database.optimize_database``.

Pre-fix: VACUUM ran via a raw ``sqlite3.connect()`` that was NOT registered
in ``_all_connections``. The F-23 comment in the function body promised the
registration; the implementation never delivered. Result: a shutdown firing
mid-VACUUM had no clean way to close the connection — the OS daemon kill
left the WAL un-truncated and the next launch could land in the auto-recovery
dialog.

Post-fix: the connection is wrapped in ``_ConnectionWrapper``, registered
under ``_lock`` for the duration of VACUUM, and unregistered in finally.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from modules import database


@pytest.fixture
def fresh_db(tmp_path):
    """Initialize a temp DB so optimize_database can operate against it.

    Uses ``database.initialize(db_path=...)`` to satisfy the
    ``_prevent_prod_db_usage`` conftest guard (the audit fixture insists
    test runs never touch %LOCALAPPDATA%\\TrademarkMonitor\\data\\app.db).
    """
    db_path = tmp_path / 'optimize_test.db'
    database.initialize(db_path=db_path)
    yield db_path
    database.close_all()


def _connection_count() -> int:
    """Return the current size of database._all_connections under the lock."""
    with database._lock:
        return len(database._all_connections)


@pytest.mark.usefixtures('fresh_db')
def test_F21_optimize_database_registers_then_unregisters_vac_connection():
    """F-21: optimize_database must register its VACUUM connection in
    ``_all_connections`` for the duration of the call so a concurrent
    ``close_all`` can close it cleanly. After the call returns, the
    connection must be unregistered.

    We assert net-zero change in connection count: every wrapper added
    inside optimize_database must be removed before the function returns.
    """
    before = _connection_count()
    database.optimize_database()
    after = _connection_count()

    assert after == before, (
        f'F-21 regressed: optimize_database leaked a connection in '
        f'_all_connections (before={before}, after={after}). The VACUUM '
        f'wrapper must be unregistered in finally.'
    )


@pytest.mark.usefixtures('fresh_db')
def test_F21_vac_wrapper_is_added_then_removed_from_all_connections():
    """F-21: at the moment VACUUM is executing, the wrapper MUST be
    visible in ``_all_connections`` so a concurrent ``close_all()`` can
    reach it. Without this, shutdown would have to fall back to the OS
    daemon kill — leaving the WAL un-truncated.

    We assert by spying on the ``_all_connections`` set itself: every
    ``add`` call inside optimize_database must be paired with a matching
    ``discard`` before the function returns.
    """
    real_set = database._all_connections
    add_log: list = []
    discard_log: list = []

    class _SpySet:
        """Minimal wrapper around the real set that records add/discard."""
        def __init__(self, inner):
            self._inner = inner
        def add(self, item):
            add_log.append(item)
            self._inner.add(item)
        def discard(self, item):
            discard_log.append(item)
            self._inner.discard(item)
        def __len__(self):
            return len(self._inner)
        def __iter__(self):
            return iter(self._inner)
        def __contains__(self, item):
            return item in self._inner

    database._all_connections = _SpySet(real_set)
    try:
        database.optimize_database()
    finally:
        database._all_connections = real_set

    assert len(add_log) == 1, (
        f'F-21 regressed: optimize_database must register exactly ONE '
        f'connection in _all_connections (the VACUUM wrapper). Got '
        f'{len(add_log)} adds.'
    )
    assert len(discard_log) == 1, (
        f'F-21 regressed: optimize_database must discard the VACUUM '
        f'wrapper before returning. Got {len(discard_log)} discards.'
    )
    # The same wrapper instance must be added then discarded — never an
    # asymmetric add/discard of two different wrappers (would indicate
    # a leak in one direction or a false-positive in the other).
    assert add_log[0] is discard_log[0], (
        'F-21: add/discard must target the SAME wrapper instance.'
    )


@pytest.mark.usefixtures('fresh_db')
def test_F21_optimize_database_skips_when_shutting_down():
    """F-21 companion: the existing F-23 short-circuit (skip VACUUM if
    shutdown is in progress) MUST still work — opening a vac connection
    AFTER close_all has run would race os._exit and could write into a
    half-torn-down state.
    """
    database._is_shutting_down = True
    try:
        before = _connection_count()
        database.optimize_database()
        after = _connection_count()
        assert after == before, (
            'F-21: optimize_database must not register any connection '
            'when shutting down.'
        )
    finally:
        database._is_shutting_down = False


@pytest.mark.usefixtures('fresh_db')
def test_F21_vacuum_failure_still_unregisters_wrapper():
    """F-21: if VACUUM raises, the wrapper must STILL be unregistered.
    Otherwise a transient failure would permanently leak a row in
    ``_all_connections`` and grow the set on every weekly tick.

    Why patch ``sqlite3.connect`` instead of ``Connection.execute``:
    sqlite3.Connection is an immutable C type — its methods cannot be
    monkeypatched. Returning a hand-rolled fake connection from connect
    lets us inject the failure deterministically.
    """
    import sqlite3 as _sqlite3
    real_connect = _sqlite3.connect

    class _FailingConnection:
        """Minimal sqlite3.Connection look-alike that raises on VACUUM."""
        def __init__(self, real):
            self._real = real
        def execute(self, sql, *args, **kwargs):
            if sql == 'VACUUM':
                raise RuntimeError('simulated VACUUM failure (disk full)')
            return self._real.execute(sql, *args, **kwargs)
        def close(self):
            return self._real.close()
        def __getattr__(self, name):
            return getattr(self._real, name)

    fake_connect_called = {'n': 0}

    def _fake_connect(*args, **kwargs):
        fake_connect_called['n'] += 1
        # Only intercept the optimize_database call (timeout=60 distinguishes it).
        if kwargs.get('timeout') == 60:
            return _FailingConnection(real_connect(*args, **kwargs))
        return real_connect(*args, **kwargs)

    before = _connection_count()
    with patch.object(_sqlite3, 'connect', _fake_connect):
        database.optimize_database()
    after = _connection_count()

    assert fake_connect_called['n'] >= 1, (
        'F-21 test setup: patched connect was never called.'
    )
    assert after == before, (
        f'F-21 regressed: VACUUM failure leaked a connection in '
        f'_all_connections (before={before}, after={after}). The finally '
        f'block must unregister regardless of success/failure.'
    )
