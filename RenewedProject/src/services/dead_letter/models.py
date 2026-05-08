"""Dead-letter boundary types (Phase 6 Step 10).

Per Services & Jobs Implementation Blueprint §11 + Architecture §7
+ BL Blueprint §14 + RCG-005 / F-023 (DeadLetterDisposition naming).
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from datetime import datetime
from enum import StrEnum
from typing import Any


class DeadLetterStatus(StrEnum):
    """Status of a dead-letter entry."""

    PENDING = 'pending'
    REQUEUED = 'requeued'
    DISPOSED = 'disposed'


class DeadLetterDispositionAction(StrEnum):
    """Operator action on a dead-letter entry.

    Per BL Blueprint §14.5 + RCG-005 / F-023. **Domain disposition** —
    distinct from Cross-Cutting ``RetryPolicy`` actions.
    """

    REQUEUE = 'requeue'
    DISCARD = 'discard'
    GIVE_UP = 'give_up'


@_dc(frozen=True, slots=True)
class DeadLetterEntry:
    """Boundary type returned across the service surface.

    Attributes:
        dl_id: Stable identifier from the database.
        scope: Owning scope.
        request_kind: Stable producer kind (e.g. ``'import.row'`` /
            ``'notification.dispatch'``).
        payload: Original payload (subject to size limit; service should
            redact secrets before persistence).
        failure_reason: BL-classified reason (per BL Blueprint §14.4
            ``FailureReason`` enum value).
        attempts: Cumulative retry attempts before becoming dead-letter.
        status: Current status.
        disposition_action: Operator action when disposed.
        created_at: Creation timestamp.
        last_action_at: Last operator action timestamp.
    """

    dl_id: int
    scope: str
    request_kind: str
    payload: dict[str, Any] = _dc_field(default_factory=dict)
    failure_reason: str = ''
    attempts: int = 0
    status: DeadLetterStatus = DeadLetterStatus.PENDING
    disposition_action: DeadLetterDispositionAction | None = None
    created_at: datetime | None = None
    last_action_at: datetime | None = None


__all__ = [
    'DeadLetterDispositionAction',
    'DeadLetterEntry',
    'DeadLetterStatus',
]
