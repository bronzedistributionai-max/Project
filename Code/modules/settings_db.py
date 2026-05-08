"""Read and write settings from/to the app_settings table.

Provides typed getters (get_int, get_bool, get_color) to convert text values
stored in DB to the correct types, with safe default values on failure.

Usage:
    threshold = settings_db.get_int(NotificationKeys.ALERT_THRESHOLD)  # → 30
    color = settings_db.get_color(ColorKeys.EXPIRED)                   # → '#FF1744'
    settings_db.set_value(NotificationKeys.ALERT_THRESHOLD, '14')
"""

import re
import logging
import sqlite3
import threading
from datetime import date
from typing import Callable

from modules.database import get_connection
from utils.exceptions import DatabaseError
from utils.setting_keys import (
    DEFAULT_ALERT_THRESHOLD_DAYS,
    DEFAULT_DANGER_THRESHOLD_DAYS,
    NotificationKeys, ColorKeys, SystemKeys,
)

logger = logging.getLogger(__name__)

# HI-2: Synchronous post-write hooks. Subscribers (e.g. logic.py threshold
# cache) register a callable here at startup. Hooks fire on the writer's
# thread *after* the DB commit but *before* set_value/set_many/upsert
# returns control to the caller. This eliminates the race window where
# event_bus.publish(SETTINGS_CHANGED) is queued via QTimer.singleShot(0)
# and a background scheduler tick reads stale cached values.
_post_write_hooks: list[Callable[[set[str]], None]] = []
# F-19: serialize register / iterate so a concurrent register cannot
# raise ``RuntimeError: list changed size during iteration``. The
# iteration step snapshots under the lock and then iterates the
# snapshot lock-free so individual hooks may freely call back into
# settings_db without re-entering the lock.
_post_write_hooks_lock = threading.Lock()


def register_post_write_hook(hook: Callable[[set[str]], None]) -> None:
    """Register a callable invoked synchronously after every settings write.

    The hook receives the set of keys that were just written. Exceptions
    raised by hooks are logged but never propagate to the writer.

    Args:
        hook: Callable accepting ``set[str]`` of written keys.
    """
    with _post_write_hooks_lock:
        if hook not in _post_write_hooks:
            _post_write_hooks.append(hook)


def _fire_post_write_hooks(keys: set[str]) -> None:
    """Invoke every registered post-write hook with the given key set."""
    with _post_write_hooks_lock:
        _hooks_snapshot = list(_post_write_hooks)
    for hook in _hooks_snapshot:
        try:
            hook(keys)
        except Exception:
            logger.exception(
                'settings_db: post-write hook %r failed for keys=%s',
                getattr(hook, '__qualname__', hook), keys,
            )

_HEX_COLOR_PATTERN = re.compile(r'^#[0-9A-Fa-f]{6}$')
_DEFAULT_COLOR: str = '#AAAAAA'

# ─────────────────────────────────────────────────────────────────────────
# DB-02 FIX (2026-04-17): in-process settings cache + generation counter.
# Previously ``get()`` hit the DB on EVERY call — which was correct for
# freshness but had two problems:
#   1. Callers that stored the return in a local variable (a scheduler
#      thread computing thresholds at tick start, then looping) drifted
#      out of sync with writes made via the UI. post_write_hooks fixed
#      this for hook subscribers, but any future caller without a hook
#      was silently vulnerable.
#   2. Hot paths (classify() → get_color() per row) re-queried SQLite
#      for every cell render.
# The cache below is invalidated synchronously on every set_value /
# set_many / upsert under ``write_lock`` — the same lock that serialises
# the DB write — so there is no window in which a reader can see new
# DB + old cache. ``get_generation()`` is exported for code that caches
# derived values (logic.py, scheduler) and wants a cheap "did anything
# change since I computed?" probe without subscribing to hooks.
# ─────────────────────────────────────────────────────────────────────────
_settings_cache: dict[str, str | None] = {}
_settings_cache_lock: threading.RLock = threading.RLock()
_settings_cache_generation: int = 0


