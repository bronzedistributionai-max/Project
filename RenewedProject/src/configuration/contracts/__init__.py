"""Cross-layer Protocol contracts for Steps 7 / 8 / 10 / 11 / 12.

Per Configuration Blueprint §10 / §13 + roadmap `phase_02_*` lines 42-47.

Phase 2 ships Protocol contracts ONLY. Concrete implementations live in
consumer phases (Phase 4 Database / Phase 6 Services / Phase 7
Communication / Phase 8 UI / Phase 9 Lifecycle composition root).
"""

from __future__ import annotations

from configuration.contracts.database_config_provider import (
    DatabaseConfigProvider,
)
from configuration.contracts.services_config_provider import (
    ServicesConfigProvider,
)
from configuration.contracts.settings_policy_provider import (
    ConfigWriteAPI,
    SettingsPolicyProvider,
    WriteResult,
)
from configuration.contracts.settings_storage_repository import (
    SettingsStorageEntry,
    SettingsStorageRepository,
)
from configuration.contracts.token_provider import TokenProvider

__all__ = [
    # Step 7
    'DatabaseConfigProvider',
    # Step 8
    'SettingsStorageRepository',
    'SettingsStorageEntry',
    # Step 10
    'SettingsPolicyProvider',
    'ConfigWriteAPI',
    'WriteResult',
    # Step 11
    'TokenProvider',
    # Step 12
    'ServicesConfigProvider',
]
