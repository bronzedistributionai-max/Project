"""Step 13: api_client proxy tests.

Uses a TestClient against the in-process FastAPI app, with the api_client
configured to call into it via a custom requests.Session adapter.
"""

import logging

import pytest
import requests
from fastapi.testclient import TestClient

from modules import api_client, database
from server import rpc_app
from utils import app_state
from utils.exceptions import DatabaseError, RPCError
from utils.setting_keys import Events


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
                path, content=request.body or b"", headers=dict(request.headers)
            )
        resp = requests.Response()
        resp.status_code = r.status_code
        resp._content = r.content
        resp.url = request.url
        resp.request = request
        return resp


@pytest.fixture
def proxy_env(tmp_path):
    db_path = tmp_path / "api_client.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)

    rpc_app.configure("api-token")
    rpc_app.set_init_error(None)
    tc = TestClient(rpc_app.app)
    tc.__enter__()

    api_client.configure(base_url="http://test", token="api-token")
    # Replace the session's adapter with our TestClient bridge
    api_client._session.mount("http://", _TestClientAdapter(tc))

    yield tc

    tc.__exit__(None, None, None)
    database.close_all()
    api_client._reset_test_state()


def test_health_round_trip(proxy_env):
    h = api_client.health()
    assert h["status"] == "ok"
    assert "version" in h


def test_call_status_db_get_all_returns_list(proxy_env):
    out = api_client.call("status_db", "get_all")
    assert isinstance(out, list)


def test_proxy_attribute_access(proxy_env):
    out = api_client.status_db.get_all()
    assert isinstance(out, list)


def test_settings_db_get_color_round_trip_over_rpc(proxy_env):
    """Client-mode theme/color loading injects ``settings_db.get_color``.

    If the RPC read allowlist omits the typed getter, utils.colors falls back
    to defaults in client mode even though the setting exists server-side.
    """
    from modules import settings_db
    from utils.setting_keys import ColorKeys

    settings_db.insert_defaults()
    settings_db.set_value(ColorKeys.EXPIRED, "#123456")

    assert api_client.settings_db.get_color(ColorKeys.EXPIRED) == "#123456"


def test_settings_db_get_generation_round_trip_over_rpc(proxy_env):
    """Generation tracking must be reachable for generation-aware clients."""
    from modules import settings_db
    from utils.setting_keys import SystemKeys

    settings_db.insert_defaults()
    before = api_client.settings_db.get_generation()
    settings_db.set_value(SystemKeys.MAX_BACKUPS, '17')
    after = api_client.settings_db.get_generation()

    assert isinstance(before, int)
    assert after > before


def test_cases_db_count_cases_round_trip_over_rpc(proxy_env):
    """Client-safe row counts must go through RPC, not local SQLite access."""
    from modules import cases_db

    live_id = cases_db.insert_case({'mark_text': 'Live RPC', 'country': 'US'})
    deleted_id = cases_db.insert_case({'mark_text': 'Deleted RPC', 'country': 'US'})
    cases_db.delete_case(deleted_id)

    assert api_client.cases_db.count_cases(scope='*') == 1
    assert api_client.cases_db.count_cases(scope='*', include_deleted=True) == 2
    assert cases_db.get_case_by_id(live_id) is not None


def test_cases_db_get_distinct_column_values_round_trip_over_rpc(proxy_env):
    """Smart filter distinct-value provider must be reachable in client mode."""
    from modules import cases_db

    cases_db.insert_case({'mark_text': 'TM A', 'country': 'US'})
    cases_db.insert_case({'mark_text': 'TM B', 'country': 'UK'})
    cases_db.insert_case({'mark_text': 'TM C', 'country': 'US'})

    vals = api_client.cases_db.get_distinct_column_values(
        'country',
        scope='trademarks',
    )
    assert vals == ['UK', 'US']


