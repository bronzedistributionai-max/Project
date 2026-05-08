"""``Capability`` enum — feature flags driven by ``RoleProfile``.

Per Configuration Blueprint §9.1 + §9.16 (acceptance test: «role-aware
behavior driven by RoleProfile capability flags، not enum check»).

Each ``RoleProfile`` declares the set of capabilities its role grants;
consumers query ``role_profile.has(Capability.X)`` instead of
``if role == 'X'`` — eliminating Architecture §17 anti-pattern «Role-specific
runtime monkey-patching» + Blueprint §9.15 «Hardcoded ``_REQUIRED_BY_ROLE``».
"""

from __future__ import annotations

from enum import StrEnum


class Capability(StrEnum):
    """Closed-list of role-driven capabilities.

    Adding a capability = enum extension; behavior gates query
    ``role_profile.has(Capability.X)``.

    Source: Configuration Blueprint §9.2-§9.4 (per-role capability sets).
    """

    # ------------------------------------------------------------------ #
    # Local UI capabilities
    # ------------------------------------------------------------------ #

    LOCAL_UI = 'local_ui'
    """Role can render local UI (Qt main window). Held by all 3 first-impl
    profiles (standalone / server / client).
    """

    # ------------------------------------------------------------------ #
    # Communication capabilities
    # ------------------------------------------------------------------ #

    RPC_SERVER = 'rpc_server'
    """Role binds an RPC server (FastAPI). Held by ``server`` only."""

    RPC_CLIENT = 'rpc_client'
    """Role connects to a remote RPC server. Held by ``client`` only."""

    LAN_DISCOVERY = 'lan_discovery'
    """Role announces / discovers via LAN (mDNS / SSDP). Held by ``server``."""

    MULTI_CLIENT = 'multi_client'
    """Role supports multiple concurrent client connections. Held by ``server``.
    """

    # ------------------------------------------------------------------ #
    # Database capabilities
    # ------------------------------------------------------------------ #

    BACKUP_OPS = 'backup_ops'
    """Role runs backup / DR drill jobs. Held by ``standalone`` + ``server``
    (not ``client`` — client uses server-mediated backup).
    """

    MIGRATIONS = 'migrations'
    """Role runs DB schema migrations on boot. Held by ``standalone`` +
    ``server``.
    """

    # ------------------------------------------------------------------ #
    # Maintenance capabilities
    # ------------------------------------------------------------------ #

    SCHEDULED_JOBS = 'scheduled_jobs'
    """Role runs scheduler-driven jobs (auto-backup, history-cleanup,
    purge-deletions, disk-usage-check). Held by ``standalone`` + ``server``.
    """

    NOTIFICATION_DISPATCH = 'notification_dispatch'
    """Role dispatches deadline notifications. Held by all 3 profiles
    (each per its scope).
    """
