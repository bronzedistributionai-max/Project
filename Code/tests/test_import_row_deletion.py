"""F-022 (2026-04-28) — regression tests for per-row deletion in the import inspector.

Feature #1 introduces a per-row "Exclude from import" button in the
``IssueInspectorWindow`` for invalid + fixable rows. The orchestration
layer (``ui.redesign.import_window``) tracks excluded rows in
``_deleted_row_indices`` and translates between the inspector's
FILTERED row indices and the original ``_raw_rows`` indices via
``_index_map``.

These tests pin the algorithmic invariants the orchestration relies on:

  1. Pre-stamping ``_row_num`` once at read time keeps Excel row numbers
     stable across every subsequent re-validation of a filtered subset.
  2. ``apply_corrections`` operates on a filtered list and writes back
     to the right rows when the caller merges via ``_index_map``.
  3. Removing a duplicate row from a within-file pair correctly
     reclassifies the surviving row from ``duplicate`` to ``new``.
  4. Restoring all excluded rows reproduces the original report.

The tests work directly against ``import_validator`` (no Qt). The
orchestration recipe (filter → validate → merge) is reproduced inline
so the tests pin the same algorithm the real import_window runs.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def fresh_db():
    """Isolated DB so cases_db.get_all_keys + status_db.get_all work."""
    from modules import database, settings_db
    tmp = Path(tempfile.mkdtemp()) / 'f022_delete.db'
    database.initialize(db_path=tmp)
    settings_db.insert_defaults()
    yield database
    try:
        database.close_all()
    except Exception:
        pass


def _stamp(rows):
    """Mirror what import_window._on_done does — pre-stamp _row_num."""
    for i, r in enumerate(rows):
        r['_row_num'] = i + 1
    return rows


def _filtered(raw_rows, deleted: set[int]):
    """Mirror import_window's filtered list + index_map build.

    Returns (filtered_rows, index_map) where
    ``index_map[filtered_position] == original_index``.
    """
    filtered = []
    index_map = []
    for orig_i, row in enumerate(raw_rows):
        if orig_i in deleted:
            continue
        filtered.append(row)
        index_map.append(orig_i)
    return filtered, index_map


def _merge_back(raw_rows, modified_filtered, index_map):
    """Mirror import_window's merge: write modified rows back at original
    positions in a fresh list (don't mutate input)."""
    out = list(raw_rows)
    for fi, oi in enumerate(index_map):
        out[oi] = modified_filtered[fi]
    return out


# ══════════════════════════════════════════════════════════════════════
#  Test 1 — invalid row exclusion preserves Excel row numbers
# ══════════════════════════════════════════════════════════════════════

def test_invalid_row_exclusion_preserves_excel_row_numbers(fresh_db):
    """After excluding row 2, the remaining rows must still report their
    ORIGINAL Excel row numbers (1, 3, 4) — not the filtered positions
    (1, 2, 3)."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'BRAND-A', 'app_no': 'A1', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': '', 'app_no': 'BAD', 'country': 'US', 'exp_date': '2026-06-15'},   # invalid (empty mark)
        {'mark_text': 'BRAND-C', 'app_no': 'C1', 'country': 'US', 'exp_date': 'oops'},   # fixable
        {'mark_text': 'BRAND-D', 'app_no': 'D1', 'country': 'US', 'exp_date': '2026-08-20'},
    ])

    # Initial validate sees all 4 rows.
    initial = import_validator.validate(raw_rows, scope='trademarks')
    assert len(initial.invalid) == 1
    assert initial.invalid[0]['row_num'] == 2
    assert len(initial.fixable_items) == 1
    assert initial.fixable_items[0].display_row_num == 3
    new_row_nums = sorted(r['_row_num'] for r in initial.new)
    assert new_row_nums == [1, 3, 4]  # row 3 stays in new (fixable_items only block writer)

    # Exclude row at original index 1 (Excel row 2 — the invalid one).
    filtered, index_map = _filtered(raw_rows, deleted={1})
    assert index_map == [0, 2, 3]

    re_report = import_validator.validate(filtered, scope='trademarks')
    # No more invalid rows.
    assert re_report.invalid == []
    # Fixable item still shows ORIGINAL Excel row number 3 (not filtered position 2).
    assert len(re_report.fixable_items) == 1
    assert re_report.fixable_items[0].display_row_num == 3, (
        'After exclusion, the fixable item still points to Excel row 3 — '
        'this is what the user sees in the inspector.'
    )
    # Surviving "new" rows still carry the original Excel numbers.
    new_row_nums = sorted(r['_row_num'] for r in re_report.new)
    assert new_row_nums == [1, 3, 4]


# ══════════════════════════════════════════════════════════════════════
#  Test 2 — delete + correction on another row without index corruption
# ══════════════════════════════════════════════════════════════════════

def test_delete_then_correction_on_another_row_no_index_corruption(fresh_db):
    """Exclude row at original index 1, then apply a correction on the
    fixable item at original index 2. The correction must land on the
    correct original row (not the wrong physical Excel row)."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'BRAND-A', 'app_no': 'A1', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': '', 'app_no': 'BAD', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': 'BRAND-C', 'app_no': 'C1', 'country': 'US', 'exp_date': 'oops'},
        {'mark_text': 'BRAND-D', 'app_no': 'D1', 'country': 'US', 'exp_date': '2026-08-20'},
    ])

    # Step 1: exclude the invalid row.
    deleted: set[int] = {1}
    filtered, index_map = _filtered(raw_rows, deleted)
    assert index_map == [0, 2, 3]

    re_report = import_validator.validate(filtered, scope='trademarks')
    fixable = re_report.fixable_items[0]
    # The inspector sees row_index=1 in the FILTERED coordinate space
    # (because filtered_rows = [BRAND-A, BRAND-C, BRAND-D] and BRAND-C
    # is at filtered position 1).
    assert fixable.row_index == 1
    assert fixable.display_row_num == 3  # original Excel row 3

    # Step 2: apply a correction on that fixable row (filtered index 1).
    correction = {'row_index': 1, 'field_name': 'exp_date', 'new_value': '2026-09-09'}
    modified_filtered, after = import_validator.apply_corrections(
        filtered, [correction], scope='trademarks',
    )

    # The correction landed on the right row in the FILTERED list.
    assert modified_filtered[1]['mark_text'] == 'BRAND-C'
    assert modified_filtered[1]['exp_date'] == '2026-09-09'
    # No more fixable items, no invalid items.
    assert after.fixable_items == []
    assert after.invalid == []

    # Step 3: merge back into _raw_rows at original positions. The
    # excluded row at original index 1 must remain UNTOUCHED so a
    # future Restore All can re-include it.
    new_raw = _merge_back(raw_rows, modified_filtered, index_map)
    assert new_raw[0]['mark_text'] == 'BRAND-A'
    assert new_raw[1]['mark_text'] == ''  # untouched, still excluded
    assert new_raw[1]['app_no'] == 'BAD'
    assert new_raw[2]['mark_text'] == 'BRAND-C'
    assert new_raw[2]['exp_date'] == '2026-09-09'  # correction applied
    assert new_raw[3]['mark_text'] == 'BRAND-D'

    # The pre-stamped _row_num on every original row is still intact.
    assert [r['_row_num'] for r in new_raw] == [1, 2, 3, 4]


