"""
ui/redesign/sidebar.py
Sidebar drawer widget with overlay — slides in from the left.
"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGraphicsOpacityEffect,
)
from PyQt6.QtCore import (
    Qt, QPropertyAnimation, QEasingCurve, QRect, pyqtSignal,
)
from PyQt6.QtGui import QColor, QPainter, QFont

from ui.redesign.styles import (
    SIDEBAR_QSS, SIDEBAR_SECTION_LABEL_QSS,
    NAV_ITEM_NORMAL_QSS, NAV_ITEM_ACTIVE_QSS,
    FONT_FAMILY,
    BORDER_SUBTLE, OVERLAY_RGBA,
)

DRAWER_WIDTH = 224

# View items — clicking these applies a filter but keeps the drawer open
_VIEW_ITEMS = frozenset({"All Cases", "Expiring Soon", "Critical", "Safe"})


class _Overlay(QWidget):
    """Semi-transparent overlay behind the sidebar."""

    clicked = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("SidebarOverlay")
        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity_effect)
        self._anim = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._anim.setDuration(250)
        self.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(*OVERLAY_RGBA))
        p.end()

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()

    def fade_in(self) -> None:
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(self._opacity_effect.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()

    def fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._opacity_effect.opacity())
        self._anim.setEndValue(0.0)
        try:
            self._anim.finished.disconnect(self._on_fade_done)
        except TypeError:
            pass
        self._anim.finished.connect(self._on_fade_done)
        self._anim.start()

    def _on_fade_done(self) -> None:
        try:
            self._anim.finished.disconnect(self._on_fade_done)
        except TypeError:
            pass
        if self._opacity_effect.opacity() < 0.01:
            self.hide()


class NavItem(QPushButton):
    """Single navigation item in the sidebar."""

    def __init__(self, icon_text: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_text = icon_text
        self._label = label
        self._active = False
        self._badge_text: str | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)
        self.setText(f"  {icon_text}  {label}")
        self.setStyleSheet(NAV_ITEM_NORMAL_QSS)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setStyleSheet(NAV_ITEM_ACTIVE_QSS if active else NAV_ITEM_NORMAL_QSS)

    def set_badge(self, text: str | None) -> None:
        self._badge_text = text
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._badge_text:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            font = QFont("Segoe UI", 8)
            font.setBold(True)
            p.setFont(font)
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(self._badge_text) + 12
            th = fm.height() + 4
            x = self.width() - tw - 10
            y = (self.height() - th) // 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(220, 38, 38, 28))  # rgba(220,38,38,0.11)
            p.drawRoundedRect(x, y, tw, th, 7, 7)
            p.setPen(QColor("#DC2626"))
            p.drawText(x, y, tw, th, Qt.AlignmentFlag.AlignCenter, self._badge_text)
            p.end()


class SidebarDrawer(QWidget):
    """Sidebar drawer that slides over the main content."""

    nav_clicked = pyqtSignal(str)  # emits the nav item label

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._parent = parent
        self._is_open = False

        # Overlay
        self._overlay = _Overlay(parent)
        self._overlay.clicked.connect(self.close_drawer)

        # Drawer panel
        self._drawer = QWidget(parent)
        self._drawer.setObjectName("SidebarDrawer")
        self._drawer.setStyleSheet(SIDEBAR_QSS)
        self._drawer.setFixedWidth(DRAWER_WIDTH)
        self._drawer.hide()

        # Slide animation
        self._slide_anim = QPropertyAnimation(self._drawer, b"geometry", self)
        self._slide_anim.setDuration(280)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        # F-026: guard against rapid toggle causing animation state inconsistency
        self._animating = False
        self._slide_anim.finished.connect(self._on_anim_finished)

        self._nav_items: dict[str, NavItem] = {}
        self._active_item: str = "All Cases"
        self._build_content()

    @property
    def is_open(self) -> bool:
        """Public accessor for drawer open state."""
        return self._is_open

    def _build_content(self) -> None:
        layout = QVBoxLayout(self._drawer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Brand header
        header = QWidget()
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(16, 16, 16, 16)
        header_layout.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)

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
        brand_row.addWidget(icon_label)

        app_name = QLabel("Trademark Monitor")
        app_name.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 15px;
                font-weight: bold;
                color: #2D1F7A;
            }}
        """)
        brand_row.addWidget(app_name)
        brand_row.addStretch()
        header_layout.addLayout(brand_row)

        subtitle = QLabel("Portfolio Manager")
        subtitle.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 10px;
                color: #9B8FD4;
                padding-left: 35px;
            }}
        """)
        header_layout.addWidget(subtitle)

        # Bottom border
        header.setStyleSheet(f"QWidget {{ border-bottom: 1px solid {BORDER_SUBTLE}; }}")
        layout.addWidget(header)

        # Navigation sections
        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(0)

        # Section 1 — VIEWS
        views_label = QLabel("VIEWS")
        views_label.setStyleSheet(SIDEBAR_SECTION_LABEL_QSS)
        nav_layout.addWidget(views_label)

        views_items = [
            ("📋", "All Cases"),
            ("⚠️", "Expiring Soon"),
            ("🔴", "Critical"),
            ("✅", "Safe"),
        ]
        for icon, label in views_items:
            item = NavItem(icon, label)
            item.clicked.connect(lambda checked, l=label: self._on_nav_click(l))
            self._nav_items[label] = item
            wrapper = QWidget()
            wl = QVBoxLayout(wrapper)
            wl.setContentsMargins(8, 2, 8, 2)
            wl.setSpacing(0)
            wl.addWidget(item)
            nav_layout.addWidget(wrapper)

        # Section 2 — TOOLS
        tools_label = QLabel("TOOLS")
        tools_label.setStyleSheet(SIDEBAR_SECTION_LABEL_QSS)
        nav_layout.addWidget(tools_label)

        tools_items = [
            ("↑", "Import"),
            ("↓", "Export"),
            ("🏷", "Status Types"),
        ]
        for icon, label in tools_items:
            item = NavItem(icon, label)
            item.clicked.connect(lambda checked, l=label: self._on_nav_click(l))
            self._nav_items[label] = item
            wrapper = QWidget()
            wl = QVBoxLayout(wrapper)
            wl.setContentsMargins(8, 2, 8, 2)
            wl.setSpacing(0)
            wl.addWidget(item)
            nav_layout.addWidget(wrapper)

        nav_layout.addStretch()
        layout.addWidget(nav_container, 1)

        # Footer
        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(0, 0, 0, 8)
        footer_layout.setSpacing(0)

        footer_items = [
            ("⚙", "Settings"),
            ("📖", "History"),
        ]
        for icon, label in footer_items:
            item = NavItem(icon, label)
            item.clicked.connect(lambda checked, l=label: self._on_nav_click(l))
            self._nav_items[label] = item
            wrapper = QWidget()
            wl = QVBoxLayout(wrapper)
            wl.setContentsMargins(8, 2, 8, 2)
            wl.setSpacing(0)
            wl.addWidget(item)
            footer_layout.addWidget(wrapper)

        layout.addWidget(footer)

        # Set initial active
        self._nav_items["All Cases"].set_active(True)

    def _on_nav_click(self, label: str) -> None:
        if label in self._nav_items:
            if self._active_item and self._active_item in self._nav_items:
                self._nav_items[self._active_item].set_active(False)
            self._nav_items[label].set_active(True)
            self._active_item = label
        self.nav_clicked.emit(label)
        # Keep drawer open for view/filter items so user can switch quickly
        if label not in _VIEW_ITEMS:
            self.close_drawer()

    def reset_active(self) -> None:
        """Reset highlight to 'All Cases' without emitting nav_clicked."""
        if self._active_item and self._active_item in self._nav_items:
            self._nav_items[self._active_item].set_active(False)
        self._nav_items["All Cases"].set_active(True)
        self._active_item = "All Cases"

    def set_expiring_badge(self, count: int) -> None:
        item = self._nav_items.get("Expiring Soon")
        if item:
            item.set_badge(str(count) if count > 0 else None)
            item.setToolTip(
                f'{count} cases: danger + warning'
                if count > 0 else 'No expiring cases'
            )

    def set_critical_badge(self, count: int) -> None:
        """Show a red badge on the 'Critical' nav item for expired + danger cases."""
        item = self._nav_items.get("Critical")
        if item:
            item.set_badge(str(count) if count > 0 else None)
            item.setToolTip(
                f'{count} critical cases (expired + danger)'
                if count > 0 else 'No critical cases'
            )

    def toggle(self) -> None:
        # F-026: ignore rapid toggles while animation is running
        if self._animating:
            return
        if self._is_open:
            self.close_drawer()
        else:
            self.open_drawer()

    def open_drawer(self) -> None:
        if self._is_open or self._animating:
            return
        self._is_open = True
        self._animating = True
        parent_h = self._parent.height()

        self._overlay.setGeometry(0, 0, self._parent.width(), parent_h)
        self._overlay.fade_in()

        self._drawer.setFixedHeight(parent_h)
        self._drawer.show()
        self._drawer.raise_()

        start = QRect(-DRAWER_WIDTH, 0, DRAWER_WIDTH, parent_h)
        end = QRect(0, 0, DRAWER_WIDTH, parent_h)
        self._slide_anim.setStartValue(start)
        self._slide_anim.setEndValue(end)
        self._slide_anim.start()

    def close_drawer(self) -> None:
        # F-027 audit fix: check and set _animating atomically to prevent
        # re-entrant calls from queued signals starting two animations.
        if not self._is_open or self._animating:
            return
        self._animating = True
        self._is_open = False
        parent_h = self._parent.height()

        self._overlay.fade_out()

        start = QRect(0, 0, DRAWER_WIDTH, parent_h)
        end = QRect(-DRAWER_WIDTH, 0, DRAWER_WIDTH, parent_h)
        self._slide_anim.setStartValue(start)
        self._slide_anim.setEndValue(end)
        try:
            self._slide_anim.finished.disconnect(self._on_close_done)
        except TypeError:
            pass
        self._slide_anim.finished.connect(self._on_close_done)
        self._slide_anim.start()

    def _on_anim_finished(self) -> None:
        """F-026: clear the animation guard when the slide animation ends."""
        self._animating = False

    def _on_close_done(self) -> None:
        try:
            self._slide_anim.finished.disconnect(self._on_close_done)
        except TypeError:
            pass
        if not self._is_open:
            self._drawer.hide()

    def update_geometry(self) -> None:
        """Call on parent resize."""
        if self._is_open:
            parent_h = self._parent.height()
            self._overlay.setGeometry(0, 0, self._parent.width(), parent_h)
            self._drawer.setFixedHeight(parent_h)
            self._drawer.setGeometry(0, 0, DRAWER_WIDTH, parent_h)
