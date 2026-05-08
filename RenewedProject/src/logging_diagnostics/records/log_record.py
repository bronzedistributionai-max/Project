"""``LogRecord`` — frozen dataclass canonical structured-log carrier.

12-field schema per Logging Blueprint §8:
  - ``timestamp``       UTC ISO-8601 string (microsecond precision).
  - ``level``           ``LogLevel`` enum.
  - ``event``           short event slug (``snake_case``).
  - ``message``         human-readable body (already redacted).
  - ``correlation_id``  UUID4-hex from ``CorrelationContext`` (Phase 1).
  - ``actor``           identity actor surface (e.g. ``user@host``); None for system.
  - ``actor_kind``      ``USER`` / ``SYSTEM`` / ``SCHEDULER`` / ``RPC_CALLER`` / ``API_TOKEN``.
  - ``scope``           ownership tag (e.g. ``database`` / ``communication`` / ``logging``).
  - ``payload``         arbitrary structured payload (already redacted).
  - ``stage``           lifecycle phase tag (e.g. ``boot.phase_3``).
  - ``source``          stable component source (file:line OR class.method).
  - ``extra``           free-form key/value (already redacted) for one-off context.

D-02: frozen dataclass (NOT Pydantic) chosen for hot-path performance.
The StructuredLogger constructs LogRecord instances and the type system
enforces field types at construction; runtime validation overhead is
unwarranted because LogRecord is internal-only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from logging_diagnostics.records.log_level import LogLevel


@dataclass(frozen=True, slots=True)
class LogRecord:
    """Immutable structured-log carrier; 12-field schema.

    ``payload`` and ``extra`` MUST be already redacted — the
    StructuredLogger applies the Redactor before constructing this record.
    """

    timestamp: str
    level: LogLevel
    event: str
    message: str
    correlation_id: str | None
    actor: str | None
    actor_kind: str | None
    scope: str
    payload: dict[str, Any] = field(default_factory=dict)
    stage: str | None = None
    source: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def utcnow_iso() -> str:
        """Return current UTC time as ISO-8601 with microsecond precision.

        Format: ``YYYY-MM-DDTHH:MM:SS.ffffff+00:00`` (always UTC).
        """
        return datetime.now(UTC).isoformat(timespec='microseconds')


__all__ = ['LogRecord']
