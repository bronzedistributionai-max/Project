"""Hypothesis property tests for ``DiagnosticIdGenerator``.

Per Phase 3 §6.1 acceptance + D-21.
"""

from __future__ import annotations

import re

from hypothesis import given, settings
from hypothesis import strategies as st

from logging_diagnostics.correlation import (
    DIAGNOSTIC_ID_PREFIX,
    generate_diagnostic_id,
)

_DIAG_PATTERN = re.compile(r'^diag-[a-f0-9]{32}$')


@given(n=st.integers(min_value=1, max_value=100))
@settings(max_examples=20)  # bounded
def test_generate_n_diagnostic_ids_all_match_pattern(n: int) -> None:
    ids = [generate_diagnostic_id() for _ in range(n)]
    for diag in ids:
        assert _DIAG_PATTERN.match(diag), f'unexpected: {diag}'


@given(n=st.integers(min_value=2, max_value=200))
@settings(max_examples=20)
def test_generate_n_diagnostic_ids_unique(n: int) -> None:
    ids = {generate_diagnostic_id() for _ in range(n)}
    assert len(ids) == n


def test_diagnostic_id_prefix_constant() -> None:
    assert DIAGNOSTIC_ID_PREFIX == 'diag-'
