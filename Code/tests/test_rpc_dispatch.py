"""Steps 6/8/9: end-to-end RPC dispatch via FastAPI TestClient.

Covers:
    - /health returning version
    - /rpc auth (bearer token)
    - successful read dispatch (status_db.get_all)
    - write dispatch acquires write_lock
    - exception transport round-trip
    - module whitelist enforcement
    - private function rejection
"""

import threading

import pytest
from fastapi.testclient import TestClient

from modules import database, status_db
from server import rpc_app
from utils import rpc_types, write_lock as wl


@pytest.fixture
def client(tmp_path):
    db_path = tmp_path / "rpc_test.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)

    rpc_app.configure("test-token")
    rpc_app.set_init_error(None)
    with TestClient(rpc_app.app) as c:
        yield c
    database.close_all()
    rpc_app.configure("")


def _post(client, payload, *, token="test-token", user="alice", scope="trademarks"):
    """F-003 (audit fix): every test now sends X-Caller-Scope by default
    so /rpc's mandatory-scope-header gate is satisfied. Tests that need
    to exercise the missing-scope code path explicitly pass scope=None."""
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    headers["X-Caller-User"] = user
    if scope is not None:
        headers["X-Caller-Scope"] = scope
    return client.post(
        "/rpc",
        content=rpc_types.dumps(payload),
        headers={**headers, "Content-Type": "application/json"},
    )


# ── /health (F-010: now requires auth) ───────────────────────────────────
_AUTH = {"Authorization": "Bearer test-token"}


def test_health_returns_version_and_ok(client):
    r = client.get("/health", headers=_AUTH)
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ok"
    assert "version" in j
    assert "uptime_seconds" in j


def test_health_reports_init_error(client):
    rpc_app.set_init_error("disk full")
    try:
        r = client.get("/health", headers=_AUTH)
        j = r.json()
        assert j["status"] == "error"
        assert j["reason"] == "disk full"
    finally:
        rpc_app.set_init_error(None)


# ── Auth ────────────────────────────────────────────────────────────────
def test_rpc_requires_token(client):
    r = _post(client, {"module": "status_db", "function": "get_all"}, token=None)
    assert r.status_code == 401


def test_rpc_rejects_wrong_token(client):
    r = _post(client, {"module": "status_db", "function": "get_all"}, token="bad")
    assert r.status_code == 401


# ── Whitelist ───────────────────────────────────────────────────────────
def test_rpc_rejects_unknown_module(client):
    r = _post(client, {"module": "os", "function": "system"})
    assert r.status_code == 403


def test_rpc_rejects_private_function(client):
    r = _post(client, {"module": "cases_db", "function": "_resolve_scope"})
    body = rpc_types.loads(r.text)
    assert "error" in body


# ── Argument-count bounds (defence-in-depth vs. memory amplification) ───
def test_rpc_rejects_oversized_args(client):
    """A well-formed JSON body under the 64 MB cap can still carry
    millions of primitives that inflate on ``json.loads``. The edge
    check must reject the shape before dispatch."""
    over_cap = rpc_app._MAX_RPC_ARGS + 1
    r = _post(
        client,
        {
            "module": "status_db",
            "function": "get_all",
            "args": [0] * over_cap,
        },
    )
    assert r.status_code == 400
    assert "positional" in r.json().get("detail", "").lower()


def test_rpc_rejects_oversized_kwargs(client):
    over_cap = rpc_app._MAX_RPC_KWARGS + 1
    r = _post(
        client,
        {
            "module": "status_db",
            "function": "get_all",
            "kwargs": {f"k{i}": 0 for i in range(over_cap)},
        },
    )
    assert r.status_code == 400
    assert "keyword" in r.json().get("detail", "").lower()


