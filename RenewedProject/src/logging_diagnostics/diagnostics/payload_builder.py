"""``DiagnosticPayloadBuilder`` — assembles a single payload dict.

Per Logging Blueprint §12. Used by Communication Phase 7 to build
``GET /diagnostics/payload`` response.

The payload is the aggregate of all collector results plus correlation
+ identity context, ready for serialization.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from logging_diagnostics.correlation.diagnostic_id import generate_diagnostic_id
from logging_diagnostics.diagnostics.collector_registry import CollectorRegistry
from logging_diagnostics.records.log_record import LogRecord
from logging_diagnostics.redaction.redactor import Redactor


@dataclass(frozen=True, slots=True)
class DiagnosticPayload:
    """Single diagnostic snapshot."""

    diagnostic_id: str
    timestamp: str
    collectors: dict[str, dict[str, Any]]
    failed_collectors: list[str]


class DiagnosticPayloadBuilder:
    """Build a diagnostic payload from a registry of collectors."""

    def __init__(
        self,
        registry: CollectorRegistry,
        redactor: Redactor,
    ) -> None:
        self._registry = registry
        self._redactor = redactor

    def build(self) -> DiagnosticPayload:
        results = self._registry.collect_all()
        collectors_payload: dict[str, dict[str, Any]] = {}
        failed: list[str] = []
        for result in results:
            scrubbed_data = self._redactor.scrub_payload(result.data)
            entry: dict[str, Any] = {'ok': result.ok, 'data': scrubbed_data}
            if result.error is not None:
                entry['error'] = self._redactor.scrub_message(result.error)
                failed.append(result.name)
            collectors_payload[result.name] = entry

        return DiagnosticPayload(
            diagnostic_id=generate_diagnostic_id(),
            timestamp=LogRecord.utcnow_iso(),
            collectors=collectors_payload,
            failed_collectors=failed,
        )


__all__ = ['DiagnosticPayload', 'DiagnosticPayloadBuilder']
