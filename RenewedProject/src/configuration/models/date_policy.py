"""``DatePolicy`` typed view consumed by Business Logic Phase 5.

Per Configuration Architecture §7.1 + Blueprint §5.10.1.

CRITICAL: Configuration owns the *values* (defaults, validation, persistence,
typed object construction). Business Logic owns the *parser semantics*
(case-insensitive prefix match, fail-safe parse-failure) per BL Blueprint §8.4a.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ExcelDateHandling(StrEnum):
    """Excel date handling mode.

    Source: Configuration Blueprint §5.10.1 + BL Blueprint §8.8 / RCG-005 / F-019.
    """

    SERIAL_1900 = 'serial_1900'
    """Excel 1900 date system (canonical epoch base 1899-12-30)."""

    SERIAL_1904 = 'serial_1904'
    """Excel 1904 date system (used in some legacy Mac-origin files;
    NOT first-impl supported per BL Blueprint §8.8).
    """


class MonthLocale(BaseModel):
    """Per-locale month names tuple consumed by BL date parser.

    Source: Configuration Blueprint §5.10.1.

    Each ``MonthLocale`` declares the language identifier + 12 month names
    (January-December). Adding a language = extending the
    ``DatePolicy.locale_months`` tuple — does NOT require parser code change.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    language: str = Field(
        min_length=2,
        max_length=8,
        description='Language identifier (e.g. ``en``, ``ar``, ``fr``).',
    )
    month_names: tuple[str, ...] = Field(description='12 month names in order (January..December).')

    def __post_init__(self) -> None:
        # Pydantic v2 doesn't call __post_init__; reserved for future migration.
        pass


class DatePolicy(BaseModel):
    """Frozen typed view of date-parsing policy.

    Source: Configuration Architecture §7.1 + Blueprint §5.10.1.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    format_priority: tuple[str, ...] = Field(
        description='Ordered date-format priority for DD/MM-vs-MM/DD disambiguation.'
    )
    excel_handling: ExcelDateHandling = Field(
        default=ExcelDateHandling.SERIAL_1900,
        description='Excel date system (canonical: SERIAL_1900 with epoch 1899-12-30).',
    )
    locale_months: tuple[MonthLocale, ...] = Field(
        default_factory=tuple,
        description='Locale-aware month tuples consumed by BL date parser.',
    )
    two_digit_year_cutoff: int = Field(
        default=2069,
        ge=1970,
        le=2099,
        description='Two-digit year interpretation cutoff (00..N → 20xx; (N+1)..99 → 19xx).',
    )
    input_prefixes: tuple[str, ...] = Field(
        default=('Due:', 'NEW DEADLINE:', 'Renewal Date:'),
        description=(
            'Accepted incoming-deadline-text prefixes stripped before parsing. '
            'Per BL Blueprint §8.4a / RCG-004 / F-018.'
        ),
    )
    generation: int = Field(
        default=0,
        ge=0,
        description='Cache generation counter for stale-detection.',
    )
