"""Tests for ``shared_primitives.contracts`` (Result + lifecycle + errors)."""

from __future__ import annotations

import pytest

from shared_primitives.contracts import (
    CrossCuttingError,
    Failure,
    LambdaSubscriberRejected,
    LifecycleAware,
    LocalClassMethodSubscriberRejected,
    NestedRetryDetectedError,
    OperationCancelledError,
    PrimitiveAlreadyStartedError,
    PrimitiveNotStartedError,
    Result,
    Startable,
    Stoppable,
    Success,
)

# -------------------------------------------------------------------- #
# Result[T, E]
# -------------------------------------------------------------------- #


def test_success_value_accessible():
    r: Result[int, str] = Success(value=42)
    assert isinstance(r, Success)
    assert r.value == 42
    assert r.is_success() is True
    assert r.is_failure() is False


def test_failure_error_accessible():
    r: Result[int, str] = Failure(error='boom')
    assert isinstance(r, Failure)
    assert r.error == 'boom'
    assert r.is_success() is False
    assert r.is_failure() is True


def test_success_is_frozen():
    r = Success(value=1)
    with pytest.raises((AttributeError, TypeError)):
        r.value = 2  # type: ignore[misc]


def test_failure_is_frozen():
    r = Failure(error='x')
    with pytest.raises((AttributeError, TypeError)):
        r.error = 'y'  # type: ignore[misc]


# -------------------------------------------------------------------- #
# Lifecycle Protocols (runtime_checkable)
# -------------------------------------------------------------------- #


class _StartOnly:
    def start(self) -> None:
        return None


class _StopOnly:
    def stop(self) -> None:
        return None


class _LifecycleConcrete:
    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None


def test_startable_protocol_runtime_check():
    assert isinstance(_StartOnly(), Startable)
    assert not isinstance(_StopOnly(), Startable)


def test_stoppable_protocol_runtime_check():
    assert isinstance(_StopOnly(), Stoppable)
    assert not isinstance(_StartOnly(), Stoppable)


def test_lifecycle_aware_protocol_runtime_check():
    assert isinstance(_LifecycleConcrete(), LifecycleAware)
    assert not isinstance(_StartOnly(), LifecycleAware)
    assert not isinstance(_StopOnly(), LifecycleAware)


# -------------------------------------------------------------------- #
# Typed exceptions inherit from CrossCuttingError
# -------------------------------------------------------------------- #


@pytest.mark.parametrize(
    'exc_cls',
    [
        LambdaSubscriberRejected,
        LocalClassMethodSubscriberRejected,
        NestedRetryDetectedError,
        OperationCancelledError,
        PrimitiveAlreadyStartedError,
        PrimitiveNotStartedError,
    ],
)
def test_typed_exceptions_inherit_from_cross_cutting_error(exc_cls):
    instance = exc_cls('test')
    assert isinstance(instance, CrossCuttingError)
    assert isinstance(instance, Exception)
