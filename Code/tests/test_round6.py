"""Round 6 tests — R6-5, R6-6, R6-11, R6-13, R6-15, R6-16, R6-17."""

import threading

import pytest

from modules import api_client, database
from server import rpc_app


# ── R6-5 + R6-15: global import lock + concurrent import rejection ───────
def test_global_import_lock_blocks_second_import(api_client_env):
    """Second concurrent import_writer.write must be rejected."""
    rpc_app._global_import_active.set()
    try:
        # Need a session id (the dispatcher rejects before checking the session)
        sid = rpc_app._new_session()
        with pytest.raises(Exception) as excinfo:
            rpc_app._dispatch_sync(
                "import_writer", "write", [],
                {"__session_id__": sid},
                "alice", "127.0.0.1",
            )
        assert "concurrent_import_rejected" in str(excinfo.value)
    finally:
        rpc_app._global_import_active.clear()


def test_import_busy_response_shape():
    rpc_app._global_import_started_at = 0
    rpc_app._global_import_active.set()
    try:
        body = rpc_app._import_busy_response()
        assert "error" in body
        assert body["error"]["class"] == "ImportInProgress"
        assert body["error"]["message"] == "import_in_progress"
        assert "elapsed_seconds" in body["error"]
    finally:
        rpc_app._global_import_active.clear()


def test_import_busy_signal_is_internal_exception():
    assert issubclass(rpc_app._ImportBusySignal, Exception)


def test_apiclient_decodes_import_in_progress(api_client_env, monkeypatch):
    """When the server returns the structured response, api_client raises RPCError."""
    from utils.exceptions import RPCError

    # Patch _post_rpc to return the structured response directly.
    # F-007: _post_rpc gained an explicit ``qualified`` kwarg so the
    # retry policy can decide whether the call is safe to re-issue.
    def fake_post(payload, timeout, *, qualified=None):
        return {"error": {"class": "ImportInProgress", "message": "import_in_progress"}}

    monkeypatch.setattr(api_client, "_post_rpc", fake_post)
    with pytest.raises(RPCError):
        api_client.cases_db.update_case(1, {"mark_text": "x"}, 1)


# ── Issues 001/002/008 (2026-04-18): the former ``freeze_active_scope`` /
#    ``unfreeze_active_scope`` / ``is_scope_frozen`` / ``_scope_frozen``
#    surface was dead code after F-012 and has been removed. The test
#    below now asserts the *positive* invariant: ``set_active_scope``
#    always updates the singleton (there is no freeze to gate it), while
#    ``test_rpc_contextvar_overrides_singleton`` directly below locks in
#    the real RPC-isolation mechanism (the ContextVar). A regression test
#    for "the freeze must not block local updates" is subsumed by the
#    permanent absence of the flag.
def test_set_active_scope_always_updates_the_singleton():
    """F-012 guarantee, now structurally enforced by removal of the flag.

    The local UI's tab change always moves the singleton. RPC handlers
    never read the singleton during dispatch — they read
    ``_current_scope_cv`` (see ``test_rpc_contextvar_overrides_singleton``).
    """
    from utils import app_state
    original = app_state._active_scope
    try:
        app_state.set_active_scope("law", persist=False, publish=False)
        assert app_state.get_active_scope() == "law"
        app_state.set_active_scope("trademarks", persist=False, publish=False)
        assert app_state.get_active_scope() == "trademarks"
        # The dead-code accessors must be gone — if a future refactor
        # reintroduces them silently, this assertion catches it.
        assert not hasattr(app_state, "freeze_active_scope")
        assert not hasattr(app_state, "unfreeze_active_scope")
        assert not hasattr(app_state, "is_scope_frozen")
        assert not hasattr(app_state, "_scope_frozen")
    finally:
        app_state._active_scope = original


def test_rpc_contextvar_overrides_singleton():
    """F-012 invariant: when an RPC dispatcher sets _current_scope_cv,
    get_active_scope() must return the ContextVar value regardless of
    what the singleton currently holds. This is the actual mechanism
    that protects RPC handlers from local-UI tab clicks."""
    from utils import app_state
    original = app_state._active_scope
    try:
        app_state.set_active_scope("trademarks", persist=False, publish=False)
        token = app_state.set_current_scope("law")
        try:
            assert app_state.get_active_scope() == "law"
        finally:
            app_state.reset_current_scope(token)
        # ContextVar cleared → falls back to singleton.
        assert app_state.get_active_scope() == "trademarks"
    finally:
        app_state._active_scope = original


# ── R6-11: migration order assertion ────────────────────────────────────
def test_migration_assertion_runs_without_crashing(tmp_path):
    """The assertion is best-effort: it must never raise even on out-of-order blocks."""
    database._migration_order_checked = False
    database._assert_migration_blocks_ascending()
    assert database._migration_order_checked is True


def test_migration_assertion_idempotent():
    database._migration_order_checked = True
    # Second call is a no-op
    database._assert_migration_blocks_ascending()
    assert database._migration_order_checked is True


# ── R6-13: launcher.initialize_database_safely error handling ──────────
def test_initialize_database_safely_records_init_error(tmp_path, monkeypatch):
    from server import launcher
    rpc_app.set_init_error(None)

    def boom(*_a, **_kw):
        raise PermissionError("simulated")

    monkeypatch.setattr(database, "initialize", boom)
    with pytest.raises(PermissionError):
        launcher.initialize_database_safely()
    assert "Permission denied" in (rpc_app._init_error or "")
    rpc_app.set_init_error(None)


def test_initialize_database_safely_clears_init_error_on_success(tmp_path, monkeypatch):
    from server import launcher
    rpc_app.set_init_error("stale")
    monkeypatch.setattr(database, "initialize", lambda *a, **k: None)
    launcher.initialize_database_safely()
    assert rpc_app._init_error is None


# ── R6-16: conftest.py shared fixtures smoke test ──────────────────────
def test_conftest_fresh_db_fixture(fresh_db):
    """The fresh_db fixture creates an initialized DB."""
    conn = database.get_connection()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(cases)")]
    assert "mark_text" in cols
    assert "version" in cols


def test_conftest_test_client_fixture(test_client):
    r = test_client.get("/health", headers={"Authorization": "Bearer conftest-token"})
    assert r.status_code == 200


def test_conftest_api_client_env_fixture(api_client_env):
    h = api_client_env.health()
    assert h["status"] == "ok"


# ── R6-17: friendlier disallowed-fields error message ─────────────────
def test_disallowed_fields_message_mentions_case(fresh_db):
    from modules import cases_db
    from utils.exceptions import DatabaseError

    with pytest.raises(DatabaseError) as excinfo:
        cases_db._check_whitelist({"EXP_DATE": "2026-01-01"}, scope="trademarks")
    msg = str(excinfo.value)
    assert "EXP_DATE" in msg
    assert "case-sensitive" in msg.lower() or "lowercase" in msg.lower()
