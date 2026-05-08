"""``ImportApplicationService`` — import pipeline orchestrator (Phase 6 Step 8).

Per Services & Jobs Implementation Blueprint §8 + Architecture §6.7 +
BL Blueprint §10 + Phase 5 D-09 (F-039 UX policy = Option A — user
confirms; BL emits typed warning).

Multi-stage import pipeline:

- **Stage 1 (analysis)**: parse + per-column statistics + F-039 detection.
  Returns an ``ImportPlan`` with detected suspicious columns. Caller (UI)
  surfaces F-039 warnings + collects user confirmations.
- **Stage 2 (execution)**: with the user-confirmed plan, parse rows +
  validate via BL + persist via Repository + audit + event.

For Phase 6 Step 8 we wire the orchestration skeleton. Full feature parity
(file format detection, parser_service, mapping_service) lands in later
focused work; the architectural contract + Protocol bridge is already
correct here.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from services.import_pipeline import (
    ImportPlan,
    ImportRunResult,
    ParsedRow,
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
    from services.policies import PolicyProvider
    from services.workers import (
        CancellationToken,
        ProgressReporter,
    )


class ImportApplicationService:
    """Import pipeline orchestrator.

    Constructor (per Architecture §6.7 + Phase 6 D-04):

    - ``case_repository`` — Phase 4 case repository.
    - ``policy_provider`` — Phase 6 ``PolicyProvider``.
    - ``dead_letter_service`` — Phase 6 ``DeadLetterService``.
    - ``clock`` / ``event_publisher``.
    """

    def __init__(
        self,
        *,
        case_repository: CaseRepository,
        policy_provider: PolicyProvider,
        dead_letter_service: DeadLetterService,
        clock: ClockProvider,
        event_publisher: EventPublisher,
    ) -> None:
        self._cases = case_repository
        self._policy = policy_provider
        self._dead_letter = dead_letter_service
        self._clock = clock
        self._events = event_publisher

    def execute_plan(
        self,
        plan: ImportPlan,
        rows: tuple[ParsedRow, ...],
        context: ServiceIdentityContext,
        *,
        cancellation: CancellationToken | None = None,
        progress: ProgressReporter | None = None,
    ) -> ServiceResult[ImportRunResult]:
        """Execute a confirmed import plan against pre-parsed rows.

        Per Architecture §6.7. Caller has already:

        1. Computed column statistics (Stage 1).
        2. Surfaced F-039 warnings to the user.
        3. Resolved column mappings.
        4. Pre-parsed rows via BL ``parse_date`` etc.

        This service orchestrates Stage 2 (execution): row validation,
        persistence, dead-letter handling, progress reporting, cancellation.
        """
        scope = context.scope
        run_id = uuid.uuid4().hex
        try:
            self._events.publish(
                EventNames.IMPORT_STARTED,
                {
                    'run_id': run_id,
                    'scope': scope,
                    'total_rows': plan.total_rows,
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass

        attempted = 0
        committed = 0
        skipped = 0
        failed = 0
        warnings: list[str] = []

        for row in rows:
            attempted += 1
            if cancellation is not None and cancellation.is_cancelled:
                return ServiceFailure(
                    error=ServiceError(
                        code=ServiceErrorCode.IMPORT_CANCELLED,
                        message='import cancelled by user',
                        correlation_id=context.correlation_id,
                    ),
                    partial={
                        'run_id': run_id,
                        'attempted': attempted,
                        'committed': committed,
                    },
                )
            if row.parse_errors:
                # Pre-parse warnings — record + skip.
                skipped += 1
                warnings.extend(
                    f'row={row.row_index} {col}: {reason}' for col, reason in row.parse_errors
                )
                continue
            try:
                self._cases.insert(
                    scope=scope,
                    status_id=None,
                    user_fields=dict(row.parsed_values),
                    deadline=row.parsed_values.get('deadline'),
                    audit_ctx=context.audit_context,
                )
                committed += 1
            except Exception as exc:
                failed += 1
                self._dead_letter.add_entry(
                    request_kind='import.row',
                    payload={
                        'run_id': run_id,
                        'row_index': row.row_index,
                        'row_data': row.parsed_values,
                        'error': str(exc),
                    },
                    failure_reason='IMPORT_PERSIST_FAILED',
                    attempts=1,
                    context=context,
                )
            if progress is not None and plan.total_rows > 0 and attempted % 100 == 0:
                from services.workers import ProgressEvent

                progress.report(
                    ProgressEvent(
                        operation_id=f'import.{run_id}',
                        phase='executing',
                        completed_units=attempted,
                        total_units=plan.total_rows,
                        message=f'{attempted}/{plan.total_rows}',
                        emitted_at=self._clock.now_utc(),
                    ),
                )

        result = ImportRunResult(
            run_id=run_id,
            rows_attempted=attempted,
            rows_committed=committed,
            rows_skipped=skipped,
            rows_failed=failed,
            warnings=tuple(warnings),
        )

        try:
            self._events.publish(
                EventNames.IMPORT_COMPLETED,
                {
                    'run_id': run_id,
                    'scope': scope,
                    'attempted': attempted,
                    'committed': committed,
                    'skipped': skipped,
                    'failed': failed,
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass

        return ServiceSuccess(value=result)


__all__ = [
    'ImportApplicationService',
]
