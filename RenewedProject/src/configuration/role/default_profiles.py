"""3 first-impl ``RoleProfile`` instances + ``Role`` enum.

Per Configuration Blueprint §9.2 (Standalone) + §9.3 (Server) + §9.4 (Client).
Adding a 4th profile = add ``Role`` enum value + add a new ``RoleProfile``
constant + register in ``RoleProfileRegistry`` per Blueprint §9.13 — zero
``if role == 'X'`` code branches required.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from configuration.role.capability import Capability


class Role(StrEnum):
    """Closed-list of deployment roles per Architecture §6.5 + Blueprint §9.

    The role describes the *deployment role of the process* (standalone /
    server / client). It is distinct from ``ActorKind`` which describes the
    *actor* on whose behalf a request is acting (USER / SYSTEM / SCHEDULER /
    etc.) per Configuration §6.4.1.
    """

    STANDALONE = 'standalone'
    SERVER = 'server'
    CLIENT = 'client'


# ---------------------------------------------------------------------- #
# Sub-types embedded in RoleProfile
# ---------------------------------------------------------------------- #


class PathPolicy(BaseModel):
    """Path policy declared per role.

    Per Blueprint §9.7: ``required_dirs`` MUST exist before boot;
    ``writable_dirs`` are where Configuration writes; ``staging_dirs``
    are where Services write.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    required_dirs: tuple[str, ...] = Field(
        default_factory=tuple,
        description='Directories that must exist before boot continues.',
    )
    writable_dirs: tuple[str, ...] = Field(
        default_factory=tuple,
        description='Directories where Configuration is allowed to write.',
    )
    staging_dirs: tuple[str, ...] = Field(
        default_factory=tuple,
        description='Directories where Services write staged uploads / exports.',
    )


class StartupBehavior(BaseModel):
    """Startup behavior per role (Blueprint §9.8)."""

    model_config = ConfigDict(frozen=True, strict=True)

    auto_start_supported: bool = Field(
        default=False,
        description='Role permits HKCU\\Run auto-start integration.',
    )
    auto_start_default: bool = Field(
        default=False,
        description='Default value for ``StartupPreference.enabled`` for this role.',
    )


class CommunicationBehavior(BaseModel):
    """Communication behavior per role (Blueprint §9.9).

    The ``mode`` value determines whether Communication binds an RPC
    server (``server``), connects to a remote server (``client``), or
    is disabled entirely (``none`` for ``standalone``).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    mode: str = Field(description="One of: 'none' / 'server' / 'client'.")
    requires_token: bool = Field(
        default=False, description='Role requires bearer token verification.'
    )
    requires_tls: bool = Field(
        default=True,
        description='F-26 invariant — TLS required by default; plaintext only via explicit override.',
    )

    @field_validator('mode')
    @classmethod
    def _validate_mode(cls, value: str) -> str:
        if value not in ('none', 'server', 'client'):
            raise ValueError(f"mode must be 'none' / 'server' / 'client'; got {value!r}")
        return value


class DatabaseBehavior(BaseModel):
    """Database behavior per role (Blueprint §9.10).

    ``mode='none'`` = client mode (no local Database; all DB access via RPC).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    mode: str = Field(description="One of: 'local' / 'remote' / 'none'.")

    @field_validator('mode')
    @classmethod
    def _validate_mode(cls, value: str) -> str:
        if value not in ('local', 'remote', 'none'):
            raise ValueError(f"mode must be 'local' / 'remote' / 'none'; got {value!r}")
        return value


# ---------------------------------------------------------------------- #
# RoleProfile
# ---------------------------------------------------------------------- #


