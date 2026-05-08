"""``ColumnMetaRepository`` — concrete impl for ``column_meta`` storage.

Per Blueprint §7.2 + §10.2 + §10.10 + Architecture §12.1.3.

Generation counter discipline (F-017):
- Every metadata mutation (add_field / remove_field / set_essential_role)
  increments ``generation`` by 1 atomically.
- Callers snapshot ``get_generation(scope)`` before validation, then
  ``verify_generation(scope, expected)`` immediately before commit;
  mismatch → ``MetadataConflictError`` → caller transaction rolls back.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import SQLAlchemyError

from database.contracts.column_meta_repository import ColumnMetaRepositoryProtocol
from database.contracts.dtos import ColumnMetaDTO
from database.errors import (
    InvalidFieldDefinitionError,
    MetadataConflictError,
)
from database.repositories.base_repository import _BaseRepository, translate_sqlalchemy_error
from database.schema.enums import DataType, IndexStrategy, enum_values
from database.schema.tables.column_meta import column_meta_table

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine, Row

_DATA_TYPE_VALUES = frozenset(enum_values(DataType))
_INDEX_STRATEGY_VALUES = frozenset(enum_values(IndexStrategy))


def _row_to_dto(row: Row[Any]) -> ColumnMetaDTO:
    rules = row.validation_rules
    if isinstance(rules, str):
        import json

        try:
            rules = json.loads(rules)
        except json.JSONDecodeError:
            rules = None
    return ColumnMetaDTO(
        id=row.id,
        scope=row.scope,
        field_name=row.field_name,
        data_type=row.data_type,
        is_essential=bool(row.is_essential),
        essential_role=row.essential_role,
        display_name=row.display_name,
        validation_rules=rules if isinstance(rules, dict) else None,
        generation=row.generation,
        index_strategy=row.index_strategy,
        created_at=row.created_at,
        updated_at=row.updated_at,
        deleted_at=row.deleted_at,
    )


class ColumnMetaRepository(_BaseRepository, ColumnMetaRepositoryProtocol):
    """Concrete ColumnMetaRepository — generation-counter-aware."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)

    def get_meta(self, *, scope: str, include_deleted: bool = False) -> list[ColumnMetaDTO]:
        try:
            with self._engine.connect() as conn:
                stmt = select(column_meta_table).where(column_meta_table.c.scope == scope)
                if not include_deleted:
                    stmt = stmt.where(column_meta_table.c.deleted_at.is_(None))
                stmt = stmt.order_by(column_meta_table.c.field_name)
                rows = conn.execute(stmt).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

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
        if data_type not in _DATA_TYPE_VALUES:
            raise InvalidFieldDefinitionError(
                f'data_type {data_type!r} not in {sorted(_DATA_TYPE_VALUES)}'
            )
        try:
            with self._engine.begin() as conn:
                # Compute next generation for this scope.
                next_gen = self._next_generation(conn, scope=scope)
                conn.execute(
                    insert(column_meta_table).values(
                        scope=scope,
                        field_name=field_name,
                        data_type=data_type,
                        is_essential=is_essential,
                        essential_role=essential_role,
                        display_name=display_name,
                        validation_rules=validation_rules,
                        generation=next_gen,
                    )
                )
                return next_gen
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def remove_field(self, *, scope: str, field_name: str) -> int:
        try:
            with self._engine.begin() as conn:
                next_gen = self._next_generation(conn, scope=scope)
                conn.execute(
                    update(column_meta_table)
                    .where(column_meta_table.c.scope == scope)
                    .where(column_meta_table.c.field_name == field_name)
                    .where(column_meta_table.c.deleted_at.is_(None))
                    .values(
                        deleted_at=datetime.now(UTC),
                        generation=next_gen,
                        updated_at=datetime.now(UTC),
                    )
                )
                return next_gen
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def set_essential_role(self, *, scope: str, field_name: str, role: str | None) -> int:
        try:
            with self._engine.begin() as conn:
                next_gen = self._next_generation(conn, scope=scope)
                conn.execute(
                    update(column_meta_table)
                    .where(column_meta_table.c.scope == scope)
                    .where(column_meta_table.c.field_name == field_name)
                    .where(column_meta_table.c.deleted_at.is_(None))
                    .values(
                        essential_role=role,
                        is_essential=role is not None,
                        generation=next_gen,
                        updated_at=datetime.now(UTC),
                    )
                )
                return next_gen
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def get_generation(self, *, scope: str) -> int:
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    select(func.coalesce(func.max(column_meta_table.c.generation), 0)).where(
                        column_meta_table.c.scope == scope
                    )
                )
                value = result.scalar()
                return int(value or 0)
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def verify_generation(self, *, scope: str, expected: int) -> bool:
        current = self.get_generation(scope=scope)
        if current != expected:
            raise MetadataConflictError(
                f'column_meta generation mismatch for scope={scope!r}: '
                f'expected={expected} current={current}'
            )
        return True

    # ─────────────────────────────────────────────────────────────────
    # Internals
    # ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _next_generation(conn: Any, *, scope: str) -> int:
        result = conn.execute(
            select(func.coalesce(func.max(column_meta_table.c.generation), 0)).where(
                column_meta_table.c.scope == scope
            )
        )
        current = int(result.scalar() or 0)
        return current + 1


__all__ = ['ColumnMetaRepository']
