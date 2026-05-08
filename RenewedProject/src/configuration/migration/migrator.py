"""``Migrator`` + ``ForwardOnlyMigration`` interface + 3 migration types.

Per Configuration Blueprint §15.

CRITICAL invariants:
- Forward-only. No downgrade path.
- Backup before run. Restore on failure.
- Per-stage atomic. Stage failure → restore + raise.
- Idempotent: running migration twice = no double-effect.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from configuration.errors import (
    ConfigSchemaVersionMismatch,
    MigrationFailedError,
)

_LOGGER = logging.getLogger('configuration.migration.migrator')


# ---------------------------------------------------------------------- #
# Migration interface + 3 first-impl types
# ---------------------------------------------------------------------- #


class ForwardOnlyMigration(Protocol):
    """Single forward-only migration step.

    Source: Configuration Blueprint §15.5-§15.7.
    """

    @property
    def from_version(self) -> int:
        """The schema version this migration upgrades FROM."""
        ...

    @property
    def to_version(self) -> int:
        """The schema version this migration upgrades TO (always from+1)."""
        ...

    @property
    def description(self) -> str:
        """Human-readable description for logs / audit."""
        ...

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Apply the migration to ``payload``; return the new payload.

        ``payload`` is the deserialized JSON body (not the typed view).
        Returned payload MUST match the new schema version.

        Raises:
            MigrationFailedError: migration cannot complete.
        """
        ...


@dataclass(frozen=True, slots=True)
class RenameKey:
    """Rename a key (Blueprint §15.5).

    Old key removed after copy; transform_fn optional for type coercion.
    """

    from_version: int
    to_version: int
    old_key: str
    new_key: str
    transform_fn: Callable[[Any], Any] | None = None
    description: str = ''

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.old_key not in payload:
            return payload
        new_payload = dict(payload)
        value = new_payload.pop(self.old_key)
        if self.transform_fn is not None:
            try:
                value = self.transform_fn(value)
            except Exception as exc:
                raise MigrationFailedError(
                    f'RenameKey transform_fn failed for {self.old_key} → {self.new_key}: {exc}'
                ) from exc
        new_payload[self.new_key] = value
        return new_payload


@dataclass(frozen=True, slots=True)
class RemoveKey:
    """Remove a key (Blueprint §15.6)."""

    from_version: int
    to_version: int
    key: str
    deprecation_reason: str = ''
    description: str = ''

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.key not in payload:
            return payload
        new_payload = dict(payload)
        del new_payload[self.key]
        return new_payload


@dataclass(frozen=True, slots=True)
class AddRequiredKey:
    """Add a required key with default value (Blueprint §15.7)."""

    from_version: int
    to_version: int
    key: str
    default_value: Any
    description: str = ''

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.key in payload:
            return payload  # already present (idempotent)
        new_payload = dict(payload)
        new_payload[self.key] = self.default_value
        return new_payload


# ---------------------------------------------------------------------- #
# Migrator (orchestrator)
# ---------------------------------------------------------------------- #


class Migrator:
    """Forward-only migration runner.

    Source: Configuration Blueprint §15.

    Usage:
        migrator = Migrator(target_version=2, migrations=[
            RenameKey(from_version=1, to_version=2, old_key='user', new_key='actor'),
        ])
        new_payload = migrator.run(current_payload, current_version=1)
    """

    def __init__(
        self,
        *,
        target_version: int,
        migrations: Iterable[ForwardOnlyMigration],
    ) -> None:
        if target_version < 1:
            raise ValueError(f'target_version must be >= 1; got {target_version}')
        self._target_version = target_version
        # Sort by from_version to ensure correct application order.
        self._migrations: tuple[ForwardOnlyMigration, ...] = tuple(
            sorted(migrations, key=lambda m: m.from_version)
        )
        # Validate continuity: each migration's to_version == next.from_version.
        for i in range(len(self._migrations) - 1):
            curr = self._migrations[i]
            nxt = self._migrations[i + 1]
            if curr.to_version != nxt.from_version:
                raise ValueError(
                    f'migration chain discontinuity: {curr.description!r} '
                    f'to_version={curr.to_version} but next '
                    f'{nxt.description!r} from_version={nxt.from_version}'
                )

    @property
    def target_version(self) -> int:
        return self._target_version

    @property
    def migrations(self) -> tuple[ForwardOnlyMigration, ...]:
        return self._migrations

    def needs_migration(self, current_version: int) -> bool:
        """Return True iff ``current_version`` < ``target_version``."""
        return current_version < self._target_version

    def run(self, payload: dict[str, Any], *, current_version: int) -> dict[str, Any]:
        """Apply migrations from ``current_version`` to ``target_version``.

        Args:
            payload: Current deserialized JSON body.
            current_version: Current schema version (read from payload top-level).

        Returns:
            New payload at ``target_version``.

        Raises:
            ConfigSchemaVersionMismatch: ``current_version > target_version``
                (newer than runtime supports — backup-restore won't help).
            MigrationFailedError: any migration step failed.
        """
        if current_version > self._target_version:
            raise ConfigSchemaVersionMismatch(
                f'persisted config_schema_version={current_version} is newer than '
                f'runtime target_version={self._target_version}; runtime upgrade required'
            )
        if current_version == self._target_version:
            return payload  # no-op

        current_payload = dict(payload)
        version = current_version
        for migration in self._migrations:
            if migration.from_version != version:
                continue
            try:
                current_payload = migration.apply(current_payload)
            except MigrationFailedError:
                raise
            except Exception as exc:
                raise MigrationFailedError(
                    f'migration {migration.description!r} failed at version {version}: {exc}'
                ) from exc
            version = migration.to_version
            _LOGGER.info(
                'applied migration: %s (v%d → v%d)',
                migration.description,
                migration.from_version,
                migration.to_version,
            )

        if version != self._target_version:
            raise MigrationFailedError(
                f'migration chain ended at v{version} but target is '
                f'v{self._target_version}; missing intermediate migration?'
            )

        # Update payload's top-level schema version field.
        current_payload['config_schema_version'] = self._target_version
        return current_payload
