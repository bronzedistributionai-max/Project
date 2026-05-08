"""``SecurityEventLogger`` — closed-taxonomy security event observer.

Per Logging Blueprint §23.

Subscribes to all 13 security event names defined in Phase 1
``EventNames`` (security.* family). The observer uses a closed lookup
table mapping event name → log-level + slug, so adding a new security
event requires updating both this table and the EventNames constants
(architecture-level discipline).

Per Manifest §5 logging fail-loud invariant + Manifest §4.13 (security
events surface to Sentry as well as the log).
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.external.external_reporter_protocol import ExternalReporter
from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from logging_diagnostics.records.log_level import LogLevel
from shared_primitives.events import EventEnvelope, EventNames

# Closed-list mapping of security event names to log-level + diagnostic slug.
_SECURITY_LEVEL_MAP: dict[str, LogLevel] = {
    EventNames.SECURITY_AUTH_FAILED: LogLevel.WARNING,
    EventNames.SECURITY_AUTHZ_DENIED: LogLevel.WARNING,
    EventNames.SECURITY_TOKEN_ROTATED: LogLevel.INFO,
    EventNames.SECURITY_TOKEN_REVOKED: LogLevel.INFO,
    EventNames.SECURITY_CERT_MISMATCH: LogLevel.ERROR,
    EventNames.SECURITY_PAIRING_FAILED: LogLevel.WARNING,
    EventNames.SECURITY_RATE_LIMIT_HIT: LogLevel.WARNING,
    EventNames.SECURITY_BODY_TOO_LARGE: LogLevel.WARNING,
    EventNames.SECURITY_PATH_TRAVERSAL_REJECTED: LogLevel.ERROR,
    EventNames.SECURITY_DIAGNOSTIC_ACCESS_DENIED: LogLevel.WARNING,
    EventNames.SECURITY_ADMIN_ACTION: LogLevel.INFO,
    EventNames.SECURITY_SUSPICIOUS_PAYLOAD: LogLevel.ERROR,
    EventNames.SECURITY_TOKEN_REFRESH_EXHAUSTED: LogLevel.WARNING,
}


# Events that ALSO get forwarded to the external reporter (Sentry).
_SENTRY_FORWARD: frozenset[str] = frozenset(
    {
        EventNames.SECURITY_CERT_MISMATCH,
        EventNames.SECURITY_PATH_TRAVERSAL_REJECTED,
        EventNames.SECURITY_SUSPICIOUS_PAYLOAD,
    }
)


class SecurityEventLogger:
    """Observes security-family events with closed-taxonomy mapping."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = tuple(_SECURITY_LEVEL_MAP.keys())

    def __init__(
        self,
        logger: StructuredLogger,
        *,
        reporter: ExternalReporter | None = None,
    ) -> None:
        self._logger = logger
        self._reporter = reporter

    @property
    def name(self) -> str:
        return 'security'

    def to_spec(self) -> LoggingSubscriberSpec:
        return LoggingSubscriberSpec(
            name=self.name,
            event_names=self.SUBSCRIBED_EVENTS,
            handler=self.handle,
            owner=self,
        )

    def handle(self, envelope: EventEnvelope) -> None:
        level = _SECURITY_LEVEL_MAP.get(envelope.event_name, LogLevel.WARNING)
        payload: dict[str, Any] = (
            dict(envelope.payload) if isinstance(envelope.payload, dict) else {}
        )
        self._logger.emit(
            level=level,
            event=envelope.event_name,
            message=f'Security event: {envelope.event_name}.',
            payload=payload,
        )
        if envelope.event_name in _SENTRY_FORWARD and self._reporter is not None:
            self._reporter.report_message(
                f'Security event observed: {envelope.event_name}',
                level='warning' if level is LogLevel.WARNING else 'error',
            )


__all__ = ['SecurityEventLogger']
