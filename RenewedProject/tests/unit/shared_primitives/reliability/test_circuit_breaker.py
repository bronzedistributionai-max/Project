"""Tests for ``CircuitBreaker`` state machine + ``BreakerRegistry``.

Coverage:
- CLOSED → OPEN after failure threshold.
- OPEN raises CircuitOpenError immediately.
- OPEN → HALF_OPEN after recovery_timeout.
- HALF_OPEN probe success → CLOSED.
- HALF_OPEN probe failure → back to OPEN.
- H-3 atomic snapshot (state + counters consistent).
- Manual reset.
- BreakerRegistry: closed-list, named lookup, no duplicates.
"""

from __future__ import annotations

import time

import pytest

from shared_primitives.reliability import (
    BreakerNotRegisteredError,
    BreakerRegistry,
    BreakerState,
    CircuitBreaker,
    CircuitOpenError,
    DuplicateBreakerNameError,
)
from shared_primitives.reliability.circuit_breaker import CircuitBreakerSettings

# -------------------------------------------------------------------- #
# CircuitBreaker state transitions
# -------------------------------------------------------------------- #


def _make_breaker(
    failure_threshold: int = 3,
    recovery_timeout_seconds: float = 0.05,
    half_open_probe_count: int = 1,
) -> CircuitBreaker:
    return CircuitBreaker(
        name='test.breaker',
        settings=CircuitBreakerSettings(
            failure_threshold=failure_threshold,
            recovery_timeout_seconds=recovery_timeout_seconds,
            half_open_probe_count=half_open_probe_count,
        ),
        event_publisher=None,
    )


def _failing_op(message: str = 'fail'):
    def _op() -> None:
        raise RuntimeError(message)

    return _op


def _succeeding_op(value: object = 'ok'):
    def _op() -> object:
        return value

    return _op


def test_breaker_starts_closed():
    breaker = _make_breaker()
    assert breaker.state() is BreakerState.CLOSED


def test_breaker_opens_after_threshold_failures():
    breaker = _make_breaker(failure_threshold=3)
    for _ in range(3):
        with pytest.raises(RuntimeError):
            breaker.execute(_failing_op())
    assert breaker.state() is BreakerState.OPEN


def test_breaker_open_rejects_with_circuit_open_error():
    breaker = _make_breaker(failure_threshold=2)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            breaker.execute(_failing_op())

    with pytest.raises(CircuitOpenError):
        breaker.execute(_succeeding_op('would-be-success'))


def test_breaker_open_to_half_open_after_recovery_timeout():
    breaker = _make_breaker(failure_threshold=2, recovery_timeout_seconds=0.05)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            breaker.execute(_failing_op())
    assert breaker.state() is BreakerState.OPEN

    # Wait past recovery timeout.
    time.sleep(0.06)
    # Next call triggers HALF_OPEN probe; if it succeeds → CLOSED.
    result = breaker.execute(_succeeding_op('recovered'))
    assert result == 'recovered'
    assert breaker.state() is BreakerState.CLOSED


def test_breaker_half_open_failure_returns_to_open():
    breaker = _make_breaker(failure_threshold=2, recovery_timeout_seconds=0.05)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            breaker.execute(_failing_op())

    time.sleep(0.06)
    # HALF_OPEN probe fails → back to OPEN.
    with pytest.raises(RuntimeError):
        breaker.execute(_failing_op('probe-fail'))
    assert breaker.state() is BreakerState.OPEN


def test_breaker_resets_consecutive_failures_on_success():
    breaker = _make_breaker(failure_threshold=3)
    with pytest.raises(RuntimeError):
        breaker.execute(_failing_op())
    breaker.execute(_succeeding_op())  # Resets the counter.
    assert breaker.state() is BreakerState.CLOSED
    assert breaker.snapshot().consecutive_failures == 0


def test_breaker_snapshot_atomic():
    """H-3 invariant: snapshot returns consistent (state + counters)."""
    breaker = _make_breaker(failure_threshold=2)
    with pytest.raises(RuntimeError):
        breaker.execute(_failing_op())

    snapshot = breaker.snapshot()
    assert snapshot.name == 'test.breaker'
    assert snapshot.state is BreakerState.CLOSED
    assert snapshot.consecutive_failures == 1
    assert snapshot.opened_at_monotonic is None


def test_breaker_manual_reset():
    breaker = _make_breaker(failure_threshold=2)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            breaker.execute(_failing_op())
    assert breaker.state() is BreakerState.OPEN

    breaker.reset()
    assert breaker.state() is BreakerState.CLOSED
    assert breaker.snapshot().consecutive_failures == 0
    assert breaker.snapshot().opened_at_monotonic is None


def test_breaker_requires_non_empty_name():
    with pytest.raises(ValueError):
        CircuitBreaker(name='')


# -------------------------------------------------------------------- #
# BreakerRegistry
# -------------------------------------------------------------------- #


def test_registry_register_and_get():
    registry = BreakerRegistry()
    breaker = registry.register_named('cycle.notification')
    assert registry.get('cycle.notification') is breaker


def test_registry_duplicate_name_raises():
    registry = BreakerRegistry()
    registry.register_named('comm.rpc_default')
    with pytest.raises(DuplicateBreakerNameError):
        registry.register_named('comm.rpc_default')


def test_registry_unknown_name_raises():
    registry = BreakerRegistry()
    with pytest.raises(BreakerNotRegisteredError):
        registry.get('non.existent')


def test_registry_snapshot_returns_all_breakers():
    registry = BreakerRegistry()
    registry.register_named('cycle.notification')
    registry.register_named('comm.rpc_default')
    snapshot = registry.snapshot()
    assert len(snapshot) == 2
    names = {s.name for s in snapshot}
    assert names == {'cycle.notification', 'comm.rpc_default'}
