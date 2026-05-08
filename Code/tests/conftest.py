"""tests/conftest.py
============================================================================
R6-16: shared pytest fixtures for the RPC test suite.

These fixtures consolidate the boilerplate that every Round 1-5 test file
duplicates: spinning up an in-process FastAPI server, configuring the
api_client to talk to it via a TestClient adapter, and resetting state
between tests.

Fixtures:
    rpc_app_env       — function-scope DB + rpc_app config + state reset
    test_client       — fastapi.TestClient bound to rpc_app
    api_client_env    — api_client.configure() + TestClient adapter
    fresh_db          — empty initialized DB at tmp_path
"""

from __future__ import annotations

import pytest
import requests
from fastapi.testclient import TestClient

from modules import database


# ── hardening Phase 3 — enable the lock-ordering tracker for all tests ──
# The tracker in ``utils/write_lock.py`` is env-gated off in production.
# For pytest we flip it on so every acquire is validated against the
# canonical ordering contract; any 006-class inversion fails loud with
# an AssertionError instead of silently deadlocking at runtime.
@pytest.fixture(autouse=True, scope='session')
def _enable_lock_ordering_tracker():
    from utils import write_lock as _wl
    _wl.enable_debug_locks(True)
    yield
    _wl.enable_debug_locks(False)


# ── api_client proxy sweep (2026-04-28) — see _restore_data_layer_modules ───
# Defined BEFORE every other autouse function-scope fixture so its setup
# runs FIRST. If a previous test leaked an api_client proxy into
# ``modules.column_meta_db``, the next test's
# ``_invalidate_column_meta_cache`` fixture would otherwise import the
# proxy (its no-op invalidate runs over RPC and silently fails),
# leaving the real module's cache stale and producing
# "Disallowed fields: ['s_no']" errors downstream. Sweeping proxies
# first guarantees the cache invalidate hits the real module.
@pytest.fixture(autouse=True)
def _restore_data_layer_modules():
    """Force-unswap any ``_RemoteModule`` proxies left in sys.modules or
    on the modules package by a peer test. Runs both at setup and at
    teardown so a leak in either direction cannot escape the test.

    See the long comment block at the top of this fixture for why this
    is structured as an active sweep rather than a passive snapshot/
    restore.
    """
    import sys as _sys
    _proxied = (
        'cases_db', 'history_db', 'column_meta_db', 'mapping_db',
        'settings_db', 'status_db', 'import_writer', 'case_service',
        'import_validator', 'excel_importer', 'excel_exporter', 'logic',
    )

    def _sweep() -> None:
        try:
            import modules as _modules_pkg
            from modules.api_client import _RemoteModule  # type: ignore
        except Exception:
            return
        for _name in _proxied:
            _key = f'modules.{_name}'
            _curr_sys = _sys.modules.get(_key)
            _curr_attr = getattr(_modules_pkg, _name, None)
            _proxy_in_sys = isinstance(_curr_sys, _RemoteModule)
            _proxy_in_attr = isinstance(_curr_attr, _RemoteModule)
            if not _proxy_in_sys and not _proxy_in_attr:
                continue
            if _proxy_in_sys:
                _sys.modules.pop(_key, None)
            if _proxy_in_attr:
                try:
                    delattr(_modules_pkg, _name)
                except Exception:
                    pass
            try:
                import importlib as _il
                _il.import_module(f'modules.{_name}')
            except Exception:
                pass

    _sweep()
    try:
        yield
    finally:
        _sweep()


# ── P4 closure (2026-04-19) — column_meta_db cache leak guard ──────────
# Discovered via pytest-randomly stability proof:
# ``column_meta_db._cached_columns`` and ``_cached_essential`` are
# module-level per-scope dicts that survive test boundaries. When test
# A populates the cache for scope='law' against DB#1, then test B
# initialises a fresh DB#2 (different schema, possibly missing some
# columns the cache memoised) and tries to insert a row using a
# field from the stale cache, ``cases_db._allowed_fields_for_scope``
# rejects the field → "Disallowed fields: ['s_no']".
#
# The fix: invalidate the cache AT THE START of every test. The cache
# is rebuilt lazily on first access against whatever DB the test set
# up via the fresh_db / rpc_app_env fixture. Cost: one dict.clear()
# per test (~ 1 microsecond, the cache is tiny).
@pytest.fixture(autouse=True)
def _invalidate_column_meta_cache():
    try:
        from modules import column_meta_db as _cmd
        _cmd._invalidate_cache()
    except Exception:
        # column_meta_db unavailable — nothing to invalidate.
        pass
    yield


