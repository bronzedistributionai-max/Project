r"""2026-04-24 — regression tests for AUDIT finding F-013.

F-013: ``utils.upload_staging`` introduced ``_run_with_timeout()``
specifically so that raw ``\\server\share\...`` calls cannot block
the caller for tens of seconds when the SMB share is unreachable.
``cleanup_staged()`` is the post-upload cleanup path — called from
(a) ``import_window._cleanup_staged_file`` (on the Qt GUI thread
from ``closeEvent`` and the "Choose File" retry handler) and (b)
``api_client._cleanup_staged`` (in the ``finally`` block after every
staged RPC). Neither path wraps its UNC touches in
``_run_with_timeout``. A degraded share can therefore freeze the
import dialog on close AND stall the RPC caller after the server
work has already finished — the very scenarios the timeout helper
was written to prevent.

The fix:
  * ``cleanup_staged(..., *, timeout=...)`` now wraps its UNC
    operations (exists / unlink / glob / rmdir) inside
    ``_run_with_timeout``, so ANY caller is bounded by a wall-clock
    deadline. A ``UNCOperationTimeout`` is caught by the existing
    outer ``try/except`` and logged as a warning — the function
    returns promptly on a degraded share.
  * New ``cleanup_staged_async(path)`` helper submits the cleanup to
    a daemon thread pool and returns immediately — for GUI surfaces
    that must not block the main thread for even a few seconds.
    ``import_window._cleanup_staged_file`` now uses the async path.
"""

from __future__ import annotations

import ast
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Timeout protection on cleanup_staged ───────────────────────────────

def test_cleanup_staged_accepts_timeout_kwarg():
    """F-013 regression: cleanup_staged must expose a timeout
    parameter so callers can bound the wall-clock cost of a
    degraded-SMB cleanup attempt."""
    import inspect
    from utils import upload_staging

    sig = inspect.signature(upload_staging.cleanup_staged)
    assert 'timeout' in sig.parameters, (
        'F-013 regression: cleanup_staged has no timeout parameter — '
        'a slow/unreachable SMB share can block the caller for tens '
        'of seconds. Wrap the UNC operations in _run_with_timeout.'
    )


def test_cleanup_staged_returns_within_timeout_when_unc_ops_hang(monkeypatch):
    """When the underlying UNC operation hangs, cleanup_staged must
    return within ``timeout`` seconds instead of blocking indefinitely.

    We simulate an unreachable share by installing a ``stage_for_upload``-
    level stub that never returns, then trigger cleanup. The test
    asserts bounded wall-clock — the exact code path inside
    cleanup_staged is not important; what matters is the hard budget.
    """
    from utils import upload_staging

    # Force client mode so cleanup_staged actually runs its body.
    monkeypatch.setattr(upload_staging, '_is_client_mode', lambda: True)
    # Return a fake staging config so ``_get_config`` doesn't early-
    # return.
    monkeypatch.setattr(
        upload_staging, '_get_config',
        lambda: (r'\\fake-unreachable-server\share', r'C:\fake_staging'),
    )

    # Make the very first UNC touch (via ``_to_unc_path``) hang so we
    # can prove the timeout kicks in even on the earliest blocking
    # operation.
    _hang = threading.Event()  # never set

    def _hanging(server_local):
        _hang.wait(timeout=30)  # will wait out the 30s OS budget otherwise
        return r'\\fake-unreachable-server\share\f.xlsx'

    monkeypatch.setattr(upload_staging, '_to_unc_path', _hanging)

    staged_path = r'C:\fake_staging\deadbeefdeadbeefdeadbeefdeadbeef\file.xlsx'
    started = time.monotonic()
    upload_staging.cleanup_staged(staged_path, timeout=0.5)
    elapsed = time.monotonic() - started
    # 0.5s budget + small tolerance for thread teardown.
    assert elapsed < 2.0, (
        f'F-013 regression: cleanup_staged blocked for {elapsed:.2f}s '
        f'on a hanging UNC path — the timeout did not fire. The function '
        f'must return promptly so GUI / RPC callers are not frozen.'
    )


