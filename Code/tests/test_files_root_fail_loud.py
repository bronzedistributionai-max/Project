"""2026-04-24 — regression tests for AUDIT finding F-001.

F-001: ``utils.files_root.get()`` wrapped its entire config-driven
path resolution in ``except Exception: pass`` and returned the local
``helpers.CASE_FILES_DIR`` as a silent fallback. That meant a broken
or partially invalid client config (malformed JSON, missing required
field, DPAPI/token failure, tampered role) did NOT stop attachment
I/O from a client machine — it rerouted it to the client's local disk.
The database kept pointing at the row, but the file landed in the
wrong filesystem root, splitting attachment state away from the
configured UNC share.

The fix:
  * ``app_config.exists() == False``  → return local (genuine standalone).
  * ``app_config.exists() == True``   → any failure propagates
    as ``ConfigError`` (or whatever ``app_config`` raises) so the
    caller sees a real configuration error instead of a wrong root.
  * The standalone / server happy paths that actually depend on
    returning local disk are preserved.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Test scaffolding: point app_config at a temp file per test ────────

@pytest.fixture
def cfg_path(monkeypatch, tmp_path):
    """Redirect utils.app_config.CONFIG_PATH at a temp file for each
    test, resetting the module cache before and after so no config
    state leaks between tests."""
    from utils import app_config

    tmp = tmp_path / 'app_config.json'
    monkeypatch.setattr(app_config, 'CONFIG_PATH', tmp)
    app_config.invalidate_cache()
    yield tmp
    app_config.invalidate_cache()


def _write_config(cfg_path: Path, body: dict | str) -> None:
    """Write ``body`` to ``cfg_path``. Dict is JSON-encoded; str is
    written verbatim (for malformed-JSON cases)."""
    if isinstance(body, dict):
        cfg_path.write_text(json.dumps(body), encoding='utf-8')
    else:
        cfg_path.write_text(body, encoding='utf-8')


# ── Happy paths that MUST keep working ────────────────────────────────

def test_no_config_returns_local_case_files_dir(cfg_path):
    """Standalone / first-run: no config file on disk → local root.
    This path is exercised on every fresh install."""
    from utils import files_root, helpers
    assert not cfg_path.exists()
    assert files_root.get() == helpers.CASE_FILES_DIR


def test_standalone_role_returns_local(cfg_path):
    """Config exists but role='standalone' → local root."""
    from utils import files_root, helpers
    _write_config(cfg_path, {'role': 'standalone', 'version': 1})
    assert files_root.get() == helpers.CASE_FILES_DIR


def test_client_role_returns_configured_unc(cfg_path, tmp_path):
    """Config exists, role='client', valid UNC → return that UNC."""
    from utils import files_root
    fake_unc = str(tmp_path / 'share' / 'cases')
    _write_config(cfg_path, {
        'role': 'client', 'version': 1,
        'server_host': 'server.local', 'server_port': 8765,
        'token': 'A' * 64,
        'files_root_unc': fake_unc,
        'staging_unc': str(tmp_path / 'share' / 'staging'),
        'staging_local': str(tmp_path / 'local_staging'),
    })
    assert files_root.get() == Path(fake_unc)


# ── F-001 core: broken configs must FAIL LOUD, not silent-local ──────

def test_malformed_json_raises_instead_of_falling_back(cfg_path):
    """F-001 regression: a malformed config file must not silently
    redirect attachments to local disk."""
    from utils import files_root
    from utils.app_config import ConfigError

    _write_config(cfg_path, '{ this is not valid json')

    with pytest.raises(ConfigError) as excinfo:
        files_root.get()
    # Error should name the malformed config so the operator can find it.
    assert 'malformed' in str(excinfo.value).lower() or 'json' in str(excinfo.value).lower()


def test_client_role_missing_files_root_unc_raises(cfg_path, tmp_path):
    """F-001 regression: a client config missing ``files_root_unc`` is a
    misconfiguration that the pre-fix code silently converted into a
    local-disk write. Now it must raise."""
    from utils import files_root
    from utils.app_config import ConfigError

    _write_config(cfg_path, {
        'role': 'client', 'version': 1,
        'server_host': 'server.local', 'server_port': 8765,
        'token': 'A' * 64,
        # files_root_unc intentionally omitted
        'staging_unc': str(tmp_path / 'share' / 'staging'),
        'staging_local': str(tmp_path / 'local_staging'),
    })
    with pytest.raises(ConfigError):
        files_root.get()


def test_invalid_role_raises(cfg_path):
    """F-001 regression: a tampered role field must raise, not be
    silently replaced by local disk."""
    from utils import files_root
    from utils.app_config import ConfigError

    _write_config(cfg_path, {'role': 'bogus-role', 'version': 1})

    with pytest.raises(ConfigError):
        files_root.get()


def test_non_dict_root_raises(cfg_path):
    """Another malformed shape: JSON is valid but the root is not an
    object (e.g. a list). Must raise."""
    from utils import files_root
    from utils.app_config import ConfigError

    _write_config(cfg_path, '["not a dict"]')
    with pytest.raises(ConfigError):
        files_root.get()


# ── Caller path: file_manager.get_case_folder must also fail loud ──────

def test_file_manager_propagates_config_error_and_creates_no_local_folder(
    cfg_path, tmp_path, monkeypatch,
):
    """End-to-end: a broken client config must not let
    ``file_manager.get_case_folder`` create a local folder on the
    client machine. Pre-fix the function silently mkdir'd the local
    ``helpers.CASE_FILES_DIR / <case_id>`` path."""
    from utils.app_config import ConfigError

    # Point helpers.CASE_FILES_DIR at a clean temp dir so we can prove
    # nothing was created there.
    from utils import helpers
    sandbox = tmp_path / 'local_case_files'
    monkeypatch.setattr(helpers, 'CASE_FILES_DIR', sandbox)

    _write_config(cfg_path, '{ malformed')

    from modules import file_manager
    # Clear the get_case_folder cache so our probe hits the real
    # resolution, not a stale hit from a previous test.
    file_manager._known_case_folders.clear()

    with pytest.raises(ConfigError):
        file_manager.get_case_folder(12345)

    # Sandbox must not contain a case folder as a side-effect of the
    # failed resolution.
    assert not (sandbox / '12345').exists()
