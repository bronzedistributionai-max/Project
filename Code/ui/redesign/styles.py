"""
ui/redesign/styles.py
All QSS stylesheets as constants for the Glassmorphism Light redesign.
"""

# ══════════════════════════════════════════════════════════════════════════
#  Color System — Exact Hex Values
# ══════════════════════════════════════════════════════════════════════════

BG_MAIN = "#F3F0FF"
BG_ALT = "#EDE9FF"

ACCENT_PRIMARY = "#6352DD"
ACCENT_SECONDARY = "#8B5CF6"
ACCENT_DARK = "#2D1F7A"
ACCENT_MUTED = "#7060C0"
ACCENT_HINT = "#B0A5DC"

# ME-13: tokens previously hardcoded inline in widget stylesheets.
# Centralizing them here so the design system has a single source of
# truth and a future re-theme does not need a project-wide grep.
TEXT_DOTS = "#B0A5DC"             # was hardcoded in table_widget.py:814
TEXT_HEADER_SEP = "#D0C8F0"       # was hardcoded in table_widget.py:1072
BORDER_SUBTLE = "rgba(99, 82, 221, 0.09)"  # was hardcoded in sidebar.py:218

STATUS_EXPIRED = "#DC2626"
STATUS_DANGER = "#EA580C"
STATUS_WARNING = "#CA8A04"
STATUS_SAFE = "#16A34A"

FONT_FAMILY = "'Segoe UI', 'Arial', sans-serif"

# Row interaction colors (RGBA tuples for QPainter usage)
ROW_SELECTED_RGBA = (99, 82, 221, 22)
ROW_HOVERED_RGBA = (99, 82, 221, 10)
ROW_BORDER_RGBA = (99, 82, 221, 13)
OVERLAY_RGBA = (45, 31, 122, 46)

# ══════════════════════════════════════════════════════════════════════════
#  TopBar
# ══════════════════════════════════════════════════════════════════════════

TOPBAR_QSS = f"""
QWidget#TopBar {{
    background-color: rgba(255, 255, 255, 122);
    border-bottom: 1px solid rgba(255, 255, 255, 191);
    min-height: 56px;
    max-height: 56px;
}}
"""

HAMBURGER_BTN_QSS = f"""
QPushButton#HamburgerBtn {{
    background-color: rgba(99, 82, 221, 0.07);
    border: none;
    border-radius: 8px;
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
}}
QPushButton#HamburgerBtn:hover {{
    background-color: rgba(99, 82, 221, 0.13);
}}
"""

GHOST_BTN_QSS = f"""
QPushButton {{
    background-color: rgba(255, 255, 255, 0.60);
    border: 1px solid rgba(99, 82, 221, 0.18);
    border-radius: 8px;
    padding: 8px 20px;
    min-height: 34px;
    max-height: 34px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: bold;
    color: #5244B3;
}}
QPushButton:hover {{
    background-color: rgba(255, 255, 255, 0.80);
    border: 1px solid rgba(99, 82, 221, 0.30);
}}
QPushButton:pressed {{
    background-color: rgba(255, 255, 255, 0.95);
}}
QPushButton:disabled {{
    color: #8070C0;
    background-color: rgba(255, 255, 255, 0.25);
    border: 1px solid rgba(99, 82, 221, 0.08);
}}
"""

ALERT_BTN_QSS = f"""
QPushButton {{
    background-color: rgba(255, 255, 255, 0.60);
    border: 1px solid rgba(99, 82, 221, 0.18);
    border-radius: 8px;
    padding: 0px;
    min-height: 34px;
    max-height: 34px;
    font-size: 18px;
    color: #5244B3;
}}
QPushButton:hover {{
    background-color: rgba(255, 255, 255, 0.80);
    border: 1px solid rgba(99, 82, 221, 0.30);
}}
QPushButton:pressed {{
    background-color: rgba(255, 255, 255, 0.95);
}}
QPushButton:disabled {{
    color: #B0A5DC;
    background-color: rgba(255, 255, 255, 0.25);
}}
"""

