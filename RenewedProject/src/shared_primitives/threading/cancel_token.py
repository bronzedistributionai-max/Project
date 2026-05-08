"""``CancelToken`` Protocol — Reliability cancellation adjunct.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §15` + `§22.11` (amendment 2)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §13`.

Cooperative cancellation rules:
- Workers MUST check ``is_cancelled()`` at safe checkpoints.
- ``cancel()`` is idempotent: calling twice is a no-op.
- ``QThread.terminate()`` is FORBIDDEN — never force-kill workers (Snake.md 5.7).
- ``RetryExecutor`` checks the token between attempts; on cancel, exits at the
  next attempt boundary with ``OperationCancelledError``.

Why a Protocol here:
- The concrete ``CancelToken`` lives in Services & Jobs WorkerPool (per
  Architecture §22.11 amendment 2) because it integrates with the WorkerPool's
  job-tracking infrastructure.
- A ``NoOpCancelToken`` exists for code paths that don't support cancellation
  (or for tests that bypass the token).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class CancelToken(Protocol):
    """Cooperative cancellation token.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §13``.
    """

    def is_cancelled(self) -> bool:
        """Return True iff cancellation has been requested.

        Workers poll this at safe checkpoints. Must be cheap (atomic read);
        called frequently from inner loops.
        """
        ...

    def cancel(self) -> None:
        """Request cancellation. Idempotent — second call is a no-op.

        Side effect: ``is_cancelled()`` returns True for all subsequent calls.
        Does NOT interrupt the worker thread directly — workers must observe
        the flag at their own safe checkpoints.
        """
        ...

    def raise_if_cancelled(self) -> None:
        """Raise ``OperationCancelledError`` if ``is_cancelled()`` is True.

        Convenience for workers that want to abort with a typed exception.

        Raises:
            OperationCancelledError: when cancellation has been requested.
        """
        ...


class NoOpCancelToken:
    """Cancel token that never signals cancellation.

    Used by:
    - Code paths that genuinely cannot be cancelled (e.g. atomic critical sections).
    - Unit tests that don't exercise cancellation behaviour.

    Calling ``cancel()`` is silently ignored to preserve idempotency expectations.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §13``.
    """

    def is_cancelled(self) -> bool:
        """Always returns False."""
        return False

    def cancel(self) -> None:
        """No-op. The token never enters the cancelled state."""

    def raise_if_cancelled(self) -> None:
        """No-op. Never raises (since ``is_cancelled()`` is always False)."""
