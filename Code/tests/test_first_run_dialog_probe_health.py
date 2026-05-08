"""tests/test_first_run_dialog_probe_health.py
============================================================================
Regression tests for the wizard's Test Connection probe.

Bug (2026-04-20): the wizard's _TestWorker hardcoded ``http://...`` for
its /health probe. After F-26 made ``tls_required=True`` the default for
non-loopback binds, a fresh server install runs on HTTPS — the wizard's
plain-HTTP probe hit the TLS handler, which closed the connection
without responding. Users saw "Cannot reach BRAI29:8765 — ConnectionError:
('Connection aborted.', RemoteDisconnected('Remote end closed connection
without response'))" even though discovery (UDP + F-12 TLS-handshake
fingerprint) found the same server fine.

Post-fix (probe_health helper):
  * Try HTTPS first with verify=False (no pin yet during wizard).
  * Fall back to HTTP only if the HTTPS error LOOKS like a protocol
    mismatch (SSLError, "Remote end closed", wrong-version).
  * Other HTTPS errors (DNS, refused, timeout) are terminal — no point
    trying HTTP because the server isn't reachable at all.
  * On both-fail, surface the ORIGINAL HTTPS error (more diagnostic).
"""

from __future__ import annotations

from unittest import mock

import pytest
import requests

from ui.first_run_dialog import probe_client_connection, probe_health


# ────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────
def _ok_response(body: dict | None = None, status: int = 200) -> mock.Mock:
    r = mock.Mock(spec=requests.Response)
    r.status_code = status
    r.json.return_value = body or {'version': '1.0.0'}
    return r


def _patch_get(monkeypatch, side_effect):
    """side_effect can be a list (one per call) or a callable."""
    monkeypatch.setattr('requests.get', side_effect)


# ────────────────────────────────────────────────────────────────────────
# 1. Happy path: HTTPS works on first try
# ────────────────────────────────────────────────────────────────────────
def test_probe_health_https_success_returns_immediately(monkeypatch):
    calls: list[str] = []

    def _get(url, **kwargs):
        calls.append(url)
        # Verify the wizard explicitly disables cert verification (no pin yet).
        assert kwargs.get('verify') is False, (
            'wizard probe must NOT verify cert chain — it has no pin yet'
        )
        return _ok_response({'version': '1.0.0'})

    _patch_get(monkeypatch, _get)

    payload = probe_health('BRAI29', 8765, 'token-x')

    assert payload['scheme'] == 'https'
    assert payload['status_code'] == 200
    assert payload['body'] == {'version': '1.0.0'}
    assert 'error' not in payload
    # MUST NOT have fallen back to HTTP after success.
    assert calls == ['https://BRAI29:8765/health'], \
        f'unexpected fallback after HTTPS success: {calls}'


# ────────────────────────────────────────────────────────────────────────
# 2. F-26 root scenario: HTTPS available, plain HTTP probe would fail
# ────────────────────────────────────────────────────────────────────────
def test_probe_health_falls_back_to_http_on_remote_disconnected(monkeypatch):
    """The exact production symptom: HTTPS probe gets 'Remote end closed'
    (because we hit a strict-TLS server with verify=False but the
    server's cert is somehow incompatible OR vice versa). The fallback
    should succeed if the server is actually on HTTP."""
    calls: list[tuple[str, bool]] = []

    def _get(url, **kwargs):
        calls.append((url, kwargs.get('verify')))
        if url.startswith('https://'):
            raise requests.exceptions.ConnectionError(
                "('Connection aborted.', RemoteDisconnected("
                "'Remote end closed connection without response'))"
            )
        return _ok_response()

    _patch_get(monkeypatch, _get)

    payload = probe_health('BRAI29', 8765, 'token-x')

    assert payload['scheme'] == 'http', \
        f'expected HTTP fallback, got {payload}'
    assert payload['status_code'] == 200
    # Two attempts: HTTPS (verify=False), then HTTP (verify=True).
    assert calls == [
        ('https://BRAI29:8765/health', False),
        ('http://BRAI29:8765/health', True),
    ], f'wrong fallback chain: {calls}'


