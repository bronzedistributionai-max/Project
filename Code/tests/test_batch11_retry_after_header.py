"""Batch 11 — Server advertises Retry-After on every 429 response.

Before batch 11 the server returned HTTP 429 with no Retry-After
header. The client at ``modules/api_client.py`` already honours
Retry-After via ``max(scheduled_backoff, server_ra)`` — the read was
defensive dead code because the server never sent the header. Batch 11
wires a helper ``_retry_after_seconds(rps)`` into all three 429 emit
sites so cooperative clients back off for at least the refill interval
of the exhausted bucket.
"""

from __future__ import annotations

import inspect

import pytest
from fastapi.testclient import TestClient

from modules import database
from server import rpc_app
from utils import rpc_types


@pytest.fixture
def client(tmp_path):
    db_path = tmp_path / "retry_after.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)

    rpc_app.configure("test-token")
    rpc_app.set_init_error(None)
    # Reset the module-level buckets so prior tests don't contaminate
    # our per-IP / per-token budgets.
    rpc_app._rate_buckets.clear()
    rpc_app._token_rate_buckets.clear()
    with TestClient(rpc_app.app) as c:
        yield c
    database.close_all()
    rpc_app.configure("")


# ── 11.1 — Helper shape + clamp ───────────────────────────────────────
def test_retry_after_helper_clamps_to_minimum_one_second():
    f = rpc_app._retry_after_seconds
    assert f(50.0) == 1       # 50 rps → 0.02s → ceil + clamp = 1
    assert f(25.0) == 1       # 25 rps → 0.04s → ceil + clamp = 1
    assert f(0.5) == 2        # 0.5 rps → 2s → ceil = 2
    assert f(0.0) == 1        # degenerate → still minimum 1
    assert f(-1.0) == 1       # invalid → still minimum 1


# ── 11.2 — Per-IP 429 includes Retry-After ────────────────────────────
def test_per_ip_429_carries_retry_after_header(client, monkeypatch):
    """Force the per-IP bucket to empty so the middleware returns 429
    and assert the header is present and parseable."""
    # Drain the per-IP bucket: one entry tuple of (tokens=0, last_ts=now)
    import time as _time
    rpc_app._rate_buckets["testclient"] = (0.0, _time.monotonic())

    # Monkey-patch refill to zero so the bucket stays empty for the
    # duration of the one request we care about.
    original_rps = rpc_app._RATE_LIMIT_RPS
    monkeypatch.setattr(rpc_app, '_RATE_LIMIT_RPS', 0.001)

    r = client.get("/health", headers={"Authorization": "Bearer test-token"})

    # Restore rps immediately — not strictly required but defensive.
    monkeypatch.setattr(rpc_app, '_RATE_LIMIT_RPS', original_rps)

    assert r.status_code == 429
    assert 'Retry-After' in r.headers, (
        'per-IP 429 response must carry Retry-After — batch-11 regressed.'
    )
    # Must parse cleanly as an integer and be >= 1 (RFC 7231).
    ra = int(r.headers['Retry-After'])
    assert ra >= 1


# ── 11.3 — Per-token 429 includes Retry-After ─────────────────────────
def test_per_token_429_carries_retry_after_header(client, monkeypatch):
    """Drain the per-token bucket so /rpc returns 429 for the post-auth
    bucket check (line 723-737)."""
    import time as _time
    import hmac as _hmac

    # Compute the internal hash key the server uses for this token.
    token = "test-token"
    tkey = _hmac.new(
        rpc_app._token_hash_key, token.encode('utf-8'), 'sha256'
    ).hexdigest()[:16]
    rpc_app._token_rate_buckets[tkey] = (0.0, _time.monotonic())
    monkeypatch.setattr(rpc_app, '_RATE_LIMIT_PER_TOKEN_RPS', 0.001)

    payload = rpc_types.dumps({
        "function": "status_db.get_all", "args": [], "kwargs": {},
    })
    r = client.post(
        "/rpc",
        content=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Caller-User": "alice",
        },
    )

    assert r.status_code == 429
    assert 'Retry-After' in r.headers, (
        'per-token 429 response must carry Retry-After — batch-11 regressed.'
    )
    assert int(r.headers['Retry-After']) >= 1


# ── 11.4 — Source guard: every 429 emit site wires the header ─────────
def test_every_429_site_wires_retry_after():
    src = inspect.getsource(rpc_app)
    # The file has exactly three 429 emit sites today:
    #   _enforce_rate_limit (HTTPException)
    #   _rate_limit_middleware (JSONResponse)
    #   /rpc inline post-auth token check (HTTPException)
    # Each must include Retry-After wiring — count occurrences of the
    # helper invocation to guard against future sites missing it.
    ra_wirings = src.count('_retry_after_seconds(')
    # 1 definition + 3 call sites = 4 occurrences.
    assert ra_wirings >= 4, (
        f'expected >=4 references to _retry_after_seconds (1 def + 3 call '
        f'sites), found {ra_wirings} — a 429 emit site probably forgot the '
        f'header.'
    )
