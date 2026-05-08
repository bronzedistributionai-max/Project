"""2026-04-24 — regression tests for AUDIT finding F-025.

F-025: ``excel_importer.read_file`` (and the sibling preview helpers
``get_sheet_names`` / ``get_headers``) are on the RPC read allowlist.
None of them validate that the supplied ``path`` argument is under the
configured staging directory. An authenticated RPC client could
therefore pass any absolute server-local path and the server would
open+parse any workbook-parseable file on disk — turning the importer
into a general-purpose server file reader.

The fix: the RPC dispatcher rejects an incoming call to any of these
three ``excel_importer`` functions whose ``path`` does not resolve
under ``app_config.get_staging_paths()[1]`` (``staging_local``). The
in-process call path (standalone / local UI) is unaffected because
the check runs inside ``_dispatch_sync`` — not inside the functions
themselves — so the local import flow that picks ANY file from the
user's disk keeps working.

Verification criteria from the audit:
    1. Place a valid .xlsx outside staging.
    2. RPC-call excel_importer.read_file against it.
    3. Pre-fix: workbook rows come back.
    4. Post-fix: the call fails loudly with a PermissionError.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def staging_setup(tmp_path, monkeypatch):
    """Build a server-side environment with staging configured at a
    temp directory. Returns ``(staging_local, outside_dir)``."""
    staging_local = tmp_path / 'staging'
    staging_local.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()

    # Point app_config at a throwaway config with staging paths set so
    # ``get_staging_paths()`` returns our temp directory.
    from utils import app_config
    cfg_path = tmp_path / 'app_config.json'
    cfg_path.write_text(json.dumps({
        'role': 'server', 'version': 1,
        'bind_host': '0.0.0.0', 'bind_port': 8765,
        'token': 'A' * 64,
        'files_root_local': str(tmp_path / 'files'),
        'files_root_unc': str(tmp_path / 'share_files'),
        'staging_local': str(staging_local),
        'staging_unc': str(tmp_path / 'share_staging'),
    }))
    monkeypatch.setattr(app_config, 'CONFIG_PATH', cfg_path)
    app_config.invalidate_cache()
    yield staging_local, outside
    app_config.invalidate_cache()


@pytest.fixture
def rpc_client(tmp_path, staging_setup):
    """End-to-end RPC client bound to the real dispatcher."""
    from modules import database
    from server import rpc_app

    db_path = tmp_path / 'f025_rpc.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)

    rpc_app.configure('test-token')
    rpc_app.set_init_error(None)
    with TestClient(rpc_app.app) as c:
        yield c
    database.close_all()
    rpc_app.configure('')


def _write_dummy_xlsx(path: Path) -> None:
    """Write a minimal valid .xlsx so read_file has something to parse
    if the guard lets the call through (pre-fix state)."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['col_a', 'col_b'])
    ws.append(['hello', 7])
    wb.save(path)


def _post_rpc(client: TestClient, payload: dict):
    from utils import rpc_types
    return client.post(
        '/rpc',
        content=rpc_types.dumps(payload),
        headers={
            'Authorization': 'Bearer test-token',
            'X-Caller-User': 'alice',
            # F-003 (audit fix, 2026-04-28): X-Caller-Scope is now a hard
            # gate at the server. Tests that exercise scope-agnostic flows
            # must still send a valid scope so the request is dispatched.
            'X-Caller-Scope': 'trademarks',
            'Content-Type': 'application/json',
        },
    )


# ── F-025 core: RPC must refuse an out-of-staging path ────────────────

def test_rpc_read_file_outside_staging_is_rejected(rpc_client, staging_setup):
    """F-025 regression: reading an out-of-staging workbook via RPC
    must return a PermissionError, not the workbook's rows."""
    _staging_local, outside = staging_setup
    evil_path = outside / 'outside_staging.xlsx'
    _write_dummy_xlsx(evil_path)

    r = _post_rpc(rpc_client, {
        'module': 'excel_importer',
        'function': 'read_file',
        'args': [str(evil_path), None],
    })
    assert r.status_code == 200  # errors come back as 200 + error body
    body = r.json()
    assert 'error' in body, (
        f'F-025 regression: RPC accepted an out-of-staging read and '
        f'returned data. Response: {body}'
    )
    err = body['error']
    assert err.get('class') == 'PermissionError', (
        f'Expected PermissionError, got {err}'
    )
    msg = err.get('message', '').lower()
    assert 'staging' in msg or 'f-025' in msg, (
        f'Expected error message to name the staging boundary. Got: {msg}'
    )


