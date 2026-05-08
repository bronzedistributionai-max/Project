"""F-023 / F-024 / F-025 (2026-04-28) — regression tests for Features 2, 3, 4
of the Excel import inspector overhaul.

Feature #2 (F-024) — Smart search + "Delete all matching":
    The inspector's search bar now matches against row data fields
    (not just the list label). The "Delete all matching" button marks
    every visible row for deletion in one click. Algorithmic core =
    bulk deletion via a set of filtered indices, which is the same
    contract the per-row 🗑 button uses (already covered by F-022).
    These tests pin: (a) the bulk pattern survives multiple deletes
    in one call, and (b) the inspector source carries the search
    helper + delete-all-matching button.

Feature #3 (F-025) — "Continue without fixing":
    A checkbox in Step 2 lets the user opt in to "treat unfixed dates
    as N/A". Confirm Import then auto-converts every fixable_item to
    an empty correction (validator turns it into exp_date=NULL +
    exp_date_is_na=1). Algorithmic core = apply_corrections with
    new_value='' clears fixable_items in bulk.

Feature #4 (F-023) — Bulk-apply for invalid mode:
    Invalid rows now follow the same Apply Corrections pattern as
    fixable rows — the per-row "Save & re-validate" button is gone.
    Algorithmic core = apply_corrections accepts corrections targeting
    multiple invalid rows in one call.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def fresh_db():
    from modules import database, settings_db
    tmp = Path(tempfile.mkdtemp()) / 'features_2_3_4.db'
    database.initialize(db_path=tmp)
    settings_db.insert_defaults()
    yield database
    try:
        database.close_all()
    except Exception:
        pass


def _stamp(rows):
    for i, r in enumerate(rows):
        r['_row_num'] = i + 1
    return rows


# ══════════════════════════════════════════════════════════════════════
#  Feature #4 — bulk-apply for invalid mode
# ══════════════════════════════════════════════════════════════════════

def test_bulk_corrections_fix_multiple_invalid_rows_in_one_call(fresh_db):
    """Three rows with empty mark_text (invalid). One apply_corrections
    call with three corrections must clear the invalid list."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': '', 'app_no': 'A1', 'country': 'US', 'exp_date': '2026-01-01'},
        {'mark_text': '', 'app_no': 'B1', 'country': 'US', 'exp_date': '2026-02-01'},
        {'mark_text': '', 'app_no': 'C1', 'country': 'US', 'exp_date': '2026-03-01'},
    ])
    initial = import_validator.validate(raw_rows, scope='trademarks')
    assert len(initial.invalid) == 3

    # All corrections in one call — the bulk pattern Feature #4 enables.
    corrections = [
        {'row_index': 0, 'field_name': 'mark_text', 'new_value': 'BRAND-A'},
        {'row_index': 1, 'field_name': 'mark_text', 'new_value': 'BRAND-B'},
        {'row_index': 2, 'field_name': 'mark_text', 'new_value': 'BRAND-C'},
    ]
    _, after = import_validator.apply_corrections(
        raw_rows, corrections, scope='trademarks',
    )
    assert after.invalid == []
    assert sorted(r['mark_text'] for r in after.new) == ['BRAND-A', 'BRAND-B', 'BRAND-C']


