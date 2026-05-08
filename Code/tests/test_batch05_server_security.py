"""Batch 05 — Server Security regression tests.

Covers Snake.md findings 3.1, 3.2, 3.3, 3.4, 3.5, 3.8, 3.18, 3.19,
3.20, 3.24, 7.14, 7.15, 7.19, 7.20.

Each test maps to a single invariant. Runtime tests use the in-process
FastAPI TestClient via the existing ``rpc_app_env`` fixture; source-
inspection tests read the module text to confirm the contract.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from unittest import mock

import pytest


# ── 3.2 — request body size cap ──────────────────────────────────────────
def test_body_size_cap_rejects_oversized_content_length():
    from server import rpc_app
    # Source check: the middleware + constant exist.
    src = inspect.getsource(rpc_app)
    assert '_MAX_REQUEST_BODY_BYTES' in src
    assert '_body_size_middleware' in src


def test_body_size_cap_allows_normal_request(test_client):
    """A tiny valid RPC must still pass — cap is per-request, not total."""
    r = test_client.post(
        "/rpc",
        json={"module": "status_db", "function": "get_all",
              "args": [], "kwargs": {}},
        headers={"Authorization": "Bearer conftest-token"},
    )
    # Accept 200 (read success) or 403 (not on allowlist if get_all
    # missed). Either way, NOT 413.
    assert r.status_code != 413


def test_body_size_cap_rejects_13xx(test_client):
    """Oversized Content-Length is rejected at middleware."""
    r = test_client.post(
        "/rpc",
        headers={
            "Authorization": "Bearer conftest-token",
            "Content-Length": str(200 * 1024 * 1024),  # 200 MB
            "Content-Type": "application/json",
        },
        content=b"{}",
    )
    assert r.status_code == 413
    assert "too large" in r.json().get("detail", "").lower()


# ── 3.20 — rate bucket LRU bound ─────────────────────────────────────────
def test_rate_buckets_are_lru_bounded():
    from server import rpc_app
    src = inspect.getsource(rpc_app)
    assert '_RATE_BUCKET_MAX' in src
    assert 'OrderedDict' in src


# ── 3.18 + 3.24 — caller_user sanitisation ───────────────────────────────
def test_caller_user_strips_control_chars():
    from server.rpc_app import _sanitize_caller_user
    assert _sanitize_caller_user("admin") == "admin"
    assert _sanitize_caller_user("admin\nSILENT") == "admin?SILENT"
    assert _sanitize_caller_user("\x00root") == "?root"
    # Emptied-by-scrub collapses to the default.
    assert _sanitize_caller_user("\n\n") == "User"


def test_caller_user_via_header_is_sanitised():
    from server.rpc_app import _extract_caller_user
    import urllib.parse
    injected = urllib.parse.quote("admin\nSILENT")
    out = _extract_caller_user(injected)
    assert "\n" not in out
    assert out.startswith("admin")


# ── 3.3 — set_auth_disabled blocked in frozen builds ─────────────────────
def test_set_auth_disabled_refused_in_frozen_build():
    from server import rpc_app
    import sys
    with mock.patch.object(sys, 'frozen', True, create=True):
        with pytest.raises(RuntimeError, match='frozen'):
            rpc_app.set_auth_disabled(True)
    # After the patch exits, the normal pytest-gated path still works.
    rpc_app.set_auth_disabled(True)
    rpc_app.set_auth_disabled(False)


# ── 3.19 — function allowlist ────────────────────────────────────────────
def test_read_and_write_function_maps_exist():
    from server import rpc_app
    assert isinstance(rpc_app.READ_FUNCTIONS, dict)
    assert isinstance(rpc_app.WRITE_FUNCTIONS, dict)
    assert 'cases_db' in rpc_app.READ_FUNCTIONS
    assert 'insert_case' in rpc_app.WRITE_FUNCTIONS['cases_db']


def test_is_allowed_function_unlisted_returns_false():
    from server.rpc_app import is_allowed_function
    # ``open`` lives as a builtin at many module scopes — must NOT be callable.
    assert is_allowed_function('cases_db', 'open') is False
    # Legitimate ones pass.
    assert is_allowed_function('cases_db', 'insert_case') is True
    assert is_allowed_function('cases_db', 'get_all_with_status') is True


# ── 3.5 — exception sanitisation ─────────────────────────────────────────
def test_is_exception_safe_for_client_classifies():
    from server.rpc_app import _is_exception_safe_for_client
    from utils.exceptions import (
        DatabaseError, OptimisticLockError, RecordDeletedError,
        ImportValidationError, RPCError,
    )
    assert _is_exception_safe_for_client(DatabaseError("x")) is True
    assert _is_exception_safe_for_client(OptimisticLockError("x")) is True
    assert _is_exception_safe_for_client(RecordDeletedError("x")) is True
    assert _is_exception_safe_for_client(RPCError("x")) is True
    assert _is_exception_safe_for_client(ImportValidationError(1, "x")) is True
    # Unexpected classes — ValueError, RuntimeError, sqlite3.OperationalError —
    # are NOT on the safe list.
    assert _is_exception_safe_for_client(ValueError("boom")) is False
    assert _is_exception_safe_for_client(RuntimeError("boom")) is False
    import sqlite3
    assert _is_exception_safe_for_client(sqlite3.OperationalError("boom")) is False


# ── 3.4 + 3.8 — per-token rate limit ─────────────────────────────────────
def test_per_token_rate_limit_functions_exist():
    from server import rpc_app
    assert hasattr(rpc_app, '_token_rate_limit_check')
    assert hasattr(rpc_app, '_token_hash_key')


def test_per_token_rate_limit_eventually_denies():
    from server.rpc_app import _token_rate_limit_check, _token_rate_buckets
    _token_rate_buckets.clear()
    token = "burst-test-token-" + "a" * 16
    # Burst is 50 — spend past it and assert the next hit is denied.
    permitted = 0
    for _ in range(200):
        if _token_rate_limit_check(token):
            permitted += 1
    assert permitted <= 60, (
        'Per-token bucket allowed %d passes — expected ~burst+small' % permitted
    )


# ── 7.14 + 7.15 — Sentry PII hardening ───────────────────────────────────
def test_scrub_event_scrubs_exception_message():
    from utils.sentry_setup import _scrub_event
    event = {
        'exception': {
            'values': [
                {'type': 'ValueError',
                 'value': "cannot save case for 'Al-Rashid Holdings'"},
            ],
        },
    }
    out = _scrub_event(event, {})
    val = out['exception']['values'][0]['value']
    assert 'Al-Rashid Holdings' not in val
    assert '[redacted]' in val


def test_scrub_event_strips_stack_locals():
    from utils.sentry_setup import _scrub_event
    event = {
        'exception': {
            'values': [{
                'type': 'RuntimeError', 'value': 'boom',
                'stacktrace': {'frames': [
                    {'filename': 'f.py',
                     'vars': {'row': {'mark_text': 'SECRET_TM'}}},
                ]},
            }],
        },
    }
    out = _scrub_event(event, {})
    frame = out['exception']['values'][0]['stacktrace']['frames'][0]
    assert 'SECRET_TM' not in json.dumps(frame)


def test_scrub_event_survives_bug_in_core():
    """If the inner scrubber raises, we must still return SOMETHING so
    Sentry doesn't silently drop the event."""
    from utils import sentry_setup
    with mock.patch.object(
        sentry_setup, '_scrub_event_core',
        side_effect=RuntimeError("scrubber buggy"),
    ):
        out = sentry_setup._scrub_event({'level': 'error'}, {})
    # Must be a dict so Sentry uploads something.
    assert isinstance(out, dict)
    assert out.get('tags', {}).get('scrubber_failed') == 'true'


