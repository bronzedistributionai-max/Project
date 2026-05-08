"""scripts/diagnose_import_columns.py
============================================================================
Diagnostic for: "after Excel import, only essential columns appear in the
main table — where did the extra Excel columns go?"

Answers these questions, in order:

  1. Did the extra columns actually land in column_meta?
  2. Is is_visible = 1 on each one?
  3. Is there a workspace mismatch (column registered in scope A but
     the user is viewing scope B)?
  4. Is the row physically present on the ``cases`` table?
  5. Are there orphans in either direction (meta without physical, or
     physical without meta)?

Run from a shell where the .exe is NOT currently writing to the DB:

  cd C:\\Users\\Aliodeh\\Desktop\\GO\\TradeM\\Trademark
  python scripts\\diagnose_import_columns.py

Optionally pass an explicit DB path:

  python scripts\\diagnose_import_columns.py "C:\\path\\to\\app.db"

The script opens the DB read-only; it never writes.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

# Windows console default codepage (cp1252) cannot encode the box-drawing
# characters used below. Force UTF-8 on stdout so the output renders
# correctly in cmd.exe / PowerShell. No-op on platforms that already use UTF-8.
try:
    sys.stdout.reconfigure(encoding='utf-8')  # type: ignore[attr-defined]
except (AttributeError, OSError):
    pass


# ─── DB path ────────────────────────────────────────────────────────────────

def _default_db_path() -> Path:
    """Match utils.helpers.get_base_dir() exactly so dev/exe agree."""
    local = os.environ.get('LOCALAPPDATA')
    base = Path(local) / 'TrademarkMonitor' if local else (
        Path.home() / 'AppData' / 'Local' / 'TrademarkMonitor'
    )
    return base / 'data' / 'app.db'


def _open_readonly(db_path: Path) -> sqlite3.Connection:
    """Open the DB in read-only mode using a URI so a running .exe
    cannot be disturbed and no accidental writes can leak."""
    if not db_path.exists():
        raise SystemExit(f'DB not found at: {db_path}')
    uri = f'file:{db_path.as_posix()}?mode=ro'
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


# ─── Helpers ────────────────────────────────────────────────────────────────

def _has_column(conn: sqlite3.Connection, table: str, col: str) -> bool:
    rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    return any(r['name'] == col for r in rows)


def _physical_cases_columns(conn: sqlite3.Connection) -> list[str]:
    return [r['name'] for r in conn.execute('PRAGMA table_info(cases)').fetchall()]


def _scope_aware(conn: sqlite3.Connection) -> bool:
    """Schema v17+ added ``scope`` to column_meta. Older DBs don't have it."""
    return _has_column(conn, 'column_meta', 'scope')


