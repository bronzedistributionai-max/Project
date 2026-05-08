"""``RoleProfileRegistry`` — closed-list of declarative role profiles.

Per Configuration Blueprint §9 (RoleProfile Blueprint).
"""

from __future__ import annotations

from configuration.errors import UnknownRoleError
from configuration.role.default_profiles import (
    DEFAULT_PROFILES,
    Role,
    RoleProfile,
)


class RoleProfileRegistry:
    """Closed-list of registered ``RoleProfile`` instances.

    Source: Configuration Blueprint §9.13 (adding a role = Registry entry only).
    """

    def __init__(self) -> None:
        self._by_name: dict[Role, RoleProfile] = {}

    def register(self, profile: RoleProfile) -> None:
        """Register a ``RoleProfile``. Duplicate name raises ``ValueError``."""
        if profile.name in self._by_name:
            raise ValueError(f'RoleProfileRegistry: {profile.name.value!r} already registered')
        self._by_name[profile.name] = profile

    def get(self, role: Role | str) -> RoleProfile:
        """Look up a profile by role.

        Args:
            role: Either the ``Role`` enum value or the underlying string.

        Raises:
            UnknownRoleError: if ``role`` is not registered.
        """
        if isinstance(role, str):
            try:
                role = Role(role)
            except ValueError as exc:
                raise UnknownRoleError(
                    f'role {role!r} is not a known Role enum value; '
                    f'valid options: {[r.value for r in Role]}'
                ) from exc
        if role not in self._by_name:
            raise UnknownRoleError(
                f'role {role.value!r} is not registered; '
                f'registered options: {[r.value for r in self._by_name]}'
            )
        return self._by_name[role]

    def has(self, role: Role | str) -> bool:
        """Return True iff ``role`` is registered."""
        try:
            if isinstance(role, str):
                role = Role(role)
        except ValueError:
            return False
        return role in self._by_name

    def all(self) -> tuple[RoleProfile, ...]:
        """Return all registered profiles in registration order."""
        return tuple(self._by_name.values())

    def names(self) -> frozenset[Role]:
        """Return the set of registered role names."""
        return frozenset(self._by_name)


_DEFAULT_REGISTRY: RoleProfileRegistry | None = None


def get_default_role_profile_registry() -> RoleProfileRegistry:
    """Return the lazily-built default registry pre-populated with the
    3 first-impl profiles (standalone / server / client).

    Tests that need isolation should construct their own ``RoleProfileRegistry``.
    """
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        registry = RoleProfileRegistry()
        for profile in DEFAULT_PROFILES:
            registry.register(profile)
        _DEFAULT_REGISTRY = registry
    return _DEFAULT_REGISTRY
