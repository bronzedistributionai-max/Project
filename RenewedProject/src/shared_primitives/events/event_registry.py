"""``EventDefinition`` + ``EventRegistry`` — closed-list of approved events.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §6` (Event Types and Ownership)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7`.

Adding / removing / renaming an event requires architecture amendment +
Manifest update. Registry is read-only at runtime; instantiated once at
primitive bootstrap (Lifecycle Phase 4).

CRITICAL static rule (per Blueprint §7.4.1 + §3.3):
- ``event_registry.py`` MUST reference ``EventNames.X`` constants when
  constructing ``EventDefinition`` — never raw string literals.
- ``tests/static/primitives/test_event_registry_uses_event_names_constants.py``
  enforces this at the AST level (Phase 1 commits the registry; the static
  check lands in a later phase together with the rest of §23 enforcement).

Phase 1 first-impl note:
- The registry is **partially populated** in Phase 1. The Cross-Cutting
  primitives publish 13 events (eventing observability + reliability events)
  themselves; those entries are committed here so that ``BreakerRegistry``
  / ``RetryExecutor`` / ``InProcessEventBus`` can publish their own
  operational events without external registration.
- Domain events owned by Database / Services / Communication / etc. are
  registered by their respective layers as they implement their phases
  (each layer's bootstrap will call ``registry.register(...)`` for its events).
- A static check (Phase 9 lifecycle) verifies that every constant in
  ``EventNames`` has a matching ``EventDefinition`` registered before
  Lifecycle exits Phase 4.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from shared_primitives.contracts.errors import CrossCuttingError
from shared_primitives.events.delivery_policy import DeliveryPolicy
from shared_primitives.events.event_envelope import (
    ProducerLayer,
    RedactionClassification,
)
from shared_primitives.events.event_names import EventNames


class UnknownEventError(CrossCuttingError):
    """Raised when looking up an event_name not in the registry.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.1``.
    """


class DuplicateEventNameError(CrossCuttingError):
    """Raised when registering an event_name that's already in the registry.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.1``.
    """


@dataclass(frozen=True, slots=True)
class EventDefinition:
    """Per-event-name metadata.

    Owner = layer that publishes (canonical owner; only this layer's code
    may publish — enforced via static check in Phase 9).
    Consumers = layers that subscribe (informational; not enforced at publish).

    Attributes:
        event_name: Closed-list per ``EventNames`` constants.
        payload_schema: Frozen dataclass type the payload must match.
            Phase 1 uses ``object`` for events whose payload schema is
            owned by a downstream layer (Database / Services / Communication
            / Logging) — those layers will re-register the event with the
            concrete schema type at their layer bootstrap.
        payload_schema_version: Bumps on payload shape change.
        owner_layer: Closed-list literal — only this layer may publish.
        consumer_layers: Informational tuple of subscribing layers.
        delivery_policy: Default delivery policy (subscriber MAY override
            per subscription).
        redaction_classification: Logging-future redaction guidance.
        is_committed_state: If True, publish MUST go through
            ``publish_after_commit(...)`` with a valid commit_hook.
        is_cross_process: If True, Communication transports via SSE.
        deprecated_since: Version when deprecated; ``None`` = active.
        replaced_by: New event_name if deprecated; ``None`` otherwise.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.2``.
    """

    event_name: str
    payload_schema: type
    payload_schema_version: int
    owner_layer: ProducerLayer
    consumer_layers: tuple[
        Literal[
            'database',
            'configuration',
            'business_logic',
            'services',
            'communication',
            'ui',
            'logging',
            'lifecycle',
            'cross_cutting',
        ],
        ...,
    ]
    delivery_policy: DeliveryPolicy
    redaction_classification: RedactionClassification
    is_committed_state: bool
    is_cross_process: bool
    deprecated_since: str | None = None
    replaced_by: str | None = None


class EventRegistry:
    """Closed-list registry of all approved events.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.1``.
    """

    def __init__(self) -> None:
        self._definitions: dict[str, EventDefinition] = {}

    def register(self, definition: EventDefinition) -> None:
        """Register an ``EventDefinition``.

        Raises:
            DuplicateEventNameError: if the event_name is already registered.
        """
        if definition.event_name in self._definitions:
            raise DuplicateEventNameError(
                f'event_name {definition.event_name!r} already registered'
            )
        self._definitions[definition.event_name] = definition

    def get(self, event_name: str) -> EventDefinition:
        """Look up the definition for ``event_name``.

        Raises:
            UnknownEventError: if the event_name is not registered.
        """
        if event_name not in self._definitions:
            raise UnknownEventError(f'event_name {event_name!r} not in registry')
        return self._definitions[event_name]

    def has(self, event_name: str) -> bool:
        """Return True iff ``event_name`` is registered."""
        return event_name in self._definitions

    def all(self) -> tuple[EventDefinition, ...]:
        """Return all registered definitions in registration order."""
        return tuple(self._definitions.values())

    def names(self) -> frozenset[str]:
        """Return the set of all registered event names."""
        return frozenset(self._definitions.keys())


# ---------------------------------------------------------------------- #
# Cross-Cutting self-published events (Phase 1 first-impl entries)
# ---------------------------------------------------------------------- #
# These events are published by the Cross-Cutting primitives themselves
# (Eventing + Reliability). They are registered eagerly at module import
# so the primitives can publish them without external registration.
#
# Domain events (cases.* / import.* / lifecycle.* / etc.) are registered
# by their owning layers when those layers implement their phases.
# ---------------------------------------------------------------------- #


# Marker payload schema for events whose concrete dataclass is owned by
# a downstream layer. Phase 1 uses ``_PendingPayloadSchema`` until the
# owning layer registers the real schema.
@dataclass(frozen=True, slots=True)
class _PendingPayloadSchema:
    """Placeholder payload schema. Replaced by the owning layer's real
    dataclass when that layer is implemented.
    """


# ---------------------------------------------------------------------- #
# Phase 1 self-registered events: Eventing observability + Reliability
# ---------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class EventingSubscriberFailedPayload:
    """Payload for ``eventing.subscriber.failed`` events.

    Emitted when a subscriber raises during dispatch. The publisher's
    failure-isolation guarantee (per Blueprint §9) ensures one failing
    subscriber doesn't break others.
    """

    subscriber_id: str
    original_event_id: str
    error_class: str


@dataclass(frozen=True, slots=True)
class EventingSlowSubscriberPayload:
    """Payload for ``eventing.slow_subscriber`` events.

    Emitted when a main-thread subscriber exceeds the configured
    slow-threshold (default 100 ms per Blueprint §8.10).
    """

    subscriber_id: str
    event_name: str
    duration_ms: float


@dataclass(frozen=True, slots=True)
class RetryAttemptPayload:
    """Payload for ``retry.attempt`` events."""

    operation_name: str
    attempt_number: int
    backoff_ms: float
    error_class: str


@dataclass(frozen=True, slots=True)
class RetryExhaustedPayload:
    """Payload for ``retry.exhausted`` events."""

    operation_name: str
    total_attempts: int
    last_error_class: str


@dataclass(frozen=True, slots=True)
class RetryBudgetExhaustedPayload:
    """Payload for ``retry.budget.exhausted`` events."""

    operation_name: str


@dataclass(frozen=True, slots=True)
class TimeoutExhaustedPayload:
    """Payload for ``timeout.exhausted`` events."""

    operation_name: str
    timeout_ms: float


@dataclass(frozen=True, slots=True)
class NestedRetryDetectedPayload:
    """Payload for ``nested_retry.detected`` events."""

    outer_operation: str
    inner_operation: str


@dataclass(frozen=True, slots=True)
class FailureClassifiedPayload:
    """Payload for ``failure.classified.{permanent,transient}`` events."""

    error_class: str
    operation_name: str


@dataclass(frozen=True, slots=True)
class CircuitBreakerOpenedPayload:
    """Payload for ``circuit_breaker.opened`` events."""

    name: str
    prior_state: str
    failure_count: int
    threshold: int


@dataclass(frozen=True, slots=True)
class CircuitBreakerStateChangedPayload:
    """Payload for ``circuit_breaker.closed`` and ``circuit_breaker.half_open``."""

    name: str


def _build_default_registry() -> EventRegistry:
    """Build a registry pre-populated with Cross-Cutting self-published events.

    Domain events (cases.* / import.* / lifecycle.* / etc.) are registered
    by their owning layers in later phases.
    """
    registry = EventRegistry()

    # ---- Eventing observability ----
    registry.register(
        EventDefinition(
            event_name=EventNames.EVENTING_SUBSCRIBER_FAILED,
            payload_schema=EventingSubscriberFailedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.EVENTING_SLOW_SUBSCRIBER,
            payload_schema=EventingSlowSubscriberPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )

    # ---- Reliability observability ----
    registry.register(
        EventDefinition(
            event_name=EventNames.RETRY_ATTEMPT,
            payload_schema=RetryAttemptPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.RETRY_EXHAUSTED,
            payload_schema=RetryExhaustedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.RETRY_BUDGET_EXHAUSTED,
            payload_schema=RetryBudgetExhaustedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.TIMEOUT_EXHAUSTED,
            payload_schema=TimeoutExhaustedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.NESTED_RETRY_DETECTED,
            payload_schema=NestedRetryDetectedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.FAILURE_CLASSIFIED_PERMANENT,
            payload_schema=FailureClassifiedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.FAILURE_CLASSIFIED_TRANSIENT,
            payload_schema=FailureClassifiedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging',),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )

    # ---- Circuit breaker state events ----
    registry.register(
        EventDefinition(
            event_name=EventNames.CIRCUIT_BREAKER_OPENED,
            payload_schema=CircuitBreakerOpenedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging', 'ui'),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.CIRCUIT_BREAKER_CLOSED,
            payload_schema=CircuitBreakerStateChangedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging', 'ui'),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    registry.register(
        EventDefinition(
            event_name=EventNames.CIRCUIT_BREAKER_HALF_OPEN,
            payload_schema=CircuitBreakerStateChangedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=('logging', 'ui'),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )

    return registry


# Module-level default registry. NOT a global event_bus — this is a
# closed-list registry of metadata, which is allowed per Blueprint §3.4.
# Consumers who need a fresh registry (tests) build their own with
# ``EventRegistry()``; production composition uses ``get_default_registry()``.
_DEFAULT_REGISTRY: EventRegistry | None = None


def get_default_registry() -> EventRegistry:
    """Return the process-wide default registry (lazily constructed).

    Intended for production use where a single closed-list registry is shared
    across the InProcessEventBus + Communication SSE mapping. Tests should
    construct their own ``EventRegistry()`` for isolation.
    """
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = _build_default_registry()
    return _DEFAULT_REGISTRY


def register_layer_events(registry: EventRegistry, definitions: Iterable[EventDefinition]) -> None:
    """Helper for layer bootstraps to bulk-register events.

    Each layer (Database / Services / Communication / etc.) calls this with
    its own list of ``EventDefinition`` instances during its phase bootstrap.
    """
    for definition in definitions:
        registry.register(definition)


__all__ = [
    'EventDefinition',
    'EventRegistry',
    'UnknownEventError',
    'DuplicateEventNameError',
    'get_default_registry',
    'register_layer_events',
    # Cross-Cutting self-published payloads
    'EventingSubscriberFailedPayload',
    'EventingSlowSubscriberPayload',
    'RetryAttemptPayload',
    'RetryExhaustedPayload',
    'RetryBudgetExhaustedPayload',
    'TimeoutExhaustedPayload',
    'NestedRetryDetectedPayload',
    'FailureClassifiedPayload',
    'CircuitBreakerOpenedPayload',
    'CircuitBreakerStateChangedPayload',
]


# Suppress unused-import warning for ``field`` (kept for future schema additions).
_ = field