def test_rpc_get_sheet_names_outside_staging_is_rejected(rpc_client, staging_setup):
    """Same class of leak via the sibling preview API —
    ``get_sheet_names`` reads the workbook just enough to enumerate its
    sheets. Same guard must apply."""
    _staging_local, outside = staging_setup
    evil_path = outside / 'sheets_probe.xlsx'
    _write_dummy_xlsx(evil_path)

    r = _post_rpc(rpc_client, {
        'module': 'excel_importer',
        'function': 'get_sheet_names',
        'args': [str(evil_path)],
    })
    assert r.status_code == 200
    body = r.json()
    assert 'error' in body
    assert body['error'].get('class') == 'PermissionError'


def test_rpc_get_headers_outside_staging_is_rejected(rpc_client, staging_setup):
    """And the third one — ``get_headers`` opens the workbook to read
    the first row."""
    _staging_local, outside = staging_setup
    evil_path = outside / 'headers_probe.xlsx'
    _write_dummy_xlsx(evil_path)

    r = _post_rpc(rpc_client, {
        'module': 'excel_importer',
        'function': 'get_headers',
        'args': [str(evil_path)],
    })
    assert r.status_code == 200
    body = r.json()
    assert 'error' in body
    assert body['error'].get('class') == 'PermissionError'


# ── Happy path: a staged file still works ─────────────────────────────

def test_rpc_read_file_inside_staging_still_works(rpc_client, staging_setup):
    """Regression guard for the legitimate UX: a file that IS under the
    staging directory must still be readable via RPC — otherwise we'd
    break the normal import flow."""
    staging_local, _outside = staging_setup
    staged_path = staging_local / 'import_session_abc' / 'file.xlsx'
    staged_path.parent.mkdir()
    _write_dummy_xlsx(staged_path)

    r = _post_rpc(rpc_client, {
        'module': 'excel_importer',
        'function': 'read_file',
        'args': [str(staged_path), None],
    })
    assert r.status_code == 200
    body = r.json()
    assert 'error' not in body, (
        f'Staged read was rejected — the guard is over-broad. Response: {body}'
    )
    # The result is a list of row dicts.
    result = body.get('result')
    assert isinstance(result, list)
    assert len(result) >= 1


# ── Path traversal / adversarial inputs ────────────────────────────────

def test_rpc_read_file_with_dotdot_escape_is_rejected(rpc_client, staging_setup):
    """A path like ``<staging_local>/../outside/file.xlsx`` must not
    bypass the guard. ``_is_under`` uses realpath/normcase so the
    traversal resolves to the outside directory and gets rejected."""
    _staging_local, outside = staging_setup
    evil_path = outside / 'traversal.xlsx'
    _write_dummy_xlsx(evil_path)
    # Construct a traversal form that CLAIMS to be under staging but
    # realpath resolves to ``outside``.
    traversal = _staging_local.parent / 'staging' / '..' / 'outside' / 'traversal.xlsx'

    r = _post_rpc(rpc_client, {
        'module': 'excel_importer',
        'function': 'read_file',
        'args': [str(traversal), None],
    })
    assert r.status_code == 200
    body = r.json()
    assert 'error' in body
    assert body['error'].get('class') == 'PermissionError'


def test_rpc_read_file_with_missing_path_argument_is_rejected(rpc_client, staging_setup):
    """Defence-in-depth: a call with no ``path`` argument must not
    silently succeed or hit an obscure AttributeError. The guard
    treats missing path as a rejected call."""
    r = _post_rpc(rpc_client, {
        'module': 'excel_importer',
        'function': 'read_file',
        'args': [],
    })
    assert r.status_code == 200
    body = r.json()
    assert 'error' in body
    # Either the new guard or the downstream function must reject it;
    # the point is the server never reads anything.
    # Acceptable rejections:
    #   * PermissionError — guard rejected it explicitly (preferred post-fix)
    #   * TypeError — downstream signature check
    #   * FileNotFoundError — path validation in read_file
    #   * RuntimeError — TypeError wrapped by rpc_app's safe-list (pre-fix)
    assert body['error'].get('class') in (
        'PermissionError', 'TypeError', 'FileNotFoundError', 'RuntimeError',
    )
