"""``CaseQueryService`` — read-side case orchestration (Phase 6 Step 7).

Per Services & Jobs Implementation Blueprint §5.3 + Architecture §6.4 +
Phase 6 ``02_decisions_log.md`` D-02.

Reads case rows from Phase 4 ``CaseRepository``, classifies each via BL
``classify(...)`` (deadline status), and returns enriched DTOs with
computed fields. Pure orchestration — no domain rules here (BL owns).
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from typing import TYPE_CHECKING, Any

from services.results import ServiceResult, ServiceSuccess

if TYPE_CHECKING:
    from services.contracts import CaseRepository, ClockProvider
    from services.contracts.repositories import CaseDTO
    from services.identity import ServiceIdentityContext
    from services.policies import PolicyProvider


@_dc(frozen=True, slots=True)
class CaseFilter:
    """Filter spec for ``list_cases``.

    Phase 6 ships a minimal filter; richer spec (e.g. text search) comes
    later. Phase 4 repository may not support every field; the service
    only forwards what it can.
    """

    status_id: int | None = None
    include_deleted: bool = False


@_dc(frozen=True, slots=True)
class EnrichedCase:
    """Read-side DTO with computed fields.

    Attributes:
        case_id: Identifier.
        scope: Owning scope.
        status_id: Foreign key.
        user_fields: Raw user-fields dict.
        deadline_status: BL-classified status (e.g. ``'WARNING'`` /
            ``'DANGER'`` / ``'EXPIRED'`` / ``'OK'``). Empty string if no
            deadline.
        days_remaining: BL-computed days remaining (None if no deadline).
        version: OCC version.
    """

    case_id: int
    scope: str
    status_id: int | None
    user_fields: dict[str, Any]
    deadline_status: str
    days_remaining: int | None
    version: int


@_dc(frozen=True, slots=True)
class CaseListResult:
    """Result of ``list_cases``.

    Attributes:
        cases: Enriched DTOs.
        total_count: Total matching cases (== len(cases) when no paging).
        scope: Scope used for the query.
    """

    cases: tuple[EnrichedCase, ...]
    total_count: int
    scope: str


class CaseQueryService:
    """Case read-side orchestrator.

    Constructor:

    - ``case_repository`` — Phase 4 case repository (Protocol).
    - ``policy_provider`` — Phase 6 ``PolicyProvider``.
    - ``clock`` — injected ``ClockProvider``.
    """

    def __init__(
        self,
        *,
        case_repository: CaseRepository,
        policy_provider: PolicyProvider,
        clock: ClockProvider,
    ) -> None:
        self._cases = case_repository
        self._policy = policy_provider
        self._clock = clock

    def list_cases(
        self,
        filter_: CaseFilter,
        context: ServiceIdentityContext,
    ) -> ServiceResult[CaseListResult]:
        """List cases matching ``filter_`` in the active scope.

        Per Architecture §6.4 orchestration pattern:

        1. Resolve scope.
        2. Repository-find rows.
        3. For each row, classify via BL.
        4. Return enriched DTOs.
        """
        scope = context.scope
        rows: list[CaseDTO] = self._cases.find(
            scope=scope,
            status_id=filter_.status_id,
            include_deleted=filter_.include_deleted,
        )
        thresholds = self._policy.get_threshold_policy(scope=scope)
        today = self._clock.today()

        from business_logic.deadlines.deadlines import (
            CaseDeadlineInput,
            classify,
        )

        enriched: list[EnrichedCase] = []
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
                result = classify(input_)
                deadline_status = result.status.value
                days_remaining = result.days_remaining
            enriched.append(
                EnrichedCase(
                    case_id=row.id,
                    scope=row.scope,
                    status_id=row.status_id,
                    user_fields=dict(row.user_fields),
                    deadline_status=deadline_status,
                    days_remaining=days_remaining,
                    version=row.version,
                ),
            )
        return ServiceSuccess(
            value=CaseListResult(
                cases=tuple(enriched),
                total_count=len(enriched),
                scope=scope,
            ),
        )

    def get_case_detail(
        self,
        case_id: int,
        context: ServiceIdentityContext,
    ) -> ServiceResult[EnrichedCase | None]:
        """Get a single case (enriched), or None if not found / tombstoned."""
        scope = context.scope
        row = self._cases.get(case_id, scope=scope)
        if row is None:
            return ServiceSuccess(value=None)
        thresholds = self._policy.get_threshold_policy(scope=scope)
        today = self._clock.today()

        from business_logic.deadlines.deadlines import (
            CaseDeadlineInput,
            classify,
        )

        deadline_status = ''
        days_remaining: int | None = None
        if row.deadline is not None:
            deadline_date = row.deadline.date() if hasattr(row.deadline, 'date') else row.deadline
            input_ = CaseDeadlineInput(
                deadline_date=deadline_date,
                is_na=False,
                current_date=today,
                policy=thresholds,
                scope=row.scope,
            )
            result = classify(input_)
            deadline_status = result.status.value
            days_remaining = result.days_remaining

        return ServiceSuccess(
            value=EnrichedCase(
                case_id=row.id,
                scope=row.scope,
                status_id=row.status_id,
                user_fields=dict(row.user_fields),
                deadline_status=deadline_status,
                days_remaining=days_remaining,
                version=row.version,
            ),
        )


__all__ = [
    'CaseFilter',
    'CaseListResult',
    'CaseQueryService',
    'EnrichedCase',
]
