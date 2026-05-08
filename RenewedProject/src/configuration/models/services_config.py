"""Per-service configuration models consumed by Services & Jobs Phase 6.

Per Configuration Blueprint §13.1 + Phase 6 ``02_decisions_log.md`` D-07
(Q-PH6-01 resolution = Option-a (split)). ``NotificationConfig`` is now
a **transitional aggregate** — it composes ``ThresholdPolicy`` +
``NotificationPolicy`` and exposes the legacy fields for backwards
compatibility (Phase 2 closure preserved). Phase 9 (Lifecycle) may
retire ``NotificationConfig`` once nothing references it.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from configuration.models.notification_policy import NotificationPolicy
from configuration.models.threshold_policy import ThresholdPolicy


class ImportConfig(BaseModel):
    """Configuration for ImportApplicationService."""

    model_config = ConfigDict(frozen=True, strict=True)

    batch_size: int = Field(default=500, ge=1, le=100_000)
    format_detection_threshold: float = Field(default=0.6, ge=0.0, le=1.0)


class BackupConfig(BaseModel):
    """Configuration for MaintenanceService backup jobs."""

    model_config = ConfigDict(frozen=True, strict=True)

    retention_count: int = Field(default=30, ge=1, le=10_000)
    secondary_path: str | None = Field(
        default=None,
        description='Optional secondary backup path (e.g. SMB share for off-site).',
    )
    schedule_cron: str = Field(
        default='0 2 * * *',
        description='Cron expression for backup schedule (default: daily at 02:00).',
    )


class SchedulerConfig(BaseModel):
    """Configuration for the periodic scheduler (APScheduler)."""

    model_config = ConfigDict(frozen=True, strict=True)

    cycle_interval_seconds: int = Field(default=300, ge=1, le=86_400)
    """Notification cycle interval (default: 5 minutes)."""
    job_shutdown_timeout_seconds: int = Field(default=10, ge=1, le=600)
    """Graceful shutdown drain timeout (per Phase 1 ``JOB_SHUTDOWN_TIMEOUT``)."""


class NotificationConfig(BaseModel):
    """Transitional aggregate for notification dispatch settings.

    Per Phase 6 ``02_decisions_log.md`` D-07 (Q-PH6-01 resolution = Option-a (split)):
    canonical typed views are ``ThresholdPolicy`` + ``NotificationPolicy``.
    This aggregate retains the legacy field surface (Phase 2 backwards
    compat) and provides factory methods to construct the canonical typed
    views consumed by BL.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    enabled_globally: bool = Field(default=True)
    quiet_hours_start: str = Field(
        default='22:00',
        description='Quiet-hours start (HH:MM 24h).',
    )
    quiet_hours_end: str = Field(
        default='07:00',
        description='Quiet-hours end (HH:MM 24h).',
    )
    alert_threshold_days: int = Field(
        default=30, ge=1, le=365, description='Days before deadline to alert.'
    )
    danger_threshold_days: int = Field(
        default=7, ge=1, le=30, description='Days before deadline to mark danger.'
    )
    notify_expired: bool = Field(
        default=False,
        description=(
            'When True, EXPIRED cases are notified unlimited per BL Blueprint '
            '§9.7 / RCG-006 / F-025. Phase 6 prerequisite (per '
            '``new_findings/03_*.md``).'
        ),
    )
    repeat_notifications: bool = Field(
        default=False,
        description=(
            'When True, DANGER / WARNING cases re-notify even when '
            '``notified_today=True`` per BL Blueprint §9.9. Phase 6 '
            'prerequisite (per ``new_findings/03_*.md``).'
        ),
    )
    generation: int = Field(
        default=0,
        ge=0,
        description=(
            'Cache generation counter for stale-detection per Configuration '
            'Blueprint §16. Phase 6 prerequisite.'
        ),
    )

    def to_threshold_policy(self) -> ThresholdPolicy:
        """Construct the canonical ``ThresholdPolicy`` typed view.

        Per Phase 6 D-07 (Q-PH6-01 resolution). Used by
        ``SettingsAwarePolicyProvider`` to bridge legacy aggregate →
        typed-policy view consumed by BL.
        """
        return ThresholdPolicy(
            alert_threshold_days=self.alert_threshold_days,
            danger_threshold_days=self.danger_threshold_days,
            generation=self.generation,
        )

    def to_notification_policy(self) -> NotificationPolicy:
        """Construct the canonical ``NotificationPolicy`` typed view.

        Per Phase 6 D-07 (Q-PH6-01 resolution).
        """
        return NotificationPolicy(
            notify_expired=self.notify_expired,
            repeat_notifications=self.repeat_notifications,
            enabled_globally=self.enabled_globally,
            quiet_hours_start=self.quiet_hours_start,
            quiet_hours_end=self.quiet_hours_end,
            generation=self.generation,
        )


class ServicesConfig(BaseModel):
    """Aggregate Services & Jobs config."""

    model_config = ConfigDict(frozen=True, strict=True)

    import_config: ImportConfig = Field(default_factory=ImportConfig)
    backup_config: BackupConfig = Field(default_factory=BackupConfig)
    scheduler_config: SchedulerConfig = Field(default_factory=SchedulerConfig)
    notification_config: NotificationConfig = Field(default_factory=NotificationConfig)
