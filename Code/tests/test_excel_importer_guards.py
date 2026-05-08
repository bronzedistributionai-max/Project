"""Tests for excel_importer guards added in the hardening pass.

Covers:
    E-03 — _clean_value strips whitespace and converts empty → None.
    E-04 — read_file rejects column_mapping with duplicate target fields.
    E-01 — read_file enforces IMPORT_MAX_ROWS row limit.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from modules import excel_importer


# ── E-03 — _clean_value empty / whitespace strings ─────────────────────────

def test_clean_value_empty_string_returns_none():
    assert excel_importer._clean_value('') is None


def test_clean_value_whitespace_only_returns_none():
    assert excel_importer._clean_value('   \t\n  ') is None


def test_clean_value_strips_surrounding_whitespace():
    assert excel_importer._clean_value('  hello  ') == 'hello'


def test_clean_value_preserves_internal_whitespace():
    assert excel_importer._clean_value('  a b  ') == 'a b'


# ── E-04 — duplicate target fields rejected ────────────────────────────────

def _make_xlsx(tmp_path: Path, headers: list[str], rows: list[list]) -> Path:
    p = tmp_path / 'sample.xlsx'
    df = pd.DataFrame(rows, columns=headers)
    df.to_excel(p, index=False, engine='openpyxl')
    return p


def test_read_file_rejects_duplicate_target_fields(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path, ['A', 'B'], [['x', 'y']])
    mapping = {'A': 'name', 'B': 'name'}  # duplicate target
    with pytest.raises(ValueError, match='Duplicate target fields'):
        excel_importer.read_file(f, column_mapping=mapping)


def test_read_file_unique_targets_ok(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path, ['A', 'B'], [['x', 'y']])
    mapping = {'A': 'name', 'B': 'code'}
    rows = excel_importer.read_file(f, column_mapping=mapping)
    assert rows == [{'name': 'x', 'code': 'y'}]


# ── E-01 — IMPORT_MAX_ROWS guard ───────────────────────────────────────────

def test_read_file_rejects_too_many_rows(tmp_path: Path, monkeypatch) -> None:
    f = _make_xlsx(tmp_path, ['A'], [[i] for i in range(50)])

    # Force IMPORT_MAX_ROWS=10 via settings_db.get_int monkeypatch.
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int', lambda key, default=0: 10
                        if key == 'IMPORT_MAX_ROWS' else default)

    with pytest.raises(ValueError, match='maximum allowed'):
        excel_importer.read_file(f, column_mapping={'A': 'value'})


def test_read_file_under_limit_ok(tmp_path: Path, monkeypatch) -> None:
    f = _make_xlsx(tmp_path, ['A'], [[i] for i in range(5)])
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int', lambda key, default=0: 1000
                        if key == 'IMPORT_MAX_ROWS' else default)
    rows = excel_importer.read_file(f, column_mapping={'A': 'value'})
    assert len(rows) == 5