def test_cleanup_staged_timeout_failure_is_logged_not_raised(monkeypatch, caplog):
    """A timeout must be best-effort: logged, not raised. The caller
    already treated cleanup as best-effort (try/except Exception
    around the call in api_client / import_window). Raising would
    change that contract and propagate SMB transport failures to
    user-visible error dialogs."""
    import logging
    from utils import upload_staging

    monkeypatch.setattr(upload_staging, '_is_client_mode', lambda: True)
    monkeypatch.setattr(
        upload_staging, '_get_config',
        lambda: (r'\\fake\share', r'C:\fake_staging'),
    )

    def _hanging(server_local):
        time.sleep(5.0)
        return r'\\fake\share\x.xlsx'

    monkeypatch.setattr(upload_staging, '_to_unc_path', _hanging)

    staged_path = r'C:\fake_staging\deadbeefdeadbeefdeadbeefdeadbeef\f.xlsx'
    with caplog.at_level(logging.WARNING, logger='utils.upload_staging'):
        # Must NOT raise.
        upload_staging.cleanup_staged(staged_path, timeout=0.3)
    # A warning line was emitted so operators can still correlate the
    # skipped cleanup in their logs.
    assert any('cleanup_staged' in r.getMessage().lower()
               for r in caplog.records), (
        f'Expected a warning log entry for the timed-out cleanup. '
        f'Got: {[r.getMessage() for r in caplog.records]}'
    )


# ── Async cleanup helper for GUI surfaces ──────────────────────────────

def test_cleanup_staged_async_exists_and_returns_immediately(monkeypatch):
    """F-013 regression: the GUI paths (import_window.closeEvent,
    import_window._on_choose_file retry) need a fire-and-forget
    variant so the Qt main thread NEVER waits — not even for the
    2-3s timeout the new synchronous path carries.
    """
    from utils import upload_staging

    assert hasattr(upload_staging, 'cleanup_staged_async'), (
        'F-013 regression: no cleanup_staged_async helper. GUI paths '
        'need a fire-and-forget entry point to avoid freezing the main '
        'thread on SMB cleanup after staging succeeds.'
    )

    # Patch the synchronous body to simulate a slow SMB share — the
    # async wrapper must return to the caller long before the inner
    # body finishes.
    slow_event = threading.Event()

    def _slow(path, *, timeout=5.0):
        slow_event.wait(timeout=10.0)

    monkeypatch.setattr(upload_staging, 'cleanup_staged', _slow)

    started = time.monotonic()
    upload_staging.cleanup_staged_async(
        r'C:\staging\deadbeefdeadbeefdeadbeefdeadbeef\f.xlsx',
    )
    elapsed = time.monotonic() - started
    slow_event.set()  # release the worker so the test exits cleanly

    assert elapsed < 0.3, (
        f'F-013 regression: cleanup_staged_async blocked the caller '
        f'for {elapsed:.2f}s. The async helper must dispatch to a '
        f'worker and return immediately.'
    )


# ── Source guard: import_window routes GUI cleanup through the async helper ─

def test_import_window_cleanup_uses_async_helper():
    """F-013 regression (source-level): ``_cleanup_staged_file`` must
    route through ``cleanup_staged_async`` — NOT the synchronous
    ``cleanup_staged`` — so the Qt main thread stays responsive on
    closeEvent and when the user picks a different file."""
    src_path = (
        Path(__file__).resolve().parents[1]
        / 'ui' / 'redesign' / 'import_window.py'
    )
    tree = ast.parse(src_path.read_text(encoding='utf-8'), filename=str(src_path))

    target: ast.FunctionDef | None = None
    for node in ast.walk(tree):
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == '_cleanup_staged_file'):
            target = node  # type: ignore[assignment]
            break
    assert target is not None, (
        '_cleanup_staged_file not found in import_window.py'
    )

    uses_async = False
    uses_sync = False
    for sub in ast.walk(target):
        if not isinstance(sub, ast.Call):
            continue
        fn = sub.func
        if isinstance(fn, ast.Attribute):
            if fn.attr == 'cleanup_staged_async':
                uses_async = True
            elif fn.attr == 'cleanup_staged':
                uses_sync = True

    assert uses_async, (
        'F-013 regression: import_window._cleanup_staged_file does not '
        'call cleanup_staged_async. The Qt main thread can freeze for '
        'tens of seconds on a degraded share.'
    )
    assert not uses_sync, (
        'F-013 regression: import_window._cleanup_staged_file still '
        'calls the SYNCHRONOUS cleanup_staged. Even a 2s timeout is '
        'visible to the user — route through cleanup_staged_async.'
    )


