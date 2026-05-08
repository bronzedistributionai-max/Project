"""Step 7: launcher.start_rpc_server() / shutdown() smoke tests."""

import time

import pytest
import requests

from server import launcher, rpc_app


@pytest.fixture
def started_server():
    server = launcher.start_rpc_server(
        host="127.0.0.1", port=8801, token="launch-token", log_level="error"
    )
    yield server
    launcher.shutdown(timeout_seconds=2.0)


def _free_port(default: int) -> int:
    import socket
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def test_start_and_health_endpoint():
    port = _free_port(8801)
    try:
        launcher.start_rpc_server(
            host="127.0.0.1", port=port, token="x", log_level="error"
        )
        # Poll /health
        deadline = time.monotonic() + 5.0
        last = None
        while time.monotonic() < deadline:
            try:
                last = requests.get(
                    f"http://127.0.0.1:{port}/health", timeout=1,
                    headers={"Authorization": "Bearer x"},
                )
                if last.status_code == 200:
                    break
            except Exception:
                pass
            time.sleep(0.1)
        assert last is not None and last.status_code == 200
        assert "version" in last.json()
    finally:
        launcher.shutdown(timeout_seconds=3.0)
    assert launcher.is_running() is False


def test_double_start_returns_existing():
    port = _free_port(8802)
    try:
        s1 = launcher.start_rpc_server(
            host="127.0.0.1", port=port, token="x", log_level="error"
        )
        s2 = launcher.start_rpc_server(
            host="127.0.0.1", port=port, token="x", log_level="error"
        )
        assert s1 is s2
    finally:
        launcher.shutdown(timeout_seconds=3.0)


# ── F-26 (2026-04-19) — TLS required by default for non-loopback ─────────
def test_F26_non_loopback_without_tls_refuses_when_required(monkeypatch):
    """F-26: refuse to start the RPC server on a non-loopback bind without
    TLS, unless ``tls_required=false`` is set in app_config.

    Pre-fix: the function only logged a CRITICAL warning and proceeded —
    a deployment that lost the ``cryptography`` package silently shipped
    the bearer token in cleartext to every LAN host. Post-fix: a clear
    RuntimeError is raised that names the three opt-out paths.
    """
    # Force "no TLS available" by stubbing _resolve_tls_paths to (None, None).
    monkeypatch.setattr(
        launcher, '_resolve_tls_paths', lambda actual_bind_host=None: (None, None),
    )
    # Stub tls_cert.is_available so the self-heal block also gives up.
    from utils import tls_cert as _tls_mod
    monkeypatch.setattr(_tls_mod, 'is_available', lambda: False)

    # Stub app_config.get to return tls_required=True (the new default).
    from utils import app_config
    monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
        True if key == 'tls_required' else default
    ))

    with pytest.raises(RuntimeError, match='F-26'):
        launcher.start_rpc_server(
            host='192.168.1.5',  # non-loopback
            port=_free_port(8803),
            token='x' * 32,
            log_level='error',
        )
    # Defensive cleanup: launcher.shutdown is safe even if start raised
    # before _server was assigned.
    launcher.shutdown(timeout_seconds=1.0)


def test_F26_default_tls_required_is_True():
    """F-26: the secure-by-default value of ``tls_required`` is True.

    Verifies the new schema entry in DEFAULTS — guarantees that a
    deployment that doesn't set the key explicitly gets the gate.
    """
    from utils import app_config
    # _DEFAULTS dict is the source of truth for first-launch config.
    assert 'tls_required' in app_config._DEFAULTS
    assert app_config._DEFAULTS['tls_required'] is True, (
        f'F-26 regressed: tls_required default flipped to '
        f'{app_config._DEFAULTS["tls_required"]!r}. The audit fix mandates '
        f'True (secure-by-default) — operators MUST opt out explicitly.'
    )


def test_F26_loopback_passes_gate_even_when_required():
    """F-26 boundary: 127.0.0.1 / localhost / ::1 binds bypass the gate
    (no LAN exposure). The gate logic in launcher.py uses an explicit
    membership check; this test pins that contract.

    Why source-inspection: a real start_rpc_server call requires a free
    port, uvicorn boot, and pid_lock — too heavy for a contract test.
    The actual end-to-end paths are exercised by
    ``test_start_and_health_endpoint`` above (loopback) and the F-26
    refuses test (non-loopback raise).
    """
    import inspect
    src = inspect.getsource(launcher.start_rpc_server)
    # The gate predicate must list the three loopback names so
    # 127.0.0.1 / localhost / ::1 binds skip the F-26 check.
    assert '"127.0.0.1"' in src and '"localhost"' in src and '"::1"' in src, (
        'F-26 regressed: loopback exemption list changed shape. The gate '
        'must let 127.0.0.1, localhost, and ::1 binds proceed without '
        'the TLS-required check.'
    )
    # The raise must mention F-26 so a stack trace ties back to this fix.
    assert "F-26" in src, (
        'F-26 regressed: the RuntimeError no longer carries the F-26 tag. '
        'Operators searching logs for the fix marker will be misled.'
    )