# ── Server-side limit clamp on paginated reads (DoS defence) ────────────
def test_rpc_clamps_unbounded_limit_on_paginated_read(client, monkeypatch):
    """A malicious client sending ``limit=None`` or ``limit=10**9`` on
    ``cases_db.get_filtered`` would otherwise make the server materialise
    every row into memory. The dispatcher must clamp to
    ``_RPC_HARD_LIMIT_CAP`` before the handler runs, regardless of what
    the client requested. This test intercepts the handler to verify the
    kwargs were clamped — it doesn't need a full DB fixture."""
    captured: dict = {}

    def _fake_get_filtered(*args, **kwargs):
        captured['args'] = args
        captured['kwargs'] = dict(kwargs)
        return []

    from modules import cases_db
    monkeypatch.setattr(cases_db, 'get_filtered', _fake_get_filtered)

    r = _post(
        client,
        {
            "module": "cases_db",
            "function": "get_filtered",
            "kwargs": {"filters": {}, "limit": 10**9},
        },
    )
    assert r.status_code == 200, r.text
    assert captured['kwargs'].get('limit') == rpc_app._RPC_HARD_LIMIT_CAP, (
        f'limit was not clamped: {captured["kwargs"]}'
    )


def test_rpc_clamps_missing_limit_on_paginated_read(client, monkeypatch):
    """``limit`` omitted / None on a paginated read must also be clamped
    — without this the handler interprets absence as 'unbounded' and
    returns every row in the DB."""
    captured: dict = {}

    def _fake_get_all_with_status(*args, **kwargs):
        captured['kwargs'] = dict(kwargs)
        return []

    from modules import cases_db
    monkeypatch.setattr(
        cases_db, 'get_all_with_status', _fake_get_all_with_status,
    )

    r = _post(
        client,
        {
            "module": "cases_db",
            "function": "get_all_with_status",
            "kwargs": {},  # no ``limit`` at all
        },
    )
    assert r.status_code == 200, r.text
    assert captured['kwargs'].get('limit') == rpc_app._RPC_HARD_LIMIT_CAP


def _post_with_headers(client, payload, extra_headers: dict, *, token="test-token"):
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Caller-User": "alice",
        # F-003 (audit fix): every /rpc call now requires X-Caller-Scope.
        # Tests that need to override either supply their own scope in
        # extra_headers (overrides this default via dict.update below)
        # or omit by setting it to None in extra_headers.
        "X-Caller-Scope": "trademarks",
        "Content-Type": "application/json",
    }
    headers.update(extra_headers)
    # Allow callers to remove the scope header by passing
    # {"X-Caller-Scope": None} in extra_headers.
    headers = {k: v for k, v in headers.items() if v is not None}
    return client.post(
        "/rpc",
        content=rpc_types.dumps(payload),
        headers=headers,
    )


# ── Idempotency cache (H7) ──────────────────────────────────────────────
def test_rpc_idempotency_key_returns_cached_response_without_re_executing(
    client, monkeypatch,
):
    """The core idempotency contract: a retry with the same
    ``X-Idempotency-Key`` must NOT re-enter the handler — the second
    request returns the first response verbatim. Without this, a
    client retrying ``create_case`` after a lost HTTP response creates
    a duplicate case."""
    # Reset the cache between tests so prior keys don't contaminate.
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()
    call_count = [0]

    def _fake_create_case(*args, **kwargs):
        call_count[0] += 1
        # Return a different value each call so we can tell if the
        # cache actually short-circuited (same value = cache hit).
        return {"id": 42 + call_count[0], "ok": True}

    # Pick an arbitrary write function from the whitelist to patch.
    from modules import status_db
    monkeypatch.setattr(status_db, 'add', _fake_create_case, raising=False)

    key = "test-idem-key-abc123"
    r1 = _post_with_headers(
        client,
        {"module": "status_db", "function": "add",
         "args": [], "kwargs": {"name": "X"}},
        {"X-Idempotency-Key": key},
    )
    r2 = _post_with_headers(
        client,
        {"module": "status_db", "function": "add",
         "args": [], "kwargs": {"name": "X"}},
        {"X-Idempotency-Key": key},
    )
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text
    # Handler must have run EXACTLY once — second request served from cache.
    assert call_count[0] == 1, (
        f"handler executed {call_count[0]} times — idempotency cache "
        f"did not short-circuit the retry"
    )
    # Both bodies must be byte-identical (same cached response).
    assert r1.content == r2.content, (
        "cached response differs from original — cache returned stale "
        "or mutated data"
    )


