"""Notification request boundary types (Phase 6 Step 9).

Per Services & Jobs Implementation Blueprint §9 +
Architecture §6.5 (NotificationDispatcher port + UI adapter contract).
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from datetime import datetime
from enum import StrEnum


class NotificationSeverity(StrEnum):
    """Severity for notification dispatch.

    Mirrors BL ``DeadlineStatus`` semantics for cycle dispatch + adds
    domain-event severities.
    """

    INFO = 'info'
    WARNING = 'warning'
    DANGER = 'danger'
    EXPIRED = 'expired'
    ERROR = 'error'


@_dc(frozen=True, slots=True)
class NotificationRequest:
    """Generic notification request.

    Sent through ``NotificationDispatcher.dispatch(...)``. The dispatcher
    decides whether to surface as toast / system tray / sound / etc. based
    on severity + user preferences.

    Attributes:
        title: Short title.
        body: Longer body text.
        severity: ``NotificationSeverity`` enum.
        scope: Owning scope.
        category: Free-form category (``'cycle.danger'`` /
            ``'maintenance.backup'`` / etc.) for dispatcher routing.
        request_id: Stable id for dedup at dispatch boundary.
        emitted_at: Emission timestamp (caller-supplied — Phase 9 wires
            ClockProvider).
        details: Optional structured payload (no secrets).
    """

    title: str
    body: str
    severity: NotificationSeverity
    scope: str
    category: str
    request_id: str
    emitted_at: datetime
    details: dict[str, object] = _dc_field(default_factory=dict)


@_dc(frozen=True, slots=True)
class ToastRequest:
    """Toast-specific request (UI tray balloon).

    Subset of ``NotificationRequest`` carrying only what the tray adapter
    needs.

    Attributes:
        title: Balloon title.
        body: Balloon body.
        severity: ``NotificationSeverity`` enum.
        timeout_seconds: Auto-dismiss timeout (0 = sticky).
    """

    title: str
    body: str
    severity: NotificationSeverity
    timeout_seconds: int = 5


@_dc(frozen=True, slots=True)
class DispatchResult:
    """Result of a single dispatch.

    Attributes:
        request_id: Echoed for correlation.
        delivered: True if the dispatcher accepted + delivered.
        suppressed_reason: Stable reason code if suppressed (e.g.
            ``'quiet_hours'`` / ``'dedup_today'`` / ``'globally_disabled'``).
    """

    request_id: str
    delivered: bool
    suppressed_reason: str | None = None


__all__ = [
    'DispatchResult',
    'NotificationRequest',
    'NotificationSeverity',
    'ToastRequest',
]
