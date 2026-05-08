"""Tests for ``business_logic.notifications`` (Step 6 — decide_notification).

Per Phase 5 Implementation Blueprint §22.1 step 6 + §9.14 + RCG-006 / F-025.

Coverage targets (per Blueprint §9.14 — RCG-006 / F-025 regression guards):

EXPIRED dedup distinction (load-bearing for F-025):
- EXPIRED + notify_expired=True + notified_today=False → URGENT.
- EXPIRED + notify_expired=True + notified_today=True → STILL URGENT
  (notified_today MUST NOT suppress EXPIRED-with-NOTIFY_EXPIRED).
- EXPIRED + notify_expired=True + case_id ∈ added_ids → SUPPRESSED
  (ALREADY_DECIDED_IN_CYCLE) — proves cycle-dedup is independent of
  daily-dedup bypass.
- EXPIRED + notify_expired=False → SUPPRESSED (regardless of
  notified_today / added_ids) — proves the policy short-circuit
  precedes both dedup checks.

DANGER / WARNING dedup behavior:
- DANGER + notified_today=False → URGENT.
- DANGER + notified_today=True + repeat=False → SUPPRESSED.
- DANGER + notified_today=True + repeat=True → URGENT (REPEAT reason).
- WARNING + notified_today=False → NORMAL.
- WARNING + notified_today=True + repeat=False → SUPPRESSED.

SAFE / NA always SUPPRESSED.

Cycle / decision invariants:
- Same case_id twice in cycle → ALREADY_DECIDED_IN_CYCLE for any state.
- Cycle dedup short-circuits before daily-dedup branch.
- Evaluation-order regression guard.
- Decision determinism: same input → same output.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from business_logic.contracts.errors import ReasonCode
from business_logic.contracts.results import (
    CycleContext,
    DeadlineStatus,
    NotificationCategory,
)
from business_logic.notifications.notifications import (
    NotificationDecisionInput,
    decide_notification,
)
from tests.unit.business_logic.conftest import StubNotificationPolicy

# ────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────


def _input(
    *,
    case_id: int = 42,
    status: DeadlineStatus = DeadlineStatus.WARNING,
    notified_today: bool = False,
    notify_expired: bool = True,
    repeat_notifications: bool = False,
    added_ids: frozenset[int] = frozenset(),
    cycle_id: str = 'cycle-x',
    current_date: date = date(2026, 4, 15),
) -> NotificationDecisionInput:
    return NotificationDecisionInput(
        case_id=case_id,
        case_status=status,
        notified_today=notified_today,
        policy=StubNotificationPolicy(
            notify_expired=notify_expired,
            repeat_notifications=repeat_notifications,
            generation=1,
        ),
        cycle_context=CycleContext(added_ids=added_ids, cycle_id=cycle_id),
        current_date=current_date,
    )


# ────────────────────────────────────────────────────────────────────────
# EXPIRED dedup distinction (RCG-006 / F-025 regression guards)
# ────────────────────────────────────────────────────────────────────────


class TestExpiredDedupDistinctionF025:
    def test_expired_notify_expired_true_notified_today_false_urgent(self) -> None:
        result = decide_notification(
            _input(status=DeadlineStatus.EXPIRED, notify_expired=True, notified_today=False),
        )
        assert result.should_notify is True
        assert result.category == NotificationCategory.URGENT
        assert result.reason_code == ReasonCode.EXPIRED_NAG

    def test_expired_notify_expired_true_notified_today_true_still_urgent(self) -> None:
        """REGRESSION GUARD (F-025) — ``notified_today=True`` MUST NOT
        suppress EXPIRED-with-NOTIFY_EXPIRED.

        Daily-dedup bypass for EXPIRED is the audit-pinned 2026-04-19
        unlimited-nag contract. If this test starts failing, the F-025
        rule has been violated.
        """
        result = decide_notification(
            _input(status=DeadlineStatus.EXPIRED, notify_expired=True, notified_today=True),
        )
        assert result.should_notify is True
        assert result.category == NotificationCategory.URGENT
        assert result.reason_code == ReasonCode.EXPIRED_NAG, (
            'EXPIRED + notify_expired=True must IGNORE notified_today (F-025 regression guard)'
        )

    def test_expired_notify_expired_true_in_added_ids_suppressed(self) -> None:
        """REGRESSION GUARD (F-025) — same-cycle idempotency applies to
        EXPIRED too. Proves §9.11 cycle dedup is independent of §9.7
        daily-dedup bypass.
        """
        result = decide_notification(
            _input(
                case_id=42,
                status=DeadlineStatus.EXPIRED,
                notify_expired=True,
                notified_today=True,  # daily-dedup would not suppress
                added_ids=frozenset({42}),  # but cycle-dedup does
            ),
        )
        assert result.should_notify is False
        assert result.category == NotificationCategory.SUPPRESSED
        assert result.reason_code == ReasonCode.ALREADY_DECIDED_IN_CYCLE

    def test_expired_notify_expired_false_suppressed(self) -> None:
        """REGRESSION GUARD (F-025) — notify_expired=False short-circuits
        BEFORE cycle-dedup, regardless of notified_today / added_ids.
        """
        result = decide_notification(
            _input(
                case_id=42,
                status=DeadlineStatus.EXPIRED,
                notify_expired=False,
                notified_today=False,
                added_ids=frozenset({42}),  # would normally trigger cycle-dedup
            ),
        )
        assert result.should_notify is False
        assert result.category == NotificationCategory.SUPPRESSED
        assert result.reason_code == ReasonCode.EXPIRED_SUPPRESSED_BY_POLICY, (
            'EXPIRED_SUPPRESSED_BY_POLICY MUST precede ALREADY_DECIDED_IN_CYCLE '
            '(F-025 evaluation-order regression guard)'
        )


# ────────────────────────────────────────────────────────────────────────
# DANGER / WARNING dedup behavior (per Blueprint §9.9)
# ────────────────────────────────────────────────────────────────────────


class TestDangerDecisions:
    def test_first_notify_when_not_notified_today(self) -> None:
        result = decide_notification(_input(status=DeadlineStatus.DANGER, notified_today=False))
        assert result.should_notify is True
        assert result.category == NotificationCategory.URGENT
        assert result.reason_code == ReasonCode.DANGER_FIRST_NOTIFY

    def test_dedup_today_when_notified_and_no_repeat(self) -> None:
        result = decide_notification(
            _input(
                status=DeadlineStatus.DANGER,
                notified_today=True,
                repeat_notifications=False,
            ),
        )
        assert result.should_notify is False
        assert result.category == NotificationCategory.SUPPRESSED
        assert result.reason_code == ReasonCode.DANGER_DEDUP_TODAY

    def test_repeat_when_notified_and_repeat_enabled(self) -> None:
        result = decide_notification(
            _input(
                status=DeadlineStatus.DANGER,
                notified_today=True,
                repeat_notifications=True,
            ),
        )
        assert result.should_notify is True
        assert result.category == NotificationCategory.URGENT
        assert result.reason_code == ReasonCode.DANGER_REPEAT


class TestWarningDecisions:
    def test_first_notify_when_not_notified_today(self) -> None:
        result = decide_notification(_input(status=DeadlineStatus.WARNING, notified_today=False))
        assert result.should_notify is True
        assert result.category == NotificationCategory.NORMAL
        assert result.reason_code == ReasonCode.WARNING_FIRST_NOTIFY

    def test_dedup_today_when_notified_and_no_repeat(self) -> None:
        result = decide_notification(
            _input(
                status=DeadlineStatus.WARNING,
                notified_today=True,
                repeat_notifications=False,
            ),
        )
        assert result.should_notify is False
        assert result.category == NotificationCategory.SUPPRESSED
        assert result.reason_code == ReasonCode.WARNING_DEDUP_TODAY

    def test_repeat_when_notified_and_repeat_enabled(self) -> None:
        result = decide_notification(
            _input(
                status=DeadlineStatus.WARNING,
                notified_today=True,
                repeat_notifications=True,
            ),
        )
        assert result.should_notify is True
        assert result.category == NotificationCategory.NORMAL
        assert result.reason_code == ReasonCode.WARNING_REPEAT


# ────────────────────────────────────────────────────────────────────────
# SAFE / NA always SUPPRESSED
# ────────────────────────────────────────────────────────────────────────


class TestSafeAndNaSuppressed:
    def test_safe_always_suppressed(self) -> None:
        result = decide_notification(_input(status=DeadlineStatus.SAFE))
        assert result.should_notify is False
        assert result.reason_code == ReasonCode.SAFE_NOT_NOTIFIED

    def test_na_always_suppressed(self) -> None:
        result = decide_notification(_input(status=DeadlineStatus.NA))
        assert result.should_notify is False
        assert result.reason_code == ReasonCode.NA_NOT_NOTIFIED


# ────────────────────────────────────────────────────────────────────────
# Cycle dedup invariants (H-2)
# ────────────────────────────────────────────────────────────────────────


class TestCycleDedupInvariants:
    @pytest.mark.parametrize(
        'status',
        [DeadlineStatus.DANGER, DeadlineStatus.WARNING, DeadlineStatus.EXPIRED],
    )
    def test_same_case_id_twice_in_cycle_suppressed(self, status: DeadlineStatus) -> None:
        result = decide_notification(
            _input(
                case_id=42,
                status=status,
                added_ids=frozenset({42}),
            ),
        )
        assert result.should_notify is False
        assert result.reason_code == ReasonCode.ALREADY_DECIDED_IN_CYCLE

    def test_cycle_dedup_short_circuits_before_daily_dedup(self) -> None:
        """REGRESSION GUARD — cycle dedup MUST short-circuit BEFORE the
        daily-dedup branch for DANGER / WARNING.
        """
        # DANGER + notified_today=False would normally → URGENT
        # (DANGER_FIRST_NOTIFY). But case_id ∈ added_ids → cycle dedup.
        result = decide_notification(
            _input(
                case_id=42,
                status=DeadlineStatus.DANGER,
                notified_today=False,
                added_ids=frozenset({42}),
            ),
        )
        assert result.should_notify is False
        assert result.reason_code == ReasonCode.ALREADY_DECIDED_IN_CYCLE


# ────────────────────────────────────────────────────────────────────────
# Determinism (per Blueprint §9.14)
# ────────────────────────────────────────────────────────────────────────


class TestDeterminism:
    def test_same_input_same_output(self) -> None:
        i = _input(status=DeadlineStatus.DANGER, notified_today=False)
        a = decide_notification(i)
        b = decide_notification(i)
        assert a == b

    def test_decision_independent_of_cycle_context_mutation(self) -> None:
        """Per Blueprint §9.3 — BL does NOT mutate ``added_ids``. We
        verify by confirming the input ``added_ids`` is still intact
        post-call (frozenset is immutable so mutation isn't even
        possible — this test locks in the contract).
        """
        i = _input(
            case_id=42,
            status=DeadlineStatus.WARNING,
            added_ids=frozenset({1, 2, 3}),
        )
        decide_notification(i)
        assert i.cycle_context.added_ids == frozenset({1, 2, 3})


# ────────────────────────────────────────────────────────────────────────
# Decision table coverage matrix (lock-in test)
# ────────────────────────────────────────────────────────────────────────


class TestDecisionTableCoverage:
    """Exhaustively walk the (status × notify_expired × repeat × notified_today
    × in_cycle) decision table per Blueprint §9.15.

    The test is parametrized so each combination becomes a separate test
    case; failures pinpoint the exact misclassified row.
    """

    @pytest.mark.parametrize(
        ('status', 'notify_expired', 'repeat', 'notified_today', 'in_cycle', 'expected_reason'),
        [
            # SAFE / NA — always SUPPRESSED.
            (DeadlineStatus.SAFE, True, True, True, True, ReasonCode.SAFE_NOT_NOTIFIED),
            (DeadlineStatus.SAFE, False, False, False, False, ReasonCode.SAFE_NOT_NOTIFIED),
            (DeadlineStatus.NA, True, True, True, True, ReasonCode.NA_NOT_NOTIFIED),
            (DeadlineStatus.NA, False, False, False, False, ReasonCode.NA_NOT_NOTIFIED),
            # EXPIRED + notify_expired=False — always SUPPRESSED.
            (
                DeadlineStatus.EXPIRED,
                False,
                False,
                False,
                False,
                ReasonCode.EXPIRED_SUPPRESSED_BY_POLICY,
            ),
            (
                DeadlineStatus.EXPIRED,
                False,
                True,
                True,
                True,
                ReasonCode.EXPIRED_SUPPRESSED_BY_POLICY,
            ),
            # EXPIRED + notify_expired=True + in_cycle — SUPPRESSED.
            (
                DeadlineStatus.EXPIRED,
                True,
                False,
                False,
                True,
                ReasonCode.ALREADY_DECIDED_IN_CYCLE,
            ),
            # EXPIRED + notify_expired=True + not in_cycle — URGENT.
            (DeadlineStatus.EXPIRED, True, False, False, False, ReasonCode.EXPIRED_NAG),
            (DeadlineStatus.EXPIRED, True, False, True, False, ReasonCode.EXPIRED_NAG),
            (DeadlineStatus.EXPIRED, True, True, True, False, ReasonCode.EXPIRED_NAG),
            # DANGER + in_cycle — SUPPRESSED.
            (DeadlineStatus.DANGER, True, False, False, True, ReasonCode.ALREADY_DECIDED_IN_CYCLE),
            # DANGER + not in_cycle + notified=False — URGENT first.
            (DeadlineStatus.DANGER, True, False, False, False, ReasonCode.DANGER_FIRST_NOTIFY),
            # DANGER + notified=True + repeat=False — SUPPRESSED dedup-today.
            (DeadlineStatus.DANGER, True, False, True, False, ReasonCode.DANGER_DEDUP_TODAY),
            # DANGER + notified=True + repeat=True — URGENT repeat.
            (DeadlineStatus.DANGER, True, True, True, False, ReasonCode.DANGER_REPEAT),
            # WARNING — same matrix as DANGER but different reason codes.
            (DeadlineStatus.WARNING, True, False, False, True, ReasonCode.ALREADY_DECIDED_IN_CYCLE),
            (DeadlineStatus.WARNING, True, False, False, False, ReasonCode.WARNING_FIRST_NOTIFY),
            (DeadlineStatus.WARNING, True, False, True, False, ReasonCode.WARNING_DEDUP_TODAY),
            (DeadlineStatus.WARNING, True, True, True, False, ReasonCode.WARNING_REPEAT),
        ],
    )
    def test_decision_table_row(
        self,
        status: DeadlineStatus,
        notify_expired: bool,
        repeat: bool,
        notified_today: bool,
        in_cycle: bool,
        expected_reason: ReasonCode,
    ) -> None:
        added_ids = frozenset({42}) if in_cycle else frozenset()
        result = decide_notification(
            _input(
                case_id=42,
                status=status,
                notify_expired=notify_expired,
                repeat_notifications=repeat,
                notified_today=notified_today,
                added_ids=added_ids,
            ),
        )
        assert result.reason_code == expected_reason


# ────────────────────────────────────────────────────────────────────────
# Cycle-context immutability via ``replace`` (smoke)
# ────────────────────────────────────────────────────────────────────────


class TestCycleContextImmutability:
    def test_replace_produces_new_context(self) -> None:
        ctx = CycleContext(added_ids=frozenset({1, 2}), cycle_id='c1')
        new_ctx = replace(ctx, added_ids=frozenset({1, 2, 3}))
        # Original unchanged; replace returns a new instance.
        assert ctx.added_ids == frozenset({1, 2})
        assert new_ctx.added_ids == frozenset({1, 2, 3})
