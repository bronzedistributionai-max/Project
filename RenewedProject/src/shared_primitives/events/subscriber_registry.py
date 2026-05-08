"""``SubscriberRegistry`` — WeakRef-based subscription tracking.

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.5`:
preserves F-004 (strong-ref handlers) + F-11 (identity-based cleanup) +
EVT-02 (bound-method-of-local-class warning) + lambda rejection.

Implementation notes:
- The registry stores ``weakref.WeakMethod`` for bound methods (so the
  WeakRef survives even though Python wraps each ``obj.method`` access
  in a fresh ``builtin_method`` each time).
- For top-level functions (no ``__self__``), we store a strong reference
  to the function alongside a ``weakref.ref(owner)`` for cleanup.
- Lambdas are REJECTED at registration (raise ``LambdaSubscriberRejected``).
- Local-class methods are REJECTED (raise ``LocalClassMethodSubscriberRejected``)
  because the local-class instance disappears when the enclosing function
  returns, leaving the WeakRef dangling.
- Local FUNCTION subscribers (defined inside another function) emit a WARN
  log (per F-004) but are accepted — they're a documented preservation
  invariant.
"""

from __future__ import annotations

import logging
import threading
import weakref
from dataclasses import dataclass

from shared_primitives.contracts.errors import (
    LambdaSubscriberRejected,
    LocalClassMethodSubscriberRejected,
)
from shared_primitives.events.delivery_policy import DeliveryPolicy
from shared_primitives.events.subscription import (
    SubscriberHandler,
    Subscription,
)

_LOGGER = logging.getLogger('shared_primitives.events.subscriber_registry')


@dataclass(slots=True)
class _SubscriberEntry:
    """Internal record per subscription.

    Stored in ``SubscriberRegistry._by_event[event_name]``.
    """

    subscription_id: int
    event_name: str
    # WeakRef to the owner; when the owner is GC'd, the entry is dropped
    # at next dispatch (lazy cleanup per §9.3).
    owner_ref: weakref.ReferenceType[object]
    # The handler. For bound methods we store ``weakref.WeakMethod`` so
    # the method release tracks owner lifetime. For top-level functions
    # we store a strong reference (no need for WeakRef — the function
    # lives at module scope).
    handler_holder: weakref.WeakMethod[SubscriberHandler] | SubscriberHandler
    delivery_policy: DeliveryPolicy | None  # None = use registry default
    is_method: bool

    def resolve_handler(self) -> SubscriberHandler | None:
        """Resolve the handler if both owner and method are still alive."""
        if isinstance(self.handler_holder, weakref.WeakMethod):
            return self.handler_holder()
        # Top-level function — owner is the module; check owner_ref still alive.
        if self.owner_ref() is None:
            return None
        # ``handler_holder`` is the strong function reference.
        return self.handler_holder


