"""
ui/redesign/main_window.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Main dashboard — Glassmorphism Light redesign.
    Cases table + filtering + commands + auto-refresh.

Not a QMainWindow — this is a plain class that receives the root QMainWindow
and builds its UI as the central widget (same pattern as the original MainWindow).

Subscribed events:
    SETTINGS_CHANGED          → reload_colors()
    CASE_UPDATED              → reload_table() + toast
    CASE_ADDED                → reload_table() + toast
    CASE_DELETED              → reload_table() + toast
    IMPORT_COMPLETED          → reload_table() + reload_columns() + toast
    COLUMNS_CHANGED           → reload_columns() + reload_table()
    CIRCUIT_BREAKER_OPENED    → show alert banner
    CIRCUIT_BREAKER_CLOSED    → hide alert banner
    DAILY_RESET_FAILED        → show DB warning banner
    DAILY_RESET_OK            → hide DB warning banner
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
from datetime import date

from PyQt6.QtWidgets import (
    QWidget, QMainWindow, QVBoxLayout, QHBoxLayout, QFrame,
    QPushButton, QLabel, QLineEdit, QSizePolicy, QApplication,
    QMessageBox, QFileDialog, QMenu, QDialog, QComboBox,
    QGraphicsOpacityEffect, QInputDialog,
)
from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation
from PyQt6.QtGui import (
    QColor, QPainter, QLinearGradient, QRadialGradient,
    QFont, QBrush, QResizeEvent, QShortcut, QKeySequence,
)

from modules import cases_db, history_db, file_manager
from utils import event_bus
from utils.deadline_status import DeadlineStatus
from utils.exceptions import DatabaseError, ImportValidationError
from utils.setting_keys import Events, ChangeType, UIKeys

from ui.redesign.styles import (
    TOPBAR_QSS, HAMBURGER_BTN_QSS, GHOST_BTN_QSS, GHOST_BTN_SUBTLE_QSS, ALERT_BTN_QSS,
    PRIMARY_BTN_QSS,
    STAT_CARD_QSS, SEARCH_INPUT_QSS,
    FONT_FAMILY,
    ACCENT_PRIMARY, ACCENT_DARK, ACCENT_MUTED,
    STATUS_EXPIRED, STATUS_DANGER, STATUS_WARNING, STATUS_SAFE,
    ACCENT_HINT,
    CONTEXT_MENU_QSS,
)
from ui.redesign.sidebar import SidebarDrawer
from ui.redesign.table_widget import TableCard

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════
#  Background widget — gradient + decorative blobs
# ══════════════════════════════════════════════════════════════════════════

class _BackgroundWidget(QWidget):
    """Central widget that paints the diagonal gradient background + blobs."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._resize_callback = None

    def set_resize_callback(self, callback) -> None:
        self._resize_callback = callback

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # Main diagonal gradient
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor("#EDE9FF"))
        grad.setColorAt(0.4, QColor("#F3F0FF"))
        grad.setColorAt(0.7, QColor("#E8E4FF"))
        grad.setColorAt(1.0, QColor("#F0ECFF"))
        p.fillRect(self.rect(), QBrush(grad))

        # Blob 1 — top-right: 320×320, #6352DD at 12% opacity
        blob1 = QRadialGradient(w - 60, -100, 160)
        blob1.setColorAt(0.0, QColor(99, 82, 221, 31))
        blob1.setColorAt(1.0, QColor(99, 82, 221, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(blob1))
        p.drawEllipse(int(w - 60 - 160), -100 - 160, 320, 320)

        # Blob 2 — bottom-left: 200×200, #8B5CF6 at 9% opacity
        blob2 = QRadialGradient(80, h + 40, 100)
        blob2.setColorAt(0.0, QColor(139, 92, 246, 23))
        blob2.setColorAt(1.0, QColor(139, 92, 246, 0))
        p.setBrush(QBrush(blob2))
        p.drawEllipse(80 - 100, int(h - 40 - 100), 200, 200)

        p.end()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._resize_callback:
            self._resize_callback()


# ══════════════════════════════════════════════════════════════════════════
#  Stat card widget
# ════════��═════════════════════════════════════════════════════════════════

class _StatCard(QFrame):
    """Single stat card widget."""

    def __init__(
        self,
        dot_color: str,
        text_color: str,
        label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.setStyleSheet(STAT_CARD_QSS.format())
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # Colored dot
        self._dot = dot = QLabel()
        dot.setFixedSize(7, 7)
        dot.setStyleSheet(f"""
            QLabel {{
                background-color: {dot_color};
                border-radius: 4px;
                min-width: 7px;
                max-width: 7px;
                min-height: 7px;
                max-height: 7px;
            }}
        """)
        layout.addWidget(dot)

        # Number
        self._number_label = QLabel("0")
        self._number_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 15px;
                font-weight: bold;
                color: {text_color};
            }}
        """)
        layout.addWidget(self._number_label)

        # Label
        self._text_label = lbl = QLabel(label)
        lbl.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 11px;
                font-weight: normal;
                color: {text_color};
                margin-left: 2px;
            }}
        """)
        layout.addWidget(lbl)
        layout.addStretch()

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._key: str = ""
        self._click_callback = None
        self._base_qss = STAT_CARD_QSS.format()
        self._hover_qss = self._base_qss + " #StatCard { background-color: rgba(99,82,221,0.08); }"

    def set_click_callback(self, key: str, callback) -> None:
        self._key = key
        self._click_callback = callback

    def enterEvent(self, event) -> None:
        self.setStyleSheet(self._hover_qss)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setStyleSheet(self._base_qss)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if self._click_callback and event.button() == Qt.MouseButton.LeftButton:
            self._click_callback(self._key)
        super().mousePressEvent(event)

    def set_colors(self, dot_color: str, text_color: str) -> None:
        """Update the dot and text colors (e.g., after user changes settings)."""
        self._dot.setStyleSheet(f"""
            QLabel {{
                background-color: {dot_color};
                border-radius: 4px;
                min-width: 7px; max-width: 7px;
                min-height: 7px; max-height: 7px;
            }}
        """)
        self._number_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 15px; font-weight: bold;
                color: {text_color};
            }}
        """)
        self._text_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 11px; font-weight: normal;
                color: {text_color}; margin-left: 2px;
            }}
        """)

    def set_value(self, value: int) -> None:
        self._number_label.setText(str(value))


# ══════════════════════════════════════════════════════════════════════════
#  Hamburger button
# ══════════════════════════════════════════════════════════════════════════

