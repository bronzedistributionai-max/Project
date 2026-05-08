"""``IdentityContextProvider`` Protocol + ``DefaultIdentityContextProvider``.

Per Configuration Architecture §7.4 + Blueprint §8.4-§8.5.

The Provider exposes the construction factories so consumers (Communication
middleware, Lifecycle scheduler) can construct identities without knowing
the underlying validation / sanitization rules.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from configuration.identity.actor_kind import ActorKind
from configuration.identity.identity_context import IdentityContext
from configuration.identity.identity_source import IdentitySource
from configuration.role.default_profiles import Role


@runtime_checkable
class IdentityContextProvider(Protocol):
    """Protocol for constructing ``IdentityContext`` instances.

    Source: Architecture §7.4 (IdentityContextProvider).
    """

    def from_communication(
        self,
        *,
        actor: str,
        actor_kind: ActorKind,
        scope: str,
        ip: str | None,
        request_id: str,
        correlation_id: str | None,
        role: Role,
        token_id: str | None = None,
    ) -> IdentityContext:
        """Build identity from Communication request metadata."""
        ...

    def from_system(
        self,
        *,
        scope: str,
        job_name: str,
        run_id: str,
        role: Role,
        actor_kind: ActorKind = ActorKind.SYSTEM,
        source: IdentitySource = IdentitySource.SYSTEM,
    ) -> IdentityContext:
        """Build SYSTEM identity for Lifecycle / scheduler / DR-drill jobs."""
        ...


class DefaultIdentityContextProvider:
    """Default ``IdentityContextProvider`` concrete.

    Delegates to ``IdentityContext.from_communication`` / ``from_system``
    classmethods. Stateless — safe to share across threads.
    """

    def from_communication(
        self,
        *,
        actor: str,
        actor_kind: ActorKind,
        scope: str,
        ip: str | None,
        request_id: str,
        correlation_id: str | None,
        role: Role,
        token_id: str | None = None,
    ) -> IdentityContext:
        return IdentityContext.from_communication(
            actor=actor,
            actor_kind=actor_kind,
            scope=scope,
            ip=ip,
            request_id=request_id,
            correlation_id=correlation_id,
            role=role,
            token_id=token_id,
        )

    def from_system(
        self,
        *,
        scope: str,
        job_name: str,
        run_id: str,
        role: Role,
        actor_kind: ActorKind = ActorKind.SYSTEM,
        source: IdentitySource = IdentitySource.SYSTEM,
    ) -> IdentityContext:
        return IdentityContext.from_system(
            scope=scope,
            job_name=job_name,
            run_id=run_id,
            role=role,
            actor_kind=actor_kind,
            source=source,
        )
