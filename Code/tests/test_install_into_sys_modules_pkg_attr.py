"""tests/test_install_into_sys_modules_pkg_attr.py
============================================================================
Wizard-bug follow-up #3 (2026-04-20) — package-attribute install proof.

Bug: ``api_client.install_into_sys_modules()`` only updated
``sys.modules`` but Python's ``from X import Y`` resolves via the parent
package's attribute, not via sys.modules lookup. So a module that did
``from modules import settings_db`` (even from a function-scope LAZY
import) AFTER install_into_sys_modules would STILL get the REAL
settings_db if the modules package's ``settings_db`` attribute was
populated by an earlier real-module import.

Symptom in production (WDAG/client mode log, 2026-04-20):
  utils.app_state.load_active_scope_from_settings failed:
  database.initialize() must be called before get_connection()

The fix: install_into_sys_modules now ALSO setattrs on the modules
package, so every ``from modules import X`` (lazy or eager,
function-scope or module-scope) routes through the proxy.

Exception by design: ``excel_exporter`` now stays LOCAL even in client
mode because it writes to a user-chosen filesystem path. The real
module resolves its data-layer dependencies lazily at call time, so it
still reads through the installed proxies while writing on the client.

Tests below:
  1. Bug-reproducer: import the REAL submodule first (populating the
     pkg attr), then install proxies, then ``from modules import X``
     — must return the proxy (would have returned REAL pre-fix).
  2. Lazy-import simulation: a function calling ``from modules import
     settings_db`` AFTER install must get the proxy.
  3. Direct sys.modules consumer: ``import modules.settings_db`` after
     install must return the proxy.
  4. All proxy entries get both updates: sys.modules AND pkg attr.
"""

from __future__ import annotations

import importlib
import sys

import pytest


@pytest.fixture
def isolated_modules_pkg(monkeypatch):
    """Save / restore the ``modules`` package attribute state and the
    sys.modules entries for proxied submodules. Without this teardown,
    a test that swaps in a proxy poisons every subsequent test that
    expects the real module."""
    import modules as _modules_pkg
    from modules import api_client

    proxied = (
        'cases_db', 'history_db', 'column_meta_db', 'mapping_db',
        'settings_db', 'status_db', 'import_writer', 'case_service',
        'import_validator', 'excel_importer', 'excel_exporter', 'logic',
    )

    saved_attrs: dict = {}
    saved_sys: dict = {}
    for name in proxied:
        saved_attrs[name] = getattr(_modules_pkg, name, None)
        saved_sys[name] = sys.modules.get(f'modules.{name}')

    yield _modules_pkg, api_client

    # Restore every (attr, sys.modules) we touched.
    for name in proxied:
        if saved_attrs[name] is None:
            if hasattr(_modules_pkg, name):
                delattr(_modules_pkg, name)
        else:
            setattr(_modules_pkg, name, saved_attrs[name])
        if saved_sys[name] is None:
            sys.modules.pop(f'modules.{name}', None)
        else:
            sys.modules[f'modules.{name}'] = saved_sys[name]


# ────────────────────────────────────────────────────────────────────────
# 1. Bug reproducer — pre-existing real attribute must be REPLACED
# ────────────────────────────────────────────────────────────────────────
def test_install_replaces_pre_existing_real_attribute(isolated_modules_pkg):
    """The exact production failure mode: a module imported the REAL
    settings_db FIRST (populating modules.settings_db attribute), then
    install_into_sys_modules ran. Without the pkg-attr fix, every
    later ``from modules import settings_db`` returned the REAL.
    """
    modules_pkg, api_client = isolated_modules_pkg

    # Simulate the early import: pull in the REAL settings_db. After
    # this, modules.settings_db (attr) AND sys.modules['modules.settings_db']
    # both point to the real module.
    real_settings_db = importlib.import_module('modules.settings_db')
    assert getattr(modules_pkg, 'settings_db') is real_settings_db, \
        'sanity: real import should set the pkg attribute'

    # Now run install_into_sys_modules.
    api_client.install_into_sys_modules()

    # POST-FIX invariant: BOTH sys.modules AND the pkg attribute now
    # point to the proxy. The pre-fix code only updated sys.modules,
    # leaving the attribute pointing at the real module.
    assert sys.modules['modules.settings_db'] is api_client.settings_db, \
        'sys.modules must hold the proxy after install'
    assert getattr(modules_pkg, 'settings_db') is api_client.settings_db, (
        'PKG-ATTR INVARIANT VIOLATED: modules.settings_db attribute is '
        f'{getattr(modules_pkg, "settings_db")!r}, expected the proxy. '
        'This is the exact bug that caused the WDAG client crash on '
        '2026-04-20 — load_active_scope_from_settings hit the REAL DB.'
    )


