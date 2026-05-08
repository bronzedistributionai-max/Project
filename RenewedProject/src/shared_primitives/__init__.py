"""Cross-Cutting Primitives Package — Eventing + Reliability + supporting contracts.

Source-of-Truth:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §3.2` (Horizontal Owners).
- `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` (full architecture).
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5` (package layout).

Sub-packages (per Blueprint §5.1):
- ``events/``      — EventEnvelope + EventRegistry + Publisher / Subscriber Protocols
                     + InProcessEventBus + WeakRef-based subscriber registry.
- ``threading/``   — MainThreadDispatcher + CancelToken + ProgressCallback Protocols
                     (per §22.11 amendment — adjuncts to Eventing + Reliability).
- ``reliability/`` — RetryPolicy + RetryExecutor + TimeoutPolicy + CircuitBreaker
                     + BreakerRegistry + FailureClassifier + NestedRetryGuard
                     + ReliabilityContext bundle.
- ``correlation/`` — CorrelationContext + UUID4-hex ID generators.
- ``contracts/``   — Result[T, E] + lifecycle Protocols + cross-cutting typed errors.

NOT INCLUDED (per Blueprint §5.2 + II-07):
- ``shared_primitives/file_safety/`` — File Safety lives at ``utils/file_safety/``
  (path/name validation only). AtomicFileOps EXCLUDED.
- ``shared_primitives/compatibility/`` — N/A in rewrite-from-scratch
  (no legacy ``utils/event_bus.py`` to adapt).

Public API: each sub-package exports its Protocol surface, frozen dataclasses,
enums, typed exceptions, and factory functions. Concrete classes are usually
constructed by Lifecycle composition root (Phase 9) and injected via Protocols
into consumer layers — direct concrete imports are reserved for the composition
root and tests.
"""

from __future__ import annotations

# Re-export the most-used public types at the top level for convenience.
# Heavy machinery (concrete InProcessEventBus, CircuitBreaker, etc.) is
# accessed via the sub-package import path to keep ``shared_primitives``'s
# public surface lean.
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
from shared_primitives.correlation import (
    CorrelationContext,
    generate_correlation_id,
    generate_event_id,
    generate_job_id,
    generate_request_id,
)
from shared_primitives.events import (
    DeliveryPolicy,
    EventDefinition,
    EventEnvelope,
    EventNames,
    EventPublisher,
    EventRegistry,
    EventSubscriber,
    InProcessEventBus,
    Subscription,
    UnknownEventError,
    create_in_process_event_bus,
    get_default_registry,
)
from shared_primitives.reliability import (
    NAMED_RETRY_POLICIES,
    NAMED_TIMEOUT_POLICIES,
    BreakerRegistry,
    BreakerState,
    CircuitBreaker,
    CircuitOpenError,
    DefaultFailureClassifier,
    FailureCategory,
    FailureClassifier,
    NestedRetryGuard,
    ReliabilityContext,
    RetryBudgetExhaustedError,
    RetryExecutor,
    RetryExhaustedError,
    RetryPolicy,
    RetryPolicyRegistry,
    TimeoutPolicy,
    TimeoutPolicyRegistry,
    create_nested_retry_guard,
    get_default_retry_policy_registry,
    get_default_timeout_policy_registry,
)
from shared_primitives.threading import (
    CancelToken,
    MainThreadDispatcher,
    NoOpCancelToken,
    NoOpMainThreadDispatcher,
    ProgressCallback,
    ProgressUpdate,
)

__all__ = [
    # ---- Contracts ----
    'CrossCuttingError',
    'Failure',
    'LambdaSubscriberRejected',
    'LifecycleAware',
    'LocalClassMethodSubscriberRejected',
    'NestedRetryDetectedError',
    'OperationCancelledError',
    'PrimitiveAlreadyStartedError',
    'PrimitiveNotStartedError',
    'Result',
    'Startable',
    'Stoppable',
    'Success',
    # ---- Correlation ----
    'CorrelationContext',
    'generate_correlation_id',
    'generate_event_id',
    'generate_job_id',
    'generate_request_id',
    # ---- Events ----
    'DeliveryPolicy',
    'EventDefinition',
    'EventEnvelope',
    'EventNames',
    'EventPublisher',
    'EventRegistry',
    'EventSubscriber',
    'InProcessEventBus',
    'Subscription',
    'UnknownEventError',
    'create_in_process_event_bus',
    'get_default_registry',
    # ---- Reliability ----
    'BreakerRegistry',
    'BreakerState',
    'CircuitBreaker',
    'CircuitOpenError',
    'DefaultFailureClassifier',
    'FailureCategory',
    'FailureClassifier',
    'NAMED_RETRY_POLICIES',
    'NAMED_TIMEOUT_POLICIES',
    'NestedRetryGuard',
    'ReliabilityContext',
    'RetryBudgetExhaustedError',
    'RetryExecutor',
    'RetryExhaustedError',
    'RetryPolicy',
    'RetryPolicyRegistry',
    'TimeoutPolicy',
    'TimeoutPolicyRegistry',
    'create_nested_retry_guard',
    'get_default_retry_policy_registry',
    'get_default_timeout_policy_registry',
    # ---- Threading ----
    'CancelToken',
    'MainThreadDispatcher',
    'NoOpCancelToken',
    'NoOpMainThreadDispatcher',
    'ProgressCallback',
    'ProgressUpdate',
]
