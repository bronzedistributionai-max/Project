"""``EventingObserver`` — observes Cross-Cutting Eventing self events.

Per Logging Blueprint §20 + Phase 1 EventNames
(``EVENTING_SUBSCRIBER_FAILED``, ``EVENTING_SLOW_SUBSCRIBER``,
``METRICS_SNAPSHOT_FAILED``).

The observer increments per-subscriber failure / slow counters and
emits a structured WARNING / ERROR record. This subscriber lives WITHIN
the Logging layer, but it's important that subscribers are NOT
self-recursive: this observer must NOT publish a new event when it logs
(or the Eventing bus would loop).
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames


class EventingObserver:
    """Eventing self-observability subscriber."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (
        EventNames.EVENTING_SUBSCRIBER_FAILED,
        EventNames.EVENTING_SLOW_SUBSCRIBER,
        EventNames.METRICS_SNAPSHOT_FAILED,
    )

    def __init__(
        self,
        logger: StructuredLogger,
        metrics: MetricRegistry,
    ) -> None:
        self._logger = logger
        self._metrics = metrics

    @property
    def name(self) -> str:
        return 'eventing'

    def to_spec(self) -> LoggingSubscriberSpec:
        return LoggingSubscriberSpec(
            name=self.name,
            event_names=self.SUBSCRIBED_EVENTS,
            handler=self.handle,
            owner=self,
        )

    def handle(self, envelope: EventEnvelope) -> None:
        payload: dict[str, Any] = (
            dict(envelope.payload) if isinstance(envelope.payload, dict) else {}
        )
        subscriber_name = str(payload.get('subscriber') or 'unknown')

        if envelope.event_name == EventNames.EVENTING_SUBSCRIBER_FAILED:
            try:
                self._metrics.counter('eventing_subscriber_failures_total').increment(
                    labels={'subscriber': subscriber_name}
                )
            except Exception:
                pass
            self._logger.error(
                event='eventing.subscriber.failed',
                message=f'Subscriber failed: {subscriber_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.EVENTING_SLOW_SUBSCRIBER:
            try:
                self._metrics.counter('eventing_slow_subscribers_total').increment(
                    labels={'subscriber': subscriber_name}
                )
            except Exception:
                pass
            self._logger.warning(
                event='eventing.slow_subscriber',
                message=f'Slow subscriber detected: {subscriber_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.METRICS_SNAPSHOT_FAILED:
            self._logger.warning(
                event='metrics.snapshot.failed',
                message='Metrics snapshot failed.',
                **payload,
            )


__all__ = ['EventingObserver']
