"""Date parsing + normalization — pure deterministic ``parse_date``.

Per BL Implementation Blueprint §8 (lines 665-859) + Phase 5 D-04 + D-09.

CRITICAL design rules:

- Pure function. No I/O. No globals. No system clock (per Phase 5 D-04).
- Public API never raises on parse failure (per Blueprint §8.10 + §8.11).
  Returns ``DateParseResult(success=False, parse_reason=...)``.
- 13 canonical format groups per Blueprint §8.4 / RCG-005 / F-024:
  1.  ISO numeric (``2026-03-15``, ``2026/03/15``, ``2026.03.15``).
  2.  European numeric (DD/MM default, per §8.6).
  3.  Two-digit year (cutoff per ``policy.two_digit_year_cutoff``).
  4.  English named months.
  5.  Arabic named months (per ``policy.locale_months``).
  6.  Ordinals (``26th``, ``April 26th``, ``1st of May``).
  7.  Excel serial (canonical epoch base ``1899-12-30`` per RCG-005 / F-019).
  8.  ISO datetime (time truncated).
  9.  Pandas Timestamp / NaT (passthrough).
  10. Python ``date`` / ``datetime`` (passthrough; datetime → date truncated).
  11. Prefixed (per ``policy.input_prefixes`` per RCG-004 / F-018).
  12. Persian / Arabic-Indic digits (Unicode-normalized).
  13. Mixed whitespace (NBSP / RTL marker / stray commas — normalized).

- F-019: Excel serial epoch base = ``date(1899, 12, 30)``. The example
  ``45000 → date(2023, 3, 15)`` is the load-bearing acceptance test
  (per Blueprint §8.15).

- F-018: Input-prefix tolerance via ``policy.input_prefixes``.
  Case-insensitive; trailing colon part of prefix; whitespace consumed
  after match; no fabrication of dates from unknown prefixes.

- F-039 / Phase 5 D-09: when a numeric input is in a column NOT
  user-confirmed as date-typed (default), ``parse_date`` returns
  ``DateParseResult(success=False, parse_reason=SUSPICIOUS_F039_MEDIAN_PRE_1970, ...)``
  so the Application Service can surface a fixable warning.
  ``is_likely_excel_serial(value, column_context)`` is a separate
  pure helper that takes column-level statistics as input.

  **Boundary clarification**: ``DatePolicy.excel_handling`` is the
  Phase-2-shipped Pydantic enum (``SERIAL_1900`` / ``SERIAL_1904``). The
  per-column "user confirmed this column as date-typed" flag is a
  Phase-6 Application Service concern — it is NOT a field on the
  Phase-2 ``DatePolicy``. To preserve Phase 5 D-10 (no Configuration
  modification in Phase 5), this module accepts an optional explicit
  ``column_confirmed_as_date: bool`` keyword argument on ``parse_date``;
  the Phase 6 Application Service threads the user's per-column
  confirmation through this argument.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from business_logic.contracts.errors import ReasonCode
from business_logic.contracts.results import ColumnContext, DateParseResult
from configuration.models.date_policy import ExcelDateHandling

if TYPE_CHECKING:
    from business_logic.contracts.policies import DatePolicy


# ────────────────────────────────────────────────────────────────────────
# Constants
# ────────────────────────────────────────────────────────────────────────

#: Canonical Excel serial epoch base per RCG-005 / F-019.
#: ``date(1899, 12, 30) + timedelta(days=45000) == date(2023, 3, 15)``.
EXCEL_EPOCH_BASE_1900 = date(1899, 12, 30)

#: Excel 1904-date-system epoch base. Not first-impl supported per
#: BL Architecture §8.8; preserved as a sentinel for future use.
EXCEL_EPOCH_BASE_1904 = date(1904, 1, 1)

#: Threshold below which a column's median-year flags F-039 suspicion
#: (per Blueprint §8.8 + Phase 5 D-09).
F039_MEDIAN_YEAR_THRESHOLD = 1970

#: English month name lookup (full + abbreviated). Lowercase keys —
#: parser normalises input to lowercase before lookup. Per Blueprint §8.4
#: group 4.
_ENGLISH_MONTHS: dict[str, int] = {
    'january': 1,
    'jan': 1,
    'february': 2,
    'feb': 2,
    'march': 3,
    'mar': 3,
    'april': 4,
    'apr': 4,
    'may': 5,
    'june': 6,
    'jun': 6,
    'july': 7,
    'jul': 7,
    'august': 8,
    'aug': 8,
    'september': 9,
    'sep': 9,
    'sept': 9,
    'october': 10,
    'oct': 10,
    'november': 11,
    'nov': 11,
    'december': 12,
    'dec': 12,
}

#: Ordinal-suffix regex per Blueprint §8.4 group 6.
#: Matches ``1st``, ``2nd``, ``3rd``, ``Nth`` (one or two digits before
#: the suffix). Used to strip suffixes before format parsing.
_ORDINAL_RE = re.compile(r'(\d+)(st|nd|rd|th)\b', re.IGNORECASE)

#: Bidirectional-formatting / RTL marker / zero-width characters that
#: should be stripped before normalization (per Blueprint §8.4 group 13).
_BIDI_AND_ZW_CHARS = '​‌‍‎‏‪‫‬‭‮﻿'


# ────────────────────────────────────────────────────────────────────────
# F-039 helper (per Phase 5 D-09)
# ────────────────────────────────────────────────────────────────────────


def is_likely_excel_serial(
    value: int | float,
    column_context: ColumnContext,
) -> bool:
    """Pure rule: is this column-level numeric value likely an Excel-serial?

    Per Blueprint §8.8 + Phase 5 D-09 + ``new_findings/02_*.md``.

    Inputs are column-level statistics computed by the Application
    Service. The function returns ``True`` when:

    - The column has at least one serial-shaped value AND
    - The median year (if every cell were interpreted as Excel-serial)
      is below ``F039_MEDIAN_YEAR_THRESHOLD`` (1970), suggesting that
      most cells in this column are too small to be valid dates and
      probably represent something else (version numbers, IDs).

    The Application Service uses the result to decide whether to surface
    a fixable warning to the user. This function does **not** decide the
    user prompt itself (per Blueprint §8.8 «BL classifies "likely serial"
    but does NOT decide user prompt»).

    The ``value`` argument is accepted for API completeness (per Blueprint
    rule signature) but the F-039 decision is entirely column-level —
    individual cells do not change the heuristic.
    """
    del value  # unused — heuristic is column-level
    if column_context.median_year is None:
        return False
    if column_context.serial_count == 0:
        return False
    return column_context.median_year < F039_MEDIAN_YEAR_THRESHOLD


# ────────────────────────────────────────────────────────────────────────
# Helper — normalize whitespace + bidi marks + Persian / Arabic-Indic digits
# ────────────────────────────────────────────────────────────────────────


def _normalize_unicode(value: str) -> str:
    """Apply Unicode normalization + strip bidi/zero-width chars +
    convert Persian / Arabic-Indic digits to ASCII.

    Per Blueprint §8.4 group 12 + group 13.
    """
    # NFKC handles compatibility decompositions (Persian / Arabic-Indic
    # digits → ASCII digits among many other compatibility mappings).
    normalized = unicodedata.normalize('NFKC', value)
    # Strip bidi / zero-width control characters that survive NFKC.
    for ch in _BIDI_AND_ZW_CHARS:
        normalized = normalized.replace(ch, '')
    # Collapse stray whitespace runs to single space.
    normalized = re.sub(r'\s+', ' ', normalized)
    return normalized.strip()


def _strip_prefix(value: str, prefixes: tuple[str, ...]) -> str:
    """Strip the longest matching prefix from ``policy.input_prefixes``.

    Per Blueprint §8.4a / RCG-004 / F-018.

    - Case-insensitive matching.
    - Trailing colon part of the prefix string (e.g. ``"Due:"``).
    - Whitespace after the matched prefix is consumed.
    - Unknown prefixes leave the value intact.

    We sort prefixes longest-first so that ``"NEW DEADLINE:"`` is
    matched before ``"NEW:"`` if both were configured.
    """
    if not prefixes:
        return value
    lower = value.lower()
    # Sort longest-first to avoid greedy short-match issues.
    for prefix in sorted(prefixes, key=len, reverse=True):
        prefix_lower = prefix.lower()
        if lower.startswith(prefix_lower):
            stripped = value[len(prefix) :]
            return stripped.lstrip()
    return value


def _strip_ordinals(value: str) -> str:
    """Remove English ordinal suffixes (``1st``, ``2nd``, ``Nth``).

    Per Blueprint §8.4 group 6.
    """
    return _ORDINAL_RE.sub(lambda m: m.group(1), value)


def _resolve_two_digit_year(year: int, cutoff: int) -> int:
    """Map a two-digit year via cutoff per Blueprint §8.9.

    ``00..(cutoff-2000)`` → ``20xx``; remaining → ``19xx``.
    """
    if year >= 100:
        return year
    pivot = cutoff - 2000  # e.g. cutoff=2069 → pivot=69
    if year <= pivot:
        return 2000 + year
    return 1900 + year


# ────────────────────────────────────────────────────────────────────────
# Per-format-group parsers
# ────────────────────────────────────────────────────────────────────────


def _try_iso_numeric(value: str) -> date | None:
    """Group 1 — ISO numeric ``YYYY-MM-DD`` / ``YYYY/MM/DD`` / ``YYYY.MM.DD``."""
    match = re.fullmatch(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', value)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    return None


def _try_european_numeric(value: str, cutoff: int) -> date | None:
    """Groups 2 + 3 — European numeric DD/MM/YYYY (with optional 2-digit year)."""
    match = re.fullmatch(
        r'(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{2,4})',
        value,
    )
    if match:
        day_s, month_s, year_s = match.group(1), match.group(2), match.group(3)
        try:
            day = int(day_s)
            month = int(month_s)
            year = int(year_s)
            if len(year_s) == 2:
                year = _resolve_two_digit_year(year, cutoff)
            return date(year, month, day)
        except ValueError:
            return None
    return None


def _try_named_month(
    value: str,
    locale_months: tuple[Any, ...],
) -> date | None:
    """Groups 4 + 5 — English / Arabic named months (full + abbreviated).

    Locale months come from ``policy.locale_months`` per Blueprint §8.7.
    Each entry has ``language`` + ``month_names`` (12 names in order).
    """
    # Build a combined month-name → number lookup. English (built-in) +
    # locale (additive). Locale tables override on collision.
    month_lookup: dict[str, int] = dict(_ENGLISH_MONTHS)
    for locale in locale_months:
        for idx, name in enumerate(locale.month_names, start=1):
            month_lookup[name.lower()] = idx

    # Try patterns:
    #   "26 April 2026"         → DD MMMM YYYY
    #   "April 26, 2026"        → MMMM DD, YYYY
    #   "April 26 2026"         → MMMM DD YYYY
    patterns: list[tuple[str, tuple[str, ...]]] = [
        (r'(\d{1,2})\s+(\S+)\s+(\d{2,4})', ('day', 'month', 'year')),
        (r'(\S+)\s+(\d{1,2})\s*,?\s+(\d{2,4})', ('month', 'day', 'year')),
    ]
    # Composite Arabic month names like "كانون الثاني" use multiple tokens.
    # We match greedy: try a multi-word month name candidate (all locale
    # entries with whitespace).
    for pattern, fields in patterns:
        match = re.fullmatch(pattern, value)
        if not match:
            continue
        parts = dict(zip(fields, match.groups(), strict=True))
        month_str = parts['month'].lower()
        month = month_lookup.get(month_str)
        if month is None:
            continue
        try:
            day = int(parts['day'])
            year = int(parts['year'])
            if len(parts['year']) == 2:
                # NOTE: named-month patterns rarely use 2-digit years,
                # but support it via the cutoff for completeness.
                year = _resolve_two_digit_year(year, 2069)
            return date(year, month, day)
        except ValueError:
            return None

    # Composite (multi-word) month names (e.g. "كانون الثاني"). We try
    # by progressively combining adjacent tokens in either day-first or
    # month-first order.
    tokens = value.split()
    if len(tokens) >= 3:
        # Day + composite_month + year (e.g. "26 كانون الثاني 2026")
        if tokens[0].isdigit() and tokens[-1].isdigit():
            for split_at in range(len(tokens) - 1, 1, -1):
                candidate = ' '.join(tokens[1:split_at]).lower()
                if candidate in month_lookup:
                    try:
                        day = int(tokens[0])
                        year_str = ' '.join(tokens[split_at:]).strip()
                        year = int(year_str)
                        if len(year_str) == 2:
                            year = _resolve_two_digit_year(year, 2069)
                        return date(year, month_lookup[candidate], day)
                    except ValueError:
                        return None
        # Composite_month + day + year (e.g. "ديسمبر 5 2026")
        if tokens[-1].isdigit():
            # Find the last numeric token (year) and the preceding numeric token (day).
            for split_at in range(len(tokens) - 2, 0, -1):
                if tokens[split_at].isdigit():
                    candidate = ' '.join(tokens[:split_at]).lower()
                    if candidate in month_lookup:
                        try:
                            day = int(tokens[split_at])
                            year = int(tokens[-1])
                            return date(year, month_lookup[candidate], day)
                        except ValueError:
                            return None
                    break

    return None


def _try_iso_datetime(value: str) -> date | None:
    """Group 8 — ISO datetime (``2026-03-15T00:00:00`` / ``2026-03-15 09:30:00``).

    Time component is truncated to date (per Blueprint §8 group 8).
    """
    # Replace 'T' with space then try parsing.
    candidate = value.replace('T', ' ')
    match = re.fullmatch(
        r'(\d{4}-\d{1,2}-\d{1,2})[ ](\d{1,2}:\d{1,2}(?::\d{1,2})?)',
        candidate,
    )
    if match:
        date_part = match.group(1)
        try:
            year_s, month_s, day_s = date_part.split('-')
            return date(int(year_s), int(month_s), int(day_s))
        except ValueError:
            return None
    return None


def _try_excel_serial(
    value: str,
    excel_handling: ExcelDateHandling,
) -> tuple[date | None, ReasonCode | None]:
    """Group 7 — Excel serial number.

    Per Blueprint §8.8 + RCG-005 / F-019.

    Returns ``(parsed_date, reason)`` — ``reason`` is set on failure for
    the typed result. Negative serials are out-of-range. Fractional parts
    are truncated to date.
    """
    try:
        serial = float(value)
    except ValueError:
        return None, None

    if serial < 0:
        return None, ReasonCode.OUT_OF_RANGE

    days = int(serial)  # truncate fractional part to date

    if excel_handling == ExcelDateHandling.SERIAL_1900:
        epoch = EXCEL_EPOCH_BASE_1900
    elif excel_handling == ExcelDateHandling.SERIAL_1904:
        epoch = EXCEL_EPOCH_BASE_1904
    else:  # pragma: no cover — Pydantic validates
        return None, ReasonCode.UNRECOGNIZED_FORMAT

    try:
        return epoch + timedelta(days=days), None
    except (OverflowError, ValueError):
        return None, ReasonCode.OUT_OF_RANGE


# ────────────────────────────────────────────────────────────────────────
# Public API
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _PassthroughDateMarker:
    """Sentinel for tests — not exported. Used to pass already-parsed
    ``date`` / ``datetime`` values through ``parse_date`` per Group 10.
    """


def parse_date(
    value: object,
    policy: DatePolicy,
    *,
    column_confirmed_as_date: bool = False,
) -> DateParseResult:
    """Parse a value into a ``date`` per the canonical 13-format scope.

    Per Blueprint §8 + Phase 5 D-09.

    Public API never raises (per Blueprint §8.11). Failures return
    ``DateParseResult(success=False, parse_reason=...)``.

    Args:
        value: Input cell value (any type — str / int / float / date /
            datetime / None / NaT / etc.).
        policy: Date policy carrying format priority, Excel handling,
            locale months, two-digit year cutoff, and input prefixes.
        column_confirmed_as_date: Phase-6 user-confirmation flag (per
            Phase 5 D-09). When ``False`` (default), bare numeric inputs
            return ``parse_reason=SUSPICIOUS_F039_MEDIAN_PRE_1970``
            instead of converting silently. The Application Service sets
            this to ``True`` after the user confirms the column should be
            interpreted as Excel-serial dates.
    """
    # Group 9 — Pandas NaT passthrough (NaT compares unequal to everything).
    if value is None:
        return DateParseResult(
            success=False,
            parsed_date=None,
            original_value=None,
            parse_reason=ReasonCode.EMPTY_INPUT,
        )

    # Group 10 — Python date / datetime passthrough.
    if isinstance(value, datetime):
        return DateParseResult(
            success=True,
            parsed_date=value.date(),
            original_value=value.isoformat(),
            parse_reason=None,
        )
    if isinstance(value, date):
        return DateParseResult(
            success=True,
            parsed_date=value,
            original_value=value.isoformat(),
            parse_reason=None,
        )

    # Group 9 — Pandas Timestamp / NaT passthrough. We avoid importing
    # pandas (BL is stdlib-only); duck-type via attribute access.
    if hasattr(value, 'to_pydatetime') and callable(value.to_pydatetime):
        # Pandas NaT has a ``to_pydatetime`` method but ``isnan`` is True.
        # Detect by attribute on the type or by self-equality (NaT != NaT).
        try:
            is_nat = value != value  # NaT is the only object that fails self-equality
        except Exception:
            is_nat = False
        if is_nat:
            return DateParseResult(
                success=False,
                parsed_date=None,
                original_value=str(value),
                parse_reason=ReasonCode.NA_INPUT,
            )
        try:
            py_dt = value.to_pydatetime()
            if isinstance(py_dt, datetime):
                return DateParseResult(
                    success=True,
                    parsed_date=py_dt.date(),
                    original_value=py_dt.isoformat(),
                    parse_reason=None,
                )
        except Exception:
            pass  # fall through to other parsers

    # Numeric inputs — Group 7 (Excel serial) gated by the
    # ``column_confirmed_as_date`` flag per Phase 5 D-09.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not column_confirmed_as_date:
            return DateParseResult(
                success=False,
                parsed_date=None,
                original_value=str(value),
                parse_reason=ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970,
            )
        parsed, reason = _try_excel_serial(str(value), policy.excel_handling)
        if parsed is not None:
            return DateParseResult(
                success=True,
                parsed_date=parsed,
                original_value=str(value),
                parse_reason=None,
            )
        return DateParseResult(
            success=False,
            parsed_date=None,
            original_value=str(value),
            parse_reason=reason or ReasonCode.UNRECOGNIZED_FORMAT,
        )

    # String inputs — strip prefix, normalize, strip ordinals, then dispatch.
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return DateParseResult(
                success=False,
                parsed_date=None,
                original_value=value,
                parse_reason=ReasonCode.EMPTY_INPUT,
            )
        # Group 11 — Prefix stripping (per RCG-004 / F-018).
        no_prefix = _strip_prefix(stripped, policy.input_prefixes)
        # Group 12 + 13 — Unicode normalization + bidi / zero-width / digits.
        normalized = _normalize_unicode(no_prefix)
        # Group 6 — Ordinal stripping.
        normalized = _strip_ordinals(normalized)
        # Strip stray commas (Group 13).
        normalized = normalized.replace(',', ' ').strip()
        normalized = re.sub(r'\s+', ' ', normalized)
        # Group 6 follow-up — strip the English connector "of" that
        # follows ordinal-style days (e.g. "1 of May 2026"). Match
        # whole-word and case-insensitive.
        normalized = re.sub(r'\s+of\s+', ' ', normalized, flags=re.IGNORECASE)

        # Group 8 — ISO datetime first (longer match).
        parsed = _try_iso_datetime(normalized)
        if parsed is not None:
            return DateParseResult(
                success=True,
                parsed_date=parsed,
                original_value=value,
                parse_reason=None,
            )
        # Group 1 — ISO numeric.
        parsed = _try_iso_numeric(normalized)
        if parsed is not None:
            return DateParseResult(
                success=True,
                parsed_date=parsed,
                original_value=value,
                parse_reason=None,
            )
        # Groups 4 + 5 — Named months (English + locale).
        parsed = _try_named_month(normalized, policy.locale_months)
        if parsed is not None:
            return DateParseResult(
                success=True,
                parsed_date=parsed,
                original_value=value,
                parse_reason=None,
            )
        # Groups 2 + 3 — European numeric with optional 2-digit year.
        parsed = _try_european_numeric(normalized, policy.two_digit_year_cutoff)
        if parsed is not None:
            return DateParseResult(
                success=True,
                parsed_date=parsed,
                original_value=value,
                parse_reason=None,
            )
        # Group 7 — Excel serial as a string (only if column-confirmed).
        if column_confirmed_as_date:
            parsed_serial, reason = _try_excel_serial(normalized, policy.excel_handling)
            if parsed_serial is not None:
                return DateParseResult(
                    success=True,
                    parsed_date=parsed_serial,
                    original_value=value,
                    parse_reason=None,
                )
            if reason is not None:
                return DateParseResult(
                    success=False,
                    parsed_date=None,
                    original_value=value,
                    parse_reason=reason,
                )

        # No format matched.
        return DateParseResult(
            success=False,
            parsed_date=None,
            original_value=value,
            parse_reason=ReasonCode.UNRECOGNIZED_FORMAT,
        )

    # Unsupported input type.
    return DateParseResult(
        success=False,
        parsed_date=None,
        original_value=str(value),
        parse_reason=ReasonCode.UNRECOGNIZED_FORMAT,
    )


def days_remaining(deadline_date: date | None, current_date: date) -> int | None:
    """Return ``(deadline_date - current_date).days`` or ``None``.

    Per Blueprint §7.6 + §7.8.

    Pure subtraction; no system clock; ``current_date`` MUST be supplied
    by the caller.
    """
    if deadline_date is None:
        return None
    return (deadline_date - current_date).days


__all__ = [
    'EXCEL_EPOCH_BASE_1900',
    'EXCEL_EPOCH_BASE_1904',
    'F039_MEDIAN_YEAR_THRESHOLD',
    'days_remaining',
    'is_likely_excel_serial',
    'parse_date',
]
