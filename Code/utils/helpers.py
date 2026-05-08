"""
utils/helpers.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Path management + backup file cleanup.

Intentionally framework-independent:
    This file is in utils/ and must not import any UI framework.
    All dialog code lives in ui/dialog_service.py — call it directly from
    main.py or any ui/ file.
═════════════════════════════════════════════════════════════════════════════
"""

import os
import sys
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

APP_NAME: str = 'TrademarkMonitor'


def get_base_dir() -> Path:
    """
    Returns the base directory of the application: %LOCALAPPDATA%/TrademarkMonitor/

    Unified path policy (2026-04-18): both frozen (.exe) and dev-mode
    (python main.py) use the same LOCALAPPDATA location. Prior dev-mode
    forked to the project folder and caused DB divergence — the user
    ran surgery against LOCALAPPDATA while the running Python process
    read a stale project-folder DB. One canonical path, one DB.
    """
    local_app_data = os.environ.get('LOCALAPPDATA')
    if local_app_data:
        base_dir = Path(local_app_data) / APP_NAME
    else:
        base_dir = Path.home() / 'AppData' / 'Local' / APP_NAME
    # F-11: do NOT mkdir here — ensure_dirs() handles it at startup.
    return base_dir


BASE_DIR: Path = get_base_dir()
DATA_DIR: Path = BASE_DIR / 'data'
DB_PATH: Path = DATA_DIR / 'app.db'
BACKUPS_DIR: Path = DATA_DIR / 'backups'
CASE_FILES_DIR: Path = DATA_DIR / 'case_files'
STAGING_DIR: Path = DATA_DIR / '_staging'  # R2-11: shared upload staging root

class DataDirectoryError(RuntimeError):
    """Raised by :func:`ensure_dirs` when a required data directory cannot
    be created. Carries the failing path in ``path`` and the original OS
    exception in ``__cause__`` so the caller can present a precise,
    actionable error message to the operator — ``LOCALAPPDATA`` redirected
    to a read-only overlay (WDAG / Sandbox / group policy) and
    ``mkdir`` raising ``PermissionError`` are meaningfully different from
    ``ENOSPC`` on a full disk, and the UI should say so.

    Carries its own class (not a generic ``OSError``) so the startup path
    can branch on it specifically: every OTHER ``OSError`` from later
    code paths should surface through normal error handling, but THIS
    one means "cannot even set up the working tree" and must abort
    startup before the app does anything else destructive.
    """

    def __init__(self, path: Path, original: BaseException) -> None:
        super().__init__(
            f'Failed to create required directory: {path} — '
            f'{type(original).__name__}: {original}'
        )
        self.path = path


def ensure_dirs() -> None:
    """Create required data directories. Called once from main() at startup.

    ─────────────────────────────────────────────────────────────────────
    F-002 FIX (2026-04-22) — fail-loud instead of fail-silent
    ─────────────────────────────────────────────────────────────────────
    Pre-fix behaviour: one broad ``try/except Exception`` wrapped all
    five ``mkdir`` calls, logged the failure, and returned normally.
    Callers (only ``main()``) wrapped it in their own ``try/except`` as
    if it were fatal — but that wrapper ALSO only logged and continued.
    Net effect: the promise "ensure" was a lie; a partial directory tree
    would silently propagate through to ``database.initialize`` /
    ``file_manager.copy_attachment`` / ``upload_staging.stage_for_upload``,
    each of which surfaces the SAME root cause (``mkdir`` failed) behind
    a confusing downstream error message ("unable to open database file",
    "staging not configured", etc.). The original signal is lost.

    Post-fix behaviour: each ``mkdir`` runs in its OWN try-block so the
    exception handler can attribute failure to a specific path, wrap it
    in a dedicated ``DataDirectoryError`` (preserving ``__cause__``), and
    re-raise. The caller — ``main()`` — branches on this class and
    aborts startup with a user-visible fatal error before any database
    or Qt work begins.

    Why per-path try-blocks (not one broad ``try``): the existing code's
    one ``try`` already rendered any ``mkdir`` failure as "something in
    data-dir setup failed" — the operator had to cross-reference the
    exception message with the source to know which path broke. Splitting
    the try-blocks lets us attribute failure to exactly one of the five
    paths without losing any information.

    Why a custom ``DataDirectoryError`` (not passthrough ``OSError``):
    ``main`` needs to distinguish this specific failure from every OTHER
    OSError that later startup steps might raise (sqlite3 on a read-only
    DB, Qt on a missing font, …). A named exception with a documented
    ``path`` attribute keeps the caller's branch readable.
    """
    for path in (BASE_DIR, DATA_DIR, BACKUPS_DIR, CASE_FILES_DIR, STAGING_DIR):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            # Emit a loud stderr breadcrumb BEFORE raising — in frozen
            # builds with ``console=False`` the user may not see stderr
            # at all, but a tech-support session that redirected stderr
            # to a file gets a searchable marker. ``[STARTUP ERROR]``
            # matches the pre-fix prefix so existing log-aggregation
            # filters continue to match.
            if sys.stderr is not None:
                print(
                    f'[STARTUP ERROR] Failed to create {path}: '
                    f'{type(exc).__name__}: {exc}',
                    file=sys.stderr,
                )
            logger.critical(
                'ensure_dirs: failed to create %s: %s',
                path, exc, exc_info=True,
            )
            raise DataDirectoryError(path, exc) from exc


# ensure_dirs() is called from main() at startup (main.py).
# Removed the module-level call to avoid side effects on import.


# ── Backup cleanup ────────────────────────────────────────────────────────

_DEFAULT_MAX_BACKUPS: int = 5
# Default used when caller doesn't specify max_n.
# Must match the default in settings_db.insert_defaults()
# (SystemKeys.MAX_BACKUPS default = '5').


def cleanup_backups(prefix: str, max_n: int = _DEFAULT_MAX_BACKUPS) -> None:
    """Delete old backup files for a given prefix, keeping only max_n.

    Each backup type has its own prefix:
        - 'app_backup_'    → manual backups from Settings window
        - 'manual_backup_' → manual backups from System Tray
        - 'pre_import_'    → automatic backups before Excel import

    Args:
        prefix: Filename prefix to match (e.g. 'manual_backup_').
        max_n:  Maximum number of backups to keep. Defaults to
                _DEFAULT_MAX_BACKUPS (5). Caller should pass
                settings_db.get_int(SystemKeys.MAX_BACKUPS) if
                the user-configured value is desired.

    Design note:
        max_n is accepted as a parameter (not read from settings_db
        internally) to avoid a circular import:
            helpers → settings_db → database → helpers
        The caller already has access to settings_db and can pass
        the correct value directly.
    """
    if max_n < 1:
        logger.warning(
            'cleanup_backups: invalid max_n=%d — using default %d',
            max_n, _DEFAULT_MAX_BACKUPS,
        )
        max_n = _DEFAULT_MAX_BACKUPS
    try:
        backups = sorted(
            BACKUPS_DIR.glob(f'{prefix}*.db'),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old in backups[max_n:]:
            try:
                old.unlink()
                logger.info('Deleted old backup: %s', old.name)
            except Exception as del_exc:
                logger.warning('cleanup_backups: failed to delete %s: %s', old.name, del_exc)
    except Exception as exc:
        logger.warning('cleanup_backups(%s) failed: %s', prefix, exc)
