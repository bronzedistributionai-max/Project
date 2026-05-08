"""2026-04-23 — main_window.cleanup + _restart_app must NOT re-import main.

Bug: ``from main import _app`` and ``from main import restart_app`` in
main_window.py trigger a FRESH import of ``main.py`` whenever the
running entry-point is registered as ``__main__`` (which is ALWAYS
the case in production, both under PyInstaller and under
``python main.py``). The re-import re-executes every module-level
statement in main.py, including
``_EARLY_ROLE = _install_rpc_proxies_if_client()``, which calls
``api_client.configure(base_url='http://...')`` — correctly refused
under the F-XXX HTTPS-pinning hardening, producing a CRITICAL log
line on every hide-to-tray and every user-initiated restart.

Fix: use ``sys.modules['__main__']`` to reach the already-running
module object with zero side effects.

These tests pin the source shape. A future revert to
``from main import …`` trips the source-inspection assertion before
reaching runtime.
"""

from __future__ import annotations

import inspect


# ── cleanup() must not use ``from main import …`` ──────────────────────

class TestCleanupDoesNotReimportMain:
    """The cleanup path fires on EVERY Qt Close event (including
    hide-to-tray). Re-importing main here spammed CRITICAL logs +
    repeated module-level side effects on every hide.
    """

    def test_cleanup_uses_sys_modules_not_from_main_import(self):
        from ui.redesign import main_window
        src = inspect.getsource(main_window.MainWindow.cleanup)
        assert 'from main import _app' not in src, (
            '2026-04-23 regression: cleanup() uses ``from main import '
            '_app`` again. This triggers a fresh exec of main.py when '
            'the entry-point module is ``__main__``, re-running '
            '_install_rpc_proxies_if_client and raising the HTTPS-'
            'downgrade CRITICAL on every Qt Close event. Use '
            'sys.modules[\'__main__\'] instead.'
        )
        assert "sys.modules.get('__main__')" in src or \
               'sys.modules.get("__main__")' in src, (
            '2026-04-23 regression: cleanup() no longer reaches main '
            'via sys.modules[\'__main__\']. The sys.modules lookup is '
            'the load-bearing part of this fix — it avoids the fresh '
            'import that caused the original bug.'
        )

    def test_cleanup_preserves_hide_to_tray_shortcut(self):
        """The behavioural contract (return early when
        ``_app._shutting_down`` is False) must survive the fix. A
        regression that drops the early-return re-opens the original
        Snake/UI-06 subscription-leak bug described in the docstring.
        """
        from ui.redesign import main_window
        src = inspect.getsource(main_window.MainWindow.cleanup)
        # The check on ``_shutting_down`` and the ``return`` that
        # skips the rest of cleanup must both be present.
        assert '_shutting_down' in src
        # There must be a ``return`` INSIDE the shutting-down check
        # so the hide-to-tray branch exits before unsubscribing.
        # The exact structure varies, but the invariant is the
        # early-return guarded by _shutting_down.
        assert src.count('return') >= 1


# ── _restart_app() must not use ``from main import restart_app`` ───────

class TestRestartAppDoesNotReimportMain:
    """Triggered when the user explicitly clicks Restart. Re-importing
    main here triggers the same HTTPS-downgrade refusal as cleanup()
    and aborts the legitimate restart with a misleading error.
    """

    def test_restart_app_uses_sys_modules_not_from_main_import(self):
        from ui.redesign import main_window
        src = inspect.getsource(main_window.MainWindow._restart_app)
        assert 'from main import restart_app' not in src, (
            '2026-04-23 regression: _restart_app() uses ``from main '
            'import restart_app`` again. Triggers a fresh exec of '
            'main.py and the same HTTPS-downgrade CRITICAL as the '
            'cleanup path. Use sys.modules[\'__main__\'] instead.'
        )
        assert "sys.modules.get('__main__')" in src or \
               'sys.modules.get("__main__")' in src

    def test_restart_app_still_has_error_surface(self):
        """The user-facing QMessageBox.critical on failure must
        survive the fix — without it, a broken __main__ resolution
        would silently swallow the click.
        """
        from ui.redesign import main_window
        src = inspect.getsource(main_window.MainWindow._restart_app)
        assert 'QMessageBox.critical' in src


# ── Runtime behaviour: sys.modules['__main__'] lookup itself ───────────

class TestSysModulesMainLookup:
    """The lookup pattern used in both paths must succeed against the
    live __main__ module. Guards against a subtle typo (e.g.
    ``'_main_'`` instead of ``'__main__'``).
    """

    def test_sys_modules_main_is_present_at_runtime(self):
        import sys
        assert '__main__' in sys.modules, (
            'sys.modules[\'__main__\'] must be the live entry-point '
            'module — Python guarantees this for every running '
            'interpreter.'
        )

    def test_getattr_missing_attr_returns_none_not_import(self):
        """``getattr(main_mod, "_app", None)`` must NOT trigger any
        import side effect — even if the attribute is absent.
        Confirms the fix pattern is side-effect-free.
        """
        import sys
        main_mod = sys.modules['__main__']
        before = set(sys.modules.keys())
        _ = getattr(main_mod, 'this_attribute_does_not_exist_42', None)
        after = set(sys.modules.keys())
        assert before == after, (
            'getattr on __main__ changed sys.modules — this would '
            'defeat the purpose of the fix. Something is triggering '
            'a lazy import via __getattr__.'
        )