# ── 7.20 — token envelope (3-tier: DPAPI → Fernet → plaintext) ───────────
def test_secret_store_plaintext_passthrough_when_no_crypto_available():
    """error.md #24: when BOTH DPAPI and Fernet are unavailable the
    module falls back to plaintext with a loud WARNING. Round-trip
    through decrypt must be identity."""
    from utils import secret_store
    with mock.patch.object(secret_store, '_dpapi_available', return_value=False), \
         mock.patch.object(secret_store, '_fernet_available', return_value=False):
        out = secret_store.encrypt("super-secret-token")
        assert out == "super-secret-token"
        # Plaintext round-trips through decrypt untouched.
        assert secret_store.decrypt("super-secret-token") == "super-secret-token"


def test_secret_store_dpapi_envelope_rejects_without_dpapi():
    from utils import secret_store
    envelope = "dpapi:Zm9vYmFyCg=="
    with mock.patch.object(secret_store, '_dpapi_available', return_value=False):
        with pytest.raises(RuntimeError, match='win32crypt'):
            secret_store.decrypt(envelope)


def test_secret_store_is_encrypted_predicate():
    from utils.secret_store import is_encrypted
    assert is_encrypted('plaintext') is False
    assert is_encrypted('dpapi:AA==') is True
    assert is_encrypted('fernet:AA==') is True, (
        'Fernet envelopes must be recognised as encrypted too — otherwise '
        'app_config.save would re-encrypt an already-encrypted value on '
        'every save, eventually running out of prefixes to strip.'
    )
    assert is_encrypted('') is False
    assert is_encrypted(None) is False


# error.md #24 — 3-tier encryption tests below. They do not require the
# ``cryptography`` package to be installed; when missing they verify
# the correct fallback paths. When installed, they verify the Fernet
# round-trip and machine-fingerprint binding.
try:
    from cryptography.fernet import Fernet as _FernetCheck  # type: ignore  # noqa: F401
    _HAS_CRYPTOGRAPHY = True
