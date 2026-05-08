"""``SinkRegistry`` — composes multiple sinks with thread-safe dispatch.

Per Logging Blueprint §6.

The registry is owned by ``LoggingBootstrap``; the ``StructuredLogger``
references the registry and dispatches each emitted record to all
attached sinks. On per-sink errors, the registry suppresses + counts
the failure (surfaced via ``failure_counts`` snapshot) so a single bad
sink does not block other sinks.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable

from logging_diagnostics.errors import SinkWriteError
from logging_diagnostics.records.log_record import LogRecord
from logging_diagnostics.sinks.sink_protocol import Sink


class SinkRegistry:
    """Composite of one or more sinks; dispatches every record to each."""

    def __init__(self, sinks: Iterable[Sink] = ()) -> None:
        self._lock = threading.RLock()
        self._sinks: list[Sink] = list(sinks)
        self._failure_counts: dict[str, int] = {}

    def attach(self, sink: Sink) -> None:
        """Register an additional sink."""
        with self._lock:
            self._sinks.append(sink)

    def detach(self, sink: Sink) -> None:
        """Remove a sink (best-effort — silent if not registered)."""
        with self._lock:
            try:
                self._sinks.remove(sink)
            except ValueError:
                pass

    def names(self) -> list[str]:
        """Stable-ordered list of attached sink names."""
        with self._lock:
            return [s.name for s in self._sinks]

    def write_all(self, record: LogRecord) -> None:
        """Dispatch a record to every attached sink.

        Per-sink errors are caught and counted; ``write_all`` never raises.
        """
        with self._lock:
            for sink in self._sinks:
                try:
                    sink.write(record)
                except SinkWriteError:
                    self._failure_counts[sink.name] = self._failure_counts.get(sink.name, 0) + 1
                except Exception:
                    self._failure_counts[sink.name] = self._failure_counts.get(sink.name, 0) + 1

    def flush_all(self) -> None:
        with self._lock:
            for sink in self._sinks:
                try:
                    sink.flush()
                except Exception:
                    self._failure_counts[sink.name] = self._failure_counts.get(sink.name, 0) + 1

    def close_all(self) -> None:
        with self._lock:
            for sink in self._sinks:
                try:
                    sink.close()
                except Exception:
                    pass
            self._sinks.clear()

    def failure_counts(self) -> dict[str, int]:
        """Snapshot mapping sink-name → cumulative write failures."""
        with self._lock:
            return dict(self._failure_counts)


__all__ = ['SinkRegistry']
