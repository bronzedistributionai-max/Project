"""RoleProfile registry — declarative role profiles + capability flags.

Per Configuration Architecture §6.5 + Blueprint §9.

Three first-impl profiles: ``standalone`` / ``server`` / ``client``.
Adding a role = single Registry entry; capability-flag-driven behavior
replaces hardcoded ``if role == 'X'`` checks.
"""

from __future__ import annotations

from configuration.role.capability import Capability
from configuration.role.default_profiles import (
    CLIENT_PROFILE,
    SERVER_PROFILE,
    STANDALONE_PROFILE,
    Role,
)
from configuration.role.role_profile_registry import (
    RoleProfileRegistry,
    get_default_role_profile_registry,
)

__all__ = [
    'CLIENT_PROFILE',
    'SERVER_PROFILE',
    'STANDALONE_PROFILE',
    'Capability',
    'Role',
    'RoleProfileRegistry',
    'get_default_role_profile_registry',
]
