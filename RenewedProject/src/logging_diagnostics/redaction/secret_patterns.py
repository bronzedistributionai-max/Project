"""Layer 1 — secret regex patterns.

Per Logging Architecture §11 + Manifest §5 PII redaction invariant.

Each pattern targets a known secret-bearing key/format combination. The
``Redactor`` (Layer 6 orchestrator) applies these patterns first because
they are the most aggressive (replace with ``<redacted>`` token).

Patterns are deliberately conservative — they prefer false positives
(over-redaction) to false negatives (PII leakage). The closed-list
ensures we never silently miss a known-secret key.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REDACTED_PLACEHOLDER = '<redacted>'


@dataclass(frozen=True, slots=True)
class SecretPattern:
    """A single secret-pattern entry.

    Args:
        name: Stable identifier (used in metric labels and AST guard tests).
        pattern: Compiled regex with at least one named group ``value``
            that captures the secret material to redact.
        replacement: Replacement string (always ``<redacted>``).
    """

    name: str
    pattern: re.Pattern[str]
    replacement: str = REDACTED_PLACEHOLDER


def _compile_kv(key_alternatives: str) -> re.Pattern[str]:
    """Build a key=value / key:value / "key": "value" pattern."""
    return re.compile(
        r'(?P<prefix>\b(?:'
        + key_alternatives
        + r')\b\s*[:=]\s*[\'\"]?)(?P<value>[^\'\"\s,}\]\n\r;]{4,})(?P<suffix>[\'\"]?)',
        re.IGNORECASE,
    )


# ─────────────────────────────────────────────────────────────────────────────
# First-impl pattern catalogue (closed list — additions require Phase 3
# decisions log entry + matching test).
# ─────────────────────────────────────────────────────────────────────────────


SECRET_PATTERNS: tuple[SecretPattern, ...] = (
    # ── Bearer / API tokens ─────────────────────────────────────────────
    SecretPattern(
        name='bearer_token',
        pattern=_compile_kv(
            r'bearer[_-]?token|auth[_-]?token|access[_-]?token|api[_-]?key|api[_-]?token',
        ),
    ),
    # ── Passwords ───────────────────────────────────────────────────────
    SecretPattern(
        name='password',
        pattern=_compile_kv(r'password|passwd|pwd|secret'),
    ),
    # ── DSN / connection strings (Sentry / DB) ──────────────────────────
    SecretPattern(
        name='dsn',
        pattern=_compile_kv(r'dsn|connection[_-]?string|database[_-]?url'),
    ),
    # ── Authorization HTTP header value ─────────────────────────────────
    SecretPattern(
        name='authorization_header',
        pattern=re.compile(
            r'(?P<prefix>Authorization\s*:\s*)(?P<value>(?:Bearer|Basic|Token)\s+\S+)',
            re.IGNORECASE,
        ),
    ),
    # ── Sentry DSN URL form ─────────────────────────────────────────────
    SecretPattern(
        name='sentry_dsn_url',
        pattern=re.compile(
            r'(?P<prefix>https?://)(?P<value>[a-f0-9]{32}@[\w.\-]+/\d+)',
            re.IGNORECASE,
        ),
    ),
    # ── Generic AWS-style access key ────────────────────────────────────
    SecretPattern(
        name='aws_access_key',
        pattern=re.compile(
            r'(?P<prefix>\b)(?P<value>AKIA[0-9A-Z]{16})(?P<suffix>\b)',
        ),
    ),
    # ── JWT (3-segment base64url) ───────────────────────────────────────
    SecretPattern(
        name='jwt',
        pattern=re.compile(
            r'(?P<prefix>\b)(?P<value>eyJ[\w-]+\.[\w-]+\.[\w-]+)(?P<suffix>\b)',
        ),
    ),
    # ── Hex-encoded secrets ≥ 32 chars (entropy heuristic) ──────────────
    SecretPattern(
        name='hex_secret_long',
        pattern=re.compile(
            r'(?P<prefix>(?:secret|key|token|hash|salt)[\s:=\'\"]+)(?P<value>[a-f0-9]{32,})(?P<suffix>\b)',
            re.IGNORECASE,
        ),
    ),
)


def apply_secret_patterns(text: str) -> str:
    """Apply every registered secret pattern to ``text`` in declared order.

    Idempotent: re-applying produces the same output (replaced tokens
    contain no key/value pairs that re-trigger patterns).

    Args:
        text: Free-text or stringified payload to scrub.

    Returns:
        ``text`` with secret material replaced by ``<redacted>``.
    """
    result = text
    for spec in SECRET_PATTERNS:
        # Replacement preserves prefix + suffix from named groups when they
        # exist; otherwise just substitutes the whole match.
        def _sub(match: re.Match[str], _replacement: str = spec.replacement) -> str:
            groups = match.groupdict()
            prefix = groups.get('prefix', '') or ''
            suffix = groups.get('suffix', '') or ''
            return f'{prefix}{_replacement}{suffix}'

        result = spec.pattern.sub(_sub, result)
    return result


__all__ = [
    'REDACTED_PLACEHOLDER',
    'SECRET_PATTERNS',
    'SecretPattern',
    'apply_secret_patterns',
]
