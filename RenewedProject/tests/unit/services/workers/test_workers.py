"""Tests for Phase 6 Step 4 — worker / cancellation / progress primitives.

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest

from services.workers import (
    CancellationError,
    CancellationToken,
    CancellationTokenSource,
    ProgressEvent,
    ProgressReporter,
    WorkerPool,
    WorkerPoolStats,
)

# ----------------------------------------------------------------- #
# CancellationToken / CancellationTokenSource
# ----------------------------------------------------------------- #


class TestCancellation:
    def test_token_initially_not_cancelled(self) -> None:
        src = CancellationTokenSource()
        assert src.is_cancelled is False
        assert src.token.is_cancelled is False

    def test_cancel_propagates_to_token(self) -> None:
        src = CancellationTokenSource()
        token = src.token
        src.cancel()
        assert token.is_cancelled is True
        assert src.is_cancelled is True

    def test_cancel_is_idempotent(self) -> None:
        src = CancellationTokenSource()
        src.cancel()
        src.cancel()  # no-op; should not raise
        assert src.token.is_cancelled is True

    def test_raise_if_cancelled_no_op_when_not_cancelled(self) -> None:
        src = CancellationTokenSource()
        src.token.raise_if_cancelled()  # no exception

    def test_raise_if_cancelled_raises_when_cancelled(self) -> None:
        src = CancellationTokenSource()
        src.cancel()
        with pytest.raises(CancellationError):
            src.token.raise_if_cancelled()

    def test_wait_for_cancel_returns_true_when_cancelled(self) -> None:
        src = CancellationTokenSource()
        src.cancel()
        # Already cancelled — returns immediately True.
        assert src.token.wait_for_cancel(timeout_seconds=0.01) is True

    def test_wait_for_cancel_returns_false_on_timeout(self) -> None:
        src = CancellationTokenSource()
        # Never cancelled — should time out and return False.
        assert src.token.wait_for_cancel(timeout_seconds=0.05) is False


# ----------------------------------------------------------------- #
# WorkerPool
# ----------------------------------------------------------------- #


class TestWorkerPool:
    def test_invalid_max_workers_raises(self) -> None:
        with pytest.raises(ValueError):
            WorkerPool(max_workers=0)

    def test_invalid_max_queue_raises(self) -> None:
        with pytest.raises(ValueError):
            WorkerPool(max_workers=1, max_queue=-1)

    def test_submit_runs_callable(self) -> None:
        pool = WorkerPool(max_workers=2)
        try:
            src = CancellationTokenSource()
            fut = pool.submit(lambda t: 7, src.token)
            assert fut.result(timeout=2.0) == 7
        finally:
            pool.shutdown_drain(timeout_seconds=1.0)

    def test_submit_passes_token(self) -> None:
        pool = WorkerPool(max_workers=2)
        try:
            src = CancellationTokenSource()
            fut = pool.submit(lambda t: t.is_cancelled, src.token)
            assert fut.result(timeout=2.0) is False
        finally:
            pool.shutdown_drain(timeout_seconds=1.0)

    def test_submit_after_shutdown_raises(self) -> None:
        pool = WorkerPool(max_workers=1)
        pool.shutdown_drain(timeout_seconds=0.5)
        src = CancellationTokenSource()
        with pytest.raises(RuntimeError):
            pool.submit(lambda t: 1, src.token)

    def test_stats_snapshot(self) -> None:
        pool = WorkerPool(max_workers=2)
        try:
            stats = pool.stats()
            assert isinstance(stats, WorkerPoolStats)
            assert stats.max_workers == 2
            assert stats.active == 0
            assert stats.queued == 0
        finally:
            pool.shutdown_drain(timeout_seconds=1.0)

    def test_completed_count_increments(self) -> None:
        pool = WorkerPool(max_workers=2)
        try:
            src = CancellationTokenSource()
            futs = [pool.submit(lambda t: 1, src.token) for _ in range(5)]
            for f in futs:
                f.result(timeout=2.0)
            stats = pool.stats()
            assert stats.completed == 5
        finally:
            pool.shutdown_drain(timeout_seconds=1.0)

    def test_max_queue_back_pressure(self) -> None:
        # Use small pool + bounded queue to provoke rejection.
        pool = WorkerPool(max_workers=1, max_queue=1)
        try:
            src = CancellationTokenSource()
            # Submit a slow task to fill the worker.
            blocker = pool.submit(lambda t: time.sleep(0.2), src.token)
            # Submit one more — should fit in queue.
            queued = pool.submit(lambda t: 1, src.token)
            # Third submission should raise (queue full).
            with pytest.raises(RuntimeError):
                pool.submit(lambda t: 2, src.token)
            blocker.result(timeout=2.0)
            queued.result(timeout=2.0)
        finally:
            pool.shutdown_drain(timeout_seconds=1.0)

    def test_cancellation_propagation_in_running_task(self) -> None:
        """A running task observes cancellation if it checks the token."""
        pool = WorkerPool(max_workers=1)
        try:
            src = CancellationTokenSource()

            def long_task(t: CancellationToken) -> str:
                for _ in range(50):
                    time.sleep(0.02)
                    t.raise_if_cancelled()
                return 'completed'

            fut = pool.submit(long_task, src.token)
            time.sleep(0.05)
            src.cancel()
            with pytest.raises(CancellationError):
                fut.result(timeout=2.0)
        finally:
            pool.shutdown_drain(timeout_seconds=1.0)


# ----------------------------------------------------------------- #
# ProgressEvent
# ----------------------------------------------------------------- #


class TestProgressEvent:
    def test_minimal_construction(self) -> None:
        ev = ProgressEvent(
            operation_id='op-1',
            phase='parsing',
            completed_units=10,
            total_units=100,
            message='10/100',
            emitted_at=datetime.now(UTC),
        )
        assert ev.operation_id == 'op-1'
        assert ev.phase == 'parsing'
        assert ev.completed_units == 10
        assert ev.total_units == 100

    def test_fraction_complete_normal(self) -> None:
        ev = ProgressEvent(
            operation_id='op-1',
            phase='p',
            completed_units=5,
            total_units=10,
            message=None,
            emitted_at=datetime.now(UTC),
        )
        assert ev.fraction_complete == 0.5

    def test_fraction_complete_indeterminate(self) -> None:
        ev = ProgressEvent(
            operation_id='op-1',
            phase='p',
            completed_units=5,
            total_units=None,
            message=None,
            emitted_at=datetime.now(UTC),
        )
        assert ev.fraction_complete is None

    def test_fraction_complete_clamped_to_one(self) -> None:
        ev = ProgressEvent(
            operation_id='op-1',
            phase='p',
            completed_units=12,
            total_units=10,
            message=None,
            emitted_at=datetime.now(UTC),
        )
        assert ev.fraction_complete == 1.0

    def test_fraction_complete_zero_total(self) -> None:
        ev = ProgressEvent(
            operation_id='op-1',
            phase='p',
            completed_units=0,
            total_units=0,
            message=None,
            emitted_at=datetime.now(UTC),
        )
        assert ev.fraction_complete is None

    def test_is_frozen(self) -> None:
        from dataclasses import FrozenInstanceError

        ev = ProgressEvent(
            operation_id='op-1',
            phase='p',
            completed_units=5,
            total_units=10,
            message=None,
            emitted_at=datetime.now(UTC),
        )
        with pytest.raises(FrozenInstanceError):
            ev.completed_units = 10  # type: ignore[misc]


class TestProgressReporterProtocol:
    def test_minimal_implementor_satisfies(self) -> None:
        events: list[ProgressEvent] = []

        class _R:
            def report(self, event: ProgressEvent) -> None:
                events.append(event)

        r = _R()
        assert isinstance(r, ProgressReporter)
        ev = ProgressEvent(
            operation_id='op-1',
            phase='p',
            completed_units=1,
            total_units=2,
            message=None,
            emitted_at=datetime.now(UTC),
        )
        r.report(ev)
        assert events == [ev]
