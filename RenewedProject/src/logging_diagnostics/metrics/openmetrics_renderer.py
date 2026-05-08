"""``OpenMetricsRenderer`` — text-format renderer for ``GET /metrics``.

Per Logging Blueprint §14 + OpenMetrics 1.0 spec.

Output format example::

    # HELP logging_records_emitted_total Total LogRecords dispatched to sinks.
    # TYPE logging_records_emitted_total counter
    logging_records_emitted_total{level="INFO",scope="database"} 42
    logging_records_emitted_total{level="ERROR",scope="communication"} 3

The renderer is deterministic — sorted by metric name; within a metric,
sorted by label-tuple. This produces stable diffs in tests.
"""

from __future__ import annotations

from io import StringIO

from logging_diagnostics.metrics.metric_registry import MetricRegistry
from logging_diagnostics.metrics.metric_spec import (
    CounterMetric,
    GaugeMetric,
    HistogramMetric,
    MetricSpec,
    MetricType,
)


def _render_labels(label_tuple: tuple[tuple[str, str], ...]) -> str:
    if not label_tuple:
        return ''
    parts = ','.join(f'{k}="{_escape(v)}"' for k, v in label_tuple)
    return '{' + parts + '}'


def _escape(value: str) -> str:
    return value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def _render_help_type(spec: MetricSpec, out: StringIO) -> None:
    out.write(f'# HELP {spec.name} {spec.help_text}\n')
    out.write(f'# TYPE {spec.name} {spec.metric_type.value}\n')
    if spec.unit:
        out.write(f'# UNIT {spec.name} {spec.unit}\n')


def _render_counter(metric: CounterMetric, out: StringIO) -> None:
    _render_help_type(metric.spec, out)
    snapshot = metric.snapshot()
    for key in sorted(snapshot.keys()):
        out.write(f'{metric.spec.name}{_render_labels(key)} {snapshot[key]}\n')


def _render_gauge(metric: GaugeMetric, out: StringIO) -> None:
    _render_help_type(metric.spec, out)
    snapshot = metric.snapshot()
    for key in sorted(snapshot.keys()):
        out.write(f'{metric.spec.name}{_render_labels(key)} {snapshot[key]}\n')


def _render_histogram(metric: HistogramMetric, out: StringIO) -> None:
    _render_help_type(metric.spec, out)
    snapshot = metric.snapshot()
    for key in sorted(snapshot.keys()):
        entry = snapshot[key]
        # Per OpenMetrics, histogram lines:
        # <name>_bucket{...,le="<bound>"} <count>
        # <name>_sum{...} <sum>
        # <name>_count{...} <count>
        for bound in metric.spec.buckets:
            le_label_tuple = (*key, ('le', _format_bound(bound)))
            count = entry['buckets'].get(bound, 0)
            out.write(f'{metric.spec.name}_bucket{_render_labels(le_label_tuple)} {count}\n')
        # +Inf bucket = total count.
        plus_inf_tuple = (*key, ('le', '+Inf'))
        out.write(f'{metric.spec.name}_bucket{_render_labels(plus_inf_tuple)} {entry["count"]}\n')
        out.write(f'{metric.spec.name}_sum{_render_labels(key)} {entry["sum"]}\n')
        out.write(f'{metric.spec.name}_count{_render_labels(key)} {entry["count"]}\n')


def _format_bound(bound: float) -> str:
    """Format a histogram bucket bound (avoid trailing zeros)."""
    if bound == int(bound):
        return str(int(bound))
    return str(bound)


class OpenMetricsRenderer:
    """Render the entire registry as OpenMetrics text."""

    def __init__(self, registry: MetricRegistry) -> None:
        self._registry = registry

    def render(self) -> str:
        out = StringIO()
        for spec in self._registry.all_specs():
            if spec.metric_type is MetricType.COUNTER:
                _render_counter(self._registry.counter(spec.name), out)
            elif spec.metric_type is MetricType.GAUGE:
                _render_gauge(self._registry.gauge(spec.name), out)
            else:
                _render_histogram(self._registry.histogram(spec.name), out)
        # OpenMetrics 1.0 spec requires the trailing EOF marker.
        out.write('# EOF\n')
        return out.getvalue()


__all__ = ['OpenMetricsRenderer']
