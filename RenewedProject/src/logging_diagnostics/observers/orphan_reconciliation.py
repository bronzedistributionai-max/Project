"""``OrphanReconciliationSubscriber`` — observes Manifest §4.14 reconciliation.

Per Batch 19F semantic split: ``maintenance.orphan_reconciliation_failed``
event (separate from BUG-06 audit threshold).

The subscriber logs a WARNING record + increments the
``audit_failures_total`` counter (shares the audit failures counter
because operationally the two events have the same triage path).
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames


class OrphanReconciliationSubscriber:
    """Observes maintenance.orphan_reconciliation_failed."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED,)

    def __init__(
        self,
        logger: StructuredLogger,
        metrics: MetricRegistry,
    ) -> None:
        self._logger = logger
        self._metrics = metrics

    @property
    def name(self) -> str:
        return 'orphan_reconciliation'

    def to_spec(self) -> LoggingSubscriberSpec:
        return LoggingSubscriberSpec(
            name=self.name,
            event_names=self.SUBSCRIBED_EVENTS,
            handler=self.handle,
            owner=self,
        )

    def handle(self, envelope: EventEnvelope) -> None:
        try:
            self._metrics.counter('audit_failures_total').increment()
        except Exception:
            pass
        payload: dict[str, Any] = (
            dict(envelope.payload) if isinstance(envelope.payload, dict) else {}
        )
        self._logger.warning(
            event='maintenance.orphan_reconciliation_failed',
            message='Maintenance orphan reconciliation failed (Batch 19F).',
            **payload,
        )


__all__ = ['OrphanReconciliationSubscriber']
