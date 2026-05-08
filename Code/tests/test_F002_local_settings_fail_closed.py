"""2026-04-24 — F-002-class regression tests for ``utils.local_settings``.

The F-002 hunt ("read → fallback → overwrite") found the same pattern
in ``local_settings.py``:

    _read() on malformed file → log + return {}.
    set(key, value) → _read() → data[key] = value → _write().

A corrupt ``local_settings.json`` with N preferences was silently
reduced to ``{key: value}`` — every other preference lost. Same class
of destructive composition as F-002 in ``app_config``.

The fix mirrors F-002's:

    * read-only callers (``get``, ``all``) keep permissive
      degradation — a broken file should not block the UI from
      reading defaults.
    * read-modify-write callers (``set``) use ``_read(strict=True)``
      which raises ``LocalSettingsError`` on parse failure. The
      malformed original stays on disk for repair.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def _isolated_local(monkeypatch, tmp_path):
    from utils import local_settings
    cfg = tmp_path / 'local_settings.json'
    monkeypatch.setattr(local_settings, 'PATH', cfg)
    yield cfg


# ── Core: set() refuses to overwrite a malformed file ──────────────────

def test_set_refuses_to_overwrite_malformed_preferences(_isolated_local):
    """F-002-class: pre-fix this scenario silently replaced a
    10-preference file with a 1-preference file. Post-fix the
    caller gets a loud error; the original stays on disk."""
    from utils import local_settings

    # Seed with a realistic multi-key file, then corrupt it.
    malformed = '{"theme": "dark", "START_ON_B'  # truncated
    _isolated_local.write_text(malformed, encoding='utf-8')

    with pytest.raises(local_settings.LocalSettingsError):
        local_settings.set('theme', 'light')

    # Original malformed content preserved byte-for-byte.
    assert _isolated_local.read_text(encoding='utf-8') == malformed, (
        'F-002-class regression: set() overwrote a malformed file. '
        'User preferences were silently destroyed.'
    )


def test_set_refuses_when_root_is_not_a_dict(_isolated_local):
    """Non-dict root (e.g. someone saved a list) is also malformed
    from the writer's point of view. Same fail-closed."""
    from utils import local_settings

    _isolated_local.write_text('["theme", "dark"]', encoding='utf-8')

    with pytest.raises(local_settings.LocalSettingsError):
        local_settings.set('theme', 'light')

    assert _isolated_local.read_text(encoding='utf-8') == '["theme", "dark"]'


# ── Read-only callers stay permissive ──────────────────────────────────

def test_get_on_malformed_file_falls_back_to_defaults(_isolated_local):
    """UI reading a preference should not fail because the file is
    corrupt — the user should see defaults and the ERROR log line
    alerts operations. Pre-fix AND post-fix behaviour identical for
    this path."""
    from utils import local_settings

    _isolated_local.write_text('{ not json', encoding='utf-8')

    # Defaults come through.
    assert local_settings.get('theme') == local_settings.DEFAULTS['theme']
    assert local_settings.get('START_ON_BOOT') == local_settings.DEFAULTS['START_ON_BOOT']


def test_all_on_malformed_file_returns_defaults(_isolated_local):
    from utils import local_settings

    _isolated_local.write_text('not valid', encoding='utf-8')
    # Should NOT raise; returns defaults.
    result = local_settings.all()
    assert result == local_settings.DEFAULTS


# ── Happy paths: valid file, missing file, explicit read ───────────────

def test_set_on_valid_file_merges_unchanged(_isolated_local):
    """Baseline: a valid existing file is merged with the new setting
    and every other key is preserved."""
    from utils import local_settings

    original = {
        'theme': 'dark',
        'START_ON_BOOT': True,
        'notifications_enabled_on_this_pc': False,
    }
    _isolated_local.write_text(json.dumps(original), encoding='utf-8')

    local_settings.set('theme', 'light')

    on_disk = json.loads(_isolated_local.read_text(encoding='utf-8'))
    assert on_disk == {
        'theme': 'light',
        'START_ON_BOOT': True,
        'notifications_enabled_on_this_pc': False,
    }


def test_set_on_missing_file_creates_fresh(_isolated_local):
    """First-ever save: file doesn't exist, create it with the single
    setting. Pre-fix AND post-fix behaviour identical."""
    from utils import local_settings

    assert not _isolated_local.exists()
    local_settings.set('theme', 'dark')
    on_disk = json.loads(_isolated_local.read_text(encoding='utf-8'))
    assert on_disk == {'theme': 'dark'}
