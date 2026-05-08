"""``StatusRepositoryProtocol`` — status_meta storage contract.

Per Blueprint §7.5.

Owns:
- ``add(status_data) -> id``.
- ``update(id, fields)``.
- ``delete(id)`` (rejected if cases reference status — RESTRICT semantics).
- ``get(id) -> Status | None``.
- ``find_all(scope) -> list[Status]``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from database.contracts.dtos import StatusDTO


@runtime_checkable
class StatusRepositoryProtocol(Protocol):
    """Storage contract for the ``status_meta`` table."""

    def add(self, *, scope: str, name: str, color: str | None, sort_order: int) -> int:
        """Insert new status. Returns id."""
        ...

    def update(
        self,
        status_id: int,
        *,
        name: str | None = None,
        color: str | None = None,
        sort_order: int | None = None,
    ) -> bool:
        """Update fields. Returns True if found + updated."""
        ...

    def delete(self, status_id: int) -> bool:
        """Delete status. Raises ForeignKeyViolationError if cases reference it."""
        ...

    def get(self, status_id: int) -> StatusDTO | None:
        """Single-row lookup."""
        ...

    def find_all(self, *, scope: str, include_deleted: bool = False) -> list[StatusDTO]:
        """All statuses in a scope."""
        ...


__all__ = ['StatusRepositoryProtocol']
