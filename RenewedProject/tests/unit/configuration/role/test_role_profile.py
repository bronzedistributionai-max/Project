"""Tests for ``configuration.role`` package."""

from __future__ import annotations

import pytest

from configuration.errors import UnknownRoleError
from configuration.role import (
    CLIENT_PROFILE,
    SERVER_PROFILE,
    STANDALONE_PROFILE,
    Capability,
    Role,
    RoleProfileRegistry,
    get_default_role_profile_registry,
)

# -------------------------------------------------------------------- #
# Role enum
# -------------------------------------------------------------------- #


def test_role_enum_values():
    assert Role.STANDALONE.value == 'standalone'
    assert Role.SERVER.value == 'server'
    assert Role.CLIENT.value == 'client'


# -------------------------------------------------------------------- #
# RoleProfile profiles
# -------------------------------------------------------------------- #


def test_three_first_impl_profiles_present():
    assert STANDALONE_PROFILE.name is Role.STANDALONE
    assert SERVER_PROFILE.name is Role.SERVER
    assert CLIENT_PROFILE.name is Role.CLIENT


def test_standalone_capabilities():
    expected = {
        Capability.LOCAL_UI,
        Capability.BACKUP_OPS,
        Capability.MIGRATIONS,
        Capability.SCHEDULED_JOBS,
        Capability.NOTIFICATION_DISPATCH,
    }
    assert STANDALONE_PROFILE.capabilities == frozenset(expected)


def test_server_capabilities():
    assert SERVER_PROFILE.has(Capability.RPC_SERVER)
    assert SERVER_PROFILE.has(Capability.LAN_DISCOVERY)
    assert SERVER_PROFILE.has(Capability.MULTI_CLIENT)
    assert SERVER_PROFILE.has(Capability.BACKUP_OPS)
    assert not SERVER_PROFILE.has(Capability.RPC_CLIENT)


def test_client_capabilities():
    assert CLIENT_PROFILE.has(Capability.LOCAL_UI)
    assert CLIENT_PROFILE.has(Capability.RPC_CLIENT)
    assert not CLIENT_PROFILE.has(Capability.RPC_SERVER)
    assert not CLIENT_PROFILE.has(Capability.MIGRATIONS)


def test_standalone_required_settings():
    expected = ('database.host', 'database.port', 'database.database', 'database.user')
    assert STANDALONE_PROFILE.required_settings == expected


def test_server_required_settings_includes_bind():
    assert 'server.bind_host' in SERVER_PROFILE.required_settings
    assert 'server.bind_port' in SERVER_PROFILE.required_settings


def test_client_required_settings():
    expected = ('client.server_url', 'client.fingerprint')
    assert CLIENT_PROFILE.required_settings == expected


def test_role_profile_is_frozen():
    with pytest.raises(Exception):
        STANDALONE_PROFILE.allowed_scopes = ('modified',)  # type: ignore[misc]


def test_communication_behavior_default_tls_required_true():
    """F-26 invariant — default True."""
    assert STANDALONE_PROFILE.communication_behavior.requires_tls is True
    assert SERVER_PROFILE.communication_behavior.requires_tls is True
    assert CLIENT_PROFILE.communication_behavior.requires_tls is True


def test_database_behavior_modes():
    assert STANDALONE_PROFILE.database_behavior.mode == 'local'
    assert SERVER_PROFILE.database_behavior.mode == 'local'
    assert CLIENT_PROFILE.database_behavior.mode == 'none'


# -------------------------------------------------------------------- #
# RoleProfileRegistry
# -------------------------------------------------------------------- #


def test_registry_get_by_role_enum():
    reg = get_default_role_profile_registry()
    assert reg.get(Role.STANDALONE) is STANDALONE_PROFILE
    assert reg.get(Role.SERVER) is SERVER_PROFILE
    assert reg.get(Role.CLIENT) is CLIENT_PROFILE


def test_registry_get_by_string():
    reg = get_default_role_profile_registry()
    assert reg.get('standalone') is STANDALONE_PROFILE


def test_registry_unknown_role_raises():
    reg = RoleProfileRegistry()
    with pytest.raises(UnknownRoleError):
        reg.get(Role.STANDALONE)


def test_registry_unknown_string_raises():
    reg = get_default_role_profile_registry()
    with pytest.raises(UnknownRoleError):
        reg.get('not_a_real_role')


def test_registry_default_singleton_idempotent():
    a = get_default_role_profile_registry()
    b = get_default_role_profile_registry()
    assert a is b


def test_registry_size_three():
    reg = get_default_role_profile_registry()
    assert len(reg.all()) == 3
