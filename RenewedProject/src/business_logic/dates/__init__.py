"""``business_logic.dates`` — date parsing + normalization rule.

Per BL Implementation Blueprint §8 + Phase 5 D-11.
"""

from __future__ import annotations

from business_logic.dates.dates import (
    EXCEL_EPOCH_BASE_1900,
    EXCEL_EPOCH_BASE_1904,
    F039_MEDIAN_YEAR_THRESHOLD,
    days_remaining,
    is_likely_excel_serial,
    parse_date,
)

__all__ = [
    'EXCEL_EPOCH_BASE_1900',
    'EXCEL_EPOCH_BASE_1904',
    'F039_MEDIAN_YEAR_THRESHOLD',
    'days_remaining',
    'is_likely_excel_serial',
    'parse_date',
]