class RoleProfile(BaseModel):
    """Declarative role profile.

    Per Blueprint §9.1: each role declares its required settings, secrets,
    path policy, startup / communication / database behavior, allowed
    scopes, and capability set.

    Source: Architecture §6.5; Blueprint §9.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    name: Role = Field(description='The deployment role.')
    required_settings: tuple[str, ...] = Field(
        default_factory=tuple,
        description='Registry keys required for this role.',
    )
    required_secrets: tuple[str, ...] = Field(
        default_factory=tuple,
        description='SecretProvider keys required for this role.',
    )
    path_policy: PathPolicy = Field(default_factory=PathPolicy)
    startup_behavior: StartupBehavior = Field(default_factory=StartupBehavior)
    communication_behavior: CommunicationBehavior
    database_behavior: DatabaseBehavior
    allowed_scopes: tuple[str, ...] = Field(
        description="Workspace scopes this role may access (e.g. ('trademarks', 'law'))."
    )
    capabilities: frozenset[Capability] = Field(
        description='Capabilities granted to this role (capability-flag-driven behavior).'
    )

    def has(self, capability: Capability) -> bool:
        """Return True iff this role grants ``capability``."""
        return capability in self.capabilities


# ---------------------------------------------------------------------- #
# 3 first-impl profiles (Blueprint §9.2 / §9.3 / §9.4)
# ---------------------------------------------------------------------- #

# Default allowed scopes per Layer Map (Configuration Blueprint §9.2 +
# Phase 2 02_decisions_log.md D-15).
_DEFAULT_ALLOWED_SCOPES: tuple[str, ...] = ('trademarks', 'law')


STANDALONE_PROFILE: RoleProfile = RoleProfile(
    name=Role.STANDALONE,
    required_settings=(
        'database.host',
        'database.port',
        'database.database',
        'database.user',
    ),
    required_secrets=('database.password',),
    path_policy=PathPolicy(
        required_dirs=('data',),
        writable_dirs=('data', 'backups'),
        staging_dirs=('_staging',),
    ),
    startup_behavior=StartupBehavior(auto_start_supported=True, auto_start_default=False),
    communication_behavior=CommunicationBehavior(
        mode='none', requires_token=False, requires_tls=True
    ),
    database_behavior=DatabaseBehavior(mode='local'),
    allowed_scopes=_DEFAULT_ALLOWED_SCOPES,
    capabilities=frozenset(
        {
            Capability.LOCAL_UI,
            Capability.BACKUP_OPS,
            Capability.MIGRATIONS,
            Capability.SCHEDULED_JOBS,
            Capability.NOTIFICATION_DISPATCH,
        }
    ),
)


SERVER_PROFILE: RoleProfile = RoleProfile(
    name=Role.SERVER,
    required_settings=(
        'database.host',
        'database.port',
        'database.database',
        'database.user',
        'server.bind_host',
        'server.bind_port',
    ),
    required_secrets=('database.password', 'auth.bearer_token'),
    path_policy=PathPolicy(
        required_dirs=('data',),
        writable_dirs=('data', 'backups'),
        staging_dirs=('_staging',),
    ),
    startup_behavior=StartupBehavior(auto_start_supported=True, auto_start_default=True),
    communication_behavior=CommunicationBehavior(
        mode='server', requires_token=True, requires_tls=True
    ),
    database_behavior=DatabaseBehavior(mode='local'),
    allowed_scopes=_DEFAULT_ALLOWED_SCOPES,
    capabilities=frozenset(
        {
            Capability.LOCAL_UI,
            Capability.BACKUP_OPS,
            Capability.MIGRATIONS,
            Capability.RPC_SERVER,
            Capability.LAN_DISCOVERY,
            Capability.MULTI_CLIENT,
            Capability.SCHEDULED_JOBS,
            Capability.NOTIFICATION_DISPATCH,
        }
    ),
)


CLIENT_PROFILE: RoleProfile = RoleProfile(
    name=Role.CLIENT,
    required_settings=('client.server_url', 'client.fingerprint'),
    required_secrets=('auth.bearer_token',),
    path_policy=PathPolicy(
        required_dirs=(),
        writable_dirs=(),
        staging_dirs=('_staging',),  # local upload staging before server-side ingest
    ),
    startup_behavior=StartupBehavior(auto_start_supported=True, auto_start_default=False),
    communication_behavior=CommunicationBehavior(
        mode='client', requires_token=True, requires_tls=True
    ),
    database_behavior=DatabaseBehavior(mode='none'),
    allowed_scopes=_DEFAULT_ALLOWED_SCOPES,
    capabilities=frozenset(
        {
            Capability.LOCAL_UI,
            Capability.RPC_CLIENT,
            Capability.NOTIFICATION_DISPATCH,
        }
    ),
)


DEFAULT_PROFILES: tuple[RoleProfile, ...] = (
    STANDALONE_PROFILE,
    SERVER_PROFILE,
    CLIENT_PROFILE,
)