class SubscriberRegistry:
    """Thread-safe WeakRef-tracked subscriptions per event_name.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.5``.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_event: dict[str, list[_SubscriberEntry]] = {}
        # Monotonic subscription_id source for identity-based cleanup.
        self._next_id: int = 1

    def add(
        self,
        descriptors: tuple[str, ...],
        handler: SubscriberHandler,
        owner: object,
        delivery_policy: DeliveryPolicy | None = None,
    ) -> Subscription:
        """Register ``handler`` for the given ``descriptors`` under ``owner``.

        Raises:
            LambdaSubscriberRejected: ``handler`` is a lambda.
            LocalClassMethodSubscriberRejected: ``handler`` is a bound method
                of a locally-defined class (EVT-02).
            TypeError: ``handler`` is not callable, or ``owner`` is None.
        """
        if owner is None:
            raise TypeError('SubscriberRegistry.add: owner is required (F-004 / F-11)')

        self._validate_handler(handler)

        with self._lock:
            owner_ref: weakref.ReferenceType[object] = weakref.ref(owner)

            # Detect bound method vs top-level function.
            is_method = hasattr(handler, '__self__') and handler.__self__ is not None
            # For bound methods we use WeakMethod (the registry releases when
            # the bound object dies). For top-level functions the strong ref
            # is fine — owner_ref still tracks the consumer's lifetime.
            handler_holder: weakref.WeakMethod[SubscriberHandler] | SubscriberHandler = (
                weakref.WeakMethod(handler) if is_method else handler
            )

            sub_ids: list[int] = []
            for event_name in descriptors:
                sub_id = self._next_id
                self._next_id += 1
                sub_ids.append(sub_id)
                entry = _SubscriberEntry(
                    subscription_id=sub_id,
                    event_name=event_name,
                    owner_ref=owner_ref,
                    handler_holder=handler_holder,
                    delivery_policy=delivery_policy,
                    is_method=is_method,
                )
                self._by_event.setdefault(event_name, []).append(entry)

            owner_id = id(owner)
            descriptors_copy = descriptors

        def _release() -> None:
            self._remove_subscription_ids(set(sub_ids))

        return Subscription(
            descriptors=descriptors_copy,
            owner_id=owner_id,
            release=_release,
        )

    def _remove_subscription_ids(self, sub_ids: set[int]) -> None:
        """Idempotently drop entries by ``subscription_id``."""
        with self._lock:
            for event_name, entries in list(self._by_event.items()):
                kept = [e for e in entries if e.subscription_id not in sub_ids]
                if not kept:
                    del self._by_event[event_name]
                elif len(kept) != len(entries):
                    self._by_event[event_name] = kept

    def for_event(self, event_name: str) -> tuple[_SubscriberEntry, ...]:
        """Return current entries for ``event_name`` (snapshot tuple).

        Lazy cleanup: dead WeakRef entries are pruned during dispatch
        (per Blueprint §9.3) by the EventBus, not here.
        """
        with self._lock:
            return tuple(self._by_event.get(event_name, ()))

    def remove_dead_owner(self, entry: _SubscriberEntry) -> None:
        """Drop a single dead entry (called by EventBus dispatch on GC detection)."""
        with self._lock:
            entries = self._by_event.get(entry.event_name)
            if entries is None:
                return
            kept = [e for e in entries if e.subscription_id != entry.subscription_id]
            if not kept:
                del self._by_event[entry.event_name]
            else:
                self._by_event[entry.event_name] = kept

    def event_names(self) -> frozenset[str]:
        """Return the set of event_names with at least one subscription."""
        with self._lock:
            return frozenset(self._by_event.keys())

    def total_subscriptions(self) -> int:
        """Return the total subscription count across all events
        (informational; counts dead-but-not-yet-pruned entries)."""
        with self._lock:
            return sum(len(entries) for entries in self._by_event.values())

    # ----------------------------------------------------------------- #
    # Validation
    # ----------------------------------------------------------------- #

    @staticmethod
    def _validate_handler(handler: SubscriberHandler) -> None:
        """Reject lambdas + local-class methods; warn on local functions.

        Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.3``.
        """
        if not callable(handler):
            raise TypeError(
                f'SubscriberRegistry: handler must be callable, got {type(handler).__name__}'
            )

        qualname = getattr(handler, '__qualname__', '')
        name = getattr(handler, '__name__', '')

        # ---- Lambda rejection (per F-004 + Manifest §6) ----
        if name == '<lambda>' or '<lambda>' in qualname:
            raise LambdaSubscriberRejected(
                'Lambda subscribers are forbidden. Subscribers MUST be '
                'top-level functions or bound methods of long-lived objects '
                '(per Cross-Cutting Blueprint §8.3 + F-004 invariant).'
            )

        # ---- Bound-method-of-local-class rejection (EVT-02) ----
        # Heuristic: a bound method whose qualname contains '<locals>' was
        # declared inside a function — its class disappears when the function
        # returns, leaving the WeakRef dangling.
        if hasattr(handler, '__self__'):
            self_obj = handler.__self__
            owner_class = type(self_obj)
            owner_qualname = getattr(owner_class, '__qualname__', '')
            if '<locals>' in owner_qualname:
                raise LocalClassMethodSubscriberRejected(
                    f'Bound method of locally-defined class '
                    f'{owner_qualname!r} is forbidden as subscriber '
                    '(EVT-02 invariant). Move the class to module scope '
                    'or convert to a top-level function.'
                )

        # ---- Local-FUNCTION subscriber WARN (per F-004) ----
        if '<locals>' in qualname and not hasattr(handler, '__self__'):
            _LOGGER.warning(
                'Local-function subscriber registered: %s. '
                'F-004 preserves this for backward compatibility but it '
                "is fragile (the function may be GC'd before the owner). "
                'Prefer top-level functions or bound methods of long-lived '
                'objects.',
                qualname or name,
            )
