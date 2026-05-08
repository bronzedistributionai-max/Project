"""Tests for ``EventEnvelope`` frozen dataclass."""

from __future__ import annotations

import pytest

from shared_primitives.events import DeliveryPolicy, EventEnvelope
from shared_primitives.events.event_envelope import ENVELOPE_SCHEMA_VERSION


def _make_envelope(**overrides: object) -> EventEnvelope:
    base: dict[str, object] = dict(
        schema_version=ENVELOPE_SCHEMA_VERSION,
        event_name='test.event',
        event_id='a' * 32,
        correlation_id=None,
        causation_id=None,
        timestamp_utc='2026-05-07T12:00:00.000Z',
        producer_layer='cross_cutting',
        scope=None,
        user_hash=None,
        role=None,
        payload={},
        delivery_policy=DeliveryPolicy.SYNC_LOCAL,
        idempotency_key=None,
        redaction_classification='safe',
        payload_schema_version=1,
    )
    base.update(overrides)
    return EventEnvelope(**base)  # type: ignore[arg-type]


def test_envelope_construction_with_required_fields():
    env = _make_envelope()
    assert env.event_name == 'test.event'
    assert env.schema_version == ENVELOPE_SCHEMA_VERSION
    assert env.delivery_policy is DeliveryPolicy.SYNC_LOCAL


def test_envelope_is_frozen():
    env = _make_envelope()
    with pytest.raises((AttributeError, TypeError)):
        env.event_name = 'other'  # type: ignore[misc]


def test_envelope_first_impl_schema_version_is_1():
    assert ENVELOPE_SCHEMA_VERSION == 1


def test_envelope_payload_can_be_arbitrary_mapping():
    env = _make_envelope(payload={'key': 'value', 'count': 42})
    assert env.payload == {'key': 'value', 'count': 42}


def test_envelope_role_is_optional():
    env = _make_envelope(role='server')
    assert env.role == 'server'
    env_none = _make_envelope(role=None)
    assert env_none.role is None
