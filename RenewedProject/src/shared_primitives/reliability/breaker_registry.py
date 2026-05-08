"""``BreakerRegistry`` — closed-list of named circuit breakers.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §14.3`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §17.2-§17.3`.

Adding a new breaker name requires architecture amendment + Configuration
tunable. Phase 1 registers the 4 first-impl breakers (cycle.notification +
comm.rpc_default + comm.changes_poll + comm.upload_staging + comm.events_sse).

``database.connection`` and ``external_reporter.send`` are deferred to layer
amendments per Blueprint §17.3.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from shared_primitives.contracts.errors import CrossCuttingError
from shared_primitives.reliability.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerSettings,
    CircuitBreakerSnapshot,
)

if TYPE_CHECKING:
    from shared_primitives.events.event_publisher import EventPublisher


class BreakerNotRegisteredError(CrossCuttingError):
    """Raised when ``BreakerRegistry.get`` looks up a name not registered."""


class DuplicateBreakerNameError(CrossCuttingError):
    """Raised when a duplicate breaker name is registered."""


# First-impl named breakers (per Blueprint §17.3).
DEFAULT_BREAKER_NAMES: tuple[str, ...] = (
    'cycle.notification',
    'comm.rpc_default',
    'comm.changes_poll',
    'comm.upload_staging',
    'comm.events_sse',
)


# Per-breaker default settings. These are conservative starting points;
# Configuration tunable updates will refine in production.
_DEFAULT_BREAKER_SETTINGS: dict[str, CircuitBreakerSettings] = {
    name: CircuitBreakerSettings() for name in DEFAULT_BREAKER_NAMES
}


class BreakerRegistry:
    """Closed-list registry of circuit breakers.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §17.2``.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._breakers: dict[str, CircuitBreaker] = {}

    def register(self, breaker: CircuitBreaker) -> None:
        """Register a pre-constructed ``CircuitBreaker``.

        Raises:
            DuplicateBreakerNameError: ``breaker.name`` already registered.
        """
        with self._lock:
            if breaker.name in self._breakers:
                raise DuplicateBreakerNameError(f'breaker {breaker.name!r} already registered')
            self._breakers[breaker.name] = breaker

    def register_named(
        self,
        name: str,
        settings: CircuitBreakerSettings | None = None,
        event_publisher: EventPublisher | None = None,
    ) -> CircuitBreaker:
        """Construct + register a CircuitBreaker by ``name``.

        Convenience wrapper for the common case where Lifecycle composition
        constructs each named breaker with the registry-provided defaults.

        Raises:
            DuplicateBreakerNameError: ``name`` already registered.
        """
        effective_settings = (
            settings
            if settings is not None
            else _DEFAULT_BREAKER_SETTINGS.get(name, CircuitBreakerSettings())
        )
        breaker = CircuitBreaker(
            name=name,
            settings=effective_settings,
            event_publisher=event_publisher,
        )
        self.register(breaker)
        return breaker

    def get(self, name: str) -> CircuitBreaker:
        """Look up a breaker by ``name``.

        Raises:
            BreakerNotRegisteredError: ``name`` not registered.
        """
        with self._lock:
            if name not in self._breakers:
                raise BreakerNotRegisteredError(f'breaker {name!r} not registered')
            return self._breakers[name]

    def has(self, name: str) -> bool:
        with self._lock:
            return name in self._breakers

    def all(self) -> tuple[CircuitBreaker, ...]:
        """Return the registered breakers (snapshot tuple)."""
        with self._lock:
            return tuple(self._breakers.values())

    def snapshot(self) -> tuple[CircuitBreakerSnapshot, ...]:
        """Return a consistent snapshot of all registered breakers."""
        with self._lock:
            return tuple(b.snapshot() for b in self._breakers.values())

    def names(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._breakers.keys())
