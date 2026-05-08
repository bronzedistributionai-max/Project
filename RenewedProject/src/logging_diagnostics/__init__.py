"""Logging & Diagnostics layer (Layer 08).

Per `reports/roadmap/phases/phase_03_logging_diagnostics.md` (Phase 3
core, steps 0-19; wiring steps 20-23 deferred to Phase 4 / 6 / 7 / 9).

Sub-packages (per Logging Blueprint §4.1):
- ``records/``      — LogRecord schema + LogLevel + JSONL serializer.
- ``redaction/``    — 6-layer PII scrub (Manifest §5).
- ``sinks/``        — Sink Protocol + JsonlFileSink + RotatingFilePolicy.
- ``bootstrap/``    — LoggingBootstrap + InitState + Excepthook (HOOK-INV-01..03).
- ``loggers/``      — LoggerFactory + StructuredLogger.
- ``correlation/``  — CorrelationSnapshot adapter + DiagnosticIdGenerator.
- ``external/``     — ExternalReporter Protocol + SentryAdapter (SENT-INV-10).
- ``diagnostics/``  — DiagnosticCollector + Registry + Payload + Bundle.
- ``health/``       — HealthCheck Protocol + HealthAssessor (5-state taxonomy).
- ``metrics/``      — MetricRegistry + OpenMetricsRenderer + ~20 first-impl specs.
- ``observers/``    — Cross-cutting subscribers (audit / change_log / eventing /
                       reliability / jobs / import_export / security / DR) +
                       HttpsTraceLogger (DIAG-HTTPS removal-gate).
- ``markers/``      — MarkerRegistry + LOG-NN closed list (TW-10).

Source-of-Truth:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.1` (audit_log.failure event canonical),
  §4.13 (diagnostic endpoints), §4.14 (DR drill = MaintenanceService — Logging
  owns reporting only), §4.15 (DIAG-HTTPS automated CI removal-gate).
- `layers/08_logging_and_diagnostics/future/00_*.md` (architecture).
- `layers/08_logging_and_diagnostics/future/01_*.md §30.2` (steps 0-19 core).
- `reports/decisions/baseline/F16_sentry.md` + `manifest_closures/03_sentry_closure.md`.

Public surface (D-19): top-level re-exports the most-used Protocols + key
concrete classes. Heavy machinery accessed via sub-package imports.
"""

from __future__ import annotations

from logging_diagnostics.bootstrap import (
    ExceptHookFn,
    ExcepthookInstaller,
    FatalHandler,
    InitState,
    InitStateValue,
    LoggingBootstrap,
    default_fatal_handler,
)
from logging_diagnostics.correlation import (
    DIAGNOSTIC_ID_PREFIX,
    CorrelationSnapshot,
    DiagnosticIdGenerator,
    capture_snapshot,
    generate_diagnostic_id,
)
from logging_diagnostics.diagnostics import (
    CollectorRegistry,
    CollectorResult,
    DiagnosticBundle,
    DiagnosticBundleBuilder,
    DiagnosticCollector,
    DiagnosticPayload,
    DiagnosticPayloadBuilder,
)
from logging_diagnostics.errors import (
    DiagnosticBundleError,
    DiagnosticCollectorError,
    ExternalReporterError,
    HealthCheckError,
    LoggingAlreadyStartedError,
    LoggingError,
    LoggingNotStartedError,
    LoggingSetupError,
    MarkerRegistryError,
    MetricRegistryError,
    MetricSpecInvalidError,
    RedactionPatternError,
    RedactorError,
    SentryAdapterError,
    SentryDsnInvalidError,
    SinkRotationError,
    SinkWriteError,
    SubscriberRegistryError,
    UnknownMarkerError,
)
from logging_diagnostics.external import ExternalReporter, SentryAdapter, SentryState
from logging_diagnostics.health import (
    HealthAssessor,
    HealthCheck,
    HealthCheckResult,
    HealthStatus,
    HealthSummary,
)
from logging_diagnostics.loggers import (
    ActorResolver,
    CorrelationResolver,
    LoggerFactory,
    StructuredLogger,
)
from logging_diagnostics.markers import (
    FIRST_IMPL_MARKERS,
    MarkerEntry,
    MarkerRegistry,
    Markers,
)
from logging_diagnostics.metrics import (
    FIRST_IMPL_METRIC_SPECS,
    CounterMetric,
    GaugeMetric,
    HistogramMetric,
    MetricRegistry,
    MetricSpec,
    MetricType,
    OpenMetricsRenderer,
    register_first_impl_metrics,
)
from logging_diagnostics.observers import (
    AuditFailureSubscriber,
    ChangeLogObserver,
    DrDrillSummaryCollector,
    DrObserver,
    EventingObserver,
    EventSubscriberRegistry,
    HttpsTraceLogger,
    ImportExportObserver,
    JobObserver,
    LoggingSubscriberFn,
    LoggingSubscriberSpec,
    OrphanReconciliationSubscriber,
    ReliabilityObserver,
    SecurityEventLogger,
)
from logging_diagnostics.records import (
    LogLevel,
    LogRecord,
    deserialize_record,
    serialize_record,
)
from logging_diagnostics.redaction import (
    FORBIDDEN_KEYS,
    HOMEDIR_PLACEHOLDER,
    REDACTED_PLACEHOLDER,
    SECRET_PATTERNS,
    TEMPDIR_PLACEHOLDER,
    Redactor,
    SecretPattern,
    apply_secret_patterns,
    create_redactor,
    normalize_paths,
    scrub_envelope,
    scrub_event,
    scrub_exception,
    scrub_free_text,
    scrub_traceback_lines,
)
from logging_diagnostics.sinks import (
    JsonlFileSink,
    RotatingFilePolicy,
    Sink,
    SinkRegistry,
)

