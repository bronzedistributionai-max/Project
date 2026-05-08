"""``AuditContext`` Pydantic frozen model + canonical ``from_identity`` constructor.

Per Configuration Architecture §6.4.2 + Blueprint §8a (canonical — Batch 7).

CRITICAL: ``AuditContext`` is the **subset** of ``IdentityContext`` that is
durable in ``history_log`` audit rows. The ONLY allowed constructor path
is ``AuditContext.from_identity(identity_ctx, operation: str)``. The
following constructor paths are FORBIDDEN per Database §12.1.8 +
RCG-003 / F-013:
- ``AuditContext.from_communication_context()`` — REMOVED.
- ``AuditContext.from_context_var()`` — REMOVED.
- Direct construction inside Database / Repository / BL / UI.
- Best-effort fabrication ``AuditContext(actor='User', ip=None, ...)``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from configuration.identity.actor_kind import ActorKind
from configuration.identity.identity_context import (
    IdentityContext,
    _sanitize_actor,
    _validate_ip,
)


class AuditContext(BaseModel):
    """Frozen typed audit context — subset of ``IdentityContext``.

    Attributes:
        actor: Same as ``IdentityContext.actor``.
        actor_kind: Same enum.
        ip: Same.
        scope: Same.
        correlation_id: Carried verbatim from ``IdentityContext.correlation_id``.
        request_id: Carried verbatim from ``IdentityContext.request_id``.

    Source: Configuration Architecture §6.4.2 + Blueprint §8a.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    actor: str = Field(min_length=1, max_length=256)
    actor_kind: ActorKind
    ip: str | None = None
    scope: str = Field(min_length=1)
    correlation_id: str = Field(min_length=1)
    request_id: str = Field(min_length=1)

    @classmethod
    def from_identity(
        cls,
        identity_ctx: IdentityContext,
        *,
        operation: str,
    ) -> AuditContext:
        """The ONLY canonical constructor for ``AuditContext``.

        Per Blueprint §8a.4: Application Service derives ``AuditContext``
        from explicit ``IdentityContext`` and passes ``audit_ctx`` to
        Repository methods. Database NEVER reads ContextVar; missing
        ``audit_ctx`` raises ``MissingAuditContextError`` (fail-close).

        Args:
            identity_ctx: The frozen ``IdentityContext`` from which to derive.
            operation: Logical operation name (e.g. ``'case.update'``).
                Recorded by the caller for its own logging / observability;
                NOT a field on ``AuditContext`` (operation is per-write,
                AuditContext travels with the request).

        Returns:
            Frozen ``AuditContext`` with all six fields populated from
            ``identity_ctx``.

        Raises:
            ValidationError: if any required field is empty (defensive guard;
                ``IdentityContext`` validation already prevents this case).
        """
        # Re-sanitize as defensive depth-of-validation (in case identity_ctx
        # was somehow tampered with — frozen dataclass guards against this
        # at the type level, but defense-in-depth is cheap).
        sanitized_actor = _sanitize_actor(identity_ctx.actor)
        validated_ip = _validate_ip(identity_ctx.ip)
        return cls(
            actor=sanitized_actor,
            actor_kind=identity_ctx.actor_kind,
            ip=validated_ip,
            scope=identity_ctx.scope,
            correlation_id=identity_ctx.correlation_id,
            request_id=identity_ctx.request_id,
        )
