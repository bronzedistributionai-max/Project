"""Tests for Phase 6 Step 1 — service result + error envelopes.

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from services.results import (
    ServiceError,
    ServiceErrorCode,
    ServiceFailure,
    ServiceResult,
    ServiceSuccess,
    ServiceWarning,
)

# ----------------------------------------------------------------- #
# ServiceErrorCode
# ----------------------------------------------------------------- #


class TestServiceErrorCode:
    def test_codes_are_stable_strings(self) -> None:
        # Every code value is a stable snake_case 'group.subname'.
        for code in ServiceErrorCode:
            assert '.' in code.value, f'Code {code.name} must use group.subname'
            assert code.value == code.value.lower(), 'Codes must be lowercase'

    def test_well_known_codes_exist(self) -> None:
        # Spot check — these are referenced by Application Services.
        assert ServiceErrorCode.CASE_NOT_FOUND.value == 'case.not_found'
        assert ServiceErrorCode.IMPORT_VALIDATION_FAILED.value == 'import.validation_failed'
        assert ServiceErrorCode.RELIABILITY_RETRY_EXHAUSTED.value == 'reliability.retry_exhausted'
        assert (
            ServiceErrorCode.IMPORT_F039_USER_CONFIRMATION_REQUIRED.value
            == 'import.f039_user_confirmation_required'
        )

    def test_codes_are_distinct(self) -> None:
        values = [code.value for code in ServiceErrorCode]
        assert len(values) == len(set(values)), 'Duplicate ServiceErrorCode values'


# ----------------------------------------------------------------- #
# ServiceError
# ----------------------------------------------------------------- #


class TestServiceError:
    def test_minimal_construction(self) -> None:
        err = ServiceError(code=ServiceErrorCode.CASE_NOT_FOUND, message='not found')
        assert err.code == ServiceErrorCode.CASE_NOT_FOUND
        assert err.message == 'not found'
        assert err.details == {}
        assert err.correlation_id is None

    def test_with_details_and_correlation(self) -> None:
        err = ServiceError(
            code=ServiceErrorCode.CASE_PERSIST_FAILED,
            message='db down',
            details={'attempts': 3},
            correlation_id='c-123',
        )
        assert err.details == {'attempts': 3}
        assert err.correlation_id == 'c-123'

    def test_is_frozen(self) -> None:
        err = ServiceError(code=ServiceErrorCode.CASE_NOT_FOUND, message='x')
        with pytest.raises(FrozenInstanceError):
            err.message = 'mutated'  # type: ignore[misc]


# ----------------------------------------------------------------- #
# ServiceWarning
# ----------------------------------------------------------------- #


class TestServiceWarning:
    def test_minimal_warning(self) -> None:
        w = ServiceWarning(code='import.row_skipped', message='blank row')
        assert w.code == 'import.row_skipped'
        assert w.field is None

    def test_field_attached(self) -> None:
        w = ServiceWarning(
            code='import.field_truncated',
            message='value truncated to 50 chars',
            field='mark_name',
        )
        assert w.field == 'mark_name'


# ----------------------------------------------------------------- #
# ServiceResult discrimination
# ----------------------------------------------------------------- #


class TestServiceResult:
    def test_success_flags(self) -> None:
        ok: ServiceResult[int] = ServiceSuccess(value=42)
        assert ok.is_success is True
        assert ok.is_failure is False

    def test_failure_flags(self) -> None:
        err: ServiceResult[int] = ServiceFailure(
            error=ServiceError(code=ServiceErrorCode.CASE_NOT_FOUND, message='x'),
        )
        assert err.is_success is False
        assert err.is_failure is True

    def test_success_carries_warnings(self) -> None:
        ok = ServiceSuccess(
            value='ok',
            warnings=(ServiceWarning(code='import.row_skipped', message='blank'),),
        )
        assert len(ok.warnings) == 1

    def test_failure_carries_warnings_and_partial(self) -> None:
        err = ServiceFailure(
            error=ServiceError(code=ServiceErrorCode.IMPORT_PARSE_FAILED, message='x'),
            warnings=(ServiceWarning(code='import.row_skipped', message='blank'),),
            partial={'rows_committed': 100},
        )
        assert len(err.warnings) == 1
        assert err.partial == {'rows_committed': 100}

    def test_isinstance_dispatch(self) -> None:
        # Callers can pattern-match via isinstance.
        result: ServiceResult[int] = ServiceSuccess(value=1)
        if isinstance(result, ServiceSuccess):
            assert result.value == 1
        else:
            pytest.fail('Expected ServiceSuccess')

    def test_success_is_frozen(self) -> None:
        ok = ServiceSuccess(value=42)
        with pytest.raises(FrozenInstanceError):
            ok.value = 99  # type: ignore[misc]

    def test_failure_is_frozen(self) -> None:
        err = ServiceFailure(error=ServiceError(code=ServiceErrorCode.CASE_NOT_FOUND, message='x'))
        with pytest.raises(FrozenInstanceError):
            err.partial = {'a': 1}  # type: ignore[misc]
