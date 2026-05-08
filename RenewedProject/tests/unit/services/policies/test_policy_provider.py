"""Tests for Phase 6 Step 3 — SettingsAwarePolicyProvider.

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06 + D-07
(Q-PH6-01 resolution = Option-a (split)).
"""

from __future__ import annotations

import pytest

from business_logic.contracts.policies import (
    DatePolicy as BLDatePolicyProto,
)
from business_logic.contracts.policies import (
    DeadLetterPolicy as BLDeadLetterProto,
)
from business_logic.contracts.policies import (
    DedupPolicy as BLDedupProto,
)
from business_logic.contracts.policies import (
    DomainPolicy as BLDomainPolicyProto,
)
from business_logic.contracts.policies import (
    NotificationPolicy as BLNotifProto,
)
from business_logic.contracts.policies import (
    StatusPolicy as BLStatusProto,
)
from business_logic.contracts.policies import (
    ThresholdPolicy as BLThresholdProto,
)
from configuration.models.notification_policy import NotificationPolicy
from configuration.models.services_config import (
    NotificationConfig,
    ServicesConfig,
)
from configuration.models.threshold_policy import ThresholdPolicy
from services.policies import (
    PolicyProvider,
    SettingsAwarePolicyProvider,
)

# ----------------------------------------------------------------- #
# Configuration extension (Q-PH6-01 resolution)
# ----------------------------------------------------------------- #


class TestConfigurationExtension:
    """Verifies the Configuration extension shipped per D-07 / Q-PH6-01."""

    def test_threshold_policy_defaults(self) -> None:
        tp = ThresholdPolicy()
        assert tp.alert_threshold_days == 30
        assert tp.danger_threshold_days == 7
        assert tp.generation == 0

    def test_notification_policy_defaults(self) -> None:
        np = NotificationPolicy()
        assert np.notify_expired is False
        assert np.repeat_notifications is False
        assert np.enabled_globally is True
        assert np.generation == 0

    def test_threshold_policy_satisfies_bl_protocol(self) -> None:
        tp = ThresholdPolicy()
        assert isinstance(tp, BLThresholdProto)

    def test_notification_policy_satisfies_bl_protocol(self) -> None:
        np = NotificationPolicy()
        assert isinstance(np, BLNotifProto)

    def test_threshold_policy_is_frozen(self) -> None:
        from pydantic import ValidationError

        tp = ThresholdPolicy()
        with pytest.raises(ValidationError):
            tp.alert_threshold_days = 15  # type: ignore[misc]

    def test_notification_config_factories(self) -> None:
        nc = NotificationConfig(
            alert_threshold_days=45,
            danger_threshold_days=10,
            notify_expired=True,
            repeat_notifications=True,
            generation=42,
            enabled_globally=False,
            quiet_hours_start='23:00',
            quiet_hours_end='06:30',
        )
        tp = nc.to_threshold_policy()
        assert tp.alert_threshold_days == 45
        assert tp.danger_threshold_days == 10
        assert tp.generation == 42
        np = nc.to_notification_policy()
        assert np.notify_expired is True
        assert np.repeat_notifications is True
        assert np.enabled_globally is False
        assert np.quiet_hours_start == '23:00'
        assert np.generation == 42

    def test_notification_config_backwards_compat(self) -> None:
        # Phase 2's existing test: NotificationConfig() creates with default
        # alert_threshold_days == 30. Must remain true.
        nc = NotificationConfig()
        assert nc.alert_threshold_days == 30


# ----------------------------------------------------------------- #
# DomainPolicyBundle composition
# ----------------------------------------------------------------- #


