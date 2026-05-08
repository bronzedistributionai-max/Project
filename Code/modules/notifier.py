"""
modules/notifier.py — Notification window for due cases (enhanced UI).
Runs in main thread only — because it creates UI.

INTENTIONALLY does not inherit from BaseWindow — DO NOT change this.

    Why: BaseWindow.__init__() always calls app_state.pause_notifications(),
    which increments _pause_count by 1. While _pause_count > 0,
    main.py._drain_queue() skips all pending notifications.

    The notification window IS itself a notification — if it paused
    notifications on open, the following would happen:
        1. First notification arrives → show() creates this window.
        2. BaseWindow.__init__ → pause_notifications() → _pause_count = 1.
        3. Second notification arrives while window is open.
        4. _drain_queue(): is_notifications_paused() = True → skip.
        5. User closes this window → resume_notifications() → _pause_count = 0.
        6. Second notification is never shown (already drained from queue
           or shown only after user interaction — wrong behavior).

    The correct design: this window uses plain QDialog directly,
    bypassing BaseWindow entirely. Notifications are never paused because
    of this window.

    If you need to add event_bus subscriptions here in the future,
    manage them manually:
        event_bus.subscribe(...)  on creation
        dialog.finished.connect(_cleanup)
        event_bus.unsubscribe(...)  in _cleanup
"""

from __future__ import annotations
import logging
import threading
from typing import Callable

from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt, QTimer

from modules import history_db
from utils import colors
from utils.deadline_status import DeadlineStatus
from utils.setting_keys import NotificationActions

logger = logging.getLogger(__name__)


# ── Module-level root reference ─────────────────────────────────
# Initialized once from main.py via set_root() during app startup.
_root = None
_view_details_fn: Callable[[list[dict]], None] | None = None
_active_window: QDialog | None = None  # singleton guard
_active_window_lock = threading.Lock()  # F-03: protect TOCTOU on _active_window


def set_view_details(fn: Callable[[list[dict]], None]) -> None:
    """Register the callback that opens the detail window.

    Injected from main.py during startup to avoid modules/ importing ui/.
    """
    global _view_details_fn
    _view_details_fn = fn


def set_root(root_window) -> None:
    """Store the main application window reference for use in show().

    Must be called once from main.py during application startup,
    after the root window is created and before the scheduler starts.
    """
    if root_window is None:
        raise RuntimeError(
            'notifier.set_root() called with None — '
            'pass a valid root after creating it.'
        )
    global _root
    _root = root_window


def _get_status_text(status: DeadlineStatus | None, days: int | None) -> str:
    """Return a user-friendly text for the given status and days."""
    if status == DeadlineStatus.EXPIRED:
        if days is not None and days < 0:
            return f'Expired — {abs(days)} days ago'
        return 'Expired'

    if status in (DeadlineStatus.DANGER, DeadlineStatus.WARNING, DeadlineStatus.SAFE):
        if days is None:
            return 'N/A'
        if days < 0:
            return f'Expired — {abs(days)} days ago'

        label = (
            'Danger' if status == DeadlineStatus.DANGER else
            'Warning' if status == DeadlineStatus.WARNING else
            'Safe'
        )
        return f'{label} — {days} days remaining'

    return 'N/A'


def _log_action(case_id: int, action: str) -> None:
    history_db.log_notification(case_id, action)


def _on_ok(window: QDialog, candidates: list[dict]) -> None:
    global _active_window
    # F-07: guard against calling into a C++-deleted QDialog. If the
    # window was torn down between click and dispatch the
    # ``window.close()`` below would raise RuntimeError and ``_log_action``
    # would have already persisted OK on top of a dismissed window.
    if not _is_window_alive(window):
        return
    for case in candidates:
        _log_action(case['id'], NotificationActions.OK)
    with _active_window_lock:
        _active_window = None
    try:
        window.close()
    except RuntimeError:
        pass


def _on_details(window: QDialog, candidates: list[dict]) -> None:
    """Open the details window and, on success, log + close the notification.

    F-004 fix: history logging used to run BEFORE the success/failure
    branch, so a failure path that kept the notification visible *also*
    left a permanent VIEWED_DETAILS row for every case. A subsequent
    Dismiss click then logged OK on top of it, producing a contradictory
    audit trail. The fix moves the history writes after the
    ``_view_details_fn(candidates)`` call so they only fire on success.
    """
    global _active_window
    # F-07: guard against a C++-deleted QDialog before any state mutation.
    if not _is_window_alive(window):
        return
    if _view_details_fn is None:
        logger.warning('_on_details: no view_details callback registered')
        return
    try:
        _view_details_fn(candidates)
    except Exception as exc:
        logger.error('_on_details: failed to open detail window — keeping notification: %s', exc)
        return
    if not _is_window_alive(window):
        return
    for case in candidates:
        _log_action(case['id'], NotificationActions.VIEWED_DETAILS)
    with _active_window_lock:
        _active_window = None
    try:
        window.close()
    except RuntimeError:
        pass


