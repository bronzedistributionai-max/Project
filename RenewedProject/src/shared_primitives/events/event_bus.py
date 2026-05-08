"""``InProcessEventBus`` — local in-process event delivery.

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §9` (event bus)
+ §8 (publisher / subscriber Protocols)
+ §11 (post-commit discipline).

CRITICAL design decisions:
- NOT a module-level global. Constructed by Lifecycle composition root and
  injected into producer + consumer layers.
- Failure isolation: each subscriber dispatch wrapped in try/except;
  exceptions become ``eventing.subscriber.failed`` events; other subscribers
  continue.
- Slow-subscriber WARN: any subscriber exceeding the configured threshold
  (default 100 ms) emits ``eventing.slow_subscriber`` event.
- ``BACKGROUND`` policy raises ``NotImplementedError`` in Phase 1 (per §9.6
  first-impl note) — enabled by Configuration in a later phase.
- Closed bus silently drops new publishes with DEBUG log (per §9.7).
"""

from __future__ import annotations

import datetime as _dt
import logging
import threading
import time
from collections.abc import Mapping
from dataclasses import is_dataclass

from shared_primitives.contracts.errors import (
    PrimitiveAlreadyStartedError,
)
from shared_primitives.correlation.correlation_context import CorrelationContext
from shared_primitives.correlation.event_id import generate_event_id
from shared_primitives.events.delivery_policy import DeliveryPolicy
from shared_primitives.events.event_envelope import (
    ENVELOPE_SCHEMA_VERSION,
    EventEnvelope,
    ProcessRole,
    ProducerLayer,
)
from shared_primitives.events.event_names import EventNames
from shared_primitives.events.event_publisher import (
    CommitHook,
    CommittedEventBypassError,
    EventPayloadShapeError,
)
from shared_primitives.events.event_registry import (
    EventingSlowSubscriberPayload,
    EventingSubscriberFailedPayload,
    EventRegistry,
)
from shared_primitives.events.subscriber_registry import (
    SubscriberRegistry,
    _SubscriberEntry,
)
from shared_primitives.events.subscription import (
    SubscriberHandler,
    Subscription,
)
from shared_primitives.threading.main_thread_dispatcher import (
    MainThreadDispatcher,
    NoOpMainThreadDispatcher,
)

_LOGGER = logging.getLogger('shared_primitives.events.event_bus')

# Default slow-subscriber threshold (ms) for synchronous + main-thread
# dispatch. Per Architecture §9 + Open Question §29.10.
DEFAULT_SLOW_SUBSCRIBER_THRESHOLD_MS: float = 100.0


def _utc_iso_with_ms() -> str:
    """Return current UTC time as ISO 8601 with millisecond precision.

    Format: ``YYYY-MM-DDTHH:MM:SS.mmmZ`` (per Blueprint §6.6).
    """
    now = _dt.datetime.now(tz=_dt.UTC)
    # Truncate microseconds to milliseconds for the 3-digit suffix.
    ms = now.strftime('%Y-%m-%dT%H:%M:%S.') + f'{now.microsecond // 1000:03d}Z'
    return ms


def _payload_to_mapping(payload: object) -> Mapping[str, object]:
    """Convert a frozen-dataclass payload to a closed Mapping.

    Per Blueprint §6.9: payload type is closed-shape; raw ``dict`` is
    forbidden in production paths. We accept the dataclass instance and
    serialize via ``dataclasses.fields`` (NOT ``asdict`` — that recurses
    and loses immutability).

    For events with no domain payload (e.g. boot events), the empty
    mapping is acceptable.
    """
    if payload is None:
        return {}
    if isinstance(payload, Mapping):
        # Accept Mapping for tests + flexibility, but production code MUST
        # pass a dataclass instance (static check enforces in later phases).
        return payload
    if not is_dataclass(payload):
        raise EventPayloadShapeError(
            f'payload must be a frozen dataclass instance or Mapping; got {type(payload).__name__}'
        )
    # Build a flat mapping of field_name -> value (no recursion).
    from dataclasses import fields as _fields

    return {f.name: getattr(payload, f.name) for f in _fields(payload)}


