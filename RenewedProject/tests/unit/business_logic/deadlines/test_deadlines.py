"""Tests for ``business_logic.deadlines`` (Step 4 — classify).

Per Phase 5 Implementation Blueprint §22.1 step 4 + §7.12 + Phase 5 D-04.

Coverage targets (per Blueprint §7.12 + §7.16):
- 5 status tests (NA / EXPIRED / DANGER / WARNING / SAFE).
- CR-4 clamp tests: invalid policy → clamped behavior + collapse on alert==0.
- CLI-07 inconsistency: ``is_na=True + deadline_date=set`` → consistency warning.
- Determinism: same inputs → same output.
- Boundary tests: ``days=danger_threshold``, ``days=alert_threshold``,
  ``days=alert+1``.
- No ``date.today()`` in classify (verified via ``test_clock.py`` static
  scan — applies to all BL modules).
- Ordering invariant: NA wins over EXPIRED + DANGER + WARNING + SAFE.
"""

from __future__ import annotations

from datetime import date

import pytest

from business_logic.contracts.errors import ReasonCode
from business_logic.contracts.results import DeadlineStatus
from business_logic.deadlines.deadlines import CaseDeadlineInput, _clamp_thresholds, classify
from tests.unit.business_logic.conftest import StubThresholdPolicy

# ────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────


def _make_input(
    *,
    deadline_date: date | None,
    is_na: bool,
    current_date: date = date(2026, 4, 15),
    policy: StubThresholdPolicy | None = None,
    scope: str | None = 'workspace1',
) -> CaseDeadlineInput:
    return CaseDeadlineInput(
        deadline_date=deadline_date,
        is_na=is_na,
        current_date=current_date,
        policy=policy or StubThresholdPolicy(),
        scope=scope,
    )


# ────────────────────────────────────────────────────────────────────────
# Status branch tests (per Blueprint §7.12)
# ────────────────────────────────────────────────────────────────────────


class TestStatusBranches:
    def test_na_via_is_na_flag(self) -> None:
        result = classify(_make_input(deadline_date=None, is_na=True))
        assert result.status == DeadlineStatus.NA
        assert result.days_remaining is None

    def test_na_via_missing_deadline(self) -> None:
        result = classify(_make_input(deadline_date=None, is_na=False))
        assert result.status == DeadlineStatus.NA
        assert result.days_remaining is None
        assert result.consistency_warning is None

    def test_expired_when_days_remaining_negative(self) -> None:
        result = classify(
            _make_input(deadline_date=date(2026, 4, 14), is_na=False)
        )  # current_date is 2026-04-15
        assert result.status == DeadlineStatus.EXPIRED
        assert result.days_remaining == -1

    def test_expired_long_past_no_upper_bound(self) -> None:
        """Per Blueprint §7.7 + legacy §5.7 — EXPIRED has no upper bound."""
        result = classify(_make_input(deadline_date=date(2020, 1, 1), is_na=False))
        assert result.status == DeadlineStatus.EXPIRED
        assert result.days_remaining is not None
        assert result.days_remaining < -1000

    def test_danger_at_zero_days(self) -> None:
        """Per Blueprint §7.8 — DANGER includes 0 days (today is deadline)."""
        result = classify(_make_input(deadline_date=date(2026, 4, 15), is_na=False))
        assert result.status == DeadlineStatus.DANGER
        assert result.days_remaining == 0

    def test_danger_at_threshold_inclusive(self) -> None:
        """Per Blueprint §7.8 — ``days <= danger_threshold`` is DANGER."""
        result = classify(
            _make_input(
                deadline_date=date(2026, 4, 22),  # 7 days from 2026-04-15
                is_na=False,
                policy=StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7),
            )
        )
        assert result.status == DeadlineStatus.DANGER
        assert result.days_remaining == 7

    def test_warning_just_above_danger(self) -> None:
        result = classify(
            _make_input(
                deadline_date=date(2026, 4, 23),  # 8 days
                is_na=False,
                policy=StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7),
            )
        )
        assert result.status == DeadlineStatus.WARNING
        assert result.days_remaining == 8

    def test_warning_at_alert_threshold_inclusive(self) -> None:
        """Per Blueprint §7.9 — ``days <= alert_threshold`` is WARNING."""
        result = classify(
            _make_input(
                deadline_date=date(2026, 5, 15),  # 30 days
                is_na=False,
                policy=StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7),
            )
        )
        assert result.status == DeadlineStatus.WARNING
        assert result.days_remaining == 30

    def test_safe_above_alert(self) -> None:
        result = classify(
            _make_input(
                deadline_date=date(2026, 5, 16),  # 31 days
                is_na=False,
                policy=StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7),
            )
        )
        assert result.status == DeadlineStatus.SAFE
        assert result.days_remaining == 31


# ────────────────────────────────────────────────────────────────────────
# CR-4 clamp tests (per Blueprint §7.5 + legacy §3.3)
# ────────────────────────────────────────────────────────────────────────


