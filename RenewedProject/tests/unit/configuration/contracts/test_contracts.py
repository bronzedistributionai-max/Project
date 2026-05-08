"""Tests for ``configuration.contracts`` Protocols (smoke + Protocol satisfaction)."""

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

# -------------------------------------------------------------------- #
# Protocol satisfaction smoke tests (verifies Protocols are runtime_checkable)
# -------------------------------------------------------------------- #


class _DummyDatabaseConfigProvider:
    def get_database_config(self):
        return None  # type: ignore[return-value]


class _DummyTokenProvider:
    def get_bearer_token(self):
        return None  # type: ignore[return-value]

    def get_pairing_token(self):
        return None  # type: ignore[return-value]


class _DummyServicesConfigProvider:
    def get_services_config(self):
        return None  # type: ignore[return-value]

    def get_import_config(self):
        return None  # type: ignore[return-value]

    def get_backup_config(self):
        return None  # type: ignore[return-value]

    def get_scheduler_config(self):
        return None  # type: ignore[return-value]

    def get_notification_config(self):
        return None  # type: ignore[return-value]


class _DummySettingsPolicyProvider:
    def get_settings_policy(self, role):
        return None  # type: ignore[return-value]


class _DummyConfigWriteAPI:
    def set(self, key, value, identity_ctx):
        return WriteResult(success=True, key=key)

    def rotate_secret(self, key, identity_ctx):
        return WriteResult(success=True, key=key)


def test_database_config_provider_protocol_satisfied():
    assert isinstance(_DummyDatabaseConfigProvider(), DatabaseConfigProvider)


def test_token_provider_protocol_satisfied():
    assert isinstance(_DummyTokenProvider(), TokenProvider)


def test_services_config_provider_protocol_satisfied():
    assert isinstance(_DummyServicesConfigProvider(), ServicesConfigProvider)


def test_settings_policy_provider_protocol_satisfied():
    assert isinstance(_DummySettingsPolicyProvider(), SettingsPolicyProvider)


def test_config_write_api_protocol_satisfied():
    assert isinstance(_DummyConfigWriteAPI(), ConfigWriteAPI)


# -------------------------------------------------------------------- #
# WriteResult dataclass
# -------------------------------------------------------------------- #


def test_write_result_success():
    r = WriteResult(success=True, key='x', new_value=10, new_generation=3)
    assert r.success is True
    assert r.error_code is None


def test_write_result_failure():
    r = WriteResult(
        success=False,
        key='x',
        error_code='OUT_OF_RANGE',
        error_message='value 0 out of [1, 100]',
    )
    assert r.success is False
    assert r.error_code == 'OUT_OF_RANGE'


def test_settings_storage_entry_dataclass():
    entry = SettingsStorageEntry(key='x', value=42, generation=5, updated_at='2026-05-07T12:00:00Z')
    assert entry.key == 'x'
    assert entry.value == 42
    assert entry.generation == 5


# -------------------------------------------------------------------- #
# SettingsStorageRepository requires multiple methods (Protocol satisfaction)
# -------------------------------------------------------------------- #


class _DummySettingsStorageRepository:
    def get(self, key):
        return None

    def set(self, key, value):
        return SettingsStorageEntry(key=key, value=value, generation=1, updated_at='x')

    def delete(self, key):
        return False

    def all(self):
        return iter(())

    def get_generation(self, key):
        return 0


def test_settings_storage_repository_protocol_satisfied():
    assert isinstance(_DummySettingsStorageRepository(), SettingsStorageRepository)
