"""Tests for ``shared_primitives.threading`` Protocols + No-op concretes."""

from __future__ import annotations

import pytest

from shared_primitives.contracts.errors import OperationCancelledError
from shared_primitives.threading import (
    CancelToken,
    MainThreadDispatcher,
    NoOpCancelToken,
    NoOpMainThreadDispatcher,
    ProgressCallback,
    ProgressUpdate,
)

# -------------------------------------------------------------------- #
# NoOpMainThreadDispatcher
# -------------------------------------------------------------------- #


def test_noop_dispatcher_implements_protocol():
    dispatcher = NoOpMainThreadDispatcher()
    assert isinstance(dispatcher, MainThreadDispatcher)


def test_noop_dispatcher_invokes_callback_synchronously():
    dispatcher = NoOpMainThreadDispatcher()
    invoked = []

    def callback() -> None:
        invoked.append(1)

    dispatcher.invoke_on_main_thread(callback)
    assert invoked == [1], 'Callback must be invoked synchronously'


def test_noop_dispatcher_is_main_thread_returns_true():
    dispatcher = NoOpMainThreadDispatcher()
    assert dispatcher.is_main_thread() is True


# -------------------------------------------------------------------- #
# NoOpCancelToken
# -------------------------------------------------------------------- #


def test_noop_token_implements_protocol():
    token = NoOpCancelToken()
    assert isinstance(token, CancelToken)


def test_noop_token_never_cancelled():
    token = NoOpCancelToken()
    assert token.is_cancelled() is False
    token.cancel()
    assert token.is_cancelled() is False


def test_noop_token_raise_if_cancelled_does_nothing():
    token = NoOpCancelToken()
    token.raise_if_cancelled()  # Must not raise.


# -------------------------------------------------------------------- #
# ProgressUpdate dataclass
# -------------------------------------------------------------------- #


def test_progress_update_construction():
    update = ProgressUpdate(
        operation_id='op_123',
        current=5,
        total=10,
        message='halfway',
    )
    assert update.operation_id == 'op_123'
    assert update.current == 5
    assert update.total == 10
    assert update.message == 'halfway'
    assert update.final is False


def test_progress_update_final_flag():
    update = ProgressUpdate(
        operation_id='op_123',
        current=10,
        total=10,
        message='done',
        final=True,
    )
    assert update.final is True


def test_progress_update_is_frozen():
    update = ProgressUpdate(operation_id='op', current=1, total=1, message='m')
    with pytest.raises((AttributeError, TypeError)):
        update.current = 2  # type: ignore[misc]


def test_progress_update_indeterminate():
    """Indeterminate operations may set ``current`` and ``total`` to None."""
    update = ProgressUpdate(
        operation_id='op_x',
        current=None,
        total=None,
        message='working',
    )
    assert update.current is None
    assert update.total is None


# -------------------------------------------------------------------- #
# Custom CancelToken concrete
# -------------------------------------------------------------------- #


class _SimpleCancelToken:
    """Minimal concrete used to verify the Protocol is satisfied."""

    def __init__(self) -> None:
        self._cancelled = False

    def is_cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        self._cancelled = True

    def raise_if_cancelled(self) -> None:
        if self._cancelled:
            raise OperationCancelledError('cancelled')


def test_simple_cancel_token_satisfies_protocol():
    token = _SimpleCancelToken()
    assert isinstance(token, CancelToken)


def test_simple_cancel_token_cancellation_flow():
    token = _SimpleCancelToken()
    assert token.is_cancelled() is False
    token.cancel()
    assert token.is_cancelled() is True
    with pytest.raises(OperationCancelledError):
        token.raise_if_cancelled()


# -------------------------------------------------------------------- #
# Custom ProgressCallback concrete
# -------------------------------------------------------------------- #


class _CapturingProgressCallback:
    def __init__(self) -> None:
        self.received: list[ProgressUpdate] = []

    def on_progress(self, update: ProgressUpdate) -> None:
        self.received.append(update)


def test_capturing_callback_satisfies_protocol():
    callback = _CapturingProgressCallback()
    assert isinstance(callback, ProgressCallback)


def test_capturing_callback_records_updates():
    callback = _CapturingProgressCallback()
    callback.on_progress(ProgressUpdate(operation_id='op', current=1, total=10, message='started'))
    callback.on_progress(
        ProgressUpdate(
            operation_id='op',
            current=10,
            total=10,
            message='done',
            final=True,
        )
    )
    assert len(callback.received) == 2
    assert callback.received[-1].final is True
