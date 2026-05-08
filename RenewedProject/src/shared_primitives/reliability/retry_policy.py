"""``RetryPolicy`` frozen dataclass + 11 named first-impl policies + registry.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §12.1`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16`.

CRITICAL invariants (RCG-001 / F-002 / F-008):
- 11 SCREAMING_SNAKE policy names (NOT lowercase.dotted).
- Policies registered at bootstrap as a closed list.
- Adding a policy requires architecture amendment + Configuration tunable.
- ``requires_idempotent`` defaults True; opt-out is explicit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from shared_primitives.contracts.errors import CrossCuttingError
from shared_primitives.reliability.failure_classifier import FailureCategory


class UnknownRetryPolicyError(CrossCuttingError):
    """Raised when looking up a retry policy name not in the registry.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.3``.
    """


type BackoffStrategy = Literal['fixed', 'exponential', 'exponential_jitter']


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Declarative retry policy.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.1``.
    """

    name: str
    max_attempts: int
    backoff_strategy: BackoffStrategy
    base_delay_seconds: float
    max_delay_seconds: float
    timeout_per_attempt_name: str | None
    overall_budget_seconds: float | None
    retryable_categories: frozenset[FailureCategory]
    non_retryable_categories: frozenset[FailureCategory]
    bypass_breaker: bool = False
    breaker_name: str | None = None
    requires_idempotent: bool = True


# ---------------------------------------------------------------------- #
# 11 first-impl named policies (per Blueprint §16.4 + Architecture §12.1)
# ---------------------------------------------------------------------- #

# Notes:
# - ``timeout_per_attempt_name`` references a TimeoutPolicy name (looked up
#   via TimeoutPolicyRegistry at executor invocation time). ``None`` means
#   no per-attempt timeout — relies on overall_budget_seconds + cancel_token.
# - ``breaker_name`` is dot-namespaced per Architecture §14.3.
# - The 11 policies are exhaustive for first-impl. Job-specific policies
#   are layered by Services & Jobs at its phase.

