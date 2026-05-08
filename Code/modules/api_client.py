"""modules/api_client.py
============================================================================
Client-side RPC proxy that mimics the data-layer modules.

When ``main.py`` runs in role=client, it monkey-patches sys.modules so that
``modules.cases_db`` etc. resolve to the proxies defined here. UI code keeps
calling ``cases_db.get_filtered({})`` unchanged.

Implements:
    - Bearer auth + X-Caller-User (R5-1 URL-encoded) + X-Caller-Scope
    - Retry with exponential backoff (R4-9: 0.5s, 1.5s, 4.5s)
    - 60s default timeout (R4-9), 300s for import_writer.write
    - SCOPE_AWARE_FUNCTIONS auto-injection (F-2 / R7-1 fallback)
    - POST_RPC_EVENTS local re-publish (F-3)
    - File staging interception for single-call file-bearing functions (F-4 A)
    - is_dispatch_enabled() flag for R9-2 version-mismatch hard stop
    - Default limit=2000 injection for paginated reads (R3-3)

NOTE on R7-1: the structural fix for scope is the X-Caller-Scope header
read by the server middleware. SCOPE_AWARE_FUNCTIONS remains as defense-
in-depth.

────────────────────────────────────────────────────────────────────────────
Batch 06 / Snake.md 3.25 — ``_session.headers`` policy
────────────────────────────────────────────────────────────────────────────
``requests.Session`` is thread-safe for sending requests (one request per
thread at a time, via internal pool) but NOT thread-safe for mutating
``session.headers``. After ``configure()`` returns, ``_session.headers``
MUST NOT be mutated. Per-call headers travel through the ``headers=``
kwarg of ``_session.post`` / ``_session.get`` and are merged into the
request — they never touch the shared session dict.

The only intentional post-configure mutation is ``refresh_token`` (future
work) which must rebuild the session under ``_lock``.
"""

from __future__ import annotations

import getpass
import logging
import sys
import threading
import time
import traceback
import types
import urllib.parse
from typing import Any, Callable

import requests
from requests.adapters import HTTPAdapter

from utils import rpc_types
from utils.exceptions import AuthenticationError, RPCError
from utils.setting_keys import Events

logger = logging.getLogger(__name__)


class _PinnedHTTPSAdapter(HTTPAdapter):
    """HTTPAdapter that enforces TLS certificate fingerprint pinning.

    error.md #34 (C1): urllib3's ``assert_fingerprint`` validates the
    SHA-256 hash of the server's DER-encoded certificate at connect
    time. If the hash does not match the pinned value, urllib3 raises
    ``SSLError`` and the handshake is aborted — the RPC request body
    is never sent, so a MITM presenting any other self-signed cert
    cannot capture the token.

    Pinning supersedes standard CA validation, which is exactly what
    self-signed deployments need: ``verify=False`` disables the CA
    check (correct for self-signed) and ``assert_fingerprint`` adds
    identity verification back. Without the pin, self-signed deploys
    either skip validation entirely (token-stealing exposure) or
    require operators to install the server's cert into every
    client's CA store (operational pain that breaks on every cert
    rotation).
    """

    def __init__(self, *args, fingerprint: str = "", **kwargs):
        self._pin = fingerprint.strip().lower() if fingerprint else ""
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        if self._pin:
            # urllib3 accepts both ``aabbcc...`` and ``aa:bb:cc...``.
            # We normalize to plain hex at configure-time, so pass
            # through unchanged.
            pool_kwargs['assert_fingerprint'] = self._pin
        return super().init_poolmanager(
            connections, maxsize, block, **pool_kwargs,
        )


# ── Configuration ──────────────────────────────────────────────────────
_session: requests.Session | None = None
_base_url: str = ""
_token: str = ""
_verify: bool | str = True  # Batch 05 / Snake.md 3.1: TLS CA control
_pinned_fingerprint: str = ""  # error.md #34 (C1): SHA-256 hex of expected server cert
_dispatch_enabled: bool = True
_lock = threading.Lock()
_transport_floor_base_url: str = ""
_transport_floor_token: str = ""
_transport_floor_verify: bool | str = True
_transport_floor_fingerprint: str = ""
_last_configure_attempt_base_url: str = ""
_last_configure_attempt_thread: str = ""
_last_configure_attempt_stack: str = ""

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _is_loopback_host(host: str | None) -> bool:
    return (host or "").strip().lower() in _LOOPBACK_HOSTS