class InProcessEventBus:
    """In-process EventBus + Publisher + Subscriber concrete.

    Implements ``EventPublisher`` + ``EventSubscriber`` Protocols.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §9``.
    """

    def __init__(
        self,
        registry: EventRegistry,
        subscriber_registry: SubscriberRegistry,
        main_thread_dispatcher: MainThreadDispatcher | None = None,
        producer_layer: ProducerLayer = 'cross_cutting',
        process_role: ProcessRole | None = None,
        slow_subscriber_threshold_ms: float = DEFAULT_SLOW_SUBSCRIBER_THRESHOLD_MS,
    ) -> None:
        self._registry = registry
        self._subs = subscriber_registry
        self._main_dispatcher: MainThreadDispatcher = (
            main_thread_dispatcher
            if main_thread_dispatcher is not None
            else NoOpMainThreadDispatcher()
        )
        self._producer_layer = producer_layer
        self._process_role = process_role
        self._slow_threshold_ms = slow_subscriber_threshold_ms
        self._closed = False
        self._started = False
        # Re-entrancy guard: while the bus is dispatching observability events
        # (eventing.subscriber.failed / eventing.slow_subscriber) it must not
        # re-trigger itself — otherwise a faulty observer subscriber would
        # infinitely recurse.
        self._dispatching_observability = threading.local()
        self._lock = threading.Lock()

    # ----------------------------------------------------------------- #
    # Lifecycle (Startable + Stoppable)
    # ----------------------------------------------------------------- #

    def start(self) -> None:
        """Start the bus.

        Phase 1: idempotent flag flip. Background queues land in later phases.
        """
        with self._lock:
            if self._started:
                raise PrimitiveAlreadyStartedError('InProcessEventBus already started')
            self._started = True

    def stop(self) -> None:
        """Drain pending dispatch and stop accepting new publications.

        Idempotent — second call is a no-op.
        """
        with self._lock:
            self._closed = True

    def close(self) -> None:
        """Alias for ``stop()`` (per Blueprint §8.1 ``EventPublisher.close()``)."""
        self.stop()

    # ----------------------------------------------------------------- #
    # EventPublisher Protocol
    # ----------------------------------------------------------------- #

    def publish(
        self,
        event_name: str,
        payload: object,
        correlation_context: CorrelationContext | None = None,
        causation_id: str | None = None,
    ) -> None:
        """Publish ``event_name`` synchronously.

        Raises:
            CommittedEventBypassError: event is committed-state — use
                ``publish_after_commit`` instead.
            UnknownEventError: ``event_name`` not in the registry.
        """
        if self._closed:
            _LOGGER.debug('eventing.publish_after_close event_name=%s', event_name)
            return

        envelope = self._build_envelope(
            event_name=event_name,
            payload=payload,
            correlation_context=correlation_context,
            causation_id=causation_id,
            committed=False,
        )
        self._dispatch_envelope(envelope)

    def publish_after_commit(
        self,
        event_name: str,
        payload: object,
        commit_hook: CommitHook,
        correlation_context: CorrelationContext | None = None,
        causation_id: str | None = None,
    ) -> None:
        """Register a post-commit hook to publish ``event_name`` after the
        owning transaction commits.

        Per Blueprint §11: on rollback the callback never fires — no phantom events.
        """
        if self._closed:
            _LOGGER.debug(
                'eventing.publish_after_commit_after_close event_name=%s',
                event_name,
            )
            return

        # Build envelope eagerly so payload validation fails inside the
        # transaction (caller's responsibility) rather than after commit.
        envelope = self._build_envelope(
            event_name=event_name,
            payload=payload,
            correlation_context=correlation_context,
            causation_id=causation_id,
            committed=True,
        )

        def _post_commit_callback() -> None:
            # Re-check closed state at commit time (Lifecycle may shut us
            # down between registration and commit).
            if self._closed:
                _LOGGER.debug(
                    'eventing.publish_after_commit_callback_after_close event_name=%s',
                    envelope.event_name,
                )
                return
            self._dispatch_envelope(envelope)

        commit_hook(_post_commit_callback)

    # ----------------------------------------------------------------- #
    # EventSubscriber Protocol
    # ----------------------------------------------------------------- #

    def subscribe(
        self,
        event_descriptors: tuple[str, ...],
        handler: SubscriberHandler,
        owner: object,
        delivery_policy: DeliveryPolicy | None = None,
    ) -> Subscription:
        """Register ``handler`` for the given closed-list ``event_descriptors``."""
        # Validate every descriptor is in the registry.
        for descriptor in event_descriptors:
            self._registry.get(descriptor)  # raises UnknownEventError
        return self._subs.add(
            descriptors=event_descriptors,
            handler=handler,
            owner=owner,
            delivery_policy=delivery_policy,
        )

    # ----------------------------------------------------------------- #
    # Envelope construction
    # ----------------------------------------------------------------- #

    def _build_envelope(
        self,
        event_name: str,
        payload: object,
        correlation_context: CorrelationContext | None,
        causation_id: str | None,
        committed: bool,
    ) -> EventEnvelope:
        """Build a frozen ``EventEnvelope`` with validation.

        Raises:
            UnknownEventError: name not in registry.
            CommittedEventBypassError: committed-state event published via
                non-commit path.
            EventPayloadShapeError: payload doesn't match registered schema.
        """
        definition = self._registry.get(event_name)

        # ---- Post-commit discipline (per §11.2) ----
        if definition.is_committed_state and not committed:
            raise CommittedEventBypassError(
                f'event {event_name!r} is committed-state — must be published '
                f'via publish_after_commit(...) with a valid commit_hook'
            )

        # ---- Payload shape validation ----
        # Phase 1 first-impl: type-check that ``payload`` is an instance of
        # the registered schema. ``_PendingPayloadSchema`` placeholders match
        # any payload (Phase 1 grace before owning layers register real schemas).
        schema = definition.payload_schema
        if schema is not object:
            if isinstance(payload, Mapping) and is_dataclass(schema):
                # Accept Mapping iff the registered schema is a dataclass —
                # tests + early-bootstrap may construct payloads as dicts.
                pass
            elif schema.__name__ == '_PendingPayloadSchema':
                # Owning layer hasn't registered the real schema yet.
                pass
            elif not isinstance(payload, schema):
                raise EventPayloadShapeError(
                    f'payload type {type(payload).__name__} does not match '
                    f'registered schema {schema.__name__} for {event_name!r}'
                )

        payload_mapping = _payload_to_mapping(payload)

        # ---- Build envelope ----
        event_id = generate_event_id()
        envelope = EventEnvelope(
            schema_version=ENVELOPE_SCHEMA_VERSION,
            event_name=event_name,
            event_id=event_id,
            correlation_id=(correlation_context.correlation_id if correlation_context else None),
            causation_id=causation_id,
            timestamp_utc=_utc_iso_with_ms(),
            producer_layer=self._producer_layer,
            scope=correlation_context.scope if correlation_context else None,
            user_hash=correlation_context.user_hash if correlation_context else None,
            role=self._process_role,
            payload=payload_mapping,
            delivery_policy=definition.delivery_policy,
            idempotency_key=event_id,  # First-impl default per §6.11.
            redaction_classification=definition.redaction_classification,
            payload_schema_version=definition.payload_schema_version,
        )
        return envelope

    # ----------------------------------------------------------------- #
    # Dispatch
    # ----------------------------------------------------------------- #

    def _dispatch_envelope(self, envelope: EventEnvelope) -> None:
        """Look up subscribers and dispatch with failure isolation."""
        entries = self._subs.for_event(envelope.event_name)
        for entry in entries:
            self._dispatch_one(entry, envelope)

    def _dispatch_one(self, entry: _SubscriberEntry, envelope: EventEnvelope) -> None:
        # Resolve handler — handles WeakMethod + WeakRef owner lifetimes.
        handler = entry.resolve_handler()
        if handler is None:
            # Owner / method GC'd — lazy cleanup (per Blueprint §9.3).
            self._subs.remove_dead_owner(entry)
            return

        # Determine effective delivery policy: per-subscription override
        # takes precedence over registry default.
        policy = entry.delivery_policy or envelope.delivery_policy

        if policy == DeliveryPolicy.SYNC_LOCAL:
            self._dispatch_sync(handler, envelope, entry)
        elif policy == DeliveryPolicy.MAIN_THREAD:
            self._dispatch_main_thread(handler, envelope, entry)
        elif policy == DeliveryPolicy.BACKGROUND:
            # First-impl: BACKGROUND policy raises (per §9.6).
            raise NotImplementedError(
                'BACKGROUND delivery policy is not enabled in first-impl. '
                'Phase 6+ may enable via Configuration.'
            )
        else:
            # Defensive: enum exhaustiveness checked at type level too.
            raise AssertionError(
                f'Unknown DeliveryPolicy {policy!r} on event {envelope.event_name!r}'
            )

    def _dispatch_sync(
        self,
        handler: SubscriberHandler,
        envelope: EventEnvelope,
        entry: _SubscriberEntry,
    ) -> None:
        start = time.monotonic()
        try:
            handler(envelope)
        except Exception as exc:
            self._publish_subscriber_failed(entry, envelope, exc)
        finally:
            duration_ms = (time.monotonic() - start) * 1000
            if duration_ms > self._slow_threshold_ms:
                self._publish_slow_subscriber(entry, envelope, duration_ms)

    def _dispatch_main_thread(
        self,
        handler: SubscriberHandler,
        envelope: EventEnvelope,
        entry: _SubscriberEntry,
    ) -> None:
        # Wrap in a closure that preserves failure isolation + slow-subscriber WARN.
        def _invoke() -> None:
            self._dispatch_sync(handler, envelope, entry)

        self._main_dispatcher.invoke_on_main_thread(_invoke)

    # ----------------------------------------------------------------- #
    # Observability events (failure isolation + slow subscriber)
    # ----------------------------------------------------------------- #

    def _publish_subscriber_failed(
        self,
        entry: _SubscriberEntry,
        envelope: EventEnvelope,
        exc: BaseException,
    ) -> None:
        """Emit ``eventing.subscriber.failed`` and log ERROR.

        Re-entrancy guard: if we're already dispatching an observability
        event, fall back to logging only (no recursion).
        """
        _LOGGER.error(
            'eventing.subscriber.failed event_name=%s subscriber_id=%s error_class=%s',
            envelope.event_name,
            entry.subscription_id,
            type(exc).__name__,
            exc_info=False,
        )
        if getattr(self._dispatching_observability, 'active', False):
            return
        self._dispatching_observability.active = True
        try:
            payload = EventingSubscriberFailedPayload(
                subscriber_id=str(entry.subscription_id),
                original_event_id=envelope.event_id,
                error_class=type(exc).__name__,
            )
            # Use direct dispatch path (avoid going through publish() which
            # would re-validate the payload schema).
            inner_envelope = self._build_envelope(
                event_name=EventNames.EVENTING_SUBSCRIBER_FAILED,
                payload=payload,
                correlation_context=None,
                causation_id=envelope.event_id,
                committed=False,
            )
            self._dispatch_envelope(inner_envelope)
        finally:
            self._dispatching_observability.active = False

    def _publish_slow_subscriber(
        self,
        entry: _SubscriberEntry,
        envelope: EventEnvelope,
        duration_ms: float,
    ) -> None:
        """Emit ``eventing.slow_subscriber`` and log WARN."""
        _LOGGER.warning(
            'eventing.slow_subscriber event_name=%s subscriber_id=%s '
            'duration_ms=%.2f threshold_ms=%.2f',
            envelope.event_name,
            entry.subscription_id,
            duration_ms,
            self._slow_threshold_ms,
        )
        if getattr(self._dispatching_observability, 'active', False):
            return
        self._dispatching_observability.active = True
        try:
            payload = EventingSlowSubscriberPayload(
                subscriber_id=str(entry.subscription_id),
                event_name=envelope.event_name,
                duration_ms=duration_ms,
            )
            inner_envelope = self._build_envelope(
                event_name=EventNames.EVENTING_SLOW_SUBSCRIBER,
                payload=payload,
                correlation_context=None,
                causation_id=envelope.event_id,
                committed=False,
            )
            self._dispatch_envelope(inner_envelope)
        finally:
            self._dispatching_observability.active = False


