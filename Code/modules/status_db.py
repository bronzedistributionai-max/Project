"""CRUD for the status_types table — case status types.

Manages reference statuses (ongoing, CLOSED, N/A, Registered) that control
who is monitored via is_monitored and how they are displayed via color_hex and sort_order.

Usage:
    status_db.insert_defaults()                    # on first run
    statuses = status_db.get_all()                 # to populate dropdown
    s = status_db.get_by_name('Ongoing')           # case-insensitive
    new_id = status_db.add('Under Review')         # new status
    status_db.update(1, color_hex='#FF0000')       # partial update
    status_db.delete(5)                            # delete (if no linked cases)
"""

import logging
import sqlite3

from modules.database import get_connection
from utils.exceptions import DatabaseError

logger = logging.getLogger(__name__)


def _publish_statuses_changed() -> None:
    """Publish STATUSES_CHANGED after any mutation — lazy import avoids circular dependency."""
    try:
        from utils import event_bus
        from utils.setting_keys import Events
        event_bus.publish(Events.STATUSES_CHANGED)
    except Exception as exc:
        logger.warning('_publish_statuses_changed failed: %s', exc)


def get_all() -> list[dict]:
    """Returns all statuses ordered by sort_order.

    Returns:
        List of dicts, each containing:
        id, name, color_hex, is_monitored, sort_order, created_at.
        Empty list if no statuses exist.
    """
    conn = get_connection()
    rows = conn.execute(
        'SELECT id, name, color_hex, is_monitored, sort_order, created_at '
        'FROM status_types ORDER BY sort_order'
    ).fetchall()
    return [dict(row) for row in rows]


