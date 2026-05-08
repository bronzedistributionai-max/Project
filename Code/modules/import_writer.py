"""
modules/import_writer.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Write import results to DB in batched transactions.

Last file in the three-part import chain:
    excel_importer → import_validator → import_writer (this file)

Receives ImportReport from import_validator.validate() and executes it in DB:
    • Backup before writing (conn.backup → pre_import_*.db)
    • Process rows in batches (size from IMPORT_BATCH_SIZE setting, default 1000)
    • Single outer BEGIN IMMEDIATE … COMMIT wraps ALL batches (atomic, CR-01)
    • Report progress via optional callback after each batch
    • publish Events.IMPORT_COMPLETED (protected by try/except — after all batches)

⚠️ Documented exceptions to the "no SQL outside _db.py" principle:
    This file writes SQL directly via conn.execute() into status_types,
    cases, and history_log. Reason: the functions in *_db.py perform
    their own commit — they cannot be used inside an external transaction.
    All operations within a batch are inside a single BEGIN IMMEDIATE ... COMMIT.

⚠️ Atomicity (CR-01):
    The entire import runs inside a single BEGIN IMMEDIATE ... COMMIT.
    If any batch fails — or the user cancels — the whole transaction is
    rolled back and zero rows are written. A pre-import backup is still
    taken as a second line of defence. The per-batch loop exists only
    for progress reporting and memory locality, not for transaction
    boundaries.

Public interface elements:
    class WriteResult  — dataclass write result
    def write(report, on_duplicate, progress_callback) → WriteResult

Internal functions (prefixed with _):
    _create_backup(conn) → str
    _resolve_status_id(row, cache, conn) → int | None
    _prepare_insert_fields(row, status_id) → dict
    _prepare_update_fields(row, status_id) → dict
    _write_new_batch(rows, conn, cache) → tuple[int, int]
    _write_dup_batch(rows, on_duplicate, conn, cache) → tuple[int, int]
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from modules import database
from modules.database import is_fts_error as _is_fts_error, rebuild_fts_index
from modules.import_validator import ImportReport
from utils.helpers import BACKUPS_DIR
from utils.setting_keys import ChangeType, SystemKeys

# Backward-compatible import — _ALLOWED_CASE_FIELDS is now a callable
from modules.cases_db import _ALLOWED_CASE_FIELDS as _get_allowed_fields_fn

logger = logging.getLogger(__name__)

_STATUS_NAME_PATTERN = re.compile(r'^[\w\s\-\u0600-\u06FF]+$', re.UNICODE)
_SAFE_COL_NAME = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')

def _clean_status_name(name: str) -> str | None:
    """Cleans and validates a new status name before insertion.
    
    Removes leading/trailing spaces.
    Rejects names longer than 100 characters.
    Rejects names containing characters other than letters, numbers, spaces, hyphens, and Arabic characters.
    """
    cleaned = name.strip()
    if not cleaned or len(cleaned) > 100:
        return None
    # F-15: reject embedded NULL bytes and other control chars that some
    # SQLite drivers truncate silently — would corrupt the status table.
    if any(ord(c) < 0x20 for c in cleaned):
        return None
    if _STATUS_NAME_PATTERN.match(cleaned):
        return cleaned
    return None

# ──────────────────────────────────────────────────────────────────────────────
# Internal constants
# ──────────────────────────────────────────────────────────────────────────────

# Dynamic whitelist: loaded from column_meta_db via cases_db.
# v17: every helper that ultimately resolves a column name now accepts
# a ``scope`` argument so an import can target a specific workspace
# even when the active UI tab is the other one. ``None`` keeps the
# historical behaviour (active scope) for backward compatibility.
def _get_allowed_fields(scope: str | None = None) -> frozenset[str]:
    return _get_allowed_fields_fn(scope)


def _get_duplicate_key_fields(scope: str | None = None) -> frozenset[str]:
    """Return the set of DB column names that form the duplicate key.

    Based on essential roles: trademark_name, app_no, country.
    Uses centralized defaults from column_meta_db.ESSENTIAL_ROLE_DEFAULTS.
    """
    from modules.column_meta_db import get_column_for_role_safe
    return frozenset({
        get_column_for_role_safe('trademark_name', scope),
        get_column_for_role_safe('app_no', scope),
        get_column_for_role_safe('country', scope),
    })

def _get_trademark_col(scope: str | None = None) -> str:
    """Return the DB column name for the trademark_name essential role."""
    from modules.column_meta_db import get_column_for_role_safe
    return get_column_for_role_safe('trademark_name', scope)

def _get_deadline_col(scope: str | None = None) -> str:
    """Return the DB column name for the deadline essential role."""
    from modules.column_meta_db import get_column_for_role_safe
    return get_column_for_role_safe('deadline', scope)


# Deadline normalization (CF-02, M-02) — shared with cases_db via utils.date_utils.
# The module-level alias keeps existing call sites (_normalize_deadline(...)) unchanged.
from utils.date_utils import normalize_deadline_field as _normalize_deadline


# Default color for new statuses — neutral gray
_DEFAULT_STATUS_COLOR = '#AAAAAA'

# Default batch size — used when setting is not found
_DEFAULT_BATCH_SIZE = 1000


# ──────────────────────────────────────────────────────────────────────────────
# Result data structure
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class WriteResult:
    """Result of the DB write operation — returned to import_window after COMMIT.

    Fields:
        inserted:       Number of new cases successfully inserted.
        updated:        Number of updated cases (duplicates with on_duplicate='update').
        skipped:        Number of ignored cases (duplicates with 'skip'
                        + internal duplicates within the file).
        statuses_added: Number of new statuses added to status_types.
        backup_path:    Path to the backup file ('' if not created).
    """

    inserted: int
    updated: int
    skipped: int
    statuses_added: int
    backup_path: str


class ImportFailedError(Exception):
    """Raised when an atomic import fails — zero rows were written (CR-01).

    Because the whole import runs inside a single BEGIN IMMEDIATE…COMMIT,
    any failure mid-import triggers a ROLLBACK and nothing persists. The
    pre-import backup path is carried for messaging only (the DB is already
    in its pre-import state, no restore needed).
    """

    def __init__(self, message: str, backup_path: str, cause: Exception) -> None:
        super().__init__(message)
        self.backup_path = backup_path
        self.__cause__ = cause


# Backwards-compatible alias — older callers may reference PartialImportError.
PartialImportError = ImportFailedError


# ──────────────────────────────────────────────────────────────────────────────
# Internal helper functions
# ──────────────────────────────────────────────────────────────────────────────

class BackupRequiredError(Exception):
    """Raised when both primary and fallback pre-import backups failed.

    F-38 fix (2026-04-19) — restores the docstring contract that the
    legacy F-010 silent-warning path violated. An import without a backup
    has no rollback path; any data corruption introduced by the import
    becomes permanent. The user must resolve the underlying issue
    (disk space, AV exclusions, ACL) and retry.

    Attributes:
        primary_error: str representation of the BACKUPS_DIR failure.
        fallback_error: str representation of the %TEMP% fallback failure.
    """

    def __init__(self, primary_error: str, fallback_error: str) -> None:
        self.primary_error = primary_error
        self.fallback_error = fallback_error
        super().__init__(
            f"Pre-import backup failed in both locations:\n"
            f"  Primary: {primary_error}\n"
            f"  Fallback: {fallback_error}\n"
            f"Resolve disk space / AV exclusions and retry. Import refused "
            f"to prevent data loss without a rollback path."
        )


def _do_atomic_backup(
    conn: sqlite3.Connection,
    backups_dir: Path,
) -> str:
    """Internal: write an atomic DB backup into ``backups_dir``.

    Used by ``_create_backup`` for both the primary and fallback layers.
    Raises any exception encountered (caller decides whether to retry,
    fall back, or surface).

    Returns:
        str: Full path to the created backup file.
    """
    from utils.date_utils import utc_filename_stamp
    timestamp = utc_filename_stamp()
    filename = f'pre_import_{timestamp}.db'
    backup_path = backups_dir / filename
    tmp_path = backup_path.with_suffix(backup_path.suffix + '.tmp')

    backup_path.parent.mkdir(parents=True, exist_ok=True)

    # Drop a stale tmp from a previous crashed run.
    if tmp_path.exists():
        try:
            tmp_path.unlink()
        except Exception:
            pass

    try:
        dst = sqlite3.connect(str(tmp_path))
        try:
            conn.backup(dst)
            row = dst.execute('PRAGMA integrity_check').fetchone()
            if not row or row[0] != 'ok':
                raise RuntimeError(
                    f'Backup integrity check failed: '
                    f'{row[0] if row else "no result"}'
                )
        finally:
            dst.close()
        import os as _os
        _os.replace(str(tmp_path), str(backup_path))
    except Exception:
        # F-17: Windows handle linger — retry unlink with short backoff.
        import time as _time
        for _attempt in range(5):
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
                break
            except Exception:
                _time.sleep(0.05 * (_attempt + 1))
        # Sweep aged *.tmp orphans so a recurring failure does not bloat
        # the backup directory.
        try:
            import time as _t
            _now = _t.time()
            for _orphan in backups_dir.glob('pre_import_*.db.tmp'):
                try:
                    if _now - _orphan.stat().st_mtime > 600:
                        _orphan.unlink()
                except Exception:
                    pass
        except Exception:
            pass
        raise

    return str(backup_path)


def _create_backup(conn: sqlite3.Connection) -> str:
    """Creates an atomic DB backup before the write operation.

    Uses sqlite3.Connection.backup() which guarantees a consistent copy
    even with other open connections (WAL mode safe).

    F-38 fix (2026-04-19) — two-layer backup with fail-fast on full
    failure, replacing the legacy F-010 silent-warning path that violated
    the documented "No backup = no import" contract:

        Layer 1 — primary BACKUPS_DIR.
        Layer 2 — fallback to %TEMP%/TrademarkMonitor_backup_fallback
                  on primary failure (publishes BACKUP_FALLBACK_USED so
                  the UI can surface a non-blocking warning).
        On layer-2 failure — raises BackupRequiredError. Pre-fix: silent
        warning + ``return ''`` left the user without rollback while
        still committing the import.

    The v2.1-spec layer-3 escalation dialog (typed CONFIRM NO BACKUP)
    is intentionally deferred to a follow-up PR — it requires
    cross-thread Qt marshalling that exceeds the audit hard PR-size
    limit. Layer 2 absorbs the common-case failure (BACKUPS_DIR full)
    so escalation rarely fires in practice.

    Args:
        conn: The current database connection. Must be in read mode
              (before BEGIN IMMEDIATE) for backup() to work correctly.

    Returns:
        str: Full path to the created backup file (in primary OR fallback
             location).

    Raises:
        BackupRequiredError: When both primary and fallback locations fail.
    """
    primary_dir = Path(BACKUPS_DIR)

    # ── Layer 1 — primary BACKUPS_DIR ──────────────────────────────────
    try:
        result = _do_atomic_backup(conn, primary_dir)
    except Exception as primary_exc:
        logger.warning(
            "Primary backup at %s failed: %s. Trying fallback location.",
            primary_dir, primary_exc,
        )

        # ── Layer 2 — %TEMP% fallback ──────────────────────────────────
        import tempfile
        fallback_dir = (
            Path(tempfile.gettempdir()) / 'TrademarkMonitor_backup_fallback'
        )
        try:
            result = _do_atomic_backup(conn, fallback_dir)
        except Exception as fallback_exc:
            logger.error(
                "Fallback backup at %s also failed: %s. Refusing import.",
                fallback_dir, fallback_exc,
            )
            raise BackupRequiredError(
                primary_error=str(primary_exc),
                fallback_error=str(fallback_exc),
            ) from fallback_exc

        # Layer 2 succeeded — surface a non-blocking warning so the
        # operator notices the primary location needs attention.
        logger.warning(
            "Backup written to FALLBACK location %s (primary %s failed). "
            "Resolve the primary location issue at your convenience.",
            result, primary_dir,
        )
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(Events.BACKUP_FALLBACK_USED, {
                'fallback_path': result,
                'primary_error': str(primary_exc),
            })
        except Exception as bus_exc:
            logger.debug(
                "event_bus.publish(BACKUP_FALLBACK_USED) failed (non-fatal): %s",
                bus_exc,
            )

    backup_path = Path(result)
    logger.info('Backup created (atomic): %s', backup_path)

    # Clean up old import backups (keep only MAX_BACKUPS)
    try:
        from utils.helpers import cleanup_backups
        from modules import settings_db
        from utils.setting_keys import SystemKeys
        max_n = settings_db.get_int(SystemKeys.MAX_BACKUPS)
        cleanup_backups('pre_import_', max_n=max_n)
        # F-17: also sweep any stranded *.tmp orphans from past runs.
        try:
            for _orphan in Path(BACKUPS_DIR).glob('pre_import_*.db.tmp'):
                try:
                    _orphan.unlink()
                except Exception:
                    pass
        except Exception:
            pass
    except Exception as exc:
        # M-2: cleanup failure must not block the import, but we MUST log it
        # — silently swallowing meant disk-fill bugs were invisible.
        logger.warning('pre_import backup cleanup failed: %s', exc, exc_info=True)

    return str(backup_path)


def _resolve_status_id(
    row: dict,
    new_statuses_cache: dict[str, int],
    conn: sqlite3.Connection,
) -> int | None:
    """Converts status information in row to an actual status_id valid for DB.

    Handles three cases:
    1. status_id exists (from import_validator._split_status) → returns it directly.
    2. _unmatched_status_name exists → adds the status to status_types
       (or takes it from cache if already added) → returns new id.
    3. Neither status_id nor _unmatched_status_name → returns None.

    ⚠️ Writes SQL directly (INSERT INTO status_types) because status_db.add()
    performs its own commit — it cannot be used inside an external transaction.

    Args:
        row: Row dict from ImportReport.new[] or ImportReport.duplicate[].
        new_statuses_cache: Temporary cache {name_lower: status_id} accumulated
                            across all rows to prevent duplicate INSERT for the same status.
        conn: DB connection — to execute INSERT inside the same transaction.

    Returns:
        int: The actual status_id, or None if no status exists.
    """
    # ── Case 1: validator found a match with status_types ─────────────
    existing_id = row.get('status_id')
    if existing_id is not None:
        return existing_id

    # ── Case 2: new status not yet added ─────────────────────────────
    unmatched = row.get('_unmatched_status_name')
    if unmatched and str(unmatched).strip():
        candidate = str(unmatched).strip()
        valid_name = _clean_status_name(candidate)
        
        if not valid_name:
            logger.warning(
                "Invalid status name '%s' – skipping insertion.",
                candidate
            )
            # F-020 fix: record the dropped status so the caller can
            # surface it in WriteResult.warnings.
            row['_dropped_status_name'] = candidate
            return None

        key = valid_name.lower()

        # cache hit → same status was added from a previous row
        if key in new_statuses_cache:
            return new_statuses_cache[key]

        # Case-insensitive lookup first — prevents creating duplicates that
        # differ only in case (e.g. "ongoing" vs "Ongoing"). The UNIQUE
        # constraint on status_types.name is binary, so INSERT OR IGNORE
        # would not catch case-only differences.
        existing_row = conn.execute(
            'SELECT id FROM status_types WHERE LOWER(name) = LOWER(?)', (valid_name,)
        ).fetchone()
        if existing_row:
            new_id = existing_row[0]
            new_statuses_cache[key] = new_id
            return new_id

        # No existing match — INSERT inside the same transaction
        # ⚠️ Do not call status_db.add() as it performs its own commit
        conn.execute(
            'INSERT OR IGNORE INTO status_types (name, color_hex) VALUES (?, ?)',
            (valid_name, _DEFAULT_STATUS_COLOR),
        )
        # ME-4: Always re-SELECT for the canonical id rather than relying
        # on ``cursor.lastrowid``. After ``INSERT OR IGNORE`` the
        # ``lastrowid`` semantics differ across SQLite/sqlite3 versions
        # (some return 0 when the IGNORE branch fires, others return the
        # rowid that *would* have been used). A re-SELECT is unambiguous
        # and works whether the row was just inserted by us, was
        # inserted by a concurrent transaction, or already existed under
        # a slightly different case that we missed above.
        row_result = conn.execute(
            'SELECT id FROM status_types WHERE name = ?', (valid_name,)
        ).fetchone()
        new_id = row_result[0] if row_result else None
        if new_id is not None:
            new_statuses_cache[key] = new_id
            logger.info('Status resolved inside transaction: "%s" → id=%d', valid_name, new_id)
        return new_id

    # ── Case 3: no status ─────────────────────────────────────────────
    return None


def _validate_row_before_write(fields: dict, tm_col: str, deadline_col: str) -> str | None:
    """Secondary validation before DB write — catches issues the validator may have missed.

    This is a defense-in-depth check. The primary validation happens in
    import_validator.validate(). This function catches edge cases where
    data may have been corrupted between validation and writing.

    Args:
        fields: Prepared fields dict (after filtering).
        tm_col: Trademark column name.
        deadline_col: Deadline column name.

    Returns:
        None if valid, or a string describing the problem.
    """
    # Trademark name must not be empty
    tm_value = fields.get(tm_col)
    if tm_col in fields and (not tm_value or not str(tm_value).strip()):
        return f'{tm_col} is empty'

    # exp_date_is_na consistency: if deadline is None, exp_date_is_na must be 1
    if deadline_col in fields and 'exp_date_is_na' in fields:
        dl_val = fields.get(deadline_col)
        na_val = fields.get('exp_date_is_na')
        if dl_val is None and not na_val:
            return f'{deadline_col} is None but exp_date_is_na is not set'
        if na_val and dl_val is not None:
            return f'{deadline_col} has a value but exp_date_is_na=1'

    return None


def _prepare_insert_fields(
    row: dict, status_id: int | None, allowed: frozenset[str],
) -> dict:
    """Prepare INSERT fields from row — filter internal and disallowed fields.

    Filtering:
    - Ignores fields starting with '_' (internal fields like _existing_case_id).
    - Ignores 'status_id' from row (takes it from parameter after _resolve_status_id).
    - Ignores any field not in allowed (SQL injection protection).
    - Adds status_id from parameter if not None.

    Args:
        row: Row dict.
        status_id: Resolved status_id from _resolve_status_id (or None).
        allowed: Pre-computed allowed fields whitelist (from _get_allowed_fields).

    Returns:
        dict: Fields ready for INSERT {field_name: value}.
    """
    fields: dict = {}
    for key, value in row.items():
        if key.startswith('_'):
            continue  # Internal fields
        if key == 'status_id':
            continue  # Added manually from parameter
        if key not in allowed:
            continue  # Unknown field — safely ignored
        fields[key] = value

    # Resolved status_id — added only if present
    if status_id is not None:
        fields['status_id'] = status_id

    return fields


def _prepare_update_fields(
    row: dict, status_id: int | None,
    allowed: frozenset[str], dup_keys: frozenset[str],
) -> dict:
    """Prepare UPDATE fields from row — excluding the duplicate key.

    Same logic as _prepare_insert_fields + excluding duplicate key fields
    (essential role columns: trademark_name, app_no, country) because they
    are the duplicate key — updating them makes no sense.

    Args:
        row: Row dict from ImportReport.duplicate[].
        status_id: Resolved status_id from _resolve_status_id (or None).
        allowed: Pre-computed allowed fields whitelist.
        dup_keys: Pre-computed duplicate key fields to exclude.

    Returns:
        dict: Fields ready for UPDATE {field_name: value}.
              May be empty if all fields are duplicate key or internal.
    """
    fields: dict = {}
    for key, value in row.items():
        if key.startswith('_'):
            continue
        if key == 'status_id':
            continue
        if key in dup_keys:
            continue  # Do not update the duplicate key
        if key not in allowed:
            continue
        fields[key] = value

    if status_id is not None:
        fields['status_id'] = status_id

    return fields


# ──────────────────────────────────────────────────────────────────────────────
# Single public function
# ──────────────────────────────────────────────────────────────────────────────

def _write_new_batch(
    rows: list[dict],
    conn: sqlite3.Connection,
    new_statuses_cache: dict[str, int],
    *,
    allowed: frozenset[str],
    tm_col: str,
    deadline_col: str,
    scope: str,
) -> tuple[int, int]:
    """Insert a batch of new rows inside an active transaction.

    Args:
        allowed: Pre-computed allowed fields whitelist.
        tm_col: Pre-resolved trademark column name.
        deadline_col: Pre-resolved deadline column name.

    Returns:
        (inserted_count, skipped_count)
    """
    inserted = 0
    skipped = 0
    for row in rows:
        tm_value = row.get(tm_col)
        if not tm_value or not str(tm_value).strip():
            logger.warning('write: row with empty %s in report.new — skipped', tm_col)
            skipped += 1
            continue

        status_id = _resolve_status_id(row, new_statuses_cache, conn)
        # F-020 fix: surface dropped status names as warnings
        _dropped = row.pop('_dropped_status_name', None)
        if _dropped:
            logger.warning(
                "Row status '%s' could not be resolved — imported without status.",
                _dropped,
            )
        fields = _prepare_insert_fields(row, status_id, allowed)

        if not fields.get(tm_col):
            logger.warning('write: fields after preparation do not contain %s — skipped', tm_col)
            skipped += 1
            continue

        # Secondary validation — defense-in-depth
        validation_error = _validate_row_before_write(fields, tm_col, deadline_col)
        if validation_error:
            logger.warning('write: secondary validation failed — %s — skipped', validation_error)
            skipped += 1
            continue

        # Normalize deadline to ISO format (CF-02) — ensures julianday() works on reads
        _normalize_deadline(fields, deadline_col)

        # Defense-in-depth: validate column names before SQL interpolation
        unsafe = [k for k in fields if not _SAFE_COL_NAME.match(k)]
        if unsafe:
            logger.warning('write: unsafe column names %s in row — skipped', unsafe)
            skipped += 1
            continue
        # v16: stamp the workspace scope onto every inserted row.
        fields_with_scope = dict(fields)
        fields_with_scope['scope'] = scope
        # F-13: freeze the iteration order once so columns and values
        # cannot drift if a future change mutates the dict between the
        # column-build and the value-build steps.
        items = list(fields_with_scope.items())
        columns = ', '.join(f'"{k}"' for k, _ in items)
        placeholders = ', '.join('?' for _ in items)
        cursor = conn.execute(
            f'INSERT INTO cases ({columns}) VALUES ({placeholders})',
            tuple(v for _, v in items),
        )
        case_id = cursor.lastrowid

        conn.execute(
            'INSERT INTO history_log '
            '(case_id, field_name, old_value, new_value, change_type) '
            'VALUES (?, ?, ?, ?, ?)',
            (case_id, '*', None,
             f'Import new case: {str(fields.get(tm_col, ""))}',
             ChangeType.IMPORT),
        )
        inserted += 1
    return inserted, skipped


def _write_dup_batch(
    rows: list[dict],
    on_duplicate: str,
    conn: sqlite3.Connection,
    new_statuses_cache: dict[str, int],
    *,
    allowed: frozenset[str],
    dup_keys: frozenset[str],
    tm_col: str,
    deadline_col: str,
) -> tuple[int, int]:
    """Process a batch of duplicate rows inside an active transaction.

    Args:
        allowed: Pre-computed allowed fields whitelist.
        dup_keys: Pre-computed duplicate key fields to exclude from updates.
        tm_col: Pre-resolved trademark column name.
        deadline_col: Pre-resolved deadline column name.

    Returns:
        (updated_count, skipped_count)
    """
    updated = 0
    skipped = 0

    # Pre-fetch all versions in batches to avoid N+1 SELECT per duplicate row.
    ids_to_fetch = [
        r['_existing_case_id'] for r in rows
        if '_duplicate_of_row' not in r
        and on_duplicate != 'skip'
        and r.get('_existing_case_id') is not None
    ]
    version_map: dict[int, int] = {}
    for i in range(0, len(ids_to_fetch), 500):
        batch_ids = ids_to_fetch[i:i + 500]
        placeholders = ','.join('?' for _ in batch_ids)
        # Patch 1 (#20): soft-deleted rows are invisible to the duplicate
        # path, so a legitimate re-import of a case that was soft-deleted
        # lands as a fresh INSERT instead of an UPDATE against a ghost.
        for vrow in conn.execute(
            f'SELECT id, version FROM cases '
            f'WHERE id IN ({placeholders}) AND deleted_at IS NULL',
            batch_ids,
        ).fetchall():
            version_map[vrow[0]] = vrow[1] if vrow[1] is not None else 0

    for row in rows:
        if '_duplicate_of_row' in row:
            skipped += 1
            continue
        if on_duplicate == 'skip':
            skipped += 1
            continue

        existing_id = row.get('_existing_case_id')
        if existing_id is None:
            logger.warning('write: duplicate row without _existing_case_id — skipped')
            skipped += 1
            continue

        status_id = _resolve_status_id(row, new_statuses_cache, conn)
        fields = _prepare_update_fields(row, status_id, allowed, dup_keys)

        if not fields:
            skipped += 1
            continue

        # Secondary validation — defense-in-depth
        validation_error = _validate_row_before_write(fields, tm_col, deadline_col)
        if validation_error:
            logger.warning('write: secondary validation on update failed — %s — skipped', validation_error)
            skipped += 1
            continue

        # Normalize deadline to ISO format (CF-02) — ensures julianday() works on reads
        _normalize_deadline(fields, deadline_col)

        if existing_id not in version_map:
            logger.warning('write: case id=%s not found — skipped', existing_id)
            skipped += 1
            continue

        current_version = version_map[existing_id]
        # Defense-in-depth: validate column names before SQL interpolation
        unsafe = [k for k in fields if not _SAFE_COL_NAME.match(k)]
        if unsafe:
            logger.warning('write: unsafe column names %s in update — skipped', unsafe)
            skipped += 1
            continue
        # F-13: freeze the iteration order once so the SET column list
        # cannot desync from the value tuple if a future change mutates
        # the dict between the two iterations.
        _upd_items = list(fields.items())
        set_clause = ', '.join(f'"{k}" = ?' for k, _ in _upd_items)
        # F-018 hardening (2026-04-22): ``AND deleted_at IS NULL``
        # matches the sibling predicate in
        # ``cases_db.batch_update_field`` (Batch 01 / Snake.md 2.2)
        # and the F-011 fix in ``mark_notified_batch``. Under the
        # current design, ``_run_import_atomically`` holds
        # ``BEGIN IMMEDIATE`` across every ``_write_dup_batch`` call
        # AND the RPC dispatcher holds ``write_lock`` around the
        # entire ``import_writer.write``, so a concurrent soft-delete
        # cannot land between the ``version_map`` prefetch (which
        # already filters ``deleted_at IS NULL``) and this UPDATE.
        # Without the predicate here, any future refactor that
        # splits the transaction per batch, removes the RPC lock
        # wrap, or adds a direct caller that bypasses the outer
        # ``BEGIN IMMEDIATE`` would silently reintroduce the
        # tombstone race (because ``delete_case`` /
        # ``delete_cases_batch`` do NOT bump ``version``, so a
        # tombstoned row still matches ``id = ? AND version = ?``).
        # The predicate makes rowcount drop to 0 on a tombstone,
        # triggering the existing skip branch below.
        cursor = conn.execute(
            f'UPDATE cases SET {set_clause}, version = version + 1 '
            f'WHERE id = ? AND version = ? AND deleted_at IS NULL',
            (*(v for _, v in _upd_items), existing_id, current_version),
        )

        if cursor.rowcount == 0:
            # F-018: after the predicate above, rowcount==0 now
            # covers three cases:
            #   1. version conflict (another writer bumped version)
            #   2. tombstone race (row soft-deleted between fetch
            #      and this UPDATE)
            #   3. row hard-deleted (extremely rare — would require
            #      ``purge_old_deletions`` running mid-import,
            #      prevented by the outer BEGIN IMMEDIATE)
            # All three resolve to "skip this row" — the functional
            # handling is identical, so a single log line covers
            # both diagnoses without an extra SELECT probe.
            logger.warning(
                'write: case id=%s no longer available for update '
                '(version conflict OR soft-deleted between fetch '
                'and update) — skipped',
                existing_id,
            )
            skipped += 1
            continue

        trademark_name = row.get(tm_col, str(existing_id))
        conn.execute(
            'INSERT INTO history_log '
            '(case_id, field_name, old_value, new_value, change_type) '
            'VALUES (?, ?, ?, ?, ?)',
            (existing_id, '*', None,
             f'Update from import: {trademark_name}',
             ChangeType.IMPORT),
        )
        updated += 1
    return updated, skipped


def write(
    report: ImportReport,
    on_duplicate: str = 'skip',
    progress_callback: Callable[[int, int], None] | None = None,
    cancel_event: 'threading.Event | None' = None,
    deferred_date_cols: list[str] | None = None,
    *,
    scope: str | None = None,
) -> WriteResult:
    """Write import results to DB atomically (CR-01).

    The entire import runs inside a single BEGIN IMMEDIATE ... COMMIT.
    Any failure — or a user cancel — triggers a ROLLBACK and leaves the
    database exactly as it was before the call. A pre-import backup is
    still created as a defensive second line.

    Batching is preserved ONLY for progress reporting and memory locality
    (we do not keep the whole row list pinned) — batches do NOT create
    their own transactions.

    FTS recovery: if an FTS5 trigger error occurs mid-import, the whole
    transaction is rolled back, the FTS index is rebuilt, and the import
    is retried once. If it fails again, ImportFailedError is raised.

    Args:
        report: ImportReport from import_validator.validate().
        on_duplicate: 'skip' (default) or 'update'.
        progress_callback: Optional callback(processed, total) called after
                           each batch — used by import_window for progress bar.
        cancel_event: Optional threading.Event — if set, import stops cleanly
                      and the whole transaction is rolled back (nothing written).
        deferred_date_cols: Optional list of column names whose column_type
                            should be updated to 'date' in column_meta.

    Returns:
        WriteResult: Operation statistics with backup path. When cancelled,
                     all counts are 0.

    Raises:
        ImportFailedError: Import failed — zero rows were written.
    """
    # ══════════════════════════════════════════════════════════════════
    # Stage 0: Initial check
    # ══════════════════════════════════════════════════════════════════
    if not report.new and not report.duplicate:
        logger.info('write: nothing to write — empty report')
        return WriteResult(inserted=0, updated=0, skipped=0,
                           statuses_added=0, backup_path='')

    # F-020 (2026-04-24): fixable date-parse failures MUST NOT be
    # silently committed. ``import_validator._process_date_field``
    # demotes unparseable deadlines into ``fixable_items`` — the row
    # stays in ``report.new`` / ``report.duplicate`` with the date
    # cleared to ``None`` and ``exp_date_is_na=1``. Without this guard
    # the row got written as a legitimate-looking "no deadline" case,
    # losing the user's original input and suppressing future
    # notifications. The UI's Step 2 also gates Confirm Import on the
    # same condition (see ``import_window._show_step_2``), but we
    # enforce it HERE too so any non-UI caller (RPC, tests, future
    # import sources) gets the same contract.
    if getattr(report, 'fixable_items', None):
        _n = len(report.fixable_items)
        _samples = ', '.join(
            f'row {it.display_row_num} {it.field_name}={it.original_value!r}'
            for it in report.fixable_items[:3]
        )
        raise ImportFailedError(
            f'Import refused: {_n} row(s) have unresolved date-parse '
            f'failures that would otherwise be committed as "no '
            f'deadline" (exp_date_is_na=1). Open the "Needs fixing" '
            f'inspector to either correct each value or explicitly '
            f'mark it as N/A, then retry. First few: {_samples}.',
            backup_path='',
            cause=None,
        )

    # v16: resolve the workspace scope this import targets. Validation
    # already used the same scope to fetch existing keys; we now stamp it
    # on every inserted row so they appear in the right tab.
    from modules.database import VALID_SCOPES, DEFAULT_SCOPE
    # F-005 audit fix: require explicit scope to prevent mismatch between
    # the scope used during validation and the scope used during write.
    # The caller (import_window / api_client) must always pass the scope
    # that was captured at validation time.
    if scope is None:
        logger.warning(
            'write() called without explicit scope — falling back to '
            'active scope. This is deprecated; always pass scope explicitly.',
        )
        try:
            from utils import app_state
            _resolved_scope = app_state.get_active_scope()
        except Exception:
            _resolved_scope = DEFAULT_SCOPE
    else:
        _resolved_scope = scope
    if _resolved_scope not in VALID_SCOPES:
        raise ImportFailedError(
            f'invalid import scope: {_resolved_scope!r}',
            backup_path='', cause=ValueError('invalid scope'),
        )

    # ══════════════════════════════════════════════════════════════════
    # Stage 1: Read batch size setting + Backup
    # ══════════════════════════════════════════════════════════════════
    from modules import settings_db
    # L-03: clamp — a zero or negative setting would produce an infinite loop
    # (range with step 0) or flip batching into "one commit per row".
    _raw_bs = settings_db.get_int(SystemKeys.IMPORT_BATCH_SIZE) or _DEFAULT_BATCH_SIZE
    batch_size = max(1, min(int(_raw_bs), 10000))

    conn = database.get_connection()
    # F-38 patch (2026-04-19): translate BackupRequiredError into an
    # ImportFailedError with a user-actionable message. Pre-patch:
    # BackupRequiredError bubbled up to ``import_writer.write``'s outer
    # caller (UI / RPC dispatch) which surfaced a generic "Import failed"
    # — the user had no clue that the cause was disk space / AV / ACL.
    # The translation preserves the original exception via ``__cause__``
    # for diagnostics while giving the user a concrete next step.
    try:
        backup_path = _create_backup(conn)
    except BackupRequiredError as backup_exc:
        raise ImportFailedError(
            f'Pre-import backup failed in BOTH primary and fallback '
            f'locations. Import refused to prevent data loss without a '
            f'rollback path. Resolve the underlying issue (free disk '
            f'space, exclude TrademarkMonitor from antivirus real-time '
            f'scan, or fix folder permissions) and retry.\n\n'
            f'Technical details: {backup_exc}',
            backup_path='',
            cause=backup_exc,
        ) from backup_exc

    # H-6: deferred column_meta updates are NOT applied here. They were
    # previously committed before the atomic import ran, which meant a
    # failed/cancelled import would leave column_meta permanently mutated
    # (column_type='date') even though no rows were written. They are now
    # applied only after the import commits successfully (see Stage 3).

    # ══════════════════════════════════════════════════════════════════
    # Stage 2: Atomic write — single outer transaction (CR-01)
    # ══════════════════════════════════════════════════════════════════
    total_rows = len(report.new) + len(report.duplicate)

    # Pre-compute lookups once for the entire write (avoids per-row overhead).
    # Prefer the snapshot frozen by import_validator.validate() so the writer
    # uses exactly the same role→column mapping the user saw during analyze.
    # If the snapshot is missing (legacy callers / tests), fall back to a
    # fresh lookup. If a snapshot IS present we also verify column_meta has
    # not been invalidated since capture — a mismatch means an essential
    # role was reassigned mid-flight and the import would otherwise write
    # rows into the wrong column silently.
    _snapshot = getattr(report, 'essential_mapping_snapshot', None)
    _snapshot_gen = getattr(report, 'cache_generation_at_capture', None)
    if _snapshot is not None and _snapshot_gen is not None:
        try:
            from modules import column_meta_db as _cmdb_check
            # IMP-02 FIX (2026-04-17): read the generation counter under
            # the same lock that guards its mutation
            # (``column_meta_db._cache_lock``). Without this, a concurrent
            # ``set_essential_role`` could increment the counter between
            # the analyze phase's capture and this comparison, and because
            # Python integers are referenced by pointer the comparison
            # might see a pre-increment value on one CPU while another
            # reader sees the post-increment value — making the guard
            # effectively nondeterministic under heavy concurrency. The
            # lock acquisition is microseconds long.
            with _cmdb_check._cache_lock:
                _current_gen = _cmdb_check._cache_generation
            if _current_gen != _snapshot_gen:
                raise ImportFailedError(
                    'Column metadata changed between analyze and write — '
                    'import aborted to prevent writing rows into the wrong '
                    'column. Database is unchanged. Please re-open the import '
                    'window and start over.'
                    + (f' Backup at: {backup_path}' if backup_path else ''),
                    backup_path=backup_path or '',
                    cause=RuntimeError('column_meta cache generation mismatch'),
                )
        except ImportFailedError:
            raise
        except Exception as exc:
            logger.debug('write: cache generation check skipped: %s', exc)
        # F-005: when falling back to a live lookup (snapshot was missing
        # one of the role keys), pass _resolved_scope so the writer reads
        # the TARGET workspace's metadata, not the active workspace's.
        from modules.column_meta_db import get_column_for_role_safe as _gc
        _tm_col = _snapshot.get('trademark_name') or _gc('trademark_name', _resolved_scope)
        _deadline_col = _snapshot.get('deadline') or _gc('deadline', _resolved_scope)
        _dup_keys = frozenset({
            _snapshot.get('trademark_name') or _gc('trademark_name', _resolved_scope),
            _snapshot.get('app_no') or _gc('app_no', _resolved_scope),
            _snapshot.get('country') or _gc('country', _resolved_scope),
        })
    else:
        # F-005: legacy / test fallback path also reads from the target
        # scope. Without this, an import targeted at a non-active
        # workspace would resolve trademark/deadline/dup_keys against
        # the wrong workspace and silently corrupt classification.
        _tm_col = _get_trademark_col(_resolved_scope)
        _deadline_col = _get_deadline_col(_resolved_scope)
        _dup_keys = _get_duplicate_key_fields(_resolved_scope)
    # F-005: the field whitelist must come from the TARGET workspace too,
    # otherwise _prepare_insert_fields silently drops every column that
    # exists in the target's column_meta but not the active one.
    _allowed = _get_allowed_fields(_resolved_scope)

    def _run_import_atomically() -> tuple[int, int, int, int]:
        """Execute the entire import inside one BEGIN IMMEDIATE…COMMIT.

        Returns (inserted, updated, skipped, statuses_added) on success.
        On cancel, the transaction is rolled back and (0, 0, 0, 0) is
        returned. On error, the transaction is rolled back and the
        exception is re-raised for the outer retry/failure handler.
        """
        inserted = 0
        updated = 0
        skipped = 0
        processed = 0
        new_statuses_cache: dict[str, int] = {}
        cancelled = False

        conn.execute('BEGIN IMMEDIATE')
        try:
            # ── New rows ────────────────────────────────────────────
            for batch_start in range(0, len(report.new), batch_size):
                if cancel_event is not None and cancel_event.is_set():
                    logger.info(
                        'write: cancelled by user after %d processed rows — '
                        'rolling back entire import',
                        processed,
                    )
                    cancelled = True
                    break
                batch = report.new[batch_start:batch_start + batch_size]
                b_ins, b_skip = _write_new_batch(
                    batch, conn, new_statuses_cache,
                    allowed=_allowed, tm_col=_tm_col, deadline_col=_deadline_col,
                    scope=_resolved_scope,
                )
                inserted += b_ins
                skipped += b_skip
                processed += len(batch)
                if progress_callback:
                    try:
                        progress_callback(processed, total_rows)
                    except Exception:
                        pass

            # ── Duplicate rows ──────────────────────────────────────
            if not cancelled:
                for batch_start in range(0, len(report.duplicate), batch_size):
                    if cancel_event is not None and cancel_event.is_set():
                        logger.info(
                            'write: cancelled by user after %d processed rows — '
                            'rolling back entire import',
                            processed,
                        )
                        cancelled = True
                        break
                    batch = report.duplicate[batch_start:batch_start + batch_size]
                    b_upd, b_skip = _write_dup_batch(
                        batch, on_duplicate, conn, new_statuses_cache,
                        allowed=_allowed, dup_keys=_dup_keys,
                        tm_col=_tm_col, deadline_col=_deadline_col,
                    )
                    updated += b_upd
                    skipped += b_skip
                    processed += len(batch)
                    if progress_callback:
                        try:
                            progress_callback(processed, total_rows)
                        except Exception:
                            pass
        except Exception:
            # Any failure → roll back the whole transaction.
            try:
                conn.rollback()
            except Exception:
                pass
            raise

        if cancelled:
            try:
                conn.rollback()
            except Exception:
                pass
            return (0, 0, 0, 0)

        conn.commit()
        return (inserted, updated, skipped, len(new_statuses_cache))

    # ── Run the atomic import with one-shot FTS retry ──────────────
    try:
        inserted, updated, skipped, statuses_added = _run_import_atomically()
    except sqlite3.OperationalError as exc:
        if _is_fts_error(exc):
            logger.warning(
                'write: FTS5 trigger failed during import — rebuilding index '
                'and retrying the entire import once: %s',
                exc,
            )
            try:
                rebuild_fts_index()
            except Exception as rb_exc:
                raise ImportFailedError(
                    f'Import failed (FTS index rebuild also failed). '
                    f'Database is unchanged. Backup at: {backup_path}',
                    backup_path=backup_path, cause=rb_exc,
                ) from rb_exc
            try:
                inserted, updated, skipped, statuses_added = _run_import_atomically()
            except Exception as retry_exc:
                raise ImportFailedError(
                    f'Import failed on retry after FTS rebuild. '
                    f'Database is unchanged.'
                    + (f' Backup at: {backup_path}' if backup_path else ''),
                    backup_path=backup_path or '', cause=retry_exc,
                ) from retry_exc
        else:
            raise ImportFailedError(
                f'Import failed — database is unchanged.'
                + (f' Backup at: {backup_path}' if backup_path else ''),
                backup_path=backup_path or '', cause=exc,
            ) from exc
    except Exception as exc:
        raise ImportFailedError(
            f'Import failed — database is unchanged.'
            + (f' Backup at: {backup_path}' if backup_path else ''),
            backup_path=backup_path or '', cause=exc,
        ) from exc

    logger.info(
        'write: %d inserted | %d updated | %d skipped | %d new statuses | '
        'batch_size=%d | atomic',
        inserted, updated, skipped, statuses_added, batch_size,
    )

    # H-6: apply deferred column_meta updates after we reach the
    # post-commit block. This code path is only reached when the
    # transaction either committed successfully OR was cleanly
    # cancelled by the user — hard failures raise ImportFailedError
    # and never get here.
    #
    # IW-01 FIX (2026-04-17): apply deferred column types even when
    # zero rows landed (clean cancel, or a commit where every row was
    # a duplicate). The previous ``(inserted > 0 or updated > 0)``
    # guard trapped users in a loop: cancel an import → column_meta
    # still says ``text`` → validator rejects the same dates again on
    # the next open → cancel again. The deferred type is a COLUMN-LEVEL
    # schema decision the user made during analysis; it should be
    # persisted regardless of whether any rows were ultimately written.
    # F-005: deferred date-type updates target the IMPORT scope, not the
    # active scope, so a cross-workspace import flips the date type on
    # the right metadata row.
    if deferred_date_cols:
        from modules import column_meta_db
        for col_name in deferred_date_cols:
            try:
                column_meta_db.update_column_type(col_name, 'date', scope=_resolved_scope)
                logger.info('write: applied deferred date type for column: %s', col_name)
            except Exception as exc:
                logger.warning('write: failed to update column type for %s: %s', col_name, exc)
        try:
            column_meta_db.refresh_cache(_resolved_scope)
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════════════
    # Stage 3: publish (after all batches — protected by try/except)
    # ══════════════════════════════════════════════════════════════════
    result = WriteResult(
        inserted=inserted,
        updated=updated,
        skipped=skipped,
        statuses_added=statuses_added,
        backup_path=backup_path,
    )

    # NOTE: event_bus.publish(Events.IMPORT_COMPLETED) is intentionally NOT
    # called here.  write() runs inside a QThread whose event loop is not
    # active, so QTimer.singleShot scheduled by event_bus would never fire.
    # The caller (_ImportWriteWorker → _on_done on the main thread) is
    # responsible for publishing the event.

    return result