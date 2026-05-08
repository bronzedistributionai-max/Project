"""Lifecycle Protocols (``start()`` / ``stop()``).

Per `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 6)
+ Lifecycle layer's future architecture §8.5 (composition root invokes
``start()/stop()`` on Eventing + Reliability at Phase 4 boot order).

These Protocols are CONSUMED by Lifecycle. Implementations live inside the
Cross-Cutting primitives themselves (e.g. ``InProcessEventBus.start()``,
``BreakerRegistry.start()``).

Reverse-order shutdown is enforced by Lifecycle (not by these Protocols).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Startable(Protocol):
    """Protocol for primitives that need explicit start-up.

    Lifecycle Phase 4 invokes ``start()`` on every registered Startable in
    declared order. Idempotency: ``start()`` MUST raise ``PrimitiveAlreadyStartedError``
    if called twice — Lifecycle never calls it twice but a defensive raise
    surfaces composition bugs.
    """

    def start(self) -> None:
        """Start the primitive. Idempotency: raise on double-start.

        Side effects allowed: spawn internal threads, allocate buffers,
        wire subscriptions. Must NOT block longer than Lifecycle Phase 4
        budget (typically a few seconds).
        """
        ...


@runtime_checkable
class Stoppable(Protocol):
    """Protocol for primitives that need explicit shutdown.

    Lifecycle invokes ``stop()`` in reverse-order during graceful shutdown.
    Idempotency: ``stop()`` MUST be safe to call repeatedly (no-op after
    first call).
    """

    def stop(self) -> None:
        """Stop the primitive. Idempotent.

        Side effects allowed: drain in-flight work, release resources,
        flush buffers. Must respect a timeout budget defined per primitive.
        """
        ...


@runtime_checkable
class LifecycleAware(Startable, Stoppable, Protocol):
    """Convenience Protocol combining ``Startable`` + ``Stoppable``.

    Most Cross-Cutting primitives implement both (``InProcessEventBus``,
    ``BreakerRegistry``, ``RetryExecutor``).
    """
