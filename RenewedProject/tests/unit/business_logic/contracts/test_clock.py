"""Tests for ``business_logic.clock`` (Step 3 — ClockProvider Protocol).

Per Phase 5 Implementation Blueprint §22.1 step 3 + §16 + Phase 5 D-04.

Coverage targets (per Blueprint §16.7 + §16.8):
- ``ClockProvider`` Protocol is ``@runtime_checkable``.
- ``FrozenClockProvider`` satisfies the Protocol.
- ``today`` returns the anchor date.
- ``now_utc`` is timezone-aware (``tzinfo == UTC``).
- ``now_local`` is naive (``tzinfo is None``).
- Determinism: two calls return identical values.
- Frozen + slots invariants.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, date

import pytest

from business_logic.contracts.clock import ClockProvider, FrozenClockProvider


class TestClockProviderProtocol:
    def test_frozen_clock_provider_satisfies_protocol(self) -> None:
        clock = FrozenClockProvider(date(2026, 4, 15))
        assert isinstance(clock, ClockProvider)


class TestFrozenClockProvider:
    def test_today_returns_anchor_date(self) -> None:
        anchor = date(2026, 4, 15)
        clock = FrozenClockProvider(anchor)
        assert clock.today() == anchor

    def test_now_utc_is_timezone_aware_utc(self) -> None:
        clock = FrozenClockProvider(date(2026, 4, 15))
        result = clock.now_utc()
        assert result.tzinfo == UTC
        assert result.year == 2026
        assert result.month == 4
        assert result.day == 15

    def test_now_local_is_naive(self) -> None:
        clock = FrozenClockProvider(date(2026, 4, 15))
        result = clock.now_local()
        assert result.tzinfo is None
        assert result.year == 2026
        assert result.month == 4
        assert result.day == 15

    def test_deterministic_across_calls(self) -> None:
        clock = FrozenClockProvider(date(2026, 4, 15))
        a_today = clock.today()
        b_today = clock.today()
        a_utc = clock.now_utc()
        b_utc = clock.now_utc()
        assert a_today == b_today
        assert a_utc == b_utc

    def test_independent_clocks_have_independent_state(self) -> None:
        c1 = FrozenClockProvider(date(2026, 4, 15))
        c2 = FrozenClockProvider(date(2027, 1, 1))
        assert c1.today() != c2.today()

    def test_frozen_disallows_mutation(self) -> None:
        clock = FrozenClockProvider(date(2026, 4, 15))
        with pytest.raises(FrozenInstanceError):
            clock.anchor_date = date(2027, 1, 1)  # type: ignore[misc]

    def test_slots_present(self) -> None:
        assert hasattr(FrozenClockProvider, '__slots__')


class TestNoSystemClockInBL:
    """Per Blueprint §16.5 — BL must NOT call ``date.today()`` /
    ``datetime.now()`` / ``time.time()``.

    This is a static-discipline test: we inspect the BL package source
    files for forbidden patterns. The implementation (CI grep) will be
    promoted to ERROR-mode in Phase 9; here we run it as a unit-test-time
    check so contributors get instant feedback if they regress.
    """

    @pytest.mark.parametrize(
        'forbidden',
        [
            'date.today(',
            'datetime.now(',
            'datetime.utcnow(',  # also forbidden — deprecated AND naive
            'time.time(',
            'time.monotonic(',
        ],
    )
    def test_no_direct_clock_calls_in_business_logic_package(self, forbidden: str) -> None:
        """Static-discipline scan walks the entire ``src/business_logic``
        tree (sub-packages included) per Phase 5 D-11 layout.
        """
        from pathlib import Path

        project_root = Path(__file__).resolve().parents[4]
        bl_root = project_root / 'src' / 'business_logic'
        offenders: list[str] = []
        for py in bl_root.rglob('*.py'):
            text = py.read_text(encoding='utf-8')
            # Strip the module's own docstring + comments to avoid false positives
            # in the "this is forbidden" doc-strings of clock.py itself. We use
            # a simple line-by-line check: skip any line that is wholly inside
            # a triple-quoted block OR begins with a comment marker.
            in_doc = False
            for line_no, line in enumerate(text.splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith('"""') or stripped.startswith("'''"):
                    # Toggle if the line is just the triple-quote (open/close).
                    quote = stripped[:3]
                    rest = stripped[3:]
                    if quote in rest:
                        # opens and closes on same line → skip this line for body
                        # but treat as not entering doc-block.
                        continue
                    in_doc = not in_doc
                    continue
                if in_doc or stripped.startswith('#'):
                    continue
                if forbidden in line:
                    offenders.append(f'{py.relative_to(bl_root)}:{line_no}: {line.strip()}')
        assert not offenders, (
            f'BL must NOT call {forbidden!r} (per Blueprint §16.5).\n'
            'Offenders:\n  ' + '\n  '.join(offenders)
        )
