"""
ui/base_window.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Unify the behavior of all child windows in the application.

The "template" — every window inherits from it and automatically receives 3 services:
    1. Automatic subscribe/unsubscribe in event_bus on open/close.
    2. Pause/resume notifications via app_state counter.
    3. Full cleanup when the window closes (X or programmatically).

Contains no business logic — knows nothing about cases, settings, or imports.

Basic usage:
    class MyWindow(BaseWindow):
        def __init__(self):
            super().__init__(
                events_to_subscribe=[
                    (Events.SETTINGS_CHANGED, self._on_settings),
                ],
                # pause_notifications=True  ← default
            )
            self._build_ui()

Read-only windows (do not pause notifications):
    class HistoryWindow(BaseWindow):
        def __init__(self):
            super().__init__(pause_notifications=False)
            self._build_ui()

⚠️ notifier.py intentionally does not inherit from BaseWindow:
    BaseWindow calls pause_notifications() → stops notifications when the
    notification window opens. The notification window is itself a notification
    — pausing notifications because of it makes no sense.
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtWidgets import QDialog, QWidget
from PyQt6.QtCore import Qt

from utils import app_state, event_bus

logger = logging.getLogger(__name__)


class BaseWindow(QDialog):
    """Base window from which all windows in the application inherit.

    Provides 3 automatic services with no extra code in child windows:

    Service 1 — automatic subscribe/unsubscribe in event_bus:
        events_to_subscribe are subscribed immediately on window creation.
        On close all subscriptions are removed — no ghost callbacks.

    Service 2 — pause/resume notifications:
        pause_notifications=True → app_state.pause_notifications() on open.
        _on_close() → app_state.resume_notifications() automatically.
        Counter (not boolean) supports two windows open at the same time.

    Service 3 — full cleanup on close:
        Guaranteed order: unsubscribe → resume → close.
        Works on X button press or direct _on_close() call.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        events_to_subscribe: list[tuple[str, Callable]] | None = None,
        pause_notifications: bool = True,
    ) -> None:
        """Initialize BaseWindow.

        Args:
            parent: Parent widget (usually the main window).
            events_to_subscribe: List of subscriptions in format [(event, callback), ...].
                Each pair is automatically subscribed in event_bus on creation.
                On window close → all subscriptions are removed automatically.
                Must be None not [] (avoid mutable default argument).
            pause_notifications: Should notifications be paused on open?
                True (default) = increments app_state counter by 1.
                False = no effect on notifications (for read-only windows).
        """
        super().__init__(parent)

        # ME-2: Ensure the underlying C++ QObject is destroyed as soon as
        # the window is closed. Without this flag, hide() (the default
        # behaviour for QDialog) keeps the C++ object alive until Python
        # garbage-collects the wrapper, which only happens when the last
        # reference is dropped. That timing gap is the root cause of the
        # ``destroyed.connect`` lifetime bugs ME-1 sweeps below: a child
        # window that lingers can fire its ``destroyed`` signal long
        # after its parent has gone, attempting to mutate attributes on
        # a deleted ``self``. WA_DeleteOnClose closes that window.
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        # ── Internal state ─────────────────────────────────────────────────
        # List of active subscriptions — to remove them on close
        self._subscriptions: list[tuple[str, Callable]] = []

        # Should notifications be resumed when this window closes?
        self._should_pause: bool = pause_notifications

        # ── Service 1: automatic subscription in event_bus ────────────────
        # events_to_subscribe=None not [] to avoid mutable default argument
        if events_to_subscribe:
            for ev, callback in events_to_subscribe:
                event_bus.subscribe(ev, callback)
                self._subscriptions.append((ev, callback))

        # ── Service 2: pause notifications ────────────────────────────────
        # counter in app_state supports two open windows:
        #   first window  → _pause_count = 1 → paused
        #   second window → _pause_count = 2 → paused
        #   close first   → _pause_count = 1 → still paused ✅
        #   close second  → _pause_count = 0 → resumed ✅
        #
        # Batch 07 / Snake.md 6.13: wrap the pause call in try/except so
        # a future bug in ``app_state.pause_notifications`` (e.g. lock
        # acquisition failure, import-time side effect) cannot leave
        # the BaseWindow half-constructed with ``_should_pause=True``
        # but no counter increment — which would make the matching
        # ``resume_notifications`` in ``_on_close`` drop the counter
        # below zero. Either we succeed and ``_on_close`` balances,
        # or we fail and ``_on_close`` sees ``_should_pause=False``.
        if self._should_pause:
            try:
                app_state.pause_notifications()
            except Exception as exc:
                logger.error(
                    'BaseWindow: pause_notifications() raised (%s) — '
                    'disabling resume on close to preserve invariant',
                    exc, exc_info=True,
                )
                self._should_pause = False

        # ── Service 3: close event is handled via closeEvent() override ───

    def closeEvent(self, event) -> None:
        """Qt close event — replaces tkinter's protocol('WM_DELETE_WINDOW').

        Called automatically when X button is pressed or self.close() is called.
        Performs full cleanup then accepts the close event.

        C-4: cleanup is wrapped in try/finally so any exception during
        unsubscribe cannot prevent event.accept() — otherwise the window
        becomes undeletable and the pause counter leaks permanently.

        Batch 09 / Snake.md 5.19: on cleanup failure we ALSO publish
        ``DB_HEALTH_DEGRADED`` so the operator sees a visible signal
        instead of a silent log line. Previously a broken ``_on_close``
        left a leaked pause counter that silenced notifications for
        the rest of the session with no on-screen indication of why.
        """
        try:
            self._on_close()
        except Exception as exc:
            logger.error('BaseWindow.closeEvent: cleanup raised: %s', exc, exc_info=True)
            try:
                from utils import event_bus
                from utils.setting_keys import Events
                event_bus.publish(Events.DB_HEALTH_DEGRADED, {
                    'reason': 'base_window_close_cleanup_failed',
                    'error': f'{type(exc).__name__}: {exc}',
                })
            except Exception as publish_exc:
                logger.debug(
                    'BaseWindow.closeEvent: could not publish '
                    'DB_HEALTH_DEGRADED: %s', publish_exc,
                )
        finally:
            event.accept()

    def _on_close(self) -> None:
        """Full cleanup when the window closes.

        Order is intentional and important:
        1. Unsubscribe from event_bus — before anything else.
        2. Resume notifications — after cleanup and before close.

        Called from:
            - X button press (via closeEvent override)
            - "Close" button in child window: clicked.connect(self.close)
            - Programmatically from anywhere

        Protection against double call:
            self._subscriptions.clear() → loop ends immediately on second call.

        C-4: each unsubscribe is individually guarded, and the resume call
        runs in a finally block so a single bad subscriber cannot leak the
        pause counter and freeze notifications for the rest of the session.
        """
        try:
            # ── Step 1: unsubscribe all from event_bus ────────────────────
            for ev, callback in self._subscriptions:
                try:
                    event_bus.unsubscribe(ev, callback)
                except Exception as exc:
                    logger.warning(
                        'BaseWindow._on_close: unsubscribe failed for %s: %s',
                        ev, exc,
                    )
            self._subscriptions.clear()  # protection from double-close
        finally:
            # ── Step 2: resume notifications if paused by this window ─────
            # Must run even if unsubscribe raised — otherwise the pause
            # counter never decrements and notifications stay frozen.
            if self._should_pause:
                try:
                    app_state.resume_notifications()
                finally:
                    self._should_pause = False  # prevent double-resume

    @staticmethod
    def _bring_to_front(win: QWidget) -> None:
        """Bring a QDialog/QWidget window to the foreground reliably on Windows.

        Uses raise_() + activateWindow() which is the Qt equivalent of
        the old CTk lift() + focus_force() + topmost workaround.
        """
        win.show()
        win.raise_()
        win.activateWindow()

    def wait_for_owned_workers(
        self,
        *attrs: str,
        worker_list: str | None = None,
        timeout_ms: int = 5000,
    ) -> int:
        """Drain QThread-like workers this window owns, before teardown.

        hardening.md Phase 2 — unifies the drain-and-disconnect pattern
        that settings_window (analysis/001) and import_window
        (analysis/007) were implementing (incorrectly, in different
        ways) inline. Any future BaseWindow subclass that spawns a
        ``QThread`` and stashes it on ``self`` can call this method
        from its ``_on_close`` / ``closeEvent`` and inherit the
        battle-tested behaviour.

        Accepts two input shapes:
          * ``attrs``        — zero or more attribute names, each of
                               which resolves to ONE worker (or None).
          * ``worker_list``  — the name of a list attribute; every item
                               is treated as a worker.

        For each resolved worker that is still running this method:
          1. ``quit()`` to request cooperative exit.
          2. ``wait(timeout_ms)`` to join with a ceiling.
          3. ``finished.disconnect()`` + ``error.disconnect()`` so any
             post-teardown emission becomes a no-op instead of a
             ``RuntimeError`` from Qt's slot dispatcher.

        IMPORTANT: we NEVER call ``terminate()``. An import/backup
        worker may hold ``write_lock`` or the import-slot semaphore;
        forced termination would leak those locks permanently. If a
        worker truly hangs past the timeout we leak the daemon thread
        and let the OS reap it at process exit — the documented
        trade-off from Batch 09 / Snake.md 5.7.

        Args:
            *attrs: named attribute(s) on ``self`` that hold a worker.
                Missing or None attrs are silently skipped.
            worker_list: name of a list attribute on ``self`` whose
                elements are workers. Missing list → skipped. Falsy
                entries → skipped.
            timeout_ms: per-worker wait ceiling (milliseconds).
                Default 5000 matches the settings-window UX budget;
                long-running import callers should pass 30000.

        Returns:
            Count of workers that did NOT finish within ``timeout_ms``.
            Callers can log / escalate this number as they see fit.
        """
        # Resolve workers from both input shapes into a labelled list.
        workers: list[tuple[str, object]] = []
        for attr in attrs:
            w = getattr(self, attr, None)
            if w is not None:
                workers.append((attr, w))
        if worker_list is not None:
            raw = getattr(self, worker_list, None) or ()
            for i, w in enumerate(raw):
                if w is not None:
                    workers.append((f'{worker_list}[{i}]', w))

        if not workers:
            return 0

        # hardening Phase 5A.3 — observability: count workers drained and
        # total wall-clock spent in wait(). Emitted at INFO if any work
        # actually happened so operators can see window-close patterns
        # without enabling DEBUG; leaks remain WARNINGs.
        import time as _time
        _t_start = _time.monotonic()

        # Phase 1 — request exit from every still-running worker FIRST
        # so they can all start winding down in parallel instead of
        # serialising on our per-worker wait() below.
        running_count = 0
        for _label, w in workers:
            try:
                if hasattr(w, 'isRunning') and w.isRunning():
                    running_count += 1
                    w.quit()
            except RuntimeError:
                # C++ wrapper already gone — Qt will reap it.
                pass

        # Phase 2 — join each worker with the timeout ceiling.
        leaked = 0
        for label, w in workers:
            try:
                if hasattr(w, 'isRunning') and w.isRunning():
                    if not w.wait(timeout_ms):
                        leaked += 1
                        logger.warning(
                            'wait_for_owned_workers: %s did not finish '
                            'within %d ms — leaking (terminate() is '
                            'forbidden while write_lock may be held).',
                            label, timeout_ms,
                        )
            except RuntimeError:
                pass

        # Phase 3 — defensively disconnect lifecycle signals so a
        # worker that emits AFTER we return does not dispatch into a
        # closure over a teardown-in-progress ``self``.
        for _label, w in workers:
            for sig_name in ('finished', 'error'):
                try:
                    getattr(w, sig_name).disconnect()
                except (TypeError, RuntimeError, AttributeError):
                    # TypeError        — no connections to disconnect
                    # RuntimeError     — C++ wrapper gone
                    # AttributeError   — worker class has no such signal
                    pass

        # Observability: one INFO line per close where at least one
        # worker was running. Zero log output when every attr was None
        # or not running — the common case for a window that owns no
        # worker today but uses the mixin defensively.
        if running_count > 0:
            _total_wait_ms = (_time.monotonic() - _t_start) * 1000.0
            logger.info(
                'wait_for_owned_workers owner=%s worker_count=%d '
                'leaked=%d total_wait_ms=%.1f',
                self.__class__.__name__, running_count, leaked,
                _total_wait_ms,
            )

        return leaked
