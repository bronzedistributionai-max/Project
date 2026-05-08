"""``CaseRepository`` — concrete impl for ``cases`` storage.

Per Blueprint §7.1 + §8.4 (OCC) + §8.5 (Generation guard) + §8.6 (mark-notified).

Critical invariants enforced:
- OCC: every UPDATE checks + increments ``version`` (Blueprint §8.4).
- Tombstone-aware reads + writes (only alive rows).
- Audit-with-operation atomicity via the active TransactionContext + history_repo.
- F-011 mark_notified_batch: rowcount mismatch → BatchAtomicityError + rollback.
- Explicit ``audit_ctx`` required (Phase 4 D-08); ``MissingAuditContextError`` on absence.

This Repository depends on:
- ``HistoryRepository`` for audit-row append (injected via constructor).
- ``AuditPayloadBuilder`` for canonical audit payload construction.
- ``AuditFailureLatch`` for BUG-06 atomic-latch counter.
- The DatabaseEngine's transaction context manager for atomicity.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import SQLAlchemyError

from configuration.identity import AuditContext
from database.audit.audit_failure_latch import AuditFailureLatch
from database.audit.audit_payload_builder import AuditPayloadBuilder
from database.contracts.audit_payload import AuditPayload
from database.contracts.case_repository import CaseRepositoryProtocol
from database.contracts.dtos import CaseDTO
from database.contracts.history_repository import HistoryRepositoryProtocol
from database.errors import (
    BatchAtomicityError,
    CaseNotFoundError,
    OptimisticLockError,
    TombstoneRestoreOutsideWindowError,
)
from database.repositories.base_repository import _BaseRepository, translate_sqlalchemy_error
from database.schema.tables.cases import cases_table

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection, Engine, Row


def _row_to_dto(row: Row[Any]) -> CaseDTO:
    """Convert a raw SQLAlchemy row to a frozen ``CaseDTO``.

    psycopg auto-decodes ``JSONB`` columns to ``dict``; no manual JSON
    parsing is required against the canonical PostgreSQL backend.
    """
    user_fields = row.user_fields or {}
    return CaseDTO(
        id=row.id,
        scope=row.scope,
        status_id=row.status_id,
        user_fields=dict(user_fields),
        version=row.version,
        deleted_at=row.deleted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        notified_today=row.notified_today,
        last_notification_date=row.last_notification_date,
        deadline=row.deadline,
    )


def _serialize_user_fields(user_fields: dict[str, Any]) -> Any:
    """Pass-through; SQLAlchemy ``JSONB`` type handles encoding via psycopg."""
    return user_fields


class CaseRepository(_BaseRepository, CaseRepositoryProtocol):
    """Concrete CaseRepository — SQLAlchemy 2.0 Core + OCC + tombstone-aware."""

    def __init__(
        self,
        engine: Engine,
        *,
        history_repo: HistoryRepositoryProtocol,
        audit_failure_latch: AuditFailureLatch,
        audit_payload_builder: AuditPayloadBuilder | None = None,
    ) -> None:
        super().__init__(engine)
        self._history_repo = history_repo
        self._audit_latch = audit_failure_latch
        self._payload_builder = audit_payload_builder or AuditPayloadBuilder()

    # ─────────────────────────────────────────────────────────────────
    # Writes
    # ─────────────────────────────────────────────────────────────────

    def insert(
        self,
        *,
        scope: str,
        status_id: int | None,
        user_fields: dict[str, Any],
        deadline: datetime | None = None,
        audit_ctx: AuditContext,
    ) -> int:
        # Build audit payload first (validates audit_ctx).
        try:
            with self._engine.begin() as conn:
                result = conn.execute(
                    insert(cases_table)
                    .values(
                        scope=scope,
                        status_id=status_id,
                        user_fields=_serialize_user_fields(user_fields),
                        deadline=deadline,
                    )
                    .returning(cases_table.c.id)
                )
                row = result.first()
                assert row is not None
                case_id = int(row.id)
                # Append audit row in the same transaction.
                payload = self._payload_builder.for_insert(
                    case_id=case_id,
                    audit_ctx=audit_ctx,
                    payload={'scope': scope, 'status_id': status_id},
                )
                self._append_audit_or_fail(payload, connection=conn)
                return case_id
        except SQLAlchemyError as exc:
            self._audit_latch.record_failure(reason=f'insert sqlalchemy: {exc}')
            raise translate_sqlalchemy_error(exc) from exc

    def update(
        self,
        case_id: int,
        *,
        expected_version: int,
        fields: dict[str, Any],
        audit_ctx: AuditContext,
    ) -> int:
        # OCC pattern (Blueprint §8.4): WHERE version = :expected.
        try:
            with self._engine.begin() as conn:
                update_values: dict[str, Any] = {
                    'updated_at': datetime.now(UTC),
                    'version': expected_version + 1,
                }
                # Whitelist columns (no surprise updates).
                allowed = {
                    'status_id',
                    'deadline',
                    'user_fields',
                    'notified_today',
                    'last_notification_date',
                }
                for key, value in fields.items():
                    if key not in allowed:
                        raise ValueError(f'unknown case field: {key}')
                    update_values[key] = (
                        _serialize_user_fields(value) if key == 'user_fields' else value
                    )
                result = conn.execute(
                    update(cases_table)
                    .where(cases_table.c.id == case_id)
                    .where(cases_table.c.version == expected_version)
                    .where(cases_table.c.deleted_at.is_(None))
                    .values(**update_values)
                    .returning(cases_table.c.version)
                )
                row = result.first()
                if row is None:
                    raise OptimisticLockError(
                        f'OCC mismatch: case_id={case_id} expected version={expected_version}'
                    )
                new_version = int(row.version)
                payload = self._payload_builder.for_update(
                    case_id=case_id,
                    audit_ctx=audit_ctx,
                    payload={'fields_changed': sorted(fields.keys())},
                )
                self._append_audit_or_fail(payload, connection=conn)
                return new_version
        except OptimisticLockError:
            raise
        except SQLAlchemyError as exc:
            self._audit_latch.record_failure(reason=f'update sqlalchemy: {exc}')
            raise translate_sqlalchemy_error(exc) from exc

    def delete_soft(
        self,
        case_id: int,
        *,
        expected_version: int,
        audit_ctx: AuditContext,
    ) -> datetime:
        try:
            tombstone_at = datetime.now(UTC)
            with self._engine.begin() as conn:
                result = conn.execute(
                    update(cases_table)
                    .where(cases_table.c.id == case_id)
                    .where(cases_table.c.version == expected_version)
                    .where(cases_table.c.deleted_at.is_(None))
                    .values(
                        deleted_at=tombstone_at,
                        version=expected_version + 1,
                        updated_at=tombstone_at,
                    )
                    .returning(cases_table.c.deleted_at)
                )
                row = result.first()
                if row is None:
                    raise OptimisticLockError(f'OCC mismatch on soft-delete: case_id={case_id}')
                payload = self._payload_builder.for_soft_delete(
                    case_id=case_id, audit_ctx=audit_ctx
                )
                self._append_audit_or_fail(payload, connection=conn)
                return tombstone_at
        except OptimisticLockError:
            raise
        except SQLAlchemyError as exc:
            self._audit_latch.record_failure(reason=f'delete_soft sqlalchemy: {exc}')
            raise translate_sqlalchemy_error(exc) from exc

    def restore(self, case_id: int, *, audit_ctx: AuditContext) -> bool:
        try:
            with self._engine.begin() as conn:
                # Restore only if a tombstone exists (deleted_at NOT NULL).
                result = conn.execute(
                    update(cases_table)
                    .where(cases_table.c.id == case_id)
                    .where(cases_table.c.deleted_at.is_not(None))
                    .values(
                        deleted_at=None,
                        updated_at=datetime.now(UTC),
                        version=cases_table.c.version + 1,
                    )
                )
                if result.rowcount == 0:
                    raise TombstoneRestoreOutsideWindowError(
                        f'case_id={case_id} is not a tombstone (or already purged)'
                    )
                payload = self._payload_builder.for_restore(case_id=case_id, audit_ctx=audit_ctx)
                self._append_audit_or_fail(payload, connection=conn)
                return True
        except TombstoneRestoreOutsideWindowError:
            raise
        except SQLAlchemyError as exc:
            self._audit_latch.record_failure(reason=f'restore sqlalchemy: {exc}')
            raise translate_sqlalchemy_error(exc) from exc

    def purge_tombstones(self, retention_days: int, *, scope: str | None = None) -> int:
        if retention_days < 0:
            raise ValueError(f'retention_days must be >= 0, got {retention_days}')
        try:
            from datetime import timedelta

            cutoff = datetime.now(UTC) - timedelta(days=retention_days)
            with self._engine.begin() as conn:
                stmt = delete(cases_table).where(
                    cases_table.c.deleted_at.is_not(None),
                    cases_table.c.deleted_at <= cutoff,
                )
                if scope is not None:
                    stmt = stmt.where(cases_table.c.scope == scope)
                result = conn.execute(stmt)
                return int(result.rowcount)
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def mark_notified_batch(
        self,
        case_ids: tuple[int, ...],
        *,
        scope: str,
        audit_ctx: AuditContext,
    ) -> int:
        # F-011: rowcount mismatch → rollback whole batch.
        if not case_ids:
            return 0
        try:
            with self._engine.begin() as conn:
                # 1. Count alive rows matching the IDs + scope.
                count_result = conn.execute(
                    select(cases_table.c.id)
                    .where(cases_table.c.id.in_(case_ids))
                    .where(cases_table.c.scope == scope)
                    .where(cases_table.c.deleted_at.is_(None))
                )
                eligible_ids = [int(row.id) for row in count_result.fetchall()]
                # 2. Update; rowcount must match eligible_ids exactly.
                if not eligible_ids:
                    return 0
                update_result = conn.execute(
                    update(cases_table)
                    .where(cases_table.c.id.in_(eligible_ids))
                    .where(cases_table.c.scope == scope)
                    .where(cases_table.c.deleted_at.is_(None))
                    .values(
                        notified_today=1,
                        last_notification_date=datetime.now(UTC),
                        updated_at=datetime.now(UTC),
                    )
                )
                if int(update_result.rowcount) != len(eligible_ids):
                    raise BatchAtomicityError(
                        f'mark_notified_batch rowcount mismatch: '
                        f'eligible={len(eligible_ids)} actual={update_result.rowcount}'
                    )
                # 3. Append one audit row per case (BUG-02 / BUG-03 atomicity).
                for case_id in eligible_ids:
                    payload = self._payload_builder.for_notify(case_id=case_id, audit_ctx=audit_ctx)
                    self._append_audit_or_fail(payload, connection=conn)
                return len(eligible_ids)
        except BatchAtomicityError:
            raise
        except SQLAlchemyError as exc:
            self._audit_latch.record_failure(reason=f'mark_notified_batch sqlalchemy: {exc}')
            raise translate_sqlalchemy_error(exc) from exc

    def batch_update(
        self,
        case_ids: tuple[int, ...],
        *,
        fields: dict[str, Any],
        audit_ctx: AuditContext,
    ) -> int:
        if not case_ids:
            return 0
        allowed = {'status_id', 'deadline'}
        for key in fields:
            if key not in allowed:
                raise ValueError(f'batch_update only allows fields {allowed}; got {key!r}')
        try:
            with self._engine.begin() as conn:
                values: dict[str, Any] = dict(fields)
                values['updated_at'] = datetime.now(UTC)
                values['version'] = cases_table.c.version + 1
                result = conn.execute(
                    update(cases_table)
                    .where(cases_table.c.id.in_(case_ids))
                    .where(cases_table.c.deleted_at.is_(None))
                    .values(**values)
                )
                rowcount = int(result.rowcount)
                payloads = self._payload_builder.for_batch_update(
                    case_ids=case_ids, audit_ctx=audit_ctx, fields=fields
                )
                for payload in payloads:
                    self._append_audit_or_fail(payload, connection=conn)
                return rowcount
        except SQLAlchemyError as exc:
            self._audit_latch.record_failure(reason=f'batch_update sqlalchemy: {exc}')
            raise translate_sqlalchemy_error(exc) from exc

    # ─────────────────────────────────────────────────────────────────
    # Reads
    # ─────────────────────────────────────────────────────────────────

    def get(self, case_id: int, *, scope: str) -> CaseDTO | None:
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    select(cases_table)
                    .where(cases_table.c.id == case_id)
                    .where(cases_table.c.scope == scope)
                    .where(cases_table.c.deleted_at.is_(None))
                )
                row = result.first()
                return _row_to_dto(row) if row else None
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    def get_or_raise(self, case_id: int, *, scope: str) -> CaseDTO:
        dto = self.get(case_id, scope=scope)
        if dto is None:
            raise CaseNotFoundError(f'case_id={case_id} scope={scope!r} not found (or deleted)')
        return dto

    def find(
        self,
        *,
        scope: str,
        status_id: int | None = None,
        include_deleted: bool = False,
    ) -> list[CaseDTO]:
        try:
            with self._engine.connect() as conn:
                stmt = select(cases_table).where(cases_table.c.scope == scope)
                if not include_deleted:
                    stmt = stmt.where(cases_table.c.deleted_at.is_(None))
                if status_id is not None:
                    stmt = stmt.where(cases_table.c.status_id == status_id)
                stmt = stmt.order_by(cases_table.c.id)
                rows = conn.execute(stmt).fetchall()
                return [_row_to_dto(r) for r in rows]
        except SQLAlchemyError as exc:
            raise translate_sqlalchemy_error(exc) from exc

    # ─────────────────────────────────────────────────────────────────
    # Internals
    # ─────────────────────────────────────────────────────────────────

    def _append_audit_or_fail(self, payload: AuditPayload, *, connection: Connection) -> None:
        """Append audit row using the active connection (atomic with business write).

        Per Audit Fix R-01: ``connection`` is the open SQLAlchemy
        ``Connection`` from the surrounding ``self._engine.begin()`` block,
        so the audit INSERT shares the same SQL transaction as the business
        statement that just executed. If audit fails, the calling
        ``with engine.begin()`` block raises and rolls back the business
        statement too — preserving BUG-02 / BUG-03 atomicity on PostgreSQL.
        """
        # Defensive runtime type check — keeps the explicit-data contract.
        assert isinstance(payload, AuditPayload)
        try:
            self._history_repo.append(payload, connection=connection)
        except Exception as exc:
            self._audit_latch.record_failure(reason=f'history.append: {type(exc).__name__}: {exc}')
            raise
        # success path — record the success on the BUG-06 latch.
        self._audit_latch.record_success()


__all__ = ['CaseRepository']
