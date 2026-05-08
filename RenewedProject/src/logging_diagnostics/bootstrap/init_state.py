"""``InitState`` — atomic bootstrap state machine (F-044).

Per Logging Blueprint §13 + Manifest §5 (logging fail-loud invariant) +
F-044 atomic init_error.

States:
- ``UNINITIALIZED`` — process just started; no Logging primitives constructed.
- ``INITIALIZING`` — ``LoggingBootstrap.start`` in progress.
- ``READY``        — bootstrap completed; all sinks open + excepthook installed.
- ``FAILED``       — bootstrap raised; ``init_error`` populated atomically.
- ``STOPPED``      — ``LoggingBootstrap.stop`` completed.

The state object is the canonical truth used by:
- Lifecycle composition root (Phase 9) to gate Phase 4+ services.
- Diagnostic endpoints to report bootstrap status.
- Tests to assert fail-loud semantics.
"""

from __future__ import annotations

import enum
import threading
from dataclasses import dataclass, field


class InitStateValue(enum.Enum):
    """Five bootstrap states."""

    UNINITIALIZED = 'uninitialized'
    INITIALIZING = 'initializing'
    READY = 'ready'
    FAILED = 'failed'
    STOPPED = 'stopped'


@dataclass(slots=True)
class InitState:
    """Mutable atomic state container.

    All transitions guarded by an internal ``RLock`` so concurrent reads
    during bootstrap don't race with the transition write. The
    ``init_error`` field is set atomically with the state transition to
    ``FAILED`` per F-044.
    """

    _state: InitStateValue = InitStateValue.UNINITIALIZED
    _init_error: BaseException | None = None
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    @property
    def value(self) -> InitStateValue:
        with self._lock:
            return self._state

    @property
    def init_error(self) -> BaseException | None:
        with self._lock:
            return self._init_error

    def begin_initializing(self) -> None:
        with self._lock:
            if self._state is not InitStateValue.UNINITIALIZED:
                from logging_diagnostics.errors import LoggingAlreadyStartedError

                raise LoggingAlreadyStartedError(
                    f'cannot begin initialization from state {self._state.value}'
                )
            self._state = InitStateValue.INITIALIZING

    def mark_ready(self) -> None:
        with self._lock:
            if self._state is not InitStateValue.INITIALIZING:
                from logging_diagnostics.errors import LoggingSetupError

                raise LoggingSetupError(f'cannot mark ready from state {self._state.value}')
            self._state = InitStateValue.READY

    def mark_failed(self, error: BaseException) -> None:
        """Atomically set state to ``FAILED`` and capture the cause."""
        with self._lock:
            self._init_error = error
            self._state = InitStateValue.FAILED

    def mark_stopped(self) -> None:
        with self._lock:
            self._state = InitStateValue.STOPPED

    def is_ready(self) -> bool:
        return self.value is InitStateValue.READY


__all__ = ['InitState', 'InitStateValue']