# ══════════════════════════════════════════════════════════════════════
#  Test 3 — duplicate-within-file reclassification after first deletion
# ══════════════════════════════════════════════════════════════════════

def test_duplicate_within_file_reclassified_after_first_deletion(fresh_db):
    """Two rows share the same key. The validator marks the SECOND as a
    duplicate of the FIRST. After excluding the first row, the second
    must be reclassified as ``new`` (no other row to be a duplicate of)."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'TWIN', 'app_no': 'T1', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': 'TWIN', 'app_no': 'T1', 'country': 'US', 'exp_date': '2026-07-30'},
        {'mark_text': 'OTHER', 'app_no': 'O1', 'country': 'US', 'exp_date': '2026-06-15'},
    ])

    initial = import_validator.validate(raw_rows, scope='trademarks')
    # Row 1 is "new", row 2 is "duplicate of row 1", row 3 is "new".
    assert sorted(r['_row_num'] for r in initial.new) == [1, 3]
    assert len(initial.duplicate) == 1
    assert initial.duplicate[0]['_row_num'] == 2
    assert initial.duplicate[0]['_duplicate_of_row'] == 1

    # Exclude row at original index 0 (Excel row 1 — the first TWIN).
    filtered, index_map = _filtered(raw_rows, deleted={0})
    assert index_map == [1, 2]

    re_report = import_validator.validate(filtered, scope='trademarks')
    # Now both surviving rows are NEW — the second TWIN no longer has
    # a "first occurrence" to be a duplicate of.
    assert re_report.duplicate == []
    surviving_row_nums = sorted(r['_row_num'] for r in re_report.new)
    assert surviving_row_nums == [2, 3], (
        'After excluding row 1, the surviving TWIN at original Excel row 2 '
        'must be reclassified as new (and still display row_num=2).'
    )


# ══════════════════════════════════════════════════════════════════════
#  Test 4 — Restore All re-includes excluded rows
# ══════════════════════════════════════════════════════════════════════

def test_restore_all_re_includes_excluded_rows(fresh_db):
    """After excluding rows and then restoring all, the report must
    match the original validate() result on the full input."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'BRAND-A', 'app_no': 'A1', 'country': 'US', 'exp_date': '2026-06-15'},
        {'mark_text': 'BRAND-B', 'app_no': 'B1', 'country': 'US', 'exp_date': '2026-07-20'},
        {'mark_text': 'BRAND-C', 'app_no': 'C1', 'country': 'US', 'exp_date': 'oops'},
        {'mark_text': '', 'app_no': 'BAD', 'country': 'US', 'exp_date': '2026-08-20'},
    ])

    # Original report — baseline to compare against post-restore.
    baseline = import_validator.validate(raw_rows, scope='trademarks')
    baseline_new = sorted(r['_row_num'] for r in baseline.new)
    baseline_invalid = [(inv['row_num'], inv['field_name']) for inv in baseline.invalid]
    baseline_fixable = [(fi.display_row_num, fi.field_name) for fi in baseline.fixable_items]

    # Exclude two rows: the fixable row (idx 2) and the invalid row (idx 3).
    deleted = {2, 3}
    filtered, index_map = _filtered(raw_rows, deleted)
    assert index_map == [0, 1]

    excluded_report = import_validator.validate(filtered, scope='trademarks')
    assert excluded_report.invalid == []
    assert excluded_report.fixable_items == []
    assert sorted(r['_row_num'] for r in excluded_report.new) == [1, 2]

    # Restore all — equivalent to clearing _deleted_row_indices and
    # re-validating against the full _raw_rows list.
    restored_report = import_validator.validate(raw_rows, scope='trademarks')
    restored_new = sorted(r['_row_num'] for r in restored_report.new)
    restored_invalid = [(inv['row_num'], inv['field_name']) for inv in restored_report.invalid]
    restored_fixable = [(fi.display_row_num, fi.field_name) for fi in restored_report.fixable_items]

    assert restored_new == baseline_new
    assert restored_invalid == baseline_invalid
    assert restored_fixable == baseline_fixable


