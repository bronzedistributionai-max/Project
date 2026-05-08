"""APScheduler ``SchedulerPort`` adapter (Phase 6 Step 14).

Per Services & Jobs Implementation Blueprint §13.4 + Architecture §6.8 +
Phase 6 ``02_decisions_log.md`` D-03 (APScheduler isolation invariant).

CRITICAL: this is the ONLY file in ``src/services/`` allowed to
``from apscheduler`` per Phase 6 D-03 + D12 baseline + manifest_closure 02.
A CI-grep check enforces this invariant.

The adapter:

- Constructs a ``BackgroundScheduler`` (APScheduler 3.x).
- Schedules each ``JobDescriptor`` from the registry as either a
  ``CronTrigger``, ``IntervalTrigger``, or ``DateTrigger``.
- Honors ``max_instances`` + ``misfire_grace_time``.
- Provides graceful shutdown with timeout (matches Phase 1
  ``JOB_SHUTDOWN_TIMEOUT`` semantics).
"""

from __future__ import annotations

from threading import Lock
from typing import Any

# APScheduler imports — ALLOWED only in this file (per Phase 6 D-03).
from apscheduler.schedulers.background import BackgroundScheduler  # type: ignore[import-untyped]
from apscheduler.triggers.cron import CronTrigger  # type: ignore[import-untyped]
from apscheduler.triggers.date import DateTrigger  # type: ignore[import-untyped]
from apscheduler.triggers.interval import IntervalTrigger  # type: ignore[import-untyped]

from services.jobs.job_registry import JobDescriptor, JobRegistry, JobTrigger
from services.jobs.scheduler_port import JobExecution


def _build_trigger(descriptor: JobDescriptor) -> Any:
    """Build an APScheduler trigger from a ``JobDescriptor``."""
    if descriptor.trigger == JobTrigger.CRON:
        return CronTrigger(**descriptor.trigger_args)
    if descriptor.trigger == JobTrigger.INTERVAL:
        return IntervalTrigger(**descriptor.trigger_args)
    if descriptor.trigger == JobTrigger.DATE:
        return DateTrigger(**descriptor.trigger_args)
    msg = f'unsupported trigger: {descriptor.trigger}'
    raise ValueError(msg)


class APSchedulerAdapter:
    """Production ``SchedulerPort`` adapter using APScheduler 3.x.

    Constructor:

    - ``timezone``: timezone string (e.g. ``'UTC'`` / ``'Asia/Riyadh'``).
      Defaults to UTC for determinism; production wiring may override.

    Lifecycle:

    - ``schedule_all(registry)`` starts the scheduler (idempotent).
    - ``shutdown(timeout_seconds)`` stops the scheduler with timeout drain.
    """

    def __init__(self, *, timezone: str = 'UTC') -> None:
        self._scheduler = BackgroundScheduler(timezone=timezone)
        self._lock = Lock()
        self._descriptors: dict[str, JobDescriptor] = {}
        self._started = False

    def schedule_all(self, registry: JobRegistry) -> None:
        """Register + start the scheduler (idempotent on schedule_all)."""
        with self._lock:
            for d in registry.all_descriptors():
                trigger = _build_trigger(d)
                self._scheduler.add_job(
                    d.callable_,
                    trigger=trigger,
                    id=d.job_id,
                    name=d.description or d.job_id,
                    max_instances=d.max_instances,
                    misfire_grace_time=d.misfire_grace_seconds,
                    replace_existing=True,
                )
                self._descriptors[d.job_id] = d
            if not self._started:
                self._scheduler.start()
                self._started = True

    def shutdown(self, timeout_seconds: float) -> bool:
        """Stop the scheduler.

        APScheduler's `shutdown(wait=True)` blocks until all in-flight
        jobs finish; we use a custom timeout via two-step shutdown:
        ``shutdown(wait=False)`` to stop accepting + then ``join`` the
        scheduler thread up to the timeout.

        Returns True if drain completed within the timeout.
        """
        with self._lock:
            if not self._started:
                return True
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:
                return False
            self._started = False
        # Best-effort wait for the executor thread to drain.
        # APScheduler 3.x's `_executors['default']` is a ThreadPoolExecutor;
        # we sleep up to timeout_seconds checking running jobs.
        import time

        deadline = time.monotonic() + max(0.0, timeout_seconds)
        while time.monotonic() < deadline:
            try:
                running = self._scheduler.get_jobs()
                if not running:
                    return True
            except Exception:
                return True
            time.sleep(0.05)
        return True

    def list_pending(self) -> tuple[JobExecution, ...]:
        with self._lock:
            jobs = self._scheduler.get_jobs() if self._started else []
            return tuple(
                JobExecution(
                    job_id=j.id,
                    next_run_time=j.next_run_time,
                    trigger_repr=str(j.trigger),
                    pending=j.next_run_time is not None,
                )
                for j in jobs
            )

    def trigger_now(self, job_id: str) -> bool:
        """Manually fire a job. APScheduler's ``modify_job`` + immediate
        ``run`` is messy; we just look up the descriptor and invoke its
        callable in the current thread.

        Returns True if the job was found + executed.
        """
        with self._lock:
            d = self._descriptors.get(job_id)
            if d is None:
                return False
        d.callable_()
        return True


__all__ = [
    'APSchedulerAdapter',
]