def test_bulk_corrections_partial_fixes_leave_remaining_invalid(fresh_db):
    """If the user only types into 2 of 3 invalid rows, the third stays
    invalid and the user can re-open the inspector to handle it."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': '', 'app_no': 'A1', 'country': 'US', 'exp_date': '2026-01-01'},
        {'mark_text': '', 'app_no': 'B1', 'country': 'US', 'exp_date': '2026-02-01'},
        {'mark_text': '', 'app_no': 'C1', 'country': 'US', 'exp_date': '2026-03-01'},
    ])
    corrections = [
        {'row_index': 0, 'field_name': 'mark_text', 'new_value': 'BRAND-A'},
        {'row_index': 2, 'field_name': 'mark_text', 'new_value': 'BRAND-C'},
    ]
    _, after = import_validator.apply_corrections(
        raw_rows, corrections, scope='trademarks',
    )
    assert len(after.invalid) == 1
    assert after.invalid[0]['row_num'] == 2  # the untouched row


def test_inspector_source_uses_bulk_apply_for_invalid_mode():
    """Source-inspection: invalid mode must NOT keep the per-row Save
    button; instead the bottom-bar Apply Corrections fires for both
    fixable AND invalid modes."""
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'import_issue_inspector.py').read_text(encoding='utf-8')

    # Bottom-bar Apply Corrections must accept invalid mode.
    assert "self._mode in ('fixable', 'invalid')" in src, (
        "F-023 regressed: Apply Corrections button must show for invalid mode."
    )
    # _invalid_entries dict must be initialized.
    assert '_invalid_entries' in src, (
        "F-023 regressed: invalid entries dict must exist for bulk-apply."
    )
    # The old per-row 'Save & re-validate' QPushButton wiring is gone.
    # The string itself may still appear in retrospective comments — what
    # we forbid is the actual button creation: ``QPushButton('Save &…')``.
    assert "QPushButton('Save & re-validate'" not in src, (
        "F-023 regressed: per-row 'Save & re-validate' button must be removed "
        "in favour of the bulk Apply Corrections flow."
    )
    # And the per-row apply helper that used to close the inspector.
    assert 'def _apply_invalid_fix(' not in src, (
        "F-023 regressed: per-row _apply_invalid_fix helper must be removed."
    )


# ══════════════════════════════════════════════════════════════════════
#  Feature #3 — "Continue without fixing"
# ══════════════════════════════════════════════════════════════════════

def test_empty_correction_clears_fixable_and_sets_is_na_for_one_row(fresh_db):
    """The N/A-conversion path used by Feature #3 with a single fixable.
    Pins the contract that empty new_value → fixable cleared,
    exp_date=None, exp_date_is_na=1."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'TM-X', 'app_no': 'X1', 'country': 'US', 'exp_date': 'definitely not a date'},
    ])
    initial = import_validator.validate(raw_rows, scope='trademarks')
    assert len(initial.fixable_items) == 1

    _, after = import_validator.apply_corrections(
        raw_rows,
        [{'row_index': 0, 'field_name': 'exp_date', 'new_value': ''}],
        scope='trademarks',
    )
    assert after.fixable_items == []
    assert after.new[0]['exp_date'] is None
    assert after.new[0]['exp_date_is_na'] == 1


