"""scripts/dr_drill.py
============================================================================
Patch 1 (#24): Disaster Recovery drill — verify backups are restorable.

Runs 5 smoke tests against the most recent backup (or a specific one if
--backup is provided). Exits 0 on full success, non-zero on any failure.

Usage:
    python scripts/dr_drill.py                     # test newest backup
    python scripts/dr_drill.py --backup path.db    # test a specific file
    python scripts/dr_drill.py --report out.txt    # write report to file
    python scripts/dr_drill.py --json              # JSON output (for CI)

Designed to be scheduled weekly via Windows Task Scheduler
(see scripts/install_dr_drill_task.ps1). On failure, the script:
    1. prints a detailed report to stdout
    2. writes the report to the path given by --report (if provided)
    3. exits with code 1 so the scheduler marks the run as failed

The script NEVER touches the real backup — it copies to a temp directory
first and opens the copy read-only. A corrupt backup cannot be damaged
further by running the drill.
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable

# Make the repo importable when running this as a standalone script.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from utils import helpers  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)-8s %(message)s',
)
logger = logging.getLogger('dr_drill')


# A real production DB will always have user_version >= 1 after the first
# migration runs. Bump this when the app enforces a newer schema floor.
MIN_SCHEMA_VERSION = 1


# ── Smoke tests ─────────────────────────────────────────────────────────
def _check_integrity(conn: sqlite3.Connection) -> tuple[bool, str]:
    row = conn.execute('PRAGMA integrity_check').fetchone()
    if row and row[0] == 'ok':
        return True, 'integrity_check: ok'
    return False, f'integrity_check FAILED: {row}'


def _check_schema_version(conn: sqlite3.Connection) -> tuple[bool, str]:
    row = conn.execute('PRAGMA user_version').fetchone()
    version = int(row[0]) if row else 0
    if version >= MIN_SCHEMA_VERSION:
        return True, f'schema_version: {version} (>= {MIN_SCHEMA_VERSION})'
    return False, f'schema_version {version} < {MIN_SCHEMA_VERSION}'


def _check_cases_not_empty(conn: sqlite3.Connection) -> tuple[bool, str]:
    row = conn.execute('SELECT COUNT(*) FROM cases').fetchone()
    count = int(row[0]) if row else 0
    if count >= 1:
        return True, f'cases table: {count} rows'
    return False, 'cases table is empty (is this really the production DB?)'


def _check_fts_available(conn: sqlite3.Connection) -> tuple[bool, str]:
    try:
        conn.execute('SELECT * FROM cases_fts LIMIT 1').fetchone()
        return True, 'cases_fts: reachable'
    except sqlite3.Error as exc:
        return False, f'cases_fts FAILED: {exc}'


def _check_join_with_statuses(conn: sqlite3.Connection) -> tuple[bool, str]:
    try:
        conn.execute(
            'SELECT c.id FROM cases c '
            'LEFT JOIN status_types s ON c.status_id = s.id LIMIT 1',
        ).fetchone()
        return True, 'join cases <-> status_types: ok'
    except sqlite3.Error as exc:
        return False, f'join FAILED: {exc}'


SMOKE_TESTS: list[tuple[str, Callable[[sqlite3.Connection], tuple[bool, str]]]] = [
    ('integrity_check', _check_integrity),
    ('schema_version', _check_schema_version),
    ('cases_not_empty', _check_cases_not_empty),
    ('fts_available', _check_fts_available),
    ('join_statuses', _check_join_with_statuses),
]


# ── Runner ───────────────────────────────────────────────────────────────
def _latest_backup() -> Path | None:
    """Return the newest backup in BACKUPS_DIR, or None if none exist."""
    if not helpers.BACKUPS_DIR.exists():
        return None
    candidates = sorted(
        helpers.BACKUPS_DIR.glob('*.db'),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def run_drill(backup_path: Path) -> dict:
    """Execute the smoke tests against the given backup file.

    Copies the backup to a scratch directory before opening it, so a
    misbehaving test cannot damage the real archive file.

    Returns:
        A report dict with keys: backup, backup_size_bytes, success,
        results (list of {name, ok, detail}), started_at, finished_at,
        duration_seconds.
    """
    started = datetime.now()
    results: list[dict] = []
    all_ok = True

    with tempfile.TemporaryDirectory(prefix='drdrill_') as tmp:
        scratch = Path(tmp) / backup_path.name
        # Batch 08 / Snake.md 7.13: stream the copy with ``shutil.copyfile``
        # instead of ``read_bytes``/``write_bytes``. A 2 GB backup
        # previously had to fit in RAM twice; the streamed copy works
        # in constant memory.
        import shutil as _shutil
        try:
            _shutil.copyfile(backup_path, scratch)
        except OSError as exc:
            results.append({
                'name': 'copy_backup',
                'ok': False,
                'detail': f'cannot copy backup to scratch: {exc}',
            })
            all_ok = False
        else:
            # Batch 08 / Snake.md 7.12: also copy sibling ``-wal`` /
            # ``-shm`` when present. A backup taken by a naive file copy
            # (not ``Connection.backup()``) is incomplete without these
            # — ``integrity_check`` would still report OK on a pre-WAL
            # snapshot, masking a corrupted dataset.
            for suffix in ('-wal', '-shm'):
                sibling = backup_path.with_suffix(backup_path.suffix + suffix)
                if sibling.exists():
                    try:
                        _shutil.copyfile(
                            sibling, scratch.with_suffix(scratch.suffix + suffix),
                        )
                    except OSError as exc:
                        results.append({
                            'name': f'copy_backup{suffix}',
                            'ok': False,
                            'detail': f'cannot copy sibling: {exc}',
                        })
                        all_ok = False

            try:
                conn = sqlite3.connect(str(scratch))
                conn.row_factory = sqlite3.Row
                try:
                    # Batch 08 / Snake.md 7.12: force WAL replay before
                    # running integrity checks so we validate the
                    # actual post-checkpoint state of the backup. The
                    # TRUNCATE variant also shrinks the WAL to zero so
                    # subsequent tests don't see a ghost pending
                    # transaction.
                    try:
                        conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                    except sqlite3.Error as ck_exc:
                        results.append({
                            'name': 'wal_checkpoint',
                            'ok': False,
                            'detail': f'wal_checkpoint failed: {ck_exc}',
                        })
                        all_ok = False
                    for name, fn in SMOKE_TESTS:
                        try:
                            ok, detail = fn(conn)
                        except Exception as exc:
                            ok, detail = False, f'unhandled exception: {exc}'
                        results.append({'name': name, 'ok': ok, 'detail': detail})
                        if not ok:
                            all_ok = False
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                results.append({
                    'name': 'open_database',
                    'ok': False,
                    'detail': f'cannot open backup: {exc}',
                })
                all_ok = False

    finished = datetime.now()
    return {
        'backup': str(backup_path),
        'backup_size_bytes': backup_path.stat().st_size,
        'success': all_ok,
        'results': results,
        'started_at': started.isoformat(),
        'finished_at': finished.isoformat(),
        'duration_seconds': (finished - started).total_seconds(),
    }


def format_report(report: dict) -> str:
    """Human-readable report used by the CLI and scheduled-task output."""
    lines = [
        '=' * 70,
        'Trademark Monitor - DR Drill Report',
        '=' * 70,
        f'Backup:     {report["backup"]}',
        f'Size:       {report["backup_size_bytes"] / 1024 / 1024:.2f} MB',
        f'Started:    {report["started_at"]}',
        f'Finished:   {report["finished_at"]}',
        f'Duration:   {report["duration_seconds"]:.2f}s',
        f'Overall:    {"PASS" if report["success"] else "FAIL"}',
        '-' * 70,
    ]
    for r in report['results']:
        marker = '[OK]' if r['ok'] else '[FAIL]'
        lines.append(f'  {marker:<7} {r["name"]:<20} {r["detail"]}')
    lines.append('=' * 70)
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='DR drill for Trademark Monitor backups',
    )
    parser.add_argument('--backup', type=Path, default=None,
                        help='Specific backup file to test (default: newest)')
    parser.add_argument('--report', type=Path, default=None,
                        help='Write a detailed report to this file')
    parser.add_argument('--json', action='store_true',
                        help='Emit JSON instead of human-readable text')
    args = parser.parse_args(argv)

    backup_path = args.backup or _latest_backup()
    if backup_path is None:
        logger.error('No backup found in %s', helpers.BACKUPS_DIR)
        return 2
    if not backup_path.exists():
        logger.error('Backup not found: %s', backup_path)
        return 2

    report = run_drill(backup_path)

    if args.json:
        out = json.dumps(report, indent=2)
    else:
        out = format_report(report)
    print(out)

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(out, encoding='utf-8')

    return 0 if report['success'] else 1


if __name__ == '__main__':
    sys.exit(main())
