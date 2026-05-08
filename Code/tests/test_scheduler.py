"""
tests/test_scheduler.py — Integration smoke tests for modules.scheduler.
"""

import os
import sys
import queue
import time

sys.path.insert(0, os.path.abspath('.'))

import pytest
from modules import database, scheduler
import modules.logic


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def mock_run_logic(monkeypatch):
    """Stub out run_check_cycle to avoid needing real cases data."""
    calls = []
    monkeypatch.setattr(modules.logic, 'run_check_cycle', lambda q: calls.append(1))
    return calls


@pytest.fixture(autouse=True)
def db_and_cleanup(tmp_path):
    """Initialize database once and ensure scheduler is stopped after each test.

    VALIDATION UPDATE (2026-04-17): pass an explicit ``db_path`` so the
    conftest ``_prevent_prod_db_usage`` guard doesn't intercept. Without
    this, the test was silently mutating the developer's real DB at
    %LOCALAPPDATA%\\TrademarkMonitor\\data\\app.db — the exact scenario
    the TST-01 guard was installed to prevent.

    Also seed the default settings since a fresh DB has no
    ``check_interval_minutes`` row, which scheduler.start() reads.
    """
    database.initialize(db_path=tmp_path / 'scheduler_test.db')
    from modules import settings_db
    settings_db.insert_defaults()
    yield
    scheduler.stop()


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_init_sets_initialized_flag():
    q = queue.Queue()
    assert not scheduler._initialized
    scheduler.init(q)
    assert scheduler._initialized


def test_stop_clears_initialized_flag():
    q = queue.Queue()
    scheduler.init(q)
    scheduler.stop()
    assert not scheduler._initialized


def test_duplicate_init_does_not_double_subscribe(caplog):
    """Second call to init() must be ignored — no duplicate subscriptions."""
    import logging
    q = queue.Queue()
    scheduler.init(q)
    with caplog.at_level(logging.WARNING, logger='modules.scheduler'):
        scheduler.init(q)  # duplicate call
    assert any('already initialized' in r.message for r in caplog.records)
    assert scheduler._initialized


def test_start_and_stop_do_not_raise():
    """Smoke test: init/start/stop must not raise exceptions."""
    q = queue.Queue()
    scheduler.init(q)
    scheduler.start()
    time.sleep(0.2)
    scheduler.stop()


# ── error.md #28 — disk-usage probe transitions ────────────────────────
def test_disk_usage_check_publishes_warn_on_crossing_threshold(monkeypatch):
    """When free-space drops below the WARN threshold,
    ``DB_HEALTH_DEGRADED`` must fire with a payload identifying the
    level. The transition-tracking state then must suppress a re-emit
    while the level is unchanged — a steady-state low-disk situation
    shouldn't spam the event bus every 24 hours."""
    import shutil
    from utils.setting_keys import Events

    captured: list = []

    def fake_publish(name, payload=None):
        captured.append((name, payload))

    import utils.event_bus as eb
    monkeypatch.setattr(eb, 'publish', fake_publish)

    fake_usage = shutil._ntuple_diskusage(
        total=100_000, used=85_000, free=15_000,
    )
    monkeypatch.setattr(shutil, 'disk_usage', lambda _p: fake_usage)
    scheduler._last_disk_usage_level = 'ok'

    scheduler._run_disk_usage_check()
    warn_events = [
        p for (e, p) in captured
        if e == Events.DB_HEALTH_DEGRADED
    ]
    assert len(warn_events) == 1, (
        f'expected exactly one DB_HEALTH_DEGRADED event, got {captured}'
    )
    assert warn_events[0]['reason'] == 'disk_usage_warn'
    assert warn_events[0]['free_fraction'] == pytest.approx(0.15, abs=0.01)

    # Second call while still in WARN: must NOT re-emit.
    captured.clear()
    scheduler._run_disk_usage_check()
    assert captured == [], 'WARN re-emitted while still in WARN state'


def test_disk_usage_check_keeps_emitting_critical(monkeypatch):
    """CRITICAL re-emits on every tick because a stuck alarm banner
    is the lesser evil compared to an operator missing the warning
    due to a self-clearing banner."""
    import shutil
    from utils.setting_keys import Events

    captured: list = []

    def fake_publish(name, payload=None):
        captured.append((name, payload))

    import utils.event_bus as eb
    monkeypatch.setattr(eb, 'publish', fake_publish)

    fake_usage = shutil._ntuple_diskusage(
        total=100_000, used=98_000, free=2_000,
    )
    monkeypatch.setattr(shutil, 'disk_usage', lambda _p: fake_usage)
    scheduler._last_disk_usage_level = 'ok'

    scheduler._run_disk_usage_check()
    scheduler._run_disk_usage_check()
    scheduler._run_disk_usage_check()
    critical = [
        p for (e, p) in captured
        if e == Events.DB_HEALTH_DEGRADED
        and p and p.get('reason') == 'disk_usage_critical'
    ]
    assert len(critical) == 3, (
        f'CRITICAL must re-emit every tick, got {len(critical)} events'
    )


