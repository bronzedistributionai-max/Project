"""Tests for database._resolve_connection_timeout (D-02).

Validates clamping behavior and graceful fallback when settings_db is
unavailable or returns invalid values.
"""

from __future__ import annotations

import pytest

from modules import database


def test_default_main_timeout(monkeypatch) -> None:
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int',
                        lambda k, default=0: default)
    assert database._resolve_connection_timeout(is_main=True) == \
        database._DB_MAIN_TIMEOUT_DEFAULT


def test_default_background_timeout(monkeypatch) -> None:
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int',
                        lambda k, default=0: default)
    assert database._resolve_connection_timeout(is_main=False) == \
        database._DB_BG_TIMEOUT_DEFAULT


def test_main_timeout_clamped_low(monkeypatch) -> None:
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int', lambda k, default=0: 1)
    lo, _hi = database._DB_MAIN_TIMEOUT_RANGE
    assert database._resolve_connection_timeout(is_main=True) == lo


def test_main_timeout_clamped_high(monkeypatch) -> None:
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int', lambda k, default=0: 9999)
    _lo, hi = database._DB_MAIN_TIMEOUT_RANGE
    assert database._resolve_connection_timeout(is_main=True) == hi


def test_bg_timeout_clamped_high(monkeypatch) -> None:
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int', lambda k, default=0: 9999)
    _lo, hi = database._DB_BG_TIMEOUT_RANGE
    assert database._resolve_connection_timeout(is_main=False) == hi


def test_settings_failure_falls_back_to_default(monkeypatch) -> None:
    from modules import settings_db

    def boom(*_a, **_k):
        raise RuntimeError('settings unavailable')

    monkeypatch.setattr(settings_db, 'get_int', boom)
    assert database._resolve_connection_timeout(is_main=True) == \
        database._DB_MAIN_TIMEOUT_DEFAULT
    assert database._resolve_connection_timeout(is_main=False) == \
        database._DB_BG_TIMEOUT_DEFAULT
