"""One-time cleanup: drop all non-essential columns from the cases table.

Run this once to remove stale columns left over from previous imports when
the cases table is already empty (or when you intentionally want to reset
the schema to only the essential columns).

Usage (from the Trademark project root):

    python -m scripts.cleanup_orphan_columns
"""

import logging
import sys

logging.basicConfig(level=logging.INFO, format='%(levelname)s | %(name)s | %(message)s')
logger = logging.getLogger('cleanup_orphan_columns')


def main() -> int:
    from modules import column_meta_db
    from modules.database import get_connection

    conn = get_connection()
    row_count = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
    if row_count > 0:
        print(f'Refusing to run: cases table still has {row_count} rows.')
        print('This script only runs on an empty table to avoid data loss.')
        return 1

    before = [r['column_name'] for r in conn.execute(
        'SELECT column_name FROM column_meta WHERE essential_role IS NULL'
    ).fetchall()]
    if not before:
        print('No non-essential columns to remove. Nothing to do.')
        return 0

    print(f'About to drop {len(before)} non-essential columns:')
    for c in before:
        print(f'  - {c}')
    answer = input('Proceed? [y/N]: ').strip().lower()
    if answer != 'y':
        print('Aborted.')
        return 1

    removed = column_meta_db.delete_non_essential_columns()
    print(f'Removed {len(removed)} columns.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
