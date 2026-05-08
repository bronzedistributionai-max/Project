"""Batch 06 — Server reliability regression tests.

Covers Snake.md findings 3.6, 3.7, 3.9, 3.10, 3.11, 3.12, 3.13, 3.14,
3.15, 3.16, 3.17, 3.21, 3.25.
"""

from __future__ import annotations

import inspect
import re
from unittest import mock

import pytest


# ── 3.9 — /changes validation ────────────────────────────────────────────
def test_changes_endpoint_rejects_negative_since(test_client):
    r = test_client.get(
        "/changes",
        params={"since": -1, "timeout": 0},
        headers={"Authorization": "Bearer conftest-token"},
    )
    assert r.status_code == 400
    assert "since" in r.json().get("detail", "").lower()


def test_changes_endpoint_rejects_negative_timeout(test_client):
    r = test_client.get(
        "/changes",
        params={"since": 0, "timeout": -1},
        headers={"Authorization": "Bearer conftest-token"},
    )
    assert r.status_code == 400


# ── 3.10 — server_epoch in every response ────────────────────────────────
def test_changes_response_carries_epoch(test_client):
    r = test_client.get(
        "/changes",
        params={"since": 0, "timeout": 0},
        headers={"Authorization": "Bearer conftest-token"},
    )
    assert r.status_code == 200
    body = r.json()
    assert "epoch" in body
    assert isinstance(body["epoch"], str)
    assert len(body["epoch"]) == 32  # uuid4 hex


def test_server_epoch_is_stable_within_process():
    from server import rpc_app
    assert rpc_app.server_epoch() == rpc_app.server_epoch()


def test_server_epoch_module_attribute_exists():
    from server import rpc_app
    assert hasattr(rpc_app, '_server_epoch')
    assert len(rpc_app._server_epoch) == 32


# ── 3.15 — change_log strict INSERT ──────────────────────────────────────
def test_persist_change_uses_strict_insert():
    from server import rpc_app
    src = inspect.getsource(rpc_app._persist_change)
    assert 'INSERT OR REPLACE' not in src, (
        'change_log persistence must use strict INSERT — 3.15 regressed.'
    )
    assert 'INSERT INTO change_log' in src


# ── 3.7 — import owner tracking ──────────────────────────────────────────
def test_global_import_owner_attribute_exists():
    from server import rpc_app
    assert hasattr(rpc_app, '_global_import_owner')


def test_import_finally_block_is_owner_gated():
    from server import rpc_app
    # The dispatcher source references owner-gated clear logic.
    src = inspect.getsource(rpc_app)
    assert '_global_import_owner == session_id' in src


# ── 3.16 — shutdown drains write_lock ────────────────────────────────────
def test_shutdown_probes_write_lock():
    from server import launcher
    src = inspect.getsource(launcher.shutdown)
    assert 'write_lock.acquire' in src, (
        'shutdown() must acquire write_lock briefly before force_exit.'
    )


# ── 3.6 — PID-file lock ──────────────────────────────────────────────────
def test_launcher_exposes_pid_lock_helpers():
    from server import launcher
    assert hasattr(launcher, '_acquire_pid_lock')
    assert hasattr(launcher, '_release_pid_lock')
    assert hasattr(launcher, '_pid_lock_file')


def test_pid_lock_refuses_if_alive_pid_recorded(tmp_path, monkeypatch):
    """A pid-lock recording an alive PID refuses the acquire."""
    from server import launcher
    import os
    lock_file = tmp_path / "rpc.pid"
    lock_file.write_text(str(os.getpid()), encoding="utf-8")
    monkeypatch.setattr(launcher, '_pid_lock_file', lambda: lock_file)
    with pytest.raises(RuntimeError, match="already running"):
        launcher._acquire_pid_lock()


def test_pid_lock_breaks_stale_dead_pid(tmp_path, monkeypatch):
    """A pid-lock pointing at a dead PID is silently broken + retaken."""
    from server import launcher
    lock_file = tmp_path / "rpc.pid"
    # Very large PID number is vanishingly unlikely to be alive.
    lock_file.write_text("9999999", encoding="utf-8")
    monkeypatch.setattr(launcher, '_pid_lock_file', lambda: lock_file)
    # Must not raise.
    launcher._acquire_pid_lock()
    # Cleanup.
    launcher._release_pid_lock()


# ── 3.11 — AuthenticationError distinct subclass ─────────────────────────
def test_authentication_error_subclasses_rpc_error():
    from utils.exceptions import AuthenticationError, RPCError
    exc = AuthenticationError("bad token")
    assert isinstance(exc, RPCError)
    assert isinstance(exc, AuthenticationError)


def test_api_client_imports_authentication_error():
    """Source check: api_client handles 401/403 as AuthenticationError."""
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'modules' /
           'api_client.py').read_text(encoding='utf-8')
    assert 'AuthenticationError' in src
    assert 'status_code in (401, 403)' in src


