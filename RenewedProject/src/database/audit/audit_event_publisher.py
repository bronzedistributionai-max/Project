"""``AuditEventPublisher`` — wraps the injected EventPublisher for Database events.

Per Architecture §4.2 + §12.2.3 + Blueprint §9.4:
- Database publishes via INJECTED EventPublisher (Phase 1 contract).
- Database does NOT call ``event_bus.publish(...)`` directly.
- Canonical event names from Phase 1 ``EventNames`` (closed list).

Events published:
- ``audit_log.failure`` — BUG-06 threshold trip (Manifest §4.1 canonical event).
- ``audit.write_failed`` / ``audit.write_succeeded`` (Cross-Cutting §6.6
  fine-grained observability).
- ``audit.cleanup_skipped`` / ``audit.cleanup_completed``.
- ``db.health_degraded`` / ``db.health_restored``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from shared_primitives.events import EventNames, EventPublisher


@dataclass(frozen=True, slots=True)
class _AuditLogFailurePayload:
    """Frozen payload for ``audit_log.failure`` event.

    Per Manifest §4.1 + Cross-Cutting §6.1 — Semantic A only (per Batch 19F
    split): ``failure_count`` + ``threshold``. The legacy ``stuck_folders``
    field is REMOVED from this event; orphan-reconciliation uses
    ``maintenance.orphan_reconciliation_failed`` instead.
    """

    failure_count: int
    threshold: int


@dataclass(frozen=True, slots=True)
class _AuditFineGrainedPayload:
    """Frozen payload for ``audit.write_failed`` / ``audit.write_succeeded``."""

    event: str
    reason: str = 'ok'


@dataclass(frozen=True, slots=True)
class _DbHealthPayload:
    """Frozen payload for ``db.health_degraded`` / ``db.health_restored``."""

    event: str
    detail: str = ''


class AuditEventPublisher:
    """Adapter wrapping the injected ``EventPublisher`` Protocol.

    Lifecycle: constructed by Database composition root with the shared
    ``EventPublisher`` from Phase 9 Lifecycle. NEVER constructs an
    EventPublisher itself.

    Args:
        publisher: Injected ``EventPublisher`` (Phase 1).
    """

    def __init__(self, publisher: EventPublisher) -> None:
        self._publisher = publisher

    def publish_audit_log_failure(self, *, payload: dict[str, Any]) -> None:
        """Publish the canonical ``audit_log.failure`` event (BUG-06 trip)."""
        try:
            self._publisher.publish(
                EventNames.AUDIT_LOG_FAILURE,
                _AuditLogFailurePayload(
                    failure_count=int(payload.get('failure_count', 0)),
                    threshold=int(payload.get('threshold', 0)),
                ),
            )
        except Exception:
            # Never let event publication kill audit machinery.
            # Logging will surface the missed event via its observers.
            pass

    def publish_fine_grained(self, *, event_name: str, payload: dict[str, Any]) -> None:
        """Publish ``audit.write_failed`` / ``audit.write_succeeded`` etc."""
        try:
            self._publisher.publish(
                event_name,
                _AuditFineGrainedPayload(
                    event=str(payload.get('event', event_name)),
                    reason=str(payload.get('reason', 'ok')),
                ),
            )
        except Exception:
            pass

    def publish_db_health(self, *, event_name: str, detail: str = '') -> None:
        """Publish ``db.health_degraded`` / ``db.health_restored``."""
        try:
            self._publisher.publish(
                event_name,
                _DbHealthPayload(event=event_name, detail=detail),
            )
        except Exception:
            pass


__all__ = ['AuditEventPublisher']
