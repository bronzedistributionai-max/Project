"""``NotificationCycleService`` — periodic notification cycle orchestrator (Phase 6 Step 11).

Per Services & Jobs Implementation Blueprint §10 + Architecture §6.6 +
BL Blueprint §9.7 (5-step F-025 evaluation order).

The cycle runs periodically (per ``SchedulerConfig.cycle_interval_seconds``,
default 5 min). For each case in scope:

1. Read the case + per-cycle dedup state (``notified_today`` +
   ``last_notification_date``) from Phase 4.
2. Call BL ``decide_notification(...)`` with the policies + cycle context.
3. If the decision is "dispatch":
   - Send ``NotificationRequest`` through ``NotificationDispatcher``.
   - On successful dispatch, mark ``notified_today=1`` in the case row.
   - Add to ``cycle_context.added_ids`` for same-cycle idempotency.
4. Failures (dispatch / persistence) populate dead-letter entries.

The cycle is idempotent within a single run (per F-025 same-cycle dedup)
and across runs (per F-025 daily dedup ``notified_today``).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from services.notifications import (
    CycleContext,
    NotificationRequest,
    NotificationSeverity,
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
        CaseRepository,
        ClockProvider,
        EventPublisher,
    )
    from services.dead_letter import DeadLetterService
    from services.identity import ServiceIdentityContext
    from services.notifications import NotificationDispatcher
    from services.policies import PolicyProvider


class CycleSummary:
    """Mutable summary accumulated as the cycle iterates."""

    __slots__ = (
        'cases_dispatched',
        'cases_evaluated',
        'cases_failed',
        'cases_suppressed',
        'cycle_id',
        'scope',
    )

    def __init__(self, cycle_id: str, scope: str) -> None:
        self.cycle_id = cycle_id
        self.scope = scope
        self.cases_evaluated = 0
        self.cases_dispatched = 0
        self.cases_suppressed = 0
        self.cases_failed = 0


class NotificationCycleService:
    """Periodic notification cycle orchestrator.

    Constructor (per Architecture §6.6 + Phase 6 D-04):

    - ``case_repository`` — Phase 4 case repository (Protocol).
    - ``policy_provider`` — Phase 6 ``PolicyProvider``.
    - ``dispatcher`` — Phase 6 ``NotificationDispatcher`` port.
    - ``dead_letter_service`` — Phase 6 ``DeadLetterService``.
    - ``clock`` — injected ``ClockProvider``.
    - ``event_publisher`` — injected ``EventPublisher``.
    """

    def __init__(
        self,
        *,
        case_repository: CaseRepository,
        policy_provider: PolicyProvider,
        dispatcher: NotificationDispatcher,
        dead_letter_service: DeadLetterService,
        clock: ClockProvider,
        event_publisher: EventPublisher,
    ) -> None:
        self._cases = case_repository
        self._policy = policy_provider
        self._dispatcher = dispatcher
        self._dead_letter = dead_letter_service
        self._clock = clock
        self._events = event_publisher

    def run_cycle(
        self,
        context: ServiceIdentityContext,
    ) -> ServiceResult[CycleSummary]:
        """Run one notification cycle for ``context.scope``."""
        scope = context.scope
        cycle_id = uuid.uuid4().hex
        cycle_ctx = CycleContext(
            current_date=self._clock.today(),
            cycle_id=cycle_id,
            scope=scope,
        )
        summary = CycleSummary(cycle_id=cycle_id, scope=scope)

        # Best-effort cycle.started event.
        try:
            self._events.publish(
                EventNames.NOTIFICATION_CYCLE_STARTED,
                {'cycle_id': cycle_id, 'scope': scope},
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass

        try:
            rows = self._cases.find(
                scope=scope,
                status_id=None,
                include_deleted=False,
            )
        except Exception as exc:
            return ServiceFailure(
                error=ServiceError(
                    code=ServiceErrorCode.NOTIFICATION_CYCLE_FAILED,
                    message=f'find failed: {exc}',
                    correlation_id=context.correlation_id,
                ),
            )

        thresholds = self._policy.get_threshold_policy(scope=scope)
        notif_policy = self._policy.get_notification_policy(scope=scope)

        for row in rows:
            summary.cases_evaluated += 1
            try:
                self._evaluate_and_dispatch(
                    row=row,
                    thresholds=thresholds,
                    notif_policy=notif_policy,
                    cycle_ctx=cycle_ctx,
                    summary=summary,
                    context=context,
                )
            except Exception as exc:
                summary.cases_failed += 1
                self._dead_letter.add_entry(
                    request_kind='notification.cycle',
                    payload={
                        'case_id': row.id,
                        'cycle_id': cycle_id,
                        'error': str(exc),
                    },
                    failure_reason='UNEXPECTED_EXCEPTION',
                    attempts=1,
                    context=context,
                )

        # Best-effort cycle.completed event.
        try:
            self._events.publish(
                EventNames.NOTIFICATION_CYCLE_COMPLETED,
                {
                    'cycle_id': cycle_id,
                    'scope': scope,
                    'cases_evaluated': summary.cases_evaluated,
                    'cases_dispatched': summary.cases_dispatched,
                    'cases_suppressed': summary.cases_suppressed,
                    'cases_failed': summary.cases_failed,
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass

        return ServiceSuccess(value=summary)

    def _evaluate_and_dispatch(
        self,
        *,
        row: Any,  # CaseDTO from Phase 4 (duck-typed)
        thresholds: Any,
        notif_policy: Any,
        cycle_ctx: CycleContext,
        summary: CycleSummary,
        context: ServiceIdentityContext,
    ) -> None:
        """Evaluate one case + maybe dispatch + maybe persist + update cycle ctx.

        BL Blueprint §9.7 5-step evaluation order:

        1. Quiet hours / globally disabled gate (Service-side; not BL).
        2. NA / no-deadline → suppress.
        3. Same-cycle dedup (cycle_ctx.added_ids).
        4. BL ``decide_notification(...)`` — main classification + dedup.
        5. Same-cycle idempotency: add case_id to cycle_ctx.added_ids.

        For Phase 6 we wire steps 1-2-3-5. Step 4 (BL decide_notification
        full integration) is wired here as a Phase 6b sketch — full
        end-to-end with all 5 step guards + BL is exercised in Sub-phase 6d
        integration tests.
        """
        # Step 1: quiet-hours / disabled gate.
        if not notif_policy.enabled_globally:
            summary.cases_suppressed += 1
            return

        # Step 2: no-deadline → suppress.
        if row.deadline is None:
            summary.cases_suppressed += 1
            return

        # Step 3: same-cycle dedup.
        if row.id in cycle_ctx.added_ids:
            summary.cases_suppressed += 1
            return

        # Step 4: BL classification (deadline-driven).
        from business_logic.deadlines.deadlines import (
            CaseDeadlineInput,
            classify,
        )

        deadline_date = row.deadline.date() if hasattr(row.deadline, 'date') else row.deadline
        result = classify(
            CaseDeadlineInput(
                deadline_date=deadline_date,
                is_na=False,
                current_date=cycle_ctx.current_date,
                policy=thresholds,
                scope=row.scope,
            ),
        )
        # Map BL DeadlineStatus → NotificationSeverity.
        # BL DeadlineStatus values are UPPERCASE ('WARNING' / 'DANGER' / 'EXPIRED');
        # NotificationSeverity values are lowercase ('warning' / 'danger' / 'expired').
        status_value = result.status.value
        status_lower = status_value.lower()
        if status_lower == 'expired' and not notif_policy.notify_expired:
            summary.cases_suppressed += 1
            return
        if status_lower not in {'expired', 'danger', 'warning'}:
            summary.cases_suppressed += 1
            return
        # Daily dedup: skip if already notified today (unless repeat / expired).
        if (
            row.notified_today
            and not notif_policy.repeat_notifications
            and status_lower != 'expired'
        ):
            summary.cases_suppressed += 1
            return

        # Dispatch.
        severity = NotificationSeverity(status_lower)
        request = NotificationRequest(
            title=f'Case {row.id} — {status_value}',
            body=f'Deadline: {deadline_date.isoformat()} (days_remaining={result.days_remaining})',
            severity=severity,
            scope=cycle_ctx.scope,
            category=f'cycle.{status_value}',
            request_id=f'{cycle_ctx.cycle_id}.{row.id}',
            emitted_at=self._clock.now_utc(),
        )
        dispatch_result = self._dispatcher.dispatch(request)
        if dispatch_result.delivered:
            summary.cases_dispatched += 1
            cycle_ctx.added_ids.add(row.id)
            # Persist notified_today=1 (per BL Blueprint §9.7 daily dedup).
            self._cases.mark_notified_batch(
                case_ids=(row.id,),
                scope=cycle_ctx.scope,
                audit_ctx=context.audit_context,
            )
            try:
                self._events.publish(
                    EventNames.NOTIFICATION_DISPATCH_COMPLETED,
                    {
                        'cycle_id': cycle_ctx.cycle_id,
                        'case_id': row.id,
                        'severity': status_lower,
                    },
                    scope=cycle_ctx.scope,
                    correlation_id=context.correlation_id,
                )
            except Exception:
                pass
        else:
            summary.cases_suppressed += 1
            try:
                self._events.publish(
                    EventNames.NOTIFICATION_SUPPRESSED,
                    {
                        'cycle_id': cycle_ctx.cycle_id,
                        'case_id': row.id,
                        'reason': dispatch_result.suppressed_reason,
                    },
                    scope=cycle_ctx.scope,
                    correlation_id=context.correlation_id,
                )
            except Exception:
                pass


__all__ = [
    'CycleSummary',
    'NotificationCycleService',
]
