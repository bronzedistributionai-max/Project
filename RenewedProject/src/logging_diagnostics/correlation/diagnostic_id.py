"""``DiagnosticIdGenerator`` — issuer of ``diag-<uuid>`` identifiers.

Per Phase 3 D-11: reuses Phase 1 ``generate_correlation_id`` (UUID4-hex)
and prefixes with ``'diag-'`` to disambiguate from raw correlation IDs in
log records and error envelopes.

The ID is surfaced in:
- Error envelopes (``ErrorEnvelope.diagnostic_id``) — Communication Phase 7.
- Diagnostic bundles (``DiagnosticBundle.diagnostic_id``).
- Sentry breadcrumbs (so ops can cross-reference).
"""

from __future__ import annotations

from shared_primitives.correlation import generate_correlation_id

DIAGNOSTIC_ID_PREFIX = 'diag-'


class DiagnosticIdGenerator:
    """Single-method generator. Frozen by convention (no instance state)."""

    @staticmethod
    def next() -> str:
        """Return a fresh diagnostic ID of the form ``diag-<32 hex chars>``."""
        return f'{DIAGNOSTIC_ID_PREFIX}{generate_correlation_id()}'


def generate_diagnostic_id() -> str:
    """Module-level convenience wrapper (matches Phase 1 style)."""
    return DiagnosticIdGenerator.next()


__all__ = [
    'DIAGNOSTIC_ID_PREFIX',
    'DiagnosticIdGenerator',
    'generate_diagnostic_id',
]
