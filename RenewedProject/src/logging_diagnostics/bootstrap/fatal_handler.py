"""Fatal-handler — fail-loud on ``LoggingSetupError``.

Per Manifest §5 logging fail-loud invariant + Phase 3 D-04
(MessageBoxW on Windows / stderr fallback elsewhere).

The handler:
1. Builds a user-facing message describing the failure.
2. On ``sys.platform == 'win32'``: invokes ``MessageBoxW`` via
   ``ctypes.windll.user32`` with MB_ICONERROR | MB_OK.
3. Always: prints traceback to ``sys.stderr``.
4. Calls ``sys.exit(1)`` (the user MUST see the alert before process exits).

A ``fatal_handler`` is composable: tests can swap it for a stub via
``LoggingBootstrap(..., fatal_handler=test_stub)`` to verify behaviour
without actually exiting the test process.
"""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from typing import Final

#: Type alias for the fatal-handler signature.
FatalHandler = Callable[[BaseException], None]

# Win32 constants (avoid importing ctypes-dependent Win32 modules upfront).
MB_OK: Final[int] = 0x00000000
MB_ICONERROR: Final[int] = 0x00000010


def _windows_message_box(title: str, message: str) -> None:  # pragma: no cover
    """Display a Windows native MessageBox (user-facing fatal alert).

    Imports ``ctypes`` lazily so non-Windows tests don't fail on import.
    """
    import ctypes

    # ``ctypes.windll`` only exists on Windows; on POSIX mypy/ruff still parse
    # this module so we tag the access with both attr + unused-ignore tolerance.
    user32 = ctypes.windll.user32  # type: ignore[attr-defined,unused-ignore]
    user32.MessageBoxW(0, message, title, MB_OK | MB_ICONERROR)


def default_fatal_handler(error: BaseException) -> None:
    """Show a fatal alert and exit with code 1.

    Called when ``LoggingBootstrap.start`` raises. Visibility per Manifest
    §5 — the user MUST see why the application could not start logging.
    """
    title = 'TrademarkMonitor — Logging Setup Failed'
    body_lines = [
        'TrademarkMonitor cannot start because the logging subsystem failed to initialize.',
        '',
        f'Error: {type(error).__name__}: {error}',
        '',
        'Please check the application data directory for write permissions.',
    ]
    body = '\n'.join(body_lines)

    # Always emit traceback to stderr (operator visibility).
    print(body, file=sys.stderr)
    traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)

    # Windows-only: native message box.
    if sys.platform == 'win32':  # pragma: no cover — platform-specific branch
        try:
            _windows_message_box(title, body)
        except Exception:
            pass

    sys.exit(1)


__all__ = ['FatalHandler', 'default_fatal_handler']
