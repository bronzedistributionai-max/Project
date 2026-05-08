"""Setting keys + shared application constants.

This module is the single source of truth for two distinct things:

1. ``StrEnum`` classes (``NotificationKeys``, ``ColorKeys``, …) that
   name rows in the ``app_settings`` table.

2. ``DEFAULTS`` plus a few module-level constants that used to live
   inline in multiple files (``logic.py``, ``cases_db.py``, ``settings_db``
   ``insert_defaults``, etc.). Centralizing them here resolves ME-3
   (duplicated thresholds drifting between layers) and LO-1 (magic
   numbers scattered across the modules layer).

Anything imported from here must remain a *constant* — no DB reads,
no Qt imports, no logging side effects on import.
"""

from enum import StrEnum


# ──────────────────────────────────────────────────────────────────────
# Application-wide default constants
# ──────────────────────────────────────────────────────────────────────
#
# ME-3: Notification threshold defaults. These are the values seeded
# by ``settings_db.insert_defaults`` and the safe fallbacks used by
# ``logic._get_thresholds`` / ``cases_db._build_enriched_cases`` when
# the cache is unavailable. They MUST stay in sync — keeping a single
# definition here prevents the drift the audit flagged.
DEFAULT_ALERT_THRESHOLD_DAYS: int = 30
DEFAULT_DANGER_THRESHOLD_DAYS: int = 7

# LO-1: Bounded SQLite IN-clause chunk size. SQLite's compile-time
# variable limit is 999; 500 leaves headroom for future schema growth
# without re-tuning every batch helper. Used by every chunked
# UPDATE/DELETE/SELECT in cases_db / history_db / import_writer.
SQLITE_BATCH_CHUNK: int = 500

# LO-1: Maximum number of cases held in the in-memory dead-letter
# retry set in ``modules.logic``. Bounds memory growth in the worst
# case where every notification cycle fails for an extended period.
DEAD_LETTER_MAX: int = 5_000


class NotificationKeys(StrEnum):
    """Notification settings keys in the app_settings table.

    Used in: settings_db for reading/writing, logic.py for threshold determination,
    scheduler.py for check interval, settings_window.py for displaying and editing settings.

    ⚠️ Value constraints:
        - CHECK_INTERVAL >= 1 minute
        - ALERT_THRESHOLD >= 1 day
        - DANGER_THRESHOLD >= 1 day
    """
    ALERT_THRESHOLD = 'alert_threshold_days'
    DANGER_THRESHOLD = 'danger_threshold_days'
    CHECK_INTERVAL = 'check_interval_minutes'
    NOTIFY_STARTUP = 'notify_on_startup'
    NOTIFY_EXPIRED = 'notify_expired'
    REPEAT_NOTIFICATIONS = 'repeat_notifications'


class ColorKeys(StrEnum):
    """Color settings keys in the app_settings table.

    Used in: colors.py for reading colors from DB, settings_window.py for displaying and editing them.

    ⚠️ Constant names intentionally match the DeadlineStatus enum names
    to simplify the mapping process in colors.py.
    """
    EXPIRED = 'color_deadline_expired'
    DANGER = 'color_deadline_danger'
    WARNING = 'color_deadline_warning'
    SAFE = 'color_deadline_safe'
    NA = 'color_deadline_na'


class SystemKeys(StrEnum):
    """System settings keys in the app_settings table.

    Used in: main.py for auto-startup and daily reset,
    database.py for backups, settings_window.py for displaying and editing settings.

    ⚠️ Value constraints:
        - MAX_BACKUPS >= 1
        - HISTORY_RETENTION_DAYS >= 30 (minimum meaningful retention)
          Set to 0 to disable automatic cleanup entirely.
    """
    RUN_ON_STARTUP = 'run_on_startup'
    AUTO_BACKUP = 'auto_backup'
    MAX_BACKUPS = 'max_backups'
    LAST_RESET_DATE = 'last_reset_date'
    FIRST_RUN = 'first_run_completed'
    HISTORY_RETENTION_DAYS = 'history_retention_days'
    MAX_EXCEL_MB = 'max_excel_mb'
    IMPORT_BATCH_SIZE = 'import_batch_size'
    HISTORY_MAX_DISPLAY = 'history_max_display'
    ACTIVE_SCOPE = 'active_workspace_scope'
    # Batch 07 / Snake.md 6.10: dedup key for the NOTIFY_STARTUP
    # one-shot cycle. Persists the ISO date of the last firing so a
    # user who crashes + relaunches the app ten times in one day
    # sees the startup alert once, not ten times. Internal — NOT
    # exposed in the Settings dialog.
    NOTIFY_STARTUP_LAST_FIRED = 'notify_startup_last_fired'


class UIKeys(StrEnum):
    """UI preference keys stored in app_settings.

    These are user-facing preferences that are NOT part of the settings window.
    They are managed automatically by the UI (e.g., column visibility).
    """
    COLUMN_VISIBILITY = 'ui_column_visibility'
    FONT_SIZE = 'ui_font_size'
    THEME = 'ui_theme'
    PAGE_SIZE = 'ui_page_size'


