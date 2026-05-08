"""Service-layer identity context (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §3 +
Configuration Blueprint §17.4 (IdentityContext canonical shape — Phase 2).

Service-layer projection of the Phase 2 ``configuration.identity.IdentityContext``:

- Carries the fields services need (``scope``, ``actor``, ``role_name``,
  ``correlation_id``, ``request_id``).
- Carries the propagated ``AuditContext`` for downstream auditing
  (Phase 4 repositories require it on writes).
- Does NOT carry secrets or any device-bound credential.

The Phase 2 ``IdentityContext`` field shape (verified 2026-05-08) is:

    actor: str               # acting user / system identifier
    actor_kind: ActorKind    # enum
    scope: str               # workspace / data scope
    ip: str | None
    request_id: str
    correlation_id: str
    role: Role               # enum (Role.STANDALONE / Role.SERVER / Role.CLIENT)
    token_id: str | None
    source: IdentitySource | None
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from configuration.identity import AuditContext, IdentityContext


@_dc(frozen=True, slots=True)
class ServiceIdentityContext:
    """Service-level identity context.

    Per Services & Jobs Architecture §3 + Configuration Blueprint §17.4.

    Attributes:
        scope: Active scope (workspace / data scope) identifier.
        actor: Acting actor identifier (user-id or system-actor name).
        actor_kind: Stable kind enum value (string repr — services don't
            import the Phase 2 enum at runtime).
        role_name: Active role name (e.g. ``'standalone'``, ``'server'``,
            ``'client'``).
        correlation_id: Cross-layer correlation identifier (Phase 1).
        request_id: Per-request identifier (sub-correlation; one
            correlation_id may have multiple request_ids).
        audit_context: Phase 2 ``AuditContext`` for repository write audit.
            Stored as ``object`` to avoid runtime import; consumer (Phase 4
            repository) accepts via duck-typed attribute access.
    """

    scope: str
    actor: str
    actor_kind: str
    role_name: str
    correlation_id: str
    request_id: str
    audit_context: object  # AuditContext (avoid runtime import)


def from_phase2_identity(
    identity: IdentityContext,
    audit: AuditContext,
) -> ServiceIdentityContext:
    """Construct a ``ServiceIdentityContext`` from Phase 2 typed identity.

    Per Phase 2 ``configuration.identity.IdentityContext`` canonical shape +
    Phase 6 D-02 (sub-package layout).
    """
    return ServiceIdentityContext(
        scope=identity.scope,
        actor=identity.actor,
        actor_kind=str(identity.actor_kind.value),
        role_name=str(identity.role.value),
        correlation_id=identity.correlation_id,
        request_id=identity.request_id,
        audit_context=audit,
    )


__all__ = [
    'ServiceIdentityContext',
    'from_phase2_identity',
]
