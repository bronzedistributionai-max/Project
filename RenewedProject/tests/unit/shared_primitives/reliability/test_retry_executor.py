"""Tests for ``RetryExecutor`` (retry / backoff / cancel / classification)."""

from __future__ import annotations

import random
import time

import pytest

from shared_primitives.contracts.errors import OperationCancelledError
from shared_primitives.reliability import (
    DefaultFailureClassifier,
    FailureCategory,
    NestedRetryGuard,
    RetryBudgetExhaustedError,
    RetryExecutor,
    RetryExhaustedError,
    RetryPolicy,
    RetryPolicyRegistry,
)
from shared_primitives.threading import NoOpCancelToken


def _build_executor(
    policy: RetryPolicy,
    *,
    seed: int = 0,
    nested_guard: NestedRetryGuard | None = None,
) -> RetryExecutor:
    registry = RetryPolicyRegistry()
    registry.register(policy)
    return RetryExecutor(
        classifier=DefaultFailureClassifier(),
        policy_registry=registry,
        nested_retry_guard=nested_guard,
        event_publisher=None,
        random_source=random.Random(seed),
    )


def _make_test_policy(
    *,
    max_attempts: int = 3,
    backoff_strategy: str = 'fixed',
    base_delay: float = 0.0,
    overall_budget_seconds: float | None = None,
    retryable: frozenset[FailureCategory] | None = None,
    non_retryable: frozenset[FailureCategory] | None = None,
) -> RetryPolicy:
    return RetryPolicy(
        name='TEST_POLICY',
        max_attempts=max_attempts,
        backoff_strategy=backoff_strategy,  # type: ignore[arg-type]
        base_delay_seconds=base_delay,
        max_delay_seconds=base_delay,
        timeout_per_attempt_name=None,
        overall_budget_seconds=overall_budget_seconds,
        retryable_categories=(
            retryable
            if retryable is not None
            else frozenset({FailureCategory.TRANSIENT_IO, FailureCategory.TIMEOUT})
        ),
        non_retryable_categories=(
            non_retryable
            if non_retryable is not None
            else frozenset({FailureCategory.VALIDATION_ERROR})
        ),
    )


# -------------------------------------------------------------------- #
# Success path
# -------------------------------------------------------------------- #


def test_executor_success_first_attempt():
    policy = _make_test_policy()
    executor = _build_executor(policy)
    result = executor.execute(
        operation=lambda: 42,
        policy_name='TEST_POLICY',
        operation_name='test.op',
    )
    assert result == 42


def test_executor_success_after_transient_failure():
    """Transient failure → retry → success on attempt 2."""
    policy = _make_test_policy(max_attempts=3)
    executor = _build_executor(policy)
    attempts = {'count': 0}

    def operation() -> int:
        attempts['count'] += 1
        if attempts['count'] < 2:
            raise PermissionError('transient')  # → TRANSIENT_IO
        return 99

    result = executor.execute(
        operation=operation,
        policy_name='TEST_POLICY',
        operation_name='test.op',
    )
    assert result == 99
    assert attempts['count'] == 2


# -------------------------------------------------------------------- #
# Non-retryable categories raise immediately
# -------------------------------------------------------------------- #


def test_executor_non_retryable_raises_immediately():
    """VALIDATION_ERROR → no retry; raise immediately."""
    policy = _make_test_policy(max_attempts=5)
    executor = _build_executor(policy)
    attempts = {'count': 0}

    class ValidationError(Exception):
        pass

    def operation() -> None:
        attempts['count'] += 1
        raise ValidationError('bad input')

    with pytest.raises(ValidationError):
        executor.execute(
            operation=operation,
            policy_name='TEST_POLICY',
            operation_name='test.op',
        )
    assert attempts['count'] == 1


# -------------------------------------------------------------------- #
# Exhaustion
# -------------------------------------------------------------------- #


