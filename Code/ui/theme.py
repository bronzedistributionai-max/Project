"""
ui/theme.py — Unified design constants.

All UI files import from here.
One change here = changes across all windows.

STRUCTURE — This file has three distinct sections:
════════════════════════════════════════════════════════

Section 1 — Framework-Independent Values (immediately below):
    Pure constants: colors, fonts, dimensions, spacing.
    Not tied to any UI library.
    On migration to a new framework: this section needs no changes.

Section 2 — Theme Loading (middle):
    Functions for loading and switching QSS themes at runtime.
    Reads the saved theme preference from the database.

Section 3 — PyQt6 QSS Helpers (at the end of the file):
    Functions returning QSS stylesheet strings for PyQt6 widgets.
    Used for inline styling when the global QSS (resources/style_dark.qss)
    is not specific enough or when dynamic values are needed.

════════════════════════════════════════════════════════
"""

# ══════════════════════════════════════════════
#  Colors
# ══════════════════════════════════════════════

# Backgrounds — Glassmorphism Light (matches ui/redesign/styles.py)
BG_PRIMARY = '#F3F0FF'
BG_SECONDARY = '#EDE9FF'
BG_CARD = 'rgba(255, 255, 255, 0.50)'
BG_INPUT = 'rgba(255, 255, 255, 0.62)'
BG_HOVER = 'rgba(99, 82, 221, 0.06)'

# Buttons
BTN_PRIMARY = '#6352DD'
BTN_PRIMARY_HOVER = '#5645CC'
BTN_SUCCESS = '#16A34A'
BTN_SUCCESS_HOVER = '#15803D'
BTN_DANGER = '#DC2626'
BTN_DANGER_HOVER = '#B91C1C'
BTN_WARNING = '#EA580C'
BTN_WARNING_HOVER = '#C2410C'
BTN_SECONDARY = '#9B8FD4'
BTN_SECONDARY_HOVER = '#7C6FC0'
BTN_GHOST = 'transparent'

# Text
TEXT_PRIMARY = '#2D1F7A'
TEXT_SECONDARY = '#5244B3'       # WCAG AA on light backgrounds
TEXT_MUTED = '#7A6DB8'
TEXT_ACCENT = '#6352DD'
TEXT_WHITE = '#FFFFFF'

# Borders
BORDER_DEFAULT = 'rgba(99, 82, 221, 0.16)'
BORDER_FOCUS = 'rgba(99, 82, 221, 0.35)'
BORDER_SEPARATOR = 'rgba(99, 82, 221, 0.09)'

# Status / deadline badge colors
STATUS_SUCCESS = '#16A34A'   # Safe
STATUS_WARNING = '#CA8A04'   # Warning
STATUS_DANGER  = '#EA580C'   # Danger
STATUS_ERROR   = '#DC2626'   # Expired
STATUS_INFO    = '#6352DD'   # Informational

# Row / cell special colors
BG_INVALID_DATE      = '#FFCDD2'  # Invalid deadline row background
TEXT_INVALID_DATE    = '#000000'  # Invalid deadline row text (high contrast)
BG_ROW_FALLBACK      = '#F0ECF9'  # Row background when status is unknown
COLOR_STATUS_DEFAULT = '#9B8FD4'  # Default color for new status types

# ══════════════════════════════════════════════
#  Fonts
# ══════════════════════════════════════════════

FONT_TITLE = ('Segoe UI', 18, 'bold')
FONT_SUBTITLE = ('Segoe UI', 15, 'bold')
FONT_SECTION = ('Segoe UI', 13, 'bold')
FONT_BODY = ('Segoe UI', 12)
FONT_SMALL = ('Segoe UI', 11)
FONT_CAPTION = ('Segoe UI', 10)
FONT_MONO = ('Consolas', 11)
FONT_BUTTON = ('Segoe UI', 12, 'bold')

# ══════════════════════════════════════════════
#  Spacing
# ══════════════════════════════════════════════

PAD_WINDOW = 20
PAD_SECTION = 15
PAD_CARD_X = 15
PAD_CARD_Y = 12
PAD_ITEM = 8
PAD_LABEL_ENTRY = 6
PAD_BUTTON = 8

# ══════════════════════════════════════════════
#  Dimensions
# ══════════════════════════════════════════════

BTN_HEIGHT = 36
BTN_WIDTH_SM = 100
BTN_WIDTH_MD = 140
BTN_WIDTH_LG = 180
ENTRY_HEIGHT = 36
ENTRY_CORNER = 8

CARD_CORNER = 10
CARD_BORDER_WIDTH = 1

# Touch targets (WCAG minimum for interactive elements)
MIN_TOUCH_TARGET = 36            # Minimum 36×36px for all clickable elements
ICON_BTN_SIZE = 36               # Size for icon-only buttons (✕, ..., A-, A+)

# ══════════════════════════════════════════════
#  Theme Loading — read/apply QSS at runtime
# ══════════════════════════════════════════════

import logging as _logging
from pathlib import Path as _Path

_logger = _logging.getLogger(__name__)

AVAILABLE_THEMES: dict[str, str] = {
    'dark': 'style_dark.qss',
    'light': 'style_light.qss',
}
DEFAULT_THEME = 'light'

_current_theme: str = DEFAULT_THEME


def _get_resources_dir() -> _Path:
    """Path to the resources directory (works for dev and frozen builds)."""
    import sys as _sys
    if getattr(_sys, 'frozen', False):
        return _Path(_sys._MEIPASS) / 'resources'
    return _Path(__file__).resolve().parent.parent / 'resources'


def get_current_theme() -> str:
    """Return the name of the currently active theme ('dark' or 'light')."""
    return _current_theme


