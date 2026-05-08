"""``Subscription`` lifecycle dataclass + ``SubscriberHandler`` typedef.

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.2-§8.4`.

Subscriptions:
- WeakRef-based: when the owner is garbage-collected, the subscription
  auto-releases (preserves F-11).
- Explicit ``release()`` is idempotent (second call is a no-op).
- ``BaseWindow`` (Phase 8) tracks subscriptions and releases them in
  ``closeEvent``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shared_primitives.events.event_envelope import EventEnvelope


# Subscriber handler type alias.
# Per §8.3: a top-level function or bound method of a long-lived object.
# Lambdas REJECTED at registration; local-function / local-class methods WARN.
SubscriberHandler = Callable[['EventEnvelope'], None]


@dataclass(frozen=True, slots=True)
class Subscription:
    """Subscription handle returned by ``EventSubscriber.subscribe``.

    Auto-released when the owner is garbage-collected (WeakRef cleanup
    per F-11). Explicit ``release()`` supported for tests + non-WeakRef-eligible
    callers.

    Attributes:
        descriptors: Tuple of event_names this subscription receives.
        owner_id: ``id(owner)`` at registration time. Used for identity-based
            cleanup (F-11). Note: this is NOT a strong reference — the actual
            WeakRef lives inside ``SubscriberRegistry``.
        release: Idempotent zero-arg callable that detaches the subscription.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.2``.
    """

    descriptors: tuple[str, ...]
    owner_id: int
    release: Callable[[], None]
