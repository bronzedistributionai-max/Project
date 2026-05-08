"""
tests/test_circuit_breaker.py — Unit tests for utils.circuit_breaker.CircuitBreaker.
"""

import time
from utils.circuit_breaker import CircuitBreaker


def make_breaker(max_failures=3, reset_after_seconds=300, on_open=None, on_half_open=None):
    return CircuitBreaker(
        max_failures=max_failures,
        reset_after_seconds=reset_after_seconds,
        on_open=on_open,
        on_half_open=on_half_open,
    )


# ── CLOSED state ─────────────────────────────────────────────────────────────

def test_initial_state_is_closed():
    breaker = make_breaker()
    assert not breaker.is_open


def test_stays_closed_below_max_failures():
    breaker = make_breaker(max_failures=3)
    breaker.record_failure()
    breaker.record_failure()
    assert not breaker.is_open


# ── CLOSED → OPEN ────────────────────────────────────────────────────────────

def test_opens_after_max_failures():
    breaker = make_breaker(max_failures=3)
    for _ in range(3):
        breaker.record_failure()
    assert breaker.is_open


def test_on_open_called_exactly_once():
    calls = []
    breaker = make_breaker(max_failures=2, on_open=lambda: calls.append(1))
    breaker.record_failure()
    breaker.record_failure()  # opens here → on_open called once
    breaker.record_failure()  # already open → on_open NOT called again
    assert calls == [1]


# ── record_success resets to CLOSED ──────────────────────────────────────────

def test_record_success_resets_to_closed():
    breaker = make_breaker(max_failures=3)
    for _ in range(3):
        breaker.record_failure()
    assert breaker.is_open
    breaker.record_success()
    assert not breaker.is_open


def test_record_success_clears_failure_count():
    breaker = make_breaker(max_failures=3)
    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    # Only 1 more failure needed to reach 3 again — but it should be reset to 0
    breaker.record_failure()
    assert not breaker.is_open


# ── OPEN → HALF-OPEN (try_reset) ─────────────────────────────────────────────

def test_try_reset_returns_false_before_timeout():
    breaker = make_breaker(max_failures=2, reset_after_seconds=300)
    breaker.record_failure()
    breaker.record_failure()
    assert not breaker.try_reset()


def test_try_reset_returns_true_after_timeout(monkeypatch):
    import utils.circuit_breaker as cb_module
    real_open_time = time.monotonic()
    breaker = make_breaker(max_failures=2, reset_after_seconds=300)
    breaker.record_failure()
    breaker.record_failure()  # _opened_at ≈ real_open_time
    # Advance monotonic past the 300 s threshold
    monkeypatch.setattr(cb_module.time, 'monotonic', lambda: real_open_time + 302)
    result = breaker.try_reset()
    assert result is True
    assert not breaker.is_open


def test_on_half_open_called_on_timeout(monkeypatch):
    import utils.circuit_breaker as cb_module
    real_monotonic = time.monotonic
    calls = []
    breaker = make_breaker(max_failures=2, reset_after_seconds=300, on_half_open=lambda: calls.append(1))
    breaker.record_failure()
    breaker.record_failure()
    monkeypatch.setattr(cb_module.time, 'monotonic', lambda: real_monotonic() + 301)
    breaker.try_reset()
    assert calls == [1]


# ── HALF-OPEN → CLOSED / OPEN ────────────────────────────────────────────────

def test_half_open_success_closes_circuit(monkeypatch):
    import utils.circuit_breaker as cb_module
    real_monotonic = time.monotonic
    breaker = make_breaker(max_failures=2, reset_after_seconds=300)
    breaker.record_failure()
    breaker.record_failure()
    monkeypatch.setattr(cb_module.time, 'monotonic', lambda: real_monotonic() + 301)
    breaker.try_reset()
    breaker.record_success()
    assert not breaker.is_open


def test_half_open_failure_reopens_circuit(monkeypatch):
    import utils.circuit_breaker as cb_module
    real_monotonic = time.monotonic
    calls = []
    breaker = make_breaker(max_failures=2, reset_after_seconds=300, on_open=lambda: calls.append(1))
    breaker.record_failure()
    breaker.record_failure()
    assert len(calls) == 1  # opened once
    monkeypatch.setattr(cb_module.time, 'monotonic', lambda: real_monotonic() + 301)
    breaker.try_reset()
    assert not breaker.is_open  # half-open = temporarily closed
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.is_open
    assert len(calls) == 2  # on_open called again after re-open
