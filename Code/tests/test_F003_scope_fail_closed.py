"""F-003 (audit fix): X-Caller-Scope is mandatory on every /rpc call.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``server/rpc_app.py`` accepted RPC calls without the
``X-Caller-Scope`` header and silently fell back to the server
process's local ``app_state._active_scope`` singleton — which
mirrors whatever workspace tab the server-PC user happens to have
open. Any authenticated RPC therefore ran against the server PC's
active workspace, NOT the caller's. A user on workspace ``law``
who issued a get_filtered call could receive the trademarks rows
the server PC was viewing, or a write could land in a workspace
the user never selected.

Post-fix invariants:

  * Server `/rpc` rejects requests without `X-Caller-Scope` with
    HTTP 400 + a message that names the missing header and the
    allowed values.
  * Server `/rpc` still rejects invalid scope values with HTTP 400
    (the original F-003 partial fix is preserved).
  * `modules/api_client.py` refuses to send /rpc when
    `app_state.get_active_scope()` returns falsy or raises — the
    caller sees a typed RPCError BEFORE the round-trip.

Together these close both ends of the fail-open loop.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server import rpc_app


@pytest.fixture
def rpc_env():
    rpc_app.configure("scope-token-f003")
    rpc_app.set_init_error(None)
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._persisted_seq = 0
        rpc_app._change_log.clear()
    # Reset both rate-limit buckets so a previous test's traffic does
    # not pre-empt the F-003 scope-gate check (rate limiting fires
    # BEFORE the scope check by design — DoS protection precedes
    # functional validation).
    with rpc_app._rate_lock:
        rpc_app._rate_buckets.clear()
    with rpc_app._token_rate_lock:
        rpc_app._token_rate_buckets.clear()
    tc = TestClient(rpc_app.app)
    tc.__enter__()
    yield tc
    tc.__exit__(None, None, None)
    rpc_app.configure("")


def _hdr(extra: dict | None = None) -> dict[str, str]:
    h = {"Authorization": "Bearer scope-token-f003"}
    if extra:
        h.update(extra)
    return h


# ─────────────────────────────────────────────────────────────────────
# Server-side gate
# ─────────────────────────────────────────────────────────────────────


def test_F003_rpc_rejects_missing_scope_header(rpc_env):
    """No X-Caller-Scope -> HTTP 400 with a precise error message."""
    body = {"module": "status_db", "function": "get_all", "args": [], "kwargs": {}}
    r = rpc_env.post("/rpc", headers=_hdr(), json=body)
    assert r.status_code == 400, (
        f"F-003 REGRESSION: /rpc accepted a call with no X-Caller-Scope "
        f"and returned status {r.status_code}. Expected 400."
    )
    detail = r.json().get("detail", "")
    assert "X-Caller-Scope" in detail, (
        f"F-003: error message should name the missing header for the "
        f"caller to fix it. Got: {detail!r}"
    )
    assert "F-003" in detail, "error should reference the audit ID for traceability"


def test_F003_rpc_rejects_invalid_scope_header(rpc_env):
    """Existing partial-fix preserved: bad scope value -> HTTP 400."""
    body = {"module": "status_db", "function": "get_all", "args": [], "kwargs": {}}
    r = rpc_env.post(
        "/rpc",
        headers=_hdr({"X-Caller-Scope": "wrong_workspace"}),
        json=body,
    )
    assert r.status_code == 400
    assert "Invalid scope" in r.json().get("detail", "")


def test_F003_rpc_accepts_valid_scope_header(rpc_env):
    """Sanity: a well-formed call with a valid scope still works."""
    body = {"module": "status_db", "function": "get_all", "args": [], "kwargs": {}}
    r = rpc_env.post(
        "/rpc",
        headers=_hdr({"X-Caller-Scope": "trademarks"}),
        json=body,
    )
    # The dispatch may succeed or fail depending on test DB state, but
    # the F-003 gate should NOT be the failure cause. Anything other
    # than 400-due-to-missing-scope is acceptable here — we just want
    # to prove the gate doesn't trip on a valid header.
    if r.status_code == 400:
        detail = r.json().get("detail", "")
        assert "X-Caller-Scope" not in detail and "Invalid scope" not in detail, (
            f"F-003: valid scope header was rejected: {detail!r}"
        )


# ─────────────────────────────────────────────────────────────────────
# Client-side gate (api_client refuses to send without scope)
# ─────────────────────────────────────────────────────────────────────


def test_F003_api_client_refuses_to_send_when_scope_unavailable(monkeypatch):
    """If app_state.get_active_scope() returns empty, api_client raises
    RPCError instead of silently sending the call to the server.
    """
    from modules import api_client
    from utils import app_state
    from utils.exceptions import RPCError

    # Force get_active_scope to return empty so the fail-closed gate fires.
    monkeypatch.setattr(app_state, "get_active_scope", lambda: "")

    # We don't need a real server — _post_rpc raises BEFORE the snapshot
    # / network call. The api_client must be configured first so that
    # _snapshot() doesn't raise its own "not configured" error.
    api_client._reset_test_state()
    api_client.configure(
        base_url="http://127.0.0.1:1",
        token="t",
        verify=False,
    )

    with pytest.raises(RPCError, match="active scope is empty"):
        api_client._post_rpc(
            payload={"module": "status_db", "function": "get_all",
                     "args": [], "kwargs": {}},
            timeout=5.0,
            qualified="status_db.get_all",
        )

    api_client._reset_test_state()


def test_F003_api_client_refuses_to_send_when_app_state_raises(monkeypatch):
    """If app_state.get_active_scope() RAISES, api_client surfaces RPCError."""
    from modules import api_client
    from utils import app_state
    from utils.exceptions import RPCError

    def _boom():
        raise RuntimeError("simulated app_state failure")
    monkeypatch.setattr(app_state, "get_active_scope", _boom)

    api_client._reset_test_state()
    api_client.configure(
        base_url="http://127.0.0.1:1",
        token="t",
        verify=False,
    )

    with pytest.raises(RPCError, match="could not determine active scope"):
        api_client._post_rpc(
            payload={"module": "status_db", "function": "get_all",
                     "args": [], "kwargs": {}},
            timeout=5.0,
            qualified="status_db.get_all",
        )

    api_client._reset_test_state()
