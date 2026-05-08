"""server/cutover_verify.py
============================================================================
R7-3: post-merge verification.

Reads every row from the chosen master app.db, checks that each filename
referenced in `logo`, `receipts_certificates`, `ip_office_extract` exists
under C:\\TrademarkFiles\\case_files\\<case_id>\\, and reports any orphans.

Usage:
    python cutover_verify.py [<path-to-app.db>] [<case_files_root>]

Defaults:
    DB:        %LOCALAPPDATA%/TrademarkMonitor/data/app.db
    Files:     C:\\TrademarkFiles\\case_files

Exit codes:
    0  All referenced files exist.
    2  Orphans found (see CSV report).
    1  Script error (DB missing, can't read, etc.).
"""

from __future__ import annotations

import csv
import os
import sqlite3
import sys
from pathlib import Path


# Columns that may carry an attachment filename.
ATTACHMENT_COLUMNS = ("logo", "receipts_certificates", "ip_office_extract")


def _default_db_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "TrademarkMonitor" / "data" / "app.db"


def _default_files_root() -> Path:
    return Path(r"C:\TrademarkFiles\case_files")


def find_orphans(db_path: Path, files_root: Path) -> list[dict]:
    """Returns a list of {case_id, column, filename} dicts for missing files."""
    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(cases)")]
        present_cols = [c for c in ATTACHMENT_COLUMNS if c in cols]
        if not present_cols:
            return []
        select_cols = ", ".join(['id'] + present_cols)
        rows = conn.execute(f"SELECT {select_cols} FROM cases").fetchall()
    finally:
        conn.close()

    orphans: list[dict] = []
    for r in rows:
        case_id = r["id"]
        case_dir = files_root / str(case_id)
        for col in present_cols:
            value = r[col]
            if not value:
                continue
            # Some columns store a filename, some a relative path. Try both.
            candidates = [
                case_dir / value,
                case_dir / "logo" / value,
                case_dir / "receipts_certificates" / value,
                case_dir / "ip_office_extract" / value,
            ]
            if not any(p.exists() for p in candidates):
                orphans.append({
                    "case_id": case_id,
                    "column": col,
                    "filename": value,
                })
    return orphans


def write_report(orphans: list[dict], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case_id", "column", "filename"])
        w.writeheader()
        for o in orphans:
            w.writerow(o)


def main(argv: list[str]) -> int:
    db = Path(argv[1]) if len(argv) > 1 else _default_db_path()
    files = Path(argv[2]) if len(argv) > 2 else _default_files_root()

    print(f"DB:    {db}")
    print(f"Files: {files}")

    try:
        orphans = find_orphans(db, files)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}")
        return 1
    except sqlite3.Error as exc:
        print(f"[ERROR] DB read failed: {exc}")
        return 1

    if not orphans:
        print("[OK] All DB-referenced attachments are present on the server.")
        return 0

    out_csv = files.parent / "cutover_orphans.csv"
    write_report(orphans, out_csv)
    print(f"[FAIL] {len(orphans)} orphaned filename(s) found.")
    print(f"       Report: {out_csv}")
    print("       Resolve by re-running pre_cutover_audit.bat on the missing")
    print("       client PCs, then re-running cutover_merge_files.bat.")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
