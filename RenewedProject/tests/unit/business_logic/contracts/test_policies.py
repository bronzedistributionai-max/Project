"""Tests for ``business_logic.policies`` (Step 2 — Protocol contracts).

Per Phase 5 Implementation Blueprint §22.1 step 2 + §13 + Phase 5 D-10.

Coverage targets:
- Each Protocol is structurally satisfied by a trivial frozen dataclass
  (proves the Phase-5-D-10 duck-typing pattern works without Pydantic).
- Each Protocol is ``@runtime_checkable`` (so isinstance is meaningful).
- Phase 2's shipped ``configuration.models.date_policy.DatePolicy`` Pydantic
  model satisfies the BL ``DatePolicy`` Protocol structurally — proves the
  BL-Configuration boundary contract.
- Phase 6 prerequisite: BL Protocols include the missing ``notify_expired``
  / ``repeat_notifications`` / ``generation`` fields that Phase 2's
  ``NotificationConfig`` does NOT yet have — verifies the gap is real and
  documented in ``new_findings/03_*.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from business_logic.contracts.policies import (
    DatePolicy,
    DeadLetterPolicy,
    DedupPolicy,
    DomainPolicy,
    NotificationPolicy,
    StatusPolicy,
    ThresholdPolicy,
)
from configuration.models.date_policy import (
    DatePolicy as ConfigurationDatePolicy,
)
from configuration.models.date_policy import (
    ExcelDateHandling,
    MonthLocale,
)

if TYPE_CHECKING:
    pass


# ────────────────────────────────────────────────────────────────────────
# Trivial dataclass implementations satisfying the Protocols
# (per Phase 5 D-10 — BL tests use stdlib dataclasses, NOT Pydantic).
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _StubThresholdPolicy:
    alert_threshold_days: int
    danger_threshold_days: int
    generation: int


@dataclass(frozen=True, slots=True)
class _StubNotificationPolicy:
    notify_expired: bool
    repeat_notifications: bool
    generation: int


@dataclass(frozen=True, slots=True)
class _StubStatusPolicy:
    max_name_length: int
    allow_create_on_unmapped: bool
    fuzzy_match_threshold: float


@dataclass(frozen=True, slots=True)
class _StubDedupPolicy:
    fields: tuple[str, ...]
    essential_fields: frozenset[str]


@dataclass(frozen=True, slots=True)
class _StubDeadLetterPolicy:
    max_attempts: int
    base_backoff_seconds: int


# ────────────────────────────────────────────────────────────────────────
# Per-Protocol structural-fit tests
# ────────────────────────────────────────────────────────────────────────


class TestThresholdPolicyProtocol:
    def test_stdlib_dataclass_satisfies(self) -> None:
        stub = _StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7, generation=1)
        assert isinstance(stub, ThresholdPolicy)


class TestNotificationPolicyProtocol:
    def test_stdlib_dataclass_satisfies(self) -> None:
        stub = _StubNotificationPolicy(
            notify_expired=True,
            repeat_notifications=False,
            generation=1,
        )
        assert isinstance(stub, NotificationPolicy)


class TestDatePolicyProtocol:
    def test_stdlib_dataclass_satisfies(self) -> None:
        @dataclass(frozen=True, slots=True)
        class _StubDatePolicy:
            format_priority: tuple[str, ...]
            excel_handling: ExcelDateHandling
            locale_months: tuple[MonthLocale, ...]
            two_digit_year_cutoff: int
            input_prefixes: tuple[str, ...]
            generation: int

        stub = _StubDatePolicy(
            format_priority=('DD/MM/YYYY',),
            excel_handling=ExcelDateHandling.SERIAL_1900,
            locale_months=(),
            two_digit_year_cutoff=2069,
            input_prefixes=('Due:', 'NEW DEADLINE:', 'Renewal Date:'),
            generation=1,
        )
        assert isinstance(stub, DatePolicy)

    def test_phase_2_pydantic_datepolicy_satisfies_bl_protocol(self) -> None:
        """Phase 2's shipped ``configuration.models.date_policy.DatePolicy``
        Pydantic v2 model MUST satisfy the BL ``DatePolicy`` Protocol
        structurally per Phase 5 D-10.

        This test is the **regression guard** for the BL-Configuration
        boundary contract. If Phase 2 ever drops a required field, this
        test fails loudly.
        """
        cfg_policy = ConfigurationDatePolicy(
            format_priority=('DD/MM/YYYY',),
            excel_handling=ExcelDateHandling.SERIAL_1900,
            locale_months=(),
            two_digit_year_cutoff=2069,
            input_prefixes=('Due:',),
            generation=0,
        )
        assert isinstance(cfg_policy, DatePolicy), (
            'Phase 2 DatePolicy Pydantic model must satisfy BL DatePolicy Protocol'
        )


class TestStatusPolicyProtocol:
    def test_stdlib_dataclass_satisfies(self) -> None:
        stub = _StubStatusPolicy(
            max_name_length=100,
            allow_create_on_unmapped=False,
            fuzzy_match_threshold=0.85,
        )
        assert isinstance(stub, StatusPolicy)


class TestDedupPolicyProtocol:
    def test_stdlib_dataclass_satisfies(self) -> None:
        stub = _StubDedupPolicy(
            fields=('trademark_name', 'app_no', 'country'),
            essential_fields=frozenset({'trademark_name'}),
        )
        assert isinstance(stub, DedupPolicy)


class TestDeadLetterPolicyProtocol:
    def test_stdlib_dataclass_satisfies(self) -> None:
        stub = _StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60)
        assert isinstance(stub, DeadLetterPolicy)


class TestDomainPolicyProtocol:
    def test_composite_carries_all_sub_policies(self) -> None:
        @dataclass(frozen=True, slots=True)
        class _StubDatePolicy:
            format_priority: tuple[str, ...] = ('DD/MM/YYYY',)
            excel_handling: ExcelDateHandling = ExcelDateHandling.SERIAL_1900
            locale_months: tuple[MonthLocale, ...] = ()
            two_digit_year_cutoff: int = 2069
            input_prefixes: tuple[str, ...] = ('Due:',)
            generation: int = 1

        @dataclass(frozen=True, slots=True)
        class _StubDomainPolicy:
            thresholds: ThresholdPolicy
            notifications: NotificationPolicy
            dates: DatePolicy
            status_policy: StatusPolicy
            dedup_policy: DedupPolicy
            dead_letter_policy: DeadLetterPolicy
            required_fields: tuple[str, ...]
            generation: int

        stub = _StubDomainPolicy(
            thresholds=_StubThresholdPolicy(30, 7, 1),
            notifications=_StubNotificationPolicy(True, False, 1),
            dates=_StubDatePolicy(),
            status_policy=_StubStatusPolicy(100, False, 0.85),
            dedup_policy=_StubDedupPolicy(('trademark_name',), frozenset({'trademark_name'})),
            dead_letter_policy=_StubDeadLetterPolicy(5, 60),
            required_fields=('trademark_name',),
            generation=1,
        )
        assert isinstance(stub, DomainPolicy)


# ────────────────────────────────────────────────────────────────────────
# Phase 6 prerequisite — RESOLVED in Phase 6 D-07 (Q-PH6-01 = split).
# Configuration now ships ``ThresholdPolicy`` + ``NotificationPolicy`` as
# separate Pydantic models; ``NotificationConfig`` is a transitional
# aggregate that includes the missing fields for backwards compat.
# ────────────────────────────────────────────────────────────────────────


class TestPhase6ConfigurationExtensionGapClosed:
    """Per Phase 6 ``02_decisions_log.md`` D-07 (Q-PH6-01 resolution).

    Phase 5 D-10 documented the gap as a Phase 6 prerequisite. Phase 6 D-07
    resolves it by adding ``ThresholdPolicy`` + ``NotificationPolicy`` as
    canonical typed views and extending ``NotificationConfig`` (transitional
    aggregate) with ``notify_expired`` + ``repeat_notifications`` +
    ``generation`` fields. This test verifies the closure.
    """

    def test_phase6_d07_added_required_fields_to_notification_config(self) -> None:
        from configuration.models.services_config import NotificationConfig

        # The Pydantic v2 model exposes ``model_fields`` describing schema.
        # Access on class (not instance) per Pydantic V2.11+ deprecation.
        field_names = set(NotificationConfig.model_fields.keys())
        # Phase 6 D-07 added these fields to the transitional aggregate:
        assert 'notify_expired' in field_names, (
            'Phase 6 D-07 (Q-PH6-01 resolution) — see decisions/new_findings/03_*.md'
        )
        assert 'repeat_notifications' in field_names, (
            'Phase 6 D-07 (Q-PH6-01 resolution) — see decisions/new_findings/03_*.md'
        )
        assert 'generation' in field_names, (
            'Phase 6 D-07 (Q-PH6-01 resolution) — see decisions/new_findings/03_*.md'
        )

    def test_phase6_d07_canonical_typed_views_satisfy_bl_protocols(self) -> None:
        """The canonical Pydantic typed views (Q-PH6-01 = Option-a split)
        satisfy BL NotificationPolicy + ThresholdPolicy Protocols structurally.
        """
        from business_logic.contracts.policies import (
            NotificationPolicy as BLNotificationPolicy,
        )
        from business_logic.contracts.policies import (
            ThresholdPolicy as BLThresholdPolicy,
        )
        from configuration.models.notification_policy import (
            NotificationPolicy as ConfigNotificationPolicy,
        )
        from configuration.models.threshold_policy import (
            ThresholdPolicy as ConfigThresholdPolicy,
        )

        np = ConfigNotificationPolicy()
        tp = ConfigThresholdPolicy()
        assert isinstance(np, BLNotificationPolicy)
        assert isinstance(tp, BLThresholdPolicy)

    def test_phase6_d07_notification_config_factory_methods(self) -> None:
        """The transitional aggregate ``NotificationConfig`` provides
        factory methods to construct canonical typed views (Phase 6 D-07).
        """
        from configuration.models.notification_policy import NotificationPolicy
        from configuration.models.services_config import NotificationConfig
        from configuration.models.threshold_policy import ThresholdPolicy

        cfg = NotificationConfig()
        assert isinstance(cfg.to_threshold_policy(), ThresholdPolicy)
        assert isinstance(cfg.to_notification_policy(), NotificationPolicy)
