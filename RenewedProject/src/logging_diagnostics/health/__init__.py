"""``health/`` — HealthCheck Protocol + Assessor + 5-state taxonomy.

Per Logging Blueprint §13 + Phase 3 D-10 (Phase 3 = framework only).
"""

from __future__ import annotations

from logging_diagnostics.health.health_assessor import HealthAssessor, HealthSummary
from logging_diagnostics.health.health_check_protocol import (
    HealthCheck,
    HealthCheckResult,
)
from logging_diagnostics.health.status_taxonomy import HealthStatus

__all__ = [
    'HealthAssessor',
    'HealthCheck',
    'HealthCheckResult',
    'HealthStatus',
    'HealthSummary',
]