def test_rpc_different_idempotency_keys_run_independently(
    client, monkeypatch,
):
    """Cache must be keyed by the header value — two different keys
    produce two independent executions. Without this, every caller
    would share a single cache slot and see each other's responses."""
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()
    call_count = [0]

    def _fake(*_a, **_k):
        call_count[0] += 1
        return call_count[0]

    from modules import status_db
    monkeypatch.setattr(status_db, 'add', _fake, raising=False)

    _post_with_headers(
        client,
        {"module": "status_db", "function": "add", "kwargs": {"name": "A"}},
        {"X-Idempotency-Key": "key-one"},
    )
    _post_with_headers(
        client,
        {"module": "status_db", "function": "add", "kwargs": {"name": "B"}},
        {"X-Idempotency-Key": "key-two"},
    )
    assert call_count[0] == 2, (
        f"expected 2 independent executions for 2 keys, got {call_count[0]}"
    )


def test_rpc_rejects_malformed_idempotency_key_silently(client, monkeypatch):
    """A client typo (whitespace, NUL bytes, oversized value) in the
    header must not block the request — we ignore the bad key and
    process normally so the user never sees an error for a malformed
    header they didn't intentionally set."""
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()

    def _fake(*_a, **_k):
        return {"ok": True}

    from modules import status_db
    monkeypatch.setattr(status_db, 'add', _fake, raising=False)

    # Control characters should be treated as "no key".
    r = _post_with_headers(
        client,
        {"module": "status_db", "function": "add", "kwargs": {"name": "X"}},
        {"X-Idempotency-Key": "has spaces"},
    )
    assert r.status_code == 200, r.text
    # Key must not have been cached (spaces → invalid).
    with rpc_app._idem_lock:
        assert "has spaces" not in rpc_app._idem_cache


def test_rpc_idempotency_cache_isolates_mutations():
    """Third-eye audit: the cache must return an independent copy of
    the stored response, not the same object. Without deepcopy, a
    downstream mutation of the returned dict (any decorator, middleware,
    logger, or future refactor that post-processes responses) would
    silently poison every subsequent retry that reuses the key for
    the rest of the hour-long TTL."""
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()
    original = {"result": {"rows": [{"id": 1}, {"id": 2}]}}
    rpc_app._idem_store("iso-key", original)

    # Mutate the caller's dict AFTER storing — the cache must be immune.
    original["result"]["rows"].append({"id": 99})
    original["result"]["rows"][0]["id"] = "tampered"

    first = rpc_app._idem_lookup("iso-key")
    assert first is not None
    # The cached snapshot must reflect the state at store time, NOT
    # the post-store mutation.
    assert first["result"]["rows"] == [{"id": 1}, {"id": 2}], (
        f"cache leaked caller's post-store mutation: {first}"
    )

    # Mutate the lookup result — a second lookup must still be clean.
    first["result"]["rows"].append({"id": "trash"})
    second = rpc_app._idem_lookup("iso-key")
    assert second is not None
    assert second["result"]["rows"] == [{"id": 1}, {"id": 2}], (
        f"cache leaked post-lookup mutation: {second}"
    )
    # The two lookups must be DIFFERENT objects (not the same reference).
    assert first is not second, (
        "lookup returned the same object twice — retries would cross-"
        "pollute if any downstream mutated the result"
    )


def test_rpc_idempotency_cache_evicts_when_full():
    """Cache is bounded at ``_IDEM_CACHE_MAX`` entries with LRU
    eviction. An unbounded cache would grow without bound on a busy
    server and eventually OOM. We verify eviction by overflowing the
    cache with more keys than the max and checking the oldest entry
    is dropped."""
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()
    # Temporarily shrink the cap so we don't have to insert 1000
    # entries; restore after.
    original_cap = rpc_app._IDEM_CACHE_MAX
    try:
        rpc_app._IDEM_CACHE_MAX = 3
        rpc_app._idem_store("k1", {"r": 1})
        rpc_app._idem_store("k2", {"r": 2})
        rpc_app._idem_store("k3", {"r": 3})
        rpc_app._idem_store("k4", {"r": 4})  # forces eviction of k1
        assert rpc_app._idem_lookup("k1") is None, "LRU did not evict oldest"
        assert rpc_app._idem_lookup("k4") == {"r": 4}
    finally:
        rpc_app._IDEM_CACHE_MAX = original_cap
        with rpc_app._idem_lock:
            rpc_app._idem_cache.clear()


