"""Cross-cutting typed exception base classes.

Per `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 5)
+ `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §19.3` (typed-exception
classification table).

These base classes are subclassed by each layer. The Reliability primitive's
``FailureClassifier`` maps typed exceptions → ``FailureCategory``.

CRITICAL:
- Do NOT add layer-specific errors here (those live in the owning layer).
- Do NOT add domain errors here (those live in business_logic).
- Only cross-cutting errors that the Cross-Cutting primitives themselves raise.
"""

from __future__ import annotations


class CrossCuttingError(Exception):
    """Base class for all errors raised by Cross-Cutting primitives.

    Subclassed by Eventing + Reliability + Threading errors. Each layer
    defines its own typed errors (e.g. Database ``RepositoryError``,
    Communication ``CommunicationUnavailableError``); they MAY but need
    NOT subclass ``CrossCuttingError``.
    """


# ---------------------------------------------------------------------------
# Eventing-related errors (raised by EventBus / SubscriberRegistry)
# ---------------------------------------------------------------------------


class LambdaSubscriberRejected(CrossCuttingError):
    """Raised when ``EventBus.subscribe`` receives a lambda subscriber.

    Lambdas have ambiguous identity (anonymous ``<lambda>``) which breaks
    F-11's identity-based unsubscribe and EVT-02's bound-method-of-local-class
    rejection. Subscribers MUST be top-level functions or bound methods of
    long-lived objects.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.3``.
    """


class LocalClassMethodSubscriberRejected(CrossCuttingError):
    """Raised when ``EventBus.subscribe`` receives a bound method of a local class.

    Local-class instances disappear when the enclosing function returns,
    leaving the WeakRef-bound subscription dangling. Per EVT-02 invariant.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.3``.
    """


# ---------------------------------------------------------------------------
# Reliability-related errors (raised by RetryExecutor / CircuitBreaker /
# NestedRetryGuard / TimeoutPolicy)
# ---------------------------------------------------------------------------


class NestedRetryDetectedError(CrossCuttingError):
    """Raised when ``RetryExecutor.execute`` is invoked while another retry
    is already in flight on the same thread.

    Architecture §11 forbids retry-inside-retry to prevent retry storms.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §11`` +
    ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §15``.
    """


class OperationCancelledError(CrossCuttingError):
    """Raised when a long-running operation observes ``CancelToken.is_cancelled()``
    at a safe checkpoint.

    Per Snake.md 5.7: cancellation is cooperative. ``QThread.terminate()`` is
    forbidden. Workers raise this to exit early.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §15`` +
    ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §13``.
    """


# ---------------------------------------------------------------------------
# Lifecycle errors
# ---------------------------------------------------------------------------


class PrimitiveAlreadyStartedError(CrossCuttingError):
    """Raised when ``Startable.start()`` is invoked on an already-started primitive.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §22.11``
    (lifecycle Protocols).
    """


class PrimitiveNotStartedError(CrossCuttingError):
    """Raised when an operation is attempted on a primitive that hasn't been started.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §22.11``
    (lifecycle Protocols).
    """
