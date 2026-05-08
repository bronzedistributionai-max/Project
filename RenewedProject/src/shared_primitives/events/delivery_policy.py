"""``DeliveryPolicy`` enum.

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §9`:
The InProcessEventBus dispatches events according to the subscription's
declared delivery policy.
"""

from __future__ import annotations

from enum import StrEnum


class DeliveryPolicy(StrEnum):
    """How a subscriber wants to be invoked when an event is dispatched.

    Values:
        SYNC_LOCAL: Invoke synchronously on the publisher's thread, inline
            during ``EventBus.publish(...)``. Fast; suitable for non-UI subscribers
            that don't need main-thread guarantees and tolerate publisher-thread
            execution.
        MAIN_THREAD: Marshal onto the main / UI thread via
            ``MainThreadDispatcher.invoke_on_main_thread``. Used by UI subscribers
            (preserves F-001 / F-003 invariants).
        BACKGROUND: Push onto a background-thread queue and dispatch from a
            worker. Used for slow subscribers that must not block the publisher.
            (First-impl note: Phase 1 implements ``BACKGROUND`` only as a Protocol
            position; concrete background-queue dispatch is wired by Lifecycle
            Phase 4 once a background pool exists.)

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §9``.
    """

    SYNC_LOCAL = 'sync_local'
    MAIN_THREAD = 'main_thread'
    BACKGROUND = 'background'
