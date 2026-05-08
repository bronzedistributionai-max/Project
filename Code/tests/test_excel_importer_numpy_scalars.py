"""2026-04-23 — regression tests for numpy scalar leakage from excel_importer.

Root cause of ``server error (correlation id 33b06c3ac332)``: pandas
returns numpy scalar types (``numpy.int64``, ``numpy.float64``, ...) for
numeric columns. These do NOT inherit from Python's built-in ``int`` /
``float`` on modern Python 3, so every ``isinstance(value, int)`` /
``isinstance(value, float)`` check in ``_clean_value`` returned False
and the numpy scalar passed through unchanged. When the server returned
the rows over RPC, ``utils/rpc_types.py:encode`` rejected them with
``TypeError: Cannot encode object of type int64`` — surfaced to the UI
as a generic "Could not process the file data" dialog.

These tests pin numpy → Python conversion at the ``_clean_value`` layer
(the source of the numpy leak) and verify a round-trip through the RPC
encoder now succeeds.
"""

from __future__ import annotations

import numpy as np
import pytest

from modules.excel_importer import _clean_value
from utils import rpc_types


# ── _clean_value normalises numpy scalars ──────────────────────────────

class TestCleanValueNumpyScalars:

    def test_int64_becomes_python_int(self):
        out = _clean_value(np.int64(42))
        assert out == 42
        assert type(out) is int, (
            f'expected native int, got {type(out).__name__}'
        )

    def test_int32_becomes_python_int(self):
        out = _clean_value(np.int32(7))
        assert type(out) is int

    def test_float64_whole_becomes_python_int(self):
        """Existing rule: whole floats (12345.0) collapse to int (12345).
        The numpy path must recurse so this still applies after .item()."""
        out = _clean_value(np.float64(12345.0))
        assert out == 12345
        assert type(out) is int

    def test_float64_fractional_stays_python_float(self):
        out = _clean_value(np.float64(1500.5))
        assert out == 1500.5
        assert type(out) is float

    def test_float64_nan_becomes_none(self):
        """numpy NaN → .item() → Python nan → step 2 → None."""
        out = _clean_value(np.float64('nan'))
        assert out is None

    def test_bool_becomes_python_bool(self):
        out = _clean_value(np.bool_(True))
        assert out is True
        assert type(out) is bool


# ── Round-trip through the RPC encoder ──────────────────────────────────

class TestRpcEncodeAcceptsCleanedRows:
    """End-to-end guard: if ``_clean_value`` regresses, the RPC encoder
    will again raise ``TypeError: Cannot encode object of type int64``
    and the whole import flow breaks. Pin the round-trip so the next
    drop is caught here, not in production rpc.log."""

    def test_encode_row_with_cleaned_int64_column(self):
        row = {'s_no': _clean_value(np.int64(1)), 'mark_text': 'X'}
        out = rpc_types.encode(row)
        assert out == {'s_no': 1, 'mark_text': 'X'}

    def test_encode_rows_list_matching_read_file_output(self):
        """Shape matches ``excel_importer.read_file`` output
        (list[dict]) — the exact payload that surfaced the 2026-04-23
        bug when left un-cleaned."""
        rows = [
            {
                's_no': _clean_value(np.int64(i)),
                'mark_text': f'Mark {i}',
                'cost': _clean_value(np.float64(100.0 + i)),
            }
            for i in range(1, 4)
        ]
        out = rpc_types.encode(rows)
        assert out == [
            {'s_no': 1, 'mark_text': 'Mark 1', 'cost': 101},
            {'s_no': 2, 'mark_text': 'Mark 2', 'cost': 102},
            {'s_no': 3, 'mark_text': 'Mark 3', 'cost': 103},
        ]

    def test_raw_int64_without_cleaning_fails_encoder(self):
        """Sanity check that the bug is real — raw numpy scalars still
        fail the encoder. This test documents WHY ``_clean_value`` must
        normalise before the row crosses the RPC boundary; if this test
        ever starts passing (i.e. the encoder gains numpy support),
        revisit whether the source-side cleanup is still necessary."""
        with pytest.raises(TypeError, match='int64'):
            rpc_types.encode({'s_no': np.int64(1)})
