"""``ClockProvider`` Protocol — current-date / current-time injection boundary.

Per BL Implementation Blueprint §16 (lines 1737-1789) + Phase 5 D-04.

CRITICAL design rules (per Blueprint §3.5 + §16.5):

- BL functions accept ``current_date: date`` as a parameter — they NEVER
  call ``date.today()`` / ``datetime.now()`` / ``time.time()`` directly.
- ``ClockProvider`` is a Protocol defined here in BL. Concrete
  implementations live in:
  - **Phase 9 (Lifecycle)**: real production clock that delegates to
    ``datetime.now(UTC)`` / ``datetime.now()``.
  - **Tests**: the ``FrozenClockProvider`` helper in this module is
    a pure ``@dataclass(frozen=True, slots=True)`` test fixture
    satisfying the Protocol — usable from BL tests + any downstream
    layer's tests that need deterministic time injection.
- Application Service obtains the concrete implementation via injection
  at boot, calls ``clock.today()``, and threads the result into BL
  function calls.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol, runtime_checkable


@runtime_checkable
class ClockProvider(Protocol):
    """Time-injection Protocol consumed by Application Services.

    Per Blueprint §16.1.

    The three methods cover the full BL + Application Service surface:

    - ``today()`` returns the local-date the Application Service threads
      into BL function calls (e.g. ``classify(current_date=clock.today(), ...)``).
    - ``now_utc()`` returns timezone-aware UTC ``datetime`` for audit row
      timestamps (Database / Application Service use; BL itself never
      constructs ``datetime`` values).
    - ``now_local()`` returns naive local ``datetime`` for display use
      (UI consumes via Application Service).
    """

    def today(self) -> date:
        """Return today's local-date."""
        ...

    def now_utc(self) -> datetime:
        """Return current UTC ``datetime`` (timezone-aware)."""
        ...

    def now_local(self) -> datetime:
        """Return current local ``datetime`` (naive)."""
        ...


@dataclass(frozen=True, slots=True)
class FrozenClockProvider:
    """Deterministic ``ClockProvider`` for tests.

    Per Blueprint §16.4 + §16.7.

    Construct with ``FrozenClockProvider(date(2026, 4, 15))`` to fix
    "today" to a known value. ``now_utc`` and ``now_local`` derive from
    the same anchor (midnight UTC for ``now_utc`` and midnight local
    for ``now_local``) — sufficient for BL acceptance tests where the
    only thing that matters is determinism.

    This dataclass is **pure** — same construction → same outputs across
    every method call. Satisfies ``ClockProvider`` Protocol structurally.
    """

    anchor_date: date

    def today(self) -> date:
        return self.anchor_date

    def now_utc(self) -> datetime:
        return datetime(
            self.anchor_date.year,
            self.anchor_date.month,
            self.anchor_date.day,
            0,
            0,
            0,
            tzinfo=UTC,
        )

    def now_local(self) -> datetime:
        return datetime(
            self.anchor_date.year,
            self.anchor_date.month,
            self.anchor_date.day,
            0,
            0,
            0,
        )


__all__ = ['ClockProvider', 'FrozenClockProvider']
