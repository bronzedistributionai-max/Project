"""``ReliabilityContext`` — bundled reliability primitives for injection.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §15`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §15.1`.

Convenience bundle for layers that consume Reliability primitives. A layer
that needs retry + breaker + classification typically receives the bundle
via constructor injection rather than 3-4 separate constructor parameters.

Lifecycle composition root constructs the bundle once at Phase 4 and threads
it into Services & Jobs / Communication / Database (per Architecture §19).
"""

from __future__ import annotations

from dataclasses import dataclass

from shared_primitives.reliability.breaker_registry import BreakerRegistry
from shared_primitives.reliability.failure_classifier import FailureClassifier
from shared_primitives.reliability.nested_retry_guard import NestedRetryGuard
from shared_primitives.reliability.retry_executor import RetryExecutor
from shared_primitives.reliability.retry_policy import RetryPolicyRegistry
from shared_primitives.reliability.timeout_policy import TimeoutPolicyRegistry


@dataclass(frozen=True, slots=True)
class ReliabilityContext:
    """Bundle of Reliability primitives consumed by downstream layers.

    Attributes:
        retry_executor: Executor that runs operations under retry policies.
        retry_policy_registry: Closed-list of named retry policies.
        timeout_policy_registry: Closed-list of named timeout policies.
        breaker_registry: Closed-list of named circuit breakers.
        classifier: Typed-exception → ``FailureCategory`` classifier.
        nested_retry_guard: Tripwire detecting retry-inside-retry.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §15.1``.
    """

    retry_executor: RetryExecutor
    retry_policy_registry: RetryPolicyRegistry
    timeout_policy_registry: TimeoutPolicyRegistry
    breaker_registry: BreakerRegistry
    classifier: FailureClassifier
    nested_retry_guard: NestedRetryGuard
