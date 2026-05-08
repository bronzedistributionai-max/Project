"""Batch 10 — AuthenticationError must not trip the circuit breaker.

Post-campaign gap: scheduler's `except Exception` called
`breaker.record_failure()` on every error — including a permanent
`AuthenticationError` from api_client on HTTP 401/403. After
max_failures cycles the breaker opened for its cooldown window and
the scheduler went dark instead of surfacing "token expired".

The fix: short-circuit the except block on `AuthenticationError` —
Sentry + error log still record it, but `record_failure()` is skipped
so the next cycle retries the moment the user rotates the token.
"""

from __future__ import annotations

import inspect
import queue

import pytest

from modules import scheduler
from utils.exceptions import AuthenticationError


@pytest.fixture
def _wired_notification_queue(monkeypatch):
    """Scheduler needs a notification_queue to reach the try/except."""
    q: queue.Queue = queue.Queue()
    monkeypatch.setattr(scheduler, '_notification_queue', q)
    return q


def _fresh_breaker(monkeypatch):
    """Replace the module-level breaker with a pristine one so
    `_count` starts at 0 for each test regardless of suite order."""
    from utils.circuit_breaker import CircuitBreaker
    b = CircuitBreaker(max_failures=3, reset_after_seconds=300)
    monkeypatch.setattr(scheduler, 'breaker', b)
    return b


# ── 10.1 — AuthenticationError does not increment the breaker ─────────
def test_auth_error_does_not_call_record_failure(
    _wired_notification_queue, monkeypatch
):
    b = _fresh_breaker(monkeypatch)

    def _raise_auth(_q):
        raise AuthenticationError('HTTP 401: token expired')

    monkeypatch.setattr(scheduler.logic, 'run_check_cycle', _raise_auth)

    # Run three cycles — pre-fix this would have opened the breaker.
    for _ in range(3):
        scheduler.run_protected_cycle()

    assert b._count == 0, (
        'AuthenticationError must not increment the breaker — '
        'batch-10 regressed.'
    )
    assert not b.is_open, 'breaker must stay closed on auth errors.'


# ── 10.2 — Non-auth errors still increment the breaker ────────────────
def test_non_auth_error_still_records_failure(
    _wired_notification_queue, monkeypatch
):
    b = _fresh_breaker(monkeypatch)

    def _raise_runtime(_q):
        raise RuntimeError('network down')

    monkeypatch.setattr(scheduler.logic, 'run_check_cycle', _raise_runtime)

    scheduler.run_protected_cycle()
    assert b._count == 1, (
        'Non-auth errors must still count toward the breaker.'
    )

    scheduler.run_protected_cycle()
    scheduler.run_protected_cycle()
    assert b.is_open, (
        'Breaker must open after max_failures non-auth errors.'
    )


# ── 10.3 — Auth errors still reach Sentry via _capture_scheduler_exception
def test_auth_error_is_captured_by_sentry_hook(
    _wired_notification_queue, monkeypatch
):
    _fresh_breaker(monkeypatch)
    captured: list = []

    def _spy(exc, *, job):
        captured.append((type(exc).__name__, job))

    monkeypatch.setattr(scheduler, '_capture_scheduler_exception', _spy)

    def _raise_auth(_q):
        raise AuthenticationError('HTTP 403: bad token')

    monkeypatch.setattr(scheduler.logic, 'run_check_cycle', _raise_auth)

    scheduler.run_protected_cycle()

    assert captured == [('AuthenticationError', scheduler._JOB_ID)], (
        'AuthenticationError must still reach the Sentry capture hook — '
        'we only skip record_failure(), not observability.'
    )


# ── 10.4 — Source-level guard so the isinstance check survives refactors
def test_run_cycle_source_short_circuits_auth_error():
    import re

    src = inspect.getsource(scheduler._run_cycle_body)
    # Strip the docstring + comments so "record_failure" references inside
    # them don't throw off the ordering check.
    body = re.sub(r'""".*?"""', '', src, count=1, flags=re.DOTALL)
    body = '\n'.join(
        line for line in body.splitlines()
        if not line.lstrip().startswith('#')
    )

    assert 'AuthenticationError' in body, (
        '_run_cycle_body must reference AuthenticationError for the '
        'breaker short-circuit — batch-10 regressed.'
    )
    auth_idx = body.index('AuthenticationError')
    rf_idx = body.index('record_failure')
    assert auth_idx < rf_idx, (
        'isinstance(exc, AuthenticationError) must short-circuit BEFORE '
        'breaker.record_failure() — otherwise the skip never fires.'
    )