def test_case_service_create_case_round_trip_over_rpc_accepts_scope_kw(
    proxy_env, monkeypatch,
):
    """R7-1 drift regression: injected ``scope`` must not crash create_case."""
    from modules import cases_db, column_meta_db

    monkeypatch.setattr(app_state, "get_active_scope", lambda: "law")
    tm_col = column_meta_db.get_column_for_role_safe(
        "trademark_name", scope="law",
    ) or "mark_text"

    result = api_client.case_service.create_case(
        fields={tm_col: "Scoped Law RPC"},
    )

    row = cases_db.get_case_by_id(result.case_id)
    assert row is not None
    assert row["scope"] == "law"
    assert row[tm_col] == "Scoped Law RPC"


def test_case_service_update_case_round_trip_over_rpc_accepts_scope_kw(
    proxy_env, monkeypatch,
):
    """The same injected ``scope`` path must be valid for update_case too."""
    from modules import cases_db, column_meta_db

    tm_col = column_meta_db.get_column_for_role_safe(
        "trademark_name", scope="law",
    ) or "mark_text"
    cid = cases_db.insert_case(
        {tm_col: "Before RPC"},
        scope="law",
    )
    old_row = cases_db.get_case_by_id(cid)
    assert old_row is not None

    monkeypatch.setattr(app_state, "get_active_scope", lambda: "law")
    result = api_client.case_service.update_case(
        case_id=cid,
        fields={tm_col: "After RPC"},
        original_version=old_row["version"],
        old_case=old_row,
    )

    updated = cases_db.get_case_by_id(cid)
    assert updated is not None
    assert updated["scope"] == "law"
    assert updated[tm_col] == "After RPC"
    assert result.version == old_row["version"] + 1


def test_excel_export_empty_db_round_trip_over_rpc_stays_value_error(proxy_env, tmp_path):
    """Empty export must remain on the UI's ValueError branch in client mode."""
    conn = database.get_connection()
    conn.execute('DELETE FROM cases')
    conn.commit()

    out = tmp_path / 'empty-export.xlsx'
    with pytest.raises(ValueError, match='No cases to export'):
        api_client.excel_exporter.export_cases(str(out))


def test_database_error_raises_typed(proxy_env):
    with pytest.raises(DatabaseError):
        api_client.status_db.add("")  # empty name → DatabaseError


def test_dispatch_disabled_blocks_calls(proxy_env):
    api_client.set_dispatch_enabled(False)
    try:
        with pytest.raises(RPCError, match="disabled"):
            api_client.status_db.get_all()
    finally:
        api_client.set_dispatch_enabled(True)


def test_post_rpc_events_publish_locally(proxy_env):
    received: list[str] = []

    def handler(_payload=None):
        received.append("statuses")

    from utils import event_bus
    event_bus.subscribe(Events.STATUSES_CHANGED, handler)
    try:
        api_client.status_db.add("NewStatus", "#FF0000")
    finally:
        try:
            event_bus.unsubscribe(Events.STATUSES_CHANGED, handler)
        except Exception:
            pass

    assert "statuses" in received, "STATUSES_CHANGED was not republished locally"


def test_scope_injected_into_get_filtered(proxy_env, monkeypatch):
    captured = {}
    real_call = api_client._post_rpc

    # F-007: _post_rpc signature gained an explicit ``qualified`` kwarg
    # so the retry policy can decide whether the call is safe to
    # re-issue on transport errors. The spy must forward it.
    def spy(payload, timeout, *, qualified=None):
        captured["payload"] = payload
        return real_call(payload, timeout, qualified=qualified)

    monkeypatch.setattr(api_client, "_post_rpc", spy)
    monkeypatch.setattr(app_state, "get_active_scope", lambda: "trademarks")

    api_client.cases_db.get_filtered({})
    kwargs = captured["payload"]["kwargs"]
    assert kwargs.get("scope") == "trademarks"


