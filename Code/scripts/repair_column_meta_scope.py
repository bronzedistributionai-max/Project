"""Repair column_meta rows that point to non-existent physical columns.

Background
----------
The first version of the v17 migration seeded the 'law' scope with
hardcoded defaults (``mark_text`` / ``exp_date``) instead of cloning
the actual columns from the user's customized 'trademarks' scope.
For users whose physical ``cases`` table no longer has those names
(e.g. they were renamed via Excel import to ``trademark`` /
``deadline``), the law scope now references columns that simply do
not exist on the cases table — and any insert into the law workspace
fails with::

    OperationalError: table cases has no column named mark_text

This script:

  1. Lists every column_meta row whose ``column_name`` is missing
     from the physical cases table.
  2. For each such row in a non-trademarks scope, looks up the same
     ``essential_role`` in the trademarks scope and rewrites the
     ``column_name`` to the value used there. The trademarks scope
     is always treated as the source of truth because the physical
     columns were created in that workspace.
  3. Drops broken rows that have no essential role to repair from
     (they cannot be salvaged automatically — the user can re-add
     custom columns through the UI).

Read-modify-write — takes a backup before any change.

Usage
-----
    python scripts/repair_column_meta_scope.py            # interactive
    python scripts/repair_column_meta_scope.py --apply    # skip prompt
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.helpers import DB_PATH  # noqa: E402


def _bar(title: str) -> None:
    print()
    print('=' * 70)
    print(f' {title}')
    print('=' * 70)


def _backup(db_path: Path) -> Path:
    """Make a timestamped copy of the DB before modifying it."""
    ts = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    backup_path = db_path.parent / f'pre_repair_{ts}.db'
    shutil.copy2(db_path, backup_path)
    return backup_path


def main() -> int:
    if not DB_PATH.exists():
        print(f'[FAIL] DB file not found: {DB_PATH}')
        return 1

    print(f'Database: {DB_PATH}')

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    # ── 1. Sanity: column_meta must have a scope column ─────────
    cm_cols = {r[1] for r in conn.execute('PRAGMA table_info(column_meta)').fetchall()}
    if 'scope' not in cm_cols:
        print('[FAIL] column_meta does not have a scope column. '
              'Run the application once so v17 migration completes, '
              'then re-run this script.')
        return 2

    # ── 2. Snapshot physical columns of cases ───────────────────
    physical = {r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
    print(f'cases table has {len(physical)} physical columns')

    # ── 3. Find broken column_meta rows ─────────────────────────
    broken = conn.execute(
        'SELECT id, scope, column_name, display_name, essential_role '
        'FROM column_meta ORDER BY scope, sort_order'
    ).fetchall()
    broken = [r for r in broken if r['column_name'] not in physical]

    _bar('Broken rows (column_name missing from cases table)')
    if not broken:
        print('[OK] No broken rows. Nothing to repair.')
        return 0

    for r in broken:
        role = f"  role={r['essential_role']}" if r['essential_role'] else ''
        print(
            f"  id={r['id']:<5} scope={r['scope']:<11} "
            f"column_name={r['column_name']!r:<20}"
            f"  display={r['display_name']!r}{role}"
        )

    # ── 4. Build the repair plan ────────────────────────────────
    _bar('Repair plan')
    # For every broken row with an essential_role, look up the same
    # role inside the 'trademarks' scope and use *its* column_name.
    tm_role_map: dict[str, str] = {}
    for r in conn.execute(
        "SELECT essential_role, column_name FROM column_meta "
        "WHERE scope = 'trademarks' AND essential_role IS NOT NULL"
    ).fetchall():
        if r['column_name'] in physical:
            tm_role_map[r['essential_role']] = r['column_name']

    print('Trademarks essential mapping (source of truth):')
    for role, name in tm_role_map.items():
        print(f"  {role:<20} -> {name}")
    print()

    # Action tuple: (action, broken_row, new_name, transfer_role_to_id)
    # transfer_role_to_id is set when DELETE_DUP needs to also assign
    # the essential_role to the surviving row, which would otherwise
    # have no role at all and leave the workspace without (e.g.) a
    # trademark_name column.
    actions: list[tuple[str, sqlite3.Row, str | None, int | None]] = []
    for r in broken:
        role = r['essential_role']
        if role and role in tm_role_map:
            new_name = tm_role_map[role]
            existing = conn.execute(
                'SELECT id, essential_role FROM column_meta '
                'WHERE scope = ? AND column_name = ?',
                (r['scope'], new_name),
            ).fetchone()
            if existing and existing['id'] != r['id']:
                # The surviving row already exists. If it has no role,
                # transfer the broken row's role onto it before deleting
                # the broken one, otherwise the workspace would lose
                # this essential mapping entirely.
                transfer = existing['id'] if existing['essential_role'] is None else None
                actions.append(('DELETE_DUP', r, new_name, transfer))
            else:
                actions.append(('REWRITE', r, new_name, None))
        else:
            # No role to anchor on -> drop the row entirely.
            actions.append(('DROP', r, None, None))

    for action, r, new_name, transfer_id in actions:
        if action == 'REWRITE':
            print(
                f"  REWRITE  scope={r['scope']:<11} "
                f"id={r['id']:<5} {r['column_name']!r} -> {new_name!r}"
            )
        elif action == 'DELETE_DUP':
            extra = ''
            if transfer_id is not None:
                extra = f"  + TRANSFER role={r['essential_role']!r} to id={transfer_id}"
            print(
                f"  DELETE   scope={r['scope']:<11} id={r['id']:<5} "
                f"{r['column_name']!r}  (duplicate of an existing row){extra}"
            )
        else:
            print(
                f"  DROP     scope={r['scope']:<11} id={r['id']:<5} "
                f"{r['column_name']!r}  (no essential_role to repair from)"
            )

    # ── 5. Confirm + apply ──────────────────────────────────────
    _bar('Apply')
    apply = '--apply' in sys.argv
    if not apply:
        print('Add --apply to actually run these changes.')
        print('A timestamped backup will be created before any modification.')
        return 0

    backup_path = _backup(DB_PATH)
    print(f'Backup written to: {backup_path}')

    try:
        conn.execute('BEGIN IMMEDIATE')
        for action, r, new_name, transfer_id in actions:
            if action == 'REWRITE':
                conn.execute(
                    'UPDATE column_meta SET column_name = ? WHERE id = ?',
                    (new_name, r['id']),
                )
            elif action == 'DELETE_DUP':
                # Transfer the essential_role to the surviving row
                # FIRST, while it is still safe to do so without
                # triggering the partial-unique-index that forbids two
                # rows holding the same role within one scope.
                if transfer_id is not None:
                    conn.execute(
                        'UPDATE column_meta SET essential_role = NULL '
                        'WHERE id = ?',
                        (r['id'],),
                    )
                    conn.execute(
                        'UPDATE column_meta SET essential_role = ? '
                        'WHERE id = ?',
                        (r['essential_role'], transfer_id),
                    )
                conn.execute(
                    'DELETE FROM column_meta WHERE id = ?',
                    (r['id'],),
                )
            elif action == 'DROP':
                conn.execute(
                    'DELETE FROM column_meta WHERE id = ?',
                    (r['id'],),
                )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        print(f'[FAIL] repair failed: {exc}')
        print(f'Restore from backup: {backup_path}')
        return 3

    print(f'[OK] Applied {len(actions)} change(s). column_meta is now consistent.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
