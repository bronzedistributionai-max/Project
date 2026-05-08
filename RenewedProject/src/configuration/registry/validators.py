"""Built-in validators referenced from ``SettingDefinition.validators``.

Per Configuration Blueprint §5.10.1 (DatePolicy validators) + §5.10.2
(ReadinessGateConfig validators).

Each validator receives the candidate value and either:
- returns it (possibly normalized) on success,
- raises ``ValueError`` / ``OutOfRangeError`` / ``WrongTypeError`` on failure.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

from configuration.errors import OutOfRangeError, WrongTypeError

# ---------------------------------------------------------------------- #
# Date / parsing validators (Blueprint §5.10.1)
# ---------------------------------------------------------------------- #

_KNOWN_FORMAT_IDENTIFIERS: frozenset[str] = frozenset(
    {
        'DD/MM/YYYY',
        'DD-MM-YYYY',
        'YYYY-MM-DD',
        'DD MMM YYYY',
        'DD MMMM YYYY',
        'EXCEL_SERIAL',
    }
)

# Canonical Excel epoch base per BL Blueprint §8.8 / RCG-005 / F-019.
_CANONICAL_EXCEL_EPOCH: str = '1899-12-30'

# Regex chars that should NEVER appear in user-configured prefix strings.
# Per Blueprint §5.10.1 forbidden list: «raw regex syntax is FORBIDDEN
# unless explicitly approved» — the BL parser strips literal prefixes only.
_REGEX_METACHARS = re.compile(r'[\\\^\$\.\|\?\*\+\(\)\[\]\{\}]')


def is_known_format_identifier(value: Any) -> Any:
    """Validate ``date.format_priority`` value is a tuple of known identifiers.

    Source: Configuration Blueprint §5.10.1.
    """
    if not isinstance(value, tuple):
        raise WrongTypeError(f'date.format_priority must be a tuple; got {type(value).__name__}')
    for entry in value:
        if entry not in _KNOWN_FORMAT_IDENTIFIERS:
            raise OutOfRangeError(
                f'date.format_priority entry {entry!r} is not in known set '
                f'{sorted(_KNOWN_FORMAT_IDENTIFIERS)}'
            )
    return value


def is_canonical_excel_epoch(value: Any) -> Any:
    """Validate ``date.excel_epoch_base`` is the canonical ``1899-12-30``.

    Per Blueprint §5.10.1: «only the canonical Excel 1900-date-system base;
    operator may NOT change without future Architecture amendment».

    Source: Configuration Blueprint §5.10.1; BL Blueprint §8.8 / RCG-005 /
    F-019.
    """
    if not isinstance(value, str):
        raise WrongTypeError(f'date.excel_epoch_base must be a string; got {type(value).__name__}')
    if value != _CANONICAL_EXCEL_EPOCH:
        raise OutOfRangeError(
            f'date.excel_epoch_base must be {_CANONICAL_EXCEL_EPOCH!r} '
            f'(canonical per BL Blueprint §8.8); got {value!r}'
        )
    return value


def is_well_formed_month_locale_tuple(value: Any) -> Any:
    """Validate ``date.locale_months`` is a tuple of ``MonthLocale`` instances.

    Phase 2 ships ``MonthLocale`` as a Pydantic model; this validator
    accepts any non-empty tuple (per-element type-checking happens at the
    Pydantic boundary).

    Source: Configuration Blueprint §5.10.1.
    """
    if not isinstance(value, tuple):
        raise WrongTypeError(f'date.locale_months must be a tuple; got {type(value).__name__}')
    if not value:
        raise OutOfRangeError('date.locale_months must not be empty')
    return value


def is_tuple_of_non_empty_strings(value: Any) -> Any:
    """Validate ``value`` is a tuple of non-empty strings.

    Used by ``date.input_prefixes`` per Blueprint §5.10.1.

    Source: Configuration Blueprint §5.10.1 forbidden list.
    """
    if not isinstance(value, tuple):
        raise WrongTypeError(f'value must be a tuple of strings; got {type(value).__name__}')
    for entry in value:
        if not isinstance(entry, str):
            raise WrongTypeError(f'tuple entry must be a string; got {type(entry).__name__}')
        if not entry:
            raise OutOfRangeError('tuple entries must be non-empty strings')
    return value


_FORBIDDEN_SECRET_PATTERNS: tuple[str, ...] = (
    'password',
    'token',
    'secret',
    'passphrase',
    'api_key',
)


def rejects_secrets_and_credentials(value: Any) -> Any:
    """Reject prefix entries that look like tokens / passwords.

    Heuristic check — string match against forbidden substrings to catch
    operator misconfiguration (e.g. accidentally embedding a credential
    in a parser prefix).

    Source: Configuration Blueprint §5.10.1.
    """
    if isinstance(value, tuple):
        candidates: Iterable[str] = (str(v) for v in value)
    elif isinstance(value, str):
        candidates = (value,)
    else:
        return value
    for candidate in candidates:
        lowered = candidate.lower()
        for forbidden in _FORBIDDEN_SECRET_PATTERNS:
            if forbidden in lowered:
                raise OutOfRangeError(
                    f'value {candidate!r} contains forbidden substring '
                    f'{forbidden!r} (looks like a credential)'
                )
    return value


def rejects_raw_regex_metacharacters(value: Any) -> Any:
    """Reject prefix entries containing raw regex syntax.

    Per Blueprint §5.10.1: the BL parser strips literal prefixes only;
    future regex-prefix support requires explicit Architecture amendment.

    Source: Configuration Blueprint §5.10.1 forbidden list.
    """
    if isinstance(value, tuple):
        candidates: Iterable[str] = (str(v) for v in value)
    elif isinstance(value, str):
        candidates = (value,)
    else:
        return value
    for candidate in candidates:
        if _REGEX_METACHARS.search(candidate):
            raise OutOfRangeError(
                f'value {candidate!r} contains regex metacharacters; raw regex '
                'syntax is FORBIDDEN — provide a literal prefix only'
            )
    return value


# ---------------------------------------------------------------------- #
# Readiness validators (Blueprint §5.10.2)
# ---------------------------------------------------------------------- #


def is_positive_int_bounded(value: Any, *, low: int = 1, high: int = 600) -> Any:
    """Validate ``value`` is an integer in ``[low, high]``.

    Per Blueprint §5.10.2: zero is FORBIDDEN (defeats gate); maximum bounded
    to avoid pathological retry storms.
    """
    if not isinstance(value, int) or isinstance(value, bool):
        raise WrongTypeError(f'value must be int; got {type(value).__name__}')
    if value < low or value > high:
        raise OutOfRangeError(f'value {value} out of range [{low}, {high}]')
    return value


def is_positive_int_starting_seconds(value: Any) -> Any:
    """``readiness.retry_after_starting_seconds`` validator.

    Range ``[1, 300]`` per Blueprint §5.10.2 (startup is shorter-lived).
    """
    return is_positive_int_bounded(value, low=1, high=300)


def is_positive_int_long_seconds(value: Any) -> Any:
    """``readiness.retry_after_stopping_seconds`` /
    ``readiness.retry_after_not_ready_seconds`` validator.

    Range ``[1, 600]`` per Blueprint §5.10.2 (longer recovery windows).
    """
    return is_positive_int_bounded(value, low=1, high=600)


# ---------------------------------------------------------------------- #
# Generic numeric / range validators
# ---------------------------------------------------------------------- #


def is_int_in_range(low: int, high: int) -> Callable[[Any], Any]:
    """Factory: validator that asserts an int is in ``[low, high]``."""

    def _validator(value: Any) -> Any:
        if not isinstance(value, int) or isinstance(value, bool):
            raise WrongTypeError(f'value must be int; got {type(value).__name__}')
        if value < low or value > high:
            raise OutOfRangeError(f'value {value} out of range [{low}, {high}]')
        return value

    _validator.__name__ = f'is_int_in_range_{low}_{high}'
    return _validator


def is_non_empty_string(value: Any) -> Any:
    if not isinstance(value, str):
        raise WrongTypeError(f'value must be str; got {type(value).__name__}')
    if not value:
        raise OutOfRangeError('value must be a non-empty string')
    return value
