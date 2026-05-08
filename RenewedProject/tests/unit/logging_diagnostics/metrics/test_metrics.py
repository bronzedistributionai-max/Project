"""Tests for ``logging_diagnostics.metrics``."""

from __future__ import annotations

import pytest

from logging_diagnostics.errors import MetricRegistryError, MetricSpecInvalidError
from logging_diagnostics.metrics import (
    FIRST_IMPL_METRIC_SPECS,
    MetricRegistry,
    MetricSpec,
    MetricType,
    OpenMetricsRenderer,
    register_first_impl_metrics,
)


class TestMetricSpec:
    def test_invalid_name_raises(self) -> None:
        with pytest.raises(MetricSpecInvalidError):
            MetricSpec(name='', metric_type=MetricType.COUNTER, help_text='x')

    def test_histogram_requires_buckets(self) -> None:
        with pytest.raises(MetricSpecInvalidError):
            MetricSpec(name='x', metric_type=MetricType.HISTOGRAM, help_text='x', buckets=())

    def test_histogram_unsorted_buckets_rejected(self) -> None:
        with pytest.raises(MetricSpecInvalidError):
            MetricSpec(
                name='x',
                metric_type=MetricType.HISTOGRAM,
                help_text='x',
                buckets=(1.0, 0.5),
            )


class TestMetricRegistry:
    def test_first_impl_count(self) -> None:
        registry = MetricRegistry()
        register_first_impl_metrics(registry)
        # D-09: ~20 metrics. Verify count matches the FIRST_IMPL_METRIC_SPECS table.
        assert len(registry.names()) == len(FIRST_IMPL_METRIC_SPECS)

    def test_counter_increment(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(
            name='c', metric_type=MetricType.COUNTER, help_text='x', label_keys=('k',)
        )
        c = registry.register_counter(spec)
        c.increment(labels={'k': 'v'})
        c.increment(labels={'k': 'v'}, by=2)
        snapshot = c.snapshot()
        assert snapshot[(('k', 'v'),)] == 3

    def test_gauge_set(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(name='g', metric_type=MetricType.GAUGE, help_text='x')
        g = registry.register_gauge(spec)
        g.set(7.5)
        assert g.snapshot()[()] == 7.5

    def test_histogram_observe(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(
            name='h',
            metric_type=MetricType.HISTOGRAM,
            help_text='x',
            buckets=(0.1, 0.5, 1.0),
        )
        h = registry.register_histogram(spec)
        h.observe(0.05)
        h.observe(0.6)
        snapshot = h.snapshot()
        entry = snapshot[()]
        assert entry['count'] == 2
        assert entry['sum'] == pytest.approx(0.65)
        assert entry['buckets'][0.1] == 1
        assert entry['buckets'][0.5] == 1
        assert entry['buckets'][1.0] == 2

    def test_label_mismatch_rejected(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(
            name='c', metric_type=MetricType.COUNTER, help_text='x', label_keys=('a',)
        )
        c = registry.register_counter(spec)
        with pytest.raises(MetricSpecInvalidError):
            c.increment(labels={'wrong': 'v'})

    def test_duplicate_name_raises(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(name='x', metric_type=MetricType.COUNTER, help_text='x')
        registry.register_counter(spec)
        with pytest.raises(MetricRegistryError):
            registry.register_counter(spec)


class TestOpenMetricsRenderer:
    def test_renders_help_type_lines(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(name='c', metric_type=MetricType.COUNTER, help_text='Test counter')
        c = registry.register_counter(spec)
        c.increment()
        renderer = OpenMetricsRenderer(registry)
        text = renderer.render()
        assert '# HELP c Test counter' in text
        assert '# TYPE c counter' in text
        assert 'c 1' in text
        assert text.endswith('# EOF\n')

    def test_renders_labels(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(
            name='c',
            metric_type=MetricType.COUNTER,
            help_text='x',
            label_keys=('k',),
        )
        c = registry.register_counter(spec)
        c.increment(labels={'k': 'v'})
        text = OpenMetricsRenderer(registry).render()
        assert 'c{k="v"} 1' in text

    def test_renders_histogram(self) -> None:
        registry = MetricRegistry()
        spec = MetricSpec(
            name='h',
            metric_type=MetricType.HISTOGRAM,
            help_text='x',
            buckets=(0.5, 1.0),
        )
        h = registry.register_histogram(spec)
        h.observe(0.3)
        h.observe(0.8)
        text = OpenMetricsRenderer(registry).render()
        assert 'h_bucket{le="0.5"} 1' in text
        assert 'h_bucket{le="1"} 2' in text
        assert 'h_bucket{le="+Inf"} 2' in text
        assert 'h_count 2' in text