# ── error.md #33 (H2) — per-client tokens ──────────────────────────────
def test_configure_accepts_list_of_per_client_tokens(client):
    """H2 core contract: ``configure`` accepts a list of
    ``{id, token}`` entries in addition to the legacy single token.
    Every listed token must authenticate the same way the single
    token did, and the legacy token keeps working as id='legacy'."""
    per_client = [
        {"id": "alice_pc", "token": "A" * 32, "label": "Alice's laptop"},
        {"id": "bob_pc", "token": "B" * 32, "label": "Bob's desktop"},
    ]
    rpc_app.configure("test-token", additional_tokens=per_client)
    try:
        # Legacy token still works.
        r = client.get("/health", headers={"Authorization": "Bearer test-token"})
        assert r.status_code == 200
        # Alice's token works.
        r = client.get("/health", headers={"Authorization": f"Bearer {'A' * 32}"})
        assert r.status_code == 200
        # Bob's token works.
        r = client.get("/health", headers={"Authorization": f"Bearer {'B' * 32}"})
        assert r.status_code == 200
        # A random bearer is rejected.
        r = client.get("/health", headers={"Authorization": "Bearer nope"})
        assert r.status_code == 401
    finally:
        rpc_app.configure("test-token")  # restore single-token state


def test_configure_drops_malformed_token_entries(client):
    """A malformed entry (missing id, missing token, non-dict) must be
    skipped with a WARNING rather than crashing the server. Operators
    editing JSON by hand MUST NOT be able to take the whole server
    offline via a typo."""
    rpc_app.configure(
        "test-token",
        additional_tokens=[
            {"id": "good", "token": "G" * 32},
            {"id": "no_token"},          # missing token — drop
            {"token": "X" * 32},          # missing id — drop
            "not-a-dict",                 # wrong type — drop
            {"id": "", "token": "Y" * 32},  # empty id — drop
        ],
    )
    try:
        # Good entry works.
        r = client.get("/health", headers={"Authorization": f"Bearer {'G' * 32}"})
        assert r.status_code == 200
        # Dropped entries cannot authenticate.
        r = client.get("/health", headers={"Authorization": f"Bearer {'X' * 32}"})
        assert r.status_code == 401
        r = client.get("/health", headers={"Authorization": f"Bearer {'Y' * 32}"})
        assert r.status_code == 401
    finally:
        rpc_app.configure("test-token")


def test_configure_empty_registry_surfaces_503(client):
    """With neither a legacy token nor a ``tokens`` list, every RPC
    must be rejected — never fall back to "auth disabled". This
    prevents a deleted-by-accident config from silently opening the
    server.

    VALIDATION UPDATE (2026-04-17): SRV-11 fix changed the status code
    from 503 "Server token not configured" to 401 "Invalid token".
    Rationale: 503 with that detail was an unauthenticated
    fingerprinting vector (Shodan scans learned the service was
    misconfigured). 401 generic provides the same refusal without
    leaking config state. The test name is kept for git-blame
    continuity; the intent ("refuses every RPC on empty registry")
    is verified by the 401-vs-success check.
    """
    rpc_app.configure("", additional_tokens=[])
    try:
        r = client.post(
            "/rpc",
            content=rpc_types.dumps({"module": "status_db", "function": "get_all"}),
            headers={
                "Authorization": "Bearer anything",
                "Content-Type": "application/json",
            },
        )
        assert r.status_code == 401  # SRV-11: generic 401, not config-leaking 503
    finally:
        rpc_app.configure("test-token")


def test_caller_allowlist_disabled_by_default(client):
    """error.md #25: an empty / missing ``allowed_caller_users`` must
    leave the allowlist disabled so legacy deployments are not broken.
    Every X-Caller-User is accepted, exactly as before."""
    # Ensure disabled state.
    with rpc_app._caller_allowlist_lock:
        rpc_app._caller_allowlist = None
    r = _post_with_headers(
        client,
        {"module": "status_db", "function": "get_all"},
        {"X-Caller-User": "some_random_user"},
    )
    assert r.status_code == 200