GHOST_BTN_SUBTLE_QSS = f"""
QPushButton {{
    background-color: transparent;
    border: 1px solid rgba(99, 82, 221, 0.12);
    border-radius: 8px;
    padding: 6px 14px;
    min-height: 34px;
    max-height: 34px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: normal;
    color: #9B8FD4;
}}
QPushButton:hover {{
    background-color: rgba(255, 255, 255, 0.40);
    color: #5244B3;
    border: 1px solid rgba(99, 82, 221, 0.22);
}}
QPushButton:pressed {{
    background-color: rgba(255, 255, 255, 0.60);
}}
QPushButton:disabled {{
    color: #B0A5DC;
    background-color: rgba(255, 255, 255, 0.25);
}}
"""

PRIMARY_BTN_QSS = f"""
QPushButton {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6352DD, stop:1 #8B5CF6);
    border: none;
    border-radius: 8px;
    padding: 8px 20px;
    min-height: 34px;
    max-height: 34px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: bold;
    color: white;
}}
QPushButton:hover {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #5645CC, stop:1 #7C4FE8);
}}
QPushButton:pressed {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4A3BBF, stop:1 #6D42DA);
}}
QPushButton:disabled {{
    background-color: rgba(99, 82, 221, 0.25);
    color: rgba(255, 255, 255, 0.55);
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Stats Row
# ══════════════════════════════════════════════════════════════════════════

STAT_CARD_QSS = """
QFrame#StatCard {{
    background-color: rgba(255, 255, 255, 128);
    border: 1px solid rgba(255, 255, 255, 204);
    border-radius: 8px;
    padding: 8px 14px;
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Search Row
# ══════════════════════════════════════════════════════════════════════════

SEARCH_INPUT_QSS = f"""
QLineEdit {{
    background-color: rgba(255, 255, 255, 0.62);
    border: 1px solid rgba(99, 82, 221, 0.16);
    border-radius: 8px;
    padding: 8px 14px;
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: #2D1F7A;
}}
QLineEdit:focus {{
    border: 1px solid rgba(99, 82, 221, 0.35);
    background-color: rgba(255, 255, 255, 0.78);
}}
QLineEdit::placeholder {{
    color: #8070C0;
}}
"""

DATE_EDIT_QSS = f"""
QDateEdit {{
    background-color: rgba(255, 255, 255, 0.62);
    border: 1px solid rgba(99, 82, 221, 0.16);
    border-radius: 8px;
    padding: 6px 12px;
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: #2D1F7A;
    min-width: 120px;
}}
QDateEdit:focus {{
    border: 1px solid rgba(99, 82, 221, 0.35);
    background-color: rgba(255, 255, 255, 0.78);
}}
QDateEdit::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid rgba(99, 82, 221, 0.12);
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
}}
QDateEdit::down-arrow {{
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid rgba(99, 82, 221, 0.40);
    margin-right: 4px;
}}
QDateEdit QAbstractItemView {{
    background-color: white;
    border: 1px solid rgba(99, 82, 221, 0.20);
    border-radius: 6px;
    selection-background-color: rgba(99, 82, 221, 0.15);
    selection-color: #2D1F7A;
}}
"""

