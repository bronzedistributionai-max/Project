"""Tests for ``configuration.registry`` package."""

from __future__ import annotations

import pytest

from configuration.errors import (
    OutOfRangeError,
    UndefinedSettingError,
    WrongTypeError,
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

# -------------------------------------------------------------------- #
# Default first-impl Registry coverage
# -------------------------------------------------------------------- #


def test_default_registry_built():
    reg = get_default_settings_registry()
    assert len(reg.all_settings()) >= 20


def test_date_input_prefixes_default():
    reg = get_default_settings_registry()
    d = reg.lookup('date.input_prefixes')
    assert d.default == ('Due:', 'NEW DEADLINE:', 'Renewal Date:')
    assert d.ownership is Ownership.SHARED


def test_date_excel_epoch_canonical_default():
    reg = get_default_settings_registry()
    d = reg.lookup('date.excel_epoch_base')
    assert d.default == '1899-12-30'
    assert d.ui_visibility is UiVisibility.READONLY


def test_readiness_starting_default_5():
    reg = get_default_settings_registry()
    d = reg.lookup('readiness.retry_after_starting_seconds')
    assert d.default == 5


def test_readiness_stopping_default_30():
    reg = get_default_settings_registry()
    d = reg.lookup('readiness.retry_after_stopping_seconds')
    assert d.default == 30


def test_readiness_not_ready_default_30():
    reg = get_default_settings_registry()
    d = reg.lookup('readiness.retry_after_not_ready_seconds')
    assert d.default == 30


def test_database_password_is_secret_and_required():
    reg = get_default_settings_registry()
    d = reg.lookup('database.password')
    assert d.is_secret is True
    assert d.is_required_for_role is True
    assert d.ownership is Ownership.SECRET


def test_auth_bearer_token_is_secret_and_required():
    reg = get_default_settings_registry()
    d = reg.lookup('auth.bearer_token')
    assert d.is_secret is True
    assert d.is_required_for_role is True
    assert d.ownership is Ownership.SECRET


def test_pairing_invite_token_is_optional_secret():
    reg = get_default_settings_registry()
    d = reg.lookup('pairing.invite_token')
    assert d.is_secret is True
    assert d.is_required_for_role is False  # transient


# -------------------------------------------------------------------- #
# Validation
# -------------------------------------------------------------------- #


def test_validate_value_in_range():
    reg = get_default_settings_registry()
    val = reg.validate_value('readiness.retry_after_starting_seconds', 10)
    assert val == 10


def test_validate_value_out_of_range_raises():
    reg = get_default_settings_registry()
    with pytest.raises(OutOfRangeError):
        reg.validate_value('readiness.retry_after_starting_seconds', 0)
    with pytest.raises(OutOfRangeError):
        reg.validate_value('readiness.retry_after_starting_seconds', 9999)


def test_validate_value_wrong_type_raises():
    reg = get_default_settings_registry()
    with pytest.raises(WrongTypeError):
        reg.validate_value('readiness.retry_after_starting_seconds', 'five')


def test_validate_value_bool_for_int_raises():
    """Defensive: bool MUST NOT match int (Python bool is int subclass)."""
    reg = get_default_settings_registry()
    with pytest.raises(WrongTypeError):
        reg.validate_value('readiness.retry_after_starting_seconds', True)


def test_validate_unknown_setting_raises():
    reg = get_default_settings_registry()
    with pytest.raises(UndefinedSettingError):
        reg.validate_value('not.a.real.setting', 1)


def test_lookup_unknown_setting_raises():
    reg = SettingsDefinitionRegistry()
    with pytest.raises(UndefinedSettingError):
        reg.lookup('not.registered')


# -------------------------------------------------------------------- #
# Date-prefix validators
# -------------------------------------------------------------------- #


def test_date_input_prefixes_accepts_valid_tuple():
    reg = get_default_settings_registry()
    val = reg.validate_value('date.input_prefixes', ('Due:', 'NEW DEADLINE:', 'Renewal Date:'))
    assert val == ('Due:', 'NEW DEADLINE:', 'Renewal Date:')


def test_date_input_prefixes_rejects_credential_substring():
    reg = get_default_settings_registry()
    with pytest.raises(OutOfRangeError):
        reg.validate_value('date.input_prefixes', ('Due:', 'Password:'))


def test_date_input_prefixes_rejects_regex_metacharacters():
    reg = get_default_settings_registry()
    with pytest.raises(OutOfRangeError):
        reg.validate_value('date.input_prefixes', ('Due:', '(.*)'))


def test_date_input_prefixes_rejects_empty_string_entry():
    reg = get_default_settings_registry()
    with pytest.raises(OutOfRangeError):
        reg.validate_value('date.input_prefixes', ('Due:', ''))


def test_date_excel_epoch_rejects_non_canonical():
    reg = get_default_settings_registry()
    with pytest.raises(OutOfRangeError):
        reg.validate_value('date.excel_epoch_base', '1900-01-01')


# -------------------------------------------------------------------- #
# Registry ownership / role queries
# -------------------------------------------------------------------- #


def test_settings_for_standalone_role():
    reg = get_default_settings_registry()
    standalone = reg.settings_for_role('standalone')
    keys = {d.key for d in standalone}
    assert 'database.host' in keys
    assert 'database.port' in keys
    assert 'database.password' in keys


def test_settings_by_secret_ownership():
    reg = get_default_settings_registry()
    secrets = reg.settings_by_ownership(Ownership.SECRET)
    keys = {d.key for d in secrets}
    assert 'auth.bearer_token' in keys
    assert 'database.password' in keys
    assert 'logging.sentry_user_salt' in keys


def test_settings_by_local_ownership():
    reg = get_default_settings_registry()
    local = reg.settings_by_ownership(Ownership.LOCAL)
    keys = {d.key for d in local}
    assert 'database.host' in keys
    assert 'client.server_url' in keys


def test_settings_by_shared_ownership():
    reg = get_default_settings_registry()
    shared = reg.settings_by_ownership(Ownership.SHARED)
    keys = {d.key for d in shared}
    assert 'date.input_prefixes' in keys
    assert 'readiness.retry_after_starting_seconds' in keys


# -------------------------------------------------------------------- #
# Duplicate registration
# -------------------------------------------------------------------- #


def test_duplicate_registration_raises():
    reg = SettingsDefinitionRegistry()
    d = SettingDefinition(
        key='test.key',
        type=int,
        default=1,
        ownership=Ownership.LOCAL,
        description='test',
    )
    reg.register(d)
    with pytest.raises(ValueError):
        reg.register(d)


def test_default_singleton_idempotent():
    a = get_default_settings_registry()
    b = get_default_settings_registry()
    assert a is b


def test_build_default_registry_count_matches_default_definitions():
    reg = build_default_registry()
    assert len(reg.all_settings()) == len(DEFAULT_DEFINITIONS)
