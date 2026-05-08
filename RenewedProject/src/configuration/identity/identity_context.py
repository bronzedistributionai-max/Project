"""``IdentityContext`` Pydantic frozen model + factories.

Per Configuration Architecture §6.4.1 + Blueprint §8 (canonical — Batch 7).

CRITICAL invariants:
- ``frozen=True`` → mutation raises.
- ``actor`` field name (NOT ``user``) per Batch 7 alignment.
- ``correlation_id`` REQUIRED at construction.
- ``request_id`` REQUIRED at construction.
- Factories: ``from_communication`` (RPC boundary) + ``from_system``
  (Lifecycle / scheduler / DR-drill jobs).
- Validation per §8.3: actor sanitized + non-empty + ≤256 chars; ip valid
  IPv4/IPv6 or None; scope must be in ``RoleProfile.allowed_scopes``.
"""

from __future__ import annotations

import ipaddress
import re
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, field_validator

from configuration.errors import (
    ActorSanitizationError,
    InvalidScopeError,
    MissingCorrelationIdError,
    MissingScopeError,
)
from configuration.identity.actor_kind import ActorKind
from configuration.identity.identity_source import IdentitySource
from configuration.role.default_profiles import Role

if TYPE_CHECKING:
    from configuration.role.default_profiles import RoleProfile


# ---------------------------------------------------------------------- #
# Sanitization (per Blueprint §8.3 + current ``_sanitize_caller_user``)
# ---------------------------------------------------------------------- #

# Conservative allow-list: letters, digits, dot, dash, underscore, at-sign,
# colon (for scoped identifiers like ``user@example.com:trademarks``), and
# Unicode word characters. Reject control chars + path separators.
_ACTOR_FORBIDDEN = re.compile(r'[\x00-\x1f\x7f/\\<>|*?\";]')
_ACTOR_MAX_LEN = 256


def _sanitize_actor(value: str) -> str:
    """Sanitize the ``actor`` value per Blueprint §8.3 + §14.1.

    Raises:
        ActorSanitizationError: if the value contains forbidden characters
            or is empty / too long.
    """
    if not isinstance(value, str):
        raise ActorSanitizationError(f'actor must be a string; got {type(value).__name__}')
    stripped = value.strip()
    if not stripped:
        raise ActorSanitizationError('actor must not be empty after stripping')
    if len(stripped) > _ACTOR_MAX_LEN:
        raise ActorSanitizationError(f'actor length {len(stripped)} exceeds max {_ACTOR_MAX_LEN}')
    if _ACTOR_FORBIDDEN.search(stripped):
        raise ActorSanitizationError(
            'actor contains forbidden characters (control / path separators / shell metacharacters)'
        )
    return stripped