def _read_active_scope(conn: sqlite3.Connection) -> str | None:
    """Best-effort read of the user's last active workspace.

    Stored in ``settings`` table by ``utils.app_state.set_active_scope``.
    Returns None if the row is absent (legacy DB, never set).
    """
    try:
        r = conn.execute(
            "SELECT value FROM settings WHERE key = 'active_scope'"
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    return r['value'] if r else None


# ─── Pretty printing ────────────────────────────────────────────────────────

def _hr(char: str = '─', width: int = 78) -> None:
    print(char * width)


def _print_table(rows: list[sqlite3.Row], cols: list[str]) -> None:
    if not rows:
        print('  (no rows)')
        return
    widths = {c: max(len(c), max((len(str(r[c])) for r in rows), default=0))
              for c in cols}
    head = '  ' + ' │ '.join(c.ljust(widths[c]) for c in cols)
    sep = '  ' + '─┼─'.join('─' * widths[c] for c in cols)
    print(head)
    print(sep)
    for r in rows:
        line = '  ' + ' │ '.join(str(r[c]).ljust(widths[c]) for c in cols)
        print(line)


# ─── Main diagnostic ────────────────────────────────────────────────────────

def main(db_path: Path) -> int:
    print()
    _hr('═')
    print(f'  TrademarkMonitor — column_meta diagnostic')
    print(f'  DB: {db_path}')
    _hr('═')

    conn = _open_readonly(db_path)

    # ── Schema sanity ──────────────────────────────────────────────────────
    if not _has_column(conn, 'column_meta', 'column_name'):
        raise SystemExit('column_meta table missing or unrecognised schema.')

    is_v17 = _scope_aware(conn)
    active_scope = _read_active_scope(conn)
    print(f'\nSchema:           {"v17+ (scope-aware)" if is_v17 else "legacy (single scope)"}')
    print(f'Active scope:     {active_scope or "(unknown — using default)"}')

    # ── Q1+Q2: column_meta dump per scope ──────────────────────────────────
    print()
    _hr()
    print('  Q1+Q2: column_meta rows (per scope) — verifies the extra')
    print('         columns landed AND that is_visible=1.')
    _hr()

    if is_v17:
        scopes = [r['scope'] for r in conn.execute(
            'SELECT DISTINCT scope FROM column_meta ORDER BY scope'
        ).fetchall()]
        if not scopes:
            scopes = ['trademarks']
    else:
        scopes = ['(legacy)']

    cols = ['column_name', 'display_name', 'column_type',
            'essential_role', 'sort_order', 'is_visible']
    for sc in scopes:
        marker = '  ◀── active' if sc == active_scope else ''
        print(f'\n  scope = {sc!r}{marker}')
        if is_v17:
            rows = conn.execute(
                'SELECT column_name, display_name, column_type, '
                'COALESCE(essential_role, \'\') AS essential_role, '
                'sort_order, is_visible '
                'FROM column_meta WHERE scope = ? ORDER BY sort_order, column_name',
                (sc,),
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT column_name, display_name, column_type, '
                'COALESCE(essential_role, \'\') AS essential_role, '
                'sort_order, is_visible '
                'FROM column_meta ORDER BY sort_order, column_name'
            ).fetchall()
        _print_table(rows, cols)
        # Hidden-row callout.
        hidden = [r for r in rows if not r['is_visible']]
        if hidden:
            print(f'\n  ⚠ {len(hidden)} row(s) have is_visible=0 in scope {sc!r}:')
            for r in hidden:
                print(f'    - {r["column_name"]}  ({r["display_name"]})')

    # ── Q3: workspace mismatch ────────────────────────────────────────────
    print()
    _hr()
    print('  Q3: workspace mismatch — counts per scope vs. active scope')
    _hr()
    if is_v17:
        counts = conn.execute(
            'SELECT scope, COUNT(*) AS n FROM column_meta GROUP BY scope'
        ).fetchall()
        for r in counts:
            tag = '  ◀── active' if r['scope'] == active_scope else ''
            print(f'  {r["scope"]!r:14s} → {r["n"]:3d} columns{tag}')
        if active_scope is None:
            print('\n  ⚠ active_scope unknown — the running app may be on a '
                  'different scope than its last persisted value. Check the '
                  'tab indicator in the main window.')
    else:
        print('  Single-scope schema (pre-v17). Mismatch not applicable.')

    # ── Q4: physical column presence ──────────────────────────────────────
    print()
    _hr()
    print('  Q4: physical cases.* presence — every column_meta row should')
    print('      have a matching column on the cases table.')
    _hr()
    physical = set(_physical_cases_columns(conn))
    print(f'\n  cases table has {len(physical)} physical column(s).')

    if is_v17:
        meta_rows = conn.execute(
            'SELECT scope, column_name FROM column_meta'
        ).fetchall()
    else:
        meta_rows = conn.execute(
            'SELECT \'(legacy)\' AS scope, column_name FROM column_meta'
        ).fetchall()
    meta_by_col: dict[str, list[str]] = {}
    for r in meta_rows:
        meta_by_col.setdefault(r['column_name'], []).append(r['scope'])

    missing_physical = [c for c in meta_by_col if c not in physical]
    if missing_physical:
        print(f'\n  ✗ {len(missing_physical)} meta row(s) without a physical column:')
        for c in missing_physical:
            print(f'    - {c}  (scopes: {meta_by_col[c]})')
    else:
        print('  ✓ every column_meta row has a physical column.')

    # ── Q5: orphans (physical without meta) ───────────────────────────────
    print()
    _hr()
    print('  Q5: orphan physical columns — extra columns ALTER\'d into')
    print('      cases but never registered in column_meta.')
    _hr()
    # Built-in physical columns that legitimately have no column_meta row.
    BUILTIN = {
        'id', 'scope', 'status_id', 'exp_date_is_na',
        'created_at', 'updated_at', 'deleted_at',
        'notified_until', 'days_remaining', 'deadline_status',
    }
    orphans = sorted(
        c for c in physical
        if c not in BUILTIN and c not in meta_by_col
    )
    if orphans:
        print(f'\n  ⚠ {len(orphans)} orphan physical column(s):')
        for c in orphans:
            print(f'    - {c}')
        print('\n  These were ALTER\'d into cases but the column_meta INSERT')
        print('  failed or was rolled back. They are invisible to the UI.')
    else:
        print('  ✓ no orphan physical columns.')

    # ── Decision summary ──────────────────────────────────────────────────
    print()
    _hr('═')
    print('  Summary (read top to bottom — first match is the cause):')
    _hr('═')

    n_active = 0
    if is_v17 and active_scope:
        n_active = conn.execute(
            'SELECT COUNT(*) FROM column_meta WHERE scope = ? AND is_visible = 1',
            (active_scope,),
        ).fetchone()[0]
    elif not is_v17:
        n_active = conn.execute(
            'SELECT COUNT(*) FROM column_meta WHERE is_visible = 1'
        ).fetchone()[0]

    print(f'\n  • Visible columns in active scope ({active_scope!r}): {n_active}')

    if missing_physical:
        print('\n  → CAUSE 4: column_meta has rows whose physical column is missing.')
        print('    These rows are read by the UI but the cases table has no slot,')
        print('    so SELECTs fall back to defaults / NULL.')
    elif orphans:
        print('\n  → CAUSE 5: physical columns exist on cases but are NOT in')
        print('    column_meta. The UI has no way to know about them. Fix:')
        print('    re-run the import OR add the column manually.')
    elif is_v17 and active_scope and len(scopes) > 1:
        non_active_extras = sum(
            1 for sc in scopes
            if sc != active_scope
            for _ in conn.execute(
                'SELECT 1 FROM column_meta WHERE scope = ?', (sc,))
        )
        if non_active_extras and n_active <= 5:
            print(f'\n  → LIKELY CAUSE 3: workspace mismatch.')
            print(f'    Active scope {active_scope!r} only has {n_active} visible')
            print(f'    columns. The other scope(s) carry the extras — switch tab.')
        else:
            print('\n  → No mechanical mismatch found. If the UI still hides them,')
            print('    the issue is likely "table_widget did not reload_columns()')
            print('    after IMPORT_COMPLETED" (cause #4 from the question list).')
            print('    Restart the app: column_meta is fine, the live cache is stale.')
    else:
        print('\n  → No mechanical mismatch found. If the UI still hides them,')
        print('    cache/render staleness is the most likely cause. Restart')
        print('    the app and check again.')

    print()
    conn.close()
    return 0


if __name__ == '__main__':
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
    else:
        path = _default_db_path()
    sys.exit(main(path))