# ── P4 closure (2026-04-19) — change-persistence flag leak guard ────────
# Discovered via pytest-randomly stability proof: ``test_round5_misc``'s
# heartbeat test enabled ``rpc_app._change_persistence_enabled = True``
# but its finally-block forgot to reset it. In random order this leaked
# the flag into downstream tests (test_batch01_critical_blockers,
# test_scope, ...) whose DB schemas have no ``change_log`` table —
# every cases_db write then crashed inside the F-13 helper
# ``reserve_change_seq_in_txn`` with "no such table: change_log".
#
# The per-file fix landed in test_round5_misc.py. This conftest guard
# is the mechanical-enforcement layer (Rule 5 spirit): snapshot the
# flag before each test, restore after. A future test that flips the
# flag and forgets to reset cannot poison the suite — the snapshot
# wins on teardown. Cost: two attribute reads + one assignment per
# test (~ 1 microsecond). Trade-off accepted for a class of failure
# that turned a clean P4 acceptance run into 17 random-order failures.
@pytest.fixture(autouse=True)
def _restore_change_persistence_flag():
    from server import rpc_app as _rpc_app
    snapshot = _rpc_app._change_persistence_enabled
    yield
    if _rpc_app._change_persistence_enabled != snapshot:
        _rpc_app._change_persistence_enabled = snapshot


# ── P4 Day 3 follow-up (post-second-review) — clock-leak guard ──────────
# Critical reviewer's diagnosis of an apparent F-23 batch-only failure:
# "monotonic patch from a prior test leaked across tests; comparing
#  last_poll across two `time.monotonic()` calls then returns equal
#  fake values, breaking the F-23 invariant."
#
# Defence: BEFORE every test runs, snapshot the live ``time.monotonic``
# (and ``time.time``) attributes. AFTER the test, assert they are still
# the same object. A monkeypatch that leaks (rare with pytest's stack-
# based undo, but possible if a test mutates ``time.monotonic`` directly
# without using monkeypatch, or if a fixture forgets to teardown) fails
# loud with a clear error instead of polluting subsequent tests.
#
# Cost: ~ 1 microsecond per test (two attribute reads + two equality
# checks). Acceptable for the protection: a SINGLE leaked clock breaks
# every time-comparing test downstream and produces flaky CI for hours.
@pytest.fixture(autouse=True)
def _guard_time_attrs_not_leaked():
    import time as _t
    snapshot_monotonic = _t.monotonic
    snapshot_time = _t.time
    yield
    assert _t.monotonic is snapshot_monotonic, (
        'Test leaked a monkeypatch on time.monotonic — subsequent tests '
        'that compare two monotonic values across calls will get a fake '
        'frozen value. Find the test that mutated time.monotonic without '
        'using monkeypatch.setattr (which auto-restores), or that used '
        'a fixture that forgot to teardown. Captured: %r' % _t.monotonic
    )
    assert _t.time is snapshot_time, (
        'Test leaked a monkeypatch on time.time — same hazard as the '
        'monotonic case. Captured: %r' % _t.time
    )


# ── Production DB safety guard (TST-01 hardening) ────────────────────────
# Some legacy tests (test_atomic_reset.py, test_db_leaks.py, test_excel_parser.py)
# called database.initialize() WITHOUT db_path=, which lands on
# %LOCALAPPDATA%\TrademarkMonitor\data\app.db — the developer's real DB.
# This autouse fixture guards the entire test session: any test that tries
# to initialize the production DB path now fails loudly instead of silently
# corrupting data.
@pytest.fixture(autouse=True)
def _prevent_prod_db_usage(request, monkeypatch):
    """Fail loud if a test tries to use the production DB."""
    from utils.helpers import DB_PATH as _PROD_DB_PATH
    _original_initialize = database.initialize

    def _guarded_initialize(db_path=None):
        if db_path is None:
            raise RuntimeError(
                f'TEST SAFETY GUARD: database.initialize() called without '
                f'db_path=. This would modify the developer production DB at '
                f'{_PROD_DB_PATH}. Pass tmp_path / "x.db" instead.\n'
                f'(Test: {request.node.nodeid})'
            )
        if str(db_path).lower() == str(_PROD_DB_PATH).lower():
            raise RuntimeError(
                f'TEST SAFETY GUARD: database.initialize() called with '
                f'production path {db_path}. Use tmp_path instead.\n'
                f'(Test: {request.node.nodeid})'
            )
        return _original_initialize(db_path=db_path)

    monkeypatch.setattr(database, 'initialize', _guarded_initialize)


