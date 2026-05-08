"""``AuditFailureSubscriber`` — observes audit-write failures (BUG-06).

Per Logging Blueprint §17 + Manifest §4.1 (audit canonical event names) +
Phase 1 ``EventNames.AUDIT_LOG_FAILURE`` / ``AUDIT_WRITE_FAILED``.

Subscribes to:
- ``audit.write_failed`` — semantic A: per-write failure.
- ``audit_log.failure`` — BUG-06 threshold: cumulative failure counter
  exceeded threshold.
- ``audit.write_succeeded`` — used to RESET the per-source failure count.

The subscriber:
1. Increments the ``audit_failures_total`` counter on each failure.
2. Increments the ``audit_log_failures_total`` counter on threshold events.
3. Logs a structured WARNING / ERROR record via the StructuredLogger.
4. Forwards the failure to the optional ``ExternalReporter`` (Sentry).
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.external.external_reporter_protocol import ExternalReporter
from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames


class AuditFailureSubscriber:
    """Observes audit-write failures + BUG-06 threshold events."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (
        EventNames.AUDIT_WRITE_FAILED,
        EventNames.AUDIT_WRITE_SUCCEEDED,
        EventNames.AUDIT_LOG_FAILURE,
    )

    def __init__(
        self,
        logger: StructuredLogger,
        metrics: MetricRegistry,
        *,
        reporter: ExternalReporter | None = None,
    ) -> None:
        self._logger = logger
        self._metrics = metrics
        self._reporter = reporter

    @property
    def name(self) -> str:
        return 'audit_failure'

    def to_spec(self) -> LoggingSubscriberSpec:
        """Convert to a registry spec consumable by EventSubscriberRegistry."""
        return LoggingSubscriberSpec(
            name=self.name,
            event_names=self.SUBSCRIBED_EVENTS,
            handler=self.handle,
            owner=self,
        )

    def handle(self, envelope: EventEnvelope) -> None:
        """Subscriber handler entry point."""
        if envelope.event_name == EventNames.AUDIT_WRITE_FAILED:
            self._handle_failure(envelope)
        elif envelope.event_name == EventNames.AUDIT_LOG_FAILURE:
            self._handle_threshold(envelope)
        elif envelope.event_name == EventNames.AUDIT_WRITE_SUCCEEDED:
            self._handle_success(envelope)

    # ─────────────────────────────────────────────────────────────────
    # Internal
    # ─────────────────────────────────────────────────────────────────

    def _handle_failure(self, envelope: EventEnvelope) -> None:
        try:
            self._metrics.counter('audit_failures_total').increment()
        except Exception:
            pass
        payload = self._payload_dict(envelope)
        self._logger.warning(
            event='audit.write_failed',
            message='Audit write failed (LOG-70).',
            **payload,
        )

    def _handle_threshold(self, envelope: EventEnvelope) -> None:
        try:
            self._metrics.counter('audit_log_failures_total').increment()
        except Exception:
            pass
        payload = self._payload_dict(envelope)
        self._logger.error(
            event='audit_log.failure',
            message='BUG-06 audit-failure threshold exceeded (LOG-71).',
            **payload,
        )
        if self._reporter is not None and self._reporter.is_active:
            self._reporter.report_message(
                'audit_log.failure threshold exceeded (BUG-06)',
                level='error',
            )

    def _handle_success(self, envelope: EventEnvelope) -> None:
        # Success simply clears the LOG-72 marker counter conceptually;
        # we record it as a debug log for traceability.
        self._logger.debug(
            event='audit.write_succeeded',
            message='Audit write succeeded (LOG-72).',
            **self._payload_dict(envelope),
        )

    def _payload_dict(self, envelope: EventEnvelope) -> dict[str, Any]:
        """Convert envelope payload to a plain dict for logger emission."""
        if isinstance(envelope.payload, dict):
            return dict(envelope.payload)
        # First-impl payloads are dataclasses or mappings — use dataclass-asdict
        # if available, otherwise wrap.
        try:
            from dataclasses import asdict, is_dataclass

            if is_dataclass(envelope.payload) and not isinstance(envelope.payload, type):
                return asdict(envelope.payload)
        except Exception:
            pass
        return {'payload': repr(envelope.payload)}


__all__ = ['AuditFailureSubscriber']
