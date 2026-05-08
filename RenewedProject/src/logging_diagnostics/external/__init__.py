"""``external/`` — ExternalReporter Protocol + SentryAdapter.

Per F16 baseline + manifest_closures/03_sentry_closure + Logging
Blueprint §16 + Phase 3 D-05 (lazy init) + D-06 (10-state machine).
"""

from __future__ import annotations

from logging_diagnostics.external.external_reporter_protocol import ExternalReporter
from logging_diagnostics.external.sentry_adapter import SentryAdapter
from logging_diagnostics.external.sentry_state import SentryState

__all__ = [
    'ExternalReporter',
    'SentryAdapter',
    'SentryState',
]
