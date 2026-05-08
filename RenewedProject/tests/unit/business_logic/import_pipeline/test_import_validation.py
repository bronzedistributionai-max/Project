"""Tests for ``business_logic.import_validation`` (Step 9).

Per Phase 5 Implementation Blueprint §22.1 step 9 + §10.14.

Coverage targets (per Blueprint §10.14):
- Required field missing → blocking error.
- Deadline parse failure → blocking error.
- F-039 suspicious Excel-serial → fixable warning (per Phase 5 D-09).
- ``is_na=True`` + valid deadline → fixable warning (CLI-07).
- Status unmappable + ``allow_create_on_unmapped=True`` → fixable warning.
- Status unmappable + ``allow_create_on_unmapped=False`` → blocking error.
- Successful row → ``normalized_row`` populated with parsed deadline +
  status_id + dedup hints.
- Validation single-source: deadline/status/dedup logic lives only in BL.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from business_logic.contracts.errors import ReasonCode, Severity
from business_logic.contracts.results import StatusOption
from business_logic.import_pipeline.import_validation import (
    ColumnMapping,
    ImportRowInput,
    validate_case_row,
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
    StubStatusPolicy,
    StubThresholdPolicy,
)

# ────────────────────────────────────────────────────────────────────────
# Helpers — composite domain policy stub
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _StubDomainPolicy:
    thresholds: StubThresholdPolicy
    notifications: StubNotificationPolicy
    dates: ConfigurationDatePolicy
    status_policy: StubStatusPolicy
    dedup_policy: StubDedupPolicy
    dead_letter_policy: StubDeadLetterPolicy
    required_fields: tuple[str, ...]
    generation: int


def _make_policy(
    *,
    required_fields: tuple[str, ...] = ('trademark_name',),
    allow_create_on_unmapped: bool = False,
) -> _StubDomainPolicy:
    return _StubDomainPolicy(
        thresholds=StubThresholdPolicy(),
        notifications=StubNotificationPolicy(),
        dates=ConfigurationDatePolicy(
            format_priority=('DD/MM/YYYY', 'YYYY-MM-DD'),
            excel_handling=ExcelDateHandling.SERIAL_1900,
            locale_months=(),
            two_digit_year_cutoff=2069,
            input_prefixes=('Due:', 'NEW DEADLINE:', 'Renewal Date:'),
            generation=0,
        ),
        status_policy=StubStatusPolicy(allow_create_on_unmapped=allow_create_on_unmapped),
        dedup_policy=StubDedupPolicy(),
        dead_letter_policy=StubDeadLetterPolicy(),
        required_fields=required_fields,
        generation=1,
    )


def _input(
    *,
    row_data: dict[str, Any],
    column_mapping: ColumnMapping | None = None,
    policy: _StubDomainPolicy | None = None,
    scope: str = 'workspace1',
    current_date: date = date(2026, 4, 15),
    available_statuses: tuple[StatusOption, ...] = (
        StatusOption(status_id=1, name='Active'),
        StatusOption(status_id=2, name='Pending'),
    ),
    column_confirmed_as_date: bool = False,
) -> ImportRowInput:
    return ImportRowInput(
        row_data=row_data,
        column_mapping=column_mapping or ColumnMapping(),
        policy=policy or _make_policy(),  # type: ignore[arg-type]
        scope=scope,
        current_date=current_date,
        available_statuses=available_statuses,
        column_confirmed_as_date=column_confirmed_as_date,
    )


# ────────────────────────────────────────────────────────────────────────
# Required-field check
# ────────────────────────────────────────────────────────────────────────


class TestRequiredFields:
    def test_missing_required_field_blocking(self) -> None:
        result = validate_case_row(
            _input(
                row_data={'deadline': '15/03/2026', 'status': 'Active'},
                policy=_make_policy(required_fields=('trademark_name',)),
            ),
        )
        assert result.is_valid is False
        assert any(e.code == ReasonCode.REQUIRED_FIELD_MISSING for e in result.errors)

    def test_required_field_present_passes(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '15/03/2026',
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is True


# ────────────────────────────────────────────────────────────────────────
# Deadline parsing
# ────────────────────────────────────────────────────────────────────────


class TestDeadlineParsing:
    def test_valid_deadline_normalized_to_iso(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '15/03/2026',
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is True
        assert result.normalized_row is not None
        assert result.normalized_row['deadline'] == '2026-03-15'

    def test_parse_failure_blocking(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': 'gibberish',
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is False
        assert any(e.code == ReasonCode.DEADLINE_PARSE_FAILED for e in result.errors)

    def test_missing_deadline_blocking_when_not_na(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '',
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is False
        assert any(e.code == ReasonCode.DEADLINE_INVALID for e in result.errors)

    def test_is_na_with_no_deadline_passes(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '',
                    'is_na': True,
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is True
        assert result.normalized_row is not None
        assert result.normalized_row['deadline'] is None
        assert result.normalized_row['is_na'] is True

    def test_is_na_with_deadline_fixable_warning(self) -> None:
        """Per CLI-07 — ``is_na=True`` + valid deadline → fixable warning."""
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '15/03/2026',
                    'is_na': True,
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is True
        assert any(w.code == ReasonCode.INCONSISTENT_NA_WITH_DATE for w in result.warnings)

    def test_f039_suspicious_serial_fixable_warning(self) -> None:
        """Per Phase 5 D-09 — bare numeric in unconfirmed column produces
        a fixable warning, NOT a blocking error.
        """
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': 45000,
                    'status': 'Active',
                },
                column_confirmed_as_date=False,
            ),
        )
        assert result.is_valid is True  # warning only, not blocking
        assert any(w.code == ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970 for w in result.warnings)

    def test_f039_confirmed_column_converts_per_f019(self) -> None:
        """When the user has confirmed the column, validate_case_row
        accepts the Excel-serial conversion per F-019.
        """
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': 45000,
                    'status': 'Active',
                },
                column_confirmed_as_date=True,
            ),
        )
        assert result.is_valid is True
        assert result.normalized_row is not None
        assert result.normalized_row['deadline'] == '2023-03-15'


# ────────────────────────────────────────────────────────────────────────
# Status mapping
# ────────────────────────────────────────────────────────────────────────


class TestStatusMapping:
    def test_exact_match_resolves_status_id(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '15/03/2026',
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is True
        assert result.normalized_row is not None
        assert result.normalized_row['status_id'] == 1

    def test_unmappable_blocking_when_create_disabled(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '15/03/2026',
                    'status': 'Completely Unknown',
                },
                policy=_make_policy(allow_create_on_unmapped=False),
            ),
        )
        assert result.is_valid is False
        assert any(
            e.code == ReasonCode.STATUS_UNMAPPABLE and e.severity == Severity.BLOCKING
            for e in result.errors
        )

    def test_unmappable_fixable_when_create_enabled(self) -> None:
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': 'Mark X',
                    'deadline': '15/03/2026',
                    'status': 'Completely Unknown',
                },
                policy=_make_policy(allow_create_on_unmapped=True),
            ),
        )
        assert result.is_valid is True
        assert any(w.code == ReasonCode.STATUS_UNMAPPABLE for w in result.warnings)


# ────────────────────────────────────────────────────────────────────────
# Dedup hint in normalized_row
# ────────────────────────────────────────────────────────────────────────


class TestDedupHint:
    def test_normalized_row_carries_dedup_key_hint(self) -> None:
        """Per Blueprint §10.12 — BL produces dedup key; Application
        Service queries DB. Normalized row carries the key for the AS.
        """
        result = validate_case_row(
            _input(
                row_data={
                    'trademark_name': '  Mark X  ',
                    'app_no': 'TM-001',
                    'country': 'SA',
                    'deadline': '15/03/2026',
                    'status': 'Active',
                },
            ),
        )
        assert result.is_valid is True
        assert result.normalized_row is not None
        assert '_dedup_key' in result.normalized_row
        assert result.normalized_row['_dedup_key'] == ('mark x', 'tm-001', 'sa')


# ────────────────────────────────────────────────────────────────────────
# Determinism
# ────────────────────────────────────────────────────────────────────────


class TestDeterminism:
    def test_same_input_same_output(self) -> None:
        i = _input(
            row_data={
                'trademark_name': 'Mark X',
                'deadline': '15/03/2026',
                'status': 'Active',
            },
        )
        a = validate_case_row(i)
        b = validate_case_row(i)
        assert a == b

    def test_invalid_input_returns_normalized_row_none(self) -> None:
        result = validate_case_row(
            _input(
                row_data={'deadline': 'gibberish', 'status': 'Active'},
                policy=_make_policy(required_fields=('trademark_name',)),
            ),
        )
        assert result.is_valid is False
        assert result.normalized_row is None
