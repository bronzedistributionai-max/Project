"""``LogLevel`` enum — 6-level structured-log severity.

Aligned with stdlib ``logging`` module integer levels for future-proof
interop, but this enum is the canonical surface used throughout
``logging_diagnostics``. The integer values match ``logging.<LEVEL>``
constants verbatim.

Source: Logging Blueprint §7 + Architecture §5.
"""

from __future__ import annotations

import enum


class LogLevel(enum.IntEnum):
    """Six-level structured-log severity ladder.

    The integer values match ``logging.<LEVEL>`` for stdlib interop, BUT
    this enum is the canonical surface — code MUST NOT import the stdlib
    ``logging`` constants directly (Phase 3 static check forbids it).
    """

    TRACE = 5  # below DEBUG; very high-volume internal traces (DIAG-HTTPS)
    DEBUG = 10
    INFO = 20
    WARNING = 30
    ERROR = 40
    CRITICAL = 50

    @property
    def label(self) -> str:
        """Human-readable label used in JSONL records (uppercase ASCII)."""
        return self.name


__all__ = ['LogLevel']
