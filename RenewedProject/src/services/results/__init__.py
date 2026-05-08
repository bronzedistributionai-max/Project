"""Service result + error envelopes (Phase 6 Step 1).

Per Services & Jobs Implementation Blueprint §28 Step 1 +
Architecture §2 (boundary types between Application Service and caller) +
Phase 6 ``02_decisions_log.md`` D-02 (sub-package layout — Principle-8).

Public re-exports for convenience.
"""

from __future__ import annotations

from services.results.service_errors import (
    ServiceError,
    ServiceErrorCode,
)
from services.results.service_results import (
    ServiceFailure,
    ServiceResult,
    ServiceSuccess,
    ServiceWarning,
)

__all__ = [
    'ServiceError',
    'ServiceErrorCode',
    'ServiceFailure',
    'ServiceResult',
    'ServiceSuccess',
    'ServiceWarning',
]
