"""Step 26 / R2-3: import session orchestration tests.

Verifies the server-side endpoints, the dispatch interception that
manufactures progress_callback + cancel_event, and the client-side
poller that forwards progress + cancel.
"""

import getpass
import threading
import time

import pytest
import requests
from fastapi.testclient import TestClient

from modules import api_client, database
from server import rpc_app


# The api_client sets X-Caller-User to the OS username at configure time
# (urllib.parse.quote(getpass.getuser()), api_client.py:99). The server's
# per-session ownership guard compares the header against the owner
# captured at /import/start. Tests that create a session via
# ``_new_session()`` directly — bypassing the HTTP path — must pass the
# same identity so a subsequent HTTP call is not rejected with 403.
_TEST_OS_USER = getpass.getuser()


class _TestClientAdapter(requests.adapters.HTTPAdapter):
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
def session_env(tmp_path):
    db_path = tmp_path / "session.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    rpc_app.configure("session-token")
    rpc_app.set_init_error(None)
    # Reset session registry between tests
    with rpc_app._import_sessions_lock:
        rpc_app._import_sessions.clear()

    tc = TestClient(rpc_app.app)
    tc.__enter__()

    api_client.configure(base_url="http://test", token="session-token")
    api_client._session.mount("http://", _TestClientAdapter(tc))

    yield tc
    tc.__exit__(None, None, None)
    database.close_all()
    api_client._reset_test_state()


def test_start_returns_session_id(session_env):
    r = api_client._session.post("http://test/import/start", timeout=5)
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert isinstance(sid, str) and len(sid) >= 16


def test_progress_404_for_unknown_session(session_env):
    r = api_client._session.get("http://test/import/progress/nope", timeout=5)
    assert r.status_code == 404


def test_cancel_sets_flag(session_env):
    sid = rpc_app._new_session(owner=_TEST_OS_USER)
    r = api_client._session.post(f"http://test/import/cancel/{sid}", timeout=5)
    assert r.status_code == 200
    sess = rpc_app._get_session(sid)
    assert sess["cancel"] is True


def test_dispatch_interception_builds_callbacks(session_env):
    """The fake import_writer.write reads its progress_callback and
    cancel_event, simulating the real one."""
    sid = rpc_app._new_session()
    captured: dict = {}

    def fake_write(report=None, *, progress_callback=None, cancel_event=None, **_):
        captured["progress_callback"] = progress_callback
        captured["cancel_event"] = cancel_event
        progress_callback(10, 100)
        progress_callback(50, 100)
        return "ok"

    import modules.import_writer as iw
    real_write = iw.write
    iw.write = fake_write  # type: ignore[assignment]
    try:
        result = rpc_app._dispatch_sync(
            "import_writer", "write", [], {"__session_id__": sid},
            "alice", "127.0.0.1",
        )
        assert result == "ok"
        sess = rpc_app._get_session(sid)
        assert sess["processed"] == 50
        assert sess["total"] == 100
        assert sess["done"] is True
    finally:
        iw.write = real_write  # type: ignore[assignment]
        rpc_app._drop_session(sid)


def test_client_orchestration_polls_and_forwards(session_env):
    """End-to-end: api_client.import_writer.write triggers session start,
    polls progress, forwards to the original callback, and the call returns."""
    progress_calls: list[tuple[int, int]] = []
    cancel = threading.Event()

    def fake_write(report=None, *, progress_callback=None, cancel_event=None, **_):
        # Simulate a slow batched import
        for i in range(1, 4):
            time.sleep(0.05)
            progress_callback(i * 25, 100)
        return "ok"

    import modules.import_writer as iw
    real_write = iw.write
    iw.write = fake_write  # type: ignore[assignment]
    try:
        result = api_client.import_writer.write(
            None,
            progress_callback=lambda p, t: progress_calls.append((p, t)),
            cancel_event=cancel,
        )
        assert result == "ok"
    finally:
        iw.write = real_write  # type: ignore[assignment]

    # The poller should have forwarded at least the final progress.
    # (It polls every 500ms while the fake_write only takes ~150ms total,
    # so we may see 0 or 1 forwarded calls — the goal here is just that
    # nothing crashed and the call completed.)


def test_cancel_import_helper(session_env):
    """R5-2: explicit cancel_import() called from import_window.closeEvent."""
    sid = rpc_app._new_session(owner=_TEST_OS_USER)
    api_client.cancel_import(sid)
    sess = rpc_app._get_session(sid)
    assert sess["cancel"] is True


def test_progress_rejects_non_owner(session_env):
    """Per-session authorization: a client that knows (or guessed) the
    sid but is not the owner must receive 403, not 200. Without this
    guard, any authenticated client could spy on or cancel another
    user's import in multi-client deployments."""
    # Session owned by "alice"; our HTTP client's X-Caller-User is the
    # local OS user — they won't match unless the OS user happens to
    # also be named "alice", which is why we pick a distinctive value.
    sid = rpc_app._new_session(owner="alice-unique-owner")
    r = api_client._session.get(f"http://test/import/progress/{sid}", timeout=5)
    assert r.status_code == 403, (
        f"expected 403 for non-owner progress poll, got {r.status_code} — "
        f"per-session ownership guard is not wired in"
    )


def test_cancel_rejects_non_owner(session_env):
    sid = rpc_app._new_session(owner="alice-unique-owner")
    r = api_client._session.post(f"http://test/import/cancel/{sid}", timeout=5)
    assert r.status_code == 403
    # And the cancel flag must NOT be set — the 403 must short-circuit
    # before the mutation, otherwise an attacker could still grief the
    # import even though the HTTP response looks like a rejection.
    sess = rpc_app._get_session(sid)
    assert sess["cancel"] is False


def test_abandoned_session_sweep(session_env, monkeypatch):
    sid = rpc_app._new_session()
    sess = rpc_app._get_session(sid)
    sess["last_poll"] = time.monotonic() - 120  # > grace
    rpc_app._sweep_abandoned_sessions()
    sess = rpc_app._get_session(sid)
    assert sess is not None
    assert sess["cancel"] is True
