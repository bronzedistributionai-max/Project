"""In-memory ``SchedulerPort`` adapter (Phase 6 Step 13).

Per Services & Jobs Implementation Blueprint §13.3 + Architecture §6.8.

Used for tests and development where running an APScheduler thread is
overkill or undesirable. Honors the ``SchedulerPort`` Protocol; can
simulate firings via ``trigger_now(job_id)``.

This adapter does NOT do real wall-clock scheduling — it just holds the
descriptors and lets callers fire them on demand. APScheduler scheduling
is the production path (Step 14, single-file constraint).
"""

from __future__ import annotations

from threading import Lock

from services.jobs.job_registry import JobDescriptor, JobRegistry
from services.jobs.scheduler_port import JobExecution


class InMemorySchedulerAdapter:
    """In-memory ``SchedulerPort`` adapter.

    Satisfies the ``SchedulerPort`` Protocol structurally.
    """

    def __init__(self) -> None:
        self._descriptors: dict[str, JobDescriptor] = {}
        self._fire_counts: dict[str, int] = {}
        self._lock = Lock()
        self._shutdown = False

    def schedule_all(self, registry: JobRegistry) -> None:
        """Register every descriptor (no real scheduling — manual fire)."""
        with self._lock:
            if self._shutdown:
                msg = 'in-memory scheduler is shut down'
                raise RuntimeError(msg)
            for d in registry.all_descriptors():
                self._descriptors[d.job_id] = d
                self._fire_counts.setdefault(d.job_id, 0)

    def shutdown(self, timeout_seconds: float) -> bool:
        """Mark shut down (no in-flight work to drain in this adapter)."""
        with self._lock:
            self._shutdown = True
            return True

    def list_pending(self) -> tuple[JobExecution, ...]:
        with self._lock:
            return tuple(
                JobExecution(
                    job_id=d.job_id,
                    next_run_time=None,
                    trigger_repr=f'{d.trigger.value}({d.trigger_args})',
                    pending=not self._shutdown,
                )
                for d in self._descriptors.values()
            )

    def trigger_now(self, job_id: str) -> bool:
        """Manually fire a job. Returns True if found + executed."""
        with self._lock:
            if self._shutdown:
                return False
            d = self._descriptors.get(job_id)
            if d is None:
                return False
            self._fire_counts[job_id] = self._fire_counts.get(job_id, 0) + 1
        # Execute outside the lock to avoid deadlocks if the callable
        # tries to inspect the adapter.
        d.callable_()
        return True

    def fire_count(self, job_id: str) -> int:
        """Diagnostic: how many times the job has been fired."""
        with self._lock:
            return self._fire_counts.get(job_id, 0)


__all__ = [
    'InMemorySchedulerAdapter',
]