def _invalidate_cache(keys: set[str] | None = None) -> None:
    """Drop cache entries for ``keys`` (or everything when None) and bump
    the generation counter. MUST be called while holding ``write_lock``
    so the bump is serialised with the DB write.

    Issue 006 (2026-04-18): the contract above was enforced only by
    the docstring. A debug-mode assertion now fails loud when a
    future caller invokes this function without ``write_lock`` held
    on the current thread. Production (``TRADEM_DEBUG_LOCKS`` unset)
    pays zero cost — the check short-circuits on the bool.
    """
    # Debug-gated precondition. The tracked ``write_lock`` exposes
    # ``_is_owned`` via the RLock it wraps; we only look at it when
    # the lock-order tracker is active (test suites, CI).
    from utils.write_lock import is_debug_locks_enabled, write_lock
    if is_debug_locks_enabled():
        try:
            _owned = write_lock._is_owned()  # type: ignore[attr-defined]
        except Exception:
            _owned = True  # never raise from a precondition check
        if not _owned:
            raise AssertionError(
                'settings_db._invalidate_cache must be called while '
                'holding write_lock — the cache bump must be serialised '
                'with the DB write so readers never observe new-DB + '
                'old-cache.'
            )
    global _settings_cache_generation
    with _settings_cache_lock:
        if keys is None:
            _settings_cache.clear()
        else:
            for k in keys:
                _settings_cache.pop(k, None)
        _settings_cache_generation += 1


def get_generation() -> int:
    """Monotonic counter bumped on every settings write. Callers that
    memoise derived values can store the generation observed at compute
    time and re-compute on mismatch instead of subscribing to hooks.

    Consistency contract (2026-04-23):
        Any component that keeps a settings-derived snapshot beyond the
        current call (module cache, singleton state, memoized thresholds,
        stored UI snapshot, etc.) must either:
            1. track this generation and self-refresh on mismatch, or
            2. prove the retained value is purely ephemeral / cosmetic.

        Post-write hooks and SETTINGS_CHANGED events are latency helpers,
        not the sole correctness boundary. A missed hook must not leave a
        long-lived snapshot silently stale forever.
    """
    with _settings_cache_lock:
        return _settings_cache_generation

# Keys that must contain valid integer values — validated on write in set_value()
_NUMERIC_KEYS: frozenset[str] = frozenset({
    NotificationKeys.ALERT_THRESHOLD,
    NotificationKeys.DANGER_THRESHOLD,
    NotificationKeys.CHECK_INTERVAL,
    SystemKeys.MAX_BACKUPS,
    SystemKeys.HISTORY_RETENTION_DAYS,
    SystemKeys.MAX_EXCEL_MB,
    SystemKeys.IMPORT_BATCH_SIZE,
})

# Keys that must contain valid '#RRGGBB' hex colors — validated on write in set_value()
_COLOR_KEYS: frozenset[str] = frozenset({
    ColorKeys.EXPIRED,
    ColorKeys.DANGER,
    ColorKeys.WARNING,
    ColorKeys.SAFE,
    ColorKeys.NA,
})


def get(key: str) -> str | None:
    """Reads a setting value from app_settings.

    DB-02 FIX (2026-04-17): served from an in-process cache that is
    invalidated synchronously on every write. The cache is keyed by
    the full setting key and stores ``None`` for absent keys so a
    second miss on the same unknown key does not round-trip to SQLite.

    Args:
        key: Setting key (from setting_keys.py).

    Returns:
        The value as text, or None if the key does not exist.
    """
    # Fast path: hit the cache. The ``key in`` check distinguishes
    # "cached as missing" (return None) from "never looked up"
    # (fall through to DB) — important so a freshly-invalidated key
    # doesn't return its stale None.
    with _settings_cache_lock:
        if key in _settings_cache:
            return _settings_cache[key]
    conn = get_connection()
    row = conn.execute(
        'SELECT value FROM app_settings WHERE key = ?', (key,)
    ).fetchone()
    value = None if row is None else row[0]
    # Populate cache. Races between concurrent misses are benign —
    # they will converge on the same authoritative value because DB
    # writes always hold ``write_lock`` + invalidate before finishing.
    with _settings_cache_lock:
        _settings_cache[key] = value
    return value


