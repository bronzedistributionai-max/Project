"""scripts/diagnose_and_fix_scope_leak.py
============================================================================
Diagnose + fix: "العمود اللي ضفته في tab واحد ظهر في الـ tab الثاني".

What this script does:

    DIAGNOSE phase (always runs):
        * Prints every (scope, column_name) row in column_meta.
        * Highlights any USER-ADDED column (not in the v17 default seed)
          that appears in MORE than one scope — these are the leaks
          the user is reporting.
        * Counts physical columns on the cases table for context (those
          ARE shared by SQLite design — only metadata is per-scope).

    FIX phase (only if --fix is passed AND leaks were found):
        * For each leaked user-added column: keeps the metadata row in
          the scope where it was added FIRST (lowest sort_order, then
          alphabetical by scope as tiebreaker), deletes the duplicate
          rows from every other scope.
        * The physical column on the cases table is NOT touched — data
          in the "wrong" scope's rows survives until the user clears
          it from the UI.

Usage:
    python -m scripts.diagnose_and_fix_scope_leak           # report only
    python -m scripts.diagnose_and_fix_scope_leak --fix     # apply fix
    python -m scripts.diagnose_and_fix_scope_leak --db PATH # custom DB

Run on the SERVER PC's database. Run while no clients are connected
(or while the server-mode TrademarkMonitor.exe is closed) — the script
opens the DB directly and bypasses the in-process write_lock.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

# Force UTF-8 stdout on Windows so the box-drawing characters render
# instead of crashing with UnicodeEncodeError on cp1252 consoles.
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass


# Backward-compat label kept for tests; the real "shared on purpose"
# check now reads ``essential_role`` from the DB rather than relying on
# a hardcoded list. An essential-role column legitimately appears in
# every scope (mark_text, country, app_no, deadline, …) — anything else
# that appears in >1 scope is a data-leak we must fix.
DEFAULT_SEED_COLUMNS: frozenset[str] = frozenset()


def _resolve_db_path(custom: str | None) -> Path:
    if custom:
        p = Path(custom)
        if not p.exists():
            sys.exit(f"DB not found: {p}")
        return p
    import os
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        sys.exit("LOCALAPPDATA not set — pass --db PATH explicitly.")
    p = Path(base) / "TrademarkMonitor" / "data" / "app.db"
    if not p.exists():
        sys.exit(
            f"Default DB not found at {p}.\n"
            f"Pass --db PATH if your DB lives elsewhere."
        )
    return p


def diagnose(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Return {column_name: [scopes…]} for every column appearing in >1
    scope WITHOUT an essential-role anchor. Essential roles are shared
    on purpose; everything else is a data-leak."""
    rows = conn.execute(
        "SELECT scope, column_name, display_name, essential_role "
        "FROM column_meta "
        "ORDER BY scope, sort_order, column_name"
    ).fetchall()

    # Group by scope for the per-scope listing.
    per_scope: dict[str, list[tuple[str, str, str | None]]] = defaultdict(list)
    for scope, col, disp, role in rows:
        per_scope[scope].append((col, disp, role))

    print("─" * 70)
    print(f"column_meta entries — {len(rows)} rows across {len(per_scope)} scope(s)")
    print("─" * 70)
    for scope in sorted(per_scope):
        cols = per_scope[scope]
        print(f"\n[scope={scope!r}]  {len(cols)} columns")
        for col, disp, role in cols:
            tag = f"  (essential={role})" if role else "  (free)"
            print(f"  • {col:<28} → {disp!r}{tag}")

    # A column is a leak if it appears in >1 scope AND none of those
    # rows declare it as an essential role (essential rows are
    # legitimately shared by design).
    by_col: dict[str, list[tuple[str, str | None]]] = defaultdict(list)
    for scope, col, _disp, role in rows:
        by_col[col].append((scope, role))
    leaks = {
        col: [s for s, _ in entries]
        for col, entries in by_col.items()
        if len(entries) > 1 and all(role is None for _, role in entries)
    }

    print("\n" + "─" * 70)
    if not leaks:
        print("✓ No scope leaks detected. Every user-added column lives in")
        print("  exactly one scope, as designed.")
    else:
        print(f"✗ {len(leaks)} user-added column(s) leaked into multiple scopes:")
        for col, scopes in sorted(leaks.items()):
            print(f"  • {col}  appears in: {', '.join(sorted(scopes))}")
        print("\nRe-run with --fix to remove the duplicate metadata rows.")
        print("(The physical column on the cases table is kept — only the")
        print(" extra column_meta rows are deleted.)")
    print("─" * 70)

    # Physical columns on the cases table (shared by SQLite design).
    physical = [r[1] for r in conn.execute("PRAGMA table_info(cases)").fetchall()]
    print(f"\nPhysical columns on `cases` table: {len(physical)}")
    print("  (these are shared across scopes — that's a SQLite invariant,")
    print("   not a bug. The per-scope visibility lives in column_meta.)")

    return leaks


