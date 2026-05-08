"""``PostWriteHook`` — synchronous post-commit notification dispatcher.

Per Configuration Architecture §16.4 + Blueprint §16.4-§16.5.

CRITICAL: Hook fires SYNCHRONOUSLY after commit, BEFORE write returns.
Cache invalidated synchronously — no async event delay. (Cross-process
event delivery via Phase 1 ``EventPublisher`` is the SECONDARY channel
per Architecture §16.4-§16.5; not BLOCKING the synchronous in-process path.)
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from configuration.registry.ownership import Ownership

_LOGGER = logging.getLogger('configuration.cache.post_write_hook')


@dataclass(frozen=True, slots=True)
class WriteEvent:
    """Diagnostic record passed to subscribers when a setting is written.

    Attributes:
        key: The setting key that was written.
        ownership: Storage backend that handled the write
            (``LOCAL`` / ``SHARED`` / ``SECRET``).
        new_generation: Updated counter value.
    """

    key: str
    ownership: Ownership
    new_generation: int


# Subscriber callable signature.
PostWriteSubscriber = Callable[[WriteEvent], None]


class PostWriteHook:
    """Synchronous post-write hook dispatcher.

    Source: Configuration Architecture §16.4.

    Subscribers are invoked synchronously after a successful write (under
    no lock — failures isolated per subscriber). One subscriber raising
    does NOT block the others (per Cross-Cutting §8.8 failure isolation
    pattern, applied locally).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: list[PostWriteSubscriber] = []

    def subscribe(self, subscriber: PostWriteSubscriber) -> Callable[[], None]:
        """Register a subscriber. Returns an unsubscribe callable.

        Args:
            subscriber: Callable accepting ``WriteEvent``.

        Returns:
            Idempotent zero-arg unsubscribe function.
        """
        with self._lock:
            self._subscribers.append(subscriber)

        def _unsubscribe() -> None:
            with self._lock:
                try:
                    self._subscribers.remove(subscriber)
                except ValueError:
                    pass

        return _unsubscribe

    def fire(self, event: WriteEvent) -> None:
        """Invoke all subscribers synchronously with ``event``.

        Failure isolation: one subscriber raising does NOT prevent the
        others from being invoked.
        """
        # Snapshot under lock; invoke OUTSIDE lock to allow re-entry +
        # avoid holding lock during user code.
        with self._lock:
            snapshot = list(self._subscribers)
        for subscriber in snapshot:
            try:
                subscriber(event)
            except Exception:
                _LOGGER.exception('post_write_hook subscriber failed for key=%s', event.key)

    def subscriber_count(self) -> int:
        """Return current subscriber count (diagnostic)."""
        with self._lock:
            return len(self._subscribers)
