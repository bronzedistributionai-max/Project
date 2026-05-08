"""TST-01 FIX (2026-04-17): rewritten as proper pytest.

The previous file was a pre-pytest print-script with zero ``assert``
statements and, worse, called ``database.initialize()`` without a
``db_path=`` argument — which landed on the developer's PRODUCTION
DB at %LOCALAPPDATA%\\TrademarkMonitor\\data\\app.db. Running the
test suite could destroy real user data.

Now:
  * Uses ``tmp_path`` so no test touches the production DB.
  * Real ``assert`` statements verify atomicity behaviour.
  * Covered by the autouse ``_prevent_prod_db_usage`` fixture in
    conftest.py as a belt-and-braces guard.
"""
from __future__ import annotations

import logging

import pytest

from modules import database, settings_db
from utils.setting_keys import NotificationKeys, SystemKeys


def test_settings_preserved_after_failed_reset(tmp_path):
    """Mid-transaction error rolls back — settings survive."""
    database.initialize(db_path=tmp_path / 'atomic_reset.db')
    settings_db.insert_defaults()
    conn = database.get_connection()
    before = list(settings_db.get_by_category('system'))
    assert before, 'defaults should be populated before the test'

    try:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM app_settings')
        settings_db.insert_defaults(conn=conn)
        # Simulated failure AFTER inserting — rollback must erase both
        # the DELETE and the INSERTs.
        raise ValueError('simulated failure')
    except ValueError:
        conn.rollback()

    after = list(settings_db.get_by_category('system'))
    assert len(after) == len(before), (
        'rollback failed: settings count changed after simulated failure'
    )


def test_settings_reset_clean_commit(tmp_path):
    """Happy path: DELETE + INSERT + COMMIT succeeds without error."""
    database.initialize(db_path=tmp_path / 'atomic_reset_ok.db')
    settings_db.insert_defaults()
    conn = database.get_connection()

    conn.execute('BEGIN IMMEDIATE')
    conn.execute('DELETE FROM app_settings')
    settings_db.insert_defaults(conn=conn)
    conn.commit()

    settings = list(settings_db.get_by_category('system'))
    assert settings, 'settings should be repopulated after clean reset'


def test_restore_defaults_reseeds_values_and_fires_post_write_hooks(
    tmp_path, monkeypatch,
):
    """Issue 7: public restore_defaults() must own the whole reset flow.

    It should:
      * restore seeded values (not leave custom overrides behind)
      * invalidate caches only after COMMIT
      * synchronously fire post-write hooks so server-side derived caches
        can refresh immediately
    """
    database.initialize(db_path=tmp_path / 'restore_defaults.db')
    settings_db.insert_defaults()
    settings_db.set_value(SystemKeys.MAX_BACKUPS, '42')
    settings_db.set_value(NotificationKeys.ALERT_THRESHOLD, '14')

    seen: list[set[str]] = []
    monkeypatch.setattr(
        settings_db,
        '_fire_post_write_hooks',
        lambda keys: seen.append(set(keys)),
    )

    settings_db.restore_defaults()

    assert settings_db.get(SystemKeys.MAX_BACKUPS) == '5'
    assert settings_db.get(NotificationKeys.ALERT_THRESHOLD) == '30'
    assert seen, 'restore_defaults must fire post-write hooks'
    assert NotificationKeys.ALERT_THRESHOLD in seen[0]


def test_restore_defaults_rolls_back_on_failure(tmp_path, monkeypatch):
    """Issue 7: a failed reset must not leave the settings table empty."""
    database.initialize(db_path=tmp_path / 'restore_defaults_rollback.db')
    settings_db.insert_defaults()
    settings_db.set_value(SystemKeys.MAX_BACKUPS, '42')

    real_apply = settings_db._apply_default_rows

    def _boom(conn, defaults):
        real_apply(conn, defaults)
        raise RuntimeError('simulated restore failure')

    monkeypatch.setattr(settings_db, '_apply_default_rows', _boom)

    with pytest.raises(RuntimeError, match='simulated restore failure'):
        settings_db.restore_defaults()

    assert settings_db.get(SystemKeys.MAX_BACKUPS) == '42', (
        'restore_defaults rollback failed: user value was lost after the '
        'simulated mid-reset error'
    )


def test_restore_defaults_logs_hook_failure_but_keeps_committed_defaults(
    tmp_path, monkeypatch, caplog,
):
    """Issue 7 hardening: post-write hook failures are post-commit only.

    The reset must still commit the seeded defaults, and the failure must
    surface in logs so derived-state drift cannot stay silent.
    """
    database.initialize(db_path=tmp_path / 'restore_defaults_hook_fail.db')
    settings_db.insert_defaults()
    settings_db.set_value(SystemKeys.MAX_BACKUPS, '42')

    def _failing_hook(keys: set[str]) -> None:
        raise RuntimeError(f'hook boom for {sorted(keys)!r}')

    monkeypatch.setattr(settings_db, '_post_write_hooks', [_failing_hook])

    with caplog.at_level(logging.ERROR, logger=settings_db.logger.name):
        settings_db.restore_defaults()

    assert settings_db.get(SystemKeys.MAX_BACKUPS) == '5'
    assert any(
        'post-write hook' in rec.getMessage()
        and '_failing_hook' in rec.getMessage()
        for rec in caplog.records
    ), 'restore_defaults must log hook failures so derived-state drift is visible'