def test_probe_health_falls_back_to_http_on_ssl_error(monkeypatch):
    """SSLError is the other fingerprint of HTTP-server-on-HTTPS-port
    — fallback must trigger."""
    def _get(url, **kwargs):
        if url.startswith('https://'):
            raise requests.exceptions.SSLError('SSLError: WRONG_VERSION_NUMBER')
        return _ok_response()

    _patch_get(monkeypatch, _get)

    payload = probe_health('host', 8765, 'tok')
    assert payload['scheme'] == 'http'
    assert payload['status_code'] == 200


# ────────────────────────────────────────────────────────────────────────
# 3. Terminal failures: don't retry on real network errors
# ────────────────────────────────────────────────────────────────────────
def test_probe_health_does_not_fallback_on_dns_failure(monkeypatch):
    """DNS / NXDOMAIN means the server isn't reachable at all — falling
    back to HTTP would just produce the same error and waste 5 more
    seconds. Terminal failure."""
    calls: list[str] = []

    def _get(url, **kwargs):
        calls.append(url)
        raise requests.exceptions.ConnectionError(
            'NameResolutionError: getaddrinfo failed'
        )

    _patch_get(monkeypatch, _get)

    payload = probe_health('does-not-exist', 8765, '')
    assert payload['scheme'] == 'https'
    assert 'error' in payload
    # MUST NOT have tried HTTP.
    assert calls == ['https://does-not-exist:8765/health'], \
        f'wasted HTTP fallback on terminal error: {calls}'


def test_probe_health_does_not_fallback_on_connection_refused(monkeypatch):
    """ECONNREFUSED is terminal — server not listening on this port at
    all. HTTP fallback would just refuse again."""
    calls: list[str] = []

    def _get(url, **kwargs):
        calls.append(url)
        raise requests.exceptions.ConnectionError(
            'Connection refused'
        )

    _patch_get(monkeypatch, _get)

    payload = probe_health('192.168.1.99', 8765, '')
    assert payload['scheme'] == 'https'
    assert 'error' in payload
    assert calls == ['https://192.168.1.99:8765/health'], \
        f'wasted HTTP fallback on terminal error: {calls}'


def test_probe_health_does_not_fallback_on_timeout(monkeypatch):
    """ConnectTimeout is terminal — slow / unreachable network. HTTP
    fallback wastes another 5s."""
    calls: list[str] = []

    def _get(url, **kwargs):
        calls.append(url)
        raise requests.exceptions.ConnectTimeout('timed out')

    _patch_get(monkeypatch, _get)

    payload = probe_health('192.168.1.99', 8765, '')
    assert payload['scheme'] == 'https'
    assert 'error' in payload
    assert calls == ['https://192.168.1.99:8765/health']


# ────────────────────────────────────────────────────────────────────────
# 4. Both-fail behaviour
# ────────────────────────────────────────────────────────────────────────
def test_probe_health_reports_original_https_error_when_both_fail(monkeypatch):
    """If HTTPS errors with a protocol-mismatch fingerprint AND HTTP
    also fails, the user should see the original HTTPS error — it's
    more diagnostic than the secondary HTTP error."""
    https_err = "SSLError: WRONG_VERSION_NUMBER (real cause)"
    http_err = "ConnectionError: secondary downstream failure"

    def _get(url, **kwargs):
        if url.startswith('https://'):
            raise requests.exceptions.SSLError(https_err)
        raise requests.exceptions.ConnectionError(http_err)

    _patch_get(monkeypatch, _get)

    payload = probe_health('host', 8765, '')
    assert payload['scheme'] == 'https'
    err = payload.get('error', '')
    assert 'WRONG_VERSION_NUMBER' in err, \
        f'expected original HTTPS error, got {err!r}'
    # NOT the secondary HTTP error.
    assert 'secondary downstream' not in err, \
        f'wizard surfaced the secondary HTTP error: {err!r}'


# ────────────────────────────────────────────────────────────────────────
# 5. Auth header propagation
# ────────────────────────────────────────────────────────────────────────
def test_probe_health_sends_bearer_token_when_provided(monkeypatch):
    captured_headers: list[dict | None] = []

    def _get(url, **kwargs):
        captured_headers.append(kwargs.get('headers'))
        return _ok_response()

    _patch_get(monkeypatch, _get)

    probe_health('host', 8765, 'my-secret-token')

    assert captured_headers == [{'Authorization': 'Bearer my-secret-token'}]


