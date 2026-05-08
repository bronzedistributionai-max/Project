"""``ExportApplicationService`` — export orchestrator (Phase 6 Step 17).

Per Services & Jobs Implementation Blueprint §16 + Architecture §6.12.

Workflow:

1. Query Phase 4 for case rows in scope (subject to filter).
2. For each row, classify via BL ``classify(...)`` → enrich with
   deadline_status + days_remaining.
3. Build ``ExportRow`` list.
4. Dispatch to the format-specific formatter (Excel / iCal).
5. Return ``ExportResult`` with row count + bytes written.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from services.export import (
    ExportFormat,
    ExportRequest,
    ExportResult,
    ExportRow,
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
        StatusRepository,
    )
    from services.identity import ServiceIdentityContext
    from services.policies import PolicyProvider


class ExportApplicationService:
    """Export orchestrator.

    Constructor:

    - ``case_repository`` — Phase 4 case repository.
    - ``status_repository`` — Phase 4 status repository (for status_label).
    - ``policy_provider`` — Phase 6 ``PolicyProvider``.
    - ``clock`` — injected ``ClockProvider``.
    - ``event_publisher`` — injected ``EventPublisher``.
    """

    def __init__(
        self,
        *,
        case_repository: CaseRepository,
        status_repository: StatusRepository,
        policy_provider: PolicyProvider,
        clock: ClockProvider,
        event_publisher: EventPublisher,
    ) -> None:
        self._cases = case_repository
        self._statuses = status_repository
        self._policy = policy_provider
        self._clock = clock
        self._events = event_publisher

    def export(
        self,
        request: ExportRequest,
        context: ServiceIdentityContext,
    ) -> ServiceResult[ExportResult]:
        """Produce an export file.

        Per Architecture §6.12.
        """
        scope = context.scope
        try:
            self._events.publish(
                EventNames.EXPORT_STARTED,
                {
                    'scope': scope,
                    'format': request.format.value,
                    'target': str(request.target_path),
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass

        # Phase 1: query.
        try:
            rows = self._cases.find(
                scope=scope,
                status_id=request.filter_status_id,
                include_deleted=request.include_deleted,
            )
        except Exception as exc:
            return self._fail(
                ServiceErrorCode.EXPORT_QUERY_FAILED,
                f'find failed: {exc}',
                context,
            )

        # Phase 2: build status name lookup.
        try:
            statuses = self._statuses.find_all(
                scope=scope,
                include_deleted=False,
            )
        except Exception as exc:
            return self._fail(
                ServiceErrorCode.EXPORT_QUERY_FAILED,
                f'status find_all failed: {exc}',
                context,
            )
        status_by_id = {s.id: s.name for s in statuses}

        # Phase 3: classify + build rows.
        thresholds = self._policy.get_threshold_policy(scope=scope)
        today = self._clock.today()
        from business_logic.deadlines.deadlines import (
            CaseDeadlineInput,
            classify,
        )

        export_rows: list[ExportRow] = []
        for row in rows:
            deadline_status = ''
            days_remaining: int | None = None
            if row.deadline is not None:
                deadline_date = (
                    row.deadline.date() if hasattr(row.deadline, 'date') else row.deadline
                )
                input_ = CaseDeadlineInput(
                    deadline_date=deadline_date,
                    is_na=False,
                    current_date=today,
                    policy=thresholds,
                    scope=row.scope,
                )
                deadline_result = classify(input_)
                deadline_status = deadline_result.status.value
                days_remaining = deadline_result.days_remaining

            mark_name = str(row.user_fields.get('mark_name', f'case_{row.id}'))
            status_label = status_by_id.get(row.status_id, '') if row.status_id is not None else ''
            export_rows.append(
                ExportRow(
                    case_id=row.id,
                    mark_name=mark_name,
                    deadline=row.deadline,
                    status_label=status_label,
                    deadline_status=deadline_status,
                    days_remaining=days_remaining,
                    user_fields=dict(row.user_fields),
                ),
            )

        # Phase 4: dispatch to format-specific writer.
        try:
            if request.format == ExportFormat.EXCEL:
                from services.export.formatters.excel_formatter import (
                    write_excel_export,
                )

                bytes_written = write_excel_export(
                    tuple(export_rows),
                    request.target_path,
                )
            elif request.format == ExportFormat.ICAL:
                from services.export.formatters.ical_formatter import (
                    write_ical_export,
                )

                bytes_written = write_ical_export(
                    tuple(export_rows),
                    request.target_path,
                )
            else:
                return self._fail(
                    ServiceErrorCode.EXPORT_FORMAT_UNSUPPORTED,
                    f'unsupported format: {request.format}',
                    context,
                )
        except Exception as exc:
            return self._fail(
                ServiceErrorCode.EXPORT_WRITE_FAILED,
                f'write failed: {exc}',
                context,
            )

        result = ExportResult(
            target_path=request.target_path,
            format=request.format,
            row_count=len(export_rows),
            bytes_written=bytes_written,
        )
        try:
            self._events.publish(
                EventNames.EXPORT_COMPLETED,
                {
                    'scope': scope,
                    'format': request.format.value,
                    'row_count': result.row_count,
                    'bytes_written': result.bytes_written,
                },
                scope=scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceSuccess(value=result)

    def _fail(
        self,
        code: ServiceErrorCode,
        message: str,
        context: ServiceIdentityContext,
    ) -> ServiceFailure:
        try:
            self._events.publish(
                EventNames.EXPORT_FAILED,
                {'scope': context.scope, 'message': message},
                scope=context.scope,
                correlation_id=context.correlation_id,
            )
        except Exception:
            pass
        return ServiceFailure(
            error=ServiceError(
                code=code,
                message=message,
                correlation_id=context.correlation_id,
            ),
        )


__all__ = [
    'ExportApplicationService',
]
