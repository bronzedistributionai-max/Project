"""``JobRegistry`` + ``JobDescriptor`` (Phase 6 Step 12).

Per Services & Jobs Implementation Blueprint §13.1 + Architecture §6.8.

A ``JobRegistry`` holds the declarative job catalog: each job has a stable
``job_id``, a callable, and a trigger (cron / interval). The registry is
populated at construction (Lifecycle composition root) and then handed to
a ``SchedulerPort`` adapter to schedule.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from enum import StrEnum
from typing import Any


class JobTrigger(StrEnum):
    """Stable trigger kinds.

    Maps to APScheduler's ``CronTrigger`` / ``IntervalTrigger`` / ``DateTrigger``
    in the concrete adapter — but the Protocol is adapter-agnostic.
    """

    CRON = 'cron'
    INTERVAL = 'interval'
    DATE = 'date'


@_dc(frozen=True, slots=True)
class JobDescriptor:
    """Declarative job descriptor.

    Per Architecture §6.8.

    Attributes:
        job_id: Stable identifier; unique within a registry.
        callable_: The callable to execute. Receives no arguments — the
            scheduler adapter invokes it directly. (For richer inputs,
            partial-application happens at Lifecycle construction time.)
        trigger: ``JobTrigger`` enum.
        trigger_args: Trigger-specific args (e.g. ``cron='0 2 * * *'`` or
            ``seconds=300``).
        description: Human-readable description for diagnostics.
        max_instances: Max concurrent instances (1 = no overlap).
        misfire_grace_seconds: How long a missed firing remains "valid"
            before being skipped (per APScheduler semantics).
    """

    job_id: str
    callable_: Callable[[], None]
    trigger: JobTrigger
    trigger_args: dict[str, Any] = _dc_field(default_factory=dict)
    description: str = ''
    max_instances: int = 1
    misfire_grace_seconds: int = 60


class JobRegistrationError(Exception):
    """Raised on duplicate registration or invalid descriptor."""


class JobRegistry:
    """Declarative job catalog.

    Per Architecture §6.8.

    Construct + populate at Lifecycle composition root:

        registry = JobRegistry()
        registry.register(JobDescriptor(...))
        scheduler.schedule_all(registry)

    The registry is intentionally simple — orchestration logic lives in
    the ``SchedulerPort`` adapter.
    """

    def __init__(self) -> None:
        self._descriptors: dict[str, JobDescriptor] = {}

    def register(self, descriptor: JobDescriptor) -> None:
        """Register a new job descriptor.

        Raises:
            JobRegistrationError: on duplicate ``job_id``.
        """
        if descriptor.job_id in self._descriptors:
            raise JobRegistrationError(
                f'duplicate job_id: {descriptor.job_id}',
            )
        self._descriptors[descriptor.job_id] = descriptor

    def get(self, job_id: str) -> JobDescriptor | None:
        """Single-descriptor lookup."""
        return self._descriptors.get(job_id)

    def all_descriptors(self) -> tuple[JobDescriptor, ...]:
        """Snapshot of all descriptors (sorted by job_id for determinism)."""
        return tuple(self._descriptors[k] for k in sorted(self._descriptors))

    def __len__(self) -> int:
        return len(self._descriptors)

    def __contains__(self, job_id: object) -> bool:
        return isinstance(job_id, str) and job_id in self._descriptors


__all__ = [
    'JobDescriptor',
    'JobRegistrationError',
    'JobRegistry',
    'JobTrigger',
]