def test_caller_allowlist_rejects_missing_username(client):
    """When the allowlist is active, a caller whose sanitised
    X-Caller-User is not in the list must get 403 — not 200 and not
    the "server error" sanitised envelope. The reject must happen
    BEFORE dispatch, so the handler never runs for an unauthorised
    attribution."""
    with rpc_app._caller_allowlist_lock:
        rpc_app._caller_allowlist = frozenset({"alice", "bob"})
    try:
        r = _post_with_headers(
            client,
            {"module": "status_db", "function": "get_all"},
            {"X-Caller-User": "eve-the-attacker"},
        )
        assert r.status_code == 403, r.text
        assert "allowed_caller_users" in r.json().get("detail", "").lower() \
            or "allowed" in r.json().get("detail", "").lower()
    finally:
        with rpc_app._caller_allowlist_lock:
            rpc_app._caller_allowlist = None


def test_caller_allowlist_accepts_case_insensitive_match(client):
    """Windows usernames are case-insensitive — the allowlist must
    match that behaviour so operators don't have to enumerate every
    casing variant. ``alice``, ``Alice``, ``ALICE`` must all resolve
    to the same allow decision."""
    with rpc_app._caller_allowlist_lock:
        rpc_app._caller_allowlist = frozenset({"alice"})
    try:
        for casing in ("alice", "Alice", "ALICE", "  alice  "):
            r = _post_with_headers(
                client,
                {"module": "status_db", "function": "get_all"},
                {"X-Caller-User": casing},
            )
            assert r.status_code == 200, (
                f"casing {casing!r} was rejected (status {r.status_code}) — "
                f"allowlist check is case-sensitive"
            )
    finally:
        with rpc_app._caller_allowlist_lock:
            rpc_app._caller_allowlist = None


def test_load_caller_allowlist_respects_empty_list(monkeypatch):
    """Config integration: an explicit empty list disables the feature
    (equivalent to missing). Any non-empty list enables it. Garbage
    entries (non-strings, empty strings) are ignored rather than
    crashing startup."""
    from utils import app_config

    # Empty list → disabled.
    monkeypatch.setattr(
        app_config, "get", lambda key, default=None:
            [] if key == "allowed_caller_users" else default,
    )
    rpc_app._load_caller_allowlist()
    assert rpc_app._caller_allowlist is None

    # Non-empty list → enabled, normalised to lowercase.
    monkeypatch.setattr(
        app_config, "get", lambda key, default=None:
            ["Alice", "Bob"] if key == "allowed_caller_users" else default,
    )
    rpc_app._load_caller_allowlist()
    assert rpc_app._caller_allowlist == frozenset({"alice", "bob"})

    # Garbage → filtered out, None if nothing survives.
    monkeypatch.setattr(
        app_config, "get", lambda key, default=None:
            [None, "", 42, "  "] if key == "allowed_caller_users" else default,
    )
    rpc_app._load_caller_allowlist()
    assert rpc_app._caller_allowlist is None

    # Cleanup — restore disabled state for following tests.
    rpc_app._caller_allowlist = None


def test_daily_reset_ok_is_tracked_in_change_log():
    """Third-eye audit: the midnight ``atomic_reset_notified`` UPDATE
    touches every row on the server. Without broadcasting an event
    through the change_log, remote clients keep showing
    ``notified_today=1`` all the following day, leading to duplicate
    or missed alerts. ``daily_reset_ok`` MUST be in
    ``_TRACKED_EVENTS`` so the change_listener re-publishes it on
    each client and the UI can refresh its cached view."""
    assert "daily_reset_ok" in rpc_app._TRACKED_EVENTS, (
        "daily_reset_ok dropped from _TRACKED_EVENTS — remote clients "
        "will display stale notified_today after midnight"
    )


def test_metrics_endpoint_requires_auth(client):
    """error.md #31: even though /metrics carries no secrets, requests
    without a bearer token must still be rejected — otherwise scan
    traffic gets a free health signal that doesn't touch the rate-
    limit bucket."""
    r = client.get("/metrics")
    assert r.status_code == 401


