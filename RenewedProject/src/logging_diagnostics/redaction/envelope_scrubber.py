"""Layer 5 — structured envelope key allow-list.

For ``LogRecord.payload`` and ``LogRecord.extra`` (both ``dict[str, Any]``),
this layer applies a recursive transformation:
1. Keys matching the FORBIDDEN_KEYS allow-list are dropped wholesale.
2. Values that are strings get scrubbed by the string-scrub stack
   (Layers 1, 2, 4).
3. Nested dicts / sequences recurse.

Per Logging Architecture §11.5 + Manifest §5 PII redaction invariant
Layer 5.
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.redaction.free_text_scrubber import scrub_free_text
from logging_diagnostics.redaction.path_redactor import normalize_paths
from logging_diagnostics.redaction.secret_patterns import (
    REDACTED_PLACEHOLDER,
    apply_secret_patterns,
)

# Closed list of dictionary keys that ALWAYS get redacted regardless of
# value contents. Lowercase comparison.
FORBIDDEN_KEYS: frozenset[str] = frozenset(
    {
        'password',
        'passwd',
        'pwd',
        'secret',
        'token',
        'access_token',
        'auth_token',
        'bearer_token',
        'api_key',
        'apikey',
        'api_token',
        'authorization',
        'auth',
        'dsn',
        'sentry_dsn',
        'database_url',
        'connection_string',
        'private_key',
        'aws_secret_access_key',
        'aws_access_key_id',
        'salt',
        'fernet_key',
    }
)


def _scrub_string(text: str) -> str:
    """Apply Layer 1 → Layer 2 → Layer 4 to a free-form string."""
    step1 = apply_secret_patterns(text)
    step2 = normalize_paths(step1)
    step3 = scrub_free_text(step2)
    return step3


def scrub_envelope(value: Any, *, _depth: int = 0) -> Any:
    """Recursively scrub a structured envelope value.

    Args:
        value: dict / list / tuple / scalar.
        _depth: Recursion guard (max depth = 16).

    Returns:
        New scrubbed value (does not mutate input).
    """
    if _depth > 16:
        return REDACTED_PLACEHOLDER

    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for raw_key, raw_value in value.items():
            key_str = str(raw_key)
            if key_str.lower() in FORBIDDEN_KEYS:
                out[key_str] = REDACTED_PLACEHOLDER
            else:
                out[key_str] = scrub_envelope(raw_value, _depth=_depth + 1)
        return out

    if isinstance(value, list):
        return [scrub_envelope(item, _depth=_depth + 1) for item in value]

    if isinstance(value, tuple):
        return tuple(scrub_envelope(item, _depth=_depth + 1) for item in value)

    if isinstance(value, str):
        return _scrub_string(value)

    # Numbers / bool / None / bytes pass through unchanged.
    return value


__all__ = ['FORBIDDEN_KEYS', 'scrub_envelope']
