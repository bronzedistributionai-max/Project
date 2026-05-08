"""F-039 (2026-04-28): regression tests for auto-detect + user-confirm
date column workflow.

Two layers covered:

1. ``_detect_date_columns`` confidence classification.
   The detector flags low-median-year and narrow-range candidates as
   suspicious so the UI can ask for confirmation instead of silently
   typing ``sn`` / ``classes`` columns as date — the false-positive
   that produced 2252 spurious warnings during the Gianfranco Ferre
   import (2026-04-28).

2. ``_DateConfirmDialog`` default state and ``picked()`` semantics.
   Confident candidates start checked, suspicious start unchecked, and
   ``picked()`` reports the user's final selection.
"""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from ui.redesign.import_window import (
    DetectedDateColumn,
    _DateConfirmDialog,
    _detect_date_columns,
)


_APP = QApplication.instance() or QApplication(sys.argv)


# ── Detector confidence classification ──────────────────────────────────

def test_real_date_column_is_confident():
    """Modern-year YYYY-MM-DD strings classify as confident."""
    rows = [{'exp_date': f'2024-{(i % 12) + 1:02d}-15'} for i in range(50)]
    detections = _detect_date_columns(
        rows, {'Exp Date': 'exp_date'}, essential_cols=set(),
    )
    assert len(detections) == 1
    assert detections[0].confident
    assert detections[0].suspicion_reason == ''


def test_small_int_column_is_suspicious():
    """Integer columns like ``classes`` (1-45) decode as 1900-01-xx
    via Excel-serial fallback. The detector must flag them."""
    rows = [{'classes': (i % 45) + 1} for i in range(50)]
    detections = _detect_date_columns(
        rows, {'Classes': 'classes'}, essential_cols=set(),
    )
    assert len(detections) == 1
    d = detections[0]
    assert not d.confident
    assert d.year_min < 1970
    assert 'median' in d.suspicion_reason.lower()


def test_excel_serial_real_dates_are_confident():
    """Large Excel serials (post-2000) belong to real date columns
    and must not be flagged as suspicious."""
    # Serial 44197 = 2021-01-01.
    rows = [{'reg_date': 44197 + i * 10} for i in range(50)]
    detections = _detect_date_columns(
        rows, {'Reg Date': 'reg_date'}, essential_cols=set(),
    )
    assert len(detections) == 1
    assert detections[0].confident
    assert detections[0].year_min >= 2020


def test_wide_year_range_is_confident():
    """Year span >= 2 with median in the modern era stays confident."""
    rows = [{'app_date': f'{1990 + (i % 30)}-06-15'} for i in range(50)]
    detections = _detect_date_columns(
        rows, {'App Date': 'app_date'}, essential_cols=set(),
    )
    assert len(detections) == 1
    assert detections[0].confident


def test_essential_columns_are_skipped():
    """The detector ignores essential-role columns (mark_text etc.) so
    we do not redundantly flag them."""
    rows = [{'mark_text': 'BRAND_X'} for _ in range(20)]
    detections = _detect_date_columns(
        rows, {'Mark': 'mark_text'}, essential_cols={'mark_text'},
    )
    assert detections == []


def test_internal_marker_columns_are_skipped():
    """Underscore-prefixed and special internal fields are skipped."""
    rows = [
        {'_raw_status': 'Active', 'status_id': 1, 'exp_date_is_na': 0}
        for _ in range(20)
    ]
    detections = _detect_date_columns(
        rows,
        {'Status': '_raw_status', 'SID': 'status_id', 'NA': 'exp_date_is_na'},
        essential_cols=set(),
    )
    assert detections == []


def test_low_date_density_is_skipped():
    """If <80% of non-null values parse as dates, the column is dropped."""
    rows = [{'mixed': '2024-01-15' if i % 5 == 0 else 'not a date'}
            for i in range(50)]
    detections = _detect_date_columns(
        rows, {'Mixed': 'mixed'}, essential_cols=set(),
    )
    assert detections == []


def test_all_null_column_is_skipped():
    rows = [{'a': None} for _ in range(10)]
    detections = _detect_date_columns(rows, {'A': 'a'}, essential_cols=set())
    assert detections == []


# ── Confirm-dialog default checkbox state ───────────────────────────────

def _make_detection(name: str, *, confident: bool, year_min=2024,
                    year_max=2024, reason='') -> DetectedDateColumn:
    return DetectedDateColumn(
        column_name=name, confident=confident,
        year_min=year_min, year_max=year_max, sample_count=50,
        suspicion_reason=reason,
    )


def test_dialog_pre_checks_confident_columns():
    """Confident detections start checked; suspicious start unchecked."""
    detections = [
        _make_detection('exp_date', confident=True),
        _make_detection('app_date', confident=True),
        _make_detection('sn', confident=False, year_min=1900, year_max=1900,
                        reason='median parsed year is 1900'),
        _make_detection('classes', confident=False, year_min=1900, year_max=1900,
                        reason='median parsed year is 1900'),
    ]
    dlg = _DateConfirmDialog(detections)
    assert dlg.picked() == {'exp_date', 'app_date'}


def test_dialog_picked_reflects_user_edits():
    """User toggles update ``picked()``."""
    detections = [
        _make_detection('exp_date', confident=True),
        _make_detection('sn', confident=False, year_min=1900, year_max=1900,
                        reason='likely false positive'),
    ]
    dlg = _DateConfirmDialog(detections)
    # User opts the suspicious one IN, the confident one OUT.
    dlg._checkboxes['sn'].setChecked(True)
    dlg._checkboxes['exp_date'].setChecked(False)
    assert dlg.picked() == {'sn'}


def test_dialog_picked_empty_when_all_unchecked():
    """Unchecking every row yields the empty set — nothing typed as date."""
    detections = [
        _make_detection('exp_date', confident=True),
        _make_detection('app_date', confident=True),
    ]
    dlg = _DateConfirmDialog(detections)
    for cb in dlg._checkboxes.values():
        cb.setChecked(False)
    assert dlg.picked() == set()


def test_dialog_renders_one_row_per_detection():
    """Every detection produces exactly one labelled checkbox."""
    detections = [
        _make_detection(f'col_{i}', confident=(i % 2 == 0))
        for i in range(5)
    ]
    dlg = _DateConfirmDialog(detections)
    assert set(dlg._checkboxes.keys()) == {f'col_{i}' for i in range(5)}
