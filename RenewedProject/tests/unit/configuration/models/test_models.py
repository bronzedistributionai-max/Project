"""Tests for ``configuration.models`` typed config Pydantic models."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from configuration.models import (
    BackupConfig,
    CommunicationConfig,
    ConnectionProfile,
    DatabaseConfig,
    DatePolicy,
    ImportConfig,
    LocalMachineConfig,
    NotificationConfig,
    ReadinessGateConfig,
    SchedulerConfig,
    SecurityConfig,
    ServicesConfig,
    SettingsPolicy,
    StartupPreference,
)
from configuration.role import Role

# -------------------------------------------------------------------- #
# DatabaseConfig
# -------------------------------------------------------------------- #


def test_database_config_construction():
    db = DatabaseConfig(
        host='db.local',
        port=5432,
        database='trademark_monitor',
        user='postgres',
        password=SecretStr('s3cret'),
    )
    assert db.host == 'db.local'
    assert db.port == 5432
    assert db.password.get_secret_value() == 's3cret'
    assert repr(db.password) == "SecretStr('**********')"


def test_database_config_is_frozen():
    db = DatabaseConfig(
        host='db.local',
        port=5432,
        database='t',
        user='u',
        password=SecretStr('p'),
    )
    with pytest.raises(ValidationError):
        db.host = 'other'  # type: ignore[misc]


def test_database_config_port_validation():
    with pytest.raises(ValidationError):
        DatabaseConfig(
            host='db',
            port=0,
            database='t',
            user='u',
            password=SecretStr('p'),
        )
    with pytest.raises(ValidationError):
        DatabaseConfig(
            host='db',
            port=99999,
            database='t',
            user='u',
            password=SecretStr('p'),
        )


def test_database_config_ssl_mode_validation():
    with pytest.raises(ValidationError):
        DatabaseConfig(
            host='db',
            port=5432,
            database='t',
            user='u',
            password=SecretStr('p'),
            ssl_mode='invalid',
        )


def test_database_config_db_schema_renamed_from_blueprint():
    """Phase 2 D-?: blueprint says ``schema`` but Pydantic shadows BaseModel.schema.

    The Configuration deliverable renamed the Pydantic field to ``db_schema``
    while preserving the description. The data semantics match the blueprint.
    """
    db = DatabaseConfig(
        host='db',
        port=5432,
        database='t',
        user='u',
        password=SecretStr('p'),
    )
    assert db.db_schema == 'public'


# -------------------------------------------------------------------- #
# CommunicationConfig + ReadinessGateConfig
# -------------------------------------------------------------------- #


def test_readiness_gate_config_defaults_5_30_30():
    """Phase 2 D-16 + Batch 3 reconciliation: 5/30/30 verbatim."""
    rgc = ReadinessGateConfig()
    assert rgc.retry_after_starting_seconds == 5
    assert rgc.retry_after_stopping_seconds == 30
    assert rgc.retry_after_not_ready_seconds == 30


def test_readiness_gate_config_zero_forbidden():
    with pytest.raises(ValidationError):
        ReadinessGateConfig(retry_after_starting_seconds=0)
    with pytest.raises(ValidationError):
        ReadinessGateConfig(retry_after_stopping_seconds=0)
    with pytest.raises(ValidationError):
        ReadinessGateConfig(retry_after_not_ready_seconds=0)


def test_readiness_gate_starting_max_300():
    with pytest.raises(ValidationError):
        ReadinessGateConfig(retry_after_starting_seconds=400)


def test_readiness_gate_stopping_max_600():
    rgc = ReadinessGateConfig(retry_after_stopping_seconds=600)
    assert rgc.retry_after_stopping_seconds == 600
    with pytest.raises(ValidationError):
        ReadinessGateConfig(retry_after_stopping_seconds=601)


def test_communication_config_default_tls_required_true():
    """F-26 invariant — tls_required default True."""
    cc = CommunicationConfig(role=Role.SERVER)
    assert cc.tls_required is True


def test_communication_config_includes_readiness_gate():
    cc = CommunicationConfig(role=Role.SERVER)
    assert isinstance(cc.readiness_gate, ReadinessGateConfig)
    assert cc.readiness_gate.retry_after_starting_seconds == 5


def test_connection_profile_fingerprint_validation():
    # Valid sha256 fingerprint = "sha256:" + 64 hex chars.
    cp = ConnectionProfile(
        host='server.local',
        port=8765,
        fingerprint='sha256:' + 'ab' * 32,
    )
    assert cp.fingerprint is not None
    assert cp.fingerprint.startswith('sha256:')


def test_connection_profile_invalid_fingerprint_raises():
    with pytest.raises(ValidationError):
        ConnectionProfile(host='server.local', port=8765, fingerprint='not-a-valid-fingerprint')


# -------------------------------------------------------------------- #
# LocalMachineConfig
# -------------------------------------------------------------------- #


def test_local_machine_config_minimal():
    lmc = LocalMachineConfig(role=Role.STANDALONE)
    assert lmc.role is Role.STANDALONE
    assert lmc.config_schema_version == 1
    assert lmc.first_run_completed is False


def test_local_machine_config_is_frozen():
    lmc = LocalMachineConfig(role=Role.STANDALONE)
    with pytest.raises(ValidationError):
        lmc.theme = 'other'  # type: ignore[misc]


def test_startup_preference_defaults():
    sp = StartupPreference()
    assert sp.enabled is False
    assert sp.quoted_path is None


# -------------------------------------------------------------------- #
# SecurityConfig
# -------------------------------------------------------------------- #


def test_security_config_defaults():
    sc = SecurityConfig()
    assert sc.tls_required is True
    assert sc.plaintext_prohibited is True
    assert sc.secret_backend == 'auto'


# -------------------------------------------------------------------- #
# ServicesConfig
# -------------------------------------------------------------------- #


def test_services_config_aggregate():
    sc = ServicesConfig()
    assert isinstance(sc.import_config, ImportConfig)
    assert isinstance(sc.backup_config, BackupConfig)
    assert isinstance(sc.scheduler_config, SchedulerConfig)
    assert isinstance(sc.notification_config, NotificationConfig)


def test_services_config_defaults():
    sc = ServicesConfig()
    assert sc.import_config.batch_size == 500
    assert sc.backup_config.retention_count == 30
    assert sc.scheduler_config.cycle_interval_seconds == 300
    assert sc.notification_config.alert_threshold_days == 30


# -------------------------------------------------------------------- #
# DatePolicy
# -------------------------------------------------------------------- #


def test_date_policy_defaults():
    dp = DatePolicy(format_priority=('DD/MM/YYYY',))
    assert dp.input_prefixes == ('Due:', 'NEW DEADLINE:', 'Renewal Date:')
    assert dp.two_digit_year_cutoff == 2069
    assert dp.excel_handling.value == 'serial_1900'


def test_date_policy_is_frozen():
    dp = DatePolicy(format_priority=('DD/MM/YYYY',))
    with pytest.raises(ValidationError):
        dp.two_digit_year_cutoff = 2099  # type: ignore[misc]


def test_date_policy_year_cutoff_range():
    with pytest.raises(ValidationError):
        DatePolicy(format_priority=('DD/MM/YYYY',), two_digit_year_cutoff=1969)
    with pytest.raises(ValidationError):
        DatePolicy(format_priority=('DD/MM/YYYY',), two_digit_year_cutoff=2100)


# -------------------------------------------------------------------- #
# UI SettingsPolicy
# -------------------------------------------------------------------- #


def test_settings_policy_minimal():
    sp = SettingsPolicy(current_role=Role.SERVER)
    assert sp.current_role is Role.SERVER
    assert sp.editable_settings == ()
    assert sp.readonly_settings == ()
    assert sp.hidden_settings == ()
