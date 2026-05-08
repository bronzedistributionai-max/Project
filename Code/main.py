"""
main.py
═════════════════════════════════════════════════════════════════════════════
Single Responsibility:
    Entry point — initialize all components in the correct order + wire them + run them.

No direct SQL, no monitoring logic, no UI building — only: coordination + wiring.

Initialization order (critical — do not change):
    1. setup_logging                  ← first thing — all subsequent errors are logged
    2. QApplication                   ← must exist before any QWidget
    3. _setup_database()              ← database + settings defaults + status defaults
    4. _RootWindow (QMainWindow)      ← root window
    5. _setup_services(root)          ← event_bus + notifier + dialog_service + colors + cases_db
    6. _setup_ui(root)                ← MainWindow
    7. _setup_background(root, queue) ← tray + scheduler
    8. _handle_first_run              ← first run logic
    9. QTimer(check_queue)            ← start the loop
   10. app.exec()                     ← last thing — blocks main thread

check_queue (every 1000ms via QTimer):
    _daily_reset() — reset notified_today on a new day
    _drain_queue() — display notifications from notification_queue on main thread
    try/except ← never stops even on exception
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import os
import queue
import sqlite3
import sys
import time

try:
    import msvcrt
    _HAS_MSVCRT = True
except ImportError:
    _HAS_MSVCRT = False  # non-Windows: single-instance lock disabled
import signal
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCloseEvent

# ─────────────────────────────────────────────────────────────────────────
# MAIN-02 FIX (2026-04-17): module-level sentinel for early-config-broken.
# Set to True when app_config.json EXISTS but fails to load (DPAPI
# decryption failure, malformed JSON, schema validation). main() checks
# this AFTER QApplication is created and surfaces a fatal dialog —
# preventing silent client→standalone demotion and data loss. See
# .claude/bug_reports/MAIN_02_silent_client_to_standalone_demotion.md
_EARLY_CLIENT_CONFIG_BROKEN: bool = False
_EARLY_CLIENT_CONFIG_ERROR: str = ''
# Wizard-bug follow-up #2 (2026-04-20): capture the outcome of the
# module-load proxy install so main() can log it once ``logger`` is
# alive. Without this, a silent early-init failure (e.g. WDAG sandbox
# DPAPI quirk, configure raising for a reason we don't expect) leaves
# the user with the cryptic "ProgrammingError: database.initialize()
# must be called before get_connection()" later — and no signal in
# app.log because module-load runs before logging is wired up.
_EARLY_INSTALL_OUTCOME: str = 'not-attempted'  # values: 'not-attempted' | 'installed' | 'skipped:<reason>' | 'failed:<exc>'
_EARLY_INSTALL_TRACEBACK: str = ''
# ─────────────────────────────────────────────────────────────────────────


# ── EARLY ROLE INIT — must precede every ``from modules import …`` line ──
# Bug-fix (post-Snake.md): in client mode the data-layer modules
# (cases_db, status_db, history_db, …) are swapped for RPC proxies by
# ``api_client.install_into_sys_modules()``. Python binds an imported
# name to the module object as it stood AT THE TIME of the import — any
# later ``sys.modules`` substitution is invisible to references that
# were already bound. Therefore the install MUST happen before any
# ``from modules import cases_db`` (or transitive equivalent in
# ``ui.redesign.main_window``) executes. The function below is called
# ONCE at module-load time so the proxies are in place by the time the
# heavy imports lower down execute.
def _install_rpc_proxies_if_client() -> str:
    """Resolve role from ``app_config.json`` and, in client mode, install
    the RPC proxies into ``sys.modules`` BEFORE any data-layer module
    is imported. Returns the resolved role string.

    Pytest is detected and short-circuited to ``standalone`` because
    test files use ``importlib.reload(main)`` patterns that interact
    badly with module-load-time installs. Production entry points
    (PyInstaller .exe, ``python main.py``) never set the pytest
    sentinel and so always run the real path.

    ══════════════════════════════════════════════════════════════════════
    Bug-fix (2026-04-16): first-run client flow data-loss race
    ══════════════════════════════════════════════════════════════════════
    Symptom: on a brand-new client PC (no ``app_config.json`` yet) the
    app would open, the wizard would save ``role=client``, the startup
    health probe would succeed (proving network connectivity), yet the
    main window would show ``Showing 0 of 0 cases`` — the client
    silently read/wrote a local empty DB instead of making RPC calls.

    Root cause: this function was a no-op when the config was missing,
    so the subsequent ``from modules import cases_db`` binding at
    module level resolved to the REAL module. The later
    ``api_client.install_into_sys_modules()`` call in ``main()``
    swapped ``sys.modules["modules.cases_db"]`` — but every file that
    had already done ``from modules import cases_db`` still held a
    local reference to the real module. Python's ``from X import Y``
    copies ``Y`` into the importer's namespace at import time; a
    later ``sys.modules`` mutation is invisible to those already-
    bound names.

    Fix strategy: the race is resolved by the auto-restart safety net
    in ``_resolve_role()``. When the first-run wizard runs in
    ``main()`` and the user picks "client", the config is written,
    and we DETECT that every data-layer name is already bound to the
    real module (not a proxy). The process then auto-restarts; on
    second startup the config is present at module-load time, this
    function installs the proxies BEFORE any ``from modules import
    cases_db`` executes, and everything resolves correctly.

    Note (why we don't pop the wizard here at module-load): we tried
    calling ``FirstRunDialog().exec()`` in this function on first
    launch to install proxies before the data-layer imports below
    ran. That works in ``python main.py`` but crashes inside a
    PyInstaller frozen build — Qt plugin initialisation kicked off
    from a ``QApplication(sys.argv)`` constructor at module-import
    time races the bootloader's ``_MEIxxxx`` extraction and the
    process aborts before any logging handler exists. Keeping the
    wizard inside ``main()`` (after ``setup_logging`` + QApplication
    are both safely initialised) and relying on the explicit restart
    for role=client is the pattern that works in both environments.
    """
    # MAIN-16 FIX (2026-04-17): only gate on ``PYTEST_CURRENT_TEST``, not
    # on ``'pytest' in sys.modules``. The latter false-triggers when a
    # developer's IDE (PyCharm / VSCode Python Test Explorer) pre-
    # imports pytest into the same interpreter before running
    # ``python main.py`` — the module-load proxies would then silently
    # skip installation and the dev-run would hit local DB instead of
    # the server. ``PYTEST_CURRENT_TEST`` is set ONLY while pytest is
    # actively running a test.
    global _EARLY_INSTALL_OUTCOME, _EARLY_INSTALL_TRACEBACK
    if 'PYTEST_CURRENT_TEST' in os.environ or os.environ.get('TRADEM_SKIP_EARLY_CLIENT_INSTALL'):
        _EARLY_INSTALL_OUTCOME = 'skipped:pytest-or-env-flag'
        return "standalone"
    # Defence: this runs at MODULE-LOAD time, before the logger and any
    # QApplication / QMessageBox exist. An uncaught exception here
    # (ImportError from a transitive dep, KeyError on a malformed config,
    # OSError on a locked file, etc.) would silently kill the process —
    # the user sees the splash flicker and a black screen, with no way
    # to diagnose. Catch broadly, emit a stderr breadcrumb for the crash
    # log, and fall back to standalone. The ``_resolve_role`` safety net
    # in main() will then re-read the config under a working QApplication
    # and either restart or surface a proper dialog; the defensive
    # post-check below install_into_sys_modules() also catches the case
    # where client-mode proxies failed to register.
    global _EARLY_CLIENT_CONFIG_BROKEN, _EARLY_CLIENT_CONFIG_ERROR
    try:
        from utils import app_config as _ac
        if not _ac.exists():
            # First launch: no config yet. Fall through to main(), which
            # shows the wizard; ``_resolve_role()`` will auto-restart the
            # process if the user picks "client" so this function runs
            # again with the config in place and installs proxies cleanly.
            _EARLY_INSTALL_OUTCOME = 'skipped:no-config-yet'
            return "standalone"
        try:
            cfg = _ac.load()
        except _ac.ConfigError as cfg_exc:
            # ─────────────────────────────────────────────────────────
            # MAIN-02 FIX (2026-04-17): config EXISTS but cannot be
            # loaded (DPAPI decrypt failed, malformed JSON, schema
            # validation). Previously we silently degraded to standalone
            # — which means a client-configured PC silently writes to
            # a local empty DB (data loss). Now we latch a sentinel so
            # main() shows a fatal dialog once QApplication is alive.
            # ─────────────────────────────────────────────────────────
            if _ac.exists():
                _EARLY_CLIENT_CONFIG_BROKEN = True
                _EARLY_CLIENT_CONFIG_ERROR = f'{type(cfg_exc).__name__}: {cfg_exc}'
                print(
                    f'[TrademarkMonitor] app_config.json exists but is '
                    f'invalid: {_EARLY_CLIENT_CONFIG_ERROR}. Will surface '
                    f'a fatal dialog once QApplication is available.',
                    file=sys.stderr,
                )
            return "standalone"
        role = cfg.get("role", "standalone")
        if role == "client":
            from modules import api_client as _ac_mod
            # Wizard-bug follow-up (2026-04-20):
            # ──────────────────────────────────────────────────────────
            # CAUTION — this function runs at MODULE-LOAD TIME, BEFORE
            # ``logger = logging.getLogger(__name__)`` is bound and
            # BEFORE ``QApplication`` exists. Network calls here are
            # dangerous: a slow / failing probe blocks the import; an
            # unhandled exception silently kills the proxies install
            # and the user sees the cryptic "ProgrammingError:
            # database.initialize() must be called before
            # get_connection()" later when the UI tries to load cases.
            #
            # Therefore we configure the api_client with a PLACEHOLDER
            # base_url (legacy http://) so ``install_into_sys_modules``
            # can run synchronously and bind the proxies into
            # sys.modules BEFORE ``from modules import cases_db`` at
            # the bottom of this file executes. ``main()`` then re-
            # configures the api_client with the PROPER scheme +
            # tls_fingerprint via ``api_client.resolve_endpoint`` —
            # that runs after logging + QApplication are alive, so
            # any failure surfaces as a user-facing dialog instead
            # of a silent module-load fall-through to standalone.
            # ──────────────────────────────────────────────────────────
            _ac_mod.configure(
                base_url=f"http://{cfg['server_host']}:{cfg['server_port']}",
                token=cfg["token"],
            )
            _ac_mod.install_into_sys_modules()
            # Wizard-bug follow-up #2 (2026-04-20): record the install
            # outcome so main() can log it once ``logger`` is alive.
            # Without this, a silent install failure (WDAG sandbox
            # quirks, frozen-PyInstaller import edge cases) is
            # invisible — the user sees only the downstream DB error.
            _EARLY_INSTALL_OUTCOME = 'installed'
        else:
            _EARLY_INSTALL_OUTCOME = f'skipped:role={role!r}'
        return role
    except Exception as exc:
        import sys as _sys
        import traceback as _tb
        # Wizard-bug follow-up #2 (2026-04-20): record the failure so
        # main() can log + surface it once logger + QApplication exist.
        _EARLY_INSTALL_OUTCOME = f'failed:{type(exc).__name__}: {exc}'
        try:
            _EARLY_INSTALL_TRACEBACK = _tb.format_exc()
        except Exception:
            _EARLY_INSTALL_TRACEBACK = ''
        # MAIN-02 FIX: if the config FILE is present, any exception from
        # the load path is critical. Latch the sentinel so main() can
        # show a dialog instead of silently running as standalone.
        try:
            from utils import app_config as _ac_quiet
            if _ac_quiet.exists():
                _EARLY_CLIENT_CONFIG_BROKEN = True
                _EARLY_CLIENT_CONFIG_ERROR = f'{type(exc).__name__}: {exc}'
        except Exception:
            pass
        print(
            f'[TrademarkMonitor] _install_rpc_proxies_if_client fell back '
            f'to standalone due to {type(exc).__name__}: {exc}\n'
            f'main() will re-check the config under a working QApplication.',
            file=_sys.stderr,
        )
        try:
            _tb.print_exc(file=_sys.stderr)
        except Exception:
            pass
        return "standalone"


_EARLY_ROLE: str = _install_rpc_proxies_if_client()

from modules import cases_db, database, notifier, scheduler, settings_db, status_db
from modules import tray
from ui.dialog_service import set_root as _set_dialog_root, show_error as _show_error, show_success as _show_success
from ui.redesign.main_window import MainWindow
from utils import app_config, app_state, colors, event_bus, helpers
from utils import logger as app_logger
from utils.helpers import BACKUPS_DIR
from utils.setting_keys import Events, NotificationKeys, SystemKeys


# Step 16 / Component C / R4-13: app role for the current process.
# Resolved once at startup from app_config.json. Defaults to "standalone"
# when no config file is present, preserving the legacy single-user
# behavior of the original application.
APP_ROLE: str = _EARLY_ROLE
_LATE_WIZARD_RESTART_ENV = 'TRADEM_LATE_WIZARD_CLIENT_RESTART'
_SENTRY_INIT_LAST_OUTCOME: str = 'not-attempted'


def _show_first_run_wizard() -> bool:
    """R3-4: prompt for role + config when app_config.json is missing.

    Returns True if the wizard saved a config (or the user picked
    standalone implicitly), False if the user cancelled and the app
    should fall back to standalone.
    """
    try:
        from PyQt6.QtWidgets import QApplication
        # The wizard needs a QApplication to render. main() creates it
        # AFTER role resolution, so we briefly bootstrap one here.
        app = QApplication.instance() or QApplication(sys.argv)
        from ui.first_run_dialog import FirstRunDialog
        dlg = FirstRunDialog()
        result = dlg.exec()
        return result == FirstRunDialog.DialogCode.Accepted
    except Exception as exc:
        logger.warning("first-run wizard failed: %s — falling back to standalone", exc)
        return False


def _restart_command() -> tuple[str, list[str]]:
    """Return the executable + arguments used for a self-restart."""
    if getattr(sys, 'frozen', False):
        return sys.executable, []
    return sys.executable, [os.path.abspath(__file__)]


def _restart_env(*, late_wizard_client_restart: bool = False) -> dict[str, str]:
    """Return the child environment for a self-restart.

    In PyInstaller onefile builds, a child spawned via ``sys.executable``
    inherits the parent bootloader's private ``_PYI_*`` environment by
    default. PyInstaller's official restart guidance is to set
    ``PYINSTALLER_RESET_ENVIRONMENT=1`` so the child is treated as a fresh
    top-level instance and unpacks its own ``_MEI...`` directory. Without
    that reset, the parent can exit and delete its temporary extraction while
    the restarted child is still importing from ``base_library.zip``.
    ``late_wizard_client_restart`` marks the one expected bootstrap
    restart that can happen after the first-run wizard saves
    ``role=client`` too late for module-load proxy installation. The
    flag is deliberately cleared from all other restart paths so a
    later manual restart does not inherit stale loop-detection state.
    KNOWN LIMITATION: the one-shot loop guard relies on the restarted
    child being launched through this helper (or an equivalent path
    that preserves the environment we pass to the child). A launcher
    that discards env overrides would also discard the sentinel.
    """
    env = os.environ.copy()
    env.pop(_LATE_WIZARD_RESTART_ENV, None)
    if late_wizard_client_restart:
        env[_LATE_WIZARD_RESTART_ENV] = '1'
    if getattr(sys, 'frozen', False):
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return env


def _resolve_role() -> str:
    """Read app_config.json once and return the validated role string.

    Safety net for the first-run data-loss race (see
    ``_install_rpc_proxies_if_client`` docstring): if the module-load
    wizard failed but the wizard in THIS function then produces a
    ``role=client`` config, we must restart the process so the second
    startup sees the config at module-load time. Without the restart,
    ``sys.modules`` would carry the proxies but every ``from modules
    import cases_db`` binding made earlier in this process is already
    pointing at the real module, and the client silently operates on
    a local empty DB.
    """
    global APP_ROLE
    _role_set_by_late_wizard = False
    try:
        if not app_config.exists():
            # R3-4: show first-run wizard. If the user cancels we fall
            # back to standalone (the safest legacy behaviour).
            # MAIN-12 FIX (2026-04-17): honour the wizard's return value.
            # Previously the return was discarded and we fell back to the
            # ``if not app_config.exists()`` re-check — which treats
            # "user cancelled" identically to "wizard crashed", swallowing
            # any actionable diagnostic. Now we log the cancellation
            # explicitly so an operator reviewing a fresh-install log
            # can distinguish "user intentionally picked standalone via
            # Cancel" from "wizard failed silently". The behaviour is
            # unchanged (both outcomes fall back to standalone), only
            # the observability improved.
            _wizard_saved = _show_first_run_wizard()
            app_config.invalidate_cache()  # F-009: re-read after wizard may have written config
            if not _wizard_saved:
                logger.info(
                    'first-run wizard: user cancelled OR the wizard '
                    'encountered an error — continuing as standalone. '
                    'Use the tray menu "Welcome Wizard" entry to '
                    're-open it later.'
                )
            if not app_config.exists():
                APP_ROLE = "standalone"
                return APP_ROLE
            _role_set_by_late_wizard = True
        cfg = app_config.load()
        APP_ROLE = cfg.get("role", "standalone")
    except app_config.ConfigError as exc:
        # R9-4: fail loud on invalid role.
        logger.critical("Invalid app_config.json: %s", exc)
        QMessageBox.critical(None, "Configuration Error", str(exc))
        sys.exit(1)

    # Data-loss race safety net: if a client-role config was written
    # AFTER the module-load phase ran (i.e. the early wizard failed),
    # the real modules/cases_db (and friends) were bound into every
    # importer's namespace before the proxies could be installed. A
    # later sys.modules swap cannot rebind those names — so we hard
    # restart instead. The second startup's module-load phase will
    # see the fresh config, install proxies early, and all data-
    # layer imports will resolve to the proxies as intended.
    if _role_set_by_late_wizard and APP_ROLE == "client":
        _cases_db_mod = sys.modules.get("modules.cases_db")
        _needs_restart = True
        if _cases_db_mod is not None:
            try:
                from modules import api_client as _api_client_mod
                if isinstance(_cases_db_mod, _api_client_mod._RemoteModule):
                    _needs_restart = False  # proxies already in place
            except Exception:
                pass  # fall through to restart for safety
        if _needs_restart:
            if os.environ.get(_LATE_WIZARD_RESTART_ENV) == '1':
                logger.critical(
                    'Client bootstrap requested a second late-wizard '
                    'restart in the restarted child process — expected '
                    'at most once. Refusing to loop.'
                )
                try:
                    QMessageBox.critical(
                        None, 'Client Startup Loop',
                        'Client mode still requires a bootstrap restart '
                        'after the previous restart attempt.\n\n'
                        'This should happen at most once. The application '
                        'will exit now instead of looping.\n\n'
                        'Please relaunch manually and inspect startup '
                        'imports / app_config availability.',
                    )
                except Exception:
                    pass
                sys.exit(1)
            logger.info(
                'First-run wizard saved client mode after module-load '
                'imports were already bound — restarting once so the '
                'RPC proxies can install cleanly on the next startup.'
            )
            try:
                QMessageBox.information(
                    None, 'Restart Required',
                    'Client mode has been configured.\n\n'
                    'The application will now restart to activate the '
                    'connection to the server.',
                )
            except Exception:
                pass
            try:
                _release_single_instance_lock()
            except Exception:
                pass
            # MAIN-07 FIX (2026-04-17): force-remove the lock FILE after
            # releasing the handle, matching restart_app(). Without
            # this, the child goes through stale-lock detection (which
            # has its own races on Windows share-violation); removing
            # the file makes the child's acquisition deterministic.
            try:
                _lock_path = os.path.join(
                    os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
                    'TrademarkMonitor', 'app.lock',
                )
                if os.path.exists(_lock_path):
                    os.remove(_lock_path)
            except Exception as _rm_exc:
                logger.debug('_resolve_role: could not remove lock file: %s', _rm_exc)
            # Production-grade (2026-04-17): try three restart strategies
            # in order of robustness. Windows Sandbox / WDAG have been
            # observed to silently drop subprocess.Popen child processes
            # (the parent exits via os._exit and no child ever appears).
            # QProcess.startDetached runs through Qt's event-driven
            # process management which, empirically, survives Sandbox's
            # aggressive isolation. We still keep subprocess.Popen as a
            # fallback for the dev-mode case (QProcess not yet imported
            # before module-load failures).
            _program, _args = _restart_command()
            _child_env = _restart_env(late_wizard_client_restart=True)
            _restart_ok = False
            _child_pid: int | None = None
            try:
                from PyQt6.QtCore import (
                    QProcess as _QProcess,
                    QProcessEnvironment as _QProcessEnvironment,
                )
                _proc = _QProcess()
                _proc.setProgram(_program)
                _proc.setArguments(_args)
                _qenv = _QProcessEnvironment()
                for _k, _v in _child_env.items():
                    _qenv.insert(_k, _v)
                _proc.setProcessEnvironment(_qenv)
                _ok, _child_pid = _proc.startDetached()
                if _ok:
                    _restart_ok = True
                    logger.info(
                        'Auto-restart via QProcess.startDetached OK, '
                        'child pid=%s', _child_pid,
                    )
            except Exception as _qp_exc:
                logger.warning(
                    'QProcess.startDetached failed (%s) — falling back '
                    'to subprocess.Popen', _qp_exc,
                )
            if not _restart_ok:
                try:
                    import subprocess as _subprocess
                    _p = _subprocess.Popen(
                        [_program, *_args],
                        env=_child_env,
                        creationflags=getattr(
                            _subprocess,
                            'DETACHED_PROCESS',
                            0,
                        ) if getattr(sys, 'frozen', False) else 0,
                    )
                    _restart_ok = True
                    logger.info(
                        'Auto-restart via subprocess.Popen OK, pid=%s',
                        _p.pid,
                    )
                except Exception as _sp_exc:
                    logger.critical(
                        'All auto-restart strategies failed (%s) — user '
                        'must relaunch manually.', _sp_exc,
                    )
            # ─────────────────────────────────────────────────────────────
            # MAIN-11 FIX (2026-04-17): split exit from the failure dialog.
            # Previously os._exit(0) was UNCONDITIONAL and ran immediately
            # after the "Restart Failed" QMessageBox was shown — the dialog
            # flashed for a fraction of a second and the process died
            # before the user could read it. Now:
            #   • on success → exit (parent must die so the child owns
            #     the lock + single-instance slot).
            #   • on failure → DO NOT exit. The dialog is modal; return to
            #     main() with APP_ROLE left at 'standalone' so the user can
            #     read the error, close the dialog at their own pace, and
            #     either relaunch manually or continue in standalone mode.
            # See .claude/bug_reports/new_2026-04-17/MAIN-11_*.md
            # ─────────────────────────────────────────────────────────────
            if _restart_ok:
                os._exit(0)
            # Restart failed — surface the fatal dialog and fall through to
            # main() with standalone role so the user at least has a working
            # app while they diagnose.
            QMessageBox.critical(
                None, 'Restart Failed',
                'The application could not restart itself automatically to '
                'activate client mode. The app will continue in standalone '
                'mode. Please close it and relaunch manually to retry.',
            )
            APP_ROLE = "standalone"

    return APP_ROLE

logger = logging.getLogger(__name__)


def _global_exception_handler(exc_type, exc_value, exc_tb) -> None:
    """Catch unhandled exceptions in the main thread and log them before crash.

    Without this, an unexpected exception silently terminates the process
    with no trace in the log file — making production diagnosis impossible.
    KeyboardInterrupt is intentionally re-raised (not logged) so Ctrl+C works.
    """
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    logger.critical(
        'Unhandled exception — application will terminate',
        exc_info=(exc_type, exc_value, exc_tb),
    )


_previous_excepthook = sys.excepthook
sys.excepthook = _global_exception_handler


# ── Single-instance guard ─────────────────────────────────────────────────
_lock_file_handle = None
_SHOW_SIGNAL_PATH = os.path.join(
    os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
    'TrademarkMonitor', 'show.signal',
)


def _is_process_alive(pid: int) -> bool:
    """Check if a Windows process with the given PID is still running.

    Uses kernel32.OpenProcess with PROCESS_QUERY_LIMITED_INFORMATION —
    the lowest-privilege access right that confirms process existence.
    Returns False on non-Windows or if the process does not exist.
    Returns True if the process exists (even if access is denied, meaning
    the process is owned by another user or elevated).
    """
    if not _HAS_MSVCRT:
        return False
    import ctypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    # ERROR_ACCESS_DENIED (5) means the process exists but we lack permission
    return ctypes.get_last_error() == 5


def _read_pid_from_lock(lock_path: str) -> int | None:
    """Read the PID stored in the lock file. Returns None if unreadable."""
    try:
        with open(lock_path, 'r') as f:
            content = f.read().strip()
        if content:
            return int(content)
    except (OSError, ValueError) as exc:
        logger.debug('_read_pid_from_lock: unreadable lock file %s: %s', lock_path, exc)
    return None


def _break_stale_lock(lock_path: str, stale_pid: int | None) -> bool:
    """Remove a stale lock file so acquisition can be retried.

    MAIN-04 FIX (2026-04-17): return True/False so the caller can
    distinguish a genuinely stale lock (removed successfully) from a
    live holder whose file we could not remove. Previously, a Windows
    share-violation (WinError 32 — another process still holds the
    file) was swallowed as a warning and the caller retried _try_lock
    anyway, wasting time and emitting a misleading "after removing
    stale lock failed" error against a legitimate second-instance
    situation.
    """
    global _lock_file_handle
    if _lock_file_handle is not None:
        try:
            _lock_file_handle.close()
        except Exception as exc:
            logger.debug('_break_stale_lock: close() failed: %s', exc)
        _lock_file_handle = None
    try:
        os.remove(lock_path)
    except FileNotFoundError:
        pass  # already gone — desired outcome
    except OSError as exc:
        # WinError 32 = ERROR_SHARING_VIOLATION: another process still
        # has the file open. This is the live-holder case, NOT stale.
        if getattr(exc, 'winerror', None) == 32:
            logger.info(
                'Lock file held by another process — not stale (WinError 32)',
            )
            return False
        logger.warning('Could not remove stale lock file %s: %s', lock_path, exc)
        return False
    if stale_pid is not None:
        logger.warning('Stale lock removed (PID %d is no longer running)', stale_pid)
    else:
        logger.warning('Stale lock removed (no valid PID found in lock file)')
    return True


def _try_lock(lock_path: str) -> bool:
    """Attempt to open and exclusively lock the file. Returns True on success.

    On success, writes the current PID to the file.
    On failure, closes the file handle and sets _lock_file_handle to None.

    MAIN-03 FIX (2026-04-17): write the PID FIRST, then truncate to
    the PID's length. Previously the sequence was lock → truncate →
    write, which opened a sub-millisecond window where a concurrent
    _read_pid_from_lock() saw an empty file and treated the live
    lock as stale. The new order guarantees the file always contains
    either the full old PID or the full new PID — never an empty
    in-between state.
    """
    global _lock_file_handle
    try:
        _lock_file_handle = open(lock_path, 'a+')
        _lock_file_handle.seek(0)
        msvcrt.locking(_lock_file_handle.fileno(), msvcrt.LK_NBLCK, 1)
        pid_str = str(os.getpid())
        _lock_file_handle.seek(0)
        _lock_file_handle.write(pid_str)
        _lock_file_handle.flush()
        # Truncate to the exact length of pid_str so we do not leave
        # residual bytes from a previous longer PID on this file handle.
        _lock_file_handle.truncate(len(pid_str.encode('ascii')))
        return True
    except Exception as exc:
        # MAIN-14 FIX (2026-04-17): catch ANY exception, not only
        # (OSError, IOError). On Windows, ``msvcrt.locking`` and a
        # few failure paths in ``open`` have historically raised
        # ``ValueError``/``TypeError``/``AttributeError`` under
        # corrupted CRT state (mixed-ABI DLLs, some AV sandboxing,
        # Python 3.13+ changes). The old except caught only IO errors;
        # anything else propagated and — more importantly — left
        # ``_lock_file_handle`` pointing at an open FD that the next
        # ``_try_lock`` call would overwrite, leaking the descriptor
        # indefinitely. The broad catch + unconditional cleanup closes
        # that leak; we log at DEBUG to keep the acquire-retry loop
        # quiet while still preserving forensic detail when an
        # operator enables verbose logging.
        logger.debug(
            '_try_lock: lock acquisition failed (%s: %s) — '
            'releasing any partial handle and returning False.',
            type(exc).__name__, exc,
        )
        if _lock_file_handle is not None:
            try:
                _lock_file_handle.close()
            except Exception as _close_exc:
                logger.debug('_try_lock: close() failed: %s', _close_exc)
            _lock_file_handle = None
        return False


def _acquire_single_instance_lock() -> bool:
    """Try to acquire an exclusive file lock — returns False if another instance holds it.

    If the initial lock attempt fails, checks whether the PID recorded in the
    lock file is still alive (F-18: stale lock detection). If the holder is
    dead or the PID is unreadable, breaks the stale lock and retries once.
    """
    if not _HAS_MSVCRT:
        return True

    lock_path = os.path.join(
        os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
        'TrademarkMonitor', 'app.lock',
    )
    # ─────────────────────────────────────────────────────────────────────
    # MAIN-01 FIX (2026-04-17): wrap os.makedirs in try/except with a %TEMP%
    # fallback. Previously, any OSError (OneDrive lock on %LOCALAPPDATA%,
    # AV quarantine, Group Policy restriction) raised out of main() BEFORE
    # setup_logging() ran — in console=False PyInstaller builds, sys.stderr
    # is None, so the process died silently with no log, no dialog, no
    # diagnostic output at all.
    # ─────────────────────────────────────────────────────────────────────
    try:
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    except OSError as _mkdir_exc:
        import tempfile
        _fallback_dir = os.path.join(tempfile.gettempdir(), 'TrademarkMonitor')
        try:
            os.makedirs(_fallback_dir, exist_ok=True)
            lock_path = os.path.join(_fallback_dir, 'app.lock')
        except OSError as _fb_exc:
            # Both the real and fallback paths are unusable. Give up on the
            # single-instance guard entirely so the app can at least start —
            # duplicate instances are recoverable (DB has its own locking),
            # silent startup failure is not. Emit to stderr if available so
            # a developer running from a console sees the issue.
            if sys.stderr is not None:
                print(
                    f'[TrademarkMonitor] single-instance lock disabled: '
                    f'primary path failed ({_mkdir_exc}), '
                    f'fallback failed ({_fb_exc})',
                    file=sys.stderr,
                )
            return True

    # Retry loop — covers brief overlap during restart (I-05).
    for _ in range(10):
        if _try_lock(lock_path):
            return True
        time.sleep(0.3)

    # Lock failed — check if the holder is still alive
    stale_pid = _read_pid_from_lock(lock_path)
    if stale_pid is not None and _is_process_alive(stale_pid):
        return False  # genuine second instance

    # PID is dead or unreadable — stale lock, break and retry once
    _break_stale_lock(lock_path, stale_pid)
    if _try_lock(lock_path):
        logger.info('Lock acquired after removing stale lock file')
        return True

    logger.error('Failed to acquire lock even after stale lock removal')
    return False


def _write_show_signal() -> None:
    """Write a signal file so the running instance knows to show its window."""
    try:
        with open(_SHOW_SIGNAL_PATH, 'w') as f:
            f.write(str(os.getpid()))
    except Exception as exc:
        logger.debug('_write_show_signal: could not write signal file: %s', exc)


def _check_show_signal() -> None:
    """If a signal file exists, show the main window and delete the file.

    M-14: no longer throttled. The throttle could lose a rapid second
    "show" request between checks. os.path.exists + os.remove is cheap
    enough to run on every tick.
    """
    try:
        os.remove(_SHOW_SIGNAL_PATH)
    except FileNotFoundError:
        return  # no signal file — nothing to do
    except Exception as exc:
        logger.debug('_check_show_signal: %s', exc)
        return
    _show_main_window()


def _release_single_instance_lock() -> None:
    """Release the single-instance file lock (safe to call at any point)."""
    global _lock_file_handle
    if _lock_file_handle is not None:
        try:
            if _HAS_MSVCRT:
                # ``msvcrt.locking`` unlocks relative to the CURRENT file
                # offset. ``_try_lock()`` acquired byte 0, then moved the
                # pointer while writing the PID. Rewind before ``LK_UNLCK``
                # or Windows can reject the unlock as a different region.
                _lock_file_handle.seek(0)
                msvcrt.locking(_lock_file_handle.fileno(), msvcrt.LK_UNLCK, 1)
        except Exception as exc:
            logger.debug('_release_single_instance_lock: unlock failed: %s', exc)
        try:
            _lock_file_handle.close()
        except Exception as exc:
            logger.debug('_release_single_instance_lock: close failed: %s', exc)
        _lock_file_handle = None


# ── Custom QMainWindow to handle close event ──────────────────────────────

class _RootWindow(QMainWindow):
    """Main application window with closeEvent handling."""

    def __init__(self) -> None:
        super().__init__()
        self._tray_available: bool = False

    def closeEvent(self, event: QCloseEvent) -> None:
        """X button behavior depends on tray availability.

        Batch 09 / Snake.md 5.6: the ``MainWindow`` class in
        ``ui/redesign/main_window.py`` is a plain Python object (not a
        QWidget subclass), so its ``closeEvent`` override is DEAD code
        — Qt never dispatches to it. Its ``cleanup()`` is the real
        teardown path and MUST run on every close, including hard
        shutdowns where ``_quit_app`` raises before reaching its own
        cleanup step. We run it here in a ``finally``-style wrapper
        so subscriptions are always unsubscribed even when the outer
        shutdown path is broken.

        F-02: gate the cleanup on ``_app._shutting_down`` (the existing
        single source of truth for "shutdown actually proceeded past the
        user-cancel gate"). The previous gate (``main_window is not None``)
        misfired when the user cancelled at the "Import in progress" prompt:
        ``_quit_app`` returned False BEFORE setting ``_shutting_down`` and
        BEFORE clearing ``_app.main_window``, so the finally block called
        ``cleanup()`` on the still-live MainWindow — destroying the
        running app's subscriptions while the user thought they had
        declined to quit. The new gate honours the original intent of
        running cleanup on a shutdown-that-raised (``_shutting_down`` is
        True from the moment the confirmation gate is passed).

        F-02 INVARIANT (audit follow-up 2026-04-19): ``_app._shutting_down``
        is a *one-way latch*. Verified by ``Grep '_shutting_down\\s*='``:
        the ONLY assignment in main.py is the True-write at _quit_app:1375.
        No code path resets it to False, no UI path returns control to the
        user after it flips. Therefore "shutting_down=True" is permanent
        for the process lifetime — the defensive cleanup below will never
        fire against a user who is still using the app. If a future
        refactor ever introduces a False-write, this docstring + the
        finding F-02 doc must be revisited; otherwise this gate becomes
        a "false positive shutdown" trap.
        """
        if self._tray_available:
            self.hide()
            event.ignore()
            return
        try:
            if _quit_app():
                event.accept()
            else:
                event.ignore()
        finally:
            # F-02: only clean up when shutdown was actually entered.
            # User cancellation leaves ``_shutting_down`` False, so we
            # skip cleanup and the window remains fully functional.
            if '_app' in globals() and getattr(_app, '_shutting_down', False):
                main_window = getattr(_app, 'main_window', None)
                if main_window is not None:
                    try:
                        cleanup = getattr(main_window, 'cleanup', None)
                        if callable(cleanup):
                            cleanup()
                    except Exception as exc:
                        logger.error(
                            '_RootWindow.closeEvent: main_window.cleanup() '
                            'raised: %s', exc, exc_info=True,
                        )


@dataclass
class AppState:
    """Holds all mutable application state — replaces scattered module globals."""
    root: _RootWindow | None = None
    qt_app: QApplication | None = None
    main_window: MainWindow | None = None  # type: ignore[name-defined]
    # Bounded to prevent unbounded growth if the main thread stalls (CR-03).
    # 1000 batches ≈ hours of backed-up work — far past the "something is wrong" line.
    notification_queue: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=1000))
    last_reset_date: str = ''
    notify_fn: Callable[[list], None] = field(default_factory=lambda: lambda _: None)
    _daily_reset_failures: int = 0
    _daily_reset_total_failures: int = 0
    _daily_reset_backoff_until: float = 0.0
    _daily_reset_backoff_index: int = 0
    _daily_reset_day_seen: str = ''  # F-001 audit fix: track which day triggered the one-shot reset
    # MAIN-08 FIX (2026-04-17): separate sentinel for "gave up for the
    # day" vs "successfully reset today". Previously the total-failure
    # path overloaded ``last_reset_date`` to suppress further retries,
    # which meant a transient 30-second DB hiccup could kill the entire
    # day's notifications silently. Now total-failure sets this flag
    # only, and the next-tick guard re-checks BEFORE assuming the
    # reset actually succeeded.
    _daily_reset_gave_up_date: str = ''
    _check_queue_timer: QTimer | None = None
    _proxy_watchdog_timer: QTimer | None = None
    _shutting_down: bool = False
    # Signal-safe shutdown flag: OS signal handlers only set this; the real
    # _quit_app() runs from check_queue on the main thread, avoiding a
    # QMessageBox / write_lock acquire from inside a signal handler (which
    # can deadlock when a signal fires during a modal dialog).
    _shutdown_requested: bool = False
    # F-16: declare window/worker refs so typos become AttributeError.
    _detail_window: object | None = None
    _settings_window: object | None = None
    _backup_worker: object | None = None

_app = AppState()


def _latch_shutting_down() -> None:
    """F-02 R3 follow-up (audit 2026-04-19): mechanical enforcement of
    the monotonic-latch contract.

    The previous fix relied on a documentation-only invariant ("no code
    path resets _shutting_down to False"). That is a *social* contract —
    a future PR could plausibly write::

        _app._shutting_down = False  # reset after failed quit

    and break every consumer that treats the flag as a one-way latch
    (the F-02 closeEvent gate, the H-01 check_queue re-entry guard).

    Using this helper instead of a raw assignment turns the contract
    into a *mechanical* guarantee: there is no public path that
    transitions the flag back to False. The helper is also idempotent —
    calling it twice is a documented no-op, matching the existing
    ``if _app._shutting_down: return True`` short-circuit at the top of
    ``_quit_app``.

    Direct ``_app._shutting_down = True`` is preserved at exactly ONE
    historical site (_quit_app) for backward compatibility with code
    inspection / git blame; that single legacy write is also the only
    True-write today, so the latch property is preserved either way.
    New writers MUST use this helper.
    """
    if not _app._shutting_down:
        _app._shutting_down = True


def _on_audit_log_failure(data) -> None:
    """Handle AUDIT_LOG_FAILURE event — show error dialog to the user."""
    if data and isinstance(data, dict):
        _show_error(data.get('title', 'Error'), data.get('message', ''))


# ── check_queue timing constants ─────────────────────────────────────────
_CHECK_QUEUE_STARTUP_DELAY_MS: int = 1000
_CHECK_QUEUE_INTERVAL_MS: int = 1000
_MAX_DAILY_RESET_RETRIES: int = 3
_MAX_DAILY_RESET_TOTAL_RETRIES: int = 15
_DAILY_RESET_BACKOFF_SCHEDULE: list[float] = [60.0, 120.0, 240.0, 600.0]


# ══════════════════════════════════════════════════════════════════════════
#  Proxy health watchdog (production-grade, 2026-04-17)
# ══════════════════════════════════════════════════════════════════════════
#
# The defence-in-depth answer to "did the RPC proxies actually take
# effect?". The startup-time check in main() catches the first-run
# race. This watchdog catches the — admittedly exotic but real — case
# where something later in the lifetime of the process re-imports a
# data-layer module via a path that bypasses sys.modules, or where a
# plugin / hot-reload step accidentally rebinds a name to the real
# module object. It runs every 30 seconds, compares the live object at
# ``sys.modules["modules.cases_db"]`` with the known proxy, and raises
# a single unrecoverable alert if they ever diverge.
#
# Not a replacement for the startup check — a complement. On success
# the watchdog is silent; on failure it is a very loud guarantee that
# the user is not editing "the wrong database" under the hood.

def _verify_client_proxies_still_installed() -> None:
    """30-second heartbeat — fatal dialog if proxies silently vanished."""
    if APP_ROLE != 'client':
        return
    if _app._shutting_down:
        return
    try:
        from modules import api_client as _ac
        _cases_db = sys.modules.get('modules.cases_db')
        if isinstance(_cases_db, _ac._RemoteModule):
            return  # still a proxy, everything OK
    except Exception as exc:
        logger.warning('proxy watchdog: check failed: %s', exc)
        return
    # If we get here, the proxy is gone — the UI will start mutating a
    # non-existent local DB any moment now. Stop the damage.
    logger.critical(
        'Proxy watchdog: modules.cases_db is no longer the RPC proxy. '
        'Something has rebound the name. This is a critical state — '
        'the UI may be writing to a local database instead of the '
        'server. Forcing shutdown.'
    )
    # MAIN-09 FIX (2026-04-17): stop the watchdog timer FIRST so we don't
    # re-fire on every 30s tick while the user is still looking at the
    # modal. Defer the actual _quit_app via QTimer.singleShot(0, ...)
    # so the current timer slot returns cleanly before the teardown —
    # otherwise _quit_app stops the very timer whose slot we're in,
    # which is legal in Qt but fragile when paired with modal dialogs
    # and write_lock acquisitions.
    if _app._proxy_watchdog_timer is not None:
        try:
            _app._proxy_watchdog_timer.stop()
        except Exception:
            pass

    def _deferred_quit() -> None:
        try:
            QMessageBox.critical(
                _app.root, 'Critical — Client Connection Lost',
                'The connection to the server has been replaced by a local '
                'database reference.\n\n'
                'To prevent data being written to the wrong database, the '
                'application will close now.\n\n'
                'Please relaunch the app.'
            )
        except Exception:
            pass
        _quit_app()

    QTimer.singleShot(0, _deferred_quit)


# ══════════════════════════════════════════════════════════════════════════
#  Processing loop — check_queue (every 1000ms via QTimer)
# ══════════════════════════════════════════════════════════════════════════

def _on_midnight_reset_requested(_payload=None) -> None:
    """Batch 03 / Snake.md 6.3: handle MIDNIGHT_RESET_REQUESTED.

    Invoked on the GUI thread by the event_bus marshaller when the
    APScheduler midnight cron fires. Simply delegates to
    ``_daily_reset`` so both paths (Qt 1-second tick AND cron) share
    the same idempotent reset logic: whichever notices the date
    rollover first commits ``LAST_RESET_DATE=today``; the second
    caller's pre-check short-circuits.

    Previously the Qt-tick was the ONLY mechanism — a modal dialog,
    long import, or suspended laptop across midnight could postpone
    the reset for hours, and if the app was restarted after midnight
    a scheduler ``NOTIFY_STARTUP`` cycle could fire BEFORE the first
    tick noticed the new date, silencing legitimately-due alerts for
    the day.
    """
    try:
        _daily_reset()
    except Exception as exc:
        logger.error(
            '_on_midnight_reset_requested: _daily_reset raised: %s',
            exc, exc_info=True,
        )


def _daily_reset() -> None:
    """Daily reset — notified_today=0 for all cases on a new day.

    Client-mode short-circuit: the server owns this reset (it runs the
    scheduler that sets notified_today=0 at midnight). A client invoking
    ``cases_db.atomic_reset_notified`` via RPC would hit the server's
    deny-list for scheduler-only functions, producing a noisy permission
    error every QTimer tick. Clients simply opt out — their view is
    refreshed by the /changes long-poll, not by a local reset.
    """
    if APP_ROLE == 'client':
        return
    today = date.today().isoformat()
    # MAIN-08 FIX (2026-04-17): respect the gave-up sentinel so a
    # permanent-failure day stays quiet until midnight, but DO NOT
    # short-circuit purely on last_reset_date == today (that path
    # was previously used as both "success" and "give up" latch,
    # which caused transient DB failures to mute an entire day's
    # notifications).
    if today != _app.last_reset_date and today == _app._daily_reset_gave_up_date:
        return
    if today != _app.last_reset_date:
        # F-022 fix: reset the backoff index once at the START of a new
        # calendar day so multi-day failures cannot compound the backoff
        # exponentially. The one-shot guard (_daily_reset_day_seen)
        # ensures the reset fires exactly once per new day — subsequent
        # re-entries within the same day preserve the backoff state that
        # the failure handler at lines 402-412 sets.
        # (F-001 audit fix: the previous code reset counters on EVERY
        # entry, defeating the graduated backoff entirely.)
        if _app._daily_reset_day_seen != today:
            _app._daily_reset_day_seen = today
            _app._daily_reset_backoff_index = 0
            _app._daily_reset_failures = 0
            _app._daily_reset_backoff_until = 0.0

        if time.monotonic() < _app._daily_reset_backoff_until:
            return

        try:
            from utils.write_lock import write_lock as _wl  # Step 10 / F-9
            with _wl:
                cases_db.atomic_reset_notified(today)
            _app.last_reset_date = today
            _app._daily_reset_failures = 0
            _app._daily_reset_total_failures = 0
            _app._daily_reset_backoff_until = 0.0
            _app._daily_reset_backoff_index = 0
            logger.info('Daily reset completed for %s', today)
            event_bus.publish(Events.DAILY_RESET_OK)
        except Exception as exc:
            _app._daily_reset_failures += 1
            _app._daily_reset_total_failures += 1

            if _app._daily_reset_total_failures >= _MAX_DAILY_RESET_TOTAL_RETRIES:
                logger.error(
                    'Daily reset failed %d total times — giving up until next day: %s',
                    _app._daily_reset_total_failures, exc, exc_info=True,
                )
                # MAIN-08 FIX (2026-04-17): use the dedicated gave-up
                # sentinel rather than stamping last_reset_date=today.
                # Stamping last_reset_date here conflated "gave up" with
                # "success" and permanently silenced the day even if
                # the DB recovered 30 seconds later.
                _app._daily_reset_gave_up_date = today
                event_bus.publish(Events.DAILY_RESET_FAILED)
                return

            if _app._daily_reset_failures >= _MAX_DAILY_RESET_RETRIES:
                idx = min(_app._daily_reset_backoff_index, len(_DAILY_RESET_BACKOFF_SCHEDULE) - 1)
                backoff = _DAILY_RESET_BACKOFF_SCHEDULE[idx]
                logger.error(
                    'Daily reset failed %d times (total: %d) — backing off for %.0f s: %s',
                    _app._daily_reset_failures, _app._daily_reset_total_failures,
                    backoff, exc, exc_info=True,
                )
                _app._daily_reset_failures = 0
                _app._daily_reset_backoff_index += 1
                _app._daily_reset_backoff_until = time.monotonic() + backoff
            else:
                logger.warning(
                    'Daily reset failed (attempt %d/%d, total: %d) — will retry next cycle: %s',
                    _app._daily_reset_failures, _MAX_DAILY_RESET_RETRIES,
                    _app._daily_reset_total_failures, exc,
                )
            event_bus.publish(Events.DAILY_RESET_FAILED)
            return

        # Discard stale notifications from the previous day — bounded so a
        # pathologically full queue cannot block the main thread (PERF-01).
        _DRAIN_LIMIT = 200
        discarded = 0
        discarded_case_ids: list[int] = []
        for _i in range(_DRAIN_LIMIT):
            try:
                batch = _app.notification_queue.get_nowait()
                discarded += 1
                if isinstance(batch, list):
                    for c in batch:
                        cid = c.get('id') if isinstance(c, dict) else None
                        if cid is not None:
                            discarded_case_ids.append(cid)
            except queue.Empty:
                break
        _remaining = _app.notification_queue.qsize()
        if _remaining > 0:
            logger.warning(
                'Daily reset: drain limit reached — %d item(s) still queued '
                '(will be drained by subsequent check_queue ticks)', _remaining,
            )
        if discarded:
            logger.info(
                'Daily reset: discarded %d stale notification batch(es) from queue — '
                'case IDs: %s',
                discarded,
                discarded_case_ids or '(none)',
            )

        # F-004 fix: history cleanup moved to scheduler._run_history_cleanup()
        # to avoid freezing the UI on large DELETE operations under write_lock.


_MAX_DRAIN_BATCH: int = 50


def _drain_queue() -> None:
    """Drain the notification_queue — display all pending notifications.

    Processes at most _MAX_DRAIN_BATCH items per call to prevent UI freeze
    if notifications are produced faster than consumed (F-15).
    """
    if app_state.is_notifications_paused():
        return

    for _ in range(_MAX_DRAIN_BATCH):
        try:
            candidates = _app.notification_queue.get_nowait()
            _app.notify_fn(candidates)
        except queue.Empty:
            break
        except Exception as exc:
            logger.error('Error showing notification: %s', exc, exc_info=True)
            continue  # try remaining batches instead of dropping them


def check_queue() -> None:
    """Main loop — runs every _CHECK_QUEUE_INTERVAL_MS via QTimer."""
    # H-01: hard-stop if shutdown has begun — prevents the timer from
    # touching DB or the root window after close_all() has run.
    if _app._shutting_down or _app.root is None:
        return
    # Signal-driven shutdown: an OS signal handler has asked us to quit.
    # Running _quit_app here (on the main thread, between Qt events, with
    # no modal dialog currently open) is the only safe time to show the
    # confirmation dialog and acquire write_lock. The flag is consumed
    # immediately so a failed shutdown does not loop forever.
    if _app._shutdown_requested:
        _app._shutdown_requested = False
        logger.info('Signal received — initiating graceful shutdown from main thread')
        try:
            if _quit_app():
                # _quit_app succeeded and tore down timers/DB/RPC. Ask the
                # QApplication to leave its event loop; without this the
                # process would keep ticking on any lingering timer.
                qt_app = getattr(_app, 'qt_app', None)
                if qt_app is not None:
                    try:
                        qt_app.quit()
                    except Exception as exc:
                        logger.debug('check_queue: qt_app.quit() raised: %s', exc)
        except Exception as exc:
            logger.error(
                'check_queue: signal-driven _quit_app failed: %s',
                exc, exc_info=True,
            )
        return
    _check_show_signal()
    try:
        _daily_reset()
    except Exception as exc:
        logger.error('check_queue: _daily_reset failed: %s', exc, exc_info=True)
    try:
        _drain_queue()
    except Exception as exc:
        logger.error('check_queue: _drain_queue failed: %s', exc, exc_info=True)


# ══════════════════════════════════════════════════════════════════════════
#  First run
# ══════════════════════════════════════════════════════════════════════════

def _handle_first_run() -> None:
    """First run logic — executed only once in the application's lifetime."""
    try:
        if not settings_db.get_bool(SystemKeys.FIRST_RUN):
            settings_db.set_value(SystemKeys.FIRST_RUN, 'true')
            logger.info('First run: initialization complete')
    except Exception as exc:
        logger.warning('First run check failed: %s', exc)


# ══════════════════════════════════════════════════════════════════════════
#  Tray Callbacks
# ══════════════════════════════════════════════════════════════════════════

def _show_main_window() -> None:
    """Show and bring the main window to focus — callback from "open" in tray."""
    if _app.root is None:
        return
    _app.root.show()
    _app.root.raise_()
    _app.root.activateWindow()


def _open_detail_window(cases: list[dict]) -> None:
    """Open the detail window from notifier — decouples modules/ from ui/."""
    from ui.redesign.detail_window import DetailWindow
    win = DetailWindow(cases)
    _app._detail_window = win  # prevent GC
    win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    win.destroyed.connect(lambda: setattr(_app, '_detail_window', None))
    win.show()
    win.raise_()
    win.activateWindow()


def _open_settings() -> None:
    """Open the settings window from tray — show main window first."""
    if _app.root is None:
        return
    _app.root.show()
    from ui.settings_window import SettingsWindow
    win = SettingsWindow()
    _app._settings_window = win  # prevent GC
    win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    win.destroyed.connect(lambda: setattr(_app, '_settings_window', None))
    win.show()
    win.raise_()
    win.activateWindow()


def _show_welcome_wizard() -> None:
    """Patch 1 (#19): re-open the first-run wizard on demand (tray menu).

    Safe to call at any time — the wizard is modal and disposable; when
    the user clicks Finish the app simply re-reads app_config.json. The
    bring-to-front behaviour mirrors ``_open_settings`` so clicking the
    tray item while the main window is minimised does the right thing.

    MAIN-16 FIX (2026-04-17): detect a role CHANGE after the wizard
    closes and prompt the user to restart. The wizard writes
    app_config.json with the new role but the currently-running process
    still has:
      * the previously resolved APP_ROLE string,
      * the previously installed (or NOT installed) ``api_client``
        proxies in sys.modules,
      * a main window bound to the previous data layer.
    Silently continuing means the UI hits the OLD database (standalone
    → client: user sees an empty local DB instead of server data;
    client → standalone: user writes into a forgotten local DB while
    expecting the server to receive it). We cannot safely hot-swap
    proxies mid-run — the safest recovery is a clean restart.

    We offer a confirm dialog instead of silent restart because the
    user may have unsaved UI state. ``_perform_restart`` already
    handles the full shutdown / respawn path.
    """
    if _app.root is None:
        return
    _app.root.show()
    try:
        from ui.first_run_dialog import FirstRunDialog
        dlg = FirstRunDialog(_app.root)
        dlg.exec()
    except Exception as exc:
        logger.error('Failed to open welcome wizard: %s', exc, exc_info=True)
        return
    # Re-read config and compare roles. A mismatch means the user
    # saved a new role; the current process cannot honour it safely.
    try:
        app_config.invalidate_cache()
        new_role = app_config.get('role', APP_ROLE) if app_config.exists() else APP_ROLE
    except Exception as _cfg_exc:
        logger.warning(
            'welcome wizard: could not re-read app_config after close '
            '(%s) — assuming role unchanged.', _cfg_exc,
        )
        return
    if new_role != APP_ROLE:
        logger.info(
            'welcome wizard: role changed %r → %r — prompting for restart.',
            APP_ROLE, new_role,
        )
        reply = QMessageBox.question(
            _app.root,
            'Restart Required',
            f'The app role has changed from "{APP_ROLE}" to "{new_role}".\n\n'
            f'The application needs to restart so the new role takes '
            f'effect. Unsaved changes will be lost.\n\n'
            f'Restart now?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                restart_app()
            except Exception as _restart_exc:
                logger.error(
                    'welcome wizard: automatic restart failed — '
                    'please close and relaunch manually. Error: %s',
                    _restart_exc, exc_info=True,
                )
                QMessageBox.critical(
                    _app.root, 'Restart Failed',
                    'Could not restart automatically. Please close and '
                    'relaunch the application manually for the new role '
                    'to take effect.',
                )
        else:
            logger.warning(
                'welcome wizard: user declined restart — the app will '
                'continue running as %r even though app_config.json now '
                'says %r. The new role will activate on next launch.',
                APP_ROLE, new_role,
            )


def _create_backup() -> None:
    """Create a manual backup — callback from "backup" in tray.

    Runs the actual backup I/O on a background thread to avoid freezing the UI.
    """
    from PyQt6.QtCore import QThread, pyqtSignal

    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    # Issue 012 FIX (2026-04-18): UTC stamp so a user who runs the
    # manual backup across the DST fall-back hour cannot overwrite an
    # earlier manual backup that happens to share the repeated local
    # wall-clock minute.
    from utils.date_utils import utc_filename_stamp
    stamp = utc_filename_stamp()
    backup_path = BACKUPS_DIR / f'manual_backup_{stamp}.db'

    class _BackupWorker(QThread):
        finished_ok = pyqtSignal(str)
        finished_err = pyqtSignal(str)

        def __init__(self, src_path, dest_path):
            super().__init__()
            self._src = src_path
            self._dest = dest_path

        def run(self):
            tmp_dest = self._dest + '.tmp'
            try:
                # F-12: write to .tmp then os.replace so a failed backup
                # never overwrites or silently appends into an existing file.
                if os.path.exists(tmp_dest):
                    try:
                        os.remove(tmp_dest)
                    except Exception:
                        pass
                src_conn = sqlite3.connect(self._src, timeout=30)
                try:
                    backup_conn = sqlite3.connect(tmp_dest)
                    try:
                        src_conn.backup(backup_conn)
                    finally:
                        backup_conn.close()
                finally:
                    src_conn.close()

                # F-013 fix: explicit close instead of `with sqlite3.connect`
                # — the context manager only commits/rolls back, leaving
                # the file handle open until GC and intermittently
                # breaking cleanup_backups() unlink on Windows.
                vc = sqlite3.connect(tmp_dest)
                try:
                    result = vc.execute('PRAGMA quick_check').fetchone()
                finally:
                    vc.close()
                if result[0] != 'ok':
                    raise RuntimeError(f'Backup integrity check failed: {result[0]}')
                os.replace(tmp_dest, self._dest)
                self.finished_ok.emit(self._dest)
            except Exception as exc:
                try:
                    if os.path.exists(tmp_dest):
                        os.remove(tmp_dest)
                except Exception:
                    pass
                self.finished_err.emit(str(exc))

    worker = _BackupWorker(str(helpers.DB_PATH), str(backup_path))
    _app._backup_worker = worker  # prevent GC

    def _on_ok(dest: str):
        _app._backup_worker = None
        logger.info('Manual backup created: %s', dest)
        helpers.cleanup_backups('manual_backup_')
        _show_success(
            'Backup Created',
            f'Backup saved successfully.\n\n{Path(dest).name}',
        )

    def _on_err(msg: str):
        _app._backup_worker = None
        logger.error('Manual backup failed: %s', msg)
        try:
            if backup_path.exists():
                backup_path.unlink()
                logger.debug('Cleaned up partial backup: %s', backup_path.name)
        except Exception as cleanup_exc:
            logger.debug('Failed to clean up partial backup: %s', cleanup_exc)
        _show_error(
            'Backup Failed',
            'Could not create backup.\nPlease check disk space and permissions.',
        )

    worker.finished_ok.connect(_on_ok)
    worker.finished_err.connect(_on_err)
    worker.start()


def _quit_app() -> bool:
    """Close the entire application in the correct order.

    Returns:
        True if shutdown proceeded, False if the user cancelled (e.g. active import).
    """
    # Idempotency guard: if a previous _quit_app call has already moved past
    # its confirmation gate and set _shutting_down, re-entering (e.g. from a
    # second signal, a second close button click, or a tray action during the
    # first shutdown) must be a no-op. The ordered teardown below is not
    # re-entrant and a second pass would double-stop timers, double-drain
    # write_lock and race against database.close_all(). The flag is only set
    # AFTER the user-facing confirmation below, so cancelling the first call
    # still lets a future call run.
    if _app._shutting_down:
        logger.debug('_quit_app: already shutting down, ignoring re-entry')
        return True
    if app_state.is_import_active():
        reply = QMessageBox.question(
            _app.root,
            'Import in Progress',
            'An Excel import is currently running.\n'
            'Quitting now will cancel it — imported data will not be saved.\n\n'
            'Are you sure you want to quit?',
        )
        if reply != QMessageBox.StandardButton.Yes:
            return False

    logger.info('Application shutting down...')
    _app._shutting_down = True  # H-01: block check_queue re-entry

    # F-008: signal any in-flight api_client retry loop to exit
    # immediately instead of waiting out its full back-off schedule.
    # No-op in server/standalone mode (api_client is unused there).
    if APP_ROLE == 'client':
        try:
            from modules import api_client
            api_client.signal_shutdown()
        except Exception as exc:
            logger.debug('signal_shutdown: %s', exc)
        # CF-1 fix (2026-04-20): stop the long-poll change_listener
        # cooperatively. stop() sets the listener's _stop_flag and
        # joins with a 2 s timeout (the listener's own design).
        # Combined with CL-5 fix's post-HTTP re-check, the listener
        # will exit on its next iteration OR after its in-flight HTTP
        # returns — whichever comes first. Doing this BEFORE the
        # timers/imports/RPC teardown below means the listener stops
        # making /changes requests against a server we're about to
        # close. No-op in server/standalone mode (the listener was
        # never started — see _setup_background's client branch).
        try:
            from utils import change_listener
            change_listener.stop()
        except Exception as exc:
            logger.debug('change_listener.stop: %s', exc)

    if _app._check_queue_timer is not None:
        _app._check_queue_timer.stop()
        _app._check_queue_timer = None

    # Stop the proxy watchdog (client-mode only; no-op otherwise).
    if _app._proxy_watchdog_timer is not None:
        try:
            _app._proxy_watchdog_timer.stop()
        except Exception:
            pass
        _app._proxy_watchdog_timer = None

    # F-018 fix: stop the SIGINT timer stored by main().
    _sigint = getattr(_app, '_sigint_timer', None)
    if _sigint is not None:
        _sigint.stop()
        _app._sigint_timer = None

    # G-10: cooperatively cancel any active import BEFORE we touch the
    # scheduler / DB. The previous code only set a flag and proceeded to
    # close the database underneath the worker, leading to "database is
    # closed" exceptions and the import_writer atomic transaction never
    # getting a clean rollback.
    if app_state.is_import_active():
        signalled = app_state.signal_import_cancel()
        if signalled:
            logger.info('Shutdown: cancel signalled to active import worker')
        else:
            logger.warning(
                'Shutdown: import slot held but no canceller registered — '
                'falling back to timed wait'
            )
        if not app_state.wait_for_import_idle(timeout_seconds=10.0):
            logger.warning(
                'Shutdown: import worker did not release the slot within 10s — '
                'proceeding anyway (worker may emit "database is closed" errors)'
            )
        else:
            logger.info('Shutdown: import worker released the slot')

    try:
        scheduler.stop()
        logger.debug('Scheduler stopped')
    except Exception as exc:
        logger.warning('Error stopping scheduler: %s', exc)

    # Step 16 / R5-6 / R2-7: drain in-flight RPC requests before closing the DB.
    # F-006 audit fix: after RPC shutdown, wait for write_lock to become free
    # so in-flight handlers complete before database.close_all().
    if APP_ROLE == 'server':
        try:
            from server import launcher as _rpc_launcher
            _rpc_launcher.shutdown(timeout_seconds=5.0)
            logger.debug('RPC server stopped')
        except Exception as exc:
            logger.warning('Error stopping RPC server: %s', exc)
        try:
            from utils import write_lock as _wl
            # P2 F-11 migration (2026-04-19): switched from acquire() to
            # try_acquire() because the new acquire() raises WriteLockTimeout
            # on failure — but here we WANT to log + proceed on timeout
            # (best-effort drain during shutdown), not abort. try_acquire()
            # preserves the original boolean semantic.
            with _wl.try_acquire(timeout=30) as _got:
                if not _got:
                    logger.error('_quit_app: write_lock not released after 30s — proceeding')
        except Exception as exc:
            logger.warning('_quit_app: write_lock drain failed: %s', exc)
    elif APP_ROLE == 'client':
        try:
            from utils import server_watchdog
            server_watchdog.stop()
        except Exception as exc:
            logger.debug('Watchdog stop: %s', exc)

    # M-20: wait briefly for an in-flight backup worker to finish so we
    # don't tear down the DB underneath it.
    # F-021 fix: capture the reference once to avoid a TOCTOU race where
    # the worker finishes and a lambda clears the attr between checks.
    _bw = getattr(_app, '_backup_worker', None)
    if _bw is not None:
        try:
            if hasattr(_bw, 'isRunning') and _bw.isRunning():
                logger.debug('Waiting for backup worker to finish...')
                if not _bw.wait(5000):
                    logger.warning(
                        'Shutdown: backup worker did not finish within 5s'
                    )
        except (RuntimeError, AttributeError) as exc:
            # C++ object may already be deleted
            logger.debug('Backup worker wait skipped: %s', exc)
        except Exception as exc:
            logger.warning('Error waiting for backup worker: %s', exc)

    # G-10: clean up the main window BEFORE stopping the tray icon. The tray
    # may emit signals (e.g. "show window") into a half-destroyed widget tree
    # if it stays alive longer than the window — close the windows first.
    # MAIN-10 FIX (2026-04-17): null _app.main_window BEFORE calling
    # cleanup() so the _RootWindow.closeEvent finally-block does not
    # re-run cleanup on the same object if this cleanup raised. The
    # finally-block's guard ``if main_window is not None`` now correctly
    # skips when we already attempted the call.
    _mw_ref = _app.main_window
    _app.main_window = None
    try:
        if _mw_ref is not None:
            _mw_ref.cleanup()
            logger.debug('MainWindow cleaned up')
    except Exception as exc:
        logger.warning('Error cleaning up main window: %s', exc)

    try:
        tray.stop()
        logger.debug('Tray stopped')
    except Exception as exc:
        logger.warning('Error stopping tray: %s', exc)

    # G-10: close the DB last, after all writers (scheduler, backup, import,
    # main window) are confirmed stopped. Anything still touching the DB at
    # this point is a bug — the warnings emitted here are diagnostic.
    if APP_ROLE != 'client':
        try:
            database.close_all()
            logger.debug('Database connections closed')
        except Exception as exc:
            logger.warning('Error closing database: %s', exc)

    try:
        if _app.qt_app is not None:
            _app.qt_app.quit()
    except Exception as exc:
        logger.warning('Error quitting QApplication: %s', exc)

    logger.info('Application closed')
    return True


def restart_app() -> None:
    """Restart the application by spawning a replacement and quitting the current one.

    ────────────────────────────────────────────────────────────────────────
    F-001 FIX (2026-04-22) — never strand the user on a failed respawn
    ────────────────────────────────────────────────────────────────────────
    Pre-fix flow was: ``_quit_app()`` → ``Popen`` → ``os._exit(0)``
    unconditionally. If ``Popen`` raised (missing exe, AV quarantine,
    permission denied) or the child died in the first 100 ms (PyInstaller
    bootloader crash, missing MEI extraction directory), the parent had
    ALREADY torn down Qt / DB / scheduler / tray — and then exited with
    code 0 anyway. The user saw "my app just disappeared" with no visible
    error and no working process. Audit F-001 documents this.

    Post-fix flow — matches the ``_resolve_role`` MAIN-11 pattern:

      1.  Early user gate (import-active check). If the user cancels we
          have not touched anything yet — safe to return.
      2.  Multi-strategy spawn BEFORE ``_quit_app``. Order tried:
            a. ``QProcess.startDetached`` (preferred on frozen builds;
               empirically survives Windows Sandbox / WDAG isolation).
            b. ``subprocess.Popen`` with ``DETACHED_PROCESS`` on frozen.
          On ``subprocess.Popen`` path, a 100 ms ``proc.wait`` probe
          catches the immediate-crash failure mode.
      3.  **If every strategy fails → dialog + return.** The parent is
          still healthy (no ``_quit_app`` ran), the user keeps using the
          app and can relaunch manually when ready.
      4.  On successful spawn, release the single-instance lock + remove
          the lock file BEFORE ``_quit_app``. The child is already
          retrying (10 × 0.3 s = 3 s window) — releasing eagerly means
          the child acquires in < 300 ms instead of having to wait out
          the full ``_quit_app`` duration (which can exceed 3 s in the
          worst case: scheduler.stop up to 10 s + write_lock drain up
          to 30 s + backup_worker.wait up to 5 s).
      5.  ``_quit_app`` then tears down the rest (DB, RPC listener,
          tray, scheduler, Qt event loop). ``os._exit(0)`` skips atexit
          handlers the way the pre-fix code did — the child is already
          running and will own the lock + port 8765 within a second.

    Race note on the "release lock early" step: the child may briefly
    see the parent's RPC port 8765 still bound. The child's
    ``launcher.start_rpc_server`` holds its OWN pid-lock (F-06) which
    the parent releases inside ``_quit_app`` → the child's pid-lock
    acquisition waits briefly and then succeeds. Equivalent behaviour
    for DB: the parent's ``database.close_all`` commits and closes
    before ``os._exit``; the child's ``initialize`` waits on SQLite's
    busy-timeout (default 15 s wrapper in this project) if a migration
    BEGIN IMMEDIATE happens to contend with the parent's last write.

    Tests pin:
      * ``tests/test_main_role_branching.py::test_restart_app_subprocess_*``
        — existing happy path (spawn succeeds → os._exit(0) still runs).
      * ``tests/test_main_role_branching.py::test_restart_app_spawn_failure*``
        — F-001 regression: spawn failure must NOT call os._exit and
        must surface a dialog.
    """
    import subprocess

    logger.info('Restart requested — spawning new instance')

    # ── Step 1: early user gate (import-active) ──────────────────────────
    # Run this BEFORE any spawn so a cancellation leaves zero side effects.
    # _quit_app has its own copy of this gate, but if we relied on that we
    # would have already spawned a child by the time the user answered No.
    if app_state.is_import_active():
        try:
            reply = QMessageBox.question(
                _app.root,
                'Import in Progress',
                'An Excel import is currently running.\n'
                'Restarting now will cancel it — imported data will not be saved.\n\n'
                'Are you sure you want to restart?',
            )
        except Exception as _gate_exc:
            # No Qt / no parent / test harness — default to safe (cancel).
            logger.warning(
                'restart_app: import-active gate dialog failed (%s) — '
                'cancelling restart to avoid cancelling an import silently',
                _gate_exc,
            )
            return
        if reply != QMessageBox.StandardButton.Yes:
            logger.info('restart_app: user cancelled at import-active gate')
            return

    # ── Step 2: build spawn command + multi-strategy start ───────────────
    program, args = _restart_command()
    child_env = _restart_env()

    _spawn_ok: bool = False
    _child_pid: int | None = None
    _popen_proc: subprocess.Popen | None = None
    _spawn_strategy: str = ''

    # Strategy A: QProcess.startDetached. Preferred because:
    #   • returns (ok, pid) synchronously so we don't need a probe wait;
    #   • empirically survives Windows Sandbox / WDAG where subprocess.Popen
    #     child processes have been observed to silently disappear between
    #     parent os._exit and child main() (see MAIN-11 follow-up).
    try:
        from PyQt6.QtCore import (
            QProcess as _QProcess,
            QProcessEnvironment as _QProcessEnvironment,
        )
        _qproc = _QProcess()
        _qproc.setProgram(program)
        _qproc.setArguments(args)
        _qenv = _QProcessEnvironment()
        for _k, _v in child_env.items():
            _qenv.insert(_k, _v)
        _qproc.setProcessEnvironment(_qenv)
        _ok, _pid = _qproc.startDetached()
        if _ok:
            _spawn_ok = True
            _child_pid = _pid
            _spawn_strategy = 'QProcess.startDetached'
            logger.info(
                'restart_app: spawned via QProcess.startDetached, child pid=%s',
                _pid,
            )
    except Exception as _qp_exc:
        logger.warning(
            'restart_app: QProcess.startDetached raised (%s) — '
            'falling back to subprocess.Popen', _qp_exc,
        )

    # Strategy B: subprocess.Popen fallback. Covers the dev-mode path
    # (Qt not yet imported in some test harnesses) and any environment
    # where QProcess is genuinely unavailable.
    if not _spawn_ok:
        try:
            _popen_proc = subprocess.Popen(
                [program, *args],
                env=child_env,
                creationflags=getattr(
                    subprocess, 'DETACHED_PROCESS', 0,
                ) if getattr(sys, 'frozen', False) else 0,
            )
            _spawn_ok = True
            _child_pid = _popen_proc.pid
            _spawn_strategy = 'subprocess.Popen'
            logger.info(
                'restart_app: spawned via subprocess.Popen, child pid=%s',
                _popen_proc.pid,
            )
        except Exception as _sp_exc:
            # Both strategies now failed. Log the concrete error so the
            # "relaunch manually" dialog is backed by a traceable entry.
            logger.critical(
                'restart_app: subprocess.Popen failed (%s) — all spawn '
                'strategies exhausted', _sp_exc, exc_info=True,
            )

    # ── Step 3: every strategy failed → keep the current process alive ──
    # _quit_app has NOT run yet, so the app's state is intact. Surface a
    # visible error and return to the caller (tray wizard / main_window
    # action). The user can keep working and relaunch manually when ready.
    if not _spawn_ok:
        try:
            QMessageBox.critical(
                _app.root,
                'Restart Failed',
                'The application could not spawn a replacement process.\n\n'
                'This can happen if antivirus software quarantined the '
                'executable, if a file permission was revoked, or if the '
                'installation is damaged.\n\n'
                'The app will keep running in its current state. Please '
                'close and relaunch manually to activate the new '
                'configuration.',
            )
        except Exception as _dlg_exc:
            # Can happen in test harnesses that monkeypatch QMessageBox
            # or during shutdown with no main thread to paint on.
            logger.warning(
                'restart_app: failure dialog could not be shown (%s)',
                _dlg_exc,
            )
        return

    # ── Step 4: probe for immediate child death (Popen strategy only) ───
    # QProcess.startDetached cannot be waited on — if it returned ok,
    # trust its synchronous outcome. For Popen, a 100 ms probe catches
    # "child exited before it ever reached main()" (PyInstaller bootloader
    # crash, missing _MEIxxxx extraction, DLL load failure).
    if _popen_proc is not None:
        try:
            exit_code = _popen_proc.wait(timeout=0.1)
        except subprocess.TimeoutExpired:
            exit_code = None  # still running — expected happy path
        except Exception as _wait_exc:
            logger.warning(
                'restart_app: child wait probe raised (%s) — '
                'assuming alive and proceeding', _wait_exc,
            )
            exit_code = None
        if exit_code is not None:
            logger.critical(
                'restart_app: child pid=%s died immediately with code %d '
                '(strategy=%s) — keeping current process alive',
                _child_pid, exit_code, _spawn_strategy,
            )
            try:
                QMessageBox.critical(
                    _app.root,
                    'Restart Failed',
                    f'The replacement process started but exited '
                    f'immediately with code {exit_code}.\n\n'
                    f'This usually indicates a damaged installation or '
                    f'a missing dependency.\n\n'
                    f'The app will keep running in its current state. '
                    f'Please close and relaunch manually to diagnose.',
                )
            except Exception as _dlg_exc:
                logger.warning(
                    'restart_app: failure dialog could not be shown (%s)',
                    _dlg_exc,
                )
            return

    # ── Step 5: hand the lock to the child BEFORE _quit_app ──────────────
    # The child is retrying _acquire_single_instance_lock right now (10 ×
    # 0.3 s window). Releasing + removing the lock file eagerly shrinks
    # the handover to < 300 ms so the child does NOT have to wait out a
    # potentially-slow _quit_app (which may legitimately take 30 s+ if a
    # write_lock drain has to unwind a long SQLite transaction).
    _release_single_instance_lock()
    try:
        _lock_path = os.path.join(
            os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
            'TrademarkMonitor', 'app.lock',
        )
        if os.path.exists(_lock_path):
            os.remove(_lock_path)
    except Exception as exc:
        logger.debug('restart_app: could not remove lock file: %s', exc)

    # ── Step 6: tear down the current process ────────────────────────────
    # _quit_app still runs its own import-active gate as defence-in-depth,
    # but we already gated in Step 1 so a False return here is a rare edge
    # case (e.g. an import started between Step 1 and now). If it does
    # happen, we have an orphaned child running. Best-effort kill and
    # surface the weird state; the current process stays alive.
    if not _quit_app():
        logger.error(
            'restart_app: _quit_app returned False AFTER spawning child '
            'pid=%s — attempting to kill orphan and keep current process',
            _child_pid,
        )
        if _popen_proc is not None:
            try:
                _popen_proc.kill()
            except Exception as _kill_exc:
                logger.warning(
                    'restart_app: could not kill orphan Popen child pid=%s: %s',
                    _child_pid, _kill_exc,
                )
        elif _child_pid is not None:
            # QProcess.startDetached path — we only have a pid.
            try:
                import signal as _signal
                os.kill(int(_child_pid), _signal.SIGTERM)
            except Exception as _kill_exc:
                logger.warning(
                    'restart_app: could not signal orphan QProcess child pid=%s: %s',
                    _child_pid, _kill_exc,
                )
        return

    # ── Step 7: exit hard ────────────────────────────────────────────────
    # QApplication is done, DB is closed, scheduler is stopped. Skipping
    # atexit handlers is safe because _quit_app already performed their
    # work. Without os._exit, sys.exit would run a second database.close_all
    # causing brief contention with the child.
    os._exit(0)


# ══════════════════════════════════════════════════════════════════════════
#  Initialization helpers — called once from main()
# ══════════════════════════════════════════════════════════════════════════

def _setup_database() -> bool:
    """Steps 2-4: database + settings defaults + status defaults.

    Step 16 / Component C: skipped entirely in client mode — the client
    has no local DB and reaches everything via api_client.
    """
    if APP_ROLE == 'client':
        logger.info('client mode — skipping local database initialization')
        return True
    try:
        database.initialize()
        logger.info('Database initialized')
    except Exception as exc:
        logger.critical('Failed to initialize database: %s — aborting', exc)
        QMessageBox.critical(
            None,
            'Database Error',
            f'Failed to initialize the database.\n\n'
            f'Error: {exc}\n\n'
            f'To recover, restore a backup from:\n'
            f'{helpers.BACKUPS_DIR}',
        )
        return False

    try:
        settings_db.insert_defaults()
        logger.info('Settings defaults loaded')
    except Exception as exc:
        logger.error('Failed to load settings defaults: %s', exc)

    try:
        status_db.insert_defaults()
        logger.info('Status defaults loaded')
    except Exception as exc:
        logger.error('Failed to load status defaults: %s', exc)

    return True


def _setup_services() -> None:
    """Steps 6-8: event_bus + notifier + dialog_service + colors + cases_db cache."""
    event_bus.set_root(_app.root)

    notifier.set_root(_app.root)
    notifier.set_view_details(lambda cases: _open_detail_window(cases))
    _set_dialog_root(_app.root)
    _app.notify_fn = notifier.show

    colors.set_settings_reader(settings_db.get_color)
    colors.subscribe_cache_refresh()

    # Threshold cache is now owned by logic.py (M-01) — a single subscription
    # serves both logic and cases_db. cases_db.subscribe_cache_refresh() is
    # kept as a no-op-compatible shim and calls the same subscribe.
    # R2-5: in client mode the threshold cache + its post-write hook live on
    # the SERVER. Calling subscribe_cache_refresh() locally would try to
    # send a Python callable through the api_client RPC proxy.
    if APP_ROLE != 'client':
        from modules import logic as _logic_module
        _logic_module.subscribe_cache_refresh()
        _logic_module._refresh_thresholds_cache()

    # v16: restore the active workspace scope from app_settings so the UI
    # opens on whichever tab the user was using last session.
    try:
        app_state.load_active_scope_from_settings()
    except Exception as exc:
        logger.warning('load_active_scope_from_settings failed: %s', exc)

    event_bus.subscribe(Events.AUDIT_LOG_FAILURE, _on_audit_log_failure)
    # Batch 03 / Snake.md 6.3: the APScheduler midnight cron publishes
    # MIDNIGHT_RESET_REQUESTED; event_bus marshals it onto the GUI thread
    # so atomic_reset_notified's main-thread-only assertion is honoured.
    event_bus.subscribe(
        Events.MIDNIGHT_RESET_REQUESTED, _on_midnight_reset_requested,
    )

    try:
        _app.last_reset_date = settings_db.get(SystemKeys.LAST_RESET_DATE) or ''
        logger.info('Last reset date from DB: %s', _app.last_reset_date or '(none)')
    except Exception as exc:
        logger.warning('Could not read last reset date: %s — using today to prevent spurious reset', exc)
        _app.last_reset_date = date.today().isoformat()

    logger.info('Services initialized')


def _setup_ui() -> bool:
    """Steps 9-10: MainWindow."""
    _app.main_window = MainWindow(_app.root)
    logger.info('Main window ready')
    return True


def _setup_background() -> None:
    """Steps 11-13: tray + closeEvent behavior + scheduler."""
    _tray_started = False
    try:
        tray.setup(_app.root, {
            'open':           _show_main_window,
            'settings':       _open_settings,
            'backup':         _create_backup,
            'quit':           _quit_app,
            # Patch 1 (#19): re-open the first-run wizard on demand.
            'welcome_wizard': _show_welcome_wizard,
        })
        tray.start()
        _tray_started = True
        logger.info('Tray icon started')
    except Exception as exc:
        logger.error('Failed to start tray icon: %s', exc)

    _app.root._tray_available = _tray_started
    if not _tray_started:
        logger.warning('Tray unavailable — X button will quit the application')

    if APP_ROLE == 'client':
        # Step 16 / Component C: clients never run the scheduler — only the
        # designated server PC fires deadline notifications.
        logger.info('client mode — skipping scheduler startup')
        # Start the watchdog so disconnect/reconnect events flow into the UI.
        try:
            from modules import api_client
            from utils import server_watchdog
            server_watchdog.start(api_client)
            logger.info('Server watchdog started')
        except Exception as exc:
            logger.error('Failed to start server watchdog: %s', exc)
        # Production-grade proxy heartbeat — verifies every 30s that
        # modules.cases_db is still the RPC proxy. See
        # ``_verify_client_proxies_still_installed`` for rationale.
        try:
            # MAIN-15 FIX (2026-04-17): parent the QTimer to _app.root so
            # it is destroyed in the correct order when the root window
            # goes away (Qt docs: parented QObjects are cleaned up
            # before the event loop is destroyed). The previous no-parent
            # timer survived after root teardown and could tick into a
            # half-destroyed event loop during shutdown.
            _app._proxy_watchdog_timer = QTimer(_app.root)
            _app._proxy_watchdog_timer.timeout.connect(
                _verify_client_proxies_still_installed
            )
            _app._proxy_watchdog_timer.start(30_000)
            logger.info('Proxy watchdog armed (30s interval)')
        except Exception as exc:
            logger.error('Failed to arm proxy watchdog: %s', exc)
        # CF-1 fix (2026-04-20): start the long-poll change_listener so
        # server-side change_log events propagate to this client's local
        # event_bus. Without this, multi-client deployments silently
        # desync — each client only sees the result of its own actions.
        # MainWindow's STATUSES_CHANGED / CASE_ADDED / CASE_UPDATED /
        # CASE_DELETED / FORCE_RESYNC subscribers (main_window.py:2814+)
        # are wired to receive these — they just had no source.
        # Pre-conditions verified before this insertion point:
        #   * api_client.configure() ran (with the proper https://...
        #     base + cert pin via resolve_endpoint, see ``main()``
        #     client block).
        #   * event_bus.set_root(_app.root) ran (in _setup_services).
        # The start() call is idempotent (line 75 of change_listener:
        # ``if _thread is not None and _thread.is_alive(): return``)
        # and only spawns a thread when ``_is_client_mode()`` is True,
        # which it is on this branch.
        try:
            from utils import change_listener
            change_listener.start()
            logger.info('Change listener started (long-poll /changes)')
        except Exception as exc:
            logger.error('Failed to start change listener: %s', exc)
        return

    try:
        scheduler.init(_app.notification_queue)
        scheduler.start()
        logger.info('Scheduler started')
    except Exception as exc:
        logger.error('Failed to start scheduler: %s', exc)
        _show_error(
            'Scheduler Error',
            'Background monitoring could not start.\n'
            'Deadline notifications will not work until you restart the application.\n\n'
            f'Error: {exc}',
        )

    # R5-5: server clock sanity check. Deadline math + notification
    # scheduling all use the SERVER's wall clock. A wrong system clock
    # (BIOS battery dead, no NTP sync) silently corrupts every "days
    # remaining" calculation. Log loud at startup so support can spot it.
    if APP_ROLE == 'server':
        from datetime import datetime as _dt
        _now = _dt.now()
        if not (2024 < _now.year < 2030):
            logger.error(
                'R5-5: SYSTEM CLOCK APPEARS WRONG (%s) — '
                'fix Windows time-sync before relying on deadlines',
                _now.isoformat(),
            )
        else:
            logger.info('R5-5: server clock OK: %s', _now.isoformat())

    # ──────────────────────────────────────────────────────────────────
    # 2026-04-23 FIX — Server staging directory bootstrap
    # ──────────────────────────────────────────────────────────────────
    # Before starting the RPC server, ensure the SHARED staging directory
    # (``staging_local`` in app_config, typically ``C:\TrademarkFiles\_staging``)
    # actually exists on this machine. Prior to this fix the server would
    # happily start and accept RPC connections even when ``_staging`` was
    # missing — every client import then failed deep inside
    # ``upload_staging.stage_for_upload`` because the UNC target could not
    # be written to. The Test-Connection probe on the client surfaced this
    # as a generic "Shared folder: FAIL / network or file-server" timeout
    # because the SMB cold-handshake took longer than the 5 s probe
    # budget, completely hiding the real root cause.
    #
    # The server is the authoritative owner of ``staging_local`` — the
    # wizard's "🔧 Auto-Setup" button uses elevation to create it, but
    # admins who set up the SMB share manually (``net share``) never hit
    # that button, so the mkdir step was missed. Running it here at every
    # server startup makes the system self-healing (accidental deletion
    # recovers on next restart) and consistent with the analogous
    # auto-create behaviour for the local DATA_DIR/_staging in
    # ``helpers.ensure_dirs``. Failure is logged at CRITICAL but does NOT
    # block RPC start — the RPC service is still useful for read-only
    # clients, and an admin watching the log gets a clear actionable
    # message instead of a silent divergence.
    if APP_ROLE == 'server':
        try:
            from pathlib import Path as _Path
            _, _staging_local = app_config.get_staging_paths()
            _staging_path = _Path(_staging_local)
            _staging_path.mkdir(parents=True, exist_ok=True)
            logger.info(
                'Server staging directory ready: %s', _staging_local,
            )
        except app_config.ConfigError as _cfg_exc:
            # Standalone or partially-configured server — skip silently,
            # upload_staging will raise a clearer error if someone tries
            # to use it.
            logger.debug(
                'Server staging bootstrap skipped (config missing): %s',
                _cfg_exc,
            )
        except Exception as _mkdir_exc:
            logger.critical(
                'Server staging directory could NOT be created (%s: %s) '
                '— RPC will still start but client uploads WILL FAIL '
                'until the directory exists. Check permissions and '
                'disk space on the configured staging_local path.',
                type(_mkdir_exc).__name__, _mkdir_exc,
            )

    # Step 16 / A: in server mode, host the in-process RPC server so other
    # office PCs can connect. Started AFTER database.initialize() and
    # scheduler.start() so the lock-ordering contract holds (F-6).
    if APP_ROLE == 'server':
        try:
            from server import launcher as _rpc_launcher
            cfg = app_config.load()
            _rpc_launcher.start_rpc_server(
                host=cfg['bind_host'],
                port=cfg['bind_port'],
                token=cfg['token'],
                log_level=cfg.get('rpc_log_level', 'warning'),
            )
            logger.info('RPC server started on %s:%s', cfg['bind_host'], cfg['bind_port'])
        except Exception as exc:
            logger.critical('Failed to start RPC server: %s', exc, exc_info=True)
            QMessageBox.critical(
                None, 'RPC Server Error',
                f'The trademark RPC server could not start.\n\nError: {exc}',
            )


# ══════════════════════════════════════════════════════════════════════════
#  Entry point
# ══════════════════════════════════════════════════════════════════════════

def _maybe_initialize_sentry() -> str:
    """Best-effort Sentry init that respects the app_config lifecycle.

    First launch legitimately has no ``app_config.json`` yet, so
    "missing config" must be treated as a deferred state rather than as
    a Sentry failure. Returns an explicit outcome so ``main()`` can log
    only the states that need operator attention.

    KNOWN LIMITATION: this helper governs when the application MAY try
    ``sentry_setup.initialize()``, but it does not introspect the
    underlying SDK's internal state after a failed attempt. A later
    retry that succeeds proves only the app-level decision flow, not
    whether an earlier failure left partial SDK globals behind.
    """
    try:
        from utils import sentry_setup as _sentry_setup
    except Exception as exc:
        return f'failed:import:{type(exc).__name__}: {exc}'

    if _sentry_setup.is_enabled():
        return 'already-enabled'

    if _EARLY_CLIENT_CONFIG_BROKEN:
        return 'deferred:config-error-latched'

    if not app_config.exists():
        return 'deferred:no-config-yet'

    try:
        cfg = app_config.load()
    except app_config.ConfigError as exc:
        return f'deferred:config-error:{type(exc).__name__}: {exc}'

    if not bool(cfg.get('error_reporting_enabled', False)):
        return 'skipped:disabled'

    _dsn = cfg.get('sentry_dsn', '') or ''
    if not _dsn:
        return 'skipped:no-dsn'

    try:
        import getpass as _getpass
        _sentry_setup.initialize(
            dsn=_dsn,
            release=app_config.APP_VERSION,
            environment=os.environ.get('TRADEM_ENV', 'development'),
            user_identifier=_getpass.getuser(),
        )
    except Exception as exc:
        return f'failed:{type(exc).__name__}: {exc}'

    return 'initialized' if _sentry_setup.is_enabled() else 'skipped:initialize-noop'


def _log_sentry_init_outcome(outcome: str, *, phase: str) -> None:
    """Log only the Sentry init outcomes that require attention."""
    global _SENTRY_INIT_LAST_OUTCOME
    _prev = _SENTRY_INIT_LAST_OUTCOME
    if outcome.startswith('deferred:'):
        logger.debug('Sentry init deferred during %s: %s', phase, outcome)
    elif outcome.startswith('failed:'):
        logger.warning('Sentry init skipped during %s: %s', phase, outcome)
    elif outcome == 'initialized' and _prev.startswith('failed:'):
        logger.warning(
            'Sentry initialized during %s after an earlier failed init '
            'in the same process. KNOWN LIMITATION: the app-level retry '
            'state machine does not verify whether the earlier failure '
            'left partial sentry-sdk state behind. Tripwire: if failed'
            '→initialized transitions recur in bug reports, add explicit '
            'SDK-state verification or a guarded singleton init.',
            phase,
        )
    _SENTRY_INIT_LAST_OUTCOME = outcome


def main() -> None:
    """Initialize all components in the correct order and run the application."""

    # ── 0. Single-instance guard ─────────────────────────────────────────
    if not _acquire_single_instance_lock():
        _write_show_signal()
        return

    # ─────────────────────────────────────────────────────────────────────
    # MAIN-13 FIX (2026-04-17): guarantee the single-instance lock is
    # released on EVERY sys.exit() path. Previously main() had four early
    # exit points (fatal config, version mismatch, server unreachable,
    # proxies-not-installed) that called ``sys.exit(1)`` WITHOUT a prior
    # ``_release_single_instance_lock()``. The lock file then stayed on
    # disk with a dead PID — next launch saw a "stale lock" and (on
    # Windows) could fail to break it, blocking the app from ever
    # starting again. atexit handlers fire for sys.exit() but NOT for
    # os._exit(); the restart paths that use os._exit() handle their
    # own lock cleanup by explicitly removing the file. The release
    # function is idempotent so double-release is safe.
    # See .claude/bug_reports/new_2026-04-17/MAIN-13_*.md
    # ─────────────────────────────────────────────────────────────────────
    import atexit as _atexit_main
    _atexit_main.register(_release_single_instance_lock)

    # ── 1. Logging — first thing ──────────────────────────────────────────
    # F-002/F-003 unification (2026-04-22): ``setup_logging`` now raises
    # ``LoggingSetupError`` on fatal setup failures (logs dir unusable,
    # OR every handler path failed). Pre-fix: an unwrapped ``LOGS_DIR.
    # mkdir`` failure propagated out of ``main()`` and — in frozen
    # ``console=False`` builds — vanished into a null stderr, giving
    # the user a silent process death. Post-fix: same user-visible
    # fatal path as ``ensure_dirs`` below (native MessageBoxW, stderr
    # breadcrumb, release single-instance lock, sys.exit(1)).
    #
    # If we catch LoggingSetupError here, the logger may be partially
    # initialised OR not at all. We intentionally do NOT call
    # ``logger.critical`` before the MessageBox: the logger itself is
    # what just failed. stderr + native dialog are the only trustworthy
    # channels at this exact moment in the startup sequence.
    try:
        app_logger.setup_logging()
    except app_logger.LoggingSetupError as _log_exc:
        _fatal_detail = (
            f'TrademarkMonitor cannot start because the logging '
            f'subsystem could not be initialised.\n\n'
            f'Details: {_log_exc}\n\n'
            f'Common causes:\n'
            f'  • %LOCALAPPDATA%\\TrademarkMonitor\\logs is on a '
            f'read-only overlay (Windows Sandbox / WDAG / corporate '
            f'policy).\n'
            f'  • Antivirus has quarantined the logs folder or a '
            f'rotated log file.\n'
            f'  • The disk is full.\n'
            f'  • The build has no console AND the log file is '
            f'unwriteable, so the app would run blind to diagnostics.\n\n'
            f'Please fix the path and relaunch.'
        )
        try:
            if sys.platform == 'win32':
                import ctypes as _ctypes
                _MB_FLAGS = 0x10 | 0x40000  # MB_ICONERROR | MB_TOPMOST
                _ctypes.windll.user32.MessageBoxW(
                    None, _fatal_detail,
                    'TrademarkMonitor — Startup Failed',
                    _MB_FLAGS,
                )
        except Exception:
            pass
        if sys.stderr is not None:
            print(f'[STARTUP FATAL] {_fatal_detail}', file=sys.stderr)
        try:
            _release_single_instance_lock()
        except Exception:
            pass
        sys.exit(1)
    logger.info('=== Application starting ===')

    # ── 1.0a. DIAG-HTTPS-2026-04-20: process-wide HTTP connection tracer.
    # Mirrors api_client._install_http_connection_tracer but installs at
    # the main() level so non-client roles (server, standalone) also get
    # diagnostics. Catches ANY plain-HTTP attempt to a non-loopback host
    # — including paths that bypass api_client entirely (Qt networking,
    # third-party libs, sentry, scheduler probes). REMOVE once the rogue
    # caller is identified.
    try:
        import urllib3.connectionpool as _diag_cp
        import traceback as _diag_tb
        if not getattr(_diag_cp, '_GLOBAL_HTTP_TRACE', False):
            _diag_orig = _diag_cp.HTTPConnectionPool._new_conn

            def _diag_traced(self):
                _h = (self.host or '').strip().lower()
                if _h not in ('127.0.0.1', 'localhost', '::1'):
                    logger.error(
                        'GLOBAL-HTTP: host=%s port=%s\nSTACK:\n%s',
                        self.host, self.port,
                        ''.join(_diag_tb.format_stack()),
                    )
                return _diag_orig(self)

            _diag_cp.HTTPConnectionPool._new_conn = _diag_traced
            _diag_cp._GLOBAL_HTTP_TRACE = True
            logger.info('DIAG-HTTPS: process-wide HTTP tracer installed')
    except Exception as _diag_exc:
        logger.warning('DIAG-HTTPS: tracer install failed: %s', _diag_exc)

    # ── 1.0. Wizard-bug follow-up #2 (2026-04-20): early-install report
    # ─────────────────────────────────────────────────────────────────────
    # The first thing that should appear in the log is the OUTCOME of
    # the module-load proxy install (run BEFORE this logger existed).
    # If it failed, we log the captured exception + traceback NOW so a
    # WDAG / sandbox / frozen-PyInstaller edge case is no longer
    # invisible. The downstream "ProgrammingError: database.initialize()
    # must be called before get_connection()" used to be the ONLY
    # symptom the user saw — now the root cause appears one log line
    # earlier and is searchable.
    if _EARLY_INSTALL_OUTCOME == 'installed':
        logger.info(
            'early-install: proxies installed at module-load time '
            '(client mode active before any data-layer import)'
        )
    elif _EARLY_INSTALL_OUTCOME == 'skipped:no-config-yet':
        logger.info(
            'early-install: skipped:no-config-yet '
            '(first launch without app_config.json yet)'
        )
    elif _EARLY_INSTALL_OUTCOME.startswith('skipped'):
        logger.info('early-install: %s', _EARLY_INSTALL_OUTCOME)
    elif _EARLY_INSTALL_OUTCOME.startswith('failed'):
        logger.critical(
            'early-install: %s — proxies were NOT installed, the UI '
            'will likely fail with "ProgrammingError: '
            'database.initialize() must be called before '
            'get_connection()" when it tries to load data. Traceback:\n%s',
            _EARLY_INSTALL_OUTCOME, _EARLY_INSTALL_TRACEBACK or '(no tb)',
        )
    else:
        logger.warning(
            'early-install: unexpected outcome %r — investigate.',
            _EARLY_INSTALL_OUTCOME,
        )

    # ── 1.1. Sentry (Patch 1, #23) — opt-in crash reporting ──────────────
    # Keep the early attempt so startup failures past this point are
    # captured when a valid config already exists. On first launch the
    # config is intentionally absent, so that state is a quiet defer —
    # not a warning-worthy Sentry failure.
    _sentry_init_outcome = _maybe_initialize_sentry()
    _log_sentry_init_outcome(_sentry_init_outcome, phase='startup')

    # ─────────────────────────────────────────────────────────────────────
    # F-002 FIX (2026-04-22) — abort startup on directory creation failure
    # ─────────────────────────────────────────────────────────────────────
    # Pre-fix flow: ``ensure_dirs`` silently returned on any ``mkdir``
    # failure, and this except block only logged-critical-and-continued.
    # Startup advanced to ``database.initialize`` which hit "unable to
    # open database file" → the user saw a confusing DB error that had
    # nothing to do with the real cause (locked-down ``LOCALAPPDATA``,
    # WDAG/Sandbox read-only overlay, disk full, …).
    #
    # Post-fix flow: ``ensure_dirs`` raises ``DataDirectoryError`` with
    # the exact failing path. We treat it as fatal — release the single-
    # instance lock, surface a user-visible error via the platform's
    # native message box (QApplication is NOT yet created here; using
    # ``ctypes.windll.user32.MessageBoxW`` on Windows avoids pulling Qt
    # up before we know the filesystem is usable), and ``sys.exit(1)``.
    #
    # Why stderr + native MessageBox instead of QMessageBox: this step
    # runs BEFORE ``QApplication(sys.argv)`` — creating the QApplication
    # itself requires temporary state (``QStandardPaths`` caches, Qt's
    # own data dir) whose behaviour under a broken LOCALAPPDATA is
    # undefined. Native MessageBoxW on Windows is a single user32 call
    # that works even when the rest of the environment is hostile.
    # Non-Windows platforms fall through to stderr only — the only
    # supported target is Windows per the deployment docs.
    try:
        helpers.ensure_dirs()
    except helpers.DataDirectoryError as _dir_exc:
        logger.critical(
            'Startup aborted: required data directory unusable (%s). '
            'Fix the path permission / disk space, then relaunch.',
            _dir_exc,
        )
        # Best-effort user-visible error that does NOT need QApplication.
        _fatal_detail = (
            f'TrademarkMonitor cannot start because a required data '
            f'directory could not be created:\n\n'
            f'{_dir_exc.path}\n\n'
            f'Details: {_dir_exc.__cause__!r}\n\n'
            f'Common causes:\n'
            f'  • %LOCALAPPDATA% is on a read-only overlay (Windows '
            f'Sandbox / WDAG / corporate policy).\n'
            f'  • The disk is full.\n'
            f'  • Antivirus has quarantined the folder.\n\n'
            f'Please fix the path and relaunch.'
        )
        try:
            if sys.platform == 'win32':
                import ctypes as _ctypes
                # MB_OK (0x0) + MB_ICONERROR (0x10) + MB_TOPMOST (0x40000)
                _MB_FLAGS = 0x10 | 0x40000
                _ctypes.windll.user32.MessageBoxW(
                    None, _fatal_detail,
                    'TrademarkMonitor — Startup Failed',
                    _MB_FLAGS,
                )
        except Exception as _dlg_exc:
            logger.debug('fatal dialog (MessageBoxW) failed: %s', _dlg_exc)
        # Always emit to stderr as a last resort — devs running from
        # a console see it immediately; frozen builds with redirected
        # stderr preserve it in whatever log file the operator captured.
        if sys.stderr is not None:
            print(
                f'[STARTUP FATAL] {_fatal_detail}',
                file=sys.stderr,
            )
        # Release the single-instance lock so a retry after the user
        # fixes permissions does not hit a stale-lock retry window.
        try:
            _release_single_instance_lock()
        except Exception as _rel_exc:
            logger.debug('single-instance release after F-002 exit failed: %s', _rel_exc)
        sys.exit(1)
    except Exception as exc:
        # Belt-and-braces: any OTHER exception from ensure_dirs (none
        # are expected — DataDirectoryError wraps every OSError the
        # function can raise) falls through with the old log-and-
        # continue behaviour. Worst case the next startup step fails
        # with its own clearer error; we do not want a surprise class
        # of exception to pivot the process into ``sys.exit`` silently.
        logger.critical(
            'Unexpected exception from helpers.ensure_dirs: %s — '
            'continuing startup, but downstream failures are likely.',
            exc, exc_info=True,
        )

    # ── 1.2. QApplication — created EARLY so error dialogs work ──────────
    # F-001 fix: _resolve_role() and client-mode health checks may need to
    # show QMessageBox on error. QMessageBox requires a QApplication to
    # exist; creating it here (before any error path) prevents the crash.
    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    _app.qt_app = qt_app

    # ── SHOW-SPY: opt-in toplevel-widget tracer (F-01, was always-on diagnostic).
    # Set TRADEM_SHOW_SPY=1 to enable when chasing "widget flashed before
    # root.show()" bugs. Logs at DEBUG (not WARNING) so even when enabled it
    # does not poison the WARNING level operators rely on for real signals.
    if os.environ.get('TRADEM_SHOW_SPY'):
        from PyQt6.QtCore import QObject as _DbgQObject, QEvent as _DbgQEvent
        class _ShowSpy(_DbgQObject):
            def eventFilter(self, obj, event):
                try:
                    et = event.type()
                    if et == _DbgQEvent.Type.Show:
                        parent = obj.parent() if hasattr(obj, 'parent') else None
                        if parent is None:
                            cls = type(obj).__name__
                            try:
                                objname = obj.objectName() if hasattr(obj, 'objectName') else ''
                            except Exception:
                                objname = ''
                            logger.debug('SHOW-SPY: TOPLEVEL cls=%s objname=%r', cls, objname)
                except Exception:
                    pass
                return False
        _app._show_spy = _ShowSpy()
        qt_app.installEventFilter(_app._show_spy)
        logger.info('SHOW-SPY: installed (TRADEM_SHOW_SPY=1)')

    # ─────────────────────────────────────────────────────────────────────
    # MAIN-02 FIX (2026-04-17): check if the module-load config load
    # latched a fatal-config sentinel. Without this, a corrupt/
    # undecipherable config silently falls back to standalone — the
    # client then writes into a LOCAL empty DB thinking it is connected
    # to the server. Prefer a loud failure over silent data loss.
    # ─────────────────────────────────────────────────────────────────────
    if _EARLY_CLIENT_CONFIG_BROKEN:
        logger.critical(
            'Early config load failed (%s) — refusing to continue '
            'with standalone fallback as it could cause data loss.',
            _EARLY_CLIENT_CONFIG_ERROR,
        )
        QMessageBox.critical(
            None, 'Configuration Error',
            'app_config.json is present but could not be loaded.\n\n'
            'This typically happens when:\n'
            '  • The encrypted token cannot be decrypted on this PC\n'
            '    (profile copied from another machine, Windows reinstalled,\n'
            '     or DPAPI master key rotated).\n'
            '  • The JSON file is malformed or missing required fields.\n\n'
            f'Details: {_EARLY_CLIENT_CONFIG_ERROR}\n\n'
            'Recovery:\n'
            '  1. Delete %LOCALAPPDATA%\\TrademarkMonitor\\app_config.json\n'
            '  2. Relaunch — the first-run wizard will appear.\n'
            '  3. Reconfigure this PC (paste a fresh invite code for clients).'
        )
        sys.exit(1)

    # ── 1.5. Resolve role + monkey-patch data layer in client mode ────────
    role = _resolve_role()
    logger.info('App role: %s', role)
    _sentry_post_role_outcome = _maybe_initialize_sentry()
    if _sentry_post_role_outcome != _sentry_init_outcome:
        _log_sentry_init_outcome(_sentry_post_role_outcome, phase='post-role')
    if role == 'client':
        from modules import api_client
        cfg = app_config.load()
        # Wizard-bug follow-up (2026-04-20): resolve scheme via
        # api_client.resolve_endpoint instead of hardcoding http://.
        # ``_install_rpc_proxies_if_client`` (module-load) configured
        # api_client with a placeholder ``http://`` base_url so the
        # ``install_into_sys_modules`` call could run synchronously
        # before the data-layer imports below — but it cannot do
        # network I/O safely (no logger, no QApplication). HERE,
        # after logging + QApplication are alive, we run the proper
        # HTTPS-first probe and re-configure with the right scheme +
        # tls_fingerprint. The proxies installed at module-load
        # remain bound; only the ``_session`` + ``_base_url`` inside
        # api_client get swapped via the ``configure()`` lock.
        _host = cfg['server_host']
        _port = cfg['server_port']
        # F-006 (audit fix): an invite-supplied ``tls_fingerprint``
        # in app_config takes precedence over runtime endpoint
        # discovery. ``resolve_endpoint`` is a trust-on-first-use
        # substitute — it ACCEPTS whatever certificate the first
        # responder presents and pins THAT hash. A MITM intercepting
        # the client's first contact would therefore become the
        # pinned cert. The invite-flow now preserves the server-admin's
        # fingerprint through the wizard into ``app_config.json``;
        # honouring it here closes the TOFU window for properly-onboarded
        # clients while keeping ``resolve_endpoint`` as the legacy /
        # missing-pin fallback.
        _pinned_fp = (
            str(cfg.get('tls_fingerprint') or '').strip().lower()
        )
        if _pinned_fp:
            # Pin first, scheme follows the pin. We default to HTTPS
            # because a fingerprint only has meaning under TLS; a
            # client config that pinned a hash but advertised
            # ``http://`` is misconfigured.
            _base = f'https://{_host}:{_port}'
            _fp = _pinned_fp
            logger.info(
                'main(): using pinned tls_fingerprint from app_config '
                '(F-006: invite-supplied pin honoured, '
                'resolve_endpoint TOFU bypassed).'
            )
        else:
            try:
                _base, _fp = api_client.resolve_endpoint(_host, _port)
            except Exception as _resolve_exc:
                logger.warning(
                    'main(): resolve_endpoint(%s:%s) failed (%s) — falling '
                    'back to legacy http:// base_url. The health probe '
                    'below will surface the failure to the user.',
                    _host, _port, _resolve_exc,
                )
                _base, _fp = f'http://{_host}:{_port}', None
        api_client.configure(
            base_url=_base,
            token=cfg['token'],
            tls_fingerprint=_fp,
            verify=False if _base.startswith('https://') else None,
        )
        # Probe the server BEFORE the UI loads. Round 1: simple log + hard
        # exit on failure (Retry/Exit dialog is plan step 32 / R3-4 area).
        try:
            health = api_client.health(timeout=5.0)
            from utils.app_config import APP_VERSION
            if health.get('version') != APP_VERSION:
                logger.critical(
                    'Version mismatch: client=%s server=%s',
                    APP_VERSION, health.get('version'),
                )
                QMessageBox.critical(
                    None, 'Version Mismatch',
                    f'Client version {APP_VERSION} does not match server '
                    f'version {health.get("version")}. Please update this PC.',
                )
                sys.exit(1)
        except SystemExit:
            raise
        except Exception as exc:
            logger.critical('Server unreachable at startup: %s', exc)
            QMessageBox.critical(
                None, 'Server Unreachable',
                f'Cannot reach the trademark server.\n\nError: {exc}',
            )
            sys.exit(1)
        # Replace data-layer modules with RPC proxies BEFORE the UI imports them.
        api_client.install_into_sys_modules()

        # Defensive post-check: if proxies STILL did not take effect (e.g.
        # first-run race where real cases_db was already bound to a local
        # name in some module), surface the root cause LOUDLY instead of
        # letting the UI fall through to the misleading "ProgrammingError:
        # database.initialize() must be called before get_connection()"
        # one reload_table() later. Normally the safety-net restart in
        # ``_resolve_role`` catches this, but on platforms where
        # ``subprocess.Popen`` misbehaves (Windows Sandbox / WDAG) the
        # child process may never actually start — the user sees the
        # original process UI and a confusing DB error. The log + dialog
        # below make the situation debuggable.
        # Wizard-bug follow-up #2 (2026-04-20): the OLD check below only
        # verified ``sys.modules['modules.cases_db']`` AFTER calling
        # install_into_sys_modules() — it would always pass, even if the
        # MODULE-LOAD install failed and main.py / main_window.py / etc.
        # already bound their local ``cases_db`` name to the REAL module.
        # A late install can update sys.modules but CANNOT rebind names
        # that other modules captured via ``from modules import cases_db``
        # at their own module-load time.
        #
        # The robust check verifies the LOCAL ``cases_db`` reference held
        # by THIS module — if main.py's cases_db is not a _RemoteModule,
        # the early init failed AND every other importer (main_window,
        # detail_window, common_actions, ...) is also holding a stale
        # real-module reference. No rebind from here can fix it; only a
        # restart will.
        _cases_db_local = cases_db  # noqa: F821 — bound at line 237
        _cases_db_in_sys = sys.modules.get('modules.cases_db')
        if (
            not isinstance(_cases_db_local, api_client._RemoteModule)
            or not isinstance(_cases_db_in_sys, api_client._RemoteModule)
        ):
            logger.critical(
                'Client mode: proxies NOT in effect. '
                'main.cases_db is %s, sys.modules[modules.cases_db] is %s. '
                'Early-install outcome was: %s',
                type(_cases_db_local).__name__,
                type(_cases_db_in_sys).__name__,
                _EARLY_INSTALL_OUTCOME,
            )
            if _EARLY_INSTALL_TRACEBACK:
                logger.critical(
                    'Early-install traceback:\n%s', _EARLY_INSTALL_TRACEBACK,
                )
            try:
                QMessageBox.critical(
                    None, 'Client Activation Incomplete',
                    'Client mode is configured but the data-layer '
                    'network proxies failed to activate in this '
                    'process.\n\n'
                    f'Reason: {_EARLY_INSTALL_OUTCOME}\n\n'
                    'Please close this window and launch the application '
                    'again. On the second start the config file is '
                    'present at module-load time and the proxies will '
                    'install correctly.'
                )
            except Exception:
                pass
            sys.exit(1)

    # ── 2. Theme — load after QApplication exists ─────────────────────────
    from ui import theme as _theme_mod
    _saved_theme = _theme_mod.get_saved_theme()
    try:
        qt_app.setStyleSheet(_theme_mod.load_theme_qss(_saved_theme))
        _theme_mod._current_theme = _saved_theme
        logger.info('Theme loaded: %s', _saved_theme)
    except Exception as exc:
        logger.warning('Failed to load QSS stylesheet: %s', exc)

    # ── 3-4. Database + defaults ──────────────────────────────────────────
    # Production-grade (2026-04-17): BEFORE initialize() touches the DB,
    # check whether the file is suspiciously empty (likely a WAL-corruption
    # rollback after a force-kill / BSOD / power loss) AND a recent backup
    # exists. If so, offer the user a one-click restore — this prevents the
    # "I opened the app and all my cases are gone" scenario that happens
    # when SQLite's crash-recovery protocol discards a torn WAL. Skipped in
    # client mode because clients have no local DB.
    if APP_ROLE != 'client':
        try:
            _recovery_info = database.check_recovery_needed()
        except Exception as _rec_exc:
            logger.warning('check_recovery_needed failed: %s', _rec_exc)
            _recovery_info = None
        if _recovery_info and _recovery_info.get('needs_recovery'):
            logger.critical(
                'Recovery opportunity detected: %s',
                _recovery_info['reason'],
            )
            _backup_path = _recovery_info['latest_backup']
            _backup_cases = _recovery_info['latest_backup_cases']
            _backup_age = _recovery_info['latest_backup_age_hours']
            _box = QMessageBox(None)
            _box.setIcon(QMessageBox.Icon.Warning)
            _box.setWindowTitle('Database Recovery')
            _box.setText(
                f'The trademark database appears to be empty, but a backup '
                f'with <b>{_backup_cases} cases</b> was found '
                f'({_backup_age:.1f} hours old).\n\n'
                f'This usually happens after a power loss, system crash, '
                f'or force-kill while the app was writing.\n\n'
                f'Would you like to restore your data from the backup?'
            )
            _box.setInformativeText(
                f'Backup file: {_backup_path.name}\n'
                f'If you say No, the app will start with a blank database '
                f'(your previous data will remain in {_backup_path.parent}).'
            )
            _yes = _box.addButton('Restore from backup', QMessageBox.ButtonRole.AcceptRole)
            _box.addButton('Start blank', QMessageBox.ButtonRole.RejectRole)
            _box.setDefaultButton(_yes)
            _box.exec()
            if _box.clickedButton() is _yes:
                try:
                    database.restore_from_backup(_backup_path)
                    logger.info(
                        'User accepted restore — %d cases recovered',
                        _backup_cases,
                    )
                    QMessageBox.information(
                        None, 'Recovery Complete',
                        f'Restored {_backup_cases} cases from backup.\n\n'
                        f'The broken database was renamed with a '
                        f'.broken_YYYYMMDD_HHMMSS suffix in the data folder '
                        f'in case support needs it.',
                    )
                except Exception as _restore_exc:
                    logger.critical(
                        'Restore failed: %s', _restore_exc, exc_info=True,
                    )
                    QMessageBox.critical(
                        None, 'Restore Failed',
                        f'Could not restore from backup:\n\n{_restore_exc}\n\n'
                        f'The app will continue startup with the current '
                        f'database. Contact support if you need manual '
                        f'recovery.',
                    )
            else:
                logger.info('User declined restore — starting with blank DB')

    if not _setup_database():
        _release_single_instance_lock()
        return

    # ── 5. Root window ─────────────────────────────────────────────────────
    _app.root = _RootWindow()
    _app.root.setWindowTitle('Trademark Monitor')
    _app.root.resize(1200, 720)
    _app.root.setMinimumSize(900, 550)

    # ── 6-8. Services ─────────────────────────────────────────────────────
    # CR-04: each stage is wrapped — a failure here must not leave half of
    # the app running (e.g. scheduler firing against an uninitialized UI).
    try:
        _setup_services()
    except Exception as exc:
        logger.critical('Failed to set up services: %s', exc, exc_info=True)
        QMessageBox.critical(None, 'Startup Error',
                             f'Failed to initialize services.\n\nError: {exc}')
        _release_single_instance_lock()
        return

    # ── 9-10. UI ──────────────────────────────────────────────────────────
    try:
        _setup_ui()
    except Exception as exc:
        logger.critical('Failed to set up UI: %s', exc, exc_info=True)
        QMessageBox.critical(None, 'Startup Error',
                             f'Failed to initialize the main window.\n\nError: {exc}')
        try:
            database.close_all()
        except Exception as db_exc:
            logger.debug('UI-failure cleanup: database.close_all() failed: %s', db_exc)
        _release_single_instance_lock()
        return

    # ── 11-13. Background tasks ───────────────────────────────────────────
    try:
        _setup_background()
    except Exception as exc:
        # Non-fatal — app can still run without tray/scheduler
        logger.error('Failed to set up background tasks: %s', exc, exc_info=True)

    # ── 14. First run ─────────────────────────────────────────────────────
    _handle_first_run()

    # ── 15. Start check_queue loop via QTimer ─────────────────────────────
    # MAIN-05 FIX (2026-04-17): delete any stale show.signal left behind
    # by a crashed previous session so a fresh startup does not spurious-
    # unminimize the main window. The only "live" signals are those a
    # concurrent second instance writes AFTER our lock is held.
    try:
        if os.path.exists(_SHOW_SIGNAL_PATH):
            os.remove(_SHOW_SIGNAL_PATH)
            logger.info('Removed stale show.signal from previous session')
    except Exception as _sig_exc:
        logger.debug('startup: show.signal cleanup: %s', _sig_exc)

    # MAIN-15 FIX (2026-04-17): parent to the root window so Qt tears
    # the timer down in the correct order during shutdown (before the
    # event loop dies) and GC cannot destroy it while a tick is still
    # pending.
    _app._check_queue_timer = QTimer(_app.root)
    _app._check_queue_timer.timeout.connect(check_queue)
    _app._check_queue_timer.start(_CHECK_QUEUE_INTERVAL_MS)
    logger.info('check_queue loop started')

    # ── 16. Show window + Main Loop ───────────────────────────────────────
    # Allow Ctrl+C / SIGTERM / SIGBREAK to terminate the Qt event loop cleanly.
    # Qt blocks Python signal handling; a periodic no-op timer lets Python
    # process signals between Qt events.
    #
    # IMPORTANT: the handler only *flags* the request — the real _quit_app
    # runs from check_queue on the main thread. Calling _quit_app() directly
    # from a signal handler is unsafe because _quit_app shows a QMessageBox
    # and acquires write_lock for up to 30s; if a signal fires while a modal
    # dialog is already open or the event loop is otherwise blocked, a direct
    # call would deadlock. That exact scenario was the root cause behind
    # users resorting to Stop-Process -Force, which corrupts the WAL.
    def _request_shutdown(_signum, _frame):
        # Signal-handler signature is fixed by Python's signal module; both
        # params are unused on purpose (leading underscore silences linters).
        _app._shutdown_requested = True

    signal.signal(signal.SIGINT, _request_shutdown)
    # Batch 04 / Snake.md 3.23: without a SIGTERM handler, Windows Task
    # Scheduler / systemd / process managers cannot ask the app to
    # shut down cleanly — the process is hard-killed before
    # launcher.shutdown() can drain in-flight RPC calls and WAL-
    # checkpoint the DB. Register the same flag-setter used for SIGINT.
    # On Windows, Python delivers Ctrl+Break as SIGBREAK; route it to the
    # same path so "End Task" from Task Manager is also graceful.
    try:
        signal.signal(signal.SIGTERM, _request_shutdown)
    except (ValueError, AttributeError) as exc:
        # Only happens if main() is called off the main thread or on
        # a platform that doesn't support SIGTERM (none known).
        logger.warning('main: SIGTERM registration skipped (%s)', exc)
    if hasattr(signal, 'SIGBREAK'):  # Windows only
        try:
            signal.signal(signal.SIGBREAK, _request_shutdown)
        except (ValueError, AttributeError) as exc:
            logger.warning('main: SIGBREAK registration skipped (%s)', exc)
    # F-018 fix: store the timer in _app so _quit_app() can stop it,
    # preventing accumulation if main() is ever called more than once.
    # MAIN-15 FIX (2026-04-17): parent to qt_app so the timer is
    # cleaned up with the application lifetime. We parent to qt_app
    # (not _app.root) because this is purely the Python-signal bridge
    # and should survive exactly as long as the Qt event loop does —
    # including any window-less shutdown paths.
    _app._sigint_timer = QTimer(qt_app)
    _app._sigint_timer.timeout.connect(lambda: None)
    _app._sigint_timer.start(500)

    # Patch 1 (#23): route uncaught Python exceptions through the logger
    # and (if enabled) Sentry. Kept after all wiring so shutdown helpers
    # are in place if the hook fires during teardown.
    _original_excepthook = sys.excepthook

    def _global_excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            _original_excepthook(exc_type, exc_value, exc_tb)
            return
        logger.error('Uncaught exception',
                     exc_info=(exc_type, exc_value, exc_tb))
        try:
            from utils import sentry_setup as _sentry_setup
            _sentry_setup.capture_exception(exc_value)
        except Exception:  # never let reporting itself crash
            pass
        _original_excepthook(exc_type, exc_value, exc_tb)

    sys.excepthook = _global_excepthook

    logger.info('=== Application ready ===')
    _app.root.show()
    exit_code = qt_app.exec()

    logger.info('=== Application exited ===')

    try:
        if os.path.exists(_SHOW_SIGNAL_PATH):
            os.remove(_SHOW_SIGNAL_PATH)
    except Exception as exc:
        logger.debug('shutdown: could not remove show-signal file: %s', exc)
    _release_single_instance_lock()

    sys.exit(exit_code)


# ══════════════════════════════════════════════════════════════════════════
#  Entry point (Script Mode)
# ══════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    main()
