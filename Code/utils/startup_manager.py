"""
utils/startup_manager.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Manage Windows Registry entry for auto-startup at Windows login.

Uses HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
(no Administrator privileges required — user-scoped startup only).

Public interface:
    enable()   → add/update the Registry entry for this executable
    disable()  → remove the Registry entry if it exists
    is_enabled() → True if the Registry entry exists and matches current exe

⚠️ Windows-only:
    winreg is available only on Windows. All functions check for
    the frozen state (PyInstaller .exe) before operating:
    - In development mode (python main.py): no Registry operation is
      performed, a debug message is logged instead. This prevents
      registering the Python interpreter instead of the real .exe.
    - In .exe mode (PyInstaller frozen): sys.executable points to the
      actual .exe — this is the correct path to register.

⚠️ No UI, no event_bus, no DB access, no CustomTkinter.
    Caller (settings_window.py) handles all UI feedback.
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import os
import sys
import logging

from utils.helpers import APP_NAME

logger = logging.getLogger(__name__)

# Windows Registry key for user-scoped startup programs.
# HKCU does not require Administrator privileges.
_REGISTRY_RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'


def _is_frozen() -> bool:
    """Returns True if running as a PyInstaller .exe (frozen executable).

    In development mode, sys.executable points to python.exe — registering
    it in startup would launch the Python interpreter on login, not the app.
    Startup registration is only meaningful (and correct) when frozen.
    """
    return getattr(sys, 'frozen', False)


def _get_exe_path() -> str:
    """Returns the full path to the current executable.

    In .exe mode: sys.executable = full path to TrademarkMonitor.exe
    In dev mode:  sys.executable = full path to python.exe (not what we want)

    Always check _is_frozen() before calling this function.
    """
    return sys.executable


def enable() -> None:
    """Add or update the Windows Registry startup entry for this application.

    Registers sys.executable under:
        HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
        Value name: APP_NAME ('TrademarkMonitor')
        Value data: full path to TrademarkMonitor.exe

    No-op in development mode (not frozen) — logs debug message instead
    to prevent registering the Python interpreter on startup.

    Raises:
        OSError: If the Registry operation fails (permissions, corrupt hive, etc.)
                 Caller is responsible for catching and displaying the error.
    """
    if not _is_frozen():
        logger.debug(
            'startup_manager.enable(): skipped in development mode '
            '(not frozen) — would register Python interpreter, not .exe'
        )
        return

    import winreg

    exe_path = _get_exe_path()

    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _REGISTRY_RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        )
        with key:
            # MAIN-11 FIX (2026-04-17): ALWAYS quote the path. The old
            # "only if contains space" heuristic broke on paths with
            # other shell metacharacters (`&`, `^`, `%`, parens),
            # causing the boot-time Run expansion to silently mis-parse
            # and fail to launch the app. Windows Explorer happily
            # accepts always-quoted values.
            quoted_path = f'"{exe_path}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, quoted_path)
        logger.info(
            'startup_manager.enable(): registered "%s" → "%s"',
            APP_NAME, exe_path
        )
    except OSError as exc:
        logger.error(
            'startup_manager.enable(): failed to write Registry key: %s', exc
        )
        raise


def disable() -> None:
    """Remove the Windows Registry startup entry for this application.

    Removes the value named APP_NAME from:
        HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run

    Silent no-op if the entry does not exist (already disabled).
    Silent no-op in development mode (not frozen).

    Raises:
        OSError: If the Registry operation fails for reasons other than
                 the key not existing (e.g., permissions error).
                 Caller is responsible for catching and displaying the error.
    """
    if not _is_frozen():
        logger.debug(
            'startup_manager.disable(): skipped in development mode (not frozen)'
        )
        return

    import winreg

    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _REGISTRY_RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        )
        with key:
            winreg.DeleteValue(key, APP_NAME)
        logger.info(
            'startup_manager.disable(): removed "%s" from startup Registry',
            APP_NAME
        )
    except FileNotFoundError:
        # Value doesn't exist — already disabled, nothing to do
        logger.debug(
            'startup_manager.disable(): entry "%s" not found — already disabled',
            APP_NAME
        )
    except OSError as exc:
        logger.error(
            'startup_manager.disable(): failed to delete Registry key: %s', exc
        )
        raise


def is_enabled() -> bool:
    """Check if the Windows Registry startup entry exists and matches current exe.

    Reads the value named APP_NAME from:
        HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run

    Returns True only if:
        1. Currently running as .exe (frozen) — otherwise Registry
           would contain a stale path from a different installation.
        2. The Registry value exists.
        3. The registered path matches sys.executable (current .exe path).
           This handles the case where the .exe was moved or reinstalled.

    Returns:
        True if startup is enabled and up-to-date, False otherwise.
    """
    if not _is_frozen():
        return False

    import winreg

    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _REGISTRY_RUN_KEY,
            0,
            winreg.KEY_READ,
        )
        with key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
        registered_path = value.strip('"')
        current_path = _get_exe_path()
        match = (os.path.normcase(registered_path) == os.path.normcase(current_path))
        if not match:
            logger.debug(
                'startup_manager.is_enabled(): path mismatch — '
                'registered="%s", current="%s"',
                registered_path, current_path
            )
        return match
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.warning(
            'startup_manager.is_enabled(): failed to read Registry: %s', exc
        )
        return False
