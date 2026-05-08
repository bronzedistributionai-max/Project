"""F-002 (audit fix): TLS material validation + server.started enforcement.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``server.launcher.start_rpc_server`` accepted any non-empty
``tls_cert_path`` / ``tls_key_path`` strings, handed them to uvicorn,
and unconditionally logged "RPC server started on host:port" after a
5-second wait — even when uvicorn had crashed inside the worker
thread because the cert was missing, the key was corrupt, or the pair
did not match.

The bug had two cooperating halves:

  1. ``_resolve_tls_paths`` truthiness check: ``if cert and key`` only
     verified the strings were non-empty. ``utils/tls_cert.ensure_self_signed_cert``
     also re-used existing files purely on ``Path.exists()`` — a
     truncated cert next to its old key would round-trip back as
     "valid" material.
  2. ``start_rpc_server`` post-wait flow: never read ``server.started``
     before assigning ``_server`` and logging success. A worker that
     raised inside ``server.run()`` was logged "RPC server crashed"
     and forgotten; the parent thread proceeded as if everything was
     fine, even starting LAN discovery so clients would actively
     attempt to connect to the dead endpoint.

Combined effect: clients pointed at a non-listening socket, support
diagnosed network problems instead of TLS material problems, and the
log file showed a successful startup adjacent to a crash on the same
PID with no apparent connection between the two.

Post-fix:
  * ``utils/tls_cert.validate_cert_key_pair`` checks file existence,
    non-empty, PEM-parses cert, parses key, and verifies key matches
    cert. Raises ``TLSValidationError`` on any failure.
  * ``_resolve_tls_paths`` calls validate_cert_key_pair on configured
    pairs and falls back to auto-gen on failure (or returns None,None
    if auto-gen is disabled).
  * ``ensure_self_signed_cert`` re-runs validation on the existing
    pair before re-using it; on failure it regenerates instead of
    handing back broken paths.
  * ``start_rpc_server`` checks ``server.started`` after the wait;
    on failure it refuses to register the server, refuses to start
    LAN discovery, and raises ``RuntimeError`` with the worker's
    captured exception.
"""

from __future__ import annotations

import pathlib

import pytest

from utils import tls_cert


# ─────────────────────────────────────────────────────────────────────
# Part 1 — utils.tls_cert.validate_cert_key_pair
# ─────────────────────────────────────────────────────────────────────


