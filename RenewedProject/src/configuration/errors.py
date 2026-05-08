"""Configuration & Identity typed exceptions.

All Configuration errors inherit from ``ConfigurationError`` (this module's
base) which itself inherits from ``CrossCuttingError`` (Phase 1) — that
chain enables Reliability primitive's ``FailureClassifier`` to map them
to ``FailureCategory.CONFIGURATION_INVALID`` / ``SECRET_UNAVAILABLE`` /
``VALIDATION_ERROR`` per Phase 1 default classifier mapping.

Source:
- Configuration Architecture §15.3 (failure behavior).
- Configuration Blueprint §18 (error / failure / recovery blueprint).
- Phase 2 02_decisions_log.md D-13 (typed error tree).
"""

from __future__ import annotations

from shared_primitives.contracts.errors import CrossCuttingError


class ConfigurationError(CrossCuttingError):
    """Base class for every Configuration & Identity error.

    Layers downstream MAY catch ``ConfigurationError`` to react uniformly
    to any Configuration-related failure (e.g. boot abort).
    """


# ---------------------------------------------------------------------- #
# Schema / validation errors (Architecture §15.3 + Blueprint §18 row 1)
# ---------------------------------------------------------------------- #


class ConfigError(ConfigurationError):
    """Generic invalid-config error raised at boot validation.

    Source: Architecture §15.2 (boot flow failure cases); Blueprint §18
    row "Invalid config".
    """


class ConfigSchemaVersionMismatch(ConfigurationError):
    """Raised when the persisted ``config_schema_version`` is incompatible
    with the runtime.

    Migration runner attempts to bring config to current version; if
    migration fails or version is unknown, this error propagates and
    Lifecycle aborts boot loud.

    Source: Architecture §17 (migration policy); Blueprint §15.
    """


class UndefinedSettingError(ConfigurationError):
    """Raised when a key is looked up / written that is not registered
    in ``SettingsDefinitionRegistry``.

    Source: Blueprint §5.6 + §7.2 + §21 (forbidden patterns row "settings_db
    as source of meaning").
    """


class OutOfRangeError(ConfigurationError):
    """Raised when a value is outside the registered range.

    Source: Architecture §7.2 + Blueprint §5.6 + Architecture §13.2
    (FailureCategory.VALIDATION_ERROR mapping).
    """


class WrongTypeError(ConfigurationError):
    """Raised when a value cannot be coerced to the registered type.

    Source: Architecture §7.2 + Blueprint §5.6.
    """


class WrongStorageError(ConfigurationError):
    """Raised when a write attempts to bypass the Registry-declared
    ownership routing (e.g. ``shared`` key written to local store).

    Source: Architecture §6.2 + Blueprint §5.6 (storage Repository
    validates registry keys) + §6.4 (storage router).
    """


class ValidationError(ConfigurationError):
    """Wrapper for Pydantic ``ValidationError`` raised at boundary.

    The Pydantic library raises its own ``pydantic.ValidationError``;
    Configuration boundary code catches and re-raises as this type to
    keep all Configuration failures inside the ``ConfigurationError``
    tree (per FailureClassifier mapping requirement).

    Source: Blueprint §4 (Pydantic v2 typed config stack).
    """


# ---------------------------------------------------------------------- #
# Identity / scope errors (Architecture §7.4-§7.5; Blueprint §8 + §8a)
# ---------------------------------------------------------------------- #


class MissingScopeError(ConfigurationError):
    """Raised when ``IdentityContext`` is constructed without a required scope.

    F-003 invariant — RPC without ``X-Caller-Scope`` → 400 Bad Request.
    Internal jobs constructed via ``IdentityContext.from_system`` always
    supply scope explicitly; missing scope is a programmer error.

    Source: Architecture §14.6; Blueprint §8.9.
    """


class InvalidScopeError(ConfigurationError):
    """Raised when a scope value is not in ``RoleProfile.allowed_scopes``.

    Source: Architecture §7.5 (ScopeProvider failure modes); Blueprint §8.10.
    """


class ActorSanitizationError(ConfigurationError):
    """Raised when ``IdentityContext.actor`` value fails sanitization.

    Source: Architecture §7.4 (IdentityContextProvider failure modes);
    Blueprint §8.3.
    """


class MissingCorrelationIdError(ConfigurationError):
    """Raised when ``IdentityContext.correlation_id`` is empty at construction.

    Per Batch 7 / Architecture §6.4.1: ``correlation_id`` is REQUIRED
    in future runtime path. Communication generates at request boundary;
    SYSTEM jobs receive deterministic ``system:<job-name>:<run-id>``.

    Source: Architecture §7.4; Blueprint §8.13 acceptance test.
    """


