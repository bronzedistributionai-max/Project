"""``SettingsDefinitionRegistry`` — single source of truth for setting metadata.

Per Configuration Architecture §5 row 4 + §7.2 + Blueprint §5 (full Registry
blueprint).

Adding a new setting = single Registry entry; removing / renaming = controlled
via ``schema_version_introduced`` + ``schema_version_deprecated`` per
Blueprint §5.4-§5.5.
"""

from __future__ import annotations

from configuration.registry.definitions import (
    DEFAULT_DEFINITIONS,
    build_default_registry,
)
from configuration.registry.ownership import Ownership
from configuration.registry.setting_definition import (
    SettingDefinition,
    UiVisibility,
)
from configuration.registry.settings_registry import (
    SettingsDefinitionRegistry,
    get_default_settings_registry,
)

__all__ = [
    'DEFAULT_DEFINITIONS',
    'Ownership',
    'SettingDefinition',
    'SettingsDefinitionRegistry',
    'UiVisibility',
    'build_default_registry',
    'get_default_settings_registry',
]