class HamburgerButton(QPushButton):
    """Custom hamburger button that paints three lines."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("HamburgerBtn")
        self.setStyleSheet(HAMBURGER_BTN_QSS)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(34, 34)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#6352DD"))

        cx = self.width() / 2
        cy = self.height() / 2
        line_w = 15
        line_h = 1.7
        gap = 4

        for i in range(3):
            y = cy - line_h / 2 + (i - 1) * (line_h + gap)
            p.drawRoundedRect(
                int(cx - line_w / 2), int(y),
                int(line_w), int(line_h + 0.5),
                1, 1,
            )
        p.end()


# ══════════════════════════════════════════════════════════════════════════
#  Toast notification widget
# ══════════════════════════════════════════════════════════════════════════

class _ToastWidget(QLabel):
    """Semi-transparent toast notification that fades in/out at the bottom-right."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"""
            QLabel {{
                background-color: rgba(45, 31, 122, 0.88);
                color: white;
                font-family: {FONT_FAMILY};
                font-size: 12px;
                font-weight: bold;
                border-radius: 10px;
                padding: 10px 20px;
            }}
        """)
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)
        self.hide()

        self._fade_in_anim = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade_in_anim.setDuration(200)

        self._fade_out_anim = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade_out_anim.setDuration(400)
        self._fade_out_anim.finished.connect(self._on_fade_out_done)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start_fade_out)

    def show_message(self, text: str, duration: int = 3000) -> None:
        self.setText(text)
        self.adjustSize()
        # Position at bottom-right of parent
        parent = self.parentWidget()
        if parent:
            x = parent.width() - self.width() - 20
            y = parent.height() - self.height() - 20
            self.move(max(x, 10), max(y, 10))
        self.show()
        self.raise_()
        self._fade_in_anim.stop()
        self._fade_out_anim.stop()
        self._fade_in_anim.setStartValue(self._opacity.opacity())
        self._fade_in_anim.setEndValue(1.0)
        self._fade_in_anim.start()
        self._timer.start(duration)

    def _start_fade_out(self) -> None:
        self._fade_out_anim.setStartValue(self._opacity.opacity())
        self._fade_out_anim.setEndValue(0.0)
        self._fade_out_anim.start()

    def _on_fade_out_done(self) -> None:
        if self._opacity.opacity() < 0.01:
            self.hide()


class _AlertButton(QPushButton):
    """Alerts button with a red badge count overlay."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("🔔", parent)
        self._count = 0

    def set_count(self, count: int) -> None:
        self._count = count
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._count <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = str(self._count) if self._count <= 99 else "99+"
        font = QFont("Segoe UI", 7)
        font.setBold(True)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = max(fm.horizontalAdvance(text) + 6, 16)
        th = fm.height() + 2
        x = self.width() - tw - 2
        y = 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#DC2626"))
        p.drawRoundedRect(x, y, tw, th, th // 2, th // 2)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(x, y, tw, th, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


# ══════════════════════════════════════════════════════════════════════════
#  Main Window (plain class — receives root QMainWindow)
# ══════════════════════════════════════════════════════════════════════════

class MainWindow:
    """Main dashboard — Glassmorphism Light redesign.

    Initialization order:
        _build_topbar → _build_alert_banners → _build_stats_row → _build_search_row
        → TableCard → SidebarDrawer → _setup_keyboard_shortcuts → _setup_events
        → _load_font_size → reload_table
    """

    # File type filters for attach/logo operations
    _FILE_TYPES = (
        'All Supported (*.pdf *.doc *.docx *.xls *.xlsx *.png *.jpg *.jpeg *.bmp *.gif *.tiff);;'
        'PDF (*.pdf);;Word (*.doc *.docx);;Excel (*.xls *.xlsx);;'
        'Images (*.png *.jpg *.jpeg *.bmp *.gif *.tiff);;All Files (*.*)'
    )
    _IMAGE_TYPES = 'Images (*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp);;All Files (*.*)'

    def __init__(self, root: QMainWindow) -> None:
        self._root = root

        # ─────────────────────────────────────────────────────────────
        # UI-06 FIX (2026-04-17): MainWindow is NOT a QWidget subclass,
        # so Qt never dispatches its overridden ``closeEvent`` — the
        # override below (line ~2610) was dead code for the entire
        # history of the project. Every reference held by
        # ``self._subscriptions`` (12+ event_bus callbacks) leaked on
        # every close because cleanup() only ran when main.py
        # explicitly invoked it. We install an event filter on the
        # wrapped QMainWindow so QEvent.Close reaches cleanup()
        # deterministically, regardless of the main.py teardown path.
        # ─────────────────────────────────────────────────────────────
        try:
            from PyQt6.QtCore import QObject as _QObject, QEvent as _QEvent

            _mw_ref = self

            class _CloseRelay(_QObject):
                def __init__(self) -> None:
                    super().__init__()
                    self._fired = False

                def eventFilter(self, obj, event):  # type: ignore[override]
                    try:
                        if event.type() == _QEvent.Type.Close and not self._fired:
                            self._fired = True
                            try:
                                _mw_ref.cleanup()
                            except Exception as _exc:
                                try:
                                    logger.error(
                                        'MainWindow UI-06 close-relay cleanup failed: %s',
                                        _exc, exc_info=True,
                                    )
                                except Exception:
                                    pass
                    except Exception:
                        pass
                    return False  # never consume the event

            self._close_relay = _CloseRelay()
            self._root.installEventFilter(self._close_relay)
        except Exception as _filter_exc:
            # Filter install must never abort MainWindow construction.
            try:
                logger.warning(
                    'MainWindow: UI-06 close-relay install failed: %s',
                    _filter_exc,
                )
            except Exception:
                pass

        # ── Display state ────────────────────────────────────────────────
        self._all_cases: list[dict] = []
        self._active_filter: str | None = None  # sidebar filter view name
        self._subscriptions: list[tuple[str, object]] = []
        # Smart filter (DONIG.md §4.2): per-column filter state. Cleared on
        # scope change / full clear. NOT persisted across restarts (matches
        # the prior search-row behavior).
        #   - column_filters[col] = [v1, v2, ...]  # text columns (None = Blank)
        #   - column_date_ranges[col] = (from_iso|None, to_iso|None, include_blank)
        self._column_filters: dict[str, list] = {}
        self._column_date_ranges: dict[str, tuple] = {}
        self._active_filter_popup = None  # holds the currently-open FilterPopup

        # ── Singleton window references ───────────────────────────────────
        self._settings_window: object | None = None
        self._import_window: object | None = None
        self._add_case_window: object | None = None
        self._full_history_window: object | None = None
        self._status_manager_window: object | None = None
        self._open_edit_forms: dict[int, object] = {}
        self._details_window: object | None = None
        self._case_details_windows: dict[int, object] = {}
        self._case_history_windows: dict[int, object] = {}

        # ── Debounce state ────────────────────────────────────────────────
        self._reload_pending: bool = False

        # ── F-022: banner error-condition flags ──────────────────────────
        self._circuit_breaker_active: bool = False
        self._daily_reset_failed: bool = False

        # ── Build the central widget (gradient background) ────────────────
        self._bg = _BackgroundWidget()
        self._bg.set_resize_callback(self._on_resize)
        root.setCentralWidget(self._bg)

        # Master layout
        master = QVBoxLayout(self._bg)
        master.setContentsMargins(0, 0, 0, 0)
        master.setSpacing(0)

        # Zone A — TopBar
        self._topbar = self._build_topbar()
        master.addWidget(self._topbar)

        # Alert banners (between topbar and content)
        self._build_alert_banners(master)

        # Zone B — Content Area
        content = QWidget(self._bg)
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 14)
        content_layout.setSpacing(12)

        # 1. Stats Row
        self._stats_row, self._stat_cards = self._build_stats_row()
        content_layout.addWidget(self._stats_row)

        # 2. Search Row (with advanced filters)
        self._search_row = self._build_search_row()
        content_layout.addWidget(self._search_row)

        # 3. Table Card
        self._table_card = TableCard(content)
        self._table_card.add_case_clicked.connect(self._on_add_case)
        self._table_card.edit_case_clicked.connect(self._on_edit_by_id)
        self._table_card.delete_case_clicked.connect(self._on_delete_by_id)
        self._table_card.import_clicked.connect(self._on_open_import)
        self._table_card.clear_filters_clicked.connect(self._clear_search)
        self._table_card.row_context_menu.connect(self._on_row_context_menu)
        self._table_card.header_context_menu.connect(self._on_header_context_menu)
        # Smart filter (DONIG.md §4.2): funnel click → open FilterPopup.
        self._table_card.column_filter_clicked.connect(self._on_column_filter_clicked)
        self._table_card.inline_edit_requested.connect(self._on_inline_edit)
        self._table_card.font_size_changed.connect(self._on_font_size_changed)
        self._table_card.page_size_changed.connect(self._on_page_size_changed)
        # Wire batch bar buttons
        self._table_card.batch_delete_btn.clicked.connect(
            lambda: self._on_batch_delete(self._table_card.get_selected_case_ids()))
        self._table_card.batch_status_btn.clicked.connect(
            lambda: self._on_batch_change_status(self._table_card.get_selected_case_ids()))
        # 2026-04-23: "Assign Owner" removed. v24 canonical reset drops
        # the ``owner_name`` column from both scopes; the button would
        # fail with "Disallowed fields: ['owner_name']" on any click.
        self._table_card.batch_export_btn.clicked.connect(
            lambda: self._on_export_selected(self._table_card.get_selected_cases()))
        content_layout.addWidget(self._table_card, 1)

        # v16: workspace tab bar (Excel-sheet style) at the bottom of the
        # content area. Switching tabs swaps the active scope in app_state
        # and reloads the table from the new workspace.
        self._workspace_tabs = self._build_workspace_tabs()
        content_layout.addWidget(self._workspace_tabs)

        master.addWidget(content, 1)

        # Sidebar (overlay — created last so it's on top)
        self._sidebar = SidebarDrawer(self._bg)
        self._sidebar.nav_clicked.connect(self._on_nav_click)

        # Toast notification (on top of everything)
        self._toast = _ToastWidget(self._bg)

        # Remove default chrome
        root.setMenuBar(None)
        root.setStatusBar(None)

        # Setup
        self._setup_keyboard_shortcuts()
        self._setup_events()
        self._load_font_size()
        self._load_page_size()
        self.reload_colors()  # Apply user-configured colors on startup

    # ══════════════════════════════════════════════════════════════════
    #  TopBar
    # ══════════════════════════════════════════════════════════════════

    def _build_topbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setStyleSheet(TOPBAR_QSS)
        bar.setFixedHeight(56)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(10)

        # Left — Hamburger
        hamburger = HamburgerButton()
        hamburger.setAccessibleName("Open navigation menu")
        hamburger.setToolTip("Open navigation menu")
        hamburger.clicked.connect(self._toggle_sidebar)
        layout.addWidget(hamburger)

        # App icon
        icon_label = QLabel()
        icon_label.setFixedSize(26, 26)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setText("⚖")
        icon_label.setStyleSheet(f"""
            QLabel {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #6352DD, stop:1 #8B5CF6);
                border-radius: 7px;
                color: white;
                font-size: 12px;
            }}
        """)
        layout.addWidget(icon_label)

        # App name
        app_name = QLabel("Trademark Monitor")
        app_name.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 15px;
                font-weight: bold;
                color: #2D1F7A;
            }}
        """)
        layout.addWidget(app_name)

        layout.addStretch()

        # Right — Action buttons
        import_btn = QPushButton("↑ Import", bar)
        import_btn.setStyleSheet(GHOST_BTN_QSS)
        import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_btn.setToolTip("Import from Excel (Ctrl+I)")
        import_btn.setAccessibleName("Import from Excel")
        import_btn.clicked.connect(self._on_open_import)
        layout.addWidget(import_btn)

        export_btn = QPushButton("↓ Export", bar)
        export_btn.setStyleSheet(GHOST_BTN_QSS)
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.setToolTip("Export to Excel (Ctrl+Shift+E)")
        export_btn.setAccessibleName("Export to Excel")
        export_btn.clicked.connect(self._on_export)
        layout.addWidget(export_btn)

        # Today's Alerts button (with badge count)
        self._alerts_btn = _AlertButton()
        self._alerts_btn.setAccessibleName("Today's Alerts")
        self._alerts_btn.setToolTip("Today's Alerts")
        self._alerts_btn.setStyleSheet(ALERT_BTN_QSS)
        self._alerts_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._alerts_btn.setFixedWidth(38)
        self._alerts_btn.clicked.connect(self._on_open_todays_alerts)
        layout.addWidget(self._alerts_btn)

        add_btn = QPushButton("+ Add Case", bar)
        add_btn.setStyleSheet(PRIMARY_BTN_QSS)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setToolTip("Add new case (Ctrl+N)")
        add_btn.setAccessibleName("Add new case")
        add_btn.clicked.connect(self._on_add_case)
        layout.addWidget(add_btn)

        return bar

    # ══════════════════════════════════════════════════════════════════
    #  Alert Banners
    # ══════════════════════════════════════════════════════════════════

    def _build_alert_banners(self, master_layout: QVBoxLayout) -> None:
        """Build alert banners for circuit breaker and daily reset failures."""
        # Circuit breaker alert banner
        self._alert_banner = QFrame()
        self._alert_banner.setStyleSheet(f"""
            QFrame {{
                background-color: rgba(220, 38, 38, 0.92);
                border-radius: 0px;
            }}
        """)
        self._alert_banner.setFixedHeight(40)
        self._alert_banner.setVisible(False)

        ab_layout = QHBoxLayout(self._alert_banner)
        ab_layout.setContentsMargins(16, 6, 16, 6)

        ab_label = QLabel(
            "⚠  Background monitoring has stopped due to repeated errors. "
            "Notifications are paused."
        )
        ab_label.setStyleSheet(f"""
            QLabel {{
                color: white;
                font-family: {FONT_FAMILY};
                font-size: 11px;
                font-weight: bold;
            }}
        """)
        ab_layout.addWidget(ab_label, 1)

        restart_btn = QPushButton("Restart", self._alert_banner)
        restart_btn.setFixedSize(70, 26)
        restart_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.20);
                color: white;
                border: 1px solid rgba(255, 255, 255, 0.30);
                border-radius: 6px;
                font-family: {FONT_FAMILY};
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.30);
            }}
        """)
        restart_btn.setAccessibleName("Restart application")
        restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        restart_btn.clicked.connect(self._restart_app)
        ab_layout.addWidget(restart_btn)

        close_btn = QPushButton("✕", self._alert_banner)
        close_btn.setFixedSize(30, 30)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.12);
                color: white;
                border: none;
                border-radius: 6px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.25);
            }}
        """)
        close_btn.setAccessibleName("Dismiss alert")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self._dismiss_alert_banner)
        ab_layout.addWidget(close_btn)

        master_layout.addWidget(self._alert_banner)

        # DB warning banner (daily reset failure)
        self._db_warning_banner = QFrame()
        self._db_warning_banner.setStyleSheet(f"""
            QFrame {{
                background-color: rgba(234, 88, 12, 0.92);
                border-radius: 0px;
            }}
        """)
        self._db_warning_banner.setFixedHeight(40)
        self._db_warning_banner.setVisible(False)

        dbw_layout = QHBoxLayout(self._db_warning_banner)
        dbw_layout.setContentsMargins(16, 6, 16, 6)

        dbw_label = QLabel(
            "⚠  Daily notification reset failed — notifications may be unreliable today."
        )
        dbw_label.setStyleSheet(f"""
            QLabel {{
                color: white;
                font-family: {FONT_FAMILY};
                font-size: 11px;
                font-weight: bold;
            }}
        """)
        dbw_layout.addWidget(dbw_label, 1)

        dbw_close = QPushButton("✕", self._db_warning_banner)
        dbw_close.setFixedSize(30, 30)
        dbw_close.setStyleSheet(f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.12);
                color: white;
                border: none;
                border-radius: 6px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.25);
            }}
        """)
        dbw_close.setCursor(Qt.CursorShape.PointingHandCursor)
        dbw_close.clicked.connect(self._dismiss_db_warning_banner)
        dbw_layout.addWidget(dbw_close)

        master_layout.addWidget(self._db_warning_banner)

        # R8-6: persistent IMPORT_IN_PROGRESS banner — visible while a long
        # import is holding the server's write_lock so other clients see why
        # their saves are blocked.
        self._import_banner = QFrame()
        self._import_banner.setStyleSheet(
            "QFrame { background-color: rgba(234, 179, 8, 0.95); border-radius: 0px; }"
        )
        self._import_banner.setFixedHeight(40)
        self._import_banner.setVisible(False)
        ib_layout = QHBoxLayout(self._import_banner)
        ib_layout.setContentsMargins(16, 6, 16, 6)
        ib_label = QLabel('⏳ عملية استيراد قيد التنفيذ — الحفظ معطّل مؤقتاً.')
        ib_label.setStyleSheet(
            f"QLabel {{ color: #1F2937; font-family: {FONT_FAMILY}; "
            f"font-size: 11px; font-weight: bold; }}"
        )
        ib_layout.addWidget(ib_label, 1)
        master_layout.addWidget(self._import_banner)

    def _on_import_in_progress_start(self, _data=None) -> None:
        try:
            self._import_banner.setVisible(True)
        except Exception:
            pass

    def _on_import_in_progress_end(self, _data=None) -> None:
        try:
            self._import_banner.setVisible(False)
        except Exception:
            pass

    def _restart_app(self) -> None:
        # 2026-04-23: resolve main via ``sys.modules['__main__']`` to
        # avoid re-executing main.py's module-level code (see the
        # cleanup() header for the full rationale — same class of bug,
        # same fix). A direct-name import of main here would have
        # triggered a fresh load of ``main.py`` and re-run
        # ``_install_rpc_proxies_if_client`` under a pinned HTTPS
        # transport, producing the same CRITICAL downgrade-refused
        # error even though the user's click was a legitimate restart.
        try:
            import sys as _sys
            _main_mod = _sys.modules.get('__main__')
            _restart = getattr(_main_mod, 'restart_app', None) if _main_mod else None
            if _restart is None:
                raise RuntimeError(
                    'restart_app not found on __main__ module — '
                    'the running entry-point does not expose it'
                )
            _restart()
        except Exception as exc:
            logger.error('restart_app failed: %s', exc)
            QMessageBox.critical(self._root, 'Restart', f'Could not restart: {exc}')

    def _show_alert_banner(self, _data=None) -> None:
        self._circuit_breaker_active = True
        self._alert_banner.setVisible(True)

    def _hide_alert_banner(self, _data=None) -> None:
        self._circuit_breaker_active = False
        self._alert_banner.setVisible(False)

    def _dismiss_alert_banner(self) -> None:
        """F-022: User clicked dismiss — hide the banner but re-show after 30 s
        if the circuit breaker is still active."""
        self._alert_banner.setVisible(False)
        if self._circuit_breaker_active:
            QTimer.singleShot(30_000, self._recheck_alert_banner)

    def _recheck_alert_banner(self) -> None:
        """Re-show the alert banner if the circuit breaker is still tripped."""
        if self._circuit_breaker_active:
            self._alert_banner.setVisible(True)

    def _show_db_warning_banner(self, _data=None) -> None:
        self._daily_reset_failed = True
        self._db_warning_banner.setVisible(True)

    def _hide_db_warning_banner(self, _data=None) -> None:
        self._daily_reset_failed = False
        self._db_warning_banner.setVisible(False)
        # Third-eye fix: ``DAILY_RESET_OK`` now arrives on remote clients
        # via the change_log (``_TRACKED_EVENTS`` in rpc_app.py). The
        # midnight reset set ``notified_today=0`` for every row — our
        # cached table is showing yesterday's alert state until we refresh.
        # Without this reload, clients on other PCs kept displaying
        # ``notified_today=1`` all through the next day, causing
        # duplicate-notification confusion reported by the audit.
        try:
            self._schedule_reload(_data)
        except Exception as exc:
            # Reload is best-effort — never let a UI refresh failure
            # keep the warning-banner stuck visible.
            import logging as _logging
            _logging.getLogger(__name__).debug(
                '_hide_db_warning_banner: reload skipped (%s)', exc,
            )

    def _dismiss_db_warning_banner(self) -> None:
        """F-022: User clicked dismiss — hide but re-show after 30 s
        if the daily-reset failure persists."""
        self._db_warning_banner.setVisible(False)
        if self._daily_reset_failed:
            QTimer.singleShot(30_000, self._recheck_db_warning_banner)

    def _recheck_db_warning_banner(self) -> None:
        """Re-show the DB warning banner if daily reset is still failed."""
        if self._daily_reset_failed:
            self._db_warning_banner.setVisible(True)

    # ══════════════════════════════════════════════════════════════════
    #  Stats Row
    # ══════════════════════════════════════════════════════════════════

    def _build_stats_row(self) -> tuple[QWidget, dict[str, _StatCard]]:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row.setFixedHeight(48)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        specs = [
            ("total",   ACCENT_PRIMARY, ACCENT_DARK, "Total"),
            ("expired", STATUS_EXPIRED, STATUS_EXPIRED, "Expired"),
            ("danger",  STATUS_DANGER,  STATUS_DANGER,  "Danger"),
            ("warning", STATUS_WARNING, STATUS_WARNING, "Warning"),
            ("safe",    STATUS_SAFE,    STATUS_SAFE,    "Safe"),
            ("na",      ACCENT_HINT,    ACCENT_MUTED,   "N/A"),
        ]

        # Map stat card keys to sidebar filter names
        _card_to_filter = {
            "total": "All Cases",
            "expired": "Expired Only",
            "danger": "Danger Only",
            "warning": "Warning Only",
            "safe": "Safe Only",
            "na": "N/A Only",
        }

        # Tooltips describing the filter each stat card applies on click
        _card_tooltips = {
            "total": "Show all cases",
            "expired": "Show only expired cases (past deadline)",
            "danger": "Show only danger cases (close to deadline)",
            "warning": "Show only warning cases",
            "safe": "Show only safe cases",
            "na": "Show only cases with no deadline (N/A)",
        }

        cards: dict[str, _StatCard] = {}
        for key, dot_color, text_color, label in specs:
            card = _StatCard(dot_color, text_color, label)
            card.set_click_callback(key, lambda k: self._on_nav_click(_card_to_filter.get(k, "All Cases")))
            card.setToolTip(_card_tooltips.get(key, "Click to filter: shows all cases matching this status"))
            cards[key] = card
            layout.addWidget(card)

        return row, cards

    # ══════════════════════════════════════════════════════════════════
    #  Search Row — with advanced filters
    # ══════════════════════════════════════════════════════════════════

    def _build_search_row(self) -> QWidget:
        """Top search row.

        Smart-filter revision (DONIG.md §8): the old advanced-filter row
        (country / status / date-from / date-to) was removed because those
        filters now live in per-column funnel popups on the table header.
        This row keeps the free-text FTS search, the "filters active" badge,
        and the global Clear button — concepts not covered by per-column
        funnels.
        """
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self._search_input = QLineEdit(row)
        self._search_input.setAccessibleName("Search cases by mark, app number, or owner")
        self._search_input.setPlaceholderText("Search — type a trademark name, application number…")
        self._search_input.setStyleSheet(SEARCH_INPUT_QSS)
        self._search_input.textChanged.connect(self._on_search_changed)
        self._search_input.returnPressed.connect(lambda: self._schedule_reload())
        layout.addWidget(self._search_input, 1)

        # Active filter indicator label (hidden by default)
        self._filter_indicator = QLabel()
        self._filter_indicator.setStyleSheet(f"""
            QLabel {{
                background-color: rgba(99, 82, 221, 0.12);
                color: #5244B3;
                font-family: {FONT_FAMILY};
                font-size: 11px;
                font-weight: bold;
                border-radius: 6px;
                padding: 5px 12px;
            }}
        """)
        self._filter_indicator.hide()
        layout.addWidget(self._filter_indicator)

        clear_btn = QPushButton("Clear", row)
        clear_btn.setStyleSheet(GHOST_BTN_SUBTLE_QSS)
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_search)
        layout.addWidget(clear_btn)

        return row

    # ══════════════════════════════════════════════════════════════════
    #  Workspace tab bar (v16 — bottom Excel-style tabs)
    # ══════════════════════════════════════════════════════════════════

    def _build_workspace_tabs(self) -> QWidget:
        """Bottom bar with two toggle buttons: Trademarks | Legal TM.

        Display-label note (2026-04-20): the user-visible label is
        "Legal TM" but the internal scope identifier remains
        ``SCOPE_LAW`` ('law') to avoid touching the DB schema, the
        scheduler, app_state, and every existing config/test that
        keys on the string. The rename is presentation-only.

        Each button reflects the current active scope and triggers a
        scope switch + table reload when clicked. We hold references in
        self._workspace_buttons keyed by scope so _on_scope_changed can
        re-paint them after an external scope change too.
        """
        from modules.database import SCOPE_TRADEMARKS, SCOPE_LAW
        from utils import app_state

        bar = QWidget()
        bar.setObjectName("WorkspaceTabBar")
        bar.setFixedHeight(38)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(2)

        self._workspace_buttons: dict[str, QPushButton] = {}
        active = app_state.get_active_scope()

        for scope_value, label in (
            (SCOPE_TRADEMARKS, 'Trademarks'),
            # 2026-04-20: display-label rename Law → Legal TM.
            # 2026-04-28: further renamed to "Legal Cases" per user
            # request. Internal scope id (SCOPE_LAW) is unchanged so
            # DB rows, config, and scheduler entries keep working —
            # only the user-visible label moves.
            (SCOPE_LAW, 'Legal Cases'),
        ):
            btn = QPushButton(label, bar)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setCheckable(True)
            btn.setChecked(scope_value == active)
            btn.setMinimumWidth(140)
            btn.setMinimumHeight(34)
            btn.clicked.connect(
                lambda _checked, s=scope_value: self._on_workspace_tab_clicked(s)
            )
            self._workspace_buttons[scope_value] = btn
            layout.addWidget(btn)

        layout.addStretch()
        self._apply_workspace_tab_styles()
        return bar

    def _apply_workspace_tab_styles(self) -> None:
        """Paint workspace tabs based on the currently active scope."""
        from utils import app_state
        active = app_state.get_active_scope()
        for scope_value, btn in self._workspace_buttons.items():
            is_active = (scope_value == active)
            btn.setChecked(is_active)
            if is_active:
                btn.setStyleSheet("""
                    QPushButton {
                        background: #FFFFFF;
                        color: #2D1F7A;
                        border: 1px solid #C9C2F0;
                        border-bottom: 3px solid #6352DD;
                        border-top-left-radius: 8px;
                        border-top-right-radius: 8px;
                        font-weight: 600;
                        padding: 4px 18px;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: rgba(255,255,255,0.45);
                        color: #6B6B8C;
                        border: 1px solid rgba(201,194,240,0.6);
                        border-bottom: 1px solid #C9C2F0;
                        border-top-left-radius: 8px;
                        border-top-right-radius: 8px;
                        padding: 4px 18px;
                    }
                    QPushButton:hover {
                        background: rgba(255,255,255,0.7);
                        color: #2D1F7A;
                    }
                """)

    def _on_workspace_tab_clicked(self, scope_value: str) -> None:
        """User clicked a workspace tab — switch scope and reload."""
        from utils import app_state
        if app_state.get_active_scope() == scope_value:
            # Already active — re-check the button (clickable toggle could
            # otherwise leave it unchecked) and skip the reload.
            self._apply_workspace_tab_styles()
            return
        app_state.set_active_scope(scope_value)
        # set_active_scope publishes ACTIVE_SCOPE_CHANGED which triggers
        # _on_active_scope_changed below; we still call _apply_styles
        # immediately for instant visual feedback.
        self._apply_workspace_tab_styles()

    def _on_active_scope_changed(self, _data=None) -> None:
        """Handler for the ACTIVE_SCOPE_CHANGED event_bus signal.

        v17: each workspace exposes its OWN column_meta rows so the
        table headers, filter dropdowns, and inline-edit dispatch all
        depend on the active scope. After a tab switch we have to
        rebuild the column structure of the table BEFORE reloading the
        rows — otherwise the table renders the new scope's data
        against the previous scope's headers and any user-renamed
        labels stay frozen until the next manual refresh.
        """
        try:
            self._apply_workspace_tab_styles()
            self._clear_search()  # filters are scope-local — drop them
            # Rebuild table headers from the new scope's column_meta.
            try:
                self._table_card.reload_columns()
            except Exception as exc:
                logger.error(
                    '_on_active_scope_changed: reload_columns failed: %s',
                    exc, exc_info=True,
                )
            self.reload_table()
        except Exception as exc:
            logger.error('_on_active_scope_changed failed: %s', exc)

    # ══════════════════════════════════════════════════════════════════
    #  Data loading & refresh
    # ══════════════════════════════════════════════════════════════════

    def reload_table(self, data=None, *, _from_user_action: bool = False) -> None:
        """Fetch all cases from DB and refresh the table + stats."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            # v16: scope=None → fetches only the rows belonging to the
            # currently active workspace (trademarks / law). The notification
            # scheduler is the only caller that uses scope='*' to see both.
            all_cases = cases_db.get_all_with_status(scope=None)
            filters = self._build_filters()
            if filters:
                cases = cases_db.get_filtered(filters, scope=None)
            else:
                cases = all_cases
            self._all_cases = all_cases
            # Apply active sidebar filter if any
            filtered = self._apply_sidebar_filter(cases)
            self._update_stats(filtered, global_cases=all_cases)
            self._table_card.set_cases(filtered)
            self._refresh_alerts_badge()

            # Update filter indicator for advanced filters (when no sidebar filter active)
            if not self._active_filter and self._has_advanced_filters():
                self._filter_indicator.setText("Filters active")
                self._filter_indicator.show()
            elif not self._active_filter:
                self._filter_indicator.hide()

            if _from_user_action:
                # CF-006: Warn about invalid dates on user-initiated actions
                invalid_cases = [c for c in cases if c.get('deadline_invalid')]
                if invalid_cases:
                    QMessageBox.warning(
                        self._root, 'Invalid Dates Detected',
                        f'{len(invalid_cases)} case(s) have invalid expiration dates.\n'
                        'Please review and correct them.')
                # CF-007: Empty state widget in table already handles no-results feedback

            # D-Pressure-3 fix (2026-04-20): clear the once-per-session
            # error-dialog latch on a successful reload. Without this
            # reset, an outage→recovery→outage cycle silently suppresses
            # the second outage's dialog, leaving the user unaware that
            # data is no longer current. Placed at the END of the success
            # path so a reload that begins to render data but raises
            # midway (very rare — most failures occur in the RPC call at
            # the top of this try block) cannot falsely clear the latch:
            # the except handler below would re-set it.
            self._data_load_error_shown = False
        except Exception as exc:
            # Bug-fix: ``logger.error`` previously hid the traceback so a
            # silent RPC failure manifested as "Showing 0 of 0 cases" on
            # the client with no diagnosable signal. ``logger.exception``
            # emits the full traceback to app.log, AND we surface a
            # blocking dialog (on the FIRST failure of the session only —
            # subsequent failures use a toast so we don't spam) so the
            # user immediately knows data did NOT load instead of
            # silently assuming the server has no records.
            logger.exception('reload_table FAILED: %s', exc)
            QApplication.restoreOverrideCursor()
            exc_type = type(exc).__name__
            if not getattr(self, '_data_load_error_shown', False):
                self._data_load_error_shown = True
                from utils.helpers import BASE_DIR
                log_path = BASE_DIR / 'logs' / 'app.log'
                try:
                    QMessageBox.critical(
                        self._root, 'Could not load cases',
                        f'The application failed to load cases from the '
                        f'database/server:\n\n'
                        f'<b>{exc_type}</b>: {exc}\n\n'
                        f'Full traceback written to:\n<code>{log_path}</code>\n\n'
                        f'This usually means:\n'
                        f' • Wrong server host/port/token in app_config.json\n'
                        f' • Server PC is offline or firewall blocks port 8765\n'
                        f' • Active workspace scope has no cases\n\n'
                        f'Send the log file to support if you need help.'
                    )
                except Exception:
                    pass
            else:
                try:
                    self._show_toast(f'Load failed ({exc_type}): {exc}')
                except Exception:
                    pass
            return
        finally:
            QApplication.restoreOverrideCursor()

    def _refresh_alerts_badge(self) -> None:
        """Update the alerts button badge with today's notification count."""
        try:
            count = len(self._get_todays_alert_candidates())
            self._alerts_btn.set_count(count)
        except Exception:
            self._alerts_btn.set_count(0)

    def _build_filters(self) -> dict:
        """Build the filter dict consumed by ``cases_db.get_filtered``.

        Smart-filter revision (DONIG.md §4.1): the old single-column
        ``search_country`` / ``status_name`` / ``exp_date_from`` / ``exp_date_to``
        keys were removed. Per-column filters now live under ``column_values``
        (text columns, one list per column) and ``column_date_ranges`` (date
        columns, one tuple per column). The top-bar ``search`` key remains
        for cross-column free-text FTS — it's a different concept, not a
        duplicate.
        """
        filters: dict = {}

        search = self._search_input.text().strip()
        if search:
            filters['search'] = search

        if self._column_filters:
            # Skip empty selections (user unchecked everything then clicked
            # apply) so the filter acts as a no-op rather than "match nothing".
            _cv = {c: list(v) for c, v in self._column_filters.items() if v}
            if _cv:
                filters['column_values'] = _cv

        if self._column_date_ranges:
            _cdr = {}
            for c, rng in self._column_date_ranges.items():
                if not rng:
                    continue
                _from, _to, _blank = (list(rng) + [None, None, False])[:3]
                # Skip a fully-empty tuple — nothing to filter on.
                if not _from and not _to and not _blank:
                    continue
                # Auto-swap inverted ranges (same defensive touch the old
                # top-bar date-range code had).
                if _from and _to and _from > _to:
                    _from, _to = _to, _from
                _cdr[c] = (_from, _to, bool(_blank))
            if _cdr:
                filters['column_date_ranges'] = _cdr

        return filters

    def reload_colors(self, data=None) -> None:
        """Refresh display after color settings change."""
        from utils import colors
        # Update stat card colors from user settings
        color_map = {
            "expired": colors.get_row_color(DeadlineStatus.EXPIRED),
            "danger":  colors.get_row_color(DeadlineStatus.DANGER),
            "warning": colors.get_row_color(DeadlineStatus.WARNING),
            "safe":    colors.get_row_color(DeadlineStatus.SAFE),
        }
        for key, clr in color_map.items():
            if key in self._stat_cards:
                self._stat_cards[key].set_colors(clr, clr)
        # Invalidate the table row tint cache so rows pick up new colors
        from ui.redesign import table_widget
        table_widget.invalidate_row_tint_cache()
        self._schedule_reload()  # CF-05: debounced

    def _update_stats(self, cases: list[dict], *, global_cases: list[dict] | None = None) -> None:
        """Compute stats from the currently displayed dataset (matches the table)."""
        total = len(cases)
        expired = sum(1 for c in cases if c.get("deadline_status") == DeadlineStatus.EXPIRED)
        danger = sum(1 for c in cases if c.get("deadline_status") == DeadlineStatus.DANGER)
        warning = sum(1 for c in cases if c.get("deadline_status") == DeadlineStatus.WARNING)
        safe = sum(1 for c in cases if c.get("deadline_status") == DeadlineStatus.SAFE)
        na = sum(1 for c in cases if c.get("deadline_status") == DeadlineStatus.NA)

        self._stat_cards["total"].set_value(total)
        self._stat_cards["expired"].set_value(expired)
        self._stat_cards["danger"].set_value(danger)
        self._stat_cards["warning"].set_value(warning)
        self._stat_cards["safe"].set_value(safe)
        self._stat_cards["na"].set_value(na)

        # Sidebar badge always reflects the GLOBAL dataset (ignoring all filters).
        # Use the pre-fetched global_cases to avoid a second DB query.
        try:
            if global_cases is None:
                global_cases = self._all_cases
            all_expired = sum(1 for c in global_cases if c.get("deadline_status") == DeadlineStatus.EXPIRED)
            all_danger = sum(1 for c in global_cases if c.get("deadline_status") == DeadlineStatus.DANGER)
            all_warning = sum(1 for c in global_cases if c.get("deadline_status") == DeadlineStatus.WARNING)
            self._sidebar.set_expiring_badge(all_danger + all_warning)
            self._sidebar.set_critical_badge(all_expired + all_danger)
        except Exception as exc:
            logger.debug('Sidebar badge update failed: %s', exc)

    def _apply_sidebar_filter(self, cases: list[dict]) -> list[dict]:
        """Apply sidebar view filter to cases list."""
        f = self._active_filter
        if f is None or f == "All Cases":
            return cases
        # Individual stat-card filters
        if f == "Expired Only":
            return [c for c in cases if c.get("deadline_status") == DeadlineStatus.EXPIRED]
        if f == "Danger Only":
            return [c for c in cases if c.get("deadline_status") == DeadlineStatus.DANGER]
        if f == "Warning Only":
            return [c for c in cases if c.get("deadline_status") == DeadlineStatus.WARNING]
        if f == "Safe Only":
            return [c for c in cases if c.get("deadline_status") == DeadlineStatus.SAFE]
        if f == "N/A Only":
            return [c for c in cases if c.get("deadline_status") == DeadlineStatus.NA]
        # Sidebar drawer filters (kept for backward compatibility)
        if f == "Expiring Soon":
            return [c for c in cases if c.get("deadline_status") in (
                DeadlineStatus.DANGER, DeadlineStatus.WARNING
            )]
        if f == "Critical":
            return [c for c in cases if c.get("deadline_status") in (
                DeadlineStatus.EXPIRED, DeadlineStatus.DANGER
            )]
        if f == "Safe":
            return [c for c in cases if c.get("deadline_status") in (
                DeadlineStatus.SAFE, DeadlineStatus.NA
            )]
        return cases

    def _schedule_reload(self, _data=None) -> None:
        """Debounced reload (50ms)."""
        if not self._reload_pending:
            self._reload_pending = True
            QTimer.singleShot(50, self._do_reload)

    def _do_reload(self) -> None:
        self._reload_pending = False
        self.reload_table()

    # ══════════════════════════════════════════════════════════════════
    #  Search
    # ══════════════════════════════════════════════════════════════════

    def _on_search_changed(self, text: str) -> None:
        """Live search — uses DB-backed filter when column funnels are active."""
        if self._has_advanced_filters():
            # Debounced DB reload so the column filters stay applied with
            # the new search term.
            self._schedule_reload()
        else:
            # Client-side filter for fast response when only free-text is
            # active (no column funnels).
            self._table_card.filter_by_text(text)

    def _has_advanced_filters(self) -> bool:
        """True if any per-column filter is currently active.

        The top-bar free-text search is NOT counted here — it's a separate
        concept and ``_on_search_changed`` inspects it directly.
        """
        return bool(
            any(v for v in self._column_filters.values())
            or any(r for r in self._column_date_ranges.values())
        )

    def _on_escape(self) -> None:
        """Context-aware Escape: close sidebar → clear focused field → clear all."""
        # 1. If sidebar is open, close it
        if self._sidebar.is_open:
            self._sidebar.close_drawer()
            return
        # 2. If the search field has focus + content, clear only that.
        if self._search_input.hasFocus() and self._search_input.text().strip():
            self._search_input.clear()
            return
        # 3. Fallback: clear everything (text + column funnels + sidebar view).
        self._clear_search()

    def _clear_search(self) -> None:
        """Reset every filter surface: text search, column funnels, date
        ranges, and the sidebar view filter.
        """
        self._search_input.clear()
        self._column_filters.clear()
        self._column_date_ranges.clear()
        # Drop funnel active-state on every column so the glyphs revert.
        try:
            self._table_card.set_active_filter_columns(set())
        except Exception:
            pass
        # Also clear sidebar filter and sync highlight
        if self._active_filter and self._active_filter != "All Cases":
            self._active_filter = None
        self._filter_indicator.hide()
        self._sidebar.reset_active()
        self._schedule_reload()  # CF-05: debounced

    # ── Smart filter (DONIG.md §4.2) ─────────────────────────────────
    def _on_column_filter_clicked(self, column_name: str) -> None:
        """Funnel clicked on a column header → open the FilterPopup.

        The popup is created on demand and anchored just below the funnel
        glyph. Its values provider runs against the current filter state
        (minus this column) so cascading narrows the pickable values to
        only those that coexist with the active filters.
        """
        # Resolve display name from the table's live column list so the
        # popup title matches what the user sees in the header.
        display_name = column_name
        try:
            for col in getattr(self._table_card, '_dynamic_columns', []):
                if col.get('column_name') == column_name:
                    display_name = col.get('display_name', column_name)
                    break
        except Exception:
            pass
        # Date columns use the From/To picker popup variant.
        mode = 'date' if self._table_card.is_date_column(column_name) else 'text'
        # Pre-fill initial selection from current state.
        if mode == 'date':
            initial = self._column_date_ranges.get(column_name)
        else:
            initial = list(self._column_filters.get(column_name, []))

        # Cascading value provider: every ``other_filter`` applied EXCEPT
        # this column's own selection (§4.3 — self-filter would make
        # unticked values vanish). Free-text search is included so the
        # popup's distincts match the table's universe.
        def _provider():
            other_filters: dict = {}
            search = self._search_input.text().strip()
            if search:
                other_filters['search'] = search
            if self._column_filters:
                _cv = {c: list(v) for c, v in self._column_filters.items()
                       if c != column_name and v}
                if _cv:
                    other_filters['column_values'] = _cv
            if self._column_date_ranges:
                _cdr = {c: r for c, r in self._column_date_ranges.items()
                        if c != column_name and r}
                if _cdr:
                    other_filters['column_date_ranges'] = _cdr
            try:
                return cases_db.get_distinct_column_values(
                    column_name, other_filters=other_filters,
                )
            except Exception as exc:
                logger.warning(
                    'FilterPopup: distinct query failed for %s: %s',
                    column_name, exc,
                )
                return []

        # Destroy any prior popup so only one is visible at a time.
        try:
            if self._active_filter_popup is not None:
                self._active_filter_popup.close()
        except Exception:
            pass

        # UI-PARENT FIX: ``MainWindow`` is a plain wrapper (not a QWidget);
        # the real QMainWindow is ``self._root``. Passing ``self`` to any
        # Qt parent= parameter raises TypeError on construction.
        from ui.redesign.filter_popup import FilterPopup
        popup = FilterPopup(
            column_name=column_name,
            display_name=str(display_name),
            column_type=mode,
            values_provider=_provider,
            initial_selection=initial,
            parent=self._root,
        )
        popup.applied.connect(
            lambda payload, cn=column_name, m=mode: self._on_filter_applied(cn, m, payload)
        )
        popup.cleared.connect(
            lambda cn=column_name: self._on_filter_cleared(cn)
        )
        self._active_filter_popup = popup

        anchor = self._table_card.funnel_anchor(column_name)
        if anchor is not None:
            # Position popup so its top-right aligns just under the funnel.
            popup.adjustSize()
            x = anchor.x() - popup.width()
            y = anchor.y() + 4
            # Keep inside the visible screen bounds — screen() lives on
            # the QMainWindow, not the wrapper.
            try:
                screen = self._root.screen()
            except Exception:
                screen = None
            if screen is not None:
                geo = screen.availableGeometry()
                x = max(geo.left(), min(x, geo.right() - popup.width()))
                y = max(geo.top(), min(y, geo.bottom() - popup.height()))
            popup.move(x, y)
        popup.show()

    def _on_filter_applied(self, column_name: str, mode: str, payload) -> None:
        """Persist the popup's Apply result into filter state + reload."""
        if mode == 'date':
            _from, _to, _blank = (list(payload) + [None, None, False])[:3]
            if not _from and not _to and not _blank:
                # Empty → drop the entry (acts like Clear).
                self._column_date_ranges.pop(column_name, None)
            else:
                self._column_date_ranges[column_name] = (_from, _to, bool(_blank))
        else:
            if not payload:
                self._column_filters.pop(column_name, None)
            else:
                self._column_filters[column_name] = list(payload)
        self._refresh_filter_chrome()
        self._schedule_reload()

    def _on_filter_cleared(self, column_name: str) -> None:
        """Drop this column's filter entirely (both text + date maps)."""
        self._column_filters.pop(column_name, None)
        self._column_date_ranges.pop(column_name, None)
        self._refresh_filter_chrome()
        self._schedule_reload()

    def _refresh_filter_chrome(self) -> None:
        """Sync the filter indicator badge + funnel active-state glyphs
        with the current ``_column_filters`` / ``_column_date_ranges``.
        """
        active_cols = {c for c, v in self._column_filters.items() if v} | {
            c for c, r in self._column_date_ranges.items() if r
        }
        try:
            self._table_card.set_active_filter_columns(active_cols)
        except Exception:
            pass
        count = len(active_cols)
        if count:
            label = "1 filter" if count == 1 else f"{count} filters"
            self._filter_indicator.setText(label)
            self._filter_indicator.show()
        elif not self._active_filter:
            # Keep the badge visible if a sidebar view is active but drop
            # our per-column count — the sidebar view sets its own text.
            self._filter_indicator.hide()

    # ══════════════════════════════════════════════════════════════════
    #  Sidebar
    # ══════════════════════════════════════════════════════════════════

    def _toggle_sidebar(self) -> None:
        self._sidebar.toggle()

    def _on_nav_click(self, label: str) -> None:
        """Handle sidebar navigation item clicks."""
        # Window-opening actions
        nav_actions = {
            "Settings":        self._on_open_settings,
            "History":         self._on_open_full_history,
            "Import":          self._on_open_import,
            "Export":          self._on_export,
            "Status Types":   self._on_open_status_manager,
        }
        action = nav_actions.get(label)
        if action:
            action()
            return

        # Filter view actions
        filter_views = {
            "All Cases", "Expiring Soon", "Critical", "Safe",
            "Expired Only", "Danger Only", "Warning Only", "Safe Only", "N/A Only",
        }
        if label in filter_views:
            self._active_filter = label if label != "All Cases" else None
            # Update filter indicator
            if self._active_filter:
                self._filter_indicator.setText(f"View: {self._active_filter}")
                self._filter_indicator.show()
            else:
                self._filter_indicator.hide()
            # Clear all search/filter fields for a clean view switch —
            # includes the per-column funnel state (DONIG.md §4.2).
            self._search_input.clear()
            self._column_filters.clear()
            self._column_date_ranges.clear()
            try:
                self._table_card.set_active_filter_columns(set())
            except Exception:
                pass
            self._schedule_reload()  # CF-05: debounced

    def _on_resize(self) -> None:
        self._sidebar.update_geometry()
        # Reposition toast if visible
        if self._toast.isVisible():
            parent = self._toast.parentWidget()
            if parent:
                x = parent.width() - self._toast.width() - 20
                y = parent.height() - self._toast.height() - 20
                self._toast.move(max(x, 10), max(y, 10))

    # ══════════════════════════════════════════════════════════════════
    #  Toast notifications
    # ══════════════════════════════════════════════════════════════════

    def _show_toast(self, message: str) -> None:
        self._toast.show_message(message)

    # ══════════════════════════════════════════════════════════════════
    #  Font size persistence
    # ══════════════════════════════════════════════════════════════════

    def _load_font_size(self) -> None:
        """Load saved font size from settings."""
        try:
            from modules import settings_db
            val = settings_db.get(UIKeys.FONT_SIZE)
            if val:
                self._table_card.set_font_size(int(val))
        except Exception as exc:
            logger.warning('Failed to load saved font size: %s', exc)

    def _on_font_size_changed(self, size: int) -> None:
        """Save font size when user changes it."""
        try:
            from modules import settings_db
            settings_db.upsert(UIKeys.FONT_SIZE, str(size))
        except Exception as exc:
            logger.warning('Failed to save font size: %s', exc)

    # ══════════════════════════════════════════════════════════════════
    #  Page size persistence
    # ══════════════════════════════════════════════════════════════════

    def _load_page_size(self) -> None:
        """Load saved page size from settings."""
        try:
            from modules import settings_db
            val = settings_db.get(UIKeys.PAGE_SIZE)
            if val:
                self._table_card.set_page_size(int(val))
        except Exception as exc:
            logger.warning('Failed to load saved page size: %s', exc)

    def _on_page_size_changed(self, size: int) -> None:
        """Save page size when user changes it."""
        try:
            from modules import settings_db
            settings_db.upsert(UIKeys.PAGE_SIZE, str(size))
        except Exception as exc:
            logger.warning('Failed to save page size: %s', exc)

    # ══════════════════════════════════════════════════════════════════
    #  Window helpers
    # ══════════════════════════════════════════════════════════════════

    @staticmethod
    def _bring_to_front(win: QWidget) -> None:
        win.show()
        win.raise_()
        win.activateWindow()

    def _is_window_alive(self, win) -> bool:
        if win is None:
            return False
        try:
            return win.isVisible()
        except RuntimeError:
            return False

    # ── ME-1 / ME-2 — child window lifecycle helpers ────────────────────
    #
    # MainWindow caches references to its singleton child dialogs (Add
    # Case, Settings, Import, etc.) so a second click brings the
    # existing dialog forward instead of opening a duplicate. When the
    # dialog finally closes, ``QDialog.destroyed`` fires and the cached
    # reference must be cleared so the next click opens a fresh
    # instance. The historical pattern was::
    #
    #     win.destroyed.connect(
    #         lambda: setattr(self, '_add_case_window', None))
    #
    # which (a) duplicates the same boilerplate at every call site and
    # (b) wraps a raw ``setattr`` call with no protection against the
    # rare race where ``self`` itself has been torn down before Qt
    # delivers the queued slot. The helpers below centralize that
    # cleanup and add a defensive ``RuntimeError`` guard.

    def _clear_window_ref(self, *_args, attr_name: str) -> None:
        """Null out a cached child-window attribute on this MainWindow.

        Designed to be wired via ``destroyed.connect`` using a lambda
        that supplies the attribute name as a keyword argument::

            win.destroyed.connect(
                lambda *_: self._clear_window_ref(attr_name='_add_case_window'))

        ``*_args`` swallows the ``QObject`` argument that Qt passes to
        the slot so callers do not have to remember to declare it.
        """
        try:
            setattr(self, attr_name, None)
        except RuntimeError:
            # MainWindow was torn down before the slot fired — nothing
            # to clear, and we must not let the exception escape into
            # Qt's signal dispatcher.
            pass

    def _clear_window_dict_entry(self, *_args, dict_attr: str, key) -> None:
        """Pop ``key`` from a cached ``{case_id: window}`` dict on self.

        Companion to ``_clear_window_ref`` for the per-case window
        registries (edit forms, detail views, history views).
        """
        try:
            mapping = getattr(self, dict_attr, None)
            if mapping is not None:
                mapping.pop(key, None)
        except RuntimeError:
            pass

    # ══════════════════════════════════════════════════════════════════
    #  Open windows — Add / Edit / Delete
    # ══════════════════════════════════════════════════════════════════

    def _on_add_case(self) -> None:
        if self._is_window_alive(self._add_case_window):
            self._bring_to_front(self._add_case_window)
            return
        from ui.redesign.record_form import RecordForm
        win = RecordForm()
        self._add_case_window = win
        win.destroyed.connect(
            lambda *_: self._clear_window_ref(attr_name='_add_case_window'))
        self._bring_to_front(win)

    def _on_edit_by_id(self, case_id: int) -> None:
        """Edit a case by its ID — fetches latest data from DB."""
        existing = self._open_edit_forms.get(case_id)
        if existing is not None:
            try:
                if existing.isVisible():
                    existing.raise_()
                    existing.activateWindow()
                    return
            except RuntimeError:
                pass

        # R8-4: show a wait cursor while the RPC fetches the case payload
        # so the user gets immediate feedback that the click was registered.
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import Qt as _Qt
        QApplication.setOverrideCursor(_Qt.CursorShape.WaitCursor)
        try:
            case = cases_db.get_case_by_id(case_id)
        finally:
            QApplication.restoreOverrideCursor()
        if not case:
            QMessageBox.warning(self._root, 'Edit', f'Case #{case_id} not found.')
            return

        from ui.redesign.record_form import RecordForm
        form = RecordForm(case=case)
        self._open_edit_forms[case_id] = form
        form.destroyed.connect(
            lambda *_, cid=case_id: self._clear_window_dict_entry(
                dict_attr='_open_edit_forms', key=cid))
        self._bring_to_front(form)

    def _on_delete_by_id(self, case_id: int) -> None:
        """Delete a case by its ID."""
        case = cases_db.get_case_by_id(case_id)
        if not case:
            QMessageBox.warning(self._root, 'Delete', f'Case #{case_id} not found.')
            return
        from ui.common_actions import confirm_and_delete
        confirm_and_delete(case, self._root)

    # ══════════════════════════════════════════════════════════════════
    #  Inline editing (double-click on table cells)
    # ══════════════════════════════════════════════════════════════════

    def _on_inline_edit(self, case_id: int, column_name: str, current_value: object) -> None:
        """Handle inline edit request from double-clicking a table cell."""
        # Non-editable computed columns — open full form instead
        non_editable = {'id', 'days_remaining', 'deadline_status', 'status_name', 'version',
                        'notified_today', 'last_notified', 'created_at', 'exp_date_is_na',
                        'exp_date_invalid', 'status_color', 'is_monitored', 'logo'}
        if column_name in non_editable:
            self._on_edit_by_id(case_id)
            return

        # Status column — use combo box
        if column_name == 'status_id':
            self._on_inline_edit_status(case_id)
            return

        # Regular text/date column — use input dialog
        case = cases_db.get_case_by_id(case_id)
        if not case:
            return

        # Look up user-friendly display name for the column
        display_label = column_name
        try:
            from modules import column_meta_db
            for col in column_meta_db.get_all():
                if col['column_name'] == column_name:
                    display_label = col.get('display_name', column_name)
                    break
        except Exception:
            pass

        display_val = str(current_value) if current_value else ""
        # Custom resizable dialog with a QTextEdit so the user can see and
        # edit long values across multiple lines and resize the box freely
        # in BOTH directions (QInputDialog only supports single-line).
        from PyQt6.QtWidgets import (
            QDialog, QVBoxLayout, QLabel, QTextEdit, QDialogButtonBox,
        )
        dlg = QDialog(self._root)
        dlg.setWindowTitle(f'Edit {display_label}')
        dlg.setSizeGripEnabled(True)
        dlg.resize(640, 360)
        dlg.setMinimumSize(360, 200)
        _vbox = QVBoxLayout(dlg)
        _vbox.addWidget(QLabel(f'{display_label}:'))
        _editor = QTextEdit(dlg)
        _editor.setPlainText(display_val)
        _editor.setAcceptRichText(False)
        _editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        _vbox.addWidget(_editor, 1)
        _buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=dlg,
        )
        _buttons.accepted.connect(dlg.accept)
        _buttons.rejected.connect(dlg.reject)
        _vbox.addWidget(_buttons)
        # Pre-select all so typing replaces immediately, mirroring the old
        # QInputDialog behaviour.
        _editor.selectAll()
        _editor.setFocus()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_val = _editor.toPlainText()
        if new_val == display_val:
            return

        # PU-1: STRICT date validation for inline edits.
        #
        # The previous implementation called ``to_date(new_val)`` and only
        # rejected when the result was ``None``. But ``to_date`` raises
        # ``ImportValidationError`` on unparseable input — it never returns
        # ``None`` for invalid strings (only for empty / N/A markers). The
        # surrounding ``except Exception: pass`` swallowed that exception
        # and the unparseable string was forwarded to ``cases_db.update_case``,
        # where ``normalize_deadline_field`` (best-effort) stored it
        # verbatim. The case then classified as ``N/A`` forever and never
        # triggered an alert. ``record_form`` already protects its save
        # path via ``validate_deadline_value`` (CR-1); inline edit needs
        # the same guard.
        try:
            col_meta = column_meta_db.get_all()
            col_type = next(
                (c.get('column_type') for c in col_meta
                 if c['column_name'] == column_name),
                None,
            )
        except Exception:
            logger.debug('Inline edit: column_meta lookup failed', exc_info=True)
            col_type = None

        if col_type == 'date' and new_val.strip():
            from utils.date_utils import validate_deadline_value
            try:
                parsed = validate_deadline_value(new_val)
            except ImportValidationError as exc:
                QMessageBox.warning(
                    self._root, 'Invalid Date',
                    f'"{new_val}" could not be parsed as a date:\n{exc}\n\n'
                    f'Please enter a date like 2026-03-15. To clear this '
                    f'deadline, open the full Edit form and use '
                    f'"No Exp. Date (N/A)".',
                )
                return
            if parsed is not None:
                # Pre-normalize to ISO so cases_db sees a clean value and
                # the SQL fast path applies.
                new_val = parsed.isoformat()

        # Build the update payload. When the user inline-edits the
        # PRIMARY DEADLINE column to a non-empty value, ALSO clear the
        # ``exp_date_is_na`` flag in the same atomic update. Without
        # this, a case that was previously marked N/A would end up in
        # an inconsistent state — the deadline column would carry the
        # newly typed date, but ``_build_enriched_cases`` would still
        # see ``exp_date_is_na = 1`` and short-circuit
        # ``days_remaining`` to ``None``, so the row would display the
        # date with no countdown and never trigger an alert. The full
        # edit form already enforces the inverse invariant; this
        # mirrors it for inline edit.
        payload: dict = {column_name: new_val}
        try:
            from modules import column_meta_db as _cm
            essential_deadline_col = _cm.get_essential_mapping().get('deadline')
        except Exception:
            essential_deadline_col = None
        if (column_name == essential_deadline_col
                and new_val and new_val.strip()
                and case.get('exp_date_is_na')):
            payload['exp_date_is_na'] = 0

        # PU-4: Catch DatabaseError separately so the user sees a precise
        # message; everything else is logged with a traceback and shown as
        # a generic error so we never leak raw exception text to the UI.
        try:
            cases_db.update_case(case_id, payload, case['version'])
            history_db.log(case_id, column_name, display_val, new_val, ChangeType.UPDATE)
            event_bus.publish(Events.CASE_UPDATED)
        except DatabaseError as exc:
            logger.error('Inline edit failed for case #%d: %s', case_id, exc)
            QMessageBox.warning(
                self._root, 'Edit Failed',
                f'Could not save your change to "{display_label}":\n{exc}\n\n'
                f'The case may have been modified or deleted by another '
                f'window. Please refresh and try again.',
            )
        except Exception:
            logger.exception('Inline edit failed for case #%d', case_id)
            QMessageBox.critical(
                self._root, 'Edit Failed',
                'An unexpected error prevented the change. '
                'See the application log for details.',
            )

    def _on_inline_edit_status(self, case_id: int) -> None:
        """Inline edit for status column using combo box dialog."""
        from modules import status_db as _status_db
        statuses = _status_db.get_all()
        if not statuses:
            return

        case = cases_db.get_case_by_id(case_id)
        if not case:
            return

        names = [s['name'] for s in statuses]
        current_idx = 0
        for i, s in enumerate(statuses):
            if s['id'] == case.get('status_id'):
                current_idx = i
                break

        chosen, ok = QInputDialog.getItem(
            self._root, 'Change Status', 'Select status:',
            names, current_idx, False,
        )
        if not ok:
            return

        matched = next((s for s in statuses if s['name'] == chosen), None)
        if not matched:
            return

        try:
            cases_db.update_case(case_id, {'status_id': matched['id']}, case['version'])
            history_db.log(case_id, 'status_id', None, chosen, ChangeType.UPDATE)
            event_bus.publish(Events.CASE_UPDATED)
        except Exception as exc:
            logger.error('Inline status edit failed: %s', exc)
            QMessageBox.critical(self._root, 'Edit Failed', str(exc))

    # ══════════════════════════════════════════════════════════════════
    #  Context menu (right-click on table rows)
    # ══════════════════════════════════════════════════════════════════

    def _on_row_context_menu(self, case_id: int, global_pos: object) -> None:
        """Show context menu for a table row."""
        case = cases_db.get_case_by_id(case_id)
        if not case:
            return

        menu = QMenu(self._root)
        menu.setStyleSheet(CONTEXT_MENU_QSS)

        menu.addAction('✏  Edit', lambda: self._on_edit_by_id(case_id))
        menu.addAction('🗑  Delete', lambda: self._on_delete_by_id(case_id))
        menu.addSeparator()
        menu.addAction('🔍  View Details', lambda: self._on_view_details(case_id, case))
        menu.addAction('📜  View History', lambda: self._on_show_case_history(case_id, case))
        menu.addSeparator()
        menu.addAction('📎  Attach Files', lambda: self._on_attach_files(case_id, case))
        menu.addAction('🖼  Set Logo', lambda: self._on_set_logo(case_id))
        menu.addAction('📂  Open Folder', lambda: self._on_open_folder(case_id))

        menu.exec(global_pos)

        # F-021: restore normal hover state on the row after the menu closes
        self._clear_row_context_highlight(case_id)

    def _clear_row_context_highlight(self, case_id: int) -> None:
        """Find the table row for *case_id* and clear its context-menu highlight."""
        try:
            layout = self._table_card._rows_layout
            for i in range(layout.count()):
                item = layout.itemAt(i)
                if item and item.widget():
                    row = item.widget()
                    if hasattr(row, 'clear_context_menu_active') and getattr(row, '_case_id', None) == case_id:
                        row.clear_context_menu_active()
                        break
        except Exception:
            pass

    def _on_view_details(self, case_id: int, case: dict) -> None:
        existing = self._case_details_windows.get(case_id)
        # F-016 audit fix: wrap alive check + usage in try/except to handle
        # the TOCTOU window where Qt destroys the widget between the check
        # and the raise_() call inside _bring_to_front.
        try:
            if self._is_window_alive(existing):
                self._bring_to_front(existing)
                return
        except RuntimeError:
            pass  # window destroyed between check and use — fall through
        from ui.redesign.detail_window import DetailWindow
        win = DetailWindow(candidates=[case])
        self._case_details_windows[case_id] = win
        win.destroyed.connect(
            lambda *_, cid=case_id: self._clear_window_dict_entry(
                dict_attr='_case_details_windows', key=cid))
        self._bring_to_front(win)

    def _on_show_case_history(self, case_id: int, case: dict) -> None:
        existing = self._case_history_windows.get(case_id)
        try:
            if self._is_window_alive(existing):
                self._bring_to_front(existing)
                return
        except RuntimeError:
            pass
        from ui.history_window import HistoryWindow
        # F-008: resolve the trademark column from the row's own scope so
        # the history dialog title shows the recognisable name even when
        # the workspace renamed the trademark column.
        try:
            from modules import column_meta_db
            _tm_col = column_meta_db.get_column_for_role_safe(
                'trademark_name', scope=case.get('scope'),
            )
        except Exception:
            _tm_col = 'mark_text'
        _case_name = case.get(_tm_col) or case.get('mark_text') or ''
        win = HistoryWindow(
            mode='case',
            case_id=case_id,
            case_name=_case_name,
        )
        self._case_history_windows[case_id] = win
        win.destroyed.connect(
            lambda *_, cid=case_id: self._clear_window_dict_entry(
                dict_attr='_case_history_windows', key=cid))
        self._bring_to_front(win)

    def _on_attach_files(self, case_id: int, case: dict) -> None:
        # F-008: resolve trademark column from the row's own scope so the
        # file picker title is recognisable even when the workspace
        # renamed the trademark column.
        try:
            from modules import column_meta_db
            _tm_col = column_meta_db.get_column_for_role_safe(
                'trademark_name', scope=case.get('scope'),
            )
        except Exception:
            _tm_col = 'mark_text'
        _tm_name = case.get(_tm_col) or case.get('mark_text') or f"#{case_id}"
        file_paths, _ = QFileDialog.getOpenFileNames(
            self._root,
            f'Attach files to "{_tm_name}"',
            '',
            self._FILE_TYPES,
        )
        if not file_paths:
            return
        success, errors = file_manager.copy_files(case_id, file_paths)
        if errors:
            QMessageBox.warning(
                self._root, 'Attach Files',
                f'Copied {success} file(s).\n\nFailed:\n' + '\n'.join(errors),
            )
        elif success > 0:
            self._show_toast(f'{success} file(s) attached successfully')

    def _on_set_logo(self, case_id: int) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self._root, 'Select Logo Image', '', self._IMAGE_TYPES,
        )
        if not file_path:
            return
        filename = file_manager.copy_logo(case_id, file_path)
        if filename:
            try:
                case = cases_db.get_case_by_id(case_id)
                if case:
                    cases_db.update_case(case_id, {'logo': filename}, case['version'])
            except Exception as exc:
                logger.error('Failed to save logo in DB for case #%d: %s', case_id, exc)
            self._show_toast('Logo set successfully')
        else:
            QMessageBox.critical(self._root, 'Logo', 'Failed to copy the logo image.')

    def _on_open_folder(self, case_id: int) -> None:
        if not file_manager.open_case_folder(case_id):
            QMessageBox.critical(
                self._root, 'Open Folder', 'Could not open the case folder.',
            )

    # ══════════════════════════════════════════════════════════════════
    #  Column header context menu (right-click)
    # ══════════════════════════════════════════════════════════════════

    def _on_header_context_menu(self, global_pos: object) -> None:
        """Show context menu for column headers: visibility, add, rename, delete."""
        from modules import column_meta_db

        all_cols = column_meta_db.get_all()
        if not all_cols:
            return

        menu = QMenu(self._root)
        menu.setStyleSheet(CONTEXT_MENU_QSS)

        # ── Show/Hide Columns submenu ──────────────────────────────────
        vis_menu = menu.addMenu('Show/Hide Columns')
        visible_count = sum(1 for c in all_cols if c.get('is_visible', True))

        for col in all_cols:
            col_name = col['column_name']
            display = col.get('display_name', col_name)
            is_visible = col.get('is_visible', True)
            action = vis_menu.addAction(display)
            action.setCheckable(True)
            action.setChecked(bool(is_visible))
            # Prevent hiding the last visible column
            if is_visible and visible_count <= 1:
                action.setEnabled(False)
            action.triggered.connect(
                lambda checked, cn=col_name: self._toggle_column_visibility(cn, checked)
            )

        menu.addSeparator()

        # ── Add Column ─────────────────────────────────────────────────
        menu.addAction('+ Add Column', self._on_add_column)

        # ── Rename / Delete (only for non-essential, user-editable) ────
        rename_menu = menu.addMenu('Rename Column')
        delete_menu = menu.addMenu('Delete Column')

        _non_editable = frozenset({'id', 'days_remaining', 'status_name'})
        has_renamable = False
        has_deletable = False

        for col in all_cols:
            col_name = col['column_name']
            display = col.get('display_name', col_name)
            role = col.get('essential_role')

            if col_name not in _non_editable:
                rename_menu.addAction(
                    display,
                    lambda cn=col_name, dn=display: self._on_rename_column(cn, dn),
                )
                has_renamable = True

            if not role:
                delete_menu.addAction(
                    display,
                    lambda cn=col_name, dn=display: self._on_delete_column(cn, dn),
                )
                has_deletable = True

        if not has_renamable:
            rename_menu.setEnabled(False)
        if not has_deletable:
            delete_menu.setEnabled(False)

        menu.exec(global_pos)

    def _toggle_column_visibility(self, column_name: str, visible: bool) -> None:
        """Toggle column visibility and refresh the table."""
        try:
            from modules import column_meta_db
            column_meta_db.set_visibility(column_name, visible)
            event_bus.publish(Events.COLUMNS_CHANGED)
        except Exception as exc:
            logger.error('Toggle visibility failed for %s: %s', column_name, exc)
            QMessageBox.critical(self._root, 'Error', str(exc))

    def _on_add_column(self) -> None:
        """Add a new custom column via dialog."""
        name, ok = QInputDialog.getText(
            self._root, 'Add Column', 'Column display name:',
        )
        if not ok or not name.strip():
            return

        col_type, ok = QInputDialog.getItem(
            self._root, 'Column Type', 'Select type:',
            ['text', 'date', 'integer'], 0, False,
        )
        if not ok:
            return

        try:
            from modules import column_meta_db
            column_meta_db.add_column(name.strip(), col_type)
            self._show_toast(f'Column "{name.strip()}" added')
            event_bus.publish(Events.COLUMNS_CHANGED)
        except ValueError as exc:
            QMessageBox.warning(self._root, 'Add Column', str(exc))
        except Exception as exc:
            logger.error('Add column failed: %s', exc)
            QMessageBox.critical(self._root, 'Error', str(exc))

    def _on_rename_column(self, column_name: str, current_display: str) -> None:
        """Rename a column's display name."""
        new_name, ok = QInputDialog.getText(
            self._root, 'Rename Column',
            f'New display name for "{current_display}":',
            QLineEdit.EchoMode.Normal,
            current_display,
        )
        if not ok or not new_name.strip() or new_name.strip() == current_display:
            return

        try:
            from modules import column_meta_db
            column_meta_db.rename_column(column_name, new_name.strip())
            self._show_toast(f'Column renamed to "{new_name.strip()}"')
            event_bus.publish(Events.COLUMNS_CHANGED)
        except ValueError as exc:
            QMessageBox.warning(self._root, 'Rename Column', str(exc))
        except Exception as exc:
            logger.error('Rename column failed: %s', exc)
            QMessageBox.critical(self._root, 'Error', str(exc))

    def _on_delete_column(self, column_name: str, display_name: str) -> None:
        """Delete a non-essential column after confirmation."""
        reply = QMessageBox.question(
            self._root, 'Delete Column',
            f'Are you sure you want to delete the column "{display_name}"?\n\n'
            f'All data in this column will be permanently lost.',
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            from modules import column_meta_db
            column_meta_db.delete_column(column_name)
            self._show_toast(f'Column "{display_name}" deleted')
            event_bus.publish(Events.COLUMNS_CHANGED)
        except ValueError as exc:
            QMessageBox.warning(self._root, 'Delete Column', str(exc))
        except Exception as exc:
            logger.error('Delete column failed: %s', exc)
            QMessageBox.critical(self._root, 'Error', str(exc))

    # ══════════════════════════════════════════════════════════════════
    #  Batch operations
    # ══════════════════════════════════════════════════════════════════

    def _on_batch_delete(self, case_ids: list[int]) -> None:
        """Delete multiple cases."""
        cases = [cases_db.get_case_by_id(cid) for cid in case_ids]
        cases = [c for c in cases if c is not None]
        if not cases:
            return
        from ui.common_actions import confirm_and_delete_many
        confirm_and_delete_many(cases, self._root)

    def _on_batch_change_status(self, case_ids: list[int]) -> None:
        """Change status for multiple cases."""
        from modules import status_db as _status_db
        statuses = _status_db.get_all()
        if not statuses:
            QMessageBox.warning(self._root, 'No Statuses', 'No status types defined.')
            return

        dialog = QDialog(self._root)
        dialog.setWindowTitle(f'Change Status — {len(case_ids)} cases')
        dialog.setFixedSize(340, 180)
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        dialog.setModal(True)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 14)

        lbl = QLabel('Select new status:')
        lbl.setStyleSheet(f"""
            QLabel {{
                color: #2D1F7A;
                font-family: {FONT_FAMILY};
                font-size: 13px;
                font-weight: bold;
            }}
        """)
        layout.addWidget(lbl)

        combo = QComboBox()
        combo.setFixedWidth(240)
        combo.addItems([s['name'] for s in statuses])
        # Pre-select current status if all selected cases share the same one (from memory)
        all_by_id = {c['id']: c for c in self._all_cases}
        status_ids = {all_by_id[cid].get('status_id') for cid in case_ids if cid in all_by_id}
        if len(status_ids) == 1:
            current_sid = status_ids.pop()
            idx = next((i for i, s in enumerate(statuses) if s['id'] == current_sid), 0)
            combo.setCurrentIndex(idx)
        layout.addWidget(combo, alignment=Qt.AlignmentFlag.AlignCenter)

        # R8-8: warn that batch updates do not check optimistic-lock versions
        warn = QLabel('⚠ التعديل المجموعي لا يتحقق من تعديلات الزملاء المتزامنة.')
        warn.setWordWrap(True)
        warn.setStyleSheet('QLabel { color: #B25900; font-size: 11px; }')
        layout.addWidget(warn)

        btn = QPushButton('Apply')
        btn.setStyleSheet(PRIMARY_BTN_QSS)
        btn.setFixedWidth(120)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)

        def apply():
            chosen = combo.currentText()
            matched = next((s for s in statuses if s['name'] == chosen), None)
            if not matched:
                return
            try:
                count = cases_db.batch_update_field(case_ids, 'status_id', matched['id'])
                for cid in case_ids:
                    history_db.log(cid, 'status_id', None, chosen, ChangeType.UPDATE)
                dialog.accept()
                self._show_toast(f'Status changed to "{chosen}" for {count} cases')
                # 2026-04-23: UI-layer CASE_UPDATED publish removed.
                # cases_db.batch_update_field now fires it from the
                # data layer (single source) — duplicate publishes
                # caused a double-reload flicker in standalone mode.
            except Exception as exc:
                logger.error('Batch change status failed: %s', exc)
                QMessageBox.critical(self._root, 'Error', str(exc))

        btn.clicked.connect(apply)

        cancel_btn = QPushButton('Cancel')
        cancel_btn.setStyleSheet(GHOST_BTN_QSS)
        cancel_btn.setFixedWidth(120)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(dialog.reject)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(btn)
        btn_row.addWidget(cancel_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)
        dialog.exec()

    def _on_export_selected(self, cases: list[dict]) -> None:
        """Export selected cases to Excel."""
        if not cases:
            return
        path, _ = QFileDialog.getSaveFileName(
            self._root, 'Export Selected Cases',
            # Issue 012 (2026-04-18): local calendar date is what users
            # expect in an export filename — no DST-collision concern
            # because there's no time component. ``date.today()`` is
            # the canonical idiom; replaces the stale
            # ``datetime.now().strftime("%Y-%m-%d")`` pattern.
            f'cases_selected_{date.today().isoformat()}.xlsx',
            'Excel Files (*.xlsx)',
        )
        if not path:
            return
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            from modules.excel_exporter import export_cases
            count = export_cases(path, cases=cases)
            self._show_toast(f'Exported {count} selected cases')
        except PermissionError as exc:
            logger.warning('Export selected blocked: %s', exc)
            QMessageBox.warning(self._root, 'Export', str(exc))
        except Exception as exc:
            logger.error('Export selected failed: %s', exc)
            QMessageBox.critical(self._root, 'Export Error', str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    # ══════════════════════════════════════════════════════════════════
    #  Open windows — Import / Export / Settings / History / Alerts
    # ══════════════════════════════════════════════════════════════════

    def _on_open_import(self) -> None:
        if self._is_window_alive(self._import_window):
            self._bring_to_front(self._import_window)
            return
        from ui.redesign.import_window import ImportWindow
        win = ImportWindow()
        self._import_window = win
        win.destroyed.connect(
            lambda *_: self._clear_window_ref(attr_name='_import_window'))
        self._bring_to_front(win)

    def _on_export(self) -> None:
        # Check if there are advanced filters active
        has_filters = self._has_advanced_filters() or self._search_input.text().strip() or self._active_filter
        if has_filters and self._all_cases:
            dialog = QMessageBox(self._root)
            dialog.setWindowTitle('Export')
            dialog.setText('You have active filters.\nWhat would you like to export?')
            btn_filtered = dialog.addButton('Export Filtered', QMessageBox.ButtonRole.AcceptRole)
            btn_all = dialog.addButton('Export All', QMessageBox.ButtonRole.ActionRole)
            dialog.addButton('Cancel', QMessageBox.ButtonRole.RejectRole)
            dialog.exec()
            clicked = dialog.clickedButton()
            if clicked == btn_filtered:
                export_filtered = True
            elif clicked == btn_all:
                export_filtered = False
            else:
                return
        else:
            export_filtered = False

        # Patch 1 (#10): offer iCalendar alongside Excel so users can push
        # deadlines to Outlook/Google Calendar in one step.
        path, selected_filter = QFileDialog.getSaveFileName(
            self._root, 'Export Cases',
            # Issue 012 (2026-04-18): same as the sibling above —
            # ``date.today()`` is the canonical idiom for a local
            # calendar-date filename with no time component.
            f'cases_export_{date.today().isoformat()}.xlsx',
            'Excel Files (*.xlsx);;iCalendar (*.ics)',
        )
        if not path:
            return
        is_ical = path.lower().endswith('.ics') or 'ics' in (selected_filter or '').lower()
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            if is_ical:
                from modules.ical_exporter import export_cases as export_ical
                if export_filtered:
                    cases_to_export = self._table_card._filtered_cases
                else:
                    cases_to_export = self._all_cases
                count = export_ical(cases_to_export, path)
                self._show_toast(
                    f'Exported {count} deadlines to calendar file',
                )
            else:
                from modules.excel_exporter import export_cases
                if export_filtered:
                    # F-016 fix: use the table's already-filtered dataset so
                    # advanced filters (search, status, date range, country)
                    # are included — not just the sidebar workspace filter.
                    cases_to_export = self._table_card._filtered_cases
                    count = export_cases(path, cases=cases_to_export)
                else:
                    count = export_cases(path)
                self._show_toast(f'Exported {count} cases successfully')
        except ValueError as exc:
            QMessageBox.warning(self._root, 'Export', str(exc))
        except PermissionError as exc:
            logger.warning('Export blocked: %s', exc)
            QMessageBox.warning(self._root, 'Export', str(exc))
        except Exception as exc:
            logger.error('Export failed: %s', exc)
            QMessageBox.critical(self._root, 'Export Error', str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def _on_open_settings(self) -> None:
        if self._is_window_alive(self._settings_window):
            self._bring_to_front(self._settings_window)
            return
        from ui.settings_window import SettingsWindow
        win = SettingsWindow()
        self._settings_window = win
        win.destroyed.connect(
            lambda *_: self._clear_window_ref(attr_name='_settings_window'))
        self._bring_to_front(win)

    def _on_open_full_history(self) -> None:
        if self._is_window_alive(self._full_history_window):
            self._bring_to_front(self._full_history_window)
            return
        from ui.history_window import HistoryWindow
        win = HistoryWindow(mode='all')
        self._full_history_window = win
        win.destroyed.connect(
            lambda *_: self._clear_window_ref(attr_name='_full_history_window'))
        self._bring_to_front(win)

    def _on_open_status_manager(self) -> None:
        if self._is_window_alive(self._status_manager_window):
            self._bring_to_front(self._status_manager_window)
            return
        from ui.status_manager import StatusManager
        win = StatusManager()
        self._status_manager_window = win
        win.destroyed.connect(
            lambda *_: self._clear_window_ref(attr_name='_status_manager_window'))
        self._bring_to_front(win)

    def _get_todays_alert_candidates(self) -> list[dict]:
        """Return cases that were notified today and still exist in DB.

        Scope-separation invariant (v23, 2026-04-18): restricted to the
        ACTIVE workspace. Previously ``cases_db.get_all_with_status()``
        was called with its default ``scope='*'`` which returned rows
        from BOTH workspaces; the "Today's Alerts" panel then rendered
        law cases while the user was on the Trademarks tab (and vice
        versa), violating the user-perceived total-separation contract.
        The scheduler still emits alerts for both scopes (that part
        must stay cross-scope so background monitoring works while
        only one tab is open), but the UI surface that presents them
        back to the user is now per-workspace: when the user clicks
        "Today's Alerts" from the Trademarks tab they see ONLY
        trademark alerts, and the reverse for the Legal TM tab.
        """
        from utils import app_state
        alerts = history_db.get_notified_today()
        if not alerts:
            return []
        alert_case_ids = {a['case_id'] for a in alerts if a.get('case_id') is not None}
        if not alert_case_ids:
            return []
        active_scope = app_state.get_active_scope()
        all_cases = cases_db.get_all_with_status(scope=active_scope)
        return [c for c in all_cases if c['id'] in alert_case_ids]

    def _on_open_todays_alerts(self) -> None:
        """Open Today's Alerts — shows cases that were flagged today."""
        if self._is_window_alive(self._details_window):
            self._bring_to_front(self._details_window)
            return

        from ui.redesign.detail_window import DetailWindow

        candidates = self._get_todays_alert_candidates()

        if not candidates:
            QMessageBox.information(
                self._root, "Today's Alerts", 'No alerts were sent today.')
            return

        header_text = f"Today's Alerts — {len(candidates)} cases were flagged"
        win = DetailWindow(candidates=candidates, header_text=header_text)
        self._details_window = win
        win.destroyed.connect(
            lambda *_: self._clear_window_ref(attr_name='_details_window'))
        self._bring_to_front(win)

    # ══════════════════════════════════════════════════════════════════
    #  Keyboard shortcuts
    # ══════════════════════════════════════════════════════════════════

    def _setup_keyboard_shortcuts(self) -> None:
        # Ctrl+N — Add case
        sc_add = QShortcut(QKeySequence("Ctrl+N"), self._root)
        sc_add.activated.connect(self._on_add_case)

        # Ctrl+F — Focus search
        sc_search = QShortcut(QKeySequence("Ctrl+F"), self._root)
        sc_search.activated.connect(lambda: self._search_input.setFocus())

        # Escape — Context-aware: close sidebar → clear focused field → clear all
        sc_esc = QShortcut(QKeySequence("Escape"), self._root)
        sc_esc.activated.connect(self._on_escape)

        # Ctrl+E — Edit selected case (restored from original behaviour)
        sc_edit = QShortcut(QKeySequence("Ctrl+E"), self._root)
        sc_edit.activated.connect(self._on_edit_selected)

        # Ctrl+Shift+E — Export
        sc_export = QShortcut(QKeySequence("Ctrl+Shift+E"), self._root)
        sc_export.activated.connect(self._on_export)

        # Delete — Delete selected rows
        sc_del = QShortcut(QKeySequence("Delete"), self._root)
        sc_del.activated.connect(self._on_delete_key)

        # Enter/Return — View details of selected case
        sc_enter = QShortcut(QKeySequence("Return"), self._root)
        sc_enter.activated.connect(self._on_enter_key)

        # Ctrl+I — Import
        sc_import = QShortcut(QKeySequence("Ctrl+I"), self._root)
        sc_import.activated.connect(self._on_open_import)

        # Ctrl+, — Open settings (Ctrl+S reserved for save convention)
        sc_settings = QShortcut(QKeySequence("Ctrl+,"), self._root)
        sc_settings.activated.connect(self._on_open_settings)

        # Ctrl+H — Open history
        sc_history = QShortcut(QKeySequence("Ctrl+H"), self._root)
        sc_history.activated.connect(self._on_open_full_history)

        # Ctrl+B — Toggle sidebar
        sc_sidebar = QShortcut(QKeySequence("Ctrl+B"), self._root)
        sc_sidebar.activated.connect(self._toggle_sidebar)

    def _on_delete_key(self) -> None:
        """Handle Delete key — delete selected rows from table."""
        selected = self._table_card.get_selected_case_ids()
        if not selected:
            return
        if len(selected) == 1:
            self._on_delete_by_id(selected[0])
        else:
            self._on_batch_delete(selected)

    def _on_edit_selected(self) -> None:
        """Handle Ctrl+E — edit the first selected case."""
        selected = self._table_card.get_selected_case_ids()
        if not selected:
            return
        self._on_edit_by_id(selected[0])

    def _on_enter_key(self) -> None:
        """Handle Enter key — view details of selected case, or edit if only one."""
        selected = self._table_card.get_selected_case_ids()
        if not selected:
            return
        if len(selected) == 1:
            case = cases_db.get_case_by_id(selected[0])
            if case:
                self._on_view_details(selected[0], case)
        else:
            self._show_toast("Select a single case to view details")

    # ══════════════════════════════════════════════════════════════════
    #  Event subscriptions
    # ══════════════════════════════════════════════════════════════════

    def _on_case_updated_event(self, _data=None) -> None:
        self._show_toast('Case updated successfully')
        self._schedule_reload(_data)

    def _on_case_added_event(self, _data=None) -> None:
        self._show_toast('Case added successfully')
        self._schedule_reload(_data)

    def _on_case_deleted_event(self, _data=None) -> None:
        self._show_toast('Case deleted successfully')
        self._schedule_reload(_data)

    def _on_case_restored_event(self, _data=None) -> None:
        """error.md #27: treat a restore as an update for table-refresh
        purposes. The deleted-at column flips back to NULL and the row
        reappears in the default (non-deleted) filter; a plain reload
        is enough. We use a different toast wording than CASE_ADDED so
        the user understands what happened."""
        self._show_toast('Case restored')
        self._schedule_reload(_data)

    def _on_import_completed_event(self, _data=None) -> None:
        self._show_toast('Import completed successfully')
        # Reload columns too — import may have added new columns
        self._table_card.reload_columns()
        self._schedule_reload(_data)

    def _on_columns_changed_event(self, _data=None) -> None:
        self._table_card.reload_columns()
        # DONIG.md §5 R6: drop per-column filter entries whose column
        # disappeared (renamed, deleted, or scope-mismatched) so the
        # filter dict does not reference missing physical columns.
        try:
            live_cols = {
                c.get('column_name')
                for c in getattr(self._table_card, '_dynamic_columns', [])
            }
            live_cols.add('status_name')  # virtual but always valid
            stale_v = [c for c in self._column_filters if c not in live_cols]
            stale_d = [c for c in self._column_date_ranges if c not in live_cols]
            for c in stale_v:
                self._column_filters.pop(c, None)
            for c in stale_d:
                self._column_date_ranges.pop(c, None)
            if stale_v or stale_d:
                self._refresh_filter_chrome()
        except Exception as exc:
            logger.debug('columns_changed: filter prune skipped (%s)', exc)
        self._schedule_reload(_data)

    def _on_statuses_changed(self, _data=None) -> None:
        """Handle status_types table changes.

        Smart-filter revision (DONIG.md §8): the dedicated status combo on
        the top bar is gone; status filtering now lives in the per-column
        funnel on the Status cell. If the user had a stale status name
        selected in that funnel, drop it and reload so the stat cards /
        table reflect reality.
        """
        try:
            from modules import status_db as _sdb
            live = {s['name'] for s in _sdb.get_all()}
        except Exception:
            live = set()
        status_funnel = self._column_filters.get('status_name')
        if status_funnel:
            pruned = [v for v in status_funnel if v is None or v in live]
            if pruned != status_funnel:
                if pruned:
                    self._column_filters['status_name'] = pruned
                else:
                    self._column_filters.pop('status_name', None)
                self._schedule_reload()

    def _on_force_resync_event(self, _data=None) -> None:
        """R8-11: server signaled the change-log overflowed; reload from scratch
        and toast the user that the table may be truncated.

        F-009: ``_data=None`` parameter added to match the event_bus
        dispatch contract — every callback is invoked as ``callback(data)``
        even when no payload is provided. The previous 0-arg signature
        raised ``TypeError`` on every dispatch, the exception was
        swallowed by event_bus._safe_dispatch's outer except, and the
        FORCE_RESYNC recovery path was silently dead.
        """
        try:
            self._schedule_reload()
            self._show_toast('تم تحديث البيانات من الخادم — قد تكون النتائج مقتطعة.')
        except Exception as exc:
            logger.warning('FORCE_RESYNC handler failed: %s', exc)

    def _setup_events(self) -> None:
        # Hide-to-tray bug follow-up (2026-04-20): defensive idempotency.
        # ──────────────────────────────────────────────────────────────
        # Pairs with the cleanup() guard. Today _setup_events is only
        # called once from __init__, but the cleanup-skip-on-hide
        # change means subscriptions persist for the full process
        # lifetime. If a future refactor ever recreates MainWindow,
        # re-runs _setup_events on the same instance, OR re-runs it
        # AFTER a real cleanup, the event_bus would accept the second
        # registration (it does NOT dedupe — see utils/event_bus.py:195)
        # and every event would fire its handler twice.
        #
        # Why a DEDICATED FLAG (``_setup_events_done``) and not a
        # state-of-the-list inference: ``__init__`` pre-initialises
        # ``self._subscriptions = []`` for type-hinting and defensive
        # iteration safety. An "is the list empty?" check would
        # trigger on the very first call (the list is [] at that
        # moment) and block all subscriptions — the app would launch
        # with NO event_bus wiring and the user would see a silently
        # frozen UI. The flag tracks the LIFECYCLE EVENT directly:
        # has setup successfully run on this instance? — independent
        # of any one container's state.
        if getattr(self, '_setup_events_done', False):
            try:
                _count = len(self._subscriptions)
            except Exception:
                _count = -1
            logger.warning(
                'MainWindow._setup_events: called again with %d existing '
                'subscription slot(s) — skipping to avoid duplicate '
                'handlers. This indicates a lifecycle bug '
                '(recreate / re-init path / post-cleanup re-init).',
                _count,
            )
            return
        self._subscriptions = [
            (Events.SETTINGS_CHANGED,        self.reload_colors),
            (Events.CASE_UPDATED,            self._on_case_updated_event),
            (Events.CASE_ADDED,              self._on_case_added_event),
            (Events.CASE_DELETED,            self._on_case_deleted_event),
            (Events.CASE_RESTORED,           self._on_case_restored_event),
            (Events.IMPORT_COMPLETED,        self._on_import_completed_event),
            (Events.COLUMNS_CHANGED,         self._on_columns_changed_event),
            (Events.STATUSES_CHANGED,        self._on_statuses_changed),
            (Events.CIRCUIT_BREAKER_OPENED,  self._show_alert_banner),
            (Events.CIRCUIT_BREAKER_CLOSED,  self._hide_alert_banner),
            (Events.DAILY_RESET_FAILED,      self._show_db_warning_banner),
            (Events.DAILY_RESET_OK,          self._hide_db_warning_banner),
            (Events.ACTIVE_SCOPE_CHANGED,    self._on_active_scope_changed),
            (Events.FORCE_RESYNC,            self._on_force_resync_event),
            (Events.IMPORT_IN_PROGRESS_START, self._on_import_in_progress_start),
            (Events.IMPORT_IN_PROGRESS_END,   self._on_import_in_progress_end),
        ]
        for event_name, callback in self._subscriptions:
            event_bus.subscribe(event_name, callback)
        # Mark setup as done LAST — if any subscribe() above raised,
        # the flag stays False and a retry would re-run cleanly
        # (rather than thinking it succeeded with partial state).
        self._setup_events_done = True
        logger.debug('MainWindow: subscribed to %d events', len(self._subscriptions))

    def closeEvent(self, event) -> None:
        """F-030 audit fix: auto-cleanup on window close so subscriptions are
        always unsubscribed even if main.py fails to call cleanup() explicitly."""
        self.cleanup()
        # MainWindow is not a QWidget subclass directly — it wraps one.
        # If the wrapped widget has a closeEvent, delegate.
        if hasattr(super(), 'closeEvent'):
            super().closeEvent(event)

    def cleanup(self) -> None:
        """Unsubscribe all event_bus subscriptions — called from main.py on close.

        UI-06 FIX (2026-04-17): idempotent. The close-relay event filter
        installed in __init__ now also calls cleanup() when Qt dispatches
        QEvent.Close on the wrapped _root. Without this idempotency guard,
        a subsequent explicit cleanup() call from main._quit_app would
        re-iterate an already-empty subscription list harmlessly but
        still emit the "subscriptions cleared" info log twice. Flagging
        keeps the log crisp and guards against double-iteration over
        other transient state.

        ──────────────────────────────────────────────────────────────────
        Hide-to-tray bug fix (2026-04-20): the close-relay event filter
        runs on EVERY QEvent.Close, including the hide-to-tray case
        where _RootWindow.closeEvent calls self.hide() + event.ignore()
        — the window stays alive but cleanup() has already nuked all
        12+ event_bus subscriptions. Symptom: workspace tab switching
        (Trademarks ↔ Legal TM) works once, then on reopen the
        ACTIVE_SCOPE_CHANGED event has no subscribers and the table
        stops responding to scope changes (state still changes
        silently, UI never refreshes).
        Fix: gate the unsubscribe on the same one-way latch
        ``_app._shutting_down`` that gates _RootWindow's defensive
        cleanup. If the app is just hiding to tray (latch=False),
        cleanup() returns early and subscriptions stay alive — the
        next show() reuses them as intended. If the app is actually
        shutting down (latch=True), cleanup() proceeds.
        ──────────────────────────────────────────────────────────────────
        """
        # Hide-to-tray guard: resolve main via ``sys.modules['__main__']``.
        #
        # ─ 2026-04-23 BUG FIX ─
        # The previous pattern reached the running main module via a
        # direct-name import. That name lookup misses when the entry
        # point is registered as ``__main__`` (every PyInstaller frozen
        # build + every ``python main.py`` run), so Python performs a
        # FRESH load of main.py — re-executing every module-level
        # statement, including
        # ``_EARLY_ROLE = _install_rpc_proxies_if_client()`` at
        # ``main.py:262``. That second install calls
        # ``api_client.configure(base_url='http://...')`` which, under
        # the F-XX HTTPS-pinning hardening, is correctly REFUSED with
        # a CRITICAL log — exposing the pre-existing pattern as the
        # root cause. The cleanup path fires on EVERY Qt Close event
        # (including hide-to-tray), so the CRITICAL fires on every
        # hide.
        #
        # ``sys.modules.get('__main__')`` returns the already-running
        # module object with zero side effects. If ``_app`` isn't there
        # yet (early startup edge case) or the lookup fails, we fall
        # through to the original cleanup behaviour — safer to
        # over-unsubscribe than to leak across a real shutdown.
        try:
            import sys as _sys
            _main_mod = _sys.modules.get('__main__')
            _main_app = (
                getattr(_main_mod, '_app', None)
                if _main_mod is not None else None
            )
            if (_main_app is not None
                    and not getattr(_main_app, '_shutting_down', False)):
                # Window is just hiding to the tray, NOT quitting.
                # Keep subscriptions alive so the next show() works.
                return
        except Exception:
            # Test harness / partial state / introspection failure —
            # fall through to the original cleanup behaviour.
            pass
        if getattr(self, '_cleanup_done', False):
            return
        self._cleanup_done = True
        for event_name, callback in self._subscriptions:
            try:
                event_bus.unsubscribe(event_name, callback)
            except Exception as exc:
                logger.warning('unsubscribe %s failed: %s', event_name, exc)
        self._subscriptions.clear()
        logger.info('MainWindow: all event subscriptions cleared')
        self._case_details_windows.clear()
        self._case_history_windows.clear()
