"""ui/undo_toast.py
============================================================================
Patch 1 (#20): transient "X deleted - Undo" banner.

Shows at the bottom-center of the parent window for 10 seconds. Click
Undo within that window to reverse the soft-delete; otherwise the banner
fades silently and the row stays in the 30-day retention bucket until
the scheduled purge removes it.

Intentionally does NOT inherit from BaseWindow for the same reason
``modules.notifier.show`` avoids it — the toast is a non-modal overlay
and must not interfere with event_bus subscriptions on the main window.

Batch 09 / Snake.md 5.3 + 5.14:
    * Width is a min/max pair (not setFixedWidth) so the toast can
      shrink when the parent window narrows.
    * An event filter on the parent repositions the toast on resize
      so it sticks to the bottom-centre instead of glueing to its
      original coordinates.
    * ``_dismiss`` schedules ``deleteLater`` BEFORE hiding so a dead
      C++ object never receives subsequent events.
    * Connects to the parent's ``destroyed`` signal so a main-window
      close dismisses the toast preemptively — prevents the
      dangling-QTimer warning during shutdown.
"""

from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QWidget,
)

logger = logging.getLogger(__name__)


class UndoToast(QFrame):
    """A self-dismissing banner with an Undo button.

    The toast owns its lifecycle: it schedules ``deleteLater`` after the
    dismiss timer fires OR immediately after the Undo button completes.
    Callers only need to create it, attach an undo callback, and call
    ``show_at_bottom()`` — no explicit teardown required.
    """

    _DURATION_MS = 10_000
    _POST_UNDO_LINGER_MS = 1_800  # keep "Restored." visible briefly

    def __init__(self, parent: QWidget, message: str,
                 undo_callback: Callable[[], None]) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        # F-033 parallel: WA_DeleteOnClose plus our own deleteLater in
        # _dismiss guarantee the widget is reaped even if the parent
        # closes before the timer fires.
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            'UndoToast { background-color: #323232; border-radius: 6px; }'
            'QLabel    { color: white; font: 11pt "Segoe UI"; }'
            'QPushButton { color: #00e5ff; background: transparent;'
            '              border: none; font: bold 11pt "Segoe UI";'
            '              padding-left: 18px; }'
            'QPushButton:hover { color: #b2ebf2; }'
            'QPushButton:disabled { color: #78909c; }'
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        self._label = QLabel(message)
        layout.addWidget(self._label, 1)
        self._btn = QPushButton('Undo')
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.clicked.connect(lambda: self._invoke_undo(undo_callback))
        layout.addWidget(self._btn)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._dismiss)

        # Batch 09 / Snake.md 5.14: install an event filter so we can
        # reposition on parent resize.
        if parent is not None:
            parent.installEventFilter(self)
            # Batch 09 / Snake.md 5.3: dismiss preemptively when the
            # parent is destroyed — avoids the "QTimer fires on a dead
            # C++ object" warning during app shutdown.
            try:
                parent.destroyed.connect(self._on_parent_destroyed)
            except Exception:
                pass

    def _invoke_undo(self, cb: Callable[[], None]) -> None:
        self._btn.setEnabled(False)
        self._dismiss_timer.stop()
        try:
            cb()
            self._label.setText('Restored.')
        except Exception as exc:
            logger.exception('undo callback failed')
            self._label.setText(f'Undo failed: {exc}')
        QTimer.singleShot(self._POST_UNDO_LINGER_MS, self._dismiss)

    def _dismiss(self) -> None:
        # Batch 09 / Snake.md 5.3: stop the timer and schedule
        # ``deleteLater`` BEFORE hiding. If the underlying C++ widget
        # has already been destroyed (parent closed first), ``hide()``
        # raises RuntimeError and we still want the Python wrapper
        # reaped.
        try:
            self._dismiss_timer.stop()
        except RuntimeError:
            pass
        try:
            self.deleteLater()
        except RuntimeError:
            return
        try:
            self.hide()
        except RuntimeError:
            return

    def _on_parent_destroyed(self, *_args) -> None:
        """Batch 09 / Snake.md 5.3: dismiss when the parent goes away."""
        self._dismiss()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Batch 09 / Snake.md 5.14: reposition on parent resize so the
        toast sticks to the bottom-centre even if the user resizes the
        main window while the toast is visible.
        """
        if event.type() == QEvent.Type.Resize and watched is self.parentWidget():
            try:
                self._reposition()
            except RuntimeError:
                pass
        return super().eventFilter(watched, event)

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        # Batch 09 / Snake.md 5.14: min/max width instead of fixed so
        # the toast can shrink when the window narrows without being
        # clipped off the right edge.
        self.setMinimumWidth(320)
        self.setMaximumWidth(560)
        desired_w = min(560, max(320, parent.width() - 40))
        self.resize(desired_w, max(self.height(), 48))
        self.adjustSize()
        x = max(20, (parent.width() - self.width()) // 2)
        y = max(40, parent.height() - self.height() - 30)
        self.move(x, y)

    def show_at_bottom(self) -> None:
        """Position the toast at the bottom-center of the parent and start."""
        parent = self.parentWidget()
        if parent is None:
            self.show()
        else:
            self._reposition()
            self.raise_()
            self.show()
        self._dismiss_timer.start(self._DURATION_MS)