def test_scope_injected_into_get_distinct_column_values(proxy_env, monkeypatch):
    captured = {}
    real_call = api_client._post_rpc

    def spy(payload, timeout, *, qualified=None):
        captured["payload"] = payload
        return real_call(payload, timeout, qualified=qualified)

    monkeypatch.setattr(api_client, "_post_rpc", spy)
    monkeypatch.setattr(app_state, "get_active_scope", lambda: "trademarks")

    api_client.cases_db.get_distinct_column_values("country")
    kwargs = captured["payload"]["kwargs"]
    assert kwargs.get("scope") == "trademarks"


def test_query_limit_helper_enabled_after_round3():
    """R3-3 (Round 3 / step 34): cases_db.get_filtered + get_all_with_status
    accept `limit` and the proxy injects the default."""
    assert "cases_db.get_filtered" in api_client.PAGINATED_READS
    assert "cases_db.get_all_with_status" in api_client.PAGINATED_READS
    assert hasattr(api_client, "_maybe_inject_query_limit")


# ── error.md #35 (C2) — server rename / rediscovery ────────────────────
def test_recover_via_discovery_returns_none_when_no_candidates(monkeypatch):
    """No servers on the LAN → helper must return None so the caller
    knows to fall back to a wizard prompt rather than silently
    connect somewhere unexpected."""
    api_client.configure(base_url="http://old-host:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(lan_discovery, "discover", lambda **_k: [])
        assert api_client.recover_via_discovery() is None
    finally:
        api_client._reset_test_state()


def test_recover_via_discovery_returns_match_when_server_accepts_token(monkeypatch):
    """Happy path: exactly one LAN server answers /health with 200
    using our bearer token. The helper returns its coordinates so the
    caller can update app_config and reconnect.

    F-12 patch (2026-04-19): host changed from ``new-host`` to
    ``127.0.0.1`` because HTTP probes on non-loopback hosts are now
    refused (downgrade guard). The test intent — "a single responder is
    returned as the match" — is unchanged; only the host is loopback.
    """
    api_client.configure(base_url="http://127.0.0.1:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [{"host": "127.0.0.1", "port": 8765, "version": "1.0"}],
        )
        # Fake the probe: a single /health 200 to the new host.
        calls: list[str] = []

        class _FakeResponse:
            status_code = 200

        class _FakeSession:
            headers: dict = {}
            verify: bool = True

            def get(self, url, timeout=None):  # noqa: ARG002 — fake signature
                calls.append(url)
                if "127.0.0.1" in url and url.startswith("http://"):
                    return _FakeResponse()
                raise ConnectionError("no route")

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _FakeSession())
        result = api_client.recover_via_discovery(timeout_per_host=0.1)
        assert result is not None
        assert result["host"] == "127.0.0.1"
        assert result["port"] == 8765
    finally:
        api_client._reset_test_state()


def test_recover_via_discovery_returns_none_when_ambiguous(monkeypatch):
    """If two LAN servers accept our token, the helper returns None
    — auto-connecting to the wrong one would risk data divergence.
    Caller must prompt the user to disambiguate."""
    api_client.configure(base_url="http://old-host:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [
                {"host": "srv-a", "port": 8765, "version": "1"},
                {"host": "srv-b", "port": 8765, "version": "1"},
            ],
        )

        class _R:
            status_code = 200

        class _S:
            headers: dict = {}
            verify: bool = True

            def get(self, _url, timeout=None):  # noqa: ARG002 — fake signature
                return _R()

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _S())
        # Both accept the token → ambiguous → None.
        assert api_client.recover_via_discovery(timeout_per_host=0.1) is None
    finally:
        api_client._reset_test_state()


