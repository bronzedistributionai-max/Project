"""Step 12 — ``ServicesConfigProvider`` Protocol.

Per Configuration Blueprint §13.

Phase 6 (Services & Jobs) consumes via injection per service init.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from configuration.models.services_config import (
    BackupConfig,
    ImportConfig,
    NotificationConfig,
    SchedulerConfig,
    ServicesConfig,
)


@runtime_checkable
class ServicesConfigProvider(Protocol):
    """Per-service typed config exposure.

    Source: Configuration Blueprint §13.1.

    Phase 6 Services receive specific config types via injection at Service
    init — never direct ``app_config.get(...)`` per Blueprint §13.5-§13.7.
    """

    def get_services_config(self) -> ServicesConfig:
        """Return the aggregate ``ServicesConfig`` view."""
        ...

    def get_import_config(self) -> ImportConfig:
        """Return ``ImportApplicationService`` typed config."""
        ...

    def get_backup_config(self) -> BackupConfig:
        """Return ``MaintenanceService`` backup typed config."""
        ...

    def get_scheduler_config(self) -> SchedulerConfig:
        """Return scheduler typed config."""
        ...

    def get_notification_config(self) -> NotificationConfig:
        """Return notification dispatch typed config."""
        ...
