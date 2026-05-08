"""``MetricRegistry`` — registers + manages metric instances.

Per Logging Blueprint §14 + Phase 3 D-09 (~20 first-impl metrics; the
registry framework + first-impl spec table).

The registry exposes:
- ``register_counter(spec)`` / ``register_gauge(spec)`` / ``register_histogram(spec)``
- ``counter(name)`` / ``gauge(name)`` / ``histogram(name)`` accessors
- ``snapshot()`` for use by ``OpenMetricsRenderer``.
- ``register_first_impl_metrics()`` populates ~20 baseline metrics.
"""

from __future__ import annotations

import threading

from logging_diagnostics.errors import MetricRegistryError
from logging_diagnostics.metrics.metric_spec import (
    CounterMetric,
    GaugeMetric,
    HistogramMetric,
    MetricSpec,
    MetricType,
)


class MetricRegistry:
    """Composite metric registry."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._counters: dict[str, CounterMetric] = {}
        self._gauges: dict[str, GaugeMetric] = {}
        self._histograms: dict[str, HistogramMetric] = {}

    # ── Registration ─────────────────────────────────────────────────

    def register_counter(self, spec: MetricSpec) -> CounterMetric:
        if spec.metric_type is not MetricType.COUNTER:
            raise MetricRegistryError(
                f'spec {spec.name!r} type is {spec.metric_type.value}, expected counter'
            )
        with self._lock:
            self._raise_if_duplicate(spec.name)
            metric = CounterMetric(spec=spec)
            self._counters[spec.name] = metric
            return metric

    def register_gauge(self, spec: MetricSpec) -> GaugeMetric:
        if spec.metric_type is not MetricType.GAUGE:
            raise MetricRegistryError(
                f'spec {spec.name!r} type is {spec.metric_type.value}, expected gauge'
            )
        with self._lock:
            self._raise_if_duplicate(spec.name)
            metric = GaugeMetric(spec=spec)
            self._gauges[spec.name] = metric
            return metric

    def register_histogram(self, spec: MetricSpec) -> HistogramMetric:
        if spec.metric_type is not MetricType.HISTOGRAM:
            raise MetricRegistryError(
                f'spec {spec.name!r} type is {spec.metric_type.value}, expected histogram'
            )
        with self._lock:
            self._raise_if_duplicate(spec.name)
            metric = HistogramMetric(spec=spec)
            self._histograms[spec.name] = metric
            return metric

    # ── Accessors ────────────────────────────────────────────────────

    def counter(self, name: str) -> CounterMetric:
        with self._lock:
            try:
                return self._counters[name]
            except KeyError as exc:
                raise MetricRegistryError(f'no counter named {name!r}') from exc

    def gauge(self, name: str) -> GaugeMetric:
        with self._lock:
            try:
                return self._gauges[name]
            except KeyError as exc:
                raise MetricRegistryError(f'no gauge named {name!r}') from exc

    def histogram(self, name: str) -> HistogramMetric:
        with self._lock:
            try:
                return self._histograms[name]
            except KeyError as exc:
                raise MetricRegistryError(f'no histogram named {name!r}') from exc

    def names(self) -> list[str]:
        with self._lock:
            return sorted(list(self._counters) + list(self._gauges) + list(self._histograms))

    def all_specs(self) -> list[MetricSpec]:
        with self._lock:
            specs: list[MetricSpec] = []
            specs.extend(c.spec for c in self._counters.values())
            specs.extend(g.spec for g in self._gauges.values())
            specs.extend(h.spec for h in self._histograms.values())
            return sorted(specs, key=lambda s: s.name)

    # ── Internals ────────────────────────────────────────────────────

    def _raise_if_duplicate(self, name: str) -> None:
        if name in self._counters or name in self._gauges or name in self._histograms:
            raise MetricRegistryError(f'metric {name!r} already registered')


# ─────────────────────────────────────────────────────────────────────
# First-impl metric specs (Phase 3 D-09: ~20 baseline metrics).
# Concrete instrumentation for DB / HTTP / Jobs lands in respective
# phases; Phase 3 ships only the spec catalogue.
# ─────────────────────────────────────────────────────────────────────


FIRST_IMPL_METRIC_SPECS: tuple[MetricSpec, ...] = (
    # ── Logging core ───────────────────────────────────────────────
    MetricSpec(
        name='logging_records_emitted_total',
        metric_type=MetricType.COUNTER,
        help_text='Total LogRecords dispatched to sinks.',
        label_keys=('level', 'scope'),
    ),
    MetricSpec(
        name='logging_sink_failures_total',
        metric_type=MetricType.COUNTER,
        help_text='Total per-sink write failures (LOG-01 cooldown trigger).',
        label_keys=('sink',),
    ),
    MetricSpec(
        name='logging_redactor_pattern_hits_total',
        metric_type=MetricType.COUNTER,
        help_text='Total times a redaction pattern matched in a record.',
        label_keys=('pattern',),
    ),
    MetricSpec(
        name='logging_bootstrap_state',
        metric_type=MetricType.GAUGE,
        help_text='Current LoggingBootstrap InitState (encoded as integer).',
        label_keys=(),
    ),
    # ── Sentry ─────────────────────────────────────────────────────
    MetricSpec(
        name='sentry_state',
        metric_type=MetricType.GAUGE,
        help_text='SentryAdapter 10-state machine value (encoded as integer).',
        label_keys=(),
    ),
    MetricSpec(
        name='sentry_events_forwarded_total',
        metric_type=MetricType.COUNTER,
        help_text='Total exception/message events forwarded to Sentry.',
        label_keys=('kind',),
    ),
    # ── Audit observability (BUG-06) ───────────────────────────────
    MetricSpec(
        name='audit_failures_total',
        metric_type=MetricType.COUNTER,
        help_text='Total audit-write failures (BUG-06 threshold tracker).',
        label_keys=(),
    ),
    MetricSpec(
        name='audit_log_failures_total',
        metric_type=MetricType.COUNTER,
        help_text='audit_log.failure event-name counter (Manifest §4.1).',
        label_keys=(),
    ),
    # ── Eventing observability (Manifest §4.3) ─────────────────────
    MetricSpec(
        name='eventing_subscriber_failures_total',
        metric_type=MetricType.COUNTER,
        help_text='Total eventing.subscriber.failed events.',
        label_keys=('subscriber',),
    ),
    MetricSpec(
        name='eventing_slow_subscribers_total',
        metric_type=MetricType.COUNTER,
        help_text='Total eventing.slow_subscriber events.',
        label_keys=('subscriber',),
    ),
    # ── Reliability ────────────────────────────────────────────────
    MetricSpec(
        name='circuit_breaker_state',
        metric_type=MetricType.GAUGE,
        help_text='Current circuit breaker state per breaker name.',
        label_keys=('breaker',),
    ),
    MetricSpec(
        name='retry_attempts_total',
        metric_type=MetricType.COUNTER,
        help_text='Total retry attempts.',
        label_keys=('policy',),
    ),
    MetricSpec(
        name='retry_exhaustion_total',
        metric_type=MetricType.COUNTER,
        help_text='Total retries that exhausted budget.',
        label_keys=('policy',),
    ),
    # ── Database (placeholder spec — Phase 4 instruments) ──────────
    MetricSpec(
        name='database_query_duration_seconds',
        metric_type=MetricType.HISTOGRAM,
        help_text='Database query duration (Phase 4 instruments).',
        unit='seconds',
        label_keys=('operation',),
        buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0),
    ),
    # ── Communication (placeholder — Phase 7 instruments) ──────────
    MetricSpec(
        name='http_requests_total',
        metric_type=MetricType.COUNTER,
        help_text='Total HTTP requests received (Phase 7 instruments).',
        label_keys=('method', 'status'),
    ),
    MetricSpec(
        name='http_request_duration_seconds',
        metric_type=MetricType.HISTOGRAM,
        help_text='HTTP request duration (Phase 7 instruments).',
        unit='seconds',
        label_keys=('method',),
        buckets=(0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 2.5, 5.0, 10.0),
    ),
    # ── Jobs (placeholder — Phase 6 instruments) ───────────────────
    MetricSpec(
        name='job_duration_seconds',
        metric_type=MetricType.HISTOGRAM,
        help_text='Background job duration (Phase 6 instruments).',
        unit='seconds',
        label_keys=('job_type',),
        buckets=(0.1, 0.5, 1.0, 5.0, 30.0, 60.0, 300.0, 600.0),
    ),
    MetricSpec(
        name='jobs_completed_total',
        metric_type=MetricType.COUNTER,
        help_text='Total jobs completed (Phase 6 instruments).',
        label_keys=('job_type', 'outcome'),
    ),
    # ── DR (Phase 3 D-18 — DR drill reporter) ──────────────────────
    MetricSpec(
        name='dr_drill_runs_total',
        metric_type=MetricType.COUNTER,
        help_text='Total DR drill runs observed (DrObserver).',
        label_keys=('outcome',),
    ),
    # ── DIAG-HTTPS (TW-05) ────────────────────────────────────────
    MetricSpec(
        name='diag_https_traces_total',
        metric_type=MetricType.COUNTER,
        help_text='Total HTTPS traces emitted by the removal-gate logger.',
        label_keys=('endpoint',),
    ),
)


def register_first_impl_metrics(registry: MetricRegistry) -> None:
    """Populate ``registry`` with all first-impl specs (idempotent only first time)."""
    for spec in FIRST_IMPL_METRIC_SPECS:
        if spec.metric_type is MetricType.COUNTER:
            registry.register_counter(spec)
        elif spec.metric_type is MetricType.GAUGE:
            registry.register_gauge(spec)
        else:
            registry.register_histogram(spec)


__all__ = [
    'FIRST_IMPL_METRIC_SPECS',
    'MetricRegistry',
    'register_first_impl_metrics',
]
