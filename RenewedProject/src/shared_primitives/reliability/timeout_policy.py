"""``TimeoutPolicy`` frozen dataclass + 13 named first-impl policies + registry.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §15.2`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §18`.

CRITICAL invariants (RCG-001 / F-003):
- 13 SCREAMING_SNAKE timeout policies (NOT 20 lowercase.dotted).
- ``BACKUP_TIMEOUT = 120s`` preserved (F-015 invariant).
- Lifecycle phase-specific timings live in Lifecycle's ``LifecyclePhaseTimings``
  config (NOT in this registry).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from shared_primitives.contracts.errors import CrossCuttingError


class UnknownTimeoutPolicyError(CrossCuttingError):
    """Raised when looking up a timeout policy name not in the registry.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §18.7``.
    """


type OnTimeoutAction = Literal['raise', 'cancel_and_raise', 'log_and_continue']


@dataclass(frozen=True, slots=True)
class TimeoutPolicy:
    """Typed timeout policy.

    Attributes:
        name: Closed-list name (SCREAMING_SNAKE).
        timeout_seconds: Wall-clock budget. ``None`` for "no timeout —
            user-cancelable".
        cancellation_supported: If True, integrates with ``CancelToken``.
        on_timeout_action: How to handle timeout exhaustion.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §18.1``.
    """

    name: str
    timeout_seconds: float | None
    cancellation_supported: bool
    on_timeout_action: OnTimeoutAction


# ---------------------------------------------------------------------- #
# 13 first-impl named policies (per Blueprint §18.2 + Architecture §15.2)
# ---------------------------------------------------------------------- #

# F-015 invariant preserved: BACKUP_TIMEOUT = 120 seconds (NOT 60).
BACKUP_TIMEOUT = TimeoutPolicy(
    name='BACKUP_TIMEOUT',
    timeout_seconds=120.0,
    cancellation_supported=False,
    on_timeout_action='raise',
)

SHARE_PROBE_TIMEOUT = TimeoutPolicy(
    name='SHARE_PROBE_TIMEOUT',
    timeout_seconds=5.0,
    cancellation_supported=True,
    on_timeout_action='raise',
)

SHARE_RECOVERY_PROBE_TIMEOUT = TimeoutPolicy(
    name='SHARE_RECOVERY_PROBE_TIMEOUT',
    timeout_seconds=1.0,
    cancellation_supported=True,
    on_timeout_action='raise',
)

STAGING_PROMOTE_TIMEOUT = TimeoutPolicy(
    name='STAGING_PROMOTE_TIMEOUT',
    timeout_seconds=10.0,
    cancellation_supported=False,
    on_timeout_action='raise',
)

STAGING_HEARTBEAT_INTERVAL = TimeoutPolicy(
    name='STAGING_HEARTBEAT_INTERVAL',
    timeout_seconds=60.0,  # interval, not timeout
    cancellation_supported=False,
    on_timeout_action='log_and_continue',
)

CLEANUP_STAGED_TIMEOUT = TimeoutPolicy(
    name='CLEANUP_STAGED_TIMEOUT',
    timeout_seconds=5.0,
    cancellation_supported=True,
    on_timeout_action='raise',
)

CHANGE_LOG_POLL_TIMEOUT = TimeoutPolicy(
    name='CHANGE_LOG_POLL_TIMEOUT',
    timeout_seconds=30.0,
    cancellation_supported=True,
    on_timeout_action='raise',
)

RPC_DEFAULT_TIMEOUT = TimeoutPolicy(
    name='RPC_DEFAULT_TIMEOUT',
    timeout_seconds=30.0,
    cancellation_supported=True,
    on_timeout_action='raise',
)

JOB_SHUTDOWN_TIMEOUT = TimeoutPolicy(
    name='JOB_SHUTDOWN_TIMEOUT',
    timeout_seconds=10.0,
    cancellation_supported=True,
    on_timeout_action='log_and_continue',
)

WORKER_POOL_DRAIN_TIMEOUT = TimeoutPolicy(
    name='WORKER_POOL_DRAIN_TIMEOUT',
    timeout_seconds=10.0,
    cancellation_supported=True,
    on_timeout_action='log_and_continue',
)

IMPORT_OVERALL_TIMEOUT = TimeoutPolicy(
    name='IMPORT_OVERALL_TIMEOUT',
    timeout_seconds=None,  # user-cancelable
    cancellation_supported=True,
    on_timeout_action='raise',
)

EXPORT_OVERALL_TIMEOUT = TimeoutPolicy(
    name='EXPORT_OVERALL_TIMEOUT',
    timeout_seconds=None,  # user-cancelable
    cancellation_supported=True,
    on_timeout_action='raise',
)

SECRET_FETCH_TIMEOUT = TimeoutPolicy(
    name='SECRET_FETCH_TIMEOUT',
    timeout_seconds=5.0,
    cancellation_supported=True,
    on_timeout_action='raise',
)


NAMED_TIMEOUT_POLICIES: tuple[TimeoutPolicy, ...] = (
    BACKUP_TIMEOUT,
    SHARE_PROBE_TIMEOUT,
    SHARE_RECOVERY_PROBE_TIMEOUT,
    STAGING_PROMOTE_TIMEOUT,
    STAGING_HEARTBEAT_INTERVAL,
    CLEANUP_STAGED_TIMEOUT,
    CHANGE_LOG_POLL_TIMEOUT,
    RPC_DEFAULT_TIMEOUT,
    JOB_SHUTDOWN_TIMEOUT,
    WORKER_POOL_DRAIN_TIMEOUT,
    IMPORT_OVERALL_TIMEOUT,
    EXPORT_OVERALL_TIMEOUT,
    SECRET_FETCH_TIMEOUT,
)


class TimeoutPolicyRegistry:
    """Closed-list registry of named timeout policies."""

    def __init__(self) -> None:
        self._by_name: dict[str, TimeoutPolicy] = {}

    def register(self, policy: TimeoutPolicy) -> None:
        if policy.name in self._by_name:
            raise ValueError(f'TimeoutPolicyRegistry: {policy.name!r} already registered')
        self._by_name[policy.name] = policy

    def get(self, name: str) -> TimeoutPolicy:
        if name not in self._by_name:
            raise UnknownTimeoutPolicyError(f'timeout policy {name!r} not registered')
        return self._by_name[name]

    def has(self, name: str) -> bool:
        return name in self._by_name

    def all(self) -> tuple[TimeoutPolicy, ...]:
        return tuple(self._by_name.values())


_DEFAULT_REGISTRY: TimeoutPolicyRegistry | None = None


def get_default_timeout_policy_registry() -> TimeoutPolicyRegistry:
    """Return the lazily-built default registry pre-populated with the 13
    first-impl named policies.
    """
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        registry = TimeoutPolicyRegistry()
        for policy in NAMED_TIMEOUT_POLICIES:
            registry.register(policy)
        _DEFAULT_REGISTRY = registry
    return _DEFAULT_REGISTRY
