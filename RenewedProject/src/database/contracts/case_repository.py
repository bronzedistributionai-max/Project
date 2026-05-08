"""``CaseRepositoryProtocol`` — case storage contract.

Per Blueprint §7.1 + Architecture §12.1.1.

Owns (storage operations only):
- ``insert(case_data, audit_ctx) -> case_id``.
- ``update(id, version, fields, audit_ctx) -> new_version`` (raises ``OptimisticLockError``).
- ``delete_soft(id, version, audit_ctx) -> tombstone_at``.
- ``restore(id, audit_ctx) -> ok``.
- ``purge_tombstones(retention_days, scope) -> rowcount``.
- ``get(id, scope) -> Case | None`` (tombstone-aware).
- ``find(filter, scope) -> list[Case]`` (tombstone-aware).
- ``mark_notified_batch(ids, scope, audit_ctx) -> rowcount`` (all-or-nothing).
- ``batch_update(ids, fields, audit_ctx) -> rowcount`` (all-or-nothing).

Forbidden (Blueprint §7.1 lines 421-427):
- Deadline classification (BL).
- Notification decision logic (BL + Services).
- UI formatting (UI).
- Import orchestration (Services).
- Business validation beyond storage constraints (BL).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from configuration.identity import AuditContext
from database.contracts.dtos import CaseDTO


@runtime_checkable
class CaseRepositoryProtocol(Protocol):
    """Storage contract for the ``cases`` table.

    Every audit-bearing write requires explicit ``audit_ctx`` (Phase 4 D-08).
    """

    def insert(
        self,
        *,
        scope: str,
        status_id: int | None,
        user_fields: dict[str, Any],
        deadline: datetime | None,
        audit_ctx: AuditContext,
    ) -> int:
        """Insert a new case row + audit row atomically. Returns new case id."""
        ...

    def update(
        self,
        case_id: int,
        *,
        expected_version: int,
        fields: dict[str, Any],
        audit_ctx: AuditContext,
    ) -> int:
        """Update via OCC. Returns new version. Raises OptimisticLockError on mismatch."""
        ...

    def delete_soft(
        self,
        case_id: int,
        *,
        expected_version: int,
        audit_ctx: AuditContext,
    ) -> datetime:
        """Mark deleted_at. Returns tombstone_at timestamp."""
        ...

    def restore(self, case_id: int, *, audit_ctx: AuditContext) -> bool:
        """Clear deleted_at within retention window."""
        ...

    def purge_tombstones(self, retention_days: int, *, scope: str | None = None) -> int:
        """Hard-delete tombstones older than retention. Returns rowcount."""
        ...

    def get(self, case_id: int, *, scope: str) -> CaseDTO | None:
        """Tombstone-aware single-row lookup."""
        ...

    def find(
        self,
        *,
        scope: str,
        status_id: int | None = None,
        include_deleted: bool = False,
    ) -> list[CaseDTO]:
        """Tombstone-aware filtered lookup."""
        ...

    def mark_notified_batch(
        self,
        case_ids: tuple[int, ...],
        *,
        scope: str,
        audit_ctx: AuditContext,
    ) -> int:
        """All-or-nothing notification mark. Returns rowcount."""
        ...

    def batch_update(
        self,
        case_ids: tuple[int, ...],
        *,
        fields: dict[str, Any],
        audit_ctx: AuditContext,
    ) -> int:
        """All-or-nothing batch update. Returns rowcount."""
        ...


__all__ = ['CaseRepositoryProtocol']
