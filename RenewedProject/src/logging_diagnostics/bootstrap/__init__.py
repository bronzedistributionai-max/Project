"""``bootstrap/`` — LoggingBootstrap + InitState + ExcepthookInstaller.

Per Logging Blueprint §6 + §13 + §15 + Manifest §5 logging fail-loud
invariant.
"""

from __future__ import annotations

from logging_diagnostics.bootstrap.excepthook_installer import (
    ExceptHookFn,
    ExcepthookInstaller,
)
from logging_diagnostics.bootstrap.fatal_handler import (
    FatalHandler,
    default_fatal_handler,
)
from logging_diagnostics.bootstrap.init_state import InitState, InitStateValue
from logging_diagnostics.bootstrap.logging_bootstrap import LoggingBootstrap

__all__ = [
    'ExceptHookFn',
    'ExcepthookInstaller',
    'FatalHandler',
    'InitState',
    'InitStateValue',
    'LoggingBootstrap',
    'default_fatal_handler',
]