def _is_insecure_non_loopback_base(base_url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(base_url.rstrip("/"))
    except Exception:
        return False
    return parts.scheme.lower() == "http" and not _is_loopback_host(parts.hostname)


def _is_secure_non_loopback_base(base_url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(base_url.rstrip("/"))
    except Exception:
        return False
    return parts.scheme.lower() == "https" and not _is_loopback_host(parts.hostname)


def _build_session(
    *,
    token: str,
    verify: bool | str,
    pinned_fingerprint: str,
) -> requests.Session:
    """Create a fully-configured requests.Session for the current endpoint."""
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    s.headers["X-Caller-User"] = urllib.parse.quote(getpass.getuser(), safe="")
    s.headers["Content-Type"] = "application/json"
    s.verify = verify
    adapter = HTTPAdapter(
        pool_connections=25,
        pool_maxsize=25,
        max_retries=0,
    )
    https_adapter: HTTPAdapter
    if pinned_fingerprint:
        https_adapter = _PinnedHTTPSAdapter(
            pool_connections=25,
            pool_maxsize=25,
            max_retries=0,
            fingerprint=pinned_fingerprint,
        )
    else:
        https_adapter = adapter
    s.mount("http://", adapter)
    s.mount("https://", https_adapter)
    return s


def _clear_transport_floor_locked() -> None:
    global _transport_floor_base_url, _transport_floor_token
    global _transport_floor_verify, _transport_floor_fingerprint
    global _last_configure_attempt_base_url, _last_configure_attempt_thread
    global _last_configure_attempt_stack
    _transport_floor_base_url = ""
    _transport_floor_token = ""
    _transport_floor_verify = True
    _transport_floor_fingerprint = ""
    _last_configure_attempt_base_url = ""
    _last_configure_attempt_thread = ""
    _last_configure_attempt_stack = ""


def _reset_test_state() -> None:
    """Tests only: clear api_client runtime globals between scenarios."""
    global _session, _base_url, _token, _verify, _pinned_fingerprint
    global _dispatch_enabled
    with _lock:
        old_session = _session
        _session = None
        _base_url = ""
        _token = ""
        _verify = True
        _pinned_fingerprint = ""
        _dispatch_enabled = True
        _clear_transport_floor_locked()
    _shutdown_event.clear()
    if old_session is not None:
        try:
            old_session.close()
        except Exception:
            pass


def configure(
    *,
    base_url: str,
    token: str,
    verify: bool | str | None = None,
    tls_fingerprint: str | None = None,
) -> None:
    """Set the RPC endpoint. Called once by main.py at startup in client mode.

    Batch 05 / Snake.md 3.1: ``verify`` maps directly to
    ``requests.Session.verify``:
      - ``True``  → validate using the system CA bundle (default, safest).
      - ``False`` → disable verification (dev only — loudly warn).
      - ``str``   → path to a CA bundle (self-signed server cert).
    ``None`` preserves the default ``True``.

    error.md #34 (C1): ``tls_fingerprint`` enables cert pinning for
    self-signed servers. When set, EVERY successful HTTPS response
    is checked against this SHA-256 hex fingerprint BEFORE the body
    is parsed — a MITM presenting a different self-signed cert is
    detected and the request is rejected. Pinning supersedes the
    ``verify`` flag: even with ``verify=False`` (common for self-
    signed), pinning still guarantees identity. Pass ``None`` to
    leave the current pin unchanged; pass ``""`` to explicitly clear.
    """
    global _session, _base_url, _token, _verify, _pinned_fingerprint
    global _transport_floor_base_url, _transport_floor_token
    global _transport_floor_verify, _transport_floor_fingerprint
    global _last_configure_attempt_base_url, _last_configure_attempt_thread
    global _last_configure_attempt_stack
    normalized_base_url = base_url.rstrip("/")
    effective_verify = True if verify is None else verify
    import traceback as _tb
    attempt_thread = threading.current_thread().name
    attempt_stack = ''.join(_tb.format_stack(limit=20))
    blocked_downgrade = False
    blocked_floor = ""
    # F-023 audit fix: serialize with _lock so a concurrent request on a
    # background thread cannot read a half-updated (_base_url, _session) pair.
    with _lock:
        if _session is None or not _base_url:
            # Cold start / test teardown: any previous transport floor belongs
            # to a dead session and must not leak into the next lifecycle.
            _clear_transport_floor_locked()
        _last_configure_attempt_base_url = normalized_base_url
        _last_configure_attempt_thread = attempt_thread
        _last_configure_attempt_stack = attempt_stack
        if (
            _transport_floor_base_url
            and _is_insecure_non_loopback_base(normalized_base_url)
        ):
            blocked_downgrade = True
            blocked_floor = _transport_floor_base_url
            _old_session = None
            s = _session
        else:
            if tls_fingerprint is None:
                effective_fingerprint = _pinned_fingerprint
            else:
                effective_fingerprint = tls_fingerprint.strip().lower()
            # CLI-01 FIX (2026-04-17): preserve the old session so we can
            # close it AFTER the lock is released. Without this, every
            # reconfigure (token rotation, server switch) leaks the previous
            # Session's connection pool (pool_maxsize=25 sockets x HTTP+HTTPS)
            # until Python GC eventually collects it.
            _old_session = _session
            _base_url = normalized_base_url
            _token = token
            _verify = effective_verify
            _pinned_fingerprint = effective_fingerprint
            if _is_secure_non_loopback_base(_base_url):
                _transport_floor_base_url = _base_url
                _transport_floor_token = _token
                _transport_floor_verify = _verify
                _transport_floor_fingerprint = _pinned_fingerprint
            if (
                _verify is False
                and _base_url.startswith("https://")
                and not _pinned_fingerprint
            ):
                # Only warn when NEITHER verify nor a pin is protecting us.
                # With a pin, verify=False is the correct mode for self-
                # signed certs.
                logger.warning(
                    'api_client.configure: TLS verification is DISABLED for %s '
                    'AND no fingerprint pin is configured. This is only safe in '
                    'development. Set "tls_fingerprint" in app_config.json or '
                    'use a cert from a trusted CA for production.',
                    _base_url,
                )
            s = _build_session(
                token=_token,
                verify=_verify,
                pinned_fingerprint=_pinned_fingerprint,
            )
        # Batch 06 / Snake.md 3.12: larger connection pool so UI
        # multi-refresh bursts (table + sidebar + change_listener +
        # watchdog) don't serialise on the default 10-connection pool.
        # ``max_retries=0`` disables urllib3-level retry — we handle
        # retries explicitly in ``_post_rpc`` with Retry-After aware
        # backoff below.
        # error.md #34 (C1): pinned HTTPS adapter when a fingerprint
        # is configured. Plain-HTTP mounts use the stock adapter so
        # legacy deployments keep working.
        adapter = HTTPAdapter(
            pool_connections=25,
            pool_maxsize=25,
            max_retries=0,
        )
        https_adapter: HTTPAdapter
        if _pinned_fingerprint:
            https_adapter = _PinnedHTTPSAdapter(
                pool_connections=25,
                pool_maxsize=25,
                max_retries=0,
                fingerprint=_pinned_fingerprint,
            )
        else:
            https_adapter = adapter
        s.mount("http://", adapter)
        s.mount("https://", https_adapter)
        _session = s
    if blocked_downgrade:
        logger.critical(
            'api_client.configure: refused insecure HTTP downgrade to %s '
            'because secure transport is already pinned at %s. '
            'This indicates a mid-session transport regression. '
            'thread=%s\n%s',
            normalized_base_url,
            blocked_floor,
            attempt_thread,
            attempt_stack,
        )
        return
    # CLI-01 FIX (2026-04-17): close the previous session outside the
    # lock so an in-flight request (holding _lock-free readers) can
    # finish naturally. Session.close() only tears down idle pool sockets
    # — active HTTP calls on that session complete before the socket is
    # actually closed. Without this, every reconfigure leaked 25×2 pool
    # slots until Python garbage-collected the old Session eventually.
    if _old_session is not None and _old_session is not s:
        try:
            _old_session.close()
        except Exception as _close_exc:
            logger.debug(
                'api_client.configure: old session close raised: %s',
                _close_exc,
            )
    _install_http_connection_tracer()


def _install_http_connection_tracer() -> None:
    """DIAG-HTTPS-2026-04-20: instrument urllib3 to dump a Python stack
    every time a non-loopback ``HTTPConnectionPool._new_conn`` fires.

    Production runtime evidence shows plaintext-HTTP connections being
    opened to the RPC server mid-session despite ``_base_url`` being
    pinned to ``https://`` at startup. Static analysis cannot account
    for this — every code path either routes through ``_session`` (which
    selects scheme by URL) or only fires at startup. The tracer dumps
    the exact callstack for the offending caller so we can identify the
    rogue source in a single runtime test.

    Properties:
      * Idempotent — multiple ``configure()`` calls install the patch once.
      * Loopback-skipped — ``resolve_endpoint`` HTTP fallback and the
        first-run wizard probe sometimes legitimately hit ``http://``,
        but only on loopback or during startup; the filter focuses logs
        on the production regression.
      * Captures urllib3 internals only — does NOT alter behaviour.
        The original ``_new_conn`` is invoked unmodified after logging.
    REMOVE this function and its call once the rogue caller is identified.
    """
    try:
        import urllib3.connectionpool as _cp
        import traceback as _tb
        if getattr(_cp, '_DIAG_HTTPS_TRACE_INSTALLED', False):
            return
        _orig_new_conn = _cp.HTTPConnectionPool._new_conn

        def _traced_new_conn(self):
            host_norm = (self.host or '').strip().lower()
            if host_norm not in ('127.0.0.1', 'localhost', '::1'):
                logger.error(
                    'DIAG-HTTPS: HTTPConnectionPool._new_conn host=%s '
                    'port=%s — rogue HTTP attempt to non-loopback host. '
                    'Stack:\n%s',
                    self.host, self.port,
                    ''.join(_tb.format_stack()),
                )
            return _orig_new_conn(self)

        _cp.HTTPConnectionPool._new_conn = _traced_new_conn
        _cp._DIAG_HTTPS_TRACE_INSTALLED = True
        logger.info(
            'DIAG-HTTPS: urllib3.HTTPConnectionPool._new_conn instrumented '
            '(non-loopback HTTP attempts will dump a stack trace at ERROR).'
        )
    except Exception as exc:
        logger.warning(
            'DIAG-HTTPS: failed to install HTTPConnectionPool tracer: %s', exc,
        )


def _snapshot() -> tuple[requests.Session, str]:
    """CLI-01 FIX (2026-04-17): atomic snapshot of (_session, _base_url).

    Every long-lived reader thread (the import progress poller, the
    change_listener long-poll loop, background watchdog) previously
    captured ``_session`` and ``_base_url`` as free variables and saw
    a potentially-torn pair when ``configure()`` swapped them. This
    helper returns a consistent pair acquired under the same lock
    writers use, and raises if the module has not been configured.

    ────────────────────────────────────────────────────────────────
    F-18 INVARIANT (P4 Day 5, 2026-04-19)
    ────────────────────────────────────────────────────────────────
    Every read of ``_session`` OR ``_base_url`` outside of
    ``configure()`` itself MUST go through ``_snapshot()``. Reading
    them as free variables — even adjacently in the same function —
    re-introduces the torn-pair race that closed in this fix:

        # WRONG — torn pair if configure() lands between these two reads:
        s = _session
        u = _base_url

        # WRONG — closed-session race if configure() lands between
        # is_configured() and the actual .post():
        if not is_configured(): raise ...
        _session.post(_base_url + '/x', ...)

        # RIGHT — atomic pair captured under _lock:
        s, base = _snapshot()
        s.post(base + '/x', ...)

    Long-lived flows (retry loops in ``_post_rpc``, the import
    poll loop in ``_start_import_session``) capture the snapshot
    ONCE at entry and reuse it for the lifetime of the operation —
    a configure() that lands mid-flow does not retroactively
    re-route in-flight requests, by design (mid-flow reconfigure
    semantics are undefined).

    Tests that pin this invariant live in
    ``tests/test_api_client_F18_F19_F20.py`` (the test file's
    docstring lists the four scenarios that fail loudly if a
    future patch reintroduces a free-variable read).
    ────────────────────────────────────────────────────────────────
    """
    global _session, _base_url, _token, _verify, _pinned_fingerprint
    repaired_session: requests.Session | None = None
    stale_session: requests.Session | None = None
    stale_base_url = ""
    restore_target = ""
    restore_attempt_base = ""
    restore_attempt_thread = ""
    restore_attempt_stack = ""
    with _lock:
        if _session is None or not _base_url:
            raise RuntimeError("api_client not configured")
        if (
            _transport_floor_base_url
            and _is_insecure_non_loopback_base(_base_url)
        ):
            stale_session = _session
            stale_base_url = _base_url
            restore_target = _transport_floor_base_url
            restore_attempt_base = _last_configure_attempt_base_url
            restore_attempt_thread = _last_configure_attempt_thread
            restore_attempt_stack = _last_configure_attempt_stack
            _base_url = _transport_floor_base_url
            _token = _transport_floor_token
            _verify = _transport_floor_verify
            _pinned_fingerprint = _transport_floor_fingerprint
            repaired_session = _build_session(
                token=_token,
                verify=_verify,
                pinned_fingerprint=_pinned_fingerprint,
            )
            _session = repaired_session
        session = _session
        base = _base_url
    if stale_session is not None and repaired_session is not None:
        try:
            stale_session.close()
        except Exception:
            pass
        logger.critical(
            'api_client._snapshot: detected illegal cleartext downgrade '
            'from %s to secure floor %s and self-healed the client '
            'before dispatching the request. Last configure attempt was '
            '%s on thread=%s.\n%s',
            stale_base_url,
            restore_target,
            restore_attempt_base or '<unknown>',
            restore_attempt_thread or '<unknown>',
            restore_attempt_stack or '<no stack recorded>',
        )
    return session, base


def is_configured() -> bool:
    return _session is not None and bool(_base_url)


def is_dispatch_enabled() -> bool:
    """R9-2: returns False after a version mismatch is detected."""
    return _dispatch_enabled


def set_dispatch_enabled(enabled: bool) -> None:
    """R9-2: called by the watchdog on RPC_DISABLED / RPC_ENABLED transitions."""
    global _dispatch_enabled
    _dispatch_enabled = enabled


def health(timeout: float = 5.0) -> dict[str, Any]:
    """Probe /health. Raises requests.RequestException on failure."""
    # F-18 FIX (2026-04-19): use _snapshot() instead of reading _session
    # / _base_url as free variables. A concurrent configure() can rebind
    # both globals between an is_configured() check and the .get() call,
    # leaving us with a closed session or a torn (old session, new url)
    # pair.
    s, base = _snapshot()
    r = s.get(f"{base}/health", timeout=timeout)
    r.raise_for_status()
    return r.json()


def _extract_cert_hash_via_tls_handshake(
    host: str, port: int, *, timeout: float,
) -> str | None:
    """F-12 fix (2026-04-19): perform a direct TLS handshake to extract
    the peer cert's SHA-256 hash, WITHOUT sending any HTTP body or
    Authorization header.

    Used by ``recover_via_discovery`` to verify a candidate's cert
    against the pinned hash BEFORE sending the bearer token. Pre-fix:
    the discovery probe sent the token over plaintext-or-unverified-TLS
    to any LAN host that responded — a rogue server could harvest the
    token and impersonate the legitimate server later.

    Returns:
        Hex sha256 of the peer cert (DER) on success.
        ``None`` on any handshake failure (host unreachable, TLS error,
        cert unobtainable). Caller must treat None as "skip this host".

    Why ``check_hostname=False`` + ``CERT_NONE``: the standard PKI verify
    chain requires a CA-trusted cert. Self-signed certs (the audit-grade
    deployment) do NOT chain to a public CA. The hash pin REPLACES the
    chain validation — strictly stronger because it ties to a specific
    key, not to any cert any CA might issue for the host.
    """
    import hashlib
    import socket
    import ssl

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert_der = ssock.getpeercert(binary_form=True)
        if not cert_der:
            return None
        return hashlib.sha256(cert_der).hexdigest()
    except Exception as exc:
        logger.debug(
            "F-12: TLS handshake to %s:%s failed (%s)", host, port, exc,
        )
        return None


def resolve_endpoint(
    host: str, port: int, *, probe_timeout: float = 5.0,
) -> tuple[str, str | None]:
    """Probe (host, port) and return (base_url, tls_fingerprint).

    Wizard-bug follow-up (2026-04-20): the runtime client used to
    hardcode ``http://...`` at every ``api_client.configure()``
    callsite in main.py. After F-26 made ``tls_required=True`` the
    default for non-loopback binds, a fresh server install runs on
    HTTPS — the old plain-HTTP runtime client hit the TLS handler,
    which closed the connection without responding. The wizard's
    Test Connection was fixed first (probe_health), but the gap
    between "wizard says OK" and "runtime fails immediately" is a
    misleading user experience worth closing at the API boundary,
    not just at one UI screen.

    Algorithm — single-source-of-truth for HTTPS-vs-HTTP detection:

      1. Try a TLS handshake on (host, port). If it succeeds:
         - Capture the cert's SHA-256 hex (cert pin material).
         - Confirm /health responds on HTTPS (with verify=False
           because the caller may not have a stored pin yet).
         - Return ('https://host:port', fingerprint).

      2. If the TLS handshake fails: the server is either plain
         HTTP or unreachable. Try /health on HTTP:
         - On 200 / any HTTP response: return ('http://...', None).
         - On a refused/timeout/DNS error: terminal failure.

      3. Terminal failure → raise RuntimeError. Caller decides
         whether to surface as "server down" vs continue with a
         best-effort base_url.

    The fingerprint comes from the SAME function the F-12 discovery
    sweep uses (``_extract_cert_hash_via_tls_handshake``), so a
    server certificate the wizard pins via Discovery is the SAME
    blob the runtime would extract here. Self-consistency guaranteed.

    Tests pin this contract in
    ``tests/test_api_client_resolve_endpoint.py``.
    """
    import requests as _requests
    import urllib3 as _urllib3
    _urllib3.disable_warnings(_urllib3.exceptions.InsecureRequestWarning)

    # Step 1: try HTTPS via the same TLS handshake the discovery
    # sweep uses. This both confirms the server speaks TLS AND
    # captures the cert SHA-256 in a single round-trip.
    fp = _extract_cert_hash_via_tls_handshake(host, port, timeout=probe_timeout)
    if fp:
        # Confirm the HTTPS app layer responds (not just the TLS
        # handshake — the server might be a TLS terminator that
        # forwards to a dead backend).
        try:
            _requests.get(
                f'https://{host}:{port}/health',
                timeout=probe_timeout,
                verify=False,
            )
            logger.info(
                "api_client.resolve_endpoint: %s:%s reachable via HTTPS "
                "(cert sha256=%s...)", host, port, fp[:12],
            )
            return f'https://{host}:{port}', fp
        except Exception as exc:
            logger.debug(
                "api_client.resolve_endpoint: TLS handshake worked but "
                "HTTPS /health failed for %s:%s (%s) — falling through "
                "to HTTP probe", host, port, exc,
            )

    # Step 2: HTTPS unavailable. Try plain HTTP.
    try:
        r = _requests.get(
            f'http://{host}:{port}/health', timeout=probe_timeout,
        )
        # Any HTTP response (even 401 / 404) confirms the server
        # speaks plain HTTP. The caller's configure() will set the
        # bearer token; we only care about reachability + scheme here.
        logger.info(
            "api_client.resolve_endpoint: %s:%s reachable via HTTP "
            "(status=%s)", host, port, r.status_code,
        )
        return f'http://{host}:{port}', None
    except Exception as http_exc:
        # Neither scheme reachable. This is a real network issue
        # (server down, firewall, wrong host) — surface to caller.
        raise RuntimeError(
            f"resolve_endpoint: {host}:{port} unreachable on both "
            f"HTTPS (TLS handshake failed) and HTTP ({type(http_exc).__name__}: "
            f"{http_exc}). Verify the server is running and the host/port "
            f"are correct."
        ) from http_exc


def recover_via_discovery(*, timeout_per_host: float = 3.0) -> dict | None:
    """error.md #35 (C2): when the cached host is unreachable, sweep
    the LAN for a server that answers /health with OUR token.

    Returns a dict ``{"host": str, "port": int, "tls_fingerprint": str|None}``
    when exactly one matching server is found, else ``None``.

    Intended flow for the caller:
        1. ``health()`` fails (ConnectionError, etc.)
        2. caller invokes ``recover_via_discovery``
        3. if a match is found, caller rewrites ``app_config.json``
           with the new host, invalidates the cache, re-runs
           ``configure`` with the new ``base_url``, and retries

    Safety properties:
      * Uses the cached token — any server that responds to /health
        with 200 WHILE presenting the expected token is the right one.
        A rogue server on the LAN with a DIFFERENT token fails auth
        (returns 401) and is skipped.
      * Returns None when zero or multiple servers match so the
        caller never auto-connects to an ambiguous candidate — wizard
        must surface the list and let the user choose.
    """
    if not is_configured():
        return None
    try:
        from utils import lan_discovery
    except ImportError:
        return None
    try:
        found = lan_discovery.discover(timeout=2.0)
    except Exception as exc:
        logger.warning("recover_via_discovery: discovery failed: %s", exc)
        return None
    if not found:
        logger.info("recover_via_discovery: no servers found on LAN")
        return None

    # F-12 fix (2026-04-19): load the pinned cert hash from app_config
    # so HTTPS probes can verify the server BEFORE sending the bearer
    # token. Without this, a rogue LAN host that responds to discovery
    # could harvest the token by serving any TLS cert it pleased.
    pinned_hash = ''
    try:
        from utils import app_config as _ac
        pinned_hash = (_ac.get('tls_fingerprint', '') or '').strip().lower()
    except Exception as _cfg_exc:
        logger.debug(
            'F-12: could not load tls_fingerprint from app_config (%s) — '
            'HTTPS probes will be refused (cannot verify cert).', _cfg_exc,
        )

    # Probe each candidate's /health with our token. Use a LOCAL
    # session (not _session) so pins/fingerprints from the stale
    # config don't interfere with a probe to the renamed host.
    # F-12 patch (2026-04-19): the loopback set must match launcher.py's
    # F-26 exemption list so the client + server agree on which hosts
    # may legitimately use plaintext HTTP. Any drift here re-opens the
    # downgrade gap.
    _LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")

    def _is_loopback(host_value: str) -> bool:
        return (host_value or "").strip().lower() in _LOOPBACK_HOSTS

    matches: list[dict] = []
    import requests as _req
    probe = _req.Session()
    probe.headers["Authorization"] = f"Bearer {_token}"
    probe.verify = False  # probing a newly-discovered host — cert may not match
    for desc in found:
        host, port = desc["host"], desc["port"]
        # Try HTTPS first (most likely if the old config was HTTPS),
        # then HTTP. Servers that answer either protocol are accepted;
        # we just need to identify the host.
        for scheme in ("https", "http"):
            url = f"{scheme}://{host}:{port}/health"

            # F-12 fix (2026-04-19): for HTTPS probes, verify the cert
            # hash matches the pinned value BEFORE sending the bearer
            # token. Pre-fix sequence (token sent on every HTTPS probe
            # to any responder) leaked the token to rogue servers. New
            # sequence: handshake → hash → verify → token.
            if scheme == "https":
                if not pinned_hash:
                    # Cannot verify identity without a pinned hash —
                    # refuse to send the token. Log so an operator who
                    # wonders why discovery doesn't find the server can
                    # see the gap (need to re-issue the invite to seed
                    # a fingerprint).
                    logger.warning(
                        "F-12: refusing HTTPS discovery probe to %s:%s — "
                        "no tls_fingerprint pinned in app_config (cannot "
                        "verify server identity, token would leak to any "
                        "responder).",
                        host, port,
                    )
                    continue  # skip HTTPS, try HTTP
                actual_hash = _extract_cert_hash_via_tls_handshake(
                    host, port, timeout=timeout_per_host,
                )
                if actual_hash is None:
                    continue  # handshake failed, try next scheme
                if actual_hash != pinned_hash:
                    logger.warning(
                        "F-12: %s:%s presented cert hash %s, pinned %s — "
                        "skipping (possible rogue server / MITM attempt).",
                        host, port, actual_hash[:16] + '…',
                        pinned_hash[:16] + '…',
                    )
                    continue  # skip HTTPS — DO NOT fall through to HTTP (downgrade)
                # Cert verified — safe to send token over this connection.

            # F-12 patch (2026-04-19): refuse HTTP on non-loopback hosts.
            # Pre-patch: HTTPS-pin-mismatch fell through to HTTP, leaking
            # the bearer token in cleartext to whichever server answered
            # — exactly the downgrade attack the F-12 fix was meant to
            # close. Mirror launcher.py's F-26 loopback exemption so
            # client and server agree on which hosts may use plaintext.
            if scheme == "http" and not _is_loopback(host):
                logger.warning(
                    "F-12: refusing HTTP probe to non-loopback host %s:%s "
                    "(would leak bearer token in cleartext). Set up TLS "
                    "on the server (see F-26 in app_config.json) and "
                    "re-issue an invite with a pinned tls_fingerprint.",
                    host, port,
                )
                continue  # skip — neither HTTPS nor HTTP is safe here

            try:
                r = probe.get(url, timeout=timeout_per_host)
                if r.status_code == 200:
                    matches.append({
                        "host": host,
                        "port": port,
                        "scheme": scheme,
                        "version": desc.get("version", ""),
                    })
                    break  # found via this scheme; don't also probe the other
            except Exception:
                continue  # try next scheme / host

    if len(matches) == 0:
        logger.warning(
            "recover_via_discovery: %d server(s) on LAN, NONE accepted our "
            "token — the server may have rotated tokens or this client is "
            "no longer authorised.", len(found),
        )
        return None
    if len(matches) > 1:
        # Ambiguous — caller must prompt the user. Log the candidates
        # for forensics.
        logger.warning(
            "recover_via_discovery: %d candidates accepted our token — "
            "refusing to auto-connect, UI must disambiguate. Hosts: %s",
            len(matches), [m["host"] for m in matches],
        )
        return None
    winner = matches[0]
    logger.info(
        "recover_via_discovery: server found at %s://%s:%s (previously "
        "cached host was unreachable)",
        winner["scheme"], winner["host"], winner["port"],
    )
    return winner


def get_diagnostic(timeout: float = 10.0) -> dict[str, Any]:
    """Fetch /diagnostic from the server (F-002 audit fix).

    Public API so callers don't need to access _session/_base_url directly.
    """
    # F-18 FIX (2026-04-19): _snapshot() — see health() for rationale.
    s, base = _snapshot()
    r = s.get(f"{base}/diagnostic", timeout=timeout)
    if r.status_code == 200:
        return r.json()
    return {"error": f"HTTP {r.status_code}: {r.text[:200]}"}


_POLL_CHANGES_MAX_BYTES = 5 * 1024 * 1024  # Batch 06 / Snake.md 3.17


def poll_changes(since: int, timeout: int = 30) -> dict[str, Any]:
    """Long-poll /changes from the server (F-002 audit fix).

    Public API so change_listener doesn't need _session/_base_url directly.
    Raises requests.RequestException on transport failure.

    Batch 06 / Snake.md 3.17: refuse to materialise responses over
    5 MB. A malicious server (or compromised DNS) returning a 10 GB
    JSON body would OOM the client — ``r.json()`` pulls the entire
    payload into memory. 5 MB comfortably covers ~50k change events
    (a full-resync payload is several orders of magnitude smaller);
    anything beyond that is pathological and the correct response is
    to force the client into full_resync mode on the next poll.
    """
    # F-18 FIX (2026-04-19): _snapshot() — see health() for rationale.
    # CLI-19 FIX (2026-04-17): stream=True + bounded chunk reader. The old
    # code relied on Content-Length alone; a MITM / hostile server can
    # omit it (Transfer-Encoding: chunked) and stream an unbounded body
    # past the 5 MB cap, OOMing the client — the very scenario the cap
    # was meant to prevent.
    s, base = _snapshot()
    r = s.get(
        f"{base}/changes",
        params={"since": since, "timeout": timeout},
        timeout=timeout + 5,
        stream=True,
    )
    try:
        # AC-2 fix (2026-04-20): explicit 401/403 → AuthenticationError
        # mapping. Mirrors the same mapping in _post_rpc (line 1021-1029).
        # Without this, raise_for_status() below raised
        # requests.HTTPError, which change_listener._loop catches under
        # generic Exception → keeps polling forever with a bad token.
        # AuthenticationError is the signal the listener uses to STOP
        # the poll loop. Reading r.text on a streaming response is
        # safe here because 401/403 bodies are tiny (and we abort
        # before the streaming-cap reader runs anyway).
        if r.status_code in (401, 403):
            try:
                detail = r.json().get("detail", r.text)
            except Exception:
                detail = r.text or f"HTTP {r.status_code}"
            raise AuthenticationError(
                f"Server returned HTTP {r.status_code}: {detail}",
                remote_class=f"HTTP{r.status_code}",
            )
        r.raise_for_status()
        declared = r.headers.get("Content-Length")
        if declared is not None:
            try:
                if int(declared) > _POLL_CHANGES_MAX_BYTES:
                    raise RPCError(
                        f"/changes response too large: {declared} bytes "
                        f"(cap {_POLL_CHANGES_MAX_BYTES})",
                        remote_class="PayloadTooLarge",
                    )
            except (TypeError, ValueError):
                pass
        # Bounded streaming reader — covers the chunked-encoding case.
        buf = bytearray()
        for chunk in r.iter_content(chunk_size=65536):
            if chunk:
                buf.extend(chunk)
                if len(buf) > _POLL_CHANGES_MAX_BYTES:
                    raise RPCError(
                        f"/changes response exceeded {_POLL_CHANGES_MAX_BYTES} "
                        f"bytes during streaming",
                        remote_class="PayloadTooLarge",
                    )
        body = rpc_types.loads(buf.decode('utf-8'))
        # AC-3 / AC-8 fix (2026-04-20): validate the parsed payload is
        # a dict BEFORE returning. The previous code returned whatever
        # rpc_types.loads produced — including lists, None, scalars —
        # which then broke change_listener with AttributeError on the
        # first ``body.get(...)`` call. Surfacing the shape mismatch
        # here as a clear ValueError keeps the failure attributable
        # to the server contract instead of a downstream KeyError or
        # AttributeError that obscures the root cause. Empty body and
        # invalid JSON still surface (unchanged) as JSONDecodeError
        # from rpc_types.loads itself.
        if not isinstance(body, dict):
            raise ValueError(
                f"poll_changes: expected dict response, got "
                f"{type(body).__name__}"
            )
        return body
    finally:
        try:
            r.close()
        except Exception:
            pass


# ── F-2 / R7-1 defense-in-depth: scope-aware function whitelist ────────
# Value = positional index of the ``scope`` parameter in the function
# signature, or ``None`` when ``scope`` is keyword-only (after ``*``).
# The injector (``_maybe_inject_scope``) uses this to skip injection
# when the caller has ALREADY filled the scope slot positionally —
# passing it again via kwargs produces ``TypeError: got multiple values
# for argument 'scope'`` on the server. The 2026-04-23 incident
# (correlation ids a86ee5da96cc / 051c9ccd110e on client imports)
# happened because the map was a plain ``set`` and the old injector
# only inspected kwargs. The meta-test
# ``test_scope_injection_no_positional_collision.py`` pins each entry
# to the matching real signature and trips on drift.
SCOPE_AWARE_FUNCTIONS: dict[str, int | None] = {
    # cases_db — all keyword-only for scope
    "cases_db.insert_case": None,                # (fields, *, scope=None)
    "cases_db.get_all_with_status": None,        # (*, scope='*', limit=None)
    "cases_db.get_all_keys": None,               # (*, scope=None)
    "cases_db.get_filtered": None,               # (filters, *, scope=None, limit=None)
    "cases_db.get_distinct_column_values": None,
    # case_service — keyword-only (R7-1)
    "case_service.create_case": None,
    "case_service.update_case": None,
    # column_meta_db — scope is POSITIONAL_OR_KEYWORD, varies by function
    "column_meta_db.get_all": 0,
    "column_meta_db.get_essential_mapping": 0,
    "column_meta_db.get_user_columns": 0,
    "column_meta_db.get_allowed_fields": 0,
    "column_meta_db.delete_non_essential_columns": 0,
    "column_meta_db.refresh_cache": 0,
    "column_meta_db.get_column_for_role": 1,      # (role, scope=None)
    "column_meta_db.get_column_for_role_safe": 1, # (role, scope=None)
    "column_meta_db.delete_column": 1,            # (column_name, scope=None)
    "column_meta_db.reorder_columns": 1,          # (ordered_names, scope=None)
    "column_meta_db.rename_column": 2,            # (column_name, new_display_name, scope=None)
    "column_meta_db.set_essential_role": 2,       # (column_name, role, scope=None)
    "column_meta_db.update_column_type": 2,       # (column_name, column_type, scope=None)
    "column_meta_db.set_visibility": 2,           # (column_name, visible, scope=None)
    "column_meta_db.ensure_column_exists": 3,     # (column_name, display_name, column_type='text', scope=None)
    "column_meta_db.add_column": 4,               # (display_name, column_type, column_name, essential_role, scope=None)
    # import_validator / import_writer / excel_exporter — keyword-only
    "import_validator.validate": None,
    "import_validator.apply_corrections": None,
    "excel_exporter.export_cases": None,
    "import_writer.write": None,
}


# ── F-3 / F-04 (audit 2026-04-19): post-RPC local re-publish — DISABLED.
# Originally re-published an event on the client's local event_bus
# immediately after a successful write, in addition to the same event
# arriving via the /changes long-poll handled by ``utils.change_listener``.
# That dual-publish caused every client-initiated write to fire UI
# subscribers TWICE per write (once here, once when /changes catches up
# ≤ 0.5s later), producing visible double-refreshes in the table widget.
#
# Disabling makes the client mode's event flow identical to standalone
# mode (in standalone, server-side data-layer code is the sole publisher;
# in client mode, ``change_listener`` plays that role). UI latency tops
# out at /changes' 0.5s asyncio.sleep cadence — well under any user-
# perceptible threshold for "just-saved" feedback.
#
# ─────────────────────────────────────────────────────────────────────
# F-04 R3 BEHAVIOR-CHANGE NOTICE (audit follow-up 2026-04-19):
# This is NOT a pure bug fix — it is a measurable behavior change.
#   * BEFORE: event arrived at the local UI subscriber TWICE per write
#     (once at 0 ms via this dict, once at ≤ 500 ms via /changes).
#   * AFTER : event arrives at the local UI subscriber ONCE per write
#     (only via /changes, latency 0–500 ms).
# Operators / support handling a "the table feels slower to update
# after I saved a record" report should look here FIRST — the symptom
# is the expected post-fix behavior, not a regression in change_listener.
# E2E tests that asserted "subscriber called within 50 ms of save"
# will now fail and need their threshold widened to ~600 ms.
# ─────────────────────────────────────────────────────────────────────
#
# The dispatcher (`call`) still calls ``_publish_post_events(qualified)``
# unchanged; the empty dict simply makes it a no-op. Future per-call
# special cases (if any) can be re-added by populating this dict.
POST_RPC_EVENTS: dict[str, list[str]] = {}


# ── F-4 strategy A: auto-stage on these single-call functions ──────────
FILE_PATH_FUNCTIONS: dict[str, list[int]] = {
    # function name → indices of positional args that are local file paths
    # (case_service.create_case/update_case use file_specs which is handled
    # specially below).
}


# ── R3-3: default query limit injection ────────────────────────────────
# `cases_db.get_filtered` and `cases_db.get_all_with_status` now accept an
# optional `limit` kwarg (Round 3 / step 34). The proxy injects
# `default_query_limit` (from app_config.json, default 2000) when the caller
# does not provide one, so first-launch payloads stay under ~4 MB on Wi-Fi.
PAGINATED_READS: set[str] = {
    "cases_db.get_filtered",
    "cases_db.get_all_with_status",
}


# ── Long-running call timeouts ─────────────────────────────────────────
LONG_TIMEOUTS: dict[str, float] = {
    "import_writer.write": 300.0,
    "excel_exporter.export_cases": 120.0,
    "import_validator.validate": 120.0,
    "import_validator.apply_corrections": 120.0,
    # F-20 FIX (2026-04-19): excel_importer was registered as a remote
    # proxy but missing from every policy table. Large workbooks
    # (50 MB+) reading over an SMB share routinely exceed the 60 s
    # default and surface as opaque transport errors. read_file is the
    # heavy hitter (full row materialisation); get_sheet_names /
    # get_headers stay on the default since they only touch the
    # workbook directory metadata.
    "excel_importer.read_file": 600.0,
}

DEFAULT_TIMEOUT: float = 60.0  # R4-9


# ── Retry policy (R4-9) ────────────────────────────────────────────────
_RETRY_BACKOFF: tuple[float, ...] = (0.5, 1.5, 4.5)

# F-007: a transport-error retry is only safe when the call is idempotent
# OR when the request can be proven NOT to have reached the server.
# Re-issuing a non-idempotent write (e.g. ``case_service.create_case``)
# after a read-timeout silently inserts duplicate rows because the
# original request may have succeeded server-side and only the response
# was lost. ``OptimisticLockError.post_network_error`` already exists
# precisely to flag this hazard for the only writer that has OCC
# protection (``update_case``); every other writer was unprotected.
#
# Strategy:
#   - For functions in ``IDEMPOTENT_FUNCTIONS`` (reads, idempotent writes
#     keyed by id), retry the entire backoff schedule.
#   - For everything else, retry ONLY on errors that prove the request
#     never reached the server (``ConnectTimeout`` / ``ConnectionError``
#     before the body was sent). A read-timeout / 5xx response means the
#     server may have already committed — propagate to the caller so
#     the UI can show "the previous save may already have succeeded"
#     instead of duplicating the row.
IDEMPOTENT_FUNCTIONS: frozenset[str] = frozenset({
    # cases_db reads
    "cases_db.get_filtered",
    "cases_db.get_all_with_status",
    "cases_db.get_all_keys",
    "cases_db.get_case_by_id",
    # column_meta reads
    "column_meta_db.get_all",
    "column_meta_db.get_essential_mapping",
    "column_meta_db.get_column_for_role",
    "column_meta_db.get_column_for_role_safe",
    "column_meta_db.get_user_columns",
    "column_meta_db.get_allowed_fields",
    # status / settings / history / mapping reads
    "status_db.get_all",
    "status_db.get_by_id",
    "status_db.get_by_name",
    "settings_db.get",
    "settings_db.get_int",
    "settings_db.get_bool",
    "settings_db.get_color",
    "settings_db.get_generation",
    "settings_db.get_by_category",
    "history_db.get_by_case",
    "history_db.get_today",
    "history_db.get_all",
    "history_db.get_notified_today",
    "mapping_db.get_all",
    # idempotent deletes (id-based, second call is a no-op)
    "cases_db.delete_case",
    "cases_db.delete_cases_batch",
    # excel exporter is read-only from the DB perspective
    "excel_exporter.export_cases",
    # F-20 FIX (2026-04-19): excel_importer reads the workbook from a
    # path; no DB write, no side effects. Safe to retry the entire
    # backoff schedule on transport failure.
    "excel_importer.read_file",
    "excel_importer.get_sheet_names",
    "excel_importer.get_headers",
})


# F-008: shared shutdown event so a long retry storm exits promptly when
# the user closes the app instead of waiting out the full back-off.
# Wired by main.py during shutdown via ``signal_shutdown()``.
_shutdown_event = threading.Event()


def signal_shutdown() -> None:
    """F-008: tell any in-flight retry loop to exit immediately."""
    _shutdown_event.set()


def _is_pre_send_error(exc: BaseException) -> bool:
    """F-007 + CLI-02 FIX (2026-04-17): True iff we can PROVE the request
    did not reach the server.

    Previous behaviour (BUG): any ``requests.ConnectionError`` that was
    not a ``ConnectTimeout`` was classified as pre-send. This umbrella
    actually covers post-send conditions too — a socket RESET from a
    server that crashed AFTER committing the write is wrapped as
    ``requests.ConnectionError`` — leading to non-idempotent writes
    being retried and silently creating duplicate rows.

    Now we only return True when the underlying cause is a proven
    pre-send condition: ConnectTimeout, NewConnectionError,
    NameResolutionError, or a well-known pre-send message pattern.
    Every other ConnectionError defaults to False (caller propagates
    the error; user sees "the previous save may have succeeded").

    See .claude/bug_reports/CLI_02_is_pre_send_error_duplicate_writes.md
    """
    # ConnectTimeout always proves pre-send.
    if isinstance(exc, requests.ConnectTimeout):
        return True

    # Inspect the chained cause for a definitive pre-send signal.
    try:
        from urllib3.exceptions import (
            NewConnectionError as _NewConnectionError,
            NameResolutionError as _NameResolutionError,
        )
    except ImportError:
        _NewConnectionError = _NameResolutionError = type(None)  # type: ignore[assignment]

    cause = getattr(exc, '__cause__', None)
    if cause is None and getattr(exc, 'args', None):
        first = exc.args[0]
        if not isinstance(first, str):
            cause = first

    if isinstance(cause, (_NewConnectionError, _NameResolutionError)):
        return True

    # Fallback: well-known pre-send error message patterns. These are
    # transport-level phrases that appear BEFORE the request body reaches
    # the wire on common OSes/socket libs.
    msg = str(exc).lower()
    pre_send_patterns = (
        'connection refused',
        'name or service not known',
        'getaddrinfo failed',
        'no route to host',
        'nodename nor servname',
        'temporary failure in name resolution',
        'name resolution failure',
    )
    if any(pat in msg for pat in pre_send_patterns):
        return True

    # Everything else (ConnectionReset, ProtocolError, bare ConnectionError
    # without clear cause) → treat as possibly-post-send. Caller must NOT
    # auto-retry non-idempotent writes.
    return False


def _is_probable_stale_keepalive_disconnect(exc: BaseException) -> bool:
    """True for the benign "idle pooled socket was already closed" case.

    Issue 6 (2026-04-22): the server's keep-alive timer may close an
    idle HTTP/1.1 connection while the client-side requests pool still
    holds the socket object. The NEXT idempotent RPC on that pooled
    socket then fails with the characteristic
    ``RemoteDisconnected('Remote end closed connection without response')``
    and succeeds immediately on a fresh connection.

    This helper is intentionally NARROW:
      * It recognizes only the classic stale-keep-alive fingerprint.
      * It does NOT reclassify the error as globally "pre-send".
      * ``_post_rpc`` uses it only for IDEMPOTENT calls, where an
        immediate retry is safe.

    Rationale:
    The same surface string could, in theory, also appear after a
    server-side fault on a non-idempotent write. Treating it as
    universally safe-to-retry would reopen the duplicate-write class
    that ``_is_pre_send_error`` was tightened to prevent.

    KNOWN LIMITATION:
    This is still a transport-layer HEURISTIC, not a proof. Seeing
    ``RemoteDisconnected`` does NOT guarantee the server failed before
    processing the request; it only matches the most common stale-
    keep-alive fingerprint observed in production. The retry path is
    therefore restricted to calls classified as idempotent by the
    application-level ``IDEMPOTENT_FUNCTIONS`` contract.

    TRIPWIRE FOR FUTURE WORK:
    If duplicate effects are ever observed after one of these retries,
    OR if a function listed in ``IDEMPOTENT_FUNCTIONS`` proves not to
    be truly idempotent in practice, do NOT widen this heuristic.
    Introduce explicit request IDs / server-side deduplication for that
    operation class instead.
    """
    msg = str(exc).lower()
    if "remote end closed connection without response" in msg:
        return True

    cause = getattr(exc, "__cause__", None)
    if cause is None and getattr(exc, "args", None):
        first = exc.args[0]
        if not isinstance(first, str):
            cause = first

    candidates = [cause] if cause is not None else []
    if cause is not None and getattr(cause, "args", None):
        candidates.extend(arg for arg in cause.args if not isinstance(arg, str))

    for candidate in candidates:
        if candidate is None:
            continue
        if type(candidate).__name__ == "RemoteDisconnected":
            return True
        if "remote end closed connection without response" in str(candidate).lower():
            return True
    return False


def _derive_idempotency_key(payload: dict[str, Any], qualified: str | None) -> str:
    """CLI-06 FIX (2026-04-17): derive a DETERMINISTIC idempotency key
    from the RPC payload so that two *logically identical* calls (e.g.
    same update with same fields/version) share a key and the server
    deduplicates. Previously the key was a fresh ``uuid4().hex`` on
    every ``_post_rpc()`` call — a caller that retried the whole
    operation (OCC conflict, network timeout, user double-click) got
    a *new* key each time and the server processed it as a new write,
    producing duplicates.

    The hash covers (qualified_name + sorted-JSON payload) which is
    exactly what the server would execute. Any observable difference
    in arguments → different key → server executes both (as it
    should — they're logically different operations). The hash space
    is 128 bits so collisions are astronomically unlikely.

    Callers that intentionally want a fresh key for a new logical
    operation (even when the payload happens to look identical, e.g.
    a "duplicate this case" button) can opt in via the
    ``_idempotency_key`` kwarg on ``call()`` which is threaded through
    to ``_post_rpc``.
    """
    import hashlib as _hashlib
    import json as _json
    try:
        canonical = _json.dumps(
            {'q': qualified or '', 'p': payload},
            sort_keys=True,
            default=str,  # fall back for non-JSON-serializable fragments
            ensure_ascii=False,
        )
    except Exception:
        # Absolute last resort: fall back to a fresh uuid so the request
        # still has a key (better than None). This should be unreachable
        # because all RPC payloads are JSON-serializable by construction.
        import uuid as _uuid
        return _uuid.uuid4().hex
    digest = _hashlib.sha256(canonical.encode('utf-8')).digest()
    return digest[:16].hex()  # 128-bit key as 32-char hex


def _post_rpc(
    payload: dict[str, Any],
    timeout: float,
    *,
    qualified: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Send POST /rpc with retry. Raises requests.RequestException on hard fail.

    F-007: ``qualified`` ("module.function") gates retry safety. When the
    function is not in ``IDEMPOTENT_FUNCTIONS``, only pre-send errors
    are retried; everything else propagates immediately so the caller
    can decide whether the operation may have succeeded server-side.
    """
    if not _dispatch_enabled:
        raise RPCError("RPC is disabled (version mismatch)")

    # F-18 FIX (2026-04-19): atomic snapshot ONCE for the entire retry
    # loop. Pinning the (session, base_url) pair across retries is
    # intentional — a configure() that lands MID-retry would otherwise
    # produce a torn (old session, new base) or (new session, old base)
    # combination per attempt. Since the right semantic for "reconfigure
    # while RPC in-flight" is undefined anyway, we lock to the snapshot
    # captured at call-entry; any post-reconfigure caller will get its
    # own fresh snapshot on the next call().
    s, base = _snapshot()

    # R7-1: send the client's active scope on every call so the server
    # middleware sets the per-request current_scope ContextVar. This makes
    # ALL data-layer fallback paths (cases_db._resolve_scope etc.) pick up
    # the right scope per request without needing per-function injection.
    #
    # F-003 (audit fix, fail-closed): pre-fix this attachment was
    # best-effort — a failure to read app_state silently dropped the
    # header and the request still went out. The server then fell back
    # to its own ``_active_scope`` singleton, which on the server PC is
    # whatever workspace its UI happens to be showing — so the RPC
    # could read or mutate the WRONG workspace without any client-side
    # signal. The fix here is to refuse to send the request at all when
    # the active scope cannot be determined; the matching server-side
    # gate now raises HTTP 400 if the header is missing, so we close
    # both ends of the loop. Tests that exercise scope-agnostic flows
    # MUST set an explicit scope via app_state.set_active_scope() in
    # their setup (see e.g. tests/test_rpc_dispatch.py).
    extra_headers: dict[str, str] = {}
    try:
        from utils import app_state
        scope = app_state.get_active_scope()
    except Exception as exc:
        # app_state import / read failure — refuse to send so the call
        # cannot inherit the server's local active scope.
        raise RPCError(
            "api_client: could not determine active scope — refusing to "
            "send /rpc to avoid a fail-open cross-scope call (F-003). "
            f"Underlying error: {type(exc).__name__}: {exc}"
        ) from exc
    if not scope:
        # ``get_active_scope`` returned an empty / falsy value. Same
        # rationale: the server-side fail-closed gate would reject the
        # call with HTTP 400, but we want to surface a precise typed
        # exception locally rather than make the user wait for a
        # round-trip + opaque server error.
        raise RPCError(
            "api_client: active scope is empty — refusing to send "
            "/rpc. Set the active workspace via "
            "app_state.set_active_scope() before calling the data "
            "layer (F-003)."
        )
    extra_headers["X-Caller-Scope"] = scope

    is_idempotent = qualified is not None and qualified in IDEMPOTENT_FUNCTIONS
    # H7 + CLI-06 FIX (2026-04-17): attach an idempotency key on non-
    # idempotent writes so that a retry after a lost response (server
    # committed the write but the TCP response never landed) re-uses
    # the cached response instead of creating a duplicate.
    #
    # Previously the key was ``uuid4().hex`` — fresh per ``_post_rpc``
    # call, stable across the retry loop below. That protected against
    # TCP-level retries but NOT against *caller-level* retries
    # (OCC conflict loop, user double-click, UI timeout + manual
    # retry). Each such caller retry entered ``_post_rpc`` afresh and
    # got a new key; the server treated each as a new write.
    #
    # Fix: derive the key deterministically from the payload so two
    # calls with identical arguments share a key (server dedup) while
    # calls with different arguments keep different keys. Explicit
    # ``idempotency_key`` override wins when the caller wants a fresh
    # key for a "logically new" operation that happens to have an
    # identical payload (e.g. "duplicate this case" flow).
    if not is_idempotent and qualified is not None:
        if idempotency_key is not None:
            extra_headers["X-Idempotency-Key"] = idempotency_key
        else:
            extra_headers["X-Idempotency-Key"] = _derive_idempotency_key(
                payload, qualified,
            )
    body = rpc_types.dumps(payload)
    last_exc: Exception | None = None
    for attempt in range(len(_RETRY_BACKOFF) + 1):
        try:
            r = s.post(
                f"{base}/rpc", data=body, timeout=timeout,
                headers=extra_headers,
            )
            # Batch 06 / Snake.md 3.11: 401/403 → AuthenticationError.
            # These are permanent failures — retrying hammers the
            # server with the same bad token forever. The subclass of
            # RPCError keeps isinstance(exc, RPCError) working so
            # legacy handlers continue to catch it.
            if r.status_code in (401, 403):
                try:
                    detail = r.json().get("detail", r.text)
                except Exception:
                    detail = r.text or f"HTTP {r.status_code}"
                raise AuthenticationError(
                    f"Server returned HTTP {r.status_code}: {detail}",
                    remote_class=f"HTTP{r.status_code}",
                )
            # Batch 06 / Snake.md 3.11: 503 "token not configured" is
            # a config error, not a transient failure. Retrying means
            # the client spams the server for as long as the operator
            # is away from their keyboard. Surface as RPCError (not
            # RequestException) so the retry loop exits immediately.
            if r.status_code == 503:
                try:
                    detail = r.json().get("detail", r.text)
                except Exception:
                    detail = r.text or f"HTTP 503"
                if "token not configured" in detail.lower():
                    raise RPCError(
                        f"Server returned HTTP 503: {detail}",
                        remote_class="HTTP503",
                    )
            if r.status_code >= 500 and attempt < len(_RETRY_BACKOFF):
                # Batch 06 / Snake.md 3.12: honour Retry-After when
                # the server sends it. Overrides our scheduled
                # backoff upward (never downward) so we never retry
                # faster than the server asked.
                retry_after_hdr = r.headers.get("Retry-After")
                retry_after_s = 0.0
                if retry_after_hdr:
                    try:
                        retry_after_s = float(retry_after_hdr)
                    except (TypeError, ValueError):
                        retry_after_s = 0.0
                exc_for_retry = requests.RequestException(
                    f"HTTP {r.status_code}"
                )
                # Attach so the backoff calculation below can honour it.
                setattr(exc_for_retry, '_retry_after', retry_after_s)
                raise exc_for_retry
            # F-013 fix: detect 4xx errors before parsing. FastAPI 4xx
            # responses use {"detail": "..."} which lacks the "error"
            # key that call() checks — without this guard the response
            # falls through and returns None to the UI.
            if r.status_code >= 400:
                try:
                    detail = r.json().get("detail", r.text)
                except Exception:
                    detail = r.text or f"HTTP {r.status_code}"
                raise RPCError(
                    f"Server returned HTTP {r.status_code}: {detail}",
                    remote_class=f"HTTP{r.status_code}",
                )
            return rpc_types.loads(r.text)
        except requests.RequestException as exc:
            last_exc = exc
            # F-007: stop retrying non-idempotent writes once the request
            # has been put on the wire. A read-timeout / 5xx may mean the
            # server already committed; retrying would duplicate.
            if not is_idempotent and not _is_pre_send_error(exc):
                logger.warning(
                    "RPC %s failed (non-idempotent, post-send): %s — "
                    "not retrying to avoid duplicate writes",
                    qualified or '?', exc,
                )
                break
            if attempt >= len(_RETRY_BACKOFF):
                break
            scheduled = _RETRY_BACKOFF[attempt]
            # Batch 06 / Snake.md 3.12: max(server Retry-After, our schedule).
            server_ra = float(getattr(exc, '_retry_after', 0.0) or 0.0)
            delay = max(scheduled, server_ra)
            if (
                is_idempotent
                and attempt == 0
                and _is_probable_stale_keepalive_disconnect(exc)
            ):
                # KNOWN LIMITATION:
                # ``attempt == 0`` is an operational heuristic, not a
                # transport guarantee. The dominant field pattern is:
                # first reuse of an idle pooled socket -> stale keep-
                # alive disconnect -> immediate success on a fresh
                # connection. The same surface MAY appear on later
                # attempts too, but we intentionally keep this fast-path
                # narrow until production evidence justifies expanding it.
                logger.debug(
                    "RPC %s hit a stale keep-alive socket on attempt %d; "
                    "retrying immediately on a fresh connection",
                    qualified or '?',
                    attempt + 1,
                )
                continue
            logger.warning(
                "RPC %s attempt %d failed: %s — backing off %.1fs"
                "%s",
                qualified or '?',
                attempt + 1,
                exc,
                delay,
                f" (Retry-After={server_ra}s honoured)" if server_ra > scheduled else "",
            )
            # F-008: cooperative wait — exits immediately on shutdown
            # instead of blocking the calling thread for the full back-off.
            if _shutdown_event.wait(timeout=delay):
                # CLI-03 FIX (2026-04-17): distinct error class for
                # shutdown interrupts so UI/telemetry can suppress them
                # instead of recording "RPC unreachable after retries"
                # against what is actually a clean shutdown.
                logger.info("RPC retry interrupted by shutdown")
                raise RPCError(
                    "RPC aborted: application shutdown in progress",
                    remote_class="ShutdownInterrupt",
                )
    raise RPCError(f"RPC unreachable after retries: {last_exc}")


def _maybe_inject_scope(
    qualified: str, args: tuple, kwargs: dict[str, Any],
) -> None:
    """F-2 / R7-1 defense-in-depth: inject the client's active scope when missing.

    Positional-collision guard (2026-04-23 fix): if the caller already
    filled the scope slot positionally (e.g. ``get_user_columns(target_scope)``),
    skip injection — otherwise the server-side dispatch hits
    ``TypeError: got multiple values for argument 'scope'`` which surfaces
    as a generic ``server error (correlation id ...)`` to the user.
    """
    if qualified not in SCOPE_AWARE_FUNCTIONS:
        return
    if "scope" in kwargs and kwargs["scope"] is not None:
        return
    scope_pos = SCOPE_AWARE_FUNCTIONS[qualified]
    # scope_pos is None  → keyword-only parameter → no positional collision possible.
    # scope_pos is int   → if the caller passed ≥ scope_pos+1 positionals,
    #                      the scope slot is already filled positionally.
    if scope_pos is not None and len(args) > scope_pos:
        return
    try:
        from utils import app_state
        scope = app_state.get_active_scope()
    except Exception:
        return
    if scope is not None:
        kwargs["scope"] = scope


def _maybe_inject_query_limit(qualified: str, kwargs: dict[str, Any]) -> None:
    """R3-3: cap paginated reads at default_query_limit unless caller overrides."""
    if qualified not in PAGINATED_READS:
        return
    if "limit" in kwargs:
        return
    try:
        from utils import app_config
        kwargs["limit"] = app_config.get("default_query_limit", 2000)
    except Exception:
        kwargs["limit"] = 2000


def _stage_file_specs(kwargs: dict[str, Any]) -> list[tuple[str, str]]:
    """F-4 strategy A + F-023 (2026-04-24): stage every client-local
    file path in the outgoing RPC payload. Returns a combined list of
    ``(original_src, server_local_path)`` pairs so the teardown path
    can restore AND clean them up without caring which channel a
    given pair came from.

    Two channels are staged:

    * **Typed** ``file_specs`` — list of ``FileSpec`` objects. Each
      spec's ``src_path`` attribute is rewritten in place to the
      server-local staged path. This is the original F-4 behaviour.

    * **Non-typed** ``general_files`` — plain list of path strings
      forwarded to ``file_manager.copy_files(case_id, files)``
      server-side. Pre-F-023 this channel was NOT staged; the server
      received raw client paths like ``C:\\Users\\Alice\\Desktop\\X``
      and ``Path(src).is_file()`` failed on the server's own disk.
      We now stage each entry and replace it in the kwargs list by
      index so the outgoing RPC carries server-readable paths.

    Both channels use ``upload_staging.is_already_staged`` to skip
    paths that are already inside the staging tree (defence against
    a caller that routes an already-staged path through the proxy
    twice).
    """
    from utils import upload_staging
    pairs: list[tuple[str, str]] = []

    # Typed attachments.
    file_specs = kwargs.get("file_specs")
    if file_specs:
        for spec in file_specs:
            src = getattr(spec, "src_path", None)
            if not src:
                continue
            if upload_staging.is_already_staged(src):
                continue
            try:
                staged = upload_staging.stage_for_upload(src)
            except Exception as exc:
                logger.error("Failed to stage FileSpec %s: %s", src, exc)
                raise
            spec.src_path = staged
            pairs.append((src, staged))

    # F-023: non-typed attachments.
    general_files = kwargs.get("general_files")
    if general_files:
        for idx, src in enumerate(list(general_files)):
            if not src:
                continue
            if upload_staging.is_already_staged(src):
                continue
            try:
                staged = upload_staging.stage_for_upload(src)
            except Exception as exc:
                logger.error(
                    "Failed to stage general_file %s: %s", src, exc,
                )
                raise
            general_files[idx] = staged
            pairs.append((src, staged))

    return pairs


def _restore_file_specs(kwargs: dict[str, Any], pairs: list[tuple[str, str]]) -> None:
    """Reverse the in-place mutations done by _stage_file_specs so the
    caller's objects are not left holding server-local paths.

    F-023 (2026-04-24): also walks ``kwargs['general_files']`` and
    rewrites each entry back to its original client path when the
    entry matches a staged value recorded in ``pairs``.
    """
    if not pairs:
        return
    by_staged = {staged: original for original, staged in pairs}

    # Typed attachments.
    file_specs = kwargs.get("file_specs") or []
    for spec in file_specs:
        original = by_staged.get(getattr(spec, "src_path", None))
        if original is not None:
            spec.src_path = original

    # F-023: non-typed attachments — same mapping reversal.
    general_files = kwargs.get("general_files")
    if general_files:
        for idx, current in enumerate(list(general_files)):
            original = by_staged.get(current)
            if original is not None:
                general_files[idx] = original


def _cleanup_staged(pairs: list[tuple[str, str]]) -> None:
    """Remove the client-side staging files the server has finished reading.

    Batch 06 / Snake.md 3.21: this cleanup assumes the server copies
    each staged file into permanent storage INSIDE the RPC handler
    (synchronously, before returning). That's the current contract —
    ``case_service.create_case`` / ``update_case`` invoke
    ``file_manager.copy_attachment`` within their own transaction,
    and the RPC response arrives only after the copy commits.

    If a future refactor moves file handling to an async pipeline
    (background OCR, deferred indexing), THIS cleanup would race: we
    would delete the staged file before the server had read it. In
    that world, the correct design is a dedicated ``commit_upload``
    RPC the server calls when the downstream pipeline finishes; the
    client releases the staged file only on that commit.

    Today's contract makes the immediate cleanup safe; we lock the
    expectation down in the docstring so the assumption doesn't
    silently rot.
    """
    if not pairs:
        return
    from utils import upload_staging
    for _orig, staged in pairs:
        try:
            upload_staging.cleanup_staged(staged)
        except Exception as exc:
            logger.warning("cleanup_staged %s: %s", staged, exc)


def _publish_post_events(qualified: str) -> None:
    """F-3: republish server-fired events on the client's local event_bus."""
    events = POST_RPC_EVENTS.get(qualified)
    if not events:
        return
    try:
        from utils import event_bus
        for ev in events:
            try:
                event_bus.publish(ev)
            except Exception:
                pass
    except Exception:
        pass


def _raise_from_error_envelope(payload: dict[str, Any]) -> None:
    """Decode the server's encoded exception and raise the matching class."""
    err = payload.get("error")
    if err is None:
        return
    # R6-15: server returned a structured "import_in_progress" response.
    # Surface as a localized RPCError so the UI shows a toast.
    if isinstance(err, dict) and err.get("class") == "ImportInProgress":
        try:
            from utils.messages import msg
            from utils.setting_keys import Events
            from utils import event_bus
            # Notify the UI banner subscriber even if the caller swallows
            # the exception (record_form may catch RPCError silently).
            event_bus.publish(Events.IMPORT_IN_PROGRESS_START)
            raise RPCError(msg("import_in_progress"))
        except RPCError:
            raise
        except Exception:
            raise RPCError("import_in_progress")
    if isinstance(err, dict) and "class" in err:
        # Backward compatibility: older callers / older decode paths may
        # hand us the structured error dict without the ``__type__`` tag.
        # Newer ``rpc_types.decode`` preserves the Exception envelope as-is.
        envelope = err if err.get("__type__") == "Exception" else {
            **err, "__type__": "Exception",
        }
        exc = rpc_types.decode_exception(envelope)
        raise exc
    raise RPCError(f"Server error: {err}")


def call(module: str, function: str, *args, **kwargs) -> Any:
    """The single dispatch entry point used by all proxies."""
    qualified = f"{module}.{function}"

    # CLI-06 FIX (2026-04-17): callers may pass ``_idempotency_key`` to
    # force a specific key. This is consumed here (not sent to server
    # in payload) and forwarded as an HTTP header. Default None ⇒ derive
    # deterministically from payload inside ``_post_rpc``.
    idempotency_override: str | None = kwargs.pop('_idempotency_key', None)

    _maybe_inject_scope(qualified, args, kwargs)
    _maybe_inject_query_limit(qualified, kwargs)

    staged_pairs: list[tuple[str, str]] = []
    if qualified in {"case_service.create_case", "case_service.update_case"}:
        staged_pairs = _stage_file_specs(kwargs)

    # R2-3: import session orchestration. import_writer.write takes
    # progress_callback + cancel_event which cannot be JSON-serialized.
    # The proxy starts a server-side session, polls progress, forwards
    # to the original callback, and watches the cancel_event.
    session_handle: dict[str, Any] | None = None
    if qualified == "import_writer.write":
        session_handle = _start_import_session(kwargs)

    timeout = LONG_TIMEOUTS.get(qualified, DEFAULT_TIMEOUT)
    payload = {
        "module": module, "function": function,
        "args": list(args), "kwargs": kwargs,
    }

    # F-024 (2026-04-24): the ``finally`` cleanup used to delete the
    # staged files unconditionally. That assumes the server copies the
    # file synchronously inside the RPC handler AND the response
    # arrives after the copy commits — a premise that breaks on a
    # POST-SEND transport failure (ReadTimeout, socket reset, bare
    # ConnectionError). In that scenario the server may still be
    # mid-copy when the client unlinks the staged source from the
    # share, racing the two processes against the same artifact. We
    # now track whether the failure proved pre-send (safe to clean up
    # — server never saw it) or possibly post-send (leave the staged
    # file for the server-side ``upload_staging.cleanup_orphans``
    # sweep to reap after the 1-hour TTL).
    _post_send_race: bool = False
    # F-022 (2026-04-24): track whether the /rpc leg completed. Set
    # AFTER ``_post_rpc`` returns normally (or returns an error
    # envelope — the server still responded), so any exception that
    # escapes the try leaves it False and the finally block knows to
    # fire a remote cancel for the in-flight import session.
    _rpc_completed: bool = False
    try:
        # F-007: pass ``qualified`` so the retry policy can decide
        # whether the call is safe to re-issue on transport errors.
        # CLI-06 FIX: forward optional explicit idempotency key ONLY
        # when the caller provided one, so test doubles / spies that
        # monkey-patch ``_post_rpc`` with a narrower signature keep
        # working. The default path derives the key inside
        # ``_post_rpc`` from the payload hash.
        _extra_kw: dict = {}
        if idempotency_override is not None:
            _extra_kw['idempotency_key'] = idempotency_override
        response = _post_rpc(
            payload, timeout,
            qualified=qualified,
            **_extra_kw,
        )
        _rpc_completed = True
    except requests.RequestException as _transport_exc:
        # F-024: classify. ``_is_pre_send_error`` returns True ONLY for
        # proven pre-send conditions (ConnectTimeout, NewConnectionError,
        # NameResolutionError, documented pre-send message patterns).
        # Everything else — ReadTimeout, socket RST, bare ConnectionError
        # without a definitive cause — is treated as possibly post-send
        # and the staged artifact stays on disk for deferred scavenging.
        if staged_pairs and not _is_pre_send_error(_transport_exc):
            _post_send_race = True
        raise
    finally:
        _restore_file_specs(kwargs, staged_pairs)
        if staged_pairs:
            if _post_send_race:
                # Leave the staged files. The server's orphan sweeper
                # (``utils.upload_staging.cleanup_orphans``, 1h TTL)
                # reaps them whether or not the server actually
                # committed the write. Logged at WARNING so the
                # operator can correlate the skipped cleanup with the
                # transport failure in support transcripts.
                logger.warning(
                    'F-024: post-send transport failure on %s — '
                    'leaving %d staged file(s) for the server-side '
                    'orphan sweeper. Staged paths: %s',
                    qualified, len(staged_pairs),
                    [p[1] for p in staged_pairs],
                )
            else:
                _cleanup_staged(staged_pairs)
        if session_handle is not None:
            # F-022 (2026-04-24): when /rpc failed AFTER /import/start
            # succeeded, send a best-effort remote cancel BEFORE
            # stopping the local poller. Without this the client
            # stopped polling while ``import_writer.write`` kept
            # executing on the server until the 60-second abandonment
            # sweep fired or the import finished naturally — a split-
            # brain window where a user retry collides with work that
            # never actually stopped. ``cancel_import`` is best-effort:
            # any exception from the cancel round-trip is caught and
            # logged so the original error reaches the caller.
            #
            # ``_rpc_completed`` is True for both happy-path returns
            # and error-envelope responses (the server still answered
            # and finished its handler) — no cancel needed in either
            # case. Every other path (pre- or post-send transport
            # failure, serialization faults) leaves it False and
            # benefits from the remote cancel.
            if not _rpc_completed:
                try:
                    cancel_import(session_handle["sid"])
                except Exception as _cancel_exc:
                    logger.warning(
                        'F-022: best-effort cancel_import(%s) after '
                        'failed %s raised: %s — server-side import may '
                        'continue until the 60s abandonment sweep.',
                        session_handle["sid"], qualified, _cancel_exc,
                    )
            _stop_import_session(session_handle)

    if "error" in response:
        _raise_from_error_envelope(response)

    _publish_post_events(qualified)
    return response.get("result")


# ── R2-3: Import session client-side orchestration ────────────────────
def _start_import_session(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Start a server-side import session, kick off a poller, and mutate
    `kwargs` so the outgoing RPC drops the non-serializable callback/event
    and carries `__session_id__` instead.
    """
    # F-18 FIX (2026-04-19): single snapshot — covers both the /import/start
    # POST below AND every poll inside _poll_loop. The poll loop runs in a
    # background thread, so capturing the snapshot at start-time pins the
    # session it was launched against; a configure() that fires mid-import
    # cannot tear the (session, base_url) pair on subsequent polls.
    s, base = _snapshot()
    progress_cb = kwargs.pop("progress_callback", None)
    cancel_evt = kwargs.pop("cancel_event", None)

    r = s.post(f"{base}/import/start", timeout=10.0)
    r.raise_for_status()
    # BUG-10 FIX: validate the response shape before indexing. Previously a
    # bare r.json()["session_id"] would raise ValueError (non-JSON body),
    # KeyError (missing key), or silently bind None — producing a cryptic
    # traceback instead of a user-facing RPCError. A schema drift between
    # client and server (or a proxy returning an HTML error page with 200)
    # is now surfaced as a normal RPCError that the UI already handles.
    try:
        body = r.json()
    except ValueError as exc:
        # CLI-04 FIX (2026-04-17): log the actual text body so operators
        # can see whether a reverse proxy returned HTML, a gateway timed
        # out, or something else entirely. Without this the user only saw
        # a generic RPCError and had no way to debug. Defensive getattr
        # so test doubles that omit ``.text`` / ``.status_code`` /
        # ``.headers`` still reach the RPCError raise on the next line
        # instead of dying here with AttributeError.
        _status = getattr(r, 'status_code', '?')
        try:
            _ct = r.headers.get('Content-Type') if hasattr(r, 'headers') else None
        except Exception:
            _ct = None
        try:
            _sample = (getattr(r, 'text', '') or '')[:300]
        except Exception:
            _sample = ''
        logger.warning(
            'import/start: non-JSON body (status=%s, ct=%r, sample=%r)',
            _status, _ct, _sample,
        )
        raise RPCError(
            'import/start: server returned a non-JSON body — '
            'check the base URL and proxy configuration.'
        ) from exc
    # CLI-04 FIX (2026-04-17): distinguish "body is not a dict" from
    # "body is a dict but missing session_id" in the log stream. Both
    # used to collapse into the same opaque RPCError.
    if not isinstance(body, dict):
        logger.warning(
            'import/start: response JSON is %s, expected dict (sample=%r)',
            type(body).__name__, str(body)[:200],
        )
        raise RPCError(
            f'import/start: unexpected response type '
            f'({type(body).__name__}), expected JSON object'
        )
    sid = body.get("session_id")
    if not isinstance(sid, str) or not sid:
        logger.warning(
            'import/start: response missing/invalid session_id: %r', body,
        )
        raise RPCError(
            f'import/start: unexpected response shape (no session_id): '
            f'{body!r:.200s}'
        )
    kwargs["__session_id__"] = sid

    stop_flag = threading.Event()
    # F-024 audit fix: add a hard deadline so the polling thread cannot
    # run indefinitely if _stop_import_session is never called.
    _poll_deadline = time.monotonic() + 3600  # 1 hour max

    def _poll_loop():
        # BUG-09 FIX: track consecutive poll failures and log sparsely so a
        # broken server / network drop is visible in the log instead of
        # manifesting as a silently frozen progress bar. Previously all
        # exceptions were swallowed with no trace, leaving the user staring
        # at a stuck UI for up to an hour before the deadline expired.
        consecutive_errors = 0
        while not stop_flag.is_set() and time.monotonic() < _poll_deadline:
            try:
                # F-18 FIX (2026-04-19): use the snapshot captured by the
                # outer _start_import_session, never the live globals.
                resp = s.get(
                    f"{base}/import/progress/{sid}", timeout=10.0,
                )
                if resp.status_code == 200:
                    body = resp.json()
                    if progress_cb is not None and body.get("total"):
                        try:
                            # BUG-10 defence-in-depth: use .get with defaults
                            # so a server response missing "processed" does
                            # not wedge the progress callback silently.
                            progress_cb(
                                body.get("processed", 0),
                                body.get("total", 0),
                            )
                        except Exception as cb_exc:
                            logger.debug(
                                '_poll_loop: progress_cb raised: %s', cb_exc,
                            )
                    if body.get("done"):
                        return
                    consecutive_errors = 0
                else:
                    # BUG-09 FIX (round 2): non-200 responses were previously
                    # skipped silently — a persistent 500/503 loop would hang
                    # the progress bar for the full hour deadline with zero
                    # log trace. Treat any non-200 as a poll failure so the
                    # sparse warning path surfaces the outage.
                    raise RuntimeError(
                        f'HTTP {resp.status_code} from /import/progress'
                    )
            except Exception as poll_exc:
                consecutive_errors += 1
                # Log the first failure immediately and every 60th after
                # that (≈30 seconds at the 0.5s poll interval) to surface
                # a persistent outage without flooding the log.
                if consecutive_errors == 1 or consecutive_errors % 60 == 0:
                    logger.warning(
                        '_poll_loop: import %s progress fetch failed '
                        '(%d consecutive): %s',
                        sid[:8], consecutive_errors, poll_exc,
                    )
            # Forward client-side cancel to the server.
            if cancel_evt is not None and cancel_evt.is_set():
                try:
                    # F-18 FIX (2026-04-19): pinned snapshot (see above).
                    s.post(
                        f"{base}/import/cancel/{sid}", timeout=10.0,
                    )
                except Exception as cancel_exc:
                    logger.debug(
                        '_poll_loop: cancel forward failed: %s', cancel_exc,
                    )
            stop_flag.wait(timeout=0.5)
        if consecutive_errors > 0:
            logger.error(
                '_poll_loop: import %s stopped after %d consecutive errors',
                sid[:8], consecutive_errors,
            )

    thread = threading.Thread(target=_poll_loop, name=f"rpc-import-poll-{sid[:6]}", daemon=True)
    thread.start()
    return {"sid": sid, "stop_flag": stop_flag, "thread": thread}


def _stop_import_session(handle: dict[str, Any]) -> None:
    handle["stop_flag"].set()
    try:
        handle["thread"].join(timeout=2.0)
    except Exception:
        pass


def cancel_import(session_id: str) -> bool:
    """R5-2: explicit cancel hook for the import wizard's closeEvent.

    Returns True iff the server acknowledged the cancel request
    (HTTP 2xx). Returns False — at WARNING — for any failure so an
    operator monitoring the log can distinguish:

      * legitimate "session already finished" 404s (debug-level only),
      * vs. token-revoked 401/403s (visible at WARNING),
      * vs. transport failures.

    F-19 FIX (2026-04-19): the previous behaviour swallowed everything at
    DEBUG level. A bearer-token rotation that landed mid-import meant
    the cancel POST returned 401 → silently dropped → user thought the
    cancel was honoured but the import kept writing. Switching the
    return type lets the UI surface a "cancel may not have reached the
    server" notice instead of a false "Cancelled successfully".
    """
    if not session_id:
        return False
    try:
        # F-18 FIX (2026-04-19): _snapshot() — see health() rationale.
        s, base = _snapshot()
    except RuntimeError:
        # Not configured — same observable result as before (no cancel
        # sent), but the boolean return signals it.
        return False
    try:
        r = s.post(f"{base}/import/cancel/{session_id}", timeout=5.0)
    except Exception as exc:
        logger.warning(
            "cancel_import %s: transport error — import may continue "
            "(%s)", session_id, exc,
        )
        return False
    if r.status_code in (401, 403):
        # F-19 ROOT SCENARIO: token revoked / mismatched. The user MUST
        # see this — silently treating it as success is the bug.
        logger.warning(
            "cancel_import %s: server rejected cancel with HTTP %s — "
            "import may continue. Check token and re-issue cancel.",
            session_id, r.status_code,
        )
        return False
    if r.status_code == 404:
        # Session already finished or never existed. Not really an
        # error from the user's perspective — the cancel is moot.
        logger.debug(
            "cancel_import %s: server returned 404 (session finished)",
            session_id,
        )
        return True
    if r.status_code >= 400:
        logger.warning(
            "cancel_import %s: server returned HTTP %s — "
            "import may continue.", session_id, r.status_code,
        )
        return False
    return True


# ── Module proxy ───────────────────────────────────────────────────────
class _RemoteModule:
    """A drop-in replacement for a data-layer module: every attribute access
    returns a callable that forwards to the RPC server."""

    def __init__(self, name: str) -> None:
        self.__name__ = f"modules.{name}"
        self._module_name = name
        self._cache: dict[str, Callable] = {}

    def __getattr__(self, item: str) -> Any:
        if item.startswith("__"):
            raise AttributeError(item)
        cached = self._cache.get(item)
        if cached is not None:
            return cached

        def _proxy(*args, **kwargs):
            return call(self._module_name, item, *args, **kwargs)

        _proxy.__name__ = item
        _proxy.__qualname__ = f"_RemoteModule({self._module_name}).{item}"
        self._cache[item] = _proxy
        return _proxy


# Pre-instantiated proxies for the RPC-callable modules. ``excel_exporter``
# intentionally stays out of ``install_into_sys_modules()`` so user-selected
# save paths are written locally in client mode; the explicit proxy remains
# available only as a backward-compat surface for direct callers / tests.
cases_db = _RemoteModule("cases_db")
history_db = _RemoteModule("history_db")
column_meta_db = _RemoteModule("column_meta_db")
mapping_db = _RemoteModule("mapping_db")
settings_db = _RemoteModule("settings_db")
status_db = _RemoteModule("status_db")
import_writer = _RemoteModule("import_writer")
case_service = _RemoteModule("case_service")
import_validator = _RemoteModule("import_validator")
excel_importer = _RemoteModule("excel_importer")
excel_exporter = _RemoteModule("excel_exporter")
logic = _RemoteModule("logic")  # R9-1


def install_into_sys_modules() -> None:
    """Step C / Step 16: monkey-patch sys.modules in client mode.

    Must be called BEFORE any UI module imports the data layer.

    ────────────────────────────────────────────────────────────────────
    Wizard-bug follow-up #3 (2026-04-20) — package-attr install
    ────────────────────────────────────────────────────────────────────
    Pre-fix: this function ONLY updated ``sys.modules``. That is NOT
    sufficient for ``from modules import settings_db`` style imports
    because Python's ``from X import Y`` semantics resolve via the
    PARENT PACKAGE'S ATTRIBUTE, not via ``sys.modules`` lookup:

        # CPython importlib._bootstrap._handle_fromlist roughly:
        for name in fromlist:
            if not hasattr(modules_pkg, name):
                __import__(f'{modules_pkg.__name__}.{name}')
            # Then bytecode does: settings_db = modules_pkg.settings_db

    Sequence of the bug:
      1. Some early importer (utils.app_state, ui modules transitively
         pulled in by setup) imports ``modules.settings_db`` BEFORE
         install_into_sys_modules runs.
      2. ``modules`` package gets ``settings_db`` attribute = REAL.
      3. install_into_sys_modules updates sys.modules but NOT the
         attribute.
      4. Subsequent ``from modules import settings_db`` (even from
         function-scope lazy imports) returns the REAL via the
         attribute → ``database.get_connection()`` → ProgrammingError.

    Fix: set BOTH the sys.modules entry AND the package attribute. Now
    every ``from modules import X`` (lazy or eager) routes to the
    proxy, regardless of whether the package previously had the real
    submodule attached.

    Caveat: a module that did ``from modules import cases_db`` at its
    OWN module-load time (before install_into_sys_modules ran) holds
    a local name pointing at the REAL module. That local name cannot
    be rebound from here. The pkg-attr fix only helps importers that
    re-resolve via ``from modules import X`` at call time, OR
    importers loaded AFTER this function runs.

    Known limitation / tripwire:
    ``excel_exporter`` is intentionally NOT proxied. In client mode it
    executes locally even though it depends on server-backed data via
    proxied modules like ``cases_db`` / ``column_meta_db``. This
    asymmetry is intentional:

      * Data access  -> RPC (server-owned)
      * File writing -> local (client-owned)

    If a future feature needs server-side export (background jobs,
    headless mode, remote downloads), this path must evolve into an
    explicit staging/download flow. Do NOT re-enable proxying for
    ``excel_exporter`` without redesigning file ownership.
    ────────────────────────────────────────────────────────────────────
    """
    import sys
    import modules as _modules_pkg
    proxies = {
        "cases_db": cases_db,
        "history_db": history_db,
        "column_meta_db": column_meta_db,
        "mapping_db": mapping_db,
        "settings_db": settings_db,
        "status_db": status_db,
        "import_writer": import_writer,
        "case_service": case_service,
        "import_validator": import_validator,
        "excel_importer": excel_importer,
        "logic": logic,
    }
    for name, proxy in proxies.items():
        sys.modules[f"modules.{name}"] = proxy  # type: ignore[assignment]
        # Wizard-bug follow-up #3 (2026-04-20): MUST also set the
        # package attribute, see docstring above.
        setattr(_modules_pkg, name, proxy)

    # ────────────────────────────────────────────────────────────────────
    # F-038 (2026-04-28): pre-bind real dataclass objects on every proxy
    # so ``from modules.X import SomeClass`` returns the genuine class
    # (usable with ``isinstance()`` and as a constructor) instead of a
    # generic _proxy callable.
    #
    # Why: ``_RemoteModule.__getattr__`` synthesises a callable for every
    # attribute access. That works for RPC-callable functions but breaks
    # type-object semantics — ``isinstance(x, ProxyCallable)`` raises
    # ``TypeError: isinstance() arg 2 must be a type``. Incident
    # 2026-04-28 (Gianfranco Ferre import): a ``TypeError`` on
    # ``isinstance(payload, WarningItem)`` inside the Issue Inspector
    # search field crashed the post-validation review, the user closed
    # the window without confirming the write, and ``_cleanup_created_columns``
    # then deleted all 19 freshly-created columns — wiping the
    # tentative schema before a single row landed.
    #
    # ``rpc_types`` was imported above (line 52) BEFORE proxies were
    # installed, so its attributes are the genuine dataclass objects.
    # Seeding them into each proxy's ``_cache`` ensures every later
    # ``from modules.X import Y`` for a registered type yields the real
    # class, regardless of whether the importer runs before or after
    # this function.
    _DATACLASS_BACKFILL = {
        "import_validator": ("ImportReport", "WarningItem"),
        "import_writer":    ("WriteResult",),
        "case_service":     ("FileSpec", "SaveResult"),
    }
    for mod_name, cls_names in _DATACLASS_BACKFILL.items():
        proxy = proxies[mod_name]
        for cls_name in cls_names:
            cls = getattr(rpc_types, cls_name, None)
            if cls is not None:
                proxy._cache[cls_name] = cls

    # ``excel_exporter`` is intentionally left local: exporting writes
    # to a user-chosen path on the client machine, while the real
    # module now imports cases_db / column_meta_db lazily so its reads
    # still flow through the installed RPC proxies above.
    if isinstance(sys.modules.get("modules.excel_exporter"), _RemoteModule):
        sys.modules.pop("modules.excel_exporter", None)
    if isinstance(getattr(_modules_pkg, "excel_exporter", None), _RemoteModule):
        try:
            delattr(_modules_pkg, "excel_exporter")
        except Exception:
            pass


class _ForensicApiClientModule(types.ModuleType):
    """Temporary forensic hook for external writes to module state.

    This intentionally targets only attribute writes performed *through* the
    imported module object, for example ``api_client._base_url = "http://..."``.
    It does not try to intercept direct global assignments inside this file.
    """

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_base_url":
            old_value = self.__dict__.get("_base_url", "")
            if old_value != value:
                logger.error(
                    "api_client forensic trap: external write to _base_url "
                    "from %r to %r on thread=%s\n%s",
                    old_value,
                    value,
                    threading.current_thread().name,
                    "".join(traceback.format_stack()),
                )
        super().__setattr__(name, value)


def _install_forensic_external_base_url_trap() -> None:
    """Install an in-place module trap for external ``_base_url`` writes.

    This is temporary investigation instrumentation for the mid-session
    HTTPS -> HTTP downgrade. Keeping the same module object avoids the globals
    desynchronisation risk of swapping ``sys.modules[__name__]`` outright.
    """

    module = sys.modules.get(__name__)
    if module is None or isinstance(module, _ForensicApiClientModule):
        return
    try:
        module.__class__ = _ForensicApiClientModule
    except Exception:
        logger.exception(
            "api_client: failed to install forensic external _base_url trap"
        )


_install_forensic_external_base_url_trap()
