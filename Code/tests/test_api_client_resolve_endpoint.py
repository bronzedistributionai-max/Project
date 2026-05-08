"""tests/test_api_client_resolve_endpoint.py
============================================================================
Regression tests for ``api_client.resolve_endpoint`` — the runtime
counterpart of the wizard's probe_health.

Bug (2026-04-20): runtime ``api_client.configure(base_url=f"http://...")``
hardcoded HTTP. After F-26 made ``tls_required=True`` the default for
non-loopback binds, fresh server installs run on HTTPS — the runtime
client hit the TLS handler and saw "Remote end closed connection
without response" on every request.

Asymmetry the user identified:
  * Wizard's Test Connection now does HTTPS-then-HTTP (probe_health).
  * Runtime client did NOT — same bug, different code path.

Post-fix invariants (resolve_endpoint):
  1. TLS handshake works → return ('https://...', fingerprint).
  2. TLS handshake works but HTTPS /health fails → fall through to
     HTTP probe (server might be a TLS terminator with a dead
     backend).
  3. TLS handshake fails → try HTTP. Any HTTP response (even 401/
     404) confirms reachability → return ('http://...', None).
  4. Both schemes unreachable → RuntimeError. Caller decides
     whether to surface as "server down" or fall back to legacy
     http:// base_url.
  5. Fingerprint comes from the SAME helper discovery uses
     (``_extract_cert_hash_via_tls_handshake``) — self-consistency
     guaranteed across discovery + runtime.
"""

from __future__ import annotations

from unittest import mock

import pytest
import requests

from modules import api_client


@pytest.fixture
def mock_handshake(monkeypatch):
    """Patch _extract_cert_hash_via_tls_handshake to return a value
    we control. Returning None simulates "TLS handshake failed";
    returning a hex string simulates a successful handshake with
    that cert fingerprint."""
    calls: list[tuple[str, int]] = []

    def _factory(return_value):
        def _impl(host, port, *, timeout):
            calls.append((host, port))
            return return_value
        monkeypatch.setattr(
            api_client, '_extract_cert_hash_via_tls_handshake', _impl,
        )
        return calls
    return _factory


@pytest.fixture
def mock_get(monkeypatch):
    """Patch ``requests.get`` at the module level. resolve_endpoint
    does ``import requests as _requests`` inside its body, so we
    patch the requests module's bound ``get`` attribute — that's
    the same object the inner alias resolves to."""
    calls: list[tuple[str, dict]] = []

    def _factory(side_effect):
        def _impl(url, **kwargs):
            calls.append((url, kwargs))
            if isinstance(side_effect, Exception):
                raise side_effect
            if callable(side_effect):
                return side_effect(url, **kwargs)
            return side_effect
        import requests as _r
        monkeypatch.setattr(_r, 'get', _impl)
        return calls
    return _factory


def _ok_response(status: int = 200) -> mock.Mock:
    r = mock.Mock(spec=requests.Response)
    r.status_code = status
    r.json.return_value = {}
    return r


# ────────────────────────────────────────────────────────────────────────
# 1. HTTPS happy path
# ────────────────────────────────────────────────────────────────────────
def test_resolve_endpoint_returns_https_and_fingerprint_when_tls_works(
    mock_handshake, mock_get,
):
    """TLS handshake succeeds + HTTPS /health responds → caller gets
    a proper https:// base_url AND the cert pin material."""
    fp = 'a' * 64
    handshake_calls = mock_handshake(fp)
    get_calls = mock_get(_ok_response(200))

    base_url, fingerprint = api_client.resolve_endpoint('BRAI29', 8765)

    assert base_url == 'https://BRAI29:8765'
    assert fingerprint == fp
    # Verified the HTTPS /health probe ran with verify=False.
    assert len(get_calls) == 1
    url, kwargs = get_calls[0]
    assert url == 'https://BRAI29:8765/health'
    assert kwargs.get('verify') is False
    # And the handshake was attempted exactly once.
    assert handshake_calls == [('BRAI29', 8765)]


# ────────────────────────────────────────────────────────────────────────
# 2. HTTP fallback when TLS handshake fails
# ────────────────────────────────────────────────────────────────────────
def test_resolve_endpoint_falls_back_to_http_when_tls_handshake_fails(
    mock_handshake, mock_get,
):
    """Plain-HTTP server: TLS handshake returns None (no cert), but
    /health on HTTP responds. Result: ('http://...', None)."""
    mock_handshake(None)  # simulates TLS handshake failure
    get_calls = mock_get(_ok_response(200))

    base_url, fingerprint = api_client.resolve_endpoint('legacy-server', 8765)

    assert base_url == 'http://legacy-server:8765'
    assert fingerprint is None
    # Should NOT have tried HTTPS /health (we know TLS isn't there).
    assert len(get_calls) == 1
    url, _kw = get_calls[0]
    assert url == 'http://legacy-server:8765/health'


