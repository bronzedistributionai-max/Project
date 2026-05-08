"""Tests for utils.write_lock."""

import inspect
import threading
import time

import pytest

from utils import write_lock as wl


def test_module_level_singleton():
    from utils.write_lock import write_lock as a
    from utils.write_lock import write_lock as b
    assert a is b


def _is_write_lock_held() -> bool:
    """Check whether write_lock is currently held by anyone.

    ``threading.RLock`` does not expose ``.locked()`` (that's only on
    ``threading.Lock``). Probe by attempting a non-blocking acquire from
    a separate thread: if it fails, the lock is held by someone else.
    Spawning a thread keeps RLock's "same thread can re-acquire"
    semantics from giving us a false negative when called from inside a
    critical section.
    """
    result = {"acquired": False}

    def _probe():
        if wl.write_lock.acquire(blocking=False):
            result["acquired"] = True
            wl.write_lock.release()

    t = threading.Thread(target=_probe)
    t.start()
    t.join()
    return not result["acquired"]


def test_decorator_acquires_lock():
    @wl.with_write_lock
    def critical():
        return _is_write_lock_held()

    assert critical() is True
    # Released after the call
    assert _is_write_lock_held() is False


def test_serializes_concurrent_writers():
    counter = {"in_flight": 0, "max_in_flight": 0, "total": 0}
    cv_lock = threading.Lock()

    @wl.with_write_lock
    def writer():
        with cv_lock:
            counter["in_flight"] += 1
            counter["max_in_flight"] = max(
                counter["max_in_flight"], counter["in_flight"]
            )
        time.sleep(0.01)
        with cv_lock:
            counter["in_flight"] -= 1
            counter["total"] += 1

    threads = [threading.Thread(target=writer) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter["total"] == 20
    assert counter["max_in_flight"] == 1


def test_F11_acquire_with_timeout_raises_WriteLockTimeout_when_busy():
    """F-11 (2026-04-19): the boolean-yield-on-failure path is gone.
    ``acquire(timeout=...)`` now raises ``WriteLockTimeout`` so a caller
    that forgets to check the value cannot silently write without the lock.

    Pre-fix: this test asserted ``with wl.acquire(timeout=0.1) as got:
    assert got is False`` — that contract DELETED legitimate mutual
    exclusion any time a caller omitted the boolean check.
    """
    held = threading.Event()
    release = threading.Event()

    def holder():
        with wl.acquire():
            held.set()
            release.wait(timeout=2)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(timeout=2)
    try:
        with pytest.raises(wl.WriteLockTimeout):
            with wl.acquire(timeout=0.1):
                pass  # would never reach here — acquire raises first
    finally:
        release.set()
        t.join()


def test_F11_try_acquire_returns_false_when_busy():
    """F-11 companion: callers that genuinely want a boolean (best-effort
    drain at shutdown, fall-through paths) MUST use ``try_acquire`` —
    the new opt-in API that yields ``False`` instead of raising.
    """
    held = threading.Event()
    release = threading.Event()

    def holder():
        with wl.acquire():
            held.set()
            release.wait(timeout=2)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(timeout=2)
    try:
        with wl.try_acquire(timeout=0.1) as got:
            assert got is False, (
                'F-11: try_acquire must yield False on timeout, never raise.'
            )
    finally:
        release.set()
        t.join()


def test_F11_try_acquire_returns_true_when_free():
    """try_acquire must yield True when the lock is free."""
    with wl.try_acquire(timeout=0.5) as got:
        assert got is True


def test_F10_acquire_call_is_inside_try_block():
    """F-10 (2026-04-19): the ``write_lock.acquire(...)`` call must live
    INSIDE the ``try`` block so a ``KeyboardInterrupt`` arriving between
    the acquire return and the try entry cannot leak the lock forever.

    Why structural: KeyboardInterrupt timing is non-deterministic in CI.
    Asserting source structure is faster and equally diagnostic — it
    catches the regression "someone re-introduced the acquire-then-try
    anti-pattern" without needing flaky signal injection.
    """
    src = inspect.getsource(wl.acquire)
    try_pos = src.find('try:')
    acquire_pos = src.find('write_lock.acquire')
    assert try_pos != -1, 'F-10: acquire() body must contain a try block.'
    assert acquire_pos != -1, 'F-10: acquire() body must call write_lock.acquire.'
    assert try_pos < acquire_pos, (
        'F-10 regressed: write_lock.acquire(...) is called BEFORE the try '
        'block. KeyboardInterrupt between the call and the try-entry '
        'leaks the lock. Move the call inside the try.'
    )

    # Same structural rule applies to try_acquire — both share the F-10 risk.
    src_try = inspect.getsource(wl.try_acquire)
    try_pos_t = src_try.find('try:')
    acquire_pos_t = src_try.find('write_lock.acquire')
    assert try_pos_t != -1
    assert acquire_pos_t != -1
    assert try_pos_t < acquire_pos_t, (
        'F-10 regressed in try_acquire: acquire call must be inside try.'
    )


def test_F11_WriteLockTimeout_is_TimeoutError_subclass():
    """F-11: WriteLockTimeout subclasses TimeoutError so generic handlers
    still catch it. Keeps backward-compat for any legacy code that did
    ``except TimeoutError:`` around DB writes (rare but possible)."""
    assert issubclass(wl.WriteLockTimeout, TimeoutError)


def test_F11_acquire_no_timeout_still_blocks_indefinitely():
    """Backward-compat: ``acquire()`` with no timeout (the most common
    pattern, used by the @with_write_lock decorator and dozens of call
    sites) MUST keep blocking semantics — no raise, no early return."""
    # Just exercise the path; if it raises or returns early we'd see it.
    with wl.acquire():
        pass
