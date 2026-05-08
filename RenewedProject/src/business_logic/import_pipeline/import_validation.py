"""Import validation — pure deterministic ``validate_case_row``.

Per BL Implementation Blueprint §10 (lines 1042-1172).

CRITICAL design rules:

- Pure function. No I/O. No globals. No system clock.
- Single-source per Blueprint §10.16 — replaces 4-source duplication
  (legacy ``cases_db._validate_case_fields`` + ``record_form._validate_fields``
  + ``import_validator`` + ``import_writer``).
- Composes ``parse_date`` (Step 5), ``compute_dedup_key`` (Step 7),
  ``map_status_for_import`` (Step 8). BL functions calling BL functions
  is allowed (per BL Blueprint §5.1 import discipline — only imports
  internal to ``business_logic`` are permitted).
- Application Service queries Database for actual duplicates **after**
  receiving ``ImportValidationResult`` (per Blueprint §10.12) — BL
  itself does NOT query Repository.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from business_logic.contracts.errors import (
    DomainValidationError,
    DomainValidationWarning,
    ReasonCode,
    Severity,
)
from business_logic.contracts.policies import DomainPolicy
from business_logic.contracts.results import (
    ImportValidationResult,
    MatchQuality,
    StatusOption,
)
from business_logic.dates import parse_date
from business_logic.deduplication import CaseDedupInput, compute_dedup_key
from business_logic.status import (
    StatusMappingInput,
    StatusValidationInput,
    map_status_for_import,
    validate_status_value,
)


@dataclass(frozen=True, slots=True)
class ColumnMapping:
    """Maps logical field names → physical column keys in ``row_data``.

    Per Blueprint §10.2 — Application Service constructs this from the
    Excel column-meta + role profile.
    """

    deadline: str = 'deadline'
    """Column key in ``row_data`` carrying the deadline value."""
    is_na: str = 'is_na'
    """Column key carrying the deadline-NA flag."""
    status: str = 'status'
    """Column key carrying the status text (string, not status_id)."""
    trademark_name: str = 'trademark_name'
    """Column key for the trademark name."""


@dataclass(frozen=True, slots=True)
class ImportRowInput:
    """Input to ``validate_case_row(...)`` per Blueprint §10.2.

    ``row_data`` is the raw row payload (string keys → mixed values).
    ``column_mapping`` declares which keys to read.
    ``policy`` carries the composite ``DomainPolicy`` (thresholds /
    notifications / dates / status / dedup / dead-letter / required_fields).
    ``available_statuses`` is supplied by the Application Service after
    a ``StatusRepository.find(...)`` call.
    """

    row_data: Mapping[str, Any]
    column_mapping: ColumnMapping
    policy: DomainPolicy
    scope: str
    current_date: date
    available_statuses: tuple[StatusOption, ...] = ()
    column_confirmed_as_date: bool = False


# ────────────────────────────────────────────────────────────────────────
# Internal validators
# ────────────────────────────────────────────────────────────────────────


def _validate_required_fields(
    row_data: Mapping[str, Any],
    required: tuple[str, ...],
) -> list[DomainValidationError]:
    errors: list[DomainValidationError] = []
    for field_name in required:
        value = row_data.get(field_name)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(
                DomainValidationError(
                    code=ReasonCode.REQUIRED_FIELD_MISSING,
                    field=field_name,
                    message_key='error.required_field_missing',
                    context={'field': field_name},
                    severity=Severity.BLOCKING,
                )
            )
    return errors


def _validate_deadline(
    row_data: Mapping[str, Any],
    column_mapping: ColumnMapping,
    input_: ImportRowInput,
) -> tuple[list[DomainValidationError], list[DomainValidationWarning], date | None, bool]:
    """Validate + parse the deadline column.

    Returns ``(errors, warnings, parsed_deadline, is_na)``.
    """
    errors: list[DomainValidationError] = []
    warnings: list[DomainValidationWarning] = []

    raw_is_na = row_data.get(column_mapping.is_na)
    is_na = bool(raw_is_na) if raw_is_na is not None else False

    raw_deadline = row_data.get(column_mapping.deadline)

    # is_na=True with no deadline value → no further parsing needed.
    if is_na and (
        raw_deadline is None or (isinstance(raw_deadline, str) and not raw_deadline.strip())
    ):
        return errors, warnings, None, True

    if raw_deadline is None or (isinstance(raw_deadline, str) and not raw_deadline.strip()):
        # No deadline + not NA → blocking (deadline is the central import field).
        if not is_na:
            errors.append(
                DomainValidationError(
                    code=ReasonCode.DEADLINE_INVALID,
                    field=column_mapping.deadline,
                    message_key='error.deadline_missing',
                    context={'value': str(raw_deadline) if raw_deadline is not None else ''},
                    severity=Severity.BLOCKING,
                )
            )
        return errors, warnings, None, is_na

    parse_result = parse_date(
        raw_deadline,
        input_.policy.dates,
        column_confirmed_as_date=input_.column_confirmed_as_date,
    )
    if not parse_result.success:
        # Treat F-039 suspicion as a fixable warning (per Phase 5 D-09);
        # all other parse failures are blocking errors.
        if parse_result.parse_reason == ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970:
            warnings.append(
                DomainValidationWarning(
                    code=ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970,
                    field=column_mapping.deadline,
                    message_key='warning.suspicious_excel_serial',
                    context={'value': str(raw_deadline)},
                    is_fixable=True,
                    suggested_fix={'confirm_column_as_date': True},
                )
            )
        else:
            errors.append(
                DomainValidationError(
                    code=ReasonCode.DEADLINE_PARSE_FAILED,
                    field=column_mapping.deadline,
                    message_key='error.deadline_parse_failed',
                    context={
                        'value': str(raw_deadline),
                        'parse_reason': parse_result.parse_reason.value
                        if parse_result.parse_reason
                        else 'UNKNOWN',
                    },
                    severity=Severity.BLOCKING,
                )
            )
        return errors, warnings, None, is_na

    parsed = parse_result.parsed_date
    if is_na and parsed is not None:
        # CLI-07 — fixable inconsistency: is_na=True but a valid deadline.
        warnings.append(
            DomainValidationWarning(
                code=ReasonCode.INCONSISTENT_NA_WITH_DATE,
                field=column_mapping.deadline,
                message_key='warning.inconsistent_na_with_date',
                context={'is_na': True, 'deadline': parsed.isoformat()},
                is_fixable=True,
                suggested_fix={'set_is_na': False},
            )
        )

    return errors, warnings, parsed, is_na


def _validate_status(
    row_data: Mapping[str, Any],
    column_mapping: ColumnMapping,
    input_: ImportRowInput,
) -> tuple[list[DomainValidationError], list[DomainValidationWarning], int | None]:
    """Validate the status text + map to ``status_id``."""
    errors: list[DomainValidationError] = []
    warnings: list[DomainValidationWarning] = []

    raw_status = row_data.get(column_mapping.status)
    if raw_status is None or (isinstance(raw_status, str) and not raw_status.strip()):
        # No status — leave ``status_id=None``; not blocking unless
        # 'status' is in required_fields (handled separately).
        return errors, warnings, None

    # Validate name format first (independent of mapping).
    val_result = validate_status_value(
        StatusValidationInput(
            status_data={'name': raw_status},
            scope=input_.scope,
            policy=input_.policy.status_policy,
        )
    )
    if not val_result.is_valid:
        # Surface validation errors as STATUS_INVALID — caller may inspect
        # the underlying ``ReasonCode`` via the warning context.
        errors.extend(val_result.errors)

    # Then attempt mapping. (We do this even if validation produced
    # warnings — the user can still potentially be guided via suggestions.)
    map_result = map_status_for_import(
        StatusMappingInput(
            import_value=str(raw_status),
            available_statuses=input_.available_statuses,
            scope=input_.scope,
            policy=input_.policy.status_policy,
        )
    )
    if map_result.match_quality == MatchQuality.UNMATCHED:
        if input_.policy.status_policy.allow_create_on_unmapped:
            warnings.append(
                DomainValidationWarning(
                    code=ReasonCode.STATUS_UNMAPPABLE,
                    field=column_mapping.status,
                    message_key='warning.status_unmappable',
                    context={
                        'value': str(raw_status),
                        'suggestions': tuple(opt.name for opt in map_result.suggestions),
                    },
                    is_fixable=True,
                    suggested_fix={'create_status': True, 'name': raw_status},
                )
            )
        else:
            errors.append(
                DomainValidationError(
                    code=ReasonCode.STATUS_UNMAPPABLE,
                    field=column_mapping.status,
                    message_key='error.status_unmappable',
                    context={
                        'value': str(raw_status),
                        'suggestions': tuple(opt.name for opt in map_result.suggestions),
                    },
                    severity=Severity.BLOCKING,
                )
            )

    return errors, warnings, map_result.matched_status_id


def validate_case_row(input_: ImportRowInput) -> ImportValidationResult:
    """Validate a single import row.

    Pure deterministic per Blueprint §10. Composes:

    - Required-field validation (per ``policy.required_fields``).
    - Deadline parsing via ``parse_date`` (per Step 5).
    - Status mapping via ``map_status_for_import`` (per Step 8).
    - Dedup key computation via ``compute_dedup_key`` (per Step 7) —
      result is informational; the Application Service queries the
      Database for actual duplicate matches.

    Returns ``ImportValidationResult`` with:

    - ``is_valid``: True iff ``errors`` empty.
    - ``errors``: tuple of ``DomainValidationError`` (BLOCKING).
    - ``warnings``: tuple of ``DomainValidationWarning`` (fixable +
      informational).
    - ``normalized_row``: post-validation normalized payload (None when
      ``is_valid=False``).
    """
    row_data = input_.row_data
    cmap = input_.column_mapping
    errors: list[DomainValidationError] = []
    warnings: list[DomainValidationWarning] = []

    # 1. Required-field check.
    errors.extend(_validate_required_fields(row_data, input_.policy.required_fields))

    # 2. Deadline + is_na.
    deadline_errors, deadline_warnings, parsed_deadline, is_na = _validate_deadline(
        row_data,
        cmap,
        input_,
    )
    errors.extend(deadline_errors)
    warnings.extend(deadline_warnings)

    # 3. Status mapping.
    status_errors, status_warnings, status_id = _validate_status(row_data, cmap, input_)
    errors.extend(status_errors)
    warnings.extend(status_warnings)

    # 4. Dedup key (informational — caller queries DB).
    dedup_key = compute_dedup_key(
        CaseDedupInput(
            case_data=row_data,
            scope=input_.scope,
            policy=input_.policy.dedup_policy,
        )
    )

    is_valid = not errors

    if not is_valid:
        return ImportValidationResult(
            is_valid=False,
            errors=tuple(errors),
            warnings=tuple(warnings),
            normalized_row=None,
        )

    # Normalized row: parsed deadline + status_id resolved + trim strings.
    normalized: dict[str, Any] = {}
    for key, value in row_data.items():
        if isinstance(value, str):
            normalized[key] = value.strip()
        else:
            normalized[key] = value

    if parsed_deadline is not None:
        normalized[cmap.deadline] = parsed_deadline.isoformat()
    elif is_na:
        normalized[cmap.deadline] = None

    normalized[cmap.is_na] = is_na

    if status_id is not None:
        normalized['status_id'] = status_id

    # Hint dedup key for the Application Service to query DB with.
    normalized['_dedup_key'] = dedup_key.values
    normalized['_dedup_essential_complete'] = dedup_key.is_essential_complete

    return ImportValidationResult(
        is_valid=True,
        errors=(),
        warnings=tuple(warnings),
        normalized_row=normalized,
    )


__all__ = ['ColumnMapping', 'ImportRowInput', 'validate_case_row']