def test_metrics_endpoint_exposes_expected_gauges(client):
    """Core metrics contract: every gauge the module advertises in its
    docstring must be present in the exposition response. Adding or
    renaming a gauge without updating the monitoring dashboard is a
    common cause of silent observability regressions — this test
    pins the surface."""
    r = client.get("/metrics", headers={"Authorization": "Bearer test-token"})
    assert r.status_code == 200
    body = r.text
    for metric_name in (
        "tradem_uptime_seconds",
        "tradem_change_log_seq_total",
        "tradem_change_log_ring_size",
        "tradem_idempotency_cache_size",
        "tradem_import_sessions_active",
        "tradem_presence_entries",
        "tradem_rate_buckets_ip",
        "tradem_rate_buckets_token",
    ):
        assert metric_name in body, f"missing gauge: {metric_name}"
    # Exposition format: every metric must be preceded by HELP/TYPE.
    assert "# HELP tradem_uptime_seconds" in body
    assert "# TYPE tradem_uptime_seconds gauge" in body


def test_scheduler_maintenance_events_are_tracked():
    """error.md #26: scheduler housekeeping (history cleanup + soft-
    delete purge) touches the DB without going through any of the
    case_service entry points, so the ONLY way a remote client learns
    those rows disappeared is via the change_log. Both events must
    therefore be in ``_TRACKED_EVENTS``; missing either leaves the
    client's cache showing ghost rows."""
    assert "history_cleaned" in rpc_app._TRACKED_EVENTS
    assert "deletions_purged" in rpc_app._TRACKED_EVENTS


def test_case_restored_is_tracked_and_distinct_from_added():
    """error.md #27: the Undo path publishes ``case_restored`` rather
    than ``case_added``. Both the change_log tracking AND the event
    enum must carry it so clients can tell a resurrected row apart
    from a brand-new one — the former updates an existing local
    record, the latter appends a new one."""
    assert "case_restored" in rpc_app._TRACKED_EVENTS
    from utils.setting_keys import Events
    assert hasattr(Events, "CASE_RESTORED")
    assert Events.CASE_RESTORED != Events.CASE_ADDED


def test_canonical_client_ip_collapses_ipv4_mapped_ipv6():
    """Rate-limit bypass defence: ``::ffff:192.0.2.1`` and
    ``192.0.2.1`` must hash to the same bucket key, otherwise an
    attacker can alternate between families and double the effective
    RPS. Also lowercases / compresses IPv6 literals so header casing
    quirks don't fork the bucket."""
    assert rpc_app._canonical_client_ip("::ffff:192.0.2.1") == "192.0.2.1"
    assert rpc_app._canonical_client_ip("192.0.2.1") == "192.0.2.1"
    # IPv6 compression + lowercase
    assert rpc_app._canonical_client_ip("2001:DB8::0001") == "2001:db8::1"
    # Passthrough for unknown / malformed
    assert rpc_app._canonical_client_ip("unknown") == "unknown"
    assert rpc_app._canonical_client_ip("not-an-ip") == "not-an-ip"
    assert rpc_app._canonical_client_ip("") == ""


def test_rpc_respects_small_limit_on_paginated_read(client, monkeypatch):
    """A caller that asks for fewer than the cap wins — the clamp only
    lowers, never raises."""
    captured: dict = {}

    def _fake_get_filtered(*args, **kwargs):
        captured['kwargs'] = dict(kwargs)
        return []

    from modules import cases_db
    monkeypatch.setattr(cases_db, 'get_filtered', _fake_get_filtered)

    r = _post(
        client,
        {
            "module": "cases_db",
            "function": "get_filtered",
            "kwargs": {"filters": {}, "limit": 50},
        },
    )
    assert r.status_code == 200, r.text
    assert captured['kwargs'].get('limit') == 50


# ── Successful read ─────────────────────────────────────────────────────
def test_rpc_status_db_get_all(client):
    r = _post(client, {"module": "status_db", "function": "get_all"})
    assert r.status_code == 200
    body = rpc_types.loads(r.text)
    assert "result" in body
    assert isinstance(body["result"], list)


