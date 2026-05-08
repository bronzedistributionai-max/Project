"""Shared fixtures for ``services`` unit tests.

Per Phase 6 ``02_decisions_log.md`` D-06 (tests organized by step) +
D-02 (sub-package layout).

Fixtures:

- ``stub_config_provider`` — minimal ``ConfigProvider`` stub for
  PolicyProvider tests (no Phase 2 secret stack needed).
- ``stub_clock`` — re-export of BL's ``FrozenClockProvider`` for cycle tests.
"""

from __future__ import annotations

import pytest

from business_logic.contracts.clock import FrozenClockProvider
from configuration.models.date_policy import DatePolicy
from configuration.models.services_config import (
    NotificationConfig,
    ServicesConfig,
)


class StubConfigProvider:
    """Minimal ``ConfigProvider`` Protocol implementation for tests.

    Exposes only the methods ``SettingsAwarePolicyProvider`` reads
    (``get_services_config()`` + ``get_date_policy()``). Avoids importing
    the Phase 2 secret stack.
    """

    def __init__(
        self,
        *,
        services_config: ServicesConfig | None = None,
        date_policy: DatePolicy | None = None,
    ) -> None:
        self._services_config = services_config or ServicesConfig(
            notification_config=NotificationConfig(
                alert_threshold_days=30,
                danger_threshold_days=7,
                notify_expired=False,
                repeat_notifications=False,
                generation=1,
            ),
        )
        self._date_policy = date_policy or DatePolicy(format_priority=('DD/MM/YYYY',))

    def get_services_config(self) -> ServicesConfig:
        return self._services_config

    def get_date_policy(self) -> DatePolicy:
        return self._date_policy


@pytest.fixture
def stub_config_provider() -> StubConfigProvider:
    """Default-config ``StubConfigProvider`` for PolicyProvider tests."""
    return StubConfigProvider()


@pytest.fixture
def frozen_clock_2026() -> FrozenClockProvider:
    """``FrozenClockProvider`` pinned to 2026-05-08 for deterministic tests."""
    from datetime import date

    return FrozenClockProvider(anchor_date=date(2026, 5, 8))
