"""``ExternalReporter`` Protocol — pluggable error-reporting backend.

Per Logging Blueprint §16 + F16 baseline (sentry-sdk 2.0+ as canonical
implementation).

The Protocol decouples the Logging core from any specific external
reporter (Sentry / Glitchtip / OpenTelemetry / etc). Phase 3 ships the
``SentryAdapter`` concrete; future swap-in implementations conform to
this contract.
"""

from __future__ import annotations

from types import TracebackType
from typing import Protocol, runtime_checkable


@runtime_checkable
class ExternalReporter(Protocol):
    """External error-reporting backend Protocol."""

    @property
    def name(self) -> str:
        """Stable identifier (e.g. ``'sentry'`` / ``'glitchtip'``)."""
        ...

    @property
    def is_active(self) -> bool:
        """Return True if the reporter is initialized + ready to receive events."""
        ...

    def start(self) -> None:
        """Initialize the underlying SDK + register before-send scrubber.

        Idempotent — re-calling on an active reporter is a no-op.
        """
        ...

    def stop(self) -> None:
        """Flush + close the SDK; mark reporter inactive."""
        ...

    def report_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        """Forward a (scrubbed) exception triple."""
        ...

    def report_message(self, message: str, *, level: str = 'error') -> None:
        """Forward a (scrubbed) message."""
        ...

    def add_breadcrumb(
        self,
        category: str,
        message: str,
        *,
        data: dict[str, object] | None = None,
    ) -> None:
        """Append a breadcrumb to the current scope."""
        ...


__all__ = ['ExternalReporter']