def get_int(key: str, *, required: bool = True, default: int = 0) -> int:
    """Reads a setting as int.

    Args:
        key: Setting key.
        required: If True (default), raises DatabaseError when the key is
                  missing from DB — prevents silent 0 defaults that could
                  disable features (e.g. DANGER_THRESHOLD=0 disables all
                  notifications).  Pass required=False only for optional
                  settings where 0 is a safe fallback.
        default: Value returned when the stored value is non-integer.
                 Prevents dangerous 0 returns (e.g. check_interval=0 → tight
                 loop, max_backups=0 → delete all backups).  Default: 0 for
                 backward compatibility — callers should pass a safe value.

    Returns:
        The value as an integer.

    Raises:
        DatabaseError: If required=True and the key does not exist.
    """
    value = get(key)
    if value is None:
        if required:
            raise DatabaseError(
                f"Required setting '{key}' not found in app_settings — "
                f"ensure insert_defaults() was called at startup."
            )
        return default
    try:
        return int(value)
    except ValueError:
        if required:
            raise DatabaseError(
                f"Setting '{key}' has corrupted non-integer value: '{value}'"
            )
        logger.warning(
            "Setting '%s' has non-integer value: '%s' — returning default %d",
            key, value, default,
        )
        return default


def get_bool(key: str) -> bool:
    """Reads a setting as bool.

    Values 'true' and '1' (case-insensitive) = True, anything else = False.

    Args:
        key: Setting key.

    Returns:
        True or False.
    """
    value = get(key)
    if value is None:
        return False
    return value.lower() in ('true', '1')


def get_color(key: str) -> str:
    """Reads a hex color setting.

    Verifies that the value is a valid '#RRGGBB' format.

    Args:
        key: Setting key.

    Returns:
        A valid hex color, or '#AAAAAA' if not found or invalid.
    """
    value = get(key)
    if value is None:
        return _DEFAULT_COLOR
    if _HEX_COLOR_PATTERN.match(value):
        return value
    logger.warning("Setting '%s' has invalid color value: '%s' — returning default", key, value)
    return _DEFAULT_COLOR


