"""tests/test_lock_ordering_tracker.py
============================================================================
Coverage for the lock-ordering tracker introduced in hardening Phase 3.
Analysis/006 documented the contract; this test suite ENFORCES it.

The tracker is active in the pytest session (conftest flips it on via
``enable_debug_locks(True)``). In production (``TRADEM_DEBUG_LOCKS``
unset), the wrapper is a transparent pass-through — these tests are
specifically for the debug-mode assertions.
"""

from __future__ import annotations

import threading

import pytest

from utils import write_lock as _wl


@pytest.fixture(autouse=True)
def _ensure_debug_on():
    """Belt-and-braces: session fixture enables it, we guarantee it here."""
    was = _wl.is_debug_locks_enabled()
    _wl.enable_debug_locks(True)
    yield
    _wl.enable_debug_locks(was)


@pytest.fixture(autouse=True)
def _clean_held_state():
    """Release any locks leaked from a previous test AND clear counts."""
    # Drain write_lock if held.
    while _wl.write_lock._is_owned():
        try:
            _wl.write_lock.release()
        except Exception:
            break
    # Reset per-thread counters — these live on threading.local, so they
    # belong to the MAIN thread (the one pytest runs each test on).
    if hasattr(_wl._held, 'counts'):
        _wl._held.counts.clear()
    yield
    if hasattr(_wl._held, 'counts'):
        _wl._held.counts.clear()


def test_plain_acquire_release_works() -> None:
    """The happy path: a single lock, acquired and released cleanly."""
    lock = _wl.track('write_lock')  # canonical chain
    with lock:
        pass  # no assertion should raise


def test_reentrant_acquire_is_allowed() -> None:
    """RLock semantics: same thread can nest on the same lock."""
    with _wl.write_lock:
        with _wl.write_lock:
            with _wl.write_lock:
                pass


def test_persist_lock_alone_is_fine() -> None:
    """Isolated subsystem lock in isolation — no contract violation."""
    persist = _wl.track('rpc_app._persist_lock', reentrant=False)
    with persist:
        pass


def test_persist_lock_while_holding_write_lock_RAISES() -> None:
    """The canonical 006 inversion: write_lock outer, _persist_lock inner."""
    persist = _wl.track('rpc_app._persist_lock', reentrant=False)
    with _wl.write_lock:
        with pytest.raises(AssertionError, match=r'isolated subsystem lock'):
            with persist:
                pass


def test_write_lock_while_holding_persist_lock_RAISES() -> None:
    """The reverse inversion: _persist_lock outer, write_lock inner.

    The tracker catches this under Case B: we are holding an isolated
    lock and attempting to acquire something outside its partner set.
    """
    persist = _wl.track('rpc_app._persist_lock', reentrant=False)
    with persist:
        with pytest.raises(AssertionError, match=r'isolated lock'):
            with _wl.write_lock:
                pass


def test_persist_lock_then_changes_lock_is_allowed() -> None:
    """The documented partner: _persist_lock → _changes_cv is legal."""
    persist = _wl.track('rpc_app._persist_lock', reentrant=False)
    changes = _wl.track('rpc_app._changes_lock', reentrant=False)
    with persist:
        with changes:
            pass  # no assertion


def test_chain_inversion_cases_db_cycle_then_write_lock_RAISES() -> None:
    """Case C: holding a LATER chain-index lock, acquiring an EARLIER one."""
    cycle = _wl.track('cases_db._cycle_lock', reentrant=True)
    with cycle:
        with pytest.raises(AssertionError, match=r'Lock-order inversion'):
            with _wl.write_lock:
                pass


def test_chain_correct_order_is_allowed() -> None:
    """write_lock → cases_db._cycle_lock is the documented order."""
    cycle = _wl.track('cases_db._cycle_lock', reentrant=True)
    with _wl.write_lock:
        with cycle:
            pass


def test_release_decrements_counter() -> None:
    """After releasing, the name must not appear in the held set."""
    with _wl.write_lock:
        assert _wl._held_counts().get('write_lock', 0) == 1
    assert 'write_lock' not in _wl._held_counts()


def test_debug_off_short_circuits() -> None:
    """When tracking is disabled, an inversion does NOT raise.

    This is the production-default behaviour; the wrapper is a
    transparent pass-through so zero-cost claims hold.
    """
    persist = _wl.track('rpc_app._persist_lock', reentrant=False)
    _wl.enable_debug_locks(False)
    try:
        with _wl.write_lock:
            # This would RAISE with debug on — must NOT raise with it off.
            with persist:
                pass
    finally:
        _wl.enable_debug_locks(True)


def test_violation_leaves_primitive_UNHELD() -> None:
    """A contract violation must raise BEFORE the inner lock is acquired,
    so the primitive stays free for subsequent acquirers.
    """
    persist = _wl.track('rpc_app._persist_lock', reentrant=False)
    with _wl.write_lock:
        with pytest.raises(AssertionError):
            with persist:
                pass
        # After the failed acquire, persist's inner lock MUST NOT be held.
        # We verify by trying to acquire from another thread non-blockingly.
        acquired_from_thread: list[bool] = []

        def _probe() -> None:
            acquired_from_thread.append(persist.acquire(blocking=False))
            if acquired_from_thread[-1]:
                persist.release()

        t = threading.Thread(target=_probe)
        t.start()
        t.join(timeout=1.0)

    assert acquired_from_thread == [True], (
        'Contract-violation raise left the inner primitive locked — '
        'the validator must run BEFORE self._inner.acquire().'
    )


def test_is_owned_returns_true_while_held() -> None:
    """``_is_owned`` is required by threading.Condition.wait()."""
    assert not _wl.write_lock._is_owned()
    with _wl.write_lock:
        assert _wl.write_lock._is_owned()
    assert not _wl.write_lock._is_owned()
