"""Tests for ``configuration.stores.LocalMachineConfigStore``."""

from __future__ import annotations

import json

import pytest

from configuration.errors import ConfigurationCorruptError
from configuration.models import LocalMachineConfig, StartupPreference
from configuration.role import Role
from configuration.stores import LocalMachineConfigStore

# -------------------------------------------------------------------- #
# Save + load roundtrip
# -------------------------------------------------------------------- #


def test_save_then_load_roundtrip(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    cfg = LocalMachineConfig(role=Role.STANDALONE, theme='glassmorphism_dark')
    store.save(cfg)
    loaded = store.load()
    assert loaded.role is Role.STANDALONE
    assert loaded.theme == 'glassmorphism_dark'


def test_load_missing_file_raises_file_not_found(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'missing.json')
    with pytest.raises(FileNotFoundError):
        store.load()


def test_save_creates_atomic_file(tmp_path):
    """No leftover ``.tmp`` file after successful save."""
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    cfg = LocalMachineConfig(role=Role.SERVER)
    store.save(cfg)
    leftovers = list(tmp_path.glob('*.tmp'))
    assert leftovers == [], f'unexpected tmp files: {leftovers}'


def test_save_writes_pretty_json(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    cfg = LocalMachineConfig(role=Role.STANDALONE)
    store.save(cfg)
    data = path.read_text(encoding='utf-8')
    parsed = json.loads(data)
    assert parsed['role'] == 'standalone'
    assert parsed['config_schema_version'] == 1


def test_save_overwrites_existing(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    cfg1 = LocalMachineConfig(role=Role.STANDALONE, theme='theme_a')
    store.save(cfg1)
    cfg2 = LocalMachineConfig(role=Role.STANDALONE, theme='theme_b')
    store.save(cfg2)
    loaded = store.load()
    assert loaded.theme == 'theme_b'


# -------------------------------------------------------------------- #
# Corruption recovery
# -------------------------------------------------------------------- #


def test_corrupt_json_no_backup_raises(tmp_path):
    path = tmp_path / 'local_config.json'
    path.write_text('{ this is not valid json', encoding='utf-8')
    store = LocalMachineConfigStore(path)
    with pytest.raises(ConfigurationCorruptError):
        store.load()


def test_corrupt_json_with_backup_restores(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    # Save valid config first.
    cfg = LocalMachineConfig(role=Role.SERVER, theme='restored_theme')
    store.save(cfg)
    # Backup before corruption.
    store.backup_before_migration(from_version=1)
    # Corrupt the main file.
    path.write_text('not json', encoding='utf-8')
    # Load should recover from backup.
    loaded = store.load()
    assert loaded.theme == 'restored_theme'


def test_schema_validation_failure_no_backup_raises(tmp_path):
    path = tmp_path / 'local_config.json'
    # Write JSON that parses but fails schema (missing required fields).
    path.write_text(
        json.dumps({'config_schema_version': 1, 'role': 'not_a_real_role'}),
        encoding='utf-8',
    )
    store = LocalMachineConfigStore(path)
    with pytest.raises(ConfigurationCorruptError):
        store.load()


# -------------------------------------------------------------------- #
# Backup
# -------------------------------------------------------------------- #


def test_backup_creates_versioned_file(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    store.save(LocalMachineConfig(role=Role.STANDALONE))
    backup = store.backup_before_migration(from_version=3)
    assert backup.exists()
    assert 'backup-v3' in backup.name


def test_backup_missing_source_raises(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    with pytest.raises(FileNotFoundError):
        store.backup_before_migration(from_version=1)


# -------------------------------------------------------------------- #
# StartupPreference roundtrip
# -------------------------------------------------------------------- #


def test_startup_preference_roundtrip(tmp_path):
    path = tmp_path / 'local_config.json'
    store = LocalMachineConfigStore(path)
    cfg = LocalMachineConfig(
        role=Role.SERVER,
        startup_preference=StartupPreference(enabled=True, quoted_path=None),
    )
    store.save(cfg)
    loaded = store.load()
    assert loaded.startup_preference.enabled is True
