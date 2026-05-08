"""Progress event + reporter Protocol (Phase 6 Step 4).

Per Services & Jobs Implementation Blueprint §28 Step 4 + Architecture §5.

``ProgressEvent`` is the boundary type emitted by Application Services that
process long-running work (e.g. import pipeline). The UI layer (Phase 10)
ships a concrete ``ProgressReporter`` adapter that surfaces events in a
Qt model. Tests use a no-op reporter or a list-collecting fake.

The reporter is a Protocol so services can be tested without UI; mocking is
just constructing a fake that conforms to the Protocol.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from datetime import datetime
from typing import Any, Protocol, runtime_checkable


@_dc(frozen=True, slots=True)
class ProgressEvent:
    """Frozen progress event emitted by long-running operations.

    Attributes:
        operation_id: Stable identifier for the operation (e.g.
            ``'import.run.<uuid>'``).
        phase: Stable phase name within the operation (e.g.
            ``'parsing'`` / ``'validating'`` / ``'persisting'``).
        completed_units: Units completed so far.
        total_units: Total units expected (``None`` for indeterminate).
        message: Optional human-readable status message.
        emitted_at: Timestamp of emission.
        details: Optional structured payload (no secrets).
    """

    operation_id: str
    phase: str
    completed_units: int
    total_units: int | None
    message: str | None
    emitted_at: datetime
    details: dict[str, Any] = _dc_field(default_factory=dict)

    @property
    def fraction_complete(self) -> float | None:
        """Completion fraction in ``[0.0, 1.0]``, or ``None`` if indeterminate."""
        if self.total_units is None or self.total_units <= 0:
            return None
        return min(1.0, max(0.0, self.completed_units / self.total_units))


@runtime_checkable
class ProgressReporter(Protocol):
    """Surface used by Application Services to publish progress.

    Per Architecture §5. Phase 10 (UI) ships the concrete adapter.

    Implementations:

    - Are non-blocking from the publisher's perspective (the reporter may
      buffer / queue / drop events at high frequencies).
    - Are thread-safe (the publisher may be a worker thread; the consumer
      typically lives on the UI thread).
    - Honor the ``operation_id`` so multiple concurrent operations don't
      mix events.
    """

    def report(self, event: ProgressEvent) -> None: ...


__all__ = [
    'ProgressEvent',
    'ProgressReporter',
]