SMB_FILE_OPERATION_RETRY = RetryPolicy(
    name='SMB_FILE_OPERATION_RETRY',
    max_attempts=3,
    backoff_strategy='exponential_jitter',
    base_delay_seconds=0.2,
    max_delay_seconds=0.8,
    # 5s per Blueprint §16.4 — wired via TimeoutPolicy registry by name.
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset({FailureCategory.TRANSIENT_IO, FailureCategory.TIMEOUT}),
    non_retryable_categories=frozenset(
        {
            FailureCategory.PERMANENT_IO,
            FailureCategory.AUTHENTICATION_FAILED,
            FailureCategory.VALIDATION_ERROR,
        }
    ),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

UPLOAD_STAGING_RETRY = RetryPolicy(
    name='UPLOAD_STAGING_RETRY',
    max_attempts=3,
    backoff_strategy='exponential_jitter',
    base_delay_seconds=0.1,
    max_delay_seconds=0.4,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset(
        {
            FailureCategory.TRANSIENT_IO,
            FailureCategory.TIMEOUT,
            FailureCategory.SHARE_UNREACHABLE,
        }
    ),
    non_retryable_categories=frozenset(
        {
            FailureCategory.PERMANENT_IO,
            FailureCategory.AUTHENTICATION_FAILED,
            FailureCategory.VALIDATION_ERROR,
        }
    ),
    bypass_breaker=False,
    breaker_name='comm.upload_staging',
    requires_idempotent=True,
)

ATOMIC_FILE_REPLACE_RETRY = RetryPolicy(
    name='ATOMIC_FILE_REPLACE_RETRY',
    max_attempts=3,
    backoff_strategy='exponential',
    base_delay_seconds=0.1,
    max_delay_seconds=0.4,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset({FailureCategory.TRANSIENT_IO}),
    non_retryable_categories=frozenset(
        {FailureCategory.PERMANENT_IO, FailureCategory.VALIDATION_ERROR}
    ),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

EXPORT_WRITE_RETRY = RetryPolicy(
    name='EXPORT_WRITE_RETRY',
    max_attempts=3,
    backoff_strategy='exponential',
    base_delay_seconds=0.1,
    max_delay_seconds=0.4,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset({FailureCategory.TRANSIENT_IO, FailureCategory.TIMEOUT}),
    non_retryable_categories=frozenset(
        {FailureCategory.PERMANENT_IO, FailureCategory.VALIDATION_ERROR}
    ),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

IMPORT_FTS_RETRY = RetryPolicy(
    name='IMPORT_FTS_RETRY',
    max_attempts=2,  # one retry after rebuild
    backoff_strategy='fixed',
    base_delay_seconds=0.0,
    max_delay_seconds=0.0,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset({FailureCategory.DATABASE_TRANSIENT}),
    non_retryable_categories=frozenset(
        {
            FailureCategory.DATABASE_CONSTRAINT,
            FailureCategory.VALIDATION_ERROR,
        }
    ),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

SCHEDULER_RESCHEDULE_RETRY = RetryPolicy(
    name='SCHEDULER_RESCHEDULE_RETRY',
    max_attempts=5,
    backoff_strategy='fixed',
    base_delay_seconds=0.0,
    max_delay_seconds=0.0,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    # Special-case: scheduler missed-job semantics — Services & Jobs handles
    # the actual classification per Snake.md 6.17.
    retryable_categories=frozenset(),
    non_retryable_categories=frozenset(),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

COMMUNICATION_REQUEST_RETRY = RetryPolicy(
    name='COMMUNICATION_REQUEST_RETRY',
    max_attempts=3,
    backoff_strategy='exponential_jitter',
    base_delay_seconds=1.0,
    max_delay_seconds=10.0,
    timeout_per_attempt_name='RPC_DEFAULT_TIMEOUT',
    overall_budget_seconds=None,
    retryable_categories=frozenset(
        {
            FailureCategory.TRANSIENT_IO,
            FailureCategory.TIMEOUT,
            FailureCategory.NETWORK_UNAVAILABLE,
        }
    ),
    non_retryable_categories=frozenset(
        {
            FailureCategory.AUTHENTICATION_FAILED,
            FailureCategory.AUTHORIZATION_FAILED,
            FailureCategory.VALIDATION_ERROR,
        }
    ),
    bypass_breaker=False,  # Auth bypass via per-category default at executor level.
    breaker_name='comm.rpc_default',
    requires_idempotent=True,
)

DEAD_LETTER_DISPATCH_RETRY = RetryPolicy(
    name='DEAD_LETTER_DISPATCH_RETRY',
    max_attempts=1,  # single attempt per cycle; BL classifies retry decisions
    backoff_strategy='fixed',
    base_delay_seconds=0.0,
    max_delay_seconds=0.0,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset(),
    non_retryable_categories=frozenset(),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

BACKUP_RETRY = RetryPolicy(
    name='BACKUP_RETRY',
    max_attempts=1,  # no retry within run; next 6h tick is the retry
    backoff_strategy='fixed',
    base_delay_seconds=0.0,
    max_delay_seconds=0.0,
    timeout_per_attempt_name='BACKUP_TIMEOUT',
    overall_budget_seconds=120.0,  # F-015 — 120 s preserved
    retryable_categories=frozenset(),
    non_retryable_categories=frozenset(FailureCategory),  # all categories non-retryable
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

DB_TRANSIENT_RETRY = RetryPolicy(
    name='DB_TRANSIENT_RETRY',
    max_attempts=3,
    backoff_strategy='exponential_jitter',
    base_delay_seconds=0.05,
    max_delay_seconds=0.5,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset(
        {
            FailureCategory.DATABASE_TRANSIENT,
            FailureCategory.SERIALIZATION_FAILURE,
            FailureCategory.DEADLOCK,
        }
    ),
    non_retryable_categories=frozenset(
        {
            FailureCategory.DATABASE_CONSTRAINT,
            FailureCategory.VALIDATION_ERROR,
        }
    ),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)

NO_RETRY = RetryPolicy(
    name='NO_RETRY',
    max_attempts=1,
    backoff_strategy='fixed',
    base_delay_seconds=0.0,
    max_delay_seconds=0.0,
    timeout_per_attempt_name=None,
    overall_budget_seconds=None,
    retryable_categories=frozenset(),
    non_retryable_categories=frozenset(FailureCategory),
    bypass_breaker=False,
    breaker_name=None,
    requires_idempotent=True,
)


# Tuple of the 11 first-impl named policies (closed-list).
NAMED_RETRY_POLICIES: tuple[RetryPolicy, ...] = (
    SMB_FILE_OPERATION_RETRY,
    UPLOAD_STAGING_RETRY,
    ATOMIC_FILE_REPLACE_RETRY,
    EXPORT_WRITE_RETRY,
    IMPORT_FTS_RETRY,
    SCHEDULER_RESCHEDULE_RETRY,
    COMMUNICATION_REQUEST_RETRY,
    DEAD_LETTER_DISPATCH_RETRY,
    BACKUP_RETRY,
    DB_TRANSIENT_RETRY,
    NO_RETRY,
)


class RetryPolicyRegistry:
    """Closed-list registry of named retry policies.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.3``.
    """

    def __init__(self) -> None:
        self._by_name: dict[str, RetryPolicy] = {}

    def register(self, policy: RetryPolicy) -> None:
        """Register ``policy``. Duplicate name raises ValueError."""
        if policy.name in self._by_name:
            raise ValueError(f'RetryPolicyRegistry: {policy.name!r} already registered')
        self._by_name[policy.name] = policy

    def get(self, name: str) -> RetryPolicy:
        """Look up a policy by ``name``.

        Raises:
            UnknownRetryPolicyError: ``name`` not registered.
        """
        if name not in self._by_name:
            raise UnknownRetryPolicyError(f'retry policy {name!r} not registered')
        return self._by_name[name]

    def has(self, name: str) -> bool:
        return name in self._by_name

    def all(self) -> tuple[RetryPolicy, ...]:
        return tuple(self._by_name.values())


_DEFAULT_REGISTRY: RetryPolicyRegistry | None = None


def get_default_retry_policy_registry() -> RetryPolicyRegistry:
    """Return the lazily-built default registry pre-populated with the 11
    first-impl named policies.

    Tests that need isolation should construct their own ``RetryPolicyRegistry``.
    """
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        registry = RetryPolicyRegistry()
        for policy in NAMED_RETRY_POLICIES:
            registry.register(policy)
        _DEFAULT_REGISTRY = registry
    return _DEFAULT_REGISTRY
