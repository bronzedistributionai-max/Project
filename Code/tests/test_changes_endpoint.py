"""Step 32 / R3-1 / R4-5: /changes long-poll + change_log tests."""

import threading
import time

import pytest
from fastapi.testclient import TestClient

from server import rpc_app


@pytest.fixture
def changes_env():
    rpc_app.configure("ch-token")
    rpc_app.set_init_error(None)
    # Reset state between tests
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        # F-001 (audit fix): also reset the visibility cursor so a
        # previous test's writes cannot poison _persisted_seq into a
        # state where /changes wakes spuriously on the next test's
        # first call.
        rpc_app._persisted_seq = 0
        rpc_app._change_log.clear()
    with rpc_app._presence_lock:
        rpc_app._editing.clear()
    tc = TestClient(rpc_app.app)
    tc.__enter__()
    yield tc
    tc.__exit__(None, None, None)
    rpc_app.configure("")


def _hdr():
    return {"Authorization": "Bearer ch-token"}


def test_record_change_advances_seq(changes_env):
    seq1 = rpc_app.record_change(kind="case_updated", payload={"id": 1})
    seq2 = rpc_app.record_change(kind="case_updated", payload={"id": 2})
    assert seq2 == seq1 + 1
    assert rpc_app.current_change_seq() == seq2


def test_changes_returns_recent_entries(changes_env):
    rpc_app.record_change(kind="case_added", payload={"id": 1})
    rpc_app.record_change(kind="case_updated", payload={"id": 1})
    r = changes_env.get("/changes?since=0&timeout=0", headers=_hdr())
    assert r.status_code == 200
    body = r.json()
    assert body["seq"] == 2
    assert body["full_resync"] is False
    assert len(body["changes"]) == 2
    assert body["changes"][0]["kind"] == "case_added"


def test_changes_long_poll_wakes_on_write(changes_env):
    """A poller blocked on /changes wakes within ms when a write happens."""
    received: list = []

    def poll():
        r = changes_env.get("/changes?since=0&timeout=2", headers=_hdr())
        received.append(r.json())

    t = threading.Thread(target=poll)
    t.start()
    time.sleep(0.05)  # let the poller block
    rpc_app.record_change(kind="case_added", payload={"id": 99})
    t.join(timeout=3)
    assert received and received[0]["seq"] == 1
    assert received[0]["changes"][0]["payload"] == {"id": 99}


def test_changes_full_resync_when_overrun(changes_env):
    # Simulate a since value that's far behind the cap
    for _ in range(100):
        rpc_app.record_change(kind="case_updated", payload=None)
    cap = rpc_app._CHANGE_LOG_CAP
    r = changes_env.get(
        f"/changes?since=1&timeout=0", headers=_hdr(),
    )
    body = r.json()
    # Within cap → not full resync
    assert body["full_resync"] is False

    # Force a full_resync by setting since beyond cap
    r2 = changes_env.get(
        f"/changes?since={cap + 100}&timeout=0", headers=_hdr(),
    )
    body2 = r2.json()
    # since > current seq → full_resync
    assert body2["full_resync"] is True


def test_changes_requires_auth(changes_env):
    r = changes_env.get("/changes?since=0&timeout=0")
    assert r.status_code == 401


def test_subscribe_change_log_idempotent(changes_env):
    rpc_app.subscribe_change_log()
    rpc_app.subscribe_change_log()  # second call no-op
    assert rpc_app._change_subscribed is True
