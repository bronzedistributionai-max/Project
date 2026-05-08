"""Step 10 — ``SettingsPolicyProvider`` + ``ConfigWriteAPI`` Protocols.

Per Configuration Blueprint §12.

Phase 2 ships Protocols. Concrete UI-facing facade lives in Phase 8 (UI compose).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from configuration.identity.identity_context import IdentityContext
from configuration.models.ui_settings_policy import SettingsPolicy
from configuration.role.default_profiles import Role


@dataclass(frozen=True, slots=True)
class WriteResult:
    """Result of a ``ConfigWriteAPI.set(...)`` call.

    Per Blueprint §12.3.
    """

    success: bool
    key: str
    new_value: Any | None = None
    """Resolved new value (or ``None`` for secrets)."""
    new_generation: int | None = None
    """Updated generation counter (None if storage doesn't track generation)."""
    error_code: str | None = None
    """If ``success=False``, typed error code per Architecture §15.3."""
    error_message: str | None = None
    """Human-readable error detail (UI translates via i18n catalog)."""


@runtime_checkable
class SettingsPolicyProvider(Protocol):
    """Produces UI-facing typed policy view per role.

    Source: Configuration Blueprint §12.1.
    """

    def get_settings_policy(self, role: Role) -> SettingsPolicy:
        """Return the typed ``SettingsPolicy`` for the given role.

        Filters Registry entries by ``required_for_roles`` and
        ``ui_visibility``. Secrets present as ``current_value='•••'``.
        """
        ...


@runtime_checkable
class ConfigWriteAPI(Protocol):
    """Typed write API for UI / admin tools.

    Source: Configuration Blueprint §12.3.

    Routes by Registry-declared ownership:
    - ``LOCAL`` → ``LocalMachineConfigStore.set``.
    - ``SHARED`` → ``SettingsStorageRepository.set``.
    - ``SECRET`` → ``SecretProvider.set``.

    Returns ``WriteResult`` on success OR validation failure (does NOT
    raise for validation errors — typed result enables UI to render
    field-level error messages per Blueprint §12.4).
    """

    def set(
        self,
        key: str,
        value: Any,
        identity_ctx: IdentityContext,
    ) -> WriteResult:
        """Validate + persist ``value`` under ``key`` with audit context.

        Args:
            key: Closed-list setting key from ``SettingsDefinitionRegistry``.
            value: New value (type-coerced via Registry definition).
            identity_ctx: Caller's identity for audit attribution.

        Returns:
            ``WriteResult`` — ``success=True`` with ``new_generation`` on
            success; ``success=False`` with ``error_code`` + ``error_message``
            on validation / storage failure.
        """
        ...

    def rotate_secret(
        self,
        key: str,
        identity_ctx: IdentityContext,
    ) -> WriteResult:
        """Generate a new value for a secret-typed key + persist atomically.

        Per Blueprint §11.8 + §11.9: emits ``token.rotated`` event for
        Communication cache clear (F-14 invariant preserved).
        """
        ...
