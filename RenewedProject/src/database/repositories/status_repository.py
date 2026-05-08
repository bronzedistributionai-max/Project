"""``StatusRepository`` — concrete impl for ``status_meta`` storage.

Per Blueprint §7.5.

Operations are auto-transactional (each method opens its own short
transaction unless explicitly composed by the caller via the engine's
``transaction()`` context manager).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import insert, select, update
from sqlalchemy.exc import SQLAlchemyError

from database.contracts.dtos import StatusDTO
from database.contracts.status_repository import StatusRepositoryProtocol
from database.errors import StatusNotFoundError
from database.repositories.base_repository import _BaseRepository, translate_sqlalchemy_error
from database.schema.tables.status_meta import status_meta_table

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine, Row


def _row_to_dto(row: Row[Any]) -> StatusDTO:
    return StatusDTO(
        id=row.id,
        scope=row.scope,
        name=row.name,
        color=row.color,
        sort_order=row.sort_order,
        created_at=row.created_at,
        updated_at=row.updated_at,
        deleted_at=row.deleted_at,
    )


class StatusRepository(_BaseRepository, StatusRepositoryProtocol):
    """Concrete StatusRepository — SQLAlchemy 2.0 Core."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)

    def add(self, *, scope: str, name: str, color: str | None, sort_order: int = 0) -> int:
        try:
            with self._engine.begin() as conn:
                result = conn.execute(
                    insert(status_meta_table)
                    .values(scope=scope, name=name, color=color, sort_order=sort_order)
                    .returning(status_meta_table.c.id)
                )
                row = result.first()
                assert row is not None
                return int(row.id)
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def update(
        self,
        status_id: int,
        *,
        name: str | None = None,
        color: str | None = None,
        sort_order: int | None = None,
    ) -> bool:
        values: dict[str, object] = {'updated_at': datetime.now(UTC)}
        if name is not None:
            values['name'] = name
        if color is not None:
            values['color'] = color
        if sort_order is not None:
            values['sort_order'] = sort_order
        try:
            with self._engine.begin() as conn:
                result = conn.execute(
                    update(status_meta_table)
                    .where(status_meta_table.c.id == status_id)
                    .values(**values)
                )
                return result.rowcount > 0
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def delete(self, status_id: int) -> bool:
        # Soft-delete: set deleted_at; physical DELETE only via purge.
        try:
            with self._engine.begin() as conn:
                result = conn.execute(
                    update(status_meta_table)
                    .where(status_meta_table.c.id == status_id)
                    .where(status_meta_table.c.deleted_at.is_(None))
                    .values(deleted_at=datetime.now(UTC))
                )
                return result.rowcount > 0
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def get(self, status_id: int) -> StatusDTO | None:
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    select(status_meta_table).where(status_meta_table.c.id == status_id)
                )
                row = result.first()
                return _row_to_dto(row) if row else None
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def get_or_raise(self, status_id: int) -> StatusDTO:
        dto = self.get(status_id)
        if dto is None:
            raise StatusNotFoundError(f'status_id={status_id} not found')
        return dto

    def find_all(self, *, scope: str, include_deleted: bool = False) -> list[StatusDTO]:
        try:
            with self._engine.connect() as conn:
                stmt = select(status_meta_table).where(status_meta_table.c.scope == scope)
                if not include_deleted:
                    stmt = stmt.where(status_meta_table.c.deleted_at.is_(None))
                stmt = stmt.order_by(status_meta_table.c.sort_order, status_meta_table.c.id)
                rows = conn.execute(stmt).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc


__all__ = ['StatusRepository']
