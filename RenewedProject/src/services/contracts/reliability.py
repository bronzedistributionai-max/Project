"""Reliability primitive Protocol projections (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §11
+ Cross-Cutting Architecture §19 (Services row — PRIMARY consumer of
Reliability).

Services consume Reliability primitives — ``RetryExecutor``,
``BreakerRegistry`` (returns ``CircuitBreakerHandle``), ``TimeoutPolicy``,
``FailureClassifier`` — via injection (TW-02). Module-level retry loops or
``CircuitBreaker`` globals are forbidden (Phase 6 D-04). Concrete
construction lives in Phase 9 Lifecycle composition root.

These Protocol projections describe what services need from the Phase 1
``shared_primitives.reliability`` package without importing the concrete
classes. Phase 1's concrete implementations satisfy these Protocols
structurally.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar, runtime_checkable

T = TypeVar('T')


@runtime_checkable
class RetryExecutor(Protocol):
    """Executes a callable with retry semantics defined by an injected policy.

    Per Phase 1 ``shared_primitives.reliability`` + Phase 6 D-04.

    Services NEVER write ``for attempt in range(...)`` retry loops; they
    call ``executor.run(callable_, classify=classifier)`` and the executor
    handles retry, backoff, jitter, breaker integration.

    Implementations:

    - Perform retry per the policy bound to the executor at construction.
    - Classify failures via the optional ``classify`` parameter (defaults
      to executor-bound classifier).
    - Re-raise the final exception (not a wrapper) so callers can map
      domain-specific exception types to ``ServiceErrorCode``.
    """

    def run(
        self,
        operation: Callable[[], T],
        *,
        classify: FailureClassifier | None = None,
        breaker: CircuitBreakerHandle | None = None,
    ) -> T: ...


@runtime_checkable
class FailureClassifier(Protocol):
    """Classifies an exception as retryable / non-retryable / breaker-tripping.

    Per Phase 1 ``shared_primitives.reliability`` + Cross-Cutting §19.

    Implementations are stateless. Returns a stable string identifier from
    a Phase-1 classification taxonomy (e.g.
    ``'retryable_transient'`` / ``'non_retryable'`` / ``'breaker_tripping'``).
    """

    def classify(self, exc: BaseException) -> str: ...


@runtime_checkable
class CircuitBreakerHandle(Protocol):
    """Per-resource circuit breaker handle returned by ``BreakerRegistry.get``.

    Per Phase 1 ``shared_primitives.reliability``.

    Services interact with the breaker handle (open / closed / half-open)
    via the ``RetryExecutor`` — they typically don't query state directly.
    Direct introspection (``is_open``) is provided for diagnostic surfaces.
    """

    @property
    def name(self) -> str:
        """Stable resource name (e.g. ``'database.write'``)."""
        ...

    @property
    def is_open(self) -> bool:
        """``True`` when the breaker rejects requests."""
        ...


@runtime_checkable
class BreakerRegistry(Protocol):
    """Registry of named ``CircuitBreakerHandle`` instances.

    Per Phase 1 ``shared_primitives.reliability``.

    Services obtain a handle by name (``registry.get('database.write')``)
    and pass it into the ``RetryExecutor.run(...)`` call. Per Phase 6 D-04,
    services NEVER create ``CircuitBreaker`` instances at module level.
    """

    def get(self, name: str) -> CircuitBreakerHandle: ...


@runtime_checkable
class TimeoutPolicy(Protocol):
    """Operation timeout policy.

    Per Phase 1 ``shared_primitives.reliability``.

    Services pass a ``TimeoutPolicy`` to operations that need a per-call
    timeout (e.g. external HTTP / file I/O orchestration). The policy
    answers ``timeout_seconds_for(operation_name)``.
    """

    def timeout_seconds_for(self, operation_name: str) -> float: ...


__all__ = [
    'BreakerRegistry',
    'CircuitBreakerHandle',
    'FailureClassifier',
    'RetryExecutor',
    'TimeoutPolicy',
]
