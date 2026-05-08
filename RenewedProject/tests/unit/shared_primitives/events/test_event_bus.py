"""Tests for ``InProcessEventBus`` + ``SubscriberRegistry``.

Coverage:
- Lambda subscribers REJECTED (F-004 / Blueprint §8.3).
- Local-class methods REJECTED (EVT-02).
- Sync dispatch invokes subscribers in registration order.
- Subscriber failure isolated; other subscribers continue.
- ``eventing.subscriber.failed`` event emitted on subscriber exception.
- ``eventing.slow_subscriber`` event emitted when threshold exceeded.
- ``UnknownEventError`` on subscribe with unknown event_name.
- Closed bus silently drops new publishes.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import pytest

from shared_primitives.contracts.errors import (
    LambdaSubscriberRejected,
    LocalClassMethodSubscriberRejected,
)
from shared_primitives.events import (
    DeliveryPolicy,
    EventDefinition,
    EventEnvelope,
    EventNames,
    EventRegistry,
    UnknownEventError,
    create_in_process_event_bus,
)


@dataclass(frozen=True, slots=True)
class _PingPayload:
    note: str


def _build_test_bus():
    """Build a fresh bus with a registered ``test.ping`` event."""
    registry = EventRegistry()
    registry.register(
        EventDefinition(
            event_name='test.ping',
            payload_schema=_PingPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=(),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    # Also register the eventing observability events so failure-isolation
    # event dispatches don't fail registry lookup.
    from shared_primitives.events.event_registry import (
        EventingSlowSubscriberPayload,
        EventingSubscriberFailedPayload,
    )

    registry.register(
        EventDefinition(
            event_name=EventNames.EVENTING_SUBSCRIBER_FAILED,
            payload_schema=EventingSubscriberFailedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=(),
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
            consumer_layers=(),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    bus = create_in_process_event_bus(registry=registry)
    return bus


# -------------------------------------------------------------------- #
# Test owner harness
# -------------------------------------------------------------------- #


class _Owner:
    """Long-lived owner whose method serves as a subscriber."""

    def __init__(self) -> None:
        self.received: list[EventEnvelope] = []

    def on_event(self, envelope: EventEnvelope) -> None:
        self.received.append(envelope)


def _module_subscriber(envelope: EventEnvelope) -> None:
    """Top-level module function — valid subscriber."""
    _module_subscriber.received.append(envelope)  # type: ignore[attr-defined]


_module_subscriber.received = []  # type: ignore[attr-defined]


# -------------------------------------------------------------------- #
# Subscriber registration
# -------------------------------------------------------------------- #


def test_subscribe_and_publish_synchronous():
    bus = _build_test_bus()
    owner = _Owner()
    bus.subscribe(
        event_descriptors=('test.ping',),
        handler=owner.on_event,
        owner=owner,
    )
    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))
    assert len(owner.received) == 1
    assert owner.received[0].event_name == 'test.ping'
    assert owner.received[0].payload == {'note': 'hi'}


def test_subscribers_invoked_in_registration_order():
    bus = _build_test_bus()
    order: list[str] = []
    o1 = _Owner()
    o2 = _Owner()
    o3 = _Owner()

    def make_handler(label: str):
        def _handler(envelope: EventEnvelope) -> None:
            order.append(label)

        _handler.__qualname__ = f'_handler_{label}'
        return _handler

    # NOTE: handler functions need module-scope qualnames to avoid
    # local-function WARN. We bypass via direct __qualname__ override.
    h1 = make_handler('a')
    h1.__qualname__ = 'h1_module_scope'
    h2 = make_handler('b')
    h2.__qualname__ = 'h2_module_scope'
    h3 = make_handler('c')
    h3.__qualname__ = 'h3_module_scope'

    bus.subscribe(('test.ping',), h1, owner=o1)
    bus.subscribe(('test.ping',), h2, owner=o2)
    bus.subscribe(('test.ping',), h3, owner=o3)

    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))
    assert order == ['a', 'b', 'c']


def test_subscribe_with_unknown_event_raises():
    bus = _build_test_bus()
    owner = _Owner()
    with pytest.raises(UnknownEventError):
        bus.subscribe(
            event_descriptors=('not.in.registry',),
            handler=owner.on_event,
            owner=owner,
        )


# -------------------------------------------------------------------- #
# Lambda + local-class rejection (F-004 / EVT-02)
# -------------------------------------------------------------------- #


def test_lambda_subscriber_rejected():
    bus = _build_test_bus()
    owner = _Owner()
    with pytest.raises(LambdaSubscriberRejected):
        bus.subscribe(
            event_descriptors=('test.ping',),
            handler=lambda envelope: None,
            owner=owner,
        )


def test_local_class_method_subscriber_rejected():
    """Bound method of a class defined inside a function is REJECTED (EVT-02)."""
    bus = _build_test_bus()

    class _LocalOwner:
        def handler(self, envelope: EventEnvelope) -> None:
            pass

    instance = _LocalOwner()
    with pytest.raises(LocalClassMethodSubscriberRejected):
        bus.subscribe(
            event_descriptors=('test.ping',),
            handler=instance.handler,
            owner=instance,
        )


def test_owner_required():
    bus = _build_test_bus()
    with pytest.raises(TypeError):
        bus.subscribe(
            event_descriptors=('test.ping',),
            handler=_module_subscriber,
            owner=None,  # type: ignore[arg-type]
        )


# -------------------------------------------------------------------- #
# Failure isolation (per Blueprint §8.8)
# -------------------------------------------------------------------- #


class _BoomOwner:
    def on_event(self, envelope: EventEnvelope) -> None:
        raise RuntimeError('boom')


def test_subscriber_exception_does_not_break_other_subscribers():
    bus = _build_test_bus()
    boom = _BoomOwner()
    good = _Owner()
    bus.subscribe(('test.ping',), boom.on_event, owner=boom)
    bus.subscribe(('test.ping',), good.on_event, owner=good)

    # Publishing must NOT raise even though the first subscriber raises.
    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))
    assert len(good.received) == 1


def test_subscriber_failure_emits_observability_event():
    bus = _build_test_bus()
    boom = _BoomOwner()
    observer = _Owner()
    bus.subscribe(('test.ping',), boom.on_event, owner=boom)
    bus.subscribe(
        (EventNames.EVENTING_SUBSCRIBER_FAILED,),
        observer.on_event,
        owner=observer,
    )

    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))

    # Exactly one ``eventing.subscriber.failed`` envelope expected.
    assert len(observer.received) == 1
    failed_envelope = observer.received[0]
    assert failed_envelope.event_name == EventNames.EVENTING_SUBSCRIBER_FAILED
    assert failed_envelope.payload['error_class'] == 'RuntimeError'


# -------------------------------------------------------------------- #
# Closed bus silently drops publishes
# -------------------------------------------------------------------- #


def test_closed_bus_drops_publishes():
    bus = _build_test_bus()
    owner = _Owner()
    bus.subscribe(('test.ping',), owner.on_event, owner=owner)
    bus.close()
    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))
    assert owner.received == []


# -------------------------------------------------------------------- #
# Subscription release (idempotent)
# -------------------------------------------------------------------- #


def test_subscription_release_is_idempotent():
    bus = _build_test_bus()
    owner = _Owner()
    sub = bus.subscribe(('test.ping',), owner.on_event, owner=owner)
    sub.release()
    sub.release()  # Must not raise.
    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))
    assert owner.received == []


# -------------------------------------------------------------------- #
# Slow subscriber WARN (per Blueprint §8.10)
# -------------------------------------------------------------------- #


class _SlowOwner:
    def __init__(self, sleep_seconds: float) -> None:
        self._sleep = sleep_seconds

    def on_event(self, envelope: EventEnvelope) -> None:
        time.sleep(self._sleep)


def test_slow_subscriber_emits_observability_event():
    """A subscriber exceeding the threshold emits ``eventing.slow_subscriber``."""
    registry = EventRegistry()
    registry.register(
        EventDefinition(
            event_name='test.ping',
            payload_schema=_PingPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=(),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    from shared_primitives.events.event_registry import (
        EventingSlowSubscriberPayload,
        EventingSubscriberFailedPayload,
    )

    registry.register(
        EventDefinition(
            event_name=EventNames.EVENTING_SUBSCRIBER_FAILED,
            payload_schema=EventingSubscriberFailedPayload,
            payload_schema_version=1,
            owner_layer='cross_cutting',
            consumer_layers=(),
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
            consumer_layers=(),
            delivery_policy=DeliveryPolicy.SYNC_LOCAL,
            redaction_classification='safe',
            is_committed_state=False,
            is_cross_process=False,
        )
    )
    # Set a low threshold so the test runs quickly.
    bus = create_in_process_event_bus(registry=registry, slow_subscriber_threshold_ms=10.0)
    slow = _SlowOwner(sleep_seconds=0.05)  # 50 ms > 10 ms threshold
    observer = _Owner()
    bus.subscribe(('test.ping',), slow.on_event, owner=slow)
    bus.subscribe(
        (EventNames.EVENTING_SLOW_SUBSCRIBER,),
        observer.on_event,
        owner=observer,
    )

    bus.publish(event_name='test.ping', payload=_PingPayload(note='hi'))
    assert len(observer.received) == 1
    assert observer.received[0].event_name == EventNames.EVENTING_SLOW_SUBSCRIBER
