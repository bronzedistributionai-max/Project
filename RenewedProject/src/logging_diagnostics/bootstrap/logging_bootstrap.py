"""``LoggingBootstrap`` — fail-loud Logging core lifecycle controller.

Per Logging Blueprint §6 + §13 + §15 + Manifest §5 logging fail-loud
invariant.

Responsibilities:
1. Build the ``Redactor`` + ``SinkRegistry`` + initial ``JsonlFileSink``.
2. Install the module-stage excepthook (HOOK-INV-01).
3. Transition ``InitState`` to ``READY``.
4. On any failure: capture in ``InitState.init_error`` + invoke fatal
   handler (MessageBoxW + sys.exit(1)).

The bootstrap object is constructed by the Lifecycle composition root
(Phase 9) which then calls ``start()`` first thing in Phase 0 of runtime
boot. Subsequent layers (Phase 4 Database, etc.) read from the same
bootstrap to obtain the redactor + sink registry for their own loggers.
"""

from __future__ import annotations

import threading
from pathlib import Path

from logging_diagnostics.bootstrap.excepthook_installer import ExcepthookInstaller
from logging_diagnostics.bootstrap.fatal_handler import (
    FatalHandler,
    default_fatal_handler,
)
from logging_diagnostics.bootstrap.init_state import InitState
from logging_diagnostics.errors import (
    LoggingAlreadyStartedError,
    LoggingNotStartedError,
    LoggingSetupError,
)
from logging_diagnostics.redaction.redactor import Redactor, create_redactor
from logging_diagnostics.sinks.jsonl_file_sink import JsonlFileSink
from logging_diagnostics.sinks.rotating_file_policy import RotatingFilePolicy
from logging_diagnostics.sinks.sink_registry import SinkRegistry


class LoggingBootstrap:
    """Fail-loud lifecycle controller.

    Args:
        log_path: JSONL file path; parent directory must exist.
        rotation_policy: Custom rotation policy or ``None`` for defaults.
        fatal_handler: Override for the fail-loud handler (tests).
    """

    def __init__(
        self,
        log_path: Path,
        *,
        rotation_policy: RotatingFilePolicy | None = None,
        fatal_handler: FatalHandler | None = None,
    ) -> None:
        self._log_path = log_path
        self._rotation_policy = rotation_policy
        self._fatal_handler: FatalHandler = fatal_handler or default_fatal_handler
        self._lock = threading.RLock()
        self._state = InitState()

        # Constructed in start(); typed Optional so type-checker tracks usage.
        self._redactor: Redactor | None = None
        self._sink_registry: SinkRegistry | None = None
        self._excepthook: ExcepthookInstaller | None = None

    # ─────────────────────────────────────────────────────────────────
    # Public API
    # ─────────────────────────────────────────────────────────────────

    @property
    def state(self) -> InitState:
        return self._state

    @property
    def redactor(self) -> Redactor:
        if self._redactor is None:
            raise LoggingNotStartedError('Logging bootstrap has not started')
        return self._redactor

    @property
    def sink_registry(self) -> SinkRegistry:
        if self._sink_registry is None:
            raise LoggingNotStartedError('Logging bootstrap has not started')
        return self._sink_registry

    @property
    def excepthook(self) -> ExcepthookInstaller:
        if self._excepthook is None:
            raise LoggingNotStartedError('Logging bootstrap has not started')
        return self._excepthook

    def start(self) -> None:
        """Initialize redactor + sinks + excepthook. Fail-loud on error."""
        with self._lock:
            try:
                self._state.begin_initializing()
            except LoggingAlreadyStartedError:
                # Surface as is — caller misuse, not a bootstrap failure.
                raise

            try:
                self._redactor = create_redactor()
                primary_sink = JsonlFileSink(
                    self._log_path,
                    policy=self._rotation_policy,
                )
                self._sink_registry = SinkRegistry([primary_sink])
                self._excepthook = ExcepthookInstaller(self._redactor)
                self._excepthook.install_module_stage()
                self._state.mark_ready()
            except LoggingSetupError as exc:
                self._state.mark_failed(exc)
                self._fatal_handler(exc)
            except Exception as exc:
                wrapped = LoggingSetupError(f'logging bootstrap failed: {exc}')
                wrapped.__cause__ = exc
                self._state.mark_failed(wrapped)
                self._fatal_handler(wrapped)

    def stop(self) -> None:
        """Tear down sinks + excepthook (called by Lifecycle shutdown)."""
        with self._lock:
            if self._excepthook is not None:
                self._excepthook.uninstall()
            if self._sink_registry is not None:
                self._sink_registry.flush_all()
                self._sink_registry.close_all()
            self._state.mark_stopped()


__all__ = ['LoggingBootstrap']
