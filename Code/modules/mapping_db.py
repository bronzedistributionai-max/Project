"""Save and retrieve Excel file column mappings to application fields.

Saves the last mapping used by the user in import_window, so when the
import window is opened again the dropdowns are filled automatically without remapping.

Usage:
    mapping = mapping_db.load_mapping()          # → {'Trademark Name': 'trademark', ...}
    mapping_db.save_all({'TM': 'trademark', 'Due Date': 'deadline'})
    mapping_db.clear_mapping()
"""

import logging

from modules.database import get_connection

logger = logging.getLogger(__name__)


def save_mapping(excel_column: str, app_field: str) -> None:
    """Saves an Excel column → app field mapping. Updates if the column already exists.

    Uses INSERT OR REPLACE because the user may change the mapping of an
    existing column — we want to overwrite the old mapping.

    Args:
        excel_column: Column name in Excel.
        app_field: Field name in the application.
    """
    # Batch 04 / Snake.md 2.5: writer takes write_lock (RLock, reentrant).
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute(
                'INSERT OR REPLACE INTO column_mappings (excel_column, app_field) '
                'VALUES (?, ?)',
                (excel_column, app_field)
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def load_mapping() -> dict[str, str]:
    """Loads all saved mappings.

    Returns:
        dict {excel_column: app_field}, or empty dict if no mappings exist.
    """
    conn = get_connection()
    rows = conn.execute(
        'SELECT excel_column, app_field FROM column_mappings'
    ).fetchall()
    return {row['excel_column']: row['app_field'] for row in rows}


def save_all(mapping: dict[str, str]) -> None:
    """Clears all mappings and saves the new ones in a single batch.

    Deletes first then inserts — because a new Excel file may contain columns
    completely different from the previous file. Old mappings must be removed.
    Ignores empty values (None or '') — a column without a mapping means the user intentionally ignored it.

    Args:
        mapping: dict {excel_column: app_field}.
    """
    # Batch 04 / Snake.md 2.5: batch write also takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('DELETE FROM column_mappings')
            for excel_col, app_field in mapping.items():
                if app_field:
                    conn.execute(
                        'INSERT INTO column_mappings (excel_column, app_field) '
                        'VALUES (?, ?)',
                        (excel_col, app_field)
                    )
            conn.commit()
            logger.info('Column mapping saved (%d entries)', len(mapping))
        except Exception:
            conn.rollback()
            raise


def clear_mapping() -> None:
    """Clears all saved mappings.

    Useful for a "reset mapping" button or for tests.
    """
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            conn.execute('DELETE FROM column_mappings')
            conn.commit()
        except Exception:
            conn.rollback()
            raise