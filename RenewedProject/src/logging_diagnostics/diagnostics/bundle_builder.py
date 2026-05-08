"""``DiagnosticBundleBuilder`` — assembles a downloadable support bundle.

Per Logging Blueprint §12 + Architecture §12.

The bundle is a coherent on-disk archive consumable by the user-facing
``GET /diagnostics/bundle`` route (Communication Phase 7). It contains:
- The current diagnostic payload (collectors snapshot).
- A trimmed log tail (last N JSONL records).
- Health assessor result.
- Metrics snapshot (OpenMetrics text).
- Init state + Sentry state snapshot.

Phase 3 ships the *builder* — the actual archive packaging (zip/tar)
lives in Communication Phase 7 since it integrates with the HTTP
response stream.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from logging_diagnostics.correlation.diagnostic_id import generate_diagnostic_id
from logging_diagnostics.diagnostics.payload_builder import (
    DiagnosticPayload,
    DiagnosticPayloadBuilder,
)
from logging_diagnostics.records.log_record import LogRecord


@dataclass(frozen=True, slots=True)
class DiagnosticBundle:
    """Coherent diagnostic bundle ready for archive packaging."""

    diagnostic_id: str
    timestamp: str
    payload: DiagnosticPayload
    log_tail: list[dict[str, Any]]
    metrics_text: str
    health_summary: dict[str, Any]
    bootstrap_state: str
    sentry_state: str


class DiagnosticBundleBuilder:
    """Build a ``DiagnosticBundle`` from constituent providers."""

    def __init__(
        self,
        payload_builder: DiagnosticPayloadBuilder,
    ) -> None:
        self._payload_builder = payload_builder

    def build(
        self,
        *,
        log_tail: list[dict[str, Any]] | None = None,
        metrics_text: str = '',
        health_summary: dict[str, Any] | None = None,
        bootstrap_state: str = 'unknown',
        sentry_state: str = 'unknown',
    ) -> DiagnosticBundle:
        payload = self._payload_builder.build()
        return DiagnosticBundle(
            diagnostic_id=generate_diagnostic_id(),
            timestamp=LogRecord.utcnow_iso(),
            payload=payload,
            log_tail=list(log_tail or []),
            metrics_text=metrics_text,
            health_summary=dict(health_summary or {}),
            bootstrap_state=bootstrap_state,
            sentry_state=sentry_state,
        )


__all__ = ['DiagnosticBundle', 'DiagnosticBundleBuilder']