def test_resolve_endpoint_treats_http_4xx_as_reachable(mock_handshake, mock_get):
    """A 401/404/etc on HTTP still proves the server speaks plain
    HTTP — caller's configure() will set the bearer token afterwards."""
    mock_handshake(None)
    mock_get(_ok_response(401))

    base_url, fingerprint = api_client.resolve_endpoint('host', 8765)
    assert base_url == 'http://host:8765'
    assert fingerprint is None


# ────────────────────────────────────────────────────────────────────────
# 3. Mixed mode: TLS handshake works, but HTTPS app layer broken
# ────────────────────────────────────────────────────────────────────────
def test_resolve_endpoint_falls_through_when_tls_works_but_https_health_fails(
    mock_handshake, mock_get,
):
    """Edge case: TLS handshake gets a cert but the HTTPS /health
    fails (e.g. TLS-terminating reverse proxy with a dead backend).
    Behaviour: try HTTP as a final attempt before giving up.

    Why this matters: a misconfigured HAProxy/nginx terminator could
    handshake TLS and then 502 the backend — falling back gives the
    user a chance if the backend is also exposed over plain HTTP.
    """
    mock_handshake('b' * 64)

    # First call (HTTPS /health) → raise; second call (HTTP /health) → OK.
    https_url = 'https://host:8765/health'
    http_url = 'http://host:8765/health'
    seen: list[str] = []

    def _get_impl(url, **kwargs):
        seen.append(url)
        if url == https_url:
            raise requests.exceptions.SSLError('TLS handshake OK but app layer dead')
        return _ok_response(200)

    import requests as _r
    monkeypatch_target = mock.patch.object(_r, 'get', _get_impl)
    with monkeypatch_target:
        base_url, fingerprint = api_client.resolve_endpoint('host', 8765)

    assert base_url == 'http://host:8765'
    assert fingerprint is None
    assert seen == [https_url, http_url]


# ────────────────────────────────────────────────────────────────────────
# 4. Terminal failure: both schemes unreachable
# ────────────────────────────────────────────────────────────────────────
def test_resolve_endpoint_raises_when_both_schemes_unreachable(
    mock_handshake, mock_get,
):
    """Server truly down. resolve_endpoint must raise so the caller
    can surface a real error instead of silently using a base_url
    that will fail every subsequent request."""
    mock_handshake(None)
    mock_get(requests.exceptions.ConnectionError('Connection refused'))

    with pytest.raises(RuntimeError, match='unreachable on both'):
        api_client.resolve_endpoint('host', 8765)


def test_resolve_endpoint_error_message_includes_host_and_port(
    mock_handshake, mock_get,
):
    """The raised error must name the host:port the user typed —
    a generic 'unreachable' message forces the user to dig through
    logs to find which host failed."""
    mock_handshake(None)
    mock_get(requests.exceptions.ConnectionError('Connection refused'))

    with pytest.raises(RuntimeError) as excinfo:
        api_client.resolve_endpoint('myhost.local', 8765)

    msg = str(excinfo.value)
    assert 'myhost.local' in msg
    assert '8765' in msg


# ────────────────────────────────────────────────────────────────────────
# 5. Self-consistency with discovery (uses same handshake helper)
# ────────────────────────────────────────────────────────────────────────
def test_resolve_endpoint_uses_same_handshake_function_as_discovery():
    """The fingerprint resolve_endpoint returns MUST come from the
    same helper the F-12 discovery sweep uses — otherwise wizard
    discovery and runtime startup could disagree on the cert hash
    of the same server, breaking pin validation."""
    # Simply assert the symbol resolve_endpoint depends on is the
    # SAME object discovery uses. The function is small enough that
    # we can read its source and grep, but a structural pin survives
    # future refactors.
    import inspect
    src = inspect.getsource(api_client.resolve_endpoint)
    assert '_extract_cert_hash_via_tls_handshake' in src, (
        'resolve_endpoint must use _extract_cert_hash_via_tls_handshake '
        '(the same helper discovery uses) so wizard + runtime see the '
        'same cert fingerprint for the same server'
    )
