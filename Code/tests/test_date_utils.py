"""Tests for utils.date_utils — to_date(), days_remaining(), format_date_display(), is_new_day().

Priority 4: Date parsing is used throughout the import pipeline and cases_db.
"""

import pytest
from datetime import date

from utils.date_utils import to_date, days_remaining, format_date_display, is_new_day
from utils.exceptions import ImportValidationError


# ══════════════════════════════════════════════════════════════════════════
#  to_date()
# ══════════════════════════════════════════════════════════════════════════

class TestToDate:
    """Tests for to_date() — multi-format date parser."""

    # ── ISO format (YYYY-MM-DD) ───────────────────────────────────────
    def test_iso_format(self):
        assert to_date('2026-06-15') == date(2026, 6, 15)

    def test_iso_format_no_padding(self):
        assert to_date('2026-1-5') == date(2026, 1, 5)

    # ── DD/MM/YYYY format ─────────────────────────────────────────────
    def test_dd_mm_yyyy_slash(self):
        assert to_date('15/06/2026') == date(2026, 6, 15)

    # ── DD-MM-YYYY format ─────────────────────────────────────────────
    def test_dd_mm_yyyy_dash(self):
        assert to_date('15-06-2026') == date(2026, 6, 15)

    # ── Named month formats ───────────────────────────────────────────
    def test_month_dd_yyyy(self):
        assert to_date('June 15, 2026') == date(2026, 6, 15)

    def test_month_dd_yyyy_abbreviated(self):
        assert to_date('Jun 15, 2026') == date(2026, 6, 15)

    def test_dd_month_yyyy(self):
        assert to_date('15 June 2026') == date(2026, 6, 15)

    # ── None / empty / N/A values ─────────────────────────────────────
    def test_none_returns_none(self):
        assert to_date(None) is None

    def test_empty_string_returns_none(self):
        assert to_date('') is None

    def test_whitespace_returns_none(self):
        assert to_date('   ') is None

    def test_na_returns_none(self):
        assert to_date('N/A') is None

    def test_na_lowercase_returns_none(self):
        assert to_date('n/a') is None

    def test_dash_returns_none(self):
        assert to_date('-') is None

    # ── Invalid dates ─────────────────────────────────────────────────
    def test_invalid_format_raises(self):
        with pytest.raises(ImportValidationError):
            to_date('not-a-date', row_index=0)

    def test_invalid_day_raises(self):
        """Feb 31 doesn't exist."""
        with pytest.raises(ImportValidationError):
            to_date('31/02/2026', row_index=0)

    # ── Year range validation ─────────────────────────────────────────
    def test_year_too_old_raises(self):
        with pytest.raises(ImportValidationError):
            to_date('01/01/1899', row_index=0)

    def test_year_too_far_raises(self):
        with pytest.raises(ImportValidationError):
            to_date('01/01/2101', row_index=0)

    # ── Pandas NaT ────────────────────────────────────────────────────
    def test_pandas_nat_returns_none(self):
        """pandas NaT should be treated as None."""
        try:
            import pandas as pd
            assert to_date(pd.NaT) is None
        except ImportError:
            pytest.skip('pandas not installed')

    # ── date object passthrough ───────────────────────────────────────
    def test_date_object_passthrough(self):
        d = date(2026, 6, 15)
        assert to_date(d) == d


# ══════════════════════════════════════════════════════════════════════════
#  days_remaining()
# ══════════════════════════════════════════════════════════════════════════

class TestDaysRemaining:
    def test_today_is_zero(self):
        assert days_remaining(date.today()) == 0

    def test_future_is_positive(self):
        from datetime import timedelta
        future = date.today() + timedelta(days=10)
        assert days_remaining(future) == 10

    def test_past_is_negative(self):
        from datetime import timedelta
        past = date.today() - timedelta(days=5)
        assert days_remaining(past) == -5


# ══════════════════════════════════════════════════════════════════════════
#  format_date_display()
# ══════════════════════════════════════════════════════════════════════════

class TestFormatDateDisplay:
    def test_date_object(self):
        assert format_date_display(date(2026, 6, 15)) == '2026-06-15'

    def test_none_returns_empty(self):
        assert format_date_display(None) == ''

    def test_string_passthrough(self):
        assert format_date_display('2026-06-15') == '2026-06-15'


# ══════════════════════════════════════════════════════════════════════════
#  is_new_day()
# ══════════════════════════════════════════════════════════════════════════

class TestIsNewDay:
    def test_none_is_new_day(self):
        assert is_new_day(None) is True

    def test_empty_string_is_new_day(self):
        assert is_new_day('') is True

    def test_today_is_not_new_day(self):
        assert is_new_day(date.today().isoformat()) is False

    def test_yesterday_is_new_day(self):
        from datetime import timedelta
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        assert is_new_day(yesterday) is True
