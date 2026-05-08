"""``AuditFailureLatch`` — BUG-06 atomic-latch counter.

Per Blueprint §9.4 + Architecture §5 row 17 + Manifest §4.1.

Mechanism (Database-owned per Manifest §4.1 split):
1. Every audit-write success → ``record_success()`` resets the counter.
2. Every audit-write failure → ``record_failure()`` increments the counter.
3. When counter reaches ``threshold`` (default 3 per Blueprint §9.4 line 771),
   the latch trips:
   - Publishes the canonical ``audit_log.failure`` event via injected EventPublisher.
   - Resets the counter (so the next streak starts fresh).
4. ``audit.write_failed`` / ``audit.write_succeeded`` events fire on every
   per-write outcome (Cross-Cutting §6.6 fine-grained observability).

Logging owns the event CONTRACT + alert subscriber action (per Blueprint
§9.4 lines 775-779). Database owns ONLY the mechanism + publication.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from database.audit.audit_event_publisher import AuditEventPublisher
from shared_primitives.events import EventNames

_DEFAULT_THRESHOLD = 3


@dataclass(slots=True)
class _LatchState:
    """Internal counter + last-trip timestamp."""

    consecutive_failures: int = 0


class AuditFailureLatch:
    """BUG-06 atomic-latch counter.

    Args:
        publisher: Injected ``AuditEventPublisher`` (wraps Phase 1 EventPublisher).
        threshold: Number of consecutive failures that trips the latch.
            Default 3 per Blueprint §9.4 line 771; configurable per Configuration.
    """

    def __init__(
        self,
        publisher: AuditEventPublisher,
        *,
        threshold: int = _DEFAULT_THRESHOLD,
    ) -> None:
        if threshold < 1:
            raise ValueError(f'threshold must be >= 1, got {threshold}')
        self._publisher = publisher
        self._threshold = threshold
        self._lock = threading.RLock()
        self._state = _LatchState()

    @property
    def consecutive_failures(self) -> int:
        with self._lock:
            return self._state.consecutive_failures

    @property
    def threshold(self) -> int:
        return self._threshold

    def record_success(self) -> None:
        """Reset the counter on a successful audit-write.

        Also publishes the fine-grained ``audit.write_succeeded`` event
        (Cross-Cutting §6.6) for observability.
        """
        with self._lock:
            self._state.consecutive_failures = 0
        self._publisher.publish_fine_grained(
            event_name=EventNames.AUDIT_WRITE_SUCCEEDED,
            payload={'event': 'audit.write_succeeded'},
        )

    def record_failure(self, *, reason: str = 'unknown') -> bool:
        """Increment the counter; trip the latch on threshold.

        Args:
            reason: Short failure reason for the threshold event payload.

        Returns:
            True if the latch tripped on this call (event published).
        """
        with self._lock:
            self._state.consecutive_failures += 1
            tripped = self._state.consecutive_failures >= self._threshold
            current_count = self._state.consecutive_failures
            if tripped:
                # Reset so the next streak starts fresh (per Blueprint §9.4).
                self._state.consecutive_failures = 0

        # Always publish the per-write failure event for observability.
        self._publisher.publish_fine_grained(
            event_name=EventNames.AUDIT_WRITE_FAILED,
            payload={'event': 'audit.write_failed', 'reason': reason},
        )

        if tripped:
            self._publisher.publish_audit_log_failure(
                payload={
                    'failure_count': current_count,
                    'threshold': self._threshold,
                }
            )
        return tripped


__all__ = ['AuditFailureLatch']
