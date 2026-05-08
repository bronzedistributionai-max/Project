"""Correlation primitives: ID generators + ``CorrelationContext``.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 4):
adjuncts to Eventing primitive's correlation_id propagation.

Pure stdlib only (``uuid``, ``secrets``, ``dataclasses``). No layer-specific
concrete — the same UUID4 hex generation works for every consumer.
"""

from __future__ import annotations

from shared_primitives.correlation.correlation_context import CorrelationContext
from shared_primitives.correlation.correlation_id import generate_correlation_id
from shared_primitives.correlation.event_id import generate_event_id
from shared_primitives.correlation.job_id import generate_job_id
from shared_primitives.correlation.request_id import generate_request_id

__all__ = [
    'CorrelationContext',
    'generate_correlation_id',
    'generate_event_id',
    'generate_job_id',
    'generate_request_id',
]
