"""``ColumnMetaRepositoryProtocol`` — column_meta storage contract.

Per Blueprint §7.2 + §10.2 + §10.10 + Architecture §12.1.3 (generation counter).

Owns:
- ``get_meta(scope) -> list[ColumnMeta]`` (cached + generation-aware).
- ``add_field(scope, field_def) -> generation``.
- ``remove_field(scope, field_name) -> generation``.
- ``set_essential_role(scope, field_name, role) -> generation``.
- ``get_generation(scope) -> int`` (for stale-detection).
- ``verify_generation(scope, expected) -> bool`` (raises ``MetadataConflictError`` on mismatch).

Generation counter is the F-017 atomic snapshot — incremented on every
metadata mutation.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from database.contracts.dtos import ColumnMetaDTO


@runtime_checkable
class ColumnMetaRepositoryProtocol(Protocol):
    """Storage contract for the ``column_meta`` table."""

    def get_meta(self, *, scope: str, include_deleted: bool = False) -> list[ColumnMetaDTO]:
        """All field metadata for a scope."""
        ...

    def add_field(
        self,
        *,
        scope: str,
        field_name: str,
        data_type: str,
        is_essential: bool = False,
        essential_role: str | None = None,
        display_name: str | None = None,
        validation_rules: dict[str, Any] | None = None,
    ) -> int:
        """Insert a column_meta row. Returns the new generation value (post-increment)."""
        ...

    def remove_field(self, *, scope: str, field_name: str) -> int:
        """Soft-delete a column_meta row. Returns new generation."""
        ...

    def set_essential_role(self, *, scope: str, field_name: str, role: str | None) -> int:
        """Update essential_role. Returns new generation."""
        ...

    def get_generation(self, *, scope: str) -> int:
        """Current generation counter for the scope (max of all field rows)."""
        ...

    def verify_generation(self, *, scope: str, expected: int) -> bool:
        """Raises MetadataConflictError if current != expected. Returns True on match."""
        ...


__all__ = ['ColumnMetaRepositoryProtocol']
