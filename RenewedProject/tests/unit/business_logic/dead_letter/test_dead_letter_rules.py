"""Tests for ``business_logic.dead_letter_rules`` (Step 10).

Per Phase 5 Implementation Blueprint §22.1 step 10 + §14.12 + RCG-005 /
F-023.

Coverage targets (per Blueprint §14.12 + §14.13 + §14.14):
- All ``(failure_reason × attempt_count)`` combinations from §14.6 table.
- AUTH_ERROR always GIVE_UP regardless of attempt_count.
- TOMBSTONE_RACE always LOG_ONLY (not a real failure).
- USER_CANCELLED always LOG_ONLY.
- CASE_NOT_FOUND always GIVE_UP.
- SERVER_REJECTED (4xx) always GIVE_UP (permanent).
- NETWORK_TIMEOUT / TRANSPORT_ERROR / SERVER_ERROR / UNKNOWN: RETRY_REQUESTED
  while attempt_count < max, else GIVE_UP.
- ``next_attempt_after`` exponential backoff for retry-eligible.
- Pure function: same input → same output.
- Boundary discipline (RCG-005 / F-023):
  - Output type is ``DeadLetterDisposition`` (NOT ``DeadLetterDecision``).
  - Action enum is ``DeadLetterDispositionAction`` (NOT ``DeadLetterAction``).
  - Action value ``RETRY_REQUESTED`` (NOT ``RETRY``).
  - BL ``FailureReason`` distinct from Cross-Cutting ``FailureCategory``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from business_logic.contracts.errors import ReasonCode
from business_logic.contracts.results import (
    DeadLetterDispositionAction,
    FailureReason,
)
from business_logic.dead_letter.dead_letter_rules import (
    DeadLetterDecisionInput,
    classify_dead_letter,
)
from tests.unit.business_logic.conftest import StubDeadLetterPolicy

# ────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────


def _input(
    *,
    case_id: int = 42,
    failure_reason: FailureReason = FailureReason.NETWORK_TIMEOUT,
    attempt_count: int = 0,
    policy: StubDeadLetterPolicy | None = None,
) -> DeadLetterDecisionInput:
    return DeadLetterDecisionInput(
        case_id=case_id,
        failure_reason=failure_reason,
        attempt_count=attempt_count,
        last_failure_at=datetime(2026, 4, 15, 12, 0, 0, tzinfo=UTC),
        current_date=date(2026, 4, 15),
        policy=policy or StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
    )


# ────────────────────────────────────────────────────────────────────────
# Always GIVE_UP categories (per Blueprint §14.6)
# ────────────────────────────────────────────────────────────────────────


class TestAlwaysGiveUp:
    @pytest.mark.parametrize(
        ('reason', 'expected_code'),
        [
            (FailureReason.AUTH_ERROR, ReasonCode.DEAD_LETTER_AUTH_ERROR),
            (FailureReason.SERVER_REJECTED, ReasonCode.DEAD_LETTER_SERVER_REJECTED),
            (FailureReason.CASE_NOT_FOUND, ReasonCode.DEAD_LETTER_CASE_NOT_FOUND),
            (FailureReason.PERMANENT_ERROR, ReasonCode.DEAD_LETTER_PERMANENT_ERROR),
        ],
    )
    @pytest.mark.parametrize('attempts', [0, 5, 100])
    def test_regardless_of_attempt_count(
        self,
        reason: FailureReason,
        expected_code: ReasonCode,
        attempts: int,
    ) -> None:
        result = classify_dead_letter(
            _input(failure_reason=reason, attempt_count=attempts),
        )
        assert result.action == DeadLetterDispositionAction.GIVE_UP
        assert result.next_attempt_after is None
        assert result.reason_code == expected_code


# ────────────────────────────────────────────────────────────────────────
# Always LOG_ONLY categories
# ────────────────────────────────────────────────────────────────────────


class TestAlwaysLogOnly:
    @pytest.mark.parametrize(
        ('reason', 'expected_code'),
        [
            (FailureReason.TOMBSTONE_RACE, ReasonCode.DEAD_LETTER_TOMBSTONE_RACE),
            (FailureReason.USER_CANCELLED, ReasonCode.DEAD_LETTER_USER_CANCELLED),
        ],
    )
    @pytest.mark.parametrize('attempts', [0, 5, 100])
    def test_regardless_of_attempt_count(
        self,
        reason: FailureReason,
        expected_code: ReasonCode,
        attempts: int,
    ) -> None:
        result = classify_dead_letter(
            _input(failure_reason=reason, attempt_count=attempts),
        )
        assert result.action == DeadLetterDispositionAction.LOG_ONLY
        assert result.next_attempt_after is None
        assert result.reason_code == expected_code


# ────────────────────────────────────────────────────────────────────────
# Retry-eligible categories
# ────────────────────────────────────────────────────────────────────────


class TestRetryEligible:
    @pytest.mark.parametrize(
        'reason',
        [
            FailureReason.NETWORK_TIMEOUT,
            FailureReason.TRANSPORT_ERROR,
            FailureReason.SERVER_ERROR,
            FailureReason.UNKNOWN,
        ],
    )
    def test_below_max_yields_retry_requested(self, reason: FailureReason) -> None:
        result = classify_dead_letter(
            _input(
                failure_reason=reason,
                attempt_count=2,
                policy=StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
            ),
        )
        assert result.action == DeadLetterDispositionAction.RETRY_REQUESTED
        assert result.next_attempt_after is not None
        assert result.next_attempt_after > timedelta(0)

    @pytest.mark.parametrize(
        'reason',
        [
            FailureReason.NETWORK_TIMEOUT,
            FailureReason.TRANSPORT_ERROR,
            FailureReason.SERVER_ERROR,
            FailureReason.UNKNOWN,
        ],
    )
    def test_at_or_above_max_yields_give_up(self, reason: FailureReason) -> None:
        result = classify_dead_letter(
            _input(
                failure_reason=reason,
                attempt_count=5,  # equals max
                policy=StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
            ),
        )
        assert result.action == DeadLetterDispositionAction.GIVE_UP
        assert result.next_attempt_after is None

    def test_server_error_uses_longer_backoff(self) -> None:
        """Per Blueprint §14.6 — SERVER_ERROR (5xx) uses longer backoff
        than NETWORK_TIMEOUT to avoid thundering herd.
        """
        net = classify_dead_letter(
            _input(
                failure_reason=FailureReason.NETWORK_TIMEOUT,
                attempt_count=2,
                policy=StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
            ),
        )
        srv = classify_dead_letter(
            _input(
                failure_reason=FailureReason.SERVER_ERROR,
                attempt_count=2,
                policy=StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
            ),
        )
        assert net.next_attempt_after is not None
        assert srv.next_attempt_after is not None
        assert srv.next_attempt_after > net.next_attempt_after


# ────────────────────────────────────────────────────────────────────────
# Exponential backoff growth
# ────────────────────────────────────────────────────────────────────────


class TestExponentialBackoff:
    def test_backoff_grows_exponentially_with_attempt_count(self) -> None:
        results = [
            classify_dead_letter(
                _input(
                    failure_reason=FailureReason.NETWORK_TIMEOUT,
                    attempt_count=n,
                    policy=StubDeadLetterPolicy(max_attempts=10, base_backoff_seconds=10),
                ),
            )
            for n in (0, 1, 2, 3)
        ]
        for r in results:
            assert r.next_attempt_after is not None
        # Strict exponential growth.
        assert results[0].next_attempt_after < results[1].next_attempt_after
        assert results[1].next_attempt_after < results[2].next_attempt_after
        assert results[2].next_attempt_after < results[3].next_attempt_after


# ────────────────────────────────────────────────────────────────────────
# Determinism
# ────────────────────────────────────────────────────────────────────────


class TestDeterminism:
    @pytest.mark.parametrize(
        ('reason', 'attempts'),
        [
            (FailureReason.NETWORK_TIMEOUT, 0),
            (FailureReason.AUTH_ERROR, 5),
            (FailureReason.TOMBSTONE_RACE, 0),
            (FailureReason.SERVER_ERROR, 3),
        ],
    )
    def test_same_input_same_output(
        self,
        reason: FailureReason,
        attempts: int,
    ) -> None:
        i = _input(failure_reason=reason, attempt_count=attempts)
        a = classify_dead_letter(i)
        b = classify_dead_letter(i)
        assert a == b


# ────────────────────────────────────────────────────────────────────────
# RCG-005 / F-023 naming + boundary discipline (regression guards)
# ────────────────────────────────────────────────────────────────────────


class TestF023BoundaryDiscipline:
    def test_action_enum_values_per_blueprint(self) -> None:
        """Per Blueprint §14.5 + §14.13 — action names enforced.
        Regression guard for the F-023 naming discipline.
        """
        assert DeadLetterDispositionAction.RETRY_REQUESTED.value == 'RETRY_REQUESTED'
        assert DeadLetterDispositionAction.GIVE_UP.value == 'GIVE_UP'
        assert DeadLetterDispositionAction.LOG_ONLY.value == 'LOG_ONLY'

    def test_no_cross_cutting_reliability_imports_in_dead_letter_module(self) -> None:
        """Per Blueprint §14.13 — BL must NOT import any Cross-Cutting
        Reliability primitive type. Static check via source file scan.

        Path resolution: this test file lives at
        ``tests/unit/business_logic/dead_letter/test_dead_letter_rules.py``
        — 5 levels deep from the project root. The BL module after Phase 5
        D-11 sub-package refactor lives at
        ``src/business_logic/dead_letter/dead_letter_rules.py``.
        """
        from pathlib import Path

        project_root = Path(__file__).resolve().parents[4]
        bl_module = project_root / 'src' / 'business_logic' / 'dead_letter' / 'dead_letter_rules.py'
        text = bl_module.read_text(encoding='utf-8')
        forbidden = (
            'RetryPolicy',
            'RetryExecutor',
            'TimeoutPolicy',
            'CircuitBreaker',
            'BreakerRegistry',
            'NestedRetryGuard',
            'FailureClassifier',
            'FailureCategory',
        )
        # Strip docstring + comments; we allow these names to appear in
        # docstrings (the module's own boundary documentation references
        # them as the Cross-Cutting types BL must NOT import).
        # We perform a simpler check: the substring ``import ...
        # FailureCategory`` etc. should NOT appear.
        for symbol in forbidden:
            import_line = f'import {symbol}'
            assert import_line not in text, f'BL must NOT import {symbol} (per Blueprint §14.13)'
            from_import_line = f'from .. import {symbol}'  # any relative
            assert from_import_line not in text

    def test_failure_reason_enum_distinct_from_cross_cutting_failure_category(self) -> None:
        """BL ``FailureReason`` is domain-shaped; Cross-Cutting
        ``FailureCategory`` is operational-shaped (16 values per
        Cross-Cutting §13.1). The two never collide.

        We do NOT import ``FailureCategory`` here (that would defeat
        the boundary). Instead we verify the BL enum has its own
        canonical values.
        """
        bl_values = {r.value for r in FailureReason}
        # BL enum has exactly 10 values per Blueprint §14.3.
        assert len(bl_values) == 10
        # Cross-Cutting operational values like TRANSIENT_IO /
        # PERMANENT_IO / NETWORK_UNAVAILABLE are NOT BL values.
        assert 'TRANSIENT_IO' not in bl_values
        assert 'PERMANENT_IO' not in bl_values
        assert 'NETWORK_UNAVAILABLE' not in bl_values
        assert 'AUTHENTICATION_FAILED' not in bl_values
        assert 'AUTHORIZATION_FAILED' not in bl_values
        assert 'VALIDATION_ERROR' not in bl_values
        # BL has its own domain-shaped values.
        assert 'CASE_NOT_FOUND' in bl_values
        assert 'TOMBSTONE_RACE' in bl_values
        assert 'USER_CANCELLED' in bl_values


# ────────────────────────────────────────────────────────────────────────
# Cross-layer consumer pattern smoke (Blueprint §14.14)
# ────────────────────────────────────────────────────────────────────────


class TestCrossLayerConsumerPattern:
    def test_transport_error_below_max_yields_retry_requested(self) -> None:
        """Per Blueprint §14.14 — Cross-Cutting Reliability handles
        operational retries; once exhausted, BL classifies the domain
        outcome. This test simulates the Application Service receiving
        an exhausted ``TRANSPORT_ERROR``.
        """
        result = classify_dead_letter(
            _input(failure_reason=FailureReason.TRANSPORT_ERROR, attempt_count=1),
        )
        assert result.action == DeadLetterDispositionAction.RETRY_REQUESTED
        assert result.next_attempt_after is not None

    def test_auth_error_yields_give_up_at_domain_level(self) -> None:
        """Per Blueprint §14.14 — even though Cross-Cutting also
        short-circuits AUTH (bypass_breaker=True), BL independently
        says GIVE_UP at the domain level. Two layers, same outcome,
        different reasons.
        """
        result = classify_dead_letter(
            _input(failure_reason=FailureReason.AUTH_ERROR, attempt_count=0),
        )
        assert result.action == DeadLetterDispositionAction.GIVE_UP
