"""``EventSubscriberRegistry`` — composes Logging-owned subscribers + attaches.

Per Phase 3 D-08 (Phase 3 ships subscribers; Phase 9 wires) + Phase 1
EventSubscriber Protocol.

Lifecycle:
1. Logging composition (Phase 9) constructs each concrete subscriber
   (``AuditFailureSubscriber`` etc.) with its required dependencies
   (logger / metric registry / etc.).
2. Construction adds them to ``EventSubscriberRegistry``.
3. ``EventSubscriberRegistry.attach(event_subscriber)`` invokes the
   Phase-1 ``EventSubscriber.subscribe(...)`` for each Logging-owned
   subscriber.
4. ``release_all()`` releases every subscription at shutdown.

The registry holds STRONG references to subscribers (Phase 3 D-22):
Logging owns subscriber lifetime; WeakSet would let them be GC'd
prematurely.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from logging_diagnostics.errors import SubscriberRegistryError
from shared_primitives.events import (
    EventEnvelope,
    EventSubscriber,
    Subscription,
)

#: Subscriber callable type — accepts an EventEnvelope, returns None.
LoggingSubscriberFn = Callable[[EventEnvelope], None]


@dataclass(frozen=True, slots=True)
class LoggingSubscriberSpec:
    """Spec for a Logging-owned subscriber registration."""

    name: str
    event_names: tuple[str, ...]
    handler: LoggingSubscriberFn
    owner: object


@dataclass(slots=True)
class EventSubscriberRegistry:
    """Composes Logging-owned subscribers + attaches via injected EventSubscriber."""

    _subscribers: list[LoggingSubscriberSpec] = field(default_factory=list)
    _subscriptions: list[Subscription] = field(default_factory=list)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _attached: bool = False

    def add(self, spec: LoggingSubscriberSpec) -> None:
        """Register a subscriber spec (before attach)."""
        with self._lock:
            if self._attached:
                raise SubscriberRegistryError(
                    'cannot add subscriber after attach() — register before Phase 9 wiring'
                )
            self._subscribers.append(spec)

    def attach(self, event_subscriber: EventSubscriber) -> None:
        """Attach all registered subscribers to the EventBus.

        Args:
            event_subscriber: The Phase-1 ``EventSubscriber`` (typically
                the same ``InProcessEventBus`` that producers publish to).

        Raises:
            SubscriberRegistryError: ``attach`` invoked twice.
        """
        with self._lock:
            if self._attached:
                raise SubscriberRegistryError('attach() already invoked')
            for spec in self._subscribers:
                subscription = event_subscriber.subscribe(
                    spec.event_names,
                    spec.handler,
                    spec.owner,
                )
                self._subscriptions.append(subscription)
            self._attached = True

    def release_all(self) -> None:
        """Release every subscription (called by Lifecycle shutdown)."""
        with self._lock:
            for sub in self._subscriptions:
                try:
                    sub.release()
                except Exception:
                    pass
            self._subscriptions.clear()
            self._attached = False

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    @property
    def attached(self) -> bool:
        with self._lock:
            return self._attached


__all__ = [
    'EventSubscriberRegistry',
    'LoggingSubscriberFn',
    'LoggingSubscriberSpec',
]
