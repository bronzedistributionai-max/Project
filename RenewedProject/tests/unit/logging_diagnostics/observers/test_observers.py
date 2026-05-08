"""Tests for ``logging_diagnostics.observers``."""

from __future__ import annotations

from typing import Any

import pytest

from logging_diagnostics.errors import SubscriberRegistryError
from logging_diagnostics.metrics import MetricRegistry, register_first_impl_metrics
from logging_diagnostics.observers import (
    AuditFailureSubscriber,
    ChangeLogObserver,
    DrObserver,
    EventingObserver,
    EventSubscriberRegistry,
    HttpsTraceLogger,
    ImportExportObserver,
    JobObserver,
    LoggingSubscriberSpec,
    OrphanReconciliationSubscriber,
    ReliabilityObserver,
    SecurityEventLogger,
)
from logging_diagnostics.records import LogLevel
from logging_diagnostics.redaction import create_redactor
from logging_diagnostics.sinks import JsonlFileSink, SinkRegistry
from shared_primitives.events import (
    DeliveryPolicy,
    EventEnvelope,
    EventNames,
    Subscription,
)
from shared_primitives.events.subscription import SubscriberHandler

# ─────────────────────────────────────────────────────────────────────
# Helpers — stub StructuredLogger that records every emit() call.
# ─────────────────────────────────────────────────────────────────────


class _RecordingLogger:
    """Mock StructuredLogger interface — records calls without filesystem I/O."""

    def __init__(self) -> None:
        self.calls: list[tuple[LogLevel, str, str, dict[str, Any]]] = []

    @property
    def scope(self) -> str:
        return 'test'

    def trace(self, event: str, message: str = '', **payload: Any) -> None:
        self.calls.append((LogLevel.TRACE, event, message, dict(payload)))

    def debug(self, event: str, message: str = '', **payload: Any) -> None:
        self.calls.append((LogLevel.DEBUG, event, message, dict(payload)))

    def info(self, event: str, message: str = '', **payload: Any) -> None:
        self.calls.append((LogLevel.INFO, event, message, dict(payload)))

    def warning(self, event: str, message: str = '', **payload: Any) -> None:
        self.calls.append((LogLevel.WARNING, event, message, dict(payload)))

    def error(self, event: str, message: str = '', **payload: Any) -> None:
        self.calls.append((LogLevel.ERROR, event, message, dict(payload)))

    def critical(self, event: str, message: str = '', **payload: Any) -> None:
        self.calls.append((LogLevel.CRITICAL, event, message, dict(payload)))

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
        self.calls.append((level, event, message, dict(payload or {})))


def _make_envelope(event_name: str, payload: dict[str, Any] | None = None) -> EventEnvelope:
    return EventEnvelope(
        schema_version=1,
        event_name=event_name,
        event_id='abc' * 11 + 'a',  # 32 hex chars total approximation
        correlation_id='corr',
        causation_id=None,
        timestamp_utc='2026-05-07T00:00:00.000Z',
        producer_layer='database',
        scope=None,
        user_hash=None,
        role='standalone',
        payload=dict(payload or {}),
        delivery_policy=DeliveryPolicy.SYNC_LOCAL,
        idempotency_key=None,
        redaction_classification='safe',
        payload_schema_version=1,
    )


# ─────────────────────────────────────────────────────────────────────
# EventSubscriberRegistry tests
# ─────────────────────────────────────────────────────────────────────


class _StubEventSubscriber:
    """Mock Phase-1 EventSubscriber Protocol implementation."""

    def __init__(self) -> None:
        self.subscribed: list[tuple[tuple[str, ...], SubscriberHandler, object]] = []
        self.released: int = 0

    def subscribe(
        self,
        event_descriptors: tuple[str, ...],
        handler: SubscriberHandler,
        owner: object,
        delivery_policy: DeliveryPolicy | None = None,
    ) -> Subscription:
        self.subscribed.append((event_descriptors, handler, owner))

        def _release() -> None:
            self.released += 1

        return Subscription(descriptors=event_descriptors, owner_id=id(owner), release=_release)


