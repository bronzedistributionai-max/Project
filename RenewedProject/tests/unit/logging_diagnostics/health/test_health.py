"""Tests for ``logging_diagnostics.health``."""

from __future__ import annotations

from logging_diagnostics.health import (
    HealthAssessor,
    HealthCheckResult,
    HealthStatus,
)


class _StubCheck:
    def __init__(self, name: str, status: HealthStatus, detail: str = '') -> None:
        self._name = name
        self._status = status
        self._detail = detail

    @property
    def name(self) -> str:
        return self._name

    def check(self) -> HealthCheckResult:
        return HealthCheckResult(name=self._name, status=self._status, detail=self._detail)


class _RaisingCheck:
    @property
    def name(self) -> str:
        return 'raising'

    def check(self) -> HealthCheckResult:
        raise RuntimeError('boom')


class TestHealthStatus:
    def test_severity_ordering(self) -> None:
        assert HealthStatus.UNKNOWN.severity < HealthStatus.UNHEALTHY.severity
        assert HealthStatus.UNHEALTHY.severity < HealthStatus.DEGRADED.severity
        assert HealthStatus.DEGRADED.severity < HealthStatus.STARTING.severity
        assert HealthStatus.STARTING.severity < HealthStatus.HEALTHY.severity


class TestHealthAssessor:
    def test_empty_assessor_unknown(self) -> None:
        a = HealthAssessor()
        summary = a.summarize()
        assert summary.overall is HealthStatus.UNKNOWN
        assert summary.checks == []

    def test_summary_picks_worst(self) -> None:
        a = HealthAssessor()
        a.register(_StubCheck('a', HealthStatus.HEALTHY))
        a.register(_StubCheck('b', HealthStatus.DEGRADED))
        a.register(_StubCheck('c', HealthStatus.HEALTHY))
        summary = a.summarize()
        assert summary.overall is HealthStatus.DEGRADED

    def test_unhealthy_dominates(self) -> None:
        a = HealthAssessor()
        a.register(_StubCheck('a', HealthStatus.HEALTHY))
        a.register(_StubCheck('b', HealthStatus.UNHEALTHY))
        summary = a.summarize()
        assert summary.overall is HealthStatus.UNHEALTHY

    def test_raising_check_becomes_unhealthy(self) -> None:
        a = HealthAssessor()
        a.register(_RaisingCheck())
        summary = a.summarize()
        # Worst-case wins.
        assert summary.overall is HealthStatus.UNHEALTHY
        result = next(r for r in summary.checks if r.name == 'raising')
        assert 'boom' in result.detail
