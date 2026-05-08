"""``HealthAssessor`` — composes health checks + summarizes.

Per Logging Blueprint §13.

The assessor:
1. Holds a registry of ``HealthCheck`` instances keyed by name.
2. ``summarize()`` invokes every check + reports per-check result + an
   aggregate status (worst-of-all).
3. The composition root (Phase 9) attaches concrete checks during boot
   and keeps the assessor reachable for the ``GET /health`` route
   (Communication Phase 7).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from logging_diagnostics.errors import HealthCheckError
from logging_diagnostics.health.health_check_protocol import (
    HealthCheck,
    HealthCheckResult,
)
from logging_diagnostics.health.status_taxonomy import HealthStatus


@dataclass(frozen=True, slots=True)
class HealthSummary:
    """Aggregate health snapshot."""

    overall: HealthStatus
    checks: list[HealthCheckResult] = field(default_factory=list)


class HealthAssessor:
    """Composite health assessor.

    The aggregate ``overall`` status is the *worst* (lowest severity) of
    all check statuses; if no checks are registered, ``overall`` is
    ``UNKNOWN``.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._checks: dict[str, HealthCheck] = {}

    def register(self, check: HealthCheck) -> None:
        with self._lock:
            if check.name in self._checks:
                raise HealthCheckError(f'health check {check.name!r} already registered')
            self._checks[check.name] = check

    def deregister(self, name: str) -> None:
        with self._lock:
            self._checks.pop(name, None)

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._checks.keys())

    def summarize(self) -> HealthSummary:
        with self._lock:
            checks = sorted(self._checks.values(), key=lambda c: c.name)
        results: list[HealthCheckResult] = []
        for check in checks:
            try:
                results.append(check.check())
            except Exception as exc:
                results.append(
                    HealthCheckResult(
                        name=check.name,
                        status=HealthStatus.UNHEALTHY,
                        detail=f'{type(exc).__name__}: {exc}',
                    )
                )

        if not results:
            return HealthSummary(overall=HealthStatus.UNKNOWN, checks=[])

        worst = min(results, key=lambda r: r.status.severity).status
        return HealthSummary(overall=worst, checks=results)


__all__ = ['HealthAssessor', 'HealthSummary']
