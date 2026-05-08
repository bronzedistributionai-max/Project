"""``HealthCheck`` Protocol + ``HealthCheckResult`` data carrier.

Per Logging Blueprint §13 + Phase 3 D-10 (Phase 3 ships Protocol +
assessor; concrete checks live in their owning phases).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from logging_diagnostics.health.status_taxonomy import HealthStatus


@dataclass(frozen=True, slots=True)
class HealthCheckResult:
    """Single health-check outcome.

    Args:
        name: Stable identifier (e.g. ``'database.connection'``).
        status: Five-state taxonomy value.
        detail: Short human-readable detail (already redacted).
        data: Optional structured payload (already redacted).
    """

    name: str
    status: HealthStatus
    detail: str = ''
    data: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class HealthCheck(Protocol):
    """Single-probe health-check contract."""

    @property
    def name(self) -> str:
        """Stable identifier."""
        ...

    def check(self) -> HealthCheckResult:
        """Run the probe + return a result.

        MUST NOT raise — wrap exceptions into
        ``HealthCheckResult(status=HealthStatus.UNHEALTHY, detail=...)``.
        """
        ...


__all__ = ['HealthCheck', 'HealthCheckResult']
