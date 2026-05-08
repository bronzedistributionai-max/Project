"""``EventPublisher`` Protocol.

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.1`.

Constructed by Lifecycle composition root and injected into producer layers
(Services Application Services, Communication, Database via post-commit hook,
Lifecycle, Reliability primitive, Configuration, Logging-via-approved-adapter).

CRITICAL:
- Module-level ``event_bus`` global is FORBIDDEN (per Architecture Rules §7.1
  + Manifest §6 anti-patterns). The publisher is INJECTED.
- Raw event-name string literals are FORBIDDEN at call sites (per §3.3).
  Always use ``EventNames.X`` constants.
- Committed-state events MUST go through ``publish_after_commit(...)`` —
  direct ``publish(...)`` for committed-state events raises
  ``CommittedEventBypassError`` (per §11.2).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from shared_primitives.contracts.errors import CrossCuttingError
from shared_primitives.correlation.correlation_context import CorrelationContext

# Database transaction commit hook type alias (PEP 695 ``type`` statement).
# Per Database Architecture §12.1.2: ``TransactionContext.commit_hook``
# returns a callable that registers a zero-arg callback to fire AFTER commit
# and BEFORE ``__exit__`` returns. Phase 4 will provide the concrete
# ``CommitHookRegistrar``.
# Phase 1 declares it as a Protocol-ish callable type so the publisher
# Protocol can compile without importing Phase 4 modules.
type CommitHook = Callable[[Callable[[], None]], None]


class CommittedEventBypassError(CrossCuttingError):
    """Raised when ``EventPublisher.publish(...)`` is invoked for an event whose
    ``EventDefinition.is_committed_state`` is True.

    Such events MUST go through ``publish_after_commit(...)`` so they only
    fire after the underlying transaction commits.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §11.2``.
    """


class EventPayloadShapeError(CrossCuttingError):
    """Raised when a payload's shape doesn't match the registered schema.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §6.15``.
    """


@runtime_checkable
class EventPublisher(Protocol):
    """Publishes events through the in-process EventBus.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §8.1``.
    """

    def publish(
        self,
        event_name: str,
        payload: object,
        correlation_context: CorrelationContext | None = None,
        causation_id: str | None = None,
    ) -> None:
        """Publish a non-committed-state event synchronously.

        Args:
            event_name: Closed-list ``EventNames.X`` constant — never a raw
                literal at call sites.
            payload: Frozen dataclass instance matching the registered
                payload schema.
            correlation_context: Optional explicit correlation propagation;
                defaults to no correlation in Phase 1.
            causation_id: Optional ``event_id`` of the event that caused this
                event.

        Raises:
            UnknownEventError: ``event_name`` not registered.
            CommittedEventBypassError: event is committed-state — use
                ``publish_after_commit`` instead.
            EventPayloadShapeError: payload shape doesn't match registered schema.
        """
        ...

    def publish_after_commit(
        self,
        event_name: str,
        payload: object,
        commit_hook: CommitHook,
        correlation_context: CorrelationContext | None = None,
        causation_id: str | None = None,
    ) -> None:
        """Publish a committed-state event AFTER the transaction commits.

        Registers a zero-arg callback via ``commit_hook`` that fires the
        actual publish only after the Database transaction commits. On
        rollback the callback never runs — no phantom events.

        Args:
            event_name: Closed-list ``EventNames.X`` constant.
            payload: Frozen dataclass payload.
            commit_hook: Callable obtained from ``TransactionContext.commit_hook``.
                Phase 1 accepts any compatible callable; Phase 4 wires the
                concrete Database hook.
            correlation_context: Optional explicit correlation.
            causation_id: Optional causation chain.

        Raises:
            UnknownEventError: ``event_name`` not registered.
            EventPayloadShapeError: payload shape doesn't match registered schema.
        """
        ...

    def close(self) -> None:
        """Drain pending main-thread / background dispatch and stop accepting
        new publications. Idempotent — second call is a no-op.

        Lifecycle invokes this during graceful shutdown.
        """
        ...