class MissingAuditContextError(ConfigurationError):
    """Raised by Database when an audit-bearing Repository write receives
    ``audit_ctx=None``.

    Per Database §12.1.8 + Configuration §8a.6: every audit-bearing write
    declares ``audit_ctx: AuditContext`` as REQUIRED keyword argument.
    Database fail-closes when missing — surfaces through this error type.

    Source: Architecture §7.4; Blueprint §8a.6; Database §12.1.8 +
    RCG-003 / F-013.
    """


# ---------------------------------------------------------------------- #
# Secret errors (Architecture §7.3 + §13; Blueprint §6.3 + §7)
# ---------------------------------------------------------------------- #


class SecretError(ConfigurationError):
    """Base for SecretProvider errors.

    Reliability ``FailureClassifier`` may map to
    ``FailureCategory.SECRET_UNAVAILABLE``.

    Source: Phase 1 ``DefaultFailureClassifier`` mapping table.
    """


class SecretUnavailableError(SecretError):
    """Raised when a required secret cannot be retrieved at boot.

    Per Architecture §13.8: required secret missing → boot fails loud.
    Optional secrets unavailable → degraded mode (logged loud) — that is
    NOT raised; this error is reserved for required secrets.

    Source: Architecture §7.3; Blueprint §7.18 (acceptance test).
    """


class SecretBackendError(SecretError):
    """Raised when the OS credential store (DPAPI) is inaccessible
    AND the encrypted-file fallback (Fernet) is also unavailable.

    Source: Architecture §7.3 + §13.4.
    """


class SecretCorruptedError(SecretError):
    """Raised when the cache integrity check (F-027 SHA-256) detects
    tampering.

    Per Architecture §13.9 + Blueprint §7.8: mismatch → boot abort with
    manual rotation guide.

    Source: Architecture §7.3.
    """


class PlaintextRequiredSecretError(SecretError):
    """Raised when a secret declared ``is_required_for_role`` is attempted
    to be stored / read in plaintext mode.

    Per Blueprint §3.6 + §6.3 + §7.6: plaintext PROHIBITED for required
    secrets. Dev-mode override (``TRADEM_ALLOW_PLAINTEXT_SECRETS=1``)
    only permits non-required secrets in non-frozen builds.

    Source: Architecture §13.5; Blueprint §3.6 + §7.6.
    """


# ---------------------------------------------------------------------- #
# Migration errors (Architecture §17; Blueprint §15)
# ---------------------------------------------------------------------- #


class MigrationFailedError(ConfigurationError):
    """Raised when a config migration fails. Pre-migration state is
    preserved via backup; the migration runner restores the backup
    before raising this error.

    Source: Architecture §7.6 + §17; Blueprint §15.4.
    """


# ---------------------------------------------------------------------- #
# Role errors (Architecture §6.5; Blueprint §9)
# ---------------------------------------------------------------------- #


class UnknownRoleError(ConfigurationError):
    """Raised when an attempted role is not in the ``RoleProfile`` registry.

    Per Blueprint §9.14: role not in Registry → boot abort with explicit
    name + valid options.

    Source: Architecture §6.5.
    """


class RoleResolutionError(ConfigurationError):
    """Raised when active role cannot be determined at boot
    (e.g. ``LocalMachineConfig.role`` field is missing or invalid format).

    Reliability ``FailureClassifier`` maps to
    ``FailureCategory.CONFIGURATION_INVALID``.

    Source: Architecture §15.2 step 2 failure mode.
    """


# ---------------------------------------------------------------------- #
# Storage errors
# ---------------------------------------------------------------------- #


class ConfigurationCorruptError(ConfigurationError):
    """Raised when local config file fails JSON parse or schema validation
    AND backup recovery has been attempted.

    Source: Blueprint §6.1 (corruption recovery); Architecture §15.2 step 1.
    """


class StorageUnavailableError(ConfigurationError):
    """Raised when Configuration cannot read / write its storage backend
    (e.g. file system permission denied, disk full).

    Source: Blueprint §6.1.
    """


__all__ = [
    # Base
    'ConfigurationError',
    # Schema / validation
    'ConfigError',
    'ConfigSchemaVersionMismatch',
    'UndefinedSettingError',
    'OutOfRangeError',
    'WrongTypeError',
    'WrongStorageError',
    'ValidationError',
    # Identity / scope
    'MissingScopeError',
    'InvalidScopeError',
    'ActorSanitizationError',
    'MissingCorrelationIdError',
    'MissingAuditContextError',
    # Secrets
    'SecretError',
    'SecretUnavailableError',
    'SecretBackendError',
    'SecretCorruptedError',
    'PlaintextRequiredSecretError',
    # Migration
    'MigrationFailedError',
    # Role
    'UnknownRoleError',
    'RoleResolutionError',
    # Storage
    'ConfigurationCorruptError',
    'StorageUnavailableError',
]
