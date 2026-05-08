"""Tests for ``logging_diagnostics.markers``."""

from __future__ import annotations

import re

from logging_diagnostics.errors import UnknownMarkerError
from logging_diagnostics.markers import (
    FIRST_IMPL_MARKERS,
    MarkerEntry,
    MarkerRegistry,
    Markers,
)


class TestMarkers:
    def test_first_impl_count(self) -> None:
        # Phase 3 D-12: ~30 first-impl entries (we shipped 45).
        assert len(FIRST_IMPL_MARKERS) >= 30

    def test_all_codes_match_log_pattern(self) -> None:
        pattern = re.compile(r'^LOG-\d{2}$')
        for entry in FIRST_IMPL_MARKERS:
            assert pattern.match(entry.code), f'bad code: {entry.code}'

    def test_codes_are_unique(self) -> None:
        codes = [e.code for e in FIRST_IMPL_MARKERS]
        assert len(codes) == len(set(codes))

    def test_class_attributes_match_table(self) -> None:
        # Markers.LOG_xx values appear in the table.
        for entry in FIRST_IMPL_MARKERS:
            attr_name = f'LOG_{entry.code.split("-")[1]}'
            assert getattr(Markers, attr_name) == entry.code


class TestMarkerRegistry:
    def test_get_known_code(self) -> None:
        reg = MarkerRegistry()
        entry = reg.get('LOG-01')
        assert isinstance(entry, MarkerEntry)
        assert entry.owner == 'sinks.rotating_file_policy'

    def test_unknown_code_raises(self) -> None:
        reg = MarkerRegistry()
        try:
            reg.get('LOG-99999')
        except UnknownMarkerError:
            pass
        else:
            raise AssertionError('expected UnknownMarkerError')

    def test_codes_sorted(self) -> None:
        reg = MarkerRegistry()
        codes = reg.codes()
        assert codes == sorted(codes)

    def test_len_matches_table(self) -> None:
        reg = MarkerRegistry()
        assert len(reg) == len(FIRST_IMPL_MARKERS)
