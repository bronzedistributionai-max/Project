"""tests/test_rpc_F24_allowlist_before_idem.py
============================================================================
F-24 (2026-04-19) — `_check_caller_allowlist` MUST run BEFORE the idem
cache lookup in `/rpc`.

Pre-fix order:
  auth → rate-limit → init-error → body-parse → idem lookup →
  caller_user extract → allowlist check → dispatch

Result: a caller with a valid bearer token but an X-Caller-User that
is NOT in `allowed_caller_users` could send a known idempotency key
and observe a CACHED RESPONSE belonging to an allowlisted caller
sharing the same token namespace. Per-token HMAC (SRV-02) caps the
blast radius (only same-token neighbours), but it remains a
least-privilege violation: rejected callers must not observe ANY side
channel from the cache, including the timing of a hit.

Post-fix order:
  auth → rate-limit → init-error → body-parse → caller_user extract →
  allowlist check → idem lookup → dispatch

Invariants this file pins down:
  1. Cache-hit scenario WITH allowlist enforcement: rejected caller
     gets 403 even when an entry with the same (token, key) exists.
  2. Cache-hit scenario WITH allowlist enforcement: allowlisted
     caller still observes the cached response.
  3. No allowlist (legacy mode): cache hit works as before for any
     X-Caller-User.
  4. Rejected caller cannot mutate the cache (even if it would have
     been a cache miss). Verified by checking the cache stays empty
     after a 403.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server import rpc_app


# ────────────────────────────────────────────────────────────────────────
# Fixtures
# ────────────────────────────────────────────────────────────────────────
@pytest.fixture
def isolated_rpc(tmp_path, monkeypatch):
    """Configure rpc_app with a fresh DB, clear globals, install allowlist."""
    from modules import database
    db_path = tmp_path / 'rpc_F24.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)

    rpc_app.configure('F24-token')
    rpc_app.set_init_error(None)

    # Clear all in-memory state.
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()
    with rpc_app._import_sessions_lock:
        rpc_app._import_sessions.clear()
    rpc_app._global_import_active.clear()
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()

    yield rpc_app

    rpc_app.configure('')
    with rpc_app._caller_allowlist_lock:
        rpc_app._caller_allowlist = None
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()
    database.close_all()


def _set_allowlist(rpc, users: list[str] | None) -> None:
    with rpc._caller_allowlist_lock:
        if users is None:
            rpc._caller_allowlist = None
        else:
            rpc._caller_allowlist = frozenset(u.strip().lower() for u in users)


def _seed_idem_cache(rpc, *, raw_key: str, token: str, payload: dict) -> str:
    """Pre-populate the idem cache with a synthetic entry for raw_key+token.

    The cache stores ``(expires_at, payload)`` tuples. ``expires_at`` is
    a ``time.monotonic()`` timestamp; ``_idem_lookup`` pops any entry
    whose ``expires_at < now``. Earlier versions of this helper stored
    ``(time.monotonic(), payload)`` — i.e. an expiration equal to
    "now-at-seed-time" which is ALWAYS less than "now-at-lookup-time"
    by the time the FastAPI handler reaches the lookup. The entry was
    immediately popped, the cache was empty, and the test passed only
    by accidental side effects of test ordering. Discovered via the
    pytest-randomly stability proof on 2026-04-19.

    Pinning the expiration FAR INTO THE FUTURE (1 hour ahead) ensures
    the entry survives every realistic test-runner gap.
    """
    namespaced = rpc._idem_namespaced_key(raw_key, f'Bearer {token}')
    with rpc._idem_lock:
        rpc._idem_cache[namespaced] = (rpc.time.monotonic() + 3600.0, payload)
    return namespaced


# ────────────────────────────────────────────────────────────────────────
# F-24 ROOT SCENARIOS
# ────────────────────────────────────────────────────────────────────────
def test_F24_rejected_caller_does_not_observe_cache_hit(isolated_rpc):
    """The exact F-24 scenario.

    Setup:
      - Token T is valid.
      - Allowlist = ['alice'].
      - alice has previously made an RPC and the response is cached
        under (T, raw_key='reused-key-123').
      - mallory uses the same token T (shared bearer) but is NOT on
        the allowlist.

    Pre-fix: mallory's request with X-Idempotency-Key: reused-key-123
             would hit the idem cache and return alice's cached
             response — leaking it to a non-allowlisted caller.

    Post-fix: mallory's request hits the allowlist check FIRST and
              gets 403 before the idem cache is consulted.
    """
    rpc = isolated_rpc
    _set_allowlist(rpc, ['alice'])
    cached_payload = {'result': 'alices-secret-data'}
    _seed_idem_cache(
        rpc,
        raw_key='reused-key-123',
        token='F24-token',
        payload=cached_payload,
    )

    with TestClient(rpc.app) as client:
        r = client.post(
            '/rpc',
            content=json.dumps({
                'module': 'cases_db',
                'function': 'get_filtered',
                'args': [],
                'kwargs': {},
            }),
            headers={
                'Authorization': 'Bearer F24-token',
                'X-Caller-User': 'mallory',
                'X-Idempotency-Key': 'reused-key-123',
            },
        )

    assert r.status_code == 403, (
        f'F-24: non-allowlisted caller observed status {r.status_code} '
        f'(expected 403). Body: {r.text[:200]}'
    )
    # Make sure the response did NOT leak the cached payload.
    assert 'alices-secret-data' not in r.text, (
        'F-24: cached response leaked to rejected caller'
    )
    detail = r.json().get('detail', '')
    assert 'allowed_caller_users' in detail, (
        'F-24: 403 should reference the allowlist mechanism, not '
        'pretend to be a different error'
    )


def test_F24_allowlisted_caller_still_observes_cache_hit(isolated_rpc):
    """Backwards-compat: moving the allowlist check earlier must not
    break the cache hit path for legitimate callers."""
    rpc = isolated_rpc
    _set_allowlist(rpc, ['alice'])
    cached_payload = {'result': 'alices-data'}
    _seed_idem_cache(
        rpc,
        raw_key='alice-key-456',
        token='F24-token',
        payload=cached_payload,
    )

    with TestClient(rpc.app) as client:
        r = client.post(
            '/rpc',
            content=json.dumps({
                'module': 'cases_db',
                'function': 'get_filtered',
                'args': [],
                'kwargs': {},
            }),
            headers={
                'Authorization': 'Bearer F24-token',
                'X-Caller-User': 'alice',
                'X-Idempotency-Key': 'alice-key-456',
            },
        )

    assert r.status_code == 200, (
        f'F-24 regression: allowlisted caller did not get cache hit '
        f'(status={r.status_code}, body={r.text[:200]})'
    )
    body = r.json()
    assert body == cached_payload, (
        f'F-24 regression: cached response not returned exactly '
        f'(got {body})'
    )


def test_F24_legacy_mode_no_allowlist_cache_hit_works_for_anyone(isolated_rpc):
    """When `allowed_caller_users` is empty / missing, allowlist is
    disabled and ANY caller may hit the cache as before."""
    rpc = isolated_rpc
    _set_allowlist(rpc, None)  # feature disabled
    cached_payload = {'result': 'shared-cache-data'}
    _seed_idem_cache(
        rpc,
        raw_key='legacy-key-789',
        token='F24-token',
        payload=cached_payload,
    )

    with TestClient(rpc.app) as client:
        r = client.post(
            '/rpc',
            content=json.dumps({
                'module': 'cases_db',
                'function': 'get_filtered',
                'args': [],
                'kwargs': {},
            }),
            headers={
                'Authorization': 'Bearer F24-token',
                'X-Caller-User': 'random-user',
                'X-Idempotency-Key': 'legacy-key-789',
            },
        )

    assert r.status_code == 200, (
        f'legacy-mode regression: cache hit failed (status={r.status_code})'
    )
    assert r.json() == cached_payload


def test_F24_rejected_caller_does_not_mutate_cache(isolated_rpc):
    """A 403'd request must not insert anything into the idem cache.

    Even on a cache miss, a rejected caller could otherwise warm the
    cache for the next caller. Since the allowlist check now precedes
    the cache code path entirely, the cache stays empty.
    """
    rpc = isolated_rpc
    _set_allowlist(rpc, ['alice'])

    with rpc._idem_lock:
        before = len(rpc._idem_cache)
    assert before == 0

    with TestClient(rpc.app) as client:
        r = client.post(
            '/rpc',
            content=json.dumps({
                'module': 'cases_db',
                'function': 'get_filtered',
                'args': [],
                'kwargs': {},
            }),
            headers={
                'Authorization': 'Bearer F24-token',
                'X-Caller-User': 'mallory',
                'X-Idempotency-Key': 'fresh-key-xyz',
            },
        )

    assert r.status_code == 403
    with rpc._idem_lock:
        after = len(rpc._idem_cache)
    assert after == before, (
        f'F-24: rejected caller mutated idem cache ({before} -> {after})'
    )
