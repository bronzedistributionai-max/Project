"""Status validation + mapping rules — pure deterministic functions.

Per BL Implementation Blueprint §12 (lines 1265-1349).

CRITICAL design rules:

- Pure functions. No I/O. No globals. No system clock.
- Status FK existence is enforced by Database (per `02_database/future`
  §12.2). BL validates **name format** + **canonical case-insensitive
  comparison signal** + **mapping rules** for import.
- Status transitions = open scope (per Blueprint §12.8 — initial scope
  has no transition restrictions).

Two pure functions:

1. ``validate_status_value(input_) → ValidationResult``: validate name
   length + character set + NULL-byte rejection + case-insensitive
   uniqueness signal.
2. ``map_status_for_import(input_) → StatusMappingResult``: resolve a
   user-supplied import status string to an existing ``status_id`` via
   exact / case-insensitive / fuzzy match per Blueprint §12.4-§12.7.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from business_logic.contracts.errors import (
    DomainValidationError,
    DomainValidationWarning,
    ReasonCode,
    Severity,
)
from business_logic.contracts.policies import StatusPolicy
from business_logic.contracts.results import (
    MatchQuality,
    StatusMappingResult,
    StatusOption,
    ValidationResult,
)

# ────────────────────────────────────────────────────────────────────────
# Validation
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class StatusValidationInput:
    """Input to ``validate_status_value(...)`` per Blueprint §12.2."""

    status_data: Mapping[str, Any]
    scope: str
    policy: StatusPolicy


# Allowed character set per Blueprint §12.3 + legacy
# ``validate_status_name``: letters / digits / spaces / hyphens /
# Arabic chars. Implemented as Unicode-category checks rather than a
# fixed string so we accept any letter/digit/Arabic without enumerating.
def _is_allowed_char(ch: str) -> bool:
    if ch.isspace():
        return True
    if ch in '-':
        return True
    category = unicodedata.category(ch)
    # Letter (any), Number (decimal digit / letter / other), Mark
    # (combining marks for Arabic etc.).
    return category[0] in ('L', 'N', 'M')


def validate_status_value(input_: StatusValidationInput) -> ValidationResult:
    """Validate a status name's format.

    Pure deterministic per Blueprint §12.

    Returns ``ValidationResult`` with ``is_valid`` derived from
    ``errors``: ``True`` iff ``errors`` is empty. Caller MUST NOT bypass
    the invariant.

    Validation:

    - Empty / whitespace-only → ``STATUS_NAME_EMPTY`` (BLOCKING).
    - Length > ``policy.max_name_length`` → ``STATUS_NAME_TOO_LONG``
      (BLOCKING).
    - NULL byte (per F-15) → ``STATUS_NAME_NULL_BYTE`` (BLOCKING).
    - Disallowed characters → ``STATUS_NAME_INVALID_CHARS`` (BLOCKING).
    """
    errors: list[DomainValidationError] = []
    warnings: list[DomainValidationWarning] = []

    name = input_.status_data.get('name')
    if name is None or not isinstance(name, str) or not name.strip():
        errors.append(
            DomainValidationError(
                code=ReasonCode.STATUS_NAME_EMPTY,
                field='name',
                message_key='error.status_name_empty',
                context={'value': '' if name is None else str(name)},
                severity=Severity.BLOCKING,
            )
        )
        # No further checks meaningful without a name.
        return ValidationResult(is_valid=False, errors=tuple(errors), warnings=tuple(warnings))

    if '\x00' in name:
        errors.append(
            DomainValidationError(
                code=ReasonCode.STATUS_NAME_NULL_BYTE,
                field='name',
                message_key='error.status_name_null_byte',
                context={'value': name},
                severity=Severity.BLOCKING,
            )
        )

    if len(name) > input_.policy.max_name_length:
        errors.append(
            DomainValidationError(
                code=ReasonCode.STATUS_NAME_TOO_LONG,
                field='name',
                message_key='error.status_name_too_long',
                context={'value': name, 'max_length': input_.policy.max_name_length},
                severity=Severity.BLOCKING,
            )
        )

    # Character set check — applies to the whole name (after trimming).
    invalid_chars = [ch for ch in name if not _is_allowed_char(ch)]
    if invalid_chars:
        errors.append(
            DomainValidationError(
                code=ReasonCode.STATUS_NAME_INVALID_CHARS,
                field='name',
                message_key='error.status_name_invalid_chars',
                context={'value': name, 'invalid_chars': ''.join(set(invalid_chars))},
                severity=Severity.BLOCKING,
            )
        )

    return ValidationResult(
        is_valid=not errors,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


# ────────────────────────────────────────────────────────────────────────
# Mapping
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class StatusMappingInput:
    """Input to ``map_status_for_import(...)`` per Blueprint §12.5."""

    import_value: str
    available_statuses: tuple[StatusOption, ...]
    scope: str
    policy: StatusPolicy


def _normalize_for_match(value: str) -> str:
    """Lowercase + strip + NFC for case-insensitive comparison.

    Matches the Database storage normalization so BL match signals
    align with constraint enforcement.
    """
    return unicodedata.normalize('NFC', value.strip().lower())


def map_status_for_import(input_: StatusMappingInput) -> StatusMappingResult:
    """Map a user-supplied status string to a known status_id.

    Pure deterministic per Blueprint §12.

    Match quality cascade (per Blueprint §12.6):

    1. EXACT — value matches an option's ``name`` byte-for-byte.
    2. CASE_INSENSITIVE — normalized values equal.
    3. FUZZY — similarity ratio ≥ ``policy.fuzzy_match_threshold``.
    4. UNMATCHED — none of the above; suggestions returned.

    On UNMATCHED, ``suggestions`` is sorted by descending similarity
    (best matches first). The Application Service decides whether to
    surface a fixable warning (when ``policy.allow_create_on_unmapped``
    is ``True``) or a blocking error (when ``False``).
    """
    if not input_.available_statuses:
        return StatusMappingResult(
            matched_status_id=None,
            match_quality=MatchQuality.UNMATCHED,
            suggestions=(),
        )

    # 1. EXACT match.
    for opt in input_.available_statuses:
        if opt.name == input_.import_value:
            return StatusMappingResult(
                matched_status_id=opt.status_id,
                match_quality=MatchQuality.EXACT,
                suggestions=(),
            )

    # 2. CASE_INSENSITIVE match.
    normalized_input = _normalize_for_match(input_.import_value)
    for opt in input_.available_statuses:
        if _normalize_for_match(opt.name) == normalized_input:
            return StatusMappingResult(
                matched_status_id=opt.status_id,
                match_quality=MatchQuality.CASE_INSENSITIVE,
                suggestions=(),
            )

    # 3. FUZZY match — pick the best by similarity ratio above threshold.
    scored: list[tuple[float, StatusOption]] = []
    for opt in input_.available_statuses:
        ratio = SequenceMatcher(
            None,
            normalized_input,
            _normalize_for_match(opt.name),
        ).ratio()
        scored.append((ratio, opt))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_ratio, best_opt = scored[0]
    if best_ratio >= input_.policy.fuzzy_match_threshold:
        return StatusMappingResult(
            matched_status_id=best_opt.status_id,
            match_quality=MatchQuality.FUZZY,
            suggestions=(best_opt,),
        )

    # 4. UNMATCHED — return top suggestions for the user to pick.
    suggestions = tuple(opt for _, opt in scored[: max(1, min(3, len(scored)))])
    return StatusMappingResult(
        matched_status_id=None,
        match_quality=MatchQuality.UNMATCHED,
        suggestions=suggestions,
    )


__all__ = [
    'StatusMappingInput',
    'StatusValidationInput',
    'map_status_for_import',
    'validate_status_value',
]
