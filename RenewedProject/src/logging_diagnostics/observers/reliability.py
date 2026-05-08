"""``ReliabilityObserver`` — observes Cross-Cutting Reliability events.

Per Logging Blueprint §21 + Phase 1 reliability events:
- ``circuit_breaker.opened``  / ``.closed`` / ``.half_open``
- ``retry.attempt`` / ``retry.exhausted`` / ``retry.budget.exhausted``
- ``timeout.exhausted``
- ``nested_retry.detected``
- ``failure.classified.permanent`` / ``failure.classified.transient``

The observer:
1. Sets the ``circuit_breaker_state`` gauge per breaker.
2. Increments the ``retry_attempts_total`` and ``retry_exhaustion_total``
   counters per policy name.
3. Logs structured records via the StructuredLogger at appropriate levels.
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames

# Numeric encodings for ``circuit_breaker_state`` gauge.
_BREAKER_STATE_VALUES: dict[str, float] = {
    'closed': 0.0,
    'half_open': 1.0,
    'opened': 2.0,
}


class ReliabilityObserver:
    """Cross-cutting Reliability events observer."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (
        EventNames.CIRCUIT_BREAKER_OPENED,
        EventNames.CIRCUIT_BREAKER_CLOSED,
        EventNames.CIRCUIT_BREAKER_HALF_OPEN,
        EventNames.RETRY_ATTEMPT,
        EventNames.RETRY_EXHAUSTED,
        EventNames.RETRY_BUDGET_EXHAUSTED,
        EventNames.TIMEOUT_EXHAUSTED,
        EventNames.NESTED_RETRY_DETECTED,
        EventNames.FAILURE_CLASSIFIED_PERMANENT,
        EventNames.FAILURE_CLASSIFIED_TRANSIENT,
    )

    def __init__(
        self,
        logger: StructuredLogger,
        metrics: MetricRegistry,
    ) -> None:
        self._logger = logger
        self._metrics = metrics

    @property
    def name(self) -> str:
        return 'reliability'

    def to_spec(self) -> LoggingSubscriberSpec:
        return LoggingSubscriberSpec(
            name=self.name,
            event_names=self.SUBSCRIBED_EVENTS,
            handler=self.handle,
            owner=self,
        )

    def handle(self, envelope: EventEnvelope) -> None:
        payload: dict[str, Any] = (
            dict(envelope.payload) if isinstance(envelope.payload, dict) else {}
        )
        breaker_name = str(payload.get('breaker') or payload.get('name') or 'unknown')
        policy_name = str(payload.get('policy') or payload.get('name') or 'unknown')

        if envelope.event_name == EventNames.CIRCUIT_BREAKER_OPENED:
            self._set_breaker_state(breaker_name, 'opened')
            self._logger.warning(
                event='circuit_breaker.opened',
                message=f'Circuit breaker opened: {breaker_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.CIRCUIT_BREAKER_CLOSED:
            self._set_breaker_state(breaker_name, 'closed')
            self._logger.info(
                event='circuit_breaker.closed',
                message=f'Circuit breaker closed: {breaker_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.CIRCUIT_BREAKER_HALF_OPEN:
            self._set_breaker_state(breaker_name, 'half_open')
            self._logger.info(
                event='circuit_breaker.half_open',
                message=f'Circuit breaker half-open: {breaker_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.RETRY_ATTEMPT:
            try:
                self._metrics.counter('retry_attempts_total').increment(
                    labels={'policy': policy_name}
                )
            except Exception:
                pass
            self._logger.debug(
                event='retry.attempt',
                message='Retry attempted.',
                **payload,
            )
        elif envelope.event_name == EventNames.RETRY_EXHAUSTED:
            try:
                self._metrics.counter('retry_exhaustion_total').increment(
                    labels={'policy': policy_name}
                )
            except Exception:
                pass
            self._logger.warning(
                event='retry.exhausted',
                message=f'Retry exhausted: policy={policy_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.RETRY_BUDGET_EXHAUSTED:
            self._logger.warning(
                event='retry.budget.exhausted',
                message=f'Retry budget exhausted: policy={policy_name}.',
                **payload,
            )
        elif envelope.event_name == EventNames.TIMEOUT_EXHAUSTED:
            self._logger.warning(
                event='timeout.exhausted',
                message='Timeout exhausted.',
                **payload,
            )
        elif envelope.event_name == EventNames.NESTED_RETRY_DETECTED:
            self._logger.error(
                event='nested_retry.detected',
                message='Nested retry detected — programmer error.',
                **payload,
            )
        elif envelope.event_name == EventNames.FAILURE_CLASSIFIED_PERMANENT:
            self._logger.info(
                event='failure.classified.permanent',
                message='Failure classified permanent.',
                **payload,
            )
        elif envelope.event_name == EventNames.FAILURE_CLASSIFIED_TRANSIENT:
            self._logger.debug(
                event='failure.classified.transient',
                message='Failure classified transient.',
                **payload,
            )

    def _set_breaker_state(self, breaker: str, state_label: str) -> None:
        try:
            self._metrics.gauge('circuit_breaker_state').set(
                _BREAKER_STATE_VALUES.get(state_label, 0.0),
                labels={'breaker': breaker},
            )
        except Exception:
            pass


__all__ = ['ReliabilityObserver']
