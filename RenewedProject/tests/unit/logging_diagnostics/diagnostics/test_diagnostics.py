"""Tests for ``logging_diagnostics.diagnostics``."""

from __future__ import annotations

from logging_diagnostics.diagnostics import (
    CollectorRegistry,
    CollectorResult,
    DiagnosticBundleBuilder,
    DiagnosticPayloadBuilder,
)
from logging_diagnostics.errors import DiagnosticCollectorError
from logging_diagnostics.redaction import create_redactor


class _StubCollector:
    def __init__(self, name: str, ok: bool = True, data: dict[str, object] | None = None) -> None:
        self._name = name
        self._ok = ok
        self._data = data or {}

    @property
    def name(self) -> str:
        return self._name

    def collect(self) -> CollectorResult:
        return CollectorResult(name=self._name, ok=self._ok, data=self._data)


class _RaisingCollector:
    @property
    def name(self) -> str:
        return 'raising'

    def collect(self) -> CollectorResult:
        raise RuntimeError('intentional failure')


class TestCollectorRegistry:
    def test_register_and_collect(self) -> None:
        reg = CollectorRegistry()
        reg.register(_StubCollector('a', data={'x': 1}))
        reg.register(_StubCollector('b', data={'y': 2}))
        results = reg.collect_all()
        assert [r.name for r in results] == ['a', 'b']
        assert results[0].data == {'x': 1}
        assert results[1].data == {'y': 2}

    def test_duplicate_registration_raises(self) -> None:
        reg = CollectorRegistry()
        reg.register(_StubCollector('a'))
        try:
            reg.register(_StubCollector('a'))
        except DiagnosticCollectorError:
            pass
        else:
            raise AssertionError('expected DiagnosticCollectorError')

    def test_collector_exception_isolated(self) -> None:
        reg = CollectorRegistry()
        reg.register(_RaisingCollector())
        reg.register(_StubCollector('healthy', data={'ok': True}))
        results = reg.collect_all()
        # Both results returned even though one raised.
        names = [r.name for r in results]
        assert 'raising' in names and 'healthy' in names
        raising = next(r for r in results if r.name == 'raising')
        assert raising.ok is False
        assert 'intentional failure' in (raising.error or '')


class TestDiagnosticPayloadBuilder:
    def test_build_payload_redacts_data(self) -> None:
        reg = CollectorRegistry()
        reg.register(_StubCollector('a', data={'password': 'leak', 'count': 7}))
        builder = DiagnosticPayloadBuilder(reg, create_redactor())
        payload = builder.build()
        assert payload.collectors['a']['data']['password'] == '<redacted>'
        assert payload.collectors['a']['data']['count'] == 7

    def test_failed_collectors_listed(self) -> None:
        reg = CollectorRegistry()
        reg.register(_RaisingCollector())
        builder = DiagnosticPayloadBuilder(reg, create_redactor())
        payload = builder.build()
        assert 'raising' in payload.failed_collectors


class TestDiagnosticBundleBuilder:
    def test_bundle_aggregates_payload(self) -> None:
        reg = CollectorRegistry()
        reg.register(_StubCollector('a', data={'k': 1}))
        payload_builder = DiagnosticPayloadBuilder(reg, create_redactor())
        builder = DiagnosticBundleBuilder(payload_builder)
        bundle = builder.build(
            log_tail=[{'event': 'x'}],
            metrics_text='# HELP foo\n',
            health_summary={'overall': 'healthy'},
            bootstrap_state='ready',
            sentry_state='active',
        )
        assert bundle.payload.collectors['a']['data']['k'] == 1
        assert bundle.log_tail == [{'event': 'x'}]
        assert bundle.bootstrap_state == 'ready'
        assert bundle.sentry_state == 'active'
