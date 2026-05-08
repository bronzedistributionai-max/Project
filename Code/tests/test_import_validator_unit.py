"""Unit tests for modules.import_validator — internal helper functions.

Priority 6: Import validation is critical for data integrity.
Tests internal functions that don't require DB access.
"""

import pytest

import modules.import_validator as _iv_mod
from modules.import_validator import (
    _clean_deadline,
    _clean_country,
    _make_key,
    _split_status,
    _process_date_field,
    WarningItem,
)


@pytest.fixture(autouse=True)
def _isolate_from_db(monkeypatch):
    """Ensure unit tests use default column names, not production DB state."""
    _DEFAULTS = {
        'trademark_name': 'mark_text',
        'app_no': 'app_no',
        'country': 'country',
        'deadline': 'exp_date',
    }
    monkeypatch.setattr(
        _iv_mod, '_get_essential_col',
        lambda role, scope=None: _DEFAULTS.get(role, role),
    )


# ══════════════════════════════════════════════════════════════════════════
#  _clean_deadline()
# ══════════════════════════════════════════════════════════════════════════

class TestCleanDeadline:
    def test_iso_date_unchanged(self):
        assert _clean_deadline('2026-04-26') == '2026-04-26'

    def test_month_name_start_unchanged(self):
        assert _clean_deadline('April 26, 2026') == 'April 26, 2026'

    def test_prefix_removed(self):
        assert _clean_deadline('NEW DEADLINE: April 26, 2026') == 'April 26, 2026'

    def test_prefix_with_dash_removed(self):
        assert _clean_deadline('Deadline - 15/03/2026') == '15/03/2026'

    def test_extended_to_prefix(self):
        assert _clean_deadline('EXTENDED TO: 2026-06-01') == '2026-06-01'

    def test_none_returns_none(self):
        assert _clean_deadline(None) is None

    def test_empty_string_returns_empty(self):
        assert _clean_deadline('') == ''

    def test_whitespace_returns_original(self):
        result = _clean_deadline('   ')
        assert result == '   '

    def test_na_returns_na(self):
        assert _clean_deadline('N/A') == 'N/A'

    def test_no_date_in_text_returns_asis(self):
        """Text with no date markers returns as-is."""
        assert _clean_deadline('no date here') == 'no date here'

    def test_abbreviated_month(self):
        assert _clean_deadline('Jun 15, 2026') == 'Jun 15, 2026'


# ══════════════════════════════════════════════════════════════════════════
#  _clean_country()
# ══════════════════════════════════════════════════════════════════════════

class TestCleanCountry:
    def test_simple_strip(self):
        assert _clean_country('  UAE  ') == 'UAE'

    def test_newline_replaced(self):
        assert _clean_country('United\nStates') == 'United States'

    def test_crlf_replaced(self):
        assert _clean_country('United\r\nStates') == 'United States'

    def test_multiple_spaces_collapsed(self):
        assert _clean_country('United  \n  States') == 'United States'

    def test_none_returns_none(self):
        assert _clean_country(None) is None

    def test_empty_returns_none(self):
        assert _clean_country('') is None

    def test_whitespace_only_returns_none(self):
        assert _clean_country('   ') is None


# ══════════════════════════════════════════════════════════════════════════
#  _make_key()
# ══════════════════════════════════════════════════════════════════════════

class TestMakeKey:
    def test_standard_key(self):
        row = {'mark_text': 'MyBrand', 'app_no': '12345', 'country': 'UAE'}
        assert _make_key(row) == ('mybrand', '12345', 'uae')

    def test_strips_whitespace(self):
        row = {'mark_text': '  MyBrand  ', 'app_no': ' 12345 ', 'country': ' UAE '}
        assert _make_key(row) == ('mybrand', '12345', 'uae')

    def test_none_values(self):
        # Rows with all-empty essentials get a per-row unique sentinel so
        # they are never grouped as duplicates of one another. The shape
        # is always a 3-tuple (G-4) with '__unique__' as the marker.
        row = {'mark_text': None, 'app_no': None, 'country': None}
        key = _make_key(row, row_index=0)
        assert key[0] == '__unique__'
        assert len(key) == 3

    def test_missing_keys(self):
        row = {}
        key = _make_key(row, row_index=0)
        assert key[0] == '__unique__'
        assert len(key) == 3

    def test_empty_essentials_yield_distinct_keys(self):
        """Two rows with the same trademark but empty country/app_no must
        NOT collide — that's the whole point of the per-row sentinel."""
        row_a = {'mark_text': 'BRAND', 'app_no': None, 'country': None}
        row_b = {'mark_text': 'BRAND', 'app_no': None, 'country': None}
        assert _make_key(row_a, row_index=0) != _make_key(row_b, row_index=1)

    def test_case_insensitive(self):
        row1 = {'mark_text': 'BRAND', 'app_no': '123', 'country': 'UAE'}
        row2 = {'mark_text': 'brand', 'app_no': '123', 'country': 'uae'}
        assert _make_key(row1) == _make_key(row2)

    def test_F30_existing_db_id_does_not_collide_with_incoming_row_index(self):
        """F-30: a DB row with id=N + empty essentials must produce a key
        DISTINCT from an incoming row at index=N + empty essentials.

        Pre-fix scenario:
            existing case id=5, all essentials empty → ('__unique__', '5', '')
            incoming row index=5, all essentials empty → ('__unique__', '5', '')
            → keys collide → incoming row classified as duplicate of
              unrelated case id=5 → in update mode, the new data
              silently overwrites case id=5.

        Post-fix: ``origin`` parameter namespaces the sentinel:
            existing → ('__unique__', 'existing:5', '')
            incoming → ('__unique__', 'incoming:5', '')
        """
        db_case = {'id': 5, 'mark_text': None, 'app_no': None, 'country': None}
        incoming_row = {'mark_text': None, 'app_no': None, 'country': None}

        existing_key = _make_key(db_case, row_index=5, origin='existing')
        incoming_key = _make_key(incoming_row, row_index=5, origin='incoming')

        assert existing_key != incoming_key, (
            f'F-30 collision: existing_key={existing_key!r} == '
            f'incoming_key={incoming_key!r}. An import would silently '
            f'overwrite an unrelated DB case.'
        )
        # Both still match the documented shape — '__unique__' marker + 3-tuple.
        assert existing_key[0] == '__unique__'
        assert incoming_key[0] == '__unique__'
        assert len(existing_key) == 3
        assert len(incoming_key) == 3

    def test_F30_default_origin_preserves_legacy_distinctness(self):
        """F-30: callers without ``origin`` (legacy / tests) still get
        per-row distinct keys — the default is 'incoming', and two rows
        at different indices produce different sentinels."""
        row_a = {'mark_text': None, 'app_no': None, 'country': None}
        row_b = {'mark_text': None, 'app_no': None, 'country': None}
        # No origin — defaults to 'incoming'.
        assert _make_key(row_a, row_index=0) != _make_key(row_b, row_index=1)


