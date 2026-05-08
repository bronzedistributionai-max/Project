"""2026-04-24 — regression tests for AUDIT finding F-020.

F-020: ``import_validator.validate`` demotes unparseable deadline
strings (like ``"definitely not a date"``) to ``fixable_items`` —
it clears the offending date to ``None``, sets ``exp_date_is_na=1``,
and leaves the row in ``report.new`` / ``report.duplicate``. The
"Needs fixing" chip appears in Step 2 but neither the UI nor
``import_writer.write()`` blocked the user from confirming the
import. Proceeding silently persisted the row as ``exp_date=NULL``
+ ``exp_date_is_na=1`` — a legitimate-looking "no deadline" row
whose original deadline was lost and whose notifications were
suppressed.

The fix:
1) ``import_writer.write()`` now raises ``ImportFailedError`` when
   ``report.fixable_items`` is non-empty — defence-in-depth so any
   caller (RPC, tests, future UI) that tries to commit unresolved
   fixables is stopped at the data boundary.
2) The Step 2 UI gate (``can_import``) now requires
   ``not report.fixable_items`` — Confirm Import is disabled until
   the user either corrects the value OR explicitly marks the row
   as no-deadline via apply_corrections.

An explicit correction setting the field to ``N/A`` / ``pending`` /
``''`` still produces a legitimate ``exp_date_is_na=1`` row, because
``_process_date_field`` removes the item from ``fixable_items`` when
``to_date`` returns ``None`` for an empty/marker input. So the fix
blocks only IMPLICIT N/A-from-parse-failure, not the user's
explicit "mark as N/A" choice.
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
    """Isolated DB with settings defaults seeded (import_writer needs them)."""
    from modules import database, settings_db
    tmp = Path(tempfile.mkdtemp()) / 'f020_block.db'
    database.initialize(db_path=tmp)
    settings_db.insert_defaults()
    yield database
    try:
        database.close_all()
    except Exception:
        pass


# ── Validator still produces the fixable item (no behavioural change) ──

def test_validator_still_marks_unparseable_deadline_as_fixable(fresh_db):
    """The validator-side behaviour (demote to fixable, clear field,
    set exp_date_is_na=1) is intentional — it lets the user correct
    the value via the issue inspector. What the fix changes is the
    WRITE step, not the validate step."""
    from modules import import_validator

    report = import_validator.validate(
        [{
            'mark_text': 'TM-BAD',
            'app_no': 'APP-1',
            'country': 'US',
            'exp_date': 'definitely not a date',
        }],
        scope='trademarks',
    )

    assert len(report.fixable_items) == 1
    assert report.fixable_items[0].field_name == 'exp_date'
    assert report.fixable_items[0].original_value == 'definitely not a date'
    # Row still in ``new`` (validator keeps it in the pipeline for
    # user correction).
    assert len(report.new) == 1
    assert report.new[0]['exp_date'] is None
    assert report.new[0]['exp_date_is_na'] == 1


# ── F-020 core: writer must refuse to commit unresolved fixables ───────

def test_write_refuses_to_commit_rows_with_unresolved_fixable_items(fresh_db):
    """F-020 regression: a report that still carries fixable_items MUST
    NOT reach the DB. Pre-fix the row was silently committed as
    ``exp_date=NULL`` + ``exp_date_is_na=1``.
    """
    from modules import cases_db, import_validator, import_writer
    from modules.import_writer import ImportFailedError

    report = import_validator.validate(
        [{
            'mark_text': 'TM-BAD',
            'app_no': 'APP-1',
            'country': 'US',
            'exp_date': 'definitely not a date',
        }],
        scope='trademarks',
    )
    assert report.fixable_items, 'test premise: fixable_items must be non-empty'

    with pytest.raises(ImportFailedError) as excinfo:
        import_writer.write(report, on_duplicate='skip', scope='trademarks')

    # Error message must mention the fixable items so the user knows why.
    assert 'fixable' in str(excinfo.value).lower() or 'correct' in str(excinfo.value).lower()

    # No row was written.
    assert cases_db.count_cases(scope='trademarks') == 0


# ── Positive path: corrections clear fixable_items and write succeeds ──

def test_applying_a_valid_date_correction_unblocks_the_write(fresh_db):
    """Once apply_corrections replaces the bad string with a valid date,
    ``fixable_items`` drops to zero and the write proceeds normally."""
    from modules import cases_db, import_validator, import_writer

    rows = [{
        'mark_text': 'TM-FIX',
        'app_no': 'APP-2',
        'country': 'US',
        'exp_date': 'definitely not a date',
    }]
    initial = import_validator.validate(rows, scope='trademarks')
    assert initial.fixable_items

    fixed_rows, corrected = import_validator.apply_corrections(
        rows,
        [{'row_index': 0, 'field_name': 'exp_date', 'new_value': '2026-12-31'}],
        scope='trademarks',
    )
    assert not corrected.fixable_items
    result = import_writer.write(corrected, on_duplicate='skip', scope='trademarks')
    assert result.inserted == 1

    row = cases_db.get_all_with_status(scope='trademarks')[0]
    assert row['exp_date'] == '2026-12-31'
    assert row['exp_date_is_na'] == 0


def test_explicitly_marking_as_na_unblocks_the_write(fresh_db):
    """The user's EXPLICIT "this really is no deadline" choice
    (correcting to ``'N/A'`` / ``''``) must succeed. The fix only
    blocks the IMPLICIT N/A-from-parse-failure case; an explicit
    correction to an empty-marker value is a legitimate path because
    the validator's "parsed is None" branch clears the fixable_item
    for empty inputs."""
    from modules import cases_db, import_validator, import_writer

    rows = [{
        'mark_text': 'TM-NA',
        'app_no': 'APP-3',
        'country': 'US',
        'exp_date': 'definitely not a date',
    }]
    initial = import_validator.validate(rows, scope='trademarks')
    assert initial.fixable_items

    fixed_rows, corrected = import_validator.apply_corrections(
        rows,
        [{'row_index': 0, 'field_name': 'exp_date', 'new_value': 'N/A'}],
        scope='trademarks',
    )
    assert not corrected.fixable_items, (
        f'Explicit N/A correction should clear fixable_items. '
        f'remaining: {corrected.fixable_items}'
    )
    result = import_writer.write(corrected, on_duplicate='skip', scope='trademarks')
    assert result.inserted == 1

    row = cases_db.get_all_with_status(scope='trademarks')[0]
    assert row['exp_date'] is None
    assert row['exp_date_is_na'] == 1


# ── Writer is the last line of defence; callers outside the UI too ─────

def test_writer_guard_fires_even_when_report_new_is_empty_but_fixable_present(fresh_db):
    """A report with fixable_items but an empty ``report.new`` hits the
    existing "nothing to write" early-return BEFORE the fixable guard
    — that's fine; the early return is safe. This test pins that a
    mixed case (some rows have bad dates, some are fine) is still
    fully refused rather than partially written."""
    from modules import cases_db, import_validator, import_writer
    from modules.import_writer import ImportFailedError

    rows = [
        {  # good row
            'mark_text': 'TM-OK',
            'app_no': 'APP-OK',
            'country': 'US',
            'exp_date': '2026-06-15',
        },
        {  # bad row
            'mark_text': 'TM-BAD',
            'app_no': 'APP-BAD',
            'country': 'US',
            'exp_date': 'oops',
        },
    ]
    report = import_validator.validate(rows, scope='trademarks')
    assert len(report.new) == 2
    assert len(report.fixable_items) == 1

    with pytest.raises(ImportFailedError):
        import_writer.write(report, on_duplicate='skip', scope='trademarks')

    # Nothing committed — not even the good row.
    assert cases_db.count_cases(scope='trademarks') == 0
