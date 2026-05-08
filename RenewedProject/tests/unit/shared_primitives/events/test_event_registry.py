"""Tests for ``EventRegistry`` + default registry pre-population."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from shared_primitives.events import (
    DeliveryPolicy,
    EventDefinition,
    EventNames,
    EventRegistry,
    UnknownEventError,
    get_default_registry,
)
from shared_primitives.events.event_registry import DuplicateEventNameError


@dataclass(frozen=True, slots=True)
class _DummyPayload:
    field: int


def _make_definition(event_name: str = 'test.event') -> EventDefinition:
    return EventDefinition(
        event_name=event_name,
        payload_schema=_DummyPayload,
        payload_schema_version=1,
        owner_layer='cross_cutting',
        consumer_layers=('logging',),
        delivery_policy=DeliveryPolicy.SYNC_LOCAL,
        redaction_classification='safe',
        is_committed_state=False,
        is_cross_process=False,
    )


def test_registry_register_and_get():
    registry = EventRegistry()
    definition = _make_definition()
    registry.register(definition)

    fetched = registry.get('test.event')
    assert fetched is definition


def test_registry_unknown_event_raises():
    registry = EventRegistry()
    with pytest.raises(UnknownEventError):
        registry.get('non.existent')


def test_registry_duplicate_registration_raises():
    registry = EventRegistry()
    registry.register(_make_definition())
    with pytest.raises(DuplicateEventNameError):
        registry.register(_make_definition())


def test_registry_has_predicate():
    registry = EventRegistry()
    assert registry.has('test.event') is False
    registry.register(_make_definition())
    assert registry.has('test.event') is True


def test_registry_all_returns_tuple():
    registry = EventRegistry()
    registry.register(_make_definition('a.b'))
    registry.register(_make_definition('c.d'))

    all_defs = registry.all()
    assert isinstance(all_defs, tuple)
    assert len(all_defs) == 2


def test_default_registry_includes_eventing_observability_events():
    """Cross-Cutting self-published events are pre-registered."""
    registry = get_default_registry()
    assert registry.has(EventNames.EVENTING_SUBSCRIBER_FAILED)
    assert registry.has(EventNames.EVENTING_SLOW_SUBSCRIBER)


def test_default_registry_includes_reliability_events():
    """Reliability operational events are pre-registered."""
    registry = get_default_registry()
    assert registry.has(EventNames.RETRY_ATTEMPT)
    assert registry.has(EventNames.RETRY_EXHAUSTED)
    assert registry.has(EventNames.RETRY_BUDGET_EXHAUSTED)
    assert registry.has(EventNames.TIMEOUT_EXHAUSTED)
    assert registry.has(EventNames.NESTED_RETRY_DETECTED)
    assert registry.has(EventNames.FAILURE_CLASSIFIED_PERMANENT)
    assert registry.has(EventNames.FAILURE_CLASSIFIED_TRANSIENT)


def test_default_registry_includes_circuit_breaker_events():
    """Circuit-breaker state events are pre-registered."""
    registry = get_default_registry()
    assert registry.has(EventNames.CIRCUIT_BREAKER_OPENED)
    assert registry.has(EventNames.CIRCUIT_BREAKER_CLOSED)
    assert registry.has(EventNames.CIRCUIT_BREAKER_HALF_OPEN)


def test_event_names_has_audit_log_failure_canonical():
    """F-006 reconciliation: canonical name is `audit_log.failure`."""
    assert EventNames.AUDIT_LOG_FAILURE == 'audit_log.failure'


def test_event_names_has_maintenance_orphan_reconciliation():
    """Batch 19F semantic split: separate event for orphan reconciliation."""
    assert (
        EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED
        == 'maintenance.orphan_reconciliation_failed'
    )


def test_default_registry_is_singleton():
    """Two calls to get_default_registry return the same instance."""
    a = get_default_registry()
    b = get_default_registry()
    assert a is b
