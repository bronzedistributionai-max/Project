"""Layer 4 — free-text trigger-word scrub.

Removes / masks free-text mentions of common credential-like phrases that
the regex layer 1 may not catch. These are heuristic — over-matching is
preferred to under-matching for log content.

Per Logging Architecture §11.4 + Manifest §5 PII redaction invariant
Layer 4.
"""

from __future__ import annotations

import re

# Closed list of free-text trigger phrases. Keys: regex pattern; Values:
# replacement strings. Patterns are case-insensitive and word-bounded.

_TRIGGER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # "my password is foo" → "my password is <redacted>"
    (
        re.compile(
            r'(?P<phrase>(?:my|the|user)\s+(?:password|passwd|pwd|secret|token|api\s*key)'
            r'(?:\s+is\s+|\s*[:=]\s*))(?P<value>\S+)',
            re.IGNORECASE,
        ),
        '<redacted>',
    ),
    # Email-like patterns inside log message bodies — partial mask.
    (
        re.compile(
            r'(?P<local>[A-Za-z0-9._%+\-]+)@(?P<domain>[A-Za-z0-9.\-]+\.[A-Za-z]{2,})',
        ),
        '<email>',
    ),
    # IPv4 addresses in log messages — partial mask (preserves the /24
    # network for diagnostic value, masks the host octet).
    (
        re.compile(
            r'\b(?P<a>\d{1,3})\.(?P<b>\d{1,3})\.(?P<c>\d{1,3})\.(?P<d>\d{1,3})\b',
        ),
        r'\g<a>.\g<b>.\g<c>.x',
    ),
)


def scrub_free_text(text: str) -> str:
    """Apply all trigger-word substitutions in declared order.

    Args:
        text: Free-text body (e.g. log ``message`` field).

    Returns:
        Scrubbed text.
    """
    result = text
    for pattern, replacement in _TRIGGER_PATTERNS:
        if replacement.startswith('<') and replacement.endswith('>'):
            # Static replacement — collapse the entire match's value group.
            def _sub(match: re.Match[str], _replacement: str = replacement) -> str:
                groups = match.groupdict()
                if 'value' in groups and groups['value'] is not None:
                    phrase = groups.get('phrase') or ''
                    return f'{phrase}{_replacement}'
                return _replacement

            result = pattern.sub(_sub, result)
        else:
            # Backreference replacement (e.g. IPv4 partial mask).
            result = pattern.sub(replacement, result)
    return result


__all__ = ['scrub_free_text']
