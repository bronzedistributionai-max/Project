"""``correlation/`` — adapter onto Cross-Cutting CorrelationContext + DiagnosticId.

Per Phase 1 D-04 (CorrelationContext owned by ``shared_primitives``)
+ Phase 3 D-11 (DiagnosticIdGenerator reuses Phase 1 generator).
"""

from __future__ import annotations

from logging_diagnostics.correlation.context_adapter import (
    CorrelationSnapshot,
    capture_snapshot,
)
from logging_diagnostics.correlation.diagnostic_id import (
    DIAGNOSTIC_ID_PREFIX,
    DiagnosticIdGenerator,
    generate_diagnostic_id,
)

__all__ = [
    'DIAGNOSTIC_ID_PREFIX',
    'CorrelationSnapshot',
    'DiagnosticIdGenerator',
    'capture_snapshot',
    'generate_diagnostic_id',
]
