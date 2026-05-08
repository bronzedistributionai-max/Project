"""Step 33 / R3-2: presence beacon endpoint tests."""

import time

import pytest
from fastapi.testclient import TestClient

from server import rpc_app


@pytest.fixture
def env():
    rpc_app.configure("p-token")
    rpc_app.set_init_error(None)
    with rpc_app._presence_lock:
        rpc_app._editing.clear()
    tc = TestClient(rpc_app.app)
    tc.__enter__()
    yield tc
    tc.__exit__(None, None, None)
    rpc_app.configure("")


def _hdr(user="alice"):
    return {"Authorization": "Bearer p-token", "X-Caller-User": user}


def test_post_then_get_returns_editor(env):
    r = env.post(
        "/presence/edit",
        json={"case_id": 5, "scope": "trademarks"},
        headers=_hdr("alice"),
    )
    assert r.status_code == 200
    g = env.get("/presence/edit/trademarks/5", headers=_hdr("bob"))
    assert g.status_code == 200
    assert g.json()["editor"] == "alice"


def test_get_unknown_returns_none(env):
    r = env.get("/presence/edit/trademarks/999", headers=_hdr())
    assert r.json()["editor"] is None


def test_cleared_removes_entry(env):
    env.post("/presence/edit", json={"case_id": 5, "scope": "trademarks"}, headers=_hdr("alice"))
    env.post(
        "/presence/edit",
        json={"case_id": 5, "scope": "trademarks", "cleared": True},
        headers=_hdr("alice"),
    )
    g = env.get("/presence/edit/trademarks/5", headers=_hdr())
    assert g.json()["editor"] is None


def test_ttl_expiry_via_sweep(env):
    env.post("/presence/edit", json={"case_id": 7, "scope": "trademarks"}, headers=_hdr("alice"))
    # Backdate the timestamp
    with rpc_app._presence_lock:
        user, _ts = rpc_app._editing[("trademarks", 7)]
        rpc_app._editing[("trademarks", 7)] = (user, time.monotonic() - 120)
    # GET triggers _sweep_presence
    g = env.get("/presence/edit/trademarks/7", headers=_hdr())
    assert g.json()["editor"] is None


def test_missing_case_id_returns_400(env):
    r = env.post("/presence/edit", json={"scope": "trademarks"}, headers=_hdr())
    assert r.status_code == 400