except ImportError:
    _HAS_CRYPTOGRAPHY = False


@pytest.mark.skipif(not _HAS_CRYPTOGRAPHY, reason='cryptography not installed')
def test_secret_store_falls_back_to_fernet_on_non_windows():
    """When DPAPI is unavailable but ``cryptography`` is installed,
    encryption uses Fernet instead of returning plaintext. The envelope
    starts with ``fernet:`` and round-trips cleanly through decrypt.
    Without this tier, non-Windows deployments store tokens in the
    clear — the exact hazard flagged by the security audit (H4)."""
    from utils import secret_store
    with mock.patch.object(secret_store, '_dpapi_available', return_value=False):
        envelope = secret_store.encrypt("my-bearer-token-1234567890abcdef")
        assert envelope.startswith('fernet:'), (
            f'expected Fernet envelope, got: {envelope[:20]}...'
        )
        # Round-trip restores plaintext.
        assert secret_store.decrypt(envelope) == "my-bearer-token-1234567890abcdef"


@pytest.mark.skipif(not _HAS_CRYPTOGRAPHY, reason='cryptography not installed')
def test_secret_store_fernet_rejects_tampered_envelope():
    """Integrity guarantee: Fernet ciphertext is authenticated. Any
    bit-flip in the envelope body must be rejected with a clear error,
    never silently decrypted to garbage that a caller might use as a
    token."""
    from utils import secret_store
    with mock.patch.object(secret_store, '_dpapi_available', return_value=False):
        envelope = secret_store.encrypt("original-token")
        # Flip a bit in the ciphertext portion.
        body = envelope[len('fernet:'):]
        tampered = 'fernet:' + body[:-1] + ('A' if body[-1] != 'A' else 'B')
        with pytest.raises(RuntimeError):
            secret_store.decrypt(tampered)


@pytest.mark.skipif(not _HAS_CRYPTOGRAPHY, reason='cryptography not installed')
def test_secret_store_fernet_key_binds_to_machine_fingerprint():
    """The key derivation must be deterministic for the same
    (hostname, username) and different for different fingerprints.
    A non-deterministic key would prevent the app from reading back
    tokens it just encrypted; a fingerprint-insensitive key would
    defeat the "useless if the file is copied to another machine"
    property we are trying to achieve."""
    from utils import secret_store
    key1 = secret_store._derive_fernet_key()
    key2 = secret_store._derive_fernet_key()
    assert key1 == key2, 'KDF is not deterministic for the same fingerprint'
    # Patch the fingerprint and verify the key changes.
    with mock.patch.object(
        secret_store, '_machine_fingerprint',
        return_value=b'different-machine\x00different-user\x00TrademarkMonitor',
    ):
        key_other = secret_store._derive_fernet_key()
    assert key1 != key_other, (
        'different machine fingerprint produced the same key — the envelope '
        'would be readable on any machine, defeating at-rest protection'
    )


def test_secret_store_fernet_envelope_rejects_without_cryptography():
    """If a Fernet envelope is loaded on a machine where
    ``cryptography`` is not installed, the decrypt must fail loudly
    with actionable guidance — never silently return a garbled
    string that downstream code would misuse as a bearer token."""
    from utils import secret_store
    envelope = "fernet:gAAAAABhYQkB" + "A" * 100  # shape-valid, content-irrelevant
    with mock.patch.object(secret_store, '_fernet_available', return_value=False):
        with pytest.raises(RuntimeError, match='cryptography'):
            secret_store.decrypt(envelope)


# ── 7.19 — diagnostic redaction ──────────────────────────────────────────
def test_redact_payload_masks_base_dir(tmp_path, monkeypatch):
    from utils import diagnostic as diag
    # Force a known LOCALAPPDATA so the mapping is non-empty.
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    fake_payload = {
        'db_error': f'unable to open database file: {tmp_path}\\app.db',
        'backups': [str(tmp_path / 'b1.db'), str(tmp_path / 'b2.db')],
    }
    out = diag._redact_payload(fake_payload)
    flat = json.dumps(out)
    assert str(tmp_path) not in flat
    assert '{LOCALAPPDATA}' in flat


# ── 3.1 — TLS config + startup warning ───────────────────────────────────
def test_launcher_exposes_resolve_tls_paths():
    from server import launcher
    assert hasattr(launcher, '_resolve_tls_paths')


def test_launcher_warns_on_nonloopback_without_tls():
    """Source-level: the CRITICAL log call exists. Runtime invocation
    would spin a real uvicorn — source check is enough here."""
    from server import launcher
    src = inspect.getsource(launcher)
    assert 'WITHOUT TLS' in src
    assert 'non-loopback' in src.lower()


def test_api_client_configure_accepts_verify_kwarg():
    import inspect
    from modules import api_client
    sig = inspect.signature(api_client.configure)
    assert 'verify' in sig.parameters, (
        'api_client.configure must accept `verify` for TLS CA control.'
    )
