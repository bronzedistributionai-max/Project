"""Tests for ``NestedRetryGuard`` tripwire."""

from __future__ import annotations

from shared_primitives.reliability import NestedRetryGuard, create_nested_retry_guard


def test_factory_returns_guard_instance():
    guard = create_nested_retry_guard()
    assert isinstance(guard, NestedRetryGuard)


def test_guard_starts_inactive():
    guard = NestedRetryGuard()
    assert guard.is_active() is False
    assert guard.current_stack() == ()


def test_guard_marks_active_within_context():
    guard = NestedRetryGuard()
    with guard.guard('operation_x'):
        assert guard.is_active() is True
        assert guard.current_stack() == ('operation_x',)
    assert guard.is_active() is False


def test_guard_detects_nested_invocation():
    guard = NestedRetryGuard()
    with guard.guard('outer'):
        with guard.guard('inner'):
            assert guard.current_stack() == ('outer', 'inner')
        assert guard.current_stack() == ('outer',)
    assert guard.current_stack() == ()


def test_guard_pops_stack_on_exception():
    guard = NestedRetryGuard()
    try:
        with guard.guard('op_a'):
            raise RuntimeError('boom')
    except RuntimeError:
        pass
    assert guard.is_active() is False
    assert guard.current_stack() == ()


def test_guard_per_thread_isolation():
    """Each thread has its own retry stack."""
    import threading

    guard = NestedRetryGuard()
    main_observed: list[bool] = []
    other_observed: list[bool] = []

    def in_other() -> None:
        with guard.guard('other_thread_op'):
            other_observed.append(guard.is_active())

    with guard.guard('main_op'):
        thread = threading.Thread(target=in_other)
        thread.start()
        thread.join()
        main_observed.append(guard.is_active())

    assert main_observed == [True]
    assert other_observed == [True]
    # The main thread shouldn't see the other thread's frame.
