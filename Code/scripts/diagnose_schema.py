"""Diagnostic helper for the "table cases has no column named mark_text" error.

Run from the project root:
    python scripts/diagnose_schema.py

Prints:
    1. The current PRAGMA user_version (schema version).
    2. Every column physically present on the ``cases`` table.
    3. Every row in ``column_meta`` grouped by scope.
    4. Whether the cases table has the essential physical columns.
    5. The SQL definition of any FTS triggers / unique indexes that
       reference ``mark_text``.

Read-only — does NOT modify the database.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

# Resolve the live application database the same way the app does so
# the script can be run without arguments.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.helpers import DB_PATH  # noqa: E402


def _bar(title: str) -> None:
    print()
    print('=' * 70)
    print(f' {title}')
    print('=' * 70)


def main() -> int:
    if not DB_PATH.exists():
        print(f'[FAIL] DB file not found: {DB_PATH}')
        return 1

    print(f'Database: {DB_PATH}')
    print(f'Size:     {DB_PATH.stat().st_size / 1024:.1f} KB')

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    # ── 1. Schema version ─────────────────────────────────────────
    _bar('1) Schema version')
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    print(f'PRAGMA user_version = {version}')
    if version < 17:
        print('[WARN]  v17 migration has NOT yet run on this database.')
    else:
        print('[OK] v17 migration applied.')

    # ── 2. Physical columns of the cases table ───────────────────
    _bar('2) Physical columns of cases table')
    rows = conn.execute('PRAGMA table_info(cases)').fetchall()
    if not rows:
        print('[FAIL] cases table does not exist!')
        return 2
    print(f'{len(rows)} columns:')
    for r in rows:
        nn = 'NOT NULL' if r['notnull'] else ''
        dflt = f"DEFAULT={r['dflt_value']}" if r['dflt_value'] is not None else ''
        print(f"  - {r['name']:<28} {r['type']:<12} {nn:<10} {dflt}")

    physical_names = {r['name'] for r in rows}
    has_mark_text = 'mark_text' in physical_names
    print()
    if has_mark_text:
        print("[OK] 'mark_text' IS present physically.")
    else:
        print("[FAIL] 'mark_text' is MISSING from the cases table.")
        print('   This is the root cause of the import error.')

    # ── 3. column_meta rows grouped by scope ─────────────────────
    _bar('3) column_meta rows')
    try:
        meta_rows = conn.execute(
            'SELECT scope, column_name, display_name, essential_role '
            'FROM column_meta ORDER BY scope, sort_order'
        ).fetchall()
    except sqlite3.OperationalError as exc:
        print(f'[WARN]  column_meta query failed: {exc}')
        print('   The table may pre-date v17 (no scope column yet).')
        meta_rows = conn.execute(
            'SELECT NULL as scope, column_name, display_name, essential_role '
            'FROM column_meta ORDER BY column_name'
        ).fetchall()

    by_scope: dict[str, list] = {}
    for r in meta_rows:
        by_scope.setdefault(r['scope'] or '(no scope)', []).append(r)

    for scope, rows_in_scope in by_scope.items():
        print(f'\n  scope = {scope!r}  ({len(rows_in_scope)} rows)')
        for r in rows_in_scope:
            role = f"  [role={r['essential_role']}]" if r['essential_role'] else ''
            print(f"    - {r['column_name']:<28} {r['display_name']!r:<30}{role}")

    # ── 4. Essential columns sanity check ────────────────────────
    _bar('4) Essential physical columns sanity check')
    essentials = ['mark_text', 'exp_date', 'status_id', 'exp_date_is_na', 'scope']
    for col in essentials:
        mark = '[OK]' if col in physical_names else '[FAIL] MISSING'
        print(f'  {mark}  {col}')

    # ── 5. Triggers / indexes referencing mark_text ──────────────
    _bar('5) Schema objects referencing mark_text')
    objects = conn.execute(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE sql LIKE '%mark_text%' "
        "ORDER BY type, name"
    ).fetchall()
    if not objects:
        print('  (none)')
    else:
        for o in objects:
            print(f"\n  [{o['type']}] {o['name']}")
            print(f"  {o['sql']}")

    # ── 6. Diagnosis summary ─────────────────────────────────────
    _bar('6) Diagnosis')
    if not has_mark_text:
        print('The cases table does NOT have mark_text physically.')
        print('Possible causes:')
        print('  a) An older schema migration did not run (check version above).')
        print('  b) The column was manually dropped via SQL.')
        print('  c) A legacy v8->v9 rename failed and the new table was')
        print('     created without copying mark_text.')
        print()
        print('Recommended fix:')
        print('  1. Backup the database.')
        print('  2. Run: ALTER TABLE cases ADD COLUMN mark_text TEXT;')
        print('  3. Restart the application — v9+ logic will fill in defaults.')
    elif has_mark_text and version >= 17:
        print('mark_text exists physically. The error must be coming from a')
        print('different code path. Please share:')
        print('  - The exact step you took before the error appeared.')
        print('  - The contents of ``logs/app.log`` after the failed import.')
        print('  - The output above so I can correlate.')
    else:
        print('Run the application once so the migration to v17 completes,')
        print('then try the import again.')

    return 0


if __name__ == '__main__':
    sys.exit(main())