def _generate_pair(out_dir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """Use the project's own generator so the test exercises the same
    PEM shape production sees."""
    if not tls_cert.is_available():
        pytest.skip("cryptography not installed")
    cert, key = tls_cert._generate_cert_and_key(
        out_dir, advertise_host="127.0.0.1",
    )
    return cert, key


class TestValidateCertKeyPair:
    def test_valid_pair_passes(self, tmp_path):
        cert, key = _generate_pair(tmp_path)
        # Must NOT raise.
        tls_cert.validate_cert_key_pair(cert, key)

    def test_empty_cert_path_raises(self, tmp_path):
        _, key = _generate_pair(tmp_path)
        with pytest.raises(tls_cert.TLSValidationError, match="cert path is empty"):
            tls_cert.validate_cert_key_pair("", key)

    def test_empty_key_path_raises(self, tmp_path):
        cert, _ = _generate_pair(tmp_path)
        with pytest.raises(tls_cert.TLSValidationError, match="key path is empty"):
            tls_cert.validate_cert_key_pair(cert, "")

    def test_missing_cert_file_raises(self, tmp_path):
        _, key = _generate_pair(tmp_path)
        with pytest.raises(tls_cert.TLSValidationError, match="cert file not found"):
            tls_cert.validate_cert_key_pair(tmp_path / "nope.crt", key)

    def test_missing_key_file_raises(self, tmp_path):
        cert, _ = _generate_pair(tmp_path)
        with pytest.raises(tls_cert.TLSValidationError, match="key file not found"):
            tls_cert.validate_cert_key_pair(cert, tmp_path / "nope.key")

    def test_empty_cert_file_raises(self, tmp_path):
        empty_cert = tmp_path / "empty.crt"
        empty_cert.write_text("")
        _, key = _generate_pair(tmp_path)
        with pytest.raises(tls_cert.TLSValidationError, match="cert file is empty"):
            tls_cert.validate_cert_key_pair(empty_cert, key)

    def test_truncated_cert_file_raises(self, tmp_path):
        cert, key = _generate_pair(tmp_path)
        # Truncate the cert mid-PEM body — Path.exists() still returns
        # True and st_size > 0, so this exercises the PEM-parse step.
        cert_pem = cert.read_bytes()
        cert.write_bytes(cert_pem[: len(cert_pem) // 2])
        with pytest.raises(tls_cert.TLSValidationError, match="not a valid PEM"):
            tls_cert.validate_cert_key_pair(cert, key)

    def test_mismatched_pair_raises(self, tmp_path):
        # Two independently generated pairs — cert from the first,
        # key from the second.
        cert_a, _ = _generate_pair(tmp_path / "a")
        _, key_b = _generate_pair(tmp_path / "b")
        with pytest.raises(
            tls_cert.TLSValidationError,
            match="does not match cert",
        ):
            tls_cert.validate_cert_key_pair(cert_a, key_b)


# ─────────────────────────────────────────────────────────────────────
# Part 2 — ensure_self_signed_cert refuses to re-use an unusable pair
# ─────────────────────────────────────────────────────────────────────


class TestEnsureSelfSignedCertRejectsBrokenReuse:
    def test_truncated_existing_cert_triggers_regeneration(
        self, tmp_path, monkeypatch,
    ):
        """Pre-fix: an existing truncated cert was re-used purely
        because Path.exists() returned True. Post-fix: validation runs,
        rejects it, and a fresh pair is generated."""
        if not tls_cert.is_available():
            pytest.skip("cryptography not installed")

        # Plant a truncated cert + key pair in the default tls dir
        # the helper inspects.
        monkeypatch.setattr(tls_cert, "_default_tls_dir", lambda: tmp_path)
        cert = tmp_path / "server.crt"
        key = tmp_path / "server.key"
        cert.write_bytes(b"-----BEGIN CERTIFICATE-----\nNOT A REAL PEM\n")
        key.write_bytes(b"-----BEGIN RSA PRIVATE KEY-----\nNOT A KEY\n")

        # Patch out the app_config persist step so the test stays
        # hermetic (the persist call is non-fatal anyway, but we don't
        # want it touching the real LOCALAPPDATA config).
        monkeypatch.setattr(
            "utils.app_config.update_atomic",
            lambda *a, **k: None,
        )

        result = tls_cert.ensure_self_signed_cert(advertise_host="127.0.0.1")
        assert result is not None, "auto-gen should have produced a fresh pair"
        new_cert, new_key = result

        # The new pair MUST validate (proves regeneration replaced the
        # truncated material with a usable PEM pair).
        tls_cert.validate_cert_key_pair(new_cert, new_key)

        # And the freshly-written cert is no longer the truncated one.
        assert new_cert.read_bytes() != b"-----BEGIN CERTIFICATE-----\nNOT A REAL PEM\n"


# ─────────────────────────────────────────────────────────────────────
# Part 3 — start_rpc_server fails closed when uvicorn never binds
# ─────────────────────────────────────────────────────────────────────


class _FakeUvicornServer:
    """Stand-in for uvicorn.Server that lets the test control
    .started + .run() outcome without binding a real socket."""

    def __init__(self, *, started: bool, raise_in_run: Exception | None) -> None:
        self.started = False
        self._target_started = started
        self._raise_in_run = raise_in_run
        self.should_exit = False
        self.servers = []

    def run(self) -> None:  # called from worker thread
        if self._raise_in_run is not None:
            raise self._raise_in_run
        # Even on the success path we set `started` lazily so the launcher's
        # wait-loop is real.
        import time
        time.sleep(0.05)
        self.started = self._target_started


def test_F002_start_rpc_server_raises_when_started_flag_never_set(monkeypatch):
    """If uvicorn.run raises (bad TLS material is the canonical cause),
    start_rpc_server MUST NOT log success — it must raise instead."""
    from server import launcher

    fake = _FakeUvicornServer(started=False, raise_in_run=RuntimeError("simulated TLS crash"))

    # Inject the fake into the existing launcher path.
    class _FakeConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    monkeypatch.setattr(launcher.uvicorn, "Server", lambda *a, **k: fake)
    monkeypatch.setattr(launcher.uvicorn, "Config", _FakeConfig)
    # Skip TLS resolution for the test — we want to exercise the
    # post-wait check, not the pre-wait validation.
    monkeypatch.setattr(launcher, "_resolve_tls_paths", lambda *a, **k: (None, None))
    # Skip the PID-lock acquisition — it touches a shared LOCALAPPDATA
    # file that may be held by another instance during test runs and
    # is not the subject of this regression.
    monkeypatch.setattr(launcher, "_acquire_pid_lock", lambda: None)
    # Skip LAN discovery — we want to assert it's NOT invoked, but the
    # function lookup may need to import lan_discovery; stub it.
    started_discovery: list[bool] = []
    def _no_discovery(host, port):
        started_discovery.append(True)
    monkeypatch.setattr(launcher, "_maybe_start_lan_discovery", _no_discovery)

    with pytest.raises(RuntimeError, match="did not bind"):
        launcher.start_rpc_server(host="127.0.0.1", port=0)

    # Critical post-fix invariant: the launcher MUST NOT start LAN
    # discovery on a server that never bound. Pre-fix, it logged
    # success and called _maybe_start_lan_discovery anyway — clients
    # then actively tried to connect to the dead endpoint.
    assert started_discovery == [], (
        "F-002 REGRESSION: LAN discovery was started even though "
        "server.started never went True."
    )


def test_F002_start_rpc_server_succeeds_when_uvicorn_binds(monkeypatch):
    """Sanity: the new fail-closed path must not break the happy path."""
    from server import launcher

    fake = _FakeUvicornServer(started=True, raise_in_run=None)

    class _FakeConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    monkeypatch.setattr(launcher.uvicorn, "Server", lambda *a, **k: fake)
    monkeypatch.setattr(launcher.uvicorn, "Config", _FakeConfig)
    monkeypatch.setattr(launcher, "_resolve_tls_paths", lambda *a, **k: (None, None))
    monkeypatch.setattr(launcher, "_acquire_pid_lock", lambda: None)

    started_discovery: list[bool] = []
    def _yes_discovery(host, port):
        started_discovery.append(True)
    monkeypatch.setattr(launcher, "_maybe_start_lan_discovery", _yes_discovery)

    server = launcher.start_rpc_server(host="127.0.0.1", port=0)
    assert server is fake
    assert started_discovery == [True], (
        "F-002 sanity: LAN discovery should fire on a successful start."
    )
    # Reset module state so subsequent tests start clean.
    launcher._server = None
    launcher._thread = None