def test_probe_health_omits_auth_header_when_token_empty(monkeypatch):
    captured_headers: list[dict | None] = []

    def _get(url, **kwargs):
        captured_headers.append(kwargs.get('headers'))
        return _ok_response()

    _patch_get(monkeypatch, _get)

    probe_health('host', 8765, '')

    assert captured_headers == [None], \
        f'wizard sent an Authorization header for an empty token: {captured_headers}'


# ────────────────────────────────────────────────────────────────────────
# 6. Non-200 status pass-through
# ────────────────────────────────────────────────────────────────────────
def test_probe_health_returns_status_code_for_401(monkeypatch):
    """401 is a legitimate server reply (auth fail) — caller's UI
    handles the dialog wording; probe just reports the status."""
    def _get(url, **kwargs):
        r = mock.Mock(spec=requests.Response)
        r.status_code = 401
        r.json.return_value = {'detail': 'invalid token'}
        return r

    _patch_get(monkeypatch, _get)

    payload = probe_health('host', 8765, 'bad-token')
    assert payload['scheme'] == 'https'
    assert payload['status_code'] == 401
    # Body is intentionally empty for non-200 (probe doesn't trust
    # error bodies); the UI uses status_code alone.
    assert payload['body'] == {}


def test_probe_client_connection_checks_share_after_health_success(monkeypatch):
    """Issue 5: the wizard must validate the SMB staging share, not just
    the RPC /health endpoint.

    2026-04-23: updated for the classified-probe API. The dialog now
    calls ``probe_share_access_classified`` (which internally calls
    ``probe_share_access`` with a ``timeout`` kwarg). The fake must
    accept ``timeout`` to match the production signature.
    """
    calls: list[str] = []

    monkeypatch.setattr(
        'ui.first_run_dialog.probe_health',
        lambda host, port, token: {
            'host': host,
            'port': port,
            'scheme': 'https',
            'status_code': 200,
            'body': {'version': '1.0.0'},
        },
    )

    def _probe_share_access(path, *, timeout=5.0):
        calls.append(path)

    monkeypatch.setattr('utils.upload_staging.probe_share_access', _probe_share_access)

    payload = probe_client_connection(
        'BRAI29',
        8765,
        'token-x',
        r'\\BRAI29\\TMFiles\\_staging',
    )

    assert payload['status_code'] == 200
    assert payload.get('share_error') is None
    assert calls == [r'\\BRAI29\\TMFiles\\_staging']


def test_probe_client_connection_surfaces_share_auth_error(monkeypatch):
    """Issue 5: a healthy RPC server with bad SMB credentials must not
    report "all checks passed".

    2026-04-23 (F-share-probe-classify): the wizard now translates
    auth failures via the classifier into a tailored
    CREDENTIALS_REJECTED user message instead of forwarding the raw
    exception text. Verify the structured payload carries:
      * ``share_status`` = 'credentials_rejected'
      * ``share_error`` = the tailored remediation message
      * ``share_detail`` = the original exception text (for log)
    """
    from utils import upload_staging

    monkeypatch.setattr(
        'ui.first_run_dialog.probe_health',
        lambda host, port, token: {
            'host': host,
            'port': port,
            'scheme': 'https',
            'status_code': 200,
            'body': {'version': '1.0.0'},
        },
    )
    monkeypatch.setattr(
        'utils.upload_staging.probe_share_access',
        mock.Mock(
            side_effect=upload_staging.UNCAuthenticationError(
                'share auth failed'
            )
        ),
    )

    payload = probe_client_connection(
        'BRAI29',
        8765,
        'token-x',
        r'\\BRAI29\\TMFiles\\_staging',
    )

    assert payload['status_code'] == 200
    assert payload['share_status'] == 'credentials_rejected'
    # Tailored remediation message (classifier output), NOT the raw
    # 'share auth failed' text.
    assert 'credentials' in payload['share_error'].lower()
    # Raw exception text preserved in share_detail for log analysis.
    assert 'share auth failed' in payload['share_detail']
