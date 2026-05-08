"""``ExcepthookInstaller`` — two-stage HOOK-INV-01..03 installer.

Per Logging Blueprint §15 + Phase 3 D-07.

Stages:
- **Module-stage**: installed by ``LoggingBootstrap.start``. Captures
  uncaught exceptions early (before composition root completes). Routes
  to scrubbed stderr + scrubbed Sentry forwarder if available.
- **Main-stage**: installed by Lifecycle (Phase 9) after composition root
  completes. Same shape, but with full StructuredLogger access.

Invariants:
- HOOK-INV-01: ``sys.excepthook`` is ALWAYS bound to one of our hooks
  between Bootstrap.start and Bootstrap.stop. ``sys.__excepthook__`` is
  preserved as the fallback.
- HOOK-INV-02: every traceback line is scrubbed via ``Redactor`` before
  any output (stderr / Sentry / logger).
- HOOK-INV-03: on hook itself raising, fall back to ``sys.__excepthook__``
  to never silently lose the original exception.

The installer holds the previous hook reference so ``uninstall`` can
restore it (used at process shutdown).
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable
from types import TracebackType

from logging_diagnostics.redaction.redactor import Redactor

#: Type alias for the excepthook signature.
ExceptHookFn = Callable[
    [type[BaseException], BaseException, TracebackType | None],
    None,
]


class ExcepthookInstaller:
    """Manages ``sys.excepthook`` lifecycle with two-stage upgrade support.

    Args:
        redactor: Phase 3 ``Redactor`` instance — applied to every
            traceback before forwarding.
        forward: Optional callable receiving the scrubbed traceback string
            for re-emission via Sentry / structured logger. ``None`` ⇒
            stderr-only.
    """

    def __init__(
        self,
        redactor: Redactor,
        *,
        forward: Callable[[str, type[BaseException], BaseException], None] | None = None,
    ) -> None:
        self._redactor = redactor
        self._forward = forward
        self._lock = threading.RLock()
        self._previous_hook: ExceptHookFn | None = None
        self._installed = False
        self._stage = 'module'  # transitions to 'main' on second install

    # ─────────────────────────────────────────────────────────────────
    # Public API
    # ─────────────────────────────────────────────────────────────────

    @property
    def stage(self) -> str:
        """Current excepthook stage (``'module'`` or ``'main'``)."""
        with self._lock:
            return self._stage

    @property
    def installed(self) -> bool:
        with self._lock:
            return self._installed

    def install_module_stage(self) -> None:
        """Install the module-stage hook (HOOK-INV-01 step 1).

        Idempotent: re-calling is a no-op.
        """
        with self._lock:
            if self._installed:
                return
            self._previous_hook = sys.excepthook
            sys.excepthook = self._hook
            self._installed = True
            self._stage = 'module'

    def upgrade_to_main_stage(
        self,
        *,
        new_forward: Callable[[str, type[BaseException], BaseException], None] | None = None,
    ) -> None:
        """Replace forwarder with the full StructuredLogger forwarder.

        Called by Lifecycle composition root (Phase 9) after the logger
        factory + sinks are fully constructed.
        """
        with self._lock:
            if not self._installed:
                # Allow upgrading even if module-stage was somehow skipped.
                self.install_module_stage()
            if new_forward is not None:
                self._forward = new_forward
            self._stage = 'main'

    def uninstall(self) -> None:
        """Restore the previously-bound hook (used at shutdown)."""
        with self._lock:
            if not self._installed:
                return
            sys.excepthook = self._previous_hook or sys.__excepthook__
            self._previous_hook = None
            self._installed = False
            self._stage = 'module'

    # ─────────────────────────────────────────────────────────────────
    # Internal hook
    # ─────────────────────────────────────────────────────────────────

    def _hook(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        """Concrete hook bound to ``sys.excepthook``."""
        # KeyboardInterrupt/SystemExit pass straight to the platform hook so
        # the standard Ctrl-C semantics are preserved (HOOK-INV-03).
        if issubclass(exc_type, KeyboardInterrupt | SystemExit):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        try:
            scrubbed = self._redactor.scrub_exception(exc_type, exc_value, exc_tb)
            # Always emit to stderr.
            print(scrubbed, file=sys.stderr, end='')
            # Forward to logger / Sentry if a forwarder is configured.
            if self._forward is not None:
                self._forward(scrubbed, exc_type, exc_value)
        except Exception:
            sys.__excepthook__(exc_type, exc_value, exc_tb)


__all__ = ['ExceptHookFn', 'ExcepthookInstaller']
