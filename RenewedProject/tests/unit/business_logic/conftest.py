"""Shared fixtures for ``business_logic`` unit tests.

Per Phase 5 Implementation Blueprint §21.2 + Phase 5 D-10.

Fixtures:
- Trivial frozen-dataclass implementations of the BL Protocols
  (per Phase 5 D-10 — BL tests use stdlib dataclasses, NOT Pydantic).
- ``FrozenClockProvider`` is exposed via the BL package itself
  (``business_logic.clock.FrozenClockProvider``); tests import it
  directly when needed.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from configuration.models.date_policy import (
    DatePolicy as ConfigurationDatePolicy,
)
from configuration.models.date_policy import (
    ExcelDateHandling,
)


@dataclass(frozen=True, slots=True)
class StubThresholdPolicy:
    """Trivial ``ThresholdPolicy`` Protocol implementation for tests."""

    alert_threshold_days: int = 30
    danger_threshold_days: int = 7
    generation: int = 1


@dataclass(frozen=True, slots=True)
class StubNotificationPolicy:
    """Trivial ``NotificationPolicy`` Protocol implementation for tests."""

    notify_expired: bool = True
    repeat_notifications: bool = False
    generation: int = 1


@dataclass(frozen=True, slots=True)
class StubDedupPolicy:
    """Trivial ``DedupPolicy`` Protocol implementation for tests."""

    fields: tuple[str, ...] = ('trademark_name', 'app_no', 'country')
    essential_fields: frozenset[str] = frozenset({'trademark_name'})


@dataclass(frozen=True, slots=True)
class StubStatusPolicy:
    """Trivial ``StatusPolicy`` Protocol implementation for tests."""

    max_name_length: int = 100
    allow_create_on_unmapped: bool = False
    fuzzy_match_threshold: float = 0.85


@dataclass(frozen=True, slots=True)
class StubDeadLetterPolicy:
    """Trivial ``DeadLetterPolicy`` Protocol implementation for tests."""

    max_attempts: int = 5
    base_backoff_seconds: int = 60


@pytest.fixture
def threshold_policy() -> StubThresholdPolicy:
    return StubThresholdPolicy()


@pytest.fixture
def notification_policy() -> StubNotificationPolicy:
    return StubNotificationPolicy()


@pytest.fixture
def dedup_policy() -> StubDedupPolicy:
    return StubDedupPolicy()


@pytest.fixture
def status_policy() -> StubStatusPolicy:
    return StubStatusPolicy()


@pytest.fixture
def dead_letter_policy() -> StubDeadLetterPolicy:
    return StubDeadLetterPolicy()


@pytest.fixture
def date_policy_default() -> ConfigurationDatePolicy:
    """Default ``DatePolicy`` matching Configuration Blueprint §5.10.1
    + RCG-005 / F-019 + RCG-004 / F-018.
    """
    return ConfigurationDatePolicy(
        format_priority=(
            'DD/MM/YYYY',
            'DD-MM-YYYY',
            'YYYY-MM-DD',
            'DD MMM YYYY',
            'DD MMMM YYYY',
            'EXCEL_SERIAL',
        ),
        excel_handling=ExcelDateHandling.SERIAL_1900,
        locale_months=(),
        two_digit_year_cutoff=2069,
        input_prefixes=('Due:', 'NEW DEADLINE:', 'Renewal Date:'),
        generation=0,
    )
