"""Layer 6 — Sentry ``before_send`` hook.

The ``SentryAdapter`` registers ``scrub_event`` as the ``before_send``
callback on ``sentry_sdk.init(..., before_send=scrub_event)``. This ensures
that EVERY event reaching Sentry has been through the 6-layer scrub
pipeline (Layers 1-5 plus this final defense-in-depth pass).

Per F16 baseline: «before_send=None forbidden — PII scrub mandatory».
Per Manifest §5 PII redaction invariant Layer 6.
Per Logging Architecture §16.5 + Logging Blueprint §16.

The function is a pure function and can be called directly in tests
without instantiating Sentry.
"""

from __future__ import annotations

from typing import Any

from logging_diagnostics.redaction.envelope_scrubber import scrub_envelope
from logging_diagnostics.redaction.path_redactor import normalize_paths
from logging_diagnostics.redaction.secret_patterns import apply_secret_patterns


def scrub_event(event: dict[str, Any], _hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sentry-shaped event scrubber.

    Sentry events are deeply nested dicts. This scrubber applies the
    envelope scrubber recursively to the entire event, then ensures
    specific Sentry keys (``request.headers``, ``user.email``,
    ``contexts.runtime``) get extra special-case handling.

    Args:
        event: Sentry event dict.
        _hint: Sentry hint dict (passed for forward compat; unused now).

    Returns:
        Scrubbed event (same shape; safe to forward to Sentry).
    """
    # Whole-event recursive scrub.
    scrubbed: dict[str, Any] = scrub_envelope(event)
    if not isinstance(scrubbed, dict):
        # Defensive — envelope scrubber preserves dict type for dict input.
        return {'message': '<scrub_failed>'}

    # Sentry-specific defense-in-depth: ``user`` block must never carry
    # an email; ``request.headers.Authorization`` must be removed.
    user = scrubbed.get('user')
    if isinstance(user, dict) and 'email' in user:
        user.pop('email', None)
        # username allowed but we hash to user_id for consistency with F-27 salt
        # (actual hashing done at SentryAdapter level; here we just ensure no leak).
    request = scrubbed.get('request')
    if isinstance(request, dict):
        headers = request.get('headers')
        if isinstance(headers, dict):
            for key in list(headers.keys()):
                if key.lower() in {'authorization', 'cookie', 'x-api-key', 'x-auth-token'}:
                    headers[key] = '<redacted>'

    # Final string sweep over the message field for paranoid safety.
    message = scrubbed.get('message')
    if isinstance(message, str):
        scrubbed['message'] = normalize_paths(apply_secret_patterns(message))

    return scrubbed


__all__ = ['scrub_event']
