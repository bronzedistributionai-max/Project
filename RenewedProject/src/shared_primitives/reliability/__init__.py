"""Reliability primitive: retry + circuit breaker + timeout + classification.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §11-§17`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §15-§19`.

Public surface:
- ``FailureCategory`` (16-value enum, canonical per Architecture §13.1).
- ``FailureClassifier`` Protocol + ``DefaultFailureClassifier`` concrete.
- ``RetryPolicy`` frozen dataclass + 11 named policies + ``RetryExecutor``.
- ``TimeoutPolicy`` frozen dataclass + 13 named timeouts.
- ``CircuitBreaker`` + ``BreakerRegistry`` + named breakers.
- ``NestedRetryGuard`` tripwire.
- ``ReliabilityContext`` injection bundle.
"""

from __future__ import annotations

from shared_primitives.reliability.breaker_registry import (
    BreakerNotRegisteredError,
    BreakerRegistry,
    DuplicateBreakerNameError,
)
from shared_primitives.reliability.circuit_breaker import (
    BreakerState,
    CircuitBreaker,
    CircuitBreakerSettings,
    CircuitBreakerSnapshot,
    CircuitOpenError,
)
from shared_primitives.reliability.failure_classifier import (
    DefaultFailureClassifier,
    FailureCategory,
    FailureClassifier,
)
from shared_primitives.reliability.nested_retry_guard import (
    NestedRetryGuard,
    create_nested_retry_guard,
)
from shared_primitives.reliability.reliability_context import ReliabilityContext
from shared_primitives.reliability.retry_executor import (
    RetryAttempt,
    RetryBudgetExhaustedError,
    RetryExecutor,
    RetryExhaustedError,
    RetryResult,
)
from shared_primitives.reliability.retry_policy import (
    NAMED_RETRY_POLICIES,
    RetryPolicy,
    RetryPolicyRegistry,
    UnknownRetryPolicyError,
    get_default_retry_policy_registry,
)
from shared_primitives.reliability.timeout_policy import (
    NAMED_TIMEOUT_POLICIES,
    TimeoutPolicy,
    TimeoutPolicyRegistry,
    UnknownTimeoutPolicyError,
    get_default_timeout_policy_registry,
)

__all__ = [
    # Failure classification
    'FailureCategory',
    'FailureClassifier',
    'DefaultFailureClassifier',
    # Retry
    'RetryPolicy',
    'RetryPolicyRegistry',
    'NAMED_RETRY_POLICIES',
    'UnknownRetryPolicyError',
    'get_default_retry_policy_registry',
    'RetryExecutor',
    'RetryAttempt',
    'RetryResult',
    'RetryExhaustedError',
    'RetryBudgetExhaustedError',
    # Timeout
    'TimeoutPolicy',
    'TimeoutPolicyRegistry',
    'NAMED_TIMEOUT_POLICIES',
    'UnknownTimeoutPolicyError',
    'get_default_timeout_policy_registry',
    # Circuit breaker
    'CircuitBreaker',
    'CircuitBreakerSettings',
    'CircuitBreakerSnapshot',
    'BreakerState',
    'CircuitOpenError',
    'BreakerRegistry',
    'BreakerNotRegisteredError',
    'DuplicateBreakerNameError',
    # Reliability context bundle
    'ReliabilityContext',
    # Nested retry guard
    'NestedRetryGuard',
    'create_nested_retry_guard',
]
