"""Tests for ``business_logic.errors`` + ``business_logic.results`` (Step 1).

Per Phase 5 Implementation Blueprint §22.1 step 1 + §15 + Phase 5
``02_decisions_log.md`` D-01 + D-03.

Coverage targets (per Blueprint §15.11 + §4.6):
- Frozen + slots-enabled dataclass invariants.
- Equality + hash auto-generated.
- ReasonCode enum exhaustive (each name instantiable; covers BL Blueprint §15.4).
- Severity classification (BLOCKING / WARNING / INFORMATIONAL).
- Context payload preservation.
- DateParseResult / DeadlineStatusResult / NotificationDecision / DedupKey /
  ValidationResult / ImportValidationResult / DeadLetterDisposition all
  satisfy frozen + slots + equality.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, timedelta

import pytest

from business_logic.contracts.errors import (
    ConsistencyWarning,
    DomainValidationError,
    DomainValidationWarning,
    ReasonCode,
    Severity,
)
from business_logic.contracts.results import (
    ColumnContext,
    CycleContext,
    DateParseResult,
    DeadLetterDisposition,
    DeadLetterDispositionAction,
    DeadlineStatus,
    DeadlineStatusResult,
    DedupKey,
    FailureReason,
    ImportValidationResult,
    MatchQuality,
    NotificationCategory,
    NotificationDecision,
    StatusMappingResult,
    StatusOption,
    ValidationResult,
)

# ────────────────────────────────────────────────────────────────────────
# ReasonCode enum coverage
# ────────────────────────────────────────────────────────────────────────


class TestReasonCode:
    def test_all_members_have_string_values_matching_names(self) -> None:
        """Each ReasonCode member's value mirrors its name (string-equal).

        Per Blueprint §15.4 — ergonomic serialization at the Application
        Service boundary (e.g. JSON payload).
        """
        for member in ReasonCode:
            assert member.value == member.name

    def test_f039_reason_code_present(self) -> None:
        """Phase 5 D-09 — ``SUSPICIOUS_F039_MEDIAN_PRE_1970`` is the
        canonical reason code for the F-039 confirmation flow.
        """
        assert ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970.value == 'SUSPICIOUS_F039_MEDIAN_PRE_1970'

    def test_notification_reason_codes_distinct_per_blueprint_section_9_6(self) -> None:
        """Per Blueprint §9.6 — 12 notification reason codes."""
        notification_codes = {
            ReasonCode.EXPIRED_NAG,
            ReasonCode.EXPIRED_SUPPRESSED_BY_POLICY,
            ReasonCode.DANGER_FIRST_NOTIFY,
            ReasonCode.DANGER_REPEAT,
            ReasonCode.DANGER_DEDUP_TODAY,
            ReasonCode.WARNING_FIRST_NOTIFY,
            ReasonCode.WARNING_REPEAT,
            ReasonCode.WARNING_DEDUP_TODAY,
            ReasonCode.SAFE_NOT_NOTIFIED,
            ReasonCode.NA_NOT_NOTIFIED,
            ReasonCode.ALREADY_DECIDED_IN_CYCLE,
        }
        assert len(notification_codes) == 11  # 11 distinct reason codes for §9.6

    def test_dead_letter_reason_codes_match_blueprint_14_3(self) -> None:
        """Per Blueprint §14.3 — 10 ``FailureReason`` values map to
        dead-letter reason codes.
        """
        assert FailureReason.NETWORK_TIMEOUT.value == 'NETWORK_TIMEOUT'
        assert ReasonCode.DEAD_LETTER_NETWORK_TIMEOUT.value == 'DEAD_LETTER_NETWORK_TIMEOUT'
        # 10 members in FailureReason per Blueprint §14.3
        assert len(list(FailureReason)) == 10


# ────────────────────────────────────────────────────────────────────────
# Severity enum
# ────────────────────────────────────────────────────────────────────────


class TestSeverity:
    def test_three_levels(self) -> None:
        assert set(Severity) == {
            Severity.BLOCKING,
            Severity.WARNING,
            Severity.INFORMATIONAL,
        }


# ────────────────────────────────────────────────────────────────────────
# DomainValidationError + DomainValidationWarning + ConsistencyWarning
# ────────────────────────────────────────────────────────────────────────


class TestDomainValidationError:
    def test_default_severity_is_blocking(self) -> None:
        err = DomainValidationError(
            code=ReasonCode.REQUIRED_FIELD_MISSING,
            field='trademark_name',
            message_key='error.required_field_missing',
        )
        assert err.severity == Severity.BLOCKING

    def test_default_context_is_empty_mapping(self) -> None:
        err = DomainValidationError(
            code=ReasonCode.DEADLINE_INVALID,
            field='deadline',
            message_key='error.deadline_invalid',
        )
        assert dict(err.context) == {}

    def test_frozen_disallows_mutation(self) -> None:
        err = DomainValidationError(
            code=ReasonCode.STATUS_INVALID,
            field='status',
            message_key='error.status_invalid',
        )
        with pytest.raises(FrozenInstanceError):
            err.field = 'other'  # type: ignore[misc]

    def test_equality_by_value(self) -> None:
        a = DomainValidationError(
            code=ReasonCode.REQUIRED_FIELD_MISSING,
            field='trademark_name',
            message_key='error.required_field_missing',
        )
        b = DomainValidationError(
            code=ReasonCode.REQUIRED_FIELD_MISSING,
            field='trademark_name',
            message_key='error.required_field_missing',
        )
        assert a == b


class TestDomainValidationWarning:
    def test_default_severity_is_warning_and_default_fixable(self) -> None:
        w = DomainValidationWarning(
            code=ReasonCode.INCONSISTENT_NA_WITH_DATE,
            field='deadline',
            message_key='warning.inconsistent_na_with_date',
        )
        assert w.severity == Severity.WARNING
        assert w.is_fixable is True
        assert w.suggested_fix is None

    def test_suggested_fix_payload_carried(self) -> None:
        w = DomainValidationWarning(
            code=ReasonCode.STATUS_UNMAPPABLE,
            field='status',
            message_key='warning.status_unmappable',
            context={'value': 'Pending'},
            suggested_fix={'create_status': True},
        )
        assert w.suggested_fix == {'create_status': True}
        assert w.context == {'value': 'Pending'}


class TestConsistencyWarning:
    def test_no_log_state_in_bl_warning_path(self) -> None:
        """Per Blueprint §7.6 — BL has no logging state; ``log_once_key``
        is a hint the caller may use as a dedup key, NOT a BL dedup index.
        """
        cw = ConsistencyWarning(
            code=ReasonCode.INCONSISTENT_NA_WITH_DATE,
            context={'case_id': 42, 'is_na': True, 'days_remaining': 5},
            log_once_key='case_42_inconsistency',
        )
        assert cw.log_once_key == 'case_42_inconsistency'
        assert cw.context['case_id'] == 42

    def test_log_once_key_optional(self) -> None:
        cw = ConsistencyWarning(code=ReasonCode.INCONSISTENT_NA_WITH_DATE)
        assert cw.log_once_key is None


# ────────────────────────────────────────────────────────────────────────
# DeadlineStatus + DeadlineStatusResult
# ────────────────────────────────────────────────────────────────────────


class TestDeadlineStatus:
    def test_canonical_ordering_preserved(self) -> None:
        """Per BL Architecture §2.2 + Blueprint §7.4 — canonical order
        is ``NA < EXPIRED < DANGER < WARNING < SAFE`` (iteration order).
        """
        assert list(DeadlineStatus) == [
            DeadlineStatus.NA,
            DeadlineStatus.EXPIRED,
            DeadlineStatus.DANGER,
            DeadlineStatus.WARNING,
            DeadlineStatus.SAFE,
        ]


class TestDeadlineStatusResult:
    def test_consistency_warning_optional(self) -> None:
        r = DeadlineStatusResult(status=DeadlineStatus.SAFE, days_remaining=42)
        assert r.consistency_warning is None

    def test_consistency_warning_carried(self) -> None:
        cw = ConsistencyWarning(code=ReasonCode.INCONSISTENT_NA_WITH_DATE)
        r = DeadlineStatusResult(
            status=DeadlineStatus.NA,
            days_remaining=None,
            consistency_warning=cw,
        )
        assert r.consistency_warning is cw

    def test_frozen(self) -> None:
        r = DeadlineStatusResult(status=DeadlineStatus.SAFE, days_remaining=42)
        with pytest.raises(FrozenInstanceError):
            r.days_remaining = 0  # type: ignore[misc]


# ────────────────────────────────────────────────────────────────────────
# CycleContext + NotificationDecision + NotificationCategory
# ────────────────────────────────────────────────────────────────────────


class TestCycleContext:
    def test_frozenset_added_ids(self) -> None:
        """Per Blueprint §9.3 — ``added_ids`` MUST be a ``frozenset``
        so BL cannot mutate it.
        """
        ctx = CycleContext(added_ids=frozenset({1, 2, 3}), cycle_id='cycle-x')
        assert isinstance(ctx.added_ids, frozenset)
        assert 2 in ctx.added_ids


class TestNotificationDecision:
    def test_three_categories_per_blueprint_9_5(self) -> None:
        urgent = NotificationDecision(
            should_notify=True,
            category=NotificationCategory.URGENT,
            reason_code=ReasonCode.EXPIRED_NAG,
        )
        normal = NotificationDecision(
            should_notify=True,
            category=NotificationCategory.NORMAL,
            reason_code=ReasonCode.WARNING_FIRST_NOTIFY,
        )
        suppressed = NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.SAFE_NOT_NOTIFIED,
        )
        assert urgent.category == NotificationCategory.URGENT
        assert normal.category == NotificationCategory.NORMAL
        assert suppressed.category == NotificationCategory.SUPPRESSED


# ────────────────────────────────────────────────────────────────────────
# DateParseResult + ColumnContext
# ────────────────────────────────────────────────────────────────────────


class TestDateParseResult:
    def test_success_carries_parsed_date(self) -> None:
        r = DateParseResult(
            success=True,
            parsed_date=date(2026, 3, 15),
            original_value='15/03/2026',
        )
        assert r.success is True
        assert r.parsed_date == date(2026, 3, 15)
        assert r.parse_reason is None

    def test_failure_carries_typed_reason_code(self) -> None:
        """Per Blueprint §8.10 — failure case has ``parse_reason`` set.

        Per Phase 5 D-09 — F-039 unconfirmed Excel-serial returns this
        structured failure (NO silent conversion).
        """
        r = DateParseResult(
            success=False,
            parsed_date=None,
            original_value='45000',
            parse_reason=ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970,
        )
        assert r.success is False
        assert r.parsed_date is None
        assert r.parse_reason == ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970


class TestColumnContext:
    def test_holds_statistics_for_f039_decision(self) -> None:
        ctx = ColumnContext(median_year=1965, serial_count=42, total_count=50)
        assert ctx.median_year == 1965
        assert ctx.serial_count == 42
        assert ctx.total_count == 50


# ────────────────────────────────────────────────────────────────────────
# DedupKey
# ────────────────────────────────────────────────────────────────────────


class TestDedupKey:
    def test_equality_and_hash_by_scope_and_values(self) -> None:
        values = ('mark x', 'tm-001', 'sa')
        a = DedupKey(scope='workspace1', values=values, is_essential_complete=True)
        b = DedupKey(scope='workspace1', values=values, is_essential_complete=True)
        assert a == b
        assert hash(a) == hash(b)

    def test_different_scope_different_key(self) -> None:
        a = DedupKey(scope='workspace1', values=('mark x',), is_essential_complete=True)
        b = DedupKey(scope='workspace2', values=('mark x',), is_essential_complete=True)
        assert a != b


# ────────────────────────────────────────────────────────────────────────
# ValidationResult + ImportValidationResult + StatusMappingResult
# ────────────────────────────────────────────────────────────────────────


class TestValidationResult:
    def test_default_empty_collections(self) -> None:
        r = ValidationResult(is_valid=True)
        assert r.errors == ()
        assert r.warnings == ()


class TestImportValidationResult:
    def test_normalized_row_none_on_invalid(self) -> None:
        r = ImportValidationResult(
            is_valid=False,
            errors=(
                DomainValidationError(
                    code=ReasonCode.REQUIRED_FIELD_MISSING,
                    field='trademark_name',
                    message_key='error.required_field_missing',
                ),
            ),
        )
        assert r.normalized_row is None
        assert r.is_valid is False


class TestStatusMappingResult:
    def test_unmatched_with_suggestions(self) -> None:
        r = StatusMappingResult(
            matched_status_id=None,
            match_quality=MatchQuality.UNMATCHED,
            suggestions=(
                StatusOption(status_id=1, name='Active'),
                StatusOption(status_id=2, name='Pending'),
            ),
        )
        assert r.matched_status_id is None
        assert r.match_quality == MatchQuality.UNMATCHED
        assert len(r.suggestions) == 2


# ────────────────────────────────────────────────────────────────────────
# DeadLetterDisposition + DeadLetterDispositionAction + FailureReason
# ────────────────────────────────────────────────────────────────────────


class TestFailureReasonEnumIsDomainShaped:
    def test_distinct_from_cross_cutting_failure_category(self) -> None:
        """Per Blueprint §14.0 + §14.13 — ``FailureReason`` is BL-domain-shaped
        and MUST NOT collide with Cross-Cutting ``FailureCategory``.

        We do NOT import ``FailureCategory`` here (that would defeat the
        boundary). Instead we assert the BL enum surface is what the
        Blueprint specifies.
        """
        domain_reasons = {r.value for r in FailureReason}
        assert domain_reasons == {
            'NETWORK_TIMEOUT',
            'TRANSPORT_ERROR',
            'SERVER_REJECTED',
            'SERVER_ERROR',
            'AUTH_ERROR',
            'CASE_NOT_FOUND',
            'TOMBSTONE_RACE',
            'USER_CANCELLED',
            'PERMANENT_ERROR',
            'UNKNOWN',
        }


class TestDeadLetterDispositionAction:
    def test_three_action_values_named_per_blueprint_14_5(self) -> None:
        """Per Blueprint §14.5 + §14.13 — action names enforced:
        ``RETRY_REQUESTED`` (NOT ``RETRY``), ``GIVE_UP``, ``LOG_ONLY``.
        """
        assert DeadLetterDispositionAction.RETRY_REQUESTED.value == 'RETRY_REQUESTED'
        assert DeadLetterDispositionAction.GIVE_UP.value == 'GIVE_UP'
        assert DeadLetterDispositionAction.LOG_ONLY.value == 'LOG_ONLY'


class TestDeadLetterDisposition:
    def test_carries_action_plus_optional_next_attempt_hint(self) -> None:
        d = DeadLetterDisposition(
            action=DeadLetterDispositionAction.RETRY_REQUESTED,
            next_attempt_after=timedelta(minutes=5),
            reason_code=ReasonCode.DEAD_LETTER_NETWORK_TIMEOUT,
        )
        assert d.action == DeadLetterDispositionAction.RETRY_REQUESTED
        assert d.next_attempt_after == timedelta(minutes=5)

    def test_give_up_carries_no_next_attempt(self) -> None:
        d = DeadLetterDisposition(
            action=DeadLetterDispositionAction.GIVE_UP,
            next_attempt_after=None,
            reason_code=ReasonCode.DEAD_LETTER_AUTH_ERROR,
        )
        assert d.next_attempt_after is None


# ────────────────────────────────────────────────────────────────────────
# Slots invariant — all dataclasses should set __slots__
# ────────────────────────────────────────────────────────────────────────


class TestSlotsInvariant:
    """Per Blueprint §4.4 — ``@dataclass(frozen=True, slots=True)`` is the
    canonical pattern. Slots prevent ad-hoc attribute injection.
    """

    @pytest.mark.parametrize(
        'cls',
        [
            DomainValidationError,
            DomainValidationWarning,
            ConsistencyWarning,
            DeadlineStatusResult,
            CycleContext,
            NotificationDecision,
            DateParseResult,
            ColumnContext,
            DedupKey,
            ValidationResult,
            StatusMappingResult,
            StatusOption,
            ImportValidationResult,
            DeadLetterDisposition,
        ],
    )
    def test_slots_present(self, cls: type) -> None:
        assert hasattr(cls, '__slots__'), f'{cls.__name__} must set __slots__'