def test_executor_exhausts_max_attempts_and_raises_retry_exhausted():
    policy = _make_test_policy(max_attempts=2)
    executor = _build_executor(policy)
    attempts = {'count': 0}

    def operation() -> None:
        attempts['count'] += 1
        raise PermissionError('transient')

    with pytest.raises(RetryExhaustedError) as exc_info:
        executor.execute(
            operation=operation,
            policy_name='TEST_POLICY',
            operation_name='test.op',
        )
    assert attempts['count'] == 2
    assert isinstance(exc_info.value.__cause__, PermissionError)


# -------------------------------------------------------------------- #
# Cancellation
# -------------------------------------------------------------------- #


def test_executor_cancel_before_first_attempt_raises():
    policy = _make_test_policy(max_attempts=3)
    executor = _build_executor(policy)

    class _Token:
        def is_cancelled(self) -> bool:
            return True

        def cancel(self) -> None:
            return None

        def raise_if_cancelled(self) -> None:
            return None

    with pytest.raises(OperationCancelledError):
        executor.execute(
            operation=lambda: 1,
            policy_name='TEST_POLICY',
            operation_name='test.op',
            cancel_token=_Token(),
        )


def test_executor_no_op_cancel_token_does_not_block():
    policy = _make_test_policy(max_attempts=2)
    executor = _build_executor(policy)
    result = executor.execute(
        operation=lambda: 'ok',
        policy_name='TEST_POLICY',
        operation_name='test.op',
        cancel_token=NoOpCancelToken(),
    )
    assert result == 'ok'


# -------------------------------------------------------------------- #
# Overall budget
# -------------------------------------------------------------------- #


def test_executor_overall_budget_exhausted_raises():
    policy = _make_test_policy(
        max_attempts=10,
        backoff_strategy='fixed',
        base_delay=0.05,
        overall_budget_seconds=0.01,  # immediately exceeded
    )
    executor = _build_executor(policy)
    # We want the budget check to fire on the second attempt's pre-check.
    attempts = {'count': 0}

    def operation() -> None:
        attempts['count'] += 1
        # Sleep a tiny bit to ensure elapsed > budget.
        time.sleep(0.02)
        raise PermissionError('transient')

    with pytest.raises(RetryBudgetExhaustedError):
        executor.execute(
            operation=operation,
            policy_name='TEST_POLICY',
            operation_name='test.op',
        )


# -------------------------------------------------------------------- #
# Unknown category → default raise (per Architecture §13.2)
# -------------------------------------------------------------------- #


def test_executor_unknown_category_raises():
    """A category neither retryable nor non-retryable → raise (default)."""
    policy = _make_test_policy(
        max_attempts=3,
        retryable=frozenset({FailureCategory.TIMEOUT}),
        non_retryable=frozenset({FailureCategory.VALIDATION_ERROR}),
    )
    executor = _build_executor(policy)

    class _Unknown(Exception):
        pass

    with pytest.raises(_Unknown):
        executor.execute(
            operation=lambda: (_ for _ in ()).throw(_Unknown()),
            policy_name='TEST_POLICY',
            operation_name='test.op',
        )


# -------------------------------------------------------------------- #
# Nested retry guard interaction
# -------------------------------------------------------------------- #


def test_executor_records_nested_retry_with_guard():
    guard = NestedRetryGuard(event_publisher=None)
    policy = _make_test_policy(max_attempts=2)
    executor = _build_executor(policy, nested_guard=guard)

    nested_invoked = {'count': 0}

    def inner() -> int:
        nested_invoked['count'] += 1
        return 1

    def outer() -> int:
        # Re-invoke executor inside the operation — guard records nested.
        executor.execute(
            operation=inner,
            policy_name='TEST_POLICY',
            operation_name='inner.op',
        )
        return 1

    executor.execute(
        operation=outer,
        policy_name='TEST_POLICY',
        operation_name='outer.op',
    )
    assert nested_invoked['count'] == 1