def set_value(key: str, value: str) -> None:
    """Updates an existing setting value.

    Uses UPDATE only (no INSERT) — all keys are created in insert_defaults().
    Validates numeric keys before writing to prevent corrupted settings
    (e.g., alert_threshold='abc' would cause get_int() to return 0,
    flooding the user with notifications for every case).

    Args:
        key: Setting key.
        value: New value as text.

    Raises:
        DatabaseError: If the key does not exist in app_settings,
                       or if a numeric key receives a non-integer value.
    """
    if key in _NUMERIC_KEYS:
        try:
            int(value)
        except (ValueError, TypeError):
            raise DatabaseError(
                f"Setting '{key}' requires an integer value, got: '{value}'"
            )
    if key in _COLOR_KEYS and not _HEX_COLOR_PATTERN.match(value):
        raise DatabaseError(
            f"Setting '{key}' requires a valid hex color (#RRGGBB), got: '{value}'"
        )
    # Batch 04 / Snake.md 2.5+2.13: the write AND the post-write cache
    # refresh both run inside write_lock so a reader cannot observe
    # "new DB + old cache". RLock is reentrant — callers that already
    # hold it (cases_db writes that nest settings writes) pay no cost.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            cursor = conn.execute(
                'UPDATE app_settings SET value = ? WHERE key = ?', (value, key)
            )
            # F-20: check rowcount BEFORE commit so a missing-key update
            # does not commit (no-op) and then fire post-write hooks.
            if cursor.rowcount == 0:
                conn.rollback()
                raise DatabaseError(
                    f"Setting key '{key}' not found in app_settings — "
                    f"cannot update a key that doesn't exist. "
                    f"Ensure insert_defaults() was called at startup."
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        # DB-02 FIX (2026-04-17): invalidate cached entry BEFORE firing
        # hooks so any hook that re-reads the key via get() sees the
        # newly-committed value instead of the stale cached one.
        _invalidate_cache({key})

        # HI-2: synchronously notify in-process listeners (e.g. logic.py
        # threshold cache). Hooks are best-effort: any exception is
        # logged but never propagated, and the lock is still released
        # by the surrounding ``with`` block.
        _fire_post_write_hooks({key})


def _validate_pair(key: str, value: str) -> None:
    """Validate a single (key, value) pair against type constraints.

    Raises DatabaseError on invalid values. Used by set_many() to verify
    every pair before any DB write occurs (C-5 atomic save).
    """
    if key in _NUMERIC_KEYS:
        try:
            int(value)
        except (ValueError, TypeError):
            raise DatabaseError(
                f"Setting '{key}' requires an integer value, got: '{value}'"
            )
    if key in _COLOR_KEYS and not _HEX_COLOR_PATTERN.match(value):
        raise DatabaseError(
            f"Setting '{key}' requires a valid hex color (#RRGGBB), got: '{value}'"
        )


def set_many(pairs: dict[str, str]) -> None:
    """Atomically write multiple settings in a single transaction (C-5).

    Validates ALL pairs before opening the transaction. If any validation
    fails, no DB write happens. If any UPDATE inside the transaction fails
    or affects 0 rows (missing key), the entire batch is rolled back so
    the user never sees a partially-saved settings dialog.

    Args:
        pairs: dict of {setting_key: value_as_str}.

    Raises:
        DatabaseError: On validation failure or missing key. The DB is
                       guaranteed unchanged in either case.
    """
    if not pairs:
        return
    # Phase 1: validate every pair (no DB writes yet).
    for k, v in pairs.items():
        _validate_pair(k, v)

    # Batch 04 / Snake.md 2.5+2.13: atomic write + hook under write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            for k, v in pairs.items():
                cursor = conn.execute(
                    'UPDATE app_settings SET value = ? WHERE key = ?', (v, k)
                )
                if cursor.rowcount == 0:
                    raise DatabaseError(
                        f"Setting key '{k}' not found in app_settings — "
                        f"cannot update a key that doesn't exist."
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        # DB-02 FIX (2026-04-17): invalidate before firing hooks.
        _invalidate_cache(set(pairs.keys()))

        # HI-2: synchronous post-write hooks (see set_value for rationale).
        _fire_post_write_hooks(set(pairs.keys()))


def upsert(key: str, value: str) -> None:
    """Insert or update a setting value.

    Unlike set_value(), this creates the key if it doesn't exist.
    Used for UI preferences that aren't part of insert_defaults().
    Applies the same numeric/color validation as set_value() to prevent
    corrupted settings from bypassing the validated path.
    """
    if key in _NUMERIC_KEYS:
        try:
            int(value)
        except (ValueError, TypeError):
            raise DatabaseError(
                f"Setting '{key}' requires an integer value, got: '{value}'"
            )
    if key in _COLOR_KEYS and not _HEX_COLOR_PATTERN.match(value):
        raise DatabaseError(
            f"Setting '{key}' requires a valid hex color (#RRGGBB), got: '{value}'"
        )
    # Batch 04 / Snake.md 2.5+2.13: upsert + hook under write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute(
                'INSERT INTO app_settings (key, value, label, category, input_type) '
                'VALUES (?, ?, ?, ?, ?) '
                'ON CONFLICT(key) DO UPDATE SET value = excluded.value',
                (key, value, key, 'ui', 'text'),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        # DB-02 FIX (2026-04-17): invalidate before firing hooks.
        _invalidate_cache({key})

        # HI-2: synchronous post-write hooks (see set_value for rationale).
        _fire_post_write_hooks({key})


def get_by_category(category: str) -> list[dict]:
    """Returns all settings in a given category as a list of dicts.

    Each dict contains: key, value, label, category, input_type.
    Order is stable (based on insertion order in insert_defaults).

    Args:
        category: Category name ('notifications', 'colors', 'system').

    Returns:
        List of dicts, or empty list if the category does not exist.
    """
    conn = get_connection()
    rows = conn.execute(
        'SELECT key, value, label, category, input_type '
        'FROM app_settings WHERE category = ? ORDER BY rowid',
        (category,)
    ).fetchall()
    return [dict(row) for row in rows]



def reset_all(conn: sqlite3.Connection) -> None:
    """Delete all settings within an externally managed transaction.

    Must be called inside a BEGIN IMMEDIATE ... COMMIT block.
    This is a LOW-LEVEL helper for callers that already own the full
    transaction. Public code that wants a complete "factory reset"
    should call ``restore_defaults()`` instead so the final committed
    state, cache invalidation, and post-write hooks stay in one place.

    Args:
        conn: Active DB connection (caller manages the transaction).
    """
    conn.execute('DELETE FROM app_settings')
    logger.info('reset_all: all settings deleted (within caller transaction)')


def _build_default_rows(
    today_iso: str,
) -> list[tuple[str, str, str, str, str]]:
    """Return the authoritative seeded settings rows for ``app_settings``."""
    return [
        # ═══ notifications category — 6 settings ═══
        # ME-3: thresholds source from utils.setting_keys so the values
        # seeded here can never drift from the fallbacks used by
        # logic._get_thresholds / cases_db._build_enriched_cases.
        (NotificationKeys.ALERT_THRESHOLD,  str(DEFAULT_ALERT_THRESHOLD_DAYS),
         'Alert threshold (days)',  'notifications', 'number'),
        (NotificationKeys.DANGER_THRESHOLD, str(DEFAULT_DANGER_THRESHOLD_DAYS),
         'Danger threshold (days)', 'notifications', 'number'),
        (NotificationKeys.CHECK_INTERVAL,   '60',   'Check interval (minutes)',      'notifications', 'number'),
        (NotificationKeys.NOTIFY_STARTUP,   'true', 'Notify on startup',             'notifications', 'boolean'),
        (NotificationKeys.NOTIFY_EXPIRED,   'true', 'Notify for expired cases',      'notifications', 'boolean'),
        (NotificationKeys.REPEAT_NOTIFICATIONS, 'false', 'Repeat notifications every cycle', 'notifications', 'boolean'),

        # ═══ colors category — 5 settings ═══
        (ColorKeys.EXPIRED, '#FF1744', 'Expired color',        'colors', 'color'),
        (ColorKeys.DANGER,  '#FF5722', 'Danger color',         'colors', 'color'),
        (ColorKeys.WARNING, '#FFC107', 'Warning color',        'colors', 'color'),
        (ColorKeys.SAFE,    '#4CAF50', 'Safe color',           'colors', 'color'),
        (ColorKeys.NA,      '#CE93D8', 'N/A color',            'colors', 'color'),

        # ═══ system category — 9 settings ═══
        (SystemKeys.RUN_ON_STARTUP,  'false',    'Run with Windows',          'system', 'boolean'),
        (SystemKeys.AUTO_BACKUP,     'true',     'Automatic backup',          'system', 'boolean'),
        (SystemKeys.MAX_BACKUPS,     '5',        'Number of backups',         'system', 'number'),
        (SystemKeys.LAST_RESET_DATE, today_iso,  'Last reset date',           'system', 'text'),
        (SystemKeys.FIRST_RUN,       'false',    'First run completed',       'system', 'boolean'),
        (SystemKeys.HISTORY_RETENTION_DAYS, '365', 'History retention (days)','system', 'number'),
        (SystemKeys.MAX_EXCEL_MB,          '50',  'Max Excel file size (MB)',  'system', 'number'),
        (SystemKeys.IMPORT_BATCH_SIZE,     '1000','Import batch size (rows)',  'system', 'number'),
        (SystemKeys.HISTORY_MAX_DISPLAY,   '500', 'History display limit',     'system', 'number'),
        # Active workspace scope — persists the user's last selected
        # workspace tab so it survives restarts. Default matches
        # ``modules.database.DEFAULT_SCOPE``.
        (SystemKeys.ACTIVE_SCOPE,    'trademarks', 'Active workspace scope',    'system', 'text'),

        # ═══ tunables added by hardening pass — ops-only, not in settings UI ═══
        ('DB_MAIN_THREAD_TIMEOUT', '15',     'DB main thread timeout (s)',       'system', 'number'),
        ('DB_BACKGROUND_TIMEOUT',  '30',     'DB background thread timeout (s)', 'system', 'number'),
        ('IMPORT_MAX_ROWS',        '200000', 'Excel import row limit',           'system', 'number'),
    ]


def _apply_default_rows(
    conn: sqlite3.Connection,
    defaults: list[tuple[str, str, str, str, str]],
) -> None:
    """Insert the default rows + one-time label migration into ``conn``."""
    conn.executemany(
        'INSERT OR IGNORE INTO app_settings (key, value, label, category, input_type) '
        'VALUES (?, ?, ?, ?, ?)',
        defaults
    )

    # One-time label migration: update labels to English if they were Arabic.
    # Only runs if labels_migrated_v2 flag is not yet set, preventing
    # unnecessary UPDATE on every startup.
    migrated = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'labels_migrated_v2'"
    ).fetchone()
    if migrated is None:
        english_labels = [(label, key) for key, _, label, _, _ in defaults]
        conn.executemany(
            'UPDATE app_settings SET label = ? WHERE key = ?',
            english_labels
        )
        conn.execute(
            "INSERT OR IGNORE INTO app_settings (key, value, label, category, input_type) "
            "VALUES ('labels_migrated_v2', 'true', 'Labels migrated', 'system', 'boolean')"
        )


def insert_defaults(conn: sqlite3.Connection | None = None) -> None:
    """Insert the seeded settings rows on first run.

    Uses INSERT OR IGNORE to avoid overwriting values modified by the user.
    Must be called immediately after database.initialize().

    FB-001 (2026-04-24): acquires ``write_lock`` and invalidates the
    cache after the insert. Pre-fix, a reader that queried a to-be-
    seeded key before this function ran cached a ``None`` (negative
    cache). ``insert_defaults`` then populated the key in SQLite but
    left the cache untouched, so the next ``get(key)`` served the
    stale ``None`` and every component downstream behaved as if the
    default had never been seeded. ``restore_defaults`` already has
    this shape; ``insert_defaults`` now matches it.

    Args:
        conn: Optional externally managed connection. When provided,
              the caller is responsible for committing the transaction —
              this function will NOT call ``conn.commit()``. When None
              (default), a new connection is obtained and committed
              internally.
    """
    defaults = _build_default_rows(date.today().isoformat())
    is_managed_conn = conn is not None
    if not is_managed_conn:
        conn = get_connection()
    # FB-001 fix: own the cache-invalidation boundary under write_lock
    # so the invalidation is serialised with the DB write (same
    # contract ``_invalidate_cache`` documents and that
    # ``restore_defaults`` honours). For the managed-conn path the
    # caller still owns the transaction; we acquire write_lock
    # (RLock — re-entry safe) to satisfy the invariant that the
    # cache bump happens with the lock held.
    from utils.write_lock import write_lock
    with write_lock:
        try:
            _apply_default_rows(conn, defaults)
            if not is_managed_conn:
                conn.commit()
        except Exception:
            if not is_managed_conn:
                conn.rollback()
            raise
        # FB-001: invalidate EVERY key. We cannot know which keys a
        # concurrent reader negative-cached; a full flush is cheap
        # (dozens of entries max) and strictly correct. The caller on
        # the managed-conn path hasn't committed yet — readers that
        # miss the cache during the brief window between our
        # invalidation and their commit read the pre-txn state from
        # SQLite (which is isolated from the in-flight INSERTs), so
        # no stale-new-state exposure is possible.
        _invalidate_cache(None)
    logger.info('Default settings ensured (%d entries)', len(defaults))


def restore_defaults() -> None:
    """Atomically replace every setting row with the seeded defaults.

    This is the PUBLIC reset operation UI / RPC callers should use.
    It owns the whole transaction so callers never need a raw database
    connection. That keeps the layer boundary correct in client mode
    (where ``settings_db`` is proxied but ``database`` is not), and it
    also ensures cache invalidation + post-write hooks observe only the
    FINAL committed state.
    """
    defaults = _build_default_rows(date.today().isoformat())
    written_keys = {key for key, *_rest in defaults}
    written_keys.add('labels_migrated_v2')

    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('DELETE FROM app_settings')
            _apply_default_rows(conn, defaults)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        # --- KNOWN LIMITATION / TRIPWIRE ---------------------------------
        # The DB reset itself is atomic, but the post-commit side effects
        # below are intentionally OUTSIDE the SQL transaction. That split is
        # required so hook subscribers only ever observe durable state.
        #
        # Base settings reads stay correct even if a hook fails:
        #   * cache invalidation runs first under write_lock, so settings_db
        #     lookups immediately re-read the committed defaults
        #   * _fire_post_write_hooks() logs hook exceptions and keeps going
        #
        # The remaining blind spot is narrower: a subscriber that maintains
        # its own derived in-memory state (threshold cache, UI snapshot, etc.)
        # may stay stale until its next successful refresh if its hook fails.
        #
        # TRIPWIRE:
        # If users report "reset succeeded but some derived view still shows
        # old values", inspect the "settings_db: post-write hook ... failed"
        # log entries first. Only add hook retry/self-heal machinery if that
        # failure mode is observed in practice.
        # DB-02 + HI-2: invalidate AFTER the final state is durable, then
        # notify hook subscribers synchronously so any immediate re-read
        # sees the seeded defaults instead of stale cached values.
        _invalidate_cache(None)
        _fire_post_write_hooks(written_keys)

    logger.info(
        'restore_defaults: default settings restored atomically (%d rows)',
        len(defaults),
    )