# ── Write dispatch acquires write_lock ──────────────────────────────────
def _probe_write_lock_held() -> bool:
    """Return True iff write_lock is held by some thread.

    ``threading.RLock`` does not expose ``.locked()`` (only ``Lock`` does).
    Probe via a non-blocking acquire from a worker thread to defeat
    RLock's same-thread re-entrance behaviour.
    """
    result = {"acquired": False}

    def _probe():
        if wl.write_lock.acquire(blocking=False):
            result["acquired"] = True
            wl.write_lock.release()

    t = threading.Thread(target=_probe)
    t.start()
    t.join()
    return not result["acquired"]


def test_write_function_holds_write_lock(client):
    holding = threading.Event()

    original = status_db.add

    def slow_add(*args, **kwargs):
        # Verify lock is held during the call
        holding.set()
        # Briefly check that another thread cannot acquire — see helper.
        assert _probe_write_lock_held() is True
        return original(*args, **kwargs)

    status_db.add = slow_add  # type: ignore[assignment]
    try:
        r = _post(client, {
            "module": "status_db", "function": "add",
            "args": ["TestStatus"], "kwargs": {},
        })
        body = rpc_types.loads(r.text)
        assert "result" in body, body
        assert holding.is_set()
    finally:
        status_db.add = original  # type: ignore[assignment]
    # Lock released after the call
    assert _probe_write_lock_held() is False


# ── Exception transport ────────────────────────────────────────────────
def test_exception_round_trips(client):
    # status_db.add with empty name raises DatabaseError or ValueError
    r = _post(client, {
        "module": "status_db", "function": "add",
        "args": [""], "kwargs": {},
    })
    import json
    body = json.loads(r.text)  # raw, to inspect __type__ tag
    assert "error" in body, body
    assert body["error"]["__type__"] == "Exception"
    assert body["error"]["class"] in ("DatabaseError", "ValueError")
    # Reconstruct via the registry
    exc = rpc_types.decode_exception(body["error"])
    from utils.exceptions import DatabaseError
    assert isinstance(exc, (DatabaseError, ValueError))


def test_unknown_function_returns_error(client):
    r = _post(client, {
        "module": "status_db", "function": "no_such_function",
    })
    body = rpc_types.loads(r.text)
    assert "error" in body


# ── ContextVar propagation (R2-9) ──────────────────────────────────────
def test_x_caller_user_reaches_history_log(client):
    # Insert a fake case so we can log against it
    conn = database.get_connection()
    conn.execute("INSERT INTO cases (mark_text, version) VALUES (?, 1)", ("ACME",))
    conn.commit()
    case_id = conn.execute("SELECT id FROM cases WHERE mark_text='ACME'").fetchone()["id"]

    r = _post(client, {
        "module": "history_db", "function": "log",
        "args": [case_id, "field", "old", "new", "UPDATE"],
        "kwargs": {},
    }, user="layla")
    body = rpc_types.loads(r.text)
    assert "result" in body, body

    row = conn.execute(
        "SELECT changed_by FROM history_log WHERE case_id=? "
        "ORDER BY id DESC LIMIT 1", (case_id,)
    ).fetchone()
    assert row["changed_by"] == "layla"


def test_x_caller_user_url_decoded(client):
    """R5-1: non-ASCII username via URL-encoding."""
    import urllib.parse
    encoded = urllib.parse.quote("أحمد")
    conn = database.get_connection()
    conn.execute("INSERT INTO cases (mark_text, version) VALUES (?, 1)", ("X",))
    conn.commit()
    case_id = conn.execute("SELECT id FROM cases WHERE mark_text='X'").fetchone()["id"]

    r = _post(client, {
        "module": "history_db", "function": "log",
        "args": [case_id, "field", "o", "n", "UPDATE"],
        "kwargs": {},
    }, user=encoded)
    body = rpc_types.loads(r.text)
    assert "result" in body, body

    row = conn.execute(
        "SELECT changed_by FROM history_log WHERE case_id=? "
        "ORDER BY id DESC LIMIT 1", (case_id,)
    ).fetchone()
    assert row["changed_by"] == "أحمد"