# ── F-31 (2026-04-19) — _run_cycle_lock swap during active cycle ─────────
def test_F31_run_cycle_lock_snapshot_survives_init_rebind(monkeypatch):
    """F-31: an init() that rebinds ``_run_cycle_lock`` while a worker
    holds the OLD lock must NOT cause RuntimeError on the worker's
    finally-release.

    Pre-fix: ``run_protected_cycle`` looked up ``_run_cycle_lock`` again
    inside ``finally:`` — Python late-binding fetched the NEW lock that
    init() just installed → release() raised RuntimeError because the
    new lock was never acquired.

    Post-fix: the function snapshots the lock object locally before the
    acquire, so the same instance is released regardless of any global
    rebind that happened in between. We assert by:
        1. Acquiring the OLD lock manually (simulates worker mid-cycle).
        2. Calling ``init()`` which rebinds ``_run_cycle_lock``.
        3. Stubbing ``_run_cycle_body`` to no-op so the test stays fast.
        4. Calling ``run_protected_cycle()`` — the inner non-blocking
           acquire of the OLD lock fails (we hold it), so the function
           returns early WITHOUT releasing → no race here. The race we
           guard against is the inverse — release() targeting the wrong
           object. We simulate that by hijacking the global mid-cycle.
    """
    import threading as _th

    # Stub out body so cycle is fast + side-effect-free
    monkeypatch.setattr(scheduler, '_run_cycle_body', lambda: None)

    # Capture the lock instance the cycle acquires by intercepting acquire
    acquired_locks: list = []
    original_lock = scheduler._run_cycle_lock

    class _SpyLock:
        """Thin wrapper that records who acquired it + delegates to a real Lock."""
        def __init__(self) -> None:
            self._inner = _th.Lock()
            self.acquire_count = 0
            self.release_count = 0

        def acquire(self, blocking=True, timeout=-1):
            ok = self._inner.acquire(blocking=blocking, timeout=timeout)
            if ok:
                self.acquire_count += 1
                acquired_locks.append(self)
            return ok

        def release(self):
            self.release_count += 1
            self._inner.release()

    spy = _SpyLock()
    scheduler._run_cycle_lock = spy
    try:
        # Start a cycle — this acquires `spy`
        # but we'll inject a mid-cycle rebind via the body stub
        rebind_applied = []

        def _body_swap_lock():
            # Simulate init() running concurrently and rebinding the global
            scheduler._run_cycle_lock = _th.Lock()
            rebind_applied.append(True)

        monkeypatch.setattr(scheduler, '_run_cycle_body', _body_swap_lock)

        # Pre-fix: this would raise RuntimeError on the finally-release
        # because the global was rebound mid-cycle.
        # Post-fix: the local snapshot ensures spy.release() is called.
        scheduler.run_protected_cycle()

        assert rebind_applied == [True], (
            'F-31 test setup: body stub did not run as expected.'
        )
        assert spy.acquire_count == 1, (
            f'F-31: expected the spy lock to be acquired once, got '
            f'{spy.acquire_count}.'
        )
        assert spy.release_count == 1, (
            f'F-31 regressed: expected spy.release_count=1 (the cycle '
            f'must release the SAME lock it acquired), got '
            f'{spy.release_count}. Pre-fix the release would target the '
            f'rebound NEW lock and raise RuntimeError instead.'
        )
    finally:
        # Restore the original module-level lock
        scheduler._run_cycle_lock = original_lock


def test_F31_concurrent_acquire_returns_early_safely(monkeypatch):
    """F-31 companion: when the lock is already held (real concurrent
    cycle scenario), run_protected_cycle must return early without
    touching release."""
    import threading as _th

    monkeypatch.setattr(scheduler, '_run_cycle_body', lambda: None)

    holder_lock = _th.Lock()
    holder_lock.acquire()  # simulate another cycle in-flight
    original = scheduler._run_cycle_lock
    scheduler._run_cycle_lock = holder_lock
    try:
        # acquire(blocking=False) will fail → early return, no release call
        scheduler.run_protected_cycle()
        # If we reach here without exception, the early-return path is sound.
    finally:
        holder_lock.release()
        scheduler._run_cycle_lock = original


