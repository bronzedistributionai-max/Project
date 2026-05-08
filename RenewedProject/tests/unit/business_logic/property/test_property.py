"""Hypothesis property-based tests for ``business_logic``.

Per Phase 5 ``02_decisions_log.md`` D-07 + Blueprint §6.3 +
``decisions/baseline/I21_hypothesis.md``.

Property tests cover invariants the table-driven tests can't easily
exhaust:

1. ``parse_date`` never raises on any input value (per Blueprint §8.11
   public-API-no-raise invariant).
2. ``classify`` is deterministic across random samples (same inputs →
   same output) and respects the canonical 5-status surface (every
   result.status is a valid ``DeadlineStatus``).
3. ``compute_dedup_key`` is deterministic + lower/trim-idempotent
   (calling it twice on the same input yields equal keys; whitespace
   variations collapse).
4. ``classify_dead_letter`` never produces ``RETRY_REQUESTED`` when the
   reason is in the always-GIVE_UP set (regression guard).
5. ``decide_notification`` returns SUPPRESSED for SAFE / NA regardless
   of any other input (regression guard).

Each property uses Hypothesis ``@given`` with bounded strategies — the
tests are pure and fast (no I/O, no DB).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import hypothesis.strategies as st
from hypothesis import given, settings

from business_logic.contracts.results import (
    CycleContext,
    DeadLetterDispositionAction,
    DeadlineStatus,
    FailureReason,
    NotificationCategory,
)
from business_logic.dates.dates import parse_date
from business_logic.dead_letter.dead_letter_rules import (
    DeadLetterDecisionInput,
    classify_dead_letter,
)
from business_logic.deadlines.deadlines import CaseDeadlineInput, classify
from business_logic.deduplication.deduplication import CaseDedupInput, compute_dedup_key
from business_logic.notifications.notifications import (
    NotificationDecisionInput,
    decide_notification,
)
from configuration.models.date_policy import (
    DatePolicy as ConfigurationDatePolicy,
)
from configuration.models.date_policy import (
    ExcelDateHandling,
)
from tests.unit.business_logic.conftest import (
    StubDeadLetterPolicy,
    StubDedupPolicy,
    StubNotificationPolicy,
    StubThresholdPolicy,
)

# ────────────────────────────────────────────────────────────────────────
# Strategies
# ────────────────────────────────────────────────────────────────────────


def _date_policy_strategy() -> st.SearchStrategy[ConfigurationDatePolicy]:
    return st.builds(
        ConfigurationDatePolicy,
        format_priority=st.just(('DD/MM/YYYY', 'YYYY-MM-DD')),
        excel_handling=st.just(ExcelDateHandling.SERIAL_1900),
        locale_months=st.just(()),
        two_digit_year_cutoff=st.integers(min_value=1970, max_value=2099),
        input_prefixes=st.just(('Due:', 'NEW DEADLINE:', 'Renewal Date:')),
        generation=st.just(0),
    )


_dates = st.dates(
    min_value=date(1970, 1, 1),
    max_value=date(2100, 1, 1),
)


# ────────────────────────────────────────────────────────────────────────
# parse_date never raises
# ────────────────────────────────────────────────────────────────────────


class TestParseDateNeverRaises:
    @given(
        value=st.one_of(
            st.text(min_size=0, max_size=100),
            st.integers(min_value=-1_000_000, max_value=1_000_000),
            st.floats(allow_nan=True, allow_infinity=True, width=32),
            st.none(),
            st.booleans(),
            _dates,
        ),
        policy=_date_policy_strategy(),
    )
    @settings(max_examples=200, deadline=None)
    def test_parse_date_public_api_invariant(
        self,
        value: Any,
        policy: ConfigurationDatePolicy,
    ) -> None:
        """Per Blueprint §8.11 — public ``parse_date`` API never raises
        on any input value, including malformed / null / NaT-like
        / unsupported types.

        This property test exercises the invariant across a wide range of
        inputs Hypothesis generates.
        """
        result = parse_date(value, policy)
        # The result MUST always be a DateParseResult; no exception.
        assert isinstance(result.success, bool)


# ────────────────────────────────────────────────────────────────────────
# classify deterministic + canonical status surface
# ────────────────────────────────────────────────────────────────────────


class TestClassifyDeterministic:
    @given(
        deadline=st.one_of(st.none(), _dates),
        is_na=st.booleans(),
        current=_dates,
        alert=st.integers(min_value=0, max_value=365),
        danger=st.integers(min_value=0, max_value=365),
    )
    @settings(max_examples=200, deadline=None)
    def test_same_inputs_same_output(
        self,
        deadline: date | None,
        is_na: bool,
        current: date,
        alert: int,
        danger: int,
    ) -> None:
        policy = StubThresholdPolicy(
            alert_threshold_days=alert,
            danger_threshold_days=danger,
            generation=1,
        )
        i = CaseDeadlineInput(
            deadline_date=deadline,
            is_na=is_na,
            current_date=current,
            policy=policy,
            scope='workspace1',
        )
        a = classify(i)
        b = classify(i)
        assert a == b

    @given(
        deadline=st.one_of(st.none(), _dates),
        is_na=st.booleans(),
        current=_dates,
    )
    @settings(max_examples=200, deadline=None)
    def test_status_is_canonical_enum_member(
        self,
        deadline: date | None,
        is_na: bool,
        current: date,
    ) -> None:
        policy = StubThresholdPolicy(alert_threshold_days=30, danger_threshold_days=7, generation=1)
        result = classify(
            CaseDeadlineInput(
                deadline_date=deadline,
                is_na=is_na,
                current_date=current,
                policy=policy,
                scope=None,
            )
        )
        assert isinstance(result.status, DeadlineStatus)


# ────────────────────────────────────────────────────────────────────────
# compute_dedup_key deterministic + lower/trim idempotent
# ────────────────────────────────────────────────────────────────────────


class TestComputeDedupKeyIdempotent:
    @given(
        name=st.text(min_size=0, max_size=50),
        app_no=st.text(min_size=0, max_size=20),
        country=st.text(min_size=0, max_size=10),
        scope=st.text(
            min_size=1, max_size=20, alphabet=st.characters(min_codepoint=32, max_codepoint=126)
        ),
    )
    @settings(max_examples=200, deadline=None)
    def test_same_input_same_key(
        self,
        name: str,
        app_no: str,
        country: str,
        scope: str,
    ) -> None:
        data = {'trademark_name': name, 'app_no': app_no, 'country': country}
        i = CaseDedupInput(
            case_data=data,
            scope=scope,
            policy=StubDedupPolicy(
                fields=('trademark_name', 'app_no', 'country'),
                essential_fields=frozenset({'trademark_name'}),
            ),
        )
        a = compute_dedup_key(i)
        b = compute_dedup_key(i)
        assert a == b
        assert hash(a) == hash(b)

    @given(
        # Restrict to ASCII letters + digits where ``upper().lower()``
        # round-trips cleanly. Python Unicode case-folding is asymmetric
        # for some characters (e.g. ``'ı'.upper() == 'I'`` but
        # ``'I'.lower() == 'i'``), so this idempotency property only
        # holds for case-symmetric alphabets — that's a Python +
        # Unicode-spec characteristic, not a BL bug. The BL contract
        # is: «apply ``str → strip → lower → NFC``» to whatever input
        # arrives. Equality of two DIFFERENT characters that happen to
        # share an uppercase form is NOT a BL guarantee.
        name=st.text(
            min_size=1,
            max_size=50,
            alphabet=st.characters(
                whitelist_categories=(),
                whitelist_characters='abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
            ),
        ),
    )
    @settings(max_examples=200, deadline=None)
    def test_lower_trim_idempotent_ascii(self, name: str) -> None:
        """``compute_dedup_key`` applies ``str → strip → lower → NFC``.

        Within ASCII letters + digits (case-symmetric alphabet), calling
        it on a name with extra whitespace + uppercase should yield the
        same key as the cleaned form.
        """
        clean = name.strip().lower()
        if not clean:
            return  # skip empty post-cleaning
        cluttered = f'  {name.upper()}  '

        policy = StubDedupPolicy(
            fields=('trademark_name',),
            essential_fields=frozenset({'trademark_name'}),
        )

        a = compute_dedup_key(
            CaseDedupInput(case_data={'trademark_name': clean}, scope='workspace1', policy=policy)
        )
        b = compute_dedup_key(
            CaseDedupInput(
                case_data={'trademark_name': cluttered}, scope='workspace1', policy=policy
            )
        )
        assert a == b


# ────────────────────────────────────────────────────────────────────────
# classify_dead_letter — invariants
# ────────────────────────────────────────────────────────────────────────


class TestClassifyDeadLetterInvariants:
    @given(
        reason=st.sampled_from(
            [
                FailureReason.AUTH_ERROR,
                FailureReason.SERVER_REJECTED,
                FailureReason.CASE_NOT_FOUND,
                FailureReason.PERMANENT_ERROR,
            ]
        ),
        attempts=st.integers(min_value=0, max_value=100),
    )
    @settings(max_examples=100, deadline=None)
    def test_always_give_up_categories_never_retry(
        self,
        reason: FailureReason,
        attempts: int,
    ) -> None:
        result = classify_dead_letter(
            DeadLetterDecisionInput(
                case_id=1,
                failure_reason=reason,
                attempt_count=attempts,
                last_failure_at=datetime(2026, 4, 15, 12, 0, 0, tzinfo=UTC),
                current_date=date(2026, 4, 15),
                policy=StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
            )
        )
        assert result.action == DeadLetterDispositionAction.GIVE_UP
        assert result.next_attempt_after is None

    @given(
        reason=st.sampled_from([FailureReason.TOMBSTONE_RACE, FailureReason.USER_CANCELLED]),
        attempts=st.integers(min_value=0, max_value=100),
    )
    @settings(max_examples=100, deadline=None)
    def test_always_log_only_categories(
        self,
        reason: FailureReason,
        attempts: int,
    ) -> None:
        result = classify_dead_letter(
            DeadLetterDecisionInput(
                case_id=1,
                failure_reason=reason,
                attempt_count=attempts,
                last_failure_at=datetime(2026, 4, 15, 12, 0, 0, tzinfo=UTC),
                current_date=date(2026, 4, 15),
                policy=StubDeadLetterPolicy(max_attempts=5, base_backoff_seconds=60),
            )
        )
        assert result.action == DeadLetterDispositionAction.LOG_ONLY


# ────────────────────────────────────────────────────────────────────────
# decide_notification — SAFE / NA always SUPPRESSED
# ────────────────────────────────────────────────────────────────────────


class TestNotificationInvariants:
    @given(
        case_id=st.integers(min_value=1, max_value=10000),
        notify_expired=st.booleans(),
        repeat=st.booleans(),
        notified_today=st.booleans(),
        in_cycle=st.booleans(),
    )
    @settings(max_examples=100, deadline=None)
    def test_safe_always_suppressed(
        self,
        case_id: int,
        notify_expired: bool,
        repeat: bool,
        notified_today: bool,
        in_cycle: bool,
    ) -> None:
        added_ids = frozenset({case_id}) if in_cycle else frozenset()
        result = decide_notification(
            NotificationDecisionInput(
                case_id=case_id,
                case_status=DeadlineStatus.SAFE,
                notified_today=notified_today,
                policy=StubNotificationPolicy(
                    notify_expired=notify_expired,
                    repeat_notifications=repeat,
                    generation=1,
                ),
                cycle_context=CycleContext(added_ids=added_ids, cycle_id='c1'),
                current_date=date(2026, 4, 15),
            )
        )
        assert result.should_notify is False
        assert result.category == NotificationCategory.SUPPRESSED

    @given(
        case_id=st.integers(min_value=1, max_value=10000),
        notify_expired=st.booleans(),
        repeat=st.booleans(),
        notified_today=st.booleans(),
        in_cycle=st.booleans(),
    )
    @settings(max_examples=100, deadline=None)
    def test_na_always_suppressed(
        self,
        case_id: int,
        notify_expired: bool,
        repeat: bool,
        notified_today: bool,
        in_cycle: bool,
    ) -> None:
        added_ids = frozenset({case_id}) if in_cycle else frozenset()
        result = decide_notification(
            NotificationDecisionInput(
                case_id=case_id,
                case_status=DeadlineStatus.NA,
                notified_today=notified_today,
                policy=StubNotificationPolicy(
                    notify_expired=notify_expired,
                    repeat_notifications=repeat,
                    generation=1,
                ),
                cycle_context=CycleContext(added_ids=added_ids, cycle_id='c1'),
                current_date=date(2026, 4, 15),
            )
        )
        assert result.should_notify is False
        assert result.category == NotificationCategory.SUPPRESSED

    @given(
        notify_expired=st.booleans(),
        repeat=st.booleans(),
        notified_today=st.booleans(),
    )
    @settings(max_examples=100, deadline=None)
    def test_expired_with_notify_expired_true_never_dedupes_via_notified_today(
        self,
        notify_expired: bool,
        repeat: bool,
        notified_today: bool,
    ) -> None:
        """REGRESSION GUARD (F-025) — when ``notify_expired=True`` AND
        case_id is NOT in cycle dedup, EXPIRED MUST NOT be suppressed
        via ``notified_today``.
        """
        if not notify_expired:
            return  # skip: this property only covers notify_expired=True
        result = decide_notification(
            NotificationDecisionInput(
                case_id=42,
                case_status=DeadlineStatus.EXPIRED,
                notified_today=notified_today,
                policy=StubNotificationPolicy(
                    notify_expired=True,
                    repeat_notifications=repeat,
                    generation=1,
                ),
                cycle_context=CycleContext(added_ids=frozenset(), cycle_id='c1'),
                current_date=date(2026, 4, 15),
            )
        )
        # EXPIRED + notify_expired=True + NOT in cycle → URGENT.
        assert result.should_notify is True
        assert result.category == NotificationCategory.URGENT
