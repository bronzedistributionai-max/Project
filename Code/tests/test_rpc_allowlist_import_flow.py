"""2026-04-23 — RPC allowlist regression tests for the client import flow.

The client's import_window calls several module functions that are
proxied through the RPC dispatcher in client mode. Each call must
be whitelisted in ``server.rpc_app.READ_FUNCTIONS`` or
``WRITE_FUNCTIONS`` — anything not listed returns 403 and the
client surfaces "Could not process the file data ... not on the
RPC allowlist".

Three gaps were found in the wild on 2026-04-23:

  * ``column_meta_db.get_user_columns`` was missing.
    Called at ``import_window.py`` line 1261 BEFORE any column is
    created, to snapshot the "before" set for cancel-time cleanup.
    Every client import failed with 403 at this point.

  * ``import_validator.validate`` was missing.
    The allowlist had stale ``validate_rows`` / ``validate_row``
    names that no longer exist as functions in ``import_validator``.
    The actual entrypoint the flow calls is ``validate``.

  * ``excel_importer.read_file`` was missing.
    The allowlist had the stale name ``read_workbook``. The actual
    entrypoint the flow calls is ``read_file`` (api_client.py line
    1041 already had a 600s timeout entry for it, confirming the
    intent was always to expose it — only the server-side
    allowlist entry was missed).

These tests pin each entry. A future cleanup that removes one of
them without migrating to a new name trips this suite.
"""

from __future__ import annotations

import inspect

import pytest


@pytest.fixture(scope='module')
def allowlist():
    """Union of READ_FUNCTIONS + WRITE_FUNCTIONS as ``(module, func)`` pairs."""
    from server import rpc_app
    pairs: set[tuple[str, str]] = set()
    for mod, funcs in rpc_app.READ_FUNCTIONS.items():
        for fn in funcs:
            pairs.add((mod, fn))
    for mod, funcs in rpc_app.WRITE_FUNCTIONS.items():
        for fn in funcs:
            pairs.add((mod, fn))
    return pairs


# ── The 3 functions the 2026-04-23 fix restored ────────────────────────

@pytest.mark.parametrize('module_name,func_name', [
    ('column_meta_db', 'get_user_columns'),
    ('import_validator', 'validate'),
    ('excel_importer', 'read_file'),
])
def test_import_flow_function_is_on_rpc_allowlist(
    allowlist, module_name, func_name,
):
    """Each function the client import_window calls via RPC MUST be
    in the allowlist — a 403 here aborts the import with a
    user-visible "could not process the file data" dialog.
    """
    assert (module_name, func_name) in allowlist, (
        f'{module_name}.{func_name} is not on the RPC allowlist. '
        f'Client imports via RPC will fail at this step. Add it to '
        f'READ_FUNCTIONS (or WRITE_FUNCTIONS if it mutates state) '
        f'in server/rpc_app.py. See the 2026-04-23 regression commit '
        f'for the evidence chain.'
    )


# ── The functions MUST actually exist in their modules ────────────────

@pytest.mark.parametrize('module_path,func_name', [
    ('modules.column_meta_db', 'get_user_columns'),
    ('modules.import_validator', 'validate'),
    ('modules.excel_importer', 'read_file'),
])
def test_allowlisted_import_function_actually_exists(
    module_path, func_name,
):
    """A whitelisted function that doesn't exist is a footgun — the
    allowlist lies about what the server can dispatch. 2026-04-23
    review found ``validate_rows`` / ``validate_row`` /
    ``read_workbook`` as dead entries; this test prevents the
    reverse (allowlist drift where the function name in the
    allowlist stops matching what the module actually defines).
    """
    import importlib
    mod = importlib.import_module(module_path)
    assert hasattr(mod, func_name), (
        f'{module_path}.{func_name} is on the RPC allowlist but does '
        f'NOT exist as a function in the module. The allowlist entry '
        f'is dead — any client that tries to call it gets 403 '
        f'(is_allowed_function returns True) followed by AttributeError '
        f'deep in the dispatcher. Either restore the function or '
        f'remove the allowlist entry.'
    )
    attr = getattr(mod, func_name)
    assert callable(attr), (
        f'{module_path}.{func_name} exists but is not callable. '
        f'Allowlist entry expects a function.'
    )


# ── Full import flow coverage ─────────────────────────────────────────

class TestImportFlowAllowlistCoverage:
    """Enumerate every module-level call in import_window.py and
    verify each is allowlisted. Catches the NEXT missing entry
    before it hits a user.
    """

    def test_every_import_window_rpc_call_is_allowlisted(self, allowlist):
        """Parse import_window.py for patterns like ``<module>.<func>(``
        where ``<module>`` is one of the known RPC-proxied modules,
        and verify each appears in the allowlist.

        This is a best-effort scan — not 100% static-analysis-complete,
        but enough to catch the class of bug that produced the
        2026-04-23 incident.
        """
        import re
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        src = (root / 'ui' / 'redesign' / 'import_window.py').read_text(encoding='utf-8')

        # The modules that run server-side in client mode. Calls to
        # these from import_window are dispatched via RPC.
        proxied_modules = {
            'cases_db', 'case_service', 'history_db', 'status_db',
            'settings_db', 'column_meta_db', 'mapping_db',
            'import_writer', 'import_validator', 'excel_exporter',
            'excel_importer', 'logic',
        }

        # Regex: ``<module>.<func>(`` at the start of a call. Skips
        # attribute access that isn't a call (e.g. module.CONST).
        pattern = re.compile(
            r'\b(' + '|'.join(proxied_modules) + r')\.(\w+)\s*\(',
        )

        found_calls: set[tuple[str, str]] = set()
        for m in pattern.finditer(src):
            module, func = m.group(1), m.group(2)
            # Skip private helpers — they're never in the allowlist
            # by design (``is_allowed_function`` rejects anything
            # starting with ``_`` via the legacy private-helper gate).
            if func.startswith('_'):
                continue
            found_calls.add((module, func))

        missing = found_calls - allowlist
        assert not missing, (
            f'Import flow calls {len(missing)} function(s) NOT on '
            f'the RPC allowlist. Each will surface to the user as '
            f'"Could not process the file data ... not on the RPC '
            f'allowlist" on the first client import hitting that path.\n'
            f'Missing: {sorted(missing)}\n'
            f'Either add them to READ_FUNCTIONS / WRITE_FUNCTIONS in '
            f'server/rpc_app.py, or verify they run only in a '
            f'non-RPC path (e.g. a local helper on a client-only '
            f'dataclass). If local-only, add a ``# noqa: RPC-allowlist`` '
            f'comment so this test can be extended to skip annotated '
            f'lines in the future.'
        )
