"""``diagnostics/`` — Collectors + Registry + Payload + Bundle builders.

Per Logging Blueprint §12 + Phase 3 D-08 (Logging declares Protocol;
collectors live with their data owners).
"""

from __future__ import annotations

from logging_diagnostics.diagnostics.bundle_builder import (
    DiagnosticBundle,
    DiagnosticBundleBuilder,
)
from logging_diagnostics.diagnostics.collector_protocol import (
    CollectorResult,
    DiagnosticCollector,
)
from logging_diagnostics.diagnostics.collector_registry import CollectorRegistry
from logging_diagnostics.diagnostics.payload_builder import (
    DiagnosticPayload,
    DiagnosticPayloadBuilder,
)

__all__ = [
    'CollectorRegistry',
    'CollectorResult',
    'DiagnosticBundle',
    'DiagnosticBundleBuilder',
    'DiagnosticCollector',
    'DiagnosticPayload',
    'DiagnosticPayloadBuilder',
]
