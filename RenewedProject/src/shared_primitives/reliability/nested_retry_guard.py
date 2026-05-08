"""``NestedRetryGuard`` — tripwire that detects retry-inside-retry.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §11`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §15` + §16.5.

Architecture §11 forbids nested retries to prevent retry storms. The guard
tracks active retry calls per thread via ``threading.local`` and emits
``nested_retry.detected`` (with WARN log) when a retry is invoked while
another is in flight on the same thread.

First-impl: WARN only — does NOT abort the inner retry. Tracks frequency
to inform a future stricter policy (per Blueprint §16.5).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from shared_primitives.events.event_names import EventNames

if TYPE_CHECKING:
    from shared_primitives.events.event_publisher import EventPublisher

_LOGGER = logging.getLogger('shared_primitives.reliability.nested_retry_guard')


class NestedRetryGuard:
    """Per-thread tracker of retry-in-flight state.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §16.5``.
    """

    def __init__(self, event_publisher: EventPublisher | None = None) -> None:
        self._publisher = event_publisher
        self._tls = threading.local()

    @contextmanager
    def guard(self, operation_name: str) -> Iterator[None]:
        """Context manager that records a retry-in-flight for ``operation_name``.

        On entry: if another retry is already in flight on this thread,
        emit ``nested_retry.detected`` event and WARN log.

        On exit: pop the operation name from the per-thread stack.

        Usage::

            with nested_retry_guard.guard("operation_x"):
                # ... retry loop ...
        """
        stack: list[str] = getattr(self._tls, 'stack', [])
        outer_operation: str | None = stack[-1] if stack else None

        if outer_operation is not None:
            _LOGGER.warning(
                'nested_retry.detected outer=%s inner=%s (first-impl WARN only — does NOT abort)',
                outer_operation,
                operation_name,
            )
            self._safe_publish(
                EventNames.NESTED_RETRY_DETECTED,
                {
                    'outer_operation': outer_operation,
                    'inner_operation': operation_name,
                },
            )

        stack = list(stack)
        stack.append(operation_name)
        self._tls.stack = stack
        try:
            yield
        finally:
            current = getattr(self._tls, 'stack', [])
            if current:
                # Defensive: the top of the stack should be ``operation_name``.
                # If it isn't, we still pop to keep the stack honest.
                self._tls.stack = current[:-1]

    def is_active(self) -> bool:
        """Return True if any retry is currently in flight on this thread."""
        stack: list[str] = getattr(self._tls, 'stack', [])
        return bool(stack)

    def current_stack(self) -> tuple[str, ...]:
        """Return the current per-thread retry stack (for diagnostics)."""
        stack: list[str] = getattr(self._tls, 'stack', [])
        return tuple(stack)

    def _safe_publish(self, event_name: str, payload: dict[str, object]) -> None:
        if self._publisher is None:
            return
        try:
            self._publisher.publish(event_name=event_name, payload=payload)
        except Exception:
            _LOGGER.exception('nested_retry_guard.publish_failed event=%s', event_name)


def create_nested_retry_guard(
    event_publisher: EventPublisher | None = None,
) -> NestedRetryGuard:
    """Factory for the default nested-retry guard."""
    return NestedRetryGuard(event_publisher=event_publisher)
