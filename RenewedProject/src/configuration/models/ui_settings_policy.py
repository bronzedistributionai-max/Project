"""``SettingsPolicy`` + ``SettingDefinitionView`` — UI-facing typed surface.

Per Configuration Blueprint §12.1.

UI receives this typed view via ``SettingsPolicyProvider`` Protocol and
renders form fields based on the metadata. UI does NOT own setting meaning,
defaults, or ranges — those live in ``SettingsDefinitionRegistry``.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from configuration.registry.setting_definition import (
    AuditPolicy,
    UiVisibility,
)
from configuration.role.default_profiles import Role


class SettingDefinitionView(BaseModel):
    """UI-facing subset of ``SettingDefinition``.

    Per Blueprint §12.1.

    - ``current_value`` is the *resolved* value (or ``"•••"`` for secrets).
    - ``validation_error`` populated if the last write attempt failed.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    key: str = Field(min_length=1)
    display_name: str = Field(
        min_length=1,
        description='i18n key (UI catalog translates via UI / messages).',
    )
    description: str = Field(default='')
    type_name: str = Field(
        description='Pydantic-aware type identifier (e.g. ``int``, ``str``, ``tuple[str, ...]``).'
    )
    range: object | None = Field(
        default=None,
        description='Opaque range (e.g. ``(low, high)`` for numerics).',
    )
    format: str | None = Field(default=None)
    current_value: Any = Field(
        default=None,
        description="Resolved value or ``'•••'`` for secrets per §12.6.",
    )
    requires_restart: bool = Field(default=False)
    validation_error: str | None = Field(default=None)
    ui_visibility: UiVisibility = Field(default=UiVisibility.EDITABLE)
    audit_policy: AuditPolicy = Field(default=AuditPolicy.AUDIT)


class SettingsPolicy(BaseModel):
    """UI-facing typed view of the entire settings surface for the active role.

    Per Blueprint §12.1.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    editable_settings: tuple[SettingDefinitionView, ...] = Field(default_factory=tuple)
    readonly_settings: tuple[SettingDefinitionView, ...] = Field(default_factory=tuple)
    hidden_settings: tuple[SettingDefinitionView, ...] = Field(default_factory=tuple)
    current_role: Role = Field(description='The role this policy was generated for.')
