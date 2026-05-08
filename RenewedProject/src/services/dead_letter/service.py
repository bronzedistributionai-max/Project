"""``DeadLetterService`` — dead-letter orchestration (Phase 6 Step 10).

Per Services & Jobs Implementation Blueprint §11 + Architecture §7 +
BL Blueprint §14 + RCG-005 / F-023.

Domain-disposition orchestration. Distinct from Cross-Cutting
``RetryExecutor`` (which targets external resources) — this service
manages **the application's own** dead-letter queue (failed import rows,
failed notifications, etc.) per BL Blueprint §14.

Dispositions are decided by:

1. BL ``classify_dead_letter(...)`` (Phase 5) — given attempts +
   failure_reason + policy, returns a recommended disposition.
2. Operator action — requeue / discard / give_up.

The service:

- Persists new dead-letter entries (with payload redaction).
- Lists pending entries for the operator UI.
- Applies dispositions (requeue / discard / give_up) atomically.
- Publishes lifecycle events (``dead_letter.added``, ``dead_letter.disposed``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from services.dead_letter.models import (
    DeadLetterDispositionAction,
    DeadLetterEntry,
    DeadLetterStatus,
)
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
        ClockProvider,
        DeadLetterRepository,
        EventPublisher,
    )
    from services.identity import ServiceIdentityContext


class DeadLetterService:
    """Dead-letter orchestration.

    Constructor:

    - ``repository`` — Phase 4 dead-letter repository (Protocol).
    - ``clock`` — injected ``ClockProvider``.
    - ``event_publisher`` — injected ``EventPublisher``.
    """

    def __init__(
        self,
        *,
        repository: DeadLetterRepository,
        clock: ClockProvider,
        event_publisher: EventPublisher,
    ) -> None:
        self._repo = repository
        self._clock = clock
        self._events = event_publisher

    def add_entry(
        self,
        *,
        request_kind: str,
        payload: dict[str, Any],
        failure_reason: str,
        attempts: int,
        context: ServiceIdentityContext,
    ) -> ServiceResult[int]:
        """Persist a new dead-letter entry.

        Returns the new entry's ``dl_id`` on success.

        Per BL Blueprint §14: the caller has already classified the
        failure via ``classify_dead_letter(...)``; this service is
        purely orchestration / persistence.
        """
        try:
            dl_id = self._repo.insert(
                scope=context.scope,
                request_kind=request_kind,
                payload=payload,
                failure_reason=failure_reason,
                attempts=attempts,
                audit_ctx=context.audit_context,
            )
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.DEAD_LETTER_PERSIST_FAILED,
                    message=f'insert failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        # Best-effort event.
        try:
            self._events.publish(
                EventNames.DEAD_LETTER_ADDED,
                {
                    'dl_id': dl_id,
                    'scope': context.scope,
                    'request_kind': request_kind,
                    'failure_reason': failure_reason,
                    'attempts': attempts,
                },
                scope=context.scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=dl_id)

    def list_pending(
        self,
        context: ServiceIdentityContext,
        *,
        max_rows: int = 200,
    ) -> ServiceResult[tuple[DeadLetterEntry, ...]]:
        """List pending dead-letter entries for operator review."""
        try:
            rows = self._repo.list_pending(scope=context.scope, max_rows=max_rows)
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.REPOSITORY_UNAVAILABLE,
                    message=f'list_pending failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        entries = tuple(
            DeadLetterEntry(
                dl_id=int(row['dl_id']),
                scope=str(row.get('scope', context.scope)),
                request_kind=str(row.get('request_kind', '')),
                payload=dict(row.get('payload', {})),
                failure_reason=str(row.get('failure_reason', '')),
                attempts=int(row.get('attempts', 0)),
                status=DeadLetterStatus(row.get('status', 'pending')),
                created_at=row.get('created_at'),
                last_action_at=row.get('last_action_at'),
            )
            for row in rows
        )
        return ServiceSuccess(value=entries)

    def apply_disposition(
        self,
        dl_id: int,
        action: DeadLetterDispositionAction,
        context: ServiceIdentityContext,
    ) -> ServiceResult[bool]:
        """Apply an operator disposition (requeue / discard / give_up)."""
        try:
            ok = self._repo.update_disposition(
                dl_id,
                disposition='disposed'
                if action != DeadLetterDispositionAction.REQUEUE
                else 'requeued',
                action=action.value,
                audit_ctx=context.audit_context,
            )
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.DEAD_LETTER_REQUEUE_FAILED,
                    message=f'update_disposition failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )
        # Best-effort event.
        try:
            self._events.publish(
                EventNames.DEAD_LETTER_DISPOSED,
                {
                    'dl_id': dl_id,
                    'scope': context.scope,
                    'action': action.value,
                },
                scope=context.scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=ok)


__all__ = [
    'DeadLetterService',
]
