"""Frozen dataclass payload schemas for every Services event (Phase 6 D-09).

Per Phase 6 ``02_decisions_log.md`` D-05 + D-09 + Phase 5 D-03
(frozen dataclass + slots representation framework).

Each payload mirrors the data passed to ``EventPublisher.publish(...)``
in the corresponding Application Service. Phase 9 Lifecycle uses these
schemas to validate published payloads structurally.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc

# ---------------------------------------------------------------------- #
# Cases (CaseApplicationService)
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class CasesAddedPayload:
    """Payload for ``EventNames.CASES_ADDED``."""

    case_id: int
    scope: str
    version: int


@_dc(frozen=True, slots=True)
class CasesUpdatedPayload:
    """Payload for ``EventNames.CASES_UPDATED``."""

    case_id: int
    scope: str
    version: int


@_dc(frozen=True, slots=True)
class CasesSoftDeletedPayload:
    """Payload for ``EventNames.CASES_SOFT_DELETED``."""

    case_id: int
    scope: str


@_dc(frozen=True, slots=True)
class CasesRestoredPayload:
    """Payload for ``EventNames.CASES_RESTORED``."""

    case_id: int
    scope: str


# ---------------------------------------------------------------------- #
# Import (ImportApplicationService)
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class ImportStartedPayload:
    """Payload for ``EventNames.IMPORT_STARTED``."""

    run_id: str
    scope: str
    total_rows: int


@_dc(frozen=True, slots=True)
class ImportCompletedPayload:
    """Payload for ``EventNames.IMPORT_COMPLETED``."""

    run_id: str
    scope: str
    attempted: int
    committed: int
    skipped: int
    failed: int


@_dc(frozen=True, slots=True)
class ImportFailedPayload:
    """Payload for ``EventNames.IMPORT_FAILED``."""

    run_id: str
    scope: str
    error: str


@_dc(frozen=True, slots=True)
class ImportCancelledPayload:
    """Payload for ``EventNames.IMPORT_CANCELLED``."""

    run_id: str
    scope: str
    attempted: int
    committed: int


# ---------------------------------------------------------------------- #
# Export (ExportApplicationService)
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class ExportStartedPayload:
    """Payload for ``EventNames.EXPORT_STARTED``."""

    scope: str
    format: str
    target: str


@_dc(frozen=True, slots=True)
class ExportCompletedPayload:
    """Payload for ``EventNames.EXPORT_COMPLETED``."""

    scope: str
    format: str
    row_count: int
    bytes_written: int


@_dc(frozen=True, slots=True)
class ExportFailedPayload:
    """Payload for ``EventNames.EXPORT_FAILED``."""

    scope: str
    message: str


# ---------------------------------------------------------------------- #
# Notifications (NotificationCycleService)
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class NotificationCycleStartedPayload:
    """Payload for ``EventNames.NOTIFICATION_CYCLE_STARTED``."""

    cycle_id: str
    scope: str


@_dc(frozen=True, slots=True)
class NotificationCycleCompletedPayload:
    """Payload for ``EventNames.NOTIFICATION_CYCLE_COMPLETED``."""

    cycle_id: str
    scope: str
    cases_evaluated: int
    cases_dispatched: int
    cases_suppressed: int
    cases_failed: int


@_dc(frozen=True, slots=True)
class NotificationDispatchCompletedPayload:
    """Payload for ``EventNames.NOTIFICATION_DISPATCH_COMPLETED``."""

    cycle_id: str
    case_id: int
    severity: str


@_dc(frozen=True, slots=True)
class NotificationSuppressedPayload:
    """Payload for ``EventNames.NOTIFICATION_SUPPRESSED``."""

    cycle_id: str
    case_id: int
    reason: str | None


# ---------------------------------------------------------------------- #
# Dead-letter (DeadLetterService)
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class DeadLetterAddedPayload:
    """Payload for ``EventNames.DEAD_LETTER_ADDED``."""

    dl_id: int
    scope: str
    request_kind: str
    failure_reason: str
    attempts: int


@_dc(frozen=True, slots=True)
class DeadLetterDisposedPayload:
    """Payload for ``EventNames.DEAD_LETTER_DISPOSED``."""

    dl_id: int
    scope: str
    action: str  # 'requeue' / 'discard' / 'give_up'


# ---------------------------------------------------------------------- #
# Maintenance / backup / DR (MaintenanceService)
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class BackupStartedPayload:
    """Payload for ``EventNames.BACKUP_STARTED``."""

    scope: str


@_dc(frozen=True, slots=True)
class BackupCreatedPayload:
    """Payload for ``EventNames.BACKUP_CREATED``."""

    scope: str
    backup_id: str
    size_bytes: int


@_dc(frozen=True, slots=True)
class BackupFailedPayload:
    """Payload for ``EventNames.BACKUP_FAILED``."""

    scope: str
    error: str


@_dc(frozen=True, slots=True)
class DrDrillStartedPayload:
    """Payload for ``EventNames.DR_DRILL_STARTED``."""

    scope: str
    backup_id: str


@_dc(frozen=True, slots=True)
class DrDrillCompletedPayload:
    """Payload for ``EventNames.DR_DRILL_COMPLETED``."""

    scope: str
    backup_id: str
    verified: bool


@_dc(frozen=True, slots=True)
class DrDrillFailedPayload:
    """Payload for ``EventNames.DR_DRILL_FAILED``."""

    scope: str
    backup_id: str
    error: str


@_dc(frozen=True, slots=True)
class DeletionsPurgedPayload:
    """Payload for ``EventNames.DELETIONS_PURGED``."""

    scope: str
    retention_days: int
    count: int


@_dc(frozen=True, slots=True)
class MidnightResetRequestedPayload:
    """Payload for ``EventNames.MIDNIGHT_RESET_REQUESTED``."""

    scope: str
    count: int


__all__ = [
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
]
