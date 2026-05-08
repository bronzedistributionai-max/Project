"""Layer 3 — traceback frame variable scrub.

When formatting a traceback for a log record (or for Sentry), every
local-variable representation in each frame is run through the secret-
pattern + path-redaction layers. This file applies the layered scrub
specifically to ``traceback.format_exception`` output.

Per Logging Architecture §11.3 + Manifest §5 PII redaction invariant
Layer 3.
"""

from __future__ import annotations

import traceback
from collections.abc import Iterable
from types import TracebackType

from logging_diagnostics.redaction.path_redactor import normalize_paths
from logging_diagnostics.redaction.secret_patterns import apply_secret_patterns


def scrub_traceback_lines(lines: Iterable[str]) -> list[str]:
    """Apply secret-pattern + path-redaction layers to each line.

    Args:
        lines: Iterable of strings (each ending with ``\\n``) returned
            by ``traceback.format_exception``.

    Returns:
        New list with each line scrubbed.
    """
    scrubbed: list[str] = []
    for line in lines:
        step1 = apply_secret_patterns(line)
        step2 = normalize_paths(step1)
        scrubbed.append(step2)
    return scrubbed


def scrub_exception(
    exc_type: type[BaseException] | None,
    exc_value: BaseException | None,
    exc_tb: TracebackType | None,
) -> str:
    """Return a scrubbed multi-line traceback for the given exception triple.

    Equivalent to ``''.join(scrub_traceback_lines(traceback.format_exception(...)))``
    — kept as a single-call helper because Sentry's ``before_send`` and
    the excepthook both need the same shape.
    """
    if exc_type is None or exc_value is None:
        return ''
    raw_lines = traceback.format_exception(exc_type, exc_value, exc_tb)
    return ''.join(scrub_traceback_lines(raw_lines))


__all__ = ['scrub_exception', 'scrub_traceback_lines']
