"""``SettingsStorageRepository`` — concrete impl for ``app_settings`` storage.

Per Blueprint §7.4 + Architecture §12.1.6 + Manifest §4.5 split.

Configuration & Identity owns key namespace + DEFAULTS + meaning.
This Repository is a thin storage adapter:

- ``set(key, value)`` — UPSERT with generation increment (PostgreSQL
  ``INSERT ... ON CONFLICT (key) DO UPDATE``).
- ``get(key)`` — read committed state.
- ``get_generation()`` — global stale-detection counter.

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-05). The SQLite UPSERT branch + generic fallback
that previously contaminated this module have been removed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from configuration.identity import AuditContext
from database.audit.audit_payload_builder import _validate_audit_context
from database.contracts.dtos import SettingDTO
from database.contracts.settings_storage_repository import (
    SettingsStorageRepositoryProtocol,
)
from database.repositories.base_repository import (
    _BaseRepository,
    translate_sqlalchemy_error,
)
from database.schema.tables.app_settings import app_settings_table

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine, Row


def _row_to_dto(row: Row[Any]) -> SettingDTO:
    return SettingDTO(
        key=row.key,
        value=row.value,
        generation=row.generation,
        updated_at=row.updated_at,
    )


class SettingsStorageRepository(_BaseRepository, SettingsStorageRepositoryProtocol):
    """Storage adapter for ``app_settings`` (PostgreSQL only)."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)

    def set(self, key: str, value: str | None, *, audit_ctx: AuditContext) -> int:
        # Audit context fail-close per Phase 4 D-08; settings writes are
        # configuration-scoped, but Manifest §4.12 still requires explicit
        # audit ownership.
        _validate_audit_context(audit_ctx)
        try:
            with self._engine.begin() as conn:
                next_gen = self._next_generation(conn)
                stmt = pg_insert(app_settings_table).values(
                    key=key,
                    value=value,
                    generation=next_gen,
                    updated_at=datetime.now(UTC),
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=[app_settings_table.c.key],
                    set_={
                        'value': stmt.excluded.value,
                        'generation': stmt.excluded.generation,
                        'updated_at': stmt.excluded.updated_at,
                    },
                )
                conn.execute(stmt)
                return next_gen
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def get(self, key: str) -> SettingDTO | None:
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    select(app_settings_table).where(app_settings_table.c.key == key)
                )
                row = result.first()
                return _row_to_dto(row) if row else None
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def get_generation(self) -> int:
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    select(func.coalesce(func.max(app_settings_table.c.generation), 0))
                )
                return int(result.scalar() or 0)
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def list_all(self) -> list[SettingDTO]:
        try:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    select(app_settings_table).order_by(app_settings_table.c.key)
                ).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    @staticmethod
    def _next_generation(conn: Any) -> int:
        result = conn.execute(select(func.coalesce(func.max(app_settings_table.c.generation), 0)))
        current = int(result.scalar() or 0)
        return current + 1


__all__ = ['SettingsStorageRepository']
