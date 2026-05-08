"""Cooperative cancellation primitive (Phase 6 Step 4).

Per Services & Jobs Implementation Blueprint §28 Step 4 + Architecture §5.

The ``CancellationToken`` / ``CancellationTokenSource`` pair models
cooperative cancellation across worker boundaries. Callers (Application
Services) hold the source; workers (long-running operations) hold the
token and check it at safe-point boundaries.

Conventions (per Architecture §5):

- A token can be cancelled at most once. Once cancelled, ``is_cancelled``
  is permanently ``True`` (no resume semantics).
- Workers MUST check the token at coarse-grained safe points (per-row,
  per-batch) — fine-grained per-byte checks are wasteful.
- ``raise_if_cancelled()`` is the canonical "I'd like to bail now if
  cancellation has been requested" call.
"""

from __future__ import annotations

from threading import Event


class CancellationError(Exception):
    """Raised by ``CancellationToken.raise_if_cancelled()``.

    Application Services catch this at their boundary and map it to a
    ``ServiceError`` with ``ServiceErrorCode.GENERIC_OPERATION_CANCELLED``.
    """


class CancellationToken:
    """Read-only cancellation handle held by workers.

    Per Architecture §5. Construction is internal; callers obtain a token
    from ``CancellationTokenSource.token``.

    Attributes are read-only by convention; the only state-mutating call is
    on the source side.
    """

    __slots__ = ('_event',)

    def __init__(self, event: Event) -> None:
        self._event = event

    @property
    def is_cancelled(self) -> bool:
        """``True`` once cancellation has been requested."""
        return self._event.is_set()

    def wait_for_cancel(self, timeout_seconds: float | None = None) -> bool:
        """Block until cancellation is requested or timeout elapses.

        Useful for worker loops that have nothing to do (e.g. waiting on
        a queue) — they can wait on the cancellation event instead of
        sleeping in a loop.

        Returns:
            ``True`` if cancellation was requested; ``False`` on timeout.
        """
        return self._event.wait(timeout_seconds)

    def raise_if_cancelled(self) -> None:
        """Raise ``CancellationError`` if cancellation has been requested."""
        if self._event.is_set():
            raise CancellationError('operation cancelled')


class CancellationTokenSource:
    """Owns a ``CancellationToken`` and the cancel signal.

    Per Architecture §5. Application Services construct the source, hand
    the token to workers, and call ``cancel()`` to signal.
    """

    __slots__ = ('_event', '_token')

    def __init__(self) -> None:
        self._event = Event()
        self._token = CancellationToken(self._event)

    @property
    def token(self) -> CancellationToken:
        """The read-only handle to give to workers."""
        return self._token

    @property
    def is_cancelled(self) -> bool:
        """``True`` once ``cancel()`` has been called."""
        return self._event.is_set()

    def cancel(self) -> None:
        """Signal cancellation. Idempotent — safe to call multiple times."""
        self._event.set()


__all__ = [
    'CancellationError',
    'CancellationToken',
    'CancellationTokenSource',
]