# ── F-31b (2026-04-19) — state reset on init() ───────────────────────────
def test_F31b_init_resets_breaker_to_closed():
    """F-31b: a previous lifecycle's OPEN breaker must NOT survive
    init(). Pre-fix: breaker stuck OPEN blocked the fresh scheduler's
    first ``reset_after_seconds`` worth of cycles silently."""
    # Force breaker into a "tripped" state by directly mutating internals.
    # We simulate the legacy bug: a previous lifecycle left it open.
    scheduler.breaker._count = scheduler.breaker._max
    scheduler.breaker._opened_at = 1.0  # arbitrary past timestamp
    scheduler.breaker._opened_at_wall = 1.0
    assert scheduler.breaker.is_open, (
        'F-31b setup: breaker must be OPEN before init() is called.'
    )

    # Mark as not initialized so init() runs (fixture below handles
    # cleanup; we re-arm the guard explicitly).
    scheduler._initialized = False

    scheduler.init(queue.Queue())
    try:
        assert not scheduler.breaker.is_open, (
            'F-31b regressed: breaker must be CLOSED after init() — '
            'stale OPEN state from previous lifecycle would otherwise '
            'block the fresh scheduler for up to reset_after_seconds.'
        )
        assert scheduler.breaker._count == 0
        assert scheduler.breaker._opened_at is None
    finally:
        scheduler.stop()


def test_F31b_init_resets_listener_counter():
    """F-31b: ``_listener_reschedule_count`` near the kill switch must
    NOT survive init() — first miss in the fresh lifecycle would
    otherwise trip it inappropriately."""
    # Simulate a previous lifecycle that pushed the counter near the limit.
    scheduler._listener_reschedule_count = 9999
    scheduler._listener_reschedule_last_incr = 1.0
    scheduler._LAST_HEALTH_TICK = 1.0  # arbitrary past timestamp
    scheduler._initialized = False

    scheduler.init(queue.Queue())
    try:
        assert scheduler._listener_reschedule_count == 0, (
            'F-31b regressed: _listener_reschedule_count must reset to 0.'
        )
        assert scheduler._listener_reschedule_last_incr == 0.0, (
            'F-31b regressed: _listener_reschedule_last_incr must reset.'
        )
        assert scheduler._LAST_HEALTH_TICK == 0.0, (
            'F-31b regressed: _LAST_HEALTH_TICK must reset (otherwise the '
            'next tick would see a huge gap and fire a spurious '
            'resume-from-suspend catch-up cycle).'
        )
    finally:
        scheduler.stop()


def test_F31b_patch_init_refuses_while_scheduler_running():
    """F-31b patch (2026-04-19): init() must refuse while the previous
    scheduler is still running.

    Honesty disclaimer (per critical review): this test exercises the
    GUARD CONTRACT, not a natural production race. We force the
    duplicate-init guard to NOT short-circuit by clearing
    ``_initialized`` — simulating either:
      * a buggy caller that mutated module state directly, OR
      * a test fixture that didn't tear down cleanly between cases, OR
      * a future refactor that splits init/teardown across functions.

    The natural production case (double init() with intervening stop())
    is already covered by the existing duplicate-init guard at the top
    of init(). The F-31b guard is the SECONDARY net for the contract-
    violation scenarios above. A stronger test would need to inject a
    concurrent thread that re-enters init() while a cycle is still
    running — outside the scope of this single-threaded pytest fixture.
    """
    scheduler.init(queue.Queue())
    scheduler.start()
    try:
        # Second init() while running must raise.
        with pytest.raises(RuntimeError, match='F-31b'):
            # Force the duplicate guard to NOT short-circuit by clearing
            # _initialized, simulating a buggy caller that mutated state.
            scheduler._initialized = False
            scheduler.init(queue.Queue())
    finally:
        # Restore _initialized so stop() runs the full teardown.
        scheduler._initialized = True
        scheduler.stop()


def test_F31b_circuit_breaker_reset_method_exists():
    """F-31b: ``reset()`` is part of the CircuitBreaker public surface
    so scheduler.init can call it without reaching into internals."""
    assert hasattr(scheduler.breaker, 'reset')
    assert callable(scheduler.breaker.reset)
    # Idempotent: calling on a CLOSED breaker is a no-op (no exception).
    scheduler.breaker.reset()
    scheduler.breaker.reset()
    assert not scheduler.breaker.is_open