def _validate_ip(value: str | None) -> str | None:
    """Validate an IP value as IPv4 / IPv6 string OR None.

    Returns the canonical normalized form on success.

    Raises:
        ValueError: if the value is non-empty but not a valid IP.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f'ip must be a string or None; got {type(value).__name__}')
    if not value:
        return None
    try:
        # ipaddress accepts both IPv4 + IPv6.
        ip_obj = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ValueError(f'ip {value!r} is not a valid IPv4/IPv6 address') from exc
    return str(ip_obj)


# ---------------------------------------------------------------------- #
# IdentityContext
# ---------------------------------------------------------------------- #


class IdentityContext(BaseModel):
    """Frozen typed identity context.

    Source: Configuration Architecture §6.4.1 + Blueprint §8.1.

    Attributes:
        actor: Sanitized actor identifier (1-256 chars). Renamed from prior
            ``user`` per Batch 7 / Database §12.1.8 audit alignment.
        actor_kind: Classifies the actor (USER / SYSTEM / SCHEDULER / etc.).
            Distinct from ``RoleProfile.name`` (the process role).
        scope: Workspace scope (validated against ``RoleProfile.allowed_scopes``).
            ``'*'`` allowed only via explicit caller intent (NOT defaulted).
        ip: IPv4/IPv6 string for RPC path; ``None`` for local UI / scheduler /
            SYSTEM jobs.
        request_id: REQUIRED. RPC: from header; SYSTEM: ``system:<job-name>:<run-id>``.
        correlation_id: REQUIRED. Cross-process tracing id; defaults to
            request_id at boundary unless an upstream correlation already exists.
        role: The active deployment role (standalone / server / client).
        token_id: Optional token registry ID for audit attribution; ``None``
            for SYSTEM identities.
        source: Optional observability annotation (rpc / local_ui / system /
            scheduler / maintenance). NOT used for authorization decisions.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    actor: str = Field(min_length=1, max_length=_ACTOR_MAX_LEN)
    actor_kind: ActorKind
    scope: str = Field(min_length=1)
    ip: str | None = None
    request_id: str = Field(min_length=1)
    correlation_id: str = Field(min_length=1)
    role: Role
    token_id: str | None = None
    source: IdentitySource | None = None

    # ------------------------------------------------------------------ #
    # Field validators
    # ------------------------------------------------------------------ #

    @field_validator('actor', mode='before')
    @classmethod
    def _sanitize_actor_field(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ActorSanitizationError(f'actor must be a string; got {type(value).__name__}')
        return _sanitize_actor(value)

    @field_validator('ip', mode='before')
    @classmethod
    def _validate_ip_field(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f'ip must be a string or None; got {type(value).__name__}')
        return _validate_ip(value)

    @field_validator('scope', mode='before')
    @classmethod
    def _validate_scope_field(cls, value: object) -> str:
        if not isinstance(value, str):
            raise MissingScopeError(f'scope must be a non-empty string; got {type(value).__name__}')
        if not value.strip():
            raise MissingScopeError('scope must not be empty / whitespace-only')
        return value

    @field_validator('correlation_id', mode='before')
    @classmethod
    def _validate_correlation_id_field(cls, value: object) -> str:
        if not isinstance(value, str) or not value:
            raise MissingCorrelationIdError(
                'correlation_id is required and must be a non-empty string'
            )
        return value

    # ------------------------------------------------------------------ #
    # Factories
    # ------------------------------------------------------------------ #

    @classmethod
    def from_communication(
        cls,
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
        """Construct from Communication request middleware.

        Per Blueprint §8.4: Communication middleware reads
        ``X-Caller-User`` / ``X-Caller-Scope`` / ``X-Request-ID`` /
        ``X-Correlation-ID`` headers and builds the identity. If
        ``correlation_id`` is absent, defaults to ``request_id``
        (single-request chain).

        Args:
            actor: Caller identifier (sanitized internally).
            actor_kind: ``ActorKind.USER`` for RPC-from-UI, ``ActorKind.RPC_CALLER``
                for server-to-server, ``ActorKind.API_TOKEN`` for token-only auth.
            scope: Workspace scope (REQUIRED — fail-closed F-003).
            ip: Client IP (canonical IPv4/IPv6).
            request_id: From ``X-Request-ID`` header (required).
            correlation_id: From ``X-Correlation-ID`` header. Defaults to
                ``request_id`` if ``None``.
            role: Active deployment role.
            token_id: Optional token registry ID for audit attribution.
        """
        return cls(
            actor=actor,
            actor_kind=actor_kind,
            scope=scope,
            ip=ip,
            request_id=request_id,
            correlation_id=correlation_id if correlation_id else request_id,
            role=role,
            token_id=token_id,
            source=IdentitySource.RPC,
        )

    @classmethod
    def from_system(
        cls,
        *,
        scope: str,
        job_name: str,
        run_id: str,
        role: Role,
        actor_kind: ActorKind = ActorKind.SYSTEM,
        source: IdentitySource = IdentitySource.SYSTEM,
    ) -> IdentityContext:
        """Construct a SYSTEM identity for Lifecycle / scheduler / DR-drill jobs.

        Per Blueprint §8.5: ``actor='SYSTEM'``, ``ip=None``, deterministic
        ``request_id`` and ``correlation_id`` minted as
        ``'system:<job-name>:<run-id>'``.

        Args:
            scope: Active workspace scope (or a documented system scope).
            job_name: Logical job identifier (e.g. ``'auto_backup'``).
            run_id: Per-run identifier (e.g. ISO timestamp or run counter).
            role: Active deployment role.
            actor_kind: ``ActorKind.SYSTEM`` (default), ``ActorKind.SCHEDULER``,
                or ``ActorKind.MAINTENANCE`` per the job category.
            source: ``IdentitySource.SYSTEM`` (default), ``SCHEDULER``, or
                ``MAINTENANCE`` per category.

        Returns:
            Frozen ``IdentityContext`` with ``actor='SYSTEM'`` and a
            deterministic correlation id.
        """
        deterministic_id = f'system:{job_name}:{run_id}'
        return cls(
            actor='SYSTEM',
            actor_kind=actor_kind,
            scope=scope,
            ip=None,
            request_id=deterministic_id,
            correlation_id=deterministic_id,
            role=role,
            token_id=None,
            source=source,
        )

    # ------------------------------------------------------------------ #
    # Validation against role profile (called by composition root)
    # ------------------------------------------------------------------ #

    def validate_against_role_profile(self, profile: RoleProfile) -> None:
        """Verify ``self.scope`` is in ``profile.allowed_scopes``.

        Per Blueprint §8.3: ``scope`` MUST be in ``RoleProfile.allowed_scopes``.
        ``'*'`` is allowed only when explicitly opted-in by the caller (e.g.
        admin search across scopes); the wildcard is NOT validated against
        ``allowed_scopes``.

        Raises:
            InvalidScopeError: if ``self.scope`` is not allowed for the role.
        """
        if self.scope == '*':
            return  # explicit cross-scope intent; caller takes responsibility
        if self.scope not in profile.allowed_scopes:
            raise InvalidScopeError(
                f"scope {self.scope!r} is not in {profile.name.value!r} role's "
                f'allowed_scopes {profile.allowed_scopes!r}'
            )