def test_recover_via_discovery_skips_servers_rejecting_token(monkeypatch):
    """A rogue / unrelated server on the LAN that returns 401 must
    be skipped — only token-matching candidates are considered. This
    prevents auto-connecting to someone else's TrademarkMonitor.

    F-12 patch (2026-04-19): both candidates moved to loopback
    addresses (127.0.0.1 + ::1). The semantic — "two responders, one
    accepts our token, one rejects" — is preserved; only the host is
    loopback so the F-12 downgrade guard doesn't refuse the HTTP probe.
    A non-loopback variant of this test would instead need the F-12
    HTTPS-with-pin path (covered by ``test_F12_https_probe_succeeds_when_cert_hash_matches``).
    """
    api_client.configure(base_url="http://127.0.0.1:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [
                {"host": "127.0.0.1", "port": 8765, "version": "1"},
                {"host": "::1", "port": 8765, "version": "1"},
            ],
        )

        class _R:
            def __init__(self, code):
                self.status_code = code

        class _S:
            headers: dict = {}
            verify: bool = True

            def get(self, url, timeout=None):  # noqa: ARG002 — fake signature
                # "127.0.0.1" answers 200; "::1" answers 401.
                if "127.0.0.1" in url:
                    return _R(200)
                return _R(401)

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _S())
        result = api_client.recover_via_discovery(timeout_per_host=0.1)
        assert result is not None
        assert result["host"] == "127.0.0.1"
    finally:
        api_client._reset_test_state()


# ── F-12 (2026-04-19) — discovery cert pinning before token send ─────────
def test_F12_https_probe_refused_when_no_pinned_hash(monkeypatch, caplog):
    """F-12: HTTPS probes MUST be refused when no ``tls_fingerprint``
    is pinned in app_config. Pre-fix: the discovery probe sent the
    bearer token to any HTTPS responder with ``verify=False`` —
    rogue servers harvested the token. Post-fix: without a pin we
    cannot verify identity, so the probe is skipped (HTTP fallback
    still attempted for backward-compat with dev/loopback setups).
    """
    import logging

    api_client.configure(base_url="https://old-host:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [{"host": "rogue-host", "port": 8765, "version": "1"}],
        )

        # Force "no pinned hash" — the security gap F-12 documents.
        from utils import app_config
        monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
            '' if key == 'tls_fingerprint' else default
        ))

        # Track which URLs the probe Session was asked to hit.
        attempted_urls: list[str] = []

        class _S:
            headers: dict = {}
            verify: bool = True

            def get(self, url, timeout=None):  # noqa: ARG002
                attempted_urls.append(url)
                # Even if the rogue HTTP fallback is attempted, return
                # 401 so the test isolates the HTTPS-refusal path.
                class _R:
                    status_code = 401
                return _R()

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _S())

        with caplog.at_level(logging.WARNING):
            api_client.recover_via_discovery(timeout_per_host=0.1)

        # The HTTPS URL must NOT have been hit (refused before send).
        https_attempts = [u for u in attempted_urls if u.startswith('https://')]
        assert https_attempts == [], (
            f'F-12 regressed: HTTPS probe sent to {https_attempts!r} despite '
            f'no pinned cert hash. Token leaked to potentially-rogue server.'
        )
        # A WARNING must explain the refusal so operators see the gap.
        warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert any('F-12' in m for m in warn_msgs), (
            f'F-12 regressed: refusal not logged. Operators need visibility '
            f'into why discovery silently fails. Captured warnings: {warn_msgs}'
        )
    finally:
        api_client._reset_test_state()


