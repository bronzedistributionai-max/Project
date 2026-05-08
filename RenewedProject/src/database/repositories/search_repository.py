"""``SearchRepository`` — pg_trgm-backed substring search (PostgreSQL).

Per Blueprint §11.1-§11.5.

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-05 / R-04). The pg_trgm GIN index on
``cases.user_fields`` (cast to text) is created by the initial Alembic
revision; this repository uses the trigram operator + similarity() ranking
to scan it.

Behavior:
- Casts ``user_fields::text`` and applies trigram match + ILIKE filter
  (the GIN index on ``(user_fields::text) gin_trgm_ops`` makes both
  efficient).
- Tombstone-aware via ``deleted_at IS NULL`` (also the partial-index
  predicate, so the planner uses the index directly).
- Per-scope filter via ``scope = :scope`` predicate.
- Returns ``CaseDTO`` rows ordered by ``similarity DESC, updated_at DESC``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import String, cast, func, select
from sqlalchemy.exc import SQLAlchemyError

from database.contracts.dtos import CaseDTO
from database.contracts.search_repository import SearchRepositoryProtocol
from database.repositories.base_repository import (
    _BaseRepository,
    translate_sqlalchemy_error,
)
from database.repositories.case_repository import _row_to_dto
from database.schema.tables.cases import cases_table

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


class SearchRepository(_BaseRepository, SearchRepositoryProtocol):
    """Tombstone-aware substring search via pg_trgm + GIN index."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)

    def search(
        self,
        query: str,
        *,
        scope: str,
        status_id: int | None = None,
        limit: int = 100,
    ) -> list[CaseDTO]:
        if not query or not query.strip():
            return []
        normalized = query.strip()
        try:
            with self._engine.connect() as conn:
                user_fields_as_text = cast(cases_table.c.user_fields, String)
                # Trigram similarity ranking (PostgreSQL pg_trgm extension).
                similarity_score = func.similarity(user_fields_as_text, normalized)
                stmt = (
                    select(cases_table)
                    .where(cases_table.c.scope == scope)
                    .where(cases_table.c.deleted_at.is_(None))
                    .where(user_fields_as_text.ilike(f'%{normalized}%'))
                    .order_by(similarity_score.desc(), cases_table.c.updated_at.desc())
                    .limit(limit)
                )
                if status_id is not None:
                    stmt = stmt.where(cases_table.c.status_id == status_id)
                rows = conn.execute(stmt).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc


__all__ = ['SearchRepository']