# ────────────────────────────────────────────────────────────────────────
# 2. Lazy-import simulation — the app_state.py call site
# ────────────────────────────────────────────────────────────────────────
def test_lazy_from_import_after_install_returns_proxy(isolated_modules_pkg):
    """Mirrors ``utils.app_state.load_active_scope_from_settings``
    which does ``from modules import settings_db`` INSIDE a function.
    Pre-fix: this returned the REAL even after install. Post-fix:
    proxy.
    """
    modules_pkg, api_client = isolated_modules_pkg

    # Pre-populate the real submodule (mimics any earlier importer).
    importlib.import_module('modules.settings_db')

    api_client.install_into_sys_modules()

    # Simulate the lazy import inside a function body.
    def _lazy_caller():
        from modules import settings_db
        return settings_db

    resolved = _lazy_caller()
    assert resolved is api_client.settings_db, (
        f'lazy from-import returned {type(resolved).__name__}, '
        'expected _RemoteModule. Pkg-attr fix not in effect.'
    )


# ────────────────────────────────────────────────────────────────────────
# 3. import-X.Y consumer (uses sys.modules path)
# ────────────────────────────────────────────────────────────────────────
def test_import_modules_settings_db_after_install_returns_proxy(
    isolated_modules_pkg,
):
    modules_pkg, api_client = isolated_modules_pkg
    importlib.import_module('modules.settings_db')
    api_client.install_into_sys_modules()

    # Force a fresh import statement evaluation.
    import modules.settings_db as _sdb
    assert _sdb is api_client.settings_db


# ────────────────────────────────────────────────────────────────────────
# 4. All installed proxies get both updates
# ────────────────────────────────────────────────────────────────────────
def test_install_updates_both_sys_modules_and_pkg_attr_for_every_proxy(
    isolated_modules_pkg,
):
    modules_pkg, api_client = isolated_modules_pkg

    # Pre-populate every real submodule so we test the REPLACE path.
    proxied = (
        'cases_db', 'history_db', 'column_meta_db', 'mapping_db',
        'settings_db', 'status_db', 'import_writer', 'case_service',
        'import_validator', 'excel_importer', 'logic',
    )
    for name in proxied:
        importlib.import_module(f'modules.{name}')

    api_client.install_into_sys_modules()

    for name in proxied:
        sys_entry = sys.modules.get(f'modules.{name}')
        attr_entry = getattr(modules_pkg, name, None)
        assert isinstance(sys_entry, api_client._RemoteModule), (
            f'sys.modules[modules.{name}] is {type(sys_entry).__name__}, '
            'expected _RemoteModule'
        )
        assert isinstance(attr_entry, api_client._RemoteModule), (
            f'modules.{name} attribute is {type(attr_entry).__name__}, '
            'expected _RemoteModule (pkg-attr fix not applied)'
        )
        # And both must point to the SAME proxy object so later code
        # that uses either path sees identical state.
        assert sys_entry is attr_entry, (
            f'modules.{name}: sys.modules entry and pkg attr diverged'
        )


def test_install_leaves_excel_exporter_local_and_usable(
    isolated_modules_pkg, monkeypatch, tmp_path,
):
    """Export writes must stay local even after proxy install."""
    modules_pkg, api_client = isolated_modules_pkg

    # Simulate a stale proxy left behind by an earlier install call.
    sys.modules['modules.excel_exporter'] = api_client.excel_exporter
    setattr(modules_pkg, 'excel_exporter', api_client.excel_exporter)

    class _CasesProxy:
        def get_all_with_status(self, *, scope=None):
            del scope
            return [{
                'id': 1,
                'mark_text': 'Proxy Brand',
                'country': 'UAE',
                'app_no': 'TM-001',
                'exp_date_is_na': 0,
                'status_name': 'Active',
            }]

    class _ColumnMetaProxy:
        def get_all(self, _scope):
            return []

    api_client.install_into_sys_modules()
    monkeypatch.setattr(modules_pkg, 'cases_db', _CasesProxy())
    monkeypatch.setattr(modules_pkg, 'column_meta_db', _ColumnMetaProxy())
    sys.modules['modules.cases_db'] = modules_pkg.cases_db
    sys.modules['modules.column_meta_db'] = modules_pkg.column_meta_db

    exporter = importlib.import_module('modules.excel_exporter')
    assert not isinstance(exporter, api_client._RemoteModule)

    out = tmp_path / 'proxy-export.xlsx'
    count = exporter.export_cases(out)
    assert count == 1
    assert out.exists()
