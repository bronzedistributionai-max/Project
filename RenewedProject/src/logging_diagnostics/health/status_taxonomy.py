"""``HealthStatus`` — five-state health taxonomy.

Per Logging Blueprint §13 + Phase 3 D-10.

States (ordered worst → best):
- ``UNKNOWN``  — probe yielded no data (e.g. dependency not yet started).
- ``UNHEALTHY`` — primary functionality broken.
- ``DEGRADED`` — operational but with reduced capability.
- ``STARTING`` — initializing; not yet ready to serve.
- ``HEALTHY``  — fully operational.

The ordering is exposed via ``HealthStatus.severity`` so a composite
assessor can pick the worst status from a list of checks.
"""

from __future__ import annotations

import enum


class HealthStatus(enum.Enum):
    """Five-state health taxonomy (ordered worst → best)."""

    UNKNOWN = 'unknown'
    UNHEALTHY = 'unhealthy'
    DEGRADED = 'degraded'
    STARTING = 'starting'
    HEALTHY = 'healthy'

    @property
    def severity(self) -> int:
        """Severity rank (lower = worse). Used by HealthAssessor.summarize."""
        return _SEVERITY[self]


_SEVERITY: dict[HealthStatus, int] = {
    HealthStatus.UNKNOWN: 0,
    HealthStatus.UNHEALTHY: 1,
    HealthStatus.DEGRADED: 2,
    HealthStatus.STARTING: 3,
    HealthStatus.HEALTHY: 4,
}


__all__ = ['HealthStatus']