__all__ = [
    # ---- Records ----
    'LogLevel',
    'LogRecord',
    'deserialize_record',
    'serialize_record',
    # ---- Redaction ----
    'FORBIDDEN_KEYS',
    'HOMEDIR_PLACEHOLDER',
    'REDACTED_PLACEHOLDER',
    'SECRET_PATTERNS',
    'TEMPDIR_PLACEHOLDER',
    'Redactor',
    'SecretPattern',
    'apply_secret_patterns',
    'create_redactor',
    'normalize_paths',
    'scrub_envelope',
    'scrub_event',
    'scrub_exception',
    'scrub_free_text',
    'scrub_traceback_lines',
    # ---- Sinks ----
    'JsonlFileSink',
    'RotatingFilePolicy',
    'Sink',
    'SinkRegistry',
    # ---- Bootstrap ----
    'ExceptHookFn',
    'ExcepthookInstaller',
    'FatalHandler',
    'InitState',
    'InitStateValue',
    'LoggingBootstrap',
    'default_fatal_handler',
    # ---- Loggers ----
    'ActorResolver',
    'CorrelationResolver',
    'LoggerFactory',
    'StructuredLogger',
    # ---- Correlation ----
    'DIAGNOSTIC_ID_PREFIX',
    'CorrelationSnapshot',
    'DiagnosticIdGenerator',
    'capture_snapshot',
    'generate_diagnostic_id',
    # ---- External ----
    'ExternalReporter',
    'SentryAdapter',
    'SentryState',
    # ---- Diagnostics ----
    'CollectorRegistry',
    'CollectorResult',
    'DiagnosticBundle',
    'DiagnosticBundleBuilder',
    'DiagnosticCollector',
    'DiagnosticPayload',
    'DiagnosticPayloadBuilder',
    # ---- Health ----
    'HealthAssessor',
    'HealthCheck',
    'HealthCheckResult',
    'HealthStatus',
    'HealthSummary',
    # ---- Metrics ----
    'FIRST_IMPL_METRIC_SPECS',
    'CounterMetric',
    'GaugeMetric',
    'HistogramMetric',
    'MetricRegistry',
    'MetricSpec',
    'MetricType',
    'OpenMetricsRenderer',
    'register_first_impl_metrics',
    # ---- Observers ----
    'AuditFailureSubscriber',
    'ChangeLogObserver',
    'DrDrillSummaryCollector',
    'DrObserver',
    'EventSubscriberRegistry',
    'EventingObserver',
    'HttpsTraceLogger',
    'ImportExportObserver',
    'JobObserver',
    'LoggingSubscriberFn',
    'LoggingSubscriberSpec',
    'OrphanReconciliationSubscriber',
    'ReliabilityObserver',
    'SecurityEventLogger',
    # ---- Markers ----
    'FIRST_IMPL_MARKERS',
    'MarkerEntry',
    'MarkerRegistry',
    'Markers',
    # ---- Errors ----
    'DiagnosticBundleError',
    'DiagnosticCollectorError',
    'ExternalReporterError',
    'HealthCheckError',
    'LoggingAlreadyStartedError',
    'LoggingError',
    'LoggingNotStartedError',
    'LoggingSetupError',
    'MarkerRegistryError',
    'MetricRegistryError',
    'MetricSpecInvalidError',
    'RedactionPatternError',
    'RedactorError',
    'SentryAdapterError',
    'SentryDsnInvalidError',
    'SinkRotationError',
    'SinkWriteError',
    'SubscriberRegistryError',
    'UnknownMarkerError',
]
