"""Service error code + envelope (Phase 6 Step 1).

Per Services & Jobs Implementation Blueprint §28 Step 1 + Architecture §2.

Service errors carry a stable enum code (i18n-key compatible) + human-readable
message + optional structured ``details`` mapping. Service-layer errors are
DISTINCT from BL ``DomainValidationError`` (BL is pure-deterministic; service
errors are operational / boundary / orchestration concerns).
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from enum import StrEnum
from typing import Any


class ServiceErrorCode(StrEnum):
    """Stable enum codes for Service-layer errors.

    Per Services & Jobs Architecture §2 (envelope types) + cross-cutting
    i18n-stability rule (codes are stable across versions; messages are not).

    Codes are grouped by concern:

    - ``CASE_*`` — CaseApplicationService boundary errors.
    - ``IMPORT_*`` — ImportApplicationService pipeline errors.
    - ``NOTIFICATION_*`` — NotificationCycleService + NotificationDispatcher.
    - ``JOB_*`` — JobRegistry / SchedulerPort lifecycle errors.
    - ``MAINTENANCE_*`` — MaintenanceService backup / DR drill / purge.
    - ``UPLOAD_*`` — UploadStagingService (3-layer defense — TW-03).
    - ``EXPORT_*`` — ExportApplicationService.
    - ``FILE_*`` — FileService.
    - ``POLICY_*`` — PolicyProvider failures.
    - ``IDENTITY_*`` — IdentityContext resolution failures.
    - ``REPOSITORY_*`` — Phase 4 repository boundary failures.
    - ``EVENTING_*`` — EventPublisher failures.
    - ``RELIABILITY_*`` — RetryExecutor / Breaker failures.
    - ``GENERIC_*`` — fallback codes (use sparingly).
    """

    # Case
    CASE_NOT_FOUND = 'case.not_found'
    CASE_VALIDATION_FAILED = 'case.validation_failed'
    CASE_DUPLICATE = 'case.duplicate'
    CASE_PERSIST_FAILED = 'case.persist_failed'
    CASE_PROFILE_INACTIVE = 'case.profile_inactive'

    # Import
    IMPORT_FILE_UNREADABLE = 'import.file_unreadable'
    IMPORT_FORMAT_UNDETECTED = 'import.format_undetected'
    IMPORT_MAPPING_INCOMPLETE = 'import.mapping_incomplete'
    IMPORT_PARSE_FAILED = 'import.parse_failed'
    IMPORT_VALIDATION_FAILED = 'import.validation_failed'
    IMPORT_PERSIST_FAILED = 'import.persist_failed'
    IMPORT_CANCELLED = 'import.cancelled'
    IMPORT_F039_USER_CONFIRMATION_REQUIRED = 'import.f039_user_confirmation_required'

    # Notification
    NOTIFICATION_DISPATCH_FAILED = 'notification.dispatch_failed'
    NOTIFICATION_CYCLE_FAILED = 'notification.cycle_failed'
    NOTIFICATION_QUIET_HOURS_SUPPRESSED = 'notification.quiet_hours_suppressed'

    # Dead-Letter
    DEAD_LETTER_PERSIST_FAILED = 'dead_letter.persist_failed'
    DEAD_LETTER_REQUEUE_FAILED = 'dead_letter.requeue_failed'

    # Job
    JOB_NOT_FOUND = 'job.not_found'
    JOB_DUPLICATE_REGISTRATION = 'job.duplicate_registration'
    JOB_SCHEDULE_FAILED = 'job.schedule_failed'
    JOB_EXECUTION_FAILED = 'job.execution_failed'

    # Maintenance
    MAINTENANCE_BACKUP_FAILED = 'maintenance.backup_failed'
    MAINTENANCE_PURGE_FAILED = 'maintenance.purge_failed'
    MAINTENANCE_DR_DRILL_FAILED = 'maintenance.dr_drill_failed'

    # Upload Staging
    UPLOAD_STAGING_QUARANTINE_FAILED = 'upload_staging.quarantine_failed'
    UPLOAD_STAGING_PROMOTE_FAILED = 'upload_staging.promote_failed'
    UPLOAD_STAGING_HEARTBEAT_TIMEOUT = 'upload_staging.heartbeat_timeout'

    # Export
    EXPORT_FORMAT_UNSUPPORTED = 'export.format_unsupported'
    EXPORT_WRITE_FAILED = 'export.write_failed'
    EXPORT_QUERY_FAILED = 'export.query_failed'

    # File
    FILE_NOT_FOUND = 'file.not_found'
    FILE_UNREADABLE = 'file.unreadable'
    FILE_UNSAFE_PATH = 'file.unsafe_path'
    FILE_TOO_LARGE = 'file.too_large'

    # Policy
    POLICY_LOAD_FAILED = 'policy.load_failed'
    POLICY_VALIDATION_FAILED = 'policy.validation_failed'
    POLICY_GENERATION_MISMATCH = 'policy.generation_mismatch'

    # Identity
    IDENTITY_RESOLUTION_FAILED = 'identity.resolution_failed'
    IDENTITY_SCOPE_MISSING = 'identity.scope_missing'

    # Repository
    REPOSITORY_UNAVAILABLE = 'repository.unavailable'
    REPOSITORY_TRANSACTION_FAILED = 'repository.transaction_failed'
    REPOSITORY_INTEGRITY_VIOLATION = 'repository.integrity_violation'

    # Eventing
    EVENTING_PUBLISH_FAILED = 'eventing.publish_failed'

    # Reliability
    RELIABILITY_RETRY_EXHAUSTED = 'reliability.retry_exhausted'
    RELIABILITY_BREAKER_OPEN = 'reliability.breaker_open'
    RELIABILITY_TIMEOUT = 'reliability.timeout'

    # Generic
    GENERIC_INTERNAL_ERROR = 'generic.internal_error'
    GENERIC_INVARIANT_VIOLATED = 'generic.invariant_violated'
    GENERIC_OPERATION_CANCELLED = 'generic.operation_cancelled'


@_dc(frozen=True, slots=True)
class ServiceError:
    """Service-layer error envelope (frozen).

    Per Services & Jobs Architecture §2 + Phase 5 D-03 (frozen dataclass +
    slots representation framework).

    Attributes:
        code: Stable enum code (i18n-key compatible).
        message: Human-readable message (English; UI is responsible for i18n).
        details: Optional structured payload for diagnostics. Should NOT
            contain secrets or PII.
        correlation_id: Optional correlation id for cross-layer tracing.
    """

    code: ServiceErrorCode
    message: str
    details: dict[str, Any] = _dc_field(default_factory=dict)
    correlation_id: str | None = None


__all__ = [
    'ServiceError',
    'ServiceErrorCode',
]