class TestEventSubscriberRegistry:
    def test_add_and_attach(self) -> None:
        reg = EventSubscriberRegistry()
        owner = object()
        spec = LoggingSubscriberSpec(
            name='x',
            event_names=('event.a',),
            handler=lambda env: None,
            owner=owner,
        )
        reg.add(spec)
        sub = _StubEventSubscriber()
        reg.attach(sub)
        assert len(sub.subscribed) == 1
        assert sub.subscribed[0][0] == ('event.a',)
        assert reg.attached is True

    def test_double_attach_raises(self) -> None:
        reg = EventSubscriberRegistry()
        sub = _StubEventSubscriber()
        reg.attach(sub)
        with pytest.raises(SubscriberRegistryError):
            reg.attach(sub)

    def test_add_after_attach_raises(self) -> None:
        reg = EventSubscriberRegistry()
        reg.attach(_StubEventSubscriber())
        with pytest.raises(SubscriberRegistryError):
            reg.add(LoggingSubscriberSpec('x', ('event.a',), lambda env: None, object()))

    def test_release_all(self) -> None:
        reg = EventSubscriberRegistry()
        owner = object()
        reg.add(LoggingSubscriberSpec('x', ('event.a',), lambda env: None, owner))
        sub = _StubEventSubscriber()
        reg.attach(sub)
        reg.release_all()
        assert sub.released == 1


# ─────────────────────────────────────────────────────────────────────
# Audit failure / orphan reconciliation
# ─────────────────────────────────────────────────────────────────────


class TestAuditFailureSubscriber:
    def test_handle_write_failed(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        sub = AuditFailureSubscriber(logger, metrics)  # type: ignore[arg-type]
        sub.handle(_make_envelope(EventNames.AUDIT_WRITE_FAILED, {'reason': 'x'}))
        # Logger called with WARNING.
        assert any(c[0] == LogLevel.WARNING for c in logger.calls)
        # Counter incremented.
        snapshot = metrics.counter('audit_failures_total').snapshot()
        assert snapshot.get((), 0) == 1

    def test_handle_threshold(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        sub = AuditFailureSubscriber(logger, metrics)  # type: ignore[arg-type]
        sub.handle(_make_envelope(EventNames.AUDIT_LOG_FAILURE, {'count': 5}))
        assert any(c[0] == LogLevel.ERROR for c in logger.calls)


class TestOrphanReconciliationSubscriber:
    def test_handle(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        sub = OrphanReconciliationSubscriber(logger, metrics)  # type: ignore[arg-type]
        sub.handle(_make_envelope(EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED))
        assert any(c[1].endswith('orphan_reconciliation_failed') for c in logger.calls)


# ─────────────────────────────────────────────────────────────────────
# ChangeLog / Eventing / Reliability / Job / ImportExport / Security
# ─────────────────────────────────────────────────────────────────────


class TestChangeLogObserver:
    def test_invariant_violation_logs_error(self) -> None:
        logger = _RecordingLogger()
        obs = ChangeLogObserver(logger)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.CHANGE_LOG_INVARIANT_VIOLATION))
        assert any(c[0] == LogLevel.ERROR for c in logger.calls)


class TestEventingObserver:
    def test_subscriber_failed_increments(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        obs = EventingObserver(logger, metrics)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.EVENTING_SUBSCRIBER_FAILED, {'subscriber': 'x'}))
        snapshot = metrics.counter('eventing_subscriber_failures_total').snapshot()
        assert snapshot.get((('subscriber', 'x'),), 0) == 1


class TestReliabilityObserver:
    def test_breaker_opened_sets_gauge(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        obs = ReliabilityObserver(logger, metrics)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.CIRCUIT_BREAKER_OPENED, {'breaker': 'db'}))
        gauge_value = metrics.gauge('circuit_breaker_state').snapshot()
        assert gauge_value.get((('breaker', 'db'),)) == 2.0

    def test_retry_attempt_increments(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        obs = ReliabilityObserver(logger, metrics)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.RETRY_ATTEMPT, {'policy': 'p1'}))
        snapshot = metrics.counter('retry_attempts_total').snapshot()
        assert snapshot.get((('policy', 'p1'),), 0) == 1


class TestJobObserver:
    def test_job_completed_increments(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        obs = JobObserver(logger, metrics)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.JOB_COMPLETED, {'job_type': 'import'}))
        snapshot = metrics.counter('jobs_completed_total').snapshot()
        assert snapshot.get((('job_type', 'import'), ('outcome', 'completed'))) == 1


class TestImportExportObserver:
    def test_import_failed_logs_error(self) -> None:
        logger = _RecordingLogger()
        obs = ImportExportObserver(logger)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.IMPORT_FAILED))
        assert any(c[0] == LogLevel.ERROR for c in logger.calls)


