"""``Redactor`` — Layer-6 orchestrator.

Composes layers 1-6 into a single facade with ``scrub_message``,
``scrub_payload``, ``scrub_record``, ``scrub_exception`` (delegates to
``traceback_redactor``) and ``scrub_event`` (delegates to ``sentry_scrubber``).

Per Logging Architecture §11 + Manifest §5 PII redaction invariant.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import TracebackType
from typing import Any

from logging_diagnostics.records.log_record import LogRecord
from logging_diagnostics.redaction.envelope_scrubber import scrub_envelope
from logging_diagnostics.redaction.free_text_scrubber import scrub_free_text
from logging_diagnostics.redaction.path_redactor import normalize_paths
from logging_diagnostics.redaction.secret_patterns import apply_secret_patterns
from logging_diagnostics.redaction.sentry_scrubber import scrub_event as _scrub_event
from logging_diagnostics.redaction.traceback_redactor import scrub_exception as _scrub_exception


@dataclass(frozen=True, slots=True)
class Redactor:
    """6-layer scrub orchestrator.

    All methods are pure functions; the dataclass is frozen and stateless.
    A single instance can be shared across the entire process.
    """

    def scrub_message(self, message: str) -> str:
        """Apply Layers 1 + 2 + 4 to a free-text message.

        Used by ``StructuredLogger`` before constructing a ``LogRecord``.
        """
        step1 = apply_secret_patterns(message)
        step2 = normalize_paths(step1)
        step3 = scrub_free_text(step2)
        return step3

    def scrub_payload(self, payload: dict[str, Any] | None) -> dict[str, Any]:
        """Apply Layer 5 (envelope scrub) to a structured payload.

        Returns a new dict; ``None`` becomes ``{}``.
        """
        if payload is None:
            return {}
        scrubbed = scrub_envelope(payload)
        if not isinstance(scrubbed, dict):
            return {}
        return scrubbed

    def scrub_record(self, record: LogRecord) -> LogRecord:
        """Return a new ``LogRecord`` with all string + dict fields scrubbed.

        Defense-in-depth: even though the StructuredLogger pre-scrubs
        before constructing the record, we re-scrub at the sink boundary
        to guarantee no path can bypass redaction.
        """
        return replace(
            record,
            message=self.scrub_message(record.message),
            payload=self.scrub_payload(record.payload),
            extra=self.scrub_payload(record.extra),
        )

    def scrub_exception(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> str:
        """Return a scrubbed multi-line traceback string."""
        return _scrub_exception(exc_type, exc_value, exc_tb)

    def scrub_event(
        self,
        event: dict[str, Any],
        hint: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Sentry-shaped event scrubber (Layer 6 facade)."""
        return _scrub_event(event, hint)


def create_redactor() -> Redactor:
    """Construct a default ``Redactor`` instance."""
    return Redactor()


__all__ = ['Redactor', 'create_redactor']