# ── Calendar popup styling (month/year header + day grid) ──────────────
CALENDAR_POPUP_QSS = f"""
/* Navigation bar (month/year header + arrows) */
QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background-color: #6352DD;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 6px 4px;
    min-height: 40px;
}}

/* Month and Year labels */
QCalendarWidget QToolButton {{
    color: white;
    font-family: {FONT_FAMILY};
    font-size: 15px;
    font-weight: bold;
    background: transparent;
    border: none;
    padding: 4px 10px;
    border-radius: 6px;
}}
QCalendarWidget QToolButton:hover {{
    background-color: rgba(255, 255, 255, 0.20);
}}
QCalendarWidget QToolButton:pressed {{
    background-color: rgba(255, 255, 255, 0.30);
}}

/* Left/Right navigation arrows */
QCalendarWidget QToolButton#qt_calendar_prevmonth,
QCalendarWidget QToolButton#qt_calendar_nextmonth {{
    qproperty-icon: none;
    font-size: 18px;
    font-weight: bold;
    color: white;
    min-width: 32px;
    min-height: 32px;
}}

/* Month dropdown menu */
QCalendarWidget QMenu {{
    background-color: white;
    border: 1px solid rgba(99, 82, 221, 0.25);
    border-radius: 6px;
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: #2D1F7A;
    padding: 4px;
}}
QCalendarWidget QMenu::item:selected {{
    background-color: rgba(99, 82, 221, 0.15);
    color: #2D1F7A;
    border-radius: 4px;
}}

/* Year spin box */
QCalendarWidget QSpinBox {{
    font-family: {FONT_FAMILY};
    font-size: 15px;
    font-weight: bold;
    color: white;
    background: transparent;
    border: 1px solid rgba(255, 255, 255, 0.30);
    border-radius: 6px;
    padding: 2px 6px;
    selection-background-color: rgba(255, 255, 255, 0.30);
    min-width: 70px;
}}
QCalendarWidget QSpinBox::up-button,
QCalendarWidget QSpinBox::down-button {{
    width: 20px;
    subcontrol-origin: border;
}}

/* Day-of-week header row (Sun Mon Tue ...) */
QCalendarWidget QWidget {{
    alternate-background-color: #F3F0FF;
}}

/* Day cells in the grid */
QCalendarWidget QAbstractItemView {{
    background-color: white;
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: #2D1F7A;
    selection-background-color: #6352DD;
    selection-color: white;
    border: none;
    outline: none;
    padding: 2px;
}}
QCalendarWidget QAbstractItemView:enabled {{
    color: #2D1F7A;
}}
QCalendarWidget QAbstractItemView:disabled {{
    color: #C0B8E8;
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Table Card
# ══════════════════════════════════════════════════════════════════════════

TABLE_CARD_QSS = """
QFrame#TableCard {
    background-color: rgba(255, 255, 255, 128);
    border: 1px solid rgba(255, 255, 255, 209);
    border-radius: 12px;
}
"""

TABLE_HEADER_BAR_QSS = f"""
QWidget#TableHeaderBar {{
    background: transparent;
    border-bottom: 1px solid rgba(99, 82, 221, 0.07);
    min-height: 48px;
    max-height: 48px;
}}
"""

TABLE_QUICK_SEARCH_QSS = f"""
QLineEdit {{
    background-color: rgba(255, 255, 255, 0.62);
    border: 1px solid rgba(99, 82, 221, 0.16);
    border-radius: 8px;
    padding: 6px 10px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    color: #2D1F7A;
}}
QLineEdit:focus {{
    border: 1px solid rgba(99, 82, 221, 0.35);
}}
QLineEdit::placeholder {{
    color: #8070C0;
}}
"""

COMBO_BOX_QSS = f"""
QComboBox {{
    background-color: rgba(255, 255, 255, 0.60);
    border: 1px solid rgba(99, 82, 221, 0.18);
    border-radius: 8px;
    padding: 5px 10px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: bold;
    color: #5244B3;
    min-width: 55px;
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox::down-arrow {{
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #6352DD;
    margin-right: 6px;
}}
QComboBox QAbstractItemView {{
    background-color: #F3F0FF;
    border: 1px solid rgba(99, 82, 221, 0.18);
    border-radius: 6px;
    color: #5244B3;
    selection-background-color: rgba(99, 82, 221, 0.12);
    selection-color: #3D2FA0;
    padding: 4px;
}}
"""

COLUMN_HEADER_QSS = f"""
QWidget#ColumnHeaders {{
    background-color: rgba(99, 82, 221, 0.05);
    border-bottom: 1px solid rgba(99, 82, 221, 0.07);
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Pagination Bar
# ══════════════════════════════════════════════════════════════════════════

PAGINATION_BAR_QSS = """
QWidget#PaginationBar {
    background-color: rgba(255, 255, 255, 0.30);
    border-top: 1px solid rgba(99, 82, 221, 0.07);
    min-height: 44px;
    max-height: 44px;
}
"""

PAGE_BTN_INACTIVE_QSS = f"""
QPushButton {{
    background-color: rgba(255, 255, 255, 0.60);
    border: 1px solid rgba(99, 82, 221, 0.18);
    border-radius: 8px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
    font-family: {FONT_FAMILY};
    font-size: 14px;
    font-weight: bold;
    color: #6352DD;
}}
QPushButton:hover {{
    background-color: rgba(255, 255, 255, 0.85);
}}
QPushButton:disabled {{
    color: #8070C0;
    background-color: rgba(255, 255, 255, 0.25);
    border: 1px solid rgba(99, 82, 221, 0.08);
}}
"""

PAGE_BTN_ACTIVE_QSS = f"""
QPushButton {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6352DD, stop:1 #8B5CF6);
    border: none;
    border-radius: 8px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
    font-family: {FONT_FAMILY};
    font-size: 14px;
    font-weight: bold;
    color: white;
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Sidebar Drawer
# ══════════════════════════════════════════════════════════════════════════

SIDEBAR_QSS = f"""
QWidget#SidebarDrawer {{
    background-color: rgba(255, 255, 255, 191);
    border-right: 1px solid rgba(255, 255, 255, 225);
}}
"""

SIDEBAR_SECTION_LABEL_QSS = f"""
QLabel {{
    font-family: {FONT_FAMILY};
    font-size: 10px;
    font-weight: bold;
    color: #8070C0;
    padding: 13px 14px 3px 14px;
}}
"""

NAV_ITEM_NORMAL_QSS = f"""
QPushButton {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
    color: #5244B3;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: normal;
    text-align: left;
    padding: 8px 14px;
    min-height: 38px;
    max-height: 38px;
}}
QPushButton:hover {{
    background-color: rgba(99, 82, 221, 0.08);
}}
"""

NAV_ITEM_ACTIVE_QSS = f"""
QPushButton {{
    background-color: rgba(99, 82, 221, 0.12);
    border: none;
    border-radius: 8px;
    color: #3D2FA0;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: bold;
    text-align: left;
    padding: 8px 14px;
    min-height: 38px;
    max-height: 38px;
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Scrollbar Styling (for table rows area)
# ══════════════════════════════════════════════════════════════════════════

SCROLLBAR_QSS = f"""
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: rgba(99, 82, 221, 0.18);
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(99, 82, 221, 0.30);
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: rgba(99, 82, 221, 0.18);
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{
    background: rgba(99, 82, 221, 0.30);
}}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Badge / Pill helpers
# ══════════════════════════════════════════════════════════════════════════

def status_badge_qss(bg_rgba: str, text_color: str) -> str:
    return f"""
    QLabel {{
        background-color: {bg_rgba};
        color: {text_color};
        border-radius: 6px;
        padding: 2px 8px;
        font-family: {FONT_FAMILY};
        font-size: 11px;
        font-weight: bold;
    }}
    """

STATUS_BADGE_MAP = {
    "Safe":    {"bg": "rgba(22, 163, 74, 0.10)",  "color": "#16A34A"},
    "Expired": {"bg": "rgba(220, 38, 38, 0.10)",  "color": "#DC2626"},
    "Danger":  {"bg": "rgba(234, 88, 12, 0.09)",  "color": "#EA580C"},
    "Warning": {"bg": "rgba(202, 138, 4, 0.09)",  "color": "#CA8A04"},
    "N/A":     {"bg": "rgba(148, 163, 184, 0.10)", "color": "#64748B"},
}

RECORD_COUNT_BADGE_QSS = f"""
QLabel {{
    background-color: rgba(99, 82, 221, 0.10);
    color: #5244B3;
    font-family: {FONT_FAMILY};
    font-size: 11px;
    font-weight: bold;
    border-radius: 6px;
    padding: 2px 9px;
}}
"""

# ══════════════════════════════════════════════════════════════════════════
#  Action buttons in table rows
# ══════════════════════════════════════════════════════════════════════════

ACTION_ICON_BTN_QSS = f"""
QPushButton {{
    background-color: rgba(99, 82, 221, 0.08);
    border: none;
    border-radius: 6px;
    width: 30px;
    height: 30px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
    font-family: {FONT_FAMILY};
    font-size: 16px;
    font-weight: bold;
    color: #6352DD;
    padding: 0px;
}}
QPushButton:hover {{
    background-color: rgba(99, 82, 221, 0.16);
}}
QPushButton:pressed {{
    background-color: rgba(99, 82, 221, 0.24);
}}
"""

# ── Context menu ─────────────────────────────────────────────────────
CONTEXT_MENU_QSS = f"""
QMenu {{
    background-color: #FFFFFF;
    border: 1px solid rgba(99, 82, 221, 0.16);
    border-radius: 8px;
    padding: 6px 0;
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: {ACCENT_DARK};
}}
QMenu::item {{
    padding: 8px 24px 8px 16px;
    min-width: 160px;
}}
QMenu::item:selected {{
    background-color: rgba(99, 82, 221, 0.08);
    color: {ACCENT_PRIMARY};
}}
QMenu::separator {{
    height: 1px;
    background-color: rgba(99, 82, 221, 0.10);
    margin: 4px 10px;
}}
"""
