"""``EventSubscriber`` Protocol.

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.2`.

Constructed by Lifecycle composition root and injected into consumer layers
(UI screens via Gateway, Logging operational subscribers, Application Services
that consume events, Communication for SSE re-publication on client side).

CRITICAL:
- Lambda subscribers REJECTED at registration (raises ``LambdaSubscriberRejected``).
- Local-function subscribers WARN (per F-004).
- Bound-method-of-local-class WARN (per EVT-02).
- Strong-ref enforced via the owner WeakRef (F-004).
- Owner is REQUIRED for WeakRef-based auto-cleanup (F-11).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared_primitives.events.delivery_policy import DeliveryPolicy
from shared_primitives.events.subscription import (
    SubscriberHandler,
    Subscription,
)


@runtime_checkable
class EventSubscriber(Protocol):
    """Subscribes to events from the in-process EventBus.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.2``.
    """

    def subscribe(
        self,
        event_descriptors: tuple[str, ...],
        handler: SubscriberHandler,
        owner: object,
        delivery_policy: DeliveryPolicy | None = None,
    ) -> Subscription:
        """Register ``handler`` for the given closed-list ``event_descriptors``.

        Args:
            event_descriptors: Tuple of closed-list ``EventNames.X`` constants
                — never raw string literals at call sites.
            handler: Top-level function or bound method of a long-lived
                instance. Must accept exactly one ``EventEnvelope`` argument
                and return ``None``.
            owner: Object whose lifetime gates this subscription. When the
                owner is garbage-collected, the subscription auto-releases.
                REQUIRED — passing ``None`` is forbidden in production paths;
                tests may use a long-lived sentinel object if there's no
                natural owner.
            delivery_policy: Optional per-subscription override of the
                registry default delivery policy.

        Returns:
            ``Subscription`` handle; call ``subscription.release()`` to
            detach explicitly. Idempotent.

        Raises:
            LambdaSubscriberRejected: ``handler`` is a lambda (anonymous
                ``<lambda>`` qualname).
            LocalClassMethodSubscriberRejected: ``handler`` is a bound
                method of a locally-defined class (EVT-02).
            UnknownEventError: any descriptor is not in the registry.
        """
        ...