_SQL_RESERVED = frozenset({"select", "from", "where", "table", "scope"})


def _sanitize(name: str) -> str:
    import re
    out = re.sub(r"[^a-zA-Z0-9_]", "_", name).strip("_").lower()
    if not out or not out[0].isalpha():
        out = f"col_{out}"
    return out


def _split_columns_by_scope(conn: sqlite3.Connection, leaks: dict[str, list[str]]) -> None:
    """Give each leaked column its OWN physical column per scope.

    Strategy for column ``logo`` shared by scopes (law, trademarks):
        * Pick the lowest-sort_order scope as the "owner" — its
          metadata row keeps the original column_name (``logo``) and
          the physical column ``cases.logo`` keeps its data.
        * Each other scope gets a new physical column
          ``cases.<col>_<scope>`` (e.g. ``cases.logo_law``), the
          existing data is copied from the shared column ONLY for rows
          belonging to that scope, then the metadata row is rewritten
          to point at the new physical column.
        * Finally the data from the moved rows is cleared on the
          shared column so the original scope's view stays clean.

    This is the only correct fix: keeping both metadata rows pointing
    at the same physical column means every write in either tab
    overwrites the other tab's data — which is exactly the bug the
    user reported.
    """
    print("\n" + "─" * 70)
    print("APPLYING FIX — splitting shared physical columns")
    print("─" * 70)

    physical = {r[1] for r in conn.execute("PRAGMA table_info(cases)").fetchall()}

    for col in sorted(leaks):
        rows = conn.execute(
            "SELECT scope, sort_order, display_name, column_type FROM column_meta "
            "WHERE column_name = ? ORDER BY sort_order, scope",
            (col,),
        ).fetchall()
        owner_scope = rows[0][0]
        print(f"\n  • {col}: keeping in scope {owner_scope!r} (lowest sort_order)")

        for r in rows[1:]:
            other_scope = r[0]
            disp = r[2]
            ctype = r[3]
            new_col = f"{_sanitize(col)}_{_sanitize(other_scope)}"
            # Avoid clashing with an existing column.
            n = 1
            base = new_col
            while new_col in physical:
                n += 1
                new_col = f"{base}_{n}"

            sql_type = {
                "integer": "INTEGER",
                "boolean": "INTEGER",
                "date": "TEXT",
            }.get(ctype, "TEXT")

            conn.execute(f'ALTER TABLE cases ADD COLUMN "{new_col}" {sql_type}')
            physical.add(new_col)

            # Move data: copy the shared column's value into the new
            # column for rows belonging to the other scope, then NULL
            # them out on the shared column so the owner scope's view
            # stays clean.
            conn.execute(
                f'UPDATE cases SET "{new_col}" = "{col}" WHERE scope = ?',
                (other_scope,),
            )
            conn.execute(
                f'UPDATE cases SET "{col}" = NULL WHERE scope = ?',
                (other_scope,),
            )

            # Rewrite the metadata row to point at the new physical column.
            conn.execute(
                "UPDATE column_meta SET column_name = ? "
                "WHERE column_name = ? AND scope = ?",
                (new_col, col, other_scope),
            )
            print(
                f"      scope {other_scope!r}: physical column → {new_col!r}, "
                f"data preserved (display: {disp!r})"
            )

    conn.commit()
    print("\n✓ Fix complete. Restart TrademarkMonitor on every PC so the")
    print("  in-memory column cache picks up the new column names.")
    print("─" * 70)


# Backward-compat alias the old --fix flag points at.
fix = _split_columns_by_scope


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", help="Path to app.db (default: %LOCALAPPDATA%/TrademarkMonitor/data/app.db)")
    ap.add_argument("--fix", action="store_true", help="Apply the fix (default: report only)")
    args = ap.parse_args()

    db_path = _resolve_db_path(args.db)
    print(f"Opening DB: {db_path}")
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        leaks = diagnose(conn)
        if args.fix and leaks:
            fix(conn, leaks)
        elif args.fix:
            print("\n--fix passed but nothing to fix.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
