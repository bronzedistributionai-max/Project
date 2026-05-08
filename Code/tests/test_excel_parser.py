"""TST-01 FIX (2026-04-17): rewritten as proper pytest.

The previous file was a print-script; no ``assert``, no tmp_path,
wrote ``tests/dummy.xlsx`` into the source tree and left it on any
failure. Now uses ``tmp_path`` and real assertions.
"""
from __future__ import annotations

import pandas as pd

from modules import excel_importer


def test_read_file_ignores_unmapped_columns_and_empty_rows(tmp_path):
    """Unmapped columns are ignored; all-None rows are dropped."""
    df = pd.DataFrame({
        'Trademark Name': ['Rolex', 'Gucci', None],
        'Due Date': ['2023-01-01', '2024-02-02', None],
        'Junk Column': ['Blah', 'Blah2', 'Blah3'],
    })
    path = tmp_path / 'parser.xlsx'
    df.to_excel(path, index=False)

    mapping = {'Trademark Name': 'mark_text', 'Due Date': 'exp_date'}
    rows = excel_importer.read_file(str(path), mapping)

    # Third row had a junk value but no mapped-field data → dropped.
    assert len(rows) == 2, f'expected 2 rows after dropping empty, got {len(rows)}'
    assert rows[0]['mark_text'] == 'Rolex'
    assert rows[1]['mark_text'] == 'Gucci'
    # Junk column must NOT appear in the result.
    for r in rows:
        assert 'Junk Column' not in r
        assert 'junk_column' not in r