# ══════════════════════════════════════════════════════════════════════
#  Test 5 — pre-stamped _row_num survives a chain: delete, correct,
#  delete again. Bonus regression for the "_row_num must not drift"
#  invariant that the whole feature relies on.
# ══════════════════════════════════════════════════════════════════════

def test_row_num_stable_across_chained_operations(fresh_db):
    """Stack deletion, correction, and another deletion. Every surviving
    row must still report its original Excel row number throughout."""
    from modules import import_validator

    raw_rows = _stamp([
        {'mark_text': 'A', 'app_no': '1', 'country': 'US', 'exp_date': '2026-01-01'},
        {'mark_text': '', 'app_no': '2', 'country': 'US', 'exp_date': '2026-02-01'},  # invalid
        {'mark_text': 'C', 'app_no': '3', 'country': 'US', 'exp_date': 'oops'},        # fixable
        {'mark_text': 'D', 'app_no': '4', 'country': 'US', 'exp_date': '2026-04-01'},
        {'mark_text': 'E', 'app_no': '5', 'country': 'US', 'exp_date': '2026-05-01'},
    ])

    # Round 1: exclude the invalid row (original index 1).
    deleted: set[int] = {1}
    filtered, index_map = _filtered(raw_rows, deleted)
    r1 = import_validator.validate(filtered, scope='trademarks')
    assert sorted(x['_row_num'] for x in r1.new) == [1, 3, 4, 5]
    fixable = r1.fixable_items[0]
    assert fixable.display_row_num == 3
    assert fixable.row_index == 1  # filtered index for original row 2 (idx=2 in raw)

    # Round 2: apply a correction on the fixable row.
    modified_filtered, r2 = import_validator.apply_corrections(
        filtered,
        [{'row_index': fixable.row_index, 'field_name': 'exp_date', 'new_value': '2026-03-15'}],
        scope='trademarks',
    )
    raw_rows = _merge_back(raw_rows, modified_filtered, index_map)
    assert raw_rows[2]['exp_date'] == '2026-03-15'  # correction landed at original idx 2
    assert raw_rows[1]['mark_text'] == ''           # excluded row untouched

    # Round 3: exclude another row (original index 3 — Excel row 4).
    deleted.add(3)
    filtered, index_map = _filtered(raw_rows, deleted)
    assert index_map == [0, 2, 4]
    r3 = import_validator.validate(filtered, scope='trademarks')
    surviving = sorted(x['_row_num'] for x in r3.new)
    assert surviving == [1, 3, 5], (
        'After excluding rows 2 and 4, surviving rows must still display '
        'original Excel row numbers 1, 3, 5 — not filtered positions 1, 2, 3.'
    )
    assert r3.fixable_items == []
    assert r3.invalid == []
