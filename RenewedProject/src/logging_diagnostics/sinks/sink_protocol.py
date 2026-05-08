"""``Sink`` Protocol — pluggable destination for ``LogRecord``s.

Per Logging Blueprint §6 + Architecture §6.

The Logging core composes one or more Sinks via ``SinkRegistry`` and
dispatches every emitted record to all enabled sinks. Sinks are
synchronous (in the calling thread) — no internal queueing — to keep
ordering deterministic and to surface backpressure to the caller.

Phase 3 ships only ``JsonlFileSink``. Future sinks (e.g.
``StderrSink``, ``QueueSink`` for cross-process bridging) implement
this Protocol.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from logging_diagnostics.records.log_record import LogRecord


@runtime_checkable
class Sink(Protocol):
    """Pluggable record destination."""

    @property
    def name(self) -> str:
        """Stable identifier (e.g. ``'jsonl_file'`` / ``'stderr'``)."""
        ...

    def write(self, record: LogRecord) -> None:
        """Write a single ``LogRecord`` to the destination.

        MUST NOT raise on transient I/O errors — sinks log a fallback
        marker (LOG-01 cooldown) and skip. Permanent errors (programmer
        bugs) raise ``SinkWriteError``.
        """
        ...

    def flush(self) -> None:
        """Force any buffered records to durable storage.

        Called at process shutdown or on explicit ``LoggingBootstrap.stop``.
        """
        ...

    def close(self) -> None:
        """Release the underlying resource (file handle, socket, etc.).

        Idempotent — calling ``close`` twice is a no-op.
        """
        ...


__all__ = ['Sink']
