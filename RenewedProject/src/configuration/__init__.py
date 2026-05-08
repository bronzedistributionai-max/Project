"""Configuration & Identity layer — public surface re-exports.

Per Configuration Architecture (full) + Blueprint (full).

This package owns:
- Configuration schema (`SettingsDefinitionRegistry`).
- Typed configuration models (Pydantic v2 `BaseModel` subclasses).
- Local-machine config storage (atomic write + JSON).
- Secrets storage (`SecretProvider` — DPAPI / Fernet; plaintext PROHIBITED for required).
- Role profiles (`RoleProfile` declarative registry).
- Identity context (`IdentityContext` + `AuditContext` per Batch 7 canonical shape).
- Cross-layer Protocol contracts (Steps 7 / 8 / 10 / 11 / 12 — concretes
  in consumer phases).
- Config migration framework (forward-only + backup-before-migrate).
- Single-process cache invalidation (synchronous post-write hooks +
  generation counters; cross-process via Phase 7 SSE).
- First-run flow state machine (no late-wizard restart per MAIN-11 retired).

Source: `layers/06_configuration_and_identity/future/00_*.md` +
`layers/06_configuration_and_identity/future/01_*.md`.
"""

from __future__ import annotations

from configuration.contracts import (
    ConfigWriteAPI,
    DatabaseConfigProvider,
    ServicesConfigProvider,
    SettingsPolicyProvider,
    SettingsStorageEntry,
    SettingsStorageRepository,
    TokenProvider,
    WriteResult,
)
from configuration.errors import (
    ActorSanitizationError,
    ConfigError,
    ConfigSchemaVersionMismatch,
    ConfigurationCorruptError,
    ConfigurationError,
    InvalidScopeError,
    MigrationFailedError,
    MissingAuditContextError,
    MissingCorrelationIdError,
    MissingScopeError,
    OutOfRangeError,
    PlaintextRequiredSecretError,
    RoleResolutionError,
    SecretBackendError,
    SecretCorruptedError,
    SecretError,
    SecretUnavailableError,
    StorageUnavailableError,
    UndefinedSettingError,
    UnknownRoleError,
    ValidationError,
    WrongStorageError,
    WrongTypeError,
)
from configuration.identity import (
    ActorKind,
    AuditContext,
    DefaultIdentityContextProvider,
    IdentityContext,
    IdentityContextProvider,
    IdentitySource,
)
from configuration.models import (
    BackupConfig,
    CommunicationConfig,
    ConnectionProfile,
    DatabaseConfig,
    DatePolicy,
    ExcelDateHandling,
    ImportConfig,
    LocalMachineConfig,
    MonthLocale,
    NotificationConfig,
    NotificationPolicy,
    RateLimitsConfig,
    ReadinessGateConfig,
    SchedulerConfig,
    SecurityConfig,
    ServicesConfig,
    SettingDefinitionView,
    SettingsPolicy,
    StartupPreference,
    ThresholdPolicy,
    TimeoutsConfig,
)
from configuration.provider import (
    ConfigProvider,
    DefaultConfigProvider,
    register_configuration_events,
)
from configuration.registry import (
    DEFAULT_DEFINITIONS,
    Ownership,
    SettingDefinition,
    SettingsDefinitionRegistry,
    UiVisibility,
    build_default_registry,
    get_default_settings_registry,
)
from configuration.role import (
    CLIENT_PROFILE,
    SERVER_PROFILE,
    STANDALONE_PROFILE,
    Capability,
    Role,
    RoleProfileRegistry,
    get_default_role_profile_registry,
)
from configuration.secrets import (
    DefaultSecretProvider,
    EntropyManager,
    FernetBackend,
    SecretBackend,
    SecretProvider,
    SecretValue,
    create_default_secret_provider,
    default_entropy_path,
)
from configuration.stores import LocalMachineConfigStore, default_local_config_path

__all__ = [
    # ---- Errors ----
    'ConfigurationError',
    'ConfigError',
    'ConfigSchemaVersionMismatch',
    'ConfigurationCorruptError',
    'UndefinedSettingError',
    'OutOfRangeError',
    'WrongTypeError',
    'WrongStorageError',
    'ValidationError',
    'MissingScopeError',
    'InvalidScopeError',
    'ActorSanitizationError',
    'MissingCorrelationIdError',
    'MissingAuditContextError',
    'SecretError',
    'SecretUnavailableError',
    'SecretBackendError',
    'SecretCorruptedError',
    'PlaintextRequiredSecretError',
    'MigrationFailedError',
    'UnknownRoleError',
    'RoleResolutionError',
    'StorageUnavailableError',
    # ---- Registry ----
    'Ownership',
    'UiVisibility',
    'SettingDefinition',
    'SettingsDefinitionRegistry',
    'DEFAULT_DEFINITIONS',
    'build_default_registry',
    'get_default_settings_registry',
    # ---- Role ----
    'Role',
    'Capability',
    'RoleProfileRegistry',
    'STANDALONE_PROFILE',
    'SERVER_PROFILE',
    'CLIENT_PROFILE',
    'get_default_role_profile_registry',
    # ---- Identity ----
    'ActorKind',
    'IdentitySource',
    'IdentityContext',
    'AuditContext',
    'IdentityContextProvider',
    'DefaultIdentityContextProvider',
    # ---- Models ----
    'DatabaseConfig',
    'CommunicationConfig',
    'ConnectionProfile',
    'RateLimitsConfig',
    'TimeoutsConfig',
    'ReadinessGateConfig',
    'LocalMachineConfig',
    'StartupPreference',
    'SecurityConfig',
    'ImportConfig',
    'BackupConfig',
    'SchedulerConfig',
    'NotificationConfig',
    'NotificationPolicy',
    'ThresholdPolicy',
    'ServicesConfig',
    'DatePolicy',
    'ExcelDateHandling',
    'MonthLocale',
    'SettingsPolicy',
    'SettingDefinitionView',
    # ---- Stores ----
    'LocalMachineConfigStore',
    'default_local_config_path',
    # ---- Secrets ----
    'SecretBackend',
    'SecretProvider',
    'SecretValue',
    'DefaultSecretProvider',
    'FernetBackend',
    'EntropyManager',
    'default_entropy_path',
    'create_default_secret_provider',
    # ---- Contracts ----
    'DatabaseConfigProvider',
    'SettingsStorageRepository',
    'SettingsStorageEntry',
    'SettingsPolicyProvider',
    'ConfigWriteAPI',
    'WriteResult',
    'TokenProvider',
    'ServicesConfigProvider',
    # ---- Provider (top-level facade) ----
    'ConfigProvider',
    'DefaultConfigProvider',
    'register_configuration_events',
]