class TestSecurityEventLogger:
    def test_cert_mismatch_logs_error(self) -> None:
        logger = _RecordingLogger()
        sec = SecurityEventLogger(logger)  # type: ignore[arg-type]
        sec.handle(_make_envelope(EventNames.SECURITY_CERT_MISMATCH))
        assert any(c[0] == LogLevel.ERROR for c in logger.calls)

    def test_token_rotated_logs_info(self) -> None:
        logger = _RecordingLogger()
        sec = SecurityEventLogger(logger)  # type: ignore[arg-type]
        sec.handle(_make_envelope(EventNames.SECURITY_TOKEN_ROTATED))
        assert any(c[0] == LogLevel.INFO for c in logger.calls)


class TestDrObserver:
    def test_drill_failed_increments_metric(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        obs = DrObserver(logger, metrics)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.DR_DRILL_FAILED))
        snapshot = metrics.counter('dr_drill_runs_total').snapshot()
        assert snapshot.get((('outcome', 'drill_failed'),), 0) == 1

    def test_summary_collector_appends(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        obs = DrObserver(logger, metrics)  # type: ignore[arg-type]
        obs.handle(_make_envelope(EventNames.BACKUP_CREATED))
        result = obs.summary.collect()
        assert result.ok
        assert len(result.data['tail']) == 1


class TestHttpsTraceLogger:
    def test_observe_request_increments_counter(self) -> None:
        logger = _RecordingLogger()
        metrics = MetricRegistry()
        register_first_impl_metrics(metrics)
        tracer = HttpsTraceLogger(logger, metrics)  # type: ignore[arg-type]
        tracer.observe_request('/api/x', method='GET', status_code=200)
        snapshot = metrics.counter('diag_https_traces_total').snapshot()
        assert snapshot.get((('endpoint', '/api/x'),), 0) == 1
        # Logger called at TRACE level.
        assert any(c[0] == LogLevel.TRACE for c in logger.calls)


# ─────────────────────────────────────────────────────────────────────
# End-to-end: registry + concrete subscriber + real Phase-1 InProcessEventBus
# ─────────────────────────────────────────────────────────────────────


def test_end_to_end_with_in_process_bus(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Wire AuditFailureSubscriber through a real InProcessEventBus."""
    from dataclasses import dataclass

    from shared_primitives.events import (
        EventDefinition,
        EventRegistry,
        create_in_process_event_bus,
    )

    sink = JsonlFileSink(tmp_path / 'log.jsonl')
    registry = SinkRegistry([sink])
    redactor = create_redactor()
    metrics = MetricRegistry()
    register_first_impl_metrics(metrics)

    from logging_diagnostics.loggers import StructuredLogger

    logger = StructuredLogger('audit', redactor, registry)
    audit_sub = AuditFailureSubscriber(logger, metrics)

    sub_registry = EventSubscriberRegistry()
    sub_registry.add(audit_sub.to_spec())

    # Build a real EventBus with the audit-event registered.
    event_registry = EventRegistry()

    @dataclass(frozen=True)
    class _AuditFailPayload:
        reason: str

    @dataclass(frozen=True)
    class _AuditOkPayload:
        ok: bool

    @dataclass(frozen=True)
    class _AuditThresholdPayload:
        count: int

    for event_name, schema in (
        (EventNames.AUDIT_WRITE_FAILED, _AuditFailPayload),
        (EventNames.AUDIT_WRITE_SUCCEEDED, _AuditOkPayload),
        (EventNames.AUDIT_LOG_FAILURE, _AuditThresholdPayload),
    ):
        event_registry.register(
            EventDefinition(
                event_name=event_name,
                payload_schema=schema,
                payload_schema_version=1,
                owner_layer='database',
                consumer_layers=('logging',),
                delivery_policy=DeliveryPolicy.SYNC_LOCAL,
                redaction_classification='safe',
                is_committed_state=False,
                is_cross_process=False,
            )
        )
    bus = create_in_process_event_bus(event_registry)
    bus.start()
    sub_registry.attach(bus)

    # Publish an event.
    bus.publish(
        event_name=EventNames.AUDIT_WRITE_FAILED,
        payload=_AuditFailPayload(reason='disk_full'),
    )

    sub_registry.release_all()
    bus.stop()
    sink.close()
    content = (tmp_path / 'log.jsonl').read_text()
    assert 'audit.write_failed' in content
    assert metrics.counter('audit_failures_total').snapshot().get((), 0) >= 1
