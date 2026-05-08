"""``MetricSpec`` + concrete metric types (Counter / Gauge / Histogram).

Per Logging Blueprint §14 + Phase 3 D-09 (~20 first-impl metrics; ships
the framework + spec types).

Metrics are deliberately simple:
- ``Counter``   — monotonically-increasing integer, with optional labels.
- ``Gauge``     — point-in-time numeric value (int or float).
- ``Histogram`` — bucketed distribution with predefined boundaries.

Labels are a sorted-tuple key (``frozenset`` of ``(label, value)`` pairs).
The OpenMetrics text format expects each unique label tuple to appear
on its own line; ``MetricRegistry.snapshot()`` emits that shape.
"""

from __future__ import annotations

import enum
import threading
from dataclasses import dataclass, field
from typing import Any

from logging_diagnostics.errors import MetricSpecInvalidError


class MetricType(enum.Enum):
    """OpenMetrics metric type."""

    COUNTER = 'counter'
    GAUGE = 'gauge'
    HISTOGRAM = 'histogram'


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """Static metric definition.

    Args:
        name: Unique metric name (snake_case, ASCII).
        metric_type: One of ``Counter`` / ``Gauge`` / ``Histogram``.
        help_text: Short description (rendered as ``# HELP`` line).
        unit: Optional OpenMetrics unit (e.g. ``'seconds'`` / ``'bytes'``).
        label_keys: Allowed label keys; tuples passed to ``observe`` MUST
            use this exact key set (order-insensitive).
        buckets: For histograms only — sorted upper bounds.
    """

    name: str
    metric_type: MetricType
    help_text: str
    unit: str | None = None
    label_keys: tuple[str, ...] = ()
    buckets: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if not self.name or not self.name.replace('_', '').replace(':', '').isalnum():
            raise MetricSpecInvalidError(f'metric name {self.name!r} must be alphanumeric_')
        if self.metric_type is MetricType.HISTOGRAM and not self.buckets:
            raise MetricSpecInvalidError(
                f'histogram {self.name!r} must declare at least one bucket'
            )
        if self.buckets and list(self.buckets) != sorted(self.buckets):
            raise MetricSpecInvalidError(f'histogram {self.name!r} buckets must be sorted')


_LabelKey = tuple[tuple[str, str], ...]


def _normalize_labels(spec: MetricSpec, labels: dict[str, str] | None) -> _LabelKey:
    """Convert a label dict to a sorted-tuple key + validate."""
    if labels is None:
        labels = {}
    expected = set(spec.label_keys)
    given = set(labels.keys())
    if given != expected:
        raise MetricSpecInvalidError(
            f'metric {spec.name!r} labels mismatch: expected {sorted(expected)}, got {sorted(given)}'
        )
    return tuple(sorted(labels.items()))


@dataclass(slots=True)
class CounterMetric:
    """Counter — monotonically-increasing integer."""

    spec: MetricSpec
    _values: dict[_LabelKey, int] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def increment(self, *, labels: dict[str, str] | None = None, by: int = 1) -> None:
        if by < 0:
            raise MetricSpecInvalidError('counter increment must be non-negative')
        key = _normalize_labels(self.spec, labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0) + by

    def snapshot(self) -> dict[_LabelKey, int]:
        with self._lock:
            return dict(self._values)


@dataclass(slots=True)
class GaugeMetric:
    """Gauge — point-in-time numeric value."""

    spec: MetricSpec
    _values: dict[_LabelKey, float] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def set(self, value: float, *, labels: dict[str, str] | None = None) -> None:
        key = _normalize_labels(self.spec, labels)
        with self._lock:
            self._values[key] = float(value)

    def increment(self, by: float = 1.0, *, labels: dict[str, str] | None = None) -> None:
        key = _normalize_labels(self.spec, labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + by

    def snapshot(self) -> dict[_LabelKey, float]:
        with self._lock:
            return dict(self._values)


@dataclass(slots=True)
class HistogramMetric:
    """Histogram — bucketed distribution.

    Per-label-tuple state holds:
    - bucket counts (cumulative, by ascending bucket bound).
    - sum of observed values.
    - count of observations.
    """

    spec: MetricSpec
    _bucket_counts: dict[_LabelKey, dict[float, int]] = field(default_factory=dict)
    _sums: dict[_LabelKey, float] = field(default_factory=dict)
    _counts: dict[_LabelKey, int] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def observe(self, value: float, *, labels: dict[str, str] | None = None) -> None:
        key = _normalize_labels(self.spec, labels)
        with self._lock:
            buckets = self._bucket_counts.setdefault(key, {bound: 0 for bound in self.spec.buckets})
            for bound in self.spec.buckets:
                if value <= bound:
                    buckets[bound] += 1
            self._sums[key] = self._sums.get(key, 0.0) + value
            self._counts[key] = self._counts.get(key, 0) + 1

    def snapshot(self) -> dict[_LabelKey, dict[str, Any]]:
        with self._lock:
            return {
                key: {
                    'buckets': dict(buckets),
                    'sum': self._sums.get(key, 0.0),
                    'count': self._counts.get(key, 0),
                }
                for key, buckets in self._bucket_counts.items()
            }


__all__ = [
    'CounterMetric',
    'GaugeMetric',
    'HistogramMetric',
    'MetricSpec',
    'MetricType',
]
