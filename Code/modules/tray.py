"""
modules/tray.py
=============================================================================
Single responsibility:
    System Tray icon with menu (open/settings/backup/quit)
    + icon state switching (normal <-> error).

Uses QSystemTrayIcon (PyQt6) — no separate thread needed.
Qt manages the tray icon in the main event loop.

API:
    setup(root, callbacks)  -> initialize icon and menu
    start()                 -> show the tray icon
    stop()                  -> hide icon and clean up (safe to call repeatedly)
    set_error_icon()        -> switch to error icon (thread-safe via signal)
    set_normal_icon()       -> switch to normal icon (thread-safe via signal)
    show_balloon(title, msg)-> show a balloon / toast notification

No direct SQL, no customtkinter, no direct UI beyond the tray.
Uses event_bus to receive CIRCUIT_BREAKER_OPENED/CLOSED from scheduler.
=============================================================================
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, TypedDict

from PyQt6.QtCore import QMetaObject, Qt, Q_ARG
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
from PyQt6.QtWidgets import QSystemTrayIcon, QMenu

from utils import event_bus
from utils.setting_keys import Events

logger = logging.getLogger(__name__)


# HI-6: Strongly-typed callback contract.
#
# Before this TypedDict, ``setup(root, callbacks: dict)`` accepted any
# dict and used ``callbacks.get('key', lambda: None)()`` to invoke
# menu actions. A typo in the caller's key (``'create_backup'`` vs
# ``'backup'``) silently produced a dead menu item with no error and
# no log entry — the user clicked Backup forever and nothing happened.
# The TypedDict + the explicit required-key check in ``setup`` makes
# any such mismatch a hard, immediate error at startup.
class TrayCallbacks(TypedDict, total=False):
    """Required callbacks for the system tray menu actions.

    Patch 1 (#19): ``welcome_wizard`` is optional so legacy callers that
    supply the four required entries keep working unchanged. The menu
    item is simply omitted when the key is absent.
    """
    open: Callable[[], None]
    settings: Callable[[], None]
    backup: Callable[[], None]
    quit: Callable[[], None]
    welcome_wizard: Callable[[], None]


_REQUIRED_TRAY_CALLBACKS: frozenset[str] = frozenset({
    'open', 'settings', 'backup', 'quit',
})


# ── Module state (singleton) ────────────────────────────────────────────
_tray: QSystemTrayIcon | None = None
_root = None
_callbacks: TrayCallbacks | dict = {}
_normal_icon: QIcon | None = None
_error_icon: QIcon | None = None
_events_subscribed: bool = False

# Application title (tooltip)
_TITLE_NORMAL = 'Trademark Monitor'
_TITLE_ERROR = 'Trademark Monitor — Error!'


# ══════════════════════════════════════════════════════════════════════════
#  Load icons
# ══════════════════════════════════════════════════════════════════════════

def _create_fallback_icon(color: str, size: int = 64) -> QIcon:
    """Create a simple fallback icon (colored circle) when asset files are absent.

    Batch 09 / Snake.md 5.9: every QPainter call wrapped in try/finally
    so ``painter.end()`` is always called. Without this, an exception
    from ``setBrush`` / ``setPen`` / ``drawEllipse`` (observed on some
    Linux display drivers) would leave the QPixmap locked to this
    painter — subsequent uses would fail with ``QPainter::begin: A
    paint device can only be painted by one painter at a time`` and
    the tray icon would stay blank for the rest of the session.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(color))
        painter.setPen(QColor('white'))
        margin = max(1, size // 8)
        painter.drawEllipse(margin, margin, size - 2 * margin, size - 2 * margin)
    finally:
        painter.end()
    return QIcon(pixmap)


def _load_icon_file(path: Path, fallback_color: str) -> QIcon:
    """Attempt to load an image from a file with fallback."""
    if path.exists():
        try:
            icon = QIcon(str(path))
            if not icon.isNull():
                logger.info('Tray icon loaded: %s', path)
                return icon
        except Exception as exc:
            logger.warning('Failed to load tray icon %s: %s', path, exc)
    else:
        logger.warning('Tray icon not found: %s — using fallback', path)

    return _create_fallback_icon(fallback_color)


def _get_assets_dir() -> Path:
    """Path to the icons directory."""
    import sys as _sys
    if getattr(_sys, 'frozen', False):
        return Path(_sys._MEIPASS) / 'assets'
    return Path(__file__).resolve().parent.parent / 'assets'


def _load_icons() -> None:
    """Load both icons (normal + error) from assets/ or create fallback."""
    global _normal_icon, _error_icon

    assets_dir = _get_assets_dir()

    _normal_icon = _load_icon_file(assets_dir / 'icon.png', '#4CAF50')
    _error_icon = _load_icon_file(assets_dir / 'icon_error.png', '#FF1744')


# ══════════════════════════════════════════════════════════════════════════
#  Event Bus callbacks — named functions (not lambdas)
# ══════════════════════════════════════════════════════════════════════════

def _on_breaker_opened_event(_=None) -> None:
    """Switch tray to error icon when circuit breaker opens."""
    set_error_icon()


def _on_breaker_closed_event(_=None) -> None:
    """Restore tray to normal icon when circuit breaker closes."""
    set_normal_icon()


def _on_reset_failed_event(_=None) -> None:
    """Show balloon notification when daily reset fails."""
    show_balloon(
        'Daily Reset Failed',
        'The daily notification reset failed.\n'
        'Notifications may be unreliable today.',
    )


# F-07 follow-up R3 (audit 2026-04-19): give ``DB_HEALTH_DEGRADED`` a
# real consumer so the event stops being "loud-but-ignored". Multiple
# publishers fire this event (close_all WAL checkpoint failure, FTS
# rebuild failure, scheduler housekeeping issues, history cleanup
# skip-streak, base_window cleanup failure). All previously vanished
# into log files no operator reads in real time. The tray balloon is
# the lightest consumer that gets the operator's attention without
# blocking work; the full payload still lives in the log for forensics.
#
# Throttle: balloon notifications are intrusive on Windows, so we
# debounce to at most one per ``_DB_HEALTH_BALLOON_INTERVAL_SECONDS``
# regardless of how many degraded events fire. The log line still
# captures every event — only the user-facing toast is throttled.
import time as _tray_time
_DB_HEALTH_BALLOON_INTERVAL_SECONDS: float = 300.0  # one balloon per 5 min
_db_health_last_balloon_at: float = 0.0


def _on_db_health_degraded_event(payload=None) -> None:
    """Surface DB health regressions to the operator via tray balloon.

    The payload is a dict with at least ``reason``; specific publishers
    add fields (``wal_bytes_remaining``, ``consecutive_skips``, etc.).
    We summarise by reason so operators know which subsystem to look
    at first.
    """
    global _db_health_last_balloon_at
    now = _tray_time.monotonic()
    if (now - _db_health_last_balloon_at) < _DB_HEALTH_BALLOON_INTERVAL_SECONDS:
        return  # throttled
    _db_health_last_balloon_at = now

    reason = ''
    detail = ''
    if isinstance(payload, dict):
        reason = str(payload.get('reason', '')).strip() or 'unknown'
        # Pick the most useful field per known reason; fall back to
        # the raw payload string for unknown reasons so support can
        # still triage from the balloon text alone.
        if reason == 'cleanup_old_records_skip_streak':
            detail = (
                f"History cleanup blocked {payload.get('consecutive_skips', '?')} "
                f"days in a row by a long-held writer."
            )
        elif reason == 'wal_checkpoint_incomplete':
            detail = (
                f"WAL checkpoint left {payload.get('wal_bytes_remaining', '?')} "
                f"bytes; next launch will replay."
            )
        elif reason == 'wal_checkpoint_failed':
            detail = f"WAL checkpoint raised: {payload.get('error', 'unknown error')}"
        elif reason == 'fts_index_rebuilt':
            detail = "Search index was rebuilt after a trigger failure."
        else:
            detail = f"Reason: {reason}. See application log for details."
    else:
        reason = 'unknown'
        detail = "See application log for details."

    show_balloon('Database Health Warning', detail)


def _on_db_health_degraded_safe(payload=None) -> None:
    """Wrapper that NEVER raises into the event_bus dispatcher.

    Tray balloon code touches the Windows shell which has historically
    raised RuntimeError under exotic states (concurrent shell restart,
    notification spam protection). The event_bus subscriber contract
    is fail-closed (one bad subscriber should not break others), so we
    swallow inside the wrapper and log defensively.
    """
    try:
        _on_db_health_degraded_event(payload)
    except Exception as exc:
        logger.warning('tray: DB_HEALTH_DEGRADED handler raised: %s', exc)


# ══════════════════════════════════════════════════════════════════════════
#  Public API
# ══════════════════════════════════════════════════════════════════════════

def setup(root, callbacks: TrayCallbacks) -> None:
    """Initialize the System Tray icon without showing it.

    Args:
        root: The main application window (QMainWindow) — used as parent.
        callbacks: A ``TrayCallbacks`` dict whose every key (``open``,
            ``settings``, ``backup``, ``quit``) maps to a no-arg
            callable. Missing keys raise ``ValueError`` immediately so
            a typo in main.py becomes a startup-time crash instead of
            a silently dead menu item (HI-6).

    Called once from main.py before start().
    Idempotent: subsequent calls are ignored with a warning.

    Raises:
        ValueError: If any required callback key is missing or if its
            value is not callable.
    """
    global _tray, _root, _callbacks

    if _tray is not None:
        logger.warning(
            'tray.setup() called while tray already exists — '
            'ignoring duplicate call. '
            'Call stop() before setup() if re-initialization is needed.'
        )
        return

    # HI-6: validate the callback contract upfront so a typo in main.py
    # is a hard error, not a silently dead menu item.
    missing = _REQUIRED_TRAY_CALLBACKS - set(callbacks.keys())
    if missing:
        raise ValueError(
            f'tray.setup: missing required callbacks: {sorted(missing)}. '
            f'Expected keys: {sorted(_REQUIRED_TRAY_CALLBACKS)}.'
        )
    not_callable = [
        k for k in _REQUIRED_TRAY_CALLBACKS if not callable(callbacks.get(k))
    ]
    if not_callable:
        raise ValueError(
            f'tray.setup: callback values must be callable; '
            f'non-callable keys: {sorted(not_callable)}.'
        )

    _root = root
    _callbacks = callbacks

    # ── Load icons ──
    _load_icons()

    # ── Create tray icon ──
    _tray = QSystemTrayIcon(_normal_icon, _root)
    _tray.setToolTip(_TITLE_NORMAL)

    # ── Build menu ──
    menu = QMenu()

    open_action = menu.addAction('Open')
    open_action.triggered.connect(lambda: _callbacks['open']())

    menu.addSeparator()

    settings_action = menu.addAction('Settings')
    settings_action.triggered.connect(lambda: _callbacks['settings']())

    backup_action = menu.addAction('Backup')
    backup_action.triggered.connect(lambda: _callbacks['backup']())

    # Patch 1 (#19): re-open the first-run wizard on demand. The action
    # is inserted only when the caller wired a callback so existing
    # tests that build tray with the legacy four-callback dict continue
    # to pass without modification.
    if 'welcome_wizard' in _callbacks:
        menu.addSeparator()
        wizard_action = menu.addAction('Show Welcome Wizard...')
        wizard_action.triggered.connect(lambda: _callbacks['welcome_wizard']())

    menu.addSeparator()

    quit_action = menu.addAction('Quit')
    quit_action.triggered.connect(lambda: _callbacks['quit']())

    _tray.setContextMenu(menu)

    # Double-click on tray icon opens the app
    _tray.activated.connect(_on_tray_activated)

    # ── Circuit Breaker events ──
    # F-003 fix: guard against double-subscribe on re-setup.
    global _events_subscribed
    if not _events_subscribed:
        event_bus.subscribe(Events.CIRCUIT_BREAKER_OPENED, _on_breaker_opened_event)
        event_bus.subscribe(Events.CIRCUIT_BREAKER_CLOSED, _on_breaker_closed_event)
        event_bus.subscribe(Events.DAILY_RESET_FAILED, _on_reset_failed_event)
        # F-07 R3 follow-up: real consumer for DB_HEALTH_DEGRADED so the
        # event isn't loud-but-ignored. Throttled inside the handler.
        event_bus.subscribe(Events.DB_HEALTH_DEGRADED, _on_db_health_degraded_safe)
        _events_subscribed = True

    logger.info('Tray icon setup complete')


def _on_tray_activated(reason: QSystemTrayIcon.ActivationReason) -> None:
    """Handle tray icon activation (double-click = open app)."""
    if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
        open_cb = _callbacks.get('open')
        if open_cb:
            open_cb()


def start() -> None:
    """Show the System Tray icon.

    Called from main.py after setup().
    No separate thread needed — Qt manages it in the event loop.
    """
    if _tray is None:
        logger.error('tray.start() called before setup() — skipping')
        return

    _tray.show()
    logger.info('Tray icon shown')


def stop() -> None:
    """Hide the System Tray icon and clean up state.

    Safe to call repeatedly (idempotent).
    Called from main.py on final shutdown.
    """
    global _tray, _events_subscribed

    # Unsubscribe event_bus callbacks
    if _events_subscribed:
        for evt, cb in [
            (Events.CIRCUIT_BREAKER_OPENED, _on_breaker_opened_event),
            (Events.CIRCUIT_BREAKER_CLOSED, _on_breaker_closed_event),
            (Events.DAILY_RESET_FAILED, _on_reset_failed_event),
            # F-07 R3 follow-up — symmetric with the subscribe in setup().
            (Events.DB_HEALTH_DEGRADED, _on_db_health_degraded_safe),
        ]:
            try:
                event_bus.unsubscribe(evt, cb)
            except Exception:
                pass
        _events_subscribed = False

    if _tray is not None:
        # Batch 09 / Snake.md 5.8: flush any pending balloon tip +
        # detach the context menu BEFORE hide() so the native
        # Shell_NotifyIcon handle on Windows is released cleanly.
        # Without this, the OS kept a ghost tray icon visible until
        # the user hovered over the systray area.
        try:
            _tray.setContextMenu(None)
        except Exception as exc:
            logger.debug('tray.stop: setContextMenu(None) failed: %s', exc)
        # ─────────────────────────────────────────────────────────
        # TRY-01 FIX (2026-04-17): block queued signals on the tray
        # BEFORE running processEvents(). Previously processEvents
        # was called between setContextMenu(None) and hide(), which
        # let any pending ``show_balloon()`` still sitting in the
        # Qt event queue (queued from the scheduler's circuit-breaker
        # on-open callback, say) fire and re-engage the native
        # Shell_NotifyIcon handle — the subsequent hide() then raced
        # against the just-re-registered balloon, leaving a ghost
        # icon in the systray that only cleared after a mouse hover.
        # ``blockSignals(True)`` + ``removePostedEvents`` drops those
        # pending invocations safely; we unblock right before hide()
        # so the hide itself is not suppressed. The shutdown path
        # doesn't need any pending balloon to actually fire — they
        # were notifications the user won't see anyway.
        # ─────────────────────────────────────────────────────────
        try:
            from PyQt6.QtCore import QCoreApplication
            app = QCoreApplication.instance()
            if app is not None:
                try:
                    _tray.blockSignals(True)
                except Exception as _blk_exc:
                    logger.debug('tray.stop: blockSignals failed: %s', _blk_exc)
                try:
                    # Drop queued slot invocations targeting _tray so
                    # processEvents below cannot re-engage the native
                    # handle via a stale show_balloon / showMessage.
                    QCoreApplication.removePostedEvents(_tray)
                except Exception as _rem_exc:
                    logger.debug('tray.stop: removePostedEvents failed: %s', _rem_exc)
                app.processEvents()
                try:
                    _tray.blockSignals(False)
                except Exception:
                    pass
        except Exception:
            pass
        try:
            _tray.hide()
            logger.info('Tray icon hidden')
        except Exception as exc:
            logger.warning('Error hiding tray icon: %s', exc)
        finally:
            _tray = None


def show_balloon(title: str, message: str) -> None:
    """Show a balloon tip / toast notification via the tray icon.

    Batch 01 / Snake.md 6.1: ``QSystemTrayIcon.showMessage`` is NOT
    documented thread-safe, yet callers include ``scheduler._on_breaker_open``
    which fires on the APScheduler worker thread. Route through
    ``QMetaObject.invokeMethod(..., QueuedConnection)`` — the same
    pattern used by ``set_error_icon`` / ``set_normal_icon``. Direct
    calls from the GUI thread still work (QueuedConnection still
    dispatches, just via the event loop).
    No effect if the icon has not been set up.
    """
    if _tray is None:
        return
    try:
        QMetaObject.invokeMethod(
            _tray, 'showMessage', Qt.ConnectionType.QueuedConnection,
            Q_ARG(str, title),
            Q_ARG(str, message),
            Q_ARG(QSystemTrayIcon.MessageIcon, QSystemTrayIcon.MessageIcon.Warning),
            Q_ARG(int, 5000),
        )
    except Exception as exc:
        logger.debug('show_balloon: invokeMethod() failed: %s', exc)


def set_error_icon() -> None:
    """Switch to the error icon (red circle).

    F-16: marshalled to the GUI thread via QMetaObject.invokeMethod
    with QueuedConnection so it is safe from any thread.
    QSystemTrayIcon.setIcon / setToolTip are NOT documented
    thread-safe; the previous direct call could silently no-op or
    crash when delivered off the GUI thread under F-01 fallback
    paths.
    """
    if _tray is None or _error_icon is None:
        return
    try:
        QMetaObject.invokeMethod(
            _tray, 'setIcon', Qt.ConnectionType.QueuedConnection,
            Q_ARG(QIcon, _error_icon),
        )
        QMetaObject.invokeMethod(
            _tray, 'setToolTip', Qt.ConnectionType.QueuedConnection,
            Q_ARG(str, _TITLE_ERROR),
        )
        logger.warning('Tray icon -> error state')
    except Exception as exc:
        logger.warning('Failed to set error icon: %s', exc)


def set_normal_icon() -> None:
    """Switch to the normal icon (green circle).

    F-16: marshalled to the GUI thread via QMetaObject.invokeMethod
    with QueuedConnection. See ``set_error_icon``.
    """
    if _tray is None or _normal_icon is None:
        return
    try:
        QMetaObject.invokeMethod(
            _tray, 'setIcon', Qt.ConnectionType.QueuedConnection,
            Q_ARG(QIcon, _normal_icon),
        )
        QMetaObject.invokeMethod(
            _tray, 'setToolTip', Qt.ConnectionType.QueuedConnection,
            Q_ARG(str, _TITLE_NORMAL),
        )
        logger.info('Tray icon -> normal state')
    except Exception as exc:
        logger.warning('Failed to set normal icon: %s', exc)
