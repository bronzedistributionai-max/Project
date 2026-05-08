"""``ChangeLogObserver`` — observes change_log invariant violations + delivery.

Per Logging Blueprint §19 + Manifest §4.7 (change_log = Database storage +
Communication orchestration).

Subscribes to:
- ``change_log.invariant_violation`` — schema or invariant violation.
- ``change_log.delivery_failed``     — change_log delivery dropped.
- ``change_log.persistence_failed``  — change_log persist failed.
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames


class ChangeLogObserver:
    """Observes change-log invariant + delivery / persistence failures."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (
        EventNames.CHANGE_LOG_INVARIANT_VIOLATION,
        EventNames.CHANGE_LOG_DELIVERY_FAILED,
        EventNames.CHANGE_LOG_PERSISTENCE_FAILED,
    )

    def __init__(self, logger: StructuredLogger) -> None:
        self._logger = logger

    @property
    def name(self) -> str:
        return 'change_log'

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
        if envelope.event_name == EventNames.CHANGE_LOG_INVARIANT_VIOLATION:
            self._logger.error(
                event='change_log.invariant_violation',
                message='Change log invariant violation observed.',
                **payload,
            )
        elif envelope.event_name == EventNames.CHANGE_LOG_DELIVERY_FAILED:
            self._logger.warning(
                event='change_log.delivery_failed',
                message='Change log delivery failed.',
                **payload,
            )
        elif envelope.event_name == EventNames.CHANGE_LOG_PERSISTENCE_FAILED:
            self._logger.error(
                event='change_log.persistence_failed',
                message='Change log persistence failed.',
                **payload,
            )


__all__ = ['ChangeLogObserver']
