"""Tests for ``configuration.provider.DefaultConfigProvider`` end-to-end."""

from __future__ import annotations

import pytest

from configuration.errors import SecretUnavailableError
from configuration.models import (
    LocalMachineConfig,
    ReadinessGateConfig,
)
from configuration.provider import (
    ConfigProvider,
    DefaultConfigProvider,
    register_configuration_events,
)
from configuration.registry import build_default_registry
from configuration.role import Role, get_default_role_profile_registry
from configuration.secrets import (
    DefaultSecretProvider,
    EntropyManager,
    FernetBackend,
    SecretValue,
)
from shared_primitives.events import EventNames, EventRegistry

# -------------------------------------------------------------------- #
# Builder helper
# -------------------------------------------------------------------- #


def _make_provider(tmp_path, *, role: Role = Role.SERVER, with_token: bool = True):
    em = EntropyManager(tmp_path / 'entropy.bin')
    sp = DefaultSecretProvider(
        registry=build_default_registry(),
        entropy_manager=em,
        backends=(FernetBackend(em),),
        secrets_path=tmp_path / 'secrets.json',
    )
    sp.set('database.password', SecretValue('db-pw-32+chars-xxxxxxxxxxxxxxxxx'), required=True)
    if with_token:
        sp.set('auth.bearer_token', SecretValue('token-32+chars-xxxxxxxxxxxxxxx'), required=True)
    lmc = LocalMachineConfig(
        role=role,
        server_bind_host='127.0.0.1' if role is Role.SERVER else None,
        server_bind_port=8765 if role is Role.SERVER else None,
        client_server_url='https://srv:8765' if role is Role.CLIENT else None,
        client_fingerprint='sha256:' + 'ab' * 32 if role is Role.CLIENT else None,
    )
    return DefaultConfigProvider(
        local_machine_config=lmc,
        role_profile_registry=get_default_role_profile_registry(),
        secret_provider=sp,
    )


# -------------------------------------------------------------------- #
# Protocol satisfaction
# -------------------------------------------------------------------- #


def test_provider_satisfies_protocol(tmp_path):
    cp = _make_provider(tmp_path)
    assert isinstance(cp, ConfigProvider)


# -------------------------------------------------------------------- #
# DatabaseConfig composition
# -------------------------------------------------------------------- #


def test_get_database_config_composes_password_from_secret_provider(tmp_path):
    cp = _make_provider(tmp_path)
    db = cp.get_database_config()
    assert db.host == 'localhost'  # from LocalMachineConfig default
    assert db.port == 5432
    assert db.password.get_secret_value() == 'db-pw-32+chars-xxxxxxxxxxxxxxxxx'


def test_get_database_config_missing_password_raises(tmp_path):
    """Required secret missing → SecretUnavailableError per Blueprint §10.7."""
    em = EntropyManager(tmp_path / 'entropy.bin')
    sp = DefaultSecretProvider(
        registry=build_default_registry(),
        entropy_manager=em,
        backends=(FernetBackend(em),),
        secrets_path=tmp_path / 'secrets.json',
    )
    # Note: NOT calling sp.set for database.password.
    lmc = LocalMachineConfig(role=Role.STANDALONE)
    cp = DefaultConfigProvider(
        local_machine_config=lmc,
        role_profile_registry=get_default_role_profile_registry(),
        secret_provider=sp,
    )
    with pytest.raises(SecretUnavailableError):
        cp.get_database_config()


# -------------------------------------------------------------------- #
# CommunicationConfig composition (role-aware)
# -------------------------------------------------------------------- #


def test_get_communication_config_server_includes_token(tmp_path):
    cp = _make_provider(tmp_path, role=Role.SERVER)
    cc = cp.get_communication_config()
    assert cc.role is Role.SERVER
    assert cc.bind_host == '127.0.0.1'
    assert cc.bind_port == 8765
    assert cc.bearer_token is not None
    assert cc.bearer_token.get_secret_value() == 'token-32+chars-xxxxxxxxxxxxxxx'


def test_get_communication_config_client_includes_token_and_url(tmp_path):
    cp = _make_provider(tmp_path, role=Role.CLIENT)
    cc = cp.get_communication_config()
    assert cc.role is Role.CLIENT
    assert cc.server_url == 'https://srv:8765'
    assert cc.bearer_token is not None


def test_get_communication_config_standalone_no_token(tmp_path):
    """Standalone role does NOT require auth.bearer_token (per RoleProfile)."""
    em = EntropyManager(tmp_path / 'entropy.bin')
    sp = DefaultSecretProvider(
        registry=build_default_registry(),
        entropy_manager=em,
        backends=(FernetBackend(em),),
        secrets_path=tmp_path / 'secrets.json',
    )
    sp.set('database.password', SecretValue('pw' * 16), required=True)
    # No auth.bearer_token set.
    lmc = LocalMachineConfig(role=Role.STANDALONE)
    cp = DefaultConfigProvider(
        local_machine_config=lmc,
        role_profile_registry=get_default_role_profile_registry(),
        secret_provider=sp,
    )
    cc = cp.get_communication_config()
    assert cc.bearer_token is None


def test_get_communication_config_includes_readiness_gate(tmp_path):
    cp = _make_provider(tmp_path)
    cc = cp.get_communication_config()
    assert cc.readiness_gate.retry_after_starting_seconds == 5
    assert cc.readiness_gate.retry_after_stopping_seconds == 30
    assert cc.readiness_gate.retry_after_not_ready_seconds == 30


# -------------------------------------------------------------------- #
# Other typed views
# -------------------------------------------------------------------- #


def test_get_role_profile_resolves(tmp_path):
    cp = _make_provider(tmp_path, role=Role.SERVER)
    profile = cp.get_role_profile()
    assert profile.name is Role.SERVER


def test_get_security_config_defaults(tmp_path):
    cp = _make_provider(tmp_path)
    sc = cp.get_security_config()
    assert sc.tls_required is True
    assert sc.plaintext_prohibited is True


def test_get_services_config_defaults(tmp_path):
    cp = _make_provider(tmp_path)
    sc = cp.get_services_config()
    assert sc.scheduler_config.cycle_interval_seconds == 300


def test_get_readiness_gate_config_defaults(tmp_path):
    cp = _make_provider(tmp_path)
    rgc = cp.get_readiness_gate_config()
    assert isinstance(rgc, ReadinessGateConfig)


def test_get_date_policy_default_includes_input_prefixes(tmp_path):
    cp = _make_provider(tmp_path)
    dp = cp.get_date_policy()
    assert dp.input_prefixes == ('Due:', 'NEW DEADLINE:', 'Renewal Date:')


# -------------------------------------------------------------------- #
# register_configuration_events (Phase 2 D-11)
# -------------------------------------------------------------------- #


def test_register_configuration_events_adds_settings_changed():
    """settings.changed + token.rotated registered in a fresh registry."""
    registry = EventRegistry()
    register_configuration_events(registry)
    assert registry.has(EventNames.SETTINGS_CHANGED)
    assert registry.has(EventNames.TOKEN_ROTATED)


def test_register_configuration_events_definition_ownership():
    registry = EventRegistry()
    register_configuration_events(registry)
    settings_def = registry.get(EventNames.SETTINGS_CHANGED)
    assert settings_def.owner_layer == 'configuration'
    assert settings_def.is_committed_state is True
    assert settings_def.is_cross_process is True
