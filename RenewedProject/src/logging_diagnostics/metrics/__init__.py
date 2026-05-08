"""``metrics/`` — MetricRegistry + OpenMetricsRenderer + ~20 first-impl specs.

Per Logging Blueprint §14 + Phase 3 D-09 (Phase 3 = framework + spec
catalogue; concrete instrumentation per phase).
"""

from __future__ import annotations

from logging_diagnostics.metrics.metric_registry import (
    FIRST_IMPL_METRIC_SPECS,
    MetricRegistry,
    register_first_impl_metrics,
)
from logging_diagnostics.metrics.metric_spec import (
    CounterMetric,
    GaugeMetric,
    HistogramMetric,
    MetricSpec,
    MetricType,
)
from logging_diagnostics.metrics.openmetrics_renderer import OpenMetricsRenderer

__all__ = [
    'FIRST_IMPL_METRIC_SPECS',
    'CounterMetric',
    'GaugeMetric',
    'HistogramMetric',
    'MetricRegistry',
    'MetricSpec',
    'MetricType',
    'OpenMetricsRenderer',
    'register_first_impl_metrics',
]
