"""``SearchRepositoryProtocol`` — search contract.

Per Blueprint §11 + Architecture §12.1.5.

Owns ``search(query, filter, scope) -> list[Case]`` — tombstone-aware,
per-scope. Implementation uses pg_trgm + GIN index on PostgreSQL.

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-05 / R-04). Earlier SQLite fallback decision
(Phase 4 D-13) was REVOKED.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from database.contracts.dtos import CaseDTO


@runtime_checkable
class SearchRepositoryProtocol(Protocol):
    """Search contract — substring + multi-language + tombstone-aware."""

    def search(
        self,
        query: str,
        *,
        scope: str,
        status_id: int | None = None,
        limit: int = 100,
    ) -> list[CaseDTO]:
        """Tombstone-aware substring search.

        Implementation: pg_trgm + GIN partial index on ``(user_fields::text)
        gin_trgm_ops WHERE deleted_at IS NULL`` (Blueprint §11.1 + §11.3).
        """
        ...


__all__ = ['SearchRepositoryProtocol']
