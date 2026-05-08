"""``DrObserver`` + ``DrDrillSummaryCollector`` — DR drill observability.

Per Logging Blueprint §24 + Manifest §4.14 (DR drill execution =
MaintenanceService; Logging owns reporting only).

DR events observed:
- ``backup.created`` / ``backup.failed``
- ``dr_drill.completed`` / ``dr_drill.failed`` / ``dr_drill.no_backup``
- ``deletions.purged``

The observer:
1. Stores a tail of the most recent N DR-drill outcomes (defaults to 10).
2. Increments ``dr_drill_runs_total`` per outcome.
3. Logs each event at the appropriate level.

The companion ``DrDrillSummaryCollector`` exposes the in-memory tail as
a ``DiagnosticCollector`` so the bundle endpoint can include the recent
DR history in support responses.
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Any

from logging_diagnostics.diagnostics.collector_protocol import (
    CollectorResult,
    DiagnosticCollector,
)
from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.observers.event_subscriber_registry import (
    LoggingSubscriberSpec,
)
from logging_diagnostics.records.log_record import LogRecord
from shared_primitives.events import EventEnvelope, EventNames

_DR_OUTCOMES: dict[str, str] = {
    EventNames.BACKUP_CREATED: 'backup_ok',
    EventNames.BACKUP_FAILED: 'backup_failed',
    EventNames.DR_DRILL_COMPLETED: 'drill_ok',
    EventNames.DR_DRILL_FAILED: 'drill_failed',
    EventNames.DR_DRILL_NO_BACKUP: 'drill_no_backup',
    EventNames.DELETIONS_PURGED: 'deletions_purged',
}


class DrDrillSummaryCollector:
    """Diagnostic collector exposing recent DR drill summary tail."""

    def __init__(self, tail_size: int = 10) -> None:
        self._lock = threading.RLock()
        self._tail: deque[dict[str, Any]] = deque(maxlen=tail_size)

    @property
    def name(self) -> str:
        return 'dr_drill_summary'

    def append(self, entry: dict[str, Any]) -> None:
        """Used by ``DrObserver`` to push a new outcome."""
        with self._lock:
            self._tail.append(entry)

    def collect(self) -> CollectorResult:
        with self._lock:
            entries = list(self._tail)
        return CollectorResult(
            name=self.name,
            ok=True,
            data={'tail': entries, 'count': len(entries)},
        )


# Sanity check at import time: ``DrDrillSummaryCollector`` honors the
# ``DiagnosticCollector`` Protocol.
assert isinstance(DrDrillSummaryCollector(tail_size=1), DiagnosticCollector)


class DrObserver:
    """DR observability subscriber."""

    SUBSCRIBED_EVENTS: tuple[str, ...] = tuple(_DR_OUTCOMES.keys())

    def __init__(
        self,
        logger: StructuredLogger,
        metrics: MetricRegistry,
        *,
        summary: DrDrillSummaryCollector | None = None,
    ) -> None:
        self._logger = logger
        self._metrics = metrics
        self._summary = summary or DrDrillSummaryCollector()

    @property
    def name(self) -> str:
        return 'dr_observer'

    @property
    def summary(self) -> DrDrillSummaryCollector:
        return self._summary

    def to_spec(self) -> LoggingSubscriberSpec:
        return LoggingSubscriberSpec(
            name=self.name,
            event_names=self.SUBSCRIBED_EVENTS,
            handler=self.handle,
            owner=self,
        )

    def handle(self, envelope: EventEnvelope) -> None:
        outcome = _DR_OUTCOMES.get(envelope.event_name, 'unknown')
        try:
            self._metrics.counter('dr_drill_runs_total').increment(labels={'outcome': outcome})
        except Exception:
            pass

        payload: dict[str, Any] = (
            dict(envelope.payload) if isinstance(envelope.payload, dict) else {}
        )
        entry: dict[str, Any] = {
            'event': envelope.event_name,
            'outcome': outcome,
            'timestamp': envelope.timestamp_utc,
            'correlation_id': envelope.correlation_id,
        }
        # Avoid noisy entries in the diagnostic tail — keep payload short.
        entry['summary'] = {k: payload.get(k) for k in ('reason', 'message') if k in payload}
        self._summary.append(entry)

        if envelope.event_name == EventNames.BACKUP_CREATED:
            self._logger.info(
                'backup.created',
                'Backup created (LOG-50).',
                **payload,
            )
        elif envelope.event_name == EventNames.BACKUP_FAILED:
            self._logger.error(
                'backup.failed',
                'Backup failed (LOG-51).',
                **payload,
            )
        elif envelope.event_name == EventNames.DR_DRILL_COMPLETED:
            self._logger.info(
                'dr_drill.completed',
                'DR drill completed (LOG-52).',
                **payload,
            )
        elif envelope.event_name == EventNames.DR_DRILL_FAILED:
            self._logger.error(
                'dr_drill.failed',
                'DR drill failed (LOG-53).',
                **payload,
            )
        elif envelope.event_name == EventNames.DR_DRILL_NO_BACKUP:
            self._logger.warning(
                'dr_drill.no_backup',
                'DR drill skipped — no backup available (LOG-53).',
                **payload,
            )
        elif envelope.event_name == EventNames.DELETIONS_PURGED:
            self._logger.info(
                'deletions.purged',
                f'Deletions purged at {LogRecord.utcnow_iso()}.',
                **payload,
            )


__all__ = ['DrDrillSummaryCollector', 'DrObserver']
