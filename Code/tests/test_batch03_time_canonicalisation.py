"""Batch 03 — Time & Midnight canonicalisation regression tests.

Covers Snake.md findings 2.18, 2.12, 6.2, 6.3:
  2.18  cleanup_old_records uses pure UTC math (no localtime chain).
  2.12  Convention helpers (utc_now_iso, today_local_iso,
        retention_days_ago_iso) exist and validate input.
  6.3   Scheduler registers a midnight CronTrigger and publishes
        MIDNIGHT_RESET_REQUESTED on fire. main subscribes it.
"""

from __future__ import annotations

import inspect
import re

import pytest

from modules import database, history_db, settings_db


# ── 2.18 — cleanup SQL uses pure UTC (no localtime chain) ────────────────
def test_cleanup_old_records_sql_has_no_localtime_chain():
    """Read the source of ``cleanup_old_records`` and assert the old
    ``'localtime' → '... days' → 'utc'`` chain is gone.

    An inspect-based check is sufficient because the SQL is static.
    We strip comment lines so the explanation in the docstring
    (which legitimately mentions the old chain) doesn't trip the guard.
    """
    src = inspect.getsource(history_db.cleanup_old_records)
    # Drop comment lines (start with '#' after optional whitespace).
    code_only = '\n'.join(
        line for line in src.splitlines()
        if not line.lstrip().startswith('#')
    )
    lowered = code_only.lower()
    assert "'localtime'" not in lowered, (
        "cleanup_old_records SQL still references 'localtime' — 2.18 regressed."
    )
    assert "'utc'" not in lowered, (
        "cleanup_old_records SQL still references 'utc' — 2.18 regressed."
    )
    # Positive assertion: the replacement uses the simple ``datetime('now', ? || ' days')`` form.
    assert re.search(r"datetime\(\s*'now'\s*,\s*\?\s*\|\|\s*'\s*days'\s*\)", src), (
        'cleanup_old_records does not use the canonical UTC retention form.'
    )


def test_cleanup_old_records_still_deletes_old_rows(fresh_db):
    """End-to-end: a row dated 400 days ago is deleted when retention=365."""
    from utils.setting_keys import SystemKeys
    # fresh_db already inserts defaults (including HISTORY_RETENTION_DAYS=365);
    # override explicitly for clarity + to lock the value under test.
    settings_db.set_value(SystemKeys.HISTORY_RETENTION_DAYS, '365')
    conn = database.get_connection()
    # Direct insert — log() would stamp CURRENT_TIMESTAMP (now), useless here.
    conn.execute(
        "INSERT INTO history_log (case_id, field_name, change_type, changed_at) "
        "VALUES (NULL, 'test', 'UPDATE', datetime('now', '-400 days'))"
    )
    conn.execute(
        "INSERT INTO history_log (case_id, field_name, change_type, changed_at) "
        "VALUES (NULL, 'test', 'UPDATE', datetime('now', '-5 days'))"
    )
    conn.commit()

    history_db.cleanup_old_records()

    rows = conn.execute('SELECT field_name, changed_at FROM history_log').fetchall()
    assert len(rows) == 1, (
        'Expected exactly 1 row after cleanup; got %d' % len(rows)
    )


# ── 2.12 — convention helpers ────────────────────────────────────────────
def test_utc_now_iso_format():
    from utils.date_utils import utc_now_iso
    s = utc_now_iso()
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', s), (
        'utc_now_iso must match SQLite CURRENT_TIMESTAMP format; got %r' % s
    )


def test_today_local_iso_format():
    from utils.date_utils import today_local_iso
    s = today_local_iso()
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2}', s)


def test_retention_days_ago_iso_rejects_negative():
    from utils.date_utils import retention_days_ago_iso
    with pytest.raises(ValueError, match='days must be >= 0'):
        retention_days_ago_iso(-5)


def test_retention_days_ago_iso_is_utc_delta():
    """30-days-ago should be between 29.5 and 30.5 days before now."""
    from datetime import datetime, timezone, timedelta
    from utils.date_utils import retention_days_ago_iso
    s = retention_days_ago_iso(30)
    parsed = datetime.strptime(s, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - parsed
    assert timedelta(days=29, hours=12) < delta < timedelta(days=30, hours=12), (
        'retention_days_ago_iso(30) delta=%r' % delta
    )


# ── 6.3 — midnight cron is registered ────────────────────────────────────
def test_scheduler_exposes_midnight_job_id():
    """Source inspection: the scheduler module declares a midnight
    reset job id and uses CronTrigger.
    """
    from modules import scheduler
    src = inspect.getsource(scheduler)
    assert '_MIDNIGHT_RESET_JOB_ID' in src, (
        'scheduler.py does not declare _MIDNIGHT_RESET_JOB_ID — 6.3 regressed.'
    )
    assert 'CronTrigger' in src, (
        'scheduler.py does not use CronTrigger — 6.3 regressed.'
    )
    # The trigger should fire at 00:05 local (see plan).
    assert re.search(r'CronTrigger\(\s*hour\s*=\s*0\s*,\s*minute\s*=\s*5', src), (
        'CronTrigger not configured for 00:05 local — 6.3 regressed.'
    )


def test_midnight_reset_event_defined():
    """``MIDNIGHT_RESET_REQUESTED`` must exist on the Events enum so
    scheduler → main communication is type-safe."""
    from utils.setting_keys import Events
    assert hasattr(Events, 'MIDNIGHT_RESET_REQUESTED')
    assert Events.MIDNIGHT_RESET_REQUESTED == 'midnight_reset_requested'


def test_request_midnight_reset_publishes_event():
    """Calling the cron-job body publishes the event.

    We monkey-patch ``event_bus.publish`` so we can observe the call
    without standing up a root window.
    """
    from modules import scheduler
    from utils import event_bus
    from utils.setting_keys import Events

    seen: list[tuple] = []
    orig = event_bus.publish

    def _spy(event, payload=None):
        seen.append((event, payload))
        return orig(event, payload)

    event_bus.publish = _spy  # type: ignore[assignment]
    try:
        scheduler._request_midnight_reset()
    finally:
        event_bus.publish = orig  # type: ignore[assignment]

    assert any(e == Events.MIDNIGHT_RESET_REQUESTED for e, _ in seen), (
        '_request_midnight_reset did not publish MIDNIGHT_RESET_REQUESTED.'
    )


def test_main_subscribes_midnight_handler():
    """Source inspection: ``main.py`` must subscribe a handler for
    MIDNIGHT_RESET_REQUESTED so the cron's event has a receiver.
    """
    from pathlib import Path
    main_src = Path(__file__).resolve().parent.parent / 'main.py'
    text = main_src.read_text(encoding='utf-8')
    assert 'MIDNIGHT_RESET_REQUESTED' in text, (
        'main.py does not reference MIDNIGHT_RESET_REQUESTED.'
    )
    assert '_on_midnight_reset_requested' in text, (
        'main.py does not define _on_midnight_reset_requested handler.'
    )