# ── app_state + write_lock reset guard (TST-24 hardening) ────────────────
# Several tests in the past have left stale state in app_state singletons
# (active_scope, pause_count, scope_frozen). This autouse fixture ensures
# each test starts from a known-clean state — without it, test ordering
# can introduce flaky failures.
@pytest.fixture(autouse=True)
def _reset_shared_state():
    """Reset app_state + write_lock to neutral state before each test."""
    # Before: reset
    try:
        from utils import app_state
        try:
            from modules.database import DEFAULT_SCOPE
        except Exception:
            DEFAULT_SCOPE = 'trademarks'
        with app_state._lock:
            app_state._pause_count = 0
            app_state._import_active = False
            app_state._import_canceller = None
        app_state._active_scope = DEFAULT_SCOPE
        # Issues 001/002/008 (2026-04-18): ``_scope_frozen`` removed —
        # the per-test reset that used to set it to False is a no-op now.
    except Exception:
        pass
    try:
        from utils import write_lock as _wl
        # Drain write_lock if held by this thread (test cleanup)
        while _wl.write_lock._is_owned():
            try:
                _wl.write_lock.release()
            except Exception:
                break
    except Exception:
        pass
    yield


# ── DB ───────────────────────────────────────────────────────────────────
@pytest.fixture
def fresh_db(tmp_path):
    """A fresh, fully-initialized SQLite DB for one test."""
    db_path = tmp_path / "shared_fixture.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    yield db_path
    database.close_all()


# ── RPC server / client ──────────────────────────────────────────────────
@pytest.fixture
def rpc_app_env(fresh_db):
    """Configures rpc_app with a fresh DB + clean state. Yields the module."""
    from server import rpc_app
    rpc_app.configure("conftest-token")
    rpc_app.set_init_error(None)
    # Reset all the in-memory registries
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()
        # F-001 (audit fix, 2026-04-28): _persisted_seq is the
        # /changes visibility cursor. It only ever moves forward, so
        # without an explicit reset here a leaked value from a peer
        # test makes current_change_seq() return that stale value
        # and the rest of this test sees a non-zero baseline.
        rpc_app._persisted_seq = 0
    with rpc_app._presence_lock:
        rpc_app._editing.clear()
    with rpc_app._import_sessions_lock:
        rpc_app._import_sessions.clear()
    rpc_app._global_import_active.clear()
    rpc_app._change_subscribed = False
    rpc_app._change_persistence_enabled = False
    # F-004 follow-up: now that change_log handlers are real (no longer
    # GC'd immediately), tear down any subscriptions left over from a
    # previous test so each test starts with a clean event_bus.
    try:
        from utils import event_bus
        for _ev, _h in list(rpc_app._change_log_handlers.items()):
            try:
                event_bus.unsubscribe(_ev, _h)
            except Exception:
                pass
        rpc_app._change_log_handlers.clear()
    except Exception:
        pass
    yield rpc_app
    rpc_app.configure("")


@pytest.fixture
def test_client(rpc_app_env):
    tc = TestClient(rpc_app_env.app)
    tc.__enter__()
    yield tc
    tc.__exit__(None, None, None)


class _TestClientAdapter(requests.adapters.HTTPAdapter):
    """Routes requests.Session calls into a FastAPI TestClient."""

    def __init__(self, tc: TestClient) -> None:
        super().__init__()
        self._tc = tc

    def send(self, request, **kwargs):  # type: ignore[override]
        path = request.url.replace("http://test", "")
        if request.method == "GET":
            r = self._tc.get(path, headers=dict(request.headers))
        else:
            r = self._tc.post(
                path, content=request.body or b"", headers=dict(request.headers),
            )
        resp = requests.Response()
        resp.status_code = r.status_code
        resp._content = r.content
        resp.url = request.url
        resp.request = request
        return resp


@pytest.fixture
def api_client_env(test_client):
    """Configures the api_client to talk to the in-process TestClient."""
    from modules import api_client
    api_client.configure(base_url="http://test", token="conftest-token")
    api_client._session.mount("http://", _TestClientAdapter(test_client))
    yield api_client
    api_client._reset_test_state()
