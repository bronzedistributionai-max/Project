"""Cross-cutting supporting contracts (Protocol-only adjuncts).

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` amendment:
- `Result[T, E]` generic typed dataclass.
- `start()` / `stop()` lifecycle Protocols.
- Cross-cutting typed exception base classes.

These are NOT new primitives — they are minimal supporting contracts consumed
by Eventing + Reliability + every downstream layer.
"""

from __future__ import annotations

from shared_primitives.contracts.errors import (
    CrossCuttingError,
    LambdaSubscriberRejected,
    LocalClassMethodSubscriberRejected,
    NestedRetryDetectedError,
    OperationCancelledError,
    PrimitiveAlreadyStartedError,
    PrimitiveNotStartedError,
)
from shared_primitives.contracts.lifecycle_hooks import (
    LifecycleAware,
    Startable,
    Stoppable,
)
from shared_primitives.contracts.result import Failure, Result, Success

__all__ = [
    # Result type
    'Result',
    'Success',
    'Failure',
    # Lifecycle Protocols
    'Startable',
    'Stoppable',
    'LifecycleAware',
    # Typed exceptions
    'CrossCuttingError',
    'LambdaSubscriberRejected',
    'LocalClassMethodSubscriberRejected',
    'NestedRetryDetectedError',
    'OperationCancelledError',
    'PrimitiveAlreadyStartedError',
    'PrimitiveNotStartedError',
]
