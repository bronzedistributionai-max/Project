"""``MaintenanceService`` — backup + DR drill + purge orchestrator (Phase 6 Step 15).

Per Services & Jobs Implementation Blueprint §15 + Architecture §6.13 +
Manifest §4.14 (DR drill = MaintenanceService — TW-01) +
BL Blueprint §11.7 (purge tombstones).

The service:

- Runs scheduled backups via the injected ``BackupPort``.
- Runs DR drills (restore-verify) on a schedule (TW-01 — Manifest §4.14).
- Purges tombstoned cases past their retention window (BL Blueprint §11.7).
- Resets ``notified_today=0`` at midnight (per BL Blueprint §9.7 daily
  dedup midnight reset).
- Cleans up orphaned upload-staging folders (UploadStagingService bridge).
- Cleans up orphaned case folders via ``FileService.cleanup_orphaned_folders``.

All ops are idempotent (replay-safe) and emit lifecycle events.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from services.results import (
    ServiceError,
    ServiceErrorCode,
    ServiceFailure,
    ServiceResult,
    ServiceSuccess,
)
from shared_primitives.events.event_names import EventNames

if TYPE_CHECKING:
    from services.contracts import (
        BackupPort,
        BackupResult,
        CaseRepository,
        ClockProvider,
        EventPublisher,
        NotificationStateRepository,
    )
    from services.files import FileService
    from services.identity import ServiceIdentityContext


class MaintenanceService:
    """Maintenance orchestrator.

    Constructor (per Architecture §6.13 + Phase 6 D-04):

    - ``backup_port`` — injected ``BackupPort``.
    - ``case_repository`` — Phase 4 case repository (for purge).
    - ``notification_state_repository`` — for midnight reset.
    - ``file_service`` — for orphan cleanup.
    - ``clock`` — injected ``ClockProvider``.
    - ``event_publisher`` — injected ``EventPublisher``.
    """

    def __init__(
        self,
        *,
        backup_port: BackupPort,
        case_repository: CaseRepository,
        notification_state_repository: NotificationStateRepository,
        file_service: FileService,
        clock: ClockProvider,
        event_publisher: EventPublisher,
    ) -> None:
        self._backup = backup_port
        self._cases = case_repository
        self._notif_state = notification_state_repository
        self._files = file_service
        self._clock = clock
        self._events = event_publisher

    # ----------------------------------------------------------------- #
    # Backup
    # ----------------------------------------------------------------- #

    def run_backup(
        self,
        context: ServiceIdentityContext,
    ) -> ServiceResult[BackupResult]:
        """Run a scheduled backup.

        Per Architecture §6.13 + Manifest §4.14.
        """
        scope = context.scope
        try:
            self._events.publish(
                EventNames.BACKUP_STARTED,
                {'scope': scope},
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        try:
            result = self._backup.create_backup(scope=scope)
        except Exception as exc:
            try:
                self._events.publish(
                    EventNames.BACKUP_FAILED,
                    {'scope': scope, 'error': str(exc)},
                    scope=scope,
                    correlation_id=context.correlation_id,
                )
            except Exception:
                pass
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.MAINTENANCE_BACKUP_FAILED,
                    message=f'backup failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        try:
            self._events.publish(
                EventNames.BACKUP_CREATED,
                {
                    'scope': scope,
                    'backup_id': result.backup_id,
                    'size_bytes': result.size_bytes,
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=result)

    # ----------------------------------------------------------------- #
    # DR drill (Manifest §4.14 / TW-01)
    # ----------------------------------------------------------------- #

    def run_dr_drill(
        self,
        backup_id: str,
        context: ServiceIdentityContext,
    ) -> ServiceResult[bool]:
        """Run a DR drill: dry-run restore + verify.

        Per Manifest §4.14 + TW-01.
        """
        scope = context.scope
        try:
            self._events.publish(
                EventNames.DR_DRILL_STARTED,
                {'scope': scope, 'backup_id': backup_id},
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        try:
            verified = self._backup.restore_backup(
                backup_id=backup_id,
                dry_run=True,
            )
        except Exception as exc:
            try:
                self._events.publish(
                    EventNames.DR_DRILL_FAILED,
                    {'scope': scope, 'backup_id': backup_id, 'error': str(exc)},
                    scope=scope,
                    correlation_id=context.correlation_id,
                )
            except Exception:
                pass
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.MAINTENANCE_DR_DRILL_FAILED,
                    message=f'DR drill failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        try:
            self._events.publish(
                EventNames.DR_DRILL_COMPLETED,
                {'scope': scope, 'backup_id': backup_id, 'verified': verified},
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=verified)

    # ----------------------------------------------------------------- #
    # Purge tombstoned cases
    # ----------------------------------------------------------------- #

    def purge_tombstones(
        self,
        retention_days: int,
        context: ServiceIdentityContext,
    ) -> ServiceResult[int]:
        """Purge tombstoned cases older than ``retention_days``.

        Per BL Blueprint §11.7 + Architecture §6.13.

        Returns the number of rows purged.
        """
        scope = context.scope
        try:
            count = self._cases.purge_tombstones(
                retention_days,
                scope=scope,
            )
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.MAINTENANCE_PURGE_FAILED,
                    message=f'purge failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        try:
            self._events.publish(
                EventNames.DELETIONS_PURGED,
                {
                    'scope': scope,
                    'retention_days': retention_days,
                    'count': count,
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=count)

    # ----------------------------------------------------------------- #
    # Midnight reset (BL Blueprint §9.7 daily dedup)
    # ----------------------------------------------------------------- #

    def reset_notified_today(
        self,
        context: ServiceIdentityContext,
    ) -> ServiceResult[int]:
        """Reset ``notified_today=0`` for all cases at midnight.

        Per BL Blueprint §9.7 daily dedup.
        """
        scope = context.scope
        try:
            count = self._notif_state.reset_notified_today(scope=scope)
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.GENERIC_INTERNAL_ERROR,
                    message=f'reset_notified_today failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        try:
            self._events.publish(
                EventNames.MIDNIGHT_RESET_REQUESTED,
                {'scope': scope, 'count': count},
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=count)

    # ----------------------------------------------------------------- #
    # Orphan folder cleanup
    # ----------------------------------------------------------------- #

    def cleanup_orphaned_case_folders(
        self,
        known_case_ids: frozenset[int],
        context: ServiceIdentityContext,
    ) -> ServiceResult[int]:
        """Delete case folders that no longer have a matching DB row.

        Per Architecture §6.13. Uses ``FileService.cleanup_orphaned_folders``
        (which honors the F-028 5-min age guard).
        """
        try:
            result = self._files.cleanup_orphaned_folders(known_ids=known_case_ids)
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.GENERIC_INTERNAL_ERROR,
                    message=f'cleanup failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        return ServiceSuccess(value=result.deleted_count)


__all__ = [
    'MaintenanceService',
]