# ----------------------------------------------------------------------- #
# Factory
# ----------------------------------------------------------------------- #


def create_in_process_event_bus(
    registry: EventRegistry | None = None,
    main_thread_dispatcher: MainThreadDispatcher | None = None,
    producer_layer: ProducerLayer = 'cross_cutting',
    process_role: ProcessRole | None = None,
    slow_subscriber_threshold_ms: float = DEFAULT_SLOW_SUBSCRIBER_THRESHOLD_MS,
) -> InProcessEventBus:
    """Construct an ``InProcessEventBus`` with sensible defaults.

    Lifecycle composition root invokes this at Phase 4 with the production
    registry + Qt-specific MainThreadDispatcher; tests use ``NoOpMainThreadDispatcher``
    + a fresh ``EventRegistry``.

    Args:
        registry: Optional shared registry. When ``None``, creates a fresh
            empty ``EventRegistry`` — caller is responsible for registering
            domain events. Production composition typically passes the
            default registry.
        main_thread_dispatcher: Optional dispatcher. Defaults to a no-op
            (synchronous direct invocation) for headless / test contexts.
        producer_layer: This bus's producer-layer label for envelopes.
        process_role: ``server``, ``client``, ``standalone``, or ``None``.
        slow_subscriber_threshold_ms: Threshold for ``eventing.slow_subscriber``
            warnings.

    Returns:
        A constructed (but not yet started) ``InProcessEventBus``.
    """
    if registry is None:
        registry = EventRegistry()
    subscriber_registry = SubscriberRegistry()
    return InProcessEventBus(
        registry=registry,
        subscriber_registry=subscriber_registry,
        main_thread_dispatcher=main_thread_dispatcher,
        producer_layer=producer_layer,
        process_role=process_role,
        slow_subscriber_threshold_ms=slow_subscriber_threshold_ms,
    )
