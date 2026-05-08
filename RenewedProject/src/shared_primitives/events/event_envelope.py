"""``EventEnvelope`` frozen dataclass.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §6` (Event Schema)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §6.1`.

Closed-list standard fields. New fields require ``schema_version`` bump.
Payload type validated against ``EventRegistry`` per ``event_name``.

Constructed via ``EventPublisher.publish(...)`` factory — never directly.
The factory:
1. Validates ``event_name`` against ``EventRegistry``.
2. Validates payload shape against registered schema.
3. Generates ``event_id``.
4. Inherits correlation_id / scope / role / user_hash from ``CorrelationContext``.
5. Sets ``timestamp_utc``.
6. Computes ``idempotency_key`` (default = event_id).
7. Determines ``delivery_policy`` from registry.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from shared_primitives.events.delivery_policy import DeliveryPolicy

# Closed-list of producer layer identifiers (per Blueprint §6.1 line 715-717).
# NOTE: ``cross_cutting`` is the canonical name for the Cross-Cutting Primitives
# layer (NOT ``shared_primitives``).
ProducerLayer = Literal[
    'database',
    'configuration',
    'business_logic',
    'services',
    'communication',
    'ui',
    'logging',
    'lifecycle',
    'cross_cutting',
]

# Process role (per Blueprint §6.1 line 720).
ProcessRole = Literal['server', 'client', 'standalone']

# Redaction classification (per Blueprint §6.12).
RedactionClassification = Literal['safe', 'redacted', 'sensitive']


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    """Canonical envelope for every event published via Cross-Cutting Eventing.

    All fields are immutable (frozen). Subscribers MUST NOT mutate the
    envelope or the payload (which itself is a frozen dataclass per the
    registry schema).

    Attributes:
        schema_version: Envelope-level schema version. ``= 1`` for first impl;
            bumps when ``EventEnvelope`` structural shape changes (per §6.12.1).
        event_name: Closed-list event name from ``EventRegistry`` / ``EventNames``.
        event_id: 32-char lowercase UUID4 hex (per §6.3 / §20).
        correlation_id: Cross-process chain identifier (per §20). May be ``None``
            in early bootstrap before correlation is established.
        causation_id: Optional ``event_id`` of the event that caused this event
            (per §6.5). ``None`` when no clear causation exists.
        timestamp_utc: ISO 8601 UTC with millisecond precision
            (e.g. ``"2026-05-08T12:34:56.789Z"``). Generated at publish time.
        producer_layer: Closed-list literal identifying the publishing layer
            (per §6.7).
        scope: UI active workspace context — UI-side state, NOT identity authority
            (per §5.5 / §6.8). ``None`` outside UI workspace.
        user_hash: Logging-future-owned 16-hex per ``LOG-SENT-05`` per-install
            salt; NEVER the raw user identifier (per §6.8).
        role: Process role at publish time (per §6.8).
        payload: Closed-shape mapping per ``event_name``. The payload value
            for first-impl is the dataclass instance's ``dataclasses.asdict``
            output OR the dataclass instance itself (immutable). Static check
            forbids raw ``dict`` here in any production path.
        delivery_policy: How subscribers receive the event (per §9).
        idempotency_key: Subscriber-side dedup key (per §6.11). First-impl:
            equals ``event_id`` unless the publisher overrides.
        redaction_classification: Logging-future redaction guidance (per §6.12).
        payload_schema_version: Per-event-type version (per §6.12.1).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §6.1``.
    """

    schema_version: int
    event_name: str
    event_id: str
    correlation_id: str | None
    causation_id: str | None
    timestamp_utc: str
    producer_layer: ProducerLayer
    scope: str | None
    user_hash: str | None
    role: ProcessRole | None
    payload: Mapping[str, object]
    delivery_policy: DeliveryPolicy
    idempotency_key: str | None
    redaction_classification: RedactionClassification
    payload_schema_version: int


# The first-impl envelope schema version. Bump when ``EventEnvelope`` adds /
# removes / re-types a standard field.
ENVELOPE_SCHEMA_VERSION: int = 1
