"""Services & Jobs eventing sub-package (Phase 6 D-09).

Per Phase 6 ``02_decisions_log.md`` D-05 (Services use ``EventNames.X`` +
injected ``EventPublisher``) + D-09 (register every Phase 6 event in the
canonical ``EventNames`` registry — resolves reviewer feedback).

Modules:

- ``payloads`` — frozen dataclass payload schemas for every Services event.
- ``registration`` — ``SERVICES_EVENT_DEFINITIONS`` tuple +
  ``register_services_events()`` helper for Phase 9 Lifecycle.
"""

from __future__ import annotations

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
from services.eventing.registration import (
    SERVICES_EVENT_DEFINITIONS,
    register_services_events,
)

__all__ = [
    'SERVICES_EVENT_DEFINITIONS',
    'BackupCreatedPayload',
    'BackupFailedPayload',
    'BackupStartedPayload',
    'CasesAddedPayload',
    'CasesRestoredPayload',
    'CasesSoftDeletedPayload',
    'CasesUpdatedPayload',
    'DeadLetterAddedPayload',
    'DeadLetterDisposedPayload',
    'DeletionsPurgedPayload',
    'DrDrillCompletedPayload',
    'DrDrillFailedPayload',
    'DrDrillStartedPayload',
    'ExportCompletedPayload',
    'ExportFailedPayload',
    'ExportStartedPayload',
    'ImportCancelledPayload',
    'ImportCompletedPayload',
    'ImportFailedPayload',
    'ImportStartedPayload',
    'MidnightResetRequestedPayload',
    'NotificationCycleCompletedPayload',
    'NotificationCycleStartedPayload',
    'NotificationDispatchCompletedPayload',
    'NotificationSuppressedPayload',
    'register_services_events',
]
