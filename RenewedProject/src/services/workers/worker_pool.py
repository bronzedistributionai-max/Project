"""Worker pool orchestrator (Phase 6 Step 4).

Per Services & Jobs Implementation Blueprint §28 Step 4 + Architecture §5
(WorkerPool — bounded concurrent execution).

The ``WorkerPool`` is a thin wrapper over ``concurrent.futures.ThreadPoolExecutor``
that adds:

- Cooperative-cancellation propagation (``CancellationToken``).
- Bounded queue size (back-pressure).
- ``shutdown_drain(timeout_seconds)`` graceful drain semantics matching
  Phase 1 ``JOB_SHUTDOWN_TIMEOUT`` (per ``SchedulerConfig``).

It does NOT consume Cross-Cutting Reliability primitives — those target
external resources (DB / HTTP). In-process worker concurrency is a domain
orchestration concern.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass as _dc
from threading import Lock
from typing import TypeVar

from services.workers.cancellation import CancellationToken

T = TypeVar('T')


@_dc(frozen=True, slots=True)
class WorkerPoolStats:
    """Snapshot of pool stats (frozen).

    Attributes:
        max_workers: Configured upper bound.
        active: Currently in-flight tasks.
        queued: Tasks accepted but not yet started.
        completed: Cumulative completed task count since pool start.
        rejected: Cumulative submissions rejected (queue full / shutdown).
    """

    max_workers: int
    active: int
    queued: int
    completed: int
    rejected: int


class WorkerPool:
    """Bounded thread pool with cooperative cancellation.

    Per Architecture §5.

    Args:
        max_workers: Upper bound on concurrent workers.
        max_queue: Optional upper bound on queued (not-yet-started) tasks.
            ``None`` means unbounded (delegated to executor).
        thread_name_prefix: Prefix for worker thread names.

    Lifecycle:

    - ``submit(fn, token)`` schedules ``fn`` and returns a ``Future``.
      ``fn`` should accept the ``CancellationToken`` as its first parameter
      (or ignore it) and check it at safe-points.
    - ``shutdown_drain(timeout_seconds)`` requests no new submissions and
      drains in-flight work within ``timeout_seconds``. Returns ``True``
      if drain completed before timeout.
    - The pool is single-use — once shut down, do not reuse.
    """

    def __init__(
        self,
        *,
        max_workers: int,
        max_queue: int | None = None,
        thread_name_prefix: str = 'svc-worker',
    ) -> None:
        if max_workers < 1:
            raise ValueError(f'max_workers must be >= 1, got {max_workers}')
        if max_queue is not None and max_queue < 0:
            raise ValueError(f'max_queue must be >= 0 or None, got {max_queue}')
        self._max_workers = max_workers
        self._max_queue = max_queue
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix=thread_name_prefix,
        )
        self._lock = Lock()
        self._active = 0
        self._queued = 0
        self._completed = 0
        self._rejected = 0
        self._shutdown = False

    # ----------------------------------------------------------------- #
    # Submission
    # ----------------------------------------------------------------- #

    def submit(
        self,
        fn: Callable[[CancellationToken], T],
        token: CancellationToken,
    ) -> Future[T]:
        """Submit a callable to the pool.

        The callable receives the ``CancellationToken`` as its only
        parameter. It is expected to call ``token.raise_if_cancelled()``
        at safe points.

        Raises:
            RuntimeError: when the pool is shut down or queue is full.
        """
        with self._lock:
            if self._shutdown:
                self._rejected += 1
                raise RuntimeError('worker pool is shut down')
            if self._max_queue is not None and self._queued >= self._max_queue:
                self._rejected += 1
                raise RuntimeError(f'worker pool queue is full (max_queue={self._max_queue})')
            self._queued += 1

        def _runner() -> T:
            with self._lock:
                self._queued -= 1
                self._active += 1
            try:
                return fn(token)
            finally:
                with self._lock:
                    self._active -= 1
                    self._completed += 1

        return self._executor.submit(_runner)

    # ----------------------------------------------------------------- #
    # Lifecycle
    # ----------------------------------------------------------------- #

    def shutdown_drain(self, timeout_seconds: float) -> bool:
        """Request graceful drain.

        Marks the pool as shut down (no new submissions accepted), then
        waits up to ``timeout_seconds`` for in-flight tasks to finish.

        Returns:
            ``True`` if drain completed before timeout; ``False`` if
            timeout elapsed with tasks still in-flight.
        """
        with self._lock:
            self._shutdown = True
        # Python 3.13: ThreadPoolExecutor.shutdown supports `cancel_futures`
        # but not a direct timeout. We use `wait=False` and poll instead.
        self._executor.shutdown(wait=False, cancel_futures=False)
        # Poll for in-flight completion. The interval is a balance between
        # responsiveness and CPU.
        import time

        deadline = time.monotonic() + max(0.0, timeout_seconds)
        while time.monotonic() < deadline:
            with self._lock:
                if self._active == 0 and self._queued == 0:
                    return True
            time.sleep(0.05)
        with self._lock:
            return self._active == 0 and self._queued == 0

    # ----------------------------------------------------------------- #
    # Diagnostics
    # ----------------------------------------------------------------- #

    def stats(self) -> WorkerPoolStats:
        """Return a snapshot of pool stats."""
        with self._lock:
            return WorkerPoolStats(
                max_workers=self._max_workers,
                active=self._active,
                queued=self._queued,
                completed=self._completed,
                rejected=self._rejected,
            )


__all__ = [
    'WorkerPool',
    'WorkerPoolStats',
]