class TestCR4Clamp:
    def test_invalid_alert_negative_clamped_to_zero(self) -> None:
        clamped_alert, clamped_danger = _clamp_thresholds(
            StubThresholdPolicy(alert_threshold_days=-5, danger_threshold_days=-2)
        )
        assert clamped_alert == 0
        assert clamped_danger == 0

    def test_danger_geq_alert_collapses_to_alert_minus_one(self) -> None:
        """Per Blueprint §7.5 — when ``danger >= alert`` and ``alert > 0``,
        clamp ``danger = alert - 1``.
        """
        clamped_alert, clamped_danger = _clamp_thresholds(
            StubThresholdPolicy(alert_threshold_days=10, danger_threshold_days=20)
        )
        assert clamped_alert == 10
        assert clamped_danger == 9

    def test_alert_zero_collapses_danger_to_zero(self) -> None:
        """Per Blueprint §7.5 — when ``alert == 0``, clamp ``danger = 0``
        (single-day alert config).
        """
        clamped_alert, clamped_danger = _clamp_thresholds(
            StubThresholdPolicy(alert_threshold_days=0, danger_threshold_days=5)
        )
        assert clamped_alert == 0
        assert clamped_danger == 0

    def test_classify_uses_clamped_thresholds_invariant(self) -> None:
        """Invalid policy ``alert=10, danger=20`` clamps to ``(10, 9)``."""
        result = classify(
            _make_input(
                deadline_date=date(2026, 4, 24),  # 9 days from 2026-04-15
                is_na=False,
                policy=StubThresholdPolicy(alert_threshold_days=10, danger_threshold_days=20),
            )
        )
        assert result.status == DeadlineStatus.DANGER  # 9 <= clamped_danger=9
        result_above = classify(
            _make_input(
                deadline_date=date(2026, 4, 25),  # 10 days
                is_na=False,
                policy=StubThresholdPolicy(alert_threshold_days=10, danger_threshold_days=20),
            )
        )
        assert result_above.status == DeadlineStatus.WARNING  # 10 in (9, 10]

    def test_clamping_idempotent(self) -> None:
        """Per Blueprint §7.5 — ``classify`` should be idempotent under
        re-clamping a pre-clamped policy.
        """
        a = _clamp_thresholds(StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7))
        b = _clamp_thresholds(
            StubThresholdPolicy(alert_threshold_days=a[0], danger_threshold_days=a[1])
        )
        assert a == b


# ────────────────────────────────────────────────────────────────────────
# CLI-07 inconsistency detection (per Blueprint §7.6)
# ────────────────────────────────────────────────────────────────────────


class TestCLI07ConsistencyWarning:
    def test_is_na_with_deadline_set_emits_warning(self) -> None:
        result = classify(
            _make_input(
                deadline_date=date(2026, 5, 1),
                is_na=True,
            )
        )
        assert result.status == DeadlineStatus.NA
        assert result.consistency_warning is not None
        assert result.consistency_warning.code == ReasonCode.INCONSISTENT_NA_WITH_DATE

    def test_consistency_warning_carries_log_once_key_hint(self) -> None:
        """Per Blueprint §7.6 — ``log_once_key`` is a hint for caller's
        dedup. BL has no logging state itself.
        """
        result = classify(
            _make_input(
                deadline_date=date(2026, 5, 1),
                is_na=True,
            )
        )
        assert result.consistency_warning is not None
        assert result.consistency_warning.log_once_key is not None

    def test_no_warning_when_consistent(self) -> None:
        result_na = classify(_make_input(deadline_date=None, is_na=True))
        assert result_na.consistency_warning is None
        result_safe = classify(
            _make_input(
                deadline_date=date(2026, 5, 16),
                is_na=False,
            )
        )
        assert result_safe.consistency_warning is None


# ────────────────────────────────────────────────────────────────────────
# NA-wins ordering (per legacy §4.3 + Architecture §7.11)
# ────────────────────────────────────────────────────────────────────────


class TestNaWinsOrdering:
    def test_is_na_overrides_expired_classification(self) -> None:
        """``is_na=True`` MUST return NA even when deadline_date is in
        the past (would otherwise be EXPIRED).
        """
        result = classify(
            _make_input(
                deadline_date=date(2020, 1, 1),  # would be EXPIRED
                is_na=True,
            )
        )
        assert result.status == DeadlineStatus.NA

    def test_is_na_overrides_safe_classification(self) -> None:
        """``is_na=True`` MUST return NA even when deadline_date is far future."""
        result = classify(
            _make_input(
                deadline_date=date(2050, 1, 1),  # would be SAFE
                is_na=True,
            )
        )
        assert result.status == DeadlineStatus.NA


# ────────────────────────────────────────────────────────────────────────
# Determinism (per Blueprint §7.16 + §7.12)
# ────────────────────────────────────────────────────────────────────────


class TestDeterminism:
    @pytest.mark.parametrize(
        ('deadline', 'is_na', 'current'),
        [
            (date(2026, 4, 15), False, date(2026, 4, 15)),
            (date(2026, 5, 1), False, date(2026, 4, 15)),
            (date(2025, 1, 1), False, date(2026, 4, 15)),
            (None, True, date(2026, 4, 15)),
        ],
    )
    def test_same_inputs_same_output(
        self,
        deadline: date | None,
        is_na: bool,
        current: date,
    ) -> None:
        a = classify(_make_input(deadline_date=deadline, is_na=is_na, current_date=current))
        b = classify(_make_input(deadline_date=deadline, is_na=is_na, current_date=current))
        assert a == b

    def test_independent_of_system_clock(self) -> None:
        """Per Blueprint §7.4 + §7.10 — ``classify`` MUST NOT depend on
        the system clock. We verify by constructing two inputs with
        different ``current_date`` values that should produce different
        outputs — proving the function reads ``current_date`` from the
        input and never from the system clock.
        """
        deadline = date(2026, 5, 15)  # fixed
        a = classify(
            _make_input(deadline_date=deadline, is_na=False, current_date=date(2026, 4, 15))
        )
        b = classify(
            _make_input(deadline_date=deadline, is_na=False, current_date=date(2026, 5, 1))
        )
        # 30 days from 4/15 = WARNING (alert=30); 14 days from 5/1 = WARNING.
        # The point: the SAME deadline produces DIFFERENT days_remaining.
        assert a.days_remaining == 30
        assert b.days_remaining == 14
