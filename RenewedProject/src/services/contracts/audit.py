"""``AuditPort`` Protocol projection (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §6
+ Phase 4 ``database.audit`` (history_log writer surface).

Services that perform domain mutations (e.g. CaseApplicationService) emit
audit rows via an injected ``AuditPort``. Phase 4's concrete history-log
writer satisfies this Protocol structurally; Phase 9 wires it.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class AuditPort(Protocol):
    """Domain-level audit emitter.

    Phase 4 ``HistoryRepository`` (or its successor) satisfies this Protocol.

    Services call ``audit.write_event(change_type='case.create', ...)``.
    The port is responsible for picking up the active transaction context
    from the same engine that Phase 4 repositories use, so audit rows are
    atomic with the domain change.
    """

    def write_event(
        self,
        *,
        change_type: str,
        case_id: int | None,
        case_id_snapshot: int,
        field_name: str | None,
        old_value: str | None,
        new_value: str | None,
        payload: dict[str, Any] | None,
        audit_ctx: object,
    ) -> None: ...


__all__ = ['AuditPort']
