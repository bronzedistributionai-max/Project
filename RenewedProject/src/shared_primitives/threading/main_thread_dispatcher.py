"""``MainThreadDispatcher`` Protocol — Eventing main-thread marshalling adjunct.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 1)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §12`.

Why a Protocol here (not a concrete):
- Eventing primitive guarantees subscribers with ``delivery_policy=MAIN_THREAD``
  execute on the Qt main thread regardless of publisher thread (F-01 / F-003).
- The Qt-specific concrete (``QtMainThreadDispatcher``) cannot live in
  ``shared_primitives/`` because PyQt imports are forbidden here (Blueprint §23.1).
- Server mode uses ``NoOpMainThreadDispatcher`` (synchronous direct invocation)
  because there's no Qt event loop.
- Tests use a ``FakeMainThreadDispatcher`` that captures invocations.

Forbidden:
- Direct ``QMetaObject.invokeMethod`` outside the UI compose concrete (Blueprint §23.1).
- Background-thread direct widget mutation (Snake.md threading rules).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable


@runtime_checkable
class MainThreadDispatcher(Protocol):
    """Marshal a callable onto the main / UI thread.

    Concrete implementations:
    - ``QtMainThreadDispatcher`` (Phase 8 UI compose) — uses
      ``QMetaObject.invokeMethod`` with ``Qt.QueuedConnection``.
    - ``NoOpMainThreadDispatcher`` (server mode + tests) — invokes synchronously.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §12``.
    """

    def invoke_on_main_thread(self, callback: Callable[[], None]) -> None:
        """Schedule ``callback`` on the main thread and return immediately.

        Args:
            callback: Zero-argument callable to invoke on the main thread.
                Must NOT raise — exceptions inside the callback are
                isolated by the dispatcher concrete (Qt event loop logs
                them; no-op dispatcher re-raises since there's no event loop).

        Raises:
            Nothing under normal operation. Implementation-specific
            exceptions (e.g. dispatcher already shut down) are
            implementation-defined.
        """
        ...

    def is_main_thread(self) -> bool:
        """Return True if the current thread is the main thread.

        Used by code paths that may already be on the main thread to skip
        the dispatch overhead.
        """
        ...


class NoOpMainThreadDispatcher:
    """Synchronous direct-invocation dispatcher for headless / test contexts.

    - Invokes the callback immediately on the calling thread.
    - ``is_main_thread()`` always returns True.
    - Used by server mode (no Qt event loop) and unit tests
      (no real threading required).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §12``
    + Architecture §22.11 amendment 1 (server mode receives no-op dispatcher).
    """

    def invoke_on_main_thread(self, callback: Callable[[], None]) -> None:
        """Invoke ``callback`` synchronously on the calling thread."""
        callback()

    def is_main_thread(self) -> bool:
        """Always returns True (no real main-thread distinction in headless mode)."""
        return True
