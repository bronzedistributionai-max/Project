"""Framework-independent design tokens shared between ui/theme.py and modules/notifier.py.

These are the core color values used across layers. Extracted here so that
modules/ (which cannot import from ui/) can use the same visual constants
without duplicating them.

ui/theme.py imports and re-exports these so existing UI code is unaffected.
"""

# Backgrounds
BG_PRIMARY = '#F3F0FF'
BG_CARD = 'rgba(255, 255, 255, 0.50)'
BG_ROW_FALLBACK = '#F0ECF9'

# Text
TEXT_HEADING = '#2D1F7A'
TEXT_PRIMARY = '#2D1F7A'
TEXT_SECONDARY = '#5244B3'
TEXT_ACCENT = '#6352DD'
TEXT_MUTED = '#7A6DB8'

# Buttons
BTN_PRIMARY = '#6352DD'
BTN_PRIMARY_HOVER = '#5645CC'
BTN_SECONDARY = '#9B8FD4'
BTN_SECONDARY_HOVER = '#7C6FC0'
