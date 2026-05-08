"""``StructuredLogger`` — typed-record producer with redactor + sink dispatch.

Per Logging Blueprint §7 + Phase 3 D-02 (frozen LogRecord dataclass).

Each ``StructuredLogger`` instance is bound to:
- A ``scope`` (e.g. ``'database'`` / ``'communication'``), used in every
  emitted record's ``scope`` field.
- A shared ``Redactor`` (Layer-6 facade applied to message + payload + extra).
- A shared ``SinkRegistry`` for dispatch.
- An optional ``IdentityContext`` resolver for the actor + actor_kind fields.
- An optional ``CorrelationContext`` resolver for the correlation_id field.

Loggers are NOT singletons — the LoggerFactory mints one per scope. Tests
construct loggers directly with mock sinks.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from logging_diagnostics.correlation.context_adapter import (
    CorrelationSnapshot,
)
from logging_diagnostics.records.log_level import LogLevel
from logging_diagnostics.records.log_record import LogRecord
from logging_diagnostics.redaction.redactor import Redactor
from logging_diagnostics.sinks.sink_registry import SinkRegistry

# Resolver typedefs — each returns either the relevant context object or None.
CorrelationResolver = Callable[[], 'CorrelationSnapshot | None']
ActorResolver = Callable[[], tuple[str | None, str | None]]


def _default_correlation_resolver() -> CorrelationSnapshot | None:
    return None


def _default_actor_resolver() -> tuple[str | None, str | None]:
    return (None, None)


class StructuredLogger:
    """Scope-bound structured logger.

    Args:
        scope: Stable layer/component name (e.g. ``'logging'`` / ``'database'``).
        redactor: Shared ``Redactor`` instance.
        sink_registry: Shared ``SinkRegistry`` for dispatch.
        correlation_resolver: Returns current correlation snapshot or ``None``.
        actor_resolver: Returns (actor, actor_kind) tuple from current
            ``IdentityContext`` or ``(None, None)``.
        stage: Optional bootstrap-stage tag (e.g. ``'boot.phase_3'``).
    """

    def __init__(
        self,
        scope: str,
        redactor: Redactor,
        sink_registry: SinkRegistry,
        *,
        correlation_resolver: CorrelationResolver | None = None,
        actor_resolver: ActorResolver | None = None,
        stage: str | None = None,
    ) -> None:
        self._scope = scope
        self._redactor = redactor
        self._sinks = sink_registry
        self._correlation_resolver: CorrelationResolver = (
            correlation_resolver or _default_correlation_resolver
        )
        self._actor_resolver: ActorResolver = actor_resolver or _default_actor_resolver
        self._stage = stage

    # ─────────────────────────────────────────────────────────────────
    # Public emission API
    # ─────────────────────────────────────────────────────────────────

    @property
    def scope(self) -> str:
        return self._scope

    def trace(self, event: str, message: str = '', **payload: Any) -> None:
        self.emit(LogLevel.TRACE, event, message, payload)

    def debug(self, event: str, message: str = '', **payload: Any) -> None:
        self.emit(LogLevel.DEBUG, event, message, payload)

    def info(self, event: str, message: str = '', **payload: Any) -> None:
        self.emit(LogLevel.INFO, event, message, payload)

    def warning(self, event: str, message: str = '', **payload: Any) -> None:
        self.emit(LogLevel.WARNING, event, message, payload)

    def error(self, event: str, message: str = '', **payload: Any) -> None:
        self.emit(LogLevel.ERROR, event, message, payload)

    def critical(self, event: str, message: str = '', **payload: Any) -> None:
        self.emit(LogLevel.CRITICAL, event, message, payload)

    def emit(
        self,
        level: LogLevel,
        event: str,
        message: str,
        payload: dict[str, Any] | None = None,
        *,
        extra: dict[str, Any] | None = None,
        source: str | None = None,
    ) -> None:
        """Build a ``LogRecord`` after redaction and dispatch to sinks."""
        snapshot = self._correlation_resolver()
        actor, actor_kind = self._actor_resolver()
        scrubbed_message = self._redactor.scrub_message(message)
        scrubbed_payload = self._redactor.scrub_payload(payload)
        scrubbed_extra = self._redactor.scrub_payload(extra)
        record = LogRecord(
            timestamp=LogRecord.utcnow_iso(),
            level=level,
            event=event,
            message=scrubbed_message,
            correlation_id=snapshot.correlation_id if snapshot else None,
            actor=actor,
            actor_kind=actor_kind,
            scope=self._scope,
            payload=scrubbed_payload,
            stage=self._stage,
            source=source,
            extra=scrubbed_extra,
        )
        # Defense-in-depth: sink-side re-scrub (redactor is idempotent).
        self._sinks.write_all(self._redactor.scrub_record(record))


__all__ = [
    'ActorResolver',
    'CorrelationResolver',
    'StructuredLogger',
]
