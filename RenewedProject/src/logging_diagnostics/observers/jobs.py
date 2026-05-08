"""``JobObserver`` — observes Services & Jobs ``job.*`` events.

Per Logging Blueprint §22.

Subscribes to:
- ``job.started`` / ``.completed`` / ``.failed`` / ``.cancelled`` / ``.progress``.

The observer:
1. Tracks per-job-type completion counts via ``jobs_completed_total``.
2. Logs structured records at appropriate levels.
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from shared_primitives.events import EventEnvelope, EventNames


class JobObserver:
    """Observes background job lifecycle events."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = (
        EventNames.JOB_STARTED,
        EventNames.JOB_PROGRESS,
        EventNames.JOB_COMPLETED,
        EventNames.JOB_FAILED,
        EventNames.JOB_CANCELLED,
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
        return 'jobs'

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
        job_type = str(payload.get('job_type') or payload.get('type') or 'unknown')

        if envelope.event_name == EventNames.JOB_STARTED:
            self._logger.info('job.started', f'Job started: {job_type}.', **payload)
        elif envelope.event_name == EventNames.JOB_PROGRESS:
            self._logger.debug('job.progress', '', **payload)
        elif envelope.event_name == EventNames.JOB_COMPLETED:
            self._inc(job_type, 'completed')
            self._logger.info('job.completed', f'Job completed: {job_type}.', **payload)
        elif envelope.event_name == EventNames.JOB_FAILED:
            self._inc(job_type, 'failed')
            self._logger.error('job.failed', f'Job failed: {job_type}.', **payload)
        elif envelope.event_name == EventNames.JOB_CANCELLED:
            self._inc(job_type, 'cancelled')
            self._logger.warning('job.cancelled', f'Job cancelled: {job_type}.', **payload)

    def _inc(self, job_type: str, outcome: str) -> None:
        try:
            self._metrics.counter('jobs_completed_total').increment(
                labels={'job_type': job_type, 'outcome': outcome}
            )
        except Exception:
            pass


__all__ = ['JobObserver']
