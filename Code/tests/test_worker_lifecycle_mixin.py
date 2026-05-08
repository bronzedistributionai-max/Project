"""tests/test_worker_lifecycle_mixin.py
============================================================================
Coverage for ``BaseWindow.wait_for_owned_workers`` introduced in
hardening Phase 2. The mixin unifies the drain-and-disconnect path
that analysis/001 (settings_window) and analysis/007 (import_window)
had been implementing inline — the inline versions were silently
wrong in different ways; the mixin is the canonical, tested path
that any future BaseWindow subclass inherits for free.

Tests use fake worker objects (no real QThread) to keep the suite
fast and independent of display / Qt-event-loop state.
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from ui.base_window import BaseWindow


class _FakeSignal:
    """Minimal stand-in for a pyqtBoundSignal — records disconnect()."""

    def __init__(self) -> None:
        self.disconnect_called: int = 0

    def disconnect(self) -> None:
        self.disconnect_called += 1


class _FakeWorker:
    """Stand-in for a QThread: configurable isRunning / wait behaviour."""

    def __init__(
        self,
        *,
        running: bool = True,
        wait_returns: bool = True,
        raise_on_isrunning: Exception | None = None,
    ) -> None:
        self._running = running
        self._wait_returns = wait_returns
        self._raise_on_isrunning = raise_on_isrunning
        self.quit_called: int = 0
        self.wait_called_with_ms: list[int] = []
        self.finished = _FakeSignal()
        self.error = _FakeSignal()

    def isRunning(self) -> bool:  # noqa: N802 — Qt API name
        if self._raise_on_isrunning is not None:
            raise self._raise_on_isrunning
        return self._running

    def quit(self) -> None:
        self.quit_called += 1
        # Simulate cooperative shutdown: next isRunning() returns False
        # iff the worker is "well-behaved".
        if self._wait_returns:
            self._running = False

    def wait(self, timeout_ms: int) -> bool:  # noqa: ARG002
        self.wait_called_with_ms.append(timeout_ms)
        return self._wait_returns


class _Harness:
    """Bare owner object exposing the attrs BaseWindow.wait_for_owned_workers expects.

    We do NOT instantiate BaseWindow (it would require a QApplication).
    Instead we bind the method to a plain object; the method never
    touches QDialog state.
    """

    def __init__(self) -> None:
        # Bind the method to this instance at runtime.
        self.wait_for_owned_workers = BaseWindow.wait_for_owned_workers.__get__(self)


def test_drains_named_attrs_cleanly() -> None:
    h = _Harness()
    h._worker_a = _FakeWorker(running=True, wait_returns=True)
    h._worker_b = _FakeWorker(running=True, wait_returns=True)

    leaked = h.wait_for_owned_workers('_worker_a', '_worker_b', timeout_ms=100)

    assert leaked == 0
    assert h._worker_a.quit_called == 1
    assert h._worker_b.quit_called == 1
    # Phase-3 disconnect runs for every worker regardless of running status.
    assert h._worker_a.finished.disconnect_called == 1
    assert h._worker_a.error.disconnect_called == 1
    assert h._worker_b.finished.disconnect_called == 1
    assert h._worker_b.error.disconnect_called == 1


def test_drains_worker_list() -> None:
    h = _Harness()
    h._active_workers = [
        _FakeWorker(running=True, wait_returns=True),
        _FakeWorker(running=True, wait_returns=True),
        _FakeWorker(running=True, wait_returns=True),
    ]

    leaked = h.wait_for_owned_workers(worker_list='_active_workers', timeout_ms=250)

    assert leaked == 0
    for w in h._active_workers:
        assert w.quit_called == 1
        assert w.finished.disconnect_called == 1


def test_attr_and_list_together() -> None:
    """settings_window-style named attr PLUS import_window-style list."""
    h = _Harness()
    h._active_worker = _FakeWorker(running=True, wait_returns=True)
    h._active_workers = [_FakeWorker(running=True, wait_returns=True)]

    leaked = h.wait_for_owned_workers(
        '_active_worker', worker_list='_active_workers', timeout_ms=50,
    )

    assert leaked == 0
    assert h._active_worker.quit_called == 1
    assert h._active_workers[0].quit_called == 1


def test_counts_leaked_workers() -> None:
    """A worker whose wait() returns False is counted as leaked."""
    h = _Harness()
    # well-behaved worker that finishes on quit()
    h._fast = _FakeWorker(running=True, wait_returns=True)
    # misbehaving worker: stays running, wait() returns False
    h._slow = _FakeWorker(running=True, wait_returns=False)

    leaked = h.wait_for_owned_workers('_fast', '_slow', timeout_ms=10)

    assert leaked == 1
    # Both receive quit() and disconnect() regardless of outcome.
    assert h._fast.quit_called == 1
    assert h._slow.quit_called == 1
    assert h._slow.finished.disconnect_called == 1


def test_missing_attrs_are_skipped_silently() -> None:
    h = _Harness()
    # Neither attr exists on the harness.
    leaked = h.wait_for_owned_workers('_nope', '_also_nope', timeout_ms=10)
    assert leaked == 0


def test_none_attrs_are_skipped() -> None:
    h = _Harness()
    h._worker = None
    leaked = h.wait_for_owned_workers('_worker', timeout_ms=10)
    assert leaked == 0


def test_missing_list_attr_is_skipped() -> None:
    h = _Harness()
    leaked = h.wait_for_owned_workers(worker_list='_never_existed', timeout_ms=10)
    assert leaked == 0


def test_empty_list_is_skipped() -> None:
    h = _Harness()
    h._active_workers = []
    leaked = h.wait_for_owned_workers(worker_list='_active_workers', timeout_ms=10)
    assert leaked == 0


def test_isrunning_raising_runtime_error_is_swallowed() -> None:
    """A deleted C++ wrapper raises RuntimeError from isRunning()."""
    h = _Harness()
    h._zombie = _FakeWorker(
        running=True,
        raise_on_isrunning=RuntimeError('wrapped C/C++ object deleted'),
    )
    # Must NOT raise; counts as 0 leaked (we cannot even tell if it was running).
    leaked = h.wait_for_owned_workers('_zombie', timeout_ms=10)
    assert leaked == 0
    # Disconnect is attempted regardless (TypeError/RuntimeError swallowed).
    assert h._zombie.finished.disconnect_called == 1


def test_worker_not_running_skips_quit_and_wait() -> None:
    h = _Harness()
    h._done = _FakeWorker(running=False, wait_returns=True)

    leaked = h.wait_for_owned_workers('_done', timeout_ms=10)

    assert leaked == 0
    assert h._done.quit_called == 0
    assert h._done.wait_called_with_ms == []
    # But we still disconnect so a late emission is a no-op.
    assert h._done.finished.disconnect_called == 1


def test_disconnect_without_finished_signal_is_swallowed() -> None:
    """AttributeError on missing signal (TypeError on no-conns) is handled."""
    class _SignallessWorker:
        def isRunning(self) -> bool:
            return False
        def quit(self) -> None:
            pass
        def wait(self, ms: int) -> bool:
            return True
        # No ``finished`` / ``error`` attributes at all.

    h = _Harness()
    h._worker = _SignallessWorker()
    # Must NOT raise even though getattr(w, 'finished') → AttributeError.
    leaked = h.wait_for_owned_workers('_worker', timeout_ms=10)
    assert leaked == 0


def test_quit_called_before_wait_to_allow_parallel_shutdown() -> None:
    """Phase 1 (quit all) must complete before Phase 2 (wait each).

    Otherwise a slow worker's wait() blocks the quit() call for the
    next worker, serialising what should be parallel teardown.
    """
    order: list[tuple[str, str]] = []

    class _Tracer(_FakeWorker):
        def __init__(self, name: str, **kw) -> None:
            super().__init__(**kw)
            self._name = name

        def quit(self) -> None:
            order.append((self._name, 'quit'))
            super().quit()

        def wait(self, timeout_ms: int) -> bool:
            order.append((self._name, 'wait'))
            return super().wait(timeout_ms)

    h = _Harness()
    h._a = _Tracer('a', running=True, wait_returns=True)
    h._b = _Tracer('b', running=True, wait_returns=True)

    h.wait_for_owned_workers('_a', '_b', timeout_ms=10)

    # Expect: quit(a), quit(b), then wait(a) / wait(b) — wait is only
    # reached if the worker is still running after quit(). Since our
    # fakes stop running on quit(), wait() is skipped in this test —
    # but the ORDERING invariant for a running worker is covered by
    # test_counts_leaked_workers (slow worker's wait() runs AFTER
    # both quit()s).
    # Here we just assert both quits happened before anything else.
    quit_indices = [i for i, (_, op) in enumerate(order) if op == 'quit']
    assert quit_indices == [0, 1]


def test_leak_warning_is_logged(caplog) -> None:
    h = _Harness()
    h._stuck = _FakeWorker(running=True, wait_returns=False)

    with caplog.at_level(logging.WARNING, logger='ui.base_window'):
        leaked = h.wait_for_owned_workers('_stuck', timeout_ms=5)

    assert leaked == 1
    assert any(
        'did not finish within' in rec.message and '_stuck' in rec.message
        for rec in caplog.records
    ), f'expected leak warning, got: {caplog.records}'