def get_by_id(status_id: int) -> dict | None:
    """Returns a single status by ID.

    Args:
        status_id: Status identifier.

    Returns:
        dict with status fields, or None if not found.
    """
    conn = get_connection()
    row = conn.execute(
        'SELECT id, name, color_hex, is_monitored, sort_order, created_at '
        'FROM status_types WHERE id = ?', (status_id,)
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def get_by_name(name: str) -> dict | None:
    """Searches for a status by name (case-insensitive).

    Designed for import: import_validator searches for 'Ongoing' while DB
    contains 'ongoing' — the search finds the match.

    Args:
        name: Status name to search for.

    Returns:
        dict with status fields (with the original stored name), or None.
    """
    conn = get_connection()
    row = conn.execute(
        'SELECT id, name, color_hex, is_monitored, sort_order, created_at '
        'FROM status_types WHERE LOWER(name) = LOWER(?)', (name,)
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def add(name: str, color_hex: str = '#AAAAAA',
        is_monitored: int = 1, sort_order: int = 99) -> int:
    """Adds a new status and returns the id.

    Args:
        name: Status name (must be unique and non-empty).
        color_hex: Hex color for display (default gray).
        is_monitored: 1 = monitored, 0 = not (default 1).
        sort_order: Display order (default 99 = at the end).

    Returns:
        id of the new status.

    Raises:
        DatabaseError: If the name is empty or duplicate.
    """
    stripped = name.strip()
    if not stripped:
        raise DatabaseError('Status name cannot be empty')

    # Case-insensitive duplicate check — the UNIQUE constraint is binary,
    # so 'Ongoing' and 'ONGOING' would both insert. Check explicitly first.
    existing = get_by_name(stripped)
    if existing:
        raise DatabaseError(f"This status already exists: '{existing['name']}'")

    # Batch 04 / Snake.md 2.5: honour the "one critical section"
    # invariant — all writers take write_lock. RLock is reentrant.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            cursor = conn.execute(
                'INSERT INTO status_types (name, color_hex, is_monitored, sort_order) '
                'VALUES (?, ?, ?, ?)',
                (stripped, color_hex, is_monitored, sort_order)
            )
            conn.commit()
            logger.info("Status type added: '%s' (id=%d)", stripped, cursor.lastrowid)
            _publish_statuses_changed()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            conn.rollback()
            raise DatabaseError(f"This status already exists: '{stripped}'")
        except Exception:
            # F-014 fix: rollback on non-IntegrityError failures (disk full,
            # locked, etc.) so the connection is left in a clean state.
            conn.rollback()
            raise


def update(status_id: int, name: str | None = None,
           color_hex: str | None = None,
           is_monitored: int | None = None,
           sort_order: int | None = None) -> None:
    """Updates only the specified status fields (None fields remain unchanged).

    Args:
        status_id: Status identifier.
        name: New name (optional).
        color_hex: New color (optional).
        is_monitored: New monitoring state (optional).
        sort_order: New order (optional).
    """
    fields: list[str] = []
    values: list = []

    if name is not None:
        trimmed_name = name.strip()
        if not trimmed_name:
            raise DatabaseError('Status name cannot be empty')
        
        existing = get_by_name(trimmed_name)
        if existing and existing['id'] != status_id:
            raise DatabaseError(f"A status with this name already exists: '{trimmed_name}'")

        fields.append('name = ?')
        values.append(trimmed_name)
    if color_hex is not None:
        fields.append('color_hex = ?')
        values.append(color_hex)
    if is_monitored is not None:
        fields.append('is_monitored = ?')
        values.append(is_monitored)
    if sort_order is not None:
        fields.append('sort_order = ?')
        values.append(sort_order)

    if not fields:
        return

    values.append(status_id)
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute(
                f"UPDATE status_types SET {', '.join(fields)} WHERE id = ?",
                values
            )
            conn.commit()
            _publish_statuses_changed()
        except sqlite3.IntegrityError:
            conn.rollback()
            raise DatabaseError(f"A status with this name already exists")
        except Exception:
            conn.rollback()
            raise


def delete(status_id: int) -> None:
    """Deletes a status after confirming no linked cases exist.

    Uses BEGIN IMMEDIATE to make the existence check and the delete atomic,
    eliminating the TOCTOU race between SELECT COUNT and DELETE.
    IntegrityError from the FK constraint is caught as a safety net and
    converted to a clear DatabaseError.

    Args:
        status_id: Status identifier.

    Raises:
        DatabaseError: If the status is linked to cases.
    """
    # Batch 04 / Snake.md 2.5 + 2.15: write_lock + split counts so the
    # user sees "N live cases" vs "K soft-deleted cases (retry after
    # purge)" instead of a confusing combined total.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')

            # NOTE (Patch 1, #20): soft-deleted rows STILL block the delete —
            # restoring a case to a status that has since been removed would
            # leave a dangling status_id. But we report the two populations
            # separately so the user understands whether they need to
            # manually re-assign (live) or just wait for the purge (tombstones).
            live_count = conn.execute(
                'SELECT COUNT(*) FROM cases '
                'WHERE status_id = ? AND deleted_at IS NULL',
                (status_id,),
            ).fetchone()[0]
            deleted_count = conn.execute(
                'SELECT COUNT(*) FROM cases '
                'WHERE status_id = ? AND deleted_at IS NOT NULL',
                (status_id,),
            ).fetchone()[0]

            if live_count > 0:
                conn.rollback()
                raise DatabaseError(
                    f'Cannot delete: {live_count} live case(s) still use '
                    f'this status. Re-assign them to another status first.'
                )
            if deleted_count > 0:
                conn.rollback()
                raise DatabaseError(
                    f'Cannot delete yet: {deleted_count} recently-deleted '
                    f"case(s) still reference this status in the Undo "
                    f"window. Retry after the 30-day retention purge "
                    f"removes them."
                )

            conn.execute('DELETE FROM status_types WHERE id = ?', (status_id,))
            conn.commit()
            logger.info('Status type deleted: id=%d', status_id)
            _publish_statuses_changed()

        except DatabaseError:
            raise
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise DatabaseError(
                'Cannot delete: status is still linked to cases'
            ) from exc
        except Exception as exc:
            logger.error(
                'status_db.delete: unexpected error for id=%d: %s',
                status_id, exc, exc_info=True,
            )
            conn.rollback()
            raise


def insert_defaults() -> None:
    """Inserts the four initial statuses on first run.

    Uses INSERT OR IGNORE to avoid overwriting user modifications.
    Must be called after database.initialize() and settings_db.insert_defaults().
    """
    defaults = [
        ('Ongoing',    '#2196F3', 1, 1),
        ('CLOSED',     '#9E9E9E', 0, 2),
        ('N/A',        '#FF9800', 0, 3),
        ('Registered', '#4CAF50', 0, 4),
    ]

    # DB-04 FIX (2026-04-17): acquire write_lock before writing.
    # Usually this runs once at boot before workers, but if a client RPC
    # lands during boot (server role) the unprotected write races the
    # dispatcher's own write_lock-protected path.
    from utils import write_lock as _wl
    with _wl.write_lock:
        conn = get_connection()
        try:
            conn.executemany(
                'INSERT OR IGNORE INTO status_types (name, color_hex, is_monitored, sort_order) '
                'VALUES (?, ?, ?, ?)',
                defaults
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    logger.info('Default status types ensured (%d entries)', len(defaults))