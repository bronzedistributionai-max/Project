"""Tests for ``configuration.migration.Migrator`` + 3 first-impl migration types."""

from __future__ import annotations

import pytest

from configuration.errors import (
    ConfigSchemaVersionMismatch,
    MigrationFailedError,
)
from configuration.migration import (
    AddRequiredKey,
    Migrator,
    RemoveKey,
    RenameKey,
)

# -------------------------------------------------------------------- #
# RenameKey
# -------------------------------------------------------------------- #


def test_rename_key_copies_value():
    m = RenameKey(from_version=1, to_version=2, old_key='user', new_key='actor')
    payload = {'user': 'alice'}
    out = m.apply(payload)
    assert out == {'actor': 'alice'}


def test_rename_key_with_transform_fn():
    m = RenameKey(
        from_version=1,
        to_version=2,
        old_key='port_str',
        new_key='port',
        transform_fn=int,
    )
    payload = {'port_str': '5432'}
    out = m.apply(payload)
    assert out == {'port': 5432}


def test_rename_key_missing_old_key_no_op():
    m = RenameKey(from_version=1, to_version=2, old_key='user', new_key='actor')
    payload = {'other': 'value'}
    out = m.apply(payload)
    assert out == {'other': 'value'}


def test_rename_key_transform_fn_failure_raises():
    m = RenameKey(
        from_version=1,
        to_version=2,
        old_key='bad',
        new_key='good',
        transform_fn=lambda _: (_ for _ in ()).throw(ValueError('bad')),
    )
    with pytest.raises(MigrationFailedError):
        m.apply({'bad': 'x'})


# -------------------------------------------------------------------- #
# RemoveKey
# -------------------------------------------------------------------- #


def test_remove_key_drops_entry():
    m = RemoveKey(from_version=1, to_version=2, key='deprecated_key')
    out = m.apply({'deprecated_key': 'old_value', 'other': 'x'})
    assert out == {'other': 'x'}


def test_remove_key_missing_no_op():
    m = RemoveKey(from_version=1, to_version=2, key='not_there')
    out = m.apply({'a': 1})
    assert out == {'a': 1}


# -------------------------------------------------------------------- #
# AddRequiredKey
# -------------------------------------------------------------------- #


def test_add_required_key_inserts_default():
    m = AddRequiredKey(from_version=1, to_version=2, key='new_field', default_value=42)
    out = m.apply({'existing': 'value'})
    assert out == {'existing': 'value', 'new_field': 42}


def test_add_required_key_idempotent_when_present():
    m = AddRequiredKey(from_version=1, to_version=2, key='new_field', default_value=42)
    out = m.apply({'new_field': 99})
    assert out == {'new_field': 99}  # existing value preserved


# -------------------------------------------------------------------- #
# Migrator orchestrator
# -------------------------------------------------------------------- #


def test_migrator_no_op_when_versions_equal():
    m = Migrator(target_version=1, migrations=[])
    payload = {'x': 1}
    out = m.run(payload, current_version=1)
    assert out == payload


def test_migrator_runs_chain():
    migrations = [
        RenameKey(from_version=1, to_version=2, old_key='a', new_key='b'),
        AddRequiredKey(from_version=2, to_version=3, key='c', default_value=10),
    ]
    m = Migrator(target_version=3, migrations=migrations)
    out = m.run({'a': 'v'}, current_version=1)
    assert out == {'b': 'v', 'c': 10, 'config_schema_version': 3}


def test_migrator_persisted_newer_than_runtime_raises():
    """Defensive: persisted v2 + runtime target v1 → backup-restore won't help."""
    m = Migrator(target_version=1, migrations=[])
    with pytest.raises(ConfigSchemaVersionMismatch):
        m.run({}, current_version=2)


def test_migrator_chain_discontinuity_at_construction():
    """Constructor validates that to_version of step N == from_version of step N+1."""
    migrations = [
        RenameKey(from_version=1, to_version=2, old_key='a', new_key='b'),
        # gap: missing v2 → v3
        AddRequiredKey(from_version=3, to_version=4, key='c', default_value=1),
    ]
    with pytest.raises(ValueError):
        Migrator(target_version=4, migrations=migrations)


def test_migrator_needs_migration_predicate():
    m = Migrator(
        target_version=3,
        migrations=[
            RenameKey(from_version=1, to_version=2, old_key='a', new_key='b'),
            RenameKey(from_version=2, to_version=3, old_key='b', new_key='c'),
        ],
    )
    assert m.needs_migration(current_version=1) is True
    assert m.needs_migration(current_version=2) is True
    assert m.needs_migration(current_version=3) is False


def test_migrator_target_version_validation():
    with pytest.raises(ValueError):
        Migrator(target_version=0, migrations=[])
