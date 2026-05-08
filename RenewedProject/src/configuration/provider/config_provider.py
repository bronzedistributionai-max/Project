"""``ConfigProvider`` Protocol + ``DefaultConfigProvider`` concrete + event registration.

Per Configuration Architecture §7.1 + Phase 2 D-17.

Lifecycle Phase 9 instantiates the provider once and injects typed views
into consumer layers per Architecture §15 (boot flow).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from configuration.identity.identity_context_provider import (
    DefaultIdentityContextProvider,
    IdentityContextProvider,
)
from configuration.models.communication_config import (
    CommunicationConfig,
    ReadinessGateConfig,
)
from configuration.models.database_config import DatabaseConfig
from configuration.models.date_policy import DatePolicy
from configuration.models.local_machine_config import (
    LocalMachineConfig,
    StartupPreference,
)
from configuration.models.security_config import SecurityConfig
from configuration.models.services_config import ServicesConfig
from configuration.models.ui_settings_policy import SettingsPolicy
from configuration.role.default_profiles import Role, RoleProfile
from configuration.role.role_profile_registry import RoleProfileRegistry
from configuration.secrets.secret_provider import SecretProvider
from shared_primitives.events.delivery_policy import DeliveryPolicy

# Phase 1 imports for event registration.
from shared_primitives.events.event_names import EventNames
from shared_primitives.events.event_registry import (
    EventDefinition,
    EventRegistry,
    register_layer_events,
)

# ---------------------------------------------------------------------- #
# settings.changed event payload (per Phase 2 D-11)
# ---------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SettingsChangedPayload:
    """Payload for ``settings.changed`` event.

    Per Phase 2 02_decisions_log.md D-11.
    """

    generation: int
    key: str
    ownership: str  # 'local' | 'shared' | 'secret' (StrEnum value)


@dataclass(frozen=True, slots=True)
class TokenRotatedPayload:
    """Payload for ``token.rotated`` event (F-14 cache clear)."""

    rotation_reason: str
    user_hash: str | None = None


# ---------------------------------------------------------------------- #
# Configuration's EventDefinition entries
# ---------------------------------------------------------------------- #


_SETTINGS_CHANGED_DEFINITION = EventDefinition(
    event_name=EventNames.SETTINGS_CHANGED,
    payload_schema=SettingsChangedPayload,
    payload_schema_version=1,
    owner_layer='configuration',
    consumer_layers=('ui', 'services', 'communication', 'logging'),
    delivery_policy=DeliveryPolicy.SYNC_LOCAL,
    redaction_classification='safe',
    is_committed_state=True,
    is_cross_process=True,
)


_TOKEN_ROTATED_DEFINITION = EventDefinition(
    event_name=EventNames.TOKEN_ROTATED,
    payload_schema=TokenRotatedPayload,
    payload_schema_version=1,
    owner_layer='configuration',
    consumer_layers=('communication', 'logging'),
    delivery_policy=DeliveryPolicy.SYNC_LOCAL,
    redaction_classification='redacted',  # user_hash is a tokenized field
    is_committed_state=True,
    is_cross_process=True,
)


CONFIGURATION_EVENT_DEFINITIONS: tuple[EventDefinition, ...] = (
    _SETTINGS_CHANGED_DEFINITION,
    _TOKEN_ROTATED_DEFINITION,
)


def register_configuration_events(registry: EventRegistry) -> None:
    """Register Configuration's owned events with the Cross-Cutting registry.

    Called by Lifecycle Phase 9 composition root after constructing the
    Cross-Cutting ``EventRegistry``. Per Phase 1 D-08: Cross-Cutting
    self-published events are registered eagerly; layer-owned events
    register at layer bootstrap.
    """
    register_layer_events(registry, CONFIGURATION_EVENT_DEFINITIONS)


# ---------------------------------------------------------------------- #
# ConfigProvider Protocol + concrete
# ---------------------------------------------------------------------- #


@runtime_checkable
class ConfigProvider(Protocol):
    """Top-level Configuration facade per Architecture §7.1.

    Composes Registry + stores + secrets + identity → typed views consumed
    by every downstream layer.
    """

    def get_database_config(self) -> DatabaseConfig: ...
    def get_communication_config(self) -> CommunicationConfig: ...
    def get_local_machine_config(self) -> LocalMachineConfig: ...
    def get_security_config(self) -> SecurityConfig: ...
    def get_role_profile(self) -> RoleProfile: ...
    def get_startup_preference(self) -> StartupPreference: ...
    def get_settings_policy(self, role: Role) -> SettingsPolicy: ...
    def get_date_policy(self) -> DatePolicy: ...
    def get_readiness_gate_config(self) -> ReadinessGateConfig: ...
    def get_services_config(self) -> ServicesConfig: ...
    def get_secret_provider(self) -> SecretProvider: ...
    def get_identity_context_provider(self) -> IdentityContextProvider: ...


class DefaultConfigProvider:
    """Default ``ConfigProvider`` concrete.

    Phase 2 ships a minimal composition that:
    - Holds an injected ``LocalMachineConfig`` (loaded from
      ``LocalMachineConfigStore.load()``).
    - Holds the role profile resolved from ``LocalMachineConfig.role``.
    - Holds the injected ``SecretProvider``.
    - Composes typed views on demand.

    Lifecycle Phase 9 will subclass / extend with caching, generation
    counters, and `Eventing` cross-process bridging once Communication
    SSE lands (Phase 7).
    """

    def __init__(
        self,
        *,
        local_machine_config: LocalMachineConfig,
        role_profile_registry: RoleProfileRegistry,
        secret_provider: SecretProvider,
        security_config: SecurityConfig | None = None,
        services_config: ServicesConfig | None = None,
        date_policy: DatePolicy | None = None,
        readiness_gate_config: ReadinessGateConfig | None = None,
        identity_context_provider: IdentityContextProvider | None = None,
    ) -> None:
        self._local = local_machine_config
        self._role_registry = role_profile_registry
        self._secret_provider = secret_provider
        self._security_config = security_config or SecurityConfig()
        self._services_config = services_config or ServicesConfig()
        self._readiness_gate_config = readiness_gate_config or ReadinessGateConfig()
        # DatePolicy default uses Registry default tuple.
        self._date_policy = date_policy or DatePolicy(
            format_priority=(
                'DD/MM/YYYY',
                'DD-MM-YYYY',
                'YYYY-MM-DD',
                'DD MMM YYYY',
                'DD MMMM YYYY',
                'EXCEL_SERIAL',
            ),
        )
        self._identity_provider = identity_context_provider or DefaultIdentityContextProvider()

    # ----------------------------------------------------------------- #
    # ConfigProvider Protocol implementation
    # ----------------------------------------------------------------- #

    def get_database_config(self) -> DatabaseConfig:
        password = self._secret_provider.get('database.password', required=True)
        return DatabaseConfig(
            host=self._local.database_host,
            port=self._local.database_port,
            database=self._local.database_name,
            user=self._local.database_user,
            password=password,
        )

    def get_communication_config(self) -> CommunicationConfig:
        # Bearer token is required for server + client roles.
        bearer_token = None
        if self._local.role in (Role.SERVER, Role.CLIENT):
            bearer_token = self._secret_provider.get('auth.bearer_token', required=True)
        return CommunicationConfig(
            role=self._local.role,
            server_url=self._local.client_server_url,
            fingerprint=self._local.client_fingerprint,
            bind_host=self._local.server_bind_host,
            bind_port=self._local.server_bind_port,
            tls_required=self._security_config.tls_required,
            bearer_token=bearer_token,
            readiness_gate=self._readiness_gate_config,
        )

    def get_local_machine_config(self) -> LocalMachineConfig:
        return self._local

    def get_security_config(self) -> SecurityConfig:
        return self._security_config

    def get_role_profile(self) -> RoleProfile:
        return self._role_registry.get(self._local.role)

    def get_startup_preference(self) -> StartupPreference:
        return self._local.startup_preference

    def get_settings_policy(self, role: Role) -> SettingsPolicy:
        # Phase 2 ships a minimal SettingsPolicy. Full UI form generation
        # from Registry metadata lands in Phase 8 (UI compose) — this is
        # the Protocol-only deliverable.
        return SettingsPolicy(current_role=role)

    def get_date_policy(self) -> DatePolicy:
        return self._date_policy

    def get_readiness_gate_config(self) -> ReadinessGateConfig:
        return self._readiness_gate_config

    def get_services_config(self) -> ServicesConfig:
        return self._services_config

    def get_secret_provider(self) -> SecretProvider:
        return self._secret_provider

    def get_identity_context_provider(self) -> IdentityContextProvider:
        return self._identity_provider
