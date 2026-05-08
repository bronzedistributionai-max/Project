"""``ImportExportObserver`` — observes import / export lifecycle events.

Per Logging Blueprint §22.

Subscribes to:
- ``import.started`` / ``.completed`` / ``.failed`` / ``.cancelled``.
- ``export.started`` / ``.completed`` / ``.failed`` / ``.cancelled``.
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames


class ImportExportObserver:
    """Observes import and export job lifecycle events."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (
        EventNames.IMPORT_STARTED,
        EventNames.IMPORT_COMPLETED,
        EventNames.IMPORT_FAILED,
        EventNames.IMPORT_CANCELLED,
        EventNames.EXPORT_STARTED,
        EventNames.EXPORT_COMPLETED,
        EventNames.EXPORT_FAILED,
        EventNames.EXPORT_CANCELLED,
    )

    def __init__(self, logger: StructuredLogger) -> None:
        self._logger = logger

    @property
    def name(self) -> str:
        return 'import_export'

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
        event_name = envelope.event_name
        # Determine level from suffix.
        if event_name.endswith('.failed'):
            self._logger.error(event_name, f'{event_name} observed.', **payload)
        elif event_name.endswith('.cancelled'):
            self._logger.warning(event_name, f'{event_name} observed.', **payload)
        else:
            self._logger.info(event_name, f'{event_name} observed.', **payload)


__all__ = ['ImportExportObserver']
