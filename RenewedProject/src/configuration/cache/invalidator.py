"""``CacheInvalidator`` — per-key in-process subscriptions for cache flush.

Per Configuration Architecture §16.5 + Blueprint §16.5.

The invalidator wraps ``PostWriteHook`` to expose a per-key subscription
API. Configuration's typed-view caches register here per key; on write,
the corresponding cache entry is flushed.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from configuration.cache.post_write_hook import (
    PostWriteHook,
    WriteEvent,
)

_LOGGER = logging.getLogger('configuration.cache.invalidator')

# Per-key cache flush callable signature.
CacheFlushCallback = Callable[[WriteEvent], None]


class CacheInvalidator:
    """Per-key in-process cache invalidation dispatcher.

    Source: Configuration Architecture §16.5 + Blueprint §16.5.
    """

    def __init__(self, post_write_hook: PostWriteHook) -> None:
        self._post_write_hook = post_write_hook
        self._lock = threading.RLock()
        # key → list of callbacks
        self._by_key: dict[str, list[CacheFlushCallback]] = {}
        # Wire this invalidator as a single subscriber to the post-write hook.
        # We dispatch per-key to registered callbacks.
        self._post_write_hook.subscribe(self._dispatch)

    def subscribe(self, key: str, flush_callback: CacheFlushCallback) -> Callable[[], None]:
        """Register a per-key cache flush callback.

        Args:
            key: Setting key (closed-list per ``SettingsDefinitionRegistry``).
            flush_callback: Callable invoked synchronously after a write
                to ``key``.

        Returns:
            Idempotent zero-arg unsubscribe function.
        """
        with self._lock:
            self._by_key.setdefault(key, []).append(flush_callback)

        def _unsubscribe() -> None:
            with self._lock:
                callbacks = self._by_key.get(key)
                if callbacks is None:
                    return
                try:
                    callbacks.remove(flush_callback)
                except ValueError:
                    return
                if not callbacks:
                    del self._by_key[key]

        return _unsubscribe

    def _dispatch(self, event: WriteEvent) -> None:
        """Invoke per-key callbacks for ``event.key``."""
        with self._lock:
            callbacks = list(self._by_key.get(event.key, ()))
        for cb in callbacks:
            try:
                cb(event)
            except Exception:
                _LOGGER.exception('cache invalidator callback failed for key=%s', event.key)

    def has_subscribers(self, key: str) -> bool:
        """Return True iff any callback is registered for ``key``."""
        with self._lock:
            return key in self._by_key and bool(self._by_key[key])

    def total_subscriptions(self) -> int:
        """Return the total subscription count (diagnostic)."""
        with self._lock:
            return sum(len(cbs) for cbs in self._by_key.values())
