"""``IdentitySource`` enum — operational annotation for observability.

Per Configuration Architecture §6.4.1: NOT used for authorization evidence;
purely an annotation for Logging / UI / observability so dashboards can
distinguish RPC requests from local UI actions from scheduled jobs.
"""

from __future__ import annotations

from enum import StrEnum


class IdentitySource(StrEnum):
    """Source classification for observability.

    Source: Configuration Architecture §6.4.1 + Blueprint §8.1.

    Notes:
    - Logging / observability MAY filter by source.
    - UI MUST NOT use source for authorization decisions.
    - Authorization is driven by ``actor_kind`` + ``RoleProfile.allowed_scopes``.
    """

    RPC = 'rpc'
    """Identity originated from an inbound RPC request (Communication boundary)."""

    LOCAL_UI = 'local_ui'
    """Identity originated from local Qt UI action (no RPC boundary crossed)."""

    SYSTEM = 'system'
    """Identity constructed by Lifecycle for boot / shutdown / system jobs."""

    SCHEDULER = 'scheduler'
    """Identity constructed by Services scheduler for periodic job runs."""

    MAINTENANCE = 'maintenance'
    """Identity constructed for maintenance / DR-drill / one-shot operator jobs."""
