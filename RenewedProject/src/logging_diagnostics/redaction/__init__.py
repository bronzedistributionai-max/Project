"""``redaction/`` — 6-layer PII scrub orchestration.

Per Manifest §5 PII redaction invariant + Logging Architecture §11.

Layers:
- Layer 1 — secret regex patterns (``secret_patterns``).
- Layer 2 — path normalization (``path_redactor``).
- Layer 3 — traceback frame variable scrub (``traceback_redactor``).
- Layer 4 — free-text trigger words (``free_text_scrubber``).
- Layer 5 — structured envelope key allow-list (``envelope_scrubber``).
- Layer 6 — Sentry ``before_send`` orchestrator (``sentry_scrubber``).

The ``Redactor`` facade composes layers into one stateless instance.
"""

from __future__ import annotations

from logging_diagnostics.redaction.envelope_scrubber import (
    FORBIDDEN_KEYS,
    scrub_envelope,
)
from logging_diagnostics.redaction.free_text_scrubber import scrub_free_text
from logging_diagnostics.redaction.path_redactor import (
    HOMEDIR_PLACEHOLDER,
    TEMPDIR_PLACEHOLDER,
    normalize_paths,
)
from logging_diagnostics.redaction.redactor import Redactor, create_redactor
from logging_diagnostics.redaction.secret_patterns import (
    REDACTED_PLACEHOLDER,
    SECRET_PATTERNS,
    SecretPattern,
    apply_secret_patterns,
)
from logging_diagnostics.redaction.sentry_scrubber import scrub_event
from logging_diagnostics.redaction.traceback_redactor import (
    scrub_exception,
    scrub_traceback_lines,
)

__all__ = [
    # ---- Constants ----
    'FORBIDDEN_KEYS',
    'HOMEDIR_PLACEHOLDER',
    'REDACTED_PLACEHOLDER',
    'SECRET_PATTERNS',
    'TEMPDIR_PLACEHOLDER',
    # ---- Types ----
    'Redactor',
    'SecretPattern',
    # ---- Layer functions ----
    'apply_secret_patterns',
    'create_redactor',
    'normalize_paths',
    'scrub_envelope',
    'scrub_event',
    'scrub_exception',
    'scrub_free_text',
    'scrub_traceback_lines',
]