# ── Happy path: non-hanging cleanup still works quickly ────────────────

def test_cleanup_staged_happy_path_returns_quickly(monkeypatch):
    """Sanity: a healthy share still completes cleanup cleanly, with
    no timeout warning."""
    from utils import upload_staging

    monkeypatch.setattr(upload_staging, '_is_client_mode', lambda: True)
    monkeypatch.setattr(
        upload_staging, '_get_config',
        lambda: (r'\\server\share', r'C:\fake_staging'),
    )
    # _to_unc_path returns fast.
    monkeypatch.setattr(
        upload_staging, '_to_unc_path',
        lambda server_local: r'\\server\share\deadbeefdeadbeefdeadbeefdeadbeef\f.xlsx',
    )

    class _FakePath:
        """Stand-in that honours the structural checks in cleanup_staged
        (resolve, name uuid-hex match) without touching a real share."""
        def __init__(self, s):
            self._s = s
        @property
        def parent(self):
            parent_str = self._s.rsplit('\\', 1)[0] if '\\' in self._s else self._s
            return _FakePath(parent_str)
        @property
        def name(self):
            return self._s.rsplit('\\', 1)[-1]
        def resolve(self):
            return self
        def __eq__(self, other):
            return isinstance(other, _FakePath) and self._s == other._s
        def __hash__(self):
            return hash(self._s)
        def exists(self):
            return False  # fast no-op path
        def glob(self, pat):
            return iter(())
        def rmdir(self):
            return None
        def __fspath__(self):
            return self._s

    # Intercept Path() inside upload_staging so structural guards + UNC
    # ops don't touch a real share.
    _real_path = Path

    def _fake_path(p):
        if isinstance(p, str) and ('\\' in p or '/' in p):
            return _FakePath(p)
        return _real_path(p)

    monkeypatch.setattr(upload_staging, 'Path', _fake_path)

    started = time.monotonic()
    upload_staging.cleanup_staged(
        r'C:\fake_staging\deadbeefdeadbeefdeadbeefdeadbeef\f.xlsx',
        timeout=2.0,
    )
    elapsed = time.monotonic() - started
    # A non-hanging path should finish in milliseconds.
    assert elapsed < 1.0, (
        f'Happy-path cleanup_staged took {elapsed:.2f}s — the timeout '
        f'wrapper should have negligible overhead on a healthy share.'
    )


# ── Non-client-mode callers are unaffected ─────────────────────────────

def test_cleanup_staged_in_non_client_mode_is_still_a_noop(monkeypatch):
    """In server / standalone mode, cleanup_staged has always been a
    no-op (no staging, nothing to clean). The timeout wrapper must
    not introduce thread-pool spawn on that path."""
    from utils import upload_staging

    monkeypatch.setattr(upload_staging, '_is_client_mode', lambda: False)
    started = time.monotonic()
    upload_staging.cleanup_staged(
        r'C:\staging\deadbeefdeadbeefdeadbeefdeadbeef\f.xlsx',
    )
    elapsed = time.monotonic() - started
    assert elapsed < 0.1, (
        f'Non-client-mode cleanup_staged took {elapsed:.2f}s — expected '
        f'an immediate early return.'
    )
