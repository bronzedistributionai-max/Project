"""``CollectorRegistry`` — composes diagnostic collectors with thread-safe access.

Per Logging Blueprint §12.

Lifecycle composition root (Phase 9) constructs the registry, attaches
collectors from each phase, and passes the registry to the
``DiagnosticBundleBuilder``.
"""

from __future__ import annotations

import threading

from logging_diagnostics.diagnostics.collector_protocol import (
    CollectorResult,
    DiagnosticCollector,
)
from logging_diagnostics.errors import DiagnosticCollectorError


class CollectorRegistry:
    """Composite of diagnostic collectors keyed by stable name."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._collectors: dict[str, DiagnosticCollector] = {}

    def register(self, collector: DiagnosticCollector) -> None:
        with self._lock:
            if collector.name in self._collectors:
                raise DiagnosticCollectorError(f'collector {collector.name!r} already registered')
            self._collectors[collector.name] = collector

    def deregister(self, name: str) -> None:
        with self._lock:
            self._collectors.pop(name, None)

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._collectors.keys())

    def collect_all(self) -> list[CollectorResult]:
        """Invoke every collector + return ordered results (sorted by name).

        Per-collector exceptions are caught and returned as
        ``CollectorResult(ok=False, error=...)`` — never propagated.
        """
        with self._lock:
            collectors = sorted(self._collectors.values(), key=lambda c: c.name)
        results: list[CollectorResult] = []
        for collector in collectors:
            try:
                results.append(collector.collect())
            except Exception as exc:
                results.append(
                    CollectorResult(
                        name=collector.name,
                        ok=False,
                        error=f'{type(exc).__name__}: {exc}',
                    )
                )
        return results


__all__ = ['CollectorRegistry']
