"""``CycleContext`` — per-cycle dispatch context (Phase 6 Step 11).

Per Services & Jobs Implementation Blueprint §10 + Architecture §6.6
(NotificationCycleService).

A ``CycleContext`` is constructed once per notification cycle and threaded
through ``decide_notification`` calls (BL Blueprint §9.7 5-step
evaluation order). It carries the per-cycle state that BL needs:

- ``current_date``: today's date (for deadline math).
- ``added_ids``: case ids already added in THIS cycle (for same-cycle
  dedup — F-025 Phase 5 D-05 boundary).
- ``cycle_id``: stable identifier for the cycle (used for correlating
  events + diagnostics).
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from datetime import date


@_dc(frozen=False, slots=True)
class CycleContext:
    """Mutable per-cycle context (intentionally mutable so the cycle can
    accumulate ``added_ids`` as it iterates).

    Attributes:
        current_date: Cycle date (BL classification anchor).
        cycle_id: Stable cycle identifier for events + diagnostics.
        scope: Owning scope.
        added_ids: Set of case ids notified in THIS cycle (mutated as the
            cycle iterates — same-cycle idempotency per F-025).
    """

    current_date: date
    cycle_id: str
    scope: str
    added_ids: set[int] = _dc_field(default_factory=set)


__all__ = [
    'CycleContext',
]
