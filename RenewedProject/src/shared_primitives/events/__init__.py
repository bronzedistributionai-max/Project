"""Eventing primitive: typed events + closed-list registry + InProcessEventBus.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §5-§11`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §6-§11`.

Public surface:
- ``EventEnvelope`` frozen dataclass — all events flow as envelopes.
- ``DeliveryPolicy`` enum — SYNC_LOCAL / MAIN_THREAD / BACKGROUND.
- ``EventNames`` — canonical string constants (closed-list).
- ``EventDefinition`` + ``EventRegistry`` — closed-list registry.
- ``EventPublisher`` + ``EventSubscriber`` + ``Subscription`` Protocols.
- ``InProcessEventBus`` factory (NOT exported as a class — concretes via factory).

Forbidden:
- ``from PyQt6`` (UI implements concrete adapters at Phase 8).
- Raw event-name string literals (use ``EventNames.X``).
- Module-level ``event_bus`` global (event bus is INJECTED).
"""

from __future__ import annotations

from shared_primitives.events.delivery_policy import DeliveryPolicy
from shared_primitives.events.event_bus import (
    InProcessEventBus,
    create_in_process_event_bus,
)
from shared_primitives.events.event_envelope import EventEnvelope
from shared_primitives.events.event_names import EventNames
from shared_primitives.events.event_publisher import EventPublisher
from shared_primitives.events.event_registry import (
    EventDefinition,
    EventRegistry,
    UnknownEventError,
    get_default_registry,
)
from shared_primitives.events.event_subscriber import EventSubscriber
from shared_primitives.events.subscription import Subscription

__all__ = [
    # Frozen dataclasses + enums
    'EventEnvelope',
    'DeliveryPolicy',
    'EventDefinition',
    'Subscription',
    # Constants
    'EventNames',
    # Protocols
    'EventPublisher',
    'EventSubscriber',
    # Concretes (rare — usually via factory)
    'EventRegistry',
    'InProcessEventBus',
    # Factories
    'create_in_process_event_bus',
    'get_default_registry',
    # Errors
    'UnknownEventError',
]