def _on_window_close() -> None:
    """Clear the singleton guard when the notification window is closed."""
    global _active_window
    with _active_window_lock:
        _active_window = None


def _is_window_alive(win: object) -> bool:
    """Check if a QWidget is still alive (not deleted by C++)."""
    if win is None:
        return False
    try:
        win.isVisible()
        return True
    except RuntimeError:
        return False


def show(candidates: list[dict]) -> None:
    """Display a notification window containing cases due for alert.

    Implements utils.notifier_protocol.NotifierProtocol.
    Singleton guard: if a notification window is already open, skip to avoid
    stacking multiple windows on top of each other.
    """
    global _active_window
    # R3-6: per-machine notifications opt-out. The scheduler still runs
    # (so notified_today still advances) — only the visible UI is muted.
    try:
        from utils import local_settings
        if not local_settings.get('notifications_enabled_on_this_pc', True):
            logger.debug(
                'notifier.show: muted by local_settings (notifications_enabled_on_this_pc=False)'
            )
            return
    except Exception:
        pass
    # G-7: enforce main-thread invariant. show() creates a QDialog and must
    # never be called from a worker thread; the singleton lock alone cannot
    # protect QWidget construction from cross-thread misuse.
    try:
        from PyQt6.QtCore import QThread
        from PyQt6.QtWidgets import QApplication
        _qapp = QApplication.instance()
        if _qapp is not None and QThread.currentThread() is not _qapp.thread():
            logger.error(
                'notifier.show() called from a non-main thread (%s) — '
                'refusing to create QDialog off-thread',
                QThread.currentThread(),
            )
            return
    except Exception:
        pass  # if Qt isn't available we're in a unit test — fall through
    if _root is None:
        logger.error('notifier.show() called before set_root() — skipping notification')
        return
    # LO-7: mirror the set_root() guard. ``_view_details_fn`` is wired
    # via ``set_view_details`` during startup; if it never ran, the
    # "Details" button on the notification dialog would be a dead
    # control with no visible feedback. Skipping the whole show() call
    # is loud (the user sees no notification at all) and immediately
    # surfaces the missing wiring in the application log.
    if _view_details_fn is None:
        logger.error(
            'notifier.show() called before set_view_details() — '
            'skipping notification to avoid presenting a dead Details '
            'button. Wire ``modules.notifier.set_view_details`` from '
            'main.py during startup.'
        )
        return
    if not candidates:
        return
    # Singleton guard — prevent multiple notification windows.
    # F-001 fix: use a sentinel to close the TOCTOU gap. The sentinel
    # is set inside the lock BEFORE creating the window, so any concurrent
    # caller sees a non-None _active_window and returns immediately.
    _SENTINEL = object()
    with _active_window_lock:
        if _active_window is not None:
            if _active_window is not _SENTINEL and _is_window_alive(_active_window):
                logger.debug('show(): notification window already open — skipping')
                return
            elif _active_window is _SENTINEL:
                logger.debug('show(): notification window being created — skipping')
                return
            _active_window = None
        _active_window = _SENTINEL

    # CLI-13 FIX (2026-04-17): rollback the sentinel on ANY exception
    # between here and the successful assignment of the real window.
    # Without this try/except, a failure to import design_tokens, a
    # QDialog(_root) that raises because _root is being torn down, or
    # any other hiccup leaves _active_window == _SENTINEL forever —
    # every subsequent show() call short-circuits at the elif branch
    # and notifications are permanently muted until process restart.
    try:
        # Design constants from utils/design_tokens.py — shared with ui/theme.py.
        from utils.design_tokens import (
            BG_PRIMARY as BG, BG_CARD as CARD_BG, BG_ROW_FALLBACK as ROW_FALLBACK,
            BTN_PRIMARY as BTN_PRI, BTN_PRIMARY_HOVER as BTN_PRI_HOV,
            BTN_SECONDARY as BTN_SEC, BTN_SECONDARY_HOVER as BTN_SEC_HOV,
            TEXT_HEADING as TXT_HDG, TEXT_PRIMARY as TXT_PRI,
            TEXT_SECONDARY as TXT_SEC, TEXT_ACCENT as TXT_ACC,
            TEXT_MUTED as TXT_MUT,
        )

        window = QDialog(_root)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    except Exception:
        # Clear the sentinel so future calls can proceed.
        with _active_window_lock:
            if _active_window is _SENTINEL:
                _active_window = None
        raise
    # ─────────────────────────────────────────────────────────────────
    # NTF-02 FIX (2026-04-17): wire ``finished.connect`` BEFORE the
    # "_active_window = window" assignment. The old order left a narrow
    # but observable gap:
    #   (a) assign _active_window = window
    #   (b) finished.connect(_on_window_close)  ← if this raises (Qt
    #       memory pressure, signal connection limit, a monkey-patch
    #       in tests, etc.) the sentinel was cleared by the outer
    #       except, but _active_window still pointed at a QDialog
    #       whose finished signal had no handler — the dialog closed
    #       on user click, _on_window_close never fired, _active_window
    #       stayed non-None forever and every subsequent show() saw a
    #       "window already open" and muted notifications.
    # New order: connect first (raises → window goes out of scope → GC
    # unparented dialog → WA_DeleteOnClose is a no-op because show()
    # never ran; sentinel cleared via outer except). Only after connect
    # succeeds do we register the window as the active one.
    # ─────────────────────────────────────────────────────────────────
    try:
        window.finished.connect(_on_window_close)
    except Exception:
        # Connect failed — clear the sentinel and let the dialog be GC'd.
        with _active_window_lock:
            if _active_window is _SENTINEL:
                _active_window = None
        try:
            window.deleteLater()
        except Exception:
            pass
        raise
    with _active_window_lock:
        _active_window = window
    window.setWindowTitle('Alert — Upcoming Deadlines')
    window.setWindowFlags(
        window.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
    # Relax topmost after 5 seconds so the window doesn't block other apps
    def _relax_topmost():
        # F-033: ``setWindowFlags`` and ``show`` both re-enter the native
        # window manager and briefly spin the Qt event loop, so an early
        # _is_window_alive() check is not sufficient — the widget may be
        # destroyed mid-call. Wrap the mutations in a narrow RuntimeError
        # guard instead of re-checking, which would itself race.
        if not _is_window_alive(window) or not window.isVisible():
            return
        try:
            window.setWindowFlags(
                window.windowFlags() & ~Qt.WindowType.WindowStaysOnTopHint)
            window.show()
        except RuntimeError:
            pass  # C++ widget deleted while we were relaxing the flag
    QTimer.singleShot(5000, _relax_topmost)
    window.resize(560, 460)
    window.setMinimumSize(480, 380)
    window.setStyleSheet(f'background-color: {BG};')

    # Play alert sound (Windows only)
    try:
        import winsound  # type: ignore
    except ImportError:
        winsound = None

    if winsound is not None:
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception as exc:
            logger.debug('notifier: MessageBeep failed (non-critical): %s', exc)

    main_layout = QVBoxLayout(window)
    main_layout.setContentsMargins(20, 20, 20, 14)

    # Header
    count = len(candidates)
    header_text = (
        'One case needs your attention' if count == 1
        else f'{count} cases need your attention'
    )

    hdr = QFrame()
    hdr.setStyleSheet(
        f'QFrame {{ background-color: {CARD_BG}; border-radius: 10px;'
        f' border: 1px solid rgba(99, 82, 221, 0.16); }}')
    hdr_layout = QVBoxLayout(hdr)
    hdr_layout.setContentsMargins(15, 12, 15, 12)
    hdr_lbl = QLabel(header_text)
    hdr_lbl.setStyleSheet(
        f"color: {TXT_HDG}; font: bold 18pt 'Segoe UI';")
    hdr_layout.addWidget(hdr_lbl)
    main_layout.addWidget(hdr)

    # List
    scroll_area = QScrollArea()
    scroll_area.setWidgetResizable(True)
    scroll_area.setStyleSheet(
        f'QScrollArea {{ background-color: {BG}; border: none; }}')
    scroll_content = QWidget()
    scroll_layout = QVBoxLayout(scroll_content)
    scroll_layout.setContentsMargins(0, 0, 0, 0)
    scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
    scroll_area.setWidget(scroll_content)

    # F-006: resolve dynamic column names PER ROW from each case's own
    # ``scope`` field. The notification scheduler fetches across both
    # workspaces (scope='*'), so candidates can mix rows whose
    # trademark_name / country / deadline roles map to different physical
    # columns. The previous code resolved these once from the active
    # workspace and rendered every cross-workspace case as "—  —  N/A".
    # We now build a {scope: mapping} dictionary up-front so the per-row
    # lookup is O(1) without repeated DB hits.
    from modules.column_meta_db import (
        get_column_for_role_safe, get_essential_mapping,
    )
    _scope_mappings: dict[str | None, dict[str, str]] = {}

    def _mapping_for(row_scope: str | None) -> dict[str, str]:
        cached = _scope_mappings.get(row_scope)
        if cached is not None:
            return cached
        try:
            m = get_essential_mapping(row_scope)
        except Exception:
            m = {}
        cached = {
            'trademark_name': m.get('trademark_name')
                or get_column_for_role_safe('trademark_name', row_scope),
            'country': m.get('country')
                or get_column_for_role_safe('country', row_scope),
            'deadline': m.get('deadline')
                or get_column_for_role_safe('deadline', row_scope),
        }
        _scope_mappings[row_scope] = cached
        return cached

    for case in candidates:
        status = case.get('deadline_status')
        days = case.get('days_remaining')
        bg_color = colors.get_row_color(status) if status is not None else ROW_FALLBACK
        _row_mapping = _mapping_for(case.get('scope'))
        _tm_col = _row_mapping['trademark_name']
        _country_col = _row_mapping['country']
        _deadline_col = _row_mapping['deadline']

        row = QFrame()
        row.setStyleSheet(
            f'QFrame {{ background-color: rgba(255, 255, 255, 0.50);'
            f' border: 2px solid {bg_color};'
            f' border-radius: 10px; }}')
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(12, 8, 12, 8)

        trademark = case.get(_tm_col) or '—'
        country = case.get(_country_col) or '—'
        name_lbl = QLabel(f'{trademark}  —  {country}')
        name_lbl.setStyleSheet(
            f"color: {TXT_PRI}; font: bold 14pt 'Segoe UI';")
        content_layout.addWidget(name_lbl)

        deadline_str = case.get(_deadline_col) or 'N/A'
        status_text = _get_status_text(status, days)
        detail_lbl = QLabel(f'{deadline_str}   |   {status_text}')
        detail_lbl.setStyleSheet(
            f"color: {TXT_SEC}; font: 12pt 'Segoe UI';")
        content_layout.addWidget(detail_lbl)

        row_layout.addWidget(content, 1)

        # Days remaining badge
        if days is not None:
            days_widget = QWidget()
            days_widget.setFixedWidth(60)
            days_layout = QVBoxLayout(days_widget)
            days_layout.setContentsMargins(0, 8, 12, 8)
            days_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            days_num = QLabel(str(abs(days)))
            days_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days_num.setStyleSheet(
                f"color: {TXT_ACC}; font: bold 18pt 'Segoe UI';")
            days_layout.addWidget(days_num)

            days_lbl = QLabel('days')
            days_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days_lbl.setStyleSheet(
                f"color: {TXT_MUT}; font: 9pt 'Segoe UI';")
            days_layout.addWidget(days_lbl)

            row_layout.addWidget(days_widget)

        scroll_layout.addWidget(row)

    main_layout.addWidget(scroll_area, 1)

    # Buttons
    btn_frame = QWidget()
    btn_layout = QHBoxLayout(btn_frame)
    btn_layout.setContentsMargins(0, 0, 0, 0)
    btn_layout.addStretch()

    details_btn = QPushButton('View Details')
    details_btn.setFixedWidth(160)
    details_btn.setStyleSheet(
        f'QPushButton {{ background-color: {BTN_PRI}; color: #FFFFFF;'
        f" border: none; border-radius: 8px; min-height: 36px;"
        f" font: bold 12pt 'Segoe UI'; }}"
        f' QPushButton:hover {{ background-color: {BTN_PRI_HOV}; }}')
    details_btn.clicked.connect(lambda: _on_details(window, candidates))
    btn_layout.addWidget(details_btn)

    ok_btn = QPushButton('Dismiss')
    ok_btn.setFixedWidth(100)
    ok_btn.setStyleSheet(
        f'QPushButton {{ background-color: {BTN_SEC}; color: #FFFFFF;'
        f" border: none; border-radius: 8px; min-height: 36px;"
        f" font: bold 12pt 'Segoe UI'; }}"
        f' QPushButton:hover {{ background-color: {BTN_SEC_HOV}; }}')
    ok_btn.clicked.connect(lambda: _on_ok(window, candidates))
    btn_layout.addWidget(ok_btn)

    btn_layout.addStretch()
    main_layout.addWidget(btn_frame)

    window.show()
