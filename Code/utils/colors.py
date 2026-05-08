"""Row color cache for the table — reads from a settings reader once and serves from memory.

Embodies the second principle: "zero hard-coding" — colors come from DB, not written in code.
User changes colors from settings_window → colors are refreshed automatically via
SETTINGS_CHANGED subscription → table updates.

Protected by Double-Check Locking for thread safety.

Initialization (called once from main.py after event_bus is ready):
    colors.set_settings_reader(settings_db.get_color)
    colors.subscribe_cache_refresh()

Usage:
    color = colors.get_row_color(DeadlineStatus.EXPIRED)  # → '#FF1744'

⚠️ Framework-independent: no imports from modules/ or ui/.
   The settings reader is injected via set_settings_reader() to keep the
   dependency direction correct (utils/ does not import modules/).
"""

import threading
import logging

from utils.deadline_status import DeadlineStatus
from utils.setting_keys import ColorKeys

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════
# Default values — used when DB fails or before initialization
# ═══════════════════════════════════════════════════
_DEFAULTS = {
    DeadlineStatus.EXPIRED: '#DC2626',
    DeadlineStatus.DANGER:  '#EA580C',
    DeadlineStatus.WARNING: '#CA8A04',
    DeadlineStatus.SAFE:    '#16A34A',
    DeadlineStatus.NA:      '#9B8FD4',
}

# Mapping DB keys to status enum
_KEY_MAP = {
    ColorKeys.EXPIRED: DeadlineStatus.EXPIRED,
    ColorKeys.DANGER:  DeadlineStatus.DANGER,
    ColorKeys.WARNING: DeadlineStatus.WARNING,
    ColorKeys.SAFE:    DeadlineStatus.SAFE,
    ColorKeys.NA:      DeadlineStatus.NA,
}

_cache: dict | None = None
_lock = threading.Lock()

# Consistency contract (2026-04-23):
# ``settings_db.get_generation()`` is the authoritative invalidation signal
# for long-lived settings-derived snapshots, but this cache is the deliberate
# exception. Row colors are purely cosmetic and ``get_row_color()`` sits on a
# very hot render path; in client mode a per-call generation probe would also
# become an RPC. We therefore keep colors event-driven via SETTINGS_CHANGED.
# Trade-off accepted: a missed refresh can leave temporarily stale decoration,
# but it cannot corrupt data or business decisions the way a stale threshold
# cache would.

# ═══════════════════════════════════════════════════
# Settings reader — injected from main.py
# ═══════════════════════════════════════════════════
# Callable that accepts a color_key string and returns a hex color string.
# Set once via set_settings_reader() during application startup.
# Pattern mirrors event_bus.set_root() — dependency injection instead of
# a direct import, keeping utils/ independent of modules/.
_settings_reader = None


def set_settings_reader(fn) -> None:
    """Inject the settings reader callable — called once from main.py.

    Args:
        fn: Callable[[str], str | None] — accepts a color key, returns hex color or None.
            Typically: settings_db.get_color

    Raises:
        RuntimeError: if fn is None — prevents silently losing the reader.
    """
    if fn is None:
        raise RuntimeError(
            'colors.set_settings_reader() called with None — '
            'pass settings_db.get_color or a valid callable.'
        )
    global _settings_reader
    _settings_reader = fn


def subscribe_cache_refresh() -> None:
    """Subscribe refresh_cache to SETTINGS_CHANGED — called once from main.py.

    Must be called AFTER event_bus.set_root() and BEFORE MainWindow creation
    so that colors refresh before UI subscribers react to the same event.

    Eliminates the fragile manual ordering requirement in settings_window:
    previously settings_window had to call refresh_cache() explicitly before
    publishing SETTINGS_CHANGED. Now colors refreshes automatically and first.
    """
    from utils import event_bus
    from utils.setting_keys import Events
    event_bus.subscribe(Events.SETTINGS_CHANGED, _on_settings_changed)


def _on_settings_changed(data=None) -> None:
    """Auto-refresh callback — subscribed to SETTINGS_CHANGED."""
    refresh_cache()


# ═══════════════════════════════════════════════════
# Internal functions
# ═══════════════════════════════════════════════════

def _load_from_db() -> dict[DeadlineStatus, str]:
    """Reads colors from the injected settings reader and returns a dict ready for the cache.

    For each key in _KEY_MAP: reads the value via _settings_reader.
    If empty → fallback to _DEFAULTS.
    If _settings_reader is not set → returns _DEFAULTS immediately.

    Returns:
        dict {DeadlineStatus: hex_color_string}.
    """
    if _settings_reader is None:
        return dict(_DEFAULTS)
    result = {}
    for color_key, status in _KEY_MAP.items():
        value = _settings_reader(color_key)
        result[status] = value if value else _DEFAULTS[status]
    return result


def _ensure_initialized() -> None:
    """Double-Check Locking — loads the cache only once.

    Check 1 without lock (fast — 99.9% of calls).
    Check 2 after lock (safe — only once).
    On DB failure → fallback to _DEFAULTS.
    """
    global _cache
    if _cache is not None:
        return
    with _lock:
        if _cache is not None:
            return
        try:
            _cache = _load_from_db()
        except Exception as e:
            logger.warning('colors: DB unavailable, using defaults — %s', e)
            _cache = dict(_DEFAULTS)


# ═══════════════════════════════════════════════════
# Public interface
# ═══════════════════════════════════════════════════

def get_row_color(status: DeadlineStatus) -> str:
    """Returns the hex color for a given deadline status.

    Reads from cache (no DB query). Never returns None —
    double safety net: cache first, then _DEFAULTS.

    Args:
        status: the deadline status from the DeadlineStatus enum.

    Returns:
        hex color string such as '#FF1744'.
    """
    _ensure_initialized()
    return _cache.get(status, _DEFAULTS[status])


def refresh_cache() -> None:
    """Atomic update — no gap between invalidation and rebuild.

    Called automatically via SETTINGS_CHANGED subscription (subscribed during init).
    Can also be called manually if needed.
    Updates the existing cache in-place to avoid replacing the reference.
    On failure → fallback to _DEFAULTS.
    """
    global _cache
    with _lock:
        try:
            new_values = _load_from_db()
        except Exception as e:
            logger.warning('colors refresh failed, keeping defaults — %s', e)
            new_values = dict(_DEFAULTS)

        if _cache is None:
            _cache = new_values
        else:
            _cache.clear()
            _cache.update(new_values)