def load_theme_qss(theme_name: str | None = None) -> str:
    """Load and return the QSS content for the given theme name.

    Falls back to dark theme if the file is not found.
    """
    if theme_name is None or theme_name not in AVAILABLE_THEMES:
        theme_name = DEFAULT_THEME

    qss_file = _get_resources_dir() / AVAILABLE_THEMES[theme_name]
    try:
        return qss_file.read_text(encoding='utf-8')
    except Exception as exc:
        _logger.warning('Failed to load theme %s from %s: %s', theme_name, qss_file, exc)
        if theme_name != DEFAULT_THEME:
            fallback = _get_resources_dir() / AVAILABLE_THEMES[DEFAULT_THEME]
            try:
                return fallback.read_text(encoding='utf-8')
            except Exception as fb_exc:
                _logger.warning('Fallback theme %s also failed: %s', DEFAULT_THEME, fb_exc)
        return ''


def apply_theme(theme_name: str) -> None:
    """Apply the given theme to the running QApplication.

    Updates the global stylesheet. Inline styles (from helpers below)
    remain unchanged — they use the same color constants from Section 1.
    """
    global _current_theme
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        _logger.warning('apply_theme: no QApplication instance')
        return

    qss = load_theme_qss(theme_name)
    app.setStyleSheet(qss)
    _current_theme = theme_name if theme_name in AVAILABLE_THEMES else DEFAULT_THEME
    _logger.info('Theme applied: %s', _current_theme)


def get_saved_theme() -> str:
    """Read the saved theme preference.

    Step 19 / Component E: theme is now a per-machine setting stored in
    local_settings.json (not the shared DB). This avoids broadcasting one
    user's dark-mode preference to every other office PC.

    Falls back to DB / DEFAULT_THEME if local_settings is unavailable.
    """
    try:
        from utils import local_settings
        value = local_settings.get('theme')
        if value and value in AVAILABLE_THEMES:
            return value
    except Exception as exc:
        _logger.debug('get_saved_theme: local_settings read failed: %s', exc)
    try:
        from modules import settings_db
        from utils.setting_keys import UIKeys
        value = settings_db.get(UIKeys.THEME)
        if value and value in AVAILABLE_THEMES:
            return value
    except Exception as exc:
        _logger.debug('get_saved_theme: DB read failed, using default: %s', exc)
    return DEFAULT_THEME


def save_theme(theme_name: str) -> None:
    """Step 19 / Component E: persist theme to per-machine local_settings.json."""
    try:
        from utils import local_settings
        local_settings.set('theme', theme_name)
    except Exception as exc:
        _logger.warning('save_theme: local_settings write failed: %s', exc)


# ══════════════════════════════════════════════
#  Helpers — PyQt6 QSS Inline Styles
#
#  Each function returns a QSS stylesheet string
#  for use with widget.setStyleSheet().
#  Values come from Section 1 (framework-independent).
#
#  For global styling, use resources/style_dark.qss.
#  These helpers are for inline overrides only.
# ══════════════════════════════════════════════


def _btn_qss(bg: str, hover: str, text: str = TEXT_WHITE) -> str:
    """Generate QSS for a QPushButton with given colors."""
    return (
        f'QPushButton {{ background-color: {bg}; color: {text};'
        f' border: none; border-radius: 8px;'
        f' min-height: {BTN_HEIGHT}px; padding: 4px 16px;'
        f" font: bold 12pt 'Segoe UI'; }}"
        f' QPushButton:hover {{ background-color: {hover}; }}'
        f' QPushButton:pressed {{ background-color: {hover};'
        f' padding-top: 6px; padding-bottom: 2px; }}'
        f' QPushButton:disabled {{ background-color: rgba(155, 143, 212, 0.25);'
        f' color: rgba(255, 255, 255, 0.55); }}'
    )


def card_style() -> str:
    """QSS for a QFrame used as a card."""
    return (
        f'QFrame {{ background-color: rgba(255, 255, 255, 0.50);'
        f' border: 1px solid rgba(255, 255, 255, 0.82);'
        f' border-radius: 10px; }}'
    )


def primary_btn_style() -> str:
    """QSS for the primary action button."""
    return _btn_qss(BTN_PRIMARY, BTN_PRIMARY_HOVER)


def success_btn_style() -> str:
    """QSS for the success/save button."""
    return _btn_qss(BTN_SUCCESS, BTN_SUCCESS_HOVER)


def danger_btn_style() -> str:
    """QSS for the delete/danger button."""
    return _btn_qss(BTN_DANGER, BTN_DANGER_HOVER)


def warning_btn_style() -> str:
    """QSS for the warning/correction button."""
    return _btn_qss(BTN_WARNING, BTN_WARNING_HOVER)


def secondary_btn_style() -> str:
    """QSS for a secondary/cancel button."""
    return _btn_qss(BTN_SECONDARY, BTN_SECONDARY_HOVER, TEXT_WHITE)


def entry_style() -> str:
    """QSS for QLineEdit input fields."""
    return (
        f'QLineEdit {{ background-color: {BG_INPUT}; color: {TEXT_PRIMARY};'
        f' border: 1px solid {BORDER_DEFAULT}; border-radius: 8px;'
        f' min-height: {ENTRY_HEIGHT}px; padding: 4px 8px;'
        f" font: 12pt 'Segoe UI'; }}"
        f' QLineEdit:focus {{ border-color: {BORDER_FOCUS}; }}'
        f' QLineEdit::placeholder {{ color: {TEXT_MUTED}; }}'
    )


def section_title_style() -> str:
    """QSS for a QLabel used as a section title."""
    return (
        f"QLabel {{ color: {TEXT_ACCENT}; font: bold 13pt 'Segoe UI'; }}"
    )
