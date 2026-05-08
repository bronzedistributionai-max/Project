"""``RetryExecutor`` — executes operations with retry / backoff / cancellation.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §11-§12`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.2`.

Algorithm (per Blueprint §16.2):
1. ``NestedRetryGuard.guard(operation_name)`` — detect retry-inside-retry.
2. Look up ``RetryPolicy`` in registry.
3. For each attempt up to ``policy.max_attempts``:
    a. Check cancel_token; raise OperationCancelledError if cancelled.
    b. Check overall_budget elapsed; raise RetryBudgetExhaustedError if exceeded.
    c. Try operation under per-attempt TimeoutPolicy (if named).
    d. On success → return result.
    e. On exception → classify; check retryable_categories; backoff;
       emit ``retry.attempt`` event; loop.
    f. On exhaustion → emit ``retry.exhausted`` event; raise typed
       ``RetryExhaustedError`` wrapping the last exception.

Per Blueprint §3.20: NEVER use ``time.sleep`` for retry backoff in consumer
code. The executor uses bounded ``time.sleep`` between attempts but
``cancel_token.is_cancelled()`` is polled before sleeping.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from shared_primitives.contracts.errors import (
    CrossCuttingError,
    OperationCancelledError,
)
from shared_primitives.events.event_names import EventNames
from shared_primitives.reliability.failure_classifier import (
    FailureCategory,
    FailureClassifier,
)
from shared_primitives.reliability.retry_policy import (
    RetryPolicy,
    RetryPolicyRegistry,
)
from shared_primitives.threading.cancel_token import CancelToken, NoOpCancelToken

if TYPE_CHECKING:
    from shared_primitives.events.event_publisher import EventPublisher
    from shared_primitives.reliability.nested_retry_guard import NestedRetryGuard

_LOGGER = logging.getLogger('shared_primitives.reliability.retry_executor')

_T = TypeVar('_T')


class RetryExhaustedError(CrossCuttingError):
    """Raised when ``RetryExecutor`` exhausts ``max_attempts`` without success.

    Wraps the original exception via ``__cause__``.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.2``.
    """


class RetryBudgetExhaustedError(CrossCuttingError):
    """Raised when the overall wall-clock budget for a retry is exceeded.

    Wraps the most recent exception via ``__cause__``.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.2``.
    """


@dataclass(frozen=True, slots=True)
class RetryAttempt:
    """Per-attempt diagnostic record (returned in ``RetryResult``)."""

    attempt_number: int
    elapsed_seconds: float
    error_class: str | None  # None on the success attempt.
    failure_category: FailureCategory | None


@dataclass(frozen=True, slots=True)
class RetryResult[TValue]:
    """Successful retry outcome plus the attempt history.

    Failed retries surface as raised exceptions, NOT a ``RetryResult``
    with a failure flag (per Blueprint §3.7 + §16.2).
    """

    value: TValue
    total_attempts: int
    total_elapsed_seconds: float
    attempts: tuple[RetryAttempt, ...]


def _calculate_backoff(
    policy: RetryPolicy,
    attempt_number: int,  # 1-based; the upcoming attempt number is what we delay BEFORE.
    rng: random.Random,
) -> float:
    """Compute the backoff before ``attempt_number`` (1-based).

    Returns delay in seconds.
    """
    if attempt_number <= 1:
        return 0.0
    base = policy.base_delay_seconds
    if base <= 0.0:
        return 0.0

    if policy.backoff_strategy == 'fixed':
        return min(base, policy.max_delay_seconds)

    # Exponential: base * 2^(attempt-2). attempt 2 → base; attempt 3 → 2*base; etc.
    exp_delay: float = base * (2 ** (attempt_number - 2))
    delay: float = exp_delay if exp_delay < policy.max_delay_seconds else policy.max_delay_seconds

    if policy.backoff_strategy == 'exponential_jitter':
        # Full jitter (per Architecture §11.4): random in [0, delay].
        delay = rng.uniform(0.0, delay)

    return delay


class RetryExecutor:
    """Executes operations with retry / backoff / cancellation.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.2``.
    """

    def __init__(
        self,
        classifier: FailureClassifier,
        policy_registry: RetryPolicyRegistry,
        nested_retry_guard: NestedRetryGuard | None = None,
        event_publisher: EventPublisher | None = None,
        random_source: random.Random | None = None,
    ) -> None:
        self._classifier = classifier
        self._policy_registry = policy_registry
        self._guard = nested_retry_guard
        self._publisher = event_publisher
        self._rng = random_source if random_source is not None else random.Random()

    def execute(
        self,
        operation: Callable[[], _T],
        policy_name: str,
        operation_name: str,
        cancel_token: CancelToken | None = None,
    ) -> _T:
        """Run ``operation`` under the named retry policy.

        Args:
            operation: Zero-argument callable to retry on failure.
            policy_name: Name of a registered ``RetryPolicy``.
            operation_name: Diagnostic label for the operation
                (used in ``retry.attempt`` / ``retry.exhausted`` event payloads
                and log lines).
            cancel_token: Optional cancellation token. Polled at attempt
                boundaries and before backoff sleeps.

        Returns:
            The value returned by ``operation`` on the first successful attempt.

        Raises:
            UnknownRetryPolicyError: ``policy_name`` not registered.
            OperationCancelledError: cancel_token was cancelled at a checkpoint.
            RetryBudgetExhaustedError: overall_budget_seconds exceeded.
            RetryExhaustedError: exhausted ``max_attempts``.
            (any exception raised by operation): if its category is in
                ``policy.non_retryable_categories``.
        """
        policy = self._policy_registry.get(policy_name)
        token: CancelToken = cancel_token if cancel_token is not None else NoOpCancelToken()

        if self._guard is not None:
            with self._guard.guard(operation_name):
                return self._run(operation, policy, operation_name, token)
        return self._run(operation, policy, operation_name, token)

    # ----------------------------------------------------------------- #
    # Core retry loop
    # ----------------------------------------------------------------- #

    def _run(
        self,
        operation: Callable[[], _T],
        policy: RetryPolicy,
        operation_name: str,
        cancel_token: CancelToken,
    ) -> _T:
        start_monotonic = time.monotonic()
        last_exception: BaseException | None = None
        attempts: list[RetryAttempt] = []

        for attempt_number in range(1, policy.max_attempts + 1):
            # ---- Cancellation checkpoint ----
            if cancel_token.is_cancelled():
                raise OperationCancelledError(
                    f'operation {operation_name!r} cancelled before attempt {attempt_number}'
                )

            # ---- Overall budget check ----
            if policy.overall_budget_seconds is not None:
                elapsed = time.monotonic() - start_monotonic
                if elapsed >= policy.overall_budget_seconds:
                    self._publish_budget_exhausted(operation_name)
                    raise RetryBudgetExhaustedError(
                        f'operation {operation_name!r} exhausted overall '
                        f'budget {policy.overall_budget_seconds}s '
                        f'(elapsed {elapsed:.2f}s)'
                    ) from last_exception

            # ---- Backoff before attempts > 1 ----
            if attempt_number > 1:
                delay = _calculate_backoff(policy, attempt_number, self._rng)
                if delay > 0.0:
                    self._sleep_with_cancel(delay, cancel_token, operation_name)

            # ---- Attempt ----
            attempt_start = time.monotonic()
            try:
                result = operation()
            except BaseException as exc:
                attempt_elapsed = time.monotonic() - attempt_start
                category = self._classifier.classify(exc)
                error_class = type(exc).__name__
                attempts.append(
                    RetryAttempt(
                        attempt_number=attempt_number,
                        elapsed_seconds=attempt_elapsed,
                        error_class=error_class,
                        failure_category=category,
                    )
                )
                last_exception = exc

                # ---- Non-retryable → re-raise immediately ----
                if category in policy.non_retryable_categories:
                    self._publish_classified(
                        operation_name=operation_name,
                        category=category,
                        error_class=error_class,
                    )
                    raise

                # ---- Retryable category? ----
                if category not in policy.retryable_categories:
                    # Category neither explicitly retryable nor explicitly
                    # non-retryable. Per Architecture §13.2 default: raise.
                    self._publish_classified(
                        operation_name=operation_name,
                        category=category,
                        error_class=error_class,
                    )
                    raise

                # ---- Cancellation between attempts ----
                if cancel_token.is_cancelled():
                    raise OperationCancelledError(
                        f'operation {operation_name!r} cancelled after attempt {attempt_number}'
                    ) from exc

                # ---- Emit retry.attempt event ----
                if attempt_number < policy.max_attempts:
                    next_attempt = attempt_number + 1
                    next_delay = _calculate_backoff(policy, next_attempt, self._rng)
                    self._publish_retry_attempt(
                        operation_name=operation_name,
                        attempt_number=attempt_number,
                        backoff_ms=next_delay * 1000.0,
                        error_class=error_class,
                    )
                else:
                    # Last attempt failed — emit exhausted event.
                    self._publish_retry_exhausted(
                        operation_name=operation_name,
                        total_attempts=attempt_number,
                        last_error_class=error_class,
                    )
                # Continue loop to next attempt (or exit on max).
                continue
            else:
                # Success path.
                attempt_elapsed = time.monotonic() - attempt_start
                attempts.append(
                    RetryAttempt(
                        attempt_number=attempt_number,
                        elapsed_seconds=attempt_elapsed,
                        error_class=None,
                        failure_category=None,
                    )
                )
                # Diagnostics return path: callers get the raw value (typed)
                # but the attempt history is logged. For now we log a debug
                # line; later phases may expose RetryResult via a separate API.
                _LOGGER.debug(
                    'retry.success operation=%s attempts=%d elapsed=%.4f',
                    operation_name,
                    attempt_number,
                    time.monotonic() - start_monotonic,
                )
                return result

        # Exhausted the loop without success.
        assert last_exception is not None, (
            'RetryExecutor: loop exited without success but last_exception is None'
        )
        raise RetryExhaustedError(
            f'operation {operation_name!r} exhausted after {policy.max_attempts} attempts'
        ) from last_exception

    # ----------------------------------------------------------------- #
    # Helpers
    # ----------------------------------------------------------------- #

    def _sleep_with_cancel(
        self,
        delay: float,
        cancel_token: CancelToken,
        operation_name: str,
    ) -> None:
        """Sleep ``delay`` seconds, polling cancel_token periodically.

        Per Blueprint §3.20: never use a single big ``time.sleep`` that the
        cancel cannot interrupt. Sleep in small slices and check the token
        between slices.
        """
        if delay <= 0.0:
            return
        slice_seconds = 0.05
        elapsed = 0.0
        while elapsed < delay:
            if cancel_token.is_cancelled():
                raise OperationCancelledError(
                    f'operation {operation_name!r} cancelled during backoff'
                )
            remaining = delay - elapsed
            this_slice = remaining if remaining < slice_seconds else slice_seconds
            time.sleep(this_slice)
            elapsed += this_slice

    def _publish_retry_attempt(
        self,
        operation_name: str,
        attempt_number: int,
        backoff_ms: float,
        error_class: str,
    ) -> None:
        if self._publisher is None:
            return
        try:
            self._publisher.publish(
                event_name=EventNames.RETRY_ATTEMPT,
                payload={
                    'operation_name': operation_name,
                    'attempt_number': attempt_number,
                    'backoff_ms': backoff_ms,
                    'error_class': error_class,
                },
            )
        except Exception:
            _LOGGER.exception('retry.attempt event publish failed')

    def _publish_retry_exhausted(
        self,
        operation_name: str,
        total_attempts: int,
        last_error_class: str,
    ) -> None:
        if self._publisher is None:
            return
        try:
            self._publisher.publish(
                event_name=EventNames.RETRY_EXHAUSTED,
                payload={
                    'operation_name': operation_name,
                    'total_attempts': total_attempts,
                    'last_error_class': last_error_class,
                },
            )
        except Exception:
            _LOGGER.exception('retry.exhausted event publish failed')

    def _publish_budget_exhausted(self, operation_name: str) -> None:
        if self._publisher is None:
            return
        try:
            self._publisher.publish(
                event_name=EventNames.RETRY_BUDGET_EXHAUSTED,
                payload={'operation_name': operation_name},
            )
        except Exception:
            _LOGGER.exception('retry.budget.exhausted event publish failed')

    def _publish_classified(
        self,
        operation_name: str,
        category: FailureCategory,
        error_class: str,
    ) -> None:
        """Emit ``failure.classified.transient`` or ``failure.classified.permanent``."""
        if self._publisher is None:
            return
        # Mark transient categories per Blueprint §19.5.
        transient_categories: frozenset[FailureCategory] = frozenset(
            {
                FailureCategory.TRANSIENT_IO,
                FailureCategory.TIMEOUT,
                FailureCategory.NETWORK_UNAVAILABLE,
                FailureCategory.SHARE_UNREACHABLE,
                FailureCategory.DATABASE_TRANSIENT,
                FailureCategory.SERIALIZATION_FAILURE,
                FailureCategory.DEADLOCK,
            }
        )
        is_transient = category in transient_categories
        event_name = (
            EventNames.FAILURE_CLASSIFIED_TRANSIENT
            if is_transient
            else EventNames.FAILURE_CLASSIFIED_PERMANENT
        )
        try:
            self._publisher.publish(
                event_name=event_name,
                payload={
                    'operation_name': operation_name,
                    'error_class': error_class,
                },
            )
        except Exception:
            _LOGGER.exception('failure.classified event publish failed')
