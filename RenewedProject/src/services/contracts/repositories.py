"""Phase 4 repository surface — Protocol projections (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §3 +
Phase 4 ``database.contracts.dtos`` (canonical read-DTO shapes).

Services accept repository surfaces via ``typing.Protocol`` parameters —
they don't import the concrete Phase 4 ``CaseRepository`` /
``StatusRepository`` / ``HistoryRepository`` classes. Concrete construction
lives in Phase 9 Lifecycle composition root.

Each Protocol projection lists the methods services actually call. Phase 4's
concrete implementations satisfy these Protocols structurally (they may
expose additional methods that services don't need).

Phase 4 DTOs (``CaseDTO``, ``StatusDTO``, etc.) are imported from
``database.contracts.dtos`` because they are **types** (the canonical
read-DTO surface) — analogous to BL importing ``ExcelDateHandling``
from ``configuration.models.date_policy`` (per Phase 5 D-08).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol, runtime_checkable

# Phase 4 DTOs are types (shapes), not data — analogous to BL importing
# ``ExcelDateHandling`` from Configuration.
from database.contracts.dtos import (
    AuditRowDTO,
    CaseDTO,
    ColumnMetaDTO,
    StatusDTO,
)


@runtime_checkable
class CaseRepository(Protocol):
    """Phase 4 ``CaseRepository`` Protocol projection.

    Methods reflect what Application Services actually call (per Services
    & Jobs Architecture §6.1 + §6.2 + §11). Phase 4's concrete class
    exposes a richer surface; services use only this subset.
    """

    def insert(
        self,
        *,
        scope: str,
        status_id: int | None,
        user_fields: dict[str, Any],
        deadline: datetime | None,
        audit_ctx: object,
    ) -> int:
        """Insert a new case row, return its ``id``."""
        ...

    def update(
        self,
        case_id: int,
        *,
        expected_version: int,
        fields: dict[str, Any],
        audit_ctx: object,
    ) -> int:
        """OCC update; returns the new version."""
        ...

    def delete_soft(
        self,
        case_id: int,
        *,
        expected_version: int,
        audit_ctx: object,
    ) -> datetime:
        """Soft-delete (tombstone); returns the tombstone timestamp."""
        ...

    def restore(self, case_id: int, *, audit_ctx: object) -> bool:
        """Restore a tombstoned case; returns True if restored."""
        ...

    def get(self, case_id: int, *, scope: str) -> CaseDTO | None:
        """Single-row read; returns None when missing or tombstoned."""
        ...

    def get_or_raise(self, case_id: int, *, scope: str) -> CaseDTO:
        """Single-row read or raise ``CaseNotFoundError``."""
        ...

    def find(
        self,
        *,
        scope: str,
        status_id: int | None,
        include_deleted: bool,
    ) -> list[CaseDTO]:
        """Multi-row read; respects scope + tombstone visibility."""
        ...

    def mark_notified_batch(
        self,
        case_ids: tuple[int, ...],
        *,
        scope: str,
        audit_ctx: object,
    ) -> int:
        """Set ``notified_today=1`` for a batch; returns row count."""
        ...

    def batch_update(
        self,
        case_ids: tuple[int, ...],
        *,
        fields: dict[str, Any],
        audit_ctx: object,
    ) -> int:
        """Generic batch update; returns row count."""
        ...

    def purge_tombstones(
        self,
        retention_days: int,
        *,
        scope: str | None,
    ) -> int:
        """Hard-purge tombstones older than ``retention_days``; returns row count."""
        ...


@runtime_checkable
class StatusRepository(Protocol):
    """Phase 4 ``StatusRepository`` Protocol projection."""

    def add(
        self,
        *,
        scope: str,
        name: str,
        color: str | None,
        sort_order: int,
    ) -> int:
        """Insert a new status row; returns its ``id``."""
        ...

    def update(
        self,
        status_id: int,
        *,
        name: str | None,
        color: str | None,
        sort_order: int | None,
    ) -> bool:
        """Update an existing status row; returns True on success."""
        ...

    def delete(self, status_id: int) -> bool:
        """Soft-delete a status row."""
        ...

    def get(self, status_id: int) -> StatusDTO | None:
        """Single-row read."""
        ...

    def get_or_raise(self, status_id: int) -> StatusDTO:
        """Single-row read or raise ``StatusNotFoundError``."""
        ...

    def find_all(
        self,
        *,
        scope: str,
        include_deleted: bool,
    ) -> list[StatusDTO]:
        """All status rows in scope; respects tombstone visibility."""
        ...


@runtime_checkable
class NotificationStateRepository(Protocol):
    """Per-cycle notification state surface.

    Per Services & Jobs Architecture §11 +
    BL Blueprint §9.7 (notified_today + last_notification_date).

    Notification cycle uses this to query+set the per-cycle dedup state.
    Concrete implementation may live inside ``CaseRepository`` or as a
    standalone repository in Phase 4.
    """

    def get_notification_state(
        self,
        case_id: int,
        *,
        scope: str,
    ) -> tuple[int, datetime | None]:
        """Returns ``(notified_today, last_notification_date)`` for a case."""
        ...

    def reset_notified_today(self, *, scope: str | None) -> int:
        """Midnight reset hook; sets ``notified_today=0`` for all cases.

        Called by ``MaintenanceService`` on the midnight scheduler trigger.
        Returns the affected row count.
        """
        ...


@runtime_checkable
class DeadLetterRepository(Protocol):
    """Dead-letter row persistence surface.

    Per Services & Jobs Architecture §7 + BL Blueprint §14.
    """

    def insert(
        self,
        *,
        scope: str,
        request_kind: str,
        payload: dict[str, Any],
        failure_reason: str,
        attempts: int,
        audit_ctx: object,
    ) -> int:
        """Insert a new dead-letter row; returns its id."""
        ...

    def get(self, dl_id: int) -> dict[str, Any] | None:
        """Single-row read."""
        ...

    def list_pending(
        self,
        *,
        scope: str,
        max_rows: int,
    ) -> list[dict[str, Any]]:
        """Pending entries that the operator has not yet actioned."""
        ...

    def update_disposition(
        self,
        dl_id: int,
        *,
        disposition: str,
        action: str,
        audit_ctx: object,
    ) -> bool:
        """Set disposition + action on an existing entry."""
        ...


__all__ = [
    'AuditRowDTO',
    'CaseDTO',
    'CaseRepository',
    'ColumnMetaDTO',
    'DeadLetterRepository',
    'NotificationStateRepository',
    'StatusDTO',
    'StatusRepository',
]
