"""``SchedulerPort`` Protocol (Phase 6 Step 13).

Per Services & Jobs Implementation Blueprint §13.2 + Architecture §6.8.

The port is adapter-agnostic. Concrete adapters:

- ``InMemorySchedulerAdapter`` — tests + dev (no real scheduler).
- ``APSchedulerAdapter`` — production (Step 14, single-file constraint).

Per Phase 6 D-03: only ``services/jobs/scheduler_adapter_apscheduler.py``
may ``from apscheduler``. Any other file is a CI-grep violation.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from datetime import datetime
from typing import Protocol, runtime_checkable

from services.jobs.job_registry import JobRegistry


@_dc(frozen=True, slots=True)
class JobExecution:
    """Snapshot of a scheduled job execution.

    Returned by ``SchedulerPort.list_pending(...)`` for diagnostics.
    """

    job_id: str
    next_run_time: datetime | None
    trigger_repr: str
    pending: bool


@runtime_checkable
class SchedulerPort(Protocol):
    """Adapter-agnostic scheduler port.

    Lifecycle:

    - ``schedule_all(registry)``: schedule every descriptor in the registry.
    - ``shutdown(timeout_seconds)``: graceful drain.
    - ``list_pending()``: diagnostic snapshot.
    - ``trigger_now(job_id)``: manual fire (useful for tests + admin UI).
    """

    def schedule_all(self, registry: JobRegistry) -> None:
        """Schedule every descriptor in the registry."""
        ...

    def shutdown(self, timeout_seconds: float) -> bool:
        """Stop accepting new firings + drain in-flight; return success."""
        ...

    def list_pending(self) -> tuple[JobExecution, ...]:
        """Snapshot of pending job executions."""
        ...

    def trigger_now(self, job_id: str) -> bool:
        """Manually fire a job by id; returns True if found + fired."""
        ...


__all__ = [
    'JobExecution',
    'SchedulerPort',
]
