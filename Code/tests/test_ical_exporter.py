"""Patch 1 (#10): iCal export unit tests."""

from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from modules import ical_exporter


@pytest.fixture
def stub_mapping(monkeypatch):
    """Replace column_meta_db.get_essential_mapping with a fixed mapping.

    Avoids needing a real DB for these unit tests.
    """
    mapping = {
        'deadline': 'exp_date',
        'trademark_name': 'mark_text',
        'country': 'country',
    }
    monkeypatch.setattr(
        'modules.ical_exporter.column_meta_db.get_essential_mapping',
        lambda scope=None: mapping,
    )
    return mapping


@pytest.fixture
def sample_cases():
    today = date.today()
    return [
        {
            'id': 1,
            'mark_text': 'BrandA',
            'country': 'UAE',
            'exp_date': (today + timedelta(days=30)).isoformat(),
            'scope': 'trademarks',
            'deadline_status': 'SAFE',
            'days_remaining': 30,
        },
        {
            'id': 2,
            'mark_text': 'BrandB',
            'country': 'KSA',
            'exp_date': (today + timedelta(days=5)).isoformat(),
            'scope': 'trademarks',
            'deadline_status': 'DANGER',
            'days_remaining': 5,
        },
        # Past deadline — should be skipped
        {
            'id': 3,
            'mark_text': 'OldBrand',
            'country': 'USA',
            'exp_date': (today - timedelta(days=10)).isoformat(),
            'scope': 'trademarks',
            'deadline_status': 'EXPIRED',
            'days_remaining': -10,
        },
        # Missing deadline — should be skipped
        {
            'id': 4,
            'mark_text': 'NoDate',
            'country': 'UK',
            'exp_date': None,
            'scope': 'trademarks',
        },
    ]


def test_export_skips_past_and_missing_deadlines(sample_cases, stub_mapping, tmp_path):
    out = tmp_path / 'test.ics'
    count = ical_exporter.export_cases(sample_cases, out)
    assert count == 2  # BrandA + BrandB only


def test_export_writes_valid_vcalendar(sample_cases, stub_mapping, tmp_path):
    out = tmp_path / 'test.ics'
    ical_exporter.export_cases(sample_cases, out)
    # Read the raw bytes so Python's universal-newlines mode does not
    # silently fold the CRLF pairs required by RFC 5545 §3.1.
    raw = out.read_bytes()
    assert raw.startswith(b'BEGIN:VCALENDAR\r\n')
    assert raw.rstrip(b'\r\n').endswith(b'END:VCALENDAR')
    # Batch 08 / Snake.md 7.8: UID now encodes ``case-<scope>-<id>-<hash>``
    # so restore-from-backup / cross-scope id reuse doesn't silently
    # overwrite existing events in calendar apps. The hash segment is
    # 10 hex chars; we match the prefix + presence of the id and scope.
    assert re.search(rb'UID:case-[a-z]+-1-[0-9a-f]{10}@trademarkmonitor\.local', raw)
    assert re.search(rb'UID:case-[a-z]+-2-[0-9a-f]{10}@trademarkmonitor\.local', raw)
    assert b'-3-' not in raw.split(b'END:VCALENDAR')[0]  # past, skipped
    assert b'-4-' not in raw.split(b'END:VCALENDAR')[0]  # missing, skipped
    # Payload essentials.
    assert b'BrandA' in raw
    assert b'BrandB' in raw
    # 24-hour-ahead reminder.
    assert b'BEGIN:VALARM' in raw
    assert b'TRIGGER:-P1D' in raw
    assert b'END:VALARM' in raw


def test_export_uses_crlf_line_endings(sample_cases, stub_mapping, tmp_path):
    out = tmp_path / 'crlf.ics'
    ical_exporter.export_cases(sample_cases, out)
    raw = out.read_bytes()
    # The very first newline must be a CRLF sequence.
    assert b'BEGIN:VCALENDAR\r\n' in raw
    # No bare LFs allowed by RFC 5545.
    assert b'\nBEGIN:VEVENT' not in raw.replace(b'\r\n', b'X')


def test_empty_cases_still_writes_valid_file(stub_mapping, tmp_path):
    out = tmp_path / 'empty.ics'
    count = ical_exporter.export_cases([], out)
    assert count == 0
    body = out.read_text(encoding='utf-8')
    assert 'VEVENT' not in body
    assert 'END:VCALENDAR' in body


def test_escape_text_handles_special_chars():
    assert ical_exporter._escape_text('a,b;c\nd') == 'a\\,b\\;c\\nd'
    assert ical_exporter._escape_text('back\\slash') == 'back\\\\slash'


def test_fold_long_line_respects_seventy_five_octet_limit():
    long = 'X' * 200
    folded = ical_exporter._fold_line(long)
    # Every folded segment must be <= 75 chars.
    for part in folded.split('\r\n '):
        assert len(part) <= 75


def test_fold_short_line_unchanged():
    short = 'BEGIN:VEVENT'
    assert ical_exporter._fold_line(short) == short


def test_atomic_write_leaves_no_tmp_on_success(sample_cases, stub_mapping, tmp_path):
    out = tmp_path / 'atomic.ics'
    ical_exporter.export_cases(sample_cases, out)
    # Temp file must have been renamed, not left behind.
    assert not (tmp_path / 'atomic.ics.tmp').exists()
    assert out.exists()


def test_case_without_id_is_skipped(stub_mapping, tmp_path):
    cases = [{
        'mark_text': 'NoId',
        'country': 'UAE',
        'exp_date': (date.today() + timedelta(days=10)).isoformat(),
        'scope': 'trademarks',
    }]
    out = tmp_path / 'noid.ics'
    count = ical_exporter.export_cases(cases, out)
    assert count == 0


def test_unparseable_deadline_is_skipped(stub_mapping, tmp_path):
    cases = [{
        'id': 1, 'mark_text': 'Bad',
        'exp_date': 'not a date at all',
        'scope': 'trademarks',
    }]
    out = tmp_path / 'bad.ics'
    count = ical_exporter.export_cases(cases, out)
    assert count == 0