class TestDomainPolicyBundle:
    def test_bundle_satisfies_bl_domain_policy_protocol(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        bundle = provider.get_domain_policy(scope='workspace1')
        assert isinstance(bundle, BLDomainPolicyProto)

    def test_bundle_subpolicies_satisfy_bl_protocols(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        bundle = provider.get_domain_policy(scope='workspace1')
        assert isinstance(bundle.thresholds, BLThresholdProto)
        assert isinstance(bundle.notifications, BLNotifProto)
        assert isinstance(bundle.dates, BLDatePolicyProto)
        assert isinstance(bundle.status_policy, BLStatusProto)
        assert isinstance(bundle.dedup_policy, BLDedupProto)
        assert isinstance(bundle.dead_letter_policy, BLDeadLetterProto)

    def test_bundle_is_frozen(self, stub_config_provider) -> None:
        from dataclasses import FrozenInstanceError

        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        bundle = provider.get_domain_policy(scope='workspace1')
        with pytest.raises(FrozenInstanceError):
            bundle.required_fields = ('x',)  # type: ignore[misc]


# ----------------------------------------------------------------- #
# SettingsAwarePolicyProvider
# ----------------------------------------------------------------- #


class TestSettingsAwarePolicyProvider:
    def test_get_threshold_policy_reads_from_notification_config(
        self, stub_config_provider
    ) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        tp = provider.get_threshold_policy(scope='workspace1')
        assert tp.alert_threshold_days == 30
        assert tp.danger_threshold_days == 7

    def test_get_notification_policy_reads_from_notification_config(
        self, stub_config_provider
    ) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        np = provider.get_notification_policy(scope='workspace1')
        assert np.notify_expired is False
        assert np.repeat_notifications is False

    def test_get_date_policy_reads_from_config_provider(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        dp = provider.get_date_policy(scope='workspace1')
        assert 'DD/MM/YYYY' in dp.format_priority

    def test_status_policy_default_until_phase_9(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        sp = provider.get_status_policy(scope='workspace1')
        assert sp.max_name_length == 100
        assert sp.allow_create_on_unmapped is True

    def test_dedup_policy_default(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        dp = provider.get_dedup_policy(scope='workspace1')
        assert 'mark_name_no' in dp.fields
        assert 'mark_name_no' in dp.essential_fields

    def test_dead_letter_policy_default(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        dlp = provider.get_dead_letter_policy(scope='workspace1')
        assert dlp.max_attempts == 5
        assert dlp.base_backoff_seconds == 60

    def test_caching_returns_same_instance(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        b1 = provider.get_domain_policy(scope='workspace1')
        b2 = provider.get_domain_policy(scope='workspace1')
        assert b1 is b2

    def test_invalidate_one_scope(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        b1 = provider.get_domain_policy(scope='workspace1')
        provider.invalidate(scope='workspace1')
        b2 = provider.get_domain_policy(scope='workspace1')
        assert b1 is not b2

    def test_invalidate_all_scopes(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        b1 = provider.get_domain_policy(scope='workspace1')
        b2 = provider.get_domain_policy(scope='workspace2')
        provider.invalidate(scope=None)
        b3 = provider.get_domain_policy(scope='workspace1')
        b4 = provider.get_domain_policy(scope='workspace2')
        assert b1 is not b3
        assert b2 is not b4

    def test_concrete_satisfies_policy_provider_protocol(self, stub_config_provider) -> None:
        provider = SettingsAwarePolicyProvider(config_provider=stub_config_provider)
        assert isinstance(provider, PolicyProvider)

    def test_generation_propagation(self) -> None:
        from tests.unit.services.conftest import StubConfigProvider

        services_config = ServicesConfig(
            notification_config=NotificationConfig(
                alert_threshold_days=30,
                danger_threshold_days=7,
                notify_expired=False,
                repeat_notifications=False,
                generation=42,
            ),
        )
        cp = StubConfigProvider(services_config=services_config)
        provider = SettingsAwarePolicyProvider(config_provider=cp)
        bundle = provider.get_domain_policy(scope='workspace1')
        assert bundle.generation == 42
        assert bundle.thresholds.generation == 42
        assert bundle.notifications.generation == 42