class Events(StrEnum):
    """Event names for the event_bus system.

    These events are the sole communication channels between application components.
    Direct calls between windows are not allowed — all communication is via events.

    Used in: all UI files, scheduler.py, and import_writer.py.
    """
    SETTINGS_CHANGED = 'settings_changed'
    STATUSES_CHANGED = 'statuses_changed'
    CASE_UPDATED = 'case_updated'
    CASE_ADDED = 'case_added'
    CASE_DELETED = 'case_deleted'
    IMPORT_COMPLETED = 'import_completed'
    SCHEDULER_INTERVAL_CHANGED = 'scheduler_interval_changed'
    CIRCUIT_BREAKER_OPENED = 'circuit_breaker_opened'
    CIRCUIT_BREAKER_CLOSED = 'circuit_breaker_closed'
    DAILY_RESET_FAILED = 'daily_reset_failed'
    DAILY_RESET_OK = 'daily_reset_ok'
    AUDIT_LOG_FAILURE = 'audit_log_failure'
    COLUMNS_CHANGED = 'columns_changed'
    NOTIFICATION_DROPPED = 'notification_dropped'
    DB_HEALTH_DEGRADED = 'db_health_degraded'
    ACTIVE_SCOPE_CHANGED = 'active_scope_changed'
    # ── RPC / multi-user (Round 1+) ───────────────────────────────────
    SERVER_UNREACHABLE = 'server_unreachable'
    SERVER_RECONNECTED = 'server_reconnected'
    VERSION_MISMATCH = 'version_mismatch'
    RPC_DISABLED = 'rpc_disabled'                          # R9-2
    RPC_ENABLED = 'rpc_enabled'                            # R9-2
    FORCE_RESYNC = 'force_resync'                          # R3-1
    IMPORT_IN_PROGRESS_START = 'import_in_progress_start'  # R6-15
    IMPORT_IN_PROGRESS_END = 'import_in_progress_end'      # R6-15
    # Batch 03 / Snake.md 6.3: fired by the APScheduler midnight CronTrigger.
    # A main-thread subscriber (main._on_midnight_reset_requested) runs
    # ``atomic_reset_notified`` so the main-thread-only assertion stays
    # intact. Also surfaces if the APScheduler cron fires BEFORE the Qt
    # 1-second tick notices the date rollover.
    MIDNIGHT_RESET_REQUESTED = 'midnight_reset_requested'   # Batch 03
    # Batch 07 / Snake.md 6.16: fired by ``utils.sample_data.load_sample_cases``
    # after at least one demo case landed. Subscribers can use it to
    # exercise smoke-test paths (e.g. trigger a scheduler cycle so a
    # broken scheduler surfaces during onboarding). Payload:
    # ``{'count': inserted, 'total': SAMPLE_COUNT}``.
    SAMPLE_DATA_LOADED = 'sample_data_loaded'                # Batch 07
    # error.md #26 — fired after scheduler housekeeping tasks so
    # clients in other processes can invalidate any cached view of
    # history / soft-deleted rows. Without these events, clients
    # kept showing purged rows until a manual refresh.
    HISTORY_CLEANED = 'history_cleaned'                      # error.md #26
    # Payload: ``{'purged_ids': [int, ...]}``. Clients remove those
    # rows from any cached soft-delete listing.
    DELETIONS_PURGED = 'deletions_purged'                    # error.md #26
    # error.md #27 — fired when a soft-deleted case is restored via
    # Undo. Distinct from CASE_ADDED (which implies a new row) so
    # change_log consumers can tell "existing row came back" apart
    # from "brand-new row appeared", keeping the audit semantics
    # aligned with history_log's change_type=UPDATE for restorations.
    CASE_RESTORED = 'case_restored'                          # error.md #27
    # F-38 fix (2026-04-19) — pre-import backup wrote to the fallback
    # location (%TEMP%) instead of the configured BACKUPS_DIR because the
    # primary failed (full disk, AV interference, ACL). UI subscribers
    # surface a non-blocking warning so the operator knows to fix the
    # primary location at their convenience. Payload:
    # ``{'fallback_path': str, 'primary_error': str}``.
    BACKUP_FALLBACK_USED = 'backup_fallback_used'            # F-38


class NotificationActions(StrEnum):
    """Notification actions recorded in the notification_log table.

    ⚠️ Values must match exactly the CHECK constraint in the table:
        action TEXT CHECK(action IN ('ok','viewed_details')) NOT NULL
    """
    OK = 'ok'
    VIEWED_DETAILS = 'viewed_details'


class ChangeType(StrEnum):
    """Edit types recorded in the history_log table (Audit Log).

    ⚠️ Values must match exactly the CHECK constraint in the table:
        change_type TEXT CHECK(change_type IN ('UPDATE','INSERT','DELETE','IMPORT')) NOT NULL
    """
    UPDATE = 'UPDATE'
    INSERT = 'INSERT'
    DELETE = 'DELETE'
    IMPORT = 'IMPORT'