"""Integration test — full backup/restore cycle.

Verifies that:
    1. A backup created via sqlite3.Connection.backup() is a valid DB.
    2. The backup passes PRAGMA integrity_check.
    3. Data inserted before the backup exists in the restored copy.
    4. Data inserted AFTER the backup does NOT exist in the restored copy.
    5. cleanup_backups() correctly removes old files and keeps max_n.
"""

import sqlite3
import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def db_env(tmp_path):
    """Create a temporary database with schema and sample data."""
    db_path = tmp_path / 'app.db'
    backups_dir = tmp_path / 'backups'
    backups_dir.mkdir()

    conn = sqlite3.connect(str(db_path))
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute(
        'CREATE TABLE cases ('
        '  id INTEGER PRIMARY KEY AUTOINCREMENT,'
        '  mark_text TEXT NOT NULL,'
        '  country TEXT,'
        '  version INTEGER DEFAULT 1'
        ')'
    )
    conn.execute(
        "INSERT INTO cases (mark_text, country) VALUES ('TestMark', 'US')"
    )
    conn.execute(
        "INSERT INTO cases (mark_text, country) VALUES ('BrandX', 'UK')"
    )
    conn.commit()

    return {
        'conn': conn,
        'db_path': db_path,
        'backups_dir': backups_dir,
    }


def test_backup_integrity(db_env):
    """Backup file passes PRAGMA integrity_check."""
    conn = db_env['conn']
    backup_path = db_env['backups_dir'] / 'test_backup.db'

    dst = sqlite3.connect(str(backup_path))
    conn.backup(dst)
    dst.close()

    # Verify integrity
    with sqlite3.connect(str(backup_path)) as vc:
        result = vc.execute('PRAGMA integrity_check').fetchone()
    assert result[0] == 'ok', f'Integrity check failed: {result[0]}'


def test_backup_contains_data(db_env):
    """Backup contains all data that existed at the time of backup."""
    conn = db_env['conn']
    backup_path = db_env['backups_dir'] / 'test_backup.db'

    dst = sqlite3.connect(str(backup_path))
    conn.backup(dst)
    dst.close()

    # Open backup and verify data
    bak = sqlite3.connect(str(backup_path))
    bak.row_factory = sqlite3.Row
    rows = bak.execute('SELECT mark_text, country FROM cases ORDER BY id').fetchall()
    bak.close()

    assert len(rows) == 2
    assert rows[0]['mark_text'] == 'TestMark'
    assert rows[0]['country'] == 'US'
    assert rows[1]['mark_text'] == 'BrandX'
    assert rows[1]['country'] == 'UK'


def test_backup_does_not_contain_later_data(db_env):
    """Data inserted AFTER the backup is NOT in the backup."""
    conn = db_env['conn']
    backup_path = db_env['backups_dir'] / 'test_backup.db'

    # Create backup BEFORE inserting new data
    dst = sqlite3.connect(str(backup_path))
    conn.backup(dst)
    dst.close()

    # Insert new data AFTER backup
    conn.execute(
        "INSERT INTO cases (mark_text, country) VALUES ('AfterBackup', 'DE')"
    )
    conn.commit()

    # Verify: backup should only have 2 rows, not 3
    bak = sqlite3.connect(str(backup_path))
    count = bak.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
    bak.close()

    assert count == 2, f'Backup should have 2 rows but has {count}'


def test_restore_from_backup(db_env):
    """Full restore: backup → delete original → restore → verify data."""
    conn = db_env['conn']
    db_path = db_env['db_path']
    backup_path = db_env['backups_dir'] / 'test_backup.db'

    # Create backup
    dst = sqlite3.connect(str(backup_path))
    conn.backup(dst)
    dst.close()
    conn.close()

    # Simulate corruption: overwrite original with empty DB
    corrupt_conn = sqlite3.connect(str(db_path))
    corrupt_conn.execute('DROP TABLE IF EXISTS cases')
    corrupt_conn.commit()
    corrupt_conn.close()

    # Restore from backup
    restore_src = sqlite3.connect(str(backup_path))
    restore_dst = sqlite3.connect(str(db_path))
    restore_src.backup(restore_dst)
    restore_src.close()
    restore_dst.close()

    # Verify restored data
    restored = sqlite3.connect(str(db_path))
    restored.row_factory = sqlite3.Row
    rows = restored.execute('SELECT mark_text FROM cases ORDER BY id').fetchall()
    integrity = restored.execute('PRAGMA integrity_check').fetchone()
    restored.close()

    assert integrity[0] == 'ok'
    assert len(rows) == 2
    assert rows[0]['mark_text'] == 'TestMark'
    assert rows[1]['mark_text'] == 'BrandX'


def test_cleanup_backups_keeps_max_n(db_env):
    """cleanup_backups removes old files and keeps only max_n newest."""
    import sys
    import os

    backups_dir = db_env['backups_dir']

    # Patch BACKUPS_DIR in helpers to point to our temp dir
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from utils import helpers
    original_backups_dir = helpers.BACKUPS_DIR
    helpers.BACKUPS_DIR = backups_dir

    try:
        # Create 7 fake backup files with staggered mtimes
        import time
        for i in range(7):
            p = backups_dir / f'manual_backup_2026-03-0{i+1}_09-00-00.db'
            p.write_text(f'fake-{i}')
            # Ensure distinct modification times
            os.utime(str(p), (time.time() + i, time.time() + i))

        assert len(list(backups_dir.glob('manual_backup_*.db'))) == 7

        # Keep only 3
        helpers.cleanup_backups('manual_backup_', max_n=3)

        remaining = sorted(backups_dir.glob('manual_backup_*.db'))
        assert len(remaining) == 3, f'Expected 3 files, got {len(remaining)}'

        # Verify the 3 newest are kept (the ones with highest mtime)
        names = [p.name for p in remaining]
        assert 'manual_backup_2026-03-07_09-00-00.db' in names
        assert 'manual_backup_2026-03-06_09-00-00.db' in names
        assert 'manual_backup_2026-03-05_09-00-00.db' in names
    finally:
        helpers.BACKUPS_DIR = original_backups_dir