# ══════════════════════════════════════════════════════════════════════════
#  _split_status()
# ══════════════════════════════════════════════════════════════════════════

class TestSplitStatus:
    @pytest.fixture
    def status_types(self):
        return [
            {'id': 1, 'name': 'Ongoing'},
            {'id': 2, 'name': 'CLOSED'},
            {'id': 3, 'name': 'Registered'},
        ]

    def test_matched_status_single_line(self, status_types):
        """First line matches a status, no notes."""
        sid, unmatched, notes = _split_status('Ongoing', status_types)
        assert sid == 1
        assert unmatched is None
        assert notes is None

    def test_matched_status_with_notes(self, status_types):
        """First line matches, remaining lines are notes."""
        sid, unmatched, notes = _split_status('CLOSED\nSome notes here', status_types)
        assert sid == 2
        assert unmatched is None
        assert notes == 'Some notes here'

    def test_matched_case_insensitive(self, status_types):
        sid, unmatched, notes = _split_status('ongoing', status_types)
        assert sid == 1

    def test_unmatched_status(self, status_types):
        """First line doesn't match any status — notes = lines after first only."""
        sid, unmatched, notes = _split_status('NewStatus\nSome details', status_types)
        assert sid is None
        assert unmatched == 'NewStatus'
        assert notes == 'Some details'

    def test_empty_returns_none_tuple(self, status_types):
        assert _split_status('', status_types) == (None, None, None)
        assert _split_status(None, status_types) == (None, None, None)

    def test_whitespace_only_returns_none_tuple(self, status_types):
        assert _split_status('   ', status_types) == (None, None, None)


# ══════════════════════════════════════════════════════════════════════════
#  _process_date_field()
# ══════════════════════════════════════════════════════════════════════════

class TestProcessDateField:
    def test_valid_iso_date(self):
        row = {'exp_date': '2026-06-15', 'mark_text': 'TM'}
        warnings = []
        fixable = []
        _process_date_field(row, 'exp_date', 0, warnings, fixable)
        assert row['exp_date'] == '2026-06-15'
        assert warnings == []
        assert fixable == []

    def test_none_value_unchanged(self):
        row = {'exp_date': None, 'mark_text': 'TM'}
        warnings = []
        fixable = []
        _process_date_field(row, 'exp_date', 0, warnings, fixable)
        assert row['exp_date'] is None

    def test_empty_string_becomes_none(self):
        row = {'exp_date': '', 'mark_text': 'TM'}
        warnings = []
        fixable = []
        _process_date_field(row, 'exp_date', 0, warnings, fixable)
        assert row['exp_date'] is None

    def test_invalid_date_produces_warning_and_fixable(self):
        row = {'exp_date': 'garbage', 'mark_text': 'TM'}
        warnings = []
        fixable = []
        _process_date_field(row, 'exp_date', 0, warnings, fixable)
        assert row['exp_date'] is None
        assert len(warnings) == 1
        assert len(fixable) == 1
        assert fixable[0].field_name == 'exp_date'
        assert fixable[0].original_value == 'garbage'
        assert fixable[0].row_index == 0
        assert fixable[0].display_row_num == 1

    def test_deadline_prefix_cleaned(self):
        """Deadline field gets prefix cleaning before parsing."""
        row = {'exp_date': 'NEW: 2026-06-15', 'mark_text': 'TM'}
        warnings = []
        fixable = []
        _process_date_field(row, 'exp_date', 0, warnings, fixable)
        assert row['exp_date'] == '2026-06-15'

    def test_non_deadline_field_no_prefix_cleaning(self):
        """Non-deadline date fields do NOT get prefix cleaning."""
        row = {'app_date': '2026-06-15', 'mark_text': 'TM'}
        warnings = []
        fixable = []
        _process_date_field(row, 'app_date', 0, warnings, fixable)
        assert row['app_date'] == '2026-06-15'
