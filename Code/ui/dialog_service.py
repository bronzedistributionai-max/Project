"""
ui/dialog_service.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    All user-facing modal dialogs — error and success notifications.

Why this file exists:
    helpers.py is in utils/ which must be framework-independent.
    Qt dialog code does not belong there.
    This file is the single correct location for all dialog code.

Pattern:
    set_root() ← called once from main.py, same pattern as
    event_bus.set_root() and notifier.set_root().
    All public functions are thread-safe via QTimer.singleShot(0, ...).
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from PyQt6.QtWidgets import QMessageBox
from PyQt6.QtCore import QTimer
from PyQt6 import sip  # type: ignore

logger = logging.getLogger(__name__)


def _root_alive() -> bool:
    """M-10: True only if _root is set and its underlying C++ object is alive.

    During shutdown the QMainWindow can be deleted while background threads
    still try to call show_error()/show_success(). Without this guard,
    QMessageBox.critical(_root, ...) would dereference a dangling C++
    pointer and crash the entire process. sip.isdeleted() is the canonical
    PyQt way to detect that condition.
    """
    if _root is None:
        return False
    try:
        return not sip.isdeleted(_root)
    except Exception:
        # If sip can't introspect the object, assume worst case (dead).
        return False

# ── Module-level root reference ───────────────────────────────────────────
# Initialized once from main.py via set_root() during app startup.
# Required to parent QMessageBox dialogs to the main window.
# Pattern mirrors event_bus.set_root() and notifier.set_root().
_root: Optional[Any] = None


def set_root(root: Any) -> None:
    """Store the main application window reference.

    Must be called once from main.py during application startup,
    after the QMainWindow root is created.
    Pattern mirrors event_bus.set_root() and notifier.set_root().

    Args:
        root: The main QMainWindow application window.

    Raises:
        RuntimeError: if root is None — dialogs require a valid parent window.
    """
    if root is None:
        raise RuntimeError(
            'dialog_service.set_root() called with None — '
            'pass a valid QMainWindow root after creating it.'
        )
    global _root
    _root = root


def _on_gui_thread() -> bool:
    """Batch 09 / Snake.md 5.16: True when the current thread is the
    QApplication's GUI thread. Used to pick the synchronous vs
    deferred dispatch path below.
    """
    try:
        from PyQt6.QtCore import QThread
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return False
        return QThread.currentThread() is app.thread()
    except Exception:
        return False


def show_error(title: str, message: str) -> None:
    """Display an error dialog to the user.

    Logs the error and shows a QMessageBox.critical dialog.
    Thread-safe — uses QTimer.singleShot(0, ...) to run on main thread.

    Batch 09 / Snake.md 5.16: when the caller is ALREADY on the GUI
    thread, call QMessageBox.critical directly so the dialog ordering
    is deterministic. The previous unconditional ``QTimer.singleShot(0,
    ...)`` deferral made two back-to-back calls race — the second
    dialog could pop BEHIND the first on some window managers.
    Off-thread callers still get the deferred path.

    Args:
        title: Dialog window title.
        message: Error message shown to the user.
    """
    logger.error('%s: %s', title, message)
    if not _root_alive():
        return
    if _on_gui_thread():
        try:
            if _root_alive():
                QMessageBox.critical(_root, title, message)
        except RuntimeError:
            pass
        return
    try:
        def _show():
            # F-016 fix: guard with try/except RuntimeError so a race
            # during shutdown does not crash.
            try:
                if _root_alive():
                    QMessageBox.critical(_root, title, message)
            except RuntimeError:
                pass  # C++ object deleted between check and call
        QTimer.singleShot(0, _show)
    except Exception as exc:
        logger.error('Failed to schedule error dialog: %s', exc)


def show_success(title: str, message: str) -> None:
    """Display a success notification dialog to the user.

    Logs the event and shows a QMessageBox.information dialog.
    Thread-safe — uses QTimer.singleShot(0, ...) to run on main thread.

    Batch 09 / Snake.md 5.16: same GUI-thread fast path as show_error.

    Args:
        title: Dialog window title.
        message: Success message shown to the user.
    """
    logger.info('%s: %s', title, message)
    if not _root_alive():
        return
    if _on_gui_thread():
        try:
            if _root_alive():
                QMessageBox.information(_root, title, message)
        except RuntimeError:
            pass
        return
    try:
        def _show():
            try:
                if _root_alive():
                    QMessageBox.information(_root, title, message)
            except RuntimeError:
                pass
        QTimer.singleShot(0, _show)
    except Exception as exc:
        logger.error('Failed to schedule success dialog: %s', exc)
