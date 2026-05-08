"""``SERVICES_EVENT_DEFINITIONS`` + ``register_services_events`` (Phase 6 D-09).

Per Phase 6 ``02_decisions_log.md`` D-05 + D-09. Mirrors
``configuration.provider.config_provider.register_configuration_events``.

Lifecycle (Phase 9) calls ``register_services_events(registry)`` after
constructing the Cross-Cutting ``EventRegistry`` so every Phase 6 event
is in the canonical registry before any Service publishes.
"""

from __future__ import annotations

from typing import Any, Literal

from services.eventing.payloads import (
    BackupCreatedPayload,
    BackupFailedPayload,
    BackupStartedPayload,
    CasesAddedPayload,
    CasesRestoredPayload,
    CasesSoftDeletedPayload,
    CasesUpdatedPayload,
    DeadLetterAddedPayload,
    DeadLetterDisposedPayload,
    DeletionsPurgedPayload,
    DrDrillCompletedPayload,
    DrDrillFailedPayload,
    DrDrillStartedPayload,
    ExportCompletedPayload,
    ExportFailedPayload,
    ExportStartedPayload,
    ImportCancelledPayload,
    ImportCompletedPayload,
    ImportFailedPayload,
    ImportStartedPayload,
    MidnightResetRequestedPayload,
    NotificationCycleCompletedPayload,
    NotificationCycleStartedPayload,
    NotificationDispatchCompletedPayload,
    NotificationSuppressedPayload,
)
from shared_primitives.events.delivery_policy import DeliveryPolicy
from shared_primitives.events.event_names import EventNames
from shared_primitives.events.event_registry import (
    EventDefinition,
    EventRegistry,
    register_layer_events,
)

_RedactionClassificationT = Literal['safe', 'redacted', 'sensitive']


def _services_def(
    *,
    event_name: str,
    payload_schema: type,
    consumers: tuple[Any, ...],
    delivery: DeliveryPolicy = DeliveryPolicy.SYNC_LOCAL,
    redaction: _RedactionClassificationT = 'safe',
    is_committed: bool = True,
    is_cross_process: bool = True,
) -> EventDefinition:
    """Construct a Services-owned ``EventDefinition`` with sensible defaults."""
    return EventDefinition(
        event_name=event_name,
        payload_schema=payload_schema,
        payload_schema_version=1,
        owner_layer='services',
        consumer_layers=consumers,
        delivery_policy=delivery,
        redaction_classification=redaction,
        is_committed_state=is_committed,
        is_cross_process=is_cross_process,
    )


SERVICES_EVENT_DEFINITIONS: tuple[EventDefinition, ...] = (
    # Cases
    _services_def(
        event_name=EventNames.CASES_ADDED,
        payload_schema=CasesAddedPayload,
        consumers=('ui', 'communication', 'logging'),
    ),
    _services_def(
        event_name=EventNames.CASES_UPDATED,
        payload_schema=CasesUpdatedPayload,
        consumers=('ui', 'communication', 'logging'),
    ),
    _services_def(
        event_name=EventNames.CASES_SOFT_DELETED,
        payload_schema=CasesSoftDeletedPayload,
        consumers=('ui', 'communication', 'logging'),
    ),
    _services_def(
        event_name=EventNames.CASES_RESTORED,
        payload_schema=CasesRestoredPayload,
        consumers=('ui', 'communication', 'logging'),
    ),
    # Import
    _services_def(
        event_name=EventNames.IMPORT_STARTED,
        payload_schema=ImportStartedPayload,
        consumers=('ui', 'logging'),
        is_committed=False,
    ),
    _services_def(
        event_name=EventNames.IMPORT_COMPLETED,
        payload_schema=ImportCompletedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.IMPORT_FAILED,
        payload_schema=ImportFailedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.IMPORT_CANCELLED,
        payload_schema=ImportCancelledPayload,
        consumers=('ui', 'logging'),
    ),
    # Export
    _services_def(
        event_name=EventNames.EXPORT_STARTED,
        payload_schema=ExportStartedPayload,
        consumers=('ui', 'logging'),
        is_committed=False,
    ),
    _services_def(
        event_name=EventNames.EXPORT_COMPLETED,
        payload_schema=ExportCompletedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.EXPORT_FAILED,
        payload_schema=ExportFailedPayload,
        consumers=('ui', 'logging'),
    ),
    # Notifications
    _services_def(
        event_name=EventNames.NOTIFICATION_CYCLE_STARTED,
        payload_schema=NotificationCycleStartedPayload,
        consumers=('ui', 'logging'),
        is_committed=False,
    ),
    _services_def(
        event_name=EventNames.NOTIFICATION_CYCLE_COMPLETED,
        payload_schema=NotificationCycleCompletedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.NOTIFICATION_DISPATCH_COMPLETED,
        payload_schema=NotificationDispatchCompletedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.NOTIFICATION_SUPPRESSED,
        payload_schema=NotificationSuppressedPayload,
        consumers=('logging',),
        is_committed=False,
        is_cross_process=False,
    ),
    # Dead-letter
    _services_def(
        event_name=EventNames.DEAD_LETTER_ADDED,
        payload_schema=DeadLetterAddedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.DEAD_LETTER_DISPOSED,
        payload_schema=DeadLetterDisposedPayload,
        consumers=('ui', 'logging'),
    ),
    # Maintenance / Backup / DR
    _services_def(
        event_name=EventNames.BACKUP_STARTED,
        payload_schema=BackupStartedPayload,
        consumers=('ui', 'logging'),
        is_committed=False,
    ),
    _services_def(
        event_name=EventNames.BACKUP_CREATED,
        payload_schema=BackupCreatedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.BACKUP_FAILED,
        payload_schema=BackupFailedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.DR_DRILL_STARTED,
        payload_schema=DrDrillStartedPayload,
        consumers=('ui', 'logging'),
        is_committed=False,
    ),
    _services_def(
        event_name=EventNames.DR_DRILL_COMPLETED,
        payload_schema=DrDrillCompletedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.DR_DRILL_FAILED,
        payload_schema=DrDrillFailedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.DELETIONS_PURGED,
        payload_schema=DeletionsPurgedPayload,
        consumers=('ui', 'logging'),
    ),
    _services_def(
        event_name=EventNames.MIDNIGHT_RESET_REQUESTED,
        payload_schema=MidnightResetRequestedPayload,
        consumers=('ui', 'logging'),
    ),
)


def register_services_events(registry: EventRegistry) -> None:
    """Register Services-owned events with the Cross-Cutting registry.

    Called by Lifecycle (Phase 9) composition root after constructing
    the Cross-Cutting ``EventRegistry``. Mirrors
    ``configuration.provider.register_configuration_events``.
    """
    register_layer_events(registry, SERVICES_EVENT_DEFINITIONS)


__all__ = [
    'SERVICES_EVENT_DEFINITIONS',
    'register_services_events',
]
