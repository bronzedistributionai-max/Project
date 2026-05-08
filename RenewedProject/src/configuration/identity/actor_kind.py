"""``ActorKind`` enum — classifies the actor on whose behalf a request acts.

Per Configuration Architecture §6.4.1 + Blueprint §8.1.

CRITICAL: ``ActorKind`` is **distinct** from ``RoleProfile.name`` (the
deployment-role of the *process* — standalone / server / client). A single
server process running as ``RoleProfile.name='server'`` may receive both
``actor_kind='USER'`` (RPC requests) and ``actor_kind='SYSTEM'``
(scheduler-triggered jobs) within the same boot.
"""

from __future__ import annotations

from enum import StrEnum


class ActorKind(StrEnum):
    """Classifies the actor on whose behalf a request / job is acting.

    Values per Configuration Architecture §6.4.1 + Blueprint §8.1
    "ActorKind enum (canonical — declared in Configuration & Identity per
    Architecture §7.4)".

    Adding a value = enum extension + corresponding ``IdentityContext``
    factory factory (e.g. ``IdentityContext.from_<kind>(...)``).
    """

    USER = 'user'
    """Interactive human user (RPC request from a UI client OR local UI action)."""

    SYSTEM = 'system'
    """Lifecycle / boot / shutdown / DR-drill jobs."""

    SCHEDULER = 'scheduler'
    """APScheduler / cron-style job runs (scheduler-triggered)."""

    RPC_CALLER = 'rpc_caller'
    """Server-to-server / client API call (non-interactive)."""

    API_TOKEN = 'api_token'
    """Token-authenticated automation."""

    MAINTENANCE = 'maintenance'
    """Maintenance jobs (cleanup, purge, health check) outside the regular
    scheduler cycle.
    """