def test_F12_https_probe_skipped_when_cert_hash_mismatches(monkeypatch, caplog):
    """F-12: when the candidate's TLS handshake cert hash differs from
    the pinned value, the probe MUST be skipped (do not send the token).
    Post-fix: a rogue server that captured the discovery broadcast and
    serves a fake cert is detected by the hash mismatch.
    """
    import logging

    api_client.configure(base_url="https://old-host:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [{"host": "rogue-host", "port": 8765, "version": "1"}],
        )

        from utils import app_config
        monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
            'a' * 64 if key == 'tls_fingerprint' else default  # pinned hash
        ))

        # Stub the TLS handshake helper to return a DIFFERENT hash —
        # simulates a rogue server presenting its own cert.
        monkeypatch.setattr(
            api_client, '_extract_cert_hash_via_tls_handshake',
            lambda host, port, *, timeout: 'b' * 64,  # mismatch
        )

        attempted_urls: list[str] = []

        class _S:
            headers: dict = {}
            verify: bool = True

            def get(self, url, timeout=None):  # noqa: ARG002
                attempted_urls.append(url)
                class _R:
                    status_code = 401
                return _R()

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _S())

        with caplog.at_level(logging.WARNING):
            api_client.recover_via_discovery(timeout_per_host=0.1)

        # HTTPS skipped (mismatch); HTTP may have been tried as fallback.
        https_attempts = [u for u in attempted_urls if u.startswith('https://')]
        assert https_attempts == [], (
            f'F-12 regressed: HTTPS probe sent despite cert hash mismatch. '
            f'Got {https_attempts!r}.'
        )
        warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert any('cert hash' in m.lower() or 'mismatch' in m.lower() for m in warn_msgs), (
            f'F-12 regressed: hash mismatch not logged. Captured: {warn_msgs}'
        )
    finally:
        api_client._reset_test_state()


def test_F12_https_probe_succeeds_when_cert_hash_matches(monkeypatch):
    """F-12 happy path: when the cert hash matches the pin, the HTTPS
    probe proceeds normally and the bearer token is sent (the legitimate
    case — invite v1 contained a fingerprint, server presents the matching
    cert, token-bearing /health probe completes).
    """
    api_client.configure(base_url="https://old-host:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [{"host": "legit-host", "port": 8765, "version": "1"}],
        )

        pinned = 'c' * 64
        from utils import app_config
        monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
            pinned if key == 'tls_fingerprint' else default
        ))

        # Cert hash MATCHES the pin.
        monkeypatch.setattr(
            api_client, '_extract_cert_hash_via_tls_handshake',
            lambda host, port, *, timeout: pinned,
        )

        attempted_urls: list[str] = []

        class _R:
            status_code = 200

        class _S:
            headers: dict = {}
            verify: bool = True

            def get(self, url, timeout=None):  # noqa: ARG002
                attempted_urls.append(url)
                return _R()

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _S())

        result = api_client.recover_via_discovery(timeout_per_host=0.1)
        assert result is not None
        assert result['host'] == 'legit-host'
        assert result['scheme'] == 'https', (
            f'F-12: matching pin must allow HTTPS — got scheme {result["scheme"]!r}'
        )
        # The HTTPS URL must have been probed exactly once (the match).
        https_attempts = [u for u in attempted_urls if u.startswith('https://')]
        assert len(https_attempts) == 1
    finally:
        api_client._reset_test_state()


def test_F12_http_refused_on_non_loopback(monkeypatch, caplog):
    """F-12 patch (2026-04-19): HTTP probes to NON-loopback hosts must
    be refused — they would leak the bearer token in cleartext to any
    responder. Pre-patch: HTTPS-pin-mismatch fell through to HTTP, the
    exact downgrade vector the F-12 fix was meant to close.

    Loopback HTTP remains allowed (dev/test convenience + matches the
    F-26 launcher exemption).
    """
    import logging

    api_client.configure(base_url="http://old-host:8765", token="T" * 32)
    try:
        from utils import lan_discovery
        monkeypatch.setattr(
            lan_discovery, "discover",
            lambda **_k: [{"host": "192.168.1.42", "port": 8765, "version": "1"}],
        )

        from utils import app_config
        monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
            '' if key == 'tls_fingerprint' else default
        ))

        attempted_urls: list[str] = []

        class _S:
            headers: dict = {}
            verify: bool = True

            def get(self, url, timeout=None):  # noqa: ARG002
                attempted_urls.append(url)
                class _R:
                    status_code = 200
                return _R()

        import requests as _req
        monkeypatch.setattr(_req, "Session", lambda: _S())

        with caplog.at_level(logging.WARNING):
            result = api_client.recover_via_discovery(timeout_per_host=0.1)

        # No probe must have been sent — neither HTTPS (no pin) nor HTTP
        # (non-loopback). The result must be None (no usable candidates).
        assert attempted_urls == [], (
            f'F-12 patch regressed: probe sent to {attempted_urls!r} despite '
            f'non-loopback HTTP downgrade guard. Token leaked in cleartext.'
        )
        assert result is None
        # WARNING must mention the cleartext refusal so operators see why
        # discovery silently fails on a misconfigured deployment.
        warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert any('cleartext' in m.lower() or 'http' in m.lower() for m in warn_msgs), (
            f'F-12 patch regressed: HTTP refusal not logged. Captured: {warn_msgs}'
        )
    finally:
        api_client._reset_test_state()


