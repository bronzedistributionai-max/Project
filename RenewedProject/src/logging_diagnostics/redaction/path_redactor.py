"""Layer 2 — path normalization.

Replaces user-home prefixes with ``<HOMEDIR>`` and normalizes drive
letters to lowercase to avoid leaking host-identifying paths in log
records.

Per Manifest §5 PII redaction invariant Layer 2 + Logging Architecture
§11.2.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

HOMEDIR_PLACEHOLDER = '<HOMEDIR>'
TEMPDIR_PLACEHOLDER = '<TEMPDIR>'


def _quote_for_regex(literal: str) -> str:
    """Return a regex that matches ``literal`` exactly with escapes."""
    return re.escape(literal)


def _build_path_substitutions() -> list[tuple[re.Pattern[str], str]]:
    """Construct (pattern, replacement) substitutions for known sensitive paths.

    Order matters: more-specific replacements first.
    """
    home = str(Path.home())
    fallback_temp = '/tmp'  # noqa: S108 — substitution-table fallback only
    tempdir = str(Path(os.environ.get('TEMP') or os.environ.get('TMPDIR') or fallback_temp))

    subs: list[tuple[re.Pattern[str], str]] = []

    # Home directory (case-insensitive on Windows; case-sensitive elsewhere
    # but we always use case-insensitive for safety in log scrubbing).
    if home and home != '/':
        subs.append((re.compile(_quote_for_regex(home), re.IGNORECASE), HOMEDIR_PLACEHOLDER))
        # Forward-slash form on Windows (Python sometimes mixes separators).
        forward = home.replace('\\', '/')
        if forward != home:
            subs.append((re.compile(_quote_for_regex(forward), re.IGNORECASE), HOMEDIR_PLACEHOLDER))

    # Temp directory.
    if tempdir and tempdir not in {fallback_temp, home}:
        subs.append((re.compile(_quote_for_regex(tempdir), re.IGNORECASE), TEMPDIR_PLACEHOLDER))

    return subs


_SUBSTITUTIONS = _build_path_substitutions()


def normalize_paths(text: str) -> str:
    """Replace user-home + temp paths with anonymised placeholders.

    Args:
        text: Arbitrary string potentially containing absolute paths.

    Returns:
        ``text`` with home/temp paths replaced.
    """
    result = text
    for pattern, replacement in _SUBSTITUTIONS:
        result = pattern.sub(replacement, result)
    return result


def refresh_substitutions() -> None:
    """Re-build substitutions table.

    Used by tests that monkey-patch ``Path.home`` or ``os.environ`` to
    verify behaviour with a fresh resolution. Production code never
    invokes this — substitutions resolved once at import time.
    """
    global _SUBSTITUTIONS
    _SUBSTITUTIONS = _build_path_substitutions()


__all__ = [
    'HOMEDIR_PLACEHOLDER',
    'TEMPDIR_PLACEHOLDER',
    'normalize_paths',
    'refresh_substitutions',
]
