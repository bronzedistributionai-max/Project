"""Step 46 / R4-14: secondary backup path copies validated backup to a second location."""

import sqlite3
from pathlib import Path

import pytest

from modules import scheduler
from utils import app_config


def _make_fake_backup(path: Path) -> None:
    """Create a tiny but valid SQLite file at the given path."""
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE x (a INT)")
    conn.execute("INSERT INTO x VALUES (1)")
    conn.commit()
    conn.close()


def test_no_secondary_path_is_noop(tmp_path):
    app_config.set_for_tests({
        "role": "server", "version": "1.0.0",
        "bind_host": "0.0.0.0", "bind_port": 8765, "token": "x" * 32,
        "files_root_local": "C:/x", "files_root_unc": r"\\x\y",
        "staging_local": "C:/x/_s", "staging_unc": r"\\x\s",
        "secondary_backup_path": "",
    })
    try:
        src = tmp_path / "auto_backup_x.db"
        _make_fake_backup(src)
        scheduler._copy_to_secondary_backup(src)  # should not raise
    finally:
        app_config.reset_for_tests()


def test_secondary_path_creates_copy(tmp_path):
    secondary = tmp_path / "usb_drive"
    app_config.set_for_tests({
        "role": "server", "version": "1.0.0",
        "bind_host": "0.0.0.0", "bind_port": 8765, "token": "x" * 32,
        "files_root_local": "C:/x", "files_root_unc": r"\\x\y",
        "staging_local": "C:/x/_s", "staging_unc": r"\\x\s",
        "secondary_backup_path": str(secondary),
    })
    try:
        src = tmp_path / "auto_backup_y.db"
        _make_fake_backup(src)
        scheduler._copy_to_secondary_backup(src)
        copied = secondary / "auto_backup_y.db"
        assert copied.exists()
        # Verify it's still a valid SQLite file
        conn = sqlite3.connect(str(copied))
        rows = conn.execute("SELECT a FROM x").fetchall()
        conn.close()
        assert rows == [(1,)]
    finally:
        app_config.reset_for_tests()


def test_secondary_path_unreadable_is_logged_not_raised(tmp_path):
    """If the secondary path is bad (e.g. permission denied), the backup
    job must NOT raise — only log a warning."""
    app_config.set_for_tests({
        "role": "server", "version": "1.0.0",
        "bind_host": "0.0.0.0", "bind_port": 8765, "token": "x" * 32,
        "files_root_local": "C:/x", "files_root_unc": r"\\x\y",
        "staging_local": "C:/x/_s", "staging_unc": r"\\x\s",
        # Use a path that exists as a FILE, so mkdir will fail
        "secondary_backup_path": str(tmp_path / "auto_backup_z.db"),
    })
    try:
        src = tmp_path / "auto_backup_z.db"
        _make_fake_backup(src)
        scheduler._copy_to_secondary_backup(src)  # must not raise
    finally:
        app_config.reset_for_tests()