def test_transport_floor_blocks_non_loopback_http_downgrade(caplog):
    """Once runtime traffic is pinned to HTTPS on a non-loopback host,
    a later configure() MUST NOT silently drop the client back to
    cleartext HTTP."""
    api_client.configure(
        base_url="https://server.lan:8765",
        token="T" * 32,
        verify=False,
        tls_fingerprint="a" * 64,
    )
    try:
        secure_session = api_client._session
        with caplog.at_level(logging.CRITICAL, logger="modules.api_client"):
            api_client.configure(
                base_url="http://server.lan:8765",
                token="T" * 32,
            )
        assert api_client._base_url == "https://server.lan:8765"
        assert api_client._session is secure_session
        assert any(
            "refused insecure HTTP downgrade" in rec.message
            for rec in caplog.records
        ), "configure() allowed a mid-session HTTP downgrade silently"
    finally:
        api_client._reset_test_state()


def test_F12_extract_cert_hash_returns_None_on_handshake_failure():
    """F-12 helper: ``_extract_cert_hash_via_tls_handshake`` MUST return
    None on any failure (host down, no TLS, timeout) so the caller skips
    the host instead of crashing the discovery loop."""
    # No real TLS server here — the real socket connect must fail.
    result = api_client._extract_cert_hash_via_tls_handshake(
        '127.0.0.1', 1,  # port 1 is reserved + closed by definition
        timeout=0.1,
    )
    assert result is None


def test_install_into_sys_modules(proxy_env):
    import sys
    import modules as _modules_pkg
    # Snapshot the real module objects so we can restore them by REFERENCE
    # (re-importing would create fresh class objects and break rpc_types
    # identity invariants — see R2-2).
    names = ("cases_db", "status_db", "history_db", "case_service",
             "import_writer", "import_validator", "excel_importer",
             "excel_exporter", "settings_db", "column_meta_db",
             "mapping_db", "logic")
    originals_sys = {n: sys.modules.get(f"modules.{n}") for n in names}
    # Wizard-bug follow-up #3 (2026-04-20): install_into_sys_modules now
    # also setattrs on the modules package (so ``from modules import X``
    # routes to proxies). We must therefore ALSO snapshot the pkg attrs
    # and restore them on teardown — otherwise the proxy persists across
    # tests in random order and pollutes test_api_client.py's later
    # tests (server-side rpc_app does ``from modules import history_db``
    # lazily and gets the proxy → AttributeError on history_db.current_user.set).
    originals_attr = {n: getattr(_modules_pkg, n, None) for n in names}
    api_client.install_into_sys_modules()
    try:
        assert sys.modules["modules.cases_db"] is api_client.cases_db
        assert sys.modules["modules.status_db"] is api_client.status_db
        # Pkg-attr invariant (the actual fix this test pins).
        assert getattr(_modules_pkg, 'cases_db') is api_client.cases_db
        assert getattr(_modules_pkg, 'status_db') is api_client.status_db
    finally:
        for n, mod in originals_sys.items():
            key = f"modules.{n}"
            if mod is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = mod
        for n, attr in originals_attr.items():
            if attr is None:
                if hasattr(_modules_pkg, n):
                    delattr(_modules_pkg, n)
            else:
                setattr(_modules_pkg, n, attr)
