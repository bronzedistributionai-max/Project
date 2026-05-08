"""Re-export of the BL ``ClockProvider`` Protocol.

Per Services & Jobs Implementation Blueprint §28 Step 2 +
BL Blueprint §16.

Services consume ``ClockProvider`` via injection (constructor parameter)
to honor the BL invariant that ``date.today()`` / ``datetime.now()`` /
``time.time()`` are forbidden in domain code. The re-export is purely
for ergonomic clarity — services type-hint ``ClockProvider`` without
importing across layer boundaries inline.
"""

from __future__ import annotations

from business_logic.contracts.clock import ClockProvider

__all__ = ['ClockProvider']
