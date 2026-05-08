"""``LoggerFactory`` — mints scope-bound StructuredLoggers.

Per Logging Blueprint §7. Constructed by Lifecycle composition root with
the shared redactor + sink registry + (optional) resolvers; mints one
``StructuredLogger`` per scope (cached by scope name for reuse).
"""

from __future__ import annotations

import threading

from logging_diagnostics.loggers.structured import (
    ActorResolver,
    CorrelationResolver,
    StructuredLogger,
)
from logging_diagnostics.redaction.redactor import Redactor
from logging_diagnostics.sinks.sink_registry import SinkRegistry


class LoggerFactory:
    """Mint + cache ``StructuredLogger`` instances by scope name."""

    def __init__(
        self,
        redactor: Redactor,
        sink_registry: SinkRegistry,
        *,
        correlation_resolver: CorrelationResolver | None = None,
        actor_resolver: ActorResolver | None = None,
        default_stage: str | None = None,
    ) -> None:
        self._redactor = redactor
        self._sinks = sink_registry
        self._correlation_resolver = correlation_resolver
        self._actor_resolver = actor_resolver
        self._default_stage = default_stage
        self._lock = threading.RLock()
        self._cache: dict[str, StructuredLogger] = {}

    def get(
        self,
        scope: str,
        *,
        stage: str | None = None,
    ) -> StructuredLogger:
        """Return the cached logger for ``scope`` (mints if missing)."""
        cache_key = f'{scope}|{stage or self._default_stage or ""}'
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached
            logger = StructuredLogger(
                scope=scope,
                redactor=self._redactor,
                sink_registry=self._sinks,
                correlation_resolver=self._correlation_resolver,
                actor_resolver=self._actor_resolver,
                stage=stage or self._default_stage,
            )
            self._cache[cache_key] = logger
            return logger

    def clear_cache(self) -> None:
        """Invalidate the cache (used by tests)."""
        with self._lock:
            self._cache.clear()


__all__ = ['LoggerFactory']