def test_api_client_does_not_retry_503_token_not_configured():
    """Source check: 503 'token not configured' turns into an immediate RPCError."""
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'modules' /
           'api_client.py').read_text(encoding='utf-8')
    assert 'token not configured' in src


# ── 3.12 — Retry-After + HTTPAdapter pool ────────────────────────────────
def test_api_client_uses_http_adapter_with_larger_pool():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'modules' /
           'api_client.py').read_text(encoding='utf-8')
    assert 'HTTPAdapter' in src
    assert 'pool_maxsize=25' in src


def test_rpc_server_raises_keepalive_timeout_above_uvicorn_default():
    """Issue 6: the server must NOT keep uvicorn's 5 s default idle
    keep-alive timeout, or the desktop client's pooled sockets churn
    into benign RemoteDisconnected warnings."""
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'server' /
           'launcher.py').read_text(encoding='utf-8')
    assert 'timeout_keep_alive=30' in src


def test_api_client_honours_retry_after_header():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'modules' /
           'api_client.py').read_text(encoding='utf-8')
    assert re.search(r'Retry-After', src)
    assert 'max(scheduled, server_ra)' in src


def test_rpc_allows_settings_restore_defaults():
    from server import rpc_app

    allowed = rpc_app.WRITE_FUNCTIONS["settings_db"]
    assert "restore_defaults" in allowed, (
        'client-mode settings reset must expose settings_db.restore_defaults '
        'through the RPC allowlist.'
    )
    assert "reset_all" not in allowed, (
        'settings_db.reset_all is a low-level transactional helper and must '
        'not remain remotely callable as a shadow bypass path.'
    )


# ── 3.17 — poll_changes size cap ─────────────────────────────────────────
def test_poll_changes_has_size_cap_constant():
    from modules import api_client
    assert hasattr(api_client, '_POLL_CHANGES_MAX_BYTES')
    # 5 MB baseline; allow future widening without breaking the test.
    assert api_client._POLL_CHANGES_MAX_BYTES >= 1024 * 1024


def test_poll_changes_rejects_oversized_declared_length():
    from modules import api_client
    from utils.exceptions import RPCError

    huge = str(50 * 1024 * 1024)  # 50 MB

    class FakeResponse:
        status_code = 200
        headers = {"Content-Length": huge}

        def raise_for_status(self):
            pass

        def json(self):
            return {"should": "never be called"}

        # VALIDATION UPDATE (2026-04-17): CLI-19 fix switched poll_changes
        # to stream=True + iter_content so chunked transfer encoding
        # cannot bypass the body-size cap. The fake response must
        # support the stream-reader contract now.
        def iter_content(self, chunk_size=65536):
            # Emit NOTHING — the cap is checked against Content-Length
            # BEFORE body read, so the test's oversized header should
            # reject before we ever get here.
            return iter([])

        def close(self):
            pass

    class FakeSession:
        def get(self, url, params=None, timeout=None, stream=False):
            return FakeResponse()

    with mock.patch.object(api_client, '_session', FakeSession()), \
         mock.patch.object(api_client, '_base_url', 'http://test'), \
         mock.patch.object(api_client, 'is_configured', return_value=True):
        with pytest.raises(RPCError, match='too large'):
            api_client.poll_changes(since=0, timeout=1)


# ── 3.13 — change_listener escalation + stop on auth ─────────────────────
def test_change_listener_escalates_after_consecutive_failures():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'utils' /
           'change_listener.py').read_text(encoding='utf-8')
    assert '_CONSECUTIVE_FAILURE_WARN_AT' in src
    assert '_consecutive_failures' in src


def test_change_listener_stops_on_authentication_error():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'utils' /
           'change_listener.py').read_text(encoding='utf-8')
    assert 'AuthenticationError' in src
    assert '_stop_flag.set()' in src


def test_change_listener_tracks_server_epoch():
    from utils import change_listener
    assert hasattr(change_listener, '_last_epoch')


# ── 3.14 — watchdog visibility ───────────────────────────────────────────
def test_watchdog_publish_logs_at_warning_not_debug():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'utils' /
           'server_watchdog.py').read_text(encoding='utf-8')
    # Accept either form so future code tweaks don't trip us — as long as
    # the failure is NOT logged at DEBUG.
    publish_section = src.split('def _publish')[1].split('def ')[0]
    assert 'logger.warning' in publish_section
    assert 'logger.debug' not in publish_section


def test_watchdog_logs_set_dispatch_enabled_failures_at_error():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'utils' /
           'server_watchdog.py').read_text(encoding='utf-8')
    assert 'set_dispatch_enabled(False) failed' in src
    assert 'set_dispatch_enabled(True) failed' in src


# ── 3.21 — stage_file cleanup docstring ──────────────────────────────────
def test_cleanup_staged_docstring_mentions_async_migration_path():
    from modules import api_client
    src = inspect.getsource(api_client._cleanup_staged)
    assert 'commit_upload' in src
