"""``HistoryRepository`` — concrete impl for ``history_log`` storage.

Per Blueprint §7.3 + §9.5 (case_id_snapshot preservation).

The audit row is INSERT-only — no updates / deletes (purge_old uses DELETE
on partitions). ``case_id_snapshot`` is denormalized; survives FK ON DELETE
SET NULL (Blueprint §9.5).

Atomicity contract (Audit Fix R-01): ``append`` requires the caller to
pass an active SQLAlchemy ``Connection`` from the surrounding
``TransactionContext``. The audit INSERT shares the same SQL transaction
as the business write so the BUG-02 / BUG-03 invariant
(audit-with-operation rollback) holds on PostgreSQL with concurrent pool
connections (Blueprint §9.1 + §9.2).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, insert, select
from sqlalchemy.exc import SQLAlchemyError

from database.contracts.audit_payload import AuditPayload
from database.contracts.dtos import AuditRowDTO
from database.contracts.history_repository import HistoryRepositoryProtocol
from database.repositories.base_repository import (
    _BaseRepository,
    translate_sqlalchemy_error,
)
from database.schema.tables.history_log import history_log_table

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection, Engine, Row


def _row_to_dto(row: Row[Any]) -> AuditRowDTO:
    # psycopg auto-decodes JSONB to dict; INET to IPv4Address/IPv6Address.
    # The DTO keeps ``ip_address`` as a string for caller-friendliness.
    payload = row.payload
    return AuditRowDTO(
        id=row.id,
        case_id=row.case_id,
        case_id_snapshot=row.case_id_snapshot,
        changed_by=row.changed_by,
        actor_kind=row.actor_kind,
        ip_address=str(row.ip_address) if row.ip_address is not None else None,
        scope=row.scope,
        correlation_id=row.correlation_id,
        request_id=row.request_id,
        change_type=row.change_type,
        field_name=row.field_name,
        old_value=row.old_value,
        new_value=row.new_value,
        payload=payload if isinstance(payload, dict) else None,
        changed_at=row.changed_at,
    )


class HistoryRepository(_BaseRepository, HistoryRepositoryProtocol):
    """Concrete HistoryRepository — INSERT-only writes via caller's connection."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)

    def append(self, payload: AuditPayload, *, connection: Connection) -> int:
        """Append a single audit row using the caller's active connection.

        Per Blueprint §9.1 line 706 + Audit Fix R-01: the caller passes the
        ``Connection`` from the surrounding ``TransactionContext`` so the
        audit INSERT shares the transaction with the business write.
        ``HistoryRepository`` never opens its own ``engine.begin()`` block.
        """
        try:
            result = connection.execute(
                insert(history_log_table)
                .values(
                    case_id=payload.case_id,
                    case_id_snapshot=payload.case_id_snapshot,
                    changed_by=payload.audit_ctx.actor,
                    actor_kind=payload.audit_ctx.actor_kind.value
                    if hasattr(payload.audit_ctx.actor_kind, 'value')
                    else str(payload.audit_ctx.actor_kind),
                    ip_address=payload.audit_ctx.ip,
                    scope=payload.audit_ctx.scope or 'default',
                    correlation_id=payload.audit_ctx.correlation_id,
                    request_id=payload.audit_ctx.request_id,
                    change_type=payload.change_type.value,
                    field_name=payload.field_name,
                    old_value=payload.old_value,
                    new_value=payload.new_value,
                    payload=payload.payload if payload.payload else None,
                )
                .returning(history_log_table.c.id)
            )
            row = result.first()
            assert row is not None  # RETURNING always emits exactly one row.
            return int(row.id)
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def find_by_case(self, *, case_id: int, limit: int = 100, offset: int = 0) -> list[AuditRowDTO]:
        try:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    select(history_log_table)
                    .where(history_log_table.c.case_id_snapshot == case_id)
                    .order_by(history_log_table.c.changed_at.desc())
                    .limit(limit)
                    .offset(offset)
                ).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def find_by_scope(self, *, scope: str, limit: int = 100, offset: int = 0) -> list[AuditRowDTO]:
        try:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    select(history_log_table)
                    .where(history_log_table.c.scope == scope)
                    .order_by(history_log_table.c.changed_at.desc())
                    .limit(limit)
                    .offset(offset)
                ).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def purge_old(self, *, retention_days: int, scope: str | None = None) -> int:
        if retention_days < 0:
            raise ValueError(f'retention_days must be >= 0, got {retention_days}')
        try:
            cutoff = datetime.now(UTC) - timedelta(days=retention_days)
            with self._engine.begin() as conn:
                stmt = delete(history_log_table).where(history_log_table.c.changed_at <= cutoff)
                if scope is not None:
                    stmt = stmt.where(history_log_table.c.scope == scope)
                result = conn.execute(stmt)
                return int(result.rowcount)
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc


__all__ = ['HistoryRepository']
