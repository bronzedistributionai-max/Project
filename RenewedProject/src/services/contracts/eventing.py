"""``EventPublisher`` Protocol projection (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §11 +
Cross-Cutting Architecture §19 (Services row — PRIMARY publisher).

Services publish domain events through an injected ``EventPublisher``.
Concrete construction lives in Phase 9 (Lifecycle composition root). The
Protocol projection here is intentionally minimal — services don't need
event-bus internals; they need ``publish(name, payload, *, scope)``.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class EventPublisher(Protocol):
    """Publish a typed domain event to the event bus.

    Per Phase 1 ``shared_primitives.events`` + Cross-Cutting §19.

    Implementations are responsible for:

    - Correlating with the ``IdentityContext.correlation_id`` provided by
      the caller (services pass it via the ``scope`` keyword for cross-process
      routing).
    - Buffering / async dispatch / failure isolation per Phase 1 contracts.
    - Idempotent re-publish handling (services may emit duplicate-ID events
      during retries; the bus deduplicates by ``event_id``).

    Args:
        name: Stable event name from ``EventNames`` (snake_case
            ``'group.subname'``). Raw string literals are forbidden by
            Phase 6 D-05 (CI-grep enforced).
        payload: Frozen dict-like payload (services pass a tuple of
            ``(key, value)`` pairs or a dict; bus is responsible for
            immutability).
        scope: Tenant / data-scope identifier (typically
            ``identity_context.scope``).
        correlation_id: Per-event correlation id; default is propagated by
            the bus from ``contextvar`` if omitted.

    Returns:
        ``None`` — publish is fire-and-forget at the API boundary;
        delivery guarantees live inside the bus implementation.

    Raises:
        Implementations may raise ``EventPublishError`` (Phase 1) on bus
        unavailability; services catch + map to ``ServiceError`` with
        ``ServiceErrorCode.EVENTING_PUBLISH_FAILED``.
    """

    def publish(
        self,
        name: str,
        payload: dict[str, Any] | tuple[tuple[str, Any], ...],
        *,
        scope: str,
        correlation_id: str | None = None,
    ) -> None: ...


__all__ = ['EventPublisher']
