"""``SettingsDefinitionRegistry`` — closed-list of approved settings.

Per Configuration Architecture §5 row 4 + §7.2 + Blueprint §5.

Adding / removing / renaming a setting requires Architecture amendment.
Registry is read-only at runtime; consumers may build private registries
in tests for isolation.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from configuration.errors import (
    OutOfRangeError,
    UndefinedSettingError,
    WrongTypeError,
)
from configuration.registry.ownership import Ownership
from configuration.registry.setting_definition import SettingDefinition


class SettingsDefinitionRegistry:
    """Closed-list registry of approved settings.

    Source: Configuration Blueprint §5.2.
    """

    def __init__(self) -> None:
        self._by_key: dict[str, SettingDefinition] = {}

    def register(self, definition: SettingDefinition) -> None:
        """Register a ``SettingDefinition``.

        Raises:
            ValueError: if ``definition.key`` is already registered.
        """
        if definition.key in self._by_key:
            raise ValueError(f'SettingsDefinitionRegistry: {definition.key!r} already registered')
        self._by_key[definition.key] = definition

    def lookup(self, key: str) -> SettingDefinition:
        """Return the definition for ``key``.

        Raises:
            UndefinedSettingError: if ``key`` is not registered.
        """
        if key not in self._by_key:
            raise UndefinedSettingError(f'setting key {key!r} is not registered')
        return self._by_key[key]

    def has(self, key: str) -> bool:
        """Return True iff ``key`` is registered."""
        return key in self._by_key

    def all_settings(self) -> tuple[SettingDefinition, ...]:
        """Return all registered definitions in registration order."""
        return tuple(self._by_key.values())

    def settings_for_role(self, role_name: str) -> tuple[SettingDefinition, ...]:
        """Return definitions where ``role_name`` is in ``required_for_roles``.

        Used by RoleProfile validation at boot.
        """
        return tuple(d for d in self._by_key.values() if role_name in d.required_for_roles)

    def settings_by_ownership(self, ownership: Ownership) -> tuple[SettingDefinition, ...]:
        """Return all definitions with the given ``ownership`` bucket."""
        return tuple(d for d in self._by_key.values() if d.ownership is ownership)

    def defaults(self) -> dict[str, object]:
        """Return ``{key: default}`` map for all registered settings.

        Per Blueprint §3.2 single-source-of-truth: this is the ONLY place
        defaults are read; consumers MUST NOT duplicate values.
        """
        return {d.key: d.default for d in self._by_key.values()}

    def names(self) -> frozenset[str]:
        """Return the set of registered setting keys."""
        return frozenset(self._by_key)

    # ----------------------------------------------------------------- #
    # Validation
    # ----------------------------------------------------------------- #

    def validate_value(self, key: str, value: Any) -> Any:
        """Validate ``value`` against the registered definition for ``key``.

        Runs:
        1. Type check against ``definition.type`` (with bool / int distinction).
        2. Range check via ``definition.range`` if present.
        3. Per-validator chain via ``definition.validators``.

        Returns the validated (possibly normalized) value.

        Raises:
            UndefinedSettingError: ``key`` not registered.
            WrongTypeError: type mismatch.
            OutOfRangeError: value outside range.
        """
        definition = self.lookup(key)

        # Type check — bool MUST NOT match int (Python's ``bool`` is a
        # subclass of ``int``, so ``isinstance(True, int)`` is True;
        # the explicit check guards against accidental ``True/False`` for
        # integer-typed settings).
        expected_type = definition.type
        if expected_type is int and isinstance(value, bool):
            raise WrongTypeError(f'setting {key!r} expected int, got bool')
        if not isinstance(value, expected_type):
            raise WrongTypeError(
                f'setting {key!r} expected {expected_type.__name__}, got {type(value).__name__}'
            )

        # Range check.
        if definition.range is not None:
            value = _check_range(definition.range, value, key)

        # Per-validator chain.
        for validator in definition.validators:
            value = validator(value)

        return value


# ---------------------------------------------------------------------- #
# Range checking helpers
# ---------------------------------------------------------------------- #


def _check_range(rng: object, value: Any, key: str) -> Any:
    """Compare ``value`` against an opaque ``range`` declaration.

    Supported range shapes:
    - ``tuple[low, high]`` — inclusive numeric bounds (``low <= value <= high``).
    - ``frozenset`` / ``set`` — value MUST be a member.
    - ``list`` / ``tuple`` of allowed enum-like values.
    """
    if isinstance(rng, tuple) and len(rng) == 2:
        low, high = rng
        if value < low or value > high:
            raise OutOfRangeError(f'setting {key!r} value {value!r} out of range [{low}, {high}]')
        return value
    if isinstance(rng, (frozenset, set)):
        if value not in rng:
            raise OutOfRangeError(
                f'setting {key!r} value {value!r} not in allowed set {sorted(rng)}'
            )
        return value
    if isinstance(rng, list):
        if value not in rng:
            raise OutOfRangeError(f'setting {key!r} value {value!r} not in allowed list {rng}')
        return value
    raise WrongTypeError(f'setting {key!r} has unsupported range shape {type(rng).__name__}')


def register_definitions(
    registry: SettingsDefinitionRegistry,
    definitions: Iterable[SettingDefinition],
) -> None:
    """Bulk-register ``definitions`` into ``registry``."""
    for definition in definitions:
        registry.register(definition)


# ---------------------------------------------------------------------- #
# Default registry (lazy singleton)
# ---------------------------------------------------------------------- #

_DEFAULT_REGISTRY: SettingsDefinitionRegistry | None = None


def get_default_settings_registry() -> SettingsDefinitionRegistry:
    """Return the lazily-built default registry.

    Tests that need isolation should construct their own registry directly.
    """
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        # Local import avoids circular: definitions.py builds the registry by
        # importing this module.
        from configuration.registry.definitions import build_default_registry

        _DEFAULT_REGISTRY = build_default_registry()
    return _DEFAULT_REGISTRY
