"""``AuditPayloadBuilder`` — constructs ``AuditPayload`` from business events.

Helper used by Repository implementations to build a canonical audit payload
from the business operation + AuditContext. Keeps audit-row construction
in one place.
"""

from __future__ import annotations

from typing import Any

from configuration.identity import AuditContext
from database.contracts.audit_payload import AuditPayload
from database.errors import MissingAuditContextError
from database.schema.enums import ChangeType


def _validate_audit_context(audit_ctx: AuditContext | None) -> AuditContext:
    """Fail-close: raise if audit_ctx is None or missing actor.

    Per Architecture §12.1.8: explicit fail-close requirement.
    """
    if audit_ctx is None:
        raise MissingAuditContextError(
            'audit_ctx is required for audit-bearing Repository writes; '
            'caller must construct AuditContext from explicit IdentityContext'
        )
    if not audit_ctx.actor or not audit_ctx.actor.strip():
        raise MissingAuditContextError(
            'audit_ctx.actor must be non-empty; explicit IdentityContext required'
        )
    return audit_ctx


class AuditPayloadBuilder:
    """Stateless builder — methods are pure functions over inputs."""

    def for_insert(
        self,
        *,
        case_id: int,
        audit_ctx: AuditContext | None,
        payload: dict[str, Any] | None = None,
    ) -> AuditPayload:
        ctx = _validate_audit_context(audit_ctx)
        return AuditPayload(
            audit_ctx=ctx,
            change_type=ChangeType.INSERT,
            case_id=case_id,
            case_id_snapshot=case_id,
            payload=dict(payload or {}),
        )

    def for_update(
        self,
        *,
        case_id: int,
        audit_ctx: AuditContext | None,
        field_name: str | None = None,
        old_value: str | None = None,
        new_value: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> AuditPayload:
        ctx = _validate_audit_context(audit_ctx)
        return AuditPayload(
            audit_ctx=ctx,
            change_type=ChangeType.UPDATE,
            case_id=case_id,
            case_id_snapshot=case_id,
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            payload=dict(payload or {}),
        )

    def for_soft_delete(
        self,
        *,
        case_id: int,
        audit_ctx: AuditContext | None,
        payload: dict[str, Any] | None = None,
    ) -> AuditPayload:
        ctx = _validate_audit_context(audit_ctx)
        return AuditPayload(
            audit_ctx=ctx,
            change_type=ChangeType.SOFT_DELETE,
            case_id=case_id,
            case_id_snapshot=case_id,
            payload=dict(payload or {}),
        )

    def for_restore(
        self,
        *,
        case_id: int,
        audit_ctx: AuditContext | None,
    ) -> AuditPayload:
        ctx = _validate_audit_context(audit_ctx)
        return AuditPayload(
            audit_ctx=ctx,
            change_type=ChangeType.RESTORE,
            case_id=case_id,
            case_id_snapshot=case_id,
        )

    def for_batch_update(
        self,
        *,
        case_ids: tuple[int, ...],
        audit_ctx: AuditContext | None,
        fields: dict[str, Any],
    ) -> tuple[AuditPayload, ...]:
        """Build one audit row per affected case in the batch."""
        ctx = _validate_audit_context(audit_ctx)
        return tuple(
            AuditPayload(
                audit_ctx=ctx,
                change_type=ChangeType.BATCH_UPDATE,
                case_id=case_id,
                case_id_snapshot=case_id,
                payload={'fields': dict(fields)},
            )
            for case_id in case_ids
        )

    def for_notify(
        self,
        *,
        case_id: int,
        audit_ctx: AuditContext | None,
    ) -> AuditPayload:
        ctx = _validate_audit_context(audit_ctx)
        return AuditPayload(
            audit_ctx=ctx,
            change_type=ChangeType.NOTIFY,
            case_id=case_id,
            case_id_snapshot=case_id,
        )


__all__ = ['AuditPayloadBuilder']