def test_bulk_empty_corrections_clear_all_fixables(fresh_db):
    """Feature #3 core: auto-convert EVERY fixable item to '' in one call.
    Mirrors what _on_confirm_import does when the checkbox is on."""
    from modules import import_validator

    # Use clearly-unparseable strings — "bad-1" gets prefix-stripped to
    # "1" which the date parser then accepts as a year. We need values
    # the validator's prefix-strip + to_date both refuse.
    raw_rows = _stamp([
        {'mark_text': 'TM-A', 'app_no': 'A1', 'country': 'US', 'exp_date': 'definitely not a date A'},
        {'mark_text': 'TM-B', 'app_no': 'B1', 'country': 'US', 'exp_date': 'definitely not a date B'},
        {'mark_text': 'TM-C', 'app_no': 'C1', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': 'TM-D', 'app_no': 'D1', 'country': 'US', 'exp_date': 'definitely not a date D'},
    ])
    initial = import_validator.validate(raw_rows, scope='trademarks')
    assert len(initial.fixable_items) == 3

    # Auto-conversion: every fixable_item → empty correction.
    auto_corrections = [
        {
            'row_index': it.row_index,
            'field_name': it.field_name,
            'new_value': '',
        }
        for it in initial.fixable_items
    ]
    _, after = import_validator.apply_corrections(
        raw_rows, auto_corrections, scope='trademarks',
    )
    assert after.fixable_items == []
    # Every row that was fixable now has exp_date=None + is_na=1.
    bad_rows = [r for r in after.new if r['mark_text'] in ('TM-A', 'TM-B', 'TM-D')]
    assert len(bad_rows) == 3
    for r in bad_rows:
        assert r['exp_date'] is None
        assert r['exp_date_is_na'] == 1
    # Untouched good row remains valid.
    good_row = next(r for r in after.new if r['mark_text'] == 'TM-C')
    assert good_row['exp_date'] == '2026-06-15'
    assert good_row['exp_date_is_na'] == 0


def test_writer_accepts_report_after_auto_na_conversion(fresh_db):
    """End-to-end: F-020 writer guard passes after Feature #3 conversion.
    Pre-fix the writer raised ImportFailedError; with conversion, the
    write succeeds and rows land with exp_date=NULL + is_na=1."""
    from modules import cases_db, import_validator, import_writer

    raw_rows = _stamp([
        {'mark_text': 'TM-OK', 'app_no': 'OK1', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': 'TM-BAD', 'app_no': 'BAD1', 'country': 'US', 'exp_date': 'definitely not a date'},
    ])
    initial = import_validator.validate(raw_rows, scope='trademarks')
    assert initial.fixable_items, 'premise: bad row must be fixable'

    # Convert via the same path Feature #3 uses.
    auto_corrections = [
        {'row_index': it.row_index, 'field_name': it.field_name, 'new_value': ''}
        for it in initial.fixable_items
    ]
    _, after = import_validator.apply_corrections(
        raw_rows, auto_corrections, scope='trademarks',
    )
    assert not after.fixable_items
    result = import_writer.write(after, on_duplicate='skip', scope='trademarks')
    assert result.inserted == 2

    rows = sorted(cases_db.get_all_with_status(scope='trademarks'),
                  key=lambda r: r['mark_text'])
    assert rows[0]['mark_text'] == 'TM-BAD'
    assert rows[0]['exp_date'] is None
    assert rows[0]['exp_date_is_na'] == 1
    assert rows[1]['mark_text'] == 'TM-OK'
    assert rows[1]['exp_date'] == '2026-06-15'
    assert rows[1]['exp_date_is_na'] == 0


def test_import_window_source_has_continue_without_fix_flow():
    """Source-inspection: Feature #3 hooks must be in import_window."""
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'import_window.py').read_text(encoding='utf-8')
    assert '_continue_without_fix' in src, (
        "F-025 regressed: 'continue without fixing' state attribute missing."
    )
    assert '_on_continue_without_fix_toggled' in src, (
        "F-025 regressed: toggle handler missing."
    )
    # F-020 gate must consult the flag, not just count fixable_items.
    assert re.search(
        r'can_import\s*=\s*has_rows\s+and\s+\(\s*n_unresolved\s*==\s*0'
        r'\s+or\s+self\._continue_without_fix\s*\)',
        src,
    ), "F-025 regressed: F-020 gate must honour the opt-in."


# ══════════════════════════════════════════════════════════════════════
#  Feature #2 — Smart search + Delete all matching
# ══════════════════════════════════════════════════════════════════════

def _filtered(raw_rows, deleted: set[int]):
    filtered, index_map = [], []
    for orig_i, row in enumerate(raw_rows):
        if orig_i in deleted:
            continue
        filtered.append(row)
        index_map.append(orig_i)
    return filtered, index_map


def test_bulk_deletion_by_multiple_filtered_indices_in_one_call(fresh_db):
    """Feature #2's "Delete all matching" boils down to passing a set
    of FILTERED indices to the same delete pipeline as Feature #1.
    This pins the bulk-by-index contract: the resulting filtered list
    must skip every deleted row, the surviving rows keep their
    original Excel row numbers, and re-validation produces the
    expected report."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'A', 'app_no': '1', 'country': 'US', 'exp_date': '2026-01-01'},
        {'mark_text': 'B', 'app_no': '2', 'country': 'UK', 'exp_date': '2026-02-01'},
        {'mark_text': 'C', 'app_no': '3', 'country': 'US', 'exp_date': '2026-03-01'},
        {'mark_text': 'D', 'app_no': '4', 'country': 'US', 'exp_date': '2026-04-01'},
        {'mark_text': 'E', 'app_no': '5', 'country': 'UK', 'exp_date': '2026-05-01'},
    ])

    # Simulate "Delete all matching country=US" — would come from
    # _collect_visible_indices on a filtered view.
    deleted_filtered = {0, 2, 3}  # A, C, D — all three US rows
    filtered, index_map = _filtered(raw_rows, deleted_filtered)
    assert index_map == [1, 4]

    after = import_validator.validate(filtered, scope='trademarks')
    surviving = sorted(r['_row_num'] for r in after.new)
    assert surviving == [2, 5]


def test_inspector_source_has_smart_search_helpers():
    """Source-inspection: the search + delete-all-matching helpers exist
    and the search bar is wired to the richer matcher."""
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'import_issue_inspector.py').read_text(encoding='utf-8')
    assert '_entry_matches_query' in src, (
        "F-024 regressed: smart-search helper _entry_matches_query missing."
    )
    assert '_collect_visible_indices' in src, (
        "F-024 regressed: visible-index collector missing — Delete all "
        "matching cannot determine targets without it."
    )
    assert '_delete_all_matching' in src, (
        "F-024 regressed: bulk delete handler missing."
    )
    assert '_delete_matching_btn' in src, (
        "F-024 regressed: 'Delete all matching' button missing from header."
    )


def test_search_matches_across_row_data_not_just_label():
    """Source-inspection: the matcher must scan dict values too — not
    only the list label. Otherwise typing a country code would never
    find rows whose label only mentions the trademark."""
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'import_issue_inspector.py').read_text(encoding='utf-8')
    # The matcher iterates over row.items() to scan values.
    assert 'for k, v in row.items()' in src, (
        "F-024 regressed: search must scan dict values, not only labels."
    )
