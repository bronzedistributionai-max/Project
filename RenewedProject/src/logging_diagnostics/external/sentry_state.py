"""``SentryState`` — 10-state machine (SENT-INV-01..SENT-INV-10).

Per Logging Blueprint §16.5 + Phase 3 D-06.

States:
- ``UNINITIALIZED``  — process started; SentryAdapter constructed but not started.
- ``READY``          — DSN absent (Sentry intentionally not configured).
- ``INITIALIZING``   — ``start()`` in progress.
- ``ACTIVE``         — fully operational; events forwarded.
- ``FLUSHING``       — ``stop()`` in progress; final flush running.
- ``STOPPED``        — flush done; SDK closed.
- ``INIT_FAILED``    — ``sentry_sdk.init`` raised.
- ``DSN_INVALID``    — DSN present but malformed.
- ``BACKEND_DOWN``   — repeated transport failures (heuristic; future).
- ``DISABLED_BY_ROLE`` — role-gated off (e.g. Standalone profile).

Transitions are guarded by the ``SentryAdapter._lock``.
"""

from __future__ import annotations

import enum


class SentryState(enum.Enum):
    """Ten-state machine."""

    UNINITIALIZED = 'uninitialized'
    READY = 'ready'  # DSN absent — adapter intentionally not started
    INITIALIZING = 'initializing'
    ACTIVE = 'active'
    FLUSHING = 'flushing'
    STOPPED = 'stopped'
    INIT_FAILED = 'init_failed'
    DSN_INVALID = 'dsn_invalid'
    BACKEND_DOWN = 'backend_down'
    DISABLED_BY_ROLE = 'disabled_by_role'


__all__ = ['SentryState']
