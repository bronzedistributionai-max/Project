"""Patch 1 (#24): DR drill script tests.

Builds miniature SQLite DBs in tmp_path, runs the drill against each,
and asserts the outcome. No external dependencies — the drill itself is
pure-stdlib.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from scripts import dr_drill


# ── Fixtures ────────────────────────────────────────────────────────────
@pytest.fixture
def good_backup(tmp_path) -> Path:
    """A backup that should pass every smoke test."""
    db = tmp_path / 'good.db'
    conn = sqlite3.connect(str(db))
    conn.execute('PRAGMA user_version = 5')
    conn.execute(
        'CREATE TABLE cases ('
        '  id INTEGER PRIMARY KEY, mark_text TEXT, status_id INTEGER)'
    )
    conn.execute(
        'CREATE TABLE status_types (id INTEGER PRIMARY KEY, name TEXT)'
    )
    conn.execute('CREATE VIRTUAL TABLE cases_fts USING fts5(mark_text)')
    conn.execute("INSERT INTO cases (mark_text, status_id) VALUES ('TestBrand', 1)")
    conn.execute("INSERT INTO status_types (name) VALUES ('Active')")
    conn.commit()
    conn.close()
    return db


@pytest.fixture
def corrupt_backup(tmp_path) -> Path:
    """A file that isn't a SQLite database at all."""
    db = tmp_path / 'bad.db'
    db.write_bytes(b'not a database')
    return db


@pytest.fixture
def empty_cases_backup(tmp_path) -> Path:
    """Schema present but cases table empty → cases_not_empty fails."""
    db = tmp_path / 'empty.db'
    conn = sqlite3.connect(str(db))
    conn.execute('PRAGMA user_version = 5')
    conn.execute(
        'CREATE TABLE cases ('
        '  id INTEGER PRIMARY KEY, mark_text TEXT, status_id INTEGER)'
    )
    conn.execute('CREATE TABLE status_types (id INTEGER PRIMARY KEY)')
    conn.execute('CREATE VIRTUAL TABLE cases_fts USING fts5(mark_text)')
    conn.commit()
    conn.close()
    return db


@pytest.fixture
def old_schema_backup(tmp_path) -> Path:
    """Backup with user_version=0 — fails the schema_version check."""
    db = tmp_path / 'old.db'
    conn = sqlite3.connect(str(db))
    # user_version defaults to 0 — do not bump it.
    conn.execute(
        'CREATE TABLE cases ('
        '  id INTEGER PRIMARY KEY, mark_text TEXT, status_id INTEGER)'
    )
    conn.execute('CREATE TABLE status_types (id INTEGER PRIMARY KEY)')
    conn.execute('CREATE VIRTUAL TABLE cases_fts USING fts5(mark_text)')
    conn.execute("INSERT INTO cases (mark_text, status_id) VALUES ('X', 1)")
    conn.commit()
    conn.close()
    return db


# ── Core drill logic ────────────────────────────────────────────────────
def test_run_drill_on_good_backup(good_backup):
    report = dr_drill.run_drill(good_backup)
    assert report['success'] is True
    names = {r['name'] for r in report['results']}
    assert {
        'integrity_check', 'schema_version', 'cases_not_empty',
        'fts_available', 'join_statuses',
    }.issubset(names)


def test_run_drill_on_corrupt_backup(corrupt_backup):
    report = dr_drill.run_drill(corrupt_backup)
    assert report['success'] is False
    # At least one check should have flagged the corruption.
    failing = [r for r in report['results'] if not r['ok']]
    assert len(failing) >= 1


def test_run_drill_on_empty_cases(empty_cases_backup):
    report = dr_drill.run_drill(empty_cases_backup)
    assert report['success'] is False
    failing = {r['name'] for r in report['results'] if not r['ok']}
    assert 'cases_not_empty' in failing


def test_run_drill_on_old_schema(old_schema_backup):
    report = dr_drill.run_drill(old_schema_backup)
    assert report['success'] is False
    failing = {r['name'] for r in report['results'] if not r['ok']}
    assert 'schema_version' in failing


def test_drill_does_not_modify_backup(good_backup):
    """The real backup must never be written to."""
    original_bytes = good_backup.read_bytes()
    dr_drill.run_drill(good_backup)
    assert good_backup.read_bytes() == original_bytes


# ── Report formatting ───────────────────────────────────────────────────
def test_format_report_includes_all_fields(good_backup):
    report = dr_drill.run_drill(good_backup)
    text = dr_drill.format_report(report)
    assert 'DR Drill Report' in text
    assert 'PASS' in text
    assert str(good_backup) in text
    assert 'integrity_check' in text


def test_format_report_marks_failures(corrupt_backup):
    report = dr_drill.run_drill(corrupt_backup)
    text = dr_drill.format_report(report)
    assert 'FAIL' in text


# ── CLI / main() ────────────────────────────────────────────────────────
def test_main_returns_zero_on_success(good_backup, capsys):
    code = dr_drill.main(['--backup', str(good_backup)])
    assert code == 0


def test_main_returns_one_on_failure(corrupt_backup, capsys):
    code = dr_drill.main(['--backup', str(corrupt_backup)])
    assert code == 1


def test_main_returns_two_when_backup_missing(tmp_path):
    missing = tmp_path / 'does_not_exist.db'
    code = dr_drill.main(['--backup', str(missing)])
    assert code == 2


def test_main_writes_report_file(good_backup, tmp_path):
    report_path = tmp_path / 'report.txt'
    code = dr_drill.main([
        '--backup', str(good_backup),
        '--report', str(report_path),
    ])
    assert code == 0
    assert report_path.exists()
    assert 'DR Drill Report' in report_path.read_text(encoding='utf-8')


def test_main_json_mode_emits_valid_json(good_backup, capsys):
    code = dr_drill.main(['--backup', str(good_backup), '--json'])
    assert code == 0
    out = capsys.readouterr().out
    import json
    data = json.loads(out)
    assert data['success'] is True
    assert 'results' in data
